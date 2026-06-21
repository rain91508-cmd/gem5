# ROB Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md), [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/rob.hh`, `src/cpu/o3/rob.cc`

---

## 1. Interfaces and Signals

### 1.1 Rename → ROB: Insert Request (`rename_to_rob`)

Combinational request. Rename asserts the request and the ROB returns an acknowledge in the same cycle. Entry allocation is registered at the next clock edge.

`rob_insert_set_can_commit` and `rob_insert_set_executed` are produced combinationally by IEW and forwarded to Rename (see O3_Control_Spec non-speculative scheduling and NOP bypass paths). `INSERT_FLAG_LATENCY` is 0 for the combinational model used here.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-slot insert request |
| `rob_insert_thread` | ThreadIdWidth | Thread ID for all slots in this request |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instruction payload (Section 2.2). Maps to top-spec `robii_*` bundle |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Set `can_commit` at insert time (NOPs, non-speculative ops) |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Set `is_executed` at insert time (NOPs only; no WB update will arrive for these entries) |

### 1.2 ROB → Rename: Insert Response (`rob_to_rename`)

Combinational response, valid in the same cycle as the request.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-slot acknowledge. De-asserted if the slot is not requested or the ROB is full |
| `rob_free_entries_req` | 1 | Free-entry query request (may be tied to `rob_insert_req_valid` OR reduction) |
| `rob_free_entries` | log2(ROBSize+1) | Free entries for `rob_insert_thread` (per SMT policy, Section 2.3) |
| `rob_is_full[MaxThreads]` | MaxThreads | Per-thread ROB full flag; returned bit is `rob_is_full[rob_insert_thread]` |
| `rob_is_empty[MaxThreads]` | MaxThreads | Per-thread ROB empty flag; returned bit is `rob_is_empty[rob_insert_thread]` |

### 1.3 Rename → ROB: Squash Recovery Walk Request

One-cycle pulse. Initiated when Rename begins restoring the rename map after a squash.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Walk request pulse |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Squash-point sequence number. Walk begins at the first entry with `seqnum > start_seqnum` |

### 1.4 ROB → Rename: Squash Recovery Walk Response

Streaming multi-cycle response. Rename is stalled during recovery and must accept every beat.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Per-entry valid in the current beat |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Entry sequence number |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | Architectural destination register IDs |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Previous physical register (rename-map restore target) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Allocated physical register (to be freed after squash) |
| `rob_squash_walk_done` | 1 | Asserted in the same cycle as the last valid beat |
| `rob_squash_walk_abort` | 1 | One-cycle pulse when a new squash supersedes the active walk. Rename discards partial data |

### 1.5 Commit → ROB: Read / Retire / Squash / Find / Clear CanCommit

Commit issues read/retire/clear as combinational operations; squash is a one-cycle pulse that starts a multi-cycle walk.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read the head entry of `rob_read_head_thread` |
| `rob_read_head_thread` | ThreadIdWidth | Thread for head read/free-entry query |
| `rob_retire_req` | 1 | Retire up to `rob_retire_count` head instructions |
| `rob_retire_thread` | ThreadIdWidth | Thread to retire |
| `rob_retire_count` | log2(commitWidth+1) | Maximum instructions Commit intends to retire this cycle |
| `rob_squash_req` | 1 | Squash request pulse |
| `rob_squash_seqnum` | SeqNumWidth | Squash all entries younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread to squash |
| `rob_find_req` | 1 | Find instruction by sequence number |
| `rob_find_thread` | ThreadIdWidth | Thread to search |
| `rob_find_seqnum` | SeqNumWidth | Target sequence number |
| `rob_clear_can_commit_req` | 1 | Clear `can_commit` on the head entry (non-speculative scheduling) |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Thread whose head entry is targeted |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | Sequence number of the head entry being cleared; used for debug / consistency checks |

### 1.6 ROB → Commit: Response

