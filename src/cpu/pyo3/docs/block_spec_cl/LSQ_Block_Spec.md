# LSQ — Load/Store Queue Block Specification (CL Model)

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) — LSQ is a datapath sibling of IEW (ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **External collaborators:** D-Cache, DTLB (memory subsystem), Commit (Control), IEW Control (squash/drain/retry), IQ/MemDepUnit (StoreSet training), WriteBack (Phase C result routing + in-flight tracking)
> **ADRs:** [0007-iew-control-datapath-split.md](../changes/o3_execute/adr/0007-iew-control-datapath-split.md) — LSQ relocated as IEW datapath sibling (not a child)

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
| `violation_ack` | `(tid)` | always | `pending_violation_ack[tid]` | `@update_ff` clears `state_violation_valid[tid]`, `state_violator_store_seq[tid]`, `state_violator_load_seq[tid]` (and the PC fields in §2.3). Sticky+ack handshake — see ADR 0003. |

> **`violation_ack`** is an IEW Control→LSQ **control** input (not a dispatch insert); it is listed here per the resolution in ADR 0003 / `0001-o3-execute-review-resolutions.md` §7 [C6]. It acknowledges receipt of the sticky `violation` output (§1.4) and clears the held violator payload.

Dispatch-allocated fields captured per entry (Section 2.1). `is_atomic`/`is_sc` are stored on the SQ entry and cause `canWB` to be set at execute time rather than commit time (Section 3.3).

### 1.2 IQ Issue → LSQ: `execute_load` / `execute_store` (CalleeIfcCL)

Called by the IQ when a memory instruction is issued (all register + MemDepUnit dependencies resolved). For LSU instructions the effective address is computed in Phase B by the FU and is passed in; the LSQ performs DTLB translation (Phase B2) and the D-Cache/forwarding access.

| Method | Args | `rdy()` | Buffered to | Action site |
|--------|------|---------|-------------|-------------|
| `execute_load` | `(inst, tid, lq_idx, eff_vaddr, size, flags)` | entry FSM == `Idle` && `!stalled[lq_idx]` && **any** `pending_exec_load[p] is None` | `pending_exec_load[LoadPorts]` (per-port slot) | `@update_once`: DTLB req → (on paddr) SQ CAM forward → D-Cache req or forward hit |
| `execute_store` | `(inst, tid, sq_idx, eff_vaddr, size, store_data, flags)` | entry FSM == `Idle` && **any** `pending_exec_store[p] is None` | `pending_exec_store[StorePorts]` (per-port slot) | `@update_once`: DTLB req → (on paddr) write `state_sq_data`/`state_sq_eff_addr` at edge; run violation scan; AMO/SC set `canWB` |

`lq_idx`/`sq_idx` are the dispatch-allocated entry indices (echoed back from the DynInst). `eff_vaddr` is the Phase-B effective (virtual) address. The LSQ does **not** compute the EA.

> **Multi-issue buffering (Issue 14):** `pending_exec_load`/`pending_exec_store` are **per-port arrays** indexed `[0..LoadPorts-1]` / `[0..StorePorts-1]` (not single-entry scalars), so the IQ may issue up to `LoadPorts`/`StorePorts` memory ops per cycle. The IQ routes each issue to the first free port slot; `rdy()` deasserts for the cycle after the first accept on each slot (the slot is occupied until consumed by `@update_once` then `@update_ff`). `up_once_load`/`up_once_store` iterate over all non-None slots and process them in parallel, subject to DTLB port count (a separate parameter). This matches the `LoadPorts=2`/`StorePorts=2` defaults (§7); for `Ports==1` the arrays degenerate to scalars.

### 1.3 IEW Control / Commit → LSQ: `commit_loads` / `commit_stores` / `ic_squash` / `ic_drain` (CalleeIfcCL)

> **Source split (ADR 0007):** `commit_loads`/`commit_stores` are called by Commit; `ic_squash`/`ic_drain` are broadcast by IEW Control (the control-plane sibling). All are `CalleeIfcCL` methods that buffer into `pending_*` and commit at `@update_ff`.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `commit_loads` | `(tid, youngest_seqnum)` | always | `pending_commit_load[tid]` | `@update_ff`: pop LQ head entries with `seqNum ≤ youngest_seqnum` (frees LQ entries) |
| `commit_stores` | `(tid, youngest_seqnum)` | always | `pending_commit_store[tid]` | `@update_ff`: walk SQ forward, set `state_sq_canWB = 1` for entries with `seqNum ≤ youngest_seqnum`; increment `state_storesToWB` |
| `ic_squash` | `(tid, squashed_seqnum)` | always | `pending_squash[tid]` | `@update_ff`: walk LQ tail→head invalidating entries with `seqNum > squashed_seqnum`; walk SQ tail→head invalidating uncommitted (`canWB==0`) entries, **stop** at first `canWB==1` (committed stores survive). Walks `SquashWidth` entries/cycle. (Renamed from `squash` per ADR 0007; source is IEW Control.) |
| `ic_drain` | `(tid)` | always | `pending_drain[tid]` | `@update_ff`: sets `state_draining[tid]=1`; `@update_once` stops issuing new D-Cache/DTLB requests for `tid`; `drain_done[tid]` (§1.4) asserts when LQ+SQ empty and no in-flight requests. (From IEW Control per ADR 0007.) |

### 1.4 LSQ → WriteBack / IEW Control: `execute_resp` / `violation` / `retry` (CallerIfcCL)

> **Routing split (ADR 0007):** `execute_resp` and `ro_inst_executed` are routed to **WriteBack** (the Phase-C completion sink); `violation`, `load_retry`/`load_block`, `cache_unblocked`, and `squash_complete` are routed to **IEW Control** (the control-plane sibling). `violation_ack` (§1.1) and `ic_squash`/`ic_drain` (§1.3) flow in the reverse direction from IEW Control.

| Method (CallerIfcCL) | Args | Consumer | When asserted (Layer 4 `@update_once`) |
|----------------------|------|----------|------------------------------------------|
| `execute_resp` | `(seqnum, tid, is_load, fault, result, forwarding_valid)` | WriteBack | Load: on forward hit (combinational, `FORWARDING_LATENCY` cycles after `execute_load`) **or** on D-Cache response (async). Store: combinational same-cycle as `execute_store` (address+data captured). AMO: combinational at execute **and** a second async response carrying the old value. Signal-level interface: `lsq_execute_resp_valid`, `lsq_execute_resp_result`, `lsq_execute_resp_fault`, `lsq_execute_resp_seqnum` (SeqNumWidth — needed by WriteBack to CAM its in-flight table per ADR 0007/0009). |
| `ro_inst_executed` | `(seqnum, tid)` | WriteBack | Load/store execute completes — signals WriteBack's in-flight tracking state machine (issued/executed/completed per ADR 0007). |
| `violation` | `(tid, violator_seqnum, violator_pc, load_seqnum, load_pc)` | IEW Control | Same-cycle as store execute when the violation CAM finds a younger overlapping load. **Sticky+ack** (ADR 0003): the signal and its full payload are held asserted from cycle N (detection) until `violation_ack(tid)` is received (§1.1). IEW Control may assert `violation_ack` any cycle after consuming the payload. Payload carries **both seqnum + PC**: `violator_seqnum` (squash boundary), `violator_pc` (SSIT training), `load_seqnum` (alternative squash target), `load_pc` (LFST training) — resolution [D2]. Oldest-store-wins arbitration when multiple stores detect violations the same cycle; a second violation on the same thread before `violation_ack` is dropped (not queued). Also drives StoreSet training via IQ→MemDepUnit. |
| `load_retry` | `(seqnum, tid)` | IEW Control | D-Cache NAK, cache not blocked — instructs IQ to re-issue next cycle. |
| `load_block` | `(seqnum, tid)` | IEW Control | D-Cache NAK, cache blocked — IQ holds on blocked list until `cache_unblocked`. |
| `cache_unblocked` | `()` | IEW Control | One-cycle pulse when D-Cache transitions blocked→unblocked. |
| `squash_complete` | `(tid)` | IEW Control | One-cycle pulse when the multi-cycle squash walk finishes (IQ may resume issue). |

Status outputs (combinational reads of `state_*`, exposed as OutPorts/queries):

| Signal | Width | Description |
|--------|-------|-------------|
| `free_lq_entries[tid]` | log2(LQSize+1) | Available LQ entries (backpressure to dispatch) |
| `free_sq_entries[tid]` | log2(SQSize+1) | Available SQ entries |
| `has_stores_to_wb[tid]` | 1 | `state_storesToWB[tid] > 0` (dedicated IEW→Commit wire for commit drain checks) |
| `ldstq_count[tid]` | log2(LQSize+SQSize+1) | Total LSQ occupancy (LQ + SQ) for the Fetch SMT `LSQCount` policy. Routed via the backward bus as `bc_ldstq_count[MaxThreads]` (Issue 13; see IEW §1.6). |
| `drain_done[tid]` | 1 | LQ and SQ empty and no in-flight D-Cache/DTLB requests for `tid` |
| `update_next_cycle` | 1 | SQ head popped this cycle; IEW must refresh LSQ state next cycle |

> **Barrier-LSQ interaction (Issue 12):** `has_stores_to_wb[tid]` is the **commit gate** for barriers/serializing instructions — Commit holds a barrier at the ROB head until `has_stores_to_wb[tid]==0` (all prior stores drained to the D-Cache). Release/SC stores additionally enforce SQ-head position before their packet may send (consolidated in §3.5 `up_once_writeback_stores`: `(se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid] → break`). Together these give release-store ordering: a release cannot leave the LSQ until it is the SQ head and all older stores have completed.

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

### 1.8 Out of Scope for the CL Baseline Model

The following gem5 features are explicitly **out of scope** for the RISC-V baseline CL model. They must be re-introduced if/when the target ISA or memory model requires them.

| Feature | gem5 reference | Status | Re-introduction trigger |
|---------|----------------|--------|-------------------------|
| Hardware Transactional Memory (HTM) | `htmStarts`/`htmStops`/`lastRetiredHtmUid` (`lsq_unit.cc:1062-1066, 1500-1510, 1604-1609`); transactional packet marking; HTM abort; `UnsquashableDirectRequest` | **Out of scope** (Issue 17) — RISC-V baseline has no HTM | ISA with HTM (x86 RTM, ARM TME) |
| Local access / memory-mapped IPR | `isLocalAccess()` D-Cache bypass (`lsq_unit.cc:915-927`); `localAccessor` callback | **Out of scope** (Issue 18) — gem5-specific (`M5Ops`/MMIO side-effect loads) | ISA with `M5Ops` or MMIO-side-effect loads |
| Split / unaligned accesses | `SplitDataRequest`, `PartialFault` (`lsq_unit.cc:1379`); ADR 0005 | **In scope** (Issue 5) — full two-fragment split modeled (§2.1/§2.2 `split` field, §3.3/§3.4) | — |
| TLBI / stale translation | `hasStaleTranslation` (gem5 §2.13); ADR 0005 | **In scope** (Issue 6) — `hasStale_translation` field + `TLBI_EXT_SYNC_COMP` (§3.3) | — |

> Note: the `local-access` writeback skip is one of the five sites that advance `state_storeWBIt` in gem5 (`:925`); since local access is out of scope here, that particular advancement site is also out of scope. The remaining four sites (`storePostSend`, SC failure, zero-size, data-prefetch) are modeled (§3.5).

---

## 2. Internal Data Structures

LQ and SQ are **per-thread circular SRAM buffers** with head/tail/count registers. All `state_*` variables are mutated **only** in `@update_ff` (Layer 5); `@update_once` and CalleeIfcCL methods read them combinationally but never write them. Queue sizes are powers of two so wraparound uses bit-AND (no modulo divider).

> **Notation convention (Issue 15):** `@update_once` blocks write **only** `next_*` shadow variables (e.g. `next_lq_fsm`, `next_sq_canWB`, `next_storesToWB`); `@update_ff` copies every `next_*` into the corresponding `state_*` at the clock edge and clears the shadow. Reads inside `@update_once`/CalleeIfcCL use `state_*` (committed values). The legacy `state_* = ...  # staged` hint form is deprecated.

### 2.1 Per-Thread LQ Entry (`state_lq[LQSize]`)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied (distinguishes rescheduled/stalled loads from free slots) |
| `seqnum` | SeqNumWidth (≥48) | Instruction sequence number |
| `inst` | DynInstPtr | Owning instruction (scoreboard/ROB linkage) |
| `eff_vaddr` | AddrWidth | Phase-B effective virtual address |
| `phys_addr` | AddrWidth | Translated physical address (set by DTLB resp at edge) |
| `eff_addr_valid` | 1 | `phys_addr` is valid (translation complete). See transition table below. |
| `size` | SizeWidth | Access size in bytes |
| `flags` | FlagsWidth | LLSC/strictly-ordered/release/masked/... |
| `fsm` | 3 | Per-entry FSM state (Section 6) |
| `stalled` | 1 | Partial-forwarding stall flag (per-load HW-preferred design) |
| `stalling_store_seq` | SeqNumWidth | Store seqNum this load is waiting on (for wakeup) |
| `pending_resp` | 1 | D-Cache response buffered, awaiting edge commit |
| `resp_data` | DataWidth | Buffered D-Cache/forwarded load data |
| `possible_load_violation` | 1 | Snoop-tracking bit for load-on-load ordering |
| `has_stale_translation` | 1 | TLBI invalidated this entry's translation; re-translate before re-issue (Issue 6, gem5 §2.13). |
| `sqIt` | SQIdxW | Iterator into sibling SQ — youngest store at load dispatch (`= state_sq_tail[tid]` at insert). Stored on the DynInst in gem5; may be an auxiliary per-entry field in CL. |
| `split` | SplitState | Two-fragment split/unaligned tracking (ADR 0005): `{frag0_valid, frag1_valid, frag0_fault, frag1_fault, frag0_paddr, frag1_paddr}`. Load completes only when both fragments return. |

**`eff_addr_valid` transition table (Issue 9; mirrors gem5 §2.2.1):**

| Transition | Trigger | C++ reference |
|------------|---------|---------------|
| `0 → 1` | Translation completes (`dtlb_resp` committed in `@update_ff`) | `lsq.cc:813` |
| `1 → 0` | Strictly-ordered reschedule (load not at commit head) | `lsq_unit.cc:1361` |
| `1 → 0` | Partial-forwarding stall + replay | `lsq_unit.cc:1576` |
| Initial | `0` on insert | §3.1 |

Downstream consumers (forwarding CAM §2.4, violation CAM §2.5, snoop scan §1.7) skip entries with `eff_addr_valid=0`; this is the reschedule signal, so it **must** be cleared on partial-forwarding/strictly-ordered reschedule (§3.3, §3.10).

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
| `has_stale_translation` | 1 | TLBI invalidated this entry's translation (Issue 6). |
| `lqIt` | LQIdxW | Iterator into sibling LQ — youngest load at store dispatch (`= state_lq_tail[tid]` at insert). Stored on the DynInst in gem5. |
| `split` | SplitState | Two-fragment split/unaligned tracking (ADR 0005); each fragment translated separately, partial-fault reported with the faulting fragment's info. |
| `fsm` | 2 | Per-entry FSM state (Section 6) |

> **CAM flag decode:** `is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`, `is_data_prefetch`, `is_llsc` are combinational decodes of the entry's `flags` field (per-entry 1-bit signals read by the forwarding CAM §2.4 and the writeback path §3.5). `cache_maintenance` writeback consumes a store port and sets `storeInFlight` under TSO (§3.5; gem5 §2.11).

### 2.3 Per-Thread Queue Pointers and Counters (Layer 5 state)

| Variable | Width | Description |
|----------|-------|-------------|
| `state_lq_head[tid]` / `state_lq_tail[tid]` | LQIdxW | LQ head (commit pops) / tail (dispatch writes) |
| `state_lq_count[tid]` | log2(LQSize+1) | Occupied LQ entries |
| `state_sq_head[tid]` / `state_sq_tail[tid]` | SQIdxW | SQ head (writeback completion pops) / tail (dispatch writes) |
| `state_sq_count[tid]` | log2(SQSize+1) | Occupied SQ entries |
| `state_storeWBIt[tid]` | SQIdxW | Store writeback iterator — next store to send to D-Cache. **Invariant (Blocker fix, Issue 1):** advanced **only** by the writeback path — `storePostSend` (C++ `:1096`), SC-failure fast-complete (`:908`), zero-size skip (`:838`), data-prefetch skip (`:843`), local-access skip (`:925`). It is **never** advanced by `commit_stores` (§3.5), which sets `canWB` via a separate head→tail walk. Initialized to `state_sq_head` (`:233`); wraps to `state_sq_tail` (== head, "not dereferenceable") when the SQ empties (`:910`). |
| `state_storesToWB[tid]` | log2(SQSize+1) | Count of `canWB==1` stores not yet written back |
| `state_storeInFlight[tid]` | 1 | TSO: a store packet is in flight to D-Cache (gates next store send) |
| `state_isStoreBlocked[tid]` | 1 | Store port NAK'd; retry on `dcache_req_retry` (§3.5 blocked-store retry path) |
| `state_cacheBlocked` | 1 | D-Cache globally blocked (mirrors external signal) |
| `state_violation_valid[tid]` | 1 | Sticky memory-ordering violation flag (ADR 0003). Set in `@update_once` (staged via `next_*`); cleared by `violation_ack` in `@update_ff`. |
| `state_violator_store_seq[tid]` / `state_violator_load_seq[tid]` | SeqNumWidth | Violator store / victim load seqNum (held stable while `state_violation_valid=1`) |
| `state_violator_store_pc[tid]` / `state_violator_load_pc[tid]` | PCWidth | Violator store PC (SSIT training) / victim load PC (LFST training) — resolution [D2] |
| `state_ignored_responses[tid]` | log2(LQSize+1) (or wider) | Stat counter for D-Cache responses discarded because the LQ entry was squashed/freed (C++ `stats.ignoredResponses` at `:1107`; Issue 8). |

### 2.4 SQ Forwarding CAM (combinational read of `state_sq`)

The forwarding search is a **content-addressable** read of the SQ between the load's `sqIt` position and `state_storeWBIt`, performed in `@update_once`. No separate state array is required — the CAM reads `state_sq[*].phys_addr`, `.size`, `.eff_addr_valid`, `.data`, `.is_atomic`, `.is_sc`, `.is_all_zeros` combinationally.

| CAM attribute | Value |
|---------------|-------|
| Search key | Load physical address range `[req_s, req_e)` where `req_s = phys_addr`, `req_e = phys_addr + size` |
| Search range | From `load.sqIt` (youngest) backward to `storeWBIt` (oldest eligible) |
| Comparators per entry | 4 × AddrWidth-bit (`req_s≥st_s`, `req_e≤st_e`, `req_s<st_e`, `req_e>st_s`) + 2 AddrWidth adders for `req_e`, `st_e` |
| Priority | Youngest matching store with **full** coverage wins; scan terminates on first full match |
| Result mux | `state_sq[match].data` with byte-select by `req_s − st_s` |

> **V-12 — CAM associativity (optional clarification):** The forwarding CAM is fully-associative for the default `LQSize`/`SQSize` ≤ 64 entries. For large queue sizes (>64 entries), a **set-associative** CAM (e.g. 2-way or 4-way indexed by cache-block-aligned address bits) may be used to bound comparator count; this trades a small miss-rate increase (set-conflict forwarding miss → falls through to D-Cache) for area. The violation CAM (§2.5) remains fully-associative regardless of queue size (correctness-critical).

### 2.5 Violation CAM (combinational read of `state_lq` / `state_sq`)

When a store executes, a combinational scan of younger LQ entries (`store.lqIt` → LQ tail) checks for address overlap. When a load executes (gated by `LSQCheckLoads`), younger LQ entries are scanned for snoop-tracked overlaps. Both scans read committed `state_*` in `@update_once`.

### 2.6 Pending Buffers (Layer 1 / Layer 4 staging)

Fixed-size arrays indexed by `tid` or by entry tag; written by CalleeIfcCL methods or `@update_once`, consumed and cleared by the last consumer (`@update_ff` for state mutations, `@update_once` for forwarded calls).

| Buffer | Writer | Consumer/clearer | Purpose |
|--------|--------|------------------|---------|
| `pending_ins_load[tid]` / `pending_ins_store[tid]` | `insert_load`/`insert_store` | `@update_ff` | Dispatch insert |
| `pending_exec_load[LoadPorts]` / `pending_exec_store[StorePorts]` | `execute_load`/`execute_store` (port-arb) | `@update_once` then `@update_ff` | Issue request — **per-port** arrays (Issue 14), one slot per D-Cache port |
| `pending_commit_load[tid]` / `pending_commit_store[tid]` | `commit_loads`/`commit_stores` | `@update_ff` | Commit |
| `pending_squash[tid]` | `squash` | `@update_ff` (multi-cycle walk) | Squash |
| `pending_violation_ack[tid]` | `violation_ack` CalleeIfcCL (§1.1) | `@update_ff` | Clears sticky violation state (ADR 0003) |
| `pending_dtlb_resp[tag]` | `dtlb_resp` CalleeIfcCL | `@update_ff` | Translation result → `state_*_phys_addr` |
| `pending_dcache_resp` (FIFO depth `ResponseBufferDepth`) | `dcache_resp` CalleeIfcCL | `@update_ff` (→ `pending_resp_lookup`) | D-Cache response buffer — **multi-entry Result Queue / zombie-discard buffer** (Issue 8); `dcache_resp_stall` asserts when full |
| `pending_dcache_retry` / `pending_load_retry` / `pending_load_block` | `dcache_resp` → `@update_ff` → `@update_once` | `@update_once` | Retry-vs-block classification pipeline (Issue 2) |
| `pending_resp_lookup` | `@update_ff` (from `pending_dcache_resp`) | `@update_once` | Staged response arrivals awaiting LQ CAM lookup + `execute_resp` issue (Issue 2) |
| `pending_store_complete` | `@update_ff` (from store-completion resp) | `@update_ff` (`up_ff_store_complete`) | Store completion → SQ head batch-pop |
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
        next_lq_fsm[lq_idx] = Complete                  # staged via next_*, committed @update_ff
        pending_exec_load = None
        return

    # Stage A: translation not yet done → issue DTLB req and stop (response is async)
    if not state_lq[lq_idx].eff_addr_valid:
        tag = lq_idx                         # unique tag for loads
        dtlb_req(vaddr, tid, is_load=1, tag=tag)   # CallerIfcCL
        next_lq_fsm[lq_idx] = Translating
        pending_exec_load = None
        return

    # Stage B: physical address known — SQ CAM forward search (combinational).
    # Iterate sqi from load.sqIt backward (& (SQSize-1) wrap) until reaching
    # state_storeWBIt (exclusive) or wrapping full-circle — concrete form of
    # `sq_range_youngest_to_oldest(lq_idx)` (Issue 15).
    paddr = state_lq[lq_idx].phys_addr
    req_s, req_e = paddr, paddr + size
    match = None
    sqi = state_lq[lq_idx].sqIt
    for _ in range(SQSize):                              # bounded scan; youngest first
        if sqi == state_storeWBIt: break                 # reached oldest eligible (exclusive)
        se = state_sq[sqi]
        if se.valid and se.eff_addr_valid:
            if not (se.size == 0 or se.strictly_ordered or se.cache_maintenance):
                st_s, st_e = se.phys_addr, se.phys_addr + se.size
                full = (req_s >= st_s) and (req_e <= st_e)
                overlap = (req_s < st_e) and (req_e > st_s)
                if overlap and (se.is_atomic or inst.is_llsc or se.is_masked or not full):
                    # partial / excluded → stall + replay. Clear eff_addr_valid
                    # on reschedule (C++ lsq_unit.cc:1576; Issue 9 — downstream
                    # consumers key off eff_addr_valid as the reschedule signal).
                    next_lq_stalled[lq_idx]            = 1
                    next_lq_stalling_store_seq[lq_idx] = se.seqnum
                    next_lq_eff_addr_valid[lq_idx]     = 0     # match gem5 :1576
                    reschedule_to_iq(inst)                       # CallerIfcCL to IQ
                    pending_exec_load = None
                    return
                if full and not se.is_atomic and not inst.is_llsc and not se.is_masked:
                    if se.is_all_zeros:                         # zero-fill forward
                        fwd_data = 0
                    else:
                        match = sqi                             # youngest full match wins
                        break
        sqi = (sqi - 1) & (SQSize-1)

    if match is not None:
        # Full forward: data from SQ, no D-Cache port consumed
        fwd_data = byte_select(state_sq[match].data, req_s - state_sq[match].phys_addr, size)
        if FORWARDING_LATENCY == 0:
            execute_resp(inst.seqnum, tid, is_load=1, fault=NoFault,
                         result=fwd_data, forwarding_valid=1)
            next_lq_fsm[lq_idx] = Complete
        else:
            stage_forward_result(lq_idx, fwd_data)   # registered; resp next cycle
        pending_exec_load = None
        return

    # Stage C: no forward → D-Cache load request
    if load_ports_free > 0 and not cacheBlocked:
        dcache_req(paddr, is_load=1, data=0, size, byte_enable, tid, flags)  # CallerIfcCL
        next_lq_fsm[lq_idx] = WaitingResp
    else:
        # retry next cycle (port unavailable) — keep pending_exec_load
        pass

# D-Cache response path — CL 5-layer split (Issue 2 fix).
# Layer 1 (CalleeIfcCL): buffer ONLY. No CallerIfcCL calls (no load_block/
#   load_retry). The full response — including retry classification input —
#   is buffered. `pending_dcache_resp` is a multi-entry FIFO of depth
#   `ResponseBufferDepth` (Result Queue / zombie-discard buffer, Issue 8);
#   `dcache_resp_stall` (§1.5) asserts when full.
def dcache_resp(seqnum, tid, data, fault, retry):
    if retry:
        pending_dcache_retry.push((seqnum, tid))         # retry-vs-block decided in Layer 5
    else:
        pending_dcache_resp.push((seqnum, tid, data, fault))

# Layer 5 (@update_ff): commit pending_* to state_* ONLY. No CallerIfcCL calls.
#   No combinational CAM over state_lq[*].seqnum in this layer — the LQ lookup
#   is deferred to Layer 2-4 (option (b) of Issue 2: simpler, matches gem5
#   recvTimingResp → completeDataAccess structure).
def up_ff_dcache_resp():
    # Classify retry vs block using committed state_cacheBlocked (set by an
    # earlier @update_ff from the cache_blocked input). Hand the decision to
    # @update_once as a pending CallerIfcCL request.
    while pending_dcache_retry not empty:
        (seqnum, tid) = pending_dcache_retry.pop()
        if state_cacheBlocked:
            pending_load_block.push((seqnum, tid))
        else:
            pending_load_retry.push((seqnum, tid))
    # For normal responses, only mark "a response arrived for seqnum"; the
    # LQ CAM lookup + execute_resp issue happens in @update_once. This keeps
    # @update_ff free of combinational searches over state_lq[*].
    while pending_dcache_resp not empty:
        (seqnum, tid, data, fault) = pending_dcache_resp.pop()
        pending_resp_lookup.push((seqnum, tid, data, fault))

# Layer 2-4 (@update_once): drain pending CallerIfcCL requests. Reads
#   committed state_*, performs the LQ CAM lookup, issues execute_resp /
#   load_retry / load_block. Squashed-load responses are discarded here
#   (zombie discard, Issue 8; matches C++ ++stats.ignoredResponses at :1107).
def up_once_dcache_resp():
    for (seqnum, tid, data, fault) in pending_resp_lookup.drain():
        lq_idx = cam_lookup_lq_by_seq(tid, seqnum)      # combinational over state_lq
        if lq_idx is None or not state_lq[lq_idx].valid \
              or state_lq[lq_idx].seqnum != seqnum:
            next_ignored_responses[tid] = state_ignored_responses[tid] + 1   # discard
            continue                                                      # no execute_resp
        next_lq_resp_data[lq_idx]    = data
        next_lq_pending_resp[lq_idx] = 1
        next_lq_fsm[lq_idx]          = Complete
        execute_resp(seqnum, tid, is_load=1, fault, result=data, forwarding_valid=0)
    for (seqnum, tid) in pending_load_retry.drain():
        load_retry(seqnum, tid)
    for (seqnum, tid) in pending_load_block.drain():
        load_block(seqnum, tid)
```

> **Layer assignment (corrected, Issue 2):**
> | Layer | Site | Permitted actions |
> |-------|------|-------------------|
> | 1 (CalleeIfcCL) | `dcache_resp` | Buffer to `pending_dcache_resp` / `pending_dcache_retry` only — NO CallerIfcCL calls |
> | 5 (`@update_ff`) | `up_ff_dcache_resp` | Classify retry vs block → `pending_load_retry`/`pending_load_block`; stage response arrivals → `pending_resp_lookup`. NO CallerIfcCL calls; NO CAM over `state_*` |
> | 2-4 (`@update_once`) | `up_once_dcache_resp` | LQ CAM lookup, zombie discard, issue `execute_resp`/`load_retry`/`load_block` |
>
> **Store completions** follow the same Layer 1→5 path: `dcache_resp` buffers a store-completion response into `pending_dcache_resp` (marked `is_store`); `up_ff_dcache_resp` stages `next_storeInFlight=0` and `next_sq_completed=1`; the SQ-head batch-pop runs in the dedicated `up_ff_store_complete` (§3.5).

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

> **Split / unaligned accesses (ADR 0005, Issue 5):** an access spanning two cache lines or two pages is split into **two fragments**, tracked by the entry's `split` field (§2.1/§2.2). Each fragment is translated separately (`dtlb_req` carries a fragment-id in the tag; `dtlb_resp` returns per-fragment `paddr`/`fault`). The D-Cache request is issued per fragment. **Partial-fault handling:** if one fragment faults and the other succeeds, the fault reported with `execute_resp` carries the faulting fragment's address/info (gem5 `PartialFault`). A load completes only when **both** fragments' responses return (the LQ FSM stays `WaitingResp` until `split.frag0_valid && split.frag1_valid`); the two data halves are merged before `execute_resp`. Stores follow the same dual-translation at execute; writeback sends each fragment as a separate `dcache_req` (still TSO-serialized via `storeInFlight`). `eff_addr_valid` is set only when both fragments are translated.
>
> **V-16 — Partial-overlap latency (optional clarification):** When the two fragments of a split access have different D-Cache hit latencies (e.g. one hits and one misses), the load completes at the **max** of the two fragment latencies — the LQ FSM stays `WaitingResp` until both `split.frag0_valid && split.frag1_valid` (as noted above). Partial overlaps (one fragment fully forwarded, the other not) **never forward** — they always stall + replay, matching the forwarding decision matrix (§3.3) where partial coverage → stall + replay.
>
> **TLBI / stale-translation handling (ADR 0005, Issue 6):** on a TLBI shootdown the LSQ sets `has_stale_translation=1` on every LQ/SQ entry whose translation may be invalidated (via `startStaleTranslationFlush`). Entries with `has_stale_translation=1` must re-translate before re-issue: the execute path clears `eff_addr_valid` and re-issues `dtlb_req`. The sync barrier completes when the LSQ emits `TLBI_EXT_SYNC_COMP` after all stale entries have been re-translated (or invalidated by squash). Until then, commit may not free any store whose translation is stale.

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
        next_sq_fsm[sq_idx] = Translating              # staged via next_*, committed @update_ff
        pending_exec_store = None
        return

    # Stage B: capture data + EA (all @update_once mutations use next_*)
    paddr = state_sq[sq_idx].phys_addr
    next_sq_data[sq_idx]          = data
    next_sq_eff_addr_valid[sq_idx] = 1
    if state_sq[sq_idx].is_atomic or state_sq[sq_idx].is_sc:
        next_sq_canWB[sq_idx] = 1                      # AMO/SC: eligible immediately
        next_storesToWB[tid]  = state_storesToWB[tid] + 1
    next_sq_fsm[sq_idx] = Executed

    # Store-execute combinational ack to WriteBack (address+data captured)
    execute_resp(inst.seqnum, tid, is_load=0, fault=NoFault, result=0, forwarding_valid=0)

    # Stage C: violation scan — younger loads overlapping this store.
    # Iterate lqi from store.lqIt forward (& (LQSize-1) wrap) to state_lq_tail[tid]
    # (exclusive) — concrete form of `lq_range_youngest(store.lqIt)` (Issue 15).
    violator = None
    lqi = state_sq[sq_idx].lqIt
    while lqi != state_lq_tail[tid]:
        le = state_lq[lqi]
        if le.valid and le.eff_addr_valid and not le.possible_load_violation:
            ls = le.phys_addr >> LSQDepCheckShift
            le2 = (le.phys_addr + le.size - 1) >> LSQDepCheckShift
            ss = paddr >> LSQDepCheckShift
            se2 = (paddr + size - 1) >> LSQDepCheckShift
            if (ls <= se2) and (ss <= le2):
                if violator is None or le.seqnum < violator.seqnum:
                    violator = le.inst
        lqi = (lqi + 1) & (LQSize-1)
    if violator is not None and not state_violation_valid[tid]:
        # Sticky violation (ADR 0003): held until violation_ack. A second
        # violation before ack is dropped (oldest-store-wins, not queued).
        next_violation_valid[tid]      = 1
        next_violator_store_seq[tid]   = inst.seqnum
        next_violator_store_pc[tid]    = inst.pc                # SSIT training
        next_violator_load_seq[tid]    = violator.seqnum
        next_violator_load_pc[tid]     = violator.pc            # LFST training
        violation(tid, inst.seqnum, inst.pc,
                  violator.seqnum, violator.pc)                 # CallerIfcCL → IEW Control → IQ → MemDepUnit
    pending_exec_store = None
```

> **`depCheckShift`:** addresses are right-shifted by `LSQDepCheckShift` before comparison (default 0) to reduce false violations at cache-line granularity.
>
> **`@update_once` notation convention (Issue 15):** `@update_once` blocks write **only** `next_*` shadow variables; `@update_ff` copies every `next_*` into the corresponding `state_*` at the clock edge and clears the shadows. The previous `state_* = ...  # staged` hint form is deprecated. Reads inside `@update_once` continue to use `state_*` (committed values).

### 3.5 Store Commit and Writeback (D-Cache, in program order)

**Description:** `commit_stores` marks SQ entries `canWB=1`. The `writeback_stores` `@update_once` block then sends `canWB` stores to the D-Cache in strict SQ program order, serialized by `storeInFlight` under TSO. Stores are freed (head pop) only after the D-Cache acknowledges completion.

**Pseudo-code:**
```
# Layer 5 — commit marks canWB. Uses a SEPARATE commit-walk iterator over the
# SQ head→tail in program order (matches gem5 `for (auto& x : storeQueue)`
# at lsq_unit.cc:776-799). It does NOT touch state_storeWBIt — that iterator
# is owned by the writeback path (see §2.3 invariant). Conflating the two
# would cause committed stores to be skipped for writeback.
def up_ff_commit_stores():
    if pending_commit_store[tid] is not None:
        (tid, youngest) = pending_commit_store[tid]
        idx = state_sq_head[tid]
        while idx != state_sq_tail[tid]:
            se = state_sq[idx]
            if not se.valid: break                       # defensive
            if se.seqnum > youngest: break               # C++ lsq_unit.cc:786-788
            if not se.canWB:
                next_sq_canWB[idx] = 1                   # staged; committed by this @update_ff
                next_storesToWB[tid] = state_storesToWB[tid] + 1   # staged
            idx = (idx + 1) & (SQSize-1)
        # state_storeWBIt is NOT modified here — advanced only by writeback
        # (storePostSend, SC-failure fast-complete, zero-size / data-prefetch /
        #  local-access skip). See §2.3 invariant.
        pending_commit_store[tid] = None

# Layer 4 — writeback send (combinational, calls dcache_req)
# `state_storeWBIt dereferenceable` == (state_sq_count[tid] > 0 AND
#   state_storeWBIt != state_sq_tail[tid]) — mirrors C++ `storeWBIt !=
#   storeQueue.end()` (lsq_unit.hh:368). Real C++, not pseudo-natural-language.
def up_once_writeback_stores():
    for tid in range(num_threads):
        # --- Blocked-store retry path (C++ lsq_unit.cc:802-809, 814-817) ---
        # When the store port was NAK'd, isStoreBlocked is set; on dcache_req_retry
        # the SAME packet at storeWBIt is re-sent (iterator NOT advanced).
        if state_isStoreBlocked[tid]:
            if not (state_sq_count[tid] > 0 and state_storeWBIt != state_sq_tail[tid]):
                continue
            se = state_sq[state_storeWBIt]
            dcache_req(se.phys_addr, is_load=0, se.data, se.size, se.byte_enable, tid, se.flags)
            # accept/NAK returned by caller; on accept, run storePostSend-equivalent
            # (clear isStoreBlocked, set storeInFlight, advance storeWBIt, dec storesToWB)
            next_isStoreBlocked[tid] = 0
            next_storeInFlight[tid]  = 1
            next_storeWBIt[tid]      = (state_storeWBIt + 1) & (SQSize-1)
            next_storesToWB[tid]     = state_storesToWB[tid] - 1
            continue                                # skip normal path this cycle

        if state_storesToWB[tid] == 0: continue
        if not (state_sq_count[tid] > 0 and state_storeWBIt != state_sq_tail[tid]): continue
        se = state_sq[state_storeWBIt]
        if not se.canWB: continue

        # --- Zero-size store: complete immediately, no D-Cache send (:834-840) ---
        if se.size == 0:
            next_sq_completed[state_storeWBIt] = 1
            next_storeWBIt[tid]  = (state_storeWBIt + 1) & (SQSize-1)
            next_storesToWB[tid] = state_storesToWB[tid] - 1
            continue
        # --- Data-prefetch store: skip D-Cache send, just advance (:842-845) ---
        if se.is_data_prefetch:
            next_storeWBIt[tid]  = (state_storeWBIt + 1) & (SQSize-1)
            next_storesToWB[tid] = state_storesToWB[tid] - 1
            continue

        if needsTSO and state_storeInFlight[tid]: break     # TSO single-store-in-flight
        if store_ports_free == 0 or state_cacheBlocked: break
        # Release / SC / LLSC stores must wait until SQ head (barrier-LSQ
        # interaction: release-store SQ-head enforcement, consolidated here)
        if (se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid]: break
        # SC reservation check (combinational)
        if se.is_sc and not reservation_valid[tid]:
            # SC failure: 1-cycle WritebackEvent carrying failure result;
            # advance storeWBIt + dec storesToWB (C++ lsq_unit.cc:906-911)
            next_sq_completed[state_storeWBIt] = 1
            schedule_sc_failure_resp(se, curTick+1)
            next_storeWBIt[tid]  = (state_storeWBIt + 1) & (SQSize-1)
            next_storesToWB[tid] = state_storesToWB[tid] - 1
            continue
        # Cache-maintenance stores consume a store port AND set storeInFlight
        # under TSO (gem5 §2.11) — they are excluded from the forwarding CAM
        # (§3.3) but follow this normal send path.
        dcache_req(se.phys_addr, is_load=0, se.data, se.size, se.byte_enable, tid, se.flags)
        next_sq_committed[state_storeWBIt] = 1
        next_storeInFlight[tid] = 1              # staged; cleared on store resp
        next_storeWBIt[tid]     = (state_storeWBIt + 1) & (SQSize-1)
        next_storesToWB[tid]    = state_storesToWB[tid] - 1
        if needsTSO: break                       # TSO: one store per cycle

# Store completion (Layer 5). The store-completion response is buffered into
# `pending_dcache_resp` (marked `is_store`) by the unified `dcache_resp`
# CalleeIfcCL in §3.3; `up_ff_dcache_resp` stages `next_storeInFlight=0`,
# `next_sq_completed[idx]=1`, and pushes `pending_store_complete`. This block
# consumes that staging and batch-pops the SQ head.
def up_ff_store_complete():
    if pending_store_complete is not None:
        (tid, seqnum) = pending_store_complete
        # batch-pop consecutive completed SQ head entries (WritebackWidth/cycle)
        while state_sq_count[tid] > 0 and state_sq[state_sq_head[tid]].completed:
            next_sq_valid[state_sq_head[tid]] = 0
            state_sq_head[tid] = (state_sq_head[tid] + 1) & (SQSize-1)
            state_sq_count[tid] -= 1
            # storeWBIt wraps to "end()" when the SQ empties (C++ lsq_unit.cc:910)
            if state_sq_count[tid] == 0:
                state_storeWBIt[tid] = state_sq_tail[tid]    # == head; not dereferenceable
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
- **StoreSet training:** `{store_pc, load_pc, store_seq, load_seq}` forwarded LSQ→IEW Control→IQ→MemDepUnit via `violation`.

**Sticky+ack handshake (ADR 0003, Issue 3 [C6]):** `violation` and its full payload (violator seqnum+PC, load seqnum+PC — [D2]) are held asserted by the LSQ from detection until `violation_ack(tid)` is received. The clear runs in `@update_ff`:
```
def up_ff_violation_ack():
    if pending_violation_ack[tid] is not None:
        state_violation_valid[tid]      = 0
        state_violator_store_seq[tid]   = 0
        state_violator_store_pc[tid]    = 0
        state_violator_load_seq[tid]    = 0
        state_violator_load_pc[tid]     = 0
        pending_violation_ack[tid]      = None
```
A second violation detected on the same thread before `violation_ack` is **dropped** (oldest-store-wins, not queued) — see the `not state_violation_valid[tid]` guard in §3.4 Stage C.

**Recovery timing:** detection in cycle N → `violation` same cycle → IEW Control→Commit→LSQ backward bus (1 cycle) → `squash(violator_seqnum)` processed cycle N+1. **Total ≈ 2 cycles** (`1 + backward_bus_depth`). The sticky signal does not gate recovery (the squash is driven independently); it only guarantees the StoreSet-training payload is captured by IEW Control.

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
- **Strictly-ordered load** not at LQ/ROB commit head: `eff_addr_valid` cleared (C++ `lsq_unit.cc:1361`; Issue 9 — staged via `next_lq_eff_addr_valid[lq_idx]=0` in `@update_once`), load rescheduled until it reaches the head. Downstream CAMs/snoops skip `eff_addr_valid=0` entries (§2.1 transition table), so the rescheduled load is invisible to violation/forwarding scans until re-issued.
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
        full hit  ──execute_resp(forwarding_valid=1, data)──> WriteBack (Phase C writeback)
        partial   ──stall + reschedule_to_iq──> replay on store completion
        no hit    ──dcache_req(paddr,is_load=1)──> D-Cache
D-Cache ──dcache_resp(data)──> [pending_dcache_resp] ─@update_ff─> state_lq=Complete
                                  └──execute_resp(forwarding_valid=0, data)──> WriteBack
Commit ──commit_loads(seqnum)──> [pending_commit_load] ─@update_ff─> pop LQ head (free entry)
```

### 5.2 Store: Dispatch → Issue → Commit → D-Cache Writeback

```
IEW dispatch ──insert_store──> [pending_ins_store] ─@update_ff─> state_sq[tail]=Idle (canWB=0)
IQ issue ──execute_store(vaddr,data)──> [pending_exec_store]
   @update_once:
     if !eff_addr_valid: dtlb_req(vaddr) ──> dtlb_resp(paddr) ─@update_ff─> state_sq.phys_addr
     capture data+EA at edge (next_sq_data); AMO/SC set canWB
     violation scan (younger loads) ──violation──> IEW Control (if overlap)
     execute_resp(is_load=0) ──> WriteBack (store captured)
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
  ──violation(store_seq, load_seq)──> IEW Control (sticky until violation_ack)
  └──> IEW Control→IQ→MemDepUnit (StoreSet training)
  └──> IEW Control→Commit squash on backward bus (1 cycle)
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
| `state_lq[*].eff_addr_valid` / `state_sq[*].eff_addr_valid` | 0 (CRITICAL: gates CAM/violation scans) |
| `state_sq[*].canWB` | 0 (CRITICAL: prevents spurious writeback) |
| `state_lq[*].has_stale_translation` / `state_sq[*].has_stale_translation` | 0 |
| `state_violation_valid[tid]` / `state_violator_*_seq[tid]` / `state_violator_*_pc[tid]` | 0 (sticky flag cleared at reset) |
| `state_ignored_responses[tid]` | 0 |
| All `pending_*` buffers (incl. `pending_dcache_resp` FIFO, `pending_resp_lookup`, `pending_dcache_retry`/`pending_load_retry`/`pending_load_block`, `pending_violation_ack`, `pending_store_complete`) | empty/None |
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
| `PCWidth` | = architectural PC width | Violator/victim PC width for the sticky `violation` payload ([D2]; SSIT/LFST training) |
| `SplitFragments` | 2 | Fragments per split/unaligned access (ADR 0005; fixed at 2 — cross-line/cross-page) |

> **Widths are symbolic** — derived: `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`, `SizeWidth = log2(MaxDataBytes+1)`.
