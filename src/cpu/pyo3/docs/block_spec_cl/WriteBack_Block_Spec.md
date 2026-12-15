# WriteBack Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling spec (control plane container):** [IEW_Block_Spec.md](IEW_Block_Spec.md)
> **Nieces/nephews (children of IEW):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block — Phase C owner)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (writeback sections: `writebackInsts()`, `instToCommit()`, `wakeDependents()`); `src/cpu/o3/lsq_unit.cc` (SC `WritebackEvent`)

The WriteBack block is the **Phase C owner** of the O3 execution pipeline. It is a datapath sibling of ReadOperand (Phase A), FUPool (Phase B), and LSQ (Phase B2), and a child of the O3 Execution block. Per [ADR 0001](../changes/o3_execute/adr/0001-phase-c-regfile-write.md), it owns the canonical Phase C ordering `wakeDependents → setReg → rf_write → wb_rob_update`. Per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), it is the new home for in-flight instruction tracking (item 11), the pending WB queue (was IEW §2.3), and `pinnedWritesToComplete` (was IEW §2.4). Per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), it is the single consumer of FUPool completion (`fu_complete_*`) and the producer of `wb_wake_seqnum` to the IQ for `wakeDependents`. It also consumes LSQ `execute_resp` for async load/store writebacks — the scalar `create_load`/store/AMO/SC results and, per ADR 0043 §20 G-8, the per-uop vector `create_vec_load` — and routes the store-conditional (SC) result datapath, coordinating with IEW Control for SC completion/fault control (ADR 0007 item 8 split).

Per [ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (pyisa Scope Boundary), WriteBack integrates with the pyisa FU model in two ways: (1) **Squashed completion path** — when FUPool bypasses a squashed instruction (skipping `compute()`), it still sends `fu_complete` with `squashed=true`; WriteBack skips PhysRegFile/Scoreboard/IEWControl outputs but still calls `wakeDependents` (via `wb_wake_seqnum`) so the wakeup chain completes and dependents (which may also be squashed/bypassed) can decrement `wbOutstanding` — avoids deadlock; (2) **Fault detection fields** — `fu_complete_trap_detect` (ADR 0012) is replaced by `fu_complete_fault_detect` + `fu_complete_fault_type` (operand-dependent faults detected by `compute()`: misaligned EA, divide by zero, illegal SRET); unconditional traps (ECALL/MRET/SRET/WFI) are read by Commit from `inst.op_class` (decode-scope, on the Instruction object). ADR 0002 also clarifies that WriteBack reads decode-scope metadata (`destRegSpecs`, `csr_num`, `csr_write_valid`) from the Instruction object carried alongside `fu_complete`.

WriteBack owns **Phase C only** — Phase A (operand read) is in ReadOperand, Phase B (compute) is in FUPool ([ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md)), Phase B2 (memory access) is in LSQ.

---

## 0. Variant

Variant: LSQv2 variant declared at Block §0 (Variant statement); this file's §0/§§ structure and §9.2 follow that declaration.

## 1. Interfaces and Signals

WriteBack is a **datapath block** with both callee inputs (completions/signals from FUPool, LSQ, ReadOperand, IEW Control) and caller outputs (writes to PhysRegFile, Scoreboard, ROB; wake signal to IQ; status to IEW Control). Following the CL 5-layer pattern: `CalleeIfcCL` input methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) performs the in-flight CAM, Phase C canonical ordering, and external `CallerIfcCL` calls; `@update_ff` (Layer 5) advances the pending WB queue pointers, commits in-flight table state, and clears `pending_*`. `@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`.

### 1.1 FUPool → WriteBack: `fu_complete` (CalleeIfcCL, registered completion)

Single output port from FUPool (per ADR 0009). Carries the arrayed result data produced by FUPool's Phase B compute (per ADR 0006 D6). WriteBack CAMs its in-flight table for the matching seqnum.

| Signal | Width | Description |
|--------|-------|-------------|
| `fu_complete_valid` | 1 | FU completion valid (registered, fires at N+opLatency per ADR 0002) |
| `fu_complete_seqnum` | SeqNumWidth | Seqnum of the completing instruction (CAM key into in-flight table, §2.1) |
| `fu_complete_result_data[MaxDestRegs]` | MaxDestRegs × RegDataWidth | Arrayed result data, one entry per destination register. Each entry carries `{valid, data}` — for single-dest instructions only `result_data[0]` is valid; for multi-dest (AMO, branch-with-link) multiple entries are valid. Resolves the C1 multi-dest rf_write issue (ADR 0006 D6). |
| `fu_complete_dest_count` | log2(MaxDestRegs+1) | Number of valid result entries (derivable from `popcount(result_data[].valid)`) |
| `fu_complete_branch_taken` | 1 | Actual branch direction (1=taken). Valid only when `fu_complete_valid` and the op is a branch/jump/call/return (cluster=Branch); 0 for non-branches. Sourced from FUPool's pyisa `compute()` result comparison against `inst.predicted_target` (per ADR 0012 — all ops use pure `compute()`) |
| `fu_complete_branch_mispredict` | 1 | Mispredict flag (1 = predicted target/direction != actual). Valid only for branch ops; 0 for non-branches. Produced by FUPool's Branch cluster at Phase B completion (per ADR 0009, WriteBack aggregates FUPool Phase B branch completions) |
| `fu_complete_branch_info` | BranchInfoWidth | Branch resolution bundle: `{actualTarget (PCStateWidth), branchType (3 bits), predictedTarget (PCStateWidth)}`. Valid when `fu_complete_valid` and op is a branch. Drives WriteBack's `wb_mispredict_inst` (H1 → IEW Control) and `wb_rob_update_branch_*` (§1.8, → ROB) |
| `fu_complete_squashed` | 1 | Squashed-bypass flag (per ADR 0002). Set when FUPool bypassed a squashed instruction (skipped `compute()`, read `destRegSpecs` only) and is sending a synthetic completion so the wakeup chain can complete. WriteBack skips PhysRegFile write, Scoreboard set, and IEWControl signaling for this completion but STILL sends `wb_wake_seqnum` to IQ (with `decr_wb_outstanding` if multi-cycle) so dependents — who may also be squashed and bypassed — can decrement `wbOutstanding` and the chain does not deadlock. 0 for normal (non-bypassed) completions |
| `fu_complete_fault_detect` | 1 | Operand-dependent fault-detect bit (per ADR 0002, replaces ADR 0012 `trap_detect`). Set when `compute()` detected an operand-dependent fault (misaligned EA, divide-by-zero, illegal SRET from U-mode). WriteBack forwards it to IEW Control via `wb_fault_detect` (§1.9) for Commit trap handling. 0 for non-faulting ops. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT detected here — Commit reads `inst.op_class` (decode-scope) for those |
| `fu_complete_fault_type` | FaultTypeWidth | Operand-dependent fault type enum (per ADR 0002). Valid when `fu_complete_fault_detect=1`. Encodes the fault class (misaligned / div-by-zero / illegal-SRET / ...). Forwarded to IEW Control via `wb_fault_type` (§1.9) → Commit for trap-cause selection |

> The `fu_complete_*` interface was previously routed FUPool→IQ (gem5 model). Per ADR 0009, it now routes FUPool→WriteBack, and WriteBack signals IQ via `wb_wake_seqnum` (§1.7). FUPool stores only `seqnum` (no `iq_idx`); WriteBack does the seqnum CAM on its small in-flight table.
>
> **Branch metadata side-channel (H2 fix, ADR 0009):** `fu_complete_branch_taken` / `fu_complete_branch_mispredict` / `fu_complete_branch_info` are side-channel info, not register destinations — they ride the `fu_complete` interface alongside `result_data[MaxDestRegs]` (ADR 0006 D6 covers register destinations only). For non-branch ops all three fields are 0. WriteBack forwards branch metadata to IEW Control (`wb_mispredict_*`, §1.9 — control-plane squash trigger, H1) and to the ROB (`wb_rob_update_branch_*`, §1.8 — record-keeping).
>
> **Fault detection (ADR 0002, refines ADR 0012):** With all FU ops using pure `compute()` (no `ExecContext`/`DynInst` on `fu_operand`), operand-dependent faults are detected by `compute()` returning `fault_detect` + `fault_type`. WriteBack forwards `fault_detect`/`fault_type` to IEW Control (§1.9 `wb_fault_detect`/`wb_fault_type`) → Commit for trap handling. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT detected by `compute()` — Commit reads `inst.op_class` (decode-scope, on the Instruction object carried alongside `fu_complete`) for the unconditional trap type. FUPool Phase B `compute()` does not produce `fault: NoFault` style faults for the pure-compute path (the `fault: NoFault` hardcoding in §3.1 is correct per ADR 0012); operand-dependent faults flow via `fault_detect`/`fault_type`, not via the `fault` field. ADR 0012's `trap_detect` is replaced by `fault_detect` per ADR 0002.
>
> **Squashed bypass completion (ADR 0002):** FUPool's lazy-squash bypass path sends `fu_complete` with `squashed=true` for instructions squashed before `compute()` ran (skipped compute, read `destRegSpecs` only). WriteBack consumes this completion, skips PhysRegFile/Scoreboard/IEWControl outputs, but STILL sends `wb_wake_seqnum` to IQ so the wakeup chain completes (dependents may also be squashed/bypassed — they need the wake to decrement their own `wbOutstanding`). Without this, a squashed producer would never wake its (possibly-squashed) dependents and the `wbOutstanding` counter would leak, breaking drain detection. See §3.1 (consumption) and §3.2/§3.3 (filter).

### 1.2 LSQ → WriteBack: `lsq_execute_resp` (CalleeIfcCL, async/combinational)

