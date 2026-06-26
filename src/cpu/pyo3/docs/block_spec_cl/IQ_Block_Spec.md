# IQ Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/dep_graph.hh`

---

## 1. Overview

The **IQ (Instruction Queue)** is the scheduling engine of the O3 out-of-order core. It sits between Dispatch (within IEW) and Execute. Every renamed instruction enters the IQ, which tracks register and memory dependencies, wakes consumers when producers complete, selects the oldest ready instructions per op-class subject to functional-unit availability, and issues them to Execute.

This is a **CL (cycle-level) PyMTL3 model** specification. The model is cycle-accurate but uses Python-level data structures (deques, dicts) for state. It is structured to be **hardware-implementation friendly**: the dependency graph maps to a producer SRAM + consumer CAM/linked-list; ready queues map to age-ordered priority encoders; select maps to a global age arbiter.

**Recommended timing model (stated up front for clarity):** a **registered-select** model. Wakeup events (writeback producer completion, MemDepUnit memory-deps-resolved) and dispatch inserts arrive via `CalleeIfcCL` methods, which buffer into `pending_*` (Layer 1). The `@update_ff` block (Layer 5) commits these to `state_*` at the clock edge: it walks the dependency graph consumer chains to set `src_ready[]` bits, updates the IQ-internal `regScoreboard`, and inserts now-ready instructions into the per-op-class ready queues. The `@update_once` block (Layers 2–4) runs **combinationally on the committed `state_*`** the next cycle: it scans the ready queues, arbitrates by global age, requests an FU from the FUPool via `CallerIfcCL`, and issues selected instructions to Execute via `CallerIfcCL`. **All interface calls to Execute/FUPool go from `@update_once`**; no interface calls inside `@update_ff`. Net latency: producer writeback in cycle N → consumer ready bit committed at end of N → consumer select-eligible in cycle N+1 → issue to Execute visible in N+2 (Execute consumes the issued bundle from a 1-cycle register).

> **SVE pinned registers (out of scope):** This CL model targets RISC-V (see `O3_Execution_Spec.md` §4). ARM SVE pinned-register multi-write semantics (`decrNumPinnedWritesToComplete`, `setPinnedRegsWritten`, C++ `inst_queue.cc:1126-1135`) are **out of scope**. If SVE support is added later, a `pinned_writes_remaining: log2(MaxPinnedWrites+1)` field per dest reg and the decrement/skip-wake logic must be added to `wakeDependents` (§4.3) and `addToProducers` (§4.2).

---

## 2. Interfaces and Signals

All inter-block interfaces are **method-based CL interfaces** (`CalleeIfcCL` = receives calls; `CallerIfcCL` = makes calls). Internal request/response widths are symbolic. The IQ has one `MemDepUnit` sub-component per thread, instantiated and connected internally.

### 2.1 IEW Dispatch → IQ (CalleeIfcCL, dispatch-cycle)

Dispatch calls these methods to insert renamed instructions. Up to `MaxWidth` instructions per cycle; each insert is a separate call. Methods buffer into `pending_insert_*` (Layer 1), committed by `@update_ff`.

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `insert` | `inst: DynInst, src_ready[]: bool[MaxSrcRegs]` | Normal insert (qualifier `00`). `src_ready[]` is the Rename-time readiness snapshot. |
| `insertNonSpec` | `inst: DynInst` | Non-speculative insert (qualifier `01`). Skips dep registration; waits for Commit release. |
| `insertBarrier` | `inst: DynInst` | Barrier insert (qualifier `10`). Non-spec + `memDepUnit[tid].insertBarrier(inst)`. |
| `recordProducer` | `inst: DynInst` | Register dest-reg producer entries for an instruction that bypasses IQ scheduling (e.g. NOP-with-dest). Calls only `addToProducers`; skips `addToDependents`/`addIfReady`. Matches C++ `recordProducer` (`inst_queue.hh:306`); called by IEW at `iew.cc:1058`. |
| `insert.rdy()` | — | Per-slot rdy guard: `count[tid] < maxEntries[tid]` AND `IQ has free entries`. |

> The 2-bit qualifier is encoded in the *choice of method* (no separate qualifier arg). `11` (reserved) is a fatal error and never called by a correct Dispatch.

> **Partial accept / per-slot ack (Issue 20):** Each dispatch slot is acknowledged independently: `insert_ack[slot] = insert.rdy()` per-slot. A cycle may accept a subset of `MaxWidth` slots (partial accept); unacknowledged slots are replayed by Dispatch next cycle. The IQ processes acknowledged slots in program order (slot 0 → MaxWidth-1) in `@update_ff`. `recordProducer` is not bound to the qualifier scheme — it is a separate method invoked by IEW on the NOP/bypass path (parent spec §3.1), not by Dispatch.

### 2.2 Writeback → IQ (CalleeIfcCL, writeback-cycle)

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `wakeDependents` | `completed_inst: DynInst` | Producer completed. Walk dep graph for each dest reg, mark consumers' `src_ready[]`, enqueue newly-ready into ready queues. |
| `wakeDependents.rdy()` | — | Always `True` (the IQ always accepts wakeups). |

Up to `MaxWidth` producers may complete per cycle → up to `MaxWidth` `wakeDependents` calls per cycle, buffered into `pending_wake[]`.

### 2.3 MemDepUnit → IQ (CalleeIfcCL, next-cycle after MDU event)

The MemDepUnit pushes memory-dependency-resolved wakeups. Up to `MDU_WakeupWidth` per cycle.

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `mdu_wakeup` | `seqnum: SeqNumWidth` | Memory deps for this instruction are resolved. Sets `mem_deps_ready` bit; if `src_ready[]` all set, enqueues into ready queue. |
| `mdu_wakeup.rdy()` | — | Always `True`. |

### 2.4 IQ → Execute (CallerIfcCL, issue-cycle)

Issued instructions are pushed to Execute through a 1-cycle registered bundle (the IQ writes the bundle in cycle N via `@update_once`; Execute consumes it in cycle N+1).

| Method (CallerIfcCL) | Args | Description |
|----------------------|------|-------------|
| `issue_req` | `valid[MaxWidth]: bool, insts[MaxWidth]: DynInst, size: log2(MaxWidth+1)` | Issue up to `IssueWidth` instructions this cycle. Each `inst` carries its allocated `fu_idx`. |
| `issue_req.rdy()` | — | Execute-side flow control (typically `True`; Execute accepts full issue width). |

### 2.5 IQ → FUPool (CallerIfcCL, issue-cycle, combinational)

FU allocation is **combinational and same-cycle**: the IQ requests an FU during select, the FUPool responds with `fu_idx`/`busy`/`no_capable`/`op_latency`/`pipelined`, and the IQ uses the response in the same `@update_once` block to decide issue and to enqueue `freeUnitNextCycle` if pipelined.

| Method (CallerIfcCL) | Args / Returns | Description |
|----------------------|----------------|-------------|
| `getUnit` | `op_class: OpClassWidth` → `{fu_idx, busy, no_capable, op_latency, pipelined}` | Allocate an FU for `op_class`. |
| `freeUnitNextCycle` | `fu_idx: FUIdxWidth` | Free a pipelined FU at end of cycle (deferred-free invariant). |
| `fuSquash` | `seqnum: SeqNumWidth` | Full-pipeline-flush only: free all FUs whose `completionSeqNum > seqnum`. Per-thread SMT squash must NOT call this (let completions fire and ignore). |

