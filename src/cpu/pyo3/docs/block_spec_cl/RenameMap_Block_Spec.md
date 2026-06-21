# RenameMap Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [FreeList_Block_Spec.md](FreeList_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/rename_map.hh`, `src/cpu/o3/rename_map.cc`

---

## 1. Overview

The RenameMap is a shared resource that holds the architectural-to-physical register mapping for the O3 control subsystem. It is not a pipeline stage; it is consulted and updated by the Rename stage (for `lookup()` and `rename()`) and by the Commit stage (for `setEntry()` at retirement and during squash recovery).

Three logical views of the mapping state exist:

- **Speculative map** — the active working copy, updated on every `rename()` and squash-recovery `setEntry()`.
- **Architectural (commit) map** — a shadow copy updated only by Commit-driven `setEntry()` (when `cmt_map_is_commit` is asserted). It represents the precise architectural state and serves as a post-squash verification anchor.
- **Checkpoint maps** *(optional hardware optimization)* — periodic snapshots of the speculative map taken at branch prediction points. When implemented, they bound squash-recovery latency.

This spec aligns with [O3_Control_Spec.md](O3_Control_Spec.md): squash recovery is primarily ROB-walk based, with checkpoint save/restore as an optional accelerator.

### 1.1 Register Classes Managed

| Index | Class | In RenameMap | Notes |
|-------|-------|--------------|-------|
| 0 | `IntRegClass` | Yes | |
| 1 | `FloatRegClass` | Yes | |
| 2 | `VecRegClass` | Yes | |
| 3 | `VecElemClass` | Yes | |
| 4 | `VecPredRegClass` | Yes | |
| 5 | `MatRegClass` | Yes | |
| 6 | `CCRegClass` | Yes | May be 0 registers |
| 7 | `MiscRegClass` | No | Fixed identity mapping |

`MiscRegClass` registers are never renamed. Their architectural index maps directly to a fixed `PhysRegId` (used only for scoreboard tracking); the actual data values live in the `ThreadContext`/CSR register file and are updated only at commit time.

---

## 2. Interfaces and Signals

Signal widths below are the RTL target. The PyMTL3 CL model uses the scalar method-based messages defined in `rename_renamemap_ifc.py`, `commit_renamemap_ifc.py`, and `renamemap_checkpoint_ifc.py`; those map to one slot of the vectorized signals shown here.

Notation:

- `N_rename = MaxWidth × MaxDestRegs`
- `N_lookup = MaxWidth × MaxSrcRegs`
- `N_squash = RmapSquashWidth × MaxDestRegs`
- `N_commit = commitWidth × MaxDestRegs`
- `NumRegClasses_renameable = 7` (`Int` through `CC`)
- `SquashWidth` = ROB entries read per cycle during squash walk (`SquashWidth ≥ RmapSquashWidth`)

### 2.1 Rename ↔ RenameMap

#### Rename → RenameMap (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_req_valid[N_rename]` | `N_rename` | Rename → RenameMap | Combinational | Per-destination rename request valid |
| `rmap_rename_arch_reg[N_rename]` | `RegIdWidth × N_rename` | Rename → RenameMap | Combinational | Architectural destination register to rename |
| `rmap_lookup_req_valid[N_lookup]` | `N_lookup` | Rename → RenameMap | Combinational | Per-source lookup request valid |
| `rmap_lookup_arch_reg[N_lookup]` | `RegIdWidth × N_lookup` | Rename → RenameMap | Combinational | Architectural source register to look up |
| `rmap_set_req_valid[N_squash]` | `N_squash` | Rename → RenameMap | Combinational | Per-destination `setEntry()` request during squash recovery (`RmapSquashWidth` slots per cycle) |
| `rmap_set_arch_reg[N_squash]` | `RegIdWidth × N_squash` | Rename → RenameMap | Combinational | Architectural register to restore |
| `rmap_set_phys_reg[N_squash]` | `PhysRegIdWidth × N_squash` | Rename → RenameMap | Combinational | Previous physical register to restore |

