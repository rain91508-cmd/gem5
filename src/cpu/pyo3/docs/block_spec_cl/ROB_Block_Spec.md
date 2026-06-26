# ROB Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md), [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md)
> **Implementation:** `pymtl3/o3/rob_cl.py` (Pure Pending-Process Pattern, 1-cycle WB→commit latency per ADR 0004)

---

## 1. Interfaces and Signals

### 1.1 Rename → ROB: Insert Request (`rename_to_rob`)

Combinational request. Rename asserts the request and the ROB returns an acknowledge in the same cycle. Entry allocation is registered at the next clock edge (Pure Pending-Process Pattern — insert takes effect in cycle N+1).

`rob_insert_set_can_commit` and `rob_insert_set_executed` are produced combinationally by IEW and forwarded to Rename. `INSERT_FLAG_LATENCY` is 0 for the combinational model used here.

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

**Per-thread-vector convention.** `rob_is_full[MaxThreads]`, `rob_is_empty[MaxThreads]`, and `rob_free_entries[MaxThreads]` (Section 1.6) are per-thread vectors consumed by Commit (which performs SMT thread selection). The scalar `rob_is_full` / `rob_is_empty` / `rob_free_entries` observed by Rename (Rename_Block_Spec §1.6) is the projected bit `rob_is_full[rob_insert_thread]` / etc., following the same convention as the scalar `rob_free_entries` (Section 3.8). Rename's scalar declaration is a projection, not a divergence.

### 1.3 Rename → ROB: Squash Recovery Walk Request

One-cycle pulse. Initiated when Rename begins restoring the rename map after a squash.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Walk request pulse |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Squash-point sequence number. Walk begins at the first entry with `seqnum > start_seqnum` |

### 1.4 ROB → Rename: Squash Recovery Walk Response

Streaming multi-cycle response. Rename is stalled during recovery and must accept every beat unless `cmt_fip_full` is asserted (ADR 0002: small FIP FIFO + back-pressure). When `cmt_fip_full` is asserted, the ROB walk FSM holds `walk_ptr` and `rob_squash_walk_valid[]` stable across the stall cycle.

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
| `rob_squash_seqnum` | SeqNumWidth | Squash all entries younger than this. Commit drives the appropriate seqnum value depending on the source (see Section 3.5.1) |
| `rob_squash_thread` | ThreadIdWidth | Thread to squash |
| `rob_find_req` | 1 | Find instruction by sequence number |
| `rob_find_thread` | ThreadIdWidth | Thread to search |
| `rob_find_seqnum` | SeqNumWidth | Target sequence number |
| `rob_clear_can_commit_req` | 1 | Clear `can_commit` on the head entry (non-speculative scheduling) |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Thread whose head entry is targeted |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | Sequence number of the head entry being cleared; used for debug / consistency checks |
| `bc_thread_exiting[MaxThreads]` | MaxThreads | Commit-driven per-thread "thread is exiting" flag. When asserted, the squash invalidation walk overrides per-cycle walk count to `count[tid]` (Section 3.5) |

