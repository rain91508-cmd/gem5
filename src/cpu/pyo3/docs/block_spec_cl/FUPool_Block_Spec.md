# FUPool Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block)
> **Architectural ADRs:** [ADR 0002 — N+opLatency registered completion](../changes/o3_execute/adr/0002-fupool-registered-completion.md), [ADR 0006 — FUPool owns Phase B compute](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0008 — Separated IQ + FU clusters](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md), [ADR 0009 — FUPool completion routing via WriteBack](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), [ADR 0010 — Per-class WritePorts](../changes/o3_execute/adr/0010-per-class-writeports.md), [ADR 0012 — Pure compute() for all FU ops, trap at Commit](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **gem5 reference:** `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`, `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`

The FUPool (Functional Unit Pool) is the **Phase B compute owner** of the O3 execution datapath. It is a datapath sibling of ReadOperand (Phase A), LSQ (Phase B2), and WriteBack (Phase C), and a child of the O3 Execution block — **not** a child of IEW (per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md)). Per [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), FUPool accepts operand data + opClass from ReadOperand, executes via a static **pyisa dispatch table** (`opClass → compute_func`, pure `compute()` per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) — no `DynInst`/`ExecContext`/`monolithic` flag on the interface), and produces **arrayed result data** `result_data[MaxDestRegs]` at `N+opLatency`. FUPool owns Phase B **only** — Phase A (operand read) is in ReadOperand, Phase C (writeback) is in WriteBack. FUPool has **no interface to the PhysRegFile**.

Per [ADR 0008](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md), the FUPool is restructured into **5 separated cluster FUPools** (Int, Float, Branch, Vector, Mem), each with its own dedicated FUs and its own pyisa dispatch table scoped to its op classes. The clusters are independent — there is no capability matrix and no `claimed[]` mask (cross-cluster same-cycle same-op-class contention cannot occur). Per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), FUPool has a **single completion output port** that routes to WriteBack (not directly to the IQ): `fu_complete_valid + fu_complete_seqnum + fu_complete_result_data[MaxDestRegs]`. WriteBack CAMs its in-flight table, writes to PhysRegFile, and signals the IQ via `wb_wake_seqnum`. FUPool stores **only `seqnum`** (already needed for squash matching) — no `iq_idx`.

The FUPool provides these operations:

- **`getUnit(cluster, opClass, seqNum)`** — Allocate a free FU within the requested cluster that supports `opClass`. Returns the FU index plus per-FU latency/pipelined metadata, or `NoCapableFU`/`NoFreeFU`. Called by the IQ at issue time.
- **`freeFU(cluster, fu_idx)`** — Schedule an FU for release at end-of-cycle (used for pipelined FUs and 1-cycle ops at issue time; non-pipelined FU frees are self-managed by FUPool on completion, round-1 C3).
- **Phase B compute** — On `fu_operand` handoff from ReadOperand, FUPool latches the request into the allocated FU's datapath, looks up `compute_func = dispatch_table[opClass]`, calls `compute_func(operand_data) → Result` (pure `compute()`, per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) — no `DynInst`/`ExecContext`/`monolithic` flag on the interface), and tracks the op to completion. The `Result` dataclass carries `result_data[MaxDestRegs]` plus the `trap_detect`/branch-metadata bits emitted on `fu_complete` (§1.2).
- **Completion signaling** — Assert `fu_complete_valid` with the owning instruction's `seqnum` + arrayed `result_data[MaxDestRegs]` when the per-FU down-counter (non-pipelined) or shift-register pipeline (pipelined) reaches completion.
- **`squash_match(seqNum)`** — Combinational predicate (round-2 C2): returns True for an FU whose in-flight `completionSeqNum` is younger than `seqNum`. Used for eager-free on full-pipeline-flush.
- **`squash(seqNum)`** — Eager-free all in-flight FUs whose owning instruction is younger than `seqNum` (full-pipeline-flush only; see §3.6 and §5.2).

The FUPool is **thread-agnostic** — thread arbitration is implicit in the per-cluster IQ's age-based scheduling and the cross-queue age arbiter (see [IQ_Block_Spec.md](IQ_Block_Spec.md)). The `opClass` used to index the dispatch table comes from pyisa decode (top-level spec §2.1, §3.2).

### 1.1 CL Modeling Conventions

