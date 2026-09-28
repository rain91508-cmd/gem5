# LSQ — Load/Store Queue Block Specification (CL Model)

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) — LSQ is a datapath sibling of IEW (ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (ADR 0007):** datapath — [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md); shared — [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md); control-plane — [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) (`IQ_Block_Spec.md` and `MemDepUnit_Block_Spec.md` are sub-blocks inside IEW, not LSQ siblings)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **External collaborators:** D-Cache, DTLB (memory subsystem), Commit (Control), IEW Control (squash/drain/retry), StoreSetCL (LSQ sub-block, StoreSet prediction + training), WriteBack (Phase C result routing + in-flight tracking)
> **ADRs:** [0007-iew-control-datapath-split.md](../changes/o3_execute/adr/0007-iew-control-datapath-split.md) — LSQ relocated as IEW datapath sibling (not a child); [0013-full-tlbi-controller.md](../changes/o3_execute/adr/0013-full-tlbi-controller.md) — full TLBI controller integration (`tlbi_inv` / `tlbi_sync_comp`); [pyisa 0002 — Scope Boundary](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) — LSQ consumes pyisa-computed `eff_addr` (from the FU `Result`, forwarded via WriteBack) + Instruction-object decode-scope metadata (`amo_op` / `opClass` / `size` / `fence_pred` / `fence_succ`) for memory operations; LSQ signals `fu_or_lsq_done_idx` to the IQ for instList lifecycle management (§1.10)

The LSQ is the Phase B2 memory-access datapath block, a sibling of IEW, FUPool, ReadOperand, and WriteBack within the O3 Execution subsystem (ADR 0007). IEW is the control plane (Dispatch + IQ + MemDepUnit + IEW Control); the LSQ is a datapath sibling, not a child of IEW. It is instantiated **per thread** as a pair of circular SRAM buffers — the Load Queue (LQ) and the Store Queue (SQ) — and arbitrates the D-Cache/DTLB request/response ports. Loads execute speculatively and out-of-order; stores accumulate data at execute and write the D-Cache only at commit (in program order, serialized by `storeInFlight` under TSO).

> **pyisa FU integration (ADR 0002 — pyisa Scope Boundary):** per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the LSQ consumes the effective address from the pyisa FU's `Result.eff_addr` (computed by the Mem cluster's `AddressCalcFU.compute()` in Phase B, extracted by `extract_results(result)`, and forwarded to the LSQ via WriteBack's `fu_complete_eff_addr` — see [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.2). The LSQ does **not** recompute the EA. Decode-scope metadata required for memory operations is read directly from the pyisa **Instruction object** (carried on `fu_operand` / the execute request, NOT as separate Bits wires): `inst.amo_op` (AMO operation — ADD/SWAP/XOR from funct5), `inst.opClass` (distinguishes `LrOp` vs `ScOp` — `is_lr`/`is_sc`), `inst.size` (access size from funct3), `inst.fence_pred` / `inst.fence_succ` (FENCE predecessor/successor sets). `rs2` (the AMO/SC source operand data) is already present on `fu_operand` as a source-operand data value. The three-way classification of ADR 0002 places memory side effects (AMO RMW, LR/SC reservation, load/store, FENCE ordering) in this LSQ CL spec. The LSQ additionally signals `fu_or_lsq_done_idx` to the IQ (§1.10) so the IQ can release the instList entry once the memory-execute path is complete — this is for instList lifecycle only, NOT for `wakeDependents` (which remains via WriteBack → IQ `wb_wake_seqnum`, ADR 0009).

---

## 1. Interfaces and Signals

All external interfaces are **method-based CL interfaces** (`CalleeIfcCL` = called by others, `CallerIfcCL` = LSQ calls others). Following the CL 5-layer pattern: a `CalleeIfcCL` method only buffers into `pending_*` (Layer 1); persistent LQ/SQ state (`state_*`) is mutated **only** in `@update_ff` (Layer 5); combinational searches (CAM, violation) and external `CallerIfcCL` calls happen in `@update_once` (Layers 2–4). `@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`.

All signals below are shown with symbolic widths. `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`.

### 1.1 IEW Dispatch → LSQ: `insert_load` / `insert_store` (CalleeIfcCL)

Called by IEW dispatch when an instruction is routed to the LSQ (IsLoad→LQ; IsStore/IsAtomic/IsStoreConditional→SQ). The method buffers the request; the actual SRAM write and tail advance commit at the next clock edge.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
> **GAP-4F (2026-07-08):** Legacy table below uses pre-ADR 0024 field names (`inst: DynInst`, `eff_vaddr`, `sqIt`, `flags`). The current implementation uses `(seqnum, tid, pc, mem_size, is_lr, is_atomic, is_sc, ...)` at insert, `(lq_idx/sq_idx, vaddr, data, tid)` at execute, and `sq_head` for the SQ iterator. See ADR 0024 D1/D6 and the annotated notes below for full migration details.
| `insert_load` | `(inst: DynInst, tid)` | `state_lq_count[tid] < LQSize` | `pending_ins_load[tid]` | `@update_ff` writes `state_lq[tail]`, `state_lq_tail++`, `state_lq_count++` |
| `insert_store` | `(inst: DynInst, tid, is_atomic, is_sc)` | `state_sq_count[tid] < SQSize` | `pending_ins_store[tid]` | `@update_ff` writes `state_sq[tail]`, `state_sq_tail++`, `state_sq_count++` |
| `violation_ack` | `(tid)` | always | `pending_violation_ack[tid]` | `@update_ff` clears `state_violation_valid[tid]`, `state_violator_store_seq[tid]`, `state_violator_load_seq[tid]` (and the PC fields in §2.3). Sticky+ack handshake — see ADR 0003. |

> **`violation_ack`** is an IEW Control→LSQ **control** input (not a dispatch insert); it is listed here per the resolution in ADR 0003 / `0001-o3-execute-review-resolutions.md` §7 [C6]. It acknowledges receipt of the sticky `violation` output (§1.4) and clears the held violator payload.

Dispatch-allocated fields captured per entry (Section 2.1). `is_atomic`/`is_sc` are stored on the SQ entry and cause `canWB` to be set at execute time rather than commit time (Section 3.3).

> **ADR 0020 update (2026-07-06):** `insert_load`/`insert_store` additionally perform **StoreSet prediction** at dispatch time. The LSQ queries the StoreSetCL sub-block (§1.11) via `check_inst(pc)` to obtain a predicted producer store seqnum. If a producer is predicted, the LSQ sets bit `lq_idx` in the producer SQ entry's `dependents` bit vector (width `LQSize`, §1.12) and increments the LQ entry's `pending_producers` counter. This replaces the prior IQ→MemDepUnit `insert` path — the LSQ owns prediction directly. See ADR 0020 decisions 1 & 3 and the "LSQ-owns-re-execution" / "Dependent-loads bit vector" glossary terms in CONTEXT.md (LSQ Round 8).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 1 (dispatch-time insert with combinational return):** the `insert_load`/`insert_store` signatures are refined to return the allocated index **combinationally** (the index is the current `state_lq_alloc[tid]`/`state_sq_alloc[tid]` tail pointer; the tail increment itself is still committed by `@update_ff` next cycle). The CL 5-Layer violation is acceptable because the CalleeIfcCL only READS `state_lq_alloc[tid]` (doesn't write it) — the write still happens in `@update_ff`. Same-cycle double-insert is not a concern because dispatch is single-issue per thread. The refined signatures are:
>
> | Method | Refined signature | Returns | `rdy()` |
> |--------|-------------------|---------|---------|
> | `insert_load` | `(seqnum, tid, pc, strictly_ordered=False, is_atomic=False, is_lr=False, is_signed=False, is_data_prefetch=False, force_virt=False, dest_phys_reg=0, is_acquire=False, sq_idx=-1, rob_idx=0, alloc_no=0, dispatch_slot=-1, sre_id=-1) → lq_idx` | allocated `lq_idx` (combinational read of `state_lq_alloc[tid]`) | `state_lq_count[tid] < LQSize` |
> | `insert_store` | `(seqnum, tid, pc, is_atomic=False, mem_size=0, is_sc=False, is_fence_store=False, cache_maintenance=False, cbo_type=0, is_release=False, barrier=False, dest_phys_reg=0, amo_op="", force_virt=False, rob_idx=0, alloc_no=0, dispatch_slot=-1) → sq_idx` | allocated `sq_idx` (combinational read of `state_sq_alloc[tid]`) | `state_sq_count[tid] < SQSize` |
>
> **Design B/C fields (plan-set 2026-09-26, ADR 0042):** `dispatch_slot` is the within-bundle program-order slot (Dispatch's `view_idx`), used to decide same-cycle load/store age in `up_process` (Design C; default `-1` = not supplied, a **hard error** if a genuine same-cycle pair is ever evaluated with it). `sre_id` is the load's SRE id, latched for the store→load and load-on-load violation fire sites so Commit's SRE cancel test can index the load's epoch (Design B; `-1` = not supplied). The SQ entry's own monotone allocation index `sq_alloc` is not an insert argument — it is captured from `state_sq_alloc_count` at insert (§2.2).
>
> IEW stores the returned `lq_idx`/`sq_idx` in the DynInst and passes it to `execute_load`/`execute_store` at execute time. The `inst` DynInst argument on the legacy table above is superseded — the LSQ no longer takes the DynInst at insert; the per-entry `inst`/DynInstPtr is captured at execute via the `inst_list_idx` carried on the execute-time request (§1.2). See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

### 1.2 IQ Issue → LSQ: `execute_load` / `execute_store` (CalleeIfcCL)

Called by the IQ when a memory instruction is issued (all register dependencies resolved (MemDepUnit eliminated per ADR 0020 — LSQ owns memory-dep re-execution)). For LSU instructions the effective address is computed in Phase B by the FU and is passed in; the LSQ performs DTLB translation (Phase B2) and the D-Cache/forwarding access.

> **ADR 0020 update (2026-07-06):** the prior "all register + MemDepUnit dependencies resolved" wording is superseded — the MemDepUnit per-instruction tracking layer is eliminated (ADR 0020 decision 5). The IQ's `mem_deps_ready` scoreboard bit for memory instructions is always 1; the IQ's role for memory instructions is narrowed to (1) source-operand readiness tracking and (2) first-issue trigger via `execute_load`/`execute_store`. Once first-issue happens, the IQ releases the instList entry and the LSQ owns all subsequent re-execution state (the LQ entry itself is the replay slot — see "LSQ-owns-re-execution" in CONTEXT.md, LSQ Round 8).

| Method | Args | `rdy()` | Buffered to | Action site |
|--------|------|---------|-------------|-------------|
| `execute_load` | `(inst, tid, lq_idx, eff_vaddr, size, flags)` | entry FSM == `Idle` && `!stalled[lq_idx]` && **any** `pending_exec_load[p] is None` | `pending_exec_load[LoadPorts]` (per-port slot) | `@update_once`: DTLB req → (on paddr) SQ CAM forward → D-Cache req or forward hit |
| `execute_store` | `(inst, tid, sq_idx, eff_vaddr, size, store_data, flags)` | entry FSM == `Idle` && **any** `pending_exec_store[p] is None` | `pending_exec_store[StorePorts]` (per-port slot) | `@update_once`: DTLB req → (on paddr) write `state_sq_data`/`state_sq_eff_addr` at edge; run violation scan; AMO sets `canWB` at execute. An SC's `canWB` is **RELEASE-ONLY** (lrsc Revision 6) — set by `nonSpecInstReady`→`non_spec_release` at the ROB head, never here and never by `commit_stores` (§3.5). |

`lq_idx`/`sq_idx` are the dispatch-allocated entry indices (echoed back from the DynInst). `eff_vaddr` is the Phase-B effective (virtual) address. The LSQ does **not** compute the EA.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 1 (refined execute-time signatures):** the `execute_load`/`execute_store` signatures are refined to take the dispatch-allocated `lq_idx`/`sq_idx` (NOT `seqnum` for allocation — allocation already happened at `insert_load`/`insert_store`), plus an `inst_list_idx` (carried from the IQ issue path, stored on the LQ/SQ entry for `fu_or_lsq_done_idx` release, §1.10) and a `squashed` flag (lazy-squash bypass, §3.11). The refined signatures are:
>
> | Method | Refined signature | `rdy()` |
> |--------|-------------------|---------|
> | `execute_load` | `(lq_idx, vaddr, size, tid, is_lr=False, inst_list_idx=0, squashed=False)` | entry FSM == `Idle` && `!stalled[lq_idx]` && any `pending_exec_load[p] is None` |
> | `execute_store` | `(sq_idx, vaddr, size, data, tid, inst_list_idx=0, squashed=False)` | entry FSM == `Idle` && any `pending_exec_store[p] is None` |
>
> The `inst` DynInst argument on the legacy table above is superseded — the LSQ sources `seqnum`/`is_llsc`/`mem_acc_predicate`/AMO metadata from the dispatch-allocated entry (populated at `insert_load`/`insert_store`), and `inst_list_idx` is carried explicitly so the IQ can release the instList entry on completion (§1.10). The `flags` argument is folded into the explicit keyword args (`is_lr`, `squashed`) plus the entry's stored flags. See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).

> **`eff_vaddr` source — pyisa ADR 0002:** the effective address carried on `execute_load`/`execute_store` is the pyisa FU's `Result.eff_addr`, computed by the Mem cluster's `AddressCalcFU.compute()` in Phase B and forwarded to the LSQ via WriteBack's `fu_complete_eff_addr` (see [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.2). Decode-scope metadata needed by the LSQ for AMO/LR/SC/FENCE (`inst.amo_op`, `inst.opClass`, `inst.size`, `inst.fence_pred`/`inst.fence_succ`) is read directly from the pyisa Instruction object carried on the `inst` argument (NOT as separate Bits wires — per ADR 0002's three-way classification). See §3.9 (AMO/SC), §3.12 (FENCE). `rs2` for AMO/SC is already present as a source-operand data value on the execute request.

> **Squashed-issue flag (pyisa ADR 0002, lazy squash):** the IQ performs lazy squash detection at issue time (comparing `inst.seqNum` against the per-thread `squash_boundary[tid]` control signal). A memory instruction whose seqnum is younger than the boundary is issued with a `squashed=true` flag (carried in `flags`, or as a dedicated `squashed` arg alongside the existing tuple). On a squashed issue the LSQ bypasses the actual memory access entirely (§3.11) — it sends `fu_complete`/`execute_resp` to WriteBack with `squashed=true` (so WriteBack skips the PhysRegFile write but still calls `wakeDependents`) and `fu_or_lsq_done_idx` to the IQ (so the instList entry is released). This mirrors the FUPool squashed-bypass path ([FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3.2).

> **Multi-issue buffering (Issue 14):** `pending_exec_load`/`pending_exec_store` are **per-port arrays** indexed `[0..LoadPorts-1]` / `[0..StorePorts-1]` (not single-entry scalars), so the IQ may issue up to `LoadPorts`/`StorePorts` memory ops per cycle. The IQ routes each issue to the first free port slot; `rdy()` deasserts for the cycle after the first accept on each slot (the slot is occupied until consumed by `@update_once` then `@update_ff`). `up_once_load`/`up_once_store` iterate over all non-None slots and process them in parallel, subject to `DTLBPorts` (§7). When more execute requests arrive in the same cycle than `DTLBPorts`, the excess remain in `pending_exec_load[p]`/`pending_exec_store[p]` for the next cycle (per-port "consumed" bit gates re-issue). DTLB port arbitration is round-robin by port index within `@update_once` (issue 4.2). This matches the `LoadPorts=2`/`StorePorts=2` defaults (§7); for `Ports==1` the arrays degenerate to scalars.

### 1.3 IEW Control / Commit → LSQ: `commit_loads` / `commit_stores` / `ic_squash` / `ic_drain` (CalleeIfcCL)

> **Source split (ADR 0007):** `commit_loads`/`commit_stores` are called by Commit; `ic_squash`/`ic_drain` are broadcast by IEW Control (the control-plane sibling). All are `CalleeIfcCL` methods that buffer into `pending_*` and commit at `@update_ff`.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `commit_loads` | `(tid, youngest_seqnum, retire_pos)` | always | `pending_commit_load[tid]` | `@update_ff`: pop LQ head entries up to the retiring head's allocation **position** (`retire_pos`; P7/ADR 0010 — a pop with `retire_pos < 0` is a hard error, no seqnum fall-back), additionally held while the entry's materialised `older_stores_scanned` bit is UNSET (some older store is un-scanned — the bit is the complement of `sq_snap <= state_sq_oldest_unscanned[tid]`, §3.10). `youngest_seqnum` is a diagnostic mirror. |
| `commit_stores` | `(tid, youngest_seqnum, retire_pos)` | always | `pending_commit_store[tid]` | `@update_ff`: walk SQ forward, set `state_sq_canWB = 1` for entries up to `retire_pos`, increment `state_storesToWB`. **SC entries (`is_sc`) are EXCLUDED** — an SC's `canWB` is RELEASE-ONLY, set only by `nonSpecInstReady`→`non_spec_release` at the ROB head (lrsc Revision 6). |
| `nonSpecInstReady` | `(seqnum)` | always | `pending_non_spec_ready` | `@update_ff`: clears the `non_spec` stall on the SQ entry matching `seqnum` (atomics / load-acquire / store-release). Replaces the prior IQ→MDU `nonSpecInstReady` path — Commit now signals the LSQ directly (ADR 0020 decision 4). See §1.13. |
| `fence_complete` | `(seqnum)` | always | `pending_fence_complete` | **DELETED per ADR 0041 (implemented 2026-09-26, `c30271d5f5`)** — FENCE anchors an SQ barrier placeholder; see ADR 0041 §6. Historical: `@update_ff`: removes `seqnum` from `loadBarrierSNs`/`storeBarrierSNs` (§1.13), unblocking younger memory ops of matching type. FENCE does NOT allocate an LQ/SQ entry; it is tracked only in the barrier SN sets (moved from MDU per ADR 0020 decision 4). |
| `ic_squash` | `(tid, squashed_seqnum)` | always | `pending_squash[tid]` | `@update_ff`: walk LQ tail→head invalidating entries with `seqNum > squashed_seqnum`; walk SQ tail→head invalidating uncommitted (`canWB==0`) entries, **stop** at first `canWB==1` (committed stores survive). Walks `SquashWidth` entries/cycle. (Renamed from `squash` per ADR 0007; source is IEW Control.) |
| `ic_drain` | `(tid)` | always | `pending_drain[tid]` | `@update_ff`: sets `state_draining[tid]=1`; `@update_once` stops issuing new D-Cache/DTLB requests for `tid`; `drain_done[tid]` (§1.4) asserts when LQ+SQ empty and no in-flight requests. (From IEW Control per ADR 0007.) |

### 1.4 LSQ → WriteBack / IEW Control: `execute_resp` / `violation` / `retry` (CallerIfcCL)

> **Routing split (ADR 0007):** `execute_resp` and `ro_inst_executed` are routed to **WriteBack** (the Phase-C completion sink); `violation`, `load_retry`/`load_block`, `cache_unblocked`, and `squash_complete` are routed to **IEW Control** (the control-plane sibling). `violation_ack` (§1.1) and `ic_squash`/`ic_drain` (§1.3) flow in the reverse direction from IEW Control.

| Method (CallerIfcCL) | Args | Consumer | When asserted (Layer 4 `@update_once`) |
|----------------------|------|----------|------------------------------------------|
| `execute_resp` | `(seqnum, tid, is_load, fault, result, forwarding_valid)` | WriteBack | Load: on forward hit (combinational, `FORWARDING_LATENCY` cycles after `execute_load`) **or** on D-Cache response (async). Store: combinational same-cycle as `execute_store` (address+data captured). AMO: combinational at execute **and** a second async response carrying the old value. Signal-level interface: `lsq_execute_resp_valid`, `lsq_execute_resp_result`, `lsq_execute_resp_fault`, `lsq_execute_resp_seqnum` (SeqNumWidth — needed by WriteBack to CAM its in-flight table per ADR 0007/0009). |

> **ADR 0039 F2 — store translation faults trap (2026-08-14):** a store whose
> translation faults now fires a fault-carrying `lsq_execute_resp` (mirroring
> the LQ `fault_complete` path) so the ROB traps. Previously the SQ's
> `set_phys_addr` marked the faulted store completed/committed with no fault
> bundle — the trap never fired (rv64si-p-dirty/napot depend on store
> page-fault traps). The `fault` payload is the ADR 0039 fault descriptor.
| `ro_inst_executed` | `(seqnum, tid)` | WriteBack | Load/store execute completes — signals WriteBack's in-flight tracking state machine (issued/executed/completed per ADR 0007). |
| `violation_signal` (spec alias `violation`) | `(tid, load_seq, load_pc, load_rob_idx, load_sre_id)` | IEW Control | Same-cycle as store execute when the violation CAM finds a younger overlapping load. **Sticky+ack** (ADR 0003): the signal and its full payload are held asserted from cycle N (detection) until `violation_ack(tid)` is received (§1.1); IEW Control may assert `violation_ack` any cycle after consuming the payload. The **invalidated (younger) load** is the squash target: `load_seq`/`load_pc` are its diagnostic identity (SSIT/LFST training), `load_rob_idx` is the identity anchor for `rob_find` (P1/P7 — 2026-09-25 anchor law), and `load_sre_id` lets Commit's SRE cancel test index the load's own epoch (ADR 0042; `-1` = never supplied is a hard error). Oldest-store-wins arbitration when multiple stores detect violations the same cycle; a second violation on the same thread before `violation_ack` is dropped (not queued). Also drives StoreSet training via LSQ→StoreSetCL (ADR 0017, ADR 0020). |
| `load_retry` | `(seqnum, tid)` | IEW Control | D-Cache NAK, cache not blocked — instructs IQ to re-issue next cycle. |
| `load_block` | `(seqnum, tid)` | IEW Control | D-Cache NAK, cache blocked — IQ holds on blocked list until `cache_unblocked`. |
| `cache_unblocked` | `()` | IEW Control | One-cycle pulse when D-Cache transitions blocked→unblocked. |
| `squash_complete` | `(tid)` | IEW Control | One-cycle pulse when the multi-cycle squash walk finishes (IQ may resume issue). |

> **ADR 0020 update (2026-07-06):** the `load_retry`, `load_block`, and `cache_unblocked` rows above are **superseded** and will be removed in the implementation. These were LSQ→IQ feedback paths (replay/block/unblock signaling) that are eliminated by ADR 0020 decision 5 — the LSQ now owns all memory-instruction re-execution state directly (the LQ entry itself is the replay slot, with `stalled`/`stalling_store_seq`/`pending_resp`/`resp_data` fields, §2.1). The IQ's `mem_deps_ready` scoreboard bit for memory instructions is always 1; the 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) are eliminated. The `dcache_resp` `failure_type ∈ {Retry, Block}` classification (§1.5) is now consumed internally by the LSQ to re-trigger load execution (set `stalled=1` / re-issue `dtlb_req`+`dcache_req` from LQ entry state) instead of signaling the IQ.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — confirms CallerIfcCL + status signals:** the `ro_inst_executed(seqnum, tid)` CallerIfcCL → WriteBack (row above) is confirmed — it fires alongside every `execute_resp` call so WriteBack's in-flight tracking state machine (issued/executed/completed per ADR 0007) receives execution-complete events from the LSQ (gap H5). The status signals `ldstq_count[tid]` (total LSQ occupancy for the Fetch SMT `LSQCount` policy) and `update_next_cycle` (SQ head popped this cycle; IEW must refresh LSQ state next cycle) in the table below are confirmed as required outputs (gap M2). The `dcache_req_retry` interface (formerly in §1.5) is removed per ADR 0024 Decision 4 — store backpressure is via `rdy()` only.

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
| DCache→LSQ (resp) | `dcache_resp(seqnum, tid, data, fault, failure_type)` | — | Load data or store completion. `failure_type ∈ {None, Retry, Block}` (2 bits, decision F): `Retry` = port contention / transient NAK → `load_retry`; `Block` = cache globally blocked → `load_block`; `None` = normal response. The D-Cache populates `failure_type` per response (replaces the prior `state_cacheBlocked`-based classification, which lagged the cache state by one cycle). |
| DCache→LSQ | `dcache_req_retry` | 1 | Per-port retry grant (store port un-blocked) |
| DCache→LSQ | `cache_blocked` | 1 | D-Cache globally blocked (no new requests) |
| DCache→LSQ | `load_ports_free` / `store_ports_free` | log2(Ports+1) | Available ports this cycle |
| LSQ→DCache | `dcache_resp_stall` | 1 | LSQ response buffer full — D-Cache must hold response |

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 4 (store backpressure via rdy(), no NACK):** the `dcache_req_retry` row above is **superseded** and removed from the implementation. The LSQ handles D-Cache store backpressure via the CL `rdy()` guard — NOT via NACK responses. Before sending a store, the LSQ checks `dcache_store_pa_req.rdy()`; if not ready, it sets `state_isStoreBlocked[tid]=True` (§2.3) and retries the same store next cycle (does NOT advance `state_storeWBIt`). When `rdy()` returns True, the store is sent and `state_storeWBIt` advances. No `dcache_req_retry` CallerIfcCL is needed (CL interfaces use `rdy()`, not NACK). The `state_isStoreBlocked` register still exists for status reporting and retry-loop tracking, but the trigger is `rdy()==False` rather than a NACK response. The blocked-store retry path in §3.5 (`up_once_writeback_stores`) is correspondingly updated: the retry trigger is `dcache_store_pa_req.rdy()==False` (not a `dcache_req_retry` event). See "Store backpressure via rdy() (no NACK)" in CONTEXT.md (LSQ Round 10).

> **TSO serialization:** the `state_storeInFlight[tid]` register (Layer 5 state) gates store writeback: a store `dcache_req` with `is_load=0` may only issue when `!storeInFlight` (TSO) or always (relaxed). It is set when a store packet is sent and cleared when the D-Cache response completes the store (Section 3.4, 4.4).

### 1.6 LSQ ↔ DTLB: `dtlb_req` (CallerIfcCL) / `dtlb_resp` (CalleeIfcCL)

| Direction | Signal/Arg | Width | Description |
|-----------|-----------|-------|-------------|
| LSQ→DTLB (req) | `dtlb_req(vaddr, tid, is_load, tag)` | — | `tag` = LQ index for loads, `LQSize + SQ index` for stores (unique per in-flight translation). **ADR 0039:** the request carries a per-request self-contained VM context (size, cur_priv, MPRV/MPP, SUM/MXR, v, force_virt, satp, vsatp, hgatp, HADE) — see `LSQToDTLBReq`. |
| DTLB→LSQ (resp) | `dtlb_resp(tag, paddr, fault, miss)` | — | `miss=1` → page walk; LSQ stalls entry and re-issues after walk. `paddr` is the **physical** address used for all forwarding/violation CAM comparisons. **ADR 0039:** `fault` is a **fault descriptor** (`FaultInfo` fault_code/fault_addr/fault_addr2/fault_inst), not a bare int. |

`ReqTagWidth = log2(LQSize + SQSize)`. The response is buffered into `pending_dtlb_resp[tag]` and committed to `state_lq_phys_addr`/`state_sq_phys_addr` at the next edge.

> **DTLB port arbitration (issue 4.2):** `dtlb_req.rdy()` is `dtlb_ports_free > 0`; the LSQ tracks `dtlb_ports_free` as a registered input from the DTLB (mirroring `load_ports_free`/`store_ports_free` in §1.5), bounded by `DTLBPorts` (§7). When more execute requests need DTLB translation in the same cycle than `DTLBPorts`, the round-robin-by-port-index arbiter in `@update_once` grants the first `DTLBPorts` requests and leaves the rest in `pending_exec_load[p]`/`pending_exec_store[p]` for the next cycle.

### 1.7 D-Cache Snoop → LSQ: `snoop_inv` (CalleeIfcCL)

| Method (CalleeIfcCL) | Args | Action |
|----------------------|------|--------|
| `snoop_inv` | `(addr, is_resp)` | Buffer to `pending_snoop`; `@update_once` scans **in-flight** LQ entries (combinational) against the cache-block-aligned address. Committed loads are NOT scanned — they have already been popped from the LQ head by `commit_loads` (§1.3), so a snoop arriving after commit is a normal coherence event, not a violation (the load globally ordered before the snoop-triggering store). On match: clear `completed`, re-issue `dcache_load_pa_req` with the **existing** PA (NO DTLB re-trigger — snoop invalidates the cache line, not the translation), set `possible_load_violation`. Under TSO: force-squash all younger same-tid loads (clear `completed`, re-issue D-Cache req). Clears LL/SC reservation on match (`is_lr` entries only). `snoop_resp` asserted same cycle. `is_resp` is informational only (distinguishes standalone snoop from ReadRespWithInvalidate piggyback; LQ scan logic is identical). |

> **ADR 0020 update (2026-07-06):** ReExec under LSQ-owns-re-execution does NOT re-trigger DTLB — the LQ entry already holds `phys_addr` from the prior translation, and a normal snoop only invalidates the cache line. The LSQ re-issues only the D-Cache request. (Exception: DVM/TLBI operations that invalidate translations DO require DTLB re-trigger — see §1.9 `tlbi_inv`.) This differs from gem5's pipeline-level `ReExec` fault ([lsq_unit.cc:501](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L501)), which re-executes the entire instruction including DTLB because gem5's pipeline cannot distinguish "PA still valid" from "need full re-exec". The LSQ-owns-re-execution model is more efficient.

> **Snoop recovery path (issue 1.5):** a snoop hit on a load with `possible_load_violation=1` sets a `ReExec` fault on that load (matching `lsq_unit.cc:496-502`); the fault propagates to Commit via the standard writeback path, and Commit triggers a squash of the faulting load and (under TSO) all younger loads. This is **not** the same path as a store-on-load `violation` — `checkSnoop` does **not** set `memDepViolator`, and the `violation` CallerIfcCL (§1.4) is not raised by the snoop path itself. The load-on-load violation CAM (§3.7) may independently raise `violation` if a younger load executes and finds an older snoop-marked load overlapping (gated by `LSQCheckLoads`, `lsq_unit.cc:549-568`).

### 1.8 Out of Scope for the CL Baseline Model

The following gem5 features are explicitly **out of scope** for the RISC-V baseline CL model. They must be re-introduced if/when the target ISA or memory model requires them.

| Feature | gem5 reference | Status | Re-introduction trigger |
|---------|----------------|--------|-------------------------|
| Hardware Transactional Memory (HTM) | `htmStarts`/`htmStops`/`lastRetiredHtmUid` (`lsq_unit.cc:1062-1066, 1500-1510, 1604-1609`); transactional packet marking; HTM abort; `UnsquashableDirectRequest` | **Out of scope** (Issue 17) — RISC-V baseline has no HTM | ISA with HTM (x86 RTM, ARM TME) |
| Local access / memory-mapped IPR | `isLocalAccess()` D-Cache bypass (`lsq_unit.cc:915-927`); `localAccessor` callback | **Out of scope** (Issue 18) — gem5-specific (`M5Ops`/MMIO side-effect loads) | ISA with `M5Ops` or MMIO-side-effect loads |
| Split / unaligned accesses | `SplitDataRequest`, `PartialFault` (`lsq_unit.cc:1379`); ADR 0005 | **In scope** (Issue 5) — full two-fragment split modeled (§2.1/§2.2 `split` field, §3.3/§3.4) | — |
| TLBI / stale translation | `hasStaleTranslation` (gem5 §2.13); ADR 0005 | **In scope** (Issue 6) — `has_stale_translation` field + full `tlbi_inv` / `tlbi_sync_comp` interface (§1.9, §3.3) | — |

> Note: the `local-access` writeback skip is one of the five sites that advance `state_storeWBIt` in gem5 (`:925`); since local access is out of scope here, that particular advancement site is also out of scope. The remaining four sites (`storePostSend`, SC failure, zero-size, data-prefetch) are modeled (§3.5).

### 1.9 TLBI / Stale-Translation Interface (ADR 0013, ADR 0020)

Full TLBI controller integration in the baseline CL model (ADR 0013). The LSQ marks in-flight entries stale on TLBI invalidation and eagerly re-translates them; a sync barrier completes when all stale entries for `tid` have been re-translated (D-Cache response received) or invalidated by squash.

> **ADR 0020 update (2026-07-06):** TLBI scope is **full flush only** — `tlbi_inv(tid)` marks all in-flight entries for `tid` as stale, matching gem5's `startStaleTranslationFlush` ([lsq_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)) which iterates all valid entries without address filtering. RISC-V SFENCE.VMA ranged flush (`rs1!=0`/`rs2!=0`) is handled by the TLBI controller (future spec) — it may broadcast full-flush `tlbi_inv` to all LSQs regardless of range. Re-translation is **eager** — sub-blocks actively scan for stale entries each cycle and re-issue DTLB immediately (not lazy/on-next-access). The stale flag is cleared only after the D-Cache response arrives (full re-execution: DTLB → D-Cache → clear), matching gem5's `_hasStaleTranslation = false` in `recvTimingResp` ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)). Only entries with `eff_addr_valid=1 && !completed` (translation started, not yet D-Cache-responded) are marked stale — matches gem5's `markAsStaleTranslation` filter (`!Complete && !Discarded && TranslationStarted`, [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)).

| Method | Direction | Args | `rdy()` | Buffered to | Committed by |
|--------|-----------|------|---------|-------------|--------------|
| `tlbi_inv` | CalleeIfcCL (TLBI controller → LSQ parent) | `(tid)` | always | `pending_tlbi_inv[tid]` | `@update_ff`: parent forwards to `lq_core.tlbi_inv(tid)` and `sq_store.tlbi_inv(tid)`; each sub-block's `@update_ff` sets `has_stale_translation=1` on entries for `tid` where `eff_addr_valid && !completed` (clears `eff_addr_valid` and `completed` to force re-translation + re-execution). |
| `tlbi_sync_comp` | CallerIfcCL (LSQ parent → TLBI controller) | `(tid)` | asserted in parent's `@update_once` when both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False` | — | — |

**Sub-block interfaces (NEW per ADR 0020):**

| Sub-block | Method | Direction | Args | Purpose |
|-----------|--------|-----------|------|---------|
| LQCoreCL / SQStoreCL | `tlbi_inv` | CalleeIfcCL (parent → sub-block) | `(tid)` | Mark in-flight entries for `tid` as stale |
| LQCoreCL / SQStoreCL | `translate_req` | CallerIfcCL (sub-block → DTLB probe) | `(tag, vaddr, tid)` | Re-translation request for stale entries. Sub-block's `@update_once` scans for `has_stale_translation=1` entries and calls `translate_req` with the entry's stored `vaddr`. Parent wires `lq_core.translate_req //= dtlb_probe.translate_req` and `sq_store.translate_req //= dtlb_probe.translate_req`. |
| LQCoreCL / SQStoreCL | `has_stale` | method (parent polls) | `(tid) → bool` | Returns True if any entry for `tid` has `has_stale_translation=1`. Parent aggregates to assert `tlbi_sync_comp`. |

> **DTLB translation path split (ADR 0020):** the parent keeps `parent_translate_req` for **initial** translation (when execute_load/execute_store first issues the VA to the LSQ). Sub-blocks get their own `translate_req` CallerIfcCL for **re-translation** (TLBI stale, future snoop ReExec, retry). Both paths wire to `dtlb_probe.translate_req`. This avoids re-translation going through the parent's `up_process` and keeps the sub-block's stale-entry lifecycle self-contained.

> **Prerequisite (ADR 0020):** LQ/SQ entries must store `vaddr` (the original virtual address from execute_load/execute_store). Currently `vaddr` is only used at execute time to request DTLB translation and is NOT persisted in the entry. Re-translation requires the original `vaddr` to re-issue DTLB. Add `vaddr` field to LQ/SQ entry schemas (§2.1, §2.2).

> A separate TLBI controller block spec (peer) must define the matching `tlbi_inv`/`tlbi_sync_comp` peer interface, receive TLBI instructions from Commit (SFENCE.VMA, etc.), broadcast `tlbi_inv` to all per-thread LSQs, and wait for `tlbi_sync_comp` from all LSQs before signaling completion to Commit (ADR 0013). The TLBI controller is a small control block; its complexity is in the sync barrier logic, not in data paths. `tlbi_inv` is `CalleeIfcCL` (buffered, committed at `@update_ff`); `tlbi_sync_comp` is `CallerIfcCL` (asserted from `@update_once`).

### 1.10 LSQ → IQ: `fu_or_lsq_done_idx` (NEW CallerIfcCL, completion-cycle — pyisa ADR 0002)

> **Update (ADR o3_execute 0028, 2026-07-23):** This entire interface is **eliminated**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), the separate `instList` structure is eliminated — the IQ entry IS the instruction object holder, deallocated at issue time (object reference moves to IQIssueReq bundle → ReadOperand → FUPool/LSQ). The `fu_or_lsq_done_idx` callback is no longer needed: the IQ entry is freed at issue, not at FU/LSQ completion. Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), IQ deallocation is **further** owned by FU/LSQ via `fu_real_complete(cluster_id, iq_local_id)` fired directly to the IQ parent at cycle N (intra-cluster wiring, no WriteBack intermediary). **CRITICAL (ADR 0033 §10): only `sb_setReg` (Scoreboard ready-bit) moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** The interface description below is retained as the pre-0028/0033 model.

