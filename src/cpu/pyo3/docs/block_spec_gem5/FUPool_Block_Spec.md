# FUPool — Block-Level Specification

**Block:** FUPool (Functional Unit Pool)
**Scope:** Functional unit allocation, tracking, and completion for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.11, 3.3.7)

---

## 1. Block Overview

The FUPool manages a set of functional units (FUs) with heterogeneous op-class capabilities. It provides four core operations to the IQ (Instruction Queue):

- **`getUnit(opClass, seqNum)`** — Allocate a free FU that supports the requested operation class. The caller provides the instruction sequence number so the FUPool can track which instruction owns each FU for completion signaling. Returns the FU index on success, or an error code (`NoNeedFU`, `NoCapableFU`, `NoFreeFU`) on failure. Driven by the IQ during instruction issue.
- **`freeUnitNextCycle(fu_idx)`** — Schedule an FU for release at the end of the current cycle. Used for pipelined FUs (freed at issue time) and for 1-cycle-latency operations.
- **Completion notification** — For multi-cycle non-pipelined FUs, the FUPool emits a `fu_complete_valid` signal when the operation latency elapses, along with an implicit FU free.
- **Squash** — On a full pipeline flush, the FUPool eagerly frees all in-flight FUs and cancels pending completion counters, releasing FU resources immediately rather than waiting for completion counters to elapse. For per-thread squashes in SMT systems, the IQ must not use the FUPool's squash interface (see Section 2.9).

The block is organized as:
- A **capability matrix** (`OpClass × FU instances`) defining which FUs support which operation classes.
- **Per-op-class circular queues** (`FUIdxQueue`) for round-robin FU selection.
- A **per-FU busy vector** tracking allocation status.
- A **free-pending list** (`unitsToBeFreed`) for end-of-cycle FU release.
- **Per-FU completion counters** and **sequence number registers** for tracking multi-cycle operations and signaling completion back to the IQ.

The FUPool is **thread-agnostic** — it serves a single global pool shared across all hardware threads. Thread arbitration is implicitly determined by the IQ's age-based scheduling order.

**Scope note:** The FUPool has **no direct interface with the physical register file**. Its sole responsibility is FU resource management — allocation, busy tracking, completion signaling, and freeing. Operand reads and result writes are handled by the IQ/IEW pipeline independently of the FUPool. FU result forwarding (how the IQ uses `fu_complete_valid` and `fu_complete_inst_seqnum` to wake up dependent instructions) is IQ-internal and outside the FUPool's scope.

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
| `pipelined[Num_OpClasses]` | `bool` | `true` if **all** FUs for this op class are pipelined; `false` if **any** FU is non-pipelined. Conservative summary used by the C++ IQ to determine `fu_complete_free_fu` semantics (see Section 2.8). **Hardware improvement:** This spec uses per-FU pipelined tracking (see Section 2.4) instead of this pool-level flag for `fu_complete_free_fu` derivation, eliminating the conservative penalty for mixed pipelined/non-pipelined FU pools. The pool-level array is retained as a summary for informational purposes. **Note:** For op classes with no supporting FU (`capabilityList[opClass] == 0`), `pipelined[opClass]` retains its initialization value of `true` (from `pipelined.fill(true)` at [fu_pool.cc:93](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L93)). This is a do-not-care value — the `capabilityList` guard in `getUnit()` prevents any query of `pipelined[]` for unsupported op classes. |

**Multiple FUDesc entries with the same op class:** When two or more `FUDesc` entries provide the same op class with different latencies or pipelined properties, the pool-level arrays use conservative aggregation: `maxOpLatencies[opClass]` takes the **maximum** latency across all FUs ([fu_pool.cc:124-125](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L124)), and `pipelined[opClass]` takes the logical **AND** (i.e., `false` if any FU is non-pipelined, [fu_pool.cc:127-128](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L127)). This means the pool-level summaries may not reflect any individual FU's actual properties. The per-FU `capabilityMatrix[fu_idx][opClass]` entries always store the exact per-FU values, which the hardware FUPool uses for completion counter loading (Section 2.5) and `fu_alloc_fu_pipelined` derivation (Section 3.2).

A **pool-level capability bitvector** (`capabilityList`) records which op classes have at least one FU:

```
capabilityList[opClass] = 1  iff  ∃ FU_idx : capability[FU_idx][opClass].supported
```

### 2.2 FU Allocation — `getUnit(opClass, seqNum)`

The allocation algorithm uses a **per-op-class circular queue** (`FUIdxQueue`) for round-robin selection. The caller provides the instruction sequence number, which the FUPool stores in the per-FU completion state for later completion signaling:

```
function getUnit(opClass, seqNum) → int:
    if !capabilityList[opClass]:
        return NoCapableFU                          // No FU supports this op class

    fu_idx ← fuPerCapList[opClass].getFU()          // Peek next candidate from circular queue
    start_idx ← fu_idx

    while unitBusy[fu_idx]:                         // Skip busy FUs
        fu_idx ← fuPerCapList[opClass].getFU()      // Advance circular queue
        if fu_idx == start_idx:                     // Wrapped around — all FUs busy
            return NoFreeFU

    unitBusy[fu_idx] ← true                        // Mark FU as busy
    completionSeqNum[fu_idx] ← seqNum              // Record owning instruction's seqnum
    completionPipelined[fu_idx] ← capabilityMatrix[fu_idx][opClass].pipelined
    return fu_idx
```

**Round-robin fairness:** The `FUIdxQueue` advances its internal pointer on every `getFU()` call, even for busy FUs. This ensures that over time, all FUs of the same capability are used evenly. After an FU is allocated, it moves to the end of the queue, leaving previously-free FUs near the head for the next allocation.

**Combinational latency:** Allocation is a single-cycle combinational operation. The circular queue pointer advance, busy-bit check, busy-bit set, and seqnum register write all complete within one clock cycle.

> **Hardware consideration — allocation critical path:** The worst-case allocation latency is O(`numFUs_for_opClass`) iterations through the circular queue when all FUs are busy except the last one checked. For large pools (e.g., `numFU = 32` with 8 FUs for one op class), this may create a long combinational path. Two optimization strategies: (1) **Free-list bitmap (recommended default for `IssueWidth > 1` or `numFU > 8`):** Maintain a per-op-class `freeMask[opClass][numFU]` bitvector (1 = free, 0 = busy), ANDed with the capability mask. The first set bit gives the free FU index via a priority encoder, reducing allocation to O(log `numFU`) regardless of how many FUs are busy. The circular queue pointer is then advanced past the selected FU for fairness. This approach is strictly superior for multi-issue designs: it eliminates same-op-class serialization, supports parallel allocation naturally, and has deterministic O(log `numFU`) latency. (2) **Circular queue with speculative advance:** Accept the O(`numFUs_for_opClass`) path but bound it by limiting the number of busy-skips per cycle (e.g., 4 iterations max; if no free FU found, return `NoFreeFU` and retry next cycle). This trades allocation fairness for shorter critical path. The circular queue approach is simpler and sufficient for small configurations (`numFU ≤ 8`, `IssueWidth = 1`).

### 2.3 FU Status Tracking

Each FU has a single-bit busy flag:

```
unitBusy[0..numFU-1] : bool
```

| State | Set when | Cleared when |
|-------|----------|-------------|
| `busy = false` (free) | Initial state; after `processFreeUnits()`; after squash | — |
| `busy = true` (allocated) | `getUnit()` returns a valid FU index | `processFreeUnits()` at end of cycle (for FUs in `unitsToBeFreed`); squash (eager free) |

**Critical invariant:** `unitBusy[fu_idx]` must be `true` when `freeUnitNextCycle(fu_idx)` is called. The assertion `assert(unitBusy[fu_idx])` enforces this.

**FU lifecycle state transition:**

```
                 getUnit()
    FREE ──────────────────────> ALLOCATED
     ↑                               │
     │                    ┌──────────┴──────────┐
     │           pipelined/1-cycle        non-pipelined
     │                    │                     │
     │           freeUnitNextCycle()    counter loaded with
     │           (same cycle as alloc)  opLatency - 1
     │                    │                     │
     │                    ▼                     ▼
     │           DEFERRED_FREE           EXECUTING (counter
     │           (in unitsToBeFreed)      decrementing each cycle)
     │                    │                     │
     │           processFreeUnits()      counter reaches 0
     │           (end of cycle)          fu_complete_valid asserted
     │                    │                     │
     │                    ▼                     ▼
     └──────────── FREE ◄────────── INTERNAL_FREE
                  (next cycle)      (non-pipelined FU freed
                                    by FUPool on completion)
```

- **FREE**: `unitBusy[fu_idx] = false`. Available for allocation.
- **ALLOCATED**: `unitBusy[fu_idx] = true`. FU assigned to an instruction.
- **DEFERRED_FREE**: `unitBusy[fu_idx] = true`, FU index in `unitsToBeFreed`. Pipelined/1-cycle FU awaiting end-of-cycle free. Visible as busy to `getUnit()` for the rest of the current cycle.
- **EXECUTING**: `unitBusy[fu_idx] = true`, `completionActive[fu_idx] = true`. Non-pipelined FU with active completion counter.
- **INTERNAL_FREE**: Non-pipelined FU completion fires; FUPool clears `unitBusy` and asserts `fu_complete_free_fu = 1`.

**Same-cycle visibility:** An FU freed via `freeUnitNextCycle(fu_idx)` remains visible as **busy** to `getUnit()` for the rest of the current cycle. The `unitBusy[fu_idx]` bit is not cleared until `processFreeUnits()` runs at the end of the cycle. Therefore, the freed FU is **not** available for re-allocation until the next cycle. This is a critical timing property: in cycle N, `freeUnitNextCycle(fu_idx)` adds the FU to `unitsToBeFreed`; at the end of cycle N, `processFreeUnits()` clears `unitBusy[fu_idx]`; in cycle N+1, `getUnit()` can find this FU free.

### 2.4 Pipelined vs Non-Pipelined FUs

The `pipelined` property exists at two levels with distinct semantics:

**Per-(FU, OpClass) pipelined flag** — stored in `capabilityMatrix[fu_idx][opClass].pipelined`. Indicates whether a specific FU instance is internally pipelined for a given op class. This is the flag used by the hardware FUPool to determine FU lifetime management (see Section 2.8).

**Pool-level pipelined flag** — stored in `pipelined[opClass]`. `false` if **any** FU providing that op class is non-pipelined. This is a conservative summary maintained for informational purposes. In gem5's C++ implementation, the IQ uses this flag via `fuPool->isPipelined(opClass)` to decide FU lifetime management. In hardware, the per-FU flag is used instead (see below).

| Property | Pipelined (`pipelined = true`) | Non-Pipelined (`pipelined = false`) |
|----------|-------------------------------|-------------------------------------|
| New op acceptance | Every cycle (FU is a pipeline) | Only after current op completes |
| FU free timing | At issue time via `freeUnitNextCycle()` | At completion time via `FUCompletion::process()` with `freeFU = true` |
| Occupancy duration | 1 cycle (busy in issue cycle, free next cycle) | `opLatency` cycles (busy from issue until completion) |
| Throughput | 1 op/cycle (after pipeline fills) | 1 op / `opLatency` cycles |

> **Pipelined FU occupancy:** The "1 cycle" occupancy for pipelined FUs refers to the **busy duration** (how long `unitBusy[fu_idx]` remains true), not the operation latency. A pipelined FU with `opLatency = 3` is busy for only 1 cycle (freed at issue via `freeUnitNextCycle()`), but the operation still takes 3 cycles to produce its result. The FU can accept a new operation every cycle because it is internally pipelined — each stage processes a different operation. Note that the "1 cycle" busy duration means the FU is busy in the issue cycle and freed at end-of-cycle via `processFreeUnits()`; the FU becomes available for re-allocation in the cycle after issue (see Section 2.3 same-cycle visibility rule).

**Example:** A pipelined integer ALU with `opLatency = 1` can accept a new instruction every cycle. A non-pipelined divider with `opLatency = 12` blocks the FU for 12 cycles.

**Per-FU pipelined tracking (hardware improvement over C++):** In gem5's C++ implementation, the IQ calls `fuPool->isPipelined(opClass)` which returns the pool-level flag. This is conservative: if any FU for an op class is non-pipelined, **all** FUs for that op class are treated as non-pipelined, even pipelined instances. A pipelined FU allocated for a mixed op class would have `freeFU = true` and remain busy for its full `opLatency` instead of 1 cycle, preventing back-to-back issue and reducing throughput.

In hardware, the FUPool knows exactly which FU was allocated and can return the **per-FU** pipelined flag from `capabilityMatrix[fu_idx][opClass].pipelined` at allocation time. This allows the IQ to correctly free pipelined FUs at issue time even when non-pipelined FUs exist for the same op class. The per-FU flag is returned via the `fu_alloc_fu_pipelined` signal (Section 3.2) and stored in `completionPipelined[fu_idx]` for use at completion time (Section 5.5).

**Safety of per-FU tracking:** Per-FU pipelined tracking is safe because the FUPool's completion counter and free logic are self-consistent: if a pipelined FU is freed at issue, its completion counter still fires at the correct time, and `fu_complete_free_fu = 0` correctly indicates the FU was already freed. If a non-pipelined FU is freed at completion, `fu_complete_free_fu = 1` correctly indicates the FUPool is freeing it now. There is no risk of double-allocation or FU leak because the per-FU flag accurately reflects the allocated FU's pipeline capability. The C++ pool-level approach was a simplification that avoided the need to pass per-FU information through the IQ's completion event, but hardware can easily store the per-FU flag alongside the completion counter. (For the `fu_complete_free_fu` signal semantics derived from this per-FU flag, see Section 2.8. For the gem5 deviation documentation, see Section 7.7.)

### 2.5 FU Completion — Latency Countdown

In gem5, `FUCompletion` is an `Event` scheduled at `curTick() + opLatency` cycles. In hardware, this maps to a **per-FU completion counter**:

```
completionCounter[FU_idx] : unsigned  // Remaining cycles until completion
completionActive[FU_idx]  : bool      // Counter is counting down
completionSeqNum[FU_idx]  : SeqNum    // Sequence number of the instruction using this FU
```

**Counter lifecycle (multi-cycle operations, `opLatency > 1`):**

| Cycle | Event | Counter State |
|-------|-------|---------------|
| Issue (cycle N) | IQ allocates FU, starts counter | `completionCounter[fu] ← opLatency - 1` (scheduled at `clockEdge(opLatency - 1)` in gem5) |
| Cycles N+1..N+L-1 | Counter decrements each cycle | `completionCounter[fu]--` |
| Completion (cycle N+L-1) | Counter reaches 0 | Assert `fu_complete_valid`, output `fu_complete_fu_idx`, `fu_complete_inst_seqnum` |

> **Hardware consideration — counter decrement fanout:** All `numFU` completion counters are evaluated every cycle (decrement if active, zero-detect). For `numFU = 32`, this is 32 parallel decrement-and-compare operations. The fanout can be reduced by: (1) gating the decrement with `completionActive[fu_idx]` so only active counters consume switching power; (2) grouping counters by latency value and using a shared decrement counter per group (e.g., all 3-cycle ops share one countdown). The per-FU counter approach is recommended for simplicity; the fanout is manageable for typical `numFU ≤ 32`.

> **"N + opLatency - 1" clarification:** For multi-cycle operations, cycle `N + opLatency - 1` is simultaneously the cycle where the result is **available for forwarding** to dependent instructions and the cycle of the **`fu_complete_valid` assertion**. These are not separate events — the completion counter reaching 0 is the single event that both makes the result available and drives the `fu_complete_valid` output. For non-pipelined FUs, the result is produced by the FU's internal execution pipeline at this cycle boundary; for pipelined FUs freed at issue, the result was already available earlier (the `fu_complete_valid` for pipelined FUs is a formality to notify the IQ of completion for wakeup purposes). In all cases, the IQ may use the result in cycle `N + opLatency - 1` or later. For 1-cycle operations, no `fu_complete_valid` is asserted — the result is available in the issue cycle itself.

> **gem5 scheduling note:** In gem5, the FUCompletion event is scheduled at `cpu->clockEdge(Cycles(op_latency - 1))` ([inst_queue.cc:962-963](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L962)), which is `(op_latency - 1)` cycles after the current edge. This means the event fires at the **beginning** of cycle `N + op_latency - 1`, effectively `op_latency - 1` cycles after issue. In hardware, the counter starts at `op_latency - 1` and fires when it reaches 0, matching this timing.

> **Completion timing guarantee:** For multi-cycle operations (`opLatency > 1`), the FUPool asserts `fu_complete_valid` at cycle N + `capabilityMatrix[fu_idx][opClass].opLatency` - 1, where N is the issue cycle. This may be earlier than the pool-level `maxOpLatencies[opClass]` reported via `fu_op_latency` (Section 3.2) if the allocated FU has a shorter per-FU latency than the pool maximum. The IQ must use `fu_complete_valid` as the authoritative completion signal, not `fu_op_latency`. The `fu_op_latency` signal provides a worst-case upper bound for informational purposes; the actual completion is always signaled by `fu_complete_valid` (for multi-cycle ops) or handled directly by the IQ (for 1-cycle ops, see above). This is formalized as constraint 12 in Section 8.

**Completion counter timing examples:**

| Cycle | 1-cycle op (`opLatency=1`, no counter) | 3-cycle op (`opLatency=3`, counter=2) | 12-cycle op (`opLatency=12`, counter=11) |
|-------|---------------------------------------|---------------------------------------|------------------------------------------|
| N (issue) | No counter; FU freed via `freeUnitNextCycle()` | Counter loaded: 2 | Counter loaded: 11 |
| N+1 | — (already complete) | Counter: 1 | Counter: 10 |
| N+2 | — | Counter: 0 → `fu_complete_valid` | Counter: 9 |
| N+11 | — | — | Counter: 0 → `fu_complete_valid` |

**For 1-cycle operations (`opLatency == 1`):** No completion counter is activated, and `fu_complete_valid` is **not** asserted. This matches gem5's behavior where no `FUCompletion` event is created for 1-cycle ops — the IQ places the instruction directly in `instsToExecute` in the same cycle as issue ([inst_queue.cc:937-944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L937)). The IQ knows the operation is 1-cycle from `fu_op_latency` and handles it without waiting for a completion signal. The FU is freed via `freeUnitNextCycle()` at end-of-cycle. Although no completion counter is activated, `completionSeqNum[fu_idx]` is still set at allocation time (for squash identification, Section 3.4), and `completionPipelined[fu_idx]` is set (for consistency). **Note:** For 1-cycle ops, `completionCounter[fu_idx]` and `completionActive[fu_idx]` are do-not-care state — they may hold stale values from prior allocations and are never referenced. The squash pseudocode (Section 3.4) correctly guards counter operations with `completionActive[fu_idx]`, so stale values do not affect correctness.

**Sequence number in completion output:** The `fu_complete_inst_seqnum` signal is sourced from `completionSeqNum[fu_idx]`, which was loaded at allocation time by `getUnit(opClass, seqNum)`. This allows the IQ to identify which instruction completed without maintaining a separate FU-to-instruction mapping.

### 2.6 `NoNeedFU` / `NoCapableFU` / `NoFreeFU` Conditions

The `getUnit()` return value encodes three distinct failure modes:

| Constant | Value | Condition | Semantics | IQ Behavior |
|----------|-------|-----------|-----------|-------------|
| `NoNeedFU` | -3 | `opClass == No_OpClass` | Instruction does not need an FU | IQ skips FU allocation entirely; instruction goes directly to execution. Checked **before** calling `getUnit()`. (See also Section 3.2 note and Section 7.4.) |
| `NoCapableFU` | -2 | `!capabilityList[opClass]` | No FU in the pool provides this capability | IQ marks instruction with `setNoCapableFU()`. If the instruction is not squashed before commit, a fault is triggered. |
| `NoFreeFU` | -1 | All FUs for `opClass` are busy | FU exists but none available | IQ stalls issue for this op class this cycle. Instruction remains in the ready list for retry next cycle. |

**`NoNeedFU` vs `NoCapableFU` distinction:** Although both conditions result in the instruction proceeding without an FU, they are fundamentally different:

| Aspect | `NoNeedFU` (`opClass == No_OpClass`) | `NoCapableFU` (`!capabilityList[opClass]`) |
|--------|--------------------------------------|---------------------------------------------|
| Nature | **Normal** condition — instruction is designed to not need an FU | **Error** condition — FU pool is misconfigured for this ISA |
| Trigger | Instruction's op class is `No_OpClass` (a sentinel value indicating no FU needed) | Instruction has a specific op class but no FU in the pool supports it |
| IQ behavior | Proceed normally — instruction executes without FU | Set `NoCapableFU` fault flag; panic at commit if not squashed |
| Occurrence | Common — many instruction types use `No_OpClass` | Rare — indicates a configuration error |

**`NoNeedFU` instruction categories:** Instructions with `opClass == No_OpClass` include the following categories (based on gem5 ISA decoder assignments):

| Category | Examples | Rationale |
|----------|---------|-----------|
| NOPs | SPARC `nop`, RISC-V `NOP` | No computation performed |
| Pseudo-instructions / faults | `IllegalExecution`, `gem5decoderFault`, `DebugStep` | Simulation-only; no hardware execution |
| Barriers and fences | `FENCE`, `FENCE.I`, `SFENCE.VMA` (RISC-V), memory fences | Control-flow ordering; no ALU operation |
| System instructions with `IsNonSpeculative` + `IsSerializeAfter` | CSR instructions, `ECALL`, `EBREAK`, `SRET`, `MRET` (RISC-V) | Handled by commit stage; no FU execution needed |
| Macro-op scaffolding | VFP macro-op wrappers (ARM), `MemFenceMicro` | Decomposed into micro-ops that individually need FUs; the macro-op itself does not |
| System register operations | `MiscRegOp64` (ARM) | Register access handled outside FU pipeline |

The common property is that these instructions either perform no computation (NOPs), are handled entirely by other pipeline stages (system instructions, barriers), or are simulation artifacts (pseudo-instructions). The IQ detects `No_OpClass` before calling `getUnit()` and skips FU allocation entirely.

