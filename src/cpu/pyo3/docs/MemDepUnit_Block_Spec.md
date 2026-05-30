# MemDepUnit — Block-Level Specification

**Block:** MemDepUnit (Memory Dependence Unit)
**Scope:** Memory dependence prediction for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.16, 3.3.15, 3.4.13, 3.4.14)

---

## 1. Block Overview

The MemDepUnit predicts memory dependencies between loads and stores using a StoreSet predictor. It determines which memory instructions are safe to issue based on predicted dependencies and tracks outstanding memory ordering constraints including barriers.

Each hardware thread has its own MemDepUnit instance. The block is **not** a pipeline stage — it is a shared resource accessed by the Issue Queue (IQ) during instruction dispatch and issue. The IQ queries the MemDepUnit to determine whether a memory instruction's predicted dependencies have been satisfied before issuing it.

The StoreSet predictor (Chrysos & Emer, 1998) maintains two core tables:

- **SSIT (Store Set ID Table)** — maps instruction PCs to Store Set IDs (SSIDs). Indexed by PC hash, implemented as a set-associative cache.
- **LFST (Last Fetched Store Table)** — maps each SSID to the sequence number of the most recently dispatched store in that store set. Indexed directly by SSID.

When a load is dispatched, the SSIT is consulted to find its SSID, then the LFST is checked to find the most recent store in the same store set. If a dependency is predicted, the load must wait until that store completes. On a memory ordering violation (detected by the LSQ), the SSIT is trained to link the violating load and store into the same store set.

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

    // Check barriers first — barriers override StoreSet prediction
    if (inst.isLoad() or inst.isAtomic()) and hasLoadBarrier():
        producing_stores ← all SNs in loadBarrierSNs
    else if (inst.isStore() or inst.isAtomic()) and hasStoreBarrier():
        producing_stores ← all SNs in storeBarrierSNs
    else:
        dep ← depPred.checkInst(inst.PC)    // SSIT+LFST lookup
        if dep != 0:
            producing_stores.append(dep)

    // Resolve producing store references to live MemDepEntries
    store_entries ← empty list
    for each sn in producing_stores:
        if sn in memDepHash:
            store_entries.append(memDepHash[sn])

    if store_entries.empty():
        // No predicted dependency — instruction can issue when regs ready
        entry.memDeps ← 0
        if inst.readyToIssue():
            entry.regsReady ← true
            moveToReady(entry)
    else:
        // Predicted dependency exists — chain as dependent
        if inst.readyToIssue():
            entry.regsReady ← true
        inst.clearCanIssue()
        for each store_entry in store_entries:
            store_entry.dependInsts.append(entry)
        entry.memDeps ← count of store_entries

    // Track barriers (load-acquire / store-release also act as barriers)
    insertBarrierSN(inst)

    // Register in StoreSet predictor (updates LFST for stores)
    if inst.isStore() or inst.isAtomic():
        depPred.insertStore(inst.PC, inst.seqNum, inst.tid)
    // else: loads do not register in the StoreSet predictor.
    // In gem5, insertLoad() is a no-op (only triggers periodic clear).
    // Note: periodic clear (Section 2.12) is therefore only triggered
    // on store/atomic dispatch, not on load dispatch.
```

**Source:** [mem_dep_unit.cc:L192-L300](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L192-L300)

### 2.2 `insertNonSpec()` — Insert Non-Speculative Instruction

Non-speculative instructions (e.g., from `SerializeBefore` or HTM commit points) are inserted via the barrier path to ensure proper ordering, then registered in the StoreSet predictor.

```
insertNonSpec(inst):
    insertBarrier(inst)       // creates entry, tracks barrier SN

    if inst.isStore() or inst.isAtomic():
        depPred.insertStore(inst.PC, inst.seqNum, inst.tid)
    // else: loads do not register in the StoreSet predictor (same as insert())
