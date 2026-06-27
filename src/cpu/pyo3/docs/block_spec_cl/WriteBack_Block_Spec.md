# WriteBack Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling spec (control plane container):** [IEW_Block_Spec.md](IEW_Block_Spec.md)
> **Nieces/nephews (children of IEW):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block — Phase C owner)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (writeback sections: `writebackInsts()`, `instToCommit()`, `wakeDependents()`); `src/cpu/o3/lsq_unit.cc` (SC `WritebackEvent`)

The WriteBack block is the **Phase C owner** of the O3 execution pipeline. It is a datapath sibling of ReadOperand (Phase A), FUPool (Phase B), and LSQ (Phase B2), and a child of the O3 Execution block. Per [ADR 0001](../changes/o3_execute/adr/0001-phase-c-regfile-write.md), it owns the canonical Phase C ordering `wakeDependents → setReg → rf_write → wb_rob_update`. Per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), it is the new home for in-flight instruction tracking (item 11), the pending WB queue (was IEW §2.3), and `pinnedWritesToComplete` (was IEW §2.4). Per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), it is the single consumer of FUPool completion (`fu_complete_*`) and the producer of `wb_wake_seqnum` to the IQ for `wakeDependents`. It also consumes LSQ `execute_resp` for async load/store writebacks and routes the store-conditional (SC) result datapath, coordinating with IEW Control for SC completion/fault control (ADR 0007 item 8 split).

WriteBack owns **Phase C only** — Phase A (operand read) is in ReadOperand, Phase B (compute) is in FUPool ([ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md)), Phase B2 (memory access) is in LSQ.

---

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
| `fu_complete_trap_detect` | 1 | Trap-detect bit (per ADR 0012). Set when the op is SYSTEM_PRIV (ECALL/MRET/SRET/WFI) or causes an exception detectable at `compute()` time. WriteBack forwards it to IEW Control via `wb_trap_detect` (§1.9); Commit executes the actual trap via `ExecContext`. 0 for all non-trapping ops |

> The `fu_complete_*` interface was previously routed FUPool→IQ (gem5 model). Per ADR 0009, it now routes FUPool→WriteBack, and WriteBack signals IQ via `wb_wake_seqnum` (§1.7). FUPool stores only `seqnum` (no `iq_idx`); WriteBack does the seqnum CAM on its small in-flight table.
>
> **Branch metadata side-channel (H2 fix, ADR 0009):** `fu_complete_branch_taken` / `fu_complete_branch_mispredict` / `fu_complete_branch_info` are side-channel info, not register destinations — they ride the `fu_complete` interface alongside `result_data[MaxDestRegs]` (ADR 0006 D6 covers register destinations only). For non-branch ops all three fields are 0. WriteBack forwards branch metadata to IEW Control (`wb_mispredict_*`, §1.9 — control-plane squash trigger, H1) and to the ROB (`wb_rob_update_branch_*`, §1.8 — record-keeping).
>
> **Trap detection (ADR 0012):** With all FU ops using pure `compute()` (no `ExecContext`/`DynInst` on `fu_operand`), SYSTEM_PRIV traps are detected by `compute()` returning a `trap_detect` bit. WriteBack forwards `trap_detect` to IEW Control (§1.9 `wb_trap_detect`); Commit executes the trap via `ExecContext` — traps are precise at Commit by definition. FUPool Phase B `compute()` does not produce faults for the pure-compute path (the `fault: NoFault` hardcoding in §3.1 is correct per ADR 0012).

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

> This interface was previously LSQ→IEW. Per ADR 0007, it now routes LSQ→WriteBack. The LSQ still owns violation detection (`lsq_store_violation` → IEW Control) and retry (`load_retry`/`load_block` → IQ) — those are control paths, not result datapaths, and are not consumed by WriteBack.

### 1.3 ReadOperand → WriteBack: `ro_inst_issued` (CalleeIfcCL, combinational)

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
| `rf_write_data[class][WritePorts[class]]` | Σ_c (WritePorts[class] × RegDataWidth) | Result data per (class, port) pair (from `fu_complete_result_data[]` or `lsq_execute_resp_result`) |

> **Per-class WritePorts (ADR 0010, decision B):** `WritePorts[class] = min(WritebackWidth, Σ IssueWidth_c for clusters writing to class)`. The `min(WritebackWidth, ...)` cap ensures no class exceeds the overall writeback bandwidth. Cluster → class mapping (from ADR 0010):
>
> | Class | Writing Clusters | WritePorts |
> |-------|-----------------|------------|
> | IntReg | Int, Branch, Mem | min(WBWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem) |
> | FloatReg | Float, Mem | min(WBWidth, IssueWidth_Float + IssueWidth_Mem) |
> | VecReg | Vector, Mem | min(WBWidth, IssueWidth_Vector + IssueWidth_Mem) |
> | CCReg | Int, Float | min(WBWidth, IssueWidth_Int + IssueWidth_Float) (0 for RISC-V) |
> | VecElem | Vector | min(WBWidth, IssueWidth_Vector) |
> | VecPred | Vector | min(WBWidth, IssueWidth_Vector) |
> | Mat | Vector | min(WBWidth, IssueWidth_Vector) |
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