**`NoCapableFU` error handling:** When `getUnit()` returns `NoCapableFU`, the IQ calls `setNoCapableFU()` on the instruction ([inst_queue.cc:952-953](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L952)). This flag is checked at commit time — if the instruction reaches commit without having been squashed, the CPU panics ([commit.cc](file:///home/cp/gem5/src/cpu/o3/commit.cc)). In practice, `NoCapableFU` should only occur due to a misconfiguration (the ISA requires an op class that no FU provides) or an unimplemented instruction. A correctly configured FUPool will have FUs for all op classes that valid instructions can request. If `NoCapableFU` occurs on a non-squashed instruction, it indicates a fatal hardware configuration error.

**Priority of checks in IQ issue flow:**

```
if opClass == No_OpClass:
    idx ← NoNeedFU
else:
    idx ← getUnit(opClass, seqNum)

if idx > NoFreeFU || idx == NoNeedFU || idx == NoCapableFU:
    // Proceed to schedule for execution
else:
    // idx == NoFreeFU: stall this op class, try next cycle
```

### 2.7 Per-FU Completion Counters — Multi-FU Tracking

When `IssueWidth > 1`, multiple FUs may be issuing and completing in the same cycle. The FUPool must support:

- **Multiple simultaneous allocations:** Up to `IssueWidth` `getUnit()` calls per cycle, potentially for different op classes. Each call is independent and modifies the `unitBusy` vector, `completionSeqNum` register, and `FUIdxQueue` pointers.
- **Multiple simultaneous completions:** Up to `numFU` counters may reach 0 in the same cycle. The completion output interface must be able to convey multiple completions per cycle (see Section 3.5 for the multi-completion output encoding).
- **Free + re-allocate in same cycle:** A pipelined FU freed via `freeUnitNextCycle()` in cycle N is actually freed in `processFreeUnits()` at the **end** of cycle N. This means the FU is **not** available for re-allocation until cycle N+1.

> **Hardware consideration — multi-issue allocation ports:** For `IssueWidth > 1`, the FUPool must support up to `IssueWidth` parallel `getUnit()` calls per cycle. This has three hardware implications: (1) **`unitBusy` write ports:** Each parallel allocation sets `unitBusy[fu_idx] ← true`, requiring `IssueWidth` write ports on the `unitBusy` register file. Since each allocation targets a different FU index (no double-allocation), there are no write conflicts. (2) **Circular queue pointer arbitration:** Two allocations for the same op class in the same cycle must not return the same FU. The second allocation must see the first's `unitBusy` update. This requires either: (a) serializing same-op-class allocations within the cycle (first allocation completes, then second starts with updated `unitBusy`), or (b) allocating from different positions in the circular queue (e.g., first from head, second from next-free after head). Option (a) adds sequential latency but is simpler; option (b) requires a multi-head circular queue. **Timing closure note for option (a):** The serialized path latency is `2 × (circular queue read + busy-bit check + busy-bit set + queue pointer advance)`. If the single-allocation combinational path is already near the cycle limit, doubling it for `IssueWidth = 2` may not close timing. In this case, the free-list bitmap approach (O(log `numFU`) via priority encoder) should be adopted as the default, avoiding the sequential dependency at the cost of area. (3) **`completionSeqNum` / `completionPipelined` write ports:** Each parallel allocation writes to a different `fu_idx`, requiring `IssueWidth` write ports. No conflicts since FU indices are unique per allocation.

### 2.8 `FUCompletion::freeFU` Flag Semantics

The `freeFU` flag (carried by the completion event in gem5, encoded as `fu_complete_free_fu` in hardware) determines the FU's lifetime management. Its value is derived from the **per-FU** `capabilityMatrix[fu_idx][opClass].pipelined` flag, stored at allocation time in `completionPipelined[fu_idx]` (Section 5.5).

| Condition | `freeFU` Value | FU Free Timing | Rationale |
|-----------|---------------|---------------|-----------|
| `capabilityMatrix[fu_idx][opClass].pipelined == true` (per-FU) | `0` (false) | Freed at issue via `freeUnitNextCycle()` | This specific FU is pipelined; freeing at issue allows back-to-back allocations |
| `capabilityMatrix[fu_idx][opClass].pipelined == false` (per-FU) | `1` (true) | Freed at completion via `processFUCompletion()` | This specific FU is non-pipelined; must remain busy until operation completes |
| Any, 1-cycle | N/A | Freed at issue via `freeUnitNextCycle()` | 1-cycle ops complete in the same cycle; no `FUCompletion` event is created |

**C++ baseline vs hardware improvement:** In gem5's C++ implementation, the IQ calls `fuPool->isPipelined(opClass)` at [inst_queue.cc:956](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L956), which returns the **pool-level** `pipelined[opClass]` flag. This flag is `false` if any FU for that op class is non-pipelined, making the IQ treat all FUs for that op class conservatively as non-pipelined. In hardware, the FUPool returns the **per-FU** pipelined flag via `fu_alloc_fu_pipelined` (Section 3.2) at allocation time, allowing the IQ to correctly distinguish pipelined from non-pipelined FUs within the same op class. This eliminates the throughput penalty for pipelined FUs in mixed pools (see Section 2.4 for the conceptual discussion and Section 7.7 for the gem5 deviation documentation).

**Hardware encoding:** The `fu_complete_free_fu` signal is an **indicative** signal — it informs the IQ about the FUPool's internal free action for this completion, not a command. Specifically:
- `fu_complete_free_fu = 1` means: "The FUPool is freeing this FU now as part of the completion process. The IQ must **not** issue a separate `fu_free_req_valid` for this FU."
- `fu_complete_free_fu = 0` means: "The FU was already freed at issue time via `fu_free_req_valid` (Section 3.3). No additional free action is needed on completion."

The signal is derived from `completionPipelined[fu_idx]` (stored at allocation time from `fu_alloc_fu_pipelined`), which reflects the per-FU pipelined property of the allocated FU instance.

**Implicit free for non-pipelined FUs:** In gem5, `processFUCompletion()` at [inst_queue.cc:833-835](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L833) calls `fu_pool->freeUnitNextCycle(fu_idx)` when `fu_pool != nullptr` (i.e., when `freeFU` was set). In hardware, the FUPool itself frees the FU upon emitting the completion signal for non-pipelined units, eliminating the need for a separate `fu_free_req` from the IQ. The `fu_complete_free_fu` signal documents this implicit behavior so the IQ knows not to double-free.

### 2.9 SMT Considerations for FU Sharing

The FUPool is globally shared across all hardware threads with no per-thread partitioning. This has several implications for SMT operation:

**FU contention:** When multiple threads are active, they compete for the same FU pool. The IQ's age-based scheduling determines which thread's instruction gets an FU first. A thread with many ready instructions can monopolize FUs, starving other threads. This is by design — the IQ prioritizes the oldest ready instruction regardless of thread.

**Squash isolation:** The `fu_squash_valid` / `fu_squash_seqnum` interface frees ALL FUs with `completionSeqNum > fu_squash_seqnum`, regardless of which thread the FU belongs to. In gem5's O3 CPU, sequence numbers are globally unique across all threads (`globalSeqNum` at [cpu.hh:546](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L546)), so a per-thread squash at seqnum S would free FUs from ALL threads with seqnum > S, not just the squashed thread's FUs. This means `fu_squash_valid` is safe for **full pipeline flushes** (where all threads are squashed) but must not be used for **per-thread squashes** in SMT systems — it would incorrectly free FUs belonging to non-squashed threads and cancel their in-flight operations. For per-thread squashes, the IQ should not assert `fu_squash_valid` and should instead handle FU freeing by ignoring completions for squashed instructions: the FUPool's completion counters fire at their scheduled time, and the IQ discards the completion for squashed instructions (matching gem5's C++ behavior where `FUCompletion` events for squashed instructions still fire but are ignored via `isSquashedInIQ()` checks). This preserves per-thread isolation at the cost of delayed FU freeing for squashed instructions. An optional extension adds a `fu_squash_tid` signal and per-FU `completionTid[fu_idx]` register to enable correct eager-free for per-thread squashes, at the cost of `ThreadIdWidth` bits per FU.

**No thread tagging:** The FUPool does not store a thread ID per FU. As noted above, this means `fu_squash_valid` can only be safely used for full pipeline flushes, not per-thread squashes. Per-thread squash isolation is enforced by the IQ, which ignores completions for squashed instructions rather than using `fu_squash_valid`.

**Per-thread squash extension (recommended for SMT designs):** For SMT implementations that require per-thread squash, a `fu_squash_tid` signal and per-FU `completionTid[fu_idx]` register (width `ThreadIdWidth` bits per FU) should be added. This enables correct eager-free for per-thread squashes: the squash comparison becomes `completionSeqNum[fu_idx] > fu_squash_seqnum && completionTid[fu_idx] == fu_squash_tid`, freeing only the squashed thread's FUs. The cost is `ThreadIdWidth` bits per FU (e.g., 2 bits for 4-thread SMT) plus 1 input signal. **This extension is recommended for SMT designs** because the alternative — lazy-free via completion counter elapse — wastes FU cycles for the entire duration of the squashed instructions' completion counters, reducing FU availability for non-squashed threads. Without this extension, per-thread squashes must not assert `fu_squash_valid`, and the IQ must instead ignore completions for squashed instructions (matching gem5's C++ behavior), which preserves correctness but delays FU freeing.

**Fairness:** In an SMT configuration with aggressive single-thread workloads, FU starvation is possible. Mitigation strategies (outside the FUPool's scope) include IQ-level thread arbitration policies (e.g., round-robin issue, ICOUNT) and per-thread FU allocation caps.

### 2.10 OpClass Index Mapping

The gem5 C++ implementation uses the ISA's `OpClass` enum directly as array indices into `maxOpLatencies[]`, `pipelined[]`, `capabilityList`, and `fuPerCapList[]` ([fu_pool.hh:79-84](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L79-L84)). The enum `Num_OpClasses` defines the total count (e.g., ~80 for ARM). In hardware, this approach has two implications:

**Direct use of ISA OpClass enum:** The `fu_alloc_op_class` input signal width is `ceil(log2(Num_OpClasses))` bits (e.g., 7 bits for 80 op classes). The FUPool's internal arrays (`capabilityList`, `maxOpLatencies`, `pipelined`, `fuPerCapList`) are all indexed directly by this value. No remapping is performed — the ISA's op class encoding is used as-is. This matches the gem5 C++ implementation where `OpClass` is an enum used directly as an array index.

**Sparse utilization:** Most hardware FU pool configurations support only a subset of all `Num_OpClasses` op classes. For example, an ARM configuration with 6 FUDesc entries may support only 15–20 of the ~80 op classes. The `capabilityList` bitvector identifies which op classes are supported; unsupported op classes have empty `fuPerCapList` queues and return `NoCapableFU`. The unused entries in `maxOpLatencies[]` and `pipelined[]` consume area but are never accessed functionally.

**Remapping option (not recommended):** A denser encoding could remap the sparse set of supported op classes to a contiguous range `[0..NumSupportedOpClasses-1]`, reducing array sizes. This would require a lookup table from ISA `OpClass` to dense index on the `fu_alloc_op_class` input path, adding combinational latency to the allocation critical path. Since the arrays are small (80 entries × a few bits each) and read-only after construction, the area savings are minimal and do not justify the added latency. The spec recommends using the ISA's `OpClass` enum directly, matching gem5.

### 2.11 FU Count Parameterization

The total number of FU instances (`numFU`) is derived from the `FUList` configuration parameter at construction time. The relationship between `FUDesc.count`, `FUList` size, and `numFU` is:

```
numFU = Σ (FUDesc.count) for each FUDesc in FUList where FUDesc.count > 0
```

**Construction loop** ([fu_pool.cc:98-147](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L98-L147)):

```
numFU = 0
for each FUDesc in FUList:
    if FUDesc.count == 0:
        continue                              // Skip unused FU types
    FuncUnit *fu = new FuncUnit               // Create template FU
    for each OpDesc in FUDesc.opDescList:
        capabilityList.set(OpDesc.opClass)
        for k = 0 to FUDesc.count - 1:        // Register all instances in circular queue
            fuPerCapList[OpDesc.opClass].addFU(numFU + k)
        fu.addCapability(OpDesc.opClass, OpDesc.opLat, OpDesc.pipelined)
        maxOpLatencies[OpDesc.opClass] = max(maxOpLatencies[OpDesc.opClass], OpDesc.opLat)
        pipelined[OpDesc.opClass] = pipelined[OpDesc.opClass] && OpDesc.pipelined
    funcUnits.push_back(fu)                   // Instance 0
    numFU++
    for c = 1 to FUDesc.count - 1:            // Duplicate for instances 1..count-1
        funcUnits.push_back(copy of fu)
        numFU++
```

| Quantity | Definition | Example (ARM) |
|----------|-----------|---------------|
| `FUList.size()` | Number of `FUDesc` entries (distinct FU types) | 6 |
| `FUDesc[i].count` | Number of identical instances of FU type `i` | 2, 2, 1, 1, 1, 1 |
| `numFU` | Total FU instances = Σ `FUDesc.count` | 8 |
| `FUIdxWidth` | `ceil(log2(numFU))` | 3 bits |

**Key invariant:** All `FUDesc.count` instances of the same FU type share the same capability set, op latencies, and pipelined flags. They differ only in their FU index (`numFU` offset). This is why the construction loop creates one template `FuncUnit` and duplicates it.

**FuncUnit copy semantics:** In C++, FU instances are created by copying a template `FuncUnit` via `FuncUnit(*fu)` ([fu_pool.cc:140](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L140)). The copy must deep-copy the internal `opLatencies[]`, `pipelined[]`, and `capabilityList` per-FU capability tables. In hardware, all per-FU capability fields are replicated in the `capabilityMatrix` ROM — each FU index has its own complete row of `{supported, opLatency, pipelined}` entries, ensuring all instances of the same FU type have identical capability data.

### 2.12 Single-Pool Architecture Decision

The gem5 O3 CPU uses a **single global FUPool** shared across all hardware threads ([fu_pool.hh:75](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L75)). The alternative architecture — a vector of per-thread FUPools — is not used. This section documents the rationale.

**Single pool (chosen):**

| Aspect | Implication |
|--------|------------|
| FU utilization | All threads share all FUs, maximizing utilization when some threads are idle or have low FU demand |
| Arbitration | IQ's age-based scheduling implicitly arbitrates FU access across threads — no separate FU arbitration stage needed |
| Area | One set of FU tracking structures (`unitBusy`, `completionCounter`, etc.) rather than `N` copies |
| Squash complexity | Single pool requires `completionSeqNum` comparison for selective squash (Section 3.4), but no per-thread FU state to manage |
| Fairness risk | A single aggressive thread can monopolize FUs; mitigation is at the IQ level (thread arbitration policies), not the FUPool level |

**Per-thread pool (not chosen):**

| Aspect | Implication |
|--------|------------|
| Isolation | Each thread's FU budget is guaranteed — no cross-thread interference |
| Area overhead | `N` copies of all tracking structures; total `unitBusy` entries = `N × numFU_per_thread` vs `numFU` for single pool |
| Under-utilization | FUs allocated to an idle thread's pool are wasted — cannot be used by active threads |
| Simpler squash | Per-thread pool can be flushed entirely on thread squash without seqnum comparison |
| Configuration | Requires per-thread FU count partitioning (similar to `SMTQueuePolicy` for the LSQ) |

**Decision:** Single pool with IQ-level thread arbitration. This matches gem5's implementation and provides better FU utilization for typical SMT workloads. Per-thread squash isolation is achieved by the IQ ignoring completions for squashed instructions rather than using `fu_squash_valid` (see Section 2.9 for the full analysis).

---

## 3. Interfaces

All interfaces are defined in the parent spec (Section 3.3.7). This section annotates them with FUPool-internal implementation details (data structure sourcing, timing rationale, and behavioral constraints) not present in the top-level spec. For signal definitions (name, width, direction, timing), the parent spec is authoritative; this section focuses on the FUPool's perspective on how each signal is produced or consumed.

The FUPool's primary client is the IQ (Instruction Queue), which issues FU allocation requests at instruction select time and receives completion events. For the IQ-side interface description, see [IQ_Block_Spec.md](IQ_Block_Spec.md) Section 3.4.

### 3.1 IQ → FUPool: Allocation Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_alloc_req_valid` | 1 | IQ → FUPool | Combinational | Request FU allocation |
| `fu_alloc_op_class` | `OpClassWidth` | IQ → FUPool | Combinational | Operation class needed (index into `capabilityList`) |
| `fu_alloc_inst_seqnum` | `SeqNumWidth` | IQ → FUPool | Combinational | Sequence number of the instruction requesting the FU. Stored in `completionSeqNum[fu_idx]` at allocation time for later completion signaling. |

**Multi-issue:** For `IssueWidth > 1`, this interface is replicated `IssueWidth` times (or time-multiplexed across cycles). Each allocation request is independent.

### 3.2 FUPool → IQ: Allocation Response

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_alloc_resp_valid` | 1 | FUPool → IQ | Combinational | Allocation result is valid (same cycle as request) |
| `fu_alloc_fu_idx` | `FUIdxWidth` | FUPool → IQ | Combinational | Index of allocated FU (valid when `fu_alloc_resp_valid && !fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | FUPool → IQ | Combinational | No FU in the pool provides this capability (`NoCapableFU`) |
| `fu_alloc_busy` | 1 | FUPool → IQ | Combinational | FU exists but all instances are busy (`NoFreeFU`) |
| `fu_op_latency` | `LatencyWidth` | FUPool → IQ | Combinational | Pool-level maximum operation latency for the op class (`maxOpLatencies[opClass]`), which may overestimate the actual per-FU latency. The IQ must use `fu_complete_valid` as the authoritative completion signal (see Section 2.5 and constraint 12 in Section 8). Valid when allocation succeeds. |
| `fu_alloc_fu_pipelined` | 1 | FUPool → IQ | Combinational | Per-FU pipelined flag for the allocated FU (`capabilityMatrix[fu_idx][opClass].pipelined`). Valid when allocation succeeds. The IQ uses this flag to determine whether to free the FU at issue time (pipelined) or at completion time (non-pipelined) — see Section 2.8. This is a per-FU flag, not the pool-level `pipelined[opClass]` summary, allowing correct treatment of pipelined FUs in mixed pools (see Section 2.4). |
| `fu_actual_latency` | `LatencyWidth` | FUPool → IQ | Combinational | Per-FU, per-opClass operation latency for the allocated FU (`capabilityMatrix[fu_idx][opClass].opLatency`). This is the actual latency used by the FUPool's internal completion counter, which may be shorter than the pool-level `fu_op_latency`. The IQ can use this for tighter wakeup scheduling — dependent instructions can be woken up earlier when the actual latency is shorter than `maxOpLatencies`, improving instruction-level parallelism. Valid when allocation succeeds. |

> **Latency signal relationship:** The FUPool exposes two latency signals with different semantics: (1) `fu_op_latency` reports the pool-level `maxOpLatencies[opClass]` — a conservative upper bound for IQ scheduling. (2) `fu_actual_latency` reports the per-FU `capabilityMatrix[fu_idx][opClass].opLatency` — the actual latency of the allocated FU instance, which is the same value used by the FUPool's internal completion counter. The IQ can use `fu_actual_latency` for tighter wakeup scheduling — dependent instructions can be woken up earlier when the actual latency is shorter than `maxOpLatencies`, improving instruction-level parallelism. The `fu_complete_valid` signal (Section 3.5) fires when the per-FU counter reaches 0, which is always at cycle N + `fu_actual_latency` - 1. The IQ must use `fu_complete_valid` as the authoritative completion signal (Section 2.5, constraint 12 in Section 8), not `fu_op_latency`. In gem5's C++ implementation, `maxOpLatencies` is used for both scheduling and FUCompletion event timing ([fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193)), meaning gem5 may hold non-pipelined FUs busy longer than necessary if the allocated FU has a shorter latency than the pool maximum. The hardware spec's `fu_actual_latency` signal and per-FU completion counter eliminate this conservatism.

**Response encoding (mutually exclusive conditions):**

| `fu_alloc_resp_valid` | `fu_alloc_no_capable` | `fu_alloc_busy` | `fu_alloc_fu_idx` | `fu_op_latency` | `fu_actual_latency` | `fu_alloc_fu_pipelined` | Meaning |
|----------------------|----------------------|-----------------|-------------------|-----------------|---------------------|------------------------|---------|
| 1 | 1 | 0 | don't care | don't care | don't care | don't care | No capable FU in pool |
| 1 | 0 | 1 | don't care | don't care | don't care | don't care | All capable FUs busy |
| 1 | 0 | 0 | valid FU index | valid latency | valid per-FU latency | valid pipelined flag | Allocation successful |
| 0 | don't care | don't care | don't care | don't care | don't care | don't care | No request this cycle |

> **Note on undefined output values:** When `fu_alloc_no_capable` or `fu_alloc_busy` is asserted, `fu_op_latency`, `fu_actual_latency`, and `fu_alloc_fu_pipelined` are don't care. Hardware implementations may drive these outputs to any value (typically 0) in failure cases. The IQ must not sample these signals when allocation fails.

> **Note on `NoNeedFU`:** The `NoNeedFU` condition (`opClass == No_OpClass`) is determined by the IQ before sending an allocation request — the FUPool never generates this response. The IQ skips the FU allocation request entirely for instructions that don't need an FU (see Section 2.6 and Section 7.4).

### 3.3 IQ → FUPool: Free Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_free_req_valid` | 1 | IQ → FUPool | Combinational | Request FU release. All frees are deferred to end-of-cycle via `processFreeUnits()` — the FU remains visible as busy until the next cycle (see Section 2.3 same-cycle visibility rule). Non-pipelined FU frees are handled internally by the FUPool upon completion (indicated by `fu_complete_free_fu = 1`, see Section 2.8 and Section 3.5), not via this signal. |
| `fu_free_fu_idx` | `FUIdxWidth` | IQ → FUPool | Combinational | Index of FU to free |

> **Design note on `fu_free_next_cycle` removal:** The `fu_free_next_cycle` signal was previously present in this interface but has been removed because it was always `1` — all IQ-requested FU frees are deferred to end-of-cycle by default, matching gem5's `freeUnitNextCycle()` behavior at [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193). The deferred-free behavior is now an implicit design invariant of this interface: all `fu_free_req_valid` requests are processed at end-of-cycle. The top-level spec (Section 3.3.7) has been updated to remove this signal for consistency.

**When the IQ issues `fu_free_req_valid`:**

| Scenario | `fu_free_req_valid` | `fu_free_fu_idx` | Triggered by |
|----------|--------------------|--------------------|-------------|
| Pipelined FU issued | 1 | allocated FU index | IQ issue logic, same cycle as allocation |
| 1-cycle op FU issued | 1 | allocated FU index | IQ issue logic, same cycle as allocation |
| Non-pipelined FU completion | 0 | — | FUPool handles internally via `fu_complete_free_fu` |

### 3.4 IQ → FUPool: Squash Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_squash_valid` | 1 | IQ → FUPool | Combinational | Pipeline squash — cancel in-flight FU operations and free all busy FUs. On squash, the FUPool: (1) clears `completionActive[fu_idx]` and `completionCounter[fu_idx]` for all FUs with `completionSeqNum[fu_idx] > fu_squash_seqnum` and an active counter, eagerly freeing them; (2) clears `unitBusy[fu_idx]` for busy FUs with no active counter but `completionSeqNum[fu_idx] > fu_squash_seqnum` (pipelined/1-cycle FUs of squashed instructions); (3) filters `unitsToBeFreed` to remove eagerly-freed entries while preserving entries for non-squashed FUs. See Section 3.4 squash behavior pseudocode for details. Signal definition authoritative in parent spec Section 3.3.7. |
| `fu_squash_seqnum` | `SeqNumWidth` | IQ → FUPool | Combinational | Squash all instructions younger than this sequence number. The FUPool compares this against `completionSeqNum[fu_idx]` for each active FU to determine which FUs to free. Signal definition authoritative in parent spec Section 3.3.7. |

**Squash behavior (eager-free policy):**

When `fu_squash_valid` is asserted:

```
// Step 1: Eager-free all squashed FUs
for fu_idx in 0..numFU-1:
    if completionActive[fu_idx] && completionSeqNum[fu_idx] > fu_squash_seqnum:
        completionActive[fu_idx] ← false
        completionCounter[fu_idx] ← 0
        completionPipelined[fu_idx] ← false
        unitBusy[fu_idx] ← false               // Eager free
    else if unitBusy[fu_idx] && !completionActive[fu_idx]
            && completionSeqNum[fu_idx] > fu_squash_seqnum:
        // FU is busy, has no active counter, and belongs to a squashed
        // instruction. This is a pipelined/1-cycle FU that was scheduled
        // for freeing via freeUnitNextCycle(). Eager free: clear
        // unitBusy directly so the FU is available next cycle.
        completionPipelined[fu_idx] ← false
        unitBusy[fu_idx] ← false               // Eager free

// Step 2: Filter unitsToBeFreed AFTER Step 1 has completed
// (must be sequenced after all unitBusy updates from Step 1)
// Remove entries for FUs that were eagerly freed (unitBusy already cleared).
// Preserve entries for non-squashed FUs that still need end-of-cycle
// freeing via processFreeUnits().
unitsToBeFreed ← filter(fu_idx => unitBusy[fu_idx])
```

> **Note on `completionPipelined` clearing in squash:** The squash pseudocode clears `completionPipelined[fu_idx] ← false` for squashed FUs. This is for cleanliness — it resets the register to a known state so that stale pipelined flags from squashed operations do not persist. In normal (non-squash) operation, `completionPipelined[fu_idx]` is never explicitly cleared for pipelined FUs freed at issue — it retains its value from allocation until overwritten by the next allocation (see Section 5.5 retention note). This asymmetry is functionally safe because `completionActive[fu_idx] = false` gates all reads of `completionPipelined` (completion output and squash matching). The squash clearing is a defensive measure, not a correctness requirement.

**Why `filter` instead of `flush`:** A naive `flush()` of `unitsToBeFreed` would discard pending-free entries for non-squashed pipelined/1-cycle FUs that were allocated and freed at issue in the same cycle as the squash. Since those FUs' `unitBusy` flags remain `true` (only `processFreeUnits()` would clear them), flushing the list causes an FU leak — the FU is permanently busy with no mechanism to ever free it. The `filter` preserves entries for FUs that are still busy (non-squashed), while removing entries for eagerly-freed FUs (squashed, `unitBusy` already `false`) to prevent `processFreeUnits()` from asserting on an already-free FU.

**Filter evaluation ordering:** The `filter` operation on `unitsToBeFreed` must be evaluated **after** the squash loop has completed all `unitBusy` flag updates. This ensures that eagerly-freed FUs (whose `unitBusy` flags have been cleared to `false` by the squash loop) are correctly removed from the pending-free list. If the filter were evaluated concurrently or before the squash loop, it would preserve entries for FUs that are about to be eagerly freed, causing `processFreeUnits()` to assert on already-free FUs at end-of-cycle.

**Full squash:** For a full pipeline squash (e.g., branch mispredict where all younger instructions are squashed), `fu_squash_seqnum` is set to the squashing instruction's sequence number, and all FUs with `completionSeqNum > fu_squash_seqnum` are freed. For a complete pipeline flush, `fu_squash_seqnum` can be set to 0 to free all active FUs — this works because the squash comparison uses strict greater-than (`completionSeqNum[fu_idx] > fu_squash_seqnum`), and all active FUs have `completionSeqNum[fu_idx] > 0` (a seqnum of 0 is the initial/reset value indicating the FU is not in use, so FUs with seqnum 0 are correctly excluded from the squash).

**SMT limitation — per-thread squash:** Because sequence numbers are globally unique across all threads ([cpu.hh:546](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L546)), `fu_squash_valid` with `fu_squash_seqnum` frees ALL FUs with seqnum above the squash point, regardless of thread. For per-thread squashes in SMT systems, the IQ must **not** assert `fu_squash_valid` — doing so would incorrectly free FUs and cancel operations belonging to non-squashed threads. Instead, the IQ should let the FUPool's completion counters fire normally and ignore completions for squashed instructions (matching gem5's C++ behavior). The `fu_squash_valid` interface is safe only for full pipeline flushes where all threads are squashed. See Section 2.9 for the full analysis and an optional thread-ID extension.

**Circular queue head pointers on squash:** The squash pseudocode does not reset the circular queue head pointers (`fuPerCapList[opClass].idx`). After squash, the head pointers may point to an eagerly-freed FU, which is correct — the freed FU will have `unitBusy = false` and will be found by the next `getUnit()` call. For a full pipeline flush where all FUs are freed, resetting head pointers to 0 would provide a clean starting point, but is not required for correctness. The runtime reset (Section 9.2) does reset head pointers to 0.

**Relationship to backward bus:** The `fu_squash_valid` signal is derived from the backward bus `bc_iew_squash[tid]` signal (parent spec Section 3.2.1). For full pipeline flushes, the IQ translates the squash into a `fu_squash_seqnum` and asserts `fu_squash_valid`. For per-thread squashes in SMT systems, the IQ must not assert `fu_squash_valid` (see "SMT limitation" above); instead, the IQ handles FU freeing internally by ignoring completions for squashed instructions.

**Squash vs. completion priority:** When both a squash (`fu_squash_valid = 1`) and a completion event (counter reaches 0) occur in the same cycle for the same FU, **squash takes priority**. The completion counter is cleared, `completionActive` is set to `false`, `unitBusy` is cleared (eager free), and `fu_complete_valid` is **not** asserted for the squashed FU. This ensures that squashed instructions never produce spurious completion signals. In hardware, this is implemented by evaluating the squash condition before the completion zero-detect in the same combinational path, or equivalently by gating `fu_complete_valid` with `!squash_match[fu_idx]`.

> **Hardware consideration — pipelined squash for large pools:** The eager-free squash iterates all `numFU` FUs combinationally in one cycle, comparing `completionSeqNum[fu_idx] > fu_squash_seqnum` for each active FU. For `numFU ≤ 16`, this is a reasonable combinational path. For larger pools (`numFU > 16`), two approaches: (1) **Multi-cycle squash:** Process `SquashWidth` FUs per cycle (e.g., `SquashWidth = 8`), completing the squash in `ceil(numFU / SquashWidth)` cycles. During this window, squashed FUs are gradually freed; the IQ must not re-issue to FUs that may be in the process of being squashed. (2) **CAM-based squash:** Store `completionSeqNum` in a content-addressable memory (CAM) indexed by `fu_squash_seqnum`, returning the set of matching FU indices in one cycle. This is area-expensive but O(1) latency. For most configurations (`numFU ≤ 16`), the single-cycle combinational squash is recommended.

> **Multi-cycle squash interface (future extension):** If multi-cycle squash is supported for large pools, the interface requires additional signals: a `fu_squash_done` output (1 bit) indicating when the squash is complete, and an internal `fu_squash_in_progress` state flag that prevents new allocations during the squash window. These signals are not included in the current interface definition, which assumes single-cycle combinational squash. Implementations targeting `numFU > 16` should define these extensions.

### 3.5 FUPool → IQ: FU Completion Output

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_complete_valid` | 1 | FUPool → IQ | Combinational | FU operation completed (latency counter reached 0) |
| `fu_complete_fu_idx` | `FUIdxWidth` | FUPool → IQ | Combinational | Index of completed FU |
| `fu_complete_inst_seqnum` | `SeqNumWidth` | FUPool → IQ | Combinational | Sequence number of completed instruction (sourced from `completionSeqNum[fu_idx]` loaded at allocation) |
| `fu_complete_free_fu` | 1 | FUPool → IQ | Combinational | **Indicative signal** (not a command): `1` = this FU is non-pipelined (per-FU flag), and the FUPool is freeing it now as part of the completion process — the IQ must **not** issue a separate `fu_free_req_valid`; `0` = this FU is pipelined (per-FU flag), and was already freed at issue time via `fu_free_req_valid` (Section 3.3) — no additional free action is needed. Derived from `completionPipelined[fu_idx]` (stored at allocation time from `fu_alloc_fu_pipelined`), which reflects the per-FU pipelined property. **Primary definition** in Section 2.8; this section provides the interface-level specification. |

**Multi-completion:** When `IssueWidth > 1` or multiple FUs complete in the same cycle, the completion output must support multiple completions. Options:

1. **Replicated interface:** `fu_complete_valid[MaxCompletions]`, `fu_complete_fu_idx[MaxCompletions]`, etc. where `MaxCompletions = numFU` (worst case: all counters reach 0 simultaneously). Practical bound: `MaxCompletions = IssueWidth` (at most `IssueWidth` FUs can be issued per cycle, so at most `IssueWidth` can complete per cycle for 1-cycle-latency ops; for longer latencies, simultaneous completion of unrelated instructions is possible but the IQ processes one completion at a time from the `instsToExecute` list).

2. **Single-completion with backpressure:** Assert `fu_complete_valid` for one completion per cycle. If multiple completions are pending, serialize them across cycles. The IQ must tolerate multi-cycle completion latency.

**Recommended approach:** Option 2 (single-completion with serialization) for simplicity. The `instsToExecute` list in gem5 is a FIFO that accepts completions at any rate and drains at `IssueWidth` per cycle.

> **Parameterized recommendation:** For implementations requiring bounded completion latency, a fixed-width completion bus with `CompletionWidth = Min(IssueWidth, numFU)` output slots per cycle is recommended as the default configuration. This handles the common case (at most `IssueWidth` completions per cycle for same-latency groups) without the full `numFU`-wide bus. Completions beyond the bus width are buffered internally and serialized across subsequent cycles. The `CompletionWidth` parameter is defined in Section 6.

> **Trade-off — replicated vs. serialized completion:** Option 1 (replicated interface) eliminates serialization latency but requires `MaxCompletions` sets of output signals and `MaxCompletions` write ports on the IQ's completion processing logic. Option 2 (single-completion serialization) minimizes interface width but introduces worst-case drain latency. A practical compromise is a **fixed-width completion bus** with `Min(IssueWidth, numFU)` slots per cycle, which handles the common case (at most `IssueWidth` completions per cycle for same-latency groups) without the full `numFU`-wide bus. Completions beyond the bus width are buffered internally and serialized across subsequent cycles.

**Worst-case drain time for single-completion serialization:** If all `numFU` completion counters reach 0 in the same cycle, the FUPool must serialize `numFU` completions across `numFU` cycles (one per cycle). For a pool with 32 FUs, this worst-case drain time is **32 cycles**. During this drain period, all 32 FUs remain in the `completionActive` state (their counters have reached 0 but the completion output has not yet been asserted for each). The FUs are freed as each completion is serialized out: non-pipelined FUs are freed when their serialized `fu_complete_valid` fires (with `fu_complete_free_fu = 1`), and pipelined FUs were already freed at issue. The IQ must have buffer space for `numFU` pending completions. This worst case is extremely rare in practice — it requires all FUs to have been issued with the same latency in the same cycle. A more practical bound is `IssueWidth × max(opLatency)` completions per cycle, since at most `IssueWidth` FUs are issued per cycle and they complete in groups by latency.

> **Completion buffer depth:** For a fixed-width completion bus with `CompletionWidth` slots, the internal completion buffer must be deep enough to hold completions that exceed the bus width in a single cycle. The worst-case buffer depth is `numFU - CompletionWidth` (all counters reach 0 simultaneously, but only `CompletionWidth` can be output per cycle). In practice, the buffer depth is bounded by `IssueWidth × max(opLatency) - CompletionWidth` since at most `IssueWidth` FUs are issued per cycle. A buffer depth of `2 × IssueWidth` is sufficient for typical configurations where `CompletionWidth = Min(IssueWidth, numFU)`, since at most `IssueWidth` completions can be generated per issue group per cycle, and the buffer needs to absorb at most one cycle's worth of overflow.

### 3.6 gem5 Function Call Mapping

**`fuPool->getUnit(opClass)` → returns `fu_idx`**

Source: [fu_pool.hh:178](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L178), [fu_pool.cc:165](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L165)

Called from `InstructionQueue::scheduleReadyInsts()` at [inst_queue.cc:920](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L920). In hardware, the `seqNum` parameter is added to the interface (Section 3.1) since the FUPool must track which instruction owns each FU.

**`fuPool->freeUnitNextCycle(fu_idx)`**

Source: [fu_pool.hh:181](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L181), [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193)

Called from:
- IQ issue for pipelined FUs at [inst_queue.cc:944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L944) and [inst_queue.cc:971](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L971)
- `processFUCompletion()` for non-pipelined FUs at [inst_queue.cc:835](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L835)

**`fuPool->processFreeUnits()` — end-of-cycle free**

Source: [fu_pool.cc:200](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L200)

Called once per cycle by the IEW stage to release all FUs scheduled for freeing. In hardware, this operation is **implicit in the clock edge** — all `unitsToBeFreed` entries are processed as synchronous register writes at the rising edge, clearing `unitBusy[fu_idx]` for each entry. No separate `fu_tick_valid` or `fu_process_frees` signal is needed from the IEW stage; the end-of-cycle free is a design invariant of the FUPool that executes automatically every cycle. The FIFO drain and `unitBusy` clears are registered updates that become visible to `getUnit()` in the following cycle (see Section 4.3 clock-edge timing).

**`fuPool->getOpLatency(opClass)` → returns `Cycles`**

Source: [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193)

Returns `maxOpLatencies[capability]`. Used by IQ to schedule `FUCompletion` events.

**`fuPool->isPipelined(opClass)` → returns `bool`**

Source: [fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198)

Returns `pipelined[capability]` (pool-level flag). In gem5, the IQ uses this to determine `FUCompletion::setFreeFU()`. In hardware, this is replaced by the per-FU `fu_alloc_fu_pipelined` signal (Section 3.2) and `completionPipelined[fu_idx]` register (Section 5.5), which use the per-FU pipelined property from `capabilityMatrix[fu_idx][opClass].pipelined` instead of the pool-level conservative flag — see Section 2.4 and Section 2.8.

**`fuPool->isCapable(opClass)` → returns `bool`** *(covered by `fu_alloc_no_capable` response)*

Source: [fu_pool.hh:166](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L166), [fu_pool.cc:156](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L156)

Returns `capabilityList[capability]`. In gem5, callers can pre-check whether the pool supports an op class before calling `getUnit()`. In hardware, this is covered by the `fu_alloc_no_capable` response signal (Section 3.2) — the IQ issues an allocation request and receives the `NoCapableFU` result if no FU supports the op class. A separate `fu_is_capable` pre-check signal is not included in the interface because the allocation response already provides this information in the same cycle, and the IQ's `NoNeedFU` pre-check (Section 2.6) handles the common case of instructions that don't need an FU.

**`fuPool->isDrained()` → returns `bool`** *(simulation-only, omitted from hardware spec)*

Source: [fu_pool.hh:203](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L203), [fu_pool.cc:247](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L247)

Returns `true` when all FUs are free (`!unitBusy[i]` for all `i`). This is a simulation drain method used by gem5's `Drainable` interface for checkpointing and CPU switching. It has no hardware equivalent — hardware does not need to "drain" for simulation purposes. Omitted from the hardware spec interfaces and data structures. See Section 7.9 for rationale.

**`fuPool->size()` → returns `int`** *(compile-time constant in hardware)*

Source: [fu_pool.hh:187](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L187)

Returns `numFU` (the total number of FU instances). In hardware, `numFU` is a compile-time configuration constant derived from the `FUList` parameter — no runtime `size()` method or signal is needed.

**`fuPool->dump()`** *(debug-only, omitted from hardware spec)*

Source: [fu_pool.hh:190](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L190), [fu_pool.cc:212-244](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L212)

Prints FU pool state (free/busy lists with FU names) to `std::cout`. Debug-only method with no hardware equivalent. If hardware debug visibility is needed, the `unitBusy` vector and completion counter state can be exposed as scan-readable debug registers.

**`funcUnits[]` vector** *(simulation metadata, not needed in hardware)*

Source: [fu_pool.hh:132](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L132)

In C++, `funcUnits` is a `std::vector<FuncUnit*>` storing per-FU `FuncUnit` objects with `opLatencies[]`, `pipelined[]`, `capabilityList`, and `name` fields. It is used only by `dump()` for debug output and by the constructor for template duplication. In hardware, all per-FU capability data is encoded in the `capabilityMatrix` ROM (Section 5.1) — the `funcUnits` vector has no hardware equivalent. The FU name strings are simulation-only metadata.

### 3.7 PyMTL3 Interface Definition Discrepancies

The PyMTL3 interface definition file ([`iq_fu_pool_ifc.py`](../../pymtl3/o3/interfaces/iq_fu_pool_ifc.py)) has several known discrepancies with this block spec and the top-level spec (Section 3.3.7). These should be resolved in the PyMTL3 model to match the spec:

| Discrepancy | PyMTL3 File | Block Spec / Top-Level Spec | Impact |
|-------------|-------------|----------------------------|--------|
| `fu_alloc_no_need` present in `FUPoolToIQResp` | Line 57 | Removed — `NoNeedFU` is IQ-determined (Section 2.6, Section 7.4) | Stale signal; IQ should not expect this from FUPool |
| `fu_op_pipelined` naming | Line 61 | Renamed to `fu_alloc_fu_pipelined` (per-FU flag, Section 3.2) | Naming inconsistency; semantics changed from pool-level to per-FU |
| `fu_free_next_cycle` present in `IQFUPoolReq` | Line 29 | Removed from block spec — was always `1`, deferred-free is now an implicit invariant (Section 3.3) | Redundant signal; PyMTL3 model should be updated to remove it |
| `fu_alloc_inst_seqnum` missing from `IQFUPoolReq` | Not present | Required IQ→FUPool input (Section 3.1) | FUPool cannot track completion seqnums or perform squash matching |
| `fu_squash_valid` / `fu_squash_seqnum` missing from `IQFUPoolReq` | Not present | Required IQ→FUPool inputs (Section 3.4) | FUPool cannot perform eager-free squash |
| `fu_actual_latency` missing from `FUPoolToIQResp` | Not present | Required FUPool→IQ output (Section 3.2) | IQ cannot use per-FU latency for tighter wakeup scheduling |
| `OpClassWidth = 5` in `params.py` | params.py line 26 | `OpClassWidth = ceil(log2(Num_OpClasses)) = 7` bits for ~80 ARM op classes (Section 6) | 5 bits can only encode 32 op classes; op classes ≥ 32 would cause `NoCapableFU` errors |

---

## 4. Timing

### 4.1 Allocation Path (IQ → FUPool → IQ)

| Event | Cycle | Notes |
|-------|-------|-------|
| IQ asserts `fu_alloc_req_valid` + `fu_alloc_op_class` + `fu_alloc_inst_seqnum` | N | Combinational request |
| FUPool responds `fu_alloc_fu_idx` / `fu_alloc_busy` / `fu_alloc_no_capable` | N | Combinational response (same cycle) |
| FUPool sets `unitBusy[fu_idx] ← true` | N | Same cycle as allocation |
| FUPool stores `completionSeqNum[fu_idx] ← seqNum` | N | Same cycle as allocation |
| FUPool stores `completionPipelined[fu_idx] ← capabilityMatrix[fu_idx][opClass].pipelined` | N | Same cycle as allocation; per-FU pipelined flag for `fu_complete_free_fu` derivation |
| IQ uses `fu_alloc_fu_idx` and `fu_alloc_fu_pipelined` to tag instruction | N | IQ records FU index and per-FU pipelined flag for later freeing or completion tracking |
| IQ issues `fu_free_req_valid` for pipelined/1-cycle FUs | N | Same cycle as allocation — frees FU at end of cycle |
| IQ schedules `FUCompletion` event for multi-cycle FUs | N | Event fires at `clockEdge(opLatency - 1)` |

**Allocation is a same-cycle combinational operation.** The circular queue traversal, busy-bit check, busy-bit set, and seqnum register write all complete within one clock cycle.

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

**Clock-edge timing:** `processFreeUnits()` takes effect at the next rising clock edge — the `unitBusy` clears are registered updates that become visible to `getUnit()` in the following cycle. In hardware, this means the `unitBusy` clear is a synchronous register write at the rising edge of cycle N+1, making the freed FU visible as `unitBusy[fu_idx] = false` in cycle N+1.

### 4.4 Squash Timing (Full Pipeline Flush)

| Event | Cycle | Notes |
|-------|-------|-------|
| Backward bus asserts `bc_iew_squash[tid]` | N | Squash detected by IQ |
| IQ asserts `fu_squash_valid` + `fu_squash_seqnum` | N | Combinational — same cycle as backward bus. **Full pipeline flush only** — for per-thread squashes in SMT, the IQ must not assert `fu_squash_valid` (see Section 2.9) |
| FUPool clears `completionActive` and `unitBusy` for squashed FUs | N | Combinational — same cycle as squash request |
| Squashed FUs available for re-allocation | N+1 | Freed FUs are visible to `getUnit()` next cycle |
| `fu_complete_valid` must not be asserted for squashed FUs | N | Completion counters cleared before they can fire; squash takes priority over completion in the same cycle (see Section 3.4) |

**Squash is a same-cycle operation for full pipeline flushes.** The FUPool clears all squashed FU state combinationally in the same cycle as the squash request. This is the eager-free policy — FU resources are released immediately rather than waiting for completion counters to elapse. For per-thread squashes in SMT systems, the IQ does not use `fu_squash_valid` and instead ignores completions for squashed instructions (see Section 2.9).

### 4.5 Timing Summary Table

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| IQ → FUPool | `fu_alloc_req_*` | Combinational (same-cycle) | Circular queue read + busy-bit check is a simple combinational path |
| FUPool → IQ | `fu_alloc_resp_*`, `fu_op_*` | Combinational (same-cycle) | Must provide FU index and latency in same cycle as request |
| IQ → FUPool | `fu_free_req_*` | Combinational (same-cycle) | Append to `unitsToBeFreed` list; actual free deferred to `processFreeUnits()` |
| IQ → FUPool | `fu_squash_*` | Combinational (same-cycle) | Eager-free requires immediate state clearing |
| FUPool → IQ | `fu_complete_*` | Combinational (same cycle as counter reaches 0) | Completion counter zero-detect is combinational; output asserted in same cycle |

### 4.6 Simultaneous Event Arbitration

Three state-mutating inputs can fire in the same cycle: allocation (`getUnit`), end-of-cycle free (`processFreeUnits`), and squash (`fu_squash_valid`). Their interactions are determined by data dependencies, not by a priority encoder:

| Simultaneous Events | Order of Effect | Result |
|---------------------|-----------------|--------|
| `getUnit` sets `unitBusy[fu] ← 1` and `freeUnitNextCycle` adds `fu` to `unitsToBeFreed` (pipelined/1-cycle issue) | Allocation in cycle N, `processFreeUnits` at end of cycle N | FU busy in cycle N, free in cycle N+1. Correct — same-cycle visibility rule (Section 2.3). |
| `getUnit` sets `unitBusy[fu] ← 1` and `fu_squash_valid` matches `completionSeqNum[fu]` | Squash evaluated combinationally in cycle N | Eager free in cycle N (squash wins, FU free in cycle N+1). Correct — squash takes priority over allocation. |
| `fu_complete_valid` fires and `fu_squash_valid` matches same FU | Squash evaluated first; `completionActive` cleared | `fu_complete_valid` suppressed (gated by `!squash_match[fu]`). Correct — squash wins over completion (Section 3.4). |
| `freeUnitNextCycle` adds `fu` in cycle N and `fu_squash_valid` matches `completionSeqNum[fu]` in cycle N | Squash eager-frees `unitBusy[fu]` in cycle N; `processFreeUnits` at end of N runs the `filter`, which sees `unitBusy[fu] == 0` and drops the pending entry | No double-free, no FU leak. Correct — filter removes eagerly-freed entries. |
| `processFreeUnits` drains `unitsToBeFreed` and squash adds new eager-frees in the same cycle | Squash writes `unitBusy[fu] ← 0`; `processFreeUnits` runs the `filter` after squash settles | Filter sees the updated `unitBusy` and drops the squash-freed entries. Correct — filter evaluation ordering (Section 3.4). |

No FSM is needed for this arbitration — it falls out of the dataflow if the squash loop runs **before** the `unitsToBeFreed` filter and the end-of-cycle free, which is what the spec mandates (Section 3.4).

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

This is a **read-only** structure after construction. It is indexed by `(fu_idx, opClass)` to look up the latency and pipelined property of a specific FU for a specific op class. The lookup is **combinational** — the matrix is implemented as a ROM (read-only memory) that can be read in the same cycle as the allocation request. The `fu_alloc_fu_pipelined` output signal (Section 3.2) is derived combinationally from `capabilityMatrix[fu_idx][opClass].pipelined` at allocation time, and the per-FU completion counter is loaded from `capabilityMatrix[fu_idx][opClass].opLatency` (not the pool-level `maxOpLatencies`, see Section 7.6).

### 5.2 Per-Op-Class Circular Queues (`FUIdxQueue`)

```
FUIdxQueue[Num_OpClasses]:
    Each queue:
        funcUnitsIdx : array[FUQueueDepth] of unsigned<FUIdxWidth>  // Fixed-size array of FU indices with this capability
        idx          : unsigned<ceil(log2(FUQueueDepth))>           // Current head pointer (advances on each getFU())
        size         : unsigned<ceil(log2(numFU + 1))>              // Number of valid entries in this queue (≤ FUQueueDepth)
```

**Depth parameter — `FUQueueDepth`:**

In gem5's C++ implementation, `FUIdxQueue` uses `std::vector<int>` (dynamically sized). In hardware, each queue must be a fixed-size array. The depth of each per-op-class queue equals the number of FU instances supporting that op class, which varies per op class. Two approaches:

| Approach | `FUQueueDepth` | Area | Notes |
|----------|----------------|------|-------|
| **Uniform (recommended)** | `numFU` | `Num_OpClasses × numFU × FUIdxWidth` | All queues allocated to maximum depth. Wastes area for op classes with few FUs, but simplifies design — all queues have identical structure and the `idx` pointer width is uniform (`ceil(log2(numFU))`). The `size` field per queue tracks valid entries. |
| **Per-op-class** | `fuCountPerOpClass[opClass]` (actual count) | `Σ(fuCountPerOpClass[c]) × FUIdxWidth` | Each queue sized to its exact entry count. Saves area but requires per-queue depth parameterization and variable-width `idx` pointers. Only worthwhile when `numFU` is large and most op classes have very few FUs. |

**Recommended:** Uniform depth of `numFU`. The area overhead is modest: for `numFU = 8` and `Num_OpClasses = 80`, the total storage is `80 × 8 × 3 = 1920 bits` (240 bytes), which is negligible compared to the `capabilityMatrix` (`8 × 80 × ~7 = 4480 bits`). The `size` field per queue ensures only valid entries are traversed during `getUnit()`.

**Depth derivation at construction time:**

```
fuCountPerOpClass[opClass] = 0 for all opClasses
for each FUDesc in FUList:
    for each OpDesc in FUDesc.opDescList:
        fuCountPerOpClass[OpDesc.opClass] += FUDesc.count

FUQueueDepth = numFU   // (uniform approach)
// For each opClass c:
//   fuPerCapList[c].size = fuCountPerOpClass[c]
//   fuPerCapList[c].funcUnitsIdx[0..size-1] populated by addFU()
//   fuPerCapList[c].funcUnitsIdx[size..FUQueueDepth-1] = don't care
```

**Operations:**

| Operation | Latency | Description |
|-----------|---------|-------------|
| `addFU(fu_idx)` | O(1) | Append FU index to queue at position `size`, increment `size` (construction only) |
| `getFU()` | O(1) | Return FU at `funcUnitsIdx[idx]`, advance `idx ← (idx + 1) % size` (circular within valid entries) |

**Key property:** `getFU()` does **not** check `unitBusy`. The caller (`getUnit()`) is responsible for iterating until a free FU is found or the queue wraps around. The circular advance is modulo `size` (valid entries), not `FUQueueDepth` (array capacity), ensuring the pointer never indexes into don't-care entries.

**Unused entries:** For op classes with fewer FUs than `FUQueueDepth`, the entries `funcUnitsIdx[size..FUQueueDepth-1]` are **don't-care** — they are never accessed by `getFU()` (which wraps modulo `size`) and need not be initialized. Only the `size` field and the first `size` entries of `funcUnitsIdx` are functionally meaningful.

### 5.3 Per-FU State

```
unitBusy[0..numFU-1] : bool
    Set on allocation (getUnit), cleared on end-of-cycle free (processFreeUnits) or squash
    In hardware, implemented as a flat 1-bit-per-FU register file, not bit-packed storage.
    The C++ uses std::vector<bool> for memory efficiency, but hardware requires flat
    storage for write-port parallelism: IssueWidth parallel writes at different FU indices
    require independent bit-cell write enables, which is not feasible with bit-packed
    storage.

unitsToBeFreed : FIFO of unsigned<FUIdxWidth>, depth numFU
    List of FU indices to free at end of current cycle
    Populated by freeUnitNextCycle(), drained by processFreeUnits()
    Filtered on squash (Section 3.4)
    Depth justification: at most numFU entries can be pending simultaneously,
    because each FU can appear at most once — freeUnitNextCycle() asserts
    unitBusy[fu_idx] (Section 2.3), preventing duplicate entries for the
    same FU. Since there are numFU FUs total, the FIFO depth of numFU is
    sufficient for the worst case where all FUs are freed in the same cycle.
    Hardware implementation: use FIFO order for deterministic freeing. C++ uses
    LIFO (back()/pop_back() at [fu_pool.cc:202-204](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L204))
    for O(1) vector removal simplicity — the order is semantically irrelevant
    since all entries are freed unconditionally. Hardware uses FIFO for
    deterministic, predictable freeing order; see Section 7.3)
```

### 5.4 Pool-Level Summary Arrays

```
maxOpLatencies[0..Num_OpClasses-1] : Cycles
    Maximum op latency across all FUs for each op class
    Read-only after construction

pipelined[0..Num_OpClasses-1] : bool
    false if any FU for this op class is non-pipelined
    Read-only after construction
    Conservative summary; the hardware FUPool uses per-FU pipelined tracking
    (completionPipelined, Section 5.5) for fu_complete_free_fu derivation (Section 2.8).
    This pool-level array is retained for informational purposes.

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
    Width derivation: LatencyWidth = ceil(log2(max(maxOpLatencies[c] for all c)))
    where maxOpLatencies[c] is the pool-level maximum latency for op class c.
    The counter must accommodate the value (max_opLatency - 1), so the width
    is determined by the largest op latency across the entire FU pool configuration.
    Example: if max latency is 32 cycles, LatencyWidth = ceil(log2(32)) = 5 bits.

completionActive[0..numFU-1] : bool
    true while counter is counting down (FU is executing a multi-cycle op)
    Cleared on completion (counter reaches 0) or squash

completionSeqNum[0..numFU-1] : unsigned<SeqNumWidth>
    Sequence number of the instruction using this FU
    Set at allocation time from fu_alloc_inst_seqnum input (Section 3.1)
    Output on completion via fu_complete_inst_seqnum (Section 3.5)
    Used for squash matching against fu_squash_seqnum (Section 3.4)
    Retention note: completionSeqNum[fu_idx] retains its value after completion
    until overwritten by the next allocation. Stale values are harmless because
    completionActive[fu_idx] = false gates all reads (completion output and
    squash matching). For 1-cycle ops, the register is still set at allocation
    time for squash identification purposes (see Section 2.5).

completionPipelined[0..numFU-1] : bool
    Per-FU pipelined flag for the currently executing operation
    Set at allocation time from capabilityMatrix[fu_idx][opClass].pipelined
    (sourced from fu_alloc_fu_pipelined output, Section 3.2)
    Used to derive fu_complete_free_fu at completion time (Section 2.8):
      completionPipelined[fu_idx] = true  → fu_complete_free_fu = 0 (FU freed at issue)
      completionPipelined[fu_idx] = false → fu_complete_free_fu = 1 (FU freed at completion)
    Cleared on completion (for non-pipelined FUs) or squash
    Retention note: For pipelined FUs freed at issue, completionPipelined[fu_idx]
    is never explicitly cleared on normal completion — it retains its value from
    allocation until overwritten by the next allocation or cleared by squash. This
    is functionally safe because completionActive[fu_idx] = false gates all reads
    (completion output and squash matching). For non-pipelined FUs, the register
    is cleared in the same cycle as fu_complete_valid assertion (combinational
    clear concurrent with the completion output).
    This register enables per-FU pipelined tracking, replacing the C++ pool-level
    pipelined[opClass] flag for fu_complete_free_fu derivation (see Section 2.4)
```

> **Area estimate:** The per-FU completion state registers consume `numFU × (LatencyWidth + 1 + SeqNumWidth + 1)` bits. For a typical configuration with `numFU = 8`, `LatencyWidth = 5`, and `SeqNumWidth = 48`, this is `8 × (5 + 1 + 48 + 1) = 440` bits. For a larger pool with `numFU = 32` and `SeqNumWidth = 64`, this is `32 × (5 + 1 + 64 + 1) = 2272` bits (~284 bytes). The `SeqNumWidth` dominates the area; if sequence number comparison can be truncated (e.g., using only the lower 16 bits for squash comparison within a reasonable pipeline depth window), the area can be significantly reduced.

> **SeqNum width optimization:** The `completionSeqNum` registers dominate the per-FU completion state area. For squash comparison, only a window of in-flight sequence numbers is relevant — the difference between the youngest and oldest in-flight instruction is bounded by `IssueWidth × max_pipeline_depth`. Truncating `completionSeqNum` to the lower 16–20 bits for squash comparison (with wrap-around handling) would reduce area from `numFU × 48` bits to `numFU × 16` bits, a ~3× reduction in `completionSeqNum` storage. The full-width `SeqNumWidth` is only needed for the `fu_complete_inst_seqnum` output, which could use a separate full-width register indexed by FU (or the IQ could maintain its own FU-to-seqNum mapping).

**Concrete truncation scheme:** Use a 16-bit truncated `completionSeqNumTrunc[fu_idx]` register for squash comparison alongside the full-width `completionSeqNum[fu_idx]` register for completion output. At allocation, both are written: `completionSeqNum[fu_idx] ← seqNum` and `completionSeqNumTrunc[fu_idx] ← seqNum[15:0]`. The squash comparison uses the truncated value with wrap-around: `completionSeqNumTrunc[fu_idx] - fu_squash_seqnum_trunc` (unsigned subtraction) is compared against a threshold `MaxInFlightSeqNum` (e.g., 2^15 = 32768). If the difference is less than the threshold, the FU belongs to a younger instruction and should be squashed. This handles wrap-around correctly as long as the number of in-flight instructions never exceeds the threshold, which is guaranteed by `IssueWidth × max_pipeline_depth < 2^15` for typical configurations. The `fu_squash_seqnum` input is also truncated to 16 bits for this comparison. Area savings: `numFU × (SeqNumWidth - 16)` bits, e.g., `32 × (48 - 16) = 1024` bits saved for `numFU = 32`.

### 5.6 Internal State Summary

| State Element | Type | Depth | Width | Read Ports | Write Ports |
|--------------|------|-------|-------|------------|-------------|
| `capabilityMatrix` | ROM (read-only after init) | `numFU × Num_OpClasses` | 1 + `LatencyWidth` + 1 | `IssueWidth` (parallel allocation lookups) | 0 (static) |
| `capabilityList` | Register (read-only after init) | `Num_OpClasses` | 1 | `IssueWidth` | 0 (static) |
| `maxOpLatencies` | Register (read-only after init) | `Num_OpClasses` | `LatencyWidth` | `IssueWidth` | 0 (static) |
| `pipelined` | Register (read-only after init) | `Num_OpClasses` | 1 | `IssueWidth` | 0 (static) |
| `fuPerCapList[c].funcUnitsIdx` | ROM (read-only after init) | `Num_OpClasses × FUQueueDepth` | `FUIdxWidth` | `IssueWidth` (parallel allocation lookups) | 0 (static) |
| `fuPerCapList[c].size` | ROM (read-only after init) | `Num_OpClasses` | `ceil(log2(numFU + 1))` | `IssueWidth` | 0 (static) |
| `fuPerCapList[c].idx` | Register | `Num_OpClasses` | `ceil(log2(FUQueueDepth))` | `IssueWidth` | `IssueWidth` (advanced on each `getFU()`) |
| `unitBusy` | Register file | `numFU` | 1 | `IssueWidth` (busy check in `getUnit()`) | `IssueWidth` (set on alloc) + `numFU` (clear on free) + `numFU` (clear on squash) |
| `unitsToBeFreed` | FIFO | `numFU` (worst case) | `FUIdxWidth` | 1 (drain in `processFreeUnits()`) | `IssueWidth` (enqueue from `freeUnitNextCycle()`) |
| `completionCounter` | Register file | `numFU` | `LatencyWidth` | `numFU` (decrement + zero check) | `IssueWidth` (load at issue) + `numFU` (decrement) + `numFU` (clear on squash) |
| `completionActive` | Register file | `numFU` | 1 | `numFU` | `IssueWidth` (set at issue) + `numFU` (clear at completion) + `numFU` (clear on squash) |
| `completionSeqNum` | Register file | `numFU` | `SeqNumWidth` | `numFU` (squash comparison + completion output) | `IssueWidth` (set at issue) |
| `completionPipelined` | Register file | `numFU` | 1 | `numFU` (completion output for `fu_complete_free_fu`) | `IssueWidth` (set at issue) + `numFU` (clear at completion) + `numFU` (clear on squash) |

> **Write port note:** The write port counts for `unitBusy`, `completionActive`, `completionCounter`, and `completionPipelined` include `numFU` ports for squash and `numFU` ports for end-of-cycle free/completion clears. These are worst-case counts — in practice, squash writes are gated by `fu_squash_valid` (they do not fire unless a squash is asserted), and end-of-cycle free writes only touch FUs whose `unitBusy` is `true`. A real implementation would time-multiplex the squash and free paths rather than providing `IssueWidth + 2 × numFU` independent write ports. The squash and free writes are also idempotent with each other in the same cycle (both clear `unitBusy`), so there is no write conflict.

> **Recommended write port budget:** For a practical implementation, the following port budget is recommended: (1) **1 write port for allocation**, time-multiplexed across `IssueWidth` allocation requests (each allocation targets a different FU index, so no write conflict — the multiplexing adds at most 1 cycle of issue latency for the second same-op-class allocation in a cycle, which can be avoided by the free-list bitmap approach, see Section 2.2). (2) **1 write port for end-of-cycle free and squash**, shared between `processFreeUnits()` and eager-free squash, with squash having priority. Since squash and free both clear `unitBusy` (idempotent), sharing a single port is safe — squash writes take priority, and any free writes for the same FU are redundant. This reduces the total write ports from `IssueWidth + 2 × numFU` to `2` per register file, at the cost of serializing squash and free operations within the end-of-cycle phase.

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Defined In |
|-----------|-------------|---------------|------------|
| `NumFUs` | Total number of FU instances in the pool | 8–32 | CPU configuration (`FUList` parameter) |
| `FUQueueDepth` | Depth of each per-op-class circular queue (`fuPerCapList[c].funcUnitsIdx`). Uniform approach: `FUQueueDepth = numFU`. Per-op-class approach: `fuCountPerOpClass[opClass]` (actual count per op class). | `numFU` (uniform) | Section 5.2 |
| `Num_OpClasses` | Number of operation classes | ISA-dependent (gem5 ARM: ~80) | Parent spec Section 5.7; [op_class.hh](file:///home/cp/gem5/src/cpu/op_class.hh) |
| `OpClassWidth` | Bit width of op class selector | `ceil(log2(Num_OpClasses))` | Parent spec Section 3.3.7 |
| `FUIdxWidth` | Bit width of FU index | `ceil(log2(NumFUs))` | Parent spec Section 3.3.7 |
| `LatencyWidth` | Bit width of operation latency counter | `ceil(log2(max(maxOpLatencies[c] for all c)))` — typically 4–6 bits. Determined by the largest op latency across the entire FU pool configuration. See Section 5.5 for derivation. | Parent spec Section 3.3.7 |
| `IssueWidth` | Maximum instructions issued per cycle (drives parallel allocation) | 2–4 | Parent spec Section 5.7 |
| `CompletionWidth` | Number of completion output slots per cycle. `Min(IssueWidth, numFU)` for fixed-width bus; 1 for single-completion serialization. | `Min(IssueWidth, numFU)` | Section 3.5 |
| `maxOpLatencies[c]` | Per-op-class maximum operation latency | 1–32 cycles (typical) | Derived from `FUList` configuration |
| `pipelined[c]` | Per-op-class pool-level pipelined flag (conservative summary; hardware uses per-FU `completionPipelined` for `fu_complete_free_fu`) | `true` for ALUs, `false` for dividers | Derived from `FUList` configuration |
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
| Per-FU latency | Each `FuncUnit` stores per-opClass latency in `opLatencies[opClass]` ([func_unit.hh:102](file:///home/cp/gem5/src/cpu/func_unit.hh#L102)) | Hardware must use per-FU latency for the completion counter, not the pool-level maximum. The pool-level `maxOpLatencies` is only used by the IQ for scheduling decisions. The FUPool loads the completion counter from `capabilityMatrix[fu_idx][opClass].opLatency` (the per-FU, per-opClass latency) at issue time, which may be shorter than `maxOpLatencies[opClass]`. This means a non-pipelined FU with a shorter-than-maximum latency will complete and be freed earlier than the IQ's worst-case schedule expects. The IQ must use `fu_complete_valid` as the authoritative completion signal (see Section 2.5 completion timing guarantee), not `fu_op_latency`. |

> **Note on `fu_op_latency` vs completion counter latency:** The `fu_op_latency` output signal (Section 3.2) returns `maxOpLatencies[opClass]` for the IQ's use in scheduling. The FUPool's internal completion counter uses the actual per-FU latency from `capabilityMatrix[fu_idx][opClass].opLatency`, which may differ. This is a deliberate improvement over gem5, where `maxOpLatencies` is used for both scheduling and the FUCompletion event timing — meaning gem5 may hold non-pipelined FUs busy longer than necessary if the allocated FU has a shorter latency than the pool maximum. The `fu_actual_latency` output signal (Section 3.2) exposes the per-FU latency to the IQ, enabling tighter wakeup scheduling.

**Summary of latency signal relationships:** The FUPool exposes two latency signals with different semantics: (1) `fu_op_latency` (Section 3.2) reports the pool-level `maxOpLatencies[opClass]` — a conservative upper bound for IQ scheduling. (2) `fu_actual_latency` (Section 3.2) reports the per-FU `capabilityMatrix[fu_idx][opClass].opLatency` — the actual latency of the allocated FU instance, which is the same value used by the FUPool's internal completion counter. The `fu_complete_valid` signal (Section 3.5) fires when the per-FU counter reaches 0, which is always at cycle N + `fu_actual_latency` - 1 (may be earlier than `fu_op_latency` suggests). The IQ must use `fu_complete_valid` as the authoritative completion signal (Section 2.5, constraint 12 in Section 8), not `fu_op_latency`. The `fu_actual_latency` signal enables the IQ to schedule tighter wakeups for dependent instructions when the actual latency is shorter than `maxOpLatencies`.

### 7.7 Per-FU Pipelined Tracking vs Pool-Level Flag

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Pipelined flag source | Pool-level `pipelined[opClass]` via `fuPool->isPipelined(opClass)` ([fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198)) | Per-FU `capabilityMatrix[fu_idx][opClass].pipelined` via `fu_alloc_fu_pipelined` signal and `completionPipelined[fu_idx]` register |
| `fu_complete_free_fu` derivation | From pool-level flag: `false` if any FU for op class is non-pipelined | From per-FU flag: reflects the actual pipelined property of the allocated FU instance |
| Mixed FU pools | Conservative — all FUs for an op class treated as non-pipelined if any is non-pipelined | Accurate — pipelined FUs freed at issue, non-pipelined FUs freed at completion, even within the same op class |
| Throughput impact | Pipelined FUs in mixed pools cannot issue back-to-back (busy for full `opLatency`) | Pipelined FUs in mixed pools can issue back-to-back (busy for 1 cycle) |
| Implementation cost | None — single bool per op class | 1-bit `completionPipelined` register per FU + 1-bit `fu_alloc_fu_pipelined` output signal |

### 7.8 Eager-Free Squash vs gem5 Lazy Free

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Squash FU handling | No explicit FUPool squash. FUCompletion events for squashed instructions still fire at their scheduled time; non-pipelined FUs are freed lazily via `freeUnitNextCycle()` when the completion event processes. The IQ's `resetState()` ([inst_queue.cc:491-528](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L491)) clears IQ-internal state but does **not** clear FUPool state. | Eager-free via `fu_squash_valid` + `fu_squash_seqnum` (Section 3.4) for **full pipeline flushes only**. For per-thread squashes in SMT systems, the IQ must not use `fu_squash_valid` and must instead ignore completions for squashed instructions (matching C++ behavior). See Section 2.9 for details. |
| Resource availability | Squashed FUs remain busy until their completion events fire, wasting FU cycles | Full-flush squashed FUs are freed immediately, available for re-allocation next cycle. Per-thread squashed FUs remain busy until completion (same as C++). |
| Squash interface | None — FUPool has no squash method | `fu_squash_valid` + `fu_squash_seqnum` input signals (full pipeline flushes only) |
| Completion suppression | Squashed instruction completions still fire; IQ must check `isSquashedInIQ()` to ignore them | Full-flush: `fu_complete_valid` is never asserted for squashed FUs because counters are cleared. Per-thread: completions fire normally; IQ ignores them. |

### 7.9 `isDrained()` — Simulation-Only Method Omitted from Hardware Spec

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Method | `FUPool::isDrained()` at [fu_pool.hh:203](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L203), [fu_pool.cc:247](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L247) | Omitted — no hardware equivalent |
| Purpose | Returns `true` when all FUs are free (`!unitBusy[i]` for all `i`). Used by gem5's `Drainable` interface to determine when the simulation can safely checkpoint or switch CPUs. | Not applicable — hardware has no concept of simulation drain |
| Semantics | Part of gem5's `SimObject::drain()` protocol. Called during `drain()` to ensure all in-flight operations have completed before taking a checkpoint or handing off to a different CPU model. | The hardware FUPool's `unitBusy` vector is always accessible internally; an external "are all FUs free?" query could be implemented as a NOR reduction of `unitBusy[]` if needed for debug, but this is not a functional requirement |
| Hardware alternative | N/A | If a "drain" signal is needed for power gating or clock gating (all FUs idle → safe to gate), it maps to `~(|unitBusy)` — a simple NOR reduction of the busy vector. This is an implementation detail, not a spec interface. |

### 7.10 `seqNum` Parameter Added to `getUnit()`

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| `getUnit()` signature | `getUnit(OpClass capability)` at [fu_pool.hh:178](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L178) — takes only `OpClass`, returns `fu_idx` | `getUnit(opClass, seqNum)` — takes both `OpClass` and `seqNum`, returns `fu_idx` |
| FU-to-instruction mapping | Managed externally by the IQ via `FUCompletion` event objects ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)), which carry the instruction pointer, FU index, and FUPool pointer | Managed internally by the FUPool via `completionSeqNum[fu_idx]` register (Section 5.5), stored at allocation time from `fu_alloc_inst_seqnum` input (Section 3.1) |
| Completion identification | `FUCompletion::process()` calls `processFUCompletion(inst, fuPool, fuIdx)` with the instruction pointer — no seqnum needed in the FUPool | `fu_complete_valid` + `fu_complete_inst_seqnum` output signals (Section 3.5) — the FUPool identifies the completed instruction by its seqnum |
| Squash matching | No FUPool squash interface; the IQ handles squash internally by ignoring completions for squashed instructions | `completionSeqNum[fu_idx] > fu_squash_seqnum` comparison in squash pseudocode (Section 3.4) — the FUPool uses the stored seqnum to identify which FUs to eagerly free |

**Rationale:** In gem5's event-driven model, the `FUCompletion` event object carries the instruction pointer directly, so the FUPool does not need to know which instruction owns each FU. In hardware, passing the instruction pointer through the FUPool is impractical — instead, the sequence number is stored in a per-FU register at allocation time. This enables the FUPool to: (1) identify the completed instruction via `fu_complete_inst_seqnum` without the IQ maintaining a separate FU-to-instruction mapping, and (2) match FUs against the squash seqnum for eager-free squash (Section 3.4). The `fu_alloc_inst_seqnum` input signal (Section 3.1) carries the seqnum from the IQ to the FUPool at allocation time.

### 7.11 Per-FU Completion State Registers

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Completion tracking | `FUCompletion` event objects ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)) — heap-allocated `Event` objects scheduled via `cpu->schedule()` at `clockEdge(opLatency - 1)`. Each event carries `inst`, `fuPool`, `fuIdx`, and `freeFU` fields. | Per-FU register file: `completionCounter[numFU]`, `completionActive[numFU]`, `completionSeqNum[numFU]`, `completionPipelined[numFU]` (Section 5.5) |
| Storage type | Variable-count heap allocations — `O(outstanding_ops)` event objects, auto-deleted after firing | Fixed register file — `O(numFU)` registers with deterministic area. Area estimate: `numFU × (LatencyWidth + 1 + SeqNumWidth + 1)` bits (Section 5.5) |
| Multi-completion | Multiple events may fire in the same tick; processed sequentially by the event queue | Multiple counters may reach 0 simultaneously; serialized via single-completion output or fixed-width completion bus with `CompletionWidth` slots (Section 3.5) |
| `freeFU` flag | `FUCompletion::freeFU` bool field ([inst_queue.hh:203](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L203)), set via `setFreeFU()` when the pool-level `isPipelined(opClass)` returns `false` | `completionPipelined[fu_idx]` register, loaded from per-FU `capabilityMatrix[fu_idx][opClass].pipelined` at allocation time. Derives `fu_complete_free_fu` output signal (Section 2.8) |
| Instruction identification | `FUCompletion::inst` DynInstPtr field — direct pointer to the executing instruction | `completionSeqNum[fu_idx]` register — sequence number of the owning instruction, output via `fu_complete_inst_seqnum` on completion (Section 3.5) |

**Rationale:** gem5's event-driven completion model does not translate directly to hardware — heap-allocated event objects with instruction pointers have no hardware equivalent. The per-FU register file approach provides: (1) deterministic area (fixed `numFU` entries regardless of outstanding operations), (2) cycle-accurate timing (counter decrement each cycle, zero-detect for completion), (3) self-contained completion identification (seqnum register eliminates the need for the IQ to maintain a separate FU-to-instruction mapping), and (4) per-FU pipelined tracking (Section 7.7) via the `completionPipelined` register. This is a fundamental architectural change from event-driven simulation to cycle-accurate hardware counters, and is the most significant hardware addition in the FUPool spec.

### 7.12 Per-FU Latency Exposure via `fu_actual_latency`

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Latency reporting | `getOpLatency(opClass)` returns `maxOpLatencies[opClass]` only ([fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193)). No per-FU latency is exposed to the IQ. | Two latency signals: `fu_op_latency` (pool-level `maxOpLatencies[opClass]`, same as gem5) and `fu_actual_latency` (per-FU `capabilityMatrix[fu_idx][opClass].opLatency`). |
| IQ scheduling | Uses `maxOpLatencies` for FUCompletion event scheduling ([inst_queue.cc:929](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L929)). Conservative — always schedules at worst-case latency. | IQ can use `fu_actual_latency` for tighter wakeup scheduling — dependent instructions can be woken up earlier when the actual latency is shorter than `maxOpLatencies`, improving instruction-level parallelism. |
| Hardware cost | None — single function call | One additional `LatencyWidth`-wide output bus. The FUPool already computes per-FU latency internally for its completion counter (loaded from `capabilityMatrix[fu_idx][opClass].opLatency`), so exposing it is nearly free. |

**Rationale:** In gem5, `maxOpLatencies` is used for both scheduling and FUCompletion event timing, meaning completions always fire at the expected time. The hardware spec's per-FU completion counter (Section 7.11) already uses per-FU latency internally, which may cause completions earlier than `maxOpLatencies` suggests. The `fu_actual_latency` signal makes this per-FU latency visible to the IQ, enabling it to schedule wakeups at the actual completion time rather than the worst-case time. This improves instruction-level parallelism for mixed-latency FU pools without additional hardware cost beyond one output bus.

---

## 8. Functional Correctness Constraints

1. **No double-allocation:** An FU must not be allocated to two instructions simultaneously. The `unitBusy[fu_idx]` flag prevents this — `getUnit()` only returns FUs where `unitBusy == false`, and sets `unitBusy ← true` before returning.

2. **No premature free:** An FU must not be freed while an operation is still in progress. For pipelined FUs, this is guaranteed by freeing at issue time (the FU pipeline accepts the operation immediately). For non-pipelined FUs, this is guaranteed by freeing only upon `FUCompletion` (counter reaches 0).

3. **No free without allocation:** `freeUnitNextCycle(fu_idx)` asserts `unitBusy[fu_idx] == true`. Calling it on an already-free FU is a fatal error.

4. **Round-robin liveness:** The circular queue must eventually serve all FUs of a given capability. The `getUnit()` loop terminates when the queue wraps around to `start_idx`, guaranteeing bounded iteration (`O(numFUs_for_opClass)` iterations worst case).

5. **Completion counter monotonicity:** Once loaded, a completion counter must decrement every cycle until it reaches 0. It must not be reloaded or cleared except by the completion event (counter == 0) or by a pipeline squash (see constraint 7).

6. **Pool-level capability consistency:** `capabilityList[opClass]` must be `1` if and only if at least one FU in `fuPerCapList[opClass]` has the capability. This is set during construction and is immutable.

7. **Squash handling (eager free):** When a pipeline squash occurs (`fu_squash_valid` asserted, Section 3.4), all in-flight FU operations for instructions younger than `fu_squash_seqnum` must be cancelled:
   - All `completionActive` flags for matching FUs with active counters must be cleared.
   - All `unitBusy` flags for matching FUs must be cleared (eager free), including pipelined/1-cycle FUs that have no active counter but belong to squashed instructions.
   - The `unitsToBeFreed` list must be filtered to remove entries for eagerly-freed FUs while preserving entries for non-squashed FUs that still need end-of-cycle freeing. A naive flush of the entire list would cause an FU leak for non-squashed pipelined/1-cycle FUs whose `unitBusy` flags remain `true` with no remaining mechanism to clear them.
   - `fu_complete_valid` must not be asserted for squashed instructions.
   - This is an **eager free** policy that differs from gem5's **lazy free** behavior (see Section 7.8). In gem5, the IQ's `resetState()` at [inst_queue.cc:491-528](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L491) clears IQ-internal state (ready lists, dependency graph) but does **not** directly clear FUPool state. Instead, FUCompletion events for squashed instructions still fire at their scheduled time, and non-pipelined FUs are freed lazily via `freeUnitNextCycle()` when the completion event processes. The eager free policy is more hardware-friendly: it releases FU resources immediately on squash rather than waiting for completion counters to elapse, and avoids the need to track which in-flight operations belong to squashed instructions.

8. **Thread isolation (SMT):** The FUPool is globally shared — no per-thread state exists. The `fu_squash_valid` interface frees ALL FUs with `completionSeqNum > fu_squash_seqnum` regardless of thread, and is therefore safe only for full pipeline flushes. For per-thread squashes, the IQ must not assert `fu_squash_valid` and must instead ignore completions for squashed instructions (see Section 2.9 and Section 3.4).

9. **`maxOpLatencies` accuracy:** For each op class `c`, `maxOpLatencies[c]` must equal `max(FU.opLatency(c) for FU in pool where FU.supports(c))`. If this invariant is violated, the IQ's `FUCompletion` scheduling will be incorrect — either too early (data not ready) or too late (wasted cycles).

10. **Per-FU pipelined flag consistency:** `completionPipelined[fu_idx]` must accurately reflect `capabilityMatrix[fu_idx][opClass].pipelined` for the operation currently executing on FU `fu_idx`. The `fu_complete_free_fu` signal is derived from this per-FU flag (Section 2.8). If this flag is incorrect, pipelined FUs may be freed at the wrong time, causing double-allocation (constraint 1 violation) or FU leaks. The pool-level `pipelined[opClass]` array must also be consistent (false if any FU for that op class is non-pipelined), but it is not used for `fu_complete_free_fu` derivation in hardware.

11. **Squash-completion priority:** When both a squash and a completion event occur in the same cycle for the same FU, squash must take priority. The completion counter must be cleared, `fu_complete_valid` must not be asserted, and the FU must be freed immediately (eager free). This prevents spurious completion signals for squashed instructions (see Section 3.4).

12. **Completion timing authority:** For multi-cycle operations (`opLatency > 1`), `fu_complete_valid` is the **authoritative** completion signal. The `fu_op_latency` output reports the pool-level `maxOpLatencies[opClass]`, which may overestimate the actual latency of the allocated FU. The `fu_actual_latency` output reports the per-FU `capabilityMatrix[fu_idx][opClass].opLatency`, which is the same value used by the FUPool's internal completion counter. The IQ must not rely on `fu_op_latency` for completion detection — it must use `fu_complete_valid` (for multi-cycle ops) or handle 1-cycle ops directly (see Section 2.5). The `fu_actual_latency` signal enables the IQ to schedule tighter wakeups at the actual completion time.

---

## 9. Initialization and Reset

### 9.1 Construction-Time Initialization

The FUPool is initialized once at CPU construction from the `FUDesc` / `OpDesc` parameter objects:

| State Element | Initial Value | Set By |
|--------------|---------------|--------|
| `capabilityMatrix[fu][opClass]` | Per-FU, per-opClass `{supported, opLatency, pipelined}` | Construction loop over `FUList` |
| `capabilityList[opClass]` | 1 if any FU supports this op class, 0 otherwise | Construction loop |
| `maxOpLatencies[opClass]` | Maximum op latency across all FUs for this op class | Construction loop |
| `pipelined[opClass]` | `true` if all FUs are pipelined, `false` if any is non-pipelined | Construction loop (initialized to `true` for all op classes via `pipelined.fill(true)` at [fu_pool.cc:93](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L93), then set to `false` on first non-pipelined FU) |
| `fuPerCapList[opClass]` | Circular queue of FU indices with this capability | Construction loop |
| `numFU` | Total count of FU instances | Construction loop |

### 9.2 Runtime Reset

On pipeline reset (e.g., CPU handover via `takeOverFrom()`, or `resetState()` triggered by a full pipeline flush), the following runtime state is cleared:

| State Element | Reset Value | Method |
|--------------|-------------|--------|
| `unitBusy[0..numFU-1]` | All `false` | `resetState()` |
| `unitsToBeFreed` | Empty | `resetState()` |
| `completionCounter[0..numFU-1]` | All `0` | `resetState()` |
| `completionActive[0..numFU-1]` | All `false` | `resetState()` |
| `completionSeqNum[0..numFU-1]` | All `0` | `resetState()` |
| `completionPipelined[0..numFU-1]` | All `false` | `resetState()` |
| `fuPerCapList[opClass].idx` | All `0` (reset head pointers) | `resetState()` |

**Read-only structures** (`capabilityMatrix`, `capabilityList`, `maxOpLatencies`, `pipelined`, `fuPerCapList[opClass].funcUnitsIdx`) are **not** reset — they are configuration constants that persist across resets.

**Reset timing:** A bulk reset of all `numFU` FUs' completion state completes in 1 cycle (combinational bulk clear) for `numFU ≤ 32`. For larger pools, consider multi-cycle reset to manage fanout on the `unitBusy`, `completionCounter`, and `completionActive` clear signals.

**gem5 deviation:** In gem5, `FUPool::takeOverFrom()` is a no-op ([fu_pool.hh:206](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L206)). The FUPool relies on the IQ's `resetState()` to prevent re-use of stale FU indices, and stale FUCompletion events are handled lazily. In hardware, the FUPool must actively clear its runtime state on reset to avoid spurious completion signals and ensure all FUs are available for the new context.

---

## 10. Phased Execution Integration

This section describes how the FUPool integrates with the three-phase execution decomposition model introduced in the PyISA backend. The phased execution model decomposes instruction execution into three distinct phases:

- **Phase A (read_operands):** Reads register values from the execution context (ExecContext)
- **Phase B (compute):** Performs pure computation on operands (no side effects, no xc dependency)
- **Phase C (write_results):** Writes results back to the execution context

### 10.1 Instruction Categories and FU Mapping

The phased execution model assigns each instruction a `category` string that determines its operand/result signature and which phased execution path it follows. The FUPool's traditional `opClass`-based allocation maps to these categories as follows:

| FU Type | OpClass | Instruction Categories Supported | Description |
|---------|---------|----------------------------------|-------------|
| Integer ALU | `IntAluOp` | `INT_ALU_RR`, `INT_ALU_RI`, `INT_ALU_CM_MV`, `LUI_AUIPC` | Integer arithmetic: add, sub, xor, addi, slli, lui, auipc, c.mv |
| Integer Multiplier | `IntMultOp` | `INT_ALU_RR` | Integer multiplication (multi-cycle, typically pipelined) |
| Integer Divider | `IntDivOp` | `INT_ALU_RR` | Integer division (multi-cycle, non-pipelined) |
| FPU | `FloatAddOp`, `FloatCmpOp` | `FPU_RR`, `FPU_RI`, `FPU_COMPARE` | Floating-point add, subtract, compare |
| FPU Mult/Div | `FloatMultOp`, `FloatDivOp` | `FPU_RR`, `FPU_RI` | Floating-point multiply/divide |
| FPU FMA | `FloatMultAccOp` | `FPU_FMA` | Fused multiply-add (3 src regs) |
| FPU CVT | `FloatCvtOp` | `FPU_FLOAT_TO_INT`, `FPU_INT_TO_FLOAT` | Float/int conversion |
| LSU Load | `MemReadOp` | `LSU_INT_LOAD`, `LSU_FLOAT_LOAD` | Load instructions (Phase B computes EA, Phase B2 accesses memory) |
| LSU Store | `MemWriteOp` | `LSU_INT_STORE`, `LSU_FLOAT_STORE` | Store instructions (Phase B computes EA + captures data, Phase B2 writes memory) |
| Branch | `IntAluOp` (branch) | `BRANCH` | Conditional branches |
| Jump | `IntAluOp` (jump) | `JUMP_JAL`, `JUMP_JALR`, `JUMP_CJ`, `JUMP_CJR` | Unconditional jumps |

**Key insight:** A single FU type (e.g., Integer ALU) can execute multiple instruction categories. The FUPool allocates based on `opClass`, and the instruction's `category` determines the phased execution path within that FU.

### 10.2 Phased Execution Flow Through FUs

When an instruction is issued to an FU in the phased execution model:

```
Cycle N (Issue):
  ┌─────────────────────────────────────────────────────────────┐
  │  FUPool allocates FU via getUnit(opClass, seqNum)           │
  │  ↓                                                          │
  │  Phase A: IQ reads operands from register file              │
  │  ↓                                                          │
  │  Instruction dispatched to FU with operands                 │
  └─────────────────────────────────────────────────────────────┘
                              │
Cycle N to N+latency-1:
  ┌─────────────────────────────────────────────────────────────┐
  │  Phase B (compute): FU executes pure computation            │
  │  - For pipelined FUs: FU freed at issue (freeUnitNextCycle) │
  │  - For non-pipelined FUs: FU remains busy                   │
  │  - For LSU: Phase B computes EA, Phase B2 accesses memory   │
  └─────────────────────────────────────────────────────────────┘
                              │
Cycle N+latency-1 (Complete):
  ┌─────────────────────────────────────────────────────────────┐
  │  FU asserts completion (fu_complete_valid)                  │
  │  ↓                                                          │
  │  Phase C: IQ writes results to register file                │
  │  ↓                                                          │
  │  Non-pipelined FU freed by FUPool (fu_complete_free_fu=1)   │
  └─────────────────────────────────────────────────────────────┘
```

**FU Role in Phased Execution:**

| Phase | FU Activity | FU State |
|-------|-------------|----------|
| Phase A | None (operand read happens in IQ) | Allocated, may be freed (pipelined) or busy (non-pipelined) |
| Phase B | Pure computation on operands | Executing (counter decrementing for multi-cycle) |
| Phase B2 (LSU only) | Memory access via xc.mem_read/write | Executing (for loads/stores) |
| Phase C | None (result write happens in IQ) | Completion signaled, FU freed (non-pipelined) |

### 10.3 Category Assignment Logic

Instruction categories are assigned at code generation time by `isa_parser.py` based on instruction flags and base class. The priority-ordered logic:

1. `IsSyscall` → `SYSTEM_PRIV` (ECALL, EBREAK, MRET, SRET, etc.)
2. `base_class == 'CSROp'` → `CSR`
3. `base_class == 'AtomicMemOp'` → `LSU_ATOMIC`
4. `base_class == 'LoadReserved'` or `'StoreCond'` → `LSU_LR_SC`
5. `base_class == 'PseudoOp'` → `PSEUDO_OP`
6. `base_class == 'Instruction'` + `IsInteger` → `ZCMP_STACK`
7. `base_class == 'Instruction'` → `ZCMP_MV`
8. `IsReadBarrier` or `IsWriteBarrier` → `SYSTEM_FENCE`
9. `IsNonSpeculative` + `IsSerializeAfter` → `SYSTEM_PRIV`
10. `IsVector` → `VEC_*` variants
11. `IsStore` → `LSU_INT_STORE` / `LSU_FLOAT_STORE`
12. `IsLoad` → `LSU_INT_LOAD` / `LSU_FLOAT_LOAD`
13. `IsBranch` or `IsCondControl` → `BRANCH`
14. `IsJump` or `IsUncondControl` → `JUMP_JAL` / `JUMP_JALR` / `JUMP_CJ` / `JUMP_CJR`
15. `IsFloating` → `FPU_FMA` (3+ src) / `FPU_RR` (2 src) / `FPU_RI` (1 src)
16. `ImmOp` in base_class → `LUI_AUIPC` (0 src) / `INT_ALU_RI` (1+ src)
17. `CompRegOp` + < 2 src regs → `INT_ALU_CM_MV`
18. Default → `INT_ALU_RR`

### 10.4 Compatible vs Incompatible Categories

**Phased-Compatible Categories** (use three-phase execution):

| Category | FU Types | Phased Execution Path |
|----------|----------|----------------------|
| `INT_ALU_RR`, `INT_ALU_RI`, `INT_ALU_CM_MV` | Integer ALU, Multiplier, Divider | Full three-phase (Phase A → Phase B → Phase C) |
| `LUI_AUIPC` | Integer ALU | Full three-phase |
| `BRANCH` | Branch FU | Full three-phase |
| `JUMP_JAL`, `JUMP_JALR`, `JUMP_CJ`, `JUMP_CJR` | Branch/Jump FU | Full three-phase |
| `FPU_RR`, `FPU_RI`, `FPU_FMA` | FPU, FPU Mult/Div, FMA | Full three-phase |
| `FPU_COMPARE`, `FPU_FLOAT_TO_INT`, `FPU_INT_TO_FLOAT` | FPU, FPU CVT | Full three-phase |
| `LSU_INT_LOAD`, `LSU_FLOAT_LOAD` | LSU Load | Phase A → Phase B (EA) → Phase B2 (mem) → Phase C |
| `LSU_INT_STORE`, `LSU_FLOAT_STORE` | LSU Store | Phase A → Phase B (EA+data) → Phase B2 (mem) → Phase C |

**Phased-Incompatible Categories** (fallback to monolithic `execute()`):

| Category | FU Types | Reason |
|----------|----------|--------|
| `CSR` | System FU | Calls `xc.read_csr()`, `xc.write_csr()` |
| `SYSTEM_PRIV` | System FU | Calls `xc.do_ecall()`, `xc.do_mret()`, etc. |
| `SYSTEM_FENCE` | System FU | Calls `xc.do_fence()` |
| `LSU_ATOMIC` | LSU | Calls `xc.atomic_rmw()` |
| `LSU_LR_SC` | LSU | Calls `xc.load_reserved()`, `xc.store_conditional()` |
| `ZCMP_STACK`, `ZCMP_MV` | Integer ALU | Multi-register operations with memory access |
| `PSEUDO_OP` | None | gem5 pseudo-instructions (no-op) |
| `VEC_*` | Vector FU | Vector stubs, not yet implemented |

### 10.5 FUPool Interface Considerations for Phased Execution

The FUPool's interface remains largely unchanged for phased execution compatibility. Key considerations:

**No Category Signal:** The FUPool does not need a `category` input signal. The IQ determines whether to use phased execution based on the instruction's `category` field, but the FUPool only sees `opClass` for allocation. The phased execution dispatcher (`execute_phased()`) is called by the IQ after FU allocation.

**LSU Special Handling:** LSU instructions require special handling in phased execution:
- Phase B computes the effective address (EA) — this happens in the FU
- Phase B2 performs memory access — this also happens in the FU (or LSU unit)
- The FUPool treats LSU FUs like other FUs for allocation/completion tracking

**Completion Timing:** For phased-compatible categories, `fu_complete_valid` signals the completion of Phase B (or Phase B2 for LSU). Phase C (write_results) happens in the IQ after receiving the completion signal.

**Pipelined FUs:** Pipelined FUs (e.g., integer ALU, pipelined multiplier) are freed at issue time via `freeUnitNextCycle()`, allowing back-to-back issue. The phased execution compute phase proceeds in parallel with subsequent instructions.

**Non-Pipelined FUs:** Non-pipelined FUs (e.g., divider) remain busy for the full latency. The phased execution compute phase occupies the FU exclusively until `fu_complete_valid` fires.

### 10.6 Relationship Between opClass and Category

The FUPool's `opClass` is a coarse-grained allocation key, while `category` is a fine-grained execution signature:

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Instruction   │────▶│   FUPool.getUnit │────▶│   FU Allocated  │
│   (category)    │     │   (opClass)      │     │   (opClass)     │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                                                          │
                                                          ▼
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Phase C       │◀────│   execute_phased │◀────│   Phase B       │
│   (write)       │     │   (dispatcher)   │     │   (compute)     │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                               ▲
                               │
                        ┌──────────────────┐
                        │   Phase A        │
                        │   (read_operands)│
                        └──────────────────┘
```

**Example Mapping:**

| Instruction | Category | opClass | FU Type | Phased? |
|-------------|----------|---------|---------|---------|
| `add` | `INT_ALU_RR` | `IntAluOp` | Integer ALU | Yes |
| `addi` | `INT_ALU_RI` | `IntAluOp` | Integer ALU | Yes |
| `mul` | `INT_ALU_RR` | `IntMultOp` | Integer Multiplier | Yes |
| `div` | `INT_ALU_RR` | `IntDivOp` | Integer Divider | Yes |
| `fadd.s` | `FPU_RR` | `FloatAddOp` | FPU | Yes |
| `fmadd.s` | `FPU_FMA` | `FloatMultAccOp` | FPU FMA | Yes |
| `lw` | `LSU_INT_LOAD` | `MemReadOp` | LSU Load | Yes |
| `sw` | `LSU_INT_STORE` | `MemWriteOp` | LSU Store | Yes |
| `ecall` | `SYSTEM_PRIV` | `No_OpClass` | None (NoNeedFU) | No |
| `csrrw` | `CSR` | `No_OpClass` | None (NoNeedFU) | No |

---

## 11. Review Issue Resolutions

This section documents each review issue, its validation against the C++ O3 source code, and the changes made to the spec.

### DS FUPOOL-S1 (SIGNIFICANT): Pool-level pipelined flag is overly conservative

**Issue:** `pipelined[opClass]` is `false` if any FU supporting that op-class is non-pipelined, even if a separate pipelined FU also supports the same class. This prevents pipelined FU from issuing back-to-back. Recommend per-FU pipelined tracking.

**Validation:** VALIDATED. C++ confirms the conservative behavior at [fu_pool.cc:127-128](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L127): `if (!j->pipelined) pipelined[j->opClass] = false;`. The IQ uses this pool-level flag at [inst_queue.cc:956](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L956): `bool pipelined = fu_pool->isPipelined(op_class);`. When `pipelined` is `false`, the IQ calls `execution->setFreeFU()` at [inst_queue.cc:968](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L968), causing the FU to remain busy until completion instead of being freed at issue. This is confirmed as overly conservative for mixed FU pools.

**Changes made:**
- Section 2.1: Updated `pipelined[]` description to note it's a conservative C++ baseline, with hardware using per-FU tracking instead.
- Section 2.4: Replaced "Pool-level vs per-FU pipelined mismatch" paragraph with "Per-FU pipelined tracking (hardware improvement over C++)" section describing the per-FU approach and its safety.
- Section 2.8: Changed `fu_complete_free_fu` derivation from pool-level `pipelined[opClass]` to per-FU `capabilityMatrix[fu_idx][opClass].pipelined` stored in `completionPipelined[fu_idx]`.
- Section 3.2: Replaced `fu_op_pipelined` (pool-level) with `fu_alloc_fu_pipelined` (per-FU) signal.
- Section 5.5: Added `completionPipelined[fu_idx]` register.
- Section 5.6: Added `completionPipelined` row to state summary table.
- Section 7.7: Added new gem5 deviation entry documenting per-FU pipelined tracking vs pool-level flag.
- Section 8 constraint 10: Updated from pool-level to per-FU pipelined flag consistency.
- Section 9.2: Added `completionPipelined` to runtime reset table.
- Section 3.4 squash pseudocode: Added `completionPipelined[fu_idx] ← false` on squash.
- Section 2.2 `getUnit()` pseudocode: Added `completionPipelined[fu_idx]` store at allocation.
- Section 4.1 timing table: Added `completionPipelined` store and `fu_alloc_fu_pipelined` usage.
- Section 3.6: Updated `isPipelined()` mapping to reference per-FU replacement.

### DS FUPOOL-M1 (MINOR): Squash behavior on completion counters not specified

**Issue:** `fu_squash_valid`/`seqnum` interface defined but FUPool's behavior on squash (cancel in-flight completion counters) not specified.

**Validation:** PARTIALLY VALIDATED. The spec already had detailed squash behavior in Section 3.4 including pseudocode that clears `completionActive` and `completionCounter`. However, the interface signal description in Section 3.4's table was terse — it only said "cancel in-flight FU operations and free all busy FUs" without explicitly mentioning completion counter cancellation. The reviewer likely missed the pseudocode or found the signal description insufficient.

**Changes made:**
- Section 3.4: Expanded `fu_squash_valid` signal description to explicitly list the three actions: (1) clear `completionActive` and `completionCounter` for matching FUs, (2) clear `unitBusy` (eager free), (3) flush `unitsToBeFreed`.

### DS FUPOOL-M2 (MINOR): fu_complete_free_fu signal meaning unclear

**Issue:** Top-level spec's `fu_complete_free_fu` signal described as boolean. Should clarify whether it means "free the FU immediately" or "the FU was already freed."

**Validation:** VALIDATED. The original spec described `fu_complete_free_fu` as a boolean without clearly distinguishing whether it's an imperative command ("free the FU now") or an indicative signal ("the FUPool is freeing the FU" / "the FU was already freed"). This ambiguity could lead to incorrect IQ implementation.

**Changes made:**
- Section 2.8: Rewrote "Hardware encoding" paragraph to explicitly define `fu_complete_free_fu` as an **indicative signal** with clear semantics for both values: `1` = "FUPool is freeing this FU now as part of completion" and `0` = "FU was already freed at issue time."
- Section 3.5: Updated `fu_complete_free_fu` signal description to lead with "Indicative signal (not a command)" and provide explicit semantics for each value.

### DS FUPOOL-M3 (MINOR): NoNeedFU instruction types not documented

**Issue:** `NoNeedFU` constant (-3) documented but its usage (NOP-like instructions) only mentioned in IEW spec. FUPool spec should document which instruction types map to `NoNeedFU`.

**Validation:** VALIDATED. The spec only mentioned "e.g., NOP, register move bypass" without a comprehensive list. C++ code confirms `NoNeedFU` is triggered when `opClass == No_OpClass` ([inst_queue.cc:912-919](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L912)). ISA decoder files show `No_OpClass` is assigned to NOPs, barriers/fences, system instructions with `IsNonSpeculative`/`IsSerializeAfter`, pseudo-instructions, macro-op scaffolding, and system register operations.

**Changes made:**
- Section 2.6: Added "NoNeedFU instruction categories" table documenting six categories of instructions that map to `No_OpClass`, with examples and rationale from gem5 ISA decoders.

### GLM FU-S1 (SIGNIFICANT): Pool-level pipelined flag conservative

**Issue:** Same as DS FUPOOL-S1.

**Validation:** VALIDATED (same as DS FUPOOL-S1).

**Changes made:** Same as DS FUPOOL-S1.

### GLM FU-M1 (MINOR): NoNeedFU/NoCapableFU overlap

**Issue:** `NoNeedFU` return code trigger condition overlaps with `NoCapableFU`. Distinction should be clarified.

**Validation:** VALIDATED. Both conditions result in the instruction proceeding without an FU, but they have fundamentally different semantics: `NoNeedFU` is a normal condition (instruction doesn't need an FU), while `NoCapableFU` is an error condition (FU pool misconfigured). The spec did not clearly distinguish these.

**Changes made:**
- Section 2.6: Added "NoNeedFU vs NoCapableFU distinction" table comparing nature, trigger, IQ behavior, and occurrence frequency.

### GLM FU-M2 (MINOR): fu_complete_valid / fu_complete_seqnum signals not in top-level spec

**Issue:** `fu_complete_valid` / `fu_complete_seqnum` signals not listed in top-level spec's interface signal bundle section.

**Validation:** NOT VALIDATED. The top-level spec Section 3.3.7 (lines 1376-1379) already lists `fu_complete_valid`, `fu_complete_fu_idx`, `fu_complete_inst_seqnum`, and `fu_complete_free_fu` in the FUPool → IQ (response) table. The reviewer may have been looking at an earlier version or missed these entries.

**Changes made:** None — the signals are already present in the top-level spec.

### Kimi: Pool-level pipelined flag is conservative

**Issue:** Same as DS FUPOOL-S1. Recommend per-FU pipelined tracking.

**Validation:** VALIDATED (same as DS FUPOOL-S1).

**Changes made:** Same as DS FUPOOL-S1.

### Kimi: Completion counter width should be parameterized

**Issue:** Completion counter width should be parameterized based on maximum FU latency.

**Validation:** ALREADY ADDRESSED. The spec already parameterizes the completion counter width in Section 5.5: `LatencyWidth = ceil(log2(max(maxOpLatencies[c] for all c)))`, and this parameter is documented in Section 6 (Design Parameters). The width is derived from the maximum op latency across the entire FU pool configuration.

**Changes made:** None — already addressed in spec.

### Low-1: `FUPool::isDrained()` not documented

**Issue:** The C++ `isDrained()` method is not mentioned in the spec. This is a simulation-only method but should be noted for completeness.

**Validation:** VALIDATED. `isDrained()` is declared at [fu_pool.hh:203](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L203) and implemented at [fu_pool.cc:247-254](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L247). It iterates all FUs checking `!unitBusy[i]`, returning `true` only when every FU is free. It is part of gem5's `Drainable` interface (inherited via `SimObject`), used during simulation drain operations for checkpointing and CPU switching. It has no hardware equivalent — hardware does not need to "drain" for simulation purposes. The omission from the hardware spec is correct, but a note should be added for completeness so that spec readers are aware of the method's existence and purpose.

**Changes made:**
- Section 3.6: Added `fuPool->isDrained()` entry to the gem5 function call mapping table, marked as simulation-only and omitted from hardware spec, with cross-reference to Section 7.9.
- Section 7.9: Added new gem5 deviation entry documenting `isDrained()` — its purpose, semantics, and the hardware alternative (`~(|unitBusy)` NOR reduction for power/clock gating if needed).

### Low-2: Per-op-class circular queues should have explicit depth parameters

**Issue:** The per-op-class circular queues (`FUIdxQueue`) for round-robin FU selection should have explicit depth parameters. The C++ code uses `std::vector<int>` (dynamically sized), but hardware requires fixed-size arrays with known maximum depth.

**Validation:** VALIDATED. The C++ `FUIdxQueue` at [fu_pool.hh:98-123](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L98) uses `std::vector<int> funcUnitsIdx` with a `size` field tracking the number of entries. Each `fuPerCapList[opClass]` queue depth equals the number of FU instances supporting that op class, populated during construction at [fu_pool.cc:118-119](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L118): `for (int k = 0; k < i->number; ++k) fuPerCapList[j->opClass].addFU(numFU + k);`. The depth varies per op class — some may have many FUs (e.g., 4 integer ALUs) while others have just 1. The spec's Section 5.2 described the structure but used `vector<int>` notation without explicit hardware depth parameters.

**Changes made:**
- Section 5.2: Replaced `vector<int>` with `array[FUQueueDepth] of unsigned<FUIdxWidth>`. Added explicit `FUQueueDepth` depth parameter with two approaches (uniform `numFU` recommended, per-op-class alternative). Added depth derivation pseudocode. Updated `idx` and `size` field types to explicit bit widths. Updated `getFU()` operation to specify modulo-`size` circular advance.
- Section 5.6: Added `fuPerCapList[c].funcUnitsIdx` and `fuPerCapList[c].size` rows to the internal state summary table. Updated `fuPerCapList[c].idx` width from `log2(numFU)` to `ceil(log2(FUQueueDepth))`.
- Section 6: Added `FUQueueDepth` parameter to the design parameters table.

### GLM S2 (CRITICAL): Squash pseudocode FU leak — `unitsToBeFreed ← flush()` causes FU leak for pipelined/1-cycle FUs

**Issue:** The squash pseudocode's `unitsToBeFreed ← flush()` clears the entire pending free list. Pipelined/1-cycle FUs allocated in the same cycle as the squash have entries in this list (added by `freeUnitNextCycle()` at issue time). Flushing the list discards these entries, but the FUs' `unitBusy` flags remain `true` because only `processFreeUnits()` clears them. Since the entries are gone, `processFreeUnits()` never clears these flags, causing a permanent FU leak. Additionally, the `else if` branch for busy FUs with no active counter did not check `completionSeqNum > fu_squash_seqnum`, so squashed pipelined/1-cycle FUs were not eagerly freed.

**Validation:** VALIDATED. The C++ source confirms that gem5 does not have an explicit FUPool squash — it uses lazy free via `FUCompletion` events ([inst_queue.cc:206-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L206)). The hardware eager-free approach is a design addition, and the pseudocode bug is specific to the hardware spec. The bug manifests in two scenarios: (1) a non-squashed pipelined FU allocated and freed at issue in the same cycle as the squash — its `unitsToBeFreed` entry is flushed while `unitBusy` remains true; (2) a squashed pipelined FU in the same situation — the `else if` branch's `pass` leaves `unitBusy` true, and the subsequent flush removes the entry that would have cleared it. Both scenarios result in a permanently leaked FU.

**Changes made:**
- Section 3.4 squash pseudocode: Added `completionSeqNum[fu_idx] > fu_squash_seqnum` check to the `else if` branch, so squashed pipelined/1-cycle FUs are eagerly freed (clear `unitBusy`). Replaced `unitsToBeFreed ← flush()` with `unitsToBeFreed ← filter(fu_idx => unitBusy[fu_idx])`, which preserves entries for non-squashed FUs (still busy) while removing entries for eagerly-freed FUs (unitBusy already cleared). Added "Why `filter` instead of `flush`" explanation paragraph.
- Section 3.4 `fu_squash_valid` signal description: Updated to describe the three squash actions correctly (filter instead of flush, eager free for pipelined/1-cycle squashed FUs).
- Section 8 constraint 7: Updated squash handling bullet points to match fixed pseudocode — `unitsToBeFreed` must be filtered (not flushed), and pipelined/1-cycle FUs of squashed instructions must be eagerly freed.

### GLM S1 / DS: Top-level spec Section 3.3.7 out of sync with block spec on pipelined flag handling

**Issue:** The top-level spec still uses `fu_op_pipelined` (pool-level `pipelined[opClass]` flag) and describes `fu_complete_free_fu` as derived from the pool-level flag. The block spec has already moved to per-FU pipelined tracking via `fu_alloc_fu_pipelined` and `completionPipelined[fu_idx]`. This inconsistency violates guideline 6 (keep the spec internally consistent and consistent with the top-level spec).

**Validation:** VALIDATED. The C++ source at [fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198) confirms `isPipelined()` returns the pool-level flag, and [inst_queue.cc:956](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L956) confirms the IQ uses this pool-level flag. The block spec's per-FU approach is a documented hardware improvement (Section 2.4, Section 7.7). The top-level spec was not updated when the block spec adopted per-FU tracking, creating an inconsistency.

**Changes made:**
- Top-level spec Section 3.3.7: Renamed `fu_op_pipelined` to `fu_alloc_fu_pipelined` with updated description reflecting per-FU pipelined flag.
- Top-level spec Section 3.3.7: Updated `fu_complete_free_fu` signal description to reflect per-FU `completionPipelined[fu_idx]` derivation instead of pool-level `pipelined[opClass]`.
- Top-level spec Section 3.3.7: Updated note on `fu_op_pipelined` → `fu_alloc_fu_pipelined` to describe per-FU vs pool-level distinction and hardware improvement rationale.
- Top-level spec Section 3.3.7: Updated note on `fu_complete_free_fu` to describe per-FU derivation and indicative signal semantics.

### GLM L1 / Kimi: Minor redundancy in signal descriptions

**Issue:** Block spec Section 3 signal descriptions overlap with top-level spec Section 3.3.7.

**Validation:** PARTIALLY VALIDATED. The signal tables do repeat Width/Direction/Timing columns from the top-level spec. However, the Description columns contain FUPool-internal implementation details (data structure sourcing, timing rationale, behavioral constraints) not present in the top-level spec. Complete removal of the tables would make the block spec non-self-contained. The redundancy serves a purpose but should be acknowledged.

**Changes made:**
- Section 3 intro: Updated the section preamble to clarify the relationship to the top-level spec — the parent spec is authoritative for signal definitions (name, width, direction, timing), while this section focuses on FUPool-internal implementation details not present in the top-level spec.

### DS FUPOOL-HW1: Multi-issue allocation port requirements for IssueWidth > 1

**Issue:** The spec mentions that the allocation interface is replicated for `IssueWidth > 1` but does not discuss the hardware implications: write port conflicts on `unitBusy`, circular queue pointer arbitration for same-op-class parallel allocations, and `completionSeqNum`/`completionPipelined` write port requirements.

**Validation:** VALIDATED. C++ `getUnit()` is called sequentially in a loop at [inst_queue.cc:920](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L920) — no parallel allocation. In hardware, `IssueWidth` parallel allocations require: (1) `IssueWidth` write ports on `unitBusy` (no conflicts since each targets a different FU), (2) serialization or multi-head circular queue for same-op-class allocations, (3) `IssueWidth` write ports on `completionSeqNum`/`completionPipelined`. The spec's Section 2.7 mentioned "Multiple simultaneous allocations" but did not discuss these hardware implications.

**Changes made:**
- Section 2.7: Added "Hardware consideration — multi-issue allocation ports" note documenting the three hardware implications and two approaches for same-op-class arbitration.

### DS FUPOOL-HW2: Completion counter decrement fanout

**Issue:** All `numFU` completion counters are evaluated every cycle (decrement if active, zero-detect). For large pools, this creates significant combinational fanout.

**Validation:** VALIDATED. C++ uses event scheduling (no counters), so this is a hardware-specific concern. The per-FU counter approach is correct but the fanout should be documented for area/timing analysis. The spec's Section 2.5 described the counter lifecycle but did not discuss fanout.

**Changes made:**
- Section 2.5: Added "Hardware consideration — counter decrement fanout" note documenting the fanout concern and two mitigation strategies (activity gating, shared counters by latency group).

### DS FUPOOL-HW3: Single-completion serialization drain time

**Issue:** Worst-case 32 cycles for 32 FUs with single-completion serialization. The spec documents this but does not discuss alternatives or trade-offs.

**Validation:** VALIDATED. The spec's Section 3.5 already documents the worst-case drain time and recommends Option 2 (single-completion serialization). The review suggests discussing the trade-off more explicitly.

**Changes made:**
- Section 3.5: Added "Trade-off — replicated vs. serialized completion" note documenting the practical compromise of a fixed-width completion bus with `Min(IssueWidth, numFU)` slots.

### DS FUPOOL-HW4: fu_free_next_cycle always 1 — candidate for signal removal

**Issue:** The `fu_free_next_cycle` signal is always `1`, making it redundant. It should be removed or its removal should be more strongly recommended.

**Validation:** VALIDATED. C++ `freeUnitNextCycle()` at [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193) always defers to end-of-cycle — there is no "free immediately" option. The signal is retained for consistency with the top-level spec but is functionally constant. The spec's Section 3.3 already notes this as a candidate for removal.

**Changes made:**
- Section 3.3: Expanded the design note on `fu_free_next_cycle` to clarify the impact of removal (no functional change, deferred-free becomes implicit).

### MM FUPOOL-HW5: Circular queue allocation O(numFU) worst case

**Issue:** The circular queue allocation is O(`numFUs_for_opClass`) in the worst case. For large pools, a free-list bitmap may be more efficient.

**Validation:** VALIDATED. C++ iterates through the circular queue at [fu_pool.cc:172-183](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L172), with worst-case full scan when all FUs are busy except the last one. The spec's Section 2.2 described the algorithm but did not discuss the worst-case critical path or optimization alternatives.

**Changes made:**
- Section 2.2: Added "Hardware consideration — allocation critical path" note documenting the O(`numFUs_for_opClass`) worst case and two optimization strategies (free-list bitmap with priority encoder, speculative advance with bounded iterations).

### MM FUPOOL-HW6: Per-FU completion counter area estimate

**Issue:** The per-FU completion state registers consume significant area for large pools (e.g., 2208 bits for `numFU = 32`). The spec should document this for area analysis.

**Validation:** VALIDATED. C++ does not have per-FU counters (uses event scheduling). The hardware addition's area cost should be documented. The spec's Section 5.5 described the register fields but did not provide area estimates.

**Changes made:**
- Section 5.5: Added "Area estimate" note with bit counts for typical (`numFU = 8`) and large (`numFU = 32`) configurations, noting that `SeqNumWidth` dominates and can be truncated for squash comparison.

### MM FUPOOL-HW7: Eager-free squash requires walking all FUs in one cycle

**Issue:** The eager-free squash iterates all `numFU` FUs combinationally. For large pools, this may not be feasible in one cycle. The spec should discuss pipelined squash.

**Validation:** VALIDATED. C++ does not have eager-free squash (uses lazy free via FUCompletion events). The hardware eager-free approach iterates all FUs in Section 3.4's pseudocode. For `numFU > 16`, this may create a long combinational path.

**Changes made:**
- Section 3.4: Added "Hardware consideration — pipelined squash for large pools" note documenting two approaches for large pools (multi-cycle squash with `SquashWidth`, CAM-based squash) and recommending single-cycle for `numFU ≤ 16`.

### MM FUPOOL-HW8: fu_alloc_fu_pipelined derivation timing unclear

**Issue:** The spec should clarify whether the `fu_alloc_fu_pipelined` derivation from `capabilityMatrix[fu_idx][opClass].pipelined` is combinational (read-only) or registered.

**Validation:** VALIDATED. The `capabilityMatrix` is a read-only structure after construction (ROM). The lookup is combinational — it can be read in the same cycle as the allocation request. The spec's Section 5.1 stated "read-only" but did not explicitly state that the lookup is combinational.

**Changes made:**
- Section 5.1: Expanded the capabilityMatrix description to explicitly state that the lookup is combinational (ROM), and that `fu_alloc_fu_pipelined` and the completion counter load value are both derived combinationally from the matrix at allocation time.

### MM FUPOOL-HW9: fu_op_latency is pool-level maxOpLatencies, not per-FU

**Issue:** The `fu_op_latency` signal returns the pool-level `maxOpLatencies[opClass]`, not the per-FU latency. Different FUs in the same pool may have different latencies for the same op-class. The spec should discuss whether this is a simplification.

**Validation:** ADDRESSED. The spec's Section 7.6 ("maxOpLatencies Conservative Approximation") already documents this in detail, including the distinction between `fu_op_latency` (pool-level, for IQ scheduling) and the completion counter load value (per-FU, from `capabilityMatrix`). Section 3.2 previously had a "Design consideration — per-FU latency reporting" note discussing an optional `fu_actual_latency` signal. In Round-4, `fu_actual_latency` was elevated from optional to a required signal (see Round-4 DS-H1/GLM-m4/Kimi-gap entry).

**Changes made:** Originally addressed in Section 7.6 and Section 3.2. In Round-4, `fu_actual_latency` was elevated from optional to required signal — see Round-4 DS-H1/GLM-m4/Kimi-gap entry for detailed changes.

### MM FUPOOL-C1: Squash interface cross-reference to top-level spec

**Issue:** The FUPool spec's interface table lists `fu_squash_valid`/`fu_squash_seqnum` as IQ→FUPool signals, but the top-level spec's Section 3.3.7 is the authoritative reference for these signals. The FUPool spec should cross-reference more clearly.

**Validation:** VALIDATED. The spec's Section 3 intro already states that the parent spec is authoritative for signal definitions, but the squash interface section did not include an explicit cross-reference to the parent spec.

**Changes made:**
- Section 3.4: Added "Signal definition authoritative in parent spec Section 3.3.7" to both `fu_squash_valid` and `fu_squash_seqnum` signal descriptions.

### GLM 7.11 (LOW): 1-cycle op completion behavior contradiction

**Issue:** Section 2.5 contains contradictory statements about 1-cycle operations: one paragraph says the FUPool asserts `fu_complete_valid` for 1-cycle ops, while another says "no counter is needed." The timing example table shows "Counter loaded: 0 → fires immediately" for 1-cycle ops, implying `fu_complete_valid` is asserted.

**Validation:** VALIDATED. C++ confirms no `FUCompletion` event is created for 1-cycle ops — the instruction is placed directly in `instsToExecute` at [inst_queue.cc:937-944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L937). The IQ knows the op is 1-cycle from `getOpLatency()` and handles it without a completion signal. In hardware, the FUPool should match this behavior: no `fu_complete_valid` for 1-cycle ops. The IQ handles 1-cycle ops directly based on `fu_op_latency`. The contradictory statements in the spec would lead to incorrect implementation.

**Changes made:**
- Section 2.5: Replaced the two contradictory paragraphs with a single clear statement: for 1-cycle ops (`opLatency == 1`), no completion counter is activated and `fu_complete_valid` is **not** asserted. Noted that `completionSeqNum` and `completionPipelined` are still set at allocation time for squash identification and consistency.
- Section 2.5: Updated the timing example table header from "counter=0" to "no counter" and the issue-cycle entry from "Counter loaded: 0 → fires immediately" to "No counter; FU freed via `freeUnitNextCycle()`".
- Section 2.5: Updated the counter lifecycle table title to "Counter lifecycle (multi-cycle operations, `opLatency > 1`)".
- Section 2.5: Updated the "N + opLatency - 1" clarification to note that for 1-cycle ops, no `fu_complete_valid` is asserted.

### GLM 7.1 (CRITICAL): Completion timing guarantee unclear

**Issue:** The spec states "the IQ must handle early completions gracefully" (Section 7.6) without defining what the FUPool guarantees about completion timing. The per-FU completion counter may fire earlier than `maxOpLatencies[opClass]` reported via `fu_op_latency`, but the spec does not explicitly state that `fu_complete_valid` is the authoritative completion signal.

**Validation:** VALIDATED. C++ uses `maxOpLatencies` for FUCompletion event scheduling ([inst_queue.cc:929](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L929)), so completions always fire at the expected time in C++. The hardware spec's per-FU completion counter improvement introduces the possibility of early completions, but the spec does not clearly state what the FUPool guarantees. The IQ needs to know that `fu_complete_valid` is the authoritative signal, not `fu_op_latency`.

**Changes made:**
- Section 2.5: Added "Completion timing guarantee" note explicitly stating that `fu_complete_valid` fires at cycle N + per-FU opLatency - 1, may be earlier than `maxOpLatencies`, and the IQ must use `fu_complete_valid` as the authoritative signal.
- Section 7.6: Replaced "the IQ must handle early completions gracefully" with a reference to the Section 2.5 completion timing guarantee and an explicit statement that the IQ must use `fu_complete_valid` as the authoritative completion signal.

### GLM 7.5 (MEDIUM): SMT per-thread squash isolation incorrect

**Issue:** Section 2.9 claims that `completionSeqNum` alone enables per-thread squash isolation without tracking thread IDs. However, sequence numbers are globally unique across all threads in gem5's O3 CPU, so `completionSeqNum > fu_squash_seqnum` would free FUs from ALL threads, not just the squashed thread.

**Validation:** VALIDATED. C++ confirms sequence numbers are globally unique via `globalSeqNum` at [cpu.hh:546](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L546) and `getAndIncrementInstSeq()` at [cpu.hh:287](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L287). A per-thread squash at seqnum S would free ALL FUs with seqnum > S, including FUs from non-squashed threads. The spec's claim that `completionSeqNum` alone enables per-thread squash isolation is incorrect. In C++, the FUPool has no squash interface at all — the IQ handles per-thread squash by ignoring completions for squashed instructions.

**Changes made:**
- Section 2.9: Replaced the incorrect "Squash isolation" paragraph with a correct analysis: `fu_squash_valid` frees ALL FUs with seqnum > squash point regardless of thread; it is safe only for full pipeline flushes; for per-thread squashes, the IQ must not assert `fu_squash_valid` and must instead ignore completions for squashed instructions (matching C++ behavior). Added note about optional thread-ID extension.
- Section 2.9: Updated "No thread tagging" paragraph to remove the incorrect claim that `completionSeqNum` is sufficient for per-thread squash.
- Section 3.4: Added "SMT limitation — per-thread squash" paragraph documenting the limitation and recommended approach.
- Section 3.4: Updated "Relationship to backward bus" paragraph to distinguish full-pipeline-flush vs per-thread squash handling.
- Section 8 constraint 8: Updated thread isolation constraint to reflect that `fu_squash_valid` is safe only for full pipeline flushes.

### GLM 7.6 (MEDIUM): Circular queue pointer reset on squash not documented

**Issue:** The squash pseudocode clears completion counters, busy flags, and filters `unitsToBeFreed`, but does not address whether circular queue head pointers (`fuPerCapList[opClass].idx`) should be reset on squash.

**Validation:** VALIDATED. C++ has no FUPool squash, so there's no C++ behavior to reference. The hardware spec's squash pseudocode does not mention head pointers. After squash, head pointers may point to an eagerly-freed FU, which is correct (the freed FU will have `unitBusy = false`). Not resetting head pointers is functionally correct but should be documented as a deliberate design choice.

**Changes made:**
- Section 3.4: Added "Circular queue head pointers on squash" paragraph documenting that head pointers are not reset on squash, explaining why this is correct, and noting that runtime reset (Section 9.2) does reset them.

### GLM 7.10 (LOW): unitsToBeFreed FIFO depth justification

**Issue:** Section 5.3 states the FIFO depth is `numFU` but does not justify why this depth is sufficient.

**Validation:** VALIDATED. Each FU can appear at most once in `unitsToBeFreed` because `freeUnitNextCycle()` asserts `unitBusy[fu_idx]` before adding the entry, and calling it on an already-free FU is a fatal error (Section 2.3). Since there are `numFU` FUs total, at most `numFU` entries can be pending simultaneously.

**Changes made:**
- Section 5.3: Updated `unitsToBeFreed` type from `vector<int>` to `FIFO of unsigned<FUIdxWidth>, depth numFU`. Added depth justification explaining why `numFU` entries is sufficient. Updated "Flushed on squash" to "Filtered on squash" for consistency with Section 3.4.

### Round-2 KIMI-FUP-1 / DS FUP-I1 (MEDIUM): `fu_op_latency` and `fu_alloc_fu_pipelined` values undefined on allocation failure

**Issue:** Section 3.2 states `fu_op_latency` and `fu_alloc_fu_pipelined` are "valid when allocation succeeds" but does not define their values when `fu_alloc_no_capable` or `fu_alloc_busy` is asserted. The response encoding table covers `fu_alloc_fu_idx` as "don't care" for failure cases but omits `fu_op_latency` and `fu_alloc_fu_pipelined`. This leaves undefined hardware behavior.

**Validation:** VALIDATED. C++ `getUnit()` returns only an integer (`fu_idx`, `NoCapableFU`, or `NoFreeFU`) — there are no additional output signals. In hardware, the FUPool must drive all output signals to some value even on failure. Leaving these undefined could cause the IQ to sample stale or garbage values. The response encoding table should be extended to cover all output signals.

**Changes made:**
- Section 3.2: Extended the response encoding table to include `fu_op_latency` and `fu_alloc_fu_pipelined` columns with "don't care" values for failure cases. Added "Note on undefined output values" paragraph clarifying that hardware may drive any value (typically 0) for these signals on failure, and the IQ must not sample them.

### Round-2 KIMI-FUP-2 (MEDIUM): Squash filter ordering dependency not explicit

**Issue:** Section 3.4's `unitsToBeFreed ← filter(fu_idx => unitBusy[fu_idx])` must be evaluated after the squash loop has cleared `unitBusy` flags for eagerly-freed FUs. If evaluated concurrently or before, the filter preserves entries for FUs about to be eagerly freed, causing `processFreeUnits()` to assert on already-free FUs.

**Validation:** VALIDATED. The filter operation depends on the updated `unitBusy` state from the squash loop. In hardware, this means the filter logic must be sequenced after the squash loop's combinational updates, not evaluated concurrently. This ordering dependency is implicit in the pseudocode but should be stated explicitly for hardware implementers.

**Changes made:**
- Section 3.4: Added "Filter evaluation ordering" paragraph explicitly stating that the filter must be evaluated after the squash loop completes all `unitBusy` flag updates, with rationale for why concurrent evaluation would be incorrect.

### Round-2 KIMI-FUP-3 (LOW): Cross-reference error Section 7.7 vs 7.8

**Issue:** Section 8 constraint 7 references "Section 7.7" for eager-free vs lazy-free comparison, but the actual content is in Section 7.8. Section 7.7 covers per-FU pipelined tracking.

**Validation:** VALIDATED. The cross-reference is incorrect. Section 7.7 documents per-FU pipelined tracking vs pool-level flag. Section 7.8 documents eager-free squash vs gem5 lazy free.

**Changes made:**
- Section 8 constraint 7: Fixed cross-reference from "Section 7.7" to "Section 7.8".

### Round-2 KIMI-FUP-4 / DS FUP-I2 (LOW): `fu_free_next_cycle` signal retained despite being always 1

**Issue:** Both the block spec (Section 3.3) and top-level spec (Section 3.3.7) include `fu_free_next_cycle` with a note that it's a candidate for removal. The signal adds no functional value and should be removed to simplify the interface.

**Validation:** VALIDATED. C++ `freeUnitNextCycle()` at [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193) always defers to end-of-cycle — there is no "free immediately" option. The signal is functionally constant. The spec already acknowledges this but should strengthen the removal recommendation.

**Changes made:**
- Section 3.3: Updated the design note from "candidate for removal" to "recommended for removal", clarifying that removing the signal simplifies the interface with no functional change. Retained for top-level spec consistency but should be removed in a future revision.

### Round-2 KIMI-FUP-5 / GLM issue 2 (LOW): Completion output strategy not definitively specified

**Issue:** Section 3.5 recommends single-completion serialization (Option 2) but also discusses replicated interface (Option 1) and fixed-width bus compromise. The spec leaves the choice open. A parameterized recommendation would be more implementation-friendly.

**Validation:** VALIDATED. The spec discusses three options without making a definitive parameterized recommendation. A `CompletionWidth` parameter would eliminate the implementation choice for typical designs.

**Changes made:**
- Section 3.5: Added "Parameterized recommendation" note recommending `CompletionWidth = Min(IssueWidth, numFU)` as the default configuration for fixed-width completion bus implementations.
- Section 6: Added `CompletionWidth` parameter to the design parameters table.

### Round-2 KIMI-FUP-6 / GLM issue 3 (LOW): Multi-cycle squash interface not defined

**Issue:** Section 3.4's hardware consideration note discusses multi-cycle squash for large pools but does not define the interface changes needed (e.g., `fu_squash_done` output signal, `fu_squash_in_progress` state).

**Validation:** VALIDATED. The current interface assumes single-cycle combinational squash. For large pools (`numFU > 16`), multi-cycle squash may be needed, but the required interface extensions are not defined. Rather than adding these signals to the current interface (which would complicate the common case), documenting them as a future extension is appropriate.

**Changes made:**
- Section 3.4: Added "Multi-cycle squash interface (future extension)" note documenting the required additional signals (`fu_squash_done`, `fu_squash_in_progress`) and noting they are not included in the current interface definition.

### Round-2 KIMI-FUP-7 (LOW): `processFreeUnits()` timing not specified relative to clock edge

**Issue:** Section 4.3 states `processFreeUnits()` runs "at end of cycle" but does not specify whether this is at the falling edge, the next rising edge setup, or a specific phase.

**Validation:** VALIDATED. The "end of cycle" description is ambiguous for hardware implementation. In hardware, the `unitBusy` clears are synchronous register writes that take effect at the next rising clock edge, making the freed FU visible in the following cycle.

**Changes made:**
- Section 4.3: Added "Clock-edge timing" paragraph specifying that `processFreeUnits()` takes effect at the next rising clock edge, with `unitBusy` clears as registered updates visible in the following cycle.

### Round-2 GLM issue 6 (MEDIUM): `unitBusy` storage type not specified

**Issue:** C++ uses `std::vector<bool>` (bit-packed) for `unitBusy`. Hardware should use a flat 1-bit-per-FU register file, not bit-packed storage, for write-port parallelism.

**Validation:** VALIDATED. C++ `std::vector<bool>` at [fu_pool.hh:87](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L87) uses bit-packing for memory efficiency. In hardware, `IssueWidth` parallel writes at different FU indices require independent bit-cell write enables, which is not feasible with bit-packed storage. The spec should be explicit about the hardware storage type.

**Changes made:**
- Section 5.3: Added explicit note that `unitBusy` is implemented as a flat 1-bit-per-FU register file in hardware, not bit-packed storage, with rationale for write-port parallelism.

### Round-2 GLM issue 7 (LOW): `pipelined[opClass]` initialization to `true` is implicit

**Issue:** The spec mentions `pipelined[opClass]` initialization indirectly but does not explicitly state that it is initialized to `true` for all op classes, then set to `false` on first non-pipelined FU.

**Validation:** VALIDATED. C++ initializes with `pipelined.fill(true)` at [fu_pool.cc:93](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L93). The spec's Section 9.1 mentions "initialized to `true`, set to `false` on first non-pipelined FU" but without the C++ line reference.

**Changes made:**
- Section 9.1: Updated `pipelined[opClass]` initialization description to include the explicit `pipelined.fill(true)` initialization at [fu_pool.cc:93](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L93).

### Round-2 GLM issue 8 (LOW): `isCapable(OpClass)` method not discussed

**Issue:** C++ `FUPool` has `isCapable(OpClass)` at [fu_pool.hh:166](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L166), which is a separate method from `getUnit()`. The spec does not mention it.

**Validation:** VALIDATED. C++ `isCapable()` at [fu_pool.cc:156-162](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L156) returns `capabilityList[capability]`. In hardware, this is covered by the `fu_alloc_no_capable` response signal — the IQ receives the `NoCapableFU` result if no FU supports the op class. A separate `fu_is_capable` pre-check signal is not needed because the allocation response already provides this information in the same cycle.

**Changes made:**
- Section 3.6: Added `fuPool->isCapable(opClass)` entry to the gem5 function call mapping table, noting it is covered by `fu_alloc_no_capable` response and explaining why a separate pre-check signal is not included.

### Round-2 GLM issue 10 (LOW): Reset timing unspecified

**Issue:** Section 9.2 lists reset values but doesn't specify whether the bulk reset is combinational (1 cycle) or pipelined (for large `numFU`).

**Validation:** VALIDATED. The spec lists reset values but does not specify the cycle count for the reset operation. For typical configurations (`numFU ≤ 32`), a combinational bulk clear completes in 1 cycle. For larger pools, multi-cycle reset may be needed.

**Changes made:**
- Section 9.2: Added "Reset timing" paragraph specifying that bulk reset completes in 1 cycle for `numFU ≤ 32`, with a note about multi-cycle reset for larger pools.

### Round-2 GLM issue 12 (INFO): FuncUnit copy constructor deep-copy semantics not documented

**Issue:** C++ `FuncUnit(*fu)` at [fu_pool.cc:140](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L140) copies a template FU. The spec doesn't discuss whether this is a deep copy of internal capability tables. Hardware must replicate all per-FU capability fields.

**Validation:** VALIDATED. The C++ copy constructor must deep-copy `opLatencies[]`, `pipelined[]`, and `capabilityList` for each FU instance. In hardware, the `capabilityMatrix` ROM replicates all per-FU fields, ensuring identical capability data for all instances of the same FU type.

**Changes made:**
- Section 2.11: Added "FuncUnit copy semantics" paragraph documenting the C++ deep-copy requirement and its hardware equivalent in the `capabilityMatrix` ROM.

### Round-2 GLM issue 1 (HIGH): No timing-budget table for critical paths — NOT ADOPTED

**Issue:** Spec Section 4 lists critical paths but does not provide ps-range timing estimates.

**Validation:** NOT ADOPTED. Timing budgets depend on technology node, library, and implementation choices. Adding ps-range estimates would be speculative and potentially misleading for a functional specification. The spec already documents critical paths and provides optimization strategies. Timing budgets are more appropriate for an implementation guide at a specific technology node.

### Round-2 GLM issue 4 / DS recommendation 2 / KIMI-FUP-9 (MEDIUM): Per-FU latency reporting `fu_actual_latency` — ADOPTED

**Issue:** The FUPool uses per-FU latency for its completion counter but reports pool-level `maxOpLatencies[opClass]` to the IQ via `fu_op_latency`. Adding a `fu_actual_latency` signal would enable tighter IQ scheduling.

**Validation:** VALIDATED AND ADOPTED. C++ `getOpLatency()` returns `maxOpLatencies[capability]` at [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193) — only the pool-level maximum is exposed. The hardware FUPool already computes per-FU latency internally for its completion counter (loaded from `capabilityMatrix[fu_idx][opClass].opLatency`), so exposing it via an additional `LatencyWidth`-wide output signal is nearly free (one additional output bus). The IQ can use `fu_actual_latency` for tighter wakeup scheduling — dependent instructions can be woken up earlier when the actual latency is shorter than `maxOpLatencies`, improving instruction-level parallelism for mixed-latency FU pools.

**Changes made:**
- Section 3.2: Added `fu_actual_latency` as a required signal in the allocation response table, with description noting it reports the per-FU latency used by the completion counter.
- Section 3.2: Replaced the "Design consideration — per-FU latency reporting" note (which discussed `fu_actual_latency` as optional) with a "Latency signal relationship" note that documents both `fu_op_latency` and `fu_actual_latency` as required signals with their distinct semantics.
- Section 3.2: Updated the response encoding table to include `fu_actual_latency` column.
- Section 3.2: Updated the "Note on undefined output values" to include `fu_actual_latency` in the don't-care list for failure cases.
- Section 7.6: Updated the "Summary of latency signal relationships" to reference `fu_actual_latency` as a required signal.
- Section 7.6: Updated the "Note on `fu_op_latency` vs completion counter latency" to mention `fu_actual_latency`.
- Section 7.12: Added new gem5 deviation entry documenting `fu_actual_latency` as a hardware addition.
- Section 3.7: Added `fu_actual_latency` to the PyMTL3 interface discrepancies table.

### Round-2 GLM issue 5 (MEDIUM): Completion counter decrement power not estimated — NOT ADOPTED

**Issue:** For 32 FUs with 5-bit counters, 32 parallel decrements per cycle. Clock-gating via `completionActive[fu]` is mentioned but not analyzed for power savings.

**Validation:** NOT ADOPTED. Power estimation is technology-dependent and beyond the scope of a functional specification. The spec already documents the clock-gating optimization (Section 2.5 hardware consideration note) and the fanout concern. Detailed power analysis belongs in an implementation guide.

### Kimi §3.6 / §3.7 (MEDIUM): `processFreeUnits()` trigger source and `unitBusy` write port over-counting

**Issue:** The spec does not explicitly document that `processFreeUnits()` is driven by the IEW stage tick (not by the IQ), and the Section 5.6 state summary table lists `numFU` write ports for squash and `numFU` for free without noting that these are worst-case counts that over-count the actual port requirements.

**Validation:** PARTIALLY VALIDATED. Section 3.6 already states "Called once per cycle by the IEW stage to release all FUs scheduled for freeing," so the trigger source is documented. However, the `unitBusy` write port over-counting is a genuine gap — the table lists `IssueWidth + numFU + numFU` write ports for `unitBusy`, which is infeasible at large `numFU`. In practice, squash writes are gated by `fu_squash_valid` and end-of-cycle free writes only touch FUs whose `unitBusy` is `true`, so the actual port requirement is much lower.

**Changes made:**
- Section 5.6: Added "Write port note" after the state summary table clarifying that the write port counts are worst-case, squash writes are gated by `fu_squash_valid`, and a real implementation would time-multiplex the squash and free paths.

### Kimi §4.3 (MEDIUM): No consolidated simultaneous event arbitration table

**Issue:** The spec documents allocation, free, squash, and completion interactions in separate sections but does not provide a consolidated table showing what happens when multiple state-mutating events occur simultaneously. This is critical for hardware implementers to get the priority ordering correct.

**Validation:** VALIDATED. The spec discusses squash-completion priority (Section 3.4), same-cycle visibility (Section 2.3), and filter evaluation ordering (Section 3.4), but these are scattered across multiple sections. A consolidated arbitration table would prevent implementation errors.

**Changes made:**
- Section 4.6: Added "Simultaneous Event Arbitration" subsection with a table covering all five combinations of simultaneous events (alloc+free, alloc+squash, completion+squash, free+squash, processFreeUnits+squash) and their correct resolution.

### Kimi §7.5 / GLM §8.2-8.6 (LOW): Missing C++ method documentation and PyMTL3 interface discrepancies

**Issue:** The spec's Section 3.6 function mapping does not cover `dump()`, `size()`, or the `funcUnits[]` vector. Additionally, the PyMTL3 interface definition file (`iq_fu_pool_ifc.py`) has several discrepancies with the block spec: `fu_alloc_no_need` is still present, `fu_op_pipelined` should be `fu_alloc_fu_pipelined`, `fu_alloc_inst_seqnum` and `fu_squash_*` signals are missing, and `OpClassWidth = 5` in `params.py` is insufficient for ~80 ARM op classes.

**Validation:** VALIDATED. C++ confirms `dump()` at [fu_pool.hh:190](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L190)/[fu_pool.cc:212-244](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L212) is debug-only, `size()` at [fu_pool.hh:187](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L187) returns `numFU`, and `funcUnits[]` at [fu_pool.hh:132](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L132) is simulation metadata. The PyMTL3 interface file discrepancies are confirmed by inspecting `iq_fu_pool_ifc.py` and `params.py`.

**Changes made:**
- Section 3.6: Added `fuPool->size()`, `fuPool->dump()`, and `funcUnits[]` vector entries to the gem5 function call mapping.
- Section 3.7: Added "PyMTL3 Interface Definition Discrepancies" subsection documenting six known discrepancies between the block spec and the PyMTL3 interface/parameter files.

### DS/GLM R1 (LOW): `pipelined[opClass]` do-not-care for unsupported opClasses

**Issue:** `pipelined[opClass]` is initialized to `true` via `pipelined.fill(true)` at [fu_pool.cc:93](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L93) and only set to `false` on first non-pipelined FU at [fu_pool.cc:127-128](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L127). If no FU supports a given opClass, `pipelined[opClass]` remains `true` (its initialization value), which is semantically misleading — an unsupported opClass has no pipelining property. The `capabilityList` guard in `getUnit()` at [fu_pool.cc:169](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L169) prevents any query of `pipelined[]` for unsupported opClasses, so this is functionally benign.

**Validation:** VALIDATED. C++ confirms the initialization and guard behavior.

**Changes made:**
- Section 2.1: Added note to `pipelined[]` table entry that for unsupported opClasses, `pipelined[opClass]` retains its initialization value of `true` and is a do-not-care value.

### DS/GLM R2 (MEDIUM): Multi-allocation port arbitration timing not quantified

**Issue:** For `IssueWidth > 1`, the spec recommends serializing same-opClass allocations within the cycle (option a in Section 2.7). The timing closure impact of this serialization is not discussed — if the single-allocation combinational path is already near the cycle limit, doubling it may not close timing.

**Validation:** VALIDATED. C++ calls `getUnit()` sequentially in a loop at [inst_queue.cc:920](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L920) with no parallel allocation. In hardware, the serialized path latency is `2 × (circular queue read + busy-bit check + busy-bit set + queue pointer advance)` for `IssueWidth = 2`.

**Changes made:**
- Section 2.7: Added "Timing closure note for option (a)" to the hardware consideration note, quantifying the serialized path latency and recommending the free-list bitmap approach as the default when serialization does not close timing.

### DS/GLM R3 (LOW): LIFO→FIFO transition rationale for `unitsToBeFreed`

**Issue:** The spec changes C++'s LIFO `unitsToBeFreed` drainage (`back()`/`pop_back()` at [fu_pool.cc:202-204](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L204)) to FIFO in hardware without explaining the rationale.

**Validation:** VALIDATED. C++ uses LIFO for O(1) vector removal simplicity — the order is semantically irrelevant since all entries are freed unconditionally. Hardware uses FIFO for deterministic, predictable freeing order.

**Changes made:**
- Section 5.3: Expanded the `unitsToBeFreed` FIFO description to include the C++ LIFO rationale (O(1) vector removal) and the hardware FIFO rationale (deterministic, predictable freeing order).

### DS/GLM R4 (LOW): Completion counter state for 1-cycle ops is do-not-care

**Issue:** For 1-cycle ops, `completionCounter[fu_idx]` and `completionActive[fu_idx]` are left in an undefined state (may hold stale values from prior allocations). The squash pseudocode correctly guards with `completionActive[fu_idx]`, so this is functionally safe, but the spec should be explicit.

**Validation:** VALIDATED. C++ confirms no `FUCompletion` event is created for 1-cycle ops at [inst_queue.cc:937-944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L937). The completion counter and active flag are not set for 1-cycle ops, leaving stale values.

**Changes made:**
- Section 2.5: Added note that `completionCounter[fu_idx]` and `completionActive[fu_idx]` are do-not-care state for 1-cycle ops, with explanation that stale values are never referenced and the squash pseudocode correctly guards with `completionActive[fu_idx]`.

### DS/GLM R5 (LOW): `fu_op_latency` asymmetry with per-FU completion counter

**Issue:** `fu_op_latency` reports pool-level `maxOpLatencies[opClass]` but the FUPool's internal completion counter uses per-FU latency. The IQ must use `fu_complete_valid` as the authoritative signal. The optional `fu_actual_latency` signal should be elevated to a stronger recommendation.

**Validation:** VALIDATED. C++ `getOpLatency()` returns `maxOpLatencies[capability]` at [fu_pool.hh:193-195](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193). The hardware FUPool uses per-FU latency for its completion counter (Section 7.6). The asymmetry is functionally correct but could confuse implementers.

**Changes made:**
- Section 3.2: Strengthened the `fu_actual_latency` design consideration from "low-risk enhancement" to an explicit recommendation for implementations that benefit from tighter IQ scheduling, with guidance on when the current approach is sufficient. Updated in Round-4: `fu_actual_latency` elevated from optional to required signal (see Round-4 DS-H1/GLM-m4/Kimi-gap entry).

### DS/GLM R6 (MEDIUM): `fu_free_next_cycle` signal removed

**Issue:** The `fu_free_next_cycle` signal was always `1`, making it functionally redundant. Both the block spec and top-level spec recommended removal. The deferred-free behavior should be an implicit design invariant.

**Validation:** VALIDATED. C++ `freeUnitNextCycle()` at [fu_pool.cc:193-197](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193) always defers to end-of-cycle — there is no "free immediately" option.

**Changes made:**
- Section 3.3: Removed `fu_free_next_cycle` from the interface table. Updated `fu_free_req_valid` description to include the deferred-free invariant. Added design note documenting the removal and rationale.
- Section 3.7: Updated PyMTL3 discrepancy entry for `fu_free_next_cycle` to reflect removal from block spec.
- Top-level spec Section 3.3.7: Removed `fu_free_next_cycle` from the IQ→FUPool request signal table. Added note documenting the removal.

### DS/GLM R8 (LOW): `unitBusy` write port budget recommendation

**Issue:** The Section 5.6 state summary table lists `IssueWidth + numFU + numFU` write ports for `unitBusy`, which is infeasible at large `numFU`. The spec notes this is worst-case but does not provide concrete guidance.

**Validation:** VALIDATED. The worst-case write port count is clearly infeasible for practical implementations. A recommended port budget with time-multiplexing strategy would guide implementers.

**Changes made:**
- Section 5.6: Added "Recommended write port budget" note after the write port note, recommending 1 port for allocation (time-multiplexed across `IssueWidth`) and 1 port for end-of-cycle free/squash (shared with squash priority), reducing total write ports from `IssueWidth + 2 × numFU` to 2 per register file.

### GLM/Kimi R7 (LOW): Top-level spec squash cross-reference error (7.7 → 7.8)

**Issue:** The top-level spec Section 3.3.7 note on squash references "FUPool block spec Sections 3.4 and 7.7" for the eager-free vs lazy-free comparison. The actual content is in Section 7.8 (Eager-Free Squash vs gem5 Lazy Free), not Section 7.7 (Per-FU Pipelined Tracking vs Pool-Level Flag).

**Validation:** VALIDATED. Section 7.7 documents per-FU pipelined tracking vs pool-level flag. Section 7.8 documents eager-free squash vs gem5 lazy free. The cross-reference in the top-level spec is incorrect.

**Changes made:**
- Top-level spec Section 3.3.7: Fixed squash note cross-reference from "Sections 3.4 and 7.7" to "Sections 3.4 and 7.8".

### GLM 5.4 / Kimi 5.4 (MEDIUM): Missing Section 7 deviation entry for `seqNum` parameter addition to `getUnit()`

**Issue:** The GLM and Kimi reviews identify the `seqNum` parameter addition to `getUnit()` as a medium-significance hardware deviation (Section 5.4 in both reviews). The block spec documents this in Section 3.6 (gem5 function call mapping) but does not have a dedicated deviation entry in Section 7, unlike all other significant deviations.

**Validation:** VALIDATED. C++ `getUnit()` at [fu_pool.hh:178](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L178) takes only `OpClass` — no `seqNum` parameter. The IQ manages the FU-to-instruction mapping externally via `FUCompletion` event objects ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)). In hardware, `getUnit(opClass, seqNum)` stores the seqnum in `completionSeqNum[fu_idx]` at allocation time, enabling completion identification and squash matching. This is a medium-significance deviation that should be documented in Section 7 for completeness and consistency with other deviation entries.

