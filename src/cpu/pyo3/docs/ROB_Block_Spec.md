# ROB — Block-Level Specification

**Block:** ROB (Reorder Buffer)
**Scope:** Per-thread circular buffer holding all in-flight instructions in program order for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.8, 3.3.4, 3.3.12, 3.3.14, 3.3.22, 3.4.15, 3.4.16, 5.1)

---

## 1. Block Overview

The Reorder Buffer (ROB) is the central ordering structure of the O3 pipeline. It holds every in-flight instruction from rename to commit in strict program order, enabling precise exceptions, in-order retirement, and squash-based recovery. Each ROB entry tracks the instruction's status (issued, executed, commit-ready), destination register mappings (for commit-time state update and squash-time rename-map restoration), and fault information.

The ROB is organized as **per-thread circular SRAM ring buffers** with head and tail pointers. This is a deliberate hardware deviation from gem5, which uses `std::list<DynInstPtr>` per thread ([rob.hh:289](file:///home/cp/gem5/src/cpu/o3/rob.hh#L289)). The circular SRAM design provides deterministic area, O(1) head/tail access, and natural wrapping behavior required by hardware.

**Primary operations:**

| Operation | Caller | Purpose |
|-----------|--------|---------|
| **Insert** | Rename | Allocate entry at tail on instruction rename |
| **Read head** | Commit | Inspect head instruction for commit eligibility |
| **Retire** | Commit | Dequeue head instruction after successful commit |
| **WB update** | Writeback | Mark instruction complete, write results/faults |
| **Squash** | Commit | Invalidate all instructions younger than squash point |
| **ROB walk** | Rename | Sequential read of entries for squash recovery |
| **Free-entry query** | Rename | Combinational read of available capacity |

---

## 2. Detailed Functionality

### 2.1 Circular Buffer Organization

Each thread owns a logically independent circular buffer with the following pointers:

| Pointer | Width | Description |
|---------|-------|-------------|
| `head_ptr[tid]` | log2(ROBSize) | Index of the oldest (next-to-commit) entry |
| `tail_ptr[tid]` | log2(ROBSize) | Index of the next free slot for insertion |
| `count[tid]` | log2(ROBSize+1) | Number of occupied entries for this thread |

**Full condition:** `count[tid] == maxEntries[tid]`
**Empty condition:** `count[tid] == 0`

The buffer wraps naturally: after writing to slot `ROBSize-1`, `tail_ptr` returns to `0`. The SRAM array is indexed by `[head_ptr .. tail_ptr-1]` (modular).

> **SMT partitioning:** In multi-threaded mode, the total ROB capacity (`ROBSize`) is divided among threads according to `robPolicy`. Each thread's `maxEntries[tid]` caps its occupancy. The pointers and counts are per-thread, but the underlying SRAM is shared. See Section 2.8 for policy details.

### 2.2 Entry Allocation (Insert)

When Rename has a valid instruction to insert:

```
assert(!rob_is_full[tid])           // Rename checks free entries before requesting
slot ← tail_ptr[tid]
rob_entry[slot] ← rob_insert_inst   // Write all rename-time fields (Section 3.4.16)
rob_entry[slot].status ← InROB
rob_entry[slot].can_commit ← rob_insert_set_can_commit  // For non-speculative insts
tail_ptr[tid] ← (tail_ptr[tid] + 1) mod ROBSize
count[tid] ← count[tid] + 1
```

- **Bandwidth:** One instruction per cycle per thread (matching Rename output rate). The insert interface carries a single `rob_insert_inst` bundle per cycle.
- **Ack:** The ROB asserts `rob_insert_ack` in the same cycle if the insert succeeds.
- **Non-speculative instructions:** NOPs, store conditionals, barriers, and general non-speculative ops set `rob_insert_set_can_commit = 1` at insert time. In gem5, these instructions have `setCanCommit()` called at dispatch time ([iew.cc:1035-1076](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035-L1076)), but they still go through writeback (which sets `setExecuted()`). The `rob_insert_set_can_commit` flag ensures the ROB entry is marked commit-ready at insert time so that it can commit as soon as execution completes; without this flag, there would be a window where the instruction has executed but the ROB entry is not yet marked commit-ready. Note: these instructions still receive WB→ROB updates (`set_completed`, `set_can_commit`) at writeback time — the insert-time flag is an early enable, not a bypass.

> **gem5 deviation:** In gem5, `rob->insertInst(inst)` is called by **Commit** inside `Commit::getInsts()` ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)), not by Rename. This spec consolidates both the free-entry query and insertion into a single Rename→ROB interface, eliminating one cycle of pipeline latency and the indirection through Commit.

