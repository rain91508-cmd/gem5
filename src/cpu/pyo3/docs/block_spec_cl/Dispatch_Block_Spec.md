# Dispatch Block — Block Specification

> **Parent spec:** [IEW_Block_Spec.md](IEW_Block_Spec.md)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (control plane):** [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared):** [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (dispatch path: `sortInsts`, `dispatchInsts`, `checkSignalsAndUpdate`, `skidInsert`, `skidBuffer`, `dispatchStatus`); ADR 0007

Dispatch is the **control-plane** sub-block of IEW responsible for the Dispatch pipeline stage. It receives renamed instructions from Rename, routes them to the IQ and/or LSQ based on instruction type, manages the per-thread skid buffer that absorbs Rename inputs when dispatch stalls, and owns the 5-state per-thread dispatch FSM. Per ADR 0007, IEW is split into a control plane (Dispatch + IQ + IEW Control) and datapath siblings (ReadOperand, FUPool, LSQ, WriteBack). Dispatch owns **no datapath**: it performs no FU allocation, no execute, no writeback. It DOES own the skid buffer, the dispatch routing logic, the `iq_insert_*` / `lsq_insert_*` producer signals, and the dispatch-occupancy backward-bus signals (`iew_block`, `iew_unblock`, `bc_dispatched*`).

---

## 1. Interfaces and Signals

Dispatch is a producer of `iq_insert_*` and `lsq_insert_*` (IQ and LSQ are the consumers) and a producer of dispatch-occupancy backward-bus signals to Rename. It consumes `rename_to_iew` from Rename, free-entry status from IQ/LSQ (for the atomicity check-before-insert), and squash/drain control from the backward bus and IEW Control. All dispatch-routing outputs are combinational in the dispatch cycle (`@update_once`); the skid buffer and dispatch FSM state are committed in `@update_ff`.

### 1.1 Rename → Dispatch: `rename_to_iew` (Registered, `renameToIEWDelay` cycles)

Carries renamed DynInsts from Rename. Demuxed by thread (`sortInsts()`) and consumed within the dispatch cycle. Extracted from IEW §1.1.

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `ri_insts[MaxWidth]` | DynInstWidth each | Renamed instructions (seqNum, tid, pc, phys src/dest regs, src_ready bits, op_class, category, flags: IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNonSpeculative/IsNop) |
| `ri_size` | log2(MaxWidth+1) | Number of valid instructions (derivable from `popcount(ri_valid[])`) |

### 1.2 Dispatch → IQ: `iq_insert_*` (Combinational, dispatch cycle)

Dispatch is the **producer**; the IQ is the consumer (see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3). Extracted from IEW §1.7 (insert portion only — wakeup/commit signals belong to WriteBack/IQ).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `iq_insert_valid[MaxWidth]` | MaxWidth | Dispatch → IQ | Per-slot insert valid |
| `iq_insert_inst[MaxWidth]` | DynInstWidth each | Dispatch → IQ | Instruction to insert |
| `iq_insert_qualifier[MaxWidth]` | 2 each | Dispatch → IQ | `00` = normal, `01` = non-speculative, `10` = barrier |
| `iq_insert_size` | log2(MaxWidth+1) | Dispatch → IQ | Number of valid insert slots |
| `iq_insert_full` | 1 | IQ → Dispatch | IQ full (insert rejected — gates atomicity check) |
| `iq_insert_ack[MaxWidth]` | MaxWidth | IQ → Dispatch | Per-slot insert acknowledged |
| `iq_free_entries` | log2(IQSize+1) | IQ → Dispatch | Available IQ entries (consumed for the atomicity check; the backward-bus broadcast `bc_free_iq_entries` is aggregated by IEW Control — see §1.5) |

### 1.3 Dispatch → LSQ: `lsq_insert_*` (Combinational, dispatch cycle)

Dispatch is the **producer**; the LSQ is the consumer (see [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3). Extracted from IEW §1.10 (insert portion only — execute/commit/writeback signals belong to LSQ/WriteBack).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_insert_load_valid` | 1 | Dispatch → LSQ | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Dispatch → LSQ | Load instruction to insert |
| `lsq_insert_store_valid` | 1 | Dispatch → LSQ | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Dispatch → LSQ | Store instruction to insert |
| `lsq_insert_is_atomic` | 1 | Dispatch → LSQ | Atomic marker |
| `lsq_insert_is_store_cond` | 1 | Dispatch → LSQ | Store-conditional marker |
| `lsq_insert_full` | 1 | LSQ → Dispatch | LSQ full (combined; gates atomicity check) |
| `lsq_insert_ack` | 1 | LSQ → Dispatch | Insertion acknowledged |
| `lsq_free_lq_entries` | log2(LQSize+1) | LSQ → Dispatch | Free LQ entries (consumed for atomicity check; aggregated onto backward bus by IEW Control) |
| `lsq_free_sq_entries` | log2(SQSize+1) | LSQ → Dispatch | Free SQ entries (consumed for atomicity check; aggregated onto backward bus by IEW Control) |

### 1.4 Dispatch ↔ IEW Control: `ic_*` (Control-plane broadcast, consumed by Dispatch)

Per ADR 0007, IEW Control owns squash/drain/retry coordination and broadcasts `ic_*` control signals to all sub-blocks. Dispatch consumes `ic_squash` and `ic_drain`. See [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | IEW Control → Dispatch | Combinational (control-plane) | Coordinated squash broadcast from IEW Control to all sub-blocks. Dispatch uses this for sub-block synchronization; the time-critical skid-buffer clear and FSM `Squashing` transition are driven by `bc_iew_squash` (§1.5) to preserve original IEW dispatch timing. |
| `ic_drain[MaxThreads]` | MaxThreads | IEW Control → Dispatch | Combinational (control-plane) | Drain command. Forces `dispatchStatus[tid] = Blocked` and suppresses new dispatch (see §3.4, §6.1). |

### 1.5 Backward Bus Signals — Dispatch section

Dispatch **produces** the dispatch-occupancy backward-bus signals (point-to-point to Rename) and **consumes** the squash backward-bus signals (from Commit). Extracted from IEW §1.6 (dispatch-related rows only).

**Produced by Dispatch (point-to-point to Rename, combinational):**

| Signal | Width | Timing | Source | Description |
|--------|-------|--------|--------|-------------|
| `iew_block[MaxThreads]` | MaxThreads | Combinational (self) | Dispatch | Block dispatch (IQ/LSQ full, BW exceeded, or drain). Dedicated Dispatch→Rename wire. Asserted when `dispatchStatus[tid] == Blocked` or a stall is detected mid-dispatch. |
| `iew_unblock[MaxThreads]` | MaxThreads | Combinational (self) | Dispatch | Unblock dispatch (skid buffer drained). Dedicated Dispatch→Rename wire. Asserted as a pulse when `dispatchStatus[tid]` transitions Unblocking → Running (skid empty). |
| `bc_dispatched[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Instructions dispatched this cycle (Rename `instsInProgress` accounting). Includes squashed-on-arrival instructions (Rename bandwidth accounting). |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Loads dispatched to LQ this cycle (Rename `loadsInProgress`). |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Stores dispatched to SQ this cycle (Rename `storesInProgress`). |

**Consumed by Dispatch (from backward bus, registered `commitToIEWDelay`):**

| Signal | Width | Timing | Source | Description |
|--------|-------|--------|--------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (`commitToIEWDelay`) | Commit | Squash request for IEW. Dispatch processes this directly: clears the skid buffer (one-cycle invalidate) and transitions `dispatchStatus[tid] → Squashing` (§3.3, §6.1). |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Registered (held during ROB walk) | Commit | ROB is in squash mode. Keeps Dispatch in `Squashing` while held. Does NOT gate Execute/Writeback (squashed instructions are filtered individually via `isSquashed()` in the datapath blocks). |

> **Free-entry backward-bus aggregation (cross-reference):** `bc_free_iq_entries`, `bc_free_lq_entries`, `bc_free_sq_entries` are queried by Dispatch **indirectly** — Dispatch reads `iq_free_entries` / `lsq_free_lq_entries` / `lsq_free_sq_entries` (§1.2, §1.3) for its atomicity check-before-insert (§3.1), but the actual backward-bus broadcast of these free-entry counts to Rename is aggregated by IEW Control as `ic_backward_bus` (per ADR 0007 / round-2 §"Cross-Block Interface Changes"). Dispatch does not itself drive these backward-bus wires.

---

## 2. Internal Data Structures

### 2.1 Per-Thread Dispatch State

| Variable | Type | Description |
|----------|------|-------------|
| `dispatchStatus[tid]` | 3-bit enum | Dispatch FSM: `Running`, `Blocked`, `Unblocking`, `Squashing`, `Idle` (see §6). Committed in `@update_ff`. |
| `skidBuffer[tid]` | FIFO[DynInstWidth] × `skidBufferMax` | Per-thread skid buffer absorbing Rename inputs when dispatch is blocked (see §2.2). |
| `insts[tid]` | Queue[DynInstWidth] | Per-thread demux of the current cycle's `rename_to_iew` inputs (produced by `sortInsts()`, consumed within the same dispatch cycle). |
| `fetched_invalid_executed_count[tid]` | log2(MaxWidth+1) | Squashed-on-arrival instruction count (Rename bandwidth accounting — these still count toward `bc_dispatched`). |

### 2.2 Skid Buffer

Per-thread circular FIFO that bridges the Rename→IEW pipeline register latency when dispatch stalls. Extracted from IEW §2.2, §3.2.

| Property | Value |
|----------|-------|
| **Type** | Per-thread circular FIFO |
| **Depth** | `skidBufferMax = (renameToIEWDelay + 1) × renameWidth` |
| **Ports** | 1 write (from Rename input via `skidInsert`), 1 read (to dispatch) — time-multiplexed since dispatch reads either skid or Rename, never both in the same slot |
| **Push trigger** | Dispatch blocked (`dispatchStatus[tid] == Blocked`) or stall detected mid-dispatch (IQ/LSQ full, BW exceeded). New Rename inputs arriving during `Unblocking` are also pushed (skid has strict priority). |
| **Pop priority** | During `Unblocking`, the skid buffer has **strict priority** over new Rename inputs — new inputs are pushed into the skid (no round-robin arbitration). |
| **Drain completion** | When skid empty → `dispatchStatus[tid] = Running`, assert `iew_unblock[tid]` (combinational pulse). |
| **Squash** | Invalidate all entries in one cycle (clear valid bits). Popped entries still counted in `bc_dispatched[_to_lq/_to_sq]` for Rename counter consistency. |
| **HW mapping** | For typical params (`renameToIEWDelay=1`, `renameWidth=8`), depth = 16 entries. |

> **Depth rationale:** The skid buffer must hold all instructions that can be in flight in the Rename→IEW pipeline register plus one cycle of Rename output, so that a stall detected at Dispatch never loses an instruction. `(renameToIEWDelay + 1) × renameWidth` bounds the worst case.

### 2.3 Cross-Phase Tick State (Dispatch-local)

| Variable | Set True | Set False | Purpose |
|----------|----------|-----------|---------|
| `updatedQueues` (dispatch contribution) | Dispatch/issue activity this cycle | Start of next `tick()` | Gates the free-entry broadcast contribution originating from Dispatch (Phase 5, via IEW Control aggregation). |

> **Child-block internals** (IQ dependency graph, LSQ LQ/SQ) are specified in their own block specs. Dispatch does not re-specify them.

---

## 3. Functionalities

### 3.1 Dispatch Routing (Combinational, dispatch cycle)

Routes each renamed instruction to IQ and/or LSQ based on its type. The first matching row determines routing; an instruction matches exactly one row. Extracted from IEW §3.1.

**Atomicity (check-before-insert):** for instructions requiring both IQ and LSQ insertion (loads, stores, atomics), both must succeed in the same cycle or neither proceeds. The check is `!iq_insert_full && !lsq_insert_full` (for the relevant queue(s) — load → LQ, store/atomic → SQ). The per-queue full flags are derived from the free-entry counts: `lsq_lq_full = (lsq_free_lq_entries == 0)`, `lsq_sq_full = (lsq_free_sq_entries == 0)`. On failure, Dispatch blocks the thread and pushes the instruction into the skid buffer.

| Instruction Type | IQ Insertion | LSQ Insertion | IQ Qualifier | `setCanCommit` at dispatch |
|------------------|--------------|---------------|--------------|----------------------------|
| **Non-memory op** | `iq_insert` (normal) | — | `00` | — |
| **Load** (`IsLoad`) | `iq_insert` (normal) | `lsq_insert_load` | `00` | — |
| **Store** (`IsStore`) | `iq_insert` (normal) | `lsq_insert_store` | `00` | — |
| **Atomic / Store-conditional** (`IsAtomic` / `IsStoreConditional`) | `iq_insert` (non-spec) | `lsq_insert_store` (`is_atomic`/`is_store_cond`) | `01` | Yes (via Rename→ROB `rob_insert_set_can_commit`) |
| **Barrier** (`IsBarrier`) | `iq_insert` (barrier) | — | `10` | Yes |
| **Non-speculative non-mem** (`IsNonSpeculative`) | `iq_insert` (non-spec) | — | `01` | Yes |
| **NOP** (`IsNop`) | bypass | bypass | — | Yes (mark issued+executed+can_commit at Rename; `recordProducer` is a no-op since `numDestRegs == 0`) |

**Pseudo-code (per-instruction dispatch routing, combinational `@update_once`):**
```
dispatchOne(inst, tid):
    if inst.isSquashed:
        bc_dispatched[tid]++              # Rename bandwidth accounting
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore: bc_dispatched_to_sq[tid]++
        return

    if inst.IsNop:
        # NOP bypasses IQ/LSQ; marked issued+executed+can_commit at Rename.
        bc_dispatched[tid]++
        return

    # Atomicity pre-check (check-before-insert)
    need_iq  = True
    need_lsq = inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional
    if need_iq  and iq_insert_full:  return block(tid)
    if need_lsq and (inst.IsLoad  and lsq_lq_full or
                     (inst.IsStore or inst.IsAtomic or inst.IsStoreConditional) and lsq_sq_full):
        return block(tid)

    # Route to LSQ (if memory)
    if inst.IsLoad:
        lsq_insert_load_valid = 1;  lsq_insert_load_inst = inst
    elif inst.IsStore or inst.IsAtomic or inst.IsStoreConditional:
        lsq_insert_store_valid = 1; lsq_insert_store_inst = inst
        lsq_insert_is_atomic      = inst.IsAtomic
        lsq_insert_is_store_cond  = inst.IsStoreConditional

    # Route to IQ with qualifier
    if inst.IsBarrier:
        iq_insert_qualifier = 0b10        # barrier
    elif inst.IsAtomic or inst.IsStoreConditional or inst.IsNonSpeculative:
        iq_insert_qualifier = 0b01        # non-speculative
    else:
        iq_insert_qualifier = 0b00        # normal
    iq_insert_valid = 1;  iq_insert_inst = inst

    # Backward-bus accounting
    bc_dispatched[tid]++
    if inst.IsLoad:  bc_dispatched_to_lq[tid]++
    if inst.IsStore: bc_dispatched_to_sq[tid]++
```

> **Dispatch does NOT own datapath:** no FU allocation, no `setExecuted()`, no `instToCommit()`, no writeback. The NOP's "mark issued+executed+can_commit" is driven at Rename (via `rob_insert_set_executed` / `rob_insert_set_can_commit`), not by Dispatch — Dispatch only bypasses the IQ/LSQ insert and accounts for bandwidth.

### 3.2 Skid Buffer Push / Pop

Extracted from IEW §3.2. Push/pop are state updates committed in `@update_ff`; the dispatch-routing decisions (which path: skid vs Rename vs both) are combinational in `@update_once`.

```
skidInsert(tid, inst):                       # @update_ff state update
    skidBuffer[tid].push(inst)

# In dispatch (combinational @update_once):
if dispatchStatus[tid] == Blocked or stall_detected:
    for inst in insts[tid]:
        skidInsert(tid, inst)                # buffered for @update_ff
    iew_block[tid] = 1                       # combinational, point-to-point to Rename
elif dispatchStatus[tid] == Unblocking:
    # Strict priority to skid buffer
    while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
        inst = skidBuffer[tid].pop()         # buffered for @update_ff
        dispatchOne(inst, tid)
    # New Rename inputs are pushed into skid (drained later in FIFO order)
    for inst in insts[tid]:
        skidInsert(tid, inst)
    if skidBuffer[tid].empty:
        dispatchStatus[tid] = Running        # @update_ff
        iew_unblock[tid] = 1                 # combinational pulse
else:  # Running
    for inst in insts[tid][:dispatchWidth]:
        dispatchOne(inst, tid)
```

### 3.3 Squash Handling (Dispatch-local)

Extracted from IEW §3.6 (dispatch-relevant portion). Dispatch processes `bc_iew_squash` / `bc_iew_rob_squashing` for its own state.

```
onSquash(tid):
    skidBuffer[tid].clear()                  # invalidate all entries in one cycle
    dispatchStatus[tid] = Squashing          # @update_ff
    # drain Rename inputs via emptyRenameInsts() while robSquashing held

onSquashRelease(tid):   # both bc_iew_squash and bc_iew_rob_squashing deasserted
    if stall:  dispatchStatus[tid] = Blocked
    else:      dispatchStatus[tid] = Running
```

> **Dispatch does NOT clear IQ/LSQ entries** — that is IEW Control's responsibility (IEW Control broadcasts `ic_squash` to IQ, LSQ, FUPool; see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)). Dispatch only clears its own skid buffer and transitions its own FSM. Dispatch does NOT clear destination registers in PhysRegFile or unset Scoreboard bits — that is Rename's responsibility via squash recovery.

### 3.4 Drain

Extracted from IEW §3.7 (dispatch-relevant portion). Triggered by `ic_drain[tid]` from IEW Control.

| Aspect | Description |
|--------|-------------|
| **Trigger** | `ic_drain[tid]` from IEW Control (control-plane broadcast, per ADR 0007). |
| **Action** | `dispatchStatus[tid] = Blocked`; no new dispatch; Rename inputs pushed to skid. |
| **Release** | `ic_drain[tid]` deasserted. |
| **Drained check (Dispatch contribution)** | All skid buffers empty; all threads Idle or Blocked-with-drain. (The full drained check also requires no in-flight `instToCommit` in WriteBack, FUPool no busy FUs, LSQ no in-flight stores — queried by IEW Control, not Dispatch.) |

### 3.5 `sortInsts()` — Rename Demux

Demuxes the current cycle's `rename_to_iew` (`ri_valid[]` / `ri_insts[]`) by thread into `insts[tid]`. Combinational (`@update_once`), consumed within the same dispatch cycle. Squashed-on-arrival instructions are counted into `fetched_invalid_executed_count[tid]` for Rename bandwidth accounting.

---

## 4. Timing

### 4.1 Pipeline Stage

| Stage | Cycles | Function |
|-------|--------|----------|
| **Dispatch** | 1 | Demux `rename_to_iew` by thread (`sortInsts`), route to IQ/LSQ (combinational), push to skid on stall. |

Dispatch is a single-cycle combinational stage; its state (skid buffer, FSM) is committed in `@update_ff` at the clock edge.

### 4.2 Per-Cycle Phase Ordering (Dispatch-local)

`@update_ff` runs before `@update_once`. No interface calls inside `@update_ff`. Phase numbers align with the parent IEW spec; phases Dispatch does not own are marked accordingly.

```
Cycle N (tick):
  Phase 1: Preparation (@update_ff)
    - Reset updatedQueues (dispatch contribution)
    - Commit pending skid push/pop/clear from previous cycle's @update_once decisions
    - Commit pending dispatchStatus[tid] transitions

  Phase 2: sortInsts (@update_once, combinational)
    - sortInsts()                          [demux Rename inputs by thread into insts[tid]]
    - tally fetched_invalid_executed_count[tid]

  Phase 3: Dispatch (per thread, @update_once)
    - checkSignalsAndUpdate(tid)           [read bc_iew_squash, bc_iew_rob_squashing, ic_drain, ic_squash]
    - dispatchInsts(tid)                   [route to IQ/LSQ via §3.1; manage skid buffer via §3.2]

  Phase 4: Execute + Writeback (NOT owned by Dispatch — ReadOperand/FUPool/LSQ/WriteBack)

  Phase 5: Status broadcast (@update_once / @update_ff)
    - contribute to free-entry broadcast (via IEW Control aggregation)
    - assert iew_block / iew_unblock / bc_dispatched* (combinational)
```

> **Phase ordering constraints (cross-block):** Dispatch (Phase 3) runs before Execute/Writeback (Phase 4) and before Commit-driven updates (Phase 5). Newly dispatched instructions may be ready to issue, so the IQ ready queue must be populated before `scheduleReadyInsts()` (see [IEW_Block_Spec.md](IEW_Block_Spec.md) parent overview).

### 4.3 Combinational vs. Registered Signal Classification

| Category | Timing | Examples |
|----------|--------|----------|
| Forward pipeline register (input) | Registered (`renameToIEWDelay`) | `ri_valid`, `ri_insts`, `ri_size` |
| Self-generated control (output) | Combinational | `iew_block`, `iew_unblock`, `bc_dispatched`, `bc_dispatched_to_lq`, `bc_dispatched_to_sq` |
| Dispatch outputs (to IQ/LSQ) | Combinational (dispatch cycle) | `iq_insert_*`, `lsq_insert_*` |
| Backward bus Commit→IEW (input) | Registered (`commitToIEWDelay`) | `bc_iew_squash`, `bc_iew_rob_squashing` |
| Free-entry status (input, from IQ/LSQ) | Combinational | `iq_free_entries`, `lsq_free_lq_entries`, `lsq_free_sq_entries` |
| IEW Control broadcast (input) | Combinational (control-plane) | `ic_squash`, `ic_drain` |

### 4.4 One-Shot / Sticky Notes

| Signal | Type | Consequence |
|--------|------|-------------|
| `bc_iew_squash` | One-shot (1-cycle pulse, registered) | Must be consumed the cycle it arrives; drives skid clear + FSM `Squashing` entry. |
| `bc_iew_rob_squashing` | Held (during ROB walk) | Keeps Dispatch in `Squashing`; both this and `bc_iew_squash` must deassert before returning to `Running`/`Blocked`. |
| `iew_unblock` | Combinational pulse | Asserted for one cycle when the skid drains (Unblocking → Running). |

---

## 5. Major Data Flows

### 5.1 Dispatch → IQ/LSQ Flow

```
Rename (rename_to_iew) → Dispatch
    ↓ sortInsts() demux by tid → insts[tid]
    ↓ per-instruction type routing (§3.1)
    ├─→ IQ.insert (iq_insert_*, qualifier 00/01/10)
    └─→ LSQ.insertLoad / insertStore (lsq_insert_*)
    ↓ on IQ/LSQ full or BW exceeded → skidBuffer.push, iew_block to Rename
    ↓ on skid drain (Unblocking)      → iew_unblock to Rename
    ↓ bc_dispatched / bc_dispatched_to_lq / bc_dispatched_to_sq → Rename (accounting)
```

### 5.2 Skid Buffer Drain Flow

```
dispatchStatus[tid] == Blocked (stall detected)
    ↓ Rename inputs pushed into skidBuffer[tid]; iew_block[tid] asserted
    ↓ stall clears → dispatchStatus[tid] = Unblocking
    ↓ skid has STRICT priority over new Rename inputs:
       while (dis_num_inst < dispatchWidth and !skid.empty):
           inst = skid.pop(); dispatchOne(inst, tid)
       new Rename inputs → skid.push() (drained later, FIFO order)
    ↓ skid empty → dispatchStatus[tid] = Running; iew_unblock[tid] pulse
```

### 5.3 Squash → Skid Clear Flow

```
bc_iew_squash[tid] (Commit, registered) → Dispatch
    ↓ skidBuffer[tid].clear() (one-cycle invalidate)
    ↓ dispatchStatus[tid] = Squashing (@update_ff)
    ↓ while bc_iew_rob_squashing held: drain Rename inputs via emptyRenameInsts()
    ↓ both deasserted + no stall → Running; both deasserted + stall → Blocked
```

> IQ/LSQ/FUPool squash propagation is handled by IEW Control (`ic_squash` broadcast). Dispatch only clears its own skid + FSM.

---

## 6. Control FSM States

### 6.1 Per-Thread Dispatch FSM (`dispatchStatus[tid]`)

Extracted from IEW §6.1. Owned by Dispatch.

```
                  ┌──────────┐
        ┌────────│ Running  │◄──────────────────┐
        │        └────┬─────┘                   │
        │             │ stall (IQ/LSQ full, BW) │
        │             ▼                         │
        │        ┌──────────┐  stall clears     │
        │        │ Blocked  │──────────────────►│
        │        └────┬─────┘                   │
        │             ▼                         │
        │        ┌────────────┐  skid empty     │
        │        │ Unblocking │────────────────►│
        │        └────────────┘                 │
        │                                        │
 squash │          ┌────────────┐  squash        │
 (bc_iew_squash)   │ Squashing  │──deasserted──►│
        └─────────►└────┬───────┘                │
                        │ robSquashing held      │
                        │ + stall persists       │
                        ▼                        │
                   ┌──────────┐                  │
                   │ Blocked  │─────────────────►│
                   └──────────┘                  │
                                                   │
        ┌──────────┐   insts arrive               │
        │  Idle    │─────────────────────────────►│
        └──────────┘                              │
```

| State | Entry Condition | Actions | Exit Condition |
|-------|----------------|---------|----------------|
| **Running** | Default; stall cleared | Dispatch from `insts[tid]` (Rename inputs) | Stall or squash |
| **Blocked** | IQ full, LSQ full, BW exceeded, or `ic_drain` | Move Rename inputs to skid; assert `iew_block[tid]` | Stall clears → `Unblocking` |
| **Unblocking** | `Blocked` + stall cleared | Dispatch from `skidBuffer[tid]` (strict priority); push new Rename inputs to skid | Skid empty → `Running` (assert `iew_unblock[tid]`) |
| **Squashing** | `bc_iew_squash` (initial) or `bc_iew_rob_squashing` (held) | Clear skid buffer (one cycle); drain Rename inputs via `emptyRenameInsts()` | Both `bc_iew_squash` and `bc_iew_rob_squashing` deasserted + no stall → `Running`; both deasserted + stall → `Blocked` |
| **Idle** | No instructions to dispatch and no internal activity | No dispatch; wait for incoming instructions | Instructions arrive → `Running` |

> **Two squash signals:** `bc_iew_squash` (one-shot, registered) triggers the initial squash; `bc_iew_rob_squashing` (held during ROB walk) keeps Dispatch in `Squashing`. Both must be deasserted before returning to `Running`/`Blocked`. Execute/Writeback (Phase 4) is **not** gated by `robSquashing` — squashed instructions are filtered individually via `isSquashed()` checks in the datapath blocks (ReadOperand, FUPool, LSQ, WriteBack).

> **Dispatch FSM vs. Execute/Writeback status:** Dispatch owns only the per-thread dispatch FSM above. The Execute/Writeback status (`exeStatus`, Active/Inactive) and the overall IEW status are owned by IEW Control (see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)).

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width; `dispatchWidth` must be ≤ `MaxWidth` |
| `dispatchWidth` | — | Max instructions dispatched per cycle |
| `MaxThreads` | compile-time | Max hardware thread count |
| `numThreads` | 1 | Hardware threads (≤ `MaxThreads`) |
| `skidBufferMax` | `(renameToIEWDelay + 1) × renameWidth` | Per-thread skid buffer depth |
| `renameWidth` | — | Rename bandwidth (instructions renamed per cycle) |
| `IQSize` | — | Instruction Queue capacity (consumed for atomicity check) |
| `LQSize` | — | Load Queue capacity (consumed for atomicity check) |
| `SQSize` | — | Store Queue capacity (consumed for atomicity check) |
| `MaxDestRegs` | compile-time | Max destination registers per instruction (referenced) |
| `MaxSrcRegs` | compile-time | Max source registers per instruction (referenced) |
| `renameToIEWDelay` | — | Pipeline register delay Rename→IEW (drives `skidBufferMax`) |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW (backward bus: `bc_iew_squash`, `bc_iew_rob_squashing`) |
| `SMTDispatchBandwidthModel` | `shared` | `shared` (total `dispatchWidth` across threads with arbiter, recommended) or `per_thread` (matches gem5) |
| `SMTDispatchArbiterPolicy` | `oldest_first` | `oldest_first` (mandatory default), `round_robin`, or `iteration_order` (matches gem5) |

### 7.1 Validation Constraints

```
assert(dispatchWidth <= MaxWidth)
assert(skidBufferMax  == (renameToIEWDelay + 1) * renameWidth)
assert(numThreads     <= MaxThreads)
```

---

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| Dispatch routing (`sortInsts`, `dispatchOne`, atomicity check) | Combinational (`@update_once`) — pure routing of `rename_to_iew` to IQ/LSQ based on type |
| Skid buffer (push / pop / clear) | State (`@update_ff`) — committed at clock edge; the `@update_once` block buffers the push/pop/clear decisions into per-thread `pending_*` wires consumed by `@update_ff` |
| `dispatchStatus[tid]` | State (`@update_ff`) — FSM transitions committed at clock edge |
| `iew_block` / `iew_unblock` / `bc_dispatched*` | Combinational (`@update_once`) — self-generated control, point-to-point to Rename |
| `iq_insert_*` / `lsq_insert_*` | Combinational (`@update_once`) — `CallerIfcCL` calls to IQ/LSQ in the dispatch cycle |
| `iq_free_entries` / `lsq_free_lq_entries` / `lsq_free_sq_entries` (consumed) | Combinational read from IQ/LSQ — used for the atomicity check-before-insert |
| `bc_iew_squash` / `bc_iew_rob_squashing` (consumed) | Registered backward-bus inputs — read in `checkSignalsAndUpdate()` (`@update_once`) |
| `ic_squash` / `ic_drain` (consumed from IEW Control) | Combinational control-plane inputs — read in `checkSignalsAndUpdate()` (`@update_once`) |
| Callee interface (`rename_to_iew` from Rename) | `CalleeIfcCL` — buffers request into `pending_*` (Layer 1); `@update_ff` (Layer 5) commits to `state_*` (the registered pipeline-register input) |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` |
| `pending_*` pattern for skid operations | `@update_once` writes per-thread `pending_skid_push[tid][]`, `pending_skid_pop[tid]`, `pending_skid_clear[tid]` combinational wires; `@update_ff` applies them to `skidBuffer[tid]` and clears the wires |
| `pending_*` pattern for FSM | `@update_once` writes `pending_dispatch_status[tid]` (next-state); `@update_ff` commits `dispatchStatus[tid] <<= pending_dispatch_status[tid]` |

> **No datapath in Dispatch:** Dispatch makes no `CallerIfcCL` calls to FUPool, ReadOperand, WriteBack, PhysRegFile, Scoreboard, or ROB. Its only `CallerIfcCL` outputs are `iq_insert_*` (to IQ) and `lsq_insert_*` (to LSQ). All other coordination flows through IEW Control (`ic_*` broadcasts) or the backward bus.
