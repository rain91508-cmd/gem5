# Rename Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md), [ROB_Block_Spec.md](ROB_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`

---

## 1. Interfaces and Signals

Notation:

- `N_lookup = MaxWidth × MaxSrcRegs`
- `N_rename = MaxWidth × MaxDestRegs`
- `N_squash = SquashWidth × MaxDestRegs`
- `InsertWidth = MaxWidth` (Rename inserts up to `MaxWidth` instructions into the ROB per cycle)

### 1.1 Decode → Rename: `decode_to_rename` (Registered, 1-cycle)

The Frontend→Control boundary. Decoded instructions arrive from the Decode stage with architectural register indices, opClass, and other DynInst metadata.

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `dr_insts[MaxWidth]` | DynInstWidth | Decoded instruction data |
| `dr_size` | log2(MaxWidth+1) | Number of valid instructions (optional; derivable from `dr_valid[]`) |

Key `dr_insts` fields consumed by Rename:

| Field | Description |
|-------|-------------|
| `dr_inst_seqnum` | Global sequence number |
| `dr_inst_tid` | Thread ID |
| `dr_inst_num_srcs` | Number of source registers |
| `dr_inst_num_dests` | Number of destination registers |
| `dr_inst_flat_src_reg[MaxSrcRegs]` | Flattened architectural source register IDs |
| `dr_inst_flat_dest_reg[MaxDestRegs]` | Flattened architectural destination register IDs |
| `dr_inst_op_class` | Operation class |
| `dr_inst_is_nop` | NOP (bypasses IQ) |
| `dr_inst_is_load` | Load instruction |
| `dr_inst_is_store` / `is_atomic` | Store / atomic instruction |
| `dr_inst_serialize_before` / `serialize_after` | Serialization flags |
| `dr_inst_is_non_speculative` / `is_barrier` / `is_store_conditional` | Commit-ready hints for ROB insert |

### 1.2 Rename → IEW: `rename_to_iew` (Registered, 1-cycle)

Renamed instructions forwarded to the execution subsystem (IEW).

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `ri_insts[MaxWidth]` | DynInstWidth | Renamed instruction data |

Fields added or updated by Rename:

| Field | Description |
|-------|-------------|
| `ri_inst_phys_src_reg[MaxSrcRegs]` | Physical source register IDs |
| `ri_inst_src_ready[MaxSrcRegs]` | Per-source ready flag from Scoreboard |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | New physical destination register IDs |
| `ri_inst_prev_phys_reg[MaxDestRegs]` | Previous physical mapping for each dest |
| `ri_inst_flat_dest_reg[MaxDestRegs]` | Flattened architectural dest register IDs |

### 1.3 Rename ↔ RenameMap (Combinational)

See [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md) for full signal definitions.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rmap_lookup_req_valid[N_lookup]` | N_lookup | Rename → RenameMap | Per-source lookup request |
| `rmap_lookup_arch_reg[N_lookup]` | RegIdWidth × N_lookup | Rename → RenameMap | Architectural source register |
| `rmap_lookup_phys_reg[N_lookup]` | PhysRegIdWidth × N_lookup | RenameMap → Rename | Current physical mapping |
| `rmap_rename_req_valid[N_rename]` | N_rename | Rename → RenameMap | Per-destination rename request |
| `rmap_rename_arch_reg[N_rename]` | RegIdWidth × N_rename | Rename → RenameMap | Architectural dest register |
| `rmap_rename_new_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | RenameMap → Rename | Newly allocated physical register |
| `rmap_rename_prev_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | RenameMap → Rename | Previous physical mapping |
| `rmap_can_rename_result` | 1 | RenameMap → Rename | True if sufficient free registers exist for the first instruction |
| `rmap_set_req_valid[N_squash]` | N_squash | Rename → RenameMap | Restore mapping during squash walk |
| `rmap_set_arch_reg[N_squash]` | RegIdWidth × N_squash | Rename → RenameMap | Architectural register to restore |
| `rmap_set_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Rename → RenameMap | Previous physical register to restore |
| `rmap_set_thread` | ThreadIdWidth | Rename → RenameMap | Thread for squash `setEntry` |
| `rmap_checkpoint_save_valid` | 1 | Rename → RenameMap | Checkpoint save request (optional) |
| `rmap_checkpoint_id` | log2(MaxCheckpoints+1) | Rename → RenameMap | Checkpoint slot to save into (optional) |
| `rmap_checkpoint_tid` | ThreadIdWidth | Rename → RenameMap | Thread to save (optional) |
| `rmap_checkpoint_save_ack` | 1 | RenameMap → Rename | Checkpoint save completed (optional) |
| `rmap_checkpoint_save_id` | log2(MaxCheckpoints+1) | RenameMap → Rename | Slot ID that was saved (optional) |
| `rmap_checkpoint_restore_valid` | 1 | Rename → RenameMap | Checkpoint restore request (optional) |
| `rmap_checkpoint_restore_id` | log2(MaxCheckpoints+1) | Rename → RenameMap | Checkpoint slot to restore from (optional) |
| `rmap_checkpoint_restore_tid` | ThreadIdWidth | Rename → RenameMap | Thread to restore (optional) |
| `rmap_checkpoint_restore_ack` | 1 | RenameMap → Rename | Checkpoint restore completed (optional) |
| `rmap_checkpoint_restore_id` | log2(MaxCheckpoints+1) | RenameMap → Rename | Slot ID that was restored (optional) |
| `rmap_checkpoint_overflow` | 1 | RenameMap → Rename | One-cycle pulse when checkpoint save overwrites oldest slot (optional) |