Carries load/store/AMO/SC execution results from the LSQ. Loads are async (D-Cache response latency); stores/AMO are combinational at execute; SC failure schedules a 1-cycle deferred `WritebackEvent` (§3.4, §3.5). Authoritative timing is LSQ §4.1.

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_execute_resp_valid` | 1 | Execute response valid |
| `lsq_execute_resp_seqnum` | SeqNumWidth | Seqnum of the completing memory instruction (CAM key) |
| `lsq_execute_resp_result` | RegDataWidth | Load data / AMO old value / SC result bit (1=success, 0=failure) |
| `lsq_execute_resp_fault` | FaultWidth | Fault encountered (0 = NoFault) |
| `lsq_execute_resp_is_sc` | 1 | 1 = store-conditional result (routes to SC datapath §3.5) |
| `lsq_execute_resp_is_async` | 1 | 1 = async completion (load D-Cache response / SC failure `WritebackEvent`); 0 = combinational (store/AMO execute) |

| `lsq_execute_resp_is_vec` | 1 | **Variant tag: 1 = this response carries a `create_vec_load` (E4b) rather than a scalar `create_load`/store/AMO/SC result** — the same kind of variant tag as `lsq_execute_resp_is_sc` above, on the same tagged bundle (Block §3.1's `LSQExecuteRespBundle` row: `create_load(...)`, store/AMO/SC variants, **+ `create_vec_load(...)` per E4b**) |
| `create_vec_load` | — (a call, not a bus) | **The `vldout` writeback channel's vector variant (Block §3.5(b); ADR 0043 §20 G-8).** Payload `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None, dest_alias_old=False)`, delivered on this `lsq_execute_resp` bundle from the MergeBuffer through the parent's **W15** row (LSQParentCL §1.2b). **ONE per load uop**, fired when **that uop's** bitmap fills — not the whole instruction's (ADR 0043 §11 Q40: a consumer of `vd+k` issues as soon as uop k's write lands). `seqnum`/`tid` ride the bundle's own `lsq_execute_resp_seqnum` row above; `squashed` is **this block's §3.4 write-skip carrier** (Block §3.5(b) defines the field: *the uop completes — `fu_real_complete` and `sb_setReg` fire — `rf_write` does not*) and is **NOT** §3.3's `isSquashed` filter; `fault_info` **is** the bundle's `lsq_execute_resp_fault` above — one fault datum, not a second. **Per-cycle bound: ≤ `VLoadPorts` fires/cycle** (MergeBuffer §3.2 #6's fire-port arbitration over the `complete_pending` slots; `VLoadPorts` is LSQv2 Block §2.3's shared vector-dispatch budget). `fu_real_complete` and the **per-uop-destination** vector-scoreboard ready-bit set fire in the same cycle (ADR 0033 §10 shape); **the PhysRegFile value write is the part that stays with WriteBack, at N+1** (Block §3.5(b) — realised at §1.5/§3.4 below) |
| `create_vec_load.dest_vec_reg` | PhysRegIdWidth | **The uop's ONE destination vector physical register** (B-5: one uop writes exactly one `VLEN` register — `reg_offset` is retired by construction). **This, and not the in-flight entry's `dest_phys_reg`, is the `rf_write_phys_reg[VecReg][p]` of §1.5.** The in-flight entry is per *instruction* (keyed `seqnum`; under D-1=B the sibling uops of one instruction share a `rob_idx`), while `dest_vec_reg` is per *uop* (`vd+k`), so it can only arrive on this completion payload |
| `create_vec_load.data` | `VLEN` | **The `VLEN`-wide gathered value** (Block §3.5(b): "`data` is `VLEN` bits"). **This is the `rf_write_data[VecReg][p]` of §1.5** — the value WriteBack commits at N+1. Its assembly (mask / `vta` / `vstart` against `old_vd`) is the MergeBuffer's (MergeBuffer §3.2); **PhysRegFile write mechanics stay here** (MergeBuffer §5, out of scope there) **LSQv2 (§20 G-02(a), RULED 2026-10-26): `create_vec_load` is signal-only — `data` is don't-care/reserved, and WriteBack performs NO vector register write from it; the vector value is the MB's first-arrival initialisation plus per-cflow partial writes (riding the MB's `vrf_partial_write` port). LSQv1: as written (WriteBack commits `data` to `dest_vec_reg` at N+1).** |
| `create_vec_load.vl_new` | element index (`None` on normal completion) | V16 first-fault truncation echo, fired by the **truncating uop only** (ADR §17 `g-V9`; Block §3.5(b)). **Transport only on this edge** — the `vl` CSR write and the trap's `vstart` are the parent/commit rules' (MergeBuffer §3.5 #4 and §6a #6a); WriteBack carries `vl_new` through the pending-WB entry and performs no `vl` write from it |
| `create_vec_load.dest_alias_old` | 1 | **The mapping-restore member (Block §3.5(b); U25 (a), RULED 2026-12-13).** True only on a clean completion the MergeBuffer marked at its release pass (MergeBuffer §3.2 #3): the uop's whole register is the old destination value under a first-fault truncation, so no value write lands in `dest_vec_reg` and the uop's destination for commit is its PREVIOUS physical register. Transport only on this edge — §3.4's vector branch pushes it into the pending-WB entry and marks the ROB update; the commit-side free of the allocated register is Commit §3.4's U-012 form. |

**CalleeIfcCL port row (Gate 2 census)** — the `create_vec_load` variant of this bundle:

| Port | Caller | Payload |
|---|---|---|
| `create_vec_load` | MergeBuffer via the parent (W15) | `(seqnum, tid, dest_vec_reg, data, squashed, fault_info, vl_new, dest_alias_old)` — the vector variant of the lsq_execute_resp bundle (rows above); ONE per load uop, fired when that uop's bitmap fills |

> This interface was previously LSQ→IEW. Per ADR 0007, it now routes LSQ→WriteBack. The LSQ still owns violation detection (`lsq_store_violation` → IEW Control) and retry (`load_retry`/`load_block` → IQ) — those are control paths, not result datapaths, and are not consumed by WriteBack.

### 1.3 ReadOperand → WriteBack: `ro_inst_issued` (CalleeIfcCL, combinational)

> **Update (ADR o3_execute 0025, 2026-07-23):** The "WriteBack creates an in-flight table entry (§2.1)" statement below is **superseded**. Per [ADR 0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (Accepted), the in-flight tracking CAM (§2.1) is **eliminated**; metadata is carried by the WBInfo bundle on completion interfaces (`fu_complete`/`lsq_execute_resp`/`direct_complete`). `ro_inst_issued` now carries only `{seqnum, tid}` — its sole purpose is to increment a per-thread `state_in_flight_count[tid]` counter for drain detection (§3.8). All the dest_phys_reg/dest_count/flags/initial_pinned/op_latency fields below are stale — they now live in WBInfo, populated by ReadOperand at Phase A. The field list is retained as the pre-0025 model.

Signals that an instruction has been issued (entered the pipeline from ReadOperand's Phase A hand-off). WriteBack creates an in-flight table entry (§2.1).

| Signal | Width | Description |
|--------|-------|-------------|
| `ro_inst_issued_valid` | 1 | Instruction issued valid |
| `ro_inst_issued_seqnum` | SeqNumWidth | Seqnum of the issued instruction |
| `ro_inst_issued_dest_phys_reg[MaxDestRegs]` | MaxDestRegs × PhysRegIdWidth | Destination physical register indices (for rf_write, setReg, ROB update) |
| `ro_inst_issued_dest_count` | log2(MaxDestRegs+1) | Number of valid dest regs |
| `ro_inst_issued_thread` | ThreadIdWidth | Thread id |
| `ro_inst_issued_flags` | FlagsWidth | Category/flags (IsLoad, IsStore, IsAtomic, IsStoreConditional, IsBranch, IsMemRef, etc.) for writeback filter and routing |
| `ro_inst_issued_initial_pinned` | log2(MaxDestRegs+1) | Initial `pinnedWritesToComplete` value (= `dest_count`; §2.3) |
| `ro_inst_issued_op_latency` | LatencyWidth | FU opLatency for the issued instruction (sourced from the IQ's FU selection at issue time). Stored in the in-flight table (§2.1); used at Phase C to set `wb_wake_decr_wb_outstanding` (§1.7, decision C) when `op_latency > 1` (multi-cycle op) |

> Per ADR 0007 item 11: "producers (ReadOperand, FUPool, LSQ) signal issued/executed; IEW Control queries for drain/squash." ReadOperand is the issue signal source because it is the Phase A owner (operand read completes the issue hand-off).

### 1.4 FUPool/LSQ → WriteBack: `ro_inst_executed` (CalleeIfcCL, combinational)

Signals that an instruction's `executed` flag is set (Phase B/B2 complete). Used by the writeback filter (§3.3) — an instruction that has not yet executed is skipped (retained in the queue).

| Signal | Width | Description |
|--------|-------|-------------|
| `ro_inst_executed_valid` | 1 | Executed flag set valid |
| `ro_inst_executed_seqnum` | SeqNumWidth | Seqnum of the executed instruction |

> For non-memory instructions, FUPool asserts `ro_inst_executed` at `fu_complete` time (Phase B done = executed). For memory instructions, LSQ asserts `ro_inst_executed` when the memory access completes (loads: D-Cache response; stores: combinational at execute; SC: deferred to store writeback per §3.5). Strictly-ordered loads waiting for commit do NOT assert `ro_inst_executed` until released — they are filtered out by §3.3 (`!isExecuted`).

### 1.5 WriteBack → PhysRegFile: `rf_write` (CallerIfcCL, combinational, writeback cycle)

Phase C PhysRegFile write (per ADR 0001, `rf_write` is in Phase C, not Phase B). Per [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md), the write interface is **per-class**: each register class has its own set of write ports, and WriteBack includes a crossbar router that maps completing instructions' destination register classes to the appropriate per-class write ports. See [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §3 for the per-operand / per-class port decomposition and §7 for the per-class `WritePorts[class]` derivation.

| Signal | Width | Description |
|--------|-------|-------------|
| `rf_write_req_valid[class][WritePorts[class]]` | Σ_c WritePorts[class] | Per-class, per-port write request. WriteBack's crossbar router maps each completing instruction's destination register class to one of the `WritePorts[class]` ports for that class |
| `rf_write_phys_reg[class][WritePorts[class]]` | Σ_c (WritePorts[class] × PhysRegIdWidth) | Destination physical register per (class, port) pair |
| `rf_write_data[class][WritePorts[class]]` | Σ_c (WritePorts[class] × RegDataWidth) | Result data per (class, port) pair (from `fu_complete_result_data[]`, from `lsq_execute_resp_result`, or — on the vector path — from `create_vec_load.data`, which is `VLEN` bits and routes to `class = VecReg`, §1.2; ADR 0043 §20 G-8) **LSQv2 (§20 G-02(a)): the vector path does NOT ride `create_vec_load.data` (signal-only, don't-care); vector register writes ride the MB's `vrf_partial_write` port. Scalar split loads (LSQv2, (B-high) (a), RULED 2026-11-19): a split load's `create_load` is signal-only (scalar analog of §20 G-02(a)) — `lsq_execute_resp_result` is don't-care for a split load and WriteBack performs NO Int `rf_write` from it; the data is already in the RF via the LoadUnit's per-half partial writes (LoadUnit §1.2). A non-split scalar load's writeback rides `create_load` as today. LSQv1: as written.** |

> **Per-class WritePorts (ADR 0010, decision B, as amended by ADR 0057, landed 2026-11-26):** `WritePorts[class] := WritebackWidth_<class>`. The former `min(WritebackWidth, ...)` cap is deleted — there is no global writeback width sizing processing; each class is sized by its own per-class writeback width (§3.2), stated as a formula over existing parameters:
>
> | Class | WritePorts |
> |-------|------------|
> | IntReg | `WritebackWidth_Int = NumFUs_Int + DcacheReadPorts + 1` (= 10; the +1 is Int only) |
> | FloatReg | `WritebackWidth_Float = NumFUs_Float + DcacheReadPorts` (= 7) |
> | VecReg | `WritebackWidth_Vec = NumFUs_Vector + VLoadPorts` (= 4) |
> | FFlags | `WritebackWidth_FFlags = NumFUs_Float` (= 4) |
> | VecElem / VecPred / Mat | `IssueWidth_Vector` (= 1) |
> | Control | 2 per thread |
> | CCReg | 0 for RISC-V |
>
> Classes with `NumPhysRegs = 0` (e.g., CCReg for RISC-V) get `WritePorts = 0` — no ports instantiated.
>
> **Crossbar router (WriteBack-internal):** For each completing instruction, the crossbar inspects `class_of(dest_phys_reg[d])` for each dest `d` and assigns it to a free per-class write port. The structural constraint "≤1 dest per class per instruction per cycle" (true for RISC-V baseline — each instruction writes at most one Int, one FP, one CC) means each instruction contributes at most 1 write per class, so the per-class port count derived above is sufficient without per-class overflow arbitration. For ISAs that violate this constraint (e.g., paired-register destinations), either `WritePorts[class]` must be increased or WriteBack must add per-class write-port arbitration (stall when budget exceeded).
>
> **Multi-dest handling (ADR 0006 D6 / C1 fix):** for an instruction with multiple dests, WriteBack asserts `rf_write_req_valid[class][port]` for each valid entry in `fu_complete_result_data[MaxDestRegs]`, routed by the crossbar to the appropriate per-class port. All dests are written in a single Phase C cycle. `pinned_writes_remaining` (§2.3) gates `setReg` until all dests are written.

> Same-cycle wakeup is via Scoreboard `setReg` (readiness-bypass), NOT via PhysRegFile value-bypass — see [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §5.3 and [CONTEXT.md](../changes/o3_execute/CONTEXT.md).

### 1.6 WriteBack → Scoreboard: `wb_sb_set` (CallerIfcCL, combinational, writeback cycle)

Phase C Scoreboard `setReg` — marks destination registers ready. See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.7 and §4.5 for port arbitration priority.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_sb_set_req_valid[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs | Mark physical register ready. Asserted per-instruction per-destination **only when** writeback preconditions pass (§3.3) AND `pinnedWritesToComplete == 0` (§2.3) |
| `wb_sb_set_phys_reg[WritebackWidth × MaxDestRegs]` | WritebackWidth × MaxDestRegs × PhysRegIdWidth | Physical register to mark ready |

> Scoreboard write-port priority (per [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §4.5): (1) Rename squash recovery `setRegSquash`, (2) Rename `unsetReg`, (3) Writeback `setReg` (this interface). The Scoreboard only receives the already-gated `wb_sb_set_req_valid`; pinned-writes tracking is WriteBack-internal (§2.3).

> **Vector completions do not re-fire this interface (ADR 0033 §10; Block §3.5(b); parent W15).** For a `create_vec_load` the **per-uop-destination** vector-scoreboard ready-bit set and `fu_real_complete` fire **from the LSQ in the completion cycle itself** — the MergeBuffer fires all three through the parent's W15 row (LSQParentCL §1.2b), and `sb_setReg` lives on FU/LSQ since ADR 0033 §10. What stays with WriteBack is exactly the **value write** at N+1. WriteBack must therefore assert **no** `wb_sb_set` for `dest_vec_reg` on a vector completion: a WriteBack-side set would be redundant *and* one cycle late against the `vd+k` consumer the per-uop ready-bit exists to arm ("a consumer of `vd+k` issues as soon as uop k's write lands", Block §3.5(b)).

### 1.7 WriteBack → IQ: `wb_wake_seqnum` (CallerIfcCL, combinational, writeback cycle)

> **Update (ADR o3_execute 0028 + 0033 §10, 2026-07-23):** The `wb_wake_seqnum` interface described in this section is **superseded twice**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), `wb_wake_seqnum` is replaced by `wb_wake_destreg((dest_reg_flat_indices, decr_wb_outstanding))` — WriteBack already has `dest_phys_reg[]` in WBInfo, so it sends the destination register flat indices directly; the IQ does direct-indexed `dependGraph[flatIndex]` lookups with O(1) complexity (no seqnum CAM). Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), the wakeup is **further** superseded: FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` directly to the IQ parent at cycle N (deallocate producing entry + broadcast `consumer_mask` to clusters for counter-based wakeup), and FU/LSQ fires `sb_setReg(dest_phys_reg)` directly to the Scoreboard at cycle N. WriteBack's role narrows to `rf_write` (PhysRegFile value) at N+1, plus `wb_rob_update`/`wb_fault`/`wb_csr_write`. **CRITICAL (ADR 0033 §10): only `sb_setReg` (Scoreboard ready-bit) moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** The value-bypass hazard (ready-bit leads value by 1 cycle) is resolved by the WriteBack→ReadOperand `bypass_query` interface (see PhysRegFile_Block_Spec.md §6.4). The interface description below is retained as the pre-0028/0033 model.

Per ADR 0009: WriteBack signals IQ that an instruction completed (seqnum), and IQ uses it for `wakeDependents`. Replaces the gem5 model where FUPool→IQ directly.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_wake_seqnum_valid[WritebackWidth]` | WritebackWidth | Per-instruction wakeup valid. Asserted for EVERY completion (squashed or not) so the IQ can decrement `state_wbOutstanding` (decision C, IQ C3) AND propagate wakeup to dependents (ADR 0002 — the wakeup chain must complete to avoid deadlock; dependents may also be squashed/bypassed but still need the wake to decrement their own `wbOutstanding`). The IQ does NOT filter the wake for squashed producers — it walks `dependGraph[dest_reg.flatIndex()]` for each dest of the matching producer (per ADR 0002, the IQ's `dependGraph` is direct-indexed by `phys_reg_flatIndex`) |
| `wb_wake_seqnum[WritebackWidth]` | SeqNumWidth | Seqnum of the completed producer instruction — IQ CAMs its dependency graph for the matching seqnum |
| `wb_wake_decr_wb_outstanding[WritebackWidth]` | WritebackWidth | Decrement `state_wbOutstanding` directive (decision C). Set to 1 when the completing op was multi-cycle (`op_latency > 1`, read from the in-flight table entry §2.1). The IQ decrements `state_wbOutstanding` whenever this bit is set, regardless of CAM validity or squash state — matches gem5's unconditional `--wbOutstanding` at `inst_queue.cc:830`. Without this bit, a squashed multi-cycle completion would leak the outstanding counter (CAM entry cleared by squash, so the IQ's `if not entry.valid: continue` path would skip the decrement) and permanently break drain detection |

> The IQ reuses its existing dependency-graph CAM (already needed for `wakeDependents` in gem5, `inst_queue.cc:1168`). WriteBack does NOT pass `iq_idx` — seqnum is the identifier (ADR 0009 R2-C3 resolution). The extra hop (FUPool→WriteBack→IQ) is invisible at cycle-level: WriteBack processes completion and signals IQ in the same `@update_once` phase.
>
> **wbOutstanding leak fix (decision C, IQ C3):** `wb_wake_decr_wb_outstanding` is required because the IQ's seqnum CAM stores only `{cluster_id, cluster_iq_idx}` — not `op_latency`. Once squash clears the CAM entry, the IQ cannot tell whether the completing op was multi-cycle. WriteBack knows `op_latency` from its in-flight table (populated at `ro_inst_issued`, §1.3) and sets the bit accordingly. This avoids a permanent `state_wbOutstanding` leak after any squashed multi-cycle op (which would break drain detection).
>
> **`wakeup_dest_reg_flatIndex` / dependGraph direct-indexing (ADR 0002):** The `wb_wake_seqnum` mechanism is RETAINED (WriteBack sends seqnum, IQ CAMs its dependency graph for the matching seqnum, then walks `dependGraph`). Per ADR 0002, the IQ's `dependGraph` is direct-indexed by `phys_reg_flatIndex` (no CAM — `dependGraph[dest_reg.flatIndex()]` is an O(1) lookup). WriteBack reads `inst.destRegSpecs` from the Instruction object (carried alongside `fu_complete` per ADR 0002) to know which dest regs to wake; for each dest, the IQ uses `dest_reg.flatIndex()` to find dependents in `dependGraph`. The seqnum-based `wb_wake_seqnum` interface (this section) is the inter-block contract; the flatIndex-based dependGraph lookup is IQ-internal (the IQ looks up the seqnum via its CAM, then walks `dependGraph[dest.flatIndex()]` for each dest of the matching producer). WriteBack does NOT need to send `wakeup_dest_reg_flatIndex` as a separate Bits wire — the IQ recovers dest regs from its instList entry (keyed by the seqnum CAM hit).

### 1.8 WriteBack → ROB: `wb_rob_update` (CallerIfcCL, combinational, writeback cycle)

Up to `WritebackWidth` completions per cycle. Writes completion status, results, faults, branch resolution directly into the ROB (replaces gem5's instruction-bundle-in-`iew_to_commit`). Was IEW §1.11.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[WritebackWidth]` | WritebackWidth | Per-instruction valid |
| `wb_rob_update_seqnum[WritebackWidth]` | SeqNumWidth | ROB entry to update |
| `wb_rob_update_dest_reg[WritebackWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[WritebackWidth][MaxDestRegs]` | RegDataWidth | Execution result data (from `fu_complete_result_data[]` or `lsq_execute_resp_result`) |
| `wb_rob_update_fault[WritebackWidth]` | FaultWidth | Fault (0 = none) |
| `wb_rob_update_set_completed[WritebackWidth]` | 1 | Mark ONE uop of the instruction complete (U-168: the ROB decrements the entry's `uops_remaining` counter per set_completed update and sets `is_executed`/`can_commit` only when the counter reaches 0, per ROB spec §3.3 — no separate `set_can_commit` signal needed) |
| `wb_rob_update_branch_taken[WritebackWidth]` / `wb_rob_update_branch_mispredict[WritebackWidth]` | 1 / 1 | Branch resolution (for branch instructions) |
| `wb_rob_update_effective_addr[WritebackWidth]` | AddrWidth | Effective address for load/store |
| `wb_rob_update_size` | log2(WritebackWidth+1) | Number of valid updates (derivable) |

> **CSR write path (ADR 0002):** Per ADR 0002, the CSR write is performed by WriteBack at Phase C (not at commit) using `new_csr_val` from the Result (computed by pyisa `compute()`) + `inst.csr_num` + `inst.csr_write_valid` from the Instruction object. See §1.10 for the `wb_csr_write` interface and §3.2 step 7 for the Phase C CSR write logic. If `inst.csr_write_valid` is false (e.g., CSRRS/CSRRC with rs1=x0), WriteBack skips the CSR write. The previous "CSR/misc register writes occur at commit time" model is superseded — Commit now only handles unconditional traps (ECALL/MRET/SRET/WFI) via `inst.op_class`, not CSR writes. Miscellaneous register class in PhysRegFile §3.1 has no data SRAM (CSR file lives elsewhere — WriteBack writes it directly via §1.10). The `wb_rob_update_misc_reg_*` signals remain removed (L12 fix) — CSR data does not ride the ROB update interface.

### 1.9 IEW Control ↔ WriteBack: control coordination (CalleeIfcCL in / CallerIfcCL out)

Per ADR 0007, IEW Control owns the control plane (squash, drain, retry, SC control). WriteBack consumes IEW Control's squash/drain signals and reports drain/SC-status, branch-resolution, and fault-detect (operand-dependent faults, per ADR 0002 — replaces ADR 0012 trap-detect) back. Per the round-3 SC direction fix (IEWControl C3), `ic_sc_complete` / `ic_sc_fault` are **WriteBack → IEW Control** outputs (events originate in WriteBack's LL/SC reservation check); the previous listing as inputs was reversed. The `ic_` prefix is a naming inconsistency retained to avoid churn.