### 1.7 WriteBack → IQ: `wb_wake_seqnum` (CallerIfcCL, combinational, writeback cycle)

Per ADR 0009: WriteBack signals IQ that an instruction completed (seqnum), and IQ uses it for `wakeDependents`. Replaces the gem5 model where FUPool→IQ directly.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_wake_seqnum_valid[WritebackWidth]` | WritebackWidth | Per-instruction wakeup valid. Asserted for EVERY completion (squashed or not) so the IQ can decrement `state_wbOutstanding` (decision C, IQ C3) — the IQ internally filters the wake for squashed producers via `isSquashedInIQ()` |
| `wb_wake_seqnum[WritebackWidth]` | SeqNumWidth | Seqnum of the completed producer instruction — IQ CAMs its dependency graph for the matching seqnum |
| `wb_wake_decr_wb_outstanding[WritebackWidth]` | WritebackWidth | Decrement `state_wbOutstanding` directive (decision C). Set to 1 when the completing op was multi-cycle (`op_latency > 1`, read from the in-flight table entry §2.1). The IQ decrements `state_wbOutstanding` whenever this bit is set, regardless of CAM validity or squash state — matches gem5's unconditional `--wbOutstanding` at `inst_queue.cc:830`. Without this bit, a squashed multi-cycle completion would leak the outstanding counter (CAM entry cleared by squash, so the IQ's `if not entry.valid: continue` path would skip the decrement) and permanently break drain detection |

> The IQ reuses its existing dependency-graph CAM (already needed for `wakeDependents` in gem5, `inst_queue.cc:1168`). WriteBack does NOT pass `iq_idx` — seqnum is the identifier (ADR 0009 R2-C3 resolution). The extra hop (FUPool→WriteBack→IQ) is invisible at cycle-level: WriteBack processes completion and signals IQ in the same `@update_once` phase.
>
> **wbOutstanding leak fix (decision C, IQ C3):** `wb_wake_decr_wb_outstanding` is required because the IQ's seqnum CAM stores only `{cluster_id, cluster_iq_idx}` — not `op_latency`. Once squash clears the CAM entry, the IQ cannot tell whether the completing op was multi-cycle. WriteBack knows `op_latency` from its in-flight table (populated at `ro_inst_issued`, §1.3) and sets the bit accordingly. This avoids a permanent `state_wbOutstanding` leak after any squashed multi-cycle op (which would break drain detection).

### 1.8 WriteBack → ROB: `wb_rob_update` (CallerIfcCL, combinational, writeback cycle)

Up to `WritebackWidth` completions per cycle. Writes completion status, results, faults, branch resolution directly into the ROB (replaces gem5's instruction-bundle-in-`iew_to_commit`). Was IEW §1.11.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[WritebackWidth]` | WritebackWidth | Per-instruction valid |
| `wb_rob_update_seqnum[WritebackWidth]` | SeqNumWidth | ROB entry to update |
| `wb_rob_update_dest_reg[WritebackWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[WritebackWidth][MaxDestRegs]` | RegDataWidth | Execution result data (from `fu_complete_result_data[]` or `lsq_execute_resp_result`) |
| `wb_rob_update_fault[WritebackWidth]` | FaultWidth | Fault (0 = none) |
| `wb_rob_update_set_completed[WritebackWidth]` | 1 | Mark execution-complete (ROB auto-sets `can_commit=1` per ROB spec §3.3 — no separate `set_can_commit` signal needed) |
| `wb_rob_update_branch_taken[WritebackWidth]` / `wb_rob_update_branch_mispredict[WritebackWidth]` | 1 / 1 | Branch resolution (for branch instructions) |
| `wb_rob_update_effective_addr[WritebackWidth]` | AddrWidth | Effective address for load/store |
| `wb_rob_update_size` | log2(WritebackWidth+1) | Number of valid updates (derivable) |

> CSR/misc register writes occur at commit time via the ThreadContext CSR file (PhysRegFile §2.3), not at writeback. WriteBack does not forward misc reg data — the `wb_rob_update_misc_reg_*` signals were removed (L12 fix). Miscellaneous register class in PhysRegFile §3.1 has no data SRAM (CSR file lives elsewhere).

### 1.9 IEW Control ↔ WriteBack: control coordination (CalleeIfcCL in / CallerIfcCL out)

Per ADR 0007, IEW Control owns the control plane (squash, drain, retry, SC control). WriteBack consumes IEW Control's squash/drain signals and reports drain/SC-status, branch-resolution, and trap-detect back. Per the round-3 SC direction fix (IEWControl C3), `ic_sc_complete` / `ic_sc_fault` are **WriteBack → IEW Control** outputs (events originate in WriteBack's LL/SC reservation check); the previous listing as inputs was reversed. The `ic_` prefix is a naming inconsistency retained to avoid churn.