### 2.3 Head/Tail Management

#### 2.3.1 Head Pointer

The head pointer advances when Commit issues `rob_retire_req`:

```
assert(count[tid] > 0)
assert(rob_entry[head_ptr[tid]].can_commit)  // Must be ready
head_ptr[tid] ← (head_ptr[tid] + 1) mod ROBSize
count[tid] ← count[tid] - 1
```

In SMT mode, the "global" head for Commit scheduling purposes is the oldest instruction across all active threads (lowest sequence number). The ROB exposes `rob_head_valid` and `rob_head_ready` per thread, and Commit selects the thread with the oldest committable instruction.

#### 2.3.2 Tail Pointer

The tail pointer advances on insert (Section 2.2) and retreats on squash when the squashed range includes the tail entry. On squash:

```
// All entries with seqNum > squash_seqnum are invalidated
// tail_ptr retreats to the first surviving entry (or stays if
// the squash does not reach the tail)
if squash reaches tail:
    tail_ptr[tid] ← (index of last surviving entry + 1) mod ROBSize
    count[tid] ← count[tid] - num_squashed
```

### 2.4 Status Tracking

Each ROB entry maintains a status field that progresses through:

```
InROB → Executed → ReadyToCommit → [Retired/Squashed]
```

| Status | Set by | Meaning |
|--------|--------|---------|
| `InROB` | Insert (Rename) | Instruction allocated, awaiting execution |
| `Executed` | WB→ROB update | Instruction has completed execution |
| `ReadyToCommit` | WB→ROB update (`set_can_commit`) | All results available, eligible for retirement |
| `Squashed` | Squash logic | Marked for removal during squash |

Additionally, a boolean `can_commit` flag (written by WB→ROB or at insert time for non-speculative instructions) gates the commit eligibility check. The head instruction is commit-eligible when `can_commit == true`.

> **Hardware note on `ReadyToCommit` vs. `can_commit`:** The `ReadyToCommit` status and the `can_commit` flag carry redundant information — both indicate that the instruction is eligible for commit. For a minimal hardware implementation, the `can_commit` flag alone is sufficient to gate commit eligibility, and the status field can be simplified to `{InROB, Executed, Squashed}` (removing `ReadyToCommit`). The `ReadyToCommit` status is retained in this spec for clarity and alignment with gem5's `readyToCommit()` semantics. When `can_commit` is set (by WB→ROB update or at insert time), the status should also be advanced to `ReadyToCommit` for consistency.

### 2.5 WB→ROB Update

The writeback stage updates up to `MaxWidth` ROB entries per cycle. For each completing instruction, the ROB locates the entry by sequence number and writes:

- `can_commit ← 1` (via `wb_rob_update_set_can_commit`)
- `fault ← wb_rob_update_fault` (if any)
- `status ← Executed` (via `wb_rob_update_set_completed`)
- `dest_misc_reg_val ← wb_rob_update_misc_reg_val` (for misc register destinations)

> **Note on `branch_taken`, `branch_mispredict`, and `effective_addr`:** These signals are carried on the WB→ROB interface bus (Section 3.7) for consumption by other pipeline stages (IEW squash logic, LSQ store forwarding) but are **not** stored in the ROB entry. In this spec's model, branch mispredictions are detected and squashes are initiated at the IEW stage, so the ROB does not need to retain branch resolution outcomes. Store effective addresses are maintained by the LSQ.

The ROB performs an **associative lookup by sequence number** to find the target entry. In a circular SRAM design, this can be implemented as:

1. **Direct index computation:** If sequence numbers are assigned monotonically and the ROB is the sole allocator, the slot index is `(seqNum - base_seqNum) mod ROBSize`, where `base_seqNum` is the sequence number at the current head. This is O(1).
2. **CAM lookup:** A content-addressable memory tag array stores `seqNum` per slot. The WB update provides `wb_rob_update_seqnum` and the CAM returns the matching slot index. This is area-expensive but fully parallel.
3. **SRAM index array:** A secondary SRAM indexed by `(seqNum mod SeqNumRange)` maps sequence numbers to ROB slot indices. This trades area for O(1) lookup.

The recommended approach for hardware is (1) when the sequence number space and ROB size have a known relationship, or (3) otherwise.

### 2.6 Commit Read and Retire

#### 2.6.1 Head Read

Commit queries the head instruction via `rob_read_head_req`:

