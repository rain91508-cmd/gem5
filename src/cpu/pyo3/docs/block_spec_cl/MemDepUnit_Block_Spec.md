# MemDepUnit Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) (§2.3, §3.1, §5.5)
> **Sibling specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md) (container), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/mem_dep_unit.hh`, `src/cpu/o3/mem_dep_unit.cc`, `src/cpu/o3/store_set.hh`, `src/cpu/o3/store_set.cc`

---

> **DEPRECATED by ADR 0020 (2026-07-06):** The MemDepUnit is superseded by StoreSetCL (LSQ sub-block) for the StoreSet predictor (SSIT/LFST/storeList/clear-counter), and by the LSQ itself for per-instruction memory-dependency tracking. The per-instruction tracking layer (memDeps, dependInsts, instsToReplay, pendingWakeups, iq_wakeup, memDepHash, instList, regsReady, stallCounter, squashed) is ELIMINATED — the LQ/SQ entries own this state directly. The CalleeIfcCL methods (insert, insertNonSpec, insertBarrier, regsReady, nonSpecInstReady, issue, completeInst, reschedule, replay) are eliminated — the LSQ handles these directly. The CallerIfcCL outputs (iq_wakeup, mdu_squash_done, mdu_drain_done, mdu_insert_full) are eliminated. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md). This spec is retained for historical reference and for the StoreSet predictor algorithm documentation (§2.1-2.4, §3.1, §3.5, §3.6, §3.7) which is reused by StoreSetCL.

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the StoreSet predictor algorithm documentation home).** The predictor documentation retained above is continued by [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md) — the StoreSet predictor's live home in the LSQv2 set (LSQv2 Block §4 row 15 / §8). The MDU block itself was already eliminated by ADR 0020; this file is historical record only. Authority: [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md).

---

## 1. Interfaces and Signals

The MemDepUnit (MDU) is a **per-thread** block contained inside the IQ. It uses a **proactive push model**: the IQ notifies the MDU of dispatch / register-readiness / completion events via `CalleeIfcCL` methods, and the MDU proactively pushes wakeups to the IQ via `CallerIfcCL`. The IQ keeps a per-entry `mem_deps_ready` scoreboard bit, set only by MDU wakeups and checked during the IQ select phase. There is no combinational query path on the IQ scheduling critical path.

One MDU instance per hardware thread (`MaxThreads` instances). All interfaces below are per-instance (per-thread).

### 1.1 IQ → MemDepUnit: Request Methods (`CalleeIfcCL`)

Called by the IQ's `@update_once` blocks. Each callee method **only buffers** the request into a `pending_*` slot (Layer 1); it never mutates persistent state. `rdy()` guards check slot availability.

| Method | Argument Fields | Width | gem5 Source | Description |
|--------|-----------------|-------|-------------|-------------|
| `insert` | `seqnum` | SeqNumWidth | `insert(inst)` | Insert a load or store. Triggers StoreSet lookup (load) / LFST update (store). Atomics are routed through `insertNonSpec` per `O3_Execution_Spec.md` §3.1 (matches C++ `iew.cc:991–1003`); `insert()` handles loads and stores only |
| | `tid` | ThreadIdWidth | | (per-instance; matches owner thread) |
| | `is_load` | 1 | | 1 = load, 0 = store |
| | `pc` | AddrWidth | | For SSIT lookup / LFST update |
| | `is_read_barrier` / `is_write_barrier` / `is_htm_cmd` | 1+1+1 | | Barrier flags (also set for load-acquire/store-release) |
| | `ready_to_issue` | 1 | | All register operands ready at dispatch |
| `insertNonSpec` | (same as `insert`) | — | `insertNonSpec(inst)` | Non-speculative memory inst: barrier path + `insertStore` if store/atomic |
| `insertBarrier` | `seqnum`, `tid`, `is_read_barrier`, `is_write_barrier`, `is_htm_cmd` | — | `insertBarrier(inst)` | Insert a barrier (no StoreSet registration) |
| `regsReady` | `seqnum` | SeqNumWidth | `regsReady(inst)` | Notify: all register operands of `seqnum` are ready |
| `nonSpecInstReady` | `seqnum` | SeqNumWidth | `nonSpecInstReady(inst)` | Commit cleared a non-speculative inst to execute |
| `issue` | `seqnum`, `is_store` | — | `issue(inst)` | Notify: memory inst selected for issue (updates storeList/LFST). SSID derived from `state_storeList[seqnum]` (cached at `insertStore`) rather than re-reading SSIT — avoids an SSIT read port on the issue path (HW-friendly deviation from C++ `store_set.cc:272`) |
| `completeInst` | `seqnum`, `tid`, `is_store`, `is_atomic`, `is_read_barrier`, `is_write_barrier`, `is_htm_cmd` | — | `completeInst(inst)` | Notify: memory inst completed (LSQ/IEW writeback path → IQ → MDU). Wakes dependents |
| `violation` | `store_seqnum`, `store_pc`, `load_seqnum`, `load_pc` | (SeqNumWidth + AddrWidth) × 2 | `violation(store, load)` | Train StoreSet: link the two PCs into one store set. Single-cycle. Does **not** squash (separate path). Per [D2], the cross-block violation payload (LSQ→IEW→IQ→MDU) carries both seqnum + PC for each side: violator seqnum (squash boundary) + violator PC (SSIT training), load seqnum (alternative squash target) + load PC (SSIT training). gem5 C++ passes `DynInst` pointers end-to-end (`iew.cc:1334`) which implicitly carry both; CL/RTL must pass explicit fields. The MDU training path consumes only the PCs (SSIT lookup + allocate/update — `violation()` never writes LFST); the squash-boundary seqnum drives the separate `squash()` path |
| `squash` | `squashed_num`, `tid` | SeqNumWidth + ThreadIdWidth | `squash(squashed_num, tid)` | Squash all entries younger than `squashed_num` for `tid` |
| `reschedule` | `seqnum` | SeqNumWidth | `reschedule(inst)` | Enqueue inst for replay (cache/TLB miss). Does not wake |
| `replay` | (none) | — | `replay()` | Flush replay queue; push wakeup for each queued seqnum |

### 1.2 MemDepUnit → IQ: Wakeup Push (`CallerIfcCL`)

The wakeup output is a **registered** push: events detected in cycle *N* appear on these ports in cycle *N+1*. The IQ's `iq_markMemReady` callee method sets `mem_deps_ready[seqnum] ← 1` (buffered, committed next edge).

| Port | Width | Description |
|------|-------|-------------|
| `iq_wakeup[MDU_WakeupWidth]` | CallerIfcCL(SeqNumWidth) | One CallerIfcCL port per wakeup slot. Each call carries the seqnum of a woken instruction. Up to `MDU_WakeupWidth` wakeups pushed per cycle; excess held in `pendingWakeups` |

> **Signal mapping:** `iq_wakeup[i](seqnum)` is the CL method-call equivalent of the gem5/top-level registered output signals `mdu_wakeup_valid[i]` (1 bit) + `mdu_wakeup_seqnum[i]` (SeqNumWidth). The CallerIfcCL call folds the valid+data pair into a single method invocation; the 1-cycle registered-output latency (Section 4.3) is preserved by the `pending_wakeup_enqueue → @update_ff → @update_once` handoff.

### 1.3 MemDepUnit → IQ: Status (`OutPort`, 1-cycle pulses)

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_squash_done` | 1 | Asserted for one cycle when the squash walk for `tid` completes and `depPred.squash()` has run. IQ must wait before resuming dispatch for `tid` (prevents new inserts from chaining onto entries about to be removed) |
| `mdu_drain_done` | 1 | Asserted for one cycle when all tracking structures are empty (`instsToReplay`, `memDepHash`, all `instList[tid]`, `pendingWakeups`). Replaces C++ `isDrained()` polling (`mem_dep_unit.cc:121–131`). **Generation logic:** `mdu_drain_done` is asserted for one cycle when all tracking structures are empty: `state_instsToReplay[tid]` empty for all `tid` AND `state_memDepHash` empty AND `state_instList[tid]` empty for all `tid` AND `state_pendingWakeups` empty. Computed combinationally and registered as a 1-cycle pulse when the condition transitions from false to true |
| `mdu_insert_full` | 1 | MemDepEntry pool (or per-thread insert buffer during squash) full. IQ stalls dispatch of memory instructions while asserted. **Assertion condition:** `mdu_insert_full` is asserted when (a) the MemDepEntry free-list is empty (no slots available for allocation), OR (b) the per-thread squash insert FIFO (§2.10) is full (during an ongoing squash walk for `tid`). IQ stalls dispatch of memory instructions for the affected `tid` while asserted |

