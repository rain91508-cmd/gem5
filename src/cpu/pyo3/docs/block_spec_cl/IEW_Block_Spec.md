# IEW (Issue / Execute / Writeback) Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Child specs:** [IQ_Block_Spec.md](IQ_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)
> **Sibling specs:** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`

---

## 1. Interfaces and Signals

IEW is the top-level orchestrator for the execution subsystem. It receives renamed instructions from Rename, routes them to the IQ/LSQ, drives issue→execute→writeback through its children, and signals squash/mispredict/violation to Commit. PhysRegFile and Scoreboard are sibling shared resources accessed through dedicated write/read interfaces.

### 1.1 Rename → IEW: `rename_to_iew` (Registered, `renameToIEWDelay` cycles)

Carries renamed DynInsts from Rename. Read by the Dispatch sub-stage.

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `ri_insts[MaxWidth]` | DynInstWidth each | Renamed instructions (seqNum, tid, pc, phys src/dest regs, src_ready bits, op_class, category, flags: IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNonSpeculative/IsNop) |
| `ri_size` | log2(MaxWidth+1) | Number of valid instructions (derivable from `popcount(ri_valid[])`) |

### 1.2 IEW → Commit: `iew_to_commit` (Registered, `iewToCommitDelay = 1` cycle)

Carries **squash/redirect signals only** (instruction bundle removed — completion status is written directly to the ROB via `wb_rob_update_*`).

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag (per thread) |
| `ic_squash_is_mispredict[MaxThreads]` | MaxThreads | 1 = branch mispredict; 0 = memory ordering violation |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicted branch info (seqNum, tid, pc, branchType, predictedTarget, branchTaken). Valid only when `ic_squash_is_mispredict = 1` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash all instructions younger than this seqNum |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Redirect target (correct PC for Fetch). Mispredict: `advancePC(inst.pcState)`; violation: violator load's PC (no advance) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid when `ic_squash_is_mispredict = 1`) |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Include the squash-causing instruction (true for memory violations, false for branch mispredicts) |

### 1.3 IEW/Writeback → PhysRegFile: `wb_rf_write` (Combinational, writeback cycle)

See [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §3 for the per-operand / per-class port decomposition.

| Signal | Width | Description |
|--------|-------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) | Per-source-operand read request (Execute cycle, registered via `iq_to_exec`) |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | Physical source register per operand |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | Register class (Int/Float/Vec/...) — routes to the correct sub-file read port |
| `rf_read_ready` | 1 | Read-port backpressure (stalls Execute when deasserted) |
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | Source data, available `RF_READ_LATENCY` cycles after request |
| `rf_write_req_valid[WritebackWidth]` | WritebackWidth | Per-writeback-slot write request |
| `rf_write_phys_reg[WritebackWidth]` | WritebackWidth × PhysRegIdWidth | Destination physical register per slot |
| `rf_write_data[WritebackWidth]` | WritebackWidth × DataWidth | Result data per slot |
| `rf_write_reg_class[WritebackWidth]` | WritebackWidth × RegClassWidth | Register class per slot (routes to sub-file write port) |

> **Same-cycle wakeup is via Scoreboard `setReg` (readiness-bypass), NOT via PhysRegFile value-bypass.** Same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is achieved by the Scoreboard's combinational `setReg` flipping a readiness bit within the same cycle (readiness-bypass — a small bit-array flip, physically realizable, owned by the Scoreboard). PhysRegFile **does NOT** provide a value-bypass (combinational write→read through the SRAM macro is not supported — see [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §5.3); PhysRegFile writes are registered, visible only next cycle. A dependent instruction selected in cycle N reads PhysRegFile in cycle N+1 (via the 1-cycle `iq_to_exec` register), by which time the registered write has committed — so no value-bypass is required for correctness. See [CONTEXT.md](../changes/o3_execute/CONTEXT.md) for the readiness-bypass vs value-bypass distinction.

### 1.4 IEW/Writeback → Scoreboard: `wb_sb_req` (Combinational, writeback cycle)

See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.7 for port arbitration priority.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_sb_set_req_valid[wbWidth × MaxDestRegs]` | wbWidth × MaxDestRegs | Mark physical register ready. Asserted per-instruction per-destination **only when** writeback preconditions pass AND `pinnedWritesToComplete == 0` (IEW-internal counter) |
| `wb_sb_set_phys_reg[wbWidth × MaxDestRegs]` | wbWidth × MaxDestRegs × PhysRegIdWidth | Physical register to mark ready |

> **Pinned-writes tracking is IEW-internal** (not on the Scoreboard interface). The Scoreboard only receives the already-gated `wb_sb_set_req_valid`. Scoreboard write-port priority: (1) Rename squash recovery `setReg`, (2) Rename `unsetReg`, (3) Writeback `setReg` (this interface).

### 1.5 IEW/LSQ → D-Cache: `lsq_dcache_req` (Cross-reference)

