# LQCoreCL — Load Queue + Violation Detector + Forwarding Trigger Sub-Block Spec

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the LQ-side LSQ sub-block spec).** Split into the LSQv2 load-side set per [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §4/§8 ("split into VLQ / RAW / LRQ / LoadUnit (+ LQSupport)"): [LSQv2_VirtualLoadQueue_SubBlock_Spec.md](LSQv2_VirtualLoadQueue_SubBlock_Spec.md) (VLQ), [LSQv2_LoadQueueRAW_SubBlock_Spec.md](LSQv2_LoadQueueRAW_SubBlock_Spec.md) (RAW), [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) (LRQ), [LSQv2_LoadUnit_SubBlock_Spec.md](LSQv2_LoadUnit_SubBlock_Spec.md) (+ [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md)). This file is retained as historical record only — do not implement from it. Authority: [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md).

> **Parent spec:** [LSQ\_Block\_Spec.md](LSQ_Block_Spec.md) (§2.1, §2.5, §3.3, §3.7) — **superseded parent**; the live parent is [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)  
> **CONTEXT.md:** [Physical-address dependency checking](../superpowers/o3_execute/CONTEXT.md)

The LQCoreCL is a sub-block of the LSQ responsible for load queue management, memory-ordering violation detection (called by SQStoreCL at store execute time), forwarding trigger (calls SQStoreCL for store-to-load forwarding), D-Cache response handling, and execute response to WriteBack. It owns LQ entries and the sticky violation state.

---

## 1. Interfaces

### 1.1 LSQ Parent → LQCore: Dispatch Insert (CalleeIfcCL)

| Method   | Args                                                     | Returns       | Description                                                                                                                                                                                                                                                                                                                                                                                                                           |
| -------- | -------------------------------------------------------- | ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `insert` | `seqnum: int, pc: int, tid: int, strictly_ordered=False` | `lq_idx: int` | Insert load at dispatch. Returns the allocated `lq_idx` COMBINATIONALLY (computed from current `state_lq_alloc[tid]` tail pointer); the actual tail increment is committed by `@update_ff` next cycle. No `phys_addr` (set to 0, `eff_addr_valid=False`). No `size`/`vaddr` (those arrive at execute time — see `execute` below). The returned `lq_idx` is stored in the DynInst by IEW and passed to `execute_load` at execute time. |

> **ADR 0024 (Decision 1 — Dispatch-time LSQ allocation refined, 2026-07-07):** the prior execute-time signature `insert(seqnum, size, sq_head, pc=0, strictly_ordered=False)` is **superseded**. Allocation now happens at dispatch; the execute-time entry point is renamed to `execute` (below). The CL 5-Layer violation (CalleeIfcCL reads `state_lq_alloc[tid]`) is acceptable because `insert` only READS the tail pointer (does not write it) — the write still happens in `@update_ff`. Same-cycle double-insert is not a concern because dispatch is single-issue per thread. Matches gem5's DynInst.lqIdx pattern (the index is `tail` before increment). See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

### 1.1a LSQ Parent → LQCore: Load Execute (CalleeIfcCL)

| Method    | Args                                                                                                                                     | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| --------- | ---------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `execute` | `lq_idx: int, vaddr: int, tid: int, predicated=False, cluster_id: int=0, iq_local_id: int=0, inst_list_idx: int=0, squashed: bool=False` | Trigger DTLB/D-Cache access for the load at dispatch-allocated `lq_idx`. Captures `vaddr`, `predicated`, `cluster_id`, `iq_local_id`, `inst_list_idx` into the entry. **Q2-2 (2026-09-30):** `size` and `is_lr` are DELETED from the signature — `size` is decode-scope metadata read from the pyisa Instruction object (`inst.size`), and `is_lr`/`is_sc` are derived from `inst.opClass` (`LrOp`/`ScOp`); neither is an execute-time wire. `predicated` carries the predicated-false short-circuit; `(cluster_id, iq_local_id)` route the completion/early-complete bundles (ADR 0033 §12). Does NOT allocate (allocation happened at dispatch `insert`). `squashed=True` short-circuits to completion (see §3.12). Renamed from the prior execute-time `insert(seqnum, size, ...)` per ADR 0024 Decision 1. |

> **ADR 0024 (Decision 1) + Q2-2 (2026-09-30):** the execute-time signature is `execute_load(lq_idx, vaddr, tid, predicated=False, cluster_id=0, iq_local_id=0, inst_list_idx=0, squashed=False)` at the parent level — `size`/`is_lr` removed (pyisa Instruction-object metadata, see §1.1a). The LQCoreCL sub-block method is `execute` (above). `inst_list_idx` is persisted on the LQ entry (§2) so `fu_or_lsq_done_idx` can be fired at every load completion (gap C5). `squashed` carries the lazy-squash flag from the IQ issue path (gap C6).

### 1.2 LSQ Parent → LQCore: Set Physical Address (CalleeIfcCL)

| Method          | Args                                                              | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| --------------- | ----------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `set_phys_addr` | `idx: int, phys_addr: int, fault=0, is_frag1=False, l1_hit=False` | Set PA after DTLB translation completes — or carry a translation fault (see §3.2). `fault` is a `FaultInfo` descriptor (legacy `int` faults normalized via `as_fault_info`); `is_frag1` identifies a split-load fragment-1 result; `l1_hit` carries the VA-probe L1 hit/miss for the L2-speculation push (ADR 0033 §12 Q15). Returns `(outcome, fault_val)` to the parent (outcome ∈ `invalid / ok / pending / fault_complete`); on `fault_complete` the parent fires the fault-carrying `lsq_execute_resp` (ADR 0039 F3 — mtval = faulting VA). |

### 1.3 SQStoreCL → LQCore: Violation Check (CalleeIfcCL)

| Method            | Args                                                                                                                   | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `violation_check` | `store_pa: int, store_size: int, lq_head: int, store_seqnum=0, store_pc=0, tid=0, store_sq_alloc=0, store_canwb=False` | Scan LQ for address overlap with executing store. Sets sticky violation state on match. **Design B (ADR 0042 correction):** the FUNCTIONAL selector is the load's materialised `older_stores_scanned` bit — a bit-SET load is skipped without any snapshot compare; only a **bit-UNSET** load is a candidate, iff `load.sq_snap > store_sq_alloc` (the store's monotone SQ allocation index). `store_canwb` qualifies the two-sided distance-bound assert (the bound relies on the scanning store being uncommitted; it is NOT the age selector). `store_seqnum` is diagnostic only — it feeds the raising seqnum checker, never a functional decision. `lq_head` (the store's SQ index, passed as `idx`) is dead for the scan bounds; the scan walks the full per-thread LQ range with `valid`/`tid` guards. |

### 1.4 IEWControl → LQCore: Violation Ack (CalleeIfcCL)

| Method          | Args       | Description                                                   |
| --------------- | ---------- | ------------------------------------------------------------- |
| `violation_ack` | `tid: int` | Acknowledge sticky violation. Clears `state_violation_valid`. |

### 1.5 D-Cache → LQCore: D-Cache Response (CalleeIfcCL)

| Method        | Args                              | Description                                                                                                                                                                                                                         |
| ------------- | --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dcache_resp` | `tag: int, data: int, fault: int` | Load data returned from D-Cache. Marks entry completed, sends `lsq_execute_resp`. Responses buffer into the **`ResponseBufferDepth`**-deep response FIFO (independent parameter, 2026-09-30) and drain `@update_once` (§3.5/§3.11). |

### 1.6 LQCore → SQStoreCL: Forwarding Query (CallerIfcCL)

| Signal          | Args                              | Returns                | Description                                   |
| --------------- | --------------------------------- | ---------------------- | --------------------------------------------- |
| `forward_query` | `(tag, phys_addr, size, sq_head)` | `(hit, data, partial)` | Query SQStoreCL for store-to-load forwarding. |

### 1.7 LQCore → WriteBack: Execute Response (CallerIfcCL)

| Signal             | Args                    | Description                   |
| ------------------ | ----------------------- | ----------------------------- |
| `lsq_execute_resp` | `(seqnum, data, fault)` | Load completion to WriteBack. |

### 1.8 LQCore → IEWControl: Violation Signal (CallerIfcCL)

| Signal             | Args                                       | Description                            |
| ------------------ | ------------------------------------------ | -------------------------------------- |
| `violation_signal` | `(store_seq, store_pc, load_seq, load_pc)` | Sticky violation signal to IEWControl. |

### 1.9 D-Cache → LQCore: Snoop Invalidation (CalleeIfcCL)

| Method      | Args                       | Description                                                                                                                                                                                                                                                                                                                                                                             |
| ----------- | -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `snoop_inv` | `addr: int, is_resp=False` | D-Cache coherence snoop invalidation. Buffers to `pending_snoop`; `@update_once` scans in-flight LQ entries for PA overlap with the cache-block-aligned `addr`. Triggers ReExec (clear `completed`, re-issue D-Cache) on match — see §3.7. `is_resp` is informational only (distinguishes standalone snoop from ReadRespWithInvalidate piggyback; LQ scan logic is identical for both). |

> **ADR 0021 update (2026-07-06, C4):** the existing `snoop_inv` CalleeIfcCL only set `possible_load_violation=True` (ADR 0016 load-on-load violation prep). NEW behavior under ADR 0021: on match, the LQ re-executes the load by clearing `completed` and re-issuing `dcache_load_pa_req` with the **existing** PA (NO DTLB re-trigger — snoop invalidates the cache line, not the translation). Under TSO, force-squash all younger same-tid loads (clear `completed`, re-issue D-Cache). LL/SC: clear `state_reservation_valid[tid]` on `is_lr` match (signal via CallerIfcCL to SQStoreCL or parent). Committed loads are NOT scanned — already popped from LQ by `commit_loads`. See §3.7.

### 1.10 LSQ Parent / TLBI Controller → LQCore: TLBI Invalidation (CalleeIfcCL)

| Method     | Args       | Description                                                                                                                                                                                                                                                                                                                  |
| ---------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tlbi_inv` | `tid: int` | TLBI shootdown for `tid`. Buffers to `pending_tlbi_inv[tid]`; `@update_ff` marks all in-flight entries for `tid` as stale (sets `has_stale_translation=1`, clears `eff_addr_valid` and `completed`) where the stale filter passes (`eff_addr_valid=1 && !completed=1`). Full-flush only — no addr-range filtering. See §3.8. |

> **ADR 0021 update (2026-07-06, C3):** NEW CalleeIfcCL. The parent forwards TLBI controller `tlbi_inv(tid)` to both `lq_core.tlbi_inv(tid)` and `sq_store.tlbi_inv(tid)`. Sub-blocks own the stale flag, scan logic, and re-translation requests. Stale filter matches gem5's `markAsStaleTranslation` (`!Complete && !Discarded && TranslationStarted`, [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)) — only entries with `eff_addr_valid=1 && !completed=1` are marked stale. Re-translation is **eager** — sub-blocks actively scan each cycle (§3.9) and re-issue DTLB immediately. Stale flag cleared only after D-Cache response arrives (full re-execution: DTLB → D-Cache → clear). Matches gem5's `startStaleTranslationFlush` ([lsq\_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)).

### 1.11 LQCore → DTLB Probe: Re-translation Request (CallerIfcCL)

| Signal          | Args                | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| --------------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `translate_req` | `(tag, vaddr, tid, is_load, force_virt=False, ident=0, era=None)` | Re-translation request for stale entries. The `@update_once` `up_once_tlbi_stale_scan` (§3.9) scans for `has_stale_translation=1` entries and calls `translate_req` with the entry's stored `vaddr`. **Identity/era binding (2026-11-14, ADR 0057 / MMU_Block_Spec §1.1):** the call also carries `ident` = the entry's `rob_idx` (echoed per-response on the frozen `tlb_hint` wire) and `era=None` — the untracked legacy/TLBI contract (creation-era record is a deferred plan-gap, plan-set 2026-11-14 P1). Parent wires `lq_core.translate_req //= dtlb_probe.translate_req`. **Probe group width (2026-09-30):** the LQ issues re-translation requests as a **`DcacheReadPorts`-wide VA-probe group** (per-consumer probe group, LSQ_Block_Spec.md §1.6); the shared DTLB serves `min(DTLBPorts, count)/cycle` — excess slots wait in place and the eager scan (§3.9) retries next cycle. |


> **ADR 0021 update (2026-07-06, C3):** NEW CallerIfcCL. Distinct from the parent's `parent_translate_req` (used for **initial** translation when execute_load first issues the VA). Both wire to `dtlb_probe.translate_req`. Re-translation is sub-block-owned (avoids routing through the parent's `up_process`); the sub-block's stale-entry lifecycle is self-contained. **Prerequisite:** LQ entries must persist `vaddr` (see §2 — `vaddr` field added per ADR 0021).