```

The non-speculative instruction will not be issued until `nonSpecInstReady()` is called (Section 2.8), which happens when the Commit stage signals readiness via `bc_non_spec_seqnum`.

**Source:** [mem_dep_unit.cc:L303-L322](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L303-L322)

### 2.3 `insertBarrier()` — Insert Memory Barrier

Creates a `MemDepEntry` for the barrier instruction and tracks its sequence number in the barrier SN sets. Barriers act as synchronization points — loads must wait for prior read barriers, and stores must wait for prior write barriers.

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

> **Note:** In gem5, `insertBarrierSN()` is called for **every** instruction dispatched via `insert()` (including regular loads and stores), but it only adds to barrier sets for `isReadBarrier()`, `isWriteBarrier()`, and `isHtmCmd()` instructions. For non-barrier instructions, the function is a no-op. On ARM, load-acquire instructions return `isReadBarrier() == true` and store-release instructions return `isWriteBarrier() == true`, so they are handled by the read/write barrier rows above — not as a separate category. The `completeInst()` cleanup (Section 2.7) uses the same `isReadBarrier()` / `isWriteBarrier()` / `isHtmCmd()` checks, so barrier tracking and cleanup are symmetric.

**Source:** [mem_dep_unit.cc:L325-L344](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L325-L344), [mem_dep_unit.cc:L160-L189](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L160-L189)

### 2.4 `regsReady()` — Register Operands Ready Notification

Called by the IQ when all register operands of a memory instruction become available. If the instruction also has no outstanding memory dependencies (`memDeps == 0`), it is moved to the ready list for issue.

```
regsReady(inst):
    entry ← memDepHash[inst.seqNum]
    entry.regsReady ← true

    if entry.memDeps == 0:
        moveToReady(entry)
    // else: instruction waits for memory deps to resolve
```

**gem5 deviation:** In gem5, `regsReady()` is a push — MemDepUnit proactively calls `iqPtr->addReadyMemInst()`. The hardware spec uses a query model instead (see Section 5).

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

Called when a memory instruction completes execution. Wakes all dependents of the completing instruction, then removes the instruction from tracking structures. Also removes any barrier SNs if the completing instruction was a barrier.

```
completeInst(inst):
    wakeDependents(inst)
    completed(inst)            // remove from memDepHash + instList

    if inst.isWriteBarrier() or inst.isHtmCmd():
        storeBarrierSNs.erase(inst.seqNum)
    if inst.isReadBarrier() or inst.isHtmCmd():
        loadBarrierSNs.erase(inst.seqNum)
```

`wakeDependents()` decrements `memDeps` for each dependent entry. When a dependent's `memDeps` reaches 0 **and** `regsReady` is true **and** the instruction is not squashed, it is moved to the ready list.

```
wakeDependents(inst):
    if not inst.isStore() and not inst.isAtomic() and
       not inst.isReadBarrier() and not inst.isWriteBarrier() and
       not inst.isHtmCmd():
        return   // only stores, atomics, and barriers have dependents

    entry ← memDepHash[inst.seqNum]
    for each woken in entry.dependInsts:
        woken.memDeps -= 1
        if woken.memDeps == 0 and woken.regsReady and not woken.squashed:
            moveToReady(woken)
    entry.dependInsts.clear()
```

`completed()` removes the entry from `memDepHash` and `instList`.

**Source:** [mem_dep_unit.cc:L430-L458](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L430-L458), [mem_dep_unit.cc:L461-L494](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L461-L494), [mem_dep_unit.cc:L407-L427](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L407-L427)

### 2.8 `nonSpecInstReady()` — Non-Speculative Instruction Ready

Called when a non-speculative instruction is cleared to execute (typically signaled by Commit via `bc_non_spec_seqnum`). Moves the instruction directly to the ready list, bypassing the normal `regsReady` + `memDeps == 0` check.

```
nonSpecInstReady(inst):
    entry ← memDepHash[inst.seqNum]
    moveToReady(entry)
```

**Source:** [mem_dep_unit.cc:L369-L378](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L369-L378)

### 2.9 `squash()` — Squash Handling

Removes all instructions with sequence numbers younger than `squashed_num` for the specified thread. Cleans up barrier tracking, replay lists, and notifies the StoreSet predictor.

```
squash(squashed_num, tid):
    // Remove from replay list
    for each inst in instsToReplay:
        if inst.tid == tid and inst.seqNum > squashed_num:
            remove from instsToReplay

    // Remove from tail of instList (youngest first)
    iter ← tail of instList[tid]
    while instList[tid] not empty and iter.seqNum > squashed_num:
        loadBarrierSNs.erase(iter.seqNum)
        storeBarrierSNs.erase(iter.seqNum)
        memDepHash[iter.seqNum].squashed ← true
        memDepHash.erase(iter.seqNum)
        remove iter from instList[tid], advance backwards

    // Notify StoreSet predictor
    depPred.squash(squashed_num, tid)
