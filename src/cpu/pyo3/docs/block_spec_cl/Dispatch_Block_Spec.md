# Dispatch Block — Block Specification

> **Parent spec:** [IEW_Block_Spec.md](IEW_Block_Spec.md)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (control plane):** [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared):** [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (dispatch path: `sortInsts`, `dispatchInsts`, `checkSignalsAndUpdate`, `skidInsert`, `skidBuffer`, `dispatchStatus`); ADR 0007

Dispatch is the **control-plane** sub-block of IEW responsible for the Dispatch pipeline stage. It receives renamed instructions from Rename, routes them to the IQ and/or LSQ based on instruction type, manages the per-thread skid buffer that absorbs Rename inputs when dispatch stalls, and owns the 5-state per-thread dispatch FSM. Per ADR 0007, IEW is split into a control plane (Dispatch + IQ + IEW Control) and datapath siblings (ReadOperand, FUPool, LSQ, WriteBack). Dispatch owns **no datapath**: it performs no FU allocation, no execute, no writeback. It DOES own the skid buffer, the dispatch routing logic, the `iq_insert_*` / `lsq_insert_*` producer signals, the dispatch-cycle computation of the `{cluster_id, iq_local_id}` IQ-entry addressing pair from the returning `iq_dispatch` (ADR 0033, integrated by ADR 0043 §20 G-39 — §1.2, §2.4), and the dispatch-occupancy backward-bus signals (`iew_block`, `iew_unblock`, `bc_dispatched*`).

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
| `iq_insert_src_ready[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs | Dispatch → IQ | Per-slot per-source initial readiness (from `DynInst.readySrcIdx[]`). Drives IQ shadow scoreboard init at insert (IQ §3.1 `iqii_src_ready`). |
| `iq_insert_qualifier[MaxWidth]` | 2 each | Dispatch → IQ | `00` = normal, `01` = non-speculative, `10` = barrier |
| `iq_insert_size` | log2(MaxWidth+1) | Dispatch → IQ | Number of valid insert slots |
| ~~`iq_insert_full`~~ | ~~1~~ | ~~IQ → Dispatch~~ | ~~IQ full (insert rejected — gates atomicity check)~~ **STRUCK (ADR 0033, integrated by ADR 0043 §20 G-39).** The fire-and-forget aggregate full flag is superseded by the batched `iq_dispatch.rdy()` guard — true iff the cluster has at least `len(reqs)` free slots **counting pending inserts** (ruling note below); the atomicity check-before-insert (§3.1) reads that guard. |
| ~~`iq_insert_ack[MaxWidth]`~~ | ~~MaxWidth~~ | ~~IQ → Dispatch~~ | ~~Per-slot insert acknowledged~~ **STRUCK (ADR 0033, integrated by §20 G-39).** Acceptance without identity is superseded by the **return-value row** below — the slot is no longer chosen inside the IQ's `@update_ff` commit, unseen by the caller. |
| `iq_insert_idx[MaxWidth]` | log2(ClusterIQSize) each | IQ → Dispatch | **Return value of the batched `iq_dispatch` (ADR 0033; integrated by ADR 0043 §20 G-39).** Per accepted slot, the IQ-entry **local index** allocated for the insert (combinational free-slot scan in index order, no state mutation; entries marked `valid=True` in the IQ's `@update_ff`). Dispatch computes the global ID `cluster_base + local_index` — and thereby the addressing pair `{cluster_id, iq_local_id}` — from it in the same cycle (§2.4), and puts the pair on the LSQ insert payloads (§1.3). |
| `iq_free_entries` | log2(IQSize+1) | IQ → Dispatch | Available IQ entries (consumed for the atomicity check; the backward-bus broadcast `bc_free_iq_entries` is aggregated by IEW Control — see §1.5) |

> **Signal-level view of `CalleeIfcCL` methods (H4 alignment):** The signal table above is a signal-level view of the `CalleeIfcCL` methods defined in IQ §3.1 (`insert`, `insertNonSpec`, `insertBarrier`, `recordProducer`). ~~`iq_insert_full` is an aggregate full flag derived from the per-slot `rdy()` guards, used for the atomicity check-before-insert (§3.1). Per-slot acceptance is reflected on `iq_insert_ack[MaxWidth]` (= `insert.rdy()` per slot, IQ §3.1).~~ **STRUCK (ADR 0033, integrated by ADR 0043 §20 G-39):** the atomicity check-before-insert (§3.1) now reads the batched `iq_dispatch.rdy()` guard, and acceptance is the **return value** `iq_insert_idx[MaxWidth]` — the entry's local index (ruling note below). The check-before-insert guarantees all inserts pass `rdy()` before any call is made, so per-slot NACKs do not occur in normal operation (matching gem5 `iew.cc:942-974` check-before-insert).

> **Returning `iq_dispatch` — Dispatch is the producer of `{cluster_id, iq_local_id}` (ADR 0033; integrated by ADR 0043 §20 G-39; the consumer-side statement of the same ruling is [IQ_Block_Spec.md](IQ_Block_Spec.md) §4.6 — this spec's producer half must match it exactly).** The fire-and-forget insert shape ~~(the slot chosen *inside* the IQ's `@update_ff` commit, the caller never learning it)~~ is **superseded**: the IQ's per-cluster dispatch-insert interface **returns the local index on insert**, and **Dispatch computes the global ID** `cluster_base + local_index` — hence the addressing pair `(cluster_id, iq_local_id)` — from that return, **and puts the pair on the LSQ's `insert_load`/`insert_store`** (§1.3), where the LSQ stores it on the uop record so the dispatch echo (`iq_dispatch_echo`, W1 — LSQv2 Block §3.1/§3.5(d), IQ §4.6) has a source on the record it addresses. Concretely, per ADR 0033: `iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]` is a **batched** call — **one per non-empty cluster per cycle** (Dispatch groups its dispatch-width instructions by target cluster); the method body combinationally scans the cluster's free slots in index order and returns up to `len(reqs)` distinct local indices with **no state mutation** (entries marked `valid=True` in the IQ's `@update_ff`, the returned indices stored in the IQ's `pending_inserts` paired with their reqs); `rdy()` is true iff the cluster has at least `len(reqs)` free slots counting pending inserts, else Dispatch blocks and retries the same batch next cycle; and for each returned `local_index` Dispatch computes the global id `cluster_base + local_index` in the same `@update_once` — the pair is held on the dispatch-cycle scratch of §2.4 — and proceeds to producer dedup + `setProducer` on each dest (ADR 0033 §2). The pair then rides the insert ports (§1.3), the LSQ stores it on the uop record, and the echo addresses the entry with it. **Rejected alternative (ADR 0043 §20 G-39):** re-homing the fields on an in-LSQ record — it resurrects the per-uop parameter `VecUopEntries` was deleted for (§20 G-5 already said so).

### 1.3 Dispatch → LSQ: `lsq_insert_*` (Combinational, dispatch cycle)

Dispatch is the **producer**; the LSQ is the consumer (see [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §3.1 — the frozen insert ports). Extracted from IEW §1.10 (insert portion only — execute/commit/writeback signals belong to LSQ/WriteBack).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_insert_load_valid` | 1 | Dispatch → LSQ | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth + `{cluster_id, iq_local_id}` | Dispatch → LSQ | Load instruction to insert, **carrying the IQ-entry addressing pair `{cluster_id, iq_local_id}`** — computed by Dispatch from the `iq_dispatch` return value in the same cycle (§1.2, §2.4; ADR 0043 §20 G-39). The LSQ stores the pair on the uop record so the dispatch echo (`iq_dispatch_echo`, W1 — LSQv2 Block §3.1/§3.5(d)) has a source — the same pair the scalar and vector execute ports already carry at issue. |
| `lsq_insert_store_valid` | 1 | Dispatch → LSQ | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth + `{cluster_id, iq_local_id}` | Dispatch → LSQ | Store instruction to insert, **carrying `{cluster_id, iq_local_id}`** — same producer, same cycle (§1.2, §2.4; ADR 0043 §20 G-39), same LSQ-stores-it-on-the-uop-record contract. |
| `lsq_insert_is_atomic` | 1 | Dispatch → LSQ | Atomic marker |
| `lsq_insert_is_store_cond` | 1 | Dispatch → LSQ | Store-conditional marker |
| `lsq_insert_full` | 1 | LSQ → Dispatch | LSQ full (combined; gates atomicity check) |
| `lsq_insert_ack` | 1 | LSQ → Dispatch | Insertion acknowledged |
| `lsq_free_lq_entries` | log2(LQSize+1) | LSQ → Dispatch | Free LQ entries (consumed for atomicity check; aggregated onto backward bus by IEW Control) |
| `lsq_free_sq_entries` | log2(SQSize+1) | LSQ → Dispatch | Free SQ entries (consumed for atomicity check; aggregated onto backward bus by IEW Control) |

