# LSQ — Load/Store Queue Block Specification

> **Parent spec:** [HW_Friendly_O3_Architecture_Spec.md](./HW_Friendly_O3_Architecture_Spec.md)
>
> **Source files:**
> [lsq.hh](../../../../src/cpu/o3/lsq.hh),
> [lsq_unit.hh](../../../../src/cpu/o3/lsq_unit.hh),
> [lsq_unit.cc](../../../../src/cpu/o3/lsq_unit.cc)

---

## 1. Block Overview

The LSQ is the memory-access back-end of the O3 pipeline. It sits between
the IEW stage (execution) and the D-Cache/DTLB subsystems. It is split into
two physically separate FIFOs per thread:

| Queue | gem5 type | Frees entries at | Direction |
|-------|-----------|-----------------|-----------|
| **Load Queue (LQ)** | `CircularQueue<LQEntry>` | commit (`pop_front`) | allocate at dispatch tail, retire at commit head |
| **Store Queue (SQ)** | `CircularQueue<SQEntry>` | D-cache writeback completion (`pop_front`) | allocate at dispatch tail, retire at writeback head |

Loads are *speculative* — they execute out-of-order and are freed at commit.
Stores are *non-speculative* in the SQ — they accumulate data after dispatch,
wait for commit, and are written back to D-cache one-at-a-time (TSO) or
with relaxed ordering. The SQ is **not** drained on squash; committed stores
(`canWB = true`) survive.

### 1.1 Top-Level Block Diagram

```
   IEW stage                        Memory subsystem
   ─────────                        ────────────────
  ┌─────────────────────────┐
  │ lsq_insert_load_valid   │──────────────────────┐
  │ lsq_insert_store_valid  │                      ▼
  │ lsq_execute_req_valid   │              ┌───────────────┐
  │ lsq_execute_is_load     │─────────────>│               │
  │ lsq_commit_load_seqnum  │              │     LSQ       │──── dtlb_req_*
  │ lsq_commit_store_seqnum │              │  (per-thread  │<─── dtlb_resp_*
  │ lsq_writeback_req       │              │   LQ + SQ)    │
  └─────────────────────────┘              │               │──── dcache_req_*
         ▲                                 │               │<─── dcache_resp_*
         │ lsq_execute_resp_valid          │               │
         │ lsq_execute_result              │               │<─── snoop_inv_*
         │ lsq_store_violation             │               │──── snoop_resp_*
         │ lsq_free_lq/sq_entries          └───────────────┘
         │ lsq_forwarding_valid/data              │ ▲
         │ lsq_writeback_*                        │ │ dcache_*_ports_free
         └────────────────────────────────────────┘ └── (port arbitration)
```

---

## 2. Detailed Functionality

### 2.1 LQ/SQ Entry Lifecycle

#### 2.1.1 LQ Entry (`LQEntry` / `LSQEntry`)

| Field | Type | Description |
|-------|------|-------------|
| `_inst` | DynInstPtr | Pointer to the owning instruction |
| `_request` | LSQRequest* | In-flight memory request (set at execute) |
| `_size` | uint32_t | Access size in bytes |
| `_valid` | bool | Entry is occupied |

Lifecycle: `insertLoad()` → allocate at tail → `executeLoad()` sets request →
D-cache response calls `completeDataAccess()` → `commitLoad()` clears entry
and pops from head.

#### 2.1.2 SQ Entry (`SQEntry`)

All `LQEntry` fields plus:

| Field | Type | Description |
|-------|------|-------------|
| `_data[MaxDataBytes]` | char[] | Store data payload (up to vector-register width) |
| `_canWB` | bool | Entry is eligible for D-cache writeback (set at commit) |
| `_committed` | bool | Packet has been sent to D-cache |
| `_completed` | bool | D-cache acknowledged the store |
| `_isAllZeros` | bool | Cache-block-zero style store (DC ZVA / WH64) |

Lifecycle: `insertStore()` → allocate at tail → `executeStore()` computes
effective address, writes data into `_data[]` → `commitStores()` sets
`canWB = true` → `writebackStores()` sends packet to D-cache →
`completeDataAccess()` or `completeStore()` sets `_completed = true`,
pops from head if this is the oldest entry.

### 2.2 Store-to-Load Forwarding