```
entry ← rob_entry[head_ptr[tid]]
rob_head_inst ← entry              // Full entry fields (Section 3.4.15)
rob_head_valid ← (count[tid] > 0)
rob_head_ready ← entry.can_commit  // Faulted instructions must still be commit-ready so Commit can handle the exception. In gem5, readyToCommit() = CanCommit && Executed; here can_commit subsumes both because it is set only after WB→ROB update (which implies execution completion) or at insert time for non-speculative instructions that bypass execution.
```

The response is combinational — Commit can evaluate commit eligibility in the same cycle as the request.

#### 2.6.2 Retirement

When Commit asserts `rob_retire_req`:

```
assert(rob_entry[head_ptr[tid]].can_commit)
// Commit stage handles state update (rename map, free list, misc regs)
// ROB simply advances head pointer
head_ptr[tid] ← (head_ptr[tid] + 1) mod ROBSize
count[tid] ← count[tid] - 1
rob_retire_ack ← 1
```

The ROB does not itself update the rename map, free list, or misc register file at retirement — those operations are driven by Commit using the `rob_head_inst` fields. The ROB's responsibility at retire is strictly pointer advancement and count decrement.

> **Squash-status check at commit:** Squashed entries have `can_commit = true` (set during the squash walk per Section 2.7.2 to allow drain). Commit must verify that the head entry's status is not `Squashed` before performing a normal commit — squashed entries are drained (retired without architectural effect) rather than committed. In gem5, `Commit::commit()` checks `inst->isSquashed()` before committing.

### 2.7 Squash

#### 2.7.1 Squash Initiation

When Commit detects a squash condition (mispredicted branch, exception, interrupt), it asserts:

```
rob_squash_req     ← 1
rob_squash_seqnum  ← squash_point_seqNum
rob_squash_thread  ← tid
```

The ROB enters `ROBSquashing` state for the affected thread:

```
rob_status[tid] ← ROBSquashing
done_squashing[tid] ← false
squashed_seqnum[tid] ← squash_point_seqNum
squash_it[tid] ← tail_ptr[tid]   // Start from tail (youngest)
```

#### 2.7.2 Per-Cycle Squash Walk

Each cycle while squashing, the ROB processes up to `SquashWidth` entries starting from the tail, moving toward the head:

```
for i in 0 .. SquashWidth-1:
    if squash_it[tid] == head_ptr[tid] || rob_entry[squash_it[tid]].seqnum <= squashed_seqnum[tid]:
        done_squashing[tid] ← true
        break
    entry ← rob_entry[squash_it[tid]]
    entry.status ← Squashed
    entry.can_commit ← true        // Allow drain (gem5 convention)
    // Retreat squash iterator toward head
    squash_it[tid] ← (squash_it[tid] - 1) mod ROBSize
    num_squashed++
```

After all entries in the squash range are invalidated, `tail_ptr[tid]` is updated to the first surviving entry past the squash point, and `count[tid]` is decremented by the number of squashed entries.

#### 2.7.3 Squash Completion

When `done_squashing[tid]` is asserted, the ROB asserts `rob_squash_ack` and transitions back to `Running`:

```
rob_status[tid] ← Running
rob_squash_ack ← 1
```

The `bc_rob_squashing[tid]` signal on the backward control bus remains asserted from squash initiation until `rob_squash_ack`, stalling upstream stages (Rename, Fetch).

> **Ordering dependency with ROB walk for recovery (Section 2.8):** The squash invalidation walk (this section) and the ROB walk for rename map recovery (Section 2.8) operate on overlapping entries. The ROB walk for recovery must complete (or at least read all required entries) before the squash invalidation overwrites those entries' status to `Squashed`. In practice, the rename map recovery walk is initiated by Rename and reads entries from the squash point toward the tail, while the squash invalidation is initiated by Commit and marks entries from the tail toward the head. Since both walks proceed from opposite ends, the recovery walk should be initiated first or concurrently. The `bc_rename_rob_squashing` signal stalls Rename until the recovery walk completes, and the squash invalidation must not destroy recovery-critical data before the walk reads it.

### 2.8 ROB Walk for Squash Recovery

This spec replaces the Rename history buffer with ROB-based recovery (Section 3.3.14). The ROB provides a sequential read interface that Rename uses to restore the rename map after a squash.

#### 2.8.1 Walk Protocol