> **Intra-bundle dependency handling:** RenameMap lookups must observe same-cycle renames from earlier instructions in the bundle. The RenameMap implements this via a per-cycle bypass write buffer (see RenameMap spec Section 3.3).

### 1.4 Rename ↔ FreeList (Combinational Allocation)

FreeList allocation is normally encapsulated inside the RenameMap `rename()` operation. The signals below are the underlying allocation interface; in the PyMTL3 CL model they may be internal to the RenameMap module.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fl_alloc_req_valid[N_rename]` | N_rename | RenameMap → FreeList | Per-slot allocation request |
| `fl_alloc_req_reg_class[N_rename]` | RegClassWidth × N_rename | RenameMap → FreeList | Register class per slot |
| `fl_alloc_resp_valid[N_rename]` | N_rename | FreeList → RenameMap | Per-slot allocation success |
| `fl_alloc_resp_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | FreeList → RenameMap | Allocated physical register |
| `fl_alloc_empty[NumRegClasses]` | NumRegClasses | FreeList → RenameMap | Per-class empty flag (always false for MiscRegClass) |

### 1.5 Rename ↔ Scoreboard (Combinational)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_rename_query_valid[N_lookup]` | N_lookup | Rename → Scoreboard | Source readiness query |
| `sb_rename_query_phys_reg[N_lookup]` | PhysRegIdWidth × N_lookup | Rename → Scoreboard | Physical register to query |
| `sb_rename_query_ready[N_lookup]` | N_lookup | Scoreboard → Rename | Ready flag per source |
| `sb_unset_req_valid[N_rename]` | N_rename | Rename → Scoreboard | Mark new dest register busy |
| `sb_unset_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | Rename → Scoreboard | Physical register to unset |
| `sq_sb_set_req_valid[N_squash]` | N_squash | Rename → Scoreboard | Mark squashed destination register ready during squash walk |
| `sq_sb_set_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Rename → Scoreboard | Physical register to set ready |

> **Intra-bundle Scoreboard bypass:** A source query must see a same-cycle `sb_unset` from an earlier instruction in the bundle as **not ready**. The Scoreboard must implement same-cycle unset→query bypass.

### 1.6 Rename → ROB: Insert (Combinational, Half-Cycle Boundary)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-instruction insert request |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instruction payload (seqnum, tid, pc, dest regs, prev regs, flags) |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Mark commit-ready at insert time |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Mark executed at insert time (NOPs only) |

ROB insert response:

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-instruction insert accepted |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries |
| `rob_is_full` | 1 | ROB full |
| `rob_is_empty` | 1 | ROB empty (structural) |

> **RAW hazard resolution:** Because Rename inserts into the ROB while Commit reads the ROB head in the same cycle, a half-cycle boundary is required: Rename writes in the first half-cycle; Commit reads in the second half-cycle.