> **FU-free ownership (C3, ADR-adjacent):** The FUPool **self-clears** `unitBusy` for non-pipelined FUs on completion; the IQ does **not** call any FU-free method on the completion path. The `free_fu` bit in `fu_complete` (§2.6) is informational only. This deviates from gem5 C++ (`inst_queue.cc:833-836` where the IQ calls `freeUnitNextCycle`) — a deliberate CL/HW adaptation that keeps the busy-bit lifecycle inside the FUPool. `freeUnitNextCycle` is still called by the IQ for **pipelined** FUs at issue (§4.4).
>
> **`fuSquash` positive description (Issue 26):** `fuSquash` is called by IEW **only on a full-CPU flush** (all threads). Per-thread SMT squash does **not** call `fuSquash`; instead, in-flight FU completions fire normally and the IQ discards completions for squashed instructions via the `inst.squashed` check in `up_apply_completions` (§4.5) — matching gem5 C++ `isSquashedInIQ()` behavior.

### 2.6 FUPool → IQ (CalleeIfcCL, completion-cycle)

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `fu_complete` | `fu_idx: FUIdxWidth, seqnum: SeqNumWidth, free_fu: bool` | Multi-cycle FU operation completed. `free_fu=1` ⇒ non-pipelined, FUPool freed it; `free_fu=0` ⇒ pipelined, already freed at issue. IQ decrements `wbOutstanding` and forwards `inst` to Writeback. |
| `fu_complete.rdy()` | — | Always `True`. |

### 2.7 Commit → IQ (CalleeIfcCL, commit-cycle, delayed by `commitToIEWDelay`)

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `commit` | `seqnum: SeqNumWidth, tid: ThreadIdWidth` | Free `instList[tid]` entries with `seqNum ≤ seqnum`. |
| `scheduleNonSpec` | `seqnum: SeqNumWidth, tid: ThreadIdWidth` | Release the non-speculative instruction at `seqnum`: set `can_issue`, evaluate readiness, enqueue or notify MemDepUnit. |
| `violation` | `store: DynInst, load: DynInst` | Forward to `memDepUnit[tid].violation()` to train StoreSet predictor. |

### 2.8 Backward Bus → IQ (combinational / delayed)

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_iew_squash[tid]` | MaxThreads | Commit | Squash thread; trigger `doSquash(tid)`. Delayed by `commitToIEWDelay`. |
| `bc_done_seqnum[tid]` | SeqNumWidth | Commit | Squash point seqnum. |
| `bc_serialize_after_active[tid]` | MaxThreads | Commit | Hold younger instructions of `tid` from issuing (gate `can_issue` in select). |

### 2.9 IQ → Backward Bus (registered)

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) × MaxThreads | Per-thread free entry count (for Rename throttling / SMT policy). |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) × MaxThreads | Per-thread used entry count (for Commit SMT policy). |
| `iq_free_entries` | log2(IQSize+1) | Global free count, same-cycle wire to IEW Dispatch. |
| `iq_has_ready` | 1 | `listOrder` non-empty (ready-queue occupancy; not gated by serialize/broadcast). |
| `iq_fatal_error` | 1 | Asserted on double-produce / consumer-pool exhaustion / qualifier `11`. Latched; cleared only on reset. [Issue 19] |

### 2.10 IQ ↔ Scoreboard (dispatch-time only)

| Signal | Width | Description |
|--------|-------|-------------|
| `iqii_src_ready[MaxSrcRegs]` | MaxSrcRegs | Per-source initial readiness from Rename, carried in the `inst` bundle. Used by `addToDependents` to gate the `regScoreboard` lookup. |

> The IQ does **not** query the main Scoreboard on the scheduling critical path. Initial readiness comes from Rename via `iqii_src_ready[]`; subsequent readiness changes are tracked by the IQ-internal `regScoreboard` (Section 3.2). See O3_Execution_Spec §2.7 and §5.7.

---

## 3. Internal Data Structures

All `state_*` variables are committed by `@update_ff` and read by `@update_once` and `CalleeIfcCL` `rdy()` guards. `pending_*` variables are written by `CalleeIfcCL` methods (Layer 1) or `@update_once` (Layer 4) and consumed by `@update_ff` (Layer 5) or `@update_once` (Layer 4).

### 3.1 Dependency Graph (per-physical-register consumer linked list)

```
state_dependGraph[NumPhysRegs]:     # head array, SRAM-indexed by phys reg flat index
  .producer_valid   : 1
  .producer_seqnum  : SeqNumWidth
  .consumer_head    : log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE)  # ptr into consumer pool
  .wakeup_pending   : 1                                  # set when wakeup deferred (fanout > IQ_MAX_WAKEUP_FANOUT)

state_consumerPool[IQ_DEP_GRAPH_CONSUMER_POOL_SIZE]:
  .valid            : 1
  .consumer_seqnum  : SeqNumWidth
  .consumer_iq_idx  : log2(IQSize)                       # back-pointer to IQ entry
  .src_idx          : log2(MaxSrcRegs)                   # which source register
  .next             : log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE)
state_consumerFreeList : LIFO stack of pool indices
```

Operations (all applied in `@update_ff`): `setInst(idx, inst)` at `addToProducers`; `clearInst(idx)` at `wakeDependents` after chain drained (or at squash); `insert(idx, consumer)` at `addToDependents`; `pop(idx)` at `wakeDependents`; `remove(idx, inst)` at squash. `remove` walks the consumer chain for `idx`, splices out node(s) matching `inst.seqNum`, sets `state_consumerPool[node].valid = 0`, and pushes `node` to `state_consumerFreeList` — `consumer_iq_idx` back-pointers are invalidated (C++ `dependGraph.remove` semantics). **Double-produce invariant**: `addToProducers` asserts `producer_valid == 0`; violation → `iq_fatal_error`.

### 3.2 IQ-Internal regScoreboard (shadow)

```
state_regScoreboard[NumPhysRegs] : 1   # 0 = busy, 1 = ready
```

Initialized to `0` (all busy) at reset. Set `0` at `addToProducers`; set `1` at `wakeDependents` after the consumer chain is fully drained. **No explicit squash rollback** — stale `0` entries for squashed producers are unreachable after Rename remaps the architected register, and are overwritten when the phys reg is re-allocated (see O3_Execution_Spec §2.7 and gem5 IQ spec §2.3). The `iqii_src_ready[]` bits from Rename are authoritative during warm-up; `regScoreboard` converges as producers complete.

### 3.3 Per-Op-Class Ready Queues

```
state_readyInsts[Num_OpClasses] : deque<DynInstPtr>     # age-ordered (oldest front), min seqNum
state_listOrder : sorted list of {op_class, oldest_seqnum}  # global age across op-classes
state_queueOnList[Num_OpClasses] : 1
```

In HW: each `readyInsts[op_class]` is an age-ordered CAM with a min-comparator tree (depth `log2(IQSize)`). `listOrder` is a global comparator tree across valid op-class heads (depth `log2(Num_OpClasses)`); iterative mask-and-re-evaluate for `IssueWidth ≤ 4`, sorting network for `IssueWidth > 4`.

### 3.4 Non-Speculative Tracking Map

```
state_nonSpecInsts : dict<SeqNumWidth → DynInstPtr>     # HW: small CAM indexed by seqnum
```

Inserted at `insertNonSpec`/`insertBarrier`; removed at `scheduleNonSpec` or squash.

### 3.5 Per-Entry State

Each IQ entry (`state_iq_entry[IQSize]`) holds:

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied |
| `seqNum` | SeqNumWidth | Global sequence number (age key) |
| `tid` | ThreadIdWidth | Thread ID |
| `op_class` | OpClassWidth | Operation class (FU select key) |
| `phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth × MaxSrcRegs | Source physical registers |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth × MaxDestRegs | Destination physical registers |
| `src_ready[MaxSrcRegs]` | MaxSrcRegs | Per-source ready bit (set by `wakeDependents`/initial) |
| `is_mem_ref` / `is_load` / `is_store` | 1 each | Memory type |
| `is_non_spec` / `is_barrier` | 1 each | Scheduling type |
| `mem_deps_ready` | 1 | Set by `mdu_wakeup`; checked by select for mem insts |
| `can_issue` | 1 | Eligible for select (set at insert for normal; at `scheduleNonSpec` for non-spec) |
| `issued` / `executed` / `can_commit` / `squashed` | 1 each | Lifecycle flags |
| `inIQ` | 1 | Entry is in the IQ (cleared at issue for non-mem; at completion for mem). Drives squash Path A/B vs issued-path routing (C++ `clearInIQ`, `dyn_inst.hh:810`). [Issue 17] |
| `fu_idx` | FUIdxWidth | Allocated FU (after issue) |
| `broadcast_wakeup_pending[MaxSrcRegs]` | MaxSrcRegs | Set when consumer pool overflowed for that src; gates issue (rare) |