1. **Trigger:** Rename asserts `rob_squash_walk_req` with `rob_squash_walk_start_seqnum` (the squash point).
2. **Walk direction:** From the first entry after the squash point toward the tail (younger/newer entries), at `SquashWidth` entries per cycle. The squash point instruction's rename mapping is kept — only entries with `seqNum > squash_seqnum` are restored. This matches gem5's `Rename::doSquash()` which processes entries with `instSeqNum > squashed_seq_num`.
3. **Per-cycle response:** The ROB returns up to `SquashWidth` entries via the `rob_squash_walk_*` response bus (Section 3.3.4).
4. **Completion:** The ROB asserts `rob_squash_walk_done` when all entries from the first entry after the squash point to the tail have been read.

#### 2.8.2 Walk Iterator

```
walk_ptr[tid] ← (slot_of(squash_walk_start_seqnum) + 1) mod ROBSize  // Start AFTER squash point; squash point entry's mapping is kept. slot_of() uses direct index (Section 2.5).
for each cycle:
    for i in 0 .. SquashWidth-1:
        if walk_ptr[tid] == tail_ptr[tid]:
            rob_squash_walk_done ← 1
            break
        entry ← rob_entry[walk_ptr[tid]]
        rob_squash_walk_valid[i] ← 1
        rob_squash_walk_seqnum[i] ← entry.seqnum
        rob_squash_walk_num_dests[i] ← entry.num_dests
        rob_squash_walk_arch_reg[i] ← entry.flat_dest_reg
        rob_squash_walk_prev_phys_reg[i] ← entry.prev_phys_reg
        rob_squash_walk_new_phys_reg[i] ← entry.phys_dest_reg
        walk_ptr[tid] ← (walk_ptr[tid] + 1) mod ROBSize
```

#### 2.8.3 Rename Map Restoration

For each received walk entry, Rename issues `rmap_set_req(archReg, prevPhysReg)` for each destination register where `phys_dest_reg != prev_phys_reg` (the guard skips misc/zero registers). Simultaneously, the squashed `newPhysReg` values are added to the `freeingInProgress` buffer for delayed reclamation.

> **Critical latency concern:** Without rename map checkpointing, a full ROB walk takes `ceil(num_squashed / SquashWidth)` cycles. For a 256-entry ROB with `SquashWidth=8`, this is 32 cycles. For production designs with `ROBSize > 64`, **rename map checkpointing is mandatory** (Section 5.1, Option 3 hybrid approach). With per-branch checkpointing, only the entries between the checkpoint and the squash point need walking, bounded by `SquashCheckpointInterval` entries.

### 2.9 SMT Partitioning

The ROB supports three sharing policies for SMT, configured by `robPolicy`:

| Policy | `maxEntries[tid]` | Description |
|--------|-------------------|-------------|
| **Dynamic** | `ROBSize` | All threads share the full capacity; first-come-first-served |
| **Partitioned** | `ROBSize / numThreads` | Fixed equal partition per thread |
| **Threshold** | `smtROBThreshold` | Each thread capped at a fixed threshold |

**Free entries calculation:**

```
// Partitioned / Threshold policies:
rob_free_entries[tid] ← maxEntries[tid] - count[tid]

// Dynamic policy (all threads share full capacity):
rob_free_entries[tid] ← ROBSize - sum(count[tid'] for all active tid')
```

For `Dynamic` policy, the per-thread free count equals the global free count because all threads compete for the entire ROB capacity. Note that `maxEntries[tid] = ROBSize` for Dynamic, so the formula `maxEntries[tid] - count[tid]` would over-report free entries by ignoring other threads' occupancy — the global sum formula must be used instead.

**Reset on thread change:** When threads are activated/deactivated, `resetEntries()` recomputes `maxEntries[tid]` based on the active thread count and policy.

### 2.10 Empty Detection

The ROB exposes two distinct empty signals for different purposes:

| Signal | Definition | Used by |
|--------|------------|---------|
| `rob_is_empty[tid]` | `count[tid] == 0` | Rename — structural hazard check for ROB capacity |
| `bc_rob_empty` | `rob_is_empty && checkEmptyROB && !hasStoresToWB && !committedStores` | Commit — `SerializeStall` exit detection |

> **Do not confuse:** `rob_is_empty` is a simple structural check. `bc_rob_empty` is a four-way conjunction that also accounts for in-flight store writebacks. The `emptyROB` signal is asserted only on the cycle when a ROB entry change actually happens (commit or squash) and the ROB is empty at that point — it is not held high indefinitely.

### 2.11 Find Instruction by Sequence Number