```

The StoreSet `squash()` invalidates LFST entries for stores that were squashed and removes them from the `storeList`.

**Source:** [mem_dep_unit.cc:L523-L570](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L523-L570), [store_set.cc:L301-L328](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L301-L328)

### 2.10 `reschedule()` / `replay()` — Re-execution Support

When a memory instruction must be re-executed (e.g., due to a cache miss replay), `reschedule()` queues it. `replay()` flushes the replay queue by moving all queued entries to the ready list.

```
reschedule(inst):
    instsToReplay.push_back(inst)

replay():
    while instsToReplay not empty:
        inst ← instsToReplay.front()
        entry ← memDepHash[inst.seqNum]
        moveToReady(entry)
        instsToReplay.pop_front()
```

**Source:** [mem_dep_unit.cc:L381-L404](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L381-L404)

### 2.11 `moveToReady()` — Ready List Transition

The final common path — signals to the IQ that a memory instruction is ready for issue. In gem5, this calls `iqPtr->addReadyMemInst(inst)`. In the hardware spec, this is the assertion of `mdu_ready_resp` (see Section 3.2).

```
moveToReady(entry):
    assert(not entry.squashed)
    iqPtr.addReadyMemInst(entry.inst)
```

**Source:** [mem_dep_unit.cc:L603-L612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612)

### 2.12 Periodic Predictor Clear

The StoreSet predictor periodically clears all SSIT and LFST entries after `store_set_clear_period` memory operations to prevent predictor saturation (all entries predicted as conflicting). This is checked on every `insertStore()` and `insertLoad()` call.

```
checkClear():
    memOpsPred += 1
    if memOpsPred > clearPeriod:
        SSIT.clear()
        validLFST[all] ← false
        storeList.clear()
        memOpsPred ← 0