> **`wb_outstanding` is global only (Issue 25):** the per-entry `wb_outstanding` field has been removed — it was unused (C++ has only the global `wbOutstanding`, `inst_queue.hh:517`). The global `state_wbOutstanding` (§3.8) is the sole counter.
>
> **`broadcast_wakeup_pending` scan cost (Issue 22):** the overflow scan is a parallel compare over `IQSize × MaxSrcRegs` bits. Area cost ≈ `IQSize × MaxSrcRegs` comparators; feasible for `IQSize ≤ 128`. For larger IQs, set `IQ_BROADCAST_WAKEUP_SCAN_CYCLES > 1` (multi-cycle sequential scan) or increase `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` to make overflow rare.

### 3.6 Memory Replay Lists (per-thread)

```
state_instList[tid]           : doubly-linked list per thread, stored as per-IQ-entry
                                pointers (NOT a deque — deque cannot O(1)-erase arbitrarily
                                nor walk tail→head in HW; C++ uses std::list, inst_queue.hh):
  state_iq_entry[iq_idx].prev : log2(IQSize)   # INVALID if head
  state_iq_entry[iq_idx].next : log2(IQSize)   # INVALID if tail
  state_instListHead[tid]     : log2(IQSize)
  state_instListTail[tid]     : log2(IQSize)
state_deferredMemInsts        : deque<DynInstPtr>     # awaiting TLB translation
state_blockedMemInsts         : deque<DynInstPtr>     # cache-blocked
state_retryMemInsts           : deque<DynInstPtr>     # ready to retry
state_instsToExecute          : deque<DynInstPtr>     # issued, pending Execute
```

> **`state_instList` HW realization (Issue 11):** commit walks head→tail (`popleft` = advance `state_instListHead`); squash walks tail→head (`erase` = splice `prev`/`next`). O(1) arbitrary erase. A circular buffer with deferred-erase (squash marks entries invalid; commit reclaims) is a lower-area alternative. The replay lists (`deferred`/`blocked`/`retry`/`instsToExecute`) are FIFO and remain deques.

### 3.7 Seqnum CAM (lookup structures)

```
state_seqnum_cam[SeqNumWidth → log2(IQSize)]   # CAM, valid bit per entry
```

> **Seqnum→iq_idx lookup (Issue 10):** allocated at `insert` (bind `seqNum → iq_idx`), cleared at `commit`/`squash`. This is the HW realization of `lookup_iq_idx_by_seqnum` (§4.3 MDU-wakeup path) and `lookup_inst_by_seqnum` (§4.5 FU-completion path). gem5 C++ avoids this CAM by carrying `DynInstPtr` directly in the MDU `memDepHash` and the `FUCompletion` event; the CL spec's seqnum-keyed interfaces (`mdu_wakeup(seqnum)`, `fu_complete(seqnum)`) introduced the lookup. **Lower-area alternative:** widen `fu_complete` to carry `iq_idx` (latched at FU allocation as `completionIqIdx`), eliminating the completion-path CAM; the MDU-wakeup path can use the consumer-pool `consumer_iq_idx` back-pointer where the dep edge exists. The chosen realization must be stated explicitly at model-construction time.

### 3.8 Global Counters / Status

| Variable | Width | Description |
|----------|-------|-------------|
| `state_freeEntries` | log2(IQSize+1) | Global free entry count |
| `state_count[tid]` | log2(IQSize+1) × MaxThreads | Per-thread used count |
| `state_maxEntries[tid]` | log2(IQSize+1) × MaxThreads | Per-thread cap (SMT policy) |
| `state_wbOutstanding` | log2(IQSize+1) | Multi-cycle FU ops in flight (drain detection) |
| `state_squashInProg[tid]` | MaxThreads | Multi-cycle squash walk active |
| `state_squashedSeqNum[tid]` | SeqNumWidth × MaxThreads | Current squash point |

### 3.9 MemDepUnit Sub-Components

One `MemDepUnitCL` instance per thread, instantiated and connected internally by the IQ. The IQ routes memory-instruction dispatch, completion, and violation events to the correct `memDepUnit[tid]`. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md). The IQ exposes the MemDepUnit's `mdu_wakeup` output to its own `mdu_wakeup` CalleeIfcCL (Section 2.3).

---

## 4. Functionalities

### 4.1 Dispatch Insert (normal / non-spec / barrier)

Callee methods (Layer 1) buffer into `pending_insert[]` (a fixed array of `MaxWidth` slots). `@update_ff` (Layer 5) processes each pending insert in program order.

```
# Layer 1: CalleeIfcCL method (combinational, called by Dispatch)
def insert(inst, src_ready[]):
    if not insert.rdy(): return            # count[tid] < maxEntries[tid] and freeEntries > 0
    slot = alloc_pending_slot()
    pending_insert[slot] = {inst, src_ready, qualifier=00}
    pending_insert_valid[slot] = True
    insert_ack[slot] = True                # combinational ack to Dispatch
# insertNonSpec / insertBarrier analogous (qualifier 01 / 10)

# Layer 5: @update_ff commits inserts to state_*
def up_commit_inserts():
    if reset: clear all state_iq_entry[].valid, state_freeEntries = IQSize, ...
    for slot in 0..MaxWidth-1 in program order:
        if not pending_insert_valid[slot]: continue
        e = pending_insert[slot]
        iq_idx = alloc_iq_entry()                       # from IQ free list
        state_iq_entry[iq_idx] = {valid=1, seqNum=e.inst.seqNum, tid=e.inst.tid,
                                  op_class=e.inst.opClass, ...,
                                  src_ready[] = e.src_ready[],    # initial from Rename
                                  can_issue = (e.qualifier == 00),
                                  mem_deps_ready = !e.inst.isMemRef,  # non-mem don't need MDU
                                  ...}
        state_count[e.inst.tid] += 1
        state_freeEntries -= 1

        if e.qualifier == 00:        # Normal
            addToDependents(iq_idx, e.inst, e.src_ready[])
            addToProducers(iq_idx, e.inst)
            if e.inst.isMemRef:
                memDepUnit[e.inst.tid].insert(e.inst)        # CallerIfcCL to MDU sub-comp
                # MDU will push mdu_wakeup when mem deps resolve
            else:
                addIfReady(iq_idx)   # if all src_ready[] set, push to readyInsts[op_class]
        elif e.qualifier == 01:      # Non-speculative
            state_nonSpecInsts[e.inst.seqNum] = e.inst
            addToProducers(iq_idx, e.inst)                   # still register dest regs
            # skip addToDependents, skip addIfReady — wait for scheduleNonSpec
            if e.inst.isMemRef:
                memDepUnit[e.inst.tid].insertNonSpec(e.inst)
        elif e.qualifier == 10:      # Barrier
            memDepUnit[e.inst.tid].insertBarrier(e.inst)     # MUST be first
            state_nonSpecInsts[e.inst.seqNum] = e.inst
            addToProducers(iq_idx, e.inst)
            # skip addToDependents, skip addIfReady
        pending_insert_valid[slot] = False    # Layer 5 clears (it's the consumer)
```

