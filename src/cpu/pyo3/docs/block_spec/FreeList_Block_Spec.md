# FreeList — Block-Level Specification

**Block:** FreeList (Unified Free List)
**Scope:** Physical register allocation and reclamation for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.14, 3.3.2, 3.3.14)

---

## 1. Block Overview

The FreeList manages a pool of available physical registers for each renameable register class. It provides two core operations:

- **`getReg(reg_class)`** — Allocate (pop) the next free physical register of the requested class. Driven by Rename during instruction rename. The allocation interface is vectorized to `MaxWidth × MaxDestRegs` slots, supporting simultaneous allocation of all destination registers across all instructions renamed in a single cycle.
- **`addReg(phys_reg)`** — Reclaim (push) a physical register back to its class-specific free list. Driven by Commit at instruction commit (immediate reclamation) or after squash resolution (delayed reclamation via `freeingInProgress` (FIP)). The reclamation interface is vectorized to `MaxWidth × MaxDestRegs` slots, supporting multiple frees per cycle from both commit-time reclamation and FIP drain.

The block is organized as an array of per-class FIFO queues (`SimpleFreeList`), one per renameable register class. A separate `freeingInProgress` (abbreviated **FIP**) buffer per thread, physically located in Commit, holds squashed-but-not-yet-safe-to-free physical registers. Rename populates the buffer during squash walk via an explicit write interface to Commit; Commit drains the buffer to the FreeList when safe.

---

## 2. Detailed Functionality

### 2.1 Per-Class Free Lists

The FreeList contains `NumRegClasses` independent FIFO queues, one for each renameable register class:

| Index | Class | Enum Value | Renameable | In FreeList | Queue Capacity |
|-------|-------|------------|------------|-------------|----------------|
| 0 | `IntRegClass` | 0 | Yes | Yes | `NumPhysIntRegs` |
| 1 | `FloatRegClass` | 1 | Yes | Yes | `NumPhysFloatRegs` |
| 2 | `VecRegClass` | 2 | Yes | Yes | `NumPhysVecRegs` |
| 3 | `VecElemClass` | 3 | Yes | Yes | `NumPhysVecElemRegs` |
| 4 | `VecPredRegClass` | 4 | Yes | Yes | `NumPhysVecPredRegs` |
| 5 | `MatRegClass` | 5 | Yes | Yes | `NumPhysMatRegs` |
| 6 | `CCRegClass` | 6 | Yes | Yes | `NumPhysCCRegs` |
| 7 | `MiscRegClass` | 7 | No | No | N/A |

> **Note on physical FIFO depth:** The "Queue Capacity" column shows the logical capacity (`NumPhysRegs[c]`). The actual physical circular buffer depth is oversized to `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` to prevent wrap-around corruption when checkpoints are active — see Section 5.1 and Section 2.11.3 for the full analysis. Implementers must not size the FIFO at exactly `NumPhysRegs[c]` if checkpoint-based recovery is used.