**IEW Control → WriteBack (CalleeIfcCL inputs):**

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash_valid[MaxThreads]` | MaxThreads | Squash request — filter squashed entries from pending WB queue (§3.7), clear in-flight entries younger than `ic_squash_seqnum` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash boundary seqnum (clear entries with seqnum > this) |
| `ic_drain_query[MaxThreads]` | MaxThreads | Drain status query — IEW Control asks WriteBack whether it is drained (§3.8) |

**WriteBack → IEW Control (CallerIfcCL outputs):**

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_drain_done[MaxThreads]` | MaxThreads | Drain complete: pending WB queue empty, in-flight table empty, no pending completions, no scheduled `WritebackEvent`s (§3.8) |
| `wb_mispredict_valid[MaxThreads]` | MaxThreads | A branch resolution arrived this cycle with a mispredict. Asserted when Phase C processes a completing branch whose `branch_mispredict` bit is set (per ADR 0009 — WriteBack aggregates FUPool Phase B branch completions). One-cycle combinational pulse (H1 fix, IEWControl C2) |
| `wb_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicted branch info bundle: `{seqNum, tid, pc, branchType, predictedTarget, actualTarget}`. Valid when `wb_mispredict_valid`. Drives IEW Control's `ic_mispredict_inst` on `iew_to_commit` (IEWControl §1.1) for squash origination (H1 fix) |
| `wb_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid when `wb_mispredict_valid`). Drives IEW Control's `ic_branch_taken` (IEWControl §1.1) (H1 fix) |
| `wb_trap_detect[MaxThreads]` | MaxThreads | Trap-detect bit forwarded from FUPool's `fu_complete_trap_detect` (ADR 0012). Set when Phase C processes a completing SYSTEM_PRIV op (ECALL/MRET/SRET/WFI) or an op whose `compute()` returned a trap. IEW Control forwards it to Commit, which executes the trap via `ExecContext` — traps are precise at Commit |
| `ic_sc_complete` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC completion notification: `{valid, seqNum, succeeded}`. Asserted when Phase C processes a completing store-conditional whose LL/SC reservation check has been performed. `succeeded=1` if the store succeeded; `succeeded=0` if the reservation was lost (IEW Control initiates retry). Direction reversed per IEWControl C3 — events originate in WriteBack's LL/SC check |
| `ic_sc_fault` | 1 + SeqNumWidth + 1 | WriteBack → IEW Control. SC fault notification: `{valid, seqNum, fault}`. Asserted when an SC completes with a fault (e.g., memory access fault). IEW Control coordinates the fault path with Commit. Direction reversed per IEWControl C3 |