> **ADR 0020/0024 + R28+R29 (2026-07-13 fix): IEW Control is merged into IEWCL.** There is no separate IEWControl block — IEWCL acts as the merged IEWControl. The mispredict routing path was originally specified as three CallerIfcCL outputs (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) on WriteBack. Per R28+R29, IEWCL intercepts the mispredict event via a **G5 cfg_wb_mispredict_handler callable** passed into WriteBackCL at construct time; the legacy `wb_mispredict` CallerIfcCL was **REMOVED** from WriteBackCL on 2026-07-13 (it was dead — never wired by IEWCL, only the G5 callable is consumed, and required test stubs to prevent NoneType crashes). The functional content of the three signals (`{seqnum, tid, actual_target, branch_taken}`) is preserved — it flows as four positional arguments to the G5 callable. IEWCL's `up_mispredict` @update_once reads `pending_mispredict` and builds an `IEWToCommitReq` that drives the external `iew_to_commit` CallerIfcCL. Other IEW Control ↔ WriteBack signals (`ic_squash`, `wb_fault_detect`/`wb_fault_type`, `ic_sc_*`, drain query) remain CallerIfcCL/CalleeIfcCL interfaces as listed below.

**IEW Control → WriteBack (CalleeIfcCL inputs):**

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash_valid[MaxThreads]` | MaxThreads | Squash request — filter squashed entries from pending WB queue (§3.7), clear in-flight entries younger than `ic_squash_seqnum` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash boundary seqnum (clear entries with seqnum > this) |
| `ic_drain_query[MaxThreads]` | MaxThreads | Drain status query — IEW Control asks WriteBack whether it is drained (§3.8) |

**WriteBack → IEW Control (CallerIfcCL outputs):**

> **Update (ADR o3_execute 0032, 2026-07-23):** The "IEW Control" peer named in this section is **merged into IEWCL** per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted). The `ic_sc_complete` / `ic_sc_fault` signals below (and the SC datapath coordination in §3.5) now terminate at IEWCL (the merged IEWControl), not at a separate IEWControl block. The `ic_` prefix is retained as a naming inconsistency (see IEWControl C3). The general IEWCL merger is also covered by the R28+R29 callout at the top of §1.9; this notice focuses on the SC coordination signals. The signal contracts (direction, payload, timing) are unchanged — only the consumer block identity changes. See [CONTEXT.md](../changes/o3_execute/CONTEXT.md) for the IEWCL-as-merged-IEWControl consolidation.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_drain_done[MaxThreads]` | MaxThreads | Drain complete: pending WB queue empty, in-flight table empty, no pending completions, no scheduled `WritebackEvent`s (§3.8) |
| | — | **REMOVED 2026-07-13 (R28+R29 fix).** IEWCL (merged IEWControl) consumes the mispredict event via the G5 `cfg_wb_mispredict_handler` callable passed into WriteBackCL. The four arguments (`seqnum, tid, actual_target, branch_taken`) carry the same functional content as the three legacy CallerIfcCL signals. See the callout above. |
| `wb_fault_detect[MaxThreads]` | MaxThreads | Operand-dependent fault-detect bit forwarded from FUPool's `fu_complete_fault_detect` (ADR 0002, replaces ADR 0012 `wb_trap_detect`). Set when Phase C processes a completing op whose `compute()` returned `fault_detect=1` (misaligned EA, divide-by-zero, illegal SRET from U-mode). IEW Control forwards it to Commit for trap handling. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT signaled here — Commit reads `inst.op_class` (decode-scope) for those |
| `wb_fault_type[MaxThreads]` | FaultTypeWidth | Operand-dependent fault type enum forwarded from FUPool's `fu_complete_fault_type` (ADR 0002). Valid when `wb_fault_detect=1`. IEW Control forwards to Commit for trap-cause selection |
| `ic_sc_complete` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC completion notification: `{valid, seqNum, succeeded}`. Asserted when Phase C processes a completing store-conditional whose LL/SC reservation check has been performed. `succeeded=1` if the store succeeded; `succeeded=0` if the reservation was lost (IEW Control initiates retry). Direction reversed per IEWControl C3 — events originate in WriteBack's LL/SC check |
| `ic_sc_fault` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC fault notification: `{valid, seqNum, fault}`. Asserted when an SC completes with a fault (e.g., memory access fault). IEW Control coordinates the fault path with Commit. Direction reversed per IEWControl C3 |