> **Signal-level view of `CalleeIfcCL` methods (H4 alignment):** The signal table above is a signal-level view of the `CalleeIfcCL` methods defined in LSQ §1.1 (`insert_load` / `insert_store`). `lsq_insert_full` is an aggregate full flag derived from the `rdy()` guards (`state_lq_count[tid] < LQSize` / `state_sq_count[tid] < SQSize`, LSQ §1.1). The check-before-insert guarantees all inserts pass `rdy()` before any call is made, so per-slot NACKs do not occur in normal operation (matching gem5 `iew.cc:942-974` check-before-insert).

> **`dispatch_slot` (Design C, plan-set 2026-09-26, ADR 0042):** every `insert_load`/`insert_store` call carries `dispatch_slot=view_idx`, the dispatch loop's within-bundle index (0 = oldest in the batch). The LSQ uses it to decide same-cycle load/store age by a plain `<` (the retired same-cycle seqnum compare survives only as a raising checker). Alongside it, Dispatch passes `alloc_no=head_alloc_no` (P7 position key) and `rob_idx`. All four insert call sites pass `view_idx`. **Since ADR 0043 §20 G-39 the same calls also carry `{cluster_id, iq_local_id}`** (the `lsq_insert_load_inst`/`lsq_insert_store_inst` rows above) — the addressing key of the W1 dispatch echo, computed by Dispatch from the `iq_dispatch` return (§1.2).

> **CL-baseline bandwidth limitation (M1):** The LSQ accepts one load and one store per cycle per thread (single `pending_ins_load` / `pending_ins_store` slot, LSQ §1.1). gem5 allows up to `dispatchWidth` loads/stores per cycle (`iew.cc:1015, 995, 1026`). For workloads with multiple same-type memory ops in one rename group, Dispatch will serialize them across cycles via skid buffering. To recover full gem5 bandwidth, the LSQ pending-insert slots should be widened to `MaxWidth` (recommended future change to the LSQ spec); Dispatch's interface and FSM already support this via the check-before-insert + skid mechanism. **This one-load-one-store-per-cycle bound is exactly what makes `dispatch_slot` sufficient as the same-cycle age key:** at most one load and one store can be pending for a thread in a cycle, so a plain slot compare orders that single pair (it generalizes if the pending slots are later widened, since `view_idx` orders the whole bundle).

### 1.4 Dispatch ↔ IEW Control: `ic_*` (Control-plane broadcast, consumed by Dispatch)

