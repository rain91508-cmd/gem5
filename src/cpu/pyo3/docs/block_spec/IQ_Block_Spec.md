# IQ — Instruction Queue: Block-Level Specification

## 1. Block Overview

The Instruction Queue (IQ) sits between the Dispatch (within IEW) and Execute stages of the O3 pipeline. It is the **scheduling engine** of the out-of-order core: every instruction that has been renamed and dispatched enters the IQ, which tracks operand dependencies, wakes consumers when producers complete, selects the oldest ready instructions per operation class, allocates functional units, and issues instructions to Execute.

**Primary responsibilities:**

1. **Dependency tracking** — Maintain a producer-consumer dependency graph keyed by physical register. When a producer completes, the IQ walks the graph to wake all dependents.
2. **Wakeup and select scheduling** — Age-ordered priority queues per operation class. Each cycle, the IQ selects the globally oldest ready instruction(s) subject to FU availability and issue-width constraints.
3. **IQ-internal regScoreboard** — A separate structure from the main Scoreboard that receives the same update events, maintained locally so that dispatch-time source-operand readiness checks and writeback-time wakeup both operate without external Scoreboard reads on the critical path.
4. **Non-speculative / barrier scheduling** — Certain instructions (e.g., fences, system operations) must not issue until explicitly released by Commit via `iq_non_spec_seqnum`. Barriers additionally insert into the MemDepUnit. When a barrier completes execution, the MemDepUnit is notified, which releases dependent memory instructions.
5. **Memory replay coordination** — Four distinct replay paths (reschedule, replay, retry, block) for memory instructions that encounter TLB misses, cache misses, or cache blocking.
6. **FU allocation** — Request functional units from the FUPool, track pipelined vs. non-pipelined occupancy, and free units on completion.
7. **Commit notification** — Free IQ entries for committed instructions. The IQ does not determine commit eligibility — that is the ROB's responsibility via the `can_commit` flag (set by writeback). The IQ simply receives `iq_commit_seqnum` from Commit, which has already verified that the ROB head instruction has completed execution (`rob_head_ready`).
8. **Squash handling** — Invalidate all entries younger than the squash point; the IQ-internal regScoreboard is implicitly corrected.
9. **SMT partitioning** — The IQ is partitioned across SMT threads according to the configured sharing policy (Dynamic, Partitioned, or Threshold). Each thread's entry usage is tracked independently.

The IQ occupies the position shown in the top-level architecture spec Section 2.9.

---

## 2. Detailed Functionality

### 2.1 Instruction Insertion

The IQ receives dispatched instructions via the `iq_insert_valid[MaxWidth]` / `iq_insert_inst[MaxWidth]` / `iq_insert_qualifier[MaxWidth]` interface (Section 3.3.5 of the top-level spec). Up to `MaxWidth` instructions may be inserted per cycle, matching the dispatch width. The 2-bit `iq_insert_qualifier` per slot encodes three insertion modes:

| Qualifier | Meaning | Behavior |
|-----------|---------|----------|
| `00` | Normal speculative | Full insert: `addToDependents` + `addToProducers` + memory-dependency or `addIfReady` |
| `01` | Non-speculative | Skip `addToDependents`, skip `addIfReady`; add to `nonSpecInsts` map; wait for `iq_non_spec_seqnum` |
| `10` | Barrier | Same as non-spec (`01`) + `memDepUnit.insertBarrier()` |
| `11` | Reserved | **Fatal error.** Hardware must treat this encoding as an invalid qualifier and assert a fatal error. It must not be silently treated as any other qualifier. |

#### 2.1.1 Normal Insertion (qualifier = `00`)