Commit may need to locate a specific instruction in the ROB by sequence number (e.g., for store-conditional or interrupt handling). The `rob_find_req` interface supports this:

```
for slot in head_ptr[tid] .. tail_ptr[tid]-1 (modular):
    if rob_entry[slot].seqnum == rob_find_seqnum:
        rob_find_inst ← rob_entry[slot]
        return
rob_find_inst ← invalid
```

In a circular SRAM with monotonic sequence numbers, this can be optimized to a direct index computation (O(1)) as described in Section 2.5.

---

## 3. Interfaces

### 3.1 Rename → ROB (Insert Request)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid` | 1 | Request to insert instruction |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst` | DynInstWidth | Instruction to insert (see Section 4.2 for sub-field breakdown) |
| `rob_insert_set_can_commit` | 1 | Mark instruction as commit-ready at insert time. Required for non-speculative instructions: NOPs, store conditionals, barriers, and general non-speculative ops. |
| `rob_free_entries_req` | 1 | Query free ROB entries (combinational read) |

### 3.2 ROB → Rename (Insert Response)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack` | 1 | Insertion acknowledged |
| `rob_free_entries` | log2(ROBSize+1) | Number of free ROB entries for the queried thread |
| `rob_is_full` | 1 | ROB is full. For Partitioned/Threshold policies: per-thread check (`count[tid] == maxEntries[tid]`). For Dynamic policy: global check (`sum(count[tid'] for all active tid') == ROBSize`). |
| `rob_is_empty` | 1 | ROB is empty for the queried thread. Simple structural check — do not confuse with `bc_rob_empty`. |

### 3.3 Rename → ROB (Squash Recovery Walk Request)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk for squash recovery |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Starting sequence number (squash point) |

### 3.4 ROB → Rename (Squash Recovery Walk Response — `SquashWidth` entries per cycle)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Walk entry is valid (array: one per walk slot) |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | Walk complete — all entries from start to tail processed |

### 3.5 Commit → ROB (Read / Retire / Squash / Find)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_req` | 1 | Retire head instruction |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |
| `rob_find_req` | 1 | Find instruction by seqNum |
| `rob_find_thread` | ThreadIdWidth | Thread ID for find operation |
| `rob_find_seqnum` | SeqNumWidth | Sequence number to find |

### 3.6 ROB → Commit (Response)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction data (see Section 4.1 for field breakdown) |
| `rob_head_ready` | 1 | Head instruction ready to commit |
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty) |
| `rob_retire_ack` | 1 | Retire acknowledged |
| `rob_squash_ack` | 1 | Squash completed |
| `rob_find_inst` | DynInstWidth | Found instruction |
| `rob_can_commit` | 1 | Some head is committable across all threads |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries (per thread) |

### 3.7 WB → ROB (Completion Status Update — up to MaxWidth per cycle)

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | ROB entry to update (sequence number) |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Execution result data |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Fault encountered during execution (0 = no fault) |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Mark instruction as execution-complete (gem5: `setExecuted()`) |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Mark instruction as commit-ready (gem5: `setCanCommit()`) |
| `wb_rob_update_branch_taken[MaxWidth]` | 1 | Actual branch direction (resolved at execute) |
| `wb_rob_update_branch_mispredict[MaxWidth]` | 1 | Branch mispredict detected |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Effective address for load/store |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates this cycle |

---

## 4. ROB Entry Format

The ROB entry is a single physical structure. Fields are written at two distinct times: **Rename insert** (allocation) and **WB→ROB update** (execution completion). Both sections 4.1 and 4.2 describe the same entry from different access perspectives (read vs write).

### 4.1 `rob_head_inst` — Read View (ROB → Commit)

Carried in `rob_to_commit` (Section 3.5). Used by Commit to determine if the head instruction can commit and to update pipeline state.

| Field | Width | Description | Written by |
|-------|-------|-------------|------------|
| `robhi_seqnum` | SeqNumWidth | Sequence number | Rename insert |
| `robhi_tid` | ThreadIdWidth | Thread ID | Rename insert |
| `robhi_pc` | AddrWidth | Instruction PC | Rename insert |
| `robhi_fault` | FaultWidth | Fault status (NoFault if none) | WB→ROB update |
| `robhi_can_commit` | 1 | All results ready, can be committed | WB→ROB update or Rename insert (non-speculative) |
| `robhi_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Rename insert |
| `robhi_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (full `RegId` carrying register class + index) | Rename insert |
| `robhi_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Speculative physical destination regs (committed on retire) | Rename insert |
| `robhi_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical regs (to reclaim on commit, to restore on squash) | Rename insert |
| `robhi_is_store` | 1 | Instruction is a store | Rename insert |
| `robhi_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers | Rename insert |
| `robhi_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices | Rename insert |
| `robhi_dest_misc_reg_val[MaxMiscRegs]` | DataWidth | Dest misc register values | WB→ROB update |