Per ADR 0007, IEW Control owns squash/drain/retry coordination and broadcasts `ic_*` control signals to all sub-blocks. Dispatch consumes `ic_squash` and `ic_drain`. See [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | IEW Control → Dispatch | Combinational (control-plane) | Coordinated squash broadcast from IEW Control to the **non-time-critical** sub-blocks (IQ, LSQ, FUPool, ReadOperand, WriteBack) — NOT Dispatch's skid clear. Dispatch consumes `ic_squash` only for sub-block synchronization awareness; the time-critical skid-buffer clear and FSM `Squashing` transition are driven directly by `bc_iew_squash` (§1.5) to preserve original IEW dispatch timing (per IEW round-3 §3.2 resolution — gem5-faithful, `iew.cc:727-738`). |
| `ic_drain[MaxThreads]` | MaxThreads | IEW Control → Dispatch | Combinational (control-plane) | Drain command. Forces `dispatchStatus[tid] = Blocked` and suppresses new dispatch (see §3.4, §6.1). |

### 1.5 Backward Bus Signals — Dispatch section

Dispatch **produces** the dispatch-occupancy backward-bus signals (point-to-point to Rename) and **consumes** the squash backward-bus signals (from Commit). Extracted from IEW §1.6 (dispatch-related rows only).

**Produced by Dispatch (point-to-point to Rename, combinational):**

| Signal | Width | Timing | Source | Description |
|--------|-------|--------|--------|-------------|
| `iew_block[MaxThreads]` | MaxThreads | Combinational (self) | Dispatch | Block dispatch (IQ/LSQ full, BW exceeded, or drain). Dedicated Dispatch→Rename wire. Asserted **only when transitioning into `Blocked` from `Running` or `Idle`** (i.e., `dispatchStatus[tid]` was neither `Blocked` nor `Unblocking` this cycle), matching gem5 `iew.cc:527-531`. Not re-asserted when already `Blocked` or `Unblocking`, to prevent redundant TimeBuffer writes. |
| `iew_unblock[MaxThreads]` | MaxThreads | Combinational (self) | Dispatch | Unblock dispatch (skid buffer drained). Dedicated Dispatch→Rename wire. Asserted as a pulse when `dispatchStatus[tid]` transitions Unblocking → Running (skid empty). |
| `bc_dispatched[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Instructions dispatched this cycle (Rename `instsInProgress` accounting). Includes squashed-on-arrival instructions (Rename bandwidth accounting). |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Loads dispatched to LQ this cycle (Rename `loadsInProgress`). |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Combinational (self) | Dispatch | Stores/atomics dispatched to SQ this cycle (Rename `storesInProgress`). Atomics occupy SQ slots and are counted via `IsStore || IsAtomic` (C2, matching gem5 `iew.cc:459-461`). |

**Consumed by Dispatch (from backward bus, registered `commitToIEWDelay`):**

| Signal | Width | Timing | Source | Description |
|--------|-------|--------|--------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (`commitToIEWDelay`) | Commit | Squash request for IEW. Dispatch processes this directly: transitions `dispatchStatus[tid] → Squashing` and starts the multi-cycle skid walk (M2, §3.3 — `SquashWidth` entries/cycle with per-entry `bc_dispatched*` counting, matching gem5 `iew.cc:455-467`). This is the **time-critical** skid-clear path; `ic_squash` (§1.4) does NOT drive it. |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Registered (held during ROB walk) | Commit | ROB is in squash mode. Keeps Dispatch in `Squashing` while held. Does NOT gate Execute/Writeback (squashed instructions are filtered individually via `isSquashed()` in the datapath blocks). |

> **Free-entry backward-bus aggregation (cross-reference):** `bc_free_iq_entries`, `bc_free_lq_entries`, `bc_free_sq_entries` are queried by Dispatch **indirectly** — Dispatch reads `iq_free_entries` / `lsq_free_lq_entries` / `lsq_free_sq_entries` (§1.2, §1.3) for its atomicity check-before-insert (§3.1), but the actual backward-bus broadcast of these free-entry counts to Rename is aggregated by IEW Control as `ic_backward_bus` (per ADR 0007 / round-2 §"Cross-Block Interface Changes"). Dispatch does not itself drive these backward-bus wires.

> **ic_squash vs bc_iew_squash — gem5-faithful skid-clear path (round-3 IEW §3.2 resolution):** Dispatch's time-critical skid-buffer clear and `Squashing` FSM entry are driven **directly** by `bc_iew_squash` (the Commit backward-bus signal, registered through `commitToIEWDelay`), NOT by `ic_squash` from IEWControl. This matches gem5 `iew.cc:727-738` exactly: `IEW::squash(tid)` reads `fromCommit->commitInfo[tid].squash` directly (no intermediate control-block hop). `ic_squash` coordinates the *non-time-critical* squash responses of IQ/LSQ/FUPool/ReadOperand/WriteBack (multi-cycle invalidate walks / filter checks), where centralizing fanout in IEW Control is a sensible HW pattern. Forcing Dispatch's single-cycle, time-critical skid clear through IEW Control would add critical-path depth (combinational) or a cycle of latency (registered) with no HW benefit. The sibling [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) §1.3 must be updated to remove Dispatch from `ic_squash`'s skid-clear consumer description; this Dispatch spec is the gem5-faithful reference. (Cross-reference: round-3 changes doc `0003-o3-execute-round3-resolutions.md` §3 "IEW 3.2".)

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
| **Ports** | 1 write port (push tail) + 1 read port (pop head). During `Unblocking`, both are exercised in the same cycle (pop head for dispatch, push tail for new Rename inputs). Since pop and push address different locations (head vs tail), a 1R1W (simple-dual-port) SRAM implements this directly; a single-port SRAM must time-multiplex (head read first, then tail write) within the cycle. (L2 — corrects the prior "time-multiplexed since dispatch reads either skid or Rename" wording, which missed the Unblocking same-cycle pop+push.) |
| **Push trigger** | Dispatch blocked (`dispatchStatus[tid] == Blocked`) or stall detected mid-dispatch (IQ/LSQ full, BW exceeded). New Rename inputs arriving during `Unblocking` are also pushed (skid has strict priority). |
| **Pop priority** | During `Unblocking`, the skid buffer has **strict priority** over new Rename inputs — new inputs are pushed into the skid (no round-robin arbitration). Pop uses peek-then-pop-on-success discipline (C1, §3.2): `front()` is peeked, dispatched, and popped only on `OK`/`SQUASHED`; on `STALLED` the inst stays at `front()`. |
| **Drain completion** | When skid empty AND no mid-drain stall this cycle → `dispatchStatus[tid] = Running`, assert `iew_unblock[tid]` (combinational pulse). On mid-drain stall, transition Unblocking → Blocked with `iew_unblock` explicitly deasserted (H2, §3.2). |
| **Squash** | Multi-cycle walk paced at `SquashWidth` entries per cycle (M2, matching gem5 `iew.cc:455-467` and LSQ §1.3 squash pacing). Each invalidated entry is counted into `bc_dispatched[_to_lq/_to_sq]` based on `IsLoad`/(`IsStore`\|\|`IsAtomic`) (C2) — NOT a single-cycle bulk valid-bit clear. The `Squashing` FSM state is held until the walk completes. See §3.3. |
| **HW mapping** | For typical params (`renameToIEWDelay=1`, `renameWidth=8`), depth = 16 entries. |

> **Depth rationale:** The skid buffer must hold all instructions that can be in flight in the Rename→IEW pipeline register plus one cycle of Rename output, so that a stall detected at Dispatch never loses an instruction. `(renameToIEWDelay + 1) × renameWidth` bounds the worst case.

### 2.3 Cross-Phase Tick State (Dispatch-local)

| Variable | Set True | Set False | Purpose |
|----------|----------|-----------|---------|
| `updatedQueues` (dispatch contribution) | Dispatch/issue activity this cycle | Start of next `tick()` | Gates the free-entry broadcast contribution originating from Dispatch (Phase 5, via IEW Control aggregation). |

> **Child-block internals** (IQ dependency graph, LSQ LQ/SQ) are specified in their own block specs. Dispatch does not re-specify them.

### 2.4 IQ Allocation Scratch (dispatch-cycle, ADR 0043 §20 G-39)

NOT `@update_ff` state — combinational within the dispatch cycle (`@update_once`), produced from the batched `iq_dispatch` return value (§1.2) and consumed by `setProducer` and by the LSQ insert payloads (§1.3, §3.1) in the same cycle. It is the scratch on which Dispatch **computes and holds** the global ID / addressing pair; the durable copy lives on the LSQ's uop record, not in Dispatch.

| Variable | Type | Description |
|----------|------|-------------|
| `alloc_cluster[MaxWidth]` | log2(NumClusters) each | Per-slot target cluster of the IQ insert (the `cluster_id` half of the pair — `route_to_cluster(inst.opClass)`, IQ §5.1). |
| `alloc_local_id[MaxWidth]` | log2(ClusterIQSize) each | Per-slot IQ-entry **local index** returned by the target cluster's batched `iq_dispatch` call (§1.2's `iq_insert_idx[MaxWidth]`). |
| `iq_entry_pair[MaxWidth]` | `{cluster_id, iq_local_id}` | The addressing pair Dispatch holds for each inserted instruction this cycle: `cluster_id = alloc_cluster[slot]`, `iq_local_id = alloc_local_id[slot]`. Equivalently the returned `local_index` folded with `cluster_base` into the global ID `cluster_base + local_index` (ADR 0033) and back — the two spellings are the same value, one name for the Scoreboard producer bookkeeping (`setProducer`), one for the entry address. Consumed by the `lsq_insert_load_inst`/`lsq_insert_store_inst` payloads (§1.3) so the LSQ can store it on the uop record; cleared by the next dispatch cycle — Dispatch does not retain it. |

---

## 3. Functionalities

### 3.1 Dispatch Routing (Combinational, dispatch cycle)

Routes each renamed instruction to IQ and/or LSQ based on its type. The first matching row determines routing; an instruction matches exactly one row. Extracted from IEW §3.1.

**Atomicity (check-before-insert):** for instructions requiring both IQ and LSQ insertion (loads, stores, atomics), both must succeed in the same cycle or neither proceeds. The check is ~~`!iq_insert_full && !lsq_insert_full`~~ `iq_dispatch.rdy() && !lsq_insert_full` (for the relevant queue(s) — load → LQ, store/atomic → SQ): the IQ half is the **batched** `iq_dispatch.rdy()` guard — true iff the cluster has at least `len(reqs)` free slots **counting pending inserts** (§1.2's ruling note; ADR 0033, integrated by ADR 0043 §20 G-39) — the fire-and-forget `iq_insert_full` flag being struck; the LSQ half is unchanged. The per-queue full flags are derived from the free-entry counts: `lsq_lq_full = (lsq_free_lq_entries == 0)`, `lsq_sq_full = (lsq_free_sq_entries == 0)`. On failure, Dispatch blocks the thread and pushes the instruction into the skid buffer (and, on the IQ side, retries the **same batch** next cycle — §1.2).

| Instruction Type | IQ Insertion | LSQ Insertion | IQ Qualifier | `setCanCommit` at dispatch |
|------------------|--------------|---------------|--------------|----------------------------|
| **Non-memory op** | `iq_insert` (normal) | — | `00` | — |
| **Load** (`IsLoad`) | `iq_insert` (normal) | `lsq_insert_load` | `00` | — |
| **Store** (`IsStore`) | `iq_insert` (normal) | `lsq_insert_store` | `00` | — |
| **Atomic / Store-conditional** (`IsAtomic` / `IsStoreConditional`) | `iq_insert` (non-spec) | `lsq_insert_store` (`is_atomic`/`is_store_cond`) | `01` | Yes (via Rename→ROB `rob_insert_set_can_commit`) |
| **Barrier** (`IsBarrier`) | `iq_insert` (barrier) | — | `10` | Yes |
| **Non-speculative non-mem** (`IsNonSpeculative`) | `iq_insert` (non-spec) | — | `01` | Yes |
| **NOP** (`IsNop`) | bypass | bypass | — | Yes (mark issued+executed+can_commit at Rename; `recordProducer` is called by Dispatch — L1, matching gem5 `iew.cc:1058` — but is a no-op inside the IQ for canonical RISC-V NOPs with `numDestRegs == 0`) |

> **Update (ADR o3_core 0006, 2026-07-23):** Dispatch owns only the **INSERT** side of non-speculative instructions (`insertNonSpec` with `iq_insert_qualifier = 01`, rows 4 and 6 above). The **READINESS** side — releasing a non-speculative instruction for issue once it reaches the ROB head at Commit — is owned by Commit→IEW, NOT by Dispatch. Per [ADR 0006](../changes/o3_core/adr/0006-iew-nonspec-internal-fanout.md) (Accepted), IEW's `scheduleNonSpec` CalleeIfcCL is **removed**; it is replaced by `nonSpecInstReady` which internally fans out to all 5 IQ clusters AND the LSQ in one shot (was previously aliased to LSQ only). Commit exposes a single `nonSpecInstReady` CallerIfcCL; O3ControlCL aliases it; O3CoreCL wires `s.control.nonSpecInstReady //= s.iew.nonSpecInstReady` (single `//=`). This does NOT change Dispatch's interfaces — Dispatch still calls `insertNonSpec` to insert; the release path is separate. The `iq_insert_qualifier = 01` (non-spec) rows above are unchanged. See [IQ_Block_Spec.md](IQ_Block_Spec.md) §5.7 (`scheduleNonSpec`) and [IEW_Block_Spec.md](IEW_Block_Spec.md) for the release-path details.

**Pseudo-code (per-instruction dispatch routing, combinational `@update_once`):**
```
# Status enum returned by dispatchOne so the caller (§3.2) controls pop + FSM transitions (C1).
# Values: OK (inserted / squashed-on-arrival skip / NOP bypass), STALLED (IQ/LSQ full),
#         SQUASHED (squashed-on-arrival, counted but not inserted).
dispatchOne(inst, tid) -> Status:
    if inst.isSquashed:
        bc_dispatched[tid]++              # Rename bandwidth accounting
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++   # C2: atomics occupy SQ (iew.cc:459-461, 803-805, 932-933, 1008, 1044)
        return SQUASHED

    if inst.IsNop:
        # NOP bypasses IQ/LSQ; marked issued+executed+can_commit at Rename.
        # Dispatch calls iq.recordProducer(inst) (L1, matching gem5 iew.cc:1058);
        # for canonical RISC-V NOPs (numDestRegs == 0) this is a no-op inside the IQ.
        iq.recordProducer(inst)               # CallerIfcCL to IQ
        bc_dispatched[tid]++
        return OK

    # Atomicity pre-check (check-before-insert). On failure, return STALLED;
    # the caller (§3.2) is responsible for block(tid): skid push + FSM transition
    # + iew_block assertion + iew_unblock deassertion (matching gem5 iew.cc:522-538).
    # OLD: `if need_iq and iq_insert_full: return STALLED` — the fire-and-forget full
    # flag is STRUCK (ADR 0033, integrated by ADR 0043 §20 G-39, §1.2).
    need_iq  = True
    need_lsq = inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional
    if need_iq  and not iq_dispatch.rdy():  return STALLED   # batched guard: free slots counting pending inserts (§1.2); the batch is retried unchanged next cycle
    if need_lsq and (inst.IsLoad  and lsq_lq_full or
                     (inst.IsStore or inst.IsAtomic or inst.IsStoreConditional) and lsq_sq_full):
        return STALLED

    # IQ allocation FIRST (ADR 0033 returning `iq_dispatch`, integrated by §20 G-39): the
    # (batched — one call per non-empty cluster per cycle, shown per-slot here for
    # readability) insert RETURNS the entry's local index. Dispatch computes the global
    # id / the (cluster_id, iq_local_id) pair in the same @update_once and HOLDS it on
    # the §2.4 scratch — the fire-and-forget shape (slot chosen inside the IQ's
    # @update_ff commit, caller never learning it) is superseded (§1.2). The pair must
    # be in hand BEFORE the LSQ route below, since it rides the insert payload.
    if inst.IsBarrier:
        iq_insert_qualifier = 0b10        # barrier
    elif inst.IsAtomic or inst.IsStoreConditional or inst.IsNonSpeculative:
        iq_insert_qualifier = 0b01        # non-speculative
    else:
        iq_insert_qualifier = 0b00        # normal
    local_index = iq_dispatch.insert(inst, iq_insert_qualifier)  # -> int: the IQ-entry LOCAL INDEX (return value, §1.2)
    iq_entry_pair[slot] = {cluster_id: route_to_cluster(inst.opClass),
                           iq_local_id: local_index}             # §2.4; global id = cluster_base + local_index (same cycle, for setProducer)

    # Route to LSQ (if memory) — the inst payload carries {cluster_id, iq_local_id}
    # (§1.3, §20 G-39): the LSQ stores the pair on the uop record so the dispatch echo
    # (iq_dispatch_echo, W1) has a source.
    if inst.IsLoad:
        lsq_insert_load_valid = 1;  lsq_insert_load_inst = inst
        lsq_insert_load_inst.{cluster_id, iq_local_id} = iq_entry_pair[slot]
    elif inst.IsStore or inst.IsAtomic or inst.IsStoreConditional:
        lsq_insert_store_valid = 1; lsq_insert_store_inst = inst
        lsq_insert_store_inst.{cluster_id, iq_local_id} = iq_entry_pair[slot]
        lsq_insert_is_atomic      = inst.IsAtomic
        lsq_insert_is_store_cond  = inst.IsStoreConditional

    # Signal-level view of the IQ insert (§1.2); the allocation itself is the
    # returning batched call above (ADR 0043 §20 G-39).
    iq_insert_valid = 1;  iq_insert_inst = inst
    iq_insert_src_ready[slot] = inst.readySrcIdx[]   # H1: explicit per-source readiness for IQ shadow scoreboard init (IQ §3.1, §3.10)

    # Backward-bus accounting
    bc_dispatched[tid]++
    if inst.IsLoad:  bc_dispatched_to_lq[tid]++
    if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++   # C2: atomics occupy SQ (iew.cc:459-461, 803-805, 932-933, 1008, 1044)
    return OK
```

> **`dispatchOne` returns a status enum (C1):** the caller (§3.2) uses the returned `Status` to control skid-buffer pop (pop only on `OK`/`SQUASHED`, leave at `front()` on `STALLED`) and FSM transitions. This matches gem5 `iew.cc:901` (peek `front()`) and `iew.cc:1089`/`926` (pop only after success/skip). `dispatchOne` does NOT call `block(tid)` itself — the caller orchestrates `block(tid)` (skid push + FSM + `iew_block`/`iew_unblock`) per §3.2, matching gem5 `iew.cc:522-538`.

> **Dispatch does NOT own datapath:** no FU allocation, no `setExecuted()`, no `instToCommit()`, no writeback. The NOP's "mark issued+executed+can_commit" is driven at Rename (via `rob_insert_set_executed` / `rob_insert_set_can_commit`), not by Dispatch. On the NOP/bypass path Dispatch DOES call `iq.recordProducer(inst)` (L1, matching gem5 `iew.cc:1058`) — for canonical RISC-V NOPs with `numDestRegs == 0` this is a no-op inside the IQ. *(Cross-reference: IQ §3.1 should be updated to say "invoked by Dispatch on the NOP/bypass path" — flagged as a consistency note for the IQ spec.)* Otherwise Dispatch only bypasses the IQ/LSQ insert and accounts for bandwidth.

### 3.2 Skid Buffer Push / Pop

Extracted from IEW §3.2. Push/pop are state updates committed in `@update_ff`; the dispatch-routing decisions (which path: skid vs Rename vs both) are combinational in `@update_once`.

```
skidInsert(tid, inst):                       # @update_ff state update
    skidBuffer[tid].push(inst)

# block(tid, insts_to_skid): mirrors gem5 iew.cc:522-538 (block) + 1100-1104 (BW-exceeded).
# - Sets dispatchStatus[tid] = Blocked (@update_ff)
# - Pushes insts_to_skid into skidBuffer[tid] (buffered for @update_ff via pending_skid_push)
# - Asserts iew_block[tid] ONLY when transitioning from Running/Idle (M4 guard, iew.cc:527-531:
#   not re-asserted if already Blocked or Unblocking, to prevent redundant TimeBuffer writes)
# - Deasserts iew_unblock[tid] = 0 (H2: explicit, iew.cc:951,970 — belt-and-suspenders against
#   combinational glitches where iew_unblock was speculatively asserted earlier in the cycle)
block(tid, insts_to_skid):
    if dispatchStatus[tid] in (Running, Idle):
        iew_block[tid] = 1                   # combinational, point-to-point to Rename
    iew_unblock[tid] = 0                     # H2: explicit deassert
    for inst in insts_to_skid:
        skidInsert(tid, inst)                # buffered for @update_ff
    dispatchStatus[tid] = Blocked            # @update_ff
    stalled_this_cycle[tid] = True

# In dispatch (combinational @update_once, per thread):
stalled_this_cycle[tid] = False
if dispatchStatus[tid] == Blocked:
    # Already blocked: keep pushing new Rename inputs to skid (iew_block NOT re-asserted — M4)
    for inst in insts[tid]:
        skidInsert(tid, inst)
elif dispatchStatus[tid] == Unblocking:
    # Strict priority to skid buffer; C1 peek-first, pop only on success
    while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
        inst = skidBuffer[tid].front()       # peek, do NOT pop yet (C1, iew.cc:901)
        status = dispatchOne(inst, tid)       # returns OK | STALLED | SQUASHED
        if status == STALLED:
            # H2: stall recurred mid-drain. Stalled inst stays at skid front (peek discipline);
            # remaining skid entries preserved (not re-pushed — already in skid). Transition
            # Unblocking → Blocked; iew_unblock explicitly deasserted; iew_block NOT re-asserted
            # (M4 guard: current state is Unblocking, not Running/Idle).
            block(tid, insts_to_skid=[])     # no skid push — inst already at skid front
            break
        skidBuffer[tid].pop()                # pop only after success/squash (C1, iew.cc:1089/926)
        dis_num_inst += 1
    # New Rename inputs are pushed into skid (drained later in FIFO order) — unconditional,
    # matching gem5's insts[tid] drain even after a mid-drain stall.
    for inst in insts[tid]:
        skidInsert(tid, inst)
    # Drain completion check (only if no mid-drain stall)
    if not stalled_this_cycle[tid] and skidBuffer[tid].empty:
        dispatchStatus[tid] = Running        # @update_ff
        iew_unblock[tid] = 1                 # combinational pulse
else:  # Running
    consumed = 0
    for inst in insts[tid][:dispatchWidth]:
        status = dispatchOne(inst, tid)
        if status == STALLED:
            break                            # C1: stalled inst NOT consumed (peek discipline)
        consumed += 1                        # advance only on OK/SQUASHED
    # H3: any remaining insts (bandwidth-exceeded tail OR stall mid-loop including stalled front)
    # → skid + block. On stall, `consumed` was not advanced, so remaining includes the stalled inst
    # (matching gem5 iew.cc:535: block(tid) pushes insts[tid] including the stalled front).
    remaining = insts[tid][consumed:]
    if remaining:
        block(tid, insts_to_skid=remaining)
```

### 3.3 Squash Handling (Dispatch-local)

Extracted from IEW §3.6 (dispatch-relevant portion). Dispatch processes `bc_iew_squash` / `bc_iew_rob_squashing` for its own state.

**M2 — multi-cycle squash walk:** The skid buffer is NOT bulk-cleared in one cycle. Per gem5 `iew.cc:455-467`, the squash pops entries one by one and counts each toward `bc_dispatched[_to_lq/_to_sq]` for Rename counter consistency. The walk is paced at `SquashWidth` entries per cycle (matching LSQ §1.3 squash pacing). The `Squashing` FSM state is held until the walk completes (combined with the `bc_iew_rob_squashing` hold).

```
onSquash(tid):                                  # bc_iew_squash[tid] pulse (registered)
    dispatchStatus[tid] = Squashing             # @update_ff; held until walk completes + robSquashing deasserts
    # M2: multi-cycle skid walk — invalidate SquashWidth entries per cycle, count each
    # (matching gem5 iew.cc:455-467 pop-and-count loop). The walk continues across cycles
    # while skidBuffer[tid] is non-empty; dispatchStatus stays Squashing throughout.
    walked = 0
    while walked < SquashWidth and not skidBuffer[tid].empty:
        inst = skidBuffer[tid].front()
        bc_dispatched[tid]++
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++   # C2: iew.cc:459-461
        skidBuffer[tid].pop()                   # invalidate (buffered for @update_ff)
        walked += 1
    # If skid not yet empty, the walk resumes next cycle (Squashing state held).
    # If skid now empty AND robSquashing deasserted → onSquashRelease().

# M3: emptyRenameInsts() — drain incoming Rename insts while robSquashing held (Squashing state).
# Called every cycle dispatchStatus[tid] == Squashing and bc_iew_rob_squashing[tid] asserted
# (matching gem5 iew.cc:745, 793-812). Counts each inst for Rename bandwidth accounting,
# discards (no IQ/LSQ insert, no skid push) — squashed-on-arrival insts still count toward
# the rename→commit bandwidth.
emptyRenameInsts(tid):
    for inst in insts[tid]:
        bc_dispatched[tid]++
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++   # C2: iew.cc:803-805
    clear insts[tid]                            # discarded, matching iew.cc:798-811

onSquashRelease(tid):   # skid walk done AND both bc_iew_squash and bc_iew_rob_squashing deasserted
    if stall:  dispatchStatus[tid] = Blocked
    else:      dispatchStatus[tid] = Running
```

> **Dispatch does NOT clear IQ/LSQ entries** — that is IEW Control's responsibility (IEW Control broadcasts `ic_squash` to IQ, LSQ, FUPool; see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)). Dispatch only clears its own skid buffer (multi-cycle walk, M2) and transitions its own FSM. Dispatch does NOT clear destination registers in PhysRegFile or unset Scoreboard bits — that is Rename's responsibility via squash recovery.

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
    - Commit pending skid push/pop from previous cycle's @update_once decisions
      (M2: squash uses pop-and-count walk, NOT a bulk clear — see §3.3)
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
| Dispatch outputs (to IQ/LSQ) | Combinational (dispatch cycle) | `iq_insert_*`, `lsq_insert_*` (incl. the `{cluster_id, iq_local_id}` pair on the `lsq_insert_load_inst`/`lsq_insert_store_inst` payloads — §1.3, ADR 0043 §20 G-39) |
| IQ allocation return (input, from IQ) | Combinational (dispatch cycle) | `iq_insert_idx[MaxWidth]` — the batched `iq_dispatch` local-index return; Dispatch computes and holds `(cluster_id, iq_local_id)` from it in the same cycle (§1.2, §2.4, ADR 0043 §20 G-39) |
| Backward bus Commit→IEW (input) | Registered (`commitToIEWDelay`) | `bc_iew_squash`, `bc_iew_rob_squashing` |
| Free-entry status (input, from IQ/LSQ) | Combinational | `iq_dispatch.rdy()` (batched, counting pending inserts — §1.2; ADR 0043 §20 G-39) / `iq_free_entries`, `lsq_free_lq_entries`, `lsq_free_sq_entries` |
| IEW Control broadcast (input) | Combinational (control-plane) | `ic_squash`, `ic_drain` |

### 4.4 One-Shot / Sticky Notes

| Signal | Type | Consequence |
|--------|------|-------------|
| `bc_iew_squash` | One-shot (1-cycle pulse, registered) | Must be consumed the cycle it arrives; drives FSM `Squashing` entry + starts the multi-cycle skid walk (M2, §3.3). |
| `bc_iew_rob_squashing` | Held (during ROB walk) | Keeps Dispatch in `Squashing`; both this and `bc_iew_squash` must deassert (and skid walk complete) before returning to `Running`/`Blocked`. |
| `iew_unblock` | Combinational pulse | Asserted for one cycle when the skid drains (Unblocking → Running, §3.2). Explicitly deasserted (`= 0`) on mid-drain stall (H2: Unblocking → Blocked, matching `iew.cc:951,970`). |

---

## 5. Major Data Flows

### 5.1 Dispatch → IQ/LSQ Flow

```
Rename (rename_to_iew) → Dispatch
    ↓ sortInsts() demux by tid → insts[tid]
    ↓ per-instruction type routing (§3.1)
    ├─→ IQ.iq_dispatch (batched per cluster; qualifier 00/01/10) — RETURNS local_index (§1.2, ADR 0043 §20 G-39)
    │       ↓ same cycle: global id = cluster_base + local_index → (cluster_id, iq_local_id) held on §2.4 scratch
    └─→ LSQ.insertLoad / insertStore (lsq_insert_* + {cluster_id, iq_local_id} on the inst payload — §1.3)
    ↓ on IQ/LSQ full (batched rdy() fails / pending-insert shortfall) or BW exceeded → skidBuffer.push, iew_block to Rename
    ↓ on skid drain (Unblocking)      → iew_unblock to Rename
    ↓ bc_dispatched / bc_dispatched_to_lq / bc_dispatched_to_sq → Rename (accounting)
```

### 5.2 Skid Buffer Drain Flow

```
dispatchStatus[tid] == Blocked (stall detected — Running→Blocked via block(tid))
    ↓ Rename inputs pushed into skidBuffer[tid]; iew_block[tid] asserted (M4 guard: first entry only)
    ↓ stall clears → dispatchStatus[tid] = Unblocking
    ↓ skid has STRICT priority over new Rename inputs; C1 peek-then-pop:
       while (dis_num_inst < dispatchWidth and !skid.empty):
           inst = skid.front()                      # peek (iew.cc:901)
           status = dispatchOne(inst, tid)           # OK | STALLED | SQUASHED
           if status == STALLED:                    # H2: stall recurs mid-drain
               block(tid, [])                        # → Blocked; iew_unblock deasserted; inst stays at front
               break
           skid.pop()                               # pop only on success/squash (iew.cc:1089/926)
       new Rename inputs → skid.push() (drained later, FIFO order)
    ↓ skid empty + no mid-drain stall → dispatchStatus[tid] = Running; iew_unblock[tid] pulse
```

### 5.3 Squash → Skid Clear Flow

```
bc_iew_squash[tid] (Commit, registered) → Dispatch
    ↓ dispatchStatus[tid] = Squashing (@update_ff)
    ↓ M2: multi-cycle skid walk at SquashWidth entries/cycle (iew.cc:455-467):
          for each popped entry: bc_dispatched[_to_lq/_to_sq]++ (C2: IsStore||IsAtomic)
    ↓ while bc_iew_rob_squashing held: drain Rename inputs via emptyRenameInsts() (M3)
    ↓ skid walk done + both deasserted + no stall → Running; + stall → Blocked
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
        │        └────┬───────┘                 │
        │             │ stall recurs mid-drain (H2)
        │             ▼                         │
        │        ┌──────────┐                   │
        │        │ Blocked  │◄──────────────────┘
        │        └──────────┘                   │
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
        ┌──────────┐   thread activated +         │
        │  Idle    │   insts arrive               │
        └──────────┘─────────────────────────────►│
```

| State | Entry Condition | Actions | Exit Condition |
|-------|----------------|---------|----------------|
| **Running** | Default; stall cleared | Dispatch from `insts[tid]` (Rename inputs) via `dispatchOne`; on stall mid-loop or BW-exceeded, push remaining to skid + `block(tid)` (H3, §3.2) | Stall or squash |
| **Blocked** | IQ full, LSQ full, BW exceeded, `ic_drain`, stall recurred mid-drain (H2), or squash release with stall | Move Rename inputs to skid; assert `iew_block[tid]` only on first entry from Running/Idle (M4 guard) | Stall clears → `Unblocking` |
| **Unblocking** | `Blocked` + stall cleared | Dispatch from `skidBuffer[tid]` (strict priority, peek-then-pop — C1); push new Rename inputs to skid | Skid empty + no mid-drain stall → `Running` (assert `iew_unblock[tid]`); stall recurs mid-drain → `Blocked` (H2, deassert `iew_unblock`) |
| **Squashing** | `bc_iew_squash` (initial) or `bc_iew_rob_squashing` (held) | Multi-cycle skid walk at `SquashWidth` entries/cycle with per-entry `bc_dispatched*` counting (M2); drain Rename inputs via `emptyRenameInsts()` while held (M3) | Skid walk done AND both `bc_iew_squash` and `bc_iew_rob_squashing` deasserted + no stall → `Running`; both deasserted + stall → `Blocked` |
| **Idle** | Initial state for inactive SMT threads (set at thread deactivate/drain-to-empty; gem5 initializes to `Running` at reset `iew.cc:120` but retains `Idle` for SMT thread management — L3). NOT entered during normal operation from `Running`/`Blocked`/`Unblocking`/`Squashing`. | No dispatch; wait for thread activation | Thread activated AND insts arrive → `Running` (`iew.cc:1106`) |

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
| `SquashWidth` | — | Skid-buffer squash walk pace (entries invalidated/counted per cycle during `Squashing` — M2, §3.3; matches LSQ §1.3 squash pacing). gem5 pops one-by-one in a loop (`iew.cc:455-467`); `SquashWidth` ≥ 1 paces the walk for HW SRAM bandwidth. |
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
| Dispatch routing (`sortInsts`, `dispatchOne`, atomicity check) | Combinational (`@update_once`) — pure routing of `rename_to_iew` to IQ/LSQ based on type. `dispatchOne` returns a `Status` enum (`OK`/`STALLED`/`SQUASHED`) so the caller controls pop + FSM transitions (C1, §3.2). |
| Skid buffer (push / pop / squash walk) | State (`@update_ff`) — committed at clock edge; the `@update_once` block buffers push/pop decisions into per-thread `pending_*` wires consumed by `@update_ff`. Squash is a multi-cycle pop-and-count walk at `SquashWidth` entries/cycle (M2, §3.3) — NOT a single-cycle bulk clear. |
| `dispatchStatus[tid]` | State (`@update_ff`) — FSM transitions committed at clock edge. The `block(tid, insts_to_skid)` helper (§3.2) centralizes the Blocked transition + M4 `iew_block` guard + H2 `iew_unblock` deassert + skid push. |
| `iew_block` / `iew_unblock` / `bc_dispatched*` | Combinational (`@update_once`) — self-generated control, point-to-point to Rename. `iew_block` guarded by M4 (only on Running/Idle → Blocked); `iew_unblock` explicitly deasserted by `block(tid)` (H2). |
| `iq_insert_*` / `lsq_insert_*` | Combinational (`@update_once`) — `CallerIfcCL` calls to IQ/LSQ in the dispatch cycle. `iq_insert_src_ready[slot]` wired from `inst.readySrcIdx[]` (H1). **The IQ call is the returning batched `iq_dispatch` (ADR 0033, integrated by ADR 0043 §20 G-39) — its return (the entry's local index) and the `(cluster_id, iq_local_id)` pair Dispatch computes from it (§2.4) are same-cycle combinational values, not state; the pair is carried on the LSQ inst payloads (§1.3).** |
| `iq_free_entries` / `lsq_free_lq_entries` / `lsq_free_sq_entries` (consumed) | Combinational read from IQ/LSQ — used for the atomicity check-before-insert |
| `bc_iew_squash` / `bc_iew_rob_squashing` (consumed) | Registered backward-bus inputs — read in `checkSignalsAndUpdate()` (`@update_once`). `bc_iew_squash` directly drives the skid walk + `Squashing` entry (NOT `ic_squash` — see §1.5 note). |
| `ic_squash` / `ic_drain` (consumed from IEW Control) | Combinational control-plane inputs — read in `checkSignalsAndUpdate()` (`@update_once`). `ic_squash` is for sub-block synchronization awareness only; it does NOT drive Dispatch's skid clear. |
| Callee interface (`rename_to_iew` from Rename) | `CalleeIfcCL` — buffers request into `pending_*` (Layer 1); `@update_ff` (Layer 5) commits to `state_*` (the registered pipeline-register input) |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` |
| `pending_*` pattern for skid operations | `@update_once` writes per-thread `pending_skid_push[tid][]`, `pending_skid_pop[tid]` combinational wires; `@update_ff` applies them to `skidBuffer[tid]` and clears the wires. The M2 squash walk issues up to `SquashWidth` pops per cycle via `pending_skid_pop[tid]` (counted into `bc_dispatched*`); a separate `pending_skid_clear[tid]` bulk-clear is NOT used. |
| `pending_*` pattern for FSM | `@update_once` writes `pending_dispatch_status[tid]` (next-state); `@update_ff` commits `dispatchStatus[tid] <<= pending_dispatch_status[tid]` |

> **No datapath in Dispatch:** Dispatch makes no `CallerIfcCL` calls to FUPool, ReadOperand, WriteBack, PhysRegFile, Scoreboard, or ROB. Its `CallerIfcCL` outputs are `iq_insert_*` (to IQ), `lsq_insert_*` (to LSQ), and `iq.recordProducer(inst)` on the NOP/bypass path (L1, matching gem5 `iew.cc:1058` — no-op for zero-dest NOPs). All other coordination flows through IEW Control (`ic_*` broadcasts) or the backward bus.