**Changes made:**
- Section 7.10: Added new deviation entry documenting the `seqNum` parameter addition, comparing gem5's external FU-to-instruction mapping via `FUCompletion` events with hardware's internal `completionSeqNum` register approach.

### GLM 5.5 / Kimi 5.5 (MEDIUM): Missing Section 7 deviation entry for per-FU completion state registers

**Issue:** The GLM and Kimi reviews identify the per-FU completion state registers as a medium-significance hardware deviation (Section 5.5 in both reviews). The block spec describes these registers in Section 5.5 (data structures) but does not have a dedicated deviation entry in Section 7, unlike all other significant deviations.

**Validation:** VALIDATED. C++ uses heap-allocated `FUCompletion` event objects ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)) with variable count and instruction pointers — no per-FU registers exist in the C++ FUPool. The hardware spec adds `completionCounter[numFU]`, `completionActive[numFU]`, `completionSeqNum[numFU]`, and `completionPipelined[numFU]` registers (Section 5.5), replacing the event-driven model with fixed-area cycle-accurate counters. This is the most significant hardware addition and should be documented in Section 7 for completeness.

**Changes made:**
- Section 7.11: Added new deviation entry documenting the per-FU completion state registers, comparing gem5's `FUCompletion` event objects with hardware's fixed register file approach, including storage type, multi-completion handling, `freeFU` flag mapping, and instruction identification.