> The SC flow is split per ADR 0007 item 8: WriteBack handles the **datapath** (route SC result data to PhysRegFile/ROB + perform LL/SC reservation check), IEW Control handles the **control** (completion/fault coordination, retry decision). Per the IEWControl C3 resolution, `ic_sc_complete` / `ic_sc_fault` are **WB→IC outputs** (the LL/SC reservation check runs in WriteBack's Phase C, so WriteBack knows the SC result first). The previous `wb_sc_result[MaxThreads]` output was removed — its information is subsumed by `ic_sc_complete.succeeded`. See §3.5.
>
> **Mispredict routing (H1 fix, IEWControl C2, ADRs 0006/0007/0009; R28+R29 2026-07-13):** gem5 detects mispredict in `IEW::executeInsts()` (`iew.cc:1296`) and writes the squash bundle directly to `toCommit` via `squashDueToBranch()` (`iew.cc:473–494`). The CL model re-routes this as **FUPool→WriteBack→IEWCL→Commit**: FUPool detects the mispredict at Phase B completion, WriteBack forwards the metadata at Phase C via the G5 `cfg_wb_mispredict_handler` callable (the legacy `wb_mispredict` CallerIfcCL was removed on 2026-07-13 — see the §1.9 callout above), IEWCL's `up_mispredict` @update_once builds an `IEWToCommitReq` from the buffered `pending_mispredict` and fires `s.iew_to_commit(req)` (the external CallerIfcCL). The extra hop is invisible at cycle-level — WriteBack calls the handler in the same `@update_once` phase, and IEWCL's `up_mispredict` runs in the same cycle (constraint `U(s.write_back.up_process) < U(up_mispredict)`).
>
> **Fault routing (ADR 0002, refines ADR 0012):** With all FU ops using pure `compute()`, operand-dependent faults are detected by `compute()` returning `fault_detect` + `fault_type`. WriteBack forwards `fault_detect`/`fault_type` to IEW Control (`wb_fault_detect`/`wb_fault_type`); IEW Control forwards to Commit, which executes the trap via `ExecContext` (the only place `ExecContext` is used in the pipeline) — traps are precise at Commit by definition. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT routed via `wb_fault_detect` — Commit reads `inst.op_class` (decode-scope, on the Instruction object) directly for those. ADR 0012's `wb_trap_detect` is replaced by `wb_fault_detect`/`wb_fault_type` per ADR 0002.

### 1.10 WriteBack → CSR File: `wb_csr_write` (CallerIfcCL, combinational, writeback cycle)

Per ADR 0002, the CSR write is performed by WriteBack at Phase C (not at commit). WriteBack reads `new_csr_val` from the Result (computed by pyisa `compute()`, carried in `fu_complete_result_data[]` for CSR ops) + `inst.csr_num` + `inst.csr_write_valid` from the Instruction object (carried alongside `fu_complete` per ADR 0002) to decide whether to write the CSR file. The CSR file is a separate structure (not part of PhysRegFile — see PhysRegFile §3.1, miscellaneous register class has no data SRAM).

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_csr_write_valid[WritebackWidth]` | WritebackWidth | Per-instruction CSR write request. Asserted only when the completing op is a CSR op AND `inst.csr_write_valid` is true (per ADR 0002) AND the writeback filter passes (§3.3 — not squashed, executed, no fault) |
| `wb_csr_write_num[WritebackWidth]` | CSRNumWidth | CSR number to write (from `inst.csr_num`, decode-scope on the Instruction object per ADR 0002). Valid when `wb_csr_write_valid` |
| `wb_csr_write_data[WritebackWidth]` | RegDataWidth | New CSR value (from `new_csr_val` in the Result, computed by pyisa `compute()`). Valid when `wb_csr_write_valid` |

> **CSR write gating (ADR 0002):** `inst.csr_write_valid` is a decode-scope flag on the Instruction object. For CSRRW/CSRRWI it is always true (unconditional write). For CSRRS/CSRRC/CSRRSI/CSRRCI it is false when `rs1=x0` (read-only access — no CSR write). WriteBack reads `inst.csr_write_valid` from the object and skips the CSR write (deasserts `wb_csr_write_valid`) when it is false. This matches the RISC-V spec: CSRRS/CSRRC with rs1=x0 do not write the CSR.
>
> **Squashed/faulting CSR ops (ADR 0002):** Squashed CSR completions (from FUPool's squashed bypass path, `fu_complete_squashed=1`) skip the CSR write — they are filtered by §3.3 (squashed filter). CSR ops that fault (operand-dependent fault, `fu_complete_fault_detect=1`) also skip the CSR write — they are filtered by §3.3 (fault filter). The CSR write is only performed for non-squashed, non-faulting CSR ops with `inst.csr_write_valid=true`. **F2 amendment 2026-11-18 (grill Q3):** this rule is now implemented for BOTH fault carriers (`inst.fault != NoFault OR fault_detect`); §3.2/§3.3 previously keyed the fault row only on `inst.fault`, which let FU-compute-faulting CSR writes (e.g. the trapping `csrwi mnstatus,8`) land — the surviving-writeback bug. Trap-at-commit no-commit: a faulting completion has zero architectural side effects.
>
> **CSR read path (not WriteBack's job):** CSR reads (the old value returned to the destination register) are handled by ReadOperand (per ADR 0002, ReadOperand has a CSR read port that reads the CSR file using `inst.csr_num`). WriteBack only writes the new CSR value — the old value flows through the Result's `dest_vals` as a normal destination register writeback (rf_write to the IntReg dest, §1.5).

---

## 2. Internal Data Structures

### 2.1 In-Flight Tracking Table

> **Update (ADR o3_execute 0025, 2026-07-23):** This entire subsection is **eliminated**. Per [ADR 0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (Accepted), the in-flight tracking CAM described here is **eliminated**; metadata is carried by the WBInfo bundle on completion interfaces (`fu_complete`/`lsq_execute_resp`/`direct_complete`), populated by ReadOperand at Phase A. Drain detection uses a per-thread `state_in_flight_count[tid]` counter (incremented at `ro_inst_issued`, decremented at every completion). Squash filtering compares `bundle.seqnum > state_squash_boundary[tid]` at completion time. `ro_inst_executed` (§1.4) is eliminated — completion arrival IS the executed signal. The full 9-purpose avoidability analysis is in ADR 0025 §"9-Purpose Avoidability Analysis". The CAM table description below is retained as the pre-0025 model.

Small CAM-indexed table tracking every instruction from issue to writeback completion. Per ADR 0007 item 11 (in-flight tracking placed in WriteBack) and ADR 0009 (CAM by seqnum).

| Property | Value |
|----------|-------|
| **Type** | Per-thread (or unified with thread tag) CAM-indexed table |
| **Depth** | `≤ IssueWidth × maxLatency` entries (e.g., 4×20 = 80 entries for a 4-issue machine with 20-cycle max latency) |
| **CAM key** | `seqnum` (per ADR 0009, seqnum is the identifier — no `iq_idx`) |
| **Entry fields** | `seqnum`, `dest_phys_reg[MaxDestRegs]`, `dest_count`, `thread`, `flags`, `issued`, `executed`, `pending_wb`, `isSquashed`, `squashed_from_fu`, `pinned_writes_remaining`, `op_latency`, `fault_detect`, `fault_type`, `branch_taken`, `branch_mispredict`, `branch_info` |

| Entry field | Width | Description |
|-------------|-------|-------------|
| `seqnum` | SeqNumWidth | CAM key (set at `ro_inst_issued`) |
| `dest_phys_reg[MaxDestRegs]` | MaxDestRegs × PhysRegIdWidth | Destination physical registers (from `ro_inst_issued_dest_phys_reg`) — drives `rf_write`, `wb_sb_set`, `wb_rob_update` |
| `dest_count` | log2(MaxDestRegs+1) | Number of valid dests |
| `thread` | ThreadIdWidth | Thread id |
| `flags` | FlagsWidth | Category/flags (IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBranch/IsMemRef) for writeback filter and routing |
| `issued` | 1 | Set when `ro_inst_issued` received (entry created) |
| `executed` | 1 | Set when `ro_inst_executed` received (FUPool for non-mem; LSQ for mem) — gates writeback filter §3.3 |
| `pending_wb` | 1 | Set when result data arrives (`fu_complete`/`lsq_execute_resp`) and entry is queued for Phase C; cleared when Phase C completes |
| `isSquashed` | 1 | Set by `ic_squash` (§3.7) — entry will be filtered/deallocated. Also set when `fu_complete_squashed=1` arrives (FUPool bypass path, ADR 0002) — see `squashed_from_fu` for the source distinction |
| `squashed_from_fu` | 1 | Set when `fu_complete_squashed=1` arrived (FUPool's squashed bypass path, ADR 0002). Distinguishes the FUPool-bypass squash (still must call `wakeDependents` to complete the wakeup chain) from the IEWControl-driven `ic_squash` path. When set, the §3.2 squashed completion path skips PhysRegFile/Scoreboard/IEWControl outputs but STILL sends `wb_wake_seqnum` to IQ so dependents (who may also be squashed/bypassed) can decrement `wbOutstanding`. 0 for normal completions and for `ic_squash`-driven squashes |
| `pinned_writes_remaining` | log2(MaxDestRegs+1) | Per-instruction counter for multi-dest writes (M7 fix — was `pinnedWritesToComplete[seqnum]` separate seqnum-indexed array in §2.3). Initialized to `dest_count` at `ro_inst_issued` (sourced from `ro_inst_issued_initial_pinned`, §1.3). Decremented per dest at Phase C; `wb_sb_set_req_valid` gated by `== 0`. Stored in the entry (no parallel CAM lookup needed — HW-friendlier) |
| `op_latency` | LatencyWidth | FU opLatency (from `ro_inst_issued_op_latency`, §1.3). Used at Phase C to set `wb_wake_decr_wb_outstanding` (§1.7, decision C) when `op_latency > 1` (multi-cycle op) |
| `fault_detect` | 1 | Operand-dependent fault-detect bit (from `fu_complete_fault_detect`, §1.1, ADR 0002 — replaces ADR 0012 `trap_detect`). Forwarded to IEW Control via `wb_fault_detect` (§1.9) at Phase C. 0 for non-faulting ops. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT recorded here — Commit reads `inst.op_class` from the Instruction object |
| `fault_type` | FaultTypeWidth | Operand-dependent fault type enum (from `fu_complete_fault_type`, §1.1, ADR 0002). Valid when `fault_detect=1`. Forwarded to IEW Control via `wb_fault_type` (§1.9) at Phase C |
| `branch_taken` | 1 | Actual branch direction (from `fu_complete_branch_taken`, §1.1, H2 fix). Forwarded to ROB (`wb_rob_update_branch_taken`) and IEW Control (`wb_branch_taken`, §1.9). 0 for non-branches |
| `branch_mispredict` | 1 | Mispredict flag (from `fu_complete_branch_mispredict`, §1.1, H2 fix). Drives `wb_mispredict_valid` (§1.9) and `wb_rob_update_branch_mispredict`. 0 for non-branches |
| `branch_info` | BranchInfoWidth | Branch resolution bundle `{actualTarget, branchType, predictedTarget}` (from `fu_complete_branch_info`, §1.1, H2 fix). Drives `wb_mispredict_inst` (§1.9). Don't-care for non-branches |

| Operation | Trigger | Action site |
|-----------|---------|-------------|
| **Allocate** | `ro_inst_issued` (§1.3) | `@update_ff`: write free slot, set `issued=1`, `executed=0`, `pending_wb=0`, `isSquashed=0`, `squashed_from_fu=0`, `pinned_writes_remaining=ro_inst_issued_initial_pinned`, `op_latency=ro_inst_issued_op_latency`; branch/fault fields cleared (populated at `fu_complete`) |
| **CAM lookup** | `fu_complete` / `lsq_execute_resp` arrival | `@update_once`: combinational CAM for matching seqnum |
| **Mark executed** | `ro_inst_executed` (§1.4) | `@update_ff`: set `executed=1` on matching seqnum |
| **Queue for WB** | Completion (`fu_complete`/`lsq_execute_resp`) | `@update_once`: set `pending_wb=1`, push result into pending WB queue (§2.2) |
| **Deallocate** | Phase C completion (§3.2) | `@update_ff`: clear entry (free slot) after `wb_rob_update` fires |
| **Squash clear** | `ic_squash` (§3.7) | `@update_ff`: invalidate entries with `seqnum > ic_squash_seqnum` |

> The table is small because it only holds in-flight instructions (issued but not yet written back). Per ADR 0009, this CAM replaces the gem5 model where the IQ tracked in-flight FUs via `FUCompletion` events (`inst_queue.hh:185-213`).

### 2.2 Pending WB Queue

Bounded FIFO queue replacing gem5's `TimeBuffer<IEWStruct>` indexed by `wbCycle`/`wbNumInst` (was IEW §2.3). Decouples completion (write side) from Phase C processing (read side).

| Element | Description |
|---------|-------------|
| Storage | `PendingWBQueueDepth` entries, each holding `{seqnum, result_data[MaxDestRegs], dest_phys_reg[MaxDestRegs], dest_count, thread, flags, fault, branch_taken, branch_mispredict, branch_info (BranchInfoWidth), fault_detect, fault_type, squashed_from_fu, effective_addr, squashed, isSquashed, isExecuted}` |
| `squashed` (entry field) | **`create_vec_load`'s write-skip member** (Block §3.5(b); pushed by §3.4's vector branch). Suppresses **`rf_write` only** — see §3.4. **Distinct from `isSquashed`** (ADR 0002's filter, §3.3): different sources, different skip set — the two write-skip cases split across them: **case (i) redirect-squash rides `isSquashed`, case (ii) below-`vstart` re-issue rides `squashed`** (Block §3.5(b)). **LSQv2 (§20 G-02(a)): the vector `rf_write` this member would suppress does not exist on the `create_vec_load` path (signal-only); the member's vector case is vacuous.** |
| Write pointer | Advanced by completion acceptance (`fu_complete` / `lsq_execute_resp` processed in `@update_once`, pointer commit in `@update_ff`) |
| Read pointer | Advances by `WritebackWidth` per cycle — `@update_once` reads the head entry (up to `WritebackWidth`), `@update_ff` commits the pointer advance |
| Full → backpressure | No new completions accepted (WriteBack deasserts `rdy()` on the `CalleeIfcCL` methods); FUPool/LSQ must hold the completion |
| Sizing | `PendingWBQueueDepth ≥ MaxWidth + MaxAsyncWritebacksPerCycle` (conservative: `WritebackWidth × 2`) |

| Push source | Trigger | Phase C timing |
|-------------|---------|----------------|
| FUPool completion | `fu_complete_valid` (synchronous, N+opLatency) | Next cycle (or same cycle if queue head) |
| LSQ async load | `lsq_execute_resp_valid` with `is_async=1` | Next cycle |
| LSQ store/AMO | `lsq_execute_resp_valid` with `is_async=0` | Next cycle |
| SC failure | `lsq_execute_resp` with `is_sc=1`, failure → 1-cycle deferred `WritebackEvent` (§3.4) | Next cycle after `WritebackEvent` fires |

### 2.3 pinnedWritesToComplete Counter (moved to in-flight table — M7 fix)

> **Update (ADR o3_execute 0025, 2026-07-23):** This entire subsection is **eliminated**. Per [ADR 0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (Accepted), the in-flight tracking CAM (§2.1) is eliminated, so the `pinned_writes_remaining` field hosted in that CAM is also eliminated. Per ADR 0006 D6 (single-cycle multi-dest writeback — all dests of one instruction write in the same cycle), no multi-cycle pin tracking is needed; the `initial_pinned` field was removed from `ro_inst_issued` (§1.3). The counter description below is retained as the pre-0025 model.

Per-instruction counter for multi-dest registers (was IEW §2.4). Gates `wb_sb_set_req_valid` — `setReg` is asserted only when all dests of an instruction are written back.

| Variable | Type | Description |
|----------|------|-------------|
| `pinned_writes_remaining` (in-flight entry field, §2.1) | log2(MaxDestRegs+1) | Per-instruction counter (M7 fix — moved from a separate seqnum-indexed array `pinnedWritesToComplete[seqnum]` into the in-flight table entry field `pinned_writes_remaining`). Initialized to `dest_count` at `ro_inst_issued` (sourced from `ro_inst_issued_initial_pinned`, §1.3). Decremented per dest at Phase C; `wb_sb_set_req_valid` asserted only when it reaches 0. |

> **M7 fix:** The counter was previously a separate seqnum-indexed array `pinnedWritesToComplete[seqnum]` (implying a parallel CAM lookup per Phase C operation). It is now a field of the in-flight table entry (`pinned_writes_remaining`, §2.1) — read/written via the entry, no second CAM search needed (HW-friendlier). The decrement logic is also fixed: the previous §3.2 decremented once per instruction (before the dest loop), which never reached 0 for `dest_count ≥ 2`. The corrected logic (§3.2) decrements per dest inside the dest loop, matching gem5's per-physical-register `getNumPinnedWritesToComplete()` (`iew.cc:1412`).
>
> With the arrayed result interface (ADR 0006 D6), all dests of an instruction complete in a single Phase C cycle, so the counter typically goes from `dest_count` to 0 in one cycle. The counter is retained for: (a) compatibility with the gem5 model where multi-dest writes could span cycles, (b) edge cases where LSQ async writebacks split dests across cycles, and (c) explicit gating of `setReg` until all dests are confirmed written to PhysRegFile. Kept WriteBack-internal — not on the Scoreboard interface (the Scoreboard only sees the gated `wb_sb_set_req_valid`).

### 2.4 wbCycle / wbNumInst Slot Allocator

Slot allocator for the pending WB queue (was IEW §2.4). Indexes completions into the pending WB queue.

| Variable | Type | Description |
|----------|------|-------------|
| `wbCycle` | log2(PendingWBQueueDepth) | Write pointer into pending WB queue (advances on completion accept) |
| `wbNumInst` | log2(WritebackWidth+1) | Per-cycle instruction count within the current WB queue slot |

> Replaces gem5's `wbCycle`/`wbNumInst` pair that indexed the `TimeBuffer<IEWStruct>`. In the CL model, the pending WB queue is a simple FIFO — `wbCycle` is the write pointer and `wbNumInst` is the per-slot instruction offset. Both are `@update_ff` state, reset at the start of each cycle's `@update_ff` block.

---

## 3. Functionalities

### 3.1 FUPool Completion Consumption (Combinational, @update_once)

When `fu_complete_valid` arrives (buffered in `pending_fu_complete` from the `CalleeIfcCL` method, Layer 1):

```
process_fu_complete():
    if not pending_fu_complete.valid:
        return
    seqnum = pending_fu_complete.seqnum
    result_data = pending_fu_complete.result_data   # arrayed [MaxDestRegs]
    squashed = pending_fu_complete.squashed         # ADR 0002 — FUPool bypass flag

    # 1. CAM in-flight table for matching seqnum
    entry = inflight_table.CAM(seqnum)
    if entry is None:
        # stale completion (already written back / never tracked) — drop
        return

    # 2. Push result into pending WB queue (allocates slot via wbCycle/wbNumInst)
    pending_wb_queue.push({
        seqnum:        seqnum,
        result_data:   result_data,
        dest_phys_reg: entry.dest_phys_reg,
        dest_count:    entry.dest_count,
        thread:        entry.thread,
        flags:         entry.flags,
        fault:         NoFault,                      # FUPool Phase B is pure compute (ADR 0012);
                                                    # operand-dependent faults go via fault_detect, not fault
        branch_taken:      pending_fu_complete.branch_taken,       # H2 — from FUPool
        branch_mispredict: pending_fu_complete.branch_mispredict,  # H2 — from FUPool
        branch_info:       pending_fu_complete.branch_info,        # H2 — from FUPool
        fault_detect:      pending_fu_complete.fault_detect,       # ADR 0002 — operand-dependent
        fault_type:        pending_fu_complete.fault_type,         # ADR 0002 — operand-dependent
        squashed_from_fu:  squashed,                            # ADR 0002 — FUPool bypass flag
        isSquashed:        squashed,                            # ADR 0002 — gate Phase C outputs
        ...
    })
    # Also latch branch/fault/squashed metadata into the in-flight entry (for Phase C forwarding)
    entry.branch_taken      = pending_fu_complete.branch_taken
    entry.branch_mispredict = pending_fu_complete.branch_mispredict
    entry.branch_info       = pending_fu_complete.branch_info
    entry.fault_detect      = pending_fu_complete.fault_detect
    entry.fault_type        = pending_fu_complete.fault_type
    entry.squashed_from_fu  = squashed
    if squashed:
        entry.isSquashed    = 1                       # ADR 0002 — gate Phase C outputs
    entry.pending_wb = 1

    # 3. Phase C follows (§3.2) — reads pending WB queue head
```

> The CAM is small (≤80 entries, §2.1) and combinational. Per ADR 0009, this is the single consumer of FUPool completion — FUPool has one output port.
>
> **Branch metadata + fault_detect + squashed_from_fu population (H2 fix, ADR 0002):** `branch_taken` / `branch_mispredict` / `branch_info` are sourced from `pending_fu_complete` (populated by FUPool's Branch cluster at Phase B completion per §1.1). For non-branch ops all three are 0. `fault_detect`/`fault_type` are sourced from `pending_fu_complete.fault_detect`/`fault_type` (ADR 0002 — operand-dependent faults detected by `compute()`: misaligned EA, divide-by-zero, illegal SRET). `squashed_from_fu` is sourced from `pending_fu_complete.squashed` (ADR 0002 — FUPool's squashed bypass path; the FU skipped `compute()` and read `destRegSpecs` only). Both the pending WB queue entry AND the in-flight table entry are populated — the in-flight entry is the authoritative source for Phase C forwarding to IEW Control (§1.9 `wb_mispredict_*` / `wb_fault_detect` / `wb_fault_type`) and the ROB (§1.8 `wb_rob_update_branch_*`). `fault: NoFault` is correct for the FUPool path per ADR 0012 (pure `compute()` does not produce `fault: NoFault`-style faults; operand-dependent faults flow via `fault_detect`/`fault_type`, not via the `fault` field).
>
> **Squashed bypass handling (ADR 0002):** When `pending_fu_complete.squashed=1`, the result_data is synthetic (FUPool skipped `compute()`) — WriteBack does NOT write it to PhysRegFile. The `isSquashed` flag is set on both the queue entry and the in-flight entry so §3.2's squashed completion path (skip PhysRegFile/Scoreboard/IEWControl, STILL send `wb_wake_seqnum`) handles it. The `squashed_from_fu` flag distinguishes this path from the `ic_squash`-driven path (§3.7) for diagnostics — both produce the same Phase C behavior.

### 3.2 Phase C Canonical Ordering (Combinational, @update_once)

> **Per-class widths and processing shape (ADR 0057, landed 2026-11-26 — normative; supersedes every global-`WritebackWidth` sizing of Phase C processing in §§1.5–1.8, §2.2, §2.4, §4.1 and §6 where a restatement is not made in place):** the global `WritebackWidth` is **deleted as a processing cap**; the completion buffer stays **8 slots**. Processing is budgeted per register class by `WritebackWidth_Int = NumFUs_Int + DcacheReadPorts + 1` (= 10; the +1 is Int only), `WritebackWidth_Float = NumFUs_Float + DcacheReadPorts` (= 7), `WritebackWidth_Vec = NumFUs_Vector + VLoadPorts` (= 4), `WritebackWidth_FFlags = NumFUs_Float` (= 4), the small classes (VecElem/VecPred/Mat) at `IssueWidth_Vector` (= 1), and Control at 2 per thread; PRF write ports per class are the class width (§1.5).
>
> **One pass, three phases.** WriteBack processes the completion buffer in ONE pass of three phases:
> - **Phase 0 — squash pre-scan (budget-free):** finds the oldest mispredict per thread and marks every younger resident bundle squashed. The scan half reads resident branch bundles only.
> - **Phase 1 — branch drain:** a dedicated per-thread branch drain, oldest-first, of width `IssueWidth_Branch` (= 2), emitting resolve + corrective in one beat. There is **no atomic drain processing** — a mispredicting branch's report may precede the processing of its own link write.
> - **Phase 2 — per-class budgeted scan:** a bundle whose classes are not all within budget defers whole; squashed bundles process free; unreported branches are held out of Phase 2.
>
> **RF-scan optimization (Phase 2):** each bundle's EFFECTIVE class mask is computed once at insertion into the completion buffer (fault → empty mask; dest-valid folded in; `squashed` is never cached in the mask — it is read live). Phase 2 walks ONE slot-ordered candidate list of occupied slots, with per-class candidate counts maintained at insertion/removal for early exit — it does not walk the full slot array, and there are no per-class traversal lists (proven non-equivalent: deferral is whole-bundle).

For each instruction at the head of the pending WB queue (up to the per-class budgets above per cycle), WriteBack processes the entry per the writeback filter (§3.3). Per the H3 fix, the queue pointer **always advances** — only `wakeDependents`/`setReg`/`rf_write` are gated by the filter; the entry is forwarded to the ROB in all cases except `isSquashed`. For instructions passing the full filter, WriteBack performs the canonical Phase C ordering per ADR 0001: `wakeDependents → setReg → rf_write → wb_rob_update`.

```
writebackInsts():
    for slot, inst in enumerate(pendingWBQueue_head[:WritebackWidth]):
        # --- H3 fix: always advance; gate only wake/setReg/rf_write ---
        if inst.isSquashed():
            # Squashed completion path (ADR 0002 — covers BOTH ic_squash-driven
            # and FUPool-bypass-driven squashes; squashed_from_fu distinguishes source):
            #   - SKIP PhysRegFile write (no register write for squashed instructions)
            #   - SKIP Scoreboard set (no readiness update)
            #   - SKIP IEWControl signaling (no fault/violation/mispredict propagation)
            #   - SKIP ROB update (squashed entries don't reach ROB)
            #   - STILL send wb_wake_seqnum to IQ (with decr_wb_outstanding if multi-cycle)
            #     so IQ can decrement wbOutstanding AND propagate wakeup to dependents
            #     (who may also be squashed/bypassed — wakeup chain must complete to avoid
            #     deadlock and wbOutstanding leak).
            wb_wake_seqnum_valid[slot]            = 1
            wb_wake_seqnum[slot]                  = inst.seqnum
            wb_wake_decr_wb_outstanding[slot]     = (inst.op_latency > 1)
            advance_pointer(slot)                  # IQ propagates wake to dependents
            continue

        if not inst.isExecuted():
            # Not yet complete (strictly-ordered load / deferred SC):
            # forward to ROB uncompleted, suppress wake/setReg/rf_write, ADVANCE
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 0          # NOT complete — not a completion; the ROB counter does not decrement (U-168)
            advance_pointer(slot)                          # younger entries proceed next
            continue

        if inst.fault != NoFault:
            # Faulting: forward fault to ROB, suppress wake/setReg/rf_write, ADVANCE
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 1
            wb_rob_update_fault[slot]         = inst.fault   # the ROB fault latch forces the entry's completion counter to 0 (U-168, ROB §3.3)
            advance_pointer(slot)
            continue

        # === Full Phase C: canonical ordering (wakeDependents → setReg → rf_write → wb_rob_update) ===

        # 1. Wake dependents (must precede scheduleReadyInsts in same cycle)
        wb_wake_seqnum_valid[slot]        = 1
        wb_wake_seqnum[slot]              = inst.seqnum           # IQ CAMs dependency graph
        wb_wake_decr_wb_outstanding[slot] = (inst.op_latency > 1)  # decision C — multi-cycle op

        # 2. Scoreboard update (gated by pinned_writes_remaining == 0; per-dest decrement — M7 fix)
        remaining = inst.pinned_writes_remaining
        for d in 0..inst.dest_count-1:
            remaining -= 1                                       # per-dest decrement
            if remaining == 0:
                flat_idx = slot*MaxDestRegs + d
                wb_sb_set_req_valid[flat_idx] = 1
                wb_sb_set_phys_reg[flat_idx]  = inst.dest_phys_reg[d]
        inst.pinned_writes_remaining = 0                         # all dests written this cycle (ADR 0006 D6)

        # 3. PhysRegFile write (per-class ports with crossbar router — ADR 0010)
        #    F2 amendment 2026-11-18: rf_write/fflags_write fire only when
        #    NOT faulting — predicate spans BOTH carriers:
        #    _is_fault = (inst.fault != NoFault) OR inst.fault_detect.
        for d in 0..inst.dest_count-1:
            cls  = class_of(inst.dest_phys_reg[d])
            port = xbar_router.allocate(cls, slot)              # per-class write port
            rf_write_req_valid[cls][port] = 1
            rf_write_phys_reg[cls][port]  = inst.dest_phys_reg[d]
            rf_write_data[cls][port]      = inst.result_data[d].data    # arrayed (ADR 0006 D6)

        # 4. ROB update (not on critical path)
        wb_rob_update_valid[slot]             = 1
        wb_rob_update_seqnum[slot]            = inst.seqnum
        wb_rob_update_set_completed[slot]     = 1          # one uop complete; the ROB sets is_executed/can_commit when the entry's counter drains to 0 (U-168)
        wb_rob_update_fault[slot]             = inst.fault
        wb_rob_update_branch_taken[slot]      = inst.branch_taken
        wb_rob_update_branch_mispredict[slot] = inst.branch_mispredict
        wb_rob_update_dest_reg[slot]          = inst.dest_phys_reg
        wb_rob_update_result[slot]            = inst.result_data

        # 5. Mispredict signaling to IEWCL via G5 callable (R28+R29 2026-07-13 fix —
        #    control-plane squash trigger, H1 fix). The legacy wb_mispredict
        #    CallerIfcCL was REMOVED; IEWCL (merged IEWControl per ADR 0020/0024)
        #    passes a cfg_wb_mispredict_handler callable at construct time. The
        #    4 arguments carry the same functional content as the legacy 3 signals:
        #      seqnum        ↔ wb_mispredict_inst.seqNum
        #      tid           ↔ wb_mispredict_inst.tid  (also indexes wb_mispredict_valid)
        #      actual_target ↔ wb_mispredict_inst.actualTarget
        #      branch_taken  ↔ wb_branch_taken
        if inst.flags.is_branch and inst.branch_mispredict:
            cfg_wb_mispredict_handler(
                inst.seqnum, inst.thread,
                inst.branch_info.actual_target, inst.branch_taken,
            )

        # 6. Fault-detect forwarding to IEW Control (ADR 0002 — operand-dependent faults;
        #    replaces ADR 0012 trap_detect. Unconditional traps read by Commit via op_class.)
        if inst.fault_detect:
            wb_fault_detect[inst.thread] = 1
            wb_fault_type[inst.thread]   = inst.fault_type

        # 7. CSR write (ADR 0002 — new_csr_val from Result + csr_num/csr_write_valid from
        #    Instruction object; skipped when inst.csr_write_valid is false, e.g. CSRRS/CSRRC
        #    with rs1=x0, OR when the completion is faulting (F2 amendment 2026-11-18:
        #    _is_fault = (inst.fault != NoFault) OR inst.fault_detect).
        #    CSR read (old value → IntReg dest) already handled by step 3 rf_write.)
        # ADR 0028 (2026-07-13 fix): wb_csr_write_data comes from
        #    WBInfo.new_csr_val (the NEW CSR value = rs1, propagated by FUPool
        #    from ExtractedResult.new_csr_val after CSR compute), NOT from
        #    result_data[0].data (which holds the OLD CSR value for rd).
        if inst.flags.is_csr and inst.csr_write_valid:
            wb_csr_write_valid[slot] = 1
            wb_csr_write_num[slot]   = inst.csr_num           # decode-scope, from Instruction object
            wb_csr_write_data[slot]  = inst.wbinfo.new_csr_val  # NEW CSR value (rs1) from Result (compute())

        advance_pointer(slot)

    # @update_ff: advance pending WB queue read pointer by WritebackWidth
    # @update_ff: deallocate in-flight table entry for each completed inst
```

> The ordering is non-semantic in CL (all buffer to `pending_*` on the consumer side and commit at `@update_ff`), but the ordering is preserved for the wakeup-select critical path: `wakeDependents` and `setReg` must precede `scheduleReadyInsts` in the IQ (which follows in the same `@update_once` phase). See ADR 0001. Wakeup→select is pipelined (`WAKE_LEAD = ISS_LAT + 1 = 3`, signal-fire → operand-read; ADR §20 G-58 (ISS_LAT merge) as amended by §20 G-61) — there is no same-cycle wakeup-select mode. The Scoreboard readiness-bypass still applies, NOT PhysRegFile value-bypass.
>
> **H3 fix (always-advance writeback filter):** The previous spec retained `!isExecuted` entries at the queue head, stalling younger completions (head-of-line blocking). The corrected behavior matches gem5's `writebackInsts()` (`iew.cc:1387,1398,1405`): the loop ALWAYS advances (`inst_num++`), `ppToCommit->notify` is unconditional, and only `wakeDependents`/`setReg` are gated by `isExecuted && !isSquashed && !fault`. Younger completions are NOT blocked. Squashed entries still assert `wb_wake_seqnum_valid` so the IQ can decrement `wbOutstanding` (decision C / IQ C3).
>
> **M7 fix (per-dest decrement):** `pinned_writes_remaining` is decremented per dest inside the dest loop (matching gem5's per-physical-register `getNumPinnedWritesToComplete()` at `iew.cc:1412`), not once before the loop. The previous single-decrement never reached 0 for `dest_count ≥ 2`.
>
> **Per-class WritePorts (ADR 0010):** `rf_write` is per-class with a crossbar router (`xbar_router.allocate(cls, slot)`). Each instruction contributes at most 1 write per class (RISC-V structural constraint), so the per-class port budget is sufficient without overflow arbitration.

> **Vector load completions in this loop (ADR 0043 §20 G-8):** step 3 needs no vector branch — `class_of(inst.dest_phys_reg[d])` selects `VecReg` for a vector entry, so one fired uop contributes exactly **one** `rf_write_req_valid[VecReg][p] = 1` with `rf_write_phys_reg[VecReg][p] = dest_vec_reg` and `rf_write_data[VecReg][p] = data` (`VLEN` bits), and exactly one pending-WB slot, at N+1. Step 2 (`setReg`) is **gated off for an entry flagged `is_vec`**: the per-uop-destination ready-bit already fired from the LSQ in the completion cycle (ADR 0033 §10; §1.6's note), so a WriteBack-side `wb_sb_set` would be a redundant, one-cycle-late second set — the vector path's Phase C contribution is `rf_write` + `wb_rob_update`. Step 1, the filters (§3.3) and the deallocation at the end of the pass are unchanged.
>
> **H1 fix (mispredict signaling) + R28+R29 (2026-07-13):** Step 5 forwards branch-resolution metadata to IEWCL for squash origination via the G5 `cfg_wb_mispredict_handler` callable (the legacy three CallerIfcCL signals `wb_mispredict_valid`/`wb_mispredict_inst`/`wb_branch_taken` were removed on 2026-07-13 — see §1.9 callout). This re-routes gem5's direct IEW→Commit mispredict path as FUPool→WriteBack→IEWCL→Commit (per ADRs 0006/0007/0009, plus ADRs 0020/0024 for IEWControl→IEWCL merge).
>
> **ADR 0002 (fault_detect forwarding, replaces ADR 0012 trap_detect):** Step 6 forwards the operand-dependent fault-detect bit + fault-type enum to IEW Control. Commit executes the actual trap via `ExecContext` — traps are precise at Commit. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT signaled here — Commit reads `inst.op_class` (decode-scope, on the Instruction object) directly for those. ADR 0012's `trap_detect` is replaced by `fault_detect`/`fault_type` per ADR 0002.
>
> **ADR 0002 (squashed completion path):** The `isSquashed` branch handles BOTH `ic_squash`-driven squashes (§3.7) and FUPool-bypass-driven squashes (`fu_complete_squashed=1`, §3.1). In both cases WriteBack skips PhysRegFile/Scoreboard/IEWControl/ROB outputs but STILL sends `wb_wake_seqnum` to IQ so the wakeup chain completes (dependents may also be squashed/bypassed — they need the wake to decrement their own `wbOutstanding`). Without this, a squashed producer would never wake its (possibly-squashed) dependents and the `wbOutstanding` counter would leak, breaking drain detection. The `squashed_from_fu` flag (§2.1) distinguishes the source for diagnostics only — both paths produce identical Phase C behavior.
>
> **ADR 0002 (CSR write at Phase C, step 7):** The CSR write is performed by WriteBack at Phase C (not at commit) using `new_csr_val` from the Result + `inst.csr_num` + `inst.csr_write_valid` from the Instruction object (carried alongside `fu_complete` per ADR 0002). Gated by `inst.csr_write_valid` (false for CSRRS/CSRRC with rs1=x0). The CSR read (old value → IntReg dest) is handled by step 3 `rf_write` — the old CSR value flows through `result_data` as a normal destination register writeback. See §1.10 for the `wb_csr_write` interface.

### 3.3 Writeback Filter

For each instruction at the pending WB queue head, the writeback filter determines which Phase C outputs fire. Per the H3 fix, the queue pointer **always advances** for every entry (matching gem5 `iew.cc:1387,1398,1405`); only `wakeDependents`/`setReg`/`rf_write` are gated. Was IEW §3.5.

| Filter Condition | Effect | Rationale |
|------------------|--------|-----------|
| `inst.isSquashed()` | Phase C squashed completion path (ADR 0002): assert `wb_wake_seqnum_valid` + `wb_wake_decr_wb_outstanding` (if multi-cycle) for `wbOutstanding` decrement AND dependents wakeup; SKIP `rf_write`/`sb_set`/`wb_rob_update`/IEWControl signaling/CSR write. ADVANCE pointer. | Covers BOTH `ic_squash`-driven squashes (§3.7) and FUPool-bypass-driven squashes (`fu_complete_squashed=1`, §3.1 — `squashed_from_fu` distinguishes source for diagnostics). Squashed instructions do NOT update Scoreboard, do NOT write PhysRegFile, do NOT update ROB, do NOT signal IEWControl (no fault/violation/mispredict propagation), do NOT write CSR. The `wb_wake_seqnum_valid` pulse is STILL sent so the IQ can (1) decrement `wbOutstanding` (avoiding leak that would break drain detection) AND (2) propagate wakeup to dependents — who may also be squashed/bypassed but still need the wake to decrement their own `wbOutstanding` (wakeup chain must complete to avoid deadlock). |
| `!inst.isExecuted()` | Phase C partial: forward to ROB (`wb_rob_update_valid=1`, `wb_rob_update_set_completed=0`); suppress `rf_write`/`sb_set`/`wake`/`wb_csr_write`. ADVANCE queue pointer. | Not yet complete (strictly-ordered loads waiting for commit release; SC waiting for store writeback). The instruction is forwarded to the ROB uncompleted; commit will release it (strictly-ordered) or it will be re-executed via retry. The queue pointer advances so younger completions are NOT blocked. Matches gem5 `writebackInsts()` (`iew.cc:1387,1398,1405`) where the loop always advances, `ppToCommit->notify` is unconditional, and only `wakeDependents`/`setReg` are gated by `isExecuted()`. |
| `inst.fault != NoFault` | Phase C partial: `set_completed` + `fault` only; ADVANCE pointer. | Faulting instructions don't produce valid results — `rf_write`/`sb_set`/`wake`/`wb_csr_write` suppressed, but `wb_rob_update_set_completed` and `wb_rob_update_fault` are still asserted so Commit sees the fault. (Note: operand-dependent faults from `compute()` flow via `fault_detect`/`fault_type` — see §3.2 step 6 — not via this `inst.fault` field, which is for LSQ-sourced faults.) |
| `inst.fault_detect` (FU-compute carrier) — **F2 amendment 2026-11-18** | Phase C **state-write suppression**: `rf_write`/`fflags_write` and `wb_csr_write` (incl. fcsr-family variants) do NOT fire. RETAIN unchanged: `wb_wake_seqnum`/wbOutstanding accounting, `wb_sb_set`, `wb_rob_update` (set_completed + shared fault slot), `wb_fault`/`wb_fault_detect` forwarding to Commit, mispredict forwarding. ADVANCE pointer. | **Trap-at-commit no-commit** (grill Q3, plan-set 2026-11-18): a faulting/trapping completion has ZERO architectural side effects. The fault predicate spans BOTH carriers (`inst.fault != NoFault OR fault_detect`). `wake`/`sb_set` are speculative bookkeeping reclaimed by trap squash (`setRegSquash`) and are intentionally retained. |
| (passes all filters) | Full Phase C: canonical ordering `wakeDependents → setReg → rf_write → wb_rob_update` + mispredict forwarding + fault_detect forwarding + CSR write (§3.2). State-writing steps 3/7 are write-enabled with `not (inst.fault != NoFault OR inst.fault_detect)`. ADVANCE pointer. | Normal writeback path (non-faulting). |

> Per IEW §3.6 note: "IEW does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility. Squashed instructions reaching writeback are filtered out and do not update the Scoreboard." This responsibility now belongs to WriteBack. Note however that squashed completions STILL call `wakeDependents` (via `wb_wake_seqnum`) per ADR 0002 — the wakeup chain must complete to avoid deadlock.
>
> **H3 fix:** The previous spec retained `!isExecuted` entries at the queue head ("Retains queue head — younger entries stall behind"), which is factually wrong versus gem5 and creates head-of-line blocking. The corrected behavior always advances the pointer, gating only `wakeDependents`/`setReg`/`rf_write` — simpler HW (no stall logic) and higher performance. See §4.3 for the timing table.
>
> **ADR 0002 (squashed completion path):** The squashed filter row is expanded to explicitly list what is SKIPPED (PhysRegFile/Scoreboard/ROB/IEWControl/CSR) and what is RETAINED (`wb_wake_seqnum` for both `wbOutstanding` decrement AND dependents wakeup). The FUPool-bypass path (`fu_complete_squashed=1`) feeds into this same filter via the `isSquashed` flag set in §3.1.

### 3.4 LSQ execute_resp Consumption (Async / Combinational, @update_once)

Consumes `lsq_execute_resp` from the LSQ (§1.2). Memory instructions route results through WriteBack to PhysRegFile (per ADR 0007 — LSQ no longer routes to IEW).

```
process_lsq_execute_resp():
    if not pending_lsq_execute_resp.valid:
        return
    resp = pending_lsq_execute_resp
    entry = inflight_table.CAM(resp.seqnum)
    if entry is None:
        return                                      # stale

    if resp.is_sc and resp.result == SC_FAILURE:
        # SC failure: schedule 1-cycle deferred WritebackEvent (§3.5)
        schedule_writeback_event(resp.seqnum, sc_failure=True, at = curTick + 1)
        return                                      # not pushed to pending WB queue yet

    # Vector load completion — `create_vec_load` (E4b; ADR 0043 §20 G-8).
    # ONE per load uop, fired when THAT uop's bitmap fills (Q40), bounded
    # <= VLoadPorts per cycle (MergeBuffer §3.2 #6). The in-flight entry is
    # per-INSTRUCTION (keyed seqnum; D-1=B siblings share one rob_idx), so the
    # destination register comes from THIS payload, never from entry.dest_phys_reg.
    if resp.is_vec:
        c = resp.create_vec_load
        pending_wb_queue.push({
            seqnum:        c.seqnum,
            result_data:   [{valid: 1, data: c.data}]    # VLEN bits — the whole write
                           + [{valid: 0, data: 0}] * (MaxDestRegs - 1),
            dest_phys_reg: [c.dest_vec_reg],             # ONE VecReg (B-5: reg_offset retired)
            dest_count:    1,                            # one uop writes one VLEN register
            is_vec:        1,
            thread:        c.tid,
            fault:         resp.fault,                   # = c.fault_info; §3.3 suppresses rf_write
            squashed:      c.squashed,                   # §3.4 write-skip: drop rf_write only
            vl_new:        c.vl_new,                     # sideband; parent/commit rules consume it
            branch_taken:      0,
            branch_mispredict: 0,
            branch_info:       0,
            fault_detect:      0,
            fault_type:        0,
            squashed_from_fu:  0,
            ...
        })
        entry.pending_wb = 1
        entry.executed   = 1          # same defensive set as the scalar path (M8)
        return

    # Load / store / AMO / SC success: push to pending WB queue
    # M4 fix: use entry.dest_count (authoritative from ro_inst_issued), not hardcoded 1.
    # Regular non-AMO/non-SC stores have dest_count = 0 (they write only to memory,
    # no PhysRegFile destination) — hardcoding 1 would assert rf_write_req_valid for a
    # non-existent dest register (fatal invariant violation vs PhysRegFile §2.2).
    pending_wb_queue.push({
        seqnum:        resp.seqnum,
        # Construct arrayed result_data based on entry.dest_count (M4 fix)
        result_data:   [{valid: (entry.dest_count >= 1), data: resp.result}]
                       + [{valid: 0, data: 0}] * (MaxDestRegs - max(entry.dest_count, 1)),
        dest_phys_reg: entry.dest_phys_reg,
        dest_count:    entry.dest_count,            # M4 fix: 0 for regular stores; 1 for loads/AMO/SC
        thread:        entry.thread,
        flags:         entry.flags,
        fault:         resp.fault,
        branch_taken:      0,                       # memory ops are not branches (H2)
        branch_mispredict: 0,
        branch_info:       0,
        fault_detect:      0,                       # memory ops don't fault via compute() (ADR 0002);
                                                    # LSQ faults flow via resp.fault, not fault_detect
        fault_type:        0,
        squashed_from_fu:  0,                       # LSQ path is not FUPool-bypass (ADR 0002)
        ...
    })
    entry.pending_wb   = 1
    entry.executed     = 1          # M8 fix: defensive set — LSQ asserts ro_inst_executed
                                    # concurrently (lsq_unit.cc:625,660,716,1112); defensive
                                    # set avoids @update_once ordering dependence between
                                    # two CallerIfcCL methods (lsq_execute_resp + ro_inst_executed)
```

| Memory op type | `lsq_execute_resp` timing | Phase C timing |
|----------------|---------------------------|----------------|
| Load (forwarded) | Combinational, same cycle as execute | Next cycle |
| Load (D-Cache hit) | Async, `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` after execute | Next cycle after resp |
| Load (D-Cache miss) | Async, variable | Next cycle after resp |
| Store (non-SC) | Combinational, same cycle as execute | Next cycle (or early-completion path per IEW §3.4) |
| AMO | Combinational at execute + async old-value resp | Next cycle after async resp |
| SC success | Combinational at store writeback | Next cycle |
| SC failure | 1-cycle deferred `WritebackEvent` | Next cycle after `WritebackEvent` fires |
| Vector load (`create_vec_load`, E4b) | Async — the MergeBuffer completion pass, arbitrated ≤ `VLoadPorts`/cycle (MergeBuffer §3.2 #6) | Next cycle after resp: Phase C commits `data` to `dest_vec_reg` (§4.1 — receive 0, Phase C +1, i.e. the N+1 value write Block §3.5(b) leaves with WriteBack) **LSQv2 (§20 G-02(a)): Phase C commits NO data from `create_vec_load` (signal-only); the vector register writes ride the MB's `vrf_partial_write` port (one masked write per arriving cflow beat). LSQv1: as written.** |

> Authoritative timing is LSQ §4.1. The IEW summary previously omitted the `DTLB_HIT_CYCLES` component — WriteBack defers to LSQ §4.1 for memory result timing.

> **Which vector completions commit `data`, and which do not (ADR 0043 §20 G-8).** Three vector completion classes must be told apart by the write alone (MergeBuffer §3.5 #3(ii)):
> - **Faulting completion** (`fault_info ≠ None` — MergeBuffer §3.4 #2/#4): `create_vec_load(fault_info, vl_new=None)` fires with **no data write**. The §3.3 `fault` filter is already this sink's write-suppression rule for it — `rf_write`/`sb_set`/`wb_csr_write` suppressed, `wb_rob_update_set_completed` + `fault` asserted, pointer advances. **No new term.**
> - **Below-`vstart` vstart-resume re-issue** (ADR §17 `g-V6`; MergeBuffer §3.5): fires the ONE `create_vec_load` **with `squashed = True`**, plus `fu_real_complete`, the per-uop-destination ready-bit and the VLQ mark — but its `data` **is not committed to the PhysRegFile** — the destination's value reaches the register via the MergeBuffer's `old_vd` **initialization edge** (ADR §20 G-49: resume-time `old_vd` = the committed pre-trap partial result), so the N+1 write of an unmeaningful `data` would only clobber it.
> - **Zero-participation completion** (ADR §15 R2; MergeBuffer §3.2 #1): the opposite — it **does** commit `data`, the undisturbed `old_vd` assembled per `vta`, because nothing was written before. MergeBuffer §3.5 #3(ii) makes these two "no-access" completions differ *exactly* by this write.
>
> **The carrier for the second class is `squashed`, and this section now states the rule it previously declined to pick (Block §3.5(b) defines the field).** Block §3.5(b)'s signature — `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None)` — gives `fault_info` for the first class and **`squashed` for the second**: a below-`vstart` re-issue presents `fault_info = None`, `vl_new = None`, **`squashed = True`** (MergeBuffer §3.5 #1), whereas every completion that must write presents all three at their defaults. **The rule: `squashed` means the uop completes — `fu_real_complete` and `sb_setReg` fire — and `rf_write` does not.** On this path WriteBack therefore suppresses **`rf_write` and nothing else**: the N+1 PhysRegFile write is dropped, while `wb_rob_update_set_completed`, `wb_sb_set` and `wb_wake_seqnum` still fire, so the ROB and the scoreboard **advance** — which is the whole point of the alive case, whose result merely does not need re-writing. **This is NOT §3.3's `isSquashed` filter:** that flag's sources are `ic_squash` (§3.7) and `fu_complete_squashed` (§3.1), its skip set is wider (PhysRegFile/Scoreboard/ROB/IEWControl/CSR) and ADR 0002 owns it; the two are **distinct pending-queue fields** (§2.2). **The two skip cases do NOT ride this one member — they split, and this section states the split:** **case (i) redirect-squash** (the uop is *dead*: an older fault/mispredict redirected past it, so its result belongs to an abandoned instruction) rides **`isSquashed`** — §3.7 sets it from `ic_squash` (§2.1), so a `create_vec_load` that already fired presents `squashed = False` and is caught by §3.3's wider skip set, while a redirect landing before the MergeBuffer fires emits no payload at all (MergeBuffer §3.3); **case (ii) below-`vstart` re-issue** (the uop is *alive*; under §20 G-49 the value rides the initialization edge, never `data`) rides **`squashed`** — the member this section's rule applies to. The two are asserted on their own carriers at Block §7's §20 G-15.

> **The third vector member — `dest_alias_old` (U25 (a), RULED 2026-12-13; Block §3.5(b) defines the member).** A `create_vec_load` presenting `dest_alias_old = True` — always with `squashed = False`, `fault_info = None`, `vl_new = None` — completes as the alive case does: `fu_real_complete`, `sb_setReg` and `wb_rob_update_set_completed` fire, and `rf_write` does not. The reason differs from case (ii): the value is not written into the allocated register by another edge — it is not written at all, because the uop's whole-register value is the previous physical register's content entire. The vector branch therefore pushes `dest_alias_old` into the pending-WB entry beside `squashed`, and the ROB update marks the uop's destination as its previous register: at commit the allocated register is freed and the previous register stands as the mapping (the free swap — Commit §3.4's U-012 non-commit is its ruled form for the truncation case; the bookkeeping itself is Commit/Rename's, the mark on this update is this block's). It is neither `isSquashed` nor `squashed`: those suppress a write into a register that stays mapped; this member changes which register is mapped.

### 3.5 SC Result Datapath (Coordinate with IEW Control)

Store-conditional (SC) instructions follow a deferred-completion flow (was IEW §3.9). Per ADR 0007 item 8, the SC flow is split: **WriteBack handles the datapath** (route SC result data to PhysRegFile/ROB), **IEW Control handles the control** (completion/fault coordination, retry decision).

**SC datapath flow (WriteBack-owned):**

| Step | Owner | Action |
|------|-------|--------|
| 1. SC result arrives | LSQ → WriteBack | `lsq_execute_resp` with `is_sc=1`, `result` = SC success bit (1=success, 0=failure) |
| 2a. SC failure | WriteBack | Schedule 1-cycle deferred `WritebackEvent` (`curTick + 1`); do NOT push to pending WB queue yet. The SC instruction does not produce a D-cache write. |
| 2b. SC success | WriteBack | Push SC result (success bit = 1) to pending WB queue; normal Phase C path |
| 3. `WritebackEvent` fires (failure) | WriteBack | Push SC failure result (success bit = 0) to pending WB queue; set `executed=1` in in-flight table |
| 4. Phase C | WriteBack | `rf_write` SC result bit to dest phys reg; `wb_rob_update` with result + `set_completed`; `wb_wake_seqnum` to IQ |
| 5. Report to IEW Control | WriteBack → IEW Control | `ic_sc_complete` = `{valid: 1, seqNum: inst.seqnum, succeeded: sc_succeeded}` (IEWControl C3 fix — direction reversed; was `wb_sc_result`) |

**SC completion / fault reporting (WriteBack → IEW Control, per IEWControl C3 fix):**

| Signal | Direction | Purpose |
|--------|-----------|---------|
| `ic_sc_complete` | WriteBack → IEW Control | SC completion notification: `{valid, seqNum, succeeded}`. WriteBack performs the LL/SC reservation check at Phase C and knows the SC result first; IEW Control consumes it for retry/squash control coordination |
| `ic_sc_fault` | WriteBack → IEW Control | SC fault notification: `{valid, seqNum, fault}`. Asserted when an SC completes with a fault (e.g., memory access fault). IEW Control coordinates the fault path with Commit |

```
# SC completion (LL/SC reservation check performed at WriteBack Phase C — IEWControl C3 fix)
if inst.flags.is_sc and inst.executed:
    sc_succeeded = check_llsc_reservation(inst.thread, inst.seqnum)
    ic_sc_complete = {valid: 1, seqNum: inst.seqnum, succeeded: sc_succeeded}
    if not sc_succeeded and inst.fault != NoFault:
        ic_sc_fault = {valid: 1, seqNum: inst.seqnum, fault: inst.fault}
