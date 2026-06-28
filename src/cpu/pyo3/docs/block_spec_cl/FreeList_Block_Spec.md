# FreeList Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [Rename_Block_Spec.md](Rename_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md)
> **ADRs:** [0002](../changes/o3_control/adr/0002-fip-buffer-sizing-and-walk-backpressure.md), [0003](../changes/o3_control/adr/0003-checkpoint-save-atomicity-via-rename-stall.md)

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

`MiscRegClass` registers are never renamed and do not use the FreeList. The Misc slot (index 7) in width-`NumRegClasses` vectors is always-zero/always-false (see §2.2).

### 1.3 SMT Considerations

The per-class FIFOs are **shared** across all hardware threads (matches gem5 `UnifiedFreeList`). The FreeList performs **no thread arbitration** — it responds to whatever `fl_alloc_req_*` appears on its interface; Rename is responsible for fairly multiplexing per-thread requests (round-robin recommended). `fl_alloc_empty[]`/`fl_alloc_count[]` reflect **global** per-class availability; a thread may see a class as non-empty but lose the register to another thread in the same cycle — Rename must re-check `fl_alloc_empty[]` each cycle and handle the race (a lost allocation deasserts `fl_alloc_resp_valid[i]`; Rename must not consume the undefined `phys_reg`). Per-thread `freeingInProgress` buffers and `squash_in_progress[]` flags live in Commit, not in the FreeList (see [Commit_Block_Spec.md](Commit_Block_Spec.md) §2.3). FIFO ordering across threads is non-deterministic (depends on interleaved commit timing); this does not affect correctness (any free register is a valid allocation).

**SMT FIP drain thread arbitration:** When multiple threads' FIPs are ready, drain in round-robin order. A thread with a near-full FIP (`entries ≥ depth − SquashWidth × MaxDestRegs`) takes priority.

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
| `fl_alloc_empty[NumRegClasses]` | `NumRegClasses` (8) | FreeList → Rename | Combinational output of registered state | Per-class empty flag (Misc slot 7 always-false). When asserted for any class required by the current bundle, Rename stalls. |
| `fl_alloc_count[NumRegClasses]` | `ceil(log2(NumPhysRegs_max + 1)) × NumRegClasses` (8) | FreeList → Rename | Combinational output of registered state | Per-class free register count (Misc slot 7 always-zero). Used by `canRenameBundle()`. |

### 2.3 Commit → FreeList: Reclamation Request

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fl_free_req_valid[N]` | N | Commit → FreeList | Combinational | Per-slot reclamation request valid. Commit multiplexes commit-time frees (highest priority) and `freeingInProgress` drain onto these slots (strict priority per ADR 0002; see §8 constraint 8). |
| `cmt_fl_free_phys_reg[N]` | `PhysRegIdWidth × N` | Commit → FreeList | Combinational | Physical register to reclaim. Target class is decoded from the class field of the PhysRegId wire (see §7). Only registers with `newPhysReg != prevPhysReg` (Guard G1) are pushed. |

No response channel exists. Reclamation is fire-and-forget.

### 2.4 Rename ↔ FreeList: Checkpoint Save/Restore

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_ckpt_save_valid` | 1 | Rename → FreeList | Combinational | Save current FreeList state to checkpoint slot. |
| `fl_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID. Slot IDs are **globally unique** across all threads (no per-thread banking); `ckpt_tid[slot]` is recorded as metadata in RenameMap ([RenameMap_Block_Spec.md](RenameMap_Block_Spec.md) §3.4) for traceability only. |
| `fl_ckpt_save_done` | 1 | FreeList → Rename | 1-cycle latency | Save completed. Asserted one cycle after the save request (registered save per ADR 0003). |
| `fl_ckpt_restore_valid` | 1 | Rename → FreeList | Combinational | Restore FreeList state from checkpoint slot. |
| `fl_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID (globally unique, see above). |
| `fl_ckpt_restore_done` | 1 | FreeList → Rename | 1-cycle latency | Restore completed. Asserted one cycle after the restore request. |

