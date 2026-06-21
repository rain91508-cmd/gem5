# FreeList Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [O3_Execution_Spec.md](O3_Execution_Spec.md), [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/free_list.hh`, `src/cpu/o3/free_list.cc`, `src/cpu/o3/regfile.cc`

---

## 1. Overview

The FreeList manages the pool of available physical registers for each renameable register class. It is a passive storage resource used by Rename (allocation) and Commit (reclamation). It does not track instruction state or thread mapping — it only maintains per-class FIFO queues of free physical register IDs.

### 1.1 Block Hierarchy

```
┌─────────────────────────────────────────────┐
│                  FreeList                   │
│                                             │
│  ┌─────────────┐ ┌─────────────┐           │
│  │ freeLists[0]│ │ freeLists[1]│  ...      │
│  │  Int        │ │  Float      │            │
│  └─────────────┘ └─────────────┘           │
│                                             │
│  Interfaces:                                │
│    fl_alloc_req_*    ← Rename               │
│    fl_alloc_resp_*   → Rename               │
│    cmt_fl_free_req_* ← Commit               │
│    fl_ckpt_*         ↔ Rename               │
└─────────────────────────────────────────────┘
```

### 1.2 Register Classes Managed

| Index | Class | In FreeList | Notes |
|-------|-------|-------------|-------|
| 0 | `IntRegClass` | Yes | |
| 1 | `FloatRegClass` | Yes | |
| 2 | `VecRegClass` | Yes | |
| 3 | `VecElemClass` | Yes | |
| 4 | `VecPredRegClass` | Yes | |
| 5 | `MatRegClass` | Yes | |
| 6 | `CCRegClass` | Yes | May be 0 registers |
| 7 | `MiscRegClass` | No | Fixed architectural mapping |

`MiscRegClass` registers are never renamed and do not use the FreeList.

---

## 2. Interfaces and Signals

### 2.1 Rename → FreeList: Allocation Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_req_valid[N]` | N | Rename → FreeList | Combinational | Per-slot allocation request valid. Slot `(i, d)` corresponds to instruction `i`'s `d`-th destination register. `N = MaxWidth × MaxDestRegs`. |
| `fl_alloc_req_reg_class[N]` | `RegClassWidth × N` | Rename → FreeList | Combinational | Register class to allocate from per slot. Only classes 0–6 are valid. |

### 2.2 FreeList → Rename: Allocation Response

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_resp_valid[N]` | N | FreeList → Rename | Combinational | Per-slot allocation success. Deasserted if the requested class queue is empty. |
| `fl_alloc_resp_phys_reg[N]` | `PhysRegIdWidth × N` | FreeList → Rename | Combinational | Allocated physical register ID. Valid only when `fl_alloc_resp_valid[i]` is asserted. |
| `fl_alloc_empty[NumRenameableRegClasses]` | NumRenameableRegClasses | FreeList → Rename | Combinational output of registered state | Per-class empty flag. When asserted for any class required by the current bundle, Rename stalls. |
| `fl_alloc_count[NumRenameableRegClasses]` | `ceil(log2(NumPhysRegs_max + 1)) × NumRenameableRegClasses` | FreeList → Rename | Combinational output of registered state | Per-class free register count. Used by `canRenameBundle()`. |

### 2.3 Commit → FreeList: Reclamation Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fl_free_req_valid[N]` | N | Commit → FreeList | Combinational | Per-slot reclamation request valid. Commit multiplexes commit-time frees (highest priority) and `freeingInProgress` drain onto these slots. |
| `cmt_fl_free_phys_reg[N]` | `PhysRegIdWidth × N` | Commit → FreeList | Combinational | Physical register to reclaim. Target class is derived from `classValue()`. Only registers with `newPhysReg != prevPhysReg` (Guard G1) are pushed. |

No response channel exists. Reclamation is fire-and-forget.

### 2.4 Rename ↔ FreeList: Checkpoint Save/Restore

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_ckpt_save_valid` | 1 | Rename → FreeList | Combinational | Save current FreeList state to checkpoint slot. |
| `fl_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID. |
| `fl_ckpt_restore_valid` | 1 | Rename → FreeList | Combinational | Restore FreeList state from checkpoint slot. |
| `fl_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID. |
| `fl_ckpt_restore_done` | 1 | FreeList → Rename | 1-cycle latency | Restore completed. Asserted one cycle after restore request. |

Checkpoint save/restore is atomic with RenameMap checkpoint operations.

---

## 3. Internal Data Structures

### 3.1 Per-Class FIFO Queues

| Variable | Type | Description |
|----------|------|-------------|
| `freeLists[c]` | Circular FIFO | Free physical register IDs for class `c`. |
| `head[c]` | Pointer | Read pointer for class `c`. |
| `tail[c]` | Pointer | Write pointer for class `c`. |
| `count[c]` | Counter | Number of valid entries in class `c`. |

**Properties:**
- One queue per renameable class (`c = 0..NumRenameableRegClasses-1`, where `NumRenameableRegClasses = 7`).
- FIFO ordering is preserved: registers freed earlier are allocated earlier.
- Each queue depth is `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` to support checkpoint recovery without wrap-around corruption.

### 3.2 Checkpoint Storage

| Variable | Type | Description |
|----------|------|-------------|
| `ckpt_head[c][slot]` | Pointer | Saved head pointer per class per checkpoint slot. |
| `ckpt_tail[c][slot]` | Pointer | Saved tail pointer per class per checkpoint slot. |
| `ckpt_count[c][slot]` | Counter | Saved entry count per class per checkpoint slot. |

---

## 4. Functionalities

### 4.1 Allocation (`getReg`)

```
// Compute per-class pops in order
for c in 0..NumRenameableRegClasses-1:
    pops_remaining[c] = count[c]
    next_head[c] = head[c]

