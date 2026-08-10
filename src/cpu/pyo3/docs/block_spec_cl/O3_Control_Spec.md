# O3 Control — High-Level Block Specification

> **Child specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md), [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md), [ROB_Block_Spec.md](ROB_Block_Spec.md)
> **Sibling specs:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md), [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **gem5 reference:** `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`, `src/cpu/o3/commit.hh`, `src/cpu/o3/commit.cc`, `src/cpu/o3/rename_map.hh`, `src/cpu/o3/rename_map.cc`, `src/cpu/o3/free_list.hh`, `src/cpu/o3/free_list.cc`, `src/cpu/o3/rob.hh`, `src/cpu/o3/rob.cc`

---

## 1. Overview

### 1.1 Scope

This spec describes the **O3 control subsystem**: the pipeline stages and shared resources responsible for register renaming, resource management, program-order tracking, and in-order retirement. It covers the Rename and Commit pipeline stages, plus the shared control resources: RenameMap, FreeList, and ROB.

> **Note:** The Decode stage was previously part of O3 Control but has been moved to the Frontend subsystem. Decode operates on pre-renamed instructions and its early mispredict detection is now internal to Frontend. See [Frontend_Block_Spec.md](Frontend_Block_Spec.md) and [Decode_Block_Spec.md](Decode_Block_Spec.md).

The control subsystem is the **orchestration layer** of the O3 CPU. It does not perform computation or store register values — instead, it manages the metadata that enables correct out-of-order execution: register mappings, resource availability, program order, and precise exception state.

The **Frontend→Control boundary** is at the `decode_to_rename` interface. Instructions entering Control already carry full architectural-level metadata (opClass, register indices, flags) from the Frontend's Decode stage.

### 1.2 Block Hierarchy

```
┌──────────────────────────────────────────────────────────────────────┐
│                          O3 CONTROL                                  │
│                                                                      │
│  ┌──────────┐    ┌──────────┐                                       │
│  │  Rename  │───→│  Commit  │                                       │
│  │          │    │          │                                       │
│  │ - rename │    │ - retire │                                       │
│  │ - struct │    │ - trap   │                                       │
│  │   hazard │    │ - squash │                                       │
│  │ - serial │    │ - intr   │                                       │
│  └────┬─────┘    └────┬─────┘                                       │
│       │               │                                              │
│          ┌────────────┼───────────────┐                              │
│          │            │               │                              │
│          ▼            ▼               ▼                              │
│  ┌────────────┐ ┌──────────┐ ┌──────────────────────────┐          │
│  │ RenameMap  │ │ FreeList │ │          ROB             │          │
│  │            │ │          │ │                          │          │
│  │ arch→phys  │ │ free     │ │ in-order tracking        │          │
│  │ mapping    │ │ phys reg │ │ per-thread circular SRAM │          │
│  │ per-thread │ │ per-class│ │                          │          │
│  │ per-class  │ │ FIFOs    │ │                          │          │
│  └────────────┘ └──────────┘ └──────────────────────────┘          │
│                                                                      │
│  Interfaces:                                                         │
│    decode_to_rename  ← from Frontend                                │
│    rename_to_iew     → to Execution                                 │
│    iew_to_commit     ← from Execution                               │
│    rename_sb_req     → to Scoreboard (in Execution)                  │
│    backward_ctrl     ↔ Backward Control Bus (to Frontend, Execution) │
└──────────────────────────────────────────────────────────────────────┘
```

### 1.3 Pipeline Position

```
  Frontend → [Rename] → IEW → [Commit]
                │        │        │
                ▼        ▼        │
           ┌────────────────────┐ │
           │  Shared Control    │ │
           │  Resources:        │ │
           │  RenameMap         │ │
           │  FreeList          │ │
           │  ROB               │ │
           └────────────────────┘ │
           └── Backward Control Bus ──┘
```

The control stages form a linear pipeline (Rename → Commit) that processes instructions in order. Rename is the entry point, receiving fully decoded instructions from the Frontend's Decode stage via `decode_to_rename`. The shared control resources sit to the side, consulted and updated by the pipeline stages at each step. The backward control bus carries squash signals, stall signals, and resource occupancy counts from downstream stages back to upstream stages (including the Frontend).

### 1.4 Sub-Block Summary

| Block | Role | Key Data Structures |
|-------|------|---------------------|
| **Rename** | Register renaming (arch→phys), structural hazard checking, serialization handling, squash recovery | Per-thread inst queue, skid buffer, history buffer (gem5) / ROB walk (HW) |
| **Commit** | In-order retirement, architectural state update, trap/fault handling, squash initiation, interrupt handling | Per-thread PC, ~~youngestSeqNum~~, trap state |
| **RenameMap** | Arch→phys register mapping table. Speculative map updated by Rename; architectural map updated by Commit | Per-class per-thread SRAM lookup tables |
| **FreeList** | Pool of available physical registers. Allocates on Rename; reclaims on Commit | Per-class FIFO queues |
| **ROB** | Reorder Buffer: in-order tracking of all in-flight instructions. Drives squash recovery and commit ordering | Per-thread circular SRAM ring buffer with head/tail pointers |

> **Update (ADR o3_control 0001, 2026-07-23):** `youngestSeqNum` is struck through in the Commit row above. Per ADR 0001, the ROB owns `rob_youngest_seqnum`; Commit consumes it as an input (see §2.4 ROB → Commit outputs and Commit §1.2). Commit no longer maintains `youngestSeqNum` as its own data structure.

---

## 2. Major Data Structures

### 2.1 Instruction State Through the Control Subsystem

An instruction enters the control subsystem from the Frontend's Decode stage as a `DynInst` carrying the fully decoded pyisa `Instruction` object (opClass, flags, arch register indices, predicted PC). The control subsystem progressively enriches it:

```
DynInst entering Rename (from Frontend Decode):
  ├── staticInst       (pyisa Instruction: opClass, flags: IsLoad, IsStore, IsControl, IsDirectCtrl, ...)
  ├── seqNum           (unique sequence number)
  ├── pc / predPC      (actual and predicted next PC)
  ├── opClass          (from decode_opClass(machInst): 'IntAluOp', 'MemReadOp', etc.)
  ├── numSrcRegs       (from decode_numSrcRegs(machInst))
  ├── numDestRegs      (from decode_numDestRegs(machInst))
  ├── srcRegIdx[]      (from decode_srcRegIdx(machInst): architectural source register indices)
  ├── destRegIdx[]     (from decode_destRegIdx(machInst): architectural destination register indices)
  └── canIssue         (set by Decode if numSrcRegs == 0)

State added by Rename:
  ├── renamedSrcIdx[]  (physical register IDs from RenameMap lookup)
  ├── renamedDestIdx[] (new physical register IDs from FreeList allocation)
  ├── prevDestIdx[]    (previous physical mapping for commit reclamation)
  ├── readySrcIdx[]    (source readiness from Scoreboard query — Scoreboard is in Execution)
  └── ROB walk record  (seqNum, archReg, newPhysReg, prevPhysReg; gem5 keeps these in a RenameHistory buffer, but this spec stores them in ROB entries)

> **Update (ADR o3_control 0005, 2026-07-23):** Per ADR 0005, `prev_phys_reg` was removed from the ROB entry and replaced by a 1-bit `allocated_new` flag per destination. The `prevPhysReg` shown in the walk record above is stale — Commit now derives `prevPhysReg` from `arch_map[arch]` via write-with-acknowledgment (M6 Option B). The ROB walk record is now `(seqNum, archReg, newPhysReg, allocated_new)`.

State consumed by Commit:
  ├── isSquashed()     (set by ROB during squash)
  ├── isExecuted()     (set by Writeback via ROB update)
  ├── getFault()       (set by Writeback if execution faulted)
  └── decoded.IsNonSpeculative / isStoreConditional / decoded.IsBarrier (flags from pyisa Instruction)
```

### 2.2 RenameMap — Register Mapping Tables

The RenameMap maintains the arch→phys mapping for all renameable register classes. It is organized as **per-class, per-thread** direct-mapped SRAM tables:

| Class | SRAM Entries | Entry Width | Notes |
|-------|-------------|-------------|-------|
| Integer | `NumArchIntRegs` | `PhysRegIdWidth` | e.g., 32 entries for RISC-V |
| Float | `NumArchFloatRegs` | `PhysRegIdWidth` | e.g., 32 entries |
| Vector | `NumArchVecRegs` | `PhysRegIdWidth` | e.g., 32 entries |
| VecElem | `NumArchVecElemRegs` | `PhysRegIdWidth` | Derived from VecRegs × elemsPerVec |
| VecPred | `NumArchVecPredRegs` | `PhysRegIdWidth` | |
| Matrix | `NumArchMatRegs` | `PhysRegIdWidth` | |
| CC | `NumArchCCRegs` | `PhysRegIdWidth` | May be 0 (e.g., RISC-V) |
| FFlags | `NumArchFFlagsRegs` (=1) | `PhysRegIdWidth` | 8-bit fcsr composite (frm[7:5]\|fflags[4:0]); ADR 0007 (D9) |
| Misc | **none** | N/A | Fixed identity mapping; not stored in RenameMap |

Three logical views of the mapping state exist:
- **Speculative map** — the active working copy, updated on every `rename()` call. Reflects the most recent rename state including uncommitted instructions.
- **Architectural (commit) map** — updated only when instructions commit via `setEntry()`. Represents the precise architectural state.
- **Checkpoint maps** — periodic snapshots taken at branch points for fast squash recovery. Per ADR 0005, checkpoints are MANDATORY (not an optional hardware optimization); gem5's historyBuffer approach is NOT used. The interval-counter safety net (`SquashCheckpointInterval <= ROBSize`) guarantees the checkpoint CAM never misses.

### 2.3 FreeList — Physical Register Pool

The FreeList manages available physical registers as **per-class FIFO queues**:

| Class | Queue Capacity | Notes |
|-------|---------------|-------|
| Integer | `NumPhysIntRegs` | |
| Float | `NumPhysFloatRegs` | |
| Vector | `NumPhysVecRegs` | |
| VecElem | `NumPhysVecElemRegs` | |
| VecPred | `NumPhysVecPredRegs` | |
| Matrix | `NumPhysMatRegs` | |
| CC | `NumPhysCCRegs` | |
| FFlags | `NumPhysFFlagsRegs` (=64) | 2R+2W SRAM in CSRFileCL (ADR 0007 D9) |
| Misc | N/A | Not in FreeList — fixed identity mapping |

Each queue is a simple circular buffer with head/tail pointers. Allocation (`getReg`) pops from the head; reclamation (`addReg`) pushes to the tail. The queues are **per-class** — an integer destination can only allocate from the integer free list, never from float.

### 2.4 ROB — Reorder Buffer

The ROB is a **per-thread circular SRAM ring buffer** that holds every in-flight instruction in strict program order. Key fields per entry:

> **Update (ADR o3_control 0005, 2026-07-23):** The `prevPhysReg` row in the table below is stale. Per ADR 0005, `prev_phys_reg` was removed from the ROB entry; a 1-bit `allocated_new` flag (set at rename as `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`) was added in its place. Commit now derives `prevPhysReg` from `arch_map[arch]` via write-with-acknowledgment (M6 Option B) rather than reading it from the ROB entry. The `prevPhysReg` row is preserved below for change-history traceability; do NOT add it back.

| Field | Set By | Purpose |
|-------|--------|---------|
| `seqNum` | Fetch | Unique instruction identifier |
| `isSquashed` | Commit (squash) | Marks instruction for discard |
| `isExecuted` | Writeback | Instruction has completed execution |
| `canCommit` | Writeback / Dispatch | Instruction is ready to retire |
| `physDestReg` | Rename | Physical destination register (for commit-time RenameMap update) |
| `prevPhysReg` | Rename | Previous physical mapping (for commit-time FreeList reclamation) |
| `flatDestReg` | Rename | Flattened architectural dest reg (for commit-time RenameMap setEntry) |
| `fault` | Writeback | Execution fault (for trap handling) |
| `branchInfo` | Writeback | Mispredict info (for squash) |

The ROB supports these operations:
- **Insert** (Rename): allocate entry at tail
- **Read head** (Commit): inspect head for commit eligibility
- **Retire** (Commit): dequeue head after successful commit
- **WB update** (Writeback): mark instruction complete
- **Squash** (Commit): invalidate all entries younger than squash point
- **ROB walk** (Rename): sequential read for squash recovery

**ROB → Commit outputs.** These per-thread or head-selected signals feed the commit stage and the backward control bus:

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction payload of the selected thread |
| `rob_head_valid` / `rob_head_ready` | 1 each | Head exists / head can commit |
| `rob_head_valid_per_thread[MaxThreads]` / `rob_head_ready_per_thread[MaxThreads]` | MaxThreads each | Per-thread head status for SMT commit arbitration |
| `rob_retire_count_actual` | log2(commitWidth+1) | Number of entries actually retired |
| `rob_squash_done[MaxThreads]` | MaxThreads | Squash walk complete per thread |
| `rob_free_entries[MaxThreads]` | log2(ROBSize+1) × MaxThreads | Per-thread free entries |
| `rob_is_empty[MaxThreads]` | MaxThreads | Per-thread structural empty |
| `rob_entries_changed[MaxThreads]` | MaxThreads | Drives `bc_used_rob` on the backward bus |
| `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | Per-thread youngest in-flight sequence number. Consumed by Commit for the squash-validation invariant (`squashedSeqNum <= rob_youngest_seqnum`). |

> **Update (ADR o3_control 0001, 2026-07-23):** The `rob_youngest_seqnum[MaxThreads]` row above was missing from this parent table. Per ADR 0001, the ROB owns `rob_youngest_seqnum` (updated at insert and on Commit-driven squash); Commit consumes it as an input. Commit §1.2 and ROB §1.7 already document this signal — this parent table row was added to close the gap.

---

## 3. Data and Instruction Flow

### 3.1 Rename Flow

Rename is the stage where the key control transformation happens — converting architectural register names to physical register names. For each instruction:

**Step 1 — Structural hazard check:**
Verify that ROB, IQ, LQ (for loads), SQ (for stores/atomics), and the FreeList all have sufficient free entries. If any is full, stall and back-pressure Decode.

**Step 2 — Source register renaming:**
For each source register (from `numSrcRegs` / `srcRegIdx[i]`):
- Look up `arch_reg` in the RenameMap → `phys_reg`
- Write `phys_reg` into the `DynInst` as `renamedSrcIdx`
- Query the Scoreboard (in the Execution subsystem): if `phys_reg` is ready, mark the source as ready immediately

**Step 3 — Destination register renaming:**
For each destination register (from `numDestRegs` / `destRegIdx[i]`):
- Allocate a new `phys_reg` from the FreeList (per-class)
- The RenameMap returns `(newPhysReg, prevPhysReg)` — the new mapping and the old one
- Write both into the `DynInst`
- Mark `newPhysReg` as busy on the Scoreboard (`unsetReg` — Scoreboard is in Execution)
- Record the rename in the history buffer (gem5) or ROB entry (HW spec)

**Step 4 — Serialization handling:**
- `SerializeBefore`: stall until ROB is empty, then proceed
- `SerializeAfter`: mark the next instruction as `SerializeBefore`
- WAW on MiscRegs: force `SerializeBefore` if the current mapping is busy (checked via Scoreboard query)

**Step 5 — Forward to IEW:**
Write the fully renamed `DynInst` to the `rename_to_iew` interface.

### 3.2 RenameMap + FreeList Workflow

The two control resources work together during rename. The Scoreboard (in Execution) is also consulted:

```
Rename receives instruction with arch src/dest registers
    │
    ├── For each SOURCE register:
    │       arch_reg ──[RenameMap.lookup()]──→ phys_reg
    │       phys_reg ──[Scoreboard.getReg()]──→ ready? (mark src ready if yes)
    │                                         └── Scoreboard is in Execution
    │
    └── For each DESTINATION register:
            arch_reg ──[RenameMap.rename()]──→ (newPhysReg, prevPhysReg)
                │
                ├── FreeList.getReg(class) → newPhysReg
                ├── RenameMap.map[arch_reg] = newPhysReg
                ├── Scoreboard.unsetReg(newPhysReg)  // mark busy (Scoreboard in Execution)
                └── Record (seqNum, arch_reg, newPhysReg, prevPhysReg)
```

### 3.3 Commit Flow

Commit retires instructions in program order from the ROB head:

**Step 1 — Read ROB head:**
Query the ROB for the head instruction of the selected thread (SMT policy: RoundRobin or OldestReady).

**Step 2 — Check commit eligibility:**
- If squashed: silently retire (remove from ROB, no architectural effect)
- If not executed + non-speculative: broadcast `nonSpecSeqNum` to IEW, stall
- If fault: call `cpu->trap()`, transition to `TrapPending`, schedule trap squash
- If normal + executed: proceed to commit

**Step 3 — Commit the instruction:**
- Update RenameMap: `setEntry(flatDestReg, physDestReg)` — the speculative mapping becomes architectural
- The old physical register (`prevPhysReg`) is freed back to the FreeList
- Update MiscRegs (CSRs) if the instruction writes them
- Retire the ROB head entry
- Broadcast `doneSeqNum` to earlier stages for resource reclamation

**Step 4 — Squash handling:**
Commit is the central squash coordinator. It processes squashes from:
- IEW (branch mispredicts, memory ordering violations)
- Traps (faulting instructions)
- TC writes (external ThreadContext modifications)
- SquashAfter (serializing instructions, drain)

> **Update (2026-06-25-o3c-review-resolutions.md §1.1, 2026-07-23):** Per the review resolutions, TC squash is out of scope (no HW equivalent) and was removed from the §3.7 priority chain in Commit_Block_Spec.md. The "TC writes (external ThreadContext modifications)" bullet above is retained only for documentation; `tcSquash[tid]` is reset to 0 and never set. IEW/trap/SquashAfter remain the live squash sources.

For each squash, Commit validates the squash sequence number (must be older than the youngest valid ROB instruction), calls `rob->squash()`, and broadcasts the squash to all earlier stages via the backward bus.

### 3.4 Squash and Speculative Restore Workflow

When a squash occurs, the control subsystem must restore the RenameMap to the correct pre-squash state and reclaim squashed physical registers. This is a multi-stage process:

> **Note (ADR 0005):** Per ADR 0005, checkpoints are MANDATORY for ALL ROB sizes. Forward replay is the only recovery path. The interval-counter safety net (`SquashCheckpointInterval <= ROBSize`) guarantees CAM never misses.

**Stage 1 — Squash Recovery (3-phase forward replay):**

Stage 1 implements 3-phase forward replay per ADR 0005. `SQ` denotes the squash sequence number (`squashedSeqNum`); `tid` denotes the squashing thread.

**Phase 1 — Checkpoint Restore (1 cycle, RenameMap only; FreeList reconstructed by Phase 3 addReg per ADR 0006):**
1. CAM lookup: parallel search across all `NumCheckpoints` slots for the largest `ckpt_seqNum` where `ckpt_valid[slot]==1` AND `ckpt_tid[slot]==tid` AND `ckpt_seqNum[slot]<=SQ`. The interval-counter safety net guarantees a match (`SquashCheckpointInterval <= ROBSize`).
2. Restore `spec_map` from `ckpt_map[slot]` (RenameMap only; FreeList reconstructed by Phase 3 addReg per ADR 0006).
3. Invalidate bypass write buffer.
4. Invalidate younger checkpoints: for all slots `m` where `ckpt_valid[m]==1` AND `ckpt_tid[m]==tid` AND `ckpt_seqNum[m]>ckpt_seqNum[slot]`, set `ckpt_valid[m]=0` (LIFO for nested mispredict recovery).
5. Record `ckpt_seqNum` of the restored checkpoint for Phase 2 range.

**Phase 2 — Forward Replay of Surviving Entries (`ckpt_seqNum < seqNum <= SQ`, oldest→youngest):**
1. Walk ROB entries `e` where `ckpt_seqNum < e.seqNum <= SQ`, in program order (oldest→youngest).
2. For each surviving entry, for each destination where `allocated_new==1`: `setEntry(arch, newPhysReg)` to `spec_map`.
3. Direction matters: oldest→youngest ensures the youngest surviving rename wins per arch register.
4. Squashed instructions (`seqNum > SQ`) are SKIPPED in Phase 2.
5. NO FIP push, NO scoreboard interaction in Phase 2 (surviving entries' `newPhysReg` stays in-flight).
6. Throttle to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle.

**Phase 3 — Free Collection + Invalidation (`seqNum > SQ`, any direction):**
1. Walk ROB entries `e` where `e.seqNum > SQ` (squashed entries). Direction does NOT matter.
2. For each squashed entry, for each destination where `allocated_new==1`: push `newPhysReg` to FIP via `cmt_fip_write_*`. Mark `is_squashed=1`.
3. Drive `scoreboard.setReg(newPhysReg)` for squashed entries where `allocated_new==1` (Rename-owned, matches gem5 `rename.cc:976`; required for fixed-mapping misc registers).
4. Phase 2 and Phase 3 proceed SIMULTANEOUSLY (disjoint entry regions; Pure Pending-Process Pattern — no port constraint at CL).

The register-reclaim records are written into a per-thread `freeingInProgress` buffer. In this spec the buffer is physically located in **Commit**; Rename populates it via the `cmt_fip_write_*` interface (Phase 3), and Commit drains it to the FreeList via `cmt_fl_free_req_*` when the squash is complete.

**Stage 2 — ROB marks instructions as squashed (multi-cycle):**

Commit calls `rob->squash(squashedSeqNum, tid)`. The ROB walks from tail toward head, marking each instruction with `seqNum > squashedSeqNum` as squashed. This can take multiple cycles if `squashWidth` limits throughput.

**Stage 3 — Commit frees registers after ROB finishes (delayed):**

When the ROB signals `robSquashing = false`, Commit clears its internal `squash_in_progress[tid]` flag and drains that thread's `freeingInProgress` buffer into the FreeList:
```
for each reg in freeingInProgress[tid]:
    cmt_fl_free_req_valid[]  // push reg to FreeList
freeingInProgress[tid].clear()
```

The delay is necessary because squashed instructions may still be executing in IEW and still need their destination registers. Only after the ROB confirms all squashed instructions are invalidated is it safe to recycle those physical registers.

**Stage 4 — Commit retires squashed instructions:**

As squashed instructions reach the ROB head, Commit silently retires them (removes from ROB without architectural effect).

### 3.5 Normal Commit-Time Register Reclamation

Separately from squashes, when instructions commit normally, Commit frees the old physical register (`prevPhysReg`) directly:

```
Commit::commitHead():
    for each dest register:
        renameMap->setEntry(flatDestReg, physDestReg)  // architectural update
        cmt_fl_free_req_valid[]  // push prevPhysReg to FreeList
    rob->retireHead(tid)
```

This is how the FreeList is replenished during normal operation — each committed instruction frees the physical register that was displaced by its destination rename.

---

## 4. Key Events

### 4.1 Register Rename

| Aspect | Description |
|--------|-------------|
| **Trigger** | Instruction arrives from Decode |
| **Pre-condition** | ROB, IQ, LQ/SQ, and FreeList have sufficient free entries |
| **Actions** | Lookup src regs in RenameMap; allocate dest regs from FreeList; update RenameMap; unset Scoreboard (in Execution); record history |
| **Post-condition** | Instruction carries complete physical register mapping; forwarded to IEW |

### 4.2 Structural Hazard Stall

| Aspect | Description |
|--------|-------------|
| **Trigger** | ROB, IQ, LQ, SQ, or FreeList has insufficient free entries for the next instruction |
| **Pre-condition** | Rename is attempting to process an instruction |
| **Actions** | Stall Rename; back-pressure Decode via `bc_rename_block`; Decode absorbs instructions in skid buffer; Decode back-pressures Fetch |
| **Post-condition** | Pipeline stalls until the congested resource frees entries |

### 4.3 Serialization Stall

| Aspect | Description |
|--------|-------------|
| **Trigger** | `SerializeBefore` instruction detected; or WAW hazard on MiscReg |
| **Pre-condition** | Rename is processing the serializing instruction |
| **Actions** | Transition to `SerializeStall` state; wait until ROB is empty and `instsInProgress == 0`; then proceed with rename |
| **Post-condition** | Serializing instruction proceeds only when all prior instructions have drained from the pipeline |

### 4.4 Instruction Commit

| Aspect | Description |
|--------|-------------|
| **Trigger** | ROB head instruction is ready (`canCommit` set, executed, not squashed) |
| **Pre-condition** | No trap pending; no squash in progress; stores written back (for non-speculative ops) |
| **Actions** | Update RenameMap with final mapping; free old physical register; update MiscRegs; retire ROB head; broadcast `doneSeqNum` |
| **Post-condition** | Instruction architecturally committed; resources reclaimed |

### 4.5 Non-Speculative Release

| Aspect | Description |
|--------|-------------|
| **Trigger** | Non-speculative instruction (barrier, store-conditional, atomic, strictly-ordered load) reaches ROB head but has not executed |
| **Pre-condition** | All prior stores have written back |
| **Actions** | Broadcast `nonSpecSeqNum` to IEW; clear `canCommit` on the instruction; IEW releases the instruction for issue |
| **Post-condition** | Instruction executes; when complete, `canCommit` is re-set by writeback; Commit retries |

### 4.6 Squash Initiation

| Aspect | Description |
|--------|-------------|
| **Trigger** | Branch mispredict (IEW), memory violation (IEW), trap/fault (Commit), TC write (external), SquashAfter (Commit) |
| **Pre-condition** | Squash sequence number is valid (older than youngest valid ROB instruction) |
| **Actions** | Commit validates and broadcasts squash; ROB marks instructions as squashed; Rename restores RenameMap and updates Scoreboard; IEW invalidates IQ/LSQ entries; Frontend redirects Fetch to new PC |
| **Post-condition** | Pipeline flushed of all instructions younger than squash point; RenameMap restored to pre-squash state; physical registers queued for reclamation |

> **Update (2026-06-25-o3c-review-resolutions.md §1.1, 2026-07-23):** "TC write (external)" in the Trigger row above is out of scope (no HW equivalent) per the review resolutions and was removed from the §3.7 priority chain in Commit_Block_Spec.md. Retained here for documentation only; `tcSquash[tid]` is reset 0 and never set.

> **Note:** Early PC-relative mispredict detection is now handled internally by the Frontend's Decode stage. It does not broadcast to the backward control bus because the mispredicted branch has not left the Frontend yet. See [Decode_Block_Spec.md](Decode_Block_Spec.md) Section 3.2.

### 4.7 Trap Handling

| Aspect | Description |
|--------|-------------|
| **Trigger** | Faulting instruction reaches ROB head at Commit |
| **Pre-condition** | All prior stores have written back; no prior uncommitted instructions |
| **Actions** | Call `cpu->trap()` to update ISA state (PC, cause register); set `commitStatus = TrapPending`; schedule trap squash event after `trapLatency` cycles |
| **Post-condition** | Pipeline squashed; execution resumes at trap handler PC |

---

## 5. Relationship to Execution and Frontend

### 5.1 Control ↔ Execution

The control subsystem feeds renamed instructions into the execution subsystem and receives completion/exception signals back. The Scoreboard (in Execution) is accessed by Rename for `unsetReg` (mark busy at allocation) and `getReg` (source readiness query):

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `rename_to_iew` | Control → Execution | Renamed instructions with physical register mappings |
| `iew_to_commit` | Execution → Control | Writeback completion, mispredict, memory violation |
| `rename_sb_req` | Control → Scoreboard | Mark destination register busy (unsetReg at allocation) |
| `wb_rob_update` | Execution → Control | ROB completion status update |
| Backward bus | Control → Execution | Squash signals, `nonSpecSeqNum`, free entry counts |

### 5.2 Control ↔ Frontend

The control subsystem sends squash and stall signals to the frontend via the backward bus. Decode-originated signals (early mispredict, block/unblock) are now internal to the Frontend and no longer appear on the backward bus.

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `decode_to_rename` | Frontend → Control | Fully decoded instructions from Frontend Decode (Frontend→Control boundary) |
| `toFetch.commitInfo` | Commit → Frontend | Squash signals, `doneSeqNum`, PC redirect |
| `toFetch.renameInfo` | Rename → Frontend | Rename stall signals (block/unblock) |

### 5.3 Backward Control Bus

The backward control bus is the central communication channel from downstream stages back to upstream stages. It carries:

| Signal | Source | Consumers | Purpose |
|--------|--------|-----------|---------|
| `squash` | Commit | Frontend (Fetch), Rename, IEW | Initiate pipeline flush |
| `robSquashing` | Commit | Frontend (Fetch), Rename, IEW | Multi-cycle squash in progress |
| `doneSeqNum` | Commit | Rename, IEW | Committed sequence number for resource reclamation |
| `nonSpecSeqNum` | Commit | IEW | Release non-speculative instruction |
| `freeROBEntries` | Commit | Rename | ROB capacity for structural hazard check |
| `freeIQEntries` | IEW | Rename | IQ capacity for structural hazard check |
| `freeLQEntries` / `freeSQEntries` | IEW | Rename | LSQ capacity for structural hazard check |
| `block` / `unblock` | Rename, IEW | Frontend (Decode) | Backpressure signals (Rename stall → Decode skid buffer) |
| `branchMispredict` | Commit | Frontend (Fetch) | Late mispredict redirect |

> **Note:** Decode-originated backward bus signals (`decodeInfo.squash`, `decodeInfo.block/unblock`, `branchMispredict` from Decode) have been removed. Early mispredict detection is now internal to the Frontend. The `block`/`unblock` signals from Rename now go to Frontend's Decode stage (via the backward bus) rather than to a Decode stage within Control.