### Round-3 DS/GLM/Kimi-1 (LOW): Multiple FUDesc entries with same op class, different latencies not explicitly called out

**Issue:** The spec documents the construction behavior implicitly through pseudocode — `maxOpLatencies` takes the maximum and `pipelined` takes the AND — but this is not called out as a design consideration. When two or more `FUDesc` entries provide the same op class with different latencies or pipelined properties, the pool-level summaries may not reflect any individual FU's actual properties.

**Validation:** VALIDATED. C++ confirms at [fu_pool.cc:124-128](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L124): `maxOpLatencies` takes the maximum, `pipelined` takes the AND. The per-FU `capabilityMatrix` entries store exact values, but the pool-level aggregation behavior deserves explicit mention for hardware designers configuring the FU pool.

**Changes made:**
- Section 2.1: Added "Multiple FUDesc entries with the same op class" paragraph explicitly documenting the conservative aggregation behavior and its implications.

### Round-3 DS-4 (LOW): `fu_squash_seqnum = 0` for full pipeline flush not explicitly justified

**Issue:** The spec mentions that `fu_squash_seqnum` can be set to 0 for a complete pipeline flush but does not explain why this works — the `>` comparison correctly excludes FUs with seqnum 0 (initial/reset value indicating not in use).

**Validation:** VALIDATED. The squash comparison `completionSeqNum[fu_idx] > fu_squash_seqnum` with `fu_squash_seqnum = 0` frees all FUs with `completionSeqNum > 0` (i.e., all active FUs). FUs with `completionSeqNum = 0` are not in use and are correctly excluded.

