# FreeList — Block-Level Specification

**Block:** FreeList (Unified Free List)
**Scope:** Physical register allocation and reclamation for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.14, 3.3.2, 3.3.14)

---

## 1. Block Overview

The FreeList manages a pool of available physical registers for each renameable register class. It provides two core operations:

- **`getReg(reg_class)`** — Allocate (pop) the next free physical register of the requested class. Driven by Rename during instruction rename.
- **`addReg(phys_reg)`** — Reclaim (push) a physical register back to its class-specific free list. Driven by Commit at instruction commit (immediate reclamation) or after squash resolution (delayed reclamation via `freeingInProgress`).

The block is organized as an array of per-class FIFO queues (`SimpleFreeList`), one per renameable register class. A separate `freeingInProgress` buffer per thread holds squashed-but-not-yet-safe-to-free physical registers.

---

## 2. Detailed Functionality

### 2.1 Per-Class Free Lists

The FreeList contains `NumRegClasses` independent FIFO queues, one for each renameable register class:

| Index | Class | Enum Value | Renameable | In FreeList |
|-------|-------|------------|------------|-------------|
| 0 | `IntRegClass` | 0 | Yes | Yes |
| 1 | `FloatRegClass` | 1 | Yes | Yes |
| 2 | `VecRegClass` | 2 | Yes | Yes |
| 3 | `VecElemClass` | 3 | Yes | Yes |
| 4 | `VecPredRegClass` | 4 | Yes | Yes |
| 5 | `MatRegClass` | 5 | Yes | Yes |
| 6 | `CCRegClass` | 6 | Yes | Yes |
| 7 | `MiscRegClass` | 7 | No | No |

> `MiscRegClass` uses a fixed architectural-to-physical mapping (no rename) and has no entries in any free list. See [reg_class.hh:59-72](file:///home/cp/gem5/src/cpu/reg_class.hh#L59-L72) for the enum definition and [regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-L103) for the absence of a data-storage `RegFile` for misc registers.

Each per-class queue is a simple FIFO of physical register IDs (`PhysRegIdPtr` / `PhysRegIdWidth`-bit values).

### 2.2 Allocation — `getReg(reg_class)`

```
phys_reg_id ← freeLists[reg_class].front()
freeLists[reg_class].pop()
return phys_reg_id
```

- **Caller:** Rename stage, once per destination register per instruction.
- **Latency:** Combinational — the allocated register ID is available in the same cycle as the request.
- **Empty condition:** If the requested class's queue is empty, `fl_alloc_empty` is asserted and no valid register is returned. Rename must stall (block) when the free list for any needed class is empty.
- **Multi-register allocation:** Instructions with `N` destination registers of the same class require `N` sequential pops from the same per-class queue in the same cycle. The FreeList must support `MaxDestRegs` simultaneous reads from the same class queue.

### 2.3 Reclamation — `addReg(phys_reg)`

```
reg_class ← phys_reg.classValue()
freeLists[reg_class].push(phys_reg)
```

- **Caller:** Commit stage, via the `cmt_fl_free_req_*` signals.
- **Class dispatch:** The `classValue()` of the returned physical register determines which per-class queue receives it. No explicit class signal is needed on the reclamation path — the register ID encodes its class.
- **Latency:** Combinational — the reclaimed register is visible to subsequent `getReg()` calls in the next cycle (write in cycle N, read in cycle N+1, since the Commit→FreeList interface is combinational and the result is latched by the FreeList for next-cycle use by Rename).

### 2.4 Two Reclamation Paths

This spec defines two distinct reclamation paths, both driven by Commit:

#### 2.4.1 Commit-Time Reclamation (Immediate)

When an instruction commits, its `prevPhysReg` (the old mapping now superseded by the committed `newPhysReg`) is freed to the FreeList via:

```
cmt_fl_free_req_valid ← 1
cmt_fl_free_phys_reg  ← committed_inst.prevPhysReg[d]
```

for each destination register `d` of the committing instruction, **only when `newPhysReg[d] != prevPhysReg[d]`**. This guard skips misc/zero registers where no actual rename occurred (the new mapping equals the old one). This is safe because no younger instruction can reference the old mapping after commit — the new mapping is now architecturally committed.

**Source in gem5:** `Rename::removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030), which calls `freeList->addReg(hb_it->prevPhysReg)`. The guard is at [rename.cc:1029](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1029). In this spec, Commit performs this directly, bypassing the Rename history buffer.

#### 2.4.2 Squash-Time Reclamation (Delayed via `freeingInProgress`)

When a squash occurs, squashed instructions' `newPhysReg` values (registers allocated but never committed) cannot be freed immediately — in-flight instructions in IEW may still be reading them. These registers are placed in a per-thread `freeingInProgress` buffer for delayed reclamation.

**Source in gem5:** `Rename::doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966), which calls `freeingInProgress[tid].push_back(hb_it->newPhysReg)`.