#### RenameMap → Rename (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_resp_valid[N_rename]` | `N_rename` | RenameMap → Rename | Combinational | Per-destination rename result valid |
| `rmap_rename_new_phys_reg[N_rename]` | `PhysRegIdWidth × N_rename` | RenameMap → Rename | Combinational | Newly allocated physical register |
| `rmap_rename_prev_phys_reg[N_rename]` | `PhysRegIdWidth × N_rename` | RenameMap → Rename | Combinational | Previous physical mapping (freed at commit) |
| `rmap_lookup_resp_valid[N_lookup]` | `N_lookup` | RenameMap → Rename | Combinational | Per-source lookup result valid |
| `rmap_lookup_phys_reg[N_lookup]` | `PhysRegIdWidth × N_lookup` | RenameMap → Rename | Combinational | Current physical register mapping |
| `rmap_set_resp_done[N_squash]` | `N_squash` | RenameMap → Rename | Combinational | Per-destination set request accepted (SRAM write visible next cycle) |
| `rmap_can_rename_result` | 1 | RenameMap → Rename | Combinational | True when every renameable class has at least one free register (`AND_over_c fl_alloc_empty[c] == 0`) |
| `rmap_free_entries[NumRegClasses_renameable]` | `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable` | RenameMap → Rename | Combinational | Per-class free physical register count (pass-through from FreeList) |
| `rmap_bypass_stall` | 1 | RenameMap → Rename | Combinational | Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle |

### 2.2 Commit ↔ RenameMap

#### Commit → RenameMap (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_req_valid[N_commit]` | `N_commit` | Commit → RenameMap | Combinational | Per-destination committed mapping valid |
| `cmt_map_arch_reg[N_commit]` | `RegIdWidth × N_commit` | Commit → RenameMap | Combinational | Architectural destination register |
| `cmt_map_phys_reg[N_commit]` | `PhysRegIdWidth × N_commit` | Commit → RenameMap | Combinational | Committed physical register |
| `cmt_map_is_commit` | 1 | Commit → RenameMap | Combinational | Asserted for Commit-driven updates; when set, both speculative and architectural maps are written. Deasserted for squash recovery (which uses `rmap_set_*` instead). |

#### RenameMap → Commit (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_ack[N_commit]` | `N_commit` | RenameMap → Commit | Combinational | Per-destination set request accepted |
| `rmap_arch_verify_fail[MaxThreads]` | `MaxThreads` | RenameMap → Commit/ROB | Registered | One-cycle pulse when the background speculative-vs-architectural map scan detects a mismatch |

### 2.3 Checkpoint Save/Restore *(optional)*

