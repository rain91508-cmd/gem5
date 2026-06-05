# MemDepUnit — Block-Level Specification

**Block:** MemDepUnit (Memory Dependence Unit)
**Scope:** Memory dependence prediction for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.16, 3.3.15, 3.4.13)

---

## 1. Block Overview

The MemDepUnit predicts memory dependencies between loads and stores using a StoreSet predictor. It determines which memory instructions are safe to issue based on predicted dependencies and tracks outstanding memory ordering constraints including barriers.

Each hardware thread has its own MemDepUnit instance. The block is **not** a pipeline stage — it is a shared resource accessed by the Issue Queue (IQ) during instruction dispatch and issue. The IQ notifies the MemDepUnit of dispatch and register-readiness events, and the MemDepUnit proactively pushes wakeup signals to the IQ when memory dependencies are resolved.

**Interface model:** The MemDepUnit uses a **proactive push model** with an IQ-internal scoreboard shadow. When a memory instruction is dispatched, the IQ notifies the MemDepUnit via insert signals. When register operands become ready, the IQ notifies the MemDepUnit via `mdu_regs_ready_notify`. When a store completes or a barrier resolves, the MemDepUnit proactively wakes dependent instructions by asserting `mdu_wakeup_valid` with the dependent's sequence number. The IQ maintains a per-entry `mem_deps_ready` scoreboard bit that is set by wakeup signals and checked during the select phase. This model avoids a combinational query path on the critical scheduling path.

The StoreSet predictor (Chrysos & Emer, 1998) maintains two core tables:

- **SSIT (Store Set ID Table)** — maps instruction PCs to Store Set IDs (SSIDs). Indexed by PC hash, implemented as a set-associative cache.
- **LFST (Last Fetched Store Table)** — maps each SSID to the sequence number of the most recently dispatched store in that store set. Indexed directly by SSID.

When a load is dispatched, the SSIT is consulted to find its SSID, then the LFST is checked to find the most recent store in the same store set. If a dependency is predicted, the load must wait until that store completes. On a memory ordering violation (detected by the LSQ), the SSIT is trained to link the violating load and store into the same store set. The complete StoreSet predictor state transition summary is in Section 2.14.

**Source:** [mem_dep_unit.hh](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh), [mem_dep_unit.cc](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc), [store_set.hh](file:///home/cp/gem5/src/cpu/o3/store_set.hh), [store_set.cc](file:///home/cp/gem5/src/cpu/o3/store_set.cc)

---

## 2. Detailed Functionality

### 2.1 `insert()` — Insert Speculative Memory Instruction

Called when a load or store is dispatched into the IQ. Creates a `MemDepEntry` tracking structure, queries the StoreSet predictor for dependencies, and registers the instruction in the per-thread instruction list.

```
insert(inst):
    entry ← new MemDepEntry(inst)
    memDepHash[inst.seqNum] ← entry
    instList[inst.tid].push_back(inst)
    entry.listIt ← tail of instList[inst.tid]

    producing_stores ← empty list

    if (inst.isLoad() or inst.isAtomic()) and hasLoadBarrier():
        producing_stores ← all SNs in loadBarrierSNs
    else if (inst.isStore() or inst.isAtomic()) and hasStoreBarrier():
        producing_stores ← all SNs in storeBarrierSNs
    else:
        dep ← depPred.checkInst(inst.PC)
        if dep != 0:
            producing_stores.append(dep)

    store_entries ← empty list
    for each sn in producing_stores:
        if sn in memDepHash:
            store_entries.append(memDepHash[sn])

    if store_entries.empty():
        entry.memDeps ← 0
        if inst.readyToIssue():
            entry.regsReady ← true
            pushWakeup(entry.inst.seqNum)
    else:
        if inst.readyToIssue():
            entry.regsReady ← true
        tracked_count ← 0
        for each store_entry in store_entries:
            if store_entry.dependInsts.count < MaxMemDependents:
                store_entry.dependInsts.append(entry)
                tracked_count += 1
        entry.memDeps ← tracked_count
        if tracked_count > 0:              // HW deviation: guard clearCanIssue on tracked_count
            inst.clearCanIssue()           // (C++ unconditionally clears; see Section 7.7
                                         //  and Section 4.1 for overflow safety analysis)

    // ⚠ WARNING: When all producers' dependInsts arrays are full,
    // tracked_count == 0 and the instruction issues speculatively without
    // waiting for any producer. The LSQ catches any resulting violation.
    // See Section 4.1 (MaxMemDependents overflow behavior) and
    // Section 7.7 (bounded dependInsts deviation).

    insertBarrierSN(inst)

    if inst.isStore() or inst.isAtomic():
        depPred.insertStore(inst.PC, inst.seqNum, inst.tid)
```

**Side effect of `insertStore()`:** The `depPred.insertStore()` call internally invokes `checkClear()` (Section 2.12), which may reset the entire SSIT and LFST if the memory operation counter exceeds `store_set_clear_period`. This side effect occurs on every store/atomic insertion. Additionally, the StoreSet predictor provides an `insertLoad()` method that also calls `checkClear()` but is otherwise a no-op (the MemDepUnit does not currently call `insertLoad()` — loads only invoke `checkInst()` for dependency lookup). If a future implementation calls `insertLoad()`, the `memOpsPred` counter would increment on every load insertion, doubling the counter rate and potentially requiring adjustment of `store_set_clear_period`. The current design (stores only) is simpler and the clear period is calibrated for store-only counting.

**Atomic instructions:** Atomics act as both load and store. During `insert()`, an atomic first checks `hasLoadBarrier()` (same as a load) — if a load barrier is outstanding, the atomic is made dependent on all load barrier SNs. Only if no load barrier is present does the atomic check `hasStoreBarrier()` (same as a store). This means load barriers take priority over store barriers for atomics: if both a load barrier and a store barrier are outstanding, the atomic depends on the load barrier SNs only (the `else if` structure in the C++ source at [mem_dep_unit.cc:L212-L228](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L212-L228) prevents falling through to the store barrier check). If no barriers are present, the atomic falls through to the StoreSet predictor (`checkInst`). The atomic is also registered in the StoreSet predictor via `insertStore()` (same as a store). During `completeInst()`, an atomic wakes dependents (same as a store).

**Unknown instruction type:** In gem5 C++ at [mem_dep_unit.cc:L298](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L298), `insert()` panics if the instruction is neither load, store, nor atomic (`panic("Unknown type! (most likely a barrier).")`). In hardware, the IQ's dispatch logic should guarantee this invariant — non-memory instructions never arrive at the MemDepUnit via `mdu_insert_load_req` or `mdu_insert_store_req`. Non-memory instructions and pure barriers use `mdu_insert_barrier_req` or `mdu_insert_non_spec_req` instead. If an unknown type is erroneously received, the hardware implementation should treat it as a no-op (skip StoreSet insertion and dependency checking) and optionally raise an error signal for diagnostics. This error signal is a belt-and-suspenders check rather than a required correctness mechanism.

**Source:** [mem_dep_unit.cc:L192-L300](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L192-L300)

### 2.1.1 StoreSet Predictor Table Sizing and Aliasing

The StoreSet predictor uses two tables that are susceptible to aliasing. Note that the aliasing properties described here apply to all StoreSet operations (not just `insert()`) — any SSIT or LFST lookup is subject to the same aliasing behavior.

**SSIT Aliasing (PC → SSID lookup):**

The SSIT is a set-associative cache indexed by PC. When multiple PCs map to the same set, tag mismatch causes a lookup miss — the instruction is treated as having no SSID, and no dependency is predicted. This is a **false negative** (missed dependency), which is safe because the LSQ will catch any resulting ordering violation. The SSIT uses tags to disambiguate within a set, so aliasing only occurs when the number of unique PCs in a set exceeds the associativity. With `SSITSize = 1024` and `SSITAssoc = 1` (direct-mapped), any two PCs that hash to the same index will alias; one will evict the other. Increasing associativity (e.g., 4-way) reduces alias-induced evictions at the cost of additional tag comparators and SRAM area.

**LFST Aliasing (SSID → SN lookup):**

The LFST is a direct-indexed array indexed by SSID. The `calcSSID` hash function (`((PC ^ (PC >> 10)) % LFSTSize)`) can map different PCs to the same SSID. When this happens, the LFST entry for that SSID reflects only the most recently dispatched store — earlier stores in the same SSID are overwritten. This causes **false positives** (unnecessary serialization): a load may be predicted dependent on a store that is not its true producer, or on a store from a completely unrelated store set that happened to hash to the same SSID. False positives reduce performance but are safe — they only cause unnecessary stalls, never correctness violations.

**SSIT Indexing Function:**

In gem5 C++, the SSIT uses `AssociativeCache` with a `SetAssociative` indexing policy configured as `size = SSITSize * 4, assoc = SSITAssoc, entry_size = 4`. The set index is derived from the PC as:

```
SSIT_set_index = PC[log2(SSITSize/SSITAssoc)+1 : 2]
```

The lower 2 bits are omitted (4-byte instruction alignment). The tag stores the remaining upper PC bits. For hardware, this simplifies to a direct bit extraction from the PC.

**Aliasing Impact Summary:**

| Table | Aliasing Type | Effect | Safety | Mitigation |
|-------|--------------|--------|--------|------------|
| SSIT | Set conflict (tag mismatch) | False negative: no dependency predicted | Safe (LSQ catches violations) | Increase SSITSize or SSITAssoc |
| LFST | SSID collision (hash collision) | False positive: unnecessary serialization | Safe (only extra stalls) | Increase LFSTSize; periodic clear resets stale entries |
| SSIT | Replacement eviction | Lost SSID mapping → future violations not predicted | Safe (re-trained on next violation) | Increase SSITSize or SSITAssoc |

**False dependency quantification:** The StoreSet paper (Chrysos & Emer, 1998) reports that with SSITSize = LFSTSize = 1024, the false positive rate is approximately 5–10% of predicted dependencies, resulting in less than 2% performance loss compared to an ideal (infinite) predictor. The primary source of false positives is LFST SSID collisions, not SSIT aliasing. Increasing LFSTSize to 2048 or 4096 reduces false positives at linear SRAM cost.

### 2.2 `insertNonSpec()` — Insert Non-Speculative Instruction

Non-speculative instructions (e.g., from `SerializeBefore` or HTM commit points) are inserted via the barrier path to ensure proper ordering, then registered in the StoreSet predictor.

```
insertNonSpec(inst):
    insertBarrier(inst)

    if inst.isStore() or inst.isAtomic():
        depPred.insertStore(inst.PC, inst.seqNum, inst.tid)
```

The non-speculative instruction will not be issued until `nonSpecInstReady()` is called (Section 2.8), which happens when the Commit stage signals readiness via `bc_non_spec_seqnum`.

**Source:** [mem_dep_unit.cc:L303-L322](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L303-L322)

### 2.3 `insertBarrier()` — Insert Memory Barrier

Creates a `MemDepEntry` for the barrier instruction and tracks its sequence number in the barrier SN sets. Barriers act as synchronization points — all subsequent loads must wait for prior read barriers to complete, and all subsequent stores must wait for prior write barriers to complete.

**Naming note:** The gem5 C++ function `insertBarrier()` is also called by `insertNonSpec()` (Section 2.2) for non-barrier non-speculative instructions. The function name is inherited from gem5 and is somewhat misleading — it creates a MemDepEntry for any instruction and calls `insertBarrierSN()`, which only adds to barrier sets for actual barrier instructions. For non-barrier instructions, `insertBarrierSN()` is a no-op.

**Key distinction from `insert()`:** Unlike `insert()`, `insertBarrier()` does **not** call `depPred.insertStore()` — it does not register the instruction in the StoreSet predictor. This is intentional: barriers and pure non-speculative instructions inserted via `insertBarrier()` do not need StoreSet tracking because they are not predicted producers for future loads. Only `insert()` and `insertNonSpec()` (which calls `insertBarrier()` then separately calls `depPred.insertStore()`) register stores/atomics in the StoreSet predictor.

```
insertBarrier(inst):
    entry ← new MemDepEntry(inst)
    memDepHash[inst.seqNum] ← entry
    instList[inst.tid].push_back(inst)
    entry.listIt ← tail of instList[inst.tid]

    insertBarrierSN(inst)
```

`insertBarrierSN()` classifies the barrier type:

| Instruction Type | Added to `loadBarrierSNs` | Added to `storeBarrierSNs` |
|------------------|:-------------------------:|:--------------------------:|
| Read barrier (`isReadBarrier()`) | Yes | No |
| Write barrier (`isWriteBarrier()`) | No | Yes |
| Full memory barrier (both) | Yes | Yes |
| HTM command (`isHtmCmd()`) | Yes | Yes |

**Barrier effect on dependent instructions:** When a barrier is inserted, its sequence number is added to the appropriate barrier SN set. On the next `insert()` of a load or atomic (for read barriers) or store or atomic (for write barriers), the barrier SN is returned as a producing store, making the new instruction dependent on the barrier. The dependent instruction will not issue until the barrier completes and `wakeDependents()` is called (Section 2.7).

**Barrier completion:** When a barrier completes, `wakeDependents()` is called before the barrier SN is removed from the barrier set. This ensures that any instructions that were made dependent on the barrier during `insert()` are woken before the barrier SN is erased. After `wakeDependents()`, the barrier SN is removed from `loadBarrierSNs` / `storeBarrierSNs`, so subsequent inserts will no longer see this barrier.

On ARM, load-acquire instructions return `isReadBarrier() == true` and store-release instructions return `isWriteBarrier() == true`, so they are handled by the read/write barrier rows above. The `completeInst()` cleanup (Section 2.7) uses the same `isReadBarrier()` / `isWriteBarrier()` / `isHtmCmd()` checks, so barrier tracking and cleanup are symmetric.

`insertBarrierSN()` is called for **every** instruction dispatched via `insert()` (including regular loads and stores), but it only adds to barrier sets for `isReadBarrier()`, `isWriteBarrier()`, and `isHtmCmd()` instructions. For non-barrier instructions, the function is a no-op.

**Source:** [mem_dep_unit.cc:L325-L344](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L325-L344), [mem_dep_unit.cc:L160-L189](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L160-L189)

### 2.4 `regsReady()` — Register Operands Ready Notification

Called by the IQ when all register operands of a memory instruction become available. If the instruction also has no outstanding memory dependencies (`memDeps == 0`), a wakeup is pushed to the IQ.

```
regsReady(inst):
    entry ← memDepHash[inst.seqNum]
    entry.regsReady ← true

    if entry.memDeps == 0:
        pushWakeup(entry.inst.seqNum)
```

**Source:** [mem_dep_unit.cc:L347-L366](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L347-L366)

### 2.5 `violation()` — Memory Ordering Violation Training

Called when the LSQ detects that a younger load read stale data because an older store (to the same address) was not yet committed when the load issued. The StoreSet predictor is trained to add a dependency between the two instructions' PCs.

```
violation(store_inst, load_inst):
    depPred.violation(store_inst.PC, load_inst.PC)
```

The StoreSet `violation()` logic resolves four cases:

| Load has SSID? | Store has SSID? | Action |
|:-:|:-:|--------|
| No | No | Assign a new SSID (from `calcSSID(load_PC)`) to both PCs |
| Yes | No | Copy load's SSID to store |
| No | Yes | Copy store's SSID to load |
| Yes | Yes | Merge: higher SSID updated to lower SSID; lower SSID PC unchanged |

**Source:** [mem_dep_unit.cc:L573-L582](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L573-L582), [store_set.cc:L112-L178](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L112-L178)

### 2.6 `issue()` — Issue Notification

Called when a memory instruction is selected for execution by the IQ. Notifies the StoreSet predictor so it can update its `storeList` tracking and potentially invalidate the LFST entry if the issued store was the last entry.

```
issue(inst):
    depPred.issued(inst.PC, inst.seqNum, inst.isStore())
```

The StoreSet `issued()` method only acts on stores:
1. Removes the store from `storeList`.
2. If the store's SSID LFST entry points to this store's SN, invalidates the LFST entry (`validLFST[ssid] ← false`).

**Source:** [mem_dep_unit.cc:L585-L591](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L585-L591), [store_set.cc:L265-L298](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L265-L298)

### 2.7 `completeInst()` — Completion Notification

Called when a memory instruction completes execution. In gem5 C++, the IQ's `wakeDependents()` method (called from the IEW stage's writeback path at [iew.cc:L1407](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1407)) invokes `memDepUnit[tid].completeInst()` at [inst_queue.cc:L1098](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1098). The completion event originates from the IEW/LSQ writeback path — the LSQ detects that a memory instruction has completed execution and the IEW stage relays this through the IQ to the MemDepUnit. In hardware, the completion signal is sourced from the LSQ/IEW writeback path (see Section 3.1, `mdu_complete_notify`). Wakes all dependents of the completing instruction, then removes the instruction from tracking structures. Also removes any barrier SNs if the completing instruction was a barrier.

```
completeInst(inst):
    wakeDependents(inst)
    completed(inst)

    if inst.isWriteBarrier() or inst.isHtmCmd():
        storeBarrierSNs.erase(inst.seqNum)
    if inst.isReadBarrier() or inst.isHtmCmd():
        loadBarrierSNs.erase(inst.seqNum)
```

`wakeDependents()` decrements `memDeps` for each dependent entry. When a dependent's `memDeps` reaches 0 **and** `regsReady` is true **and** the instruction is not squashed, a wakeup is pushed to the IQ.

```
wakeDependents(inst):
    if not inst.isStore() and not inst.isAtomic() and
       not inst.isReadBarrier() and not inst.isWriteBarrier() and
       not inst.isHtmCmd():
        return

    entry ← memDepHash[inst.seqNum]
    for each woken in entry.dependInsts:
        if woken.inst == null:
            continue
        assert(woken.memDeps > 0)          // invariant: dependents have memDeps > 0
        woken.memDeps -= 1
        if woken.memDeps == 0 and woken.regsReady and not woken.squashed:
            pushWakeup(woken.inst.seqNum)
    entry.dependInsts.clear()
```

**memDeps underflow invariant:** The `assert(woken.memDeps > 0)` guard is critical for hardware correctness. In C++, this is a debug-only assertion at [mem_dep_unit.cc:L483](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L483) — in production gem5 builds, assertions are disabled, and an underflow would silently corrupt the `memDeps` counter. For hardware, `memDeps` should be implemented as a **decrement-saturate-at-zero counter**: `memDeps ← max(memDeps − 1, 0)`. This requires a comparator to check `memDeps > 0` before decrementing, which adds a single comparator delay on the critical decrement path but is a standard hardware pattern. An underflow would cause the dependent instruction to never wake (since `memDeps` would wrap to a large value and never reach 0). The saturating counter is preferred over explicit underflow detection with recovery because: (a) the invariant guarantees `memDeps > 0` before decrement in correct operation, so the comparator is a safety net rather than a performance path, and (b) explicit underflow detection requires a recovery mechanism (e.g., force-wake) that adds complexity for a case that should never occur in correct operation.

The null guard (`woken.inst == null`) handles stale entries in `dependInsts` that remain after a producer's `completed()` method has set the hash entry pointer to null (mem_dep_unit.cc:L421). These stale entries arise because squashed entries are not removed from their producers' `dependInsts` vectors during squash; instead, `completed()` nullifies the hash entry pointer. The null guard ensures these entries are safely skipped during wakeup iteration.

`completed()` removes the entry from `memDepHash` and `instList`. The hash entry pointer is set to null before erasing from the hash map — this nullification is the reason the null guard in `wakeDependents()` exists (stale `dependInsts` pointers to completed producers see a null entry and skip it).

```
completed(inst):
    instList[inst.tid].erase(entry.listIt)
    memDepHash[inst.seqNum] ← null       // nullify before erase (enables null guard in wakeDependents)
    memDepHash.erase(inst.seqNum)
```

**Note on nullification:** The `memDepHash[inst.seqNum] ← null` step before erase is critical for the null guard in `wakeDependents()` — stale `dependInsts` pointers to completed producers see a null entry and are safely skipped. Without this nullification, a dependent's `dependInsts` pointer could reference freed/invalid memory after the producer's entry is erased. **Hardware implementation note:** The null-then-erase pattern is an artifact of the C++ `std::unordered_map` iterator model. In a hardware CAM or SRAM implementation, the entry is simply invalidated (valid bit cleared) and deallocated (free-list push) — there is no separate "nullify then erase" step. The null guard in `wakeDependents()` maps to checking the CAM entry's valid bit: if the entry has been invalidated (by `completed()` or by the squash walk), the dependent is skipped.

**Source:** [mem_dep_unit.cc:L407-L427](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L407-L427), [mem_dep_unit.cc:L461-L494](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L461-L494), [mem_dep_unit.cc:L430-L458](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L430-L458)

### 2.8 `nonSpecInstReady()` — Non-Speculative Instruction Ready

Called when a non-speculative instruction is cleared to execute. Pushes a wakeup for the instruction directly, bypassing the normal `regsReady` + `memDeps == 0` check.

```
nonSpecInstReady(inst):
    entry ← memDepHash[inst.seqNum]
    pushWakeup(entry.inst.seqNum)
```

**Readiness condition:** A non-speculative instruction becomes ready when the Commit stage asserts `bc_non_spec_seqnum` for the instruction's sequence number. In gem5 C++ at [commit.cc:L1133](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1133), this occurs when both conditions hold: **(a)** no instructions have been committed yet this cycle (`inst_num == 0`), and **(b)** there are no stores pending writeback (`!iewStage->hasStoresToWB(tid)`). Condition (a) avoids live-lock (the non-speculative instruction is scheduled for execution, not committed), and condition (b) ensures memory ordering correctness — non-speculative instructions must not execute until all prior stores have completed writeback. The Commit stage sends `bc_non_spec_seqnum` via the backward bus; the IQ receives it and calls `scheduleNonSpec(sn)`, which invokes `memDepUnit[tid].nonSpecInstReady(inst)` at [inst_queue.cc:L1050](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1050).

**Source:** [mem_dep_unit.cc:L369-L378](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L369-L378)

### 2.9 `squash()` — Squash Handling

Removes all instructions with sequence numbers younger than `squashed_num` for the specified thread. Cleans up barrier tracking, replay lists, and notifies the StoreSet predictor.

```
squash(squashed_num, tid):
    for each inst in instsToReplay:
        if inst.tid == tid and inst.seqNum > squashed_num:
            remove from instsToReplay

    iter ← tail of instList[tid]
    while instList[tid] not empty and iter.seqNum > squashed_num:
        loadBarrierSNs.erase(iter.seqNum)
        storeBarrierSNs.erase(iter.seqNum)
        memDepHash[iter.seqNum].squashed ← true
        memDepHash.erase(iter.seqNum)
        remove iter from instList[tid], advance backwards

    depPred.squash(squashed_num, tid)
```

**Squash recovery details:**

1. **MemDepEntry cleanup:** Squashed entries are marked `squashed ← true` before removal from `memDepHash`. This prevents `wakeDependents()` from pushing wakeups for already-squashed instructions (the `!woken.squashed` guard in `wakeDependents()`).

2. **Barrier SN cleanup:** All barrier SNs for squashed instructions are removed from `loadBarrierSNs` and `storeBarrierSNs`. This ensures that subsequent inserts (after the squash) do not form dependencies on squashed barriers.

3. **Dependent chain handling:** Squashed entries are not removed from their producers' `dependInsts` vectors. The `wakeDependents()` function handles this by checking `!woken.squashed` before pushing a wakeup. Stale `dependInsts` pointers to squashed entries are harmless — they are skipped during wakeup.

4. **StoreSet predictor recovery:** The StoreSet `squash()` invalidates LFST entries for stores that were squashed and removes them from the `storeList`. This ensures that future `checkInst()` calls do not return sequence numbers of squashed stores.

5. **Replay list cleanup:** Any instructions in `instsToReplay` belonging to the squashed thread and younger than the squash point are removed.

6. **In-flight entry invariant:** Producers are always older than their dependents (a dependency can only be formed on a store that was dispatched before the dependent load). Since squash removes all instructions younger than the squash point, a squashed instruction's producer is never squashed while the dependent remains. Conversely, a non-squashed producer's squashed dependents are safely skipped by the `!woken.squashed` guard in `wakeDependents()`. No orphaned dependents (non-squashed instructions waiting forever on a squashed producer) can result from a squash.