| Convention | Application to FUPool |
|-----------|----------------------|
| `CalleeIfcCL` (method-based, called by IQ/ReadOperand/IEW Control) | `getUnit`, `freeFU`, `squash` (from IQ/IEW Control); `fu_operand` handoff from ReadOperand |
| `CallerIfcCL` (method-based, FUPool calls consumers) | `fu_complete` + `ro_inst_executed` to WriteBack — FUPool is the caller |
| `@update_once` (combinational interface body) | `getUnit` reads `unitBusy`/`dispatch_table`/round-robin state and returns fu_idx + metadata; `fu_operand` latches the compute request + dispatches pyisa `compute()` combinationally (ADR 0012); `freeFU`/`squash` capture requests into `pending_*` buffers; `squash_match` is a pure combinational read of registered `completionSeqNum`/`completionActive` |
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
| `fu_op_class[MaxWidth]` | OpClassWidth | RO → FUPool | Instruction opClass — indexes the cluster's pyisa dispatch table (§2.4, §3.2) |
| `fu_inst_seqnum[MaxWidth]` | SeqNumWidth | RO → FUPool | Instruction seqNum — FUPool stores it in `completionSeqNum[fu]` for completion routing to WriteBack (ADR 0009) and squash matching |
| `fu_dest_count[MaxWidth]` | log2(MaxDestRegs+1) | RO → FUPool | Number of valid destination registers — sizes the arrayed result interface (`fu_complete_result_data[MaxDestRegs]`, ADR 0006 D6) |
| `fu_fu_idx[MaxWidth]` | FUIdxWidth | RO → FUPool | FU index (carried through from `iq_issue_fu_idx`) — identifies the allocated FU for the compute dispatch; correlates the issue-time `getUnit` allocation with the Execute-time compute request |

> The handoff is combinational in the Execute cycle. FUPool latches the request into the FU's datapath, dispatches `compute_func = dispatch_table[opClass]` (pure `compute()`, ADR 0012), and produces `fu_complete_result_data[MaxDestRegs]` at `N+opLatency` where N is the **compute-latch cycle** (ADR 0002, see §4.3). ReadOperand does **not** wait for FUPool completion — completion routes FUPool→WriteBack (ADR 0009), bypassing ReadOperand. The `fu_operand` interface carries only `{fu_operand_valid, fu_operand_data[MaxSrcRegs], fu_op_class, fu_inst_seqnum, fu_dest_count, fu_fu_idx}` — no `DynInst`, no `ExecContext`, no `monolithic` flag (ADR 0012).

### 1.2 FUPool → WriteBack: `fu_complete` (Single completion output port, CallerIfcCL)

