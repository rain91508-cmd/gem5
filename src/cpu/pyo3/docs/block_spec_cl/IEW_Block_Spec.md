# IEW (Issue / Execute / Writeback) — Control-Plane Overview Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Child specs (control plane):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md) (with ~~[MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)~~ grandchild — eliminated per ADR 0020; StoreSet home: [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md)), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared):** [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`
> **Architectural decision:** [ADR 0007 — IEW Control/Datapath Split](../changes/o3_execute/adr/0007-iew-control-datapath-split.md)

> **Note: IEW is a PARENT (control-plane overview), NOT a leaf block.** Per ADR 0007, the monolithic IEW block has been split into a control plane (IEW parent + Dispatch + IQ + IEWControl children) plus datapath siblings (ReadOperand, FUPool, LSQ, WriteBack) and shared siblings (Scoreboard, PhysRegFile). This spec captures overall data flows and control overview only; interface tables, internal data structures, and pseudo-code live in the child and sibling specs and are **referenced, not duplicated**, here.

---

## 1. Overview

### 1.1 Scope

IEW is the **control plane** for the O3 execution subsystem. It owns:

- **Instruction lifecycle coordination**: dispatch → issue → execute → writeback, gluing the control-plane children (Dispatch, IQ, IEWControl) to the datapath siblings (ReadOperand, FUPool, LSQ, WriteBack).
- **Pipeline control**: squash propagation, drain coordination, unified memory retry, store-conditional control, and backward-bus aggregation — all delegated to the IEWControl child.

IEW does **NOT** own datapath. Operand read (Phase A), compute (Phase B), memory access (Phase B2), and result writeback (Phase C) live in the datapath siblings. PhysRegFile and Scoreboard are shared siblings accessed by both IEW-side blocks and Rename. There are no IEW-internal datapath SRAMs, dependency graphs, or FU pipelines — those are in IQ, FUPool, LSQ, and WriteBack.

This spec is an **overview**. For per-signal interface tables, internal state, and per-cycle pseudo-code, see the referenced child and sibling specs.

### 1.2 Block Hierarchy

Per ADR 0007, all blocks below live inside the O3 Execution block. IEW is the control plane; datapath and shared-resource blocks are **siblings**, not children of IEW.

```
O3 Execution Block (parent)
├── IEW (control plane — this spec)
│   ├── Dispatch (child) — rename→IQ/LSQ routing, skid buffer, dispatch FSM
│   ├── IQ (child, restructured) — issue scheduling, dependency graph
│   │   └── MemDepUnit (grandchild, unchanged) — memory dependence prediction
│   └── IEWControl (child) — squash, drain, retry, SC control, backward bus
├── ReadOperand (sibling, datapath) — Phase A operand read, bypass, hand-off
├── FUPool (sibling, datapath) — Phase B compute (ADR 0006)
├── LSQ (sibling, datapath) — Phase B2 memory access
├── WriteBack (sibling, datapath) — Phase C writeback, in-flight tracking
├── Scoreboard (sibling, shared) — register readiness
└── PhysRegFile (sibling, shared) — register storage
```

> **Update (ADR o3_execute 0032, 2026-07-23):** The `IEWControl (child)` block in the hierarchy above is **merged into IEWCL** — it is no longer a separate child block. Per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted), IEWControl's control logic (squash, drain, retry, SC control, backward bus aggregation) is absorbed into the IEWCL parent as internal `@update_once`/`@update_ff` logic. The [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) child spec is deprecated (see its DEPRECATED banner). All references to "IEWControl" as a separate child block and "IEWControl_Block_Spec.md" as a child spec throughout this document are retained as the pre-0032 model.

> **Update (ADR o3_execute 0020, 2026-07-23):** The `MemDepUnit (grandchild)` block in the hierarchy above (under IQ) is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), the LSQ owns memory-instruction re-execution; the 5 LSQ→IQ feedback paths (`reschedule`/`replay`/`retry`/`block`/`defer`) and the `mdu_wakeup_valid` signal are removed. The MemDepUnit (StoreSet) memory dependence prediction is eliminated. The hierarchy tree above is retained as the pre-0020 model.

### 1.3 Pipeline Position

IEW sits between **Rename** and **Commit** in the O3 back-end. It receives renamed instructions from Rename (via Dispatch), dispatches them into the IQ/LSQ, issues ready ones through ReadOperand → FUPool/LSQ → WriteBack, and forwards squash/redirect signals to Commit. Completion status and results are written directly to the ROB by WriteBack; the bundle to Commit carries squash/redirect only.

### 1.4 Sub-Block Summary