> `MiscRegClass` uses a fixed architectural-to-physical mapping (no rename) and has no entries in any free list. Misc registers (CSRs, control registers) are never renamed — each architectural misc register maps to a fixed physical location, so no free list allocation or reclamation is needed. Their data values live in the `ThreadContext` (CSR file), not in the `PhysRegFile`. See [reg_class.hh:59-72](file:///home/cp/gem5/src/cpu/reg_class.hh#L59-L72) for the enum definition and [regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-L103) for the absence of a data-storage `RegFile` for misc registers.

Each per-class queue is a simple FIFO of physical register IDs (`PhysRegIdPtr` / `PhysRegIdWidth`-bit values). The physical register ID encodes its class via `classValue()`, enabling automatic class dispatch on the reclamation path without an explicit class signal.

### 2.2 Allocation — `getReg(reg_class)`

```
for each valid slot i in 0..(MaxWidth × MaxDestRegs - 1):
    if fl_alloc_req_valid[i]:
        reg_class ← fl_alloc_req_reg_class[i]
        if !freeLists[reg_class].empty():
            fl_alloc_resp_phys_reg[i] ← freeLists[reg_class].front()
            freeLists[reg_class].pop()
            fl_alloc_resp_valid[i] ← 1
        else:
            fl_alloc_resp_valid[i] ← 0
```

- **Caller:** Rename stage, once per destination register per instruction.
- **Vectorization:** The interface has `MaxWidth × MaxDestRegs` allocation slots, indexed by `(inst_idx, dest_idx)` where `inst_idx ∈ [0, MaxWidth)` and `dest_idx ∈ [0, MaxDestRegs)`. Each slot carries an independent valid bit and register class. This supports the worst case where all `MaxWidth` instructions renamed in a cycle each have `MaxDestRegs` destination registers.
- **Latency:** Combinational — the allocated register ID is available in the same cycle as the request. In the pseudocode above, `front()` and `pop()` are shown as separate operations for clarity, but in a hardware circular buffer SRAM implementation (Section 5.1), they constitute a single read-and-advance operation within the same clock cycle: the "front" is a combinational read from the SRAM at the `head` pointer address, and "pop" increments the `head` pointer and decrements `count`. There is no sequential dependency between them — both occur in the same cycle.
- **Empty condition:** If the requested class's queue is empty, `fl_alloc_resp_valid[i]` is deasserted for that slot and no register is popped. The corresponding `fl_alloc_resp_phys_reg[i]` value is **undefined** — Rename must not consume it. In gem5, `SimpleFreeList::getReg()` at [free_list.hh:97](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L97) asserts `!freeRegs.empty()` and panics on empty; the hardware interface provides a graceful alternative via the valid/invalid handshake. Additionally, the per-class status signals `fl_alloc_empty[NumRegClasses]` are always valid and indicate which classes have empty free lists. Rename must check these signals as part of its `canRename()` decision before issuing allocation requests.
- **Per-class FIFO read ports:** In the worst case, all `MaxWidth × MaxDestRegs` slots may target the same class queue, requiring `MaxWidth × MaxDestRegs` read ports. A practical hardware implementation may limit per-class read ports to `MaxDestRegs` (sufficient for a single instruction's destinations in one class) and serialize across instructions, or use a multi-ported FIFO design. **When per-class read ports are limited:** Rename must not issue more allocation requests for a single class than the available read ports per cycle. If a rename bundle requires more allocations from a class than the available read ports, Rename must stall the excess instructions (they are not issued that cycle) — the FreeList does not accept partial requests for a given slot. The `fl_alloc_count[]` signal (Section 3.1.3) enables Rename to compute the exact per-class demand and determine how many instructions can proceed given the port constraint. A multi-cycle allocation approach (where Rename issues partial bundles across multiple cycles) is also valid but increases rename latency for the stalled instructions.

**Concrete serialization algorithm when per-class read ports are limited to `P` (recommended: `P = MaxDestRegs`):**

```
// Rename computes per-class allocation demand for the current bundle
per_class_demand[c] ← sum over inst_idx 0..MaxWidth-1:
    count of dest regs in inst[inst_idx] belonging to class c

// Determine how many instructions can proceed
cumulative_demand[c] ← 0
for inst_idx in 0..MaxWidth-1:
    for d in 0..inst[inst_idx].num_dests-1:
        c ← inst[inst_idx].dest_class[d]
        if cumulative_demand[c] + 1 > P:
            // This instruction exceeds port limit; truncate bundle here
            stall_from ← inst_idx
            break
        cumulative_demand[c] ← cumulative_demand[c] + 1

// Only issue fl_alloc_req_valid for inst_idx < stall_from
```

This algorithm ensures that Rename truncates the bundle to the largest prefix of instructions whose combined per-class allocation demand does not exceed the available read ports. Stalled instructions are retried in the next cycle. The `fl_alloc_count[]` signal is used to verify that the free list has sufficient entries for the admitted prefix before issuing requests.

**`canRenameBundle()` is necessary but not sufficient when per-class read ports are limited.** The `canRenameBundle()` pre-check verifies that sufficient free registers exist for the entire rename bundle (using `fl_alloc_count[]`). However, when per-class read ports are limited (e.g., `P = MaxDestRegs`), the port serialization algorithm above may truncate the bundle even though `canRenameBundle()` passed — because the per-class allocation demand across instructions exceeds the available read ports for a specific class, even though the free list has enough entries. This is a **performance** concern, not a correctness bug: the truncated instructions simply retry in the next cycle. Implementers should be aware that `canRenameBundle()` passing does not guarantee the full bundle will be issued when per-class read ports are constrained. The serialization algorithm's truncation is the authoritative decision point — `canRenameBundle()` is a necessary pre-filter that avoids issuing requests for classes with insufficient free entries, but it cannot predict port contention across instructions within the bundle.

### 2.3 Reclamation — `addReg(phys_reg)`

```
for each valid slot j in 0..(MaxWidth × MaxDestRegs - 1):
    if cmt_fl_free_req_valid[j]:
        reg_class ← cmt_fl_free_phys_reg[j].classValue()
        freeLists[reg_class].push(cmt_fl_free_phys_reg[j])
```

- **Caller:** Commit stage, via the `cmt_fl_free_req_*` signals.
- **Vectorization:** The interface has `MaxWidth × MaxDestRegs` reclamation slots. Commit internally arbitrates between commit-time frees (priority) and `freeingInProgress` drain, multiplexing both sources onto these ports. When fewer instructions commit in a cycle, the unused ports are available for `freeingInProgress` drain.
- **Class dispatch:** The `classValue()` of the returned physical register determines which per-class queue receives it. No explicit class signal is needed on the reclamation path.
- **Latency:** Combinational — the reclaimed register is visible to subsequent `getReg()` calls in the next cycle (write in cycle N, read in cycle N+1).
- **Per-class FIFO write ports:** In the worst case, all `MaxWidth × MaxDestRegs` slots may target the same class queue, requiring `MaxWidth × MaxDestRegs` write ports. A practical hardware implementation may limit per-class write ports and spread reclamation across cycles. **When per-class write ports are limited:** If the total number of valid `cmt_fl_free_req_*` entries targeting a single class exceeds the available write ports for that class, the excess entries must be serialized across cycles. Since the FreeList does not provide backpressure on the `cmt_fl_free_req_*` interface (Section 2.10), the serialization must be handled by Commit — either by buffering excess entries in a small per-class write buffer within Commit, or by limiting the number of entries driven on the `cmt_fl_free_req_*` interface per class per cycle. The recommended approach is to provide sufficient per-class write ports (at least `MaxDestRegs` per class) to avoid serialization under typical operation; if area constraints require fewer ports, Commit must implement internal buffering to absorb temporary surges.

### 2.4 Two Reclamation Paths

This spec defines two distinct reclamation paths, both driven by Commit through the same vectorized `cmt_fl_free_req_*` interface:

#### 2.4.1 Commit-Time Reclamation (Immediate)

When an instruction commits, its `prevPhysReg` (the old mapping now superseded by the committed `newPhysReg`) is freed to the FreeList via:

```
for d in 0..committed_inst.num_dests-1:
    if committed_inst.newPhysReg[d] != committed_inst.prevPhysReg[d]:
        cmt_fl_free_req_valid[j]  ← 1
        cmt_fl_free_phys_reg[j]   ← committed_inst.prevPhysReg[d]
```

for each destination register `d` of the committing instruction, **only when `newPhysReg[d] != prevPhysReg[d]`** (**Guard G1**). This guard skips misc/zero registers where no actual rename occurred (the new mapping equals the old one). Guard G1 is applied identically in all reclamation and squash contexts — see Section 2.6, Section 2.7, and constraint 7. This is safe because no younger instruction can reference the old mapping after commit — the new mapping is now architecturally committed. **SMT safety note:** In SMT configurations, a younger instruction from a different thread could theoretically reference the same physical register if it was previously freed and reallocated. However, since the FreeList is shared and FIFO-ordered (constraint 9), a `prevPhysReg` freed at commit time is pushed to the tail of the per-class FIFO and will not be reallocated until all previously freed registers of that class are consumed. This FIFO ordering guarantee provides an implicit safety window: the freed register cannot be immediately reallocated to another thread, ensuring that no in-flight instruction from any thread can reference it by the time it is allocated again.

**Source in gem5:** `Rename::removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030), which calls `freeList->addReg(hb_it->prevPhysReg)`. The guard is at [rename.cc:1029](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1029). In this spec, Commit performs this directly, bypassing the Rename history buffer (see Section 7.1 for the full deviation analysis).

#### 2.4.2 Squash-Time Reclamation (Delayed via `freeingInProgress`)

When a squash occurs, squashed instructions' `newPhysReg` values (registers allocated but never committed) cannot be freed immediately — in-flight instructions in IEW may still be reading them. These registers are placed in a per-thread `freeingInProgress` buffer for delayed reclamation.

**Source in gem5:** `Rename::doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966), which calls `freeingInProgress[tid].push_back(hb_it->newPhysReg)`.

### 2.5 `freeingInProgress` Three-Phase Protocol

The protocol ensures that a squashed physical register is not reclaimed while any in-flight instruction in IEW may still read it. The `freeingInProgress` buffer is physically located in Commit in this spec. In gem5, `freeingInProgress` is a member of the Rename class ([rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367): `std::vector<PhysRegIdPtr> freeingInProgress[MaxThreads]`), populated by `Rename::doSquash()` and drained by `Rename::checkSignalsAndUpdate()`. This spec relocates the buffer to Commit to consolidate all FreeList reclamation in one block and eliminate the Rename → FreeList free path (see Section 7.2 for the full deviation analysis). Rename writes to the buffer via the `cmt_fip_write_*` interface during the squash walk; Commit reads and drains it to the FreeList when the squash is confirmed complete.

The three phases are:

#### Phase 1: Squash Detect

- Commit detects a squash condition (mispredict, exception, interrupt).
- Commit asserts `bc_rob_squashing[tid]` on the backward control bus.
- Commit sets its internal `squash_in_progress[tid]` flag.
- Rename initiates an ROB walk starting at the squash point sequence number.

#### Phase 2: Delayed Hold

- Rename walks the ROB at `SquashWidth` entries per cycle, from the squash point toward the tail.
- For each ROB entry with `seqNum > squashSeqNum`:
  - Rename restores the rename map: `rmap_set_req(archReg, prevPhysReg)` for each destination where `newPhysReg != prevPhysReg` (**Guard G1**, Section 2.4.1).
  - Rename pushes each squashed instruction's `newPhysReg` into the `freeingInProgress[tid]` buffer via the `cmt_fip_write_*` interface (only entries where **Guard G1** holds).
- During this phase, the registers in `freeingInProgress` are **held** — not returned to the FreeList.
- The Rename stage is stalled (intermediate rename map state is invalid).

#### Phase 3: Safe Free

- The ROB walk completes (`rob_squash_walk_done` asserted).
- `bc_rob_squashing[tid]` is deasserted.
- Commit clears its internal `squash_in_progress[tid]` flag.
- **Ownership handoff:** At this point, ownership of `freeingInProgress[tid]` transfers from Rename (which populated it during Phase 2) to Commit (which will drain it in Phase 3). Rename must not write to `freeingInProgress[tid]` after `rob_squash_walk_done` is asserted; Commit must not drain before `rob_squash_walk_done` is asserted. This handoff is naturally enforced by the three-phase protocol: Phase 2 ends when the walk completes, and Phase 3 begins immediately after.
- Commit drains the `freeingInProgress[tid]` buffer, issuing `cmt_fl_free_req_valid` / `cmt_fl_free_phys_reg` for each entry via the vectorized reclamation interface. **Drain begins in the cycle following `rob_squash_walk_done` assertion** (registered timing): the internal `squash_in_progress[tid]` flag is cleared at the rising edge of the cycle in which `rob_squash_walk_done` is asserted, and drain logic evaluates the flag combinationally in the next cycle. Drain uses reclamation ports not consumed by commit-time frees in that cycle, at a rate of up to `MaxWidth × MaxDestRegs` entries per cycle (the full vectorized interface bandwidth). Bulk reclaim is a **multi-cycle iteration**: the `freeingInProgress` buffer is drained over `D = ⌈entries / available_ports_per_cycle⌉` cycles, where `available_ports_per_cycle = MaxWidth × MaxDestRegs − commit_time_frees_this_cycle`. This is not a single-cycle snapshot — each cycle pops up to `available_ports_per_cycle` entries from the buffer head and pushes them into the per-class FreeList FIFOs. **Drain is attempted every cycle** when `!squash_in_progress[tid]` and `freeingInProgress[tid]` is not empty — it is not gated by the absence of commit-time frees. In cycles where commit-time frees consume all ports, FIP drain is deferred to the next cycle, but drain resumes as soon as any port is available. **Note:** FIP drain shares the `cmt_fl_free_req_*` ports with commit-time frees for the same thread — see Section 2.10 for the arbitration policy that governs how these two sources are multiplexed onto the shared interface.
- The registers are now safely returned to the FreeList — no in-flight instruction can reference them.

**Drain condition:** Commit drains when `!squash_in_progress[tid]` (an internal flag set when initiating a squash, cleared when the ROB walk completes). This avoids a circular dependency where Commit would read its own `robSquashing` output from the backward bus.

#### Superseding Squash Behavior

A superseding squash occurs when a new squash is initiated for thread `tid` while a prior squash for the same thread is still in progress (Phase 2 or Phase 3). The new squash always targets an earlier (older) sequence number than the in-progress squash, since mispredictions are resolved in program order.

**When the prior squash is in Phase 2 (ROB walk in progress):**

1. The current ROB walk is **abandoned** — the walk state is reset to the new squash point.
2. The `freeingInProgress[tid]` buffer is **cleared** before the new squash walk begins. Entries from the abandoned walk are discarded because: (a) the new squash walk will re-walk the entire region from the new squash point to the ROB tail, which is a superset of the abandoned walk's region, and (b) keeping partial entries from the abandoned walk would cause double-counting when the new walk re-identifies those same registers.
3. A new ROB walk begins from the new squash point, populating `freeingInProgress[tid]` with entries from the larger squashed region.
4. The `squash_in_progress[tid]` flag remains set — it was already set by the prior squash.

**When the prior squash is in Phase 3 (FIP drain in progress):**

1. The FIP drain is **halted** — `squash_in_progress[tid]` is re-set (it may have been cleared if the prior walk had completed).
2. The `freeingInProgress[tid]` buffer is **cleared** — any entries that were being drained are discarded. These entries correspond to registers from the prior squash region that are a subset of the new squash region. The new squash walk will re-identify all registers that need to be freed, including those that were already partially drained.
3. **Checkpoint restore is performed** from the new (earlier) squash point's checkpoint. This restores the FreeList head/tail/count pointers and the rename map to the state at the new checkpoint, which automatically undoes the partially-drained FIP entries that were already returned to the FreeList (the tail pointer moves back, removing those entries). See Section 2.11.2 for the checkpoint restore mechanism and Section 2.11.4 for the interaction with `freeingInProgress`. **Ordering requirement:** The FIP buffer clearing (step 2) is combinational and occurs before the checkpoint restore (step 3), which takes 1 cycle. This ordering ensures that: (a) the FIP buffer is empty when the new ROB gap walk begins, and (b) the checkpoint restore correctly moves the FreeList tail pointer back past any entries that were already drained from the FIP buffer. Both orderings (clear-then-restore vs. restore-then-clear) produce the same final state, but clear-then-restore is the natural hardware implementation since the FIP buffer clear is a combinational operation that can be performed in the same cycle as the squash detection.
4. A new ROB walk begins from the new squash point, covering both the gap between the checkpoint and the squash point (populating FIP with gap entries) and the squash region from the squash point to the ROB tail (populating FIP with squash entries).
5. The `squash_in_progress[tid]` flag is set.

**Key invariant:** After a superseding squash, the `freeingInProgress[tid]` buffer is always empty before the new walk begins. This ensures the buffer never contains stale entries from an abandoned walk. The worst-case buffer occupancy remains `ROBSize × MaxDestRegs` (same as a single squash), because only one squash per thread is ever in progress at a time.

**gem5 behavior comparison:** In gem5, `doSquash()` at [rename.cc:934](file:///home/cp/gem5/src/cpu/o3/rename.cc#L934) does **not** explicitly clear `freeingInProgress[tid]` on a superseding squash — it continues appending to the buffer. This is safe in gem5 because the history buffer entries are erased as they are processed ([rename.cc:984](file:///home/cp/gem5/src/cpu/o3/rename.cc#L984)), so a new `doSquash()` call only processes entries not yet consumed by the prior call. The hardware model differs because the ROB walk is re-initiated from a new starting point, potentially re-visiting entries that were already walked. Clearing the buffer avoids double-counting in this scenario.

### 2.6 Squash-Time Register Identification

During squash recovery (Phase 2), the ROB provides the data via the squash walk response interface (`rob_squash_walk_*` signals, Section 3.3.4 of the parent spec). Rename extracts the squashed `newPhysReg` values and writes them to the `freeingInProgress` buffer via the `cmt_fip_write_*` interface:

```
slot ← 0
for each entry e in rob_squash_walk (SquashWidth entries per cycle):
    for d in 0..entry.num_dests-1:
        if entry.new_phys_reg[d] != entry.prev_phys_reg[d]:
            cmt_fip_write_valid[slot]    ← 1
            cmt_fip_write_phys_reg[slot] ← entry.new_phys_reg[d]
            slot ← slot + 1
cmt_fip_write_thread ← tid
```

The guard `new_phys_reg != prev_phys_reg` (**Guard G1**, see Section 2.4.1) skips misc/zero registers where no actual rename occurred (mirrors gem5's check at [rename.cc:957](file:///home/cp/gem5/src/cpu/o3/rename.cc#L957)).

### 2.7 Commit-Time Old Mapping Reclamation

At commit time, the ROB provides `prevPhysReg` and `newPhysReg` for each destination register. Commit issues reclamation for each, guarded by **Guard G1** (`newPhysReg != prevPhysReg`, see Section 2.4.1):

```
slot ← 0
for each committing instruction:
    for d in 0..committed_inst.num_dests-1:
        if committed_inst.newPhysReg[d] != committed_inst.prevPhysReg[d]:
            cmt_fl_free_req_valid[slot]  ← 1
            cmt_fl_free_phys_reg[slot]   ← committed_inst.prevPhysReg[d]
            slot ← slot + 1
```

Source: guard at [rename.cc:1029](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1029), `freeList->addReg()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030).

This happens in the same cycle as commit — the reclamation is combinational and visible to Rename in the next cycle.

### 2.8 Initialization and Reset

#### 2.8.1 Power-On Initialization

At construction, the `UnifiedFreeList` constructor delegates to `PhysRegFile::initFreeList()` ([regfile.cc:145](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145)), which bulk-adds **all** physical registers into the per-class free lists:

```
for each class c in {Int, Float, Vec, VecElem, VecPred, Mat, CC}:
    freeLists[c].pushAll(physRegFile.regIds[c])
```

Source: [free_list.cc:49](file:///home/cp/gem5/src/cpu/o3/free_list.cc#L49) (`regFile->initFreeList(this)` in `UnifiedFreeList` constructor).

The construction-time partitioning proceeds as follows:

1. **PhysRegFile creates PhysRegId arrays per class** ([regfile.cc:85-141](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L85-L141)): Each class `c` gets a contiguous array of `NumPhysRegs[c]` PhysRegId objects, with sequential indices `0..NumPhysRegs[c]-1` and a monotonically increasing flat index across all classes. The arrays are: `intRegIds[0..NumPhysIntRegs-1]`, `floatRegIds[0..NumPhysFloatRegs-1]`, `vecRegIds[0..NumPhysVecRegs-1]`, `vecElemIds[0..NumPhysVecElemRegs-1]`, `vecPredRegIds[0..NumPhysVecPredRegs-1]`, `matRegIds[0..NumPhysMatRegs-1]`, `ccRegIds[0..NumPhysCCRegs-1]`. MiscRegIds are created but not added to any free list.

2. **initFreeList() bulk-adds each class's PhysRegId array to the corresponding per-class FIFO** ([regfile.cc:145-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145-L194)): `freeList->addRegs(intRegIds.begin(), intRegIds.end())` for each class. The `addRegs()` template ([free_list.hh:86-92](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L86-L92)) iterates the array and calls `freeRegs.push(&reg)` for each entry, populating the FIFO in index order.

3. **Post-initialization state:** After `initFreeList()` completes, each per-class FIFO `freeLists[c]` contains exactly `NumPhysRegs[c]` entries in ascending physical register index order. No registers have been consumed yet — the initial architectural mappings (e.g., `r0 → phys_int_0`) are established by the rename map initialization, which calls `getReg()` to consume registers from the free list during the first rename pass. **Two-phase initialization:** The full initialization proceeds in two phases: **Phase A (FreeList load):** `initFreeList()` populates all per-class FIFOs, resulting in `count[c] = NumPhysRegs[c]` for each class. **Phase B (RenameMap init consumes):** `UnifiedRenameMap::init()` at [rename_map.cc:58-82](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L58-L82) calls `freeList->getReg()` for each architectural register, consuming `NumArchRegs[c]` entries per class. After Phase B, `count[c] = NumPhysRegs[c] − NumArchRegs[c]` for each class — these are the registers available for dynamic rename at runtime. Phase A must complete before Phase B begins (see "Initialization ordering dependency" below).

At boot, every physical register in every renameable class is in the free list. The architectural mappings (e.g., `r0 → phys_int_0`) are established by the rename map initialization and consume registers from the free list during the first rename pass — the free list itself has no knowledge of reserved registers.

**Initialization ordering dependency:** The FreeList must be fully initialized (all per-class FIFOs loaded with `NumPhysRegs[c]` entries) before the rename map initialization begins. The rename map initialization calls `getReg()` to consume registers from the free list for the initial architectural mappings. If the FreeList is not yet populated when `getReg()` is called, the allocation will fail (empty queue) and the architectural mappings will not be established correctly. In gem5, this ordering is implicit in the constructor chain: `UnifiedFreeList` constructor calls `regFile->initFreeList(this)` at [free_list.cc:49](file:///home/cp/gem5/src/cpu/o3/free_list.cc#L49), which populates all FIFOs before any `getReg()` calls occur during `UnifiedRenameMap::init()`. In hardware, the reset sequence must enforce this ordering: FreeList load completes first, then rename map initialization proceeds.

In hardware, initialization is a sequential load: each per-class FIFO is loaded with all `NumPhysRegs[c]` entries for class `c` during the reset sequence. This can be implemented as a counter-driven load that pushes sequential physical register IDs into each queue. The load for class `c` takes `⌈NumPhysRegs[c] / write_ports_per_cycle⌉` cycles. All classes can be loaded in parallel if independent write ports are provided per class. **Reset sequence duration:** With one write port per class, the total reset duration is `max_c(NumPhysRegs[c])` cycles (the largest class determines the duration). For `NumPhysRegs = 512` and one write port per class, the reset takes 512 cycles. With `W` write ports per class, the duration reduces to `⌈NumPhysRegs_max / W⌉` cycles. If all classes are loaded in parallel with per-class write ports, the total duration equals the load time of the largest class. The pipeline must remain stalled until the reset sequence completes — no allocation or reclamation may occur during reset.

**Hardware equivalent of `addRegs()` (bulk queue insertion):** In gem5, `SimpleFreeList::addRegs()` at [free_list.hh:86-92](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L86-L92) is a template function that iterates over a range of `PhysRegId` objects and calls `freeRegs.push(&reg)` for each entry. It is used exclusively during initialization by `PhysRegFile::initFreeList()` at [regfile.cc:145-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145-L194), which calls `freeList->addRegs(intRegIds.begin(), intRegIds.end())` for each class. In hardware, this bulk insertion has no runtime equivalent — it is a construction-time operation performed during the reset sequence. The hardware implementation uses a counter-driven sequential load (described above) rather than a runtime bulk-insertion function. The `addRegs()` template has no counterpart in the operational (post-reset) hardware interface; all runtime reclamation uses the single-register `addReg()` path via the `cmt_fl_free_req_*` interface. **The `addRegs()` bulk-insert operation is valid only during reset/initialization. All runtime reclamation must use the single-register `cmt_fl_free_req_*` interface — no runtime bulk-insert interface exists.**

#### 2.8.2 Reset (Full Pipeline Flush)

On a full pipeline reset (e.g., context switch or system reset):

1. All per-class free lists are re-initialized to contain all physical registers (same as power-on).
2. All `freeingInProgress[tid]` buffers are cleared for every thread.
3. All `squash_in_progress[tid]` flags are cleared.
4. The rename map is re-initialized to its architectural state, consuming the initial mappings from the free list.

In hardware, reset is typically a multi-cycle operation: a reset signal triggers the sequential load of all free list FIFOs and the clearing of all FIP buffers. The pipeline remains stalled until reset completes.

### 2.9 SMT Considerations

The FreeList operates in an SMT (Simultaneous Multithreading) context with the following properties:

1. **Shared free list pool:** The per-class free lists are shared across all hardware threads. Physical registers are not partitioned per thread. This maximizes register utilization but introduces inter-thread contention.

2. **Per-thread `freeingInProgress` buffers:** Each thread has an independent `freeingInProgress[tid]` buffer. Squash recovery for one thread does not affect another thread's buffer.

3. **Per-thread squash state:** The `squash_in_progress[tid]` flag is per-thread. Multiple threads can be in squash recovery simultaneously, each draining its own FIP buffer independently.

4. **Allocation arbitration:** When multiple threads attempt to allocate from the same class simultaneously, the Rename stage arbitrates between them. The FreeList itself does not perform thread-level arbitration — it simply responds to whatever allocation requests appear on its interface. Rename is responsible for ensuring that its per-thread allocation requests are fairly multiplexed onto the `fl_alloc_req_*` signals. **Recommended arbitration policy:** Round-robin among threads with pending rename bundles, which provides fairness and prevents starvation. Rename must re-check `fl_alloc_empty[]` each cycle after arbitration, since another thread may have consumed the last register of a class in the previous cycle.

5. **Per-class empty flags are global:** The `fl_alloc_empty[NumRegClasses]` status signals reflect the global availability of registers in each class, regardless of which thread is querying. A thread may see a class as non-empty but fail to allocate if another thread consumes the last register in the same cycle. Rename must handle this race condition (e.g., by re-checking `fl_alloc_empty` each cycle and stalling threads that lose the arbitration). If Rename issues an allocation request for a class whose free list is empty due to this race, `fl_alloc_resp_valid[i]` is deasserted and `fl_alloc_resp_phys_reg[i]` is undefined — Rename must not consume it (see constraint 14 in Section 8).

6. **FIFO ordering non-determinism across threads:** Since the per-class free lists are shared across threads and FIFO ordering is preserved (constraint 9), the specific physical registers each thread receives depend on the freeing order across all threads. In hardware, the freeing order is determined by the interleaved commit timing of different threads, which is non-deterministic — a thread that frees many registers (e.g., a compute-heavy thread) will "donate" its registers to the shared pool, and those registers may be allocated by any thread in FIFO order. This is a deviation from gem5's deterministic sequential model, where `addReg()` calls within a single `tick()` are processed in a fixed order. The non-determinism does not affect correctness (any free register is a valid allocation), but it means that hardware execution is not bit-for-bit reproducible across runs with different thread interleavings. This is an inherent property of SMT hardware and is not a spec defect.

7. **FIP write thread identification:** The `cmt_fip_write_thread` signal identifies which thread's FIP buffer receives the current batch of writes. Since a squash walk is always for a single thread, all `SquashWidth × MaxDestRegs` slots in a given cycle target the same thread's buffer.

### 2.10 Reclamation Port Arbitration

The `cmt_fl_free_req_*` vectorized interface has `MaxWidth × MaxDestRegs` slots shared between two reclamation sources: commit-time frees and `freeingInProgress` drain. Both sources originate from Commit and are multiplexed by Commit before driving the FreeList interface. This section defines the arbitration policy and behavior when both sources contend for ports. **Note:** The arbitration logic described here is implemented in Commit, not in the FreeList. The FreeList unconditionally accepts all valid `cmt_fl_free_req_*` slots — it performs no arbitration. This section is included in the FreeList block spec because the arbitration policy determines the effective bandwidth available at the FreeList's reclamation interface. **Implementers focused on the FreeList should treat the `cmt_fl_free_req_*` interface as a simple write port with no backpressure; the arbitration complexity is entirely within Commit's domain.**

#### 2.10.1 Arbitration Policy

Commit implements **strict priority** between the two reclamation sources:

1. **Commit-time frees (highest priority).** The `prevPhysReg` of committing instructions must be reclaimed immediately. Delaying commit-time reclamation causes a false `fl_alloc_empty` indication, stalling Rename unnecessarily.
2. **`freeingInProgress` drain (lower priority).** Squash-recovery registers are drained opportunistically into remaining slots.

The arbitration is at the **per-cycle** level: in each cycle, Commit first fills as many `cmt_fl_free_req_*` slots as needed for commit-time frees, then fills the remaining slots from the `freeingInProgress` drain queue.

#### 2.10.2 Slot Allocation Algorithm

```
available_slots ← MaxWidth × MaxDestRegs
used_slots ← 0

for each committing instruction (up to commitWidth):
    for d in 0..committed_inst.num_dests-1:
        if committed_inst.newPhysReg[d] != committed_inst.prevPhysReg[d]:  // Guard G1 (Section 2.4.1)
            cmt_fl_free_req_valid[used_slots] ← 1
            cmt_fl_free_phys_reg[used_slots] ← committed_inst.prevPhysReg[d]
            used_slots ← used_slots + 1

remaining_slots ← available_slots - used_slots

for i in 0..min(remaining_slots, freeingInProgress[tid].size()):
    cmt_fl_free_req_valid[used_slots + i] ← 1
    cmt_fl_free_phys_reg[used_slots + i] ← freeingInProgress[tid].popFront()
```

In a cycle where no instructions commit (e.g., during squash recovery when the pipeline is stalled), all `MaxWidth × MaxDestRegs` slots are available for `freeingInProgress` drain. In practice, a single commit typically consumes at most `MaxDestRegs` slots (one instruction's destination registers), leaving the majority of slots available for drain.

#### 2.10.3 Backpressure

- **Commit-time frees never stall.** If all `MaxWidth × MaxDestRegs` slots are consumed by commit-time frees (worst case: `commitWidth` instructions × `MaxDestRegs` destinations each), `freeingInProgress` drain is deferred to subsequent cycles. This is safe because `freeingInProgress` entries do not need immediate reclamation — they can wait.
- **`freeingInProgress` drain naturally rate-limits.** When few ports are available, drain completes over multiple cycles. The drain time is bounded by the formula in Section 4.4.
- **If `freeingInProgress` is not empty and `!squash_in_progress[tid]`, drain is attempted every cycle** until the buffer is empty. There is no stall condition for the drain — it is fire-and-forget into the FreeList via the `cmt_fl_free_req_*` interface.

- **FIP write bandwidth vs. drain bandwidth:** The `cmt_fip_write_*` interface has `SquashWidth × MaxDestRegs` write ports (matching the ROB squash walk bandwidth), while the `cmt_fl_free_req_*` drain interface has `MaxWidth × MaxDestRegs` ports. When `SquashWidth > MaxWidth`, the FIP write bandwidth exceeds the drain bandwidth, creating a backlog during Phase 2 that must be absorbed by the FIP buffer depth. The buffer depth formula `FreeInProgressBufDepth = ROBSize × MaxDestRegs` (worst case) already accounts for a full ROB squash, so this bandwidth mismatch does not cause overflow. However, the drain duration `D` may be longer when the buffer fills faster than it drains.

**Worst-case FIP drain time example:** For a configuration with `ROBSize = 256`, `MaxDestRegs = 4`, `MaxWidth = 4`, and `commitWidth = 1` (worst case for drain: all `MaxWidth × MaxDestRegs = 16` reclamation ports consumed by commit-time frees from `commitWidth = 4` instructions, each with `MaxDestRegs = 4` destinations — consuming all 16 ports), the FIP buffer holds up to `256 × 4 = 1024` entries. When commit-time frees consume all ports, `available_ports_per_cycle = 0` and drain is deferred entirely. In a more realistic scenario where `commitWidth = 1` (one instruction committing with up to `MaxDestRegs = 4` destinations), `available_ports_per_cycle = 16 − 4 = 12`, and `D = ⌈1024 / 12⌉ = 86` cycles. In the worst case where commit is stalled (no commit-time frees, all ports available for drain), `D = ⌈1024 / 16⌉ = 64` cycles. Implementers should be aware that full-ROB squashes can require tens to hundreds of cycles for FIP drain, during which time the squashed thread's registers are gradually returned to the free list.

#### 2.10.4 SMT Interactions

In SMT mode, commit-time frees and FIP drain operate on a per-thread basis. Since Commit processes only one thread per cycle (per commit policy), commit-time frees in a given cycle are for a single thread. FIP drain may target any thread's buffer. Commit must ensure both sources' slot allocations are combined correctly and that the `cmt_fl_free_phys_reg` values carry valid `classValue()` fields for class dispatch at the FreeList.

**FIP drain thread arbitration policy:** When multiple threads have non-empty `freeingInProgress` buffers and `!squash_in_progress[tid]` for those threads, Commit must select which thread's FIP to drain. The recommended policy is **round-robin** among threads with non-empty FIP buffers and `!squash_in_progress[tid]`. This ensures fair drain progress across threads and prevents starvation. Alternative policies include: (1) **oldest-squash-first** — drain the thread whose squash completed earliest, minimizing overall squash recovery latency; (2) **priority-based** — assign higher drain priority to threads with fuller FIP buffers or higher commit priority. **Regardless of the policy chosen, the arbitration must be starvation-free:** if a thread's FIP buffer is non-empty and `!squash_in_progress[tid]`, that thread must be selected for drain within a bounded number of cycles. In gem5, thread scheduling is implicit — `checkSignalsAndUpdate()` at [rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366) processes one thread per `tick()` call, and the thread iteration order is determined by the CPU's `activeThreads` list. The hardware arbitration policy is a design choice not constrained by gem5's software model.

#### 2.10.5 Port Contention at the FreeList

The FreeList itself does **not** perform arbitration. It unconditionally accepts all valid `cmt_fl_free_req_*` slots. The per-class FIFO write port limitation (Section 2.3: practical implementations may limit per-class write ports) is a backend resource constraint, not a frontend arbitration issue. If the per-class write ports are insufficient, the implementation must serialize across cycles, but the FreeList spec recommends providing `MaxWidth × MaxDestRegs` ports per class to avoid serialization.

---

### 2.11 Checkpoint-Based Recovery

The RenameMap block spec (Section 2.9) defines a checkpoint mechanism that snapshots the speculative rename map and FreeList state at branch prediction points. On squash, the nearest checkpoint is restored, avoiding a full ROB walk. This section specifies the FreeList's role in checkpoint save and restore. **The FreeList checkpoint save/restore must be atomic with the RenameMap checkpoint save/restore** — see the RenameMap block spec Section 2.9 for the rename map checkpoint mechanism and the atomicity requirement.

#### 2.11.1 Checkpoint Save — FreeList State

A checkpoint must capture the **full FIFO state** of each per-class free list, not just the head pointer. The FreeList is a FIFO: restoring only the head pointer is insufficient because the tail pointer and entry count are also required to reconstruct the valid entry set. Saving only the head pointer is a correctness bug — it fails to account for registers freed (pushed to tail) after the checkpoint, which would incorrectly remain in the free list after restore. In gem5, `SimpleFreeList` uses `std::queue<PhysRegIdPtr>` ([free_list.hh:76](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L76)), which internally maintains head, tail, and size — all three are needed to reconstruct the queue state. gem5 does not checkpoint the FreeList (it recovers via the history buffer walk), so this correctness requirement is specific to the hardware checkpoint mechanism.

The checkpoint saves the following per-class state:

| State Element | Width per Class | Description |
|--------------|-----------------|-------------|
| `ckpt_head[c]` | `ceil(log2(NumPhysRegs[c]))` | Head pointer of per-class FIFO at checkpoint time |
| `ckpt_tail[c]` | `ceil(log2(NumPhysRegs[c]))` | Tail pointer of per-class FIFO at checkpoint time |
| `ckpt_count[c]` | `ceil(log2(NumPhysRegs[c] + 1))` | Number of valid entries in per-class FIFO at checkpoint time |

Total checkpoint area for FreeList state: `NumRegClasses_renameable × (2 × ceil(log2(NumPhysRegs_max)) + ceil(log2(NumPhysRegs_max + 1)))` bits. With `NumRegClasses_renameable = 7` and `NumPhysRegs_max = 512`: 7 × (2 × 9 + 10) = 196 bits per checkpoint slot — negligible compared to the rename map checkpoint area (~4 KB).

**Save operation** (triggered by Rename when a checkpoint is taken):

```
checkpoint_save_freelist(freeList, slot):
    for c in 0..NumRegClasses_renameable-1:
        slot.ckpt_head[c]  ← freeList[c].head
        slot.ckpt_tail[c]  ← freeList[c].tail
        slot.ckpt_count[c] ← freeList[c].count
```

This is combinational — the head, tail, and count are registered values that can be copied in a single cycle as part of the checkpoint save operation.

#### 2.11.2 Checkpoint Restore — FreeList State

On squash, the checkpoint restore reconstructs the FreeList to its state at checkpoint time. This effectively "undoes" all allocations and frees that occurred after the checkpoint:

- **Undoing allocations:** Registers allocated (popped) after the checkpoint are returned to the free list by moving the head pointer back to `ckpt_head[c]`.
- **Undoing frees:** Registers freed (pushed) after the checkpoint are removed from the free list by moving the tail pointer back to `ckpt_tail[c]`.

**Restore operation:**

```
checkpoint_restore_freelist(freeList, slot):
    for c in 0..NumRegClasses_renameable-1:
        freeList[c].head  ← slot.ckpt_head[c]
        freeList[c].tail  ← slot.ckpt_tail[c]
        freeList[c].count ← slot.ckpt_count[c]
```

This is a registered 1-cycle operation — the head, tail, and count pointers are restored from the checkpoint slot in the cycle following the restore request. The restore is not combinational because the checkpoint SRAM read and pointer register update require a clock edge to complete.

**Rename stall requirement:** Rename must be stalled during checkpoint restore to prevent inconsistent FIFO state. If Rename were to allocate registers (pop from the FIFO) while the head/tail/count pointers are being restored, the FIFO would be in an undefined intermediate state. In practice, checkpoint restore is always initiated during squash recovery, which already stalls Rename. The `fl_ckpt_restore_done` signal informs Rename when it is safe to resume.

#### 2.11.3 Data Integrity Requirement

Restoring head, tail, and count pointers is correct only if the circular buffer SRAM entries between `ckpt_head[c]` and `ckpt_tail[c]` still contain the correct physical register IDs at restore time. After the checkpoint, the following operations may modify the circular buffer:

- **Pops (allocations):** Advance the head pointer. The SRAM entries between the old head and new head are not overwritten — reads from a circular buffer are non-destructive. These entries still contain the correct data.
- **Pushes (frees):** Advance the tail pointer and write new data at the new tail positions. If the tail wraps around the circular buffer, new data may overwrite SRAM positions that were valid at checkpoint time.

**Wrap-around hazard:** If enough entries are pushed after the checkpoint that the tail wraps past the checkpoint's head position, the checkpointed data is corrupted. This can occur when: (a) many entries are popped after the checkpoint (freeing SRAM slots), and then (b) many entries are pushed (filling the freed slots and wrapping into the checkpoint's valid region).

**Hardware mechanism — oversized circular buffer:** To prevent wrap-around corruption, each per-class FIFO circular buffer is sized at `NumPhysRegs[c] + MaxPushesBetweenCheckpoints`, where `MaxPushesBetweenCheckpoints = SquashCheckpointInterval × MaxDestRegs`. This ensures the tail can never wrap into the checkpoint's valid region, because the buffer has enough slack to absorb all pushes between the checkpoint and the squash without overwriting checkpointed entries. The area overhead is modest: for `SquashCheckpointInterval = 32` and `MaxDestRegs = 4`, the buffer is oversized by 128 entries per class.

**Alternative mechanism — checkpoint data copy:** Instead of oversizing the buffer, the checkpoint can store a copy of the actual FIFO entries (not just pointers). This requires `NumRegClasses_renameable × NumPhysRegs_max × PhysRegIdWidth` additional bits per checkpoint slot, which is significantly more expensive (~4 KB per slot vs. ~25 bytes per slot for pointer-only). This approach is not recommended unless the oversized buffer approach is infeasible.

**Alternative mechanism — tail stall:** The FIFO controller can track the oldest live checkpoint's head position and stall pushes (prevent `addReg()` from completing) when the tail would advance past that position. This limits throughput during periods of heavy reclamation but requires no additional buffer space. Stall is rare in practice because the checkpoint interval is small relative to the total number of physical registers.

#### 2.11.4 Interaction with `freeingInProgress`

Checkpoint restore and `freeingInProgress` drain are complementary recovery mechanisms:

1. **Checkpoint restore** recovers the rename map and FreeList to a known-good past state. It handles registers allocated and freed between the checkpoint and the squash point.
2. **`freeingInProgress` drain** handles registers allocated after the squash point (the squashed instructions that never committed). These registers are pushed into the FIP buffer during the ROB gap walk (between the checkpoint sequence number and the squash point) and the squash walk (from the squash point to the ROB tail).

The two mechanisms operate in sequence:
1. Checkpoint restore (1 cycle for FreeList pointer restore + multi-cycle for rename map SRAM copy).
2. ROB gap walk (populates `freeingInProgress` for entries between checkpoint and squash point).
3. `freeingInProgress` drain (multi-cycle, as described in Section 2.5 Phase 3).

Registers freed by checkpoint restore (tail moves back) are immediately available for allocation. Registers in `freeingInProgress` become available only after the drain completes.

#### 2.11.5 Checkpoint Interface Signals

The checkpoint save/restore interface is driven by Rename (which controls checkpoint timing) and targets the FreeList and RenameMap. The FreeList-specific signals are:

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_ckpt_save_valid` | 1 | Rename → FreeList | Combinational | Request to save FreeList state into checkpoint slot |
| `fl_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID to save into |
| `fl_ckpt_restore_valid` | 1 | Rename → FreeList | Combinational | Request to restore FreeList state from checkpoint slot |
| `fl_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID to restore from |
| `fl_ckpt_restore_done` | 1 | FreeList → Rename | 1-cycle latency | Restore completed (asserted 1 cycle after `fl_ckpt_restore_valid` request) |

These signals are separate from the RenameMap checkpoint signals (`rmap_ckpt_save_valid`, `rmap_ckpt_restore_valid`) but are asserted simultaneously by Rename so that the rename map and FreeList checkpoints are saved/restored atomically.

### 2.12 Zero/Constant Registers and Locked Registers

**Zero registers:** In ISAs with a hardwired-zero architectural register (e.g., RISC-V `x0`), the architectural register is mapped to a fixed physical register during rename map initialization. This mapping is never changed — the zero register's `newPhysReg == prevPhysReg` guard always evaluates to true, so it is never freed or re-allocated. The FreeList has no special handling for zero registers; the `newPhysReg != prevPhysReg` guard condition in commit-time reclamation (Section 2.4.1), squash-time FIP population (Section 2.6), and rename map restoration (Section 2.5 Phase 2) naturally prevents zero register physical IDs from entering the free/reclaim paths. In gem5, the zero register is mapped during `UnifiedRenameMap::init()` and is never subsequently renamed.

**Locked registers (pinned mappings):** gem5 does not have an explicit "locked register" concept in the FreeList. However, the initial architectural mappings established during rename map initialization effectively "lock" those physical registers — they are consumed from the free list at initialization and are never returned unless the corresponding architectural register is renamed to a different physical register. The FreeList has no awareness of which physical registers are currently mapped; it only tracks which are free. The count invariant `outstanding_allocations + free_list_count = NumPhysRegs[class]` (Section 8, constraint 3) ensures that the free list count always reflects the true number of available registers, accounting for both locked and in-flight mappings.

---

## 3. Interfaces

All interfaces are defined in the parent spec. This section consolidates and annotates them from the FreeList perspective, with deviations noted.

### Block Boundary Signal Summary

| Signal | Direction | Width | Timing | Section |
|--------|-----------|-------|--------|---------|
| `fl_alloc_req_valid[]` | Rename → FreeList | `MaxWidth × MaxDestRegs` | Combinational | §3.1.1 |
| `fl_alloc_req_reg_class[]` | Rename → FreeList | `RegClassWidth × MaxWidth × MaxDestRegs` | Combinational | §3.1.1 |
| `fl_alloc_resp_valid[]` | FreeList → Rename | `MaxWidth × MaxDestRegs` | Combinational | §3.1.2 |
| `fl_alloc_resp_phys_reg[]` | FreeList → Rename | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Combinational | §3.1.2 |
| `fl_alloc_empty[]` | FreeList → Rename | `NumRegClasses` | Comb. output of reg. state | §3.1.3 |
| `fl_alloc_count[]` | FreeList → Rename | `ceil(log2(NumPhysRegs_max + 1)) × NumRegClasses` | Comb. output of reg. state | §3.1.3 |
| `cmt_fip_write_valid[]` | Rename → Commit | `SquashWidth × MaxDestRegs` | Combinational | §3.2 |
| `cmt_fip_write_phys_reg[]` | Rename → Commit | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Combinational | §3.2 |
| `cmt_fip_write_thread` | Rename → Commit | `ThreadIdWidth` | Combinational | §3.2 |
| `cmt_fl_free_req_valid[]` | Commit → FreeList | `MaxWidth × MaxDestRegs` | Combinational | §3.3.1 |
| `cmt_fl_free_phys_reg[]` | Commit → FreeList | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Combinational | §3.3.1 |
| `fl_ckpt_save_valid` | Rename → FreeList | 1 | Combinational | §3.6 |
| `fl_ckpt_save_id` | Rename → FreeList | `ceil(log2(NumCheckpoints))` | Combinational | §3.6 |
| `fl_ckpt_restore_valid` | Rename → FreeList | 1 | Combinational | §3.6 |
| `fl_ckpt_restore_id` | Rename → FreeList | `ceil(log2(NumCheckpoints))` | Combinational | §3.6 |
| `fl_ckpt_restore_done` | FreeList → Rename | 1 | 1-cycle latency | §3.6 |
| `bc_rob_squashing[]` | Commit (via bus) | `MaxThreads` | Registered | §3.5 |

### 3.1 Rename ↔ FreeList (Allocation)

#### 3.1.1 Rename → FreeList (Allocation Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Rename → FreeList | Combinational | Per-slot physical register allocation request. Slot `(i, d)` corresponds to the `d`-th destination register of the `i`-th instruction being renamed. |
| `fl_alloc_req_reg_class[MaxWidth × MaxDestRegs]` | `RegClassWidth × MaxWidth × MaxDestRegs` | Rename → FreeList | Combinational | Register class to allocate from per slot (0–6 for renameable classes). |

#### 3.1.2 FreeList → Rename (Allocation Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_resp_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | FreeList → Rename | Combinational | Per-slot allocation result valid. Deasserted if the requested class's free list is empty (same cycle as request). |
| `fl_alloc_resp_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | FreeList → Rename | Combinational | Allocated physical register ID per slot. Valid only when `fl_alloc_resp_valid[i]` is asserted. |

#### 3.1.3 FreeList → Rename (Per-Class Status)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_alloc_empty[NumRegClasses]` | `NumRegClasses` | FreeList → Rename | Combinational output of registered state (updated at clock edge) | Per-class empty flag. `fl_alloc_empty[c] = 1` indicates that class `c`'s free list has no available registers. Always valid — not gated by any request. Rename uses these signals for its `canRename()` check before issuing allocation requests. **When `fl_alloc_empty[c]` is asserted for any class required by the current instruction, Rename must stall (block) — it does not squash.** In gem5, `canRename()` at [rename_map.cc:120](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L120) returns `false` when `numFreeEntries()` is insufficient for the instruction's destination register demands, and Rename blocks at [rename.cc:687](file:///home/cp/gem5/src/cpu/o3/rename.cc#L687) (`blockThisCycle = true`). Rename never squashes due to free list emptiness — it simply waits until registers become available via reclamation from Commit. **Update timing:** The `fl_alloc_empty[c]` flag is a combinational function of the per-class FIFO's registered count. When a register is freed via `cmt_fl_free_req_*` in cycle N, the count increments at the rising edge of cycle N→N+1, and `fl_alloc_empty[c]` deasserts in cycle N+1. The flag does **not** reflect in-flight frees from the current cycle — Rename must account for this one-cycle lag when evaluating `canRename()`. A combinational bypass path (Section 4.2) can make the flag reflect current-cycle frees, but this is a performance optimization, not a correctness requirement. |
| `fl_alloc_count[NumRegClasses]` | `ceil(log2(NumPhysRegs_max + 1)) × NumRegClasses` | FreeList → Rename | Combinational output of registered state (updated at clock edge) | Per-class free register count. `fl_alloc_count[c]` returns the number of available registers in class `c`'s free list. Always valid — not gated by any request. This signal is the hardware equivalent of gem5's `UnifiedFreeList::numFreeRegs(RegClassType)` at [free_list.hh:187-191](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L187-L191), which returns `freeLists[type].numFreeRegs()` (the exact `std::queue::size()`). In gem5, `canRename()` at [rename_map.cc:120-129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L120-L129) uses the exact count: it compares `inst->numDestRegs(class)` against `renameMaps[i].numFreeEntries()` (which calls `freeList->numFreeRegs()`) for each class. The binary `fl_alloc_empty[]` flag is sufficient for a per-instruction stall/go decision, but the exact count is required for `canRenameBundle()` — the bundle-level admission control that sums per-class register demands across the current rename bundle and checks whether the free list can satisfy all demands. **Update timing:** Same as `fl_alloc_empty[]` — the count reflects registered state from the previous cycle. Frees in cycle N are visible in `fl_alloc_count[]` at cycle N+1. **Width note:** The signal uses a uniform width of `ceil(log2(NumPhysRegs_max + 1))` per class for interface simplicity (all classes share the same bit width). Classes with fewer physical registers (e.g., `CCRegClass` with `NumPhysCCRegs << NumPhysIntRegs`) will have unused upper bits tied to zero. A per-class width (`ceil(log2(NumPhysRegs[c] + 1))`) would save bits but complicate the interface routing; the uniform width is recommended for implementation simplicity. The `MiscRegClass` slot (index 7) is always zero — misc registers are not managed by the free list. |

These status signals correspond to gem5's `UnifiedFreeList::hasFreeRegs(RegClassType)` at [free_list.hh:180](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L180) and `SimpleFreeList::hasFreeRegs()` at [free_list.hh:107](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L107), and `UnifiedFreeList::numFreeRegs(RegClassType)` at [free_list.hh:187-191](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L187-L191) and `SimpleFreeList::numFreeRegs()` at [free_list.hh:104](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L104). In gem5, Rename calls `freeList->hasFreeRegs()` at [rename.cc:1356](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1356) via `readFreeEntries()` to determine whether it can rename instructions.

**gem5 synchronous vs. hardware one-cycle gap:** In gem5, `hasFreeRegs()` returns the current state of the queue synchronously — if `addReg()` was called earlier in the same `tick()`, the result is immediately visible to a subsequent `hasFreeRegs()` call within the same tick. In hardware, `fl_alloc_empty[]` is a combinational function of the registered count, which reflects the state at the beginning of the cycle. Frees occurring in the current cycle (via `cmt_fl_free_req_*`) are not visible until the next cycle. This one-cycle gap is the fundamental timing difference between gem5's sequential-within-tick software model and the hardware's registered state model. The definitive timing specification for this gap is in Section 4.2 (Reclamation Path). A combinational bypass (Section 4.2) can close this gap by making in-flight frees visible to `fl_alloc_empty[]` and `fl_alloc_count[]` in the same cycle, but this adds combinational logic to the critical path.

**Relationship to `canRename()` / `canRenameBundle()`:** The `fl_alloc_empty[c]` signals provide the fast per-class empty check — `canRename()` computes `AND(!fl_alloc_empty[c] for all c required by the instruction)`. The `fl_alloc_count[c]` signals provide the exact per-class free register count, required by `canRenameBundle()` — the bundle-level admission control that sums per-class register demands across the current rename bundle and compares against the available count. In gem5, `canRename()` at [rename_map.cc:120-129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L120-L129) uses the exact count (`numFreeEntries()` → `numFreeRegs()`) for both per-instruction and bundle-level checks. The `rmap_free_entries[]` signal referenced in the top-level spec is derived from `fl_alloc_count[]` — it is the same data presented at the Rename boundary.

**Structural hazard interaction:** The `fl_alloc_empty[]` signals are part of Rename's structural hazard detection pipeline. In gem5, Rename's `checkSignalsAndUpdate()` at [rename.cc:1344](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1344) calls `readFreeEntries()` at [rename.cc:1356](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1356) to read per-class free register counts from the FreeList, then `canRename()` at [rename.cc:687](file:///home/cp/gem5/src/cpu/o3/rename.cc#L687) checks whether the current instruction's destination register demands can be satisfied. If not, Rename blocks (`blockThisCycle = true`). The structural hazard check occurs **before** any allocation request is issued — Rename must not assert `fl_alloc_req_valid[i]` for a slot whose class has `fl_alloc_empty[c] = 1`. The `fl_alloc_empty[]` signals are combinational and always valid, allowing Rename to make the stall decision in the same cycle as the `canRename()` check. In the hardware pipeline, `fl_alloc_empty[]` feeds directly into Rename's stall logic: if any required class is empty, the rename bundle is truncated or stalled entirely, and no allocation request is issued for the blocked instruction(s).

#### 3.1.4 gem5 Function Call Mapping

- **Allocation:** `freeList->getReg(reg_class)` → returns `phys_reg`
  Source: [free_list.hh:L162](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L162) (`UnifiedFreeList::getReg(RegClassType)`)
  The hardware interface uses the unified form with explicit class selection. In gem5's software implementation, `SimpleRenameMap::rename()` calls the per-class [SimpleFreeList::getReg()](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L95) without an explicit parameter (the class is implicit from the per-class rename map instance). The vectorized hardware interface supports `MaxWidth × MaxDestRegs` simultaneous allocations per cycle, whereas gem5's software implementation processes allocations sequentially within a cycle.

- **Free register count:** `freeList->numFreeRegs(reg_class)` → returns `unsigned`
  Source: [free_list.hh:L187-191](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L187-L191) (`UnifiedFreeList::numFreeRegs(RegClassType)`)
  Maps to `fl_alloc_count[NumRegClasses]` output signal. In gem5, called by `SimpleRenameMap::numFreeEntries()` at [rename_map.hh:142](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L142), which is used by `UnifiedRenameMap::canRename()` at [rename_map.cc:120-129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L120-L129) for precise per-class demand checking.

### 3.2 Rename → Commit (`freeingInProgress` Write)

This interface defines how Rename populates the `freeingInProgress` buffer during the ROB squash walk. The buffer is physically located in Commit (see Section 2.5 for the ownership model).

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Per-slot valid for writing a physical register into the `freeingInProgress` buffer. Slot `(e, d)` corresponds to the `d`-th destination of the `e`-th ROB walk entry. Only asserted for entries where `new_phys_reg != prev_phys_reg`. |
| `cmt_fip_write_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Physical register ID to push into the `freeingInProgress` buffer per slot. |
| `cmt_fip_write_thread` | `ThreadIdWidth` | Rename → Commit | Combinational | Thread ID identifying which thread's `freeingInProgress` buffer receives this batch of writes. All slots in a given cycle target the same thread (a squash walk is per-thread). |

**Source in gem5:** `Rename::doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966), which calls `freeingInProgress[tid].push_back(hb_it->newPhysReg)`. In gem5, the buffer is internal to Rename and populated by direct function call. In this spec, the buffer is in Commit and populated via this explicit signal interface. **Note:** This interface is between Rename and Commit (not directly between Rename and the FreeList). It is documented in the FreeList block spec because the FIP buffer contents are eventually drained to the FreeList via the `cmt_fl_free_req_*` interface. For the Commit block's perspective on FIP buffer management, see the Commit block spec.

### 3.3 Commit → FreeList (Reclamation)

#### 3.3.1 Commit → FreeList (Reclamation Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Commit → FreeList | Combinational | Per-slot free request. Commit internally multiplexes commit-time frees (priority) and `freeingInProgress` drain onto these ports. |
| `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Commit → FreeList | Combinational | Physical register to reclaim per slot. |

No explicit register class signal is needed — the FreeList derives the target per-class queue from `cmt_fl_free_phys_reg[j].classValue()`.

No response channel exists from FreeList back to Commit. Reclamation is a fire-and-forget operation: the FreeList unconditionally accepts all valid free requests. This corrects the top-level spec's erroneous claim (Section 3.3.14) that "The FreeList → Commit response uses the same `fl_alloc_resp_valid` channel" — that channel is exclusively for the FreeList → Rename allocation response. **The top-level spec's Section 3.3.14 title "Commit ↔ FreeList Interface" implies bidirectionality, but the interface is unidirectional (Commit → FreeList only). The top-level spec should be updated to use "Commit → FreeList Interface" as the section title.**

**Two reclamation sources on the `cmt_fl_free_req_*` interface:** The top-level spec Section 3.3.14 lists the `cmt_fl_free_req_*` signals as the Commit → FreeList reclamation interface but does not explicitly enumerate the two sources multiplexed onto these ports: (1) commit-time frees of `prevPhysReg` values (Section 2.4.1) and (2) `freeingInProgress` buffer drain (Section 2.5 Phase 3). The block spec Section 2.10 provides the full arbitration policy. The top-level spec's interface table should be read in conjunction with this block spec's Section 2.10 for the complete reclamation path description, including the `freeingInProgress` drain path.

**Interface width justification:** The `cmt_fl_free_req_*` interface is `MaxWidth × MaxDestRegs` slots wide, matching the allocation interface width. Although Commit typically processes fewer instructions per cycle than Rename (commit bandwidth may be less than rename bandwidth), the full width is necessary because: (1) when no instructions commit, all ports are available for `freeingInProgress` drain, and the drain rate should match the allocation rate to avoid FIP buffer accumulation; (2) the worst-case commit scenario (all `commitWidth` instructions committing with `MaxDestRegs` destinations each) requires the full width. A narrower commit-width interface would throttle FIP drain and increase squash recovery latency.

#### 3.3.2 gem5 Function Call Mapping

- **Reclamation:** `freeList->addReg(phys_reg)`
  Source: [free_list.hh:L83](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L83) (`SimpleFreeList::addReg()`) and [free_list.hh:L173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173) (`UnifiedFreeList::addReg()` which dispatches by class).
  In gem5, called indirectly by Rename's `removeFromHistory()`. In this spec, called directly by Commit via the vectorized `cmt_fl_free_req_*` interface.

### 3.4 Indirect Inputs (via ROB Squash Walk → Rename)

The `freeingInProgress` buffer is populated by Rename during the ROB squash walk, using data from the ROB squash walk response. The relevant signals from the ROB→Rename squash walk response (Section 3.3.4 of the parent spec):

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | `SquashWidth` | Walk entry valid |
| `rob_squash_walk_num_dests[SquashWidth]` | `log2(MaxDestRegs+1) × SquashWidth` | Number of destination registers per entry |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Allocated physical register (written to `freeingInProgress` via `cmt_fip_write_*`) |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Previous physical register (used for rename map restore guard) |
| `rob_squash_walk_done` | 1 | Walk complete — triggers `freeingInProgress` drain |

### 3.5 Control Signals (from Backward Control Bus)

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_rob_squashing[MaxThreads]` | `MaxThreads` | Commit | ROB is in squash mode — inhibits `freeingInProgress` drain |

### 3.6 Rename ↔ FreeList (Checkpoint Save/Restore)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fl_ckpt_save_valid` | 1 | Rename → FreeList | Combinational | Request to save FreeList state into checkpoint slot |
| `fl_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID to save into |
| `fl_ckpt_restore_valid` | 1 | Rename → FreeList | Combinational | Request to restore FreeList state from checkpoint slot |
| `fl_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Combinational | Checkpoint slot ID to restore from |
| `fl_ckpt_restore_done` | 1 | FreeList → Rename | 1-cycle latency | Restore completed (asserted 1 cycle after `fl_ckpt_restore_valid` request) |

These signals are asserted simultaneously with the RenameMap checkpoint signals (`rmap_ckpt_save_valid`, `rmap_ckpt_restore_valid`) to ensure atomic save/restore of both the rename map and FreeList state. See Section 2.11 for the checkpoint mechanism details.

> **Top-level spec gap:** The parent spec Section 3.3.22b defines RenameMap checkpoint signals (`rmap_checkpoint_save_valid`, `rmap_checkpoint_restore_valid`, etc.) but does **not** include the FreeList checkpoint signals (`fl_ckpt_save_valid`, `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`, `fl_ckpt_restore_done`). The parent spec's note at Section 3.3.14 (lines 2063–2077) states that checkpoint signals "are not defined in this spec's interface tables since they are internal to the Rename block and implementation-specific" — this characterization is incorrect for the FreeList checkpoint signals, which cross block boundaries (Rename → FreeList and FreeList → Rename). The parent spec's Section 3.3.22b should be extended to include the `fl_ckpt_*` signals defined in this section, or a new subsection (e.g., "3.3.22c Rename ↔ FreeList Checkpoint Interface") should be added.

---

## 4. Timing

### 4.1 Allocation Path (Rename → FreeList → Rename)

| Event | Cycle | Notes |
|-------|-------|-------|
| Rename asserts `fl_alloc_req_valid[]` + `fl_alloc_req_reg_class[]` | N | Combinational request, up to `MaxWidth × MaxDestRegs` slots |
| FreeList responds `fl_alloc_resp_phys_reg[]` / `fl_alloc_resp_valid[]` | N | Combinational response (same cycle), per-slot valid indicates success |
| Rename uses `fl_alloc_resp_phys_reg[]` for map table write + scoreboard unset + ROB insertion | N | All in same cycle |
| `fl_alloc_resp_phys_reg[]` latched into pipeline register | N→N+1 | Visible to downstream stages in cycle N+1 |

**Allocation is a same-cycle combinational operation.** The FreeList FIFO pop and the Rename stage's use of the allocated register ID happen in the same clock cycle.

### 4.2 Reclamation Path (Commit → FreeList)

| Event | Cycle | Notes |
|-------|-------|-------|
| Commit asserts `cmt_fl_free_req_valid[]` + `cmt_fl_free_phys_reg[]` | N | Combinational push, up to `MaxWidth × MaxDestRegs` slots |
| FreeList registers the reclaimed entries | N | Combinational accept |
| Reclaimed registers available for `getReg()` | N+1 | Read-after-write: write in N, visible to read in N+1 |
| `fl_alloc_empty[]` updated to reflect new availability | N+1 | Per-class status flags reflect reclamation in next cycle |
| `fl_alloc_count[]` updated to reflect new availability | N+1 | Per-class free register count reflects reclamation in next cycle |

**Reclamation is combinational in cycle N, visible to Rename allocation in cycle N+1.**

**One-cycle allocation-reclamation gap:** When Commit frees a register in cycle N, the register is not available for Rename allocation until cycle N+1. This creates a one-cycle window where `canRename()` may fail even though registers are being freed in the same cycle, potentially causing unnecessary stalls. In gem5, `addReg()` and `getReg()` are called within the same `tick()` cycle, so software does not have this gap. A hardware implementation may add a **combinational bypass path** from Commit's reclamation output to FreeList's allocation input, making freed registers available for same-cycle allocation. This bypass requires: (1) the `cmt_fl_free_phys_reg[]` values to be multiplexed into the `fl_alloc_resp_phys_reg[]` response when a matching class is requested, and (2) the `fl_alloc_empty[]` flags to account for in-flight frees. The bypass is a performance optimization, not a correctness requirement — the one-cycle delay is safe but may reduce throughput in high-pressure register scenarios. **Recommendation:** For designs targeting high throughput under register pressure, the combinational bypass is recommended as the default approach. The area cost is modest (a mux in the FreeList allocation response path), and the performance benefit — avoiding one cycle of stall per reclamation event when the free list is near-empty — justifies the investment. For area-constrained designs or workloads with low register pressure, the one-cycle gap is acceptable. **Performance impact of not implementing the bypass:** In workloads with high register pressure (e.g., many in-flight instructions with large destination register counts), the one-cycle gap can cause Rename to stall for one cycle each time the free list transitions from empty to non-empty. This adds one cycle of stall per reclamation event when the free list is near-empty, which can reduce IPC by up to `1 / (commit_latency + 1)` in the worst case.

**Combinational bypass implementation sketch:** When the bypass is implemented, the allocation response logic is modified as follows:

```
for each valid slot i in 0..(MaxWidth × MaxDestRegs - 1):
    if fl_alloc_req_valid[i]:
        reg_class ← fl_alloc_req_reg_class[i]
        // Check bypass first: any register being freed this cycle of the requested class?
        bypass_hit ← false
        for each valid slot j in 0..(MaxWidth × MaxDestRegs - 1):
            if cmt_fl_free_req_valid[j] AND cmt_fl_free_phys_reg[j].classValue() == reg_class:
                if !bypass_hit:
                    fl_alloc_resp_phys_reg[i] ← cmt_fl_free_phys_reg[j]
                    bypass_hit ← true
        if !bypass_hit:
            // Fall through to normal FIFO pop
            if !freeLists[reg_class].empty():
                fl_alloc_resp_phys_reg[i] ← freeLists[reg_class].front()
                freeLists[reg_class].pop()
                fl_alloc_resp_valid[i] ← 1
            else:
                fl_alloc_resp_valid[i] ← 0
        else:
            fl_alloc_resp_valid[i] ← 1
```

When the bypass is active, the `fl_alloc_empty[]` and `fl_alloc_count[]` signals must also reflect the in-flight frees. This can be implemented by computing a `pending_free_count[c]` (count of valid `cmt_fl_free_phys_reg[]` entries of class `c` in the current cycle) and adjusting: `effective_count[c] = registered_count[c] + pending_free_count[c]`, `fl_alloc_empty[c] = (effective_count[c] == 0)`, `fl_alloc_count[c] = effective_count[c]`. The bypass mux and the `pending_free_count` computation add combinational logic to the allocation critical path but eliminate the one-cycle stall window.

**Bypass critical path impact:** The combinational bypass adds two components to the allocation critical path: (1) a mux selecting between the FIFO output and the bypassed register, and (2) the `pending_free_count[c]` computation, which requires counting valid `cmt_fl_free_phys_reg[]` entries of each class — a population count over `MaxWidth × MaxDestRegs` entries. For `MaxWidth = 8` and `MaxDestRegs = 4`, this is a 32-input population count per class, which adds ~50–100 ps of combinational delay. The total bypass overhead (mux + popcount) is estimated at ~100–200 ps, which may be on the critical path for high-frequency designs (>1.5 GHz). For such designs, the `pending_free_count` can be pre-computed using a parallel prefix tree or pipelined across two cycles (at the cost of re-introducing a one-cycle latency for the count update while keeping the bypass mux for same-cycle register availability). The bypass mux itself (~50 ps) is unlikely to be on the critical path for most designs.

**Bypass priority rule:** Bypass hits take priority over FIFO pops for the same class. When a bypass hit occurs (a register being freed in the current cycle matches the requested class), the FIFO head is **not** advanced for that allocation slot — the bypassed register is returned instead. Each bypass hit consumes one entry from the `cmt_fl_free_phys_reg[]` vector; the same freed register is not returned to multiple allocation slots. The FIFO pop occurs only for allocation slots that do not have a bypass hit.

**Practical bypass implementation — per-class bypass mux:** The bypass pseudocode above shows a nested loop structure (O(N²) comparisons where N = `MaxWidth × MaxDestRegs`) for matching bypass hits. For N = 32 (MaxWidth=8, MaxDestRegs=4), this would require 1024 comparisons per allocation slot. A practical implementation uses a per-class bypass mux instead: for each class `c`, collect all valid `cmt_fl_free_phys_reg[]` entries of class `c` into a per-class bypass vector, then use a priority mux (selecting the first available entry) per allocation slot requesting class `c`. This reduces the comparison count to O(N) per class (one N-input priority mux per class) and is the recommended implementation approach.

### 4.3 `freeingInProgress` Write Path (Rename → Commit)

| Event | Cycle | Notes |
|-------|-------|-------|
| ROB provides squash walk data to Rename | N | `rob_squash_walk_*` signals valid |
| Rename asserts `cmt_fip_write_valid[]` + `cmt_fip_write_phys_reg[]` + `cmt_fip_write_thread` | N | Combinational write to FIP buffer |
| Commit registers entries in `freeingInProgress[tid]` | N | Combinational accept |

**FIP writes are combinational in the same cycle as the ROB squash walk response.**

### 4.4 `freeingInProgress` Drain Timing

> The full three-phase FIP protocol (Squash Detect → Delayed Hold → Safe Free) is described in detail in Section 2.5. This section provides the timing table for Phase 3 (drain). The per-thread squash state machine is in Section 4.7.1.

| Event | Cycle | Notes |
|-------|-------|-------|
| ROB squash walk completes (`rob_squash_walk_done`) | N | Walk phase ends |
| `bc_rob_squashing[tid]` deasserted | N or N+1 | Commit clears internal squash flag |
| Drain begins: Commit pops `freeingInProgress[tid]` entries | N+1 | Issue `cmt_fl_free_req_*` for each entry, using ports not consumed by commit-time frees |
| Drain cadence | **Every cycle** when `!squash_in_progress[tid]` and `freeingInProgress[tid]` is not empty | Drain is not gated by the absence of commit-time frees — it proceeds every cycle using whatever ports remain after commit-time frees are serviced |
| Drain rate | Up to `MaxWidth × MaxDestRegs` entries per cycle (minus commit-time frees in that cycle) | In gem5, all entries are drained in a single pass ([rename.cc:1371-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1371-L1377)). This spec limits drain to available reclamation port bandwidth per cycle. |
| All entries drained | N+1+D where D = ⌈entries / available_ports_per_cycle⌉ | Worst case: full ROB squash, `ROBSize × MaxDestRegs` entries |

### 4.5 Checkpoint Save/Restore Timing

| Event | Cycle | Notes |
|-------|-------|-------|
| Rename asserts `fl_ckpt_save_valid` + `fl_ckpt_save_id` | N | Combinational request, simultaneous with `rmap_ckpt_save_valid` |
| FreeList captures head, tail, count per class into checkpoint slot | N | Combinational — registered values copied in same cycle |
| Rename asserts `fl_ckpt_restore_valid` + `fl_ckpt_restore_id` | N | Combinational request, simultaneous with `rmap_ckpt_restore_valid` |
| FreeList restores head, tail, count per class from checkpoint slot | N+1 | Pointer restore takes 1 cycle |
| FreeList asserts `fl_ckpt_restore_done` | N+1 | Signals Rename that FreeList state is restored |
| Restored registers available for `getReg()` | N+2 | Read-after-write: restore in N+1, visible to read in N+2 |

**Checkpoint save is same-cycle combinational.** Checkpoint restore takes 1 cycle (pointer restoration), and restored registers are available for allocation in the following cycle. The FreeList restore completes well before the RenameMap SRAM copy (which takes `ceil((NumRegClasses_renameable × NumArchRegs) / CkptRestoreWidth)` cycles), so the FreeList restore is never on the critical path. **Why N+2 for restored register availability:** The checkpoint restore updates the head, tail, and count pointer registers at the rising edge of cycle N+1 (1 cycle after the restore request in cycle N). The FIFO read logic uses these updated pointers combinationally in cycle N+1, but the read data is not available until the FIFO SRAM output registers latch it at the end of cycle N+1, making it visible to `getReg()` in cycle N+2. This is the standard SRAM read-after-pointer-update latency. This timing assumes the recommended circular buffer SRAM implementation (Section 5.1) with registered outputs. A shift-register-based FIFO would have different timing characteristics but is not recommended due to checkpoint incompatibility.

### 4.6 Timing Summary Table

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| Rename → FreeList | `fl_alloc_req_*` | Combinational (same-cycle) | Free list pop is a simple FIFO read |
| FreeList → Rename | `fl_alloc_resp_*` | Combinational (same-cycle) | Must provide register in same cycle as request |
| FreeList → Rename | `fl_alloc_empty[]` | Combinational output of registered state (N+1 reflects cycle N frees) | Status signal for `canRename()` check |
| FreeList → Rename | `fl_alloc_count[]` | Combinational output of registered state (N+1 reflects cycle N frees) | Per-class free register count for `canRenameBundle()` check |
| Commit → FreeList | `cmt_fl_free_req_*` | Combinational (same-cycle) | PhysReg reclamation must be visible to Rename in next cycle |
| Rename → Commit | `cmt_fip_write_*` | Combinational (same-cycle) | FIP buffer write during squash walk |
| Rename → FreeList | `fl_ckpt_save_*` | Combinational (same-cycle) | Checkpoint save of FIFO head/tail/count |
| Rename → FreeList | `fl_ckpt_restore_*` | 1-cycle latency | Checkpoint restore of FIFO head/tail/count |
| FreeList → Rename | `fl_ckpt_restore_done` | 1-cycle latency (asserted 1 cycle after restore request) | Checkpoint restore completion signal |

### 4.7 State Machines

The FreeList is a passive storage block with no explicit FSM. However, three protocol state machines govern the interactions between the FreeList, Rename, and Commit. The authoritative functional description for the FIP protocol is in Section 2.5; the state machines below are condensed summaries for hardware implementation reference.

#### 4.7.1 Per-Thread Squash State Machine

```
                          Commit detects squash
                    ┌──────────────────────┐
                    │                      │
                    ▼                      │
            ┌─────────────┐   rob_squash_walk_done   ┌───────────┐
  reset ──►│ squash_in_   │──────────────────────►│  Drain    │
            │ progress = 1 │                       │  Phase 3  │
            │ (Phase 2)    │                       │ (flag = 0) │
            └─────────────┘                       └───────────┘
                    ▲                                      │
                    │  superseding squash                  │ FIP empty
                    │  (flag ← 1)                          ▼
                    │                                (dormant)
                    └────── superseding squash (re-set flag = 1)
```

`squash_in_progress[tid]` is a 1-bit register per thread:
- **Set:** on squash initiation (Commit asserts `bc_rob_squashing[tid]`).
- **Cleared:** on the rising edge of the cycle in which `rob_squash_walk_done` is asserted (registered timing).
- **Re-set:** on a superseding squash — may re-set even if the prior walk completed and the flag was cleared.

#### 4.7.2 FIP Buffer Drain Cadence

```
every cycle:
    if !squash_in_progress[tid] AND freeingInProgress[tid] not empty:
        available_ports ← MaxWidth × MaxDestRegs − commit_time_frees_this_cycle
        pop up to available_ports entries from freeingInProgress[tid] head
        issue cmt_fl_free_req_valid / cmt_fl_free_phys_reg for each
    else:
        no drain this cycle
```

Drain is **fire-and-forget** into the FreeList — there is no completion handshake. When `freeingInProgress[tid]` becomes empty, the drain simply stops issuing valid requests.

**Drain completion detection:** Commit needs to know when FIP drain is complete for pipeline recovery coordination — specifically, to determine when all squashed registers have been returned to the FreeList and the squashed thread can resume normal operation. Since the FIP buffer is physically located in Commit, Commit can detect completion by monitoring `freeingInProgress[tid].empty()` (equivalently, `entries[tid] == 0`). When the buffer becomes empty and `!squash_in_progress[tid]`, the drain is complete. An explicit `fip_drain_done[tid]` signal may be generated from this condition for use by Commit's pipeline control logic. In gem5, the equivalent detection is implicit — `checkSignalsAndUpdate()` at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377) iterates the buffer in a single pass and clears it, so completion is immediate.

#### 4.7.3 Per-Class FIFO Count State

Each per-class FIFO has a `count` register that drives both `fl_alloc_empty[c]` (combinational decode: `count == 0`) and `fl_alloc_count[c]` (direct output). The count tracks `count + pushes − pops` per cycle. No explicit FSM — the count is a simple up/down counter.

---

## 5. Data Structures

### 5.1 Per-Class FIFO Queues

> **gem5 class mapping:** Each per-class FIFO in this spec corresponds to a `SimpleFreeList` instance in gem5 ([free_list.hh:71-108](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L71-L108)). The array of per-class FIFOs corresponds to `UnifiedFreeList`'s `freeLists` member ([free_list.hh:132](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L132): `std::array<SimpleFreeList, CCRegClass + 1>`).

```
SimpleFreeList[NumRegClasses]:
    FIFO queue of PhysRegIdWidth-bit entries
    One queue per renameable register class (0..6)
    Operations: front() + pop() [getReg], push() [addReg], size() [numFreeRegs], empty() [hasFreeRegs]
```

Each queue must support:
- **Read ports:** `MaxWidth × MaxDestRegs` (worst case: all rename slots target the same class). Practical implementations may limit to `MaxDestRegs` per class per cycle with Rename-side serialization.
- **Write ports:** `MaxWidth × MaxDestRegs` (worst case: all reclamation slots target the same class). Practical implementations may limit write ports and spread reclamation across cycles.
- **Depth:** `NumPhysRegs[class] + MaxPushesBetweenCheckpoints` entries per class. The additional `MaxPushesBetweenCheckpoints` entries prevent circular buffer wrap-around corruption when checkpoints are active (Section 2.11.3).
- **Ordering:** FIFO order guarantees that registers are allocated in the order they were freed, providing fairness across threads sharing the pool.

**Per-class depth oversizing for small classes:** The uniform depth formula `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` applies to all classes, but the proportional area overhead varies significantly. For large classes (e.g., `IntRegClass` with `NumPhysIntRegs = 512` and `MaxPushesBetweenCheckpoints = 64`), the oversizing is 12.5%. For small classes (e.g., `CCRegClass` with `NumPhysCCRegs = 16` and `MaxPushesBetweenCheckpoints = 64`), the oversizing is 400% — the buffer is 5× larger than the actual register count. A per-class depth optimization (using `NumPhysRegs[c] + min(MaxPushesBetweenCheckpoints, NumPhysRegs[c])` or a class-specific oversizing factor) could save area for small classes but would complicate the parameter table and the checkpoint wrap-around analysis. The current uniform approach is recommended for implementation simplicity; the absolute area cost of oversizing small classes is modest (e.g., `CCRegClass` with 80 entries × 9 bits = 720 bits, negligible compared to `IntRegClass` with 576 entries × 9 bits = 5,184 bits).

**Recommended FIFO microarchitecture — circular buffer SRAM with head/tail/count pointers:** Each per-class queue should be implemented as a circular buffer SRAM with three associated pointer/count registers: `head[c]` (read pointer), `tail[c]` (write pointer), and `count[c]` (number of valid entries). This structure is assumed by the checkpoint mechanism (Section 2.11), which saves and restores all three fields. The circular buffer SRAM provides O(1) push and pop operations, natural support for the head/tail/count checkpoint fields, and efficient area via SRAM density. Alternative implementations (e.g., shift register) would have different checkpoint and timing characteristics and are not recommended.

**Multi-ported FIFO design guidance:** The worst-case port requirement of `MaxWidth × MaxDestRegs` read + write ports per class is expensive. Practical implementations should consider:
1. **Per-class banking:** Each renameable class gets its own SRAM bank, eliminating cross-class port contention (recommended — already assumed by Section 5.5.2).
2. **Multi-pump (time-multiplexed) SRAM:** Operating the SRAM at 2× or 4× the pipeline clock frequency effectively multiplies the available ports per cycle. A 2× multi-pump provides ~2R/2W effective ports per physical port pair.
3. **Port replication:** Replicate the SRAM contents to provide independent read ports. Each replica adds full SRAM area but provides independent read access. Suitable for classes with high read-port demand (e.g., `IntRegClass`).
4. **Serialization with reduced ports:** Limit per-class read ports to `MaxDestRegs` and write ports to `MaxDestRegs`, with Rename-side serialization for allocation (Section 2.2) and Commit-side serialization for reclamation. This is the most area-efficient approach but reduces throughput under heavy single-class demand.

The recommended approach is per-class banking with multi-pump SRAM (Section 5.5.2), supplemented by Rename-side serialization when the multi-pump factor is insufficient to cover the worst-case port demand.

**Design note — FIFO ordering vs. free-set tradeoff:** The spec preserves FIFO ordering (constraint 9), matching gem5's `std::queue` semantics. FIFO ordering provides fairness in SMT configurations (threads share the same pool and receive registers in freeing order) and deterministic behavior. An alternative is a free-set (unordered pool), which would eliminate the need for head/tail pointers, simplify the checkpoint mechanism to saving only a bitmask, and reduce read-port pressure (any free entry can be returned). However, a free-set checkpoint would require `NumPhysRegs[c]` bits per class per checkpoint slot (vs. ~28 bits for head/tail/count), which is significantly larger for classes with many physical registers. FIFO ordering is recommended for its fairness and checkpoint efficiency; a free-set is a viable alternative only for designs that do not use checkpoint-based recovery.

**Initialization dataflow:** At power-on, each per-class FIFO is loaded via the counter-driven sequential load described in Section 2.8.1. The initialization sequence is: (1) PhysRegFile creates PhysRegId arrays per class, (2) `initFreeList()` bulk-adds each array to the corresponding per-class FIFO (equivalent to `addRegs()` at [free_list.hh:86-92](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L86-L92)), (3) each FIFO `count[c]` is set to `NumPhysRegs[c]`, `head[c]` is set to 0, and `tail[c]` is set to `NumPhysRegs[c] − 1`. The FreeList must be fully initialized before the rename map initialization begins, since the rename map initialization calls `getReg()` to consume registers from the free list (Section 2.8.1, post-initialization state).

### 5.2 `freeingInProgress` Buffer

```
freeingInProgress[MaxThreads]:
    Per-thread FIFO buffer of PhysRegIdWidth-bit entries
    Physically located in Commit
    Operations: push() [Rename via cmt_fip_write_* during squash walk], pop() + drain [Commit when safe via cmt_fl_free_req_*]
```

| Property | Value |
|----------|-------|
| Entries per thread | `FreeInProgressBufDepth` (parameterized; see Section 6) |
| Worst-case depth | `ROBSize × MaxDestRegs` (full ROB squash, every instruction has `MaxDestRegs` destinations) |
| Practical depth | `ROBSize × 2` (sufficient for most ISAs where most instructions have 1–2 destinations) |
| Write ports | `SquashWidth × MaxDestRegs` per cycle (one ROB walk entry's worth of registers, via `cmt_fip_write_*` interface) |
| Read ports | `MaxWidth × MaxDestRegs` per cycle (drain rate limited by available `cmt_fl_free_req_*` ports after commit-time frees) |
| Ownership | **Rename writes** (during ROB squash walk, via `cmt_fip_write_*` signals), **Commit reads/drains** (when `!squash_in_progress[tid]`, via `cmt_fl_free_req_*` signals) |
| Physical location | Commit (proximity to `cmt_fl_free_req_*` signals and `squash_in_progress[]` flags) |
| Overflow handling | **Cannot overflow by construction.** The buffer depth `FreeInProgressBufDepth` is sized to hold the worst-case number of entries from a single squash: `ROBSize × MaxDestRegs`. Only one squash per thread can be in progress at a time — a new squash supersedes any prior squash and the FIP buffer is cleared before the new walk begins (see Section 2.5, Superseding Squash Behavior). The maximum number of entries written during a single squash walk is bounded by `ROBSize × MaxDestRegs` (every ROB entry has `MaxDestRegs` destinations with `newPhysReg != prevPhysReg`). Since `FreeInProgressBufDepth ≥ ROBSize × MaxDestRegs`, the buffer can never overflow. In gem5, `freeingInProgress[tid]` is a `std::vector<PhysRegIdPtr>` ([rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367)) that grows dynamically — no overflow is possible in software. The hardware buffer must be pre-allocated to `FreeInProgressBufDepth` entries; if a smaller depth is chosen for area savings, the implementation must guarantee that the worst-case squash never exceeds the buffer depth (e.g., by constraining `MaxDestRegs` or `ROBSize`). |

**FIP buffer occupancy during Phase 2:** During Phase 2 (ROB squash walk), the FIP buffer receives entries at a rate of `SquashWidth × MaxDestRegs` entries per cycle but no drain occurs (drain is gated by `!squash_in_progress[tid]`, which is false during Phase 2). The buffer occupancy grows linearly throughout the walk, and the peak occupancy equals the total number of entries produced by the entire squash walk — up to `ROBSize × MaxDestRegs` in the worst case. The FIP buffer must be sized to hold this entire output before any drain begins. This is why the worst-case buffer depth is `ROBSize × MaxDestRegs`: the buffer must absorb the full squash walk output during Phase 2 before Phase 3 drain can start. If a smaller buffer depth is chosen, the implementation must include walk throttling logic that stalls the ROB squash walk when the buffer approaches capacity, preventing overflow at the cost of increased squash recovery latency.

**FIP buffer area vs. squash throughput tradeoff:** The `FreeInProgressBufDepth` parameter directly trades off SRAM area against squash recovery latency. At the worst-case depth (`ROBSize × MaxDestRegs`), the buffer can absorb any single squash without overflow, but the area cost is significant: for `ROBSize = 256` and `MaxDestRegs = 4`, the buffer requires `256 × 4 = 1024` entries × `PhysRegIdWidth` bits per thread. At the practical depth (`ROBSize × 2`), the area is halved but the implementation must guarantee that no single squash produces more than `ROBSize × 2` entries (which holds for ISAs where most instructions have ≤2 destinations). A smaller buffer also increases the risk of squash walk stalls: if the buffer fills faster than it drains during Phase 2 (when `SquashWidth × MaxDestRegs` entries arrive per cycle but no drain occurs), the walk must be throttled to avoid overflow. The drain duration `D = ⌈entries / available_ports_per_cycle⌉` is independent of buffer depth — it depends on the number of entries produced by the squash, not the buffer size. However, a smaller buffer may require walk throttling logic that adds control complexity. The recommended approach is to size the buffer at the worst-case depth for correctness and simplicity, accepting the area cost as a tradeoff for guaranteed no-stall squash recovery.

**When is the practical depth (`ROBSize × 2`) safe?** The practical depth is a valid configuration only when the ISA guarantees that no single instruction has more than 2 destination registers with `newPhysReg != prevPhysReg` (i.e., `MaxDestRegs ≤ 2` for all instructions). For general-purpose ISAs where `MaxDestRegs > 2` (e.g., x86 with condition code destinations), the worst-case depth `ROBSize × MaxDestRegs` must be used. If a depth smaller than `ROBSize × MaxDestRegs` is chosen, the implementation must include walk throttling logic that stalls the ROB squash walk when the FIP buffer approaches capacity, preventing overflow. This throttling adds control complexity and increases squash recovery latency.

**Recommended FIP buffer microarchitecture — circular buffer SRAM with head/tail pointers:** Each per-thread FIP buffer should be implemented as a circular buffer SRAM with `head[tid]` (drain read pointer) and `tail[tid]` (write pointer) registers. The drain operation pops from the head; the write operation (from `cmt_fip_write_*`) pushes to the tail. The buffer occupancy is tracked by an `entries[tid]` counter (or derived from head/tail difference). This structure matches the FIFO drain semantics described in Section 2.5 Phase 3 and Section 4.7.2. An entry count register is preferred over head/tail arithmetic because: (a) the superseding squash protocol requires clearing the buffer (setting `entries[tid] ← 0`), which is simpler with an explicit counter, and (b) the drain cadence logic checks `freeingInProgress[tid] not empty` (Section 4.7.2), which maps directly to `entries[tid] > 0`.

### 5.3 Internal State Summary

| State Element | Type | Depth | Width | Ports |
|--------------|------|-------|-------|-------|
| `freeLists[c]` (c = 0..6) | FIFO | `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` | `PhysRegIdWidth` | R: `MaxWidth × MaxDestRegs`, W: `MaxWidth × MaxDestRegs` |
| `freeLists_count[c]` (c = 0..6) | Register | 1 | `ceil(log2(NumPhysRegs[c] + MaxPushesBetweenCheckpoints + 1))` | Drives `fl_alloc_empty[c]` and `fl_alloc_count[c]` outputs |
| `freeingInProgress[t]` (t = 0..MaxThreads-1) | FIFO | `FreeInProgressBufDepth` | `PhysRegIdWidth` | R: `MaxWidth × MaxDestRegs`, W: `SquashWidth × MaxDestRegs` |
| `squash_in_progress[t]` (t = 0..MaxThreads-1) | Register | 1 | 1 | Set on squash initiation, cleared on `rob_squash_walk_done` |

### 5.4 Checkpoint State

| State Element | Type | Depth | Width | Description |
|--------------|------|-------|-------|-------------|
| `ckpt_head[c]` (c = 0..6) | Register | `NumCheckpoints` | `ceil(log2(NumPhysRegs[c] + MaxPushesBetweenCheckpoints))` | Saved head pointer per class per checkpoint slot |
| `ckpt_tail[c]` (c = 0..6) | Register | `NumCheckpoints` | `ceil(log2(NumPhysRegs[c] + MaxPushesBetweenCheckpoints))` | Saved tail pointer per class per checkpoint slot |
| `ckpt_count[c]` (c = 0..6) | Register | `NumCheckpoints` | `ceil(log2(NumPhysRegs[c] + MaxPushesBetweenCheckpoints + 1))` | Saved entry count per class per checkpoint slot |
| `ckpt_seqNum` | Register | `NumCheckpoints` | `SeqNumWidth` | Sequence number at checkpoint time |
| `ckpt_valid` | Register | `NumCheckpoints` | 1 | Checkpoint slot valid bit |

### 5.5 Hardware Resource Estimation

Assuming `NumPhysRegs = 256–512`, `MaxWidth = 8`, `MaxDestRegs = 2`, `MaxThreads = 4`, `NumCheckpoints = 8`, `SquashCheckpointInterval = 32`, `MaxPushesBetweenCheckpoints = 64`:

#### 5.5.1 Storage Resources

| Resource | Size | Width (bits) | Total (bits) | Notes |
|----------|------|-------------|-------------|-------|
| Per-class FIFO (7 classes) | `7 × (512 + 64)` | 9 | ~35,840 | Oversized by `MaxPushesBetweenCheckpoints` |
| Head/tail/count registers | 7 × 3 | 9–10 | ~200 | Registered pointers |
| FIP buffer | 4 × 512 | 9 | 18,432 | Per-thread, worst-case depth |
| Checkpoint state | 8 × 7 × 3 | 9–10 | ~1,500 | Head+tail+count per class per slot |
| **Total (FreeList block)** | — | — | **~56,000** | **≈ 7 KB** |

The FreeList is SRAM-dominated. The FIP buffer is the largest single component (~4.5 KB for 4 threads at worst-case depth). The checkpoint state is negligible (~200 bytes).

#### 5.5.2 Multi-Port SRAM Configuration

A **per-class banking design** is recommended. Each renameable class gets its own circular buffer SRAM bank. With multi-pump (2× clock), effective per-sub-bank capacity is ~4R/4W, sufficient for worst-case allocation + reclamation.

| Operation | Read ports | Write ports |
|-----------|------------|-------------|
| Allocation (`getReg`) | `MaxWidth × MaxDestRegs` | 0 |
| Reclamation (`addReg`) | 0 | `MaxWidth × MaxDestRegs` |
| Checkpoint save | 0 | 1 (snapshot buffer) |
| Checkpoint restore | 1 | 1 (pointer update) |

After per-class banking and time-multiplexing, effective per-class port count reduces to ~4–6 read and ~4–6 write ports.

#### 5.5.3 Critical Path Estimates

| Path | Estimated Delay | Notes |
|------|----------------|-------|
| `fl_alloc_req_valid` → `fl_alloc_resp_phys_reg` | ~200–350 ps | FIFO SRAM read + output mux |
| `cmt_fl_free_req_phys_reg` → tail pointer update | ~150–250 ps | Write address decode + SRAM write enable |
| `count` register → `fl_alloc_empty[]` | ~50–100 ps | Simple equality compare |
| `fl_ckpt_restore_valid` → head/tail/count load | ~1 cycle | Registered — SRAM read + register write |

The allocation path (`fl_alloc_req` → `fl_alloc_resp`) is likely on the Rename stage critical path. The FIFO read must complete within the Rename stage's clock period. For a 16:1 read mux with `PhysRegIdWidth = 9` bits, this is a ~2-level mux delay plus SRAM access — achievable in 200–350 ps at 7 nm, fitting comfortably in a 1 GHz+ pipeline stage.

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Derived From | Defined In |
|-----------|-------------|---------------|--------------|------------|
| `MaxWidth` | Maximum fetch/decode/rename/commit width (instructions per cycle) | 4–8 | — | Parent spec Section 5.5 |
| `NumPhysRegs` | Total physical registers per class | 256–512 | — | Parent spec Section 3.4.17 |
| `NumRegClasses` | Number of renameable register classes | 7 (Int, Float, Vec, VecElem, VecPred, Mat, CC) | — | Parent spec Section 5.5; `CCRegClass + 1` in gem5 |
| `MaxThreads` | Number of hardware threads (SMT) | 1–4 | — | Parent spec Section 5.1 |
| `MaxDestRegs` | Maximum destination registers per instruction | 2–4 | — | Parent spec Section 3.4.1 |
| `SquashWidth` | ROB entries processed per cycle during squash walk | 4–8 | — | Parent spec Section 5.1 |
| `ROBSize` | Reorder Buffer entries per thread | 128–512 | — | Parent spec Section 5.1 |
| `FreeInProgressBufDepth` | Per-thread `freeingInProgress` buffer depth. Must be ≥ `ROBSize × MaxDestRegs` to guarantee no overflow for any ISA. A smaller depth (e.g., `ROBSize × 2`) is valid only when `MaxDestRegs ≤ 2` for all instructions; otherwise, walk throttling logic is required to prevent overflow (see Section 5.2). | `ROBSize × MaxDestRegs` (worst-case safe), `ROBSize × 2` (ISA-constrained) | `ROBSize`, `MaxDestRegs` | This spec Section 5.2; parent spec Section 3.3.14 |

> **Note on top-level spec discrepancy:** The parent spec Section 5.5 defines `FreeInProgressBufDepth` with typical value `ROBSize × 2`, while this block spec uses `ROBSize × MaxDestRegs` as the worst-case safe default. The `ROBSize × 2` value is valid only for ISAs where `MaxDestRegs ≤ 2` (e.g., RISC-V without condition-code destinations). For general-purpose ISAs where `MaxDestRegs > 2` (e.g., x86 with condition code destinations), `ROBSize × MaxDestRegs` must be used. The top-level spec should be updated to reflect the worst-case safe value or clearly document the ISA constraint.
| `PhysRegIdWidth` | Bit width of a physical register identifier | `ceil(log2(NumPhysRegs))` | `NumPhysRegs` | Parent spec Section 3.3.2 |
| `RegClassWidth` | Bit width of register class selector | `ceil(log2(NumRegClasses))` | `NumRegClasses` | Parent spec Section 3.3.2 |
| `ThreadIdWidth` | Bit width of thread identifier | `ceil(log2(MaxThreads))` | `MaxThreads` | Derived from `MaxThreads` |
| `SeqNumWidth` | Sequence number bit width | 48–64 | — | Parent spec Section 5.1 |
| `SquashCheckpointInterval` | Instructions between rename map checkpoints | Per-branch or 16–32 | — | Parent spec Section 5.1; must satisfy `SquashCheckpointInterval × MaxDestRegs ≤ FreeInProgressBufDepth` |
| `NumCheckpoints` | Number of checkpoint slots for rename map + FreeList state | 8–16 | — | Parent spec Section 5.1; must be ≥ maximum number of in-flight branches |
| `MaxPushesBetweenCheckpoints` | Maximum number of `addReg()` pushes between two consecutive checkpoints | `SquashCheckpointInterval × MaxDestRegs` | `SquashCheckpointInterval`, `MaxDestRegs` | Determines FIFO circular buffer oversizing for checkpoint data integrity (Section 2.11.3) |

**Derivation of `MaxPushesBetweenCheckpoints`:** Between two consecutive checkpoints (separated by `SquashCheckpointInterval` instructions), the maximum number of `addReg()` pushes equals the number of commit-time frees that can occur in that window. Each committing instruction can free up to `MaxDestRegs` registers (its `prevPhysReg` values), so the worst case is `SquashCheckpointInterval × MaxDestRegs` pushes. This bound is tight: if every instruction in the interval commits and each has `MaxDestRegs` destination registers with distinct `prevPhysReg` values (i.e., `newPhysReg != prevPhysReg` for all), then exactly `SquashCheckpointInterval × MaxDestRegs` entries are pushed to the FreeList. The oversized circular buffer depth `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` ensures that these pushes cannot wrap the tail past the checkpoint's head position. **Note on conservativeness:** This bound is conservative — in practice, not all instructions between checkpoints commit (some may be squashed), and not all destinations trigger a free (Guard G1 may skip some). A tighter bound could be derived from the maximum number of committed instructions between checkpoints, but the conservative bound is used for simplicity and safety.

---

## 7. gem5 Deviations

### 7.1 Direct Commit → FreeList Reclamation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Reclamation caller | Rename (`removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030)) | Commit (directly via `cmt_fl_free_req_*` signals) |
| Trigger | Commit signals `doneSeqNum` to Rename via backward bus; Rename walks its `historyBuffer` | Commit knows `prevPhysReg` from ROB entry at commit time; issues reclamation directly |
| Data source for prev-phys-reg | Rename `historyBuffer` (`std::list<RenameHistory>`) | ROB entry field `robii_prev_phys_reg[]` (Section 3.4.16 of parent spec) |
| Reclamation bandwidth | Sequential (one `addReg()` call per loop iteration) | Vectorized (`MaxWidth × MaxDestRegs` slots per cycle) |
| Complexity | Requires history buffer maintenance in Rename, bidirectional communication | Eliminates history buffer; all reclamation consolidated in Commit |

### 7.2 `freeingInProgress` Ownership Model

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Buffer location | Rename (`rename.hh:367`) | Commit (physical location) |
| Population | Rename (`doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)) — direct internal call | Rename via `cmt_fip_write_*` signals to Commit (same producer, explicit interface) |
| Drain | Rename (`checkSignalsAndUpdate()` at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377)) — direct internal call | Commit (when `!squash_in_progress[tid]`) via `cmt_fl_free_req_*` signals |
| Drain condition | `!fromCommit->commitInfo[tid].robSquashing` (read from backward bus) | Internal `squash_in_progress[tid]` flag (avoids circular dependency) |
| `freeList->addReg()` driver | Rename | Commit (consolidates all FreeList reclamation in one block) |
| Drain bandwidth | All entries in single pass (unbounded per cycle) | Up to `MaxWidth × MaxDestRegs` per cycle (bounded by reclamation port width) |

### 7.3 Squash Recovery Data Source

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Rename map restore source | Rename `historyBuffer` | ROB entry (`robii_prev_phys_reg[]`, `robii_flat_dest_reg[]`) |
| `freeingInProgress` register source | Rename `historyBuffer` (`hb_it->newPhysReg`) | ROB squash walk response (`rob_squash_walk_new_phys_reg[][]`) |
| History buffer in Rename | Yes (`std::list<RenameHistory>` at [rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) | **Eliminated** — all data carried in ROB entries |

### 7.4 Multi-Class Queue Selection

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| `getReg()` call | `SimpleRenameMap::rename()` calls per-class `SimpleFreeList::getReg()` (no class parameter — implicit from the per-class rename map instance) | `UnifiedFreeList::getReg(RegClassType)` with explicit class selector on the wire (`fl_alloc_req_reg_class[]`) |
| `addReg()` dispatch | `UnifiedFreeList::addReg(PhysRegIdPtr)` at [free_list.hh:173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173) dispatches by `classValue()` | Same — class derived from `cmt_fl_free_phys_reg[j].classValue()` |

### 7.5 Removal of Rename → FreeList Free Path Signals

The parent spec (Section 3.3.2) originally defined `fl_free_req_valid` and `fl_free_phys_reg` as Rename → FreeList signals for register reclamation, mapped to `freeList->addReg()` called by Rename's `removeFromHistory()`. This block spec **removes** those signals entirely. All register reclamation flows through the Commit → FreeList interface (`cmt_fl_free_req_valid[]` / `cmt_fl_free_phys_reg[]`), consolidating the free path in one block. The parent spec's Section 3.3.2 now includes a supersession note (lines 990–994) acknowledging that these signals are removed and that all reclamation flows through the `cmt_fl_free_req_*` interface (Section 3.3.14). The `freeList->addReg(phys_reg)` function call mapping remains in §3.3.2's gem5 Function Call Mapping subsection for historical reference, with a note that the indirect path is replaced by the direct Commit→FreeList interface. No further changes to the top-level spec's §3.3.2 are needed. See Sections 2.4, 2.7, and 7.1.

### 7.6 Vectorized Allocation and Reclamation Interfaces

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Allocation bandwidth | Sequential `getReg()` calls within `SimpleRenameMap::rename()` | Vectorized `MaxWidth × MaxDestRegs` slots per cycle |
| Reclamation bandwidth | Sequential `addReg()` calls within a loop | Vectorized `MaxWidth × MaxDestRegs` slots per cycle |
| `freeingInProgress` population | Sequential `push_back()` calls within `doSquash()` loop | Vectorized `SquashWidth × MaxDestRegs` slots per cycle via `cmt_fip_write_*` |
| `freeingInProgress` drain | All entries in single `while` loop pass | Bounded by available `cmt_fl_free_req_*` port bandwidth per cycle |

### 7.7 Checkpoint-Based FreeList Recovery

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| FreeList recovery mechanism | No checkpoint for FreeList; recovered by walking the history buffer backward in `doSquash()` | Checkpoint saves full FIFO state (head, tail, count) per class; restore reconstructs FreeList in 1 cycle |
| Checkpoint state saved | N/A (no FreeList checkpoint) | `ckpt_head[c]`, `ckpt_tail[c]`, `ckpt_count[c]` per class per checkpoint slot |
| Recovery correctness | History buffer walk is always correct (software model) | Must save head + tail + count (not just head) to correctly restore FIFO state; circular buffer must be oversized to prevent wrap-around corruption (Section 2.11.3) |
| RenameMap spec cross-reference | N/A | **[CRITICAL]** The RenameMap spec (Section 2.9) pseudocode currently saves only `freeListHead[c]` (head pointer alone). This is a correctness bug — saving only the head pointer fails to account for registers freed (pushed to tail) after the checkpoint, which would incorrectly remain in the free list after restore. The RenameMap spec must be updated to save `ckpt_head[c]`, `ckpt_tail[c]`, `ckpt_count[c]` for correctness. The FreeList block spec (this document, Section 2.11.1) already correctly specifies all three fields. In gem5, the FreeList uses `std::queue<PhysRegIdPtr>` ([free_list.hh:76](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L76)) which has no checkpoint mechanism — recovery is via the history buffer walk, so this issue does not arise in gem5. It is specific to the hardware checkpoint mechanism introduced by this spec. |

---

## 8. Functional Correctness Constraints

1. **No double-free:** A physical register must not be reclaimed while it is still the current mapping for any in-flight instruction. The `freeingInProgress` protocol guarantees this by delaying squash-time reclamation until all younger instructions are flushed from IEW.

2. **No use-after-free:** A physical register reclaimed via `cmt_fl_free_req_*` must not be read by any in-flight instruction. For commit-time reclamation (`prevPhysReg`), this is guaranteed because the instruction is committing and the new mapping is already established. For squash-time reclamation (`freeingInProgress` drain), this is guaranteed by the three-phase protocol.

3. **No allocation from empty queue:** Rename must stall when the requested class's free list is empty. The `fl_alloc_empty[NumRegClasses]` status signals provide this information. If Rename issues an allocation request for a class whose free list is empty, `fl_alloc_resp_valid` for that slot is deasserted and no register is popped. The number of outstanding allocations (registers in flight between Rename and Commit) plus the free list count must equal `NumPhysRegs[class]`. The `fl_alloc_count[NumRegClasses]` signal provides the exact per-class count for `canRenameBundle()` — Rename must not issue more allocation requests for a class than `fl_alloc_count[c]` indicates are available.

4. **Per-class isolation:** Registers from one class must never appear in another class's free list. The class-dispatch logic in `addReg()` (based on `classValue()`) ensures this.

5. **`freeingInProgress` buffer overflow prevention:** The buffer depth `FreeInProgressBufDepth` must be ≥ `ROBSize × MaxDestRegs` to guarantee that a single full-ROB squash walk cannot overflow the buffer. Only one squash per thread can be in progress at a time — a new squash supersedes any prior squash, and the FIP buffer is cleared before the new squash walk begins. Therefore, the worst-case occupancy is bounded by `ROBSize × MaxDestRegs` entries per thread. If a smaller `FreeInProgressBufDepth` is chosen for area savings (e.g., `ROBSize × 2`), the implementation must guarantee that the worst-case squash never produces more entries than the buffer can hold (e.g., by constraining `MaxDestRegs` or `ROBSize`, or by stalling the squash walk when the buffer approaches capacity).

6. **Thread isolation (SMT):** Each thread's `freeingInProgress` buffer is independent. The per-class free lists are shared across threads (physical registers are not partitioned per thread). Allocation contention between threads is arbitrated by the Rename stage, not by the FreeList.

7. **Guard condition consistency (Guard G1):** The `newPhysReg != prevPhysReg` guard (**Guard G1**, defined in Section 2.4.1) must be applied identically in all three contexts: (a) commit-time reclamation of `prevPhysReg`, (b) squash-time `freeingInProgress` population with `newPhysReg`, and (c) squash-time rename map restoration. This prevents misc/zero registers (where no rename occurred) from being incorrectly freed or restored.

8. **Reclamation port arbitration correctness:** When commit-time frees and `freeingInProgress` drain compete for the same `cmt_fl_free_req_*` ports in the same cycle, commit-time frees must take priority (strict priority arbitration). Delaying commit-time reclamation could cause a false `fl_alloc_empty` indication, stalling Rename unnecessarily. The full arbitration policy and slot allocation algorithm are defined in Section 2.10.

9. **FIFO ordering:** The per-class free list FIFO ordering must be preserved. Registers freed earlier must be allocated earlier. This ensures deterministic behavior and prevents starvation in SMT configurations where threads share the same free list pool.

10. **`freeingInProgress` drain completeness:** All entries in `freeingInProgress[tid]` must be drained to the FreeList before Commit declares the squash complete for thread `tid`. No entry may be lost during the drain process.

11. **Checkpoint FIFO state completeness:** A checkpoint must save the full FIFO state (head, tail, count) for each per-class free list, not just the head pointer. Saving only the head pointer is a correctness bug — it fails to account for registers freed after the checkpoint, which would incorrectly remain in the free list after restore.

12. **Checkpoint data integrity:** The per-class FIFO circular buffer must be sized such that the tail pointer can never wrap past the oldest live checkpoint's head position. The recommended mechanism is an oversized circular buffer with depth `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` (Section 2.11.3). Alternative mechanisms (checkpoint data copy or tail stall) are also acceptable if they guarantee that SRAM entries between the checkpointed head and tail contain correct data at restore time.

13. **Atomic checkpoint save/restore:** The FreeList checkpoint save/restore must be atomic with the RenameMap checkpoint save/restore. The `fl_ckpt_save_valid` / `fl_ckpt_restore_valid` signals must be asserted simultaneously with `rmap_ckpt_save_valid` / `rmap_ckpt_restore_valid` to ensure the rename map and FreeList state are consistent at the checkpoint point.

14. **Empty-class allocation undefined value:** If Rename issues an allocation request for a class whose free list is empty, `fl_alloc_resp_valid[i]` is deasserted and `fl_alloc_resp_phys_reg[i]` is undefined. Rename must not consume the undefined physical register ID. The `fl_alloc_empty[]` signals provide advance notice to prevent such requests.

15. **`freeingInProgress` ownership handoff:** Rename populates `freeingInProgress[tid]` during Phase 2 (ROB squash walk). Commit drains it during Phase 3. The handoff occurs at `rob_squash_walk_done` — Rename must not write to the buffer after this signal is asserted, and Commit must not drain before it. This is naturally enforced by the three-phase protocol but must be maintained as an invariant if the protocol is modified.

16. **Superseding squash FIP buffer clearing:** When a superseding squash occurs for thread `tid`, the `freeingInProgress[tid]` buffer must be cleared before the new ROB walk begins. This prevents double-counting of registers that were already identified in the abandoned walk and will be re-identified in the new walk. The FIP buffer is always empty at the start of a new squash walk, ensuring the worst-case occupancy is bounded by `ROBSize × MaxDestRegs` entries per thread. See Section 2.5 (Superseding Squash Behavior) for the full specification.

---

## 9. Review Issue Resolutions

> **Note:** This section serves as a changelog documenting the review history. The main spec (Sections 1–8) incorporates all validated changes and should be read as the authoritative specification. This section is retained for traceability but is not required for understanding the spec — readers can focus on Sections 1–8 and consult this section only to understand the rationale behind specific design decisions.

This section documents the review issues raised against the FreeList block spec, the validation result against the C++ O3 source code, and the changes made to address validated issues.

### 9.1 DS Review Issues

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| DS FL-S1 | SIGNIFICANT | `freeingInProgress` buffer sizing not specified. Buffer must hold `ROBSize × MaxDestRegs` entries in worst case. Must define buffer depth and overflow handling. | **Yes** — The spec had `FreeInProgressBufDepth` in Section 5.2 and Section 6 but did not explicitly state it as a parameterized value or document overflow handling. In gem5, `freeingInProgress` is a `std::vector` ([rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367)) that grows dynamically — no overflow is possible in software. Hardware requires a fixed-depth buffer with explicit overflow analysis. | Updated Section 5.2 to separate `FreeInProgressBufDepth` as a parameterized value from the worst-case and practical depth formulas. Added "Overflow handling" row to the Section 5.2 property table documenting that overflow cannot occur by construction when `FreeInProgressBufDepth ≥ ROBSize × MaxDestRegs`. Updated Section 6 `FreeInProgressBufDepth` parameter description to include the overflow guarantee. Updated Section 8 constraint 5 to use the correct bound (`ROBSize × MaxDestRegs` instead of `SquashCheckpointInterval × MaxDestRegs`) and to document the single-squash-in-progress invariant and area-saving alternatives. |
| DS FL-M1 | MINOR | `fl_alloc_empty[reg_class]` signal should document Rename's expected behavior when asserted (stall or squash). | **Yes** — The spec stated Rename uses `fl_alloc_empty[]` for `canRename()` but did not specify whether Rename stalls or squashes. In gem5, `canRename()` returns `false` at [rename_map.cc:120](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L120) when `numFreeEntries()` is insufficient, and Rename blocks at [rename.cc:687](file:///home/cp/gem5/src/cpu/o3/rename.cc#L687) — it never squashes due to free list emptiness. | Updated Section 3.1.3 `fl_alloc_empty[]` signal description to explicitly state: "When `fl_alloc_empty[c]` is asserted for any class required by the current instruction, Rename must stall (block) — it does not squash." Added C++ source references. |
| DS FL-M2 | MINOR | `fl_alloc_empty` signal interaction with Rename's structural hazard check not explicitly documented. | **Yes** — The spec had a paragraph on `canRename()` / `canRenameBundle()` relationship but did not explicitly document the structural hazard pipeline interaction. In gem5, `readFreeEntries()` at [rename.cc:1307](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1307) reads free register counts, `canRename()` checks them, and Rename blocks if insufficient — this is a structural hazard check that occurs before allocation requests are issued. | Added "Structural hazard interaction" paragraph in Section 3.1.3 documenting how `fl_alloc_empty[]` feeds into Rename's stall logic, the ordering constraint (check before issuing allocation requests), and the C++ source references. |
| DS FL-M3 | MINOR | `cmt_fl_free_req_*` interface listed in top-level spec Section 3.3.14 but `freeingInProgress` drain path not mentioned. | **Partially** — The top-level spec Section 3.3.14 does mention FIP drain in its notes (lines 2070-2072: "Commit internally multiplexes commit-time frees and `freeingInProgress` drain"), but the interface table itself does not enumerate the two sources. The block spec Section 2.10 already provides the full arbitration policy. | Added clarifying note in Section 3.3.1 explicitly enumerating the two reclamation sources on the `cmt_fl_free_req_*` interface and cross-referencing Section 2.10 for the arbitration policy. |
| DS FL-M4 | MINOR | `addRegs()` template function hardware equivalent (bulk queue insertion) not described. | **Yes** — The spec described initialization as a counter-driven sequential load but did not explicitly map `addRegs()` to its hardware equivalent. In gem5, `addRegs()` at [free_list.hh:86-92](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L86-L92) iterates a range and calls `push()` per entry, used exclusively during initialization by `initFreeList()` at [regfile.cc:145-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145-L194). | Added "Hardware equivalent of `addRegs()` (bulk queue insertion)" paragraph in Section 2.8.1 documenting that `addRegs()` is a construction-time-only operation with no runtime hardware equivalent, and that the hardware reset sequence uses counter-driven sequential load instead. |

### 9.2 GLM Review Issues

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| GLM FL-S1 | SIGNIFICANT | Top-level spec Section 3.3.14 erroneously claims FreeList-to-Commit response channel. Phantom interface should be removed from top-level spec. | **Partially** — The top-level spec Section 3.3.14 already corrects the phantom interface claim in its text (lines 2079-2082: "No response channel exists from FreeList back to Commit"), but the section title "Commit ↔ FreeList Interface" implies bidirectionality, which is misleading. The block spec already correctly states there is no response channel. | Strengthened the note in Section 3.3.1 to explicitly call out the top-level spec's misleading section title and recommend it be changed to "Commit → FreeList Interface". |
| GLM FL-S2 | SIGNIFICANT | `freeingInProgress` buffer size not parameterized. Must define buffer depth parameter and overflow handling. | **Yes** — Same as DS FL-S1. | Same change as DS FL-S1 (see above). |
| GLM FL-M1 | MINOR | `cmt_fl_free_req_valid` array dimension is `MaxWidth × MaxDestRegs` but when `commitWidth > 1`, actual frees may exceed this if both commit-time frees and `freeingInProgress` drain occur simultaneously. Arbitration needed. | **Not a new issue** — The spec already addresses this in Section 2.10 (Reclamation Port Arbitration). The total number of frees per cycle is bounded by `MaxWidth × MaxDestRegs` because the arbitration multiplexes both sources onto the same ports. Commit-time frees take priority; FIP drain fills remaining slots. When commit-time frees consume all ports, FIP drain is deferred (Section 2.10.3). This is not an overflow condition — it is a bandwidth limitation that the spec already documents. | No change needed. The existing Section 2.10 already covers this scenario. |
| GLM FL-M2 | MINOR | Top-level spec Section 3.3.14 describes Commit→FreeList interface differently from FreeList spec. | **Not validated** — Comparison of the top-level spec Section 3.3.14 (lines 2068-2082) with the block spec Section 3.3.1 shows consistent signal names, widths, and descriptions. Both specify `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` and `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]`. Both state no response channel exists. The only difference is the level of detail — the block spec provides more context about the two reclamation sources and arbitration, which is appropriate for a block-level spec. | No change needed. The interfaces are consistent. |

### 9.3 Kimi Review Issues

| Issue ID | Description | Validated | Change Made |
|----------|-------------|-----------|-------------|
| Kimi 1 | `freeingInProgress` buffer size should be parameterized. | **Yes** — Same as DS FL-S1 and GLM FL-S2. | Same change as DS FL-S1 (see above). |
| Kimi 2 | Consider documenting overflow handling for `freeingInProgress`. | **Yes** — Same as DS FL-S1 and GLM FL-S2. | Same change as DS FL-S1 (see above). |

### 9.4 Consistency Review Issues

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| CR FL-M1 | Medium | `fl_free_req_valid`/`fl_free_phys_reg` (Rename-side reclamation signals) must be removed from the top-level spec's §3.3.2 since Commit-side reclamation replaces them. | **Already addressed** — The top-level spec §3.3.2 (lines 990–994) already includes a supersession note stating these signals are removed and all reclamation flows through `cmt_fl_free_req_*` (§3.3.14). The block spec §7.5 already documents the removal. The signals do not appear in the §3.3.2 interface table. The `freeList->addReg(phys_reg)` function call mapping remains in the gem5 Function Call Mapping subsection for historical reference only. | Updated §7.5 to acknowledge the top-level spec's existing supersession note and clarify that no further changes to §3.3.2 are needed. |
| CR FL-M2 | Medium | FreeList checkpoint signals (`fl_ckpt_*`) should be added to the top-level spec's interface tables. | **Yes — gap confirmed** — The top-level spec §3.3.22b defines RenameMap checkpoint signals but omits the FreeList checkpoint signals. The top-level spec's note at §3.3.14 (lines 2063–2077) incorrectly states checkpoint signals "are internal to the Rename block and implementation-specific" — this is wrong for `fl_ckpt_*` signals, which cross block boundaries (Rename → FreeList, FreeList → Rename). The block spec §2.11.5 and §3.6 already define the full `fl_ckpt_*` signal set. | Added a "Top-level spec gap" note in §3.6 documenting the missing signals and recommending the top-level spec extend §3.3.22b or add a new subsection (e.g., "3.3.22c Rename ↔ FreeList Checkpoint Interface"). |
| CR FL-L1 | Low | The interface title "Commit ↔ FreeList" in the top-level spec §3.3.14 is misleading — it should be "Commit → FreeList" since reclamation is unidirectional. | **Yes — confirmed** — The top-level spec §3.3.14 (line 1906) uses "Commit ↔ FreeList Interface" as the section title, but the interface is unidirectional: Commit → FreeList only. No response channel exists from FreeList back to Commit (the top-level spec itself states this at lines 2090–2093). The block spec already uses the correct title "Commit → FreeList (Reclamation)" in §3.3 and §3.3.1, and already includes a note in §3.3.1 recommending the top-level spec update its title. | No change needed in the block spec — the correct title and the recommendation to the top-level spec are already present (§3.3.1, last paragraph). The top-level spec's §3.3.14 title should be changed from "Commit ↔ FreeList Interface" to "Commit → FreeList Interface". |

### 9.5 Second-Round Review Issues (GLM, DS, Kimi)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| GLM FL-S1r | SIGNIFICANT | Checkpoint restore timing description contradicts itself — "combinational" vs. "takes one cycle" in Section 2.11.2. | **Yes** — Section 2.11.2 stated "This is combinational — pointer restoration takes one cycle." The term "combinational" implies same-cycle (0-cycle latency), but "takes one cycle" implies 1-cycle registered latency. The timing table in Section 4.5 correctly specifies N+1 (1 cycle after request). The C++ source has no checkpoint mechanism (gem5 recovers via history buffer walk), so the timing is a hardware design choice. A registered 1-cycle operation is the correct specification — checkpoint SRAM read and pointer register update require a clock edge. | Fixed Section 2.11.2 to state "This is a registered 1-cycle operation" with rationale. Updated `fl_ckpt_restore_done` timing in Section 2.11.5, Section 3.6, and Section 4.6 from "Combinational" to "1-cycle latency". |
| GLM FL-S2r | SIGNIFICANT | Top-level spec omits `fl_ckpt_*` signals from its interface tables and incorrectly labels them as "internal to Rename". | **Yes — gap confirmed** — Same as CR FL-M2. The top-level spec §3.3.22b defines RenameMap checkpoint signals but omits FreeList checkpoint signals. The top-level spec's note at §3.3.14 (lines 2063–2077) incorrectly states checkpoint signals "are internal to the Rename block and implementation-specific" — this is wrong for `fl_ckpt_*` signals, which cross block boundaries (Rename → FreeList, FreeList → Rename). The block spec §3.6 already has a "Top-level spec gap" note documenting this. | No additional change needed in the block spec — the gap note in §3.6 already documents this issue and recommends the top-level spec be updated. |
| GLM FL-L1r | LOW | FIP buffer behavior on superseding squash is not explicitly specified. | **Yes** — The spec mentioned superseding squash only in passing in the Section 5.2 overflow handling paragraph ("a new squash supersedes any prior squash, and the FIP buffer is cleared before the new squash walk begins") but did not provide a dedicated specification of the behavior. In gem5, `doSquash()` at [rename.cc:934](file:///home/cp/gem5/src/cpu/o3/rename.cc#L934) does NOT clear `freeingInProgress` on a superseding squash — it continues appending because history buffer entries are erased as processed ([rename.cc:984](file:///home/cp/gem5/src/cpu/o3/rename.cc#L984)), so a new call only processes unconsumed entries. The hardware model differs because the ROB walk re-initiates from a new starting point, potentially re-visiting entries. Clearing the buffer avoids double-counting. | Added "Superseding Squash Behavior" subsection in Section 2.5 with explicit specification for both Phase 2 and Phase 3 superseding scenarios. Added constraint 16 in Section 8. Updated Section 5.2 overflow handling to cross-reference the new subsection. |
| GLM FL-L2r | LOW | Top-level spec Section 3.3.14 title could be clearer — "Commit ↔ FreeList" implies bidirectionality. | **Yes — confirmed** — Same as CR FL-L1. The block spec already notes this in Section 3.3.1. | No change needed in the block spec. The top-level spec's §3.3.14 title should be changed to "Commit → FreeList Interface". |
| Kimi FL-1r | MINOR | Top-level title inconsistency — Section 3.3.14 title says "Commit ↔ FreeList" but interface is unidirectional. | **Yes** — Same as GLM FL-L2r and CR FL-L1. | No change needed in the block spec. |
| Kimi FL-2r | MINOR | Missing top-level signals — FreeList checkpoint signals absent from top-level spec. | **Yes** — Same as GLM FL-S2r and CR FL-M2. | No change needed in the block spec. |
| Kimi FL-3r | MINOR | Signal detail gap — some signal definitions lack explicit class signal in reclamation. | **Not validated** — The spec already documents in Section 2.3, Section 3.3.1, and the `addReg()` description that class dispatch is derived from `cmt_fl_free_phys_reg[j].classValue()` — no explicit class signal is needed on the reclamation path. This matches gem5's `UnifiedFreeList::addReg()` at [free_list.hh:173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173), which dispatches by `freed_reg->classValue()`. The existing documentation is sufficient. | No change needed. |
| GLM C1 (cross-block) | CRITICAL | FreeList checkpoint correctness — saving only the head pointer is insufficient; full FIFO state (head/tail/count) must be captured. | **Already addressed in this spec** — The FreeList block spec Section 2.11.1 already correctly specifies `ckpt_head[c]`, `ckpt_tail[c]`, `ckpt_count[c]`. Section 8 constraint 11 already states the full FIFO state requirement. The issue exists in the RenameMap block spec (Section 2.9), whose pseudocode saves only `freeListHead[c]`. Validated against C++ source: `SimpleFreeList` uses `std::queue<PhysRegIdPtr>` ([free_list.hh:76](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L76)) which internally maintains head, tail, and size — all three are required to reconstruct queue state. gem5 does not checkpoint the FreeList (recovery is via history buffer walk), so this issue is specific to the hardware checkpoint mechanism. | Strengthened the cross-reference note in Section 7.7 to mark it as **[CRITICAL]** with a detailed explanation of the correctness bug and C++ source validation. Added C++ source reference in Section 2.11.1 explaining why all three fields are needed. |

### 9.6 Third-Round Review Issues (GLM, MM)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| GLM FL-M3 | MEDIUM | FIP drain thread selection in SMT — no arbitration policy specified for which thread's FIP buffer to drain when multiple threads have pending entries. | **Yes** — Section 2.10.4 stated "FIP drain may target any thread's buffer" but did not specify how Commit selects which thread to drain. In gem5, thread scheduling is implicit — `checkSignalsAndUpdate()` at [rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366) processes one thread per `tick()` call, and the thread iteration order is determined by the CPU's `activeThreads` list. The hardware model requires an explicit arbitration policy since multiple threads may have non-empty FIP buffers simultaneously. | Added "FIP drain thread arbitration policy" paragraph in Section 2.10.4 specifying round-robin as the recommended policy, with alternatives (oldest-squash-first, priority-based). Documented that this is a hardware design choice not constrained by gem5's software model. |
| MM FL-X1 | MEDIUM | `fl_alloc_empty[]` timing not explicitly stated — the flag is described as "combinational (always valid)" but the update timing relative to reclamation should be made explicit. | **Yes** — Section 3.1.3 described `fl_alloc_empty[]` as "Combinational" timing, and Section 4.2 stated the flag updates in N+1 after reclamation. These are consistent (the flag is a combinational function of registered state), but the distinction was not explicit in the signal table. In gem5, `hasFreeRegs()` at [free_list.hh:107](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L107) returns `!freeRegs.empty()` computed from the current state — there is no cycle-level timing concern in software. In hardware, the flag reflects the registered count from the previous cycle, so frees from cycle N are visible in the flag at cycle N+1. | Updated Section 3.1.3 `fl_alloc_empty[]` timing from "Combinational" to "Combinational output of registered state (updated at clock edge)" and added "Update timing" paragraph explaining the N+1 visibility and the one-cycle lag. Updated Section 4.6 timing summary table to match. |
| MM FL-X2 | LOW | FIP buffer size tradeoff (area vs. squash throughput) not discussed. | **Yes** — Section 5.2 provided worst-case and practical depth values but did not discuss the area vs. throughput tradeoff. Section 6 parameterized `FreeInProgressBufDepth` but did not explain the design implications of choosing a smaller vs. larger depth. In gem5, `freeingInProgress` is a `std::vector` ([rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367)) that grows dynamically — no area tradeoff exists in software. Hardware requires a fixed-depth pre-allocated buffer with explicit area vs. correctness tradeoff analysis. | Added "FIP buffer area vs. squash throughput tradeoff" paragraph in Section 5.2 documenting the area cost at worst-case depth, the ISA constraints for practical depth, the walk throttling risk with smaller buffers, and the recommendation to use worst-case depth for simplicity. |

### 9.7 Fourth-Round Review Issues (DS, GLM, Kimi, MM)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| GLM #6 / Round-4 | MEDIUM | FIP drain start timing ambiguity — Section 2.5 Phase 3 says "immediately after" `rob_squash_walk_done` while Section 4.4 says N+1. | **Yes** — Phase 3 used "immediately after" which could be interpreted as combinational (same cycle), conflicting with the registered timing in Section 4.4. The registered timing (N+1) is correct because `squash_in_progress[tid]` is cleared at the rising edge and drain logic evaluates it in the next cycle. | Updated Section 2.5 Phase 3 to explicitly state "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing)" with rationale about the flag clearing and evaluation timing. |
| GLM #5 / KIMI-FL-M1 / MM #1 | MEDIUM | Per-class FIFO port serialization protocol under-specified. Spec mentions limiting ports but does not provide a concrete algorithm. | **Yes** — The spec acknowledged the worst-case port requirement and suggested limiting to `MaxDestRegs` per class, but did not specify how Rename determines which instructions can proceed given port constraints. A hardware implementer needs a deterministic algorithm. | Added "Concrete serialization algorithm when per-class read ports are limited to `P`" in Section 2.2 with pseudocode showing how Rename computes cumulative per-class demand, truncates the bundle at the instruction that would exceed the port limit, and retries stalled instructions in the next cycle. |
| GLM #4 | MEDIUM | `FreeInProgressBufDepth` typical value discrepancy between top-level spec (`ROBSize × 2`) and block spec (`ROBSize × MaxDestRegs`). | **Yes** — The top-level spec Section 5.5 uses `ROBSize × 2` while the block spec uses `ROBSize × MaxDestRegs`. The `ROBSize × 2` value is valid only for ISAs with `MaxDestRegs ≤ 2`. The discrepancy could mislead implementers. | Added a "Note on top-level spec discrepancy" in Section 6 after the `FreeInProgressBufDepth` parameter, documenting the discrepancy and recommending the top-level spec be updated. |
| KIMI-FL-M2 | MEDIUM | `fl_alloc_count[]` width is uniform (`ceil(log2(NumPhysRegs_max + 1))`) across all classes, wasting bits for smaller classes. No justification provided. | **Yes** — The uniform width simplifies interface routing but wastes bits for classes like `CCRegClass`. The spec did not justify this choice or mention the `MiscRegClass` slot behavior. | Added "Width note" in Section 3.1.3 `fl_alloc_count[]` description justifying the uniform width as an interface simplification, noting that unused upper bits are tied to zero for smaller classes, and that the `MiscRegClass` slot (index 7) is always zero. |
| KIMI-FL-M3 | MEDIUM | FIP drain thread arbitration is a recommendation, not a requirement. No starvation-freedom guarantee. | **Yes** — Section 2.10.4 recommended round-robin but did not mandate any property. Without a starvation-freedom requirement, an implementation could indefinitely delay draining a thread's FIP buffer. | Added starvation-freedom requirement in Section 2.10.4: "Regardless of the policy chosen, the arbitration must be starvation-free: if a thread's FIP buffer is non-empty and `!squash_in_progress[tid]`, that thread must be selected for drain within a bounded number of cycles." |
| KIMI-FL-L3 | LOW | `addRegs()` not explicitly prohibited at runtime. Spec says "no runtime equivalent" but does not forbid runtime use. | **Yes** — The spec stated `addRegs()` has no runtime hardware equivalent but did not explicitly prohibit a runtime bulk-insert interface, which could lead to misinterpretation. | Added explicit prohibition in Section 2.8.1: "The `addRegs()` bulk-insert operation is valid only during reset/initialization. All runtime reclamation must use the single-register `cmt_fl_free_req_*` interface — no runtime bulk-insert interface exists." |
| GLM #9 | LOW | Checkpoint restore availability timing N+2 could be clearer — no rationale for why registers aren't available at N+1 after pointer restore. | **Yes** — Section 4.5 stated N+2 availability but did not explain why the FIFO cannot be read immediately after pointers are restored at N+1. The reason is SRAM read latency after pointer update. | Added "Why N+2 for restored register availability" paragraph in Section 4.5 explaining the SRAM read-after-pointer-update latency: pointers update at the rising edge of N+1, FIFO read logic uses updated pointers combinationally in N+1, but SRAM output registers latch at end of N+1, making data visible in N+2. |
| GLM #10 | INFO | `cmt_fip_write_*` interface is between Rename and Commit but documented in FreeList spec, which could confuse implementers about signal ownership. | **Yes** — The interface is Rename → Commit, not Rename → FreeList. It is documented in the FreeList spec because the FIP buffer contents are eventually drained to the FreeList, but this placement could mislead about which block owns the signals. | Added cross-reference note in Section 3.2: "This interface is between Rename and Commit (not directly between Rename and the FreeList). It is documented in the FreeList block spec because the FIP buffer contents are eventually drained to the FreeList via the `cmt_fl_free_req_*` interface. For the Commit block's perspective on FIP buffer management, see the Commit block spec." |
| MM #3 | LOW | Section 2.10 (Reclamation Port Arbitration) is in the FreeList spec but the arbitration logic is in Commit. This could confuse FreeList-focused implementers. | **Yes** — The spec already noted that arbitration is in Commit, but the note was not prominent enough. A FreeList implementer might spend time understanding arbitration that is not their concern. | Added prominent note in Section 2.10: "Implementers focused on the FreeList should treat the `cmt_fl_free_req_*` interface as a simple write port with no backpressure; the arbitration complexity is entirely within Commit's domain." |
| MM #6 | INFO | `MiscRegClass` exclusion from free list not motivated beyond a brief note. | **Yes** — The spec stated MiscRegClass uses fixed mapping but did not explain why (CSRs are never renamed, data lives in ThreadContext). | Added brief motivation in Section 2.1: "Misc registers (CSRs, control registers) are never renamed — each architectural misc register maps to a fixed physical location, so no free list allocation or reclamation is needed. Their data values live in the `ThreadContext` (CSR file), not in the `PhysRegFile`." |
| MM #7 | INFO | SMT allocation arbitration policy not recommended. | **Yes** — Section 2.9 item 4 stated that Rename arbitrates but did not recommend a specific policy. | Added recommendation in Section 2.9 item 4: "Recommended arbitration policy: Round-robin among threads with pending rename bundles, which provides fairness and prevents starvation. Rename must re-check `fl_alloc_empty[]` each cycle after arbitration, since another thread may have consumed the last register of a class in the previous cycle." |
| MM #5 | LOW | No cross-reference to RenameMap block spec's checkpoint section. | **Yes** — The FreeList checkpoint mechanism is tightly coupled with the RenameMap checkpoint mechanism (atomic save/restore), but no explicit cross-reference existed. | Added cross-reference in Section 2.11: "The FreeList checkpoint save/restore must be atomic with the RenameMap checkpoint save/restore — see the RenameMap block spec Section 2.9 for the rename map checkpoint mechanism and the atomicity requirement." |
| MM #2 | MEDIUM | Combinational bypass described as optional, not recommended. | **Partially** — The spec described the bypass as a performance optimization and recommended it for high-throughput designs, but the language was not strong enough. The bypass should be the default recommendation for high-throughput designs. | Strengthened the recommendation in Section 4.2: "For designs targeting high throughput under register pressure, the combinational bypass is recommended as the default approach. The area cost is modest (a mux in the FreeList allocation response path), and the performance benefit justifies the investment." |
| DS FL-I1 / GLM #1 / KIMI-FL-C1 | HIGH | FreeList checkpoint signals missing from top-level spec. | **Valid — top-level spec gap** | Already noted in block spec §3.6. No block spec change needed — this is a top-level spec issue. |
| DS FL-I2 / GLM #7 / KIMI-FL-S1 | LOW | Top-level spec §3.3.14 title misleading. | **Valid — top-level spec issue** | Already noted in block spec §3.3.1. No block spec change needed. |
| DS FL-I3 / GLM #2 / KIMI-FL-S2 | HIGH | RenameMap spec checkpoint saves only head pointer. | **Valid — cross-spec bug** | Already noted in block spec §7.7. No block spec change needed — this is a RenameMap spec issue. |
| GLM #3 | MEDIUM | `fl_alloc_count[]` missing from top-level spec §3.3.2. | **Valid — top-level spec gap** | No block spec change needed — this is a top-level spec issue. |
| GLM #8 / KIMI-FL-L1 | LOW | Combinational bypass lacks detailed specification / explicit signal. | **Partially valid** — The bypass is an optional optimization. Adding a dedicated signal would over-specify an implementation detail. The strengthened recommendation in Section 4.2 is sufficient. | Strengthened recommendation language (see MM #2 above). No dedicated bypass signal added — this is an implementation optimization that should not be mandated at the interface level. |
| KIMI-FL-L2 | LOW | Tail-stall alternative for checkpoint data integrity lacks performance analysis. | **Not addressed** — The tail-stall mechanism is mentioned as an alternative in Section 2.11.3 but a full performance analysis is out of scope for the FreeList block spec. The recommended approach (oversized buffer) avoids the stall entirely. | No change. The oversized buffer is the recommended approach; tail-stall is documented as an alternative for area-constrained designs. |
| MM #4 | LOW | No default `SquashCheckpointInterval` value recommended. | **Partially valid** — The parameter is defined in the parent spec Section 5.1 with typical value "Per-branch or 16–32". The block spec should not override the parent spec's parameter definition. | No change. The `SquashCheckpointInterval` parameter is defined in the parent spec; the block spec Section 6 references it. |

### 9.8 Fifth-Round Review Issues (DS, GLM, Kimi, MM)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| DS/GLM/MM §2.12 | MEDIUM | Zero/constant register and locked register handling not explicitly documented. The `newPhysReg != prevPhysReg` guard naturally handles these cases, but the spec does not explain the semantics. | **Yes** — In gem5, zero registers (e.g., RISC-V `x0`) are mapped during `UnifiedRenameMap::init()` and never renamed, so the guard always evaluates to true. Initial architectural mappings "lock" physical registers by consuming them from the free list. The FreeList has no awareness of mapped registers — it only tracks free ones. Validated against C++: the guard at `rename.cc:1029` and `rename.cc:957` prevents zero/locked registers from entering the free/reclaim paths. | Added Section 2.12 documenting zero register handling and locked register semantics. |
| MM §4 | MEDIUM | No explicit state machine descriptions for the per-thread squash protocol, FIP drain cadence, and per-class FIFO count state. Hardware implementers benefit from FSM-style descriptions. | **Yes** — The spec describes these behaviors textually in Sections 2.5, 2.10, and 4.2 but does not provide FSM diagrams or pseudocode state machines. The C++ source has no explicit FSM (it is a passive data structure), but the hardware protocol has implicit state machines that should be documented for hardware-friendliness. | Added Section 4.7 with state machine descriptions for per-thread squash state (FSM diagram), FIP drain cadence (pseudocode), and per-class FIFO count state. |
| DS §5.2 / MM §8 | LOW | No consolidated hardware resource estimation section. Storage resources, multi-port SRAM configuration, and critical path estimates are spread across multiple sections or absent. | **Yes** — The spec has data structure sizes in Section 5 but no consolidated resource estimation, SRAM configuration guidance, or critical path analysis. These are useful for hardware implementers sizing the block. The C++ source provides no hardware resource guidance (it is a software model). | Added Section 5.5 with storage resource estimates, multi-port SRAM configuration, and critical path estimates. |

### 9.9 Sixth-Round Review Issues (DS, GLM, Kimi)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| FL-R5 / GLM-R5 | MEDIUM | `canRenameBundle()` is necessary but not sufficient when per-class read ports are limited. The port serialization algorithm in Section 2.2 can truncate a bundle even when `canRenameBundle()` passes. | **Yes** — In gem5, allocations are sequential within a cycle (`SimpleRenameMap::rename()` calls `SimpleFreeList::getReg()` per destination), so there is no port constraint. The hardware vectorization introduces per-class read port limits that gem5 does not have. When `canRenameBundle()` passes (sufficient free registers exist per `fl_alloc_count[]`), the port serialization algorithm may still truncate the bundle if the per-class allocation demand across instructions exceeds the available read ports. This is a performance concern, not a correctness bug. | Added explicit note in Section 2.2 after the serialization algorithm: "`canRenameBundle()` is necessary but not sufficient when per-class read ports are limited." Explained the interaction and clarified that the serialization algorithm's truncation is the authoritative decision point. |
| FL-R8 / GLM-R8 | LOW | FIP drain worst-case time not quantified. Section 2.10.3 notes the bandwidth mismatch but doesn't provide a worst-case example. | **Yes** — In gem5, FIP drain happens in a single unbounded `while` loop ([rename.cc:1371-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1371-L1377)), so there is no per-cycle drain time. The hardware spec limits drain to available reclamation port bandwidth per cycle, making drain time dependent on configuration parameters. Without a concrete example, implementers cannot assess the squash recovery latency impact. | Added "Worst-case FIP drain time example" in Section 2.10.3 with concrete calculations for `ROBSize = 256`, `MaxDestRegs = 4`, `MaxWidth = 4`: 86 cycles with one committing instruction, 64 cycles with no commit-time frees, and noting that full-ROB squashes can require tens to hundreds of cycles for FIP drain. |

### 9.10 Seventh-Round Review Issues (DS, GLM, Kimi)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| FL-DS-1 | Low | `addRegs()` bulk-insert path not reflected in data structure diagram. Section 5 does not show the relationship between `initFreeList()` and the `addRegs()` path. | **Yes** — Section 5.1 describes per-class FIFO queues but does not include an initialization dataflow. In gem5, `addRegs()` at [free_list.hh:86-92](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L86-L92) is used exclusively during initialization by `initFreeList()` at [regfile.cc:145-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L145-L194). | Added "Initialization dataflow" paragraph in Section 5.1 documenting the three-step initialization sequence and the FreeList-before-RenameMap ordering dependency. |
| FL-DS-2 | Low | Gem5 `hasFreeRegs()` return semantics differ from `fl_alloc_empty[]` timing. `hasFreeRegs()` reflects `addReg()` results from earlier in the same tick, while hardware has a one-cycle gap. | **Yes** — The spec already documents the N+1 update timing in Section 3.1.3, but the explicit comparison with gem5's synchronous behavior was missing. In gem5, `hasFreeRegs()` at [free_list.hh:107](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L107) returns `!freeRegs.empty()` synchronously. | Added "gem5 synchronous vs. hardware one-cycle gap" paragraph in Section 3.1.3 explicitly comparing the two timing models. |
| FL-DS-7 | Low | Combinational bypass from Commit reclamation to Rename allocation lacks concrete specification — no muxing logic, signal interaction, or priority rules defined. | **Yes** — Section 4.2 recommended the bypass but did not provide implementation guidance. An implementer needs to know: (a) how the bypass mux works, (b) how it interacts with `fl_alloc_empty[]`/`fl_alloc_count[]`, and (c) priority when the same register is being freed and requested. | Added "Combinational bypass implementation sketch" in Section 4.2 with pseudocode showing the bypass mux logic, the `pending_free_count` computation for `fl_alloc_empty[]`/`fl_alloc_count[]` adjustment, and the priority (bypass first, then FIFO pop). |
| FL-DS-8 | Low | Checkpoint restore N+2 availability explanation assumes circular buffer SRAM with registered outputs but does not state this assumption explicitly. | **Yes** — Section 4.5 explained the N+2 timing but did not explicitly state the assumed FIFO implementation. An alternative implementation (e.g., shift register) would have different timing. | Added explicit statement in Section 4.5: "This timing assumes the recommended circular buffer SRAM implementation (Section 5.1) with registered outputs. A shift-register-based FIFO would have different timing characteristics but is not recommended due to checkpoint incompatibility." |
| FL-DS-9 | Medium | FIFO microarchitecture not specified. The spec describes per-class queues as "simple FIFO" but does not specify whether to use circular buffer SRAM, shift register, or other structure. | **Yes** — The checkpoint mechanism assumes a circular buffer with head/tail/count, but the baseline FIFO implementation was not constrained. In gem5, `std::queue<PhysRegIdPtr>` at [free_list.hh:76](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L76) is a software abstraction with no hardware implementation guidance. | Added "Recommended FIFO microarchitecture — circular buffer SRAM with head/tail/count pointers" paragraph in Section 5.1, specifying the recommended implementation and noting that alternatives would have different checkpoint/timing characteristics. |
| FL-DS-10 | Medium | Multi-ported FIFO design guidance missing. Spec mentions port counts but does not discuss replication vs. banking vs. time-multiplexing tradeoffs. | **Yes** — Section 5.5.2 mentions per-class banking with multi-pump SRAM but does not enumerate the design options or their tradeoffs. This is a non-trivial hardware design problem that implementers must solve. | Added "Multi-ported FIFO design guidance" paragraph in Section 5.1 with four design options (per-class banking, multi-pump SRAM, port replication, serialization with reduced ports) and their tradeoffs. Recommended approach: per-class banking with multi-pump SRAM. |
| FL-DS-11 | Low | FIP buffer microarchitecture unspecified. The spec defines the FIP buffer interface but does not specify the internal structure. | **Yes** — Section 5.2 defines the FIP buffer as a FIFO but does not recommend a specific implementation. The drain behavior (pop from head) implies a FIFO structure, but the implementation was left open. | Added "Recommended FIP buffer microarchitecture — circular buffer SRAM with head/tail pointers" paragraph in Section 5.2, specifying the recommended implementation with an `entries[tid]` counter for simplified superseding-squash clearing and drain-cadence checking. |
| GLM-Design1 | Info | FIFO ordering vs. free-set tradeoff not explored. A free-set (unordered pool) could reduce port pressure and simplify some aspects, but the spec does not discuss this. | **Yes** — The spec preserves FIFO ordering (constraint 9) matching gem5's `std::queue`, but does not discuss whether FIFO ordering is necessary for correctness or merely for determinism. A free-set would change the checkpoint mechanism from head/tail/count to a bitmask. | Added "Design note — FIFO ordering vs. free-set tradeoff" paragraph in Section 5.1, explaining the tradeoff: FIFO provides fairness and checkpoint efficiency (~28 bits per slot), while free-set reduces port pressure but requires `NumPhysRegs[c]`-bit checkpoints. FIFO is recommended; free-set is viable only without checkpoint-based recovery. |
| GLM-Design2 | Info | Power-on initialization sequence dependency not explicit. The FreeList must be initialized before the rename map, but this ordering was not documented. | **Yes** — Section 2.8.1 describes the initialization process but does not explicitly state the ordering dependency. In gem5, the ordering is implicit in the constructor chain: `UnifiedFreeList` constructor calls `regFile->initFreeList(this)` at [free_list.cc:49](file:///home/cp/gem5/src/cpu/o3/free_list.cc#L49) before `UnifiedRenameMap::init()` calls `getReg()`. | Added "Initialization ordering dependency" paragraph in Section 2.8.1 documenting the FreeList-before-RenameMap ordering requirement with C++ source reference. |
| FL-DS-3 | Medium | `fl_alloc_count[]` missing from top-level spec interface tables. | **Valid — top-level spec gap** | No block spec change needed. Already noted in block spec §3.1.3 and §9.7 (GLM #3). This is a top-level spec issue. |
| FL-DS-4 | Medium | Top-level spec Section 3.3.14 title "Commit ↔ FreeList" is misleading. | **Valid — top-level spec issue** | No block spec change needed. Already noted in block spec §3.3.1. |
| FL-DS-5 | Medium | `fl_ckpt_*` signals missing from top-level spec interface tables. | **Valid — top-level spec gap** | No block spec change needed. Already noted in block spec §3.6. |
| FL-DS-6 | Low | `FreeInProgressBufDepth` typical value discrepancy between top-level spec (`ROBSize × 2`) and block spec (`ROBSize × MaxDestRegs`). | **Valid — top-level spec discrepancy** | No block spec change needed. Already noted in block spec §6. |
| FL-REV-3 | High | RenameMap spec checkpoint saves only head pointer (correctness bug). | **Valid — cross-spec bug** | No block spec change needed. Already noted in block spec §7.7 as **[CRITICAL]**. |
| GLM-Design3 | Info | Per-class FIFO depth variability — uniform depth adds unnecessary area for small classes (e.g., CCRegClass). | **Not addressed** — Per-class depth optimization is a minor area optimization that would complicate the parameter table and SRAM configuration without functional benefit. The current uniform oversizing approach is simpler and the area overhead for small classes is negligible. | No change. The uniform `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` depth per class is recommended for implementation simplicity. |
| GLM-Design4 | Info | FIP buffer as count-based rather than entry-based — store only a count per class and replay the squash walk during drain. | **Not addressed** — This is a significant architectural change that would increase drain latency (requiring ROB replay) and add control complexity. The current entry-based approach is simpler and provides bounded drain latency. A full analysis is out of scope for the block spec. | No change. The entry-based FIP buffer is the recommended approach. |

### 9.11 Eighth-Round Review Issues (DS, GLM, Kimi)

| Issue ID | Severity | Description | Validated | Change Made |
|----------|----------|-------------|-----------|-------------|
| FL-BLK-1 | MEDIUM | Bypass critical path timing impact not analyzed. The combinational bypass adds a population count and mux to the allocation critical path, but the spec does not quantify the timing impact. | **Yes** — The bypass implementation sketch in Section 4.2 describes the mux and `pending_free_count` computation but does not analyze the combinational delay added to the allocation critical path. The `pending_free_count` computation requires a population count over `MaxWidth × MaxDestRegs` entries per class, which is a non-trivial combinational logic depth. | Added "Bypass critical path impact" paragraph in Section 4.2 estimating the bypass overhead at ~100–200 ps (mux ~50 ps + popcount ~50–100 ps for 32 inputs), noting it may be on the critical path for >1.5 GHz designs, and suggesting parallel prefix tree or pipelining as mitigation. |
| FL-BLK-2 | MEDIUM | FIP drain completion not signaled. The spec states drain is fire-and-forget with no completion handshake, but Commit needs to know when drain is complete for pipeline recovery coordination. | **Yes** — In gem5, `checkSignalsAndUpdate()` at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377) drains all entries in a single pass and clears the buffer, so completion is immediate. In hardware, drain is multi-cycle and Commit needs to detect when all squashed registers have been returned to the FreeList. | Added "Drain completion detection" paragraph in Section 4.7.2 noting that Commit can detect completion by monitoring `freeingInProgress[tid].empty()` (equivalently `entries[tid] == 0`), and that an explicit `fip_drain_done[tid]` signal may be generated from this condition. |
| FL-BLK-3 | LOW | Checkpoint slot ID width formula uses `log2(NumCheckpoints)` instead of `ceil(log2(NumCheckpoints))`, which is incorrect for non-power-of-2 values of `NumCheckpoints`. | **Yes** — The formula `log2(NumCheckpoints)` does not produce an integer width when `NumCheckpoints` is not a power of 2 (e.g., `NumCheckpoints = 10` requires 4 bits, but `log2(10) ≈ 3.32`). The correct formula is `ceil(log2(NumCheckpoints))`. | Changed all occurrences of `log2(NumCheckpoints)` to `ceil(log2(NumCheckpoints))` in Sections 2.11.5 and 3.6. |
| FL-BLK-4 | LOW | SMT FIFO ordering non-determinism not documented. In hardware, FIFO ordering across threads is non-deterministic (freeing order depends on interleaved commit timing), which deviates from gem5's deterministic sequential model. | **Yes** — In gem5, `addReg()` calls within a `tick()` are processed in a fixed sequential order, making FIFO ordering deterministic. In hardware with SMT, the interleaving of commits from different threads is non-deterministic, so the specific physical registers each thread receives from the shared FIFO pool are also non-deterministic. This does not affect correctness but affects deterministic replay. | Added item 6 in Section 2.9: "FIFO ordering non-determinism across threads" documenting the deviation from gem5's deterministic model and noting that it is an inherent property of SMT hardware. |
| FL-BLK-5 | LOW | Superseding squash Phase 3: FIP clearing vs. checkpoint restore ordering not explicitly specified. The spec describes both operations but does not state which occurs first. | **Yes** — Section 2.5 Phase 3 superseding squash step 2 (FIP buffer clearing) and step 3 (checkpoint restore) are listed sequentially but the timing interaction is not fully specified. The FIP buffer clearing is combinational while checkpoint restore takes 1 cycle. The ordering matters for implementation clarity. | Added "Ordering requirement" note in Section 2.5 Phase 3 step 3 specifying that FIP buffer clearing (step 2) occurs before checkpoint restore (step 3), with rationale. |
| FL-BLK-6 | LOW | Reset sequence duration not estimated. The spec describes the reset process but does not estimate how long it takes or note that the pipeline must remain stalled. | **Yes** — The spec describes the counter-driven sequential load but does not provide a duration estimate. In gem5, initialization is instantaneous (constructor chain). Hardware requires a multi-cycle reset that stalls the pipeline. | Added "Reset sequence duration" note in Section 2.8.1 estimating the duration as `max_c(NumPhysRegs[c])` cycles with one write port per class, and noting that the pipeline must remain stalled until completion. |
| FL-BLK-7 | LOW | FIP buffer occupancy during Phase 2 not explicitly noted. During Phase 2, no drain occurs, so the buffer must hold the entire squash walk output before any drain begins. | **Yes** — The spec documents the FIP buffer depth and overflow handling but does not explicitly note that during Phase 2 the buffer occupancy grows linearly with no drain, making the peak occupancy equal to the total squash walk output. This is important for understanding why the buffer must be sized at `ROBSize × MaxDestRegs`. | Added "FIP buffer occupancy during Phase 2" paragraph in Section 5.2 documenting that the buffer receives entries at `SquashWidth × MaxDestRegs` per cycle with no drain during Phase 2, and that the peak occupancy equals the total squash walk output. |
| FL-BLK-8 | LOW | Per-class FIFO depth oversizing for small classes not quantified. The uniform depth formula adds proportionally larger overhead for small classes (e.g., CCRegClass). | **Yes** — The uniform depth `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` applies to all classes, but for small classes like `CCRegClass` with `NumPhysCCRegs = 16` and `MaxPushesBetweenCheckpoints = 64`, the buffer is oversized by 400%. The absolute area cost is modest but the proportional overhead is significant. | Added "Per-class depth oversizing for small classes" paragraph in Section 5.1 quantifying the area overhead for small classes and noting that per-class depth optimization is a valid area-saving alternative but the uniform approach is recommended for simplicity. |
| GLM-Design5 | Info | Superseding squash + checkpoint restore timing interaction not fully specified — the combined scenario of a superseding squash during Phase 3 while checkpoint restore is in progress. | **Already addressed** — Section 2.5 (Superseding Squash Behavior, "When the prior squash is in Phase 3") specifies that checkpoint restore is performed from the new squash point, the FIP buffer is cleared, and a new ROB walk begins. The timing interaction is implicit: checkpoint restore (1 cycle for FreeList) completes before the new ROB walk begins, since the walk cannot start until the rename map is restored. | No change needed. The existing specification covers this scenario. |
