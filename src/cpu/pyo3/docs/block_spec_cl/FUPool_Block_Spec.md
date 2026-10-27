# FUPool Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block)
> **Architectural ADRs:** [ADR 0002 — N+opLatency registered completion](../changes/o3_execute/adr/0002-fupool-registered-completion.md), [ADR 0006 — FUPool owns Phase B compute](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0008 — Separated IQ + FU clusters](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md), [ADR 0009 — FUPool completion routing via WriteBack](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), [ADR 0010 — Per-class WritePorts](../changes/o3_execute/adr/0010-per-class-writeports.md), [ADR 0012 — Pure compute() for all FU ops, trap at Commit](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **pyisa integration ADRs:** [pyisa ADR 0002 — Scope Boundary (compute() produces only source-operand-dependent values)](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), [pyisa ADR 0003 — FU Integration Mechanism (extract_results + decode metadata)](../changes/pyisa_Execute_Adaptation/adr/0003-pyisa-fu-integration-mechanism.md)
> **pyisa requirements:** [pyisa_Execute_Adaptation_Requirements.md](../changes/pyisa_Execute_Adaptation/pyisa_Execute_Adaptation_Requirements.md) (per-category phase functions + extract_results code examples)
> **gem5 reference:** `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`, `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`

The FUPool (Functional Unit Pool) is the **Phase B compute owner** of the O3 execution datapath. It is a datapath sibling of ReadOperand (Phase A), LSQ (Phase B2), and WriteBack (Phase C), and a child of the O3 Execution block — **not** a child of IEW (per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md)). Per [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), FUPool accepts operand data + the pyisa Instruction object reference from ReadOperand, calls **`inst.compute(operands)` directly** (pure `compute()` per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) — no `DynInst`/`ExecContext`/`monolithic` flag on the interface), then calls the per-category **`extract_results(result)`** function to populate the arrayed `fu_complete` Bits fields. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), FUPool's compute path now uses pyisa's pure `compute()` with the **squashed bypass optimization**: when the IQ issues an instruction with `squashed=true` (set at issue time by the IQ's lazy squash check), FUPool SKIPS `inst.compute(operands)` but still sends `fu_complete` to WriteBack (with `squashed=true`) for wakeup propagation, and still sends `fu_or_lsq_done_idx` to the IQ for instList entry release. FUPool produces **arrayed result data** `result_data[MaxDestRegs]` at `N+opLatency`. FUPool owns Phase B **only** — Phase A (operand read) is in ReadOperand, Phase C (writeback) is in WriteBack. FUPool has **no interface to the PhysRegFile**.

Per [ADR 0008](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md), the FUPool is restructured into **5 separated cluster FUPools** (Int, Float, Branch, Vector, Mem), each with its own dedicated FUs and its own pyisa dispatch table scoped to its op classes. The clusters are independent — there is no capability matrix and no `claimed[]` mask (cross-cluster same-cycle same-op-class contention cannot occur). Per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), FUPool has a **single completion output port** that routes to WriteBack (not directly to the IQ): `fu_complete_valid + fu_complete_seqnum + fu_complete_result_data[MaxDestRegs]`. WriteBack CAMs its in-flight table, writes to PhysRegFile, and signals the IQ via `wb_wake_seqnum`. FUPool stores **only `seqnum`** (already needed for squash matching) — no `iq_idx`.

The FUPool provides these operations:

- **`getUnit(cluster, opClass, seqNum)`** — Allocate a free FU within the requested cluster that supports `opClass`. Returns the FU index plus per-FU latency/pipelined metadata, or `NoCapableFU`/`NoFreeFU`. Called by the IQ at issue time.
- **`freeFU(cluster, fu_idx)`** — Schedule an FU for release at end-of-cycle (used for pipelined FUs and 1-cycle ops at issue time; non-pipelined FU frees are self-managed by FUPool on completion, round-1 C3).
- **Phase B compute** — On `fu_operand` handoff from ReadOperand, FUPool latches the request into the allocated FU's datapath, calls **`inst.compute(operands)` directly** (the method is on the pyisa Instruction object — no `opClass → compute_func` registry, per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md); pure `compute()` per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) — no `DynInst`/`ExecContext`/`monolithic` flag on the interface), then calls the per-category **`extract_results(result)`** function (§2.4) to populate the arrayed `fu_complete` Bits fields, and tracks the op to completion. The `Result` dataclass carries `result_data[MaxDestRegs]` plus `fault_detect`/`fault_type` (operand-dependent faults) and branch-metadata bits emitted on `fu_complete` (§1.2). **Squashed bypass:** when the IQ issues with `squashed=true` (set at issue time by the IQ's lazy squash check, [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)), FUPool SKIPS `inst.compute(operands)` — no actual computation — but still sends `fu_complete` to WriteBack with `squashed=true` (so WriteBack skips PhysRegFile write but still calls `wakeDependents`), and still sends `fu_or_lsq_done_idx` to the IQ for instList entry release (§1.9).
- **`op_class` read from Instruction object** — `op_class` is read directly from the pyisa Instruction object by FUPool for FU cluster selection and latency tracking (already on the object, NOT a separate Bits wire on the interface — per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)). The `fu_op_class` Bits wire on `fu_operand` (§1.1) is retained only as a convenience mirror for cluster tagging.
- **Completion signaling** — Assert `fu_complete_valid` with the owning instruction's `seqnum` + arrayed `result_data[MaxDestRegs]` when the per-FU down-counter (non-pipelined) or shift-register pipeline (pipelined) reaches completion.
- **`squash_match(seqNum)`** — Combinational predicate (round-2 C2): returns True for an FU whose in-flight `completionSeqNum` is younger than `seqNum`. Used for eager-free on full-pipeline-flush.
- **`squash(seqNum)`** — Eager-free all in-flight FUs whose owning instruction is younger than `seqNum` (full-pipeline-flush only; see §3.6 and §5.2).

The FUPool is **thread-agnostic** — thread arbitration is implicit in the per-cluster IQ's age-based scheduling and the cross-queue age arbiter (see [IQ_Block_Spec.md](IQ_Block_Spec.md)). The `opClass` used to index the dispatch table comes from pyisa decode (top-level spec §2.1, §3.2).

### 1.1 CL Modeling Conventions

| Convention | Application to FUPool |
|-----------|----------------------|
| `CalleeIfcCL` (method-based, called by IQ/ReadOperand/IEW Control) | `getUnit`, `freeFU`, `squash` (from IQ/IEW Control); `fu_operand` handoff from ReadOperand |
| `CallerIfcCL` (method-based, FUPool calls consumers) | `fu_complete` + `ro_inst_executed` to WriteBack — FUPool is the caller; `fu_or_lsq_done_idx` to IQ (NEW, pyisa ADR 0002) — FUPool is the caller |
| `@update_once` (combinational interface body) | `getUnit` reads `unitBusy`/round-robin state and returns fu_idx + metadata; `fu_operand` latches the compute request + calls `inst.compute(operands)` directly (pyisa ADR 0002 — no dispatch table) + calls `extract_results(result)` combinationally (ADR 0012); `freeFU`/`squash` capture requests into `pending_*` buffers; `squash_match` is a pure combinational read of registered `completionSeqNum`/`completionActive` |
| `@update_ff` (clock-edge state commit; runs BEFORE `@update_once`; no interface calls) | Commits pending allocations/frees/squashes; loads down-counter (non-pipelined) / shifts pipeline (pipelined); decrements completion counters; self-clears `unitBusy` on completion; clears `completionActive` |
| Same-cycle vs next-cycle | `getUnit` returns a result **same cycle** (combinational read of registered state); the allocation **commits at the next clock edge** (`unitBusy` set, counter/seqnum loaded, round-robin pointer advanced), visible to subsequent `getUnit` calls in the **next** cycle. `fu_operand` latches the compute request same cycle; the down-counter load / shift-register shift commits at the next edge |
| Combinational outputs | `fu_complete_*` and `ro_inst_executed_*` are derived combinationally from the registered `completionCounter`/`completionActive`/`completionSeqNum` (non-pipelined zero-detect) or the shift-register tail valid (pipelined) |

> **Critical ordering rule:** `@update_ff` runs BEFORE `@update_once` in a cycle. Therefore a down-counter that reaches zero via `@update_ff` decrement produces `fu_complete_valid` in the SAME cycle the registered value is read as zero by `@update_once`/combinational logic.

> **`@update_ff` assignment semantics:** All `←` assignments in `@update_ff` use PyMTL3 non-blocking assignment (`@=`). All reads within `@update_ff` return the value at the start of the cycle (before any `@update_ff` writes). When multiple statements within the same `@update_ff` write the same register, the write that is **last in evaluation order** (per the §4.6 step ordering: 0 → 1 → 2 → 3) takes effect for the next state. The `←` symbol is used throughout §3 pseudocode as a notational shorthand for `@=`; it is NOT Python blocking `=`.

---

## 1. Interfaces and Signals

FUPool is a **datapath block** with callee inputs (allocation/free/squash/compute-request from IQ, ReadOperand, IEW Control) and a single caller output port (completion to WriteBack). Following the CL 5-layer pattern: `CalleeIfcCL` input methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) performs combinational allocation reads, pyisa dispatch, and completion output; `@update_ff` (Layer 5) commits state. `@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`.

> **Per-cluster replication:** All interfaces in §1.4–§1.6 are replicated per cluster `c ∈ {Int, Float, Branch, Vector, Mem}` (5 clusters, see §2.1/§6). The `fu_operand` (§1.1) and `fu_complete` (§1.2) interfaces carry an implicit cluster tag derived from `fu_op_class` (each opClass belongs to exactly one cluster). The `[IssueWidth]` replication notes (round-1) now apply **per-cluster**: each cluster's allocation/free ports are sized to that cluster's share of `IssueWidth`.

### 1.1 ReadOperand → FUPool: `fu_operand` (Phase B compute request, combinational Execute cycle)

ReadOperand is the **producer** of operand data + metadata for Phase B compute; FUPool is the **consumer** (per [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md)). One set of signals per Execute-slot; only slots that pass the ReadOperand Phase A gate (not squashed, not pre-exec-faulted, not predicate-false — see [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md) §3.2–§3.4) assert `fu_operand_valid`. The cluster is determined by `fu_op_class` (opClass → cluster mapping, §6).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_operand_valid[MaxWidth]` | MaxWidth | RO → FUPool | Per-slot Phase B handoff valid (Execute cycle). Asserted for non-memory, non-faulted, predicate-true phased-compatible instructions |
| `fu_operand_data[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs × DataWidth | RO → FUPool | Packaged source operand values (arrayed per `MaxSrcRegs`). FUPool indexes by the op's actual source count |
| `fu_op_class[MaxWidth]` | OpClassWidth | RO → FUPool | Instruction opClass — convenience mirror of `inst.op_class` (read directly from the pyisa Instruction object per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)); used for cluster tagging (§6). NOT used to index a dispatch table (FUPool calls `inst.compute(operands)` directly — §2.4, §3.2) |
| `fu_inst_seqnum[MaxWidth]` | SeqNumWidth | RO → FUPool | Instruction seqNum — FUPool stores it in `completionSeqNum[fu]` for completion routing to WriteBack (ADR 0009) and squash matching |
| `fu_dest_count[MaxWidth]` | log2(MaxDestRegs+1) | RO → FUPool | Number of valid destination registers — sizes the arrayed result interface (`fu_complete_result_data[MaxDestRegs]`, ADR 0006 D6) |
| `fu_fu_idx[MaxWidth]` | FUIdxWidth | RO → FUPool | FU index (carried through from `iq_issue_fu_idx`) — identifies the allocated FU for the compute dispatch; correlates the issue-time `getUnit` allocation with the Execute-time compute request |
| `fu_operand_squashed[MaxWidth]` | MaxWidth | RO → FUPool | **Squashed-bypass flag** (pyisa ADR 0002). Set at issue time by the IQ's lazy squash check (`inst.seqNum > squash_boundary[inst.tid]`). When `=1`, FUPool SKIPS `inst.compute(operands)` (no actual computation) but still sends `fu_complete` to WriteBack with `fu_complete_squashed=1` (so WriteBack skips PhysRegFile write but still calls `wakeDependents`), and still sends `fu_or_lsq_done_idx` to the IQ for instList entry release (§1.9, §3.2) |
| `fu_operand_inst_list_idx[MaxWidth]` | InstListIdxWidth | RO → FUPool | **instList entry index** (pyisa ADR 0002). Carried from the IQ's `issue_req` bundle through the `iq_to_exec` register. FUPool latches it in `completionInstListIdx[fu]` and emits it on `fu_or_lsq_done_idx` at completion (§1.9) — used by the IQ to release the instList entry (drop the Instruction object reference → Python GC frees it). NOT a seqnum; this is for instList lifecycle management, NOT for wakeDependents (that's via WriteBack → IQ `wb_wake_seqnum`) |

> The handoff is combinational in the Execute cycle. FUPool latches the request into the FU's datapath, calls `inst.compute(operands)` directly (pure `compute()`, ADR 0012 — no `opClass → compute_func` registry, pyisa ADR 0002), then calls the per-category `extract_results(result)` function to populate the arrayed `fu_complete` Bits fields (§2.4), and produces `fu_complete_result_data[MaxDestRegs]` at `N+opLatency` where N is the **compute-latch cycle** (ADR 0002, see §4.3). ReadOperand does **not** wait for FUPool completion — completion routes FUPool→WriteBack (ADR 0009), bypassing ReadOperand. The `fu_operand` interface carries `{fu_operand_valid, fu_operand_data[MaxSrcRegs], fu_op_class, fu_inst_seqnum, fu_dest_count, fu_fu_idx, fu_operand_squashed, fu_operand_inst_list_idx}` — no `DynInst`, no `ExecContext`, no `monolithic` flag (ADR 0012).

### 1.2 FUPool → WriteBack: `fu_complete` (Single completion output port, CallerIfcCL)