```

**Source:** [store_set.cc:L181-L190](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L181-L190), [store_set.cc:L331-L340](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L331-L340)

---

## 3. Interfaces

### 3.1 IQ → MemDepUnit (Request Signals)

| Signal | Width | Description | gem5 Source |
|--------|-------|-------------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor | `insert(inst)` |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction (fields: see Section 4.1) | |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor | `insert(inst)` |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction (fields: see Section 4.1) | |
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction | `insertNonSpec(inst)` at [mem_dep_unit.hh:L127](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L127) |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative memory instruction | |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier | `insertBarrier(inst)` at [mem_dep_unit.hh:L130](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L130) |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction | |
| `mdu_ready_query_req` | 1 | Query if instruction is ready (deps resolved) | `regsReady(inst)` at [mem_dep_unit.hh:L133](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L133) |
| `mdu_ready_query_inst` | DynInstWidth | Instruction to query (fields: see Section 4.2) | |
| `mdu_violation_valid` | 1 | Memory ordering violation detected (from LSQ via IQ) | `violation(store, load)` at [mem_dep_unit.hh:L155-L156](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L155) |
| `mdu_violation_store_inst` | DynInstWidth | Store instruction that caused violation | |
| `mdu_violation_load_inst` | DynInstWidth | Load instruction that was violated | |
| `mdu_issue_notify` | 1 | Notify MemDepUnit that memory instruction has issued | `issue(inst)` at [mem_dep_unit.hh:L159](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L159) |
| `mdu_issue_inst` | DynInstWidth | Issued instruction | |
| `mdu_complete_notify` | 1 | Notify MemDepUnit that memory instruction has completed | `completeInst(inst)` at [mem_dep_unit.hh:L147](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L147) |
| `mdu_complete_inst` | DynInstWidth | Completed instruction | |
| `mdu_non_spec_ready_notify` | 1 | Notify that non-speculative instruction is ready to issue | `nonSpecInstReady(inst)` at [mem_dep_unit.hh:L136](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L136) |
| `mdu_non_spec_inst` | DynInstWidth | Non-speculative instruction now ready | |
| `mdu_squash_valid` | 1 | Squash signal for MemDepUnit | `squash(squashed_num, tid)` at [mem_dep_unit.hh:L152](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L152) |
| `mdu_squash_seqnum` | SeqNumWidth | Squash all younger than this seqNum | |
| `mdu_squash_tid` | ThreadIdWidth | Thread to squash | |
| `mdu_reschedule_req` | 1 | Re-queue instruction for replay | `reschedule(inst)` at [mem_dep_unit.hh:L139](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L139) |
| `mdu_reschedule_inst` | DynInstWidth | Instruction to reschedule | |
| `mdu_replay_req` | 1 | Flush replay queue | `replay()` at [mem_dep_unit.hh:L144](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L144) |

### 3.2 MemDepUnit → IQ (Response Signals)

| Signal | Width | Description | gem5 Source |
|--------|-------|-------------|-------------|
| `mdu_ready_resp` | 1 | Instruction is ready (all memory deps satisfied) | `iqPtr->addReadyMemInst()` at [mem_dep_unit.cc:L611](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L611) |

> **Note:** In the hardware query model, `mdu_ready_resp` is the combinational output of a `mdu_ready_query_req`. The IQ asserts `mdu_ready_query_req` with the candidate instruction, and `mdu_ready_resp` is valid in the same cycle. The two signals form a request/response pair on the critical scheduling path.

### 3.3 Violation Signal Routing

Memory ordering violations follow two independent paths from the same LSQ detection event (see top-level spec Section 3.3.15 note):

1. **Squash path:** LSQ → IEW backward bus (`bc_mem_violation`) → Commit → global pipeline squash.
2. **StoreSet training path:** LSQ → IQ (`instQueue.violation(store, load)`) → MemDepUnit (`depPred.violation(store_PC, load_PC)`).

The `mdu_violation_valid` / `mdu_violation_store_inst` / `mdu_violation_load_inst` signals represent path 2 only. Path 1 uses the standard squash infrastructure (`mdu_squash_valid` + `mdu_squash_seqnum`).

---

## 4. Data Structures

### 4.1 MemDepEntry — Per-Instruction Tracking

Each dispatched memory instruction gets a `MemDepEntry` that tracks its readiness state:

| Field | Type | Width | Description |
|-------|------|-------|-------------|
| `inst` | DynInstPtr | — | Pointer to the instruction |
| `listIt` | iterator | — | Position in per-thread `instList` |
| `dependInsts` | vector\<MemDepEntryPtr\> | — | List of instructions that depend on this one |
| `regsReady` | bool | 1 | Register operands are available |
| `memDeps` | int | log2(max_deps+1) | Count of unresolved memory dependencies |
| `completed` | bool | 1 | Instruction has completed |
| `squashed` | bool | 1 | Instruction has been squashed |

An instruction is ready to issue when: `regsReady == true` AND `memDeps == 0` AND `squashed == false`.

**Source:** [mem_dep_unit.hh:L182-L218](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L182-L218)

### 4.2 MemDepHash — Instruction Lookup Table

Hash map from sequence number to `MemDepEntry`. Used for O(1) lookup when `regsReady()`, `completeInst()`, `squash()`, etc. need to find an instruction's entry.

| Field | Type | Description |
|-------|------|-------------|
| `memDepHash` | unordered_map\<SeqNum, MemDepEntryPtr\> | Key: sequence number (hashed via `SNHash`), Value: entry pointer |

**Source:** [mem_dep_unit.hh:L226-L231](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L226-L231)

### 4.3 Per-Thread Instruction List

An ordered linked list per thread, maintained in program order (youngest at tail). Used by `squash()` to efficiently remove all instructions younger than the squash point by iterating from the tail.

| Field | Type | Description |
|-------|------|-------------|
| `instList[MaxThreads]` | list\<DynInstPtr\> | Per-thread ordered instruction list |

**Source:** [mem_dep_unit.hh:L234](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L234)

### 4.4 Barrier Tracking

Separate sequence number sets for outstanding load and store barriers:

| Field | Type | Description |
|-------|------|-------------|
| `loadBarrierSNs` | unordered_set\<SeqNum\> | Outstanding read barriers / HTM commands |
| `storeBarrierSNs` | unordered_set\<SeqNum\> | Outstanding write barriers / HTM commands |

**Source:** [mem_dep_unit.hh:L247-L250](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L247-L250)

### 4.5 StoreSet Predictor Internal State

The StoreSet predictor (`depPred`) maintains three core data structures:

#### 4.5.1 SSIT — Store Set ID Table

Maps instruction PCs to Store Set IDs. Implemented as a set-associative cache.

| Field | Type | Width | Description |
|-------|------|-------|-------------|
| `_ssid` | SSID (Addr) | AddrWidth | Store Set ID assigned to this PC |
| valid bit | bool | 1 | Entry is valid (managed by CacheEntry base class) |
| tag | Addr | derived from indexing policy | PC tag for set-associative lookup |

- **Size:** `SSITSize` entries (default: 1024), `SSITAssoc`-way set-associative (default: 1 = direct-mapped).
- **Indexing:** `SetAssociative(size=SSITSize*4, assoc=SSITAssoc, entry_size=4)` — note the 4x overprovisioning in the indexing policy for tag space.
- **Replacement:** LRU (default: `LRURP`).
- **SSID allocation:** `calcSSID(PC) = ((PC ^ (PC >> 10)) % LFSTSize)` — deterministic hash of PC.

**Source:** [store_set.hh:L78-L89](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L78-L89), [store_set.hh:L148-L149](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L148-L149)

#### 4.5.2 LFST — Last Fetched Store Table

Maps each Store Set ID to the sequence number of the most recently dispatched store in that set.

| Field | Type | Width | Description |
|-------|------|-------|-------------|
| `LFST[]` | vector\<InstSeqNum\> | SeqNumWidth | Last store SN per SSID |
| `validLFST[]` | vector\<bool\> | 1 | Validity bit per SSID entry |

- **Size:** `LFSTSize` entries (default: 1024), indexed directly by SSID.
- **Updated on:** `insertStore()` (writes new store SN), `issued()` (invalidates if store was last entry), `squash()` (invalidates squashed entries).

**Source:** [store_set.hh:L155-L158](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L155-L158)

#### 4.5.3 StoreList — Outstanding Store Tracking

Tracks stores that have been dispatched but not yet issued or squashed. Used by `squash()` and `issued()`.

| Field | Type | Description |
|-------|------|-------------|
| `storeList` | map\<SeqNum, SSID, ltseqnum\> | Maps store SN → SSID, ordered by descending SN (youngest first) |

**Source:** [store_set.hh:L163](file:///home/cp/gem5/src/cpu/o3/store_set.hh#L163)

### 4.6 DynInst Field Subsets

The full `DynInstWidth` signal carries only the fields needed by the MemDepUnit. The following subsets are defined for each interface direction:

#### 4.6.1 Insert Fields (`mdu_insert_load_inst` / `mdu_insert_store_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.4.13).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduii_seqnum` | SeqNumWidth | Sequence number |
| `mduii_tid` | ThreadIdWidth | Thread ID |
| `mduii_is_load` | 1 | Is a load (1) or store (0) |
| `mduii_pc` | AddrWidth | Instruction PC (for StoreSet SSIT lookup) |
| `mduii_eff_addr` | AddrWidth | Effective address |

#### 4.6.2 Ready Query Fields (`mdu_ready_query_inst`)

Carried in `iq_to_mdu` (top-level spec Section 3.4.14).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduqi_seqnum` | SeqNumWidth | Sequence number of instruction being queried |
| `mduqi_tid` | ThreadIdWidth | Thread ID |
| `mduqi_is_load` | 1 | Is a load instruction |