### 1.7 Rename ↔ ROB: Squash Recovery Walk (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Squash point sequence number |
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Walk entry valid per slot |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Entry sequence number |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of dest regs |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × N_squash | Architectural dest register |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × N_squash | Previous physical register |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × N_squash | New physical register |
| `rob_squash_walk_done` | 1 | All squashed entries walked |
| `rob_squash_walk_abort` | 1 | One-cycle pulse when a new squash supersedes the active walk. Rename discards partial data and restarts from the new squash point |

Walk direction: **tail → squash point** (youngest to oldest). This ensures the final `rmap_set_req` for each architectural register carries the correct pre-squash `prev_phys_reg`.

### 1.8 Rename → Commit: `freeingInProgress` Write (Combinational)

During squash recovery, Rename writes squashed physical registers into Commit's `freeingInProgress` buffer. Commit drains the buffer to the FreeList after the squash completes.

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fip_write_valid[N_squash]` | N_squash | Per-slot valid for FIP write |
| `cmt_fip_write_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Physical register to push |
| `cmt_fip_write_thread` | ThreadIdWidth | Target thread buffer |
| `cmt_fip_full` | 1 | FIP buffer full — stall walk |

### 1.9 Backward Control Bus Signals

**Consumed by Rename:**

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit | Squash this thread |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit | Squash point sequence number (valid when `bc_rename_squash` is asserted) |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit | ROB squash walk in progress |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit | Sequence number of the most recently committed instruction (valid when `bc_rename_squash` is deasserted) |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit | Free ROB entries |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit | ROB empty (includes store-WB completion) |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit | ROB was accessed this cycle |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | IEW | Free IQ entries |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | IEW | Instructions issued from IQ this cycle |
| `bc_used_iq[MaxThreads]` | MaxThreads | IEW | IQ was accessed this cycle |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | IEW | Free load queue entries |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | IEW | Free store queue entries |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | IEW | Loads dispatched to LQ this cycle |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | IEW | Stores/atomics dispatched to SQ this cycle |
| `bc_used_lsq[MaxThreads]` | MaxThreads | IEW | LSQ was accessed this cycle |
| `bc_iew_block[MaxThreads]` | MaxThreads | IEW | IEW is blocking this thread |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | IEW | IEW unblocking this thread |

**Produced by Rename:**

| Signal | Width | Destination | Description |
|--------|-------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Decode | Rename is blocking Decode |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Decode | Rename unblocked Decode |
| `bc_rename_serialize_stall[MaxThreads]` (optional) | MaxThreads | Decode | Rename is in `SerializeStall` for this thread (implies `bc_rename_block`) |

> **`bc_rename_block`/`bc_rename_unblock` mutual exclusion:** The two signals must never be asserted simultaneously for the same thread. A single encoded rename-state signal is sufficient.
>
> **`bc_serialize_after_active`:** This signal is produced by Commit and consumed by IQ (not Rename) to hold younger instructions while a `SerializeAfter` instruction is in-flight. It is listed here only because it replaces the gem5 `serializeOnNextInst` mechanism; see Section 3.6.
>
> **Occupancy timing prerequisite:** The combinational occupancy signals above assume same-cycle readback with write-bypass: ROB/IQ/LQ/SQ free-entry counts reflect same-cycle Rename inserts and IEW dispatches. Without the bypass, Rename must maintain `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters.

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `renameStatus[tid]` | enum | `Running`, `Idle`, `Blocked`, `Unblocking`, `SerializeStall`, `Squashing` |
| `insts[tid]` | circular FIFO | Instructions from `decode_to_rename` awaiting rename |
| `skidBuffer[tid]` | circular FIFO | Instructions captured while blocked |
| `serializeInst[tid]` | DynInst | Instruction held during `SerializeStall` |
| `resumeSerialize[tid]` | 1 | Resume `SerializeStall` after squash |
| `resumeUnblocking[tid]` | 1 | Resume `Unblocking` after squash |
| `stalls[tid].iew` | 1 | IEW block signal cached |
| `instsInProgress[tid]` | log2(ROBSize+1) | Shadow count of instructions renamed but not yet retired (used only if occupancy bypass is unavailable) |

### 2.2 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `toIEWIndex` | log2(MaxWidth+1) | Current write slot into `rename_to_iew` |
| `blockThisCycle` | 1 | Any thread needs to block this cycle |
| `wroteToTimeBuffer` | 1 | Activity flag (Rename produced output) |

### 2.3 Queue Sizing

- `insts[tid]`: `decodeRenameBufSize` entries (shared pool quota)
- `skidBuffer[tid]`: `(decodeToRenameDelay + 1) × decodeWidth` entries

---

## 3. Functionalities

### 3.1 Per-Cycle Phase Ordering

> **Prerequisite:** The hazard checks below assume the backward bus provides **same-cycle occupancy readback with write-bypass** (i.e. `bc_free_*_entries` already account for instructions Rename inserts and IEW dispatches in the current cycle). If the implementation uses delayed occupancy updates instead, Rename must maintain `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters and subtract them from the received free-entry counts.