When a load executes (`read()` at [lsq_unit.cc:1339](../../../../src/cpu/o3/lsq_unit.cc#L1339)),
the LSQ scans the SQ from the load's SQ position backward to the SQ writeback
pointer (`storeWBIt`). For each store with a valid effective address and
non-zero size:

1. **Address range comparison** ([lsq_unit.cc:1429-1437](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1437)):
   Compute four booleans from the load range `[req_s, req_e)` and store range
   `[st_s, st_e)`:
   - `store_has_lower_limit` = `req_s >= st_s`
   - `store_has_upper_limit` = `req_e <= st_e`
   - `lower_load_has_store_part` = `req_s < st_e`
   - `upper_load_has_store_part` = `req_e > st_s`

2. **Three outcomes** ([lsq_unit.cc:1439-1471](../../../../src/cpu/o3/lsq_unit.cc#L1439-L1471)):

| Outcome | Condition | Action |
|---------|-----------|--------|
| **Full forwarding** | `store_has_lower_limit && store_has_upper_limit` and not masked/LLSC/atomic | Copy store data to load's `memData`, schedule `WritebackEvent` at `curTick()` (0-cycle, combinational forwarding). Return `NoFault`. |
| **Partial forwarding** | Any overlap exists but not full coverage | Stall the LSQ (`stalled = true`), record `stallingStoreIsn` / `stallingLoadIdx`, call `rescheduleMemInst()`, discard request. Load will replay when the store completes. |
| **No forwarding** | No overlap | Fall through to D-cache access. |

3. **Forwarding latency**: gem5 schedules the `WritebackEvent` at `curTick()`
   — effectively **combinational (0 additional cycles)** at
   [lsq_unit.cc:1543-1546](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1546).
   A hardware implementation with a CAM-based SQ can replicate this
   as a same-cycle forwarding path.

4. **LLSC exclusion**: Loads with `isLLSC()` flag do not accept forwarded data
   — they may partially overlap but never fully forward
   ([lsq_unit.cc:1447](../../../../src/cpu/o3/lsq_unit.cc#L1447)).

5. **Atomic exclusion**: Atomic store entries do not contain valid data for
   forwarding ([lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445)).

### 2.3 DTLB Translation

Translation is initiated inside `inst->initiateAcc()` which creates an
`LSQRequest` and calls `initiateTranslation()`. The LSQRequest state machine
governs the translation lifecycle (see Section 5).

**DTLB request flow:**
1. `LSQRequest::initiateTranslation()` sends the virtual address to the MMU/DTLB.
2. DTLB responds via `finish()` callback with physical address or fault.
3. If `isTranslationDelayed()` (DTLB miss / page walk), the execute path
   returns early without completing the access
   ([lsq_unit.cc:632-633](../../../../src/cpu/o3/lsq_unit.cc#L632-L633)).
4. After the page walk completes, DTLB re-calls `finish()` and the request
   proceeds to the D-cache access phase.

**Split (unaligned) accesses**: A `SplitDataRequest` creates multiple
sub-requests, each translated independently. The `PartialFault` state handles
the case where some fragments fault and others do not.

### 2.4 D-Cache Access

After translation completes, the LSQ sends a packet to the D-cache via
`LSQRequest::sendPacketToCache()` → `LSQUnit::trySendPacket()`:

1. Check `lsq->cachePortAvailable(isLoad)` — separate load/store port budgets.
2. If available, call `dcachePort->sendTimingReq(data_pkt)`.
3. On success: `cachePortBusy(isLoad)` increments the used-port counter,
   `request->packetSent()`.
4. On failure (NAK): set `cacheBlocked(true)` or push to retry/block queue
   ([lsq_unit.cc:1623-1628](../../../../src/cpu/o3/lsq_unit.cc#L1623-L1628)).

**Response path**: `DcachePort::recvTimingResp()` → `LSQUnit::recvTimingResp()`
→ `LSQRequest::recvTimingResp()` → `completeDataAccess()`
→ `writeback()` → `inst->completeAcc()` → `instToCommit()`.

### 2.5 Memory Ordering Violations

**Store violation check** (`checkViolations()` at
[lsq_unit.cc:526](../../../../src/cpu/o3/lsq_unit.cc#L526)):
When a store executes, the LSQ scans all loads younger than the store
(`store_inst->lqIt` forward to `loadQueue.end()`). If any load with a valid
effective address overlaps the store's address range, a **memory ordering
violation** is raised — the load incorrectly executed before the store.

- The violator is recorded in `memDepViolator`.
- `lsq_store_violation` is asserted to IEW, which triggers a **full pipeline
  squash** via `squashDueToMemOrder()` at [iew.cc:1334-1337](../../../../src/cpu/o3/iew.cc#L1334-L1337).
- The StoreSet predictor is trained (via `mdu_violation_valid`) to avoid
  future violations.

**Load violation check**: When a load executes, it checks for external snoop
invalidations that arrived since the load was issued (`hitExternalSnoop` flag).
If a snoop hit is detected on an overlapping address, the load is squashed
(see Section 2.8).

### 2.6 LL/SC (Load-Linked / Store-Conditional)

| Operation | gem5 function | Behavior |
|-----------|---------------|----------|
| **LL execute** | `handleLockedRead()` at [lsq_unit.cc:1387](../../../../src/cpu/o3/lsq_unit.cc#L1387) | Records the linked address in per-thread ISA state. |
| **SC writeback** | `handleLockedWrite()` at [lsq_unit.cc:891](../../../../src/cpu/o3/lsq_unit.cc#L891) | Checks reservation; if valid, allows store to proceed. If invalid, SC fails — store completes instantly with a failure result written to the destination register. |
| **Snoop clear** | `handleLockedSnoop()` at [lsq_unit.cc:454](../../../../src/cpu/o3/lsq_unit.cc#L454) / `handleLockedSnoopHit()` at [lsq_unit.cc:473](../../../../src/cpu/o3/lsq_unit.cc#L473) | Any invalidation matching the linked address clears the reservation. `handleLockedSnoop()` is called for all contexts on every snoop; `handleLockedSnoopHit()` is called on specific LQ entries whose address matches the snoop. |

SC stores are dispatched as stores to the SQ via `insertStore()` (same as regular
stores) but use `insertNonSpec()` for IQ insertion, making them non-speculative
in the issue queue. They do not participate in squash recovery.

### 2.7 AMO (Atomic Memory Operation)

- AMOs are dispatched as stores to the SQ (for address tracking) and
  simultaneously as non-speculative entries in the IQ.
- They follow the **store execution path** through the LSQ but produce a
  **load-like result** (the previous memory value) that must be written back
  to the destination register.
- `lsq_execute_resp_valid` with `lsq_execute_result` provides the old value.
- AMOs are non-speculative — they issue only after all prior instructions
  have committed — so they do not participate in squash recovery.

### 2.8 TSO Single-Store-In-Flight Constraint

Under TSO (Total Store Order), the LSQ enforces that **at most one store is
in flight to the D-cache at a time**.

Implementation ([lsq_unit.hh:514](../../../../src/cpu/o3/lsq_unit.hh#L514),
[lsq_unit.cc:823](../../../../src/cpu/o3/lsq_unit.cc#L823)):

```
writebackStores() loop condition:
    storesToWB > 0
    && storeWBIt.dereferenceable()
    && storeWBIt->canWB()
    && ((!needsTSO) || (!storeInFlight))   ← TSO gate
    && lsq->cachePortAvailable(false)
```

| Event | Flag action |
|-------|-------------|
| Store packet sent to cache | `storeInFlight = true` ([lsq_unit.cc:1093](../../../../src/cpu/o3/lsq_unit.cc#L1093)) |
| Store response received | `storeInFlight = false` ([lsq_unit.cc:1207](../../../../src/cpu/o3/lsq_unit.cc#L1207)) |

Under relaxed memory models (e.g., ARM weak ordering), `needsTSO = false` and
the constraint is inactive.

### 2.9 Snoop Invalidation

The D-cache port is a **snooping port** (`isSnooping() = true`). When a
cache invalidation arrives from another core:

1. `checkSnoop()` at [lsq_unit.cc:443](../../../../src/cpu/o3/lsq_unit.cc#L443)
   scans all LQ entries.
2. The **head load** is checked for LL/SC reservation conflicts
   ([lsq_unit.cc:470-474](../../../../src/cpu/o3/lsq_unit.cc#L470-L474)).
3. **All subsequent loads** are scanned:
   - Under **TSO** (`needsTSO = true`): once a matching load is found,
     `force_squash = true` — **all subsequent loads** are marked for
     re-execution, not just the matching one
     ([lsq_unit.cc:490-494](../../../../src/cpu/o3/lsq_unit.cc#L490-L494)).
     This is a conservative but correct approach ensuring no load reordering
     past the invalidated address.
   - Matching loads get `ReExec` fault → `setStateToFault()`.
   - Non-matching loads with `possibleLoadViolation` set also get squashed.

### 2.10 Squash Handling

On `bc_iew_squash` or `bc_rob_squashing`, `squash(squashed_seq_num)` is called:

1. **LQ**: Walk from tail backward. All entries with `seqNum > squashed_seq_num`
   are invalidated and popped. If the squashed entry is the stalling load,
   clear `stalled` flag.
   ([lsq_unit.cc:950-983](../../../../src/cpu/o3/lsq_unit.cc#L950-L983))

2. **SQ**: Walk from tail backward. Entries with `seqNum > squashed_seq_num`
   and `canWB = false` (uncommitted) are invalidated and popped.
   **Committed stores** (`canWB = true`) are **not squashed** — they survive
   and will be written back to D-cache.
   ([lsq_unit.cc:1026-1057](../../../../src/cpu/o3/lsq_unit.cc#L1026-L1057))

3. **In-flight D-cache requests**: If a squashed load has an in-flight request,
   the LSQRequest detects `squashed()` on the response path and discards the
   result (`ignoredResponses` stat).

4. **LL/SC reservations**: Any reservations younger than the squash point must
   be cleared.

5. **memDepViolator**: Cleared if the violator's seqNum is beyond the squash
   point ([lsq_unit.cc:1022-1024](../../../../src/cpu/o3/lsq_unit.cc#L1022-L1024)).

A hardware implementation must walk LQ and SQ at `SquashWidth` entries per
cycle.

### 2.11 Store Writeback Pipeline Delay

In gem5, `writebackStores()` is called **before** `commitStores()` within the
same IEW tick ([iew.cc:1480](../../../../src/cpu/o3/iew.cc#L1480) vs
[iew.cc:1494](../../../../src/cpu/o3/iew.cc#L1494)). This means stores
committed in cycle N are not written back to the D-cache until cycle N+1 at
the earliest. The `lsq_writeback_req` signal is asserted one or more cycles
after the store's commit signal.

### 2.12 Memory Replay / Retry Paths

Four distinct paths handle memory instruction failures:

| Path | gem5 function | When used |
|------|---------------|-----------|
| **Reschedule** | `rescheduleMemInst()` | Partial store-to-load forwarding; strictly-ordered loads not yet at commit head. Marks instruction for later re-issue but does NOT put it on the ready list. |
| **Replay** | `replayMemInst()` | Blocking store completes ([lsq_unit.cc:1078](../../../../src/cpu/o3/lsq_unit.cc#L1078), [lsq_unit.cc:1201](../../../../src/cpu/o3/lsq_unit.cc#L1201)). Puts all previously rescheduled instructions back onto the ready list. Second phase of reschedule→replay protocol. |
| **Retry** | `retryMemInst()` | D-cache NAK when cache is NOT blocked. Pushes instruction onto retry list for next cycle ([lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc#L1625)). |
| **Block** | `blockMemInst()` | D-cache NAK when cache IS blocked. Instruction blocked indefinitely until `cacheUnblocked()` ([lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627)). |

---

## 3. Interface Signal Tables

### 3.1 IEW → LSQ (Insert / Execute / Commit)

Source: Section 3.3.8 of the parent spec.

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` | 1 | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Load instruction (see Section 6.1 for fields) |
| `lsq_insert_store_valid` | 1 | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Store instruction (see Section 6.1 for fields) |
| `lsq_insert_is_atomic` | 1 | Insert as atomic (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_store_cond`. |
| `lsq_insert_is_store_cond` | 1 | Insert as store conditional (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_atomic`. |
| `lsq_execute_req_valid` | 1 | Request load/store execution |
| `lsq_execute_is_load` | 1 | 1=Load execution, 0=Store execution (selects internal LSQ path) |
| `lsq_execute_inst` | DynInstWidth | Instruction to execute (see Section 6.2 for fields) |
| `lsq_commit_load_seqnum` | SeqNumWidth | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | Commit stores up to this seqNum |
| `lsq_writeback_req` | 1 | Request store writeback to D-cache (asserted ≥1 cycle after commit) |

### 3.2 LSQ → IEW (Response / Status)

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_ack` | 1 | Insertion acknowledged |
| `lsq_insert_full` | 1 | LSQ full (insertion rejected) |
| `lsq_execute_resp_valid` | 1 | Execute result valid. For loads: asserted `DCACHE_HIT_CYCLES` cycles after `lsq_execute_req_valid` (registered). For stores: combinational (same cycle). Store-to-load forwarding (SQ hit): combinational. |
| `lsq_execute_resp_is_load` | 1 | Response is for a load (1) or store (0). For loads, `lsq_execute_result` carries loaded data. For stores, only `lsq_execute_fault` is meaningful. AMOs follow the store path but also produce a load-like result. |
| `lsq_execute_fault` | FaultWidth | Fault from memory access |
| `lsq_execute_result` | DataWidth | Load result data (valid for loads and AMOs; unused for stores) |
| `lsq_free_lq_entries` | log2(LQSize+1) | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | Available SQ entries |
| `lsq_store_violation` | 1 | Memory ordering violation detected — triggers full pipeline squash |
| `lsq_forwarding_data` | DataWidth | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | Forwarding data is valid |
| `lsq_writeback_req_to_dcache` | 1 | Store writeback to D-cache port |
| `lsq_writeback_addr` | AddrWidth | Store physical address |
| `lsq_writeback_data` | DataWidth | Store data |
| `lsq_writeback_size` | SizeWidth | Store size |

### 3.3 LSQ ↔ D-Cache Interface

Source: Section 3.3.9 of the parent spec.

#### LSQ → D-Cache (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_req_valid` | 1 | D-cache request valid |
| `dcache_req_addr` | AddrWidth | Physical memory address |
| `dcache_req_is_load` | 1 | 1=Load, 0=Store |
| `dcache_req_data` | DataWidth | Store data (for stores) |
| `dcache_req_size` | SizeWidth | Access size |
| `dcache_req_flags` | FlagsWidth | Request flags (LLSC, strictly-ordered, etc.) |

#### D-Cache → LSQ (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_resp_valid` | 1 | Response valid |
| `dcache_resp_data` | DataWidth | Load data |
| `dcache_resp_fault` | FaultWidth | Fault encountered |
| `dcache_resp_retry` | 1 | Retry request later (NAK) |

### 3.4 LSQ ↔ DTLB Interface

Source: Section 3.3.18 of the parent spec.

#### LSQ → DTLB (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req_valid` | 1 | Translation request valid |
| `dtlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `dtlb_req_tid` | ThreadIdWidth | Thread ID |
| `dtlb_req_is_load` | 1 | 1=Load (Read), 0=Store (Write) |

#### DTLB → LSQ (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_resp_valid` | 1 | Translation complete |
| `dtlb_resp_paddr` | AddrWidth | Translated physical address |
| `dtlb_resp_fault` | FaultWidth | Translation fault (if any) |
| `dtlb_resp_miss` | 1 | Translation miss — page table walk required. Stall and re-issue after walk completes. Corresponds to `LSQRequest` in `Translation` state with `isTranslationDelayed() == true`. |

### 3.5 D-Cache Snoop → LSQ Interface

Source: Section 3.3.19 of the parent spec.

#### D-Cache → LSQ (snoop invalidation)

| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_inv_valid` | 1 | Snoop invalidation request from another core |
| `snoop_inv_addr` | AddrWidth | Address being invalidated |

#### LSQ → D-Cache (snoop response)

| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_resp_valid` | 1 | Snoop processed |
| `snoop_violation` | 1 | Memory ordering violation detected (load must re-execute) |

### 3.6 D-Cache Port Arbitration

Source: Section 3.3.20 of the parent spec.

#### D-Cache → LSQ (port status)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_load_ports_free` | log2(LoadPorts+1) | Available load ports this cycle |
| `dcache_store_ports_free` | log2(StorePorts+1) | Available store ports this cycle |

Port accounting in gem5 ([lsq.hh:926-936](../../../../src/cpu/o3/lsq.hh#L926-L936)):

| Counter | Reset condition | Incremented by |
|---------|-----------------|----------------|
| `usedLoadPorts` | Each cycle (tick) | `cachePortBusy(true)` on successful load send |
| `usedStorePorts` | Each cycle (tick) | `cachePortBusy(false)` on successful store send |
| `cacheBlocked` | On retry | Set when `sendTimingReq()` returns false |

### 3.7 LL/SC Signals

| Signal | Direction | Description |
|--------|-----------|-------------|
| `lsq_ll_set_reservation` | LSQ internal | Set linked address when LL executes |
| `lsq_sc_check_reservation` | LSQ internal | Check reservation when SC executes; returns pass/fail |
| `lsq_ll_clear_reservation` | LSQ internal | Clear reservation on snoop hit or squash |

---

## 4. Timing

### 4.1 Load Latency

| Scenario | Latency | Source |
|----------|---------|--------|
| **D-cache hit** | `DCACHE_HIT_CYCLES` (configurable) | `lsq_execute_resp_valid` asserted `DCACHE_HIT_CYCLES` cycles after `lsq_execute_req_valid`. In gem5, D-cache uses asynchronous callback via `recvTimingResp()`. |
| **D-cache miss** | Variable | Depends on L2/LLC/memory latency. Load is held in LQ until response. |
| **DTLB miss** | Variable | Page table walk latency. Load returns early from execute; re-issues after walk. |
| **Store-to-load forwarding** | 0 cycles (combinational) | `WritebackEvent` scheduled at `curTick()` ([lsq_unit.cc:1546](../../../../src/cpu/o3/lsq_unit.cc#L1546)). SQ CAM lookup is same-cycle. |

### 4.2 Store Writeback Latency

| Phase | Timing | Notes |
|-------|--------|-------|
| Dispatch → Execute | Variable | Store dispatched, waits for address computation |
| Execute → Commit | Variable | Store computes effective address, waits at ROB head |
| Commit → Writeback | ≥1 cycle | `writebackStores()` called before `commitStores()` in same IEW tick. Stores committed in cycle N are eligible for writeback in cycle N+1. |
| Writeback → Complete | `DCACHE_HIT_CYCLES` | D-cache response for stores; clears `storeInFlight` (TSO). |

### 4.3 TSO Store Serialization

Under TSO, consecutive store writebacks are separated by at least
`DCACHE_HIT_CYCLES` cycles (one store in flight at a time). Effective store
bandwidth = 1 store / `DCACHE_HIT_CYCLES` cycles.

---

## 5. State Machines

### 5.1 LSQRequest State Machine

Source: [lsq.hh:257-264](../../../../src/cpu/o3/lsq.hh#L257-L264).

```
                 ┌──────────────┐
                 │  NotIssued   │  (initial state after LSQRequest creation)
                 └──────┬───────┘
                        │ initiateTranslation()
                        ▼
                 ┌──────────────┐
            ┌───>│ Translation  │  (waiting for DTLB response)
            │    └──────┬───────┘
            │           │ finish() callback
            │           ▼
            │    ┌──────────────┐
            │    │    Fault     │  (translation fault — entire access faults)
            │    └──────────────┘
            │           │
            │    ┌──────────────┐
            │    │ PartialFault  │  (split access: some fragments fault,
            │    └──────┬───────┘   others succeed)
            │           │ isMemAccessRequired() → true for loads
            │           ▼
            │    ┌──────────────┐
            └───>│   Request    │  (translation done, send packet to D-cache)
                 └──────────────┘
```

**Key state predicates:**

| Predicate | Condition | Usage |
|-----------|-----------|-------|
| `isDelayed()` | `Flag::Delayed` set by `markDelayed()` | Translation is waiting for page walk |
| `isTranslationBlocked()` | state=Translation && TranslationStarted && !TranslationFinished | Translation in progress, not yet done |
| `isTranslationComplete()` | TranslationStarted && state != Translation | Ready to send to cache |
| `isMemAccessRequired()` | state=Request \|\| (state=PartialFault && isLoad) | Whether D-cache access is needed |
| `isSent()` | `Flag::Sent` set | Packet sent to D-cache |
| `isComplete()` | `Flag::Complete` set | Memory access fully done |
| `isAnyOutstandingRequest()` | numInTranslationFragments>0 \|\| _numOutstandingPackets>0 \|\| (WritebackScheduled && !WritebackDone) | Cannot release yet |

### 5.2 LSQRequest Flag Summary

Source: [lsq.hh:225-253](../../../../src/cpu/o3/lsq.hh#L225-L253).

| Flag | Bit | Description |
|------|-----|-------------|
| `IsLoad` | 0x0001 | Request is a load |
| `WriteBackToRegister` | 0x0002 | Needs register writeback (load, SC, or AMO) |
| `Delayed` | 0x0004 | Translation delayed (page walk) |
| `IsSplit` | 0x0008 | Unaligned access split into fragments |
| `TranslationStarted` | 0x0010 | At least one translation sent to TLB |
| `TranslationFinished` | 0x0020 | All translations complete |
| `Sent` | 0x0040 | Packet sent to D-cache |
| `Retry` | 0x0080 | Sticky: needs retry (set on NAK, never auto-cleared) |
| `Complete` | 0x0100 | Memory access complete |
| `TranslationSquashed` | 0x0200 | Translation was squashed (self-owned path) |
| `Discarded` | 0x0400 | Request discarded (e.g., partial forwarding) |
| `LSQEntryFreed` | 0x0800 | LSQ entry freed (request is now self-owned) |
| `WritebackScheduled` | 0x1000 | Store writeback event scheduled |
| `WritebackDone` | 0x2000 | Store writeback completed |
| `IsAtomic` | 0x4000 | Atomic memory operation |

### 5.3 LSQRequest Ownership / Lifetime

The LSQRequest transitions between two ownership domains:

1. **LSQ-owned** (normal): Created by `LSQUnit`, stored in `LQEntry._request`
   or `SQEntry._request`. Freed when the entry is cleared.

2. **Self-owned** (orphan): Created when the LSQ entry is freed
   (`LSQEntryFreed`) or discarded (`Discarded`) while an in-flight
   translation or D-cache packet is still outstanding. The request
   self-destructs when `isAnyOutstandingRequest()` returns false
   ([lsq.hh:332-337](../../../../src/cpu/o3/lsq.hh#L332-L337)).

### 5.4 Load Entry Lifecycle (gem5 function call sequence)

```
Dispatch:       insertLoad(inst)
                    └─> loadQueue.advance_tail(); loadQueue.back().set(inst)

Execute:        executeLoad(inst)  →  inst->initiateAcc()
                    ├─> LSQRequest created, initiateTranslation()
                    ├─> DTLB finish() → sendPacketToCache()
                    └─> read(request, load_idx)
                         ├─> SQ scan for forwarding → writeback (0-cycle) or stall
                         └─> trySendPacket() → D-cache

Response:       recvTimingResp(pkt) → completeDataAccess(pkt)
                    ├─> inst->completeAcc(pkt)  (load data ready)
                    └─> writeback(inst, pkt) → instToCommit(inst)

Commit:         commitLoads(seqNum)
                    └─> loadQueue.front().clear(); loadQueue.pop_front()
```

### 5.5 Store Entry Lifecycle (gem5 function call sequence)

```
Dispatch:       insertStore(inst)
                    └─> storeQueue.advance_tail(); storeQueue.back().set(inst)

Execute:        executeStore(inst)  →  inst->initiateAcc()
                    ├─> LSQRequest created, initiateTranslation()
                    ├─> DTLB finish() → buildPackets()
                    └─> write(request, data, store_idx)
                         └─> memcpy data into storeQueue[idx]._data[]

Commit:         commitStores(seqNum)
                    └─> store.canWB() = true; ++storesToWB

Writeback:      writebackStores()                          [cycle N+1]
                    ├─> store.committed() = true
                    ├─> buildPackets(), sendPacketToCache()
                    └─> storePostSend()
                         ├─> storeInFlight = true (TSO)
                         └─> storeWBIt++

Complete:       completeDataAccess(pkt) → completeStore(it)
                    ├─> store.completed() = true
                    ├─> storeInFlight = false (TSO)
                    └─> pop_front if oldest
```

---

## 6. DynInst Field Tables

### 6.1 Insert DynInst Fields (`lsq_insert_load_inst` / `lsq_insert_store_inst`)

Source: Section 3.4.11 of the parent spec.

| Field | Width | Description |
|-------|-------|-------------|
| `lsqii_seqnum` | SeqNumWidth | Global instruction sequence number |
| `lsqii_tid` | ThreadIdWidth | Thread ID |
| `lsqii_pc` | AddrWidth | Instruction PC |
| `lsqii_is_load` | 1 | Is a load (1) or store (0) — implicit from signal name |
| `lsqii_eff_addr` | AddrWidth | Effective virtual address (stores only, if known) |
| `lsqii_mem_size` | SizeWidth | Memory access size in bytes |
| `lsqii_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqii_mem_data` | DataWidth | Store data (stores only) |
| `lsqii_is_atomic` | 1 | Atomic memory operation |

### 6.2 Execute DynInst Fields (`lsq_execute_inst`)

Source: Section 3.4.12 of the parent spec.

| Field | Width | Description |
|-------|-------|-------------|
| `lsqei_seqnum` | SeqNumWidth | Sequence number |
| `lsqei_tid` | ThreadIdWidth | Thread ID |
| `lsqei_is_load` | 1 | Is a load instruction |
| `lsqei_eff_addr` | AddrWidth | Effective virtual address |
| `lsqei_phys_eff_addr` | AddrWidth | Physical address (after TLB translation) |
| `lsqei_mem_size` | SizeWidth | Memory access size |
| `lsqei_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqei_mem_data` | DataWidth | Store data (stores) |
| `lsqei_lq_idx` | log2(LQSize+1) | LQ index (loads) |
| `lsqei_sq_idx` | log2(SQSize+1) | SQ index (stores) |
| `lsqei_is_atomic` | 1 | Atomic memory operation |

---

## 7. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `LQSize` | int | 32 | Number of load queue entries per thread |
| `SQSize` | int | 32 | Number of store queue entries per thread |
| `DCACHE_HIT_CYCLES` | int | 1 | Cycles from `dcache_req_valid` to `dcache_resp_valid` for a hit. `1` enables single-cycle load-to-use. |
| `LoadPorts` | int | 2 | Number of D-cache load ports per cycle |
| `StorePorts` | int | 2 | Number of D-cache store ports per cycle |
| `needsTSO` | bool | true | Enforce Total Store Order (single-store-in-flight) |
| `SMTQueuePolicy` | enum | Dynamic | LQ/SQ sharing policy for SMT: `Dynamic`, `Partitioned`, or `Threshold` |
| `SMTThreshold` | int | — | Threshold for `Threshold` sharing policy |
| `LSQDepCheckShift` | int | 0 | Right-shift applied to addresses before dependency checking (reduces false violations at cache-line granularity) |
| `LSQCheckLoads` | bool | true | Enable load-on-load violation checking via snoop tracking |
| `SquashWidth` | int | — | Entries walked per cycle during squash (from parent spec Section 5.1) |
| `MaxDataBytes` | int | MaxVecRegLenInBytes | Maximum store data width (matches vector register width) |

---

## 8. gem5 Deviations

### 8.1 Unified Execute Interface

gem5 has separate `executeLoad()` and `executeStore()` methods
([lsq.hh:721-724](../../../../src/cpu/o3/lsq.hh#L721-L724)). This spec
consolidates them into a single `lsq_execute_req` with an
`lsq_execute_is_load` qualifier bit. The LSQ internally bifurcates:

- **`lsq_execute_is_load = 1`**: Calls `executeLoad()` → `inst->initiateAcc()`
  → SQ scan for forwarding → D-cache read.
- **`lsq_execute_is_load = 0`**: Calls `executeStore()` → `inst->initiateAcc()`
  → compute effective address → write data into SQ. Does NOT access D-cache
  until writeback.

### 8.2 Separate Commit/Writeback Signals

gem5 uses `commitStores()` + `writebackStores()` as two function calls within
the same IEW tick. This spec exposes `lsq_commit_store_seqnum` and
`lsq_writeback_req` as separate signals, with the understanding that
writeback is asserted ≥1 cycle after commit (Section 2.11).

### 8.3 Asynchronous D-Cache Model

gem5's D-cache uses asynchronous callbacks (`recvTimingResp()`), making the
load latency entirely dependent on the cache configuration. A hardware
implementation must fix `DCACHE_HIT_CYCLES` as a design parameter. The
`lsq_execute_resp_valid` signal timing for loads is `DCACHE_HIT_CYCLES`
cycles after the request, not combinational.

### 8.4 Split Data Requests

gem5 handles unaligned accesses spanning cache-line boundaries via
`SplitDataRequest` with independently-translated fragments and a
`PartialFault` state. A hardware implementation may simplify this to a
single translation per access with a second translation cycle for the
second cache line, eliminating the `PartialFault` state but requiring
handling of the case where the second translation faults.

### 8.5 LSQRequest Self-Ownership

gem5's `LSQRequest` can outlive its owning `LSQEntry` when squashed during
an in-flight translation or D-cache access. The request becomes self-owned
and self-destructs when all outstanding operations complete
([lsq.hh:319-337](../../../../src/cpu/o3/lsq.hh#L319-L337)). A hardware
implementation must ensure that in-flight D-cache requests from squashed
loads are cancelled or their responses discarded. The `ignoredResponses`
stat tracks discarded responses.

### 8.6 Store-to-Load Forwarding Latency

gem5 schedules forwarding at `curTick()` (zero additional cycles). This is a
**combinational** path in the SQ CAM. A hardware implementation should
replicate this as a same-cycle forwarding path from the SQ data array to
the load result bus, gated by the address comparator and size/offset logic.