> **Update (ADR o3_execute 0028 + 0033 §10, 2026-07-23):** The "WriteBack ... signals the IQ via `wb_wake_seqnum` for `wakeDependents`" statement below is **superseded twice**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), `wb_wake_seqnum` is replaced by `wb_wake_destreg((dest_reg_flat_indices, decr_wb_outstanding))`. Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), the wakeup is **further** superseded: FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` directly to the IQ parent at cycle N (deallocate producing entry + counter-based wakeup broadcast via `consumer_mask`), and FU/LSQ fires `sb_setReg(dest_phys_reg)` directly to the Scoreboard at N. WriteBack's role narrows to `rf_write` (PhysRegFile value) at N+1. **CRITICAL (ADR 0033 §10): only `sb_setReg` moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** See WriteBack_Block_Spec.md §1.7 for the full supersession notice. The `fu_complete` interface contract itself (FUPool → WriteBack) is unchanged; only the downstream wakeup path from WriteBack to IQ is superseded. The description below is retained as the pre-0028/0033 model.

**The single completion output port from FUPool** (per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md)). This output goes to **WriteBack (NOT directly to the IQ)**. WriteBack CAMs its in-flight table for the matching `seqnum`, writes the result to PhysRegFile, updates the Scoreboard/ROB, then signals the IQ via `wb_wake_seqnum` for `wakeDependents` (see [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.1, §1.7). FUPool stores ONLY `seqnum` (no `iq_idx`).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_complete_valid` | 1 | FUPool → WriteBack | FU operation completed (down-counter reached 0 this cycle for non-pipelined; shift-register tail valid for pipelined; compute-latch cycle for 1-cycle). Also asserted for **squashed-bypass** completions (pyisa ADR 0002) — see `fu_complete_squashed` |
| `fu_complete_seqnum` | SeqNumWidth | FUPool → WriteBack | SeqNum of completing instruction (sourced from `completionSeqNum[fu]`) — CAM key into WriteBack's in-flight table |
| `fu_complete_squashed[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Squashed-bypass flag** (pyisa ADR 0002). Asserted when the completing instruction was issued with `squashed=true` and bypassed `inst.compute(operands)` (no actual computation). When `=1`: WriteBack SKIPS the PhysRegFile write and Scoreboard/ROB update, but STILL calls `wakeDependents` (propagate wakeup to dependents, who may also be squashed and bypassed). This is the squashed-bypass optimization — squashed instructions bypass compute but still complete the pipeline for wakeup propagation. Result data fields are don't-care when `fu_complete_squashed=1` |
| `fu_complete_result_data[MaxDestRegs]` | MaxDestRegs × RegDataWidth | FUPool → WriteBack | **Arrayed result data** (ADR 0006 D6), one entry per destination register. Each entry carries `{valid, data}` — for single-dest instructions only `result_data[0]` is valid; for multi-dest (AMO, branch-with-link) multiple entries are valid. Resolves the multi-dest `rf_write` issue. pyisa `compute()` returns a `Result` dataclass; the per-category `extract_results(result)` function (§2.4) maps `Result.result_data` to this arrayed form with per-dest valid bits. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_dest_count` | log2(MaxDestRegs+1) | FUPool → WriteBack | Number of valid result entries (derivable from `popcount(result_data[].valid)`); sourced from the latched `fu_dest_count`. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_eff_addr[WritebackWidth]` | WritebackWidth × VAddrWidth | FUPool → WriteBack | **Effective address** (pyisa ADR 0002/0003). Computed by the Mem cluster's `AddressCalcFU` `compute()` for MemRead/MemWrite/AMO ops; extracted from `Result.eff_addr` by `extract_results(result)`. WriteBack forwards it to the LSQ for the Phase B2 memory access. Zero/unused for non-Mem clusters. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_fault_detect[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Operand-dependent fault-detect bit** (pyisa ADR 0002, replaces ADR 0012 `trap_detect`). Set by `compute()` when an operand-dependent fault occurs (misaligned EA, divide-by-zero, illegal SRET from U-mode). Sourced from `Result.fault_detect` via `extract_results(result)`. Distinct from unconditional traps: trap TYPE comes from `op_class` (read by Commit from the Instruction object — NOT a Bits wire on `fu_complete`). WriteBack forwards `fault_detect` → IEWControl → Commit. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_fault_type[WritebackWidth]` | WritebackWidth × FaultTypeWidth | FUPool → WriteBack | **Operand-dependent fault type** (pyisa ADR 0002/0003). Enum encoding the fault category (misaligned, div-by-zero, etc.). Sourced from `Result.fault_type` via `extract_results(result)`. Valid only when `fu_complete_fault_detect=1`. WriteBack forwards to IEWControl → Commit. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_branch_taken[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Actual branch direction** (ADR 0012 + WriteBack H2). Produced by the Branch cluster's `compute()` by comparing the actual outcome against the prediction. Valid only when the completing op is a branch/jump (zero for non-branch clusters). WriteBack forwards it to IEWControl for squash origination. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_branch_mispredict[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Mispredict detection bit** (ADR 0012 + WriteBack H2). Asserted by the Branch cluster when the actual branch direction or target differs from the prediction. WriteBack forwards it to IEWControl, which originates the squash. Don't-care when `fu_complete_squashed=1` |
| `fu_complete_actual_target[WritebackWidth]` | WritebackWidth × PCWidth | FUPool → WriteBack | **Actual branch target / new NPC** (ADR 0012 + WriteBack H2). The resolved target PC of the branch/jump (= `Result.new_npc`), produced by the Branch cluster's `compute()` and extracted by `extract_results(result)`. Valid only for branch/jump ops. WriteBack forwards it to IEWControl for redirect. Don't-care when `fu_complete_squashed=1` |

> **1-cycle ops (`opLatency == 1`):** With Phase B compute ownership (ADR 0006), 1-cycle ops now DO assert `fu_complete_valid` at the compute-latch (Execute) cycle, because the result data is produced by FUPool and must route to WriteBack. This supersedes the round-1 note that 1-cycle ops do not fire `fu_complete` (that was valid only when the IQ handled 1-cycle ops directly). The FU is freed via `freeFU`/self-clear at end-of-cycle.

> **Multi-completion:** When multiple FUs complete in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)` slots wide per cluster; overflow completions are buffered internally and serialized across subsequent cycles. A single-completion-serialization fallback (1 slot, drain over `NumFUs` cycles worst-case) is acceptable for `IssueWidth == 1`.

> **No `fu_complete_fu_idx` / `fu_complete_free_fu` to IQ:** The round-1 `fu_complete_fu_idx` and `fu_complete_free_fu` outputs to the IQ are **removed** — completion no longer routes to the IQ, and FU-free is FUPool-internal (`unitBusy` self-clear, round-1 C3). WriteBack does not need `fu_idx`.

> **Completion metadata (fault + branch, pyisa ADR 0002 refines ADR 0012):** The `fu_complete_fault_detect`, `fu_complete_fault_type`, `fu_complete_eff_addr`, `fu_complete_branch_taken`, `fu_complete_branch_mispredict`, and `fu_complete_actual_target` fields are arrayed `[WritebackWidth]` (one entry per completion-slot on the FUPool→WriteBack bus, consistent with the multi-completion bus width — §1.2 multi-completion note). Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the prior ADR 0012 `fu_complete_trap_detect` is **REMOVED** and replaced by `fu_complete_fault_detect` + `fu_complete_fault_type` (operand-dependent faults detected by `compute()`: misaligned EA, divide-by-zero, illegal SRET). Unconditional traps (ECALL/MRET/SRET/WFI) are NOT detected by `compute()` — the trap TYPE comes from `op_class` (read by Commit directly from the Instruction object, NOT a Bits wire on `fu_complete`). The fault-detect bit is produced by every cluster's `compute()` (asserted only when an operand-dependent fault occurs); the branch metadata is produced only by the Branch cluster (zero for other clusters); `eff_addr` is produced only by the Mem cluster (zero for other clusters). All metadata fields are populated by the per-category `extract_results(result)` function (§2.4) and latched into per-FU completion state at compute-latch commit (§2.5), then emitted on `fu_complete` alongside `result_data` (§3.4). WriteBack forwards `fault_detect`/`fault_type` → IEWControl → Commit (operand-dependent fault handling) and branch metadata → IEWControl (mispredict squash, WriteBack H2). `ExecContext`/`DynInst` are **never** passed into FUPool (ADR 0012).

### 1.3 FUPool → WriteBack: `ro_inst_executed` (CallerIfcCL, combinational completion cycle)

> **Update (ADR o3_execute 0025, 2026-07-23):** This entire interface is **eliminated**. Per [ADR 0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (Accepted), the WriteBack in-flight tracking CAM (§2.1 of WriteBack_Block_Spec.md) is eliminated; `ro_inst_executed` is eliminated as a separate signal — its purpose (mark executed for writeback filter) is implicit in completion arrival. A completion IS the executed signal. The interface description below is retained as the pre-0025 model.

Per [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.4, FUPool asserts `ro_inst_executed` at `fu_complete` time (Phase B done = executed). Used by WriteBack's writeback filter.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ro_inst_executed_valid` | 1 | FUPool → WriteBack | Executed flag set valid (coincides with `fu_complete_valid`) |
| `ro_inst_executed_seqnum` | SeqNumWidth | FUPool → WriteBack | Seqnum of the executed (Phase-B-complete) instruction |

> For non-memory instructions, FUPool asserts `ro_inst_executed` at `fu_complete` time. Memory instructions assert it from the LSQ (not FUPool).

### 1.4 IQ → FUPool: Allocation Request — `fu_alloc_req` (CalleeIfcCL: `getUnit`, per-cluster)

The IQ calls `getUnit(cluster, opClass, seqNum)` at instruction select time. The method is combinational (`@update_once`): it reads registered state and returns the result same cycle. The persistent effects (busy-bit set, seqnum store, round-robin pointer advance) are captured into `pending_alloc_*` and committed by `@update_ff` at the next edge. The `cluster` is implied by `opClass` (each opClass maps to exactly one cluster, §6).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_alloc_req_valid` | 1 | IQ → FUPool | Allocation request valid |
| `fu_alloc_op_class` | OpClassWidth | IQ → FUPool | Operation class (ISA `OpClass` enum, indexes the cluster's dispatch table and round-robin queue) |
| `fu_alloc_inst_seqnum` | SeqNumWidth | IQ → FUPool | SeqNum of the requesting instruction; stored in `completionSeqNum[fu]` at commit for completion routing to WriteBack (ADR 0009) and squash matching |

> **Multi-issue (`IssueWidth > 1`, per-cluster):** Each cluster's allocation interface is logically replicated per issue slot. Same-op-class allocations within a cluster in the same cycle are NOT serialized through `@update_ff`. Instead, `getUnit`'s `@update_once` uses a per-cluster **free-list bitmap + priority encoder** (§3.1, the round-1 §4.1 HW optimization, now the **default** mechanism since `claimed[]` is removed per ADR 0008). Each `getUnit` call computes `freeMask[opClass] = supported[opClass][fu] & ~unitBusy[fu]` and a priority encoder selects the lowest free FU; the encoder for issue slot `i+1` masks out slot `i`'s selected FU, so a later slot in the same cycle selects a distinct FU. The IQ MUST call `getUnit` in issue-slot order so the per-slot masking accumulates correctly.

### 1.5 FUPool → IQ: Allocation Response (return value of `getUnit`)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_alloc_resp_valid` | 1 | FUPool → IQ | Response valid (same cycle as request) |
| `fu_alloc_fu_idx` | FUIdxWidth | FUPool → IQ | Allocated FU index (valid when `!fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | FUPool → IQ | `NoCapableFU`: no FU in this cluster supports this op class |
| `fu_alloc_busy` | 1 | FUPool → IQ | `NoFreeFU`: capable FU(s) exist but all are busy |
| `fu_op_latency` | LatencyWidth | FUPool → IQ | Cluster-level `maxOpLatencies[opClass]` (conservative upper bound for IQ scheduling) |
| `fu_actual_latency` | LatencyWidth | FUPool → IQ | Per-FU `fuDesc[fu_idx][opClass].opLatency` (actual latency used by the internal completion counter/shift-register; ≤ `fu_op_latency`) |
| `fu_alloc_fu_pipelined` | 1 | FUPool → IQ | Per-FU pipelined flag; IQ uses it to decide whether to call `freeFU` at issue (pipelined/1-cycle) or rely on FUPool self-clear at completion (non-pipelined) |

**Response encoding (mutually exclusive):**

| `fu_alloc_resp_valid` | `fu_alloc_no_capable` | `fu_alloc_busy` | Meaning |
|:---:|:---:|:---:|--------|
| 1 | 1 | 0 | No capable FU in cluster |
| 1 | 0 | 1 | All capable FUs busy |
| 1 | 0 | 0 | Allocation successful (`fu_alloc_fu_idx` and latency/pipelined fields valid) |
| 0 | — | — | No request this cycle |

> `fu_op_latency`, `fu_actual_latency`, `fu_alloc_fu_pipelined` are don't-care when `fu_alloc_no_capable` or `fu_alloc_busy` is asserted. `fu_op_latency` is an upper bound only; the authoritative completion signal is `fu_complete_valid` (§1.2, §4.3) — the IQ MUST treat `fu_complete_valid` (routed via WriteBack) as authoritative and MUST NOT count cycles using `fu_op_latency`.

> **`NoNeedFU`:** Not generated by the FUPool. The IQ detects `opClass == No_OpClass` (NOPs, fences, non-speculative system instructions) BEFORE calling `getUnit` and skips allocation entirely.

### 1.6 IQ → FUPool: Free Request — `fu_free_req` (CalleeIfcCL: `freeFU`, per-cluster)

Used by the IQ for pipelined FUs and 1-cycle ops (freed at issue time, same cycle as allocation). Non-pipelined FU frees are self-managed by FUPool on completion (round-1 C3: FUPool owns the busy bit and self-clears `unitBusy` at completion) — the IQ must NOT call `freeFU` for those.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_free_req_valid` | 1 | IQ → FUPool | Request FU release; deferred to end-of-cycle |
| `fu_free_fu_idx` | FUIdxWidth | IQ → FUPool | FU index to free (must have `unitBusy[fu_idx]==1`) |

> **Same-cycle visibility:** An FU freed via `freeFU` in cycle N remains visible as **busy** to `getUnit` for the rest of cycle N. The `unitBusy` clear commits in `@update_ff` at the edge N→N+1, so the FU is available for re-allocation in cycle N+1.

### 1.7 IEW Control → FUPool: `ic_squash` (Squash, registered control plane)

> **Update (pyisa ADR 0002, 2026-07-23):** The eager-free mechanism described below is **superseded by the lazy squash model** as the primary squash path. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (Accepted), the IQ stores `squash_boundary[tid]` and marks instructions squashed at issue time via the `fu_operand_squashed` flag (§1.1); squashed instructions bypass `compute()` but still send `fu_complete` with `fu_complete_squashed=1` (the FU-bypass path, §3.2). The `ic_squash` eager-free path (§3.6) is retained as a **secondary** full-pipeline-flush mechanism for in-flight FUs whose `completionSeqNum > ic_squash_seqnum` — it clears the down-counter / shift-register pipeline state for those FUs. The lazy squash model (issue-time check) is the primary mechanism; the eager-free path is a resource-reclamation optimization for already-latched in-flight ops. The interface description below is retained as the pre-0002 model.

Per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), IEW Control owns the control plane and broadcasts `ic_squash` to all sub-blocks. FUPool consumes `ic_squash` to eager-free in-flight FUs (§3.6). This **replaces** the round-1 IQ→FUPool `fu_squash` interface (squash origination is now IEW Control's responsibility, consistent with ReadOperand/WriteBack).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ic_squash_valid[MaxThreads]` | MaxThreads | IC → FUPool | Full-pipeline-flush squash (per thread); eager-free all in-flight FUs younger than `ic_squash_seqnum` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | IC → FUPool | Squash all FUs with `completionSeqNum[fu] > ic_squash_seqnum` |
| `ic_drain[MaxThreads]` | MaxThreads | IC → FUPool | Drain request — FUPool stops accepting new `fu_operand`/`getUnit` until released |

> **SMT limitation (top-level spec §5.8):** Because sequence numbers are globally unique across threads, `ic_squash_valid` is safe ONLY for full pipeline flushes. For per-thread squashes in SMT, IEW Control must NOT assert `ic_squash_valid` to FUPool; instead it lets completion counters fire and WriteBack filters completions for squashed instructions. An optional `fu_squash_tid` + per-FU `completionTid[fu]` extension enables per-thread eager-free (cost: `ThreadIdWidth` bits per FU).

### 1.8 FUPool → IEW Control: `fu_drained` (Drain status output, CallerIfcCL/combinational, OPTIONAL)

Drain status output to IEW Control's drain coordinator. This is the **output-side counterpart** of the `ic_drain` input (§1.7) and matches gem5's `FUPool::isDrained()` (`fu_pool.hh:202-203`). gem5's `takeOverFrom()` (`fu_pool.hh:206`) is an empty no-op and is intentionally omitted (no state to transfer between switchout partners — all FU state resets to the §8.1 values). This output is **optional/minor** per the round-3 review response (IEW Control may alternatively compute "FUPool drained" itself by reading `unitBusy`/`completionActive`/`pipelinedPipeline.any_valid` over a status bus).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_drained` | 1 | FUPool → IC | Asserted when **all** clusters are idle: all `unitBusy[c][fu]==0`, all `completionActive[c][fu]==0`, and all `pipelinedPipeline[c][fu]` stages invalid, across every cluster `c`. Consumed by IEW Control's drain coordinator to confirm the FUPool has quiesced before completing a drain/switchout. Combinational (pure OR-reduce of registered idle bits). Matches gem5 `FUPool::isDrained()` (`fu_pool.hh:202-203`). |

> **`fu_drained` is optional:** IEW Control (ADR 0007) owns the control plane and may instead read the per-FU `unitBusy`/`completionActive`/`pipelinedPipeline` state directly over a status bus to compute drain status, avoiding this output port. Either approach is acceptable; the `fu_drained` bit is the lower-fanout option.

### 1.9 FUPool → IQ: `fu_or_lsq_done_idx` (NEW CallerIfcCL, completion-cycle — pyisa ADR 0002)

> **Update (ADR o3_execute 0028, 2026-07-23):** This entire interface is **eliminated**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), the separate `instList` structure is eliminated — the IQ entry IS the instruction object holder, deallocated at issue time (object reference moves to IQIssueReq bundle → ReadOperand → FUPool/LSQ). The `fu_or_lsq_done_idx` callback is no longer needed: the IQ entry is freed at issue, not at FU/LSQ completion. The `fu_operand_inst_list_idx` field on `fu_operand` (§1.1) and the `completionInstListIdx[fu]` register (§2.5) are also eliminated. Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), IQ deallocation is **further** owned by FU/LSQ via `fu_real_complete(cluster_id, iq_local_id)` fired directly to the IQ parent at cycle N (intra-cluster wiring, no WriteBack intermediary). The interface description below is retained as the pre-0028/0033 model.