| Block | Role | Key data structures (owned) |
|-------|------|------------------------------|
| **Dispatch** (child) | Rename→IQ/LSQ routing, skid buffer, dispatch FSM | skid buffer, `dispatchStatus[tid]` FSM |
| **IQ** (child) | Wakeup, select, FU-alloc, dependency tracking | dependency graph, per-cluster ready queues (ADR 0008), regScoreboard shadow, memory replay lists |
| **MemDepUnit** (grandchild) | Memory dependence prediction (StoreSet) | SSIT/LFST |
| **IEWControl** (child) | Squash, drain, retry, SC control, backward bus | `fetchRedirect[tid]`, unified retry state, squash-signal buffers |
| **ReadOperand** (sibling) | Phase A operand read, hand-off to FUPool/LSQ | `iq_to_exec` pipeline register, per-slot operand buffer |
| **FUPool** (sibling) | Phase B compute (pyisa dispatch) | 5 cluster FUPools (ADR 0008), pyisa dispatch table, per-FU completion (ADR 0006) |
| **LSQ** (sibling) | Phase B2 memory access, store buffer, violation detection | LQ, SQ, store writeback FSM |
| **WriteBack** (sibling) | Phase C writeback, in-flight tracking, FUPool completion consumer | in-flight table (seqnum CAM), pending WB queue, pinned-writes counter |
| **Scoreboard** (sibling) | Register readiness | flat ready-bit vector |
| **PhysRegFile** (sibling) | Register storage | per-class SRAM arrays |

> **Update (ADR o3_execute 0032, 2026-07-23):** The `IEWControl` row in the table above is **merged into IEWCL** — see [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted). Its role (squash, drain, retry, SC control, backward bus) and data structures (`fetchRedirect[tid]`, unified retry state, squash-signal buffers) are absorbed into the IEWCL parent.

> **Update (ADR o3_execute 0020, 2026-07-23):** The `MemDepUnit` row in the table above is **eliminated** — see [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted). The LSQ owns memory-instruction re-execution; the SSIT/LFST StoreSet structures are removed. The `IQ` row's "memory replay lists" data structure is also removed (5 LSQ→IQ feedback paths eliminated).

---

## 2. Major Data Flows

The flows below are high-level. Per-signal tables and pseudo-code are in the referenced child/sibling specs.

### 2.1 Dispatch Flow

Rename → Dispatch → IQ/LSQ.

```
Rename (rename_to_iew) → Dispatch
    ↓ sortInsts() demux by tid
    ↓ per-instruction type routing (Dispatch §3.1)
    ├─→ IQ.insert (qualifier 00 normal / 01 non-spec / 10 barrier)
    └─→ LSQ.insertLoad / insertStore (atomicity: check-before-insert)
    ↓ on IQ/LSQ full → skidBuffer.push, iew_block → Rename
    ↓ on skid drain  → iew_unblock → Rename
```

**References:** [Dispatch_Block_Spec.md §3.1](Dispatch_Block_Spec.md) (routing table), §3.2 (skid push/pop), §5.1 (flow diagram).

### 2.2 Issue Flow

IQ wakeup → select → FU-alloc → ReadOperand.

```
WriteBack.wb_wake_seqnum (or ~~MemDepUnit event~~ — MDU eliminated per ADR 0020) → IQ.wakeDependents → ready queue
    ↓ IQ.select (cross-queue age arbiter, ADR 0008) + FUPool.getUnit (FU-alloc)
    ↓ IQ → ReadOperand via iq_to_exec pipeline register (issueToExecuteDelay cycles)
```

The IQ performs wakeup→select→FU-alloc internally; IEW does not implement issue logic. Each of the 5 clusters (Int, Float, Branch, Vector, Mem) independently allocates its own FUs — no `claimed[]` mask (ADR 0008).

**References:** [IQ_Block_Spec.md §4](IQ_Block_Spec.md) (wakeup §4.3, select §4.4, completion §4.5), §2.4 (IQ→Execute interface), [FUPool_Block_Spec.md §2.1–2.2](FUPool_Block_Spec.md) (allocation).

### 2.3 Execute Flow (Phased)

ReadOperand (Phase A) → FUPool (Phase B) / LSQ (Phase B2) → WriteBack (Phase C).

```
ReadOperand (Phase A): rf_read → package operands → fu_operand → FUPool
                                                      → lsq_execute_req → LSQ
FUPool (Phase B): pyisa dispatch(opClass) → compute → result_data[MaxDestRegs] (ADR 0006)
LSQ (Phase B2): D-Cache access → lsq_execute_resp (async for loads)
FUPool/LSQ → WriteBack: fu_complete (seqnum + result_data) / lsq_execute_resp
WriteBack (Phase C): see §2.4
```