**Changes made:**
- Section 3.4: Expanded the "Full squash" paragraph to explain why `fu_squash_seqnum = 0` works, including the `>` comparison semantics and the meaning of seqnum 0.

### Round-3 DS-5 (LOW): `FUQueueDepth` unused entries not explicitly stated as don't-care

**Issue:** For op classes with fewer FUs than `FUQueueDepth`, the entries `funcUnitsIdx[size..FUQueueDepth-1]` are never accessed but this is not explicitly stated, which could confuse hardware implementers about initialization requirements.

**Validation:** VALIDATED. The `getFU()` operation wraps modulo `size` (valid entries), never accessing entries beyond `size`. The depth derivation pseudocode shows `funcUnitsIdx[size..FUQueueDepth-1] = don't care` but this could be more prominent.

**Changes made:**
- Section 5.2: Added "Unused entries" paragraph explicitly stating that entries beyond `size` are don't-care, never accessed by `getFU()`, and need not be initialized.

### Round-3 DS-6/GLM-6 (MEDIUM): Per-thread squash `fu_squash_tid` should be recommended for SMT designs

**Issue:** The `fu_squash_tid` extension is documented as optional, but for SMT designs the lazy-free approach for per-thread squashes wastes FU cycles for the entire duration of the squashed instructions' completion counters. The extension should be recommended (not just optional) for SMT implementations.