```
Cycle N:
  Phase 1 (first half-cycle):
    - Read decode_to_rename pipeline register
    - Distribute instructions into insts[tid] queues
    - Read backward bus signals and occupancy counts
    - Handle squashes and state transitions

  Phase 2 (second half-cycle):
    - For each active thread:
        - Structural hazard / FreeList pre-check
        - Rename source registers (lookup + Scoreboard query)
        - Rename destination registers (FreeList alloc + RenameMap update)
        - WAW / serialization handling
        - Insert into ROB
        - Write to rename_to_iew pipeline register
    - Evaluate blockThisCycle; assert block/unblock signals
```

### 3.2 Thread Selection and Rename Loop

Rename processes instructions in program order per thread. With SMT, a round-robin pointer selects among active threads each cycle.

```
renameLoop(tid):
    queue = (renameStatus[tid] == Unblocking) ? skidBuffer[tid] : insts[tid]

    if queue.empty: return

    // FreeList pre-check for the first instruction
    if !rmap_can_rename_result:
        blockThisCycle = true; block(tid); return

    // ROB / IQ capacity check
    min_free = min(bc_free_rob_entries[tid], bc_free_iq_entries[tid])
    if min_free <= 0:
        block(tid); return
    insts_to_rename = min(min_free, queue.count, renameWidth - toIEWIndex)

    while insts_to_rename > 0:
        inst = queue.front()

        // Per-instruction LQ/SQ check
        if inst.isLoad  and bc_free_lq_entries[tid] <= 0: break
        if inst.isStore/atomic and bc_free_sq_entries[tid] <= 0: break

        // Per-instruction FreeList check
        if !renameMap.canRename(inst):
            queue.push_front(inst); blockThisCycle = true; break

        queue.pop_front()
        if inst.isSquashed: continue

        // WAW hazard on fixed-mapping misc registers
        if inst.hasMiscDest and !inst.isSerializeAfter:
            handleMiscRegWaW(inst, tid)

        // SerializeBefore handling
        if inst.serializeBefore and !inst.serializeHandled:
            // A temporary SerializeBefore (from WAW) must be cleared after drain;
            // do not mark it handled.
            if !inst.serializeBeforeTemporary:
                inst.serializeHandled = true
            renameStatus[tid] = SerializeStall
            serializeInst[tid] = inst
            blockThisCycle = true; break

        // SerializeAfter / store-conditional instructions pass through Rename.
        // Commit asserts bc_serialize_after_active while they are in-flight,
        // and IQ holds younger instructions until the signal deasserts.
        if (inst.isSerializeAfter or inst.isStoreConditional) and !inst.serializeHandled:
            inst.serializeHandled = true

        renameSrcRegs(inst, tid)
        renameDestRegs(inst, tid)

        toIEW->insts[toIEWIndex] = inst
        rob_insert(inst, tid)
        if !rob_insert_ack[toIEWIndex]:
            queue.push_front(inst)
            blockThisCycle = true
            break
        toIEW->valid[toIEWIndex] = 1
        toIEWIndex++

        insts_to_rename--

    if insts_to_rename > 0 or blockThisCycle:
        block(tid)

> **Shadow counters:** If the backward bus does not provide same-cycle occupancy bypass, increment `instsInProgress[tid]` on every successful ROB insert and decrement it when Commit broadcasts a retired `bc_rename_commit_seqnum` for this thread. `loadsInProgress`/`storesInProgress` are maintained similarly for LSQ capacity.

### 3.3 Source Register Renaming

For each source register:

```
renameSrcRegs(inst, tid):
    for s in 0..inst.numSrcRegs-1:
        arch = inst.flat_src_reg[s]
        phys = renameMap.lookup(arch)           // rmap_lookup_*
        inst.phys_src_reg[s] = phys
        inst.src_ready[s] = scoreboard.isReady(phys)   // sb_rename_query_*