### 1.12 LQCore → Parent (Status): `has_stale(tid)` Method

| Method      | Args       | Returns | Description                                                                                                                                                                                                        |
| ----------- | ---------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `has_stale` | `tid: int` | `bool`  | Returns True if any entry for `tid` has `has_stale_translation=1`. Parent polls this to aggregate `tlbi_sync_comp(tid)` — asserted when both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False`. |

> **ADR 0021 update (2026-07-06, C3):** NEW method (combinational read of `state_*`). Drives the TLBI sync barrier — parent's `@update_once` asserts `tlbi_sync_comp(tid)` CallerIfcCL to the TLBI controller when both sub-blocks report no stale entries. Until then, the TLBI controller holds the TLBI operation pending.

### 1.13 SQStoreCL → LQCore: Dependent-loads Update (CalleeIfcCL)

| Method              | Args                                    | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ------------------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dependents_update` | `sq_idx: int, dependents: Bits[LQSize]` | Receive the `dependents` bit-vector broadcast from SQStoreCL (§1.13 of [SQStoreCL\_SubBlock\_Spec.md](SQStoreCL_SubBlock_Spec.md)) when an SQ entry's FSM reaches `executed` (data + PA valid). LQCoreCL AND-matches each LQ index against the `dependents` vector; each LQ entry with its bit set decrements its `pending_producers` counter. When `pending_producers` reaches 0 (and `regs_ready` from first-issue), the LQ entry un-stalls and triggers DTLB. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). See §3.6. |

> **ADR 0024 (Decision 3 — Dependent-loads broadcast refined, 2026-07-07):** this CalleeIfcCL is the LQ-side half of the dependent-loads mechanism (the SQ-side half is SQStoreCL `dependents_broadcast` CallerIfcCL). The AND-match is O(1) per LQ entry (parallel bit test, no sequential list iteration). Replaces the deprecated MDU `dependInsts[idx][]` list. Multi-producer: an LQ entry's bit may be set in multiple SQ entries' `dependents`; `pending_producers` tracks how many are still in-flight. See "Dependent-loads broadcast (refined)" in CONTEXT.md (LSQ Round 10).

---


## 2. Internal State

| Variable        | Type | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| --------------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `state_lq[idx]` | dict | LQ entry: `{valid, seqnum, vaddr, phys_addr, size, eff_addr_valid, completed, sq_head, data, pc, strictly_ordered, possible_load_violation, split, fsm, predicted_producer_seqnum, pending_producers, stalled, stalling_store_seq, pending_resp, resp_data, has_stale_translation, frag0_data, frag0_fault, frag0_received, frag1_data, frag1_fault, frag1_received, sqIt, sq_snap, older_stores_scanned, sre_id, is_atomic, inst_list_idx, squashed, predicated, cluster_id, iq_local_id, force_virt}` |

> **Design B (2026-09-26, ADR 0042) — new entry fields:** `sq_snap` = the SQ's monotone per-thread allocation counter at this load's dispatch (the age-key operand of the store→load violation scan, replacing the retired `youngest_older_store_sq_idx` hold pointer); `older_stores_scanned` = the materialised load-side selector bit (True iff every store older than this load has completed translation), re-derived each cycle in `up_process` from the committed SQ watermark `state_sq_oldest_unscanned[tid]` (`bit = watermark == -1 or sq_snap <= watermark`), cleared on every insert; it gates the commit hold and is the functional selector of the violation scan (§3.3); `sre_id` = the load's SRE id, persisted so both violation fire sites can name the invalidated load's epoch to IEW/Commit. |

> **Revision (2026-09-30, LSQ refactor):** LQ-entry additions per Q2-2 / bundle-ization: `predicated` (1) — predicated-false short-circuit flag (no DTLB/CAM/D-Cache; `lsq_execute_resp(predicated=True)`); `cluster_id` / `iq_local_id` — completion routing keys carried on the `lsq_execute_resp` bundle (Q2-7) and matched against the §3.13 shift-register slots (chkassert at the 4 completion sites). `size`/`is_lr` are NOT entry fields — read from the pyisa Instruction object at execute (`inst.size`, `inst.opClass`).

> **plan-set 2026-08-13 update (hypervisor):** one new entry field:
>
> | Field        | Width | Description                                                                                                                                                                                                                                                |
> | ------------ | ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
> | `force_virt` | 1     | Hypervisor forced-virtual flag (hlv/hsv). Set at dispatch `insert` (`lq_core_cl.py:730/:755`); carried to the DTLB request so the TB two-stage walker translates this load's access (ADR 0039 §Decision — request-side `LSQToDTLBReq` `force_virt` field). |
>
> The translation-fault descriptor is NOT persisted on the LQ entry — it is returned as `(outcome, fault_val)` from `set_phys_addr` and fired by the parent (see §3.2).  
> | `state_lq_head` | int | Oldest load (commit pointer) |  
> | `state_lq_tail` | int | Next free slot (insert pointer) |  
> | `state_lq_count` | int | Number of valid entries |  
> | `state_violation_valid` | bool | Sticky violation flag (set by violation_check, cleared by violation_ack) |  
> | `state_violator_store_seq` | int | Store seqnum of the violating store |  
> | `state_violator_store_pc` | int | Store PC of the violating store |  
> | `state_violator_load_seq` | int | Load seqnum of the violating load |  
> | `state_violator_load_pc` | int | Load PC of the violating load |  
> | `pending_tlbi_inv[tid]` | bool | TLBI invalidation pending for `tid` (buffered by `tlbi_inv` CalleeIfcCL §1.10; consumed by `@update_ff` to mark entries stale — §3.8). Mirrors top-level spec §2.6. |  
> | `pending_snoop` | tuple/None | Snoop invalidation pending (buffered by `snoop_inv` CalleeIfcCL §1.9; consumed by `up_once_snoop_reexec` §3.7). Carries `(addr, is_resp)`. |

