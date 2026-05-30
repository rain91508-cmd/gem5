# Rename Block — Detailed Block-Level Specification

> **Parent spec:** `HW_Friendly_O3_Architecture_Spec.md` (top-level architecture spec)
> **gem5 reference:** `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`

---

## 1. Block Overview

### 1.1 Role in the Pipeline

Rename sits between Decode and IEW (Issue/Execute/Writeback) in the O3 pipeline.
It receives decoded instructions from the Decode stage, performs register renaming,
checks structural hazards, and forwards renamed instructions to IEW.

**Primary responsibilities:**

1. **Register renaming** — Resolve architectural register identifiers to physical
   register identifiers. Source registers are looked up in the RenameMap; destination
   registers are allocated new physical registers from the FreeList.
2. **Structural hazard checking** — Verify that downstream structures (ROB, IQ,
   LQ, SQ) have sufficient free entries before issuing instructions. If any
   structure is full, Rename stalls and back-pressures Decode.
3. **Serialization handling** — Detect `SerializeBefore` and `SerializeAfter`
   instructions and manage the `SerializeStall` state machine.
4. **WAW hazard detection** — For non-serializing fixed-mapping registers (misc
   registers), detect Write-After-Write conflicts and force serialization when
   a prior write is still in-flight.
5. **Squash recovery** — On pipeline squash, restore the RenameMap to the correct
   pre-squash state via ROB walking and populate the `freeingInProgress` buffer
   with squashed physical registers.