---

## 5. Timing

### 5.1 Ready Query — Combinational (Same Cycle)

The `mdu_ready_query_req` → `mdu_ready_resp` path is **combinational** (same cycle). The IQ queries the MemDepUnit during its select phase; the response is available within the same cycle for the issue decision.

```
Cycle N:  IQ asserts mdu_ready_query_req + mdu_ready_query_inst
          ──► MemDepUnit: memDepHash lookup → check entry.memDeps
          ──► mdu_ready_resp = (entry.regsReady AND entry.memDeps == 0)
          IQ uses mdu_ready_resp in select logic
```

> **Timing pressure:** This is on the critical scheduling path. The lookup involves a hash table access (`memDepHash`) and a comparison. If timing cannot close, the query can be **pipelined** (query in cycle N, response in cycle N+1) at the cost of one additional cycle of issue latency for memory instructions.

### 5.2 Insert — Single Cycle

All insert operations (`insert`, `insertNonSpec`, `insertBarrier`) complete in a single cycle. They involve:
- `MemDepEntry` allocation and hash insertion (O(1))
- `instList` append (O(1))
- StoreSet SSIT lookup (`checkInst` or `insertStore`) — single SRAM read
- Dependency chaining (pointer append)

### 5.3 Violation Training — Single Cycle