> **ADR 0020 update (2026-07-06):** the following new fields are added to the LQ entry struct (the LQ entry itself is now the replay slot — see "LSQ-owns-re-execution" in CONTEXT.md, LSQ Round 8):
>
> | Field                       | Width                    | Description                                                                                                                                                                                                                                                                                                                                     |
> | --------------------------- | ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
> | `predicted_producer_seqnum` | SeqNumWidth              | The producer store seqnum predicted by StoreSetCL at dispatch-time `insert_load` (LSQ_Block_Spec.md §1.1/§1.12). 0 if no producer was predicted. Used to set the `dependents` bit on the producer SQ entry.                                                                                                                                     |
> | `pending_producers`         | log2(MaxMemDependents+1) | Counter of in-flight predicted producer stores this load is waiting on. Incremented at `insert_load` for each predicted producer; decremented on each `dependents` broadcast from an SQ entry whose bit `lq_idx` is set. When it reaches 0 (and `regs_ready` from first-issue), the LQ entry un-stalls and executes. See §3.6 "Un-stall logic". |
> | `stalled`                   | 1                        | Load is stalled waiting for predicted producer(s) to complete (ADR 0020 dependent-loads mechanism) **OR** waiting on a partial-forwarding stall (LSQ_Block_Spec.md §3.6). Dual-use flag — see note below.                                                                                                                                       |
> | `stalling_store_seq`        | SeqNumWidth              | Store seqnum the load is waiting on. For dependent-loads stall: the predicted producer seqnum. For partial-forwarding stall: the stalling store seqnum (LSQ_Block_Spec.md §3.6). Dual-use field.                                                                                                                                                |
> | `pending_resp`              | 1                        | D-Cache response buffered, awaiting edge commit (mirrors the top-level spec §2.1 field). Set when `dcache_resp` arrives; consumed by `@update_ff`.                                                                                                                                                                                              |
> | `resp_data`                 | DataWidth                | Buffered D-Cache/forwarded load data (mirrors the top-level spec §2.1 field). Written by `dcache_resp`; read by `execute_resp` issue.                                                                                                                                                                                                           |
> | `has_stale_translation`     | 1                        | TLBI invalidated this entry's translation; re-translate before re-issue (ADR 0013, Issue 6; mirrors top-level spec §2.1). Set by `tlbi_inv`; cleared on re-translation.                                                                                                                                                                         |
> | `sqIt`                      | SQIdxW                   | Iterator into sibling SQ — youngest store at load dispatch (`= state_sq_tail` at insert). Mirrors the top-level spec §2.1 `sqIt` field; corresponds to the existing `sq_head` field above (renamed/aliased for consistency with the top-level spec).                                                                                            |
>
> **Dual-use of `stalled`/`stalling_store_seq`:** these fields serve both the ADR 0020 dependent-loads stall (predicted producer not yet executed) and the partial-forwarding stall (LSQ_Block_Spec.md §3.6 — partial overlap with an executing store). In both cases the load is re-triggered internally by the LSQ (no IQ re-issue): the dependent-loads path via the `dependents` broadcast decrement (§3.6); the partial-forwarding path via the stalling store's completion (`storePostSend`/`completeStore` matching `stalling_store_seq`). This consolidates all replay logic inside the LSQ per ADR 0020 decision 5.

> **ADR 0021 update (2026-07-06):** the following new fields are added to the LQ entry struct to support TLBI stale-translation re-translation (C3) and split/unaligned D-Cache access (C10):
>
> | Field            | Width      | Description                                                                                                                                                                                                                                                                                                                                      |
> | ---------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
> | `vaddr`          | AddrWidth  | Original virtual address from `execute_load` (the pyisa FU `Result.eff_addr` forwarded via WriteBack). **Prerequisite for C3** — re-translation requires the original `vaddr` to re-issue DTLB. Currently `vaddr` is only used at execute time and NOT persisted; ADR 0021 adds it to the entry schema. Mirrors top-level spec §2.1 `eff_vaddr`. |
> | `frag0_data`     | DataWidth  | Buffered D-Cache response data for fragment 0 of a split load. Written when frag0 D-Cache response arrives (tag < `LQSize`); read by the response merge logic (§3.11).                                                                                                                                                                           |
> | `frag0_fault`    | FaultWidth | Fault from frag0 D-Cache response. Tracked separately from `frag1_fault` for partial-fault handling (gem5 `PartialFault`). `frag0_fault` has priority when both fragments fault (lower address).                                                                                                                                                 |
> | `frag0_received` | 1          | Set when frag0 D-Cache response has arrived. Reset to 0 after merge (so a subsequent snoop ReExec can re-issue and re-merge cleanly).                                                                                                                                                                                                            |
> | `frag1_data`     | DataWidth  | Buffered D-Cache response data for fragment 1 of a split load. Written when frag1 D-Cache response arrives (tag ≥ `LQSize + SQSize`).                                                                                                                                                                                                            |
> | `frag1_fault`    | FaultWidth | Fault from frag1 D-Cache response.                                                                                                                                                                                                                                                                                                               |
> | `frag1_received` | 1          | Set when frag1 D-Cache response has arrived. Reset to 0 after merge.                                                                                                                                                                                                                                                                             |
>
> **Split response merging (C10):** when both `frag0_received=1` AND `frag1_received=1`, the merge logic in `up_once_dcache_resp_merge` (§3.11) computes `data = frag0_data | (frag1_data << (frag0_size * 8))`, sets `completed=True`, and sends `execute_resp`. Until both are received, the entry stays in `WaitingSplitResp` FSM state. Partial fault: if either fragment faulted, report the fault (`frag0_fault` has priority — lower address).
>
> **`has_stale_translation` lifecycle (C3):** set by `tlbi_inv` `@update_ff` (§3.8) on entries where the stale filter passes (`eff_addr_valid=1 && !completed=1`); cleared by the D-Cache response handler (§3.11) when the full re-execution completes (DTLB → D-Cache → clear). Matches gem5's `_hasStaleTranslation = false` in `recvTimingResp` ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)). The `has_stale(tid)` method (§1.12) reads this field combinationally to drive the parent's `tlbi_sync_comp` aggregation.

> **ADR 0024 update (2026-07-07):** the following new fields are added to the LQ entry struct (gap report resolution — Decisions 1, 3 + gaps C5, C6):
>
> | Field           | Width            | Description                                                                                                                                                                                                                                                                                                                                                                                                                                            |
> | --------------- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
> | `is_atomic`     | 1                | AMO/atomic flag (Decision 3 — AMO as LQ+SQ pair). Set at dispatch `insert` for AMO loads (AMOADD, AMOSWAP, LR/SC, etc.). An LQ entry with `is_atomic=True` SKIPS the SQ forwarding CAM (§3.2) — the AMO load must read the OLD value from the D-Cache, NOT the new value forwarded from its own paired SQ entry. The paired SQ entry's `non_spec` flag gates execution until commit (atomicity). See "AMO as LQ+SQ pair" in CONTEXT.md (LSQ Round 10). |
> | `inst_list_idx` | InstListIdxWidth | instList entry index of this load (gap C5). Carried from the execute-time `execute(lq_idx, ..., inst_list_idx)` call (§1.1a) and persisted on the entry so `fu_or_lsq_done_idx(inst_list_idx)` can be fired at EVERY load completion (forwarded, D-Cache-responded, split-merge, squashed-bypass). Without this, the IQ's instList leaks memory-instruction entries. See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).        |
> | `squashed`      | 1                | Lazy-squash flag (gap C6). Carried from the execute-time `execute(..., squashed=True)` call. When set, the load short-circuits to completion: skip DTLB/CAM/D-Cache, send `lsq_execute_resp(squashed=True)` + `fu_or_lsq_done_idx(inst_list_idx)`. See §3.12.                                                                                                                                                                                          |

### LQ Entry FSM

`idle → translated → waiting_resp → complete` (single-fragment)  
`idle → translated → waiting_split_resp → complete` (split, ADR 0021 C10)

| State                | Description                                                                                                                                                                                                          |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `idle`               | Entry allocated, awaiting DTLB translation                                                                                                                                                                           |
| `translated`         | PA available (`eff_addr_valid=True`). Continuation triggers forwarding CAM + D-Cache request                                                                                                                         |
| `waiting_resp`       | D-Cache load in flight (no forward); waiting on `dcache_resp`                                                                                                                                                        |
| `waiting_split_resp` | **ADR 0021 (C10):** split D-Cache load in flight — both frag0 and frag1 D-Cache requests issued, waiting for BOTH responses before merge (§3.11). Transitions to `complete` when `frag0_received && frag1_received`. |
| `complete`           | Load data received (forwarded or D-Cache). Entry can be freed                                                                                                                                                        |