**Squash-source agnostic.** All squash types (branch mispredict, memory violation, fault/trap, TC-write, `SquashAfter`) arrive via the same `rob_squash_req` interface. The ROB does not distinguish between squash sources — it only processes `rob_squash_seqnum` and `rob_squash_thread`. Commit drives the appropriate seqnum value depending on the source.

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
| `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | Per-thread sequence number of the most recently inserted (or squash-updated) instruction; replaces Commit's internal `youngestSeqNum`. Updated on insert (Section 3.1) and on `rob_squash_req` (Section 3.5.1). ROB owns this state (ADR 0001) |

**`rob_is_empty` vs `bc_rob_empty`.** `rob_is_empty[tid]` (structural, `count[tid] == 0`) is distinct from `bc_rob_empty` (Commit's four-way conjunction including store-WB completion and `committedStores` — see Commit_Block_Spec.md §3.6). The ROB only exposes the structural signal; the store-aware empty is a Commit derivation.

**`bc_rob_squashing` derivation.** Commit translates `rob_status[tid] == ROBSquashing` (or `!rob_squash_done[tid]`) into the backward-bus `bc_rename_rob_squashing[tid]` and `bc_iew_rob_squashing[tid]` signals (see O3_Control_Spec.md §1.6 and Commit_Block_Spec.md §1.6). The ROB does not drive `bc_*` signals directly.

**Naming note.** The gem5 block spec uses `rob_squash_ack` (1-bit). This spec uses `rob_squash_done[MaxThreads]` (per-thread vector) to match O3_Control_Spec.md §2.4 and Commit_Block_Spec.md §1.2; the two are semantically equivalent (per-thread squash completion).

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
| `youngest_seqnum[tid]` | SeqNumWidth | Sequence number of the most recently inserted (or squash-updated) instruction |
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

Under `Dynamic`, per-thread pointers may alias in address space; correctness is ensured by the global occupancy check (`sum(count[tid']) <= ROBSize`).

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

**Round-robin pointer rotation.** Under `Dynamic` policy, the round-robin priority pointer must rotate *every cycle*, not only on insert cycles. Rotating only on insert cycles allows a thread that is consistently blocked (e.g., waiting for a squash to complete) to be starved by another thread that always inserts when the pointer happens to favor it. Unconditional rotation gives each thread a fair turn at the highest priority over a `numThreads`-cycle window, even during cycles when no inserts are possible. (CONTEXT.md item 1: this arbitration is not implemented in the current CL model; masked by `MaxThreads = 1`.)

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
        youngest_seqnum[tid] = rob_insert_inst[i].seqnum   // insert-time update (Scenario 1, §3.5.1)
        tail_ptr[tid] = (tail_ptr[tid] + 1) mod ROBSize
        count[tid]   = count[tid] + 1
        rob_insert_ack[i] = 1
        inserted_any = 1
        full = (count[tid] == maxEntries[tid]) or
               (robPolicy == Dynamic and sum(count[tid']) == ROBSize)
rob_entries_changed[tid] = inserted_any
```

State updates are registered (Pure Pending-Process Pattern: 1-cycle latency). The acknowledge is combinational based on the pre-update count. The `youngest_seqnum[tid]` insert-time update is overridden by the Commit-driven squash update of Section 3.5.1 when both fire in the same cycle.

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

Per ADR 0004, WB updates applied in `@update_ff` (cycle N) are visible to Commit reads in cycle N+1 — i.e. WB→commit eligibility latency is 1 cycle (Pure Pending-Process Pattern). See Section 4.1.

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
num_insts_to_squash = SquashWidth
if bc_thread_exiting[tid]:                      // thread-exiting override
    num_insts_to_squash = count[tid]             // squash all remaining in one cycle
for i in 0 .. num_insts_to_squash-1:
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

**Thread-exiting override.** When `bc_thread_exiting[tid]` is asserted (Commit-driven input, Section 1.5), the per-cycle walk count is overridden to `count[tid]` — all remaining live entries are squashed in a single cycle, bypassing `SquashWidth` (matches `rob.cc:325-328`: `if (cpu->isThreadExiting(tid)) numInstsToSquash = numEntries;`). The override applies only to the squash invalidation walk, not to the recovery walk (Rename still consumes at `SquashWidth`).

### 3.5.1 `youngest_seqnum` Update on Squash (ADR 0001)

When `rob_squash_req` is asserted, the ROB overrides the insert-time update of `youngest_seqnum[tid]` with the value Commit drives on `rob_squash_seqnum`. The dual-writer arbitration rule is: **Commit's squash-time update takes priority over the ROB's insert-time update in the same cycle.** Since `rob_squash_req` stalls Rename (via `bc_rob_squashing`), no insert occurs during active squash processing, so the dual-writer conflict window is the single cycle when squash is initiated while an insert is also in flight; in that cycle the squash update wins because the inserted instruction will be squashed anyway.

**Update scenarios:**

| # | Scenario | Trigger | Value written | Priority |
|---|----------|---------|---------------|----------|
| 1 | ROB insert | `rob_insert_req_valid` | `rob_insert_inst[i].seqnum` | Lowest |
| 2 | IEW squash | `rob_squash_req` (IEW-initiated) | `rob_squash_seqnum` (squash-causing inst's seqnum) | Highest |
| 3 | `squashAll` | `rob_squash_req` (thread exit/reset) | `lastCommitedSeqNum[tid]` (driven by Commit on `rob_squash_seqnum`) | Highest |

Scenarios 2 and 3 both arrive via `rob_squash_req`; Commit drives the appropriate seqnum on `rob_squash_seqnum` for each case. The invariant `squashedSeqNum <= youngestSeqNum` (gem5 `commit.cc:788`) must hold after every update. (ADR 0001 — ROB owns `youngest_seqnum`.)

### 3.6 Squash Recovery Walk (Rename)

The walk returns squashed entries from **youngest to oldest** so that Rename restores the rename map by applying `setEntry(archReg, prevPhysReg)` in the order received. If an architectural register is written multiple times in the squashed region, the youngest mapping must be restored last.

**Seqnum monotonicity precondition.** The walk's `seqnum <= start_seqnum` termination test relies on sequence numbers being strictly monotonic within each thread's live ROB range. This holds because seqnums are assigned at fetch in program order and the ROB preserves program order per thread. After a squash, the surviving range `[head_ptr .. tail_ptr-1]` remains monotonic because the squash removes a suffix (youngest entries) and preserves the prefix.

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

`rob_squash_walk_done` is asserted in the same cycle as the last valid beat (the oldest squashed entry).

**Abort generation.** The ROB asserts `rob_squash_walk_abort` for one cycle when `rob_squash_req && walk_in_progress[tid]` (a new squash arrives while a recovery walk is active). In the abort cycle:
- `rob_squash_walk_done` is driven to 0 (de-asserted).
- `rob_squash_walk_valid[]` is driven to 0 (no walk data is valid in the abort cycle).
- `walk_ptr[tid]` is re-initialized to `(tail_ptr[tid] - 1) mod ROBSize` using the *new* `tail_ptr` (which has not been modified by the just-started invalidation walk — see Section 3.5).

The new walk begins in the cycle following the abort. Rename must discard any partially-processed walk data upon observing `rob_squash_walk_abort`.

**Same-direction walk correctness.** Both the squash invalidation walk (Section 3.5) and the recovery walk (Section 3.6) proceed youngest→oldest (same direction). Both walks may target the same entry in the same cycle. Correctness relies on two independent properties:
(i) **Field preservation** — the invalidation walk only modifies `is_squashed` and `can_commit`; the register-mapping fields (`prev_phys_reg`, `phys_dest_reg`, `flat_dest_reg`) read by the recovery walk are never overwritten.
(ii) **Half-cycle schedule** — invalidation writes occur in the first half-cycle (write port 3), recovery reads occur in the second half-cycle (read port 2) (Section 4.2). The recovery walk therefore reads the *post-invalidation* `is_squashed`/`can_commit` and the *unmodified* register-mapping fields in the same cycle the entry is invalidated. The combination is safe because the recovery walk only consumes the register-mapping fields, not the invalidated flags.

### 3.7 Find by Sequence Number

```
for slot in head_ptr[tid] .. tail_ptr[tid]-1 (modular):
    if rob_entry[slot].seqnum == rob_find_seqnum:
        rob_find_inst = rob_entry[slot]
        return
rob_find_inst = invalid
```

Use the same seqnum-to-slot lookup hardware as WB updates. `rob_find_inst` is combinational (0-cycle CAM latency).

### 3.8 Free-Entry Query

`rob_free_entries[MaxThreads]` is computed per-thread combinationally per the policy table in Section 2.3. The scalar `rob_free_entries` returned to Rename is `rob_free_entries[rob_insert_thread]`. `rob_is_full[MaxThreads]` is true per the `Full` conditions in Section 2.1; the returned bit is `rob_is_full[rob_insert_thread]`. `rob_is_empty[MaxThreads]` is true when `count[tid] == 0`; the returned bit is `rob_is_empty[rob_insert_thread]`.

---

## 4. Timing

### 4.1 Per-Cycle Operations

| Operation | Latency | Notes |
|-----------|---------|-------|
| Insert request → ack | 0 cycles (combinational) | State update registered at the next edge (Pure Pending-Process Pattern) |
| Free-entry query | 0 cycles (combinational) | Based on current `count`/`maxEntries` |
| Head read | 0 cycles (combinational) | `rob_head_inst` valid same cycle as `rob_read_head_req` |
| Retire | 0 cycles (combinational ack) | Pointer/count updates registered |
| WB update → commit eligibility | 1 cycle (Pure Pending-Process Pattern) | Per ADR 0004: WB updates applied in `@update_ff` are visible to Commit reads in the next cycle. Conscious simplification from the gem5 block spec's two-phase SRAM (0-cycle) design; see CONTEXT.md "State Update Patterns" |
| Squash invalidation | `ceil(num_squashed / SquashWidth)` cycles | Rename and Fetch are stalled while `rob_status == ROBSquashing`. Override: `count[tid]` cycles when `bc_thread_exiting[tid]` (Section 3.5) |
| Recovery walk | `ceil(num_squashed / SquashWidth)` + stall cycles when `cmt_fip_full` asserted | Streaming response, done asserted with last beat (ADR 0002: back-pressure when FIP FIFO full) |
| Find by seqnum | 0 cycles (direct index/CAM) or 1 cycle (SRAM index array) | Share lookup with WB update |

### 4.2 SRAM Port Schedule

Per ADR 0004, the WB→commit latency is 1 cycle (the half-cycle write/read split is across the cycle boundary, not same-cycle). The schedule below is the recommended RTL port assignment; the CL model uses the Pure Pending-Process Pattern (single `@update_ff` applies all writes; reads see them next cycle).

**Minimum SRAM ports: 2R/3W** (or 2R/2W with half-cycle time-multiplexing).

| Port | Consumer | Direction | Bandwidth |
|------|----------|-----------|-----------|
| Read port 1 | Commit head read | Read | 1 entry/cycle (head pointer) |
| Read port 2 | Recovery walk | Read | Up to `SquashWidth` entries/cycle |
| Write port 1 | Rename insert | Write | Up to `InsertWidth` entries/cycle |
| Write port 2 | WB update + Commit clear canCommit | Write | Up to `MaxWidth + 1` entries/cycle (time-multiplexed: WB first half-cycle, clear canCommit second half-cycle if needed) |
| Write port 3 | Squash invalidation | Write | Up to `SquashWidth` entries/cycle |

A minimum 2R/3W configuration supports all agents without time-multiplexing. With the half-cycle schedule, 2R/2W is sufficient by sharing write port 2 between WB update and squash invalidation across half-cycle phases. The three-stream worst case (insert + WB + squash) is conservative because Rename is stalled during active squash (`bc_rob_squashing`), so `InsertWidth = 0` after the squash-initiation cycle.

**Write priority on conflicting entries:** squash invalidation > WB update > clear canCommit > insert.

---

## 5. Major Data Flows

### 5.1 Normal Operation

```
Rename → rob_insert_* → ROB (tail allocation)
                           ↓
                    WB → wb_rob_update_* (mark complete; 1-cycle latency per ADR 0004)
                           ↓
Commit ← rob_head_* ← ROB (head read)
                           ↓
Commit → rob_retire_* → ROB (head advance)
                           ↓
Commit updates RenameMap/FreeList from retired head fields
```

### 5.2 Squash Recovery

```
Commit → rob_squash_* → ROB (invalidate younger entries; update youngest_seqnum per §3.5.1)
                           ↓
Rename → rob_squash_walk_* → ROB (stream mapping fields; stall on cmt_fip_full per ADR 0002)
                           ↓
Rename restores RenameMap (prev_phys_reg)
Rename pushes new_phys_reg to freeingInProgress
                           ↓
Commit drains squashed entries at ROB head
Commit moves freeingInProgress registers to FreeList when squash completes
```

**FIP lifecycle cross-reference.** The `rob_squash_walk_new_phys_reg` values are pushed by Rename into Commit's `freeingInProgress` FIFO via `cmt_fip_write_*` (Rename_Block_Spec §1.8). Commit drains the FIFO to the FreeList via `cmt_fl_free_req_*` using the three-phase protocol (Commit_Block_Spec §2.3; FreeList_Block_Spec §2.5). The ROB's responsibility ends at populating `rob_squash_walk_new_phys_reg`; it does not interact with the FIP FIFO directly.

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
| `Running` | WB update | `Running` | Mark entry complete (visible next cycle) |
| `Running` | `rob_squash_req` and `count[tid] > 0` | `ROBSquashing` | Start squash walk |
| `Running` | `rob_squash_req` and `count[tid] == 0` | `Running` | Assert `rob_squash_done[tid]` immediately |
| `ROBSquashing` | `done_squashing[tid]` | `Running` | Assert `rob_squash_done[tid]` |
| `ROBSquashing` | New `rob_squash_req` | `ROBSquashing` | Restart squash iterator and recovery walk (Section 3.6 abort) |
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
| `walk_ptr[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism) |
| `squash_it[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism) |

SRAM contents need not be zeroed; pointer/count bounds prevent reading stale data.

### 6.4 Thread Activation/Deactivation Reset

When the active thread set changes, the ROB recomputes `maxEntries[tid]` per Section 2.3 without invalidating existing entries — only the per-thread capacity caps change. If `count[tid]` exceeds the new `maxEntries[tid]`, no new inserts are permitted until `count[tid]` drops below the new cap. This matches `rob.cc:149-163` (`resetEntries()` recomputes `maxEntries[]` without modifying `instList[]`).

- **Dynamic**: `maxEntries[tid] = ROBSize` regardless of active thread count.
- **Partitioned**: `maxEntries[tid] = ROBSize / numActiveThreads`.
- **Threshold**: single active thread expands to `ROBSize`; multi-thread contracts to `smtROBThreshold`.

(CONTEXT.md item 1 — masked by `MaxThreads = 1`.)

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
| `SquashCheckpointInterval` | — (top-level spec) | Maximum walk distance for `ROBSize > 64`. Per top-level spec §5.1, rename-map checkpointing is mandatory for `ROBSize > 64`; the ROB walk recovery (Section 3.6) is bounded by this interval. The ROB does not implement checkpointing — only the walk-based recovery that complements it. See Rename spec for checkpoint creation/storage |
| `SeqNumWidth` | 48–64 | Sequence number width |
| `ThreadIdWidth` | log2(MaxThreads) | Thread ID width |
| `RegIdWidth` | ISA-dependent | Architectural register ID width (class + index) |
| `PhysRegIdWidth` | ISA-dependent | Physical register ID width |
| `MiscRegIdxWidth` | ISA-dependent | Misc-register index width |
| `FaultWidth` | 8–16 | Fault encoding width |
| `DataWidth` | 64 | Register data width |
| `AddrWidth` | 64 | PC/address width |