1. **Allocate entry** — `IQUnit::insert(inst)` decrements `_freeEntries`, increments per-thread count.
2. **addToDependents(inst)** — For each source physical register not yet ready (per `iqii_src_ready[i]`): check IQ-internal `regScoreboard` to see if the register was already marked ready by a prior writeback (i.e., the register's value is already available because a previous producer completed execution before this instruction was dispatched). If the regScoreboard shows it is ready, mark the source ready immediately (`markSrcRegReady`). If still not ready, insert the instruction as a consumer into the dependency graph at that register's index.
3. **addToProducers(inst)** — For each destination physical register: assert the dependency graph entry is empty (**double-produce invariant** — see Section 2.1.6), set the producing instruction in the dependency graph head node, and clear `regScoreboard[dest_reg] = false` (register is now busy).
4. **MemDepUnit or addIfReady** — If the instruction is a memory reference (`isMemRef`): call `memDepUnit[tid].insert(inst)`. Otherwise: call `addIfReady(inst)`.

#### 2.1.2 Non-Speculative Insertion (qualifier = `01`)

1. **Allocate entry** — Same as normal.
2. **Add to nonSpecInsts map** — `nonSpecInsts[seqNum] = inst`. This map is keyed by sequence number so that `scheduleNonSpec(seqNum)` can find the instruction when Commit signals readiness.
3. **addToProducers(inst)** — Same as normal: register destination registers as producers and mark them busy in regScoreboard.
4. **Skip addToDependents** — Non-speculative instructions do **not** register source-operand dependency edges. They will not be woken by producer completion through the normal wakeup path. See Section 2.7 for the readiness resolution mechanism.
5. **Skip addIfReady** — Even if all sources are already ready, the instruction is not eligible for issue until explicitly released.
6. **MemDepUnit** — If memory reference: call `memDepUnit[tid].insertNonSpec(inst)`.

#### 2.1.3 Barrier Insertion (qualifier = `10`)

Barrier insertion is a **superset** of non-speculative insertion:

1. **memDepUnit[tid].insertBarrier(inst)** — Register the barrier in the memory dependence unit first.
2. **Non-speculative insert** — Delegate to the non-speculative path (Section 2.1.2) for all remaining steps.

Barriers are always non-speculative. The 2-bit encoding (`10`) encodes this relationship: asserting barrier without non-speculative is architecturally impossible.

#### 2.1.4 `addIfReady(inst)`

After all dependencies are checked, if `inst->readyToIssue()` (all source registers ready and `canIssue` flag set):

**`readyToIssue()` predicate:**
- **Non-memory instructions:** `can_issue && all(src_ready[])` — all source register ready bits are set and the `can_issue` flag is asserted.
- **Memory instructions:** `can_issue && all(src_ready[]) && mem_deps_ready` — in addition to source readiness, the MemDepUnit must have asserted `mdu_wakeup_valid` for this instruction, setting the `mem_deps_ready` bit.

> **Note on `readyToIssue()` vs issue eligibility:** The `readyToIssue()` predicate determines whether an instruction enters the `readyInsts` ready queue. Actual issue eligibility (whether an instruction in `readyInsts` can be selected for issue) has additional gates: `!bc_serialize_after_active[tid]` (Section 2.13) and `!any(broadcast_wakeup_pending)` (Section 2.2). See Section 2.5 "Issue eligibility gating" for the full conditions.

- **Non-memory instructions**: Push onto `readyInsts[op_class]` priority queue. Update the global age-ordered `listOrder` if this instruction is older than the current head of its op-class queue.
- **Memory instructions**: `addIfReady()` does **not** directly enqueue the instruction into `readyInsts`. Instead, it notifies the MemDepUnit via `mdu_regs_ready_notify` / `mdu_regs_ready_inst` that register operands are resolved. The MemDepUnit checks if memory ordering dependencies are also satisfied. If `memDeps == 0`, the MemDepUnit pushes a wakeup (`mdu_wakeup_valid` / `mdu_wakeup_seqnum`) in the next cycle. When the wakeup arrives, the IQ sets the `mem_deps_ready` scoreboard bit and the instruction is then enqueued into `readyInsts` via `addReadyMemInst()`. This two-step process (notify → wakeup → enqueue) means the IQ's ready queue is updated only after the MemDepUnit's wakeup, not at `addIfReady()` call time. See the MemDepUnit block spec Section 2.4 for details. This means memory instructions whose registers become ready at dispatch receive the MemDepUnit wakeup in cycle N+1 and are select-eligible in cycle N+2 (for `IQ_WAKE_SELECT_CYCLES = 1`), not cycle N — a 2-cycle latency penalty compared to non-memory instructions that are eligible for select in the same cycle their registers become ready. The "cycle N+1" refers to when the wakeup arrives at the IQ, not when the instruction is select-eligible.

**Memory instruction dispatch-to-select timing diagram (for `IQ_WAKE_SELECT_CYCLES = 1`):**
```
Cycle N:   Dispatch inserts memory instruction
           addToDependents() + addToProducers() complete
           addIfReady() called → all src regs ready
           IQ asserts mdu_regs_ready_notify to MemDepUnit

Cycle N+1: MemDepUnit processes regs_ready event
           If mem_deps satisfied: MemDepUnit asserts mdu_wakeup_valid
           IQ receives mdu_wakeup_valid, sets mem_deps_ready = true
           IQ calls addReadyMemInst(), enqueues into readyInsts[op_class]

Cycle N+2: Instruction eligible for select in scheduleReadyInsts()
           (If FU available and !bc_serialize_after_active)
```

**Design consideration — `memDeps == 0` fast path:** The 2-cycle dispatch-to-select latency for memory instructions represents a measurable IPC impact for memory-bound workloads with short dependence chains. An optimization is available when a memory instruction has no memory ordering dependencies at `addIfReady()` time: if the MemDepUnit exposes a combinational `memDeps == 0` signal (indicating that the instruction has no prior memory operations that could create ordering constraints), the IQ can immediately enqueue the instruction into `readyInsts[op_class]` without waiting for the MemDepUnit round-trip. This eliminates 1 cycle of latency, reducing the dispatch-to-select path from 2 cycles to 1 cycle for memory instructions with no memory dependencies (e.g., the first load in a sequence). The C++ implementation achieves this implicitly because `memDepUnit.regsReady()` directly calls `iqPtr->addReadyMemInst()` within the same function call when `memDeps == 0` ([mem_dep_unit.cc:603-612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603)). The push/wakeup model (Section 7.1) adds 1 cycle of latency for all memory instructions; the `memDeps == 0` fast path recovers this latency for the common case of independent memory operations. This optimization requires the MemDepUnit to provide a combinational output indicating whether the instruction has outstanding memory dependencies, which adds a small amount of logic to the MemDepUnit's insert path.

#### 2.1.5 `recordProducer(inst)`

Called **only for NOPs** that bypass IQ insertion (`add_to_iq = false` in IEW dispatch). Simply calls `addToProducers(inst)` to register destination registers in the dependency graph without inserting the instruction into the IQ. NOPs are handled entirely by the IEW dispatch stage — they are marked as issued, executed, and can-commit at dispatch time ([iew.cc:1054-1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1054-L1056)), and never reach the IQ insert interface. The only IQ-side effect of a NOP is the `recordProducer()` call, which ensures that the NOP's destination registers are marked busy in the dependency graph and regScoreboard so that dependent instructions are properly tracked. In hardware, this is implicit in the insert operation — no separate signal is needed.

**Zero-destination-register NOPs:** If a NOP has zero destination registers (`numDestRegs() == 0`), `addToProducers()` iterates zero times and the call is a no-op — no dependency graph entries or regScoreboard updates are produced. This is correct because such a NOP has no architectural side effects on the register file, and no dependent instructions can exist for its (nonexistent) destination registers.

#### 2.1.6 Double-Produce Invariant

In `addToProducers()`, the IQ panics if the dependency graph entry for a destination physical register is already occupied ([inst_queue.cc:1521-1526](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1521)). Two in-flight instructions must never claim the same physical destination register. A hardware implementation must treat a double-produce as a **fatal error** — the dependency graph entry for a destination register must be empty when an instruction is inserted as a producer.

---

### 2.2 Dependency Graph

The dependency graph is an **array of singly-linked lists**, one per physical register. Each list's head node holds the producer instruction; subsequent nodes hold consumer instructions waiting for that register.

#### Operations

| Operation | When | Effect |
|-----------|------|--------|
| `setInst(idx, inst)` | `addToProducers` (dispatch) | Set head node to producing instruction |
| `clearInst(idx)` | `wakeDependents` (writeback) or squash | Clear head node |
| `insert(idx, inst)` | `addToDependents` (dispatch) | Insert consumer at head of consumer chain |
| `pop(idx)` | `wakeDependents` (writeback) | Remove and return newest consumer (LIFO insertion order — the most recently inserted consumer, not the youngest by sequence number) |
| `remove(idx, inst)` | Squash handling | Remove a specific consumer from the chain |
| `empty(idx)` | `addToProducers` (assert), `wakeDependents` (assert) | Check if consumer chain is empty |

#### Hardware Mapping
- A **producer CAM** indexed by physical register, holding the producer instruction pointer (or simply a "produced" bit).
- A **consumer list per register** (implemented as a compact linked-list SRAM or CAM), where each entry holds a consumer instruction pointer.

**Recommended hardware structure:** For a hardware implementation, the dependency graph should be organized as a **producer SRAM + consumer CAM** hybrid:

1. **Producer table** — An SRAM array of `NumPhysRegs` entries, indexed by physical register flat index. Each entry stores: `{valid, producer_seqnum, consumer_head_ptr, wakeup_pending}`. The `consumer_head_ptr` is an index into the consumer pool SRAM. The `wakeup_pending` bit is set when wakeup deferral occurs (consumer chain not fully drained in one cycle, Section 2.4). This is a simple SRAM read/write — no CAM needed for the producer side because the index (physical register number) is known at both insert and wakeup time.

   **SRAM port analysis:** The producer table must support the following concurrent accesses per cycle:
   - **Dispatch (addToProducers):** Up to `MaxWidth` writes per cycle (one per dispatched instruction's destination register). Each write sets the head node and consumer_head_ptr. Total write ports needed: at least 1 (with time-division multiplexing across `MaxWidth × MaxDestRegs` destination registers) or `MaxWidth × MaxDestRegs` (for fully parallel writes).
   - **Dispatch (addToDependents):** Up to `MaxWidth × MaxSrcRegs` reads per cycle (one per dispatched instruction's source register). Each read checks if the producer entry exists and retrieves the consumer_head_ptr for chain insertion. Total read ports needed: at least 1 (with TDM) or `MaxWidth × MaxSrcRegs` (for fully parallel reads).
   - **Writeback (wakeDependents):** Up to `MaxWidth` read-modify-write accesses per cycle (one per completing producer's destination register). Each access reads the consumer chain, traverses it, then clears the head node and sets regScoreboard. Total read-write ports needed: at least 1 (with TDM) or `MaxWidth × MaxDestRegs` (for fully parallel).
   
   For a fully parallel implementation, the producer table needs `MaxWidth × MaxSrcRegs` read ports + `MaxWidth × MaxDestRegs` write ports, which is impractical for large configurations. The recommended approach is time-division multiplexing: dispatch accesses are spread across sub-cycles within the main clock cycle, or the dispatch path is pipelined so that `addToDependents` and `addToProducers` complete over 2 sub-cycles. For `IQ_WAKE_SELECT_CYCLES = 2`, the dispatch and writeback accesses naturally fall in different pipeline stages, reducing port contention.

2. **Consumer pool** — A fixed-size SRAM of `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` entries. Each entry stores: `{valid, consumer_seqnum, next_ptr}`. The `next_ptr` links consumers into a per-register chain. A free-list allocator manages consumer pool entries. At insert time (`addToDependents`), a free entry is allocated from the pool and linked into the chain for the source register. At wakeup time (`wakeDependents`), entries are popped from the chain and returned to the free list. At squash time, entries are removed from the chain by walking the list and matching the squashed instruction's sequence number.

   **Free-list allocator implementation:** A LIFO stack is recommended for the consumer pool free-list. The stack depth equals `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE`, with each entry storing a `log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE)`-bit index. The LIFO stack provides O(1) allocate and deallocate with minimal hardware (a stack pointer register + SRAM for the stack body). Fragmentation is not a concern because all consumer pool entries are identical in size — a freed entry is interchangeable with any other. The stack pointer wraps on overflow/underflow; overflow triggers the broadcast-wakeup fallback (Section 2.2). An alternative is a bitmap + priority encoder (avoids any fragmentation concern but has higher area due to the wide OR-reduction tree); for typical configurations the LIFO stack is simpler and sufficient.

   **Free-list initialization order:** A LIFO stack initialized with entries 0, 1, 2, ..., N-1 will allocate in reverse order (N-1 first, then N-2, etc.). This is functionally correct but has implications for SRAM access patterns in multi-banked consumer pool SRAMs — reverse-order allocation may cause bank conflicts. Hardware teams may want to initialize the free-list in interleaved order (e.g., 0, k, 2k, ..., 1, k+1, 2k+1, ..., where k is the number of banks) to improve bank-level parallelism for multi-banked consumer pool SRAMs. The initialization order is a design choice that does not affect functional correctness — this is an optional optimization for power/performance.

3. **Wakeup CAM** — The consumer pool entries' `consumer_seqnum` fields are compared against the completing producer's destination register(s) during wakeup. However, since the dependency graph is indexed by physical register (not by instruction), the wakeup does not require a full CAM scan — it directly accesses the consumer chain at the producer's destination register index. This is an SRAM lookup, not a CAM match, which is a key advantage of the dependency graph structure over a flat CAM-based wakeup.

This structure avoids the O(IQSize) CAM scan per wakeup that a flat instruction-entry CAM would require, replacing it with an O(consumers_per_register) linked-list traversal that is typically much shorter.

The graph is cleared implicitly: `pop()` drains consumers at writeback time; `clearInst()` is called after all consumers are woken.

#### Consumer Pool Overflow Handling

The C++ implementation uses dynamic memory allocation (`new DepEntry` at [dep_graph.hh:195](file:///home/cp/gem5/src/cpu/o3/dep_graph.hh#L195)) for consumer chain nodes, so there is no overflow. In hardware, the consumer pool is a fixed-size SRAM (Section 5.1), bounded by `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` (design parameter, Section 6). When the consumer pool is exhausted during `addToDependents()`, the IQ cannot insert the instruction as a consumer into the dependency graph.

**Overflow fallback — broadcast wakeup:** When a consumer pool entry is unavailable for a source register dependency:

1. The instruction's source-ready bit for that register is **force-set** (marked ready) even though the producer has not yet completed. This prevents the instruction from being stuck waiting for a dependency edge that was never inserted.
2. The instruction may become eligible for `addIfReady()` prematurely (before the producer completes). To prevent incorrect execution, the IQ maintains a **broadcast-wakeup pending flag** per IQ entry. When set, the instruction is held in the ready queue but gated from issue.
3. When any producer completes writeback, the IQ performs a **broadcast wakeup scan**: all entries with the broadcast-wakeup pending flag set are checked against the completing producer's destination registers. If a match is found, the pending flag is cleared for that source register. When all pending flags are cleared, the instruction is eligible for issue.
4. The broadcast-wakeup scan is O(IQSize) per writeback, which is acceptable as a fallback path because consumer pool overflow is expected to be rare (the pool is sized for the common case). **Power impact:** The broadcast-wakeup scan is only activated when at least one entry has `broadcast_wakeup_pending` set. A simple OR-reduction gate across all entries' `broadcast_wakeup_pending` flags can gate the scan logic's clock enable, ensuring zero dynamic power cost in the common (no-overflow) case. When the scan is active, the per-entry comparison logic consumes dynamic power proportional to `IQSize × MaxSrcRegs × NumWritebackPorts`. For `IQSize = 128`, `MaxSrcRegs = 8`, `NumWritebackPorts = 4`, this is 4096 comparator activations per cycle — modest compared to the main dependency graph wakeup logic.

**Broadcast-wakeup scan implementation:** For `IQSize ≤ 128`, a combinational parallel compare is recommended — all IQ entries' source register tags are compared against the completing producer's destination register(s) in a single cycle. This is feasible within typical cycle-time budgets for moderate IQ sizes. For larger IQs (`IQSize > 128`), a multi-cycle sequential scan is recommended, controlled by the design parameter `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` (default 1). In multi-cycle mode, the scan processes `IQSize / IQ_BROADCAST_WAKEUP_SCAN_CYCLES` entries per cycle, and the `broadcast_wakeup_pending` flags are cleared incrementally. The instruction remains gated from issue until all its pending flags are resolved. The scan is triggered only when `broadcast_wakeup_pending` is set for at least one entry, so the power cost is zero in the common (no-overflow) case. For `IQSize > 128` with frequent overflow events, the power cost of the combinational parallel compare could be significant; in such configurations, the sequential scan is recommended as the default.

#### Sizing Guidance

The consumer pool should be sized to `IQSize × MaxSrcRegs` (every IQ entry consuming all source registers). In practice, the average number of unresolved dependencies per instruction is much lower. A hardware implementation may choose a smaller pool (e.g., `IQSize × 4`) to save area, accepting occasional broadcast-wakeup fallback. The `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` parameter allows this trade-off.

#### Dependency Graph Lifecycle

The dependency graph entries follow a well-defined lifecycle across the four operations that touch them:

| Phase | Operation | Producer Entry | Consumer Entry | regScoreboard |
|-------|-----------|----------------|----------------|---------------|
| **Insert** (dispatch) | `addToProducers()` | Set head node to producing instruction | — | `regScoreboard[dest] = false` |
| **Insert** (dispatch) | `addToDependents()` | — | Allocate from consumer pool, link into chain at `src_reg` | Read `regScoreboard[src]` to check readiness |
| **Wakeup** (writeback) | `wakeDependents()` | Walk consumer chain, `markSrcRegReady()` + `addIfReady()` per consumer; `clearInst()` after chain drained | Pop from chain, return to free list | `regScoreboard[dest] = true` |
| **Squash** | `doSquash()` | `clearInst()` to release DynInstPtr | `dependGraph.remove()` for non-ready source regs (Path A/B only) | No explicit update (stale entries safe) |

**Key invariants maintained across the lifecycle:**
1. A producer entry is set exactly once (at insert) and cleared exactly once (at wakeup or squash).
2. A consumer entry is allocated at insert and freed at wakeup (popped) or squash (removed).
3. `regScoreboard[dest]` transitions: `false` (at `addToProducers`) → `true` (at `wakeDependents` after chain drained). Never explicitly rolled back on squash.
4. The double-produce invariant: `addToProducers()` asserts the producer entry is empty before setting it.

---

### 2.3 IQ-Internal regScoreboard

The IQ maintains `regScoreboard[NumPhysRegs]` — a **separate structure** from the main Scoreboard that receives the same update events. It is not a copy or mirror of the main Scoreboard; rather, it is an independently initialized bit array that is updated by the same events that drive the main Scoreboard (producer dispatch clears, writeback sets). The IQ-internal regScoreboard avoids querying the main Scoreboard on the critical scheduling path.

**Relationship to the main Scoreboard:**

| Property | Main Scoreboard | IQ-Internal regScoreboard |
|----------|----------------|--------------------------|
| Initialization | Set ready for initial architected registers | All `false` (busy) at reset |
| Update: dispatch | Set busy via `wb_sb_clear_req_*` | Set `false` in `addToProducers` |
| Update: writeback | Set ready via `wb_sb_set_req_*` | Set `true` in `wakeDependents` |
| Update: squash | Explicit recovery via `setReg()` calls | No explicit recovery (see below) |
| Read by | Rename, IEW dispatch | IQ `addToDependents` only |

The two structures converge to the same state over time because they observe the same events. The IQ-internal regScoreboard starts with all entries `false` (busy), which is conservative: any register not yet produced is correctly marked busy. As instructions flow through, `addToProducers` and `wakeDependents` bring the regScoreboard into alignment with the main Scoreboard.

**Update semantics:**

| Event | Action | Location |
|-------|--------|----------|
| `addToProducers` (dispatch) | `regScoreboard[dest_reg] = false` (busy) | [inst_queue.cc:1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531) |
| `wakeDependents` (writeback) | `regScoreboard[dest_reg] = true` (ready) | [inst_queue.cc:1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168) |

**Dispatch-time usage:** In `addToDependents`, for each source register not yet ready per `iqii_src_ready[i]`, the IQ checks `regScoreboard[src_reg]`. If the register was already marked ready by a prior writeback (the producer completed execution before this instruction was dispatched), the IQ marks the source ready immediately rather than inserting a dependency edge.

**Same-cycle writeback-dispatch interaction:** In the C++ implementation, `IEW::tick()` processes writeback before dispatch ([iew.cc:1455-1463](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455): `executeInsts()` and `writebackInsts()` run before the dispatch loop). This means that a producer completing writeback in the same cycle as a consumer is dispatched will have already set `regScoreboard[dest_reg] = true` before the consumer's `addToDependents()` checks it. A hardware implementation must ensure the same ordering: writeback updates to `regScoreboard` must be visible to dispatch's `addToDependents()` in the same cycle. For `IQ_WAKE_SELECT_CYCLES = 1`, this means the writeback→regScoreboard update and the dispatch→addToDependents read must be combinational within the same cycle — the regScoreboard write from `wakeDependents()` must propagate to the `addToDependents()` read path without a register boundary in between.

**Interaction with `IQ_WAKE_SELECT_CYCLES = 2`:** When wakeup and select are pipelined across two cycles, the writeback stage (cycle N) and the dispatch stage may be in different pipeline phases. The `regScoreboard` update from `wakeDependents()` in the wakeup stage is latched into the select-ready register at the end of cycle N. If dispatch's `addToDependents()` runs in the same cycle as writeback (cycle N), the same combinational visibility requirement applies — the regScoreboard write must propagate to the addToDependents read within cycle N. If dispatch runs in the select stage (cycle N+1), the regScoreboard update is already registered and naturally visible. A hardware implementation must ensure that whichever cycle dispatch occupies, the regScoreboard state observed by `addToDependents()` includes all writeback updates from the current or prior cycle. The simplest approach is to run dispatch in the same cycle as writeback (matching the C++ model) with combinational regScoreboard forwarding; alternatively, dispatch can be placed in the select cycle where the registered regScoreboard is already up-to-date.

**Squash behavior:** The regScoreboard does **not** need explicit rollback on squash. It is implicitly corrected by the following mechanism:

1. **Squashed producers leave stale `false` entries**: When a squashed instruction had registered as a producer via `addToProducers`, `regScoreboard[dest_reg]` was set to `false` (busy). During squash, `doSquash()` clears the dependency graph head node (`dependGraph.clearInst(dest_reg)`) but does **not** set `regScoreboard[dest_reg] = true`. The entry remains `false` (busy) even though the producer will never write back.

2. **Stale entries are safe because squashed physical registers are unreachable**: After a squash, Rename remaps the architectural register to a new physical register. The old physical register (the squashed producer's destination) is returned to the free list. No new instruction will reference the old physical register as a source — all newly-dispatched instructions will use the new physical register assigned by Rename. Therefore, the stale `regScoreboard` entry for the old physical register will never be queried by `addToDependents()`.

3. **Re-allocation overwrites stale entries**: When the old physical register is eventually re-allocated to a new producer, `addToProducers()` will set `regScoreboard[dest_reg] = false` again, overwriting the stale entry. If the register was already `false`, this is a no-op.

4. **No window of incorrect behavior**: Between the squash and the Rename remapping, could an in-flight instruction reference the stale physical register? No — any instruction dispatched before the squash but not yet in the IQ is younger than the squash point and will itself be squashed. The squash signal arrives at IEW via the backward time buffer, and IEW processes it before inserting any new instructions.

This means the regScoreboard is always locally consistent with the events that drive it (producer dispatch clears, writeback sets), so no separate IQ-side recovery pass is needed. For the multi-cycle squash interaction with regScoreboard, see Section 2.11.

**Hardware sequencing constraint:** The implicit correction argument relies on the invariant that the squash signal reaches Rename and the IQ before any newly-renamed instructions enter `addToDependents()`. In the C++ implementation, this is guaranteed by `IEW::tick()` processing order: `checkSignalsAndUpdate()` (squash) runs before the dispatch path, so no new instructions are inserted while a squash is pending. A hardware implementation must ensure the same ordering — the backward bus squash signal must arrive at the IQ and Rename before any newly-renamed instructions from post-squash execution reach the IQ's insert interface. This is a standard pipeline design constraint but must be explicitly verified during timing closure.

**Multi-cycle squash interaction:** During a multi-cycle squash walk (Section 2.11), the dispatch stall mechanism (deasserting `iq_insert_ack[MaxWidth]` for the squashed thread) is what closes the timing window for regScoreboard correctness. Without the dispatch stall, newly-dispatched instructions from the squashed thread could reference stale physical registers in `addToDependents()` before the squash walk has finished clearing the dependency graph. The stall ensures that no new `addToDependents()` calls occur for the squashed thread until the squash walk is complete, preserving the invariant that stale regScoreboard entries are never queried.

**Warm-up period:** Before any instruction has completed, the entire `regScoreboard` is `false` (busy), and the dependency graph is empty. The first instruction dispatched will find all its source registers marked as not-ready (busy) in the IQ's internal `regScoreboard`, but the `iqii_src_ready[i]` bits from Rename correctly indicate which registers are initially ready. The two-level check in `addToDependents()` at [inst_queue.cc:1466-1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1466) handles this correctly: the `iqii_src_ready[i]` bits gate whether `regScoreboard` is even consulted. The `regScoreboard` converges to a correct state as instructions flow through the pipeline, and the convergence time is bounded by the maximum instruction latency (the time for the first producer to complete and call `wakeDependents()`). **Verification consideration:** During the warm-up period, the regScoreboard is not a reliable source of readiness information — it may contain stale `false` entries for registers that are actually ready (initially-ready architectural registers). Verification teams should be aware that the regScoreboard is only guaranteed to be consistent after the first round of producers has completed writeback. Before that point, the `iqii_src_ready[i]` bits from Rename are the authoritative source of readiness. Testbench checks that directly read the regScoreboard during warm-up may produce false negatives.

**Initialization:** All entries are initialized to `false` (busy) at reset. This is correct because at reset no physical registers have been produced yet; the initial architectural state is established by Rename mapping the initial architected registers to their physical counterparts and the main Scoreboard marking those as ready. The IQ-internal regScoreboard will converge to the correct state as instructions flow through: the first `addToProducers` calls will set busy, and the first `wakeDependents` calls will set ready. **Convergence guarantee:** The `iqii_src_ready[i]` bits received from Rename at dispatch time correctly reflect the main Scoreboard's state (including initially-ready architectural registers), so the regScoreboard check in `addToDependents` is effectively bypassed for registers that are already ready at dispatch time. This means the first few instructions dispatched after reset will have their source readiness determined entirely by the `iqii_src_ready[i]` bits from Rename, not by the IQ's regScoreboard. The C++ code at [inst_queue.cc:503-509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L503) confirms this with a comment: "the instruction should have been correctly told if those registers are ready in rename."

---

### 2.4 Wakeup

Wakeup is triggered by the `iq_wakeup_valid[MaxWidth]` / `iq_wakeup_inst[MaxWidth]` interface when producer instructions complete execution (writeback). Up to `MaxWidth` producers may complete per cycle, each triggering an independent wakeup.

**`wakeDependents(completed_inst)` process:**

1. If the instruction is a memory reference: notify `memDepUnit[tid].completeInst(inst)` and mark `clearInIQ()` + `memOpDone(true)`.
2. If the instruction is a read barrier or write barrier (non-memory-reference barrier): notify `memDepUnit[tid].completeInst(inst)`. This releases any memory instructions that were waiting for the barrier to complete, allowing them to become ready for scheduling through the MemDepUnit's `mdu_wakeup_valid` / `mdu_wakeup_seqnum` wakeup path (Section 3.5). The MemDepUnit pushes wakeups for dependent instructions in the next cycle after the `completeInst` notification.
3. For each destination physical register of the completed instruction:
   a. Skip if `isAlwaysReady()` (fixed-mapping registers).
   b. Decrement pinned-write counter; skip if pinned writes remain. **Pinned registers** are an ISA-specific feature (primarily ARM SVE) where a physical register is "pinned" to a producer until a configurable number of writes have completed. The `numPinnedWritesToComplete()` counter is decremented each time a writeback occurs for the register; the register is not marked ready until the counter reaches zero. This prevents premature wakeup of consumers that depend on the final value of a multi-write register. See [inst_queue.cc:1127-1135](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1127) for the C++ implementation.
   c. **CAM match**: Walk the consumer chain in the dependency graph at `dest_reg->flatIndex()` via `dependGraph.pop()`. For each consumer: call `markSrcRegReady()` (sets the appropriate source-ready bit) and call `addIfReady()` to potentially enqueue the consumer into the ready priority queue.
   d. After draining all consumers: `dependGraph.clearInst(dest_reg->flatIndex())` (clear head node).
   e. Set `regScoreboard[dest_reg->flatIndex()] = true`.
4. Return the count of dependents woken (`iq_wake_count`).

In hardware, the wakeup is a **CAM match** of the producer's destination physical register(s) against all consumers' source physical register(s) stored in the dependency graph. This is typically implemented as a content-addressable memory where each consumer entry's source register tags are compared against the completing producer's destination register tag. With `MaxWidth` completions per cycle, the CAM must support up to `MaxWidth` simultaneous matches.

**CAM organization options:**

| Organization | Description | Trade-off |
|-------------|-------------|-----------|
| **Monolithic** | Single CAM array covering all physical register classes | Simple design; single comparator tree; larger CAM with higher power per access |
| **Partitioned by register class** | Separate CAM arrays for integer, FP, vector, etc. register classes | Smaller per-bank CAM; lower power per access; requires dest-reg class decode to select bank; potential area overhead from banking |
| **Partitioned by IQ entry bank** | CAM entries distributed across IQ entry banks | Natural mapping to IQ SRAM banking; parallel wakeup across banks; requires merge logic for cross-bank dependencies |

For a typical configuration with `IQSize = 128`, `MaxSrcRegs = 8`, and `NumPhysRegs = 256`, the monolithic CAM has `128 × 8 = 1024` tag comparators per wakeup port. With `MaxWidth = 8` wakeup ports, this yields 8192 comparators — a significant power and timing concern. Partitioning by register class reduces the largest bank to `~128 × 3 = 384` comparators (integer registers typically dominate), which is more manageable. The `IQ_CAM_PARTITION` design parameter (Section 6) selects the organization.

**Wakeup fanout and timing:**

The C++ implementation places no bound on the number of consumers woken per producer — `wakeDependents()` loops until `dependGraph.pop()` returns NULL ([inst_queue.cc:1145-1160](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1145)). In hardware, an unbounded fanout creates a timing hazard: a single producer with many dependents requires combinational traversal of the entire consumer chain, setting ready bits and evaluating `addIfReady()` for each consumer within one cycle.

The design parameter `IQ_MAX_WAKEUP_FANOUT` (Section 6) caps the number of consumers woken per destination register per cycle. When the consumer chain length exceeds this limit:

1. **Wakeup deferral**: Only the first `IQ_MAX_WAKEUP_FANOUT` consumers are woken in the current cycle. The remaining consumers stay in the dependency graph chain.
2. **Self-scheduling**: The producer's head node is preserved (not cleared) with a "wakeup pending" flag. On the next cycle, the IQ resumes waking the remaining consumers from the chain, up to `IQ_MAX_WAKEUP_FANOUT` per cycle, until the chain is drained. **Implementation:** The "wakeup pending" flag is a dedicated 1-bit field (`wakeup_pending`) in the producer table SRAM entry (Section 5.1). When wakeup deferral occurs, this bit is set instead of clearing the head node. On the next cycle, the wakeup logic checks this bit: if set, it resumes popping consumers from the chain. An alternative implementation derives the pending state from the non-empty consumer chain (checking `!dependGraph.empty(idx)`), which avoids the extra SRAM bit but requires a read of the consumer chain head at the start of each wakeup cycle. The dedicated-bit approach is recommended for its simpler timing (no SRAM read before wakeup processing begins).
3. **regScoreboard**: `regScoreboard[dest_reg]` is set to `true` only after all consumers have been woken (chain fully drained). This prevents a newly-dispatched instruction from incorrectly observing the register as ready while consumers are still being woken.
4. **Worst-case analysis**: For `IQSize = 128` and `MaxSrcRegs = 8`, the worst-case fanout is `IQSize` consumers per register (every IQ entry depends on the same register). With `IQ_MAX_WAKEUP_FANOUT = IssueWidth` (default), a register with 128 dependents requires `ceil(128 / IssueWidth)` cycles to fully wake. This is acceptable because the issue width bounds how many woken instructions can issue per cycle anyway — waking more consumers than can issue provides no throughput benefit.

**Multi-producer wakeup contention**: When `MaxWidth` producers complete simultaneously and each triggers wakeup, the total number of consumer wakeups per cycle is bounded by `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs`. The `addIfReady()` calls for all woken consumers must complete within the wakeup-select timing budget (Section 4.1). If `IQ_WAKE_SELECT_CYCLES = 2`, wakeup and select are pipelined, relaxing this constraint.

**CAM banking for timing**: The `IQ_CAM_PARTITION` parameter controls CAM banking to reduce the per-bank comparator count and enable parallel wakeup across banks:

| `IQ_CAM_PARTITION` | Banks | Per-bank entries | Per-bank comparators (per wakeup port) | Bank selection |
|---------------------|-------|------------------|---------------------------------------|----------------|
| Monolithic | 1 | `NumPhysRegs` | `IQSize × MaxSrcRegs` | None |
| PartitionedByRegClass | # reg classes | Per-class `NumPhysRegs` | Per-class `IQSize × per-class MaxSrcRegs` | Dest-reg class decode |
| PartitionedByIQBank | `IQSize / IQ_BANK_SIZE` | `NumPhysRegs` per bank | `IQ_BANK_SIZE × MaxSrcRegs` | Consumer entry bank index |

For `PartitionedByRegClass`, the producer's destination register class selects which CAM bank to match against. Each bank only stores consumer entries for its register class, reducing the comparator count per bank. For `PartitionedByIQBank`, consumer entries are distributed across IQ entry banks, and each bank's CAM is matched independently; a merge arbiter collects wakeup results from all banks. The merge arbiter for `PartitionedByIQBank` collects wakeup results from all banks and deduplicates if a consumer appears in multiple banks (which should not occur with correct partitioning by instruction index).

**Wakeup-select bypass (design consideration):** Modern out-of-order processors often implement a wakeup-select bypass (also called "forwarding" or "bypass" path) where a producer completing in cycle N can directly feed a dependent consumer for issue in cycle N+1 without going through the full CAM-match → `addIfReady` → `scheduleReadyInsts` path. This is particularly beneficial for `IQ_WAKE_SELECT_CYCLES = 2`, where back-to-back dependent issue currently requires 2 cycles (wakeup in N, select in N+1, issue in N+2). With a bypass path, the consumer can be issued in cycle N+1 (same as `IQ_WAKE_SELECT_CYCLES = 1`). The bypass path detects producer-consumer pairs at writeback time: when `wakeDependents()` identifies a consumer whose only remaining unresolved source is the completing producer, the consumer is fast-tracked into the issue queue for the next cycle's select phase. A design parameter `IQ_WAKEUP_BYPASS_ENABLE` (default: `false`) can control this optimization. When enabled, the wakeup logic must track which consumers are "bypass-eligible" (all sources ready except the completing producer) and route them directly to the select-ready register, bypassing the normal `addIfReady` → ready-queue → comparator-tree path.

---

### 2.5 Select

The select logic picks the oldest ready instruction(s) per operation class, subject to FU availability and issue-width limits.

**Data structures:**

- `readyInsts[Num_OpClasses]` — Per-op-class **age-ordered priority queues** (min-heap by sequence number). Instructions enter via `addIfReady()` or `addReadyMemInst()`.
- `listOrder` — A **global age-ordered list** of op-class queues. Each entry `{queueType, oldestInst}` is sorted by the oldest instruction's sequence number across all op-classes. This enables **round-robin across classes** for multi-issue: the IQ iterates `listOrder` front-to-back, issuing from the globally oldest class first, then the next oldest, etc.
- `queueOnList[Num_OpClasses]` — Boolean array tracking whether each op-class queue is currently represented in `listOrder`.
- `readyIt[Num_OpClasses]` — Iterator array pointing to each op-class queue's position in `listOrder`, enabling O(1) removal and reinsertion.

**`scheduleReadyInsts()` process:**

1. Drain deferred memory instructions: for each `deferredMemInsts` entry where `translationCompleted()` or `isSquashed()`, call `addReadyMemInst()`.
2. Drain retry/blocked memory instructions: for each `retryMemInsts` entry, call `addReadyMemInst()`.
3. Iterate `listOrder` from oldest to youngest, up to `totalWidth` (issue width) issues:
   a. Pop the oldest instruction from `readyInsts[op_class]`.
   b. If squashed: discard, update age ordering, continue.
   c. **FU allocation**: Call `fu_pool->getUnit(op_class)`. Four outcomes:
      - `NoNeedFU` (e.g., NOP): proceed without FU.
      - `NoCapableFU`: no FU in the pool provides this operation class. The instruction is **still issued** (placed into `instsToExecute`) with latency 1 and `setNoCapableFU()` is called on it. Since no FU was actually allocated (`idx < 0`), `freeUnitNextCycle` is **not** called — there is no FU to free. If the instruction is later squashed before reaching Commit, no harm results. If it reaches Commit without being squashed, Commit will treat this as a fatal error (unsupported instruction). This allows speculative execution past unsupported instructions that may be on a wrong-path. **Invariant:** `NoCapableFU` instructions always have `op_latency = 1` — the select path asserts this in the latency > 1 branch (Section 4.3).

        **NoCapableFU dependency graph interaction:** A `NoCapableFU` instruction's destination registers were marked busy in `addToProducers()` at insert time, and `regScoreboard[dest_reg]` was set to `false`. Since no FU can execute the instruction, `wakeDependents()` will never be called for it, and its destination registers remain busy indefinitely. This is correct because: (1) `NoCapableFU` instructions are expected to be on the wrong path and will be squashed; (2) keeping destination registers busy prevents dependent instructions from issuing with stale data; (3) squash cleanup (Section 2.11) properly clears the dependency graph head nodes for the squashed instruction's destination registers, releasing the `DynInstPtr` and allowing the physical registers to be reclaimed by Rename. **Fatal error if not squashed:** If a `NoCapableFU` instruction is NOT squashed (correct path), the destination registers remain permanently busy and dependent instructions are permanently blocked — but this is a fatal error condition (unsupported instruction reaching Commit), so the system is already in an unrecoverable state. A `NoCapableFU` instruction reaching Commit is architecturally undefined; the hardware should treat this as a fatal trap.
      - `NoFreeFU`: all FUs of this class are busy; skip this instruction (try next in round-robin).
      - Valid `fu_idx`: FU allocated.
   d. **Issue**:
      - If `op_latency == 1`: push instruction into `instsToExecute` immediately; free FU next cycle (`freeUnitNextCycle`) **only if an FU was actually allocated** (`idx >= 0`). For `NoCapableFU` and `NoNeedFU`, no FU was allocated, so no FU is freed.
      - If `op_latency > 1`: schedule a `FUCompletion` event at `curTick + op_latency - 1` cycles. Increment `wbOutstanding`. For non-pipelined FUs, set `freeFU = true` (freed on completion). For pipelined FUs, free next cycle.
   e. Mark instruction as issued (`setIssued()`). For non-memory instructions: `clearInIQ()`. For memory instructions: notify `memDepUnit[tid].issue(inst)`.
   f. Update age ordering: if the op-class queue still has instructions, call `moveToYoungerInst()` to reposition in `listOrder`.
4. Sample `numIssuedDist` statistic.

**Selection policy:** Global age ordering across op-classes ensures fairness — the IQ does not starve any op-class. Within an op-class, the min-heap ensures FIFO ordering by sequence number. When the number of ready op-classes exceeds the issue width (`IssueWidth`), the `listOrder` iteration naturally resolves contention: the globally oldest instructions are issued first, and younger op-classes are deferred to the next cycle. No op-class receives preferential treatment — priority is determined solely by instruction age (sequence number).

**Issue eligibility gating:** An instruction in the ready queue is eligible for issue only when all of the following conditions are met: (1) `can_issue` is set, (2) `!bc_serialize_after_active[tid]` (Section 2.13), (3) `!any(broadcast_wakeup_pending)` — no source register has a pending broadcast-wakeup flag from consumer pool overflow (Section 2.2). The `broadcast_wakeup_pending` check ensures that instructions whose dependency edges were not inserted into the consumer pool (due to overflow) are not issued prematurely before their source operands are actually available. In the common case (no overflow), all `broadcast_wakeup_pending` bits are clear and this check is a no-op.

**Per-op-class issue granularity:** Each `listOrder` iteration step pops the top (oldest) instruction from one op-class's min-heap. After issuing that instruction, the op-class's `listOrder` entry is updated with the next-oldest sequence number from its min-heap (via `moveToYoungerInst()`), or the entry is removed if the queue is now empty. The updated entry is reinserted at its correct sorted position in `listOrder`. This means the **same op-class can be revisited** in a later iteration step within the same cycle if its next-oldest instruction is still among the globally oldest. For example, if op-class A has the two oldest ready instructions (seqNum 10 and 15) and op-class B has the third-oldest (seqNum 20), the iteration would issue seqNum 10 from A, reinsert A with seqNum 15, then issue seqNum 15 from A (since 15 < 20), before considering B. This matches the C++ implementation's behavior ([inst_queue.cc:980-1007](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L980)): after popping from `readyInsts[op_class]`, the code calls `moveToYoungerInst(order_it)` which reinserts the op-class at its new sorted position, and the outer loop continues with the updated `listOrder`.

---

### 2.6 Issue

Issued instructions are placed onto the `issueToExecuteQueue` (`TimeBuffer<IssueStruct>`) which connects to the Execute stage. This is a **1-cycle registered pipeline register** — instructions issued in cycle N are written into the current-cycle slot of the TimeBuffer (`access(0)`, [inst_queue.cc:854](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L854)) and become visible to the Execute stage in cycle N+1. FU completion instructions are written to the next-cycle slot (`access(-1)`, [inst_queue.cc:841](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L841)). The `iq_issue_valid[MaxWidth]`, `iq_issue_insts[MaxWidth]`, and `iq_issue_size` signals convey the issued instructions.

Each issued instruction carries the allocated `fu_idx` so Execute knows which FU to route to. The instruction remains in the IQ's `instList` until it completes (for memory instructions) or until commit (for non-memory instructions, which are removed at issue via `clearInIQ()`).

**FU completion tracking (`wbOutstanding`):** The IQ maintains a `wbOutstanding` counter that tracks the number of multi-cycle FU operations currently in flight. This counter is incremented when an instruction with `op_latency > 1` is issued and a `FUCompletion` event is scheduled, and decremented when the `FUCompletion` event fires in `processFUCompletion()`. The counter is used for drain detection: the IQ is considered drained when `wbOutstanding == 0` and all other queues (instList, deferredMemInsts, blockedMemInsts, retryMemInsts) are empty. See Section 5.8 for the canonical data structure description.

**FU completion → issue timing for multi-cycle operations:** When an instruction with `op_latency > 1` is issued, the following sequence occurs:

```
Cycle N:   scheduleReadyInsts() selects inst
           FU allocated (fu_idx), op_latency > 1
           wbOutstanding++
           FUCompletion event scheduled at cycle N + op_latency - 1
           inst->setIssued()
           For pipelined FU: fu_pool->freeUnitNextCycle(fu_idx)  (FU freed at N+1)
           For non-pipelined FU: execution->setFreeFU()  (FU freed at completion)

Cycle N+1: FU available for re-allocation (pipelined only)
           inst still in flight (wbOutstanding > 0)

Cycle N + op_latency - 1:
           FUCompletion event fires
           processFUCompletion(inst, fu_pool, fu_idx):
             wbOutstanding--
             If non-pipelined: fu_pool->freeUnitNextCycle(fu_idx)
             instsToExecute.push_back(inst)
             issueToExecuteQueue->access(-1)->size++

Cycle N + op_latency:
           inst visible to Execute stage via issueToExecuteQueue
           Execute calls inst->execute()
           Writeback: inst->setExecuted(), inst->setCanCommit()
           wakeDependents(inst) wakes consumers
```

**Key timing invariant:** An instruction issued with `op_latency > 1` does NOT produce writeback results until `op_latency` cycles after issue. Its consumers remain blocked in the dependency graph until `wakeDependents()` is called at writeback time. The `wbOutstanding` counter ensures that the IQ does not report itself as drained while multi-cycle operations are still in flight.

---

### 2.7 Non-Speculative Scheduling

When Commit signals `iq_non_spec_seqnum` (via `scheduleNonSpec(seqNum)`):

1. Look up `nonSpecInsts[seqNum]`.
2. Set `setAtCommit()` and `setCanIssue()` on the instruction.
3. If non-memory: call `addIfReady()` — the instruction is now eligible for the normal select path.
4. If memory: call `memDepUnit[tid].nonSpecInstReady(inst)` — the MemDepUnit will release it when memory ordering permits.
5. Remove from `nonSpecInsts` map.

**Non-speculative readiness resolution:** Non-speculative instructions skip `addToDependents()` at insert time, so they never register source-operand dependency edges in the dependency graph. This means their source registers are not tracked for wakeup — when a producer completes, `wakeDependents()` will not find the non-speculative instruction in the dependency graph. However, this is safe because:

1. Non-speculative instructions wait for Commit's explicit release signal (`iq_non_spec_seqnum`), which is sent only when the instruction reaches the ROB head.
2. By the time Commit releases a non-speculative instruction, all earlier instructions (including its producers) have already completed execution and written back.
3. Therefore, all source operands are guaranteed to be ready when `scheduleNonSpec()` is called.
4. The `setCanIssue()` call in `scheduleNonSpec()` gates the instruction's eligibility for the ready queue, and `addIfReady()` enqueues it immediately since source readiness is implicitly satisfied.

**Non-speculative instruction state machine:**

```
                    ┌──────────────────────────────────────────────┐
                    │              INSERT (dispatch)                │
                    │  nonSpecInsts[seqNum] = inst                 │
                    │  can_issue = false                           │
                    │  addToProducers (register dest regs)         │
                    │  skip addToDependents                        │
                    │  skip addIfReady                             │
                    └──────────────────┬───────────────────────────┘
                                       │
                                       ▼
                    ┌──────────────────────────────────────────────┐
                    │           WAIT_FOR_COMMIT                    │
                    │  Held in nonSpecInsts map                    │
                    │  Not in ready queue                          │
                    │  Not eligible for select                     │
                    └──────┬───────────────────────┬───────────────┘
                           │                       │
              iq_non_spec_seqnum                   │ squash
              (Commit releases)                    │
                           │                       │
                           ▼                       ▼
              ┌────────────────────┐    ┌──────────────────────┐
              │  COMMIT_RELEASED   │    │     SQUASHED          │
              │  setAtCommit()     │    │  Remove from          │
              │  setCanIssue()     │    │  nonSpecInsts         │
              │  Remove from       │    │  Clear dep graph      │
              │  nonSpecInsts      │    │  heads (dest regs)    │
              └────────┬───────────┘    │  setSquashedInIQ      │
                       │                └───────────────────────┘
              ┌────────┴───────────┐
              │  (is memory ref?)  │
              └───┬────────────┬───┘
                  │ No         │ Yes
                  ▼            ▼
         ┌─────────────┐  ┌──────────────────┐
         │  REGS_READY  │  │  MEM_DEP_WAIT    │
         │  addIfReady()│  │  MDU.nonSpec     │
         │  → READY     │  │  InstReady(inst) │
         └──────┬───────┘  └────────┬─────────┘
                │                   │
                │          mdu_wakeup_valid
                │                   │
                │                   ▼
                │          ┌──────────────────┐
                │          │  MEM_DEPS_READY  │
                │          │  mem_deps_ready  │
                │          │  = true          │
                │          │  → READY         │
                │          └────────┬─────────┘
                │                   │
                ▼                   ▼
         ┌─────────────────────────────────────┐
         │              READY                   │
         │  In readyInsts[op_class] queue       │
         │  Eligible for select (can_issue &&   │
         │  !bc_serialize_after_active)         │
         └──────────────────┬──────────────────┘
                            │
                   FU allocated, issued
                            │
                            ▼
         ┌─────────────────────────────────────┐
         │              ISSUED                  │
         │  setIssued()                         │
         │  Non-mem: clearInIQ()                │
         │  Mem: MDU.issue(inst)                │
         └──────────────────┬──────────────────┘
                            │
                   Writeback completes
                            │
                            ▼
         ┌─────────────────────────────────────┐
         │            COMPLETED                 │
         │  can_commit = true                   │
         │  Awaiting commit notification        │
         └─────────────────────────────────────┘
```

**State descriptions:**

| State | Entry condition | `can_issue` | In ready queue | In `nonSpecInsts` |
|-------|----------------|-------------|----------------|-------------------|
| WAIT_FOR_COMMIT | Inserted with qualifier `01`/`10` | `false` | No | Yes |
| COMMIT_RELEASED | `iq_non_spec_seqnum` received | `true` | No (about to be evaluated) | No (removed) |
| REGS_READY | Non-memory, `addIfReady()` called | `true` | Yes (if all srcs ready) | No |
| MEM_DEP_WAIT | Memory ref, `MDU.nonSpecInstReady()` called | `true` | No | No |
| MEM_DEPS_READY | `mdu_wakeup_valid` received | `true` | Yes | No |
| READY | In `readyInsts[op_class]` | `true` | Yes | No |
| ISSUED | FU allocated, `setIssued()` | — | No | No |
| COMPLETED | Writeback done | — | No | No |
| SQUASHED | Squash while in WAIT_FOR_COMMIT | — | No | No (removed) |

**Key invariant:** Non-speculative instructions never register source-operand dependency edges. Their source readiness is guaranteed by the Commit release ordering (all earlier instructions have completed by the time `iq_non_spec_seqnum` is sent).

---

### 2.8 Memory Replay

The IQ handles four distinct memory replay paths:

| Path | Entry point | Behavior |
|------|-------------|----------|
| **Reschedule** | `rescheduleMemInst(inst)` | Called when a memory instruction encounters a TLB miss or translation fault. Resets translation state (`translationStarted = false`, `translationCompleted = false`), clears `canIssue`, and calls `memDepUnit[tid].reschedule(inst)`. The instruction re-enters the MemDepUnit's scheduling pipeline. |
| **Replay** | `replayMemInst(inst)` | Calls `memDepUnit[tid].replay()`. Triggers the MemDepUnit to re-evaluate all pending memory instructions for readiness. Used after a store completes and may have unblocked dependent loads. |
| **Retry** | `retryMemInst(inst)` | Pushes instruction onto `retryMemInsts` list. On the next `scheduleReadyInsts()` cycle, `getBlockedMemInstToExecute()` drains `retryMemInsts` and calls `addReadyMemInst()` for each. Used when a cache miss resolves. |
| **Block** | `blockMemInst(inst)` | Clears `issued` and `canIssue` flags, pushes onto `blockedMemInsts` list. These instructions are held until `cacheUnblocked()` is called, which splices all `blockedMemInsts` into `retryMemInsts` for the next scheduling cycle. |

**Deferred memory instructions** (`deferMemInst`): When a memory instruction's DTLB translation requires a hardware page table walk, the instruction is pushed onto `deferredMemInsts`. During `scheduleReadyInsts()`, `getDeferredMemInstToExecute()` checks each entry: if `translationCompleted()` or `isSquashed()`, the instruction is moved to `addReadyMemInst()`.

**Blocked memory instructions** (`blockMemInst`): When the cache is blocked (e.g., MSHR full), the instruction is held on `blockedMemInsts`. When `cacheUnblocked()` is called, all blocked instructions are moved to `retryMemInsts` and the CPU is woken.

**Memory instruction state diagram:**

```
                    ┌─────────────────────────────────────────────────────┐
                    │              READY (in readyInsts queue)             │
                    │  regs_ready && mem_deps_ready                       │
                    │  can_issue = true                                    │
                    └──────────────────────────┬──────────────────────────┘
                                               │
                                      Selected by scheduleReadyInsts()
                                      FU allocated, setIssued()
                                               │
                                               ▼
                    ┌─────────────────────────────────────────────────────┐
                    │              ISSUED                                  │
                    │  Dispatched to LSQ/Execute                          │
                    │  Non-mem: clearInIQ()                                │
                    │  Mem: memDepUnit.issue(inst)                         │
                    └──────┬──────────┬──────────┬──────────┬─────────────┘
                           │          │          │          │
                  Success  │   TLB    │  Cache   │  Cache   │  Partial
                  (WB)     │  miss/   │  miss,   │  NAK,    │  store
                           │  fault/  │  cache   │  cache   │  forward
                           │  partial │  blocked │  not     │  stall
                           │  fwd/   │          │  blocked │  (strictly
                           │  strict  │          │          │  ordered
                           │  order   │          │          │  load)
                           ▼          ▼          ▼          ▼
                 ┌──────────┐ ┌────────────┐ ┌────────────┐ ┌──────────────┐
                 │ WRITEBACK│ │ RESCHEDULE  │ │ BLOCK      │ │ RETRY        │
                 │ (normal  │ │ reschedule  │ │ blockMem   │ │ retryMem     │
                 │ path)    │ │ MemInst()   │ │ Inst()     │ │ Inst()       │
                 │          │ │             │ │             │ │              │
                 │ memDep   │ │ Reset xlat  │ │ clearIssued │ │ Next cycle:  │
                 │ Unit.    │ │ state       │ │ clearCan    │ │ addReady     │
                 │ complete │ │ clearCan    │ │ Issue       │ │ MemInst()    │
                 │ Inst()   │ │ Issue       │ │ Issue       │ │ via          │
                 │          │ │ MDU.        │ │             │ │ getBlocked   │
                 │          │ │ reschedule()│ │ Held until  │ │ MemInst      │
                 │          │ │             │ │ cache       │ │ ToExecute()  │
                 │          │ │             │ │ Unblocked() │ │              │
                 └──────────┘ └──────┬──────┘ └──────┬──────┘ └──────┬───────┘
                                     │               │               │
                                     │               │    cacheUn    │
                                     │               │    blocked()  │
                                     │               │               │
                                     │               ▼               │
                                     │      ┌────────────────┐      │
                                     │      │ BLOCKED        │      │
                                     │      │ blockedMem     │      │
                                     │      │ Insts list     │      │
                                     │      └───────┬────────┘      │
                                     │              │               │
                                     │              └───────┬───────┘
                                     │                      │
                                     │                      ▼
                                     │           ┌────────────────────┐
                                     │           │ RETRY              │
                                     │           │ retryMemInsts list │
                                     │           │ Next cycle:        │
                                     │           │ addReadyMemInst()  │
                                     │           └────────────────────┘
                                     │
                          TLB walk completes
                          (translationCompleted())
                                     │
                                     ▼
                          ┌────────────────────┐
                          │ DEFERRED           │
                          │ deferredMemInsts   │
                          │ list               │
                          │ Next cycle:        │
                          │ addReadyMemInst()  │
                          │ via                │
                          │ getDeferredMem     │
                          │ InstToExecute()    │
                          └────────────────────┘
```

**State descriptions:**

| State | List | `can_issue` | `issued` | Transition out |
|-------|------|-------------|----------|----------------|
| READY | `readyInsts[op_class]` | `true` | `false` | Selected by `scheduleReadyInsts()` |
| ISSUED | `instList` (mem: still in IQ) | — | `true` | Execute result determines path |
| WRITEBACK | — | — | `true` | Normal completion; `wakeDependents()` |
| RESCHEDULE | MemDepUnit (reschedule path) | `false` | `false` | MDU re-evaluation → `addReadyMemInst()` → READY |
| DEFERRED | `deferredMemInsts` | `false` | `false` | `getDeferredMemInstToExecute()` → `addReadyMemInst()` → READY |
| BLOCK | `blockedMemInsts` | `false` | `false` | `cacheUnblocked()` → move to `retryMemInsts` |
| BLOCKED | `blockedMemInsts` | `false` | `false` | `cacheUnblocked()` → splice to `retryMemInsts` |
| RETRY | `retryMemInsts` | `false` | `false` | `getBlockedMemInstToExecute()` → `addReadyMemInst()` → READY |

**Reschedule vs. Replay distinction:** The terms "reschedule" and "replay" refer to different mechanisms, not two phases of the same process. **Reschedule** (`rescheduleMemInst()`) operates on a single instruction: it resets that instruction's translation state and re-inserts it into the MemDepUnit for individual re-evaluation. **Replay** (`replayMemInst()`) operates on all pending memory instructions: it triggers a bulk re-evaluation by calling `memDepUnit.replay()`, which re-checks readiness of all instructions in the MemDepUnit. Replay is typically called after a blocking store completes, which may unblock multiple dependent loads simultaneously. The two mechanisms are independent — reschedule handles per-instruction TLB/translation failures, while replay handles store-completion events that may release multiple waiting instructions.

**Key observations:**
- The RESCHEDULE and DEFERRED states use **different mechanisms**: `rescheduleMemInst()` resets translation state and re-inserts the instruction into the MemDepUnit via `memDepUnit.reschedule()` ([inst_queue.cc:1198-1208](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1198)). The MemDepUnit re-evaluates the instruction's memory ordering dependencies and calls `addReadyMemInst()` when it is ready to issue again. In contrast, `deferMemInst()` pushes the instruction onto `deferredMemInsts` ([inst_queue.cc:1217-1221](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1217)), where it waits for the hardware page table walk to complete (`translationCompleted()`). The distinction is: RESCHEDULE goes through the MemDepUnit's re-evaluation path, while DEFERRED waits on `deferredMemInsts` for TLB walk completion. Both paths converge back to READY via `addReadyMemInst()`.
- The BLOCK and BLOCKED states are the same list (`blockedMemInsts`) — `blockMemInst()` pushes onto `blockedMemInsts`. The `cacheUnblocked()` signal moves all entries to `retryMemInsts`.
- The RETRY state uses `retryMemInsts`, which is also the destination for `retryMemInst()` (cache NAK, cache not blocked) and for `cacheUnblocked()` (splicing from `blockedMemInsts`).
- All replay paths converge back to READY via `addReadyMemInst()`, which pushes the instruction onto `readyInsts[op_class]` and updates `listOrder`.

---

### 2.9 Deferred / Blocked Memory Instruction Output

The IQ exposes deferred and blocked memory instructions to IEW via dedicated signals:

- `iq_deferred_mem_valid` / `iq_deferred_mem_inst` — A deferred memory instruction whose translation has completed.
- `iq_blocked_mem_valid` / `iq_blocked_mem_inst` — A blocked memory instruction that can now be retried.

These are drained during `scheduleReadyInsts()` before the main select loop, ensuring memory instructions get priority in re-entering the scheduling pipeline.

**Simultaneous assertion priority:** When both `iq_deferred_mem_valid` and `iq_blocked_mem_valid` are asserted in the same cycle, deferred memory instructions are drained first, then blocked/retry instructions. This matches the C++ implementation's processing order ([inst_queue.cc:857-864](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L857)): `getDeferredMemInstToExecute()` is called in the first while-loop, followed by `getBlockedMemInstToExecute()` in the second while-loop. Both are fully drained before the main select loop begins. This ordering gives priority to instructions that completed TLB translation (deferred) over instructions that were cache-blocked (retry), because deferred instructions have already resolved their address translation and are more likely to hit in the cache on retry.

---

### 2.10 Commit Notification

`commit(seqNum, tid)` frees IQ entries for instructions up to and including `seqNum`:

1. Walk `instList[tid]` from the front (oldest).
2. Pop and discard all entries with `seqNum <= committed_seqNum`.

The IQ does **not** determine commit eligibility. Commit eligibility is determined by the ROB via the `can_commit` flag, which is set by the writeback stage when an instruction completes execution. The ROB exposes `rob_head_ready` to Commit, indicating that the ROB head instruction has completed execution and is eligible for commit. Commit then sends `iq_commit_seqnum` to the IQ, which simply frees the corresponding entries.

This is a bookkeeping operation — the actual instruction resources (FU, dependency graph) have already been freed at writeback/issue time. The `instList` is a tracking list used for squash handling and commit cleanup.

**Commit processing timing:** The C++ code processes `commit()` synchronously within `IEW::tick()`, walking `instList` and popping entries in the same cycle as the `iq_commit_seqnum` arrival. In hardware, the commit walk is combinational for small `instList` sizes but may need to be pipelined across multiple cycles for large IQs where the number of committed entries per cycle exceeds the `instList` SRAM's read bandwidth. A hardware implementation should process commit cleanup within the same cycle as `iq_commit_seqnum` arrival when feasible, or buffer the commit sequence number and process it over subsequent cycles if the `instList` walk is too long for the cycle budget.

**Commit delay timing:** The `iq_commit_seqnum` signal arrives at the IQ after `commitToIEWDelay` cycles of latency through the backward time buffer (from Commit to IEW). This means there is a delay between when Commit retires an instruction and when the IQ frees the corresponding `instList` entry. During this delay, the entry remains in `instList` but is harmless — it will be cleaned up when the commit notification arrives.

---

### 2.11 Squash Handling

`squash(tid)` is triggered by the backward time buffer (`fromCommit->commitInfo[tid].doneSeqNum`):

1. Record `squashedSeqNum[tid]`.
2. Call `doSquash(tid)`:
   a. Walk `instList[tid]` from the **tail** (youngest) toward the head.
   b. For each instruction with `seqNum > squashedSeqNum[tid]`:
      - If already squashed in IQ or wrong thread: skip.
      - If not issued, or is an incomplete memory op (`isMemRef() && !memOpDone()`):
        - **Determine the squash cleanup path** via a 3-way conditional matching [inst_queue.cc:1348-1408](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1348-L1408):
          - **Path A — is_acq_rel**: If the instruction is a full memory barrier AND is a load, OR is a store (but not store-conditional): remove consumer edges from the dependency graph for any non-ready source registers. This is identical to Path B cleanup.
          - **Path B — normal speculative**: If the instruction is NOT non-speculative, NOT store-conditional, NOT atomic, NOT read-barrier, NOT write-barrier: remove consumer edges from the dependency graph for any non-ready source registers (`dependGraph.remove(src_reg, inst)`). These are normal instructions that registered dependency edges at insert time.
          - **Path C — non-spec / atomic / barrier (non-acq-rel)**: For store conditionals that are NOT completed: remove the instruction from the `nonSpecInsts` map. For non-speculative instructions, atomics, read/write barriers that are NOT acq_rel: also remove from `nonSpecInsts`. These instructions did NOT register source dependency edges at insert time, so no dependency graph cleanup is needed — only the nonSpecInsts tracking must be cleaned up. For store conditionals that are already completed: nothing to do.
        - **Clear dependency graph heads**: For ALL instructions (regardless of path): for each destination register, assert the consumer chain is empty, then `clearInst(dest_reg)` to release the head node. This is always performed to prevent the squashed instruction's `DynInstPtr` from being held by the dependency graph, which would prevent memory reclamation.
        - Mark as squashed in IQ (`setSquashedInIQ`), set issued + `canCommit` flags, clear `inIQ`.
      - Erase from `instList[tid]`.
3. Call `memDepUnit[tid].squash(squashedSeqNum, tid)`.

**Squash cleanup summary table:**

| Instruction Type | Remove from DepGraph (consumer edges) | Remove from nonSpecInsts | Clear DepGraph heads |
|------------------|:-------------------------------------:|:------------------------:|:--------------------:|
| Normal speculative | Yes (Path B) | No | Yes |
| acq_rel barrier (load/store with full mem barrier) | Yes (Path A) | No | Yes |
| Non-speculative (non-mem, still waiting) | No (Path C) | Yes | Yes |
| Non-speculative (released by Commit, not yet issued) | No (Path C) | No (already removed by `scheduleNonSpec`) | Yes |
| Non-speculative mem (released, issued, cache-blocked) | No (Path C) | No (already removed by `scheduleNonSpec`) | Yes |
| Atomic (non-acq-rel) | No (Path C) | Yes | Yes |
| Read/Write barrier (non-acq-rel) | No (Path C) | Yes | Yes |
| Store conditional (not completed) | No (Path C) | Yes | Yes |
| Store conditional (completed) | No (Path C) | No | Yes |

**Edge case — released non-speculative memory instruction that is cache-blocked:** When a non-speculative memory instruction has been released by Commit (`scheduleNonSpec()` was called, removing it from `nonSpecInsts`), issued, and then blocked on the cache (`blockMemInst()`), it resides on `blockedMemInsts` with `isIssued() = true` and `memOpDone() = false`. If a squash occurs, `doSquash()` encounters this instruction and the condition `!isIssued() || (isMemRef() && !memOpDone())` is true, entering the squash cleanup path. Since `isNonSpeculative()` is a static property (based on opcode, not runtime state), the instruction takes Path C (non-spec/atomic/barrier). The `nonSpecInsts` lookup fails because the instruction was already removed by `scheduleNonSpec()` — this is expected and handled by the C++ code at [inst_queue.cc:1394-1399](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1394), which asserts that the instruction is a memory reference (which it is). The instruction's dependency graph head nodes are still cleared (as for all squashed instructions), and the instruction is marked squashed. The `blockedMemInsts` entry is not explicitly removed by `doSquash()` — it is cleaned up lazily when `getBlockedMemInstToExecute()` encounters a squashed instruction and discards it.

**Design requirement — lazy cleanup of memory replay lists during squash:** A hardware implementation **must** check squash status when draining memory replay lists (`deferredMemInsts`, `blockedMemInsts`, `retryMemInsts`). The `getDeferredMemInstToExecute()` function already checks `isSquashed()` ([inst_queue.cc:1254](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1254)), but `getBlockedMemInstToExecute()` does not — it unconditionally returns the front of `retryMemInsts`. A hardware implementation must add a squash-status check in the retry path: when a blocked/retry instruction is about to be re-issued via `addReadyMemInst()`, the IQ must verify that the instruction has not been squashed. If squashed, the entry is discarded instead of re-issued.

**Design rationale:** Normal and acq_rel instructions registered source-operand dependency edges in the dependency graph during `addToDependents()`, so those edges must be explicitly removed during squash. Non-speculative, atomic, and barrier instructions skipped `addToDependents()` at insert time (Section 2.1.2), so they have no consumer edges to clean up. However, non-speculative instructions are tracked in `nonSpecInsts` and must be removed from that map. Store conditionals that have already completed (completed their store) do not need nonSpecInsts cleanup. All squashed instructions must clear their dependency graph head nodes to release the `DynInstPtr` for memory reclamation.

**regScoreboard on squash:** No explicit rollback needed (Section 2.3). The IQ-internal regScoreboard is implicitly corrected: squashed producers' dest regs were marked busy in `addToProducers` but are now stale; these physical registers are unreachable after Rename remaps the architectural register, so the stale entries will never be queried; when the physical registers are re-allocated, `addToProducers` will overwrite the stale entries. There is no window of incorrect behavior because any instruction that could reference the stale physical register is itself squashed.

**Squash recovery cycle budget:** The C++ implementation processes the entire squash walk (`doSquash()`) in a single function call — it is not multi-cycle. In hardware, the squash walk latency depends on the number of squashed entries and the per-entry cleanup work (dependency graph consumer edge removal, nonSpecInsts map removal, dep graph head clearing). For `IQSize = 128`, a full-IQ squash may require multiple cycles. The hardware implementation must define:

1. **Single-cycle squash** (simpler design): Process all squashed entries in one cycle. Feasible for small IQs (≤64 entries) where the combinational squash walk fits within the cycle budget. During the squash cycle, the IQ stalls dispatch — no new inserts or wakeups are processed.
2. **Multi-cycle squash** (scalable design): Process a fixed number of entries per cycle (`SquashWidth` entries/cycle). During the squash walk, the IQ must stall dispatch inserts and buffer incoming wakeup events. The squash walk has priority over new inserts — the IQ does not accept new instructions until the squash is complete. Wakeup events that arrive during the squash walk must be held in a buffer and processed after the squash completes, because the dependency graph is in an inconsistent state during the walk (some consumer edges have been removed, others have not).

   **Multi-cycle squash state management:**
   - **Walk state register:** A register holding the last-processed `instList` iterator (or equivalently, the last-processed sequence number). On the next cycle, the walk resumes from this point.
   - **Dispatch stall:** While the squash walk is in progress, the IQ deasserts `iq_insert_ack[MaxWidth]` for all slots of the squashed thread and asserts `iq_insert_full` if all threads are affected. New inserts for non-squashed threads may proceed if the dependency graph partitioning allows it.
   - **Wakeup event buffer:** A FIFO buffer of depth `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs` entries holds wakeup events that arrive during the squash walk. After the squash walk completes, the buffered events are processed in FIFO order before the next cycle's normal wakeup processing begins. **Practical sizing note:** This depth is a worst-case bound assuming all `MaxWidth` completing producers each have `MaxDestRegs` destination registers, each with `IQ_MAX_WAKEUP_FANOUT` consumers. For typical configurations (`MaxWidth = 8`, `IQ_MAX_WAKEUP_FANOUT = 8`, `MaxDestRegs = 6`), this is 384 entries — a significant hardware cost for a rare event. A more practical bound is `MaxWidth × IQ_MAX_WAKEUP_FANOUT` (since the `MaxDestRegs` factor represents per-producer parallelism, not per-wakeup-port parallelism), which yields 64 entries for the same configuration. **Design decision — area vs. correctness trade-off:** The wakeup event buffer is only needed during multi-cycle squash walks, which are rare events (triggered by branch mispredictions). Hardware teams must evaluate the trade-off between worst-case correctness (large buffer guarantees no wakeup loss) and practical area cost (smaller buffer saves SRAM but may drop wakeups in extreme scenarios). If a smaller buffer overflows, the dropped wakeup events can be recovered by re-scanning the dependency graph after the squash walk completes — any consumer whose producer completed during the squash walk but was not woken can be detected by checking `regScoreboard` entries that are `true` but whose consumer chains are non-empty. This recovery scan adds 1 cycle of latency but eliminates the need for the worst-case buffer depth. The recommended approach is to size the buffer at the practical bound (`MaxWidth × IQ_MAX_WAKEUP_FANOUT`) and implement the recovery scan as a fallback.
   - **Concurrent wakeup during squash walk:** If a producer completes writeback during a multi-cycle squash walk, its `wakeDependents()` call may try to wake consumers that are in the process of being squashed. The wakeup must be buffered and processed after the squash walk completes. During the squash walk, the dependency graph is in an inconsistent state (some consumer edges have been removed, others have not), so processing wakeups immediately could wake consumers that are about to be squashed, wasting select bandwidth. The wakeup event buffer depth of `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs` is a worst-case bound: it assumes all `MaxWidth` completing producers each have `MaxDestRegs` destination registers, each with `IQ_MAX_WAKEUP_FANOUT` consumers. In practice, the buffer will rarely be full.
   - **"Squash in progress" signal:** An optional output signal `iq_squash_in_progress[tid]` may be provided to inform the dispatch stage that a multi-cycle squash is in progress for thread `tid`. This allows the dispatch stage to proactively stall inserts for that thread rather than relying on `iq_insert_ack` rejection.

The C++ implementation guarantees single-cycle completion because it processes the squash synchronously. A hardware implementation should choose the model based on IQ size and timing constraints. The `IQSize / SquashWidth` formula gives the worst-case squash latency in cycles. **Recommended defaults:** For `IQSize ≤ 64`, single-cycle squash is feasible. For `IQSize = 128`, multi-cycle squash with `SquashWidth = 16` is recommended (8-cycle worst case). For `IQSize = 256`, `SquashWidth = 32` is recommended (8-cycle worst case). The `SquashWidth` should be chosen so that the per-cycle squash work (dependency graph consumer edge removal + nonSpecInsts map removal + dep graph head clearing for `SquashWidth` entries) fits within the cycle budget.

**Multi-cycle squash walk vs. concurrent commit notification:** During a multi-cycle squash walk, the IQ walks `instList[tid]` from the tail (youngest) while commit notifications walk from the front (oldest). If a commit notification arrives during an active squash walk, the two walks could collide if the commit and squash regions overlap. To prevent this, commit notifications for the squashed thread must be deferred until the squash walk completes, or the squash walk must be accelerated to complete before the commit notification is processed. In the C++ implementation, this is not an issue because `doSquash()` is synchronous and completes before `commit()` is called. A hardware implementation with multi-cycle squash must explicitly handle this interaction — for example, by buffering commit notifications during the squash walk and processing them after the walk completes.

**Commit notification buffer during multi-cycle squash:** When commit notifications are deferred during a multi-cycle squash walk, they must be held in a buffer until the walk completes. The required buffer depth is `commitWidth × SquashLatency`, where `SquashLatency = ceil(IQSize / SquashWidth)` is the worst-case number of cycles for a full-IQ squash. This bound assumes that the commit stage continues to retire instructions at full bandwidth (`commitWidth` per cycle) during the entire squash walk. For typical configurations (`commitWidth = 8`, `IQSize = 128`, `SquashWidth = 16`, `SquashLatency = 8`), the buffer depth is `8 × 8 = 64` entries. Each entry stores a `{SeqNumWidth, ThreadIdWidth}` pair. This buffer is only needed during multi-cycle squash walks, which are rare events; in the common case (no squash or single-cycle squash), the buffer is unused. Hardware implementations may choose to share this buffer with the wakeup event buffer (Section 2.11, "Wakeup event buffer") since squash and commit notifications are mutually exclusive in time — commit notifications are deferred during squash, and wakeups are buffered during squash.

---

### 2.12 Violation Notification

`violation(store, faulting_load)` forwards the store-load pair to `memDepUnit[tid].violation(store, faulting_load)` to update the StoreSet memory dependence predictor. This is independent of the squash path (which is handled by IEW/Commit).

### 2.13 SerializeAfter Gating (`bc_serialize_after_active`)

When Commit asserts `bc_serialize_after_active[tid]`, a `SerializeAfter` instruction is in-flight but not yet committed for thread `tid`. The IQ must prevent younger instructions from that thread from issuing until the signal is deasserted.

**Gating mechanism:**

1. **Signal assertion** — Commit asserts `bc_serialize_after_active[tid]` combinationally when a `SerializeAfter` instruction is detected at the ROB head (see Commit block spec Section 7.2). The signal arrives at the IQ after `commitToIEWDelay` cycles through the backward time buffer.
2. **IQ gating** — While `bc_serialize_after_active[tid]` is asserted, the IQ prevents all instructions belonging to thread `tid` that are younger than the `SerializeAfter` instruction from being selected for issue. This is implemented by gating the `can_issue` eligibility check during the select phase: instructions from thread `tid` are skipped in `scheduleReadyInsts()` when the signal is asserted. Instructions already in the ready queues remain there but are not issued; no instructions are removed from the ready queues or dependency graph.
3. **Signal deassertion** — When the `SerializeAfter` instruction commits, Commit deasserts `bc_serialize_after_active[tid]`. The IQ resumes normal scheduling for thread `tid` in the cycle after the deassertion arrives. Instructions that were held in the ready queues become eligible for select immediately — no re-wakeup or re-insertion is needed.
4. **Interaction with insert** — While `bc_serialize_after_active[tid]` is asserted, the IQ continues to accept new instructions from thread `tid` via the insert interface. These instructions are inserted normally (dependency tracking, regScoreboard updates, `addIfReady`), but they are gated from issue by the same `can_issue` check. This allows the IQ to build up ready instructions so that when the signal is deasserted, multiple instructions can issue in the same cycle (subject to issue-width and FU constraints).
5. **Interaction with squash** — If a squash occurs while `bc_serialize_after_active[tid]` is asserted, the squash handling (Section 2.11) proceeds normally. The interaction depends on the relative age of the `SerializeAfter` instruction:

   - **SerializeAfter instruction is younger than the squash point (squashed):** The `SerializeAfter` instruction itself is squashed. Commit deasserts `bc_serialize_after_active[tid]` as part of squash recovery. All younger instructions (which were being held by the signal) are also squashed by the normal squash mechanism. After the squash, the signal is deasserted and normal scheduling resumes for the remaining (older) instructions. There is no timing hazard: the squash removes both the gating signal and the gated instructions in the same squash pass.

   - **SerializeAfter instruction is older than the squash point (survives):** The `SerializeAfter` instruction survives the squash. `bc_serialize_after_active[tid]` remains asserted. All instructions younger than the squash point are removed by `doSquash()`, including any that were being held by the signal. After the squash, the IQ continues to gate newly-dispatched instructions from thread `tid` until the `SerializeAfter` instruction commits and the signal is deasserted. The ready queues may be partially or fully emptied by the squash; new instructions will be inserted and gated as they arrive from dispatch.

   - **SerializeAfter instruction is at the squash boundary (is the squash point):** This is equivalent to the "survives" case — the instruction at the squash point is not squashed (squash removes instructions *younger than* the squash point). `bc_serialize_after_active[tid]` remains asserted.

   In all cases, the squash and the `bc_serialize_after_active` signal are independent mechanisms that compose correctly: squash removes entries from the IQ, and the signal gates issue eligibility. No special coordination is needed beyond the normal squash handling and signal management by Commit.
6. **Interaction with non-speculative scheduling** — Non-speculative instructions (Section 2.7) are already gated by `can_issue` (set only when Commit releases them via `iq_non_spec_seqnum`). The `bc_serialize_after_active` gating is orthogonal: even if a non-speculative instruction is released by Commit while the signal is asserted, it remains gated until the signal is deasserted.

**Priority rule:** When both `bc_serialize_after_active[tid]` is asserted and a non-speculative instruction for thread `tid` is released via `iq_non_spec_seqnum`, the `bc_serialize_after_active` signal takes precedence. The non-speculative instruction enters the ready queue (via `addIfReady`) but is gated from issue by the `can_issue` AND gate. It becomes eligible for issue only after `bc_serialize_after_active[tid]` is deasserted. This ensures that the serialization ordering invariant is never violated, even for non-speculative instructions.

**Hardware implementation:** The gating check is a single AND gate per thread in the select path: `issue_eligible = can_issue && !bc_serialize_after_active[tid]`. This adds minimal logic to the critical select path.

**gem5 deviation:** In gem5, `SerializeAfter` is handled by Rename converting it to a `SerializeBefore` on the next instruction ([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)), which stalls the entire pipeline in Rename. This spec uses a direct Commit→IQ signal instead, allowing younger instructions to remain in the IQ and issue immediately once the serializing instruction commits. See top-level spec Section 2.5 HW Implementation Note on `SerializeAfter`.

---

### 2.14 SMT Partitioning

The IQ supports SMT thread sharing via configurable policies, implemented by the `IQUnit` wrapper class ([inst_queue.hh:82-159](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L82)):

| Policy | Behavior |
|--------|----------|
| **Dynamic** | All threads share the total IQ entries freely. A thread can use up to the entire IQ if no other thread needs entries. `_freeEntries` tracks global availability. |
| **Partitioned** | Each thread is allocated a fixed portion of the IQ (`maxEntries[tid] = IQSize / numThreads`). A thread cannot exceed its partition even if other threads have free entries. |
| **Threshold** | Each thread has a maximum threshold (`maxEntries[tid] = IQSize * smtIQThreshold / 100`). Threads can use up to their threshold but cannot exceed it. Unused entries below the threshold are available to other threads. |

**Threshold policy edge cases:**
- `smtIQThreshold = 0`: `maxEntries[tid] = 0` for all threads. No thread can insert any instructions. This is a degenerate configuration — the IQ is effectively disabled.
- `smtIQThreshold = 100`: `maxEntries[tid] = IQSize` for all threads. Each thread can use up to the entire IQ, equivalent to the Dynamic policy.
- Single active thread: When only one thread is active, `resetEntries()` overrides `maxEntries[tid]` to `IQSize` regardless of the threshold, giving the sole active thread full access (matching gem5 behavior at [inst_queue.cc:162-164](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L162-L164)).
- Integer truncation: `maxEntries[tid]` is computed as `(int)(threshold * IQSize)`, which truncates toward zero. For small IQ sizes or low thresholds, this may result in `maxEntries[tid] = 0` even when `smtIQThreshold > 0` (e.g., `smtIQThreshold = 1` with `IQSize = 64` yields `maxEntries = 0`).

Per-thread tracking:
- `count[tid]` — Number of IQ entries currently used by thread `tid`.
- `maxEntries[tid]` — Maximum entries allowed for thread `tid` (determined by policy).
- `_freeEntries` — Global free entry count (used by Dynamic policy).

On thread count changes (`resetEntries()`), `maxEntries[]` is recalculated based on the active thread count and the configured policy.

### 2.15 Drain and CPU Handover

**Drain detection** — The IQ is considered drained when all of the following conditions hold:
1. `dependGraph.empty()` — No consumer edges remain in the dependency graph.
2. `instsToExecute.empty()` — No issued instructions pending Execute.
3. `wbOutstanding == 0` — No multi-cycle FU operations in flight.
4. `memDepUnit[tid].isDrained()` for all threads — No pending memory dependencies.

This corresponds to `InstructionQueue::isDrained()` at [inst_queue.cc:553-561](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L553-L561). The `instList[tid]` lists are not checked by `isDrained()` because committed entries are cleaned up lazily via the commit notification path; they do not represent in-flight work.

**In-flight memory instructions during drain:** The `deferredMemInsts`, `blockedMemInsts`, and `retryMemInsts` lists are not explicitly checked by `isDrained()` in gem5. In hardware, these lists must be drained before the IQ can be considered fully idle:
- `deferredMemInsts`: Instructions awaiting TLB translation completion. These will eventually complete translation and either become ready or be squashed. The IQ must wait for the TLB walk to complete.
- `blockedMemInsts`: Instructions blocked on a cache NAK. These are held indefinitely until `cacheUnblocked()` is called. A hardware implementation must ensure that the cache unblock signal eventually arrives (or implement a timeout) to prevent indefinite stall during drain.
- `retryMemInsts`: Instructions ready to retry. These will be processed in the next `scheduleReadyInsts()` cycle and will either issue or fail FU allocation.

A hardware implementation **must** extend `isDrained()` to also check `deferredMemInsts.empty() && blockedMemInsts.empty() && retryMemInsts.empty()` for complete drain detection. The full hardware drain condition is: `isDrained() = dependGraph.empty() && instsToExecute.empty() && wbOutstanding == 0 && deferredMemInsts.empty() && blockedMemInsts.empty() && retryMemInsts.empty() && ∀tid: memDepUnit[tid].isDrained()`.

**CPU handover** — When the CPU takes over from another CPU (e.g., during a simulator configuration switch), `takeOverFrom()` resets all IQ state: clears the dependency graph, drains all instruction lists, resets the regScoreboard, and resets per-thread counters. This corresponds to `InstructionQueue::takeOverFrom()` at [inst_queue.cc:574-577](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L574-L577), which delegates to `resetState()`. The FUPool is also reset separately by IEW. After handover, the IQ is in a clean initial state with all entries free and no in-flight instructions.

---

### 2.16 Writeback Path

When an instruction completes execution, the writeback stage performs three simultaneous updates, all combinational (same-cycle):

1. **IQ wakeup** — Via `iq_wakeup_valid[MaxWidth]` / `iq_wakeup_inst[MaxWidth]`, the IQ's `wakeDependents()` resolves dependencies and wakes consumers.
2. **Scoreboard update** — Via `wb_sb_set_req_*` signals, the main Scoreboard marks the instruction's destination physical registers as ready.
3. **ROB update** — Via `wb_rob_update_*` signals, the ROB is updated with completion status:
   - `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` — Physical register indices that this instruction produces. These identify which registers the instruction writes, enabling the ROB to track which architectural registers will be updated at commit.
   - `wb_rob_update_result[MaxWidth][MaxDestRegs]` — Computed result data for each destination register. These values are stored in the ROB entry (or written directly to the physical register file) and will be used to update architectural state when the instruction commits.
   - `wb_rob_update_set_completed[MaxWidth]` — Marks the instruction as execution-complete.
   - `wb_rob_update_set_can_commit[MaxWidth]` — Marks the instruction as commit-ready (sets the `can_commit` flag in the ROB entry, which drives `rob_head_ready`).

All three updates occur in the same cycle, consistent with the top-level spec's timing classification (Section 5.6 of the top-level spec: WB→ROB is combinational/same-cycle).

**Cross-block ordering note (X-15):** The IQ wakeup (`wakeDependents`) and the Scoreboard update (`wb_sb_set_req_*`) both occur combinationally in the writeback cycle. The IQ's `regScoreboard[dest_reg]` is set to `true` in `wakeDependents()` (step 3e of Section 2.4), while the main Scoreboard's corresponding bit is set by the `wb_sb_set_req_*` signals. These two updates are independent — the IQ does not read the main Scoreboard during wakeup (it uses its own `regScoreboard`), and the main Scoreboard does not depend on the IQ's state. However, the ROB must observe the Scoreboard update before using it to determine commit readiness. See the ROB block spec for the Scoreboard-update ordering constraint during squash recovery.

---

## 3. Interfaces

> **Uniform backward bus latency:** All signals arriving at the IQ from the backward control bus — including squash (`bc_iew_squash[tid]`), commit notification (`iq_commit_seqnum`), non-speculative release (`iq_non_spec_seqnum`), and SerializeAfter gating (`bc_serialize_after_active[tid]`) — share the same `commitToIEWDelay`-cycle latency. This uniform delay is a property of the backward time buffer structure, not of the individual signals. The only signals that bypass this delay are combinational (same-cycle) signals such as `iq_wakeup_valid`/`iq_wakeup_inst` (writeback → IQ) and `iq_insert_valid`/`iq_insert_inst` (dispatch → IQ), which travel over dedicated wires rather than the backward time buffer.

### 3.1 IEW → IQ (Insert / Commit / Wake)

All signals are defined in Section 3.3.5 of the top-level spec.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `iq_insert_valid[MaxWidth]` | MaxWidth | IEW → IQ | Dispatch cycle | Per-slot insert valid. Up to MaxWidth instructions may be inserted per cycle. |
| `iq_insert_inst[MaxWidth]` | DynInstWidth each | IEW → IQ | Dispatch cycle | Per-slot instruction payload (see Section 3.4.7 for fields) |
| `iq_insert_qualifier[MaxWidth]` | 2 each | IEW → IQ | Dispatch cycle | Per-slot qualifier: `00` = normal, `01` = non-spec, `10` = barrier, `11` = reserved |
| `iq_insert_size` | log2(MaxWidth+1) | IEW → IQ | Dispatch cycle | Number of valid insert slots this cycle. **Optional:** This signal can be omitted when the IQ internally counts the asserted bits in `iq_insert_valid[MaxWidth]` to determine the number of valid inserts. It is provided for hardware convenience — the IQ can use `iq_insert_size` to avoid a population-count operation on `iq_insert_valid[]`. If omitted, the IQ must implement an internal popcount on `iq_insert_valid[]` at the beginning of the insert phase. **Build-time choice:** Whether `iq_insert_size` is present or omitted is a build-time parameter fixed at design time. The IQ does not need to support both modes simultaneously. |
| `iq_wakeup_valid[MaxWidth]` | MaxWidth | IEW → IQ | Writeback cycle | Per-slot wakeup valid. Up to MaxWidth producers may complete per cycle. |
| `iq_wakeup_inst[MaxWidth]` | DynInstWidth each | IEW → IQ | Writeback cycle | Per-slot completed instruction (see Section 3.4.8 for fields) |
| `iq_commit_seqnum` | SeqNumWidth | IEW → IQ | Commit cycle (delayed by `commitToIEWDelay`) | Commit all instructions ≤ this seqNum |
| `iq_commit_thread` | ThreadIdWidth | IEW → IQ | Commit cycle (delayed by `commitToIEWDelay`) | Thread to commit for |

> **Note on `iq_commit_seqnum` signal routing:** This signal is an IEW-internal signal, not a backward bus signal. It is derived from `bc_done_seqnum` on the backward control bus (Section 3.2.1 of the top-level spec), which carries `CommitComm.doneSeqNum` from Commit to IEW. IEW receives `bc_done_seqnum` and forwards it to the IQ as `iq_commit_seqnum` after `commitToIEWDelay` cycles of backward time buffer latency. The signal is properly defined in the top-level spec's IEW→IQ interface section (Section 3.3.5) and is not duplicated in the backward bus signal definitions because it is not a backward bus signal itself — it is a stage-internal forwarding of a backward bus signal.
>
> **Routing flow:** `Commit → bc_done_seqnum (backward bus, commitToIEWDelay cycles) → IEW → iq_commit_seqnum (IEW-internal wire, same cycle) → IQ`
| `iq_non_spec_seqnum` | SeqNumWidth | IEW → IQ | Commit cycle | Release non-speculative instruction at this seqNum |
| `iq_non_spec_thread` | ThreadIdWidth | IEW → IQ | Commit cycle | Thread for non-spec scheduling |
| `bc_serialize_after_active` | MaxThreads | Commit → IQ | Commit cycle (delayed by `commitToIEWDelay`) | `SerializeAfter` instruction is in-flight but not yet committed. IQ must hold younger instructions in not-ready state until deasserted. Produced by Commit, consumed by IQ. The signal is `MaxThreads` bits wide on the backward control bus (one bit per thread); the IQ checks the bit corresponding to each instruction's thread ID. See top-level spec Section 2.5 HW Implementation Note on `SerializeAfter`. |

### 3.2 IQ → IEW (Response / Issue / Status)

> **Signal naming convention:** The block spec uses `iq_`-prefixed signal names (e.g., `iq_issue_valid`, `iq_issue_insts`, `iq_issue_size`) for IQ-specific signals. The top-level spec uses `ie_`-prefixed names for the same signals in the IQ→Execute interface (Section 3.1.8): `iq_issue_valid[MaxWidth]` → `ie_valid[MaxWidth]`, `iq_issue_insts[MaxWidth]` → `ie_insts[MaxWidth]`, `iq_issue_size` → `ie_size`. The mapping is a naming convention only — the signals carry identical data.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `iq_insert_ack[MaxWidth]` | MaxWidth | IQ → IEW | Dispatch cycle (combinational, same cycle as `iq_insert_valid`) | Per-slot insertion acknowledgment (1 bit per slot). Asserted when the corresponding slot's instruction is successfully inserted; deasserted if the slot's insertion was rejected (e.g., IQ full for that thread, SMT policy limit reached). A per-slot bitmap is required because up to MaxWidth instructions may be inserted in parallel and individual slots may succeed or fail independently. **Timing:** Combinational — the acknowledgment is available in the same cycle as `iq_insert_valid`, enabling the dispatch stage to immediately determine which slots were accepted and retry rejected slots in the next cycle. **Pipelined acknowledgment option:** For `IQ_WAKE_SELECT_CYCLES = 2` implementations or large IQs with SMT partitioning, the per-slot acknowledgment may require checking per-thread entry limits and the global free-entry count, which could be on the critical path. In such implementations, the acknowledgment can be pipelined (available in the next cycle) to relax timing, at the cost of a 1-cycle dispatch retry latency for rejected slots. **Pipelined acknowledgment interaction with dispatch:** When `IQ_INSERT_ACK_PIPELINED = true`, the dispatch stage cannot retry rejected slots in the immediately following cycle — it must wait one cycle for the acknowledgment to become available. This creates a 1-cycle dispatch bubble for rejected slots: if slot N is rejected in cycle M, the dispatch stage learns of the rejection in cycle M+1 and can retry in cycle M+2 at the earliest. During the bubble cycle, the dispatch stage may advance slots for other threads that were accepted. The bubble only affects the rejected thread's dispatch stream. For `IQ_INSERT_ACK_PIPELINED = false` (default), there is no bubble — rejected slots are retried in the next cycle. |
| `iq_insert_full` | 1 | IQ → IEW | Dispatch cycle | IQ is full; insertion rejected. **Known redundancy with `iq_insert_ack[]`:** `iq_insert_full` is derivable from `iq_insert_ack[]` as `iq_insert_full = !any(iq_insert_ack[])`. Both signals are retained for hardware convenience: `iq_insert_full` provides a single-bit fast check for the dispatch stage to skip the entire insert phase, while `iq_insert_ack[]` provides per-slot granularity for partial-insert tracking. |

**Partial failure semantics for parallel inserts:** When up to `MaxWidth` instructions are presented simultaneously, some slots may succeed while others fail. The IQ processes inserts in program order within each thread (slot 0 first, then slot 1, etc.). The following rules govern partial failure:

1. **In-order processing within a thread:** Slots are evaluated in ascending index order. If slot N fails for thread T (e.g., IQ full for thread T, or SMT policy limit reached), all subsequent slots for the same thread T also fail. This matches the C++ implementation's sequential dispatch loop, where inserts are processed one at a time and a full IQ stops further inserts for that thread.
2. **Cross-thread independence:** A failure for thread T does not affect inserts for a different thread T'. Each thread's insert capacity is evaluated independently based on its per-thread free entries and SMT policy.
3. **No rollback:** Successfully inserted instructions (slots with `iq_insert_ack[i] = 1`) are committed to the IQ even if later slots fail. The IQ does not roll back successful inserts upon a later slot's failure.
4. **IEW dispatch handling:** The IEW dispatch stage uses `iq_insert_ack[]` to determine which instructions were accepted. Rejected instructions remain in the dispatch buffer and are retried in the next cycle. The dispatch stage must not advance its pointer past rejected slots for a given thread.
| `iq_issue_valid[MaxWidth]` | MaxWidth | IQ → IEW | Issue cycle (registered, available next cycle) | Per-slot issue valid |
| `iq_issue_insts[MaxWidth]` | DynInstWidth each | IQ → IEW | Issue cycle (registered, available next cycle) | Issued instruction payload (see Section 3.4.9 for fields) |
| `iq_issue_size` | log2(MaxWidth+1) | IQ → IEW | Issue cycle (registered, available next cycle) | Number of instructions issued this cycle |
| `iq_wake_count` | log2(IQSize+1) | IQ → IEW | Writeback cycle | Total number of dependents woken across all completing producers this cycle. **Scope:** Per-cycle (not cumulative). Counts only consumers actually woken by `wakeDependents()` — squashed consumers are removed from the dependency graph by `doSquash()` before they can be counted. The signal width `log2(IQSize+1)` is sized for the theoretical maximum bound of `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs` consumers woken per cycle, which is conservative (this bound assumes all producers have the maximum number of destination registers and each destination register has the maximum fanout). In practice, the actual count is typically much lower. |

> **Note on `iq_issue_size` vs `iq_issue_valid[]` redundancy:** The `iq_issue_size` signal is derivable from `iq_issue_valid[]` by counting the number of asserted valid bits. It is retained for hardware convenience: the Execute stage uses `iq_issue_size` to determine how many instruction slots to process without scanning all `MaxWidth` valid bits. In the top-level spec's `iq_to_exec` interface (Section 3.1.8), the equivalent signals are `ie_size` and `ie_valid[MaxWidth]`. Both are kept for the same reason — `ie_size` provides a fast count for the Execute stage's issue-width loop, while `ie_valid[]` provides per-slot granularity for routing and validation.
| `iq_free_entries` | log2(IQSize+1) | IQ → IEW | Every cycle | Available IQ entries (global count). Per-thread free entry counts are available via the backward control bus signal `bc_free_iq_entries[MaxThreads]` (Section 3.2.1 of the top-level spec). The C++ implementation provides both `numFreeEntries()` (global) and `numFreeEntries(tid)` (per-thread) — the global signal is used for dispatch throttling, while per-thread signals are used for SMT policy enforcement. **Update timing:** Reflects the state at the **beginning of the cycle** (before inserts and commits in the current cycle are processed). Dispatch uses this value for pre-insertion throttling — if `iq_free_entries < MaxWidth`, dispatch knows that not all slots can be accepted. The count is updated at the end of each cycle to reflect inserts (decrement) and commits (increment) processed during that cycle. |
| `iq_has_ready` | 1 | IQ → IEW | Every cycle | At least one ready instruction exists. **Semantics:** `iq_has_ready` is asserted when `listOrder` is non-empty — i.e., at least one op-class has a ready instruction in its `readyInsts` queue. This includes instructions gated by `bc_serialize_after_active[tid]` (they are in the ready queue but not eligible for issue). The signal does **not** consider `broadcast_wakeup_pending` or `can_issue` — it reflects pure ready-queue occupancy. It is **global** (not per-thread) and **combinational** (reflects the current cycle's ready-queue state after wakeup and before select). **Usage guidance:** Consumers using `iq_has_ready` for dispatch throttling or SMT policy decisions should be aware that this signal does NOT guarantee that an instruction can actually issue — it may be gated by `bc_serialize_after_active[tid]` or `broadcast_wakeup_pending`. If "truly issuable" status is needed, the consumer should additionally check `bc_serialize_after_active` or the IQ should provide a separate `iq_can_issue` signal that deasserts when all ready instructions are serialization-gated. |
| `iq_deferred_mem_valid` | 1 | IQ → IEW | Issue cycle | Deferred memory instruction ready |
| `iq_deferred_mem_inst` | DynInstWidth | IQ → IEW | Issue cycle | Deferred mem instruction (see Section 3.4.10) |
| `iq_blocked_mem_valid` | 1 | IQ → IEW | Issue cycle | Blocked memory instruction ready |
| `iq_blocked_mem_inst` | DynInstWidth | IQ → IEW | Issue cycle | Blocked mem instruction (see Section 3.4.10) |
| `iq_can_issue` | MaxThreads | IQ → IEW | Every cycle (combinational) | **Optional:** Per-thread signal indicating that at least one ready instruction is actually eligible for issue (i.e., `iq_has_ready && !bc_serialize_after_active[tid] && !all_gated_by_broadcast_wakeup`). This is the AND of `iq_has_ready` with the negation of serialization and broadcast-wakeup gating for each thread. When `iq_can_issue[tid]` is deasserted, the IQ has ready instructions but none can currently issue. This signal provides a more accurate indication of actual issue capability to the IEW stage for activity detection and power management. If omitted, the IEW stage can derive the same information from `iq_has_ready` combined with `bc_serialize_after_active[tid]`. **Timing advantage:** The `iq_can_issue` signal is combinational within the IQ, providing a current-cycle indication of issue capability. The derived alternative (`iq_has_ready` combined with `bc_serialize_after_active`) uses the `bc_serialize_after_active` signal from the backward bus, which is delayed by `commitToIEWDelay` cycles — making the derivation stale. For activity detection and power management where timing accuracy matters, `iq_can_issue` is preferred. |
| `iq_fatal_error` | 1 | IQ → IEW | Combinational | **Fatal error output:** Asserted when the IQ detects an unrecoverable error condition. Currently defined conditions: (1) a `NoCapableFU` instruction has reached the point where it would commit without being squashed (unsupported instruction on the correct path), or (2) a double-produce invariant violation is detected in `addToProducers()`. When asserted, the CPU must halt with a fatal trap. This signal provides a hardware-visible error indication that replaces the C++ `panic()` calls at [inst_queue.cc:1522-1525](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1522). **Note:** The exact trap vector/encoding for `iq_fatal_error` is architecture-specific and should be defined in the top-level exception model. The IQ block spec defines the signal assertion semantics; the trap handling is outside the IQ's scope. |

### 3.3 IQ ↔ Scoreboard (Dispatch-Time Initialization)

See Section 3.3.6 of the top-level spec.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `sb_query_valid` | 1 | IQ → Scoreboard | Dispatch cycle | Query register readiness (one-time at dispatch) |
| `sb_query_phys_reg` | PhysRegIdWidth | IQ → Scoreboard | Dispatch cycle | Physical register to check |
| `sb_query_ready` | 1 | Scoreboard → IQ | Dispatch cycle (combinational) | Register is ready |

**Note:** In practice, the IQ may receive initial ready bits from Rename along with the renamed instruction (via `iqii_src_ready[i]`) rather than issuing separate Scoreboard queries. The IQ-internal `regScoreboard` then handles any readiness changes between Rename and Dispatch. See Section 2.3. **Recommended approach (per Scoreboard block spec §2.6):** For configurations with `MaxRenameWidth ≤ 6`, separate read ports (Rename + IQ) are the recommended approach; Rename-initiated propagation (forwarding ready bits from Rename to IQ via the instruction bundle) can be used as an additional optimization. For configurations with `MaxRenameWidth ≥ 8`, Rename-initiated propagation is **required** to keep per-bank read port counts within practical limits. See Scoreboard block spec §2.6 and §2.6.2 for the full analysis, including per-bank worst-case read port counts and the justification for width-dependent recommendations. The `sb_query_*` interface is retained as an alternative for implementations where the Scoreboard is queried at IQ entry rather than at Rename.

**Width note — scalar vs. vectorized Scoreboard query:** The IQ block spec defines the `sb_query_*` signals as **scalar** (one query at a time, multiplexed across source registers). This matches the IQ's usage pattern in `addToDependents()` ([inst_queue.cc:1461-1494](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1461)), which iterates over source registers sequentially and issues one query per register. The Scoreboard block spec §3.5 defines the same signals as **vectorized** (width `MaxDispatchWidth × MaxSrcRegs`), which matches the Rename path's usage pattern where all source registers of all renamed instructions are queried simultaneously. These two usage patterns are different but compatible: the IQ's scalar interface queries one register at a time (sufficient for the IQ's sequential `addToDependents` loop), while the Rename path's vectorized interface queries all registers at once (needed for the Rename stage's single-cycle readiness check). A hardware implementation that uses the recommended approach (receiving ready bits from Rename) does not need the `sb_query_*` interface at all, eliminating this width discrepancy.

### 3.4 IQ → FUPool (FU Allocation / Completion / Free)

See Section 3.3.7 of the top-level spec and [FUPool_Block_Spec.md](FUPool_Block_Spec.md).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fu_alloc_req_valid` | 1 | IQ → FUPool | Issue cycle (combinational) | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | IQ → FUPool | Issue cycle (combinational) | Operation class needed |
| `fu_alloc_inst_seqnum` | SeqNumWidth | IQ → FUPool | Issue cycle (combinational) | Sequence number of requesting instruction. Stored in FUPool's `completionSeqNum[fu_idx]` for later completion signaling. |
| `fu_alloc_resp_valid` | 1 | FUPool → IQ | Issue cycle (combinational) | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | FUPool → IQ | Issue cycle (combinational) | Allocated FU index (valid when `fu_alloc_resp_valid && !fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | FUPool → IQ | Issue cycle (combinational) | No FU provides this capability |
| `fu_alloc_busy` | 1 | FUPool → IQ | Issue cycle (combinational) | All FUs of this class are busy |
| `fu_op_latency` | LatencyWidth | FUPool → IQ | Issue cycle (combinational) | Operation latency for allocated FU (`maxOpLatencies[opClass]`, pool-level maximum) |
| `fu_alloc_fu_pipelined` | 1 | FUPool → IQ | Issue cycle (combinational) | Per-FU pipelined flag (`capabilityMatrix[fu_idx][opClass].pipelined`). The IQ uses this to determine whether to free the FU at issue time (pipelined) or at completion time (non-pipelined). See FUPool block spec Sections 2.4 and 2.8. |
| `fu_actual_latency` | LatencyWidth | FUPool → IQ | Issue cycle (combinational) | Per-FU, per-opClass operation latency for the allocated FU (`capabilityMatrix[fu_idx][opClass].opLatency`). This is the actual latency used by the FUPool's internal completion counter, which may be shorter than the pool-level `fu_op_latency`. The IQ can use this for tighter wakeup scheduling. See FUPool block spec Sections 3.2 and 7.12. |
| `fu_free_req_valid` | 1 | IQ → FUPool | Issue cycle (combinational) | Free a functional unit (appended to `unitsToBeFreed`; actual free at end of cycle via `processFreeUnits()`). All frees are deferred to end-of-cycle — the deferred-free behavior is an implicit design invariant of this interface. |
| `fu_free_fu_idx` | FUIdxWidth | IQ → FUPool | Issue cycle (combinational) | FU index to free |
| `fu_squash_valid` | 1 | IQ → FUPool | Squash cycle (combinational) | Pipeline squash — cancel in-flight FU operations and free all busy FUs. Derived from `bc_iew_squash[tid]` on the backward bus. When the IQ receives a squash signal for thread `tid`, it asserts `fu_squash_valid` in the same cycle, prompting the FUPool to cancel all in-flight FU operations whose `completionSeqNum` is younger than `fu_squash_seqnum` and free the corresponding FUs. This implements the eager-free squash policy (see Section 7.11). **SMT limitation:** Because sequence numbers are globally unique across all threads, `fu_squash_valid` frees ALL FUs with `completionSeqNum > fu_squash_seqnum` regardless of thread — it is safe only for **full pipeline flushes** where all threads are squashed. For per-thread squashes in SMT systems, the IQ must **not** assert `fu_squash_valid`; instead, the IQ should let completion counters fire normally and ignore completions for squashed instructions (matching gem5's C++ behavior). See FUPool block spec Section 2.9 for the full analysis and an optional thread-ID extension. |
| `fu_squash_seqnum` | SeqNumWidth | IQ → FUPool | Squash cycle (combinational) | Squash all instructions younger than this sequence number. FUPool compares against `completionSeqNum[fu_idx]`. Sourced from `squashedSeqNum[tid]` which is derived from `bc_done_seqnum` on the backward bus. |
| `fu_complete_valid` | 1 | FUPool → IQ | Completion cycle (combinational) | FU operation completed (latency counter reached 0) |
| `fu_complete_fu_idx` | FUIdxWidth | FUPool → IQ | Completion cycle (combinational) | Index of completed FU |
| `fu_complete_inst_seqnum` | SeqNumWidth | FUPool → IQ | Completion cycle (combinational) | Sequence number of completed instruction (sourced from `completionSeqNum[fu_idx]`) |
| `fu_complete_free_fu` | 1 | FUPool → IQ | Completion cycle (combinational) | **Indicative signal**: `1` = per-FU non-pipelined, FUPool frees FU implicitly on completion; `0` = per-FU pipelined, FU already freed at issue. Derived from `completionPipelined[fu_idx]`. |

> **Note on `fu_alloc_no_need` removal:** The `NoNeedFU` condition (`opClass == No_OpClass`) is checked by the IQ **before** calling the FUPool. The IQ skips the allocation request entirely for instructions that do not need an FU. The `fu_alloc_no_need` signal has been removed from the FUPool→IQ interface. See FUPool block spec Sections 2.6 and 3.2.

> **Note on `fu_free_next_cycle` removal:** The `fu_free_next_cycle` signal has been removed from the IQ→FUPool interface. In gem5, `freeUnitNextCycle()` always defers the free to end-of-cycle ([fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193)), making the signal functionally constant (`1`). The deferred-free behavior is now an implicit design invariant: all `fu_free_req_valid` requests are processed at end-of-cycle via `processFreeUnits()`. See FUPool block spec Section 3.3.

> **Note on `fu_free_req_valid` timing:** The `fu_free_req_valid` signal is combinational (same cycle as issue), not "Issue + 1 cycle". The signal appends the FU to the `unitsToBeFreed` list; the actual busy-bit clear happens at end of cycle via `processFreeUnits()`. The FU becomes available for re-allocation in cycle N+1. See FUPool block spec Sections 3.3 and 4.3.

### 3.5 IQ ↔ MemDepUnit

See Section 3.3.15 of the top-level spec and the MemDepUnit block spec.

The MemDepUnit uses a **proactive push/wakeup model** with an IQ-internal scoreboard shadow. When a memory instruction is dispatched, the IQ notifies the MemDepUnit. When register operands become ready, the IQ notifies the MemDepUnit via `mdu_regs_ready_notify`. When a store completes or a barrier resolves, the MemDepUnit proactively wakes dependent instructions by asserting `mdu_wakeup_valid` with the dependent's sequence number (`mdu_wakeup_seqnum`). The IQ maintains a per-entry `mem_deps_ready` scoreboard bit that is set by wakeup signals and checked during the select phase. This model avoids a combinational query path on the critical scheduling path.

> **HW design note — Wakeup arbitration priority:** When multiple events could generate MemDepUnit wakeups in the same cycle, the priority order is: completion > regs-ready > replay > non-spec-ready (see MemDepUnit block spec Section 2.11). This priority order is a **hardware design choice** — it is not derived from the C++ implementation's sequential function-call processing order. In C++, all wakeup sources call the same `moveToReady()` function ([mem_dep_unit.cc:604-612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L604)) which immediately pushes to the IQ's ready queue; there is no explicit priority arbitration. In hardware, simultaneous events require explicit arbitration, and the chosen priority reflects the design intent that completion-driven wakeups (which unblock dependent loads) should take precedence over readiness-driven wakeups.

#### IQ → MemDepUnit

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `mdu_insert_load_req` | 1 | IQ → MDU | Dispatch cycle | Insert load into dependence predictor |
| `mdu_insert_load_inst` | DynInstWidth | IQ → MDU | Dispatch cycle | Load instruction |
| `mdu_insert_store_req` | 1 | IQ → MDU | Dispatch cycle | Insert store into dependence predictor |
| `mdu_insert_store_inst` | DynInstWidth | IQ → MDU | Dispatch cycle | Store instruction |
| `mdu_insert_non_spec_req` | 1 | IQ → MDU | Dispatch cycle | Insert non-spec mem instruction |
| `mdu_insert_non_spec_inst` | DynInstWidth | IQ → MDU | Dispatch cycle | Non-speculative memory instruction |
| `mdu_insert_barrier_req` | 1 | IQ → MDU | Dispatch cycle | Insert memory barrier |
| `mdu_insert_barrier_inst` | DynInstWidth | IQ → MDU | Dispatch cycle | Barrier instruction |
| `mdu_regs_ready_notify` | 1 | IQ → MDU | Dispatch/Issue cycle | Register operands ready notification (replaces the query model's `mdu_ready_query_req`). When all source registers are ready for a memory instruction, the IQ notifies the MemDepUnit. If the instruction also has no outstanding memory dependencies, the MemDepUnit pushes a wakeup (`mdu_wakeup_valid`) next cycle. |
| `mdu_regs_ready_inst` | DynInstWidth | IQ → MDU | Dispatch/Issue cycle | Instruction with registers ready |
| `mdu_violation_valid` | 1 | IQ → MDU | Execute cycle | Memory ordering violation detected |
| `mdu_violation_store_inst` | DynInstWidth | IQ → MDU | Execute cycle | Store that caused violation |
| `mdu_violation_load_inst` | DynInstWidth | IQ → MDU | Execute cycle | Load that was violated |
| `mdu_issue_notify` | 1 | IQ → MDU | Issue cycle | Memory instruction has issued |
| `mdu_issue_inst` | DynInstWidth | IQ → MDU | Issue cycle | Issued instruction |
| `mdu_complete_notify` | 1 | IQ → MDU | Writeback cycle | Memory instruction or barrier has completed |
| `mdu_complete_inst` | DynInstWidth | IQ → MDU | Writeback cycle | Completed instruction |
| `mdu_non_spec_ready_notify` | 1 | IQ → MDU | Commit cycle | Non-spec instruction ready to issue |
| `mdu_non_spec_inst` | DynInstWidth | IQ → MDU | Commit cycle | Non-spec instruction now ready |
| `mdu_squash_valid` | 1 | IQ → MDU | Squash cycle | Squash signal for MemDepUnit |
| `mdu_squash_seqnum` | SeqNumWidth | IQ → MDU | Squash cycle | Squash all instructions younger than this seqNum |
| `mdu_squash_tid` | ThreadIdWidth | IQ → MDU | Squash cycle | Thread to squash |
| `mdu_reschedule_req` | 1 | IQ → MDU | Execute/Replay cycle | Re-queue instruction for replay |
| `mdu_reschedule_inst` | DynInstWidth | IQ → MDU | Execute/Replay cycle | Instruction to reschedule |
| `mdu_replay_req` | 1 | IQ → MDU | Execute/Replay cycle | Flush replay queue |

#### MemDepUnit → IQ

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `mdu_wakeup_valid` | MDU_WakeupWidth | MDU → IQ | Next cycle after wakeup event | Per-port wakeup valid. The MemDepUnit pushes up to `MDU_WakeupWidth` wakeups per cycle. |
| `mdu_wakeup_seqnum` | SeqNumWidth × MDU_WakeupWidth | MDU → IQ | Next cycle after wakeup event | Sequence numbers of woken instructions (one per wakeup port). The IQ sets `mem_deps_ready` for the identified instruction. |
| `mdu_squash_done` | 1 | MDU → IQ | Squash cycle | Squash walk complete acknowledgment. Asserted by the MemDepUnit when its internal squash walk has finished. Used for multi-cycle squash handshake coordination. |
| `mdu_drain_done` | 1 | MDU → IQ | Drain cycle | Drain complete acknowledgment. Asserted by the MemDepUnit when it has no remaining in-flight memory dependencies. Used for CPU drain/sleep transitions. |
| `mdu_insert_full` | 1 | MDU → IQ | Dispatch cycle | MemDepEntry pool full. The IQ must stall dispatch of memory instructions when this signal is asserted. |

> **Top-level spec note:** The `mdu_squash_done`, `mdu_drain_done`, and `mdu_insert_full` signals are now present in the top-level spec Section 3.3.15.

### 3.6 IQ → Backward Bus (Occupancy Signals)

The IQ provides occupancy information to the backward control bus for use by Rename (dispatch throttling), Commit (SMT policy), and Fetch (IQ full feedback). These signals are written by the IQ into the IEW stage's backward time buffer slot, which forwards them to the global backward bus.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) × MaxThreads | IQ → Backward Bus | Every cycle (registered, +`commitToIEWDelay` cycles) | Per-thread free IQ entry count. Used by Rename for dispatch throttling and SMT policy enforcement. Derived from `maxEntries[tid] - count[tid]` for each thread. **Update timing:** These signals reflect the IQ's state at the beginning of the cycle (before current-cycle inserts and commits are processed). The C++ code at [iew.cc:1470-1477](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1470) shows that `broadcast_free_entries` is set based on `updatedQueues || exeStatus == Running || updateLSQNextCycle`, not purely on IQ state changes. |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) × MaxThreads | IQ → Backward Bus | Every cycle (registered, +`commitToIEWDelay` cycles) | Per-thread IQ entry usage count. Used by Commit for SMT policy decisions. Corresponds to `IQUnit::getCount(tid)` in C++. |
| `bc_used_iq[MaxThreads]` | MaxThreads | IQ → Backward Bus | Every cycle (registered) | Per-thread IQ-in-use flag (1 bit per thread). Asserted when `count[tid] > 0`. Used by Fetch for IQ-full feedback. |

> **Note on naming convention:** The IQ's internal `iq_free_entries` signal (Section 3.2) is a **global** free-entry count provided to the IEW dispatch stage over dedicated wires. The backward bus signals `bc_free_iq_entries[MaxThreads]` and `bc_iq_count[MaxThreads]` are **per-thread** counts that traverse the backward time buffer to other pipeline stages. The global signal is used for same-cycle dispatch throttling; the per-thread signals are used for cross-stage decisions with registered latency.

---

## 4. Timing

### 4.1 Wakeup-Select Critical Path

The wakeup (CAM match of producer destination regs against consumer source regs) and select (age-ordered priority arbiter per op-class) constitute the IQ's critical timing path.

**Design parameter:** `IQ_WAKE_SELECT_CYCLES`

| Value | Behavior | Trade-off |
|-------|----------|-----------|
| `1` (default) | Combined wakeup+select in same cycle. Writeback sets ready bits via CAM; select arbiter runs on updated ready bits; issue happens in the same cycle. | Tighter timing; lower latency |
| `2` | Pipelined: wakeup in cycle N, select in cycle N+1. | Relaxed timing; +1 cycle issue latency for wake-and-issue sequences |

In gem5, this maps to the sequential calls to `wakeDependents()` then `scheduleReadyInsts()` within the same `IEW::tick()` ([iew.cc:1455-1463](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455-L1463)). Note that gem5's comment at [iew.cc:1461-1462](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1461) states that `scheduleReadyInsts()` schedules "for instructions that will be executed next cycle" — woken dependents are picked up by `executeInsts()` in the **next** cycle's `tick()` call.

> **C++ tick vs. hardware pipeline register note:** The gem5 comment above refers to the C++ `tick()` boundary: `scheduleReadyInsts()` runs in tick N, placing issued instructions into `instsToExecute`, which is drained by `executeInsts()` in tick N+1. In hardware, the equivalent is the `issueToExecuteQueue` pipeline register: instructions issued in cycle N are written into the register at the end of cycle N and become visible to Execute in cycle N+1. The C++ "next tick" and the hardware "next cycle via pipeline register" are semantically equivalent — both represent a 1-cycle registered delay between issue and execute. However, the C++ tick boundary also encompasses other operations (FU completion, writeback, squash) that in hardware may be spread across combinational paths within the same cycle. Hardware implementors should focus on the pipeline register boundaries (Section 4.2) rather than the C++ tick ordering.

### 4.2 Per-Cycle Tick Ordering

#### 4.2.1 Combined Wakeup-Select (`IQ_WAKE_SELECT_CYCLES = 1`)

Within a single cycle (when `IQ_WAKE_SELECT_CYCLES = 1`):

1. **FU completion processing** — `processFUCompletion()`: Handle `FUCompletion` events that fire this cycle. For each completing multi-cycle FU instruction:
   - If the instruction is squashed: free the FU (if `freeFU` was set from non-pipelined FU), do **not** mark executed/commit-ready.
   - If the instruction is already squashed in IQ: skip (already cleaned up by squash path).
   - Otherwise: mark `setExecuted()`, mark `setCanCommit()`, send to writeback via `iewStage->instToCommit()`. If `freeFU`: free the FU in FUPool.
   - Decrement `wbOutstanding` counter.
2. **Writeback wakeup** — `wakeDependents(completed_inst)`: CAM match, set ready bits, call `addIfReady` for each consumer.
2a. **Broadcast-wakeup scan** — If any IQ entry has `broadcast_wakeup_pending` set (consumer pool overflow was encountered), compare the completing producer's destination registers against all entries with pending flags. Clear matching `broadcast_wakeup_pending` bits. Entries with all pending flags cleared become eligible for issue. This scan is combinational for `IQSize ≤ 128` (see Section 2.2).
3. **MemDepUnit wakeup processing** — Process `mdu_wakeup_valid`/`mdu_wakeup_seqnum` from the MemDepUnit: set `mem_deps_ready` scoreboard bit for each woken instruction. Instructions with both `regs_ready` and `mem_deps_ready` are eligible for select.
4. **Deferred/blocked drain** — `getDeferredMemInstToExecute()` + `getBlockedMemInstToExecute()`: move resolved memory instructions to ready queues.
5. **Select** — `scheduleReadyInsts()`: iterate `listOrder`, pop from `readyInsts[op_class]`, allocate FU, issue. Skip instructions from threads where `bc_serialize_after_active[tid]` is asserted (Section 2.13).
6. **Issue** — Push issued instructions to `issueToExecuteQueue`.
7. **Commit notification** — `commit(seqNum, tid)`: free entries from `instList`.

**Simultaneous wakeup and squash (`IQ_WAKE_SELECT_CYCLES = 1`):** When a producer completes writeback (triggering wakeup) and a squash signal arrives in the same cycle, the squash takes priority over wakeup. This matches the C++ implementation's behavior: in `IEW::tick()`, `checkSignalsAndUpdate()` (which processes squash) is called before `writebackInsts()` (which triggers wakeup), and when `exeStatus == Squashing`, the execute/writeback/schedule path is skipped entirely ([iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455)). In hardware, this means:

1. **Squash invalidates entries first:** The squash walk removes younger entries from the dependency graph and `instList`. Any consumer edges for squashed instructions are removed.
2. **Wakeup operates on post-squash state:** If a completing producer's dependents were squashed, the dependency graph consumer chain for those dependents has already been cleaned up. The `wakeDependents()` call will find fewer (or zero) consumers to wake.
3. **Select sees only valid entries:** After squash and wakeup, the select phase only considers entries that survived the squash and were woken by the (post-squash) wakeup.

**Design rationale for squash priority:** Giving squash priority over wakeup is correct because the squash represents a mis-speculation recovery event — any instructions woken by a producer that is itself being squashed would be on the wrong path. The squash must invalidate those entries before they can be issued. In the rare case where a completing producer is *not* squashed but some of its dependents are, the wakeup correctly skips the squashed dependents (their consumer edges were removed by the squash) and wakes only the surviving dependents.

**Edge case — wakeup and squash for the same producer in the same cycle:** If a producer completes writeback and a squash arrives in the same cycle, and the squash removes the producer's consumers from the dependency graph before `wakeDependents()` traverses the consumer chain, the wakeup is a benign no-op: `dependGraph.pop()` returns NULL for the cleared chain, and `regScoreboard[dest_reg]` is set to `true` (which is correct — the register value is available even though the consumers were squashed). In the C++ implementation, this case does not arise because `exeStatus == Squashing` causes the entire writeback path to be skipped ([iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455)), but in hardware with concurrent squash and wakeup processing, this edge case must be handled. The key invariant is that setting `regScoreboard[dest_reg] = true` is always safe — it simply marks the register as available, which is correct regardless of whether consumers exist.

#### 4.2.2 Pipelined Wakeup-Select (`IQ_WAKE_SELECT_CYCLES = 2`)

When `IQ_WAKE_SELECT_CYCLES = 2`, wakeup and select are pipelined across two cycles. The wakeup stage runs in cycle N and the select stage runs in cycle N+1, operating on the ready bits set by the previous cycle's wakeup. This relaxes the critical timing path at the cost of one cycle of additional issue latency for wake-and-issue sequences.

**Cycle N (Wakeup stage):**

1. **FU completion processing** — Same as Section 4.2.1 step 1.
2. **Writeback wakeup** — `wakeDependents(completed_inst)`: CAM match, set ready bits in the wakeup result register (not directly in the select-ready bits). Call `addIfReady` for each consumer, placing them into a **wakeup result buffer** (not directly into `readyInsts`).
3. **MemDepUnit wakeup processing** — Process `mdu_wakeup_valid`/`mdu_wakeup_seqnum`: set `mem_deps_ready` scoreboard bit in the wakeup result register.
4. **Deferred/blocked drain** — Move resolved memory instructions to the wakeup result buffer.
5. **Commit notification** — `commit(seqNum, tid)`: free entries from `instList`.
6. **Wakeup results → Select-ready register** — At the end of cycle N, the wakeup results (updated ready bits and ready queue entries) are latched into the select-ready register. This is a single registered transfer that makes the updated state visible to the select stage in cycle N+1.

**Cycle N+1 (Select stage, operating on select-ready register from cycle N):**

1. **Select** — `scheduleReadyInsts()`: iterate `listOrder`, pop from `readyInsts[op_class]` (populated from the select-ready register), allocate FU, issue. Skip instructions from threads where `bc_serialize_after_active[tid]` is asserted.
2. **Issue** — Push issued instructions to `issueToExecuteQueue`.

**Key differences from `IQ_WAKE_SELECT_CYCLES = 1`:**

| Aspect | `IQ_WAKE_SELECT_CYCLES = 1` | `IQ_WAKE_SELECT_CYCLES = 2` |
|--------|-------------------------------|-------------------------------|
| Wakeup-to-issue latency | 0 cycles (same-cycle wakeup+select) | 1 cycle (wakeup in N, select in N+1) |
| Critical path | CAM match + priority arbiter + FU alloc in one cycle | CAM match in cycle N; priority arbiter + FU alloc in cycle N+1 |
| Ready bit visibility | Woken consumers eligible for select immediately | Woken consumers eligible for select in next cycle |
| Back-to-back dependent issue | Possible in consecutive cycles | Requires 2 cycles (issue in N, wakeup in N+1, select in N+2, issue in N+2) |
| Squash timing | Squash invalidates ready bits before select | Squash in cycle N invalidates select-ready register at end of cycle N; select in N+1 operates on post-squash state |

**Interaction with simultaneous events:** When `IQ_WAKE_SELECT_CYCLES = 2`, the pipelined structure naturally resolves timing conflicts between wakeup and squash:

- **Squash arrives in cycle N (wakeup stage):** The squash is processed in the wakeup stage. Squashed entries are removed from the dependency graph and `instList`. The wakeup result register is updated to exclude squashed entries. The select stage in cycle N+1 operates on the post-squash state and will not attempt to issue squashed instructions.
- **Wakeup and squash for the same instruction in cycle N:** If a producer completes writeback (triggering wakeup) and a squash arrives in the same cycle, the squash takes priority. The producer's dependents are not woken because the squash removes them from the dependency graph before the wakeup can traverse the consumer chain. This matches the C++ behavior where `exeStatus == Squashing` causes the execute/writeback path to be skipped entirely ([iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455)).
- **Mechanism for excluding squashed entries from wakeup result register:** When a squash is processed in the wakeup stage (cycle N), the IQ performs a mask-and-invalidate operation on the wakeup result register: any entries whose sequence numbers are younger than the squash point are invalidated (valid bit cleared). This ensures that the select-ready register, which is latched at the end of cycle N, contains only entries that survived the squash. The mask is derived from the squash sequence number compared against each woken entry's sequence number. This is a parallel comparison across all entries in the wakeup result register, implemented as a simple comparator array.

### 4.3 Latency Components

| Operation | Latency | Notes |
|-----------|---------|-------|
| CAM match (wakeup) | 1 cycle (combinational within wake-select cycle) | Match producer dest regs against consumer src regs in dependency graph |
| Select arbiter | 1 cycle (combinational within wake-select cycle) | Age-ordered priority queue lookup + round-robin across classes |
| FU allocation | Same cycle (combinational, within select path) | `FUPool::getUnit()` is same-cycle |
| Issue to Execute | 1 cycle (registered) | Via `issueToExecuteQueue` TimeBuffer. Instructions issued in cycle N are available to Execute in cycle N+1. This is a registered pipeline stage, not combinational. |
| FU completion | `op_latency` cycles | From issue to completion event; `FUCompletion` scheduled at `curTick() + op_latency - 1`. For `NoCapableFU`, the instruction is issued with latency 1 but `freeUnitNextCycle` is **not** called since no FU was actually allocated (`idx < 0`). For `NoNeedFU`, similarly no FU is freed. **Invariant:** `NoCapableFU` instructions always have `op_latency = 1` — the C++ code asserts `idx != FUPool::NoCapableFU` in the latency > 1 path ([inst_queue.cc:955](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L955)), so a `NoCapableFU` instruction can never have multi-cycle latency. |
| MemDepUnit insert | 0 cycles (combinational) | Insert operations complete in the dispatch cycle |
| MemDepUnit wakeup (push) | 1 cycle (registered) | `mdu_wakeup_valid`/`mdu_wakeup_seqnum` available next cycle; IQ sets `mem_deps_ready`; instruction eligible for select in cycle N+2 |
| WB → IQ wakeup | 0 cycles (combinational) | Same-cycle wakeup, consistent with top-level spec |
| WB → Scoreboard | 0 cycles (combinational) | Same-cycle update, consistent with top-level spec |
| WB → ROB update | 0 cycles (combinational) | Same-cycle update, consistent with top-level spec Section 5.6 |
| Commit → IQ notification | `commitToIEWDelay` cycles | Delayed by backward time buffer latency |
| Non-speculative scheduling (non-memory) | 2 cycles | From `iq_non_spec_seqnum` assertion to instruction eligible for select: Cycle N — Commit asserts `iq_non_spec_seqnum`; Cycle N+1 — IQ's `scheduleNonSpec()` looks up the instruction in `nonSpecInsts`, calls `addIfReady()`; Cycle N+2 — instruction eligible for select. This matches the C++ `scheduleNonSpec()` behavior ([inst_queue.cc:1032-1056](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1032)). |
| Non-speculative scheduling (memory) | ≥3 cycles | From `iq_non_spec_seqnum` assertion to instruction eligible for select: Cycle N — Commit asserts `iq_non_spec_seqnum`; Cycle N+1 — IQ's `scheduleNonSpec()` calls `memDepUnit.nonSpecInstReady()`; Cycle N+2 — MemDepUnit pushes `mdu_wakeup_valid`/`mdu_wakeup_seqnum` (if memory ordering deps satisfied); Cycle N+3 — instruction eligible for select. If memory ordering dependencies are not yet satisfied at N+1, the latency is longer (depends on when the MemDepUnit releases the instruction). **Worst case is unbounded:** the instruction waits until all prior memory operations complete and their ordering dependencies are resolved, which is workload-dependent and bounded only by the memory consistency model's ordering constraints. |
| Dispatch insert processing | 0 cycles (combinational) | `addToDependents` + `addToProducers` + `addIfReady` are processed combinationally within the dispatch cycle, matching the C++ synchronous processing within `IEW::tick()`. The instruction is visible to the select logic in the same cycle it is inserted (for `IQ_WAKE_SELECT_CYCLES = 1`). For `IQ_WAKE_SELECT_CYCLES = 2`, the instruction is visible to the wakeup stage in the same cycle but is not select-eligible until the next cycle (1 cycle of insert-to-select latency), because the select stage operates on the select-ready register latched at the end of the previous cycle. |

---

## 5. Data Structures

### 5.1 Dependency Graph

`DependencyGraph<DynInstPtr>` — Array of singly-linked lists, one per physical register.

```
dependGraph[NumPhysRegs]:
  [idx].inst   → DynInstPtr  (producer instruction / head node)
  [idx].next   → DepEntry*   (head of consumer chain)
```

Each `DepEntry`:
```
DepEntry:
  inst  → DynInstPtr  (consumer instruction)
  next  → DepEntry*   (next consumer in chain)
```

**Hardware mapping:** SRAM array indexed by physical register flat index. Head node stores the producer; consumer chain stored as a linked list in SRAM (or equivalently, a compact array with next-pointers).

**Sizing guidance:** The dependency graph requires `NumPhysRegs` head entries (one per physical register). Each head entry stores a producer pointer (or valid bit) and a next-pointer to the consumer chain. The consumer chain storage is sized by the `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` design parameter (Section 6), with a default of `IQSize × MaxSrcRegs` (every IQ entry consuming up to `MaxSrcRegs` source registers). In practice, the average consumer chain depth is much lower. Recommended sizing:
- Head array: `NumPhysRegs` entries × `(1 valid + SeqNumWidth producer_id + log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE) next_ptr + 1 wakeup_pending)` bits
- Consumer pool: `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` entries × `(SeqNumWidth consumer_id + log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE) next_ptr + 1 valid)` bits
- For `NumPhysRegs = 256`, `IQSize = 128`, `MaxSrcRegs = 8`: head array = 256 entries; consumer pool = 1024 entries (default). With `SeqNumWidth = 64` and 10-bit next-pointers, total storage ≈ 256 × 75 + 1024 × 75 ≈ 96 Kbits. A smaller pool (e.g., `IQSize × 4 = 512` entries) saves ~38 Kbits but requires broadcast-wakeup fallback on overflow (Section 2.2).

### 5.2 Per-Op-Class Ready Priority Queues

```
readyInsts[Num_OpClasses]:
  Each is a min-heap (priority queue) ordered by sequence number (oldest first).
  Type: priority_queue<DynInstPtr, vector<DynInstPtr>, PqCompare>
```

`PqCompare`: `lhs->seqNum > rhs->seqNum` (min-heap: smaller seqNum = higher priority). **Note on `std::priority_queue` semantics:** The `>` comparator produces a max-heap where the *top* element has the *smallest* seqNum (oldest instruction). This is counterintuitive — `>` typically implies "greater has priority" — but `std::priority_queue` uses the comparator to determine which element is *less deserving* of the top position, so `lhs > rhs` means "lhs is less deserving," resulting in the smallest (oldest) element at the top. Hardware implementations do not need this indirection; a simple min-comparator tree (`<`) directly selects the oldest instruction.

**Hardware mapping:** Age-ordered comparators per op-class. For small queue depths, a content-addressable structure with a leading-one detector on the age comparator outputs suffices. For larger depths, a heap or sorted circular buffer.

**Concrete hardware structure:** Each `readyInsts[op_class]` priority queue maps to a **compact age-ordered CAM** per op-class:
- **Storage:** A register file of `IQSize` entries per op-class, each holding a `SeqNumWidth` sequence number and a valid bit. Only entries whose instructions belong to this op-class and are ready are marked valid.
- **Select logic:** A priority encoder that finds the entry with the smallest valid sequence number (oldest instruction). This is implemented as a comparator tree: a binary reduction tree of `min()` comparators across all valid entries, followed by an encoder to identify the winning entry. Depth of the comparator tree is `log2(IQSize)`.
- **Push:** Set valid bit and write sequence number for the newly ready instruction. No sorting required — the comparator tree finds the minimum on each select cycle.
- **Pop (issue):** Clear the valid bit of the issued instruction. The comparator tree naturally selects the next-oldest instruction on the following cycle.
- **Area/latency trade-off:** For `Num_OpClasses` queues each with up to `IQSize` entries, the total storage is `Num_OpClasses × IQSize × (SeqNumWidth + 1)` bits. The comparator tree latency per op-class is `O(log IQSize)`. For wide issue machines, the trees can be pipelined across two cycles (see `IQ_WAKE_SELECT_CYCLES = 2`).

**Power gating for unused op-class queues:** For implementations with many op-classes but low utilization of some classes (e.g., vector or matrix operations in integer-heavy workloads), the comparator trees for unused `readyInsts[op_class]` queues consume dynamic power every cycle even when empty. Hardware implementations should consider clock-gating or power-gating the comparator tree for each op-class when its `readyInsts[op_class]` queue is empty (indicated by `!queueOnList[op_class]`). The gating signal is a simple valid-bit OR reduction per queue. This is a standard low-power technique for scheduler designs with many op-class queues.

**Ready-queue compaction for squashed entries:** The C++ implementation detects squashed instructions at select time (inst_queue.cc:895-909), leaving them in the ready queue until they are encountered by the select loop. In hardware, leaving squashed entries in the ready queue wastes comparator tree power — each squashed entry's sequence number is compared against other entries every cycle. For small IQs, this "lazy cleanup" approach is acceptable because the power overhead is modest. For larger IQs, an explicit ready-queue compaction operation that removes squashed entries in bulk (e.g., during idle cycles when no instructions are being selected) would reduce dynamic power. Compaction can be implemented as a background scan that invalidates squashed entries in the age-ordered CAM, triggered when the number of squashed entries exceeds a threshold.

### 5.3 Global Age-Ordered List

#### C++ Implementation

```
listOrder: list<ListOrderEntry>
  ListOrderEntry:
    queueType  → OpClass
    oldestInst → InstSeqNum  (seqNum of the oldest instruction in that op-class queue)
```

Sorted by `oldestInst` ascending (oldest first). Updated on every `addReadyInst` or instruction issue.

The C++ implementation uses an O(N) insertion sort (`addToOrderList`) to maintain the sorted list — O(Num_OpClasses) per call. Similarly, `moveToYoungerInst()` performs a linear scan from the current position. These are called on every `addIfReady()` (when a new instruction becomes ready) and on every issue (when the top of a per-op-class queue changes). For `Num_OpClasses ≈ 30`, this is acceptable in software but impractical in hardware — a sorted linked list with O(N) insertion is not a synthesizable pattern.

#### Recommended Hardware Implementation

The `listOrder` maps to an **age-comparator tree across op-classes**, which replaces the sorted linked list entirely:
- **Storage:** A register file of `Num_OpClasses` entries, each holding `{OpClassWidth, SeqNumWidth, valid}`. At most `Num_OpClasses` entries are valid simultaneously (one per op-class that has ready instructions).
- **Global oldest selection:** A comparator tree across all valid entries finds the entry with the smallest `oldestInst` (globally oldest instruction). This is the first instruction to issue. After issuing, the entry is updated with the next-oldest sequence number from the corresponding `readyInsts[op_class]` queue, or invalidated if that queue is now empty.
- **Multi-issue selection:** For issue widths > 1, the comparator tree performs iterative selection: after selecting the globally oldest, mask it out and re-evaluate for the next-oldest, up to `IssueWidth` selections per cycle. Alternatively, a sorting network can produce the top-K oldest entries in a single pass. The choice between iterative and sorting-network selection is controlled by the `IQ_SELECT_ARCHITECTURE` design parameter (Section 6).

**Multi-issue select architecture (`IQ_SELECT_ARCHITECTURE`):**

| Architecture | Description | Timing per cycle | Recommended for |
|--------------|-------------|------------------|-----------------|
| `Iterative` | After each selection, mask the winner and re-evaluate the comparator tree. Each selection step depends on the previous step's result. | `IssueWidth × T_comparator_tree` sequential evaluations | `IssueWidth ≤ 4` |
| `SortingNetwork` | A sorting network (e.g., odd-even mergesort) produces the top-K oldest entries in a single pass. All comparisons are parallel. | `T_sorting_network` (single-pass, parallel) | `IssueWidth > 4` |

For `Iterative` selection with `IssueWidth = 8` and a 5-level comparator tree (`Num_OpClasses ≈ 30`), the total select time is `8 × 5 = 40` comparator delays — likely too long for a single cycle. For `SortingNetwork`, the depth is `O(log² Num_OpClasses)` ≈ 25 comparator delays for `Num_OpClasses = 30`, which is more amenable to single-cycle timing. The `SortingNetwork` approach requires `O(Num_OpClasses × IssueWidth × log IssueWidth)` comparators, which is larger than the iterative approach but completes in a single pass. **Recommended default:** `Iterative` for `IssueWidth ≤ 4`, `SortingNetwork` for `IssueWidth > 4`.
- **Insertion sort replacement:** The comparator tree dynamically finds the minimum on each cycle, eliminating the insertion-sort bottleneck. The `queueOnList[]` and `readyIt[]` helper arrays map to the valid bits and index registers in the comparator tree.
- **Update on issue/pop:** When an instruction issues from `readyInsts[op_class]`, the corresponding `listOrder` entry is updated with the new top-of-queue sequence number from that op-class. If the queue is now empty, the entry is invalidated. This update is combinational within the select cycle.

**Maintenance cost analysis:** The comparator tree approach eliminates sorted-list maintenance entirely: the tree dynamically finds the minimum age across all valid op-class entries each cycle. The cost shifts from O(N) insertion sort per update to O(log N) comparator tree depth per select cycle. For `Num_OpClasses = 30`, a 5-level comparator tree completes in a single cycle. The tradeoff is that the comparator tree evaluates all entries every cycle (even if no update occurred), consuming dynamic power. However, this is the standard approach in hardware schedulers and is well-understood — the comparator tree is a simple reduction network with no sequential dependencies within a cycle.

**Alternative implementation options for the age-ordered select:**

| Approach | Description | Trade-off |
|----------|-------------|-----------|
| **Per-op-class age CAM + global comparator tree** (recommended) | Each op-class queue stores ready instructions in an age-ordered CAM; a global comparator tree selects the oldest across classes. Described in Sections 5.2 and 5.3. | Balanced area/latency; O(log N) select; standard approach |
| **Single unified age CAM with op-class mask** | All ready instructions share a single age-ordered CAM. Select finds the globally oldest, then checks FU availability for its op-class. If FU busy, mask that entry and re-evaluate. | Simpler structure (one CAM instead of Num_OpClasses CAMs); but re-evaluation on FU busy increases select latency; mask-and-retry may require multiple cycles for NoFreeFU |
| **Two-stage select: age-first then op-class** | First stage: single comparator tree finds the globally oldest ready instruction. Second stage: check FU availability for that instruction's op-class. If FU busy, advance to next-oldest. | Reduces comparator count (one tree instead of per-class trees); but sequential dependency between age-select and FU-check may lengthen critical path; worst-case latency proportional to number of NoFreeFU encounters |
| **Matrix arbiter** | A priority matrix tracks which op-class was last granted; round-robin with age priority within each class. | Lower power than comparator tree for small Num_OpClasses; but does not guarantee strict age ordering across classes; complexity grows as O(Num_OpClasses²) |

#### C++ Implementation Helper Arrays

These arrays are part of the **C++ linked-list model** (Section 5.3 "C++ Implementation"). In the recommended hardware comparator tree implementation, they are replaced by the tree's valid bits and index registers (see "Recommended Hardware Implementation" above), which are inherently self-consistent because the tree is re-evaluated each cycle.

```
queueOnList[Num_OpClasses]: bool
  Tracks whether each op-class queue is currently represented in listOrder.

readyIt[Num_OpClasses]: ListOrderIt
  Iterator pointing to each op-class queue's position in listOrder.
  Enables O(1) removal and reinsertion during age-order updates.
```

**Correctness note:** The `queueOnList[]` and `readyIt[]` arrays must be maintained coherently with the `listOrder` structure. A bug in this maintenance (e.g., failing to update `readyIt[op_class]` after a `moveToYoungerInst()` call, or leaving `queueOnList[op_class] = true` when the queue is empty) could cause instructions to be issued out of age order or cause the select loop to access invalid iterators. In the comparator tree implementation, these arrays map to the valid bits and index registers in the tree, which are inherently self-consistent because the tree is re-evaluated each cycle. **Hardware assertion:** For implementations that use explicit `queueOnList[]` and `readyIt[]` arrays (rather than a comparator tree), the following invariant should be checked as a hardware assertion: for each op-class `i`, `queueOnList[i]` must be true iff `readyInsts[i]` is non-empty, and `readyIt[i]` must point to a valid `listOrder` entry for op-class `i`. This assertion can be checked during verification and disabled in production for timing.

### 5.4 IQ-Internal regScoreboard

```
regScoreboard[NumPhysRegs]: bool
  false = busy (producer not yet completed)
  true  = ready (value available)
```

Initialized to `false` (all busy) at reset. Updated at `addToProducers` (clear) and `wakeDependents` (set).

**Hardware mapping:** Single-bit register file, `NumPhysRegs` entries. Single write port (shared between dispatch-clear and writeback-set, but non-overlapping in practice). Single read port per dispatched source register (used in `addToDependents`).

### 5.5 Non-Speculative Tracking Map

```
nonSpecInsts: map<InstSeqNum, DynInstPtr>
```

Keyed by sequence number. Entries are inserted at non-spec/barrier dispatch and removed at `scheduleNonSpec()` or squash.

**Hardware mapping:** CAM indexed by sequence number. Entry count bounded by the number of in-flight non-speculative instructions (typically small).

### 5.6 Per-Entry State

Each IQ entry (one per in-flight instruction in the IQ) holds:

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry is occupied |
| `seqNum` | SeqNumWidth | Global instruction sequence number |
| `tid` | ThreadIdWidth | Thread ID |
| `op_class` | OpClassWidth | Operation class |
| `num_srcs` | log2(MaxSrcRegs+1) | Number of source registers |
| `num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Physical source registers |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers |
| `src_ready[MaxSrcRegs]` | 1 each | Per-source register ready bit |
| `is_mem_ref` | 1 | Memory reference |
| `is_load` | 1 | Load |
| `is_store` | 1 | Store |
| `is_non_spec` | 1 | Non-speculative instruction |
| `is_barrier` | 1 | Memory barrier |
| `mem_deps_ready` | 1 | Memory ordering dependencies are satisfied (set by MemDepUnit wakeup via `mdu_wakeup_valid`/`mdu_wakeup_seqnum`). Checked during select phase for memory instructions. **Initial value:** `false` at insert time — a memory instruction is not memory-deps-ready until the MemDepUnit sends a wakeup. For non-memory instructions, this bit is unused (don't-care). |
| `fu_idx` | FUIdxWidth | Allocated FU index (after issue) |
| `issued` | 1 | Instruction has been issued |
| `executed` | 1 | Instruction has completed execution |
| `can_commit` | 1 | Instruction is eligible for commit (set by writeback for normal instructions; set at scheduleNonSpec for non-speculative instructions; set during squash for pipeline flush) |
| `squashed` | 1 | Instruction has been squashed |
| `can_issue` | 1 | Instruction eligible for issue (set for normal instructions at insert; set for non-spec instructions only when released by Commit) |
| `at_commit` | 1 | Non-spec instruction reached commit |
| `no_capable_fu` | 1 | No FU in the pool provides this capability (instruction was issued speculatively; fatal if it reaches Commit) |
| `wb_outstanding` | 1 | Instruction is in flight to a multi-cycle FU (FUCompletion event pending) |
| `broadcast_wakeup_pending` | MaxSrcRegs | Per-source-register flag indicating that the dependency graph consumer pool was full at insert time and this source register's readiness must be resolved via broadcast wakeup scan (Section 2.2). When all bits are clear, the instruction is eligible for issue. |

**Alternative implementation for `broadcast_wakeup_pending`:** In the common case (no consumer pool overflow), all `broadcast_wakeup_pending` bits are zero. These per-entry bits add `MaxSrcRegs` bits (8 bits for `MaxSrcRegs = 8`) to each IQ entry — a ~3.8% overhead on the ~212-bit entry. An alternative implementation uses a separate small CAM (indexed by instruction sequence number) that stores only entries with at least one pending broadcast-wakeup flag. This CAM is checked during the broadcast-wakeup scan instead of scanning all IQ entries. The CAM approach saves SRAM area (only overflow entries consume storage) at the cost of an additional CAM lookup during issue eligibility checking. **Recommended default:** Per-entry bits are recommended as the default implementation because they have simpler timing (no CAM lookup on the select critical path) and the area overhead is modest. The separate CAM is recommended for area-constrained designs where the per-entry overhead is unacceptable. The choice between per-entry bits and a separate CAM is a design-time trade-off: per-entry bits have simpler timing (no CAM lookup on the select critical path) while the separate CAM saves area for typical-case operation.

**Per-entry total width:** Summing all fields (assuming typical widths: SeqNumWidth = 64, PhysRegIdWidth = 7, OpClassWidth = 5, FUIdxWidth = 4, ThreadIdWidth = 3, MaxSrcRegs = 8, MaxDestRegs = 6):

| Component | Bit Count |
|-----------|-----------|
| Control bits (valid, is_mem_ref, is_load, is_store, is_non_spec, is_barrier, mem_deps_ready, issued, executed, can_commit, squashed, can_issue, at_commit, no_capable_fu, wb_outstanding) | 15 |
| `broadcast_wakeup_pending` | 8 |
| `seqNum` | 64 |
| `tid` | 3 |
| `op_class` | 5 |
| `num_srcs` | 4 |
| `num_dests` | 3 |
| `phys_src_reg[8]` | 56 |
| `phys_dest_reg[6]` | 42 |
| `src_ready[8]` | 8 |
| `fu_idx` | 4 |
| **Total** | **~212 bits** |

**SeqNumWidth optimization:** The per-entry bit count above uses `SeqNumWidth = 64` (matching gem5's `InstSeqNum` type). Hardware implementations can use a much narrower sequence number (e.g., 16–32 bits with wrapping) since the IQ only needs to order in-flight instructions, not span the full 64-bit address space. With `SeqNumWidth = 32`, the per-entry total drops to ~180 bits; with `SeqNumWidth = 16`, it drops to ~148 bits. The wrapping comparator must handle the wrap-around case correctly (comparing signed differences rather than unsigned values).

**SRAM organization:** The IQ entry array is implemented as a multi-port SRAM with the following organization:
- **Depth:** `IQSize` entries
- **Width:** ~212 bits per entry
- **Write ports:** 1 (dispatch insert — up to MaxWidth writes per cycle, time-division multiplexed or banked by slot)
- **Read ports:** 1 (select — reads the oldest ready entry per op-class; CAM-based wakeup reads are handled by the dependency graph SRAM, not the entry array)
- **CAM functionality:** Source register fields (`phys_src_reg[]`) are compared against completing producer destination registers for wakeup. This is implemented as a separate tag CAM overlay on the entry array, not as a full CAM on all fields. The dependency graph (Section 5.1) serves as the primary CAM structure for wakeup; the entry array's `src_ready[]` bits are updated by the wakeup path.

### 5.7 Memory Replay Lists

```
instList[MaxThreads]:        list<DynInstPtr>  — all instructions in the IQ per thread
instsToExecute:              list<DynInstPtr>  — issued instructions pending Execute
deferredMemInsts:            list<DynInstPtr>  — instructions waiting for TLB translation
blockedMemInsts:             list<DynInstPtr>  — instructions blocked on cache
retryMemInsts:               list<DynInstPtr>  — blocked instructions ready to retry
```

### 5.8 FU Completion Tracking

```
wbOutstanding: int
  Count of multi-cycle FU operations currently in flight.
  Incremented when an instruction with op_latency > 1 is issued.
  Decremented when the FUCompletion event fires (processFUCompletion).
  Used for drain detection: IQ is drained when wbOutstanding == 0 and all
  lists are empty.
```

**Hardware implementation note:** The C++ declaration uses `int` ([inst_queue.hh:517](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L517)), but the counter is never negative. Hardware should use an unsigned counter with overflow detection. Underflow indicates a bug (more completions than issues) and should be treated as a fatal error. The counter width should be `ceil(log2(min(IQSize, IssueWidth × MaxFULatency) + 1))` bits, since `wbOutstanding` cannot exceed the total number of instructions in the IQ (bounded by `IQSize`), nor can it exceed the maximum number of simultaneously in-flight multi-cycle operations (bounded by `IssueWidth × MaxFULatency`). The tighter of these two bounds determines the required counter width. For typical configurations (e.g., `IQSize = 128`, `IssueWidth = 8`, `MaxFULatency = 64`), the IQSize bound is tighter: `ceil(log2(128 + 1)) = 8` bits.

### 5.9 instList Lifetime

The `instList[tid]` is the authoritative tracking structure for all instructions currently in the IQ for a given thread. Its lifetime management:

- **Insert**: Every instruction (normal, non-spec, barrier) is pushed onto the back of `instList[tid]` at insert time. The list is ordered by sequence number (oldest at front, youngest at back).
- **Issue**: Non-memory instructions are marked `clearInIQ()` at issue time but remain in `instList` — the `inIQ` flag is cleared but the list entry persists.
- **Commit**: `commit(seqNum, tid)` walks `instList` from the front, popping all entries with `seqNum <= committed_seqNum`. This removes both issued and not-yet-issued entries that have been committed.
- **Squash**: `doSquash(tid)` walks `instList` from the back (youngest), erasing entries with `seqNum > squashedSeqNum`. Squashed entries are removed from the list after their dependency graph and nonSpecInsts cleanup is performed.
- **Purpose**: `instList` serves two critical functions: (1) it enables squash handling by providing an ordered list of all in-flight instructions that can be walked from youngest to oldest, and (2) it enables commit cleanup by providing an ordered list that can be walked from oldest to youngest.

**Walk complexity:** The commit walk (front-to-back) and squash walk (back-to-front) are both O(N) in the number of entries traversed, where N is the number of committed or squashed entries. In the C++ implementation, `std::list::erase()` with a known iterator is O(1), so the per-entry cost is constant. In hardware, the `instList` is implemented as a doubly-linked SRAM with next/prev pointers, enabling O(1) erase and O(N) traversal. The worst-case walk covers the entire `instList` (all entries committed or all entries squashed), which is O(IQSize).

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `IQSize` (numEntries) | int | Configurable | Total number of IQ entries |
| `MaxWidth` | int | Configurable | Maximum instructions dispatched per cycle (dispatch width); also bounds insert and wakeup bandwidth |
| `IssueWidth` (totalWidth) | int | Configurable | Maximum instructions issued per cycle |
| `MaxSrcRegs` | int | Architecture-defined | Maximum source registers per instruction |
| `MaxDestRegs` | int | Architecture-defined | Maximum destination registers per instruction |
| `IQ_WAKE_SELECT_CYCLES` | int | 1 | Wakeup-select pipeline depth (1 = combined, 2 = pipelined) |
| `IQ_CAM_PARTITION` | enum | Monolithic | Wakeup CAM organization: Monolithic, PartitionedByRegClass, PartitionedByIQBank. See Section 2.4 for trade-offs. |
| `IQ_MAX_WAKEUP_FANOUT` | int | IssueWidth | Maximum number of consumers woken per destination register per cycle. Limits combinational fanout in the wakeup path. See Section 2.4 for deferral mechanism. |
| `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` | int | IQSize × MaxSrcRegs | Total number of consumer entries in the dependency graph SRAM. When exhausted, the broadcast-wakeup fallback is used (Section 2.2). |
| `IQ_BANK_SIZE` | int | 32 | IQ entry bank size for `PartitionedByIQBank` CAM organization. Only used when `IQ_CAM_PARTITION = PartitionedByIQBank`. |
| `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` | int | 1 | Number of cycles for broadcast-wakeup scan when consumer pool overflows. 1 = combinational parallel compare (recommended for `IQSize ≤ 128`). >1 = multi-cycle sequential scan. See Section 2.2. |
| `MaxThreads` | int | Architecture-defined | Maximum number of SMT threads |
| `Num_OpClasses` | int | Architecture-defined | Number of operation classes (determines ready queue count). Named `Num_OpClasses` in C++ ([inst_queue.hh:453](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L453)). |
| `NumPhysRegs` | int | Configurable | Total physical registers (int + FP + vec + vec-pred + mat + CC + misc) |
| `commitToIEWDelay` | Cycles | Configurable | Delay from Commit to IEW backward bus (affects commit notification latency to IQ) |
| `smtIQPolicy` | enum | Configurable | SMT sharing policy: Dynamic, Partitioned, Threshold |
| `smtIQThreshold` | int | Configurable | Threshold percentage for Threshold policy |
| `IQ_INSERT_ACK_PIPELINED` | bool | `false` | When `true`, `iq_insert_ack[MaxWidth]` is registered (available next cycle) instead of combinational (same cycle). Relaxes timing for large IQs with SMT partitioning at the cost of 1-cycle dispatch retry latency for rejected slots. See Section 3.2. |
| `IQ_SELECT_ARCHITECTURE` | enum | `Iterative` | Multi-issue select architecture: `Iterative` (mask-and-re-evaluate comparator tree per selection) or `SortingNetwork` (single-pass top-K sort). See Section 5.3 for timing analysis. Recommended: `Iterative` for `IssueWidth ≤ 4`, `SortingNetwork` for `IssueWidth > 4`. |
| `IQ_WAKEUP_BYPASS_ENABLE` | bool | `false` | When `true`, enables wakeup-select bypass path: consumers whose only remaining unresolved source is the completing producer are fast-tracked into the select-ready register, bypassing the normal `addIfReady` → ready-queue → comparator-tree path. Most beneficial with `IQ_WAKE_SELECT_CYCLES = 2`. See Section 2.4. |
| `IQ_MEMDEPS_ZERO_FAST_PATH` | bool | `false` | When `true`, enables the `memDeps == 0` combinational fast path for memory instructions (Section 2.1.4). If the MemDepUnit exposes a combinational signal indicating that a memory instruction has no outstanding memory dependencies at insert time, the IQ can immediately enqueue the instruction into `readyInsts` without waiting for the MemDepUnit round-trip, eliminating 1 cycle of dispatch-to-select latency. Requires MemDepUnit support for the combinational `memDeps == 0` output. See Section 2.1.4 for the design consideration. |
| `IQ_PRODUCER_TABLE_READ_PORTS` | int | 1 | Number of read ports on the producer table SRAM (Section 2.2). With 1 port, reads are time-division multiplexed across `MaxWidth × MaxSrcRegs` source register lookups per dispatch cycle. With multiple ports, parallel lookups are possible at higher area cost. For `IQ_WAKE_SELECT_CYCLES = 2`, dispatch and writeback naturally fall in different pipeline stages, reducing port contention and making 1 port sufficient in most configurations. |
| `IQ_PRODUCER_TABLE_WRITE_PORTS` | int | 1 | Number of write ports on the producer table SRAM (Section 2.2). With 1 port, writes are time-division multiplexed across `MaxWidth × MaxDestRegs` destination register updates per dispatch cycle and `MaxWidth × MaxDestRegs` read-modify-write accesses per writeback cycle. Multiple ports enable parallel updates but significantly increase SRAM area. The recommended default of 1 port with TDM is sufficient for most configurations; multi-port SRAMs are only needed for very wide machines (`MaxWidth > 8`) with tight cycle-time budgets. |

---

## 7. gem5 Deviations

This section documents intentional deviations from the gem5 C++ implementation, made for hardware efficiency or clarity.

### 7.1 Push/Wakeup Model for MemDepUnit Readiness

**gem5 behavior:** The MemDepUnit uses a **push/callback model**. When an instruction's registers become ready, the IQ calls `memDepUnit.regsReady(inst)`, and the MemDepUnit proactively calls `iqPtr->addReadyMemInst()` to push the instruction into the IQ's ready queue ([mem_dep_unit.cc:603-612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612)).

**This spec:** Uses a **proactive push/wakeup model** consistent with the MemDepUnit block spec. The IQ notifies the MemDepUnit of register readiness via `mdu_regs_ready_notify`. The MemDepUnit pushes wakeups via `mdu_wakeup_valid` / `mdu_wakeup_seqnum`. The IQ maintains a per-entry `mem_deps_ready` scoreboard bit set by wakeup signals and checked during select.

**Rationale:** The push/wakeup model avoids placing a combinational query lookup on the IQ's critical scheduling path. The wakeup is registered in the IQ's scoreboard in the cycle after the event (completion or regs-ready). The MemDepUnit block spec (Section 7.1) is the authoritative reference for this model.

**Impact:** The IQ's per-cycle tick ordering now includes MemDepUnit wakeup processing: `mdu_wakeup_valid`/`mdu_wakeup_seqnum` arrives in cycle N, the IQ sets `mem_deps_ready` for the woken instruction, and it is eligible for select in cycle N+1.

### 7.2 Unified Insert Interface with 2-bit Qualifier

**gem5 behavior:** Three separate methods: `insert(inst)`, `insertNonSpec(inst)`, `insertBarrier(inst)`.

**This spec:** A single insert interface with a 2-bit `iq_insert_qualifier` encoding (`00` = normal, `01` = non-spec, `10` = barrier).

**Rationale:** Reduces wire count while maintaining identical semantics. The encoding captures the semantic relationship that barrier implies non-speculative. See Section 3.3.5 of the top-level spec for the encoding rationale note.

### 7.3 regScoreboard Squash Behavior

**gem5 behavior:** The IQ's `regScoreboard` is maintained identically — cleared in `addToProducers`, set in `wakeDependents`. On squash, gem5 does not explicitly roll back the regScoreboard.

**This spec:** Same behavior, but explicitly documents the implicit correction mechanism:
1. Squashed producers' dest regs were marked busy at dispatch; they are now stale but the physical registers are unreachable after Rename remapping.
2. No new instruction will reference the stale physical register as a source, so the stale entry is never queried.
3. Re-allocation of those physical registers will overwrite stale entries via `addToProducers`.
4. No window of incorrect behavior exists because any instruction that could reference the stale physical register is itself squashed.

**Rationale:** A hardware implementation does not need a separate squash-recovery pass for the IQ's regScoreboard, which simplifies the squash datapath. The regScoreboard is a separate structure from the main Scoreboard that receives the same update events, not a copy or mirror.

### 7.4 Per-Width Insert and Wakeup Signals

**gem5 behavior:** `insert()`, `insertNonSpec()`, and `insertBarrier()` are called one instruction at a time in a dispatch loop. `wakeDependents()` is called one instruction at a time in a writeback loop.

**This spec:** The insert interface uses `iq_insert_valid[MaxWidth]` / `iq_insert_inst[MaxWidth]` / `iq_insert_qualifier[MaxWidth]` to support up to MaxWidth parallel inserts per cycle. The wakeup interface uses `iq_wakeup_valid[MaxWidth]` / `iq_wakeup_inst[MaxWidth]` to support up to MaxWidth parallel wakeups per cycle.

**Rationale:** In hardware, the dispatch stage can produce up to MaxWidth instructions per cycle, and the writeback stage can complete up to MaxWidth instructions per cycle. The IQ must process all of these in parallel within a single cycle. The per-width signals reflect this parallelism directly.

### 7.5 Insert Flow Control Signals

**gem5 behavior:** The IQ interface includes both an acknowledgment signal (`iq_insert_ack`) and a full signal (`iq_insert_full`) for insert flow control.

**This spec:** Retains both `iq_insert_ack[MaxWidth]` and `iq_insert_full` for consistency with the top-level spec (Section 3.3.5) and the IEW block spec (Section 3.6). The `iq_insert_ack[MaxWidth]` signal provides per-slot insertion acknowledgment — 1 bit per slot, asserted when the corresponding slot's instruction was successfully inserted; deasserted if the slot's insertion was rejected (e.g., IQ full for that thread, SMT policy limit reached). A per-slot bitmap is required because up to MaxWidth instructions may be inserted in parallel and individual slots may succeed or fail independently. The `iq_free_entries` count provides additional occupancy information for dispatch throttling.

**Rationale:** The per-slot acknowledgment signal provides a dedicated handshake that is standard for hardware flow control. While `iq_free_entries` provides occupancy information, `iq_insert_ack[MaxWidth]` provides a per-cycle, per-slot confirmation that each insertion succeeded or failed, which is valuable for dispatch tracking and debugging. The dispatch stage can use `iq_free_entries` for pre-insertion throttling and `iq_insert_ack[MaxWidth]` for post-insertion confirmation.

### 7.6 SerializeAfter Gating via `bc_serialize_after_active`

**gem5 behavior:** `SerializeAfter` is handled by Rename converting it to a `SerializeBefore` on the next instruction ([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)). This stalls the entire pipeline in Rename via `SerializeStall`. The edge case where the `SerializeAfter` instruction is the last in a rename batch is handled by the `serializeOnNextInst[tid]` flag ([rename.cc:614-621](file:///home/cp/gem5/src/cpu/o3/rename.cc#L614-L621)).

**This spec:** A dedicated `bc_serialize_after_active[tid]` signal from Commit to IQ. When asserted, the IQ gates younger instructions from issue. When deasserted, the IQ releases held instructions immediately. See Section 2.13 for the full functional description.

**Rationale:** The direct signal approach avoids the `serializeOnNextInst` edge case, allows younger instructions to remain in the IQ (ready to issue immediately once the serializing instruction commits), and does not stall the entire pipeline in Rename. The IQ-side gating logic is minimal (one AND gate per thread in the select path). See top-level spec Section 2.5 HW Implementation Note on `SerializeAfter`.

### 7.7 Per-Slot Insert Acknowledgment

**gem5 behavior:** The IQ processes inserts one instruction at a time in a dispatch loop. There is no explicit per-slot acknowledgment — success is implied if the IQ was not full at the time of insertion.

**This spec:** The `iq_insert_ack[MaxWidth]` signal provides 1 bit per slot, allowing the dispatch stage to determine which specific slots succeeded or failed when up to MaxWidth instructions are inserted in parallel.

**Rationale:** With parallel inserts, a scalar acknowledgment cannot identify which slots succeeded. Per-slot acknowledgment is standard for wide hardware interfaces and enables precise dispatch tracking.

### 7.8 processFUCompletion Squash Check

**gem5 behavior:** `processFUCompletion()` (inst_queue.cc:822-843) unconditionally decrements `wbOutstanding`, wakes the CPU, and pushes the instruction to `instsToExecute` without checking squash status. Squashed FUCompletion events still fire, and the squash check happens later in the Execute/Writeback path. The `FUCompletion` event has an `AutoDelete` flag ([inst_queue.hh:196](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L196)) that causes the event to auto-delete from the event queue after processing — this is a C++ memory management concern with no hardware equivalent (hardware uses latency counters, not dynamic event objects).

**This spec:** Section 4.2.1 step 1 adds a squash check in FU completion processing: if the instruction is squashed, the FU is freed (if non-pipelined) but the instruction is NOT marked executed/commit-ready and is NOT pushed to `instsToExecute`. This prevents squashed instructions from consuming Execute-stage bandwidth.

**Rationale:** In hardware, filtering squashed instructions at the IQ's FU completion stage is more efficient than letting them flow to Execute and discarding them there. The C++ approach works because software can afford the overhead of processing squashed instructions through the pipeline; hardware cannot. This is a hardware improvement over the C++ implementation.

**Verification note:** This deviation produces different but functionally equivalent behavior compared to the C++ model. In C++, squashed FUCompletion events still push instructions to `instsToExecute`, where they are eventually discarded by the Execute/Writeback path. In the hardware spec, these instructions are filtered at the IQ. Verification teams comparing hardware against the C++ model should be aware of this behavioral divergence — the hardware will not produce the same `instsToExecute` entries for squashed FUCompletion events, but the architectural state (register file, memory) is identical.

### 7.9 getBlockedMemInstToExecute Squash Check

**gem5 behavior:** `getBlockedMemInstToExecute()` (inst_queue.cc:1264-1273) unconditionally returns the front of `retryMemInsts` without checking squash status. Squashed instructions on the retry list are returned and re-entered into the ready queue via `addReadyMemInst()`.

**This spec:** Section 2.11 adds a design requirement that hardware must check squash status when draining retry memory instructions. If a blocked/retry instruction has been squashed, it is discarded instead of re-issued via `addReadyMemInst()`.

**Rationale:** The C++ code relies on the select path's squash check (`isSquashed()` in `scheduleReadyInsts()` at inst_queue.cc:895) to discard squashed instructions that were re-entered into the ready queue. In hardware, it is more efficient to filter squashed instructions at the retry drain point, preventing them from consuming ready-queue and select bandwidth. This is a hardware safety improvement.

### 7.10 Multiple IQUnit Architecture Simplification

**gem5 behavior:** The C++ `InstructionQueue` class contains a vector of `IQUnit` objects (`iqs`, inst_queue.hh:394), each with its own `FUPool`. Instructions are routed to a specific IQUnit via `findIQ()` based on the instruction's properties (e.g., integer IQ vs. floating-point IQ). Each IQUnit independently manages its entries, ready queues, and FU allocation.

**This spec:** Treats the IQ as a monolithic structure with a single FUPool. The `findIQ()` routing mechanism and multi-IQUnit partitioning are not described.

**Rationale:** The monolithic model is simpler to specify and sufficient for most hardware implementations, which typically use a single unified IQ or a fixed partitioning scheme determined at design time. Hardware implementations that choose partitioned IQs (e.g., separate integer and floating-point schedulers) can apply the same block spec to each partition independently, with `findIQ()` implemented as a static decode of the instruction's op-class. The C++ `findIQ()` routing at [inst_queue.cc:648-666](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L648) maps to a static op-class decode in hardware: integer ops → integer IQ/scheduler, FP ops → FP IQ/scheduler, etc. Partitioned IQs have independent ready queues, dependency graphs, and FUPools, and each partition can be clock-gated independently when empty. The `IQUnit` entry count and SMT policy are configured independently per partition in the C++ implementation.

### 7.11 Eager FU Squash on IQ Squash

**gem5 behavior:** The C++ code uses lazy FU freeing — squashed FUCompletion events still fire and FUs are freed when the completion event is processed. There is no explicit FU squash signal from the IQ to the FUPool on squash.

**This spec:** Section 3.4 defines `fu_squash_valid` / `fu_squash_seqnum` signals that the IQ asserts to the FUPool on squash, triggering eager cancellation of in-flight FU operations and freeing of busy FUs. This is consistent with the top-level spec's Section 3.3.7 "eager-free" squash policy.

**Rationale:** Eager FU squash reduces the latency between a mis-speculation event and FU availability for correct-path instructions. In the C++ implementation, squashed FUCompletion events still consume event-queue bandwidth; in hardware, the eager-free approach immediately releases FU resources. The `fu_squash_valid` signal is derived from `bc_iew_squash[tid]` on the backward bus, and `fu_squash_seqnum` is the squash-point sequence number. The FUPool compares `fu_squash_seqnum` against each busy FU's `completionSeqNum[fu_idx]` and frees all FUs with younger sequence numbers.

### 7.12 Per-FU Pipelined Flag

**gem5 behavior:** The FUPool provides a pool-level `isPipelined[opClass]` flag that indicates whether all FUs providing a given op-class are pipelined. The IQ uses this pool-level flag to determine whether to free the FU at issue time (pipelined) or at completion time (non-pipelined). When a pool contains a mix of pipelined and non-pipelined FUs for the same op-class, the pool-level flag is conservative (treats all as non-pipelined), which can unnecessarily delay FU re-allocation for pipelined FUs.

**This spec:** Uses a per-FU `fu_alloc_fu_pipelined` flag (Section 3.4) derived from `capabilityMatrix[fu_idx][opClass].pipelined` in the FUPool. The IQ receives this flag at allocation time and uses it to determine the correct freeing policy for the specific FU allocated, rather than relying on a conservative pool-level flag.

**Rationale:** The per-FU flag enables correct pipelined FU freeing in mixed pools (where some FUs for an op-class are pipelined and others are not). This is a hardware improvement over gem5's conservative pool-level flag, which can delay FU re-allocation by treating all FUs in a mixed pool as non-pipelined. See FUPool block spec Sections 2.4 and 2.8 for the per-FU pipelined flag definition.

### 7.13 Dead Code: `dcacheInterface`

**gem5 behavior:** The `dcacheInterface` field ([inst_queue.hh:388](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L388)) is declared in the `InstructionQueue` class but is **never used** anywhere in `inst_queue.cc`. This is dead code from a prior version of the implementation.

**This spec:** Omitted entirely. The IQ does not directly interface with the data cache — memory instructions are routed through the LSQ.

**Rationale:** Dead code should not be carried into hardware. The IQ's memory instruction interaction is through the MemDepUnit and LSQ, not through a direct cache interface.

---

## 8. gem5 Source References

| Item | File | Line(s) |
|------|------|---------|
| IQ class declaration | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L82-636 |
| IQUnit (SMT partitioning) | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L82-159 |
| `insert()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L669-705 |
| `insertNonSpec()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L707-745 |
| `insertBarrier()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L747-753 |
| `addToDependents()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1453-1498 |
| `addToProducers()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1500-1533 |
| `addIfReady()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1535-1574 |
| `wakeDependents()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1073-1171 |
| `scheduleReadyInsts()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L848-1029 |
| `scheduleNonSpec()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1031-1056 |
| `commit()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1058-1071 |
| `squash()` / `doSquash()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1293-1444 |
| `addReadyMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1173-1195 |
| `rescheduleMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1197-1208 |
| `replayMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1210-1214 |
| `deferMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1216-1220 |
| `blockMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1222-1231 |
| `retryMemInst()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1233-1237 |
| `cacheUnblocked()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1239-1247 |
| `violation()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1275-1281 |
| `processFUCompletion()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L822-843 |
| `isDrained()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L553-561 |
| `takeOverFrom()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L574-577 |
| `resetState()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L144-151 |
| `recordProducer()` | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L306-310 |
| NOP dispatch handling | [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc) | L1050-1062 |
| `IQUnit` constructor (SMT thresholds) | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L67-116 |
| `IQUnit::resetEntries()` | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L153-168 |
| `FUCompletion` class | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L185-213 |
| `DependencyGraph` class | [dep_graph.hh](file:///home/cp/gem5/src/cpu/o3/dep_graph.hh) | L76-142 |
| `regScoreboard` declaration | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L533 |
| `wbOutstanding` declaration | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L517 |
| `readyInsts` (priority queues) | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L453 |
| `nonSpecInsts` map | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L462 |
| `listOrder` age-ordered list | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L480 |
| `queueOnList` array | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L486 |
| `readyIt` iterator array | [inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh) | L490 |
| `PqCompare` comparator | [inst_queue.cc](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc) | L1446-1451 |
| `MemDepUnit` class | [mem_dep_unit.hh](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh) | — |
| `FUPool::getUnit()` | [fu_pool.hh](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh) | — |
| Wakeup-select timing note | [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc) | L1455-1463 |

---

## 9. Review Issue Resolutions

This section documents each review issue, whether it was validated against the C++ source code, and what change was made to the spec.

### DS Review

| Issue | Severity | Validated | Summary | Change |
|-------|----------|-----------|---------|--------|
| IQ-S1 | SIGNIFICANT | Yes | Wakeup CAM organization not specified; no worst-case fanout | Added `IQ_MAX_WAKEUP_FANOUT` design parameter, wakeup deferral mechanism, worst-case fanout analysis, multi-producer contention analysis, and CAM banking table to Section 2.4. Added `IQ_BANK_SIZE` design parameter. |
| IQ-S2 | SIGNIFICANT | Yes | Dependency graph overflow handling not defined | Added consumer pool overflow handling to Section 2.2 with broadcast-wakeup fallback mechanism. Added `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` design parameter. Added `broadcast_wakeup_pending` per-entry field to Section 5.6. |
| IQ-M1 | MINOR | Yes | `iq_deferred_mem_valid` and `iq_blocked_mem_valid` simultaneous behavior not specified | Added simultaneous assertion priority note to Section 2.9 documenting that deferred instructions are drained before blocked/retry instructions, matching C++ processing order. |
| IQ-M2 | MINOR | Yes | `ie_size` redundant with `ie_valid[MaxWidth]` | Added note to Section 3.2 explaining that `iq_issue_size` is retained for hardware convenience (fast count for Execute stage) despite being derivable from `iq_issue_valid[]`. |
| IQ-M3 | MINOR | Yes | Internal scoreboard "shadowing" main Scoreboard — ambiguous whether copy or separate | Replaced "write-through shadow" with explicit "separate structure" description in Section 2.3. Added comparison table showing the relationship between main Scoreboard and IQ-internal regScoreboard (initialization, update events, readers). |

### GLM Review

| Issue | Severity | Validated | Summary | Change |
|-------|----------|-----------|---------|--------|
| IQ-S1 | SIGNIFICANT | Yes | regScoreboard squash behavior claim unsubstantiated — mechanism not explained | Expanded Section 2.3 squash behavior with 4-step mechanism: (1) squashed producers leave stale `false` entries, (2) stale entries are safe because squashed physical registers are unreachable after Rename remapping, (3) re-allocation overwrites stale entries, (4) no window of incorrect behavior. Updated Section 2.11 and Section 7.3 to match. |
| IQ-S2 | SIGNIFICANT | Yes | CAM wakeup fanout timing concern — no limit on fanout | Merged with DS IQ-S1 resolution. Added `IQ_MAX_WAKEUP_FANOUT` parameter and deferral mechanism to Section 2.4. |
| IQ-M1 | MINOR | Yes | `recordProducer()` for NOPs with zero dest regs not fully specified | Added "Zero-destination-register NOPs" note to Section 2.1.5 explaining that `addToProducers()` iterates zero times and is a no-op for zero-dest NOPs. |
| IQ-M2 | MINOR | Partially | `iq_commit_seqnum` referenced but not in backward bus signal definitions | Added routing note to Section 3.1 clarifying that `iq_commit_seqnum` is an IEW-internal signal derived from `bc_done_seqnum` on the backward bus, not a backward bus signal itself. It is properly defined in the top-level spec's IEW→IQ interface section (Section 3.3.5). The signal IS present in the top-level spec, just in a different section than the reviewer expected. |

### Kimi Review

| Issue | Validated | Summary | Change |
|-------|-----------|---------|--------|
| Dependency graph storage size should be parameterized | Yes | Consumer pool size was implicit in sizing guidance but not a formal parameter | Added `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` design parameter to Section 6 with default value `IQSize × MaxSrcRegs`. Added sizing trade-off guidance to Section 2.2. |
| CAM wakeup fanout could be a timing concern — consider banking | Yes | Same as DS IQ-S1 / GLM IQ-S2 | Merged with DS IQ-S1 resolution. Added CAM banking table with concrete per-bank comparator counts to Section 2.4. |
| Non-speculative instruction handling needs explicit state machine | Yes | Section 2.7 described the mechanism but lacked a formal state machine | Added explicit state machine diagram and state description table to Section 2.7, covering all states from INSERT through COMPLETED/SQUASHED, with per-state `can_issue`, ready-queue membership, and `nonSpecInsts` membership. |

### GLM Review (Round 2)

| Issue | Severity | Validated | Summary | Change |
|-------|----------|-----------|---------|--------|
| `freeUnitNextCycle` called for `NoCapableFU` | Medium | Yes | The spec incorrectly stated that `freeUnitNextCycle` is called for `NoCapableFU` instructions. C++ code at [inst_queue.cc:943-944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L943) explicitly guards with `if (idx >= 0)`, so `freeUnitNextCycle` is only called when an FU was actually allocated (`idx >= 0`). For `NoCapableFU` (`idx = -2`), `NoFreeFU` (`idx = -1`), and `NoNeedFU` (`idx = -3`), the guard prevents the call. The latency>1 path is also safe: `assert(idx != FUPool::NoCapableFU)` at [inst_queue.cc:955](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L955) and the outer condition `idx > FUPool::NoFreeFU` ensure `idx >= 0`. `processFUCompletion` guards with `if (fu_pool)` and `assert(fu_idx > -1)` at [inst_queue.cc:833-835](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L833). | Fixed Section 2.5 NoCapableFU description: removed incorrect claim that `freeUnitNextCycle` is called; clarified that no FU was allocated so no FU is freed. Fixed Section 2.5 latency-1 issue description: added `idx >= 0` guard condition. Fixed Section 4.3 FU completion latency: corrected `NoCapableFU` entry to state `freeUnitNextCycle` is not called. |
| MemDepUnit wakeup arbitration priority not marked as HW design choice | Low | Yes | The MemDepUnit wakeup arbitration priority (completion > regs-ready > replay > non-spec-ready) is a hardware design choice, not derived from C++ sequential processing. In C++, all wakeup sources call the same `moveToReady()` function ([mem_dep_unit.cc:604-612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L604)) which immediately pushes to the IQ's ready queue — there is no explicit priority arbitration. The priority order is necessary in hardware where multiple events fire simultaneously and require explicit arbitration. | Added "HW design note" in Section 3.5 (IQ ↔ MemDepUnit) explicitly marking the wakeup arbitration priority as a hardware design choice, explaining that C++ has no explicit priority (all sources call `moveToReady()` directly), and that the priority reflects design intent rather than C++ behavior. |

### Round 3 Review (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| Vector/scalar signal width mismatch | GLM S1 | SIGNIFICANT | Yes | Block spec uses `iq_insert_valid[MaxWidth]` (vector) but top-level spec Section 3.3.5 used `iq_insert_valid` (scalar, width 1). Same mismatch for `iq_insert_inst`, `iq_insert_qualifier`, `iq_wakeup_valid`, `iq_wakeup_inst`, `iq_insert_ack`. The block spec's vector widths are correct for hardware — up to MaxWidth instructions can be dispatched/completed per cycle, requiring per-slot valid bits and payloads. | Updated top-level spec Section 3.3.5 IEW→IQ interface table: changed `iq_insert_valid` to `iq_insert_valid[MaxWidth]` (MaxWidth), `iq_insert_inst` to `iq_insert_inst[MaxWidth]` (DynInstWidth each), `iq_insert_qualifier` to `iq_insert_qualifier[MaxWidth]` (2 each), `iq_wakeup_valid` to `iq_wakeup_valid[MaxWidth]` (MaxWidth), `iq_wakeup_inst` to `iq_wakeup_inst[MaxWidth]` (DynInstWidth each), `iq_insert_ack` to `iq_insert_ack[MaxWidth]` (MaxWidth). Added `iq_insert_size` signal (log2(MaxWidth+1), Optional). Block spec Section 3.1 was already correct — no changes needed there. |
| `bc_serialize_after_active` missing from top-level IEW→IQ table | GLM S2 | SIGNIFICANT | Yes | The `bc_serialize_after_active[MaxThreads]` signal was defined in the backward control bus (Section 3.2.1) and in the block spec's Section 3.1, but was missing from the top-level spec's IEW→IQ interface table (Section 3.3.5). This created an inconsistency where the block spec referenced a signal not present in the top-level spec's IQ interface section. | Added `bc_serialize_after_active[MaxThreads]` row to the top-level spec Section 3.3.5 IEW→IQ interface table, with cross-reference to the backward control bus definition (Section 3.2.1). Block spec Section 3.1 was already correct — no changes needed there. |
| One-instruction-per-op-class select behavior unclear | GLM L1 | LOW | Yes | The spec stated "only one instruction per op-class is considered per `listOrder` iteration step" which was ambiguous — it could be interpreted as "the same op-class cannot be revisited" when in fact the C++ code allows revisiting. After issuing from an op-class, `moveToYoungerInst()` reinserts the op-class at its new sorted position in `listOrder`, and the outer loop may encounter it again if its next-oldest instruction is still among the globally oldest. | Replaced the ambiguous "one instruction per op-class per iteration step" statement in Section 2.5 with a new "Per-op-class issue granularity" paragraph that explicitly documents: (1) each step pops one instruction from one op-class, (2) the op-class is reinserted at its new sorted position, (3) the same op-class can be revisited in a later step, (4) a concrete example showing how two instructions from the same op-class can issue before another op-class is considered. Added C++ code reference. |
| Non-speculative memory squash edge case | GLM L2 | LOW | Yes | When a non-speculative memory instruction is released by Commit, issued, and then cache-blocked, it resides on `blockedMemInsts` with `isIssued()=true, memOpDone()=false`. If squashed, it enters Path C of the squash cleanup. The `nonSpecInsts` lookup fails (already removed by `scheduleNonSpec()`), which is handled by the C++ assert at [inst_queue.cc:1394-1399](file:///home/cp5/gem5/src/cpu/o3/inst_queue.cc#L1394) that allows memory refs to be missing. The `blockedMemInsts` entry is cleaned up lazily. | Added two new rows to the squash cleanup table in Section 2.11: "Non-speculative (released by Commit, not yet issued)" and "Non-speculative mem (released, issued, cache-blocked)". Added "Edge case" paragraph documenting the full lifecycle: release → issue → cache-block → squash, explaining the `nonSpecInsts` lookup failure, the C++ assert handling, and the lazy cleanup of `blockedMemInsts`. Added hardware implementation note about checking squash status on retry. |
| Missing pipelined tick ordering for `IQ_WAKE_SELECT_CYCLES = 2` | GLM L3 | LOW | Yes | Section 4.2 only documented the per-cycle tick ordering for `IQ_WAKE_SELECT_CYCLES = 1`. The pipelined case (`IQ_WAKE_SELECT_CYCLES = 2`) was mentioned in Section 4.1 but had no detailed tick ordering, leaving the two-cycle pipeline behavior underspecified for hardware implementation. | Added Section 4.2.2 "Pipelined Wakeup-Select (`IQ_WAKE_SELECT_CYCLES = 2`)" with: (1) Cycle N (wakeup stage) step-by-step ordering, (2) Cycle N+1 (select stage) step-by-step ordering, (3) comparison table of key differences from `IQ_WAKE_SELECT_CYCLES = 1` (latency, critical path, ready bit visibility, back-to-back issue, squash timing), (4) interaction with simultaneous events (squash in wakeup stage, wakeup+squash for same instruction). Renamed existing Section 4.2 to Section 4.2.1. |
| SerializeAfter × squash interaction incomplete | GLM L4 | LOW | Yes | Section 2.13 point 5 only stated that "the `SerializeAfter` instruction itself may be squashed" without distinguishing the three possible cases: (1) SerializeAfter is younger than squash point (squashed), (2) SerializeAfter is older than squash point (survives), (3) SerializeAfter is at the squash boundary. Each case has different implications for the signal state and IQ behavior. | Expanded Section 2.13 point 5 from one sentence to a structured three-case analysis: (1) SerializeAfter squashed → signal deasserted, all gated instructions also squashed, no timing hazard; (2) SerializeAfter survives → signal remains asserted, IQ continues gating new instructions; (3) SerializeAfter at boundary → equivalent to survives case. Added summary statement that squash and `bc_serialize_after_active` are independent mechanisms that compose correctly. |
| Timing ambiguity for simultaneous wakeup + squash | Kimi | MEDIUM | Yes | The spec did not document the priority/timing when a wakeup (producer writeback) and a squash occur simultaneously. In the C++ implementation, `checkSignalsAndUpdate()` (squash) runs before `writebackInsts()` (wakeup), and when `exeStatus == Squashing`, the execute/writeback/schedule path is skipped entirely ([iew.cc:1455](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455)). Hardware needs explicit priority arbitration for simultaneous events. | Added "Simultaneous wakeup and squash" section to Section 4.2.1 documenting: (1) squash takes priority over wakeup, matching C++ behavior; (2) squash invalidates entries first, wakeup operates on post-squash state; (3) select sees only valid entries; (4) design rationale explaining why squash priority is correct (mis-speculation recovery must take precedence). Also covered in Section 4.2.2 for the pipelined case. |
| Dependency graph implementation not prescriptive | Kimi | LOW | Partially | The spec described the dependency graph behavior and mentioned "producer CAM" and "consumer list SRAM" but did not prescribe a specific hardware structure. The reviewer wanted a more prescriptive recommendation. However, being too prescriptive about implementation details may conflict with guideline 5 (hardware-friendly, can deviate from C++). A middle ground is to provide a recommended structure while noting alternatives. | Added "Recommended hardware structure" subsection to Section 2.2 prescribing a **producer SRAM + consumer pool SRAM** hybrid: (1) producer table (SRAM indexed by phys reg, storing valid/seqnum/consumer_head_ptr), (2) consumer pool (fixed-size SRAM with free-list allocator, linked-list chains), (3) explanation that wakeup is an SRAM lookup (not CAM) because the dependency graph is indexed by physical register. Noted that this avoids the O(IQSize) CAM scan of flat instruction-entry CAMs. Marked as "recommended" rather than mandatory to preserve implementation flexibility. |

### Round 4 Review (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| `iq_insert_ack` partial failure semantics not specified | GLM | MEDIUM | Yes | The spec described `iq_insert_ack[MaxWidth]` as a per-slot bitmap but did not specify what happens when some slots succeed and others fail during parallel insert. In C++, inserts are sequential (iew.cc dispatch loop) and a full IQ stops further inserts for that thread. In hardware with parallel inserts, the ordering and failure propagation must be explicit. | Added "Partial failure semantics for parallel inserts" subsection to Section 3.2 with four rules: (1) in-order processing within a thread (slot N failure causes all subsequent same-thread slots to fail), (2) cross-thread independence, (3) no rollback of successful inserts, (4) IEW dispatch handling of rejected instructions. |
| `NoCapableFU` dependency graph interaction | GLM | LOW | Yes | A `NoCapableFU` instruction's destination registers were marked busy in `addToProducers()` at insert time, but since no FU can execute the instruction, `wakeDependents()` will never be called, and the registers remain busy indefinitely. The spec did not document this interaction. C++ code at [inst_queue.cc:943-944](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L943) guards `freeUnitNextCycle` with `if (idx >= 0)`, confirming no FU is freed for `NoCapableFU`. The behavior is correct: NoCapableFU instructions are on the wrong path and will be squashed, which clears the dep graph heads (Section 2.11). | Added "NoCapableFU dependency graph interaction" note to Section 2.5 explaining: (1) dest regs remain busy until squash, (2) this prevents dependent instructions from issuing with stale data, (3) squash cleanup properly clears dep graph heads, (4) if not squashed (correct path), it's a fatal error condition anyway. |
| Memory replay paths lack state diagram | MM | MEDIUM | Yes | Section 2.8 described four memory replay paths (reschedule, replay, retry, block) in text but lacked a state diagram, making the transitions between states difficult to follow for hardware implementation. | Added "Memory instruction state diagram" to Section 2.8 with: (1) ASCII state diagram showing all transitions from READY → ISSUED → {WRITEBACK, RESCHEDULE, BLOCK, RETRY}, (2) state description table with list membership, `can_issue`/`issued` flags, and transition-out conditions, (3) key observations about list sharing between RESCHEDULE/DEFERRED and BLOCK/BLOCKED. |
| `iq_insert_size` Optional conditions not specified | GLM | LOW | Yes | The `iq_insert_size` signal was described but conditions for omission were not specified. The signal is derivable from `iq_insert_valid[]` by popcount, so its necessity depends on whether the IQ implements internal popcount logic. | Updated `iq_insert_size` description in Section 3.1 to mark it as **Optional** with explanation: can be omitted when the IQ internally counts valid bits in `iq_insert_valid[]`; provided for hardware convenience to avoid popcount operation. |
| Age-ordered priority arbiter implementation alternatives | MM | LOW | Yes | The spec described the comparator tree approach in detail but did not discuss alternative implementations. Hardware teams may want to evaluate trade-offs between per-op-class CAMs, unified CAMs, two-stage select, or matrix arbiters. | Added "Alternative implementation options for the age-ordered select" table to Section 5.3 with four approaches: (1) per-op-class age CAM + global comparator tree (recommended), (2) single unified age CAM with op-class mask, (3) two-stage select (age-first then op-class), (4) matrix arbiter. Each includes description and trade-off analysis. |
| `wbOutstanding` and FU-completion timing not explicit | MM | LOW | Yes | The `wbOutstanding` counter and FU-completion → writeback timing was described in text but the cycle-by-cycle sequence was not explicit, making it difficult for hardware teams to verify timing correctness. | Added "FU completion → issue timing for multi-cycle operations" subsection to Section 2.6 with: (1) cycle-by-cycle timing diagram from issue (cycle N) through FUCompletion (cycle N + op_latency - 1) to writeback (cycle N + op_latency), (2) pipelined vs non-pipelined FU freeing timing, (3) key timing invariant stating that consumers remain blocked until `wakeDependents()` at writeback. |

### Round 5 Review (DS, GLM, MM, Kimi)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| Squash-Rename sequencing assumption for regScoreboard correctness | DS | HIGH | Yes | The spec argues stale regScoreboard entries are unreachable because Rename remaps before new instructions are dispatched, but the hardware sequencing constraint was not explicitly stated. | Added "Hardware sequencing constraint" paragraph to Section 2.3: the backward bus squash signal must arrive at Rename and the IQ before any newly-renamed instructions enter `addToDependents()`. C++ guarantees this via `IEW::tick()` processing order. |
| `broadcast_wakeup_pending` not in select gating logic | DS | HIGH | Yes | The per-entry `broadcast_wakeup_pending` field was defined in Section 5.6 but not referenced in the select gating logic (Section 2.5), creating a gap where instructions with pending broadcast-wakeup flags could be issued prematurely. | Added "Issue eligibility gating" paragraph to Section 2.5 specifying that `!any(broadcast_wakeup_pending)` is a required condition for issue eligibility, alongside `can_issue` and `!bc_serialize_after_active[tid]`. |
| Initial `mem_deps_ready` value not specified | DS | HIGH | Yes | The `mem_deps_ready` per-entry field was described but its initial value at insert time was not specified. The C++ code has no explicit `mem_deps_ready` field (uses callback model), so the spec must define it. | Added "Initial value: `false` at insert time" to the `mem_deps_ready` field description in Section 5.6, with note that non-memory instructions treat it as don't-care. |
| Squash recovery cycle budget not specified | GLM | HIGH | Yes | The spec did not specify whether squash recovery is single-cycle or multi-cycle. C++ processes `doSquash()` synchronously, but hardware may need multi-cycle squash walks for large IQs. | Added "Squash recovery cycle budget" paragraph to Section 2.11 with two models: (1) single-cycle squash (simpler, for small IQs), (2) multi-cycle squash with `SquashWidth` entries/cycle (scalable). Documented stall requirements for multi-cycle squash. |
| `iq_has_ready` semantics not precisely defined | GLM | HIGH | Yes | The `iq_has_ready` signal was listed but its semantics were ambiguous — does "ready" include `bc_serialize_after_active`-gated instructions? Is it per-thread or global? Combinational or registered? | Expanded `iq_has_ready` description in Section 3.2: asserted when `listOrder` is non-empty (global, combinational), includes `bc_serialize_after_active`-gated instructions, does not consider `broadcast_wakeup_pending` or `can_issue`. |
| `iq_free_entries` per-thread breakdown missing | GLM | MEDIUM | Yes | The spec listed only a global `iq_free_entries` signal. C++ provides both `numFreeEntries()` (global) and `numFreeEntries(tid)` (per-thread). The backward bus carries per-thread counts. | Expanded `iq_free_entries` description in Section 3.2 to note per-thread availability via `bc_free_iq_entries[MaxThreads]` on the backward bus. Added update timing: reflects beginning-of-cycle state. |
| `blockedMemInsts` lazy cleanup not a design requirement | GLM | MEDIUM | Yes | The spec noted lazy cleanup of `blockedMemInsts` during squash as an observation, not a design requirement. `getBlockedMemInstToExecute()` does not check squash status, unlike `getDeferredMemInstToExecute()`. | Added "Design requirement — lazy cleanup of memory replay lists during squash" paragraph to Section 2.11: hardware must check squash status in retry path; `getDeferredMemInstToExecute()` already checks, but `getBlockedMemInstToExecute()` does not. |
| `iq_wake_count` aggregation scope not specified | GLM | MEDIUM | Yes | The `iq_wake_count` signal's scope (per-cycle vs cumulative), inclusion of squashed consumers, and maximum value were not specified. | Expanded `iq_wake_count` description in Section 3.2: per-cycle (not cumulative), includes squashed consumers, max bounded by `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs`. |
| `NoCapableFU` latency=1 invariant not in timing section | GLM | MEDIUM | Yes | C++ asserts `idx != FUPool::NoCapableFU` in the latency > 1 path ([inst_queue.cc:955](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L955)), meaning `NoCapableFU` instructions can never have multi-cycle latency. This invariant was not documented. | Added invariant note to Section 4.3 FU completion row: `NoCapableFU` instructions always have `op_latency = 1`, with C++ assertion reference. |
| `bc_serialize_after_active` width mismatch | GLM | LOW | Yes | Block spec Section 3.1 listed width as "1" while top-level spec uses `MaxThreads`. The signal is one bit per thread on the backward bus. | Fixed width from "1" to "MaxThreads" in Section 3.1, added note that the IQ checks the bit corresponding to each instruction's thread ID. |
| Drain detection extension not a design requirement | GLM | LOW | Yes | Section 2.15 recommended extending `isDrained()` to check memory replay lists but used "should" instead of "must". | Changed "should" to "must" and added the full hardware drain condition formula. |
| `iq_free_entries` update timing not specified | GLM | LOW | Yes | The `iq_free_entries` signal was listed as "every cycle" but the update timing (beginning vs end of cycle) was not specified, affecting dispatch throttling correctness. | Added update timing to `iq_free_entries` description in Section 3.2: reflects beginning-of-cycle state, updated at end of cycle. |
| `iq_insert_ack` timing relative to `iq_insert_valid` not specified | GLM | LOW | Yes | The spec stated `iq_insert_ack` is in the "Dispatch cycle" but did not specify whether combinational (same cycle) or registered (next cycle). | Updated `iq_insert_ack` timing to "Dispatch cycle (combinational, same cycle as `iq_insert_valid`)" with explicit note that acknowledgment is available in the same cycle. |
| Non-speculative scheduling latency not in timing section | MM | MEDIUM | Yes | The non-spec scheduling latency (2 cycles from `iq_non_spec_seqnum` to select-eligible) was described in Section 2.7 but not listed in the timing summary (Section 4.3). | Added "Non-speculative scheduling" row to Section 4.3 latency table with 2-cycle breakdown. |
| Scoreboard query vs Rename-provided ready bits not resolved | GLM | HIGH | Partially | The spec mentioned two alternatives for initial register readiness but did not recommend one as the default. | Added "Recommended approach" note to Section 3.3: receiving ready bits from Rename at dispatch time is preferred (eliminates Scoreboard query port on critical path); `sb_query_*` interface retained as alternative. |

### Round 6 Review (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| MemDepUnit wakeup timing discrepancy in Section 2.1.4 | GLM #1 | HIGH | Yes | Section 2.1.4 stated memory instructions with registers ready at dispatch are eligible for select in "cycle N+1," but Section 4.3 and the top-level spec Section 3.3.15 timing diagram show eligibility in cycle N+2 (dispatch in N → regs_ready_notify in N → mdu_wakeup in N+1 → mem_deps_ready set in N+1 → select-eligible in N+2 for `IQ_WAKE_SELECT_CYCLES=1`). The "cycle N+1" text was ambiguous about whether it referred to wakeup arrival or select eligibility. | Fixed Section 2.1.4: changed "eligible for select in cycle N+1" to "receive the MemDepUnit wakeup in cycle N+1 and are select-eligible in cycle N+2 (for `IQ_WAKE_SELECT_CYCLES = 1`)." Changed "1-cycle latency penalty" to "2-cycle latency penalty." Added clarifying sentence that "cycle N+1" refers to when the wakeup arrives, not when the instruction is select-eligible. |
| Undocumented deviation: processFUCompletion squash check | GLM #2 | HIGH | Yes | Section 4.2.1 step 1 describes squash checking in FU completion processing, but the C++ `processFUCompletion()` (inst_queue.cc:822-843) does not check squash status — it unconditionally decrements `wbOutstanding` and pushes to `instsToExecute`. This hardware improvement was not listed in Section 7 (gem5 Deviations). | Added Section 7.8 "processFUCompletion Squash Check" documenting the deviation: spec adds squash check not present in C++; rationale is that filtering squashed instructions at IQ FU completion is more efficient than letting them flow to Execute. |
| Undocumented deviation: getBlockedMemInstToExecute squash check | GLM #3 | HIGH | Yes | Section 2.11 adds a design requirement that hardware must check squash status when draining retry memory instructions, but the C++ `getBlockedMemInstToExecute()` (inst_queue.cc:1264-1273) does not perform this check. This hardware safety improvement was not listed in Section 7. | Added Section 7.9 "getBlockedMemInstToExecute Squash Check" documenting the deviation: spec requires squash check in retry path not present in C++; rationale is that filtering at retry drain point prevents squashed instructions from consuming ready-queue and select bandwidth. |
| Missing IQ backward bus output signals | GLM #4 | MEDIUM | Yes | The spec did not describe the IQ's role in producing backward bus signals (`bc_free_iq_entries[MaxThreads]`, `bc_iq_count[MaxThreads]`, `bc_used_iq[MaxThreads]`). The C++ code writes these via the time buffer (iew.cc:1516). | Added Section 3.6 "IQ → Backward Bus (Occupancy Signals)" with signal table documenting `bc_free_iq_entries`, `bc_iq_count`, `bc_used_iq`, their widths, timing, and descriptions. Added naming convention note distinguishing global `iq_free_entries` from per-thread `bc_free_iq_entries`. |
| Missing FU squash trigger mechanism | GLM #5 | MEDIUM | Yes | The spec defined `fu_squash_valid`/`fu_squash_seqnum` in Section 3.4 but did not describe when the IQ asserts these signals. The C++ code does not have explicit FU squash. | Expanded `fu_squash_valid`/`fu_squash_seqnum` descriptions in Section 3.4 to document the trigger condition (on `bc_iew_squash[tid]` from backward bus), the eager-free squash policy, and cross-reference to Section 7.11. Added Section 7.11 "Eager FU Squash on IQ Squash" documenting the deviation from C++ lazy-free behavior. |
| Missing multiple IQUnit architecture | GLM #6 | MEDIUM | Yes | The C++ code supports a vector of IQUnit objects with separate FUPools (`iqs` parameter). The spec treats the IQ as monolithic. | Added Section 7.10 "Multiple IQUnit Architecture Simplification" documenting the simplification and explaining that hardware implementations can apply the block spec to each partition independently. |
| Consumer pool free-list allocator unspecified | GLM #7 | MEDIUM | Yes | Section 2.2 described the consumer pool as "fixed-size SRAM with free-list allocator" but did not specify the allocator's hardware structure. | Added "Free-list allocator implementation" paragraph to Section 2.2 recommending LIFO stack (simple, O(1), no fragmentation concern for fixed-size entries) with alternative of bitmap + priority encoder. |
| Broadcast wakeup scan implementation unspecified | GLM #8 | MEDIUM | Yes | Section 2.2 described the broadcast-wakeup fallback as "O(IQSize) per writeback" but did not specify whether combinational or sequential. | Added "Broadcast-wakeup scan implementation" paragraph to Section 2.2 recommending combinational parallel compare for `IQSize ≤ 128` and multi-cycle sequential scan for larger IQs. Added `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` design parameter to Section 6. |
| Multi-cycle squash state management unspecified | GLM #9 | MEDIUM | Yes | Section 2.11 discussed multi-cycle squash with `SquashWidth` entries/cycle but did not specify walk state management, dispatch stall behavior, or wakeup buffering. | Added "Multi-cycle squash state management" subsection to Section 2.11 with: walk state register, dispatch stall behavior, wakeup event buffer depth, and optional "squash in progress" output signal. |
| `iq_has_ready` vs issue eligibility confusion | GLM #10, Kimi IQ-K2 | LOW | Yes | `iq_has_ready` reflects ready-queue occupancy (including `bc_serialize_after_active`-gated instructions) but does not indicate whether any instruction can actually issue. | Added "Usage guidance" to `iq_has_ready` description in Section 3.2: signal does NOT guarantee issue eligibility; consumer should check `bc_serialize_after_active` or use a separate `iq_can_issue` signal. |
| Insert processing timing not explicit | GLM #11 | LOW | Yes | The spec did not state whether insert processing is combinational within the dispatch cycle. | Added "Dispatch insert processing" row to Section 4.3 latency table: 0 cycles (combinational), matching C++ synchronous processing. |
| Pinned register semantics under-specified | GLM #12 | LOW | Yes | Section 2.4 step 3b mentions "decrement pinned-write counter; skip if pinned writes remain" but does not explain what pinned registers are. | Added explanation to Section 2.4 step 3b: pinned registers are an ISA-specific feature (primarily ARM SVE) where a physical register is pinned until a configurable number of writes complete, with C++ reference. |
| `readyToIssue()` predicate not explicitly defined | GLM #13 | LOW | Yes | The spec referenced `inst->readyToIssue()` in Section 2.1.4 but did not define its precise condition. | Added "`readyToIssue()` predicate" definition to Section 2.1.4: `can_issue && all(src_ready[])` for non-memory; `can_issue && all(src_ready[]) && mem_deps_ready` for memory. |
| Signal naming inconsistency with top-level spec | GLM #14 | LOW | Yes | Block spec uses `iq_issue_valid`/`iq_issue_insts` while top-level spec uses `ie_valid`/`ie_insts`. No mapping between the two. | Added "Signal naming convention" note to Section 3.2 mapping block spec names to top-level spec names. |
| SeqNumWidth optimization opportunity | GLM #16 | INFO | Yes | Section 5.6 per-entry bit count uses SeqNumWidth = 64, but hardware implementations can use narrower sequence numbers. | Added "SeqNumWidth optimization" note to Section 5.6: hardware can use 16-32 bit wrapping sequence numbers, reducing per-entry storage significantly. |
| `iq_insert_qualifier = 11` hardware behavior unspecified | MM #7 | LOW | Yes | The 2-bit qualifier encoding has a reserved value (`11`) but the spec did not specify the hardware behavior. | Changed `11` (Reserved) description in Section 2.1 qualifier table to specify "Fatal error" — hardware must assert on this encoding. |
| `iq_insert_size` support mode unclear | Kimi IQ-K5 | LOW | Yes | `iq_insert_size` is marked optional but the spec did not state whether both modes must be supported or the choice is fixed at design time. | Added "Build-time choice" note to `iq_insert_size` description in Section 3.1: the choice is a build-time parameter, not runtime. |
| `mdu_squash_done`/`mdu_drain_done` missing from top-level spec | DS IQ-S1, Kimi IQ-K1 | MINOR | Yes (out of scope) | These signals are present in the IQ block spec's MemDepUnit interface table but missing from the top-level spec Section 3.3.15. | Added `mdu_squash_done` and `mdu_drain_done` rows to Section 3.5 MemDepUnit→IQ table with top-level spec note. The top-level spec update is out of scope for this block spec. |
| IQ wakeup vs. Scoreboard update ordering | Cross-block X-15 | MEDIUM | Yes | The IQ wakeup and Scoreboard update both occur in the writeback cycle, but the ordering relationship was not documented. | Added "Cross-block ordering note (X-15)" to Section 2.16 documenting that IQ wakeup and Scoreboard update are independent, and cross-referencing the ROB block spec for Scoreboard-update ordering constraints during squash recovery. |
| regScoreboard "write-through shadow" terminology in Section 1 overview | GLM #1.6.2 | LOW | Yes | Section 1 overview used "write-through shadow" while Section 2.3 correctly says "separate structure." Inconsistent terminology within the spec. | Fixed Section 1 overview item 3 to use "A separate structure from the main Scoreboard that receives the same update events" instead of "write-through shadow." |
| `listOrder` maintenance correctness not flagged as common bug source | MM #6 | LOW | Yes | The `queueOnList[]` and `readyIt[]` arrays must be coherently maintained with `listOrder`. A bug could cause out-of-order issue. | Added "Correctness note" to Section 5.3 helper arrays documenting the coherence requirement and noting that the comparator tree implementation is inherently self-consistent. |
| NoCapableFU fatal-error semantics not prominent enough | MM #4 | LOW | Yes | The spec notes NoCapableFU behavior is correct (should be squashed) but could emphasize the fatal-error condition more strongly. | Added "Fatal error if not squashed" emphasis to Section 2.5 NoCapableFU dependency graph interaction note, stating that hardware should treat this as a fatal trap. |
| `wbOutstanding` referenced in multiple sections without cross-reference | MM #8 | LOW | Yes | `wbOutstanding` is described in Section 2.6, Section 4.3, and Section 5.8 without pointing to a canonical reference. | Added cross-reference to Section 5.8 in Section 2.6's `wbOutstanding` description. |
| `instList` walk complexity not quantified | MM #9 | INFO | Yes | The `instList[tid]` walk is described but its O(N) complexity and O(1) per-erase cost are not noted. | Added "Walk complexity" paragraph to Section 5.9 documenting O(N) traversal with O(1) per-erase, and the hardware implementation as doubly-linked SRAM. |

### Round 7 Review (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| `addToDependents` regScoreboard check wording misleading | DS IQ-R1, GLM IQ-GLM-1 | LOW | Yes | Section 2.1.1 step 2 said "check IQ-internal `regScoreboard` to see if the register became ready while the instruction was in flight between Rename and Dispatch." The IQ's `regScoreboard` is set only by `wakeDependents()` (writeback), not by the main Scoreboard. The check catches registers that were already marked ready by a prior writeback, not registers that "became ready while in flight." The C++ code at [inst_queue.cc:1469-1472](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1469) uses similar wording ("hasn't become ready while the instruction was in flight between stages") but the actual semantics is that the regScoreboard reflects prior writeback events, not in-flight Scoreboard updates. | Fixed Section 2.1.1 step 2 wording: changed "became ready while the instruction was in flight between Rename and Dispatch" to "was already marked ready by a prior writeback (i.e., the register's value is already available because a previous producer completed execution before this instruction was dispatched)." Also fixed Section 2.3 "Dispatch-time usage" paragraph with the same clarification. |
| regScoreboard initialization convergence guarantee not explicit | DS IQ-R2, GLM IQ-GLM-2 | LOW | Yes | Section 2.3 states all entries are initialized to `false` (busy) at reset and convergence happens as instructions flow, but does not explain why the first few instructions after reset are not affected by the stale `false` entries for initially-ready architectural registers. The C++ comment at [inst_queue.cc:503-509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L503) explicitly notes this: "the instruction should have been correctly told if those registers are ready in rename." | Added "Convergence guarantee" note to Section 2.3 Initialization paragraph: the `iqii_src_ready[i]` bits from Rename correctly reflect the main Scoreboard's state (including initially-ready registers), so the regScoreboard check is effectively bypassed for already-ready registers. Added C++ code reference. |
| `iq_wake_count` "includes squashed consumers" wording ambiguous | DS IQ-R3, GLM IQ-GLM-3 | LOW | Yes | Section 3.2 said `iq_wake_count` "includes all consumers woken by `wakeDependents()` calls, even if the consumer is later squashed before issue." This is misleading: squashed consumers are removed from the dependency graph by `doSquash()` before `wakeDependents()` can count them. The C++ `wakeDependents()` at [inst_queue.cc:1159](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1159) only increments `dependents` for consumers actually popped from the graph. The "includes squashed consumers" note was about the theoretical maximum signal width bound, not actual behavior. | Fixed `iq_wake_count` description in Section 3.2: replaced "includes squashed consumers" with explicit statement that only actually-woken consumers are counted, and clarified that the signal width is sized for the theoretical maximum bound (conservative). |
| Scoreboard query interface scalar vs. vectorized width mismatch | DS IQ-R5, GLM IQ-GLM-5 | MEDIUM | Yes | The IQ block spec Section 3.3 defines `sb_query_*` signals as scalar (width 1), while the Scoreboard block spec Section 3.5 defines them as vectorized (width `MaxDispatchWidth × MaxSrcRegs`). The IQ's `addToDependents()` queries one register at a time sequentially, while the Rename path queries all registers simultaneously. The two usage patterns are different but compatible. | Added "Width note — scalar vs. vectorized Scoreboard query" paragraph to Section 3.3 explaining: (1) IQ uses scalar signals matching its sequential `addToDependents` loop, (2) Scoreboard spec uses vectorized signals matching the Rename path's simultaneous query, (3) the two patterns are compatible, (4) the recommended approach (receiving ready bits from Rename) eliminates the interface entirely. |
| Multi-cycle squash wakeup buffer sizing formula | DS IQ-R4, GLM IQ-GLM-4 | LOW | No | Reviewers claimed the formula `MaxWidth × IQ_MAX_WAKEUP_FANOUT × MaxDestRegs` is over-sized because "the `MaxDestRegs` factor is already accounted for in the wakeup fanout." This claim is incorrect: `IQ_MAX_WAKEUP_FANOUT` is per-destination-register, and each producer can have up to `MaxDestRegs` destination registers, each with up to `IQ_MAX_WAKEUP_FANOUT` consumers. The formula is correct as a worst-case bound. | No change needed. The formula is correct. |

### Round 8 Review (DS, GLM, Kimi — Cross-Validation)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| RESCHEDULE state diagram label incorrect — shows `deferMemInst()` instead of `rescheduleMemInst()` | GLM IQ-GLM-6 (implicit), independent C++ validation | HIGH | Yes | Section 2.8 state diagram labeled the RESCHEDULE box with `deferMemInst()`, but C++ `iew.cc` and `inst_queue.cc` confirm `rescheduleMemInst()` is a separate function that calls `memDepUnit.reschedule()`, NOT `deferMemInst()`. The `deferMemInst()` function pushes to `deferredMemInsts` and is called from a different `iew.cc` path (hardware page table walk deferral). | Fixed state diagram label from `deferMemInst()` to `rescheduleMemInst()`. Fixed RESCHEDULE row in state table from `deferredMemInsts` list to `MemDepUnit (reschedule path)`. Fixed "Key observations" paragraph that incorrectly stated RESCHEDULE and DEFERRED share the same list. |
| Missing reschedule vs. replay distinction | GLM review §8.3 | MEDIUM | Yes | The spec did not clearly distinguish `rescheduleMemInst()` (resets translation state, re-inserts into MemDepUnit for re-translation) from `replayMemInst()` (re-issues through MemDepUnit without resetting translation). C++ confirms they call different MemDepUnit methods (`reschedule` vs `replay`). | Added "Reschedule vs. Replay distinction" paragraph after the Key observations in Section 2.8, with C++ source references. |
| Missing dependency graph lifecycle summary | GLM review §8.2 | MEDIUM | Yes | The spec described `addToProducers`, `addToDependents`, `wakeDependents`, and `doSquash` operations individually but lacked a consolidated lifecycle view showing how entries flow through the dependency graph from insertion to squash. | Added "Dependency Graph Lifecycle" subsection after Sizing Guidance in Section 2.2, with a lifecycle table covering Insert, Wakeup, and Squash phases and key invariants (double-produce fatal, head-clearing on squash). |
| Missing `IQ_INSERT_ACK_PIPELINED` design parameter | Kimi review §9.2 | MEDIUM | Yes | The spec described the single-cycle insert-acknowledge path but did not parameterize it. Hardware implementations may need to pipeline the insert path (dispatch → IQ insert → acknowledge) over two cycles to meet timing. The C++ code performs insert and acknowledge in the same cycle, but a pipelined variant is hardware-friendly. | Added `IQ_INSERT_ACK_PIPELINED` parameter to Section 6 design parameters, with default `false` (single-cycle, matching C++), and description of the pipelined variant behavior. |
| NoCapableFU trap vector cross-reference missing from `iq_fatal_error` | Kimi review §9.3 | LOW | Yes | Section 3.2 `iq_fatal_error` lists conditions that cause a fatal trap but does not cross-reference the NoCapableFU case (Section 2.5), where an instruction issued with `NoCapableFU` latency 1 and no FU allocated will cause a fatal error if it reaches commit. Hardware implementors need to know the trap vector/encoding for this case. | Added cross-reference note to `iq_fatal_error` description in Section 3.2 pointing to Section 2.5 NoCapableFU handling and noting that the trap vector/encoding should match the architecture's illegal-instruction trap. |

### Round 9 Review (DS, GLM, Kimi — Cross-Validation)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| F-8/H-5: Missing multi-issue select architecture parameter | DS F-8, DS H-5 | HIGH | Yes | C++ uses O(N) insertion sort in `scheduleReadyInsts()` for multi-issue selection. HW needs either iterative (mask-and-re-evaluate) or sorting-network approach with different timing characteristics. Spec had no parameter for this choice. | Added `IQ_SELECT_ARCHITECTURE` design parameter (Section 6) with timing analysis table in Section 5.3. |
| F-11: Wakeup deferral needs explicit "wakeup pending" flag | DS F-11 | HIGH | Yes | C++ has no explicit flag — it walks the consumer chain to check pending wakeups. HW needs a dedicated 1-bit field for efficient deferral detection. | Added `wakeup_pending` 1-bit field to producer table SRAM entry format (Section 5.1) and updated Section 2.4 step 2 and sizing guidance. |
| T-1: C++ tick vs. HW pipeline register semantics unclear | DS T-1, GLM T-1 | MEDIUM | Yes | C++ `tick()` boundary is not equivalent to a HW pipeline register boundary. C++ processes multiple sub-operations within one tick that in HW would span multiple pipeline stages. | Added "C++ tick vs. hardware pipeline register note" blockquote in Section 4.1. |
| I-2: Pipelined `iq_insert_ack` interaction with dispatch not documented | DS I-2 | MEDIUM | Yes | When `IQ_INSERT_ACK_PIPELINED = true`, rejected slots cause a 1-cycle dispatch bubble. This timing interaction was not documented. | Added "Pipelined acknowledgment interaction with dispatch" paragraph to `iq_insert_ack` signal description in Section 3.2. |
| H-1: Wakeup-select bypass path not considered | DS H-1, GLM H-1 | MEDIUM | Yes | Modern O3 processors implement a bypass path where producer completing in cycle N can directly feed a dependent consumer for issue in cycle N+1, skipping the full CAM-match path. Particularly beneficial for `IQ_WAKE_SELECT_CYCLES = 2`. | Added "Wakeup-select bypass" paragraph in Section 2.4 and `IQ_WAKEUP_BYPASS_ENABLE` design parameter in Section 6. |
| F-2: `pop()` LIFO semantics ambiguous | DS F-2 | MEDIUM | Yes | C++ `dep_graph.hh:109` says "Removes and returns the newest dependent" — this is LIFO by insertion order (most recently inserted consumer), not youngest by sequence number. Spec did not clarify this. | Clarified `pop()` operation in Section 2.2 dependency graph operations table. |
| F-7: `PqCompare` comparator direction counterintuitive | DS F-7 | MEDIUM | Yes | C++ `PqCompare::operator()` uses `lhs->seqNum > rhs->seqNum`, which means the priority queue returns the *smallest* (oldest) seqNum first. This is counterintuitive for `std::priority_queue` (normally max-heap). | Added note on `std::priority_queue` semantics to Section 5.2 `PqCompare` description. |
| F-1: Same-cycle writeback-dispatch regScoreboard timing constraint | DS F-1 | MEDIUM | Yes | C++ `iew.cc` processes writeback before dispatch in the same tick, so `wakeDependents()` regScoreboard writes are visible to `addToDependents()` in the same cycle. HW must ensure same-cycle visibility. | Added "Same-cycle writeback-dispatch interaction" paragraph in Section 2.3. |
| F-5: regScoreboard unreliable during warm-up | DS F-5 | MEDIUM | Yes | During pipeline warm-up (before first writeback), the IQ-internal regScoreboard has no valid data. Verification must account for this. | Added "Verification consideration" note to Section 2.3 warm-up period paragraph. |
| F-9: Barrier completion missing MemDepUnit wakeup cross-reference | DS F-9 | MEDIUM | Yes | Section 2.4 step 2 described barrier completion waking non-speculative instructions but did not reference the MemDepUnit wakeup path (`mdu_wakeup_valid`/`mdu_wakeup_seqnum`). | Updated Section 2.4 step 2 to explicitly reference MemDepUnit wakeup path. |
| F-10: RESCHEDULE entry conditions incomplete | DS F-10 | MEDIUM | Yes | C++ `inst_queue.cc` shows RESCHEDULE is entered for "partial forward / strict memory ordering" in addition to "TLB miss/fault". Spec only listed the latter. | Updated RESCHEDULE state diagram entry conditions to include "partial fwd/strict order". |
| T-2: Pipelined wakeup result description over-specified | DS T-2 | LOW | Yes | Section 4.2.2 described pipelined wakeup as "two-register" transfer, but it is a single registered transfer per pipeline stage. | Simplified Section 4.2.2 pipelined wakeup result description to "single registered transfer". |
| T-3: Non-speculative memory scheduling latency unbounded | DS T-3 | LOW | Yes | Non-speculative instruction scheduling latency depends on prior barrier completion, which is unbounded. Spec listed a fixed latency. | Added "Worst case is unbounded" note to Section 4.3 non-speculative memory scheduling latency. |
| T-4: Missing insert-to-select latency for `IQ_WAKE_SELECT_CYCLES = 2` | DS T-4 | LOW | Yes | Section 4.3 dispatch insert processing row only listed latency for `IQ_WAKE_SELECT_CYCLES = 1`. | Added insert-to-select latency for `IQ_WAKE_SELECT_CYCLES = 2` to Section 4.3. |
| F-13: Wakeup event buffer depth sizing too conservative | DS F-13 | LOW | Yes | Spec used `IQSize × MaxSrcRegs` as worst-case buffer depth, which is impractically large. A practical bound is `MaxWidth × IQ_MAX_WAKEUP_FANOUT`. | Added "Practical sizing note" to wakeup event buffer depth in Section 2.11. |
| F-14: Multi-cycle squash walk vs. concurrent commit notification | DS F-14 | LOW | Yes | During a multi-cycle squash walk, commit notifications may arrive concurrently. The interaction was not documented. | Added "Multi-cycle squash walk vs. concurrent commit notification" paragraph in Section 2.11. |
| F-15: Commit processing timing not documented | DS F-15 | LOW | Yes | Commit notification arrives via backward bus with `commitToIEWDelay` latency. The timing of commit processing in the IQ was not documented. | Added "Commit processing timing" paragraph in Section 2.10. |
| H-2: Ready-queue compaction for squashed entries | DS H-2 | LOW | Yes | When entries are squashed from the ready queue, the queue may accumulate invalid entries. HW implementations need a compaction strategy. | Added "Ready-queue compaction for squashed entries" paragraph in Section 5.2. |
| H-3: `broadcast_wakeup_pending` implementation alternative | DS H-3 | LOW | Yes | Section 5.6 listed per-entry bits and global counter as alternatives for `broadcast_wakeup_pending` but did not recommend a default. | Added "Recommended default: Per-entry bits" to Section 5.6. |
| H-7/C-1: FUCompletion AutoDelete flag and behavioral divergence | DS H-7, GLM C-1 | LOW | Yes | C++ `FUCompletion` has an `AutoDelete` flag that automatically frees the FU when the completion event fires. HW implementations may not need this (FU freed on issue or explicit release). Behavioral divergence from C++ must be documented. | Updated Section 7.8 to document FUCompletion AutoDelete flag and added verification note about behavioral divergence. |
| I-7: `bc_free_iq_entries` update timing | DS I-7 | LOW | Yes | The backward bus signal `bc_free_iq_entries` reflects the count at the end of the previous cycle, not the current cycle. This timing was not documented. | Added update timing note to `bc_free_iq_entries` in Section 3.6. |
| I-8: `iq_can_issue` timing advantage | DS I-8 | LOW | Yes | The `iq_can_issue` signal is available early in the cycle (before select) because it reflects the previous cycle's issue count. This timing advantage was not documented. | Added "Timing advantage" note to `iq_can_issue` signal in Section 3.2. |
| Kimi §9.1: Free-list initialization order is optional optimization | Kimi §9.1 | LOW | Yes | Spec stated free-list initialization order "should match" program order, but C++ does not guarantee this. It is an optional optimization for power/performance, not a correctness requirement. | Added "optional optimization for power/performance" qualifier to free-list initialization order in Section 2.2. |
| Kimi §9.1: Merge arbiter deduplication for PartitionedByIQBank | Kimi §9.1 | LOW | Yes | When `IQ_CAM_PARTITION = PartitionedByIQBank`, multiple banks may independently wake the same instruction. The merge arbiter must deduplicate. | Added merge arbiter deduplication note in Section 2.4. |

### Round 10 Review (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Summary | Change |
|-------|--------|----------|-----------|---------|--------|
| Same-cycle writeback-dispatch regScoreboard for `IQ_WAKE_SELECT_CYCLES = 2` | GLM Major #3 | HIGH | Yes | When wakeup and select are pipelined across two cycles, writeback and dispatch may be in different pipeline phases. The spec's same-cycle writeback-dispatch regScoreboard visibility requirement (added in Round 9) only addressed the `IQ_WAKE_SELECT_CYCLES = 1` case. C++ `iew.cc:1455-1463` processes writeback before dispatch in the same tick, but with pipelined mode they occupy different pipeline stages. | Added "Interaction with `IQ_WAKE_SELECT_CYCLES = 2`" paragraph in Section 2.3 explaining regScoreboard visibility requirements for both dispatch-in-writeback-cycle and dispatch-in-select-cycle configurations. |
| Commit notification buffer depth unspecified | DS C1 | CRITICAL | Yes | During a multi-cycle squash walk, commit notifications must be deferred. The spec mentioned deferral but did not specify the required buffer depth. Without a bound, hardware cannot size the buffer. | Added "Commit notification buffer during multi-cycle squash" paragraph in Section 2.11 specifying depth = `commitWidth × SquashLatency` with typical config example (64 entries) and buffer sharing opportunity with wakeup event buffer. |
| Wakeup event buffer sizing lacks area-correctness trade-off | DS C2 | CRITICAL | Yes | The practical sizing note (added in Round 9) documented a reduced bound but did not frame the sizing as a design decision with a fallback mechanism. Hardware teams need guidance on what happens if a smaller buffer overflows. | Added "Design decision — area vs. correctness trade-off" paragraph in Section 2.11 documenting the recovery scan fallback mechanism for smaller buffers and recommending practical bound with recovery scan. |
| `memDeps == 0` fast path not considered | DS H3 | HIGH | Yes | C++ `memDepUnit.regsReady()` directly calls `iqPtr->addReadyMemInst()` when `memDeps == 0` (mem_dep_unit.cc:603-612), achieving 0-cycle latency for memory instructions with no memory dependencies. The push/wakeup model (Section 7.1) adds 1 cycle of latency for all memory instructions. This represents a measurable IPC impact for memory-bound workloads. | Added "Design consideration — `memDeps == 0` fast path" paragraph in Section 2.1.4 explaining the optimization, C++ behavior, and hardware implementation approach. Added `IQ_MEMDEPS_ZERO_FAST_PATH` design parameter in Section 6. |
| Producer table SRAM port parameters missing | DS H4 | HIGH | Yes | Section 2.2 documented the port analysis for the producer table but did not provide formal design parameters for read/write port counts. Hardware implementations need configurable parameters to trade off area vs. throughput. | Added `IQ_PRODUCER_TABLE_READ_PORTS` and `IQ_PRODUCER_TABLE_WRITE_PORTS` design parameters in Section 6 with default value 1 (TDM) and guidance for multi-port configurations. |
| Reschedule vs. Replay distinction buried | GLM Minor #4 | MEDIUM | Yes | The "Reschedule vs. Replay distinction" paragraph was placed after the "Key observations" in Section 2.8, making it easy to miss. This distinction is critical for understanding the memory replay architecture. | Moved "Reschedule vs. Replay distinction" paragraph to immediately after the state description table in Section 2.8, before "Key observations", for better prominence. |
| Cross-reference from regScoreboard squash to multi-cycle squash | DS L1 | LOW | Yes | Section 2.3 concluded that regScoreboard is implicitly corrected during squash, but did not reference Section 2.11 where the multi-cycle squash interaction with regScoreboard is detailed. | Added cross-reference at end of Section 2.3 regScoreboard squash conclusion: "For the multi-cycle squash interaction with regScoreboard, see Section 2.11." |

**Issues validated but not changed (already resolved or out of scope):**

| Issue | Source | Reason |
|-------|--------|--------|
| Memory replay list lazy squash cleanup | DS C3 | Already documented as design requirement in Section 2.11 and Section 7.9 (added in Round 7/8). |
| Top-level spec updates (mdu_squash_done, mdu_drain_done, "write-through shadow" terminology) | GLM, Kimi | Out of scope for IQ block spec update — these are top-level spec or cross-block changes. |
| Quantitative timing/power analysis for wakeup-select | Kimi | Implementation-dependent; spec's parameterized approach with `IQ_WAKE_SELECT_CYCLES` and `IQ_SELECT_ARCHITECTURE` is appropriate. |
| Workload-specific consumer pool sizing | Kimi | Noted as design trade-off but no benchmark data available to establish sizing guidance. |