**Atomicity (ADR 0003):** Checkpoint save is a registered 1-cycle operation (matches RenameMap's registered save). **Rename is stalled during the save cycle** (no new renames, no commits, no frees) so FreeList and RenameMap observe identical state at the same clock edge. Save/restore is atomic with RenameMap checkpoint operations — Rename asserts `fl_ckpt_save_valid` and `rmap_ckpt_save_valid` (to RenameMap) in the **same cycle** with the same slot ID; the restore pair is similarly asserted simultaneously.

**Checkpoint ownership:** Each block owns its own checkpoint state — FreeList stores `ckpt_head/tail/count` + `ckpt_valid`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`. Addressed by a common slot ID.

**Naming convention:** `_ckpt_` infix + `_done` verb across FreeList, RenameMap, Rename.

**Mandatory checkpoints (ADR 0005):** Per ADR 0005, checkpoint save/restore is MANDATORY for ALL ROB sizes. Checkpoint storage is not an optional optimization and is not deferred to RTL — the `ckpt_head/tail/count` + `ckpt_valid` storage (§3.2) is a required part of the FreeList for every configuration.

---

## 3. Internal Data Structures

### 3.1 Per-Class FIFO Queues

| Variable | Type | Description |
|----------|------|-------------|
| `freeLists[c]` | Circular FIFO | Free physical register IDs for class `c`. |
| `head[c]` | `Pointer (ceil(log2(FreeListDepth[c])) bits)` | Read pointer for class `c`. |
| `tail[c]` | `Pointer (ceil(log2(FreeListDepth[c])) bits)` | Write pointer for class `c`. |
| `count[c]` | `Counter (ceil(log2(FreeListDepth[c]+1)) bits)` | Number of valid entries in class `c`. |

**Properties:**
- One queue per renameable class (`c = 0..NumRenameableRegClasses-1`, where `NumRenameableRegClasses = 7`).
- FIFO ordering is preserved: registers freed earlier are allocated earlier.
- Each queue depth is `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` (oversized) to prevent **wrap-around corruption** of checkpointed entries. After a checkpoint, pushes (frees) advance `tail` and may wrap around the circular buffer, overwriting SRAM positions that were valid at checkpoint time. Sizing the buffer at `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` guarantees the tail cannot wrap past the checkpoint's head within one checkpoint interval, so the checkpointed FIFO entries remain intact at restore time. Pointer widths must address the full oversized depth: `ceil(log2(FreeListDepth[c]))`.

### 3.2 Checkpoint Storage

| Variable | Type | Description |
|----------|------|-------------|
| `ckpt_head[c][slot]` | Pointer | Saved head pointer per class per checkpoint slot. |
| `ckpt_tail[c][slot]` | Pointer | Saved tail pointer per class per checkpoint slot. |
| `ckpt_count[c][slot]` | Counter | Saved entry count per class per checkpoint slot. |
| `ckpt_valid[slot]` | 1-bit × `NumCheckpoints` | Slot occupied flag. |

Slot IDs are globally unique (no `[tid]` dimension); see §2.4.

---

## 4. Functionalities

### 4.1 Allocation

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

// Record per-class pop counts for the unified commit (see §4.2).
// head[c] and count[c] are NOT written here — the single unified commit
// in §4.2 writes each pointer ONCE per cycle (Fix C1: count double-write race).
for c in 0..NumRenameableRegClasses-1:
    num_pops[c] = count[c] - pops_remaining[c]
```

- Allocation is combinational.
- Slots are processed in order; each slot consumes the next entry from its requested class queue.
- If the requested class is exhausted, `fl_alloc_resp_valid[i]` is deasserted and `fl_alloc_resp_phys_reg[i]` is undefined.
- Rename must check `fl_alloc_empty[]` / `fl_alloc_count[]` before issuing requests.
- **Port serialization (Rename responsibility):** When per-class allocation demand exceeds available read ports, **Rename** is responsible for truncating the bundle (cumulative-demand algorithm). The FreeList performs no truncation — it responds to whatever `fl_alloc_req_*` it receives, limited only by `count[c]` (deasserting `fl_alloc_resp_valid[i]` when a class is exhausted). See [Rename_Block_Spec.md](Rename_Block_Spec.md) for the truncation algorithm.

### 4.2 Reclamation

```
// Compute per-class pushes in order
for c in 0..NumRenameableRegClasses-1:
    next_tail[c] = tail[c]
    next_count[c] = count[c]

for j in 0..N-1:
    if cmt_fl_free_req_valid[j]:
        c = cmt_fl_free_phys_reg[j].reg_class
        freeLists[c][next_tail[c]] = cmt_fl_free_phys_reg[j]
        next_tail[c] = (next_tail[c] + 1) % depth[c]
        next_count[c] += 1

// Single unified commit for class c (Fix C1: count[c] written ONCE per cycle).
// Combines allocation pops (§4.1) and reclamation pushes (§4.2) into one
// registered update so count[c] is not double-written.
for c in 0..NumRenameableRegClasses-1:
    num_pushes[c] = next_count[c] - count[c]            // reclamation pushes this cycle
    // num_pops[c] from §4.1 allocation this cycle
    head[c]  = next_head[c]                              // from §4.1 allocation
    tail[c]  = next_tail[c]
    count[c] = count[c] + num_pushes[c] - num_pops[c]   // net delta, written ONCE
```

- Reclamation is combinational.
- Target class is decoded from the class field of the PhysRegId wire (see §7).
- Commit-time frees push `prevPhysReg`; FIP drain pushes `newPhysReg`. Both are filtered by Guard G1 (`newPhysReg != prevPhysReg`).
- Reclaimed registers are visible to allocation in the next cycle.
- **Combinational bypass (permitted optimization):** If allocation and reclamation occur in the same cycle for the same class, the allocation response reflects the state before reclamation — **no combinational bypass is provided by default**. An optional combinational bypass from `cmt_fl_free_*` to `fl_alloc_resp_*` (same-cycle freed register directly to same-cycle allocation of same class) is a permitted performance optimization; see gem5 reference §4.2 for the trade-off (mux + per-class popcount on the allocation critical path).
- **Zero/locked register handling:** Guard G1 (`newPhysReg != prevPhysReg`) naturally handles zero/constant registers (e.g. RISC-V `x0`, mapped to a fixed physical register at init) and initial architectural mappings: such registers have `newPhysReg == prevPhysReg` on every commit/squash path, so they never enter the free/reclaim path. The FreeList has no special zero-register handling and no awareness of which physical registers are currently mapped; it only tracks which are free.

- **C1 fix — count register single write:** The key fix is that `count[c]` must be written ONCE per cycle with the net `+ pushes − pops` value, not twice (once for pops, once for pushes). The previous structure had two separate "Commit updated pointers" loops (§4.1 for pops, §4.2 for pushes) that each wrote `count[c]` — a registered-update race. The unified commit above (§4.2) resolves this by writing `count[c] = prev_count[c] + num_pushes[c] − num_pops[c]` in a single loop, along with `head[c]` and `tail[c]`.
- **Per-class write-port limits for reclamation (mirrors §4.1 read-port serialization):** When per-class reclamation demand exceeds available write ports, Commit is responsible for serializing across cycles (cumulative-demand algorithm, symmetric to Rename's read-port serialization). The FreeList performs no truncation — it accepts whatever `cmt_fl_free_req_*` it receives; Commit must not assert more valid slots for a single class than the per-class write-port budget.

### 4.3 Checkpoint Save

```
if fl_ckpt_save_valid:
    slot = fl_ckpt_save_id
    for c in 0..NumRenameableRegClasses-1:
        ckpt_head[c][slot]  <= head[c]
        ckpt_tail[c][slot]  <= tail[c]
        ckpt_count[c][slot] <= count[c]
    ckpt_valid[slot] <= 1
```

Checkpoint save is a **registered 1-cycle operation** (per ADR 0003). `fl_ckpt_save_done` is asserted one cycle after the save request. Rename is stalled during the save cycle so FreeList and RenameMap observe identical state (see §2.4).

### 4.4 Checkpoint Restore

```
if fl_ckpt_restore_valid:
    slot = fl_ckpt_restore_id
    for c in 0..NumRenameableRegClasses-1:
        head[c]  <= ckpt_head[c][slot]   // registered: committed at next clock edge
        tail[c]  <= ckpt_tail[c][slot]   // registered: committed at next clock edge
        count[c] <= ckpt_count[c][slot]  // registered: committed at next clock edge
```

Checkpoint restore is a registered 1-cycle operation. `fl_ckpt_restore_done` is asserted one cycle after the restore request. Restored registers are available for allocation in the cycle after restore completes (N+1, aligned to impl per CONTEXT item 21).

**Rename stall during restore (ADR 0005):** Rename is stalled from `fl_ckpt_restore_valid` assertion through `fl_ckpt_restore_done`, consistent with the save stall (§2.4). Concurrent allocation/free during pointer restore is forbidden.

**N+1 availability qualification:** N+1 availability assumes the per-class FIFO storage has combinational read (Pure Passive Pattern, matching the CL model and ADR 0003). RTL implementations using registered-output SRAM incur one additional read cycle (N+2); the Restore→forward-replay handoff must then be delayed by one cycle.

### 4.5 Reset and Initialization

On reset:
1. Each per-class FIFO is loaded with all physical registers of that class in ascending index order using the same write-then-advance convention as §4.2 (register `i` → FIFO storage index `i` for `i = 0..NumPhysRegs[c]-1`).
2. `head[c] = 0`, `tail[c] = NumPhysRegs[c]` (i.e. `NumPhysRegs[c] % depth[c]`; `tail` points at the next free slot, consistent with §4.2 push + §4.1 read-then-advance pop), `count[c] = NumPhysRegs[c]`.
3. `ckpt_valid[slot] = 0` for all slots (all checkpoint storage invalidated); `ckpt_head/tail/count` are zeroed.

All classes are loaded **in parallel** during reset (each class has its own independent write port/bank); the reset duration is therefore `max_c(ceil(NumPhysRegs[c] / write_ports_per_class))` cycles — the largest class determines the duration, not the sum. The pipeline must remain stalled until reset completes (no allocation or reclamation may occur during reset).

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

#### 5.3a Checkpoint Save (per ADR 0003)

| Cycle | Event |
|-------|-------|
| N | Rename asserts `fl_ckpt_save_valid` / `fl_ckpt_save_id`. Rename is stalled this cycle (no renames/commits/frees). |
| N+1 | FreeList captures head/tail/count into checkpoint storage (registered). `fl_ckpt_save_done` asserted. |

#### 5.3b Checkpoint Restore

| Cycle | Event |
|-------|-------|
| N | Rename asserts `fl_ckpt_restore_valid` / `fl_ckpt_restore_id`. |
| N+1 | FreeList restores head/tail/count registers. `fl_ckpt_restore_done` asserted. Restored registers available for allocation. |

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
    │       (via cmt_fip_write_* interface; see Rename_Block_Spec.md §1.8 and
    │        Commit_Block_Spec.md §1.5 for the signal definition;
    │        O3_Control_Spec.md §3.4 describes the high-level flow using
    │        freeingInProgress.push() notation)
    │
    ├── ROB walk completes → bc_rob_squashing[tid] deasserted
    │
    └── Commit drains freeingInProgress buffer through cmt_fl_free_req_*
            │
            ▼
    FreeList pushes squashed registers back to their class FIFOs
```

The FreeList is not involved in the `freeingInProgress` protocol directly; it only sees the final reclamation requests on `cmt_fl_free_req_*`.

### 6.4 Superseding Squash FIP Behavior

When a new squash supersedes a prior in-progress squash for `tid`, the `freeingInProgress[tid]` buffer **must be cleared** before the new ROB walk begins — for both prior-state cases: (Phase 2 prior) abandon the current walk, clear FIP, re-walk from the new (older) squash point; (Phase 3 prior) halt drain, clear FIP, perform checkpoint restore from the new squash point (the restore moves the FreeList `tail` back, undoing partially-drained entries), then re-walk. Clearing is combinational and precedes the 1-cycle checkpoint restore. This enforces the §8 constraint 7 invariant "FIP buffer is empty before the new walk begins," bounding `FreeInProgressBufDepth` at `2 × SquashWidth × MaxDestRegs` (the chosen design point per ADR 0002, with `cmt_fip_full` backpressure). `ROBSize × MaxDestRegs` is the no-backpressure worst case (not the chosen design). A near-full threshold is enforced: `cmt_fip_full` is asserted when `entries ≥ depth − SquashWidth × MaxDestRegs` (one-beat headroom). Sufficiency proof: With `cmt_fip_full` asserted at the threshold, the walk stalls before the next beat can overflow. Drain bandwidth is `N_free − commit_frees ≥ 0` per cycle; the buffer never exceeds `depth = 2 × SquashWidth × MaxDestRegs`. The FreeList itself is not involved in FIP clearing (the buffer lives in Commit); it only observes the resulting `cmt_fl_free_req_*` traffic. See [Commit_Block_Spec.md](Commit_Block_Spec.md) for the FIP buffer ownership.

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
| `PhysRegIndexWidth` | Per-class physical register index width | `ceil(log2(max(NumPhysRegs[c])))` |
| `PhysRegIdWidth` | Full physical register ID wire (class field + index field) | `RegClassWidth + PhysRegIndexWidth`; carried on `fl_alloc_resp_phys_reg[]` and `cmt_fl_free_phys_reg[]`. Reclamation path decodes the class field (no separate class side-band on §2.3). Allocation path carries class separately on `fl_alloc_req_reg_class[]` (§2.1) for request routing. |
| `RegClassWidth` | Width of register class selector | `ceil(log2(NumRegClasses))` (3 bits; only 0–6 are valid for allocation) |
| `NumCheckpoints` | Checkpoint slots (globally unique across threads) | 8–16 |
| `SquashCheckpointInterval` | Instructions between checkpoints | 16–32 |
| `MaxPushesBetweenCheckpoints` | Max frees between checkpoints | `SquashCheckpointInterval × MaxDestRegs` |
| `FreeListDepth[c]` | Per-class FIFO depth (oversized) | `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` |
| `write_ports_per_class` | Per-class FIFO write ports during reset | 1–W (W = parallel load ports per class) |
| `FreeInProgressBufDepth` | Per-thread FIP buffer entries (Commit-owned) | `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure per ADR 0002) |

---

## 8. Correctness Constraints

1. **Per-class isolation:** A physical register must be pushed only to the FIFO matching its register class.
2. **No allocation from empty queue:** If `fl_alloc_req_valid[i]` is asserted for an empty class, `fl_alloc_resp_valid[i]` must be deasserted.
3. **FIFO ordering:** Registers must be allocated in the same order they were freed.
4. **Checkpoint completeness:** Checkpoint save/restore must capture and restore head, tail, and count for every class, and set/clear `ckpt_valid[slot]`.
5. **Reset ordering:** FreeList initialization must complete before RenameMap initialization consumes registers.
6. **Guard G1 consistency:** Only registers with `newPhysReg != prevPhysReg` may enter the free path. This applies to commit-time frees of `prevPhysReg`, FIP population with `newPhysReg`, and rename-map restoration during squash. (Naturally handles zero/locked registers.)
7. **FIP buffer overflow prevention:** `FreeInProgressBufDepth` must be at least `2 × SquashWidth × MaxDestRegs` per thread (streaming-drain with back-pressure per ADR 0002), or the implementation must throttle the ROB squash walk to prevent overflow.
8. **FIP drain strict priority (ADR 0002):** When commit-time frees and FIP drain contend for `cmt_fl_free_req_*` slots in the same cycle, commit-time frees take **strict priority**; FIP drain fills remaining slots. FIP cannot starve: commit-time frees are bounded by `commitWidth × MaxDestRegs` per cycle, so at least `N_free − commitWidth × MaxDestRegs` drain slots are available every non-stalled cycle; when commit is stalled, all `N_free` slots are available for drain.
9. **No use-after-free:** A physical register must not be allocated until all in-flight instructions that may read it have drained from IEW. The FIP three-phase protocol guarantees this for squashed registers.