> **ADR 0021 update (2026-07-06, C10):** NEW `waiting_split_resp` FSM state. Entered from `translated` when the entry has a `split` field (crosses 4KB page boundary) and Stage C issues two D-Cache requests (§3.10). Exits to `complete` when both fragment responses are received and merged (§3.11). A snoop ReExec (§3.7) on a split load re-enters `waiting_split_resp` after re-issuing both fragment D-Cache requests.

> **Revision (2026-09-30, LSQ refactor):** translation responses commit via the shared DTLB's **multi-slot `translate_result`** (≥ `DTLBPorts` pending result slots/cycle — LSQ_Block_Spec.md §1.6); the LQ VA-probe group issues `DcacheReadPorts`-wide (§1.11). D-Cache responses buffer into a FIFO of depth **`ResponseBufferDepth`** (independent parameter — decoupled from `DTLBPorts` and `SQSize`, LSQ_Block_Spec.md §1.5) drained by the complete/merge paths (§3.5/§3.11).

---

## 3. Functionalities

### 3.1 `insert(seqnum, pc, tid, strictly_ordered)` — Dispatch Insert

1. Compute `lq_idx` combinationally from the current `state_lq_alloc[tid]` tail pointer (the index is `tail` before increment — matches gem5's DynInst.lqIdx pattern).
2. Return `lq_idx` to the caller (IEW stores it in the DynInst for use at execute time).
3. `@update_ff` commits the allocation next cycle: set `valid=True, seqnum, pc, tid, strictly_ordered`. `phys_addr=0, eff_addr_valid=False, fsm=idle`, `size=0, vaddr=0` (filled at execute). Advance `state_lq_alloc[tid]` tail.
4. StoreSet prediction happens in the parent (LSQParentCL queries StoreSetCL `check_inst(pc)`); if a producer store is predicted, the parent sets bit `lq_idx` in the producer SQ entry's `dependents` vector and increments this entry's `pending_producers` (§3.6). For AMO loads, the parent sets `is_atomic=True` (§3.2).

> **ADR 0024 (Decision 1):** `insert` does NOT take `size`/`vaddr`/`sq_head` — those arrive at execute time via `execute` (below). The prior signature `insert(seqnum, size, sq_head, pc, strictly_ordered)` is superseded. See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

### 3.1a `execute(lq_idx, vaddr, tid, predicated, cluster_id, iq_local_id, inst_list_idx, squashed)` — Load Execute (ADR 0024 Decision 1 + Q2-2)

1. Look up the entry at the dispatch-allocated `lq_idx` (no allocation — happened at `insert`).
2. Capture `vaddr, inst_list_idx, predicated, cluster_id, iq_local_id` into the entry (§2 schema). Set `squashed` flag if passed. `size` is read from the pyisa Instruction object (`inst.size` — decode-scope metadata, not an execute wire); `is_lr`/`is_sc` are derived from `inst.opClass` (Q2-2, 2026-09-30).
3. If `squashed=True`: short-circuit to completion (§3.12) — skip DTLB/CAM/D-Cache, send `lsq_execute_resp(squashed=True)` + `fu_or_lsq_done_idx(inst_list_idx)`.
4. Otherwise: trigger DTLB translation request (via parent `parent_translate_req` or sub-block `translate_req` on TLBI re-translation). On DTLB response, `set_phys_addr` (§3.2) runs the forward/violation/D-Cache continuation.

> **ADR 0024 (Decision 1):** the execute-time method is renamed from the prior `insert(seqnum, size, ...)` to `execute`. It takes the dispatch-allocated `lq_idx` (echoed from the DynInst) and skips allocation. `inst_list_idx` is persisted (§2) so `fu_or_lsq_done_idx` can fire at every completion (gap C5). `squashed` carries the lazy-squash flag (gap C6).

### 3.2 `set_phys_addr(idx, phys_addr, fault=0, is_frag1=False, l1_hit=False)` — DTLB Translation Complete

Returns `(outcome, fault_val)` to the parent; the parent fires the side effects (fault bundles, `fu_real_complete`, `sb_setReg`, `fu_nack`, L2 push — `lsq_parent_cl.py:1823-1862`).

1. **On translation fault** (outcome=`fault_complete`): complete the load WITH the fault and skip D-Cache access. The parent fires a fault-carrying `lsq_execute_resp` (`create_load(..., fault_info=fault_val)`, is_async=False) so the ROB traps — ADR 0039 F3 (mtval = faulting VA), plus `fu_real_complete` + `sb_setReg` (ADR 0033 §9/§10 LDA completion). For split loads, the combined per-fragment outcome is computed from the committed fragment state (`fault` if the current fragment faulted, else the other fragment's fault — `lq_core_cl.py:794-817`).
2. **On success** (outcome=`ok`): set `state_lq[idx].phys_addr = phys_addr, eff_addr_valid=True, fsm=translated`.
3. Continuation: call `forward_query` to SQStoreCL — **EXCEPT** when `state_lq[idx].is_atomic=True` (see ADR 0024 note below)
4. If forward hit: set `data, completed=True`, send `lsq_execute_resp`
5. If forward miss: send `dcache_req` to D-Cache
6. If forward partial: stall (retry next cycle)
7. `force_virt` (set at insert, §2) is carried through to the DTLB request so the TB two-stage walker translates this load's access (ADR 0039).

> **ADR 0024 (Decision 3 — AMO as LQ+SQ pair, 2026-07-07):** LQ entries with `is_atomic=True` SKIP the SQ forwarding CAM (`forward_query` is not called in step 2). An AMO instruction allocates BOTH an LQ entry (for the read/old value) AND an SQ entry (for the write/new value) at dispatch. The AMO load must read the OLD value from the D-Cache — if it forwarded from its own paired SQ entry, it would read the NEW value (correctness violation). The `is_atomic` flag is checked in the `set_phys_addr` continuation (and in `up_once_load_translated` Stage B, §3.10) before issuing `forward_query`; when set, the load proceeds directly to Stage C (D-Cache request) with the PA. The paired SQ entry's `non_spec` flag gates the store write until commit (atomicity). No dual-response mechanism needed — two separate entries, two separate responses. See "AMO as LQ+SQ pair" in CONTEXT.md (LSQ Round 10).
>
> Multi-core atomicity is a known limitation (requires D-Cache AMO support for true atomicity; the LSQ TSO ordering provides single-core correctness).

### 3.3 `violation_check(store_pa, store_size, lq_head, store_seqnum, store_pc, tid, store_sq_alloc, store_canwb)` — Violation Detection

1. Scan the **full per-thread LQ range** with `valid`/`tid` guards (skip holes). Ring index order is **not** program order, so the scan does not walk from `lq_head`; `lq_head` (the store's SQ index) is dead for the bounds.
2. Skip entries with `eff_addr_valid=False` or `strictly_ordered=True`. **Do NOT filter on `completed`** — matching the code and LSQ §3.4 Stage C: any valid younger load overlapping the store is a violator and triggers a full squash+refetch (a not-yet-completed load is conservatively included; recovery re-fetches and re-executes it). *(This supersedes the earlier “completed loads only” claim, which was inconsistent with the code — see the ADR 0042 / plan §7 note.)*
3. **Selector (Design B, ADR 0042 correction) — the load-side bit, not the store's `canWB`:** read the entry's materialised `older_stores_scanned` bit.
   - **Bit SET:** every store older than the load has completed translation, so the store scanning now (it is translating) cannot be older than the load — the load is OLDER and cannot be a violator. **Skip WITHOUT comparing snapshots.** This is what makes the packed 6-bit key exact: these lingering loads are the large/negative-distance ones.
   - **Bit UNSET:** some store `O` older than the load (`sq_alloc(O) < sq_snap`) is un-translated, hence cannot complete, hence cannot pop, hence is resident; the SQ frees in order so the live set is a contiguous allocation-order window of length `≤ SQSize` with `head ≤ sq_alloc(O) < sq_snap`; the scanning store is resident (it is uncommitted), so `store_alloc − sq_snap < SQSize`; every store between them is younger than the uncommitted scanning store, hence live, so `sq_snap − store_alloc < SQSize`. The gap is thus `< SQSize` in **both** directions and only there is the entry a candidate, iff `d_sq = entry.sq_snap − store_sq_alloc ≥ 1`. The two-sided distance-bound assert (`−SQSize < d_sq < SQSize`) applies to exactly these compared (bit-unset, uncommitted-store) candidates.  
     Equal/lower-snapshot entries are committed or the AMO's own paired LQ entry. The retired seqnum compare survives only as a raising checker, evaluated for **every** valid candidate (bit set or not); a bit-SET entry's seqnum verdict must agree (bit set ⇒ older ⇒ `seqnum(L) < seqnum(S)`).
4. Compare PA ranges for overlap
5. On match: set `state_violation_valid=True`, store `{store_seq, store_pc, load_seq, load_pc}`, send `violation_signal(tid, load_seq, load_pc, load_rob_idx, load_sre_id)`
6. **Oldest-wins = the minimum age key**: among overlapping candidates, the one with the smallest `sq_snap` is the violator (`min(sq_snap)`), not a positional first-match.

### 3.4 `violation_ack(tid)` — Violation Ack

1. Clear `state_violation_valid = False`

### 3.5 `dcache_resp(tag, data, fault)` — D-Cache Response

1. Set `state_lq[tag].data = data, completed = True`
2. Send `lsq_execute_resp(seqnum, data, fault)` to WriteBack
3. Send `fu_or_lsq_done_idx(inst_list_idx)` to IQ (gap C5) — releases the instList entry. `inst_list_idx` is read from `state_lq[tag].inst_list_idx` (§2), persisted at execute time (§1.1a).

> **ADR 0024 (gap C5 — fu_or_lsq_done_idx at every completion, 2026-07-07):** the LSQ MUST call `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access completion — forwarded loads, D-Cache responses, store execute, AMO execute, split-load merges, predicated-false, and squashed-bypass. The `inst_list_idx` is carried from the execute-time request (stored on the LQ entry, §2). Without this, the IQ's instList leaks memory-instruction entries (Commit no longer walks instList). See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).

### 3.6 Un-stall logic (ADR 0020 — dependent-loads, refined ADR 0024)

> **ADR 0020 update (2026-07-06):** NEW functionality. On receiving a `dependents` bit-vector broadcast from SQStoreCL (when an SQ entry reaches the `executed` state — data + PA valid), LQCoreCL un-stalls predicted-dependent loads. This is the LQ-side counterpart of [SQStoreCL\_SubBlock\_Spec.md](SQStoreCL_SubBlock_Spec.md) §3.8 "Dependent-loads broadcast". See LSQ_Block_Spec.md §1.12 and "Dependent-loads bit vector" in CONTEXT.md (LSQ Round 8).

> **ADR 0024 update (2026-07-07 — Decision 3, Round 10 refined):** the broadcast is received via the `dependents_update(sq_idx, dependents)` CalleeIfcCL (§1.13) — the LQ-side counterpart of SQStoreCL's `dependents_broadcast` CallerIfcCL (SQStoreCL §1.13). The `dependents` argument is a `Bits[LQSize]` vector in the **global LQ index space**. LQCoreCL AND-matches each LQ index against the vector; each LQ entry with its bit set decrements its `pending_producers` counter. When `pending_producers` reaches 0 (and `regs_ready` from first-issue), the LQ entry un-stalls and **triggers DTLB**. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). See "Dependent-loads broadcast (refined)" in CONTEXT.md (LSQ Round 10).

**Trigger:** `dependents_update(sq_idx, dependents)` CalleeIfcCL called by SQStoreCL (§1.13), carrying `(sq_idx, dependents_bitvector)`.

**Pseudo-code:**

```
# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_dependents_unstall(sq_idx, dependents_bv):
    # AND-match each LQ index against the broadcast bit vector.
    for lq_idx in range(LQSize):
        if dependents_bv & (1 << lq_idx):
            # This LQ entry was predicted dependent on this store.
            # Clear the bit in the SQ entry's dependents vector (so the
            # store doesn't re-wake it), and decrement the LQ entry's
            # pending_producers counter.
            next_sq_dependents[sq_idx] = state_sq[sq_idx].dependents & ~(1 << lq_idx)
            if state_lq[lq_idx].pending_producers > 0:
                next_lq_pending_producers[lq_idx] = state_lq[lq_idx].pending_producers - 1
            # When pending_producers reaches 0 (and regs_ready from first-issue),
            # un-stall the LQ entry and execute.
            if next_lq_pending_producers[lq_idx] == 0 and state_lq[lq_idx].stalled:
                next_lq_stalled[lq_idx] = 0
                next_lq_stalling_store_seq[lq_idx] = 0
                # Re-trigger load execution: re-run Stage B (forward CAM, since
                # the producer store is now executed and may forward) / Stage C
                # (D-Cache req) from saved entry state. This is the LSQ-owned
                # re-execution — no IQ re-issue (ADR 0020 decision 5).
                trigger_load_reexec(lq_idx)
```

**Notes:**

- **Multiple producers:** an LQ entry's bit may be set in multiple SQ entries' `dependents` vectors; `pending_producers` tracks how many are still in-flight. Each broadcast decrements the counter; the LQ entry un-stalls only when the counter reaches 0.
- **Un-stall re-executes the forward CAM:** once the predicted producer has reached `executed` (data + PA valid), the load re-runs Stage B (SQ CAM forward search). If the producer fully covers the load, it forwards (no D-Cache port consumed); otherwise the load proceeds to Stage C (D-Cache req). This matches the normal `set_phys_addr` continuation (§3.2) but is triggered by the dependent-loads broadcast instead of DTLB completion.
- **Dual-use with partial-forwarding stall (LSQ_Block_Spec.md §3.6):** the `stalled`/`stalling_store_seq` fields are also used for the partial-forwarding stall (when a younger store partially overlaps and the load must wait for the stalling store to complete). Both stall types are un-stalled internally by the LSQ — the dependent-loads path via the broadcast decrement (above); the partial-forwarding path via `storePostSend`/`completeStore` matching `stalling_store_seq`. No IQ re-issue in either case (ADR 0020 decision 5).
- **`regs_ready` gating:** the LQ entry un-stalls only when `pending_producers == 0` AND the source operands are ready (the first-issue from the IQ captured `regs_ready`). If `regs_ready` is not yet set (rare — the IQ issued before the operands were ready, which shouldn't happen since the IQ gates on scoreboard), the entry waits in `stalled` until the operands arrive.

### 3.7 `snoop_inv(addr, is_resp)` — Snoop ReExec (ADR 0021 C4)

> **ADR 0021 update (2026-07-06, C4):** NEW functionality. The existing `snoop_inv` CalleeIfcCL only set `possible_load_violation=True` (ADR 0016 load-on-load violation prep). ADR 0021 adds the ReExec path: on match, the LQ re-executes the load by clearing `completed` and re-issuing `dcache_load_pa_req` with the **existing** PA (NO DTLB re-trigger). This is the LQ-side counterpart of [LSQ\_Block\_Spec.md](LSQ_Block_Spec.md) §1.7 and §5.4. Builds on ADR 0020 (LSQ-owns-re-execution).

**Trigger:** `snoop_inv` CalleeIfcCL called by D-Cache; buffers to `pending_snoop`.

**Pseudo-code:**

```
# Layer 1 — CalleeIfcCL method (buffers only)
def snoop_inv(addr, is_resp=False):
    pending_snoop = (addr, is_resp)

# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_snoop_reexec():
    if pending_snoop is None: return
    (addr, is_resp) = pending_snoop
    block_addr = addr & ~(CacheBlockSize - 1)
    block_end  = block_addr + CacheBlockSize - 1
    force_squash_per_tid = [False] * MaxThreads   # TSO force-squash latch
    for sn_idx in range(LQSize):
        sn_entry = state_lq[sn_idx]
        if not sn_entry.valid or not sn_entry.eff_addr_valid:
            continue
        if sn_entry.completed:
            continue   # committed loads NOT scanned (already popped by commit_loads)
        # ADR 0021 (C10) Snoop scan fix for split loads: check BOTH
        # frag0_paddr and frag1_paddr ranges against the snoop address.
        # (Previously only checked phys_addr + size which is WRONG for split.)
        hit = False
        if sn_entry.split is not None:
            f0_s = sn_entry.split.frag0_paddr
            f0_e = sn_entry.split.frag0_paddr + sn_entry.split.frag0_size - 1
            f1_s = sn_entry.split.frag1_paddr
            f1_e = sn_entry.split.frag1_paddr + sn_entry.split.frag1_size - 1
            if (f0_s <= block_end and block_addr <= f0_e) or \
               (f1_s <= block_end and block_addr <= f1_e):
                hit = True
        else:
            sn_ls = sn_entry.phys_addr
            sn_le2 = sn_entry.phys_addr + sn_entry.size - 1
            if sn_ls <= block_end and block_addr <= sn_le2:
                hit = True
        if not hit:
            # TSO force-squash: once one hit is found in a thread, all
            # younger same-tid loads get ReExec'd even if their PA doesn't
            # overlap (TSO memory ordering — younger loads must re-execute
            # to preserve global ordering).
            if force_squash_per_tid[sn_entry.tid]:
                hit = True
            else:
                continue
        # ReExec: clear completed, re-issue D-Cache with existing PA (NO DTLB).
        next_lq_completed[sn_idx] = 0
        # Re-issue D-Cache request with existing PA — for split loads, both
        # fragments are re-issued (see §3.10 split access path).
        if sn_entry.split is not None:
            dcache_load_pa_req(sn_entry.split.frag0_paddr,
                               sn_entry.split.frag0_size, sn_entry.seqnum,
                               tag=sn_idx)
            dcache_load_pa_req(sn_entry.split.frag1_paddr,
                               sn_entry.split.frag1_size, sn_entry.seqnum,
                               tag=sn_idx + LQSize + SQSize)
            next_lq_fsm[sn_idx] = WaitingSplitResp
            # Reset fragment-received flags for the re-merge
            next_lq_frag0_received[sn_idx] = 0
            next_lq_frag1_received[sn_idx] = 0
        else:
            dcache_load_pa_req(sn_entry.phys_addr, sn_entry.size,
                               sn_entry.seqnum, tag=sn_idx)
            next_lq_fsm[sn_idx] = WaitingResp
        next_lq_possible_load_violation[sn_idx] = 1
        # TSO force-squash latch: set once first hit found in this thread.
        if needsTSO:
            force_squash_per_tid[sn_entry.tid] = True
        # LL/SC: if matching load has is_lr flag, clear reservation. The
        # reservation lives on SQStoreCL — signal via CallerIfcCL or parent.
        # (state_reservation_valid[tid] = 0 — equivalent of gem5
        # handleLockedSnoopHit.)
        if sn_entry.is_lr:
            ll_sc_clear_reservation(sn_entry.tid)   # CallerIfcCL → SQStoreCL/parent
    pending_snoop = None
```

**Notes:**

- **NO DTLB re-trigger** — snoop only invalidates the cache line, not the translation. The LQ entry already holds `phys_addr` from the prior DTLB translation. (Exception: DVM/TLBI operations that invalidate translations DO require DTLB re-trigger — that's C3, §3.8/§3.9.)
- **Committed loads NOT scanned** — committed loads are already popped from the LQ by `commit_loads`. A snoop arriving after commit is a normal coherence event, not a violation (the load globally ordered before the snoop-triggering store). Verified against gem5 `checkSnoop` ([lsq\_unit.cc:458-478](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L458)).
- **TSO force-squash** — once one hit is found in a thread, set `force_squash=True` for the rest of the iteration — all younger same-tid loads get ReExec (clear `completed`, re-issue D-Cache). This preserves TSO memory ordering.
- **`is_resp` informational only** — distinguishes standalone snoop from ReadRespWithInvalidate piggyback; LQ scan logic is identical for both. No functional branching on `is_resp`.
- **LL/SC clear** — if matching load has `is_lr` flag, clear `state_reservation_valid[tid]` (handles gem5 `handleLockedSnoopHit` equivalent). Reservation lives on SQStoreCL — signal via CallerIfcCL or parent.
- **Difference from gem5** — gem5 sets a `ReExec` fault on the snooped load ([lsq\_unit.cc:501](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L501)), which re-executes the entire instruction including DTLB because gem5's pipeline cannot distinguish "PA still valid" from "need full re-exec". The LSQ-owns-re-execution model is more efficient — it skips DTLB and only re-issues the D-Cache request.

### 3.8 `tlbi_inv(tid)` — TLBI Stale Mark (ADR 0021 C3)

> **ADR 0021 update (2026-07-06, C3):** NEW functionality. On TLBI shootdown, the parent forwards `tlbi_inv(tid)` to LQCoreCL; `@update_ff` marks all in-flight entries for `tid` as stale. This is the LQ-side counterpart of [LSQ\_Block\_Spec.md](LSQ_Block_Spec.md) §1.9. Partially supersedes ADR 0013 (clarifies full-flush scope, eager re-translation, sub-block ownership).

**Trigger:** `tlbi_inv` CalleeIfcCL called by parent (forwarded from TLBI controller); buffers to `pending_tlbi_inv[tid]`.

**Pseudo-code:**

```
# Layer 1 — CalleeIfcCL method (buffers only)
def tlbi_inv(tid):
    pending_tlbi_inv[tid] = True

# Layer 5 — @update_ff (only site that mutates state_lq.has_stale_translation)
def up_ff_tlbi_stale_mark():
    for tid in range(MaxThreads):
        if not pending_tlbi_inv[tid]: continue
        for idx in range(LQSize):
            entry = state_lq[idx]
            if not entry.valid: continue
            if entry.tid != tid: continue
            # Stale filter (matches gem5 markAsStaleTranslation):
            #   !Complete && !Discarded && TranslationStarted
            #   → eff_addr_valid=1 && !completed=1
            if entry.eff_addr_valid and not entry.completed:
                next_lq_has_stale_translation[idx] = 1
                next_lq_eff_addr_valid[idx]        = 0   # force re-translation
                next_lq_completed[idx]             = 0   # force re-execution
        pending_tlbi_inv[tid] = False
```

**Notes:**

- **Full flush only** — `tlbi_inv(tid)` marks all in-flight entries for `tid` as stale, matching gem5's `startStaleTranslationFlush` ([lsq\_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)). No addr-range filtering. RISC-V SFENCE.VMA ranged flush is handled by the TLBI controller (future spec) — it broadcasts full-flush `tlbi_inv` regardless of range.
- **Stale filter** — only entries with `eff_addr_valid=1 && !completed=1` (translation started, not yet D-Cache-responded) are marked stale. Matches gem5's `markAsStaleTranslation` filter (`!Complete && !Discarded && TranslationStarted`, [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)). Entries that have already completed (`completed=1`) are not marked stale — their data is final.
- **Clear `eff_addr_valid` and `completed`** — when marked stale, the entry's `eff_addr_valid` is cleared (so downstream CAMs/snoops skip it) and `completed` is cleared (so the entry is re-executable). The stale flag drives the eager re-translation scan (§3.9).

### 3.9 `up_once_tlbi_stale_scan` — Stale Re-translation (ADR 0021 C3)

> **ADR 0021 update (2026-07-06, C3):** NEW `@update_once` block. Each cycle, scans the LQ for entries with `has_stale_translation=1` and re-issues DTLB translation via the sub-block's `translate_req` CallerIfcCL (§1.11). Eager re-translation — not lazy/on-next-access. Stale flag is cleared only after the D-Cache response arrives (full re-execution: DTLB → D-Cache → clear), matching gem5's `_hasStaleTranslation = false` in `recvTimingResp` ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)).

**Trigger:** `@update_once` (combinational; runs each cycle).

**Pseudo-code:**

```
# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_tlbi_stale_scan():
    for idx in range(LQSize):
        entry = state_lq[idx]
        if not entry.valid: continue
        if not entry.has_stale_translation: continue
        # Eager re-translation: re-issue DTLB with the entry's stored vaddr.
        # The translate_req CallerIfcCL wires to dtlb_probe.translate_req.
        # Tag = lq_idx (reuse DTLB tag scheme — same as initial translation).
        translate_req(idx, entry.vaddr, entry.tid)   # CallerIfcCL → DTLB probe
        # The DTLB response will arrive asynchronously; @update_ff will set
        # eff_addr_valid=1, fsm=Translated. The up_once_load_translated
        # continuation then re-runs Stage B/C (forward CAM + D-Cache req)
        # using the NEW PA. When the D-Cache response arrives, the dcache_resp
        # handler clears has_stale_translation=0 (full re-execution complete).
```

**Stale flag clearance (in `dcache_resp` handler — §3.11):**

```
# Inside up_once_dcache_resp_merge (or the equivalent @update_once handler):
# When a D-Cache response arrives for an entry with has_stale_translation=1,
# the full re-execution is complete (DTLB → D-Cache → clear). Clear the flag.
if state_lq[tag].has_stale_translation:
    next_lq_has_stale_translation[tag] = 0
    next_lq_completed[tag]             = 1
```

**Notes:**

- **Eager re-translation** — sub-blocks actively scan for stale entries each cycle and re-issue DTLB immediately (not lazy/on-next-access). Lazy re-translation was rejected because the sync barrier may stall forever if no one re-accesses the stale entry.
- **Sub-block owned** — LQCoreCL owns the `has_stale_translation` flag, scan logic, and re-translation requests. Parent only forwards `tlbi_inv` to both sub-blocks and aggregates `tlbi_sync_comp`.
- **Sync barrier** — parent asserts `tlbi_sync_comp(tid)` (CallerIfcCL → TLBI controller) when both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False`. The `has_stale(tid)` method (§1.12) is a combinational read of `state_*`.
- **Prerequisite** — LQ entries must persist `vaddr` (the original virtual address from execute_load). See §2 — `vaddr` field added per ADR 0021.

### 3.10 `up_once_load_translated` — Split D-Cache Access (ADR 0021 C10)

> **ADR 0021 update (2026-07-06, C10):** NEW split D-Cache access path. The existing `up_once_load_translated` issued a SINGLE `dcache_load_pa_req(phys_addr, size, seqnum)` — WRONG for split (should be two requests, one per fragment). ADR 0021 adds the split path: if entry has `split` field (crosses 4KB page boundary), issue TWO D-Cache requests and transition to `WaitingSplitResp` (new FSM state, §2). No forwarding for split (skip Stage B entirely). This is the LQ-side counterpart of [LSQ\_Block\_Spec.md](LSQ_Block_Spec.md) §3.3 split access.

**Trigger:** `@update_once` (combinational); entry FSM == `Translated`.

**Pseudo-code (split path added to `up_once_load_translated`):**

```
# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_load_translated():
    for idx in range(LQSize):
        if state_lq[idx].fsm != Translated: continue
        inst  = state_lq[idx].inst
        tid   = inst.tid
        size  = state_lq[idx].size
        paddr = state_lq[idx].phys_addr

        # ADR 0021 (C10): No forwarding for split loads — skip Stage B
        # entirely if entry has split. Both fragments go to D-Cache via
        # the split Stage C path below. Split loads are rare; D-Cache has
        # committed store data.
        if state_lq[idx].split is None:
            # --- Stage B: SQ CAM forward search (existing logic) ---
            # ... (existing forward_query call + forward hit / stall handling) ...
            if forward_hit:
                # ... (existing forward hit path: complete + execute_resp) ...
                continue

        # --- Stage C: D-Cache load request ---
        if load_ports_free > 0 and not cacheBlocked:
            # ADR 0021 (C10): Split D-Cache access for page-boundary splits.
            if state_lq[idx].split is not None:
                # Issue TWO D-Cache requests — one per fragment.
                # Tag scheme: frag0 tag = lq_idx; frag1 tag = lq_idx + (LQSize + SQSize).
                # (Reuses DTLB tag scheme — parent's dcache_resp handler checks
                # tag >= (LQSize + SQSize) to identify frag1.)
                frag0_pa = state_lq[idx].split.frag0_paddr
                frag0_sz = state_lq[idx].split.frag0_size
                frag1_pa = state_lq[idx].split.frag1_paddr
                frag1_sz = state_lq[idx].split.frag1_size
                frag1_tag = idx + LQSize + SQSize
                dcache_load_pa_req(frag0_pa, frag0_sz, inst.seqnum, tag=idx)
                dcache_load_pa_req(frag1_pa, frag1_sz, inst.seqnum, tag=frag1_tag)
                # Wait for BOTH responses before complete (response merging
                # in up_once_dcache_resp_merge — §3.11).
                next_lq_fsm[idx] = WaitingSplitResp
            else:
                # Existing single-fragment path
                dcache_load_pa_req(paddr, size, inst.seqnum, tag=idx)
                next_lq_fsm[idx] = WaitingResp
        else:
            next_lq_fsm[idx] = Translated   # port unavailable: retry next cycle
```

**Notes:**

- **Port width (2026-09-30, Q1-1):** `dcache_load_pa_req` issues at **`DcacheReadPorts`** (= 3) per cycle — `load_ports_free` is the per-cycle read-port budget (a split load consumes 2). The legacy `LoadPorts=4 / StorePorts=2` defaults are superseded (LSQ_Block_Spec.md §1.5/§7).
- **Page boundary only** — LSQ splits at 4KB page boundaries. Within a page, the D-Cache handles cache-line splits internally (cache controller detail, not LSQ concern). Sufficient for correctness (page-boundary split is the only case where different PAs are needed).
- **No forwarding for split** — split loads skip the SQ CAM `forward_query` entirely (both fragments go to D-Cache). Split loads are rare; forwarding optimization loss is minimal; D-Cache has committed store data.
- **Tag scheme** — reuse DTLB tag scheme: frag0 D-Cache tag = `lq_idx`; frag1 D-Cache tag = `lq_idx + (LQSize + SQSize)`. Parent's `dcache_resp` handler checks `tag >= (LQSize + SQSize)` to identify frag1. Same routing logic as DTLB `translate_result`.
- **`WaitingSplitResp` FSM state** — new state (§2 LQ Entry FSM). The entry stays in `WaitingSplitResp` until BOTH frag0 and frag1 D-Cache responses arrive (response merging in §3.11).

### 3.11 `up_once_dcache_resp_merge` — Split Response Merging (ADR 0021 C10)

> **ADR 0021 update (2026-07-06, C10):** NEW `@update_once` block. When split D-Cache responses arrive (frag0 and frag1 separately), merge the data and fault fields. Set `completed=True` only when BOTH received. Partial fault: one fragment may fault while the other succeeds (track `frag0_fault` / `frag1_fault` separately). Also clears `has_stale_translation` (C3) when the merged response is delivered — this is the only site that clears the stale flag (full re-execution complete).

**Trigger:** `@update_once` (combinational); runs each cycle to drain pending D-Cache responses.

**Pseudo-code:**

```
# Layer 2-4 — @update_once (combinational; reads committed state_*)
def up_once_dcache_resp_merge():
    for (tag, data, fault) in pending_dcache_resp.drain():
        if tag >= (LQSize + SQSize):
            # frag1 response arrived
            lq_idx = tag - (LQSize + SQSize)
            next_lq_frag1_data[lq_idx]      = data
            next_lq_frag1_fault[lq_idx]     = fault
            next_lq_frag1_received[lq_idx]  = 1
        elif tag < LQSize:
            # frag0 response arrived (or non-split load response)
            lq_idx = tag
            if state_lq[lq_idx].split is None:
                # Non-split load: existing single-fragment path
                next_lq_data[lq_idx]      = data
                next_lq_completed[lq_idx] = 1
                next_lq_fsm[lq_idx]       = Complete
                execute_resp(state_lq[lq_idx].seqnum, tid, is_load=1,
                             fault, result=data, forwarding_valid=0)
                #  release instList entry alongside execute_resp
                fu_or_lsq_done_idx(state_lq[lq_idx].inst_list_idx)
                # ADR 0021 (C3): clear stale flag if set (full re-execution complete)
                if state_lq[lq_idx].has_stale_translation:
                    next_lq_has_stale_translation[lq_idx] = 0
                continue
            # Split frag0 response
            next_lq_frag0_data[lq_idx]      = data
            next_lq_frag0_fault[lq_idx]     = fault
            next_lq_frag0_received[lq_idx]  = 1
        # Check if both fragments received (split load completion)
        if state_lq[lq_idx].split is not None and \
           next_lq_frag0_received[lq_idx] and next_lq_frag1_received[lq_idx]:
            # Merge data: frag0_data | (frag1_data << (frag0_size * 8))
            frag0_sz = state_lq[lq_idx].split.frag0_size
            merged_data = next_lq_frag0_data[lq_idx] | \
                          (next_lq_frag1_data[lq_idx] << (frag0_sz * 8))
            # Partial fault: if either fragment faulted, report the fault.
            # frag0_fault has priority (lower address).
            if next_lq_frag0_fault[lq_idx] != NoFault:
                merged_fault = next_lq_frag0_fault[lq_idx]
            else:
                merged_fault = next_lq_frag1_fault[lq_idx]
            next_lq_data[lq_idx]      = merged_data
            next_lq_completed[lq_idx] = 1
            next_lq_fsm[lq_idx]       = Complete
            # Reset fragment-received flags for next re-execution (snoop ReExec)
            next_lq_frag0_received[lq_idx] = 0
            next_lq_frag1_received[lq_idx] = 0
            execute_resp(state_lq[lq_idx].seqnum, tid, is_load=1,
                         merged_fault, result=merged_data, forwarding_valid=0)
            #  release instList entry alongside execute_resp
            fu_or_lsq_done_idx(state_lq[lq_idx].inst_list_idx)
            # ADR 0021 (C3): clear stale flag if set (full re-execution complete)
            if state_lq[lq_idx].has_stale_translation:
                next_lq_has_stale_translation[lq_idx] = 0
```

**Notes:**

- **Response tag routing** — frag0 tag < `LQSize`; frag1 tag ≥ `LQSize + SQSize`. Parent's `dcache_resp` handler routes based on tag (same as DTLB `translate_result` routing).
- **Partial fault** — one fragment may fault while the other succeeds (gem5 `PartialFault`). Track `frag0_fault` / `frag1_fault` separately. `frag0_fault` has priority (lower address) when both fault.
- **Merge formula** — `data = frag0_data | (frag1_data << (frag0_size * 8))`. The shift aligns frag1 to the high bytes.
- **Stale flag clearance** — when the merged response is delivered, clear `has_stale_translation` if set (the full re-execution: DTLB → D-Cache → clear is complete). This is the only site that clears the stale flag (matches gem5's `_hasStaleTranslation = false` in `recvTimingResp`, [lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)).
- **Reset fragment flags** — after merge, reset `frag0_received` / `frag1_received` to 0 so a subsequent snoop ReExec (§3.7) can re-issue and re-merge cleanly.

### 3.12 Squashed-bypass path (ADR 0024 — gap C6)

> **ADR 0024 (gap C6 — Squashed-bypass path, 2026-07-07):** when the IQ issues a load with `squashed=True` (detected at issue time per lazy squash — pyisa ADR 0002), the LSQ skips ALL memory access (DTLB, CAM, D-Cache, AMO RMW, LR/SC) and short-circuits to completion. The `squashed` flag is carried on the execute-time `execute(lq_idx, ..., squashed=True)` interface (§1.1a) and persisted on the LQ entry (§2). See "Squashed-bypass path" in CONTEXT.md (LSQ Round 10).

**Trigger:** `execute(lq_idx, ..., squashed=True)` — the `squashed` arg is True.

**Flow:**

1. Set `state_lq[lq_idx].squashed = True` (§2).
2. Skip DTLB translation, SQ CAM `forward_query`, D-Cache request.
3. Send `lsq_execute_resp(seqnum, data=0, fault=0, squashed=True)` to WriteBack (WriteBack skips PhysRegFile write + Scoreboard + IEWControl signaling, but still calls `wakeDependents` to propagate wakeup — matches the architectural invariant "squashed instructions still wake dependents to avoid deadlock").
4. Send `fu_or_lsq_done_idx(inst_list_idx)` to IQ (releases the instList entry — without this the instList leaks; gap C5).
5. Mark the LQ entry for early release (it does not go through the normal commit path).

> **Note:** the LQ entry allocated at dispatch is NOT walked back on squash — the lazy-squash model leaves it in place; the squashed-bypass path simply completes it without side effects. `fu_or_lsq_done_idx` MUST be called (gap C5) so the IQ releases the instList entry — squashed completions are not exempt. See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).

> **Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix — normative; twin text in [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md):** an AMO is ONE instruction with an LQ half and an SQ half sharing one ROB entry. (a) For `is_atomic` SQ halves, the writeback-eligibility self-notification ("store executed" / `create_store_bypass`) MUST NOT fire before the RMW handshake (`set_amo_data` → `amo_data_ready`) has landed — an AMO never self-reports executed prematurely, and its ROB entry must not retire on such a notification. (b) If the LQ half takes this squashed-bypass path (§3.12), the paired SQ half resolves **the same way**: no memory effect, no writeback, entry released, `storesToWB` credited back — a squashed AMO is all-or-nothing. (c) Wedge invariant: every surviving `is_atomic` SQ entry reaches `amo_data_ready` **exactly once** (handshake or pair-kill), so the writeback engine's `is_atomic and not amo_data_ready` gate can never wait forever. **Fork guard (stop-rule):** the lazy-squash contract (pyisa ADR 0002) is `squashed=True ⇔ dead`; if a fixer finds a dead entry surviving the ROB walkback or a LIVE entry carrying `squashed=True`, that is a different defect — stop and report.

### 3.13 L1/L2 Speculation Shift Registers (ADR 0033 §12 Q15/Q16, D4 amendment)

> **ADR 0033 §12 (Q15/Q16), extended by the D4 fix (commit `c7b5e8759f`):** loads use two sequential **speculation stages** whose early-complete-ack timing is enforced by **shift registers** (latency-info pipelines), not a global cycle counter. The mechanism lives in ADR 0033 §12; this subsection documents its LQCore-facing surface. `cfg_L1_HIT_LAT` / `cfg_L2_HIT_LAT` are compile-time parameters (`lq_core_cl.py`).

**Purpose:** a load fires `fu_early_complete` **before** its result is known (speculative wakeup), hiding the wakeup→ReadOperand latency. The shift register delays the fire by exactly `LAT - ISS_LAT`; the consumer's ReadOperand phase begins at `early + WAKE_LEAD = early + ISS_LAT + 1` (ADR §20 G-61, :367 form), one cycle past the predicted data arrival — the ruled `+1` cost on the early path. The shift depth `LAT − ISS_LAT` is unchanged by §20 G-61.

**Two stages (ADR 0033 §12):**

- **L1 speculation** — pushed at `T_issue` with `(cluster_id, iq_local_id, seqnum)`; fires early-ack at `T_issue + L1_LAT - ISS_LAT`. If the VA probe returns L1 miss, a NACK undoes the ack.
- **L2 speculation** — entered only after L1 NACK. Pushed at `T_tlb` (when TLB returns PA and the L2 PA read is issued); fires early-ack at `T_tlb + L2_LAT - ISS_LAT`. Sound because `L2_LAT >= L1_LAT`.

**Requirement (ADR §20 G-58, ISS_LAT merge, as amended by §20 G-61):** `ISS_LAT ∈ [1, 3]` (default 2; canonical `params.py` uses 1), `L1_HIT_LAT ∈ [1, 3]`, `L2_HIT_LAT ∈ [4, 20]` (canonical uses 10), with `L1_HIT_LAT ≥ ISS_LAT` (the shift depth `LAT − ISS_LAT` must stay ≥ 0) and `L2_HIT_LAT ≥ L1_HIT_LAT` (automatic within the ranges, since L2 min 4 > L1 max 3). `IQ_WAKE_SELECT_CYCLES` merged into `ISS_LAT`; `WAKE_LEAD = ISS_LAT + 1` (3 at the default, the `+1` being the NACK-guard cycle — ADR §20 G-61). `block_spec_gem5` keeps `IQ_WAKE_SELECT_CYCLES`, untouched.

**Entry payload:** `(cluster_id, iq_local_id, seqnum)` — the seqnum field (D4 amendment) enables **seqnum-mismatch suppression** at pop: the IQ compares the popped `producer_seqnum` against the entry's `seqnum` and drops the early-complete on mismatch, so a stale slot (entry already completed/squashed) cannot wake dependents.

**Lifecycle:**

- **Fire-and-release:** a slot releases when its entry pops (it has fired its early-ack). Entry lifecycle (speculative/NACKed/real-completed) is owned by LQ entry state, not the shift register.
- **Cancel at completion (D4 amendment):** all 4 load-completion paths (split-fragment merge ×2, non-split D-Cache response, forward-hit) call `_cancel_shift_speculation(cluster_id, iq_local_id)` immediately before `lsq_execute_resp(...)`, invalidating the pending slot so a completed load cannot fire a stale early-ack. This generalizes Q16's force-ack-clear (squash path) to normal completion.
- **Cancel at squash (Q16):** squashed loads force-ack immediately (bypassing the shift register) and mark the slot `force_success` (silent pop) — see §"Force-early-complete on squash" in ADR 0033 §12.

**Constraint note:** `U(up_once_force_ack_clear) < U(up_once_l1_shift)` and `< U(up_once_l2_shift)` order the Q16 cancel before the natural pop in the same cycle (`lq_core_cl.py` add_constraints). The 4 completion-path cancels (from `up_process` / `up_once_load_translated`) rely on the seqnum suppression as defense-in-depth for any same-cycle cancel/pop race.

**Consistency check (2026-09-30, Q2-7 bundle-ization):** the shift-register entry payload `(cluster_id, iq_local_id, seqnum)` MUST equal the corresponding `lsq_execute_resp` bundle's routing fields — the bundle (Q2-7) carries `(seqnum, rob_idx, alloc_no, cluster_id, iq_local_id, ...)`. **chkassert** at each of the 4 completion sites: when a live shift-register slot exists for the completing entry, `bundle.cluster_id == slot.cluster_id and bundle.iq_local_id == slot.iq_local_id`; a mismatch means the early-ack would route to a stale IQ entry and is dropped (defense-in-depth — same semantic as the D4 seqnum-mismatch suppression).

---

## 4. Timing

| Operation                                        | Latency                                                                                                                        |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| `insert`                                         | 1 cycle (dispatch) —  returns `lq_idx` combinationally; tail increment committed `@update_ff`                                  |
| `execute`                                        | 1 cycle (execute-time;  captures vaddr/size/inst_list_idx, triggers DTLB)                                                      |
| `set_phys_addr`                                  | 1 cycle (DTLB response) + forwarding CAM (combinational;  skipped when `is_atomic=True`)                                       |
| `violation_check`                                | Combinational (same cycle as store execute)                                                                                    |
| `dcache_resp`                                    | 1 cycle (D-Cache response)                                                                                                     |
| `dependents_unstall`                             | Combinational (same cycle as SQ `executed` broadcast)                                                                          |
| `dependents_update` (ADR 0024 D3)                | Combinational (`dependents_update` CalleeIfcCL AND-match + `pending_producers` decrement; un-stall triggers DTLB)              |
| squashed-bypass load completion (ADR 0024 C6)    | Combinational (short-circuit `execute_resp` + `fu_or_lsq_done_idx`; no DTLB/D-Cache)                                           |
| `tlbi_inv` (stale mark)                          | 1 cycle (`@update_ff` consumes `pending_tlbi_inv[tid]`) — ADR 0021 C3                                                          |
| `up_once_tlbi_stale_scan` (re-translation issue) | Combinational (same cycle as scan; DTLB resp async) — ADR 0021 C3                                                              |
| `has_stale(tid)` (sync barrier poll)             | Combinational (read of `state_*`) — ADR 0021 C3                                                                                |
| `snoop_inv` (ReExec)                             | Combinational (same cycle as snoop; D-Cache resp async) — ADR 0021 C4                                                          |
| Split D-Cache access (frag0+frag1 issue)         | Combinational (2 `dcache_load_pa_req` same cycle); merged response when both arrive (max of fragment latencies) — ADR 0021 C10 |
| Split response merge                             | Combinational (when 2nd fragment response arrives) — ADR 0021 C10                                                              |

---

## 5. Simplifications (TODO)

- Single-thread (MaxThreads=1)
- ~~No split/unaligned load handling~~ **In scope per ADR 0021 C10** — page-boundary split (two-fragment D-Cache access, response merging, no-forward-for-split, per-fragment snoop scan). See §3.10/§3.11. Within-page cache-line splits handled by D-Cache internally.
- ~~No TLBI / stale-translation handling~~ **In scope per ADR 0021 C3** — full-flush `tlbi_inv`, eager re-translation, sub-block-owned stale scan, `has_stale(tid)` sync barrier. See §3.8/§3.9.
- ~~No snoop ReExec~~ **In scope per ADR 0021 C4** — LSQ-owns-re-execution (clear `completed`, re-issue D-Cache, NO DTLB re-trigger), TSO force-squash, LL/SC clear. See §3.7.
- No load-on-load violation scanning (LSQCheckLoads default True, but simplified)
- ~~No strictly-ordered load reschedule~~ **IMPLEMENTED: LSQ-owns-re-execution (ADR 0020)** — strictly-ordered loads poll internally in `fsm='translated'` with `eff_addr_valid=True`, re-checking `local_idx == lq_head` each cycle. The `reschedule_to_iq` CallerIfcCL has been removed.
