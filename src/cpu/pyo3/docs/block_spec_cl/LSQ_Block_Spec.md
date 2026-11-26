# LSQ — Load/Store Queue Block Specification (CL Model)

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the authoritative LSQ block spec).** Replaced by [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) — LSQv2 Block §8's disposition row reads "`LSQ_Block_Spec.md` — **deleted** — replaced by this spec". The v1 sub-block set ([LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md), [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md), [LSQParentCL_SubBlock_Spec.md](LSQParentCL_SubBlock_Spec.md), [StoreSetCL_SubBlock_Spec.md](StoreSetCL_SubBlock_Spec.md)) is superseded likewise ([DTLBProbeCL_SubBlock_Spec.md](DTLBProbeCL_SubBlock_Spec.md) is the one v1 sub-block **kept + amended** at cutover). This file is retained as historical record only — do not implement from it. Authority: [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md).

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md) — LSQ is a datapath sibling of IEW (ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (ADR 0007):** datapath — [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md); shared — [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md); control-plane — [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) (`IQ_Block_Spec.md` and `MemDepUnit_Block_Spec.md` are sub-blocks inside IEW, not LSQ siblings)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`
> **External collaborators:** D-Cache, DTLB (memory subsystem), Commit (Control), IEW Control (squash/drain/retry), StoreSetCL (LSQ sub-block, StoreSet prediction + training), WriteBack (Phase C result routing + in-flight tracking)
> **ADRs:** [0007-iew-control-datapath-split.md](../superpowers/o3_execute/adr/0007-iew-control-datapath-split.md) — LSQ relocated as IEW datapath sibling (not a child); [0013-full-tlbi-controller.md](../superpowers/o3_execute/adr/0013-full-tlbi-controller.md) — full TLBI controller integration (`tlbi_inv` / `tlbi_sync_comp`); [pyisa 0002 — Scope Boundary](../superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) — LSQ consumes pyisa-computed `eff_addr` (from the FU `Result`, forwarded via WriteBack) + Instruction-object decode-scope metadata (`amo_op` / `opClass` / `size` / `fence_pred` / `fence_succ`) for memory operations; LSQ signals `fu_or_lsq_done_idx` to the IQ for instList lifecycle management (§1.10)

> **Revision (2026-09-30, LSQ refactor; batch 1/12 spec-first):** parameter tree rebuilt (LoadPorts=3 / storeAddrPorts=2 / storeDataPorts=2 / LoadInsertPorts=4 / StoreInsertPorts=4 / DependentBroadcastWidth=4 / DcacheReadPorts=3 / DcacheWritePorts=1 / DTLBPorts service width with upper bound 5 / independent ResponseBufferDepth; SquashWidth and IssueWidth_Mem removed from this spec), SQ-entry bit semantics redefined (`committed` renamed `issued`, new `sc_released`, `canWB` pure post-commit, `storeInFlight` -> per-thread `storesInFlight` counter), load pipeline FSM chain fixed (shared DTLB `translate_req` at min(DTLBPorts, count)/cycle, multi-slot `translate_result`, `dcache_load_pa_req` at DcacheReadPorts width, resp FIFO = ResponseBufferDepth), STA/STD decomposition (ADR 0027) recorded, dead interfaces removed (§1.8), ADR/CONTEXT links repointed to `../superpowers/...` (Q1-5). ~~Where a target model diverges from the current implementation, THIS spec is authoritative (implementation batches follow).~~ **SUPERSEDED (ADR 0043):** where a target model diverges, [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) and its sub-block set are authoritative; this spec is the historical record.

The LSQ is the Phase B2 memory-access datapath block, a sibling of IEW, FUPool, ReadOperand, and WriteBack within the O3 Execution subsystem (ADR 0007). IEW is the control plane (Dispatch + IQ + MemDepUnit + IEW Control); the LSQ is a datapath sibling, not a child of IEW. It is instantiated **per thread** as a pair of circular SRAM buffers — the Load Queue (LQ) and the Store Queue (SQ) — and arbitrates the D-Cache/DTLB request/response ports. Loads execute speculatively and out-of-order; stores accumulate data at execute and write the D-Cache only at commit (in program order, serialized by `storesInFlight` under TSO).

> **pyisa FU integration (ADR 0002 — pyisa Scope Boundary):** per [pyisa ADR 0002](../superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the LSQ consumes the effective address from the pyisa FU's `Result.eff_addr` (computed by the Mem cluster's `AddressCalcFU.compute()` in Phase B, extracted by `extract_results(result)`, and forwarded to the LSQ via WriteBack's `fu_complete_eff_addr` — see [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.2). The LSQ does **not** recompute the EA. Decode-scope metadata required for memory operations is read directly from the pyisa **Instruction object** (carried on `fu_operand` / the execute request, NOT as separate Bits wires): `inst.amo_op` (AMO operation — ADD/SWAP/XOR from funct5), `inst.opClass` (distinguishes `LrOp` vs `ScOp` — `is_lr`/`is_sc`), `inst.size` (access size from funct3), `inst.fence_pred` / `inst.fence_succ` (FENCE predecessor/successor sets). `rs2` (the AMO/SC source operand data) is already present on `fu_operand` as a source-operand data value. The three-way classification of ADR 0002 places memory side effects (AMO RMW, LR/SC reservation, load/store, FENCE ordering) in this LSQ CL spec. The LSQ additionally signals `fu_or_lsq_done_idx` to the IQ (§1.10) so the IQ can release the instList entry once the memory-execute path is complete — this is for instList lifecycle only, NOT for `wakeDependents` (which remains via WriteBack → IQ `wb_wake_seqnum`, ADR 0009).

---

## 1. Interfaces and Signals

All external interfaces are **method-based CL interfaces** (`CalleeIfcCL` = called by others, `CallerIfcCL` = LSQ calls others). Following the CL 5-layer pattern: a `CalleeIfcCL` method only buffers into `pending_*` (Layer 1); persistent LQ/SQ state (`state_*`) is mutated **only** in `@update_ff` (Layer 5); combinational searches (CAM, violation) and external `CallerIfcCL` calls happen in `@update_once` (Layers 2–4). `@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`.

All signals below are shown with symbolic widths. `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`.

### 1.1 IEW Dispatch → LSQ: `insert_load` / `insert_store` (CalleeIfcCL)

Called by IEW dispatch when an instruction is routed to the LSQ (IsLoad→LQ; IsStore/IsAtomic/IsStoreConditional→SQ). The method buffers the request; the actual SRAM write and tail advance commit at the next clock edge.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `insert_load` | `(seqnum, tid, pc, strictly_ordered=False, is_atomic=False, mem_size=0, is_lr=False, is_data_prefetch=False, dest_phys_reg=0, dest_valid=True, is_signed=False, is_acquire=False, sq_idx=-1, force_virt=False, rob_idx=0, alloc_no=0, dispatch_slot=-1, sre_id=-1) → lq_idx` | any free slot of `pending_ins_load[tid][LoadInsertPorts]` | `pending_ins_load[tid][LoadInsertPorts]` (LoadInsertPorts = 4) | `@update_ff` writes `state_lq[tail]` and advances tail/count per accepted slot |
| `insert_store` | `(seqnum, tid, pc, is_atomic=False, mem_size=0, is_sc=False, is_fence_store=False, cache_maintenance=False, cbo_type=0, is_release=False, barrier=False, dest_phys_reg=0, dest_valid=True, amo_op="", force_virt=False, rob_idx=0, alloc_no=0, dispatch_slot=-1) → sq_idx` | any free slot of `pending_ins_store[tid][StoreInsertPorts]` | `pending_ins_store[tid][StoreInsertPorts]` (StoreInsertPorts = 4) | `@update_ff` writes `state_sq[tail]` and advances tail/count per accepted slot |
| `violation_ack` | `(tid)` | always | `pending_violation_ack[tid]` | `@update_ff` clears `state_violation_valid[tid]`, `state_violator_store_seq[tid]`, `state_violator_load_seq[tid]` (and the PC fields in §2.3). Sticky+ack handshake — see ADR 0003. |

> **`violation_ack`** is an IEW Control→LSQ **control** input (not a dispatch insert); it is listed here per the resolution in ADR 0003 / `0001-o3-execute-review-resolutions.md` §7 [C6]. It acknowledges receipt of the sticky `violation` output (§1.4) and clears the held violator payload.

> **`dest_valid` (ACT4 x0-poison fix, plan-set 2026-11-24, ruled (a) 2026-11-25):** `insert_load`/`insert_store` carry a dest-existence bit next to `dest_phys_reg`, stamped by Dispatch from the renamed dest list (non-empty ⇒ valid) and stored on the LQ/SQ entry. It exists because Decode §3.7.3 discards an x0 destination (no dest is renamed), so a dest-less load/AMO/SC has NO valid `dest_phys_reg` — the phys field is then don't-care and must never be defaulted to 0-as-target (0 is x0's fixed phys reg; writing it poisons every later x0 read). At every LSQ completion site (§1.4), register side effects are conditional on `dest_valid`: the `execute_resp` register payload is suppressed (the bundle carries `dest_valid` and WriteBack derives the effective `dest_count` from it — see §1.4) and `sb_setReg` is not fired. The resp itself still fires: ROB completion, fault handling and retirement are unchanged; the instruction executes fully (address, memory access, faults) and wakes nothing. Scope: loads, AMO (LQ path), and the SC result writeback (SQ entry). The vector/MergeBuffer completion path is out of scope (LSQ v1 does not fully support vector).

> **Insert multi-slot (Revision 2026-09-30, LSQ refactor):** Dispatch may insert up to `LoadInsertPorts` (=4) loads and `StoreInsertPorts` (=4) stores per thread per cycle — one per free pending slot; the `@update_ff` commit walks all accepted slots. **Capacity:** `insert_*_rdy` is the AGGREGATE of free pending slots only; the per-thread queue-capacity check (`state_lq_count[tid] < LQSize`) is a **hard-raise** inside the method — Dispatch does NOT pre-check counts here; it consumes the `free_lq_entries[tid]`/`free_sq_entries[tid]` backward-bus broadcasts (§1.4 status outputs) to keep insertion within capacity (the LSQ-side `rdy()` merely serializes the pending slots; a full-queue insert that slipped past the broadcast raises — BUGFIX rationale at `lsq_parent_cl.py:828-839`). **Signatures:** `insert_load` carries `mem_size` (N2/ADR 0024 D6) in the implemented argument order (Q2-10) — `size`/`is_lr` are INSERT-time fields and are NOT execute args (§1.2). `is_atomic`/`is_sc` are stored on the SQ entry at insert (§2.2); `canWB` is NOT set at any execute path (pure post-commit, §3.5).

> **ADR 0020 update (2026-07-06):** `insert_load`/`insert_store` additionally perform **StoreSet prediction** at dispatch time. The LSQ queries the StoreSetCL sub-block (§1.11) via `check_inst(pc)` to obtain a predicted producer store seqnum. If a producer is predicted, the LSQ sets bit `lq_idx` in the producer SQ entry's `dependents` bit vector (width `LQSize`, §1.12) and increments the LQ entry's `pending_producers` counter. This replaces the prior IQ→MemDepUnit `insert` path — the LSQ owns prediction directly. See ADR 0020 decisions 1 & 3 and the "LSQ-owns-re-execution" / "Dependent-loads bit vector" glossary terms in CONTEXT.md (LSQ Round 8).

<!-- ADR 0024 -->
> **ADR 0024 update (2026-07-07) — Decision 1 (dispatch-time insert with combinational return):** the signatures above return the allocated index **combinationally** (a READ of `state_lq_alloc[tid]`/`state_sq_alloc[tid]`; the tail increment is still committed by `@update_ff` — the CL 5-Layer violation is acceptable because the method only READS the tail pointer). The signatures shown supersede the pre-0024 `inst: DynInst` form; the per-entry `inst`/DynInstPtr is NOT carried at all — the legacy `inst_list_idx` execute argument (the pyisa ADR 0002 instList-release key) was **REMOVED (2026-10-01 dead-interface sweep)**: ADR 0028 eliminated the instList (IQ entry freed at issue) and ADR 0033 §10 moved LDA deallocation to `fu_real_complete(cluster_id, iq_local_id)`, leaving the argument write-only. IEW stores the returned `lq_idx`/`sq_idx` in the DynInst and passes it to `execute_load`/`execute_store_addr` at execute time. See "Dispatch-time LSQ allocation (refined)" in CONTEXT.md (LSQ Round 10).
>
> **Design B/C fields (plan-set 2026-09-26, ADR 0042):** `dispatch_slot` is the within-bundle program-order slot (Dispatch's `view_idx`), used to decide same-cycle load/store age in `up_process` (Design C; default `-1` = not supplied, a **hard error** if a genuine same-cycle pair is ever evaluated with it). `sre_id` is the load's SRE id, latched for the store→load and load-on-load violation fire sites so Commit's SRE cancel test can index the load's epoch (Design B; `-1` = not supplied). The SQ entry's own monotone allocation index `sq_alloc` is not an insert argument — it is captured from `state_sq_alloc_count` at insert (§2.2).

### 1.2 IQ Issue → LSQ: `execute_load` / `execute_store` (CalleeIfcCL)

Called by the IQ when a memory instruction is issued (all register dependencies resolved (MemDepUnit eliminated per ADR 0020 — LSQ owns memory-dep re-execution)). For LSU instructions the effective address is computed in Phase B by the FU and is passed in; the LSQ performs DTLB translation (Phase B2) and the D-Cache/forwarding access.

> **ADR 0020 update (2026-07-06):** the prior "all register + MemDepUnit dependencies resolved" wording is superseded — the MemDepUnit per-instruction tracking layer is eliminated (ADR 0020 decision 5). The IQ's `mem_deps_ready` scoreboard bit for memory instructions is always 1; the IQ's role for memory instructions is narrowed to (1) source-operand readiness tracking and (2) first-issue trigger via `execute_load`/`execute_store`. Once first-issue happens, the IQ releases the instList entry and the LSQ owns all subsequent re-execution state (the LQ entry itself is the replay slot — see "LSQ-owns-re-execution" in CONTEXT.md, LSQ Round 8).

| Method | Args | `rdy()` | Buffered to | Action site |
|--------|------|---------|-------------|-------------|
| `execute_load` | `(lq_idx, vaddr, tid, squashed=False, predicated=False, cluster_id=0, iq_local_id=0)` | entry FSM == `Idle` && `!stalled[lq_idx]` && **any** `pending_exec_load[p] is None` | `pending_exec_load[LoadPorts]` (per-slot, LoadPorts = 3) | `@update_once`: `translate_req` (shared DTLB) → `translate_result` (multi-slot) → `fsm='translated'` → forward CAM / `dcache_load_pa_req` (§3.3) |
| `execute_store_addr` (STA) | `(sq_idx, vaddr, tid, squashed=False, cluster_id=0, iq_local_id=0)` | entry FSM == `Idle` && **any** `pending_exec_store_addr[p] is None` | `pending_exec_store_addr[storeAddrPorts]` (per-slot, storeAddrPorts = 2) | `@update_once`: DTLB translate → PA known → violation scan push (§3.4). An SC's write-engine eligibility is `sc_released`, set ONLY by `nonSpecInstReady`→`non_spec_release` at the ROB head (§1.13/§3.5) — `canWB` is never set for an SC, not here and not by `commit_stores` (chkassert). |
| `execute_store_data` (STD) | `(sq_idx, data, tid, squashed=False)` | entry `data_valid == 0` && **any** `pending_exec_store_data[p] is None` | `pending_exec_store_data[storeDataPorts]` (per-slot, storeDataPorts = 2) | `@update_once`: capture `data` + `data_valid` on the entry. STD is issued by ReadOperand and does NOT go through the IQ/FUPool. |

> **ADR 0027 (STA/STD store decomposition — replaces the legacy unified `execute_store`):** the legacy unified `execute_store(sq_idx, vaddr, size, data, tid, …)` CalleeIfcCL is REMOVED — stores are ALWAYS decomposed into STA (`execute_store_addr`: vaddr + DTLB trigger, sourced from the AddressCalcFU) and STD (`execute_store_data`: data + `data_valid`, sourced from ReadOperand, bypassing FUPool). No backward compat. The ADDR and DATA halves arrive **order-independently**: the violation scan runs at PA-known (STA half's translation completes) regardless of data, and the write engine self-gates on `eff_addr_valid AND data_valid` (§3.5). `size` and `is_lr` are INSERT-time fields (`mem_size` on `insert_load`/`insert_store`, §1.1) and are NOT execute args (Q2-2; N2/D6) — the implemented `execute_load` signature drops them and adds the ADR 0033 params (`predicated` = GAP-R3-1 predicated-false fast path; `cluster_id`/`iq_local_id` = ADR 0033 §10 `fu_real_complete` IQ backfill).

`lq_idx`/`sq_idx` are the dispatch-allocated entry indices (echoed back from the DynInst). `vaddr` is the Phase-B effective (virtual) address. The LSQ does **not** compute the EA.

> **`vaddr` source — pyisa ADR 0002:** the effective address carried on `execute_load`/`execute_store_addr` is the pyisa FU's `Result.eff_addr`, computed by the Mem cluster's `AddressCalcFU.compute()` in Phase B and forwarded to the LSQ via WriteBack's `fu_complete_eff_addr` (see [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.2). Decode-scope metadata needed by the LSQ for AMO/LR/SC/FENCE (`inst.amo_op`, `inst.opClass`, `inst.size`, `inst.fence_pred`/`inst.fence_succ`) is read directly from the pyisa Instruction object carried on the `inst` argument (NOT as separate Bits wires — per ADR 0002's three-way classification). See §3.9 (AMO/SC), §3.12 (FENCE). `rs2` for AMO/SC is already present as a source-operand data value on the execute request.

> **Squashed-issue flag (pyisa ADR 0002, lazy squash):** the IQ performs lazy squash detection at issue time (comparing `inst.seqNum` against the per-thread `squash_boundary[tid]` control signal). A memory instruction whose seqnum is younger than the boundary is issued with a `squashed=true` flag (carried in `flags`, or as a dedicated `squashed` arg alongside the existing tuple). On a squashed issue the LSQ bypasses the actual memory access entirely (§3.11) — it sends `fu_complete`/`execute_resp` to WriteBack with `squashed=true` (so WriteBack skips the PhysRegFile write but still calls `wakeDependents`) and `fu_or_lsq_done_idx` to the IQ (so the instList entry is released). This mirrors the FUPool squashed-bypass path ([FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3.2).

> **Multi-issue buffering (Issue 14, revised 2026-09-30):** `pending_exec_load` is a per-slot array `[0..LoadPorts-1]` (LoadPorts = 3 — load execute per-cycle accept slots); STA uses `pending_exec_store_addr[storeAddrPorts]` (storeAddrPorts = 2); STD uses `pending_exec_store_data[storeDataPorts]` (storeDataPorts = 2). STA and STD have INDEPENDENT slot pools — an ADDR half and a DATA half never contend for the same slot, and their arrival order is irrelevant. The mem IQ issues up to `NumFUs_Mem = LoadPorts + storeAddrPorts` (=5) AGU ops/cycle (`IssueWidth_Mem` is DELETED); STD is issued by ReadOperand directly and bypasses the IQ/FUPool. Each `@update_once` pass consumes all non-None slots; translation is throttled by the shared DTLB (`translate_req`, `min(DTLBPorts, count)`/cycle, §1.6) — excess slots wait in place (per-slot "consumed" bit gates re-issue); arbitration is round-robin by slot index (issue 4.2). For `Ports==1` an array degenerates to a scalar.

### 1.3 IEW Control / Commit → LSQ: `commit_loads` / `commit_stores` / `ic_squash` (CalleeIfcCL)

> **Source split (ADR 0007):** `commit_loads`/`commit_stores` are called by Commit; `ic_squash` is broadcast by IEW Control (the control-plane sibling). All are `CalleeIfcCL` methods that buffer into `pending_*` and commit at `@update_ff`.
>
> **`ic_drain` REMOVED (2026-10-01 dead-interface sweep):** the IEWControl→LSQ `ic_drain(tid)` CalleeIfcCL and the whole IEW drain broadcast FSM are deleted — the trigger (`stalls_drain[tid]` on the master backward bus) had NO writer anywhere in the model, the per-receiver drain state was write-only (no receiver ever read its flag), and the spec'd drain semantics ("stops issuing new D-Cache/DTLB requests", per-tid `drain_done[tid]` with an in-flight condition) were never implemented (the LSQ-side code only computed an all-threads aggregate from LQ+SQ counts). The interface was block-test-only reachable. fence.i uses the serialize-after mechanism (Commit-side `SquashAfterPending` → squash → fetch-buffer invalidation + `bc_icache_flush`), not a drain handshake. A future pipeline-drain feature reintroduces the handshake by ADR with a live `stalls_drain` producer.

| Method | Args | `rdy()` | Buffered to | Committed by |
|--------|------|---------|-------------|--------------|
| `commit_loads` | `(tid, youngest_seqnum, retire_pos)` | always | `pending_commit_load[tid]` | `@update_ff`: pop LQ head entries up to the retiring head's allocation **position** (`retire_pos`; P7/ADR 0010 — a pop with `retire_pos < 0` is a hard error, no seqnum fall-back), additionally held while the entry's materialised `older_stores_scanned` bit is UNSET (some older store is un-scanned — the bit is the complement of `sq_snap <= state_sq_oldest_unscanned[tid]`, §3.10). `youngest_seqnum` is a diagnostic mirror. |
| `commit_stores` | `(tid, youngest_seqnum, retire_pos)` | always | `pending_commit_store[tid]` | `@update_ff`: walk SQ head→tail in program order, set `state_sq_canWB = 1` for every entry up to `retire_pos`, increment `state_storesToWB` per set bit. `canWB` is **pure post-commit**: `commit_stores` is its ONLY setter, and a **chkassert** guarantees the walk never sees `is_sc` on a not-yet-`canWB` entry (an SC's write-engine eligibility comes from `sc_released`, set by the ROB-head release, §1.13/§3.5 — never from commit). |
| `nonSpecInstReady` | `(rob_idx)` | always | `pending_non_spec_ready` | `@update_ff`: clears the `non_spec` stall on the SQ entry matching `rob_idx` (P2 rob_idx key; atomics / load-acquire / store-release). Replaces the prior IQ→MDU `nonSpecInstReady` path — Commit now signals the LSQ directly (ADR 0020 decision 4). See §1.13. |
| `fence_complete` | `(seqnum)` | always | `pending_fence_complete` | **DELETED per ADR 0041 (implemented 2026-09-26, `c30271d5f5`)** — FENCE anchors an SQ barrier placeholder; see ADR 0041 §6. Historical: `@update_ff`: removes `seqnum` from `loadBarrierSNs`/`storeBarrierSNs` (§1.13), unblocking younger memory ops of matching type. FENCE does NOT allocate an LQ/SQ entry; it is tracked only in the barrier SN sets (moved from MDU per ADR 0020 decision 4). |
| `ic_squash` | `(squashed_num, tid=0, boundary_pos=None)` | always | `pending_squash[tid]` | `@update_once up_squash_walk`: **walk-all** — a single traversal of the whole per-thread partition (no per-cycle width limit; `SquashWidth` is a Commit-side parameter with zero LSQ consumers, removed from this spec). Range key is allocation position (`alloc_no > squash_pos`; `boundary_pos is None` = hard error, P7). SQ rollback predicate = `canWB or sc_released` (§3.8); the **full assertion `squash ∩ canWB = ∅`** holds. Loads with `lda_issued and not completed` get a compensating `fu_real_complete`. (Renamed from `squash` per ADR 0007; source is IEW Control. Implemented arg order is `(squashed_num, tid=0, boundary_pos=None)`.) |

### 1.4 LSQ → WriteBack / IEW Control: `execute_resp` / `violation` / `retry` (CallerIfcCL)

> **Routing split (ADR 0007):** `execute_resp` (the `lsq_execute_resp` bundle CallerIfcCL) is routed to **WriteBack** (the Phase-C completion sink); `violation` is routed to **IEW Control** (the control-plane sibling; IEWCL after ADR 0032). `ro_inst_executed` is DELETED per ADR 0025 — completion arrival IS the executed signal. `squash_complete` is **REMOVED (2026-10-01 dead-interface sweep)** — it was fired but had zero consumers model-wide; the walk-all squash needs no completion handshake (spec §3.8). `violation_ack` (§1.1) and `ic_squash` (§1.3) flow in the reverse direction from IEW Control.

| Method (CallerIfcCL) | Args | Consumer | When asserted (Layer 4 `@update_once`) |
|----------------------|------|----------|------------------------------------------|
| `execute_resp` (CallerIfcCL `lsq_execute_resp`) | **bundle** `LSQExecuteRespBundle` — `create_load(seqnum, tid, result, dest_phys_reg, squashed=False, is_async=True, is_sc=False, cluster_id=0, iq_local_id=0, fault_info=None, dest_valid=True)` (+ store/AMO/SC-fail variants; the bundle also carries `rob_idx`, `alloc_no`, `wbinfo`, `dest_count`, `dest_valid`) | WriteBack | Fired at EVERY completion site: forward hit (combinational, `is_async=False`), D-Cache response (async), store STA-ack, AMO LQ+SQ pair, SC-failure, translation fault (`fault_info` — ADR 0039 F2, below), predicated-false fast path, squashed bypass (§3.11). `is_load` is expressed by the bundle type + `dest_count` (no `is_load` field); `forwarding_valid` is NOT consumed in the CL model (forward = same-cycle Stage-B hit); the bare-int `fault` bundle field is DELETED (no fallback) — the fault payload is the `fault_info` descriptor. The legacy signal-level `lsq_execute_resp_*` wire list is superseded by the bundle. |

> **ADR 0039 F2 — store translation faults trap (2026-08-14):** a store whose
> translation faults now fires a fault-carrying `lsq_execute_resp` (mirroring
> the LQ `fault_complete` path) so the ROB traps. Previously the SQ's
> `set_phys_addr` marked the faulted store completed/committed with no fault
> bundle — the trap never fired (rv64si-p-dirty/napot depend on store
> page-fault traps). The `fault` payload is the ADR 0039 fault descriptor.

> **`dest_valid` on the resp bundle (ACT4 x0-poison fix, §1.1):** `create_load` stamps the completing entry's `dest_valid` on the bundle; the bundle's `dest_count` remains the load-class marker (1 for load/AMO/SC), and WriteBack's conversion (`to_fu_complete_bundle`) DERIVES the effective `dest_count` from `dest_valid` (dest-less ⇒ 0), so a dest-less completion performs no PhysRegFile write while still completing/faulting/retiring through the same resp.
| `violation_signal` (spec alias `violation`) | `(tid, load_seq, load_pc, load_rob_idx, load_sre_id)` | IEW Control | Raised when the store's PA becomes known (translate-time — the TLB-response application sets `eff_addr_valid`): the SQ pushes the scan (`violation_push`) and the same-cycle LQ `up_once_violation_process` — the DUAL CAM of forwarding over the same PA data — selects the **oldest** overlapping younger load by age key and fires (sticky+ack; Q1-7 unified wording, consistent with §3.4/§3.7). **Sticky+ack** (ADR 0003): the signal and its full payload are held asserted from cycle N (detection) until `violation_ack(tid)` is received (§1.1); IEW Control may assert `violation_ack` any cycle after consuming the payload. The **invalidated (younger) load** is the squash target: `load_seq`/`load_pc` are its diagnostic identity (SSIT/LFST training), `load_rob_idx` is the identity anchor for `rob_find` (P1/P7 — 2026-09-25 anchor law), and `load_sre_id` lets Commit's SRE cancel test index the load's own epoch (ADR 0042; `-1` = never supplied is a hard error). Oldest-store-wins arbitration when multiple stores detect violations the same cycle; a second violation on the same thread before `violation_ack` is dropped (not queued). Also drives StoreSet training via LSQ→StoreSetCL (ADR 0017, ADR 0020). |
| `squash_complete` | **REMOVED (2026-10-01 dead-interface sweep)** | — | Was: one-cycle pulse when the squash walk finishes. Zero consumers existed model-wide (IEW Control never wired it); the walk-all squash (§3.8) needs no completion handshake. |

> **Revision (2026-09-30, LSQ refactor; Q1-3 stacking cleanup):** the `load_retry`/`load_block`/`cache_unblocked` rows are REMOVED (ADR 0020 decision 5 — LSQ-owns-re-execution; the LQ entry is the replay slot via `stalled`/`stalling_store_seq`/`pending_resp`/`resp_data`, §2.1). The D-Cache `failure_type` classification no longer exists either (Q2-5, §1.5): store backpressure is `rdy()`-based and load re-issue is internal.

<!-- ADR 0024 -->
> **Revision (2026-09-30, LSQ refactor):** `ro_inst_executed` is DELETED per ADR 0025 (completion arrival IS the executed signal — WriteBack tracks issued/executed/completed from the `lsq_execute_resp` bundles alone, which carry `rob_idx`/`alloc_no`/`cluster_id`/`iq_local_id`). Status output `update_next_cycle` is confirmed (gap M2); `ldstq_count` was **REMOVED (2026-10-01 dead-interface sweep)** — it had zero consumers model-wide and the spec'd `bc_ldstq_count` backward-bus routing (Issue 13) was never implemented. The `dcache_req_retry` interface is removed per ADR 0024 Decision 4 — store backpressure is via `rdy()` only (§1.5).

Status outputs (combinational, exact every cycle — **no status registers**; #122):

| Signal | Width | Description |
|--------|-------|-------------|
| `free_lq_entries[tid]` | log2(LQSize+1) | Available LQ entries: `cfg_lq_per_thread − lq_core.state_lq_count[tid]`, computed at every use (backpressure to dispatch; the insert guard treats it as exact) |
| `free_sq_entries[tid]` | log2(SQSize+1) | Available SQ entries: `cfg_sq_per_thread − sq_store.state_store_count[tid]`, computed at every use |
| `has_stores_to_wb[tid]` | 1 | Aggregate `any(storesToWB[t]>0 or storesInFlight[t] or a store committed/completed this cycle)`, computed by SQStoreCL in its own `@update_once` from its **own** committed state and **own** pendings, published to the parent in the same cycle, replicated per-thread (dedicated IEW→Commit wire for commit drain checks) |
| `update_next_cycle` | 1 | SQ head popped this cycle; IEW must refresh LSQ state next cycle |

> **Backward-bus contribution — `bc_contribution` (CallerIfcCL, Type=`BackwardCtrlBus`):** the LSQ's status outputs reach their consumers through the master backward control bus. `up_bc_contribute` (`@update_once`) fires `bc_contribution(bus)` **every cycle**, filling exactly three fields: `bc_free_lq_entries[tid]` and `bc_free_sq_entries[tid]` from the exact per-cycle computations above, and `bc_iew_has_stores_to_wb` from SQStoreCL's same-cycle published level. IEWCL aggregates the IQ/LSQ/Dispatch contributions into `backward_ctrl_out`; downstream, **Rename** reads the free LQ/SQ counts (dispatch-capacity backpressure) and **Commit** reads `bc_iew_has_stores_to_wb` for the barrier/fence.i release gate (Issue 12 row below). Two constraints pin fence.i correctness: `M(s.commit_stores) < U(up_bc_contribute)` and `M(s.store_complete) < U(up_bc_contribute)` — a store committed or acked in the current cycle must already be reflected in `has_stores`, so fence.i cannot release before the D-Cache writeback lands; under #122 the publication is same-cycle, which is what those constraints require. **#122 / ADR-0053:** the three former status registers are DELETED. They were computed in `up_clear` (`@update_ff`) from child-owned state, so their value depended on the `@update_ff` commit order (a parent scheduled after the child read the child's blocking writes). The free counts are now exact committed-state reads and the has-stores level is published in the same cycle. In this model `@update_ff` runs first in a tick (then the flip, then `@update_once`), so a contribution computed in `@update_once` reads the **current** cycle's committed state — the former sentence "`@update_once` runs before `@update_ff`, i.e. last cycle's committed values" was false and is replaced by this law.

> **LSQ → IQ / Scoreboard outputs (ADR 0033 §10/§12):** the LSQ owns LDA completion and speculative wakeup directly (no WriteBack intermediary):
>
> | Method (CallerIfcCL) | Args | Consumer | When fired |
> |---|---|---|---|
> | `fu_real_complete` | `(cluster_id, iq_local_id)` | `iq.fu_real_complete_from_lsq` | IQ-entry deallocation + dependent wakeup for LDA at EVERY load completion site: D-Cache response, split-merge, forward hit, Q13 squashed-LDA fast path, translation fault (§3.3). Mirror of the FUPool fire for non-LDA ops. |
> | `sb_setReg` | `(dest_phys_reg,)` | `scoreboard.wb_set_req_from_lsq` | ADR 0033 §10 primary path — LDA dest-reg ready-bit set at cycle N (same cycle as `fu_real_complete`); suppressed on the Q13 squashed fast path (no dest write). `rf_write` (value write) STAYS with WriteBack at N+1. |
> | `fu_early_complete` | `(cluster_id, iq_local_id, seqnum=0)` | `iq.fu_early_complete_from_lsq` | ADR 0033 §12 speculative wakeup — fired at L1 hit when load data returns (L1/L2 shift registers, §3.3); consumers issue speculatively. |
> | `fu_nack` | `(cluster_id, iq_local_id)` | `iq.fu_nack` | ADR 0033 §12 — fired at L1 miss; undoes the speculative wakeup (consumers re-issue after refill). LSQ-only (FUPool never NACKs). |
>
> SQStoreCL fires the same three LDA outputs (`lsq_execute_resp`/`fu_real_complete`/`sb_setReg`) for SC completions through parent-level forwarding bridges (`sq_store_*_bridge` CalleeIfcCLs) because pymtl3 `//=` is 1-to-1 — the parent's shared ports are the single external surface. `fu_real_complete`/`sb_setReg` are also exposed as parent-level ports for the parent's own fault/squash fast paths (same Python object via C8 alias).

> **Barrier-LSQ interaction (Issue 12):** `has_stores_to_wb[tid]` is the **commit gate** for barriers/serializing instructions — Commit holds a barrier at the ROB head until `has_stores_to_wb[tid]==0` (all prior stores drained to the D-Cache). Release/SC stores additionally enforce SQ-head position before their packet may send (consolidated in §3.5 `up_once_writeback_stores`: `(se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid] → break`). Together these give release-store ordering: a release cannot leave the LSQ until it is the SQ head and all older stores have completed.

### 1.5 LSQ → D-Cache: `dcache_load_pa_req` / `dcache_store_pa_req` (CallerIfcCL) and D-Cache → LSQ: `dcache_load_resp` / `dcache_store_resp` (CalleeIfcCL)

Requests are issued from `@update_once` (Layer 4); the asynchronous responses arrive on `CalleeIfcCL` methods that buffer into the response FIFO and are applied to LQ/SQ state at the next `@update_ff`.

**Port matrix (Revision 2026-09-30, LSQ refactor):**

| Port | Width | Parameter | Consumer |
|------|-------|-----------|----------|
| `dcache_load_pa_req` (load PA read) | `DcacheReadPorts` = 3 | independent parameter (default = `LoadPorts`; NOT derived) | LQ loads: forward-miss PA reads (§3.3 Stage C), snoop ReExec re-issues (§1.7) |
| `dcache_store_pa_req` (store PA write) | `DcacheWritePorts` = 1 | independent parameter | SQ write engine (§3.5); TSO: ≤ `DcacheWritePorts` issues/cycle globally, per-thread `storesInFlight[tid] ≤ DcacheWritePorts` |
| load resp channel `dcache_load_resp` | — | — | `LoadDCacheResp(idx, is_frag1, data, fault)` bundle → response FIFO (depth `ResponseBufferDepth`, §7) |
| store resp channel `dcache_store_resp` | — | — | `StoreDCacheResp(idx, is_frag1, fault)` bundle → parent callback `store_complete(tid, idx, is_frag1)` |

| Direction | Signal | Payload | Description |
|-----------|--------|---------|-------------|
| LSQ→DCache (req) | `dcache_load_pa_req` | `LoadToDCacheReq(phys_addr, size, idx, is_frag1)` — dataclass bundle, `idx`-routed (no seqnum) | Load read. Split accesses carry `is_frag1` with the ADR 0022 tag scheme (`[is_sq:1][is_frag1:1][idx:N]`, `N = ceil(log2(max(LQSize, SQSize)))`; frag1 tag = `(1<<N) \| idx`). |
| LSQ→DCache (req) | `dcache_store_pa_req` | `StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1)` | Store writeback (eligibility path, §3.5). `cbo_type` per ADR 0018. |
| DCache→LSQ (resp) | `dcache_load_resp` | `LoadDCacheResp(idx, is_frag1, data, fault)` | Load data. `fault` is the ADR 0039 `FaultInfo` descriptor (no bare-int field). |
| DCache→LSQ (resp) | `dcache_store_resp` | `StoreDCacheResp(idx, is_frag1, fault)` | Store completion ack — **two independent response channels**, no `seqnum`, no `failure_type`. |

> **Backpressure (replaces `failure_type`/`cache_blocked`/`*_ports_free`/`dcache_req_retry`/`dcache_resp_stall` — Q2-5):** there are no NACK/`failure_type` classification lines and no global-blocked indicator. Load-side and store-side backpressure are expressed by `rdy()` on the respective request ports (ADR 0024 D4) plus the response-FIFO occupancy (`state_dcache_resp_fifo_count` vs the independent `ResponseBufferDepth`, §7). The retired `dcache_req_retry`, `cache_blocked`, `load_ports_free`, `store_ports_free`, `dcache_resp_stall` lines do not exist.

> **TSO store write serialization (revised 2026-09-30):** `state_storesInFlight[tid]` is a **per-thread counter** (≤ `DcacheWritePorts`), replacing the legacy single-bit `storeInFlight`. A store `dcache_store_pa_req` may issue only while `storesInFlight[tid] < DcacheWritePorts`, and at most `DcacheWritePorts` store packets are issued globally per cycle (W-wide issue loop, §3.5). Acks pop the SQ head in per-thread issue order (the D-Cache must complete a thread's stores in issue order). At `DcacheWritePorts=1` this degenerates to the legacy single-store-in-flight behavior. `storesToWB`/`storeWBIt` bookkeeping is unchanged; fence/prefetch/zero-size bypasses do not occupy the counter.

### 1.6 LSQ ↔ DTLB: `translate_req` (CallerIfcCL, three-way shared) / `translate_result` (multi-slot)

| Direction | Signal | Payload | Description |
|-----------|--------|---------|-------------|
| LSQ→DTLB (req) | `translate_req(tag, vaddr, tid, is_load, force_virt)` | — | **Three-way shared single port**: the parent wires `lq_core.translate_req //= dtlb_probe.translate_req` AND `sq_store.translate_req //= dtlb_probe.translate_req` alongside its own `parent_translate_req` — all three alias the SAME `dtlb_probe.translate_req` (initial + re-translation; ADR 0021 path split retained at the caller side only). `tag` uses the ADR 0022 bit-field scheme `[is_sq:1][is_frag1:1][idx:N]` with `N = cfg_tag_n = ceil(log2(max(LQSize, SQSize)))`: loads tag = `idx` (LQ index), stores tag = `(1<<(N+1)) \| idx` (is_sq bit at position N+1), frag1 sets bit N (`frag1 = tag \| (1<<N)`) — unique per in-flight translation. **ADR 0039:** the request carries a per-request self-contained VM context (size, cur_priv, MPRV/MPP, SUM/MXR, v, force_virt, satp, vsatp, hgatp, HADE). |
| DTLB→LSQ (resp) | `translate_result(tag, paddr, fault, l1_hit, l1_data)` | — | **Multi-slot** (≥ `DTLBPorts` pending result slots): the response is VIPT — the legacy `miss` flag is replaced by `l1_hit` + speculative L1 probe `l1_data` (ADR 0015). `fault` is a **`FaultInfo` fault descriptor**, not a bare int. `paddr` is the physical address used for all forwarding/violation CAM comparisons. Committed at `@update_ff` into `state_*_phys_addr`, setting `fsm='translated'`. |

`ReqTagWidth = cfg_tag_n + 2 = ceil(log2(max(LQSize, SQSize))) + 2` (ADR 0022 `[is_sq:1][is_frag1:1][idx:N]`).

> **DTLBPorts service semantics (upgraded 2026-09-30):** `DTLBPorts` is the SHARED DTLB's per-cycle service width — the probe serves `min(DTLBPorts, count)` requests per cycle (true multi-port service; the legacy 1/cycle drain of a `DTLBPorts`-deep ring buffer is superseded). Upper bound = `LoadPorts + storeAddrPorts` = 5 (the demand side). **Coupling constraint:** `translate_result` must provide at least `DTLBPorts` result slots per cycle, or the wider service width is void. **Independent VA-probe groups:** each consumer array has its own probe group — the LQ group is `DcacheReadPorts` wide (translation throughput aligned with the load PA-read throughput), the SQ group is `storeAddrPorts` wide (demand-aligned); probe fire rate remains bounded by the shared DTLB service width. Round-robin-by-slot arbitration within `@update_once` remains the fairness mechanism (issue 4.2).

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

> **Dead interfaces deleted (Revision 2026-09-30, LSQ refactor — audit Q2-9 + grill):** `interfaces/dcache_port_arb_ifc.py` and `interfaces/iew_lsq_ifc.py` (`DynInstLSQInsert`/`DynInstLSQExecute`/`IEWToLSQReq`/`LSQToIEWResp`) are DELETED — zero consumers, pre-bundle sketches never wired. The real D-Cache contract is the dataclass bundle + `idx` routing of §1.5; the real Dispatch↔LSQ contract is the `insert_*` CalleeIfcCLs of §1.1. `interfaces/lsq_dtlb_ifc.py` (`LSQToDTLBReq` 16-field struct / `DTLBToLSQResp`) is likewise dead (the live path is positional CallerIfcCL/CalleeIfcCL + dataclass bundle) — retained only as the ADR 0039 VM-context field reference until superseded. Dead in-model features: `is_all_zeros` (zero upstream producers; if wired it would wedge the write engine — send skipped but the in-flight marker still set) is DELETED, and the SQ self-acknowledged violation-scan test residue was removed.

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

> **Update (ADR o3_execute 0028, 2026-07-23):** This entire interface is **eliminated**. Per [ADR 0028](../superpowers/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), the separate `instList` structure is eliminated — the IQ entry IS the instruction object holder, deallocated at issue time (object reference moves to IQIssueReq bundle → ReadOperand → FUPool/LSQ). The `fu_or_lsq_done_idx` callback is no longer needed: the IQ entry is freed at issue, not at FU/LSQ completion. Per [ADR 0033 §10](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), IQ deallocation is **further** owned by FU/LSQ via `fu_real_complete(cluster_id, iq_local_id)` fired directly to the IQ parent at cycle N (intra-cluster wiring, no WriteBack intermediary). **CRITICAL (ADR 0033 §10): only `sb_setReg` (Scoreboard ready-bit) moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** The interface description below is retained as the pre-0028/0033 model.

**NEW interface** (per [pyisa ADR 0002](../superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)). The LSQ calls the IQ's `fu_or_lsq_done_idx` method to signal that a memory instruction has finished the execute path (memory access complete for the normal path, or bypass done for the squashed path — §3.11). The IQ uses this to release the unified instList entry — the Instruction object reference is dropped and Python GC frees it. This is the **LSQ-side caller** of the IQ's CalleeIfcCL `fu_or_lsq_done_idx` (the FUPool-side caller is defined in [FUPool_Block_Spec.md](FUPool_Block_Spec.md) §1.9; the IQ-side CalleeIfcCL is defined in [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.7).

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

> **Spec layering & sync policy (Q1-8, Revision 2026-09-30):** this top-level spec is the EXTERNAL CONTRACT (interfaces, parameters, cross-block timing); the four sub-block specs own the internal state machines. On conflict, the top-level §7 parameter tree and §1 interface tables win; whenever an ADR or refactor touches a mechanism a sub-block spec describes, that spec MUST be re-synced in the same batch. All sub-block specs follow the same CL 5-layer rule: a `CalleeIfcCL` method only buffers into `pending_*` (Layer 1), `@update_once` consumes (Layers 2–4, may call `CallerIfcCL`), `@update_ff` commits `state_*` (Layer 5).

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

> **Broadcast throttling (Revision 2026-09-30):** the broadcast is rate-limited to `DependentBroadcastWidth` (= 4) SQ-entry vectors per cycle via a round-robin cursor over SQ entries — a hardware port model of the combinational CAM, deliberately DECOUPLED from `LoadPorts`. A throttled entry keeps its `dependents` vector and broadcasts on a later cycle (delay, never drop — a stalled load's bit stays set until its `pending_producers` drains).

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
- The LSQ does **NOT** execute the atomic/acquire/release until Commit sends `nonSpecInstReady(rob_idx)` (§1.3) — a new Commit→LSQ direct CalleeIfcCL that replaces the prior IQ→MDU `nonSpecInstReady` path.
- Once `nonSpecInstReady` is received, the SQ entry's `non_spec` stall is cleared and the normal execute/writeback path proceeds.
- **`non_spec` gates EXECUTION, NOT translation (lrsc FINAL mechanism, 2026-08-28):** the `non_spec` flag gates only the store's execution transition (the `translated → executed/waiting_data` FSM step that leads to `canWB` + D-Cache writeback). Translation is **not** gated: every store — including a `non_spec` store-conditional (SC) — runs its DTLB translation + `set_phys_addr` (→ `eff_addr_valid=True`) + its **store-on-load violation scan** at translate-time. The SC's violation scan at translate squashes any younger load that read stale D-Cache before the SC's physical address was known, closing the stale-read race at its source. The SC must NOT set `canWB` or write D-Cache until `nonSpecInstReady` clears `non_spec`.
- **Non-spec release = canonical ROB-head gate; SC eligibility is `sc_released` (Revision 2026-09-30, replaces the lrsc Revision-6 `canWB` wording):** Commit releases a non-spec store with the **canonical** release gate — `rob_retire_count == 0` **and** `not iew_has_stores_to_wb` (the `nonSpecInstReady` path of §1.3/§3.5). `non_spec_release`'s `is_sc` branch sets the NEW **`sc_released`** bit (sole setter) instead of the legacy `canWB=True`; the `fsm='executed'` transition and the `storesToWB` increment are retained (they drive the dependents broadcast and the write-engine bookkeeping). `canWB` is never set for an SC anywhere (chkassert in `commit_stores`, §3.5). **Release ≠ commit — the SC write handshake is four-stage: release (ROB head, pre-commit) → write → ack (value + `can_commit`) → `completed` → retire.** (The 2026-08-29 `non_spec_store_at_wb_head` "SC at WB head" release-barrier mechanism remains **superseded and removed** — see Commit_Block_Spec §3.5.)

**Strictly-ordered loads (MMIO) — unchanged:**
- LQ entry `strictly_ordered` flag, reschedules until at commit head (§3.10). Not affected by ADR 0020.

**Eliminated MDU state/methods (per ADR 0020 "Eliminated"):** `insertNonSpec`, `insertBarrier`, `nonSpecInstReady` (MDU-side), `loadBarrierSNs`/`storeBarrierSNs` (MDU-side). All relocated to the LSQ or replaced by the Commit→LSQ direct CalleeIfcCL paths above.

<!-- ADR 0024 -->
> **Revision (2026-09-30, LSQ refactor; Q1-3 stacking cleanup):** non-speculative handling is confirmed LSQ-owned (ADR 0020/0024; MDU deleted). Current shape: (1) `nonSpecInstReady` CalleeIfcCL — Commit releases an atomic/acquire/release/SC at the ROB head; the SC branch sets `sc_released` (bullet above). (2) FENCE/aq/rl ordering is anchored by SQ barrier placeholders per ADR 0041 — `fence_complete` and the `loadBarrierSNs`/`storeBarrierSNs` barrier-SN sets are DELETED (supersession banner above). (3) The SQ entry's `non_spec=True` flag gates the `translated → executed` transition only (translation + violation scan run at translate-time). See "LSQ-owned non-speculative handling" in CONTEXT.md (LSQ Round 10).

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
| `canWB` | 1 | **Write-engine eligibility — PURE post-commit (2026-09-30).** Sole setter = `commit_stores` (§3.5); a **chkassert** guarantees `commit_stores` never sees `is_sc` on a not-yet-`canWB` entry. Once set, entry is squash-immune and **`squash ∩ canWB = ∅` is a full assertion** (no exceptions after the SC fix). It is **not** the violation-scan age selector (that is the load's `older_stores_scanned` bit, ADR 0042); it only qualifies the model's two-sided distance-bound assert (the bound holds while the scanning store is UNCOMMITTED, i.e. `canWB == 0`). |
| `sc_released` | 1 | **NEW (2026-09-30):** SC released at the ROB head. Sole setter = `non_spec_release`'s `is_sc` branch (replacing the legacy `canWB=True` there); the `fsm='executed'` transition and the `storesToWB` increment are retained. Write-engine walk predicate = **`canWB or sc_released`** — release ≠ commit (four-stage handshake, §1.13). |
| `issued` (renamed from `committed`) | 1 | **Write-engine ownership** — the store has left the write engine's issue queue (already issued, or judged to need no issue: translation-fault early-complete, fence/prefetch/zero-size bypass). 9 setters: 3 translation-fault early-completes + 6 engine sites; the SOLE clear point is the squash walk. NOT an architectural retire bit — the SC's true retirement is visible only on the ROB side (`can_commit` consumed by Commit). |
| `completed` | 1 | The memory operation finished: D-Cache write ack, translation fault, or SC-fail fast-complete (frees entry on head pop). |
| `wb_done` | 1 | Write-engine done marker — the squash-walk interaction flag (semantics unchanged): guards the `storesToWB` rollback in the squash walk against double-counting an entry the engine already processed. |
| `sq_alloc` | SQIdxLocalW + 1 | **Design B (2026-09-26, ADR 0042): age-key operand.** This store's own monotone SQ allocation index (pre-increment value of `state_sq_alloc_count` at insert). In the store→load violation scan, for a **bit-unset** load the load is younger than this store iff `load.sq_snap > sq_alloc`; bit-set loads are excluded before any compare (ADR 0042 correction — the selector is the LOAD's `older_stores_scanned` bit, **not** this store's `canWB`). `-1` = never inserted. |
| `is_atomic` / `is_sc` | 1+1 | Atomic / store-conditional (set at insert) |
| `has_stale_translation` | 1 | TLBI invalidated this entry's translation (Issue 6). |
| `lqIt` | LQIdxW | Iterator into sibling LQ — youngest load at store dispatch (`= state_lq_tail[tid]` at insert). Stored on the DynInst in gem5. |
| `split` | SplitState | Two-fragment split/unaligned tracking (ADR 0005); each fragment translated separately, partial-fault reported with the faulting fragment's info. |
| `fsm` | 3 | Per-entry FSM state (Section 6; 3 bits to accommodate the `Translated` resume state — issue 1.1/2.4) |
| `dependents` | LQSize | <!-- ADR 0024 --> Bit vector (width `LQSize`) — bit `i` set means LQ entry `i` is predicted to depend on this store (predicted at dispatch via StoreSetCL, §1.12). Set at `insert_load` when StoreSetCL predicts this store as a producer. Broadcast to LQCoreCL via CallerIfcCL when FSM reaches `executed` (data+PA valid); each LQ entry with its bit set decrements `pending_producers`. Replaces MDU `dependInsts[idx][]`. |
| `non_spec` | 1 | <!-- ADR 0024 --> Non-speculative flag for atomics/load-acquire/store-release (§1.13). Set at `insert_store`. Gates **execution only** (the `translated → executed/waiting_data` FSM transition leading to `canWB` + D-Cache writeback), **NOT translation**: the DTLB translate + `set_phys_addr` + store-on-load violation scan run at translate-time even for `non_spec` stores (lrsc FINAL mechanism, 2026-08-28). The store does NOT execute (no `canWB`, no D-Cache write) until Commit sends `nonSpecInstReady(rob_idx)` (§1.3) clears the flag. |
| `is_data_prefetch` | 1 | <!-- ADR 0024 --> Data-prefetch store flag (§3.5, §3.10). Set at `insert_store` for data-prefetch stores. In `up_once_writeback_stores`: skip D-Cache send, just advance `state_storeWBIt` + decrement `state_storesToWB` (gem5 `:842-845`). Promoted from a `flags` decode (see CAM flag decode note below) to a dedicated field for clarity. |

> **CAM flag decode:** `is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`, `is_data_prefetch`, `is_llsc` are combinational decodes of the entry's `flags` field (per-entry 1-bit signals read by the forwarding CAM §2.4 and the writeback path §3.5). `cache_maintenance` writeback consumes a store port and sets `storesInFlight` under TSO (§3.5; gem5 §2.11).

### 2.3 Per-Thread Queue Pointers and Counters (Layer 5 state)

| Variable | Width | Description |
|----------|-------|-------------|
| `state_lq_head[tid]` / `state_lq_tail[tid]` | LQIdxW | LQ head (commit pops) / tail (dispatch writes) |
| `state_lq_count[tid]` | log2(LQSize+1) | Occupied LQ entries |
| `state_sq_head[tid]` / `state_sq_tail[tid]` | SQIdxW | SQ head (writeback completion pops) / tail (dispatch writes) |
| `state_sq_count[tid]` | log2(SQSize+1) | Occupied SQ entries |
| `state_storeWBIt[tid]` | SQIdxW | Store writeback iterator — next store to send to D-Cache. **Invariant (Blocker fix, Issue 1):** advanced **only** by the writeback path — `storePostSend` (C++ `:1096`), SC-failure fast-complete (`:908`), zero-size skip (`:838`), data-prefetch skip (`:843`), local-access skip (`:925`). It is **never** advanced by `commit_stores` (§3.5), which sets `canWB` via a separate head→tail walk. Initialized to `state_sq_head` (`:233`); wraps to `state_sq_tail` (== head, "not dereferenceable") when the SQ empties (`:910`). |
| `state_storesToWB[tid]` | log2(SQSize+1) | Count of `canWB==1` stores not yet written back |
| `state_storesInFlight[tid]` | log2(DcacheWritePorts+1) | **Per-thread in-flight store counter (renamed from the single-bit `storeInFlight`, 2026-09-30)** — gates the write engine: issue while `storesInFlight[tid] < DcacheWritePorts`. TSO: ≤ `DcacheWritePorts` per thread in flight AND ≤ `DcacheWritePorts` issued globally per cycle; acks pop the SQ head in per-thread issue order (D-Cache must complete a thread's stores in issue order). At `DcacheWritePorts=1` ≡ the legacy single-store bit. Fence/prefetch/zero-size bypasses do not occupy the counter. |
| `state_isStoreBlocked[tid]` | 1 | Store port NAK'd; retry on `dcache_req_retry` (§3.5 blocked-store retry path) |
| `state_cacheBlocked` | 1 | D-Cache globally blocked (mirrors external signal) |
| `state_violation_valid[tid]` | 1 | Sticky memory-ordering violation flag (ADR 0003). Set in `@update_once` (staged via `next_*`); cleared by `violation_ack` in `@update_ff`. |
| `state_violator_store_seq[tid]` / `state_violator_load_seq[tid]` | SeqNumWidth | Violator store / victim load seqNum (held stable while `state_violation_valid=1`) |
| `state_violator_store_pc[tid]` / `state_violator_load_pc[tid]` | PCWidth | Violator store PC (SSIT training) / victim load PC (LFST training) — resolution [D2] |
| `state_ignored_responses[tid]` | log2(LQSize+1) (or wider) | Stat counter for D-Cache responses discarded because the LQ entry was squashed/freed (C++ `stats.ignoredResponses` at `:1107`; Issue 8). |
| `state_sq_alloc_count[tid]` | SQIdxLocalW + 1 | **Design B (ADR 0042):** monotone per-thread SQ allocation counter (the `sq_alloc` stamp and the `sq_snap` snapshot source). Not a ring pointer — never wraps modulo the ring. |
| `state_sq_oldest_unscanned[tid]` | SQIdxLocalW + 1 | **Design B (ADR 0042):** allocation index of the OLDEST live store of `tid` that is still un-scanned (`eff_addr_valid == 0`), or `-1`. An ACTIVE ADR-0041 barrier placeholder counts as un-scanned; a DISABLED one is transparent. SQStoreCL pushes it to the LQ on change; LQCoreCL materialises each LQ entry's `older_stores_scanned` bit from it every cycle (`bit = (watermark == -1) or (sq_snap <= watermark)`), and that bit — not a direct compare — is read by the LQ pop gate (§3.10) and the violation scan (§3.4). Replaces the retired `youngest_older_store_sq_idx` + `clear_youngest_pointer` broadcast. |

### 2.4 SQ Forwarding CAM (combinational read of `state_sq`)

The forwarding search is a **content-addressable** read of the SQ between the load's `sqIt` position and `state_storeWBIt`, performed in `@update_once`. No separate state array is required — the CAM reads `state_sq[*].phys_addr`, `.size`, `.eff_addr_valid`, `.data`, `.is_atomic`, `.is_sc` combinationally (`is_all_zeros` deleted, 2026-09-30).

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
| `pending_ins_load[tid][LoadInsertPorts]` / `pending_ins_store[tid][StoreInsertPorts]` | `insert_load`/`insert_store` (4/4 slots) | `@update_ff` | Dispatch insert — multi-slot (LoadInsertPorts = StoreInsertPorts = 4, §1.1) |
| `pending_exec_load[LoadPorts]` / `pending_exec_store_addr[storeAddrPorts]` / `pending_exec_store_data[storeDataPorts]` | `execute_load`/`execute_store_addr`/`execute_store_data` (port-arb) | `@update_once` then `@update_ff` | Issue request — **per-slot** arrays (Issue 14, revised: LoadPorts=3 / storeAddrPorts=2 / storeDataPorts=2; STA and STD have independent slot pools, ADR 0027) |
| `pending_commit_load[tid]` / `pending_commit_store[tid]` | `commit_loads`/`commit_stores` | `@update_ff` | Commit |
| `pending_squash[tid]` | `ic_squash` | `@update_once up_squash_walk` (walk-all, single pass) | Squash |
| `pending_violation_ack[tid]` | `violation_ack` CalleeIfcCL (§1.1) | `@update_ff` | Clears sticky violation state (ADR 0003) |
| `pending_dtlb_resp[tag]` | `dtlb_resp` CalleeIfcCL | `@update_ff` | Translation result → `state_*_phys_addr` |
| `pending_dcache_resp` (FIFO depth `ResponseBufferDepth` — independent parameter) | `dcache_load_resp` CalleeIfcCL | `@update_ff` (→ `pending_resp_lookup`) | D-Cache load response buffer — **multi-entry Result Queue / zombie-discard buffer** (Issue 8); acceptance gated by `state_dcache_resp_fifo_count` vs `ResponseBufferDepth` (no `dcache_resp_stall` line, Q2-5) |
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

### 3.3 Load Execute (Issue → Translate → Forward → D-Cache)

**Description:** Receive the issued load (up to `LoadPorts` slots/cycle), translate via the shared DTLB, search the SQ CAM for forwarding, and either forward same-cycle or issue a D-Cache PA read. Result returned via the `lsq_execute_resp` bundle (§1.4).

**Trigger:** `execute_load` CalleeIfcCL from IQ issue; entry FSM == `Idle` and `!stalled[lq_idx]`.

**Load pipeline FSM chain (fixed stages, Revision 2026-09-30):**

```
insert → execute_load[LoadPorts 槽]
       → translate_req[shared DTLB, min(DTLBPorts, count)/cycle]
       → translate_result[multi-slot, ≥ DTLBPorts]
       → fsm='translated'
       → up_once_load_translated (full-FSM pass, no per-cycle width limit):
             pending_producers gate (stalled loads hold)
           → forward_query [SQ CAM]  → hit : forward complete (is_async=False)
                                      → miss: dcache_load_pa_req[DcacheReadPorts 宽]
              → waiting_resp → resp FIFO[ResponseBufferDepth] → complete
```

The chain is a per-entry FIXED sequence of FSM stages — never a mutual choice among alternatives. Cross-entry concurrency is natural (different loads occupy different stages simultaneously); shared resources couple them: the shared DTLB (§1.6), the `DcacheReadPorts` read-port budget (§1.5), and the response FIFO (`ResponseBufferDepth`, §7). **Violation detection is the DUAL CAM of forwarding over the same PA data:** `load translated → forward_query`; `store PA known → violation_push → violation_check` (§3.4/§3.7) — fixed FSM stages, not alternative modes (Q1-7).

**Pseudo-code:**
```
# Layer 1 — buffer request (up to LoadPorts accepts/cycle)
def execute_load(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False,
                 predicated=False, cluster_id=0, iq_local_id=0):
    slot = first_free(pending_exec_load)               # LoadPorts slots
    pending_exec_load[slot] = (lq_idx, vaddr, tid, inst_list_idx, squashed,
                               predicated, cluster_id, iq_local_id)

# Layer 2-4 — @update_once: Stage A (translation request via the shared DTLB,
# throttled to min(DTLBPorts, pending)/cycle — excess slots wait in place)
def up_once_load():
    for slot in range(LoadPorts):
        if pending_exec_load[slot] is None: continue
        (lq_idx, vaddr, tid, inst_list_idx, squashed, predicated,
         cluster_id, iq_local_id) = pending_exec_load[slot]
        if squashed:                        # squashed bypass (§3.11)
            lsq_execute_resp(LSQExecuteRespBundle.create_load(
                seqnum, tid, 0, dest_phys_reg, squashed=True))
            fu_or_lsq_done_idx(inst_list_idx); clear slot; continue
        if not predicated:                  # predicated-false fast path (§3.10)
            lsq_execute_resp(LSQExecuteRespBundle.create_load(
                seqnum, tid, 0, dest_phys_reg, is_async=False))
            fu_or_lsq_done_idx(inst_list_idx); clear slot; continue
        # save execute args to entry state BEFORE clearing the slot
        next_lq_eff_vaddr[lq_idx]    = vaddr
        next_lq_inst_list_idx[lq_idx] = inst_list_idx
        next_lq_cluster_id[lq_idx] / next_lq_iq_local_id[lq_idx] = ...
        translate_req(tag=lq_idx, vaddr, tid, is_load=True)   # shared DTLB (§1.6)
        next_lq_fsm[lq_idx] = Translating
        clear slot

# DTLB response commit (Layer 5) — MULTI-SLOT (≥ DTLBPorts results/cycle).
# On a translation hit the entry moves to `Translated` (NOT back to `Idle`);
# `Translated` triggers the @update_once continuation below. On a fault the
# entry early-completes with fault_info (no D-Cache access).
def up_ff_translate_result():
    for (tag, paddr, fault, l1_hit, l1_data) in pending_translate_results:
        if fault.fault_code != 0:           # translation fault → early complete
            complete_load_with_fault(tag, fault)   # fault_info carrier, §1.4
        else:
            state_lq[tag].phys_addr      = paddr
            state_lq[tag].eff_addr_valid = 1
            state_lq[tag].fsm            = Translated
            # l1_hit/l1_data feed the L1/L2 early-complete shift registers
            # (ADR 0033 §12 — see the note below and LQCoreCL §3.13).

# @update_once continuation — FULL-FSM pass (no per-cycle width limit)
def up_once_load_translated():
    for lq_idx in range(LQSize):
        if state_lq[lq_idx].fsm != Translated: continue
        if state_lq[lq_idx].pending_producers > 0: continue   # Design B gate: hold
        if strictly_ordered and not at_commit_head: continue  # poll in place (§3.10)
        # --- Stage B: forward_query (SQ CAM, combinational) ---
        # (skipped for split loads — §3.10 — and for is_atomic loads — §3.9)
        hit, fwd_data, partial = forward_query(tag, paddr, size, sq_head)
        if partial:
            stall + replay (clear eff_addr_valid, next_lq_fsm=Stalled); continue
        if hit:
            lsq_execute_resp(LSQExecuteRespBundle.create_load(
                seqnum, tid, fwd_data, dest_phys_reg, is_async=False,
                cluster_id, iq_local_id))
            _cancel_shift_speculation(cluster_id, iq_local_id)  # ADR 0033 §12 D4
            fu_or_lsq_done_idx(inst_list_idx)
            next_lq_fsm[lq_idx] = Complete
            continue
        # --- Stage C: D-Cache PA read (DcacheReadPorts-wide budget) ---
        if dcache_load_pa_req.rdy() and free_read_ports > 0:
            dcache_load_pa_req(LoadToDCacheReq(paddr, size, idx=lq_idx, is_frag1=…))
            next_lq_fsm[lq_idx] = WaitingResp
        else:
            next_lq_fsm[lq_idx] = Translated      # port unavailable: retry next cycle

# Response FIFO drain (Layers 1/5/2-4)
def dcache_load_resp(resp: LoadDCacheResp):        # Layer 1: buffer only
    pending_dcache_resp.push(resp)                 # FIFO depth = ResponseBufferDepth
def up_ff_dcache_resp():                           # stage arrivals → pending_resp_lookup
    ...
def up_once_dcache_resp():                         # idx-keyed LQ lookup, zombie discard
    ... complete → lsq_execute_resp(bundle, is_async=True)
    ... _cancel_shift_speculation(cluster_id, iq_local_id)  # ADR 0033 §12 D4
    ... fu_or_lsq_done_idx(inst_list_idx)
```

**Port-access matrix (RTL accounting record — grill round-8 decision 7: spec first, implementation later):**

| Access | LQ | SQ |
|--------|----|----|
| insert write (dispatch) | `LoadInsertPorts`/cycle | `StoreInsertPorts`/cycle |
| translate commit (args/fsm) | `DTLBPorts`/cycle (shared) | `DTLBPorts`/cycle (shared) |
| completion commit (resp) | ≤ `ResponseBufferDepth` staged, drained in `@update_once` | store ack head-pop ≤ `SQCompletePopWidth` |
| squash write | walk-all (single full pass) | walk-all (single full pass) |
| CAM reads (`forward_query` / `violation_check`) | combinational, no port parameter | combinational, no port parameter |
| D-Cache read issue | `DcacheReadPorts`/cycle | — |
| D-Cache write issue | — | `DcacheWritePorts`/cycle (global TSO cap) |

> **L1/L2 early-complete shift registers (ADR 0033 §12):** the load pipeline's speculative wakeup is enforced by the LQCoreCL L1/L2 shift registers (`fu_early_complete` / `_cancel_shift_speculation` / `up_once_force_ack_clear` / `force_ack_squashed_speculation`) — documented in [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) §3.13. The `l1_hit`/`l1_data` payload of `translate_result` (§1.6) is their L1-stage input; every load completion path cancels its pending shift slot before firing `lsq_execute_resp` (D4 amendment).

**Forwarding decision matrix** (physical-address comparison; youngest overlapping store governs):

| Store type | Full coverage | Partial coverage | No coverage |
|------------|---------------|------------------|-------------|
| Normal store | Full forward | Stall + replay | D-Cache access |
| Masked store | Stall + replay | Stall + replay | D-Cache access |
| Atomic store | Stall + replay (no valid data) | Stall + replay | D-Cache access |
| LLSC load (any overlap) | Stall + replay | Stall + replay | D-Cache access |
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

**Description:** Translate the Phase-B effective virtual address (STA half), capture store data into the SQ (STD half, `data_valid`), and scan younger loads for memory-ordering violations at PA-known. The D-Cache is **not** accessed at execute — stores write back only after write-engine eligibility (`canWB` post-commit / `sc_released` at ROB head, §3.5).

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
    # STA half (ADR 0027): save execute args and trigger translation via the
    # shared DTLB. `size` is an insert-time field (`mem_size`); data arrives
    # independently via the STD half (order-independent).
    if not state_sq[sq_idx].eff_addr_valid:
        next_sq_eff_vaddr[sq_idx] = vaddr
        next_sq_flags[sq_idx]     = flags
        dtlb_req(vaddr, tid, is_load=0, tag=(1 << (N+1)) | sq_idx)   # shared DTLB (§1.6, ADR 0022 tag)
        next_sq_fsm[sq_idx] = Translating              # staged via next_*, committed @update_ff
        pending_exec_store_addr = None
        return

    # Stage B: capture EA (all @update_once mutations use next_*). NO canWB
    # here — canWB is pure post-commit with the sole setter commit_stores
    # (§3.5). AMO reaches the write engine via commit_stores at retirement
    # (ADR 0024 LQ+SQ pair); an SC via sc_released at the ROB-head release
    # (§1.13). storesToWB increments only where an eligibility bit is set
    # (commit_stores / non_spec_release's is_sc branch).
    paddr = state_sq[sq_idx].phys_addr
    next_sq_eff_addr_valid[sq_idx] = 1
    next_sq_fsm[sq_idx] = Executed

    # Store-execute combinational ack to WriteBack (STA ack bundle, §1.4)
    lsq_execute_resp(store-STA-ack bundle)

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
        # --- Stage B: capture EA (no canWB at execute — §3.5). A non_spec
        #     entry (atomic/acquire/release/SC) HOLDS at Translated until
        #     Commit's nonSpecInstReady release clears the gate (§1.13); the
        #     release's is_sc branch sets sc_released + storesToWB++.
        next_sq_eff_addr_valid[sq_idx] = 1
        if not state_sq[sq_idx].non_spec:
            next_sq_fsm[sq_idx] = Executed
        lsq_execute_resp(store-STA-ack bundle)
        # --- Stage C: violation scan (younger loads; issue 2.2 guard: strictly_ordered) ---
    # lrsc FINAL mechanism (2026-08-28; eligibility wording revised 2026-09-30):
    # the Stage C violation scan runs at translate-time for ALL stores INCLUDING
    # non_spec ones (the non_spec flag gates only the translated → executed FSM
    # transition; eligibility bits are set by their sole setters — commit_stores
    # for canWB, non_spec_release's is_sc branch for sc_released — §1.13, §2.2). A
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

> **ADR 0020 note:** the store commit/writeback flow is owned entirely by the LSQ (no MemDepUnit). Store-to-load dependent wakeup is the LSQ-internal `dependents` bit vector (§1.12) + StoreSetCL sub-block (§1.11). (Revision 2026-09-30, LSQ refactor — the pre-0020 paragraph is folded here; the mechanics below are the current contract.)

**Description:** `commit_stores` marks the retired batch `canWB=1` — **pure post-commit, sole setter of `canWB`**, with a **chkassert** that the walk never sees `is_sc` on a not-yet-`canWB` entry (an SC's eligibility is `sc_released`, set by the ROB-head release, §1.13). The write engine (`up_once_writeback_stores` `@update_once`) then sends stores whose walk predicate **`canWB or sc_released`** holds to the D-Cache in strict SQ program order — TSO-throttled by the per-thread **`storesInFlight[tid]` counter (≤ `DcacheWritePorts`)** and a **global per-cycle issue cap of `DcacheWritePorts`**. Fence/prefetch/zero-size bypasses set `issued` without a send and do NOT occupy the counter. Stores are freed (head pop) only after the D-Cache ack; **acks pop in per-thread issue order** (the D-Cache must complete a thread's stores in issue order). `storesToWB`/`storeWBIt` bookkeeping is unchanged.

**Pseudo-code:**
```
# Layer 5 — commit marks canWB (SEPARATE commit-walk iterator over the SQ
# head→tail in program order; does NOT touch state_storeWBIt — see §2.3
# invariant. Conflating the two would cause committed stores to be skipped).
def up_ff_commit_stores():
    if pending_commit_store[tid] is not None:
        (tid, youngest, retire_pos) = pending_commit_store[tid]
        idx = state_sq_head[tid]
        while idx != state_sq_tail[tid]:
            se = state_sq[idx]
            if not se.valid: break                       # defensive
            if se.seqnum > youngest: break               # C++ lsq_unit.cc:786-788
            if not se.canWB:
                # chkassert (2026-09-30): commit_stores NEVER sees is_sc —
                # an SC's retire batch is walked only after the SC was
                # released (sc_released) → written → acked (completed) →
                # head-popped. Any is_sc sighting here is a model bug.
                chkassert not se.is_sc
                next_sq_canWB[idx] = 1                   # staged; committed by this @update_ff
                next_storesToWB[tid] = state_storesToWB[tid] + 1
            idx = (idx + 1) & (SQSize-1)
        pending_commit_store[tid] = None

# Layer 4 — write engine send (combinational, calls dcache_store_pa_req).
# Walk predicate: canWB or sc_released (release ≠ commit — §1.13 four-stage
# handshake: release(HEAD, pre-commit) → write → ack(value+can_commit) →
# completed → retire). TSO: per-thread storesInFlight counter + global
# per-cycle issue cap, both = DcacheWritePorts.
def up_once_writeback_stores():
    global_issued = 0
    for tid in range(num_threads):
        # --- Blocked-store retry path (rdy() convention; re-send the SAME
        #     packet at storeWBIt, iterator NOT advanced) ---
        if state_isStoreBlocked[tid]: ...retry...; continue
        while global_issued < DcacheWritePorts:
            if state_storesToWB[tid] == 0: break
            if not (state_sq_count[tid] > 0 and state_storeWBIt != state_sq_tail[tid]): break
            se = state_sq[state_storeWBIt]
            if not (se.canWB or se.sc_released): break   # walk predicate
            # --- bypasses: no send, no counter occupancy (issued still set) ---
            if se.size == 0:                             # zero-size: complete in place
                next_sq_completed[state_storeWBIt] = 1; next_sq_issued[...] = 1
                advance storeWBIt; dec storesToWB; continue
            if se.is_data_prefetch:                      # prefetch: skip send
                next_sq_issued[...] = 1
                advance storeWBIt; dec storesToWB; continue
            if se.is_fence_store:                        # ADR 0041 barrier placeholder
                next_sq_issued[...] = 1
                advance storeWBIt; dec storesToWB; continue
            # --- per-thread in-flight capacity (TSO counter) ---
            if state_storesInFlight[tid] >= DcacheWritePorts: break
            # Release / SC SQ-head ordering (§1.4 barrier-LSQ interaction)
            if (se.is_sc or se.is_release) and state_storeWBIt != state_sq_head[tid]: break
            # SC reservation check (combinational) — the fail path fast-completes
            # (completed at decision time; no send, no counter occupancy)
            if se.is_sc and not reservation_valid[tid]: ...sc-failure path...; continue
            if not dcache_store_pa_req.rdy():
                next_isStoreBlocked[tid] = 1; break      # retry same store next cycle
            # split stores: two dcache_store_pa_req (frag0+frag1), ONE counter slot
            dcache_store_pa_req(StoreToDCacheReq(phys_addr, size, data, cbo_type,
                                                 idx, is_frag1))
            next_sq_issued[state_storeWBIt] = 1          # renamed from `committed`
            next_storesInFlight[tid] += 1                # per-thread counter
            next_storeWBIt[tid] = (state_storeWBIt + 1) & (SQSize-1)
            next_storesToWB[tid] -= 1
            global_issued += 1                           # TSO global per-cycle cap

# Store completion (Layer 5). The store ack arrives on `dcache_store_resp`
# (`StoreDCacheResp(idx, is_frag1, fault)`); its handler decrements
# `next_storesInFlight[tid]`, stages `next_sq_completed[idx]=1`, and pushes
# `pending_store_complete`. This block consumes that staging and batch-pops
# the SQ head — in per-thread ISSUE order.
def up_ff_store_complete():
    if pending_store_complete is not None:
        (tid, seqnum) = pending_store_complete
        # batch-pop consecutive completed SQ head entries (SQCompletePopWidth/cycle)
        while state_sq_count[tid] > 0 and state_sq[state_sq_head[tid]].completed:
            next_sq_valid[state_sq_head[tid]] = 0
            state_sq_head[tid] = (state_sq_head[tid] + 1) & (SQSize-1)
            state_sq_count[tid] -= 1
            # storeWBIt wraps to "end()" when the SQ empties (C++ lsq_unit.cc:910)
            if state_sq_count[tid] == 0:
                state_storeWBIt[tid] = state_sq_tail[tid]    # == head; not dereferenceable
        pending_store_complete = None
```

**Ack ordering (2026-09-30):** the `storesInFlight` counter decrement assumes each ack corresponds to the thread's OLDEST in-flight store — `up_ff_store_complete` pops consecutive `completed=1` head entries. `W = DcacheWritePorts > 1` therefore REQUIRES the D-Cache to complete each thread's stores in issue order (`StoreToDCacheReq` already carries `idx`; idx-echo for out-of-order completion is deliberately not modeled). At `W=1` the counter degenerates to the legacy single-store-in-flight bit.

**Writeback arbitration:** stores processed before loads in the same cycle (store priority) — delaying stores extends the `storesInFlight` occupancy under TSO and delays partial-forwarding stall wakeup. Balanced alternative: store priority only when `storesToWB>0` and free write-port capacity.

### 3.6 Store-to-Load Forwarding

See Section 3.3 Stage B and the SQ CAM (Section 2.4). Summary of invariants:
- **Physical addresses only** (post-translation) — virtual-address forwarding is prohibited (aliasing).
- **Youngest full match wins**; partial overlap from the youngest store → stall (do not compose multiple stores).
- Forwarded loads do **not** consume a D-Cache port.
- **Partial-forwarding stall:** per-load `stalled[i]` + `stalling_store_seq[i]` (HW-preferred) — only the stalling load blocks; younger non-dependent loads proceed. Wakeup on `storePostSend`/`completeStore` matching `stalling_store_seq` → `replay` to IQ. (A global per-thread `stalled` flag is the area-constrained alternative.)

### 3.7 Memory Ordering Violation Detection

- **Store-on-load violation** (Section 3.4 Stage C): when a store's PA becomes known (translate-time — the TLB-response application sets `eff_addr_valid`; same path after TLBI re-translation), the SQ pushes the scan (`violation_push`); the same-cycle LQ `violation_check`/`up_once_violation_process` scans the full per-thread LQ for younger overlapping loads and raises `violation_signal` (sticky) → full pipeline squash. This is the DUAL CAM of forwarding (§3.3) over the same PA data — a fixed FSM stage of the store pipeline, not an alternative mode (Q1-7 unified wording). **Selector (Design B, ADR 0042 correction):** a load whose materialised `older_stores_scanned` bit is SET is skipped without a snapshot compare (it is provably older than any store scanning later); only a **bit-UNSET** load is a candidate, iff `d_sq = sq_snap − store.sq_alloc ≥ 1`, and **oldest-wins** is the minimum `sq_snap` among overlapping candidates. The retired 48-bit seqnum comparison survives only as a raising checker, evaluated for every valid candidate; it never selects the violator. **Oldest-store-wins** arbitration also applies when multiple stores detect violations the same cycle.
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

The LSQ squash walk is **walk-all**: a single traversal of the whole per-thread partition (`@update_once up_squash_walk`), with NO per-cycle width limit. `SquashWidth` is a **Commit-side parameter with zero LSQ consumers** — it is removed from this spec (see Commit spec); any text elsewhere claiming a `SquashWidth`-limited LSQ walk is superseded. The walk is keyed in the allocation-position domain: entries with `alloc_no > squash_pos` are invalidated; `boundary_pos is None` is a hard error (P7). (The legacy `seqNum > squashed_seqnum` compare is retired.)

- **LQ:** invalidate all entries in the squash range; clear `stalled`/`stalling_store_seq` for squashed loads; only loads with `lda_issued and not completed` are compensated with a `fu_real_complete` (Q13 round-4 narrowing), read from the live `next_lq_A` buffer to avoid a same-cycle double-fire.
- **SQ:** entries in the range whose write-engine predicate holds — **`canWB or sc_released`** — are rolled back: decrement `storesToWB`, set the `is_squashed` sticky, clear `canWB`/`sc_released`/`issued`/`completed` (`wb_done` cleared with the walk). **Full assertion: `squash ∩ canWB = ∅`** — after the SC fix (`sc_released` owns the pre-commit release) `canWB` is pure post-commit, so a `canWB` entry can never be inside the squash range; the rollback branch exists for `sc_released` entries (defensively) and as a model-bug tripwire. In-flight D-Cache responses for squashed loads are discarded (zombie discard, §3.3).
- LL/SC reservations younger than the squash point are cleared.
- (`squash_complete` REMOVED 2026-10-01 — the walk is walk-all in a single `@update_once` pass; no completion handshake exists or is needed.)

### 3.9 Store Conditional (SC) and Atomic (AMO)

- **AMO/SC:** dispatched to SQ via `insert_store` (identical to regular stores); `is_atomic`/`is_sc` captured at insert.
- At **execute**, AMO/SC do **NOT** set `canWB` (2026-09-30: `canWB` is pure post-commit, sole setter `commit_stores`). The AMO's SQ write goes through the normal commit path (ADR 0024 LQ+SQ pair: the SQ entry is marked `canWB` by `commit_stores` at retirement); the SC's write-engine eligibility is `sc_released`, set by the ROB-head release (§1.13 — four-stage handshake release → write → ack(value+can_commit) → completed → retire). AMO data is **not** copied to `state_sq.data` (read-modify-write occurs at the D-Cache).
- **SC writeback** checks the LL reservation combinationally (`reservation_valid`/`reservation_addr`). On success → normal D-Cache store path. On failure → `completeStore` immediately with a 1-cycle `WritebackEvent` carrying the failure result.
- **AMO dual response (LEGACY — superseded by ADR 0024 Decision 3 below):** ~~combinational `execute_resp(is_load=0)` at execute (address computed, issued to D-Cache) **plus** an asynchronous `execute_resp(is_load=1)` carrying the old memory value when the D-Cache completes the atomic.~~ Superseded by the LQ+SQ pair model.
- Write-engine-eligible AMO/SC entries (predicate `canWB or sc_released`) are squash-immune — `squash ∩ canWB = ∅` holds and `sc_released` entries roll back only via the squash walk (§3.8); no forwarding from AMO SQ entries.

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

> **Update (ADR o3_execute 0020, 2026-07-23):** This squashed-bypass path is the **primary** squash mechanism for memory instructions in the post-0020 model. Per [ADR 0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is eliminated; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The squashed-bypass description below (already referencing pyisa ADR 0002 lazy squash) is consistent with the post-0020 model — no content changes needed; this notice confirms ADR 0020 alignment.

**Description:** When the IQ issues a memory instruction with the `squashed=true` flag (lazy squash detection at issue time — the IQ compared `inst.seqNum` against the per-thread `squash_boundary[tid]` control signal and found the instruction younger than the boundary), the LSQ **skips the actual memory access entirely** and short-circuits to completion signaling. This mirrors the FUPool squashed-bypass path ([FUPool_Block_Spec.md](FUPool_Block_Spec.md) §3.2): squashed instructions never perform their side effect, but they still propagate completion so the wakeup chain does not deadlock and the instList entry is released.

**Trigger:** `execute_load` / `execute_store` CalleeIfcCL with `squashed=true` in the request flags (§1.2 squashed-issue flag note). Entry FSM == `Idle`.

**Behavior on a squashed issue:**
- **SKIP** DTLB translation, SQ CAM forward, D-Cache request, AMO RMW, LR reservation set, SC reservation check, violation scan — no memory access of any kind executes.
- **SKIP** any `state_*` mutation that would mark the entry as having executed memory (`eff_addr_valid` stays 0, `canWB` is NOT set, `data` is NOT captured, no `dcache_req`/`dtlb_req` issued). The LQ/SQ entry is freed by the normal squash walk (§3.8) — the bypass does not keep it alive as an executed entry.
- **SEND** the `lsq_execute_resp` bundle (§1.4) to WriteBack with `squashed=true` (a bundle field — matching the WriteBack `fu_complete_squashed` semantics of [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.1). WriteBack uses this to skip the PhysRegFile write + Scoreboard set + ROB update while **still** calling `wakeDependents` (propagating wakeup to dependents, who may themselves be squashed and bypassed — the wakeup chain must complete to avoid `wbOutstanding` leak and deadlock, per pyisa ADR 0002).
- **SEND** `fu_or_lsq_done_idx` (§1.10) to the IQ with the instruction's `instList_idx`, so the IQ releases the instList entry (drops the Instruction object reference → Python GC frees it). Without this, squashed instructions would leak in instList since Commit no longer walks instList (pyisa ADR 0002).

**Pseudo-code** (inserted at the top of `up_once_load` / `up_once_store`, before the predicated-false fast path):
```
def up_once_load():
    if pending_exec_load is None: return
    (inst, tid, lq_idx, vaddr, size, flags, squashed) = pending_exec_load
    if squashed:
        # Squashed bypass: skip all memory access, signal completion.
        lsq_execute_resp(LSQExecuteRespBundle.create_load(
            inst.seqnum, tid, 0, inst.dest_phys_reg, squashed=True))  # → WriteBack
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
        lsq_execute_resp(LSQExecuteRespBundle.create_store(
            inst.seqnum, tid, 0, squashed=True))                 # → WriteBack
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

> **Update (ADR o3_execute 0020, 2026-07-23):** The "or MemDepUnit" wording in the description below is **eliminated**. Per [ADR 0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is eliminated; the LSQ owns memory-instruction re-execution and FENCE ordering. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The detailed ADR 0024 notice further below (line 1124) refines this: FENCE ordering is owned entirely by the LSQ via `loadBarrierSNs`/`storeBarrierSNs` CAMs. The description below is retained as the pre-0020 model.

**Description:** FENCE (and FENCE.I) instructions enforce memory ordering. Per [pyisa ADR 0002](../superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the FENCE predecessor/successor sets are encoding-derivable (decode-scope) fields on the pyisa Instruction object — `compute()` does not produce them. The LSQ (or MemDepUnit, depending on where ordering is enforced — see [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)) reads them directly from the Instruction object.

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
| Forwarded load (SQ CAM full hit) | `DTLB_HIT_CYCLES` (translate) + 0 (CAM combinational in the same `@update_once` as the `translate_result` consumption) | Physical addr must be available before CAM scan; no parameterizable forward latency (`FORWARDING_LATENCY` deleted — §4.5) |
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

Under TSO (`needsTSO=true`), store writes are serialized by the per-thread **`storesInFlight[tid]` counter (≤ `DcacheWritePorts`)** plus a **global per-cycle issue cap of `DcacheWritePorts`**: at most `DcacheWritePorts` store packets are issued per cycle across all threads, and each thread keeps at most `DcacheWritePorts` stores in flight. The counter increments on send and decrements on the D-Cache ack; acks pop the SQ head in per-thread issue order (the D-Cache must complete a thread's stores in issue order, §3.5). Under relaxed models (`needsTSO=false`) the ordering gate is inactive (the port cap still bounds concurrency). If a store is squashed after its packet is sent, its counter slot is held until the D-Cache response arrives (the packet is not cancelled). At `DcacheWritePorts=1` this degenerates to the legacy single-store-in-flight behavior.

### 4.4 Per-Cycle Phase Ordering (CL `sim_tick`)

```
Cycle N sim_tick():
  1. @update_ff  (Layer 5): commit pending_* to state_*
       - apply LQ/SQ inserts, commit canWB, squash walks, DTLB/DCache resp → state_*
       - clear storesInFlight on store completion; pop completed SQ head (batch)
       - reset-state on s.reset
  2. flip (double-buffer): state_* visible to combinational logic
  3. @update_once (Layers 2-4): read committed state_*, call CallerIfcCL
       - load execute: DTLB req / SQ CAM forward / D-Cache req
       - store execute: DTLB req / data capture (next_*) / violation scan
       - store writeback: dcache_req (is_load=0) gated by storesInFlight
       - snoop scan, retry/block signaling
  4. CalleeIfcCL methods (Layer 1): buffer new external requests into pending_*
       - insert_*, execute_*, commit_*, squash, dcache_resp, dtlb_resp, snoop_inv
```

### 4.5 Forwarding Latency (note)

`FORWARDING_LATENCY` is DELETED (Q1-6): the CL model has no parameterizable forwarding latency — the forward result is produced combinationally in the same `@update_once` that consumes `translate_result` (Stage B of §3.3). Actual forward delay is carried by the `dtlb_probe` + D-Cache handshake decomposition (see §4.1).

---

## 5. Major Data Flows

### 5.1 Load: Dispatch → Issue → Forward/D-Cache → Writeback

```
IEW dispatch ──insert_load──> [pending_ins_load] ─@update_ff─> state_lq[tail]=Idle
IQ issue ──execute_load(vaddr)──> [pending_exec_load]
   @update_once:
     translate_req(vaddr) ──shared DTLB──> translate_result(paddr, l1_hit, l1_data) ─@update_ff─> state_lq.phys_addr, fsm=translated
     SQ CAM (combinational, physical addr):
        full hit  ──lsq_execute_resp(bundle, is_async=False)──> WriteBack (Phase C writeback)
        partial   ──stall (internal polling)──> replay on store completion
        no hit    ──dcache_load_pa_req(paddr)[DcacheReadPorts wide]──> D-Cache
D-Cache ──dcache_load_resp(LoadDCacheResp)──> [resp FIFO ResponseBufferDepth] ─@update_ff─> state_lq=Complete
                                  └──lsq_execute_resp(bundle, is_async=True)──> WriteBack
Commit ──commit_loads(seqnum)──> [pending_commit_load] ─@update_ff─> pop LQ head (free entry)
```

### 5.2 Store: Dispatch → Issue → Commit → D-Cache Writeback

> **Update (ADR o3_execute 0032, 2026-07-23):** The "IEW Control" peer referenced in the data-flow diagram below (`violation──> IEW Control`) is **merged into IEWCL** per [ADR 0032](../superpowers/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted). The `violation`, `load_retry`/`load_block`, `cache_unblocked`, and `squash_complete` signals now terminate at IEWCL (the merged IEWControl), not at a separate IEWControl block. The signal contracts (direction, payload, timing) are unchanged — only the consumer block identity changes. See [CONTEXT.md](../superpowers/o3_execute/CONTEXT.md) for the IEWCL-as-merged-IEWControl consolidation. The data-flow diagram below is retained as the pre-0032 model. (2026-10-01: `squash_complete` is since REMOVED entirely — see §1.4; `load_retry`/`load_block`/`cache_unblocked` were removed per ADR 0020 decision 5.)

```
IEW dispatch ──insert_store──> [pending_ins_store] ─@update_ff─> state_sq[tail]=Idle (canWB=0)
IQ issue ──execute_store_addr(vaddr)──> [pending_exec_store_addr]   (ADR 0027 STA/STD:
ReadOperand ──execute_store_data(data)──> [pending_exec_store_data]) order-independent
   @update_once:
     translate_req(vaddr) ──shared DTLB──> translate_result(paddr) ─@update_ff─> state_sq.phys_addr (PA known → violation push)
     capture data+EA at edge (next_sq_data); NO canWB at execute (pure post-commit)
     violation scan (younger loads) ──violation──> IEW Control (if overlap)
     lsq_execute_resp(store STA-ack bundle) ──> WriteBack
Commit ──commit_stores──> [pending_commit_store] ─@update_ff─> state_sq.canWB=1, storesToWB++
   @update_once (writeback_stores):
     if storesInFlight[tid] < DcacheWritePorts && global_issued < DcacheWritePorts
        && (canWB or sc_released):
        dcache_store_pa_req(StoreToDCacheReq)──> D-Cache ; storesInFlight[tid]+=1
D-Cache ──dcache_store_resp(StoreDCacheResp)──> [pending_store_complete]
   @update_ff: storesInFlight[tid]-=1; batch-pop completed SQ head in issue order (free entry)
```

### 5.3 Violation → Squash

> **Update (ADR o3_execute 0020 + 0032, 2026-07-23):** The data-flow diagram below references both "IEW Control" and "MemDepUnit". Per [ADR 0032](../superpowers/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted), IEW Control is **merged into IEWCL** — the `violation`/`violation_ack`/`squash` signals now terminate at IEWCL (the merged IEWControl), not at a separate IEWControl block. Per [ADR 0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is **eliminated** — the "IEW Control→IQ→MemDepUnit (StoreSet training)" path is removed; StoreSet training is now owned by the LSQ-internal StoreSetCL sub-block (§1.11) directly (the LSQ queries StoreSetCL at dispatch and trains it on violation). The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The data-flow diagram below is retained as the pre-0020/0032 model.

```
Store execute @update_once detects younger overlapping load
  ──violation(store_seq, load_seq)──> IEW Control (sticky until violation_ack)
  └──> IEW Control→IQ→MemDepUnit (StoreSet training)
  └──> IEW Control→Commit squash on backward bus (1 cycle)
Cycle N+1: squash(violator_seqnum) ─up_squash_walk─> LQ/SQ walk (walk-all, single pass)
  (no completion handshake — `squash_complete` removed 2026-10-01, zero consumers)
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
| `Executed` | EA + data captured; violation scan done. NO `canWB` here (pure post-commit). Awaiting eligibility: regular/AMO store → `commit_stores` sets `canWB`; SC → ROB-head release sets `sc_released`. |
| `Issued` (renamed from `Committed`) | Write-engine ownership (`issued=1`; packet sent, or no send needed — bypass/fault early-complete). Awaiting ack (`completed`) → head pop. |

**Transitions:** `Idle`→`Translating` (`execute_store_addr`, ADR 0027 STA). `Translating`→`Translated` (DTLB resp applied at edge). `Translated`→`Executed` (Stage B runs from saved entry state: captures EA, runs violation scan; NO canWB — pure post-commit; a `non_spec` entry holds at `Translated` until `non_spec_release`). `Executed`→`Issued` (write engine takes ownership: `commit_stores`-set `canWB` for regular/AMO stores, ROB-head `sc_released` for SC, or an engine bypass/fault site). `Issued`→freed (D-Cache ack `completed` → batch head pop in per-thread issue order). `Idle`/`Translating`/`Executed` entries are freed on squash; eligible entries roll back per §3.8 (`squash ∩ canWB = ∅`).

### 6.3 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `state_lq_head/tail/count[tid]` | 0 / 0 / 0 |
| `state_sq_head/tail/count[tid]` | 0 / 0 / 0 |
| `state_storeWBIt[tid]` | 0 |
| `state_storesToWB[tid]` | 0 |
| `state_storesInFlight[tid]` | 0 |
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
| `DCACHE_HIT_CYCLES` | 1 | Min cycles `dcache_*_req`→resp on hit |
| `DTLB_HIT_CYCLES` | 1 | Min cycles `translate_req`→`translate_result` on hit (≥1, registered) |
| `LoadPorts` | 3 | Load execute per-cycle accept slots (`pending_exec_load[LoadPorts]`; AGU output enters translation) |
| `storeAddrPorts` | 2 | STA execute slots (`execute_store_addr` — AGU/translate path) |
| `storeDataPorts` | 2 | STD data-capture slots (`execute_store_data`; STD is issued by ReadOperand, NOT via IQ/FUPool) |
| `NumFUs_Mem` | `LoadPorts + storeAddrPorts` = 5 | Mem IQ per-cycle issue width = AGU count. `IssueWidth_Mem` is DELETED (its consumers map to `NumFUs_Mem`). |
| `LoadInsertPorts` | 4 | Dispatch LQ insert width (per-thread pending slot array, §1.1) |
| `StoreInsertPorts` | 4 | Dispatch SQ insert width (§1.1) |
| `DependentBroadcastWidth` | 4 | Dependents broadcast per-cycle throttle (round-robin SQ cursor; DECOUPLED from `LoadPorts`, §1.12) |
| `DcacheReadPorts` | 3 | Load PA-read D-Cache port width (independent parameter, default = `LoadPorts`; NOT derived). LQ VA-probe group width. |
| `DcacheWritePorts` | 1 | Store PA-write D-Cache port width (independent parameter). W-wide TSO issue; per-thread `storesInFlight` counter cap (§1.5/§3.5). |
| `DTLBPorts` | 5 | Shared DTLB per-cycle service width: serves `min(DTLBPorts, count)` requests/cycle (true multi-port service; NOT a buffer-depth-only knob). Upper bound = `LoadPorts + storeAddrPorts` = 5 (demand side). Requires ≥ `DTLBPorts` `translate_result` slots (coupling constraint, §1.6). LQ VA-probe group = `DcacheReadPorts` wide; SQ VA-probe group = `storeAddrPorts` wide (independent per-consumer probe groups). |
| `ResponseBufferDepth` | independent (suggested = `DcacheReadPorts`) | D-Cache response FIFO depth — independent parameter, NOT derived from `LoadPorts × DCACHE_HIT_CYCLES` (arrival buffer ≥ concurrent outstanding reads) |
| `needsTSO` | true | TSO store-write ordering: ≤ `DcacheWritePorts` stores issued per cycle globally; per-thread `storesInFlight[tid] ≤ DcacheWritePorts`; acks pop the SQ head in per-thread issue order (§4.3) |
| `SMTQueuePolicy` | Dynamic | LQ/SQ sharing: `Dynamic`/`Partitioned`/`Threshold` |
| `SMTThreshold` | — | Threshold for `Threshold` policy |
| `LSQDepCheckShift` | 0 | Address right-shift before violation comparison (cache-line alignment) |
| `LSQCheckLoads` | true | Enable load-on-load violation scanning (snoop re-exec always active) |
| `SQCompletePopWidth` | 2 | Store-completion batch-pop throughput (SQ head pop/cycle; ADR-0057 rename — SQStore's own width, formerly the borrowed global `WritebackWidth`) |
| `MaxDataBytes` | MaxVecRegLenInBytes | Max store data width (`DataWidth = MaxDataBytes×8`) |
| `ReqTagWidth` | log2(max(LQSize,SQSize)) + 2 | DTLB req/resp tag width (ADR 0022 `[is_sq:1][is_frag1:1][idx:N]`, `N = ceil(log2(max(LQSize,SQSize)))`) |
| `AddrWidth` | 48 (or 57) | Physical address width (CAM key) |
| `SeqNumWidth` | ≥48 | Instruction sequence number width |
| `FlagsWidth` | 12 | Compact request-flags encoding (LLSC/StrictlyOrdered/Release/Masked/CACHE_BLOCK_ZERO/...) |
| `FaultWidth` | 8 | (Legacy) bare-int fault encoding. The execute-resp bundle's int `fault` field is DELETED (no fallback) — the fault payload is the ADR 0039 `FaultInfo` descriptor (`fault_info`). `FaultWidth` remains only as the split-fragment fault-slot width. |
| `PCWidth` | = architectural PC width | Violator/victim PC width for the sticky `violation` payload ([D2]; SSIT/LFST training) |
| `SplitFragments` | 2 | Fragments per split/unaligned access (ADR 0005; fixed at 2 — cross-line/cross-page) |

> **Removed parameters (2026-09-30):** `SquashWidth` (Commit-side; zero LSQ consumers — see Commit spec; LSQ squash is walk-all), `IssueWidth_Mem` (→ `NumFUs_Mem`), `StorePorts` (→ `storeAddrPorts`/`storeDataPorts`/`DcacheWritePorts`), `FORWARDING_LATENCY` (no parameterizable forward latency in the CL model). `LoadPorts` is redefined as the load-execute accept-slot count (§1.2). This table is a declarative mirror of the target parameter tree — the implementation params follow in the code batches.

> **Widths are symbolic** — derived: `LQIdxW = log2(LQSize)`, `SQIdxW = log2(SQSize)`, `TidW = log2(MaxThreads)`, `SizeWidth = log2(MaxDataBytes+1)`.