**NEW interface** (per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)). The LSQ calls the IQ's `fu_or_lsq_done_idx` method to signal that a memory instruction has finished the execute path (memory access complete for the normal path, or bypass done for the squashed path — §3.11). The IQ uses this to release the unified instList entry — the Instruction object reference is dropped and Python GC frees it. This is the **LSQ-side caller** of the IQ's CalleeIfcCL `fu_or_lsq_done_idx` (the FUPool-side caller is defined in [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.9; the IQ-side CalleeIfcCL is defined in [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.7).

Sent AFTER the memory access completes (load, store, AMO, LR/SC): combinational same-cycle for forwarded loads / store execute / AMO execute / predicated-false / squashed-bypass; the D-Cache response cycle for async load / AMO-old-value completions. This signal is for **instList lifecycle management** — it is NOT for `wakeDependents` (that's still via WriteBack → IQ `wb_wake_seqnum`, ADR 0009). The two signals are distinct: `fu_or_lsq_done_idx` carries an `instList_idx` (direct indexed clear, no seqnum lookup); `wb_wake_seqnum` carries a seqnum (CAM key into the IQ's dependency graph).

| Method (CallerIfcCL) | Args | Description |
|----------------------|------|-------------|
| `fu_or_lsq_done_idx` | `instList_idx: InstListIdxWidth` | LSQ signals that the instruction occupying `instList[cluster][instList_idx]` has finished the memory-execute path. The IQ clears the instList entry (drops the Instruction object reference → Python GC frees it) and recycles the IQ entry slot if no longer needed. Carries the **instList entry index** (sourced from the execute request, carried alongside `inst` from the IQ issue path), NOT a seqnum. Sent for BOTH normal completions AND squashed-bypass completions (§3.11) so squashed instructions' instList entries are also released — without this, squashed instructions would leak in instList since Commit no longer walks instList (pyisa ADR 0002). |

> **Timing:** `fu_or_lsq_done_idx` is asserted in the SAME cycle as `execute_resp` (the completion cycle — see §1.4). It is a CallerIfcCL call dispatched in `@update_once` (Layer 4), consistent with the `execute_resp`/`ro_inst_executed` calls to WriteBack. For store writeback (§3.5) the done signal is sent at store-completion (D-Cache response), not at store execute.

> **Identifier is `instList_idx`, not seqnum (pyisa ADR 0002):** no seqnum lookup is needed on the done path — direct indexed clear. This is distinct from `wb_wake_seqnum` (WriteBack → IQ), which carries a seqnum because WriteBack's role is to wake dependents (seqnum-keyed in the dependency graph); `fu_or_lsq_done_idx`'s role is only instList entry release. The LSQ sources `instList_idx` from the execute request (carried alongside `inst` from the IQ issue path).

> **Sent for squashed-bypass completions too:** when a squashed memory instruction bypasses the actual memory access in the LSQ (§3.11, mirroring the FUPool squashed-bypass path of [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3.2), the LSQ still sends `fu_or_lsq_done_idx` so the instList entry is released. The `squashed=true` flag on the execute request tells the LSQ to skip the memory access but still signal done. This prevents squashed instructions from leaking in instList (Commit no longer walks instList — Commit operates on the ROB).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — `fu_or_lsq_done_idx` at EVERY completion (gap C5):** the LSQ MUST call `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access completion — no exceptions. The complete list of completion sites where the call is mandatory: (1) forwarded loads (SQ CAM full hit), (2) D-Cache load responses (async), (3) store execute (Stage B completion), (4) AMO execute (LQ+SQ pair completion, §3.9), (5) split-load fragment merges (both frag0+frag1 received), (6) predicated-false loads (fast bypass), (7) squashed-bypass (§3.11). The `inst_list_idx` is carried from the execute-time request (stored on the LQ/SQ entry at `execute_load`/`execute_store` per §1.2 refined signature). Without this call at every site, the IQ's instList leaks memory-instruction entries progressively (gap C5). The call is dispatched in `@update_once` (Layer 4) in the SAME cycle as the corresponding `execute_resp`/`ro_inst_executed` calls. See "fu_or_lsq_done_idx at every completion" in CONTEXT.md (LSQ Round 10).

### 1.11 LSQ Sub-blocks (ADR 0020 — 4-component decomposition)

> **ADR 0020 update (2026-07-06):** the LSQ is decomposed into **4 PyMTL3 Components** (supersedes the prior 3-component decomposition — "LSQ 3-component decomposition" in CONTEXT.md LSQ Round 7 — by adding StoreSetCL). The parent LSQParentCL instantiates and wires the 4 sub-blocks; bidirectional CalleeIfcCL for cross-component scans (`forward_query`, `violation_check`) is unchanged. See "LSQ 4-component decomposition" in CONTEXT.md (LSQ Round 8).

| # | Sub-block | Owns | ADR 0020 change |
|---|-----------|------|-----------------|
| 1 | **DTLBProbeCL** | DTLB translation + VIPT speculative L1 probe (self-contained; manages in-flight translations and L1 va_probe/pa_req) | Unchanged (ADR 0015) |
| 2 | **SQStoreCL** | SQ entries + forwarding CAM + store buffer + commit-writeback + violation trigger | **Gains `dependents` bit vector** (width `LQSize`) — §1.12; broadcasts on store data-ready (FSM reaches `executed` state). See [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md). |
| 3 | **LQCoreCL** | LQ entries + D-Cache response + violation detector + forwarding trigger | **Gains `predicted_producer_seqnum`, `pending_producers`, `stalled`, `stalling_store_seq`, `pending_resp`, `resp_data`, `has_stale_translation`, `sqIt` fields** — the LQ entry itself is the replay slot (LSQ-owns-re-execution). See [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md). |
| 4 | **StoreSetCL** | StoreSet predictor (SSIT/LFST/storeList/clear-counter) | **NEW sub-block.** Queried at dispatch-time `insert_load`/`insert_store` (§1.1), trained directly by LQCoreCL on violation (ADR 0017), squashed internally on LSQ squash. LSQ-private (no external consumers). See [StoreSetCL_SubBlock_Spec.md](StoreSetCL_SubBlock_Spec.md). |

> **Wiring (parent LSQParentCL):** StoreSetCL is queried combinationally at `insert_load`/`insert_store` (via `check_inst(pc)` → `(valid, producer_seqnum)`). On violation detection, LQCoreCL calls StoreSetCL's `violation(store_pc, load_pc)` directly (ADR 0017 — the `mdu_violation` port is renamed/repurposed as `storeset_violation` internal to the LSQ). On LSQ squash, the parent calls StoreSetCL's `squash(squashed_num, tid)` to invalidate LFST entries for squashed stores. The bidirectional `forward_query`/`violation_check` CalleeIfcCL between SQStoreCL and LQCoreCL is unchanged (ADR 0020 "Preserved"). Internal arbitration in LQ/SQ selects which entry gets to call the cross-component interface when multiple entries contend. All bidirectional CalleeIfcCL calls are combinational (same cycle).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 2 (StoreSetCL as new file + MDU deletion):** StoreSetCL is confirmed as the 4th LSQ sub-block, instantiated INSIDE LSQParentCL (NOT a separate MDU block). The old `mem_dep_unit_cl.py` is deleted entirely — its memDeps/dependInsts/instsToReplay/pendingWakeups/iq_wakeup logic is removed (ADR 0020: LSQ owns re-execution), and its non-spec/barrier logic moves to LSQParentCL (§1.13). `store_set_cl.py` is a NEW file containing ONLY the SSIT/LFST/storeList/clear-counter predictor logic (~300 lines vs MDU's 600+). StoreSetCL interface: `check_inst(pc) → (valid, producer_seqnum)` (combinational, called from `insert_load`/`insert_store`), `violation(store_pc, load_pc)` (training, called by LQCoreCL), `issue_store(seqnum)`, `squash(squashed_num, tid)`. LSQ-private (no external consumers). See "StoreSetCL (4th LSQ sub-block)" in CONTEXT.md (LSQ Round 10).

### 1.12 Dependent-loads bit vector (ADR 0020 — replaces MDU `dependInsts`)

> **ADR 0020 update (2026-07-06):** each SQ entry carries a `dependents` bit vector of width `LQSize` — bit `i` set means LQ entry `i` is predicted to depend on this store (predicted at dispatch via StoreSetCL). This replaces MDU's `dependInsts[idx][]` list-of-`{seqnum, slot_idx}` pairs. See "Dependent-loads bit vector" in CONTEXT.md (LSQ Round 8).

**Mechanism:**
- **At dispatch-time `insert_load`** (§1.1): if StoreSetCL predicts a producer store (via `check_inst(pc)` → `(valid=True, producer_seqnum)`), the LSQ sets bit `lq_idx` in the producer SQ entry's `dependents` vector and increments the LQ entry's `pending_producers` counter. The LQ entry enters the stalled state (`stalled=1`) until `pending_producers` reaches 0.
- **On store data + PA valid** (SQ FSM reaches `executed` state — ready to forward): SQStoreCL broadcasts its `dependents` bit vector to LQCoreCL.
- **LQ un-stall**: each LQ entry with its bit set in the broadcast clears the bit and decrements its `pending_producers` counter. When `pending_producers` reaches 0 (and `regs_ready` from first-issue), the LQ entry un-stalls and executes. See [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) "Un-stall logic".

**Multiple producers:** an LQ entry's bit may be set in multiple SQ entries; the `pending_producers` counter tracks how many are still in-flight. The LQ entry un-stalls only when all predicted producers have completed (counter reaches 0).

**Advantages over MDU `dependInsts`:** no list management (append/iterate/free), O(1) broadcast (AND-match), natural LQ-indexed addressing.

**Sizing:** `LQSize` bits per SQ entry (e.g., 32 bits = 4 bytes per SQ entry × `SQSize=32` = 128 bytes total — modest).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Dependent-loads broadcast (refined, gap C3):** the broadcast mechanism is refined: when an SQ entry's FSM reaches `executed` (data+PA valid), SQStoreCL broadcasts its `dependents` bit vector via a **CallerIfcCL** to LQCoreCL (not a polled query). Each LQ entry with its bit set in the broadcast decrements its `pending_producers` counter; when `pending_producers` reaches 0, the LQ entry un-stalls and triggers DTLB. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). The `dependents` bit vector width is `LQSize` (global LQ index space), addressing LQ entries directly by index — no seqnum-based dependent lookup. Multi-producer: an LQ entry's bit may be set in multiple SQ entries; `pending_producers` counter tracks how many are still in-flight. See "Dependent-loads broadcast (refined)" in CONTEXT.md (LSQ Round 10).

### 1.13 LSQ-owned non-speculative handling (ADR 0020 — eliminates MDU non-spec paths)

> **ADR 0020 update (2026-07-06):** non-speculative memory instructions (atomics, load-acquire, store-release, FENCE) are owned entirely by the LSQ — no IQ→MDU path. See "LSQ-owned non-speculative handling" in CONTEXT.md (LSQ Round 8).

> **SUPERSEDED by ADR 0041 (implemented 2026-09-26, `c30271d5f5`):** FENCE/aq/rl ordering is anchored by SQ barrier placeholders (a `barrier` bit on SQ entries: FENCE = one SQ placeholder and no LQ entry; a plain aq load = a placeholder alongside its real LQ entry; rl = the store's own entry). Younger loads hold via the Revision-6b youngest-older-store positional gate; `fence_complete` and the barrier-SN sets below are DELETED. Historical record (pre-ADR-0029/0041):

**FENCE (barrier SN sets, moved from MDU):**
- The LSQ holds `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU per ADR 0020 decision 4).
- At dispatch-time `insert_load`/`insert_store`, if the inst is a barrier, the LSQ adds its seqnum to the appropriate set (decoded from `inst.fence_pred`/`inst.fence_succ`).
- FENCE does **NOT** allocate an LQ/SQ entry — it is tracked only in the barrier SN sets.
- Younger memory ops of matching type gate on the set (predecessor set must drain before successor set issues).
- When FENCE reaches commit, Commit sends `fence_complete(seqnum)` (§1.3) to the LSQ → the LSQ removes `seqnum` from the set → younger ops unblock.

**Atomics / load-acquire / store-release (`non_spec` flag):**
- The SQ entry carries a `non_spec=True` flag (set at `insert_store`).
- The LSQ does **NOT** execute the atomic/acquire/release until Commit sends `nonSpecInstReady(seqnum)` (§1.3) — a new Commit→LSQ direct CalleeIfcCL that replaces the prior IQ→MDU `nonSpecInstReady` path.
- Once `nonSpecInstReady` is received, the SQ entry's `non_spec` stall is cleared and the normal execute/writeback path proceeds.
- **`non_spec` gates EXECUTION, NOT translation (lrsc FINAL mechanism, 2026-08-28):** the `non_spec` flag gates only the store's execution transition (the `translated → executed/waiting_data` FSM step that leads to `canWB` + D-Cache writeback). Translation is **not** gated: every store — including a `non_spec` store-conditional (SC) — runs its DTLB translation + `set_phys_addr` (→ `eff_addr_valid=True`) + its **store-on-load violation scan** at translate-time. The SC's violation scan at translate squashes any younger load that read stale D-Cache before the SC's physical address was known, closing the stale-read race at its source. The SC must NOT set `canWB` or write D-Cache until `nonSpecInstReady` clears `non_spec`.
- **Non-spec release = canonical ROB-head gate; SC `canWB` is RELEASE-ONLY (lrsc Revision 6, 2026-08-29):** Commit releases a non-spec store with the **canonical** non-spec release gate — `rob_retire_count == 0` **and** `not iew_has_stores_to_wb` (i.e. the ROB head is un-executed and no store is pending writeback) — the `nonSpecInstReady(seqnum)` path of §1.3/§3.5. The SC's SQ `canWB` is set **only** by this release (`non_spec_release`), never by `commit_stores` and never at execute — so the SC's D-Cache write cannot proceed before the canonical release fires. (The 2026-08-29 `non_spec_store_at_wb_head` "SC at WB head" release-barrier mechanism was **superseded and removed** — see Commit_Block_Spec §3.5.)

**Strictly-ordered loads (MMIO) — unchanged:**
- LQ entry `strictly_ordered` flag, reschedules until at commit head (§3.10). Not affected by ADR 0020.

**Eliminated MDU state/methods (per ADR 0020 "Eliminated"):** `insertNonSpec`, `insertBarrier`, `nonSpecInstReady` (MDU-side), `loadBarrierSNs`/`storeBarrierSNs` (MDU-side). All relocated to the LSQ or replaced by the Commit→LSQ direct CalleeIfcCL paths above.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — LSQ-owned non-speculative handling (refined, gap C4):** full non-speculative handling is confirmed as LSQ-owned (NOT MDU-owned — the MDU is deleted per ADR 0024 Decision 2). The complete non-speculative path: (1) `nonSpecInstReady(seqnum)` CalleeIfcCL — Commit signals an atomic/acquire/release is ready; LSQ clears `non_spec` stall on SQ entry. (2) `fence_complete(seqnum)` CalleeIfcCL — Commit signals a FENCE has reached commit; LSQ removes seqnum from `loadBarrierSNs`/`storeBarrierSNs` CAMs. (3) FENCE does NOT allocate an LQ/SQ entry — tracked only in barrier SN sets. (4) SQ entry carries `non_spec=True` flag for atomics/acquire/release. (5) Barrier SN sets gate younger memory ops behind FENCE. FENCE predecessor/successor sets decoded from `inst.fence_pred`/`inst.fence_succ` fields. See "LSQ-owned non-speculative handling (refined)" in CONTEXT.md (LSQ Round 10).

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
| `sqIt` | SQIdxW | Iterator into sibling SQ — youngest store at load dispatch (`= state_sq_tail[tid]` at insert). Stored on the DynInst in gem5; the implemented LQ-entry field is **`sq_head`**, populated from the SQ allocation index at dispatch. |
| `sq_snap` | SQIdxLocalW + 1 | **Design B (2026-09-26, ADR 0042): age-key operand + selector input.** The SQ's monotone per-thread allocation counter at this load's dispatch (`= sq_alloc` the next store would receive), including the same-cycle older pending store. For the **bit-unset** candidates of the store→load violation scan the load is younger than the scanning store iff `sq_snap > store.sq_alloc`. HW contract: 5-bit SQ index + 1 generation bit, modulus `2·SQSize`, half-range rule `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`; the true distance magnitude is `< SQSize` in **both** directions on the compared (bit-unset, uncommitted-store) path (two-sided assert). `sq_snap` is also the input of the materialised `older_stores_scanned` bit. Replaces the retired `youngest_older_store_sq_idx` hold pointer. |
| `older_stores_scanned` | 1 | **Design B load-side selector (2026-09-26, ADR 0042 correction).** Materialised per-entry bit: True iff every store older than this load (`sq_alloc < sq_snap`) has completed translation — i.e. `state_sq_oldest_unscanned[tid] == -1` or `sq_snap <= state_sq_oldest_unscanned[tid]`, the exact complement of the retired pop-gate comparison. Re-derived every cycle in the LQ entry-writer chain from the committed watermark (cleared on every insert; a stale value can only be UNSET-extra, which over-holds one cycle and forces a snapshot comparison — never an early release or a missed violator). It gates the commit hold (§3.10) and is the FUNCTIONAL selector of the violation scan (§3.4 Stage C): a bit-SET entry is provably older than any later-scanning store and is skipped WITHOUT a snapshot compare. |
| `sre_id` | SREIdW | **SRE-cancel (ADR 0042):** the load's SRE id (from Dispatch's `iq_req.sre_id`), persisted so both violation fire sites can hand the invalidated load's epoch to IEW/Commit (`ic_squash_sre_id`). `-1` = not supplied (a missing id at Commit's guard is a hard error). |
| `youngest_older_store_sq_idx` | SQIdxW | **RETIRED/SUPERSEDED (2026-09-26, plan §14).** Historical Rev-6b hold: SQ index of the youngest older store, cleared by `clear_youngest_pointer`'s LQ-wide equality scan. Deleted from the code — replaced by the per-entry materialised `older_stores_scanned` bit, re-derived from the SQ's per-thread `sq_oldest_unscanned` and read by the LQ pop gate (§3.10) and the violation scan (§3.4). The field, the −1 sentinel, and the clear CAM no longer exist. |
| `split` | SplitState | Two-fragment split/unaligned tracking (ADR 0005): `{frag0_valid, frag1_valid, frag0_fault, frag1_fault, frag0_paddr, frag1_paddr}`. Load completes only when both fragments return. |
| `pending_producers` | log2(SQSize+1) | <!-- ADR 0024 --> Counter of predicted producer stores still in-flight (StoreSetCL prediction at dispatch, §1.12). Incremented at `insert_load` when StoreSetCL predicts a producer; decremented when a producer SQ entry broadcasts its `dependents` bit vector (FSM reaches `executed`). LQ entry un-stalls when counter reaches 0. |
| `inst_list_idx` | InstListIdxWidth | <!-- ADR 0024 --> IQ instList entry index (carried from `execute_load` per §1.2 refined signature). Stored on the LQ entry so `fu_or_lsq_done_idx(inst_list_idx)` can be called at every completion (§1.10) without re-reading the DynInst. |
| `is_atomic` | 1 | <!-- ADR 0024 --> AMO LQ+SQ pair flag (ADR 0024 Decision 3, §3.9). Set at `insert_load` for AMO instructions. Causes the SQ forwarding CAM to SKIP this LQ entry's own SQ entry (the AMO LQ needs the OLD value, not the new value written by the SQ). |
| `squashed` | 1 | <!-- ADR 0024 --> Squashed-bypass flag (§3.11). Set when `execute_load` is called with `squashed=True` (lazy squash detection at IQ issue time). The LSQ skips all memory access and short-circuits to `execute_resp(squashed=True)` + `fu_or_lsq_done_idx`. |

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
| `flags` | FlagsWidth | LLSC/strictly-ordered/release/masked/... (mirrors LQ §2.1; required so store execute can save `flags` across DTLB translation — issues 1.2/2.1) |
| `data` | MaxDataBytes×8 | Store data payload (written at execute edge) |
| `canWB` | 1 | Eligible for D-Cache writeback (set at commit for regular stores; at execute for AMO; **RELEASE-ONLY for SC** — set by `nonSpecInstReady`→`non_spec_release` at the ROB head, never by `commit_stores`, per lrsc Revision 6). Once set, entry is **squash-immune**. It is **not** the violation-scan age selector (that is the load's `older_stores_scanned` bit, ADR 0042 correction); it only qualifies the model's two-sided distance-bound assert (the bound holds while the scanning store is UNCOMMITTED, i.e. `canWB == 0`). |
| `committed` | 1 | Packet has been sent to D-Cache |
| `completed` | 1 | D-Cache acknowledged the store (frees entry on head pop) |
| `sq_alloc` | SQIdxLocalW + 1 | **Design B (2026-09-26, ADR 0042): age-key operand.** This store's own monotone SQ allocation index (pre-increment value of `state_sq_alloc_count` at insert). In the store→load violation scan, for a **bit-unset** load the load is younger than this store iff `load.sq_snap > sq_alloc`; bit-set loads are excluded before any compare (ADR 0042 correction — the selector is the LOAD's `older_stores_scanned` bit, **not** this store's `canWB`). `-1` = never inserted. |
| `is_atomic` / `is_sc` | 1+1 | Atomic / store-conditional (set at insert) |
| `is_all_zeros` | 1 | `STORE_NO_DATA` zero-fill store |
| `has_stale_translation` | 1 | TLBI invalidated this entry's translation (Issue 6). |
| `lqIt` | LQIdxW | Iterator into sibling LQ — youngest load at store dispatch (`= state_lq_tail[tid]` at insert). Stored on the DynInst in gem5. |
| `split` | SplitState | Two-fragment split/unaligned tracking (ADR 0005); each fragment translated separately, partial-fault reported with the faulting fragment's info. |
| `fsm` | 3 | Per-entry FSM state (Section 6; 3 bits to accommodate the `Translated` resume state — issue 1.1/2.4) |
| `dependents` | LQSize | <!-- ADR 0024 --> Bit vector (width `LQSize`) — bit `i` set means LQ entry `i` is predicted to depend on this store (predicted at dispatch via StoreSetCL, §1.12). Set at `insert_load` when StoreSetCL predicts this store as a producer. Broadcast to LQCoreCL via CallerIfcCL when FSM reaches `executed` (data+PA valid); each LQ entry with its bit set decrements `pending_producers`. Replaces MDU `dependInsts[idx][]`. |
| `non_spec` | 1 | <!-- ADR 0024 --> Non-speculative flag for atomics/load-acquire/store-release (§1.13). Set at `insert_store`. Gates **execution only** (the `translated → executed/waiting_data` FSM transition leading to `canWB` + D-Cache writeback), **NOT translation**: the DTLB translate + `set_phys_addr` + store-on-load violation scan run at translate-time even for `non_spec` stores (lrsc FINAL mechanism, 2026-08-28). The store does NOT execute (no `canWB`, no D-Cache write) until Commit sends `nonSpecInstReady(seqnum)` (§1.3) clears the flag. |
| `is_data_prefetch` | 1 | <!-- ADR 0024 --> Data-prefetch store flag (§3.5, §3.10). Set at `insert_store` for data-prefetch stores. In `up_once_writeback_stores`: skip D-Cache send, just advance `state_storeWBIt` + decrement `state_storesToWB` (gem5 `:842-845`). Promoted from a `flags` decode (see CAM flag decode note below) to a dedicated field for clarity. |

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
| `state_sq_alloc_count[tid]` | SQIdxLocalW + 1 | **Design B (ADR 0042):** monotone per-thread SQ allocation counter (the `sq_alloc` stamp and the `sq_snap` snapshot source). Not a ring pointer — never wraps modulo the ring. |
| `state_sq_oldest_unscanned[tid]` | SQIdxLocalW + 1 | **Design B (ADR 0042):** allocation index of the OLDEST live store of `tid` that is still un-scanned (`eff_addr_valid == 0`), or `-1`. An ACTIVE ADR-0041 barrier placeholder counts as un-scanned; a DISABLED one is transparent. SQStoreCL pushes it to the LQ on change; LQCoreCL materialises each LQ entry's `older_stores_scanned` bit from it every cycle (`bit = (watermark == -1) or (sq_snap <= watermark)`), and that bit — not a direct compare — is read by the LQ pop gate (§3.10) and the violation scan (§3.4). Replaces the retired `youngest_older_store_sq_idx` + `clear_youngest_pointer` broadcast. |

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

When a store executes, a combinational scan of the **full per-thread LQ range** (guarded by `valid`/`tid`/`eff_addr_valid`/`not strictly_ordered`, skipping holes) checks for address overlap. **Selector (Design B, ADR 0042 correction):** the scan first reads the load's materialised `older_stores_scanned` bit. A **bit-SET** load has all older stores already translated, so the store scanning now cannot be older than it (`sq_alloc >= sq_snap`) — it is skipped **without a snapshot compare**. A **bit-UNSET** load has some older store un-translated, hence resident (contiguous live SQ window of length `≤ SQSize`), which bounds the snapshot distance in both directions; only there is the load a candidate, iff `d_sq = load.sq_snap − store.sq_alloc ≥ 1`. This split is what makes the packed 6-bit key exact: bit-SET entries are the large/negative-distance ones. The retired 48-bit seqnum compare survives only as a raising checker, evaluated for every valid candidate (bit set or not). A load whose snapshot is equal or lower is committed (no recovery possible) or the store's own paired AMO entry. **Oldest-wins** the age key's minimum: the winner is the overlapping candidate with the smallest `sq_snap` (`min(sq_snap)`), not a positional first-match — ring index order is not program order. The scan deliberately does not filter on `completed` (a non-completed load may still have read stale data; see §3.4 Stage C).

When a load executes (gated by `LSQCheckLoads`), younger LQ entries are scanned for snoop-tracked overlaps. Both scans read committed `state_*` in `@update_once`.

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
| `pending_dcache_retry` / `pending_dcache_block` / `pending_load_retry` / `pending_load_block` | `dcache_resp` → `@update_ff` → `@update_once` | `@update_once` | `failure_type` classification pipeline (decision F; Issue 2): Retry → `pending_dcache_retry` → `pending_load_retry`; Block → `pending_dcache_block` → `pending_load_block` |
| `pending_resp_lookup` | `@update_ff` (from `pending_dcache_resp`) | `@update_once` | Staged response arrivals awaiting LQ CAM lookup + `execute_resp` issue (Issue 2) |
| `pending_store_complete` | `@update_ff` (from store-completion resp) | `@update_ff` (`up_ff_store_complete`) | Store completion → SQ head batch-pop |
| `pending_snoop` | `snoop_inv` CalleeIfcCL | `@update_once` | Snoop scan |
| `pending_tlbi_inv[tid]` | `tlbi_inv` CalleeIfcCL (§1.9) | `@update_ff` | TLBI invalidation — sets `has_stale_translation=1` on matching LQ/SQ entries (ADR 0013) |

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
            inst = pending_ins_load[tid]
            state_lq[idx].valid       = 1
            state_lq[idx].seqnum      = inst.seqnum
            state_lq[idx].inst        = inst                  # needed by the Translated continuation (issue 1.1)
            state_lq[idx].eff_vaddr   = 0                     # set at execute (Stage A saves args here)
            state_lq[idx].phys_addr   = 0                     # set by DTLB resp
            state_lq[idx].eff_addr_valid = 0
            state_lq[idx].size        = 0                     # set at execute
            state_lq[idx].flags       = 0                     # set at execute
            state_lq[idx].fsm         = Idle
            state_lq[idx].stalled     = 0
            state_lq_tail[tid]        = (idx + 1) & (LQSize-1)
            state_lq_count[tid]      += 1
            pending_ins_load[tid]     = None      # Layer 5 clears (it is the consumer)
```

### 3.2 Store Insert (Dispatch)

Identical pattern to Section 3.1 but writes `state_sq[tail]`, capturing `is_atomic`/`is_sc`/`is_all_zeros` from the insert flags. `canWB` initializes to 0 (regular stores) — AMO/SC set it at execute (Section 3.3). `rdy()` checks `state_sq_count[tid] < SQSize`. As in §3.1, the insert initializes the execute-time fields to 0 — `inst`, `eff_vaddr`, `phys_addr`, `size`, `flags`, `data` — so the `Translated` continuation (§3.4) reads a known state; `data` in particular must be a known value before Stage A writes it across DTLB translation (issue 1.1/2.5).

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

    # Stage A: translation not yet done → issue DTLB req and stop (response is async).
    # CRITICAL (issues 1.1/2.1/2.4/2.6a): save the execute args (vaddr/size/flags)
    # to entry state BEFORE clearing pending_exec_load. The @update_ff that commits
    # the DTLB response sets fsm=Translated; the up_once_load_translated continuation
    # then resumes Stage B/C reading these saved fields. Previously the args were
    # lost when pending was cleared, so a translated load sat in Idle with no
    # D-Cache request and no forward attempt.
    if not state_lq[lq_idx].eff_addr_valid:
        tag = lq_idx                         # unique tag for loads
        next_lq_eff_vaddr[lq_idx] = vaddr
        next_lq_size[lq_idx]      = size
        next_lq_flags[lq_idx]     = flags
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
                    # (Re-execution owned by LSQ — no IQ reschedule. See ADR 0020.)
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

# DTLB response commit (Layer 5). CRITICAL (issues 1.1/2.1/2.4/2.6a): on a
# translation hit the entry moves to the new `Translated` state (NOT back to
# `Idle`). `Translated` is the trigger for the @update_once continuation below,
# which resumes Stage B/C from the execute args saved in entry state during
# Stage A. On a TLB miss the entry stays `Translating` (page walk; re-issues
# `dtlb_req`); on a fault the entry returns to `Idle` and the fault is reported.
def up_ff_dtlb_resp():
    for tag in pending_dtlb_resp:
        (paddr, fault, miss) = pending_dtlb_resp[tag]
        if tag < LQSize:                              # load (tag == lq_idx)
            lq_idx = tag
            if fault == NoFault and not miss:
                state_lq[lq_idx].phys_addr      = paddr
                state_lq[lq_idx].eff_addr_valid = 1
                state_lq[lq_idx].fsm            = Translated     # was: Idle
            # else: stay Translating (miss) / return to Idle (fault path)
        else:                                          # store (tag == LQSize + sq_idx)
            sq_idx = tag - LQSize
            if fault == NoFault and not miss:
                state_sq[sq_idx].phys_addr      = paddr
                state_sq[sq_idx].eff_addr_valid = 1
                state_sq[sq_idx].fsm            = Translated     # was: Executed
        pending_dtlb_resp[tag] = None

# @update_once continuation: resume loads whose DTLB translation just completed
# (fsm == Translated, set by up_ff_dtlb_resp). Re-runs Stage B (forward CAM)
# and Stage C (D-Cache req) from the execute args saved in entry state during
# Stage A. `Translated` is a transient state — the entry leaves it within one
# @update_once cycle (to WaitingResp/Complete/Stalled, or stays Translated only
# if a D-Cache port is unavailable, retrying next cycle). tid is recovered from
# the entry's DynInstPtr (`inst.tid`).
def up_once_load_translated():
    for lq_idx in range(LQSize):
        if state_lq[lq_idx].fsm != Translated: continue
        inst  = state_lq[lq_idx].inst
        tid   = inst.tid                      # recovered from DynInstPtr
        size  = state_lq[lq_idx].size
        flags = state_lq[lq_idx].flags
        paddr = state_lq[lq_idx].phys_addr
        # --- Stage B: SQ CAM forward search (combinational; same logic as
        #     up_once_load, reading entry state instead of pending_exec_load) ---
        # ADR 0021 (C10): No forwarding for split loads — skip Stage B entirely
        # if entry has split (both fragments go to D-Cache via Stage C split path).
        # Split loads are rare; D-Cache has committed store data.
        if state_lq[lq_idx].split is not None:
            match = None  # skip forward, go directly to Stage C split path
        else:
            req_s, req_e = paddr, paddr + size
            match = None
            sqi = state_lq[lq_idx].sqIt
        for _ in range(SQSize):
            if sqi == state_storeWBIt: break
            se = state_sq[sqi]
            if se.valid and se.eff_addr_valid:
                if not (se.size == 0 or se.strictly_ordered or se.cache_maintenance):
                    st_s, st_e = se.phys_addr, se.phys_addr + se.size
                    full = (req_s >= st_s) and (req_e <= st_e)
                    overlap = (req_s < st_e) and (req_e > st_s)
                    if overlap and (se.is_atomic or inst.is_llsc or se.is_masked or not full):
                        next_lq_stalled[lq_idx]            = 1
                        next_lq_stalling_store_seq[lq_idx] = se.seqnum
                        next_lq_eff_addr_valid[lq_idx]     = 0     # match gem5 :1576
                        # (Re-execution owned by LSQ — no IQ reschedule. See ADR 0020.)
                        next_lq_fsm[lq_idx] = Stalled
                        break
                    if full and not se.is_atomic and not inst.is_llsc and not se.is_masked:
                        if se.is_all_zeros:
                            match = -1                              # sentinel: zero-fill
                            break
                        match = sqi
                        break
            sqi = (sqi - 1) & (SQSize-1)
        if match is not None:
            if match == -1:
                fwd_data = 0
            else:
                fwd_data = byte_select(state_sq[match].data, req_s - state_sq[match].phys_addr, size)
            if FORWARDING_LATENCY == 0:
                execute_resp(inst.seqnum, tid, is_load=1, fault=NoFault,
                             result=fwd_data, forwarding_valid=1)
                next_lq_fsm[lq_idx] = Complete
            else:
                stage_forward_result(lq_idx, fwd_data)
                next_lq_fsm[lq_idx] = WaitingResp
            continue
        # --- Stage C: no forward → D-Cache load request ---
        if load_ports_free > 0 and not cacheBlocked:
            # ADR 0021 (C10): Split D-Cache access for page-boundary split loads.
            # If entry has split (crosses 4KB page boundary), issue TWO D-Cache
            # requests — one per fragment. No forwarding for split (skipped
            # forward_query above). Reuse DTLB tag scheme for response routing.
            if state_lq[lq_idx].split is not None:
                frag0_pa = state_lq[lq_idx].split.frag0_paddr
                frag0_sz = state_lq[lq_idx].split.frag0_size
                frag1_pa = state_lq[lq_idx].split.frag1_paddr
                frag1_sz = state_lq[lq_idx].split.frag1_size
                frag1_tag = lq_idx + LQSize + SQSize  # reuse DTLB tag scheme
                dcache_req(frag0_pa, is_load=1, data=0, frag0_sz, be, tid, flags, tag=lq_idx)
                dcache_req(frag1_pa, is_load=1, data=0, frag1_sz, be, tid, flags, tag=frag1_tag)
                # Wait for BOTH responses before complete (response merging in dcache_resp handler)
                next_lq_fsm[lq_idx] = WaitingSplitResp
            else:
                dcache_req(paddr, is_load=1, data=0, size, byte_enable, tid, flags, tag=lq_idx)
                next_lq_fsm[lq_idx] = WaitingResp
        else:
            next_lq_fsm[lq_idx] = Translated      # port unavailable: retry next cycle

# ADR 0021 (C10): Split D-Cache response merging.
# When frag0 response arrives (tag < LQSize+SQSize): store frag0_data, frag0_fault.
# When frag1 response arrives (tag >= LQSize+SQSize): store frag1_data, frag1_fault.
# When BOTH received: merge data = frag0_data | (frag1_data << (frag0_size*8)),
#   set completed=True, send execute_resp. Partial fault: if either fragment
#   faulted, report the fault (frag0_fault has priority — lower address).

# D-Cache response path — CL 5-layer split (Issue 2 fix).
# Layer 1 (CalleeIfcCL): buffer ONLY. No CallerIfcCL calls (no load_block/
#   load_retry). The full response — including retry classification input —
#   is buffered. `pending_dcache_resp` is a multi-entry FIFO of depth
#   `ResponseBufferDepth` (Result Queue / zombie-discard buffer, Issue 8);
#   `dcache_resp_stall` (§1.5) asserts when full.
def dcache_resp(seqnum, tid, data, fault, failure_type):
    # Classify by failure_type (decision F): Retry → retry queue, Block → block
    # queue, None → normal response. Replaces the state_cacheBlocked-based
    # classification (which lagged the cache state by one cycle).
    if failure_type == Retry:
        pending_dcache_retry.push((seqnum, tid))
    elif failure_type == Block:
        pending_dcache_block.push((seqnum, tid))         # NEW: separate block queue
    else:                                                  # None
        pending_dcache_resp.push((seqnum, tid, data, fault))

# Layer 5 (@update_ff): commit pending_* to state_* ONLY. No CallerIfcCL calls.
#   No combinational CAM over state_lq[*].seqnum in this layer — the LQ lookup
#   is deferred to Layer 2-4 (option (b) of Issue 2: simpler, matches gem5
#   recvTimingResp → completeDataAccess structure).
def up_ff_dcache_resp():
    # failure_type was classified in Layer 1 (dcache_resp). Forward each
    # classified stream to its @update_once consumer. No state_cacheBlocked
    # read here — the D-Cache embeds the failure mode per response (decision F).
    while pending_dcache_retry not empty:
        (seqnum, tid) = pending_dcache_retry.pop()
        pending_load_retry.push((seqnum, tid))
    while pending_dcache_block not empty:
        (seqnum, tid) = pending_dcache_block.pop()
        pending_load_block.push((seqnum, tid))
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

> **Layer assignment (corrected, Issue 2; failure_type classification per decision F):**
> | Layer | Site | Permitted actions |
> |-------|------|-------------------|
> | 1 (CalleeIfcCL) | `dcache_resp` | Classify by `failure_type` → buffer to `pending_dcache_resp` (None) / `pending_dcache_retry` (Retry) / `pending_dcache_block` (Block). NO CallerIfcCL calls |
> | 5 (`@update_ff`) | `up_ff_dcache_resp` | Forward `pending_dcache_retry` → `pending_load_retry` and `pending_dcache_block` → `pending_load_block`; stage response arrivals → `pending_resp_lookup`. NO CallerIfcCL calls; NO CAM over `state_*`; NO `state_cacheBlocked` read |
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
> **TLBI / stale-translation handling (ADR 0005, ADR 0013, Issue 6):** on a TLBI shootdown the TLBI controller calls `tlbi_inv(tid, addr_or_range)` (§1.9); `@update_ff` consumes `pending_tlbi_inv[tid]` and sets `has_stale_translation=1` on every LQ/SQ entry for `tid` whose `phys_addr` falls in the invalidated range (or all entries for `tid` on a full flush). This replaces the gem5 `startStaleTranslationFlush` internal call with an explicit external interface.
>
> **Stale-translation re-translation:** when `has_stale_translation=1` is set on an entry, the next `execute_load`/`execute_store` (or the next attempt to re-issue a stalled load) clears `eff_addr_valid` and re-issues `dtlb_req`; the entry remains in `Idle`/`Stalled` until re-translation completes (then follows the normal `Translating → Translated → …` resume path, §6.1/§6.2). Commit is gated: a store whose `has_stale_translation=1` may not be freed by `commit_stores` until re-translation completes (§3.5 commit gate). When all entries for `tid` have `has_stale_translation=0` (re-translated or invalidated by squash), the LSQ asserts `tlbi_sync_comp(tid)` (CallerIfcCL → TLBI controller), completing the sync barrier (ADR 0013). Until then, the TLBI controller holds the TLBI operation pending.

> **Load-commit hold behind un-scanned older stores — MATERIALISED BIT (Design B, 2026-09-26, ADR 0042 correction; supersedes the lrsc FINAL mechanism of 2026-08-28).** A load may not pop from the LQ head while any **older store has not yet run its translate-time violation scan** — otherwise that store's scan could no longer find the load. The hold is no longer a per-LQ-entry pointer: the SQ publishes a per-thread `state_sq_oldest_unscanned[tid]` (the allocation index of the oldest live store with `eff_addr_valid == 0`; an ACTIVE ADR-0041 barrier placeholder counts as un-scanned, a DISABLED one is transparent), pushed to the LQ on change, and LQCoreCL **materialises** each valid entry's `older_stores_scanned` bit from it every cycle (set iff `state_sq_oldest_unscanned[tid] == -1` or `sq_snap <= state_sq_oldest_unscanned[tid]`). The `commit_loads` head-pop (§1.3) refuses to pop a valid head whose bit is UNSET (i.e. some older store is still un-scanned). The bit is the complement of the retired direct comparison, one cycle behind the SQ state it describes; the lag can only over-hold a load, never release it early. Because the store's `eff_addr_valid` and the scan are set by the same translation event, a released load was already visible to its scanning store. This retires the `youngest_older_store_sq_idx` pointer, its −1 sentinel, and `clear_youngest_pointer`'s LQ-wide equality scan; the hold is now a materialised bit (no per-entry pointer, no clear CAM), and the same bit is the scan's functional selector (§3.4). It preserves the SC-success serialization (a load-reserved waits for the previous SC's translation) without deadlock.

### 3.4 Store Execute (Issue → EA + Data Capture → Violation Scan)

**Description:** Translate the Phase-B effective virtual address, capture store data into the SQ, set `canWB` for AMO/SC, and scan younger loads for memory-ordering violations. The D-Cache is **not** accessed at execute — stores write back only at commit.

**Trigger:** `execute_store` CalleeIfcCL from IQ issue; entry FSM == `Idle`.

**Pseudo-code:**
```
def up_once_store():
    if pending_exec_store is None: return
    (inst, tid, sq_idx, vaddr, size, data, flags) = pending_exec_store

    # Stage A: translation. CRITICAL (issues 1.1/2.1/2.4): save the execute args
    # (vaddr/size/flags AND data) to entry state BEFORE clearing pending_exec_store.
    # `data` lives only in the pending tuple, so it must be saved here or it is
    # lost. The @update_ff that commits the DTLB response sets fsm=Translated; the
    # up_once_store_translated continuation then resumes Stage B/C reading these
    # saved fields.
    if not state_sq[sq_idx].eff_addr_valid:
        next_sq_eff_vaddr[sq_idx] = vaddr
        next_sq_size[sq_idx]      = size
        next_sq_flags[sq_idx]     = flags
        next_sq_data[sq_idx]      = data              # critical: data must be saved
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
    # Full per-thread LQ range with valid/tid/eff_addr_valid guards (Part B
    # hardening); ring index order is NOT program order, so “oldest wins” is the
    # minimum AGE KEY (sq_snap), not a positional first-match.
    # Violation-scan guard (issue 2.2, HIGH): skip strictly-ordered loads, NOT
    # possible_load_violation loads — a snoop-marked load is still a valid
    # store-on-load violation victim (matches gem5 checkViolations lsq_unit.cc:539).
    # Do NOT filter on `completed` (see §3.7) — a non-completed load may still
    # have read stale D-Cache data.
    # Design B selector (ADR 0042 correction): FIRST read the load's materialised
    # `older_stores_scanned` bit. BIT SET => every older store already translated
    # => this store (scanning now) cannot be older => skip WITHOUT a snapshot compare.
    # BIT UNSET => some older store un-translated (hence resident) => bounded
    # snapshot distance in BOTH directions => compare:
    #   load younger than this store  <=>  d_sq = le.sq_snap − state_sq[sq_idx].sq_alloc >= 1
    # (the retired `le.seqnum > store.seqnum` compare survives only as a raising
    # uint64 checker, run for every valid candidate; d_sq == 0 is an AMO's own
    # paired LQ entry and is excluded).
    violator = None; violator_snap = None
    base = tid * LQSize_per_thread
    for local_idx in range(LQSize_per_thread):
        le = state_lq[base + local_idx]
        if not le.valid or le.tid != tid: continue
        if not le.eff_addr_valid or le.strictly_ordered: continue
        if le.older_stores_scanned: continue
        d_sq = le.sq_snap - state_sq[sq_idx].sq_alloc
        if d_sq < 1: continue
        ls = le.phys_addr >> LSQDepCheckShift
        le2 = (le.phys_addr + le.size - 1) >> LSQDepCheckShift
        ss = paddr >> LSQDepCheckShift
        se2 = (paddr + size - 1) >> LSQDepCheckShift
        if (ls <= se2) and (ss <= le2):
            if violator is None or le.sq_snap < violator_snap:
                violator = le; violator_snap = le.sq_snap
    if violator is not None and not state_violation_valid[tid]:
        # Sticky violation (ADR 0003): held until violation_ack. A second
        # violation before ack is dropped (oldest-store-wins, not queued).
        next_violation_valid[tid]      = 1
        next_violator_store_seq[tid]   = inst.seqnum
        next_violator_store_pc[tid]    = inst.pc                # SSIT training
        next_violator_load_seq[tid]    = violator.seqnum
        next_violator_load_pc[tid]     = violator.pc            # LFST training
        violation_signal(tid, violator.seqnum, violator.pc,
                         violator.rob_idx, violator.sre_id)     # CallerIfcCL → IEW Control → IQ
    pending_exec_store = None

# @update_once continuation: resume stores whose DTLB translation just completed
# (fsm == Translated, set by up_ff_dtlb_resp in §3.3). Re-runs Stage B (EA +
# canWB; `data` was saved to state_sq.data during Stage A and committed at the
# edge) and Stage C (violation scan) from saved entry state (issues 1.1/2.1/2.4).
# `Translated` is a transient state — the entry leaves it within one @update_once
# cycle (to Executed). tid is recovered from the entry's DynInstPtr (`inst.tid`).
def up_once_store_translated():
    for sq_idx in range(SQSize):
        if state_sq[sq_idx].fsm != Translated: continue
        inst  = state_sq[sq_idx].inst
        tid   = inst.tid                      # recovered from DynInstPtr
        size  = state_sq[sq_idx].size
        paddr = state_sq[sq_idx].phys_addr
        # data already in state_sq[sq_idx].data (saved at Stage A, committed @update_ff)
        # --- Stage B: capture EA + canWB ---
        next_sq_eff_addr_valid[sq_idx] = 1
        if state_sq[sq_idx].is_atomic or state_sq[sq_idx].is_sc:
            next_sq_canWB[sq_idx] = 1                      # AMO/SC: eligible immediately
            next_storesToWB[tid]  = state_storesToWB[tid] + 1
        next_sq_fsm[sq_idx] = Executed
        execute_resp(inst.seqnum, tid, is_load=0, fault=NoFault, result=0, forwarding_valid=0)
        # --- Stage C: violation scan (younger loads; issue 2.2 guard: strictly_ordered) ---
    # lrsc FINAL mechanism (2026-08-28): the Stage C violation scan runs at
    # translate-time for ALL stores INCLUDING non_spec ones (the non_spec flag
    # gates only the FSM transition to Executed / canWB — §1.13, §2.2). A
    # non_spec SC parked at fsm=Translated still runs its violation scan each
    # cycle, squashing any younger load that read stale D-Cache before the SC's
    # PA was known. This is the backstop that closes the stale-read race at its
    # source; the load-commit gate (§3.3/§3.10) prevents the wrong commit.
        violator = None; violator_snap = None
        base = tid * LQSize_per_thread
        for local_idx in range(LQSize_per_thread):
            le = state_lq[base + local_idx]
            if not le.valid or le.tid != tid: continue
            if not le.eff_addr_valid or le.strictly_ordered: continue
            if le.older_stores_scanned: continue   # bit SET => older => not a violator
            d_sq = le.sq_snap - state_sq[sq_idx].sq_alloc
            if d_sq < 1: continue
            ls = le.phys_addr >> LSQDepCheckShift
            le2 = (le.phys_addr + le.size - 1) >> LSQDepCheckShift
            ss = paddr >> LSQDepCheckShift
            se2 = (paddr + size - 1) >> LSQDepCheckShift
            if (ls <= se2) and (ss <= le2):
                if violator is None or le.sq_snap < violator_snap:
                    violator = le; violator_snap = le.sq_snap
        if violator is not None and not state_violation_valid[tid]:
            next_violation_valid[tid]      = 1
            next_violator_store_seq[tid]   = inst.seqnum
            next_violator_store_pc[tid]    = inst.pc
            next_violator_load_seq[tid]    = violator.seqnum
            next_violator_load_pc[tid]     = violator.pc
            violation_signal(tid, violator.seqnum, violator.pc,
                             violator.rob_idx, violator.sre_id)
```

> **`depCheckShift`:** addresses are right-shifted by `LSQDepCheckShift` before comparison (default 0) to reduce false violations at cache-line granularity.
>
> **`@update_once` notation convention (Issue 15):** `@update_once` blocks write **only** `next_*` shadow variables; `@update_ff` copies every `next_*` into the corresponding `state_*` at the clock edge and clears the shadows. The previous `state_* = ...  # staged` hint form is deprecated. Reads inside `@update_once` continue to use `state_*` (committed values).

### 3.5 Store Commit and Writeback (D-Cache, in program order)

> **Update (ADR o3_execute 0020, 2026-07-23):** The store commit/writeback flow described in this subsection is owned entirely by the LSQ (no MemDepUnit involvement). Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is eliminated; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. Store-to-load dependent wakeup is handled by the LSQ-internal `dependents` bit vector (§1.12) and StoreSetCL sub-block (§1.11). The description below is retained as the pre-0020 model (the core store writeback mechanics are unchanged; only the MemDepUnit-driven dependent-load wakeup path is eliminated).

**Description:** `commit_stores` marks SQ entries `canWB=1` for committed regular stores — **SC entries (`is_sc`) are EXCLUDED: their `canWB` is RELEASE-ONLY, set by `nonSpecInstReady`→`non_spec_release` at the ROB head (lrsc Revision 6), never here.** The `writeback_stores` `@update_once` block then sends `canWB` stores to the D-Cache in strict SQ program order, serialized by `storeInFlight` under TSO. Stores are freed (head pop) only after the D-Cache acknowledges completion.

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
            if not se.canWB and not se.is_sc:            # SC: canWB is RELEASE-ONLY (lrsc Rev 6)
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

- **Store-on-load violation** (Section 3.4 Stage C): when a store executes (or re-translates after TLBI), scan the full per-thread LQ for younger overlapping loads; if any overlaps, raise `violation_signal` (sticky) → full pipeline squash. **Selector (Design B, ADR 0042 correction):** a load whose materialised `older_stores_scanned` bit is SET is skipped without a snapshot compare (it is provably older than any store scanning later); only a **bit-UNSET** load is a candidate, iff `d_sq = sq_snap − store.sq_alloc ≥ 1`, and **oldest-wins** is the minimum `sq_snap` among overlapping candidates. The retired 48-bit seqnum comparison survives only as a raising checker, evaluated for every valid candidate; it never selects the violator. **Oldest-store-wins** arbitration also applies when multiple stores detect violations the same cycle.
- **Load-on-load violation** (gated by `LSQCheckLoads`): when a load executes, younger loads overlapping a snoop-marked older load are flagged `possible_load_violation` so a later snoop triggers re-execution. Its fire site carries the invalidated load's `rob_idx` and `sre_id` on `violation_signal` (ADR 0042), so Commit's SRE cancel test works for this origin too.
- **Snoop-driven re-execution** (Section 1.7): always active regardless of `LSQCheckLoads`; under TSO all loads younger than a matching load are force-squashed.
- **StoreSet training:** `{store_pc, load_pc, store_seq, load_seq}` forwarded LSQ→IEW Control→IQ via `violation_signal`.

> **Snoop recovery path vs. `violation` (issue 1.5, cross-ref §1.7):** the snoop-driven re-execution above does **not** raise the `violation` CallerIfcCL (§1.4). `checkSnoop` sets a `ReExec` fault on the matching load (`lsq_unit.cc:496-502`) and does **not** set `memDepViolator`; the fault propagates to Commit via the standard writeback path, and Commit originates the squash of the faulting load (and, under TSO, younger loads). The sticky `violation` signal is reserved for the **store-on-load** and **load-on-load** CAMs above; the two recovery mechanisms are distinct. StoreSet training (the bullet above) is fed only by the `violation` path, not by snoop re-execution.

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
- **AMO dual response (LEGACY — superseded by ADR 0024 Decision 3 below):** ~~combinational `execute_resp(is_load=0)` at execute (address computed, issued to D-Cache) **plus** an asynchronous `execute_resp(is_load=1)` carrying the old memory value when the D-Cache completes the atomic.~~ Superseded by the LQ+SQ pair model.
- AMOs/SCs are squash-immune (`canWB==1` survives squash); no forwarding from AMO SQ entries.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 3 (AMO as LQ+SQ pair, no dual response):** AMO instructions (AMOADD, AMOSWAP, LR/SC, etc.) allocate **BOTH an LQ entry (for the read/old value) AND an SQ entry (for the write/new value)** at dispatch. The legacy "AMO dual response" bullet above is **superseded** — no dual-response mechanism is needed.
>
> **Mechanism:**
> - At dispatch: `insert_load(seqnum, tid, pc, strictly_ordered=False) → lq_idx` allocates the LQ entry; `insert_store(seqnum, tid, pc, is_atomic=True, is_sc=False, mem_size=...) → sq_idx` allocates the SQ entry. The LQ entry is marked `is_atomic=True` (§2.1); the SQ entry is marked `is_atomic=True` and `non_spec=True` (§2.2).
> - At execute: the LQ entry reads the old value via the normal load path (`dcache_resp` → `lsq_execute_resp`). The SQ entry writes the new value via the normal store path (`store_complete`).
> - **Forwarding CAM skip:** the LQ entry's `is_atomic` flag is checked in the SQ forwarding CAM (§2.4) to SKIP the AMO's own SQ entry — the LQ needs the OLD value, not the new value written by the SQ.
> - **Atomicity:** the SQ entry's `non_spec` flag gates execution until Commit sends `nonSpecInstReady(seqnum)` (§1.13). Atomicity is enforced by LSQ TSO ordering (the SQ doesn't commit until the LQ completes).
> - **No `store_complete` signature change** needed for AMO old value — two separate entries, two separate responses.
>
> **Consequences:** AMOs consume 2 LSQ entries (1 LQ + 1 SQ) instead of 1. Multi-core atomicity is a known limitation (requires D-Cache AMO support for true atomicity; the LSQ TSO ordering provides single-core correctness). See "AMO as LQ+SQ pair" in CONTEXT.md (LSQ Round 10).