6. **History management** — Track in-flight rename mappings for commit-time
   register reclamation and squash-time undo (via ROB entry fields in this spec,
   replacing gem5's `historyBuffer`).

### 1.2 Pipeline Position

```
  Fetch → Decode → [RENAME] → IEW → Commit
                      ↕          ↕
                   RenameMap   Scoreboard
                      ↕          ↕
                   FreeList      ROB
```

---

## 2. Detailed Functionality

### 2.1 Per-Cycle Processing (`tick()`)

The Rename stage processes one cycle of work in the following order:

1. **Sort incoming instructions** (`sortInsts`) — Distribute instructions from
   the `decode_to_rename` interface into per-thread `insts[tid]` queues.
2. **Check signals and update state** (`checkSignalsAndUpdate`) — For each
   active thread: read free-entry counts, read stall signals, handle squashes,
   evaluate state transitions.
3. **Rename instructions** (`rename`) — For each active thread: based on the
   thread's current state, attempt to rename instructions and forward them to
   IEW.
4. **Update global status** — If any thread's status changed, update the
   stage-level `Active`/`Inactive` status.
5. **Process commit notifications** — For each thread: if `doneSeqNum > 0` and
   no squash is in progress, reclaim old physical registers via
   `removeFromHistory()`. (**gem5 flow only** — in this spec's HW deviation,
   Commit owns register reclamation via `cmt_fl_free_req_*` signals and this
   step is eliminated. See Section 3.3.14.)
6. **Update in-flight counters** — For each thread: decrement `instsInProgress`,
   `loadsInProgress`, `storesInProgress` by the number of instructions dispatched
   by IEW this cycle (reported via `bc_iq_dispatched`, `bc_dispatched_to_lq`,
   `bc_dispatched_to_sq`).

### 2.2 RenameMap Lookup and Update

#### 2.2.1 Source Register Renaming (`renameSrcRegs`)

For each source register in the instruction:

1. **Flatten** the architectural register ID (resolve ISA-specific aliases).
2. **Lookup** the current physical register mapping via
   `renameMap[tid]->lookup(flatReg)` → `rmap_lookup_req_valid` /
   `rmap_lookup_phys_reg`.
3. **Query the Scoreboard** for readiness via `sb_rename_query_valid` /
   `sb_rename_query_phys_reg` / `sb_rename_query_ready`. If ready, call
   `inst->markSrcRegReady(src_idx)`.
4. **Write** the physical source register into the instruction bundle
   (`ri_inst_phys_src_reg[src_idx]`).

#### 2.2.2 Destination Register Renaming (`renameDestRegs`)

For each destination register in the instruction:

1. **Flatten** the architectural register ID and set pinned-writes count.
2. **Rename** via `renameMap[tid]->rename(flatDestReg)` → `rmap_rename_req_valid` /
   `rmap_rename_arch_reg` → returns `{newPhysReg, prevPhysReg}`.
   - For renameable registers: the FreeList allocates a new physical register
     internally. The rename response carries both the new and previous physical
     registers.
   - For misc registers (non-renameable): returns `{physReg, physReg}` (same
     register for both — no allocation from FreeList).
3. **Unset** the new physical register in the Scoreboard (`sb_unset_req_valid` /
   `sb_unset_phys_reg`) to mark it as not-ready.
4. **Write** the physical destination register and previous physical register into
   the instruction bundle (`ri_inst_phys_dest_reg[dest_idx]`,
   `ri_inst_prev_phys_reg[dest_idx]`).
5. **Write** the flattened architectural destination register ID into the
   instruction bundle (`ri_inst_flat_dest_reg[dest_idx]`).

### 2.3 FreeList Allocation

The FreeList is accessed implicitly through the RenameMap's `rename()` call. When
a renameable destination register is renamed, the RenameMap internally calls
`freeList->getReg(regClass)` to allocate a new physical register.

Rename does **not** directly drive `fl_alloc_req_valid` — the allocation is
encapsulated within the RenameMap request/response protocol. The RenameMap response
returns the newly allocated physical register. If the FreeList is empty for the
requested register class, the `fl_alloc_empty` flag propagates through the
RenameMap's `canRename()` check (see Section 2.8).

### 2.4 Scoreboard Operations

Rename interacts with the Scoreboard in three ways:

| Operation | When | Signal |
|-----------|------|--------|
| **Unset (mark busy)** | When allocating a new physical destination register | `sb_unset_req_valid`, `sb_unset_phys_reg` |
| **Query readiness** | For each source register at rename time | `sb_rename_query_valid`, `sb_rename_query_phys_reg` → `sb_rename_query_ready` |
| **Set ready (squash recovery)** | When undoing squashed destination mappings | `sb_set_req_valid`, `sb_set_phys_reg` |

The Scoreboard query is on the critical path — it must complete in the same
cycle as the rename operation. The IQ also queries the Scoreboard at dispatch
time (Section 3.3.6 of the parent spec); hardware may share read ports if
accesses are non-overlapping, or provide separate ports.

### 2.5 ROB Insertion (HW Deviation from gem5)

> **Deviation:** In gem5, `rob->insertInst()` is called by the **Commit** stage
> (`commit.cc:1314`), not by Rename. This spec consolidates insertion into the
> Rename stage, eliminating the `rename_to_commit` forward path and reducing
> pipeline latency.

Rename inserts each renamed instruction into the ROB via the `rob_insert_*`
interface. Each ROB entry carries:

- Sequence number, thread ID, PC
- Per-destination: `flat_dest_reg`, `phys_dest_reg`, `prev_phys_reg`
  (critical for squash recovery)
- Store flag, misc register destination indices

See Section 3.4.16 of the parent spec for the full `rob_insert_inst` field
breakdown.

The `rob_insert_set_can_commit` flag is asserted for instructions that bypass
normal writeback (NOPs, store conditionals, barriers, non-speculative ops).

### 2.6 Structural Hazard Checking

Before renaming an instruction, Rename checks that downstream structures have
sufficient capacity. Free-entry counts are read from the backward bus signals
and adjusted for in-flight instructions (or using combinational read-back).

#### 2.6.1 ROB Capacity

```
free_rob = bc_free_rob_entries[tid]
           - (instsInProgress[tid] - bc_iq_dispatched[tid])
```

If `free_rob ≤ 0`, Rename blocks with `FullSource = ROB`.

#### 2.6.2 IQ Capacity

```
free_iq = bc_free_iq_entries[tid]
          - (instsInProgress[tid] - bc_iq_dispatched[tid])
```

If `free_iq ≤ 0`, Rename blocks with `FullSource = IQ`.

#### 2.6.3 LQ Capacity (per-instruction check)

Only checked for load instructions (`inst->isLoad()`):

```
free_lq = bc_free_lq_entries[tid]
          - (loadsInProgress[tid] - bc_dispatched_to_lq[tid])
```

If `free_lq ≤ 0`, Rename breaks the rename loop with `FullSource = LQ`.

#### 2.6.4 SQ Capacity (per-instruction check)

Only checked for store and atomic instructions (`inst->isStore() || inst->isAtomic()`):

```
free_sq = bc_free_sq_entries[tid]
          - (storesInProgress[tid] - bc_dispatched_to_sq[tid])
```

If `free_sq ≤ 0`, Rename breaks the rename loop with `FullSource = SQ`.

#### 2.6.5 Priority

The `min(free_rob, free_iq)` is computed first (ROB and IQ are checked for all
instructions). LQ and SQ are checked per-instruction inside the rename loop.
The blocking source is reported as the structure with the fewest free entries.

> **HW optimization:** If the backward bus provides combinational (same-cycle)
> occupancy readback (recommended — Section 4 of the parent spec), the
> `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters
> are unnecessary and the formulas simplify to direct free-entry reads.

### 2.7 Serialization Handling

#### 2.7.1 SerializeBefore

When an instruction with the `SerializeBefore` flag is encountered:

1. Rename enters the `SerializeStall` state for the thread.
2. The instruction is held in a per-thread register (`serializeInst[tid]`).
3. Rename signals `bc_rename_block[tid]` to Decode.
4. The stall persists until **both** `bc_rob_empty[tid]` is asserted **and**
   `instsInProgress[tid] == 0`.
5. When the stall resolves, the `SerializeBefore` flag is cleared
   (`inst->clearSerializeBefore()`), and the instruction is re-queued at the
   front of the rename input for re-processing. If the `skidBuffer[tid]` is
   non-empty, the instruction is pushed to the front of the skid buffer;
   otherwise it is pushed to the front of `insts[tid]`
   ([rename.cc:1435-1438](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1435-L1438)).

**Triggers for `SerializeBefore`:**
- Explicit serialization instructions (e.g., `mbar`, `sync`).
- WAW hazard on non-serializing fixed-mapping registers (see Section 2.9).

#### 2.7.2 SerializeAfter

When a `SerializeAfter` instruction (e.g., store conditional) is encountered:

1. The instruction passes through Rename normally (it is **not** stalled).
2. The **next** instruction in the rename queue is tagged as `SerializeBefore`
   via `inst_list.front()->setSerializeBefore()` (gem5 approach) **or** the
   `bc_serialize_after_active` signal is asserted (spec's HW deviation — see
   Section 2.5 of the parent spec).

**gem5 edge case — `serializeOnNextInst`:** When a `SerializeAfter` instruction
is the last in the current rename batch, there is no "next instruction" to mark.
The per-thread flag `serializeOnNextInst[tid]` is set. On the next rename cycle:
- If `emptyROB[tid] && instsInProgress[tid] == 0`, the flag is cleared (no
  serialization needed).
- If new instructions are available, the first is tagged as `SerializeBefore`.
- Otherwise, the flag persists.

The flag is cleared during squash recovery.

> **HW deviation note:** The `bc_serialize_after_active` approach (Section 2.5
> of the parent spec) eliminates the `serializeOnNextInst` flag entirely.
> IQ holds younger instructions until the signal is deasserted.

### 2.8 Physical Register Availability Check

Before processing each instruction, Rename checks
`renameMap[tid]->canRename(inst)` to verify sufficient free physical registers
exist for all destination registers. If the check fails:

1. `blockThisCycle = true`
2. The instruction is pushed back to the front of the rename queue.
3. Rename enters `Blocked` state.

This check accounts for all register classes used by the instruction's
destination registers.

### 2.9 WAW Hazard Detection for Fixed-Mapping Registers

`handleMiscRegWaW(inst, tid)` — For each misc register destination:

1. Look up the current physical register mapping: `map->lookup(flatReg)`.
2. If the physical register is:
   - `MiscRegClass` **AND**
   - `!isAlwaysReady()` **AND**
   - scoreboard indicates not-ready (`!scoreboard->getReg(physReg)`)
3. Then mark the instruction as `SerializeBefore` (`inst->setSerializeBefore()`).

This prevents two in-flight producers from writing the same fixed-mapping
physical register, which the IQ's dependency graph cannot distinguish.

### 2.10 Squash Recovery via ROB Walk

When a squash signal arrives (`bc_rename_squash[tid]`):

1. **Mark squash sequence number** — `squash_seq_num` from
   `bc_rename_squash_seqnum[tid]`.
2. **Set thread status** to `Squashing`.
3. **Squash instructions from Decode** — Mark instructions in the
   `decode_to_rename` interface with `seqNum > squash_seq_num` as squashed.
4. **Clear per-thread queues** — `insts[tid]` and `skidBuffer[tid]`.
5. **Walk the ROB** (`doSquash`) — For each ROB entry with
   `seqNum > squash_seq_num`:
   - For each destination register:
     - If `phys_dest_reg != prev_phys_reg`:
       - Restore the rename map: `renameMap[tid]->setEntry(archReg, prevPhysReg)`
         → `rmap_set_req_valid` / `rmap_set_arch_reg` / `rmap_set_phys_reg`.
       - Add `newPhysReg` to `freeingInProgress[tid]`.
     - Mark the squashed physical register as ready in the Scoreboard
       (**unconditional** — applies to all dest regs, not just renamed ones):
       `scoreboard->setReg(newPhysReg)` → `sb_set_req_valid` /
       `sb_set_phys_reg`.

   > **Note:** The `scoreboard->setReg()` call is unconditional because
   > fixed-mapping registers (misc regs) where `newPhysReg == prevPhysReg`
   > still need their scoreboard entry cleared. Without this, a subsequent
   > instruction reading a fixed-mapping register after the squash would see
   > a stale not-ready state. For renameable registers this is harmless
   > (the physical register will be marked busy when re-allocated).

> **ROB walk bandwidth:** The walk processes `SquashWidth` entries per cycle.
> See Section 5.1 of the parent spec for checkpoint-based optimization.

### 2.11 freeingInProgress Population

The `freeingInProgress[tid]` buffer holds physical registers that were allocated
to squashed instructions but cannot yet be safely freed (they may still be read
by in-flight instructions in IEW).

**Population:** During ROB walk for squash recovery, each squashed instruction's
`newPhysReg` is added (only where `phys_dest_reg != prev_phys_reg`).

**Drain condition:** In this spec (where Commit owns FreeList reclamation),
`freeingInProgress` is drained by **Commit** (not Rename) when
`bc_rename_rob_squashing[tid]` is deasserted, indicating the squash is fully
completed.

**Buffer depth:** `ROBSize × MaxDestRegs` worst case; typically sized to
`ROBSize × 2`.

> **Deviation from gem5:** In gem5, Rename owns both population and drain
> (`rename.cc:1366-1377`). This spec moves drain ownership to Commit.

### 2.12 Per-Thread State

Rename maintains the following per-thread state:

| State Variable | Type | Description |
|----------------|------|-------------|
| `renameStatus[tid]` | `ThreadStatus` | Current thread state (Running, Idle, Squashing, Blocked, Unblocking, SerializeStall) |
| `insts[tid]` | `InstQueue` | Instructions from Decode for this thread |
| `skidBuffer[tid]` | `InstQueue` | Skid buffer for blocked-thread instruction capture |
| `renameMap[tid]` | `UnifiedRenameMap*` | Per-thread rename map pointer |
| `instsInProgress[tid]` | `int` | In-flight instruction count (dispatched but not yet in ROB/IQ/LSQ counts) |
| `loadsInProgress[tid]` | `int` | In-flight load count |
| `storesInProgress[tid]` | `int` | In-flight store count |
| `freeEntries[tid]` | `FreeEntries` | Cached free-entry counts for ROB, IQ, LQ, SQ |
| `emptyROB[tid]` | `bool` | ROB is empty (from backward bus) |
| `stalls[tid].iew` | `bool` | IEW is blocking this thread |
| `stalls[tid].commit` | `bool` | Commit is blocking this thread (unused in current gem5) |
| `serializeInst[tid]` | `DynInstPtr` | Instruction being stalled for `SerializeStall` |
| `serializeOnNextInst[tid]` | `bool` | Must serialize on next instruction (gem5 `SerializeAfter` edge case) |
| `freeingInProgress[tid]` | `vector<PhysRegIdPtr>` | Physical registers awaiting safe-free after squash |

### 2.13 instsInProgress Tracking

`instsInProgress[tid]` counts instructions that have been dispatched by Rename
to IEW (written into the `rename_to_iew` interface) but are **not yet reflected**
in the backward bus free-entry counts from ROB/IQ/LSQ.

**Increment:** By the number of instructions renamed this cycle.

**Decrement:** By `bc_iq_dispatched[tid]` (instructions dispatched from IQ to
execute, which triggers occupancy count updates).

Similarly, `loadsInProgress[tid]` and `storesInProgress[tid]` track load/store
in-flight counts, decremented by `bc_dispatched_to_lq[tid]` and
`bc_dispatched_to_sq[tid]` respectively.

> **HW optimization:** With combinational occupancy readback (Section 4 of the
> parent spec), these counters are eliminated.

---

## 3. Interfaces

### 3.1 Forward Pipeline Interfaces

#### 3.1.1 Decode → Rename: `decode_to_rename`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Decode → Rename | Registered | Per-instruction valid signals |
| `dr_insts[MaxWidth]` | DynInstWidth | Decode → Rename | Registered | Dynamic instruction data |
| `dr_size` | log2(MaxWidth+1) | Decode → Rename | Registered | Number of valid instructions |

**gem5 equivalent:** `TimeBuffer<DecodeStruct>` read at offset `-decodeToRenameDelay`.

#### 3.1.2 Rename → IEW: `rename_to_iew`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Rename → IEW | Registered | Per-instruction valid signals |
| `ri_insts[MaxWidth]` | DynInstWidth | Rename → IEW | Registered | Renamed instructions with physical regs resolved (see Section 3.4.3 of the parent spec for field breakdown) |
| `ri_size` | log2(MaxWidth+1) | Rename → IEW | Registered | Number of valid instructions |

**gem5 equivalent:** `TimeBuffer<RenameStruct>` written via `toIEW`.

**`ri_insts` key fields (set by Rename):**

| Field | Width | Description |
|-------|-------|-------------|
| `ri_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Flattened architectural dest register IDs |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Renamed physical destination registers |
| `ri_inst_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest |
| `ri_inst_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Renamed physical source registers |
| `ri_inst_src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag |

All other fields (`seqnum`, `tid`, `pc`, `static_opcode`, etc.) are carried
through from Decode unchanged.

#### 3.1.3 Rename → Commit: `rename_to_commit` — **SUPERSEDED / NOT USED**

Superseded by direct Rename → ROB insertion (Section 3.3.4 of the parent spec).
Not present in this hardware-friendly design.

### 3.2 Backward Control Bus Signals Consumed by Rename

All signals below are read by Rename from the backward control bus
(`backward_control`, Section 3.2.1 of the parent spec). Signal names use
the `bc_rename_` prefix for Rename-specific derived signals and `bc_free_` /
`bc_used_` / `bc_dispatched_` for structural hazard signals.

#### 3.2.1 From IEW

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IEW is blocking (internal resources full) | `TimeStruct.iewBlock` |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IEW unblocked (resources available) | `TimeStruct.iewUnblock` |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | IEW → Rename | Combinational | Available IQ entries | `IewComm.freeIQEntries` |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Number dispatched from IQ this cycle | `IewComm.dispatched` |
| `bc_used_iq[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IQ was used this cycle (re-read free entries) | `IewComm.usedIQ` |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | IEW → Rename | Combinational | Available LQ entries | `IewComm.freeLQEntries` |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | IEW → Rename | Combinational | Available SQ entries | `IewComm.freeSQEntries` |
| `bc_used_lsq[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | LSQ was used this cycle (re-read free entries) | `IewComm.usedLSQ` |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Entries dispatched to LQ this cycle | `IewComm.dispatchedToLQ` |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Entries dispatched to SQ this cycle | `IewComm.dispatchedToSQ` |

> **HW design note:** `bc_iew_block` / `bc_iew_unblock` are point-to-point
> signals from IEW to Rename. Use dedicated wires, not the shared backward bus.

#### 3.2.2 From Commit

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | Squash signal for rename | `CommitComm.squash` |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Latest committed seqNum — used for `removeFromHistory()` register reclamation. Valid only when `bc_rename_squash` is **not** asserted. | `CommitComm.doneSeqNum` |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Squash point seqNum — used for `squash()` rollback. Valid only when `bc_rename_squash` **is** asserted. | `CommitComm.doneSeqNum` |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is in squash mode — gates `freeingInProgress` drain | `CommitComm.robSquashing` |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit → Rename | Combinational | Available ROB entries | `CommitComm.freeROBEntries` |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is empty (four-way conjunction — see Section 2.7 of the parent spec). Used for `SerializeStall` exit. | `CommitComm.emptyROB` |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB entries consumed this cycle | `CommitComm.usedROB` |

#### 3.2.3 Block/Unblock Signals Produced by Rename

| Signal | Width | Direction | Timing | Description | gem5 Target |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Rename → Decode | Combinational | Rename is blocking Decode | `TimeStruct.renameBlock` |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Rename → Decode | Combinational | Rename unblocked Decode | `TimeStruct.renameUnblock` |

> **Mutual exclusion:** `bc_rename_block` and `bc_rename_unblock` must never be
> asserted simultaneously for the same thread. A single state signal with
> blocked/unblocked encoding is sufficient.

### 3.3 Rename ↔ RenameMap Interface

#### 3.3.1 Rename → RenameMap (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_req_valid` | 1 | Rename → RenameMap | Combinational | Request a rename operation (dest regs) |
| `rmap_rename_arch_reg` | RegIdWidth | Rename → RenameMap | Combinational | Architectural register to rename |
| `rmap_lookup_req_valid` | 1 | Rename → RenameMap | Combinational | Request a lookup (src regs) |
| `rmap_lookup_arch_reg` | RegIdWidth | Rename → RenameMap | Combinational | Architectural register to look up |
| `rmap_set_req_valid` | 1 | Rename → RenameMap | Combinational | Set a mapping (squash recovery) |
| `rmap_set_arch_reg` | RegIdWidth | Rename → RenameMap | Combinational | Architectural register |
| `rmap_set_phys_reg` | PhysRegIdWidth | Rename → RenameMap | Combinational | Physical register to map to |

#### 3.3.2 RenameMap → Rename (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_resp_valid` | 1 | RenameMap → Rename | Combinational | Rename result valid |
| `rmap_rename_new_phys_reg` | PhysRegIdWidth | RenameMap → Rename | Combinational | New physical register allocated |
| `rmap_rename_prev_phys_reg` | PhysRegIdWidth | RenameMap → Rename | Combinational | Previous physical register mapping |
| `rmap_lookup_resp_valid` | 1 | RenameMap → Rename | Combinational | Lookup result valid |
| `rmap_lookup_phys_reg` | PhysRegIdWidth | RenameMap → Rename | Combinational | Current physical register mapping |
| `rmap_set_resp_done` | 1 | RenameMap → Rename | Combinational | Set mapping acknowledged |

**gem5 function call mapping:**
- `renameMap->rename(archReg)` → `{newPhys, prevPhys}` — allocates from FreeList
  internally for renameable registers; returns `{physReg, physReg}` for misc regs.
- `renameMap->lookup(archReg)` → `physReg`
- `renameMap->setEntry(archReg, physReg)` — used during squash recovery.
- `renameMap->canRename(inst)` — checks sufficient free physical registers for
  all destination register classes. Called before renameSrcRegs/renameDestRegs.

### 3.4 Rename ↔ FreeList Interface

#### 3.4.1 Rename → FreeList (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_req_valid` | 1 | Rename → FreeList | Combinational | Request physical register allocation |
| `fl_alloc_reg_class` | RegClassWidth | Rename → FreeList | Combinational | Register class to allocate from |
| `fl_free_req_valid` | 1 | Rename → FreeList | Combinational | Return a register to free list |
| `fl_free_phys_reg` | PhysRegIdWidth | Rename → FreeList | Combinational | Physical register to free |

> **Note:** In this spec, the FreeList allocation is typically encapsulated within
> the RenameMap `rename()` call. The `fl_free_req_valid` path from Rename is used
> only in the gem5-compatible flow where Rename's `removeFromHistory()` calls
> `freeList->addReg()`. In the spec's deviation (Commit owns reclamation), this
> path is unused — Commit drives the `cmt_fl_free_req_*` signals instead.

#### 3.4.2 FreeList → Rename (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_resp_valid` | 1 | FreeList → Rename | Combinational | Allocation result valid |
| `fl_alloc_phys_reg` | PhysRegIdWidth | FreeList → Rename | Combinational | Allocated physical register |
| `fl_alloc_empty` | 1 | FreeList → Rename | Combinational | Free list empty (allocation failed) |

### 3.5 Rename ↔ Scoreboard Interface

#### 3.5.1 Rename → Scoreboard (set busy on dest rename)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `sb_unset_req_valid` | 1 | Rename → Scoreboard | Combinational | Mark register as busy (not ready) |
| `sb_unset_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Combinational | Physical register to unset |

#### 3.5.2 Rename → Scoreboard (query source readiness)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `sb_rename_query_valid` | 1 | Rename → Scoreboard | Combinational | Query register readiness at rename time |
| `sb_rename_query_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Combinational | Physical register to check |

#### 3.5.3 Scoreboard → Rename (readiness response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `sb_rename_query_ready` | 1 | Scoreboard → Rename | Combinational | Register is ready |

#### 3.5.4 Rename → Scoreboard (squash recovery set ready)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `sb_set_req_valid` | 1 | Rename → Scoreboard | Combinational | Mark register as ready (squash recovery) |
| `sb_set_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Combinational | Physical register to set ready |

### 3.6 Rename ↔ ROB Interface (Insertion + Structural Hazard Check)

#### 3.6.1 Rename → ROB (insert request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rob_insert_req_valid` | 1 | Rename → ROB | Combinational | Request to insert instruction |
| `rob_insert_thread` | ThreadIdWidth | Rename → ROB | Combinational | Thread ID |
| `rob_insert_inst` | DynInstWidth | Rename → ROB | Combinational | Instruction to insert (see Section 3.4.16 of the parent spec for field breakdown) |
| `rob_insert_set_can_commit` | 1 | Rename → ROB | Combinational | Mark instruction as commit-ready at insert time (for NOPs, store conditionals, barriers, non-speculative ops) |
| `rob_free_entries_req` | 1 | Rename → ROB | Combinational | Query free ROB entries |

#### 3.6.2 ROB → Rename (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rob_insert_ack` | 1 | ROB → Rename | Combinational | Insertion acknowledged |
| `rob_free_entries` | log2(ROBSize+1) | ROB → Rename | Combinational | Number of free ROB entries |
| `rob_is_full` | 1 | ROB → Rename | Combinational | ROB is full |
| `rob_is_empty` | 1 | ROB → Rename | Combinational | ROB is empty (simple structural check — not the four-way `bc_rob_empty` conjunction) |

#### 3.6.3 Rename → ROB (squash recovery walk request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rob_squash_walk_req` | 1 | Rename → ROB | Combinational | Request ROB walk for squash recovery |
| `rob_squash_walk_thread` | ThreadIdWidth | Rename → ROB | Combinational | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Rename → ROB | Combinational | Starting sequence number (squash point) |

#### 3.6.4 ROB → Rename (squash recovery walk response — `SquashWidth` entries/cycle)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | ROB → Rename | Combinational | Walk entry is valid |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | ROB → Rename | Combinational | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | ROB → Rename | Combinational | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | ROB → Rename | Combinational | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | ROB → Rename | Combinational | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | ROB → Rename | Combinational | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | ROB → Rename | Combinational | Walk complete |

### 3.7 `rob_insert_inst` Field Breakdown

| Signal | Width | Description |
|--------|-------|-------------|
| `robii_seqnum` | SeqNumWidth | Sequence number |
| `robii_tid` | ThreadIdWidth | Thread ID |
| `robii_pc` | AddrWidth | Instruction PC |
| `robii_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `robii_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (register class + index) |
| `robii_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers |
| `robii_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest (critical for squash recovery) |
| `robii_is_store` | 1 | Instruction is a store |
| `robii_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers |
| `robii_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices |

---

## 4. Timing

### 4.1 Per-Cycle Behavior

```
Cycle N:  Decode writes dr_insts[MaxWidth] to decode_to_rename pipeline register
Cycle N+1: Rename reads fromDecode, processes in tick():
  Phase 1 (first half-cycle):
    - Sort instructions into per-thread queues
    - Read backward bus signals (free entries, stall, squash)
    - Evaluate state transitions (checkSignalsAndUpdate)
  Phase 2 (second half-cycle):
    - Rename instructions (renameSrcRegs, renameDestRegs)
    - Perform structural hazard checks
    - Insert into ROB (rob_insert_*)
    - Write renamed instructions to rename_to_iew pipeline register
    - Update in-flight counters
Cycle N+2: IEW reads ri_insts[MaxWidth] from rename_to_iew
```

### 4.2 Signal Timing Classification

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| `decode_to_rename` (forward) | `dr_valid`, `dr_insts`, `dr_size` | **Registered** | Pipeline register between stages |
| `rename_to_iew` (forward) | `ri_valid`, `ri_insts`, `ri_size` | **Registered** | Pipeline register between stages |
| `rename → Decode` (block/unblock) | `bc_rename_block`, `bc_rename_unblock` | **Combinational** | Stalls must take effect immediately |
| IEW → Rename (occupancy) | `bc_free_iq/lq/sq/rob_entries`, `bc_used_iq/lsq/rob`, `bc_iq_dispatched`, `bc_dispatched_to_lq/sq` | **Combinational** | Real-time occupancy eliminates shadow counters |
| IEW → Rename (block/unblock) | `bc_iew_block`, `bc_iew_unblock` | **Combinational** | Point-to-point dedicated wire |
| Commit → Rename (squash) | `bc_rename_squash`, `bc_rename_squash_seqnum`, `bc_rename_rob_squashing` | **Combinational** | Squash must propagate immediately |
| Commit → Rename (commit) | `bc_rename_commit_seqnum`, `bc_free_rob_entries`, `bc_rob_empty`, `bc_used_rob` | **Combinational** | Real-time occupancy for hazard checks and `SerializeStall` exit |
| Rename ↔ RenameMap | All `rmap_*` signals | **Combinational** | Same-cycle lookup/rename/set |
| Rename ↔ FreeList | All `fl_*` signals | **Combinational** | Same-cycle allocation (via RenameMap) |
| Rename ↔ Scoreboard | All `sb_*` signals | **Combinational** | Same-cycle query/unset/set |
| Rename → ROB insert | `rob_insert_*`, `rob_free_entries_req` | **Combinational** | Must take effect in same cycle (may use half-cycle boundary) |
| ROB → Rename (walk response) | `rob_squash_walk_*` | **Combinational** | Squash recovery walk data |

### 4.3 Critical Paths

1. **Rename → Scoreboard query → renameSrcRegs completion** — Scoreboard
   readiness must be available in the same cycle for the source register
   ready flags.
2. **Rename → ROB insert** — If Rename inserts and Commit reads the ROB head
   in the same cycle, a read-after-write hazard may arise. Use a half-cycle
   boundary (Rename writes first phase, Commit reads second phase) or register
   the insertion.
3. **Structural hazard check** — Free-entry reads from backward bus +
   shadow counter subtraction + comparison must complete before the rename
   loop decision.

### 4.4 Skid Buffer Protocol

When Rename blocks:

1. **Block assertion cycle:** `bc_rename_block[tid]` is asserted. Instructions
   already in the `decode_to_rename` pipeline register (written by Decode in
   the previous cycle) are captured into `skidBuffer[tid]` via `skidInsert()`.
2. **Blocked cycles:** Rename does not process new instructions. Decode holds
   its output.
3. **Unblock transition:** When stall conditions clear, Rename enters
   `Unblocking` state. On each cycle, it drains instructions from
   `skidBuffer[tid]` first, then from `insts[tid]`.
4. **Unblock completion:** When `skidBuffer[tid]` is empty, Rename asserts
   `bc_rename_unblock[tid]` and transitions to `Running`.

**Skid buffer depth:** `(decodeToRenameDelay + 1) × decodeWidth`

---

## 5. State Machines

### 5.1 Per-Thread State Machine (`renameStatus[tid]`)

```
                    ┌──────────────────────────────────────────────┐
                    │                                              │
                    ▼                                              │
    ┌───────┐  insts  ┌─────────┐  stall   ┌──────────┐          │
    │ Idle  │ ──────→ │ Running │ ───────→ │ Blocked  │ ─┐       │
    └───────┘         └─────────┘          └──────────┘  │       │
                    ▲      │                      │       │       │
                    │      │ stall cleared        │ skid  │       │
                    │      │                      │ empty │       │
                    │      ▼                      ▼       │       │
                    │  ┌──────────────────────┐  ┌────────────┐   │
                    │  │   SerializeStall     │  │ Unblocking │   │
                    │  │  (ROB drain wait)    │  └────────────┘   │
                    │  └──────────────────────┘        ▲    ▲    │
                    │           │                      │    │    │
                    │           │ squash               │    │    │
                    │           ▼                      │    │    │
                    │  ┌──────────┐  squash done       │    │    │
                    │  │Squashing │ ───────────────────┘    │    │
                    │  └──────────┘  (Running; or →         │    │
                    │       │        SerializeStall         │    │
                    │       │        if resumeSerialize)    │    │
                    │       │ squash done (resumeUnblocking)│    │
                    │       └──────────────────────────────┘    │
                    │       squash done (no resume)              │
                    │       └────────────────────────────────────┘
                    │
                    └── (Squashing → Running → Idle on empty queue)
```

### 5.2 State Descriptions

| State | Description | Entry Condition | Exit Condition |
|-------|-------------|-----------------|----------------|
| **Running** | Actively renaming instructions from `insts[tid]` | Default after squash recovery; transition from Idle when instructions arrive | Stall detected → Blocked; `SerializeBefore` → SerializeStall |
| **Idle** | No instructions to rename | No instructions in `insts[tid]` or `skidBuffer[tid]` | Instructions arrive from Decode |
| **Blocked** | Structural hazard — waiting for downstream resources | `checkStall()` returns true (IEW blocked, ROB/IQ/LQ/SQ full) | Stall conditions clear → Unblocking |
| **Unblocking** | Draining skid buffer after block resolved | Transition from Blocked when stall clears | Skid buffer empty → Running |
| **SerializeStall** | Waiting for ROB to drain (serializing instruction) | `SerializeBefore` instruction encountered | `bc_rob_empty[tid] && instsInProgress[tid] == 0` → Unblocking |
| **Squashing** | ROB walk in progress — undoing rename mappings | `bc_rename_squash[tid]` asserted | ROB walk complete → Running (or SerializeStall / Unblocking if `resumeSerialize` / `resumeUnblocking` set) |

### 5.3 State Transition Details

#### 5.3.1 Running → Blocked

Triggered by `checkStall(tid)`:
- `stalls[tid].iew` (IEW blocking signal)
- `calcFreeROBEntries(tid) ≤ 0`
- `calcFreeIQEntries(tid) ≤ 0`
- `calcFreeLQEntries(tid) ≤ 0 && calcFreeSQEntries(tid) ≤ 0`

On transition: `skidInsert(tid)` captures remaining instructions; `bc_rename_block[tid]` asserted.

> **Note:** `checkStall()` also evaluates
> `renameStatus[tid] == SerializeStall && (!emptyROB[tid] || instsInProgress[tid])`,
> but this condition does **not** cause a transition to `Blocked`. When the
> thread is already in `SerializeStall`, `block()` preserves the
> `SerializeStall` state (it does not overwrite it with `Blocked` — see
> [rename.cc:903](file:///home/cp/gem5/src/cpu/o3/rename.cc#L903)). This
> condition simply keeps the stall active until the ROB drains.

#### 5.3.2 Blocked → Unblocking

Triggered when `checkStall(tid)` returns false. Rename signals
`bc_rename_unblock[tid]` if skid buffer is empty (immediate transition to
Running) or continues draining the skid buffer.

#### 5.3.3 Unblocking → Running

Triggered when `skidBuffer[tid]` is empty and `renameStatus[tid] != SerializeStall`.
`bc_rename_unblock[tid]` asserted.

#### 5.3.4 Running → SerializeStall

Triggered when a `SerializeBefore` instruction is encountered. The instruction
is held in `serializeInst[tid]`. `bc_rename_block[tid]` asserted.

#### 5.3.5 SerializeStall → Unblocking

Triggered when `bc_rob_empty[tid]` is asserted AND `instsInProgress[tid] == 0`.
The `SerializeBefore` flag is cleared on the held instruction, which is
re-queued at the front of the rename input.

> **Note:** In gem5's implementation
> ([rename.cc:1418-1446](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1418-L1446)),
> the transition is `SerializeStall` → `Unblocking`, followed by an immediate
> call to `unblock(tid)`. If the skid buffer is empty (the common case during
> `SerializeStall` since no new instructions arrive), `unblock()` immediately
> transitions to `Running` and asserts `bc_rename_unblock[tid]`. The effective
> single-cycle path is therefore `SerializeStall` → `Running`. The
> `Unblocking` intermediate state is only sustained if the skid buffer is
> non-empty.

#### 5.3.6 Any → Squashing

Triggered by `bc_rename_squash[tid]`. Previous state is saved in
`resumeSerialize` / `resumeUnblocking` flags to determine post-squash state.

#### 5.3.7 Squashing → Running / SerializeStall / Unblocking

After ROB walk completes:
- If `resumeSerialize` set → SerializeStall
- If `resumeUnblocking` set → Unblocking
- Otherwise → Running

---

## 6. Design Parameters

| Parameter | Type | Description | Typical Value | Where Used |
|-----------|------|-------------|---------------|------------|
| `MaxWidth` | int | Maximum rename width (instructions per cycle) | 4–8 | `renameWidth`, `toIEWIndex` bound, `dr_insts[]`, `ri_insts[]` |
| `MaxThreads` | int | Number of hardware threads | 1–4 | Per-thread state arrays |
| `MaxSrcRegs` | int | Maximum source registers per instruction | 4–8 | `ri_inst_phys_src_reg[]`, `ri_inst_src_ready[]` |
| `MaxDestRegs` | int | Maximum destination registers per instruction | 2–4 | `ri_inst_phys_dest_reg[]`, `ri_inst_prev_phys_reg[]`, `rob_insert_inst` arrays |
| `MaxMiscRegs` | int | Maximum misc register destinations per instruction | 1–2 | `robii_dest_misc_reg_idx[]` |
| `ROBSize` | int | ROB entries per thread | 128–512 | Structural hazard check, `freeingInProgress` depth |
| `IQSize` | int | IQ entries per thread | 32–128 | Structural hazard check |
| `LQSize` | int | Load Queue entries per thread | 32–64 | Per-instruction load structural hazard |
| `SQSize` | int | Store Queue entries per thread | 32–64 | Per-instruction store structural hazard |
| `SeqNumWidth` | int | Sequence number bit width | 48–64 | `rob_insert_inst`, squash signals |
| `NumPhysRegs` | int | Total physical registers per class | 256–512 | RenameMap capacity |
| `NumArchRegs` | int | Architectural registers per class | 32–64 | RenameMap checkpoint size |
| `NumRegClasses` | int | Number of register classes | 4–8 | FreeList, RenameMap partitioning |
| `SquashWidth` | int | ROB entries processed per cycle during squash walk | 4–8 | `rob_squash_walk_*` bandwidth |
| `RegIdWidth` | int | Width of architectural register ID (class + index) | — | `rmap_*_arch_reg`, `rob_insert_inst` fields |
| `PhysRegIdWidth` | int | Width of physical register ID | — | All phys reg signals |
| `RegClassWidth` | int | Width of register class encoding | — | `fl_alloc_reg_class` |
| `ThreadIdWidth` | int | Width of thread ID encoding | — | `rob_insert_thread` |
| `decodeToRenameDelay` | int | Pipeline register latency (cycles) from Decode to Rename | 1 | `fromDecode` wire offset |
| `iewToRenameDelay` | int | Pipeline register latency (cycles) from IEW to Rename backward bus | 1 | `fromIEW` wire offset |
| `commitToRenameDelay` | int | Pipeline register latency (cycles) from Commit to Rename backward bus | 1 | `fromCommit` wire offset |
| `skidBufferMax` | int | Maximum skid buffer size per thread | `(decodeToRenameDelay + 1) × decodeWidth` | Overflow detection |
| `FreeInProgressBufDepth` | int | `freeingInProgress` buffer depth per thread | `ROBSize × 2` | Squash recovery |

---

## 7. gem5 Deviations

### 7.1 Direct ROB Insertion

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| ROB insertion caller | **Commit** (`commit.cc:1314`, `rob->insertInst()`) | **Rename** (via `rob_insert_*` interface) |
| Forward path | `rename_to_commit` (TimeBuffer read by Commit) | Superseded — `rename_to_iew` is the sole forward path |
| ROB entry allocation timing | After Commit reads from Rename's output buffer | At rename time (same cycle) |
| Rationale | Historical: Commit owns ROB lifecycle | Eliminates one cycle of pipeline latency; reduces window where structural hazards are not yet visible |

**Impact:** Each ROB entry must carry `prev_phys_reg` per destination register
for squash recovery (replacing the history buffer).

### 7.2 History Buffer Removal

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Squash recovery data source | `historyBuffer[tid]` (`std::list<RenameHistory>`) in Rename | ROB walk via `rob_squash_walk_*` interface |
| History buffer population | `historyBuffer[tid].push_front()` at rename time | Removed — ROB entry carries equivalent fields |
| History buffer walk direction | Newest → oldest (push_front, begin() is newest) | Squash point → tail (toward newer entries) |
| Commit reclamation | `removeFromHistory()` walks history buffer, calls `freeList->addReg()` | Commit directly frees via `cmt_fl_free_req_*` signals |
| History buffer deallocation | `historyBuffer[tid].erase(hb_it)` during commit walk | Not applicable — ROB entries are freed when the instruction is removed from the ROB |

**Impact:** Squash recovery latency depends on `SquashWidth` and ROB size.
Rename map checkpointing (Section 5.1 of the parent spec) is recommended for
ROBs larger than 64 entries.

### 7.3 freeingInProgress Ownership

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Buffer location | Rename (`rename.hh:367`) | Rename (population) / Commit (drain) |
| Population | Rename's `doSquash()` (`rename.cc:966`) | Rename during ROB walk (same as gem5) |
| Drain | Rename's `checkSignalsAndUpdate()` when `!robSquashing` (`rename.cc:1366-1377`) | Commit when squash confirmed complete |
| Drain trigger | `!fromCommit->commitInfo[tid].robSquashing` | Internal `squash_in_progress[tid]` flag in Commit (avoids circular dependency) |
| FreeList call | `freeList->addReg()` called by Rename | `cmt_fl_free_req_*` driven by Commit |

**Impact:** Rename no longer needs to drive FreeList return signals. All
FreeList reclamation is consolidated in Commit.

### 7.4 SerializeAfter Handling

| Aspect | gem5 | This Spec (HW Deviation) |
|--------|------|--------------------------|
| Mechanism | Rename marks next instruction as `SerializeBefore` via `serializeAfter()` | Commit asserts `bc_serialize_after_active` signal; IQ holds younger instructions |
| Edge case (`serializeOnNextInst`) | Required — handles last-in-batch `SerializeAfter` | Not required — IQ gating eliminates the need |
| Pipeline impact | Entire pipeline stalls in Rename until ROB drains | Only younger instructions held in IQ; Rename continues |

> A hardware implementation may choose either approach. The gem5 approach
> (SerializeBefore conversion) is simpler but less performant. The
> `bc_serialize_after_active` approach requires IQ modification but avoids
> full-pipeline stalls.

### 7.5 in-flight Counter Elimination

| Aspect | gem5 | This Spec (HW Recommendation) |
|--------|------|-------------------------------|
| Counters | `instsInProgress[tid]`, `loadsInProgress[tid]`, `storesInProgress[tid]` in Rename | Eliminated |
| Free-entry formula | `freeEntries - (inProgress - dispatched)` | Direct read of `bc_free_*_entries` |
| Prerequisite | TimeBuffer pipeline latency creates in-flight gap | Combinational (same-cycle) occupancy readback from IQ/ROB/LSQ |
| SerializeStall condition | `!emptyROB[tid] || instsInProgress[tid]` | `!bc_rob_empty[tid]` (sufficient since no in-flight gap) |

### 7.6 Rename → Commit Forward Path

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Forward interface | `rename_to_commit` (TimeBuffer<RenameStruct> read by Commit) | Superseded — not present |
| Rationale | Commit reads instructions from Rename to insert into ROB | Rename inserts directly; Commit reads from ROB via `Commit↔ROB` interface |

---

## 8. Behavioral Summary (Pseudocode)

### 8.1 tick()

```
procedure tick():
    wroteToTimeBuffer = false
    blockThisCycle = false
    toIEWIndex = 0

    sortInsts()                          // distribute decode output to per-thread queues

    for each active thread tid:
        checkSignalsAndUpdate(tid)       // read backward bus, handle squash/stall
        rename(tid)                      // attempt to rename and forward

    if status_change:
        updateStatus()                   // update global Active/Inactive

    for each active thread tid:
        if doneSeqNum > 0 and not squashing:
            removeFromHistory(doneSeqNum, tid)   // reclaim old phys regs (gem5 flow)

    for each thread tid:
        instsInProgress[tid] -= bc_iq_dispatched[tid]
        loadsInProgress[tid] -= bc_dispatched_to_lq[tid]
        storesInProgress[tid] -= bc_dispatched_to_sq[tid]
```

### 8.2 renameInsts(tid)

```
procedure renameInsts(tid):
    insts_available = count of instructions to process (from skidBuffer if Unblocking, else insts)
    if insts_available == 0: return

    // Structural hazard check (ROB + IQ)
    free_rob = calcFreeROBEntries(tid)
    free_iq  = calcFreeIQEntries(tid)
    min_free = min(free_rob, free_iq)

    if min_free <= 0:
        block(tid); return

    if min_free < insts_available:
        insts_available = min_free
        blockThisCycle = true

    // SerializeOnNextInst handling (gem5 path)
    if serializeOnNextInst[tid]:
        if emptyROB[tid] and instsInProgress[tid] == 0:
            serializeOnNextInst[tid] = false
        else if queue not empty:
            queue.front().setSerializeBefore()

    renamed_count = 0

    while insts_available > 0 and toIEWIndex < renameWidth:
        inst = queue.front()

        // Per-instruction LQ/SQ check (before pop — if check fails,
        // inst stays at front of queue for next cycle)
        if inst.isLoad() and calcFreeLQEntries(tid) <= 0: break
        if (inst.isStore() or inst.isAtomic()) and calcFreeSQEntries(tid) <= 0: break

        queue.pop_front()

        if inst.isSquashed(): continue

        // Physical register availability
        if !renameMap[tid].canRename(inst):
            queue.push_front(inst); break

        // WAW hazard detection for misc regs
        if !inst.isSerializeAfter() and inst.numDestRegs(MiscRegClass) > 0:
            handleMiscRegWaW(inst, tid)

        // SerializeBefore handling
        if inst.isSerializeBefore() and !inst.isSerializeHandled():
            renameStatus[tid] = SerializeStall
            serializeInst[tid] = inst
            blockThisCycle = true; break

        // SerializeAfter handling
        if (inst.isStoreConditional() or inst.isSerializeAfter()) and !inst.isSerializeHandled():
            inst.setSerializeHandled()
            serializeAfter(queue, tid)

        // Rename source and destination registers
        renameSrcRegs(inst, tid)
        renameDestRegs(inst, tid)

        // Update in-flight counters
        if inst.isStore() or inst.isAtomic(): storesInProgress[tid]++
        elif inst.isLoad(): loadsInProgress[tid]++
        renamed_count++

        // Forward to IEW and insert into ROB
        toIEW->insts[toIEWIndex] = inst
        toIEW->size++
        rob_insert(inst, tid)
        toIEWIndex++

        insts_available--

    instsInProgress[tid] += renamed_count

    if blockThisCycle:
        block(tid)
```

### 8.3 doSquash(squash_seq_num, tid)

```
procedure doSquash(squash_seq_num, tid):
    for each ROB entry with seqNum > squash_seq_num (walk at SquashWidth/cycle):
        for each dest register d in entry:
            if phys_dest_reg[d] != prev_phys_reg[d]:
                // Restore rename map
                renameMap[tid].setEntry(archReg[d], prev_phys_reg[d])
                // Buffer for delayed free
                freeingInProgress[tid].append(new_phys_reg[d])
            // Unconditional: mark squashed register as ready in scoreboard
            // (required for fixed-mapping regs where newPhysReg == prevPhysReg)
            scoreboard.setReg(new_phys_reg[d])
```

---

## 9. Statistics

The following performance counters are maintained per-thread:

| Stat | Type | Description |
|------|------|-------------|
| `status[ThreadStatus]` | Vector | Cycles spent in each rename state |
| `renamedInsts` | Scalar | Total instructions renamed |
| `squashedInsts` | Scalar | Squashed instructions skipped by rename |
| `ROBFullEvents` | Scalar | Stall events due to ROB full |
| `IQFullEvents` | Scalar | Stall events due to IQ full |
| `LQFullEvents` | Scalar | Stall events due to LQ full |
| `SQFullEvents` | Scalar | Stall events due to SQ full |
| `fullRegistersEvents` | Scalar | Stall events due to no free physical registers |
| `renamedOperands` | Scalar | Total destination operands renamed |
| `lookups` | Scalar | Total source register rename lookups |
| `intLookups` / `fpLookups` / `vecLookups` / `vecPredLookups` / `matLookups` | Scalar | Per-class source register lookups |
| `committedMaps` | Scalar | Rename history entries committed |
| `undoneMaps` | Scalar | Rename history entries undone by squash |
| `serializing` | Scalar | Serializing instructions handled |
| `tempSerializing` | Scalar | Temporarily serializing instructions handled |
| `skidInsts` | Scalar | Instructions inserted into skid buffers |
| `intReturned` / `fpReturned` | Scalar | Registers returned to integer/FP free lists |