FUPool owns Phase B compute (ADR 0006); Phase A is in ReadOperand; Phase B2 (memory) is in LSQ; Phase C is in WriteBack. The phased-vs-monolithic fallback decision is made at the category level (see §4).

**References:** [ReadOperand_Block_Spec.md §3.1](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md) (Phase B), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (Phase B2; supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~), ADR 0006.

### 2.4 Writeback Flow

WriteBack → PhysRegFile / Scoreboard / ROB / IQ.

```
WriteBack (Phase C, canonical ordering per ADR 0001):
    1. IQ.wakeDependents (wb_wake_seqnum)        [wakeup-select critical path]
    2. Scoreboard.setReg (wb_sb_set)             [wakeup-select critical path]
    3. PhysRegFile.write (rf_write)              [off critical path]
    4. ROB.update (wb_rob_update)                [off critical path]
```

Wakeup→select is pipelined (`WAKE_LEAD = ISS_LAT + 1 = 3`, signal-fire → operand-read; ADR §20 G-58 (ISS_LAT merge) as amended by §20 G-61) — there is no same-cycle wakeup-select mode. The Scoreboard's combinational `setReg` still provides the readiness-bypass — NOT PhysRegFile value-bypass (see [CONTEXT.md](../changes/o3_execute/CONTEXT.md)). FUPool completions route FUPool→WriteBack→IQ (single FUPool output port; WriteBack CAMs its in-flight table — ADR 0009).

**References:** [WriteBack_Block_Spec.md §3.1–3.2](WriteBack_Block_Spec.md) (completion consumption, canonical ordering), ADR 0001 (Phase C ordering), ADR 0009 (FUPool→WriteBack routing).

### 2.5 Squash Flow

IEWControl originates (mispredict from WriteBack, violation from LSQ) and consumes (from Commit) squashes, broadcasting `ic_squash` to all blocks.

```
Originating:
    Branch mispredict (FUPool computes → WriteBack aggregates via ADR 0009) → IEWControl.squashDueToBranch
    Memory violation (LSQ, sticky+ack per ADR 0003) → IEWControl.squashDueToMemOrder
    → iew_to_commit: ic_squash=1, ic_squash_is_mispredict, ic_squash_seqnum, ic_next_pc,
                      ic_squash_rob_idx, ic_squash_sre_id
      (ADR 0042: `ic_squash_seqnum` is a diagnostic/checker payload; the functional
       squash boundary key is `ic_squash_sre_id` + the SRE cancel test, resp.
       `ic_squash_rob_idx`/`ic_misp_rob_idx` for the position derivation)
    → Commit (1 cycle) → backward bus → Fetch/BAC redirect

Consuming + broadcast:
    bc_iew_squash → IEWControl → ic_squash broadcast → IQ.squash + LSQ.squash + FUPool.squash + ReadOperand.squash + WriteBack.squash
    bc_iew_squash → Dispatch.skidClear + FSM Squashing (direct, preserves gem5 dispatch timing — see Dispatch §1.5)
```

Priority for simultaneous same-cycle squashes: memory violation > branch mispredict > older-seqNum-wins. One squash direction per thread per cycle (`fetchRedirect[tid]` guard).

> **Transport (ADR-0057, landed 2026-11-26):** the `iew_to_commit` path above is ONE registered message carrying **per-source dedicated slots**, not a single arbitrated squash bundle: `ic_resolve[tid]` lanes of width `IssueWidth_Branch` (= 2), `ic_squash_branch[tid]`, and `ic_squash_lsq[tid]`. The LSQ slot carries a kind field (`violation` | `breaker` — the breaker value reserves the ADR-0043 §20 LSQv2 breaker). Slots are valid-until-consumed. There is **no IEW-side arbitration** that attaches a resolve to whatever message leaves, and no first-tid-wins behavior — both were defects of the pre-ADR-0057 transport; IEW fills each slot from its own source only, and final-squash selection is Commit's (§3.7 of the Commit spec).

> **Ride-along (2026-11-26):** at emit, IEW joins the branch-squash slot to the resolve lane with the same `rob_idx`; when that lane is a mispredict, its resolve is embedded in the squash slot as its companion (`IEWCommitBranchSquash.companion`). No matching lane → no companion (a faulting mispredict produces a corrective with no resolve — nothing is synthesized). The lane copy is still sent: the companion is a copy, not a move.