These signals mirror `renamemap_checkpoint_ifc.py`. They are only required when checkpoint-based squash recovery is implemented. The RenameMap checkpoint is always saved/restored atomically with the FreeList checkpoint (`fl_ckpt_*`).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_checkpoint_save_valid` | 1 | Rename → RenameMap | Combinational | Save speculative map to checkpoint slot |
| `rmap_checkpoint_id` | `log2(MaxCheckpoints+1)` | Rename → RenameMap | Combinational | Checkpoint slot ID to save into |
| `rmap_checkpoint_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID to save |
| `rmap_checkpoint_save_ack` | 1 | RenameMap → Rename | Registered | Save complete (one-cycle pulse) |
| `rmap_checkpoint_save_id` | `log2(MaxCheckpoints+1)` | RenameMap → Rename | Registered | Slot ID that was saved |
| `rmap_checkpoint_restore_valid` | 1 | Rename → RenameMap | Combinational | Restore speculative map from checkpoint slot |
| `rmap_checkpoint_restore_id` | `log2(MaxCheckpoints+1)` | Rename → RenameMap | Combinational | Checkpoint slot ID to restore from |
| `rmap_checkpoint_restore_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID to restore |
| `rmap_checkpoint_restore_ack` | 1 | RenameMap → Rename | Registered | Restore complete (one-cycle pulse) |
| `rmap_checkpoint_restore_id` | `log2(MaxCheckpoints+1)` | RenameMap → Rename | Registered | Slot ID that was restored |
| `rmap_checkpoint_overflow` | 1 | RenameMap → Rename | Registered | One-cycle pulse when a checkpoint save overwrites the oldest occupied slot |

---

## 3. Internal Data Structures

### 3.1 Per-Thread Speculative Map

| Variable | Type | Description |
|----------|------|-------------|
| `spec_map[tid][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Active arch→phys mapping. Indexed by renameable register class (`0..6`) and architectural index within the class. |

- Updated by `rename()` and by squash-recovery `setEntry()`.
- Implemented as per-class SRAM banks.

### 3.2 Per-Thread Architectural Map

| Variable | Type | Description |
|----------|------|-------------|
| `arch_map[tid][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Committed arch→phys mapping. Same dimensions as `spec_map`. |

- Updated only when Commit asserts `cmt_map_is_commit`.
- Separate SRAM from the speculative map to avoid port conflicts.

### 3.3 Bypass Write Buffer *(hardware detail)*

Because speculative-map SRAM writes are registered, a small per-class bypass buffer captures pending writes so that same-cycle `lookup()` requests observe the newest mapping.

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry is pending |
| `arch_idx` | `RegIndexWidth` | Architectural index within the class |
| `phys_reg` | `PhysRegIdWidth` | New physical register |

- The buffer is cleared every cycle after the SRAM write takes effect.
- Lookup priority: latest matching entry wins; `setEntry()` entries take priority over `rename()` entries for the same `arch_idx`.

In the PyMTL3 CL model the map can be modeled as updated immediately, so the bypass buffer is implicit.

### 3.4 Checkpoint Storage *(optional)*

| Variable | Type | Description |
|----------|------|-------------|
| `ckpt_map[slot][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Saved speculative mapping |
| `ckpt_freeList_head[slot][class]` | `PhysRegIdWidth` | FreeList head per class |
| `ckpt_freeList_tail[slot][class]` | `PhysRegIdWidth` | FreeList tail per class |
| `ckpt_freeList_count[slot][class]` | `log2(max(NumPhysRegs[c])+1)` | FreeList count per class |
| `ckpt_seqNum[slot]` | `SeqNumWidth` | Sequence number of the saved point |
| `ckpt_tid[slot]` | `ThreadIdWidth` | Thread ID |
| `ckpt_valid[slot]` | 1 | Slot is occupied |

The FreeList checkpoint state is saved/restored atomically with the RenameMap checkpoint; see [FreeList_Block_Spec.md](FreeList_Block_Spec.md).

---

## 4. Functionalities

### 4.1 `lookup(arch_reg)` — Read Speculative Mapping

```
if arch_reg.class == InvalidRegClass:
    return invalidPhysRegId
if arch_reg.class == MiscRegClass:
    return regFile.getMiscRegId(arch_reg.index)

bypass = bypass_lookup(arch_reg.class, arch_reg.index)
if bypass.valid:
    return bypass.phys_reg

return spec_map[tid][arch_reg.class][arch_reg.index]
```

- Combinational read.
- Uses the bypass buffer for same-cycle read-after-write correctness.

### 4.2 `rename(arch_reg)` — Allocate and Remap

```
if arch_reg.class not renameable (Misc/Invalid):
    phys = lookup(arch_reg)
    if !phys.isAlwaysReady():
        phys.numPinnedWrites        = arch_reg.numPinnedWrites
        phys.numPinnedWritesToComplete = arch_reg.numPinnedWrites + 1
    return (phys, phys)          // identity mapping

prev = spec_map[tid][arch_reg.class][arch_reg.index]

if prev.numPinnedWrites > 0:
    // Register is pinned: reuse mapping, decrement pin counter
    assert arch_reg.numPinnedWrites == 0   // no double-pinning
    new = prev
    new.decrNumPinnedWrites()
else:
    new = freeList.getReg(arch_reg.class)
    spec_map[tid][arch_reg.class][arch_reg.index] = new   // registered write
    new.numPinnedWrites        = arch_reg.numPinnedWrites
    new.numPinnedWritesToComplete = arch_reg.numPinnedWrites + 1

return (new, prev)
```

- `new` is the physical register used by the instruction; `prev` is the old mapping, which Commit frees later.
- Pinned-write counters are stored in the physical register file metadata, not in the RenameMap SRAM.

### 4.3 `setEntry(arch_reg, phys_reg, is_commit)` — Update Mapping

```
assert arch_reg.classValue() == phys_reg.classValue()
spec_map[tid][arch_reg.class][arch_reg.index] = phys_reg   // registered write
if is_commit:
    arch_map[tid][arch_reg.class][arch_reg.index] = phys_reg
```

- Commit-driven calls assert `is_commit` and update both maps.
- Squash-recovery calls use `rmap_set_*` and update only the speculative map.
- Commit and squash recovery are mutually exclusive.

### 4.4 Misc Register Handling

Misc registers use a fixed identity mapping. `rename()` returns `(phys, phys)` with no FreeList allocation. `setEntry()` for a misc register is a no-op after verifying the mapping is unchanged. WAW hazard detection for in-flight misc writes is performed by the Rename stage using the Scoreboard, not by the RenameMap.

### 4.5 Capacity Check

The Rename stage checks FreeList availability before issuing `rename()` requests. The RenameMap itself does not enforce capacity; it only performs the mapping. It exposes the combinational capacity signals `rmap_free_entries[NumRegClasses_renameable]` (per-class free count pass-through from the FreeList) and `rmap_can_rename_result` (true when every renameable class has at least one free register). The PyMTL3 CL model may read `fl_alloc_empty`/`fl_alloc_count` directly from the FreeList instead.

### 4.6 Squash Recovery

When Commit initiates a squash at sequence number `SQ`, Rename restores the RenameMap using ROB-carried history:

1. *(Optional)* Restore the nearest checkpoint and the FreeList state from that checkpoint. Invalidate the bypass write buffer so that stale pre-restore entries are not forwarded.
2. Walk the ROB from the checkpoint sequence number (or from `SQ` if no checkpoint is used) toward the tail.
3. For every walked destination where `newPhysReg != prevPhysReg`:
   - Drive `rmap_set_req(arch_reg, prevPhysReg)` to restore the speculative map.
   - Drive `cmt_fip_write(newPhysReg)` to populate Commit's `freeingInProgress` buffer.
   - Notify the Scoreboard to `setReg(newPhysReg)` so fixed-mapping registers become ready again.
4. Rename remains stalled until the walk completes.

The checkpoint path reduces recovery latency for large ROBs; the pure ROB-walk path is sufficient for small ROBs.

### 4.7 Reset and Initialization

On reset or thread activation:

```
for c in 0..NumRegClasses_renameable-1:
    for a in 0..NumArchRegs[c]-1:
        init = regFile.getInitPhysReg(c, a)
        spec_map[tid][c][a] = init
        arch_map[tid][c][a] = init
invalidate_all_checkpoints()
```

The FreeList must be initialized before the RenameMap because the initial architectural mappings consume the first `NumArchRegs` physical registers of each class.

---

## 5. Timing

| Operation | Latency | Description |
|-----------|---------|-------------|
| `lookup()` | Combinational | SRAM read plus bypass forwarding. Result available same cycle. |
| `rename()` | Combinational response, registered map update | `new_phys_reg`/`prev_phys_reg` returned combinationally; `spec_map` write visible next cycle. Same-cycle lookups hit the bypass buffer. |
| `setEntry()` | Registered write | Speculative (and architectural, if commit) map write visible next cycle. Same-cycle lookups hit the bypass buffer. |
| Checkpoint save | Background multi-cycle | `NumRegClasses_renameable` cycles with per-class banking, or bandwidth-limited. Rename is not stalled. |
| Checkpoint restore | Multi-cycle, pipeline stalled | `NumRegClasses_renameable + 1` cycles with per-class banking, or bandwidth-limited. Followed by ROB gap walk. |

---

## 6. Major Data Flows

### 6.1 Normal Rename Flow

```
Decode → Rename
            │
            ├── lookup(src_arch_reg) → src_phys_reg  ──→ Scoreboard (ready check)
            │
            ├── freeList.getReg(class) → new_phys_reg
            │
            ├── rename(dest_arch_reg) → (new_phys_reg, prev_phys_reg)
            │
            └── RenameMap spec_map updated
                        │
                        ▼
                   Rename → IEW (renamed instruction)
```

### 6.2 Commit Update Flow

```
Commit reads ROB head
            │
            ├── cmt_map_set_req(arch_reg, phys_reg) with cmt_map_is_commit=1
            │       ├── spec_map updated
            │       └── arch_map updated
            │
            └── cmt_fl_free_req(prev_phys_reg) → FreeList
```

### 6.3 Squash Recovery Flow

```
Commit broadcasts squash at SQ
            │
            ▼
    Rename walks ROB (with optional checkpoint restore first)
            │
            ├── rmap_set_req(arch_reg, prev_phys_reg) → RenameMap
            │
            ├── cmt_fip_write(new_phys_reg) → Commit
            │
            └── scoreboard.setReg(new_phys_reg)
            │
            ▼
    ROB walk done → Commit drains freeingInProgress → FreeList
```

---

## 7. Design Parameters

| Parameter | Description | Typical Value |
|-----------|-------------|---------------|
| `NumRegClasses_renameable` | Renameable register classes | 7 (`Int`, `Float`, `Vec`, `VecElem`, `VecPred`, `Mat`, `CC`) |
| `NumArchRegs[c]` | Architectural registers per class | ISA-defined (e.g., 32–64) |
| `NumPhysRegs[c]` | Physical registers per class | 256–512 |
| `PhysRegIdWidth` | Width of physical register ID | `ceil(log2(max(NumPhysRegs[c])))` |
| `RegIdWidth` | Width of architectural register ID | `RegClassWidth + RegIndexWidth` |
| `MaxWidth` | Max rename width (instructions/cycle) | 4–8 |
| `commitWidth` | Max commit width (instructions/cycle) | 4–8 |
| `MaxSrcRegs` | Max source registers per instruction | 4–8 |
| `MaxDestRegs` | Max destination registers per instruction | 2–4 |
| `SquashWidth` | ROB entries processed per cycle during squash walk | 4–8 |
| `RmapSquashWidth` | RenameMap `setEntry` slots per cycle during squash recovery | 4–8 (≤ `SquashWidth`) |
| `MaxCheckpoints` | Maximum rename map checkpoint slots *(optional)* | 8–16 |
| `SquashCheckpointInterval` | Instructions between interval checkpoints *(optional)* | 16–32 |
| `MaxPinnedWrites` | Max pinned writes per instruction | ISA-dependent (2–4 scalar, up to 255 for wide SIMD) |

---

## 8. Correctness Constraints

1. **Class match invariant:** `phys_reg.classValue()` must equal `arch_reg.classValue()` for every `rename()` and `setEntry()`.
2. **Commit/squash mutual exclusion:** `rmap_set_*` (squash) and `cmt_map_*` (commit) cannot be active in the same cycle.
3. **Same-cycle read-after-write:** A `lookup()` for an architectural register renamed or committed in the same cycle must observe the new mapping via the bypass path.
4. **Architectural map shadowing:** The architectural map must only be written when `cmt_map_is_commit` is asserted.
5. **Checkpoint atomicity *(optional)*:** A checkpoint must capture a consistent snapshot of the speculative map and FreeList state, including same-cycle renames via the bypass buffer.
6. **Reset ordering:** FreeList initialization must complete before the RenameMap consumes initial architectural mappings.