```

> **IEWControl C3 fix (SC direction reversal):** The previous spec listed `ic_sc_complete` / `ic_sc_fault` as IEW Control → WriteBack inputs (direction reversed). Per ADR 0007 item 8 (control/datapath split), the LL/SC reservation check runs in WriteBack's Phase C, so WriteBack knows the SC result first — the signals are **WriteBack → IEW Control outputs** with structured payload `{valid, seqNum, succeeded/fault}`. The previous `wb_sc_result[MaxThreads]` output was removed — its information is subsumed by `ic_sc_complete.succeeded`. The `ic_` prefix is a naming inconsistency retained to avoid churn.
>
> The 1-cycle `WritebackEvent` for SC failure mirrors gem5's `lsq_unit.cc:905` (`curTick() + 1`). In the CL model, this is a `pending_*` entry that fires 1 cycle later (scheduled in `@update_ff`, processed in `@update_once` of the next cycle). SC success defers `setExecuted()` to store writeback (per IEW §3.9) — `ro_inst_executed` for SC is asserted by the LSQ at store writeback time, not at execute time.

### 3.6 In-Flight Tracking Updates

The in-flight table (§2.1) is updated by three producer signals and one internal completion:

| Update | Source | Field set | Timing |
|--------|--------|-----------|--------|
| **Allocate entry** | `ro_inst_issued` (ReadOperand, §1.3) | `seqnum`, `dest_phys_reg`, `dest_count`, `thread`, `flags`, `issued=1`, `executed=0`, `pending_wb=0`, `pinned_writes_remaining=initial_pinned`, `op_latency=ro_inst_issued_op_latency` | `@update_ff` |
| **Mark executed** | `ro_inst_executed` (FUPool non-mem / LSQ mem, §1.4) | `executed=1` on matching seqnum | `@update_ff` |
| **Mark pending WB** | `fu_complete` (§1.1) / `lsq_execute_resp` (§1.2) | `pending_wb=1` (result data + branch/trap metadata pushed to pending WB queue and latched into entry per §3.1/§3.4) | `@update_once` sets flag, `@update_ff` commits |
| **Deallocate** | Phase C completion (§3.2) | Clear entry (free slot) | `@update_ff` after `wb_rob_update` fires |

> Per ADR 0007 item 11: "producers (ReadOperand, FUPool, LSQ) signal issued/executed; IEW Control queries for drain/squash." WriteBack is the sink/completion point — it owns the table and the lifecycle. The CAM by seqnum (ADR 0009) is the lookup mechanism for all three producers' completions.

### 3.7 Squash Handling

> **Update (ADR o3_execute 0028 + 0033 §10, 2026-07-23):** The `wb_wake_seqnum` references in this section (table row, code comment, and ADR 0002 callout) reflect the pre-0028/0033 model. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), `wb_wake_seqnum` is superseded by `wb_wake_destreg((dest_reg_flat_indices, decr_wb_outstanding))`. Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), the wakeup is **further** superseded: FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` directly to the IQ parent at cycle N (deallocate + counter-based wakeup broadcast), and FU/LSQ fires `sb_setReg(dest_phys_reg)` directly to the Scoreboard at N. **CRITICAL (ADR 0033 §10): only `sb_setReg` moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** WriteBack's squash role narrows to filtering its own `pending_wb_queue` (set `isSquashed=1`) and skipping `rf_write`/`wb_rob_update`/`wb_csr_write` for squashed entries; the wakeup-chain invariant ("STILL send wake to dependents") is now satisfied by FU/LSQ firing `fu_real_complete` directly. The pre-0028/0033 description below is retained as the historical model.