**References:** [IEWControl_Block_Spec.md §3.1–3.3](IEWControl_Block_Spec.md) (origination, priority, broadcast), ADR 0003 (sticky+ack violation).

> **Memory-violation delivery path (§2.5):** The `violation_signal` push `CallerIfcCL` (LSQ→IEW) is the **functional** delivery path. LQCoreCL fires `(tid, load_seq, load_pc)` — the squash target (the invalidated load) — at each detection site (store-on-load and load-on-load/snoop). IEWCL's `_ViolationSink` captures it into a single-slot buffer; `up_violation` (@update_once) buffers it to `pending_mem_violation`, and `up_mispredict` (@update_once) fires `iew_to_commit` with priority over branch mispredicts. `pending_violation_commit*` state on LQCoreCL is **LSQ-internal** (StoreSet training per ADR 0017/0024-D2 + the sticky-guard `@update_ff` commit) — IEW does **not** poll or reach into it.

> **`ic_squash` name collision (deferred to IEWControl child spec):** The token `ic_squash` appears above in two physically distinct roles — (a) the **registered** `iew_to_commit` output to Commit (line "iew_to_commit: ic_squash=1", 1-cycle delayed per `iewToCommitDelay`) and (b) the **combinational** sub-block broadcast fan-out (line "ic_squash broadcast", same cycle). gem5 avoids this collision by using different TimeBuffer wire names (`toCommit->squash` vs `fromCommit->commitInfo.squash`). The IEW overview reflects IEWControl's naming as-is; the rename for clarity (`ic_squash_to_commit` / `ic_squash_broadcast`) is handled in the [IEWControl child spec](IEWControl_Block_Spec.md) §1.1/§1.3 — no IEW-level fix is required beyond this cross-reference.

### 2.6 Memory Retry Flow

> **Update (ADR o3_execute 0020, 2026-07-23):** The "unified retry mechanism (ADR 0004)" described in this section — with its 5 `failure_type` paths (`reschedule`/`replay`/`retry`/`block`/`defer`) routing retry control between LSQ, IQ, and FUPool via IEWControl — is **superseded**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), the LSQ owns memory-instruction re-execution; the 5 LSQ→IQ feedback paths and the `mdu_wakeup_valid` signal are removed. The MemDepUnit (StoreSet) memory dependence prediction that fed `reschedule`/`replay` is eliminated. D-cache NAK (`retry`) and D-cache blocked (`block`) retry are handled internally by the LSQ (per [ADR 0024](../changes/o3_execute/adr/0024-lsq-gap-report-resolution-decisions.md), `rdy()` pattern). The `defer` (TLB miss) path is handled by the LSQ datapath directly. The `IEWControl owns the unified retry mechanism` attribution below is also stale per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (IEWControl merged into IEWCL). The retry table and references below are retained as the pre-0020/pre-0032 model.

IEWControl owns the unified retry mechanism (ADR 0004): gem5's 5 distinct replay/retry paths collapse into one mechanism with a `failure_type` field that selects the re-entry point.

| `failure_type` | Trigger | Re-entry point |
|----------------|---------|----------------|
| `reschedule` | Strictly-ordered load | `scheduleReadyInsts()` → re-issue |
| `replay` | SC failure, partial-forwarding stall | `scheduleReadyInsts()` → re-issue |
| `retry` | D-cache NAK | Re-send to D-cache |
| `block` | D-cache blocked | Re-send on `cacheUnblocked` |
| `defer` | TLB miss / translation deferred | FUPool/LSQ datapath direct re-entry (bypasses IQ `scheduleReadyInsts`); see IEWControl §3.5 |

**References:** [IEWControl_Block_Spec.md §3.5](IEWControl_Block_Spec.md), ADR 0004, [IQ_Block_Spec.md §4.7](IQ_Block_Spec.md) (replay lists), [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) (LRQ retry scheduler — the v1 [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.3 load_retry/load_block mechanism is retired, LSQv2 Block §8).

---

## 3. Control Overview

All control logic is delegated to the IEWControl child. This section gives the high-level picture; see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) for interface tables and pseudo-code.

> **Update (ADR o3_execute 0032, 2026-07-23):** "All control logic is delegated to the IEWControl child" is **superseded** — per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (Accepted), IEWControl is merged into IEWCL; the control logic (squash, drain, retry, SC control, backward bus) is now internal to the IEWCL parent, not delegated to a separate child. All "IEWControl" attributions and [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) references in §3.1–§3.4 below are retained as the pre-0032 model.

### 3.1 Squash Propagation