> The SC flow is split per ADR 0007 item 8: WriteBack handles the **datapath** (route SC result data to PhysRegFile/ROB + perform LL/SC reservation check), IEW Control handles the **control** (completion/fault coordination, retry decision). Per the IEWControl C3 resolution, `ic_sc_complete` / `ic_sc_fault` are **WB→IC outputs** (the LL/SC reservation check runs in WriteBack's Phase C, so WriteBack knows the SC result first). The previous `wb_sc_result[MaxThreads]` output was removed — its information is subsumed by `ic_sc_complete.succeeded`. See §3.5.
>
> **Mispredict routing (H1 fix, IEWControl C2, ADRs 0006/0007/0009):** gem5 detects mispredict in `IEW::executeInsts()` (`iew.cc:1296`) and writes the squash bundle directly to `toCommit` via `squashDueToBranch()` (`iew.cc:473–494`). The CL model re-routes this as **FUPool→WriteBack→IEW Control→Commit**: FUPool detects the mispredict at Phase B completion, WriteBack forwards the metadata at Phase C, IEW Control originates the squash (control plane). The extra hops are invisible at cycle-level — WriteBack processes completion and signals IEW Control in the same `@update_once` phase. The three signals (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) match IEWControl §1.5 expectations.
>
> **Trap routing (ADR 0012):** With all FU ops using pure `compute()`, SYSTEM_PRIV traps are detected by `compute()` returning `trap_detect`. WriteBack forwards `trap_detect` to IEW Control (`wb_trap_detect`); IEW Control forwards to Commit, which executes the trap via `ExecContext` (the only place `ExecContext` is used in the pipeline). Traps are precise at Commit by definition.

---

## 2. Internal Data Structures

### 2.1 In-Flight Tracking Table

Small CAM-indexed table tracking every instruction from issue to writeback completion. Per ADR 0007 item 11 (in-flight tracking placed in WriteBack) and ADR 0009 (CAM by seqnum).

| Property | Value |
|----------|-------|
| **Type** | Per-thread (or unified with thread tag) CAM-indexed table |
| **Depth** | `≤ IssueWidth × maxLatency` entries (e.g., 4×20 = 80 entries for a 4-issue machine with 20-cycle max latency) |
| **CAM key** | `seqnum` (per ADR 0009, seqnum is the identifier — no `iq_idx`) |
| **Entry fields** | `seqnum`, `dest_phys_reg[MaxDestRegs]`, `dest_count`, `thread`, `flags`, `issued`, `executed`, `pending_wb`, `isSquashed`, `pinned_writes_remaining`, `op_latency`, `trap_detect`, `branch_taken`, `branch_mispredict`, `branch_info` |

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
| `isSquashed` | 1 | Set by `ic_squash` (§3.7) — entry will be filtered/deallocated |
| `pinned_writes_remaining` | log2(MaxDestRegs+1) | Per-instruction counter for multi-dest writes (M7 fix — was `pinnedWritesToComplete[seqnum]` separate seqnum-indexed array in §2.3). Initialized to `dest_count` at `ro_inst_issued` (sourced from `ro_inst_issued_initial_pinned`, §1.3). Decremented per dest at Phase C; `wb_sb_set_req_valid` gated by `== 0`. Stored in the entry (no parallel CAM lookup needed — HW-friendlier) |
| `op_latency` | LatencyWidth | FU opLatency (from `ro_inst_issued_op_latency`, §1.3). Used at Phase C to set `wb_wake_decr_wb_outstanding` (§1.7, decision C) when `op_latency > 1` (multi-cycle op) |
| `trap_detect` | 1 | Trap-detect bit (from `fu_complete_trap_detect`, §1.1, ADR 0012). Forwarded to IEW Control via `wb_trap_detect` (§1.9) at Phase C. 0 for non-SYSTEM_PRIV ops |
| `branch_taken` | 1 | Actual branch direction (from `fu_complete_branch_taken`, §1.1, H2 fix). Forwarded to ROB (`wb_rob_update_branch_taken`) and IEW Control (`wb_branch_taken`, §1.9). 0 for non-branches |
| `branch_mispredict` | 1 | Mispredict flag (from `fu_complete_branch_mispredict`, §1.1, H2 fix). Drives `wb_mispredict_valid` (§1.9) and `wb_rob_update_branch_mispredict`. 0 for non-branches |
| `branch_info` | BranchInfoWidth | Branch resolution bundle `{actualTarget, branchType, predictedTarget}` (from `fu_complete_branch_info`, §1.1, H2 fix). Drives `wb_mispredict_inst` (§1.9). Don't-care for non-branches |

| Operation | Trigger | Action site |
|-----------|---------|-------------|
| **Allocate** | `ro_inst_issued` (§1.3) | `@update_ff`: write free slot, set `issued=1`, `executed=0`, `pending_wb=0`, `pinned_writes_remaining=ro_inst_issued_initial_pinned`, `op_latency=ro_inst_issued_op_latency`; branch/trap fields cleared (populated at `fu_complete`) |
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
| Storage | `PendingWBQueueDepth` entries, each holding `{seqnum, result_data[MaxDestRegs], dest_phys_reg[MaxDestRegs], dest_count, thread, flags, fault, branch_taken, branch_mispredict, branch_info (BranchInfoWidth), trap_detect, effective_addr, isSquashed, isExecuted}` |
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

    # 1. CAM in-flight table for matching seqnum
    entry = inflight_table.CAM(seqnum)
    if entry is None:
        # stale completion (squashed or already written back) — drop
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
                                                    # traps go via trap_detect, not fault
        branch_taken:      pending_fu_complete.branch_taken,       # NEW (H2) — from FUPool
        branch_mispredict: pending_fu_complete.branch_mispredict,  # NEW (H2) — from FUPool
        branch_info:       pending_fu_complete.branch_info,        # NEW (H2) — from FUPool
        trap_detect:       pending_fu_complete.trap_detect,        # NEW (ADR 0012) — SYSTEM_PRIV
        ...
    })
    # Also latch branch/trap metadata into the in-flight entry (for Phase C forwarding)
    entry.branch_taken      = pending_fu_complete.branch_taken
    entry.branch_mispredict = pending_fu_complete.branch_mispredict
    entry.branch_info       = pending_fu_complete.branch_info
    entry.trap_detect       = pending_fu_complete.trap_detect
    entry.pending_wb = 1

    # 3. Phase C follows (§3.2) — reads pending WB queue head