```

### 3.4 Destination Register Renaming

For each destination register:

```
renameDestRegs(inst, tid):
    for d in 0..inst.numDestRegs-1:
        arch = inst.flat_dest_reg[d]
        (newPhys, prevPhys) = renameMap.rename(arch)   // rmap_rename_*
        inst.phys_dest_reg[d] = newPhys
        inst.prev_phys_reg[d] = prevPhys
        scoreboard.unsetReg(newPhys)                    // sb_unset_*
```

> **Ordering:** Source registers are renamed **before** destination registers so an instruction does not read its own newly allocated physical register.

### 3.5 WAW Hazard Detection for Fixed-Mapping Registers

For each misc register destination:

```
handleMiscRegWaW(inst, tid):
    for d in 0..inst.numDestRegs-1:
        if inst.flat_dest_reg[d].class == MiscRegClass:
            phys = renameMap.lookup(inst.flat_dest_reg[d])
            if !phys.isAlwaysReady() and !scoreboard.isReady(phys):
                inst.setSerializeBefore()
                inst.serializeBeforeTemporary = true
                return
```

### 3.6 Serialization Handling

**SerializeBefore:**

1. Rename enters `SerializeStall`.
2. Instruction is held in `serializeInst[tid]`.
3. `bc_rename_block[tid]` asserted.
4. Exit when `bc_rob_empty[tid]` is true (with write-bypass) or `bc_rob_empty[tid] && instsInProgress[tid]==0` otherwise.
5. On exit, clear the temporary `SerializeBefore` flag (if WAW-induced) and re-queue the instruction at the front of the rename input. The `serializeHandled` flag remains set for ISA-level serializing instructions so they are not re-stalled.

**SerializeAfter / Store-Conditional:**

`SerializeAfter` instructions and store-conditionals pass through Rename normally. They do not stall in Rename; instead, Commit asserts `bc_serialize_after_active` while the instruction is in-flight, and the IQ uses that signal to hold younger instructions until it deasserts. Rename only sets `inst.serializeHandled = true` so the flag is not re-evaluated.

> **Note:** This replaces the gem5-style `serializeAfterPending` mechanism, which forced the next younger instruction to act as `SerializeBefore`.

### 3.7 ROB Insertion

```
rob_insert(inst, tid):
    slot = next free ROB insertion slot
    rob_insert_req_valid[slot] = 1
    rob_insert_thread = tid
    rob_insert_inst[slot] = inst
    rob_insert_set_can_commit[slot] =
        inst.isNop
        || inst.isStoreConditional
        || inst.isBarrier
        || inst.isNonSpeculative
        || inst.canCommit()
    rob_insert_set_executed[slot] = inst.isNop
```

If `rob_insert_ack[slot]` is deasserted, the instruction remains at the front of the rename queue and `blockThisCycle` is set.

### 3.8 Squash Recovery

When `bc_rename_squash[tid]` is asserted:

1. Capture `squash_seq_num = bc_rename_squash_seqnum[tid]`.
2. Save previous state into `resumeSerialize[tid]` / `resumeUnblocking[tid]`.
3. Mark instructions in `decode_to_rename` with `seqNum > squash_seq_num && tid` as squashed.
4. Clear `insts[tid]` and `skidBuffer[tid]`.
5. Set `renameStatus[tid] = Squashing`.
6. Initiate ROB squash walk.

During the walk:

```
for each walked entry with seqNum > squash_seq_num:
    for d in 0..num_dests-1:
        if new_phys_reg[d] != prev_phys_reg[d]:
            rmap_set_req(arch_reg[d], prev_phys_reg[d])
            cmt_fip_write_valid = 1
            cmt_fip_write_phys_reg = new_phys_reg[d]
        // Mark the squashed destination ready. Required for fixed-mapping
        // registers that remain live; harmless for renameable registers that
        // will be reclaimed by the FreeList.
        sq_sb_set_req_valid = 1
        sq_sb_set_phys_reg = new_phys_reg[d]
