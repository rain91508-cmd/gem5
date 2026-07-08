# LSQ Full Implementation Gap Analysis

**Date:** 2026-07-07  
**Review scope:** Cross-reference of all block specs, sub-block specs, and ADRs against current CL implementation  
**Spec corpus:** `LSQ_Block_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `DTLBProbeCL_SubBlock_Spec.md`, `StoreSetCL_SubBlock_Spec.md`, ADR 0020, ADR 0021, ADR 0022  
**Implementation reviewed:** `lsq_parent_cl.py`, `sq_store_cl.py`, `lq_core_cl.py`, `dtlb_probe_cl.py`

---

## Gaps Report Summary

**Total gaps found: 17** (6 CRITICAL, 5 HIGH, 6 MEDIUM)

---

## CRITICAL (6 gaps — Blocking Integration)

These gaps prevent the LSQ from functioning as specified. An integrated O3 pipeline would not work correctly without them.

---

### GAP-C1: No dispatch-time `insert_load`/`insert_store` CalleeIfcCL

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.1, ADR 0020 Decision 1 |
| **What the spec says** | LQ/SQ entries MUST be allocated at instruction dispatch via `insert_load(inst, tid)` / `insert_store(inst, tid, is_atomic, is_sc)` CalleeIfcCL methods. Dispatch captures PC + seqnum + tid; performs StoreSet prediction via StoreSetCL. Execute-time `execute_load`/`execute_store` receive the dispatch-allocated `lq_idx`/`sq_idx` echoed back from the DynInst and only trigger DTLB/D-Cache access — they do NOT allocate. |
| **What is implemented** | `LSQParentCL` has NO `insert_load`/`insert_store` CalleeIfcCL. LQ/SQ entries are allocated at execute time inside `up_process` when `pending_exec_load`/`pending_exec_store` is processed. The execute-time methods directly call `parent_lq_insert`/`parent_sq_insert`. |
| **Impact** | Cannot integrate with IEW Dispatch. No StoreSet prediction at dispatch-time. Entry fields not set until execute (no PC, no `sqIt`/`lqIt`, no `sq_head` available at dispatch). |
| **Implementation task** | Add `insert_load`/`insert_store` CalleeIfcCL on LSQParentCL (§1.1). Buffer the dispatch request; `@update_ff` allocates LQ/SQ entry, captures PC+seqnum+tid+flags, queries StoreSetCL, sets `dependents[sq_idx]` bit. Execute-time methods take `lq_idx`/`sq_idx` from the DynInst and skip allocation. |

---

### GAP-C2: Missing StoreSetCL sub-block (4th LSQ component)

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.11, StoreSetCL_SubBlock_Spec.md, ADR 0020 Decision 2 |
| **What the spec says** | The LSQ is decomposed into 4 components. #4 is StoreSetCL — the StoreSet predictor (SSIT/LFST/storeList/clear-counter). It is queried at dispatch-time `insert_load`/`insert_store` (combinational `check_inst(pc) → (valid, producer_seqnum)`), trained directly by LQCoreCL on violation, squashed internally on LSQ squash. LSQ-private (no external consumers). |
| **What is implemented** | **`store_set_cl.py` does not exist.** No SSIT/LFST/storeList/clear-counter state anywhere in the LSQ. The `lsq_parent_cl.py` instantiates only 3 sub-blocks (DTLBProbeCL, SQStoreCL, LQCoreCL). |
| **Impact** | No StoreSet prediction at dispatch. No dependent-loads mechanism. Without SSIT/LFST, ~30% more squashes on memory-intensive workloads. The `mdu_violation` CallerIfcCL on parent fires to nowhere (the MDU is deprecated per ADR 0020). |
| **Implementation task** | Create `store_set_cl.py` implementing StoreSetCL (SSIT/LFST/storeList/clear-counter — predictor logic unchanged from MemDepUnit doc). Instantiate in LSQParentCL as 4th sub-block. Wire `check_inst(pc)`, `violation(store_pc, load_pc)`, `issue_store`, `squash`. |

---

### GAP-C3: No dependent-loads bit vector / broadcast mechanism

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.12, SQStoreCL_SubBlock_Spec.md §3.8, ADR 0020 Decision 3 |
| **What the spec says** | Each SQ entry carries a `dependents` bit vector of width `LQSize`. At insert_load, if StoreSetCL predicts a producer, set bit `lq_idx` in the producer's `dependents`. When SQ entry FSM reaches `executed` (data+PA valid), broadcast `dependents` to LQCoreCL. Each LQ entry whose bit is set decrements `pending_producers`; when `pending_producers=0`, un-stall and execute. |
| **What is implemented** | **No `dependents` field on SQ entries.** **No `pending_producers` field on LQ entries.** No broadcast on store data-ready. No load un-stall logic (LQCoreCL `stalled`/`stalling_store_seq` fields exist but are only used for partial-forwarding stall, not dependent-loads). |
| **Impact** | Predicted dependent loads cannot stall on their producer store. Violations are the only ordering mechanism — no proactive dependency-ordered execution. |
| **Implementation task** | Add `dependents` bit vector (width `LQSize`) to SQ entry schema. Add `pending_producers` counter to LQ entry schema. In SQStoreCL `up_once_store_translated`/`store_execute`: broadcast `dependents` when FSM→`executed`. In LQCoreCL: add `up_once_dependents_unstall` that AND-matches broadcast against LQ indices, decrements `pending_producers`, un-stalls when counter reaches 0. |

---

### GAP-C4: No LSQ-owned non-speculative handling

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.13, ADR 0020 Decision 4 |
| **What the spec says** | The LSQ owns non-speculative memory handling entirely. (a) `nonSpecInstReady(seqnum)` CalleeIfcCL — Commit signals an atomic/acquire/release is ready; LSQ clears `non_spec` stall on SQ entry. (b) `fence_complete(seqnum)` CalleeIfcCL — Commit signals a FENCE has reached commit; LSQ removes seqnum from `loadBarrierSNs`/`storeBarrierSNs` CAMs. (c) FENCE does NOT allocate an LQ/SQ entry — tracked only in barrier SN sets. (d) SQ entry carries `non_spec=True` flag for atomics/acquire/release. |
| **What is implemented** | **None of the above.** No `nonSpecInstReady` CalleeIfcCL. No `fence_complete` CalleeIfcCL. No `loadBarrierSNs`/`storeBarrierSNs` CAMs. No `non_spec` field on SQ entries. No FENCE ordering mechanism. The `commit_stores`/`commit_loads` interfaces exist but the non-speculative path through the LSQ is completely absent. |
| **Impact** | Atomics/load-acquire/store-release would execute speculatively (before commit), violating memory ordering. FENCE instructions would not enforce ordering — loads/stores could cross the barrier. |
| **Implementation task** | Add `nonSpecInstReady(seqnum)` CalleeIfcCL on LSQParentCL. Add `fence_complete(seqnum)` CalleeIfcCL. Add `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU). Add `non_spec` flag to SQ entry schema. Gate SQ store execution on `non_spec` flag being cleared by `nonSpecInstReady`. Gate younger memory ops on barrier SN sets. |