for i in 0..N-1:
    if fl_alloc_req_valid[i]:
        c = fl_alloc_req_reg_class[i]
        if pops_remaining[c] > 0:
            fl_alloc_resp_phys_reg[i] = freeLists[c][next_head[c]]
            next_head[c] = (next_head[c] + 1) % depth[c]
            pops_remaining[c] -= 1
            fl_alloc_resp_valid[i] = 1
        else:
            fl_alloc_resp_valid[i] = 0

// Commit updated pointers
for c in 0..NumRenameableRegClasses-1:
    head[c] = next_head[c]
    count[c] = pops_remaining[c]
```

- Allocation is combinational.
- Slots are processed in order; each slot consumes the next entry from its requested class queue.
- If the requested class is exhausted, `fl_alloc_resp_valid[i]` is deasserted and `fl_alloc_resp_phys_reg[i]` is undefined.
- Rename must check `fl_alloc_empty[]` / `fl_alloc_count[]` before issuing requests.
- A hardware implementation may limit per-class FIFO read ports and require Rename to truncate the bundle when per-class demand exceeds available ports.

### 4.2 Reclamation (`addReg`)

```
// Compute per-class pushes in order
for c in 0..NumRenameableRegClasses-1:
    next_tail[c] = tail[c]
    next_count[c] = count[c]

for j in 0..N-1:
    if cmt_fl_free_req_valid[j]:
        c = cmt_fl_free_phys_reg[j].classValue()
        freeLists[c][next_tail[c]] = cmt_fl_free_phys_reg[j]
        next_tail[c] = (next_tail[c] + 1) % depth[c]
        next_count[c] += 1

// Commit updated pointers
for c in 0..NumRenameableRegClasses-1:
    tail[c] = next_tail[c]
    count[c] = next_count[c]
```

- Reclamation is combinational.
- Target class is derived from the physical register's `classValue()`.
- Commit-time frees push `prevPhysReg`; FIP drain pushes `newPhysReg`. Both are filtered by Guard G1 (`newPhysReg != prevPhysReg`).
- Reclaimed registers are visible to allocation in the next cycle.
- If allocation and reclamation occur in the same cycle for the same class, the allocation response reflects the state before reclamation (no combinational bypass).

### 4.3 Checkpoint Save

```
if fl_ckpt_save_valid:
    slot = fl_ckpt_save_id
    for c in 0..NumRenameableRegClasses-1:
        ckpt_head[c][slot]  = head[c]
        ckpt_tail[c][slot]  = tail[c]
        ckpt_count[c][slot] = count[c]
```

Checkpoint save is combinational and captures head, tail, and count for each class.

### 4.4 Checkpoint Restore

```
if fl_ckpt_restore_valid:
    slot = fl_ckpt_restore_id
    for c in 0..NumRenameableRegClasses-1:
        head[c]  = ckpt_head[c][slot]
        tail[c]  = ckpt_tail[c][slot]
        count[c] = ckpt_count[c][slot]
```

Checkpoint restore is a registered 1-cycle operation. `fl_ckpt_restore_done` is asserted one cycle after the restore request. Restored registers are available for allocation in the cycle after restore completes.

### 4.5 Reset and Initialization

On reset:
1. Each per-class FIFO is loaded with all physical registers of that class in ascending index order.
2. `head[c] = 0`, `tail[c] = NumPhysRegs[c] - 1`, `count[c] = NumPhysRegs[c]`.
3. All checkpoint storage is invalidated.

The reset sequence takes `max_c(ceil(NumPhysRegs[c] / write_ports_per_class))` cycles with one write port per class; the pipeline must remain stalled until it completes.

The FreeList must be fully initialized before RenameMap initialization begins, because the RenameMap consumes registers from the FreeList for initial architectural mappings.

---

## 5. Timing

### 5.1 Allocation Path

| Cycle | Event |
|-------|-------|
| N | Rename asserts `fl_alloc_req_valid[]` / `fl_alloc_req_reg_class[]`. |
| N | FreeList responds with `fl_alloc_resp_phys_reg[]` / `fl_alloc_resp_valid[]` (combinational). |
| N | Rename uses the allocated register for RenameMap update, Scoreboard unset, and ROB insertion. |

### 5.2 Reclamation Path

| Cycle | Event |
|-------|-------|
| N | Commit asserts `cmt_fl_free_req_valid[]` / `cmt_fl_free_phys_reg[]`. |
| N | FreeList pushes registers into per-class FIFOs (combinational). |
| N+1 | Reclaimed registers are visible to allocation. `fl_alloc_empty[]` / `fl_alloc_count[]` updated. |

### 5.3 Checkpoint Path

| Cycle | Event |
|-------|-------|
| N | Rename asserts `fl_ckpt_save_valid` / `fl_ckpt_save_id`. FreeList saves head/tail/count combinationaly. |
| N | Rename asserts `fl_ckpt_restore_valid` / `fl_ckpt_restore_id`. |
| N+1 | FreeList restores head/tail/count registers. `fl_ckpt_restore_done` asserted. |
| N+2 | Restored registers available for allocation. |

---

## 6. Major Data Flows

### 6.1 Normal Allocation Flow

```
Rename receives decoded instruction with destination registers
    │
    ├── Check fl_alloc_empty[] / fl_alloc_count[]
    │
    └── Assert fl_alloc_req_valid[] + fl_alloc_req_reg_class[]
            │
            ▼
    FreeList pops per-class FIFOs
            │
            ▼
    fl_alloc_resp_phys_reg[] → RenameMap, Scoreboard, ROB