> **AMO metadata consumption (pyisa ADR 0002):** for AMO instructions the LSQ consumes the effective address from the pyisa FU's `Result.eff_addr` (forwarded via WriteBack's `fu_complete_eff_addr`, §1.2) and reads the following decode-scope fields directly from the pyisa **Instruction object** (NOT as separate Bits wires — ADR 0002 three-way classification):
> - `inst.amo_op` — the AMO operation (ADD/SWAP/XOR/AND/OR/MIN/MAX/MINU/MAXU from funct5). Decode-scope metadata.
> - `inst.size` — access size in bytes (from funct3). Decode-scope metadata.
> - `rs2` — the AMO source operand data value. Already present on `fu_operand` as a source-operand data value (NOT re-read from the Instruction object).
>
> The LSQ performs the memory read-modify-write using `eff_addr` + `inst.amo_op` + `inst.size` + `rs2`. The `eff_addr` is operand-dependent (pyisa `compute()` produces it); `amo_op`/`size` are encoding-derivable (decode produces them on the Instruction object); `rs2` is a source-operand data value. This matches the ADR 0002 placement of the AMO RMW side effect in this LSQ CL spec.

> **LR/SC metadata consumption (pyisa ADR 0002):** for LR/SC instructions the LSQ consumes `eff_addr` from the pyisa `Result` (forwarded via WriteBack) and reads the following decode-scope fields from the Instruction object:
> - `inst.opClass` — distinguishes `LrOp` (LR) from `ScOp` (SC); the LSQ derives `is_lr`/`is_sc` from it. Decode-scope metadata.
> - `inst.size` — access size in bytes (from funct3). Decode-scope metadata.
>
> Behavior:
> - **LR:** set the LL reservation at `eff_addr` (`reservation_valid[tid]=1`, `reservation_addr[tid]=eff_addr`). The load portion proceeds through the normal load path (§3.3).
> - **SC:** check the reservation combinationally; if reserved, write `rs2` (source operand data value on `fu_operand`) to `eff_addr` via the normal store writeback path (§3.5) and clear the reservation; if not reserved, fail with a 1-cycle `WritebackEvent` carrying the failure result (existing SC-failure path). The `is_sc` flag (already captured at `insert_store`) drives the §3.5 SC-reservation check.
>
> The reservation set/clear is a side effect placed in this LSQ CL spec per ADR 0002; the `eff_addr` it operates on is the pyisa-computed value, not recomputed locally.