IEWControl originates squashes from WriteBack (branch mispredict) and LSQ (memory ordering violation), and consumes squashes from Commit via the backward bus (`bc_iew_squash`, `bc_iew_rob_squashing`). On consumption, it broadcasts `ic_squash` to the datapath sub-blocks (IQ, LSQ, FUPool, ReadOperand, WriteBack) so each can invalidate younger entries / eager-free resources. Dispatch consumes `bc_iew_squash` **directly** for skid clear + FSM Squashing (preserves gem5 dispatch timing — see §2.5, Dispatch §1.5); it is NOT on the `ic_squash` broadcast fan-out.

- **Priority**: memory violation > branch mispredict > older-seqNum-wins (same cycle, same thread).
- **`fetchRedirect[tid]` guard**: only one squash direction per thread per cycle (cleared at start of Execute each cycle).
- **IEW does NOT clear PhysRegFile dests or unset Scoreboard bits on squash** — that is Rename's responsibility via squash recovery. Squashed instructions reaching WriteBack are filtered out.

**Reference:** [IEWControl_Block_Spec.md §3.1–3.3](IEWControl_Block_Spec.md).

### 3.2 Drain

IEWControl broadcasts `ic_drain` on the CPU drain trigger (`stalls_drain[tid]`, same-cycle wire). Dispatch halts new dispatch (`dispatchStatus = Blocked`). Drain completion is queried from the datapath siblings: WriteBack (no in-flight `instToCommit`, in-flight table empty), FUPool (no busy FUs), LSQ (no in-flight stores), Dispatch (skid buffers empty).

**Reference:** [IEWControl_Block_Spec.md §3.4](IEWControl_Block_Spec.md), [WriteBack_Block_Spec.md §3.8](WriteBack_Block_Spec.md) (drain status query).

### 3.3 Retry

> **Update (ADR o3_execute 0020, 2026-07-23):** The "Unified retry mechanism (ADR 0004)" described here is **superseded** — per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), the LSQ owns memory-instruction re-execution; the 5 LSQ→IQ feedback paths (`reschedule`/`replay`/`retry`/`block`/`defer`) are removed and retry is handled internally by the LSQ (see §2.6 update notice above for details, including [ADR 0024](../changes/o3_execute/adr/0024-lsq-gap-report-resolution-decisions.md) for the `rdy()` pattern). The "IEWControl routes retry control" attribution is also stale per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (IEWControl merged into IEWCL). The description below is retained as the pre-0020/pre-0032 model.

Unified retry mechanism (ADR 0004) — see §2.6. IEWControl routes retry control between LSQ, IQ, and FUPool; no datapath crosses IEWControl.

**Reference:** [IEWControl_Block_Spec.md §3.5](IEWControl_Block_Spec.md).

### 3.4 Backward Bus Aggregation

IEWControl aggregates free-entry counts and occupancy from IQ and LSQ and drives the backward bus to Rename/Fetch: `bc_free_iq_entries`, `bc_free_lq_entries`, `bc_free_sq_entries`, `bc_iq_count`, `bc_ldstq_count`, `bc_used_iq`, `bc_used_lsq`, `bc_dispatched[_to_lq/_to_sq]`. It also drives the dedicated `iew_block`/`iew_unblock` wires to Rename and `iew_has_stores_to_wb` to Commit.

**Reference:** [IEWControl_Block_Spec.md §3.9](IEWControl_Block_Spec.md).

---

## 4. Phased Execution Model

IEW owns the phased execution model at the **overview level**. Phase ownership is in the datapath siblings; the category-based path selection and fallback live with the dispatcher (ReadOperand/FUPool). This section carries over the phased model from the prior monolithic IEW spec and [O3_Execution_Spec.md §3.3](O3_Execution_Spec.md).