**Validation:** VALIDATED. C++ has no FUPool squash interface — the IQ handles per-thread squash by ignoring completions. The hardware eager-free approach is a design addition, and the `fu_squash_tid` extension enables correct eager-free for per-thread squashes at modest cost (`ThreadIdWidth` bits per FU).

**Changes made:**
- Section 2.9: Added "Per-thread squash extension (recommended for SMT designs)" paragraph with explicit recommendation for SMT implementations, including the squash comparison formula, cost analysis, and rationale. Updated in Round-4 to strengthen from "optional" to "recommended for SMT designs" with clearer language about the cost of not adopting the extension.

### Round-3 DS-7/GLM-5 (LOW): `completionSeqNum` truncation scheme not concretely specified

**Issue:** The spec mentions truncating `completionSeqNum` for squash comparison but does not provide a concrete scheme with wrap-around correctness analysis.

**Validation:** VALIDATED. The area savings from truncation are significant (~3× reduction in `completionSeqNum` storage). A concrete scheme with correctness analysis would guide implementers.

**Changes made:**
- Section 5.5: Added "Concrete truncation scheme" paragraph specifying a 16-bit truncated register with wrap-around subtraction comparison, threshold-based detection, and area savings calculation.

### Round-3 DS-8 (LOW): Completion buffer depth not tied to `CompletionWidth`