```

> The CAM is small (≤80 entries, §2.1) and combinational. Per ADR 0009, this is the single consumer of FUPool completion — FUPool has one output port.
>
> **Branch metadata + trap_detect population (H2 fix, ADR 0012):** `branch_taken` / `branch_mispredict` / `branch_info` are sourced from `pending_fu_complete` (populated by FUPool's Branch cluster at Phase B completion per §1.1). For non-branch ops all three are 0. `trap_detect` is sourced from `pending_fu_complete.trap_detect` (ADR 0012 — set by `compute()` for SYSTEM_PRIV ops). Both the pending WB queue entry AND the in-flight table entry are populated — the in-flight entry is the authoritative source for Phase C forwarding to IEW Control (§1.9 `wb_mispredict_*` / `wb_trap_detect`) and the ROB (§1.8 `wb_rob_update_branch_*`). `fault: NoFault` is correct for the FUPool path per ADR 0012 (pure `compute()` does not fault; traps are detected via `trap_detect`, not via a fault field).

### 3.2 Phase C Canonical Ordering (Combinational, @update_once)

For each instruction at the head of the pending WB queue (up to `WritebackWidth` per cycle), WriteBack processes the entry per the writeback filter (§3.3). Per the H3 fix, the queue pointer **always advances** — only `wakeDependents`/`setReg`/`rf_write` are gated by the filter; the entry is forwarded to the ROB in all cases except `isSquashed`. For instructions passing the full filter, WriteBack performs the canonical Phase C ordering per ADR 0001: `wakeDependents → setReg → rf_write → wb_rob_update`.

```
writebackInsts():
    for slot, inst in enumerate(pendingWBQueue_head[:WritebackWidth]):
        # --- H3 fix: always advance; gate only wake/setReg/rf_write ---
        if inst.isSquashed():
            # Squashed: assert wb_wake_seqnum_valid for wbOutstanding decrement
            # (decision C / IQ C3), suppress all other outputs, ADVANCE pointer
            wb_wake_seqnum_valid[slot]            = 1
            wb_wake_seqnum[slot]                  = inst.seqnum
            wb_wake_decr_wb_outstanding[slot]     = (inst.op_latency > 1)
            advance_pointer(slot)                  # IQ filters wake via isSquashedInIQ()
            continue

        if not inst.isExecuted():
            # Not yet complete (strictly-ordered load / deferred SC):
            # forward to ROB uncompleted, suppress wake/setReg/rf_write, ADVANCE
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 0          # NOT complete
            advance_pointer(slot)                          # younger entries proceed next
            continue

        if inst.fault != NoFault:
            # Faulting: forward fault to ROB, suppress wake/setReg/rf_write, ADVANCE
            wb_rob_update_valid[slot]         = 1
            wb_rob_update_seqnum[slot]        = inst.seqnum
            wb_rob_update_set_completed[slot] = 1
            wb_rob_update_fault[slot]         = inst.fault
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
        for d in 0..inst.dest_count-1:
            cls  = class_of(inst.dest_phys_reg[d])
            port = xbar_router.allocate(cls, slot)              # per-class write port
            rf_write_req_valid[cls][port] = 1
            rf_write_phys_reg[cls][port]  = inst.dest_phys_reg[d]
            rf_write_data[cls][port]      = inst.result_data[d].data    # arrayed (ADR 0006 D6)

        # 4. ROB update (not on critical path)
        wb_rob_update_valid[slot]             = 1
        wb_rob_update_seqnum[slot]            = inst.seqnum
        wb_rob_update_set_completed[slot]     = 1          # ROB auto-sets can_commit
        wb_rob_update_fault[slot]             = inst.fault
        wb_rob_update_branch_taken[slot]      = inst.branch_taken
        wb_rob_update_branch_mispredict[slot] = inst.branch_mispredict
        wb_rob_update_dest_reg[slot]          = inst.dest_phys_reg
        wb_rob_update_result[slot]            = inst.result_data

        # 5. Mispredict signaling to IEW Control (control-plane squash trigger — H1 fix)
        if inst.flags.is_branch and inst.branch_mispredict:
            wb_mispredict_valid[inst.thread] = 1
            wb_mispredict_inst[inst.thread]  = {seqNum:          inst.seqnum,
                                                tid:             inst.thread,
                                                pc:              inst.pc,
                                                branchType:      inst.branch_info.branch_type,
                                                predictedTarget: inst.branch_info.predicted_target,
                                                actualTarget:    inst.branch_info.actual_target}
            wb_branch_taken[inst.thread]     = inst.branch_taken

        # 6. Trap-detect forwarding to IEW Control (ADR 0012 — pure compute, trap at Commit)
        if inst.trap_detect:
            wb_trap_detect[inst.thread] = 1

        advance_pointer(slot)

    # @update_ff: advance pending WB queue read pointer by WritebackWidth
    # @update_ff: deallocate in-flight table entry for each completed inst