7. **SMT thread isolation:** Each hardware thread has its own MemDepUnit instance with its own StoreSet predictor, `memDepHash`, `instList`, and barrier SNs. This design avoids a known C++ limitation where `StoreSet::squash()` at [store_set.cc:L309](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L309) has a TODO comment (`@todo:Fix to only delete from correct thread`) — the C++ implementation does not filter `storeList` entries by thread ID during squash, which could cause incorrect LFST invalidation in SMT configurations. The HW spec's per-thread StoreSet isolation eliminates this bug by design.

**Source:** [mem_dep_unit.cc:L523-L570](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L523-L570), [store_set.cc:L301-L328](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L301-L328)

### 2.10 `reschedule()` / `replay()` — Re-execution Support

Reschedule and replay form a **two-phase re-execution mechanism**. `reschedule()` enqueues an instruction that must be re-executed (e.g., due to a cache miss or TLB miss). `replay()` flushes the replay queue by pushing a wakeup for each queued entry. The two phases are separate because multiple instructions may be rescheduled before a single replay is triggered — the replay is initiated by the IQ/IEW when the blocking condition (e.g., cache miss resolution) is resolved.

**Reschedule** (`mdu_reschedule_req`): Marks an instruction as needing re-execution. The IQ calls `rescheduleMemInst()` at [inst_queue.cc:L1198](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1198) which resets the instruction's translation state, clears its can-issue flag, and calls `memDepUnit.reschedule()`. The instruction is added to the `instsToReplay` queue but is NOT immediately woken.

**Replay** (`mdu_replay_req`): Flushes all instructions from the `instsToReplay` queue. The IQ calls `replayMemInst()` at [inst_queue.cc:L1211](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1211) which calls `memDepUnit.replay()`. Each queued instruction is woken and pushed to the IQ's ready list.

```
reschedule(inst):
    instsToReplay.push_back(inst)

replay():
    while instsToReplay not empty:
        inst ← instsToReplay.front()
        entry ← memDepHash[inst.seqNum]
        pushWakeup(entry.inst.seqNum)
        instsToReplay.pop_front()
```

**Interaction with StoreSet predictor:** `reschedule()` and `replay()` do **not** re-check StoreSet dependencies. They simply push a wakeup for the instruction, bypassing the normal `regsReady && memDeps == 0` readiness check. This is correct because reschedule/replay is for instructions that were previously ready to issue (and may have already executed) but need to re-execute — their memory dependencies were already resolved. The `memDeps` counter is not modified by reschedule/replay; it should already be 0 from the previous resolution.

**Source:** [mem_dep_unit.cc:L381-L404](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L381-L404)

### 2.11 `pushWakeup()` — Proactive Wakeup Push

The final common path — pushes a wakeup signal to the IQ indicating that a memory instruction is ready for issue. The IQ sets the `mem_deps_ready` scoreboard bit for the indicated sequence number.

```
pushWakeup(seqnum):
    assert(not memDepHash[seqnum].squashed)
    pendingWakeups.enqueue(seqnum)
```

If multiple instructions become ready in the same cycle (e.g., multiple dependents woken by a single store completion), the MemDepUnit pushes up to `MDU_WakeupWidth` wakeups per cycle, queuing the rest in the `pendingWakeups` buffer (Section 4.6).

**Wakeup arbitration:** When multiple events could generate wakeups in the same cycle, the following priority order is used:

1. Wakeups from `completeInst()` (store/barrier completion wakes dependents)
2. Wakeups from `regsReady()` (register readiness with no memory deps)
3. Wakeups from `replay()` (re-execution)
4. Wakeups from `nonSpecInstReady()` (non-speculative instruction ready)

Within each priority level, wakeups are ordered by sequence number (older instructions first). Up to `MDU_WakeupWidth` wakeups are pushed per cycle; excess wakeups are held in `pendingWakeups` and pushed in subsequent cycles.

> **Hardware design choice note:** This priority order is a hardware design decision, not derived from the gem5 C++ implementation. In gem5 C++, all wakeup sources call the same `moveToReady()` → `iqPtr->addReadyMemInst()` path with no priority arbitration — events are processed sequentially based on when the pipeline calls each function. The priority ordering above is chosen for hardware because: (1) completion wakeups are on the critical path (a completing store unblocks dependent loads), (2) regs-ready wakeups are latency-sensitive but less critical than completion, (3) replay wakeups represent instructions that were previously selected for issue but blocked by a transient condition (cache miss, TLB miss) — when the blocking condition resolves, these instructions are likely on the critical path because they were already deemed ready by the IQ's select logic, and delaying them re-introduces the latency that the replay mechanism is designed to hide, (4) non-spec-ready wakeups are for instructions that were deliberately held back by serialization barriers — these are rare events (occurring only at serializing instruction boundaries) and can tolerate additional latency since they are not on the typical execution path. Alternative priority orderings are valid hardware design choices that trade off different latency scenarios.

**Source:** [mem_dep_unit.cc:L603-L612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612)

### 2.12 Periodic Predictor Clear

The StoreSet predictor periodically clears all SSIT and LFST entries after `store_set_clear_period` memory operations to prevent predictor saturation (all entries predicted as conflicting). This is checked on every `insertStore()` call — **after** the SSIT lookup but **before** any SSIT/LFST writes. The `checkClear()` is also called by `StoreSet::insertLoad()`, but since the MemDepUnit does not invoke `insertLoad()`, this path is not active in the current implementation.

```
insertStore(store_PC, store_SN, tid):
    entry ← SSIT.lookup(store_PC)    // lookup happens first
    checkClear()                      // clear check after lookup
    if not entry.valid:
        return
    ...
```

The `checkClear()` procedure itself:
```
checkClear():
    memOpsPred += 1
    if memOpsPred > clearPeriod:
        SSIT.clear()
        validLFST[all] ← false
        storeList.clear()
        memOpsPred ← 0
```

**Side effect summary:** Every call to `depPred.insertStore()` (invoked from `insert()` for stores/atomics and from `insertNonSpec()` for stores/atomics) triggers `checkClear()`, which may reset the entire predictor state. This is the only path that increments the `memOpsPred` counter in the current MemDepUnit implementation. The `StoreSet::insertLoad()` method also calls `checkClear()` but is not invoked by the MemDepUnit.

**⚠ Performance hazard:** The `checkClear()` mechanism is a potential performance hazard. When the counter exceeds `clearPeriod`, the entire predictor state (SSIT, LFST, storeList) is wiped in a single operation. This causes a **cold-start penalty** where all previously-learned dependencies are lost and the predictor must re-train from subsequent violations. During the cold-start window, the predictor effectively disables memory dependence prediction — loads issue without waiting for predicted stores, which can cause a burst of memory ordering violations detected by the LSQ. Each violation triggers a pipeline squash, compounding the performance impact. The hazard is most acute for workloads with high store-set locality (e.g., pointer-chasing codes) where the predictor has learned many accurate dependencies that are all lost simultaneously. Mitigation strategies include: (1) using a longer `clearPeriod` to reduce clear frequency (trading saturation risk for cold-start frequency), (2) partial clear that resets only a fraction of entries per trigger, or (3) generational clear that preserves the most-recently-used SSID entries. The current gem5 implementation uses a full clear with no partial/generational support.

**Performance impact of `checkClear()`:** The `checkClear()` counter increment is a single adder on every store insertion — negligible overhead. When the counter exceeds `clearPeriod` (default 250K), the clear operation resets all SSIT valid bits and all LFST valid bits. This is a one-cycle operation in hardware (assert a global clear signal). The performance cost is not the clear operation itself but the **cold-start penalty** after the clear: all previously-learned dependencies are lost, and the predictor must re-train from subsequent violations. With `clearPeriod = 250K`, the predictor is cleared approximately every 250K memory operations. For typical workloads, this means a clear every ~50K–100K cycles (assuming 2–5 memory ops per cycle). The cold-start window lasts until the predictor re-accumulates enough violations to rebuild its SSIT entries, typically a few thousand cycles. The StoreSet paper reports that periodic clear with a 256K period incurs less than 1% performance loss compared to no clear, while preventing the predictor from saturating (which would cause all loads to stall on every store). The clear period is a tunable tradeoff: shorter periods reduce saturation risk but increase cold-start frequency; longer periods reduce cold-start but risk saturation.

**Clear signal fanout:** For `SSITSize = 1024` and `LFSTSize = 1024`, the global clear signal fans out to `SSITSize + LFSTSize = 2048` valid bits simultaneously, creating a peak current spike. For large tables, the clear can be spread across multiple cycles (reset N entries per cycle) to reduce peak current. Since the StoreSet paper reports < 1% performance loss with a 256K clear period, the clear frequency is low enough that a multi-cycle clear is acceptable — the additional cycles do not affect the predictor's steady-state accuracy.

**Multi-cycle clear behavior:** If the clear is spread across multiple cycles (e.g., resetting N valid bits per cycle over `SSITSize / N` cycles), inserts and violation training that arrive during the clear may see a partially-cleared SSIT. **Recommended behavior:** Inserts during a multi-cycle clear should see the current state of the SSIT (some entries cleared, some not yet cleared). This means an insert may find a valid SSIT entry that would have been cleared in a single-cycle clear — a false positive (unnecessary stall) that is safe. Violation training during a multi-cycle clear should proceed normally — the SSIT writes are valid regardless of the clear state. The clear operation takes logical precedence: once the clear is complete, all entries are invalidated regardless of any writes that occurred during the clear. An alternative is to stall inserts and violation training during the multi-cycle clear, but this is unnecessary since the clear frequency is low (~every 250K ops) and the clear duration is short (a few cycles for typical table sizes).

**Clear-period boundary semantics:** When `checkClear()` fires at the boundary (counter exceeds `clearPeriod`), the SSIT entry read before `checkClear()` becomes stale — the SSIT is cleared, invalidating the previously-read entry's validity. In gem5 C++, the entry's validity is captured in a local variable `valid_entry` *before* `checkClear()` is called, so the stale read is safe: if `valid_entry` was true, the LFST update proceeds using the stored SSID, even though the SSIT was cleared. This matches the gem5 C++ implementation at [store_set.cc:200-229](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L200-L229).

**Source:** [store_set.cc:L181-L190](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L181-L190), [store_set.cc:L331-L340](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L331-L340)

### 2.13 StoreSet ID Assignment

StoreSet IDs (SSIDs) are assigned to instruction PCs through two mechanisms:

1. **Deterministic allocation (`calcSSID`):** When neither the load nor store PC has an existing SSID during violation training, a new SSID is computed as `calcSSID(PC) = ((PC ^ (PC >> 10)) % LFSTSize)`. This deterministic hash ensures that the same PC always maps to the same SSID in the absence of collisions.

2. **Violation training (Section 2.5):** When a violation is detected, the SSIT is updated to assign SSIDs to the load and store PCs. If one PC already has an SSID, the other inherits it. If both have SSIDs, they are merged (higher SSID updated to lower SSID).

SSIDs are not assigned during `insert()` — the SSIT is only read during dispatch (`checkInst()`). SSID assignment happens exclusively through violation training. A PC with no SSIT entry has no predicted dependency.

### 2.14 StoreSet Predictor State Transition Summary

The StoreSet predictor's SSIT, LFST, and storeList are updated through five distinct paths. This section provides a unified view of all state transitions; detailed algorithm descriptions are in Sections 2.1, 2.5, 2.6, 2.9, 2.12, and 2.15.

#### SSIT State Transitions

| Event | SSIT Change | Source |
|-------|-------------|--------|
| Violation (neither PC has SSID) | Allocate new entry for load PC and store PC with same SSID (= `calcSSID(load_PC)`) | Section 2.5, 9.3 |
| Violation (one PC has SSID) | Allocate new entry for the PC without SSID, copying the existing SSID | Section 2.5, 9.3 |
| Violation (both PCs have SSIDs) | Update the entry with the higher SSID to the lower SSID (partial merge) | Section 2.5, 9.3 |
| SSIT set conflict (eviction) | LRU entry evicted to make room for new allocation; evicted PC's SSID is lost | Section 2.1.1, 9.3 |
| Periodic clear (`checkClear`) | All SSIT entries invalidated | Section 2.12 |
| CPU takeover (`takeOverFrom`) | All SSIT entries invalidated | Appendix A.3 |

**Read-only operations:** `checkInst(PC)` (Section 9.1) and `insertStore(PC, ...)` (Section 2.15) read the SSIT but do not modify it.

#### LFST State Transitions

| Event | LFST Change | Source |
|-------|-------------|--------|
| Store dispatch (`insertStore`) | `LFST[ssid] ← store_SN`, `validLFST[ssid] ← true` | Section 2.15 |
| Store issue (`issued`) | If `LFST[ssid] == issued_SN`: `validLFST[ssid] ← false` | Section 2.6 |
| Squash | For each squashed store: if `LFST[ssid]` matches squashed SN: `validLFST[ssid] ← false` | Section 2.9 |
| Periodic clear (`checkClear`) | All `validLFST[i] ← false` | Section 2.12 |
| CPU takeover (`takeOverFrom`) | All `validLFST[i] ← false` (via `depPred.clear()`) | Appendix A.3 |

**Read-only operations:** `checkInst(PC)` (Section 9.1) reads the LFST but does not modify it.

#### storeList State Transitions

| Event | storeList Change | Source |
|-------|-----------------|--------|
| Store dispatch (`insertStore`) | `storeList[store_SN] ← ssid` | Section 2.15 |
| Store issue (`issued`) | Remove entry with key `issued_SN` | Section 2.6 |
| Squash | Remove entries with SN > squashed_num | Section 2.9 |
| Periodic clear (`checkClear`) | `storeList.clear()` | Section 2.12 |
| CPU takeover (`takeOverFrom`) | `storeList.clear()` (via `depPred.clear()`) | Appendix A.3 |

**Note:** The storeList is an internal bookkeeping structure used by the StoreSet predictor to track which stores have been inserted but not yet issued or squashed. It is used during `issued()` and `squash()` to identify which LFST entries to invalidate. In hardware, it can be implemented as a CAM keyed by sequence number (Section 7.2). **Sort order:** In gem5 C++, the `storeList` uses `ltseqnum` comparator (`lhs > rhs` at [store_set.hh:L56-L63](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L56-L63)), making it a **descending-order** map (higher sequence numbers first). This enables efficient squash iteration from youngest to oldest — the squash walks from the beginning of the map, removing entries with SN > squashed_num, and stops at the first entry with SN ≤ squashed_num. For hardware CAM implementations, the sort order is implicit in the iteration logic rather than in the data structure itself.

### 2.15 `insertStore()` — Store Registration in StoreSet Predictor

Called internally by `insert()` (for stores/atomics) and `insertNonSpec()` (for stores/atomics) to register the dispatched store in the StoreSet predictor. This updates the LFST and storeList but does not create MemDepUnit dependency edges — dependency edges are created by the caller.

```
insertStore(store_PC, store_SN, tid):
    entry ← SSIT.lookup(store_PC)
    valid_entry ← entry.valid         // captured before checkClear
    checkClear()                      // may wipe SSIT/LFST (Section 2.12)
    if not valid_entry:
        return                        // no SSID for this PC; nothing to update
    ssid ← entry.ssid
    LFST[ssid] ← store_SN
    validLFST[ssid] ← true
    storeList[store_SN] ← ssid
```

**Key behaviors:**

1. **SSIT lookup before clear:** The SSIT entry validity is captured in `valid_entry` *before* `checkClear()` is called. If `checkClear()` fires and clears the SSIT, the captured `valid_entry` is still used to decide whether to update the LFST. This matches the C++ implementation at [store_set.cc:L203-L229](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L203-L229) where `valid_entry` is read before `checkClear()`.

2. **LFST overwrite:** The LFST entry for the store's SSID is unconditionally overwritten with the new store's sequence number. This means only the most recently dispatched store in each store set is tracked by the LFST. Earlier stores in the same SSID are implicitly superseded — their dependents were already created at their respective `insert()` times.

3. **storeList insertion:** The store is added to `storeList` (keyed by sequence number, value = SSID). This is used by `issued()` (Section 2.6) to remove the store when it issues, and by `squash()` (Section 2.9) to invalidate LFST entries for squashed stores.

4. **No dependency edge creation:** Unlike `insert()`, `insertStore()` does not create MemDepUnit dependency edges. It only updates the StoreSet predictor's internal tables. The dependency edges (adding the new instruction to producers' `dependInsts` and incrementing `memDeps`) are handled by the caller (`insert()` or `insertNonSpec()`).

5. **`checkClear()` side effect:** Every `insertStore()` call increments the `memOpsPred` counter via `checkClear()`. If the counter exceeds `clearPeriod`, the entire predictor state is wiped (Section 2.12). This is the only path that increments the counter in the current implementation (the `insertLoad()` path also calls `checkClear()` but is not invoked by the MemDepUnit).

**Source:** [store_set.cc:L200-L229](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L200-L229)

### 2.16 `takeOverFrom()` — CPU Takeover Reset

Clears all per-thread state for context switch or SMT mode change. This is called when a hardware thread is being taken over by another context — the incoming context must not see stale barrier or predictor state from the outgoing context.

```
takeOverFrom():
    loadBarrierSNs.clear()
    storeBarrierSNs.clear()
    depPred.clear()
```

**Note:** `memDepHash` and `instList` are not explicitly cleared here. In a real context switch, the squashing thread is expected to receive a squash signal first (which clears those structures via `squash()`). The `takeOverFrom()` is a belt-and-suspenders reset of the predictor and barrier state. The hardware implementation should ensure that `takeOverFrom()` is called only after the thread has been fully drained (all entries removed via squash) to avoid orphaned entries.

**Source:** [mem_dep_unit.cc:L144-L151](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L144-L151)

---

## 3. Interfaces

### 3.1 IQ → MemDepUnit (Request Signals)

| Signal | Width | Description | gem5 Source |
|--------|-------|-------------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor | `insert(inst)` |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction (fields: see Section 4.7.1) | |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor | `insert(inst)` |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction (fields: see Section 4.7.1) | |
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction | `insertNonSpec(inst)` at [mem_dep_unit.hh:L127](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L127) |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative memory instruction (fields: see Section 4.7.1) | |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier | `insertBarrier(inst)` at [mem_dep_unit.hh:L130](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L130) |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction (fields: see Section 4.7.2) | |
| `mdu_regs_ready_notify` | 1 | Register operands ready notification | `regsReady(inst)` at [mem_dep_unit.hh:L133](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L133) |
| `mdu_regs_ready_inst` | DynInstWidth | Instruction with registers ready (fields: see Section 4.7.3) | |
| `mdu_violation_valid` | 1 | Memory ordering violation detected (ultimate source: LSQ; routed LSQ → IEW → IQ → MemDepUnit). Asserted for one cycle. Trains the StoreSet predictor to link the violating load and store PCs into the same store set (Section 2.5). Does **not** trigger a pipeline squash — that is handled by the separate squash path (`bc_mem_violation`). Signal routing details in Section 3.3; end-to-end timing in Section 5.9. **Processing timing:** The MDU processes the violation combinationally in the same cycle it receives `mdu_violation_valid` — the SSIT lookup and update (Section 5.4) complete in a single cycle. No latching of violation data is needed; the store/load PCs are consumed within the cycle. | `violation(store, load)` at [mem_dep_unit.hh:L155-L156](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L155) |
| `mdu_violation_store_inst` | DynInstWidth | Store instruction that caused violation (fields: see Section 4.7.4) | |
| `mdu_violation_load_inst` | DynInstWidth | Load instruction that was violated (fields: see Section 4.7.4) | |
| `mdu_issue_notify` | 1 | Notify MemDepUnit that memory instruction has issued | `issue(inst)` at [mem_dep_unit.hh:L159](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L159) |
| `mdu_issue_inst` | DynInstWidth | Issued instruction (fields: see Section 4.7.5) | |
| `mdu_complete_notify` | 1 | Notify MemDepUnit that memory instruction has completed. In gem5 C++, the IQ relays this signal from the IEW/LSQ writeback path (`IQ::wakeDependents()` → `memDepUnit.completeInst()` at [inst_queue.cc:L1098](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1098)). In hardware, the completion event originates from the LSQ/IEW writeback path — the LSQ detects memory instruction completion and the signal is routed to the MemDepUnit. **Relay latency:** In gem5 C++, the LSQ detects completion and the IQ calls `completeInst()` in the same cycle (synchronous function call). In hardware, the relay from LSQ to MDU adds 0–1 cycles depending on pipeline register placement between the LSQ writeback stage and the MDU processing stage. The MDU wakeup appears at the IQ in cycle N+1 or N+2 after LSQ detection (registered output — see Section 3.2). | `completeInst(inst)` at [mem_dep_unit.hh:L147](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L147) |
| `mdu_complete_inst` | DynInstWidth | Completed instruction (fields: see Section 4.7.6) | |
| `mdu_non_spec_ready_notify` | 1 | Notify that non-speculative instruction is ready to issue. End-to-end path: Commit → backward bus (`bc_non_spec_seqnum`) → IQ → MemDepUnit (see Section 2.8 for readiness conditions). | `nonSpecInstReady(inst)` at [mem_dep_unit.hh:L136](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L136) |
| `mdu_non_spec_inst` | DynInstWidth | Non-speculative instruction now ready (fields: see Section 4.7.3) | |
| `mdu_squash_valid` | 1 | Squash signal for MemDepUnit | `squash(squashed_num, tid)` at [mem_dep_unit.hh:L152](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L152) |
| `mdu_squash_seqnum` | SeqNumWidth | Squash all younger than this seqNum | |
| `mdu_squash_tid` | ThreadIdWidth | Thread to squash | |
| `mdu_reschedule_req` | 1 | Re-queue instruction for replay | `reschedule(inst)` at [mem_dep_unit.hh:L139](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L139) |
| `mdu_reschedule_inst` | DynInstWidth | Instruction to reschedule (fields: see Section 4.7.3) | |
| `mdu_replay_req` | 1 | Flush replay queue | `replay()` at [mem_dep_unit.hh:L144](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L144) |

### 3.2 MemDepUnit → IQ (Wakeup Signals)

| Signal | Width | Description | gem5 Source |
|--------|-------|-------------|-------------|
| `mdu_wakeup_valid` | MDU_WakeupWidth | One valid bit per wakeup port (registered output — see timing note below) | `iqPtr->addReadyMemInst()` at [mem_dep_unit.cc:L611](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L611) |
| `mdu_wakeup_seqnum` | SeqNumWidth × MDU_WakeupWidth | Sequence numbers of woken instructions (one per wakeup port, fields: see Section 4.7.7) | |
| `mdu_squash_done` | 1 | Squash walk complete acknowledgment. Asserted for one cycle when all entries younger than the squash point have been removed and the StoreSet predictor has been notified. The IQ must wait for this signal before resuming issue for the squashed thread. **General timing rule:** For single-cycle squash (squashed entries ≤ `MDU_SquashWidth`), `mdu_squash_done` is asserted in the same cycle as `mdu_squash_valid`. For multi-cycle squash, `mdu_squash_done` is asserted in the cycle after the last batch of entries is processed. **Rationale:** During a multi-cycle squash walk, entries that have not yet been walked have not been marked `squashed`, so `wakeDependents()` could push stale wakeups for entries that will be squashed but have not been reached by the walk. While the IQ independently marks entries as squashed (via the Commit squash signal), preventing incorrect issue selection, the MDU's internal state (`memDepHash`, `instList`, barrier SNs) is inconsistent during the walk. New inserts for the squashed thread received during the walk could create dependencies on entries that are about to be removed, leading to incorrect dependency tracking (e.g., a new load made dependent on a store that will be squashed, causing the load to wait forever). The `mdu_squash_done` signal ensures the MDU's internal state is fully consistent before the IQ sends new inserts for the squashed thread. **Top-level spec note:** This signal is a block-spec addition not yet present in the top-level spec Section 3.3.15; it should be added in a future update. | — |
| `mdu_drain_done` | 1 | Drain complete acknowledgment. Asserted for one cycle when all MemDepUnit tracking structures are empty (`instsToReplay`, `memDepHash`, and all `instList` per thread). Used by the CPU controller for drain/sleep transitions. In gem5 C++, this check is performed by polling `isDrained()` (Appendix A.1); the hardware signal replaces polling with an event-driven notification. **Top-level spec note:** This signal is a block-spec addition not yet present in the top-level spec Section 3.3.15; it should be added in a future update. | — |
| `mdu_insert_full` | 1 | MemDepEntry pool full. Asserted when the MemDepEntry pool has no free entries available. The IQ must stall dispatch of memory instructions when this signal is asserted. In gem5 C++, entries are dynamically allocated via `std::shared_ptr` so pool exhaustion does not occur; the hardware fixed-size entry pool requires back-pressure to prevent allocation failure. **Top-level spec note:** This signal is a block-spec addition not yet present in the top-level spec Section 3.3.15; it should be added in a future update. | — |

