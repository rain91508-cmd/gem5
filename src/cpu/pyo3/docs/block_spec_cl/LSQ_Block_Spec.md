# LSQ — Load/Store Queue Block Specification (CL Model)

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [IQ_Block_Spec.md](IQ_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **External collaborators:** D-Cache, DTLB (memory subsystem), Commit (Control), IQ/MemDepUnit (StoreSet training)

The LSQ is the memory-access back-end of the IEW stage. It is instantiated **per thread** as a pair of circular SRAM buffers — the Load Queue (LQ) and the Store Queue (SQ) — and arbitrates the D-Cache/DTLB request/response ports. Loads execute speculatively and out-of-order; stores accumulate data at execute and write the D-Cache only at commit (in program order, serialized by `storeInFlight` under TSO).

---

## 1. Interfaces and Signals

All external interfaces are **method-based CL interfaces** (`CalleeIfcCL` = called by others, `CallerIfcCL` = LSQ calls others). Following the CL 5-layer pattern: a `CalleeIfcCL` method only buffers into `pending_*` (Layer 1); persistent LQ/SQ state (`state_*`) is mutated **only** in `@update_ff` (Layer 5); combinational searches (CAM, violation) and external `CallerIfcCL` calls happen in `@update_once` (Layers 2–4). `@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`.

All signals below are shown with symbolic widths. `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`.

### 1.1 IEW Dispatch → LSQ: `insert_load` / `insert_store` (CalleeIfcCL)

Called by IEW dispatch when an instruction is routed to the LSQ (IsLoad→LQ; IsStore/IsAtomic/IsStoreConditional→SQ). The method buffers the request; the actual SRAM write and tail advance commit at the next clock edge.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `insert_load` | `(inst: DynInst, tid)` | `state_lq_count[tid] < LQSize` | `pending_ins_load[tid]` | `@update_ff` writes `state_lq[tail]`, `state_lq_tail++`, `state_lq_count++` |
| `insert_store` | `(inst: DynInst, tid, is_atomic, is_sc)` | `state_sq_count[tid] < SQSize` | `pending_ins_store[tid]` | `@update_ff` writes `state_sq[tail]`, `state_sq_tail++`, `state_sq_count++` |

Dispatch-allocated fields captured per entry (Section 2.1). `is_atomic`/`is_sc` are stored on the SQ entry and cause `canWB` to be set at execute time rather than commit time (Section 3.3).

### 1.2 IQ Issue → LSQ: `execute_load` / `execute_store` (CalleeIfcCL)

Called by the IQ when a memory instruction is issued (all register + MemDepUnit dependencies resolved). For LSU instructions the effective address is computed in Phase B by the FU and is passed in; the LSQ performs DTLB translation (Phase B2) and the D-Cache/forwarding access.

| Method | Args | `rdy()` | Buffered to | Action site |
|--------|------|---------|-------------|-------------|
| `execute_load` | `(inst, tid, lq_idx, eff_vaddr, size, flags)` | entry FSM == `Idle` && `!stalled[lq_idx]` | `pending_exec_load` | `@update_once`: DTLB req → (on paddr) SQ CAM forward → D-Cache req or forward hit |
| `execute_store` | `(inst, tid, sq_idx, eff_vaddr, size, store_data, flags)` | entry FSM == `Idle` | `pending_exec_store` | `@update_once`: DTLB req → (on paddr) write `state_sq_data`/`state_sq_eff_addr` at edge; run violation scan; AMO/SC set `canWB` |

`lq_idx`/`sq_idx` are the dispatch-allocated entry indices (echoed back from the DynInst). `eff_vaddr` is the Phase-B effective (virtual) address. The LSQ does **not** compute the EA.

### 1.3 Commit → LSQ: `commit_loads` / `commit_stores` / `squash` (CalleeIfcCL)

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `commit_loads` | `(tid, youngest_seqnum)` | always | `pending_commit_load[tid]` | `@update_ff`: pop LQ head entries with `seqNum ≤ youngest_seqnum` (frees LQ entries) |
| `commit_stores` | `(tid, youngest_seqnum)` | always | `pending_commit_store[tid]` | `@update_ff`: walk SQ forward, set `state_sq_canWB = 1` for entries with `seqNum ≤ youngest_seqnum`; increment `state_storesToWB` |
| `squash` | `(tid, squashed_seqnum)` | always | `pending_squash[tid]` | `@update_ff`: walk LQ tail→head invalidating entries with `seqNum > squashed_seqnum`; walk SQ tail→head invalidating uncommitted (`canWB==0`) entries, **stop** at first `canWB==1` (committed stores survive). Walks `SquashWidth` entries/cycle. |

### 1.4 LSQ → IEW/Commit: `execute_resp` / `violation` / `retry` (CallerIfcCL)

| Method (CallerIfcCL) | Args | When asserted (Layer 4 `@update_once`) |
|----------------------|------|------------------------------------------|
| `execute_resp` | `(seqnum, tid, is_load, fault, result, forwarding_valid)` | Load: on forward hit (combinational, `FORWARDING_LATENCY` cycles after `execute_load`) **or** on D-Cache response (async). Store: combinational same-cycle as `execute_store` (address+data captured). AMO: combinational at execute **and** a second async response carrying the old value. |
| `violation` | `(tid, store_seqnum, load_seqnum)` | Same-cycle as store execute when the violation CAM finds a younger overlapping load (sticky until `violation_ack`). Also drives StoreSet training via IQ→MemDepUnit. |
| `load_retry` | `(seqnum, tid)` | D-Cache NAK, cache not blocked — instructs IQ to re-issue next cycle. |
| `load_block` | `(seqnum, tid)` | D-Cache NAK, cache blocked — IQ holds on blocked list until `cache_unblocked`. |
| `cache_unblocked` | `()` | One-cycle pulse when D-Cache transitions blocked→unblocked. |
| `squash_complete` | `(tid)` | One-cycle pulse when the multi-cycle squash walk finishes (IQ may resume issue). |

Status outputs (combinational reads of `state_*`, exposed as OutPorts/queries):

| Signal | Width | Description |
|--------|-------|-------------|
| `free_lq_entries[tid]` | log2(LQSize+1) | Available LQ entries (backpressure to dispatch) |
| `free_sq_entries[tid]` | log2(SQSize+1) | Available SQ entries |
| `has_stores_to_wb[tid]` | 1 | `state_storesToWB[tid] > 0` (dedicated IEW→Commit wire for commit drain checks) |
| `drain_done[tid]` | 1 | LQ and SQ empty and no in-flight D-Cache/DTLB requests for `tid` |
| `update_next_cycle` | 1 | SQ head popped this cycle; IEW must refresh LSQ state next cycle |

### 1.5 LSQ → D-Cache: `dcache_req` (CallerIfcCL) and D-Cache → LSQ: `dcache_resp` (CalleeIfcCL)

Request is issued from `@update_once` (Layer 4); the asynchronous response arrives on a `CalleeIfcCL` method that buffers into `pending_dcache_resp` and is applied to LQ/SQ state at the next `@update_ff`.

| Direction | Signal/Arg | Width | Description |
|-----------|-----------|-------|-------------|
| LSQ→DCache (req) | `dcache_req(addr, is_load, data, size, byte_enable, tid, flags)` | — | Load read or store write. `is_load=0` for store writeback (commit path). |
| DCache→LSQ (resp) | `dcache_resp(seqnum, tid, data, fault, retry)` | — | Load data or store completion. `retry=1` → NAK (handled via `load_retry`/`load_block`). |
| DCache→LSQ | `dcache_req_retry` | 1 | Per-port retry grant (store port un-blocked) |
| DCache→LSQ | `cache_blocked` | 1 | D-Cache globally blocked (no new requests) |
| DCache→LSQ | `load_ports_free` / `store_ports_free` | log2(Ports+1) | Available ports this cycle |
| LSQ→DCache | `dcache_resp_stall` | 1 | LSQ response buffer full — D-Cache must hold response |

> **TSO serialization:** the `state_storeInFlight[tid]` register (Layer 5 state) gates store writeback: a store `dcache_req` with `is_load=0` may only issue when `!storeInFlight` (TSO) or always (relaxed). It is set when a store packet is sent and cleared when the D-Cache response completes the store (Section 3.4, 4.4).

### 1.6 LSQ ↔ DTLB: `dtlb_req` (CallerIfcCL) / `dtlb_resp` (CalleeIfcCL)

| Direction | Signal/Arg | Width | Description |
|-----------|-----------|-------|-------------|
| LSQ→DTLB (req) | `dtlb_req(vaddr, tid, is_load, tag)` | — | `tag` = LQ index for loads, `LQSize + SQ index` for stores (unique per in-flight translation) |
| DTLB→LSQ (resp) | `dtlb_resp(tag, paddr, fault, miss)` | — | `miss=1` → page walk; LSQ stalls entry and re-issues after walk. `paddr` is the **physical** address used for all forwarding/violation CAM comparisons. |

`ReqTagWidth = log2(LQSize + SQSize)`. The response is buffered into `pending_dtlb_resp[tag]` and committed to `state_lq_phys_addr`/`state_sq_phys_addr` at the next edge.

### 1.7 D-Cache Snoop → LSQ: `snoop_inv` (CalleeIfcCL)

| Method (CalleeIfcCL) | Args | Action |
|----------------------|------|--------|
| `snoop_inv` | `(addr, is_resp)` | Buffer to `pending_snoop`; `@update_once` scans all LQ entries (combinational) against the cache-block-aligned address. Matching loads are marked `ReExec`; under TSO all younger loads are force-squashed. Clears LL/SC reservation on match. `snoop_resp` asserted same cycle. |

---

## 2. Internal Data Structures

LQ and SQ are **per-thread circular SRAM buffers** with head/tail/count registers. All `state_*` variables are mutated **only** in `@update_ff` (Layer 5); `@update_once` and CalleeIfcCL methods read them combinationally but never write them. Queue sizes are powers of two so wraparound uses bit-AND (no modulo divider).

### 2.1 Per-Thread LQ Entry (`state_lq[LQSize]`)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied (distinguishes rescheduled/stalled loads from free slots) |
| `seqnum` | SeqNumWidth (≥48) | Instruction sequence number |
| `inst` | DynInstPtr | Owning instruction (scoreboard/ROB linkage) |
| `eff_vaddr` | AddrWidth | Phase-B effective virtual address |
| `phys_addr` | AddrWidth | Translated physical address (set by DTLB resp at edge) |
| `eff_addr_valid` | 1 | `phys_addr` is valid (translation complete) |
| `size` | SizeWidth | Access size in bytes |
| `flags` | FlagsWidth | LLSC/strictly-ordered/release/masked/... |
| `fsm` | 3 | Per-entry FSM state (Section 6) |
| `stalled` | 1 | Partial-forwarding stall flag (per-load HW-preferred design) |
| `stalling_store_seq` | SeqNumWidth | Store seqNum this load is waiting on (for wakeup) |
| `pending_resp` | 1 | D-Cache response buffered, awaiting edge commit |
| `resp_data` | DataWidth | Buffered D-Cache/forwarded load data |
| `possible_load_violation` | 1 | Snoop-tracking bit for load-on-load ordering |

### 2.2 Per-Thread SQ Entry (`state_sq[SQSize]`)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied |
| `seqnum` | SeqNumWidth | Instruction sequence number |
| `inst` | DynInstPtr | Owning instruction |
| `eff_vaddr` | AddrWidth | Phase-B effective virtual address |
| `phys_addr` | AddrWidth | Translated physical address (forwarding CAM key) |
| `eff_addr_valid` | 1 | `phys_addr` valid (forwarding/violation scans skip entries with `eff_addr_valid=0`) |
| `size` | SizeWidth | Access size in bytes |
| `data` | MaxDataBytes×8 | Store data payload (written at execute edge) |
| `canWB` | 1 | Eligible for D-Cache writeback (set at commit for regular stores; at execute for AMO/SC). Once set, entry is **squash-immune**. |
| `committed` | 1 | Packet has been sent to D-Cache |
| `completed` | 1 | D-Cache acknowledged the store (frees entry on head pop) |
| `is_atomic` / `is_sc` | 1+1 | Atomic / store-conditional (set at insert) |
| `is_all_zeros` | 1 | `STORE_NO_DATA` zero-fill store |
| `fsm` | 2 | Per-entry FSM state (Section 6) |

### 2.3 Per-Thread Queue Pointers and Counters (Layer 5 state)

| Variable | Width | Description |
|----------|-------|-------------|
| `state_lq_head[tid]` / `state_lq_tail[tid]` | LQIdxW | LQ head (commit pops) / tail (dispatch writes) |
| `state_lq_count[tid]` | log2(LQSize+1) | Occupied LQ entries |
| `state_sq_head[tid]` / `state_sq_tail[tid]` | SQIdxW | SQ head (writeback completion pops) / tail (dispatch writes) |
| `state_sq_count[tid]` | log2(SQSize+1) | Occupied SQ entries |
| `state_storeWBIt[tid]` | SQIdxW | Store writeback iterator — next store to send to D-Cache (advances as `canWB` stores are sent) |
| `state_storesToWB[tid]` | log2(SQSize+1) | Count of `canWB==1` stores not yet written back |
| `state_storeInFlight[tid]` | 1 | TSO: a store packet is in flight to D-Cache (gates next store send) |
| `state_isStoreBlocked[tid]` | 1 | Store port NAK'd; retry on `dcache_req_retry` |
| `state_cacheBlocked` | 1 | D-Cache globally blocked (mirrors external signal) |

### 2.4 SQ Forwarding CAM (combinational read of `state_sq`)

The forwarding search is a **content-addressable** read of the SQ between the load's `sqIt` position and `state_storeWBIt`, performed in `@update_once`. No separate state array is required — the CAM reads `state_sq[*].phys_addr`, `.size`, `.eff_addr_valid`, `.data`, `.is_atomic`, `.is_sc`, `.is_all_zeros` combinationally.

| CAM attribute | Value |
|---------------|-------|
| Search key | Load physical address range `[req_s, req_e)` where `req_s = phys_addr`, `req_e = phys_addr + size` |
| Search range | From `load.sqIt` (youngest) backward to `storeWBIt` (oldest eligible) |
| Comparators per entry | 4 × AddrWidth-bit (`req_s≥st_s`, `req_e≤st_e`, `req_s<st_e`, `req_e>st_s`) + 2 AddrWidth adders for `req_e`, `st_e` |
| Priority | Youngest matching store with **full** coverage wins; scan terminates on first full match |
| Result mux | `state_sq[match].data` with byte-select by `req_s − st_s` |

### 2.5 Violation CAM (combinational read of `state_lq` / `state_sq`)

When a store executes, a combinational scan of younger LQ entries (`store.lqIt` → LQ tail) checks for address overlap. When a load executes (gated by `LSQCheckLoads`), younger LQ entries are scanned for snoop-tracked overlaps. Both scans read committed `state_*` in `@update_once`.

### 2.6 Pending Buffers (Layer 1 / Layer 4 staging)

Fixed-size arrays indexed by `tid` or by entry tag; written by CalleeIfcCL methods or `@update_once`, consumed and cleared by the last consumer (`@update_ff` for state mutations, `@update_once` for forwarded calls).

| Buffer | Writer | Consumer/clearer | Purpose |
|--------|--------|------------------|---------|
| `pending_ins_load[tid]` / `pending_ins_store[tid]` | `insert_load`/`insert_store` | `@update_ff` | Dispatch insert |
| `pending_exec_load` / `pending_exec_store` | `execute_load`/`execute_store` | `@update_once` then `@update_ff` | Issue request |
| `pending_commit_load[tid]` / `pending_commit_store[tid]` | `commit_loads`/`commit_stores` | `@update_ff` | Commit |
| `pending_squash[tid]` | `squash` | `@update_ff` (multi-cycle walk) | Squash |
| `pending_dtlb_resp[tag]` | `dtlb_resp` CalleeIfcCL | `@update_ff` | Translation result → `state_*_phys_addr` |
| `pending_dcache_resp` | `dcache_resp` CalleeIfcCL | `@update_ff` | D-Cache response → entry completion |
| `pending_snoop` | `snoop_inv` CalleeIfcCL | `@update_once` | Snoop scan |

---

## 3. Functionalities

### 3.1 Load Insert (Dispatch)

**Description:** Allocate an LQ slot at the tail for a dispatched load.
**Trigger:** `insert_load` CalleeIfcCL called by IEW dispatch.
**Pseudo-code:**
```
# Layer 1 — CalleeIfcCL method (buffers only)
def insert_load(inst, tid):
    assert pending_ins_load[tid] is None      # protocol: caller checks rdy()
    pending_ins_load[tid] = inst

def insert_load_rdy(tid):
    return state_lq_count[tid] < LQSize and pending_ins_load[tid] is None

# Layer 5 — @update_ff (only site that mutates state_lq)
def up_ff_lq_insert():
    for tid in range(num_threads):
        if pending_ins_load[tid] is not None:
            idx = state_lq_tail[tid]
            state_lq[idx].valid       = 1
            state_lq[idx].seqnum      = pending_ins_load[tid].seqnum
            state_lq[idx].eff_addr_valid = 0
            state_lq[idx].fsm         = Idle
            state_lq[idx].stalled     = 0
            state_lq_tail[tid]        = (idx + 1) & (LQSize-1)
            state_lq_count[tid]      += 1
            pending_ins_load[tid]     = None      # Layer 5 clears (it is the consumer)
```

### 3.2 Store Insert (Dispatch)

Identical pattern to Section 3.1 but writes `state_sq[tail]`, capturing `is_atomic`/`is_sc`/`is_all_zeros` from the insert flags. `canWB` initializes to 0 (regular stores) — AMO/SC set it at execute (Section 3.3). `rdy()` checks `state_sq_count[tid] < SQSize`.

### 3.3 Load Execute (Issue → Forward → D-Cache)

**Description:** Translate the Phase-B effective virtual address, search the SQ CAM for forwarding, and either forward same-cycle or issue a D-Cache load. Result is returned via `execute_resp`.

**Trigger:** `execute_load` CalleeIfcCL from IQ issue; entry FSM == `Idle` and `!stalled[lq_idx]`.

**Pseudo-code:**
```
# Layer 1 — buffer request
def execute_load(inst, tid, lq_idx, eff_vaddr, size, flags):
    pending_exec_load = (inst, tid, lq_idx, eff_vaddr, size, flags)

# Layer 2-4 — @update_once (combinational; reads committed state_*, may call CallerIfcCL)
def up_once_load():
    if pending_exec_load is None: return
    (inst, tid, lq_idx, vaddr, size, flags) = pending_exec_load

    # Predicated-false fast path: skip DTLB/CAM/DCache
    if not inst.mem_acc_predicate:
        execute_resp(inst.seqnum, tid, is_load=1, fault=NoFault,
                     result=0, forwarding_valid=0)
        state_lq[lq_idx].fsm = Complete      # staged via next_*, committed @update_ff
        pending_exec_load = None
        return

    # Stage A: translation not yet done → issue DTLB req and stop (response is async)
    if not state_lq[lq_idx].eff_addr_valid:
        tag = lq_idx                         # unique tag for loads
        dtlb_req(vaddr, tid, is_load=1, tag=tag)   # CallerIfcCL
        state_lq[lq_idx].fsm = Translating   # staged
        pending_exec_load = None
        return

    # Stage B: physical address known — SQ CAM forward search (combinational)
    paddr = state_lq[lq_idx].phys_addr
    req_s, req_e = paddr, paddr + size
    match = None
    for sqi in sq_range_youngest_to_oldest(lq_idx):     # load.sqIt → storeWBIt
        se = state_sq[sqi]
        if not se.valid or not se.eff_addr_valid: continue
        if se.size == 0 or se.strictly_ordered or se.cache_maintenance: continue
        if se.is_all_zeros:                   # zero-fill forward
            ...
        st_s, st_e = se.phys_addr, se.phys_addr + se.size
        full = (req_s >= st_s) and (req_e <= st_e)
        overlap = (req_s < st_e) and (req_e > st_s)
        if overlap and (se.is_atomic or inst.is_llsc or se.is_masked or not full):
            # partial / excluded → stall + replay
            state_lq[lq_idx].stalled = 1
            state_lq[lq_idx].stalling_store_seq = se.seqnum
            reschedule_to_iq(inst)            # CallerIfcCL to IQ
            pending_exec_load = None
            return
        if full and not se.is_atomic and not inst.is_llsc and not se.is_masked:
            match = sqi                        # youngest full match wins
            break

    if match is not None:
        # Full forward: data from SQ, no D-Cache port consumed
        fwd_data = byte_select(state_sq[match].data, req_s - state_sq[match].phys_addr, size)
        if FORWARDING_LATENCY == 0:
            execute_resp(inst.seqnum, tid, is_load=1, fault=NoFault,
                         result=fwd_data, forwarding_valid=1)
            state_lq[lq_idx].fsm = Complete
        else:
            stage_forward_result(lq_idx, fwd_data)   # registered; resp next cycle
        pending_exec_load = None
        return

    # Stage C: no forward → D-Cache load request
    if load_ports_free > 0 and not cacheBlocked:
        dcache_req(paddr, is_load=1, data=0, size, byte_enable, tid, flags)  # CallerIfcCL
        state_lq[lq_idx].fsm = WaitingResp
    else:
        # retry next cycle (port unavailable) — keep pending_exec_load
        pass

# D-Cache response path — Layer 1 CalleeIfcCL buffers, Layer 5 commits
def dcache_resp(seqnum, tid, data, fault, retry):
    if retry:
        if cacheBlocked: load_block(seqnum, tid)
        else:            load_retry(seqnum, tid)
        return
    pending_dcache_resp = (seqnum, tid, data, fault)

def up_ff_dcache_resp():
    if pending_dcache_resp is not None:
        (seqnum, tid, data, fault) = pending_dcache_resp
        lq_idx = lookup_lq_by_seq(tid, seqnum)
        state_lq[lq_idx].resp_data   = data
        state_lq[lq_idx].pending_resp= 1
        state_lq[lq_idx].fsm         = Complete
        execute_resp(seqnum, tid, is_load=1, fault, result=data, forwarding_valid=0)
        pending_dcache_resp = None
```

**Forwarding decision matrix** (physical-address comparison; youngest overlapping store governs):

| Store type | Full coverage | Partial coverage | No coverage |
|------------|---------------|------------------|-------------|
| Normal store | Full forward | Stall + replay | D-Cache access |
| Masked store | Stall + replay | Stall + replay | D-Cache access |
| Atomic store | Stall + replay (no valid data) | Stall + replay | D-Cache access |
| LLSC load (any overlap) | Stall + replay | Stall + replay | D-Cache access |
| `STORE_NO_DATA` / `is_all_zeros` | Zero-fill forward | Stall + replay | D-Cache access |
| `CACHE_BLOCK_ZERO` | Prohibit forward (no SQ data) | Prohibit forward | D-Cache access |
| Cache maintenance / strictly-ordered / zero-size | Skip (excluded from scan) | Skip | D-Cache access |

> **Cross-thread forwarding is forbidden.** Each thread's LSQ scans only its own SQ; cross-thread ordering is the coherence protocol's responsibility.

### 3.4 Store Execute (Issue → EA + Data Capture → Violation Scan)

**Description:** Translate the Phase-B effective virtual address, capture store data into the SQ, set `canWB` for AMO/SC, and scan younger loads for memory-ordering violations. The D-Cache is **not** accessed at execute — stores write back only at commit.

**Trigger:** `execute_store` CalleeIfcCL from IQ issue; entry FSM == `Idle`.

**Pseudo-code:**
```
def up_once_store():
    if pending_exec_store is None: return
    (inst, tid, sq_idx, vaddr, size, data, flags) = pending_exec_store

    # Stage A: translation
    if not state_sq[sq_idx].eff_addr_valid:
        dtlb_req(vaddr, tid, is_load=0, tag=LQSize + sq_idx)
        state_sq[sq_idx].fsm = Translating
        pending_exec_store = None
        return

    # Stage B: capture data + EA (commit to state_sq at edge via next_*)
    paddr = state_sq[sq_idx].phys_addr
    next_sq_data[sq_idx]      = data                 # written @update_ff
    next_sq_eff_addr_valid[sq_idx] = 1
    if state_sq[sq_idx].is_atomic or state_sq[sq_idx].is_sc:
        next_sq_canWB[sq_idx] = 1                    # AMO/SC: eligible immediately
        state_storesToWB[tid] += 1                   # staged
    state_sq[sq_idx].fsm = Executed

    # Store-execute combinational ack to IEW (address+data captured)
    execute_resp(inst.seqnum, tid, is_load=0, fault=NoFault, result=0, forwarding_valid=0)

    # Stage C: violation scan — younger loads overlapping this store
    violator = None
    for lqi in lq_range_youngest(state_sq[sq_idx].lqIt):     # store.lqIt → LQ tail
        le = state_lq[lqi]
        if not le.valid or not le.eff_addr_valid: continue
        if le.possible_load_violation: continue
        ls, le2 = le.phys_addr >> depCheckShift, (le.phys_addr+le.size-1) >> depCheckShift
        ss, se2 = paddr >> depCheckShift, (paddr+size-1) >> depCheckShift
        if (ls <= se2) and (ss <= le2):
            if violator is None or le.seqnum < violator.seqnum:
                violator = le.inst
    if violator is not None:
        # sticky violation — cleared by violation_ack from IEW
        state_violation_valid[tid] = 1               # staged
        state_violator_store_seq[tid] = inst.seqnum
        state_violator_load_seq[tid]  = violator.seqnum
        violation(tid, inst.seqnum, violator.seqnum) # CallerIfcCL → IEW → IQ → MemDepUnit
    pending_exec_store = None
```

> **`depCheckShift`:** addresses are right-shifted by `LSQDepCheckShift` before comparison (default 0) to reduce false violations at cache-line granularity.

### 3.5 Store Commit and Writeback (D-Cache, in program order)

**Description:** `commit_stores` marks SQ entries `canWB=1`. The `writeback_stores` `@update_once` block then sends `canWB` stores to the D-Cache in strict SQ program order, serialized by `storeInFlight` under TSO. Stores are freed (head pop) only after the D-Cache acknowledges completion.

**Pseudo-code:**
```
# Layer 5 — commit marks canWB
def up_ff_commit_stores():
    if pending_commit_store[tid] is not None:
        (tid, youngest) = pending_commit_store[tid]
        while state_storeWBIt dereferenceable and state_sq[state_storeWBIt].seqnum <= youngest
                                              and not state_sq[state_storeWBIt].canWB:
            next_sq_canWB[state_storeWBIt] = 1
            state_storesToWB[tid] += 1
            advance state_storeWBIt
        pending_commit_store[tid] = None

# Layer 4 — writeback send (combinational, calls dcache_req)
def up_once_writeback_stores():
    for tid in range(num_threads):
        if state_storesToWB[tid] == 0: continue
        if not state_storeWBIt dereferenceable: continue
        se = state_sq[state_storeWBIt]
        if not se.canWB: continue
        if needsTSO and state_storeInFlight[tid]: break     # TSO single-store-in-flight
        if store_ports_free == 0 or state_cacheBlocked: break
        # Release / SC / LLSC stores must wait until SQ head
        if (se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid]: break
        # SC reservation check (combinational)
        if se.is_sc and not reservation_valid[tid]:
            complete_store_immediately(se, success=0)       # 1-cycle WritebackEvent
            advance state_storeWBIt; state_storesToWB[tid] -= 1
            continue
        dcache_req(se.phys_addr, is_load=0, se.data, se.size, se.byte_enable, tid, se.flags)
        next_sq_committed[state_storeWBIt] = 1
        state_storeInFlight[tid] = 1              # staged; cleared on store resp
        advance state_storeWBIt
        state_storesToWB[tid] -= 1
        break if needsTSO                         # TSO: one store per cycle

# Store response (CalleeIfcCL → @update_ff) clears storeInFlight + completes store
def dcache_resp(seqnum, tid, data, fault, retry):
    if is_store_completion:
        pending_store_complete = (tid, seqnum)

def up_ff_store_complete():
    if pending_store_complete is not None:
        (tid, seqnum) = pending_store_complete
        state_storeInFlight[tid] = 0
        # batch-pop consecutive completed SQ head entries
        while not sq_empty and state_sq[state_sq_head].completed:
            state_sq[state_sq_head].valid = 0
            state_sq_head[tid] = (state_sq_head[tid] + 1) & (SQSize-1)
            state_sq_count[tid] -= 1
        pending_store_complete = None
```

**Writeback arbitration:** stores processed before loads in the same cycle (store priority) — delaying stores extends `storeInFlight` hold-off under TSO and delays partial-forwarding stall wakeup. Balanced alternative: store priority only when `storesToWB>0 && !storeInFlight`.

### 3.6 Store-to-Load Forwarding

See Section 3.3 Stage B and the SQ CAM (Section 2.4). Summary of invariants:
- **Physical addresses only** (post-translation) — virtual-address forwarding is prohibited (aliasing).
- **Youngest full match wins**; partial overlap from the youngest store → stall (do not compose multiple stores).
- Forwarded loads do **not** consume a D-Cache port.
- `FORWARDING_LATENCY` parameter: 0 = combinational (same cycle as `execute_load`); 1 = registered (recommended for `SQSize ≥ 16`).
- **Partial-forwarding stall:** per-load `stalled[i]` + `stalling_store_seq[i]` (HW-preferred) — only the stalling load blocks; younger non-dependent loads proceed. Wakeup on `storePostSend`/`completeStore` matching `stalling_store_seq` → `replay` to IQ. (A global per-thread `stalled` flag is the area-constrained alternative.)

### 3.7 Memory Ordering Violation Detection

- **Store-on-load violation** (Section 3.4 Stage C): when a store executes, scan younger loads; if any overlaps, raise `violation` (sticky) → full pipeline squash. **Oldest-store-wins** arbitration when multiple stores detect violations the same cycle.
- **Load-on-load violation** (gated by `LSQCheckLoads`): when a load executes, younger loads overlapping a snoop-marked older load are flagged `possible_load_violation` so a later snoop triggers re-execution.
- **Snoop-driven re-execution** (Section 1.7): always active regardless of `LSQCheckLoads`; under TSO all loads younger than a matching load are force-squashed.
- **StoreSet training:** `{store_pc, load_pc, store_seq, load_seq}` forwarded LSQ→IEW→IQ→MemDepUnit via `violation`.

**Recovery timing:** detection in cycle N → `violation` same cycle → IEW→Commit→LSQ backward bus (1 cycle) → `squash(violator_seqnum)` processed cycle N+1. **Total ≈ 2 cycles** (`1 + backward_bus_depth`).

### 3.8 Squash

`@update_ff` walks LQ and SQ from tail toward head at `SquashWidth` entries/cycle (parallel walks for LQ and SQ halve latency):
- **LQ:** invalidate all entries with `seqNum > squashed_seqnum`; clear `stalled`/`stalling_store_seq` for squashed loads.
- **SQ:** invalidate entries with `seqNum > squashed_seqnum` **and** `canWB==0`; **stop** at the first `canWB==1` entry (committed stores survive — they will still be written back). In-flight D-Cache responses for squashed loads are discarded.
- LL/SC reservations younger than the squash point are cleared.
- `squash_complete[tid]` pulsed when the walk finishes; the IQ must not issue any instruction for `tid` until then.

### 3.9 Store Conditional (SC) and Atomic (AMO)

- **AMO/SC:** dispatched to SQ via `insert_store` (identical to regular stores); `is_atomic`/`is_sc` captured at insert.
- At **execute**, AMO/SC set `canWB=1` immediately (writeback need not wait for commit); AMO data is **not** copied to `state_sq.data` (read-modify-write occurs at the D-Cache).
- **SC writeback** checks the LL reservation combinationally (`reservation_valid`/`reservation_addr`). On success → normal D-Cache store path. On failure → `completeStore` immediately with a 1-cycle `WritebackEvent` carrying the failure result.
- **AMO dual response:** combinational `execute_resp(is_load=0)` at execute (address computed, issued to D-Cache) **plus** an asynchronous `execute_resp(is_load=1)` carrying the old memory value when the D-Cache completes the atomic.
- AMOs/SCs are squash-immune (`canWB==1` survives squash); no forwarding from AMO SQ entries.

### 3.10 Strictly-Ordered / Predicated-False / Prefetch Loads

- **Predicated-false load** (`memAccPredicate=0`): bypass DTLB/CAM/D-Cache; `execute_resp` combinational same cycle with zero result.
- **Strictly-ordered load** not at LQ/ROB commit head: `eff_addr_valid` cleared, load rescheduled until it reaches the head.
- **Data-prefetch load:** skips SQ CAM scan, still accesses D-Cache.

---

## 4. Timing

### 4.1 Per-Load/Per-Store Latency

| Path | Latency from `execute_*` to `execute_resp` | Notes |
|------|---------------------------------------------|-------|
| Forwarded load (SQ CAM full hit) | `DTLB_HIT_CYCLES + FORWARDING_LATENCY` | Physical addr must be available before CAM scan |
| D-Cache load (no forward) | `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss) | Async via `dcache_resp` |
| Store execute (EA + data capture) | 0 cycles (combinational) | D-Cache not accessed |
| AMO execute (address compute) | 0 cycles (combinational) + async old-value response | Second `execute_resp` after D-Cache atomic |
| Predicated-false load | 0 cycles (combinational) | No D-Cache access |
| SC failure → writeback event | 1 cycle | `curTick+1` WritebackEvent |

### 4.2 Interface Handshake Latencies

| Operation | Latency | Notes |
|-----------|---------|-------|
| `insert_*` → entry visible in `state_*` | 1 cycle | CalleeIfcCL buffers, `@update_ff` commits |
| `commit_loads` → LQ entry freed | 1 cycle | Head pop at edge |
| `commit_stores` → `canWB` set | 1 cycle | Edge commit |
| `lsq_writeback_req` → `dcache_req` | 0 cycles (combinational) | `@update_once` issues immediately if ports free |
| Store committed cycle N → D-Cache send | ≥ N+1 | `writebackStores` runs after `commitStores` in IEW tick (1-cycle pipeline delay; bypassable if timing allows) |
| `dtlb_req` → `dtlb_resp` (hit) | `DTLB_HIT_CYCLES` (≥1) | Miss → variable page-walk latency |
| `dcache_req` → `dcache_resp` (hit) | `DCACHE_HIT_CYCLES` | Miss → variable |
| Violation detected → `squash` processed | 2 cycles | `1 + backward_bus_depth` |
| Snoop `snoop_inv` → `snoop_resp` | 0 cycles (same cycle) | LQ scan combinational |

### 4.3 TSO Store Serialization

Under TSO (`needsTSO=true`), `storeInFlight` enforces **at most one store in flight** to the D-Cache. Set when a store packet is sent; cleared when the D-Cache response completes the store (via `completeStore`). Subsequent store writebacks are gated until cleared. Under relaxed models (`needsTSO=false`) the gate is inactive and up to `min(storesToWB, StorePorts)` stores may be in flight; completions may arrive out of order. If a store is squashed after its packet is sent, `storeInFlight` remains set until the D-Cache response arrives (the packet is not cancelled).

### 4.4 Per-Cycle Phase Ordering (CL `sim_tick`)

```
Cycle N sim_tick():
  1. @update_ff  (Layer 5): commit pending_* to state_*
       - apply LQ/SQ inserts, commit canWB, squash walks, DTLB/DCache resp → state_*
       - clear storeInFlight on store completion; pop completed SQ head (batch)
       - reset-state on s.reset
  2. flip (double-buffer): state_* visible to combinational logic
  3. @update_once (Layers 2-4): read committed state_*, call CallerIfcCL
       - load execute: DTLB req / SQ CAM forward / D-Cache req
       - store execute: DTLB req / data capture (next_*) / violation scan
       - store writeback: dcache_req (is_load=0) gated by storeInFlight
       - snoop scan, retry/block signaling
  4. CalleeIfcCL methods (Layer 1): buffer new external requests into pending_*
       - insert_*, execute_*, commit_*, squash, dcache_resp, dtlb_resp, snoop_inv
```

### 4.5 Forwarding Latency Recommendation

`FORWARDING_LATENCY = 1` is recommended for `SQSize ≥ 16`. The 0-cycle path requires the full SQ CAM search (`SQSize × 4 × AddrWidth` bit-comparisons per load port), data mux, and byte-select to close in one cycle. `FORWARDING_LATENCY = 0` may be used for very small SQ (≤8).

---

## 5. Major Data Flows

### 5.1 Load: Dispatch → Issue → Forward/D-Cache → Writeback

```
IEW dispatch ──insert_load──> [pending_ins_load] ─@update_ff─> state_lq[tail]=Idle
IQ issue ──execute_load(vaddr)──> [pending_exec_load]
   @update_once:
     if !eff_addr_valid: dtlb_req(vaddr) ──> dtlb_resp(paddr) ─@update_ff─> state_lq.phys_addr
     SQ CAM (combinational, physical addr):
        full hit  ──execute_resp(forwarding_valid=1, data)──> IEW (Phase C writeback)
        partial   ──stall + reschedule_to_iq──> replay on store completion
        no hit    ──dcache_req(paddr,is_load=1)──> D-Cache
D-Cache ──dcache_resp(data)──> [pending_dcache_resp] ─@update_ff─> state_lq=Complete
                                  └──execute_resp(forwarding_valid=0, data)──> IEW
Commit ──commit_loads(seqnum)──> [pending_commit_load] ─@update_ff─> pop LQ head (free entry)
```

### 5.2 Store: Dispatch → Issue → Commit → D-Cache Writeback

```
IEW dispatch ──insert_store──> [pending_ins_store] ─@update_ff─> state_sq[tail]=Idle (canWB=0)
IQ issue ──execute_store(vaddr,data)──> [pending_exec_store]
   @update_once:
     if !eff_addr_valid: dtlb_req(vaddr) ──> dtlb_resp(paddr) ─@update_ff─> state_sq.phys_addr
     capture data+EA at edge (next_sq_data); AMO/SC set canWB
     violation scan (younger loads) ──violation──> IEW (if overlap)
     execute_resp(is_load=0) ──> IEW (store captured)
Commit ──commit_stores(seqnum)──> [pending_commit_store] ─@update_ff─> state_sq.canWB=1, storesToWB++
   @update_once (writeback_stores):
     if !storeInFlight (TSO) && store port free:
        dcache_req(paddr,is_load=0,data)──> D-Cache ; storeInFlight=1
D-Cache ──dcache_resp(store complete)──> [pending_store_complete]
   @update_ff: storeInFlight=0; batch-pop completed SQ head (free entry)
```

### 5.3 Violation → Squash

```
Store execute @update_once detects younger overlapping load
  ──violation(store_seq, load_seq)──> IEW (sticky until violation_ack)
  └──> IEW→IQ→MemDepUnit (StoreSet training)
  └──> IEW→Commit squash on backward bus (1 cycle)
Cycle N+1: squash(violator_seqnum) ─@update_ff─> LQ/SQ walk (SquashWidth/cycle)
  └──> squash_complete ──> IQ resumes issue
```

### 5.4 Snoop → Re-execution

```
D-Cache ──snoop_inv(addr)──> [pending_snoop]
  @update_once: scan all LQ entries (combinational)
    matching load ──ReExec──> re-issue via execute_load
    under TSO: all younger loads force-squashed
    LL/SC reservation cleared on match
  ──snoop_resp──> D-Cache (same cycle)
```

---

## 6. Control FSM States

### 6.1 Per-LQ-Entry FSM (3 bits)

| State | Description |
|-------|-------------|
| `Idle` | Allocated, awaiting issue. `execute_load` accepted. |
| `Translating` | DTLB request in flight; `eff_addr_valid=0`. Waiting on `dtlb_resp`. |
| `WaitingResp` | D-Cache load in flight (no forward); waiting on `dcache_resp`. |
| `Complete` | Result delivered via `execute_resp`; awaiting commit to free the entry. |
| `Stalled` | Partial-forwarding stall; `stalled=1`, waiting on stalling store completion → replay to IQ. |

**Transitions:** `Idle`→`Translating` (execute_load, needs translation) or `Idle`→`WaitingResp`/`Complete` (execute_load, paddr already valid + forward/DCache). `Translating`→`Idle` (DTLB hit applied at edge → re-evaluate forward/DCache next `@update_once`). `Translating`→`Stalled` if partial overlap detected after translation. `WaitingResp`→`Complete` on `dcache_resp`. `Stalled`→`Idle` on stalling-store completion (replay). `*`→`Idle` cleared on commit/squash.

### 6.2 Per-SQ-Entry FSM (2 bits)

| State | Description |
|-------|-------------|
| `Idle` | Allocated, awaiting issue. `execute_store` accepted. |
| `Translating` | DTLB in flight. |
| `Executed` | EA + data captured; `canWB` set if AMO/SC. Awaiting commit (regular store) or writeback (AMO/SC). |
| `Committed` | `canWB=1`, packet may be/has been sent to D-Cache. Awaiting completion → head pop. |

**Transitions:** `Idle`→`Translating` (execute_store). `Translating`→`Executed` (DTLB resp applied, data captured at edge). `Executed`→`Committed` (`commit_stores` sets `canWB`). `Committed`→freed (D-Cache completion → batch head pop). `Idle`/`Translating`/`Executed` (with `canWB==0`) → freed on squash; `Committed` (`canWB==1`) survives squash.

### 6.3 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `state_lq_head/tail/count[tid]` | 0 / 0 / 0 |
| `state_sq_head/tail/count[tid]` | 0 / 0 / 0 |
| `state_storeWBIt[tid]` | 0 |
| `state_storesToWB[tid]` | 0 |
| `state_storeInFlight[tid]` | 0 |
| `state_isStoreBlocked[tid]` | 0 |
| `state_cacheBlocked` | 0 |
| `state_lq[*].valid` / `state_sq[*].valid` | 0 |
| `state_lq[*].fsm` / `state_sq[*].fsm` | `Idle` |
| `state_lq[*].stalled` | 0 |
| All `pending_*` buffers | empty/None |
| `reservation_valid[tid]` | 0 |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `LQSize` | 32 | LQ entries per thread (power of two for bit-AND wraparound) |
| `SQSize` | 32 | SQ entries per thread (power of two) |
| `MaxThreads` | 1 | Hardware threads (one LSQUnit per thread) |
| `DCACHE_HIT_CYCLES` | 1 | Min cycles `dcache_req`→`dcache_resp` on hit |
| `DTLB_HIT_CYCLES` | 1 | Min cycles `dtlb_req`→`dtlb_resp` on hit (≥1, registered) |
| `FORWARDING_LATENCY` | 1 | 0=combinational forward, 1=registered (recommended for `SQSize≥16`) |
| `LoadPorts` | 2 | D-Cache load ports per cycle |
| `StorePorts` | 2 | D-Cache store ports per cycle |
| `needsTSO` | true | Enforce single-store-in-flight via `storeInFlight` |
| `SMTQueuePolicy` | Dynamic | LQ/SQ sharing: `Dynamic`/`Partitioned`/`Threshold` |
| `SMTThreshold` | — | Threshold for `Threshold` policy |
| `LSQDepCheckShift` | 0 | Address right-shift before violation comparison (cache-line alignment) |
| `LSQCheckLoads` | true | Enable load-on-load violation scanning (snoop re-exec always active) |
| `SquashWidth` | 4 | LQ/SQ entries invalidated per cycle during squash (8 for `LQSize/SQSize≤64`) |
| `WritebackWidth` | 2–4 | Store completions processable per cycle (batch-pop throughput) |
| `MaxDataBytes` | MaxVecRegLenInBytes | Max store data width (`DataWidth = MaxDataBytes×8`) |
| `ReqTagWidth` | log2(LQSize+SQSize) | DTLB req/resp tag width (`tag = lq_idx` or `LQSize + sq_idx`) |
| `ResponseBufferDepth` | `LoadPorts × DCACHE_HIT_CYCLES` | D-Cache response buffer depth (drives `dcache_resp_stall`) |
| `AddrWidth` | 48 (or 57) | Physical address width (CAM key) |
| `SeqNumWidth` | ≥48 | Instruction sequence number width |
| `FlagsWidth` | 12 | Compact request-flags encoding (LLSC/StrictlyOrdered/Release/Masked/STORE_NO_DATA/CACHE_BLOCK_ZERO/...) |
| `FaultWidth` | 8 | Fault encoding (NoFault/ReExec/PageTable/Alignment/...) |

> **Widths are symbolic** — derived: `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`, `SizeWidth = log2(MaxDataBytes+1)`.