```

> The ordering is non-semantic in CL (all buffer to `pending_*` on the consumer side and commit at `@update_ff`), but the ordering is preserved for the wakeup-select critical path: `wakeDependents` and `setReg` must precede `scheduleReadyInsts` in the IQ (which follows in the same `@update_once` phase). See ADR 0001. Same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is via Scoreboard readiness-bypass, NOT PhysRegFile value-bypass.
>
> **H3 fix (always-advance writeback filter):** The previous spec retained `!isExecuted` entries at the queue head, stalling younger completions (head-of-line blocking). The corrected behavior matches gem5's `writebackInsts()` (`iew.cc:1387,1398,1405`): the loop ALWAYS advances (`inst_num++`), `ppToCommit->notify` is unconditional, and only `wakeDependents`/`setReg` are gated by `isExecuted && !isSquashed && !fault`. Younger completions are NOT blocked. Squashed entries still assert `wb_wake_seqnum_valid` so the IQ can decrement `wbOutstanding` (decision C / IQ C3).
>
> **M7 fix (per-dest decrement):** `pinned_writes_remaining` is decremented per dest inside the dest loop (matching gem5's per-physical-register `getNumPinnedWritesToComplete()` at `iew.cc:1412`), not once before the loop. The previous single-decrement never reached 0 for `dest_count ≥ 2`.
>
> **Per-class WritePorts (ADR 0010):** `rf_write` is per-class with a crossbar router (`xbar_router.allocate(cls, slot)`). Each instruction contributes at most 1 write per class (RISC-V structural constraint), so the per-class port budget is sufficient without overflow arbitration.
>
> **H1 fix (mispredict signaling):** Step 5 forwards branch-resolution metadata to IEW Control for squash origination. The three signals (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) match IEWControl §1.5 expectations. This re-routes gem5's direct IEW→Commit mispredict path as FUPool→WriteBack→IEW Control→Commit (per ADRs 0006/0007/0009).
>
> **ADR 0012 (trap_detect forwarding):** Step 6 forwards the trap-detect bit to IEW Control. Commit executes the actual trap via `ExecContext` — traps are precise at Commit.

### 3.3 Writeback Filter

For each instruction at the pending WB queue head, the writeback filter determines which Phase C outputs fire. Per the H3 fix, the queue pointer **always advances** for every entry (matching gem5 `iew.cc:1387,1398,1405`); only `wakeDependents`/`setReg`/`rf_write` are gated. Was IEW §3.5.

| Filter Condition | Effect | Rationale |
|------------------|--------|-----------|
| `inst.isSquashed()` | Phase C squashed: assert `wb_wake_seqnum_valid` + `wb_wake_decr_wb_outstanding` (if multi-cycle) for `wbOutstanding` decrement (decision C / IQ C3); suppress `rf_write`/`sb_set`/`wb_rob_update`. ADVANCE pointer. | Squashed after entering the WB queue (set by `ic_squash`, §3.7). Squashed instructions do NOT update Scoreboard, do NOT write PhysRegFile, do NOT update ROB. The `wb_wake_seqnum_valid` pulse is still sent so the IQ can decrement `wbOutstanding` (the IQ internally filters the wake via `isSquashedInIQ()`). |
| `!inst.isExecuted()` | Phase C partial: forward to ROB (`wb_rob_update_valid=1`, `wb_rob_update_set_completed=0`); suppress `rf_write`/`sb_set`/`wake`. ADVANCE queue pointer. | Not yet complete (strictly-ordered loads waiting for commit release; SC waiting for store writeback). The instruction is forwarded to the ROB uncompleted; commit will release it (strictly-ordered) or it will be re-executed via retry. The queue pointer advances so younger completions are NOT blocked. Matches gem5 `writebackInsts()` (`iew.cc:1387,1398,1405`) where the loop always advances, `ppToCommit->notify` is unconditional, and only `wakeDependents`/`setReg` are gated by `isExecuted()`. |
| `inst.fault != NoFault` | Phase C partial: `set_completed` + `fault` only; ADVANCE pointer. | Faulting instructions don't produce valid results — `rf_write`/`sb_set`/`wake` suppressed, but `wb_rob_update_set_completed` and `wb_rob_update_fault` are still asserted so Commit sees the fault. |
| (passes all filters) | Full Phase C: canonical ordering `wakeDependents → setReg → rf_write → wb_rob_update` + mispredict/trap forwarding (§3.2). ADVANCE pointer. | Normal writeback path. |

> Per IEW §3.6 note: "IEW does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility. Squashed instructions reaching writeback are filtered out and do not update the Scoreboard or wake dependents." This responsibility now belongs to WriteBack.
>
> **H3 fix:** The previous spec retained `!isExecuted` entries at the queue head ("Retains queue head — younger entries stall behind"), which is factually wrong versus gem5 and creates head-of-line blocking. The corrected behavior always advances the pointer, gating only `wakeDependents`/`setReg`/`rf_write` — simpler HW (no stall logic) and higher performance. See §4.3 for the timing table.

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
        trap_detect:       0,                       # memory ops don't trap via compute() (ADR 0012)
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
| Load (forwarded) | Combinational, `FORWARDING_LATENCY` after execute | Next cycle |
| Load (D-Cache hit) | Async, `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` after execute | Next cycle after resp |
| Load (D-Cache miss) | Async, variable | Next cycle after resp |
| Store (non-SC) | Combinational, same cycle as execute | Next cycle (or early-completion path per IEW §3.4) |
| AMO | Combinational at execute + async old-value resp | Next cycle after async resp |
| SC success | Combinational at store writeback | Next cycle |
| SC failure | 1-cycle deferred `WritebackEvent` | Next cycle after `WritebackEvent` fires |

> Authoritative timing is LSQ §4.1. The IEW summary previously omitted the `DTLB_HIT_CYCLES` component — WriteBack defers to LSQ §4.1 for memory result timing.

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

WriteBack consumes `ic_squash` from IEW Control (§1.9) and performs two squash actions. WriteBack does NOT originate squashes (that is IEW Control's responsibility) — it only consumes them.

| Action | Target | Effect |
|--------|--------|--------|
| **Filter pending WB queue** | Pending WB queue entries with `seqnum > ic_squash_seqnum` | Mark as squashed (set `isSquashed=1`); writeback filter (§3.3) drops them — no `rf_write`, no `sb_set`, no wake, no rob result write |
| **Clear in-flight table** | In-flight table entries with `seqnum > ic_squash_seqnum` | Invalidate entries (free slots) in `@update_ff` |

```
on_squash(tid, squash_seqnum):
    # @update_once: mark pending WB queue entries
    for entry in pending_wb_queue:
        if entry.thread == tid and entry.seqnum > squash_seqnum:
            entry.isSquashed = 1                    # writeback filter will drop

    # @update_ff: clear in-flight table entries
    for slot in inflight_table:
        if slot.thread == tid and slot.seqnum > squash_seqnum:
            slot.valid = 0                          # free slot
