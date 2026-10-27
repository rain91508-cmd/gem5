# IQ Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) (DEPRECATED per ADR 0020 — see banner in that file)
> **gem5 reference:** `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/dep_graph.hh`
> **ADRs:** [0002](../changes/o3_execute/adr/0002-fupool-registered-completion.md) (N+opLatency), [0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md) (IEW control/datapath split), [0008](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md) (separated IQ+FU clusters), [0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md) (FUPool completion via WriteBack), [pyisa 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (pyisa scope boundary — unified instList, lazy squash, no CAM, FU/LSQ done signal), [0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (LSQ owns re-execution), [0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (WriteBack no-CAM), [0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Combined IQ entry + wb_wake_destreg), [0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Global IQ ID + bitvector dependGraph)

---

> **ADR 0020 update (2026-07-06):** The MemDepUnit (MDU) per-instruction tracking layer is ELIMINATED. The IQ's role for memory instructions is narrowed to source-operand readiness tracking + first-issue trigger. Once first-issue happens, the IQ releases the instList entry; the LSQ owns all subsequent re-execution state. The IQ's `mem_deps_ready` scoreboard bit for memory instructions is eliminated (always 1). The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) are eliminated. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md).

---

## 1. Overview

The **IQ (Instruction Queue)** is the scheduling engine of the O3 out-of-order core. It is a **control-plane block**, a child of IEW, and a sibling of Dispatch and IEW Control (per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md)). It sits between Dispatch and Execute (ReadOperand → FUPool/LSQ → WriteBack). Every renamed instruction enters the IQ, which tracks register and memory dependencies, wakes consumers when producers complete, selects the oldest ready instructions subject to functional-unit availability, and issues them to ReadOperand (Phase A hand-off).

Per [ADR 0008](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md), the IQ is **no longer a single unified structure**. It is partitioned into **5 separated cluster IQs** — `IntIQ`, `FloatIQ`, `BranchIQ`, `VectorIQ`, `MemIQ` — each with its own dependency graph, ready queues, regScoreboard shadow, **unified per-cluster instList** (pyisa ADR 0002 — shared across threads, not per-thread), and dedicated FUs. A **cross-queue age arbiter** (§4.4, §5.5) selects the globally-oldest across all 5 cluster IQs up to `IssueWidth` per cycle, replacing gem5's global `listOrder`. The `claimed[NumFUs]` mask (round-1 addition) is **removed** — each cluster independently allocates its own FUs, so there is no same-cycle same-op-class contention across clusters.

Per [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), the IQ **no longer receives `fu_complete_*` directly from the FUPool**. FU completion routes FUPool → WriteBack → IQ: WriteBack processes the completion (writes PhysRegFile, sets Scoreboard, updates ROB) and signals the IQ via **`wb_wake_seqnum`** (a seqnum, one per completed producer). The IQ reuses its existing seqnum→entry CAM + dependency-graph consumer-chain walk for `wakeDependents`. **Seqnum is the identifier** — no `iq_idx` is stored in the FUPool (R2-C3 resolution).

Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (pyisa FU integration grilling), the IQ architecture is further refined: (1) the per-cluster `instList` is **unified across threads** (exists only to keep Instruction objects alive for the FU/LSQ execute path — Dispatch → FU/LSQ completion, NOT until Commit); (2) **Commit walks the ROB, not instList** — no `commit_seqnum[tid]` input to the IQ for instList cleanup; (3) a new **`fu_or_lsq_done_idx`** interface (FU/LSQ → IQ) signals completion and releases the instList entry; (4) **lazy squash** — the IQ stores `squash_boundary[tid]` and detects squashed instructions at issue time (no instList walk); (5) per-cluster arbitration uses an **N×N age matrix** (replaces seqnum-based age comparison); (6) the dependency graph is a **direct-indexed forwarding network** (`dependGraph[phys_reg_flatIndex]`), NOT a traditional CAM. See §2.5 for details.

This is a **CL (cycle-level) PyMTL3 model** specification. The model is cycle-accurate but uses Python-level data structures (deques, dicts) for state. It is structured to be **hardware-implementation friendly**: per-cluster dependency graphs map to producer SRAM + consumer CAM/linked-list; per-cluster ready queues map to age-ordered priority encoders; the cross-queue age arbiter is a 5-way age compare (manageable depth).

**Recommended timing model (stated up front for clarity):** a **registered-select** model. Wakeup events (`wb_wake_seqnum` from WriteBack, `mdu_wakeup` from MemDepUnit) and dispatch inserts arrive via `CalleeIfcCL` methods, which buffer into `pending_*` (Layer 1). The `@update_ff` block (Layer 5) commits these to `state_*` at the clock edge: it walks the per-cluster dependency-graph consumer chains to set `src_ready[]` bits, updates the per-cluster `regScoreboard`, and inserts now-ready instructions into the per-cluster ready queues. The `@update_once` block (Layers 2–4) runs **combinationally on the committed `state_*`** the next cycle: the cross-queue age arbiter peeks each cluster's oldest, selects globally-oldest up to `IssueWidth`, each selected cluster requests an FU from its own FUPool via `CallerIfcCL`, and the IQ issues the bundle to ReadOperand via `CallerIfcCL`. **All interface calls to ReadOperand/FUPool go from `@update_once`**; no interface calls inside `@update_ff`. Net latency: producer writeback in cycle N → consumer ready bit committed at end of N → consumer select-eligible in cycle N+1 → issue to ReadOperand visible in N+2 (ReadOperand consumes the issued bundle from a 1-cycle register).

> **SVE pinned registers (out of scope):** This CL model targets RISC-V (see `O3_Execution_Spec.md` §4). ARM SVE pinned-register multi-write semantics (`decrNumPinnedWritesToComplete`, `setPinnedRegsWritten`, C++ `inst_queue.cc:1126-1135`) are **out of scope**. If SVE support is added later, a `pinned_writes_remaining: log2(MaxPinnedWrites+1)` field per dest reg (held in `state_dependGraph[preg]`) and the decrement/skip-wake logic must be added to `wakeDependents` (§5.4) and `addToProducers` (§5.3). The `wakeDependents` CalleeIfcCL signature is **unchanged** — pinned-register decrement/skip-wake is internal to the IQ (C++ `inst_queue.cc:1126-1135` keeps the decrement inside `wakeDependents`, not in the caller).

---

## 2. Architectural Context (ADR 0008 + ADR 0009 + pyisa ADR 0002)

### 2.1 Five Separated Cluster IQs (ADR 0008)

The IQ parent block coordinates 5 cluster IQs. Dispatch routes each instruction to exactly one cluster by op-class (§5.1). Each cluster is an independent mini-IQ: **no shared dependency graph, no shared ready queues, no shared regScoreboard**. The only cross-cluster coordination is the age arbiter (§4.4) and the shared seqnum CAM for `wb_wake_seqnum` routing (§4.8).

| Cluster | OpClasses | Cluster IQ | Dedicated FUs (per-cluster FUPool) |
|---------|-----------|------------|------------------------------------|
| Int | IntAlu, IntMult, IntDiv, IprAccess, system | `IntIQ` | IntALU, IntMult, IntDiv |
| Float | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | `FloatIQ` | FPMult, FPAdd, FPDiv |
| Branch | branch, jump, return, call, trap | `BranchIQ` | BranchFU |
| Vector | VecALU, VecMult, etc. | `VectorIQ` | VecALU, VecMult |
| Mem | MemRead, MemWrite (address calc only; access via LSQ) | `MemIQ` | AddressCalcFU |

> Memory ops go to `MemIQ`. The `AddressCalcFU` computes the effective address; the actual memory access goes to the LSQ (Phase B2). The `MemIQ` does not contain memory-access FUs — only address computation (ADR 0008).

> **Per-cluster sizing:** each cluster IQ has its own entry capacity (e.g., `IntIQSize`, `FloatIQSize`, …); **`VectorLsIqSize` (§9) is the vector load/store entry count the LSQ's admission gate reads — an LSQ-required interface of the ADR 0043 §20 G-5 family, homed in §9.** The wakeDependents CAM is per-cluster (smaller, ~16-32 entries each vs the full unified IQ size of 64-128 in gem5). The `IQSize` parameter (§9) is the **total** across all 5 clusters; per-cluster sizes are separate parameters.

### 2.2 Cross-Queue Age Arbiter (ADR 0008)

The cross-queue age arbiter is a sub-block of the IQ parent. It **replaces gem5's global `listOrder`**. Each cycle it:

1. Peeks each (cluster, op_class) pair's oldest ready instruction (the head of that pair's age-ordered ready queue). [round-3 C1 fix: per-(cluster, op_class) candidates, not per-cluster — preserves issue bandwidth when one op-class's FUs are busy but another's are free.]
2. Performs a **global age compare** across all non-skipped (cluster, op_class) candidates: select the instruction with the youngest `seqNum` (globally-oldest).
3. Allocates an FU from that cluster's FUPool (combinational `getUnit`). If that (cluster, op_class) pair has no free capable FU, only that pair is skipped this cycle (the instruction remains at its head); other op-classes in the same cluster remain eligible.
4. Repeats up to `IssueWidth` selections per cycle.

> The arbiter is a `sum_c(Num_OpClasses_In_Cluster[c])`-way compare (~18-20 candidates, depth `log2(~20)` ≈ 5), far shallower than gem5's global `log2(Num_OpClasses)` (~`log2(80)`) comparator tree. Each cluster's internal age compare (across its own op-classes) is itself small.

### 2.3 FUPool Completion Routing via WriteBack (ADR 0009)

> **Update (ADR o3_execute 0028 + 0033, 2026-07-23):** The WriteBack-routed `wb_wake_seqnum` completion path described below is superseded. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), `wb_wake_seqnum` is superseded by `wb_wake_destreg` and `fu_or_lsq_done_idx`/`instList` are eliminated (Combined IQ Entry). Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), `wb_wake_destreg` is further superseded by `fu_real_complete(cluster_id, iq_local_id)` fired DIRECTLY by FU/LSQ into the IQ — no WriteBack intermediary for wakeup. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) are eliminated per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md). The FUPool→WriteBack→IQ routing diagram and seqnum-CAM routing below are retained as historical reference for the pre-0028/0033 model.

```
FUPool ──(fu_complete_valid + seqnum + result_data[MaxDestRegs])──→ WriteBack
                                                                      │
                                                                      ├── CAM in-flight table for seqnum
                                                                      ├── Write result to PhysRegFile
                                                                      ├── Update Scoreboard (setReg)
                                                                      ├── Update ROB (set_completed)
                                                                      └── Signal IQ ──(wb_wake_seqnum)──→ IQ parent
                                                                                                          │
                                                                                                          └── seqnum CAM → route to cluster
                                                                                                              └── cluster.wakeDependents(seqnum)
```