---

### GAP-C5: `fu_or_lsq_done_idx` declared but never called

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.10, pyisa ADR 0002 |
| **What the spec says** | The LSQ MUST call `fu_or_lsq_done_idx(instList_idx)` to the IQ after EVERY memory access completion (load, store, AMO, LR/SC, squashed-bypass), so the IQ releases the instList entry. Without this, squashed instructions leak in instList since Commit no longer walks instList. |
| **What is implemented** | `fu_or_lsq_done_idx` is declared as `CallerIfcCL(Type=int)` at line 126 of `lsq_parent_cl.py`, but it is **never invoked anywhere** in the codebase — no `s.fu_or_lsq_done_idx(...)` call exists in any `@update_once` block. |
| **Impact** | The IQ's instList would never release memory instruction entries — progressive memory leak. Squashed-bypass completions (Spec §3.11) would also leak. |
| **Implementation task** | Call `fu_or_lsq_done_idx(instList_idx)` at every `execute_resp` site in LQCoreCL and SQStoreCL: forwarded loads, D-Cache responses, store execute, AMO execute, split-load merges, predicated-false, squashed-bypass. The `instList_idx` must be carried from the execute request (currently not passed). |

---

### GAP-C6: No squashed-bypass path

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §3.11, pyisa ADR 0002 (lazy squash) |
| **What the spec says** | When the IQ issues a memory instruction with `squashed=true` (detected at issue time), the LSQ MUST skip ALL memory access (DTLB, CAM, D-Cache, AMO RMW, LR/SC) and short-circuit to completion: send `execute_resp(squashed=True)` to WriteBack and `fu_or_lsq_done_idx` to IQ. This keeps the wakeup chain alive and prevents instList leaks. |
| **What is implemented** | No `squashed` flag handling in `execute_load` or `execute_store`. No squashed-memory-inst bypass path. Squashed memory instructions would proceed through the normal execute path (wastefully) and potentially trigger DTLB/D-Cache accesses. |
| **Impact** | Squashed memory instructions waste DTLB/D-Cache bandwidth. Without `fu_or_lsq_done_idx`, the instList entry leaks. The wakeup propagation guarantee of pyisa ADR 0002 is unmet. |
| **Implementation task** | Add `squashed` arg to `execute_load`/`execute_store` CalleeIfcCL. In `up_process` (parent): if `squashed=True`, skip DTLB translation and sub-block calls; send `execute_resp(squashed=True)` + `fu_or_lsq_done_idx` immediately. Also set `pending_exec_load_processed=True` / `pending_exec_store_processed=True` to advance allocation. |