> **`recordProducer` path (Issue 8):** IEW calls `recordProducer(inst)` for instructions that bypass IQ scheduling but still produce a destination register (e.g. NOP-with-dest, per parent spec §3.1 NOP path; C++ `iew.cc:1058`). The method calls only `addToProducers` — no IQ entry is allocated, no `addToDependents`/`addIfReady`. This prevents consumer deadlock for dest regs of bypassed instructions. For canonical RISC-V `nop`/`c.nop` (no dest regs) `recordProducer` is a no-op.

### 4.2 Dependency Registration

```
addToDependents(iq_idx, inst, src_ready[]):
    for i in 0..inst.numSrcRegs-1:
        if inst.phys_src_reg[i].isAlwaysReady: continue  # fixed-mapping reg, no producer lifecycle (C++ 1473)
        if src_ready[i]: continue                        # Rename said ready; skip
        if state_regScoreboard[inst.phys_src_reg[i]]:    # producer already wrote back
            state_iq_entry[iq_idx].src_ready[i] = 1
            continue
        # producer still in flight: register as consumer
        if consumerPoolHasFree():
            node = state_consumerFreeList.pop()
            state_consumerPool[node] = {valid=1, consumer_seqnum=inst.seqNum,
                                        consumer_iq_idx=iq_idx, src_idx=i,
                                        next=state_dependGraph[phys_src_reg[i]].consumer_head}
            state_dependGraph[phys_src_reg[i]].consumer_head = node
        else:
            # overflow fallback: force-set src_ready, set broadcast_wakeup_pending
            state_iq_entry[iq_idx].src_ready[i] = 1
            state_iq_entry[iq_idx].broadcast_wakeup_pending[i] = 1

addToProducers(iq_idx, inst):
    for d in 0..inst.numDestRegs-1:
        preg = inst.phys_dest_reg[d]
        if preg.isAlwaysReady: continue                  # fixed-mapping reg (C++ 1517)
        assert not state_dependGraph[preg].producer_valid      # double-produce → fatal
        state_dependGraph[preg].producer_valid = 1
        state_dependGraph[preg].producer_seqnum = inst.seqNum
        state_dependGraph[preg].consumer_head = INVALID
        state_dependGraph[preg].wakeup_pending = 0
        state_regScoreboard[preg] = 0                          # mark busy
```

### 4.3 Wakeup (register + memory)

Producer-completion wakeups are buffered via `wakeDependents` CalleeIfcCL (Layer 1) into `pending_wake[]`. MDU wakeups via `mdu_wakeup` CalleeIfcCL into `pending_mdu_wake[]`. Both are applied in `@update_ff` (Layer 5).

```
# Layer 5: @update_ff applies pending wakeups to state_*
def up_apply_wakeups():
    # --- Resume deferred wakeups from prior cycles (CL-only; gem5 has no fanout cap) ---
    # When a prior cycle's drain hit IQ_MAX_WAKEUP_FANOUT, wakeup_pending was left set
    # and the consumer chain is still non-empty. Resume draining here BEFORE consuming
    # pending_wake[], otherwise the unconsumed tail deadlocks. wakeup_pending is only
    # set when producer_valid == 1 (producer genuinely complete, chain being drained).
    # Squash (§4.9) clears producer_valid and wakeup_pending together, so a squashed
    # producer is never resumed.
    for preg in 0..NumPhysRegs-1:
        if not state_dependGraph[preg].wakeup_pending: continue
        drained = 0
        while state_dependGraph[preg].consumer_head != INVALID and drained < IQ_MAX_WAKEUP_FANOUT:
            node = state_dependGraph[preg].consumer_head
            cq_idx = state_consumerPool[node].consumer_iq_idx
            src_i  = state_consumerPool[node].src_idx
            state_iq_entry[cq_idx].src_ready[src_i] = 1
            state_dependGraph[preg].consumer_head = state_consumerPool[node].next
            state_consumerPool[node].valid = 0
            state_consumerFreeList.push(node)
            addIfReady(cq_idx)
            drained += 1
        if state_dependGraph[preg].consumer_head == INVALID:
            state_dependGraph[preg].producer_valid = 0
            state_dependGraph[preg].wakeup_pending = 0
            state_regScoreboard[preg] = 1       # mark ready
        # else: still deferred; resume continues next cycle
    # --- Register-dependency wakeups (from Writeback) ---
    for w in 0..MaxWidth-1:
        if not pending_wake_valid[w]: continue
        inst = pending_wake[w]
        if inst.isMemRef:
            memDepUnit[inst.tid].completeInst(inst)    # notify MDU (C++ 1097-1099)
            inst.inIQ = 0; inst.memOpDone = 1           # clearInIQ/memOpDone (C++ 1103-1104)
        elif inst.isReadBarrier or inst.isWriteBarrier:
            memDepUnit[inst.tid].completeInst(inst)     # barrier releases mem insts (C++ 1106-1108)
        for d in 0..inst.numDestRegs-1:
            preg = inst.phys_dest_reg[d]
            if inst.destIsAlwaysReady[d]: continue
            # drain consumer chain up to IQ_MAX_WAKEUP_FANOUT per cycle
            drained = 0
            while state_dependGraph[preg].consumer_head != INVALID and drained < IQ_MAX_WAKEUP_FANOUT:
                node = state_dependGraph[preg].consumer_head
                cq_idx = state_consumerPool[node].consumer_iq_idx
                src_i  = state_consumerPool[node].src_idx
                state_iq_entry[cq_idx].src_ready[src_i] = 1
                # free node
                state_dependGraph[preg].consumer_head = state_consumerPool[node].next
                state_consumerPool[node].valid = 0
                state_consumerFreeList.push(node)
                addIfReady(cq_idx)                  # enqueue if all src_ready and can_issue
                drained += 1
            if state_dependGraph[preg].consumer_head == INVALID:
                state_dependGraph[preg].producer_valid = 0
                state_dependGraph[preg].wakeup_pending = 0
                state_regScoreboard[preg] = 1       # mark ready
            else:
                state_dependGraph[preg].wakeup_pending = 1   # defer; resume next cycle
        # broadcast-wakeup scan for overflow entries (rare; gated by OR of pending flags)
        # [Issue 24] broadcast_wakeup_pending is the per-entry MaxSrcRegs bit-vector;
        # `any(...)` is an OR-reduction over MaxSrcRegs bits, scoped to state_iq_entry[iq_idx].
        if any state_iq_entry[*].broadcast_wakeup_pending set:
            for iq_idx in 0..IQSize-1:
                if any state_iq_entry[iq_idx].broadcast_wakeup_pending:
                    for i in 0..MaxSrcRegs-1:
                        if state_iq_entry[iq_idx].broadcast_wakeup_pending[i] \
                           and state_regScoreboard[state_iq_entry[iq_idx].phys_src_reg[i]]:
                            state_iq_entry[iq_idx].broadcast_wakeup_pending[i] = 0
                    addIfReady(iq_idx)
        pending_wake_valid[w] = False

    # --- Memory-dependency wakeups (from MemDepUnit, arrived this cycle) ---
    for m in 0..MDU_WakeupWidth-1:
        if not pending_mdu_wake_valid[m]: continue
        sn = pending_mdu_wake_seqnum[m]
        iq_idx = lookup_iq_idx_by_seqnum(sn)
        state_iq_entry[iq_idx].mem_deps_ready = 1
        addReadyMemInst(iq_idx)                    # push to readyInsts[op_class]
        pending_mdu_wake_valid[m] = False
```

`addIfReady(iq_idx)`:
```
e = state_iq_entry[iq_idx]
if not e.can_issue or e.squashed: return
if e.is_mem_ref:
    # [Issue 16] Route mem-inst readiness through the MDU so it controls the final
    # enqueue (matches C++ inst_queue.cc:1543-1552). The MDU pushes mdu_wakeup when
    # memDeps==0 && regsReady, which routes through addReadyMemInst (below).
    memDepUnit[e.tid].regsReady(e.inst)
    return
if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):
    state_readyInsts[e.op_class].push_oldest(e)
    update_listOrder(e.op_class, e.seqNum)
```