**Issue:** The completion buffer depth recommendation of `2 × IssueWidth` does not reference the `CompletionWidth` parameter, making the relationship between buffer depth and completion bus width unclear.

**Validation:** VALIDATED. The buffer depth depends on the completion bus width — with `CompletionWidth = Min(IssueWidth, numFU)`, the buffer needs to absorb at most one cycle's worth of overflow.

**Changes made:**
- Section 3.5: Updated the "Completion buffer depth" note to explicitly tie the `2 × IssueWidth` recommendation to the `CompletionWidth = Min(IssueWidth, numFU)` configuration, with rationale.

### Round-3 DS-3/GLM-3 (LOW): `fu_op_latency` vs per-FU latency asymmetry not consolidated

**Issue:** The asymmetry between the pool-level `fu_op_latency` output and the per-FU completion counter latency is discussed in Sections 2.5, 3.2, and 7.6 but never consolidated into a single authoritative statement.

**Validation:** VALIDATED. The information is scattered across multiple sections. A consolidated summary in Section 7.6 (where the deviation is documented) would improve clarity.

**Changes made:**
- Section 7.6: Added "Summary of latency signal relationships" paragraph consolidating the two latency signals, their semantics, and the `fu_complete_valid` authority rule, with cross-references to relevant sections.

### Round-3 Kimi-6 (MEDIUM): "Completion timing guarantee" should be a formal constraint