- The IQ **does not** receive `fu_complete_*` from the FUPool.
- The IQ receives `wb_wake_seqnum` (a seqnum) from WriteBack (§3.2).
- The IQ reuses its existing **seqnum→entry CAM** (§4.8) to find the producer's cluster + entry, then walks that cluster's dependency graph for `wakeDependents`.
- **Seqnum is the identifier** (R2-C3). No `iq_idx` is stored in the FUPool; WriteBack does not pass `iq_idx` either.
- The extra hop (FUPool→WriteBack→IQ) is invisible at cycle level: WriteBack processes completion and signals IQ in the same `@update_once` phase (see [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.7).

### 2.4 Removed: `claimed[NumFUs]` Mask (ADR 0008)

The round-1 `claimed[NumFUs]` combinational mask (used in the unified IQ to ensure same-cycle same-op-class allocations get distinct FUs) is **removed**. With 5 separated clusters, each cluster allocates from its own dedicated FUPool; there is no same-cycle same-op-class contention across clusters. Within a cluster, multi-issue same-op-class allocations are still possible (e.g., two IntAlu in one cycle) and are handled by that cluster's FUPool via its own internal `claimed[]`-equivalent mechanism (see [FUPool_Block_Spec.md](FUPool_Block_Spec.md)); the IQ parent does not maintain a global mask.

### 2.5 pyisa FU Integration Refinements (pyisa ADR 0002)

The pyisa FU integration grilling (pyisa ADR 0002, "Scope Boundary") refines the IQ architecture in six ways. These are **additive to ADR 0008/0009** (per-cluster + WriteBack-routed completion still hold); they change the instList lifetime, squash mechanism, intra-cluster arbitration, and dependency-graph naming.

**2.5.1 Unified instList (not per-thread).** The per-cluster `instList` is a **single shared list per cluster IQ** (NOT `instList[cluster][MaxThreads]`). It exists ONLY to support FU/LSQ execution — keeping Instruction objects alive while they flow through the execute path. **Object lifetime: Dispatch → FU/LSQ completion** (NOT until Commit). Threads' instructions interleave in insertion order; per-thread separation is the ROB's job, not instList's. The instList entry is released when FU/LSQ signals done via `fu_or_lsq_done_idx` (§3.7).

**2.5.2 No commit walk through instList.** Commit operates on the **ROB** (separate structure), not instList. The IQ **no longer receives `commit_seqnum[tid]`** for instList cleanup. The `commit` signal from Commit to IQ is removed; only `scheduleNonSpec` (releasing non-speculative instructions) and `violation` (StoreSet training) remain on the Commit→IQ interface (§3.6). instList cleanup is now done by `fu_or_lsq_done_idx` (§3.7) when FU/LSQ signals completion.

**2.5.3 FU/LSQ done signal (`fu_or_lsq_done_idx`).** A NEW CalleeIfcCL interface from FU/LSQ → IQ carries `instList_idx` (the instList entry index, NOT a seqnum). FU or LSQ signals completion after compute/memory access → IQ clears the corresponding instList entry → reference dropped → Python GC frees the object. This replaces the instList cleanup previously done by the commit walk. Sent for BOTH normal completions AND squashed-bypass completions (so squashed instructions' instList entries are also released).

**2.5.4 Lazy squash (issue-time detection, no walk).** On a squash signal from ROB (`bc_iew_squash[tid]`, §3.9), the IQ stores `squash_boundary[tid]` (per-thread). It does NOT walk instList or clear entries. At issue time, the IQ reads `inst.tid` + `inst.seqNum` from the Instruction object and compares against `squash_boundary[inst.tid]`. If squashed, it marks the instruction with a `squashed=true` flag on the issued bundle (the `issue_req` to ReadOperand). The `squashed=true` flag tells FUPool to bypass compute (see FUPool spec). This replaces the prior `doSquash(tid)` instList-tail walk.

**2.5.5 N×N age matrix (per-cluster, replaces seqnum-based arbitration).** Per-cluster arbitration uses an **N×N age matrix** updated at allocation (the newest entry sets its row younger than all existing entries). This replaces seqnum-based age comparison for **intra-cluster** arbitration. **Cross-cluster** arbitration still uses the cross-queue age arbiter (5-way compare, §4.4) — unchanged.

**2.5.6 No CAM (direct-indexed dependency graph).** The per-cluster `dependGraph[phys_reg_flatIndex]` is a **direct-indexed forwarding network**, NOT a traditional CAM. Writeback (via `wb_wake_seqnum` → seqnum CAM → cluster routing → `wakeDependents`) directly looks up `dependGraph[dest_reg.flatIndex()]` to wake dependents — O(1) lookup, no associative search. The existing `regScoreboard[phys_reg_flatIndex]` is the per-reg ready bit. (The shared seqnum CAM in §4.8 is for routing `wb_wake_seqnum` to the producing cluster — a different concern from the dependency-graph lookup, which is direct-indexed by phys reg.)

> **Update (ADR o3_execute 0033, 2026-07-23):** The phys-reg-indexed `dependGraph[phys_reg_flatIndex]` described above is superseded — it is not synthesizable (variable-length consumer lists) and indexes by the wrong dimension (phys reg instead of producer IQ entry). Replaced by: (a) a **global IQ ID** assigned at dispatch (§1 of ADR 0033), (b) a per-entry **`consumer_mask` 64-bit bitvector** forming a producer→consumers wake bus, and (c) **counter-based wakeup** via per-source `pending_src_count` decremented by `fu_real_complete` from FU/LSQ. The shared seqnum CAM (§4.8) is also superseded (routing now uses the global IQ ID pair `(cluster_id, iq_local_id)` carried on `fu_real_complete`). See [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §3–§4.

> **seqnum usage in IQ (minimal, per pyisa ADR 0002):** seqnum is read from the Instruction object (NOT a separate seqnum field in the IQ entry). It is used ONLY for: (1) the issue-time squash check (compare `inst.seqNum` against `squash_boundary[inst.tid]`), and (2) the `nonSpecInsts` key. **No commit walk through instList** — Commit operates on the ROB.

> **dispatch_to_iq bundle (per pyisa ADR 0002):** the dispatch bundle carries ONLY the Instruction object reference (no `tid`/`seqnum`/`op_class` Bits wires — the IQ reads these from the object at insert time). The `src_ready[]` snapshot from Rename is still carried alongside (it is a control-plane signal, not instruction metadata). In CL simulation, the Instruction object is a Python reference. In RTL, these decoded fields would be micro-op bits.

---

## 3. Interfaces and Signals

All inter-block interfaces are **method-based CL interfaces** (`CalleeIfcCL` = receives calls; `CallerIfcCL` = makes calls). Internal request/response widths are symbolic. The IQ parent has one `MemDepUnit` sub-component per thread, instantiated and connected internally (ADR 0007: MemDepUnit remains a child of IQ).

> **ADR 0020 update (2026-07-06):** The `MemDepUnit` sub-component is DEPRECATED. The StoreSet predictor (SSIT/LFST/storeList/clear-counter) moves to the `StoreSetCL` sub-block of the LSQ. The per-instruction tracking layer (`memDeps`, `dependInsts`, `instsToReplay`, `pendingWakeups`, `iq_wakeup`) is eliminated — the LQ/SQ entries own this state directly. The IQ no longer has a `MemDepUnit` child; references to `memDepUnit[tid].*` in the pseudo-code below are retained as historical reference for the pre-ADR-0020 model. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) and [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) (deprecated).

### 3.1 IEW Dispatch → IQ (CalleeIfcCL, dispatch-cycle)

Dispatch calls these methods to insert renamed instructions. Up to `MaxWidth` instructions per cycle; each insert is a separate call. The IQ parent routes each insert to the correct cluster IQ by op-class (§5.1). Methods buffer into `pending_insert_*` (Layer 1), committed by `@update_ff`.

> **dispatch_to_iq bundle (pyisa ADR 0002):** the dispatch bundle carries ONLY the Instruction object reference (no `tid`/`seqnum`/`op_class` Bits wires — the IQ reads these from the object at insert time). The `src_ready[]` snapshot from Rename is still carried alongside (it is a control-plane signal, not instruction metadata). In CL simulation, the Instruction object is a Python reference; in RTL, these decoded fields would be micro-op bits.

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `insert` | `inst: DynInst, src_ready[]: bool[MaxSrcRegs]` | Normal insert (qualifier `00`). `src_ready[]` is the Rename-time readiness snapshot. Routed to cluster by `inst.opClass`. |
| `insertNonSpec` | `inst: DynInst` | Non-speculative insert (qualifier `01`). Skips dep registration; waits for Commit release. |
| `insertBarrier` | `inst: DynInst` | Barrier insert (qualifier `10`). Non-spec + `memDepUnit[tid].insertBarrier(seqNum, tid, isReadBarrier, isWriteBarrier, isHtmCmd)` (H1: field bundle). |
| `recordProducer` | `inst: DynInst` | Register dest-reg producer entries for an instruction that bypasses IQ scheduling (e.g. NOP-with-dest). Calls only `addToProducers` (routed to the cluster owning `inst.opClass`); skips `addToDependents`/`addIfReady`. Matches C++ `recordProducer` (`inst_queue.hh:306`); called by IEW at `iew.cc:1058`. |
| `insert.rdy()` | — | Per-slot rdy guard: `count[tid] < maxEntries[tid]` AND `IQ has free entries` (sum of per-cluster free entries). |

> The 2-bit qualifier is encoded in the *choice of method* (no separate qualifier arg). `11` (reserved) is a fatal error and never called by a correct Dispatch.

> **Partial accept / per-slot ack (Issue 20):** Each dispatch slot is acknowledged independently: `insert_ack[slot] = insert.rdy()` per-slot. A cycle may accept a subset of `MaxWidth` slots (partial accept); unacknowledged slots are replayed by Dispatch next cycle. The IQ processes acknowledged slots in program order (slot 0 → MaxWidth-1) in `@update_ff`. `recordProducer` is not bound to the qualifier scheme — it is a separate method invoked by IEW on the NOP/bypass path (parent spec §3.1), not by Dispatch.

### 3.2 WriteBack → IQ: `wb_wake_seqnum` (CalleeIfcCL, writeback-cycle) — ADR 0009

> **Update (ADR o3_execute 0028 + 0033, 2026-07-23):** The `wb_wake_seqnum` interface described below is superseded. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), `wb_wake_seqnum` is superseded by `wb_wake_destreg`. Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), `wb_wake_destreg` is further superseded — FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` DIRECTLY into the IQ (no WriteBack→IQ wakeup hop, no seqnum CAM lookup). WriteBack no longer signals the IQ for wakeup. The `wakeDependents(seqnum, decr_wb_outstanding)` callee + seqnum CAM routing below are retained as historical reference for the pre-0028/0033 model.

Replaces the round-1 `fu_complete_*` interface from the FUPool. Per ADR 0009, FU completion routes FUPool→WriteBack→IQ. WriteBack processes the completion (PhysRegFile write, Scoreboard set, ROB update) and signals the IQ with the completing producer's seqnum. The IQ uses the seqnum to find the producer's entry (via the shared seqnum CAM, §4.8), then walks that cluster's dependency graph for `wakeDependents`.

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `wakeDependents` | `completed_seqnum: SeqNumWidth, decr_wb_outstanding: 1` | Producer completed (signalled by WriteBack). The `decr_wb_outstanding` bit (1 = multi-cycle op, `op_latency > 1`) drives the unconditional `state_wbOutstanding -= 1` (C3 fix, §5.4). CAM seqnum → (cluster, iq_idx); read producer's dest regs; for each dest reg walk the cluster's dep graph consumer chain, mark consumers' `src_ready[]`, enqueue newly-ready into the cluster's ready queues. Also handle mem/barrier completion side-effects (§5.4). |
| `wakeDependents.rdy()` | — | Always `True` (the IQ always accepts wakeups). |

> Up to `WritebackWidth` producers may complete per cycle → up to `WritebackWidth` `wakeDependents` calls per cycle, buffered into `pending_wake[]` (with the `decr_wb_outstanding` bit buffered into `pending_wake_decr_wb_outstanding[w]` alongside `pending_wake_seqnum[w]`). `WritebackWidth` is typically `≥ IssueWidth` to avoid a writeback bottleneck.

> **`decr_wb_outstanding` bit (round-3 C3 fix):** the IQ's seqnum CAM (§4.8) stores only `{cluster_id, cluster_iq_idx}` — not `op_latency`. Once squash clears the CAM entry, the IQ cannot tell whether a completing op was multi-cycle. WriteBack knows `op_latency` from its in-flight table (populated at `ro_inst_issued`); it sets `decr_wb_outstanding = (op_latency > 1)` and sends it alongside the seqnum. The IQ decrements `state_wbOutstanding` whenever this bit is set, **regardless of CAM validity or squash state** — matching gem5's unconditional `--wbOutstanding` at `inst_queue.cc:830`. Without this bit, `wbOutstanding` would leak for squashed multi-cycle ops whose CAM entry was cleared, permanently breaking drain detection (§8.3).

> **Identifier (R2-C3):** seqnum is the identifier. WriteBack does **not** pass `iq_idx`. The IQ reuses its existing seqnum→entry CAM (§4.8). The FUPool stores only `seqnum` (no `iq_idx`); the IQ does not require the FUPool to know its internal indexing.

> **DynInstPtr not carried:** unlike gem5 C++ (`FUCompletion` event carries `DynInstPtr`), the CL `wb_wake_seqnum` carries only a seqnum (plus the 1-bit `decr_wb_outstanding`). The IQ looks up the producer's `DynInstPtr` and dest regs via the seqnum CAM → per-cluster entry. This is the CL/HW-faithful realization of `wakeDependents` (C++ `inst_queue.cc:1168` uses the `DynInstPtr` to read `numDestRegs`/`renamedDestIdx`; the CL model reads them from the IQ entry instead).

### 3.3 MemDepUnit → IQ: `mdu_wakeup` (CalleeIfcCL, next-cycle after MDU event)

The MemDepUnit (a child of the IQ, one per thread) pushes memory-dependency-resolved wakeups. Up to `MDU_WakeupWidth` per cycle.

> **Update (ADR o3_execute 0033, 2026-07-23):** In addition to the ADR 0020 elimination noted below, the wakeup mechanism itself is redesigned by [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved): register-dependency wakeup is now counter-based via per-source `pending_src_count` decremented by `fu_real_complete` from FU/LSQ, broadcast over the per-entry `consumer_mask` bitvector — there is no separate `mdu_wakeup`/`wb_wake_*` callee path into the IQ. The `mdu_wakeup` interface below is doubly superseded (ADR 0020 eliminated the MDU; ADR 0033 replaced the wakeup transport).

> **ADR 0020 update (2026-07-06):** The `mdu_wakeup` interface (and the underlying MDU→IQ `iq_wakeup` CallerIfcCL output) is ELIMINATED for memory-instruction dependencies. The IQ no longer receives memory-dependency wakeups — the `mem_deps_ready` scoreboard bit for memory instructions is always 1 (see §4.6), so memory instructions become select-eligible as soon as their source registers are ready (via the standard `wb_wake_seqnum`/`addIfReady` path). The LSQ's `StoreSetCL` sub-block performs StoreSet prediction at dispatch-time `insert_load`/`insert_store` and stalls the LQ entry directly (via the `dependents` bit vector + `pending_producers` counter) — no IQ involvement. The `mdu_wakeup` CalleeIfcCL method and `pending_mdu_wake[]` buffer are removed. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md).

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `mdu_wakeup` | `seqnum: SeqNumWidth` | Memory deps for this instruction are resolved. CAM seqnum → (cluster, iq_idx); set `mem_deps_ready` bit; if `src_ready[]` all set, enqueue into the cluster's ready queue. |
| `mdu_wakeup.rdy()` | — | Always `True`. |

### 3.4 IQ → ReadOperand: `issue_req` (CallerIfcCL, issue-cycle) — ADR 0007

Per ADR 0007, the issued bundle now goes to **ReadOperand** (Phase A owner), not IEW execute. ReadOperand reads operands from PhysRegFile (Phase A) and hands off to FUPool (Phase B) / LSQ (Phase B2). The issued bundle is pushed through a 1-cycle registered bundle (the IQ writes the bundle in cycle N via `@update_once`; ReadOperand consumes it in cycle N+1).

| Method (CallerIfcCL) | Args | Description |
|----------------------|------|-------------|
| `issue_req` | `valid[IssueWidth]: bool, insts[IssueWidth]: DynInst, squashed[IssueWidth]: bool, size: log2(IssueWidth+1)` | Issue up to `IssueWidth` instructions this cycle. Each `inst` carries its allocated `fu_idx` (from its cluster's FUPool) and `cluster_id`. The `squashed[i]` flag (pyisa ADR 0002) is set when `inst.seqNum > squash_boundary[inst.tid]` — tells ReadOperand/FUPool to bypass compute but still signal `fu_or_lsq_done_idx` (§3.7). |
| `issue_req.rdy()` | — | ReadOperand-side flow control (typically `True`; ReadOperand accepts full issue width). |

### 3.5 IQ → FUPool (per-cluster): allocation + free + squash (CallerIfcCL, issue-cycle, combinational)

FU allocation is **combinational and same-cycle**, and **per-cluster** (ADR 0008): the IQ parent routes each `getUnit` call to the cluster's own FUPool based on the selected instruction's cluster. There is **no global `claimed[]` mask** at the IQ level (§2.4). Each cluster's FUPool handles same-cycle same-op-class allocations within that cluster via its own internal mechanism (see [FUPool_Block_Spec.md](FUPool_Block_Spec.md)).

| Method (CallerIfcCL) | Args / Returns | Description |
|----------------------|----------------|-------------|
| `getUnit` | `op_class: OpClassWidth` → `{fu_idx, busy, no_capable, op_latency, pipelined}` | Allocate an FU for `op_class` from the cluster's FUPool. Routed by cluster. |
| `freeUnitNextCycle` | `fu_idx: FUIdxWidth` | Free a pipelined FU at end of cycle (deferred-free invariant). Routed by cluster. |
| `fuSquash` | `seqnum: SeqNumWidth` | Full-pipeline-flush only: free all FUs in **all** cluster FUPools whose `completionSeqNum > seqnum`. Per-thread SMT squash must NOT call this (let completions fire and ignore). Broadcast to all 5 cluster FUPools. |

> **FU-free ownership (C3, ADR-adjacent):** The FUPool **self-clears** `unitBusy` for non-pipelined FUs on completion; the IQ does **not** call any FU-free method on the completion path (the IQ no longer receives completion directly anyway — ADR 0009). This deviates from gem5 C++ (`inst_queue.cc:833-836` where the IQ calls `freeUnitNextCycle`) — a deliberate CL/HW adaptation that keeps the busy-bit lifecycle inside the FUPool. `freeUnitNextCycle` is still called by the IQ for **pipelined** FUs at issue (§5.5). The FUPool spec must document: (1) which FUs are non-pipelined, (2) the per-FU latency down-counter, (3) self-clear of `unitBusy` on completion.

> **`fuSquash` positive description (Issue 26):** `fuSquash` is called by IEW Control **only on a full-CPU flush** (all threads). Per-thread SMT squash does **not** call `fuSquash`; instead, in-flight FU completions fire normally (FUPool→WriteBack) and the IQ discards completions for squashed instructions via the `inst.squashed` check in `up_apply_completions` (§5.6) — matching gem5 C++ `isSquashedInIQ()` behavior.

> **Update (pyisa ADR 0002, 2026-07-23):** The eager-free `fuSquash` model above is outdated for the per-thread SMT squash path. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) (Accepted), squash is **lazy** — the IQ stores `squash_boundary[tid]` and detects squashed instructions at issue time (§5.5, §5.10), marking the issue bundle `squashed=true` so the FUPool bypasses `compute()`. There is no eager pipeline-flush walk for per-thread squash; `fuSquash` remains only for the full-CPU-flush (all-threads) case.

> **Timing closure (Issue 17 / round-2 C17):** the combinational path `cluster.readyQueue.peek → cross-queue.arbitrate → cluster.fu_pool.getUnit → issue.decide → readoperand.issue_req` may be too long for high-frequency targets. If timing closure fails, FU allocation can be pipelined (request in cycle N, response in N+1) by setting a future design parameter `IQ_FU_ALLOC_PIPELINED = true` (not yet defined); this adds 1 cycle to the Select→ReadOperand latency (§6.3). The default model assumes combinational allocation.

### 3.6 Commit → IQ (CalleeIfcCL, commit-cycle, delayed by `commitToIEWDelay`)

> **No commit walk through instList (pyisa ADR 0002):** Commit walks the **ROB** (a separate structure), not instList. The IQ **does not receive `commit_seqnum[tid]`** for instList cleanup. The previous `commit(seqnum, tid)` method that freed `instList[tid]` entries is **removed**. instList entries are now released by the FU/LSQ done signal `fu_or_lsq_done_idx` (§3.7) when FU/LSQ signals completion. The Commit→IQ interface carries only `scheduleNonSpec` (releasing non-speculative instructions) and `violation` (StoreSet training).

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `scheduleNonSpec` | `seqnum: SeqNumWidth, tid: ThreadIdWidth` | Release the non-speculative instruction at `seqnum`: set `can_issue`, evaluate readiness, enqueue or notify MemDepUnit. CAM seqnum → route to cluster. |
| `violation` | `store: DynInst, load: DynInst` | Extract `(store.seqNum, store.pc, load.seqNum, load.pc)` and forward to `memDepUnit[tid].violation(store.seqNum, store.pc, load.seqNum, load.pc)` to train StoreSet predictor. (H1/L9: explicit field bundle per MDU spec §1.1 — no `DynInst` pass-through to MDU.) |

### 3.7 FU/LSQ → IQ: `fu_or_lsq_done_idx` (CalleeIfcCL, completion-cycle) — pyisa ADR 0002

> **Update (ADR o3_execute 0028 + 0033, 2026-07-23):** The `fu_or_lsq_done_idx` interface and the separate `instList` structure it releases are superseded. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted), the `instList` is merged into the IQ entry (Combined IQ Entry) and `fu_or_lsq_done_idx` is eliminated — the IQ entry is deallocated at `fu_real_complete` (per ADR 0033's revised lifecycle). Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), IQ entry deallocation + wakeup broadcast are owned by FU/LSQ via `fu_real_complete(cluster_id, iq_local_id)`, fired directly into the IQ (no WriteBack intermediary). The `fu_or_lsq_done_idx` callee below is retained as historical reference for the pre-0028/0033 model.

NEW interface (pyisa ADR 0002). Replaces the instList cleanup previously done by the Commit→IQ `commit` walk (§3.6). FU or LSQ signals completion after compute/memory access → the IQ clears the corresponding instList entry → the Instruction object reference is dropped → Python GC frees the object. Sent for BOTH normal completions AND squashed-bypass completions (so squashed instructions' instList entries are also released).

> **ADR 0020 update (2026-07-06):** For MEMORY instructions, the IQ releases the instList entry at FIRST-ISSUE time (not at completion). Per ADR 0020 §5: "Once first-issue happens, the IQ releases the instList entry. The LSQ owns all subsequent re-execution state." The `fu_or_lsq_done_idx` signal from the LSQ to the IQ therefore fires at first-issue for memory instructions (triggering instList entry release + IQ entry slot recycling + seqnum CAM clear), NOT at memory-access completion. The LSQ owns all subsequent re-execution, completion, and WriteBack in-flight tracking for memory instructions — the IQ is no longer on the memory-instruction completion path. For NON-MEMORY instructions (FU compute), `fu_or_lsq_done_idx` still fires at completion (after FU compute), unchanged. The exact mechanism for `wb_wake_seqnum` routing of memory-instruction completions (previously via the IQ's seqnum CAM) is resolved in the LSQ spec update — the LSQ signals WriteBack directly for memory instruction completion. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) §"Spec updates required".

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `fu_or_lsq_done_idx` | `instList_idx: InstListIdxWidth` | FU or LSQ signals that the instruction occupying `instList[cluster][instList_idx]` has finished the execute path (compute done for FU, or memory access done for LSQ). The IQ clears `state_instList[cluster][instList_idx]` (drops the Instruction object reference), recycles the IQ entry slot if `inIQ == 0` (non-mem) and the seqnum CAM entry is no longer needed, and updates `state_clusterFreeEntries[c]` / `state_freeEntries` / `state_count[c][tid]`. Carries the **instList entry index**, NOT a seqnum (the FU/LSQ already holds the index from issue). |
| `fu_or_lsq_done_idx.rdy()` | — | Always `True` (the IQ always accepts done signals, buffering into `pending_done_idx[]` if needed). |

> **Identifier is `instList_idx`, not seqnum (pyisa ADR 0002):** the FU/LSQ received the instList index at issue time (carried on the `issue_req` bundle / iq_to_exec register). No seqnum lookup is needed on the done path — direct indexed clear. This is distinct from `wb_wake_seqnum` (§3.2), which carries a seqnum because WriteBack's role is to wake dependents (seqnum-keyed in the dep graph); `fu_or_lsq_done_idx`'s role is only instList entry release.

> **Sent for squashed-bypass completions too:** when a squashed instruction bypasses compute in the FUPool (per pyisa ADR 0002's FU-bypass mechanism), the FUPool still sends `fu_or_lsq_done_idx` so the instList entry is released. Without this, squashed instructions would leak in instList until... never (Commit no longer walks instList). The `squashed=true` flag on the issued bundle tells FUPool to skip `compute()` but still signal done.

### 3.8 Execute/LSQ → IQ: Replay (CalleeIfcCL) — round-2 C5 fix

These CalleeIfcCL methods (described behaviorally in §5.8) are invoked by Execute/LSQ for memory replay paths. They buffer into `pending_replay_*` (Layer 1) and are applied in `@update_ff` (Layer 5). `rdy()` is always `True` — the IQ always accepts replay requests, buffering them.

> **Update (ADR o3_execute 0020 + 0028 + 0033, 2026-07-23):** The 5 LSQ→IQ feedback paths (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`) and `cacheUnblocked`/`translationCompleted` are ELIMINATED per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted) — the LSQ owns all re-execution (see the detailed ADR 0020 notice below). This elimination is part of the same supersession chain as `wb_wake_seqnum` (§3.2, ADR 0028/0033) and `fu_or_lsq_done_idx` (§3.7, ADR 0028/0033): the IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger, after which the LSQ owns all subsequent state. The replay table below is retained as historical reference.

