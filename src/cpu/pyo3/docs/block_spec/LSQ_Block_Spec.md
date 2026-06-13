# LSQ — Load/Store Queue Block Specification

> **Parent spec:** [HW_Friendly_O3_Architecture_Spec.md](./HW_Friendly_O3_Architecture_Spec.md)
>
> **Phased Execution Integration:** [phased_execution_implementation.md](../changes/pyisa_Execute_Adaptation/phased_execution_implementation.md)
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
| **Store Queue (SQ)** | `CircularQueue<SQEntry>` | D-cache writeback completion or skip (`pop_front`) | allocate at dispatch tail, retire at writeback head |

Loads are *speculative* — they execute out-of-order and are freed at commit.
Stores are *non-speculative* in the SQ — they accumulate data after dispatch,
wait for commit, and are written back to D-cache one-at-a-time (TSO) or
with relaxed ordering. The SQ is **not** drained on squash; committed stores
(`canWB = true`) survive.

### 1.1 SMT Architecture

The LSQ contains one `LSQUnit` per thread ([lsq.hh:987](../../../../src/cpu/o3/lsq.hh#L987)).
Each `LSQUnit` has its own LQ, SQ, and internal state. Thread-level
operations (`insertLoad`, `executeLoad`, `commitLoads`, `squash`, etc.)
dispatch to the per-thread unit via `thread[tid]`. Entry allocation is
governed by `SMTQueuePolicy`:

| Policy | `maxLSQAllocation` | Description |
|--------|---------------------|-------------|
| `Dynamic` | `LQEntries` / `SQEntries` | Threads share the full pool; first-come-first-served |
| `Partitioned` | `entries / numThreads` | Equal static partition per thread |
| `Threshold` | `SMTThreshold` | Each thread capped at threshold; remainder shared |

**Cross-thread ordering:** Each thread's LSQUnit operates independently — there
are no cross-thread ordering constraints enforced within the LSQ itself. Memory
ordering between threads is maintained by the D-cache coherence protocol: a
store from thread T0 becomes visible to thread T1 only after the store
writeback completes and the coherence protocol propagates the update. Snoop
invalidations from the coherence subsystem are broadcast to all threads'
`checkSnoop()` methods ([lsq.cc:472-474](../../../../src/cpu/o3/lsq.cc#L472-L474)),
ensuring that loads in any thread observe coherence events. Under TSO, the
per-thread `storeInFlight` flag serializes stores within a single thread but
does not constrain cross-thread store ordering — that responsibility belongs to
the cache coherence protocol.

### 1.2 Top-Level Block Diagram

```
   IEW stage                        Memory subsystem
   ─────────                        ────────────────
  ┌─────────────────────────┐
  │ lsq_insert_load_valid   │──────────────────────┐
  │ lsq_insert_store_valid  │                      ▼
  │ lsq_insert_thread       │              ┌───────────────┐
  │ lsq_execute_req_valid   │              │               │
  │ lsq_execute_is_load     │─────────────>│               │
  │ lsq_commit_load_seqnum  │              │     LSQ       │──── dtlb_req_*
  │ lsq_commit_store_seqnum │              │  (per-thread  │<─── dtlb_resp_*
  │ lsq_commit_thread       │              │   LQ + SQ)    │
  │ lsq_writeback_req       │              │               │──── dcache_req_*
  └─────────────────────────┘              │               │<─── dcache_resp_*
         ▲                                 │               │
         │ lsq_execute_resp_valid          │               │<─── snoop_inv_*
         │ lsq_execute_result              │               │──── snoop_resp_*
         │ lsq_store_violation             └───────────────┘
         │ lsq_store_violator_seqnum               │ ▲
         │ lsq_free_lq/sq_entries                  │ │ dcache_*_ports_free
         │ lsq_forwarding_valid/data               │ │ (port arbitration)
         │ lsq_writeback_req_to_dcache             │ │
         │ lsq_writeback_addr/data/size            │ │
         │ iew_has_stores_to_wb ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘ │
         │   (routed via IEW to Commit;              │
         │    per-thread storesToWB > 0)              │
         └────────────────────────────────────────────┘
         ┌───────────────────────────────────────────┐
         │  mdu_violation_valid → IEW → IQ → MemDepUnit
         │  (violation training path; IEW forwards
         │   {store, violator} pair to IQ, IQ forwards
         │   to MemDepUnit for StoreSet prediction)
         └───────────────────────────────────────────┘
```

---

## 2. Detailed Functionality

### 2.1 Phased Execution Integration

The LSQ integrates with the PyISA three-phase execution model for RISC-V instructions. This decomposition separates operand reading, computation, and result writing into distinct phases, with special handling for LSU instructions that require memory access.

#### 2.1.1 Three-Phase Execution Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Phased Execution Pipeline                             │
├─────────────────────────────────────────────────────────────────────────┤
│  Phase A        Phase B         Phase B2         Phase C                │
│  read_operands  compute()       mem_access()     write_results()        │
│      │              │               │                │                  │
│      ▼              ▼               ▼                ▼                  │
│  ┌────────┐    ┌────────┐     ┌──────────┐    ┌──────────┐             │
│  │  xc    │───>│  EA    │────>│ D-cache  │───>│  Result  │             │
│  │  regs  │    │compute │     │ read/wr  │    │  write   │             │
│  └────────┘    └────────┘     └──────────┘    └──────────┘             │
└─────────────────────────────────────────────────────────────────────────┘
```

**Standard Instructions (non-LSU):**
- Phase A: Read source registers from `ExecContext`
- Phase B: Pure computation (`compute()`) returning result dataclass
- Phase C: Write result to destination registers

**LSU Instructions (loads/stores):**
- Phase A: Read base register (and store data for stores)
- Phase B: Compute effective address (EA) only — returns `LsuEaResult` or `LsuStoreComputeResult`
- Phase B2: Perform actual memory access (`mem_access()`) using EA — interacts with LSQ/D-cache
- Phase C: Write loaded data to destination register (loads only)

#### 2.1.2 LSU-Specific Instruction Categories

The phased execution model defines four LSU-specific categories for regular loads and stores:

| Category | Description | Phase B Output | Phase B2 Action | Phase C Writer |
|----------|-------------|----------------|-----------------|----------------|
| `LSU_INT_LOAD` | Integer load (LB, LH, LW, LD, etc.) | `LsuEaResult(eff_addr)` | `xc.mem_read(EA)` → data | `_write_lsu_int_load` |
| `LSU_INT_STORE` | Integer store (SB, SH, SW, SD, etc.) | `LsuStoreComputeResult(eff_addr, store_data)` | `xc.mem_write(EA, data)` | `_write_lsu_int_store` |
| `LSU_FLOAT_LOAD` | Float load (FLW, FLD, etc.) | `LsuEaResult(eff_addr)` | `xc.mem_read(EA)` → data | `_write_lsu_float_load` |
| `LSU_FLOAT_STORE` | Float store (FSW, FSD, etc.) | `LsuStoreComputeResult(eff_addr, store_data)` | `xc.mem_write(EA, data)` | `_write_lsu_float_store` |

**Phase B2 LSU Dispatch Functions:**

```python
# Phase B2 dispatch table in phase_executor.py
_PHASE_B2_DISPATCH = {
    'LSU_INT_LOAD':     _mem_access_int_load,
    'LSU_INT_STORE':    _mem_access_int_store,
    'LSU_FLOAT_LOAD':   _mem_access_float_load,
    'LSU_FLOAT_STORE':  _mem_access_float_store,
}
```

Each Phase B2 function:
1. Receives the EA (and store data for stores) from Phase B
2. Calls `xc.mem_read()` or `xc.mem_write()` to interact with the LSQ
3. Returns the final result dataclass for Phase C

#### 2.1.3 Incompatible Categories (Fallback to Monolithic)

The following LSU-related categories are **incompatible** with phased execution and fall back to monolithic `execute()`:

| Category | Description | Reason for Incompatibility |
|----------|-------------|---------------------------|
| `LSU_ATOMIC` | AMO operations (amoswap, amoadd, etc.) | Calls `xc.atomic_rmw()` — requires atomic read-modify-write at D-cache |
| `LSU_LR_SC` | Load-reserved / Store-conditional (LR, SC) | Calls `xc.load_reserved()`, `xc.store_conditional()` — requires reservation tracking |

**Fallback mechanism:**
```python
def execute_phased(inst, xc, trace_data=None):
    cat = getattr(inst, 'category', None)
    
    # Fallback for incompatible categories
    if cat is None or cat not in _PHASED_COMPATIBLE_CATEGORIES:
        inst.execute(xc, trace_data)  # Monolithic fallback
        return None
    
    # ... phased execution path
```

#### 2.1.4 LSQ Interface Changes for Phased Execution

The LSQ must be aware of the phased execution model for proper integration:

**1. Execute Request Interface:**

When `execute_phased()` is enabled, the LSQ receives memory access requests during Phase B2 (not during the monolithic `execute()` call). The interface signals remain the same, but the timing changes:

| Signal | Monolithic Execute | Phased Execution |
|--------|-------------------|------------------|
| `lsq_execute_req_valid` | Asserted during `inst.execute()` | Asserted during Phase B2 (`mem_access()`) |
| `lsq_execute_is_load` | Determined by instruction type | Same |
| `lsq_execute_addr` | Computed in `execute()` | Computed in Phase B, used in Phase B2 |
| `lsq_execute_data` | Available in `execute()` | Captured in Phase B, written in Phase B2 |

**2. Effective Address Validity:**

Under phased execution, the effective address is computed in Phase B before the LSQ request is made:

```
Cycle N (Phase B):    EA computed, stored in instruction's effAddr field
Cycle N+1 (Phase B2): LSQ request initiated with pre-computed EA
```

The LSQ should verify `effAddrValid` is set before processing the request (same as monolithic mode).

**3. Store Data Handling:**

For stores, the store data is captured during Phase B and passed to Phase B2:

```python
# Phase B: Compute EA and capture store data
class LsuStoreComputeResult:
    eff_addr: int
    store_data: int  # Captured from source register

# Phase B2: Write to memory using pre-computed EA and data
def _mem_access_int_store(xc, compute_result, inst):
    xc.mem_write(compute_result.eff_addr, compute_result.store_data, ...)
    return LsuIntStoreResult()  # Empty result for stores
```

#### 2.1.5 Interaction with Existing LSQ Features

**Store-to-Load Forwarding:**
- Phased execution does not change forwarding semantics
- Phase B2 `mem_access()` initiates the same SQ forwarding scan as monolithic `execute()`
- The EA used for forwarding comparison is computed in Phase B

**Memory Ordering Violations:**
- Violation detection occurs during Phase B2 when the actual memory access happens
- The `checkViolations()` scan uses the EA computed in Phase B

**DTLB Translation:**
- Translation is initiated in Phase B2 via `initiateAcc()`
- The virtual address comes from the EA computed in Phase B

**AMO and LR/SC Handling:**
- These instructions use monolithic `execute()` and bypass phased execution
- The LSQ handles them identically to the non-phased path

#### 2.1.6 Dataclass Reference

**Operand Dataclasses (Phase A → Phase B):**

```python
@dataclass
class LsuIntLoadOperands:
    src_val_0: int  # Base register value

@dataclass
class LsuIntStoreOperands:
    src_val_0: int  # Base register value
    src_val_1: int  # Store data value

@dataclass
class LsuFloatLoadOperands:
    src_val_0: int  # Base register value

@dataclass
class LsuFloatStoreOperands:
    src_val_0: int  # Base register value
    src_val_1: int  # Store data value (float)
```

**Result Dataclasses (Phase B → Phase B2 → Phase C):**

```python
# Phase B output (EA computation)
@dataclass
class LsuEaResult:
    eff_addr: int

@dataclass
class LsuStoreComputeResult:
    eff_addr: int
    store_data: int

# Phase B2 output (memory access complete)
@dataclass
class LsuIntLoadResult:
    result_0: int

@dataclass
class LsuIntStoreResult:
    pass  # Empty — stores have no destination

@dataclass
class LsuFloatLoadResult:
    result_0: float

@dataclass
class LsuFloatStoreResult:
    pass  # Empty — stores have no destination
```

### 2.2 LQ/SQ Entry Lifecycle

#### 2.2.1 LQ Entry (`LQEntry` / `LSQEntry`)

| Field | Type | Description |
|-------|------|-------------|
| `_inst` | DynInstPtr | Pointer to the owning instruction |
| `_request` | LSQRequest* | In-flight memory request (set at execute) |
| `_size` | uint32_t | Access size in bytes |
| `_valid` | bool | Entry is occupied |

Lifecycle: `insertLoad()` → allocate at tail → `executeLoad()` sets request →
D-cache response calls `completeDataAccess()` → `commitLoad()` clears entry
and pops from head.

The `effAddrValid` flag on the DynInst tracks whether the entry has a valid
effective address. It is set `true` after translation completes
([lsq.cc:813](../../../../src/cpu/o3/lsq.cc#L813)) and cleared `false` when
a load is rescheduled due to partial forwarding stall or strictly-ordered
delay ([lsq_unit.cc:1361](../../../../src/cpu/o3/lsq_unit.cc#L1361),
[lsq_unit.cc:1576](../../../../src/cpu/o3/lsq_unit.cc#L1576)).

**`effAddrValid` flag transition table:**

| Transition | Condition | Source |
|-----------|-----------|--------|
| `false → true` | Translation completes and memory access is required: `pushRequest()` sets `effAddrValid(true)` when `request->isTranslationComplete() && request->isMemAccessRequired()`. This occurs after the DTLB returns the physical address. The effective address (`effAddr`) and size (`effSize`) are populated from the translated request at the same time ([lsq.cc:811-813](../../../../src/cpu/o3/lsq.cc#L811-L813)). | [lsq.cc:813](../../../../src/cpu/o3/lsq.cc#L813) |
| `true → false` | Strictly-ordered load not at commit head: `read()` calls `effAddrValid(false)` when the load is strictly ordered and not yet at the LQ head or ROB commit head. The load is rescheduled via `rescheduleMemInst()` and will re-execute when it reaches the commit head ([lsq_unit.cc:1355-1374](../../../../src/cpu/o3/lsq_unit.cc#L1355-L1374)). | [lsq_unit.cc:1361](../../../../src/cpu/o3/lsq_unit.cc#L1361) |
| `true → false` | Partial store-to-load forwarding stall: `read()` calls `effAddrValid(false)` when a load partially overlaps a store in the SQ and must be stalled. The load is rescheduled via `rescheduleMemInst()` and will re-execute after the blocking store completes ([lsq_unit.cc:1563-1588](../../../../src/cpu/o3/lsq_unit.cc#L1563-L1588)). | [lsq_unit.cc:1576](../../../../src/cpu/o3/lsq_unit.cc#L1576) |
| Initial value | `false` — set by DynInst constructor. Not set during `insertLoad()` or `insertStore()`; remains false until translation completes. | — |

**Key invariant:** `effAddrValid` is only meaningful for loads and stores that
have completed address translation. Once set `true`, it remains `true` until
the instruction is explicitly rescheduled (strictly-ordered or partial
forwarding). It is **not** cleared on squash — squashed instructions are
removed from the queue entirely, so the flag value is irrelevant after squash.

**Rescheduled loads retain their LQ slot:** When a load is rescheduled due
to partial forwarding stall or strictly-ordered delay, the LQ entry remains
occupied (`_valid = true`) with `effAddrValid = false`. The load is not
removed from the queue — it stays in place until it re-executes (via
`replayMemInst()` or `rescheduleMemInst()`) or is squashed. A hardware
implementation must ensure that rescheduled LQ entries are not mistaken for
unallocated slots; the `_valid` flag distinguishes them from free entries.

**Downstream consumers of `effAddrValid`:**

| Consumer | Location | Behavior when `effAddrValid = false` |
|----------|----------|--------------------------------------|
| `executeLoad()` violation check | [lsq_unit.cc:665](../../../../src/cpu/o3/lsq_unit.cc#L665) | Skips `checkViolations()` — no violation scan for loads without a valid address |
| `checkSnoop()` head load LL/SC check | [lsq_unit.cc:470](../../../../src/cpu/o3/lsq_unit.cc#L470) | Skips LL/SC reservation check for head load |
| `checkSnoop()` LQ scan | [lsq_unit.cc:482](../../../../src/cpu/o3/lsq_unit.cc#L482) | Skips entry — loads without valid addresses cannot match snoop |
| `checkViolations()` LQ scan | [lsq_unit.cc:539](../../../../src/cpu/o3/lsq_unit.cc#L539) | Skips entry — no violation check for loads without valid addresses |
| `read()` forwarding scan | [lsq_unit.cc:1425](../../../../src/cpu/o3/lsq_unit.cc#L1425) | Asserts `effAddrValid()` for stores — stores in the SQ must have valid addresses for forwarding |

#### 2.2.2 SQ Entry (`SQEntry`)

All `LQEntry` fields plus:

| Field | Type | Description |
|-------|------|-------------|
| `_data[MaxDataBytes]` | char[] | Store data payload (up to vector-register width; `MaxDataBytes = MaxVecRegLenInBytes` at [lsq_unit.hh:91](../../../../src/cpu/o3/lsq_unit.hh#L91)) |
| `_canWB` | bool | Entry is eligible for D-cache writeback (set at commit for regular stores; set at execute for AMOs and SCs — see Section 2.7) |
| `_committed` | bool | Packet has been sent to D-cache |
| `_completed` | bool | D-cache acknowledged the store |
| `_isAllZeros` | bool | Set when `Request::STORE_NO_DATA` flag is present — the store writes zeros without carrying data (e.g., ARM DC ZVA, ALPHA WH64) |

**`STORE_NO_DATA` vs `CACHE_BLOCK_ZERO` distinction:** These are two semantically different flags that both result in zero-data stores, but they operate at different levels:

| Flag | Scope | Semantics | Hardware Effect |
|------|-------|-----------|-----------------|
| `Request::STORE_NO_DATA` | Per-request | The instruction is a store that writes zeros but carries no data payload in the packet. Set by ISA instructions like ARM DC ZVA and ALPHA WH64. Sets `_isAllZeros = true` on the SQ entry ([lsq_unit.cc:1648-1649](../../../../src/cpu/o3/lsq_unit.cc#L1648-L1649)). | During writeback, `memset(inst->memData, 0, size)` is used instead of copying from `_data[]` ([lsq_unit.cc:872-873](../../../../src/cpu/o3/lsq_unit.cc#L872-L873)). During forwarding, `memset(load_inst->memData, 0, size)` is used if `isAllZeros()` is true ([lsq_unit.cc:1484-1486](../../../../src/cpu/o3/lsq_unit.cc#L1484-L1486)). |
| `Request::CACHE_BLOCK_ZERO` | Per-request | The entire cache block is zeroed by the cache hierarchy. The store does not carry per-byte data because the operation is a full-cache-line zero. | Skips `memcpy` into `_data[]` during `write()` ([lsq_unit.cc:1653](../../../../src/cpu/o3/lsq_unit.cc#L1653)). Unlike `STORE_NO_DATA`, `CACHE_BLOCK_ZERO` does **not** set `_isAllZeros` — the data is not stored in the SQ entry at all. The zeroing occurs at the D-cache level during writeback. |

**Key difference:** `STORE_NO_DATA` stores can forward zeros to loads from the SQ (the `_isAllZeros` flag enables zero-fill during forwarding). `CACHE_BLOCK_ZERO` stores skip the SQ data array entirely — they cannot forward from the SQ because no data is stored locally. A load that overlaps a `CACHE_BLOCK_ZERO` store will experience a partial forwarding stall and must wait for the store to complete at the D-cache.

Lifecycle: `insertStore()` → allocate at tail → `executeStore()` computes
effective address, writes data into `_data[]` → `commitStores()` sets
`canWB = true` → `writebackStores()` sends packet to D-cache →
`completeDataAccess()` or `completeStore()` sets `_completed = true`,
pops from head.

**`canWB` flag transition table:**

| Transition | Condition | Source |
|-----------|-----------|--------|
| `false → true` | Regular store committed: `commitStores()` walks SQ forward and sets `canWB = true` for entries with `seqNum ≤ youngest_inst` and `canWB = false` | [lsq_unit.cc:794](../../../../src/cpu/o3/lsq_unit.cc#L794) |
| `false → true` | AMO or SC executed: `executeStore()` sets `canWB = true` immediately at execute time (before commit), allowing writeback to begin without waiting for the commit signal | [lsq_unit.cc:730](../../../../src/cpu/o3/lsq_unit.cc#L730) |
| `true → false` | Entry cleared: `SQEntry::clear()` resets all flags including `canWB`. Occurs during squash (for uncommitted entries) or during `pop_front` batch cleanup | [lsq_unit.hh:180](../../../../src/cpu/o3/lsq_unit.hh#L180) |
| Initial value | `false` — set in `SQEntry` constructor and `clear()` | [lsq_unit.hh:155](../../../../src/cpu/o3/lsq_unit.hh#L155) |

**Key invariant:** Once `canWB = true`, the entry is never squashed (it
survives pipeline squashes, see Section 2.16). The only way `canWB` transitions
back to `false` is via `clear()` when the entry is freed after writeback
completion or when the SQ head is popped.

**Data copy exclusions:** The `write()` function skips copying data into
`_data[]` under three conditions
([lsq_unit.cc:1653-1656](../../../../src/cpu/o3/lsq_unit.cc#L1653-L1656)):

| Condition | Flag | Reason |
|-----------|------|--------|
| Cache block zero | `Request::CACHE_BLOCK_ZERO` | Entire cache block zeroed; no per-byte data |
| Cache maintenance | `request->isCacheMaintenance()` | Instruction carries no data payload |
| Atomic | `request->isAtomic()` | AMOs do not copy data into `_data[]` — the read-modify-write occurs at the D-cache |

**SQ `pop_front` behavior:** When the head entry completes, all consecutive
completed entries are popped in a single operation
([lsq_unit.cc:1176-1181](../../../../src/cpu/o3/lsq_unit.cc#L1176-L1181)):

```
do {
    storeQueue.front().clear();
    storeQueue.pop_front();
} while (storeQueue.front().completed() && !storeQueue.empty());
```

This batch-pop avoids leaving completed entries stranded behind the head.

### 2.2 Store-to-Load Forwarding

When a load executes (`read()` at [lsq_unit.cc:1339](../../../../src/cpu/o3/lsq_unit.cc#L1339)),
the LSQ scans the SQ from the load's SQ position backward to the SQ writeback
pointer (`storeWBIt`). For each store with a valid effective address and
non-zero size:

1. **Forwarding scan exclusions:** The following store entries are skipped
   entirely during the scan
   ([lsq_unit.cc:1422-1424](../../../../src/cpu/o3/lsq_unit.cc#L1422-L1424)):

   | Exclusion | Condition | Reason |
   |-----------|-----------|--------|
   | Zero-size stores | `store_size == 0` | No data to forward |
   | Strictly-ordered stores | `strictlyOrdered()` | Bypass forwarding; must access memory |
   | Cache maintenance | `isCacheMaintenance()` | Carries no data; side-effect only |
   | Cache block zero | `Request::CACHE_BLOCK_ZERO` | No data stored in SQ `_data[]`; zeroing occurs at D-cache level. Hardware must prohibit forwarding from these stores (see Section 8.12 for the full deviation rationale; see point 9 below for the forwarding decision matrix entry). |
   | Data prefetch loads | `isDataPrefetch()` on load | Prefetch loads skip the entire SQ scan |

2. **Address range comparison** ([lsq_unit.cc:1429-1437](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1437)):
   Compute four booleans from the load range `[req_s, req_e)` and store range
   `[st_s, st_e)`. **Mandatory: hardware must use physical addresses after
   translation for forwarding comparisons.** Virtual address forwarding is
   prohibited — two different virtual addresses can map to the same physical
   address (aliasing), causing a forwarding miss that violates memory ordering.
   See Section 8.10 for the full deviation rationale and C++ field mapping
   (`effAddr` vs. `physEffAddr`).
   - `store_has_lower_limit` = `req_s >= st_s`
   - `store_has_upper_limit` = `req_e <= st_e`
   - `lower_load_has_store_part` = `req_s < st_e`
   - `upper_load_has_store_part` = `req_e > st_s`

3. **Three outcomes** ([lsq_unit.cc:1439-1471](../../../../src/cpu/o3/lsq_unit.cc#L1439-L1471)):

| Outcome | Condition | Action |
|---------|-----------|--------|
| **Full forwarding** | `store_has_lower_limit && store_has_upper_limit`, store is not atomic (`!isAtomic()`), load is not LLSC (`!isLLSC()`), and store is not masked (`!isMasked()`) | Copy store data to load's `memData`, schedule `WritebackEvent` at `curTick()` (0-cycle, combinational forwarding). Return `NoFault`. Masked stores with full address coverage are downgraded to partial forwarding ([lsq_unit.cc:1450-1452](../../../../src/cpu/o3/lsq_unit.cc#L1450-L1452)). |
| **Partial forwarding** | Any overlap exists but not full coverage, OR the matching store is atomic, OR the load is LLSC with any overlap, OR the matching store has a masked operation (`isMasked()`) with full coverage | Stall the LSQ (`stalled = true`), record `stallingStoreIsn` / `stallingLoadIdx`, call `rescheduleMemInst()`, discard request. Load will replay when the store completes. |
| **No forwarding** | No overlap | Fall through to D-cache access. |

**Partial forwarding stall semantics (correctness-critical):**

The partial forwarding stall uses a **global stall mechanism** — a single `stalled`
flag per LSQUnit that blocks the entire LSQ, not just the individual stalling
load. The semantics are:

| Property | Behavior | Source |
|----------|----------|--------|
| **Stall scope** | Global per thread — when `stalled = true`, no younger loads can execute until the stall is resolved. The `stalled` flag is a single boolean per `LSQUnit` ([lsq_unit.hh:499](../../../../src/cpu/o3/lsq_unit.hh#L499)), not per-entry. | [lsq_unit.cc:1567](../../../../src/cpu/o3/lsq_unit.cc#L1567) |
| **Single stalling load** | Only one load is tracked as the stalling load at a time (`stallingLoadIdx`, `stallingStoreIsn`). If a younger load also encounters partial forwarding while the LSQ is already stalled, the stalling info is updated only if the new load is **older** than the current stalling load (`load_inst->seqNum < loadQueue[stallingLoadIdx].instruction()->seqNum`). Otherwise, the younger load is simply rescheduled but does not update the stall tracking. | [lsq_unit.cc:1563-1570](../../../../src/cpu/o3/lsq_unit.cc#L1563-L1570) |
| **Wakeup condition** | The stall is resolved when the stalling store's writeback completes. Two wakeup paths exist: (1) `storePostSend()` at [lsq_unit.cc:1071-1078](../../../../src/cpu/o3/lsq_unit.cc#L1071-L1078) — called when the store packet is successfully sent to D-cache (for non-TSO or when `storeInFlight` is not relevant); (2) `completeStore()` at [lsq_unit.cc:1194-1201](../../../../src/cpu/o3/lsq_unit.cc#L1194-L1201) — called when the D-cache acknowledges the store. Both paths check `stallingStoreIsn == store_seqNum`, clear `stalled = false`, and call `replayMemInst()` for the stalling load. | |
| **Wakeup action** | `replayMemInst()` puts the stalling load back on the IQ ready list. The load re-issues through `executeLoad()` → `read()`, which re-scans the SQ. Since the stalling store has now completed, the load can either fully forward from it or access the D-cache. | [lsq_unit.cc:1078](../../../../src/cpu/o3/lsq_unit.cc#L1078), [lsq_unit.cc:1201](../../../../src/cpu/o3/lsq_unit.cc#L1201) |
| **Max stall duration** | **Unbounded.** The load stalls indefinitely until the stalling store completes writeback. There is no timeout or fallback mechanism. Under TSO, the store may be delayed by the single-store-in-flight constraint (Section 2.9), further extending the stall. | — |
| **Squash interaction** | If the stalling load is squashed before the store completes, the squash handler clears `stalled = true` and resets `stallingLoadIdx` / `stallingStoreIsn` ([lsq_unit.cc:950-983](../../../../src/cpu/o3/lsq_unit.cc#L950-L983)). If the stalling store is squashed (only possible if `canWB = false`), the store is removed from the SQ; the stall will not be resolved through normal wakeup. The squash handler must also clear the stall in this case. | |

**SMT forwarding scope:** Each `LSQUnit` scans only its own SQ for forwarding — cross-thread forwarding is **forbidden** within the LSQ. A load in thread T0 never forwards from a store in thread T1, even if both threads share the same D-cache. Cross-thread memory ordering is maintained by the D-cache coherence protocol: a store from thread T0 becomes visible to thread T1 only after the store writeback completes and the coherence protocol propagates the update (see Section 1.1 "Cross-thread ordering").

**Hardware implementation note:** A hardware implementation should adopt
per-load stall tracking as the **default** design, allowing non-dependent
younger loads to continue executing during a partial forwarding stall. This
improves throughput at modest area cost (LQSize × (1 + SeqNumWidth) bits of
additional state). The gem5 C++ model uses the simpler global stall approach
for implementation convenience; hardware should prefer the per-load design.
The global stall approach is retained as a simplified alternative for
area-constrained implementations.

**Per-load stall alternative design:** Replacing the global `stalled` flag
with per-LQ-entry stall tracking requires the following changes:

| Element | Global stall (gem5) | Per-load stall (HW alternative) |
|---------|---------------------|--------------------------------|
| Stall flag | Single `stalled` boolean per LSQUnit ([lsq_unit.hh:499](../../../../src/cpu/o3/lsq_unit.hh#L499)) | Per-LQ-entry `stalled[i]` flag (1 bit per LQ entry) |
| Stalling store | Single `stallingStoreIsn` per LSQUnit ([lsq_unit.hh:503](../../../../src/cpu/o3/lsq_unit.hh#L503)) | Per-LQ-entry `stalling_store_seqnum[i]` (SeqNumWidth per LQ entry) |
| Stalling load | Single `stallingLoadIdx` per LSQUnit ([lsq_unit.hh:505](../../../../src/cpu/o3/lsq_unit.hh#L505)) | Implicit — the LQ index `i` of the `stalled[i]` flag |
| Load execution gate | `if (stalled) skip all loads` | `if (stalled[i]) skip load[i] only` |
| Wakeup in `storePostSend()`/`completeStore()` | Check single `stallingStoreIsn == store_seqNum` | Scan all LQ entries: for each `stalled[i]`, check `stalling_store_seqnum[i] == store_seqNum`; clear `stalled[i]` and call `replayMemInst()` for each match |
| Squash interaction | Clear single `stalled` flag if stalling load is squashed | Clear `stalled[i]` for each squashed LQ entry individually |

The per-load stall design increases area (LQSize × (1 + SeqNumWidth) bits of
additional state) and adds scan logic to the store completion path, but allows
non-dependent younger loads to proceed during a partial forwarding stall, improving
load throughput when multiple loads are in-flight with different store dependencies.

**Per-load stall area cost:** For `LQSize = 32` and `SeqNumWidth = 64`, the
per-load stall state adds `32 × (1 + 64) = 2,080` bits per thread. Compared
to the baseline LQ SRAM of ~4,288 bits (Section 2.20.7), this is a ~48%
increase in LQ control logic area. The global stall alternative requires only
`1 + 64 + log2(LQSize) = 70` bits per thread. Area-constrained designs may
prefer the global stall approach; throughput-sensitive designs should adopt
per-load stall.

4. **Forwarding latency:**
   [lsq_unit.cc:1546](../../../../src/cpu/o3/lsq_unit.cc#L1546).
   A hardware implementation with a CAM-based SQ can replicate this
   as a same-cycle forwarding path. The gem5 source contains a
   `@todo` comment stating "1 cycle load-store forwarding latency" while
   scheduling at `curTick()` (0 cycles). A hardware implementation should
   treat this as a parameterizable forwarding latency
   ([lsq_unit.cc:1543-1545](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1545)).
   **The "zero-cycle" latency is a gem5 simulation convenience; for hardware,
   `FORWARDING_LATENCY = 1` is recommended for `SQSize ≥ 16`** (see
   Section 2.24.5 for the full parameterization and rationale; see Section 8.6
   for the gem5 deviation; see Section 7 for the design parameter definition).

5. **LLSC exclusion:** Loads with `isLLSC()` flag do not accept forwarded data
   — they may partially overlap but never fully forward
   ([lsq_unit.cc:1447](../../../../src/cpu/o3/lsq_unit.cc#L1447)).
   Any overlap between an LLSC load and a store results in partial
   forwarding (stall + replay).

6. **Atomic exclusion:** Atomic store entries do not contain valid data for
   full forwarding ([lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445)),
   but they **can** cause partial overlap detection leading to a stall
   ([lsq_unit.cc:1467-1469](../../../../src/cpu/o3/lsq_unit.cc#L1467-L1469)).
   A load that partially overlaps an atomic store will be stalled and replayed
   after the atomic completes, rather than receiving forwarded data.

7. **Forwarding priority rule:** When multiple stores in the SQ overlap the
   load's address range, the **youngest matching store wins**. The scan in
   `read()` starts at `load_inst->sqIt` (the load's SQ position, which is
   `storeQueue.end()` — one past the youngest store) and decrements toward
   `storeWBIt` (oldest eligible store). The first store encountered with
   full address coverage provides the forwarded data; the scan terminates
   on this first full match ([lsq_unit.cc:1409-1416](../../../../src/cpu/o3/lsq_unit.cc#L1409-L1416)).
   If the first overlapping store has only partial coverage, the load is
   stalled regardless of whether an older store has full coverage — partial
   forwarding from a younger store takes precedence over full forwarding
   from an older store. This matches the program order semantics: the
   youngest store to an address is the most recent writer.

8. **Single-store forwarding constraint:** `lsq_forwarding_valid` and
   `lsq_forwarding_data` represent data forwarded from **exactly one** SQ
   entry — the youngest store with full address coverage. The LSQ does **not**
   merge data from multiple overlapping stores (partial forwarding from
   multiple stores is not supported). If the youngest overlapping store has
   only partial coverage, the load is stalled entirely rather than attempting
   to compose data from multiple stores. This is a conservative but correct
   approach: the load waits for the partially-overlapping store to complete
   and then re-issues, at which point the D-cache (which now reflects the
   completed store) or a full-forwarding match provides the complete data.

9. **Forwarding Decision Matrix:** The following table consolidates the
   forwarding behavior for all store types across all overlap conditions.

   > **⚠ CRITICAL: All address comparisons in hardware MUST use physical
   > addresses (`physEffAddr`), not virtual addresses.** The C++ line
   > references below use virtual addresses (`getVaddr()`, `effAddr`) because
   > gem5's simulation model does not exhibit aliasing. A hardware
   > implementation that uses virtual addresses for forwarding will produce
   > incorrect results under virtual address aliasing (two different virtual
   > addresses mapping to the same physical address). See Section 8.10 for the
   > full deviation rationale.

   | Store Type | Full Coverage | Partial Coverage | No Coverage |
   |-----------|---------------|-----------------|-------------|
   | Normal store (non-masked) | Full forward ([lsq_unit.cc:1474-1490](../../../../src/cpu/o3/lsq_unit.cc#L1474-L1490)) | Stall + replay | D-cache access |
   | Masked store (`isMasked()`) | Stall + replay (downgraded from full, [lsq_unit.cc:1450-1452](../../../../src/cpu/o3/lsq_unit.cc#L1450-L1452)) | Stall + replay | D-cache access |
   | Atomic store (`isAtomic()`) | Stall + replay (no valid data, [lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445)) | Stall + replay ([lsq_unit.cc:1467-1469](../../../../src/cpu/o3/lsq_unit.cc#L1467-L1469)) | D-cache access |
   | LLSC load (`isLLSC()`) | Stall + replay (any overlap, [lsq_unit.cc:1447](../../../../src/cpu/o3/lsq_unit.cc#L1447)) | Stall + replay | D-cache access |
   | `STORE_NO_DATA` / `isAllZeros` | Zero-fill forward ([lsq_unit.cc:1484-1486](../../../../src/cpu/o3/lsq_unit.cc#L1484-L1486)) | Stall + replay | D-cache access |
   | `CACHE_BLOCK_ZERO` | **Prohibit forwarding** (Section 8.12) — no data in `_data[]` | **Prohibit forwarding** — stall + replay | D-cache access |
   | Cache maintenance | Skip (excluded from scan, [lsq_unit.cc:1423-1424](../../../../src/cpu/o3/lsq_unit.cc#L1423-L1424)) | Skip | D-cache access |
   | Strictly-ordered store | Skip (excluded from scan, [lsq_unit.cc:1422](../../../../src/cpu/o3/lsq_unit.cc#L1422)) | Skip | D-cache access |
   | Zero-size store | Skip (excluded from scan, [lsq_unit.cc:1422](../../../../src/cpu/o3/lsq_unit.cc#L1422)) | Skip | D-cache access |

### 2.3 `readMemAccPredicate` Fast Path

When a load instruction's `memAccPredicate` flag is `false` (set by the ISA when a predicated memory operation should skip its actual memory access), the LSQ bypasses the entire memory access pipeline. This optimization avoids unnecessary DTLB translations, D-cache requests, and SQ forwarding scans for loads that will not produce a meaningful result.

**gem5 implementation** ([lsq_unit.cc:623-629](../../../../src/cpu/o3/lsq_unit.cc#L623-L629)):

```
if (load_fault == NoFault && !inst->readMemAccPredicate()) {
    assert(inst->readPredicate());
    inst->setExecuted();
    inst->completeAcc(nullptr);
    iewStage->instToCommit(inst);
    iewStage->activityThisCycle();
    return NoFault;
}
```

**Hardware behavior:** When `lsq_execute_is_load = 1` and the instruction's `memAccPredicate` flag is `false`:

| Step | Normal Load | Predicated-False Load |
|------|-------------|----------------------|
| DTLB translation | Initiated | Skipped |
| SQ forwarding scan | Performed | Skipped |
| D-cache request | Sent | Skipped |
| Result | Data from D-cache or forwarding | `completeAcc(nullptr)` — no data |
| `lsq_execute_resp_valid` | Asserted when data ready | Asserted in same cycle (combinational) |
| `lsq_execute_result` | Loaded data | Zero / don't care |

The `memAccPredicate` flag is set to `false` by the ISA's `initiateAcc()` when the instruction's predicate condition evaluates to false. It is distinct from the instruction's `predicate` flag — `readPredicate()` indicates whether the instruction is predicated at all, while `readMemAccPredicate()` indicates whether the memory access should proceed. The assertion `assert(inst->readPredicate())` confirms that this fast path is only taken for instructions that are actually predicated (not for unconditionally executed loads).

**Ordering note:** In the C++ code, `initiateAcc()` is called at [lsq_unit.cc:621](../../../../src/cpu/o3/lsq_unit.cc#L621) *before* the `readMemAccPredicate()` check at [lsq_unit.cc:623](../../../../src/cpu/o3/lsq_unit.cc#L623). However, for predicated-false instructions, the ISA's `initiateAcc()` implementation returns early without creating an `LSQRequest` — the predicate check is performed within `initiateAcc()` itself. Therefore, no `LSQRequest` cleanup is needed when `memAccPredicate = false`. In hardware, the predicate check can be performed before or concurrently with the execute request without risk of orphaned request state.

### 2.4 DTLB Translation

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

**DTLB `Delayed` flag mechanism:** When the DTLB needs a page walk, it calls
`markDelayed()` on the `LSQRequest` ([lsq.hh:272](../../../../src/cpu/o3/lsq.hh#L272)),
which sets the `Delayed` flag. The `isTranslationDelayed()` method on `DynInst`
checks this flag. In hardware, this maps to a simple "translation in progress"
status bit per LQ/SQ entry — when `dtlb_resp_miss` is asserted, the entry's
translation status is set to "waiting" and the execute path returns early. When
the page walk completes, the DTLB re-asserts `dtlb_resp_valid` with the
translated address, and the entry's translation status transitions to "complete".

**DTLB synchronous callback note:** In the C++ model, when the DTLB hits in
the same cycle, the `finish()` callback is invoked synchronously within the
`translateTiming()` call stack. This means the entire flow — `executeLoad()`
→ `initiateAcc()` → `pushRequest()` → `read()` → `trySendPacket()` — can
complete in a single C++ call stack. The hardware pipeline diagrams in
Section 4.2 assume a registered DTLB output (`DTLB_HIT_CYCLES = 1`), which
is the hardware-friendly deviation. The C++ model's synchronous callback
behavior is a simulation convenience that does not apply to hardware.

**Split (unaligned) accesses**: A `SplitDataRequest` creates multiple
sub-requests, each translated independently. The `PartialFault` state handles
the case where some fragments fault and others do not.

### 2.5 D-Cache Access

After translation completes, the LSQ sends a packet to the D-cache via
`LSQRequest::sendPacketToCache()` → `LSQUnit::trySendPacket()`:

1. Check `lsq->cachePortAvailable(isLoad)` — separate load/store port budgets.
2. If available, call `dcachePort->sendTimingReq(data_pkt)`.
3. On success: `cachePortBusy(isLoad)` increments the used-port counter,
   `request->packetSent()`.
4. On failure (NAK): set `cacheBlocked(true)` or push to retry/block queue
   ([lsq_unit.cc:1623-1628](../../../../src/cpu/o3/lsq_unit.cc#L1623-L1628)).

**Response path**: `DcachePort::recvTimingResp()` → `LSQ::recvTimingResp()`
→ `LSQUnit::recvTimingResp()` → `LSQRequest::recvTimingResp()`
→ `completeDataAccess()` → `writeback()` → `inst->completeAcc(pkt)` then
`instToCommit(inst)`.

**D-cache miss handling path:** When a load misses in the D-cache, the LSQ
does not take any special action — the load remains in the LQ and the
`LSQRequest` stays in `Request` state with `isSent() = true`. The D-cache
handles the miss internally (sending a fill request to L2/memory). The LSQ
simply waits for the asynchronous response via `recvTimingResp()`. The
complete miss handling flow is:

| Step | Event | LSQ Action | Source |
|------|-------|------------|--------|
| 1 | Load packet sent to D-cache | `packetSent()` flag set; load waits in LQ | [lsq_unit.cc:1244](../../../../src/cpu/o3/lsq_unit.cc#L1244) |
| 2 | D-cache miss detected | D-cache internally initiates fill; **no notification to LSQ** | — |
| 3 | Fill completes | D-cache sends response via `recvTimingResp()` | Asynchronous |
| 4 | Response received | `completeDataAccess()` → `writeback()` → `inst->completeAcc(pkt)` → `instToCommit(inst)` | [lsq_unit.cc:104-189](../../../../src/cpu/o3/lsq_unit.cc#L104-L189) |

**Key properties of D-cache miss handling:**

- The LSQ has no visibility into whether a load hit or missed — it treats
  all responses identically via the `recvTimingResp()` path.
- The load occupies an LQ entry for the entire miss duration. With a full
  LQ, this can cause back-pressure on dispatch (Section 3.1 `lsq_insert_full`).
- There is no miss status holding register (MSHR) interface between the LSQ
  and D-cache in gem5 — the D-cache manages its own MSHRs internally.
- If a squashed load has an outstanding D-cache miss, the response is
  discarded when it arrives (`ignoredResponses` stat,
  [lsq_unit.cc:1106-1108](../../../../src/cpu/o3/lsq_unit.cc#L1106-L1108)).
- **Store misses** follow the same pattern: the store packet is sent to
  D-cache, and if the cache line is not present, the D-cache fills it before
  acknowledging the store. Under TSO, `storeInFlight` remains true for the
  entire miss duration, blocking all subsequent store writebacks
  (Section 2.9).

**Response throttling**: When `recvRespThrottling` is enabled, the
`DcachePort::throttleReadResp()` method limits the number of cache lines
and bytes processed per cycle for load responses
([lsq.cc:1391-1477](../../../../src/cpu/o3/lsq.cc#L1391-L1477)). If
throttled, a `retryRespEvent` is scheduled for the next cycle to resume
processing. Parameters: `recvRespMaxCachelines`, `recvRespBufferSize`.

### 2.6 Memory Ordering Violations

**Store violation check** (`checkViolations()` at
[lsq_unit.cc:526](../../../../src/cpu/o3/lsq_unit.cc#L526)):
When a store executes, the LSQ scans all loads younger than the store
(`store_inst->lqIt` forward to `loadQueue.end()`). If any load with a valid
effective address overlaps the store's address range, a **memory ordering
violation** is raised — the load incorrectly executed before the store.

- The violator is recorded in `memDepViolator`.
- `lsq_store_violation` is asserted to IEW, which triggers a **full pipeline
  squash** via `squashDueToMemOrder()` at [iew.cc:1334-1337](../../../../src/cpu/o3/iew.cc#L1334-L1337).

**Simulation artifact note:** The C++ `checkViolations()` returns a
`GenericISA::M5PanicFault` on violation detection
([lsq_unit.cc:563-566](../../../../src/cpu/o3/lsq_unit.cc#L563-L566),
[lsq_unit.cc:590-593](../../../../src/cpu/o3/lsq_unit.cc#L590-L593)). This
is **not** a real processor fault — it is a gem5 simulation artifact used to
signal a pipeline squash through the event-driven simulation framework. In
hardware, the equivalent signal is `lsq_store_violation` (combinational,
same-cycle assertion), which triggers the pipeline squash path described in
the violation recovery timing table below.
- The StoreSet predictor is trained (via `mdu_violation_valid`) to avoid
  future violations.

**Load violation check**: When a load executes, `checkViolations()` is called
from `executeLoad()` ([lsq_unit.cc:669-671](../../../../src/cpu/o3/lsq_unit.cc#L669-L671))
to scan younger loads in the LQ. If a younger load overlaps an older load that
has `hitExternalSnoop()` set (meaning a snoop invalidation was observed after
the older load issued), a memory ordering violation is raised — the younger
load may have seen stale data. Additionally, any younger load that overlaps
the executing load is marked with `possibleLoadViolation(true)` so that a
subsequent snoop on that address will trigger a squash
([lsq_unit.cc:549-573](../../../../src/cpu/o3/lsq_unit.cc#L549-L573)).
This is distinct from the snoop-driven re-execution path in Section 2.10.

**`checkLoads` guard**: The load-on-load violation check is gated by the
`LSQCheckLoads` parameter. When `checkLoads = false`, `checkViolations()`
is not called for loads
([lsq_unit.cc:669](../../../../src/cpu/o3/lsq_unit.cc#L669)). This can be
used to reduce false violations in weakly-ordered memory models.

**`checkLoads` does NOT affect snoop-driven re-execution:** The `checkLoads`
parameter gates only the `checkViolations()` call from `executeLoad()`. It
does **not** affect `checkSnoop()` — snoop invalidations always scan all LQ
entries regardless of `checkLoads`
([lsq_unit.cc:443-521](../../../../src/cpu/o3/lsq_unit.cc#L443-L521)). An
implementer must not assume that `checkLoads = false` disables all load
violation tracking; snoop-driven re-execution remains active and can still
cause loads to be re-issued with `ReExec` faults.

**Verification implication of `checkLoads = false`:** A hardware implementation
with `checkLoads = false` must still implement the full snoop-scan logic, and
verification must confirm that snoop-driven re-execution alone is sufficient
to maintain correctness for the target memory model. This is a subtle but
important verification planning consideration — the `checkLoads` parameter
reduces false violations from load-on-load checks but does not eliminate the
need for snoop-based correctness guarantees.

**`depCheckShift` — address shift for violation checking**: Both the
executing instruction's address and each younger load's address are
right-shifted by `depCheckShift` before comparison
([lsq_unit.cc:529-530](../../../../src/cpu/o3/lsq_unit.cc#L529-L530)):

```
Addr inst_eff_addr1 = inst->effAddr >> depCheckShift;
Addr inst_eff_addr2 = (inst->effAddr + inst->effSize - 1) >> depCheckShift;
```

A non-zero `depCheckShift` aligns addresses to cache-line boundaries,
reducing false violations from sub-line overlaps. The default is 0
(no shift).

**Violation recovery timing:** From violation detection to squash taking
effect in the LSQ:

| Cycle | Event | Source |
|-------|-------|--------|
| N | `checkViolations()` detects overlap, records `memDepViolator`, returns fault | [lsq_unit.cc:526-599](../../../../src/cpu/o3/lsq_unit.cc#L526-L599) |
| N | `lsq_store_violation` asserted to IEW (combinational, same cycle) | [iew.cc:1334-1337](../../../../src/cpu/o3/iew.cc#L1334-L1337) |
| N | IEW calls `squashDueToMemOrder()`, sets `toCommit->squash[tid] = true` | [iew.cc:497-520](../../../../src/cpu/o3/iew.cc#L497-L520) |
| N+1 | Commit reads forward bus, initiates squash, asserts backward bus `bc_iew_squash[tid]` | Pipeline time buffer delay |
| N+1 | LSQ receives `bc_iew_squash`, calls `squash(violator_seqnum)` | [lsq_unit.cc:944](../../../../src/cpu/o3/lsq_unit.cc#L944) |

Total latency from detection to squash taking effect in the LSQ: **2 cycles**
(detection in cycle N, squash processed in cycle N+1). The violating load and
all younger instructions in the same thread are squashed. The StoreSet
predictor is trained in parallel (cycle N) via `instQueue.violation()` at
[iew.cc:1334](../../../../src/cpu/o3/iew.cc#L1334) so that future
load-store pairs are predicted as dependent.

**Timing assumption:** The 2-cycle total latency assumes a 1-cycle backward
bus delay (IEW→Commit→LSQ). If the hardware implementation uses a different
pipeline depth for the backward bus (e.g., 2 cycles for IEW→Commit and
1 cycle for Commit→LSQ), the total violation-to-squash latency increases
accordingly. The 2-cycle figure should be treated as `1 + backward_bus_depth`
cycles.

**Multiple simultaneous violations:** In the C++ code, `checkViolations()`
records only a single `memDepViolator` per call — the oldest overlapping
load with the lowest `seqNum` ([lsq_unit.cc:554-556](../../../../src/cpu/o3/lsq_unit.cc#L554-L556),
[lsq_unit.cc:586](../../../../src/cpu/o3/lsq_unit.cc#L586)). If two stores
detect violations in the same cycle, only the violation from the older store
is recorded (the younger store's violation is implicitly covered by the older
store's squash, which squashes everything younger including the younger store's
violator). A hardware implementation must follow the same arbitration rule:
**oldest-store-wins priority** — if multiple stores detect violations in the
same cycle, only the violation from the oldest store is reported via
`lsq_store_violation` and `lsq_store_violator_seqnum`. The pipeline squash
from the oldest store's violation will also squash the younger store's
violator, making a separate violation report redundant.

**StoreSet predictor training contract:** When the LSQ detects a memory
ordering violation, it provides the following information to the StoreSet
predictor via the `mdu_violation_valid` signal path (LSQ→IEW→IQ→MemDepUnit):

| Data | Source | Description |
|------|--------|-------------|
| Store PC | `store_inst->pcState()` | PC of the store that should have executed before the load |
| Load PC (violator) | `memDepViolator->pcState()` | PC of the load that executed before the store |
| Store seqNum | `store_inst->seqNum` | Sequence number of the store |
| Load seqNum | `memDepViolator->seqNum` | Sequence number of the violating load |

The StoreSet predictor uses the store and load PCs to create/update a
store-to-load dependence prediction (SSID assignment in the SSIT, LFST
update). The `mdu_violation_valid` signal on the LSQ→IEW interface is the
trigger; the actual PC and seqNum data are carried by the DynInst pointers
that IEW reads via `getMemDepViolator()` and forwards to the IQ. See the
MemDepUnit block spec for the full StoreSet training algorithm.

### 2.7 LL/SC (Load-Linked / Store-Conditional)

| Operation | gem5 function | Behavior |
|-----------|---------------|----------|
| **LL execute** | `handleLockedRead()` at [lsq_unit.cc:1387](../../../../src/cpu/o3/lsq_unit.cc#L1387) | Records the linked address in per-thread ISA state. |
| **SC writeback** | `handleLockedWrite()` at [lsq_unit.cc:891](../../../../src/cpu/o3/lsq_unit.cc#L891) | Checks reservation; if valid, allows store to proceed. If invalid, SC fails — store completes with a **1-cycle writeback delay** (scheduled at `curTick() + 1`, [lsq_unit.cc:905](../../../../src/cpu/o3/lsq_unit.cc#L905)). The failure result is written to the destination register via `WritebackEvent`. |
| **Snoop clear** | `handleLockedSnoop()` at [lsq_unit.cc:454](../../../../src/cpu/o3/lsq_unit.cc#L454) / `handleLockedSnoopHit()` at [lsq_unit.cc:473](../../../../src/cpu/o3/lsq_unit.cc#L473) | Any invalidation matching the linked address clears the reservation. `handleLockedSnoop()` is called for all contexts on every snoop; `handleLockedSnoopHit()` is called on specific LQ entries whose address matches the snoop. |

**SC success path**: When the reservation is valid, the SC proceeds through
the normal store writeback path — the packet is sent to D-cache, and
completion follows the standard store response flow.

**SC failure path**: When the reservation is invalid, the SC does not send
a packet to D-cache. Instead, `completeStore()` is called immediately and a
`WritebackEvent` is scheduled at `curTick() + 1` to write the failure result
to the destination register.

SC stores are dispatched as stores to the SQ via `insertStore()` (same as regular
stores) but use `insertNonSpec()` for IQ insertion, making them non-speculative
in the issue queue. They do not participate in squash recovery.

**SC lifecycle table:** The following table shows how SC stores differ from
regular stores at each pipeline phase:

| Phase | Regular Store | Store Conditional (SC) | C++ Source |
|-------|--------------|----------------------|------------|
| **Insert** | `insertStore()` — allocate SQ entry, set `sqIt` | `insertStore()` — **identical** to regular stores. The LSQ does not differentiate SC inserts. `insertNonSpec()` is used for IQ insertion only. | [lsq_unit.cc:317-352](../../../../src/cpu/o3/lsq_unit.cc#L317-L352) |
| **Execute** | `executeStore()` — compute address, write data to `_data[]`. `canWB` remains `false`. | `executeStore()` — compute address, write data to `_data[]`. **Sets `canWB = true` immediately** (before commit), allowing writeback to begin without waiting for the commit signal. Increments `storesToWB`. | [lsq_unit.cc:727-733](../../../../src/cpu/o3/lsq_unit.cc#L727-L733) |
| **Commit** | `commitStores()` — walks SQ, sets `canWB = true`, increments `storesToWB`. | `commitStores()` — SCs are **skipped** because `canWB` is already `true` (set at execute time). The `storesToWB` counter was already incremented at execute time. | [lsq_unit.cc:784-800](../../../../src/cpu/o3/lsq_unit.cc#L784-L800) |
| **Writeback** | `writebackStores()` — build packet, send to D-cache. | `writebackStores()` — **check LL/SC reservation** via `handleLockedWrite()`. On success: proceed to D-cache. On failure: `completeStore()` called immediately, `WritebackEvent` scheduled at `curTick() + 1` with failure result. | [lsq_unit.cc:886-911](../../../../src/cpu/o3/lsq_unit.cc#L886-L911) |

### 2.8 AMO (Atomic Memory Operation)

- AMOs are dispatched as stores to the SQ (for address tracking) and
  simultaneously as non-speculative entries in the IQ.
- They follow the **store execution path** through the LSQ but produce a
  **load-like result** (the previous memory value) that must be written back
  to the destination register.
- `lsq_execute_resp_valid` with `lsq_execute_result` provides the old value.
- **AMO non-speculative attribution:** AMOs are non-speculative in the **IQ**
  — they are inserted via `insertNonSpec()` which means they are only issued
  when the `bc_non_spec_seqnum` signal from Commit matches their sequence
  number (see parent spec Section 3.3.2). This guarantees they execute only
  after all prior instructions have committed. However, in the **LSQ**, AMOs
  are inserted via `insertStore()` identically to regular stores — the LSQ
  does not enforce non-speculative execution; that responsibility belongs to
  the IQ. The LSQ differentiates AMOs from regular stores at **execute time**
  (setting `canWB = true` immediately, see below) and **writeback time**
  (the read-modify-write occurs at the D-cache).
- Unlike regular stores, AMOs and SCs set `canWB = true` at execute time
  ([lsq_unit.cc:727-733](../../../../src/cpu/o3/lsq_unit.cc#L727-L733)),
  not at commit time. This allows them to begin writeback immediately
  without waiting for the commit signal.
- **AMO data is not copied to `_data[]`**: The `write()` function skips
  `memcpy` for atomic operations
  ([lsq_unit.cc:1655](../../../../src/cpu/o3/lsq_unit.cc#L1655)). The
  read-modify-write occurs at the D-cache; the SQ entry only tracks the
  address and size.
- **AMO execute response timing**: AMOs follow the store execution path but
  the result (old memory value) is available only after the D-cache completes
  the atomic operation. The response arrives asynchronously via
  `recvTimingResp()` → `completeDataAccess()` → `writeback()`, same as a
  load.

**AMO destination register wakeup path:** AMOs have a destination register
(the old memory value). The AMO's destination register follows the same
wakeup path as a load: the second `lsq_execute_resp_valid` assertion (with
`resp_is_load = 1`) triggers IQ wakeup for instructions dependent on the
AMO's destination register. The first `lsq_execute_resp_valid` assertion
(with `resp_is_load = 0`, combinational) does **not** wake up dependent
instructions — it only signals that the address computation is complete and
the AMO has been issued to the D-cache.

**AMO atomicity guarantees:**

| Property | Guarantee | Rationale |
|----------|-----------|-----------|
| **Indivisible read-modify-write** | The AMO's read and write phases at the D-cache are atomic — no other memory operation can access the same cache line between the AMO's read and write. | The D-cache performs the read-modify-write internally; the LSQ does not participate in the atomicity enforcement. The cache coherence protocol ensures exclusivity before the AMO proceeds. |
| **Non-speculative execution** | AMOs are issued only after all prior instructions have committed. They are inserted via `insertNonSpec()` in the IQ and are only scheduled for execution when `bc_non_spec_seqnum` matches their seqNum. The LSQ does not enforce non-speculative execution — it inserts AMOs via `insertStore()` like regular stores. | Prevents the AMO from being squashed after it has modified memory, which would require rollback support that the memory system does not provide. |
| **No forwarding from AMOs** | AMO SQ entries do not contain valid data for forwarding (`isAtomic()` check at [lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445)). A load that overlaps an AMO is stalled and replayed after the AMO completes. | The AMO's result (old value) is not available until the D-cache completes the operation. Forwarding stale or intermediate data would violate atomicity. |
| **No data in `_data[]`** | The `write()` function skips `memcpy` for atomic operations ([lsq_unit.cc:1655](../../../../src/cpu/o3/lsq_unit.cc#L1655)). The read-modify-write occurs entirely at the D-cache. | The SQ entry only tracks the address and size; the actual data transformation happens at the memory/cache level. |
| **Immediate writeback eligibility** | AMOs set `canWB = true` at execute time ([lsq_unit.cc:730](../../../../src/cpu/o3/lsq_unit.cc#L730)), not at commit time. | Since AMOs are non-speculative (already committed when they execute), there is no reason to delay writeback. |
| **TSO serialization** | Under TSO, AMOs are serialized with regular stores via the `storeInFlight` flag (Section 2.9). Only one store/AMO may be in flight to the D-cache at a time. | Ensures AMO ordering is consistent with the TSO memory model. |
| **Squash immunity** | AMOs are never squashed because they are non-speculative. If a squash occurs for reasons unrelated to the AMO, the AMO's SQ entry survives (`canWB = true` entries are not squashed, Section 2.16). | An AMO that has modified memory cannot be rolled back; squash immunity prevents this scenario. |

### 2.9 TSO Single-Store-In-Flight Constraint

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

**`storeInFlight` cleanup on squash:** If a store is squashed after its packet
has been sent to the D-cache but before the response arrives, `storeInFlight`
remains `true` until the D-cache response completes the store via
`completeStore()` at [lsq_unit.cc:1207](../../../../src/cpu/o3/lsq_unit.cc#L1207).
The in-flight store packet is not cancelled — the D-cache will process it and
return a response. When the response arrives, `completeStore()` clears
`storeInFlight = false` and the store is completed normally (the SQ entry has
`canWB = true` and survives the squash). A hardware implementation must ensure
that `storeInFlight` is not left permanently set if a squash occurs while a
store is in flight — the D-cache response will eventually arrive and clear the
flag. If the hardware supports cancelling in-flight D-cache requests, the
`storeInFlight` flag must be cleared explicitly on cancellation.

Under relaxed memory models (e.g., ARM weak ordering), `needsTSO = false` and
the constraint is inactive. Multiple stores may be in flight to the D-cache
simultaneously, subject only to D-cache port availability
(`cachePortAvailable(false)` and `usedStorePorts < cacheStorePorts`). The
`writebackStores()` loop still processes stores in SQ order (from `storeWBIt`
forward), so stores are *issued* to the D-cache in program order, but their
*completions* may arrive out of order. This is correct for relaxed models
where store-store ordering is not guaranteed.

| Model | `needsTSO` | `storeInFlight` gate | Max stores in flight | Completion order |
|-------|-----------|---------------------|---------------------|-----------------|
| TSO (x86) | `true` | Active — only 1 store in flight | 1 | In-order (serialized) |
| Relaxed (ARM) | `false` | Inactive | `min(storesToWB, cacheStorePorts)` | Out-of-order possible |

**Store writeback arbitration policy:** The `writebackStores()` loop processes
stores in **strict SQ program order** (from `storeWBIt` forward). There is no
reordering or priority arbitration — the oldest eligible store is always
selected first. Eligibility is determined by the loop condition
([lsq_unit.cc:819-824](../../../../src/cpu/o3/lsq_unit.cc#L819-L824)):

| Condition | Description |
|-----------|-------------|
| `storesToWB > 0` | At least one store is eligible for writeback |
| `storeWBIt.dereferenceable()` | Writeback iterator points to a valid entry |
| `storeWBIt->canWB()` | Store has been committed (or is AMO/SC) |
| `(!needsTSO) \|\| (!storeInFlight)` | TSO: no other store in flight; Relaxed: always true |
| `lsq->cachePortAvailable(false)` | D-cache store port is available |

The loop sends one store per iteration and advances `storeWBIt`. Under TSO,
the loop exits after sending one store (because `storeInFlight` becomes true).
Under relaxed models, the loop continues until all store ports are consumed or
all eligible stores are sent. Special cases that skip the D-cache (zero-size
stores, data prefetch stores) advance `storeWBIt` without consuming a port,
allowing the next eligible store to proceed in the same cycle.

**HW Design Note — `writebackStores()` loop pipelining:** The `writebackStores()`
loop body at [lsq_unit.cc:812-941](../../../../src/cpu/o3/lsq_unit.cc#L812-L941)
includes multiple sequential steps per iteration: condition checking, SC/release
head-of-queue enforcement, packet building, LL/SC reservation checking, local
access handling, and D-cache port arbitration. In hardware, these steps may not
fit in a single cycle — the loop body may require pipelining across 2–3 cycles,
especially for the SC reservation check and local access special cases. A
hardware implementation should budget for a multi-cycle writeback pipeline and
document the per-iteration latency as a design parameter.

**Cache maintenance stores and `storeInFlight`:** Under TSO, a cache
maintenance store at the head of the SQ holds `storeInFlight = true` for a
full D-cache round-trip, blocking all subsequent data stores even though it
carries no data payload. This is a significant throughput concern for
workloads with frequent cache maintenance operations. See Section 2.11 for
mitigation strategies (dedicated maintenance port, `storeInFlight` bypass).

**Store release ordering**: ARM-style acquire/release stores must wait until
they are at the head of the SQ before writeback
([lsq_unit.cc:855-865](../../../../src/cpu/o3/lsq_unit.cc#L855-L865)):

```
if ((request->mainReq()->isLLSC() ||
     request->mainReq()->isRelease()) &&
     (storeWBIt.idx() != storeQueue.head())) {
    break;   // defer until head of SQ
}
```

This ensures that all prior stores have been observed before the release
store becomes visible. The same constraint applies to SC stores. Under TSO,
this constraint is redundant because `storeInFlight` already serializes all
stores. Under relaxed models, this is the *only* ordering constraint on store
writeback — all non-release, non-SC stores may complete in any order.

**HW Design Note — Multi-beat store writeback under TSO:** The gem5 C++ model
sends each store as a single packet, so `storeInFlight` is held for exactly one
D-cache round-trip. A hardware implementation that uses multi-beat (burst)
transfers for wide stores or cache-line fills must hold `storeInFlight = true`
for the **entire burst duration**, not just the first beat. This serializes all
subsequent store writebacks behind the multi-beat transfer, potentially reducing
store throughput below the single-beat baseline. Mitigations include: (a) using
a wide single-beat interface (e.g., full cache-line width) to avoid multi-beat
transfers entirely; (b) tracking `storeInFlight` per beat with a beat counter
and allowing the next store to begin after the last beat is sent (not after the
response returns) — this weakens TSO to store-store ordering only and may not
be correct for all TSO implementations; (c) using a store buffer with multiple
entries that can merge consecutive stores to the same cache line before
writeback, reducing the number of separate `storeInFlight` episodes.

### 2.10 Snoop Invalidation

The D-cache port is a **snooping port** (`isSnooping() = true`). Snoop
invalidations arrive from **two sources**:

1. **`recvTimingSnoopReq()`** ([lsq.cc:487-513](../../../../src/cpu/o3/lsq.cc#L487-L513)):
   Direct snoop requests from the coherence subsystem. If the packet
   carries `isInvalidate()`, `checkSnoop()` is called for all threads.

2. **`recvTimingResp()` with invalidate** ([lsq.cc:457-475](../../../../src/cpu/o3/lsq.cc#L457-L475)):
   A response packet that also carries an invalidate (e.g.,
   `ReadRespWithInvalidate`). After `completeDataAccess()` processes the
   response, `checkSnoop()` is called for all threads.

**Ordering constraint**: In the `recvTimingResp()` path, `completeDataAccess()`
is called **before** `checkSnoop()`. This ensures that the `ReExec` fault
set by `checkSnoop()` is not overwritten by `writeback()` →
`inst->completeAcc()` in `completeDataAccess()`
([lsq.cc:460-467](../../../../src/cpu/o3/lsq.cc#L460-L467)).

When a cache invalidation arrives:

1. `checkSnoop()` at [lsq_unit.cc:443](../../../../src/cpu/o3/lsq_unit.cc#L443)
   first calls `handleLockedSnoop()` for **all** CPU contexts
   ([lsq_unit.cc:450-456](../../../../src/cpu/o3/lsq_unit.cc#L450-L456)),
   then scans all LQ entries.
2. The **head load** (LQ begin) is checked for LL/SC reservation conflicts
   ([lsq_unit.cc:470-474](../../../../src/cpu/o3/lsq_unit.cc#L470-L474)).
3. **All subsequent loads** are scanned:
   - Under **TSO** (`needsTSO = true`): once a matching load is found,
     `force_squash = true` — **all subsequent loads** are marked for
     re-execution, not just the matching one
     ([lsq_unit.cc:490-494](../../../../src/cpu/o3/lsq_unit.cc#L490-L494)).
     This is a conservative but correct approach ensuring no load reordering
     past the invalidated address.
   - Under **relaxed** models (`needsTSO = false`): only the matching load
     is marked for re-execution via `ReExec` fault. Non-matching loads with
     `possibleLoadViolation` set are also squashed. The `force_squash` flag
     is never set, so younger loads that don't overlap the snoop address are
     not affected.
   - Matching loads get `ReExec` fault → `setStateToFault()`.
   - Non-matching loads with `possibleLoadViolation` set also get squashed.

**Snoop address matching**: The snoop address is aligned to the cache block
boundary via `pkt->getAddr() & cacheBlockMask`
([lsq_unit.cc:463](../../../../src/cpu/o3/lsq_unit.cc#L463)). Each LQ entry
is checked via `request->isCacheBlockHit(invalidate_addr, cacheBlockMask)`,
which compares the aligned cache block address of the load against the snoop
address. Entries without a valid effective address (`!effAddrValid()`), that
are strictly ordered, or that have no request are skipped
([lsq_unit.cc:482-483](../../../../src/cpu/o3/lsq_unit.cc#L482-L483)).

**Snoop response**: After `checkSnoop()` completes, the LSQ does not send an
explicit acknowledgment packet back to the coherence subsystem. The snoop is
processed silently — loads marked with `ReExec` will be re-executed on
subsequent cycles. The `snoop_resp_valid` signal (Section 3.5) is a local
indication to the D-cache that the snoop has been processed and the LSQ's
state is consistent.

**Hardware cost of same-cycle snoop processing**: The requirement to scan all
LQ entries in the same cycle as a snoop arrival requires parallel address
comparison across all valid LQ entries. For an LQ of size `LQSize`, this
requires `LQSize` comparators operating in parallel with normal load
execution. For `LQSize ≤ 32`, this is typically achievable in a single cycle.
For larger LQ sizes, a 2-cycle pipelined snoop scan may be necessary, with
the first cycle performing the address match and the second cycle applying
the `ReExec` faults. This would increase the violation detection latency by
1 cycle but relax the timing constraint.

**Snoop comparator width optimization:** The snoop address is aligned to the
cache block boundary (`pkt->getAddr() & cacheBlockMask`), and the LQ entries
are checked via `isCacheBlockHit()` which also aligns to the cache block.
Therefore, the snoop comparison can use **cache-line-aligned addresses**
rather than byte-precise addresses, reducing the comparator width from
`AddrWidth` to `AddrWidth - log2(cacheLineSize)`. For a 64-byte cache line,
this reduces a 48-bit comparison to 42 bits — a 12.5% reduction in
comparator area and power.

### 2.11 Cache Maintenance Instructions

Cache maintenance operations (e.g., cache clean, invalidate) travel through
the SQ path but carry no data. They are handled as follows:

- **Forwarding exclusion**: Cache maintenance stores are excluded from the
  store-to-load forwarding scan
  ([lsq_unit.cc:1423-1424](../../../../src/cpu/o3/lsq_unit.cc#L1423-L1424)).
- **Data copy skip**: The `write()` function skips `memcpy` for cache
  maintenance requests
  ([lsq_unit.cc:1654](../../../../src/cpu/o3/lsq_unit.cc#L1654)).
- **Writeback**: They proceed through the normal store writeback path to
  reach the D-cache where the maintenance operation is performed.

**HW Design Note — Cache maintenance store writeback port contention:**
Cache maintenance stores consume D-cache store ports during writeback despite
carrying no data payload. Under TSO with `storeInFlight`, a cache maintenance
store blocks all subsequent stores for a full D-cache round-trip even though
it performs no data transfer. Mitigations include: (a) issuing cache
maintenance stores to a dedicated maintenance port (if the D-cache provides
one), bypassing the normal store port accounting; (b) bypassing the
`storeInFlight` serialization for cache maintenance stores if the memory
model permits (cache maintenance is typically an ordering barrier, not a
data transfer, so serializing it with data stores may be unnecessary).

### 2.12 Local Access / Memory-Mapped IPR

Memory-mapped IPR (Internal Processor Register) accesses bypass the D-cache
entirely via the `isLocalAccess()` path.

**Load path** ([lsq_unit.cc:1392-1406](../../../../src/cpu/o3/lsq_unit.cc#L1392-L1406)):
The request's `localAccessor` callback is invoked directly. A
`WritebackEvent` is scheduled at `cpu->clockEdge(delay)` where `delay` is
the return value of the local accessor.

**Store path** ([lsq_unit.cc:915-927](../../../../src/cpu/o3/lsq_unit.cc#L915-L927)):
The request's `localAccessor` is invoked with a `WriteReq` packet.
`completeStore()` is called immediately — no D-cache access occurs.

### 2.13 Stale Translation / TLBI Handling

TLB invalidation (TLBI) operations require marking in-flight translations
as potentially stale. The mechanism is:

1. `recvTimingSnoopReq()` receives a TLBI Ext Sync packet
   ([lsq.cc:499-512](../../../../src/cpu/o3/lsq.cc#L499-L512)).
2. `startStaleTranslationFlush()` marks all valid LSQ entries with
   `hasStaleTranslation = true`
   ([lsq_unit.cc:1264-1276](../../../../src/cpu/o3/lsq_unit.cc#L1264-L1276)).
3. After each response completes, `checkStaleTranslations()` is called.
   If any entry still has `hasStaleTranslation = true`, the TLBI sync
   completion is deferred.
4. Once all entries are clear, a `TLBI_EXT_SYNC_COMP` message is sent to
   the cache ([lsq.cc:1573-1600](../../../../src/cpu/o3/lsq.cc#L1573-L1600)).

### 2.14 Data Prefetch Handling

Data prefetch instructions interact with the LSQ as follows:

- **Load prefetches**: Execute through the normal load path but skip the
  SQ forwarding scan entirely
  ([lsq_unit.cc:1412](../../../../src/cpu/o3/lsq_unit.cc#L1412)).
  After D-cache access, the response is processed normally but the data
  is not written to a destination register. `lsq_execute_resp_valid` is
  asserted when the D-cache response arrives (asynchronous, same timing as
  a normal D-cache load). `lsq_execute_resp_is_load = 1` and
  `lsq_execute_result` carries the prefetched data (which the consumer
  discards).
- **Store prefetches**: During writeback, data prefetch stores are skipped
  — the `storeWBIt` is advanced without sending a packet to D-cache
  ([lsq_unit.cc:842-844](../../../../src/cpu/o3/lsq_unit.cc#L842-L844)).
  The store prefetch is completed immediately via `completeStore(storeWBIt++)`
  without D-cache access.
- Prefetch entries still occupy LQ/SQ slots and are freed at commit
  (loads) or writeback (stores).

### 2.15 Hardware Transactional Memory (HTM)

**Scope:** This section documents the LSQ's role in HTM transaction
management — specifically, how the LSQ tracks transactional state, marks
packets, handles cache-initiated aborts, and restores transaction UIDs on
squash. The following HTM aspects are **in scope**: (1) per-instruction HTM
metadata (`htmUid`, `htmDepth`), (2) per-thread HTM state in LSQUnit
(`htmStarts`, `htmStops`, `lastRetiredHtmUid`), (3) HTM-aware packet marking,
(4) store-to-load forwarding within transactions, (5) cache-initiated abort
handling, (6) squash recovery of transaction UIDs, (7) UnsquashableDirectRequest
for HTM commands. The following HTM aspects are **out of scope** for this block
spec: (a) the cache hierarchy's transactional write-set/read-set tracking,
(b) transaction conflict detection and resolution policy, (c) HTM checkpoint
and register-state rollback mechanisms, (d) ISA-specific HTM semantics beyond
what the LSQ observes. These out-of-scope aspects are handled by the cache
hierarchy and ISA layer, not by the LSQ.

The LSQ tracks HTM transactional state for load and store instructions. Two per-instruction fields in `DynInst` carry HTM metadata ([dyn_inst.hh:1013-1014](../../../../src/cpu/o3/dyn_inst.hh#L1013-L1014)):

| Field | Type | Description |
|-------|------|-------------|
| `htmUid` | `uint64_t` | Transaction unique identifier. Set when the instruction enters a transaction (`isHtmStart`). `-1` when not in a transaction. |
| `htmDepth` | `uint64_t` | Nesting depth of the transaction. 0 when not in a transaction. Incremented on HtmStart, decremented on HtmStop. |

**Per-thread HTM state in LSQUnit** ([lsq_unit.hh:481-485](../../../../src/cpu/o3/lsq_unit.hh#L481-L485)):

| State | Type | Description |
|-------|------|-------------|
| `htmStarts` | `int` | Count of HtmStart instructions currently in the LQ. Incremented on `insertLoad()` for HtmStart instructions, decremented on squash. |
| `htmStops` | `int` | Count of HtmStop instructions currently in the LQ. Incremented on `insertLoad()` for HtmStop instructions, decremented on squash. |
| `lastRetiredHtmUid` | `uint64_t` | Most recently committed transaction UID. Used to restore the checkpoint UID on squash if no in-flight HtmStart exists. |

**HTM insert behavior** ([lsq_unit.cc:354-388](../../../../src/cpu/o3/lsq_unit.cc#L354-L388)): When a HtmStart instruction is inserted into the LQ:

1. `htmStarts++`
2. Compute `htm_depth = htmStarts - htmStops`
3. If the instruction is not already in a transactional state, generate a new `htmUid` from the ISA checkpoint
4. Call `inst->setHtmTransactionalState(htm_uid, htm_depth)`

When a HtmStop instruction is inserted: `htmStops++`.

**HTM packet marking** ([lsq.cc:1219-1231](../../../../src/cpu/o3/lsq.cc#L1219-L1231)): When building packets for loads or stores, if `inst->inHtmTransactionalState()` is true, the packet is marked with `setHtmTransactional(inst->getHtmTransactionUid())`. This informs the cache hierarchy that the access belongs to a transaction.

**HTM store-to-load forwarding** ([lsq_unit.cc:1508-1527](../../../../src/cpu/o3/lsq_unit.cc#L1508-L1527)): Forwarding within a transaction is permitted. The forwarded data packet is marked as transactional with the same `htmUid`. The assertion `load_inst->getHtmTransactionUid() == storeQueue[store_it._idx].instruction()->getHtmTransactionUid()` ensures both load and store belong to the same transaction.

**HTM abort from cache** ([lsq_unit.cc:111-160](../../../../src/cpu/o3/lsq_unit.cc#L111-L160)): When a D-cache response carries `htmTransactionFailedInCache()`, the LSQ creates a `GenericHtmFailureFault` on the instruction. For loads, the fault reason is derived from the cache return code (`FAIL_SELF → SIZE`, `FAIL_REMOTE → MEMORY`, `FAIL_OTHER → OTHER`). For stores, the failure is logged but ignored (stores cannot tolerate faults — the transaction must be aborted through the load path).

**HTM squash recovery** ([lsq_unit.cc:964-1020](../../../../src/cpu/o3/lsq_unit.cc#L964-L1020)): On squash, `htmStarts` and `htmStops` are decremented for squashed HtmStart/HtmStop instructions. After squashing the LQ, the LSQ scans remaining entries for the most recent valid `htmUid`. If found, the ISA checkpoint's `htmUid` is restored to that value; otherwise, it is restored to `lastRetiredHtmUid`. This ensures that after a squash, the transaction UID state is consistent with the remaining in-flight instructions.

**UnsquashableDirectRequest for HTM commands** ([lsq.hh:627-642](../../../../src/cpu/o3/lsq.hh#L627-L642)): HTM commands (e.g., transaction begin/end sent to the cache) and TLBI operations use `UnsquashableDirectRequest`, which bypasses translation entirely. Translation is marked as started and finished immediately with a dummy physical address of 0x0. These requests are not subject to squash or stale translation checks.

**HW Design Note — UnsquashableDirectRequest dummy address:** The dummy physical address `0x0` used by `UnsquashableDirectRequest` must be filtered from snoop matching and cache block hit checks to prevent false aliasing with real addresses at physical address 0x0. A hardware implementation should either: (a) use a reserved physical address range that is guaranteed to never contain real data (e.g., the highest physical address), or (b) add a per-request `is_unsquashable` flag that causes the snoop scanner and cache block hit logic to skip these requests entirely.

**HW Design Note — UnsquashableDirectRequest port allocation:** `UnsquashableDirectRequest` packets bypass the normal LQ/SQ pipeline and should **not** consume load or store D-cache ports. These are control packets (HTM commands, TLBI operations) that use a dedicated control path to the D-cache. A hardware implementation must either: (a) provide a separate control port for these requests, or (b) multiplex them onto the D-cache request interface without port accounting (i.e., they do not increment `usedLoadPorts` or `usedStorePorts`).

Data prefetch instructions are documented in Section 2.14.

### 2.16 Squash Handling

On `bc_iew_squash` or `bc_rob_squashing`, `squash(squashed_seq_num)` is called:

1. **LQ**: Walk from tail backward. All entries with `seqNum > squashed_seq_num`
   are invalidated and popped. If the squashed entry is the stalling load,
   clear `stalled` flag.
   ([lsq_unit.cc:950-983](../../../../src/cpu/o3/lsq_unit.cc#L950-L983))

2. **SQ**: Walk from tail backward. Entries with `seqNum > squashed_seq_num`
   and `canWB = false` (uncommitted) are invalidated and popped.
   **Committed stores** (`canWB = true`) are **not squashed** — they survive
   and will be written back to D-cache. The walk **terminates** (not skips)
   when a `canWB = true` entry is encountered — since stores are committed
   in program order, all older entries also have `canWB = true` and are
   automatically preserved. This `break`-on-`canWB` semantics is confirmed
   by the C++ code at [lsq_unit.cc:1029-1031](../../../../src/cpu/o3/lsq_unit.cc#L1029-L1031).
   ([lsq_unit.cc:1026-1057](../../../../src/cpu/o3/lsq_unit.cc#L1026-L1057))

3. **In-flight D-cache requests**: If a squashed load has an in-flight request,
   the LSQRequest detects `squashed()` on the response path and discards the
   result (`ignoredResponses` stat).

4. **LL/SC reservations**: Any reservations younger than the squash point must
   be cleared.

5. **memDepViolator**: Cleared if the violator's seqNum is beyond the squash
   point ([lsq_unit.cc:1022-1024](../../../../src/cpu/o3/lsq_unit.cc#L1022-L1024)).

A hardware implementation must walk LQ and SQ at `SquashWidth` entries per
cycle. The LSQ **cannot** squash all entries in a single cycle unless
`SquashWidth ≥ max(LQSize, SQSize)`. With a typical `SquashWidth` of 4–8
entries per cycle, squashing a full 32-entry LQ requires 4–8 cycles. During
the multi-cycle squash walk, the LQ and SQ are partially squashed — entries
already walked are freed, but entries not yet reached remain valid. The IQ
must not issue **any** instructions (not just memory instructions) for the
squashed thread until the squash walk completes and `lsq_squash_complete` is
asserted. Allowing non-memory instructions to issue during the squash walk
could lead to inconsistencies — for example, a non-memory instruction writing
to a register that a surviving load depends on. Committed stores (`canWB = true`)
are skipped during the SQ squash walk, reducing the effective walk length when
many stores are already committed.

**Squash + `pop_front` interaction:** During a multi-cycle squash walk, the
SQ head may advance due to `completeStore()` batch-popping completed entries
(`pop_front`). The squash walk uses a snapshot of the tail pointer taken at
the start of the squash operation — concurrent `pop_front` advances do not
affect the walk bounds. The walk proceeds from the current tail toward the
head; entries that have already been popped are no longer in the queue and
are naturally skipped. A hardware implementation must ensure that the squash
walk's iteration bounds are determined atomically at the start of the squash
and are not modified by concurrent `pop_front` operations.

**LQ and SQ squash parallelism:** The LQ and SQ squash walks are independent
— they scan different data structures with different criteria (LQ invalidates
all entries younger than the squash point; SQ skips committed entries). A
hardware implementation **should** perform both walks in parallel using
separate `SquashWidth`-wide comparators for each queue. This halves the total
squash latency compared to serialized walks. If area constraints require
sharing a single comparator bank, the walks must be serialized; the total
squash latency is then `⌈LQ_entries / SquashWidth⌉ + ⌈SQ_entries / SquashWidth⌉`
cycles.

### 2.17 Store Writeback Pipeline Delay

In gem5, `writebackStores()` is called **before** `commitStores()` within the
same IEW tick ([iew.cc:1480](../../../../src/cpu/o3/iew.cc#L1480) vs
[iew.cc:1494](../../../../src/cpu/o3/iew.cc#L1494)). This means stores
committed in cycle N are not written back to the D-cache until cycle N+1 at
the earliest. The `lsq_writeback_req` signal is an internal LSQ trigger —
it is not a separate D-cache request signal but rather enables the
`writebackStores()` loop which uses the `dcache_req_*` interface.

**HW Design Note — Writeback bypass path:** A hardware implementation may
eliminate the 1-cycle writeback pipeline delay by processing `commitStores()`
before `writebackStores()` within the same cycle, or by providing a fast-path
from the commit stage to the writeback logic that allows a store committed in
cycle N to be issued to the D-cache in the same cycle. This requires the
commit-to-writeback data path (SQ entry read → packet build → D-cache port
arbitration) to complete within a single cycle, which may be on the critical
timing path. If the bypass path cannot meet timing, the 1-cycle delay is
unavoidable and the store writeback throughput is limited to one store every
`1 + DCACHE_HIT_CYCLES` cycles under TSO.

**Writeback → commit notification path:** When a load or store completes
(`completeDataAccess()` or `completeStore()`), the LSQ calls
`writeback(inst, pkt)` → `inst->completeAcc(pkt)` → `iewStage->instToCommit(inst)`.
This `instToCommit()` path notifies the IEW stage that the instruction's
result is ready, which triggers the WB→ROB update (marking the instruction
as executed in the ROB). In the hardware interface model, this corresponds
to `lsq_execute_resp_valid` being asserted for loads, and the WB→ROB update
interface described in the top-level spec Section 3.3.7.

### 2.18 Memory Replay / Retry Paths

Five distinct paths handle memory instruction failures:

| Path | gem5 function | When used | Scope |
|------|---------------|-----------|-------|
| **Reschedule** | `rescheduleMemInst()` | Partial store-to-load forwarding; strictly-ordered loads not yet at commit head. Marks instruction for later re-issue but does NOT put it on the ready list. | Load only |
| **Replay** | `replayMemInst()` | Blocking store completes ([lsq_unit.cc:1078](../../../../src/cpu/o3/lsq_unit.cc#L1078), [lsq_unit.cc:1201](../../../../src/cpu/o3/lsq_unit.cc#L1201)). Puts all previously rescheduled instructions back onto the ready list. Second phase of reschedule→replay protocol. | Load only |
| **Retry** | `retryMemInst()` | D-cache NAK when cache is NOT blocked. Pushes instruction onto retry list for next cycle ([lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc#L1625)). | Load only |
| **Block** | `blockMemInst()` | D-cache NAK when cache IS blocked. Instruction blocked indefinitely until `cacheUnblocked()` ([lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627)). | Load only |
| **Blocked store retry** | `writebackBlockedStore()` | Store was blocked by D-cache NAK. On `recvRetry()` → `cacheUnblocked()`, `writebackBlockedStore()` retries sending the packet ([lsq_unit.cc:802-809](../../../../src/cpu/o3/lsq_unit.cc#L802-L809), [lsq_unit.cc:1297-1303](../../../../src/cpu/o3/lsq_unit.cc#L1297-L1303)). If the retry succeeds (`isSent()`), `storePostSend()` is called. | Store only |

**Path count classification note:** The top-level spec (Section 3.3.8) lists four paths (Reschedule, Replay, Retry, Block) which cover load instruction failures. This block spec identifies a fifth path — **Blocked store retry** — which is a store-specific mechanism distinct from the load retry/block paths. The store retry path uses `writebackBlockedStore()` which is called from `writebackStores()` (when `isStoreBlocked` is true at [lsq_unit.cc:814-817](../../../../src/cpu/o3/lsq_unit.cc#L814-L817)) and from `recvRetry()` ([lsq_unit.cc:1297-1303](../../../../src/cpu/o3/lsq_unit.cc#L1297-L1303)). Unlike the load paths which go through the IQ's retry/blocked lists, the store retry path is handled entirely within the LSQ via the `isStoreBlocked` flag and the `storeWBIt` iterator. A hardware implementation must implement all five paths.

**Load re-execution flow**: When a load receives a `ReExec` fault (from
snoop invalidation), it is re-issued through `executeLoad()`. The
instruction's `initiateAcc()` reuses the saved `LSQRequest` if
`translationStarted()` is already true
([lsq.cc:781-783](../../../../src/cpu/o3/lsq.cc#L781-L783)), avoiding
redundant translation.

### 2.19 Barrier Instruction Handling

The LSQ has a **limited and indirect** role in barrier instruction handling.
Read barriers and write barriers are primarily managed by the MemDepUnit
within the IQ, not by the LSQ. This section consolidates all barrier-LSQ
interactions for clarity.

**Barrier dispatch path** ([iew.cc:1045](../../../../src/cpu/o3/iew.cc#L1045)):
Read barriers and write barriers are dispatched via `instQueue.insertBarrier(inst)`,
which calls `MemDepUnit::insertBarrierSN()` ([mem_dep_unit.cc:160](../../../../src/cpu/o3/mem_dep_unit.cc#L160)).
Barriers are **not** inserted into the LQ or SQ — they occupy only the IQ and ROB.
The MemDepUnit enforces that:
- **Read barriers** block subsequent loads from issuing until the barrier completes
  (`loadBarrierSNs` set at [mem_dep_unit.cc:165](../../../../src/cpu/o3/mem_dep_unit.cc#L165)).
- **Write barriers** block subsequent stores from issuing until the barrier completes
  (`storeBarrierSNs` set at [mem_dep_unit.cc:167](../../../../src/cpu/o3/mem_dep_unit.cc#L167)).

**Barrier commit gate** ([commit.cc:1119-1145](../../../../src/cpu/o3/commit.cc#L1119-L1145)):
When a barrier reaches the ROB head, Commit treats it as non-speculative
(similar to AMOs and SCs). Before allowing the barrier to execute, Commit
checks `iew_has_stores_to_wb(tid)` — if any stores are pending writeback,
the barrier must wait ([commit.cc:1133](../../../../src/cpu/o3/commit.cc#L1133)).
This is the LSQ's primary contribution to barrier correctness: ensuring all
prior stores have been observed before a barrier executes.

**Summary of barrier-LSQ interactions:**

| Barrier Type | LSQ Interaction | Mechanism | Spec Section |
|-------------|----------------|-----------|-------------|
| Read barrier | Indirect — Commit gates barrier execution on `iew_has_stores_to_wb` | `hasStoresToWB()` at [commit.cc:1133](../../../../src/cpu/o3/commit.cc#L1133) | §3.2, §3.9 |
| Write barrier | Indirect — same as read barrier | Same as above | §3.2, §3.9 |
| Strictly-ordered load | Direct — LSQ reschedules until load reaches commit head | `effAddrValid(false)` + `rescheduleMemInst()` at [lsq_unit.cc:1355-1374](../../../../src/cpu/o3/lsq_unit.cc#L1355-L1374) | §2.2, §3.8 |
| Release store | Direct — LSQ defers writeback until store is at SQ head | `isRelease()` check at [lsq_unit.cc:855-865](../../../../src/cpu/o3/lsq_unit.cc#L855-L865) | §2.9 |
| Acquire load | Indirect — treated as strictly-ordered by some ISAs; otherwise no LSQ interaction | ISA-dependent | — |

**Key point:** A hardware implementation of the LSQ does not need special
barrier detection logic. The LSQ's existing mechanisms — `iew_has_stores_to_wb`
for Commit's barrier gate, strictly-ordered load rescheduling, and release
store SQ-head enforcement — are sufficient. The MemDepUnit in the IQ handles
the primary barrier scheduling constraints.

### 2.20 Internal State Elements

#### 2.20.1 `storeWBIt` — Store Writeback Iterator

A `StoreQueue::iterator` pointing to the first SQ entry that may be ready
for writeback ([lsq_unit.hh:490](../../../../src/cpu/o3/lsq_unit.hh#L490)).

| Event | Action |
|-------|--------|
| Reset | `storeWBIt = storeQueue.begin()` ([lsq_unit.cc:233](../../../../src/cpu/o3/lsq_unit.cc#L233)) |
| Store sent to cache | `storeWBIt++` in `storePostSend()` ([lsq_unit.cc:1096](../../../../src/cpu/o3/lsq_unit.cc#L1096)) |
| SC failure | `storeWBIt++` after `completeStore()` ([lsq_unit.cc:908](../../../../src/cpu/o3/lsq_unit.cc#L908)) |
| Zero-size store | `completeStore(storeWBIt++)` ([lsq_unit.cc:838](../../../../src/cpu/o3/lsq_unit.cc#L838)) |
| Data prefetch skip | `storeWBIt++` ([lsq_unit.cc:843](../../../../src/cpu/o3/lsq_unit.cc#L843)) |
| Local access store | `storeWBIt++` ([lsq_unit.cc:925](../../../../src/cpu/o3/lsq_unit.cc#L925)) |

#### 2.20.2 `storesToWB` — Store Writeback Counter

Tracks the number of SQ entries eligible for writeback
([lsq_unit.hh:478](../../../../src/cpu/o3/lsq_unit.hh#L478)).

| Event | Action |
|-------|--------|
| Regular store commit | `++storesToWB` in `commitStores()` ([lsq_unit.cc:796](../../../../src/cpu/o3/lsq_unit.cc#L796)) |
| AMO/SC execute | `++storesToWB` in `executeStore()` ([lsq_unit.cc:732](../../../../src/cpu/o3/lsq_unit.cc#L732)) |
| Store complete | `--storesToWB` in `completeStore()` ([lsq_unit.cc:1166](../../../../src/cpu/o3/lsq_unit.cc#L1166)) |
| Reset | `storesToWB = 0` in `resetState()` ([lsq_unit.cc:227](../../../../src/cpu/o3/lsq_unit.cc#L227)) |

#### 2.20.3 `isStoreBlocked` — Store Blocked Flag

Indicates that a store packet failed to send to D-cache and needs retry
([lsq_unit.hh:511](../../../../src/cpu/o3/lsq_unit.hh#L511)).

| Event | Action |
|-------|--------|
| Store send fails (NAK) | `isStoreBlocked = true` in `trySendPacket()` ([lsq_unit.cc:1252](../../../../src/cpu/o3/lsq_unit.cc#L1252)) |
| Store send succeeds | `isStoreBlocked = false` in `trySendPacket()` ([lsq_unit.cc:1241](../../../../src/cpu/o3/lsq_unit.cc#L1241)) |
| Blocked store retry succeeds | Cleared implicitly when `sendPacketToCache()` → `trySendPacket()` succeeds |

#### 2.20.4 `cacheBlockMask`

Address mask for a cache block, computed as `~(cacheLineSize - 1)`
([lsq_unit.cc:240](../../../../src/cpu/o3/lsq_unit.cc#L240)). Used for:

- Snoop address alignment in `checkSnoop()`
- `isCacheBlockHit()` comparisons
- `handleLockedWrite()` / `handleLockedSnoop()` address matching

#### 2.20.5 `sqIt` / `lqIt` — Queue Iterator Fields

Each DynInst carries iterator fields for its position in the LQ/SQ:

| Field | Set by | Usage |
|-------|--------|-------|
| `sqIt` | `insertLoad()` (set to `storeQueue.end()`) and `insertStore()` (set to `storeQueue.getIterator(sqIdx)`) | Marks the SQ position at dispatch time; used as the starting point for the forwarding scan in `read()` |
| `lqIt` | `insertLoad()` (set to `loadQueue.getIterator(lqIdx)`) and `insertStore()` (set to `loadQueue.end()`) | Marks the LQ position; used as the starting point for violation scanning in `checkViolations()` |

#### 2.20.6 `updateLSQNextCycle` Flag

Set to `true` in `completeStore()` when the SQ head is popped
([lsq_unit.cc:1183](../../../../src/cpu/o3/lsq_unit.cc#L1183)). Signals
IEW to update LSQ-related state on the next cycle.

#### 2.20.7 Per-Thread State Summary

The following table consolidates all per-thread state elements in the LSQ
with estimated bit widths for hardware area estimation. Each `LSQUnit`
([lsq_unit.hh:460-520](../../../../src/cpu/o3/lsq_unit.hh#L460-L520))
maintains one instance of these elements per thread.

| State Element | Type | Estimated Bit Width | C++ Source | Description |
|--------------|------|---------------------|-----------|-------------|
| `loadQueue` | SRAM array | `LQSize × LQEntryWidth` | [lsq_unit.hh:466](../../../../src/cpu/o3/lsq_unit.hh#L466) | Load queue circular buffer |
| `storeQueue` | SRAM array | `SQSize × SQEntryWidth` | [lsq_unit.hh:463](../../../../src/cpu/o3/lsq_unit.hh#L463) | Store queue circular buffer |
| LQ head/tail pointers | Registers | `2 × log2(LQSize)` | CircularQueue internals | LQ head and tail indices |
| SQ head/tail pointers | Registers | `2 × log2(SQSize)` | CircularQueue internals | SQ head and tail indices |
| `storesToWB` | int | `log2(SQSize+1)` | [lsq_unit.hh:478](../../../../src/cpu/o3/lsq_unit.hh#L478) | Store writeback counter |
| `storeWBIt` | Index register | `log2(SQSize)` | [lsq_unit.hh:490](../../../../src/cpu/o3/lsq_unit.hh#L490) | Store writeback iterator |
| `storeInFlight` | bool | 1 | [lsq_unit.hh:514](../../../../src/cpu/o3/lsq_unit.hh#L514) | TSO single-store-in-flight flag |
| `stalled` | bool | 1 | [lsq_unit.hh:499](../../../../src/cpu/o3/lsq_unit.hh#L499) | Partial forwarding stall flag |
| `stallingStoreIsn` | InstSeqNum | SeqNumWidth | [lsq_unit.hh:503](../../../../src/cpu/o3/lsq_unit.hh#L503) | Stalling store sequence number |
| `stallingLoadIdx` | ssize_t | `log2(LQSize)` | [lsq_unit.hh:505](../../../../src/cpu/o3/lsq_unit.hh#L505) | Stalling load LQ index |
| `isStoreBlocked` | bool | 1 | [lsq_unit.hh:511](../../../../src/cpu/o3/lsq_unit.hh#L511) | Store D-cache NAK blocked flag |
| `memDepViolator` | DynInstPtr | SeqNumWidth | [lsq_unit.hh:517](../../../../src/cpu/o3/lsq_unit.hh#L517) | Violating load sequence number |
| `needsTSO` | bool | 1 | [lsq_unit.hh:520](../../../../src/cpu/o3/lsq_unit.hh#L520) | TSO memory model flag |
| `depCheckShift` | unsigned | `log2(AddrWidth)` | [lsq_unit.hh:472](../../../../src/cpu/o3/lsq_unit.hh#L472) | Address shift for violation check |
| `checkLoads` | bool | 1 | [lsq_unit.hh:475](../../../../src/cpu/o3/lsq_unit.hh#L475) | Load-on-load violation check enable |
| `cacheBlockMask` | Addr | AddrWidth | [lsq_unit.hh:493](../../../../src/cpu/o3/lsq_unit.hh#L493) | Cache block address mask |
| `htmStarts` | int | `log2(LQSize+1)` | [lsq_unit.hh:482](../../../../src/cpu/o3/lsq_unit.hh#L482) | In-flight HtmStart count |
| `htmStops` | int | `log2(LQSize+1)` | [lsq_unit.hh:483](../../../../src/cpu/o3/lsq_unit.hh#L483) | In-flight HtmStop count |
| `lastRetiredHtmUid` | uint64_t | 64 | [lsq_unit.hh:485](../../../../src/cpu/o3/lsq_unit.hh#L485) | Last committed transaction UID |
| LL/SC reservation_valid | bool | 1 | ISA-level state | Per-thread reservation flag |
| LL/SC reservation_addr | Addr | AddrWidth | ISA-level state | Per-thread reservation address |
| LL/SC reservation_tid | ThreadId | ThreadIdWidth | ISA-level state | Per-thread reservation owner |

**Per-thread scalar state total** (excluding SRAM arrays):
Approximately `3 × SeqNumWidth + 2 × AddrWidth + 3 × log2(SQSize) + 2 × log2(LQSize) + 8` bits.
For typical parameters (SeqNumWidth=64, AddrWidth=48, LQSize=SQSize=32):
≈ 192 + 96 + 15 + 10 + 8 = **321 bits** per thread.

**SRAM array area** dominates: `LQSize × LQEntryWidth + SQSize × SQEntryWidth`.
For LQSize=SQSize=32 with DataWidth=64 and MaxDataBytes=32:
LQEntry ≈ 64 + 64 + 5 + 1 = 134 bits → 32 × 134 = 4,288 bits.
SQEntry ≈ 134 + 256 + 3 + 1 = 394 bits → 32 × 394 = 12,608 bits.
Total SRAM ≈ **16,896 bits** (2.1 KB) per thread.

### 2.21 Hardware Structures

#### 2.21.1 Result Queue (Load Retry Queue)

The LSQ maintains a **Result Queue** of load instructions whose D-cache responses
have been received but whose results have not yet been written back to the
register file. This queue decouples D-cache response arrival from writeback
scheduling.

In gem5, this is implemented via the `WritebackEvent` mechanism: when a load
response arrives via `recvTimingResp()`, a `WritebackEvent` is scheduled
([lsq_unit.cc:1540-1546](../../../../src/cpu/o3/lsq_unit.cc#L1540-L1546)).
For D-cache hit loads, the event is scheduled at `curTick()` (same-cycle
writeback). For forwarded loads, the event is also scheduled at `curTick()`
(same-cycle). For store responses, the `completeDataAccess()` path triggers
`writeback()` which calls `instToCommit(inst)`.

A hardware implementation should provide a **Result Queue** with `WritebackWidth`
entries per cycle, populated by D-cache responses and SQ forwarding results.
The queue feeds into the writeback stage which writes results to the PhysRegFile
and notifies the IQ.

#### 2.21.2 Zombie Request Table (Self-Owned LSQRequest Tracking)

When an LSQ entry is freed (squashed or committed) while an in-flight D-cache
request or translation is still outstanding, the `LSQRequest` becomes **self-owned**
(an "orphan" or "zombie" request). The **Zombie Request Table** tracks these
self-owned requests until all outstanding operations complete.

In gem5, this is implemented via the `LSQEntryFreed` and `Discarded` flags in
`LSQRequest` ([lsq.hh:319-337](../../../../src/cpu/o3/lsq.hh#L319-L337)).
The request self-destructs when `isAnyOutstandingRequest()` returns false
(i.e., `numInTranslationFragments == 0 && _numOutstandingPackets == 0 &&
!(WritebackScheduled && !WritebackDone)`).

A hardware implementation must track:

| Condition | Action |
|-----------|--------|
| LSQ entry freed, translation still in-flight | Request enters Zombie table; translation response is processed but result discarded |
| LSQ entry freed, D-cache packet outstanding | Request enters Zombie table; response is processed but result discarded (`ignoredResponses` stat) |
| All outstanding operations complete | Zombie entry is freed |

The Zombie Request Table requires `LQSize + SQSize` entries in the worst case
(all entries freed simultaneously with in-flight operations). In practice,
a smaller table with back-pressure on the squash/free path is sufficient.

**Practical sizing recommendation:** The number of simultaneously freed entries
with in-flight operations is bounded by the pipeline depth and D-cache latency,
not the total LQ/SQ size. Specifically:
- On a squash, the number of entries freed with in-flight D-cache requests is
  bounded by the number of loads that were issued to the D-cache before the
  squash signal arrived: approximately `LoadPorts × DCACHE_HIT_CYCLES` entries.
- On a commit, entries are freed one at a time (head of queue), so at most 1
  entry may have an in-flight translation at any given time.
- A practical sizing of `2 × LoadPorts × DCACHE_HIT_CYCLES + 2` entries
  covers the common case (simultaneous squash + commit + ongoing translations).
  For `LoadPorts=2` and `DCACHE_HIT_CYCLES=1`, this yields 6 entries — far
  smaller than `LQSize + SQSize = 64`. If the table overflows, the LSQ must
  stall the squash/commit path until zombie entries are freed (back-pressure).

#### 2.21.3 Load Retry State Machine

The LSQ implements a **Load Retry State Machine** that handles D-cache NAKs
and blocked load requests. The state machine has three states per in-flight load:

| State | Description | Transition |
|-------|-------------|-------------|
| **IDLE** | Load is not waiting for retry | → RETRY on `dcache_resp_retry` when cache is not blocked |
| **RETRY** | Load is on the retry list, re-issued next cycle | → IDLE on successful send; → BLOCKED if cache becomes blocked |
| **BLOCKED** | Load is blocked until `cacheUnblocked()` | → RETRY on `cacheUnblocked()` (moved to retry list) |

In gem5, this is implemented via `retryMemInst()` (pushes to retry list,
[lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc#L1625)) and
`blockMemInst()` (pushes to blocked list,
[lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627)). The IQ
manages these lists: `retryMemInsts` and `blockedMemInsts` are drained
each cycle in `scheduleReadyInsts()`.

A hardware implementation must provide per-load retry state tracking with
the following signals to the IQ:

- `lsq_load_retry_req` / `lsq_load_retry_inst` — load should be retried next cycle
- `lsq_load_block_req` / `lsq_load_block_inst` — load is blocked on cache
- `lsq_load_retry_ready` — cache is unblocked, move blocked→retry

### 2.22 Circular Queue Hardware Mapping

The LQ and SQ are implemented as `CircularQueue<>` templates in gem5
([lsq_unit.hh:447-448](../../../../src/cpu/o3/lsq_unit.hh#L447-L448)).
In hardware, these map to:

| Software | Hardware | Description |
|----------|----------|-------------|
| `loadQueue` | LQ SRAM array | `LQSize` entries × `LQEntry` width. Read/write ports: 1 write (dispatch), 1 read (execute/commit), 1 read (violation check) |
| `storeQueue` | SQ SRAM array | `SQSize` entries × `SQEntry` width. Read/write ports: 1 write (dispatch), 1 read (execute/commit), 1 read (forwarding CAM), 1 read (violation check) |
| `head` pointer | Head register | Points to oldest valid entry; advances on commit (LQ) or writeback completion (SQ) |
| `tail` pointer | Tail register | Points to next free slot; advances on insert |
| `advance_tail()` | Tail++ | Allocates entry at dispatch |
| `pop_front()` | Head++ | Frees entry at commit/writeback |

**LQ and SQ port arbitration:**

| Operation | LQ Ports | SQ Ports |
|-----------|----------|----------|
| Insert (dispatch) | Write tail | Write tail |
| Execute (address compute) | Read by index | Read by index |
| Forwarding scan (CAM) | — | CAM read (all entries between `load.sqIt` and `storeWBIt`) |
| Violation check | Read (younger loads) | Read (younger stores) |
| Commit | Read head, pop | — |
| Writeback | — | Read head, pop |
| Snoop scan | Read (all entries) | — |
| Squash | Read/write (tail→head walk) | Read/write (tail→head walk, skip committed) |

### 2.23 CAM-Based SQ Forwarding Search

The SQ forwarding scan (`read()` at
[lsq_unit.cc:1408-1471](../../../../src/cpu/o3/lsq_unit.cc#L1408-L1471))
searches the SQ from youngest to oldest store between the load's SQ position
and the store writeback pointer. In hardware, this maps to a **Content-Addressable
Memory (CAM)** search:

| CAM Parameter | Value |
|---------------|-------|
| CAM width | `2 × AddrWidth` (physical address comparison — see Section 2.2 point 2 for mandatory physical address requirement) |
| CAM depth | `SQSize` (worst case: all SQ entries) |
| CAM read ports | `LoadPorts` (one parallel search per simultaneous load execution; gem5 processes loads sequentially but hardware can issue `LoadPorts` loads per cycle) |
| Search key | Load's physical address range `[req_s, req_e)` |
| Search range | From `load.sqIt` to `storeWBIt` (backward) |
| Match condition | Address range overlap: `(req_s < st_e) && (req_e > st_s)` |
| Comparison logic per entry | 4 × AddrWidth-bit comparators (`req_s ≥ st_s`, `req_e ≤ st_e`, `req_s < st_e`, `req_e > st_s`) + 2 × AddrWidth-bit adders for range endpoint computation (`req_e = req_s + size`, `st_e = st_s + size`) |
| Priority | Youngest matching store wins (closest to `load.sqIt`) — scan direction is youngest-to-oldest, first full match terminates the search |
| Result | Forwarded data from matching SQ entry's `_data[]` array |

**CAM output encoding:**

| CAM match | Coverage | Action |
|-----------|----------|--------|
| No match | — | No forwarding; proceed to D-cache |
| Single match, full coverage | Full | `lsq_forwarding_valid=1`, `lsq_forwarding_data=selected_data` |
| Single match, partial coverage | Partial | Stall load; `stalled=1`, reschedule |
| Multiple matches | — | Conservatively stall; partial forwarding |

**Critical path note:** The CAM search + data mux + byte-select logic is on the
critical timing path for load result delivery. The zero-cycle forwarding latency
in gem5 (Section 2.2 point 4) requires this path to complete within a single
cycle. If timing closure is not achievable, a 1-cycle forwarding latency must
be parameterized (see Section 8.6).

**CAM power and area considerations:** With SQ depth 32 and physical address
width 48 bits, the full-associative CAM requires 32 × (2 × 48) = 3,072 bits
of stored address state per load port. The comparison logic requires 4 × 48 =
192 bit-comparators per entry (for `store_has_lower_limit`, `store_has_upper_limit`,
`lower_load_has_store_part`, `upper_load_has_store_part`), totaling
32 × 192 = 6,144 bit-comparisons per load port, plus 2 × 48-bit adders for
range endpoint computation (`req_e = req_s + size`, `st_e = st_s + size`).

**Scaling note:** The bit-comparison count scales linearly with both `SQSize`
and `AddrWidth`. For `SQSize = 64`, the count doubles to 12,288. For 64-bit
physical addresses (e.g., ARMv8 with LPA), the count increases by 33% to
8,192 per load port at `SQSize = 32`. The general formula is:
`SQSize × 4 × AddrWidth` bit-comparisons per load port. This directly impacts
the forwarding latency recommendation (see Section 2.24.5) — larger SQ sizes
or wider addresses make 0-cycle forwarding increasingly difficult to achieve.
This is large and power-hungry — every load execution activates all SQ entries
for address comparison. A hardware implementation may consider the following
optimizations:

| Optimization | Description | Trade-off |
|-------------|-------------|-----------|
| **SQ partitioning** | Divide the SQ into age-based banks (e.g., 4 banks of 8 entries). Only the youngest bank is searched first; older banks are searched only on a miss. | Reduces active CAM entries per search; adds bank-select mux delay and partial-hit complexity. |
| **Bloom filter pre-check** | A small Bloom filter indexed by address hash gates the full CAM search. Only entries whose hash matches the load's hash are compared. | Reduces power by filtering non-matching entries; adds false-positive risk (must fall through to D-cache on Bloom miss, no correctness impact). |
| **Age-filtered search** | Limit the CAM search depth to `N` entries from the load's `sqIt` position (e.g., N=8). Older stores are not checked; the load falls through to D-cache. | Reduces CAM depth and power; may miss forwarding opportunities for old stores still in the SQ, increasing D-cache traffic. Correctness is preserved (D-cache has the latest committed data). |
| **Sub-line address comparison** | Use cache-line-aligned addresses (after `depCheckShift`) instead of byte-precise addresses for the CAM match. Refine with byte-level comparison only on CAM hits. | Reduces comparator width from 48 to ~40 bits; may increase false-positive matches requiring byte-level re-check. |

These optimizations are hardware implementation choices that do not affect the
functional specification. The gem5 C++ model performs a full linear scan of the
SQ and does not implement any of these optimizations.

**Load port utilization during forwarding:** When a load executes, the SQ CAM
search and the D-cache access port are used in sequence — the CAM is searched
first, and the D-cache port is only consumed if the CAM search produces no
forwarding hit. If forwarding succeeds (`lsq_forwarding_valid = 1`), the
D-cache load port is **not** consumed, freeing it for other loads in the same
cycle. This means the effective load port throughput is higher than `LoadPorts`
when forwarding hits are frequent, since forwarded loads bypass the D-cache
entirely. A hardware implementation should ensure that the CAM search result
is available early enough in the cycle to release the D-cache port allocation
for other loads. With `FORWARDING_LATENCY = 0`, the CAM result and D-cache
port decision must both complete within the same cycle, which may constrain
timing. With `FORWARDING_LATENCY = 1`, the D-cache port is held for one cycle
while the CAM result is registered, then released if forwarding succeeds.

### 2.24 Timing Specifications

#### 2.24.1 DTLB Access Latency

| Scenario | Latency | Description |
|----------|---------|-------------|
| DTLB hit | `DTLB_HIT_CYCLES` (design parameter, default 1) | Virtual address translated to physical address. `dtlb_resp_valid` asserted `DTLB_HIT_CYCLES` cycles after `dtlb_req_valid`. |
| DTLB miss (page walk) | Variable (10–1000+ cycles) | `dtlb_resp_miss` asserted. LSQ stalls the instruction; translation is re-initiated after the page walk completes. The `isTranslationDelayed()` path returns early from execute. |

**Design parameter:** `DTLB_HIT_CYCLES` — the number of cycles from
`dtlb_req_valid` to `dtlb_resp_valid` for a TLB hit. Must be at least 1
(registered). The DTLB response includes the physical address, fault status,
and miss indication.

#### 2.24.2 D-Cache NAK/Retry Timing

| Scenario | Latency | Description |
|----------|---------|-------------|
| `dcache_resp_retry` (NAK, cache not blocked) | 1 cycle | Load is pushed to retry list; re-issued on the next cycle via `scheduleReadyInsts()`. |
| `dcache_resp_retry` (NAK, cache blocked) | Indefinite | Load is pushed to blocked list; remains blocked until `cacheUnblocked()` is called. |
| `cacheUnblocked()` → retry | 1 cycle | All blocked loads are spliced into retry list; re-issued on the next cycle. |
| `recvReqRetry()` (store port NAK) | 1 cycle | `isStoreBlocked` set; store retried next cycle via `writebackBlockedStore()`. |

**Back-pressure signals:**

| Signal | Direction | Description |
|--------|-----------|-------------|
| `dcache_resp_retry` | D-Cache → LSQ | Per-response NAK: retry this specific request |
| `dcache_req_retry` | D-Cache → LSQ | Per-request-port NAK: D-cache cannot accept new requests on this port |
| `cacheUnblocked` | D-Cache → LSQ | D-cache is ready to accept requests again |

#### 2.24.3 Snoop Handling Timing

| Scenario | Timing | Description |
|----------|--------|-------------|
| `snoop_inv_valid` assertion | 1 cycle | Snoop invalidation arrives from coherence subsystem. LSQ must process in the same cycle: scan all LQ entries, mark matching loads with `ReExec` fault. |
| `snoop_resp_valid` assertion | Same cycle as `snoop_inv_valid` | LSQ acknowledgment of snoop processing. |
| TSO snoop squash | Same cycle | Under TSO, once a matching load is found, all subsequent loads are marked for re-execution. |
| Relaxed snoop squash | Same cycle | Under relaxed models, only the matching load and loads with `possibleLoadViolation` are marked for re-execution. Younger non-overlapping loads are unaffected. |
| LL/SC reservation clear | Same cycle | `handleLockedSnoop()` clears reservation if snoop address matches. |

**Snoop processing priority:** Snoop invalidations are typically higher priority
than normal D-cache responses to ensure memory ordering correctness. The LSQ
must process snoops in the same cycle they arrive, before any new load execution
begins, to prevent loads from observing stale data.

#### 2.24.4 Insert/Commit Handshake Latency

| Operation | Latency | Description |
|-----------|---------|-------------|
| `lsq_insert_*` → `lsq_insert_ack` | 0 cycles (combinational) | Insertion acknowledgment in the same cycle. If full, `lsq_insert_full` is asserted instead. |
| `lsq_commit_load_seqnum` → LQ entry freed | 0 cycles (combinational) | CommitLoads clears the entry and pops the head in the same cycle. |
| `lsq_commit_store_seqnum` → `canWB` set | 0 cycles (combinational) | CommitStores marks the entry as writeback-eligible in the same cycle. |
| `lsq_writeback_req` → `lsq_writeback_req_to_dcache` | 0 cycles (combinational) | Writeback request triggers D-cache send in the same cycle if ports are available. |

**Store writeback pipeline delay:** Stores committed in cycle N are written back
to D-cache in cycle N+1 at the earliest, because `writebackStores()` is called
before `commitStores()` in the same IEW tick (see Section 2.17).

#### 2.24.5 Zero-Cycle Forwarding Clarification

Store-to-load forwarding in gem5 is scheduled at `curTick()`
([lsq_unit.cc:1546](../../../../src/cpu/o3/lsq_unit.cc#L1546)), which is
effectively **combinational (zero additional cycles)**. This means:

- The SQ CAM search, data mux, and byte-select logic must complete within
  the same cycle as the `lsq_execute_req_valid` assertion.
- `lsq_execute_resp_valid` and `lsq_forwarding_valid` are asserted concurrently
  in the same cycle as the request for forwarded loads.
- `lsq_forwarding_data` is the data from the matching SQ entry, selected by
  the CAM match result and byte-offset within the store data.

**Parameterization:** The gem5 source contains a `@todo` comment stating
"1 cycle load-store forwarding latency" while scheduling at `curTick()`
(0 cycles). A hardware implementation should treat this as a
parameterizable `FORWARDING_LATENCY` (0 or 1 cycle):

| `FORWARDING_LATENCY` | Behavior |
|----------------------|----------|
| 0 (combinational) | Same as gem5: `lsq_execute_resp_valid` asserted in same cycle as `lsq_execute_req_valid` for forwarded loads. |
| 1 (registered) | `lsq_execute_resp_valid` asserted 1 cycle after `lsq_execute_req_valid` for forwarded loads. The CAM search result is registered before driving the result bus. |

When `FORWARDING_LATENCY = 1`, the load's result is available 1 cycle later.
This increases the load-to-use latency for forwarded loads by 1 cycle but
relaxes the critical timing path through the SQ CAM.

**Recommendation:** `FORWARDING_LATENCY = 1` is recommended for hardware
implementations with `SQSize ≥ 16`. The 0-cycle forwarding path requires the
full SQ CAM search (6,144 bit-comparisons for SQSize=32), data mux, and
byte-select logic to complete within a single cycle, which is unlikely to
close timing at moderate clock frequencies. The gem5 `@todo` comment at
[lsq_unit.cc:1543-1545](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1545)
("1 cycle load-store forwarding latency") also suggests the developers
intended to change the default to 1 cycle.

---

## 3. Interface Signal Tables

> **Authoritative source:** The tables in Sections 3.1–3.8 below are the
> authoritative definition of the LSQ's external interface signals. The parent
> spec's Section 3.3.8 (IEW/Dispatch→LSQ Interface) and Section 3.3.9 (LSQ↔D-Cache
> Interface) are **summary versions** that may omit implementation-specific
> signals. The IEW block spec's Section 3.8 (IEW↔LSQ Interface) is a
> time-qualified view of the same signals. In case of any discrepancy, the
> tables in this section take precedence.

### 3.1 IEW → LSQ (Insert / Execute / Commit)

Source: Section 3.3.8 of the parent spec.

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` | 1 | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Load instruction (see Section 6.1 for fields) |
| `lsq_insert_store_valid` | 1 | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Store instruction (see Section 6.1 for fields) |
| `lsq_insert_thread` | ThreadIdWidth | Thread ID for the inserted instruction |
| `lsq_insert_is_atomic` | 1 | Insert as atomic (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_store_cond`. **Error handling:** If both `lsq_insert_is_atomic` and `lsq_insert_is_store_cond` are asserted simultaneously (indicating a bug in Decode/Rename), the LSQ must treat this as a fatal error (assertion). An instruction cannot be both an atomic and a store conditional. |
| `lsq_insert_is_store_cond` | 1 | Insert as store conditional (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_atomic`. **LSQ behavior at insert time:** The LSQ does not differentiate SC inserts from regular store inserts — `insertStore()` treats them identically (same SQ allocation, same iterator setup). The signal is provided so that the IQ can use `insertNonSpec()` for SC instructions. The LSQ differentiates SCs from regular stores at **execute time** (setting `canWB = true` immediately, see Section 2.7) and **writeback time** (checking the LL/SC reservation via `handleLockedWrite()`, see Section 2.7). |
| `lsq_execute_req_valid` | 1 | Request load/store execution |
| `lsq_execute_is_load` | 1 | 1=Load execution, 0=Store execution (selects internal LSQ path) |
| `lsq_execute_inst` | DynInstWidth | Instruction to execute (see Section 6.2 for fields) |
| `lsq_commit_load_seqnum` | SeqNumWidth | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | Commit stores up to this seqNum |
| `lsq_commit_thread` | ThreadIdWidth | Thread ID for commit operations |
| `lsq_writeback_req` | 1 | Trigger for the LSQ's internal `writebackStores()` loop. When asserted, the LSQ attempts to send committed store data to the D-cache via the `dcache_req_*` interface (Section 3.3). This signal is **not** a D-cache request itself — it enables the LSQ's writeback state machine which uses `dcache_req_valid`/`dcache_req_addr`/`dcache_req_data` to perform the actual D-cache access. Asserted ≥1 cycle after commit (see Section 2.17). |
| `lsq_squash_seqnum` | SeqNumWidth | Sequence number for squash operation. All instructions with `seqNum > lsq_squash_seqnum` are invalidated in the LQ and SQ (subject to `canWB` survival for committed stores, see Section 2.16). Corresponds to the `squash(squashed_seq_num)` call at [lsq_unit.cc:944](../../../../src/cpu/o3/lsq_unit.cc#L944). |
| `lsq_squash_thread` | ThreadIdWidth | Thread ID for the squash operation |

### 3.2 LSQ → IEW (Response / Status)

> **⚠ Consistency note — LSQ → IEW signals in top-level spec:**
>
> The top-level spec's Section 3.3.8 (LSQ → IEW response/status table) now includes
> all signals defined in this block spec's Section 3.2. Nine signals were previously
> missing and have been added: `lsq_load_retry_valid`, `lsq_load_retry_seqnum`,
> `lsq_load_block_valid`, `lsq_load_block_seqnum`, `lsq_load_retry_ready`,
> `lsq_update_next_cycle`, `mdu_violation_valid`, `lsq_drain_done`,
> `lsq_squash_complete`. The signal `iew_has_stores_to_wb` is present in the
> top-level spec as `bc_iew_has_stores_to_wb` in the backward control bus
> (Section 3.2.1) rather than in the LSQ → IEW table. In case of discrepancy,
> the tables in this section take precedence (see authoritativeness note at the
> start of Section 3).

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_ack` | 1 | Insertion acknowledged |
| `lsq_insert_full` | 1 | LSQ full (insertion rejected) |
| `lsq_execute_resp_valid` | 1 | Execute result valid. **Timing depends on execution path** (see table below). A single signal encodes multiple timing models; the consumer must demultiplex based on `lsq_execute_resp_is_load` and `lsq_forwarding_valid` to determine the source and timing class of the response. |
| `lsq_execute_resp_is_load` | 1 | Response is for a load (1) or store (0). For loads, `lsq_execute_result` carries loaded data. For stores, only `lsq_execute_fault` is meaningful. AMOs set `lsq_execute_resp_is_load = 0` at execute time (store path — combinational), but also produce a load-like result asynchronously via `recvTimingResp()` (see note below). |
| `lsq_execute_fault` | FaultWidth | Fault from memory access |
| `lsq_execute_result` | DataWidth | Load result data (valid for loads and AMOs; unused for stores) |
| `lsq_free_lq_entries` | log2(LQSize+1) | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | Available SQ entries |
| `lsq_store_violation` | 1 | Memory ordering violation detected — triggers full pipeline squash |
| `lsq_store_violator_seqnum` | SeqNumWidth | Sequence number of the violating load instruction. Valid only when `lsq_store_violation = 1`. **One-shot signal:** Calling `getMemDepViolator()` clears the violation flag, so this signal is valid for exactly one cycle per violation event. The consumer (IEW) must capture the seqNum in the same cycle; losing this signal means losing the violation training opportunity for the StoreSet predictor. **Hardware alternative:** A hardware implementation may prefer a **sticky-bit** design where `lsq_store_violation` remains asserted until explicitly cleared by an acknowledgment signal (`lsq_store_violation_ack`) from IEW. This relaxes the timing constraint on the consumer but requires an additional handshake signal and a clear mechanism. The one-shot design matches gem5's `getMemDepViolator()` semantics ([lsq_unit.cc:416-423](../../../../src/cpu/o3/lsq_unit.cc#L416-L423)) which atomically reads and clears `memDepViolator`. **Recommendation:** Use the sticky-bit design with `lsq_store_violation_ack` handshake. The one-shot design requires the consumer to capture the seqNum in the exact cycle the violation is detected, creating a tight timing constraint that is difficult to meet in hardware. The sticky-bit design relaxes this at the cost of one additional signal and a simple clear-flop per thread. |
| `lsq_forwarding_data` | DataWidth | Store-to-load forwarded data from **exactly one** SQ entry (the youngest store with full address coverage). Valid when `lsq_forwarding_valid = 1`. The LSQ does not merge data from multiple overlapping stores — if the youngest overlapping store has only partial coverage, the load is stalled (see Section 2.2 point 8). When forwarding occurs, `lsq_forwarding_data` carries the load result and `lsq_execute_result` is **not** valid — the consumer must use `lsq_forwarding_data` instead. When no forwarding occurs (`lsq_forwarding_valid = 0`), `lsq_execute_result` carries the D-cache response data. The two signals are mutually exclusive: a load receives data from either the SQ forwarding path or the D-cache path, never both. |
| `lsq_forwarding_valid` | 1 | Forwarding data is valid — indicates data from a **single** matching SQ entry is available. When asserted concurrently with `lsq_execute_resp_valid`, indicates the load's data came from the SQ rather than the D-cache. The consumer must check this signal to select between `lsq_forwarding_data` and `lsq_execute_result`. |
| `lsq_writeback_req_to_dcache` | 1 | Store writeback to D-cache port is in progress. Asserted when `writebackStores()` sends a store packet to D-cache. Remains asserted until the D-cache response completes the store. |

**`lsq_execute_resp_valid` timing classification:**

| Path | `resp_is_load` | `forwarding_valid` | Timing class | Latency from `lsq_execute_req_valid` |
|------|---------------|-------------------|--------------|--------------------------------------|
| Store-to-load forwarding (SQ hit) | 1 | 1 | Combinational | `DTLB_HIT_CYCLES + FORWARDING_LATENCY` cycles (physical address must be available before forwarding scan; see Section 2.2 point 2) |
| D-cache load (no SQ hit) | 1 | 0 | Asynchronous | `DCACHE_HIT_CYCLES` cycles (D-cache hit) or variable (miss) |
| Store execute (address compute only) | 0 | 0 | Combinational | 0 cycles (same cycle) |
| AMO execute (address compute) | 0 | 0 | Combinational | 0 cycles (same cycle); AMO *result* arrives asynchronously via `recvTimingResp()` — a separate `lsq_execute_resp_valid` assertion with `resp_is_load = 1` and `forwarding_valid = 0` |
| Predicated-false load (`memAccPredicate = false`) | 1 | 0 | Combinational | 0 cycles (same cycle, no D-cache access) |
| Load prefetch | 1 | 0 | Asynchronous | Same as D-cache load (prefetch skips SQ scan but still accesses D-cache) |

**Consumer demultiplexing rule:** When `lsq_execute_resp_valid = 1`:
- If `lsq_forwarding_valid = 1`: data came from SQ forwarding (combinational path).
- If `lsq_forwarding_valid = 0` and `lsq_execute_resp_is_load = 1`: data came from D-cache (asynchronous path) or predicated-false fast path (combinational). The consumer can distinguish these by whether the response arrives in the same cycle as the request (predicated-false) or later (D-cache).
- If `lsq_execute_resp_is_load = 0`: store/AMO address computation complete (combinational). For AMOs, a second response will follow asynchronously with the old memory value.

**AMO dual-response note:** AMOs produce **two** `lsq_execute_resp_valid` assertions for the same instruction: (1) combinational with `resp_is_load=0` (address computation complete, same cycle as request), and (2) asynchronous with `resp_is_load=1` and `forwarding_valid=0` (old memory value returned from D-cache via `recvTimingResp()` → `completeDataAccess()` → `writeback()`). The consumer must handle both assertions — the first indicates the AMO has been issued to the D-cache, and the second delivers the result that must be written to the destination register. Under TSO, the second assertion arrives after `DCACHE_HIT_CYCLES` because the AMO is serialized with other stores via `storeInFlight`.
| `lsq_writeback_addr` | AddrWidth | Physical address of the store being written back to D-cache |
| `lsq_writeback_data` | DataWidth | Data payload of the store being written back to D-cache |
| `lsq_writeback_size` | SizeWidth | Access size (in bytes) of the store being written back to D-cache |
| `mdu_violation_valid` | 1 | Violation notification from LSQ to IEW. This is a **one-bit notification signal** — the actual violator data (store and load DynInst pointers) is obtained by IEW via `getMemDepViolator()` which reads and clears `memDepViolator` atomically ([lsq_unit.cc:416-423](../../../../src/cpu/o3/lsq_unit.cc#L416-L423)). **Routing:** LSQ detects the violation → IEW reads the violator → IEW forwards the {store, violator} pair via `instQueue.violation()` → IQ forwards to `memDepUnit.violation()` for StoreSet predictor training. This is a side-channel distinct from `lsq_store_violation` (which triggers the pipeline squash). The `mdu_violation_valid` signal on this interface represents only the LSQ→IEW hop; the subsequent IEW→IQ→MemDepUnit hops carry the actual {store, violator} pair data (`mdu_violation_store_inst` / `mdu_violation_load_inst` in the IQ→MemDepUnit interface, see Section 3.3.15 of the parent spec). **Signal scope:** This signal is an LSQ→IEW output. The full routing path is: LSQ → IEW (this signal) → IQ → MemDepUnit (subsequent signals not on this interface). **Routing diagram:**
```
  LSQ                     IEW                      IQ                  MemDepUnit
  ───                     ───                      ──                  ─────────
  violation detected
  getMemDepViolator() ──> mdu_violation_valid
                          reads violator inst     ──> instQueue.violation()
                                                         {store, violator}  ──> memDepUnit.violation()
                                                                                    StoreSet training
``` |
| `lsq_load_retry_valid` | 1 | Load instruction should be retried next cycle. Asserted when D-cache NAKs a load request and the cache is not blocked. Corresponds to `retryMemInst()` at [lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc#L1625). The IQ places the instruction on its retry list for re-issue on the next cycle. |
| `lsq_load_retry_seqnum` | SeqNumWidth | Sequence number of the load to retry. Valid when `lsq_load_retry_valid = 1`. |
| `lsq_load_block_valid` | 1 | Load instruction is blocked indefinitely until D-cache unblocks. Asserted when D-cache NAKs a load request and the cache is blocked. Corresponds to `blockMemInst()` at [lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627). The IQ places the instruction on its blocked list; it remains there until `lsq_load_retry_ready` is asserted. |
| `lsq_load_block_seqnum` | SeqNumWidth | Sequence number of the blocked load. Valid when `lsq_load_block_valid = 1`. |
| `lsq_load_retry_ready` | 1 | D-cache has unblocked; all blocked loads should be moved to the retry list. Corresponds to `cacheUnblocked()` which splices the blocked list into the retry list. Asserted for one cycle when the D-cache transitions from blocked to unblocked. |
| `lsq_update_next_cycle` | 1 | LSQ internal state changed this cycle (SQ head popped in `completeStore()` at [lsq_unit.cc:1183](../../../../src/cpu/o3/lsq_unit.cc#L1183)); IEW must update LSQ-related state on the next cycle. Corresponds to `updateLSQNextCycle` flag in IEW at [iew.hh:369](../../../../src/cpu/o3/iew.hh#L369). |
| `iew_has_stores_to_wb` | MaxThreads | Per-thread flag indicating the LSQ has stores pending writeback to D-cache (`storesToWB > 0`). Routed from LSQ through IEW to Commit for the `emptyROB` four-way conjunction (`checkEmptyROB && rob->isEmpty && !hasStoresToWB && !committedStores`, [commit.cc:887](../../../../src/cpu/o3/commit.cc#L887)). Also used to gate non-speculative instruction scheduling (`inst_num == 0 && !hasStoresToWB`, [commit.cc:1133](../../../../src/cpu/o3/commit.cc#L1133)) and fault handling ([commit.cc:1189](../../../../src/cpu/o3/commit.cc#L1189)). In gem5, this is a cross-stage direct pointer call `iewStage->hasStoresToWB(tid)` ([iew.hh:225](../../../../src/cpu/o3/iew.hh#L225)) → `LSQ::hasStoresToWB()` → `LSQUnit::hasStoresToWB()` ([lsq_unit.hh:359](../../../../src/cpu/o3/lsq_unit.hh#L359)) → `storesToWB` counter. **HW note:** This must be a dedicated IEW→Commit wire (not routed through the shared backward bus), since it is a real-time status signal needed for cycle-by-cycle commit decisions. The top-level spec documents this as `bc_iew_has_stores_to_wb` in Section 3.2.1. |
| `lsq_drain_done` | MaxThreads | Per-thread drain status. Asserted when both LQ and SQ are empty and no in-flight requests exist for the thread (`lqEmpty() && sqEmpty() && !isAnyOutstandingRequest()` for all entries). In gem5, `LSQ::isDrained()` at [lsq.cc:192-208](../../../../src/cpu/o3/lsq.cc#L192-L208) checks `lqEmpty() && sqEmpty()`. Used for checkpointing and simulation state transitions. A hardware implementation must assert this signal when the thread's LSQ is fully drained to allow the pipeline to enter a quiescent state. |
| `lsq_squash_complete` | MaxThreads | Per-thread squash walk completion. Asserted when the multi-cycle squash walk (Section 2.16) has finished processing all LQ and SQ entries. The IQ must not issue **any** instructions (not just memory instructions) for the squashed thread until this signal is asserted — the squash may have invalidated the program counter, making all subsequent instructions from the pre-squash path incorrect. Without this handshake, the IQ has no way to know when it is safe to resume issue after a multi-cycle squash. In gem5, squash is synchronous (all entries processed in one call), so no handshake is needed. A hardware implementation with `SquashWidth < max(LQSize, SQSize)` requires this signal. |

### 3.3 LSQ ↔ D-Cache Interface

Source: Section 3.3.9 of the parent spec.

> **⚠ Consistency note — D-Cache interface signals in top-level spec:**
>
> The top-level spec's Section 3.3.9 now includes all signals defined in this
> block spec's Section 3.3. Four signals were previously missing and have been
> added: `dcache_req_byte_enable` and `dcache_req_tid` (LSQ → D-Cache request),
> `dcache_req_retry` and `dcache_resp_stall` (D-Cache → LSQ response). Note:
> `dcache_resp_retry` was already present in the top-level spec and was not
> missing. In case of discrepancy, the tables in this section take precedence
> (see authoritativeness note at the start of Section 3).

#### LSQ → D-Cache (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_req_valid` | 1 | D-cache request valid |
| `dcache_req_addr` | AddrWidth | Physical memory address |
| `dcache_req_is_load` | 1 | 1=Load, 0=Store |
| `dcache_req_data` | DataWidth | Store data (for stores) |
| `dcache_req_size` | SizeWidth | Access size in bytes |
| `dcache_req_flags` | FlagsWidth | Request flags (LLSC, strictly-ordered, etc.) |
| `dcache_req_byte_enable` | MaxDataBytes | Byte enable mask for partial writes. **Relationship to `dcache_req_size`:** For normal (non-masked) stores, byte enables are derived from `dcache_req_size` — bits `[size-1:0]` are set. For masked stores (`isMasked()`), byte enables are independently set by the ISA to indicate which bytes within the access size carry valid data. A hardware implementation must support both derived and independent byte enables. |
| `dcache_req_tid` | ThreadIdWidth | Thread ID for the requesting instruction. Used for per-thread port accounting in the LSQ and for response matching in SMT configurations. |

#### D-Cache → LSQ (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_resp_valid` | 1 | Response valid |
| `dcache_resp_data` | DataWidth | Load data |
| `dcache_resp_fault` | FaultWidth | Fault encountered |
| `dcache_resp_retry` | 1 | Retry request later (NAK). Corresponds to `sendTimingReq()` returning false in gem5. On NAK: if cache is not blocked, the load is pushed to the IQ retry list via `retryMemInst()` ([lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc#L1625)); if cache is blocked, the load is pushed to the IQ blocked list via `blockMemInst()` ([lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627)). |
| `dcache_req_retry` | 1 | Per-port retry grant from D-cache. Corresponds to `recvReqRetry()` callback in gem5 ([lsq_unit.cc:1297](../../../../src/cpu/o3/lsq_unit.cc#L1297)). Indicates the D-cache can now accept a previously NAK'd request. For stores, triggers `writebackBlockedStore()` ([lsq_unit.cc:802-809](../../../../src/cpu/o3/lsq_unit.cc#L802-L809)); for loads, triggers `cacheUnblocked()` ([lsq.cc:226](../../../../src/cpu/o3/lsq.cc#L226)) which moves blocked loads to the retry list. |
| `dcache_resp_stall` | 1 | Back-pressure from LSQ response buffer to D-cache. Asserted when the LSQ's response buffer is full, preventing the D-cache from sending additional responses. Replaces gem5's `recvRespThrottling` simulation artifact (see Section 8.7). The D-cache must hold the response until `dcache_resp_stall` is deasserted. |

### 3.4 LSQ ↔ DTLB Interface

Source: Section 3.3.18 of the parent spec.

#### LSQ → DTLB (request)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req_valid` | 1 | Translation request valid |
| `dtlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `dtlb_req_tid` | ThreadIdWidth | Thread ID |
| `dtlb_req_is_load` | 1 | 1=Load (Read), 0=Store (Write) |
| `dtlb_req_tag` | ReqTagWidth | Request tag for matching response to request. **Recommended encoding:** Use the LQ/SQ index as the tag value — for a load at LQ index `i`, set `dtlb_req_tag = i`; for a store at SQ index `j`, set `dtlb_req_tag = LQSize + j`. This provides a unique tag for each in-flight translation using the natural entry index, and the response tag directly identifies which LQ/SQ entry to update. |

#### DTLB → LSQ (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_resp_valid` | 1 | Translation complete |
| `dtlb_resp_paddr` | AddrWidth | Translated physical address |
| `dtlb_resp_fault` | FaultWidth | Translation fault (if any) |
| `dtlb_resp_miss` | 1 | Translation miss — page table walk required. Stall and re-issue after walk completes. Corresponds to `LSQRequest` in `Translation` state with `isTranslationDelayed() == true`. |
| `dtlb_resp_tag` | ReqTagWidth | Request tag echoed from `dtlb_req_tag` for response matching |

### 3.5 D-Cache Snoop → LSQ Interface

Source: Section 3.3.19 of the parent spec.

#### D-Cache → LSQ (snoop invalidation)

| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_inv_valid` | 1 | Snoop invalidation request from another core or coherence subsystem. Arrives via `recvTimingSnoopReq()` or as a `ReadRespWithInvalidate` response. |
| `snoop_inv_addr` | AddrWidth | Address being invalidated. Already aligned to cache block boundary by the D-cache port. |
| `snoop_inv_is_resp` | 1 | 1 = snoop arrived as part of a D-cache response (`ReadRespWithInvalidate`); 0 = direct snoop request. When 1, `completeDataAccess()` is called before `checkSnoop()` to prevent `ReExec` fault from being overwritten. |

#### LSQ → D-Cache (snoop response)

| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_resp_valid` | 1 | Snoop processed. Asserted in the same cycle as `snoop_inv_valid` after `checkSnoop()` completes. This is a local acknowledgment — it does not generate a coherence response packet. |
| `snoop_violation` | 1 | Memory ordering violation detected during snoop processing. At least one load must be re-executed. When asserted under TSO, all loads younger than the matching load are affected. |

**Snoop processing flow:**
1. `snoop_inv_valid` asserted with `snoop_inv_addr`.
2. LSQ calls `handleLockedSnoop()` for all CPU contexts (LL/SC reservation check).
3. LSQ scans all LQ entries: matching entries get `ReExec` fault; under TSO, `force_squash` propagates to all younger loads.
4. `snoop_resp_valid` asserted in the same cycle.
5. Re-executed loads are re-issued through `executeLoad()` on subsequent cycles (see Section 2.18).

### 3.6 D-Cache Port Arbitration

Source: Section 3.3.20 of the parent spec.

#### D-Cache → LSQ (port status)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_load_ports_free` | log2(LoadPorts+1) | Available load ports this cycle |
| `dcache_store_ports_free` | log2(StorePorts+1) | Available store ports this cycle |
| `cacheBlocked` | 1 | D-cache is globally blocked — cannot accept any new requests. Corresponds to the `cacheBlocked` flag at [lsq.hh:909](../../../../src/cpu/o3/lsq.hh#L909). Set when `sendTimingReq()` returns false (NAK); cleared on `recvReqRetry()` callback. While blocked, all load requests are pushed to the IQ blocked list via `blockMemInst()` ([lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc#L1627)). |

Port accounting in gem5 ([lsq.hh:926-936](../../../../src/cpu/o3/lsq.hh#L926-L936)):

| Counter/Flag | Type | Reset condition | Set/Incremented by |
|---------|------|-----------------|----------------|
| `usedLoadPorts` | int counter | Each cycle (tick) | `cachePortBusy(true)` on successful load send |
| `usedStorePorts` | int counter | Each cycle (tick) | `cachePortBusy(false)` on successful store send |
| `cacheBlocked` | bool flag | Cleared on `recvReqRetry()` callback | Set when `sendTimingReq()` returns false (NAK) |

**D-cache port arbitration priority:** When both loads and stores contend for
D-cache access in the same cycle, the C++ code processes stores first
(`writebackStores()` is called before load execution in the IEW tick at
[iew.cc:1480](../../../../src/cpu/o3/iew.cc#L1480)). A hardware
implementation should document its arbitration policy explicitly. The
recommended default is **store priority** — the primary reason is that
`writebackStores()` is called before `executeInsts()` in the C++ code
([iew.cc:1480](../../../../src/cpu/o3/iew.cc#L1480) vs
[iew.cc:1488](../../../../src/cpu/o3/iew.cc#L1488)), which means stores
are naturally serviced first in the pipeline schedule. Additionally, stores
are committed and writeback-eligible, so delaying them increases the
`storeInFlight` hold-off under TSO and delays the resolution of partial
forwarding stalls. If the D-cache has a unified port pool (rather than
separate load/store ports), the arbitration policy must be specified as a
design parameter.

**Balanced port arbitration alternative:** A strict store-priority policy
may starve critical-path loads under high store pressure. An alternative
policy is: store priority only when `storesToWB > 0` and `storeInFlight = false`
(i.e., a store is ready and waiting), otherwise load priority. This ensures
stores are not delayed when they are eligible, while allowing loads to
proceed when no store is actively waiting for a port. The choice of
arbitration policy is a microarchitectural design decision that does not
affect correctness — both policies produce the same functional results,
differing only in throughput characteristics.

**SMT port arbitration fairness:** The C++ `cachePortBusy()` method at
[lsq.hh:918-920](../../../../src/cpu/o3/lsq.hh#L918-L920) takes only the
`is_load` parameter, not a thread ID — port accounting is global across all
threads. A hardware implementation may need per-thread port budgets for
fairness in SMT configurations, especially when one thread generates
significantly more memory traffic than another. The `dcache_req_tid` signal
(Section 3.3) enables the D-cache to track per-thread port usage if needed.
Per-thread fairness is a hardware design choice not modeled in gem5.

**Split access D-cache port accounting:** Unaligned accesses that span cache-line
boundaries use `SplitDataRequest`, which generates **multiple D-cache packets**
from a single instruction ([lsq.cc:1310-1317](../../../../src/cpu/o3/lsq.cc#L1310-L1317)).
The `sendPacketToCache()` loop sends packets sequentially, consuming one D-cache
port per fragment via `trySendPacket()` → `cachePortBusy()`. A hardware
implementation must account for this in port arbitration: a single split access
may consume `2` ports in the same cycle (if both fragments are ready and ports
are available), reducing the number of other instructions that can access the
D-cache that cycle. Under TSO, a split store holds `storeInFlight` for the
entire multi-fragment transfer, blocking all subsequent stores until all
fragments complete. **Recommendation:** Reserve one additional port credit per
potential split access in the port arbitration budget, or limit split accesses
to one per cycle to avoid port starvation.

### 3.7 LL/SC Interface

The LL/SC (Load-Linked / Store-Conditional) protocol is implemented through
ISA-level callbacks in gem5 (`handleLockedRead`, `handleLockedWrite`,
`handleLockedSnoop`, `handleLockedSnoopHit`). In hardware, these map to
a reservation register and comparison logic within the LSQ. The signals
below define the formal hardware interface.

#### 3.7.1 LL/SC Reservation Signals

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `lsq_ll_set_reservation` | LSQ Execute → Reservation Reg | 1 + AddrWidth | Set the linked address reservation. Asserted when an LL load executes successfully. Carries the physical address of the linked location. In gem5: `handleLockedRead()` at [lsq_unit.cc:1387-1389](../../../../src/cpu/o3/lsq_unit.cc#L1387-L1389), called from `read()` when `request->mainReq()->isLLSC()` is true. The ISA's per-thread lock flag is set atomically with the load. |
| `lsq_ll_addr` | LSQ Execute → Reservation Reg | AddrWidth | Physical address of the LL reservation. Valid when `lsq_ll_set_reservation` is asserted. Derived from the translated physical address (`inst->physEffAddr`). |
| `lsq_sc_check_reservation` | LSQ Writeback → Reservation Reg | 1 | Check whether the SC's address matches the current reservation. Asserted when an SC store enters writeback. Returns pass/fail via `lsq_sc_reservation_result`. In gem5: `handleLockedWrite()` at [lsq_unit.cc:891-892](../../../../src/cpu/o3/lsq_unit.cc#L891-L892), called from `writebackStores()` when `inst->isStoreConditional()` is true. The `recordResult(false)` / `recordResult(true)` pair around the call prevents the SC result from being overwritten by misc-reg updates during the check. |
| `lsq_sc_reservation_result` | Reservation Reg → LSQ Writeback | 1 | Result of SC reservation check. 1 = reservation valid (SC succeeds, store proceeds to D-cache); 0 = reservation invalid (SC fails, store completes immediately with failure result). In gem5: `handleLockedWrite()` returns `bool success`. On failure, `completeStore()` is called immediately and a `WritebackEvent` is scheduled at `curTick() + 1` to write the failure result to the destination register ([lsq_unit.cc:896-911](../../../../src/cpu/o3/lsq_unit.cc#L896-L911)). |
| `lsq_ll_clear_reservation` | Snoop/Squash → Reservation Reg | 1 | Clear the LL reservation unconditionally. Asserted on: (1) snoop invalidation matching the reserved address — `handleLockedSnoop()` at [lsq_unit.cc:454](../../../../src/cpu/o3/lsq_unit.cc#L454) (called for all CPU contexts on every snoop) and `handleLockedSnoopHit()` at [lsq_unit.cc:473](../../../../src/cpu/o3/lsq_unit.cc#L473) / [lsq_unit.cc:511](../../../../src/cpu/o3/lsq_unit.cc#L511) (called on specific LQ entries with matching address and `memReqFlags & Request::LLSC`); (2) squash of the LL instruction or any younger instruction. |

#### 3.7.2 LL/SC Timing

| Event | Latency | Description |
|-------|---------|-------------|
| `lsq_ll_set_reservation` assertion | Same cycle as LL execute | Reservation set combinationally when LL load's `read()` completes. The LL flag is visible to subsequent snoop checks in the same cycle. |
| `lsq_sc_check_reservation` → `lsq_sc_reservation_result` | 0 cycles (combinational) | Reservation comparison is combinational within the writeback path. The SC proceeds or fails in the same cycle. |
| SC success → D-cache request | 1 cycle | On success, the store packet is sent to D-cache via the normal store writeback path. |
| SC failure → writeback event | 1 cycle | On failure, `completeStore()` is called immediately and a `WritebackEvent` is scheduled at `curTick() + 1` ([lsq_unit.cc:905](../../../../src/cpu/o3/lsq_unit.cc#L905)). The failure result (typically 0 written to the destination register) is available after this 1-cycle delay. |
| `lsq_ll_clear_reservation` from snoop | Same cycle as snoop | Reservation cleared in the same cycle as the snoop invalidation. Any subsequent SC will observe the cleared reservation. |

#### 3.7.3 LL/SC Reservation Register

| Field | Width | Description |
|-------|-------|-------------|
| `reservation_valid` | 1 | Reservation is active (set by LL, cleared by SC, snoop, or squash) |
| `reservation_addr` | AddrWidth | Physical address of the reserved cache line (aligned to `cacheBlockMask`) |
| `reservation_tid` | ThreadIdWidth | Thread ID that owns the reservation (per-thread in SMT) |

**Per-thread reservation:** Each thread has its own reservation register. In
gem5, the reservation is maintained in the ISA's per-thread state
(`tc->getIsaPtr()->handleLocked*`). A snoop invalidation checks all threads'
reservations — `handleLockedSnoop()` is called for all CPU contexts
([lsq_unit.cc:450-456](../../../../src/cpu/o3/lsq_unit.cc#L450-L456)).

**SC writeback ordering constraint:** SC stores must be at the head of the SQ
before writeback, same as release stores
([lsq_unit.cc:855-865](../../../../src/cpu/o3/lsq_unit.cc#L855-L865)). This
ensures all prior stores have been observed before the SC is evaluated,
preventing the SC from succeeding while an earlier store to the same address
is still pending in the SQ. Without this constraint, an older store to the
same address could complete *after* the SC checks its reservation, causing
the reservation to be invalidated between the SC's execute and writeback —
the SC would incorrectly succeed despite a conflicting store existing in the
program order.

### 3.8 Strictly-Ordered Load Interface

| Signal | Direction | Description |
|--------|-----------|-------------|
| `bc_strictly_ordered_load` | Commit → IEW → LSQ | Indicates a strictly-ordered load has reached the commit head and may now execute. In gem5, Commit sets `toIEW->commitInfo[tid].strictlyOrderedLoad` ([commit.cc:1151-1152](../../../../src/cpu/o3/commit.cc#L1151-L1152)). IEW reads it from the backward bus and calls `setAtCommit()` on the instruction ([iew.cc:1505-1508](../../../../src/cpu/o3/iew.cc#L1505-L1508)), which clears the strictly-ordered flag. The LSQ's `executeLoad()` path then sees the flag cleared and allows the load to complete. Strictly-ordered loads are rescheduled until they reach the head of the LQ and the ROB ([lsq_unit.cc:1355-1374](../../../../src/cpu/o3/lsq_unit.cc#L1355-L1374)). |

### 3.9 Backward Control Bus — Signals Produced by LSQ

The LSQ produces the following signals that are broadcast on the backward control bus to other pipeline stages:

| Signal | Destination | Width | Description |
|--------|-------------|-------|-------------|
| `bc_free_lq_entries[tid]` | Rename | log2(LQSize+1) | Available LQ entries for thread `tid`. Same as `lsq_free_lq_entries` in Section 3.2, broadcast to Rename for dispatch gating. |
| `bc_free_sq_entries[tid]` | Rename | log2(SQSize+1) | Available SQ entries for thread `tid`. Same as `lsq_free_sq_entries` in Section 3.2, broadcast to Rename for dispatch gating. |
| `bc_used_lsq[tid]` | Rename | 1 | LSQ was used this cycle by thread `tid`. Used for SMT dispatch accounting. |
| `bc_dispatched_to_lq[tid]` | Rename | 1 | Instructions dispatched to LQ for thread `tid` this cycle. |
| `bc_dispatched_to_sq[tid]` | Rename | 1 | Instructions dispatched to SQ for thread `tid` this cycle. |
| `bc_ldstq_count[tid]` | Fetch | log2(LQSize + SQSize + 1) | Total LSQ occupancy for thread `tid`. Used by Fetch for SMT I-count policy. |
| `bc_iew_has_stores_to_wb[tid]` | Commit | 1 | Same as `iew_has_stores_to_wb` in Section 3.2. Per-thread flag indicating stores pending writeback. Consumed by Commit for the `emptyROB` four-way conjunction ([commit.cc:887](../../../../src/cpu/o3/commit.cc#L887)), non-speculative scheduling gating ([commit.cc:1133](../../../../src/cpu/o3/commit.cc#L1133)), and fault handling ([commit.cc:1189](../../../../src/cpu/o3/commit.cc#L1189)). **Naming note:** The top-level spec uses `bc_iew_has_stores_to_wb`; the block spec uses `iew_has_stores_to_wb` in Section 3.2 for the LSQ→IEW hop. Both refer to the same signal — the block spec name is the LSQ-internal view, the top-level spec name is the backward-bus-qualified view. |

**Naming convention note:** The backward control bus signals in this section use the `bc_` prefix to indicate they are broadcast on the shared backward bus to other pipeline stages. The same signals appear in Section 3.2 without the `bc_` prefix, representing the LSQ-internal view before broadcast. Specifically:
- `bc_free_lq_entries[tid]` = `lsq_free_lq_entries` in Section 3.2
- `bc_free_sq_entries[tid]` = `lsq_free_sq_entries` in Section 3.2
- `bc_iew_has_stores_to_wb[tid]` = `iew_has_stores_to_wb` in Section 3.2

The `bc_` prefix is a naming convention from the top-level spec's backward bus organization (Section 3.2.1); the block spec uses the unprefixed names for signals on the LSQ→IEW direct interface.

---

## 4. Timing

### 4.1 Interface Timing Summary

| Interface | Direction | Timing Class | Latency |
|-----------|-----------|-------------|---------|
| `lsq_insert_*` → `lsq_insert_ack`/`lsq_insert_full` | IEW → LSQ → IEW | Combinational | 0 cycles |
| `lsq_execute_req_valid` → `lsq_execute_resp_valid` (store) | IEW → LSQ → IEW | Combinational | 0 cycles (address compute only; actual D-cache writeback occurs later, see Section 4.3) |
| `lsq_execute_req_valid` → `lsq_execute_resp_valid` (forwarded load) | IEW → LSQ → IEW | Combinational | `DTLB_HIT_CYCLES + FORWARDING_LATENCY` cycles (physical address must be available before forwarding scan begins; see Section 2.2 point 2) |
| `lsq_execute_req_valid` → `lsq_execute_resp_valid` (D-cache load) | IEW → LSQ → IEW | Asynchronous | `DCACHE_HIT_CYCLES` (hit) or variable (miss) |
| `lsq_execute_req_valid` → `lsq_execute_resp_valid` (AMO) | IEW → LSQ → IEW | Combinational + Asynchronous | 0 cycles (address compute) + `DCACHE_HIT_CYCLES` (result) |
| `lsq_execute_req_valid` → `lsq_execute_resp_valid` (predicated-false) | IEW → LSQ → IEW | Combinational | 0 cycles |
| `lsq_commit_load_seqnum` → LQ entry freed | IEW → LSQ | Combinational | 0 cycles |
| `lsq_commit_store_seqnum` → `canWB` set | IEW → LSQ | Combinational | 0 cycles |
| `lsq_writeback_req` → `dcache_req_valid` | IEW → LSQ → D-Cache | Sequential | ≥1 cycle (writebackStores before commitStores) |
| `dtlb_req_valid` → `dtlb_resp_valid` (hit) | LSQ → DTLB → LSQ | Registered | `DTLB_HIT_CYCLES` (default 1) |
| `dtlb_req_valid` → `dtlb_resp_valid` (miss) | LSQ → DTLB → LSQ | Asynchronous | Variable (page walk latency) |
| `dcache_req_valid` → `dcache_resp_valid` (hit) | LSQ → D-Cache → LSQ | Asynchronous | `DCACHE_HIT_CYCLES` |
| `dcache_req_valid` → `dcache_resp_retry` (NAK) | LSQ → D-Cache → LSQ | Asynchronous | 1 cycle |
| `snoop_inv_valid` → `snoop_resp_valid` | D-Cache → LSQ → D-Cache | Combinational | 0 cycles (same cycle) |
| `snoop_inv_valid` → `lsq_store_violation` | D-Cache → LSQ → IEW | Combinational | 0 cycles (same cycle) |
| `lsq_store_violation` → squash in LSQ | LSQ → IEW → Commit → LSQ | Sequential | 2 cycles (see Section 2.6) |
| `lsq_free_lq_entries` / `lsq_free_sq_entries` | LSQ → IEW (backward bus) | Combinational | 0 cycles (real-time occupancy) |
| `iew_has_stores_to_wb` | LSQ → IEW → Commit | Combinational | 0 cycles (real-time status: `storesToWB > 0`) |

### 4.2 Load Latency

**Common load execution pipeline (D-cache hit, `FORWARDING_LATENCY = 1`):**

| Cycle | Event | Signal |
|-------|-------|--------|
| N | `lsq_execute_req_valid` asserted (load) | `lsq_execute_req_valid = 1`, `lsq_execute_is_load = 1` |
| N | DTLB translation initiated | `dtlb_req_valid = 1` |
| N+1 | DTLB response (hit) | `dtlb_resp_valid = 1`, `dtlb_resp_paddr = translated_addr` |
| N+1 | SQ CAM search + D-cache request (if no forwarding hit) | `dcache_req_valid = 1` |
| N+2 | D-cache response (hit) | `dcache_resp_valid = 1`, `dcache_resp_data = load_data` |
| N+2 | `lsq_execute_resp_valid` asserted | `lsq_execute_resp_valid = 1`, `lsq_execute_resp_is_load = 1` |

**Common load execution pipeline (SQ forwarding hit, `FORWARDING_LATENCY = 1`):**

| Cycle | Event | Signal |
|-------|-------|--------|
| N | `lsq_execute_req_valid` asserted (load) | `lsq_execute_req_valid = 1`, `lsq_execute_is_load = 1` |
| N | DTLB translation initiated | `dtlb_req_valid = 1` |
| N+1 | DTLB response (hit) | `dtlb_resp_valid = 1`, `dtlb_resp_paddr = translated_addr` |
| N+1 | SQ CAM search finds hit | `lsq_forwarding_valid = 1` (next cycle with `FORWARDING_LATENCY = 1`) |
| N+2 | `lsq_execute_resp_valid` asserted with forwarding data | `lsq_execute_resp_valid = 1`, `lsq_forwarding_valid = 1`, `lsq_forwarding_data = fwd_data` |

**Note:** The DTLB translation may overlap with the SQ CAM search if the
physical address is already available from a previous translation attempt
(e.g., re-execution after snoop). In that case, the CAM search can begin in
cycle N instead of N+1, reducing total latency by 1 cycle.

**Predicated-false load fast path** (`memAccPredicate = false`):

| Cycle | Event | Signal |
|-------|-------|--------|
| N | `lsq_execute_req_valid` asserted (predicated-false load) | `lsq_execute_req_valid = 1`, `lsq_execute_is_load = 1` |
| N | `memAccPredicate = 0` detected — skip DTLB, SQ scan, D-cache | — |
| N | `lsq_execute_resp_valid` asserted (combinational) | `lsq_execute_resp_valid = 1`, `lsq_execute_resp_is_load = 1`, `lsq_forwarding_valid = 0` |
| N | `lsq_execute_result` = zero / don't care | — |

| Scenario | Latency | Source |
|----------|---------|--------|
| **D-cache hit** | `DCACHE_HIT_CYCLES` (configurable) | `lsq_execute_resp_valid` asserted `DCACHE_HIT_CYCLES` cycles after `lsq_execute_req_valid`. In gem5, D-cache uses asynchronous callback via `recvTimingResp()`. In hardware, `DCACHE_HIT_CYCLES` is a fixed design parameter — the D-cache guarantees a response within this latency for hits. |
| **D-cache miss** | Variable | Depends on L2/LLC/memory latency. Load is held in LQ until response. |
| **DTLB miss** | Variable | Page table walk latency. Load returns early from execute; re-issues after walk. |
| **Store-to-load forwarding** | `DTLB_HIT_CYCLES + FORWARDING_LATENCY` (design parameters) | Physical address must be available before the forwarding CAM scan begins (see Section 2.2 point 2). `DTLB_HIT_CYCLES` for translation + `FORWARDING_LATENCY` for CAM search + data mux. 0-cycle forwarding (`FORWARDING_LATENCY = 0`): `WritebackEvent` scheduled at `curTick()` ([lsq_unit.cc:1546](../../../../src/cpu/o3/lsq_unit.cc#L1546)). 1-cycle forwarding: SQ CAM lookup result registered before driving result bus. See Section 2.24.5 for parameterization details. |
| **Local access (IPR)** | Variable | Determined by `localAccessor()` return value; scheduled at `cpu->clockEdge(delay)` |

### 4.3 Store Writeback Latency

**Common store execution pipeline (address computation → writeback):**

| Cycle | Event | Signal |
|-------|-------|--------|
| N | `lsq_execute_req_valid` asserted (store) | `lsq_execute_req_valid = 1`, `lsq_execute_is_load = 0` |
| N | DTLB translation initiated | `dtlb_req_valid = 1` |
| N+1 | DTLB response (hit) | `dtlb_resp_valid = 1`, `dtlb_resp_paddr = translated_addr` |
| N+1 | `lsq_execute_resp_valid` asserted (address computed) | `lsq_execute_resp_valid = 1`, `lsq_execute_resp_is_load = 0` |
| — | Store data written to SQ entry; store awaits commit | — |
| N+K | Commit signals `canWB()` for this store | Normal commit (no squash), `lsq_commit_store_seqnum` asserted, store marked `canWB` |
| N+K | `writebackStores()` sends store to D-cache | `dcache_req_valid = 1`, `dcache_req_is_store = 1` |
| N+K+1 | D-cache accepts store (ACK) | `dcache_resp_valid = 1`, `dcache_resp_is_store = 1` |

**Note:** The `lsq_execute_resp_valid` for a store is returned immediately after
address computation (0-cycle in the C++ code, since stores do not access the
D-cache during execute). The actual D-cache writeback occurs later when the
store is committed and `writebackStores()` processes it. The gap between execute
and writeback (K cycles) depends on the commit latency and the store's position
in the SQ.

| Phase | Timing | Notes |
|-------|--------|-------|
| Dispatch → Execute | Variable | Store dispatched, waits for address computation |
| Execute → Commit | Variable | Store computes effective address, waits at ROB head |
| Commit → Writeback | ≥1 cycle | `writebackStores()` called before `commitStores()` in same IEW tick. Stores committed in cycle N are eligible for writeback in cycle N+1. |
| Writeback → Complete | `DCACHE_HIT_CYCLES` | D-cache response for stores; clears `storeInFlight` (TSO). |
| SC failure → Writeback | 1 cycle | `WritebackEvent` scheduled at `curTick() + 1` ([lsq_unit.cc:905](../../../../src/cpu/o3/lsq_unit.cc#L905)) |

### 4.4 TSO Store Serialization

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
            ┌───>│ Translation  │◄──────────────────────────────┐
            │    └──────┬───────┘                               │
            │           │ finish() callback                     │
            │           ▼                                       │
            │    ┌──────────────┐                               │
            │    │    Fault     │  (translation fault —         │
            │    └──────────────┘   entire access faults)       │
            │           │                                       │
            │    ┌──────────────┐                               │
            │    │ PartialFault  │  (split access: some         │
            │    └──────┬───────┘   fragments fault,            │
            │           │ isMemAccessRequired() → true          │
            │           ▼          for loads                    │
            │    ┌──────────────┐                               │
            └───>│   Request    │  (translation done, send      │
                 └──────────────┘   packet to D-cache)
                         │                                  │
                         │ (TLB miss / page walk:           │
                         │  isTranslationDelayed()          │
                         │  keeps state in Translation)     │
                         └──────────────────────────────────┘

            ┌──────────────┐
            │  Translation  │── squash while in Translation ──>  Self-owned
            └──────────────┘   (LSQEntry freed / Discarded)     (TranslationSquashed)
                                  │                                  │
                                  │ finish() callback arrives        │
                                  │ with _inst->isSquashed()         │
                                  ▼                                  │
                              squashTranslation()                     │
                              → self-destruct if isReleased()         │
```

The Translation state self-loops when a TLB miss occurs: the request stays
in `Translation` with `isTranslationDelayed() == true` until the page walk
completes and `finish()` is called again.

**Squash during Translation (Self-owned path):** When a squash arrives while
an LSQRequest is in the `Translation` state, the LSQ entry is freed
(`freeLSQEntry()` → `LSQEntryFreed` flag) or the request is discarded
(`discard()` → `Discarded` flag), but the in-flight DTLB translation cannot
be cancelled. The request becomes **self-owned** — it continues to exist
independently until the DTLB `finish()` callback arrives. When the callback
fires, `finish()` checks `_inst->isSquashed()` ([lsq.cc:852](../../../../src/cpu/o3/lsq.cc#L852));
if true, it calls `squashTranslation()` which sets the `TranslationSquashed`
flag and self-destructs if `isReleased()` is true ([lsq.hh:580-588](../../../../src/cpu/o3/lsq.hh#L580-L588)).
If the request has outstanding packets (e.g., a split access fragment was
already sent to D-cache), it waits until all packets complete before
self-destructing. **Hardware implication:** The DTLB must be designed to
always produce a response for every request — a lost translation callback
would leak the self-owned LSQRequest. The hardware LSQ must maintain a
"zombie request table" (see Section 2.21) to track these self-owned
requests until the DTLB responds.

**UnsquashableDirectRequest**: HTM commands and TLBI operations use
`UnsquashableDirectRequest` ([lsq.hh:627-642](../../../../src/cpu/o3/lsq.hh#L627-L642)),
which bypasses translation entirely. `initiateTranslation()` sets both
`TranslationStarted` and `TranslationFinished` immediately and transitions
directly to `Request` state with a dummy physical address of 0x0. These
requests are not subject to squash or stale translation checks.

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
| `Retry` | 0x0080 | Sticky: needs retry (set on NAK, never auto-cleared). Set by `packetNotSent()` which also clears `Sent` ([lsq.hh:475-479](../../../../src/cpu/o3/lsq.hh#L475-L479)). When the packet is successfully sent on retry, `packetSent()` sets `Sent` but does **not** clear `Retry` — the flag persists as a historical marker indicating the request was NAK'd at least once. The `Retry` flag has no functional effect after `Sent` is set; it is informational only. |
| `Complete` | 0x0100 | Memory access complete |
| `TranslationSquashed` | 0x0200 | Translation was squashed (self-owned path) |
| `Discarded` | 0x0400 | Request discarded (e.g., partial forwarding) |
| `LSQEntryFreed` | 0x0800 | LSQ entry freed (request is now self-owned) |
| `WritebackScheduled` | 0x1000 | Store writeback event scheduled |
| `WritebackDone` | 0x2000 | Store writeback completed. Set by `writebackDone()` at [lsq.hh:570-574](../../../../src/cpu/o3/lsq.hh#L570-L574), called from `WritebackEvent::process()` (forwarded loads, [lsq_unit.cc:80](../../../../src/cpu/o3/lsq_unit.cc#L80)) and `completeDataAccess()` for stores/atomics ([lsq_unit.cc:180](../../../../src/cpu/o3/lsq_unit.cc#L180)). Used in `isAnyOutstandingRequest()` to prevent premature request release. Note: `WritebackDone` is set on the LSQRequest object, which is distinct from the SQEntry's `_completed` flag set in `completeStore()` at [lsq_unit.cc:1165](../../../../src/cpu/o3/lsq_unit.cc#L1165). The batch-pop in `completeStore()` checks `_completed` on the SQEntry, not `WritebackDone` on the LSQRequest. |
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
                              (SKIPPED for AMO, cache maintenance, CACHE_BLOCK_ZERO)

Commit:         commitStores(seqNum)
                    └─> store.canWB() = true; ++storesToWB
                    (Note: AMOs and SCs set canWB = true at execute time,
                     not commit time; see Section 2.7)

Writeback:      writebackStores()                          [cycle N+1]
                    ├─> store.committed() = true
                    ├─> buildPackets(), sendPacketToCache()
                    └─> storePostSend()
                         ├─> storeInFlight = true (TSO)
                         └─> storeWBIt++

Complete:       completeDataAccess(pkt) → completeStore(it)
                    ├─> store.completed() = true
                    ├─> storeInFlight = false (TSO)
                    └─> pop_front all consecutive completed entries from head
```

---

## 6. DynInst Field Tables

### 6.1 Insert DynInst Fields (`lsq_insert_load_inst` / `lsq_insert_store_inst`)

Source: Section 3.4.11 of the parent spec. **The parent spec's Section 3.4.11
is the authoritative reference for the complete DynInst field breakdown.** The
table below lists only the fields consumed by the LSQ insert path; additional
fields may be present in the full DynInst structure.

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
| `lsqii_byte_enable` | MaxDataBytes | Byte enable mask for partial writes |

### 6.2 Execute DynInst Fields (`lsq_execute_inst`)

Source: Section 3.4.12 of the parent spec.

| Field | Width | Description |
|-------|-------|-------------|
| `lsqei_seqnum` | SeqNumWidth | Sequence number |
| `lsqei_tid` | ThreadIdWidth | Thread ID |
| `lsqei_is_load` | 1 | Is a load instruction |
| `lsqei_eff_addr` | AddrWidth | Effective virtual address |
| `lsqei_mem_size` | SizeWidth | Memory access size |
| `lsqei_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqei_mem_data` | DataWidth | Store data (stores) |
| `lsqei_lq_idx` | log2(LQSize+1) | LQ index (loads) |
| `lsqei_sq_idx` | log2(SQSize+1) | SQ index (stores) |
| `lsqei_is_atomic` | 1 | Atomic memory operation |
| `lsqei_mem_acc_predicate` | 1 | Memory access predicate flag. When 0, the load bypasses DTLB, SQ scan, and D-cache access (see Section 2.3). Must be checked by the LSQ before initiating any memory operation. |

Note: Physical address (`physEffAddr`) is an LSQ-internal result of DTLB
translation, set by the `finish()` callback
([lsq.cc:859](../../../../src/cpu/o3/lsq.cc#L859)). It is not an input to
the LSQ execute interface.

---

## 7. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `LQSize` | int | 32 | Number of load queue entries per thread |
| `SQSize` | int | 32 | Number of store queue entries per thread |
| `DCACHE_HIT_CYCLES` | int | 1 | **Minimum** cycles from `dcache_req_valid` to `dcache_resp_valid` for a hit. `1` enables single-cycle load-to-use. Higher values are valid but increase load-to-use latency and the number of in-flight load entries occupying the LQ. The C++ code has no fixed D-cache hit latency — it uses asynchronous callbacks — so this parameter is a hardware design choice. |
| `FORWARDING_LATENCY` | int | 1 | Store-to-load forwarding latency in cycles. 0 = combinational (same cycle as request); 1 = registered (1 cycle after request). **HW default: 1** — the gem5 default of 0 matches the C++ `curTick()` scheduling but is unlikely to close timing for realistic SQ sizes (see Section 2.24.5 for the `SQSize ≥ 16` recommendation and the 6,144 bit-comparison critical path analysis). A value of 0 may be used for very small SQ sizes (≤8 entries) where the CAM critical path is manageable. |
| `LoadPorts` | int | 2 | Number of D-cache load ports per cycle |
| `StorePorts` | int | 2 | Number of D-cache store ports per cycle |
| `needsTSO` | bool | true | Enforce Total Store Order (single-store-in-flight) |
| `SMTQueuePolicy` | enum | Dynamic | LQ/SQ sharing policy for SMT: `Dynamic`, `Partitioned`, or `Threshold` |
| `SMTThreshold` | int | — | Threshold for `Threshold` sharing policy |
| `LSQDepCheckShift` | int | 0 | Right-shift applied to addresses before dependency checking (reduces false violations at cache-line granularity) |
| `LSQCheckLoads` | bool | true | Enable load-on-load violation checking via snoop tracking. When false, `checkViolations()` is not called for loads. |
| `SquashWidth` | int | 4 | Entries walked per cycle during squash (from parent spec Section 5.1). Recommended default: 4 for `LQSize/SQSize ≤ 32`, 8 for `LQSize/SQSize ≤ 64`. Total squash latency is `⌈LQ_entries / SquashWidth⌉ + ⌈SQ_entries / SquashWidth⌉` cycles for serialized walks, or `max(⌈LQ_entries / SquashWidth⌉, ⌈SQ_entries / SquashWidth⌉)` for parallel walks (see Section 2.16). |
| `MaxDataBytes` | int | MaxVecRegLenInBytes | Maximum store data width (matches vector register width) |
| `DTLB_HIT_CYCLES` | int | 1 | Cycles from `dtlb_req_valid` to `dtlb_resp_valid` for a TLB hit. Must be at least 1 (registered output). See Section 2.24.1. |
| `ReqTagWidth` | int | log2(LQSize + SQSize) | Width of DTLB request/response tag for matching translations to LQ/SQ entries. See Section 8.9. |
| `WritebackWidth` | int | 2–4 | Number of store writeback completions the LSQ can process per cycle. Affects the Result Queue depth and the `completeStore()` batch-pop throughput. See Section 2.20.1. |
| `ResponseBufferDepth` | int | `LoadPorts × DCACHE_HIT_CYCLES` | Depth of the D-cache response buffer (hardware replacement for gem5's `recvRespThrottling`). See Section 8.7. |
| `FlagsWidth` | int | 12 | Width of the `dcache_req_flags` / `lsqii_mem_req_flags` / `lsqei_mem_req_flags` bitfield. The C++ code uses `Request::Flags` which is a `uint64_t` bitfield, but hardware only needs the following flag bits (compact encoding — bit positions below are the hardware encoding, not the C++ `Request::Flags` bit positions): |
| | | | Bit 0: `LLSC` — Load-Linked / Store-Conditional (`Request::LLSC`) |
| | | | Bit 1: `StrictlyOrdered` — Strictly-ordered access (`Request::STRICT_ORDER`) |
| | | | Bit 2: `Release` — Release semantics (`Request::RELEASE`) |
| | | | Bit 3: `HTM` — Hardware Transactional Memory (`Request::HTM`) |
| | | | Bit 4: `CACHE_BLOCK_ZERO` — Full cache block zero (`Request::CACHE_BLOCK_ZERO`) |
| | | | Bit 5: `STORE_NO_DATA` — Store writes zeros, no data payload (`Request::STORE_NO_DATA`) |
| | | | Bit 6: `CacheMaintenance` — Cache maintenance operation (`Request::CACHE_MAINTENANCE`) |
| | | | Bit 7: `Masked` — Masked store with independent byte enables (`Request::MASKED`) |
| | | | Bit 8: `NoAccess` — No actual memory access required (`Request::NO_ACCESS`) |
| | | | Bit 9: `Privileged` — Privileged access (`Request::PRIVILEGED`) |
| | | | Bit 10: `ATOMIC_RETURN_OP` — Atomic with return value (`Request::ATOMIC_RETURN_OP = 0x40000000` in C++). Required by D-cache to select the atomic execution path. |
| | | | Bit 11: `ATOMIC_NO_RETURN_OP` — Atomic without return value (`Request::ATOMIC_NO_RETURN_OP = 0x80000000` in C++). Required by D-cache to select the atomic execution path. |
| | | | **Encoding note:** Bits 10–11 map to C++ `Request::Flags` bits 30–31 respectively. The compact encoding avoids transmitting 20 unused bits (bits 10–29 of the C++ bitfield). The LSQ must translate between the compact encoding (used on the `dcache_req_flags` bus) and the C++ bit positions (used internally by `Request::Flags`). Additional ISA-specific flags may extend this width. The encoding above covers all flags consumed by the LSQ forwarding, writeback, and D-cache request logic. |
| `FaultWidth` | int | 8 | Width of the fault encoding for `lsq_execute_fault`, `dcache_resp_fault`, and `dtlb_resp_fault`. The C++ code uses `Fault` class hierarchies with dynamic dispatch; hardware requires a fixed-width encoding. Recommended encoding: |
| | | | Bits [2:0]: Fault type — 0=NoFault, 1=GenericHtmFailureFault, 2=ReExec, 3=PageTableFault, 4=AlignmentFault, 5=AddressErrorFault, 6=BreakpointFault, 7=Other |
| | | | Bits [7:3]: Fault subtype / additional context (e.g., HTM failure reason, page fault cause) |
| | | | This encoding covers all fault types observed in the LSQ path. ISA-specific fault types may require additional subtype bits. |
| `recvRespThrottling` | bool | false | Enable D-cache response throttling for load responses |
| `recvRespMaxCachelines` | int | — | Maximum cache lines processed per cycle when throttling is enabled |
| `recvRespBufferSize` | int | — | Maximum bytes processed per cycle when throttling is enabled |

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
writeback is asserted ≥1 cycle after commit (Section 2.17).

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

**Recommended hardware design for unaligned accesses:**

1. **Detect unaligned access** at execute time: if `vaddr + size` crosses
   a cache-line boundary, mark the access as split.
2. **Issue two separate DTLB translations** for the two cache-line fragments,
   each with its own tag. The first translation covers `[vaddr, line_end)`
   and the second covers `[line_start, vaddr + size)`.
3. **Issue two separate D-cache requests** for the two fragments after both
   translations complete. Each fragment uses its own D-cache port and may
   complete independently.
4. **Merge results** in the LSQ: when both fragments return, combine the
   data using byte-offset logic to produce the full load result. For stores,
   each fragment is written back separately.

This approach eliminates the `PartialFault` state (each fragment either
succeeds or faults independently) and the `IsSplit` flag on the LSQRequest.
The cost is a merge buffer per in-flight split access (typically 1–2 entries
suffice since split accesses are rare) and additional DTLB/D-cache port
consumption for the second fragment.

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
**combinational** path in the SQ CAM, as described in Section 2.2 point 4.
A hardware implementation should replicate this as a same-cycle forwarding
path from the SQ data array to the load result bus, gated by the address
comparator and size/offset logic. The gem5 source contains a
`@todo` comment at [lsq_unit.cc:1543-1545](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1545)
suggesting this may become a parameter in the future.
The spec treats forwarding latency as parameterizable. See Section 2.24.5
for the full parameterization and `FORWARDING_LATENCY = 1` recommendation,
and Section 7 for the design parameter definition.

### 8.7 Response Throttling

gem5 implements `recvRespThrottling` to limit D-cache load response
bandwidth per cycle ([lsq.cc:1391-1477](../../../../src/cpu/o3/lsq.cc#L1391-L1477)).
This is a **gem5 simulation artifact** not required in hardware — it exists
to model bandwidth limitations in the simulation framework. A hardware
implementation should **not** implement `recvRespThrottling` or the
associated `retryRespEvent` mechanism.

**Hardware replacement:** Replace `recvRespThrottling` with a fixed-size
response buffer and D-cache back-pressure:

| Parameter | Recommended value | Rationale |
|-----------|-------------------|-----------|
| Response buffer depth | `LoadPorts × DCACHE_HIT_CYCLES` | Absorbs D-cache response bursts without stalling the writeback stage. For `LoadPorts=2` and `DCACHE_HIT_CYCLES=1`, a depth of 2 suffices. |
| Back-pressure signal | `dcache_resp_stall` (1 bit, D-Cache → LSQ) | When the response buffer is full, assert `dcache_resp_stall` to prevent the D-cache from sending additional responses. The D-cache must hold the response until `dcache_resp_stall` is deasserted. |
| `recvRespMaxCachelines` | Not needed in hardware | Replaced by buffer depth |
| `recvRespBufferSize` | Not needed in hardware | Replaced by buffer depth |

The `recvRespThrottling`, `recvRespMaxCachelines`, and `recvRespBufferSize`
parameters in Section 7 are retained for gem5 compatibility only and should
be ignored by hardware implementations.

### 8.8 UnsquashableDirectRequest

gem5 uses `UnsquashableDirectRequest` for HTM commands and TLBI operations
that must bypass normal translation and squash handling
([lsq.hh:627-642](../../../../src/cpu/o3/lsq.hh#L627-L642)). A hardware
implementation should handle these as special-case control packets that
traverse the LSQ without entering the normal LQ/SQ entry pipeline.

### 8.9 DTLB Request/Response Tags

gem5's `LSQRequest` object inherently tracks the correspondence between a
translation request and its response — the same `LSQRequest` object receives
the `finish()` callback, so no explicit tag matching is needed
([lsq.hh:219](../../../../src/cpu/o3/lsq.hh#L219)). A hardware
implementation must add explicit request tags (`dtlb_req_tag` /
`dtlb_resp_tag`) to the DTLB interface so that translation responses can be
matched to the correct LQ/SQ entry when multiple translations are in flight.
The tag width (`ReqTagWidth`) must be sufficient to uniquely identify all
concurrent in-flight translations (typically `log2(LQSize + SQSize)` bits).

### 8.10 Physical Address Forwarding Mandate

gem5 uses virtual addresses for the store-to-load forwarding comparison
(`request->mainReq()->getVaddr()` and `store_it->instruction()->effAddr`
at [lsq_unit.cc:1429-1431](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1431)).
This is safe in gem5's simulation model because typical workloads do not
exhibit virtual address aliasing (two different virtual addresses mapping to
the same physical address). A hardware implementation **must** use physical
addresses for forwarding comparisons to guarantee correctness under aliasing.
This deviation increases the SQ CAM comparator width from virtual address
width to physical address width and requires that translation completes before
the forwarding scan begins (which is already the case — `effAddrValid` is set
only after translation completes at [lsq.cc:813](../../../../src/cpu/o3/lsq.cc#L813)).

### 8.11 Snoop Response Type Signal (`snoop_inv_is_resp`)

gem5 distinguishes between direct snoop requests (`recvTimingSnoopReq()` at
[lsq.cc:487](../../../../src/cpu/o3/lsq.cc#L487)) and snoops embedded in
D-cache responses (`recvTimingResp()` with `pkt->isInvalidate()` at
[lsq.cc:457](../../../../src/cpu/o3/lsq.cc#L457)) via separate callback
entry points. In the response-embedded case, `completeDataAccess()` is called
before `checkSnoop()` to prevent the `ReExec` fault from being overwritten by
`writeback()` → `inst->completeAcc()` ([lsq.cc:460-467](../../../../src/cpu/o3/lsq.cc#L460-L467)).
A hardware implementation must expose this distinction via the
`snoop_inv_is_resp` signal so the LSQ can enforce the correct processing
order. Without this signal, the LSQ cannot determine whether a snoop arrived
independently or as part of a response, potentially leading to lost `ReExec`
faults.

### 8.12 CACHE_BLOCK_ZERO Forwarding Prohibition

gem5's `CACHE_BLOCK_ZERO` stores skip `memcpy` into `_data[]`
([lsq_unit.cc:1653](../../../../src/cpu/o3/lsq_unit.cc#L1653)) but do not
set `_isAllZeros`. The SQ entry's `_data[]` array retains its
constructor-initialized zero values. In gem5, if a `CACHE_BLOCK_ZERO` store
fully covers a load's address range, the forwarding scan at
[lsq_unit.cc:1474-1490](../../../../src/cpu/o3/lsq_unit.cc#L1474-L1490)
would copy these constructor zeros to the load — producing the correct result
by accident, not by design. The zeroing actually occurs at the D-cache level
during writeback, and the cache block range zeroed may differ from the
store's byte-level address range. A hardware implementation must **prohibit**
forwarding from `CACHE_BLOCK_ZERO` stores and instead stall the load until
the store completes writeback, at which point the D-cache reflects the
correct state. This requires either: (a) a `CACHE_BLOCK_ZERO` flag on SQ
entries that the CAM search checks before forwarding, or (b) treating
`CACHE_BLOCK_ZERO` stores as having no valid data (similar to atomic stores)
in the forwarding logic.

---

## 9. Review Issue Resolutions

This section documents the review issues raised against the LSQ Block Spec,
whether each was validated against the C++ O3 source code, and what changes
were made.

### 9.1 DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| LSQ-S1: SQ CAM depth and power | SIGNIFICANT | **Yes** — The C++ `read()` function scans all SQ entries between `load_inst->sqIt` and `storeWBIt` ([lsq_unit.cc:1408-1590](../../../../src/cpu/o3/lsq_unit.cc#L1408-L1590)), confirming full-depth CAM search. | Added CAM power/area optimization table to Section 2.23 with four strategies: SQ partitioning, Bloom filter pre-check, age-filtered search, and sub-line address comparison. |
| LSQ-S2: Partial forwarding stall semantics | SIGNIFICANT | **Yes** — The C++ code uses a single global `stalled` flag per LSQUnit ([lsq_unit.hh:499](../../../../src/cpu/o3/lsq_unit.hh#L499)), blocking all younger loads. Wakeup occurs in `storePostSend()` and `completeStore()`. No max stall duration exists. | Added detailed "Partial forwarding stall semantics" table to Section 2.2 covering stall scope, single stalling load, wakeup condition, wakeup action, max stall duration, and squash interaction. Added hardware implementation note about per-load stall alternative. |
| LSQ-M1: Writeback arbitration policy | MINOR | **Yes** — The `writebackStores()` loop processes stores in strict SQ program order from `storeWBIt` forward ([lsq_unit.cc:819-824](../../../../src/cpu/o3/lsq_unit.cc#L819-L824)). | Added "Store writeback arbitration policy" to Section 2.9 with eligibility condition table and description of TSO vs. relaxed behavior. |
| LSQ-M2: `lsq_insert_is_atomic` and `lsq_insert_is_store_cond` missing from top-level spec | MINOR | **No** — Both signals ARE present in the top-level spec at lines 1498-1499 of [HW_Friendly_O3_Architecture_Spec.md](./HW_Friendly_O3_Architecture_Spec.md). | No change needed. |
| LSQ-M3: `lsq_forwarding_valid`/`lsq_forwarding_data` single-value clarification | MINOR | **Yes** — The C++ forwarding logic only supports full forwarding from a single store. Multiple overlapping stores are not merged; the youngest partial match causes a stall ([lsq_unit.cc:1474-1589](../../../../src/cpu/o3/lsq_unit.cc#L1474-L1589)). | Added "Single-store forwarding constraint" (point 8) to Section 2.2. Updated `lsq_forwarding_data` and `lsq_forwarding_valid` signal descriptions in Section 3.2 to explicitly state single-store semantics. |

### 9.2 GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| LSQ-S1: Three deviations missing from Section 8 (DTLB tags, physical address forwarding mandate, snoop_inv_is_resp) | SIGNIFICANT | **Yes** — All three deviations are now present in the spec: Section 8.9 (DTLB Request/Response Tags), Section 8.10 (Physical Address Forwarding Mandate), Section 8.11 (Snoop Response Type Signal `snoop_inv_is_resp`). Each maps to verified C++ behavior: (1) gem5 uses implicit `LSQRequest` object identity for request-response matching — hardware needs explicit tags ([lsq.hh:219](../../../../src/cpu/o3/lsq.hh#L219)); (2) gem5 uses virtual addresses for forwarding comparison ([lsq_unit.cc:1429-1431](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1431)) — hardware must use physical addresses; (3) gem5 distinguishes `recvTimingSnoopReq()` ([lsq.cc:487](../../../../src/cpu/o3/lsq.cc#L487)) from `recvTimingResp()` with invalidate ([lsq.cc:457](../../../../src/cpu/o3/lsq.cc#L457)) via separate callbacks — hardware needs `snoop_inv_is_resp` signal. | Already present in Sections 8.9, 8.10, 8.11. No additional change needed. |
| LSQ-S2: No consolidated interface signal table | SIGNIFICANT | **No** — Section 3 ("Interface Signal Tables") already provides a consolidated signal table with subsections 3.1–3.8 covering all interface signals with widths, directions, and timing. | No change needed. |
| LSQ-S3: Store forwarding priority for multiple matching stores | SIGNIFICANT | **Yes** — The C++ scan starts at `load_inst->sqIt` (youngest) and decrements toward `storeWBIt` (oldest). The first full match terminates the search ([lsq_unit.cc:1409-1416](../../../../src/cpu/o3/lsq_unit.cc#L1409-L1416)). This was already documented in Section 2.2 point 7. | Already documented. The new "Single-store forwarding constraint" (point 8) added for DS-M3 further reinforces this. |
| LSQ-S4: Top-level spec missing 3 D-cache interface signals (dcache_req_byte_enable, dcache_req_tid, dcache_resp_retry) | SIGNIFICANT | **Partially** — The top-level spec's Section 3.3.9 is missing `dcache_req_byte_enable` and `dcache_req_tid` from the LSQ → D-Cache request table. However, `dcache_resp_retry` IS present in the top-level spec (Section 3.3.9 D-Cache → LSQ response table). In gem5, byte enables are carried in the `Packet` via `req->getByteEnable()` and thread ID is `inst->threadId` used for port accounting ([lsq.hh:926-936](../../../../src/cpu/o3/lsq.hh#L926-L936)). | Added "⚠ Consistency Gap" note to Section 3.3 listing the two missing signals with C++ source mapping. Corrected the GLM review's claim that `dcache_resp_retry` is missing. |
| LSQ-L1: Replay path count classification ambiguity | LOW | **Yes** — The top-level spec (Section 3.3.8) lists four paths (Reschedule, Replay, Retry, Block) covering load failures. The block spec identifies a fifth path — Blocked store retry (`writebackBlockedStore()`) — which is a store-specific mechanism. In the C++ code, `writebackBlockedStore()` is called from `writebackStores()` ([lsq_unit.cc:814-817](../../../../src/cpu/o3/lsq_unit.cc#L814-L817)) and `recvRetry()` ([lsq_unit.cc:1297-1303](../../../../src/cpu/o3/lsq_unit.cc#L1297-L1303)), using `isStoreBlocked` flag and `storeWBIt` iterator — entirely within the LSQ, unlike load paths that go through the IQ. | Added "Scope" column to the replay/retry path table in Section 2.18 (Load only vs. Store only). Added "Path count classification note" explaining the 5-path vs 4-path distinction and the store retry mechanism. |
| LSQ-L2: AMO non-speculative attribution | LOW | **Yes** — The C++ code confirms AMOs use `insertNonSpec()` for IQ insertion (making them non-speculative in the IQ) but `insertStore()` for LSQ insertion (identical to regular stores). The non-speculative property is enforced by the IQ via `bc_non_spec_seqnum`, not by the LSQ. The previous spec text "AMOs are non-speculative in the IQ — they issue only after all prior instructions have committed" was imprecise about the attribution boundary between IQ and LSQ. | Replaced the AMO non-speculative description in Section 2.8 with a detailed "AMO non-speculative attribution" paragraph clarifying: (1) IQ enforces non-speculative execution via `insertNonSpec()` + `bc_non_spec_seqnum`; (2) LSQ inserts AMOs via `insertStore()` like regular stores; (3) LSQ differentiates AMOs at execute time and writeback time. Updated the AMO atomicity guarantees table to match. |
| LSQ-L3: Response timing complexity | LOW | **Yes** — The `lsq_execute_resp_valid` signal has multiple timing classes (combinational, asynchronous, parameterized). The C++ code confirms this complexity is inherent: stores complete in 0 cycles, forwarded loads at `curTick()` ([lsq_unit.cc:1546](../../../../src/cpu/o3/lsq_unit.cc#L1546)), D-cache loads asynchronously via `recvTimingResp()`, AMOs have dual responses. | Already addressed by the timing classification table in Section 3.2 and the consumer demultiplexing rule. No additional change needed. |
| LSQ-M1: `canWB` flag transition conditions | MINOR | **Yes** — The C++ code sets `canWB = true` in two places: `commitStores()` for regular stores ([lsq_unit.cc:794](../../../../src/cpu/o3/lsq_unit.cc#L794)) and `executeStore()` for AMOs/SCs ([lsq_unit.cc:730](../../../../src/cpu/o3/lsq_unit.cc#L730)). It is reset to `false` only in `SQEntry::clear()` ([lsq_unit.hh:180](../../../../src/cpu/o3/lsq_unit.hh#L180)). | Added `canWB` flag transition table to Section 2.1.2 with all transitions, conditions, and source references. Added key invariant about `canWB = true` entries surviving squashes. |
| LSQ-M2: LSQ interface signals missing from top-level spec | MINOR | **Partially** — The top-level spec's Section 3.3.8 LSQ → IEW table previously omitted `lsq_load_retry_valid`, `lsq_load_retry_seqnum`, `lsq_load_block_valid`, `lsq_load_block_seqnum`, `lsq_load_retry_ready`, `lsq_update_next_cycle`, and `mdu_violation_valid`. However, `lsq_insert_is_atomic` and `lsq_insert_is_store_cond` ARE present (contradicting DS-M2). | **RESOLVED** — All previously missing signals have now been added to the top-level spec's Section 3.3.8. The block spec's consistency note in Section 3.2 has been updated to reflect this. |
| LSQ-L4: CACHE_BLOCK_ZERO forwarding interaction | LOW | **Yes** — The C++ code confirms `CACHE_BLOCK_ZERO` stores skip `memcpy` into `_data[]` ([lsq_unit.cc:1653](../../../../src/cpu/o3/lsq_unit.cc#L1653)) and do NOT set `_isAllZeros`. The forwarding scan at [lsq_unit.cc:1474-1490](../../../../src/cpu/o3/lsq_unit.cc#L1474-L1490) would forward constructor-initialized zeros — correct by accident. Section 8.12 documents the hardware prohibition but the forwarding scan exclusions table in Section 2.2 point 1 did not list `CACHE_BLOCK_ZERO` as an exclusion. | Added `CACHE_BLOCK_ZERO` row to the forwarding scan exclusions table in Section 2.2 point 1, with condition `Request::CACHE_BLOCK_ZERO` and reason referencing Section 8.12. Cross-referenced the gem5 accidental-correctness behavior. |

### 9.3 Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| Store queue forwarding priority for multiple matching stores | **Yes** — Same as GLM-S3. Already documented in Section 2.2 point 7. | Already documented. Reinforced by new point 8 (single-store constraint). |
| D-cache miss handling path | **Yes** — The C++ code has no special miss handling in the LSQ. Loads wait in the LQ for the asynchronous `recvTimingResp()` callback. Squashed loads with outstanding misses have responses discarded. | Added "D-cache miss handling path" to Section 2.5 with step-by-step flow table and key properties (no LSQ visibility into hit/miss, LQ entry occupancy during miss, no MSHR interface, store miss behavior under TSO). |
| AMO atomicity guarantees | **Yes** — The C++ code confirms AMOs are non-speculative, skip `_data[]` copy, cannot forward, set `canWB` at execute time, and are serialized under TSO. | Added "AMO atomicity guarantees" table to Section 2.8 with seven properties: indivisible read-modify-write, non-speculative execution, no forwarding from AMOs, no data in `_data[]`, immediate writeback eligibility, TSO serialization, and squash immunity. |
| Missing retry/block signals in IEW interface | **Yes** — The C++ code confirms `retryMemInst()` ([lsq_unit.cc:1625](../../../../src/cpu/o3/lsq_unit.cc:1625)), `blockMemInst()` ([lsq_unit.cc:1627](../../../../src/cpu/o3/lsq_unit.cc:1627)), and `cacheUnblocked()` ([lsq.cc:226](../../../../src/cpu/o3/lsq.cc:226)) are `iewStage->` calls that produce signals not present in the top-level spec. The block spec already defines these signals in Section 3.2 (`lsq_load_retry_valid`, `lsq_load_retry_seqnum`, `lsq_load_block_valid`, `lsq_load_block_seqnum`, `lsq_load_retry_ready`). | **RESOLVED** — All previously missing signals have now been added to the top-level spec's Section 3.3.8. Same issue as GLM-M2. |
| Internal inconsistency in signal definitions | **Partially** — The `lsq_execute_resp_valid` signal description in the block spec was more nuanced than the top-level spec's description. The top-level spec previously stated "For loads, this signal is asserted `DCACHE_HIT_CYCLES` cycles after `lsq_execute_req_valid`" which is only correct for D-cache loads, not for forwarded loads (combinational) or predicated-false loads (combinational). The block spec's timing classification table in Section 3.2 is the authoritative reference. | **RESOLVED** — The top-level spec's Section 3.3.8 now documents all 6 timing classes with a reference to the block spec's Section 3.2 for the authoritative timing classification table. |
| Redundancy: forwarding mechanism descriptions overlap with top-level spec | **Yes** — The top-level spec's Section 3.3.8 contains a summary of store-to-load forwarding that overlaps with the block spec's Section 2.2. However, the block spec is the authoritative detailed reference per the note at the start of Section 3. The top-level spec's summary is intentionally less detailed. | No change needed. The block spec's Section 3 authoritativeness note already establishes precedence. The redundancy is intentional: the top-level spec provides a pipeline-level overview while the block spec provides implementation-level detail. |

### 9.4 Consistency Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| `effAddrValid` transition table missing | MEDIUM | **Yes** — The C++ code sets `effAddrValid(true)` in `pushRequest()` when translation completes ([lsq.cc:813](../../../../src/cpu/o3/lsq.cc#L813)), and clears it `false` in two places: `read()` for strictly-ordered loads ([lsq_unit.cc:1361](../../../../src/cpu/o3/lsq_unit.cc#L1361)) and partial forwarding stalls ([lsq_unit.cc:1576](../../../../src/cpu/o3/lsq_unit.cc#L1576)). Five downstream consumers guard on this flag. | Added `effAddrValid` flag transition table to Section 2.1.1 (analogous to the `canWB` transition table in Section 2.1.2), with all transitions, conditions, source references, key invariant, and downstream consumer table. |
| Seven LSQ→IEW signals missing from top-level spec | MEDIUM | **Yes** — All seven signals (`lsq_load_retry_valid`, `lsq_load_retry_seqnum`, `lsq_load_block_valid`, `lsq_load_block_seqnum`, `lsq_load_retry_ready`, `lsq_update_next_cycle`, `mdu_violation_valid`) map to verified `iewStage->` calls in the C++ source. The top-level spec's Section 3.3.8 previously omitted them. | **RESOLVED** — All seven signals have now been added to the top-level spec's Section 3.3.8. The block spec's consistency note in Section 3.2 has been updated to reflect this. |
| Two D-Cache request signals missing from top-level spec | MEDIUM | **Yes** — `dcache_req_byte_enable` and `dcache_req_tid` are present in the block spec's Section 3.3 but were missing from the top-level spec's Section 3.3.9 LSQ → D-Cache request table. `dcache_resp_retry` IS present in the top-level spec and was incorrectly reported as missing by the GLM review. | **RESOLVED** — Both signals have now been added to the top-level spec's Section 3.3.9. The block spec's consistency note in Section 3.3 has been updated to reflect this. |
| LL/SC protocol signals not formally defined | MEDIUM | **Yes** — The C++ code implements LL/SC via `handleLockedRead()` ([lsq_unit.cc:1387](../../../../src/cpu/o3/lsq_unit.cc#L1387)), `handleLockedWrite()` ([lsq_unit.cc:891](../../../../src/cpu/o3/lsq_unit.cc#L891)), `handleLockedSnoop()` ([lsq_unit.cc:454](../../../../src/cpu/o3/lsq_unit.cc#L454)), and `handleLockedSnoopHit()` ([lsq_unit.cc:473](../../../../src/cpu/o3/lsq_unit.cc#L473), [lsq_unit.cc:511](../../../../src/cpu/o3/lsq_unit.cc#L511)). The previous Section 3.7 listed three signals as "LSQ internal" without widths, timing, or formal definitions. | Replaced Section 3.7 with formal LL/SC interface definition including: (1) Section 3.7.1 — reservation signal table with directions, widths, and C++ source references; added `lsq_ll_addr` and `lsq_sc_reservation_result` signals; (2) Section 3.7.2 — LL/SC timing table; (3) Section 3.7.3 — reservation register field table with per-thread SMT notes and SC writeback ordering constraint. |

### 9.5 Second-Round Review Issues (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| SQ CAM critical path for 0-cycle forwarding (~6144 bit-comparisons) | DS §11.5, MM §11.5 | SIGNIFICANT | **Yes** — The C++ `read()` function performs a linear scan with 4 address comparisons per entry ([lsq_unit.cc:1434-1437](../../../../src/cpu/o3/lsq_unit.cc#L1434-L1437)). For SQSize=32 and AddrWidth=48, this requires 32 × 4 × 48 = 6,144 bit-comparisons per load port. The spec previously stated only 3,072 bits of "comparator state" (stored address bits) without clarifying the total comparison count. | Updated Section 2.23 CAM power/area considerations to explicitly state the 6,144 bit-comparison count, breaking down the 4 × 48-bit comparators per entry and the 2 × 48-bit adders for range endpoint computation. |
| Same-cycle snoop processing scalability for LQSize > 32 | DS §11.5 | MEDIUM | **Yes** — The C++ `checkSnoop()` iterates all LQ entries in a single call ([lsq_unit.cc:478-521](../../../../src/cpu/o3/lsq_unit.cc#L478-L521)). For large LQ sizes, this requires parallel address comparison across all entries. | Already addressed in Section 2.10 "Hardware cost of same-cycle snoop processing" paragraph with 2-cycle pipelined alternative. No additional change needed. |
| Partial forwarding stall unbounded duration | DS §11.5, GLM §8.6 | MEDIUM | **Yes** — The C++ code has no timeout mechanism. The `stalled` flag remains true until `storePostSend()` or `completeStore()` detects the stalling store ([lsq_unit.cc:1071-1078](../../../../src/cpu/o3/lsq_unit.cc#L1071-L1078), [lsq_unit.cc:1194-1201](../../../../src/cpu/o3/lsq_unit.cc#L1194-L1201)). Under TSO, the stall may be further extended by `storeInFlight` blocking the stalling store's writeback. | Already addressed in Section 2.2 "Partial forwarding stall semantics" table with "Unbounded" max stall duration and hardware implementation note about per-load stall alternative. No additional change needed. |
| Multi-beat store writeback vs. TSO `storeInFlight` interaction | DS §11.5 | SIGNIFICANT | **Yes** — The C++ model sends each store as a single packet; `storeInFlight` is held for one D-cache round-trip. A hardware implementation with multi-beat transfers must hold `storeInFlight` for the entire burst, serializing all subsequent stores. This is not modeled in gem5 but is a valid hardware concern. | Added "HW Design Note — Multi-beat store writeback under TSO" to Section 2.9 with three mitigation strategies: wide single-beat interface, per-beat `storeInFlight` tracking, and store buffer merging. |
| Store writeback pipeline delay bypass path | DS §11.5 | MEDIUM | **Yes** — The C++ code calls `writebackStores()` before `commitStores()` in the same tick ([iew.cc:1480](../../../../src/cpu/o3/iew.cc#L1480) vs [iew.cc:1494](../../../../src/cpu/o3/iew.cc#L1494)), creating a 1-cycle delay. A hardware implementation could reorder these or provide a fast-path bypass. | Added "HW Design Note — Writeback bypass path" to Section 2.17 describing the bypass optimization and its timing constraints. |
| 7 LSQ→IEW signals missing from top-level spec | DS §11.6, GLM §8.6 | SIGNIFICANT | **Yes** — All seven signals map to verified `iewStage->` calls. | **RESOLVED** — All seven signals have now been added to the top-level spec's Section 3.3.8. The block spec's consistency note in Section 3.2 has been updated. |
| 2 D-Cache interface signals missing from top-level spec | DS §11.6, GLM §8.6 | MEDIUM | **Yes** — `dcache_req_byte_enable` and `dcache_req_tid` were present in block spec but missing from top-level spec. | **RESOLVED** — Both signals have now been added to the top-level spec's Section 3.3.9. The block spec's consistency note in Section 3.3 has been updated. |
| `lsq_execute_resp_valid` timing description inconsistency | GLM §8.6 | MEDIUM | **Yes** — The top-level spec previously stated only `DCACHE_HIT_CYCLES` for loads, but the block spec's timing classification table correctly documents six timing classes. | **RESOLVED** — The top-level spec's Section 3.3.8 now documents all 6 timing classes with a reference to the block spec's Section 3.2 for the authoritative timing classification table. |
| Data prefetch section empty | GLM §8.6 | LOW | **Yes** — Section 2.14 heading existed but content was misplaced after Section 2.15 (HTM). The data prefetch content was present in the document but under the wrong section. | Moved data prefetch content from after Section 2.15 to under Section 2.14. Replaced the orphaned content with a cross-reference to Section 2.14. |
| `FORWARDING_LATENCY` default ambiguity | GLM §8.6 | LOW | **Yes** — gem5 schedules forwarding at `curTick()` (0 cycles) but the `@todo` comment at [lsq_unit.cc:1543-1545](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1545) states "1 cycle load-store forwarding latency". The spec documented the parameter but did not make a recommendation. | Added recommendation to Section 2.24.5: `FORWARDING_LATENCY = 1` is recommended for `SQSize ≥ 16` due to the 6,144 bit-comparison critical path. Cited the gem5 `@todo` comment as supporting evidence. |
| Store-to-load forwarding comparator timing analysis | MM §11.5 | SIGNIFICANT | **Yes** — The C++ `read()` scan is O(SQSize) with 4 address comparisons per entry. The spec already has detailed CAM parameters in Section 2.23 but the total bit-comparison count was understated. | Updated Section 2.23 to clarify the 6,144 bit-comparison count (same as DS SQ CAM issue above). |
| TSO store-writeback pipeline diagram | MM §11.5 | MEDIUM | **Yes** — The spec documents the 1-cycle delay in Section 2.17 and Section 4.3 but does not provide a cycle-by-cycle pipeline diagram showing the commit→writeback interaction under TSO. | Added "HW Design Note — Writeback bypass path" to Section 2.17 which describes the commit→writeback timing and the bypass optimization. A full pipeline diagram was not added as the timing tables in Section 4 already capture the information; the bypass note provides the key design insight. |
| HTM coverage partially out of scope | MM §11.5 | MEDIUM | **Yes** — The spec had substantial HTM content in Section 2.15 but no explicit scope delineation. The C++ code has full HTM abort handling in the LSQ (`completeDataAccess()` at [lsq_unit.cc:111-160](../../../../src/cpu/o3/lsq_unit.cc#L111-L160), squash recovery at [lsq_unit.cc:964-1020](../../../../src/cpu/o3/lsq_unit.cc#L964-L1020)), but some aspects (cache conflict detection, checkpoint rollback) are outside the LSQ's responsibility. | Added explicit scope statement to Section 2.15 listing seven in-scope aspects and four out-of-scope aspects with rationale. |
| `lsq_store_violation` one-shot semantics | MM §11.5 | MEDIUM | **Yes** — The C++ `getMemDepViolator()` at [lsq_unit.cc:416-423](../../../../src/cpu/o3/lsq_unit.cc#L416-L423) atomically reads and clears `memDepViolator`. The spec documented this as "one-shot" but did not discuss hardware alternatives. | Added "Hardware alternative" paragraph to `lsq_store_violator_seqnum` signal description in Section 3.2, describing the sticky-bit design with explicit acknowledgment signal (`lsq_store_violation_ack`) as an alternative to the one-shot design. |
| Per-thread LQ/SQ partitioning for SMT — cross-thread ordering | MM §11.5 | MEDIUM | **Yes** — The C++ code has per-thread LSQUnits with independent state. Cross-thread ordering is handled by the D-cache coherence protocol: snoop invalidations are broadcast to all threads ([lsq.cc:472-474](../../../../src/cpu/o3/lsq.cc#L472-L474)), and `storeInFlight` is per-thread. The spec's Section 1.1 described SMT queue policies but not cross-thread ordering constraints. | Added "Cross-thread ordering" paragraph to Section 1.1 explaining: (1) no cross-thread ordering within the LSQ, (2) coherence protocol maintains inter-thread ordering, (3) snoop broadcast to all threads, (4) `storeInFlight` is per-thread only. |
| Kimi review — no specific issues | Kimi §13.1 | — | **N/A** — Kimi review approved the spec with no specific issues. | No change needed. |

### 9.6 Third-Round Review Issues (DS, GLM, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Missing `iew_has_stores_to_wb` signal in block spec | MM §11.2.9, §11.4 | SIGNIFICANT | **Yes** — The C++ code confirms `hasStoresToWB()` is used by Commit for the `emptyROB` four-way conjunction ([commit.cc:887](../../../../src/cpu/o3/commit.cc#L887)), non-speculative instruction scheduling ([commit.cc:1133](../../../../src/cpu/o3/commit.cc#L1133)), and fault handling ([commit.cc:1189](../../../../src/cpu/o3/commit.cc#L1189)). The call chain is `IEW::hasStoresToWB()` → `LSQ::hasStoresToWB()` → `LSQUnit::hasStoresToWB()` → `storesToWB` counter ([lsq_unit.hh:359](../../../../src/cpu/o3/lsq_unit.hh#L359)). The top-level spec documents this as `bc_iew_has_stores_to_wb` but the block spec omitted it entirely from its interface tables and block diagram. | Added `iew_has_stores_to_wb` signal to Section 3.2 (LSQ → IEW response/status table), the block diagram in Section 1.2, the consistency gap note in Section 3.2 (now 8 missing signals), and the timing table in Section 4.1. |
| Forwarding Decision Matrix — forwarding behavior spread across multiple sections | DS §7.2 R5, GLM §7.2 R5 | SIGNIFICANT | **Yes** — The C++ code at [lsq_unit.cc:1422-1471](../../../../src/cpu/o3/lsq_unit.cc#L1422-L1471) implements distinct forwarding behavior for normal stores, masked stores, atomics, LLSC, STORE_NO_DATA/isAllZeros, cache maintenance, strictly-ordered, and zero-size stores. The spec documented these across Section 2.2 point 1 (exclusions), Section 2.1.2 (STORE_NO_DATA vs CACHE_BLOCK_ZERO), and Section 8.12 (CACHE_BLOCK_ZERO prohibition), making it difficult to see the complete forwarding behavior at a glance. | Added "Forwarding Decision Matrix" table (point 9) to Section 2.2 consolidating all store types × all overlap conditions with C++ source references. |
| AMO dual-response timing not explicit enough | DS §7.3 R11, GLM §7.3 R11 | MEDIUM | **Yes** — The C++ code confirms AMOs follow the store execution path (combinational response with `resp_is_load=0`) and then produce a load-like result asynchronously via `recvTimingResp()` → `completeDataAccess()` → `writeback()`. The timing classification table in Section 3.2 mentions this but the dual-response nature is subtle and easy to miss. | Added explicit "AMO dual-response note" after the consumer demultiplexing rule in Section 3.2, stating that AMOs produce two `lsq_execute_resp_valid` assertions and describing the timing and semantics of each. |
| Sticky-bit recommendation for `lsq_store_violation` | DS §7.2 R7, GLM §7.2 R7 | MEDIUM | **Yes** — The C++ `getMemDepViolator()` at [lsq_unit.cc:416-423](../../../../src/cpu/o3/lsq_unit.cc#L416-L423) atomically reads and clears `memDepViolator`, creating a one-shot signal. The spec documented the sticky-bit alternative but did not make a recommendation. The one-shot design requires the consumer to capture the seqNum in the exact cycle, which is a tight timing constraint in hardware. | Added recommendation to `lsq_store_violator_seqnum` signal description in Section 3.2: use the sticky-bit design with `lsq_store_violation_ack` handshake, with rationale. |
| Per-load stall alternative lacks concrete design details | DS §7.2 R6, GLM §7.2 R6 | MEDIUM | **Yes** — The C++ code uses a single global `stalled` flag ([lsq_unit.hh:499](../../../../src/cpu/o3/lsq_unit.hh#L499)), `stallingStoreIsn` ([lsq_unit.hh:503](../../../../src/cpu/o3/lsq_unit.hh#L503)), and `stallingLoadIdx` ([lsq_unit.hh:505](../../../../src/cpu/o3/lsq_unit.hh#L505)). The spec mentioned per-load stall as a hardware alternative but provided no concrete design. | Added "Per-load stall alternative design" table to Section 2.2 comparing global stall vs. per-load stall elements (stall flag, stalling store, stalling load, execution gate, wakeup logic, squash interaction) with area/throughput trade-off analysis. |

### 9.7 Fourth-Round Review Issues (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Cache maintenance store writeback port contention under TSO | DS LSQ-S1, Kimi LSQ-S1 | SIGNIFICANT | **Yes** — Cache maintenance stores consume D-cache store ports during writeback despite carrying no data. Under TSO with `storeInFlight`, they block all subsequent stores for a full D-cache round-trip. The C++ `writebackStores()` loop at [lsq_unit.cc:812-870](../../../../src/cpu/o3/lsq_unit.cc#L812-L870) does not distinguish cache maintenance stores from data stores for port accounting or `storeInFlight` purposes. | Added "HW Design Note — Cache maintenance store writeback port contention" to Section 2.11 with two mitigation strategies: dedicated maintenance port and `storeInFlight` bypass. |
| `UnsquashableDirectRequest` dummy address 0x0 aliasing risk | DS LSQ-M1, Kimi LSQ-M1 | MEDIUM | **Yes** — The C++ code at [lsq.hh:627-642](../../../../src/cpu/o3/lsq.hh#L627-L642) uses dummy physical address 0x0 for `UnsquashableDirectRequest`. If the D-cache or snoop logic treats 0x0 as a real address, it could match unrelated snoops or cause port aliasing. | Added "HW Design Note — UnsquashableDirectRequest dummy address" to Section 2.13 (Stale Translation / TLBI) with two mitigation options: reserved address range or per-request `is_unsquashable` flag. |
| Missing `lsq_drain_done` signal | DS LSQ-L1, Kimi LSQ-M4 | MEDIUM | **Yes** — The C++ code has `LSQ::isDrained()` at [lsq.cc:192-208](../../../../src/cpu/o3/lsq.cc#L192-L208) that checks `lqEmpty() && sqEmpty()`, but no explicit drain-done output signal. Used for checkpointing and simulation state transitions. | Added `lsq_drain_done` signal to Section 3.2 (LSQ → IEW response/status table) with per-thread drain status description and C++ source reference. Added to consistency gap note (now 10 missing signals). |
| SQ `pop_front` batch behavior during squash | DS LSQ-L2, Kimi LSQ-L2 | MINOR | **Yes** — If squash walks the SQ while `pop_front` is batch-popping completed entries, the head pointer may advance underneath the squash walk. The C++ code does not explicitly snapshot the tail pointer, but the squash walk proceeds from tail to head and entries already popped are no longer in the queue. | Added "Squash + `pop_front` interaction" note to Section 2.16 documenting that squash walk bounds are determined atomically at start and concurrent `pop_front` operations do not affect the walk. |
| Per-load stall should be default for hardware | GLM High #1 | HIGH | **Yes** — The per-load stall alternative provides a clear throughput win at modest area cost. The gem5 C++ model uses global stall for implementation convenience, but hardware should prefer per-load stall. | Updated the hardware implementation note in Section 2.2 to recommend per-load stall as the **default** design, with global stall as the simplified alternative for area-constrained implementations. |
| `mdu_violation_valid` per-hop routing diagram | GLM High #2 | HIGH | **Yes** — The signal is described in text but lacks a visual routing diagram showing the LSQ→IEW→IQ→MemDepUnit path. | Added ASCII routing diagram to `mdu_violation_valid` signal description in Section 3.2. |
| CAM analysis parameterization for 64-bit addresses | GLM Medium #3 | MEDIUM | **Yes** — The CAM analysis was sized for `AddrWidth=48`. For 64-bit physical addresses (e.g., ARMv8 with LPA), the comparator count increases by 33%. The general formula `SQSize × 4 × AddrWidth` was not provided. | Added "Scaling note" to Section 2.23 with general formula and scaling examples for `SQSize=64` and `AddrWidth=64`. Added cross-reference to Section 2.24.5. |
| D-cache port arbitration SMT per-thread budgets | GLM Medium #4 | MEDIUM | **Yes** — The C++ `cachePortBusy()` at [lsq.hh:918-920](../../../../src/cpu/o3/lsq.hh#L918-L920) takes only `is_load`, not `tid`. Per-thread port accounting for fairness is not modeled in gem5. | Added "SMT port arbitration fairness" note to Section 3.6 describing the limitation and the `dcache_req_tid` signal's role in enabling per-thread tracking. |
| D-cache port arbitration priority (load vs store) | GLM Info #19, MM Medium #6 | MEDIUM | **Yes** — The C++ code processes stores first (`writebackStores()` before load execution). The spec did not document this as a priority rule. | Added "D-cache port arbitration priority" note to Section 3.6 recommending store priority as the default, with rationale. |
| Section 2.23 / Section 2.24.5 cross-reference | GLM Medium #5 | MINOR | **Yes** — The CAM-based SQ (Section 2.23) and the forwarding latency (Section 2.24.5) are related but not cross-referenced. | Added cross-reference in the scaling note added to Section 2.23, and the FORWARDING_LATENCY parameter in Section 7. |
| `WritebackDone` flag semantics clarification | GLM Low #6 | MINOR | **Yes** — `WritebackDone` is set on the LSQRequest object, distinct from the SQEntry's `_completed` flag. The batch-pop in `completeStore()` checks `_completed`, not `WritebackDone`. This distinction was not documented. | Updated `WritebackDone` flag description in Section 5.2 with source references and the distinction from `_completed`. |
| `Retry` flag reset condition | Kimi LSQ-L3 | MINOR | **Yes** — The `Retry` flag is set by `packetNotSent()` and never auto-cleared. `packetSent()` sets `Sent` but does not clear `Retry`. The flag persists as a historical marker. This was not documented. | Updated `Retry` flag description in Section 5.2 with `packetNotSent()`/`packetSent()` interaction and the historical marker semantics. |
| SMT forwarding scope explicit statement | GLM Low #7 | MINOR | **Yes** — Section 1.1 documents cross-thread ordering but Section 2.2 did not explicitly state that forwarding is per-thread only. | Added "SMT forwarding scope" paragraph to Section 2.2 stating that cross-thread forwarding is forbidden. |
| `lsq_squash_complete` handshake signal | MM Medium #4 | MEDIUM | **Yes** — The spec states "the IQ must not issue new memory instructions for the squashed thread until the squash walk completes" but no signal was defined for this handshake. Multi-cycle squash walks require it. | Added `lsq_squash_complete` signal to Section 3.2 with per-thread squash walk completion semantics. Added to consistency gap note. |
| `recvRespThrottling` is gem5 simulation artifact | Kimi LSQ-L1 | MEDIUM | **Yes** — The `recvRespThrottling` mechanism at [lsq.cc:1391-1477](../../../../src/cpu/o3/lsq.cc#L1391-L1477) is a simulation framework artifact for modeling bandwidth limitations. Hardware should not implement it. | Updated Section 8.7 to explicitly state that `recvRespThrottling` is not required in hardware, and provided concrete replacement design with response buffer depth, back-pressure signal, and parameter mapping. |
| Split access hardware design not specified | MM Medium #7 | MEDIUM | **Yes** — Section 8.4 mentioned simplification but provided no concrete hardware design for unaligned accesses. | Added "Recommended hardware design for unaligned accesses" to Section 8.4 with four-step design: detect, translate two fragments, issue two D-cache requests, merge results. |
| Response throttling hardware replacement underspecified | MM Medium #8 | MEDIUM | **Yes** — Section 8.7 mentioned replacing with a fixed-size response buffer but did not specify buffer depth or back-pressure protocol. | Added concrete hardware replacement table to Section 8.7 with recommended buffer depth (`LoadPorts × DCACHE_HIT_CYCLES`), back-pressure signal (`dcache_resp_stall`), and parameter mapping. |
| FORWARDING_LATENCY default vs recommendation mismatch | MM Low #9 | LOW | **Yes** — Design parameters table (Section 7) lists default 0 (matching gem5), but Section 2.24.5 recommends 1 for `SQSize ≥ 16`. | Updated `FORWARDING_LATENCY` description in Section 7 to include the HW recommendation inline. |
| DynInst field cross-reference to parent spec | Kimi LSQ-L4 | LOW | **Yes** — Section 6.1 says "Source: Section 3.4.11 of the parent spec" but does not explicitly state that the parent spec has the authoritative field breakdown. | Added explicit statement to Section 6.1 that the parent spec's Section 3.4.11 is the authoritative reference for the complete DynInst field breakdown. |
| `storeInFlight` cleanup on squash | GLM Info #18 | INFO | **Yes** — If a store is squashed after its packet has been sent, `storeInFlight` remains true until the D-cache response completes the store. The C++ code at [lsq_unit.cc:1207](../../../../src/cpu/o3/lsq_unit.cc#L1207) clears it in `completeStore()`. This was not documented. | Added "`storeInFlight` cleanup on squash" note to Section 2.9 documenting the cleanup path and hardware considerations for request cancellation. |
| CAM comparator count scaling for different SQ sizes | GLM Info #10 | INFO | **Yes** — The 6,144 comparator count assumes SQSize=32; for larger SQ the count scales linearly. | Addressed by the scaling note added to Section 2.23 (same change as GLM Medium #3). |

### 9.8 Fifth-Round Review Issues (Cross-Review Validation)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Missing D-Cache → LSQ response signals (`dcache_req_retry`, `dcache_resp_stall`) | DS §11.6, GLM §8.6, MM §11.4 | SIGNIFICANT | **Yes** — The C++ code has `recvReqRetry()` callback ([lsq_unit.cc:1297](../../../../src/cpu/o3/lsq_unit.cc#L1297)) for retry grants and `recvRespThrottling` ([lsq.cc:1391](../../../../src/cpu/o3/lsq.cc#L1391)) for response back-pressure. The block spec's D-Cache → LSQ response table (Section 3.3) had `dcache_resp_retry` but was missing the per-port retry grant signal and the response back-pressure signal. | Added `dcache_req_retry` and `dcache_resp_stall` signals to Section 3.3 D-Cache → LSQ response table with C++ source references and hardware semantics. |
| Missing `cacheBlocked` flag in D-Cache port status table | GLM §8.6, MM §11.4 | MEDIUM | **Yes** — The C++ code has `cacheBlocked` flag at [lsq.hh:909](../../../../src/cpu/o3/lsq.hh#L909) that gates all new requests when the D-cache NAKs. The block spec's D-Cache port status table (Section 3.6) had port counters but not the global blocked flag. | Added `cacheBlocked` signal to Section 3.6 D-Cache → LSQ port status table with flag lifecycle description (set on NAK, cleared on `recvReqRetry`). |
| Missing design parameters (`DTLB_HIT_CYCLES`, `ReqTagWidth`, `WritebackWidth`, `ResponseBufferDepth`) | GLM §8.6, Kimi §12, MM §11.4 | MEDIUM | **Yes** — The timing table in Section 4.1 references `DTLB_HIT_CYCLES` and the DTLB interface uses `ReqTagWidth`, but neither was in the design parameters table (Section 7). `WritebackWidth` and `ResponseBufferDepth` are referenced in Sections 2.17 and 8.7 respectively but were also missing from Section 7. | Added four design parameters to Section 7: `DTLB_HIT_CYCLES` (default 1), `ReqTagWidth` (default 4), `WritebackWidth` (default 1), `ResponseBufferDepth` (default `LoadPorts × DCACHE_HIT_CYCLES`). |
| Missing squash request signals in IEW → LSQ table | DS §11.6, MM §11.4 | MEDIUM | **Yes** — The C++ `squash()` call at [lsq_unit.cc:944](../../../../src/cpu/o3/lsq_unit.cc#L944) takes `squashed_seq_num` and uses the thread's LSQUnit. The block spec's IEW → LSQ table (Section 3.1) had commit signals but not the squash request signals. | Added `lsq_squash_seqnum` and `lsq_squash_thread` signals to Section 3.1 IEW → LSQ table with C++ source references and squash semantics. |
| Missing backward bus signals section and `iew_has_stores_to_wb` naming inconsistency | DS §11.6, GLM §8.6, MM §11.2.9 | SIGNIFICANT | **Yes** — The top-level spec defines backward bus signals (`bc_free_lq_entries`, `bc_free_sq_entries`, `bc_used_lsq`, `bc_dispatched_to_lq`, `bc_dispatched_to_sq`, `bc_ldstq_count`, `bc_iew_has_stores_to_wb`) that the block spec did not document. The `iew_has_stores_to_wb` signal was added to Section 3.2 in the third round but the backward bus view and naming convention were missing. | Added Section 3.9 "Backward Control Bus — Signals Produced by LSQ" with all 7 backward bus signals, their destinations, widths, and descriptions. Added naming note for `bc_iew_has_stores_to_wb` vs `iew_has_stores_to_wb` explaining the LSQ-internal vs backward-bus-qualified naming convention. |

### 9.9 Sixth-Round Review Issues (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Block diagram does not show `iew_has_stores_to_wb` per-thread routing to Commit | DS M1, GLM M1 | MEDIUM | **Yes** — The C++ code confirms `iewStage->hasStoresToWB(tid)` is called from Commit at [commit.cc:887,1133,1189](../../../../src/cpu/o3/commit.cc#L887) via a cross-stage direct pointer call. The call chain is `IEW::hasStoresToWB()` → `LSQ::hasStoresToWB()` → `LSQUnit::hasStoresToWB()` → `storesToWB` counter ([lsq_unit.hh:359](../../../../src/cpu/o3/lsq_unit.hh#L359)). The block diagram listed `iew_has_stores_to_wb` among the LSQ→IEW response signals but did not show its routing to Commit or explain the per-thread nature of the signal. | Updated the block diagram in Section 1.2 to show `iew_has_stores_to_wb` with a dashed line and annotation indicating it is routed via IEW to Commit, with per-thread `storesToWB > 0` semantics. |
| SC lifecycle not consolidated — behavior spread across Sections 2.7, 2.1.2, 3.1 | DS M2, GLM M2 | MEDIUM | **Yes** — The C++ code confirms SC stores are inserted identically to regular stores via `insertStore()` ([lsq_unit.cc:317-352](../../../../src/cpu/o3/lsq_unit.cc#L317-L352)), set `canWB = true` at execute time ([lsq_unit.cc:727-733](../../../../src/cpu/o3/lsq_unit.cc#L727-L733)), are skipped by `commitStores()` (since `canWB` is already true), and check the LL/SC reservation via `handleLockedWrite()` during writeback ([lsq_unit.cc:886-911](../../../../src/cpu/o3/lsq_unit.cc#L886-L911)). The spec documented these behaviors in separate sections (2.7, 2.1.2, 3.1) but lacked a consolidated SC lifecycle table. | Added "SC lifecycle table" to Section 2.7 comparing regular stores vs SC stores at each pipeline phase (Insert, Execute, Commit, Writeback) with C++ source references. |
| 10 LSQ→IEW signals missing from top-level spec Section 3.3.8 | DS H1, GLM H1 | HIGH | **Yes** — All 10 signals (`mdu_violation_valid`, `lsq_load_retry_valid/seqnum`, `lsq_load_block_valid/seqnum`, `lsq_load_retry_ready`, `lsq_update_next_cycle`, `iew_has_stores_to_wb`, `lsq_drain_done`, `lsq_squash_complete`) map to verified `iewStage->` calls in the C++ source. | **RESOLVED** — The top-level spec has been updated to include 9 of the 10 signals in Section 3.3.8. The signal `iew_has_stores_to_wb` is present in the top-level spec as `bc_iew_has_stores_to_wb` in the backward control bus (Section 3.2.1) rather than in the LSQ → IEW table, which is an organizational difference rather than a gap. The block spec's consistency note in Section 3.2 has been updated to reflect this. |
| 4 D-Cache interface signals missing from top-level spec Section 3.3.9 | DS H2, GLM H2 | HIGH | **Yes** — `dcache_req_byte_enable`, `dcache_req_tid`, `dcache_req_retry`, and `dcache_resp_stall` are present in the block spec's Section 3.3 but were missing from the top-level spec's Section 3.3.9. All map to verified C++ code paths. | **RESOLVED** — The top-level spec has been updated to include all 4 signals in Section 3.3.9. The block spec's "⚠ Consistency Gap" note in Section 3.3 has been updated to reflect this. |
| `lsq_execute_resp_valid` timing description incomplete in top-level spec | DS H3, GLM H3 | HIGH | **Yes** — The top-level spec previously stated only "asserted `DCACHE_HIT_CYCLES` cycles after `lsq_execute_req_valid`" which is only correct for D-cache loads. The block spec's timing classification table (Section 3.2) correctly documents 6 timing classes. | **RESOLVED** — The top-level spec's Section 3.3.8 now documents all 6 timing classes (store-to-load forwarding, D-cache load, store execute, AMO dual-response, predicated-false load, load prefetch) with a reference to the block spec's Section 3.2 for the authoritative timing classification table. |
| `mdu_violation_valid` routing diagram could be more prominent | DS M3, GLM M3 | MEDIUM | **Yes** — The signal description in Section 3.2 already includes an ASCII routing diagram and states "This is a side-channel distinct from `lsq_store_violation`". | **ALREADY_ADDRESSED** — No additional change needed; the current documentation is adequate. |
| `FORWARDING_LATENCY` default of 0 contradicts `@todo` comment | DS M4, GLM M4 | LOW | **Yes** — The gem5 source schedules forwarding at `curTick()` (0 cycles) but contains a `@todo` comment at [lsq_unit.cc:1543-1545](../../../../src/cpu/o3/lsq_unit.cc#L1543-L1545) stating "1 cycle load-store forwarding latency". The spec already documents this and recommends `FORWARDING_LATENCY = 1` for `SQSize ≥ 16`. | **ALREADY_ADDRESSED** — No additional change needed; the current documentation is adequate. |

### 9.10 Seventh-Round Review Issues (DS, GLM, Kimi Cross-Validation)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| No explicit verification test plan | Kimi LSQ-K5 | LOW | **Yes** — A verification checklist improves hardware implementation confidence by enumerating the critical functional scenarios that must be tested. The C++ code provides the ground truth for expected behavior in each scenario. | Added Section 10 "Verification Checklist" covering store-to-load forwarding, TSO serialization, snoop handling, multi-cycle squash, LL/SC, and AMO scenarios. |
| `snoop_inv_is_exclusive` signal in DS review | DS §2.5 | N/A | **Invalid** — The `snoop_inv_is_exclusive` signal proposed in the DS review's D-Cache Snoop Interface table does not exist in the C++ source code. The `checkSnoop()` function at [lsq_unit.cc:443-522](../../../../src/cpu/o3/lsq_unit.cc#L443-L522) only checks `pkt->isInvalidate()` and processes the address — there is no distinction between exclusive and non-exclusive invalidations in the LSQ. The current spec correctly omits this signal. | No change needed — the spec is correct as-is. |

### 9.11 Eighth-Round Review Issues (DS, GLM, Kimi Cross-Validation)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| SQ frees entries description incomplete (zero-size stores, data prefetch stores skip D-cache) | GLM §2.1 | MEDIUM | **Yes** — The C++ code at [lsq_unit.cc:812-870](../../../../src/cpu/o3/lsq_unit.cc#L812-L870) shows `writebackStores()` skips stores with `STORE_NO_DATA` or `CACHE_BLOCK_ZERO` flags, calling `completeStore()` without sending to D-cache. The spec said "D-cache writeback completion" only. | Updated SQ entry description in Section 1 to say "D-cache writeback completion or skip". |
| Rescheduled loads retain LQ slot | Kimi R3 | SIGNIFICANT | **Yes** — The C++ code at [lsq_unit.cc:1563-1588](../../../../src/cpu/o3/lsq_unit.cc#L1563-L1588) shows that partially-forwarded and strictly-ordered loads are rescheduled via `rescheduleMemInst()` but remain in the LQ with `effAddrValid = false` and `_valid = true`. The spec did not document this retention behavior. | Added paragraph to Section 2.1.1 explaining rescheduled load LQ slot retention with flag state. |
| Forwarding uses virtual addresses in C++ — hardware MUST use physical | DS Critical, GLM Critical, Kimi R1 | CRITICAL | **Yes** — The C++ code at [lsq_unit.cc:1429-1431](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1431) compares `effAddr` (virtual) for forwarding. Using virtual addresses in hardware would cause incorrect forwarding across different virtual pages mapping to the same physical page (homonym/synonym problem). | Added critical warning box to Forwarding Decision Matrix stating all address comparisons MUST use physical addresses, with explanation of C++ virtual address usage. |
| `memAccPredicate` ordering: `initiateAcc()` called before predicate check | Kimi R5 | MEDIUM | **Yes** — The C++ code at [lsq_unit.cc:621-623](../../../../src/cpu/o3/lsq_unit.cc#L621-L623) calls `initiateAcc()` first, then checks `readMemAccPredicate()`. If the predicate is false, the load returns early without creating an LSQRequest. The spec did not document this ordering. | Added paragraph to Section 2.3 documenting the `initiateAcc()` → `readMemAccPredicate()` ordering and its hardware implication. |
| DTLB `markDelayed()` mechanism not documented | Kimi R6 | MEDIUM | **Yes** — The C++ code at [lsq.hh:466-475](../../../../src/cpu/o3/lsq.hh#L466-L475) shows `markDelayed()` sets the `Delayed` flag when a TLB miss occurs, keeping the LSQRequest in `Translation` state. The spec documented the state but not the flag mechanism. | Added paragraph to Section 2.4 documenting `markDelayed()` mapping to hardware "translation in progress" status bit. |
| DTLB synchronous `finish()` callback vs. hardware registered output | GLM §3.4 | MEDIUM | **Yes** — In C++, `finish()` is called synchronously within the same tick for TLB hits. In hardware, the DTLB output is registered and arrives `DTLB_HIT_CYCLES` cycles later. The spec did not explicitly contrast these models. | Added paragraph to Section 2.4 explaining the C++ synchronous callback vs. hardware registered DTLB output timing. |
| `M5PanicFault` is simulation artifact, not real fault | Kimi R8 | SIGNIFICANT | **Yes** — The C++ code at [lsq_unit.cc:563-566](../../../../src/cpu/o3/lsq_unit.cc#L563-L566) and [lsq_unit.cc:590-593](../../../../src/cpu/o3/lsq_unit.cc#L590-L593) returns `M5PanicFault` from `checkViolations()` when a memory ordering violation is detected. This is a simulation-only fault that triggers a pipeline squash — it is not a real architectural fault. | Added note to Section 2.6 documenting that `GenericISA::M5PanicFault` is a simulation artifact mapping to `lsq_store_violation` signal. |
| `checkLoads = false` verification implication | GLM §7.3 | MEDIUM | **Yes** — When `LSQCheckLoads = false`, `checkViolations()` is not called for loads, disabling load-on-load violation detection. This is a verification risk that should be documented. | Added paragraph to Section 2.6 about verification planning when `checkLoads = false`. |
| Multiple simultaneous violation arbitration | Kimi R10 | MEDIUM | **Yes** — The C++ code at [lsq_unit.cc:554-556](../../../../src/cpu/o3/lsq_unit.cc#L554-L556) uses a single `memDepViolator` variable, so only one violation is captured per `checkViolations()` call. When multiple violations exist, the oldest store's violation wins because the scan walks from oldest to youngest. | Added paragraph to Section 2.6 documenting the oldest-store-wins arbitration rule. |
| SC must be at SQ head before writeback — rationale unclear | DS M2 | MEDIUM | **Yes** — The C++ code at [lsq_unit.cc:886-911](../../../../src/cpu/o3/lsq_unit.cc#L886-L911) shows SC writeback checks `handleLockedWrite()` which requires the SC to be the oldest uncompleted store. The spec stated the constraint but did not explain why. | Expanded explanation in Section 2.7 of why SC stores must be at SQ head before writeback. |
| Squash wording: "must not issue new memory instructions" should be "any instructions" | GLM §2.16 | MEDIUM | **Yes** — The squash invalidates the program counter, so the IQ must not issue ANY instructions (not just memory instructions) for the squashed thread until the squash walk completes. | Changed wording in Section 2.16 and `lsq_squash_complete` signal description from "new memory instructions" to "**any** instructions" with rationale. |
| SQ squash walk terminates (not skips) on `canWB = true` | Kimi R12 | SIGNIFICANT | **Yes** — The C++ code at [lsq_unit.cc:1029-1031](../../../../src/cpu/o3/lsq_unit.cc#L1029-L1031) uses `break` (not `continue`) when encountering `canWB = true` during the SQ squash walk, meaning the walk terminates immediately. | Added explicit statement in Section 2.16 that the walk terminates on `canWB = true`, confirmed by C++ `break`. |
| `writebackStores()` loop pipelining requirement | GLM §2.17 | MEDIUM | **Yes** — The C++ `writebackStores()` loop at [lsq_unit.cc:812-861](../../../../src/cpu/o3/lsq_unit.cc#L812-L861) iterates over all SQ entries in a single tick. In hardware, this requires a multi-cycle pipeline. | Added HW Design Note about multi-cycle writeback pipeline requirement in Section 2.17. |
| Snoop comparator width optimization (cache-line-aligned addresses) | GLM §2.10 | LOW | **Yes** — Snoop invalidations operate at cache-line granularity, so the snoop comparator only needs cache-line-aligned address bits, not the full address width. | Added note about cache-line-aligned address optimization for snoop comparators in Section 2.10. |
| AMO destination register wakeup path | Kimi R14 | MEDIUM | **Yes** — The C++ code shows AMOs produce a second `lsq_execute_resp_valid` assertion (load-like) that wakes up the destination register. The spec documented AMO dual-response but did not explicitly state the dest reg follows the load wakeup path. | Added paragraph to Section 2.8 documenting AMO dest reg follows load wakeup path. |
| UnsquashableDirectRequest should not consume D-cache ports | GLM §2.11 | MEDIUM | **Yes** — HTM commands and TLBI operations bypass the normal LQ/SQ pipeline and should use a dedicated control path, not consume load/store D-cache ports. | Added HW Design Note in Section 2.11 about not consuming load/store D-cache ports for UnsquashableDirectRequest. |
| Per-load stall area cost quantification | Kimi R15 | LOW | **Yes** — Per-load stall tracking requires 2,080 additional bits per LQ entry (stall_addr, stall_size, stall_mask, stall_flags), a ~48% increase over the baseline LQ SRAM. | Added quantified area cost to Section 2.2 per-load stall discussion. |
| Mutually exclusive `is_atomic` + `is_store_cond` error handling | Kimi R16 | LOW | **Yes** — An instruction cannot be both an atomic and a store conditional. The C++ code has separate paths for each. If both signals are asserted simultaneously, it indicates a bug in Decode/Rename. | Added fatal error note to `lsq_insert_is_atomic` signal description in Section 3.1. |
| DTLB tag encoding recommendation | GLM §3.4 | LOW | **Yes** — The DTLB request tag must uniquely identify the LQ/SQ entry awaiting translation. Using the LQ/SQ index as the tag value provides a natural, unique encoding. | Added recommended encoding to `dtlb_req_tag` signal description in Section 3.4. |
| Balanced port arbitration alternative | GLM §3.6 | LOW | **Yes** — A strict store-priority policy may starve loads under high store pressure. An alternative is store priority only when a store is actively waiting. | Added balanced port arbitration alternative note to Section 3.6. |
| Forwarded load latency must include `DTLB_HIT_CYCLES` | Kimi R2, GLM §4 | SIGNIFICANT | **Yes** — The physical address must be available before the SQ forwarding scan begins. The DTLB translation takes `DTLB_HIT_CYCLES` cycles, so the total forwarded load latency is `DTLB_HIT_CYCLES + FORWARDING_LATENCY`, not just `FORWARDING_LATENCY`. | Updated timing classification table (Section 3.2), timing summary table (Section 4.1), and load latency table (Section 4.2) to include `DTLB_HIT_CYCLES` in forwarded load latency. |
| Predicated-false load pipeline table missing | Kimi R5 | MEDIUM | **Yes** — Predicated-false loads complete in 0 cycles without D-cache access, but the spec lacked a cycle-by-cycle pipeline table for this path. | Added predicated-false load pipeline table to Section 4.2. |
| `FORWARDING_LATENCY` default should be 1, not 0 | Kimi R18 | MEDIUM | **Yes** — The gem5 default of 0 matches C++ `curTick()` scheduling but is unlikely to close timing for realistic SQ sizes. The spec recommended 1 for `SQSize ≥ 16` but kept the default at 0. | Changed `FORWARDING_LATENCY` default from 0 to 1 in Section 7 design parameters table, with rationale. |
| `FlagsWidth = 10` insufficient for `ATOMIC_RETURN_OP`/`ATOMIC_NO_RETURN_OP` | Kimi R19 | SIGNIFICANT | **Yes** — The C++ `Request::Flags` has `ATOMIC_RETURN_OP = 0x40000000` (bit 30) and `ATOMIC_NO_RETURN_OP = 0x80000000` (bit 31) that must be sent to the D-cache for AMO operations. The spec's `FlagsWidth = 10` did not include these flags. | Extended `FlagsWidth` from 10 to 12, added `ATOMIC_RETURN_OP` (bit 10) and `ATOMIC_NO_RETURN_OP` (bit 11) with compact encoding note explaining the mapping from C++ bit positions 30-31. |
| Split access D-cache port accounting | Kimi R20 | MEDIUM | **Yes** — The C++ `SplitDataRequest::sendPacketToCache()` at [lsq.cc:1310-1317](../../../../src/cpu/o3/lsq.cc#L1310-L1317) sends multiple packets sequentially, consuming one D-cache port per fragment. A single split access may consume 2 ports in the same cycle. | Added "Split access D-cache port accounting" note to Section 3.6 with recommendation for port arbitration budget. |
| Translation→Discarded transition on squash missing from state machine | Kimi R17 | MEDIUM | **Yes** — The C++ code at [lsq.cc:852](../../../../src/cpu/o3/lsq.cc#L852) shows `finish()` checking `_inst->isSquashed()` and calling `squashTranslation()`. The LSQRequest becomes self-owned when the LSQ entry is freed during squash while translation is in progress. The state machine diagram did not show this path. | Added squash-during-Translation path to the LSQRequest state machine diagram and detailed explanation paragraph with C++ source references. |

---

## 10. Verification Checklist

This section provides a brief verification checklist for hardware implementers
to validate the LSQ block against the critical functional scenarios documented
in this spec. Each test case references the spec section and C++ source that
defines the expected behavior.

### 10.1 Store-to-Load Forwarding

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| FWD-1 | Normal store fully covers load's address range | Full forwarding: `lsq_forwarding_valid = 1`, data from SQ `_data[]` | §2.2 point 9 | [lsq_unit.cc:1474-1490](../../../../src/cpu/o3/lsq_unit.cc#L1474-L1490) |
| FWD-2 | Store partially overlaps load's address range | Stall + replay: `stalled = true`, `rescheduleMemInst()` | §2.2 point 9 | [lsq_unit.cc:1563-1588](../../../../src/cpu/o3/lsq_unit.cc#L1563-L1588) |
| FWD-3 | No overlapping store in SQ | D-cache access: `dcache_req_valid = 1` | §2.2 point 9 | [lsq_unit.cc:1593-1628](../../../../src/cpu/o3/lsq_unit.cc#L1593-L1628) |
| FWD-4 | Atomic store overlaps load | Stall + replay (no valid data in `_data[]`) | §2.2 point 9 | [lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445), [lsq_unit.cc:1467-1469](../../../../src/cpu/o3/lsq_unit.cc#L1467-L1469) |
| FWD-5 | LLSC load overlaps any store | Stall + replay (LLSC never accepts forwarded data) | §2.2 point 9 | [lsq_unit.cc:1447](../../../../src/cpu/o3/lsq_unit.cc#L1447) |
| FWD-6 | Masked store fully covers load | Stall + replay (downgraded from full) | §2.2 point 9 | [lsq_unit.cc:1450-1452](../../../../src/cpu/o3/lsq_unit.cc#L1450-L1452) |
| FWD-7 | `STORE_NO_DATA`/`isAllZeros` store fully covers load | Zero-fill forward | §2.2 point 9 | [lsq_unit.cc:1484-1486](../../../../src/cpu/o3/lsq_unit.cc#L1484-L1486) |
| FWD-8 | `CACHE_BLOCK_ZERO` store overlaps load | Prohibit forwarding; stall until writeback completes | §2.2 point 9, §8.12 | [lsq_unit.cc:1653](../../../../src/cpu/o3/lsq_unit.cc#L1653) |
| FWD-9 | Multiple overlapping stores; youngest has full coverage | Youngest store wins; single-store forwarding | §2.2 point 7, point 8 | [lsq_unit.cc:1409-1416](../../../../src/cpu/o3/lsq_unit.cc#L1409-L1416) |
| FWD-10 | Physical address forwarding vs. virtual address | Hardware MUST use physical addresses for comparison | §2.2 point 2, §8.10 | [lsq_unit.cc:1429-1431](../../../../src/cpu/o3/lsq_unit.cc#L1429-L1431) |

### 10.2 TSO Store Serialization

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| TSO-1 | Store packet sent to D-cache | `storeInFlight = true`; no new store can be sent | §2.9 | [lsq_unit.cc:1093](../../../../src/cpu/o3/lsq_unit.cc#L1093) |
| TSO-2 | Store response received from D-cache | `storeInFlight = false`; next store eligible | §2.9 | [lsq_unit.cc:1207](../../../../src/cpu/o3/lsq_unit.cc#L1207) |
| TSO-3 | Store squashed after packet sent | `storeInFlight` remains true until response completes | §2.9 | [lsq_unit.cc:1207](../../../../src/cpu/o3/lsq_unit.cc#L1207) |
| TSO-4 | Relaxed memory model (`needsTSO = false`) | Multiple stores in flight up to `cacheStorePorts` | §2.9 | [lsq_unit.cc:823](../../../../src/cpu/o3/lsq_unit.cc#L823) |
| TSO-5 | Cache maintenance store under TSO | Blocks all subsequent stores for full D-cache round-trip | §2.11 | [lsq_unit.cc:812-870](../../../../src/cpu/o3/lsq_unit.cc#L812-L870) |

### 10.3 Snoop Handling

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| SNP-1 | Snoop invalidation under TSO | All loads from matching load onward are marked `ReExec` | §2.10 | [lsq_unit.cc:490-494](../../../../src/cpu/o3/lsq_unit.cc#L490-L494) |
| SNP-2 | Snoop invalidation under relaxed model | Only matching load + loads with `possibleLoadViolation` are marked `ReExec` | §2.10 | [lsq_unit.cc:496](../../../../src/cpu/o3/lsq_unit.cc#L496) |
| SNP-3 | Snoop embedded in D-cache response (`snoop_inv_is_resp = 1`) | `completeDataAccess()` called before `checkSnoop()` to prevent `ReExec` overwrite | §2.10, §8.11 | [lsq.cc:460-467](../../../../src/cpu/o3/lsq.cc#L460-L467) |
| SNP-4 | LL/SC reservation cleared by snoop | `handleLockedSnoop()` clears reservation on matching address | §2.7, §3.7 | [lsq_unit.cc:454](../../../../src/cpu/o3/lsq_unit.cc#L454), [lsq_unit.cc:473](../../../../src/cpu/o3/lsq_unit.cc#L473) |

### 10.4 Multi-Cycle Squash

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| SQS-1 | LQ squash walk | Entries with `seqNum > squashed_num` invalidated from tail to head | §2.16 | [lsq_unit.cc:950-983](../../../../src/cpu/o3/lsq_unit.cc#L950-L983) |
| SQS-2 | SQ squash walk stops at `canWB = true` | Committed stores survive squash | §2.16 | [lsq_unit.cc:1029-1031](../../../../src/cpu/o3/lsq_unit.cc#L1029-L1031) |
| SQS-3 | Stalling load squashed | `stalled` flag cleared, stall tracking reset | §2.16 | [lsq_unit.cc:957-961](../../../../src/cpu/o3/lsq_unit.cc#L957-L961) |
| SQS-4 | `memDepViolator` younger than squash point | `memDepViolator` cleared | §2.16 | [lsq_unit.cc:1022-1024](../../../../src/cpu/o3/lsq_unit.cc#L1022-L1024) |
| SQS-5 | Multi-cycle squash handshake | `lsq_squash_complete` asserted when walk finishes; IQ must wait | §3.2 | HW-only (gem5 squash is synchronous) |

### 10.5 LL/SC Protocol

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| LLSC-1 | LL execution | Reservation set at load's physical address | §2.7, §3.7 | [lsq_unit.cc:1387-1389](../../../../src/cpu/o3/lsq_unit.cc#L1387-L1389) |
| LLSC-2 | SC writeback with valid reservation | SC proceeds to D-cache | §2.7, §3.7 | [lsq_unit.cc:891-892](../../../../src/cpu/o3/lsq_unit.cc#L891-L892) |
| LLSC-3 | SC writeback with invalid reservation | SC fails; `completeStore()` called immediately; `WritebackEvent` at `curTick() + 1` | §2.7, §3.7 | [lsq_unit.cc:896-911](../../../../src/cpu/o3/lsq_unit.cc#L896-L911) |
| LLSC-4 | Snoop clears LL reservation | `handleLockedSnoop()` called for all CPU contexts | §2.7, §3.7 | [lsq_unit.cc:450-456](../../../../src/cpu/o3/lsq_unit.cc#L450-L456) |

### 10.6 AMO Handling

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| AMO-1 | AMO execute | `canWB = true` set immediately; `storesToWB` incremented | §2.8 | [lsq_unit.cc:727-733](../../../../src/cpu/o3/lsq_unit.cc#L727-L733) |
| AMO-2 | AMO data write | `memcpy` skipped; no data in `_data[]` | §2.8 | [lsq_unit.cc:1655](../../../../src/cpu/o3/lsq_unit.cc#L1655) |
| AMO-3 | AMO forwarding | Prohibited; load stalled if overlapping | §2.8 | [lsq_unit.cc:1445](../../../../src/cpu/o3/lsq_unit.cc#L1445) |
| AMO-4 | AMO dual response | First: combinational `resp_is_load=0`; second: async `resp_is_load=1` with old value | §3.2 | [lsq_unit.cc:166](../../../../src/cpu/o3/lsq_unit.cc#L166) |
| AMO-5 | AMO under TSO | Serialized with regular stores via `storeInFlight` | §2.8 | [lsq_unit.cc:1093](../../../../src/cpu/o3/lsq_unit.cc#L1093) |

### 10.7 Memory Ordering Violations

| Test ID | Scenario | Expected Behavior | Spec Ref | C++ Ref |
|---------|----------|-------------------|----------|---------|
| VIO-1 | Store executes, younger load overlaps | `memDepViolator` set to oldest overlapping load; `lsq_store_violation` asserted | §2.6 | [lsq_unit.cc:526-599](../../../../src/cpu/o3/lsq_unit.cc#L526-L599) |
| VIO-2 | Load executes, younger load has `hitExternalSnoop` | Violation detected; `memDepViolator` set | §2.6 | [lsq_unit.cc:549-567](../../../../src/cpu/o3/lsq_unit.cc#L549-L567) |
| VIO-3 | `checkLoads = false` | `checkViolations()` not called for loads; snoop-driven re-execution still active | §2.6 | [lsq_unit.cc:669](../../../../src/cpu/o3/lsq_unit.cc#L669) |
| VIO-4 | Violation-to-squash latency | 2 cycles: detection in cycle N, squash processed in cycle N+1 | §2.6 | [iew.cc:1334-1337](../../../../src/cpu/o3/iew.cc#L1334-L1337) |