### 2.5 `freeingInProgress` Three-Phase Protocol

The protocol ensures that a squashed physical register is not reclaimed while any in-flight instruction in IEW may still read it. The three phases are:

#### Phase 1: Squash Detect

- Commit detects a squash condition (mispredict, exception, interrupt).
- Commit asserts `bc_rob_squashing[tid]` on the backward control bus.
- Rename initiates an ROB walk starting at the squash point sequence number.

#### Phase 2: Delayed Hold

- Rename walks the ROB at `SquashWidth` entries per cycle, from the squash point toward the tail.
- For each ROB entry with `seqNum > squashSeqNum`:
  - Rename restores the rename map: `rmap_set_req(archReg, prevPhysReg)` for each destination where `newPhysReg != prevPhysReg`.
  - Rename pushes each squashed instruction's `newPhysReg` into the `freeingInProgress[tid]` buffer (only entries where `newPhysReg != prevPhysReg`).
- During this phase, the registers in `freeingInProgress` are **held** — not returned to the FreeList.
- The Rename stage is stalled (intermediate rename map state is invalid).

#### Phase 3: Safe Free

- The ROB walk completes (`rob_squash_walk_done` asserted).
- `bc_rob_squashing[tid]` is deasserted.
- Commit drains the `freeingInProgress[tid]` buffer, issuing `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg` for each entry.
- The registers are now safely returned to the FreeList — no in-flight instruction can reference them.

**Drain condition:** Commit drains when `!squash_in_progress[tid]` (an internal flag set when initiating a squash, cleared when the ROB walk completes). This avoids a circular dependency where Commit would read its own `robSquashing` output from the backward bus.

### 2.6 Squash-Time Register Identification

During squash recovery (Phase 2), the ROB provides the data via the squash walk response interface (`rob_squash_walk_*` signals, Section 3.3.4 of the parent spec):

```
for each entry in rob_squash_walk (SquashWidth entries per cycle):
    for d in 0..entry.num_dests-1:
        if entry.new_phys_reg[d] != entry.prev_phys_reg[d]:
            freeingInProgress[tid].push(entry.new_phys_reg[d])
```