---

## 2. Internal Data Structures

All `state_*` variables are committed solely by `@update_ff` (Layer 5). Callee methods and `@update_once` blocks buffer operations into `pending_*` / `next_*`; `@update_ff` applies them.

### 2.1 SSIT (Store Set ID Table) — `state_SSIT[]`

Set-associative tagged SRAM mapping instruction PC → Store Set ID (SSID). Maps PCs to SSIDs; SSIDs are assigned exclusively by violation training (Section 3.6), never at insert.

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry valid |
| `tag` | SSITTagWidth = `AddrWidth − log2(num_sets) − 2` | PC tag (lower 2 bits omitted: 4-byte instruction alignment) |
| `ssid` | SSIDWidth = `log2(LFSTSize)` | Store Set ID |

- `num_sets = SSITSize / SSITAssoc`
- Indexing: `set_index = (PC >> 2) % num_sets`; `tag = PC >> (log2(num_sets) + 2)`
- Replacement: pseudo-LRU per set when `SSITAssoc > 1`; none for direct-mapped (`SSITAssoc = 1`, default)
- **Lookup is combinational** (read `state_SSIT` in `@update_once`); **writes commit at clock edge** (`@update_ff`), buffered from `pending_ssit_write`
- `SSIT.lookup(PC)` returns `{valid, ssid}`; tag mismatch ⇒ treated as no-SSID (safe false negative; LSQ catches violations)

### 2.2 LFST (Last Fetched Store Table) — `state_LFST[]`, `state_validLFST[]`

Direct-indexed SRAM mapping SSID → seqnum of most-recently-dispatched store in that set.

| Field | Width | Description |
|-------|-------|-------------|
| `validLFST[ssid]` | 1 | Entry valid |
| `LFST[ssid]` | SeqNumWidth | seqnum of last fetched store in store-set `ssid` |

- Indexing: direct by SSID (0 … LFSTSize−1). No replacement policy; writes overwrite
- **Lookup combinational**; **writes commit at clock edge** (`@update_ff`), buffered from `pending_lfst_write`
- `calcSSID(PC) = ((PC ^ (PC >> 10)) % LFSTSize)` — used only during violation training to allocate a fresh SSID

### 2.3 MemDepEntry Pool — `state_memDeps[]`, `state_regsReady[]`, `state_squashed[]`, `state_dependInsts[][]`

Fixed-size SRAM pool of per-dispatched-memory-instruction entries, indexed by `EntryIdxWidth = log2(MDU_EntryPoolSize)`. Free-list manages allocation. Pool size `MDU_EntryPoolSize ≥ IQSize`.

| Field | Width | Description |
|-------|-------|-------------|
| `state_memDeps[idx]` | MemDepsWidth = `log2(MaxMemDependents+1)` | Count of unresolved store dependencies. Decrement-saturate-at-zero (never underflow) |
| `state_regsReady[idx]` | 1 | Register operands ready |
| `state_squashed[idx]` | 1 | Instruction squashed (prevents stale wakeups) |
| `state_dependInsts[idx][MaxMemDependents]` | (SeqNumWidth + EntryIdxWidth) × MaxMemDependents | Fixed-size array of `{dependent_seqnum, dependent_slot_idx}` pairs (Major fix: bare seqnums become stale after SQ/LQ entry reuse — C++ avoids this via `shared_ptr` object identity at `mem_dep_unit.hh:201`, `cc:273`; the `{seqnum, slot_idx}` pair is the HW analog). **Bounded**: on overflow, the dependent's `memDeps` is not incremented for that producer → speculates; LSQ catches violations |
| `state_dependInsts_valid[idx][MaxMemDependents]` | MaxMemDependents | Per-slot valid bit (1 = slot occupied). Supports O(1) iteration filtering |
| `state_dependInsts_count[idx]` | ⌈log2(MaxMemDependents+1)⌉ | Occupancy count. Gates overflow: on `append`, if count == MaxMemDependents, drop (speculate) |
| `state_stallCounter[idx]` | ⌈log2(StallTimeout+1)⌉ | Down-counter for force-wake (§3.10, §7). Loaded with `StallTimeout` when `regsReady==1 && memDeps>0` first observed; decremented each cycle the condition persists. On reaching 0: `pushWakeup(seqnum)` (force-wake). Width 0 (field absent) when `StallTimeout==0` |
| `listIt` | log2(IQSize) | Position in per-thread `instList` (for O(1) squash removal) |
| `seqnum` | SeqNumWidth | Stored for wakeup push and hash lookup |