Defined in [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.3. IEW does not directly drive D-Cache signals; all D-Cache access flows through the LSQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_req_valid` | 1 | D-cache request valid (LSQ-driven) |
| `dcache_req_addr` | AddrWidth | Physical memory address |
| `dcache_req_is_load` | 1 | 1 = Load, 0 = Store |
| `dcache_req_data` | DataWidth | Store data |
| `dcache_resp_valid` | 1 | Response valid |
| `dcache_resp_data` | DataWidth | Load data |
| `dcache_resp_fault` | FaultWidth | Fault encountered |

### 1.6 Backward Control Bus Signals (IEW section)

Produced by IEW (self-generated, point-to-point to Rename) or by Commit (consumed by IEW).

| Signal | Width | Timing | Source | Description |
|--------|-------|--------|--------|-------------|
| `iew_block[MaxThreads]` | MaxThreads | Combinational (self) | IEW | Block dispatch (IQ/LSQ full or bandwidth exceeded). Dedicated IEW→Rename wire |
| `iew_unblock[MaxThreads]` | MaxThreads | Combinational (self) | IEW | Unblock dispatch (skid buffer drained). Dedicated IEW→Rename wire |
| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | Combinational (self) | IEW (LSQ) | LSQ has stores pending writeback. Dedicated IEW→Commit wire |
| `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (`commitToIEWDelay`) | Commit | Squash request for IEW |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Registered (held during ROB walk) | Commit | ROB is in squash mode — forces Dispatch into `Squashing`. Does NOT gate Execute/Writeback |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Registered (1-cycle pulse) | Commit | Non-speculative scheduling trigger (one-shot) |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Registered (1-cycle pulse) | Commit | Strictly-ordered load to replay |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Registered (1-cycle pulse) | Commit | Strictly-ordered flag — gates `replayMemInst` (the unified retry `reschedule` path, `iew.cc:1505`). Distinct from `bc_strictly_ordered_load` (which carries the load to replay); this flag enables the replay |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Combinational | Commit | A `SerializeAfter` is in-flight; IQ holds younger instructions not-ready |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | Combinational | IEW (IQ) | IQ occupancy (for Fetch SMT `IQCount` policy) |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | Combinational | IEW (LSQ) | LSQ occupancy (for Fetch SMT `LSQCount` policy) |
| `bc_dispatched[MaxThreads]` | log2(MaxWidth+1) | Combinational | IEW | Instructions dispatched this cycle (Rename `instsInProgress` accounting) |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Combinational | IEW | Loads dispatched to LQ (Rename `loadsInProgress`) |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Combinational | IEW | Stores dispatched to SQ (Rename `storesInProgress`) |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | Combinational | IEW (IQ) | Free IQ entries (Rename structural-hazard check) |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | Combinational | IEW (LSQ) | Free LQ entries |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | Combinational | IEW (LSQ) | Free SQ entries |
| `bc_used_iq[MaxThreads]` | MaxThreads | Combinational | IEW (IQ) | IQ was used this cycle — Rename re-reads `bc_free_iq_entries` to avoid stale counts (`comm.hh:159`, `iew.cc:1521`) |
| `bc_used_lsq[MaxThreads]` | MaxThreads | Combinational | IEW (LSQ) | LSQ was used this cycle — Rename re-reads `bc_free_lq/sq_entries` to avoid stale counts (`comm.hh:160`, `iew.cc:1524`) |

### 1.7 IEW → IQ (Dispatch / Wakeup / Commit triggers)

See [IQ_Block_Spec.md](IQ_Block_Spec.md) §3 for the IQ side. IEW drives insert/wakeup/commit through this interface.

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid[MaxWidth]` | MaxWidth | Per-slot insert valid (Dispatch cycle) |
| `iq_insert_inst[MaxWidth]` | DynInstWidth each | Instruction to insert |
| `iq_insert_qualifier[MaxWidth]` | 2 each | `00` = normal, `01` = non-speculative, `10` = barrier |
| `iq_insert_size` | log2(MaxWidth+1) | Number of valid insert slots |
| `iq_wakeup_valid[MaxWidth]` | MaxWidth | Per-slot wakeup valid (Writeback cycle) |
| `iq_wakeup_inst[MaxWidth]` | DynInstWidth each | Completed producer instruction (seqNum + dest regs) |
| `iq_commit_seqnum` | SeqNumWidth | Commit instructions up to this seqNum (delayed by `commitToIEWDelay`) |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit for |
| `iq_non_spec_seqnum` | SeqNumWidth | Non-speculative scheduling trigger (from `bc_non_spec_seqnum`) |
| `iq_non_spec_thread` | ThreadIdWidth | Per-thread target for the non-speculative release (alongside `iq_non_spec_seqnum`). Resolves the scalar/per-thread inconsistency: `bc_non_spec_seqnum[MaxThreads]` is per-thread in §1.6, so the IQ must know which thread the release targets (matches gem5 spec §3.5) |

### 1.8 IQ → IEW (Issue / Status)

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_full` | 1 | IQ full (insert rejected) |
| `iq_insert_ack[MaxWidth]` | MaxWidth | Per-slot insert acknowledged |
| `iq_issue_valid[MaxWidth]` | MaxWidth | Per-slot issue valid (Issue cycle) |
| `iq_issue_insts[MaxWidth]` | DynInstWidth each | Issued instructions (carries seqNum, fu_idx, phys src/dest regs, op_class, category, is_load/is_store) |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions |
| `iq_free_entries` | log2(IQSize+1) | Available IQ entries |
| `iq_has_ready` | 1 | At least one ready instruction |
| `iq_deferred_mem_valid` / `iq_blocked_mem_valid` | 1 | Deferred/blocked memory instruction ready |
| `iq_wake_count` | log2(IQSize+1) | Total dependents woken this cycle (statistics/observability only — not a functional signal; does not appear in `comm.hh`/`iew.cc`, added for debug parity with the gem5 spec) |

### 1.9 IQ → FUPool (Cross-reference)

See [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3. IEW routes FU allocation and completion through the IQ; FUPool is a child of IEW but driven by the IQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `fu_alloc_req_valid` / `fu_alloc_op_class` / `fu_alloc_inst_seqnum` | 1 / OpClassWidth / SeqNumWidth | FU allocation request (Issue cycle, combinational) |
| `fu_alloc_resp_valid` / `fu_alloc_fu_idx` / `fu_op_latency` / `fu_alloc_fu_pipelined` | 1 / FUIdxWidth / LatencyWidth / 1 | Allocation response |
| `fu_complete_valid` / `fu_complete_fu_idx` / `fu_complete_inst_seqnum` / `fu_complete_free_fu` | 1 / FUIdxWidth / SeqNumWidth / 1 | FU completion (registered, completion event) |
| `fu_free_req_valid` / `fu_free_fu_idx` | 1 / FUIdxWidth | Free FU (writeback cycle) |
| `fu_squash_valid` / `fu_squash_seqnum` | 1 / SeqNumWidth | Eager-free all in-flight FUs younger than seqNum (squash cycle) |

### 1.10 IEW/Dispatch → LSQ (Cross-reference)

See [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` / `lsq_insert_load_inst` | 1 / DynInstWidth | Insert load into LQ (Dispatch cycle) |
| `lsq_insert_store_valid` / `lsq_insert_store_inst` | 1 / DynInstWidth | Insert store into SQ (Dispatch cycle) |
| `lsq_insert_is_atomic` / `lsq_insert_is_store_cond` | 1 / 1 | Atomic / store-conditional markers |
| `lsq_execute_req_valid` / `lsq_execute_is_load` / `lsq_execute_inst` | 1 / 1 / DynInstWidth | Request load/store execution (Execute cycle, drives Phase B2) |
| `lsq_commit_load_seqnum` / `lsq_commit_store_seqnum` | SeqNumWidth | Commit loads/stores up to seqNum (delayed by `commitToIEWDelay`) |
| `lsq_writeback_req` | 1 | Request store writeback to D-cache (≥1 cycle after commit) |
| `lsq_insert_full` | 1 | LSQ full |
| `lsq_insert_ack` | 1 | Insertion acknowledged |
| `lsq_execute_resp_valid` / `lsq_execute_result` / `lsq_execute_fault` | 1 / DataWidth / FaultWidth | Execute response. **Authoritative timing is LSQ §4.1** — forwarded load: `DTLB_HIT_CYCLES + FORWARDING_LATENCY`; D-Cache load: `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss); store/AMO execute: same cycle (combinational); AMO old-value: async; SC failure → 1-cycle `WritebackEvent`. The IEW summary previously omitted the `DTLB_HIT_CYCLES` component. |
| `lsq_store_violation` / `lsq_store_violator_seqnum` | 1 / SeqNumWidth | Memory ordering violation (**sticky until `violation_ack`**, see ADR 0003). gem5 C++ is one-shot (`getMemDepViolator` atomic read+clear, `lsq_unit.cc:415-423`); sticky+ack is the HW-friendly adaptation (explicit handshake, no lost-signal race). The gem5 spec §3.2 also recommends sticky+ack. |
| `violation_ack` | 1 | IEW→LSQ output. Asserted in the same `@update_once` cycle IEW consumes `lsq_store_violation`/`lsq_store_violator_seqnum`; LSQ clears the sticky violation on receipt (see ADR 0003). |
| `lsq_free_lq_entries` / `lsq_free_sq_entries` | log2(LQSize+1) / log2(SQSize+1) | Free LQ/SQ entries |

### 1.11 IEW/Writeback → ROB: `wb_rob_update` (Combinational, writeback cycle)

Up to `MaxWidth` completions per cycle. Writes completion status, results, faults, branch resolution directly into the ROB (replaces gem5's instruction-bundle-in-`iew_to_commit`).

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | ROB entry to update |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Execution result data |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Fault (0 = none) |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Mark execution-complete |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Mark commit-ready (**writeback-phase only**; dispatch-time `setCanCommit` uses Rename→ROB `rob_insert_set_can_commit`) |
| `wb_rob_update_branch_taken[MaxWidth]` / `wb_rob_update_branch_mispredict[MaxWidth]` | 1 / 1 | Branch resolution |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Effective address for load/store |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` / `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]` | DataWidth / RegIdWidth | Misc (CSR) dest values/indices |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates (derivable) |

---

## 2. Internal Data Structures

IEW is an orchestrator; the heavy data structures live in its children. The IEW-internal state is the dispatch skid buffer, dispatch-status FSM, and writeback-completion tracking.

### 2.1 Per-Thread Dispatch State

| Variable | Type | Description |
|----------|------|-------------|
| `dispatchStatus[tid]` | 3-bit enum | Dispatch FSM: `Running`, `Blocked`, `Unblocking`, `Squashing`, `Idle` (see §7) |
| `skidBuffer[tid]` | FIFO[DynInstWidth] × `skidBufferMax` | Per-thread skid buffer absorbing Rename inputs when dispatch is blocked (see §2.2) |
| `insts[tid]` | Queue[DynInstWidth] | Per-thread demux of current cycle's `rename_to_iew` inputs (consumed within the same cycle) |
| `fetched_invalid_executed_count[tid]` | log2(MaxWidth+1) | Squashed-on-arrival instruction count (Rename bandwidth accounting) |

### 2.2 Skid Buffer

Per-thread circular FIFO SRAM that bridges Rename→IEW pipeline register latency when dispatch stalls.

| Property | Value |
|----------|-------|
| **Type** | Per-thread circular FIFO |
| **Depth** | `skidBufferMax = (renameToIEWDelay + 1) × renameWidth` |
| **Ports** | 1 write (from Rename input via `skidInsert`), 1 read (to dispatch) — time-multiplexed since dispatch reads either skid or Rename, never both |
| **Push trigger** | Dispatch blocked (`dispatchStatus[tid] == Blocked` or stall detected mid-dispatch) |
| **Pop priority** | During `Unblocking`, skid buffer has **strict priority** over new Rename inputs — new inputs are pushed into the skid (no round-robin arbitration) |
| **Drain completion** | When skid empty → `dispatchStatus[tid] = Running`, assert `iew_unblock[tid]` |
| **Squash** | Invalidate all entries in one cycle (clear valid bits). Popped entries still counted in `bc_dispatched[_to_lq/_to_sq]` for Rename counter consistency |
| **HW mapping** | For typical params (`renameToIEWDelay=1`, `renameWidth=8`), depth = 16 entries |

### 2.3 Writeback Pending Queue

Bounded queue replacing gem5's `TimeBuffer<IEWStruct>` indexed by `wbCycle`/`wbNumInst`.

| Element | Description |
|---------|-------------|
| Storage | `PendingWBQueueDepth` entries, each `wbWidth × DynInstWidth` wide |
| Write pointer | Advanced by `instToCommit()` (synchronous completions from Execute + async load writebacks) |
| Read pointer | Advances by `wbWidth` per cycle — `writebackInsts()` reads the head entry |
| Full → Execute stalls | No new `instToCommit()` accepted until `writebackInsts()` drains entries |
| Sizing | `PendingWBQueueDepth ≥ MaxWidth + MaxAsyncWritebacksPerCycle` (conservative: `wbWidth × 2`) |

### 2.4 Per-Instruction In-Flight Tracking (IEW-Internal)

| Variable | Type | Description |
|----------|------|-------------|
| `pinnedWritesToComplete[seqNum]` | log2(MaxDestRegs+1) | Per-instruction counter for multi-dest registers. Decremented in `wakeDependents()`; `wb_sb_set_req_valid` asserted only when it reaches 0 (kept IEW-internal — not on Scoreboard interface) |
| `fetchRedirect[tid]` | 1 | Squash-already-pending-this-cycle flag. Cleared at start of `executeInsts()` each cycle; only one squash direction per thread per cycle (older seqNum may override per §4.2) |
| `wbCycle` / `wbNumInst` | log2(...) | Slot allocator for `instToCommit()` — indexes into the pending writeback queue |

### 2.5 Cross-Phase Tick State

| Variable | Set True | Set False | Purpose |
|----------|----------|-----------|---------|
| `updatedQueues` | Dispatch/issue/execute activity | Start of next `tick()` | Gates free-entry broadcast to Rename/Fetch (Phase 5) |
| `updateLSQNextCycle` | `commitStores()`/`commitLoads()` processed a `doneSeqNum` | After free entries broadcast | Forces LSQ free-entry broadcast the cycle after a commit changes LSQ occupancy (prevents stale counts) |

> **Child-block internals (IQ dependency graph, MemDepUnit SSIT/LFST, FUPool capability matrix, LSQ LQ/SQ, PhysRegFile SRAM arrays, Scoreboard bit-vector) are specified in their own block specs.** IEW does not re-specify them.

---

## 3. Functionalities

### 3.1 Dispatch Routing (Combinational, Dispatch cycle)

Routes each renamed instruction to IQ and/or LSQ based on its type. The first matching row determines routing; an instruction matches exactly one row. **Atomicity:** for instructions requiring both IQ and LSQ insertion (loads, stores, atomics), both must succeed in the same cycle or neither proceeds (check-before-insert via `!iq_insert_full && !lsq_insert_full`).

| Instruction Type | IQ Insertion | LSQ Insertion | IQ Qualifier | `setCanCommit` at dispatch |
|------------------|--------------|---------------|--------------|----------------------------|
| **Non-memory op** | `iq_insert` (normal) | — | `00` | — |
| **Load** (`IsLoad`) | `iq_insert` (normal) | `lsq_insert_load` | `00` | — |
| **Store** (`IsStore`) | `iq_insert` (normal) | `lsq_insert_store` | `00` | — |
| **Atomic / Store-conditional** (`IsAtomic` / `IsStoreConditional`) | `iq_insert` (non-spec) | `lsq_insert_store` (`is_atomic`/`is_store_cond`) | `01` | Yes (via Rename→ROB `rob_insert_set_can_commit`) |
| **Barrier** (`IsBarrier`) | `iq_insert` (barrier) | — | `10` | Yes |
| **Non-speculative non-mem** (`IsNonSpeculative`) | `iq_insert` (non-spec) | — | `01` | Yes |
| **NOP** (`IsNop`) | bypass | bypass | — | Yes (mark issued+executed+can_commit; `recordProducer` is a no-op since `numDestRegs == 0`) |

**Pseudo-code (per-instruction dispatch routing):**
```
dispatchOne(inst, tid):
    if inst.isSquashed:
        bc_dispatched[tid]++              # Rename bandwidth accounting
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore: bc_dispatched_to_sq[tid]++
        return

    if inst.IsNop:
        mark_issued_executed(inst)
        wb_rob_update_set_completed = 1    # via rob_insert_set_executed at Rename
        recordProducer(inst)               # no-op (numDestRegs == 0)
        return

    # Atomicity pre-check (check-before-insert)
    need_iq  = True
    need_lsq = inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional
    if need_iq  and iq_insert_full:  return block(tid)
    if need_lsq and (inst.IsLoad and lsq_lq_full or
                     inst.IsStore and lsq_sq_full):  return block(tid)

    # Route
    if inst.IsLoad:
        lsq_insert_load_valid = 1;  lsq_insert_load_inst = inst
    elif inst.IsStore or inst.IsAtomic or inst.IsStoreConditional:
        lsq_insert_store_valid = 1; lsq_insert_store_inst = inst
        lsq_insert_is_atomic      = inst.IsAtomic
        lsq_insert_is_store_cond  = inst.IsStoreConditional

    if inst.IsBarrier:
        iq_insert_qualifier = 0b10        # barrier
    elif inst.IsAtomic or inst.IsStoreConditional or inst.IsNonSpeculative:
        iq_insert_qualifier = 0b01        # non-speculative
    else:
        iq_insert_qualifier = 0b00        # normal

    iq_insert_valid = 1;  iq_insert_inst = inst
    bc_dispatched[tid]++
    if inst.IsLoad:  bc_dispatched_to_lq[tid]++
    if inst.IsStore: bc_dispatched_to_sq[tid]++
```

### 3.2 Skid Buffer Push / Pop

```
skidInsert(tid, inst):
    skidBuffer[tid].push(inst)             # @update_ff state update

# In dispatch (combinational @update_once):
if dispatchStatus[tid] == Blocked or stall_detected:
    for inst in insts[tid]:
        skidInsert(tid, inst)
    assert iew_block[tid]                  # combinational, point-to-point to Rename
elif dispatchStatus[tid] == Unblocking:
    # Strict priority to skid buffer
    while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
        inst = skidBuffer[tid].pop()
        dispatchOne(inst, tid)
    # New Rename inputs are pushed into skid (drained later in FIFO order)
    for inst in insts[tid]:
        skidInsert(tid, inst)
    if skidBuffer[tid].empty:
        dispatchStatus[tid] = Running      # @update_ff
        iew_unblock[tid] = 1               # combinational pulse
else:  # Running
    for inst in insts[tid][:dispatchWidth]:
        dispatchOne(inst, tid)
```

### 3.3 Issue Orchestration (IQ-driven, see IQ_Block_Spec §3)

IEW does not implement issue logic — it routes the IQ's issue decisions to Execute. The IQ performs wakeup→select→FU-alloc internally (see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3) and produces `iq_issue_*`. IEW's role:

1. Forward `iq_issue_*` to the `iq_to_exec` pipeline register (registered, `issueToExecuteDelay` cycles).
2. At Execute, drive `rf_read_req_valid[]` from the issued instructions' physical source registers (Phase A).
3. Forward `fu_complete_*` from the FUPool back to the IQ (the IQ tracks `wbOutstanding`).

### 3.4 Execute — Phased Execution Orchestration

IEW Execute implements the phased execution dispatcher. **Phase A** is the PhysRegFile read at Issue; **Phase B/B2/C** happen at Execute/Writeback. The category-based path selection is combinational at Execute.

**Phased execution pipeline:**
```
Cycle N        (Issue):    IQ issues inst → iq_to_exec pipeline reg
                           Phase A: rf_read_req_valid[] asserted
                                     (source operands read from PhysRegFile)

Cycle N+D      (Execute):  rf_read_data[] available (D = issueToExecuteDelay + RF_READ_LATENCY)
                           if inst.category in PhasedCompatibleCategories:
                               operands = read_operands(inst, rf_read_data)   # Phase A completes
                               result   = inst.compute(operands)              # Phase B (pure)
                               if inst.category in PhasedPhaseB2Categories:   # LSU_*
                                   result = lsq.mem_access(result)            # Phase B2 (D-Cache)
                               write_results(inst, result)                    # Phase C (prep)
                           else:
                               inst.execute(xc)            # Monolithic fallback (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_*)
                           instToCommit(inst)              # place in pending WB queue

Cycle N+D+1    (Writeback): writebackInsts() processes pending WB queue head:
                            wakeDependents → setReg → rf_write → wb_rob_update
```

**Pseudo-code (Execute orchestration, combinational @update_once):**
```
executeInsts():
    fetchRedirect[tid] = False                 # clear at start of Execute each cycle (Phase 4)
    for inst in fromIssue[:issueWidth]:        # iq_to_exec pipeline register
        if inst.isSquashed:
            mark_issued_executed(inst);  continue

        # Phase A: read source operands (already requested via rf_read_req)
        operands = package_operands(inst, rf_read_data[inst.slot])

        # Pre-execution fault handling: if a non-memory inst already carries a fault
        # (e.g., ITLB fault from decode), skip compute()/execute() to preserve the
        # fault and proceed directly to instToCommit (iew.cc:1265-1273).
        if inst.fault != NoFault and not inst.IsLoad and not inst.IsStore:
            inst.setExecuted()
            instToCommit(inst)
            continue

        # Phase B / B2 / fallback
        if inst.category in PhasedCompatibleCategories:
            compute_result = inst.compute(operands)              # Phase B (pure, no xc)
            if inst.category in PhasedPhaseB2Categories:         # LSU_*
                final_result = lsq_execute(inst, compute_result) # Phase B2 (D-Cache, async for loads)
                # Software prefetch fault suppression: prefetches are hints and never
                # trap — clear any fault after load execute (iew.cc:1225-1227).
                if inst.isDataPrefetch() or inst.isInstPrefetch():
                    inst.fault = NoFault
            else:
                final_result = compute_result
        else:
            final_result = inst.execute(xc)                      # Monolithic fallback

        # Predicated-instruction writeback: when !readPredicate(), forwardOldRegs()
        # restores pre-rename dest values (instruction becomes a register-state
        # no-op). Called at execute, NOT at writeback (iew.cc:1267-1268).
        if not inst.readPredicate():
            inst.forwardOldRegs()

        # Store early completion on fault/false-predicate: non-conditional stores
        # that fault or have a false predicate produce no useful D-cache write, so
        # they are marked setExecuted() and sent to commit immediately at execute
        # time, bypassing the store writeback path (iew.cc:1242-1251).
        # Exception: store-conditionals defer setExecuted() to store writeback (§3.9).
        if (inst.IsStore or inst.IsAtomic) and not inst.IsStoreConditional:
            if inst.fault != NoFault or not inst.readPredicate():
                inst.setExecuted()
                instToCommit(inst)
                continue

        # Mispredict / violation detection (synchronous path)
        if inst.mispredicted() and not load_not_yet_executed:
            squashDueToBranch(inst, tid)        # writes iew_to_commit
        if lsq_store_violation:
            squashDueToMemOrder(inst, tid)      # writes iew_to_commit (priority over branch)
            violation_ack = 1                   # ack the sticky violation (ADR 0003, §1.10)

        instToCommit(inst)                      # allocates pending WB queue slot
```

> **Store-conditional exception:** SC instructions are NOT marked `setExecuted()` at execute time even on success — they set `canWB=true` at execute but defer `setExecuted()` to store writeback, where the LL/SC reservation is checked via `handleLockedWrite()` (see §3.9).

> **Fallback categories** (impure `compute()`, must use monolithic `inst.execute(xc)`): `CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`.

### 3.5 Writeback Coordination (Combinational, Writeback cycle)

For each instruction at the head of the pending writeback queue (up to `wbWidth` per cycle), passing the **writeback filter**:

| Filter Condition | Effect |
|------------------|--------|
| `inst.isSquashed()` | Skip — squashed after entering the WB queue |
| `!inst.isExecuted()` | Skip — not yet complete (e.g., strictly-ordered loads waiting for commit) |
| `inst.getFault() != NoFault` | Skip — faulting instructions don't produce valid results |

**Per-passing-instruction actions (single cycle, ordered for wakeup-select critical path):**
```
writebackInsts():
    for inst in pendingWBQueue_head[:wbWidth]:
        if not passes_filter(inst):  continue

        # 1. Wake dependents (must precede scheduleReadyInsts in same cycle)
        iq_wakeup_valid = 1;  iq_wakeup_inst = inst
        instQueue.wakeDependents(inst)
        pinnedWritesToComplete[inst.seqNum]--   # decrement per dest

        # 2. Scoreboard update (gated by pinnedWrites == 0)
        for dest in inst.destRegs:
            if pinnedWritesToComplete[inst.seqNum] == 0:
                wb_sb_set_req_valid = 1
                wb_sb_set_phys_reg  = dest

        # 3. PhysRegFile write (not on critical wakeup-select path)
        rf_write_req_valid = 1
        rf_write_phys_reg  = inst.destRegs[0]
        rf_write_data      = inst.result

        # 4. ROB update (not on critical path)
        wb_rob_update_valid        = 1
        wb_rob_update_seqnum       = inst.seqNum
        wb_rob_update_set_completed = 1
        wb_rob_update_fault        = inst.fault
        wb_rob_update_branch_taken = inst.branchTaken
        wb_rob_update_branch_mispredict = inst.mispredicted

    # Advance pending WB queue read pointer by wbWidth
    instQueue.scheduleReadyInsts()    # must follow wakeDependents + setReg
```

### 3.6 Squash Handling

IEW both **originates** squashes (mispredict/violation detected at Execute) and **consumes** squashes (from Commit via backward bus).

**Originating squashes** (writes `iew_to_commit`):

| Type | Trigger | `ic_squash_is_mispredict` | `ic_include_squash_inst` | Overwrite comparison |
|------|---------|---------------------------|--------------------------|----------------------|
| Branch mispredict | `inst.mispredicted()` after Execute | 1 | 0 | `seqNum < squashedSeqNum` (strict) |
| Memory violation | `lsq_store_violation` | 0 | 1 | `seqNum ≤ squashedSeqNum` (non-strict — wins ties) |

**Priority for simultaneous squashes (same cycle, same thread):** memory violation > branch mispredict > older-seqNum-wins. Only one squash direction per thread per cycle (`fetchRedirect[tid]` guard).

**Consuming squashes** (from `bc_iew_squash` / `bc_iew_rob_squashing`):
```
onSquash(tid):
    instQueue.squash(squashedSeqNum)     # invalidate younger IQ entries
    ldstQueue.squash(squashedSeqNum)     # invalidate younger LSQ entries (committed stores survive)
    fuPool.squash(squashedSeqNum)        # eager-free in-flight FUs younger than seqNum
    skidBuffer[tid].clear()              # invalidate all entries
    dispatchStatus[tid] = Squashing      # @update_ff
    # drain Rename inputs via emptyRenameInsts() while robSquashing held
```

> **IEW does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash** — that is Rename's responsibility via its squash recovery path. Squashed instructions reaching writeback are filtered out (§3.5) and do not update the Scoreboard or wake dependents.

### 3.7 Drain

| Aspect | Description |
|--------|-------------|
| **Trigger** | `stalls_drain[tid]` from CPU (same-cycle wire, bypasses pipeline register) |
| **Action** | `dispatchStatus[tid] = Blocked`; no new dispatch |
| **Release** | `stalls_drain[tid]` deasserted |
| **Drained check** | All skid buffers empty, all threads Idle or Blocked-with-drain, no in-flight `instToCommit`, FUPool no busy FUs, LSQ no in-flight stores |

### 3.8 Memory Replay/Retry Paths (Unified, ADR 0004)

gem5 models 5 distinct memory replay/retry paths in IEW (`iew.hh:178-190`: `rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`, `cacheUnblocked`). The CL model collapses these into **one unified retry mechanism** with a failure-type field that selects the re-entry point. The 5-path distinction is largely a gem5 C++ event-schedule artifact — in HW, all 5 result in re-issuing the instruction, differing only in trigger and re-entry point.

**Unified retry state (per failed memory instruction):**

| Field | Width | Description |
|-------|-------|-------------|
| `failure_type` | 3-bit enum | `reschedule` \| `replay` \| `retry` \| `block` \| `defer` |
| `inst` | DynInstWidth | The failed instruction (re-execution payload) |
| `tid` | ThreadIdWidth | Thread |

**Re-entry point selection by `failure_type`:**

| `failure_type` | Trigger | Re-entry point | Notes |
|----------------|---------|----------------|-------|
| `reschedule` | Strictly-ordered load (gated by `bc_strictly_ordered[tid]`, `iew.cc:1505`) | `instQueue.scheduleReadyInsts()` (Phase 4) → re-issue next cycle | Load replayed after commit releases ordering constraint |
| `replay` | SC failure (`handleLockedWrite` returns false), store writeback failure, partial-forwarding stall wakeup | `instQueue.scheduleReadyInsts()` (Phase 4) → re-issue next cycle | See §3.9 for SC failure path |
| `retry` | D-cache NAK (cache not blocked) | Re-send to D-cache when port available | LSQ `load_retry` CallerIfcCL (see LSQ §3.3) |
| `block` | D-cache blocked (`cacheUnblocked` not yet received) | Re-send to D-cache on `cacheUnblocked` | Held until D-cache unblocks |
| `defer` | TLB miss / translation deferred (called from within `executeInsts()`, `iew.cc:1207,1221,1237`) | `executeInsts()` direct re-entry (next Execute cycle) | Bypasses `scheduleReadyInsts` — re-enters the execute path directly |

> The `iq_deferred_mem_valid` / `iq_blocked_mem_valid` status signals (§1.8) become inputs to this unified mechanism — they indicate the IQ has a deferred/blocked instruction ready for re-entry. See [IQ_Block_Spec.md](IQ_Block_Spec.md) §4.7 for the IQ-internal replay lists and [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.3 for partial-forwarding stall and `load_retry`/`load_block`.

### 3.9 Store Conditional (LL/SC) Flow

Store-conditional (SC) instructions follow a deferred-completion flow distinct from regular stores. At execute, an SC sets `canWB=true` but is **NOT** marked `setExecuted()` — completion is deferred to store writeback, where the LL/SC reservation is checked.

**5-step SC flow:**

| Step | Stage | Action | C++ evidence |
|------|-------|--------|--------------|
| 1. Dispatch | Dispatch | Non-speculative IQ insert (qualifier `01`), LSQ store insert with `is_store_cond=1` | §3.1 |
| 2. Schedule | Issue | Commit-triggered schedule (non-spec release via `bc_non_spec_seqnum`) | §4.2 Phase 5 |
| 3. Execute | Execute | Compute effective address; LSQ sets `canWB=true`; do NOT call `setExecuted()` | `lsq_unit.cc:727-733` |
| 4. Store writeback | Store WB | Check LL/SC reservation via `handleLockedWrite()`: | `lsq_unit.cc:886-912` |
| 4a. — SC failure | | Schedule 1-cycle `WritebackEvent` (`curTick() + 1`) to complete the SC with failure result; instruction does NOT produce a D-cache write | `lsq_unit.cc:905` |
| 4b. — SC success | | Normal store writeback path (D-cache write) | — |
| 5. Completion | Writeback | `setExecuted()`, `instToCommit()` — happens via the `WritebackEvent` (failure) or normal store WB (success) | — |

> **Exception noted in §3.4:** SC instructions bypass the "store early completion on fault/false-predicate" path — only non-conditional stores (regular stores, atomics) complete early on fault/false-predicate. A faulting or false-predicate SC still completes early (it cannot succeed without a reservation), but a successful SC defers `setExecuted()` to store writeback. See [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.9 for SC/AMO LSQ-internal details.

---

## 4. Timing

### 4.1 Pipeline Stage Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **Dispatch** | 1 | Demux `rename_to_iew` by thread, route to IQ/LSQ (combinational), push to skid on stall |
| **Issue** | 1 | IQ wakeup→select→FU-alloc (IQ-internal, see IQ_Block_Spec §3); drive `iq_to_exec` pipeline register; **Phase A**: assert `rf_read_req_valid[]` |
| **Execute** | `issueToExecuteDelay + RF_READ_LATENCY` | **Phase B**: `inst.compute(operands)` (pure); **Phase B2** (LSU only): D-Cache access via LSQ; mispredict/violation detection; `instToCommit()` |
| **Writeback** | 1 (after Execute completes) | **Phase C**: wake dependents → setReg → rf_write → wb_rob_update |

### 4.2 Per-Cycle Phase Ordering (within `tick()`)

`@update_ff` runs before `@update_once`. No interface calls inside `@update_ff`.

```
Cycle N (tick):
  Phase 1: Preparation (@update_ff)
    - Reset wbCycle/wbNumInst, updatedQueues
    - LSQ.tick() housekeeping
    (NOTE: fetchRedirect is NOT reset here — it is cleared at the start of
     executeInsts() in Phase 4, matching gem5 `iew.cc:1144`. See §2.4, §3.4,
     §4.8, §7.2 — all aligned to "cleared at start of executeInsts() (Phase 4)".)

  Phase 2: FU Processing (@update_once, combinational)
    - sortInsts()                          [demux Rename inputs by thread]
    - fuPool.processFreeUnits()            [free FUs marked last cycle]

  Phase 3: Dispatch (per thread, @update_once)
    - checkSignalsAndUpdate(tid)           [read bc_iew_squash, bc_iew_rob_squashing, stalls]
    - dispatchInsts(tid)                   [route to IQ/LSQ, manage skid buffer]

  Phase 4: Execute + Writeback (@update_once)
    - executeInsts()                       [clears fetchRedirect at start; Phase B/B2/fallback; mispredict/violation; instToCommit]
    - writebackInsts()                     [Phase C: wakeDependents → setReg → rf_write → wb_rob_update]
    - instQueue.scheduleReadyInsts()       [schedule for NEXT cycle execution — must follow wakeDependents]
    - issueToExecQueue.advance()           [@update_ff: commit pipeline register]

  Phase 5: Commit-driven updates (per thread, @update_once)
    - ldstQueue.writebackStores()          [store D-cache writeback]
    - ldstQueue.commitStores/Loads(doneSeqNum)
    - instQueue.commit(doneSeqNum)
    - instQueue.scheduleNonSpec()          [if bc_non_spec_seqnum set]
    - broadcast free IQ/LQ/SQ entries      [to Rename and Fetch]

  Phase 6: Status update (@update_ff)
    - updateStatus()                       [Active/Inactive transition]
```

**Phase ordering constraints:**

| Constraint | Rationale |
|-----------|-----------|
| Dispatch (Phase 3) before Execute (Phase 4) | Newly dispatched instructions may be ready to issue; IQ ready queue must be populated before `scheduleReadyInsts()` |
| `executeInsts()` before `writebackInsts()` | Same-cycle writeback requires `instToCommit()` to have filled the pending WB queue |
| `writebackInsts()` before `scheduleReadyInsts()` | Woken dependents must be visible to IQ selector in the current cycle (when `IQ_WAKE_SELECT_CYCLES = 1`) |
| `scheduleReadyInsts()` before `issueToExecQueue.advance()` | Pipeline register advance commits issue results for next cycle |

### 4.3 Phased Execution Timing

| Phase | Pipeline Stage | Latency | Operations |
|-------|----------------|---------|------------|
| **Phase A** (Read Operands) | Issue | `RF_READ_LATENCY` (0 or 1) | Read source regs from PhysRegFile; FU allocation |
| **Phase B** (Compute) | Execute | op-specific (FU completion) | `inst.compute(operands)` — pure, no `xc` |
| **Phase B2** (Memory Access, LSU only) | Execute | `DCACHE_HIT_CYCLES` (loads) / 0 (stores, EA only) | D-Cache access via LSQ |
| **Phase C** (Write Results) | Writeback | 1 cycle | Write PhysRegFile; set Scoreboard; wake IQ dependents; update ROB |

**End-to-end timing (`RF_READ_LATENCY = 0`, `issueToExecuteDelay = 1`):**
```
Cycle N   (Issue):     IQ issues → iq_to_exec reg → rf_read_req → rf_read_data (same cycle, Phase A)
Cycle N+1 (Execute):   Phase B (compute) → Phase B2 (LSU, if applicable) → instToCommit
Cycle N+2 (Writeback): Phase C: wakeDependents → setReg → rf_write → wb_rob_update
                       (if IQ_WAKE_SELECT_CYCLES = 1: woken dependents selectable same cycle)
```

**With `RF_READ_LATENCY = 1`** (registered read): add 1 cycle between Issue and Execute; `issueToExecuteDelay` should be ≥ 2.

### 4.4 Wakeup-Select Critical Path

Tightest path in the O3 pipeline. Controlled by `IQ_WAKE_SELECT_CYCLES`:

| `IQ_WAKE_SELECT_CYCLES` | Path | Latency |
|-------------------------|------|---------|
| 1 (default, combined) | Writeback `wakeDependents` → CAM → set ready bits → select → FU-alloc → issue | 1 cycle |
| 2 (pipelined) | Wakeup (Cycle N) → Select (Cycle N+1) | 2 cycles (relaxes timing) |

### 4.5 Squash Latency

IEW-originated squash: IEW → Commit (1 cycle, `iewToCommitDelay = 1`) → backward bus (1 cycle) → Fetch/BAC redirect. **Total: 2 cycles** from mispredict detection to fetch redirect.

### 4.6 Memory Load Path Timing

```
Cycle N       (Issue):     IQ selects load → FU alloc → iq_to_exec reg
Cycle N+D     (Execute):   fromIssue read → lsq_execute_load → D-cache timing req sent
Cycle N+D+L   (D-cache):   recvTimingResp → LdWritebackEvent scheduled
Cycle N+D+L+1 (Async WB):  LdWritebackEvent fires → instToCommit → checkMisprediction (async path)
Cycle N+D+L+2 (Writeback): writebackInsts → wakeDependents → setReg → rf_write → wb_rob_update
Cycle N+D+L+3 (Schedule):  woken dependents selectable (same cycle if IQ_WAKE_SELECT_CYCLES = 1)

Where: D = issueToExecuteDelay + RF_READ_LATENCY, L = DCACHE_HIT_CYCLES
```

### 4.7 Combinational vs. Registered Signal Classification

| Category | Timing | Examples |
|----------|--------|----------|
| Forward pipeline registers | Registered | `ri_*`, `ie_*`, `ic_*` |
| Self-generated control | Combinational | `iew_block`, `iew_unblock`, `iew_has_stores_to_wb` |
| Backward bus Commit→IEW | Registered (`commitToIEWDelay`) | `bc_iew_squash`, `bc_non_spec_seqnum` |
| Occupancy/status | Combinational | `bc_iq_count`, `bc_free_iq_entries` |
| Dispatch outputs | Combinational (dispatch cycle) | `iq_insert_*`, `lsq_insert_*` |
| Wakeup/scheduling | Combinational (writeback/issue cycle) | `iq_wakeup_*`, `iq_issue_*` |

### 4.8 One-Shot Signals (must be consumed same cycle)

| Signal | Consequence of Missed Consumption |
|--------|-----------------------------------|
| `bc_non_spec_seqnum` | Non-spec instruction remains unscheduled; pipeline deadlock |
| `bc_strictly_ordered_load` | Load not replayed; pipeline stalls |
| `fetchRedirect[tid]` | Multiple same-thread squashes per cycle suppressed (cleared at start of `executeInsts()` each cycle) |

> **Sticky+ack signals (NOT one-shot):** `lsq_store_violation` / `lsq_store_violator_seqnum` are held sticky by the LSQ until IEW asserts `violation_ack` (see ADR 0003, §1.10). There is no lost-signal race — if IEW's `@update_once` misses a cycle, the LSQ re-raises. This section used to list `lsq_store_violation` as one-shot; that was the gem5 C++ model (`getMemDepViolator` atomic read+clear) and has been replaced by the HW-friendly sticky+ack handshake.

---

## 5. Major Data Flows

### 5.1 Dispatch → IQ/LSQ Flow

```
Rename (rename_to_iew) → IEW.Dispatch
    ↓ sortInsts() demux by tid
    ↓ per-instruction type routing (§3.1)
    ├─→ IQ.insert (with qualifier 00/01/10)
    └─→ LSQ.insertLoad / insertStore
    ↓ on IQ/LSQ full → skidBuffer.push, iew_block to Rename
    ↓ on skid drain  → iew_unblock to Rename
```

### 5.2 Issue → Execute → Writeback → Wakeup Flow (Phased)

```
IQ.wakeDependents (from prior writeback) → ready queue
    ↓ IQ.select + FUPool.alloc (issue cycle)
    ↓ iq_to_exec pipeline register (Phase A: rf_read_req → rf_read_data)
    ↓
IEW.Execute (Phase B: inst.compute(operands))
    ↓ if LSU: Phase B2 (lsq_execute → D-Cache → response)
    ↓ instToCommit → pending WB queue
    ↓
IEW.Writeback (Phase C):
    ├─→ IQ.wakeDependents (iq_wakeup_*)        [critical path]
    ├─→ Scoreboard.setReg (wb_sb_set_req_*)    [critical path]
    ├─→ PhysRegFile.write (rf_write_*)         [off critical path]
    └─→ ROB.update (wb_rob_update_*)           [off critical path]
    ↓
IQ.scheduleReadyInsts (woken dependents eligible next cycle, or same cycle if IQ_WAKE_SELECT_CYCLES = 1)
```

### 5.3 Mispredict / Violation → Squash Flow

```
Branch mispredict (synchronous, Execute):
    inst.mispredicted() → squashDueToBranch(inst, tid)
    → iew_to_commit: ic_squash=1, ic_squash_is_mispredict=1, ic_next_pc=advancePC(inst.pc), ic_squash_seqnum=inst.seqNum
    → Commit (1 cycle) → backward bus → Fetch/BAC redirect (1 cycle)

Memory ordering violation (asynchronous, D-Cache response):
    lsq_store_violation → squashDueToMemOrder(violator, tid)
    → iew_to_commit: ic_squash=1, ic_squash_is_mispredict=0, ic_include_squash_inst=1, ic_squash_seqnum=violator.seqNum
    → (priority over branch mispredict at same seqNum in same cycle)
    → mdu_violation_valid (parallel side-channel to MemDepUnit for StoreSet training)

Commit-originated squash (consumed by IEW):
    bc_iew_squash → IEW.onSquash(tid): IQ.squash + LSQ.squash + FUPool.squash + skidBuffer.clear
    bc_iew_rob_squashing (held) → dispatchStatus = Squashing, drain Rename inputs via emptyRenameInsts
```

### 5.4 Async Load Writeback Flow

```
D-cache response (any cycle) → recvTimingResp → LdWritebackEvent scheduled
    ↓ next cycle: LdWritebackEvent fires
    ↓ LSQUnit.writeback → instToCommit (async path, outside Phase 4)
    ↓ checkMisprediction (load-value-dependent mispredict, async path)
    ↓ writebackInsts (next Phase 4) processes the inst from pending WB queue
```

---

## 6. Control FSM States

### 6.1 Per-Thread Dispatch FSM (`dispatchStatus[tid]`)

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
        └─────────►│ Squashing  │──deasserted──►│
                   └────┬───────┘                │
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
| **Blocked** | IQ full, LSQ full, or BW exceeded | Move Rename inputs to skid; assert `iew_block[tid]` | Stall clears → `Unblocking` |
| **Unblocking** | `Blocked` + stall cleared | Dispatch from `skidBuffer[tid]` (strict priority); push new Rename inputs to skid | Skid empty → `Running` (assert `iew_unblock[tid]`) |
| **Squashing** | `bc_iew_squash` (initial) or `bc_iew_rob_squashing` (held) | Clear IQ/LSQ/skid younger than squash point; drain Rename inputs via `emptyRenameInsts()` | Both deasserted + no stall → `Running`; both deasserted + stall → `Blocked` |
| **Idle** | No instructions to dispatch and no internal activity | No dispatch; wait for incoming instructions | Instructions arrive → `Running` |

> **Two squash signals:** `bc_iew_squash` (one-shot) triggers initial squash; `bc_iew_rob_squashing` (held during ROB walk) keeps dispatch in `Squashing`. Both must be deasserted before returning to `Running`. Execute/Writeback (Phase 4) is **not** gated by `robSquashing` — squashed instructions are filtered individually via `isSquashed()` checks.

### 6.2 Execute/Writeback Status (`exeStatus`)

| Status | Condition |
|--------|-----------|
| **Running** | Any thread has ready IQ instructions, stores pending WB, or is unblocking |
| **Idle** | No internal activity across all threads (CPU may deschedule) |

> `exeStatus` is only ever `Running` or `Idle` — never `Squashing`. The `any_unblocking` condition prevents premature Idle while a thread is draining its skid buffer.

### 6.3 IEW Overall Status

| Status | Condition |
|--------|-----------|
| **Active** | Any thread has ready instructions, stores pending WB, or is unblocking |
| **Inactive** | No internal activity across all threads (CPU may deschedule) |

### 6.4 Store Writeback State (per LSQ unit)

| State | Meaning | Transition |
|-------|---------|------------|
| **Idle** | No store in flight to D-Cache | `lsq_writeback_req` asserted → `InFlight` |
| **InFlight** | Store packet sent, awaiting response | D-cache response → `Idle` |

Under TSO, `storeInFlight` gates `writebackStores()`: at most 1 store in flight per cycle.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width; `dispatchWidth`, `issueWidth`, `wbWidth` must be ≤ `MaxWidth` |
| `dispatchWidth` | — | Max instructions dispatched per cycle |
| `issueWidth` | — | Max instructions issued per cycle |
| `wbWidth` | — | Max instructions written back per cycle |
| `commitWidth` | — | Max instructions committed per cycle (Commit-side, referenced for WB→Commit bandwidth matching) |
| `StoreWritebackWidth` | 1 (min under TSO) | Max stores written back to D-cache per cycle |
| `PendingWBQueueDepth` | `wbWidth × 2` (recommended) | Bounded pending writeback queue depth; ≥ `MaxWidth + MaxAsyncWritebacksPerCycle` |
| `WritebackArbitrationPolicy` | `oldest_first` | WB arbitration: `oldest_first` (mandatory default, age-based) or `fifo` (gem5-compat, not recommended) |
| `SMTDispatchBandwidthModel` | `shared` | `shared` (total `dispatchWidth` across threads with arbiter, recommended) or `per_thread` (matches gem5) |
| `SMTDispatchArbiterPolicy` | `oldest_first` | `oldest_first` (mandatory default), `round_robin`, or `iteration_order` (matches gem5) |
| `MaxAsyncWritebacksPerCycle` | 1 (or = D-cache response ports) | Max async load writebacks (`LdWritebackEvent`) per cycle |
| `INSERT_FLAG_LATENCY` | 0 | ROB insert-time flag latency (0 = Rename-driven, this spec's approach; 1 = pipelined fallback) |
| `numThreads` | 1 | Hardware threads (≤ `MaxThreads`) |
| `MaxThreads` | compile-time | Max hardware thread count |
| `skidBufferMax` | `(renameToIEWDelay + 1) × renameWidth` | Per-thread skid buffer depth |
| `IQSize` | — | Instruction Queue capacity |
| `LQSize` | — | Load Queue capacity |
| `SQSize` | — | Store Queue capacity |
| `MaxDestRegs` | compile-time | Max destination registers per instruction |
| `MaxSrcRegs` | compile-time | Max source registers per instruction |
| `MaxMiscRegs` | compile-time | Max misc (CSR) destination registers per instruction |
| `MaxPinnedWrites` | compile-time | Max pinned write count per instruction |
| `renameToIEWDelay` | — | Pipeline register delay Rename→IEW |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (`iq_to_exec`) |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW (backward bus) |
| `iewToCommitDelay` | 1 (fixed) | Pipeline register delay IEW→Commit |
| `IQ_WAKE_SELECT_CYCLES` | 1 | Wakeup+select: 1 (combined) or 2 (pipelined) |
| `DCACHE_HIT_CYCLES` | — | D-cache load hit latency |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency: 0 (combinational) or 1 (registered). When 1, `issueToExecuteDelay` should be ≥ 2 |
| `SquashWidth` | — | Entries invalidated per cycle during squash |
| `UsePhasedExecution` | `true` | Enable three-phase execution; incompatible categories fall back to monolithic `inst.execute(xc)` |
| `PhasedCompatibleCategories` | see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.1 | Categories using phased path (INT_ALU_*, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT/FLOAT_LOAD/STORE) |
| `PhasedPhaseB2Categories` | LSU_* categories | Categories requiring Phase B2 (memory access via LSQ) in addition to Phase B |

### 7.1 Validation Constraints

```
assert(dispatchWidth <= MaxWidth)
assert(issueWidth     <= MaxWidth)
assert(wbWidth        <= MaxWidth)
```

### 7.2 CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| Dispatch routing | Combinational (`@update_once`) — pure routing of `rename_to_iew` to IQ/LSQ based on type |
| Skid buffer | State (`@update_ff`) — push/pop/clear at clock edge |
| `dispatchStatus[tid]` | State (`@update_ff`) — FSM transitions committed at clock edge |
| Pending WB queue | State (`@update_ff`) — write/read pointers advance at clock edge |
| `instToCommit` slot allocator (`wbCycle`/`wbNumInst`) | State (`@update_ff`) |
| `fetchRedirect[tid]` | State (`@update_ff`) — cleared at start of Execute each cycle |
| Caller interface calls to children (IQ, FUPool, LSQ, PhysRegFile, Scoreboard, ROB, Commit) | `@update_once` (combinational dispatch routing, execute orchestration, writeback coordination) |
| Callee interface (`rename_to_iew` from Rename) | `CalleeIfcCL` — buffers request into `pending_*` (Layer 1), `@update_ff` (Layer 5) commits to `state_*` |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` |
| Pipeline register advance (`issueToExecQueue.advance()`) | `@update_ff` — commits issue results for next cycle |