### 4.2 `rob_insert_inst` — Write View (Rename → ROB)

Carried in `rename_to_rob` for ROB entry allocation (Section 3.3). This is the Rename→ROB insert interface — an intentional HW deviation from gem5 where Commit inserts.

| Field | Width | Description |
|-------|-------|-------------|
| `robii_seqnum` | SeqNumWidth | Sequence number |
| `robii_tid` | ThreadIdWidth | Thread ID |
| `robii_pc` | AddrWidth | Instruction PC |
| `robii_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `robii_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (full `RegId` with register class + index; for squash recovery: used with `rmap_set_req` to restore arch→phys mappings) |
| `robii_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers (for commit: identify which phys regs are now committed) |
| `robii_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest (critical for squash recovery: `rmap_set_req(archReg, prevPhysReg)`) |
| `robii_is_store` | 1 | Instruction is a store (for commit store writeback) |
| `robii_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers |
| `robii_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices (for commit `updateMiscRegs()`) |

### 4.3 Field Mapping from gem5 `RenameHistory`

This spec removes the Rename history buffer ([rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) and stores squash-recovery state directly in the ROB entry. The mapping is:

| `RenameHistory` field | ROB entry field | Purpose |
|-----------------------|-----------------|---------|
| `instSeqNum` | `robii_seqnum` | Instruction identification |
| `archReg` | `robii_flat_dest_reg[MaxDestRegs]` | Architectural register for squash recovery: `rmap_set_req(archReg, prevPhysReg)` |
| `newPhysReg` | `robii_phys_dest_reg[MaxDestRegs]` | Physical register allocated by this instruction; used at commit and squash for `freeingInProgress` |
| `prevPhysReg` | `robii_prev_phys_reg[MaxDestRegs]` | Previous physical register; critical for squash recovery and commit-time reclamation |

> **Structural difference:** `RenameHistory` has one entry per **destination register**, while the ROB has one entry per **instruction**. The ROB entry carries arrays (`robii_flat_dest_reg[]`, `robii_phys_dest_reg[]`, `robii_prev_phys_reg[]`) indexed by destination register number within the instruction. The ROB walk processes one instruction per step (with potentially multiple dest regs per step), while the history buffer walk processed one dest reg per step.

> **`RegId` note:** In gem5, `archReg` is of type `RegId` ([rename.hh:314](file:///home/cp/gem5/src/cpu/o3/rename.hh#L314)) which carries both the register class (IntRegClass, FloatRegClass, MiscRegClass, etc.) and the index within that class. A hardware implementation must carry the full register class + index in `robii_flat_dest_reg[]` to correctly dispatch `rmap_set_req` to the per-class rename map.

---

## 5. Timing

### 5.1 Per-Cycle Operations

| Cycle | Operation | Notes |
|-------|-----------|-------|
| N | **Insert** (Rename→ROB) | Up to 1 instruction per thread. Tail pointer advances. |
| N | **Head read** (Commit←ROB) | Combinational read of head entry. `rob_head_inst` valid same cycle. |
| N | **WB update** (WB→ROB) | Up to `MaxWidth` entries updated. Associative lookup by `seqNum`. |
| N | **Free-entry query** (Rename←ROB) | Combinational: `rob_free_entries` per policy (Section 2.9). |
| N | **Retire** (Commit→ROB) | Up to 1 instruction per thread. Head pointer advances, count decrements. |
| N..N+K | **Squash** | `SquashWidth` entries invalidated per cycle. Multi-cycle for large squash ranges. |
| N..N+M | **ROB walk** | `SquashWidth` entries read per cycle. Rename stage stalled until complete. |

### 5.2 Squash Walk Bandwidth

The squash walk and the ROB invalidation share the `SquashWidth` bandwidth parameter. Both operations proceed at `SquashWidth` entries per cycle.

**ROB walk latency (without checkpointing):**

```
walk_cycles = ceil(num_squashed / SquashWidth)
```

For a full 256-entry ROB with `SquashWidth = 8`: `walk_cycles = 32`.

**ROB walk latency (with per-branch checkpointing):**

```
walk_cycles = ceil(SquashCheckpointInterval / SquashWidth)
```

With `SquashCheckpointInterval = 32` and `SquashWidth = 8`: `walk_cycles = 4`.

### 5.3 Critical Paths

| Path | Latency | Notes |
|------|---------|-------|
| Rename → ROB insert → free-entry response | 0 cycles (combinational) | Free-entry query is a subtraction; insert writes are registered |
| Commit → ROB head read → commit decision | 0 cycles (combinational) | Head read is an SRAM read + field decode |
| WB → ROB update → commit eligibility | 1 cycle | WB writes in cycle N; Commit reads updated state in cycle N+1 |
| Squash → ROB invalidation → walk complete | ceil(range / SquashWidth) cycles | Pipeline stalled for entire duration |

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `ROBSize` | int | 128–512 | Total number of ROB entries |
| `MaxWidth` | int | 4–8 | Maximum instructions processed per pipeline stage per cycle |
| `MaxThreads` | int | 1–4 | Maximum number of hardware threads |
| `MaxDestRegs` | int | 2–4 | Maximum destination registers per instruction |
| `SquashWidth` | int | 4–8 | Number of entries invalidated or walked per cycle during squash |
| `SquashCheckpointInterval` | int | per-branch | Number of instructions between rename map checkpoints. Default: per-branch (every predicted branch instruction). Must satisfy: `SquashCheckpointInterval × MaxDestRegs ≤ freeingInProgress_buffer_depth` |
| `robPolicy` | enum | Dynamic | SMT ROB sharing policy: `Dynamic`, `Partitioned`, or `Threshold` |
| `smtROBThreshold` | int | — | Per-thread entry cap when `robPolicy = Threshold` |
| `SeqNumWidth` | int | 48–64 | Sequence number bit width |
| `ThreadIdWidth` | int | log2(MaxThreads) | Thread ID bit width |
| `RegIdWidth` | int | varies | Architectural register ID width (class + index) |
| `PhysRegIdWidth` | int | varies | Physical register ID width |
| `FaultWidth` | int | varies | Fault status encoding width |

---

## 7. gem5 Deviations

This spec intentionally deviates from the gem5 C++ implementation in several ways to produce a hardware-implementation-friendly design. The deviations are all internally consistent and cross-referenced with the top-level spec.

### 7.1 Data Structure: Circular SRAM vs. `std::list`

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Structure | `std::list<DynInstPtr>` per thread ([rob.hh:289](file:///home/cp/gem5/src/cpu/o3/rob.hh#L289)) | Circular SRAM ring buffer per thread |
| Head/Tail | STL iterators (`InstIt`) | Integer indices (`head_ptr`, `tail_ptr`) |
| Insertion | `push_back` ([rob.cc:205](file:///home/cp/gem5/src/cpu/o3/rob.cc#L205)) | SRAM write at `tail_ptr`, advance pointer |
| Retire | `erase(begin)` ([rob.cc:240](file:///home/cp/gem5/src/cpu/o3/rob.cc#L240)) | Advance `head_ptr` (no erase needed; slot is implicitly freed) |
| Squash walk | Linear scan from tail toward head ([rob.cc:330-366](file:///home/cp/gem5/src/cpu/o3/rob.cc#L330-L366)) | Modular decrement of `squash_it` with `SquashWidth`-bounded iterations |
| Area | Unbounded (dynamic allocation) | Fixed (`ROBSize × entry_width` SRAM) |

### 7.2 Direct Rename Insertion vs. Commit Insertion

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Insert caller | Commit stage ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)) | Rename stage |
| Rationale | Historical: Commit reads from `fromRename` queue | Eliminates one cycle of pipeline latency and the indirection through Commit |
| Squash recovery | Uses separate `historyBuffer` in Rename ([rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) | ROB entry carries `prevPhysReg` for squash recovery; history buffer eliminated |

### 7.3 ROB-Based Recovery vs. History Buffer Recovery

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Recovery data source | `historyBuffer[tid]` (separate `std::list<RenameHistory>` in Rename) | ROB entries (`robii_prev_phys_reg` arrays) |
| Walk granularity | One entry per **destination register** | One entry per **instruction** (arrays of dest regs) |
| Walk direction | Newest→oldest (history buffer uses `push_front`) | First entry after squash point→tail (older→newer, natural program order) |
| Area overhead | Separate history buffer SRAM | Additional fields in each ROB entry |

### 7.4 Squash Walk Bandwidth

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Squash rate | Unbounded software loop | `SquashWidth` entries per cycle (configurable) |
| `squashWidth` parameter | Optional (`std::optional<unsigned>` at [rob.hh:295](file:///home/cp/gem5/src/cpu/o3/rob.hh#L295)); negative = unbounded | Mandatory design parameter; 4–8 typical |
| Multi-cycle squash | N/A (single function call) | Explicit per-cycle iteration with `done_squashing` signal |
| Recovery latency | Instantaneous (software) | `ceil(range / SquashWidth)` cycles; checkpointing recommended for `ROBSize > 64` |

### 7.5 Shared `DynInstPtr` vs. Explicit Write Interface

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| WB→ROB communication | Shared `DynInstPtr` pointer; `setExecuted()`/`setCanCommit()` are immediately visible to ROB | Explicit `wb_rob_update_*` signal bus with associative lookup by sequence number |
| Commit reads | Direct pointer dereference of head instruction | `rob_head_inst` bus carrying entry fields |

### 7.6 SMT Policy Implementation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Policy storage | `maxEntries[tid]` array, `robPolicy` enum ([rob.cc:59-95](file:///home/cp/gem5/src/cpu/o3/rob.cc#L59-L95)) | Same three policies; `maxEntries[tid]` gates per-thread allocation |
| Head selection | `updateHead()` scans all threads for lowest seqNum ([rob.cc:386-419](file:///home/cp/gem5/src/cpu/o3/rob.cc#L386-L419)) | Commit selects thread with oldest committable head; ROB exposes `rob_head_valid`/`rob_head_ready` per thread |
| Reset | `resetEntries()` on thread change ([rob.cc:149-163](file:///home/cp/gem5/src/cpu/o3/rob.cc#L149-L163)) | Same; recompute `maxEntries[tid]` on thread activation/deactivation |

---

## 8. Internal State Summary

| State Element | Width | Depth | Port | Description |
|---------------|-------|-------|------|-------------|
| `rob_entry[]` (SRAM) | `ROBEntryWidth` bits | `ROBSize` | 1R/1W (multi-ported as needed) | ROB entry storage (fields from Section 4) |
| `seqnum_tag[]` (optional CAM) | SeqNumWidth | `ROBSize` | 1R (associative) | Sequence number tag array for WB→ROB lookup |
| `head_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread head pointer |
| `tail_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread tail pointer |
| `count[tid]` | log2(ROBSize+1) | MaxThreads | — | Per-thread occupied entry count |
| `maxEntries[tid]` | log2(ROBSize+1) | MaxThreads | — | Per-thread max allocation (SMT policy) |
| `rob_status[tid]` | 2 bits | MaxThreads | — | Per-thread status: Running / Idle / ROBSquashing |
| `done_squashing[tid]` | 1 | MaxThreads | — | Per-thread squash completion flag |
| `squashed_seqnum[tid]` | SeqNumWidth | MaxThreads | — | Per-thread squash target sequence number |
| `squash_it[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread squash walk iterator |
| `walk_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread ROB walk iterator (for squash recovery); initialized to slot after squash point |

**Estimated entry width** (typical configuration):

| Component | Bits |
|-----------|------|
| seqnum | 48 |
| tid | 2 |
| pc | 64 |
| fault | 8 |
| can_commit | 1 |
| num_dests | 2 |
| flat_dest_reg[4] × RegIdWidth | 4 × 16 = 64 |
| phys_dest_reg[4] × PhysRegIdWidth | 4 × 10 = 40 |
| prev_phys_reg[4] × PhysRegIdWidth | 4 × 10 = 40 |
| is_store | 1 |
| num_misc_dests | 2 |
| dest_misc_reg_idx[4] × MiscRegIdxWidth | 4 × 12 = 48 |
| dest_misc_reg_val[4] × DataWidth | 4 × 64 = 256 |
| **Total per entry** | **~636** |

For a 256-entry ROB: ~256 × 636 bits = **~20 KiB** SRAM.

> **Hardware area concern:** The `dest_misc_reg_val[MaxMiscRegs]` field (4 × 64 = 256 bits) accounts for ~40% of the per-entry width. Most instructions have 0 or 1 misc dest regs, making this field largely unused. A hardware optimization is to store misc reg values in a separate smaller SRAM indexed by `(ROB_slot, misc_reg_index)`, or to use a variable-length encoding that only allocates space for the actual number of misc dests (`num_misc_dests`). This could reduce the effective entry width by ~200 bits, saving ~6 KiB for a 256-entry ROB.