Head read and find responses are combinational. Retire and squash acknowledgements are asserted in the request cycle (squash completion is multi-cycle, see Section 3.5).

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction payload (Section 2.2). Maps to top-spec `robhi_*` bundle, including `robhi_status` |
| `rob_head_valid` | 1 | Head exists (`count[tid] > 0`) |
| `rob_head_ready` | 1 | Head is commit-eligible (`can_commit == 1`) |
| `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | Per-thread head-exists signals |
| `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | Per-thread head-ready signals |
| `rob_can_commit` | 1 | OR-reduction of `rob_head_ready_per_thread`; quick check for Commit |
| `rob_retire_ack` | 1 | Retire request accepted |
| `rob_retire_count_actual` | log2(commitWidth+1) | Number of instructions actually retired |
| `rob_squash_done[MaxThreads]` | MaxThreads | Per-thread squash walk completed |
| `rob_find_inst` | DynInstWidth | Found instruction; invalid if not found |
| `rob_free_entries[MaxThreads]` | log2(ROBSize+1) × MaxThreads | Per-thread free entries |
| `rob_is_empty[MaxThreads]` | MaxThreads | Per-thread structural empty |
| `rob_entries_changed[MaxThreads]` | MaxThreads | One-cycle pulse when `count[tid]` changes (insert or retire); drives `bc_used_rob` |
| `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | Per-thread sequence number of the most recently inserted instruction; replaces Commit's internal `youngestSeqNum` |

### 1.7 WB → ROB: Completion Status Update

Combinational update bus. The ROB stores completion flags, fault, and misc-register values. Branch direction/mispredict and `dest_reg`/`result`/`effective_addr` are pass-through to IEW, Commit, IQ, Scoreboard, PhysRegFile, and LSQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction update valid |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates on the bus this cycle |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth × MaxWidth | Target instruction sequence number |
| `wb_rob_update_set_completed[MaxWidth]` | MaxWidth | Set `is_executed = 1` and `can_commit = 1` |
| `wb_rob_update_set_can_commit[MaxWidth]` | MaxWidth | Set `can_commit = 1` |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth × MaxWidth | Execution fault (0 = no fault); stored in entry |
| `wb_rob_update_branch_taken[MaxWidth]` | MaxWidth | Resolved branch direction; pass-through to IEW/Commit, not stored |
| `wb_rob_update_branch_mispredict[MaxWidth]` | MaxWidth | Branch mispredict flag; pass-through to IEW/Commit, not stored |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` | DataWidth × MaxWidth × MaxMiscRegs | Misc-register destination values; stored in entry |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth × MaxWidth × MaxDestRegs | Destination physical registers; pass-through |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | DataWidth × MaxWidth × MaxDestRegs | Execution result data; pass-through to PhysRegFile |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth × MaxWidth | Load/store effective address; pass-through to LSQ |

---

## 2. Internal Data Structures

### 2.1 Per-Thread Circular SRAM Ring Buffer

Each thread owns a logical ring buffer in the shared ROB SRAM. Pointers and counts are per-thread; the SRAM array is shared and indexed according to the SMT policy (Section 2.3).

| Variable | Type | Description |
|----------|------|-------------|
| `head_ptr[tid]` | log2(ROBSize) | Oldest valid entry |
| `tail_ptr[tid]` | log2(ROBSize) | Next free slot |
| `count[tid]` | log2(ROBSize+1) | Number of valid entries for this thread |
| `maxEntries[tid]` | log2(ROBSize+1) | Per-thread capacity cap (SMT policy) |
| `youngest_seqnum[tid]` | SeqNumWidth | Sequence number of the most recently inserted instruction |
| `rob_status[tid]` | 2-bit enum | `Idle`, `Running`, `ROBSquashing` |
| `done_squashing[tid]` | 1 | Squash walk complete flag |
| `squashed_seqnum[tid]` | SeqNumWidth | Squash target sequence number |
| `squash_it[tid]` | log2(ROBSize) | Squash invalidation iterator; initialized to `(tail_ptr - 1) mod ROBSize` |
| `walk_ptr[tid]` | log2(ROBSize) | Recovery walk iterator; initialized to `(tail_ptr - 1) mod ROBSize` (youngest entry) |

**SMT addressing.** Each thread stores its entries in a logically contiguous ring. The physical SRAM index for a thread pointer `ptr` is:

```
// Partitioned / Threshold: fixed per-thread slice
base[tid]  = tid * partitionSize     // partitionSize = ceil(ROBSize / numThreads)
index(ptr) = (base[tid] + ptr) mod ROBSize

// Dynamic: logical pointer roams the full ROB address space
base[tid]  = 0
index(ptr) = ptr mod ROBSize
```