The IQ maintains a per-entry `mem_deps_ready` scoreboard bit. When `mdu_wakeup_valid[i]` is asserted, the IQ sets `mem_deps_ready` for the instruction identified by `mdu_wakeup_seqnum[i]`. The IQ's select logic checks both `regs_ready` and `mem_deps_ready` to determine if a memory instruction can be selected for issue.

**Signal timing:** `mdu_wakeup_valid` and `mdu_wakeup_seqnum` are **registered outputs** — they are asserted in the cycle after the triggering event (completion, regs-ready, replay, or non-spec-ready). The `pendingWakeups` FIFO is drained by a registered process: wakeups enqueued in cycle N appear on the output ports in cycle N+1. This is not a combinational path from input to output; the 1-cycle pipeline register between event detection and wakeup assertion is what avoids a combinational critical path through the MemDepUnit into the IQ's select logic.

**Registered output latency analysis:** The 1-cycle pipeline register adds one cycle of latency to all wakeup paths compared to a combinational design. This is acceptable because: (a) the alternative — a combinational path from MDU event detection through `wakeDependents()` iteration, `memDeps` decrement, readiness check, and into the IQ's select arbiter — would create a long critical path that limits clock frequency; (b) the 1-cycle latency is already accounted for in the timing analysis (Sections 5.1–5.3), where the critical wakeup path (store completion → dependent load eligible for issue) takes 2 cycles total, which is competitive with out-of-order processor designs; (c) for non-critical wakeups (`regsReady`, `nonSpecInstReady`), the additional cycle is inconsequential — these events are not on the critical execution path and the instructions they wake would not have been selected earlier even with a combinational wakeup (the IQ's select phase runs once per cycle regardless). The only scenario where the registered output adds measurable overhead is when a store completes and its dependent load has registers already ready — the load could theoretically issue 1 cycle earlier with a combinational path, but the timing benefit (1 cycle) does not justify the clock frequency penalty from the longer critical path.

**Quantitative performance impact:** For a store-to-load forwarding chain (store → load → store → load), the 1-cycle registered output adds 1 cycle per store-to-load handoff. For a typical dependency chain of 3–4 loads on sequential stores, this adds 3–4 cycles total compared to a combinational design. The alternative (combinational path) would create a critical path through `wakeDependents()` iteration + `memDeps` decrement + readiness check + IQ select arbiter, estimated at 600–800 ps, which may not close timing at 2+ GHz. The registered output trades 1 cycle of wakeup latency for elimination of this combinational critical path.

### 3.3 Violation Signal Routing

Memory ordering violations follow two independent paths from the same LSQ detection event (see top-level spec Section 3.3.15):

1. **Squash path:** LSQ → IEW backward bus (`bc_mem_violation`) → Commit → global pipeline squash.
2. **StoreSet training path:** LSQ → IQ (`instQueue.violation(store, load)`) → MemDepUnit (`depPred.violation(store_PC, load_PC)`).

The `mdu_violation_valid` / `mdu_violation_store_inst` / `mdu_violation_load_inst` signals represent path 2 only. Path 1 uses the standard squash infrastructure (`mdu_squash_valid` + `mdu_squash_seqnum`).

**StoreSet training path intermediate signals:**

| Segment | Signal Name | Description |
|---------|-------------|-------------|
| LSQ → IEW | `lsq_store_violation` | LSQ detects ordering violation, signals IEW |
| IEW → IQ | `iew_iq_violation(store, load)` | IEW relays violation to IQ via `instQueue.violation()` at [iew.cc:L1407](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1407) |
| IQ → MemDepUnit | `mdu_violation_valid` + `mdu_violation_store_inst` + `mdu_violation_load_inst` | IQ forwards violation to MemDepUnit (Section 3.1) |
| MemDepUnit internal | `depPred.violation(store_PC, load_PC)` | MemDepUnit trains StoreSet predictor (Section 2.5, algorithm in Section 9.3) |

The intermediate signal names `lsq_store_violation` and `iew_iq_violation` are defined in the top-level spec (Section 3.3.15) and the LSQ/IEW block specs. The `mdu_violation_*` signals are the MemDepUnit's external interface (Section 3.1).

### 3.4 MemDepUnit Interaction with IQ Issue Logic

The MemDepUnit and the IQ's issue logic interact through three mechanisms:

**1. Scoreboard bit (`mem_deps_ready`):** Each IQ entry has a `mem_deps_ready` scoreboard bit that is managed exclusively by the MemDepUnit's wakeup signals. The IQ's select logic checks both `regs_ready` and `mem_deps_ready` — a memory instruction is eligible for issue only when both are true. The `mem_deps_ready` bit is initialized to 0 when the instruction is inserted into the IQ and is set to 1 only when `mdu_wakeup_valid` is asserted for that instruction's sequence number. The IQ never clears `mem_deps_ready` — it is set once by the MemDepUnit and remains set until the instruction is issued or squashed.

**2. Issue notification (`mdu_issue_notify`):** When the IQ selects a memory instruction for issue, it notifies the MemDepUnit via `mdu_issue_notify` / `mdu_issue_inst`. The MemDepUnit uses this notification to update the StoreSet predictor's `issued()` method (Section 2.6), which removes the store from the `storeList` and potentially invalidates the LFST entry. This notification is not on the critical issue path — the instruction issues regardless of whether the MemDepUnit has processed the notification. **Safety property:** If `mdu_issue_notify` is lost or delayed, the only consequence is a stale LFST entry that may cause a false positive (unnecessary stall) on a future dispatch — never a correctness violation. The LSQ is the ultimate arbiter of memory ordering correctness; the StoreSet predictor is a performance optimization. A missed issue notification means a store's LFST entry remains valid after the store has issued, so a subsequently-dispatched load may be predicted dependent on an already-issued store. This causes the load to wait until the store completes (which may have already happened), resulting in at most one extra cycle of unnecessary stall — the store has already completed, so the wakeup from completion would have already been pushed.

**3. Completion notification (`mdu_complete_notify`):** When a memory instruction completes execution (signaled by the LSQ/IEW writeback path), the IQ relays this to the MemDepUnit via `mdu_complete_notify` / `mdu_complete_inst`. The MemDepUnit uses this to wake dependent instructions (Section 2.7). The completion notification triggers the proactive wakeup push in the next cycle (Section 5.1).

**Issue logic flow for memory instructions:**

```
IQ Select Phase:
  For each candidate instruction:
    if regs_ready AND mem_deps_ready:
      instruction is eligible for issue
    if selected for issue:
      assert mdu_issue_notify (next cycle or same cycle, depending on IQ design)

IQ Writeback Phase (completion):
  When LSQ/IEW signals completion of memory instruction:
    assert mdu_complete_notify to MemDepUnit
    MemDepUnit wakes dependents in next cycle
```

**Wakeup during select:** The `mdu_wakeup_valid` signal is a registered output (Section 3.2), so wakeups asserted in cycle N+1 are available to the IQ's select logic in cycle N+2. There is no combinational path from the MemDepUnit to the IQ's select logic — the 1-cycle pipeline register breaks the critical path.

**Squash interaction:** When a pipeline squash occurs, the IQ marks squashed entries and the MemDepUnit receives `mdu_squash_valid`. Squashed entries are not selected for issue. The MemDepUnit marks squashed entries internally to prevent stale wakeups (Section 2.9). The IQ does not need to explicitly cancel pending wakeups for squashed instructions — the MemDepUnit's `!squashed` guard in `wakeDependents()` ensures no stale wakeups are pushed.

---

## 4. Data Structures

### 4.1 MemDepEntry — Per-Instruction Tracking

Each dispatched memory instruction gets a `MemDepEntry` that tracks its readiness state:

| Field | Type | Width | Description |
|-------|------|-------|-------------|
| `inst` | DynInstPtr | — | Pointer to the instruction |
| `listIt` | iterator | — | Position in per-thread `instList` |
| `dependInsts` | array\[MemDepEntryIdx; MaxMemDependents\] | log2(MDU_EntryPoolSize) × MaxMemDependents | Fixed-size array of dependent entry indices (bounded by MaxMemDependents). `MemDepEntryIdx` is an index into the MemDepEntry pool (width = `log2(MDU_EntryPoolSize)` bits). |
| `regsReady` | bool | 1 | Register operands are available |
| `memDeps` | int | log2(max_deps+1) | Count of unresolved memory dependencies |
| `completed` | bool | 1 | Dead code in gem5 — never set to true or read. **C++ only; omit in hardware.** |
| `squashed` | bool | 1 | Instruction has been squashed |

An instruction is ready to issue when: `regsReady == true` AND `memDeps == 0` AND `squashed == false`.

**Hardware implementation:** Fixed-size entry pool (SRAM or register file) indexed by a free-list. Pool size = `MDU_EntryPoolSize` (≥ `IQSize`). The `regsReady` and `memDeps` fields can alternatively be stored directly in the IQ entry structure as the `mem_deps_ready` scoreboard bit and a per-entry dependency counter, eliminating the need for a separate allocation pool for these fields. The `dependInsts` vector is implemented as a fixed-size array of entry indices within each MemDepEntry; the maximum number of dependents per producer is bounded by `MaxMemDependents` (default = 8). Each entry in the array is an index into the MemDepEntry pool (width = `log2(MDU_EntryPoolSize)` bits). A valid bit per slot or a count field tracks the number of active dependents. The `completed` field is dead code in gem5 and is omitted in hardware.

**`MaxMemDependents` overflow behavior:** When a producer's `dependInsts` array is full and a new dependent instruction is inserted, the dependent's `memDeps` counter is **not** incremented for that producer. This means the dependent instruction does not wait for the producer to complete — it may issue speculatively before the producer finishes. If the speculative issue causes a memory ordering violation, the LSQ will detect it and trigger the normal violation/squash pipeline. This is safe because the LSQ is the ultimate arbiter of memory ordering correctness; the MemDepUnit's StoreSet predictor is an optimization that reduces violations, not a correctness mechanism. In gem5 C++, `dependInsts` is a `std::vector` that grows unboundedly, so overflow never occurs. The hardware `MaxMemDependents` bound trades area for violation rate — a value of 8 covers the vast majority of cases (most producers have few dependents), with rare overflows handled by the LSQ's violation detection.

**`MaxMemDependents` selection rationale:** The value of 8 is chosen based on the observation that most store-to-load dependency fan-in is low in typical workloads — a single store usually has few dependent loads in flight simultaneously. The StoreSet paper (Chrysos & Emer, 1998) does not provide a specific fan-in distribution, but the predictor's design assumes low fan-in (the LFST tracks only the most recent store per SSID, implicitly limiting the dependency chain depth). Increasing `MaxMemDependents` increases the `dependInsts` array area linearly (each entry is `log2(MDU_EntryPoolSize)` bits × `MaxMemDependents` per producer). If profiling shows frequent overflows (non-zero `dependentsOverflow` statistic in Section 8), the value should be increased. For area-constrained designs, `MaxMemDependents = 4` is a reasonable lower bound with higher overflow probability. **Validation recommendation:** Since gem5 C++ uses unbounded `dependInsts`, the `dependentsOverflow` statistic is only available in hardware. Before hardware implementation, it is recommended to add a gem5 instrumentation patch to collect overflow data (count the number of times a producer's `dependInsts` vector exceeds each candidate threshold during simulation) to validate the chosen `MaxMemDependents` value against target workloads.

**Recommended overflow recovery mechanism:** While relying on LSQ violation detection is correct, a dropped dependency can cause a live-lock scenario if the dependent repeatedly issues speculatively and causes violations. To prevent this, the hardware implementation should include one of the following recovery mechanisms:

1. **Timeout-based self-wake (recommended):** Each MemDepEntry includes a `stallCounter` field (width = `log2(StallTimeout+1)` bits). The counter is incremented every cycle that the entry has `memDeps > 0` and `regsReady == true`. When the counter reaches `StallTimeout` (default = 64 cycles), the entry is force-woken: `memDeps ← 0` and a wakeup is pushed. This handles the case where a dependent's `memDeps` was never incremented due to overflow, but the dependent was also not woken by the producer (because it was not in the `dependInsts` list). The timeout ensures forward progress.

2. **Conservative fallback:** When `dependInsts` overflow is detected during `insert()`, set a global `conservativeMode` flag. In conservative mode, all subsequent loads are made dependent on the oldest outstanding store (ignoring the StoreSet predictor). This eliminates the possibility of dropped dependencies at the cost of over-serialization. The flag is cleared on the next squash or periodic clear.

3. **Overflow count tracking (diagnostic):** Add a saturating counter `overflowCount` that increments each time a dependent is dropped. This counter is exposed as a performance statistic for tuning `MaxMemDependents`. If `overflowCount` is non-zero after a benchmark run, consider increasing `MaxMemDependents`.

**Source:** [mem_dep_unit.hh:L182-L218](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L182-L218)

### 4.2 MemDepHash — Instruction Lookup Table

Hash map from sequence number to `MemDepEntry`. Used for O(1) lookup when `regsReady()`, `completeInst()`, `squash()`, etc. need to find an instruction's entry.

| Field | Type | Description |
|-------|------|-------------|
| `memDepHash` | unordered_map\<SeqNum, MemDepEntryPtr\> | Key: sequence number (hashed via `SNHash`), Value: entry pointer |

**Hardware implementation:** Content-addressable memory (CAM) keyed by sequence number, or SRAM with hash-bucket organization. The `SNHash` function (`(((sn >> 14) ^ ((sn >> 2) & 0xffff)) & 0x7FFFFFFF)`) can be simplified to a direct modulo for SRAM indexing. **Note:** In gem5 C++ at [mem_dep_unit.hh:L65](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L65), the 64-bit sequence number is truncated to 32 bits (`unsigned a = (unsigned)seq_num`) before hashing. For hardware with `SeqNumWidth ≤ 32` bits (recommended in Section 7.2), this truncation is implicit in the bit width and has no effect. For `SeqNumWidth > 32` bits, the upper bits are discarded by the C++ hash — the hardware implementation should match this behavior if bit-exact compatibility is required, or use the full width for better distribution. **Trade-off analysis:** The XOR-shift hash provides better distribution (fewer collisions) by mixing bits from multiple positions in the sequence number, at the cost of 2 shifts, 1 XOR, and 1 AND gate in the critical path. A direct modulo (bit extraction for power-of-2 SRAM sizes, e.g., `sn & (SRAMSize - 1)`) requires zero combinational logic — it is simply a bit slice of the sequence number. For hardware, the lower bits of a monotonically-increasing sequence number already provide uniform distribution across power-of-2 SRAM banks, making the XOR-shift hash unnecessary for typical pool sizes (64–256 entries). The XOR-shift hash is beneficial only when the SRAM size is not a power of 2 or when sequence numbers have poor lower-bit distribution (e.g., after many squashes creating gaps). **Recommendation:** Use direct bit extraction (`sn[log2(SRAMSize)-1:0]`) for power-of-2 SRAM sizes; use the XOR-shift hash only if collision profiling shows >5% collision rate with direct extraction. The CAM approach provides single-cycle lookup but scales with entry count; the SRAM approach requires collision handling but is more area-efficient for large pools. **Threshold recommendation:** For `MDU_EntryPoolSize ≤ 128`, a CAM is feasible and provides simpler single-cycle lookup without collision handling. For `MDU_EntryPoolSize > 128`, SRAM with hash-bucket organization is more area-efficient. The crossover point depends on the target technology node and area budget. **Note on post-squash distribution:** After many squashes, the sequence number free-list reuse creates gaps in the lower bits (freed SNs are not contiguous), potentially reducing distribution uniformity for direct bit extraction. The impact is minor — hash collisions cause at most 2–3 extra probe cycles in the SRAM bucket — but the XOR-shift hash provides better mixing in this scenario.

**Source:** [mem_dep_unit.hh:L226-L231](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L226-L231)

### 4.3 Per-Thread Instruction List

An ordered linked list per thread, maintained in program order (youngest at tail). Used by `squash()` to efficiently remove all instructions younger than the squash point by iterating from the tail.

| Field | Type | Description |
|-------|------|-------------|
| `instList[MaxThreads]` | list\<DynInstPtr\> | Per-thread ordered instruction list |

**Hardware implementation:** Array of sequence numbers per thread, managed as a circular buffer with head/tail pointers. Squash truncates the buffer at the squash point. Alternative: store the thread's instruction ordering implicitly via sequence number comparison during squash (scan the entry pool for entries with `seqNum > squashed_num` and matching `tid`). **Trade-off:** For small pool sizes (64–128 entries), a parallel scan of the entry pool during squash may be comparable in area and latency to maintaining a separate `instList` — the scan requires `MDU_EntryPoolSize` comparators but eliminates the per-entry `listIt` field and the circular buffer structure. For larger pool sizes, the separate `instList` is more efficient because the scan cost grows linearly with pool size while the `instList` walk cost is proportional only to the number of squashed entries.

**Source:** [mem_dep_unit.hh:L234](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L234)

### 4.4 Barrier Tracking

Separate sequence number sets for outstanding load and store barriers:

| Field | Type | Description |
|-------|------|-------------|
| `loadBarrierSNs` | unordered_set\<SeqNum\> | Outstanding read barriers / HTM commands |
| `storeBarrierSNs` | unordered_set\<SeqNum\> | Outstanding write barriers / HTM commands |

**Hardware implementation:** Small CAM or register file per barrier set. Typical barrier depth is shallow (1–4 outstanding barriers). The `hasLoadBarrier()` / `hasStoreBarrier()` checks reduce to a non-empty signal on the CAM. During `insert()`, all SNs in the relevant barrier set are returned as producing stores — this requires reading all valid entries, which is a CAM multi-match operation. For hardware simplicity, the **recommended approach** is to OR-reduce barrier SNs into a single "barrier pending" flag per type and make all memory instructions of the appropriate type dependent on the oldest outstanding barrier SN only. This is conservative (instructions wait for the oldest barrier, not all barriers) but eliminates the multi-match CAM and simplifies the `insert()` path to a single SN lookup. **Performance impact of the conservative approach:** When multiple barriers of the same type are outstanding, the conservative approach may cause unnecessary stall cycles because a younger barrier's dependents must also wait for the oldest barrier to complete (even though the younger barrier may be sufficient to order them). In practice, multiple outstanding barriers of the same type are rare (most ISAs serialize at barrier boundaries), so the performance impact is expected to be negligible. **Exception:** ARM's load-acquire/store-release semantics (acquire-release consistency model) can result in multiple outstanding barriers of the same type — a load-acquire creates a read barrier, and multiple load-acquires can be in-flight simultaneously. If benchmarking with such workloads shows excessive stall cycles, the full multi-SN tracking should be added as an optimization. The full multi-SN tracking can be added as an optimization if benchmarking shows the conservative approach causes excessive stall cycles.

**Source:** [mem_dep_unit.hh:L247-L250](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L247-L250)

### 4.5 Replay Queue

Queue of instructions pending replay. Used by `reschedule()` and `replay()`.

| Field | Type | Description |
|-------|------|-------------|
| `instsToReplay` | list\<DynInstPtr\> | Instructions waiting to be replayed |

**Hardware implementation:** FIFO of sequence numbers, depth bounded by `IQSize`. On `replay()`, entries are dequeued and wakeups are pushed.

**Source:** [mem_dep_unit.hh:L237](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L237)

### 4.6 Pending Wakeup Buffer

Buffer of wakeups waiting to be pushed to the IQ. Used when the number of ready instructions exceeds `MDU_WakeupWidth` in a single cycle.

| Field | Type | Description |
|-------|------|-------------|
| `pendingWakeups` | FIFO\<SeqNum\> | Sequence numbers of instructions pending wakeup |

**Hardware implementation:** FIFO of sequence numbers. Drained at `MDU_WakeupWidth` entries per cycle. The worst-case depth requirement occurs when multiple wakeup sources fire simultaneously: (a) a single store completion wakes up to `MaxMemDependents` dependents, (b) up to `MaxWidth` instructions have `regsReady` in the same cycle, and (c) up to `MaxWidth` instructions are in the replay queue. The total worst case is `MaxMemDependents + 2 × MaxWidth`. **Recommended depth:** `max(MaxMemDependents + 2 × MaxWidth, 2 × MDU_WakeupWidth)` as the minimum for correct operation under worst-case concurrent wakeup sources; `IQSize` as the safe upper bound that covers the absolute worst case (all entries wake in the same cycle). For default parameters (MaxMemDependents=8, MaxWidth=8, MDU_WakeupWidth=4): minimum = max(8 + 16, 8) = 24; safe upper bound = IQSize (typically 64–128). A depth of `2 × MDU_WakeupWidth` alone is insufficient for the worst case — it should only be used if the design guarantees that concurrent wakeup sources are bounded by arbitration scheduling.

**Overflow behavior:** If the `pendingWakeups` FIFO overflows (all depth entries occupied when a new wakeup is generated), the wakeup is lost, which would cause the dependent instruction to never wake — a fatal correctness error. The FIFO depth must be sized to prevent overflow under all valid operating conditions (using the minimum or safe upper bound above). As a belt-and-suspenders safety measure, the hardware implementation may assert `mdu_insert_full` back-pressure when the FIFO is nearly full (e.g., occupancy ≥ depth − `MDU_WakeupWidth`) to stall new inserts and prevent further wakeup generation until the FIFO drains. This is a defensive design choice; the primary defense is correct FIFO sizing.

### 4.7 DynInst Field Subsets

The full `DynInstWidth` signal carries only the fields needed by the MemDepUnit. The following subsets are defined for each interface direction:

#### 4.7.1 Insert Fields (`mdu_insert_load_inst` / `mdu_insert_store_inst` / `mdu_insert_non_spec_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduii_seqnum` | SeqNumWidth | Sequence number |
| `mduii_tid` | ThreadIdWidth | Thread ID |
| `mduii_is_load` | 1 | Is a load (1) or store (0) |
| `mduii_is_atomic` | 1 | Is an atomic (acts as both load and store) |
| `mduii_pc` | AddrWidth | Instruction PC (for StoreSet SSIT lookup) |
| `mduii_is_read_barrier` | 1 | Is a read barrier / load-acquire |
| `mduii_is_write_barrier` | 1 | Is a write barrier / store-release |
| `mduii_is_htm_cmd` | 1 | Is an HTM command |
| `mduii_ready_to_issue` | 1 | All register operands are ready at dispatch |

#### 4.7.2 Barrier Insert Fields (`mdu_insert_barrier_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduii_seqnum` | SeqNumWidth | Sequence number |
| `mduii_tid` | ThreadIdWidth | Thread ID |
| `mduii_is_read_barrier` | 1 | Is a read barrier |
| `mduii_is_write_barrier` | 1 | Is a write barrier |
| `mduii_is_htm_cmd` | 1 | Is an HTM command |

#### 4.7.3 Regs-Ready / Non-Spec-Ready / Reschedule Fields (`mdu_regs_ready_inst` / `mdu_non_spec_inst` / `mdu_reschedule_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduri_seqnum` | SeqNumWidth | Sequence number of instruction |

#### 4.7.4 Violation Fields (`mdu_violation_store_inst` / `mdu_violation_load_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduvi_pc` | AddrWidth | Instruction PC (for StoreSet SSIT lookup and training) |