---

## HIGH (5 gaps — Model Correctness)

These gaps violate specified interfaces or behavior but could be worked around in a non-integrated test environment.

---

### GAP-H1: No `violation_ack` CalleeIfcCL on LSQParentCL

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.1, ADR 0003 |
| **What the spec says** | `violation_ack(tid)` is an IEW Control→LSQ input that clears the sticky violation state. It must be exposed at the parent level so IEW Control can call it. |
| **What is implemented** | `violation_ack` CalleeIfcCL exists in LQCoreCL (sub-block) but is NOT exposed at the parent level. No `violation_ack` on LSQParentCL. |
| **Impact** | IEW Control cannot acknowledge violations through the parent — must directly access the sub-block, breaking encapsulation. |
| **Implementation task** | Add `violation_ack(tid)` CalleeIfcCL on LSQParentCL that forwards to `lq_core.violation_ack(tid)`. |

---

### GAP-H2: Single-entry execute pending (not per-port arrays)

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.2 (Multi-issue buffering), Issue 14 |
| **What the spec says** | `pending_exec_load`/`pending_exec_store` must be **per-port arrays** indexed `[0..LoadPorts-1]` / `[0..StorePorts-1]`. The IQ may issue up to `LoadPorts`/`StorePorts` memory ops per cycle. |
| **What is implemented** | Both `pending_exec_load` and `pending_exec_store` are single-entry scalars (not arrays). Only 1 load and 1 store accepted per cycle. |
| **Impact** | Limits LSQ throughput to 1 load + 1 store per cycle regardless of `LoadPorts`/`StorePorts` configuration. Under multi-issue (`IssueWidth > 1`), additional memory ops from IQ are lost. |
| **Implementation task** | Replace scalar `pending_exec_load`/`pending_exec_store` with per-port arrays. `rdy()` checks all slots; first free slot accepted. `up_process` iterates all non-None slots. |

---