```

> WriteBack does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility via its squash recovery path. WriteBack only filters its own queue and clears its own in-flight table.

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
                              (if IQ_WAKE_SELECT_CYCLES = 1: woken dependents selectable same cycle)

Cycle N+D+L+2    (Schedule):  woken dependents eligible next cycle
```

> With `IQ_WAKE_SELECT_CYCLES = 1` (default), `wakeDependents` and `setReg` in cycle N+D+L+1 flip readiness bits combinationally; the IQ selector sees them in the same cycle. The extra hop FUPool→WriteBack→IQ (ADR 0009) is invisible: WriteBack signals IQ via `wb_wake_seqnum` in the same `@update_once` phase.

### 4.3 Writeback Filter Timing

| Filter condition | Effect on queue entry |
|------------------|----------------------|
| `isSquashed` | Phase C squashed: `wb_wake_seqnum_valid` + `wb_wake_decr_wb_outstanding` (if multi-cycle) asserted for `wbOutstanding` decrement; no `rf_write`/`sb_set`/`wb_rob_update`; pointer ADVANCES |
| `!isExecuted` | Phase C partial (forward to ROB uncompleted, no wake/setReg/rf_write); pointer ADVANCES |
| `fault != NoFault` | Phase C partial: `set_completed` + `fault` only; no `rf_write`/`sb_set`/`wake`; pointer ADVANCES |
| (passes all filters) | Full Phase C: canonical ordering + mispredict/trap forwarding; pointer ADVANCES |