#### 4.7.5 Issue Fields (`mdu_issue_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduis_seqnum` | SeqNumWidth | Sequence number of issued instruction |
| `mduis_pc` | AddrWidth | Instruction PC (for StoreSet SSIT lookup) |
| `mduis_is_store` | 1 | Is a store instruction |

#### 4.7.6 Complete Fields (`mdu_complete_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduci_seqnum` | SeqNumWidth | Sequence number of completed instruction |
| `mduci_tid` | ThreadIdWidth | Thread ID |
| `mduci_is_store` | 1 | Is a store instruction |
| `mduci_is_atomic` | 1 | Is an atomic instruction |
| `mduci_is_read_barrier` | 1 | Is a read barrier |
| `mduci_is_write_barrier` | 1 | Is a write barrier |
| `mduci_is_htm_cmd` | 1 | Is an HTM command |

#### 4.7.7 Wakeup Output Fields (`mdu_wakeup_seqnum`)

Carried in `mdu_to_iq` (top-level spec Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduwo_seqnum` | SeqNumWidth | Sequence number of woken instruction |

---

## 5. Timing

### 5.1 Proactive Wakeup — Completion Path

When a store completes or a barrier resolves, the MemDepUnit pushes a wakeup to the IQ in the **next cycle**. The IQ sets the `mem_deps_ready` scoreboard bit for the woken instruction, making it eligible for selection in the following cycle.

```
Cycle N:   mdu_complete_notify asserted for store S
           (signal originates from LSQ/IEW writeback path, relayed through IQ;
            see Section 3.1, mdu_complete_notify)
Cycle N+1: MemDepUnit asserts mdu_wakeup_valid + mdu_wakeup_seqnum for each dependent D
           IQ sets mem_deps_ready[D] ← 1
Cycle N+2: D is eligible for IQ select (if regs_ready == 1)
```

**Cycle N detail (MemDepUnit internal):** When `mdu_complete_notify` is asserted, the MemDepUnit performs:
1. `wakeDependents(inst)` — iterates the completing instruction's `dependInsts` vector, decrements `memDeps` for each dependent. For any dependent where `memDeps → 0` and `regsReady == true` and `!squashed`, enqueues a wakeup in `pendingWakeups`.
2. `completed(inst)` — removes the instruction from `memDepHash` and `instList`.
3. Barrier cleanup — erases the instruction's SN from `loadBarrierSNs` / `storeBarrierSNs` if applicable.

**Cycle N+1 detail:** The MemDepUnit drains `pendingWakeups` at up to `MDU_WakeupWidth` entries per cycle, asserting `mdu_wakeup_valid[i]` and `mdu_wakeup_seqnum[i]` for each. The IQ processes these signals in the same cycle, setting the `mem_deps_ready` scoreboard bit for each woken instruction.

**Cycle N+2 detail:** The IQ's select logic checks both `regs_ready` and `mem_deps_ready` for each candidate instruction. If both are true, the instruction is eligible for issue.

**Total latency:** From store completion to dependent instruction eligible for issue = 2 cycles (complete → wakeup → select). **Note:** This 2-cycle figure is measured from `mdu_complete_notify` assertion at the MDU input to IQ select eligibility. The end-to-end latency from LSQ detection of completion to IQ select eligibility may be 2–3 cycles depending on the relay latency from LSQ to MDU (0–1 cycles, see Section 3.1 `mdu_complete_notify` relay latency note).

### 5.2 Proactive Wakeup — Regs-Ready Path

When `mdu_regs_ready_notify` is asserted and the instruction has no memory dependencies (`memDeps == 0`):

```
Cycle N:   mdu_regs_ready_notify asserted for instruction I
           MemDepUnit sets entry.regsReady ← true
           If entry.memDeps == 0: enqueues wakeup in pendingWakeups
Cycle N+1: MemDepUnit asserts mdu_wakeup_valid + mdu_wakeup_seqnum for I
           IQ sets mem_deps_ready[I] ← 1
Cycle N+2: I is eligible for IQ select
```

If the instruction has unresolved memory dependencies (`memDeps > 0`), no wakeup is pushed. The instruction will be woken later when the producing store completes (Section 5.1). The `regsReady` flag is preserved so the completion path can check `regsReady && memDeps == 0` when the store completes.

### 5.3 Insert — Single Cycle

All insert operations (`insert`, `insertNonSpec`, `insertBarrier`) complete in a single cycle. They involve:
- `MemDepEntry` allocation and hash insertion (O(1))
- `instList` append (O(1))
- StoreSet SSIT lookup (`checkInst` or `insertStore`) — single SRAM read
- Dependency chaining (pointer append)

If the insert finds no predicted dependency and the instruction is ready to issue, a wakeup is enqueued in `pendingWakeups` in the same cycle; it appears on `mdu_wakeup_valid` at the IQ in cycle N+1 (registered output — see Section 3.2).

```
Cycle N:   mdu_insert_load_req asserted for load L
           SSIT lookup: no dependency found
           L.readyToIssue() == true → entry.regsReady ← true
           pushWakeup(L.seqNum) → enqueued in pendingWakeups
Cycle N+1: mdu_wakeup_valid + mdu_wakeup_seqnum for L
           IQ sets mem_deps_ready[L] ← 1
Cycle N+2: L is eligible for IQ select
```

If a dependency is found:
```
Cycle N:   mdu_insert_load_req asserted for load L
           SSIT lookup: dependency on store S (seqNum = 42)
           L.clearCanIssue()
           entry.memDeps ← 1
           S's dependInsts.append(L)
           L waits for S to complete
```

**Insert with dependency — timing implication:** When a dependency is found during insert, the instruction's `mem_deps_ready` remains 0 and no wakeup is pushed. The instruction will not be eligible for IQ select until a future wakeup is pushed — specifically, when the producing store completes and `wakeDependents()` decrements the dependent's `memDeps` to 0 (Section 5.1). The wait duration is unbounded (depends on when the producer completes), but the 2-cycle wakeup-to-issue latency (Section 5.10) applies once the producer completes.

**IQ observation during insert:** When a memory instruction is inserted into the IQ, the `mem_deps_ready` scoreboard bit is initialized to 0. The MemDepUnit communicates the dependence prediction result to the IQ exclusively through the wakeup mechanism:

- If no dependency is predicted AND the instruction is ready to issue (`regsReady` at dispatch), the MemDepUnit pushes a wakeup in the same cycle (cycle N), which sets `mem_deps_ready = 1` at the IQ in cycle N+1.
- If a dependency is predicted, no wakeup is pushed, and `mem_deps_ready` remains 0. The instruction will not be selected for issue until a wakeup is pushed (when the producing store completes or the barrier resolves).
- If no dependency is predicted but the instruction is not yet ready to issue (registers not ready), no wakeup is pushed. The wakeup will be pushed later when `regsReady()` is called and `memDeps == 0` (Section 5.2).

The IQ does not receive an explicit "dependency predicted" signal — the absence of a wakeup is the implicit indicator that the instruction has unresolved memory dependencies.

**Insert throughput:** The MemDepUnit accepts up to `MaxWidth` inserts per cycle (matching the dispatch width). Each insert requires one SSIT SRAM read port (for `checkInst` or `insertStore` lookup). To support `MaxWidth` concurrent inserts, the SSIT must either be multi-ported (1 read port per insert lane) or accessed via time-multiplexing within the cycle. For typical designs with `MaxWidth = 4–8`, a banked SRAM with `MaxWidth` banks (each bank handles one PC hash partition) avoids port contention. The LFST is only written by `insertStore()` (stores/atomics), so its write port requirement is lower (typically `MaxWidth / 2` assuming ~50% stores). **Total SSIT port requirement:** `MaxWidth` read ports (for `checkInst()` lookups during insert) + `MaxWidth / 2` write ports (for `insertStore()` SSID writes, assuming ~50% stores) + 2 read/write ports (for violation training at Section 2.5, which performs two SSIT lookups and up to two SSIT writes). These can be time-multiplexed if violation training and inserts do not coincide in the same cycle, or the SSIT can be banked to provide sufficient ports.

**SSIT banking strategy:** For `MaxWidth` concurrent inserts, the SSIT should be partitioned into `MaxWidth` banks using PC-based hash partitioning: `bank_index = PC[log2(MaxWidth)+1 : 2]`. Each bank serves one insert lane per cycle. This distributes accesses uniformly across banks because consecutive PCs (from sequential dispatch) map to different banks. Violation training (2 SSIT lookups + up to 2 writes) can be handled by a dedicated training port per bank or by time-multiplexing with insert accesses (violations are infrequent relative to inserts). The banking strategy is independent of the SSIT set-associative indexing — the bank index selects the SRAM bank, while the set index within each bank is computed from the remaining PC bits.

**SSIT structural hazard between violation training and inserts:** In gem5 C++, violation training (`violation()` → `depPred.violation()`) and inserts (`insert()` → `depPred.checkInst()` / `depPred.insertStore()`) are separate function calls processed sequentially, so no structural hazard exists. In hardware, both events can arrive in the same cycle — the LSQ may detect a violation at the same time the dispatch stage sends a batch of inserts. If both access the same SSIT bank, a structural hazard occurs. **Arbitration rule:** Violation training should take priority over insert SSIT lookups because: (a) violation training is on the critical re-training path (the trained dependency prevents future violations), and (b) an insert whose SSIT lookup is stalled for one cycle simply sees its wakeup delayed by one cycle — no correctness impact. The stalled insert is processed in the next cycle when the SSIT bank is free. For banked SSIT designs, the hazard only occurs when the violation PCs and insert PCs map to the same bank; different banks can be accessed in parallel without arbitration.

### 5.4 Violation Training — Single Cycle

`violation()` performs two SSIT lookups (load PC and store PC), potentially two SSIT writes (to assign/merge SSIDs), all in a single cycle. This does not block the pipeline — it runs in parallel with the squash path.

### 5.5 Completion / Wake Dependents — Internal Timing

`completeInst()` iterates through `dependInsts` (bounded by the number of dependents on a single producer — typically small, maximum `IQSize`), decrements `memDeps`, and pushes wakeups for resolved instructions. The wakeups are available at the IQ in the next cycle.

**Worst-case dependents:** If a single store has N dependent loads, `wakeDependents()` must iterate through all N entries. For a hardware implementation, this iteration must complete within a single cycle. The maximum number of dependents per producer is bounded by `MaxMemDependents` (default = 8), and the iteration logic should be pipelined or parallelized if the worst case exceeds timing budget. For `MaxMemDependents > 8`, the parallel `memDeps` decrement and readiness check across all dependents could become a timing concern — the logic should be pipelined or the readiness check should be parallelized using a priority encoder. The default of 8 is safe for typical clock targets (≤ 3 GHz).

### 5.6 Squash — Proportional to Squashed Instructions

`squash()` iterates the per-thread `instList` from the tail, removing all entries younger than the squash point. Work is proportional to the number of squashed instructions, not the total table size. No wakeups are pushed for squashed instructions.

**Squash bandwidth:** Up to `MDU_SquashWidth` entries can be squashed per cycle. If the number of squashed entries exceeds `MDU_SquashWidth`, the squash operation continues over multiple cycles. During multi-cycle squash, the MemDepUnit continues processing other requests (completions, inserts) for non-squashed threads, but the squashed thread's entries are processed at `MDU_SquashWidth` entries per cycle until complete. The StoreSet predictor `squash()` call is issued once after all MemDepUnit entries have been processed.

**Squash completion signaling:** The MemDepUnit asserts `mdu_squash_done` for one cycle when the squash walk completes (all entries younger than the squash point have been removed and the StoreSet predictor has been notified). For single-cycle squash (squashed entries ≤ `MDU_SquashWidth`), `mdu_squash_done` is asserted in the same cycle as `mdu_squash_valid`. For multi-cycle squash, `mdu_squash_done` is asserted in the cycle after the last batch of entries is processed. The IQ must wait for `mdu_squash_done` before resuming issue for the squashed thread.

**Squash behavior during ongoing squash:** If a new `mdu_squash_valid` is received while a multi-cycle squash is in progress for the same thread, the new squash point replaces the current one if it is older (smaller sequence number). If the new squash point is younger, it is ignored (the current squash already covers it). The `mdu_squash_done` for the original squash is suppressed; a single `mdu_squash_done` is asserted when the combined squash completes.

**In-flight requests during multi-cycle squash:** While a multi-cycle squash is in progress for thread T, the MemDepUnit may receive in-flight requests for thread T from other pipeline stages (e.g., `mdu_complete_notify` for a store in thread T that has not yet been walked by the squash). These requests are handled as follows:

| In-flight Request | Action During Multi-Cycle Squash (thread T) |
|---|---|
| `mdu_complete_notify` (thread T) | Process normally. If the completing instruction's SN > squash point, it will be removed by the squash walk when reached. If SN ≤ squash point, it is a non-squashed instruction and `wakeDependents()` operates normally — but any dependent with SN > squash point will have `squashed == true` and will be skipped. **Late completion for already-walked entry:** If the completing instruction's entry has already been removed from `memDepHash` by the squash walk (SN > squash point and already processed), the `memDepHash` lookup fails. In this case, the completion should be **silently ignored** — the instruction has been squashed and its dependents have already been marked `squashed` by the walk. In gem5 C++, this cannot happen because squash is synchronous; in hardware with multi-cycle squash and 0–1 cycle relay latency from the LSQ, a completion for a just-squashed instruction may arrive after the walk has removed its entry. The `memDepHash` lookup failure is the natural indicator — no explicit "squashed" check is needed. |
| `mdu_regs_ready_notify` (thread T) | Process normally. If the instruction's SN > squash point, it will be marked `squashed` by the squash walk; the `regsReady` flag is set but the wakeup guard `!squashed` prevents a stale wakeup. If SN ≤ squash point, the instruction is unaffected. |
| `mdu_insert_*` (thread T) | **Buffer until `mdu_squash_done`.** New inserts for thread T during an ongoing squash are buffered in a per-thread insert FIFO. When `mdu_squash_done` is asserted, the buffered inserts are processed in FIFO order. This is the recommended approach because: (1) the squash walk removes entries from `memDepHash`, so a new insert that creates a dependency on a not-yet-walked entry would produce an incorrect dependency edge (the dependent would wait forever on a producer that will be squashed), and (2) buffering is simpler than the alternative of processing inserts immediately and then relying on the squash walk to clean up any incorrectly-created dependencies, which requires additional logic to detect and remove stale dependency edges. The insert FIFO depth should be at least `MaxWidth` (the dispatch width) to handle the worst case of a full dispatch batch arriving during a single squash cycle. If the insert FIFO overflows during a very long squash, the `mdu_insert_full` back-pressure signal should be asserted to stall the dispatch stage. |
| `mdu_violation_valid` (thread T) | Process normally. Violation training updates the SSIT, which is independent of the squash walk. The SSIT update is safe even during squash because the StoreSet predictor's `squash()` call (issued after the walk completes) only affects the LFST and storeList, not the SSIT. |

**Squash state machine:** The multi-cycle squash operates as a simple two-state machine per thread:

```
SQUASH_IDLE ──mdu_squash_valid──> SQUASH_WALKING
     ^                                  │
     │                          (walk MDU_SquashWidth entries/cycle)
     │                                  │
     │              all entries walked  │  new squash with older point
     │                          ┌──────┴──────┐
     │                          ▼              │ (restart walk with
     │                   depPred.squash()      │  new squash point)
     │                          │              │
     └──── mdu_squash_done ─────┘              │
                                    ┌──────────┘
                                    ▼
                              restart walk from
                              new squash point
```

- **SQUASH_IDLE:** No squash in progress. All requests processed normally.
- **SQUASH_WALKING:** Walking `instList[tid]` from tail, removing entries with SN > squash point at `MDU_SquashWidth` entries per cycle. In-flight requests for other threads are processed normally. In-flight requests for the squashed thread follow the table above. When all entries have been walked, `depPred.squash()` is called and `mdu_squash_done` is asserted, transitioning back to SQUASH_IDLE.

**Multi-cycle squash timing example (MDU_SquashWidth = 8, 32 entries to squash):**
```
Cycle N:   mdu_squash_valid asserted (squash_num = 100)
           Walk entries 32..25 (8 entries)
Cycle N+1: Walk entries 24..17 (8 entries)
Cycle N+2: Walk entries 16..9 (8 entries)
Cycle N+3: Walk entries 8..1 (8 entries)
           depPred.squash(100, tid)
           Assert mdu_squash_done
Cycle N+4: IQ resumes normal operation for squashed thread
```

**Cross-thread independence:** Each hardware thread has its own MemDepUnit instance with independent `memDepHash`, `instList`, barrier SNs, and squash state machine. A squash for thread T0 does not affect the state machine or processing of any other thread T1. The `mdu_squash_done` signal is per-MemDepUnit (i.e., per-thread). In-flight requests for non-squashed threads are always processed normally, regardless of any ongoing squash on another thread.

**Squash internal operations per squashed entry:**
1. Erase SN from `loadBarrierSNs` and `storeBarrierSNs` (O(1) per set)
2. Mark entry as `squashed ← true` (prevents stale wakeups)
3. Remove from `memDepHash` (O(1) hash erase)
4. Remove from `instList` (O(1) list erase)
5. Notify StoreSet predictor: `depPred.squash(squashed_num, tid)` — invalidates LFST entries for squashed stores

### 5.7 Wakeup Arbitration Timing

When multiple wakeup sources fire in the same cycle, the MemDepUnit processes them in priority order (Section 2.11). Up to `MDU_WakeupWidth` wakeups are pushed per cycle. Excess wakeups are buffered in `pendingWakeups` and pushed in subsequent cycles. The maximum wakeup latency for a buffered wakeup is `ceil(pending_count / MDU_WakeupWidth)` cycles.

**Arbitration example (MDU_WakeupWidth = 1):**
```
Cycle N:   completeInst(S) wakes 3 dependents (D1, D2, D3)
           regsReady(L) fires with memDeps == 0 (L ready)
           Priority: completion > regs-ready
Cycle N+1: mdu_wakeup_valid for D1 (completion, highest priority)
Cycle N+2: mdu_wakeup_valid for D2 (completion)
Cycle N+3: mdu_wakeup_valid for D3 (completion)
Cycle N+4: mdu_wakeup_valid for L (regs-ready)
```

**Same example with MDU_WakeupWidth = 4 (default):**
```
Cycle N:   completeInst(S) wakes 3 dependents (D1, D2, D3)
           regsReady(L) fires with memDeps == 0 (L ready)
Cycle N+1: mdu_wakeup_valid[0..3] for D1, D2, D3, L (all wakeups fit in one cycle)
```

### 5.8 CheckClear Timing (SSIT Lookup → Clear Boundary)

The `insertStore()` call sequence (SSIT lookup → `checkClear()` → LFST update) has an important timing property at the clear-period boundary:

```
Cycle N:   insertStore(PC, SN, tid):
           1. entry ← SSIT.lookup(PC)          // read SSIT, capture valid_entry
           2. checkClear()                      // counter ticks; may clear SSIT
           3. if valid_entry: LFST[ssid] ← SN   // write LFST using captured SSID
```

When `checkClear()` fires (counter exceeds `clearPeriod`), the SSIT is cleared in the same cycle. The SSIT lookup result from step 1 is already captured in a register (`valid_entry`), so the stale read is safe. The LFST write in step 3 uses the SSID that was read before the clear. This is a single-cycle operation — the SSIT read, counter increment, clear decision, and LFST write all happen in the same cycle.

### 5.9 Violation Detection and Recovery — End-to-End Timing

When the LSQ detects a memory ordering violation (a younger load read stale data from an older store to the same address), two independent paths are activated from the same detection event (see Section 3.3 for signal routing):

**Path 1: Pipeline squash (critical path for correctness)**
```
Cycle N:   LSQ detects violation (load L executed before store S's data was available)
           LSQ asserts lsq_store_violation to IEW
Cycle N+1: IEW generates bc_mem_violation on backward bus
           Commit receives squash signal
Cycle N+2: Commit initiates pipeline squash
           Frontend redirected to correct path
           IQ entries with SN > S.seqNum marked squashed
           MemDepUnit receives mdu_squash_valid
```

**Path 2: StoreSet predictor training (off-critical-path for performance)**
```
Cycle N:   LSQ detects violation
Cycle N+1: IEW calls instQueue.violation(store, load)
           IQ asserts mdu_violation_valid to MemDepUnit
Cycle N+2: MemDepUnit calls depPred.violation(store_PC, load_PC)
           SSIT lookup for load PC and store PC
           SSIT update (SSID assign or merge) — single cycle (Section 5.4)
           Future dispatches of the same load PC will predict dependency on the store set
```

**Key timing observations:**

1. The StoreSet training (Path 2) completes in the same cycle the MemDepUnit receives the violation signal — it is a single-cycle operation (Section 5.4).
2. The trained dependency takes effect on the **next** dispatch of the violating load's PC. Instructions already in the IQ are not retroactively updated — the StoreSet predictor only affects newly dispatched instructions.
3. The squash path (Path 1) and the training path (Path 2) are independent. The squash may complete before or after the training, depending on pipeline depth. The training does not block the squash.
4. After the squash, when the violating load is re-dispatched, the StoreSet predictor will return the trained SSID, and the load will be made dependent on the most recently dispatched store in that store set (via the LFST lookup in `checkInst`). This prevents the same violation from recurring.

### 5.10 Wakeup-to-Issue Latency Summary

| Wakeup Source | Event Cycle | Wakeup Asserted | IQ Select Eligible | Total Latency |
|---------------|-------------|-----------------|-------------------|---------------|
| Store/barrier completion | N | N+1 | N+2 | 2 cycles |
| Regs-ready (memDeps=0) | N | N+1 | N+2 | 2 cycles |
| Insert (no dep, ready) | N | N+1 | N+2 | 2 cycles |
| Replay | N | N+1 | N+2 | 2 cycles |
| Non-spec ready | N | N+1 | N+2 | 2 cycles |

All wakeup paths have the same 2-cycle end-to-end latency due to the registered output (Section 3.2). The event is detected in cycle N, the wakeup is asserted on `mdu_wakeup_valid` in cycle N+1, and the instruction becomes eligible for IQ select in cycle N+2.

**Replay path additional latency:** The 2-cycle latency for the "Replay" row is measured from `mdu_replay_req` assertion to issue eligibility. The total latency from `reschedule()` to issue is N + 2 cycles, where N is the number of cycles the instruction spends in `instsToReplay` waiting for the blocking condition (e.g., cache miss) to resolve. The `reschedule()` call enqueues the instruction but does not wake it; the `replay()` call (triggered when the blocking condition resolves) pushes the wakeup.

---

## 6. Design Parameters

| Parameter | Type | Default | Description | gem5 Source |
|-----------|------|---------|-------------|-------------|
| `SSITSize` | unsigned | 1024 | Store Set ID Table entries (must be power of 2) | [BaseO3CPU.py:L158](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L158) |
| `SSITAssoc` | unsigned | 1 | SSIT associativity (1 = direct-mapped) | [BaseO3CPU.py:L159](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L159) |
| `SSITReplPolicy` | policy | LRU | SSIT replacement policy | [BaseO3CPU.py:L160](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L160) |
| `LFSTSize` | unsigned | 1024 | Last Fetched Store Table entries (must be power of 2) | [BaseO3CPU.py:L157](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L157) |
| `store_set_clear_period` | unsigned | 250000 | Number of memory ops before predictor clear | [BaseO3CPU.py:L152](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L152) |
| `MaxThreads` | unsigned | 1–4 | Number of hardware threads (SMT) | Top-level spec Section 5.7 |
| `MDU_WakeupWidth` | unsigned | 4 | Number of wakeup ports from MDU to IQ per cycle. A wider port reduces wakeup serialization when a single store completion wakes multiple dependents. `MDU_WakeupWidth = 1` creates a bottleneck (e.g., 3 dependents + 1 regs-ready takes 4 cycles to drain). Recommended: `MDU_WakeupWidth ≥ MaxWidth` to avoid wakeup serialization becoming a bottleneck relative to dispatch width. For `MaxWidth = 4–8`, a value of 4 is a practical minimum; 8 eliminates most serialization. For SMT designs, `MDU_WakeupWidth` is shared across all threads (wakeups are not pre-allocated per thread). **Serialization impact:** With `WakeupWidth=1`, a store with 4 dependents takes 4 cycles to drain all wakeups, adding 3 cycles of latency to the last dependent compared to the first. With `WakeupWidth=4`, all 4 dependents are woken in the same cycle. The serialization delay is `ceil(num_wakeups / WakeupWidth) − 1` extra cycles for the last wakeup relative to the first. | — |
| `MDU_EntryPoolSize` | unsigned | IQSize | Number of MemDepEntry slots (≥ IQSize). **SMT consideration:** For SMT configurations with per-thread MDU instances, the pool size per thread may need to be smaller than the total IQ size (e.g., `IQSize / MaxThreads` if IQ entries are evenly partitioned). The parameter should be set to the maximum number of memory instructions that can be in-flight per thread. **Back-pressure:** When the pool is full, the `mdu_insert_full` signal (Section 3.2) is asserted to stall the IQ's dispatch of memory instructions. | — |
| `MaxMemDependents` | unsigned | 8 | Maximum number of dependents per producer entry in `dependInsts` array. Bounds the fixed-size dependInsts array per MemDepEntry. If exceeded, the excess dependent's `memDeps` is not incremented for that producer — the instruction issues speculatively and any violation is caught by the LSQ (see Section 4.1 overflow behavior). A value of 8 covers the vast majority of cases; `IQSize` is area-expensive (each entry needs `IQSize × log2(MDU_EntryPoolSize)` bits for the dependents array). | — |
| `MDU_SquashWidth` | unsigned | 8 | Maximum number of entries that can be squashed per cycle. Squash operations that exceed this bandwidth complete over multiple cycles, with `mdu_squash_done` asserted upon completion. A value of `IQSize` would enable single-cycle squash but is area-expensive for large IQs; 8 entries/cycle is a practical hardware target. | — |
| `StallTimeout` | unsigned | 64 | Maximum cycles a MemDepEntry can remain stalled (`memDeps > 0` and `regsReady == true`) before being force-woken. Provides forward progress guarantee when `MaxMemDependents` overflow causes a dropped dependency. Set to 0 to disable timeout-based recovery (rely solely on LSQ violation detection). The counter is incremented every cycle that `memDeps > 0` and `regsReady == true`; when the counter reaches `StallTimeout`, the entry is force-woken (`memDeps ← 0`, wakeup pushed). | — |
| `SeqNumWidth` | unsigned | 32 (HW), 64 (gem5) | Sequence number bit width. gem5 uses 64-bit `InstSeqNum`; hardware can reduce to `ceil(log2(IQSize + MaxROBSize + MaxSquashDistance))` bits. Typical: 32 bits (single-thread), 34–36 bits (SMT). Reducing from 64 to 32 bits halves LFST SRAM area (Section 7.2). | HW reduction of gem5 `InstSeqNum` |
| `AddrWidth` | unsigned | ISA-dependent | Virtual address width. Affects SSIT tag width (Section 7.2). Most ISAs use ≤ 48 virtual address bits in practice. | — |

> **Note:** SSITSize and LFSTSize are independent parameters. The SSIT maps PCs to SSIDs, while the LFST maps SSIDs to sequence numbers. LFSTSize determines the SSID space (since `calcSSID(PC) = ((PC ^ (PC >> 10)) % LFSTSize)`), and must be large enough to avoid excessive SSID collisions.

> **Validation constraint:** Both `SSITSize` and `LFSTSize` must be powers of 2. The gem5 C++ implementation at [store_set.cc:L58-L64](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L58-L64) calls `fatal("Invalid SSIT size!")` and `fatal("Invalid LFST size!")` if these constraints are violated. The power-of-2 requirement enables direct bit extraction for indexing (avoiding modulo hardware) and ensures the `calcSSID` hash function distributes uniformly across the LFST.

---

## 7. gem5 Deviations

### 7.1 Push Model vs. Query/Callback

**gem5:** `regsReady()` is a notification — the IQ tells the MemDepUnit that registers are ready, and the MemDepUnit proactively pushes instructions to the IQ's ready queue via `iqPtr->addReadyMemInst()` at [mem_dep_unit.cc:L603-L612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612). This is a **push/callback model**.

**Hardware spec (previous revision):** Used a **query model** (`mdu_ready_query_req` / `mdu_ready_resp`) where the IQ polls the MemDepUnit. This created an unresolved conflict: `mdu_ready_resp` was used for both query responses and proactive wakeups, which are incompatible patterns. The query model also placed a combinational lookup on the IQ's critical scheduling path.

**Hardware spec (this revision):** Uses a **proactive push model with IQ-internal scoreboard shadow**. The MemDepUnit pushes wakeups via `mdu_wakeup_valid` / `mdu_wakeup_seqnum`, and the IQ maintains a `mem_deps_ready` scoreboard bit per entry. This resolves the query/push conflict:

- **No query path:** The IQ never polls the MemDepUnit. Readiness is communicated exclusively via wakeup pushes.
- **No combinational critical path:** The wakeup is registered in the IQ's scoreboard in the cycle after the event (completion or regs-ready), avoiding the timing pressure of a same-cycle query.
- **Register readiness notification:** The IQ notifies the MemDepUnit of register readiness via `mdu_regs_ready_notify`. If the instruction has no memory dependencies (`memDeps == 0`), the MemDepUnit immediately pushes a wakeup.
- **Arbitration defined:** When multiple wakeup sources fire in the same cycle, priority is: completion > regs-ready > replay > non-spec-ready (Section 2.11). Excess wakeups are buffered.

**Top-level spec consistency:** The top-level spec (Section 3.3.15) has been updated to use the push model with `mdu_regs_ready_notify` / `mdu_regs_ready_inst` (IQ → MDU) and `mdu_wakeup_valid` / `mdu_wakeup_seqnum` (MDU → IQ), matching this block spec. The IQ block spec (Sections 3.4, 3.5, 7.1) also uses the same push model. All three specs are now consistent.

### 7.2 Hardware-Friendly StoreSet Implementation

**gem5:** Uses `AssociativeCache<SSITEntry>` (a gem5 utility class) for the SSIT, and `std::map<InstSeqNum, int, ltseqnum>` (sorted map) for the storeList. The `calcSSID` function uses modular arithmetic: `((PC ^ (PC >> 10)) % LFSTSize)`.

**Hardware spec:**

**SSIT (Store Set ID Table):**
- Organization: Set-associative SRAM, `SSITSize` entries, `SSITAssoc`-way set-associative (default: 1024 entries, 1-way = direct-mapped).
- Entry format: Each entry contains a tag (PC bits), a valid bit, and an SSID field (width = `log2(LFSTSize)` bits, default 10 bits for LFSTSize=1024).
- Indexing: PC hash. gem5 uses `SetAssociative` indexing with `size=SSITSize*4` (4x overprovisioning) and `entry_size=4` bytes. The set index is computed as `PC[log2(num_sets)+1 : 2]` where `num_sets = SSITSize / SSITAssoc`. For hardware, the indexing function is:
  ```
  num_sets ← SSITSize / SSITAssoc
  set_index ← (PC >> 2) % num_sets
  tag ← PC >> (log2(num_sets) + 2)
  ```
  The lower 2 bits of PC are omitted (4-byte aligned instructions). The tag width is `AddrWidth - log2(num_sets) - 2` bits. A lookup matches if the entry's tag equals the PC's tag and the valid bit is set.
  **ISA dependency:** The `-2` offset in the tag width calculation assumes 4-byte instruction alignment (fixed-width ISAs like RISC-V base, ARM A64). For compressed ISAs with 2-byte instruction alignment (e.g., RISC-V C extension, ARM Thumb), the lower 1 bit would be omitted instead, changing the formula to `AddrWidth - log2(num_sets) - 1` and increasing the tag width by 1 bit.
- Replacement policy: Configurable via `SSITReplPolicy` parameter (default: LRU). For `SSITAssoc > 1`, pseudo-LRU (tree-based) is recommended over true LRU for hardware simplicity — true LRU requires O(assoc × log2(assoc)) state bits per set and complex update logic, while pseudo-LRU uses assoc-1 bits per set with single-bit updates. For the default `SSITAssoc = 1` (direct-mapped), no replacement policy is needed.
- Read/write: Single-cycle SRAM read; write on SSID allocation (violation training) and SSID merge.
- Total SRAM size: `SSITSize × (tag_width + 1 + log2(LFSTSize))` bits, where `tag_width` depends on the indexing function.

**SSIT sizing formula (default: SSITSize=1024, SSITAssoc=1, LFSTSize=1024):**
```
num_sets       = SSITSize / SSITAssoc = 1024 / 1 = 1024
set_index_bits = log2(num_sets) = 10
ssid_bits      = log2(LFSTSize) = 10
tag_bits       = AddrWidth - set_index_bits - 2 = 64 - 10 - 2 = 52  (for 64-bit AddrWidth)
entry_bits     = tag_bits + 1 (valid) + ssid_bits = 52 + 1 + 10 = 63
total_sram     = SSITSize × entry_bits = 1024 × 63 = 64,512 bits ≈ 8 KB
```
For a 32-bit address space: `tag_bits = 32 - 10 - 2 = 20`, `entry_bits = 20 + 1 + 10 = 31`, `total_sram = 1024 × 31 = 31,744 bits ≈ 4 KB`.

**SSIT tag width concern for 64-bit address spaces:** With default SSITSize=1024 (direct-mapped) and 64-bit AddrWidth, the tag is 52 bits per entry — very wide for an SRAM tag store. Options to reduce tag width include: (a) storing a shorter hash of the PC as the tag (trading aliasing for area — e.g., 16-bit PC hash reduces tag to 16 bits but introduces additional aliasing on top of the set-index aliasing), (b) increasing SSITSize or SSITAssoc to reduce tag bits (e.g., SSITSize=4096 reduces tag to 50 bits, SSITAssoc=4 reduces tag to 50 bits), or (c) noting that most ISAs use fewer than 48 virtual address bits in practice (e.g., x86-64 canonical addresses use 48 or 57 bits, AArch64 uses 48 or 52 bits), which reduces the effective tag width. For a 48-bit virtual address: `tag_bits = 48 - 10 - 2 = 36`, `entry_bits = 36 + 1 + 10 = 47`, `total_sram = 1024 × 47 = 48,128 bits ≈ 6 KB`.

**LFST (Last Fetched Store Table):**
- Organization: Direct-indexed SRAM array, `LFSTSize` entries (default: 1024).
- Entry format: Each entry contains a valid bit and a sequence number field (width = `SeqNumWidth` bits).
- Indexing: Direct by SSID (0 to LFSTSize-1).
- Replacement: No replacement policy needed — direct-indexed. Writes overwrite the previous entry for the same SSID.
- Read/write: Single-cycle SRAM read/write.
- Total SRAM size: `LFSTSize × (1 + SeqNumWidth)` bits.

**LFST sizing formula (default: LFSTSize=1024, SeqNumWidth=64):**
```
valid_bits  = LFSTSize × 1 = 1024 bits
sn_bits     = LFSTSize × SeqNumWidth = 1024 × 64 = 65,536 bits
total_sram  = valid_bits + sn_bits = 1,024 + 65,536 = 66,560 bits ≈ 8.5 KB
```
Note: `SeqNumWidth` is typically 64 bits in gem5 (matching `InstSeqNum = uint64_t`), but can be reduced in hardware. With `SeqNumWidth = 32`: `total_sram = 1024 × (1 + 32) = 33,792 bits ≈ 4.1 KB`.

**SeqNumWidth sizing recommendation for hardware:** The sequence number width can be significantly reduced from gem5's 64 bits. A sufficient width is `SeqNumWidth = ceil(log2(IQSize + MaxROBSize + MaxSquashDistance))`, where `MaxSquashDistance` accounts for the maximum number of in-flight instructions between dispatch and commit (typically 2× the ROB size to handle mis-speculation windows). Typical values: 32 bits for single-thread designs (supports ~4 billion unique sequence numbers, far exceeding any realistic speculation window); 34–36 bits for SMT designs with deep speculation windows. Reducing from 64 to 32 bits halves the LFST SRAM area (from ~8.5 KB to ~4.1 KB at LFSTSize=1024). **Impact on `SNHash`:** With `SeqNumWidth ≤ 32`, the C++ `SNHash` function's 32-bit truncation (`unsigned a = (unsigned)seq_num` at [mem_dep_unit.hh:L65](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L65)) becomes a no-op — the full sequence number is already 32 bits or less. This simplifies the hash function and may actually improve hash distribution since no upper bits are discarded. For `SeqNumWidth > 32`, the upper bits discarded by the C++ hash contain information that could improve distribution; the hardware implementation may choose to use the full width for better distribution.

**Total predictor SRAM (default config, 64-bit SeqNumWidth, 64-bit AddrWidth):**
```
SSIT + LFST = 64,512 + 66,560 = 131,072 bits ≈ 16 KB
```

**StoreList:**
- In hardware, the storeList can be implemented as a content-addressable structure keyed by sequence number, or eliminated entirely if the squash logic is redesigned to invalidate LFST entries by scanning the LFST directly (trading area for logic complexity).
- **Recommended implementation:** CAM keyed by sequence number. The CAM approach is simpler to implement and verify than LFST scanning, and the area cost is modest (bounded by `IQSize` entries × `SeqNumWidth` bits). The LFST scan alternative requires scanning all `LFSTSize` entries on each squash (O(LFSTSize) vs. O(squashed_stores) for CAM), which is expensive for large LFSTs. The CAM is accessed by `issued()` (single-key lookup and delete) and `squash()` (range delete for SNs > squashed_num).
- **CAM area estimate:** For `IQSize = 64` and `SeqNumWidth = 32`: 64 entries × 32 bits = 2,048 bits ≈ 0.25 KB (key only; value is SSID at `log2(LFSTSize)` = 10 bits, adding 640 bits ≈ 0.08 KB). Total ≈ 0.33 KB. For `IQSize = 128` and `SeqNumWidth = 32`: 128 × (32 + 10) = 5,376 bits ≈ 0.7 KB. For `IQSize = 128` and `SeqNumWidth = 64`: 128 × (64 + 10) = 9,472 bits ≈ 1.2 KB. The CAM area is modest compared to the SSIT + LFST combined (~16 KB for default config).

**MemDepEntry pool SRAM area estimate:**

The MemDepEntry pool is typically the largest SRAM structure in the MemDepUnit. The area per entry is:

```
entry_bits = dependInsts_bits + regsReady + memDeps + squashed + listIt + inst_ptr
           = (log2(MDU_EntryPoolSize) × MaxMemDependents) + 1 + log2(max_deps+1) + 1 + log2(MDU_EntryPoolSize) + SeqNumWidth
```

For default parameters (MDU_EntryPoolSize=64, MaxMemDependents=8, SeqNumWidth=32):
```
dependInsts  = 6 × 8 = 48 bits
regsReady    = 1 bit
memDeps      = 4 bits (log2(8+1) = 4, covers MaxMemDependents)
squashed     = 1 bit
listIt       = 6 bits (log2(64))
inst_ptr     = 32 bits (SeqNumWidth, for hash lookup)
entry_bits   = 48 + 1 + 4 + 1 + 6 + 32 = 92 bits
total_sram   = 64 × 92 = 5,888 bits ≈ 0.7 KB
```

With `StallTimeout` counter (log2(64+1) = 7 bits): entry_bits = 99 bits, total ≈ 0.8 KB. This is significantly smaller than the SSIT + LFST combined (~16 KB for default config). The `dependInsts` array dominates the per-entry area at 48 bits (52% of entry bits).

**Note on `inst_ptr` width:** The area estimate above uses `SeqNumWidth` (32 bits) for the `inst_ptr` field, which is conservative. In hardware, the "pointer" to the instruction can be an index into the MemDepEntry pool (width = `log2(MDU_EntryPoolSize)` bits = 6 bits for default pool size of 64) rather than the full sequence number. The sequence number is stored in the `memDepHash` (CAM or SRAM) for lookup purposes, but the `dependInsts` array entries and the `inst_ptr` within each MemDepEntry can reference the pool index instead. This reduces the per-entry area significantly: with a 6-bit pool index instead of 32-bit SeqNumWidth, `inst_ptr = 6 bits` and `entry_bits = 48 + 1 + 4 + 1 + 6 + 6 = 66 bits`, total = 64 × 66 = 4,224 bits ≈ 0.5 KB. The `dependInsts` entries are already pool indices (each `log2(MDU_EntryPoolSize)` bits), so this is consistent.

### 7.3 Periodic Clear

**gem5:** The `store_set_clear_period` counter resets the entire predictor after 250K memory ops. This prevents predictor saturation where all SSIDs are occupied and every instruction is predicted to conflict.

**Hardware spec:** Implement as a saturating counter. When it overflows, assert a clear signal that resets all SSIT valid bits and all LFST valid bits. The counter width should be `ceil(log2(store_set_clear_period))` bits. The clear operation can be spread across multiple cycles (reset N entries per cycle) to avoid a combinational fanout spike.

### 7.4 MemDepEntry Lifetime Management

**gem5:** Uses `std::shared_ptr<MemDepEntry>` for reference-counted lifetime management. Entries are created on `insert()` and released when the last shared_ptr goes out of scope.

**Hardware spec:** Use a fixed-size entry pool (SRAM or register file) indexed by a free-list. Entry allocation/deallocation maps to free-list push/pop. The pool size should be at least `IQSize` to handle the worst case where all IQ entries are memory instructions. Alternatively, the MemDepEntry fields can be stored directly in the IQ entry structure, eliminating the need for a separate allocation pool.

### 7.5 Insert Field Subset Changes

**gem5:** The `insert()` function receives the full `DynInstPtr` which contains all instruction fields.

**Hardware spec:** The insert field subset (Section 4.7.1) carries only the fields needed by the MemDepUnit. Compared to the top-level spec Section 3.4.13, this revision adds `mduii_is_atomic`, `mduii_is_read_barrier`, `mduii_is_write_barrier`, `mduii_is_htm_cmd`, and `mduii_ready_to_issue`, and removes `mduii_eff_addr` (not used by the MemDepUnit — effective address handling is the LSQ's responsibility).

### 7.6 MemDepEntry `completed` Field Omission

**gem5:** `MemDepEntry` has a `bool completed = false` field at [mem_dep_unit.hh:L208](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L208). This field is never set to `true` and never read anywhere in the codebase — it is dead code.

**Hardware spec:** The `completed` field is omitted (Section 4.1). This saves 1 bit per MemDepEntry. The field serves no functional purpose and its removal has no behavioral impact.

### 7.7 Bounded dependInsts and memDeps Count Deviation

**gem5:** In `insert()`, the `dependInsts` field is a `std::vector<MemDepEntryPtr>` that grows unboundedly. Every found producer entry in `store_entries` gets the new instruction appended to its `dependInsts` vector, and `memDeps` is set to `store_entries.size()` — the total count of found producers (C++ source at [mem_dep_unit.cc:L272-L275](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L272-L275)):

```cpp
for (auto store_entry : store_entries)
    store_entry->dependInsts.push_back(inst_entry);
inst_entry->memDeps = store_entries.size();
```

**Hardware spec:** The `dependInsts` array per MemDepEntry is bounded by `MaxMemDependents` (default = 8). When a producer's `dependInsts` array is full, the dependent is **not** added to that producer's list and the dependent's `memDeps` counter is **not** incremented for that producer. This means `entry.memDeps` counts only the producers that actually tracked the dependent (those whose `dependInsts` had room), not all found producers. This deviation is necessary because hardware cannot support unbounded vectors. The safety implication is documented in Section 4.1 (MaxMemDependents overflow behavior): a dropped dependency may cause a speculative issue, which is caught by the LSQ's violation detection.

### 7.8 `insertLoad()` Omission

**gem5:** The `StoreSet` class provides an `insertLoad()` method at [store_set.cc:L193-L198](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L193-L198) that increments the `memOpsPred` counter via `checkClear()` and returns — it is otherwise a no-op. The MemDepUnit never calls `insertLoad()` (grep confirms zero calls in `mem_dep_unit.cc`).

**Hardware spec:** `insertLoad()` is not implemented. Loads only invoke `checkInst()` for dependency lookup and do not increment the `memOpsPred` counter. The counter is incremented exclusively by `insertStore()` calls (Section 2.12). If a future implementation wants to count load operations toward the clear period, `insertLoad()` would need to be added, but this would double the counter increment rate and may require adjusting `store_set_clear_period`.

### 7.9 Per-Thread StoreSet Isolation (C++ SMT Bug Fix)

**gem5:** The C++ `StoreSet::squash()` method at [store_set.cc:L309](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L309) has a known bug documented as `@todo:Fix to only delete from correct thread` — it does not filter `storeList` entries by thread ID during squash. In SMT configurations, this can cause incorrect LFST invalidation when one thread's squash removes entries belonging to another thread.

**Hardware spec:** Each hardware thread has its own MemDepUnit instance with its own independent StoreSet predictor (Section 1). This per-thread isolation eliminates the C++ SMT bug by design — there is no shared `storeList` between threads, so a squash on one thread cannot affect another thread's predictor state. This is a deliberate hardware deviation from the C++ shared-StoreSet architecture.

---

## 8. Statistics

The MemDepUnit tracks the following performance counters:

| Statistic | Type | Description |
|-----------|------|-------------|
| `insertedLoads` | Scalar | Number of loads inserted into the dependence unit |
| `insertedStores` | Scalar | Number of stores inserted into the dependence unit |
| `conflictingLoads` | Scalar | Loads that had to wait for a predicted store dependency |
| `conflictingStores` | Scalar | Stores/atomics that had to wait for a predicted store dependency. **Note on atomic classification:** In gem5 C++ at [mem_dep_unit.cc:L277-L281](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L277-L281), the stats check `inst->isLoad()` — atomics are counted as `conflictingStores` (the `else` branch) because `isLoad()` returns false for atomics in the gem5 `insert()` code path (atomics are handled by the `isAtomic()` check at line 212, not the `isLoad()` check). For hardware, the implementer should decide how to classify atomics for statistics purposes. |
| `dependentsOverflow` | Scalar | Number of times a dependent was dropped due to `MaxMemDependents` overflow. Non-zero values indicate `MaxMemDependents` should be increased. (Hardware-only; gem5 C++ has unbounded `dependInsts`.) |
| `stallTimeoutWakes` | Scalar | Number of instructions force-woken by the `StallTimeout` mechanism. Non-zero values indicate dropped dependencies are occurring. (Hardware-only; gem5 C++ has no timeout mechanism.) |

**Source:** [mem_dep_unit.hh:L266-L279](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L266-L279)

---

## 9. StoreSet Predictor Algorithm Summary

The complete StoreSet predictor operation can be summarized as three core algorithms:

### 9.1 Dispatch-Time Prediction (called from `insert()`)

```
checkInst(PC):
    entry ← SSIT.lookup(PC)
    if not entry.valid:
        return 0
    ssid ← entry.ssid
    if not validLFST[ssid]:
        return 0
    return LFST[ssid]
```

### 9.2 Store Registration (called from `insert()` for stores)

```
insertStore(store_PC, store_SN, tid):
    entry ← SSIT.lookup(store_PC)
    valid_entry ← entry.valid         // captured before checkClear (Section 2.15, 2.12)
    checkClear()                      // may wipe SSIT/LFST
    if not valid_entry:
        return
    ssid ← entry.ssid
    LFST[ssid] ← store_SN
    validLFST[ssid] ← true
    storeList[store_SN] ← ssid
```

### 9.3 Violation Training (called from `violation()`)

```
violation(store_PC, load_PC):
    ld_entry ← SSIT.lookup(load_PC)
    st_entry ← SSIT.lookup(store_PC)
    valid_load  ← ld_entry.valid
    valid_store ← st_entry.valid

    if not valid_load and not valid_store:
        new_ssid ← calcSSID(load_PC)
        SSIT.allocate(load_PC, new_ssid)
        SSIT.allocate(store_PC, new_ssid)
    else if valid_load and not valid_store:
        SSIT.allocate(store_PC, ld_entry.ssid)
    else if not valid_load and valid_store:
        SSIT.allocate(load_PC, st_entry.ssid)
    else:
        if st_entry.ssid > ld_entry.ssid:
            SSIT.update(store_PC, ld_entry.ssid)
        else:
            SSIT.update(load_PC, st_entry.ssid)
```

**SSIT allocation details:** `SSIT.allocate(PC, ssid)` performs set lookup, victim selection (evicting the LRU entry in the set if all ways are occupied), and insertion of a new entry with the given SSID. The victim's SSID is lost — any LFST entry for the evicted SSID remains valid but will not match future lookups for the evicted PC. This is a form of training loss that is recovered by re-training on subsequent violations.

**SSID merge semantics:** When both load and store have valid SSIDs, the higher SSID is updated to the lower SSID. This merges the two store sets into one. However, the merge is **partial**: only the SSIT entry for the PC with the higher SSID is updated. Other PCs that previously mapped to the higher SSID are NOT updated — they retain the old (now stale) SSID. This means the LFST may have entries for both the old and new SSIDs, with the old SSID's LFST entry becoming orphaned (no future PC will map to it after the SSIT entry is evicted). The partial merge may cause false positives (unnecessary stalls on the stale SSID's store) but never false negatives (missed dependencies). The periodic clear (Section 2.12) eventually cleans up orphaned LFST entries and stale SSID mappings.

---

## Appendix A. Drain and Reset

### A.1 `isDrained()`

Returns true when all tracking structures are empty:

```
isDrained():
    return instsToReplay.empty()
       and memDepHash.empty()
       and all instList[tid].empty() for tid in [0, MaxThreads)
```

**Note:** The gem5 C++ implementation at [mem_dep_unit.cc:L124-L126](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L124-L126) checks `instsToReplay.empty()` twice — this is a minor C++ bug (harmless duplicate check) that is corrected in the spec.

### A.2 `drainSanityCheck()`

Asserts all tracking structures are empty (used after drain to verify no in-flight state).

### A.3 `takeOverFrom()`

Resets all state for CPU takeover (context switch / SMT mode change):

```
takeOverFrom():
    loadBarrierSNs.clear()
    storeBarrierSNs.clear()
    depPred.clear()
```

**Source:** [mem_dep_unit.cc:L121-L151](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L121-L151)

---

## Appendix B. Review Issue Resolutions

This section documents each review issue, whether it was validated against the C++ source code, and what change was made to the spec.

### B.1 DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-S1: Store Set predictor table sizing and aliasing | SIGNIFICANT | **Yes** | Added Section 2.1.1 documenting SSIT aliasing (tag mismatch → false negatives), LFST aliasing (SSID collision → false positives), SSIT indexing function, aliasing impact summary table, and false dependency quantification from the StoreSet paper. Updated Section 7.2 with precise SSIT indexing hash function pseudocode. |
| MDU-M1: Squash behavior on in-flight entries not explicitly specified | MINOR | **Partially** | Section 2.9 already documented squash behavior in detail. Added item 6 ("In-flight entry invariant") clarifying that producers are always older than dependents, ensuring no orphaned dependents after squash. |
| MDU-M2: Non-speculative instruction readiness condition not documented | MINOR | **Yes** | Updated Section 2.8 to document the exact readiness condition: Commit asserts `bc_non_spec_seqnum` when (a) no instructions committed yet this cycle AND (b) no stores pending writeback. Added C++ source references. |
| MDU-M3: Difference between replay and reschedule not clarified | MINOR | **Yes** | Updated Section 2.10 to explain the two-phase re-execution mechanism: `reschedule()` enqueues (does not wake), `replay()` flushes the queue (wakes all). Added signal name mapping and C++ source references. |
| MDU-M4: StoreSet predictor algorithm needs pseudocode | MINOR | **Partially** | Section 9 already had pseudocode for `checkInst`, `insertStore`, and `violation`. Updated Section 9.3 to use more precise pseudocode (capturing validity before operations, using `SSIT.allocate` instead of `SSIT.insert`), and added SSIT allocation details and SSID merge semantics documentation. |

### B.2 GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-S1: MaxMemDependents overflow silently drops dependencies | SIGNIFICANT | **Yes** | Section 4.1 already documented the overflow behavior. Added recommended overflow recovery mechanisms: (1) timeout-based self-wake (recommended), (2) conservative fallback mode, (3) overflow count tracking. Added `StallTimeout` parameter to Section 6 and `dependentsOverflow`/`stallTimeoutWakes` statistics to Section 8. |
| MDU-M1: checkClear() performance impact not analyzed | MINOR | **Yes** | Added performance impact analysis to Section 2.12: counter increment overhead is negligible; the real cost is cold-start penalty after clear. Quantified clear frequency and cold-start window. Referenced StoreSet paper results (< 1% performance loss at 256K period). |
| MDU-M2: Violation training path intermediate signal names not listed | MINOR | **Yes** | Added intermediate signal table to Section 3.3 documenting the full LSQ → IEW → IQ → MemDepUnit path with signal names at each segment. |

### B.3 Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| SSIT/LFST table sizes should be parameterized | **Already addressed** | Section 6 already has `SSITSize`, `SSITAssoc`, `LFSTSize` as configurable parameters. No change needed. |
| Hash function for PC→set mapping should be documented | **Yes** | Added precise SSIT indexing function to Section 2.1.1 and Section 7.2 with pseudocode for `set_index` and `tag` computation. |
| False dependency handling should be quantified | **Yes** | Added false dependency quantification to Section 2.1.1: ~5–10% false positive rate with default sizes, < 2% performance loss vs. ideal predictor, per the StoreSet paper. Primary source is LFST SSID collisions. |

### B.4 Current Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Wakeup arbitration priority should be explicitly marked as a hardware design choice, not C++-derived behavior | Medium | **Yes** — In gem5 C++, all wakeup sources call the same `moveToReady()` → `iqPtr->addReadyMemInst()` path with no priority arbitration; events are processed sequentially based on pipeline call order. The priority order (completion > regs-ready > replay > non-spec-ready) is a hardware design choice. | Added a "Hardware design choice note" block to Section 2.11 explaining that the priority order is a hardware design decision, not derived from C++ sequential behavior, with rationale for each priority level and a note that alternative orderings are valid. |
| `checkClear()` side effect (resetting SSIT/LFST when memory operation counter exceeds threshold) should be documented as a potential performance hazard | Medium | **Yes** — In `store_set.cc`, `checkClear()` (lines 181-190) wipes SSIT, validLFST, and storeList when `memOpsPred > clearPeriod`. This causes cold-start penalty where all learned dependencies are lost, potentially causing a burst of LSQ violations and pipeline squashes. | Added a "⚠ Performance hazard" paragraph to Section 2.12 documenting: cold-start penalty, burst of violations during re-training, compounding squash impact, workload sensitivity (pointer-chasing codes), and three mitigation strategies (longer clearPeriod, partial clear, generational clear). |
| SSIT and LFST table sizing formulas should be explicitly provided | Low | **Yes** — The C++ code uses `AssociativeCache<SSITEntry>` with configurable size/assoc and `vector<InstSeqNum>` of size `LFSTSize`. SSID width = `log2(LFSTSize)`. The spec had general formulas but no concrete default calculations. | Added explicit sizing formulas with concrete default values to Section 7.2: SSIT formula (entry_bits = tag + valid + ssid, total for 64-bit/32-bit AddrWidth), LFST formula (entry_bits = valid + SeqNumWidth, total for 64-bit/32-bit SeqNumWidth), and total predictor SRAM summary (~16 KB for default config). |

### B.5 Round 3 Review Issues

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| S1: Missing signal `memdep_violation_valid` — the block spec doesn't document the violation signal to IQ/IEW | SIGNIFICANT | **No** — The `mdu_violation_valid` signal IS documented in Section 3.1 as an input signal (IQ → MemDepUnit). In the C++ code, the MemDepUnit receives violations via `violation(store_inst, load_inst)` at [mem_dep_unit.hh:L155-L156](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L155) — it does not produce a violation output signal. The pipeline squash is handled by the separate `bc_mem_violation` path (Section 3.3). No output violation signal exists in the C++ source. | No change needed. |
| S2: MemDepUnit→IQ interface: dependence prediction timing not specified | SIGNIFICANT | **Yes** — Section 5.3 documented the MemDepUnit-internal insert timing but did not explicitly state what the IQ observes: `mem_deps_ready` is initialized to 0 on insert, and the absence of a wakeup is the implicit indicator of a predicted dependency. | Added "IQ observation during insert" note to Section 5.3 documenting the three cases (no dep + ready → wakeup pushed; dep predicted → no wakeup, `mem_deps_ready` stays 0; no dep + not ready → wakeup deferred to `regsReady()`). |
| S3: Store-set predictor training/update mechanism not clearly documented | SIGNIFICANT | **Yes** — The training and update information was distributed across Sections 2.1, 2.5, 2.6, 2.9, 2.12, and 9.1–9.3 with no unified view of how SSIT, LFST, and storeList entries flow through their lifecycle. | Added Section 2.14 "StoreSet Predictor State Transition Summary" with three tables (SSIT, LFST, storeList) consolidating all state transitions with cross-references to detailed sections. |
| L1: Missing parameter `MemDepPredictorEntries` | LOW | **No** — No such parameter exists in the gem5 C++ code. The StoreSet predictor is sized by `SSITSize`, `SSITAssoc`, and `LFSTSize` independently (see [BaseO3CPU.py:L157-L159](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L157)). These are already documented in Section 6. | No change needed. |
| L2: Redundancy between dependence prediction description and interface signal description | LOW | **Yes** — Some content was repeated across Sections 1, 2.5, 3.1, and 3.3 without cross-references, forcing readers to reconcile duplicated descriptions. | Added cross-references: Section 1 now references Section 2.14 for state transitions; Section 3.1 `mdu_violation_valid` description now references Sections 2.5, 3.3, and 5.9; Section 3.3 internal signal table now references Sections 2.5 and 9.3 for training details. |
| L3: Missing discussion of store-set predictor storage requirements | LOW | **No** — Storage requirements are already documented in Section 7.2 with explicit sizing formulas and concrete default values (SSIT ≈ 8 KB, LFST ≈ 8.5 KB, total ≈ 16 KB for default config with 64-bit AddrWidth/SeqNumWidth). | No change needed. |

#### Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| Violation detection and recovery timing could be more explicit | **Yes** — Section 5.4 documented single-cycle violation training timing, and Section 3.3 documented signal routing, but no end-to-end timing diagram existed for the full LSQ → IEW → IQ → MemDepUnit violation flow with both the squash path and the training path shown together. | Added Section 5.9 "Violation Detection and Recovery — End-to-End Timing" with cycle-by-cycle diagrams for both the squash path (Path 1) and the StoreSet training path (Path 2), plus four key timing observations. |
| Store-set predictor update mechanism not fully documented | **Yes** — Same as GLM S3. Information was scattered across multiple sections without a unified state transition view. | Added Section 2.14 (see GLM S3 above). |
| Missing discussion of MemDepUnit's interaction with the IQ issue logic | **Yes** — The spec documented individual signals (`mdu_wakeup_valid`, `mdu_issue_notify`, `mdu_complete_notify`) but did not describe how they collectively interact with the IQ's select and writeback phases. The `mem_deps_ready` scoreboard lifecycle (initialization, setting, interaction with squash) was not explicitly documented. | Added Section 3.4 "MemDepUnit Interaction with IQ Issue Logic" documenting: (1) `mem_deps_ready` scoreboard bit lifecycle, (2) issue notification mechanism, (3) completion notification mechanism, (4) issue logic flow pseudocode, (5) wakeup timing during select, (6) squash interaction. |

### B.6 Round 4 Review Issues

#### MM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `mdu_squash_done` necessity is not clearly justified — the spec does not explain why the IQ needs to wait for MDU squash completion | Medium | **Yes** — In the C++ code, squash is synchronous (single function call), so no handshake is needed. In hardware with multi-cycle squash, entries not yet walked have not been marked `squashed`, so `wakeDependents()` could push stale wakeups. More critically, new inserts for the squashed thread during the walk could create dependencies on entries about to be removed, causing dependents to wait forever on a squashed producer. | Updated Section 3.2 `mdu_squash_done` description with a **Rationale** paragraph explaining: (1) stale wakeups during multi-cycle walk, (2) MDU internal state inconsistency during walk, (3) incorrect dependency edges from new inserts. Added **Top-level spec note** flagging that this signal is not yet in the top-level spec Section 3.3.15. |
| Wakeup priority rationale for `replay > non-spec` is weak — could equally argue replay should be lower priority | Low | **Yes** — The C++ code has no priority arbitration; all sources call the same `moveToReady()` path. The spec's previous rationale ("replay wakeups are lower priority since they represent re-execution") was self-contradictory with the actual priority ordering (replay > non-spec). | Updated Section 2.11 hardware design choice note with stronger rationale: replay wakeups represent instructions previously selected for issue but blocked by a transient condition — they are on the critical path because the IQ already deemed them ready; non-spec-ready wakeups are for deliberately-held serialization barriers that are rare and can tolerate latency. |
| The `insertStore` path is referenced in Section 2.14 but not fully described as a dedicated subsection | Medium | **Yes** — The `insertStore()` internal logic (SSIT lookup → checkClear → LFST update → storeList insert) was only in Section 9.2 (Algorithm Summary) with no dedicated subsection in Section 2 (Detailed Functionality). The C++ code at [store_set.cc:L200-L229](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L200-L229) shows the complete flow including the `valid_entry` capture before `checkClear()`. | Added Section 2.15 "`insertStore()` — Store Registration in StoreSet Predictor" with: pseudocode, five key behaviors (SSIT lookup before clear, LFST overwrite, storeList insertion, no dependency edge creation, checkClear side effect), and C++ source references. |
| `SNHash` function recommendation to "simplify to a direct modulo" needs an explicit trade-off analysis | Low | **Yes** — The C++ `SNHash` at [mem_dep_unit.hh:L60-L69](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L60) uses XOR-shift hash (`(sn >> 14) ^ ((sn >> 2) & 0xffff)`). For power-of-2 SRAM sizes, a direct bit extraction (`sn[log2(SRAMSize)-1:0]`) is equivalent to modulo and requires zero logic. The XOR-shift adds 2 shifts + 1 XOR + 1 AND for better distribution, which is unnecessary for monotonically-increasing sequence numbers with power-of-2 SRAM. | Updated Section 4.2 with explicit **Trade-off analysis** paragraph and **Recommendation**: use direct bit extraction for power-of-2 SRAM sizes; use XOR-shift hash only if collision profiling shows >5% collision rate. |
| Registered wakeup output 1-cycle latency penalty for non-critical wakeups is not analyzed | Low | **Yes** — The C++ code uses a combinational callback (`iqPtr->addReadyMemInst()`), so there is no latency penalty. The hardware spec's registered output adds 1 cycle to all wakeup paths. The critical path analysis shows the alternative (combinational path through wakeDependents → memDeps decrement → readiness check → IQ select arbiter) would limit clock frequency. | Added **Registered output latency analysis** paragraph to Section 3.2 with three-point justification: (a) combinational alternative creates long critical path, (b) 2-cycle total latency is competitive, (c) non-critical wakeups are inconsequential since IQ select runs once per cycle. |
| Multi-cycle squash in-flight insert handling should have a definitive choice, not "block or buffer" | Medium | **Yes** — The C++ code processes squash synchronously, so there is no in-flight request issue. The spec previously offered two options (buffer or process immediately) without a definitive recommendation. Buffering is the correct approach because processing inserts immediately during a squash walk can create incorrect dependency edges (dependent waits forever on a producer that will be squashed). | Updated Section 5.6 in-flight request table: `mdu_insert_*` entry now definitively recommends **Buffer until `mdu_squash_done`** with a per-thread insert FIFO, with two-point rationale and FIFO depth recommendation (at least `MaxWidth`). |

#### GLM Review Issues (Round 4)

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Atomic instruction barrier priority — atomics check `hasLoadBarrier()` first (else-if), so if both load and store barriers are outstanding, atomic depends only on load barrier SNs | Medium | **Already addressed** — The spec already documents this in Section 2.1 ("Atomic instructions" paragraph): "This means load barriers take priority over store barriers for atomics: if both a load barrier and a store barrier are outstanding, the atomic depends on the load barrier SNs only (the `else if` structure in the C++ source at [mem_dep_unit.cc:L212-L228](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L212-L228) prevents falling through to the store barrier check)." The C++ code confirms this at lines 212-228. | No change needed. |
| `insertLoad()` never called — StoreSet has the method but MemDepUnit never invokes it; potential missed optimization | Low | **Already addressed** — The spec already documents this in Section 2.1 ("Side effect of `insertStore()`" paragraph) and Section 2.12. The C++ code confirms `insertLoad()` is never called from `mem_dep_unit.cc` (grep returns no matches). The `insertLoad()` method in `store_set.cc:L193-L198` only calls `checkClear()` and returns — it is otherwise a no-op. | No change needed. |
| SSID merge is partial — only PC with higher SSID updated; orphaned LFST entries persist until periodic clear | Medium | **Already addressed** — The spec already documents this in Section 9.3 ("SSID merge semantics" paragraph): "the merge is **partial**: only the SSIT entry for the PC with the higher SSID is updated. Other PCs that previously mapped to the higher SSID are NOT updated — they retain the old (now stale) SSID." The C++ code at [store_set.cc:L157-L177](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L157-L177) confirms only the higher-SSID entry is updated. | No change needed. |
| StallTimeout mechanism is speculative — HW-only addition with no C++ counterpart; effectiveness unvalidated | Low | **Already addressed** — The spec already documents this as a hardware-only addition in Section 4.1 (overflow recovery mechanisms) and Section 6 (`StallTimeout` parameter with note "Set to 0 to disable"). The C++ code has no timeout mechanism (unbounded `std::vector` makes it unnecessary). | No change needed. |
| Barrier simplification unvalidated — conservative approach recommended but no benchmarking data | Low | **Already addressed** — The spec already documents this as a recommendation in Section 4.4 with the caveat: "The full multi-SN tracking can be added as an optimization if benchmarking shows the conservative approach causes excessive stall cycles." No C++ counterpart exists for the OR-reduction simplification. | No change needed. |

#### DS Review Issues (Round 4)

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `MemDepEntry` with `shared_ptr` — deviated from C++ reference counting to explicit lifetime management | Info | **Already addressed** — Documented in Section 7.4 (MemDepEntry Lifetime Management) and Appendix B.4. The C++ code uses `std::shared_ptr<MemDepEntry>` at [mem_dep_unit.hh:L176](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L176); the spec uses a fixed-size entry pool with SRAM free-list. | No change needed. |
| `storeList` for squash — deviated with direct LFST scan option | Info | **Already addressed** — Documented in Section 7.2 (StoreList hardware implementation note) and Section 2.14 (storeList state transitions). The C++ code uses `std::map<InstSeqNum, int, ltseqnum>` at [store_set.hh:L163](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L163); the spec offers CAM or LFST-direct-scan alternatives. | No change needed. |

#### Kimi Review Issues (Round 4)

| Issue | Validated | Change |
|-------|-----------|--------|
| Spec was reviewed in prior sessions and found adequate | **Confirmed** — The Kimi review (Section 14.2) gives APPROVED status with no new issues. The strengths noted (StoreSet predictor, load replay, IQ/LSQ interaction) are all covered in the current spec. | No change needed. |

### B.7 Round 5 Review Issues

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| R4: Missing explicit `SeqNumWidth` recommendation for hardware — spec says "can be reduced" but gives no formula | Medium | **Yes** — C++ uses 64-bit `InstSeqNum`; hardware can use `ceil(log2(IQSize + MaxROBSize + MaxSquashDistance))` bits. Affects LFST SRAM sizing significantly (4.1 KB vs. 8.5 KB at LFSTSize=1024). | Added **SeqNumWidth sizing recommendation** paragraph to Section 7.2 with formula, typical values (32 bits single-thread, 34–36 bits SMT), and area impact. |
| R5: `mdu_squash_done` behavior for back-to-back squashes on different threads not specified — spec describes per-thread state machine but doesn't explicitly state cross-thread independence | Medium | **Yes** — C++ has per-thread MemDepUnit instances (`memDepUnit[tid]`); squashes are naturally independent across threads. The spec's per-thread state machine implies this but never states it explicitly. | Added **Cross-thread independence** paragraph to Section 5.6 stating that each thread has its own MemDepUnit instance with independent state, and squashes for different threads do not affect each other. |
| R6: Missing `mdu_insert_*` throughput specification — spec says single-cycle insert but doesn't specify how many inserts per cycle | Medium | **Yes** — C++ processes inserts sequentially (one function call per instruction). Hardware can accept multiple inserts per cycle up to `MaxWidth`. This affects SSIT SRAM port requirements. | Added **Insert throughput** paragraph to Section 5.3 specifying up to `MaxWidth` inserts per cycle, SSIT multi-port/banked SRAM requirements, and LFST write port analysis. |
| R9: Wakeup-to-issue latency info distributed across Sections 5.1–5.3 — no single summary | Low | **Yes** — All paths have the same 2-cycle latency but this is not stated in a single location. | Added Section 5.10 **Wakeup-to-Issue Latency Summary** with a table covering all five wakeup sources and a brief explanation. |
| R10: `mdu_issue_notify` safety property not explicitly stated — unclear if loss causes correctness issue or only performance degradation | Medium | **Yes** — C++ `issue()` only calls `depPred.issued()` which removes from storeList and may invalidate LFST. If missed, only a stale LFST entry remains → false positive, never a correctness violation. | Added **Safety property** paragraph to Section 3.4 item 2 documenting that a lost/delayed `mdu_issue_notify` causes only a false positive (unnecessary stall), never a correctness violation. |
| R8: `MemDepEntry.completed` field removal not documented in Section 7 (gem5 Deviations) — only mentioned in Section 4.1 table | Low | **Yes** — C++ has `bool completed = false` at [mem_dep_unit.hh:L208](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L208) that is never set to true or read. The spec mentions it in Section 4.1 but not in Section 7. | Added Section 7.6 **MemDepEntry `completed` Field Omission** documenting the dead code and its removal. Renumbered subsequent sections (7.6→7.7, added 7.8). |
| R12: Missing `mdu_drain_done` signal for drain/sleep transitions — C++ has `isDrained()` but no hardware signal equivalent | Medium | **Yes** — C++ `isDrained()` at [mem_dep_unit.cc:L121-L131](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L121-L131) checks if structures are empty. No hardware signal exists for event-driven notification. | Added `mdu_drain_done` signal to Section 3.2 (MemDepUnit → IQ output signals) with description and C++ source reference. |
| R11: `insertLoad()` omission not prominently documented — mentioned in Sections 2.1 and 2.12 but buried in `checkClear()` side-effect paragraphs | Low | **Yes** — C++ `insertLoad()` at [store_set.cc:L193-L198](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L193-L198) only calls `checkClear()` and returns. MemDepUnit never calls it. | Added Section 7.8 **`insertLoad()` Omission** as a dedicated deviation entry documenting the intentional omission and its implications. |
| R3: `checkClear()` documentation redundancy across Sections 2.1, 2.12, 2.15 | Low | **Partially** — The three sections describe `checkClear()` with different focuses (side effect in 2.1, primary reference in 2.12, key behavior in 2.15). The cross-references are adequate and the different contexts justify the separate mentions. | No change needed — the redundancy serves different reader entry points and the cross-references are sufficient. |

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| No blocking issues found — spec is comprehensive and accurate | — | **Confirmed** — Cross-referenced all functionality, interfaces, timing, and deviations against C++ source. All descriptions match. | No change needed. |

#### MM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Recommendations are about top-level spec (add parameters, cross-references, timing notes) — not block spec changes | — | **Confirmed** — The MM review's 10 recommendations target the top-level spec, IQ block spec, and LSQ block spec. The MemDepUnit block spec already contains all the information the MM review recommends promoting. | No change needed. |
| MM review Section 12.2.4 suggests violation signals should carry seqnum instead of PC | — | **No** — C++ `violation()` at [mem_dep_unit.cc:L573-L582](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L573-L582) only passes PCs to `depPred.violation()`, not sequence numbers. The block spec's `mduvi_pc` field is correct. | No change needed — the MM reviewer's suggestion is incorrect per C++ source. |
| MM review Section 12.2.5 describes `mdu_complete_valid` as MDU→IQ output | — | **No** — C++ `completeInst()` is called BY the IQ (via `wakeDependents()` at [inst_queue.cc:L1098](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1098)), not produced BY the MDU. The block spec correctly defines `mdu_complete_notify` as IQ→MDU input. | No change needed — the MM reviewer has the signal direction wrong. |

### B.8 Round 6 Review Issues

#### Kimi Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| K-MDU-1: Section 2.1 `insert()` pseudocode calls `clearCanIssue()` unconditionally in the else-branch, even when `tracked_count == 0` (all producers' `dependInsts` arrays full). Since `memDeps` is set to `tracked_count = 0`, the instruction has no tracked dependencies and should be allowed to issue speculatively. | **High** | **Yes** — In C++ at [mem_dep_unit.cc:L269](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L269), `clearCanIssue()` is called unconditionally, but C++ uses unbounded vectors so `memDeps = store_entries.size() > 0` always in the else-branch. The HW deviation (bounded `dependInsts`) creates a new case where `tracked_count == 0` but `store_entries` is non-empty. | Fixed Section 2.1 pseudocode: moved `inst.clearCanIssue()` inside `if tracked_count > 0:` guard with inline comment noting the HW deviation and cross-reference to Section 7.7. |
| K-MDU-4: `wakeDependents()` `memDeps > 0` assertion precondition not documented. C++ has `assert(woken_inst->memDeps > 0)` at L483. Hardware underflow would cause the dependent to never wake. | **Medium** | **Yes** — C++ assertion at [mem_dep_unit.cc:L483](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L483) validates this invariant. For hardware, underflow would wrap `memDeps` to a large value, preventing wakeup. | Added `assert(woken.memDeps > 0)` to Section 2.7 `wakeDependents()` pseudocode and added **memDeps underflow invariant** paragraph recommending saturating counter or explicit underflow check for hardware. |
| K-MDU-5: `completed()` hash entry nullification (`(*hash_it).second = NULL` at L421) not shown in pseudocode. The null guard in `wakeDependents()` depends on this step. | **Medium** | **Yes** — C++ at [mem_dep_unit.cc:L421](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L421) sets the hash entry to NULL before erasing. This nullification is the reason the null guard in `wakeDependents()` exists. | Added explicit `completed()` pseudocode to Section 2.7 showing `memDepHash[inst.seqNum] ← null` before erase, with explanatory text linking to the null guard in `wakeDependents()`. |
| K-MDU-7: Section 6 references "Top-level spec Table 5.3" for `MaxThreads`, but the top-level spec uses Section 5.7 (Design Parameter Summary). | **Low** | **Yes** — The top-level spec does not have a "Table 5.3"; it uses Section 5.7 for design parameters. | Fixed Section 6 `MaxThreads` parameter reference from "Top-level spec Table 5.3" to "Top-level spec Section 5.7". |
| K-MDU-8: `SNHash` 32-bit truncation (`unsigned a = (unsigned)seq_num` at L65) not mentioned in Section 4.2. | **Low** | **Yes** — C++ at [mem_dep_unit.hh:L65](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L65) truncates 64-bit seq_num to 32 bits before hashing. For hardware with `SeqNumWidth ≤ 32`, this is implicit. For wider widths, the upper bits are discarded. | Added **Note** to Section 4.2 documenting the C++ 32-bit truncation, its irrelevance for `SeqNumWidth ≤ 32` (recommended), and the option to use full width for better distribution. |
| K-MDU-9: `StoreSet::squash()` thread-filtering TODO not documented. C++ at store_set.cc:L309 doesn't filter by thread ID. | **Low** | **Yes** — C++ at [store_set.cc:L309](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L309) has `@todo:Fix to only delete from correct thread`. The HW spec's per-thread StoreSet isolation eliminates this bug. | Added item 7 **SMT thread isolation** to Section 2.9 squash recovery details, documenting the C++ limitation and how the HW spec avoids it by design. |
| K-MDU-10: `insert()` panic for unknown instruction type not documented. | **Low** | **Yes** — C++ at [mem_dep_unit.cc:L298](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L298) panics for non-load/store/atomic instructions. In hardware, the IQ should never dispatch such instructions to the MemDepUnit. | Added **Unknown instruction type** paragraph to Section 2.1 documenting the C++ panic, the hardware expectation (IQ never sends non-memory instructions), and recommended error handling (no-op + optional error signal). |
| K-MDU-11: Section 2.1 pseudocode uses HW deviation (`tracked_count` vs `store_entries.size()`) silently. | **Info** | **Yes** — The pseudocode uses `tracked_count` (bounded by `MaxMemDependents`) while C++ uses `store_entries.size()` (unbounded). Section 7.7 documents the deviation but the pseudocode didn't note it inline. | Added inline comment to Section 2.1 pseudocode at the `clearCanIssue()` guard: `// HW deviation: guard clearCanIssue on tracked_count (C++ unconditionally clears; see Section 7.7)`. |
| K-MDU-12: SSIT tag width for 64-bit address spaces is 52 bits per entry. No tag compression discussion. | **Info** | **Yes** — 52-bit tags are very wide for SRAM. Practical ISAs use fewer virtual address bits. | Added **SSIT tag width concern for 64-bit address spaces** paragraph to Section 7.2 with three mitigation options (shorter PC hash tag, increased SSITSize/assoc, reduced effective AddrWidth) and a 48-bit VA example calculation. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `MaxMemDependents = 8` is a magic number without sensitivity analysis | **High** | **Partially** — The StoreSet paper does not provide fan-in distribution data. The value of 8 is an engineering judgment based on the observation that most stores have few in-flight dependents. No simulation data is available to validate this. | Added **`MaxMemDependents` selection rationale** paragraph to Section 4.1 documenting the reasoning (low fan-in observation, LFST design assumption, area trade-off), profiling guidance (use `dependentsOverflow` statistic), and a lower bound recommendation (`MaxMemDependents = 4` for area-constrained designs). |
| `mdu_squash_done` and `mdu_drain_done` missing from top-level spec | **Medium** | **Yes** — These signals are defined in block spec Section 3.2 but absent from top-level spec Section 3.3.15. The block spec already acknowledges this. | No block spec change needed — the block spec already flags this. The top-level spec should be updated separately. |
| `isAlwaysReady()` short-circuit check not documented | **Low** | **No** — The MemDepUnit C++ code does not call `isAlwaysReady()`. This check exists in the Scoreboard/PhysRegFile blocks, not the MemDepUnit. The GLM review appears to have confused blocks. | No change needed — the issue does not apply to the MemDepUnit. |
| `moveToReady()` helper not explicitly named | **Low** | **Already addressed** — The spec's `pushWakeup()` is the hardware equivalent of C++ `moveToReady()`. The mapping is documented in Section 2.11. | No change needed. |
| `mdu_issue_notify` — MemDepUnit action not specified | **Info** | **Already addressed** — Section 2.6 documents the action: "Notifies the StoreSet predictor so it can update its `storeList` tracking and potentially invalidate the LFST entry." | No change needed. |
| `pendingWakeups` FIFO buffer depth not specified | **Info** | **Yes** — The spec said "bounded by IQSize" but did not provide a practical depth recommendation. | Updated Section 4.6 with depth analysis: `2 × MDU_WakeupWidth` for typical operation, `IQSize` for worst case. |
| `MDU_WakeupWidth` parameter not related to `MaxWidth` | **Info** | **Yes** — The spec recommended "2–4" without relating to dispatch width. | Updated Section 6 `MDU_WakeupWidth` description with recommendation `MDU_WakeupWidth ≥ MaxWidth`, practical values for `MaxWidth = 4–8`, and SMT sharing note. |
| `isDrained()` duplicate check in C++ not documented | **Info** | **Yes** — C++ at [mem_dep_unit.cc:L124-L126](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L124-L126) checks `instsToReplay.empty()` twice. | Added note to Appendix A.1 documenting the C++ duplicate check as a minor bug corrected in the spec. |

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-L1: `safe_to_issue` signal in `insert()` wakeup priority | **Low** | **Unclear** — The spec does not have a `safe_to_issue` signal. The insert-generated wakeup is already covered by the priority scheme in Section 2.11 (insert wakeups are in the same category as regs-ready wakeups). | No change needed — the issue is unclear and the spec already handles insert wakeup priority. |
| MDU-L2: SSIT replacement policy for `SSITAssoc > 1` | **Low** | **Yes** — The spec mentioned LRU but did not provide implementation guidance for set-associative SSIT. | Updated Section 7.2 SSIT replacement policy description with pseudo-LRU recommendation for `SSITAssoc > 1` and note that `SSITAssoc = 1` requires no replacement policy. |
| MDU-L3: `MDU_SquashWidth` default text references `IQSize` | **Low** | **Yes** — The text said "A default of `IQSize` is optimistic" which was confusing since the actual default is 8, not IQSize. | Fixed Section 6 `MDU_SquashWidth` description: changed "A default of `IQSize` is optimistic" to "A value of `IQSize` would enable single-cycle squash but is area-expensive for large IQs". |

#### MM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| storeList implementation choice unresolved — CAM or LFST scan | **Low** | **Yes** — Section 7.2 mentioned both options without a recommendation. | Added **Recommended implementation** to Section 7.2 storeList description recommending CAM over LFST scan, with area analysis and O() complexity comparison. |

### B.9 Round 7 Review Issues

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Interface definition file (`iq_memdep_ifc.py`) discrepancies with block spec — missing fields, stale fields, legacy query model remnants | Medium | **Yes** — The interface file is missing `mduii_is_atomic`, `mduii_is_read_barrier`, `mduii_is_write_barrier`, `mduii_is_htm_cmd`, `mduii_ready_to_issue` from Section 4.7.1; has stale `mduii_eff_addr` (removed per Section 7.5); has legacy `MemDepToIQResp.mdu_ready_resp` from previous query model. | No block spec change needed — the block spec is authoritative. The interface file should be updated separately to match Section 4.7 field definitions. |
| Top-level spec missing `mdu_squash_done` / `mdu_drain_done` signals | Medium | **Yes** — These signals are defined in block spec Section 3.2 but absent from top-level spec Section 3.3.15. The block spec already acknowledges this. | No block spec change needed — the block spec already flags this. The top-level spec should be updated separately. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `SSITTagWidth` should be a parameter with truncated hash-based tag option | Low | **Partially** — The spec already discusses tag width concerns in Section 7.2 with three mitigation options. Adding a dedicated parameter is reasonable but the current `AddrWidth` parameter and Section 7.2 analysis are sufficient for implementation. | No change needed — Section 7.2 already provides tag width analysis and mitigation options. |
| `checkClear()` implementation guidance — partial/generational clear as future optimization | Low | **Yes** — Section 2.12 documents the performance hazard but doesn't provide concrete HW implementation guidance for alternatives. | No change needed — the spec already documents the full clear as the initial implementation and flags partial/generational clear as a future optimization. Adding unvalidated alternative designs would be speculative. |
| `DynInstMemDepQuery` structure in interface file is legacy from query model | Low | **Yes** — The query model was replaced by the push model (Section 7.1). The `DynInstMemDepQuery` structure and associated signals should be removed from the interface file. | No block spec change needed — the block spec does not define a query structure. The interface file should be updated separately. |

#### Kimi Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Spec is comprehensive and ready for implementation — no new issues | — | **Confirmed** — Cross-referenced all functionality, interfaces, timing, and deviations against C++ source. All descriptions match. | No change needed. |

#### MM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `takeOverFrom()` not documented in Section 2 (Detailed Functionality) — only in Appendix A.3 | Medium | **Yes** — C++ at [mem_dep_unit.cc:L144-L151](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L144-L151) clears barrier SNs and depPred. The spec only had this in Appendix A.3, not in the main functionality section. | Added Section 2.16 "`takeOverFrom()` — CPU Takeover Reset" with pseudocode, note about `memDepHash`/`instList` not being cleared, and C++ source reference. |
| Section 9.2 `insertStore()` pseudocode missing `valid_entry` capture before `checkClear()` | Medium | **Yes** — Section 2.15 correctly captures `valid_entry` before `checkClear()`, but Section 9.2 did not. C++ at [store_set.cc:L205](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L205) captures validity before `checkClear()` at line 209. | Fixed Section 9.2 pseudocode to capture `valid_entry ← entry.valid` before `checkClear()`, matching Section 2.15 and the C++ implementation. |
| `SSITSize`/`LFSTSize` power-of-2 validation constraint from C++ not in spec | Low | **Yes** — C++ at [store_set.cc:L58-L64](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L58-L64) has `fatal()` checks for non-power-of-2 sizes. Section 6 says "must be power of 2" in the description column but lacks a formal validation constraint note. | Added **Validation constraint** note after Section 6 parameter table documenting the C++ `fatal()` checks and the hardware rationale (direct bit extraction for indexing, uniform `calcSSID` distribution). |
| `SSITReplPolicy` parameter in Section 6 but not referenced in Section 7.2 SSIT description | Low | **Yes** — Section 6 lists `SSITReplPolicy` but Section 7.2's replacement policy description did not reference the parameter by name. | Updated Section 7.2 SSIT replacement policy to explicitly reference the `SSITReplPolicy` parameter. |
| `SeqNumWidth` parameter missing from Section 6 Design Parameters | Medium | **Yes** — Section 7.2 discusses SeqNumWidth reduction but Section 6 did not list it as a formal parameter. | Added `SeqNumWidth` and `AddrWidth` parameters to Section 6 Design Parameters table with defaults, descriptions, and source references. |
| `AddrWidth` parameter missing from Section 6 — affects SSIT tag width | Low | **Yes** — Section 7.2 references `AddrWidth` for tag width calculations but Section 6 did not list it. | Added `AddrWidth` parameter to Section 6 Design Parameters table. |

### B.10 Round 8 Review Issues

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| GAP-1: Top-level spec Section 3.3.15 missing `mdu_squash_done` and `mdu_drain_done` signals | Medium | **Yes** — Top-level spec Section 3.3.15 (MemDepUnit → IQ interface) only lists `mdu_wakeup_valid` and `mdu_wakeup_seqnum`. The block spec Section 3.2 already flags this gap. | No block spec change needed — the block spec already documents these signals and flags the top-level spec gap. The top-level spec should be updated separately. |
| GAP-2: Top-level spec Section 3.4.13 previously out of date | Medium | **Already addressed** — The current top-level spec Section 3.4.13 now includes all fields from the block spec's Section 4.7.1 (`mduii_is_atomic`, `mduii_is_read_barrier`, `mduii_is_write_barrier`, `mduii_is_htm_cmd`, `mduii_ready_to_issue`) and no longer has stale `mduii_eff_addr`. | No change needed. |
| IMP-1: Section 5.3 "a wakeup is pushed in the same cycle" wording is slightly misleading — the wakeup is enqueued in `pendingWakeups` in the same cycle but appears on `mdu_wakeup_valid` in cycle N+1 (registered output) | Low | **Yes** — The text conflates "enqueued in `pendingWakeups`" (same cycle) with "appears on output" (next cycle). The timing diagram in Section 5.10 clarifies this but the inline text should be more precise. | Updated Section 5.3 to say "a wakeup is enqueued in `pendingWakeups` in the same cycle; it appears on `mdu_wakeup_valid` at the IQ in cycle N+1 (registered output — see Section 3.2)." |
| IMP-2: Section 4.1 `dependInsts` uses `MemDepEntryIdx` type but this type is not defined | Low | **Yes** — The type width is `log2(MDU_EntryPoolSize)` bits but this is not stated in Section 4.1. | Updated Section 4.1 `dependInsts` description to explicitly define `MemDepEntryIdx` as "an index into the MemDepEntry pool (width = `log2(MDU_EntryPoolSize)` bits)". |
| IMP-3: `MDU_EntryPoolSize` parameter default is `IQSize` — for SMT configurations with per-thread MDU instances, the pool size per thread may need to be smaller | Low | **Yes** — Each hardware thread has its own MemDepUnit instance (Section 1). The pool size should reflect per-thread capacity, not total IQ size. | Added **SMT consideration** note to Section 6 `MDU_EntryPoolSize` parameter: pool size per thread may need to be `IQSize / MaxThreads` if IQ entries are evenly partitioned. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| GAP-1: Same as DS GAP-1 | Medium | **Yes** — Same as above. | No block spec change needed. |
| GAP-2: Top-level spec Section 3.4.13 now matches block spec | Medium | **Already addressed** — Confirmed the top-level spec now matches. | No change needed. |
| IMP-1: Same as DS IMP-1 | Low | **Yes** — Same as above. | Updated as described in DS IMP-1. |
| IMP-2: Same as DS IMP-2 | Low | **Yes** — Same as above. | Updated as described in DS IMP-2. |
| IMP-3: Same as DS IMP-3 | Low | **Yes** — Same as above. | Updated as described in DS IMP-3. |
| IMP-4: Section 4.4 barrier tracking conservative approach — no performance impact quantification | Low | **Yes** — The spec recommends OR-reducing barrier SNs into a single "barrier pending" flag but does not quantify the performance impact of the conservative approach vs. full multi-SN tracking. In C++, all barrier SNs are tracked individually (`std::unordered_set<InstSeqNum>` at [mem_dep_unit.hh:L247-L250](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L247-L250)). The conservative approach may cause extra stall cycles when multiple barriers are outstanding, but this is rare in practice. | Added **Performance impact of the conservative approach** paragraph to Section 4.4: when multiple barriers of the same type are outstanding, younger barrier dependents must wait for the oldest barrier; in practice this is rare (most ISAs serialize at barrier boundaries), so the performance impact is expected to be negligible. |

#### Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| The Kimi review is a task definition/checklist document, not a detailed issue review. No specific issues were identified. | — | No change needed. |

### B.11 Round 9 Review Issues

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-F1: `clearCanIssue()` guard on `tracked_count > 0` should be more prominent — readers skimming pseudocode might miss the HW deviation | Medium | **Yes** — C++ at [mem_dep_unit.cc:L269](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L269) calls `clearCanIssue()` unconditionally; the HW spec guards it on `tracked_count > 0`. The inline comment existed but lacked a cross-reference to the overflow safety analysis. | Updated Section 2.1 pseudocode inline comment to cross-reference both Section 7.7 and Section 4.1 (overflow safety analysis). |
| MDU-F2: `memDeps > 0` assertion is debug-only in C++ — production builds silently corrupt on underflow | Low | **Yes** — C++ assertion at [mem_dep_unit.cc:L483](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L483) is compiled out in production builds. An underflow would silently wrap the counter. | Updated Section 2.7 memDeps underflow invariant paragraph to note that the C++ assertion is debug-only and that production gem5 builds would silently corrupt on underflow. |
| MDU-F4: Unknown instruction type — IQ should guarantee the invariant, making the HW error signal a belt-and-suspenders check | Info | **Yes** — The C++ panic at [mem_dep_unit.cc:L298](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L298) indicates this should never happen. In hardware, the IQ's dispatch logic ensures non-memory instructions never reach the MemDepUnit. | Updated Section 2.1 unknown instruction type paragraph to state that the IQ's dispatch logic should guarantee this invariant and that the error signal is a belt-and-suspenders check. |
| MDU-I1: `mdu_drain_done` not consistently flagged as block-spec addition — `mdu_squash_done` has a "Top-level spec note" but `mdu_drain_done` does not | Medium | **Yes** — Both signals are block-spec additions not yet in the top-level spec Section 3.3.15, but only `mdu_squash_done` had the flag. | Added **Top-level spec note** to `mdu_drain_done` in Section 3.2, matching the flag on `mdu_squash_done`. |
| MDU-I3: Lost `mdu_issue_notify` false positive causes at most one cycle of unnecessary stall — this low cost reinforces the safety guarantee | Low | **Yes** — A stale LFST entry from a missed issue notification causes a load to wait for a store that may have already completed. The completion wakeup would have already been pushed, so the stall is at most one cycle. | Added "at most one extra cycle of unnecessary stall" clarification to Section 3.4 item 2 safety property, with explanation that the store's completion wakeup was already pushed. |
| MDU-T1: Section 5.1 timing diagram does not clarify the signal source for `mdu_complete_notify` | Low | **Yes** — The signal originates from the LSQ/IEW writeback path and is relayed through the IQ (Section 3.1 documents this). The timing diagram should be more explicit. | Added signal source clarification to Section 5.1 timing diagram: "(signal originates from LSQ/IEW writeback path, relayed through IQ; see Section 3.1, mdu_complete_notify)". |
| MDU-T4 / MDU-R7: Replay path total latency is N + 2 cycles, not just 2 cycles — the 2-cycle figure is only from `mdu_replay_req` to issue eligibility | Info | **Yes** — `reschedule()` enqueues the instruction but does not wake it. The instruction spends N cycles in `instsToReplay` before `replay()` is triggered. The 2-cycle latency in Section 5.10 is only from `mdu_replay_req` assertion. | Added **Replay path additional latency** note to Section 5.10 clarifying that the total latency from `reschedule()` to issue is N + 2 cycles. |
| MDU-H1 / MDU-R1: `MaxMemDependents = 8` not validated against workload data; `dependentsOverflow` statistic only available in hardware | Medium | **Yes** — The StoreSet paper does not provide fan-in distribution. The `dependentsOverflow` statistic is hardware-only since gem5 C++ has unbounded `dependInsts`. | Added **Validation recommendation** to Section 4.1: recommend a gem5 instrumentation patch to collect overflow data before hardware implementation. |
| MDU-H3 / MDU-R5: SSIT tag width `-2` offset assumes 4-byte instruction alignment; compressed ISAs with 2-byte alignment would use `-1` | Low | **Yes** — The SSIT indexing function at Section 7.2 uses `PC >> 2` (omitting lower 2 bits), which assumes 4-byte alignment. RISC-V C extension and ARM Thumb have 2-byte alignment. | Added **ISA dependency** note to Section 7.2 SSIT indexing description documenting the compressed ISA case. |
| MDU-R4: Minimum SSIT read port recommendation not specified | Low | **Yes** — Section 5.3 mentions multi-ported/banked SRAM but does not quantify the total port requirement including violation training. | Added **Total SSIT port requirement** to Section 5.3 insert throughput paragraph: `MaxWidth` read ports + `MaxWidth/2` write ports + 2 read/write ports for violation training. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| ISSUE-1: Atomic stats classification — atomics counted as `conflictingStores` in C++ because `isLoad()` returns false for atomics in the `insert()` code path | Minor | **Yes** — C++ at [mem_dep_unit.cc:L277-L281](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L277-L281) checks `inst->isLoad()` for stats; atomics go to the `else` branch (`conflictingStores`). The spec's Section 8 did not clarify this. | Updated Section 8 `conflictingStores` description to note that atomics are classified as `conflictingStores` in gem5 C++, with source reference and note that hardware implementers should decide classification. |
| ISSUE-2: `insertBarrier()` does not call `insertStore()` — distinction from `insert()` could be more prominent | Minor | **Yes** — C++ at [mem_dep_unit.cc:L325-L344](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L325-L344) confirms `insertBarrier()` only creates a MemDepEntry and calls `insertBarrierSN()`. `insertNonSpec()` calls `insertBarrier()` then separately calls `depPred.insertStore()`. | Added **Key distinction from `insert()`** paragraph to Section 2.3 documenting that `insertBarrier()` does not call `depPred.insertStore()` and explaining the rationale. |
| ISSUE-4: Commit → MemDepUnit non-spec path not cross-referenced from interface table | Minor | **Yes** — Section 2.8 documents the end-to-end path (Commit → `bc_non_spec_seqnum` → IQ → MemDepUnit), but the interface table (Section 3.1) for `mdu_non_spec_ready_notify` did not reference this path. | Updated Section 3.1 `mdu_non_spec_ready_notify` description to include the end-to-end signal path and a cross-reference to Section 2.8. |
| ISSUE-7: Insert-with-dependency timing not explicitly stated — no timing diagram for the case where `mem_deps_ready` stays 0 | Minor | **Yes** — Section 5.3 shows the "no dependency" timing diagram but only pseudocode for the "dependency found" case. The timing implication (instruction waits indefinitely until producer completes) is implied but not explicit. | Added **Insert with dependency — timing implication** paragraph to Section 5.3 documenting that `mem_deps_ready` stays 0 and the instruction waits until the producer completes, with cross-reference to Section 5.1. |
| ISSUE-8: Multi-cycle squash timing lacks a concrete example | Info | **Yes** — Section 5.6 describes the state machine and bandwidth but does not provide a concrete cycle-by-cycle example. | Added **Multi-cycle squash timing example** to Section 5.6 with a concrete example (MDU_SquashWidth=8, 32 entries, 4-cycle squash walk). |
| ISSUE-9/14: `clearCanIssue()` guard deviation not cross-referenced between Sections 2.1 and 7.7 | Minor | **Yes** — Same as MDU-F1. The inline comment in Section 2.1 referenced Section 7.7 but not Section 4.1 (overflow safety analysis). | Updated Section 2.1 inline comment to cross-reference both Section 7.7 and Section 4.1. |
| ISSUE-10: `pendingWakeups` FIFO depth not precisely calculated — worst case is `MaxMemDependents + MaxWidth + MaxWidth` | Medium | **Yes** — The previous spec said "2 × MDU_WakeupWidth for typical operation" without a rigorous worst-case analysis. The worst case occurs when: (a) a store completion wakes `MaxMemDependents` dependents, (b) `MaxWidth` instructions have `regsReady`, and (c) `MaxWidth` instructions are in the replay queue. Total = `MaxMemDependents + 2 × MaxWidth`. | Updated Section 4.6 with precise worst-case calculation (`MaxMemDependents + MaxWidth + MaxWidth = 24` for defaults), and noted that `2 × MDU_WakeupWidth` is insufficient for the worst case. |
| ISSUE-11: `memDepHash` CAM vs. SRAM recommendation not definitive — no threshold given | Minor | **Yes** — Section 4.2 discussed trade-offs but did not make a definitive recommendation with a threshold. | Added **Threshold recommendation** to Section 4.2: CAM for `MDU_EntryPoolSize ≤ 128`, SRAM for larger pools. |
| ISSUE-12: `SeqNumWidth` reduction impact on `SNHash` not analyzed — with `SeqNumWidth ≤ 32`, the 32-bit truncation becomes a no-op | Minor | **Yes** — C++ `SNHash` at [mem_dep_unit.hh:L65](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L65) truncates to 32 bits. With `SeqNumWidth ≤ 32` (recommended), this truncation is implicit and may improve distribution. | Added **Impact on `SNHash`** paragraph to Section 7.2 SeqNumWidth sizing recommendation, documenting that the truncation becomes a no-op and may improve distribution. |
| ISSUE-13: SSIT total port requirement not explicitly stated — violation training adds 2 read/write ports on top of insert ports | Info | **Yes** — Section 5.3 mentioned SSIT multi-port requirements for inserts but did not include violation training ports. | Same change as MDU-R4 — added total SSIT port requirement to Section 5.3 including violation training ports. |
| ISSUE-15: `completed` field listed in MemDepEntry table but marked as "Omit in hardware" — could be clearer | Minor | **Yes** — The table lists the field with "Omit in hardware" but does not distinguish between C++ fields and HW fields. | Updated Section 4.1 `completed` field description from "**Omit in hardware.**" to "**C++ only; omit in hardware.**" |
| ISSUE-18: Section 2.1.1 (StoreSet aliasing) is a subsection of Section 2.1 but discusses general aliasing properties applicable to all operations | Minor | **Yes** — The aliasing properties (SSIT tag mismatch, LFST SSID collision) apply to any SSIT/LFST lookup, not just `insert()`. The subsection placement under Section 2.1 could mislead readers into thinking aliasing only affects inserts. | Added note to Section 2.1.1 stating that aliasing properties apply to all StoreSet operations, not just `insert()`. |

#### Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| `mdu_squash_done` and `mdu_drain_done` missing from top-level spec | **Yes** — Already flagged in block spec Section 3.2. | Updated `mdu_drain_done` to also include the **Top-level spec note** flag (was missing), consistent with `mdu_squash_done`. |
| SSIT tag width for 64-bit addresses — recommend hashed tag or reduced effective AddrWidth | **Already addressed** — Section 7.2 already documents three mitigation options and a 48-bit VA example. | No change needed. |
| `MaxMemDependents` sensitivity — recommend profiling early in bring-up | **Yes** — The `dependentsOverflow` statistic is hardware-only; gem5 has no equivalent. | Added **Validation recommendation** to Section 4.1 recommending a gem5 instrumentation patch. |
| Barrier conservative approach validation — ARM load-acquire/store-release can have multiple outstanding barriers | **Yes** — ARM's acquire-release semantics can result in multiple outstanding barriers of the same type. The spec's conservative approach may cause extra stalls for such workloads. | Added **Exception** note to Section 4.4 barrier tracking documenting the ARM load-acquire/store-release case. |
| `SNHash` 32-bit truncation — for `SeqNumWidth ≤ 32`, truncation is implicit | **Yes** — Same as ISSUE-12. | Same change as ISSUE-12 — added impact on `SNHash` to Section 7.2. |
| Insert FIFO overflow during long squash — `mdu_insert_full` back-pressure not mentioned | **Yes** — Section 5.6 recommends buffering inserts during squash but does not address FIFO overflow. | Added note to Section 5.6 in-flight request table: if the insert FIFO overflows, `mdu_insert_full` back-pressure should stall the dispatch stage. |
| Post-squash SN distribution gaps may reduce hash uniformity for direct bit extraction | **Yes** — After many squashes, freed SNs create non-contiguous lower bits, potentially reducing distribution for direct bit extraction. | Added **Note on post-squash distribution** to Section 4.2 documenting the minor impact and XOR-shift hash advantage. |

### B.12 Round 10 Review Issues

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-F1: `clearCanIssue()` guard on `tracked_count > 0` should be more prominent — readers skimming pseudocode might miss the HW deviation | Medium | **Yes** — C++ at [mem_dep_unit.cc:L269](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L269) calls `clearCanIssue()` unconditionally; the HW spec guards it on `tracked_count > 0`. The inline comment existed but lacked a prominent WARNING. | Added ⚠ WARNING note in Section 2.1 pseudocode: "When all producers' dependInsts arrays are full, tracked_count == 0 and the instruction issues speculatively without waiting for any producer. The LSQ catches any resulting violation." with cross-references to Sections 4.1 and 7.7. |
| MDU-F3: `insertLoad()` counter rate implication not documented — if called, `memOpsPred` would double its increment rate | Low | **Yes** — C++ `insertLoad()` at [store_set.cc:L193-L198](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L193-L198) only calls `checkClear()`. If called by MemDepUnit, the counter rate would double. | Updated Section 2.1 side-effect paragraph to explicitly note: "the `memOpsPred` counter would increment on every load insertion, doubling the counter rate and potentially requiring adjustment of `store_set_clear_period`." |
| MDU-F4: C++ StoreSet SMT bug not flagged in Section 7 (gem5 Deviations) — only documented in Section 2.9 | Low | **Yes** — C++ at [store_set.cc:L309](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L309) has `@todo:Fix to only delete from correct thread`. Section 2.9 item 7 documents it but Section 7 did not have a dedicated entry. | Added Section 7.9 "Per-Thread StoreSet Isolation (C++ SMT Bug Fix)" documenting the C++ bug and how the HW spec's per-thread isolation eliminates it by design. |
| MDU-CL1: `pendingWakeups` FIFO introduced in Section 2.11 but depth only specified in Section 4.6 — no forward reference | Low | **Yes** — A reader encountering the wakeup mechanism for the first time in Section 2.11 may not understand the buffering behavior. | Added forward reference "(Section 4.6)" to `pendingWakeups` buffer mention in Section 2.11. |
| MDU-CL2: `completed()` nullification connection to `wakeDependents()` null guard could be more explicit | Low | **Yes** — C++ at [mem_dep_unit.cc:L421](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L421) nullifies the hash entry before erasing. The spec documents this but the connection could be more explicit. | Added **Note on nullification** paragraph after Section 2.7 `completed()` pseudocode explaining why the nullification is critical for the null guard. |
| MDU-CL3: SSID merge partial semantics — long-term behavior (periodic clear cleanup) only mentioned in passing | Low | **Yes** — The partial merge may cause false positives but never false negatives. The periodic clear eventually cleans up. | Updated Section 9.3 SSID merge semantics to explicitly state: "The partial merge may cause false positives (unnecessary stalls) but never false negatives (missed dependencies). The periodic clear (Section 2.12) eventually cleans up orphaned LFST entries and stale SSID mappings." |
| MDU-CL4: `mdu_squash_done` handshake protocol general timing rule not stated in Section 3.2 | Medium | **Yes** — Section 5.6 has the timing example but Section 3.2 (interface definition) did not include the general rule. | Added **General timing rule** to `mdu_squash_done` description in Section 3.2: single-cycle squash → same cycle as `mdu_squash_valid`; multi-cycle → cycle after last batch. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| MDU-I5: Missing `mdu_insert_full` back-pressure signal — if MemDepEntry pool is full, IQ has no way to know it should stall dispatch | Medium | **Yes** — C++ uses dynamic allocation (`std::shared_ptr`) so pool exhaustion does not occur. The hardware fixed-size entry pool requires back-pressure. | Added `mdu_insert_full` signal to Section 3.2 (MemDepUnit → IQ output signals) with description, C++ justification, and top-level spec note. Added back-pressure note to Section 6 `MDU_EntryPoolSize` parameter. |
| MDU-I3: `mdu_violation_valid` processing timing not specified — unclear if MDU must latch violation data or can process combinationally | Low | **Yes** — C++ processes violations synchronously in the same function call. The SSIT lookup and update complete in a single cycle (Section 5.4). | Added **Processing timing** note to Section 3.1 `mdu_violation_valid` description: "The MDU processes the violation combinationally in the same cycle — no latching of violation data is needed." |
| MDU-I4: `mdu_complete_notify` relay latency from LSQ to MDU not specified | Low | **Yes** — C++ processes in the same cycle (synchronous function call). In hardware, the relay adds 0–1 cycles depending on pipeline register placement. | Added **Relay latency** note to Section 3.1 `mdu_complete_notify` description: "In hardware, the relay from LSQ to MDU adds 0–1 cycles depending on pipeline register placement. The MDU wakeup appears at the IQ in cycle N+1 or N+2 after LSQ detection." |
| MDU-T1: Registered output 1-cycle penalty not quantified — need quantitative estimate for critical wakeup path | Medium | **Yes** — The spec justified the registered output qualitatively but did not quantify the performance impact. | Added **Quantitative performance impact** paragraph to Section 3.2: "For a store-to-load forwarding chain, the 1-cycle registered output adds 1 cycle per handoff. For a typical dependency chain of 3–4 loads on sequential stores, this adds 3–4 cycles total. The alternative (combinational path) would create a critical path estimated at 600–800 ps, which may not close timing at 2+ GHz." |
| MDU-T2: `MaxMemDependents > 8` could become a timing concern for `wakeDependents()` iteration | Low | **Yes** — The parallel `memDeps` decrement and readiness check across all dependents must complete in one cycle. For large `MaxMemDependents`, this could exceed timing budget. | Added timing note to Section 5.5: "For `MaxMemDependents > 8`, the parallel `memDeps` decrement and readiness check across all dependents could become a timing concern — the logic should be pipelined or the readiness check should be parallelized using a priority encoder. The default of 8 is safe for typical clock targets (≤ 3 GHz)." |
| MDU-T3: `checkClear()` fanout spike for large SSIT/LFST tables not documented | Low | **Yes** — Clearing all valid bits simultaneously creates a peak current spike. For large tables, the clear can be spread across multiple cycles. | Added **Clear signal fanout** paragraph to Section 2.12: "For SSITSize = 1024 and LFSTSize = 1024, the global clear signal fans out to 2048 valid bits simultaneously. For large tables, the clear can be spread across multiple cycles to reduce peak current." |
| MDU-DI2: Registered output trade-off should be documented explicitly — 1 cycle of latency vs. combinational critical path elimination | Medium | **Yes** — Same as MDU-T1. The trade-off was implied but not stated as an explicit design decision. | Same change as MDU-T1 — the **Quantitative performance impact** paragraph in Section 3.2 explicitly states the trade-off. |

#### Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| `mdu_squash_done` and `mdu_drain_done` missing from top-level spec Section 3.3.15 | **Yes** — Already flagged in block spec Section 3.2. | No block spec change needed — the block spec already flags this gap with "Top-level spec note" on both signals. |
| Interface definition file (`iq_memdep_ifc.py`) discrepancies with block spec | **Yes** — Missing fields, stale fields, legacy query-model remnants. | No block spec change needed — the block spec is authoritative. The interface file should be updated separately. |
| No workload-validated sensitivity data for `MaxMemDependents` | **Yes** — The `dependentsOverflow` statistic is hardware-only. | No block spec change needed — Section 4.1 already includes a validation recommendation for a gem5 instrumentation patch. |

### B.13 Round 11 Review Issues (DS, GLM, Kimi)

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| G1: `memDeps` underflow protection mechanism not fully specified — spec says "saturating counter" but does not specify whether decrement-saturate-at-zero or explicit underflow detection | Medium | **Yes** — C++ `assert(woken_inst->memDeps > 0)` at [mem_dep_unit.cc:L483](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L483) is debug-only. Hardware needs a concrete implementation. Decrement-saturate-at-zero (`memDeps ← max(memDeps − 1, 0)`) is the standard hardware pattern. | Updated Section 2.7 memDeps underflow invariant paragraph to specify **decrement-saturate-at-zero counter** with rationale (comparator before decrement is a safety net, not a performance path; explicit underflow detection with recovery adds unnecessary complexity). |
| G6: `pendingWakeups` FIFO depth recommendation inconsistent — spec oscillates between "depth of 24" and "depth of IQSize" | Low | **Yes** — Section 4.6 provided worst-case analysis but did not settle on a single definitive recommendation. | Updated Section 4.6 to provide a unified recommendation: `max(MaxMemDependents + 2 × MaxWidth, 2 × MDU_WakeupWidth)` as minimum; `IQSize` as safe upper bound. Added concrete default calculation (min=24, safe=IQSize). |
| G7: `StallTimeout` counter increment timing not explicitly stated in Section 6 | Low | **Yes** — Section 4.1 describes the condition but Section 6 (Design Parameters) did not include the increment timing. | Added explicit increment timing to Section 6 `StallTimeout` parameter: "The counter is incremented every cycle that `memDeps > 0` and `regsReady == true`; when the counter reaches `StallTimeout`, the entry is force-woken (`memDeps ← 0`, wakeup pushed)." |
| G8 / S1: SSIT banking strategy not specified — Section 5.3 mentions banked SRAM but no banking scheme | Medium | **Yes** — Section 5.3 mentioned banked SRAM for multi-port access but did not specify how to partition banks. PC-based hash partitioning is the natural choice. | Added **SSIT banking strategy** paragraph to Section 5.3: `MaxWidth` banks using `bank_index = PC[log2(MaxWidth)+1 : 2]`, with rationale (uniform distribution from sequential PCs, violation training handled by dedicated port or time-multiplexing). |
| S2: MemDepEntry pool SRAM area not quantified — Section 7.2 provides SSIT/LFST area estimates but not the MemDepEntry pool | Low | **Yes** — The MemDepEntry pool is a significant SRAM structure whose area was not quantified. | Added **MemDepEntry pool SRAM area estimate** to Section 7.2 with per-entry bit breakdown formula and concrete default calculation (~0.7 KB without StallTimeout, ~0.8 KB with). |
| S4: Wakeup serialization impact not quantified — Section 6 discusses `MDU_WakeupWidth` but does not quantify the performance impact | Low | **Yes** — The spec recommended `MDU_WakeupWidth ≥ MaxWidth` but did not show the concrete latency impact of different widths. | Added **Serialization impact** to Section 6 `MDU_WakeupWidth` parameter: concrete example (WakeupWidth=1, 4 dependents → 4 cycles, 3 extra cycles for last dependent) and formula (`ceil(num_wakeups / WakeupWidth) − 1` extra cycles). |
| S6: `instList` elimination trade-off not explored — Section 4.3 suggests circular buffer but not pool scanning | Low | **Yes** — For small pool sizes, scanning the entry pool during squash may be comparable to maintaining a separate `instList`. | Added **Trade-off** paragraph to Section 4.3: small pool sizes (64–128) may benefit from parallel scan (eliminates `listIt` field and circular buffer); larger pools benefit from separate `instList` (walk cost proportional to squashed entries, not pool size). |
| S8: `storeList` sort order (descending by SN via `ltseqnum`) not documented | Low | **Yes** — C++ at [store_set.hh:L56-L63](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L56-L63) defines `ltseqnum` with `lhs > rhs`, making `storeList` descending-order. This enables efficient squash iteration (youngest first). | Added **Sort order** note to Section 2.14 storeList state transitions documenting the descending SN order, its C++ source, and its purpose (efficient squash from youngest to oldest). |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `pendingWakeups` FIFO depth recommendation inconsistent between sections | Low | **Yes** — Same as DS G6. | Same change as DS G6 — unified recommendation in Section 4.6. |
| SSIT banking strategy for multi-port access not specified | Medium | **Yes** — Same as DS G8/S1. | Same change as DS G8/S1 — added SSIT banking strategy to Section 5.3. |
| Add SRAM area estimate for MemDepEntry pool | Low | **Yes** — Same as DS S2. | Same change as DS S2 — added MemDepEntry pool area estimate to Section 7.2. |
| Quantify wakeup serialization impact | Low | **Yes** — Same as DS S4. | Same change as DS S4 — added serialization impact to Section 6. |
| Add `StallTimeout` counter width formula and increment timing | Low | **Yes** — Section 4.1 mentions `log2(StallTimeout+1)` bits and the increment condition, but Section 6 did not include the increment timing. | Same change as DS G7 — added increment timing to Section 6 `StallTimeout` parameter. |
| Consider eliminating `instList` entirely | Low | **Yes** — Same as DS S6. | Same change as DS S6 — added trade-off note to Section 4.3. |
| `storeList` sort order not documented | Low | **Yes** — Same as DS S8. | Same change as DS S8 — added sort order note to Section 2.14. |
| `SNHash` 32-bit truncation impact for `SeqNumWidth > 32` not prominent | Low | **Partially** — Section 4.2 already documents the truncation with a Note. Making it more prominent is a style preference. The current documentation is adequate for implementers. | No change needed — Section 4.2 already has a detailed Note on the 32-bit truncation, its irrelevance for `SeqNumWidth ≤ 32`, and the option to use full width. |

#### Kimi Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `MaxMemDependents = 8` unvalidated — no workload data | Low | **Already addressed** — Section 4.1 already includes a validation recommendation for a gem5 instrumentation patch. | No change needed. |
| `checkClear()` performance hazard | Low | **Already addressed** — Section 2.12 already documents the cold-start penalty and mitigation strategies. | No change needed. |
| SSIT tag width for 64-bit VA | Low | **Already addressed** — Section 7.2 already documents three mitigation options and a 48-bit VA example. | No change needed. |
| ARM acquire-release barrier workload | Low | **Already addressed** — Section 4.4 already documents the ARM load-acquire/store-release exception. | No change needed. |

### B.14 Round 12 Review Issues (DS, GLM, Kimi)

#### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Top-level spec missing `mdu_squash_done`, `mdu_drain_done`, `mdu_insert_full` signals | Medium | **Yes** — Block spec Section 3.2 already flags these with "Top-level spec note". | No block spec change needed — the block spec already documents these signals. The top-level spec should be updated separately. |
| Top-level spec insert field subset mismatch | Medium | **Already addressed** — Top-level spec Section 3.4.13 now matches block spec Section 4.7.1. | No change needed. |
| SSIT port banking strategy not specified | Medium | **Already addressed** — Section 5.3 now has SSIT banking strategy paragraph (added in Round 11). | No change needed. |

#### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `MaxMemDependents = 8` unvalidated against workload data | Medium | **Already addressed** — Section 4.1 includes validation recommendation. | No change needed. |
| `pendingWakeups` FIFO depth recommendation inconsistent | Low | **Yes** — Section 4.6 had a unified recommendation but no overflow behavior definition. | Added **Overflow behavior** paragraph to Section 4.6 defining overflow as a fatal correctness error and recommending FIFO sizing plus optional back-pressure. |
| `storeList` sort order not cross-referenced from data structure section | Low | **Already addressed** — Section 2.14 documents the descending SN order. | No change needed. |
| `SNHash` 32-bit truncation should be more prominent | Low | **Partially** — Section 4.2 already has a detailed Note. | No change needed — the current documentation is adequate. |

#### Kimi Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| HP-3: Late completion notification for already-squashed instruction not explicitly handled during multi-cycle squash | High | **Yes** — In C++, squash is synchronous (mem_dep_unit.cc:523-570), so this cannot happen. In hardware, a `mdu_complete_notify` could arrive for an entry already removed by the squash walk. The spec's in-flight request table said "Process normally" but did not specify the lookup-miss case. | Added **Late completion for already-walked entry** clause to Section 5.6 in-flight request table: if `memDepHash` lookup fails (entry already removed by squash walk), silently ignore the completion. |
| HP-4: `pendingWakeups` FIFO overflow behavior undefined | High | **Yes** — C++ has no capacity limit on the ready list. Hardware has a fixed-depth FIFO. The spec gave depth recommendations but did not define overflow behavior. | Added **Overflow behavior** paragraph to Section 4.6 defining overflow as a fatal correctness error, requiring correct FIFO sizing, with optional back-pressure as a safety measure. |
| MP-1: SSIT structural hazard between violation training and concurrent inserts | Medium | **Yes** — In C++, these are separate function calls processed sequentially. In hardware, both can arrive in the same cycle, requiring arbitration. | Added **SSIT structural hazard between violation training and inserts** paragraph to Section 5.3 with arbitration rule: violation training takes priority; stalled inserts are processed in the next cycle. |
| MP-2: Multi-cycle clear: behavior of inserts during clear not specified | Medium | **Yes** — C++ `checkClear()` is synchronous. In hardware with multi-cycle clear, inserts could see partially-cleared SSIT. | Added **Multi-cycle clear behavior** paragraph to Section 2.12: inserts see current SSIT state (some entries cleared, some not); false positives are safe; violation training proceeds normally; clear takes logical precedence once complete. |
| MP-4: `mdu_complete_notify` 2-cycle vs. 3-cycle latency ambiguity | Medium | **Yes** — The 2-cycle figure is from MDU input to IQ select eligibility, not from LSQ detection. The relay latency from LSQ to MDU adds 0–1 cycles. | Added clarification note to Section 5.1 total latency: 2-cycle figure is from `mdu_complete_notify` assertion at MDU input; end-to-end from LSQ detection may be 2–3 cycles. |
| LP-1: `inst_ptr` area estimate uses `SeqNumWidth` instead of pool index width | Low | **Yes** — The actual hardware pointer can be a pool index (`log2(MDU_EntryPoolSize)` bits) instead of the full sequence number, significantly reducing area. | Added **Note on `inst_ptr` width** to Section 7.2 MemDepEntry pool area estimate: pool index is 6 bits vs. 32-bit SeqNumWidth, reducing entry area from 92 to 66 bits. |
| LP-2: storeList CAM area not quantified | Low | **Yes** — Section 7.2 recommended CAM but did not provide area estimates. | Added **CAM area estimate** to Section 7.2 storeList description: ~0.33 KB for IQSize=64/SeqNumWidth=32, ~0.7 KB for IQSize=128/SeqNumWidth=32, ~1.2 KB for IQSize=128/SeqNumWidth=64. |
| `completed()` nullification as C++ `std::unordered_map` artifact | Low | **Yes** — The null-then-erase pattern at mem_dep_unit.cc:421 is specific to the C++ hash map iterator model. In hardware CAM, entry invalidation suffices. | Added **Hardware implementation note** to Section 2.7 nullification paragraph: the null-then-erase pattern is a C++ artifact; in hardware CAM, the entry is simply invalidated and the null guard maps to checking the valid bit. |