### 4.1 Phased Execution Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    Phased Execution Architecture                            │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   Phase A (Issue/Read)     Phase B (Execute)        Phase C (Writeback)    │
│   ┌─────────────────┐      ┌─────────────────┐      ┌─────────────────┐    │
│   │ read_operands() │ ───→ │ inst.compute()  │ ───→ │ write_results() │    │
│   │ (ReadOperand)   │      │ (FUPool)        │      │ (WriteBack)     │    │
│   └─────────────────┘      └────────┬────────┘      └─────────────────┘    │
│                                     │                                       │
│                          ┌──────────┴──────────┐                           │
│                          │  Phase B2 (LSQ)     │                           │
│                          │  mem_access()       │                           │
│                          │  EA → D-Cache       │                           │
│                          └─────────────────────┘                           │
└─────────────────────────────────────────────────────────────────────────────┘
```

- **Phase A: Read Operands** (Issue stage, ReadOperand) — reads source regs from PhysRegFile; pure, no side effects; returns a typed `Operands` dataclass.
- **Phase B: Compute** (Execute stage, FUPool) — `inst.compute(operands)`, a pure function via pyisa dispatch (ADR 0006); returns a `Result` dataclass.
- **Phase B2: Memory Access** (Execute stage, LSQ) — LSU only; D-Cache access for loads/stores; async for loads.
- **Phase C: Write Results** (Writeback stage, WriteBack) — writes PhysRegFile, sets Scoreboard, wakes IQ dependents, updates ROB (canonical ordering per ADR 0001).

### 4.2 Phase Ownership

| Phase | Owner | Pipeline stage | Operations |
|-------|-------|----------------|------------|
| **Phase A** (Read Operands) | ReadOperand | Issue | Read source regs from PhysRegFile; FU allocation |
| **Phase B** (Compute) | FUPool | Execute | Pure computation via pyisa dispatch; for LSU, compute effective address |
| **Phase B2** (Memory Access) | LSQ | Execute (LSU only) | D-Cache access for loads/stores |
| **Phase C** (Write Results) | WriteBack | Writeback | Write PhysRegFile; set Scoreboard; wake dependents; update ROB |

### 4.3 Phased Execution Timing

End-to-end timing (`RF_READ_LATENCY = 0`, `issueToExecuteDelay = 1`):

```
Cycle N   (Issue):     IQ issues → iq_to_exec reg → rf_read_req → rf_read_data (Phase A)
Cycle N+1 (Execute):   Phase B (compute, FUPool) → Phase B2 (LSU, if applicable) → fu_complete
Cycle N+2 (Writeback): Phase C (WriteBack): wakeDependents → setReg → rf_write → wb_rob_update
                       (woken dependents selectable at N+3: pipelined wakeup→select, `WAKE_LEAD = ISS_LAT + 1 = 3` — ADR §20 G-61)
```

With `RF_READ_LATENCY = 1` (registered read): add 1 cycle between Issue and Execute; `issueToExecuteDelay` should be ≥ 2. Load timing adds `DCACHE_HIT_CYCLES` (hit) or variable (miss) between Execute and the async WriteBack.

### 4.4 Monolithic Fallback Categories

Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path **inside FUPool** (ReadOperand hands off with a `monolithic` flag; FUPool calls `inst.execute(xc)` instead of the pyisa `inst.compute()` dispatch — see ReadOperand §3.1, FUPool §3.2, ADR 0006): `CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`. Atomics route via async LSQ writeback like loads (not synchronous `setExecuted`). SC instructions defer `setExecuted()` to store writeback (LL/SC reservation check).

**Reference:** [O3_Execution_Spec.md §3.3.2](O3_Execution_Spec.md) (fallback model), §4.1 (compatible categories), [LSQv2_Block_Spec.md §6.3](LSQv2_Block_Spec.md) (LR/SC / AMO — AMO-DRAIN, ADR 0043 §10; replaces the v1 [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.9), [WriteBack_Block_Spec.md §3.5](WriteBack_Block_Spec.md) (SC result datapath).

---

## 5. Timing

High-level pipeline timing. Per-block cycle-by-cycle detail is in the child/sibling specs.

### 5.1 Pipeline Stage Decomposition

| Stage | Cycles | Function | Owner |
|-------|--------|----------|-------|
| **Dispatch** | 1 | Demux `rename_to_iew`, route to IQ/LSQ, push to skid on stall | Dispatch |
| **Issue** | 1 | IQ wakeup→select→FU-alloc; drive `iq_to_exec`; Phase A: `rf_read_req` | IQ + ReadOperand |
| **Execute** | variable: `opLatency` (FUPool Phase B) or D-Cache latency (LSQ Phase B2) | Phase B (FUPool compute) / Phase B2 (LSQ D-Cache) | FUPool + LSQ |
| **Writeback** | 1 (after Execute completes) | Phase C: wake dependents → setReg → rf_write → wb_rob_update | WriteBack |

> **Entry delay vs. stage duration:** `issueToExecuteDelay` is the latency from Issue to Execute **entry** (the `iq_to_exec` pipeline register depth, see ReadOperand §4.1). `RF_READ_LATENCY` overlaps with this entry delay (Phase A read happens inside the pipeline register traversal). The Execute **stage duration** is variable: `opLatency` cycles for FUPool compute (ADR 0002), `DCACHE_HIT_CYCLES` (hit) or variable (miss) for LSQ loads, combinational for stores/AMO. See ReadOperand §4.1–4.3 for the authoritative Phase A→B timing decomposition.

### 5.2 Per-Cycle Phase Ordering

The O3 `tick()` runs `@update_ff` before `@update_once`. The IEW-side per-cycle ordering (carried over from the monolithic spec; details in child specs):

> **Traceability note:** The phase names below (`processFreeUnits`, `checkSignalsAndUpdate`, `dispatchInsts`, `writebackStores`, `scheduleNonSpec`) are gem5 C++ method names retained for traceability with `iew.cc`. In the CL split (ADR 0007), each phase represents **coordinated action across the relevant child/sibling blocks** (Dispatch, IQ, IEWControl, FUPool, LSQ, WriteBack), not a function call from IEW. IEW itself owns no `@update_once`/`@update_ff` logic — it is a parent overview.

> **Update (ADR o3_core 0006, 2026-07-23):** The `scheduleNonSpec` phase name in the traceability note above and in Phase 5 of the cycle listing below is **superseded**. Per [ADR 0006](../changes/o3_core/adr/0006-iew-nonspec-internal-fanout.md) (Accepted), IEW's `scheduleNonSpec` CalleeIfcCL is removed; it is replaced by `nonSpecInstReady` which internally fans out to all 5 IQ clusters AND the LSQ (was previously aliased to LSQ only). Commit exposes a single `nonSpecInstReady` CallerIfcCL. The gem5 method name `scheduleNonSpec` is retained above for `iew.cc` traceability only; the CL method is `nonSpecInstReady`. The "IEWControl" mention in the traceability note is also stale per [ADR 0032](../changes/o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md) (merged into IEWCL).

```
Cycle N (tick):
  Phase 1: Preparation (@update_ff)         — reset per-cycle tick state
  Phase 2: FU Processing (@update_once)     — FUPool.processFreeUnits; Dispatch.sortInsts
  Phase 3: Dispatch (@update_once, per tid) — checkSignalsAndUpdate; dispatchInsts (Dispatch §4.2)
  Phase 4: Execute + Writeback (@update_once)
           - ReadOperand/FUPool/LSQ execute (Phase B/B2)
           - WriteBack.writebackInsts (Phase C)
           - IQ.scheduleReadyInsts (must follow wakeDependents)
  Phase 5: Commit-driven updates (@update_once) — LSQ.writebackStores; IQ/LSQ.commit; scheduleNonSpec
  Phase 6: Status update (@update_ff)       — Active/Inactive transition