`violation()` performs two SSIT lookups (load PC and store PC), potentially two SSIT writes (to assign/merge SSIDs), all in a single cycle. This does not block the pipeline — it runs in parallel with the squash path.

### 5.4 Completion / Wake Dependents — Single Cycle

`completeInst()` iterates through `dependInsts` (bounded by the number of dependents on a single producer — typically small), decrements `memDeps`, and calls `moveToReady()` for resolved instructions. Each `moveToReady()` adds the instruction to the IQ's ready list.

### 5.5 Squash — Proportional to Squashed Instructions

`squash()` iterates the per-thread `instList` from the tail, removing all entries younger than the squash point. Work is proportional to the number of squashed instructions, not the total table size.

---

## 6. Design Parameters

| Parameter | Type | Default | Description | gem5 Source |
|-----------|------|---------|-------------|-------------|
| `SSITSize` | unsigned | 1024 | Store Set ID Table entries (must be power of 2) | [BaseO3CPU.py:L158](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L158) |
| `SSITAssoc` | unsigned | 1 | SSIT associativity (1 = direct-mapped) | [BaseO3CPU.py:L159](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L159) |
| `SSITReplPolicy` | policy | LRU | SSIT replacement policy | [BaseO3CPU.py:L160](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L160) |
| `LFSTSize` | unsigned | 1024 | Last Fetched Store Table entries (must be power of 2) | [BaseO3CPU.py:L157](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L157) |
| `store_set_clear_period` | unsigned | 250000 | Number of memory ops before predictor clear | [BaseO3CPU.py:L152](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L152) |
| `MaxThreads` | unsigned | 1–4 | Number of hardware threads (SMT) | Top-level spec Table 5.3 |

> **Note:** SSITSize and LFSTSize are independent parameters. The SSIT maps PCs to SSIDs, while the LFST maps SSIDs to sequence numbers. LFSTSize determines the SSID space (since `calcSSID(PC) = ((PC ^ (PC >> 10)) % LFSTSize)`), and must be large enough to avoid excessive SSID collisions.

---

## 7. gem5 Deviations

### 7.1 Query Model vs. Push/Callback

**gem5:** `regsReady()` is a notification — the IQ tells the MemDepUnit that registers are ready, and the MemDepUnit proactively pushes instructions to the IQ's ready queue via `iqPtr->addReadyMemInst()` at [mem_dep_unit.cc:L603-L612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612). This is a **push/callback model**.

**Hardware spec:** Uses a **query model** (`mdu_ready_query_req` / `mdu_ready_resp`) where the IQ polls the MemDepUnit. This is more natural for hardware because:
- The IQ controls when to check readiness (during its select phase).
- No need for asynchronous callback wiring.
- The response is combinational, fitting into the IQ's existing select logic.

**Timing impact:** The query model changes when readiness is discovered. In the push model, readiness is detected immediately when registers become available. In the query model, readiness is detected only when the IQ next queries (typically the next select cycle). Hardware implementations may add a `mdu_regs_ready_notify` signal alongside the query if proactive notification is needed for timing closure.

### 7.2 Hardware-Friendly StoreSet Implementation

**gem5:** Uses `AssociativeCache<SSITEntry>` (a gem5 utility class) for the SSIT, and `std::map<InstSeqNum, int, ltseqnum>` (sorted map) for the storeList. The `calcSSID` function uses modular arithmetic: `((PC ^ (PC >> 10)) % LFSTSize)`.

**Hardware spec:**
- **SSIT:** Direct-mapped or set-associative SRAM, indexed by PC hash. Tag comparison for hit detection. Standard replacement policy (LRU by default).
- **LFST:** Direct-indexed SRAM (array) — one entry per SSID. Single-cycle read/write.
- **StoreList:** In hardware, the storeList can be implemented as a content-addressable structure keyed by sequence number, or eliminated entirely if the squash logic is redesigned to invalidate LFST entries by scanning the LFST directly (trading area for logic complexity).
- **SSIT indexing:** The gem5 `SetAssociative` indexing policy uses `size=SSITSize*4` (4x overprovisioning). For hardware, a direct hash function (`PC[N+1:2]`) with the specified associativity is sufficient.

