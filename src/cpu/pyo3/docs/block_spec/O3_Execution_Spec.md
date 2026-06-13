# O3 Execution — High-Level Block Specification

> **Child specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Sibling specs:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md), [O3_Control_Spec.md](O3_Control_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`, `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`, `src/cpu/o3/mem_dep_unit.hh`, `src/cpu/o3/mem_dep_unit.cc`, `src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`, `src/cpu/o3/scoreboard.hh`, `src/cpu/o3/scoreboard.cc`

---

## 1. Overview

### 1.1 Scope

This spec describes the **O3 execution subsystem**: the pipeline stages and shared resources responsible for instruction dispatch, issue, execution, writeback, operand readiness tracking, and physical register storage. It covers the IEW stage and its sub-blocks (IQ, LSQ, FUPool, MemDepUnit), plus the PhysRegFile and Scoreboard. These blocks collectively form the execution engine — they carry instruction data, perform computation, access memory, store register values, and track operand readiness to enable out-of-order scheduling.

### 1.2 Block Hierarchy

```
┌──────────────────────────────────────────────────────────────────────┐
│                        O3 EXECUTION                                  │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │                         IEW                                   │   │
│  │                                                               │   │
│  │  ┌──────────┐    ┌──────────────────┐    ┌──────────────┐    │   │
│  │  │ Dispatch │───→│       IQ         │───→│   Execute    │    │   │
│  │  │ (routing)│    │ ┌──────────────┐ │    │ (FU / LSQ)   │    │   │
│  │  │          │    │ │  MemDepUnit  │ │    └──────┬───────┘    │   │
│  │  │          │    │ │  (per-thread)│ │           │            │   │
│  │  │          │    │ └──────────────┘ │           ▼            │   │
│  │  │          │    │ ┌──────────────┐ │    ┌──────────────┐    │   │
│  │  │          │    │ │   FUPool     │ │    │  Writeback   │    │   │
│  │  │          │    │ │  (shared)    │ │    └──────┬───────┘    │   │
│  │  │          │    │ └──────────────┘ │           │            │   │
│  │  └──────────┘    └──────────────────┘           │            │   │
│  │       │                  │                      │            │   │
│  │       ▼                  ▼                      │            │   │
│  │  ┌──────────────────────────────────────┐       │            │   │
│  │  │               LSQ                    │       │            │   │
│  │  │  ┌────────────┐  ┌────────────────┐  │       │            │   │
│  │  │  │ Load Queue │  │  Store Queue   │  │       │            │   │
│  │  │  │ (per-thrd) │  │  (per-thread)  │  │       │            │   │
│  │  │  └────────────┘  └────────────────┘  │       │            │   │
│  │  └──────────────────────────────────────┘       │            │   │
│  └─────────────────────────────────────────────────┼────────────┘   │
│                                                    │                │
│  ┌─────────────────────────────────────────────────┼────────────┐   │
│  │                   Shared Resources              │            │   │
│  │                                                 ▼            │   │
│  │  ┌──────────────────┐    ┌──────────────────────────────┐   │   │
│  │  │   PhysRegFile    │    │         Scoreboard           │   │   │
│  │  │  ┌────┐┌───────┐ │    │  flat bit-vector:            │   │   │
│  │  │  │Int ││ Float │ │    │  [Int][Float][Vec]...[Misc]  │   │   │
│  │  │  ├────┤├───────┤ │    │  1=ready, 0=busy             │   │   │
│  │  │  │Vec ││  CC   │ │    │                              │   │   │
│  │  │  └────┘└───────┘ │    │  setReg()   ← Writeback      │   │   │
│  │  └──────────────────┘    │  unsetReg() ← Rename (ctrl)  │   │   │
│  │                           │  getReg()   ← IQ, Rename    │   │   │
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
| **IEW** | Top-level container: dispatch routing, execute orchestration, writeback coordination | Skid buffer, dispatch-to-IQ/LSQ routing logic |
| **IQ** | Scheduling engine: dependency tracking, wakeup, select, FU allocation | Dependency graph, ready queues per op-class, IQ-internal regScoreboard |
| **MemDepUnit** | Memory dependence prediction (StoreSet): determines when loads are safe to issue | SSIT (Store Set ID Table), LFST (Last Fetched Store Table), per-instruction MemDepEntry |
| **FUPool** | FU resource management: allocation, busy tracking, completion signaling | Capability matrix, per-op-class round-robin queues, per-FU busy vector, completion counters |
| **LSQ** | Memory access back-end: load/store queue, address computation, D-Cache/DTLB interface | Per-thread LQ (Load Queue) and SQ (Store Queue), store forwarding |
| **PhysRegFile** | Physical register storage: holds actual data values for all renameable register classes | Per-class RegFile SRAM arrays (int, float, vec, vecElem, vecPred, mat, cc) |
| **Scoreboard** | Physical register readiness tracker: enables out-of-order issue by telling the IQ which operands are available | Flat bit-vector indexed by `flatIndex()`; IQ maintains internal shadow copy for critical-path scheduling |

---

## 2. Major Data Structures

### 2.1 Instruction Flow Through the Execution Subsystem

An instruction enters the execution subsystem as a `DynInst` carrying all renamed state (physical source/dest registers, source readiness from Rename's Scoreboard query, opClass from `staticInst.opClass` or `decode_opClass(machInst)`, flags from pyisa `Instruction`). The execution subsystem adds scheduling and result state:

```
DynInst entering IEW:
  ├── staticInst       (pyisa Instruction from decoder.decode_inst(machInst):
  │                    provides opClass, numSrcRegs, numDestRegs, flags
  │                    (IsLoad, IsStore, IsControl, ...),
  │                    branch_target(pc, rs1_val), execute(xc))
  ├── seqNum           (unique sequence number)
  ├── opClass          (from staticInst.opClass or decode_opClass(machInst):
  │                    'IntAluOp', 'MemReadOp', 'FloatAddOp', etc.)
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
| **IQ-internal regScoreboard** | A local shadow copy of the main Scoreboard, maintained for critical-path scheduling without external reads. Initialized from the main Scoreboard at dispatch time; updated by writeback events. |
| **Ready queues** | Per-op-class priority queues of instructions with all operands ready. Ordered by age (seqNum). |
| **nonSpecInsts map** | Map from seqNum to instruction for non-speculative ops awaiting Commit release. |
| **Per-entry state** | `mem_deps_ready` bit (set by MemDepUnit wakeup), `can_issue` flag, op-class, source ready bits. |

### 2.3 MemDepUnit Internal Data Structures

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
| `getReg(phys_reg)` | Rename, IQ | Query readiness (Rename for early source marking; IQ for dispatch-time dependency init) |

---

## 3. Data and Instruction Flow

### 3.1 Dispatch Flow

Instructions arrive from Rename via the `rename_to_iew` interface. The IEW dispatch logic routes each instruction based on its type:

```
for each instruction from Rename:
    if isLoad()        → IQ.insert(inst) + LSQ.insertLoad(inst)
    if isStore()       → IQ.insert(inst) + LSQ.insertStore(inst)
    if isAtomic()      → IQ.insertNonSpec(inst) + LSQ.insertStore(inst)
    if isStoreCond()   → IQ.insertNonSpec(inst) + LSQ.insertStore(inst)
    if isBarrier()     → IQ.insertBarrier(inst)
    if isNonSpec()     → IQ.insertNonSpec(inst)
    if isNop()         → bypass IQ/LSQ, mark complete immediately
    else               → IQ.insert(inst)
```

The IQ insertion qualifier (2-bit) encodes the scheduling mode:
- `00` Normal: register dependencies + MemDepUnit + addIfReady
- `01` Non-speculative: skip dependency registration, wait for Commit `nonSpecSeqNum`
- `10` Barrier: same as non-speculative + MemDepUnit.insertBarrier()

### 3.2 Issue Flow (IQ Scheduling)

The IQ schedules instructions through a **wakeup → select → issue** pipeline:

**Wakeup:** When a producer completes writeback, the IQ walks the dependency graph for that physical register, marking each consumer's source as ready. For memory instructions, the MemDepUnit pushes `mdu_wakeup_valid` when memory dependencies resolve.

**Select:** Each cycle, the IQ scans the per-op-class ready queues and selects the globally oldest ready instruction(s), subject to:
- FU availability (FUPool.getUnit succeeds, using `opClass` from `staticInst.opClass` or `decode_opClass(machInst)` to match against the capability matrix)
- Issue width limit
- `!bc_serialize_after_active[tid]` (no serialization stall)
- No pending broadcast wakeup

**Issue:** Selected instructions are sent to Execute with their allocated FU index. For pipelined FUs, the FU is freed immediately. For non-pipelined FUs, a completion counter is loaded with `opLatency`.

### 3.3 Execute Flow

Instructions are executed based on type:

```
ALU/Control ops  →  staticInst.execute(xc)  → FU execution (combinational or multi-cycle)
Load ops         →  LSQ.executeLoad()       → D-Cache access → async writeback
Store ops        →  LSQ.executeStore()      → address compute, wait for commit
```

The pyisa-generated `execute(xc)` method on each instruction class performs the actual computation — reading source operands from the `ExecContext` (which maps to renamed physical registers), performing the operation, and writing results back. For memory instructions, the LSQ handles address computation and cache access; the `execute()` method handles the data manipulation (sign extension, store data preparation, etc.).

For a hardware-friendly pipeline, `execute(xc)` is decomposed into three phases (per the pyisa Decode Info Gap Analysis, Phase 3): **operand read** from PhysRegFile at issue time using `renamedSrcIdx[]`, **pure computation** (the ALU logic extracted from `execute()`), and **result writeback** to PhysRegFile using `renamedDestIdx[]`. The `numSrcRegs` class attribute determines how many PhysRegFile reads are needed; `numDestRegs` determines how many writes.

For loads, the LSQ computes the effective address, checks for store forwarding, and issues a D-Cache request. The load writeback is asynchronous — it occurs when the cache response arrives.

For stores, the LSQ computes the address and stores the data in the SQ entry. The actual D-Cache writeback happens after the store commits.

### 3.4 Writeback Flow

When an instruction completes (ALU result ready, FU completion counter expires, or load data returns):

1. **Scoreboard update:** `scoreboard->setReg(destPhysReg)` — mark destination register as ready.
2. **IQ wakeup:** Walk dependency graph for each destination register, wake all consumer instructions.
3. **PhysRegFile write:** `regFile->setReg(destPhysReg, result)` — store the result value.
4. **ROB update:** `rob->wbUpdate(seqNum)` — mark instruction as executed, record fault/mispredict info.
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

## 4. Key Events

### 4.1 Instruction Dispatch

| Aspect | Description |
|--------|-------------|
| **Trigger** | Renamed instructions arrive from Rename via `rename_to_iew` |
| **Pre-condition** | IEW skid buffer not full; IQ/LSQ have free entries |
| **Actions** | Route instruction to IQ and/or LSQ based on type; set insertion qualifier |
| **Post-condition** | Instruction allocated in IQ and/or LSQ; dependency tracking initialized |

### 4.2 Instruction Issue

| Aspect | Description |
|--------|-------------|
| **Trigger** | All source operands ready (register + memory dependencies resolved) |
| **Pre-condition** | FU available for the instruction's opClass; no serialization stall |
| **Actions** | Allocate FU via FUPool; read source operands from PhysRegFile; send to Execute |
| **Post-condition** | FU marked busy; completion counter started (non-pipelined); instruction removed from ready queue |

### 4.3 Instruction Completion (Writeback)

| Aspect | Description |
|--------|-------------|
| **Trigger** | FU completion counter expires (ALU) or load data returns from D-Cache |
| **Pre-condition** | Instruction has been issued and is executing |
| **Actions** | Write result to PhysRegFile; set Scoreboard ready bit; wake IQ dependents; update ROB; check for mispredict/violation |
| **Post-condition** | Destination register ready; dependent instructions woken; ROB entry updated |

### 4.4 Memory Dependence Resolution

| Aspect | Description |
|--------|-------------|
| **Trigger** | Store completes writeback; barrier resolves |
| **Pre-condition** | MemDepUnit has tracked dependent loads for this store/barrier |
| **Actions** | MemDepUnit decrements `memDeps` for each dependent; when `memDeps == 0`, pushes `mdu_wakeup_valid` to IQ |
| **Post-condition** | Dependent loads become ready for issue (if register operands also ready) |

### 4.5 FU Completion

| Aspect | Description |
|--------|-------------|
| **Trigger** | FU completion counter reaches zero (non-pipelined) or instruction finishes (pipelined) |
| **Pre-condition** | FU was allocated to an instruction |
| **Actions** | FUPool asserts `fu_complete_valid` with instruction seqNum; IQ processes completion event |
| **Post-condition** | FU freed (non-pipelined) or already freed (pipelined); instruction enters writeback |

### 4.6 Scoreboard Readiness Transition

| Aspect | Description |
|--------|-------------|
| **Trigger** | Writeback completes for a producing instruction |
| **Pre-condition** | Destination physical register was marked busy by Rename |
| **Actions** | `scoreboard->setReg(phys_reg)` — flip bit from 0 to 1; IQ shadow copy updated; IQ walks dependency graph to wake consumers |
| **Post-condition** | All dependent instructions now see this source as ready; eligible for issue if all other sources also ready |

### 4.7 Squash (Execution Perspective)

| Aspect | Description |
|--------|-------------|
| **Trigger** | Commit broadcasts `squash` + `squashedSeqNum` on backward bus |
| **Pre-condition** | IEW dispatch reads `fromCommit->commitInfo[tid].squash` |
| **Actions** | IQ invalidates all entries younger than squash point; LSQ squashes speculative loads (stores survive if committed); FUPool frees all in-flight FUs (full pipeline flush only); dispatch discards in-flight instructions; Scoreboard bits for squashed dest regs are restored by Rename during squash recovery |
| **Post-condition** | Pipeline drained of squashed instructions; ready to resume from new PC |

---

## 5. Relationship to Control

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