The guard `new_phys_reg != prev_phys_reg` skips misc/zero registers where no actual rename occurred (mirrors gem5's check at [rename.cc:957](file:///home/cp/gem5/src/cpu/o3/rename.cc#L957)).

### 2.7 Commit-Time Old Mapping Reclamation

At commit time, the ROB provides `prevPhysReg` and `newPhysReg` for each destination register. Commit issues reclamation for each, guarded by the same `newPhysReg != prevPhysReg` check as Section 2.4.1:

```
for d in 0..committed_inst.num_dests-1:
    if committed_inst.newPhysReg[d] != committed_inst.prevPhysReg[d]:
        cmt_fl_free_req_valid  ← 1
        cmt_fl_free_phys_reg   ← committed_inst.prevPhysReg[d]
```

Source: guard at [rename.cc:1029](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1029), `freeList->addReg()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030).

This happens in the same cycle as commit — the reclamation is combinational and visible to Rename in the next cycle.

### 2.8 Initialization

At construction, the `UnifiedFreeList` constructor delegates to `PhysRegFile::initFreeList()` ([regfile.cc:145](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145)), which bulk-adds **all** physical registers into the per-class free lists:

```
for each class c in {Int, Float, Vec, VecElem, VecPred, Mat, CC}:
    freeLists[c].pushAll(physRegFile.regIds[c])
```

Source: [free_list.cc:49](file:///home/cp/gem5/src/cpu/o3/free_list.cc#L49) (`regFile->initFreeList(this)` in `UnifiedFreeList` constructor).

At boot, every physical register in every renameable class is in the free list. The architectural mappings (e.g., `r0` → `phys_int_0`) are established by the rename map initialization and consume registers from the free list during the first rename pass — the free list itself has no knowledge of reserved registers.

---

## 3. Interfaces

All interfaces are defined in the parent spec. This section consolidates and annotates them from the FreeList perspective.

### 3.1 Rename ↔ FreeList (Section 3.3.2 of Parent Spec)

#### 3.1.1 Rename → FreeList (Allocation Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_req_valid` | 1 | Rename → FreeList | Combinational | Request physical register allocation |
| `fl_alloc_reg_class` | `RegClassWidth` | Rename → FreeList | Combinational | Register class to allocate from (0–6 for renameable classes) |

#### 3.1.2 FreeList → Rename (Allocation Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_resp_valid` | 1 | FreeList → Rename | Combinational | Allocation result valid (same cycle as request) |
| `fl_alloc_phys_reg` | `PhysRegIdWidth` | FreeList → Rename | Combinational | Allocated physical register ID |
| `fl_alloc_empty` | 1 | FreeList → Rename | Combinational | Free list for requested class is empty — Rename must stall |

#### 3.1.3 gem5 Function Call Mapping

- **Allocation:** `freeList->getReg(reg_class)` → returns `phys_reg`
  Source: [free_list.hh:L162](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L162) (`UnifiedFreeList::getReg(RegClassType)`)
  The hardware interface uses the unified form with explicit class selection. In gem5's software implementation, `SimpleRenameMap::rename()` calls the per-class [SimpleFreeList::getReg()](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L95) without an explicit parameter (the class is implicit from the per-class rename map instance).

### 3.2 Commit → FreeList (Section 3.3.14 of Parent Spec)

#### 3.2.1 Commit → FreeList (Reclamation Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fl_free_req_valid` | 1 | Commit → FreeList | Combinational | Free a physical register (immediate commit reclamation or `freeingInProgress` drain) |
| `cmt_fl_free_phys_reg` | `PhysRegIdWidth` | Commit → FreeList | Combinational | Physical register to reclaim |

No explicit register class signal is needed — the FreeList derives the target per-class queue from `cmt_fl_free_phys_reg.classValue()`.

#### 3.2.2 gem5 Function Call Mapping

- **Reclamation:** `freeList->addReg(phys_reg)`
  Source: [free_list.hh:L83](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L83) (`SimpleFreeList::addReg()`) and [free_list.hh:L173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173) (`UnifiedFreeList::addReg()` which dispatches by class).
  In gem5, called indirectly by Rename's `removeFromHistory()`. In this spec, called directly by Commit.

### 3.3 Indirect Inputs (via ROB Squash Walk → Rename)

The `freeingInProgress` buffer is populated by Rename during the ROB squash walk. The relevant signals from the ROB→Rename squash walk response (Section 3.3.4 of the parent spec):

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | `SquashWidth` | Walk entry valid |
| `rob_squash_walk_num_dests[SquashWidth]` | `log2(MaxDestRegs+1) × SquashWidth` | Number of destination registers per entry |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Allocated physical register (pushed to `freeingInProgress`) |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Previous physical register (used for rename map restore guard) |
| `rob_squash_walk_done` | 1 | Walk complete — triggers `freeingInProgress` drain |

### 3.4 Control Signals (from Backward Control Bus)

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_rob_squashing[MaxThreads]` | `MaxThreads` | Commit | ROB is in squash mode — inhibits `freeingInProgress` drain |

---

## 4. Timing

### 4.1 Allocation Path (Rename → FreeList → Rename)

| Event | Cycle | Notes |
|-------|-------|-------|
| Rename asserts `fl_alloc_req_valid` + `fl_alloc_reg_class` | N | Combinational request |
| FreeList responds `fl_alloc_phys_reg` / `fl_alloc_empty` | N | Combinational response (same cycle) |
| Rename uses `fl_alloc_phys_reg` for map table write + scoreboard unset + ROB insertion | N | All in same cycle |
| `fl_alloc_phys_reg` latched into pipeline register | N→N+1 | Visible to downstream stages in cycle N+1 |

**Allocation is a same-cycle combinational operation.** The FreeList FIFO pop and the Rename stage's use of the allocated register ID happen in the same clock cycle.

### 4.2 Reclamation Path (Commit → FreeList)

| Event | Cycle | Notes |
|-------|-------|-------|
| Commit asserts `cmt_fl_free_req_valid` + `cmt_fl_free_phys_reg` | N | Combinational push |
| FreeList registers the reclaimed entry | N | Combinational accept |
| Reclaimed register available for `getReg()` | N+1 | Read-after-write: write in N, visible to read in N+1 |

**Reclamation is combinational in cycle N, visible to Rename allocation in cycle N+1.**

### 4.3 `freeingInProgress` Drain Timing

| Event | Cycle | Notes |
|-------|-------|-------|
| ROB squash walk completes (`rob_squash_walk_done`) | N | Walk phase ends |
| `bc_rob_squashing[tid]` deasserted | N or N+1 | Commit clears internal squash flag |
| Drain begins: Commit pops `freeingInProgress[tid]` entries | N+1 | Issue `cmt_fl_free_req` for each entry |
| Drain rate | Up to `MaxDestRegs` entries per cycle (HW recommendation) | In gem5, all entries are drained in a single pass ([rename.cc:1371-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1371-L1377)). This spec recommends `MaxDestRegs` per cycle for hardware to bound the Commit→FreeList write port width. |
| All entries drained | N+1+D where D = ⌈entries / MaxDestRegs⌉ | Worst case: full ROB squash, `ROBSize × MaxDestRegs` entries |

### 4.4 Timing Summary Table

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| Rename → FreeList | `fl_alloc_req_*` | Combinational (same-cycle) | Free list pop is a simple FIFO read |
| FreeList → Rename | `fl_alloc_resp_*`, `fl_alloc_empty` | Combinational (same-cycle) | Must provide register in same cycle as request |
| Commit → FreeList | `cmt_fl_free_req_*` | Combinational (same-cycle) | PhysReg reclamation must be visible to Rename in next cycle |

---

## 5. Data Structures

### 5.1 Per-Class FIFO Queues

```
SimpleFreeList[NumRegClasses]:
    FIFO queue of PhysRegIdWidth-bit entries
    One queue per renameable register class (0..6)
    Operations: front() + pop() [getReg], push() [addReg], size() [numFreeRegs], empty() [hasFreeRegs]
```

Each queue must support:
- **1 read port** (for `getReg`): combinational front + pop. Multi-register allocation (`MaxDestRegs` per cycle from the same class) requires `MaxDestRegs` read ports per queue, or a multi-ported FIFO design.
- **1 write port** (for `addReg`): combinational push. Multiple reclaimable registers per cycle (from commit or `freeingInProgress` drain) may require multiple write ports.
- **Depth:** `NumPhysRegs[class]` entries per class.

### 5.2 `freeingInProgress` Buffer

```
freeingInProgress[MaxThreads]:
    Per-thread FIFO buffer of PhysRegIdWidth-bit entries
    Operations: push() [Rename during squash walk], pop() + drain [Commit when safe]
```

| Property | Value |
|----------|-------|
| Entries per thread | `FreeInProgressBufDepth` = `ROBSize × MaxDestRegs` (worst case: full ROB squash, every instruction has `MaxDestRegs` destinations) |
| Practical depth | `ROBSize × 2` (sufficient for most ISAs where most instructions have 1–2 destinations) |
| Write ports | `SquashWidth × MaxDestRegs` per cycle (one ROB walk entry's worth of registers) |
| Read ports | `MaxDestRegs` per cycle (drain rate during safe-free phase) |
| Ownership | **Rename writes** (during ROB squash walk), **Commit reads/drains** (when squash confirmed complete) |
| Physical location | Recommended in Commit (proximity to `cmt_fl_free_req` signals) |

### 5.3 Internal State Summary

| State Element | Type | Depth | Width | Ports |
|--------------|------|-------|-------|-------|
| `freeLists[c]` (c = 0..6) | FIFO | `NumPhysRegs[c]` | `PhysRegIdWidth` | R: `MaxDestRegs`, W: `MaxDestRegs` |
| `freeingInProgress[t]` (t = 0..MaxThreads-1) | FIFO | `FreeInProgressBufDepth` | `PhysRegIdWidth` | R: `MaxDestRegs`, W: `SquashWidth × MaxDestRegs` |
| `squash_in_progress[t]` (t = 0..MaxThreads-1) | Register | 1 | 1 | Set on squash initiation, cleared on `rob_squash_walk_done` |

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Defined In |
|-----------|-------------|---------------|------------|
| `NumPhysRegs` | Total physical registers per class | 256–512 | Parent spec Section 3.4.17 |
| `NumRegClasses` | Number of renameable register classes | 7 (Int, Float, Vec, VecElem, VecPred, Mat, CC) | Parent spec Section 5.5; `CCRegClass + 1` in gem5 |
| `MaxThreads` | Number of hardware threads (SMT) | 1–4 | Parent spec Section 5.1 |
| `MaxDestRegs` | Maximum destination registers per instruction | 2–4 | Parent spec Section 3.4.1 |
| `SquashWidth` | ROB entries processed per cycle during squash walk | 4–8 | Parent spec Section 5.1 |
| `ROBSize` | Reorder Buffer entries per thread | 128–512 | Parent spec Section 5.1 |
| `FreeInProgressBufDepth` | Per-thread `freeingInProgress` buffer depth | `ROBSize × 2` (practical), `ROBSize × MaxDestRegs` (worst case) | Parent spec Section 3.3.14 |
| `PhysRegIdWidth` | Bit width of a physical register identifier | `ceil(log2(NumPhysRegs))` | Parent spec Section 3.3.2 |
| `RegClassWidth` | Bit width of register class selector | `ceil(log2(NumRegClasses))` | Parent spec Section 3.3.2 |
| `SeqNumWidth` | Sequence number bit width | 48–64 | Parent spec Section 5.1 |
| `SquashCheckpointInterval` | Instructions between rename map checkpoints | Per-branch or 16–32 | Parent spec Section 5.1; must satisfy `SquashCheckpointInterval × MaxDestRegs ≤ FreeInProgressBufDepth` |

---

## 7. gem5 Deviations

### 7.1 Direct Commit → FreeList Reclamation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Reclamation caller | Rename (`removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030)) | Commit (directly via `cmt_fl_free_req_*` signals) |
| Trigger | Commit signals `doneSeqNum` to Rename via backward bus; Rename walks its `historyBuffer` | Commit knows `prevPhysReg` from ROB entry at commit time; issues reclamation directly |
| Data source for prev-phys-reg | Rename `historyBuffer` (`std::list<RenameHistory>`) | ROB entry field `robii_prev_phys_reg[]` (Section 3.4.16 of parent spec) |
| Complexity | Requires history buffer maintenance in Rename, bidirectional communication | Eliminates history buffer; all reclamation consolidated in Commit |