```

**Phase ordering constraints:**

| Constraint | Rationale |
|-----------|-----------|
| Dispatch (Phase 3) before Execute (Phase 4) | Newly dispatched instructions may be ready to issue; IQ ready queue populated before `scheduleReadyInsts()` |
| Execute before Writeback (Phase 4) | Same-cycle writeback requires FUPool/LSQ completion to have reached WriteBack |
| Writeback `wakeDependents` before `scheduleReadyInsts` | Woken dependents must be visible to IQ selector in the next cycle (pipelined wakeup→select; `WAKE_LEAD = ISS_LAT + 1 = 3` — ADR §20 G-61) |

**References:** [Dispatch_Block_Spec.md §4.2](Dispatch_Block_Spec.md), [IQ_Block_Spec.md §5.2](IQ_Block_Spec.md), [IEWControl_Block_Spec.md §4.3](IEWControl_Block_Spec.md).

### 5.3 Wakeup-Select Critical Path

Tightest path in the O3 pipeline. Wakeup→select→operand-read takes `WAKE_LEAD = ISS_LAT + 1 = 3` (signal-fire → operand-read; ADR §20 G-58 (ISS_LAT merge) as amended by §20 G-61). There is no same-cycle wakeup-select mode — `IQ_WAKE_SELECT_CYCLES` is removed from this spec (block_spec_cl only; block_spec_gem5 retains it untouched).

| Stage | Path | Latency |
|-------|------|---------|
| Wakeup → Select | WriteBack `wakeDependents` → pending → commit → select → FU-alloc → issue | 1 cycle (signal at N → select at N+1) |
| Select → ReadOperand | `issue_req` → `iq_to_exec` register → ReadOperand | 1 cycle (issue at N+1 → operand read at N+2) |
| **Total (signal-fire → operand-read)** | | **2 cycles = `ISS_LAT`** |

**Reference:** [IQ_Block_Spec.md §5.1](IQ_Block_Spec.md).

### 5.4 Squash Latency

IEW-originated squash: IEWControl → Commit (1 cycle, `iewToCommitDelay = 1`) → backward bus (1 cycle) → Fetch/BAC redirect. **Total: 2 cycles** from mispredict detection to fetch redirect.

**Reference:** [IEWControl_Block_Spec.md §4.1](IEWControl_Block_Spec.md).

---

## 6. Design Parameters

Only IEW-level (cross-block) parameters are listed here. Each child and sibling spec carries its own block-local parameters.

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width; `dispatchWidth`, `issueWidth`, `wbWidth` must be ≤ `MaxWidth` |
| `dispatchWidth` | — | Max instructions dispatched per cycle (Dispatch) |
| `issueWidth` | — | Max instructions issued per cycle (IQ + ReadOperand) |
| `wbWidth` | — | Max instructions written back per cycle (WriteBack) |
| `numThreads` | 1 | Hardware threads (≤ `MaxThreads`) |
| `MaxThreads` | compile-time | Max hardware thread count |
| `ISS_LAT` | 2 | Wakeup-signal-fire → consumer-operand-read latency (merged; supersedes `IQ_WAKE_SELECT_CYCLES` — ADR §20 G-58 (ISS_LAT merge)). `WAKE_LEAD = ISS_LAT + 1 = 3` (the `+1` is the NACK-guard cycle — ADR §20 G-61, amending §20 G-58). Scope: block_spec_cl only; block_spec_gem5 retains `IQ_WAKE_SELECT_CYCLES` untouched |
| `DCACHE_HIT_CYCLES` | — | D-cache load hit latency (LSQ) |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency: 0 (combinational) or 1 (registered). When 1, `issueToExecuteDelay` should be ≥ 2 |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (`iq_to_exec`, ReadOperand) |
| `renameToIEWDelay` | — | Pipeline register delay Rename→IEW (Dispatch) |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW backward bus (IEWControl) |
| `iewToCommitDelay` | 1 (fixed) | Pipeline register delay IEW→Commit (IEWControl) |
| `UsePhasedExecution` | `true` | Enable phased execution; incompatible categories use monolithic `inst.execute(xc)` **inside FUPool** (ReadOperand sets the `monolithic` handoff flag) |
| `PhasedCompatibleCategories` | see [O3_Execution_Spec.md §4.1](O3_Execution_Spec.md) | Categories using the phased path (INT_ALU_*, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT/FLOAT_LOAD/STORE) |
| `PhasedPhaseB2Categories` | LSU_* categories | Categories requiring Phase B2 (memory access via LSQ) in addition to Phase B |

**Validation constraints:** `dispatchWidth ≤ MaxWidth`, `issueWidth ≤ MaxWidth`, `wbWidth ≤ MaxWidth`. Block-local parameters (IQSize, LQSize, SQSize, skidBufferMax, PendingWBQueueDepth, cluster counts, FU counts, etc.) are defined in the respective child/sibling specs.

---

## 7. References

### Child specs (control plane)
- [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md) — rename→IQ/LSQ routing, skid buffer, dispatch FSM
- [IQ_Block_Spec.md](IQ_Block_Spec.md) — issue scheduling, dependency graph, 5 clusters (ADR 0008)
- ~~[MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)~~ — memory dependence prediction (IQ grandchild) — eliminated per ADR 0020; StoreSet home: [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md)
- [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md) — squash, drain, retry, SC control, backward bus

### Sibling specs (datapath)
- [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md) — Phase A operand read
- [FUPool_Block_Spec.md](FUPool_Block_Spec.md) — Phase B compute (ADR 0006)
- [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) — Phase B2 memory access (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover)
- [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md) — Phase C writeback, in-flight tracking

### Sibling specs (shared)
- [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) — register readiness
- [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) — register storage

### Parent / top
- [O3_Execution_Spec.md](O3_Execution_Spec.md) — execution subsystem parent (§3.3 phased execution model)
- [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md) — top spec

### ADRs
- [ADR 0001](../changes/o3_execute/adr/0001-phase-c-regfile-write.md) — Phase C regfile write in WriteBack (canonical ordering)
- [ADR 0002](../changes/o3_execute/adr/0002-fupool-registered-completion.md) — N+opLatency FU completion
- [ADR 0006](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md) — FUPool owns Phase B compute
- [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md) — IEW control/datapath split (this spec's basis)
- [ADR 0008](../changes/o3_execute/adr/0008-separated-iq-fu-clusters.md) — separated IQ + FU clusters
- [ADR 0009](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md) — FUPool completion routing via WriteBack

### gem5 reference
- `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` — gem5 C++ monolithic IEW (control+datapath combined; this CL spec splits it per ADR 0007)