### 4.4 Select (age-based arbitration per op-class)

Select runs **combinationally** in `@update_once` (Layer 4) on the committed `state_*`. It iterates the global age-ordered `listOrder`, peeks the globally-oldest ready instruction, requests an FU from the FUPool, and — if FU is available — pushes the issue bundle to Execute and **buffers the issue decision into `pending_issue[]`** for state mutation. **No `state_*` mutation happens in `@update_once`**; only `pending_*` writes and `CallerIfcCL` calls. Issue width bounds the loop.

```
# Layer 4: @update_once — select+issue (combinational, reads state_*, writes pending_issue[])
def up_select_issue():
    if any state_squashInProg: return              # stall select during multi-cycle squash
    issued_count = 0
    issued_insts = []                              # bundle to send to Execute (CallerIfcCL)
    pending_issue_count = 0
    for op_class, oldest_sn in state_listOrder (oldest-first):
        if issued_count >= IssueWidth: break
        if state_readyInsts[op_class].empty: continue
        inst = state_readyInsts[op_class].peek_oldest()
        if inst.squashed:                          # lazy cleanup — buffer pop, no issue
            pending_issue[pending_issue_count] = {kind: POP_SQUASHED, op_class}
            pending_issue_count += 1
            continue
        if bc_serialize_after_active[inst.tid]: continue   # serialization gate
        # FU allocation (combinational CallerIfcCL to FUPool)
        if inst.op_class == No_OpClass:
            fu_idx = -1; op_latency = 1; pipelined = False      # NoNeedFU
        else:
            resp = s.fu_pool.getUnit(inst.op_class)             # CallerIfcCL, same-cycle
            if resp.no_capable:
                fu_idx = -1; op_latency = 1; pipelined = False  # spec issue; fatal if commits
            elif resp.busy:
                continue                                          # NoFreeFU; try next op-class
            else:
                fu_idx = resp.fu_idx; op_latency = resp.op_latency; pipelined = resp.pipelined
        # Buffer issue decision (state mutation deferred to @update_ff)
        pending_issue[pending_issue_count] = {
            kind: ISSUE, inst, op_class, fu_idx, op_latency, pipelined}
        pending_issue_count += 1
        issued_insts.append(inst)                  # bundle for Execute (same payload)
        issued_count += 1
        # CallerIfcCL calls (same-cycle, FUPool/Execute consume immediately):
        # Free FU now (end-of-cycle) unless multi-cycle AND non-pipelined
        # (non-pipelined multi-cycle FU is freed at completion via fu_complete)
        if fu_idx >= 0 and (op_latency == 1 or pipelined):
            s.fu_pool.freeUnitNextCycle(fu_idx)
        if inst.is_mem_ref:
            memDepUnit[inst.tid].issue(inst)       # notify MDU (CallerIfcCL to sub-comp)
    # push issue bundle to Execute (1-cycle registered at Execute side)
    if issued_insts:
        s.execute.issue_req(valid=1, insts=issued_insts, size=len(issued_insts))
    pending_issue_count_valid = pending_issue_count
```

The `@update_ff` block (Layer 5) commits `pending_issue[]` — this is where `state_wbOutstanding`, `state_iq_entry[].issued/inIQ/fu_idx`, `state_readyInsts[].pop_oldest()`, `state_instsToExecute.push()`, and `listOrder` updates actually happen:

```
# Layer 5: @update_ff — commit issue decisions
def up_commit_issue():
    for k in 0..pending_issue_count_valid-1:
        d = pending_issue[k]
        if d.kind == POP_SQUASHED:
            state_readyInsts[d.op_class].pop_oldest()
            update_listOrder(d.op_class)
            continue
        # ISSUE
        inst = d.inst
        state_iq_entry[iq_idx(inst)].issued = 1
        state_iq_entry[iq_idx(inst)].fu_idx = d.fu_idx
        if not inst.is_mem_ref: state_iq_entry[iq_idx(inst)].inIQ = 0   # clearInIQ
        state_readyInsts[d.op_class].pop_oldest()
        update_listOrder(d.op_class)
        state_instsToExecute.push(inst)            # tracked for drain detection
        if d.op_latency > 1:
            state_wbOutstanding += 1
            # non-pipelined FU busy-bit is self-cleared by the FUPool on completion (C3);
            # the IQ tracks nothing per-inst — `fu_complete.free_fu` (§2.6) is informational.
        # pipelined FU already freed via freeUnitNextCycle CallerIfcCL in @update_once
        # non-pipelined FU freed by FUPool on completion (Section 4.5, C3)
    pending_issue_count_valid = 0                  # Layer 5 clears (last consumer)
```

### 4.5 Completion Handling

`fu_complete` (CalleeIfcCL from FUPool) buffers into `pending_fu_complete[]`. `@update_ff` processes:
```
def up_apply_completions():
    for c in pending_fu_complete:
        inst = lookup_inst_by_seqnum(c.seqnum)
        if inst.squashed:
            # drop; FU already freed by FUPool if free_fu=1
            state_wbOutstanding -= 1; continue
        inst.executed = 1; inst.can_commit = 1
        state_instsToExecute.push(inst)             # forward to Writeback
        state_wbOutstanding -= 1
        if c.free_fu: pass                          # FUPool already freed non-pipelined FU
        # (pipelined FU was freed at issue)
    clear pending_fu_complete[]                     # Layer 5 clears (last consumer)
```

Writeback then calls `wakeDependents(inst)` (Section 4.3) and asserts `wb_sb_set_req` / `wb_rob_update` to Scoreboard / ROB.

> **Squash-check deviation (Issue 12):** the `if inst.squashed: drop` check above is a **deliberate CL deviation** from gem5 C++ — `processFUCompletion` (`inst_queue.cc:822-843`) does NOT check squash and unconditionally decrements `wbOutstanding` / pushes to `instsToExecute`. The CL form prevents forwarding squashed insts to Writeback but will produce `wbOutstanding` trace mismatches vs gem5; this is intentional. (Aligning with C++ exactly — dropping the check and letting Writeback discard squashed insts — is an alternative; the chosen form is safer for the CL model.)

### 4.6 Non-Speculative Release (`scheduleNonSpec`)

```
# Layer 1: CalleeIfcCL, buffers into pending_nonSpec[]
def scheduleNonSpec(seqnum, tid):
    pending_nonSpec = {seqnum, tid}; pending_nonSpec_valid = True

# Layer 5: @update_ff
def up_apply_nonSpec():
    if pending_nonSpec_valid:
        inst = state_nonSpecInsts.pop(pending_nonSpec.seqnum)
        inst.at_commit = 1; inst.can_issue = 1
        if inst.is_mem_ref:
            memDepUnit[inst.tid].nonSpecInstReady(inst)   # MDU will push mdu_wakeup
        else:
            addIfReady(iq_idx(inst))                      # enqueue (srcs guaranteed ready)
        pending_nonSpec_valid = False
```

### 4.7 Memory Replay

Four replay paths, each invoked by Execute/LSQ via CalleeIfcCL or CallerIfcCL into the IQ:

| Path | Entry method | Behavior |
|------|--------------|----------|
| **Reschedule** | `rescheduleMemInst(inst)` | TLB miss/fault: reset translation state, `can_issue=0`, `memDepUnit[tid].reschedule(inst)`. MDU re-evaluates → `mdu_wakeup` re-enqueues. |
| **Replay** | `replayMemInst(inst)` | `memDepUnit[tid].replay()`: bulk re-evaluation of all pending mem insts (e.g., after a store completes). |
| **Retry** | `retryMemInst(inst)` | Push to `state_retryMemInsts`. Next `@update_ff` drains via `addReadyMemInst`. |
| **Block** | `blockMemInst(inst)` | Cache blocked: `issued=0; can_issue=0`, push to `state_blockedMemInsts`. On `cacheUnblocked()`, splice all to `state_retryMemInsts`. |
| **Defer** | `deferMemInst(inst)` | TLB walk in progress: push to `state_deferredMemInsts`. When `translationCompleted()`, drain via `addReadyMemInst`. |