### 7.2 `freeingInProgress` Ownership Model

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Population | Rename (`doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)) | Rename (during ROB squash walk — same producer, different data source) |
| Drain | Rename (`checkSignalsAndUpdate()` at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377)) | Commit (when `!squash_in_progress[tid]`) |
| Drain condition | `!fromCommit->commitInfo[tid].robSquashing` (read from backward bus) | Internal `squash_in_progress[tid]` flag (avoids circular dependency) |
| `freeList->addReg()` driver | Rename | Commit (consolidates all FreeList reclamation in one block) |
| Buffer physical location | Rename (`rename.hh:367`) | Recommended in Commit (proximity to `cmt_fl_free_req` signals) |

### 7.3 Squash Recovery Data Source

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Rename map restore source | Rename `historyBuffer` | ROB entry (`robii_prev_phys_reg[]`, `robii_flat_dest_reg[]`) |
| `freeingInProgress` register source | Rename `historyBuffer` (`hb_it->newPhysReg`) | ROB squash walk response (`rob_squash_walk_new_phys_reg[][]`) |
| History buffer in Rename | Yes (`std::list<RenameHistory>` at [rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) | **Eliminated** — all data carried in ROB entries |

### 7.4 Multi-Class Queue Selection

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| `getReg()` call | `SimpleRenameMap::rename()` calls per-class `SimpleFreeList::getReg()` (no class parameter — implicit from the per-class rename map instance) | `UnifiedFreeList::getReg(RegClassType)` with explicit class selector on the wire (`fl_alloc_reg_class`) |
| `addReg()` dispatch | `UnifiedFreeList::addReg(PhysRegIdPtr)` at [free_list.hh:173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173) dispatches by `classValue()` | Same — class derived from `cmt_fl_free_phys_reg.classValue()` |

### 7.5 Removal of Rename → FreeList Free Path Signals

The parent spec (Section 3.3.2) defines `fl_free_req_valid` and `fl_free_phys_reg` as Rename → FreeList signals for register reclamation, and maps them to `freeList->addReg()` called by Rename's `removeFromHistory()`. This block spec **removes** those signals entirely. All register reclamation flows through the Commit → FreeList interface (`cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg`), consolidating the free path in one block. See Sections 2.4, 2.7, and 7.1.

---

## 8. Functional Correctness Constraints

1. **No double-free:** A physical register must not be reclaimed while it is still the current mapping for any in-flight instruction. The `freeingInProgress` protocol guarantees this by delaying squash-time reclamation until all younger instructions are flushed from IEW.

2. **No use-after-free:** A physical register reclaimed via `cmt_fl_free_req` must not be read by any in-flight instruction. For commit-time reclamation (`prevPhysReg`), this is guaranteed because the instruction is committing and the new mapping is already established. For squash-time reclamation (`freeingInProgress` drain), this is guaranteed by the three-phase protocol.

3. **No allocation from empty queue:** Rename must stall (`fl_alloc_empty`) when the requested class's free list is empty. The number of outstanding allocations (registers in flight between Rename and Commit) plus the free list count must equal `NumPhysRegs[class]`.

4. **Per-class isolation:** Registers from one class must never appear in another class's free list. The class-dispatch logic in `addReg()` (based on `classValue()`) ensures this.

5. **`freeingInProgress` buffer overflow prevention:** The buffer depth `FreeInProgressBufDepth` must be ≥ `SquashCheckpointInterval × MaxDestRegs` to guarantee that a single squash walk cannot overflow the buffer.

6. **Thread isolation (SMT):** Each thread's `freeingInProgress` buffer is independent. The per-class free lists are shared across threads (physical registers are not partitioned per thread). Allocation contention between threads is arbitrated by the Rename stage, not by the FreeList.