Under `Dynamic`, per-thread pointers may alias in address space; correctness is ensured by the global occupancy check (`sum(count[tid']) <= ROBSize`). A real RTL implementation may instead use per-thread SRAM banks with dynamic quota tracking; the CL model captures the capacity and ordering semantics with the logical indexing above.

**Full/empty conditions:**

| Condition | Expression |
|-----------|------------|
| Empty | `count[tid] == 0` |
| Full (Partitioned/Threshold) | `count[tid] == maxEntries[tid]` |
| Full (Dynamic) | `sum(count[tid']) == ROBSize` |

When `head_ptr[tid] == tail_ptr[tid]`, `count[tid]` disambiguates empty vs. full.

### 2.2 ROB Entry Format

A single physical entry layout. Fields written by Rename are stable from allocation; fields written by WB update when execution completes.

| Field | Width | Written by | Purpose |
|-------|-------|------------|---------|
| `seqnum` | SeqNumWidth | Rename | Instruction identifier; lookup key for WB/find/clear |
| `tid` | ThreadIdWidth | Rename | Thread ownership |
| `pc` | AddrWidth | Rename | Instruction PC |
| `is_squashed` | 1 | Rename / Squash | Mirrors top-level `isSquashed`. Set by squash invalidation walk |
| `is_executed` | 1 | Rename / WB | Mirrors top-level `isExecuted`. Execution complete |
| `can_commit` | 1 | Rename / WB / Commit clear | Mirrors top-level `canCommit`. Commit-eligibility gate |
| `status` | 2 | derived | Encoded entry state exported as `robhi_status`: `InROB` (0) if `!is_squashed && !can_commit`, `CanCommit` (1) if `!is_squashed && can_commit`, `Squashed` (2) if `is_squashed` |
| `fault` | FaultWidth | WB | Execution fault (0 = none) |
| `num_dests` | log2(MaxDestRegs+1) | Rename | Number of destination registers |
| `flat_dest_reg[MaxDestRegs]` | RegIdWidth | Rename | Architectural destination register IDs |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Rename | Speculative physical destination registers |
| `prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Rename | Previous physical mappings |
| `is_store` | 1 | Rename | Store flag for commit store writeback |
| `serialize_after` | 1 | Rename | Set if instruction has `SerializeAfter` semantics; Commit uses this for `bc_serialize_after_active` |
| `num_misc_dests` | log2(MaxMiscRegs+1) | Rename | Number of misc-destination registers |
| `dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Rename | Misc-register destination indices |
| `dest_misc_reg_val[MaxMiscRegs]` | DataWidth | WB | Misc-register destination values |

### 2.3 SMT Sharing Policies

`robPolicy` selects how total capacity is divided among threads.

| Policy | `maxEntries[tid]` | Free-entry formula |
|--------|-------------------|--------------------|
| `Dynamic` | `ROBSize` | `ROBSize - sum(count[tid'])` |
| `Partitioned` | `ROBSize / numThreads` | `maxEntries[tid] - count[tid]` |
| `Threshold` | `smtROBThreshold` | `maxEntries[tid] - count[tid]` |

Under `Dynamic`, inserts from multiple threads in the same cycle are arbitrated round-robin; an empty thread requesting insertion takes priority over non-empty threads to prevent starvation.

---

## 3. Functionalities

### 3.1 Insert (Rename)

For each requested slot `i` where `rob_insert_req_valid[i]` is asserted:

```
inserted_any = 0
full = (count[tid] == maxEntries[tid]) or
       (robPolicy == Dynamic and sum(count[tid']) == ROBSize)
for i where rob_insert_req_valid[i]:
    if full:
        rob_insert_ack[i] = 0
    else:
        slot = tail_ptr[tid]
        rob_entry[slot] = rob_insert_inst[i]
        rob_entry[slot].is_squashed  = 0
        rob_entry[slot].is_executed  = rob_insert_set_executed[i]
        rob_entry[slot].can_commit   = rob_insert_set_can_commit[i]
        youngest_seqnum[tid] = rob_insert_inst[i].seqnum
        tail_ptr[tid] = (tail_ptr[tid] + 1) mod ROBSize
        count[tid]   = count[tid] + 1
        rob_insert_ack[i] = 1
        inserted_any = 1
        full = (count[tid] == maxEntries[tid]) or
               (robPolicy == Dynamic and sum(count[tid']) == ROBSize)
rob_entries_changed[tid] = inserted_any
```