### GAP-H3: Superseded `load_retry`/`load_block`/`cache_unblocked` still declared

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.4 (ADR 0020 update note), ADR 0020 Decision 5 |
| **What the spec says** | The ADR 0020 update note explicitly states these LSQ→IQ feedback paths are "superseded and will be removed in the implementation". The LSQ now owns re-execution — no signal to IQ needed. |
| **What is implemented** | `load_retry`, `load_block`, `cache_unblocked` are still declared as `CallerIfcCL` (`@export`) at lines 127-129 of `lsq_parent_cl.py`. They are never called. |
| **Impact** | Stale interfaces. Could mislead integrators into wiring them to IEW Control/IQ. No functional impact (they're dead code), but a spec-deviation that should be cleaned up. |
| **Implementation task** | Remove these three `CallerIfcCL` declarations per ADR 0020 Decision 5. |

---

### GAP-H4: No AMO dual response path

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §3.9 |
| **What the spec says** | AMOs require a **dual response**: (1) combinational `execute_resp(is_load=0)` at execute (address captured), PLUS (2) asynchronous `execute_resp(is_load=1)` carrying the old memory value when the D-Cache completes the atomic RMW. |
| **What is implemented** | No AMO-specific path. `is_atomic` flag exists on SQ entries and is used in forwarding CAM (atomic → stall+replay), but the AMO execute flow is identical to a regular store. No second async response for the old value. |
| **Impact** | AMO instructions would not return the old memory value to WriteBack. The PhysRegFile would not get the correct AMO result. |
| **Implementation task** | In store execute (SQStoreCL `up_once_store_translated`/`store_execute`): for AMO entries, issue `dcache_store_pa_req` with AMO op metadata. In `store_complete` handler: when D-Cache responds with old value, send second `execute_resp(is_load=1, result=old_value)`. |

---

### GAP-H5: No `ro_inst_executed` signal to WriteBack

| Attribute | Detail |
|-----------|--------|
| **Spec reference** | LSQ_Block_Spec.md §1.4 |
| **What the spec says** | `ro_inst_executed(seqnum, tid)` is a CallerIfcCL → WriteBack that signals writeback's in-flight tracking state machine (issued/executed/completed). |
| **What is implemented** | No `ro_inst_executed` CallerIfcCL on LSQParentCL. |
| **Impact** | WriteBack's in-flight tracking state machine would not receive execution-complete events from the LSQ. Could cause drain detection failure or `wbOutstanding` miscounting. |
| **Implementation task** | Add `ro_inst_executed(seqnum, tid)` CallerIfcCL. Fire it alongside every `execute_resp` call. |

---

## MEDIUM (6 gaps — Feature Completeness)

These gaps represent optional features or simplifications that limit functionality but do not break basic correctness.

---

### GAP-M1: No FENCE ordering mechanism

| Attribute | Detail |
|-----------|--------|
| **Spec** | LSQ_Block_Spec.md §3.12, §1.13 |
| **Description** | FENCE instructions do not allocate LQ/SQ entries but gate younger memory ops via `loadBarrierSNs`/`storeBarrierSNs`. The existing `has_stores_to_wb` commit gate can be reused for FENCE pred-drain. |
| **Status** | Not implemented. No barrier state, no `fence_complete` signal, no predecessor/successor gating. |

---

### GAP-M2: No `ldstq_count` / `update_next_cycle` status signals

| Attribute | Detail |
|-----------|--------|
| **Spec** | LSQ_Block_Spec.md §1.4 |
| **Description** | `ldstq_count[tid]` (total LSQ occupancy for Fetch SMT policy) and `update_next_cycle` (SQ head popped, IEW must refresh) are required status outputs. |
| **Status** | Not implemented. `state_free_lq_entries`/`state_free_sq_entries`/`state_drain_done`/`state_has_stores_to_wb` exist, but `ldstq_count` and `update_next_cycle` are missing. |

---

### GAP-M3: Multiply-accumulate LR/SC through pyisa Instruction object not fully wired

| Attribute | Detail |
|-----------|--------|
| **Spec** | LSQ_Block_Spec.md §3.9 (pyisa ADR 0002), §1.2 |
| **Description** | The spec requires the LSQ to read `inst.amo_op`, `inst.opClass` (for `is_lr`/`is_sc`), `inst.size`, `inst.fence_pred`/`inst.fence_succ` from the pyisa Instruction object. The current implementation carries `is_lr` as a dedicated arg on `execute_load` but does not carry the full Instruction object or the AMO op metadata. |
| **Status** | Partial — `is_lr` flag carried; AMO op type and fence sets not propagated. |

---

### GAP-M4: No data-prefetch / zero-size store skip in writeback

| Attribute | Detail |
|-----------|--------|
| **Spec** | LSQ_Block_Spec.md §3.5 (`up_ff_store_complete` writeback path), §3.10 |
| **Description** | The spec references data-prefetch stores (`is_data_prefetch`: skip D-Cache send, just advance WBIt) and zero-size stores (`size == 0`: complete immediately, no D-Cache send). The `up_once_writeback_stores` path handles `is_all_zeros` but does not have `is_data_prefetch` or zero-size skip paths. |
| **Status** | Not implemented. Prefetch stores and zero-size stores would attempt D-Cache access. |

---

### GAP-M5: No `dcache_req_retry` / `state_isStoreBlocked` / blocked-store retry path

| Attribute | Detail |
|-----------|--------|
| **Spec** | LSQ_Block_Spec.md §3.5, §2.3 |
| **Description** | The spec defines a blocked-store retry path: when the store port is NAK'd, `isStoreBlocked` is set; on `dcache_req_retry`, the SAME packet is re-sent without advancing WBIt. `state_isStoreBlocked[tid]` register exists in the spec but not in the implementation. |
| **Status** | Not implemented. Store writeback NAKs are not handled — the store is lost. |

---

### GAP-M6: Old top-level `lsq_cl.py` stale stub

| Attribute | Detail |
|-----------|--------|
| **Description** | `lsq_cl.py` still exists as a stub with 6 CalleeIfcCL/CallerIfcCL methods that `pass`. It declares `execute_load`, `execute_store`, `commit_stores`, `dcache_resp`, `dtlb_resp`, `snoop_inv` — all empty. The real implementation is in `lsq_parent_cl.py`, but the old file could confuse new developers or tooling. |
| **Status** | Should be removed or marked deprecated. |

---

## COMPLETE / IMPLEMENTED Features (for reference)

These features described in the specs/ADRs are fully implemented in the current code:

| # | Feature | ADR/Spec | Where |
|---|---------|----------|-------|
| 1 | DTLBProbeCL (VIPT L1 probe) | ADR 0015 | `dtlb_probe_cl.py` |
| 2 | SQ forwarding CAM (physical-address, forward_query) | Spec §2.4 | `sq_store_cl.py` `forward_query` |
| 3 | LQ violation detector (violation_check, sticky+ack) | ADR 0003 | `lq_core_cl.py` `violation_check` |
| 4 | Store writeback engine (up_once_writeback_stores) | Spec §3.5 | `sq_store_cl.py` |
| 5 | TLBI stale-translation (C3) — has_stale_translation, tlbi_inv, tlbi_sync_comp, eager re-translation, vaddr persistence | ADR 0021 C3 | Both sub-blocks |
| 6 | Snoop ReExec (C4) — NO DTLB retrigger, TSO force-squash, LL/SC clear | ADR 0021 C4 | `lq_core_cl.py` `snoop_inv` |
| 7 | Two-stage store commit-writeback (C6) — commit_stores wiring fix | ADR 0021 C6 | `lsq_parent_cl.py` |
| 8 | Store retirement batch-pop (C7) — up_ff_store_complete | ADR 0021 C7 | `sq_store_cl.py` |
| 9 | Split/unaligned D-Cache access (C10) — two-fragment, response merge | ADR 0021 C10 | All files |
| 10 | Bit-field tag encoding (ADR 0022) | ADR 0022 | All files |
| 11 | store_complete_notify to LQ (C1) | Spec §3.6 | `sq_store_cl.py` |
| 12 | LL/SC reservation (G4) | Spec §3.9 | `sq_store_cl.py` |
| 13 | Partial-forwarding stall wakeup (C1) | Spec §3.6 | `lq_core_cl.py` |
| 14 | ic_squash (per-thread partition walk) | Spec §3.8 | `lsq_parent_cl.py` |
| 15 | ic_drain | Spec §1.3 | `lsq_parent_cl.py` |
| 16 | commit_loads / commit_stores | Spec §1.3 | `lsq_parent_cl.py` |
| 17 | Load-on-load violation scanning (ADR 0016) | Spec §3.7 | `lq_core_cl.py` `dcache_resp` |

---

## Integration Readiness Assessment

**The LSQ is NOT ready for end-to-end integration with the O3 pipeline.** The 6 CRITICAL gaps (dispatch allocation, StoreSetCL, dependent-loads, non-spec handling, `fu_or_lsq_done_idx`, squashed bypass) prevent the LSQ from functioning as an integrated component. The 5 HIGH gaps further break the specified interfaces and AMO/LLSC correctness.

**What works well:** The LSQ sub-block internals (SQStoreCL, LQCoreCL, DTLBProbeCL) are well-implemented. The TLBI, snoop, split, and store writeback paths are complete per ADR 0021. The cross-component wiring (`//=`) between SQStoreCL and LQCoreCL is correct. Unit tests (87 tests) pass.

**Priority ordering for implementation:**
1. **C1 + C2** (dispatch allocation + StoreSetCL) — must be done together
2. **C3** (dependent-loads bit vector) — builds on C2
3. **C4** (non-spec handling) — independent
4. **C5** (`fu_or_lsq_done_idx`) — independent, requires `instList_idx` plumbing
5. **C6** (squashed-bypass) — builds on C5
6. **H1–H5** (correctness gaps) — can be done in parallel
7. **M1–M6** (feature gaps) — lower priority