`@update_ff` always drains `deferredMemInsts` then `blockedMemInsts`/`retryMemInsts` (checking `isSquashed`) before the next cycle's select.

### 4.8 Commit Notification

```
def commit(seqnum, tid):                  # CalleeIfcCL, buffered into pending_commit
    pending_commit = {seqnum, tid}; pending_commit_valid = True

# @update_ff
def up_apply_commit():
    if pending_commit_valid:
        while state_instList[pending_commit.tid] and front.seqNum <= pending_commit.seqnum:
            state_instList[pending_commit.tid].popleft()
        pending_commit_valid = False
```

The IQ does **not** decide commit eligibility — that is the ROB's job via `can_commit`/`rob_head_ready`. The IQ only frees bookkeeping entries.

### 4.9 Squash

```
def squash(tid, squashedSeqNum):          # CalleeIfcCL (from backward bus)
    pending_squash = {tid, squashedSeqNum}; pending_squash_valid = True

# @update_ff — single-cycle for IQSize ≤ 64, multi-cycle (SquashWidth entries/cycle) otherwise
def up_do_squash():
    if pending_squash_valid:
        state_squashInProg[pending_squash.tid] = 1
        state_squashedSeqNum[pending_squash.tid] = pending_squash.squashedSeqNum
        # walk instList[tid] from tail (youngest); process up to SquashWidth entries per cycle
        for inst in tail→head, until quota exhausted:
            if inst.seqNum <= squashedSeqNum: break
            if inst.squashed: continue
            if not inst.issued or (inst.isMemRef and not inst.memOpDone):
                # Path A (acq_rel barrier load/store) or B (normal): remove consumer edges.
                # Path B excludes store-conditionals (C++ 1356); SCs route through Path C.
                if (inst.isNormalSpec and not inst.isStoreConditional) or inst.isAcqRelBarrier:
                    for src in non-ready srcs:
                        state_dependGraph[src].remove(inst)
                        # remove() walks the consumer chain, splices out node(s) matching
                        # inst.seqNum, sets state_consumerPool[node].valid = 0, and pushes
                        # node to state_consumerFreeList — consumer_iq_idx back-pointer
                        # invalidated. [Issue 23]
                # Path C (non-spec/atomic/barrier non-acq-rel, OR store-conditional not yet
                # completed): remove from nonSpecInsts map. C++ 1386-1387: a completed SC
                # was already removed when it became ready, so pop is no-op-if-absent.
                if inst.isNonSpec or inst.isAtomic or inst.isBarrier or \
                   (inst.isStoreConditional and not inst.isCompleted):
                    state_nonSpecInsts.pop(inst.seqNum, if_absent=no_op)   # C++ 1386-1387, 1394
                # All paths: clear dep graph heads for dest regs (release DynInstPtr)
                for d in inst.phys_dest_reg[]:
                    if inst.phys_dest_reg[d].isAlwaysReady: continue    # C++ 1435 (Issue 9)
                    assert state_dependGraph[d].consumer_head == INVALID
                    state_dependGraph[d].producer_valid = 0
                    state_dependGraph[d].wakeup_pending = 0    # clear with producer_valid (Issue 5 resume)
                inst.squashed = 1; inst.issued = 1; inst.can_commit = 1; inst.inIQ = 0
            state_instList[tid].erase(inst)
        memDepUnit[tid].squash(squashedSeqNum, tid)
        if walk complete: state_squashInProg[tid] = 0; pending_squash_valid = False
```

> **`isAcqRelBarrier` definition (Issue 14, C++ 1348-1351):** derived predicate, not a stored flag —
> `inst.isAcqRelBarrier := inst.isFullMemBarrier and (inst.isLoad or (inst.isStore and not inst.isStoreConditional))`.
> A store-conditional can therefore never be `isAcqRelBarrier`, which is why Path B excludes SC and Path C handles them.

While `state_squashInProg[tid]` is set, select stalls for that thread and `iq_insert_ack[]` is deasserted for that thread (Section 5.2). Wakeup events arriving during the walk are buffered in `pending_wake[]` / `pending_mdu_wake[]` and applied after the walk completes (dependency graph is inconsistent mid-walk). `regScoreboard` needs **no** explicit rollback (Section 3.2).

---

## 5. Timing

### 5.1 Wakeup → Select → Issue Pipeline

The IQ uses a **registered-select model** (HW-friendly, recommended). The C++ gem5 model processes wakeup and select within one `tick`; this CL model splits them across the `@update_ff` → `@update_once` boundary to match synthesizable RTL structure.

| Stage | Decorator | Cycle | Function |
|-------|-----------|-------|----------|
| **W1: Wakeup Commit** | `@update_ff` | N (edge) | Apply `pending_wake[]` / `pending_mdu_wake[]` / `pending_insert[]` / `pending_commit[]` / `pending_squash[]` to `state_*`: walk dep graph consumer chains, set `src_ready[]` / `mem_deps_ready`, update `regScoreboard`, insert into ready queues, free entries, etc. |
| **S1: Select + Issue** | `@update_once` | N+1 (comb) | Read committed `state_readyInsts[]` / `state_listOrder`. Arbitrate by global age. Call `fu_pool.getUnit()` (combinational). Push issue bundle to `execute.issue_req()`. Free pipelined FUs via `fu_pool.freeUnitNextCycle()`. |
| **E1: Execute** | (Execute block) | N+2 | Execute consumes the issued bundle from the 1-cycle register. |

**Net latency (producer writeback → consumer `issue_req` to Execute):** 1 cycle (writeback calls `wakeDependents` in cycle N → `pending_wake[]` written; cycle N+1 `@update_ff` commits `src_ready` → cycle N+1 `@update_once` selects and calls `execute.issue_req`). Execute consumes the registered bundle in cycle N+2. **Back-to-back dependent issue therefore takes 2 cycles per hop** in this CL model (producer issue in N+1 → producer writeback in N+2 → dependent ready in N+3 → dependent issue in N+3).

> **Design alternative (same-cycle wakeup-select, `IQ_WAKE_SELECT_CYCLES = 1`):** The `wakeDependents` callee method could *combinationally* update `state_*` (using `@update_once` instead of buffering to `pending_*`), and select runs in the same `@update_once` phase under `M(wakeDependents) < U(up_select_issue)` constraints. This matches the gem5 C++ tick but is **not** HW-friendly (CAM match + age arbiter + FU alloc in one cycle). The registered-select model above is the **recommended** default for RTL-friendliness; the same-cycle model may be selected via the `IQ_WAKE_SELECT_CYCLES` parameter for area/timing exploration.

### 5.2 Per-Cycle Phase Ordering (registered-select model)