```

### 6.2 Normal Reclamation Flow

```
Commit retires instruction from ROB head
    │
    ├── Read prevPhysReg from ROB entry
    │
    └── Assert cmt_fl_free_req_valid[] + cmt_fl_free_phys_reg[]
            │
            ▼
    FreeList pushes prevPhysReg to its class FIFO
            │
            ▼
    Register available for allocation next cycle
```

### 6.3 Squash Recovery Flow

```
Commit detects squash
    │
    ├── bc_rob_squashing[tid] asserted
    │
    ├── Rename walks ROB and writes newPhysReg values to Commit's freeingInProgress buffer
    │       (via cmt_fip_write_* interface; see O3_Control_Spec.md Section 3.4)
    │
    ├── ROB walk completes → bc_rob_squashing[tid] deasserted
    │
    └── Commit drains freeingInProgress buffer through cmt_fl_free_req_*
            │
            ▼
    FreeList pushes squashed registers back to their class FIFOs
```

The FreeList is not involved in the `freeingInProgress` protocol directly; it only sees the final reclamation requests on `cmt_fl_free_req_*`.

---

## 7. Design Parameters

| Parameter | Description | Typical Value |
|-----------|-------------|---------------|
| `MaxWidth` | Max rename/commit width (instructions per cycle) | 4–8 |
| `MaxDestRegs` | Max destination registers per instruction | 2–4 |
| `N` | Allocation/reclamation interface width | `MaxWidth × MaxDestRegs` |
| `NumPhysRegs[c]` | Physical registers per class | 256–512 (Int/Float/Vec), smaller for CC |
| `NumRegClasses` | Total register classes (including Misc) | 8 |
| `NumRenameableRegClasses` | Register classes managed by the FreeList | 7 (Int, Float, Vec, VecElem, VecPred, Mat, CC) |
| `PhysRegIdWidth` | Width of physical register ID | `ceil(log2(max(NumPhysRegs[c])))` |
| `RegClassWidth` | Width of register class selector | `ceil(log2(NumRegClasses))` (3 bits; only 0–6 are valid for allocation) |
| `NumCheckpoints` | Checkpoint slots | 8–16 |
| `SquashCheckpointInterval` | Instructions between checkpoints | 16–32 |
| `MaxPushesBetweenCheckpoints` | Max frees between checkpoints | `SquashCheckpointInterval × MaxDestRegs` |
| `FreeListDepth[c]` | Per-class FIFO depth | `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` |
| `FreeInProgressBufDepth` | Per-thread FIP buffer entries | `ROBSize × MaxDestRegs` (worst-case safe) |

---

## 8. Correctness Constraints

1. **Per-class isolation:** A physical register must be pushed only to the FIFO matching its `classValue()`.
2. **No allocation from empty queue:** If `fl_alloc_req_valid[i]` is asserted for an empty class, `fl_alloc_resp_valid[i]` must be deasserted.
3. **FIFO ordering:** Registers must be allocated in the same order they were freed.
4. **Checkpoint completeness:** Checkpoint save/restore must capture and restore head, tail, and count for every class.
5. **Reset ordering:** FreeList initialization must complete before RenameMap initialization consumes registers.
6. **Guard G1 consistency:** Only registers with `newPhysReg != prevPhysReg` may enter the free path. This applies to commit-time frees of `prevPhysReg`, FIP population with `newPhysReg`, and rename-map restoration during squash.
7. **FIP buffer overflow prevention:** `FreeInProgressBufDepth` must be at least `ROBSize × MaxDestRegs` per thread, or the implementation must throttle the ROB squash walk to prevent overflow.
8. **FIP drain priority:** When commit-time frees and FIP drain contend for `cmt_fl_free_req_*` slots in the same cycle, commit-time frees take strict priority; FIP drain fills remaining slots.
9. **No use-after-free:** A physical register must not be allocated until all in-flight instructions that may read it have drained from IEW. The FIP three-phase protocol guarantees this for squashed registers.