**The single completion output port from FUPool** (per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md)). This output goes to **WriteBack (NOT directly to the IQ)**. WriteBack CAMs its in-flight table for the matching `seqnum`, writes the result to PhysRegFile, updates the Scoreboard/ROB, then signals the IQ via `wb_wake_seqnum` for `wakeDependents` (see [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.1, §1.7). FUPool stores ONLY `seqnum` (no `iq_idx`).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_complete_valid` | 1 | FUPool → WriteBack | FU operation completed (down-counter reached 0 this cycle for non-pipelined; shift-register tail valid for pipelined; compute-latch cycle for 1-cycle) |
| `fu_complete_seqnum` | SeqNumWidth | FUPool → WriteBack | SeqNum of completing instruction (sourced from `completionSeqNum[fu]`) — CAM key into WriteBack's in-flight table |
| `fu_complete_result_data[MaxDestRegs]` | MaxDestRegs × RegDataWidth | FUPool → WriteBack | **Arrayed result data** (ADR 0006 D6), one entry per destination register. Each entry carries `{valid, data}` — for single-dest instructions only `result_data[0]` is valid; for multi-dest (AMO, branch-with-link) multiple entries are valid. Resolves the multi-dest `rf_write` issue. pyisa `compute()` returns a `Result` dataclass whose `result_data` is a tuple/list; FUPool produces the arrayed form with per-dest valid bits |
| `fu_complete_dest_count` | log2(MaxDestRegs+1) | FUPool → WriteBack | Number of valid result entries (derivable from `popcount(result_data[].valid)`); sourced from the latched `fu_dest_count` |
| `fu_complete_trap_detect[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Trap-detect bit** (ADR 0012). Set when `compute()` detects a trap condition (SYSTEM_PRIV instruction — ECALL/MRET/SRET/WFI — or an exception). Produced by all clusters but asserted only by SYSTEM_PRIV/exception ops. WriteBack forwards it to IEWControl → Commit, where the trap is executed via `ExecContext` (the only place `ExecContext` is used in the out-of-order path). `ExecContext` is never passed into FUPool — the trap is deferred to Commit |
| `fu_complete_branch_taken[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Actual branch direction** (ADR 0012 + WriteBack H2). Produced by the Branch cluster's `compute()` by comparing the actual outcome against the prediction. Valid only when the completing op is a branch/jump (zero for non-branch clusters). WriteBack forwards it to IEWControl for squash origination |
| `fu_complete_branch_mispredict[WritebackWidth]` | WritebackWidth | FUPool → WriteBack | **Mispredict detection bit** (ADR 0012 + WriteBack H2). Asserted by the Branch cluster when the actual branch direction or target differs from the prediction. WriteBack forwards it to IEWControl, which originates the squash |
| `fu_complete_actual_target[WritebackWidth]` | WritebackWidth × PCWidth | FUPool → WriteBack | **Actual branch target** (ADR 0012 + WriteBack H2). The resolved target PC of the branch/jump, produced by the Branch cluster's `compute()`. Valid only for branch/jump ops. WriteBack forwards it to IEWControl for redirect |

> **1-cycle ops (`opLatency == 1`):** With Phase B compute ownership (ADR 0006), 1-cycle ops now DO assert `fu_complete_valid` at the compute-latch (Execute) cycle, because the result data is produced by FUPool and must route to WriteBack. This supersedes the round-1 note that 1-cycle ops do not fire `fu_complete` (that was valid only when the IQ handled 1-cycle ops directly). The FU is freed via `freeFU`/self-clear at end-of-cycle.

> **Multi-completion:** When multiple FUs complete in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)` slots wide per cluster; overflow completions are buffered internally and serialized across subsequent cycles. A single-completion-serialization fallback (1 slot, drain over `NumFUs` cycles worst-case) is acceptable for `IssueWidth == 1`.

> **No `fu_complete_fu_idx` / `fu_complete_free_fu` to IQ:** The round-1 `fu_complete_fu_idx` and `fu_complete_free_fu` outputs to the IQ are **removed** — completion no longer routes to the IQ, and FU-free is FUPool-internal (`unitBusy` self-clear, round-1 C3). WriteBack does not need `fu_idx`.

> **ADR 0012 completion metadata (trap + branch):** The `fu_complete_trap_detect`, `fu_complete_branch_taken`, `fu_complete_branch_mispredict`, and `fu_complete_actual_target` fields are arrayed `[WritebackWidth]` (one entry per completion-slot on the FUPool→WriteBack bus, consistent with the multi-completion bus width — §1.2 multi-completion note). The trap-detect bit is produced by every cluster's `compute()` (asserted only for SYSTEM_PRIV/exception ops); the branch metadata is produced only by the Branch cluster (zero for other clusters). These are latched into per-FU completion state at compute-latch commit (§2.5) and emitted on `fu_complete` alongside `result_data` (§3.4). WriteBack forwards trap-detect to IEWControl → Commit (trap executed via `ExecContext` at Commit, the only `ExecContext` use in the out-of-order path) and branch metadata to IEWControl for squash origination (WriteBack H2). `ExecContext`/`DynInst` are **never** passed into FUPool (ADR 0012).

### 1.3 FUPool → WriteBack: `ro_inst_executed` (CallerIfcCL, combinational completion cycle)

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

> Per-cluster notation: variables in §2.2–§2.8 are implicitly subscripted by cluster `c`. E.g., `unitBusy[c][fu]`, `dispatch_table[c][opClass]`, `completionCounter[c][fu]`. For brevity the `[c]` subscript is omitted when the cluster is clear from context.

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

### 2.4 pyisa Dispatch Table (per-cluster, NEW — ADR 0006 D5)

**Static dispatch table indexed by `opClass → pyisa `compute` function`.** Populated at construction (elaboration) from pyisa's opclass→`compute` mapping. At Phase B (compute-latch cycle), FUPool looks up `compute_func = dispatch_table[opClass]` and calls `compute_func(operand_data) → Result` (pure `compute()`, per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md)).

```
dispatch_table[NumClusterOpClasses_c] : function_pointer   // opClass → compute_func (ADR 0012: pure compute())
```

| Property | Value |
|----------|-------|
| **Type** | Static ROM (read-only after construction), per-cluster |
| **Index** | `opClass` (scoped to the cluster's op classes; opClasses outside the cluster never index this table) |
| **Entry** | `compute_func`: a pyisa `compute` function pointer taking `(source_operands[MaxSrcRegs]) → Result` (pure compute, per ADR 0012 — no `DynInst`/`ExecContext`/`monolithic` flag on the interface). The `Result` dataclass carries `result_data[MaxDestRegs]`, `trap_detect` (set for SYSTEM_PRIV/exception ops), and (Branch cluster only) `branch_taken`/`branch_mispredict`/`actual_target` |
| **Population** | At construction, from pyisa's opclass→`compute` mapping (top-level spec §2.1, §3.2) |

**Dispatch semantics (§3.2):**

```
compute_func = dispatch_table[opClass]
result       = compute_func(operand_data)            # pyisa compute() → Result dataclass (ADR 0012)
result_data  = result.result_data                     # tuple/list of dest results
# Result also carries trap_detect (all clusters) and branch metadata (Branch cluster only);
# these are latched into per-FU completion state at compute-latch commit (§2.5) and emitted on fu_complete (§3.4)
# FUPool produces arrayed result_data[MaxDestRegs] with per-dest valid bits:
for d in 0..fu_dest_count-1:
    fu_complete_result_data[d] = { valid: 1, data: result_data[d] }
for d in fu_dest_count..MaxDestRegs-1:
    fu_complete_result_data[d] = { valid: 0, data: 0 }     # don't-care
```

> **Multi-dest handling (ADR 0006 D6):** pyisa `compute()` returns a `Result` dataclass whose `result_data` field is a tuple/list of dest results. FUPool produces the arrayed `result_data[MaxDestRegs]` with per-dest valid bits. For single-dest instructions (the majority), only `result_data[0]` is valid. For multi-dest (AMO, branch-with-link), multiple entries are valid. This resolves the C1 multi-dest `rf_write` issue (WriteBack writes all valid dests in a single Phase C cycle).

> **Pure `compute()` for all categories (ADR 0012):** All FU ops — including CSR, FENCE, AMO, LR/SC, ZCMP_*, PSEUDO_OP, VSETVL, VEC_* — dispatch to pyisa's `compute(operands) → Result`. There is **no monolithic fallback**, no `DynInst`, no `ExecContext`, and no `monolithic` flag on the `fu_operand` interface (§1.1). CSR writes are returned in the `Result` dataclass (WriteBack writes them to the CSR file at Phase C); memory side effects (AMO, LR/SC, ZCMP_STACK) are handled by the LSQ at Phase B2; multi-register writeback is handled by WriteBack's arrayed result write. Only **SYSTEM_PRIV** (ECALL/MRET/SRET/WFI/trap) cannot be pure — FUPool's `compute()` returns a `trap_detect` bit (set when the op is SYSTEM_PRIV or causes an exception), and the actual trap is executed via `ExecContext` at **Commit** (the only `ExecContext` use in the out-of-order path). See §1.2 and the ADR 0012 completion-metadata note for the `fu_complete_trap_detect`/branch fields.

### 2.5 Per-FU Completion State (non-pipelined down-counter + pipelined shift-register, R2-C1 / ADR 0006)

Per [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md) (R2-C1 resolution), FUPool retains per-FU completion state for **non-pipelined multi-cycle ops only**. Pipelined FUs use an internal shift-register pipeline for completion (the pipeline itself is the counter — no separate counter state). This matches the parent spec §2.4 scope ("multi-cycle non-pipelined ops") and avoids the per-FU FIFO complexity that would be needed for pipelined FUs.

#### 2.5.1 Non-Pipelined Multi-Cycle FU Completion (down-counter)

| Variable | Type | Description |
|----------|------|-------------|
| `completionCounter[NumFUs_c]` | `unsigned<LatencyWidth>` | Remaining cycles until completion. Loaded with `opLatency - 1` at compute-latch commit (for `opLatency ≥ 2`, non-pipelined). Decremented each cycle in `@update_ff` while active. Retains stale values after completion until next allocation (gated by `completionActive`); `completionActive=0` gates all reads, so stale counter values are never observed. |
| `completionActive[NumFUs_c]` | 1-bit register file | 1 = counter is counting down (FU executing a multi-cycle non-pipelined op). Cleared on completion (counter reaches 0) or squash. |
| `completionSeqNum[NumFUs_c]` | `unsigned<SeqNumWidth>` | SeqNum of the owning instruction. Loaded at compute-latch commit. Output on `fu_complete_seqnum`. Used for squash matching. Retains value after completion until next compute-latch (stale values are harmless — `completionActive` gates all reads). |
| `completionResult[NumFUs_c][MaxDestRegs]` | arrayed `{valid, data}` | Latched pyisa `compute()` result (arrayed per ADR 0006 D6). Loaded at compute-latch commit (pyisa `compute()` runs at latch time; result latched for the opLatency duration). Output on `fu_complete_result_data` at completion. |
| `completionTrapDetect[NumFUs_c]` | 1-bit register file | **Trap-detect bit** (ADR 0012). Loaded from `Result.trap_detect` at compute-latch commit. Output on `fu_complete_trap_detect` at completion. Asserted only for SYSTEM_PRIV (ECALL/MRET/SRET/WFI) or exception ops; zero for all other ops. Retains value after completion until next compute-latch (gated by `completionActive`). |
| `completionBranchTaken[NumFUs_c]` | 1-bit register file | **Actual branch direction** (ADR 0012 + WriteBack H2). Loaded from `Result.branch_taken` at compute-latch commit. Output on `fu_complete_branch_taken`. Valid only for Branch-cluster ops; zero for other clusters. |
| `completionBranchMispredict[NumFUs_c]` | 1-bit register file | **Mispredict flag** (ADR 0012 + WriteBack H2). Loaded from `Result.branch_mispredict` at compute-latch commit (FUPool's Branch cluster sets this by comparing `Result.actual_target` against the predicted target from the instruction metadata). Output on `fu_complete_branch_mispredict`. Valid only for Branch-cluster ops; zero for other clusters. |
| `completionActualTarget[NumFUs_c]` | `unsigned<PCWidth>` | **Actual branch target** (ADR 0012 + WriteBack H2). Loaded from `Result.actual_target` at compute-latch commit. Output on `fu_complete_actual_target`. Valid only for Branch-cluster ops; zero for other clusters. |

> **Area note:** Per-FU non-pipelined completion state is `NumFUs_c × (LatencyWidth + 1 + SeqNumWidth + MaxDestRegs×(1+RegDataWidth) + 3 + PCWidth)` bits (the `+3 + PCWidth` covers `completionTrapDetect`/`completionBranchTaken`/`completionBranchMispredict` + `completionActualTarget`, ADR 0012). `SeqNumWidth` and `RegDataWidth` dominate; the branch-metadata fields are populated only by the Branch cluster (a minimal implementation may gate these registers to Branch-cluster FUs only, saving `PCWidth+3` bits per non-Branch FU). For squash comparison a truncated 16–20 bit `completionSeqNumTrunc[fu]` (with wrap-around) may be used, with a full-width register only for the completion output.

#### 2.5.2 Pipelined FU Completion (shift-register pipeline, no separate counter)

Pipelined FUs use an internal shift-register pipeline of depth `opLatency`. At compute-latch commit, the pyisa `compute()` `Result` (result_data + seqnum + dest_count + ADR 0012 trap_detect/branch metadata) is shifted into the pipeline head; the pipeline shifts one stage per cycle in `@update_ff`. When the tail stage becomes valid, `fu_complete_valid` fires with the tail's latched seqnum + result_data + metadata. **The pipeline itself is the counter — no separate `completionCounter`/`completionActive` state for pipelined FUs.** This supports back-to-back pipelined allocation (multiple in-flight ops at different pipeline stages) without the per-FU single-counter overwrite hazard (round-2 C1).

```
pipelinedPipeline[fu][opLatency] : array of { valid: 1, seqnum: SeqNumWidth,
                                              result_data[MaxDestRegs]: {valid,data},
                                              dest_count: log2(MaxDestRegs+1),
                                              trap_detect: 1,                    # ADR 0012
                                              branch_taken: 1,                   # ADR 0012 + WriteBack H2
                                              branch_mispredict: 1,              # ADR 0012 + WriteBack H2
                                              actual_target: PCWidth }           # ADR 0012 + WriteBack H2
# shift-register: head = compute-latch stage, tail = completion stage
# @update_ff: shift each stage forward; load head with new compute-latch entry; tail emits fu_complete
# (tail's trap_detect/branch_* fields drive fu_complete_trap_detect/fu_complete_branch_* — §3.4)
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
| `pending_compute[MaxWidth]` | `{valid, fu_idx, op_class, seqnum, dest_count, operand_data[MaxSrcRegs], result[MaxDestRegs], trap_detect, branch_taken, branch_mispredict, actual_target}` | Captured by `fu_operand` handoff (`@update_once`); committed by `@update_ff` (loads down-counter / shifts pipeline, stores seqnum + result + ADR 0012 metadata). The `trap_detect`/`branch_*` fields are sourced from the pyisa `compute()` `Result` dataclass (§3.2) |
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

### 3.2 Phase B Compute — pyisa Dispatch (NEW, ADR 0006, `@update_once` + `@update_ff`)

On `fu_operand` handoff from ReadOperand (Execute cycle), FUPool latches the compute request, dispatches the pyisa `compute()` function (pure compute per ADR 0012), and tracks the op to completion. This is the **new core functionality** that makes FUPool a compute core (ADR 0006).

```
# @update_once body (combinational, Execute cycle)
def fu_operand_handoff(slot):
    if not fu_operand_valid[slot]:
        return
    fu_idx    = fu_fu_idx[slot]
    op_class  = fu_op_class[slot]
    seqnum    = fu_inst_seqnum[slot]
    dest_cnt  = fu_dest_count[slot]
    operands  = fu_operand_data[slot]                     # arrayed [MaxSrcRegs]

    # 1. pyisa dispatch (ADR 0006 D5, pure compute() per ADR 0012)
    compute_func = dispatch_table[op_class]
    result       = compute_func(operands)               # pyisa compute() → Result dataclass
    result_data  = result.result_data                    # tuple/list of dest results
    # result.trap_detect (all clusters) + result.branch_taken/mispredict/actual_target (Branch cluster)
    # are latched into per-FU completion state at @update_ff commit (§2.5) and emitted on fu_complete (§3.4)

    # 2. Arrayed result packaging (ADR 0006 D6)
    arrayed_result[MaxDestRegs] = { 0 }
    for d in 0..dest_cnt-1:
        arrayed_result[d] = { valid: 1, data: result_data[d] }

    # 3. Capture pending compute (committed by @update_ff)
    #    The trap_detect/branch_* fields come from the pyisa compute() Result dataclass (ADR 0012).
    #    For non-Branch clusters, branch_* are zero (compute() leaves them clear).
    #    For Branch cluster, compute() returns actual_target; FUPool compares against the
    #    predicted target carried in the instruction metadata (read-only side input) to set
    #    branch_mispredict.
    pending_compute[slot] ← { valid:1, fu_idx, op_class, seqnum,
                              dest_count: dest_cnt, operand_data: operands,
                              result: arrayed_result,
                              trap_detect:        result.trap_detect,
                              branch_taken:       result.branch_taken,
                              branch_mispredict:  result.branch_mispredict,
                              actual_target:      result.actual_target }
```

```
# @update_ff body (compute-latch commit, edge Execute -> Execute+1)
for slot in 0..MaxWidth-1:
    if pending_compute[slot].valid:
        fu       ← pending_compute[slot].fu_idx
        op_class ← pending_compute[slot].op_class
        op_lat   ← fuDesc[fu][op_class].opLatency
        pipelined← fuDesc[fu][op_class].pipelined

        completionSeqNum[fu] ← pending_compute[slot].seqnum     # (re)affirm for completion routing

        if op_lat == 1:
            # 1-cycle op: combinational compute already done; fu_complete fires THIS cycle
            # (handled by combinational output, §3.4 — no counter/pipeline load).
            # The trap_detect/branch_* fields propagate combinationally from pending_compute
            # to fu_complete_* in the same cycle (§3.4 1-cycle path).
            pass
        elif !pipelined:
            # Non-pipelined multi-cycle: load down-counter + latch result + ADR 0012 metadata
            completionActive[fu]           ← 1
            completionCounter[fu]          ← op_lat - 1
            completionResult[fu]           ← pending_compute[slot].result
            completionTrapDetect[fu]       ← pending_compute[slot].trap_detect
            completionBranchTaken[fu]      ← pending_compute[slot].branch_taken
            completionBranchMispredict[fu] ← pending_compute[slot].branch_mispredict
            completionActualTarget[fu]     ← pending_compute[slot].actual_target
        else:
            # Pipelined multi-cycle: shift result + ADR 0012 metadata into shift-register pipeline head
            pipelinedPipeline[fu].shift_in({ valid:1,
                                             seqnum: pending_compute[slot].seqnum,
                                             result_data: pending_compute[slot].result,
                                             dest_count: pending_compute[slot].dest_count,
                                             trap_detect:       pending_compute[slot].trap_detect,
                                             branch_taken:      pending_compute[slot].branch_taken,
                                             branch_mispredict: pending_compute[slot].branch_mispredict,
                                             actual_target:     pending_compute[slot].actual_target })
        pending_compute[slot].valid ← 0
```

> **pyisa `compute()` runs at compute-latch time (Execute cycle):** The result is computed combinationally at latch and latched into the down-counter's `completionResult` + `completionTrapDetect`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget` (non-pipelined) or the shift-register pipeline head (pipelined, all metadata fields per stage). This models a real FU where the datapath computes in the pipeline stages; the CL model simplifies by computing at latch and tracking timing via the counter/pipeline. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md), **all** ops dispatch to `compute_func(operands) → Result` — no monolithic fallback, no `DynInst`/`ExecContext` on the interface. The `Result` dataclass carries `result_data[MaxDestRegs]` plus `trap_detect` (all clusters; set for SYSTEM_PRIV/exception ops) and branch metadata (Branch cluster only). The trap is executed via `ExecContext` at Commit (the only `ExecContext` use in the out-of-order path), deferred through WriteBack → IEWControl → Commit.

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
fu_complete_result_data          = completionResult[fu]       # arrayed [MaxDestRegs]
fu_complete_dest_count           = popcount(completionResult[fu].valid)
fu_complete_trap_detect          = completionTrapDetect[fu]          # ADR 0012
fu_complete_branch_taken         = completionBranchTaken[fu]         # ADR 0012 + WriteBack H2
fu_complete_branch_mispredict    = completionBranchMispredict[fu]    # ADR 0012 + WriteBack H2
fu_complete_actual_target        = completionActualTarget[fu]        # ADR 0012 + WriteBack H2

# Pipelined:
fu_complete_valid[fu]            = pipelinedPipeline[fu].tail.valid && !squash_match_tail[fu]
fu_complete_seqnum               = pipelinedPipeline[fu].tail.seqnum
fu_complete_result_data          = pipelinedPipeline[fu].tail.result_data
fu_complete_dest_count           = pipelinedPipeline[fu].tail.dest_count
fu_complete_trap_detect          = pipelinedPipeline[fu].tail.trap_detect          # ADR 0012
fu_complete_branch_taken         = pipelinedPipeline[fu].tail.branch_taken         # ADR 0012 + WriteBack H2
fu_complete_branch_mispredict    = pipelinedPipeline[fu].tail.branch_mispredict    # ADR 0012 + WriteBack H2
fu_complete_actual_target        = pipelinedPipeline[fu].tail.actual_target        # ADR 0012 + WriteBack H2

# 1-cycle (opLatency == 1): fu_complete_valid asserted at compute-latch cycle
# (combinational from pending_compute result — fires same cycle as fu_operand handoff).
# The trap_detect/branch_* fields are sourced combinationally from pending_compute[slot]
# (which captured Result.trap_detect / Result.branch_* at @update_once — §3.2).
fu_complete_trap_detect[slot]       = pending_compute[slot].trap_detect
fu_complete_branch_taken[slot]      = pending_compute[slot].branch_taken
fu_complete_branch_mispredict[slot] = pending_compute[slot].branch_mispredict
fu_complete_actual_target[slot]     = pending_compute[slot].actual_target
```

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
            # Non-pipelined in-flight: clear counter state + ADR 0012 metadata, eager-free
            completionActive[fu]           ← 0
            completionCounter[fu]          ← 0
            completionResult[fu]           ← 0
            completionTrapDetect[fu]       ← 0          # ADR 0012
            completionBranchTaken[fu]      ← 0          # ADR 0012 + WriteBack H2
            completionBranchMispredict[fu] ← 0          # ADR 0012 + WriteBack H2
            completionActualTarget[fu]     ← 0          # ADR 0012 + WriteBack H2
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
    fu_inst_seqnum + fu_dest_count + fu_fu_idx
    -> ro_inst_issued to WriteBack (in-flight table insert)
    |
    v
FUPool Phase B compute (cycle N+D, @update_once):
    compute_func = dispatch_table[opClass]
    result       = compute_func(operand_data)              [pyisa compute(), ADR 0006 / ADR 0012]
    -> arrayed result_data[MaxDestRegs] packaged from result.result_data
    -> pending_compute captured (includes result.trap_detect / result.branch_*)
    |
    v
@update_ff at edge (N+D)->(N+D+1):
    (non-pipelined: completionActive=1, completionCounter=opLatency-1,
                    completionResult=result, completionTrapDetect/branch_*/actualTarget latched)
    (pipelined: pipelinedPipeline[fu].shift_in(result + trap_detect + branch_*))
    |
    v
cycles N+D+2 .. N+D+opLatency-1:  counter-- / pipeline shift  [@update_ff each cycle]
    |
    v
cycle N+D+opLatency:  completionCounter[fu]==0 (registered) / pipeline tail valid
    -> fu_complete_valid=1, fu_complete_seqnum=completionSeqNum[fu],
       fu_complete_result_data[MaxDestRegs]=completionResult[fu] / pipeline tail,
       fu_complete_trap_detect / fu_complete_branch_taken / fu_complete_branch_mispredict /
       fu_complete_actual_target (ADR 0012 + WriteBack H2)
    -> ro_inst_executed to WriteBack
    -> WriteBack CAMs in-flight table, writes PhysRegFile, signals IQ (wb_wake_seqnum);
       forwards trap_detect + branch metadata to IEWControl (trap at Commit, mispredict squash)
    |
    v
@update_ff at edge (N+D+opLatency)->(N+D+opLatency+1):
    if non-pipelined: unitBusy[fu]=0 (FUPool self-clear, C3)
    completionActive[fu]=0
```

> **Single completion output port (ADR 0009):** FUPool→WriteBack only. WriteBack CAMs its in-flight table for `fu_complete_seqnum`, writes `fu_complete_result_data[MaxDestRegs]` to PhysRegFile (all valid dests in one Phase C cycle), then signals IQ via `wb_wake_seqnum` for `wakeDependents`. FUPool stores only `seqnum` (no `iq_idx`). The extra hop (FUPool→WriteBack→IQ) is invisible at cycle-level: WriteBack processes completion and signals IQ in the same `@update_once` phase.

### 5.2 Squash Flow (Full Pipeline Flush)

```
IEW Control broadcasts ic_squash_valid[tid]              [cycle N, registered]
    -> FUPool captures pending_squash                    [cycle N, @update_once]
    |
    v
@update_ff at edge N->N+1:
    for each fu with completionSeqNum[fu] > ic_squash_seqnum:
        completionActive[fu]=0, completionCounter[fu]=0, completionResult[fu]=0
        completionTrapDetect[fu]=0, completionBranchTaken[fu]=0,
        completionBranchMispredict[fu]=0, completionActualTarget[fu]=0   (ADR 0012 metadata)
        unitBusy[fu]=0                                    (eager free, non-pipelined)
        pipelinedPipeline[fu].flush_younger(ic_squash_seqnum)  (pipelined — flushes trap/branch_* per stage)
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
| `NumClusterOpClasses_c` | per-cluster | Size of the cluster's op-class subset; indexes `capabilityList`/`fuPerCapList`/`maxOpLatencies`/`dispatch_table` for cluster `c` |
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
| `completionTrapDetect[c][0..NumFUs_c-1]` | all 0 (ADR 0012) |
| `completionBranchTaken[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2) |
| `completionBranchMispredict[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2) |
| `completionActualTarget[c][0..NumFUs_c-1]` | all 0 (ADR 0012 + WriteBack H2) |
| `pipelinedPipeline[c][fu]` (all stages, incl. per-stage `trap_detect`/`branch_*`/`actual_target`) | all invalid (metadata fields don't-care when `valid=0`) |
| `fuPerCapList[c][opClass].idx` | all 0 (head pointers) |
| `pending_alloc/pending_free/pending_compute/pending_squash` | all invalid |
| `dispatch_table`, `capabilityList`, `maxOpLatencies`, `pipelined`, `fuPerCapList[c][opClass].funcUnitsIdx/size`, `fuDesc` | construction-time constants (not reset) |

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
            # Populate pyisa dispatch table (ADR 0006 D5, pure compute() per ADR 0012)
            dispatch_table_c[j.opClass] = pyisa_opclass_to_compute(j.opClass)   # → compute_func
        numFU_c += i.number
    NumFUs_c = numFU_c
# All other state (unitBusy, completionCounter, completionTrapDetect/branch_*, etc.) per §8.1 reset values.
```

> `pipelined_c[]` initialized to all-1 per `fu_pool.cc:93` (`pipelined.fill(true)`). `dispatch_table_c[opClass]` populated from pyisa's opclass→`compute` mapping (ADR 0012 — pure `compute()` for all categories, including CSR/FENCE/AMO/LR-SC/ZCMP_*/PSEUDO_OP/VSETVL/VEC_*; no monolithic-fallback wrapper).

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
| **Compute-latch commit** (`pending_compute` → down-counter load / shift-register shift / result + trap_detect + branch metadata latch) | `@update_ff` (Layer 5 state commit) — latches `completionTrapDetect`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget` (non-pipelined) or shifts them into the pipeline head (pipelined), per ADR 0012 + WriteBack H2 |
| **Completion counter decrement / pipeline shift** | `@update_ff` (Layer 5 state commit) |
| **`unitBusy` self-clear on completion** (non-pipelined, round-1 C3) | `@update_ff` — FUPool owns the busy bit; clears `unitBusy[fu]` itself at completion (no `freeUnitOnCompletion` call from IQ) |
| **End-of-cycle free drain** (`unitsToBeFreed`) | `@update_ff` (Layer 5 state commit) |
| **Squash eager-free commit** | `@update_ff` (Layer 5 state commit) — clears `completionActive`/`completionCounter`/`completionResult`/`completionTrapDetect`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`/`unitBusy` + flushes pipeline (incl. per-stage metadata) for matching FUs |
| **Combinational outputs** (`fu_complete_*` incl. `trap_detect`/`branch_*`, `ro_inst_executed_*`) | `@update_once` (Layer 4) — combinational zero-detect (non-pipelined) / tail valid (pipelined) / same-cycle (1-cycle), gated by `!squash_match`. Emits ADR 0012 trap_detect + branch metadata alongside `result_data` |
| **Caller interface calls to WriteBack** (`fu_complete`, `ro_inst_executed`) | `@update_once` (Layer 4) — combinational dispatch to WriteBack (single completion output port, ADR 0009). WriteBack forwards `trap_detect` → IEWControl → Commit (trap via `ExecContext` at Commit, ADR 0012) and branch metadata → IEWControl (mispredict squash, WriteBack H2) |
| **`@update_ff` runs BEFORE `@update_once`** | No interface calls inside `@update_ff` (PyMTL3 rule) |
| **Reset** | `s.reset` (implicit PyMTL3 power-on reset) clears `unitBusy`, `completionActive`, `completionCounter`, `completionResult`, `completionTrapDetect`/`completionBranchTaken`/`completionBranchMispredict`/`completionActualTarget`, pipeline valids, `pending_*` per §8.1. Head pointers reset to 0. No explicit reset signal is exposed — FUPool has no FSM state to reset beyond the per-FU registers and pipelines |

> FUPool is a **datapath block** (sibling of ReadOperand, LSQ, WriteBack; child of O3 Execution block, NOT a child of IEW). It makes no control decisions — squash/drain control is IEW Control's responsibility (consumed via `ic_squash`/`ic_drain`). FUPool only consumes control directives from IEW Control and produces completion datapath to WriteBack. Per ADR 0006, FUPool owns Phase B compute (pyisa `compute()` dispatch per ADR 0012 — pure compute for all categories, no `DynInst`/`ExecContext`/`monolithic` flag); per ADR 0008, it is partitioned into 5 separated cluster FUPools; per ADR 0009, its single completion output port routes to WriteBack (not directly to IQ); per ADR 0012, the `fu_complete` payload carries `trap_detect` + branch metadata, deferred to Commit/IEWControl via WriteBack.