> **ADR 0020 update (2026-07-06):** The 5 LSQ→IQ feedback paths (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`) are ELIMINATED. The LSQ now owns all re-execution — it detects stall/retry/block/unblock conditions and re-triggers load execution directly within the LSQ (via the LQ entry's `stalled`/`stalling_store_seq`/`pending_resp`/`resp_data` fields and `eff_addr_valid` transitions). The IQ is NOT in the re-execution loop. The `cacheUnblocked` and `translationCompleted` methods are also eliminated (the LSQ handles cache-unblock and translation-completion internally). The `state_deferredMemInsts`/`state_blockedMemInsts`/`state_retryMemInsts` replay lists (§4.7) and the `addReadyMemInst` helper are removed. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md).

| Method (CalleeIfcCL) | Args | Description |
|----------------------|------|-------------|
| `rescheduleMemInst` | `inst: DynInst` | TLB miss/fault: reset translation state, `can_issue=0`, `memDepUnit[tid].reschedule(inst.seqNum)` (H1: field bundle). |
| `replayMemInst` | `inst: DynInst` | `memDepUnit[tid].replay()`: bulk re-evaluation of all pending mem insts. |
| `retryMemInst` | `inst: DynInst` | Push to `state_retryMemInsts[cluster]`. Next `@update_ff` drains via `addReadyMemInst`. |
| `blockMemInst` | `inst: DynInst` | Cache blocked: `issued=0; can_issue=0`, push to `state_blockedMemInsts[cluster]`. |
| `cacheUnblocked` | — | Splice all `state_blockedMemInsts[*]` to `state_retryMemInsts[*]` (per-cluster). |
| `deferMemInst` | `inst: DynInst` | TLB walk in progress: push to `state_deferredMemInsts[cluster]`. |
| `translationCompleted` | — | Drain `state_deferredMemInsts[*]` via `addReadyMemInst`. (CL modeling choice: in C++ `translationCompleted` is a DynInst predicate; the CL model exposes it as an IQ CalleeIfcCL — LSQ notifies the IQ that deferred insts' translations are done.) |

### 3.9 Backward Bus → IQ (combinational / delayed)

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_iew_squash[tid]` | MaxThreads | Commit | Squash thread. **Lazy squash (pyisa ADR 0002):** the IQ stores `squash_boundary[tid] = bc_done_seqnum[tid]` (per-thread) and does NOT walk instList or clear entries. Squashed instructions are detected at issue time by comparing `inst.seqNum` against `squash_boundary[inst.tid]` (§5.5). Delayed by `commitToIEWDelay`. Broadcast to all clusters. |
| `bc_done_seqnum[tid]` | SeqNumWidth | Commit | Squash point seqnum — stored into `squash_boundary[tid]` (pyisa ADR 0002). |
| `bc_serialize_after_active[tid]` | MaxThreads | Commit | Hold younger instructions of `tid` from issuing (gate `can_issue` in select). |

### 3.10 IQ → Backward Bus (registered)

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) × MaxThreads | Per-thread free entry count (sum across clusters), for Rename throttling / SMT policy. |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) × MaxThreads | Per-thread used entry count (sum across clusters), for Commit SMT policy. |
| `iq_free_entries` | log2(IQSize+1) | Global free count (sum across clusters), same-cycle wire to IEW Dispatch. |
| `iq_has_ready` | 1 | Any cluster's ready queue non-empty OR any IQ entry with all `src_ready` set and `can_issue` set (regardless of `broadcast_wakeup_pending`, Issue 12 / round-2 C12 option 1). Not gated by serialize/broadcast. |
| `iq_fatal_error` | 1 | Asserted on double-produce / consumer-pool exhaustion / qualifier `11`. Latched; cleared only on reset. [Issue 19] |

### 3.11 IQ ↔ Scoreboard (dispatch-time only)

| Signal | Width | Description |
|--------|-------|-------------|
| `iqii_src_ready[MaxSrcRegs]` | MaxSrcRegs | Per-source initial readiness from Rename, carried in the `inst` bundle. Used by `addToDependents` to gate the per-cluster `regScoreboard` lookup. |

> The IQ does **not** query the main Scoreboard on the scheduling critical path. Initial readiness comes from Rename via `iqii_src_ready[]`; subsequent readiness changes are tracked by the **per-cluster** `regScoreboard` (Section 4.2). See O3_Execution_Spec §2.7 and §5.7.

> **regScoreboard is NOT a mirror of the main Scoreboard (R2-C2):** the IQ's per-cluster `regScoreboard` is the IQ's own cache, initialized to 0 (all busy) at reset. It catches the Rename→IQ-insert race window (when a producer completes between Rename and IQ insertion). The `iqii_src_ready[]` bits from Rename are authoritative during warm-up; `regScoreboard` converges as producers complete. Matches gem5 C++ (`inst_queue.cc:503-510` init to false with explicit justification, `inst_queue.hh:527-533` "a secondary scoreboard... should pretty much mirror the scoreboard that exists in the rename map"). The parent spec's description of the IQ regScoreboard as "initialized from the main Scoreboard" is misleading and is being fixed separately (R2-C2); the IQ spec is **correct**.

---

## 4. Internal Data Structures

All `state_*` variables are committed by `@update_ff` and read by `@update_once` and `CalleeIfcCL` `rdy()` guards. `pending_*` variables are written by `CalleeIfcCL` methods (Layer 1) or `@update_once` (Layer 4) and consumed by `@update_ff` (Layer 5) or `@update_once` (Layer 4).

**Per-cluster scoping (ADR 0008):** unless noted, each data structure below is **replicated per cluster** (`state_*[cluster]`). The IQ parent holds the cross-cluster coordination structures (cross-queue arbiter state §4.4, shared seqnum CAM §4.8, global counters §4.9).

### 4.1 Per-Cluster Dependency Graph (direct-indexed forwarding network, pyisa ADR 0002)