> **H3 fix:** The `!isExecuted` partial path forwards the instruction to the ROB uncompleted (matching gem5's `ppToCommit->notify(inst)` at `iew.cc:1398`). The ROB marks the entry not-ready; commit handles the wait (strictly-ordered loads release via `replayMemInst` at `iew.cc:1506`, deferred SC completes via the 1-cycle `WritebackEvent`). Younger completions are NOT blocked — the queue pointer advances, mirroring gem5's always-advance `writebackInsts()` loop (`iew.cc:1387`). The previous spec's "Retained (pointer does NOT advance; re-evaluated next cycle)" was factually wrong versus gem5 and created head-of-line blocking.

### 4.4 Async Load Writeback Timing

```
Cycle N       (Issue):     IQ selects load → ReadOperand → ro_inst_issued
Cycle N+D     (Execute):   LSQ execute_load → D-Cache timing req sent
Cycle N+D+L   (D-cache):   recvTimingResp → LSQ execute_resp (is_async=1) → WriteBack
Cycle N+D+L+1 (WB push):   WriteBack pushes to pending WB queue, sets ro_inst_executed
Cycle N+D+L+2 (Phase C):   wakeDependents → setReg → rf_write → wb_rob_update
Cycle N+D+L+3 (Schedule):  woken dependents selectable (same cycle if IQ_WAKE_SELECT_CYCLES = 1)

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
| LSQ execute_resp | Async (loads) / Combinational (stores/AMO) | `lsq_execute_resp_*` |
| ReadOperand issued | Combinational (issue cycle) | `ro_inst_issued_*` |
| FUPool/LSQ executed | Combinational (completion cycle) | `ro_inst_executed_*` |
| Phase C outputs (`rf_write`, `wb_sb_set`, `wb_rob_update`, `wb_wake_seqnum`, `wb_mispredict_*`, `wb_trap_detect`, `ic_sc_*`) | Combinational (writeback cycle, `@update_once`) | All WriteBack→consumer outputs |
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
    │   + fu_complete_branch_taken/_mispredict/_info (H2) + fu_complete_trap_detect (ADR 0012)
    ▼
WriteBack (Phase C owner)
    │
    ├─ CAM in-flight table for seqnum (§2.1)
    ├─ Push result + branch/trap metadata into pending WB queue (§2.2)
    │
    │ (next @update_once, queue head)
    ▼
WriteBack.writebackInsts() — canonical Phase C ordering (ADR 0001):
    │
    ├─→ IQ.wakeDependents        (wb_wake_seqnum + wb_wake_decr_wb_outstanding)  [critical path — readiness-bypass]
    ├─→ Scoreboard.setReg        (wb_sb_set_*)            [critical path — readiness-bypass]
    ├─→ PhysRegFile.write        (rf_write_* per-class, ADR 0010)  [off critical path — registered write]
    ├─→ ROB.update               (wb_rob_update_*)        [off critical path — completion status]
    ├─→ IEW Control.mispredict   (wb_mispredict_*, H1)    [control-plane squash trigger — if branch mispredict]
    └─→ IEW Control.trap         (wb_trap_detect, ADR 0012) [trap forwarding — if SYSTEM_PRIV]
    │
    ▼
IQ.scheduleReadyInsts (woken dependents eligible next cycle, or same cycle if IQ_WAKE_SELECT_CYCLES = 1)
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
    │       └─ writeback filter (§3.3) drops them — no rf_write/sb_set/wake/rob_result
    │
    └─ Clear in-flight table entries (seqnum > squash_seqnum) — free slots (@update_ff)
            │
            └─ in-flight table deallocated; no stale completions accepted
```

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `WritebackWidth` | — (= `wbWidth`, ≤ `MaxWidth`) | Max instructions written back per cycle (Phase C throughput) |
| `MaxWidth` | compile-time | Max pipeline width; `WritebackWidth` must be ≤ `MaxWidth` |
| `MaxDestRegs` | compile-time | Max destination registers per instruction (drives arrayed result interface, ADR 0006 D6) |
| `MaxSrcRegs` | compile-time | Max source registers per instruction (not directly used by WriteBack, referenced for width consistency) |
| `PendingWBQueueDepth` | `WritebackWidth × 2` (recommended) | Bounded pending writeback queue depth; ≥ `MaxWidth + MaxAsyncWritebacksPerCycle` |
| `MaxAsyncWritebacksPerCycle` | 1 (or = D-cache response ports) | Max async load writebacks (`lsq_execute_resp` with `is_async=1`) per cycle |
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
| `WritePorts[class]` | `min(WritebackWidth, Σ IssueWidth_c)` per ADR 0010 | Per-class PhysRegFile write port count (drives `rf_write` interface dimensioning, §1.5) |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (referenced for Phase B→C timing) |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency (referenced for timing; WriteBack does not read, only writes) |
| `IQ_WAKE_SELECT_CYCLES` | 1 | Wakeup+select: 1 (combined) or 2 (pipelined) — affects same-cycle `wakeDependents` visibility |

### 6.1 Validation Constraints

```
assert(WritebackWidth <= MaxWidth)
assert(PendingWBQueueDepth >= MaxWidth + MaxAsyncWritebacksPerCycle)
assert(InFlightTableDepth <= IssueWidth * maxLatency)
# Per-class WritePorts (ADR 0010)
assert(forall class: WritePorts[class] == min(WritebackWidth, sum(IssueWidth_c for c in clusters_writing_to_class)))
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
| Callee inputs (`fu_complete`, `lsq_execute_resp`, `ro_inst_issued`, `ro_inst_executed`, `ic_squash`, `ic_drain_query`) | `CalleeIfcCL` methods — buffer into `pending_*` (Layer 1) with `=`; consumed by `@update_once` and cleared by `@update_ff` |
| Caller outputs (`rf_write_*`, `wb_sb_set_*`, `wb_rob_update_*`, `wb_wake_seqnum`, `wb_drain_done`, `wb_mispredict_*`, `wb_branch_taken`, `wb_trap_detect`, `ic_sc_complete`, `ic_sc_fault`) | `CallerIfcCL` calls in `@update_once` (Layer 4) — combinational dispatch to PhysRegFile/Scoreboard/ROB/IQ/IEW Control |
| SC failure 1-cycle `WritebackEvent` | `pending_*` entry scheduled in `@update_ff` (Layer 5), processed in `@update_once` of the next cycle — models `curTick() + 1` deferred completion |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` (no `CallerIfcCL`/`CalleeIfcCL` calls) |
| Squash handling | `@update_once` marks pending WB queue entries (combinational flag); `@update_ff` clears in-flight table entries (state commit) |
| Drain status query | `@update_once` (combinational read of queue/table emptiness) — `wb_drain_done` is a combinational output |

> WriteBack is a **datapath block** (sibling of ReadOperand, FUPool, LSQ; child of O3 Execution block). It makes no control decisions — squash/drain/retry control is IEW Control's responsibility. WriteBack only consumes control directives from IEW Control and reports datapath status back. Per ADR 0007, the SC flow is split: WriteBack datapath (route SC result) + IEW Control control (completion/fault coordination).