State updates are registered. The acknowledge is combinational based on the pre-update count.

### 3.2 Head Read and Retire (Commit)

**Head read:**

```
entry = rob_entry[head_ptr[tid]]
rob_head_inst   = entry
rob_head_valid  = (count[tid] > 0)
rob_head_ready  = entry.can_commit
```

**Retire:**

```
retired = 0
limit   = min(rob_retire_count, commitWidth)
while retired < limit and count[tid] > 0 and rob_entry[head_ptr[tid]].can_commit:
    if rob_entry[head_ptr[tid]].is_squashed:
        // drain without architectural effect
    else:
        // normal commit: Commit updates RenameMap/FreeList using head fields
    head_ptr[tid] = (head_ptr[tid] + 1) mod ROBSize
    count[tid]   = count[tid] - 1
    retired      = retired + 1
rob_retire_count_actual = retired
rob_retire_ack          = 1
rob_entries_changed[tid] = (retired > 0)
```

### 3.3 WB Update

For each valid update `i` (where `i < wb_rob_update_size`), locate the entry by `wb_rob_update_seqnum[i]` (direct index computation or CAM lookup; `WB_ROB_LOOKUP_LATENCY` is 0 here) and write:

```
if wb_rob_update_set_completed[i]:
    entry.is_executed = 1
    entry.can_commit  = 1
if wb_rob_update_set_can_commit[i]:
    entry.can_commit = 1
entry.fault = wb_rob_update_fault[i]
entry.dest_misc_reg_val[] = wb_rob_update_misc_reg_val[i]
```

Branch direction/mispredict and result data are pass-through and not written into the entry. `status` is derived from `is_squashed`/`can_commit` and exported with `rob_head_inst`. If the target entry already has `is_squashed == 1`, the update is discarded.

### 3.4 Clear CanCommit (Non-Speculative Scheduling)

When Commit schedules a non-speculative instruction at the head for execution:

```
entry = rob_entry[head_ptr[tid]]   // clear always targets the head
entry.can_commit = 0
```

The subsequent WB update re-asserts `can_commit` when execution completes.

### 3.5 Squash

**Initiation:**

```
if count[tid] == 0:
    rob_squash_done[tid] = 1          // empty-ROB fast path
else:
    rob_status[tid]      = ROBSquashing
    done_squashing[tid]  = 0
    squashed_seqnum[tid] = rob_squash_seqnum
    squash_it[tid]       = (tail_ptr[tid] - 1) mod ROBSize
```

**Per-cycle invalidation walk:**

```
for i in 0 .. SquashWidth-1:
    if rob_entry[squash_it[tid]].seqnum <= squashed_seqnum[tid]:
        done_squashing[tid] = 1
        break
    rob_entry[squash_it[tid]].is_squashed = 1
    rob_entry[squash_it[tid]].can_commit  = 1
    if squash_it[tid] == head_ptr[tid]:
        done_squashing[tid] = 1
        break
    squash_it[tid] = (squash_it[tid] - 1) mod ROBSize
```

**Completion:**

```
if done_squashing[tid]:
    rob_status[tid]      = Running
    rob_squash_done[tid] = 1
```

Squashed entries remain in the ROB and drain through normal retirement (Section 3.2). The invalidation walk only modifies `is_squashed` and `can_commit` (`status` is derived from these); register-mapping fields are preserved for the concurrent recovery walk (Section 3.6). `head_ptr[tid]`, `tail_ptr[tid]`, and `count[tid]` are not changed during squash.

> **Note on gem5 block spec variant:** The gem5 block spec updates `tail_ptr[tid]` and decrements `count[tid]` by the number of squashed entries in the same cycle that `done_squashing[tid]` is asserted, while still draining the squashed slots through retire. That encoding is a valid hardware optimization but is not used here; the CL model keeps `tail_ptr`/`count` unchanged until retire, matching `src/cpu/o3/rob.cc`.

### 3.6 Squash Recovery Walk (Rename)

The walk returns squashed entries from **youngest to oldest** so that Rename restores the rename map by applying `setEntry(archReg, prevPhysReg)` in the order received. If an architectural register is written multiple times in the squashed region, the youngest mapping must be restored last.

**Initiation:**