**Issue:** The "Completion timing guarantee" note in Section 2.5 is important enough to be elevated to a formal property in Section 8 (Functional Correctness Constraints) rather than being embedded in a note.

**Validation:** VALIDATED. The rule that `fu_complete_valid` is the authoritative completion signal (not `fu_op_latency`) is a critical correctness constraint that should be formally stated alongside the other constraints.

**Changes made:**
- Section 8: Added constraint 12 "Completion timing authority" formally stating that `fu_complete_valid` is the authoritative completion signal and the IQ must not rely on `fu_op_latency` for completion detection.

### Round-3 Kimi-7 (LOW): Filter evaluation ordering should be explicit in pseudocode

**Issue:** The filter evaluation ordering (Step 2 must run after Step 1) is documented as a note but should be part of the squash pseudocode's explicit sequencing for clarity.

**Validation:** VALIDATED. The ordering dependency is critical for correctness — if the filter runs concurrently with or before the squash loop, it would preserve entries for FUs about to be eagerly freed. Making the sequencing explicit in the pseudocode prevents implementation errors.

**Changes made:**
- Section 3.4: Updated squash pseudocode to use explicit "Step 1" and "Step 2" labels with a sequencing comment stating Step 2 must run after Step 1 has completed all `unitBusy` updates.

### Round-3 GLM-7 (LOW): `fu_complete_free_fu` semantics repeated in three locations

**Issue:** `fu_complete_free_fu` semantics are described in Section 2.8, Section 3.5, and the top-level spec Section 3.3.7. The descriptions are consistent but lack primary/secondary referencing.

**Validation:** PARTIALLY VALIDATED. The repetition serves different contexts (functionality, interface, top-level). Adding a cross-reference to the primary definition in Section 2.8 would reduce ambiguity.

**Changes made:**
- Section 3.5: Updated `fu_complete_free_fu` signal description to include "primary definition in Section 2.8" cross-reference.

### Round-4 DS-H1/GLM-m4/Kimi-gap (HIGH): `fu_actual_latency` elevated from optional to required signal

**Issue:** All three reviews recommend elevating `fu_actual_latency` from optional to required. The FUPool already computes per-FU latency internally for its completion counter, so exposing it is nearly free. The IQ can use it for tighter wakeup scheduling, improving instruction-level parallelism for mixed-latency FU pools.

**Validation:** VALIDATED. C++ `getOpLatency()` at [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193) returns only `maxOpLatencies[capability]` — the pool-level maximum. The hardware FUPool already computes per-FU latency from `capabilityMatrix[fu_idx][opClass].opLatency` for its completion counter. Exposing this via an additional `LatencyWidth`-wide output bus is nearly free hardware cost. The IQ can use `fu_actual_latency` to schedule wakeups at the actual completion time rather than the worst-case time, improving ILP when the actual latency is shorter than `maxOpLatencies`.

**Changes made:**
- Section 3.2: Added `fu_actual_latency` as a required signal in the allocation response table.
- Section 3.2: Replaced the "Design consideration — per-FU latency reporting" note with a "Latency signal relationship" note documenting both `fu_op_latency` and `fu_actual_latency` as required signals.
- Section 3.2: Updated the response encoding table to include `fu_actual_latency`.
- Section 3.2: Updated the "Note on undefined output values" to include `fu_actual_latency`.
- Section 7.6: Updated the "Summary of latency signal relationships" and "Note on `fu_op_latency` vs completion counter latency" to reference `fu_actual_latency` as a required signal.
- Section 7.12: Added new gem5 deviation entry for `fu_actual_latency`.
- Section 3.7: Added `fu_actual_latency` to the PyMTL3 interface discrepancies table.

### Round-4 GLM-M1/Kimi-gap (MEDIUM): `fu_op_latency` signal description does not explicitly note pool-level maximum

**Issue:** The `fu_op_latency` signal description in Section 3.2 says "Operation latency for the allocated FU's op class" without clearly noting it is a pool-level maximum that may overestimate the actual per-FU latency. This could confuse implementers into using `fu_op_latency` for completion detection instead of `fu_complete_valid`.

**Validation:** VALIDATED. C++ `getOpLatency()` at [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193) returns `maxOpLatencies[capability]` — the pool-level maximum. The hardware FUPool's completion counter uses per-FU latency from `capabilityMatrix[fu_idx][opClass].opLatency`, which may be shorter. The signal description should explicitly state this is a pool-level maximum and direct implementers to `fu_complete_valid` as the authoritative signal.

**Changes made:**
- Section 3.2: Updated `fu_op_latency` signal description to explicitly state "Pool-level maximum operation latency for the op class (`maxOpLatencies[opClass]`), which may overestimate the actual per-FU latency" and reference Section 2.5 and constraint 12 in Section 8.

### Round-4 DS-H3/GLM-M6 (HIGH): `fu_squash_tid` extension elevated from optional to recommended for SMT

**Issue:** The `fu_squash_tid` extension was documented as optional, but for SMT designs the lazy-free approach for per-thread squashes wastes FU cycles for the entire duration of the squashed instructions' completion counters. The extension should be recommended (not just optional) for SMT implementations.

**Validation:** VALIDATED. C++ has no FUPool squash interface — the IQ handles per-thread squash by ignoring completions. The hardware eager-free approach is a design addition, and the `fu_squash_tid` extension enables correct eager-free for per-thread squashes at modest cost (`ThreadIdWidth` bits per FU, e.g., 2 bits for 4-thread SMT). Without this extension, per-thread squashes must not assert `fu_squash_valid`, and the IQ must instead ignore completions for squashed instructions, which preserves correctness but delays FU freeing.

**Changes made:**
- Section 2.9: Updated "Per-thread squash extension" from "optional" to "recommended for SMT designs", strengthening the language to clearly state the extension should be adopted for SMT designs and explaining the cost of not adopting it (delayed FU freeing for per-thread squashes).

### Round-4 GLM-m1/Kimi-gap (LOW): `completionPipelined` asymmetry between squash and normal completion

**Issue:** The squash pseudocode clears `completionPipelined[fu_idx] ← false` for squashed FUs, but on normal pipelined completion, `completionPipelined` is never explicitly cleared — it retains its value from allocation until overwritten. This asymmetry is functionally correct but could confuse implementers.

**Validation:** VALIDATED. The asymmetry is functionally safe because `completionActive[fu_idx] = false` gates all reads of `completionPipelined` (completion output and squash matching). The squash clearing is for cleanliness (resetting to known state), not correctness. However, the spec should document this asymmetry explicitly to avoid confusion.

**Changes made:**
- Section 3.4: Added "Note on `completionPipelined` clearing in squash" after the squash pseudocode, explaining the asymmetry and stating that the squash clearing is for cleanliness, not correctness, with reference to Section 5.5 retention note.

### Round-4 GLM-m2 (LOW): Cross-references between pipelined discussion sections

**Issue:** Section 2.4 (pipelined concept), Section 2.8 (`fu_complete_free_fu` semantics), and Section 7.7 (gem5 deviation) discuss overlapping content about per-FU pipelined tracking without cross-referencing each other.

**Validation:** VALIDATED. The overlap is manageable because each section addresses the topic from a different angle, but cross-references would help readers navigate between related discussions.

**Changes made:**
- Section 2.4: Added cross-references to Section 2.8 and Section 7.7 in the "Safety of per-FU tracking" paragraph.
- Section 2.8: Added cross-reference to Section 2.4 and Section 7.7 in the "C++ baseline vs hardware improvement" paragraph.

### Round-4 Kimi-gap (LOW): `fu_complete_free_fu` primary definition cross-reference in Section 3.5

**Issue:** Section 3.5 describes `fu_complete_free_fu` semantics but does not clearly indicate that Section 2.8 is the primary definition. The current text says "primary definition in Section 2.8" but could be more prominent.

**Validation:** VALIDATED. Adding a clearer "Primary definition" marker in Section 3.5 would help readers find the authoritative description.

**Changes made:**
- Section 3.5: Updated `fu_complete_free_fu` signal description to include "**Primary definition** in Section 2.8; this section provides the interface-level specification."
