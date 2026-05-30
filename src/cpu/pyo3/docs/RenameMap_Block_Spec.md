# RenameMap — Block-Level Specification

**Block:** RenameMap (Unified Rename Map)
**Scope:** Architectural-to-physical register mapping for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.13, 3.3.1, 3.3.13, 3.3.14, 5.1)

---

## 1. Block Overview

The RenameMap maintains the mapping from architectural (logical) register identifiers to physical register identifiers. It is the central data structure that enables register renaming — the mechanism that eliminates false dependencies (WAR, WAW) by giving each producer a unique physical destination register.

The block is organized as an array of per-class, per-thread mapping tables. Each table is a direct-mapped SRAM indexed by architectural register number, storing the physical register ID of the current mapping. Three logical views of the mapping state exist:

- **Speculative map** — the active working map, updated on every `rename()` call. This reflects the most recent rename state including uncommitted instructions.
- **Architectural (commit) map** — a shadow copy updated only when instructions commit via `setEntry()`. Represents the last known-good state. Used as the base for checkpoint creation.
- **Checkpoint maps** — periodic snapshots of the speculative map taken at branch prediction points. On squash, the nearest checkpoint is restored, eliminating the need to walk the entire ROB to reconstruct the rename map.

The RenameMap block is **not** a pipeline stage — it is a shared resource accessed by the Rename stage (for `rename()` and `lookup()`) and the Commit stage (for `setEntry()` at commit and squash recovery). In gem5, this is implemented as `UnifiedRenameMap` wrapping an array of `SimpleRenameMap` instances ([rename_map.hh](file:///home/cp/gem5/src/cpu/o3/rename_map.hh)).

---

## 2. Detailed Functionality

### 2.1 Per-Class Rename Maps

The `UnifiedRenameMap` contains `CCRegClass + 1` (= 7) independent `SimpleRenameMap` instances — one per **renameable** register class. `MiscRegClass` is excluded because misc registers use a fixed identity mapping (see Section 2.4).

| Index | Class | Enum Value | Renameable | FreeList Backed | Storage |
|-------|-------|------------|------------|-----------------|---------|
| 0 | `IntRegClass` | 0 | Yes | Yes | SRAM map table |
| 1 | `FloatRegClass` | 1 | Yes | Yes | SRAM map table |
| 2 | `VecRegClass` | 2 | Yes | Yes | SRAM map table |
| 3 | `VecElemClass` | 3 | Yes | Yes | SRAM map table |
| 4 | `VecPredRegClass` | 4 | Yes | Yes | SRAM map table |
| 5 | `MatRegClass` | 5 | Yes | Yes | SRAM map table |
| 6 | `CCRegClass` | 6 | Yes | Yes | SRAM map table |
| 7 | `MiscRegClass` | 7 | No | No | Fixed identity mapping |

Each renameable-class SRAM table has `NumArchRegs` entries, each `PhysRegIdWidth` bits wide. The `MiscRegClass` table is **not** stored in the RenameMap — misc registers use a fixed architectural-to-physical identity mapping provided by the `PhysRegFile` (see Section 2.4).

**Source:** [rename_map.hh:L171](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L171) — `std::array<SimpleRenameMap, CCRegClass + 1> renameMaps` in `UnifiedRenameMap`.

### 2.2 `rename()` — Allocate and Remap

Allocates a new physical register from the FreeList for the destination architectural register and updates the speculative map. Returns both the new and previous physical register IDs.

```
rename(arch_reg):
    if !arch_reg.isRenameable():
        // Misc register — no FreeList allocation (see Section 2.4)
        phys_reg ← lookup(arch_reg)
        if !phys_reg.isAlwaysReady():
            phys_reg.setNumPinnedWrites(arch_reg.getNumPinnedWrites())
            phys_reg.setNumPinnedWritesToComplete(arch_reg.getNumPinnedWrites() + 1)
        return (phys_reg, phys_reg)   // new == prev, identity mapping

    // Renameable register — delegate to class-specific SimpleRenameMap
    return renameMaps[arch_reg.classValue()].rename(arch_reg)
```

The per-class `SimpleRenameMap::rename()`:

```
SimpleRenameMap::rename(arch_reg):
    prev_reg ← map[arch_reg.index()]

    if arch_reg.is(InvalidRegClass):
        return (prev_reg, prev_reg)

    if prev_reg.getNumPinnedWrites() > 0:
        // Register is pinned — do not allocate new phys reg
        renamed_reg ← prev_reg
        renamed_reg.decrNumPinnedWrites()
    else:
        renamed_reg ← freeList.getReg()      // allocate from FreeList
        map[arch_reg.index()] ← renamed_reg   // update speculative map
        renamed_reg.setNumPinnedWrites(arch_reg.getNumPinnedWrites())
        renamed_reg.setNumPinnedWritesToComplete(arch_reg.getNumPinnedWrites() + 1)

    return (renamed_reg, prev_reg)
```

**Behavior summary:**

| Condition | Action | FreeList | Map Update |
|-----------|--------|----------|------------|
| Misc register | Identity mapping, return same phys for new and prev | None | None |
| InvalidRegClass | Identity mapping | None | None |
| Pinned register (`numPinnedWrites > 0`) | Reuse current mapping, decrement pin counter | None | None |
| Normal renameable register | Allocate new phys reg from FreeList | Pop from class queue | Write `map[arch_reg] ← new_phys` |

**Source:** [rename_map.cc:L71-L104](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L71-L104) (`SimpleRenameMap::rename()`), [rename_map.hh:L205-L222](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L205-L222) (`UnifiedRenameMap::rename()`).

### 2.3 `lookup()` — Read Current Speculative Mapping

Returns the physical register currently mapped to the given architectural register. Purely combinational read from the speculative map table.

```
lookup(arch_reg):
    if arch_reg.classValue() == InvalidRegClass:
        return invalidPhysRegId

    if arch_reg.classValue() == MiscRegClass:
        return regFile.getMiscRegId(arch_reg.index())   // fixed identity mapping

    return renameMaps[arch_reg.classValue()].map[arch_reg.index()]
```

**Source:** [rename_map.hh:L231-L243](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L231-L243) (`UnifiedRenameMap::lookup()`).

### 2.4 Misc Register Handling

Misc registers (`MiscRegClass`) are **not** renamed. They use a fixed identity mapping: the architectural register index maps directly to a corresponding `PhysRegId` entry in the `PhysRegFile`'s misc register ID array. No FreeList allocation occurs, and the speculative map table is never updated.

**Why no rename:** Misc registers (control/status registers like CSRs) are inherently serializing in most ISAs. Two concurrent writes to the same CSR would create a WAW hazard that cannot be resolved by physical register renaming (since the physical register is always the same). Instead, serialization at the Rename stage (via `SerializeBefore`) prevents concurrent in-flight writes. See Section 2.6.

**Misc register data path:** The actual data values for misc registers live in the `ThreadContext` (CSR register file), NOT in the `PhysRegFile`. The RenameMap only provides the `PhysRegId` for scoreboard tracking. Data reads/writes go through a separate CSR access path (`ThreadContext::readMiscReg()` / `setMiscReg()`), and updates happen only at commit time via `updateMiscRegs()`.

**Three behaviors when `rename()` encounters a misc register:**

1. **`isAlwaysReady() == true` (serializing fixed-mapping):** Returns `(phys_reg, phys_reg)` with no pinned-writes bookkeeping. Scoreboard's `setReg()` short-circuits for these registers. Examples: ARM NZCV condition flags (default `serializing(true)`).

2. **`isAlwaysReady() == false` (non-serializing fixed-mapping):** Returns `(phys_reg, phys_reg)` with pinned-writes bookkeeping set on the `phys_reg` (see Section 2.5). Examples: ARM `ID_PFR0_EL1` read-only ID registers.

3. **`setEntry()` called for misc register:** Asserts that `phys_reg == lookup(arch_reg)` (the mapping cannot change), then returns immediately — a no-op.

**Source:** [rename_map.hh:L237-L241](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L237-L241) (lookup), [rename_map.hh:L256-L264](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L256-L264) (setEntry guard).

### 2.5 Pinned-Writes Bookkeeping

Pinned writes prevent a physical register's scoreboard entry from being marked ready until all expected writes have completed. This is essential for multi-register destination instructions (e.g., ARM `LDP` loading two registers from memory) and for non-`isAlwaysReady()` misc registers.

**Pinned-writes fields on each `PhysRegId`:**

| Field | Width | Description |
|-------|-------|-------------|
| `numPinnedWrites` | `log2(MaxPinnedWrites+1)` | Number of remaining writes before this register can be marked ready. Decremented on each writeback. |
| `numPinnedWritesToComplete` | `log2(MaxPinnedWrites+1)` | Total expected writes (including the current one). Set at rename time. The Scoreboard update is gated until `numPinnedWritesToComplete == 0`. |

**When pinned-writes counters are set:**

| Event | `numPinnedWrites` | `numPinnedWritesToComplete` |
|-------|-------------------|-----------------------------|
| Normal rename (renameable reg) | `arch_reg.getNumPinnedWrites()` | `arch_reg.getNumPinnedWrites() + 1` |
| Misc reg rename (non-`isAlwaysReady`) | `arch_reg.getNumPinnedWrites()` | `arch_reg.getNumPinnedWrites() + 1` |
| Pinned register (already in-flight, `numPinnedWrites > 0`) | Decrement by 1 (no new allocation) | Unchanged |

**When pinned-writes counters are consumed:**

- **Writeback:** The writeback path decrements `numPinnedWritesToComplete`. The Scoreboard's `wb_sb_set_req_valid` is asserted only when `numPinnedWritesToComplete == 0` (the last pinned write). See Section 3.3.10 of the parent spec.
- **Squash recovery:** The Scoreboard's `setReg()` restores readiness for squashed registers. For non-`isAlwaysReady` misc regs, this is the only mechanism that clears the in-flight state (since they are not recycled like renameable regs).

**Source:** [rename_map.hh:L211-L215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215), [rename_map.cc:L82-L96](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L82-L96).

### 2.6 WAW Hazard Detection for Fixed-Mapping Registers

Because misc registers have a fixed mapping (`newPhysReg == prevPhysReg`), two in-flight instructions writing the same misc register would both target the same physical register. The IQ's dependency tracking (which uses physical register IDs) cannot distinguish the two producers, leading to a WAW (Write-After-Write) hazard.

**Detection mechanism:** At rename time, when an instruction has a non-serializing fixed-mapping register as a destination, the Rename stage queries the Scoreboard to check if a prior write to that register is still in-flight (scoreboard entry not ready). If so, the instruction is forced to serialize:

```
handleMiscRegWaW(inst):
    for each destination register d of inst:
        if d is a non-serializing fixed-mapping register:
            if !scoreboard.isReady(d.phys_reg):
                inst.setSerializeBefore(true)   // stall until ROB drains
                break
```

**Effect of `SerializeBefore`:** The instruction stalls in Rename until the ROB is empty (`bc_rob_empty` asserted), ensuring no other in-flight instructions exist. This guarantees that the previous write has completed before the new one proceeds.

**Why only non-serializing fixed-mapping regs:** Serializing fixed-mapping regs (where `isAlwaysReady() == true`) already serialize by definition — the Scoreboard short-circuits for them, and the pipeline is already stalled. Only non-serializing fixed-mapping regs (where `isAlwaysReady() == false` but `isFixedMapping() == true`) need explicit WAW detection. Example: ARM `TPIDR_EL0/EL1/EL2/EL3` thread-pointer registers.

**Source:** `handleMiscRegWaW()` at [rename.cc:1174-1203](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1174-L1203). See also Section 3.3.1 of the parent spec, "Note on WAW hazard detection."

### 2.7 `canRename()` — Capacity Check

Before issuing a `rename()` call, the Rename stage checks whether enough free physical registers are available for the instruction's destination registers:

```
canRename(inst):
    for each renameable register class c in 0..CCRegClass:
        if inst.numDestRegs(c) > renameMaps[c].numFreeEntries():
            return false
    return true
```

The check iterates over each renameable register class (`IntRegClass` through `CCRegClass`), comparing the instruction's per-class destination count against the per-class free entry count. `MiscRegClass` is excluded since misc registers are not renamed. Note: `UnifiedRenameMap` also exposes a `minFreeEntries()` method that returns the minimum across all classes, but `canRename()` uses the per-class comparison to avoid false stalls when one class has fewer free entries than others but the instruction does not need registers from that class. If the check fails, Rename stalls until registers are freed by Commit.

**Source:** [rename_map.cc:L119-L129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L119-L129).

### 2.8 Speculative vs Architectural Map

#### Speculative Map

The speculative map is the active mapping table, updated by:
- **`rename()`** — on every renamed instruction, mapping `arch_reg → new_phys_reg`.
- **`setEntry()`** — during squash recovery, restoring `arch_reg → prev_phys_reg` for squashed instructions.
- **`setEntry()`** — during commit, updating `arch_reg → committed_phys_reg` (same effect as `rename()` for committed state, but without FreeList allocation).

The speculative map may contain mappings for instructions that have not yet committed. On a squash, these mappings must be undone.

#### Architectural (Commit) Map

The architectural map is a shadow copy of the speculative map, updated **only** by Commit's `setEntry()` calls. It reflects the last committed state for each architectural register. This map serves as:
- The base state for checkpoint creation (checkpoints are taken from the speculative map, but the architectural map provides the guaranteed-correct fallback).
- A verification anchor — after squash recovery, the speculative map's committed-prefix entries should match the architectural map.

**HW implementation note:** In gem5, there is no explicit architectural map — Commit updates the speculative map directly via `setEntry()`. A hardware implementation should maintain a separate architectural map to enable fast checkpoint restore and simplify squash verification. The architectural map requires one read port (for checkpoint creation) and one write port (for commit updates), both `NumArchRegs × NumRegClasses × PhysRegIdWidth` bits wide.

### 2.9 Checkpoint Save/Restore for Squash Recovery

#### Motivation

Without checkpointing, squash recovery requires walking the ROB from the squash point to the tail, issuing `setEntry()` for every squashed instruction's destination registers. For a 256-entry ROB with `SquashWidth = 1`, this takes 256 cycles during which the entire pipeline is stalled. Checkpointing bounds this latency.

#### Checkpoint Save

A checkpoint is a snapshot of the entire speculative rename map: `NumRegClasses` tables × `NumArchRegs` entries × `PhysRegIdWidth` bits per entry. Checkpoints are saved at branch prediction points (when a branch instruction passes through Rename).

**Save trigger:** A checkpoint is taken when a branch instruction is renamed, or at fixed intervals of `SquashCheckpointInterval` instructions (whichever comes first).

**Save operation:** Copy the current speculative map into the next free checkpoint slot (circular buffer of checkpoint slots).

```
checkpoint_save(speculative_map):
    slot ← next_free_checkpoint_slot()
    for c in 0..NumRegClasses-1:
        for a in 0..NumArchRegs-1:
            slot.map[c][a] ← speculative_map[c].map[a]
    slot.seqNum ← current_rename_seqnum
    slot.valid ← true
```

**Checkpoint area cost:** `NumCheckpoints × NumRegClasses × NumArchRegs × PhysRegIdWidth` bits. With `NumCheckpoints = 8`, `NumRegClasses = 7`, `NumArchRegs = 64`, `PhysRegIdWidth = 9`: 8 × 7 × 64 × 9 = 32,256 bits ≈ 4 KB.

#### Checkpoint Restore (Squash Recovery)

On a squash at sequence number `SQ`:

1. **Find the nearest checkpoint** with `checkpoint.seqNum ≤ SQ`. This is a CAM lookup on the checkpoint sequence numbers.
2. **Restore the speculative map** from that checkpoint (combinational or multi-cycle depending on implementation).
3. **Walk the ROB** from the checkpoint's sequence number to `SQ`, issuing `setEntry()` for each entry's `prevPhysReg`. This walk covers only the gap between the checkpoint and the squash point — typically 0–32 instructions instead of the full ROB.
4. **Populate `freeingInProgress`** during the walk for all entries from `SQ` to the ROB tail (these are the squashed instructions whose `newPhysReg` must eventually be freed).

```
checkpoint_restore(squash_seqnum):
    // Step 1: Find nearest checkpoint
    best ← find_checkpoint_nearest_to(squash_seqnum)

    // Step 2: Restore speculative map from checkpoint
    for c in 0..NumRegClasses-1:
        for a in 0..NumArchRegs-1:
            speculative_map[c].map[a] ← best.map[c][a]

    // Step 3: Walk ROB from best.seqNum+1 to squash_seqnum
    //         (undo mappings between checkpoint and squash point)
    for each ROB entry e where best.seqNum < e.seqNum ≤ squash_seqnum:
        for d in 0..e.num_dests-1:
            if e.new_phys_reg[d] != e.prev_phys_reg[d]:
                rmap_set_req(e.arch_reg[d], e.prev_phys_reg[d])

    // Step 4: Populate freeingInProgress from squash_seqnum to ROB tail
    for each ROB entry e where e.seqNum > squash_seqnum:
        for d in 0..e.num_dests-1:
            if e.new_phys_reg[d] != e.prev_phys_reg[d]:
                freeingInProgress.push(e.new_phys_reg[d])
```

**Recovery latency:** Checkpoint restore (combinational or 1–2 cycles) + gap walk (`(SQ - checkpoint.seqNum) / SquashWidth` cycles) + `freeingInProgress` walk (can be done in parallel or lazily in background). Worst case: `SquashCheckpointInterval / SquashWidth` cycles for the gap walk, independent of ROB size.

**Source:** Parent spec Section 5.1, "Rename map checkpointing (recommended)."

### 2.10 ROB-Based Squash Recovery (Without Checkpoint — Fallback)

For ROBs ≤ 64 entries where checkpointing is optional, squash recovery can use a full ROB walk:

1. Walk the ROB from the squash point sequence number toward the tail, at `SquashWidth` entries per cycle.
2. For each entry with `seqNum > squashSeqNum`, issue `rmap_set_req(archReg, prevPhysReg)` for all destination registers where `newPhysReg != prevPhysReg`.
3. Simultaneously push squashed `newPhysReg` values into `freeingInProgress`.
4. Stall Rename until the walk completes.

This is the pure ROB-walk approach (Option 2 from Section 5.1). Recovery latency is `(ROB_entries_beyond_squash_point) / SquashWidth` cycles.

**Source:** Parent spec Section 3.3.14, "Proposed ROB-based squash recovery algorithm."

---

## 3. Interfaces

All signal interfaces are defined in the parent spec (Sections 3.3.1, 3.3.13). This section consolidates them from the RenameMap perspective.

### 3.1 Rename ↔ RenameMap (Section 3.3.1 of Parent Spec)

#### 3.1.1 Rename → RenameMap (Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_req_valid` | 1 | Rename → RenameMap | Combinational | Request a rename operation |
| `rmap_rename_arch_reg` | `RegIdWidth` | Rename → RenameMap | Combinational | Architectural register to rename |
| `rmap_lookup_req_valid` | 1 | Rename → RenameMap | Combinational | Request a lookup |
| `rmap_lookup_arch_reg` | `RegIdWidth` | Rename → RenameMap | Combinational | Architectural register to look up |
| `rmap_set_req_valid` | 1 | Rename → RenameMap | Combinational | Request to set a mapping (squash recovery) |
| `rmap_set_arch_reg` | `RegIdWidth` | Rename → RenameMap | Combinational | Architectural register |
| `rmap_set_phys_reg` | `PhysRegIdWidth` | Rename → RenameMap | Combinational | Physical register to map to |

#### 3.1.2 RenameMap → Rename (Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_resp_valid` | 1 | RenameMap → Rename | Combinational | Rename result valid |
| `rmap_rename_new_phys_reg` | `PhysRegIdWidth` | RenameMap → Rename | Combinational | New physical register (just allocated) |
| `rmap_rename_prev_phys_reg` | `PhysRegIdWidth` | RenameMap → Rename | Combinational | Previous physical register (to be freed at commit) |
| `rmap_lookup_resp_valid` | 1 | RenameMap → Rename | Combinational | Lookup result valid |
| `rmap_lookup_phys_reg` | `PhysRegIdWidth` | RenameMap → Rename | Combinational | Current physical register mapping |
| `rmap_set_resp_done` | 1 | RenameMap → Rename | Combinational | Set mapping acknowledged |

#### 3.1.3 Operations Supported

| Operation | Request Signals | Response Signals | Description |
|-----------|----------------|-----------------|-------------|
| **rename** | `rmap_rename_req_valid`, `rmap_rename_arch_reg` | `rmap_rename_resp_valid`, `rmap_rename_new_phys_reg`, `rmap_rename_prev_phys_reg` | Allocate new phys reg, return old→new pair, update speculative map |
| **lookup** | `rmap_lookup_req_valid`, `rmap_lookup_arch_reg` | `rmap_lookup_resp_valid`, `rmap_lookup_phys_reg` | Read current speculative mapping (combinational) |
| **setEntry** (squash) | `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` | `rmap_set_resp_done` | Override mapping during squash recovery |

#### 3.1.4 gem5 Function Call Mapping

| gem5 Call | Signals | Source |
|-----------|---------|--------|
| `renameMap->rename(arch_reg)` → `{newPhys, prevPhys}` | `rmap_rename_req/resp` | [rename_map.hh:L205-L222](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L205-L222) (`UnifiedRenameMap::rename()`, inline; delegates to [rename_map.cc:L71-L104](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L71-L104) `SimpleRenameMap::rename()` for renameable regs) |
| `renameMap->lookup(arch_reg)` → `phys_reg` | `rmap_lookup_req/resp` | [rename_map.hh:L231-L243](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L231-L243) (`UnifiedRenameMap::lookup()`, inline) |
| `renameMap->setEntry(arch_reg, phys_reg)` | `rmap_set_req/resp` | [rename_map.hh:L253-L267](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L253-L267) (`UnifiedRenameMap::setEntry()`, inline) |

### 3.2 Commit ↔ RenameMap (Section 3.3.13 of Parent Spec)

#### 3.2.1 Commit → RenameMap (Update Committed Mapping)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_req_valid` | 1 | Commit → RenameMap | Combinational | Set committed mapping (one request per dest register) |
| `cmt_map_arch_reg` | `RegIdWidth` | Commit → RenameMap | Combinational | Architectural register (flattened index across all register classes) |
| `cmt_map_phys_reg` | `PhysRegIdWidth` | Commit → RenameMap | Combinational | Physical register (committed mapping) |

#### 3.2.2 RenameMap → Commit (Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_ack` | 1 | RenameMap → Commit | Combinational | Set mapping acknowledged |

#### 3.2.3 Commit Update Granularity

In gem5, Commit updates the rename map by iterating over **all destination registers** of the committing instruction ([commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265)):

```cpp
for (int i = 0; i < head_inst->numDestRegs(); i++) {
    renameMap[tid]->setEntry(head_inst->flattenedDestIdx(i),
                             head_inst->renamedDestIdx(i));
}
```

A hardware implementation must support updating up to `MaxDestRegs` rename map entries per cycle, or pipeline the updates across multiple cycles. The `cmt_map_set_req_valid` / `cmt_map_arch_reg` / `cmt_map_phys_reg` signals are replicated `MaxDestRegs` times (or time-multiplexed).

**Note on misc register commits:** For misc register destinations, `setEntry()` is a no-op (the mapping is fixed). The assert `phys_reg == lookup(arch_reg)` must hold. A hardware implementation may omit the `setEntry()` call for misc register destinations at commit time.

#### 3.2.4 gem5 Function Call Mapping

| gem5 Call | Signals | Source |
|-----------|---------|--------|
| `renameMap[tid]->setEntry(archReg, physReg)` | `cmt_map_set_req/ack` | [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265) |

### 3.3 Squash Recovery — ROB Walk → RenameMap (Section 3.3.4 of Parent Spec)

During squash recovery, Rename walks the ROB and issues `setEntry()` calls to restore the rename map. The ROB provides the walk data; Rename drives the `rmap_set_req_*` signals to the RenameMap.

#### 3.3.1 ROB → Rename (Walk Response, consumed by RenameMap via Rename)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | `SquashWidth` | Walk entry is valid |
| `rob_squash_walk_seqnum[SquashWidth]` | `SeqNumWidth × SquashWidth` | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | `log2(MaxDestRegs+1) × SquashWidth` | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | `RegIdWidth × SquashWidth × MaxDestRegs` | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | Walk complete |

#### 3.3.2 Squash Recovery Data Flow

```
ROB walk response ──► Rename (squash controller)
                         │
                         ├──► rmap_set_req(archReg, prevPhysReg) ──► RenameMap
                         │       (restore speculative map)
                         │
                         └──► freeingInProgress.push(newPhysReg)
                                 (delayed register reclamation)
```

#### 3.3.3 Guard Condition

The `rmap_set_req` is issued **only** when `newPhysReg != prevPhysReg` for each destination register. This skips misc/zero registers where no actual rename occurred. Similarly, only entries passing this guard are pushed to `freeingInProgress`.

Source: gem5's equivalent guard at [rename.cc:957](file:///home/cp/gem5/src/cpu/o3/rename.cc#L957): `if (hb_it->newPhysReg != hb_it->prevPhysReg)`.

---

## 4. Timing

### 4.1 Operation Latencies

| Operation | Latency | Description |
|-----------|---------|-------------|
| **`lookup()`** | Combinational (0 cycles) | SRAM read: `map[arch_reg.index()]`. Result available same cycle. |
| **`rename()`** | Combinational (0 cycles) | The rename response (`new_phys_reg`, `prev_phys_reg`) is available combinationally in the same cycle: SRAM read (get `prev_reg`) and FreeList pop happen in parallel. The SRAM write to update the speculative map (`map[arch_reg] ← new_phys`) is **registered** — it takes effect at the next cycle boundary. This means a subsequent `lookup()` for the same `arch_reg` will not see the new mapping until the following cycle. |
| **`setEntry()`** | Combinational (0 cycles) | SRAM write. Takes effect same cycle. Used for squash recovery and commit updates. |
| **`checkpoint_save()`** | 1 cycle (registered) | Copy entire speculative map to checkpoint SRAM. Pipelined — does not stall rename. |
| **`checkpoint_restore()`** | 1–2 cycles | Copy checkpoint back to speculative map. During this time, Rename is stalled. |

### 4.2 Port Requirements per Cycle

| Operation | Read Ports | Write Ports | Notes |
|-----------|------------|-------------|-------|
| `rename()` (up to `MaxWidth` instructions) | `MaxWidth × MaxDestRegs` | `MaxWidth × MaxDestRegs` | Each instruction reads sources (via `lookup`) and writes destinations (via `rename`). Source lookups are reads only. |
| `lookup()` (source register reads) | `MaxWidth × MaxSrcRegs` | 0 | All source register lookups for the rename bundle. |
| Commit `setEntry()` | 0 | `MaxDestRegs` | One commit per cycle, up to `MaxDestRegs` destination updates. |
| Squash `setEntry()` (ROB walk) | 0 | `SquashWidth × MaxDestRegs` | ROB walk issues `setEntry` for multiple entries per cycle. |
| **Total** | `(MaxWidth × MaxSrcRegs) + (MaxWidth × MaxDestRegs)` | `(MaxWidth × MaxDestRegs) + MaxDestRegs + (SquashWidth × MaxDestRegs)` | Worst case: rename + commit + squash all active. |

**HW implementation note:** Since `rename()` and `setEntry()` can conflict on the same SRAM entry (same `arch_reg` index) in the same cycle, priority arbitration is needed. Squash recovery `setEntry()` has highest priority (Rename is stalled during squash, so rename-path writes are inactive). Commit `setEntry()` has next priority (commit updates are non-speculative and must not be lost). Rename-path writes have lowest priority.

### 4.3 Critical Path

The rename critical path (from Section 5.6 of the parent spec) is:

```
Read map table (lookup sources) ──► Allocate FreeList (dest regs) ──►
Check Scoreboard readiness ──► Check structural hazards ──►
Write map table (update speculative map)
```

The map table read + FreeList allocation + structural hazard comparison dominate. Mitigations:
- Pre-compute structural hazard checks from previous cycle's occupancy values.
- Pipeline rename across 2 cycles (rename + dispatch).
- Use register caching to reduce map table port pressure.

---

## 5. Data Structure

### 5.1 Per-Thread Speculative Map

```
speculative_map[MaxThreads][NumRegClasses] → SimpleRenameMap {
    map: array[NumArchRegs] of PhysRegIdWidth-bit entries   // SRAM
    freeList: pointer to SimpleFreeList (per-class)          // combinational dependency
}
```

**Total SRAM:** `MaxThreads × NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth` bits.
Example: 4 threads × 7 classes × 64 arch regs × 9 bits = 16,128 bits ≈ 2 KB.

### 5.2 Per-Thread Architectural Map

```
architectural_map[MaxThreads][NumRegClasses] → array[NumArchRegs] of PhysRegIdWidth-bit entries
```

Updated only by Commit's `setEntry()`. Same size as speculative map.

### 5.3 Checkpoint Storage

```
checkpoint_buffer[NumCheckpoints] → {
    map[NumRegClasses_renameable][NumArchRegs]: PhysRegIdWidth-bit entries
    seqNum: SeqNumWidth bits
    tid: ThreadIdWidth bits
    valid: 1 bit
}
```

**NumCheckpoints** must be ≥ number of in-flight branches that can trigger a checkpoint. For per-branch checkpointing with `ROBSize` up to 512 and an average branch density of 1 per 5 instructions: `NumCheckpoints ≈ ROBSize / 5 ≈ 64–128`. A practical minimum is 8–16 for most workloads.

### 5.4 `freeingInProgress` Buffer

```
freeingInProgress[MaxThreads] → FIFO of PhysRegIdWidth-bit entries
    depth: FreeInProgressBufDepth (= ROBSize × 2)
```

Populated by Rename during squash recovery. Drained by Commit when squash completes. See Section 3.3.14 of the parent spec.

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Constraints |
|-----------|-------------|---------------|-------------|
| `NumArchRegs` | Architectural registers per class | 32–64 | ISA-defined. Determines SRAM map table depth. |
| `NumPhysRegs` | Physical registers per class | 256–512 | Must be > `NumArchRegs` to exploit renaming. Determines `PhysRegIdWidth`. |
| `NumRegClasses` | Total register classes (including MiscRegClass) | 8 | Fixed by ISA. Renameable classes = `NumRegClasses - 1`. |
| `PhysRegIdWidth` | Bits per physical register ID | `ceil(log2(NumPhysRegs))` | 8–10 bits typical. |
| `RegIdWidth` | Bits per architectural register ID | `ceil(log2(NumArchRegs × NumRegClasses))` | 8–10 bits typical. Flattened across all classes. |
| `MaxThreads` | Hardware threads | 1–4 | Each thread has independent speculative + architectural maps. |
| `MaxWidth` | Maximum rename width (instructions/cycle) | 4–8 | Determines number of parallel SRAM read/write ports. |
| `MaxDestRegs` | Max destination registers per instruction | 2–4 | Determines per-instruction rename bandwidth. |
| `MaxSrcRegs` | Max source registers per instruction | 4–8 | Determines per-instruction lookup bandwidth. |
| `SquashWidth` | ROB entries processed per cycle during squash walk | 4–8 | Determines squash recovery throughput. |
| `SquashCheckpointInterval` | Instructions between checkpoints | Per-branch or 16–32 | Must satisfy: `Interval × MaxDestRegs ≤ FreeInProgressBufDepth`. |
| `NumCheckpoints` | Number of rename map checkpoint slots | 8–128 | ≥ max concurrent branch predictions in flight. |
| `FreeInProgressBufDepth` | Per-thread `freeingInProgress` buffer depth | `ROBSize × 2` | Must hold all squashed registers before safe drain. |
| `MaxPinnedWrites` | Max pinned writes per instruction | 2–4 | Determines pinned-write counter width. |

---

## 7. gem5 Deviations

| # | Deviation | gem5 Behavior | This Spec | Rationale |
|---|-----------|---------------|-----------|-----------|
| 1 | **Checkpoint-based squash recovery (mandatory for ROBs > 64)** | `Rename::doSquash()` walks the `historyBuffer` to restore the rename map on every squash. Recovery latency proportional to history buffer length. | Checkpoint-based recovery with `SquashCheckpointInterval` snapshots. Recovery latency bounded by checkpoint gap, independent of ROB size. | A 256-entry ROB walk at 1 entry/cycle takes 256 cycles — non-viable for production designs. Hybrid checkpoint + gap walk is standard in real O3 processors (ARM Cortex-A, Intel P6-family). See parent spec Section 5.1. |
| 2 | **Removal of Rename history buffer** | `historyBuffer` (`std::list<RenameHistory>`) stores `{archReg, newPhysReg, prevPhysReg}` per rename operation. Used for squash recovery and commit-time register reclamation. | History buffer eliminated. Squash recovery uses ROB-carried `prevPhysReg` fields + checkpoint restore. Commit-time reclamation uses direct Commit→FreeList signals. | Hardware cannot efficiently implement a variable-length linked list. ROB entries already carry sufficient state (`prevPhysReg` per dest). Checkpoints eliminate the need for sequential history replay. |
| 3 | **Separate architectural (commit) map** | No explicit architectural map — Commit updates the speculative map directly via `setEntry()`. | Architectural map maintained as a shadow, updated only at commit. | Enables fast checkpoint creation (copy from speculative map) and provides a guaranteed-correct fallback for recovery verification. |
| 4 | **Direct Commit→FreeList reclamation** | Commit signals `doneSeqNum` to Rename; Rename's `removeFromHistory()` walks the history buffer and calls `freeList->addReg()`. | Commit directly frees `prevPhysReg` to FreeList via `cmt_fl_free_req` signals. | Eliminates the indirect path through Rename's history buffer. Simplifies the hardware design by consolidating all reclamation in Commit. |
| 5 | **`freeingInProgress` ownership** | Rename owns both populating and draining the `freeingInProgress` buffer. | Rename populates (during ROB walk); Commit drains (when squash confirmed complete). | Consolidates FreeList reclamation signals in Commit. See parent spec Section 3.3.14 for the three-phase protocol. |
| 6 | **SRAM map table vs. hash map** | `SimpleRenameMap` uses `std::vector<PhysRegIdPtr>` (random-access array). | SRAM-based direct-mapped table indexed by architectural register number. | `std::vector` is functionally equivalent to an SRAM table — the deviation is purely at the implementation level. The SRAM model is the natural hardware realization. |
| 7 | **Multi-port map table** | gem5's software model has unbounded parallel access. | Map table must provide sufficient read/write ports for `MaxWidth` parallel renames + lookups + commit updates + squash recovery writes. | Hardware SRAMs have finite ports. Port arbitration and banking strategies are implementation choices. |

---

## 8. Pseudocode Summary

### 8.1 Top-Level Rename Cycle

```
// Per cycle, up to MaxWidth instructions
for i in 0..width-1:
    inst ← rename_bundle[i]

    // Step 1: Lookup source register mappings
    for s in 0..inst.numSrcRegs-1:
        inst.srcPhysReg[s] ← rmap.lookup(inst.srcArchReg[s])

    // Step 2: Check structural hazards
    if !rmap.canRename(inst):
        stall_rename()
        break

    // Step 3: Rename destination registers
    for d in 0..inst.numDestRegs-1:
        (newPhys, prevPhys) ← rmap.rename(inst.destArchReg[d])
        inst.destPhysReg[d] ← newPhys
        inst.prevPhysReg[d] ← prevPhys

    // Step 4: WAW hazard check for fixed-mapping regs
    handleMiscRegWaW(inst)

    // Step 5: Save checkpoint if branch
    if inst.isBranch():
        checkpoint_save(speculative_map)
```

### 8.2 Commit Update

```
// One instruction committed per cycle (up to MaxWidth with wide commit)
for d in 0..committed_inst.numDestRegs-1:
    archReg  ← committed_inst.flattenedDestIdx(d)
    physReg  ← committed_inst.renamedDestIdx(d)

    // Update speculative map (also serves as architectural update)
    rmap.setEntry(archReg, physReg)

    // Update architectural map shadow
    arch_map[tid][archReg.classValue()][archReg.index()] ← physReg

    // Reclaim old physical register
    fl.addReg(committed_inst.prevPhysReg[d])
```

### 8.3 Squash Recovery

```
// Trigger: squash at sequence number SQ
checkpoint ← find_nearest_checkpoint(SQ)

// Phase 1: Restore speculative map from checkpoint (1-2 cycles)
restore_speculative_map_from(checkpoint)

// Phase 2: Walk ROB from checkpoint.seqNum to SQ (gap walk)
for each ROB entry e where checkpoint.seqNum < e.seqNum ≤ SQ:
    for d in 0..e.num_dests-1:
        if e.newPhysReg[d] != e.prevPhysReg[d]:
            rmap.setEntry(e.archReg[d], e.prevPhysReg[d])

// Phase 3: Populate freeingInProgress from SQ to ROB tail
for each ROB entry e where e.seqNum > SQ:
    for d in 0..e.num_dests-1:
        if e.newPhysReg[d] != e.prevPhysReg[d]:
            freeingInProgress[tid].push(e.newPhysReg[d])

// Phase 4: After squash confirmed, Commit drains freeingInProgress
// (executed by Commit, not Rename)
while freeingInProgress[tid] not empty:
    fl.addReg(freeingInProgress[tid].pop())
```