```
walk_ptr[tid] = (tail_ptr[tid] - 1) mod ROBSize
```

`slot_of(seqnum)` uses the same seqnum-to-slot lookup as WB updates.

**Per-cycle streaming response:**

```
for i in 0 .. SquashWidth-1:
    if rob_entry[walk_ptr[tid]].seqnum <= rob_squash_walk_start_seqnum:
        rob_squash_walk_done = 1
        break
    entry = rob_entry[walk_ptr[tid]]
    rob_squash_walk_valid[i]        = 1
    rob_squash_walk_seqnum[i]       = entry.seqnum
    rob_squash_walk_num_dests[i]    = entry.num_dests
    rob_squash_walk_arch_reg[i]     = entry.flat_dest_reg
    rob_squash_walk_prev_phys_reg[i]= entry.prev_phys_reg
    rob_squash_walk_new_phys_reg[i] = entry.phys_dest_reg
    walk_ptr[tid] = (walk_ptr[tid] - 1) mod ROBSize
```

`rob_squash_walk_done` is asserted in the same cycle as the last valid beat (the oldest squashed entry). If a new squash request arrives while a walk is active, `rob_squash_walk_abort` pulses for one cycle and the walk restarts from the new tail.

> **Note on walk direction:** This spec walks youngest-to-oldest, matching `Rename::doSquash()` in gem5. The gem5 block spec instead describes an older→newer walk; both directions are functionally equivalent because no agent reads the rename map during recovery, so the final map state is the same.

### 3.7 Find by Sequence Number

```
for slot in head_ptr[tid] .. tail_ptr[tid]-1 (modular):
    if rob_entry[slot].seqnum == rob_find_seqnum:
        rob_find_inst = rob_entry[slot]
        return
rob_find_inst = invalid
```

Use the same seqnum-to-slot lookup hardware as WB updates.

### 3.8 Free-Entry Query

`rob_free_entries[MaxThreads]` is computed per-thread combinationally per the policy table in Section 2.3. The scalar `rob_free_entries` returned to Rename is `rob_free_entries[rob_insert_thread]`. `rob_is_full[MaxThreads]` is true per the `Full` conditions in Section 2.1; the returned bit is `rob_is_full[rob_insert_thread]`. `rob_is_empty[MaxThreads]` is true when `count[tid] == 0`; the returned bit is `rob_is_empty[rob_insert_thread]`.

---

## 4. Timing

### 4.1 Per-Cycle Operations

| Operation | Latency | Notes |
|-----------|---------|-------|
| Insert request → ack | 0 cycles (combinational) | State update registered at the next edge |
| Free-entry query | 0 cycles (combinational) | Based on current `count`/`maxEntries` |
| Head read | 0 cycles (combinational) | `rob_head_inst` valid same cycle as `rob_read_head_req` |
| Retire | 0 cycles (combinational ack) | Pointer/count updates registered |
| WB update → commit eligibility | 0 cycles (same-cycle) | Requires two-phase SRAM schedule: WB writes in first half-cycle, Commit reads in second half-cycle |
| Squash invalidation | `ceil(num_squashed / SquashWidth)` cycles | Rename and Fetch are stalled while `rob_status == ROBSquashing` |
| Recovery walk | `ceil(num_squashed / SquashWidth)` cycles | Streaming response, done asserted with last beat |
| Find by seqnum | 0 cycles (direct index/CAM) or 1 cycle (SRAM index array) | Share lookup with WB update |

### 4.2 Two-Phase SRAM Schedule (Recommended)

| Phase | Operations |
|-------|------------|
| First half-cycle (write) | Insert, retire pointer/count update, WB update, clear canCommit, squash invalidation |
| Second half-cycle (read)  | Head read, recovery walk |

Write priority on conflicting entries: squash invalidation > WB update > clear canCommit > insert.

---

## 5. Major Data Flows

### 5.1 Normal Operation

```
Rename → rob_insert_* → ROB (tail allocation)
                           ↓
                    WB → wb_rob_update_* (mark complete)
                           ↓
Commit ← rob_head_* ← ROB (head read)
                           ↓
Commit → rob_retire_* → ROB (head advance)
                           ↓
Commit updates RenameMap/FreeList from retired head fields
```

### 5.2 Squash Recovery