### 3.10 Strictly-Ordered / Predicated-False / Prefetch Loads

- **Predicated-false load** (`memAccPredicate=0`): bypass DTLB/CAM/D-Cache; `execute_resp` combinational same cycle with zero result.
- **Strictly-ordered load** not at LQ/ROB commit head: **polls internally** (GAP-4B/ADR 0020: LSQ-owns-re-execution). The load stays in `fsm='translated'` with `eff_addr_valid=True`, re-checking `local_idx == lq_head` each cycle. When `commit_loads` advances the head past this entry, it proceeds to forward/D-Cache. The old `reschedule_to_iq` path (which cleared `eff_addr_valid` and notified the IQ to re-issue) has been removed — the IQ is no longer in the re-execution loop. Note: `eff_addr_valid` remains True while polling, so the entry is visible to CAM/snoop scans (a divergence from gem5's `effAddrValid(false)` + `rescheduleMemInst()` pattern at `lsq_unit.cc:1361`).
- **Data-prefetch load:** skips SQ CAM scan, still accesses D-Cache.
- **Load-commit hold (Design B, 2026-09-26, ADR 0042 correction; supersedes the lrsc FINAL mechanism of 2026-08-28):** independent of the polling above, the `commit_loads` head-pop is gated by the entry's **materialised `older_stores_scanned` bit**: a load whose bit is UNSET (some older store has not yet run its violation scan) may not pop from the LQ head / commit. The bit is re-derived each cycle from the SQ's per-thread `state_sq_oldest_unscanned[tid]`; it becomes SET when the oldest un-scanned store translates and the SQ pushes the advanced value. The retired `youngest_older_store_sq_idx` pointer and its `clear_youngest_pointer` broadcast no longer exist.

### 3.11 Squashed Bypass (pyisa ADR 0002, lazy squash at issue time)

> **Update (ADR o3_execute 0020, 2026-07-23):** This squashed-bypass path is the **primary** squash mechanism for memory instructions in the post-0020 model. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is eliminated; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The squashed-bypass description below (already referencing pyisa ADR 0002 lazy squash) is consistent with the post-0020 model — no content changes needed; this notice confirms ADR 0020 alignment.

**Description:** When the IQ issues a memory instruction with the `squashed=true` flag (lazy squash detection at issue time — the IQ compared `inst.seqNum` against the per-thread `squash_boundary[tid]` control signal and found the instruction younger than the boundary), the LSQ **skips the actual memory access entirely** and short-circuits to completion signaling. This mirrors the FUPool squashed-bypass path ([FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3.2): squashed instructions never perform their side effect, but they still propagate completion so the wakeup chain does not deadlock and the instList entry is released.

**Trigger:** `execute_load` / `execute_store` CalleeIfcCL with `squashed=true` in the request flags (§1.2 squashed-issue flag note). Entry FSM == `Idle`.

**Behavior on a squashed issue:**
- **SKIP** DTLB translation, SQ CAM forward, D-Cache request, AMO RMW, LR reservation set, SC reservation check, violation scan — no memory access of any kind executes.
- **SKIP** any `state_*` mutation that would mark the entry as having executed memory (`eff_addr_valid` stays 0, `canWB` is NOT set, `data` is NOT captured, no `dcache_req`/`dtlb_req` issued). The LQ/SQ entry is freed by the normal squash walk (§3.8) — the bypass does not keep it alive as an executed entry.
- **SEND** `execute_resp` (§1.4) to WriteBack with `squashed=true` (carried in `fault`/`flags` or a dedicated `squashed` arg on `execute_resp`, matching the WriteBack `fu_complete_squashed` semantics of [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.1). WriteBack uses this to skip the PhysRegFile write + Scoreboard set + ROB update while **still** calling `wakeDependents` (propagating wakeup to dependents, who may themselves be squashed and bypassed — the wakeup chain must complete to avoid `wbOutstanding` leak and deadlock, per pyisa ADR 0002).
- **SEND** `fu_or_lsq_done_idx` (§1.10) to the IQ with the instruction's `instList_idx`, so the IQ releases the instList entry (drops the Instruction object reference → Python GC frees it). Without this, squashed instructions would leak in instList since Commit no longer walks instList (pyisa ADR 0002).

**Pseudo-code** (inserted at the top of `up_once_load` / `up_once_store`, before the predicated-false fast path):
```
def up_once_load():
    if pending_exec_load is None: return
    (inst, tid, lq_idx, vaddr, size, flags, squashed) = pending_exec_load
    if squashed:
        # Squashed bypass: skip all memory access, signal completion.
        execute_resp(inst.seqnum, tid, is_load=1, fault=NoFault,
                     result=0, forwarding_valid=0, squashed=True)   # → WriteBack
        fu_or_lsq_done_idx(inst.instList_idx)                       # → IQ (instList release)
        next_lq_fsm[lq_idx] = Complete                              # freed by §3.8 squash walk
        pending_exec_load = None
        return
    # ... normal load path (predicated-false check, Stage A/B/C) ...

def up_once_store():
    if pending_exec_store is None: return
    (inst, tid, sq_idx, vaddr, size, data, flags, squashed) = pending_exec_store
    if squashed:
        # Squashed bypass: skip EA capture / data capture / violation scan / canWB set.
        execute_resp(inst.seqnum, tid, is_load=0, fault=NoFault,
                     result=0, forwarding_valid=0, squashed=True)   # → WriteBack
        fu_or_lsq_done_idx(inst.instList_idx)                       # → IQ (instList release)
        # NOTE: canWB is NOT set — AMO/SC squash-immunity (§3.9) does NOT apply
        #   to the squashed-bypass path; a squashed AMO/SC executes no memory
        #   side effect, so it must NOT survive the squash walk. The entry is
        #   freed by §3.8 (canWB==0 → invalidated).
        pending_exec_store = None
        return
    # ... normal store path (Stage A/B/C) ...
```

> **`canWB` invariant on squashed bypass:** the §3.9 statement "AMOs/SCs are squash-immune (`canWB==1` survives squash)" applies only to AMO/SC instructions that **actually executed** (reached Stage B and set `canWB=1` before the squash boundary was established). A squashed-bypass AMO/SC never reaches Stage B, never sets `canWB`, and is therefore invalidated by the §3.8 squash walk like any other uncommitted entry. This prevents a squashed AMO/SC from leaking a phantom D-Cache writeback.

> **Timing:** the squashed bypass is combinational (same cycle as `execute_load`/`execute_store` accept) — `execute_resp` and `fu_or_lsq_done_idx` fire from `@update_once` in the same cycle the request was buffered. This matches the FUPool 1-cycle / squashed-bypass completion timing.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Squashed-bypass path (refined, gap C6):** the squashed-bypass path is confirmed as a mandatory LSQ behavior. When the IQ issues a memory instruction with `squashed=True` (detected at issue time per lazy squash — the `squashed` arg on the refined `execute_load`/`execute_store` signatures in §1.2), the LSQ skips ALL memory access (DTLB, CAM, D-Cache, AMO RMW, LR/SC) and short-circuits to completion: sends `execute_resp(squashed=True)` to WriteBack AND `fu_or_lsq_done_idx(inst_list_idx)` to IQ immediately. The `squashed` flag is carried on the execute-time interface (§1.2). This keeps the wakeup chain alive (WriteBack still calls `wakeDependents`) and prevents instList leaks (pyisa ADR 0002). The pseudo-code above is the authoritative implementation. See "Squashed-bypass path" in CONTEXT.md (LSQ Round 10).

### 3.12 FENCE Ordering (pyisa ADR 0002)

> **Update (ADR o3_execute 0020, 2026-07-23):** The "or MemDepUnit" wording in the description below is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is eliminated; the LSQ owns memory-instruction re-execution and FENCE ordering. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The detailed ADR 0024 notice further below (line 1124) refines this: FENCE ordering is owned entirely by the LSQ via `loadBarrierSNs`/`storeBarrierSNs` CAMs. The description below is retained as the pre-0020 model.

**Description:** FENCE (and FENCE.I) instructions enforce memory ordering. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the FENCE predecessor/successor sets are encoding-derivable (decode-scope) fields on the pyisa Instruction object — `compute()` does not produce them. The LSQ (or MemDepUnit, depending on where ordering is enforced — see [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)) reads them directly from the Instruction object.

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — LSQ-owned FENCE barrier SN sets (gap M1, refines §1.13):** the "or MemDepUnit" wording above is **superseded** — the MemDepUnit is deleted per ADR 0024 Decision 2, and FENCE ordering is owned entirely by the LSQ. The LSQ holds `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU per ADR 0020 decision 4, confirmed by ADR 0024). At dispatch-time `insert_load`/`insert_store`, if the inst is a FENCE, the LSQ adds its seqnum to the appropriate barrier set (decoded from `inst.fence_pred`/`inst.fence_succ`). FENCE does NOT allocate an LQ/SQ entry — it is tracked only in the barrier SN sets. Younger memory ops of matching type gate on the set (predecessor set must drain before successor set issues). When FENCE reaches commit, Commit sends `fence_complete(seqnum)` (§1.3) to the LSQ → the LSQ removes `seqnum` from the set → younger ops unblock. See "LSQ-owned non-speculative handling (refined)" in CONTEXT.md (LSQ Round 10).

**Metadata consumed from the Instruction object:**
- `inst.fence_pred` — predecessor set (which prior memory ops must complete before this FENCE). Decode-scope, from the immediate field.
- `inst.fence_succ` — successor set (which subsequent memory ops must wait until after this FENCE). Decode-scope, from the immediate field.

**Ordering enforcement (side effect, per ADR 0002 three-way classification):**
- The FENCE acts as a barrier: prior memory operations in the `fence_pred` set must be drained (stores written back to the D-Cache, loads completed) before the FENCE retires; subsequent memory operations in the `fence_succ` set must not issue past the FENCE until it retires.
- The `has_stores_to_wb[tid]` commit gate (§1.4 Barrier-LSQ interaction, Issue 12) is the existing mechanism that drains prior stores before a barrier retires — the FENCE reuses it. ~~The IQ/MemDepUnit serializes younger `fence_succ` memory ops behind the FENCE via the dependency graph.~~ <!-- ADR 0024 --> Per ADR 0024, the LSQ serializes younger `fence_succ` memory ops behind the FENCE via the `loadBarrierSNs`/`storeBarrierSNs` CAMs (LSQ-owned, not IQ/MemDepUnit-owned — the MDU is deleted).
- FENCE performs no D-Cache access and carries no data; its `execute_resp` is combinational (the FUPool's no-op fallback per ADR 0002 consequences) and `fu_or_lsq_done_idx` (§1.10) is sent to release the instList entry.

> **FENCE vs. AMO/LR/SC metadata source:** all three (AMO, LR/SC, FENCE) read decode-scope metadata from the pyisa Instruction object per ADR 0002 — none of `amo_op`/`opClass`/`size`/`fence_pred`/`fence_succ` are produced by `compute()` or carried as separate Bits wires. Only the operand-dependent `eff_addr` (for AMO/LR/SC) comes from the `Result`. FENCE has no `eff_addr` (no memory access).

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
| Squashed bypass (load/store/AMO/SC) | 0 cycles (combinational) | §3.11 — `squashed=true` issue skips all memory access; `execute_resp`+`fu_or_lsq_done_idx` same cycle. Mirrors FUPool squashed-bypass timing |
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
        partial   ──stall (internal polling)──> replay on store completion
        no hit    ──dcache_req(paddr,is_load=1)──> D-Cache
D-Cache ──dcache_resp(data)──> [pending_dcache_resp] ─@update_ff─> state_lq=Complete
                                  └──execute_resp(forwarding_valid=0, data)──> WriteBack
Commit ──commit_loads(seqnum)──> [pending_commit_load] ─@update_ff─> pop LQ head (free entry)
```

### 5.2 Store: Dispatch → Issue → Commit → D-Cache Writeback

> **Update (ADR o3_execute 0032, 2026-07-23):** The "IEW Control" peer referenced in the data-flow diagram below (`violation──> IEW Control`) is **merged into IEWCL** per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted). The `violation`, `load_retry`/`load_block`, `cache_unblocked`, and `squash_complete` signals now terminate at IEWCL (the merged IEWControl), not at a separate IEWControl block. The signal contracts (direction, payload, timing) are unchanged — only the consumer block identity changes. See [CONTEXT.md](../changes/o3_execute/CONTEXT.md) for the IEWCL-as-merged-IEWControl consolidation. The data-flow diagram below is retained as the pre-0032 model.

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

> **Update (ADR o3_execute 0020 + 0032, 2026-07-23):** The data-flow diagram below references both "IEW Control" and "MemDepUnit". Per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted), IEW Control is **merged into IEWCL** — the `violation`/`violation_ack`/`squash` signals now terminate at IEWCL (the merged IEWControl), not at a separate IEWControl block. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is **eliminated** — the "IEW Control→IQ→MemDepUnit (StoreSet training)" path is removed; StoreSet training is now owned by the LSQ-internal StoreSetCL sub-block (§1.11) directly (the LSQ queries StoreSetCL at dispatch and trains it on violation). The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The data-flow diagram below is retained as the pre-0020/0032 model.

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
D-Cache ──snoop_inv(addr, is_resp)──> [pending_snoop]
  @update_once: scan in-flight LQ entries (combinational)
    matching load (valid && eff_addr_valid && !completed):
      clear `completed`
      re-issue dcache_load_pa_req with EXISTING phys_addr  (NO DTLB re-trigger)
      set `possible_load_violation`
    under TSO: force_squash=True → all younger same-tid loads also ReExec'd
    LL/SC: clear state_reservation_valid[tid] on is_lr match
  ──snoop_resp──> D-Cache (same cycle)

  NOTE: committed loads are NOT scanned — already popped from LQ by commit_loads.
        A snoop arriving after commit is a normal coherence event, not a violation.
```

---

## 6. Control FSM States

### 6.1 Per-LQ-Entry FSM (3 bits)

| State | Description |
|-------|-------------|
| `Idle` | Allocated, awaiting issue. `execute_load` accepted. |
| `Translating` | DTLB request in flight; `eff_addr_valid=0`. Execute args (vaddr/size/flags) saved to entry state in Stage A. Waiting on `dtlb_resp`. |
| `Translated` | DTLB hit committed at edge (`eff_addr_valid=1`, `phys_addr` set). Transient resume state — `up_once_load_translated` re-runs Stage B (forward CAM) / Stage C (D-Cache req) from saved entry state. |
| `WaitingResp` | D-Cache load in flight (no forward); waiting on `dcache_resp`. |
| `Complete` | Result delivered via `execute_resp`; awaiting commit to free the entry. |
| `Stalled` | Partial-forwarding stall; `stalled=1`, waiting on stalling store completion → replay to IQ. |

**Transitions:** `Idle`→`Translating` (execute_load, needs translation) or `Idle`→`WaitingResp`/`Complete` (execute_load, paddr already valid + forward/DCache). `Translating`→`Translated` (DTLB hit applied at edge — issue 1.1/2.1/2.4/2.6a fix; was `Translating`→`Idle` which dropped the resume). `Translated`→`WaitingResp`/`Complete` (forward hit or D-Cache req issued from saved entry state) or `Translated`→`Stalled` (partial overlap) or `Translated`→`Translated` (D-Cache port unavailable, retry next cycle). `WaitingResp`→`Complete` on `dcache_resp`. `Stalled`→`Idle` on stalling-store completion (replay). `*`→`Idle` cleared on commit/squash.

### 6.2 Per-SQ-Entry FSM (3 bits)

| State | Description |
|-------|-------------|
| `Idle` | Allocated, awaiting issue. `execute_store` accepted. |
| `Translating` | DTLB in flight. Execute args (vaddr/size/flags AND `data`) saved to entry state in Stage A. |
| `Translated` | DTLB hit committed at edge (`eff_addr_valid=1`, `phys_addr` set, `data` already saved). Transient resume state — `up_once_store_translated` re-runs Stage B (EA + `canWB` capture) / Stage C (violation scan) from saved entry state. |
| `Executed` | EA + data captured; `canWB` set if AMO/SC. Awaiting commit (regular store) or writeback (AMO/SC). |
| `Committed` | `canWB=1`, packet may be/has been sent to D-Cache. Awaiting completion → head pop. |

**Transitions:** `Idle`→`Translating` (execute_store). `Translating`→`Translated` (DTLB resp applied at edge — issue 1.1/2.1/2.4 fix; was `Translating`→`Executed` whose "data captured at edge" claim was false because Stage B never ran after translation). `Translated`→`Executed` (Stage B runs from saved entry state: captures `data` via `next_sq_data`, runs violation scan, sets `canWB` for AMO/SC). `Executed`→`Committed` (`commit_stores` sets `canWB`). `Committed`→freed (D-Cache completion → batch head pop). `Idle`/`Translating`/`Executed` (with `canWB==0`) → freed on squash; `Committed` (`canWB==1`) survives squash.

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
| All `pending_*` buffers (incl. `pending_dcache_resp` FIFO, `pending_resp_lookup`, `pending_dcache_retry`/`pending_dcache_block`/`pending_load_retry`/`pending_load_block`, `pending_violation_ack`, `pending_store_complete`, `pending_tlbi_inv[tid]`) | empty/None |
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
| `DTLBPorts` | 1 | DTLB translation ports per cycle (issue 4.2; typically 1, may equal `LoadPorts + StorePorts` for a fully-parallel DTLB). Bounds `dtlb_ports_free`; excess execute requests in a cycle stay in `pending_exec_*[p]` for the next cycle (round-robin arbitration, §1.2/§1.6). |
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