```

On walk completion (`rob_squash_walk_done`):

- If `resumeSerialize[tid]` and the held serializing instruction survives: `SerializeStall`
- Else if `resumeUnblocking[tid]`: `Unblocking`
- Else: `Running`

If a new squash arrives during the walk, abort the current walk, clear any speculative rename-map write buffer, clear `freeingInProgress` entries accumulated for this thread, and restart from the new squash point (or restore a checkpoint first).

### 3.9 Checkpoint Save / Restore (Optional)

- **Save:** Assert `rmap_checkpoint_save_valid` / `fl_ckpt_save_valid` at branch or interval boundaries. Save is background; do not request a new save until `rmap_checkpoint_save_ack`.
- **Restore:** On squash, if a checkpoint with `ckpt_seqNum <= squash_seq_num` exists, assert `rmap_checkpoint_restore_valid` / `fl_ckpt_restore_valid`, stall until `rmap_checkpoint_restore_ack` / `fl_ckpt_restore_done`, then perform a gap walk from the checkpoint to the squash point.

### 3.10 Block / Unblock and Skid Buffer

**On block:**
- Assert `bc_rename_block[tid]`.
- Capture instructions arriving from Decode into `skidBuffer[tid]`.

**On unblock:**
- When stall conditions clear, transition to `Unblocking`.
- Drain `skidBuffer[tid]` before reading new `insts[tid]`.
- When skid buffer empty, assert `bc_rename_unblock[tid]` and transition to `Running`.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **D→R pipeline register** | 1 | Decode output staged for Rename |
| **Rename Phase 1** | 0.5 | Signal processing, state update, hazard pre-check |
| **Rename Phase 2** | 0.5 | Rename loop, resource updates, ROB insert, IEW output |
| **R→IEW pipeline register** | 1 | Renamed instructions staged for IEW |

### 4.2 Interface Timing Summary

| Interface | Timing |
|-----------|--------|
| `decode_to_rename` | Registered (1-cycle) |
| `rename_to_iew` | Registered (1-cycle) |
| Rename ↔ RenameMap | Combinational |
| Rename ↔ FreeList | Combinational (via RenameMap) |
| Rename ↔ Scoreboard | Combinational |
| Rename → ROB insert | Combinational, half-cycle boundary |
| ROB → Rename squash walk | Combinational |
| Rename → Commit FIP write | Combinational |
| Rename → Decode block/unblock | Combinational (same-cycle) |
| Commit/IEW → Rename backward bus | Combinational (with write-bypass) |

### 4.3 Critical Paths

1. **RenameMap lookup → Scoreboard query → `src_ready`** (dominant path).
2. **RenameMap rename → FreeList allocation → RenameMap write**.
3. **ROB insert with half-cycle boundary**.
4. **Intra-bundle bypass CAM** for same-cycle dependency resolution.

For wide designs (≥6-wide), consider two-cycle pipelining of the lookup→query chain.

---

## 5. Major Data Flows

### 5.1 Normal Rename Flow

```
Decode → decode_to_rename → Rename
    ├── RenameMap.lookup(src) → phys_src → Scoreboard.query → src_ready
    ├── RenameMap.rename(dest) → (new_phys, prev_phys) → Scoreboard.unset(new_phys)
    └── ROB.insert(inst) + rename_to_iew → IEW
```

### 5.2 Squash Recovery Flow

```
Commit → bc_rename_squash + bc_rename_squash_seqnum
    ↓
Rename → Squashing; clear insts/skid; initiate ROB walk
    ↓
ROB → rob_squash_walk_* (tail → squash point)
    ↓
Rename → rmap_set_req(prev_phys)  → RenameMap restored
       → cmt_fip_write(new_phys) → Commit freeingInProgress
       → sq_sb_set_req (all squashed dests) → Scoreboard ready
    ↓
ROB walk done → Rename resumes (Running / SerializeStall / Unblocking)
    ↓
Commit drains freeingInProgress → cmt_fl_free_req → FreeList
```

### 5.3 Serialization Stall Flow

```
Rename sees SerializeBefore instruction
    ↓
renameStatus[tid] = SerializeStall; bc_rename_block[tid] = 1
    ↓
Wait for bc_rob_empty[tid]
    ↓
Re-queue serializeInst[tid] at front; renameStatus = Running
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 State Diagram

```
                     insts arrive
         Idle ─────────────────────→ Running
          ↑                            │
          │                            │ stall / canRename fail
          │                            ▼
          │     skid empty           Blocked
          └──── Unblocking ←──────────┘
                │
                │ SerializeBefore
                ▼
          SerializeStall  ←───────┐
                │                 │
                │ bc_rob_empty    │ squash
                ▼                 │
             Running/Unblocking   │
                                  │
                                  ▼
                              Squashing
                squash done ────┘
```