### 7.3 Periodic Clear

**gem5:** The `store_set_clear_period` counter resets the entire predictor after 250K memory ops. This prevents predictor saturation where all SSIDs are occupied and every instruction is predicted to conflict.

**Hardware spec:** Implement as a saturating counter. When it overflows, assert a clear signal that resets all SSIT valid bits and all LFST valid bits. The counter width should be `ceil(log2(store_set_clear_period))` bits. The clear operation can be spread across multiple cycles (reset N entries per cycle) to avoid a combinational fanout spike.

### 7.4 MemDepEntry Lifetime Management

**gem5:** Uses `std::shared_ptr<MemDepEntry>` for reference-counted lifetime management. Entries are created on `insert()` and released when the last shared_ptr goes out of scope.

**Hardware spec:** Use a fixed-size entry pool (SRAM or register file) indexed by a free-list. Entry allocation/deallocation maps to free-list push/pop. The pool size should be at least `IQSize` to handle the worst case where all IQ entries are memory instructions. Alternatively, the MemDepEntry fields can be stored directly in the IQ entry structure, eliminating the need for a separate allocation pool.

---

## 8. Statistics

The MemDepUnit tracks the following performance counters:

| Statistic | Type | Description |
|-----------|------|-------------|
| `insertedLoads` | Scalar | Number of loads inserted into the dependence unit |
| `insertedStores` | Scalar | Number of stores inserted into the dependence unit |
| `conflictingLoads` | Scalar | Loads that had to wait for a predicted store dependency |
| `conflictingStores` | Scalar | Stores that had to wait for a predicted store dependency |

**Source:** [mem_dep_unit.hh:L266-L279](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L266-L279)

---

## 9. StoreSet Predictor Algorithm Summary

The complete StoreSet predictor operation can be summarized as three core algorithms:

### 9.1 Dispatch-Time Prediction (called from `insert()`)

```
checkInst(PC):
    entry ← SSIT.lookup(PC)
    if not entry.valid:
        return 0                         // no predicted dependency
    ssid ← entry.ssid
    if not validLFST[ssid]:
        return 0                         // no outstanding store in this set
    return LFST[ssid]                    // return SN of last store in set
```

### 9.2 Store Registration (called from `insert()` for stores)

```
insertStore(store_PC, store_SN, tid):
    checkClear()
    entry ← SSIT.lookup(store_PC)
    if not entry.valid:
        return                           // no SSID assigned — nothing to track
    ssid ← entry.ssid
    LFST[ssid] ← store_SN               // update last store
    validLFST[ssid] ← true
    storeList[store_SN] ← ssid           // track for squash/issue
```

### 9.3 Violation Training (called from `violation()`)

```
violation(store_PC, load_PC):
    ld_entry ← SSIT.lookup(load_PC)
    st_entry ← SSIT.lookup(store_PC)

    if not ld_entry.valid and not st_entry.valid:
        new_ssid ← calcSSID(load_PC)
        SSIT.insert(load_PC, new_ssid)
        SSIT.insert(store_PC, new_ssid)
    else if ld_entry.valid and not st_entry.valid:
        SSIT.insert(store_PC, ld_entry.ssid)
    else if not ld_entry.valid and st_entry.valid:
        SSIT.insert(load_PC, st_entry.ssid)
    else:
        // both valid — merge: update higher SSID to match lower SSID
        if st_entry.ssid > ld_entry.ssid:
            SSIT.update(store_PC, ld_entry.ssid)
        else:
            SSIT.update(load_PC, st_entry.ssid)
```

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

### A.2 `drainSanityCheck()`

Asserts all tracking structures are empty (used after drain to verify no in-flight state).

### A.3 `takeOverFrom()`

Resets all state for CPU takeover (context switch / SMT mode change):

```
takeOverFrom():
    loadBarrierSNs.clear()
    storeBarrierSNs.clear()
    depPred.clear()       // resets SSIT, LFST, storeList
```

**Source:** [mem_dep_unit.cc:L121-L151](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L121-L151)