WriteBack consumes `ic_squash` from IEW Control (§1.9) and performs two squash actions. WriteBack does NOT originate squashes (that is IEW Control's responsibility) — it only consumes them.

| Action | Target | Effect |
|--------|--------|--------|
| **Filter pending WB queue** | Pending WB queue entries with `seqnum > ic_squash_seqnum` | Mark as squashed (set `isSquashed=1`); writeback filter (§3.3) drops them — no `rf_write`, no `sb_set`, no `wb_rob_update`, no IEWControl signaling, no `wb_csr_write`. STILL sends `wb_wake_seqnum` (per ADR 0002 — wakeup chain must complete to avoid deadlock and `wbOutstanding` leak). |
| **Clear in-flight table** | In-flight table entries with `seqnum > ic_squash_seqnum` | Invalidate entries (free slots) in `@update_ff` |

```
on_squash(tid, squash_seqnum):
    # @update_once: mark pending WB queue entries
    for entry in pending_wb_queue:
        if entry.thread == tid and entry.seqnum > squash_seqnum:
            entry.isSquashed = 1                    # writeback filter (§3.3) handles:
                                                    #   skip rf_write/sb_set/rob_update/IEWControl/CSR
                                                    #   STILL send wb_wake_seqnum (ADR 0002)

    # @update_ff: clear in-flight table entries
    for slot in inflight_table:
        if slot.thread == tid and slot.seqnum > squash_seqnum:
            slot.valid = 0                          # free slot
```

> WriteBack does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility via its squash recovery path. WriteBack only filters its own queue and clears its own in-flight table.
>
> **ADR 0002 (squashed completion path):** Squashed entries (whether from `ic_squash` here or from FUPool's bypass path `fu_complete_squashed=1` in §3.1) STILL send `wb_wake_seqnum` to IQ — the wakeup chain must complete so dependents (who may also be squashed/bypassed) can decrement their own `wbOutstanding`. Without this, a squashed producer would never wake its dependents and the `wbOutstanding` counter would leak, breaking drain detection. The `squashed_from_fu` flag (§2.1) distinguishes the FUPool-bypass source from the `ic_squash` source for diagnostics — both produce the same Phase C behavior (skip PhysRegFile/Scoreboard/IEWControl/ROB/CSR, retain `wb_wake_seqnum`).

### 3.8 Drain Status Query

IEW Control queries WriteBack for drain status via `ic_drain_query` (§1.9). WriteBack responds with `wb_drain_done`.

| Drain condition | Description |
|-----------------|-------------|
| Pending WB queue empty | No instructions waiting for Phase C |
| In-flight table empty | No instructions issued but not yet written back |
| No pending completions | No buffered `pending_fu_complete` / `pending_lsq_execute_resp` |
| No scheduled `WritebackEvent`s | No pending SC failure deferred completions |

```
wb_drain_done[tid] = (
    pending_wb_queue.empty(tid) and
    inflight_table.empty(tid) and
    not pending_fu_complete.valid and
    not pending_lsq_execute_resp.valid and
    no_scheduled_writeback_events(tid)
)
```

> IEW Control aggregates `wb_drain_done` with drain status from IQ, FUPool, LSQ, and Dispatch to determine overall CPU drain status (was IEW §3.7). WriteBack is one of the drain contributors.

---

## 4. Timing

### 4.1 Phase C Latency

| Stage | Cycles | Function |
|-------|--------|----------|
| **Completion receive** | 0 (combinational CAM) | `fu_complete` / `lsq_execute_resp` buffered to `pending_*`, CAM in-flight table |
| **Pending WB queue push** | 0 (combinational, same `@update_once`) | Result data pushed to queue tail |
| **Phase C processing** | 1 (queue head → outputs) | `wakeDependents → setReg → rf_write → wb_rob_update` (canonical ordering, ADR 0001) |
| **Pointer advance** | 1 (`@update_ff`) | Pending WB queue read pointer advances by `WritebackWidth` |

### 4.2 End-to-End Phase B → Phase C Timing

```
Cycle N          (Issue):     IQ issues → ReadOperand (Phase A) → ro_inst_issued to WriteBack
                              (in-flight table entry allocated)

Cycle N+D        (Execute):   ReadOperand hands off → FUPool (Phase B) / LSQ (Phase B2)
                              (D = issueToExecuteDelay + RF_READ_LATENCY)

Cycle N+D+L      (Complete):  FUPool fu_complete (L = opLatency) OR LSQ execute_resp
                              → WriteBack CAM in-flight, push pending WB queue
                              → ro_inst_executed to WriteBack (filter gate)

Cycle N+D+L+1    (Writeback): Phase C: wakeDependents → setReg → rf_write → wb_rob_update
                              (woken dependents selectable at N+D+L+2: pipelined wakeup→select, `WAKE_LEAD = ISS_LAT + 1 = 3` — ADR §20 G-61)

Cycle N+D+L+2    (Schedule):  woken dependents selected (issued) this cycle; ReadOperand at N+D+L+4
```

> `wakeDependents` and `setReg` in cycle N+D+L+1 flip readiness bits combinationally; the IQ selector sees them in the next cycle (N+D+L+2), selects the woken dependents that cycle, and the woken dependents reach ReadOperand at N+D+L+4 (`WAKE_LEAD = ISS_LAT + 1 = 3`, signal-fire → operand-read; ADR §20 G-58 (ISS_LAT merge) as amended by §20 G-61). The extra hop FUPool→WriteBack→IQ (ADR 0009) is invisible: WriteBack signals IQ via `wb_wake_seqnum` in the same `@update_once` phase.

### 4.3 Writeback Filter Timing

| Filter condition | Effect on queue entry |
|------------------|----------------------|
| `isSquashed` | Phase C squashed (ADR 0002): `wb_wake_seqnum_valid` + `wb_wake_decr_wb_outstanding` (if multi-cycle) asserted for `wbOutstanding` decrement AND dependents wakeup; no `rf_write`/`sb_set`/`wb_rob_update`/IEWControl signaling/`wb_csr_write`; pointer ADVANCES |
| `!isExecuted` | Phase C partial (forward to ROB uncompleted, no wake/setReg/rf_write/wb_csr_write); pointer ADVANCES |
| `fault != NoFault` | Phase C partial: `set_completed` + `fault` only; no `rf_write`/`sb_set`/`wake`/`wb_csr_write`; pointer ADVANCES |
| (passes all filters) | Full Phase C: canonical ordering + mispredict forwarding + fault_detect forwarding + CSR write (§3.2); pointer ADVANCES |

> **H3 fix:** The `!isExecuted` partial path forwards the instruction to the ROB uncompleted (matching gem5's `ppToCommit->notify(inst)` at `iew.cc:1398`). The ROB marks the entry not-ready; commit handles the wait (strictly-ordered loads release via `replayMemInst` at `iew.cc:1506`, deferred SC completes via the 1-cycle `WritebackEvent`). Younger completions are NOT blocked — the queue pointer advances, mirroring gem5's always-advance `writebackInsts()` loop (`iew.cc:1387`). The previous spec's "Retained (pointer does NOT advance; re-evaluated next cycle)" was factually wrong versus gem5 and created head-of-line blocking.

### 4.4 Async Load Writeback Timing

```
Cycle N       (Issue):     IQ selects load → ReadOperand → ro_inst_issued
Cycle N+D     (Execute):   LSQ execute_load → D-Cache timing req sent
Cycle N+D+L   (D-cache):   recvTimingResp → LSQ execute_resp (is_async=1) → WriteBack
Cycle N+D+L+1 (WB push):   WriteBack pushes to pending WB queue, sets ro_inst_executed
Cycle N+D+L+2 (Phase C):   wakeDependents → setReg → rf_write → wb_rob_update
Cycle N+D+L+3 (Schedule):  woken dependents selectable

Where: D = issueToExecuteDelay + RF_READ_LATENCY, L = DCACHE_HIT_CYCLES (hit) or variable (miss)
```

### 4.5 SC Failure 1-Cycle WritebackEvent Timing

```
Cycle N       (Store WB):  LSQ checks LL/SC reservation → SC failure
Cycle N       (same):      LSQ execute_resp (is_sc=1, result=0) → WriteBack
Cycle N       (same):      WriteBack schedules WritebackEvent at curTick+1
Cycle N+1     (WB event):  WritebackEvent fires → push SC failure result to pending WB queue
Cycle N+2     (Phase C):   wakeDependents → setReg → rf_write (result=0) → wb_rob_update
```

### 4.6 Combinational vs. Registered Signal Classification

| Category | Timing | Examples |
|----------|--------|----------|
| FUPool completion (`fu_complete_*`) | Registered (FUPool output, N+opLatency) | `fu_complete_valid`, `fu_complete_seqnum`, `fu_complete_result_data[]` |
| LSQ execute_resp | Async (loads, incl. the vector `create_vec_load` fire) / Combinational (stores/AMO) | `lsq_execute_resp_*`, `lsq_execute_resp_is_vec`, `create_vec_load` |
| ReadOperand issued | Combinational (issue cycle) | `ro_inst_issued_*` |
| FUPool/LSQ executed | Combinational (completion cycle) | `ro_inst_executed_*` |
| Phase C outputs (`rf_write`, `wb_sb_set`, `wb_rob_update`, `wb_wake_seqnum`, `wb_fault_detect`, `wb_fault_type`, `wb_csr_write`, `ic_sc_*`) | Combinational (writeback cycle, `@update_once`) | All WriteBack→consumer CallerIfcCL outputs. (Mispredict is no longer a CallerIfcCL — R28+R29 2026-07-13: flows via G5 `cfg_wb_mispredict_handler` callable; see §1.9.) |
| IEW Control inputs (`ic_squash`, `ic_drain_query`) | Registered (`commitToIEWDelay`) or combinational | `ic_squash`, `ic_drain_query` |
| Drain/status outputs (`wb_drain_done`) | Combinational (query response) | `wb_drain_done` |
| Pending WB queue pointers | Registered (`@update_ff`) | `wbCycle`, `wbNumInst`, read/write pointers |

---

## 5. Major Data Flows

### 5.1 FUPool → WriteBack → PhysRegFile / Scoreboard / ROB / IQ / IEW Control Flow

```
FUPool (Phase B complete, N+opLatency)
    │
    │ fu_complete_valid + fu_complete_seqnum + fu_complete_result_data[MaxDestRegs]
    │   + fu_complete_branch_taken/_mispredict/_info (H2)
    │   + fu_complete_squashed (ADR 0002 — FUPool bypass path)
    │   + fu_complete_fault_detect/_type (ADR 0002 — operand-dependent faults, replaces ADR 0012 trap_detect)
    │   + Instruction object reference (carries destRegSpecs, csr_num, csr_write_valid, op_class — ADR 0002)
    ▼
WriteBack (Phase C owner)
    │
    ├─ CAM in-flight table for seqnum (§2.1)
    ├─ Push result + branch/fault/squashed metadata into pending WB queue (§2.2)
    │   (if fu_complete_squashed=1: set isSquashed=1 + squashed_from_fu=1 — synthetic result_data, not written to PhysRegFile)
    │
    │ (next @update_once, queue head)
    ▼
WriteBack.writebackInsts() — canonical Phase C ordering (ADR 0001):
    │
    ├─→ IQ.wakeDependents        (wb_wake_seqnum + wb_wake_decr_wb_outstanding)  [critical path — readiness-bypass]
    │                             [ALSO sent for squashed completions — wakeup chain must complete (ADR 0002)]
    ├─→ Scoreboard.setReg        (wb_sb_set_*)            [critical path — readiness-bypass]
    ├─→ PhysRegFile.write        (rf_write_* per-class, ADR 0010)  [off critical path — registered write]
    ├─→ ROB.update               (wb_rob_update_*)        [off critical path — completion status]
    ├─→ IEWCL.mispredict         (cfg_wb_mispredict_handler G5 callable, H1+R28+R29 2026-07-13) [control-plane squash trigger — if branch mispredict]
    ├─→ IEW Control.fault        (wb_fault_detect/_type, ADR 0002) [fault forwarding — if operand-dependent fault]
    └─→ CSR File.write           (wb_csr_write_*, ADR 0002) [CSR write — if CSR op + csr_write_valid]
    │
    ▼
IQ.scheduleReadyInsts (woken dependents eligible next cycle; pipelined wakeup→select, `WAKE_LEAD = ISS_LAT + 1 = 3` — ADR §20 G-61)
```

### 5.2 LSQ → WriteBack Async Load Flow

```
D-Cache response (any cycle) → LSQ recvTimingResp
    │
    │ lsq_execute_resp_valid + lsq_execute_resp_seqnum + lsq_execute_resp_result + is_async=1
    ▼
WriteBack (Phase C owner)
    │
    ├─ CAM in-flight table for seqnum
    ├─ Push result into pending WB queue
    ├─ ro_inst_executed (from LSQ) sets executed=1 (filter gate)
    │
    │ (next @update_once, queue head)
    ▼
WriteBack.writebackInsts() — Phase C:
    ├─→ IQ.wakeDependents        (wb_wake_seqnum)
    ├─→ Scoreboard.setReg        (wb_sb_set_*)
    ├─→ PhysRegFile.write        (rf_write_*)             [load data → dest phys reg]
    └─→ ROB.update               (wb_rob_update_*)        [set_completed, effective_addr]
```

```
Vector load — `create_vec_load` (E4b; ADR 0043 §20 G-8):

MergeBuffer completion pass (arbitrated oldest (rob_idx, entry_id) first,
    <= VLoadPorts fires/cycle — MergeBuffer §3.2 #6)
    │
    │ lsq_execute_resp_is_vec + create_vec_load(seqnum, tid, dest_vec_reg,
    │        data[VLEN], squashed, fault_info, vl_new)      [parent W15, Layer 4]
    │   + fu_real_complete + per-uop-destination sb_setReg  [same cycle, from the LSQ
    │                                                        — ADR 0033 §10, NOT WriteBack]
    ▼
WriteBack (Phase C owner)
    ├─ CAM in-flight table for seqnum
    ├─ Push {dest_phys_reg: [dest_vec_reg], dest_count: 1, data[VLEN]}
    │   into the pending WB queue (§3.4)
    │   (squashed → §3.4 write-skip: no rf_write, ROB/scoreboard still advance;
    │    fault_info → §3.3 fault filter: no rf_write)
    │
    │ (next @update_once, queue head)
    ▼
WriteBack.writebackInsts() — Phase C at N+1:
    ├─→ PhysRegFile.write   rf_write_req_valid[VecReg][p] = 1
    │                       rf_write_phys_reg[VecReg][p]  = dest_vec_reg
    │                       rf_write_data[VecReg][p]      = data   (VLEN bits)
    └─→ ROB.update          (wb_rob_update_*)
        (no second wb_sb_set — the per-uop ready-bit already fired at N, §1.6)
```

### 5.3 SC Result Datapath Flow (WriteBack datapath + IEW Control control)

```
LSQ store writeback → LL/SC reservation check
    │
    ├─ SC success: lsq_execute_resp (is_sc=1, result=1) ─→ WriteBack
    │       └─ push to pending WB queue ─→ Phase C (rf_write success bit) ─→ ic_sc_complete={valid,seqNum,succeeded=1} ─→ IEW Control
    │
    └─ SC failure: lsq_execute_resp (is_sc=1, result=0) ─→ WriteBack
            └─ schedule 1-cycle WritebackEvent
                    │
                    ▼ (curTick + 1)
                WritebackEvent fires ─→ push failure result to pending WB queue ─→ Phase C (rf_write result=0)
                    │
                    └─ ic_sc_complete={valid,seqNum,succeeded=0} ─→ IEW Control (control: retry/squash decision)
                    │
                    └─ (if fault) ic_sc_fault={valid,seqNum,fault} ─→ IEW Control (fault coordination)
```

### 5.4 Squash Filter Flow

```
IEW Control ──ic_squash + ic_squash_seqnum──→ WriteBack
    │
    ├─ Mark pending WB queue entries (seqnum > squash_seqnum) as isSquashed=1
    │       └─ writeback filter (§3.3) drops them — no rf_write/sb_set/wb_rob_update/IEWControl/CSR
    │          STILL sends wb_wake_seqnum to IQ (ADR 0002 — wakeup chain must complete)
    │
    └─ Clear in-flight table entries (seqnum > squash_seqnum) — free slots (@update_ff)
            │
            └─ in-flight table deallocated; no stale completions accepted

(FUPool-bypass path: fu_complete_squashed=1 → §3.1 sets isSquashed=1 + squashed_from_fu=1
 → same §3.3 squashed completion path — identical Phase C behavior)
```

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `WritebackWidth_Int` / `WritebackWidth_Float` / `WritebackWidth_Vec` / `WritebackWidth_FFlags` | `NumFUs_Int + DcacheReadPorts + 1` (= 10) / `NumFUs_Float + DcacheReadPorts` (= 7) / `NumFUs_Vector + VLoadPorts` (= 4) / `NumFUs_Float` (= 4) | Per-class Phase C processing budgets (ADR 0057, §3.2). The small classes (VecElem/VecPred/Mat) use `IssueWidth_Vector` (= 1); Control is 2 per thread. The global `WritebackWidth` is deleted as a processing cap |
| `MaxWidth` | compile-time | Max pipeline width |
| `MaxDestRegs` | compile-time | Max destination registers per instruction (drives arrayed result interface, ADR 0006 D6) |
| `MaxSrcRegs` | compile-time | Max source registers per instruction (not directly used by WriteBack, referenced for width consistency) |
| `PendingWBQueueDepth` | 8 (completion buffer slots) | Bounded pending writeback queue (completion buffer) depth; the buffer stays 8 slots under the per-class budgets (§3.2) |
| `MaxAsyncWritebacksPerCycle` | 1 (or = D-cache response ports) | Max async load writebacks (`lsq_execute_resp` with `is_async=1`) per cycle — the vector `create_vec_load` joins this budget as an async arrival, bounded ≤ `VLoadPorts`/cycle (§1.2) |
| `WritebackArbitrationPolicy` | `oldest_first` | WB arbitration: `oldest_first` (mandatory default, age-based via pending WB queue FIFO order) or `fifo` (gem5-compat, not recommended) |
| `IssueWidth` | — | Max instructions issued per cycle (sizes in-flight table upper bound) |
| `maxLatency` | — | Max FU opLatency (sizes in-flight table upper bound: `≤ IssueWidth × maxLatency`) |
| `InFlightTableDepth` | `IssueWidth × maxLatency` (upper bound) | In-flight tracking table depth (§2.1) |
| `MaxThreads` | compile-time | Max hardware thread count |
| `SeqNumWidth` | — | Seqnum bit width (CAM key) |
| `PhysRegIdWidth` | — | Physical register index width |
| `RegDataWidth` | — | Register data width |
| `RegClassWidth` | — | Register class width (Int/Float/Vec/...) |
| `FaultWidth` | — | Fault encoding width |
| `AddrWidth` | — | Effective address width |
| `SCResultWidth` | 1 | SC result bit width (success/failure) |
| `LatencyWidth` | — | FU opLatency bit width (drives `ro_inst_issued_op_latency`, §1.3, and `wb_wake_decr_wb_outstanding`, §1.7) |
| `BranchInfoWidth` | — | Branch resolution bundle width `{actualTarget, branchType, predictedTarget}` (drives `fu_complete_branch_info`, §1.1; `wb_mispredict_inst`, §1.9) |
| `FaultTypeWidth` | — | Operand-dependent fault type enum width (ADR 0002 — drives `fu_complete_fault_type`, §1.1; `wb_fault_type`, §1.9; `fault_type` in-flight entry field, §2.1) |
| `CSRNumWidth` | 12 (RISC-V) | CSR number width (ADR 0002 — drives `wb_csr_write_num`, §1.10; sourced from `inst.csr_num` decode-scope field) |
| `WritePorts[class]` | `WritebackWidth_<class>` per ADR 0010 as amended by ADR 0057 | Per-class PhysRegFile write port count — the class's own writeback width, with no global cap (drives `rf_write` interface dimensioning, §1.5) |
| `VLEN` | — (ISA/config vector register width, LSQv2 Block §2) | Vector register width in **bits** — sizes `create_vec_load.data` (§1.2) and therefore `rf_write_data[VecReg]` (§1.5) **LSQv2 (§20 G-02(a)): `create_vec_load.data` keeps its `VLEN` width (shape preserved, data don't-care); the vector `rf_write_data` is fed by the MB's `vrf_partial_write` port, not by `create_vec_load.data`. LSQv1: as written.** |
| `VLoadPorts` | 1 (LSQv2 Block §2.3) | **Referenced: the vector sink's per-cycle bound.** ≤ `VLoadPorts` `create_vec_load` fire per cycle (MergeBuffer §3.2 #6's fire-port arbitration), each consuming one pending-WB slot and one `WritePorts[VecReg]` slot at N+1 — see §6.1 |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (referenced for Phase B→C timing) |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency (referenced for timing; WriteBack does not read, only writes) |
| `ISS_LAT` | 2 | Wakeup-signal-fire → consumer-operand-read latency (merged; supersedes `IQ_WAKE_SELECT_CYCLES` — ADR §20 G-58 (ISS_LAT merge)). `WAKE_LEAD = ISS_LAT + 1 = 3` (the `+1` is the NACK-guard cycle — ADR §20 G-61, amending §20 G-58). Scope: block_spec_cl only; block_spec_gem5 retains `IQ_WAKE_SELECT_CYCLES` untouched |

### 6.1 Validation Constraints

```
assert(PendingWBQueueDepth >= MaxWidth + MaxAsyncWritebacksPerCycle)
assert(InFlightTableDepth <= IssueWidth * maxLatency)
# Vector load completion sink (ADR 0043 §20 G-8): <= VLoadPorts create_vec_load/cycle
assert(VLoadPorts <= WritebackWidth_Vec)    # one Phase C slot per fired vector load uop (Q40)
assert(VLoadPorts <= WritePorts[VecReg])    # one dest_vec_reg write per fired uop (B-5)
# Per-class WritePorts (ADR 0010, as amended by ADR 0057 — no global cap)
assert(forall class: WritePorts[class] == WritebackWidth_<class>)
assert(forall class with NumPhysRegs[class] == 0: WritePorts[class] == 0)
# M7 fix: pinned_writes_remaining initialized to dest_count
assert(forall entry at allocate: entry.pinned_writes_remaining == entry.dest_count)
```

---

## 7. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| Phase C canonical ordering (`wakeDependents → setReg → rf_write → wb_rob_update`) | `@update_once` (combinational, ADR 0001) — all four sub-steps buffer to `pending_*` on the consumer side (PhysRegFile/Scoreboard/ROB/IQ) and commit at their respective `@update_ff` |
| In-flight table CAM (seqnum lookup) | `@update_once` (combinational search) |
| In-flight table state (allocate/mark/deallocate) | `@update_ff` (Layer 5 state commit) |
| Pending WB queue pointers (`wbCycle`/`wbNumInst`, read/write pointers) | `@update_ff` (Layer 5 state commit) |
| Pending WB queue head read + Phase C processing | `@update_once` (Layer 4, combinational) |
| `pinned_writes_remaining` (in-flight entry field, §2.1 — M7 fix) | `@update_ff` (state, decremented per dest at Phase C) |
| Callee inputs (`fu_complete`, `lsq_execute_resp` incl. its `create_vec_load` vector variant, `ro_inst_issued`, `ro_inst_executed`, `ic_squash`, `ic_drain_query`) | `CalleeIfcCL` methods — buffer into `pending_*` (Layer 1) with `=`; consumed by `@update_once` and cleared by `@update_ff` |
| Caller outputs (`rf_write_*`, `wb_sb_set_*`, `wb_rob_update_*`, `wb_wake_seqnum`, `wb_drain_done`, `wb_fault_detect`, `wb_fault_type`, `wb_csr_write_*`, `ic_sc_complete`, `ic_sc_fault`) | `CallerIfcCL` calls in `@update_once` (Layer 4) — combinational dispatch to PhysRegFile/Scoreboard/ROB/IQ/IEW Control/CSR File. (Mispredict is no longer a CallerIfcCL — R28+R29 2026-07-13: flows via G5 `cfg_wb_mispredict_handler` callable; see §1.9.) |
| SC failure 1-cycle `WritebackEvent` | `pending_*` entry scheduled in `@update_ff` (Layer 5), processed in `@update_once` of the next cycle — models `curTick() + 1` deferred completion |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` (no `CallerIfcCL`/`CalleeIfcCL` calls) |
| Squash handling | `@update_once` marks pending WB queue entries (combinational flag); `@update_ff` clears in-flight table entries (state commit) |
| Drain status query | `@update_once` (combinational read of queue/table emptiness) — `wb_drain_done` is a combinational output |

> WriteBack is a **datapath block** (sibling of ReadOperand, FUPool, LSQ; child of O3 Execution block). It makes no control decisions — squash/drain/retry control is IEW Control's responsibility. WriteBack only consumes control directives from IEW Control and reports datapath status back. Per ADR 0007, the SC flow is split: WriteBack datapath (route SC result) + IEW Control control (completion/fault coordination).