```
Cycle N sim_tick():
  ├─ @update_ff (Layer 5) — runs FIRST
  │   ├─ reset handling
  │   ├─ apply pending_squash (priority over wakeups; invalidates entries first)
  │   ├─ apply pending_wake[] (writeback wakeDependents): walk dep graph, set src_ready,
  │   │   update regScoreboard, enqueue to readyInsts via addIfReady
  │   ├─ apply pending_mdu_wake[]: set mem_deps_ready, addReadyMemInst
  │   ├─ apply pending_fu_complete[]: decrement wbOutstanding, push to instsToExecute
  │   ├─ commit pending_issue[] (from prev cycle's up_select_issue): mark issued/inIQ/fu_idx,
  │   │   pop readyInsts, push instsToExecute, increment wbOutstanding for multi-cycle
  │   ├─ apply pending_insert[]: addToDependents + addToProducers + addIfReady/nonSpec/barrier
  │   ├─ apply pending_nonSpec: scheduleNonSpec release
  │   ├─ apply pending_commit: free instList entries
  │   ├─ drain deferredMemInsts / blockedMemInsts / retryMemInsts → addReadyMemInst
  │   └─ clear consumed pending_* (Layer 5 is the last consumer for these)
  │
  ├─ flip (shadow → committed state_*)
  │
  └─ @update_once (Layers 2–4) — runs AFTER @update_ff, reads committed state_*
      ├─ up_select_issue (Layer 4): scan listOrder, getUnit (CallerIfcCL),
      │   execute.issue_req (CallerIfcCL), freeUnitNextCycle (CallerIfcCL),
      │   write pending_issue[] (state mutation deferred to next cycle's @update_ff)
      ├─ CalleeIfcCL methods invoked by other blocks store into pending_* (Layer 1)
      └─ (no @update_ff calls; no state_* mutation — only pending_* writes)
```

**Constraints (declared via `add_constraints`):**
```
M(insert)            < U(up_select_issue)     # insert buffers before select reads state
M(insert.rdy)        < U(up_select_issue)
M(wakeDependents)    < U(up_select_issue)
M(wakeDependents.rdy)< U(up_select_issue)
M(mdu_wakeup)        < U(up_select_issue)
M(fu_complete)       < U(up_select_issue)
M(commit)            < U(up_select_issue)
M(scheduleNonSpec)   < U(up_select_issue)
U(up_select_issue)   < M(execute.issue_req)   # select before issue call
U(up_select_issue)   < M(fu_pool.getUnit)
U(up_select_issue)   < M(fu_pool.freeUnitNextCycle)
```

> **Single-edge `@update_ff` workload ceiling (Issue 21):** for `IQSize ≤ 64` with `MaxWidth ≤ 4` and `IQ_MAX_WAKEUP_FANOUT ≤ IssueWidth`, the `@update_ff` edge (squash + wakeups + MDU wakeups + FU completions + issue commit + inserts + nonSpec + commit + replay drain) is assumed to fit one clock period. For larger configs, `up_apply_wakeups` and `up_commit_inserts` may be split across 2 edges (wakeups commit in edge N→N+1, inserts in N+1→N+2), adding 1 cycle to the insert→select-eligible latency (§5.3). The single-edge model is the default; the multi-edge split is selected via `IQ_UPDATE_FF_STAGES` (§8, default `1`). Multi-cycle squash (§5.3) is already separate from this split.

### 5.3 Latency Components

| Operation | Latency | Notes |
|-----------|---------|-------|
| Dispatch insert → select-eligible | 1 cycle | `pending_insert` committed at N's edge; select reads in N+1 |
| Writeback → consumer select-eligible | 1 cycle | `pending_wake` committed at N's edge; select in N+1 |
| MDU wakeup → select-eligible | 1 cycle | `pending_mdu_wake` committed at N's edge; select in N+1 |
| Select → Execute consumes | 1 cycle | `execute.issue_req` writes registered bundle in N; Execute consumes in N+1 |
| FU allocation | 0 cycles (comb) | `fu_pool.getUnit` returns same-cycle within `@update_once` |
| FU completion (multi-cycle) | `op_latency` cycles | FUPool fires `fu_complete` at `N + opLatency` (registered down-counter; ADR 0002). 1-cycle shift from gem5's `N + opLatency - 1` is a deliberate CL adaptation. |
| Commit → IQ entry freed | `commitToIEWDelay` cycles | Backward bus latency |
| Non-spec release → select-eligible (non-mem) | 1 cycle | `pending_nonSpec` committed at N's edge; `addIfReady` enqueues; select in N+1 |
| Non-spec release → select-eligible (mem) | 2 cycles | N edge commits release + calls `MDU.nonSpecInstReady`; N+1 MDU pushes `mdu_wakeup`; N+2 select |
| Squash walk | 1 cycle (IQSize ≤ 64) or `ceil(IQSize/SquashWidth)` cycles | Multi-cycle: select stalls for squashed thread; wakeups buffered |

---

## 6. Major Data Flows

### 6.1 Dispatch → Insert → Dep Track → Wakeup → Select → Issue → Writeback → Wake Dependents

```
Rename → IEW Dispatch → IQ.insert / insertNonSpec / insertBarrier (CalleeIfcCL)
   ↓ (buffers to pending_insert[], committed by @update_ff at edge)
IQ: addToDependents + addToProducers + (addIfReady | MDU.insert)
   ↓ (entry in state_iq_entry[], dep edges in state_dependGraph[])
Producer completes → Writeback → IQ.wakeDependents (CalleeIfcCL)
   ↓ (buffers to pending_wake[], committed by @update_ff at edge)
IQ: walk dep graph, set consumer src_ready[], update regScoreboard,
    addIfReady → state_readyInsts[op_class]
   ↓ (next cycle)
IQ @update_once up_select_issue: scan state_listOrder, fu_pool.getUnit,
    execute.issue_req (CallerIfcCL), freeUnitNextCycle
   ↓ (1-cycle registered bundle)
Execute: read operands (Phase A), compute (Phase B), mem access (Phase B2 for LSU)
   ↓
Writeback: Phase C write PhysRegFile, set Scoreboard, update ROB,
    IQ.wakeDependents (next producer) → cycle repeats for dependents
```

### 6.2 Memory Replay Flow

```
LSU detects: TLB miss → IQ.rescheduleMemInst → MDU.reschedule → MDU re-evaluates
            → MDU.mdu_wakeup → IQ sets mem_deps_ready → addReadyMemInst → select

LSU detects: cache miss, cache not blocked → IQ.retryMemInst → state_retryMemInsts
            → next @update_ff drains via addReadyMemInst → select

LSU detects: cache blocked (MSHR full) → IQ.blockMemInst → state_blockedMemInsts
            → cacheUnblocked() → splice to state_retryMemInsts → addReadyMemInst → select

LSU detects: TLB walk needed → IQ.deferMemInst → state_deferredMemInsts
            → translationCompleted() → addReadyMemInst → select
```

### 6.3 Non-Speculative / Barrier Flow

```
Dispatch → IQ.insertNonSpec / insertBarrier (qualifier 01 / 10)
   ↓ skip addToDependents, skip addIfReady; insert into state_nonSpecInsts
   ↓ (barrier also: MDU.insertBarrier first)
Inst waits in state_nonSpecInsts, can_issue = 0
   ↓
Inst reaches ROB head → Commit → IQ.scheduleNonSpec (CalleeIfcCL)
   ↓ (buffers to pending_nonSpec[], committed by @update_ff at edge)
Non-mem: addIfReady → state_readyInsts[op_class] → select next cycle
Mem:     MDU.nonSpecInstReady → MDU.mdu_wakeup (next cycle) → addReadyMemInst → select
   ↓
Issue, Execute, Writeback; for barrier: MDU.completeInst releases dependent mem insts
```

### 6.4 Squash Flow

```
Commit detects mispredict → backward bus: bc_iew_squash[tid] + bc_done_seqnum[tid]
   ↓ (commitToIEWDelay cycles)
IQ.squash (CalleeIfcCL) → buffers to pending_squash[]
   ↓ (@update_ff: doSquash walk, single- or multi-cycle)
For each squashed inst (tail→head, seqNum > squashedSeqNum):
  - Path A/B (normal/acq_rel): remove consumer edges from dep graph
  - Path C (non-spec/atomic/barrier): remove from state_nonSpecInsts
  - All paths: clear dep graph producer heads for dest regs
  - Mark squashed, can_commit=1; erase from state_instList[tid]
MemDepUnit.squash(squashedSeqNum, tid)
   ↓
Select resumes for surviving instructions; regScoreboard needs no rollback
```