```
Commit → rob_squash_* → ROB (invalidate younger entries)
                           ↓
Rename → rob_squash_walk_* → ROB (stream mapping fields)
                           ↓
Rename restores RenameMap (prev_phys_reg)
Rename pushes new_phys_reg to freeingInProgress
                           ↓
Commit drains squashed entries at ROB head
Commit moves freeingInProgress registers to FreeList when squash completes
```

### 5.3 Non-Speculative Instruction Scheduling

```
Commit reads head → non-speculative & not executed
Commit → rob_clear_can_commit_* → ROB clears can_commit
                           ↓
IEW executes instruction
WB → wb_rob_update_* → ROB sets executed/can_commit
                           ↓
Commit retries retirement
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread ROB FSM

| State | Encoding | Description |
|-------|----------|-------------|
| `Idle` | 0 | Thread inactive or empty; transitions to `Running` on first insert |
| `Running` | 1 | Normal operation |
| `ROBSquashing` | 2 | Squash invalidation walk in progress |

### 6.2 State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Idle` | Insert request for active thread | `Running` | Allocate entry |
| `Running` | Insert request | `Running` | Allocate entry |
| `Running` | Retire request | `Running` | Advance head |
| `Running` | WB update | `Running` | Mark entry complete |
| `Running` | `rob_squash_req` and `count[tid] > 0` | `ROBSquashing` | Start squash walk |
| `Running` | `rob_squash_req` and `count[tid] == 0` | `Running` | Assert `rob_squash_done[tid]` immediately |
| `ROBSquashing` | `done_squashing[tid]` | `Running` | Assert `rob_squash_done[tid]` |
| `ROBSquashing` | New `rob_squash_req` | `ROBSquashing` | Restart squash iterator and recovery walk |
| `Running` | Thread deactivated or reset | `Idle` | Reset per-thread pointers and counts |
| `Idle` | Thread deactivated or reset | `Idle` | No action |

### 6.3 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `head_ptr[tid]` | 0 |
| `tail_ptr[tid]` | 0 |
| `count[tid]` | 0 |
| `maxEntries[tid]` | per `robPolicy` |
| `rob_status[tid]` | `Idle` |
| `done_squashing[tid]` | 1 |
| `squashed_seqnum[tid]` | 0 |
| `youngest_seqnum[tid]` | 0 |

SRAM contents need not be zeroed; pointer/count bounds prevent reading stale data.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ROBSize` | 128–512 | Total ROB entries |
| `MaxWidth` | 4–8 | Max instructions per pipeline stage per cycle |
| `InsertWidth` | min(MaxWidth, RenameWidth) | Max instructions inserted per cycle per thread |
| `commitWidth` | 4–8 | Max instructions retired per cycle per thread |
| `SquashWidth` | 4–8 | Entries invalidated or walked per cycle during squash |
| `MaxThreads` | 1–4 | Hardware threads |
| `MaxDestRegs` | 2–4 | Max destination registers per instruction |
| `MaxMiscRegs` | 0–4 | Max misc-register destinations per instruction |
| `robPolicy` | Dynamic | SMT sharing policy: `Dynamic`, `Partitioned`, `Threshold` |
| `smtROBThreshold` | — | Per-thread cap for `Threshold` policy |
| `partitionSize` | `ceil(ROBSize / MaxThreads)` | Fixed slice size per thread for `Partitioned` / `Threshold` addressing |
| `INSERT_FLAG_LATENCY` | 0 | Cycles from IEW producing insert flags to Rename using them. 0 for this combinational CL model |
| `WB_ROB_LOOKUP_LATENCY` | 0 | Cycles from WB update to ROB entry modification. 0 for this combinational CL model |
| `WALK_DEST_SERIALIZATION` | 1 | Destination registers streamed per recovery-walk beat; 1 keeps the Rename restore order unambiguous |
| `SeqNumWidth` | 48–64 | Sequence number width |
| `ThreadIdWidth` | log2(MaxThreads) | Thread ID width |
| `RegIdWidth` | ISA-dependent | Architectural register ID width (class + index) |
| `PhysRegIdWidth` | ISA-dependent | Physical register ID width |
| `MiscRegIdxWidth` | ISA-dependent | Misc-register index width |
| `FaultWidth` | 8–16 | Fault encoding width |
| `DataWidth` | 64 | Register data width |
| `AddrWidth` | 64 | PC/address width |