### 6.2 State Descriptions

| State | Description | Entry | Exit |
|-------|-------------|-------|------|
| `Idle` | No instructions available | Reset or queue drained | Instructions arrive |
| `Running` | Normal rename | Default | Stall → `Blocked`; `SerializeBefore` → `SerializeStall`; squash → `Squashing`; no work → `Idle` |
| `Blocked` | Structural hazard | `checkStall()` true or `canRename` fail | Stall clears → `Unblocking` |
| `Unblocking` | Draining skid buffer | `Blocked` or post-squash resume | Skid empty → `Running` |
| `SerializeStall` | Waiting for ROB drain | `SerializeBefore` instruction | `bc_rob_empty[tid]` → `Running` (skid empty) or `Unblocking` |
| `Squashing` | ROB walk in progress | `bc_rename_squash[tid]` | Walk done → `Running` / `SerializeStall` / `Unblocking` |

### 6.3 State Transition Table

| Current | Condition | Next | Action |
|---------|-----------|------|--------|
| Running/Idle | Stall or canRename fail | Blocked | `skidInsert(tid)`, assert `bc_rename_block` |
| Running/Idle | SerializeBefore | SerializeStall | Hold `serializeInst[tid]`, assert `bc_rename_block` |
| Running/Idle | Squash | Squashing | Save resume flags, clear queues, initiate ROB walk |
| Blocked | Stall clears | Unblocking | Drain skid buffer |
| Unblocking | Skid empty and no serialize resume | Running | Assert `bc_rename_unblock` |
| SerializeStall | `bc_rob_empty` true | Running / Unblocking | Re-queue serializing instruction |
| Squashing | Walk done, no resume flags | Running | Resume normal rename |
| Squashing | Walk done, `resumeSerialize` | SerializeStall | Resume serialization |
| Squashing | Walk done, `resumeUnblocking` | Unblocking | Drain skid buffer |

### 6.4 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `renameStatus[tid]` | `Idle` |
| `insts[tid]` | empty |
| `skidBuffer[tid]` | empty |
| `serializeInst[tid]` | null |
| `resumeSerialize[tid]` | false |
| `resumeUnblocking[tid]` | false |
| `stalls[tid].iew` | false |
| `instsInProgress[tid]` | 0 |
| `toIEWIndex` | 0 |
| `blockThisCycle` | false |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | 8 | Max rename width (instructions/cycle) |
| `renameWidth` | MaxWidth | Effective rename width (≤ MaxWidth) |
| `decodeWidth` | 8 | Decode throughput |
| `MaxThreads` | 1 | Hardware threads |
| `MaxSrcRegs` | 4 | Max source registers per instruction |
| `MaxDestRegs` | 2 | Max destination registers per instruction |
| `ROBSize` | 256 | ROB entries per thread |
| `IQSize` | 64 | IQ entries per thread |
| `LQSize` / `SQSize` | 32 / 32 | Load / store queue entries per thread |
| `SeqNumWidth` | 48 | Sequence number width |
| `NumPhysRegs[c]` | 256 | Physical registers per renameable class |
| `NumArchRegs[c]` | 32 | Architectural registers per class |
| `NumRegClasses` | 8 | Total register classes (including Misc) |
| `NumRegClasses_renameable` | 7 | Renameable classes (excluding Misc) |
| `SquashWidth` | 8 | ROB walk bandwidth (entries/cycle) |
| `FreeInProgressBufDepth` | ROBSize × 2 | Per-thread FIP buffer depth |
| `FreeInProgressDrainWidth` | max(1, MaxWidth × MaxDestRegs / 4) | Min FIP drain slots per cycle |
| `MaxCheckpoints` | 8 | RenameMap checkpoint slots per thread (optional; must equal FreeList `NumCheckpoints` for atomic save/restore) |
| `SquashCheckpointInterval` | 32 | Instructions between interval checkpoints (optional) |
| `decodeToRenameDelay` | 1 | Decode→Rename pipeline delay |
| `skidBufferMax` | (decodeToRenameDelay + 1) × decodeWidth | Max skid buffer entries per thread |
