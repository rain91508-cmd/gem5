# O3 Execution — High-Level Block Specification

> **Child specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), ~~[MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)~~ (eliminated per ADR 0020; StoreSet predictor home: [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md)), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md), [O3_Control_Spec.md](O3_Control_Spec.md)
> **Phased execution reference:** [phased_execution_implementation.md](../../changes/pyisa_Execute_Adaptation/phased_execution_implementation.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`, `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`, `src/cpu/o3/mem_dep_unit.hh`, `src/cpu/o3/mem_dep_unit.cc`, `src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`, `src/cpu/o3/scoreboard.hh`, `src/cpu/o3/scoreboard.cc`

---

## 1. Overview

### 1.1 Scope

This spec describes the **O3 execution subsystem**: the pipeline stages and shared resources responsible for instruction dispatch, issue, execution, writeback, operand readiness tracking, and physical register storage. Per [ADR 0007](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), the subsystem is partitioned into a **control plane** (IEW: Dispatch, IQ + ~~MemDepUnit~~ — MDU eliminated per ADR 0020, the StoreSet predictor now an LSQ sub-block, [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md), IEWControl) and **datapath siblings** (ReadOperand, FUPool, LSQ — **[LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), ADR 0043**, WriteBack), plus the **shared resources** PhysRegFile and Scoreboard. These blocks collectively form the execution engine — they carry instruction data, perform computation, access memory, store register values, and track operand readiness to enable out-of-order scheduling.

### 1.2 Block Hierarchy

```
┌──────────────────────────────────────────────────────────────────────┐
│                        O3 EXECUTION                                  │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                    IEW (control plane)                       │   │
│  │  ┌──────────┐    ┌──────────────────┐    ┌──────────────┐    │   │
│  │  │ Dispatch │───→│       IQ         │    │  IEWControl  │    │   │
│  │  │ (routing)│    │ ┌──────────────┐ │    │ (squash,drain│    │   │
│  │  │          │    │ │  MemDepUnit  │ │    │  retry,SC,bw │    │   │
│  │  │          │    │ │ (per-thread) │ │    │  bus)        │    │   │
│  │  │          │    │ └──────────────┘ │    │              │    │   │
│  │  └──────────┘    └──────────────────┘    └──────────────┘    │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                      │
│  Datapath siblings (per ADR 0007 — NOT children of IEW):            │
│  ┌──────────────┐  ┌─────────┐  ┌────────────────┐  ┌───────────┐   │
│  │ ReadOperand  │  │ FUPool  │  │      LSQ       │  │ WriteBack │   │
│  │ (Phase A)    │  │(Phase B)│  │   (Phase B2)   │  │ (Phase C) │   │
│  │ operand read │  │ compute │  │  Load Queue    │  │ writeback │   │
│  │              │  │         │  │  Store Queue   │  │           │   │
│  │              │  │         │  │  (per-thread)  │  │           │   │
│  └──────────────┘  └─────────┘  └────────────────┘  └───────────┘   │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                       Shared Resources                       │   │
│  │                                                              │   │
│  │  ┌──────────────────┐    ┌──────────────────────────────┐   │   │
│  │  │   PhysRegFile    │    │         Scoreboard           │   │   │
│  │  │  ┌────┐┌───────┐ │    │  flat bit-vector:            │   │   │
│  │  │  │Int ││ Float │ │    │  [Int][Float][Vec]...[Misc]  │   │   │
│  │  │  ├────┤├───────┤ │    │  1=ready, 0=busy             │   │   │
│  │  │  │Vec ││  CC   │ │    │                              │   │   │
│  │  │  └────┘└───────┘ │    │  setReg()   ← Writeback      │   │   │
│  │  └──────────────────┘    │  unsetReg() ← Rename (ctrl)  │   │   │
│  │                           │  getReg()   ← Rename        │   │   │
│  │                           └──────────────────────────────┘   │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                      │
│  Interfaces:                                                         │
│    rename_to_iew  ← from Rename (Control)                           │
│    iew_to_commit  → to Commit (Control)                             │
│    wb_rf_write    → to PhysRegFile                                  │
│    wb_sb_req      → to Scoreboard                                   │
│    lsq_dcache_req → to D-Cache                                      │
│    backward_ctrl  ↔ to/from Backward Control Bus                    │
└──────────────────────────────────────────────────────────────────────┘
```

> **Update (ADR o3_execute 0020, 2026-07-23):** The `MemDepUnit (per-thread)` block shown inside the IQ in the diagram above is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), the LSQ owns memory-instruction re-execution; the 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The diagram is retained as the pre-0020 model.

### 1.3 Pipeline Position

```
  Frontend → Decode → Rename → [IEW] → Commit
                 ↑        ↑       │        │
                 │        │       ▼        │
                 │        │  ┌────────────┐ │
                 │        │  │ PhysRegFile│ │
                 │        │  │ Scoreboard │ │
                 │        │  └────────────┘ │
                 │        └───────┬─────────┘
                 └── Backward Control Bus ──┘
```

The IEW stage receives renamed instructions from Rename, dispatches them to the IQ and LSQ, issues ready instructions to functional units, executes them, and writes results back to the PhysRegFile. The Scoreboard tracks operand readiness — marked busy by Rename at allocation time and marked ready by Writeback at completion time. The IQ queries the Scoreboard (via its internal shadow copy) to determine which instructions are ready to issue.

### 1.4 Sub-Block Summary

| Block | Role | Key Data Structures |
|-------|------|---------------------|
| **IEW** | Control plane (ADR 0007): dispatch routing, issue/wakeup, squash/drain/retry orchestration; datapath siblings (ReadOperand, FUPool, LSQ, WriteBack) are NOT children | Skid buffer, dispatch-to-IQ/LSQ routing logic |
| **IQ** | Scheduling engine: dependency tracking, wakeup, select, FU allocation | Dependency graph, ready queues per op-class, IQ-internal regScoreboard |
| **MemDepUnit** | Memory dependence prediction (StoreSet): determines when loads are safe to issue | SSIT (Store Set ID Table), LFST (Last Fetched Store Table), per-instruction MemDepEntry |
| **FUPool** | FU resource management: allocation, busy tracking, completion signaling | Capability matrix, per-op-class round-robin queues, per-FU busy vector, completion counters |
| **LSQ** | Memory access back-end: load/store queue, address computation, D-Cache/DTLB interface | Per-thread LQ (Load Queue) and SQ (Store Queue), store forwarding |
| **PhysRegFile** | Physical register storage: holds actual data values for all renameable register classes | Per-class RegFile SRAM arrays (int, float, vec, vecElem, vecPred, mat, cc) |
| **Scoreboard** | Physical register readiness tracker: enables out-of-order issue by telling the IQ which operands are available | Flat bit-vector indexed by `flatIndex()`; IQ maintains internal shadow copy for critical-path scheduling |

> **Update (ADR o3_execute 0020, 2026-07-23):** The **MemDepUnit** row above is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), the LSQ owns memory-instruction re-execution; the 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The row is retained as the pre-0020 model.

---

## 2. Major Data Structures

### 2.1 Instruction Flow Through the Execution Subsystem

An instruction enters the execution subsystem as a `DynInst` carrying all renamed state (physical source/dest registers, source readiness from Rename's Scoreboard query, opClass from `decode_opClass()`, flags from pyisa `Instruction`). The execution subsystem adds scheduling and result state:

```
DynInst entering IEW:
  ├── staticInst       (pyisa Instruction: opClass, flags: IsLoad, IsStore, IsControl, category, ...)
  ├── seqNum           (unique sequence number)
  ├── opClass          (from decode_opClass(): 'IntAluOp', 'MemReadOp', 'FloatAddOp', etc.)
  ├── category         (from pyisa: 'INT_ALU_RR', 'LSU_INT_LOAD', 'BRANCH', etc.)
  ├── renamedSrcIdx[]  (physical source register IDs)
  ├── renamedDestIdx[] (physical destination register IDs)
  ├── readySrcIdx[]    (source readiness from Rename Scoreboard query)
  └── prevDestIdx[]    (previous physical mapping for commit reclamation)

State added by Execution:
  ├── IQ entry:        dependency graph links, ready queue position, mem_deps_ready
  ├── LSQ entry:       effective address, store data, cache access state
  ├── FU allocation:   fu_idx, opLatency, completion counter
  └── Writeback:       result value, fault info, mispredict flag
```

### 2.2 IQ Internal Data Structures

The IQ is the scheduling engine. Its key internal structures are:

| Structure | Description |
|-----------|-------------|
| **Dependency graph** | Per-physical-register linked list of consumer instructions. When a producer writes back, the IQ walks this list to wake all dependents. |
| **IQ-internal regScoreboard** | A local shadow used for critical-path scheduling without external reads. Initialized to `0` (all busy) at reset, per gem5 `inst_queue.hh:527-533`. It is **NOT a mirror of the main Scoreboard** — the IQ relies on Rename's per-instruction `readySrcIdx[]` for initial readiness, and the shadow scoreboard only catches the Rename→IQ-insert race window (a producer that completes between Rename's readiness query and IQ insertion). Updated by writeback events (`setReg`-equivalent on the IQ's per-physical-register bit when its consumer chain drains). |
| **Ready queues** | Per-op-class priority queues of instructions with all operands ready. Ordered by age (seqNum). |
| **nonSpecInsts map** | Map from seqNum to instruction for non-speculative ops awaiting Commit release. |
| **Per-entry state** | `mem_deps_ready` bit (set by MemDepUnit wakeup), `can_issue` flag, op-class, source ready bits. |

### 2.3 MemDepUnit Internal Data Structures

> **Update (ADR o3_execute 0020, 2026-07-23):** This entire subsection is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is removed; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The structures below are retained as the pre-0020 model.

The MemDepUnit uses a StoreSet predictor (Chrysos & Emer, 1998):

| Structure | Description |
|-----------|-------------|
| **SSIT** (Store Set ID Table) | Maps instruction PCs to Store Set IDs. Set-associative cache indexed by PC hash. |
| **LFST** (Last Fetched Store Table) | Maps SSID → seqNum of most recently dispatched store in that set. Direct-indexed by SSID. |
| **MemDepEntry** | Per-dispatched-memory-instruction: `memDeps` count (number of unresolved store dependencies), `regsReady` flag, `instListIt` for program-order traversal. |
| **Barrier tracking** | `loadBarrierSNs` / `storeBarrierSNs` — sets of store sequence numbers that barriers must wait for. |

### 2.4 FUPool Internal Data Structures

| Structure | Description |
|-----------|-------------|
| **Capability matrix** | `[FU_idx][OpClass] → {supported, opLatency, pipelined}` — which FUs support which operations. |
| **Per-op-class circular queues** | Round-robin FIFOs of FU indices for fair allocation. |
| **Per-FU busy vector** | Bit per FU indicating currently allocated. |
| **Completion counters** | Per-FU down-counter tracking remaining cycles for multi-cycle non-pipelined ops. |
| **Sequence number registers** | Per-FU: which instruction currently owns this FU (for completion signaling). |

### 2.5 LSQ Internal Data Structures

| Structure | Description |
|-----------|-------------|
| **Load Queue (LQ)** | Per-thread circular buffer. Entry: `DynInstPtr`, effective address, size, cache access state. Freed at commit. |
| **Store Queue (SQ)** | Per-thread circular buffer. Entry: `DynInstPtr`, effective address, store data, `canWB` flag. Freed after D-cache writeback. |
| **Store forwarding** | On load execution, the LSQ searches the SQ for older stores to the same address for data forwarding. |
| **Memory ordering** | Tracks `storeInFlight` for TSO serialization; detects ordering violations via address CAM comparison. |

### 2.6 PhysRegFile Storage Organization

The PhysRegFile stores actual register values in **per-class SRAM arrays**. It does NOT store Misc (control) registers — those live in the ThreadContext CSR file.

| Class | SRAM Array | Data Width | Notes |
|-------|-----------|------------|-------|
| Integer | `intRegFile` | IntDataWidth | Scalar GPRs |
| Floating-point | `floatRegFile` | FltDataWidth | Scalar FPRs |
| Vector | `vectorRegFile` | VecDataWidth | Wide vector registers |
| Vector-element | `vectorElemRegFile` | VecElemDataWidth | Per-lane scalar view |
| Predicate | `vecPredRegFile` | VecPredDataWidth | Vector predicate registers |
| Matrix | `matRegFile` | MatDataWidth | Matrix registers |
| Condition-code | `ccRegFile` | CCDataWidth | May be zero entries for ISAs like RISC-V |
| Miscellaneous | **none** | N/A | Stored in ThreadContext, not PhysRegFile |

Each physical register is identified by a `PhysRegId` with a dual-index scheme:
- **`index()`** — per-class index (0, 1, 2, ... within the class). Used for SRAM array access.
- **`flatIndex()`** — globally unique index across all classes. Used by the Scoreboard for readiness tracking.
- **`classValue()`** — `RegClassType` enum (0=Int, 1=Float, ..., 7=Misc). Selects which SRAM array.

The PhysRegFile is **thread-agnostic** — it is a single shared pool. Thread isolation is provided by the per-thread RenameMaps ensuring disjoint physical register assignments.

### 2.7 Scoreboard — Register Readiness

The Scoreboard is a **flat bit-vector** indexed by `flatIndex()` (the globally unique physical register index). One bit per physical register across all classes:

```
[IntRegs][FloatRegs][VecRegs][VecElemRegs][VecPredRegs][MatRegs][CCRegs][MiscRegs]
```

- `1` = ready (register has valid data)
- `0` = busy (register allocated but not yet written)

Initial state: all bits are `1` (ready). Free registers are always ready — they are only marked busy when Rename allocates them via `unsetReg()`.

**Why the Scoreboard belongs in the Execution subsystem:**

The Scoreboard's primary purpose is to enable out-of-order instruction issue. Its critical consumer is the IQ, which uses readiness information to determine which instructions can be scheduled. The IQ even maintains its own internal shadow copy (`regScoreboard`) to avoid external reads on the critical wakeup→select path — proving that readiness tracking is fundamentally an execution scheduling concern.

Rename's use of the Scoreboard (`unsetReg` at allocation, `getReg` for source readiness) is initialization and optimization — important, but secondary to the core scheduling function. The Rename queries could be routed through the IQ's shadow copy if desired.

**Operations:**

| Operation | Caller | Purpose |
|-----------|--------|---------|
| `unsetReg(phys_reg)` | Rename (Control) | Mark register busy when allocated as a destination |
| `setReg(phys_reg)` | Writeback (IEW) | Mark register ready when result is produced |
| `getReg(phys_reg)` | Rename | Query readiness (Rename for early source marking). The IQ does NOT query the main Scoreboard — it uses its own internal `regScoreboard` shadow, initialized to `0` (all busy) at reset per `inst_queue.hh:527-533`, and updated only by writeback events. Initial per-instruction source readiness comes from Rename via `readySrcIdx[]` at dispatch time (which catches the producer-already-complete case); the shadow scoreboard's role is to track readiness changes that occur after dispatch (the Rename→IQ-insert race window). C++ evidence: `inst_queue.hh:527-533`, `inst_queue.cc:1475`, `rename.cc:1099`. |

---

## 3. Data and Instruction Flow

### 3.1 Dispatch Flow

Instructions arrive from Rename via the `rename_to_iew` interface. The IEW dispatch logic routes each instruction based on its type:

```
for each instruction from Rename:
    if decoded.IsLoad           → IQ.insert(inst) + LSQ.insertLoad(inst)
    if decoded.IsStore          → IQ.insert(inst) + LSQ.insertStore(inst)
    if decoded.IsAtomic         → IQ.insertNonSpec(inst) + LSQ.insertStore(inst)
    if decoded.IsStoreConditional → IQ.insertNonSpec(inst) + LSQ.insertStore(inst)
    if decoded.IsBarrier        → IQ.insertBarrier(inst)
    if decoded.IsNonSpeculative → IQ.insertNonSpec(inst)
    if decoded.IsNop            → IQ.insert(inst); NoNeedFU path (op_class == No_OpClass per `inst_queue.cc:912-939`): IQ issues with fu_idx=-1, ReadOperand short-circuits (no FU allocation, immediate Phase C writeback)
    else                        → IQ.insert(inst)
```

The IQ insertion qualifier (2-bit) encodes the scheduling mode:
- `00` Normal: register dependencies + MemDepUnit + addIfReady
- `01` Non-speculative: skip dependency registration, wait for Commit `nonSpecSeqNum`
- `10` Barrier: same as non-speculative + MemDepUnit.insertBarrier()

> **Update (ADR o3_execute 0020, 2026-07-23):** The `MemDepUnit` references in the qualifier descriptions above are **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is removed; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The qualifier descriptions are retained as the pre-0020 model.

### 3.2 Issue Flow (IQ Scheduling)

The IQ schedules instructions through a **wakeup → select → issue** pipeline:

**Wakeup:** When a producer completes writeback, the IQ walks the dependency graph for that physical register, marking each consumer's source as ready. For memory instructions, the MemDepUnit pushes `mdu_wakeup_valid` when memory dependencies resolve.

**Select:** Each cycle, the IQ scans the per-op-class ready queues and selects the globally oldest ready instruction(s), subject to:
- FU availability (FUPool.getUnit succeeds, using `opClass` from pyisa decode to match against the capability matrix)
- Issue width limit
- `!bc_serialize_after_active[tid]` (no serialization stall)
- No pending broadcast wakeup

**Issue:** Selected instructions are sent to Execute with their allocated FU index. For pipelined FUs, the FU is freed immediately. For non-pipelined FUs, a registered completion counter is loaded with `opLatency`; the FUPool fires `fu_complete` at cycle `N+opLatency` (where N is the issue cycle), per ADR 0002. This is a 1-cycle shift from gem5's `N+opLatency-1` (`inst_queue.cc:962-963`), adopted as a deliberate CL adaptation — a registered down-counter is directly synthesizable, whereas gem5's event-fires-at-end-of-cycle semantics map awkwardly to RTL.

### 3.3 Execute Flow

The O3 execution subsystem supports **two execution models**: phased execution (preferred) and monolithic execution (fallback).

> **Update (ADR o3_execute 0012, 2026-07-23):** The "two execution models" framing above is **eliminated**. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) (Accepted), all FU ops use pure `compute()` with no DynInst/ExecContext on `fu_operand`. Trap detection moves to Commit. The "monolithic execution" fallback is eliminated — there is no second execution model. The two-model description is retained as the pre-0012 model.

#### 3.3.1 Phased Execution Model (Primary)

Phased execution decomposes instruction execution into three distinct phases that map to O3 pipeline stages:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    Phased Execution Architecture                            │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   Phase A (Issue/Read)     Phase B (Execute)        Phase C (Writeback)    │
│   ┌─────────────────┐      ┌─────────────────┐      ┌─────────────────┐    │
│   │ read_operands() │ ───→ │ inst.compute()  │ ───→ │ write_results() │    │
│   │                 │      │                 │      │                 │    │
│   │ Read source     │      │ Pure computation│      │ Write results   │    │
│   │ registers from  │      │ (no xc access)  │      │ to dest regs    │    │
│   │ PhysRegFile     │      │                 │      │                 │    │
│   └─────────────────┘      └────────┬────────┘      └─────────────────┘    │
│                                     │                                       │
│                          ┌──────────┴──────────┐                           │
│                          │  Phase B2 (LSU)     │                           │
│                          │  mem_access()       │                           │
│                          │  EA → D-Cache read  │                           │
│                          └─────────────────────┘                           │
│                                                                             │
│   Central dispatcher: execute_phased(inst, xc, trace_data)                  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Phase A: Read Operands** (Issue stage)
- Reads source register values from PhysRegFile using renamed physical register IDs
- Returns a typed `Operands` dataclass (e.g., `IntAluRROperands`, `LsuIntLoadOperands`)
- No side effects — pure read-only operation

**Phase B: Compute** (Execute stage)
- Calls `inst.compute(operands)` — a pure function with no `ExecContext` dependency
- Performs the actual computation (ALU ops, branch target calculation, effective address computation)
- Returns a `Result` dataclass (e.g., `IntAluRRResult`, `LsuEaResult`)

**Phase B2: Memory Access** (Execute stage for LSU)
- For load/store instructions, performs actual D-Cache access
- Load: `xc.mem_read(eff_addr)` → returns loaded data
- Store: `xc.mem_write(eff_addr, store_data)`
- Returns final result for Phase C

**Phase C: Write Results** (Writeback stage)
- Writes result values to destination physical registers in PhysRegFile
- Updates Scoreboard to mark registers ready
- Triggers IQ wakeup for dependent instructions

#### 3.3.2 Monolithic Execution Model (Fallback)

> **Update (ADR o3_execute 0012, 2026-07-23):** This entire subsection is **eliminated**. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) (Accepted), all FU ops use pure `compute()` with no DynInst/ExecContext on `fu_operand`. Trap detection moves to Commit. The "monolithic execution" fallback is eliminated — there is no second execution model. The fallback description below is retained as the pre-0012 model.

For instructions that cannot use phased execution (incompatible categories), the system falls back to the traditional `inst.execute(xc, trace_data)` method:

```
ALU/Control ops  →  decoded.execute(xc, trace_data)  → FU execution (combinational or multi-cycle)
Load ops         →  LSQ.executeLoad()       → D-Cache access → async writeback
Store ops        →  LSQ.executeStore()      → address compute, wait for commit
```

The pyisa-generated `execute(xc, trace_data)` method on each instruction class performs the actual computation — reading source operands from the `ExecContext` (which maps to renamed physical registers), performing the operation, and writing results back.

#### 3.3.3 Integration with O3 Pipeline

| Phased Phase | O3 Pipeline Stage | Operations |
|--------------|-------------------|------------|
| Phase A | Issue | Read source operands from PhysRegFile; FU allocation |
| Phase B | Execute | Pure computation in FU; for LSU, compute effective address |
| Phase B2 | Execute (LSU only) | D-Cache access for loads/stores |
| Phase C | Writeback | Write results to PhysRegFile; update Scoreboard; wake dependents |

The central dispatcher `execute_phased()` from `phase_executor.py` is called by the O3 execute stage:

```python
from pyisa.riscv.phase_executor import execute_phased

# In O3 Execute stage:
if inst.category in PHASED_COMPATIBLE_CATEGORIES:
    execute_phased(inst, xc)  # Three-phase execution
else:
    inst.execute(xc, trace_data)  # Fallback to monolithic
```

### 3.4 Writeback Flow

When an instruction completes (ALU result ready, FU completion counter expires, or load data returns):

The canonical Phase C sub-step ordering is `wakeDependents → setReg → rf_write → wb_rob_update` (ADR 0001). This ordering is non-semantic in CL — all sub-steps buffer to `pending_*` and commit at `@update_ff` — but matches gem5's `wakeDependents`-before-`setReg` ordering at `iew.cc:1407,1416` and keeps the spec aligned with the canonical RTL pipeline.

1. **IQ wakeup (wakeDependents):** Walk dependency graph for each destination register, wake all consumer instructions.
2. **Scoreboard update (setReg):** `scoreboard->setReg(destPhysReg)` — mark destination register as ready.
3. **PhysRegFile write (rf_write):** `regFile->setReg(destPhysReg, result)` — store the result value (Phase C placement per ADR 0001).
4. **ROB update (wb_rob_update):** `rob->wbUpdate(seqNum)` — mark instruction as executed, record fault/mispredict info.
5. **Mispredict detection:** If `inst->mispredicted()`, signal squash to Commit via `iew_to_commit`.
6. **Memory violation detection:** If `lsq.violation(tid)`, signal squash to Commit.

### 3.5 Scoreboard Lifecycle

The Scoreboard tracks each physical register through its lifecycle:

```
Free (ready=1)
    │
    │ Rename allocates dest reg → unsetReg(phys_reg)
    ▼
Busy (ready=0)  ←── instruction dispatched to IQ, waiting for producer
    │
    │ Producer completes writeback → setReg(phys_reg)
    ▼
Ready (ready=1)  ←── consumers can now be woken and issued
    │
    │ (register may be re-allocated by a later rename, restarting the cycle)
    ▼
Free (ready=1)   ←── old mapping freed at commit; register returns to FreeList
```

### 3.6 PhysRegFile Read/Write Flow

**Read (Execute):** Before an instruction executes, the IQ reads source operand values from the PhysRegFile using the renamed physical source register IDs. The read uses `classValue()` to select the SRAM array and `index()` to address within it.

**Write (Writeback):** After execution, the writeback stage writes the result to the PhysRegFile using the renamed physical destination register ID.

The PhysRegFile is purely a storage block — it has no notion of instruction sequence, speculation, or pipeline stage. It simply provides read and write ports indexed by physical register ID.

---

## 4. Instruction Categories

The phased execution model categorizes instructions based on their operand/result signatures. Each instruction has a `category` attribute set by the ISA parser.

### 4.1 Compatible Categories (Phased Execution)

These categories use the full three-phase execution path:

| Category | Description | Operands | Result | Typical opClass |
|----------|-------------|----------|--------|-----------------|
| `INT_ALU_RR` | Integer ALU reg-reg (add, sub, xor, etc.) | 2 int src | 1 int dst | IntAluOp |
| `INT_ALU_RI` | Integer ALU reg-imm (addi, slli, etc.) | 1 int src + imm | 1 int dst | IntAluOp |
| `INT_ALU_CM_MV` | C.MV (1 src, 1 dst) | 1 int src | 1 int dst | IntAluOp |
| `LUI_AUIPC` | LUI, AUIPC | pc + imm | 1 int dst | IntAluOp |
| `BRANCH` | Conditional branches | 2 int src + pc + npc + imm | new_npc | IntAluOp |
| `JUMP_JAL` | JAL | pc + npc + imm | link + new_npc | IntAluOp |
| `JUMP_JALR` | JALR | 1 int src + npc + imm | link + new_npc | IntAluOp |
| `JUMP_CJ` | C.J | pc + imm | new_npc | IntAluOp |
| `JUMP_CJR` | C.JR | 1 int src | new_npc | IntAluOp |
| `FPU_RR` | FPU reg-reg | 2 float src | 1 float dst | FloatAddOp, etc. |
| `FPU_RI` | FPU reg-imm | 1 float src | 1 float dst | FloatAddOp, etc. |
| `FPU_FMA` | FPU fused multiply-add | 3 float src | 1 float dst | FloatMultOp, etc. |
| `FPU_COMPARE` | FPU compare | 2 float src | 1 int dst | FloatCmpOp |
| `FPU_FLOAT_TO_INT` | FCVT float→int | 1 float src | 1 int dst | FloatCvtOp |
| `FPU_INT_TO_FLOAT` | FCVT int→float | 1 int src | 1 float dst | FloatCvtOp |
| `LSU_INT_LOAD` | Integer load | 1 int src (base) | 1 int dst | MemReadOp |
| `LSU_INT_STORE` | Integer store | 2 int src (base+data) | (none) | MemWriteOp |
| `LSU_FLOAT_LOAD` | Float load | 1 int src (base) | 1 float dst | MemReadOp |
| `LSU_FLOAT_STORE` | Float store | 1 int + 1 float src | (none) | MemWriteOp |

> **D9 amendment — flag-raising FPU opClasses and the implicit fflags dest (ADR 0007):** The flag-raising FPU opClasses — FloatAdd, FloatCmp, FloatCvt, FloatDiv, FloatMult, FloatMultAcc, FloatSqrt (NOT FloatMisc = fsgnj/fmv/fclass) — plus the fcsr-family CSR ops (csr_num ∈ {0x001, 0x002, 0x003}) carry an **implicit second dest `(FFLAGS,0)`** (REG_CLASS_FFLAGS=7, injected at decode per ADR 0007 step 1). These opClasses write the **implicit fflags dest**; the fflags **OR-accrual happens at FUPool completion** (`result_data[fflags_dest] = od[fflags_src] | (flags & 0x1F)`, ADR 0007 D9-3) — the old D3 `bundle.fp_flags → WriteBack` OR path is removed. The `flags` field on the FPU result dataclasses (`FpuRRResult.flags`, `FpuFMAResult.flags`, etc.) carries the IEEE-754 NV/DZ/OF/UF/NX bits from `compute()`; FUPool applies the OR-accrual. When `rd==x0` zeroes the ISA dest count, the implicit fflags dest compacts into `dest[0]` (ADR 0007 step 1).

### 4.2 Incompatible Categories (Fallback to Monolithic)

> **Update (ADR o3_execute 0012, 2026-07-23):** This entire subsection is **eliminated**. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) (Accepted), all FU ops use pure `compute()` with no DynInst/ExecContext on `fu_operand`. Trap detection moves to Commit. The "monolithic execution" fallback is eliminated — there is no second execution model. The "incompatible categories" table below is retained as the pre-0012 model.

These categories fall back to `inst.execute(xc)` because they have impure `compute()` methods:

| Category | Description | Why Incompatible |
|----------|-------------|------------------|
| `CSR` | CSR read/write | Calls `xc.read_csr()`, `xc.write_csr()` |
| `SYSTEM_PRIV` | ECALL, EBREAK, MRET, SRET, WFI, etc. | Calls `xc.do_ecall()`, `xc.do_mret()`, etc. |
| `SYSTEM_FENCE` | FENCE | Calls `xc.do_fence()` |
| `SYSTEM_FENCE_I` | FENCE.I | Calls `xc.do_fence_i()` |
| `LSU_ATOMIC` | AMO (amoswap, amoadd, etc.) | Calls `xc.atomic_rmw()` |
| `LSU_LR_SC` | LR/SC | Calls `xc.load_reserved()`, `xc.store_conditional()` |
| `ZCMP_STACK` | cm.push, cm.pop, cm.popret, cm.popretz | Multi-register push/pop with memory access |
| `ZCMP_MV` | cm.mva01s, cm.mvsa01 | Multi-register moves |
| `PSEUDO_OP` | M5Op | gem5 pseudo-instruction (no-op) |
| `SYSTEM_VSETVL` | vsetvl, vsetvli, vsetivli | Vector config CSR writes |
| `VEC_*` | All vector instructions | Vector stubs, not yet implemented |

### 4.3 Dataclasses for Phased Execution

**Operands Dataclasses** (Phase A → Phase B):
- `IntAluRROperands(src_val_0, src_val_1)`
- `IntAluRIOperands(src_val_0, imm)`
- `LuiAuipcOperands(pc_val, imm)`
- `LsuIntLoadOperands(src_val_0)`
- `LsuIntStoreOperands(src_val_0, src_val_1)`
- `BranchOperands(src_val_0, src_val_1, pc_val, npc_val, imm)`
- `FpuRROperands(src_val_0, src_val_1)`, etc.

**Rounding-mode field (2026-11-27):** the five FPU operands dataclasses — `FpuRROperands`, `FpuRIOperands`, `FpuFMAOperands`, `FpuFloatToIntOperands`, `FpuIntToFloatOperands` — each carry a `frm` field that the shorthand above predates. The field transports the dynamic rounding-mode value to the FU: it is read from the renamed fcsr under the D9 fcsr-family flow and packaged upstream with the operands. A compute body takes the effective rounding mode from the instruction's static rm field when that field encodes a mode, and from this `frm` field when it encodes dynamic rounding. `FpuCompareOperands` carries no such field — compares do not round.

**Result Dataclasses** (Phase B → Phase C):
- `IntAluRRResult(result_0)`
- `LsuEaResult(eff_addr)` — Phase B output for loads
- `LsuIntLoadResult(result_0)` — Phase B2 output
- `BranchResult(new_npc)`, etc.

---

## 5. Key Events

### 5.1 Instruction Dispatch

| Aspect | Description |
|--------|-------------|
| **Trigger** | Renamed instructions arrive from Rename via `rename_to_iew` |
| **Pre-condition** | IEW skid buffer not full; IQ/LSQ have free entries |
| **Actions** | Route instruction to IQ and/or LSQ based on type; set insertion qualifier |
| **Post-condition** | Instruction allocated in IQ and/or LSQ; dependency tracking initialized |

### 5.2 Instruction Issue

| Aspect | Description |
|--------|-------------|
| **Trigger** | All source operands ready (register + memory dependencies resolved) |
| **Pre-condition** | FU available for the instruction's opClass; no serialization stall |
| **Actions** | Allocate FU via FUPool; read source operands from PhysRegFile (Phase A); send to Execute |
| **Post-condition** | FU marked busy; instruction removed from ready queue; operands available for Phase B |

### 5.3 Instruction Execution (Phased)

| Aspect | Description |
|--------|-------------|
| **Trigger** | Instruction issued to FU with operands from Phase A |
| **Pre-condition** | FU allocated; operands dataclass populated |
| **Actions** | **Phase B:** `inst.compute(operands)` → Result; **Phase B2 (LSU):** `mem_access()` → Final Result |
| **Post-condition** | Computation complete; result dataclass ready for Phase C |

### 5.4 Instruction Completion (Writeback)

| Aspect | Description |
|--------|-------------|
| **Trigger** | FU completion counter expires (ALU) or load data returns from D-Cache |
| **Pre-condition** | Instruction has been issued and executed through Phase B/B2 |
| **Actions** | **Phase C:** Write result to PhysRegFile; set Scoreboard ready bit; wake IQ dependents; update ROB; check for mispredict/violation |
| **Post-condition** | Destination register ready; dependent instructions woken; ROB entry updated |

### 5.5 Memory Dependence Resolution

> **Update (ADR o3_execute 0020, 2026-07-23):** This entire event description is **eliminated**. Per [ADR 0020](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (Accepted), MemDepUnit is removed; the LSQ owns memory-instruction re-execution. The 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) and the `mdu_wakeup_valid` signal are removed. The IQ's role for memory instructions narrows to source-operand readiness + first-issue trigger. `MemDepUnit_Block_Spec.md` is properly marked DEPRECATED. The table below is retained as the pre-0020 model.

| Aspect | Description |
|--------|-------------|
| **Trigger** | Store completes writeback; barrier resolves |
| **Pre-condition** | MemDepUnit has tracked dependent loads for this store/barrier |
| **Actions** | MemDepUnit decrements `memDeps` for each dependent; when `memDeps == 0`, pushes `mdu_wakeup_valid` to IQ |
| **Post-condition** | Dependent loads become ready for issue (if register operands also ready) |

### 5.6 FU Completion

> **Update (ADR o3_execute 0012, 2026-07-23):** The `fu_complete_valid`/seqNum completion-event description in this table reflects the pre-0012 model. Per [ADR 0012](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md) (Accepted), all FU ops use pure `compute()` with no DynInst/ExecContext on `fu_operand`. Trap detection moves to Commit. The "monolithic execution" fallback is eliminated — there is no second execution model. The completion-event table below is retained as the pre-0012 model.

| Aspect | Description |
|--------|-------------|
| **Trigger** | FU completion counter reaches zero (non-pipelined) or instruction finishes (pipelined) |
| **Pre-condition** | FU was allocated to an instruction |
| **Actions** | FUPool asserts `fu_complete_valid` with instruction seqNum; IQ processes completion event |
| **Post-condition** | FU freed (non-pipelined) or already freed (pipelined); instruction enters writeback |

### 5.7 Scoreboard Readiness Transition

| Aspect | Description |
|--------|-------------|
| **Trigger** | Writeback completes for a producing instruction (Phase C) |
| **Pre-condition** | Destination physical register was marked busy by Rename |
| **Actions** | `scoreboard->setReg(phys_reg)` — flip bit from 0 to 1; IQ shadow copy updated; IQ walks dependency graph to wake consumers |
| **Post-condition** | All dependent instructions now see this source as ready; eligible for issue if all other sources also ready |

### 5.8 Squash (Execution Perspective)

| Aspect | Description |
|--------|-------------|
| **Trigger** | Commit broadcasts `squash` + `squashedSeqNum` on backward bus |
| **Pre-condition** | IEW dispatch reads `fromCommit->commitInfo[tid].squash` |
| **Actions** | IQ invalidates all entries younger than squash point; LSQ squashes speculative loads (stores survive if committed); FUPool frees all in-flight FUs (full pipeline flush only); dispatch discards in-flight instructions; Scoreboard bits for squashed dest regs are restored by Rename during squash recovery |
| **Post-condition** | Pipeline drained of squashed instructions; ready to resume from new PC |

---

## 6. Relationship to Control

The execution subsystem is the **computation substrate** — it performs the actual computation, memory access, register storage, and operand readiness tracking. The control subsystem (Decode, Rename, Commit, RenameMap, FreeList, ROB) provides the **orchestration** — it manages register renaming, resource allocation, program order, and squash recovery.

Key interfaces between execution and control:

| Interface | Direction | Purpose |
|-----------|-----------|---------|
| `rename_to_iew` | Control → Execution | Renamed instructions enter the execution subsystem |
| `iew_to_commit` | Execution → Control | Writeback completion, mispredict/violation signals |
| `wb_rf_write` | Execution → Storage | Write results to PhysRegFile |
| `wb_sb_req` | Execution → Scoreboard | Mark destination register ready |
| `wb_rob_update` | Execution → Control | Update ROB completion status |
| `rename_sb_req` | Control → Scoreboard | Mark destination register busy (unsetReg at allocation) |
| Backward bus | Control → Execution | Squash signals, nonSpecSeqNum, free entry counts |

---

## 7. Interface Changes for Phased Execution

To support phased execution in O3, the following interfaces are affected:

### 7.1 Instruction Interface

Each `DynInst` carries its `staticInst` (pyisa Instruction) which now includes:
- `inst.category` — string identifying the phased execution category
- `inst.compute(operands)` — pure computation method (for compatible categories)
- `inst.execute(xc, trace_data)` — monolithic execution (fallback)

### 7.2 Execute Stage Interface

The O3 execute stage calls the central dispatcher:

```python
from pyisa.riscv.phase_executor import execute_phased, PHASED_COMPATIBLE_CATEGORIES

# Check if instruction supports phased execution
if inst.category in PHASED_COMPATIBLE_CATEGORIES:
    execute_phased(inst, xc, trace_data)
else:
    inst.execute(xc, trace_data)
```

### 7.3 Issue Stage Changes

For phased execution, **Phase A** (operand read) is now owned by the **ReadOperand** block (a datapath sibling of IEW per ADR 0007) — no longer "the Issue stage" directly. See [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md):
- Reads source registers from PhysRegFile using renamed physical register IDs
- Packages operands into the appropriate dataclass
- Passes operands to FUPool (Phase B) alongside the instruction, via `fu_operand_data[MaxSrcRegs]`

### 7.4 Writeback Stage Changes

**Phase C** (result write) is now owned by the **WriteBack** block (a datapath sibling of IEW per ADR 0007) — no longer "the Writeback stage" directly. See [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md):
- Receives arrayed result data `{fu_complete_seqnum, fu_complete_result_data[MaxDestRegs]}` from FUPool (per ADR 0009)
- Writes to destination physical registers in PhysRegFile
- Updates Scoreboard and signals IQ via `wb_wake_seqnum` to wake dependents (per ADR 0009)

---

## 8. References

- **Phased Execution Implementation:** `src/cpu/pyo3/docs/changes/pyisa_Execute_Adaptation/phased_execution_implementation.md`
- **Phase Executor:** `src/cpu/pyo3/pymtl3/pyisa/riscv/phase_executor.py`
- **Phase Dataclasses:** `src/cpu/pyo3/pymtl3/pyisa/riscv/phase_dataclasses.py`
- **ISA Parser:** `src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/isa_parser.py`