Instruction is ready to issue when: `regsReady == 1` AND `memDeps == 0` AND `squashed == 0`.

### 2.4 memDepHash — `state_memDepHash[]` (SN → entry index)

CAM (or SRAM with hash buckets) keyed by seqnum, returning the entry index. Used for O(1) lookup by `regsReady`, `completeInst`, `squash`, etc.

- For `MDU_EntryPoolSize ≤ 128`: CAM feasible (single-cycle lookup, no collisions)
- For larger pools: SRAM with `sn[log2(SRAMSize)−1:0]` direct bit extraction (power-of-2 size) — monotonically increasing seqnums distribute uniformly
- An entry is "invalidated" by clearing its CAM valid bit (HW equivalent of C++ null-then-erase; the valid-bit check is the null guard in `wakeDependents`)
- **Stale-reference guard (Major fix):** In `wakeDependents`, before acting on a dependent pair `{dep_sn, dep_idx}`, verify the entry at `dep_idx` still holds `dep_sn`: read `state_seqnum[dep_idx]` (index-based SRAM read of the seqnum field stored in the entry pool, single-ported — **not a CAM reverse-lookup by `dep_sn`**) and compare to `dep_sn`. If they differ, the entry was freed and reused by a new instruction → skip (the HW equivalent of C++'s `!woken_inst->inst` null-check at `mem_dep_unit.cc:474`). This is an O(1) SRAM read + comparator, cheaper than a CAM lookup by `dep_sn`. (Storing just `seqnum` and relying on a failed CAM lookup would also fix the bug, but the `{seqnum, slot_idx}` pair avoids a CAM read on the wakeup critical path.)

### 2.5 Per-Thread Instruction List — `state_instList[tid][]`

Ordered circular buffer (seqnums) per thread, youngest at tail. Used by `squash()` to walk from the tail and remove all entries younger than the squash point. Maintaining a separate `instList` is more efficient than scanning the entry pool when `MDU_EntryPoolSize` is large.

### 2.6 Barrier SN Sets — `state_loadBarrierSNs[]`, `state_storeBarrierSNs[]`

**Normative encoding:** small CAM (or register file with valid bits) of outstanding barrier seqnums, matching C++ `std::unordered_set` semantics (`mem_dep_unit.hh:247,250`). `hasLoadBarrier()`/`hasStoreBarrier()` are CAM any-match queries (`hh:253,256`).

| Set | Populated by | Dependents created on |
|-----|--------------|----------------------|
| `loadBarrierSNs` | `is_read_barrier` or `is_htm_cmd` | Next `insert` of a load or atomic |
| `storeBarrierSNs` | `is_write_barrier` or `is_htm_cmd` | Next `insert` of a store or atomic |

- Atomics check `loadBarrierSNs` first (else-if); if both barrier types outstanding, the atomic depends on load-barrier SNs only
- **Optional area optimization (behavioral deviation, default off):** OR-reduce each set to a single "oldest outstanding barrier SN" per type; new memory insts of the matching type depend on that one SN only. Conservative (over-serializes when multiple same-type barriers are outstanding) but eliminates the multi-match CAM. Selectable via a parameter for area-constrained RTL; default off (matches C++). Multiple same-type barriers are rare except for ARM load-acquire/store-release

### 2.7 Replay Queue & Pending Wakeup Buffer

| Structure | Description |
|-----------|-------------|
| `state_instsToReplay[tid]` | Per-thread FIFO of seqnums pending replay (matching the per-thread MDU instantiation, §1). Bounded by `IQSize`. `reschedule` enqueues; `replay` dequeues all and pushes wakeups. Per-thread scoping makes the tid check in `squash()` (§3.7) implicit — only the seqnum comparison is needed |
| `state_pendingWakeups` | FIFO of seqnums awaiting push to IQ. Drained at `MDU_WakeupWidth` per cycle. Depth: `max(MaxMemDependents + 2×MaxWidth, 2×MDU_WakeupWidth)` minimum; `IQSize` safe upper bound. Must never overflow (lost wakeup = fatal) |

### 2.8 StoreSet storeList — `state_storeList[]` (seqnum → ssid CAM)

Small CAM keyed by seqnum, value = SSID. Used by `issue()` (single-key delete) and `squash()` (range delete for seqnums > squash point) to invalidate the matching LFST entry.

- Area: `IQSize × (SeqNumWidth + SSIDWidth)` — modest (e.g., 64 × 42 ≈ 0.33 KB)
- Alternative: scan `state_LFST[]` directly on squash (O(LFSTSize)); CAM preferred for large LFSTs

### 2.9 Predictor Clear Counter — `state_memOpsPred`

`ceil(log2(store_set_clear_period+1))`-bit saturating counter. Incremented on every `insertStore` (store/atomic dispatch). When it exceeds `store_set_clear_period`, `@update_ff` asserts a global clear: all `state_SSIT[].valid ← 0`, all `state_validLFST[] ← 0`, `state_storeList` cleared. Prevents predictor saturation. May be spread over multiple cycles for large tables to reduce peak current.

### 2.10 Per-Thread Squash Insert FIFO — `state_squashInsertFIFO[tid][]`

FIFO of buffered `insert` / `insertNonSpec` / `insertBarrier` requests for `tid` arriving during an ongoing squash walk (referenced in §3.7 and §6.1 `SQUASH_WALKING` state). Drained (processed as normal inserts) when `mdu_squash_done` is asserted.

- Depth: minimum `MaxWidth` per thread (gem5 spec); recommended `MaxWidth × ceil(IQSize / MDU_SquashWidth)` (worst-case squash duration × dispatch width) for safe operation.
- Overflow behavior: if the FIFO is full, assert `mdu_insert_full` (§1.3) to stall IQ dispatch.

---

## 3. Functionalities

Pseudo-code below shows the **logical** operation. In the CL model, persistent state (`state_*`) is read in `@update_once` / callee methods and written only by `@update_ff` via buffered `pending_*` ops (Section 4.1).

### 3.1 `insert(inst)` — Load/Store Dispatch

**Trigger:** IQ dispatches a load or store (top-level §3.1: `IsLoad`/`IsStore` → `IQ.insert` + MDU.insert).

```
insert(inst):
    entry_idx ← allocate from free-list            # buffered, committed by @update_ff
    state_memDepHash[inst.seqnum] ← entry_idx      # buffered
    state_instList[inst.tid].push_tail(inst.seqnum) # buffered
    state_regsReady[entry_idx] ← inst.ready_to_issue
    state_squashed[entry_idx] ← 0
    state_memDeps[entry_idx] ← 0
    state_dependInsts[entry_idx] ← empty

    producing_stores ← []
    if inst.is_load and hasLoadBarrier():
        producing_stores ← all SNs in loadBarrierSNs
    else if inst.is_store and hasStoreBarrier():
        producing_stores ← all SNs in storeBarrierSNs
    else:
        dep ← checkInst(inst.pc)                            # combinational SSIT+LFST read
        if dep != 0: producing_stores.append(dep)

    tracked ← 0
    for sn in producing_stores:
        if sn in state_memDepHash:                          # producer still in-flight
            p_idx ← state_memDepHash[sn]
            if state_dependInsts[p_idx].count < MaxMemDependents:
                state_dependInsts[p_idx].append({inst.seqnum, entry_idx})  # buffered; store {sn, slot} pair (Major fix)
                tracked += 1
            # else: drop (overflow). Dependent speculates; LSQ catches violation.
    state_memDeps[entry_idx] ← tracked
    if tracked > 0:
        # (no CL action — memDeps > 0 prevents wakeup; IQ select gated by mem_deps_ready)

    insertBarrierSN(inst)                                   # adds to barrier sets if barrier

    if inst.is_store:
        insertStore(inst.pc, inst.seqnum)                   # buffered LFST + storeList update

    # Wakeup at insert (no dep + regs ready)
    if tracked == 0 and inst.ready_to_issue:
        pushWakeup(inst.seqnum)                             # enqueues to pendingWakeups
```

`checkInst(PC)` — combinational predictor read:
```
checkInst(PC):
    e ← state_SSIT.lookup(PC)          # combinational SRAM read
    if not e.valid: return 0
    if not state_validLFST[e.ssid]: return 0
    return state_LFST[e.ssid]
```

`insertStore(store_PC, store_SN)` — buffered, committed at next edge:
```
insertStore(store_PC, store_SN):
    e ← state_SSIT.lookup(store_PC)    # combinational; `e` captured before pending_checkClear (no re-lookup)
    pending_checkClear()                # ticks counter; global clear (if any) is buffered → applied at @update_ff, does NOT affect this cycle's `e`
    if not e.valid: return
    pending_lfst_write(e.ssid, store_SN)       # state_LFST[ssid] ← store_SN next edge
    pending_storeList_insert(store_SN, e.ssid)
```

> **Same-cycle lookup vs next-cycle update:** A store dispatched in cycle *N* updates `state_LFST[ssid]` at the *N+1* clock edge. A load dispatched in the **same** cycle *N* (same dispatch batch) reads the pre-update LFST and will **not** see that store as a predicted producer. This is a safe HW deviation — the LSQ detects any resulting violation and trains the predictor. This realizes the gem5 property "trained/inserted dependency takes effect on the next dispatch."

### 3.2 `insertNonSpec(inst)` / `insertBarrier(inst)`

```
insertBarrier(inst):
    entry_idx ← allocate; link to memDepHash + instList
    state_regsReady[entry_idx] ← 0                  # default at allocation (constructor default; C++ mem_dep_unit.hh:204)
    insertBarrierSN(inst)                  # no-op for non-barriers
    # NO depPred.insertStore — barriers are not StoreSet producers

insertNonSpec(inst):
    insertBarrier(inst)
    if inst.is_store or inst.is_atomic:
        insertStore(inst.pc, inst.seqnum)
    # Not woken until nonSpecInstReady()
```

> **`regsReady` initialization:** Barriers and non-spec entries default `state_regsReady[idx] ← 0` at allocation (constructor default). They are force-woken via `nonSpecInstReady()` (§3.9), which bypasses the `regsReady` check. The field is never read for these entries, but explicit initialization avoids RTL ambiguity (free-list allocation must reset all fields to defaults).

`insertBarrierSN(inst)` classifies:
| Instruction | `loadBarrierSNs` | `storeBarrierSNs` |
|-------------|:---:|:---:|
| Read barrier / load-acquire | ✓ | |
| Write barrier / store-release | | ✓ |
| Full barrier / HTM cmd | ✓ | ✓ |
| Other | (no-op) | |

### 3.3 `regsReady(seqnum)`

```
regsReady(seqnum):
    idx ← state_memDepHash[seqnum]
    state_regsReady[idx] ← true              # buffered
    if state_memDeps[idx] == 0 and not state_squashed[idx]:
        pushWakeup(seqnum)
```

### 3.4 `completeInst(inst)` — Wake Dependents

**Trigger:** LSQ/IEW writeback path → IQ → MDU (`mdu_complete_notify`). Wakes all dependents of the completing inst, then frees the entry and clears barrier SNs.

```
completeInst(inst):
    wakeDependents(inst)                     # must run before completed()
    completed(inst)                          # remove from memDepHash + instList
    if inst.is_write_barrier or inst.is_htm_cmd:
        state_storeBarrierSNs.erase(inst.seqnum)
    if inst.is_read_barrier or inst.is_htm_cmd:
        state_loadBarrierSNs.erase(inst.seqnum)

wakeDependents(inst):
    if not (inst.is_store or inst.is_atomic
            or inst.is_read_barrier or inst.is_write_barrier or inst.is_htm_cmd):
        return                               # only producers wake dependents
    idx ← state_memDepHash[inst.seqnum]
    for each (dep_sn, dep_idx) in state_dependInsts[idx]:
        # Stale-reference guard (Major fix): verify the dependent is still alive at the same
        # slot — the HW analog of C++ shared_ptr identity (mem_dep_unit.hh:201, cc:273).
        # Forward SRAM read of state_seqnum[dep_idx] compared to dep_sn (not a CAM reverse-
        # lookup — see §2.4). If they differ, the entry was freed and reused → skip (avoids
        # spurious decrement of a new occupant's memDeps).
        if state_seqnum[dep_idx] != dep_sn: continue
        if state_squashed[dep_idx]: continue       # additional safety check (functionally redundant given the atomic squash-commit + stale-reference guard, but kept as defense-in-depth)
        # invariant: state_memDeps[dep_idx] > 0 (decrement-saturate-at-zero as safety net)
        state_memDeps[dep_idx] ← max(state_memDeps[dep_idx] − 1, 0)   # buffered
        if state_memDeps[dep_idx] == 0 and state_regsReady[dep_idx]:
            pushWakeup(dep_sn)
    state_dependInsts[idx] ← empty

completed(inst):
    state_instList[inst.tid].erase(entry.listIt)
    state_memDepHash.erase(inst.seqnum)      # HW: clear CAM valid bit (the "null guard")
    free-list.push(entry_idx)
```

> In the CL model, `wakeDependents` runs in `@update_once` reading `state_*`; the `memDeps` decrements and `dependInsts` clears are buffered and committed by `@update_ff`. The wakeups pushed this cycle fire on `iq_wakeup` next cycle (Section 4.3).

### 3.5 `issue(inst)`

```
issue(inst):
    if not inst.is_store: return
    ssid ← state_storeList[inst.seqnum]              # capture SSID BEFORE invalidating storeList
    pending_storeList_remove(inst.seqnum)            # buffered; applied at @update_ff
    if state_validLFST[ssid] and state_LFST[ssid] == inst.seqnum:   # C++ store_set.cc:294 — short-circuit on validLFST first
        pending_lfst_invalidate(ssid)                # state_validLFST[ssid] ← 0 next edge
```

> SSID is derived from `state_storeList[seqnum]` (cached at `insertStore`) rather than re-reading SSIT, avoiding an SSIT read port on the issue path. This is a HW-friendly deviation from C++ `store_set.cc:272`.

Safety: a lost/delayed `issue` notify leaves a stale LFST entry ⇒ at most one false-positive stall, never a correctness violation. Not on the critical issue path.

### 3.6 `violation(...)` — StoreSet Training

**Trigger:** LSQ detects a younger load read stale data from an older store to the same address. Single-cycle, combinational SSIT read + buffered SSIT write. Does **not** squash (squash is the separate `bc_mem_violation` → `squash()` path).

```
violation(store_seqnum, store_pc, load_seqnum, load_pc):    # [D2] payload carries both seqnum + PC; training uses PCs (squash handled by separate squash() path)
    ld ← state_SSIT.lookup(load_pc)            # combinational
    st ← state_SSIT.lookup(store_pc)           # combinational
    if not ld.valid and not st.valid:
        new_ssid ← calcSSID(load_pc)
        pending_ssit_allocate(load_pc, new_ssid)
        pending_ssit_allocate(store_pc, new_ssid)
    elif ld.valid and not st.valid:
        pending_ssit_allocate(store_pc, ld.ssid)
    elif not ld.valid and st.valid:
        pending_ssit_allocate(load_pc, st.ssid)
    else:  # both valid → merge higher SSID into lower
        if st.ssid > ld.ssid: pending_ssit_update(store_pc, ld.ssid)
        else:                 pending_ssit_update(load_pc,  st.ssid)
```

> SSIT writes commit at next edge ⇒ trained dependency takes effect on the **next** dispatch of the violating load PC. The merge is partial (only the higher-SSID PC is updated); orphaned LFST entries persist until periodic clear.

**SSID merge state-transition table** (matches C++ `store_set.cc:120-177`):

| load SSIT valid | store SSIT valid | Action |
|:---:|:---:|---|
| 0 | 0 | Allocate new SSID via `calcSSID(load_pc)`; insert both PCs into SSIT with the new SSID. |
| 1 | 0 | Copy load's SSID to store: `SSIT.insert(store_pc, load_ssid)`. |
| 0 | 1 | Copy store's SSID to load: `SSIT.insert(load_pc, store_ssid)`. |
| 1 | 1 | Lower SSID wins; the higher-SSID PC is updated to the lower SSID. (Merge is partial: only one PC's SSIT entry is rewritten; orphaned LFST entries persist until periodic clear.) |

### 3.7 `squash(squashed_num, tid)`

Walks `state_instList[tid]` from the tail, removing entries with seqnum > `squashed_num` at up to `MDU_SquashWidth` entries per cycle. Multi-cycle squash uses the FSM in Section 6.

```
squash(squashed_num, tid):
    # Step 1: Filter replay queue (C++ mem_dep_unit.cc:525-535)
    # instsToReplay is per-thread (§2.7), so the tid check is implicit; only the
    # seqnum comparison is needed. A rescheduled-then-squashed entry must be
    # removed before replay() can dequeue it, otherwise pushWakeup(sn) would
    # assert against a seqnum already erased from memDepHash.
    for each sn in state_instsToReplay[tid]:
        if sn > squashed_num:
            state_instsToReplay[tid].drop(sn)       # buffered
    # Step 2: Walk instList (existing pseudo-code)
    for each entry walked (seqnum > squashed_num):
        state_loadBarrierSNs.erase(seqnum)
        state_storeBarrierSNs.erase(seqnum)
        state_squashed[idx] ← true            # prevents stale wakeups
        state_memDepHash.erase(seqnum)
        state_instList[tid].erase(entry.listIt)
        free-list.push(idx)
    # when walk completes:
    depPred.squash(squashed_num, tid)         # invalidate LFST entries for squashed stores
    assert mdu_squash_done for one cycle
```

`depPred.squash(squashed_num, tid)` — StoreSet squash algorithm (cleaner than C++ `store_set.cc:300–328`; the C++ cross-thread model has a latent infinite-loop bug when `LFST[idx] <= squashed_num` but `store_list_it->first > squashed_num` — unreachable in this per-thread CL model, and the algorithm below always erases entries with `sn > squashed_num`, eliminating the bug):
```
depPred.squash(squashed_num, tid):
    # Walk storeList in descending seqnum order (youngest first).
    # storeList is a CAM keyed by seqnum, sorted youngest-first.
    for each (sn, ssid) in state_storeList where sn > squashed_num:
        state_storeList.erase(sn)                    # buffered
        if state_validLFST[ssid] and state_LFST[ssid] > squashed_num:
            pending_lfst_invalidate(ssid)            # state_validLFST[ssid] ← 0 next edge
    # Stop at first entry with sn <= squashed_num (entries are sorted).
```
The LFST invalidation condition `state_LFST[ssid] > squashed_num` matches C++ `store_set.cc:317`.

Key invariants:
- Squashed entries are **not** removed from producers' `dependInsts`; `wakeDependents` skips them via the `!squashed` guard.
- New `insert_*` for `tid` received during an ongoing walk are **buffered** in a per-thread insert FIFO until `mdu_squash_done` (prevents chaining onto entries about to be removed).
- `completeInst` / `regsReady` / `violation` for `tid` during the walk are processed normally; the `!squashed` guard and `memDepHash` valid-bit check handle entries already walked.
- `issue` for non-squashed stores (sn ≤ squashed_num): processed normally (storeList/LFST updates are per-entry, no interaction with the squash walk, which only touches entries with sn > squashed_num).
- `reschedule(sn)` for `tid`: if sn > squashed_num, drop (dead seqnum — would be filtered by Critical #1 fix at next squash, but dropping early avoids polluting `instsToReplay`). Otherwise enqueue normally.
- `replay()`: processed normally. With Critical #1 fix applied at squash entry, `instsToReplay[tid]` contains no stale entries for the squashed thread.

### 3.8 `reschedule(seqnum)` / `replay()`

```
reschedule(seqnum):                # cache/TLB miss re-execution
    state_instsToReplay[tid].enqueue(seqnum)       # buffered; NOT woken (per-thread, §2.7)

replay():
    while state_instsToReplay[tid] not empty:
        sn ← state_instsToReplay[tid].dequeue()
        pushWakeup(sn)                        # bypasses regsReady + memDeps==0 check
```

`reschedule` + `replay` do not re-check StoreSet deps — these insts were previously ready; their `memDeps` is already 0.

### 3.9 `nonSpecInstReady(seqnum)`

```
nonSpecInstReady(seqnum):
    pushWakeup(seqnum)              # bypasses normal readiness check
```

Readiness condition (Commit side): no instructions committed yet this cycle AND no stores pending writeback. Commit signals via `bc_non_spec_seqnum` on the backward bus.

### 3.10 `pushWakeup(seqnum)` — Arbitration

All wakeup sources enqueue into `state_pendingWakeups`. When multiple sources fire in one cycle, priority (HW design choice — gem5 C++ has no arbitration):

1. `completeInst` (store/barrier completion — critical path)
2. `regsReady` (register readiness, `memDeps==0`)
3. `replay` (previously-selected insts blocked by transient miss)
4. `nonSpecInstReady` (rare serialization points)

Within each level, ordered by seqnum (oldest first). Up to `MDU_WakeupWidth` wakeups pushed per cycle; excess held in `state_pendingWakeups`.

> The `StallTimeout` force-wake path (§7) enqueues directly into `state_pendingWakeups` with the same priority as `replay` (level 3) — it bypasses the `memDeps==0` check as a forward-progress safety net.

```
pushWakeup(seqnum):
    assert not state_squashed[memDepHash[seqnum]]
    pendingWakeup_enqueue(seqnum)              # buffered into state_pendingWakeups at next edge
```

---

## 4. Timing

### 4.1 CL 5-Layer Decomposition

| Layer | Mechanism | Role in MDU |
|-------|-----------|-------------|
| 1 — Callee methods (`CalleeIfcCL`) | `insert`, `regsReady`, `completeInst`, `violation`, `squash`, … | Buffer request into `pending_*` slots. `rdy()` checks slot/free-list availability. Never touch `state_*` |
| 2 — Input processing (`@update_once`) | `up_process_insert`, `up_process_complete`, `up_process_regs_ready`, `up_process_violation`, `up_squash_walk` | Read `state_*` (SSIT, LFST, memDepHash, dependInsts), compute dependency/wakeup decisions, write `pending_*` / `next_*` |
| 3 — Intermediate (`@update_once`) | (merged into Layer 2 for MDU) | — |
| 4 — Caller (`@update_once`) | `up_push_wakeup` | Drain up to `MDU_WakeupWidth` items from `state_pendingWakeups`; call `s.iq_wakeup[i](seqnum)`. Constraint: `U(up_push_wakeup) < M(iq_wakeup)` is implicit |
| 5 — State commit (`@update_ff`) | `up_commit_state` | Reset path clears all `state_*`. Apply `pending_*` ops: SSIT/LFST writes, memDeps decrements, dependInsts appends/ clears, memDepHash updates, instList edits, free-list updates, barrier SN edits, push `pending_wakeup_enqueue` into `state_pendingWakeups`. **No interface calls.** |

Constraints (typical): `M(insert) < U(up_process_insert)`, `M(completeInst) < U(up_process_complete)`, `U(up_process_*) < U(up_push_wakeup)` (wakeups buffered before drain), `U(up_squash_walk) < U(up_push_wakeup)`.

### 4.2 SSIT/LFST — Same-Cycle Lookup, Next-Cycle Update

| Operation | Timing |
|-----------|--------|
| `checkInst(PC)` (load insert) | Combinational read of `state_SSIT` + `state_LFST` in `@update_once` — sees state committed at the **start** of this cycle |
| `insertStore` LFST write | Buffered in `pending_lfst_write`; committed by `@update_ff` ⇒ visible **next cycle** |
| `violation` SSIT write | Buffered in `pending_ssit_*`; committed by `@update_ff` ⇒ trained dep applies to **next** dispatch of that PC |
| `issue` LFST invalidate | Buffered; visible next cycle |
| `checkClear` | Counter ticked in `@update_once`; the global clear of `state_SSIT`/`state_validLFST` is applied by `@update_ff`. SSIT lookup result `e` is captured before `pending_checkClear`; because the clear is buffered (`@update_ff`-committed), `state_SSIT` is unchanged during the current `@update_once`, so `e` remains valid throughout (no re-lookup — the CL buffered-clear model is correct). (C++ `store_set.cc:205-215` captures `valid_entry` separately because its `checkClear()` clears SSIT in-place.) |

This split is HW-friendly: SSIT is a tagged SRAM with combinational read and single-cycle write-at-edge; LFST is a direct-indexed SRAM with combinational read and write-at-edge.

### 4.3 Wakeup Latency (Event → IQ Select) = 2 Cycles

All wakeup paths share the same 2-cycle latency due to the registered output (matches gem5):

```
Cycle N  (@update_once):  event detected (completeInst / regsReady / insert-no-dep / replay / nonSpecReady)
                           → seqnum buffered into pending_wakeup_enqueue
Cycle N+1(@update_ff):    pending_wakeup_enqueue pushed into state_pendingWakeups
Cycle N+1(@update_once):  up_push_wakeup drains ≤ MDU_WakeupWidth, calls s.iq_wakeup[i](sn)
                           IQ callee buffers; mem_deps_ready[sn] ← 1 committed at N+2 edge
Cycle N+2(@update_once):  IQ select sees mem_deps_ready[sn]==1 → eligible for issue
```

| Wakeup Source | Event Cycle | Wakeup Pushed | IQ Select Eligible | Total |
|---------------|:-----------:|:-------------:|:------------------:|:-----:|
| Store/barrier completion | N | N+1 | N+2 | 2 |
| Regs-ready (`memDeps==0`) | N | N+1 | N+2 | 2 |
| Insert (no dep, regs ready) | N | N+1 | N+2 | 2 |
| Replay | N | N+1 | N+2 | 2 |
| Non-spec ready | N | N+1 | N+2 | 2 |

The 1-cycle register breaks the combinational critical path (wakeDependents → memDeps decrement → readiness check → IQ select arbiter).

### 4.4 Insert Throughput

Up to `MaxWidth` inserts per cycle (matches dispatch width). Each insert needs one SSIT read port (`checkInst` for loads, `insertStore` lookup for stores). Bank the SSIT into `MaxWidth` banks via `bank_index = PC[log2(MaxWidth)+1 : 2]` so each insert lane hits its own bank. LFST writes (stores/atomics only) need `~MaxWidth/2` write ports. Violation training (2 SSIT lookups + ≤2 writes) takes priority over insert lookups on bank conflict (training is on the re-training critical path; a stalled insert delays its wakeup by 1 cycle — no correctness impact). Same-bank simultaneous inserts (two dispatch-lane PCs with identical `bank_index`) serialize: the lower-lane insert proceeds, the higher-lane insert stalls one cycle (its wakeup is delayed by 1 cycle — no correctness impact, since the LSQ catches any resulting ordering violation).

### 4.5 Squash Bandwidth

Up to `MDU_SquashWidth` entries removed per cycle. If squashed entries exceed this, the walk spans multiple cycles (Section 6). `mdu_squash_done` is asserted in the same cycle as the last batch of entries is walked and `depPred.squash()` completes (combinational assertion, registered as a 1-cycle pulse at `@update_ff`). For a single-cycle squash, this is the same cycle as `mdu_squash_valid`. Other threads' processing continues normally during a multi-cycle walk (per-thread isolation).

---

## 5. Major Data Flows

### 5.1 Dispatch → Insert → Dep Track → Store Complete → Wakeup → IQ Issue

```
Rename → IEW dispatch → IQ.insert(inst) + MDU.insert(inst)
    ↓ (cycle N)
MDU.insert: checkInst(PC) [combinational SSIT+LFST read]
    │  no dep + regs ready  →  pushWakeup(sn)              → IQ select at N+2
    │  dep predicted        →  memDeps=1; chain to producer's dependInsts
    │                           (wait for producer to complete)
    ↓
... producer store executes ...
LSQ/IEW writeback → IQ → MDU.completeInst(store)
    ↓ (cycle N)
wakeDependents: for each dependent, memDeps−− (buffered)
                if memDeps==0 and regsReady: pushWakeup(dep_sn)
    ↓ (cycle N+1)
iq_wakeup(dep_sn) → IQ sets mem_deps_ready[dep_sn]=1
    ↓ (cycle N+2)
IQ select: regs_ready AND mem_deps_ready → issue
```

### 5.2 Violation → Training + Squash (Two Independent Paths)

Same LSQ detection event fans out to two paths:

```
Path 1 — Pipeline squash (correctness):
  LSQ detects violation (cycle N)
    → IEW → bc_mem_violation → Commit (N+1)
    → Commit initiates squash → MDU.squash(squashed_num, tid) (N+2)
    → MDU walk removes younger entries; mdu_squash_done

Path 2 — StoreSet training (performance, off-critical-path):
  LSQ detects violation (cycle N)
    → IEW → IQ.violation(store, load) → MDU.violation(store_seqnum, store_pc, load_seqnum, load_pc) (N+1)   # [D2] both seqnum + PC; training uses PCs
    → SSIT lookup + buffered SSIT write (single cycle)
    → trained dep visible next dispatch of load PC (N+2)
    → on re-dispatch, checkInst returns the store's SSID → load waits for LFST store
```

The two paths are independent; training does not block the squash. After squash recovery, the re-dispatched load picks up the trained dependency, preventing recurrence.

### 5.3 Barrier Flow

```
Barrier dispatch → MDU.insertBarrier → SN added to load/storeBarrierSNs
    ↓
Next load/store/atomic insert → made dependent on barrier SN (memDeps += 1)
    ↓
Barrier completes (LSQ/IEW writeback) → MDU.completeInst(barrier)
    → wakeDependents: decrement dependents' memDeps; push wakeups
    → erase barrier SN from barrier set → subsequent inserts no longer chain on it
```

---

## 6. Control FSM States

The MDU has no per-instruction FSM (entries are stateless beyond the readiness fields). The only FSM is the **per-thread squash walker**.

### 6.1 Per-Thread Squash FSM (2 States)

```
SQUASH_IDLE  ──mdu_squash_valid──>  SQUASH_WALKING
     ^                                    │
     │   walk MDU_SquashWidth entries/cycle│
     │   all entries walked:               │
     │     depPred.squash(); mdu_squash_done│
     │   new squash w/ older point:         │
     └──────────────────────────────────────┘  (restart walk from new point)
```

| State | Description |
|-------|-------------|
| `SQUASH_IDLE` | No squash in progress. All requests processed normally |
| `SQUASH_WALKING` | Walking `state_instList[tid]` from tail, removing entries with seqnum > squash point at `MDU_SquashWidth`/cycle. New `insert_*` for `tid` buffered in per-thread insert FIFO. Other threads unaffected. On completion: `depPred.squash()`, assert `mdu_squash_done`, return to `SQUASH_IDLE` |

A new squash for the same thread during the walk replaces the current point if **older** (smaller seqnum) — restart the walk from the new point; if younger, ignore (current walk already covers it). A single `mdu_squash_done` is emitted when the combined walk completes.

### 6.2 Reset

| State | Reset Value |
|-------|-------------|
| `state_SSIT[]` / `state_LFST[]` / `state_validLFST[]` | all invalid |
| `state_memDepHash` | empty (all CAM valid bits 0) |
| `state_instList[tid]` | empty |
| `state_loadBarrierSNs` / `state_storeBarrierSNs` | empty |
| `state_instsToReplay` / `state_pendingWakeups` | empty |
| `state_storeList` | empty |
| `state_memOpsPred` | 0 |
| Squash FSM | `SQUASH_IDLE` |
| Free-list | full (all entries available) |

`takeOverFrom()` (context switch / SMT mode change): clear barrier SNs + `depPred.clear()` (SSIT, LFST, storeList). `memDepHash` / `instList` should already be empty from a preceding squash.

> **Sideband signal:** `takeOverFrom()` is a **sideband reset signal** (not a per-cycle `CalleeIfcCL` method), invoked on SMT context switch / takeover (C++ `mem_dep_unit.hh:118`, `cc:144–151`). It clears `state_loadBarrierSNs`, `state_storeBarrierSNs`, and triggers `depPred.clear()` (invalidates all SSIT, LFST, storeList). Modeling it as a `CalleeIfcCL` method would imply a per-cycle `rdy()` check that is unnecessary for a rare sideband event. `memDepHash` / `instList` should already be empty from a preceding squash, so no entry-pool walk is required.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `SSITSize` | 1024 | SSIT entries (power of 2). With `SSITAssoc=1`, direct-mapped |
| `SSITAssoc` | 1 | SSIT associativity. >1 uses pseudo-LRU per set |
| `LFSTSize` | 1024 | LFST entries (power of 2). Determines SSID space (`SSIDWidth = log2(LFSTSize)`) |
| `store_set_clear_period` | 250000 | Memory ops before global predictor clear. Counter width = `ceil(log2(period+1))` |
| `MaxThreads` | 1–4 | Hardware threads; one MDU instance each (per-thread isolation) |
| `MDU_EntryPoolSize` | ≥ `IQSize` | MemDepEntry pool slots per thread. Assert `mdu_insert_full` when full |
| `MaxMemDependents` | 8 | Max dependents per producer's `dependInsts`. Overflow → speculate (LSQ catches). Covers vast majority of fan-in; `4` lower bound for area-constrained |
| `MDU_WakeupWidth` | 4 | Wakeup ports to IQ per cycle. Recommend `≥ MaxWidth`. `1` serializes (N dependents ⇒ N cycles) |
| `MDU_SquashWidth` | 8 | Entries squashed per cycle. `IQSize` ⇒ single-cycle squash (area-expensive for large IQs) |
| `StallTimeout` | 64 | Cycles an entry may stall (`memDeps>0` and `regsReady`) before force-wake. 0 = disable (rely on LSQ). Forward-progress safety net for `MaxMemDependents` overflow. Each MemDepEntry has a `log2(StallTimeout+1)`-bit down-counter, loaded with `StallTimeout` when `regsReady==1 && memDeps>0` is first observed, decremented each cycle the condition persists. On reaching 0: `pushWakeup(seqnum)` (force-wake, bypassing the `memDeps==0` check, priority level 3 — §3.10) and clear the counter. Disabled when `StallTimeout==0` (counter width 0; rely on LSQ violation detection) |
| `SeqNumWidth` | 32 (HW) | `ceil(log2(IQSize + MaxROBSize + MaxSquashDistance))`. Halves LFST SRAM vs gem5's 64 bits |
| `AddrWidth` | ISA-dependent | Affects SSIT tag width. Practical VAs ≤ 48 bits |

**Derived widths:** `SSIDWidth = log2(LFSTSize)`, `SSITIndexWidth = log2(SSITSize/SSITAssoc)`, `SSITTagWidth = AddrWidth − SSITIndexWidth − 2`, `EntryIdxWidth = log2(MDU_EntryPoolSize)`, `MemDepsWidth = log2(MaxMemDependents+1)`.

**Approximate SRAM (default, 32-bit SeqNum, 48-bit VA):** SSIT ≈ 1024 × (36+1+10) ≈ 6 KB; LFST ≈ 1024 × (1+32) ≈ 4.1 KB; MemDepEntry pool ≈ 64 × 66 ≈ 0.5 KB; storeList CAM ≈ 0.33 KB. Total ≈ 11 KB.

> **Statistics:** gem5 C++ defines `insertedLoads`, `insertedStores`, `conflictingLoads`, `conflictingStores` (`mem_dep_unit.cc:110-117`). These performance counters are not modeled at CL — they are orthogonal to cycle-accurate behavior.