> **Update (ADR o3_execute 0033, 2026-07-23):** The phys-reg-indexed `dependGraph[phys_reg_flatIndex]` (head array + variable-length consumer pool) described below is superseded — it is not synthesizable (variable-length consumer lists) and indexes by the wrong dimension. Replaced by: (a) a **global IQ ID** assigned at dispatch, (b) a per-entry **`consumer_mask` 64-bit bitvector** forming a producer→consumers wake bus, and (c) **counter-based wakeup** via per-source `pending_src_count` decremented by `fu_real_complete` from FU/LSQ. The `state_dependGraph`/`state_consumerPool`/`state_consumerFreeList` structures and the `addToProducers`/`addToDependents`/`wakeDependents` chain-walk below are retained as historical reference for the pre-0033 model. See [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §3–§4.

Each cluster has its own dependency graph. The head array is **direct-indexed by physical register flat index** — this is a **direct-indexed forwarding network, NOT a traditional CAM** (pyisa ADR 0002, §2.5.6). Writeback (via `wb_wake_seqnum` → seqnum CAM → cluster routing → `wakeDependents`) directly looks up `state_dependGraph[c][dest_reg.flatIndex()]` to wake dependents — **O(1) lookup, no associative search**. Only entries for regs touched by that cluster's instructions are populated.

```
state_dependGraph[cluster][NumPhysRegs]:     # head array, SRAM-indexed by phys reg flat index
  .producer_valid   : 1
  .producer_seqnum  : SeqNumWidth
  .consumer_head    : log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE)  # ptr into cluster's consumer pool
  .wakeup_pending   : 1                                  # set when wakeup deferred (fanout > IQ_MAX_WAKEUP_FANOUT)

state_consumerPool[cluster][IQ_DEP_GRAPH_CONSUMER_POOL_SIZE]:
  .valid            : 1
  .consumer_seqnum  : SeqNumWidth
  .consumer_iq_idx  : log2(ClusterIQSize)               # back-pointer to cluster-local IQ entry
  .src_idx          : log2(MaxSrcRegs)                   # which source register
  .next             : log2(IQ_DEP_GRAPH_CONSUMER_POOL_SIZE)
state_consumerFreeList[cluster] : LIFO stack of pool indices
```

Operations (all applied in `@update_ff`): `setInst(idx, inst)` at `addToProducers`; `clearInst(idx)` at `wakeDependents` after chain drained (or at squash); `insert(idx, consumer)` at `addToDependents`; `pop(idx)` at `wakeDependents`; `remove(idx, inst)` at squash. `remove` walks the consumer chain for `idx`, splices out node(s) matching `inst.seqNum`, sets `state_consumerPool[cluster][node].valid = 0`, and pushes `node` to `state_consumerFreeList[cluster]` — `consumer_iq_idx` back-pointers are invalidated (C++ `dependGraph.remove` semantics). **Double-produce invariant**: `addToProducers` asserts `producer_valid == 0`; violation → `iq_fatal_error`.

### 4.2 Per-Cluster regScoreboard (shadow) — R2-C2

```
state_regScoreboard[cluster][NumPhysRegs] : 1   # 0 = busy, 1 = ready
```

Initialized to `0` (all busy) at reset. Set `0` at `addToProducers`; set `1` at `wakeDependents` after the consumer chain is fully drained. **No explicit squash rollback** — stale `0` entries for squashed producers are unreachable after Rename remaps the architected register, and are overwritten when the phys reg is re-allocated (see O3_Execution_Spec §2.7 and §5.7). The `iqii_src_ready[]` bits from Rename are authoritative during warm-up; `regScoreboard` converges as producers complete.

> **This is correct per R2-C2** (verified against `inst_queue.cc:503-510`). The IQ regScoreboard is the IQ's own cache, NOT a mirror of the main Scoreboard. It catches the Rename→IQ-insert race window. The parent spec's contradictory description is being fixed in a separate task; no change to the IQ spec.

### 4.3 Per-Cluster Ready Queues

Each cluster has per-op-class ready queues (scoped to that cluster's op-classes) plus a cluster-level age-ordered list (the cluster's "oldest" exposed to the cross-queue arbiter).

> **N×N age matrix for intra-cluster arbitration (pyisa ADR 0002, §2.5.5):** per-cluster arbitration uses an **N×N age matrix** (where N = `ClusterIQSize`), updated at allocation: the newest entry sets its row younger than all existing entries. This **replaces seqnum-based age comparison** for intra-cluster arbitration (the ready queues are still age-ordered, but the ordering is maintained via the age matrix rather than seqnum compares). Cross-cluster arbitration still uses the cross-queue age arbiter (5-way compare, §4.4) — unchanged. In HW, the N×N matrix is feasible for `ClusterIQSize ≤ 64` (4096 bits per cluster); for larger clusters, a comparator tree over the age matrix rows is used.

```
state_readyInsts[cluster][Num_OpClasses_In_Cluster] : deque<DynInstPtr>   # age-ordered (oldest front), min seqNum
state_ageMatrix[cluster][ClusterIQSize][ClusterIQSize] : 1                # N×N age matrix (pyisa ADR 0002);
                                                                          # ageMatrix[c][i][j]=1 means entry i older than j
state_listOrder[cluster] : sorted list of {op_class, oldest_seqnum}        # cluster-level age across the cluster's op-classes
state_queueOnList[cluster][Num_OpClasses_In_Cluster] : 1
```

In HW: each `readyInsts[cluster][op_class]` is an age-ordered CAM with a min-comparator tree (depth `log2(ClusterIQSize)`), OR — per pyisa ADR 0002 — the per-cluster N×N age matrix directly encodes relative age (no seqnum compare needed intra-cluster). `listOrder[cluster]` is a comparator tree across that cluster's valid op-class heads (depth `log2(Num_OpClasses_In_Cluster)`). The cross-queue age arbiter (§4.4) compares the 5 clusters' `listOrder` heads.

> **`update_listOrder(cluster, op_class, seqnum?)` semantics (round-2 C16):**
> - On `push_oldest` (new inst to a cluster's ready queue): if the queue was empty, insert `{op_class, seqnum}` into `state_listOrder[cluster]` at the position maintaining oldest-first ordering (by `oldest_seqnum`); set `state_queueOnList[cluster][op_class] = 1`. If non-empty, no change (new inst is younger than existing head).
> - On `pop_oldest` (issue/squash): if the queue is now empty, remove the entry from `state_listOrder[cluster]`; set `state_queueOnList[cluster][op_class] = 0`. If non-empty, update `oldest_seqnum` to the new head's seqnum and re-sort (move to correct position, matching C++ `moveToYoungerInst`).

### 4.4 Cross-Queue Age Arbiter (NEW, ADR 0008)

The cross-queue age arbiter is part of the IQ parent. It coordinates the 5 cluster IQs for global multi-issue. State is minimal:

```
state_arbiter_selection : list<{cluster, op_class, inst}>   # this cycle's selections (transient, @update_once only)
# No persistent state — the arbiter reads each cluster's state_listOrder head combinationally.
```

**Algorithm (combinational, in `@update_once`):**
```
def cross_queue_arbitrate():
    selected = []
    # Per-(cluster, op_class) skip mask: True = no free FU this cycle, do not revisit.
    # [round-3 C1 fix] Replaces the per-cluster cluster_skip[c] mask, which over-skipped
    # entire clusters (e.g., if IntAlu FUs were busy, IntDiv was missed). Now each
    # (cluster, op_class) pair is skipped independently, matching gem5's per-op-class
    # listOrder iteration (inst_queue.cc:875, 1010-1013).
    oc_skip = [[False]*Num_OpClasses_In_Cluster[c] for c in 0..4]
    # Per-(cluster, op_class) local peek pointer (combinational; advances within the loop).
    # [round-3 C2 fix] Replaces cluster_fupool[c].pop_oldest() — FUPool has no pop_oldest
    # method (fu_pool.hh:178 only declares getUnit). The ready-queue pop is deferred to
    # up_commit_issue() (§5.5) via pending_issue[]. This local advance just moves the
    # combinational peek so the next-oldest inst in the same op_class is visible to the
    # next iteration (fixes H4: same-cluster multi-issue).
    peek_idx = [[0]*Num_OpClasses_In_Cluster[c] for c in 0..4]
    while len(selected) < IssueWidth:
        candidates = []
        for c in 0..4:
            for oc in op_classes_of(c):
                if oc_skip[c][oc]: continue
                head = peek_cluster_oc_oldest(c, oc, peek_idx[c][oc])  # {seqnum, inst} or None
                if head is None: oc_skip[c][oc] = True; continue
                # pyisa ADR 0002: NO per-thread squash stall here — lazy squash detects
                # squashed instructions at issue time (§5.5) and issues them with
                # squashed=true (FUPool bypasses compute). The prior state_squashInProg[c][tid]
                # stall (round-2 C14) is removed — there is no walk to stall for.
                candidates.append((c, oc, head))
        if not candidates: break
        # Global age compare across ALL non-skipped (cluster, op_class) candidates.
        # select youngest seqNum (globally-oldest). The compare width is
        # sum_c(Num_OpClasses_In_Cluster[c]) (~18-20), depth log2(~20) ~= 5.
        c_win, oc_win, head_win = min(candidates, key=lambda x: x[2].seqnum)
        # Try FU allocation in the winning cluster (combinational CallerIfcCL)
        resp = cluster_fupool[c_win].getUnit(head_win.inst.op_class)
        if resp.no_capable:
            # spec issue; record no_capable_fu flag, proceed (fatal if commits)
            selected.append((c_win, oc_win, head_win, fu_idx=-1, op_latency=1,
                             pipelined=False, no_capable=True))
            peek_idx[c_win][oc_win] += 1     # advance local peek; state pop deferred to @update_ff
        elif resp.busy:
            oc_skip[c_win][oc_win] = True    # skip ONLY this (cluster, op_class); other oc's still eligible
            continue
        else:
            selected.append((c_win, oc_win, head_win, resp.fu_idx, resp.op_latency,
                             resp.pipelined, no_capable=False))
            peek_idx[c_win][oc_win] += 1
    return selected
```

> `peek_cluster_oc_oldest(c, oc, idx)` reads `state_readyInsts[c][oc]` at index `idx` without mutating state (combinational peek). `op_classes_of(c)` returns the set of op-classes belonging to cluster `c` per §2.1. (pyisa ADR 0002: the prior `head.inst.tid` per-thread squash-stall check — `state_squashInProg[c][tid]` — is removed; lazy squash detects squashed instructions at issue time in `up_select_issue`, §5.5.)

> The arbiter is a `sum_c(Num_OpClasses_In_Cluster[c])`-way age compare (~18-20 candidates, depth `log2(~20)` ≈ 5), replacing gem5's global `listOrder` comparator tree across `Num_OpClasses` (~80) entries. The per-(cluster, op_class) candidate set (round-3 C1 fix) preserves issue bandwidth that the prior per-cluster skip mask lost. The cluster-level `listOrder[cluster]` is internal to each cluster (depth `log2(Num_OpClasses_In_Cluster)`).

> **No `claimed[]` mask at the IQ parent (ADR 0008):** each cluster's FUPool handles same-cycle same-op-class allocations within that cluster. The IQ parent does not maintain a global mask.

### 4.5 Non-Speculative Tracking Map (per-cluster)

```
state_nonSpecInsts[cluster] : dict<SeqNumWidth → DynInstPtr>     # HW: small CAM indexed by seqnum
```

Inserted at `insertNonSpec`/`insertBarrier`; removed at `scheduleNonSpec` or squash.

### 4.6 Per-Entry State (per-cluster)

Each cluster's IQ entry (`state_iq_entry[cluster][ClusterIQSize]`) holds:

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry occupied |
| `inst` | ref | **Instruction object reference (pyisa ADR 0002).** Carries `seqNum`, `tid`, `op_class`, `phys_src_reg[]`, `phys_dest_reg[]`, `is_mem_ref`, `is_load`/`is_store`, `is_non_spec`/`is_barrier`, etc. — these are read from the object, NOT stored as separate IQ-entry fields. The dispatch bundle carries only this reference (no tid/seqnum/op_class Bits wires). |
| `src_ready[MaxSrcRegs]` | MaxSrcRegs | Per-source ready bit (set by `wakeDependents`/initial) |
| `mem_deps_ready` | 1 | Set by `mdu_wakeup`; checked by select for mem insts |
| `can_issue` | 1 | Eligible for select (set at insert for normal; at `scheduleNonSpec` for non-spec) |
| `issued` / `executed` / `can_commit` / `squashed` | 1 each | Lifecycle flags |
| `inIQ` | 1 | Entry is in the IQ (cleared at issue for non-mem; at completion for mem). Drives squash Path A/B vs issued-path routing (C++ `clearInIQ`, `dyn_inst.hh:810`). [Issue 17] |
| `fu_idx` | FUIdxWidth | Allocated FU (after issue) |
| `no_capable_fu` | 1 | Set when FUPool returned `no_capable` (C++ `setNoCapableFU()` at `inst_queue.cc:952-953`). Execute/Commit must check this flag and fault if the instruction reaches commit without being squashed. [round-2 C8] |
| `broadcast_wakeup_pending[MaxSrcRegs]` | MaxSrcRegs | Set when consumer pool overflowed for that src; gates issue (rare) |
| `entry_id` | LSQ-side index width | **Per-uop dispatch→issue state, WRITTEN BY THE LSQ's dispatch echo (W1).** The uop's ONE queue-entry id: `lq_idx` (VLQ entry) for a load, `vsq_id` (VSQ entry) for a store. Lives here because ADR 0043 §20's record split moved the per-uop half off the deleted VectorLSQ `uops[]` table — the reason `VecUopEntries` never sized it. Written at dispatch, read back by the LSQ at vector issue. **LSQ-side width: resolve against LSQv2 Block §2's one-width-home table (`LQIdxW`/`VsIdxW`); this spec defines no LSQ width locally.** |
| `mb_index` | LSQ-side index width | **WRITTEN BY THE SAME DISPATCH ECHO.** The uop's MergeBuffer merge-slot handle (allocated at dispatch `alloc_slot`), re-presented on the execute payload and read back at vector issue. Width from LSQv2 Block §2 (`MergeBufferSize`). |
| `dest_vec_reg` | PhysRegIdWidth | **WRITTEN BY THE SAME DISPATCH ECHO.** The uop's destination vector register (load path) / source vector register (store path) — the value the completion path needs after the LSQ has left the loop. |

> **LSQ→IQ write edge + addressing (declared by [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §3.1's `iq_dispatch_echo` row and §3.5(d); ADR 0043 §20 G-5 (i)).** The three rows above are written by the **dispatch echo (W1)**, whose payload is `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}`; the W1 row itself is the LSQ parent's to declare. **Addressing note:** the entry is reached by the **`cluster_id`/`iq_local_id` pair** — the same pair this spec's completion path already uses (`fu_real_complete(cluster_id, iq_local_id)`, §2.3/§4.8) and the pair the LSQ's **scalar** execute ports already carry. **ADR 0043 §20 G-5 (ii) adds that pair to both LSQ vector execute ports**, so the entry is addressable at vector issue as well; without it the three fields above would be written and unreachable. **Sizing consequence:** ADR 0043 §20's record split argues "the IQ's own depth is the bound" for this per-uop state — LSQv2 Block §2.2 states that argument is discharged **only once** the W1 echo writes these fields **and** both vector ports carry the addressing pair, i.e. only once this section declares them. **The producer of the addressing pair — the returning `iq_dispatch` interface (ADR 0033; integrated by ADR 0043 §20 G-39):** the pair is not supplied to the LSQ from nowhere — the IQ's per-cluster dispatch-insert interface **returns the local index on insert**, and Dispatch computes the global ID / the `(cluster_id, iq_local_id)` pair from that return and puts it on the insert ports (`insert_load`/`insert_store` carry it to the LSQ, mirroring the LSQ's own `insert_load`/`insert_store` G5 return-value pattern), so W1's echo has a source on the uop record. Concretely, per ADR 0033: the fire-and-forget shape §3.1/§5.2 describe (the slot chosen *inside* the `@update_ff` commit, the caller never learning it) **must change** — `iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]` becomes a **batched** call, one per non-empty cluster per cycle (Dispatch groups its dispatch-width instructions by target cluster); the method body combinationally scans the cluster's free slots in index order and returns up to `len(reqs)` distinct local indices with **no state mutation** (entries marked `valid=True` in `@update_ff`, the returned indices stored in `pending_inserts` paired with their reqs); `rdy()` is true iff the cluster has at least `len(reqs)` free slots counting pending inserts, else Dispatch blocks and retries the same batch next cycle; and for each returned `local_index` Dispatch computes the global id `cluster_base + local_index` in the same cycle and proceeds to producer dedup + `setProducer`. The pair then rides the insert ports, the LSQ stores it on the uop record, and §3.1's `iq_dispatch_echo` write edge addresses the entry with it. **Rejected alternative (ADR 0043 §20 G-39):** re-homing the fields on an in-LSQ record — it resurrects the per-uop parameter `VecUopEntries` was deleted for (§20 G-5 already said so).

> **ADR 0020 update (2026-07-06):** The `mem_deps_ready` field is ELIMINATED for memory instructions (always 1). Memory instructions become select-eligible as soon as `src_ready[]` is all set — no memory-dependency gate. The `mdu_wakeup` CalleeIfcCL that set this bit is removed (§3.3). StoreSet prediction and memory-dependency stalling move to the LSQ's `StoreSetCL` sub-block + LQ entry `stalled`/`pending_producers` fields. The `mem_deps_ready` bit remains only for non-memory dependencies (if any) — in the current model, non-memory instructions always set `mem_deps_ready = 1` at insert (see §5.2: `mem_deps_ready = !e.inst.isMemRef`), so the field is effectively always 1 for all instructions post-ADR-0020 and may be removed entirely in a future spec revision. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md).

> **seqNum / tid / op_class read from `inst` (pyisa ADR 0002, §2.5):** per pyisa ADR 0002, `seqNum`, `tid`, and `op_class` are NOT stored as separate fields in the IQ entry — they are read from the Instruction object reference (`inst.seqNum`, `inst.tid`, `inst.opClass`) whenever needed. seqnum is used ONLY for: (1) the issue-time squash check (compare `inst.seqNum` against `squash_boundary[inst.tid]`, §5.5), and (2) the `nonSpecInsts` key. The table rows for these fields in earlier revisions are subsumed by the `inst` reference row above. (The previous separate `seqNum`/`tid`/`op_class` rows are retained conceptually for HW realization — in RTL, the micro-op bits would be stored in the entry SRAM — but the CL model reads them from the object.)

> **`wb_outstanding` is global only (Issue 25):** the per-entry `wb_outstanding` field has been removed — it was unused (C++ has only the global `wbOutstanding`, `inst_queue.hh:517`). The global `state_wbOutstanding` (§4.9) is the sole counter.
>
> **`broadcast_wakeup_pending` scan cost (Issue 22):** the overflow scan is a parallel compare over `ClusterIQSize × MaxSrcRegs` bits per cluster. Area cost ≈ `ClusterIQSize × MaxSrcRegs` comparators per cluster; feasible for `ClusterIQSize ≤ 64`. For larger clusters, set `IQ_BROADCAST_WAKEUP_SCAN_CYCLES > 1` (multi-cycle sequential scan) or increase `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` to make overflow rare.
>
> **`broadcast_wakeup_pending` enqueue gate (round-2 C12, option 1):** `addIfReady` gates enqueue on `!any(broadcast_wakeup_pending)` (saves a ready-queue entry). To preserve `iq_has_ready` semantics, `iq_has_ready` (§3.10) ORs-in "any IQ entry with all `src_ready` set and `can_issue` set, regardless of `broadcast_wakeup_pending`" so almost-ready insts still signal readiness to IEW.

### 4.7 Memory Replay Lists (per-cluster) + Unified instList

```
state_instList[cluster][entry]  : UNIFIED per-cluster list (NOT per-thread — pyisa ADR 0002, §2.5.1).
                                   Single shared list per cluster IQ; threads' instructions interleave
                                   in insertion order. Exists ONLY to support FU/LSQ execution —
                                   keeping Instruction objects alive while they flow through the
                                   execute path. Object lifetime: Dispatch → FU/LSQ completion
                                   (NOT until Commit). Stored as per-IQ-entry pointers:
  state_iq_entry[cluster][iq_idx].prev     : log2(ClusterIQSize)   # INVALID if head
  state_iq_entry[cluster][iq_idx].next     : log2(ClusterIQSize)   # INVALID if tail
  state_iq_entry[cluster][iq_idx].instList_valid : 1               # entry holds a live instList ref
  state_instListHead[cluster]              : log2(ClusterIQSize)   # single head per cluster (not [tid])
  state_instListTail[cluster]              : log2(ClusterIQSize)   # single tail per cluster (not [tid])
state_deferredMemInsts[cluster]        : deque<DynInstPtr>     # awaiting TLB translation
state_blockedMemInsts[cluster]         : deque<DynInstPtr>     # cache-blocked
state_retryMemInsts[cluster]           : deque<DynInstPtr>     # ready to retry
state_instsToExecute                   : deque<DynInstPtr>     # IQ-internal drain tracking (see below)
```

> **Unified instList (pyisa ADR 0002, §2.5.1):** the `state_instList[cluster]` is a **single shared list per cluster IQ** — it is NOT indexed by `[tid]`. Threads' instructions interleave in insertion order; per-thread separation is the **ROB's** job, not instList's. The instList exists ONLY to keep Instruction objects alive for the FU/LSQ execute path; entries are released by `fu_or_lsq_done_idx` (§3.7) when FU/LSQ signals completion, NOT by a commit walk.

> **`state_instsToExecute` role in the ADR 0009 model:** with FU completion routed FUPool→WriteBack→IQ, this queue is **no longer the forwarding path to WriteBack** (WriteBack owns in-flight tracking via `ro_inst_issued` from ReadOperand — see [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.3). It is retained as the IQ's **internal drain-tracking** queue (§7.3 drain detection). Single-cycle ops (`op_latency == 1`) are pushed at issue commit (gated on `op_latency == 1`, Critical C3 fix §5.5); multi-cycle ops are pushed at `wb_wake_seqnum` receipt (§5.6). The queue is drained by `fu_or_lsq_done_idx` (§3.7) as instList entries are released.

> **`state_instList` HW realization (Issue 11, updated for pyisa ADR 0002):** with lazy squash (§5.10) and FU/LSQ-done release (§3.7), the instList is now a **simple insertion-order list** — no commit walk (head→tail popleft) and no squash walk (tail→head erase). Entries are appended at insert (Dispatch) and removed at `fu_or_lsq_done_idx` (FU/LSQ completion, including squashed-bypass completions). O(1) append + O(1) indexed clear (the FU/LSQ carries the `instList_idx`). A circular buffer with direct-indexed clear is the natural HW realization. The replay lists (`deferred`/`blocked`/`retry`) are FIFO and remain deques.

### 4.8 Shared Seqnum CAM (IQ parent) — ADR 0009

> **Update (ADR o3_execute 0033, 2026-07-23):** The shared seqnum CAM described below is superseded. Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (Draft, all questions resolved), wakeup routing uses the **global IQ ID pair `(cluster_id, iq_local_id)`** carried directly on `fu_real_complete` (fired by FU/LSQ into the IQ) — no seqnum→entry CAM lookup is needed. The seqnum CAM existed only to route `wb_wake_seqnum`/`mdu_wakeup` (both superseded — §3.2, §3.3) to the producing cluster. The `state_seqnum_cam` structure below is retained as historical reference for the pre-0033 model.

The IQ parent maintains a single shared seqnum CAM (not per-cluster) because `wb_wake_seqnum` (§3.2) and `mdu_wakeup` (§3.3) carry only a seqnum — they do not identify the cluster. The CAM routes the wakeup to the correct cluster.

```
state_seqnum_cam[SeqNumWidth → {cluster_id, cluster_iq_idx}]   # CAM, valid bit per entry
```

> **Seqnum→{cluster, iq_idx} lookup (Issue 10, updated for ADR 0008/0009):** allocated at `insert` (bind `seqNum → {cluster, cluster_iq_idx}`), cleared at `commit`/`squash`. This is the HW realization of `lookup_iq_idx_by_seqnum` (§5.4 MDU-wakeup path) and the `wb_wake_seqnum` completion path (§5.6). gem5 C++ avoids this CAM by carrying `DynInstPtr` directly in the MDU `memDepHash` and the `FUCompletion` event; the CL spec's seqnum-keyed interfaces (`mdu_wakeup(seqnum)`, `wb_wake_seqnum(seqnum)`) introduced the lookup. **R2-C3 resolution:** seqnum is the identifier (no `iq_idx` stored in FUPool or passed by WriteBack); this CAM is the IQ's responsibility. With ADR 0008's 5 clusters, the CAM is shared (not per-cluster) to avoid a 5-way parallel CAM on every `wb_wake_seqnum`.

> **CAM sizing:** the CAM has `IQSize` entries (sum across clusters). For `IQSize ≤ 128`, a single associative CAM is feasible. For larger IQs, partition by seqnum-hash into `NumBanks` banks (each bank CAMs its slice in parallel).

> **CAM does NOT store `op_latency` (round-3 C3 context):** the CAM entry is `{valid, cluster_id, cluster_iq_idx}` only. Once squash clears `valid = 0` (§5.10), the IQ cannot recover `op_latency` from a late-arriving `wb_wake_seqnum` for a squashed multi-cycle op. This is why the `decr_wb_outstanding` bit is carried on the `wb_wake_seqnum` interface (§3.2) rather than looked up from the CAM — WriteBack knows `op_latency` from its in-flight table and sends the bit alongside the seqnum.

### 4.9 Global Counters / Status (IQ parent + per-cluster)

| Variable | Scope | Width | Description |
|----------|-------|-------|-------------|
| `state_freeEntries` | parent | log2(IQSize+1) | Global free entry count (sum across clusters) |
| `state_count[cluster][tid]` | per-cluster | log2(ClusterIQSize+1) × MaxThreads | Per-cluster per-thread used count |
| `state_clusterFreeEntries[cluster]` | per-cluster | log2(ClusterIQSize+1) | Per-cluster free count |
| `state_cluster_free_list[cluster]` | per-cluster | LIFO stack of log2(ClusterIQSize) | Per-cluster IQ entry free list (round-3 C4 fix). `alloc_cluster_iq_entry(c)` pops from this stack at insert (§5.2); `fu_or_lsq_done_idx` (§3.7, §5.9) pushes recycled `iq_idx` back when FU/LSQ signals completion. Drives `state_clusterFreeEntries[c]` / `state_freeEntries` bookkeeping. (With pyisa ADR 0002, recycling is driven by FU/LSQ completion, NOT by a commit walk.) |
| `state_maxEntries[cluster][tid]` | per-cluster | log2(ClusterIQSize+1) × MaxThreads | Per-cluster per-thread cap (SMT policy) |
| `state_wbOutstanding` | parent | log2(IQSize+1) | Multi-cycle FU ops in flight across all clusters (drain detection) |
| `squash_boundary[tid]` | parent | SeqNumWidth × MaxThreads | **Lazy squash boundary (pyisa ADR 0002, §2.5.4).** Per-thread. Set from `bc_done_seqnum[tid]` when `bc_iew_squash[tid]` fires. At issue time, the IQ compares `inst.seqNum` against `squash_boundary[inst.tid]`; if `inst.seqNum > squash_boundary[inst.tid]`, the instruction is squashed and the issue bundle is marked `squashed=true` (FUPool bypasses compute). Replaces the prior `state_squashInProg[cluster][tid]` / `state_squashedSeqNum[cluster][tid]` walk-driven mechanism — there is no instList walk, so no per-cluster squash-in-progress flag. |
| `state_deferredWakePregs[cluster]` | per-cluster | small_queue<PhysRegIdWidth> | Deferred-wakeup resume queue (round-2 C7), depth `ClusterIQSize / IQ_MAX_WAKEUP_FANOUT + 1` (typically ≤ 8). Replaces O(NumPhysRegs) scan. |

> **SMT dynamic policy enforcement (round-2 C15):** for the Dynamic policy, `state_maxEntries[cluster][tid]` is recomputed at the start of each `@update_ff` edge based on per-thread demand: threads with higher `state_count[cluster][tid]` and pending dispatch requests receive a larger share, subject to `sum_tid(state_maxEntries[cluster][tid]) ≤ ClusterIQSize`. For Partitioned, fixed at reset (`ClusterIQSize/numThreads`). For Threshold, `ClusterIQSize × smtIQThreshold / 100` (fixed at reset). Matches C++ `IQUnit` policy enforcement.

### 4.10 MemDepUnit Sub-Components

One `MemDepUnitCL` instance per thread, instantiated and connected internally by the IQ parent. The IQ routes memory-instruction dispatch, completion, and violation events to the correct `memDepUnit[tid]` (and to the correct cluster — memory ops go to `MemIQ`). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md). The IQ exposes the MemDepUnit's `mdu_wakeup` output to its own `mdu_wakeup` CalleeIfcCL (Section 3.3).

> **ADR 0020 update (2026-07-06):** The MemDepUnit sub-component is DEPRECATED. The StoreSet predictor (SSIT/LFST/storeList/clear-counter) moves to the `StoreSetCL` sub-block of the LSQ. The per-instruction tracking layer (`memDeps`, `dependInsts`, `instsToReplay`, `pendingWakeups`, `iq_wakeup`, `memDepHash`, `instList`, `regsReady`, `stallCounter`, `squashed`) is ELIMINATED — the LQ/SQ entries own this state directly. The MDU CalleeIfcCL methods (`insert`, `insertNonSpec`, `insertBarrier`, `regsReady`, `nonSpecInstReady`, `issue`, `completeInst`, `reschedule`, `replay`) are eliminated — the LSQ handles these directly. The MDU CallerIfcCL outputs (`iq_wakeup[]`, `mdu_squash_done`, `mdu_drain_done`, `mdu_insert_full`) are eliminated. The `MemDepUnitCL` instance is no longer instantiated by the IQ parent. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) and [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) (deprecated — retained for historical reference and StoreSet predictor algorithm documentation).

---

## 5. Functionalities

### 5.1 Cluster Routing (Dispatch → cluster IQ)

The IQ parent routes each incoming instruction to exactly one cluster by op-class, using the ADR 0008 cluster table (§2.1):

```
# Canonical mapping: params.py O3Params.get_cluster_for_opclass(op_class_string)
# Returns: Cluster_Int(0), Cluster_Float(1), Cluster_Branch(2),
#          Cluster_Vector(3), Cluster_Mem(4), or -1 (NoNeedFU)
# Note (2026-07-13): IQ routing currently uses _ROUTE_PREFIXES with
# startswith() matching on a category string, not opClass. The intended
# fix is to call get_cluster_for_opclass() directly from Dispatch.
# Unmapped opClass → default route to IntIQ (R26 fix), not fatal error.

def route_to_cluster(inst):
    c = CLUSTER_OF_OP_CLASS[inst.opClass]
    if c is None:
        c = Cluster_Int    # default: IntIQ (R26)
    return c
```

All per-cluster operations (`insert`, `addToDependents`, `addToProducers`, `wakeDependents`, `addIfReady`, `fu_or_lsq_done_idx` instList release) are dispatched to the cluster returned by `route_to_cluster`. **Squash is lazy (pyisa ADR 0002)** — the IQ parent stores `squash_boundary[tid]` and detects squashed instructions at issue time; there is no per-cluster squash walk. **Commit does not touch the IQ** (Commit walks the ROB; instList release is via `fu_or_lsq_done_idx`). The IQ parent holds no per-entry state itself (only the cross-queue arbiter §4.4, shared seqnum CAM §4.8, `squash_boundary[tid]`, and global counters §4.9).

### 5.2 Dispatch Insert (normal / non-spec / barrier)

Callee methods (Layer 1) buffer into `pending_insert[]` (a fixed array of `MaxWidth` slots). `@update_ff` (Layer 5) processes each pending insert in program order, routing to the correct cluster.

```
# Layer 1: CalleeIfcCL method (combinational, called by Dispatch)
def insert(inst, src_ready[]):
    if not insert.rdy(): return            # count[tid] < maxEntries[tid] and freeEntries > 0
    slot = alloc_pending_slot()
    pending_insert[slot] = {inst, src_ready, qualifier=00}
    pending_insert_valid[slot] = True
    insert_ack[slot] = True                # combinational ack to Dispatch
# insertNonSpec / insertBarrier analogous (qualifier 01 / 10)

# Layer 5: @update_ff commits inserts to state_* (routed to cluster)
def up_commit_inserts():
    if reset: clear all state_iq_entry[*][*].valid, all state_freeEntries = IQSize, ...
    for slot in 0..MaxWidth-1 in program order:
        if not pending_insert_valid[slot]: continue
        e = pending_insert[slot]
        c = route_to_cluster(e.inst)
        iq_idx = alloc_cluster_iq_entry(c)              # from cluster's free list
        # pyisa ADR 0002: entry stores the inst reference; seqNum/tid/op_class read from inst
        state_iq_entry[c][iq_idx] = {valid=1, inst=e.inst, ...,
                                     src_ready[] = e.src_ready[],    # initial from Rename
                                     can_issue = (e.qualifier == 00),
                                     mem_deps_ready = !e.inst.isMemRef,  # non-mem don't need MDU
                                     ...}
        # pyisa ADR 0002: append to UNIFIED per-cluster instList (not per-thread).
        # Object lifetime: Dispatch → FU/LSQ completion (released by fu_or_lsq_done_idx, §3.7).
        state_instList[c].append_tail(iq_idx)           # single shared list per cluster IQ
        state_count[c][e.inst.tid] += 1
        state_clusterFreeEntries[c] -= 1
        state_freeEntries -= 1
        state_seqnum_cam[e.inst.seqNum] = {valid=1, cluster=c, cluster_iq_idx=iq_idx}  # shared CAM

        if e.qualifier == 00:        # Normal
            addToDependents(c, iq_idx, e.inst, e.src_ready[])
            addToProducers(c, iq_idx, e.inst)
            if e.inst.isMemRef:
                memDepUnit[e.inst.tid].insert(e.inst.seqNum, e.inst.tid, e.inst.isLoad,
                    e.inst.pc, e.inst.isReadBarrier, e.inst.isWriteBarrier,
                    e.inst.isHtmCmd, all(e.src_ready[]))    # H1: field bundle, not DynInst
                # MDU will push mdu_wakeup when mem deps resolve
            else:
                addIfReady(c, iq_idx)   # if all src_ready[] set, push to readyInsts[c][op_class]
        elif e.qualifier == 01:      # Non-speculative
            state_nonSpecInsts[c][e.inst.seqNum] = e.inst
            addToProducers(c, iq_idx, e.inst)                   # still register dest regs
            # skip addToDependents, skip addIfReady — wait for scheduleNonSpec
            if e.inst.isMemRef:
                memDepUnit[e.inst.tid].insertNonSpec(e.inst.seqNum, e.inst.tid, e.inst.isLoad,
                    e.inst.pc, e.inst.isReadBarrier, e.inst.isWriteBarrier,
                    e.inst.isHtmCmd, all(e.src_ready[]))    # H1: field bundle
        elif e.qualifier == 10:      # Barrier
            memDepUnit[e.inst.tid].insertBarrier(e.inst.seqNum, e.inst.tid,
                e.inst.isReadBarrier, e.inst.isWriteBarrier,
                e.inst.isHtmCmd)     # H1: field bundle; MUST be first
            state_nonSpecInsts[c][e.inst.seqNum] = e.inst
            addToProducers(c, iq_idx, e.inst)
            # skip addToDependents, skip addIfReady
        pending_insert_valid[slot] = False    # Layer 5 clears (it's the consumer)
```

> **`recordProducer` path (Issue 8):** IEW calls `recordProducer(inst)` for instructions that bypass IQ scheduling but still produce a destination register (e.g. NOP-with-dest, per parent spec §3.1 NOP path; C++ `iew.cc:1058`). The method calls only `addToProducers` (routed to `route_to_cluster(inst)`) — no IQ entry is allocated, no `addToDependents`/`addIfReady`, no seqnum CAM entry. This prevents consumer deadlock for dest regs of bypassed instructions. For canonical RISC-V `nop`/`c.nop` (no dest regs) `recordProducer` is a no-op.

### 5.3 Dependency Registration (per-cluster)

```
addToDependents(c, iq_idx, inst, src_ready[]):
    for i in 0..inst.numSrcRegs-1:
        if inst.phys_src_reg[i].isAlwaysReady: continue  # fixed-mapping reg, no producer lifecycle (C++ 1473)
        if src_ready[i]: continue                        # Rename said ready; skip
        if state_regScoreboard[c][inst.phys_src_reg[i]]:    # producer already wrote back
            state_iq_entry[c][iq_idx].src_ready[i] = 1
            continue
        # producer still in flight: register as consumer
        if consumerPoolHasFree(c):
            node = state_consumerFreeList[c].pop()
            state_consumerPool[c][node] = {valid=1, consumer_seqnum=inst.seqNum,
                                          consumer_iq_idx=iq_idx, src_idx=i,
                                          next=state_dependGraph[c][phys_src_reg[i]].consumer_head}
            state_dependGraph[c][phys_src_reg[i]].consumer_head = node
        else:
            # overflow fallback: force-set src_ready, set broadcast_wakeup_pending
            state_iq_entry[c][iq_idx].src_ready[i] = 1
            state_iq_entry[c][iq_idx].broadcast_wakeup_pending[i] = 1

addToProducers(c, iq_idx, inst):
    for d in 0..inst.numDestRegs-1:
        preg = inst.phys_dest_reg[d]
        if preg.isAlwaysReady: continue                  # fixed-mapping reg (C++ 1517)
        assert not state_dependGraph[c][preg].producer_valid      # double-produce → fatal
        state_dependGraph[c][preg].producer_valid = 1
        state_dependGraph[c][preg].producer_seqnum = inst.seqNum
        state_dependGraph[c][preg].consumer_head = INVALID
        state_dependGraph[c][preg].wakeup_pending = 0
        state_regScoreboard[c][preg] = 0                          # mark busy
```

### 5.4 Wakeup (register + memory)

Producer-completion wakeups (from WriteBack via `wb_wake_seqnum`, ADR 0009) are buffered via the `wakeDependents` CalleeIfcCL (Layer 1) into `pending_wake[]`. MDU wakeups via `mdu_wakeup` CalleeIfcCL into `pending_mdu_wake[]`. Both are applied in `@update_ff` (Layer 5). The shared seqnum CAM (§4.8) routes each wakeup to the correct cluster.

**LSQ/FU completion unpack (F6-4):** the IQ receives one `fu_real_complete` call/cycle carrying vec[W] of {valid, cluster_id, iq_local_id} (W = `iq_completion_port_width`, parameter, value TBD); the IQ unpacks the vector into per-producer mask broadcasts — one broadcast per valid pair, no ORing of pairs into a single broadcast.

| Port | Caller | Payload | Rate | Semantics |
|---|---|---|---|---|
| `fu_real_complete` | LRQ (Parent W23) | `fu_real_complete(tid, vec[W]: [(valid, cluster_id, iq_local_id)])` — one call/cycle; the IQ unpacks the vector into per-producer mask broadcasts — one broadcast per valid pair, no ORing | 1 call/cycle | LSQ/FU completion intake (ADR 0033 + ADR §20 G-52): each valid pair wakes its producer's consumers. |

```
# Layer 5: @update_ff applies pending wakeups to state_*
def up_apply_wakeups():
    # --- Resume deferred wakeups from prior cycles (CL-only; gem5 has no fanout cap) ---
    # When a prior cycle's drain hit IQ_MAX_WAKEUP_FANOUT, wakeup_pending was left set
    # and the consumer chain is still non-empty. Resume draining here BEFORE consuming
    # pending_wake[], otherwise the unconsumed tail deadlocks. wakeup_pending is only
    # set when producer_valid == 1 (producer genuinely complete, chain being drained).
    # Squash (§5.10) clears producer_valid and wakeup_pending together, so a squashed
    # producer is never resumed.
    # [round-2 C7] Iterate state_deferredWakePregs[c] queue instead of all NumPhysRegs.
    for c in 0..4:
        for preg in state_deferredWakePregs[c]:              # small queue, not full scan
            drained = 0
            while state_dependGraph[c][preg].consumer_head != INVALID and drained < IQ_MAX_WAKEUP_FANOUT:
                node = state_dependGraph[c][preg].consumer_head
                cq_idx = state_consumerPool[c][node].consumer_iq_idx
                src_i  = state_consumerPool[c][node].src_idx
                state_iq_entry[c][cq_idx].src_ready[src_i] = 1
                state_dependGraph[c][preg].consumer_head = state_consumerPool[c][node].next
                state_consumerPool[c][node].valid = 0
                state_consumerFreeList[c].push(node)
                addIfReady(c, cq_idx)
                drained += 1
            if state_dependGraph[c][preg].consumer_head == INVALID:
                state_dependGraph[c][preg].producer_valid = 0
                state_dependGraph[c][preg].wakeup_pending = 0
                state_regScoreboard[c][preg] = 1       # mark ready
                state_deferredWakePregs[c].pop(preg)   # remove from deferred queue
            # else: still deferred; resume continues next cycle
    # --- Register-dependency wakeups (from WriteBack via wb_wake_seqnum, ADR 0009) ---
    for w in 0..WritebackWidth-1:
        if not pending_wake_valid[w]: continue
        sn = pending_wake_seqnum[w]                     # seqnum only (no DynInstPtr, no iq_idx)
        decr = pending_wake_decr_wb_outstanding[w]      # C3 fix: 1 = multi-cycle op (op_latency > 1)
        entry = state_seqnum_cam[sn]                    # shared CAM → {cluster, cluster_iq_idx}
        if not entry.valid:                              # stale wakeup (squashed/committed)
            # C3 fix: STILL decrement wbOutstanding if multi-cycle — matches gem5's
            # unconditional --wbOutstanding at inst_queue.cc:830. The CAM entry was cleared
            # by squash (§5.10) or commit (§5.9), but the FU was real and completed.
            if decr: state_wbOutstanding -= 1
            pending_wake_valid[w] = False; continue
        c = entry.cluster; iq_idx = entry.cluster_iq_idx
        inst = state_iq_entry[c][iq_idx].inst           # recover DynInstPtr from entry
        # pyisa ADR 0002 (lazy squash): if inst.squashed (set at issue time §5.5), STILL walk the
        # consumer chain — squashed completions must propagate wakeup to dependents (who may also
        # be squashed and bypassed), per ADR 0002: "still call wakeDependents." This is a change
        # from the prior squash-walk model, which cleared dest regs at squash time and could skip
        # the walk. With lazy squash, dest regs are NOT cleared at squash time, so the consumer
        # chain is intact and MUST be drained to wake squashed dependents (otherwise they'd leak
        # in the IQ with src_ready=0, never selected, never released by fu_or_lsq_done_idx).
        # However, skip the mem/barrier MDU side-effects for squashed instructions (a squashed
        # mem inst does not really complete in the MDU). Still handle wbOutstanding per C3 fix.
        if inst.squashed:
            if decr: state_wbOutstanding -= 1
            # FALL THROUGH to the consumer-chain walk below (skip mem/barrier side-effects).
        else:
            # mem/barrier completion side-effects (round-1 if/elif fix, C++ 1097-1109):
            if inst.isMemRef:
                memDepUnit[inst.tid].completeInst(inst.seqNum, inst.tid, inst.isStore,    # H1: field bundle
                    inst.isAtomic, inst.isReadBarrier, inst.isWriteBarrier, inst.isHtmCmd)  # C++ 1097-1099
                inst.inIQ = 0; inst.memOpDone = 1           # clearInIQ/memOpDone (C++ 1103-1104)
            elif inst.isReadBarrier or inst.isWriteBarrier:
                memDepUnit[inst.tid].completeInst(inst.seqNum, inst.tid, inst.isStore,    # H1: field bundle
                    inst.isAtomic, inst.isReadBarrier, inst.isWriteBarrier, inst.isHtmCmd)  # C++ 1106-1108
        for d in 0..inst.numDestRegs-1:
            preg = inst.phys_dest_reg[d]
            if inst.destIsAlwaysReady[d]: continue
            # drain consumer chain up to IQ_MAX_WAKEUP_FANOUT per cycle
            drained = 0
            while state_dependGraph[c][preg].consumer_head != INVALID and drained < IQ_MAX_WAKEUP_FANOUT:
                node = state_dependGraph[c][preg].consumer_head
                cq_idx = state_consumerPool[c][node].consumer_iq_idx
                src_i  = state_consumerPool[c][node].src_idx
                state_iq_entry[c][cq_idx].src_ready[src_i] = 1
                # free node
                state_dependGraph[c][preg].consumer_head = state_consumerPool[c][node].next
                state_consumerPool[c][node].valid = 0
                state_consumerFreeList[c].push(node)
                addIfReady(c, cq_idx)                  # enqueue if all src_ready and can_issue
                drained += 1
            if state_dependGraph[c][preg].consumer_head == INVALID:
                state_dependGraph[c][preg].producer_valid = 0
                state_dependGraph[c][preg].wakeup_pending = 0
                state_regScoreboard[c][preg] = 1       # mark ready
            else:
                state_dependGraph[c][preg].wakeup_pending = 1   # defer; resume next cycle
                state_deferredWakePregs[c].push(preg)            # [round-2 C7]
        # broadcast-wakeup scan for overflow entries (rare; gated by OR of pending flags)
        # [Issue 24] broadcast_wakeup_pending is the per-entry MaxSrcRegs bit-vector;
        # `any(...)` is an OR-reduction over MaxSrcRegs bits, scoped to state_iq_entry[c][iq_idx].
        if any state_iq_entry[c][*].broadcast_wakeup_pending set:
            for ciq in 0..ClusterIQSize-1:
                if any state_iq_entry[c][ciq].broadcast_wakeup_pending:
                    for i in 0..MaxSrcRegs-1:
                        if state_iq_entry[c][ciq].broadcast_wakeup_pending[i] \
                           and state_regScoreboard[c][state_iq_entry[c][ciq].phys_src_reg[i]]:
                            state_iq_entry[c][ciq].broadcast_wakeup_pending[i] = 0
                    addIfReady(c, ciq)
        # Forward completion to instsToExecute (multi-cycle path only; gated on decr_wb_outstanding)
        # C3 fix: this push and the wbOutstanding decrement are for multi-cycle ops ONLY
        # (decr == 1, i.e. op_latency > 1). Single-cycle ops (decr == 0) are pushed at issue
        # commit (§5.5) gated on op_latency == 1; they do NOT reach this path.
        # pyisa ADR 0002: skip for squashed instructions — wbOutstanding was already decremented
        # in the `if inst.squashed:` branch above (squashed bypass completes in 1 cycle regardless
        # of op_latency; the decr bit from WriteBack reflects the original op_latency, but the
        # bypass is instant, so we decrement once in the squashed branch and skip this block).
        if decr and not inst.squashed:
            state_instsToExecute.push(inst)             # multi-cycle: completed, drain-track
            state_wbOutstanding -= 1                    # multi-cycle op drained
        pending_wake_valid[w] = False

    # --- Memory-dependency wakeups (from MemDepUnit, arrived this cycle) ---
    for m in 0..MDU_WakeupWidth-1:
        if not pending_mdu_wake_valid[m]: continue
        sn = pending_mdu_wake_seqnum[m]
        entry = state_seqnum_cam[sn]
        if not entry.valid: pending_mdu_wake_valid[m] = False; continue
        c = entry.cluster; iq_idx = entry.cluster_iq_idx
        state_iq_entry[c][iq_idx].mem_deps_ready = 1
        addReadyMemInst(c, iq_idx)                    # push to readyInsts[c][op_class]
        pending_mdu_wake_valid[m] = False
```

`addIfReady(c, iq_idx)`:
```
e = state_iq_entry[c][iq_idx]
if not e.can_issue or e.squashed: return
if e.is_mem_ref:
    # [Issue 16] Route mem-inst readiness through the MDU so it controls the final
    # enqueue (matches C++ inst_queue.cc:1543-1552). The MDU pushes mdu_wakeup when
    # memDeps==0 && regsReady, which routes through addReadyMemInst (below).
    memDepUnit[e.tid].regsReady(e.inst.seqNum)    # H1: field bundle (seqnum only)
    return
if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):
    state_readyInsts[c][e.op_class].push_oldest(e)
    update_listOrder(c, e.op_class, e.seqNum)
```

> **if/elif structure (round-1 carry-over):** the `if inst.isMemRef … elif inst.isReadBarrier or inst.isWriteBarrier …` structure matches gem5 C++ `inst_queue.cc:1097-1109` exactly. The `clearInIQ`/`memOpDone` side-effects fold into the `if isMemRef` branch (C++ 1103-1104); the barrier branch only calls `completeInst` (C++ 1106-1108). Two separate `if`s (without `elif`) would double-fire `completeInst` for a mem-ref that is also a barrier; the `elif` prevents this.

### 5.5 Select: Cross-Queue Age Arbitration + Per-Cluster FU Allocation

Select runs **combinationally** in `@update_once` (Layer 4) on the committed `state_*`. The cross-queue age arbiter (§4.4) selects globally-oldest across the 5 clusters up to `IssueWidth`; for each selection, the winning cluster's FUPool allocates an FU (combinational `getUnit`). The IQ pushes the issue bundle to ReadOperand and **buffers the issue decision into `pending_issue[]`** for state mutation. **No `state_*` mutation happens in `@update_once`**; only `pending_*` writes and `CallerIfcCL` calls. Issue width bounds the loop.

```
# Layer 4: @update_once — cross-queue select + issue (combinational, reads state_*, writes pending_issue[])
def up_select_issue():
    issued_insts = []                              # bundle to send to ReadOperand (CallerIfcCL)
    pending_issue_count = 0
    selected = cross_queue_arbitrate()             # §4.4 — returns up to IssueWidth selections
    for (c, oc, head, fu_idx, op_latency, pipelined, no_capable) in selected:
        inst = head.inst
        # pyisa ADR 0002: LAZY SQUASH — issue-time detection against squash_boundary[tid].
        # Read inst.tid + inst.seqNum from the Instruction object. If squashed, mark the
        # issued bundle with squashed=true (FUPool bypasses compute but still signals done).
        is_squashed = (squash_boundary[inst.tid] is set
                       and inst.seqNum > squash_boundary[inst.tid])
        if is_squashed:
            # Do NOT pop-and-skip — issue with squashed=true so FUPool bypasses compute
            # and still sends fu_or_lsq_done_idx to release the instList entry (§3.7).
            inst.squashed = 1                      # set flag on object for downstream blocks
        if bc_serialize_after_active[inst.tid] and not is_squashed: continue   # serialization gate
        # No_OpClass / NoNeedFU: skip FU allocation entirely
        if inst.op_class == No_OpClass:
            fu_idx = -1; op_latency = 1; pipelined = False      # NoNeedFU
        # FU allocation already done in cross_queue_arbitrate() (combinational CallerIfcCL to cluster FUPool)
        # NoCapableFU flag (round-2 C8): set on the inst for Commit-time fault detection
        if no_capable:
            inst.no_capable_fu = 1                           # C++ setNoCapableFU() at inst_queue.cc:952-953
        # Buffer issue decision (state mutation deferred to @update_ff)
        pending_issue[pending_issue_count] = {
            kind: ISSUE, c, inst, op_class: oc, fu_idx, op_latency, pipelined,
            squashed: is_squashed}
        pending_issue_count += 1
        issued_insts.append((inst, is_squashed))   # bundle for ReadOperand (inst + squashed flag)
        # CallerIfcCL calls (same-cycle, cluster FUPool / ReadOperand consume immediately):
        # Free FU now (end-of-cycle) unless multi-cycle AND non-pipelined
        # (non-pipelined multi-cycle FU is freed by FUPool on completion; ADR 0009 routes via WriteBack)
        # Squashed-bypass instructions still occupy an FU slot for the bypass cycle (op_latency=1).
        if fu_idx >= 0 and (op_latency == 1 or pipelined):
            cluster_fupool[c].freeUnitNextCycle(fu_idx)
        if inst.is_mem_ref and not is_squashed:
            memDepUnit[inst.tid].issue(inst.seqNum, inst.isStore)       # H1: field bundle; notify MDU
    # push issue bundle to ReadOperand (1-cycle registered at ReadOperand side) — ADR 0007
    if issued_insts:
        s.readoperand.issue_req(valid=1, insts=[i for i,_ in issued_insts],
                                squashed=[s for _,s in issued_insts], size=len(issued_insts))
    pending_issue_count_valid = pending_issue_count
```

The `@update_ff` block (Layer 5) commits `pending_issue[]` — this is where `state_wbOutstanding`, `state_iq_entry[][].issued/inIQ/fu_idx`, `state_readyInsts[][]/state_listOrder[]` updates, `state_instsToExecute.push()` (gated on `op_latency == 1`), and seqnum CAM cleanup actually happen:

```
# Layer 5: @update_ff — commit issue decisions
def up_commit_issue():
    for k in 0..pending_issue_count_valid-1:
        d = pending_issue[k]
        # pyisa ADR 0002: no POP_SQUASHED branch — lazy squash issues all selected
        # instructions (squashed ones carry squashed=true; FUPool bypasses compute).
        # ISSUE
        c = d.c; inst = d.inst; iq_idx = state_seqnum_cam[inst.seqNum].cluster_iq_idx
        state_iq_entry[c][iq_idx].issued = 1
        state_iq_entry[c][iq_idx].fu_idx = d.fu_idx
        if not inst.is_mem_ref: state_iq_entry[c][iq_idx].inIQ = 0   # clearInIQ
        # [round-3 C4 fix] inIQ=0 marks the entry as "left the scheduler" but does NOT free
        # the IQ entry slot. The entry is retained until fu_or_lsq_done_idx (§3.7, §5.9)
        # recycles it when FU/LSQ signals completion (pyisa ADR 0002 — Commit no longer
        # walks instList). The seqnum CAM entry is also kept until fu_or_lsq_done_idx —
        # it's needed for wb_wake_seqnum routing (§5.4).
        state_readyInsts[c][d.op_class].pop_oldest()
        update_listOrder(c, d.op_class)
        # CRITICAL C3 FIX: gate the instsToExecute push on op_latency == 1 ONLY.
        # Multi-cycle ops are pushed at wb_wake_seqnum receipt (§5.4 up_apply_wakeups),
        # NOT here. Previous spec pushed unconditionally → double-push for multi-cycle.
        # C++ evidence: inst_queue.cc:937-939 pushes only inside the op_latency==1 branch;
        # inst_queue.cc:841-842 pushes multi-cycle at completion.
        # pyisa ADR 0002: squashed-bypass instructions (op_latency=1) are also pushed
        # here — fu_or_lsq_done_idx will release them from instsToExecute + instList.
        if d.op_latency == 1:
            state_instsToExecute.push(inst)        # single-cycle: completed, drain-track
        else:
            state_wbOutstanding += 1
            # non-pipelined FU busy-bit is self-cleared by the FUPool on completion (C3);
            # the IQ tracks nothing per-inst. Completion arrives via wb_wake_seqnum (§5.4).
        # pipelined FU already freed via freeUnitNextCycle CallerIfcCL in @update_once
        # non-pipelined FU freed by FUPool on completion (signalled to WriteBack, then IQ)
    pending_issue_count_valid = 0                  # Layer 5 clears (last consumer)
```

> **Critical C3 fix (round-2):** the `state_instsToExecute.push(inst)` at issue commit is now gated on `d.op_latency == 1`. Multi-cycle ops are NOT pushed here; they are pushed at `wb_wake_seqnum` receipt (§5.4). Previous spec pushed in both paths → double-push for multi-cycle ops, which broke drain detection (`instsToExecute` never emptied while `wbOutstanding` returned to 0). Verified against C++ `inst_queue.cc:937-942` (single-cycle push inside `op_latency == 1` branch) and `inst_queue.cc:841-842` (multi-cycle push at completion).

### 5.6 Completion Handling (wb_wake_seqnum from WriteBack) — ADR 0009

Per ADR 0009, the IQ **no longer receives `fu_complete_*` from the FUPool**. FU completion routes FUPool→WriteBack→IQ. WriteBack processes the completion (PhysRegFile write, Scoreboard set, ROB update) and signals the IQ via `wb_wake_seqnum` (§3.2). The IQ's only completion responsibility is `wakeDependents` (walk the producer's dep graph consumer chains) + decrement `wbOutstanding` for drain detection.

The `wakeDependents` CalleeIfcCL method buffers into `pending_wake[]`. `@update_ff` processes it inside `up_apply_wakeups` (§5.4) — the per-dest-reg consumer-chain walk, the mem/barrier side-effects (if/elif), the regScoreboard update, the broadcast-wakeup scan, and the multi-cycle `instsToExecute.push()` + `wbOutstanding -= 1` all happen there.

> **Squash-check deviation (Issue 12, updated for pyisa ADR 0002):** the `if inst.squashed: drop` check is a **deliberate CL deviation** from gem5 C++ — `processFUCompletion` (`inst_queue.cc:822-843`) does NOT check squash and unconditionally decrements `wbOutstanding` / pushes to `instsToExecute`. With pyisa ADR 0002's **lazy squash** model (§2.5.4, §5.10), the IQ's `wakeDependents` STILL walks the consumer chain for squashed completions (per ADR 0002: "still call wakeDependents to propagate wakeup to dependents, who may also be squashed and bypassed") because dest regs are NOT cleared at squash time — there is no instList/dep-graph walk at squash, only `squash_boundary[tid]` is stored (§5.10). Squashed completions (a) skip the mem/barrier MDU side-effects (the `if inst.isMemRef`/`elif` block, §5.4), (b) decrement `wbOutstanding` once in the `if inst.squashed:` branch, and (c) skip the `instsToExecute.push()` and the second `wbOutstanding -= 1` via the `if decr and not inst.squashed:` gate at the end of §5.4 (squashed bypass completes in 1 cycle regardless of `op_latency`, so a single decrement is correct). Walking the chain wakes squashed dependents so they can be issued with `squashed=true` (§5.5) and eventually released via `fu_or_lsq_done_idx` (§3.7) — without this walk, squashed dependents would leak in the IQ with `src_ready=0`, never selected, never released. (Aligning with C++ exactly — dropping the check entirely and letting drain tracking discard squashed insts — is an alternative; the chosen form is safer for the CL model.)

> WriteBack then asserts `wb_sb_set_req` / `wb_rob_update` to Scoreboard / ROB directly (not via the IQ). The IQ is NOT on the writeback datapath; it only consumes `wb_wake_seqnum` for wakeDependents.

### 5.7 Non-Speculative Release (`scheduleNonSpec`)

```
# Layer 1: CalleeIfcCL, buffers into pending_nonSpec[]
def scheduleNonSpec(seqnum, tid):
    pending_nonSpec = {seqnum, tid}; pending_nonSpec_valid = True

# Layer 5: @update_ff
def up_apply_nonSpec():
    if pending_nonSpec_valid:
        entry = state_seqnum_cam[pending_nonSpec.seqnum]
        if not entry.valid: pending_nonSpec_valid = False; return
        c = entry.cluster; iq_idx = entry.cluster_iq_idx
        inst = state_iq_entry[c][iq_idx].inst
        inst.at_commit = 1; inst.can_issue = 1
        if inst.is_mem_ref:
            memDepUnit[inst.tid].nonSpecInstReady(inst.seqNum)   # H1: field bundle; MDU will push mdu_wakeup
        else:
            addIfReady(c, iq_idx)                      # enqueue (srcs guaranteed ready)
        pending_nonSpec_valid = False
```

### 5.8 Memory Replay

Five replay paths, each invoked by Execute/LSQ via CalleeIfcCL (§3.8) into the IQ, routed to the `MemIQ` cluster:

> **ADR 0020 update (2026-07-06):** This entire section (§5.8) is ELIMINATED by ADR 0020. The 5 LSQ→IQ feedback paths (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`) and the `cacheUnblocked`/`translationCompleted` methods are removed. The LSQ now owns all re-execution — it detects stall/retry/block/unblock conditions and re-triggers load execution directly within the LSQ (via the LQ entry's `stalled`/`stalling_store_seq`/`pending_resp`/`resp_data`/`eff_addr_valid` fields and the `dependents` bit-vector broadcast from SQ entries). The `state_deferredMemInsts`/`state_blockedMemInsts`/`state_retryMemInsts` replay lists (§4.7) and the `addReadyMemInst` helper are removed. The table below is retained as historical reference for the pre-ADR-0020 model. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md).

| Path | Entry method | Behavior |
|------|--------------|----------|
| **Reschedule** | `rescheduleMemInst(inst)` | TLB miss/fault: reset translation state, `can_issue=0`, `memDepUnit[tid].reschedule(inst.seqNum)` (H1: field bundle). MDU re-evaluates → `mdu_wakeup` re-enqueues. |
| **Replay** | `replayMemInst(inst)` | `memDepUnit[tid].replay()`: bulk re-evaluation of all pending mem insts (e.g., after a store completes). |
| **Retry** | `retryMemInst(inst)` | Push to `state_retryMemInsts[MemIQ]`. Next `@update_ff` drains via `addReadyMemInst`. |
| **Block** | `blockMemInst(inst)` | Cache blocked: `issued=0; can_issue=0`, push to `state_blockedMemInsts[MemIQ]`. On `cacheUnblocked()`, splice all to `state_retryMemInsts[MemIQ]`. |
| **Defer** | `deferMemInst(inst)` | TLB walk in progress: push to `state_deferredMemInsts[MemIQ]`. When `translationCompleted()`, drain via `addReadyMemInst`. |

> **Replay drain ordering (round-2 C10):** `@update_ff` always drains `state_deferredMemInsts[MemIQ]` (checking `translationCompleted`) then `state_retryMemInsts[MemIQ]` (checking `isSquashed`) before the next cycle's select. `state_blockedMemInsts[MemIQ]` is **NOT** drained directly — `cacheUnblocked()` splices it into `state_retryMemInsts[MemIQ]` first (Block path above), matching C++ `inst_queue.cc:1244, 1264-1273`.

### 5.9 instList Release (`fu_or_lsq_done_idx`) — pyisa ADR 0002

Replaces the prior "Commit Notification" walk (pyisa ADR 0002). The IQ **does not receive `commit_seqnum[tid]`** — Commit walks the ROB, not instList. Instead, FU or LSQ signals completion via `fu_or_lsq_done_idx` (§3.7), carrying the `instList_idx` (direct index, NOT a seqnum). The IQ clears the instList entry, drops the Instruction object reference (Python GC frees it), and recycles the IQ entry slot.

> **ADR 0020 update (2026-07-06):** For MEMORY instructions, the IQ releases the instList entry at FIRST-ISSUE time (not at completion). Per ADR 0020 §5: "Once first-issue happens, the IQ releases the instList entry. The LSQ owns all subsequent re-execution state." The `fu_or_lsq_done_idx` signal from the LSQ fires at first-issue for memory instructions — triggering instList entry release + IQ entry slot recycling + seqnum CAM clear — NOT at memory-access completion. The LSQ owns all subsequent re-execution, completion, and WriteBack in-flight tracking. For NON-MEMORY instructions (FU compute), `fu_or_lsq_done_idx` still fires at completion (after FU compute), unchanged — the pseudo-code below describes the pre-ADR-0020 model where fu_or_lsq_done_idx fires at completion for both FU and LSQ; under ADR 0020, the LSQ path fires at first-issue instead. See [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) and §3.7 callout for the timing nuance.

```
def fu_or_lsq_done_idx(instList_idx):      # CalleeIfcCL (FU/LSQ → IQ, §3.7), buffered into pending_done_idx[]
    pending_done_idx = {instList_idx}; pending_done_idx_valid = True

# @update_ff — route to cluster; clear instList entry; recycle IQ entry slot
def up_apply_done_idx():
    if pending_done_idx_valid:
        # The instList_idx encodes the cluster (the FU/LSQ got it from the issue bundle,
        # which carried the cluster_id). Decode cluster + cluster-local iq_idx.
        c = cluster_of(pending_done_idx.instList_idx)
        iq_idx = local_idx_of(pending_done_idx.instList_idx)
        inst = state_iq_entry[c][iq_idx].inst
        # Clear the unified instList entry (pyisa ADR 0002): drop the object reference.
        state_instList[c].erase(iq_idx)                    # O(1) indexed clear (doubly-linked or circular)
        state_iq_entry[c][iq_idx].instList_valid = 0
        # Recycle the IQ entry slot. By fu_or_lsq_done_idx time, inIQ == 0 for non-mem
        # (cleared at issue §5.5) AND for mem (cleared at wb_wake_seqnum §5.4) → safe to recycle.
        state_iq_entry[c][iq_idx].valid = 0
        state_cluster_free_list[c].push(iq_idx)
        state_clusterFreeEntries[c] += 1
        state_freeEntries += 1
        state_count[c][inst.tid] -= 1
        # Clear seqnum CAM entry (no longer needed for wb_wake_seqnum routing — producer done)
        state_seqnum_cam[inst.seqNum].valid = 0
        # Pop matching state_instsToExecute entry (drain tracking — single-cycle ops were pushed at issue;
        # multi-cycle at wb_wake_seqnum). Match by object identity (inst is the same reference).
        state_instsToExecute = [i for i in state_instsToExecute if i is not inst]
        pending_done_idx_valid = False
```

> **Sent for both normal AND squashed-bypass completions (pyisa ADR 0002):** squashed instructions that bypass compute in the FUPool still trigger `fu_or_lsq_done_idx` (the FUPool signals done even when bypassing). This ensures squashed instructions' instList entries are released — without it, they would leak (Commit no longer walks instList). The `squashed=true` flag on the issue bundle tells FUPool to skip `compute()` but still signal done.

> **Identifier is `instList_idx`, not seqnum:** the FU/LSQ holds the instList index from the issue bundle (carried on `issue_req` / iq_to_exec register). No seqnum CAM lookup is needed on the done path — direct indexed clear. This is distinct from `wb_wake_seqnum` (§3.2), which is seqnum-keyed because WriteBack's role is to wake dependents.

> **No `commit` method on the IQ (pyisa ADR 0002):** the prior `commit(seqnum, tid)` CalleeIfcCL method that freed `instList[tid]` entries is **removed**. The IQ does not decide commit eligibility — that is the ROB's job. The IQ only frees bookkeeping entries via `fu_or_lsq_done_idx`.

### 5.10 Squash (Lazy — pyisa ADR 0002)

Per pyisa ADR 0002, squash is **lazy**: the IQ stores `squash_boundary[tid]` and detects squashed instructions at issue time (§5.5). It does NOT walk instList or clear entries. Squashed instructions remain in the IQ / dep graph / ready queues; they are detected when selected for issue, marked `squashed=true`, bypass compute in the FUPool, and are released by `fu_or_lsq_done_idx` (§5.9) just like normal completions.

```
def squash(tid, squashedSeqNum):          # CalleeIfcCL (from backward bus, §3.9)
    pending_squash = {tid, squashedSeqNum}; pending_squash_valid = True

# @update_ff — lazy: just store the boundary. NO instList walk, NO entry clear, NO dep graph cleanup.
def up_do_squash():
    if pending_squash_valid:
        # pyisa ADR 0002: store the per-thread squash boundary. That's it.
        # Squashed instructions (seqNum > squashedSeqNum) are detected at issue time (§5.5)
        # and bypass compute in the FUPool. They still flow through wakeDependents (§5.4,
        # via wb_wake_seqnum from WriteBack — squashed completions still wake dependents)
        # and fu_or_lsq_done_idx (§5.9 — squashed-bypass completions still release instList).
        squash_boundary[pending_squash.tid] = pending_squash.squashedSeqNum
        # Notify MemDepUnit (per-thread) — MDU still needs to squash its StoreSet state.
        memDepUnit[pending_squash.tid].squash(pending_squash.squashedSeqNum, pending_squash.tid)
        pending_squash_valid = False
```

> **No instList walk (pyisa ADR 0002):** the prior `up_do_squash()` walk — tail→head traversal of `state_instList[c][tid]`, Path A/B consumer-edge removal, Path C nonSpecInsts pop, dest-reg producer-head clearing, IQ entry recycling — is **removed**. None of that happens at squash time. The dep graph producer heads for squashed instructions' dest regs are cleared by the normal `wakeDependents` path (§5.4): squashed completions still fire `wb_wake_seqnum` via WriteBack (ADR 0002: "squashed completions skip PhysRegFile write + Scoreboard, but still call wakeDependents"), which drains the consumer chain and clears `producer_valid`. The IQ entry slot is recycled by `fu_or_lsq_done_idx` (§5.9) when the squashed-bypass completion arrives.

> **`nonSpecInsts` cleanup for squashed non-spec instructions:** squashed non-spec/atomic/barrier instructions are removed from `state_nonSpecInsts[c]` lazily — when `scheduleNonSpec` fires for a seqnum that is now squashed, the seqnum CAM lookup fails (entry was cleared by `fu_or_lsq_done_idx`) and the release is a no-op. Alternatively, the IQ may pop squashed nonSpec entries at squash time (cheap — `nonSpecInsts` is a small dict keyed by seqnum); this is a model choice and does not affect correctness.

> **`fuSquash` (full-pipeline-flush only) is separate (Issue 26):** `fuSquash` (§3.5) remains for **full-CPU flush** (all threads) — it frees all FUs in all cluster FUPools whose `completionSeqNum > seqnum`. Per-thread SMT squash does NOT call `fuSquash`; it uses the lazy `squash_boundary[tid]` mechanism above. In-flight FU completions for squashed instructions fire normally (FUPool→WriteBack→wb_wake_seqnum) and are handled by the `inst.squashed` check in `up_apply_wakeups` (§5.6).

> **No per-thread squash stall (was round-2 C14):** the prior `state_squashInProg[c][tid]` per-cluster stall (which blocked the arbiter from issuing the squashed thread's instructions during the walk) is **removed** — there is no walk, so no stall. Squashed instructions issue normally (with `squashed=true`) and bypass compute. `iq_insert_ack[]` is NOT deasserted for the squashed thread. Wakeup events arriving after squash are applied normally; squashed consumers are detected at their issue time. `regScoreboard` needs **no** explicit rollback (Section 4.2).

---

## 6. Timing

### 6.1 Wakeup → Select → Issue Pipeline

The IQ uses a **registered-select model** (HW-friendly, recommended). The C++ gem5 model processes wakeup and select within one `tick`; this CL model splits them across the `@update_ff` → `@update_once` boundary to match synthesizable RTL structure.

| Stage | Decorator | Cycle | Function |
|-------|-----------|-------|----------|
| **W1: Wakeup Commit** | `@update_ff` | N (edge) | Apply `pending_wake[]` / `pending_mdu_wake[]` / `pending_insert[]` / `pending_done_idx[]` / `pending_squash[]` to `state_*`: walk per-cluster dep graph consumer chains, set `src_ready[]` / `mem_deps_ready`, update per-cluster `regScoreboard`, insert into per-cluster ready queues, store `squash_boundary[tid]` (lazy squash), release instList entries (`fu_or_lsq_done_idx`, pyisa ADR 0002), free entries, etc. |
| **S1: Select + Issue** | `@update_once` | N+1 (comb) | Cross-queue age arbiter peeks 5 clusters' oldest. Per-cluster `fu_pool.getUnit()` (combinational). Push issue bundle to `readoperand.issue_req()` (ADR 0007). Free pipelined FUs via `cluster_fu_pool.freeUnitNextCycle()`. |
| **E1: ReadOperand** | (ReadOperand block) | N+2 | ReadOperand consumes the issued bundle from the 1-cycle register (Phase A operand read). |

**Net latency (producer writeback → consumer `issue_req` to ReadOperand):** 1 cycle (WriteBack calls `wakeDependents(wb_wake_seqnum)` in cycle N → `pending_wake[]` written; cycle N+1 `@update_ff` commits `src_ready` → cycle N+1 `@update_once` cross-queue arbiter selects and calls `readoperand.issue_req`). ReadOperand consumes the registered bundle in cycle N+2. **Back-to-back dependent issue therefore takes 2 cycles per hop** in this CL model (producer issue in N+1 → producer writeback in N+2 → dependent ready in N+3 → dependent issue in N+3).

> **ADR 0009 extra-hop invisibility:** the FUPool→WriteBack→IQ routing adds one logical hop vs gem5's FUPool→IQ direct, but it is invisible at cycle level: WriteBack processes completion and signals IQ via `wb_wake_seqnum` in the same `@update_once` phase (see [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) §1.7, §6.3). The IQ's `wakeDependents` callee buffers into `pending_wake[]` (Layer 1) regardless of whether the producer was completed via FUPool→WriteBack or LSQ→WriteBack.

> **Removed alternative (same-cycle wakeup-select):** The `wakeDependents` callee method could *combinationally* update `state_*` (using `@update_once` instead of buffering to `pending_*`), and select could run in the same `@update_once` phase under `M(wakeDependents) < U(up_select_issue)` constraints. This matches the gem5 C++ tick but is **not** HW-friendly (CAM match + 5-way age arbiter + FU alloc in one cycle). It was formerly selectable via the `IQ_WAKE_SELECT_CYCLES` parameter; that parameter and the same-cycle model are **removed** per ADR §20 G-58 (ISS_LAT merge) (block_spec_cl only; block_spec_gem5 retains it untouched). The registered-select model above is now the **only** model (`WAKE_LEAD = ISS_LAT + 1 = 3`, signal-fire → operand-read; the `+1` is the NACK-guard cycle — ADR §20 G-61, amending §20 G-58).

### 6.1a NACK-gated ReadOperand (ADR §20 G-61)

On the early (speculative-wakeup) path, a consumer's ReadOperand lands at `early + ISS_LAT + 1` (ADR 0033 :367 form, settled by §20 G-61 over the :311 form), so `WAKE_LEAD = ISS_LAT + 1 = 3` (signal-fire → operand-read), where the `+1` is the NACK-guard cycle. `fu_nack` is an **input to the ReadOperand gate**: it fires at the producer's miss (LoadUnit s3) and arrives at the IQ/ReadOperand in the consumer's read cycle (LoadUnit §3.8), where it gates the read **combinationally** — the NACK suppresses the read before the consumer consumes the stale operand.

A consumer whose early is NACKed in its read cycle **does not read** its operands and **does not proceed** to FU/LSQ — it is dropped at ReadOperand and reset to not-issued (ADR 0033 §12), so it never reaches FU/LSQ and never sends its own ack. Its IQ entry **stays** (pinned until the producer re-acks or real-completes, ADR 0033 §14), its `pending_src_count` is **restored** to its pre-ack value (the NACK increments it back, undoing the early-ack's decrement), and its bit in `acked_mask` is **cleared**. It re-issues when `pending_src_count` reaches 0 and `issued == False` (ADR 0033 §13). The `+1` is the early path's cost (§20 G-61); no NACK can follow a real-complete, so the gate has nothing to gate on that path.

### 6.2 Per-Cycle Phase Ordering (registered-select model)

```
Cycle N sim_tick():
  ├─ @update_ff (Layer 5) — runs FIRST
  │   ├─ reset handling
  │   ├─ apply pending_squash (pyisa ADR 0002: lazy — store squash_boundary[tid]; notify MemDepUnit;
  │   │   NO instList walk, NO entry recycle, NO dep graph cleanup — §5.10)
  │   ├─ apply pending_wake[] (wb_wake_seqnum from WriteBack): shared seqnum CAM → route to cluster;
  │   │   walk per-cluster dep graph, set src_ready, update per-cluster regScoreboard,
  │   │   enqueue to readyInsts[c][op_class] via addIfReady; push multi-cycle to instsToExecute;
  │   │   decrement wbOutstanding gated on decr_wb_outstanding (C3 fix — even for stale CAM entries)
  │   ├─ apply pending_mdu_wake[]: set mem_deps_ready, addReadyMemInst (route to MemIQ cluster)
  │   ├─ commit pending_issue[] (from prev cycle's up_select_issue): mark issued/inIQ/fu_idx,
  │   │   pop readyInsts, push instsToExecute gated on op_latency==1 (Critical C3),
  │   │   increment wbOutstanding for multi-cycle
  │   ├─ apply pending_insert[]: route to cluster; addToDependents + addToProducers + addIfReady/nonSpec/barrier;
  │   │   append to UNIFIED per-cluster instList (pyisa ADR 0002, §5.2)
  │   ├─ apply pending_nonSpec: scheduleNonSpec release (route to cluster)
  │   ├─ apply pending_done_idx (fu_or_lsq_done_idx from FU/LSQ — pyisa ADR 0002, §5.9):
  │   │   clear unified instList entry; recycle IQ entry slot; clear seqnum CAM; pop instsToExecute
  │   ├─ drain deferredMemInsts / retryMemInsts (MemIQ cluster) → addReadyMemInst
  │   └─ clear consumed pending_* (Layer 5 is the last consumer for these)
  │
  ├─ flip (shadow → committed state_*)
  │
  └─ @update_once (Layers 2–4) — runs AFTER @update_ff, reads committed state_*
      ├─ up_select_issue (Layer 4): cross_queue_arbitrate → cluster fu_pool.getUnit (CallerIfcCL),
      │   lazy squash check (inst.seqNum vs squash_boundary[inst.tid] — pyisa ADR 0002, §5.5),
      │   readoperand.issue_req (CallerIfcCL, with squashed[] flag), cluster fu_pool.freeUnitNextCycle (CallerIfcCL),
      │   write pending_issue[] (state mutation deferred to next cycle's @update_ff)
      ├─ CalleeIfcCL methods invoked by other blocks store into pending_* (Layer 1)
      └─ (no @update_ff calls; no state_* mutation — only pending_* writes)
```

**Constraints (declared via `add_constraints`):**
```
M(insert)            < U(up_select_issue)     # insert buffers before select reads state
M(insert.rdy)        < U(up_select_issue)
M(wakeDependents)    < U(up_select_issue)     # wb_wake_seqnum from WriteBack
M(wakeDependents.rdy)< U(up_select_issue)
M(mdu_wakeup)        < U(up_select_issue)
M(scheduleNonSpec)   < U(up_select_issue)
M(fu_or_lsq_done_idx) < U(up_select_issue)    # FU/LSQ done signal (pyisa ADR 0002) — instList release
M(fu_or_lsq_done_idx.rdy) < U(up_select_issue)
M(rescheduleMemInst) < U(up_select_issue)     # replay methods (round-2 C5)
M(replayMemInst)     < U(up_select_issue)
M(retryMemInst)      < U(up_select_issue)
M(blockMemInst)      < U(up_select_issue)
M(cacheUnblocked)    < U(up_select_issue)
M(deferMemInst)      < U(up_select_issue)
M(translationCompleted) < U(up_select_issue)
# M(commit) removed (pyisa ADR 0002) — Commit walks ROB, not instList; no commit_seqnum to IQ
U(up_select_issue)   < M(readoperand.issue_req)   # select before issue call (ADR 0007)
U(up_select_issue)   < M(cluster_fupool[c].getUnit)
U(up_select_issue)   < M(cluster_fupool[c].freeUnitNextCycle)
```

> **Single-edge `@update_ff` workload ceiling (Issue 21, updated for pyisa ADR 0002):** for `ClusterIQSize ≤ 64` (per cluster) with `MaxWidth ≤ 4` and `IQ_MAX_WAKEUP_FANOUT ≤ IssueWidth`, the `@update_ff` edge (lazy squash boundary store + wakeups + MDU wakeups + issue commit + inserts + nonSpec + fu_or_lsq_done_idx release + replay drain) is assumed to fit one clock period. The lazy squash (pyisa ADR 0002) is now O(1) — just storing `squash_boundary[tid]` — so it adds negligible load vs the prior multi-cycle walk. For larger configs, `up_apply_wakeups` and `up_commit_inserts` may be split across 2 edges (wakeups commit in edge N→N+1, inserts in N+1→N+2), adding 1 cycle to the insert→select-eligible latency (§6.3). The single-edge model is the default; the multi-edge split is selected via `IQ_UPDATE_FF_STAGES` (§9, default `1`).

### 6.3 Latency Components

| Operation | Latency | Notes |
|-----------|---------|-------|
| Dispatch insert → select-eligible | 1 cycle | `pending_insert` committed at N's edge; select reads in N+1 |
| WriteBack → consumer select-eligible | 1 cycle | `pending_wake` (wb_wake_seqnum) committed at N's edge; select in N+1 |
| MDU wakeup → select-eligible | 1 cycle | `pending_mdu_wake` committed at N's edge; select in N+1 |
| Select → ReadOperand consumes | 1 cycle | `readoperand.issue_req` writes registered bundle in N; ReadOperand consumes in N+1 (ADR 0007) |
| FU allocation | 0 cycles (comb) | `cluster_fupool[c].getUnit` returns same-cycle within `@update_once` |
| FU completion (multi-cycle) | `op_latency` cycles | FUPool fires `fu_complete` to WriteBack at `N + opLatency` (registered down-counter; ADR 0002). 1-cycle shift from gem5's `N + opLatency - 1` is a deliberate CL adaptation. WriteBack then signals IQ via `wb_wake_seqnum` (same `@update_once` phase, ADR 0009). |
| FU/LSQ done → instList entry freed | 0–1 cycle (pyisa ADR 0002) | `fu_or_lsq_done_idx` (§3.7) arrives at FU/LSQ completion; IQ clears instList entry + recycles IQ slot in the next `@update_ff` edge. Replaces the prior `commitToIEWDelay` commit-walk path. |
| Commit → IQ entry freed | N/A (pyisa ADR 0002) | Commit walks the ROB, not instList. The IQ receives no `commit_seqnum[tid]`. IQ entry recycling is driven by `fu_or_lsq_done_idx` (above), NOT by commit. |
| Non-spec release → select-eligible (non-mem) | 1 cycle | `pending_nonSpec` committed at N's edge; `addIfReady` enqueues; select in N+1 |
| Non-spec release → select-eligible (mem) | 2 cycles | N edge commits release + calls `MDU.nonSpecInstReady`; N+1 MDU pushes `mdu_wakeup`; N+2 select |
| Squash (lazy) | 0 cycles (pyisa ADR 0002) | `up_do_squash` just stores `squash_boundary[tid]` (O(1)). Squashed instructions are detected at issue time (§5.5) and bypass compute. Replaces the prior 1-cycle / `ceil(ClusterIQSize/SquashWidth)`-cycle walk. |

> **`op_latency` configuration semantics (round-2 C2, ADR 0002 stands):** `op_latency` configuration values are gem5-native (taken directly from the FUPool capability matrix). The CL model applies them via a registered down-counter that fires at `N+opLatency`, producing a uniform +1-cycle-per-producer shift from gem5's `N+opLatency-1` event-schedule semantics. This shift is intentional (ADR 0002) and does not affect functional correctness — only the absolute cycle count of dependent chains. Do NOT subtract 1 from config values; the shift is a property of the registered model, not a configuration error.

---

## 7. Major Data Flows

### 7.1 Dispatch → Insert → Dep Track → Wakeup → Select → Issue → WriteBack → Wake Dependents

```
Rename → IEW Dispatch → IQ.insert / insertNonSpec / insertBarrier (CalleeIfcCL)
   ↓ (buffers to pending_insert[], committed by @update_ff at edge; routed to cluster by op_class)
IQ cluster: addToDependents + addToProducers + (addIfReady | MDU.insert)
   ↓ (entry in state_iq_entry[c][], dep edges in state_dependGraph[c][])
Producer completes → FUPool ──fu_complete──→ WriteBack (ADR 0009)
   ↓ WriteBack CAMs in-flight table, writes PhysRegFile/Scoreboard/ROB
   ↓ WriteBack ──wb_wake_seqnum──→ IQ.wakeDependents (CalleeIfcCL)
   ↓ (buffers to pending_wake[], committed by @update_ff at edge; shared seqnum CAM routes to cluster)
IQ cluster: walk dep graph, set consumer src_ready[], update per-cluster regScoreboard,
    addIfReady → state_readyInsts[c][op_class]
   ↓ (next cycle)
IQ @update_once up_select_issue: cross_queue_arbitrate (5-way age), cluster_fupool[c].getUnit,
    readoperand.issue_req (CallerIfcCL), cluster_fupool[c].freeUnitNextCycle
   ↓ (1-cycle registered bundle, ADR 0007)
ReadOperand: Phase A operand read → FUPool (Phase B) / LSQ (Phase B2)
   ↓
WriteBack: Phase C write PhysRegFile, set Scoreboard, update ROB,
    IQ.wakeDependents (wb_wake_seqnum, next producer) → cycle repeats for dependents
```

### 7.2 Memory Replay Flow

```
LSU detects: TLB miss → IQ.rescheduleMemInst → MDU.reschedule → MDU re-evaluates
            → MDU.mdu_wakeup → IQ (seqnum CAM → MemIQ cluster) sets mem_deps_ready
            → addReadyMemInst → select

LSU detects: cache miss, cache not blocked → IQ.retryMemInst → state_retryMemInsts[MemIQ]
            → next @update_ff drains via addReadyMemInst → select

LSU detects: cache blocked (MSHR full) → IQ.blockMemInst → state_blockedMemInsts[MemIQ]
            → cacheUnblocked() → splice to state_retryMemInsts[MemIQ] → addReadyMemInst → select

LSU detects: TLB walk needed → IQ.deferMemInst → state_deferredMemInsts[MemIQ]
            → translationCompleted() → addReadyMemInst → select
```

### 7.3 Non-Speculative / Barrier Flow

```
Dispatch → IQ.insertNonSpec / insertBarrier (qualifier 01 / 10)
   ↓ route to cluster; skip addToDependents, skip addIfReady; insert into state_nonSpecInsts[c]
   ↓ (barrier also: MDU.insertBarrier first)
Inst waits in state_nonSpecInsts[c], can_issue = 0
   ↓
Inst reaches ROB head → Commit → IQ.scheduleNonSpec (CalleeIfcCL)
   ↓ (buffers to pending_nonSpec[], committed by @update_ff at edge; seqnum CAM routes to cluster)
Non-mem: addIfReady → state_readyInsts[c][op_class] → select next cycle
Mem:     MDU.nonSpecInstReady → MDU.mdu_wakeup (next cycle) → addReadyMemInst → select
   ↓
Issue, ReadOperand, FUPool/LSQ, WriteBack; for barrier: MDU.completeInst releases dependent mem insts
```

### 7.4 Squash Flow (Lazy — pyisa ADR 0002)

```
Commit detects mispredict → backward bus: bc_iew_squash[tid] + bc_done_seqnum[tid]
   ↓ (commitToIEWDelay cycles)
IQ.squash (CalleeIfcCL) → buffers to pending_squash[]
   ↓ (@update_ff: LAZY — store squash_boundary[tid] = bc_done_seqnum[tid]; notify MemDepUnit.
   │   NO instList walk, NO entry clear, NO dep graph cleanup — §5.10)
MemDepUnit.squash(squashedSeqNum, tid)
   ↓
Squashed instructions REMAIN in IQ / dep graph / ready queues.
   ↓ (when selected for issue — §5.5)
up_select_issue: read inst.tid + inst.seqNum; compare against squash_boundary[inst.tid].
   If inst.seqNum > squash_boundary[inst.tid]: mark squashed=true on issue bundle.
   ↓ (issue to ReadOperand with squashed=true flag — ADR 0007)
FUPool: squashed=true → bypass compute() (skip actual FU work). Still send fu_complete to WriteBack.
   ↓
WriteBack: squashed completion skips PhysRegFile write + Scoreboard set, BUT still calls
   wakeDependents (wb_wake_seqnum) — propagates wakeup to dependents (who may also be squashed
   and bypassed). Clears dep graph producer head after consumer chain drained (§5.4).
   ↓
FUPool/LSQ sends fu_or_lsq_done_idx → IQ clears instList entry, recycles IQ slot,
   clears seqnum CAM (§5.9). Object reference dropped → Python GC frees.
   ↓
Cross-queue arbiter continues normally (no per-thread stall — lazy squash, §5.10);
    regScoreboard needs no rollback (§4.2)
```

---

## 8. Control FSM States

### 8.1 Per-Entry Lifecycle FSM

Each cluster's IQ entry transitions through these conceptual states. They are encoded in the per-entry flag bits (`can_issue`, `issued`, `executed`, `can_commit`, `squashed`, `mem_deps_ready`, plus membership in `state_nonSpecInsts[c]` / `state_readyInsts[c][op_class]`); no separate state register is required.

```
                ┌─────────────────────────────┐
                │  INSERTED (dispatch)         │
                │  valid=1, in state_instList  │
                │  Normal: can_issue=1, dep    │
                │   edges registered           │
                │  Non-spec/Barrier:           │
                │   can_issue=0, in nonSpecInsts│
                └──────┬──────────────────────┘
                       │  (normal) all src_ready + (mem_deps_ready if mem)
                       │  (non-spec) scheduleNonSpec + addIfReady/MDU wakeup
                       ▼
                ┌─────────────────────────────┐
                │  READY (in readyInsts[c][op])│
                │  can_issue=1, gated by       │
                │  !bc_serialize_after_active  │
                │  && !broadcast_wakeup_pending│
                └──────┬──────────────────────┘
                       │ cross-queue arbiter selects, cluster FU allocated
                       ▼
                ┌─────────────────────────────┐
                │  ISSUED                      │
                │  issued=1, fu_idx set        │
                │  Non-mem: inIQ=0             │
                │  Mem: MDU.issue(inst)        │
                └──────┬──────────────────────┘
                       │ FU completion (multi-cycle, via FUPool→WriteBack→wb_wake_seqnum)
                       │ OR op_latency=1 (single-cycle, no wb_wake_seqnum for wakeDependents
                       │                    — single-cycle ops wake dependents via the same
                       │                    WriteBack path; the IQ's instsToExecute push is
                       │                    gated on op_latency==1 for drain tracking only)
                       ▼
                ┌─────────────────────────────┐
                │  COMPLETED                   │
                │  executed=1, can_commit=1    │
                │  awaiting fu_or_lsq_done_idx │
                └──────┬──────────────────────┘
                       │ fu_or_lsq_done_idx (FU/LSQ → IQ, §3.7/§5.9) clears instList entry,
                       │ recycles IQ entry slot (pyisa ADR 0002 — Commit does NOT walk instList);
                       │ pops instsToExecute; clears seqnum CAM
                       ▼
                ┌─────────────────────────────┐
                │  FREED (entry recycled)      │
                └─────────────────────────────┘

    Squash (pyisa ADR 0002 — LAZY): does NOT transition the entry immediately.
    squash_boundary[tid] is stored (§5.10). The entry stays in its current state until
    selected for issue, at which point it is marked squashed=true (§5.5), bypasses
    compute in FUPool, and flows through COMPLETED → FREED via fu_or_lsq_done_idx
    (same path as normal completion). No separate SQUASHED state is needed.
```

### 8.2 Per-Thread Memory-Replay Sub-FSM (MemIQ cluster, mem insts only)

| State | List | `can_issue` | `issued` | Transition out |
|-------|------|:-----------:|:--------:|----------------|
| READY | `state_readyInsts[MemIQ][op_class]` | 1 | 0 | Selected by `up_select_issue` (cross-queue arbiter picks MemIQ head) |
| ISSUED | `state_instList[MemIQ]` (unified, pyisa ADR 0002 — still in IQ) | — | 1 | Execute result determines path |
| RESCHEDULE | (in MDU) | 0 | 0 | MDU re-eval → `mdu_wakeup` → READY |
| DEFERRED | `state_deferredMemInsts[MemIQ]` | 0 | 0 | `translationCompleted()` → READY |
| BLOCKED | `state_blockedMemInsts[MemIQ]` | 0 | 0 | `cacheUnblocked()` → splice to retry |
| RETRY | `state_retryMemInsts[MemIQ]` | 0 | 0 | Next `@update_ff` → READY |

### 8.3 Global IQ Status (drain detection)

The IQ is **drained** when: **all clusters'** `state_dependGraph[c]` all-empty AND `state_instsToExecute` empty (parent) AND `state_wbOutstanding == 0` (parent) AND all `state_deferredMemInsts[c]`/`state_blockedMemInsts[c]`/`state_retryMemInsts[c]` empty AND `∀tid: memDepUnit[tid].isDrained()`. (`state_instList[c]` (unified, pyisa ADR 0002) is **not** checked — entries are cleaned up lazily via the `fu_or_lsq_done_idx` path (§5.9) when FU/LSQ signals completion; in-flight instructions still hold instList entries until their FU/LSQ done signal arrives.)

### 8.4 Reset

| State | Reset Value |
|-------|-------------|
| `state_iq_entry[c][*].valid` | 0 (all clusters) |
| `state_regScoreboard[c][*]` | 0 (all busy, all clusters) — R2-C2, correct per `inst_queue.cc:503-510` |
| `state_dependGraph[c][*].producer_valid` | 0 (all clusters) |
| `state_dependGraph[c][*].wakeup_pending` | 0 (deferred-wakeup resume state, §5.4) |
| `state_consumerPool[c][*].valid` | 0 (free list initialized to all indices, per cluster) |
| `state_deferredWakePregs[c]` | empty (round-2 C7) |
| `state_seqnum_cam[*].valid` | 0 (shared, §4.8) |
| `state_instListHead[c]` / `state_instListTail[c]` | `INVALID` (UNIFIED per-cluster doubly-linked list, pyisa ADR 0002 — NOT `[c][tid]`) |
| `state_readyInsts[c][*]`, `state_listOrder[c]` | empty (per cluster) |
| `state_ageMatrix[c][*][*]` | 0 (N×N age matrix, pyisa ADR 0002 — all entries same age; populated at allocation) |
| `state_nonSpecInsts[c]` | empty (per cluster) |
| `state_instList[c]`, replay lists, `state_instsToExecute` | empty (`state_instList[c]` is UNIFIED per-cluster, pyisa ADR 0002) |
| `state_freeEntries` | `IQSize` (parent, sum across clusters) |
| `state_clusterFreeEntries[c]` | `ClusterIQSize` (per cluster) |
| `state_cluster_free_list[c]` | initialized to all indices `0..ClusterIQSize-1` (LIFO, per cluster; round-3 C4 fix) |
| `state_count[c][tid]` | 0 (per cluster) |
| `state_maxEntries[c][tid]` | per SMT policy (Dynamic = ClusterIQSize; Partitioned = ClusterIQSize/numThreads; Threshold = `ClusterIQSize × smtIQThreshold / 100`) |
| `state_wbOutstanding` | 0 (parent) |
| `squash_boundary[tid]` | unset/cleared (parent, per-thread — pyisa ADR 0002; replaces the removed `state_squashInProg[c][tid]` / `state_squashedSeqNum[c][tid]`) |
| All `pending_*` (incl. `pending_done_idx`) | cleared |

---

## 9. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `IQSize` (`numEntries`) | Configurable | **Total** IQ entries across all 5 clusters (sum) |
| `ClusterIQSize[c]` | Configurable per cluster | Per-cluster entry capacity (e.g., `IntIQSize`, `FloatIQSize`, `BranchIQSize`, `VectorIQSize`, `MemIQSize`); sum = `IQSize` |
| `VectorLsIqSize` | Configurable — the vector load/store slice of `ClusterIQSize[c]` | **The IQ-side count of entries that may simultaneously hold VECTOR LOAD/STORE uops — the IQ's bound on in-flight vector LS uops.** It is **an interface the LSQ REQUIRES of the IQ, of exactly the family ADR 0043 §20 G-5 already declared** (§4.6's dispatch-echo write edge and its `cluster_id`/`iq_local_id` addressing pair): the LSQ's vector-load admission gate reads it to size its instruction-record table — `LsInstEntries = ceil((VectorLsIqSize + NSQSize) / 2)`, the [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 row that is marked IQ-sourced and cites **back to this row**. **One home: this table.** The value is a count of *entries*, not of clusters; it is bounded above by the sum of the `ClusterIQSize[c]` of the clusters §5.1's op-class routing sends vector load/store uops to, and a configuration states it alongside the per-cluster capacities. This spec gives it **no numeric default of its own** — the number is a configuration fact of the IQ, not of the LSQ, and the LSQ's row carries the *expression*, not a number. |
| `MaxWidth` | Configurable | Dispatch width; bounds insert/wakeup bandwidth (per cycle) |
| `IssueWidth` (`totalWidth`) | Configurable | Max instructions issued per cycle (across all clusters, via cross-queue arbiter) |
| `WritebackWidth` | Configurable | Max `wb_wake_seqnum` wakeups per cycle from WriteBack (typically `≥ IssueWidth`) |
| `MaxSrcRegs` | Arch-defined | Max source registers per instruction |
| `MaxDestRegs` | Arch-defined | Max destination registers per instruction |
| `Num_OpClasses` | Arch-defined | Number of operation classes (partitioned across clusters per §2.1) |
| `Num_OpClasses_In_Cluster[c]` | Per cluster | Number of op-classes in cluster `c` (e.g., Int = 5, Float = 6, Branch = 5, Vector = N, Mem = 2) |
| `NumPhysRegs` | Configurable | Total physical registers (per-cluster dep graph head array size) |
| `MaxThreads` | Arch-defined | Max SMT threads |
| `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` | `ClusterIQSize × MaxSrcRegs` | Per-cluster consumer pool entries; smaller pool triggers broadcast-wakeup fallback on overflow |
| `IQ_MAX_WAKEUP_FANOUT` | `IssueWidth` | Max consumers woken per dest reg per cycle (per cluster); excess deferred via `wakeup_pending` + `state_deferredWakePregs[c]` |
| `ISS_LAT` | `2` | Wakeup-signal-fire → consumer-operand-read latency (merged; supersedes `IQ_WAKE_SELECT_CYCLES` — ADR §20 G-58 (ISS_LAT merge)). `WAKE_LEAD = ISS_LAT + 1 = 3` (the `+1` is the NACK-guard cycle — ADR §20 G-61, amending §20 G-58). Scope: block_spec_cl only; block_spec_gem5 retains `IQ_WAKE_SELECT_CYCLES` untouched |
| `IQ_SELECT_ARCHITECTURE` | `CrossQueue5Way` | `CrossQueue5Way` (5-way age compare across clusters, ADR 0008); within a cluster, `Iterative` (mask + re-evaluate) for small op-class counts, `SortingNetwork` for larger, OR `AgeMatrix` (N×N age matrix, pyisa ADR 0002 — replaces seqnum-based intra-cluster age compare) |
| `IQ_CAM_PARTITION` | `Monolithic` | `Monolithic` / `PartitionedByRegClass` / `PartitionedByIQBank` (per-cluster dep graph CAMs) |
| `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` | `1` | 1 = combinational parallel compare per cluster (recommended for `ClusterIQSize ≤ 64`); >1 = multi-cycle sequential scan |
| `IQ_MEMDEPS_ZERO_FAST_PATH` | `true` | Skip MDU insert when inst has no mem deps (saves 1 cycle on the mem-inst dispatch path). [Issue 18] |
| `IQ_INSERT_ACK_PIPELINED` | `false` | If true, `insert_ack` is registered (1-cycle) rather than combinational. [Issue 18] |
| `IQ_UPDATE_FF_STAGES` | `1` | 1 = single-edge `@update_ff` (default, `ClusterIQSize ≤ 64`); 2 = split wakeups/inserts across 2 edges (see §6.2). [Issue 21] |
| `IQ_FU_ALLOC_PIPELINED` | `false` (future) | If true, FU allocation is pipelined (request N, response N+1), adding 1 cycle to Select→ReadOperand latency. [round-2 C17] |
| `SquashWidth` | N/A (pyisa ADR 0002) | **Removed** — lazy squash stores `squash_boundary[tid]` (O(1), no walk). The prior per-cluster squash-walk width is no longer applicable. |
| `MDU_WakeupWidth` | `IssueWidth` | MemDepUnit wakeup ports per cycle |
| `smtIQPolicy` | `Dynamic` | `Dynamic` / `Partitioned` / `Threshold` (applied per cluster) |
| `smtIQThreshold` | Configurable | Percent (Threshold policy) |
| `commitToIEWDelay` | Configurable | Backward bus latency (cycles) from Commit to IEW. Still applies to `bc_iew_squash[tid]`/`bc_done_seqnum[tid]` (lazy squash boundary store) and `scheduleNonSpec`. (pyisa ADR 0002: no longer applies to a commit walk — Commit walks the ROB, not instList.) |
| `FUIdxWidth` | `log2(NumFUs_In_Cluster)` | FU index width (per cluster; FUs are not shared across clusters, ADR 0008) |
| `InstListIdxWidth` | `log2(ClusterIQSize)` | instList entry index width (pyisa ADR 0002 — carried on `fu_or_lsq_done_idx`, §3.7; encodes cluster + cluster-local iq_idx) |
| `OpClassWidth` | `log2(Num_OpClasses)` | Op-class encoding width |
| `SeqNumWidth` | 48–64 (model) / 16–32 (HW with wrap) | Sequence number width (the completion identifier, R2-C3) |
| `PhysRegIdWidth` | `log2(NumPhysRegs)` | Physical register index width |
| `ThreadIdWidth` | `log2(MaxThreads)` | Thread ID width |
| `ClusterIdWidth` | `log2(5)` = 3 | Cluster ID width (IntIQ=0, FloatIQ=1, BranchIQ=2, VectorIQ=3, MemIQ=4) |