---

## 7. Control FSM States

### 7.1 Per-Entry Lifecycle FSM

Each IQ entry transitions through these conceptual states. They are encoded in the per-entry flag bits (`can_issue`, `issued`, `executed`, `can_commit`, `squashed`, `mem_deps_ready`, plus membership in `state_nonSpecInsts` / `state_readyInsts`); no separate state register is required.

```
                ┌─────────────────────────────┐
                │  INSERTED (dispatch)         │
                │  valid=1, in state_instList  │
                │  Normal: can_issue=1, dep    │
                │   edges registered           │
                │  Non-spec/Barrier:           │
                │   can_issue=0, in nonSpecInsts│
                └──────┬──────────────────────┘
                       │  (normal) all src_ready + (mem_deps_ready if mem)
                       │  (non-spec) scheduleNonSpec + addIfReady/MDU wakeup
                       ▼
                ┌─────────────────────────────┐
                │  READY (in readyInsts[op])   │
                │  can_issue=1, gated by       │
                │  !bc_serialize_after_active  │
                │  && !broadcast_wakeup_pending│
                └──────┬──────────────────────┘
                       │ selected, FU allocated
                       ▼
                ┌─────────────────────────────┐
                │  ISSUED                      │
                │  issued=1, fu_idx set        │
                │  Non-mem: inIQ=0             │
                │  Mem: MDU.issue(inst)        │
                └──────┬──────────────────────┘
                       │ FU completion (multi-cycle) OR op_latency=1
                       ▼
                ┌─────────────────────────────┐
                │  COMPLETED                   │
                │  executed=1, can_commit=1    │
                │  awaiting commit notification│
                └──────┬──────────────────────┘
                       │ commit(seqnum) frees instList entry
                       ▼
                ┌─────────────────────────────┐
                │  FREED (entry recycled)      │
                └─────────────────────────────┘

    Any state ──squash──> SQUASHED (squashed=1, can_commit=1, removed from queues/maps)
```

### 7.2 Per-Thread Memory-Replay Sub-FSM (mem insts only)

| State | List | `can_issue` | `issued` | Transition out |
|-------|------|:-----------:|:--------:|----------------|
| READY | `state_readyInsts[op_class]` | 1 | 0 | Selected by `up_select_issue` |
| ISSUED | `state_instList` (still in IQ) | — | 1 | Execute result determines path |
| RESCHEDULE | (in MDU) | 0 | 0 | MDU re-eval → `mdu_wakeup` → READY |
| DEFERRED | `state_deferredMemInsts` | 0 | 0 | `translationCompleted()` → READY |
| BLOCKED | `state_blockedMemInsts` | 0 | 0 | `cacheUnblocked()` → splice to retry |
| RETRY | `state_retryMemInsts` | 0 | 0 | Next `@update_ff` → READY |

### 7.3 Global IQ Status (drain detection)

The IQ is **drained** when: `state_dependGraph` all-empty AND `state_instsToExecute` empty AND `state_wbOutstanding == 0` AND all `state_deferredMemInsts`/`state_blockedMemInsts`/`state_retryMemInsts` empty AND `∀tid: memDepUnit[tid].isDrained()`. (`state_instList` is **not** checked — committed entries are cleaned up lazily via the commit notification path.)

### 7.4 Reset

| State | Reset Value |
|-------|-------------|
| `state_iq_entry[*].valid` | 0 |
| `state_regScoreboard[*]` | 0 (all busy) |
| `state_dependGraph[*].producer_valid` | 0 |
| `state_dependGraph[*].wakeup_pending` | 0 (deferred-wakeup resume state, §4.3) |
| `state_consumerPool[*].valid` | 0 (free list initialized to all indices) |
| `state_seqnum_cam[*].valid` | 0 (§3.7) |
| `state_instListHead[*]` / `state_instListTail[*]` | `INVALID` (§3.6 doubly-linked list) |
| `state_readyInsts[*]`, `state_listOrder` | empty |
| `state_nonSpecInsts` | empty |
| `state_instList[*]`, replay lists, `state_instsToExecute` | empty |
| `state_freeEntries` | `IQSize` |
| `state_count[tid]` | 0 |
| `state_maxEntries[tid]` | per SMT policy (Dynamic = IQSize; Partitioned = IQSize/numThreads; Threshold = `IQSize × smtIQThreshold / 100`) |
| `state_wbOutstanding` | 0 |
| `state_squashInProg[tid]` | 0 |
| All `pending_*` | cleared |

---

## 8. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `IQSize` (`numEntries`) | Configurable | Total IQ entries |
| `MaxWidth` | Configurable | Dispatch width; bounds insert/wakeup bandwidth (per cycle) |
| `IssueWidth` (`totalWidth`) | Configurable | Max instructions issued per cycle |
| `MaxSrcRegs` | Arch-defined | Max source registers per instruction |
| `MaxDestRegs` | Arch-defined | Max destination registers per instruction |
| `Num_OpClasses` | Arch-defined | Number of operation classes (ready queue count) |
| `NumPhysRegs` | Configurable | Total physical registers (dep graph head array size) |
| `MaxThreads` | Arch-defined | Max SMT threads |
| `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` | `IQSize × MaxSrcRegs` | Consumer pool entries; smaller pool triggers broadcast-wakeup fallback on overflow |
| `IQ_MAX_WAKEUP_FANOUT` | `IssueWidth` | Max consumers woken per dest reg per cycle; excess deferred via `wakeup_pending` |
| `IQ_WAKE_SELECT_CYCLES` | `2` (registered-select, recommended) | `1` = same-cycle wakeup+select (HW-unfriendly CAM+arbiter in one cycle); `2` = registered-select (this spec's default) |
| `IQ_SELECT_ARCHITECTURE` | `Iterative` | `Iterative` (mask + re-evaluate) for `IssueWidth ≤ 4`; `SortingNetwork` (single-pass top-K) for `IssueWidth > 4` |
| `IQ_CAM_PARTITION` | `Monolithic` | `Monolithic` / `PartitionedByRegClass` / `PartitionedByIQBank` |
| `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` | `1` | 1 = combinational parallel compare (recommended for `IQSize ≤ 128`); >1 = multi-cycle sequential scan |
| `IQ_MEMDEPS_ZERO_FAST_PATH` | `true` | Skip MDU insert when inst has no mem deps (saves 1 cycle on the mem-inst dispatch path). [Issue 18] |
| `IQ_INSERT_ACK_PIPELINED` | `false` | If true, `insert_ack` is registered (1-cycle) rather than combinational. [Issue 18] |
| `IQ_UPDATE_FF_STAGES` | `1` | 1 = single-edge `@update_ff` (default, `IQSize ≤ 64`); 2 = split wakeups/inserts across 2 edges (see §5.2). [Issue 21] |
| `SquashWidth` | `IQSize` (single-cycle) for `IQSize ≤ 64`; else `16` | Entries processed per squash-walk cycle |
| `MDU_WakeupWidth` | `IssueWidth` | MemDepUnit wakeup ports per cycle |
| `smtIQPolicy` | `Dynamic` | `Dynamic` / `Partitioned` / `Threshold` |
| `smtIQThreshold` | Configurable | Percent (Threshold policy) |
| `commitToIEWDelay` | Configurable | Backward bus latency (cycles) from Commit to IEW |
| `FUIdxWidth` | `log2(NumFUs)` | FU index width |
| `OpClassWidth` | `log2(Num_OpClasses)` | Op-class encoding width |
| `SeqNumWidth` | 48–64 (model) / 16–32 (HW with wrap) | Sequence number width |
| `PhysRegIdWidth` | `log2(NumPhysRegs)` | Physical register index width |
| `ThreadIdWidth` | `log2(MaxThreads)` | Thread ID width |