**NEW interface** (per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)). FUPool calls the IQ's `fu_or_lsq_done_idx` method to signal that an instruction has finished the execute path (compute done for normal path, or bypass done for squashed path). The IQ uses this to release the instList entry — the Instruction object reference is dropped and Python GC frees it. This is the **FUPool-side caller** of the IQ's CalleeIfcCL `fu_or_lsq_done_idx` (defined in [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.7).

Sent AFTER compute completes (normal path) or AFTER bypass (squashed path). This signal is for **instList lifecycle management** — it is NOT for `wakeDependents` (that's still via WriteBack → IQ `wb_wake_seqnum`, ADR 0009). The two signals are distinct: `fu_or_lsq_done_idx` carries an `instList_idx` (direct indexed clear, no seqnum lookup); `wb_wake_seqnum` carries a seqnum (CAM key into the dependency graph).

| Method (CallerIfcCL) | Args | Description |
|----------------------|------|-------------|
| `fu_or_lsq_done_idx` | `instList_idx: InstListIdxWidth` | FUPool signals that the instruction occupying `instList[cluster][instList_idx]` has finished the execute path. The IQ clears the instList entry (drops the Instruction object reference → Python GC frees it) and recycles the IQ entry slot if no longer needed. Carries the **instList entry index** (latched from `fu_operand_inst_list_idx` at compute-latch, §2.5), NOT a seqnum. Sent for BOTH normal completions AND squashed-bypass completions (so squashed instructions' instList entries are also released — without this, squashed instructions would leak in instList since Commit no longer walks instList, pyisa ADR 0002) |

> **Timing:** `fu_or_lsq_done_idx` is asserted in the SAME cycle as `fu_complete_valid` (the completion cycle: `N+opLatency` for normal path, the compute-latch/bypass cycle for 1-cycle/squashed path). It is a CallerIfcCL call dispatched in `@update_once` (Layer 4), consistent with the `fu_complete` call to WriteBack.

> **Identifier is `instList_idx`, not seqnum (pyisa ADR 0002):** FUPool received the instList index at compute-latch time (via `fu_operand_inst_list_idx`, §1.1) and latched it in `completionInstListIdx[fu]` (§2.5). No seqnum lookup is needed on the done path — direct indexed clear. This is distinct from `wb_wake_seqnum` (WriteBack → IQ), which carries a seqnum because WriteBack's role is to wake dependents (seqnum-keyed in the dep graph); `fu_or_lsq_done_idx`'s role is only instList entry release.

> **Sent for squashed-bypass completions too:** when a squashed instruction bypasses `compute()` in the FUPool (per pyisa ADR 0002's FU-bypass mechanism, §3.2), the FUPool still sends `fu_or_lsq_done_idx` so the instList entry is released. The `fu_operand_squashed=1` flag (§1.1) tells FUPool to skip `compute()` but still signal done. This prevents squashed instructions from leaking in instList (Commit no longer walks instList — Commit operates on the ROB).

---

## 2. Internal Data Structures

### 2.1 Cluster Structure (5 Separated Clusters, ADR 0008)

The FUPool is partitioned into 5 independent cluster FUPools. Each cluster owns a dedicated set of FUs (no FU sharing across clusters, no capability matrix). Each cluster has its own pyisa dispatch table (§2.4), round-robin queues (§2.3), busy vector (§2.2), and completion state (§2.5). The cluster for an opClass is determined by a static `opClass → cluster` mapping (§6).

| Cluster | OpClasses | FUs (dedicated) |
|---------|-----------|-----------------|
| Int | IntAlu, IntMult, IntDiv, IprAccess, system | IntALU, IntMult, IntDiv |
| Float | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | FPMult, FPAdd, FPDiv |
| Branch | branch, jump, return, call, trap | BranchFU |
| Vector | VecALU, VecMult, etc. | VecALU, VecMult |
| Mem | MemRead, MemWrite (address calc only; access via LSQ) | AddressCalcFU |

> **No capability matrix:** Unlike gem5's `capabilityMatrix[NumFUs][Num_OpClasses]` (rejected for CL, per ADR 0008 / [CONTEXT.md](../changes/o3_execute/CONTEXT.md) "Separated IQ + FU clusters"), each cluster's FUs are dedicated to that cluster's op classes. An FU's supported op classes and per-op latency/pipelined flags are stored in a per-cluster `fuDesc[fu][opClass]` ROM scoped to the cluster's op classes only.

> **Memory address calculation:** Memory ops (MemRead, MemWrite) go to the Mem cluster. The AddressCalcFU computes the effective address (Phase B for memory ops). The actual memory access goes to the LSQ (Phase B2). The Mem cluster does not contain memory access FUs — only address computation.

> Per-cluster notation: variables in §2.2–§2.8 are implicitly subscripted by cluster `c`. E.g., `unitBusy[c][fu]`, `capabilityList[c][opClass]`, `completionCounter[c][fu]`. For brevity the `[c]` subscript is omitted when the cluster is clear from context.

### 2.2 Per-FU Busy Vector and Free-Pending List (per-cluster, no `claimed[]`)

| Variable | Type | Description |
|----------|------|-------------|
| `unitBusy[NumFUs_c]` | 1-bit **register** file | 1 = allocated. **Registered** (committed by `@update_ff`): set at allocation commit; cleared at end-of-cycle free, on completion (non-pipelined, self-clear — round-1 C3), or on squash. The FUPool owns this bit exclusively — the IQ never writes it. Implemented as flat 1-bit-per-FU to allow independent write enables per FU for parallel allocation. |
| `unitsToBeFreed` | FIFO of `FUIdxWidth`, depth `NumFUs_c` | Pending end-of-cycle frees from `freeFU`. Drained by `@update_ff`. Filtered on squash (§3.6). Depth `NumFUs_c` suffices because each FU appears at most once (asserted `unitBusy`). |

> **`claimed[]` mask REMOVED (ADR 0008):** The round-1 combinational `claimed[NumFUs]` mask is **removed**. With separated clusters, cross-cluster same-cycle same-op-class contention cannot occur, and within-cluster same-cycle multi-alloc is handled by the per-cluster free-list bitmap + priority encoder (§3.1, the round-1 §4.1 HW optimization, now the default). This eliminates the serial `claimed[]` chain across issue slots.

### 2.3 Per-Op-Class Round-Robin Queues (per-cluster)

```
fuPerCapList[NumClusterOpClasses_c]:
    funcUnitsIdx[FUQueueDepth_c] : unsigned<FUIdxWidth>   // FU indices supporting this op class (within cluster)
    idx    : unsigned<ceil(log2(FUQueueDepth_c))>         // Head pointer; advances on each getFU_peek_next
    size   : unsigned<ceil(log2(NumFUs_c+1))>             // Valid entries (≤ FUQueueDepth_c)
```

> **Width note:** `ceil(log2(...))` is required for non-power-of-2 depths (e.g., `NumFUs_c=10` → `FUQueueDepth_c=10` needs `ceil(log2(10))=4` bits, not `log2(10)≈3.32`). All FU index/pointer width formulas in this spec use `ceil(log2(...))` (matches gem5 §5.2).

- `FUQueueDepth_c = NumFUs_c` (uniform allocation within the cluster; simpler than per-op-class sizing).
- `getFU_peek_next(opClass, tmp_idx)` is the **combinational peek** used in `getUnit`'s free-FU scan (§3.1). It advances a local combinational copy `tmp_idx` (NOT the registered `idx`) and returns the FU index at the new position. It does NOT check `unitBusy` — the caller iterates until a free FU is found or the queue wraps:
  ```
  next_tmp = (tmp_idx + 1) % fuPerCapList[opClass].size
  return (next_tmp, fuPerCapList[opClass].funcUnitsIdx[next_tmp])
  ```
- `next_idx_after(fu, opClass) → new_idx` is used in `@update_ff` (step 0) to set the registered `idx` to the position immediately past the FU actually allocated this cycle, preserving round-robin fairness:
  ```
  pos = position of fu in fuPerCapList[opClass].funcUnitsIdx[0 .. size-1]
  return (pos + 1) % fuPerCapList[opClass].size
  ```
  `pos` may be found by a small priority encoder over `funcUnitsIdx[]`, or by a precomputed reverse map `fuPosInQueue[opClass][fu]`.
- `idx` is a registered pointer advanced in `@update_ff` (visible next cycle).
- Entries `[size .. FUQueueDepth_c-1]` are don't-care (never accessed; `getFU_peek_next` wraps modulo `size`).

> (Matches gem5 `FUIdxQueue::getFU` at `fu_pool.cc:65–74`, which advances `idx` synchronously; the CL split separates the combinational traversal from the registered state update per §1.1.)

### 2.4 pyisa Direct Compute Dispatch + Per-Category `extract_results` (per-cluster, ADR 0006 D5 — REFINED by pyisa ADR 0002/0003)

**Direct `inst.compute(operands)` dispatch — NO `opClass → compute_func` registry.** Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the `compute()` method lives on the pyisa Instruction object itself. FUPool holds a reference to the Instruction object (carried on `fu_operand` from ReadOperand) and calls `inst.compute(operands) → Result` directly. The round-2 `dispatch_table[opClass]` static ROM is **REMOVED** — it is unnecessary when the Instruction object carries the `compute()` method (pyisa ADR 0002, Alternative 4 "opClass→compute_func registry" rejected). `op_class` is still read from the Instruction object by FUPool for FU cluster selection and latency tracking (already on the object, NOT a separate Bits wire — §1.1).

**Per-category `extract_results(result)` function** (pyisa ADR 0003). After `inst.compute(operands)` returns a `Result` dataclass, FUPool calls the per-category `extract_results(result)` function to populate the arrayed `fu_complete` Bits fields. Each category registers its own extractor alongside compute. The extractor maps `Result` dataclass fields → the flat, arrayed `fu_complete` Bits bundle:

```
fu_complete_result_data[MaxDestRegs]   ←  Result.result_data          (arrayed, per-dest {valid, data})
fu_complete_eff_addr                   ←  Result.eff_addr             (Mem cluster: effective address)
fu_complete_branch_taken               ←  Result.branch_taken         (Branch cluster: actual direction)
fu_complete_actual_target              ←  Result.new_npc              (Branch cluster: resolved target PC)
fu_complete_fault_detect               ←  Result.fault_detect         (operand-dependent fault: misaligned EA)
fu_complete_fault_type                 ←  Result.fault_type           (fault category enum)
```

> **Clarification (2026-08-07, Problem 8 rv64um):** **divide-by-zero is NOT an operand-dependent fault on RISC-V.** The M-extension `div/divu/rem/remu` instructions are architecturally **non-trapping**: division by zero returns `-1` (all-ones for unsigned) and remainder-by-zero returns the dividend (0 for unsigned), with no fault raised. The model's pyisa `runtime.py` helpers implement this silent semantics (see `div/divu/rem/remu`, and the truncate-toward-zero `div/rem` fix). The earlier phrasing in this spec (§1.2, §2.4, §3.x completion metadata) that listed "divide-by-zero" alongside misaligned EA as an operand-dependent `fault_detect` source is a misstatement carried from the pre-pyisa-ADR-0002 ADR 0012 fault list and is hereby corrected: `fault_detect` is asserted for genuine operand-dependent faults (misaligned EA, illegal SRET), NOT for divide-by-zero. No code behavior is affected — the model already matches RISC-V.

> **Reference:** See [pyisa_Execute_Adaptation_Requirements.md](../changes/pyisa_Execute_Adaptation/pyisa_Execute_Adaptation_Requirements.md) for the per-category phase function tables (Phase A/B/C signatures per category) and [pyisa ADR 0003](../changes/pyisa_Execute_Adaptation/adr/0003-pyisa-fu-integration-mechanism.md) for the `extract_results` code examples (`_RESULT_EXTRACTOR_DISPATCH` dict, `ExtractedResult` dataclass, per-category `_extract_*` functions).

| Property | Value |
|----------|-------|
| **Dispatch mechanism** | Direct method call `inst.compute(operands)` on the pyisa Instruction object (NO `opClass → compute_func` registry, pyisa ADR 0002). The Instruction object is a Python reference carried on `fu_operand` (§1.1) |
| **Result extraction** | Per-category `extract_results(result)` function (pyisa ADR 0003). Each category registers its own extractor (alongside compute) that maps the category-typed `Result` dataclass → the flat arrayed `fu_complete` Bits bundle. FUPool imports the `_RESULT_EXTRACTOR_DISPATCH` dict and calls `extractor(result)` |
| **`op_class` usage** | Read directly from the Instruction object for FU cluster selection and latency tracking (already on the object — NOT a separate Bits wire, NOT used to index a dispatch table) |
| **`Result` dataclass fields** | `result_data[MaxDestRegs]` (per-dest results), `eff_addr` (Mem cluster), `branch_taken`/`new_npc` (Branch cluster), `fault_detect`/`fault_type` (operand-dependent faults, all clusters). Per pyisa ADR 0002, the prior ADR 0012 `trap_detect` field is REMOVED from the FUPool→WriteBack interface — unconditional traps come from `op_class` (read by Commit) |

**Dispatch + extraction semantics (§3.2):**

```
result = inst.compute(operands)                       # direct call on Instruction object (pyisa ADR 0002)
                                                       # pure compute(), ADR 0012 — no DynInst/ExecContext
extracted = extract_results(result)                   # per-category extractor (pyisa ADR 0003)
                                                       # maps Result dataclass → flat arrayed fu_complete Bits

# extract_results populates (see mapping above):
#   extracted.dest_vals[MaxDestRegs]  →  fu_complete_result_data[d] = { valid: d<dest_count, data: dest_vals[d] }
#   extracted.eff_addr                →  fu_complete_eff_addr
#   extracted.branch_taken            →  fu_complete_branch_taken
#   extracted.actual_target           →  fu_complete_actual_target (= Result.new_npc)
#   extracted.fault_detect            →  fu_complete_fault_detect
#   extracted.fault_type              →  fu_complete_fault_type
# These are latched into per-FU completion state at compute-latch commit (§2.5) and emitted on fu_complete (§3.4)
```

> **Squashed bypass (pyisa ADR 0002):** When `fu_operand_squashed=1`, FUPool SKIPS both `inst.compute(operands)` AND `extract_results(result)` — no actual computation, no result extraction. The `fu_complete_squashed=1` flag is set instead, and the result/metadata fields are don't-care. FUPool still sends `fu_complete` to WriteBack (for wakeup propagation) and `fu_or_lsq_done_idx` to the IQ (for instList release). See §3.2.

> **Multi-dest handling (ADR 0006 D6):** pyisa `compute()` returns a `Result` dataclass whose `result_data` field is a tuple/list of dest results. The `extract_results(result)` function produces the arrayed `result_data[MaxDestRegs]` with per-dest valid bits. For single-dest instructions (the majority), only `result_data[0]` is valid. For multi-dest (AMO, branch-with-link), multiple entries are valid. This resolves the C1 multi-dest `rf_write` issue (WriteBack writes all valid dests in a single Phase C cycle).

> **Pure `compute()` for all categories (ADR 0012, refined by pyisa ADR 0002):** All FU ops — including CSR, FENCE, AMO, LR/SC, ZCMP_*, PSEUDO_OP, VSETVL, VEC_* — call `inst.compute(operands) → Result`. There is **no monolithic fallback**, no `DynInst`, no `ExecContext`, and no `monolithic` flag on the `fu_operand` interface (§1.1). CSR writes are returned in the `Result` dataclass (WriteBack writes them to the CSR file at Phase C); memory side effects (AMO, LR/SC, ZCMP_STACK) are handled by the LSQ at Phase B2; multi-register writeback is handled by WriteBack's arrayed result write. Per pyisa ADR 0002, **operand-dependent faults** (misaligned EA, divide-by-zero, illegal SRET) are detected by `compute()` and returned as `fault_detect`/`fault_type` in the `Result` dataclass (forwarded FUPool → WriteBack → IEWControl → Commit). **Unconditional traps** (ECALL/MRET/SRET/WFI) are NOT detected by `compute()` — the trap TYPE comes from `op_class` (read by Commit directly from the Instruction object, NOT a Bits wire on `fu_complete`). This refines ADR 0012: the prior `trap_detect` bit is replaced by `fault_detect` (operand-dependent) + `op_class` (unconditional trap type from decode). See §1.2 and the completion-metadata note for the `fu_complete_fault_detect`/`fu_complete_fault_type` fields.

> **CSR legality check (refinement of §2.4, 2026-08-05):** For CSR-category instructions, after `inst.compute(operands)` returns and before `extract_results(result)` runs, FUPool calls `RiscvISA.validate_csr_access_for_prv(csr_num, is_write=False, current_prv=inst.priv_mode, rv_type=RV64)` — pyisa's existing CSR validation mechanism (the `_CSR_INFO` dict + privilege check in `riscv_isa.py`). On failure, FUPool mutates `result.fault_detect=True, result.fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION (=2)` so the extractor propagates the fault to `fu_complete_fault_detect`/`fu_complete_fault_type`, and Commit traps to mtvec with mcause=2. This replaces an earlier parallel `_LEGAL_CSR_NUMBERS` whitelist in `phase_executor.py` (Trap #5: don't add a parallel mechanism when an existing one already works). `inst.priv_mode` is sourced from `CSRFileCL.read(tid, MISCREG_PRV=1)` by `ReadOperandBaseCL` at Execute time (same pattern as `inst.mepc`/`inst.sepc` for SYSTEM_PRIV). `is_write=False` is used because the model sets `csr_write_valid=True` for ALL CSR instructions (even CSRR reads) — passing `is_write=True` would false-trap on reads of read-only CSRs (mhartid, misa). The check catches (a) genuinely unimplemented CSRs (unknown CSR → reject policy in `validate_csr_access_for_prv`) and (b) privilege violations; it does NOT model read-only-write violations. **`_CSR_INFO` must cover every CSR Spike implements** so legal accesses are not false-trapped — e.g. mnstatus (0x744 / Smrnimi), mnepc (0x745), mncause (0x746), mcycle (0xb00), and minstret (0xb02) are listed because the riscv-tests startup writes mnstatus during trap-vector setup and Spike executes it without trapping.

### 2.5 Per-FU Completion State (non-pipelined down-counter + pipelined shift-register, R2-C1 / ADR 0006)

> **Update (CONTEXT.md + pyisa ADR 0002, 2026-07-23):** The down-counter / shift-register completion-state machine described in this subsection reflects the pre-0028/0033 model and is retained as the historical reference. Per [CONTEXT.md](../changes/o3_execute/CONTEXT.md) (FU-bypass path) and [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (lazy squash), squashed instructions bypass `compute()` but still flow through the completion state machine with `completionSquashed[fu]=1` (the FU-bypass path latches a synthetic completion). Per [ADR 0033 §10](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), the completion signal that triggers IQ deallocation is `fu_real_complete(cluster_id, iq_local_id)` fired directly by FU/LSQ at cycle N — the per-FU `completionSeqNum[fu]`/`completionInstListIdx[fu]` fields below feed into that direct signal rather than into the legacy `fu_complete`→WriteBack→`wb_wake_seqnum` path. **CRITICAL (ADR 0033 §10): only `sb_setReg` (Scoreboard ready-bit) moves to FU/LSQ — `rf_write` (PhysRegFile value write) STAYS with WriteBack at N+1.** The completion-state structure below is retained as the pre-0028/0033 model.

Per [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md) (R2-C1 resolution), FUPool retains per-FU completion state for **non-pipelined multi-cycle ops only**. Pipelined FUs use an internal shift-register pipeline for completion (the pipeline itself is the counter — no separate counter state). This matches the parent spec §2.4 scope ("multi-cycle non-pipelined ops") and avoids the per-FU FIFO complexity that would be needed for pipelined FUs.

#### 2.5.1 Non-Pipelined Multi-Cycle FU Completion (down-counter)

| Variable | Type | Description |
|----------|------|-------------|
| `completionCounter[NumFUs_c]` | `unsigned<LatencyWidth>` | Remaining cycles until completion. Loaded with `opLatency - 1` at compute-latch commit (for `opLatency ≥ 2`, non-pipelined). Decremented each cycle in `@update_ff` while active. Retains stale values after completion until next allocation (gated by `completionActive`); `completionActive=0` gates all reads, so stale counter values are never observed. |
| `completionActive[NumFUs_c]` | 1-bit register file | 1 = counter is counting down (FU executing a multi-cycle non-pipelined op). Cleared on completion (counter reaches 0) or squash. |
| `completionSeqNum[NumFUs_c]` | `unsigned<SeqNumWidth>` | SeqNum of the owning instruction. Loaded at compute-latch commit. Output on `fu_complete_seqnum`. Used for squash matching. Retains value after completion until next compute-latch (stale values are harmless — `completionActive` gates all reads). |
| `completionInstListIdx[NumFUs_c]` | `unsigned<InstListIdxWidth>` | **instList entry index** (pyisa ADR 0002). Latched from `fu_operand_inst_list_idx` (§1.1) at compute-latch commit. Output on `fu_or_lsq_done_idx` at completion (§1.9) — the IQ uses it to release the instList entry. NOT a seqnum; for instList lifecycle management only. |
| `completionSquashed[NumFUs_c]` | 1-bit register file | **Squashed-bypass flag** (pyisa ADR 0002). Latched from `fu_operand_squashed` (§1.1) at compute-latch commit. Output on `fu_complete_squashed` at completion. When `=1`: the instruction bypassed `inst.compute(operands)` (no actual computation); result/metadata fields are don't-care; WriteBack skips PhysRegFile write but still calls `wakeDependents`. |
| `completionResult[NumFUs_c][MaxDestRegs]` | arrayed `{valid, data}` | Latched pyisa `compute()` result (arrayed per ADR 0006 D6, populated by `extract_results(result)` per pyisa ADR 0003). Loaded at compute-latch commit (`inst.compute()` runs at latch time; result latched for the opLatency duration). Output on `fu_complete_result_data` at completion. Don't-care when `completionSquashed[fu]=1`. |
| `completionEffAddr[NumFUs_c]` | `unsigned<VAddrWidth>` | **Effective address** (pyisa ADR 0002/0003). Loaded from `Result.eff_addr` (via `extract_results`) at compute-latch commit. Output on `fu_complete_eff_addr` at completion. Valid only for Mem-cluster ops; zero for other clusters. Don't-care when `completionSquashed[fu]=1`. |
| `completionFaultDetect[NumFUs_c]` | 1-bit register file | **Operand-dependent fault-detect bit** (pyisa ADR 0002, replaces ADR 0012 `completionTrapDetect`). Loaded from `Result.fault_detect` (via `extract_results`) at compute-latch commit. Output on `fu_complete_fault_detect` at completion. Asserted when `compute()` detects an operand-dependent fault (misaligned EA, divide-by-zero, illegal SRET); zero otherwise. Don't-care when `completionSquashed[fu]=1`. |
| `completionFaultType[NumFUs_c]` | `unsigned<FaultTypeWidth>` | **Operand-dependent fault type** (pyisa ADR 0002/0003). Loaded from `Result.fault_type` (via `extract_results`) at compute-latch commit. Output on `fu_complete_fault_type` at completion. Valid only when `completionFaultDetect[fu]=1`. Don't-care when `completionSquashed[fu]=1`. |
| `completionBranchTaken[NumFUs_c]` | 1-bit register file | **Actual branch direction** (ADR 0012 + WriteBack H2). Loaded from `Result.branch_taken` (via `extract_results`) at compute-latch commit. Output on `fu_complete_branch_taken`. Valid only for Branch-cluster ops; zero for other clusters. Don't-care when `completionSquashed[fu]=1`. |
| `completionBranchMispredict[NumFUs_c]` | 1-bit register file | **Mispredict flag** (ADR 0012 + WriteBack H2). Loaded from `Result.branch_mispredict` (via `extract_results`) at compute-latch commit (FUPool's Branch cluster sets this by comparing `Result.new_npc` against the predicted target from the instruction metadata). Output on `fu_complete_branch_mispredict`. Valid only for Branch-cluster ops; zero for other clusters. Don't-care when `completionSquashed[fu]=1`. |
| `completionActualTarget[NumFUs_c]` | `unsigned<PCWidth>` | **Actual branch target / new NPC** (ADR 0012 + WriteBack H2). Loaded from `Result.new_npc` (via `extract_results`) at compute-latch commit. Output on `fu_complete_actual_target`. Valid only for Branch-cluster ops; zero for other clusters. Don't-care when `completionSquashed[fu]=1`. |

> **Area note:** Per-FU non-pipelined completion state is `NumFUs_c × (LatencyWidth + 1 + SeqNumWidth + InstListIdxWidth + 1 + MaxDestRegs×(1+RegDataWidth) + VAddrWidth + 1 + FaultTypeWidth + 3 + PCWidth)` bits (the `+1` is `completionSquashed`, the `+VAddrWidth` is `completionEffAddr`, the `+1 + FaultTypeWidth` covers `completionFaultDetect`/`completionFaultType` replacing the prior `completionTrapDetect`, the `+3 + PCWidth` covers `completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`, per pyisa ADR 0002/0003). `SeqNumWidth` and `RegDataWidth` dominate; the branch-metadata fields are populated only by the Branch cluster and `completionEffAddr` only by the Mem cluster (a minimal implementation may gate these registers to the relevant cluster's FUs only, saving `PCWidth+3+VAddrWidth` bits per non-Branch/non-Mem FU). For squash comparison a truncated 16–20 bit `completionSeqNumTrunc[fu]` (with wrap-around) may be used, with a full-width register only for the completion output.

#### 2.5.2 Pipelined FU Completion (shift-register pipeline, no separate counter)

Pipelined FUs use an internal shift-register pipeline of depth `opLatency`. At compute-latch commit, the pyisa `compute()` `Result` (result_data + seqnum + dest_count + pyisa ADR 0002/0003 fault_detect/fault_type/eff_addr + ADR 0012 branch metadata + squashed/instList_idx) is shifted into the pipeline head; the pipeline shifts one stage per cycle in `@update_ff`. When the tail stage becomes valid, `fu_complete_valid` fires with the tail's latched seqnum + result_data + metadata. **The pipeline itself is the counter — no separate `completionCounter`/`completionActive` state for pipelined FUs.** This supports back-to-back pipelined allocation (multiple in-flight ops at different pipeline stages) without the per-FU single-counter overwrite hazard (round-2 C1).

```
pipelinedPipeline[fu][opLatency] : array of { valid: 1, seqnum: SeqNumWidth,
                                              instList_idx: InstListIdxWidth,     # pyisa ADR 0002 (fu_or_lsq_done_idx)
                                              squashed: 1,                        # pyisa ADR 0002 (squashed bypass)
                                              result_data[MaxDestRegs]: {valid,data},
                                              dest_count: log2(MaxDestRegs+1),
                                              eff_addr: VAddrWidth,               # pyisa ADR 0002/0003 (Mem cluster)
                                              fault_detect: 1,                    # pyisa ADR 0002 (replaces ADR 0012 trap_detect)
                                              fault_type: FaultTypeWidth,         # pyisa ADR 0002/0003
                                              branch_taken: 1,                    # ADR 0012 + WriteBack H2
                                              branch_mispredict: 1,               # ADR 0012 + WriteBack H2
                                              actual_target: PCWidth }            # ADR 0012 + WriteBack H2 (= Result.new_npc)
# shift-register: head = compute-latch stage, tail = completion stage
# @update_ff: shift each stage forward; load head with new compute-latch entry; tail emits fu_complete
# (tail's fault_detect/fault_type/eff_addr/branch_*/squashed fields drive fu_complete_* — §3.4)
# (tail's instList_idx drives fu_or_lsq_done_idx — §1.9)
```

> **1-cycle ops (`opLatency == 1`):** No counter and no shift-register pipeline. The pyisa `compute()` runs combinationally at compute-latch (Execute cycle); `fu_complete_valid` fires the **same cycle** (compute-latch = completion for opLatency=1). The FU is freed via `freeFU`/self-clear at end-of-cycle.

> **Pipelined `completionPipelined` flag:** The round-1 `completionPipelined[NumFUs]` register is **removed** for pipelined FUs (the shift-register pipeline's valid bits encode the same information). For non-pipelined FUs, `completionActive` suffices. The `fu_alloc_fu_pipelined` output to the IQ is sourced directly from `fuDesc[fu][opClass].pipelined` (per-FU, per-op-class) — no separate register needed.

### 2.6 `squash_match` Combinational Wire (Round-2 C2)

| Variable | Type | Description |
|----------|------|-------------|
| `squash_match[NumFUs_c]` | 1-bit **combinational** wire | `1` iff this FU's in-flight op is being squashed this cycle. Defined as: `squash_match[fu] = pending_squash.valid && completionActive[fu] && (completionSeqNum[fu] > pending_squash.seqnum)`. Used to (a) gate the §3.4 counter decrement/completion loop (squash takes priority), and (b) gate the combinational `fu_complete_valid` output. Reads only registered state — no combinational loop. For `NumFUs_c > 16`, a truncated `completionSeqNumTrunc[fu]` (16–20 bits) may be substituted for the comparison to bound comparator cost; the full-width `completionSeqNum` is still used for the `fu_complete_seqnum` output. |

> The `unitBusy[fu]` term is NOT required in `squash_match`, because it only gates the completion-counter loop (§3.4), which already requires `completionActive[fu]==1`. The squash loop (§3.6) uses its own match expression covering both `completionActive` and `unitBusy && !completionActive` cases.

### 2.7 Pool-Level Summary Arrays (per-cluster, read-only after construction)

| Variable | Type | Description |
|----------|------|-------------|
| `capabilityList[NumClusterOpClasses_c]` | 1-bit | 1 iff ≥1 FU in this cluster supports this op class |
| `maxOpLatencies[NumClusterOpClasses_c]` | `LatencyWidth` | `max(fuDesc[fu][opClass].opLatency)` across all FUs in the cluster; returned as `fu_op_latency` |
| `pipelined[NumClusterOpClasses_c]` | 1-bit | Conservative summary: 0 if ANY FU for this op class is non-pipelined. **Debug/informational only** — no FUPool logic or output reads this array (per-FU `fu_alloc_fu_pipelined` is sourced directly from `fuDesc[fu][opClass].pipelined`). Retained for parity with gem5 C++ `pipelined[]` (`fu_pool.hh:81`) and `isPipelined()` (`fu_pool.hh:198–200`), which in CL is superseded by the per-FU output. May be omitted in a minimal implementation. |

### 2.8 Pending Request Buffers (CL Layer-1 capture, committed by `@update_ff`)

| Variable | Type | Description |
|----------|------|-------------|
| `pending_alloc[IssueWidth_c]` | `{valid, fu_idx, op_class, seqnum, op_latency, pipelined}` | Captured by `getUnit` (`@update_once`); committed by `@update_ff` |
| `pending_free[IssueWidth_c]` | `{valid, fu_idx}` | Captured by `freeFU`; drained by `@update_ff` |
| `pending_compute[MaxWidth]` | `{valid, fu_idx, op_class, seqnum, inst_list_idx, squashed, dest_count, operand_data[MaxSrcRegs], result[MaxDestRegs], eff_addr, fault_detect, fault_type, branch_taken, branch_mispredict, actual_target}` | Captured by `fu_operand` handoff (`@update_once`); committed by `@update_ff` (loads down-counter / shifts pipeline, stores seqnum + instList_idx + squashed + result + pyisa ADR 0002/0003 metadata). The `inst_list_idx`/`squashed` fields are sourced from `fu_operand_inst_list_idx`/`fu_operand_squashed` (§1.1). The `eff_addr`/`fault_detect`/`fault_type`/`branch_*`/`actual_target` fields are sourced from the pyisa `compute()` `Result` dataclass via `extract_results(result)` (§3.2). When `squashed=1`, the result/metadata fields are don't-care (compute was bypassed) |
| `pending_squash` | `{valid, seqnum}` | Captured by `squash`/`ic_squash`; applied by `@update_ff` |

> **Pending-slot mapping (round-1 M2):** `pending_alloc[i]` and `pending_free[i]` are dedicated to issue port `i` (`i ∈ [0, IssueWidth_c)`). The IQ passes `issue_slot_idx = i` when calling `getUnit`/`freeFU` from issue port `i`. Each slot's `valid` bit is cleared by `@update_ff` after commit, guaranteeing a slot is free at the start of each `@update_once`. The IQ MUST call `getUnit`/`freeFU` in issue-slot order so the per-slot priority-encoder masking (§3.1) accumulates correctly for same-op-class multi-issue.

> **Do-not-care / reset / buffer notes for unused FU slots:** FU indices beyond `NumFUs_c` in any per-FU array are don't-care (never accessed). The `pending_*` buffers for issue ports beyond `IssueWidth_c` are invalid (held at reset). `funcUnitsIdx[]` entries beyond `size` are don't-care. All `pending_*` reset to invalid on `s.reset`.

---

## 3. Functionalities

### 3.1 FU Allocation — `getUnit` (CalleeIfcCL, `@update_once`, per-cluster)

Combinational read of registered state; returns result same cycle. Persistent effects captured into `pending_alloc[slot]` and committed at next edge. Uses the **free-list bitmap + priority encoder** (the round-1 §4.1 HW optimization, now the default since `claimed[]` is removed).

```
# @update_once body (combinational, same-cycle return)
# No claimed[] mask — per-slot priority encoder masking replaces it (ADR 0008)
def getUnit(opClass, seqNum, issue_slot_idx) -> resp:
    if !capabilityList[opClass]:
        return { no_capable: 1 }                          # NoCapableFU

    # freeMask: supported FUs for this opClass that are not busy
    # AND not already selected by an earlier issue slot this cycle
    already_selected = union of fu_idx selected by slots 0..issue_slot_idx-1 (combinational)
    freeMask[opClass] = supportedMask[opClass] & ~unitBusy & ~already_selected
    fu_idx = priority_encode(freeMask[opClass])           # lowest free FU
    if fu_idx is None:
        return { busy: 1 }                                # NoFreeFU

    # Success — capture pending allocation (committed by @update_ff)
    pending_alloc[issue_slot_idx] ← { valid:1, fu_idx, opClass, seqNum,
                            op_latency: fuDesc[fu_idx][opClass].opLatency,
                            pipelined:    fuDesc[fu_idx][opClass].pipelined }
    return { fu_idx, fu_op_latency: maxOpLatencies[opClass],
             fu_actual_latency: fuDesc[fu_idx][opClass].opLatency,
             fu_alloc_fu_pipelined: fuDesc[fu_idx][opClass].pipelined }
```

```
# @update_ff body (commits at edge N -> N+1; runs BEFORE @update_once)
for slot in 0..IssueWidth_c-1 in order:
    if pending_alloc[slot].valid:
        fu   ← pending_alloc[slot].fu_idx
        oc   ← pending_alloc[slot].op_class
        unitBusy[fu]              ← 1
        completionSeqNum[fu]      ← pending_alloc[slot].seqnum
        # NOTE: completionCounter/completionActive are NOT loaded here.
        # They are loaded at compute-latch commit (§3.2) when fu_operand arrives,
        # because the compute starts at Execute (issueToExecuteDelay after issue).
        # Advance round-robin pointer past this FU (next getFU starts after fu)
        fuPerCapList[oc].idx       ← next_idx_after(fu, oc)
        pending_alloc[slot].valid  ← 0
```

> **Allocation-vs-compute decoupling:** `getUnit` is called at issue (cycle N); the compute request (`fu_operand`) arrives at Execute (cycle N+D, D=`issueToExecuteDelay`). The allocation commits `unitBusy=1` and stores `completionSeqNum` at edge N→N+1. The down-counter / shift-register load happens at the compute-latch commit (§3.2, edge (N+D)→(N+D+1)). For pipelined FUs, `freeFU` may be called at issue (round-1 model) — the FU is re-allocatable next cycle while the shift-register pipeline independently tracks the in-flight op(s) from compute-latch through completion.

> **HW implementation note:** The `priority_encode(freeMask)` is a fixed-iteration unrolled scan (iterate `NumFUs_c` times, break on first free FU) or a hardware priority encoder. For `NumFUs_c > 8` or `IssueWidth_c > 2`, the free-list bitmap + priority encoder is `O(log NumFUs_c)` per slot and supports parallel same-op-class allocation without serialization.

### 3.2 Phase B Compute — Direct `inst.compute()` + `extract_results` + Squashed Bypass (ADR 0006, pyisa ADR 0002/0003, `@update_once` + `@update_ff`)

On `fu_operand` handoff from ReadOperand (Execute cycle), FUPool latches the compute request, calls `inst.compute(operands)` directly on the pyisa Instruction object (pure compute per ADR 0012 — NO `opClass → compute_func` registry, pyisa ADR 0002), calls the per-category `extract_results(result)` function to populate the arrayed `fu_complete` Bits fields (pyisa ADR 0003), and tracks the op to completion. This is the **core functionality** that makes FUPool a compute core (ADR 0006).

**Squashed bypass (pyisa ADR 0002):** when `fu_operand_squashed[slot]=1`, FUPool SKIPS both `inst.compute(operands)` AND `extract_results(result)` — no actual computation, no result extraction. The `squashed=1` flag is latched instead, and the result/metadata fields are don't-care. FUPool still sends `fu_complete` to WriteBack (with `fu_complete_squashed=1`, for wakeup propagation) and `fu_or_lsq_done_idx` to the IQ (for instList entry release) at the completion cycle.

```
# @update_once body (combinational, Execute cycle)
def fu_operand_handoff(slot):
    if not fu_operand_valid[slot]:
        return
    fu_idx       = fu_fu_idx[slot]
    op_class     = fu_op_class[slot]
    seqnum       = fu_inst_seqnum[slot]
    dest_cnt     = fu_dest_count[slot]
    operands     = fu_operand_data[slot]                  # arrayed [MaxSrcRegs]
    inst_list_idx= fu_operand_inst_list_idx[slot]         # pyisa ADR 0002 (for fu_or_lsq_done_idx)
    squashed     = fu_operand_squashed[slot]              # pyisa ADR 0002 (squashed bypass flag)

    if squashed:
        # SQUASHED BYPASS PATH (pyisa ADR 0002):
        # SKIP inst.compute(operands) — no actual computation.
        # SKIP extract_results(result) — no result extraction.
        # Result/metadata fields are don't-care; squashed=1 is latched.
        # FUPool still sends fu_complete (with squashed=1) to WriteBack at completion,
        # and fu_or_lsq_done_idx to the IQ — see §3.4.
        arrayed_result[MaxDestRegs] = { 0 }              # don't-care
        extracted = { eff_addr: 0, fault_detect: 0, fault_type: 0,
                      branch_taken: 0, branch_mispredict: 0, actual_target: 0 }  # don't-care
    else:
        # NORMAL PATH (pyisa ADR 0002/0003, ADR 0012):
        # 1. Direct compute dispatch — NO dispatch_table registry (pyisa ADR 0002).
        #    inst is the pyisa Instruction object reference carried on fu_operand.
        result      = inst.compute(operands)              # pyisa compute() → Result dataclass (ADR 0012)
        # 2. Per-category result extraction (pyisa ADR 0003).
        #    extract_results maps the category-typed Result dataclass → flat arrayed fu_complete Bits.
        extracted   = extract_results(result)             # → {dest_vals, eff_addr, branch_taken,
                                                          #     actual_target, fault_detect, fault_type, ...}
        # 3. Arrayed result packaging (ADR 0006 D6)
        arrayed_result[MaxDestRegs] = { 0 }
        for d in 0..dest_cnt-1:
            arrayed_result[d] = { valid: 1, data: extracted.dest_vals[d] }

    # 4. Capture pending compute (committed by @update_ff)
    #    The eff_addr/fault_detect/fault_type/branch_* fields come from extract_results(result)
    #    (pyisa ADR 0003). For non-Branch clusters, branch_* are zero.
    #    For Branch cluster, compute() returns new_npc; FUPool compares against the
    #    predicted target carried in the instruction metadata (read-only side input) to set
    #    branch_mispredict.
    #    When squashed=1, the result/metadata fields are don't-care (compute was bypassed).
    pending_compute[slot] ← { valid:1, fu_idx, op_class, seqnum,
                              inst_list_idx: inst_list_idx,
                              squashed: squashed,
                              dest_count: dest_cnt, operand_data: operands,
                              result: arrayed_result,
                              eff_addr:           extracted.eff_addr,
                              fault_detect:       extracted.fault_detect,
                              fault_type:         extracted.fault_type,
                              branch_taken:       extracted.branch_taken,
                              branch_mispredict:  extracted.branch_mispredict,
                              actual_target:      extracted.actual_target }
```

```
# @update_ff body (compute-latch commit, edge Execute -> Execute+1)
for slot in 0..MaxWidth-1:
    if pending_compute[slot].valid:
        fu       ← pending_compute[slot].fu_idx
        op_class ← pending_compute[slot].op_class
        op_lat   ← fuDesc[fu][op_class].opLatency
        pipelined← fuDesc[fu][op_class].pipelined

        completionSeqNum[fu]      ← pending_compute[slot].seqnum      # (re)affirm for completion routing
        completionInstListIdx[fu] ← pending_compute[slot].inst_list_idx  # pyisa ADR 0002 (fu_or_lsq_done_idx)
        completionSquashed[fu]    ← pending_compute[slot].squashed    # pyisa ADR 0002 (squashed bypass)

        if op_lat == 1:
            # 1-cycle op: combinational compute already done (or bypassed if squashed);
            # fu_complete fires THIS cycle (handled by combinational output, §3.4 — no counter/pipeline load).
            # The fault_detect/fault_type/eff_addr/branch_*/squashed fields propagate combinationally
            # from pending_compute to fu_complete_* in the same cycle (§3.4 1-cycle path).
            # fu_or_lsq_done_idx also fires THIS cycle (§1.9).
            pass
        elif !pipelined:
            # Non-pipelined multi-cycle: load down-counter + latch result + pyisa ADR 0002/0003 metadata
            completionActive[fu]           ← 1
            completionCounter[fu]          ← op_lat - 1
            completionResult[fu]           ← pending_compute[slot].result
            completionEffAddr[fu]          ← pending_compute[slot].eff_addr
            completionFaultDetect[fu]      ← pending_compute[slot].fault_detect
            completionFaultType[fu]        ← pending_compute[slot].fault_type
            completionBranchTaken[fu]      ← pending_compute[slot].branch_taken
            completionBranchMispredict[fu] ← pending_compute[slot].branch_mispredict
            completionActualTarget[fu]     ← pending_compute[slot].actual_target
        else:
            # Pipelined multi-cycle: shift result + pyisa ADR 0002/0003 metadata into shift-register pipeline head
            pipelinedPipeline[fu].shift_in({ valid:1,
                                             seqnum: pending_compute[slot].seqnum,
                                             instList_idx: pending_compute[slot].inst_list_idx,
                                             squashed: pending_compute[slot].squashed,
                                             result_data: pending_compute[slot].result,
                                             dest_count: pending_compute[slot].dest_count,
                                             eff_addr:          pending_compute[slot].eff_addr,
                                             fault_detect:      pending_compute[slot].fault_detect,
                                             fault_type:        pending_compute[slot].fault_type,
                                             branch_taken:      pending_compute[slot].branch_taken,
                                             branch_mispredict: pending_compute[slot].branch_mispredict,
                                             actual_target:     pending_compute[slot].actual_target })
        pending_compute[slot].valid ← 0
```

> **pyisa `compute()` runs at compute-latch time (Execute cycle):** The result is computed combinationally at latch and latched into the down-counter's `completionResult` + `completionEffAddr`/`completionFaultDetect`/`completionFaultType`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`/`completionSquashed`/`completionInstListIdx` (non-pipelined) or the shift-register pipeline head (pipelined, all metadata fields per stage). This models a real FU where the datapath computes in the pipeline stages; the CL model simplifies by computing at latch and tracking timing via the counter/pipeline. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) (refined by [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)), **all** ops call `inst.compute(operands) → Result` directly — no `opClass → compute_func` registry, no monolithic fallback, no `DynInst`/`ExecContext` on the interface. The `Result` dataclass carries `result_data[MaxDestRegs]` plus `eff_addr` (Mem cluster), `fault_detect`/`fault_type` (operand-dependent faults, all clusters), and branch metadata (Branch cluster only). Per pyisa ADR 0002, the prior ADR 0012 `trap_detect` is REMOVED — operand-dependent faults use `fault_detect`/`fault_type`; unconditional traps come from `op_class` (read by Commit). The `extract_results(result)` function (pyisa ADR 0003) maps the `Result` dataclass → the flat arrayed `fu_complete` Bits bundle.

> **Squashed bypass optimization (pyisa ADR 0002):** When `fu_operand_squashed=1`, FUPool SKIPS `inst.compute(operands)` and `extract_results(result)` entirely — no actual computation. This is an optimization: squashed instructions bypass compute but still complete the pipeline for wakeup propagation (WriteBack calls `wakeDependents` on squashed completions) and instList release (FUPool sends `fu_or_lsq_done_idx` to the IQ). Without this, squashed instructions would either (a) waste FU cycles on dead computation, or (b) leak in instList forever (Commit no longer walks instList — pyisa ADR 0002). The squashed flag is set at issue time by the IQ's lazy squash check (`inst.seqNum > squash_boundary[inst.tid]`), carried through ReadOperand on `fu_operand_squashed`, and latched in `completionSquashed[fu]` for emission on `fu_complete_squashed` at completion.

> **FUPool owns Phase B ONLY (ADR 0006):** No PhysRegFile interface. Operand read (Phase A) is in ReadOperand; result writeback (Phase C) is in WriteBack. FUPool produces the result data and routes it to WriteBack via `fu_complete` (ADR 0009).

### 3.3 FU Free — `freeFU` (CalleeIfcCL, `@update_once`) and end-of-cycle drain (`@update_ff`)

```
# @update_once body (combinational capture)
def freeFU(fu_idx, issue_slot_idx):
    # assert(unitBusy[fu_idx])  — caller invariant
    pending_free[issue_slot_idx] ← { valid:1, fu_idx }
```

```
# @update_ff body (end-of-cycle free, runs AFTER squash commit in same edge)
# 1. Enqueue pending_free into unitsToBeFreed
for slot in 0..IssueWidth_c-1:
    if pending_free[slot].valid:
        unitsToBeFreed.enqueue(pending_free[slot].fu_idx)
        pending_free[slot].valid ← 0
# 2. Drain unitsToBeFreed — clear unitBusy for each entry
for fu in unitsToBeFreed.drain_all():
    unitBusy[fu] ← 0
```

### 3.4 Completion Countdown and Signaling (non-pipelined down-counter + pipelined shift-register)

The completion mechanism depends on FU type (R2-C1 / ADR 0006):

- **Non-pipelined multi-cycle:** down-counter decremented in `@update_ff`; `fu_complete_valid` is a combinational zero-detect on the registered counter (asserted in the same cycle the registered value reads zero), gated by `!squash_match[fu]` (round-2 C2/M3).
- **Pipelined multi-cycle:** shift-register pipeline shifts in `@update_ff`; `fu_complete_valid` is a combinational read of the tail stage's valid bit, gated by `!squash_match[fu]`.
- **1-cycle:** `fu_complete_valid` asserted at the compute-latch (Execute) cycle (combinational, pyisa result available same cycle).

```
# @update_ff body (counter decrement + pipeline shift + completion commit)
# Note: @update_ff reads CURRENT (old) registered values; writes produce next-cycle values.

# Non-pipelined down-counter
for fu in 0..NumFUs_c-1:
    if completionActive[fu] && !squash_match[fu]:        # squash takes priority (§3.6)
        if completionCounter[fu] == 0:
            # Registered counter is 0 this cycle -> fu_complete_valid fired (combinational).
            # Commit completion side-effects: clear active, self-clear unitBusy (round-1 C3).
            completionActive[fu]     ← 0
            unitBusy[fu]             ← 0                # non-pipelined: self-clear (C3)
        else:
            completionCounter[fu]    ← completionCounter[fu] - 1

# Pipelined shift-register pipeline
for fu in 0..NumFUs_c-1:
    if fu is pipelined and pipelinedPipeline[fu].tail_was_valid_this_cycle and !squash_match_tail[fu]:
        # Tail stage emitted fu_complete this cycle; invalidate tail (shift completes)
        pipelinedPipeline[fu].shift_advance()           # tail invalidated, head accepts new
```

```
# Combinational output (zero-detect on registered counter / shift-register tail valid)
# Non-pipelined:
fu_complete_valid[fu]            = completionActive[fu] && (completionCounter[fu] == 0) && !squash_match[fu]
fu_complete_seqnum               = completionSeqNum[fu]
fu_complete_squashed             = completionSquashed[fu]               # pyisa ADR 0002 (squashed bypass)
fu_complete_result_data          = completionResult[fu]                 # arrayed [MaxDestRegs]; don't-care if squashed
fu_complete_dest_count           = popcount(completionResult[fu].valid)
fu_complete_eff_addr             = completionEffAddr[fu]                # pyisa ADR 0002/0003 (Mem cluster)
fu_complete_fault_detect         = completionFaultDetect[fu]            # pyisa ADR 0002 (replaces ADR 0012 trap_detect)
fu_complete_fault_type           = completionFaultType[fu]              # pyisa ADR 0002/0003
fu_complete_branch_taken         = completionBranchTaken[fu]            # ADR 0012 + WriteBack H2
fu_complete_branch_mispredict    = completionBranchMispredict[fu]       # ADR 0012 + WriteBack H2
fu_complete_actual_target        = completionActualTarget[fu]           # ADR 0012 + WriteBack H2 (= Result.new_npc)
# fu_or_lsq_done_idx (CallerIfcCL to IQ, §1.9) — fires same cycle as fu_complete_valid:
fu_or_lsq_done_idx               = completionInstListIdx[fu]            # pyisa ADR 0002 (instList entry release)

# Pipelined:
fu_complete_valid[fu]            = pipelinedPipeline[fu].tail.valid && !squash_match_tail[fu]
fu_complete_seqnum               = pipelinedPipeline[fu].tail.seqnum
fu_complete_squashed             = pipelinedPipeline[fu].tail.squashed              # pyisa ADR 0002
fu_complete_result_data          = pipelinedPipeline[fu].tail.result_data
fu_complete_dest_count           = pipelinedPipeline[fu].tail.dest_count
fu_complete_eff_addr             = pipelinedPipeline[fu].tail.eff_addr              # pyisa ADR 0002/0003
fu_complete_fault_detect         = pipelinedPipeline[fu].tail.fault_detect          # pyisa ADR 0002
fu_complete_fault_type           = pipelinedPipeline[fu].tail.fault_type            # pyisa ADR 0002/0003
fu_complete_branch_taken         = pipelinedPipeline[fu].tail.branch_taken         # ADR 0012 + WriteBack H2
fu_complete_branch_mispredict    = pipelinedPipeline[fu].tail.branch_mispredict    # ADR 0012 + WriteBack H2
fu_complete_actual_target        = pipelinedPipeline[fu].tail.actual_target        # ADR 0012 + WriteBack H2
# fu_or_lsq_done_idx (CallerIfcCL to IQ, §1.9) — fires same cycle as fu_complete_valid:
fu_or_lsq_done_idx               = pipelinedPipeline[fu].tail.instList_idx         # pyisa ADR 0002

# 1-cycle (opLatency == 1): fu_complete_valid asserted at compute-latch cycle
# (combinational from pending_compute result — fires same cycle as fu_operand handoff).
# The fault_detect/fault_type/eff_addr/branch_*/squashed fields are sourced combinationally
# from pending_compute[slot] (which captured them via extract_results(result) at @update_once — §3.2).
# When pending_compute[slot].squashed=1, the result/metadata fields are don't-care.
fu_complete_squashed[slot]          = pending_compute[slot].squashed
fu_complete_eff_addr[slot]          = pending_compute[slot].eff_addr
fu_complete_fault_detect[slot]      = pending_compute[slot].fault_detect
fu_complete_fault_type[slot]        = pending_compute[slot].fault_type
fu_complete_branch_taken[slot]      = pending_compute[slot].branch_taken
fu_complete_branch_mispredict[slot] = pending_compute[slot].branch_mispredict
fu_complete_actual_target[slot]     = pending_compute[slot].actual_target
# fu_or_lsq_done_idx fires THIS cycle for 1-cycle ops (§1.9):
fu_or_lsq_done_idx                  = pending_compute[slot].inst_list_idx
```

> **`fu_or_lsq_done_idx` fires alongside `fu_complete_valid` (pyisa ADR 0002):** The `fu_or_lsq_done_idx` CallerIfcCL call to the IQ (§1.9) is dispatched in the SAME `@update_once` phase and SAME cycle as `fu_complete_valid`. It carries `completionInstListIdx[fu]` (non-pipelined) / `pipelinedPipeline[fu].tail.instList_idx` (pipelined) / `pending_compute[slot].inst_list_idx` (1-cycle). It is sent for BOTH normal completions AND squashed-bypass completions (so squashed instructions' instList entries are also released). This is distinct from `wb_wake_seqnum` (WriteBack → IQ), which carries a seqnum for dependency-graph wakeup — `fu_or_lsq_done_idx` carries an instList_idx for instList entry release only.

> **Completion timing contract (ADR 0002, N+opLatency):** `fu_complete_valid` fires at cycle `N + opLatency`, where **N is the compute-latch cycle** (the Execute cycle when `fu_operand` arrives from ReadOperand). The down-counter is loaded with `opLatency - 1` at the compute-latch edge (edge `N→N+1`, visible at `N+1`) and decrements each subsequent cycle in `@update_ff`, reaching 0 at cycle `N + opLatency`. For `opLatency == 1`, no counter is used and `fu_complete_valid` is asserted at N (the compute-latch cycle). The issue→execute pipeline gap (`issueToExecuteDelay`) is upstream of the FUPool's compute pipeline and does not affect the counter load.
>
> **Relationship to gem5:** gem5 schedules `FUCompletion` at `clockEdge(opLatency - 1)` (`inst_queue.cc:962-963`), firing at `N + opLatency - 1` (where N is gem5's issue cycle). The CL model fires one cycle later (`N + opLatency`) because the allocation+compute-latch commits at the **next** clock edge (per the CL convention in §1.1), so the counter does not begin decrementing until cycle `N+1`. This 1-cycle shift is a **deliberate CL adaptation** (see [ADR 0002](../changes/o3_execute/adr/0002-fupool-registered-completion.md)) — the registered down-counter is directly synthesizable, whereas gem5's event-fires-at-end-of-cycle semantics map awkwardly to RTL. The shift is transparent to WriteBack/IQ as long as they treat `fu_complete_valid` as the authoritative completion signal. An implementation that requires bit-exact gem5 timing may load the counter with `opLatency - 2` (for `opLatency ≥ 2`) instead, which yields fire at `N + opLatency - 1`.
>
> **[C3] FUPool owns the busy bit (no `freeUnitOnCompletion`):** On completion of a non-pipelined FU, the FUPool clears `unitBusy[fu]` itself in `@update_ff` (the `unitBusy[fu] ← 0` line above). The IQ does **NOT** call any `freeUnitOnCompletion` method — that interface is dropped (round-1 C3). For pipelined FUs (already freed at issue via `freeFU`), `unitBusy` was already cleared; the shift-register pipeline independently tracks the op to completion.
>
> **[C2/M3] `fu_complete_valid` gated by `!squash_match`:** Once `squash_match` is defined (§2.6), gating `fu_complete_valid` with `!squash_match[fu]` is free (one AND gate per FU, no extra comparator) and avoids spurious completions for squashed FUs. This aligns with the gem5 spec text and supersedes the round-1 "not gated" stance.

### 3.5 `squash_match` Method (Round-2 C2)

`squash_match(seqNum)` is a combinational predicate (round-2 C2 fix) used for eager-free on full-pipeline-flush. It returns True for an FU whose in-flight `completionSeqNum` is younger than the input `seqNum`.

```
# Combinational method (pure read of registered state)
def squash_match(fu, seqNum) -> bool:
    return completionActive[fu] && (completionSeqNum[fu] > seqNum)
```

> Used by: (a) the §3.4 completion loop gate (`!squash_match[fu]` — squash takes priority over completion commit), (b) the combinational `fu_complete_valid` output gate (§3.4, M3 — suppresses spurious completion for squashed FUs), and (c) the §3.6 squash eager-free loop (which uses a broader match expression covering both `completionActive` and `unitBusy && !completionActive` FUs). The method is a pure combinational function of registered state (`completionSeqNum`, `completionActive`, `pending_squash`) — no loops, no CAM. For `NumFUs_c > 16`, a truncated 16–20-bit `completionSeqNumTrunc[fu]` may be substituted for the comparison (§2.6).

### 3.6 Squash — Eager Free (CalleeIfcCL `squash` / `ic_squash`, `@update_once` + `@update_ff`)

> **Update (pyisa ADR 0002, 2026-07-23):** The eager-free mechanism described in this subsection is **superseded by the lazy squash model** as the primary squash path. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (Accepted), the IQ stores `squash_boundary[tid]` and marks instructions squashed at issue time via the `fu_operand_squashed` flag (§1.1); squashed instructions bypass `compute()` but still send `fu_complete` with `fu_complete_squashed=1` (the FU-bypass path, §3.2) so the wakeup chain completes and dependents can decrement `wbOutstanding`. The eager-free path here is retained as a **secondary** full-pipeline-flush resource-reclamation mechanism for in-flight FUs whose `completionSeqNum > ic_squash_seqnum` — it clears the down-counter / shift-register pipeline state for those FUs. The lazy squash model (issue-time check) is the primary mechanism; eager-free is an optimization for already-latched in-flight ops. The eager-free description below is retained as the pre-0002 model.

On full-pipeline-flush squash (from IEW Control via `ic_squash`, §1.7), all in-flight FUs younger than `ic_squash_seqnum` are eagerly freed: their `completionActive`/`completionCounter`/shift-register pipeline are cleared and `unitBusy` is cleared. The squash request is captured same-cycle (`pending_squash`); the state clears commit at the next clock edge (visible next cycle), consistent with the CL "state commits visible next cycle" rule (§1.1).

```
# @update_once body (combinational capture)
def squash(seqNum):
    pending_squash ← { valid:1, seqnum: seqNum }
```

```
# @update_ff body (step 1 of the §4.6 ordering; runs before counter logic and free-drain)
if pending_squash.valid:
    for fu in 0..NumFUs_c-1:
        match = (completionSeqNum[fu] > pending_squash.seqnum)
        if match && completionActive[fu]:
            # Non-pipelined in-flight: clear counter state + pyisa ADR 0002/0003 metadata, eager-free
            completionActive[fu]           ← 0
            completionCounter[fu]          ← 0
            completionResult[fu]           ← 0
            completionEffAddr[fu]          ← 0          # pyisa ADR 0002/0003
            completionFaultDetect[fu]      ← 0          # pyisa ADR 0002 (replaces ADR 0012 trap_detect)
            completionFaultType[fu]        ← 0          # pyisa ADR 0002/0003
            completionBranchTaken[fu]      ← 0          # ADR 0012 + WriteBack H2
            completionBranchMispredict[fu] ← 0          # ADR 0012 + WriteBack H2
            completionActualTarget[fu]     ← 0          # ADR 0012 + WriteBack H2
            completionSquashed[fu]         ← 0          # pyisa ADR 0002
            unitBusy[fu]                   ← 0          # eager free
        if match && fu is pipelined:
            # Pipelined: flush shift-register pipeline entries younger than squash seqnum
            pipelinedPipeline[fu].flush_younger(pending_squash.seqnum)
            if not pipelinedPipeline[fu].any_valid() && unitBusy[fu]:
                unitBusy[fu]         ← 0          # eager free if pipeline fully flushed
        elif match && unitBusy[fu] && !completionActive[fu] && not fu_is_pipelined_active(fu):
            # 1-cycle / pre-compute-latch FU of squashed inst, pending free
            unitBusy[fu]             ← 0          # eager free
    # Filter unitsToBeFreed AFTER the squash loop: drop entries whose unitBusy
    # is now 0 (eagerly freed); keep entries for non-squashed FUs still pending.
    unitsToBeFreed ← filter(fu => unitBusy[fu])
    pending_squash.valid ← 0
```

> **Same-cycle completion vs squash:** With `squash_match[fu]` defined (§2.6) gating both the §3.4 counter loop and the `fu_complete_valid` output (§3.4), a FU whose counter reaches zero in the same cycle as a matching squash does NOT assert `fu_complete_valid` and is NOT processed by the completion loop — it is solely handled by the squash eager-free. The IQ/WriteBack need not filter completions for squashed FUs in the squash cycle.
>
> **Within-`@update_ff` priority:** For FUs whose counter is at 0 and that also match the squash, the squash commit (step 1) and the completion commit (step 2) both clear `completionActive`/`unitBusy` (idempotent). The squash commit runs first so the completion-commit path sees the cleared state.
>
> **Why `filter` not `flush`:** A naive flush of `unitsToBeFreed` would discard pending frees for non-squashed pipelined/1-cycle FUs whose `unitBusy` is still 1, leaking them permanently. The filter preserves non-squashed entries.
>
> **Full flush:** Set `ic_squash_seqnum = 0` to free all active FUs (all in-flight seqnums are > 0).
>
> **Circular-queue pointers:** Not reset on squash (not required for correctness — freed FUs have `unitBusy=0` and will be found by the next `getUnit`). Head pointers are reset to 0 only on runtime reset (§8.1).
>
> **Scalability note:** The single-cycle squash loop performs `NumFUs_c` full-width `SeqNum` compares combinationally. For `NumFUs_c ≤ 16` this closes timing comfortably. For `NumFUs_c > 16`, the spec RECOMMENDS either (a) a 2-cycle squash (first cycle: compute `squash_match[]` and store in a register; second cycle: apply eager-free), or (b) a CAM-based squash with truncated 16–20-bit tags (§2.6). The 2-cycle squash delays squashed-FU visibility by one cycle (visible at N+2 instead of N+1) — WriteBack must account for this in its squash-handling latency.

### 3.7 NoNeedFU / NoCapableFU / NoFreeFU

| Condition | Constant | Detected by | IQ behavior |
|-----------|----------|-------------|-------------|
| `opClass == No_OpClass` | `NoNeedFU` | IQ (pre-check, never calls `getUnit`) | Skip FU allocation; instruction goes directly to execution |
| `!capabilityList[opClass]` | `NoCapableFU` | FUPool (in `getUnit`) | IQ sets `NoCapableFU` fault flag; panic at commit if not squashed (configuration error) |
| All capable FUs busy | `NoFreeFU` | FUPool (in `getUnit`) | IQ stalls issue for this op class this cycle; retry next cycle |

---

## 4. Timing

### 4.1 Allocation Path

| Event | Cycle | Layer |
|-------|-------|-------|
| IQ calls `getUnit(opClass, seqNum)` | N (Issue) | `@update_once` |
| FUPool returns `fu_alloc_fu_idx` + latency/pipelined | N | combinational |
| FUPool captures `pending_alloc[slot]` | N | `@update_once` |
| `unitBusy[fu]←1`, `completionSeqNum[fu]←seq`, RR pointer advanced | edge N→N+1 | `@update_ff` |
| ReadOperand hands off `fu_operand` (with `fu_idx`) | N+D (Execute) | `@update_once` (D = `issueToExecuteDelay`) |
| FUPool latches compute, dispatches pyisa, captures `pending_compute` | N+D | `@update_once` |
| Down-counter loaded / shift-register shifted, result latched | edge (N+D)→(N+D+1) | `@update_ff` |
| IQ calls `freeFU(fu)` for pipelined/1-cycle FU | N (Issue) | `@update_once` |
| `unitBusy[fu]←0` (end-of-cycle free) | edge N→N+1 | `@update_ff` |
| FU available for re-allocation | N+1 | — |

**Allocation is a same-cycle combinational operation; allocation state commits at the next clock edge.** A freed FU (via `freeFU` in cycle N) is NOT available for re-allocation until cycle N+1.

### 4.2 Phase B Compute Latency

| Event | Cycle | Notes |
|-------|-------|-------|
| `fu_operand` handoff (compute-latch) | N (Execute) | `@update_once`: pyisa dispatch + result latch into `pending_compute` |
| Down-counter loaded / shift-register head loaded | edge N→N+1 | `@update_ff` (visible at N+1) |
| Counter decrements / pipeline shifts | N+2, N+3, … | `@update_ff` each cycle |
| `fu_complete_valid` asserted | `N + opLatency` | combinational zero-detect (non-pipelined) / tail valid (pipelined) / same cycle (1-cycle) |
| Non-pipelined FU self-freed | edge (N+opLatency)→(N+opLatency+1) | `@update_ff` clears `unitBusy` (C3) |
| Pipelined FU freed | N (compute-latch cycle, via `freeFU` at issue) | via `freeFU` at issue; pipeline tracks op independently |

### 4.3 Operation Latency and Completion (ADR 0002, N+opLatency)

| `opLatency` | Counter load (at edge N→N+1) | Registered counter trace (per cycle) | `fu_complete_valid` |
|:---:|:---:|--------|:---:|
| 1 | none (no counter) | — | N (compute-latch cycle, combinational) |
| 2 | 1 | N+1: 1, N+2: 0 | N+2 |
| 3 | 2 | N+1: 2, N+2: 1, N+3: 0 | N+3 |
| 12 | 11 | N+1: 11, …, N+12: 0 | N+12 |

> Where N is the **compute-latch cycle** (Execute cycle, when `fu_operand` arrives). See §3.4 "Relationship to gem5" for the 1-cycle shift relative to gem5's `clockEdge(opLatency - 1)`.

### 4.4 End-of-Cycle Free (`processFreeUnits` equivalent)

In CL, the gem5 `processFreeUnits()` call is implicit in `@update_ff` at every clock edge: all `unitsToBeFreed` entries have `unitBusy` cleared as synchronous register writes. No external `fu_tick_valid` signal is needed — end-of-cycle free is a design invariant.

### 4.5 Squash Timing (Full Pipeline Flush)

| Event | Cycle | Notes |
|-------|-------|-------|
| IEW Control broadcasts `ic_squash_valid[tid]` | N | registered (`commitToIEWDelay`) |
| FUPool captures `pending_squash` | N | `@update_once` capture |
| FUPool clears `completionActive`/`unitBusy` for squashed FUs | edge N→N+1 | `@update_ff` (eager free) |
| Squashed FUs available for re-allocation | N+1 | — |
| `fu_complete_valid` for squashed FUs | suppressed (N onward) | `fu_complete_valid` gated by `!squash_match[fu]` (§3.4) — no spurious assertion; WriteBack need not filter |

### 4.6 Same-Cycle Event Arbitration

No FSM is needed — arbitration falls out of dataflow ordering in `@update_ff`. `@update_ff` reads CURRENT (old) registered values and produces next-cycle values, so within a single edge the writes must be ordered so the intended winner is written last.

| Simultaneous events | Order in `@update_ff` | Result |
|---------------------|----------------------|--------|
| Allocate + `freeFU` same FU (pipelined issue) | alloc commit (unitBusy←1), then free-drain (unitBusy←0) | FU busy in N, free in N+1 (pipelined free wins) |
| Allocate + squash matches the NEW FU | squash sees OLD seqnum (reads-old-values), so no same-edge match; `pending_squash.valid` is cleared this edge (§3.6) | No same-edge conflict: squash reads OLD `completionSeqNum`. The new FU runs to completion; **design contract:** the IQ MUST NOT issue and squash in the same cycle (squash is initiated by the backward bus with `commitToIEWDelay` latency, so issue and squash cannot coincide in a well-formed pipeline). |
| Completion (counter→0) + squash matches | squash commit before counter commit in `@update_ff` (idempotent clears); combinational `fu_complete_valid` gated by `!squash_match[fu]` | `fu_complete_valid` suppressed (no spurious assertion); FU freed by squash commit at edge N→N+1; `completionActive=0` from N+1 |
| `freeFU` enqueued + squash matches | squash eager-frees `unitBusy`; filter drops the pending entry | No double-free, no leak |

`@update_ff` evaluation order within one edge: **(0) allocation commit (`pending_alloc` → `unitBusy`/`completionSeqNum`/RR pointer) → (1) squash commit (`pending_squash` → eager-free + `unitsToBeFreed` filter) → (2) compute-latch commit (`pending_compute` → down-counter load / shift-register shift / result latch) → (3) counter decrement / pipeline shift / completion commit (`completionActive`/`completionCounter`/non-pipelined `unitBusy` clear) → (4) free enqueue/drain (`pending_free` → `unitsToBeFreed` → `unitBusy` clear)**.

Key ordering rationale:
- **(0) before (4):** For a pipelined FU allocated and freed in the same cycle, the alloc commit sets `unitBusy←1` then the free-drain clears `unitBusy←0` (last write wins) → FU correctly free in N+1.
- **(1) before (3):** Squash clears `completionActive` so the counter logic in (3) skips squashed FUs (no spurious completion commit). Also gates `fu_complete_valid` via `squash_match`.
- **(1) before (4):** The `unitsToBeFreed` filter in (1) drops eagerly-freed entries before the free-drain in (4) processes them (no double-free).
- **Squash reads OLD `completionSeqNum`:** A freshly-allocated FU (whose `completionSeqNum` is written in step 0) is NOT matched by squash in the same edge (squash reads the old seqnum). It becomes matchable the following edge if still younger than the squash point.

---

## 5. Major Data Flows

### 5.1 Issue → Allocate → Compute → Complete → WriteBack

```
IQ.select() -> getUnit(cluster, opClass, seqNum)         [cycle N (Issue), @update_once]
    -> FUPool returns fu_idx, fu_actual_latency, fu_alloc_fu_pipelined
    -> pending_alloc captured
    |
    |  if pipelined or opLatency==1:
    |     IQ calls freeFU(fu_idx)                         [cycle N (Issue), @update_once]
    |     -> pending_free captured
    |
    v
@update_ff at edge N->N+1:
    unitBusy[fu]=1, completionSeqNum[fu]=seq,
    (if pipelined/1-cycle: unitBusy[fu] cleared by free-drain same edge)
    |
    v
ReadOperand Phase A (cycle N+1 .. N+D):
    rf_read_req -> rf_read_data -> package_operands
    |
    v
ReadOperand FUPool handoff (cycle N+D (Execute)):
    fu_operand_valid + fu_operand_data[MaxSrcRegs] + fu_op_class +
    fu_inst_seqnum + fu_dest_count + fu_fu_idx +
    fu_operand_squashed + fu_operand_inst_list_idx          (pyisa ADR 0002)
    -> ro_inst_issued to WriteBack (in-flight table insert)
    |
    v
FUPool Phase B compute (cycle N+D, @update_once):
    if fu_operand_squashed:                                  [pyisa ADR 0002 squashed bypass]
        SKIP inst.compute(operands)                          (no actual computation)
        SKIP extract_results(result)                         (no result extraction)
        squashed=1 latched; result/metadata fields don't-care
    else:                                                    [normal path, pyisa ADR 0002/0003]
        result   = inst.compute(operands)                    [direct call, NO registry — ADR 0006/ADR 0012]
        extracted= extract_results(result)                   [per-category extractor, pyisa ADR 0003]
        -> arrayed result_data[MaxDestRegs] packaged from extracted.dest_vals
    -> pending_compute captured (includes inst_list_idx, squashed,
       eff_addr/fault_detect/fault_type/branch_*/actual_target from extract_results)
    |
    v
@update_ff at edge (N+D)->(N+D+1):
    (non-pipelined: completionActive=1, completionCounter=opLatency-1,
                    completionResult=result, completionInstListIdx/CompletionSquashed/
                    completionEffAddr/completionFaultDetect/completionFaultType/
                    branch_*/actualTarget latched)
    (pipelined: pipelinedPipeline[fu].shift_in(result + instList_idx + squashed +
                 eff_addr + fault_detect + fault_type + branch_*))
    |
    v
cycles N+D+2 .. N+D+opLatency-1:  counter-- / pipeline shift  [@update_ff each cycle]
    |
    v
cycle N+D+opLatency:  completionCounter[fu]==0 (registered) / pipeline tail valid
    -> fu_complete_valid=1, fu_complete_seqnum=completionSeqNum[fu],
       fu_complete_squashed=completionSquashed[fu]           (pyisa ADR 0002)
       fu_complete_result_data[MaxDestRegs]=completionResult[fu] / pipeline tail,
       fu_complete_eff_addr / fu_complete_fault_detect / fu_complete_fault_type   (pyisa ADR 0002/0003)
       fu_complete_branch_taken / fu_complete_branch_mispredict /
       fu_complete_actual_target (ADR 0012 + WriteBack H2)
    -> fu_or_lsq_done_idx=completionInstListIdx[fu] to IQ    (pyisa ADR 0002, instList release — §1.9)
    -> ro_inst_executed to WriteBack
    -> WriteBack CAMs in-flight table:
       if fu_complete_squashed: skip PhysRegFile write, still call wakeDependents
       else: write PhysRegFile, signal IQ (wb_wake_seqnum);
       forwards fault_detect/fault_type + branch metadata to IEWControl
       (fault/trap at Commit via op_class, mispredict squash)
    |
    v
@update_ff at edge (N+D+opLatency)->(N+D+opLatency+1):
    if non-pipelined: unitBusy[fu]=0 (FUPool self-clear, C3)
    completionActive[fu]=0
```

> **Single completion output port to WriteBack (ADR 0009) + done signal to IQ (pyisa ADR 0002):** FUPool→WriteBack (`fu_complete`) for result writeback + wakeup; FUPool→IQ (`fu_or_lsq_done_idx`) for instList entry release. WriteBack CAMs its in-flight table for `fu_complete_seqnum`, writes `fu_complete_result_data[MaxDestRegs]` to PhysRegFile (all valid dests in one Phase C cycle, SKIPPED if `fu_complete_squashed=1`), then signals IQ via `wb_wake_seqnum` for `wakeDependents` (CALLED even for squashed completions). FUPool stores `seqnum` (for completion routing/squash matching) + `instList_idx` (for `fu_or_lsq_done_idx`). The two IQ-bound signals are distinct: `wb_wake_seqnum` (from WriteBack) carries a seqnum for dependency-graph wakeup; `fu_or_lsq_done_idx` (from FUPool) carries an instList_idx for instList entry release. The extra hop (FUPool→WriteBack→IQ for wakeup) is invisible at cycle-level: WriteBack processes completion and signals IQ in the same `@update_once` phase; `fu_or_lsq_done_idx` fires directly FUPool→IQ in the same cycle.

### 5.2 Squash Flow (Full Pipeline Flush)

```
IEW Control broadcasts ic_squash_valid[tid]              [cycle N, registered]
    -> FUPool captures pending_squash                    [cycle N, @update_once]
    |
    v
@update_ff at edge N->N+1:
    for each fu with completionSeqNum[fu] > ic_squash_seqnum:
        completionActive[fu]=0, completionCounter[fu]=0, completionResult[fu]=0
        completionEffAddr[fu]=0, completionFaultDetect[fu]=0, completionFaultType[fu]=0,
        completionBranchTaken[fu]=0, completionBranchMispredict[fu]=0,
        completionActualTarget[fu]=0, completionSquashed[fu]=0   (pyisa ADR 0002/0003 metadata)
        unitBusy[fu]=0                                    (eager free, non-pipelined)
        pipelinedPipeline[fu].flush_younger(ic_squash_seqnum)  (pipelined — flushes fault/eff_addr/branch_*/squashed per stage)
    unitsToBeFreed <- filter(unitBusy)                    (drop eagerly-freed)
    |
    v
cycle N+1: squashed FUs visible as free to getUnit()
           (fu_complete_valid suppressed by !squash_match[fu];
            completionActive=0 so no further fu_complete_valid for non-pipelined;
            pipeline flushed so no further fu_complete_valid for pipelined)
```

> **Per-thread squash (SMT):** IEW Control does NOT assert `ic_squash_valid` to FUPool. Completion counters/pipelines fire normally; WriteBack filters completions for squashed instructions (matches gem5 C++ `isSquashedInIQ()` behavior). This preserves thread isolation at the cost of delayed FU freeing.

---

## 6. Cluster Reference (ADR 0008)

The 5 separated cluster FUPools. Each cluster has dedicated FUs, its own pyisa dispatch table (§2.4), round-robin queues (§2.3), and completion state (§2.5). The cluster for an opClass is determined by a static `opClass → cluster` mapping populated at construction.

| Cluster | OpClasses | Dedicated FUs | Dispatch table scope | Notes |
|---------|-----------|---------------|----------------------|-------|
| **Int** | IntAlu, IntMult, IntDiv, IprAccess, system | IntALU, IntMult, IntDiv | Int opClasses only | Integer ALU/mult/div + IPR/system |
| **Float** | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | FPMult, FPAdd, FPDiv | Float opClasses only | Floating-point add/cmp/mult/div/sqrt/cvt |
| **Branch** | branch, jump, return, call, trap | BranchFU | Branch opClasses only | Branch/jump/return/call/trap resolution; mispredict routes to IEW Control via WriteBack |
| **Vector** | VecALU, VecMult, etc. | VecALU, VecMult | Vector opClasses only | Vector ALU/mult |
| **Mem** | MemRead, MemWrite (address calc only) | AddressCalcFU | Mem opClasses only | Effective-address calc only (Phase B for mem); D-cache access via LSQ (Phase B2) |

> **Cross-queue age arbiter (ADR 0008):** A 5-way cross-queue age arbiter (in the IQ, see [IQ_Block_Spec.md](IQ_Block_Spec.md)) selects globally-oldest across all 5 cluster IQs up to `IssueWidth` per cycle. Each cluster independently allocates its own FUs — no `claimed[]` mask is needed (clusters are independent, no same-cycle same-op-class contention across clusters). Within-cluster same-cycle multi-alloc uses the per-cluster free-list bitmap + priority encoder (§3.1).

> **No FU sharing across clusters (area cost):** A quiet period for IntALU cannot use idle FPMult. This is an area cost for simpler arbitration (ADR 0008 trade-off). gem5 C++ deviation: this is a major departure from gem5's unified model.

> **Cluster → register-class write mapping (ADR 0010 — Per-class WritePorts):** Each cluster writes a fixed set of register classes; this mapping drives the PhysRegFile per-class `WritePorts` derivation in [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md). FUPool itself does not constrain `WritePorts` — it produces arrayed `fu_complete_result_data[MaxDestRegs]` per completion slot; WriteBack applies the per-class write routing.
>
> | Class | Writing Clusters | `WritePorts` (ADR 0010) |
> |-------|------------------|-------------------------|
> | IntReg | Int, Branch, Mem | `min(WritebackWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem)` |
> | FloatReg | Float, Mem | `min(WritebackWidth, IssueWidth_Float + IssueWidth_Mem)` |
> | VecReg | Vector, Mem | `min(WritebackWidth, IssueWidth_Vector + IssueWidth_Mem)` |
> | CCReg | Int, Float | `min(WritebackWidth, IssueWidth_Int + IssueWidth_Float)` (0 for RISC-V) |
> | VecElem | Vector | `min(WritebackWidth, IssueWidth_Vector)` |
> | VecPred | Vector | `min(WritebackWidth, IssueWidth_Vector)` |
> | Mat | Vector | `min(WritebackWidth, IssueWidth_Vector)` |
>
> See [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md) for the full derivation and the WriteBack→PhysRegFile per-class crossbar. The Mem cluster writes IntReg/FloatReg/VecReg because the AddressCalcFU produces the effective address into the architectural register file (the LSQ independently writes memory, not register classes).

---

## 7. Control FSM States (Per-FU)

Each FU has an implicit lifecycle derived from `unitBusy` and `completionActive` (non-pipelined) or the shift-register pipeline valid bits (pipelined). No explicit FSM register is required — the bits encode the state.

```
                  getUnit() commit
   FREE ─────────────────────────────> ALLOCATED
    ^                                     |
    |              ┌──────────────────────┴──────────────────────┐
    |   pipelined / opLatency==1              non-pipelined, opLatency>1
    |   freeFU() captured same cycle          (compute-latch loads counter)
    |              │                                        │
    |              ▼                                        ▼
    |       DEFERRED_FREE                           EXECUTING
    |   (unitBusy=1, in                              (unitBusy=1,
    |    unitsToBeFreed)                              completionActive=1,
    |              │                                   counter decrementing)
    |   @update_ff drain                              │
    |   unitBusy<-0                                   │ counter==0 (N+opLatency)
    |              │                                   │ fu_complete_valid (gated by !squash_match)
    |              ▼                                   ▼
    └──────── < INTERNAL_FREE  (non-pipelined: FUPool self-clears unitBusy at completion, C3)
              (next cycle FREE)

   Pipelined FU (opLatency>1): ALLOCATED -> (freeFU at issue) -> DEFERRED_FREE -> FREE
       while shift-register pipeline independently tracks in-flight op(s):
       shift_in at compute-latch -> shift each cycle -> tail valid = fu_complete -> shift_advance
```

| State | Encoding | Description |
|-------|----------|-------------|
| `FREE` | (unitBusy=0, no pipeline valid) | Available for allocation |
| `ALLOCATED` | (claimed by priority-encoder, unitBusy=0 pre-commit) | **Combinational-only state** in `@update_once`: a `getUnit` call has selected this FU this cycle but `@update_ff` has not yet committed. NOT observable as `(unitBusy, completionActive)` — those registers still read as `FREE` until the edge. Transitions to `DEFERRED_FREE` (pipelined/1-cycle) or `EXECUTING` (non-pipelined multi-cycle, after compute-latch) at the next `@update_ff` edge |
| `DEFERRED_FREE` | (unitBusy=1, completionActive=0) + in `unitsToBeFreed` | Post-`@update_ff`-commit state for pipelined/1-cycle FUs. Visible as busy to `getUnit` for the rest of the current cycle. The shift-register pipeline (pipelined) independently holds in-flight op(s) through completion |
| `EXECUTING` | (unitBusy=1, completionActive=1) | Non-pipelined FU with active completion counter (reachable only for non-pipelined multi-cycle FUs after compute-latch) |
| `INTERNAL_FREE` | transient | Non-pipelined FU completion fires; `@update_ff` self-clears `unitBusy` and `completionActive` (transitions to `FREE` next cycle, C3) |

> **Squash override:** Any non-`FREE` state transitions to `FREE` immediately on a matching squash (eager free in `@update_ff`). For pipelined FUs, the shift-register pipeline is flushed of younger entries.

> **Pipelined FU note:** `EXECUTING (1,1)` is reachable only for non-pipelined multi-cycle FUs. Pipelined multi-cycle FUs follow the `DEFERRED_FREE` path (freed at issue via `freeFU`); their in-flight ops are tracked by the shift-register pipeline's per-stage valid bits, not by `completionActive`.

---

## 8. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `NumClusters` | 5 | Number of separated FU clusters (Int, Float, Branch, Vector, Mem) — ADR 0008 |
| `NumFUs_c` | per-cluster (e.g., Int=3, Float=3, Branch=1, Vector=2, Mem=1) | FU instances in cluster `c` = Σ `FUDesc.count` over cluster `c`'s `FUList` |
| `NumClusterOpClasses_c` | per-cluster | Size of the cluster's op-class subset; indexes `capabilityList`/`fuPerCapList`/`maxOpLatencies` for cluster `c` (NO `dispatch_table` per pyisa ADR 0002 — `inst.compute(operands)` is called directly) |
| `Num_OpClasses` | ISA-dependent (~80 for ARM) | Total size of `OpClass` enum (across all clusters) |
| `OpClassWidth` | `ceil(log2(Num_OpClasses))` | Width of `fu_alloc_op_class`, `fu_op_class` |
| `FUIdxWidth` | `ceil(log2(NumFUs_c))` | Width of FU index (per-cluster; the global FU index adds a cluster tag if a unified index is needed) |
| `LatencyWidth` | `ceil(log2(max(maxOpLatencies[c]) + 1))` | Width of `completionCounter`, `fu_op_latency`, `fu_actual_latency`, and `fuDesc[i][j].opLatency` ROM entries (typically 4–6 bits). Sized to accommodate both the completion counter (range 0..maxLat−1) and the latency outputs/ROM entries (range 1..maxLat), requiring `ceil(log2(maxLat+1))` bits. This is a CL-specific choice for a shared width parameter; the gem5 spec's `ceil(log2(maxLat))` is correct for a counter-only width and is not an undercount. A design that uses separate widths for counters and latency outputs may use `ceil(log2(maxLat))` for the counter. **Positive CL improvement over gem5** (shared-width parameterization). |
| `FUQueueDepth_c` | `NumFUs_c` | Depth of each per-op-class circular queue in cluster `c` (uniform) |
| `IssueWidth_c` | per-cluster (≤ `IssueWidth`) | Max instructions issued/cycle to cluster `c`; drives parallel allocation ports and `CompletionWidth_c` |
| `IssueWidth` | 2–4 | Global max instructions issued/cycle (cross-queue arbiter select width) |
| `CompletionWidth_c` | `Min(IssueWidth_c, NumFUs_c)` | Completion output slots per cycle per cluster |
| `SeqNumWidth` | 48–64 | Width of `fu_alloc_inst_seqnum`, `fu_inst_seqnum`, `fu_complete_seqnum`, `completionSeqNum[fu]` |
| `maxOpLatencies[c][opClass]` | 1–32 | Per-cluster per-op-class max latency (derived from cluster `c`'s `FUList`) |
| `MaxSrcRegs` | compile-time (3–4, ISA-dependent) | Max source registers per instruction — sizes `fu_operand_data[MaxSrcRegs]` |
| `MaxDestRegs` | compile-time (2–4, ISA-dependent) | Max destination registers — sizes `fu_complete_result_data[MaxDestRegs]` (arrayed, ADR 0006 D6) |
| `MaxWidth` | compile-time | Max pipeline width; bounds the number of `fu_operand` slots |
| `MaxThreads` | 1 | Hardware threads sharing the cluster pools |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (gap between `getUnit` allocation and `fu_operand` compute-latch) |
| `NumFUs` | Σ `NumFUs_c` | Total FU instances across all clusters (informational; per-cluster widths use `NumFUs_c`) |

**Per-FU configuration entries (from `FUDesc`/`OpDesc` at construction):**

| Parameter | Description | Example |
|-----------|-------------|---------|
| `FUDesc.count` | Number of identical FU instances in the cluster | 2 (e.g., 2 integer ALUs) |
| `OpDesc.opClass` | Operation class supported (within the cluster's scope) | `IntAluOp`, `FloatMultOp`, `MemReadOp` |
| `OpDesc.opLat` | Operation latency in cycles | 1 (ALU), 3 (mult), 12 (div) |
| `OpDesc.pipelined` | Whether the FU is pipelined for this op class | `true` (ALU), `false` (divider) |

### 8.1 Reset Values

| State | Reset value |
|-------|-------------|
| `unitBusy[c][0..NumFUs_c-1]` | all 0 |
| `unitsToBeFreed` (per cluster) | empty |
| `completionCounter[c][0..NumFUs_c-1]` | all 0 |
| `completionActive[c][0..NumFUs_c-1]` | all 0 |
| `completionSeqNum[c][0..NumFUs_c-1]` | all 0 |
| `completionResult[c][0..NumFUs_c-1]` | all 0 |
| `completionInstListIdx[c][0..NumFUs_c-1]` | all 0 (pyisa ADR 0002 — instList entry index carried on `fu_or_lsq_done_idx` at completion) |
| `completionSquashed[c][0..NumFUs_c-1]` | all 0 (pyisa ADR 0002 — squashed-bypass flag, drives `fu_complete_squashed`) |
| `completionEffAddr[c][0..NumFUs_c-1]` | all 0 (pyisa ADR 0002/0003 — Mem cluster only; don't-care when `completionSquashed[fu]=1`) |
| `completionFaultDetect[c][0..NumFUs_c-1]` | all 0 (pyisa ADR 0002, replaces ADR 0012 `completionTrapDetect` — operand-dependent fault bit; don't-care when `completionSquashed[fu]=1`) |
| `completionFaultType[c][0..NumFUs_c-1]` | all 0 (pyisa ADR 0002/0003 — operand-dependent fault type enum; don't-care when `completionSquashed[fu]=1`) |
| `completionBranchTaken[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2; don't-care when `completionSquashed[fu]=1`) |
| `completionBranchMispredict[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2; don't-care when `completionSquashed[fu]=1`) |
| `completionActualTarget[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2; don't-care when `completionSquashed[fu]=1`) |
| `pipelinedPipeline[c][fu]` (all stages, incl. per-stage `inst_list_idx`/`squashed`/`eff_addr`/`fault_detect`/`fault_type`/`branch_*`/`actual_target`) | all invalid (metadata fields don't-care when `valid=0`) |
| `fuPerCapList[c][opClass].idx` | all 0 (head pointers) |
| `pending_alloc/pending_free/pending_compute/pending_squash` | all invalid |
| `capabilityList`, `maxOpLatencies`, `pipelined`, `fuPerCapList[c][opClass].funcUnitsIdx/size`, `fuDesc` | construction-time constants (not reset). NO `dispatch_table` per pyisa ADR 0002 — `inst.compute(operands)` is called directly on the Instruction object; the per-category `extract_results` extractor dispatch (`_RESULT_EXTRACTOR_DISPATCH`) is imported as a module-level dict from pyisa, not constructed per-cluster |

### 8.2 Construction (elaboration, not `@update_ff`)

```
# Construction-time population of per-cluster state from FUDesc/OpDesc
# (mirrors gem5 fu_pool.cc:85-154, adapted for separated clusters)
for cluster c in {Int, Float, Branch, Vector, Mem}:
    numFU_c = 0
    for FUDesc i in c.FUList:
        if i.number == 0: continue
        for OpDesc j in i.opDescList:
            capabilityList_c[j.opClass] = 1
            for k in 0..i.number-1:
                fuPerCapList_c[j.opClass].funcUnitsIdx.append(numFU_c + k)
                fuPerCapList_c[j.opClass].size += 1
            for k in 0..i.number-1:
                fuDesc_c[numFU_c + k][j.opClass] = { supported:1, opLatency: j.opLat, pipelined: j.pipelined }
            if j.opLat > maxOpLatencies_c[j.opClass]: maxOpLatencies_c[j.opClass] = j.opLat
            if !j.pipelined: pipelined_c[j.opClass] = 0
            # NO dispatch_table population per pyisa ADR 0002 — inst.compute(operands) is
            # called directly on the pyisa Instruction object (the method lives on the object).
            # The per-category extract_results extractor dispatch (_RESULT_EXTRACTOR_DISPATCH,
            # pyisa ADR 0003) is imported as a module-level dict from pyisa, not built per-cluster.
        numFU_c += i.number
    NumFUs_c = numFU_c
# All other state (unitBusy, completionCounter, completionFaultDetect/completionFaultType/completionEffAddr/completionSquashed/completionInstListIdx/branch_*, etc.) per §8.1 reset values.
```

> `pipelined_c[]` initialized to all-1 per `fu_pool.cc:93` (`pipelined.fill(true)`). Per pyisa ADR 0002, there is **NO per-cluster `dispatch_table`** — FUPool calls `inst.compute(operands)` directly on the pyisa Instruction object (pure `compute()` per ADR 0012 for all categories, including CSR/FENCE/AMO/LR-SC/ZCMP_*/PSEUDO_OP/VSETVL/VEC_*; no monolithic-fallback wrapper, no `DynInst`/`ExecContext`). The per-category `extract_results(result)` extractor dispatch (`_RESULT_EXTRACTOR_DISPATCH`, pyisa ADR 0003) is imported as a module-level dict from `phase_executor.py`, not constructed per-cluster.

---

## 9. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| **FU allocation read** (`getUnit`) | `@update_once` — combinational read of `unitBusy` + free-list bitmap + priority encoder; returns fu_idx + metadata same cycle; captures `pending_alloc` |
| **Phase B compute dispatch** (`fu_operand` handoff, pyisa `compute()`) | `@update_once` — combinational pyisa `compute_func` dispatch + result + ADR 0012 metadata packaging into `pending_compute` |
| **FU free capture** (`freeFU`) | `@update_once` — captures `pending_free` |
| **Squash capture** (`squash`/`ic_squash`) | `@update_once` — captures `pending_squash` |
| **`squash_match`** | `@update_once` (pure combinational read of `completionSeqNum`/`completionActive`/`pending_squash`) |
| **Allocation commit** (`pending_alloc` → `unitBusy`/`completionSeqNum`/RR pointer) | `@update_ff` (Layer 5 state commit) |
| **Compute-latch commit** (`pending_compute` → down-counter load / shift-register shift / result + fault + branch metadata latch) | `@update_ff` (Layer 5 state commit) — latches `completionResult`/`completionInstListIdx`/`completionSquashed`/`completionEffAddr`/`completionFaultDetect`/`completionFaultType`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget` (non-pipelined) or shifts them into the pipeline head (pipelined), per pyisa ADR 0002/0003 (refines ADR 0012 + WriteBack H2) |
| **Completion counter decrement / pipeline shift** | `@update_ff` (Layer 5 state commit) |
| **`unitBusy` self-clear on completion** (non-pipelined, round-1 C3) | `@update_ff` — FUPool owns the busy bit; clears `unitBusy[fu]` itself at completion (no `freeUnitOnCompletion` call from IQ) |
| **End-of-cycle free drain** (`unitsToBeFreed`) | `@update_ff` (Layer 5 state commit) |
| **Squash eager-free commit** | `@update_ff` (Layer 5 state commit) — clears `completionActive`/`completionCounter`/`completionResult`/`completionInstListIdx`/`completionSquashed`/`completionEffAddr`/`completionFaultDetect`/`completionFaultType`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`/`unitBusy` + flushes pipeline (incl. per-stage metadata) for matching FUs |
| **Combinational outputs** (`fu_complete_*` incl. `fault_detect`/`fault_type`/`squashed`/`eff_addr`/`branch_*`, `ro_inst_executed_*`, `fu_or_lsq_done_idx`) | `@update_once` (Layer 4) — combinational zero-detect (non-pipelined) / tail valid (pipelined) / same-cycle (1-cycle), gated by `!squash_match`. Emits pyisa ADR 0002/0003 fault + branch metadata + squashed flag alongside `result_data`; emits `fu_or_lsq_done_idx` to IQ for instList entry release (fires alongside `fu_complete_valid`, both normal and squashed-bypass paths) |
| **Caller interface calls to WriteBack** (`fu_complete`, `ro_inst_executed`) and to IQ (`fu_or_lsq_done_idx`) | `@update_once` (Layer 4) — combinational dispatch to WriteBack (single completion output port, ADR 0009) and to IQ (instList release, pyisa ADR 0002). WriteBack forwards `fault_detect`/`fault_type` → IEWControl → Commit (operand-dependent fault handling; unconditional trap TYPE comes from `op_class` read by Commit directly from the Instruction object) and branch metadata → IEWControl (mispredict squash, WriteBack H2) |
| **`@update_ff` runs BEFORE `@update_once`** | No interface calls inside `@update_ff` (PyMTL3 rule) |
| **Reset** | `s.reset` (implicit PyMTL3 power-on reset) clears `unitBusy`, `completionActive`, `completionCounter`, `completionResult`, `completionInstListIdx`/`completionSquashed`/`completionEffAddr`/`completionFaultDetect`/`completionFaultType`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`, pipeline valids, `pending_*` per §8.1. Head pointers reset to 0. No explicit reset signal is exposed — FUPool has no FSM state to reset beyond the per-FU registers and pipelines |

> FUPool is a **datapath block** (sibling of ReadOperand, LSQ, WriteBack; child of O3 Execution block, NOT a child of IEW). It makes no control decisions — squash/drain control is IEW Control's responsibility (consumed via `ic_squash`/`ic_drain`). FUPool only consumes control directives from IEW Control and produces completion datapath to WriteBack. Per ADR 0006, FUPool owns Phase B compute (calls `inst.compute(operands)` directly per pyisa ADR 0002 — no `opClass → compute_func` registry, no `DynInst`/`ExecContext`/`monolithic` flag; pure `compute()` per ADR 0012 for all categories); per ADR 0008, it is partitioned into 5 separated cluster FUPools; per ADR 0009, its single completion output port routes to WriteBack (not directly to IQ for wakeup — that's via WriteBack → IQ `wb_wake_seqnum`); per pyisa ADR 0002, a separate `fu_or_lsq_done_idx` CallerIfcCL to the IQ releases the instList entry at completion (instList lifecycle, NOT wakeup). Per pyisa ADR 0002/0003 (refining ADR 0012), the `fu_complete` payload carries `fault_detect`/`fault_type` (operand-dependent faults from `compute()`) + `squashed` (bypass flag) + branch metadata, deferred to Commit/IEWControl via WriteBack; unconditional trap TYPE comes from `op_class` (read by Commit directly from the Instruction object, NOT a Bits wire on `fu_complete`).
