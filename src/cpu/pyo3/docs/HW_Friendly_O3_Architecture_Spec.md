# Hardware-Friendly O3 CPU Architecture Specification

## Overview

This document proposes a hardware-friendly out-of-order (O3) CPU architecture
derived from the gem5 O3 model. The design preserves gem5 O3's major block
structure while converting all inter-block communication to explicit signal
interfaces (wire bundles). In gem5 O3, many inter-block interactions are SW-style
direct function calls (e.g., `scoreboard->setReg()`, `freeList->getReg()`). This
spec converts every such call into a request/response signal pair, making the
design directly synthesizable.

---

## 1. Top-Level Block Diagram

```
+------------------------------------------------------------------+
|                            O3 CPU                                 |
|                                                                   |
|  +------+   +-------+   +--------+   +--------+   +-----+   +--------+
|  | BAC  |-->| Fetch |-->| Decode |-->| Rename |-->| IEW |-->| Commit |
|  +------+   +-------+   +--------+   +--------+   +-----+   +--------+
|      ^          ^            ^            ^  |        ^          |
|      |          |            |            |  +-------+          |
|      +----------+------------+------------+       |             |
|                              |                (ROB insert       |
|                 Backward Control Bus           via rename_to_iew)|
+------------------------------------------------------------------+

 Internal Blocks (accessed by stages):
   FTQ         - Fetch Target Queue          (BAC)
   RenameMap   - Architectural → Physical register mapping  (Rename, Commit)
   FreeList    - Physical register allocator                (Rename, Commit)
   Scoreboard  - Physical register readiness tracker       (Rename, IEW)
   PhysRegFile - Physical register data storage            (IEW/Execute)
   ROB         - Reorder Buffer                            (Rename, IEW, Commit)
   IQ          - Instruction Queue / Scheduler             (IEW)
   IQ SB       - IQ Internal Scoreboard (shadow of main)   (IQ)
   LSQ         - Load/Store Queue                          (IEW, Commit)
   FUPool      - Functional Unit Pool                      (IQ)
   MemDepUnit  - Memory Dependence Predictor               (IQ, LSQ)
   BPredUnit   - Branch Predictor                          (BAC)
```

---

## 2. Major Blocks and Their Functions

### 2.1 BAC — Branch and Address Calculation
**Function:** Generates fetch targets (basic blocks) using the branch predictor.
In decoupled mode, inserts predicted fetch targets into the FTQ. In coupled mode,
directly updates the PC for each pre-decoded instruction. Processes squash
signals to redirect the frontend.

### 2.2 FTQ — Fetch Target Queue
**Function:** Per-thread queue holding predicted fetch targets (start PC, end PC,
predicted target, branch flags). Decouples branch prediction from instruction
fetch. Supports squash, lock, and invalidate operations.

### 2.3 Fetch
**Function:** Consumes FTQ entries (decoupled) or PCs (coupled). Accesses the
I-cache and ITLB to fetch instruction bytes. Pre-decodes instructions, creates
dynamic instruction entries, and assigns sequence numbers. Manages SMT fetch
policies.

### 2.4 Decode
**Function:** Receives fetched instructions, performs lightweight decode, detects
early control mispredictions. Handles serialization instructions and delay slots.
Forwards instructions to Rename.

### 2.5 Rename
**Function:** Renames architectural registers to physical registers. Allocates
physical destination registers from the FreeList, looks up source registers in
the RenameMap. Checks structural hazards (ROB/IQ/LQ/SQ capacities). Maintains
rename history for squash/commit recovery. Handles serializing instructions.

### 2.6 IEW — Issue / Execute / Writeback
**Function:**
- **Dispatch:** Receives renamed instructions and routes them as follows
  (see [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc#L991) for the full
  dispatch logic):
  - **Non-memory ops** → IQ (via `instQueue.insert()`).
  - **Loads** → LSQ (via `ldstQueue.insertLoad()`) + IQ (via `instQueue.insert()`).
  - **Stores** → LSQ (via `ldstQueue.insertStore()`) + IQ (via `instQueue.insert()`).
    Store conditionals are a special case: they go to the LSQ (via
    `ldstQueue.insertStore()`) like all stores, but are inserted into the
    IQ as non-speculative (via `instQueue.insertNonSpec()`) instead of
    the normal speculative path.
  - **Atomics** → LSQ as stores (via `ldstQueue.insertStore()`) + IQ
    non-speculative (via `instQueue.insertNonSpec()`).
  - **Barriers** (read/write) → IQ only (via `instQueue.insertBarrier()`).
  - **Non-speculative non-memory ops** → IQ non-speculative
    (via `instQueue.insertNonSpec()`).
  - **NOPs** → Bypass IQ insertion. `instQueue.recordProducer()` is called as a safety measure, but in practice gem5 NOPs have `numDestRegs() == 0`, so the `addToProducers()` loop ([inst_queue.cc:1509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1509)) never executes — the call is effectively a no-op. NOPs are marked issued/executed/can-commit immediately at dispatch, and since they bypass IQ insertion (`add_to_iq = false` at [iew.cc:1062](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1062)), they never go through the `writebackInsts()` path that calls `wakeDependents()` and `scoreboard->setReg()`.
  ROB entries are allocated by the Commit stage (see Section 3.3.12), which
  reads renamed instructions from the same `rename_to_iew` pipeline that feeds
  IEW — **not** from the `iew_to_commit` interface (which only carries
  completed/written-back instructions for marking ROB entries ready-to-commit).
  In gem5, the `renameQueue` TimeBuffer is shared: Rename writes, and both
  IEW (for dispatch) and Commit (for ROB insertion) read from it.
- **Issue:** IQ schedules ready instructions to FUs. Tracks register dependencies
  via Scoreboard/DependencyGraph.
- **Execute:** Instructions execute on FUs. Memory ops access D-cache via LSQ.
- **Writeback:** Results written to PhysRegFile, Scoreboard updated, dependent
  instructions woken in IQ. Detects branch mispredicts and initiates squashes.

### 2.7 Commit
**Function:** Commits instructions in program order from the ROB head. Handles
precise exceptions, traps, interrupts by squashing younger instructions. Updates
architectural RenameMap at commit (via `setEntry()`). Signals `doneSeqNum` to
the Rename stage, which reclaims old physical registers back to FreeList.
Initiates store writeback to memory. Triggers pipeline squashes.

### 2.8 ROB — Reorder Buffer
**Function:** Per-thread circular buffer holding all in-flight instructions in
program order. Tracks instruction status (issued, executed, ready-to-commit).
Handles squashing (removes younger instructions). Manages SMT partitioning.

### 2.9 IQ — Instruction Queue
**Function:** Holds dispatched instructions awaiting operand readiness. Maintains
a dependency graph tracking producer-consumer relationships between physical
registers. Maintains an internal scoreboard (`regScoreboard`) that shadows the
main Scoreboard to track register readiness within the IQ — this avoids querying
the main Scoreboard on the critical scheduling path. Schedules ready instructions
to FUs (age-ordered priority queues per op-class). Handles non-speculative
instructions, barriers, and memory replay.

### 2.10 LSQ — Load/Store Queue
**Function:** Load Queue tracks in-flight loads, detects store-to-load forwarding,
memory ordering violations. Store Queue buffers stores until commit, then writes
to D-cache. Handles address translation (DTLB), D-cache access, AMOs, barriers.

### 2.11 FUPool — Functional Unit Pool
**Function:** Manages functional units with different op-class capabilities.
Allocates FUs at issue time, tracks busy/pipelined status, frees FUs after latency.

### 2.12 Scoreboard
**Function:** Tracks readiness of each physical register. Set on writeback
(`setReg`), cleared during rename (`unsetReg`) when a physical destination
register is allocated for a writing instruction. Also set during rename squash
recovery (`setReg`) for all squashed registers — although renameable registers
are unreachable until recycled (so the set is redundant for them), the code
unconditionally calls `setReg` for every squashed register.
`setReg()` internally short-circuits for `isAlwaysReady()` registers
([scoreboard.hh:114-119](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L114-L119)),
so the squash recovery `setReg` call has **no effect** on serializing
fixed-mapping registers (the default for `MiscRegClass` — e.g., most control
registers on x86/RISC-V). The call only meaningfully affects **non-serializing
fixed-mapping registers** (e.g., ARM read-only ID registers like `ID_PFR0_EL1`,
where `isAlwaysReady()` returns `false` despite belonging to `MiscRegClass`;
see [ARM serializing() override](file:///home/cp/gem5/src/arch/arm/regs/misc_info.hh#L595-L599)
and ID register `.serializing(false)` declarations at
[misc.cc:5573+](file:///home/cp/gem5/src/arch/arm/regs/misc.cc#L5573)).
Note that ARM condition flags like NZCV are **not** an example of this — NZCV
retains the default `serializing(true)` set by the `MiscRegLUTEntryInitializer`
([misc_info.hh:574](file:///home/cp/gem5/src/arch/arm/regs/misc_info.hh#L574)),
so `isAlwaysReady()` returns `true` for NZCV and the squash recovery `setReg`
call has no effect on it.
For renameable registers, the `setReg` call is technically redundant since the
physical register is unreachable until recycled (it will be marked busy on next
allocation anyway).

> **Note:** The gem5 code's own comment at
> [rename.cc:974-975](file:///home/cp/gem5/src/cpu/o3/rename.cc#L974-L975)
> ("This is instead required for fixed mapping registers") is misleading — it
> conflates "fixed mapping" (non-renameable) with "non-serializing" (not
> always-ready). Only non-serializing fixed-mapping registers actually benefit
> from the `setReg` call.

Queried at rename (source readiness check) to determine if source operands
are already available. Note: the IQ maintains its own internal scoreboard
(see Section 3.3.6) for dependency tracking within the IQ; it does not
directly query the main Scoreboard.

### 2.13 RenameMap
**Function:** Maps architectural registers → physical registers. Per-thread
mapping. Supports `rename()` (allocate new physical reg and return old→new pair),
`lookup()` (find current mapping), and `setEntry()` (update mapping on commit
or squash recovery).

### 2.14 FreeList
**Function:** Queue of free physical registers per register class. `getReg()`
allocates, `addReg()` reclaims. Used by Rename (allocate) and Commit (reclaim).

### 2.15 PhysRegFile
**Function:** Stores actual data values for all physical registers. Organized
by register class (int, float, vector, vector-element, predicate, matrix, CC,
misc). The `MiscRegClass` (miscellaneous/control registers) is a special
non-renameable class — it has `PhysRegId` entries and a flat index range in
the scoreboard but no data storage `RegFile` in the `PhysRegFile` (misc
registers use a fixed architectural-to-physical mapping). Provides read and
write ports for execution units.

### 2.16 MemDepUnit — Memory Dependence Unit
**Function:** Predicts memory dependencies between loads and stores (Store Set
predictor). Tracks which memory instructions are safe to issue based on predicted
dependencies.

### 2.17 BPredUnit — Branch Predictor
**Function:** Predicts branch direction and target address. Updates prediction
history on resolution. Used by BAC stage.

---

## 3. Interface Signal Bundles

Each interface is a named bundle of wires. Signals flow in one direction.
Bidirectional communication uses separate request/response bundles.

### 3.1 Forward Pipeline Interfaces (Instruction Flow)

These replace gem5's TimeBuffer<FetchStruct>, TimeBuffer<DecodeStruct>, etc.

#### 3.1.1 BAC → FTQ: `bac_to_ftq`
| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entry_valid` | 1 | FTQ entry is valid this cycle |
| `ftq_start_pc` | AddrWidth | Start PC of the basic block |
| `ftq_end_pc` | AddrWidth | End PC of the basic block |
| `ftq_pred_target` | AddrWidth | Predicted target PC |
| `ftq_is_branch` | 1 | Basic block ends with a branch |
| `ftq_branch_taken` | 1 | Branch predicted taken |
| `ftq_bpred_hist` | HistWidth | Branch prediction history |

> **HW Design Note:** In gem5, `FetchTarget::bpuHistory` is a
> `BPredUnit::PredictorHistory*` — a pointer to a struct
> ([bpred_unit.hh:272-363](file:///home/cp/gem5/src/cpu/pred/bpred_unit.hh#L272-L363))
> containing branch predictor metadata. Key prediction-related fields include
> direction predictions (`predTaken`, `condPred`), BTB hit info (`btbHit`,
> `targetProvider`), actual resolution outcomes (`actuallyTaken`,
> `mispredict`), the predicted target (`std::unique_ptr<PCStateBase> target`),
> and opaque pointers to sub-predictor state (`bpHistory`, `indirectHistory`,
> `rasHistory`). Additional fields include instruction identity (`seqNum`,
> `tid`, `pc`, `inst`), branch classification (`type`, `call`, `uncond`), and
> a `resteered` flag indicating whether the branch was redirected by a
> different predictor. It is a plain struct with **no** linked-list pointers
> (`next`/`prev`); the BPU manages `PredictorHistory` objects in its own
> internal container. It is **not** a simple fixed-width history register.
> The `HistWidth` signal above is a simplification. A hardware implementation
> must decide how to encode this state: options include (1) reconstructing
> from the BPU's internal speculative history per FT entry, (2) encoding as a
> variable-length structure in the FTQ, or (3) keeping the history in the BPU
> itself with the FTQ entry carrying only an anchor/index pointer.

#### 3.1.2 FTQ → Fetch: `ftq_to_fetch`
| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entries[MaxWidth]` | Struct | Array of FTQ entries (start_pc, end_pc, pred_target, is_branch, taken, hist) |
| `ftq_entry_count` | log2(MaxWidth+1) | Number of valid entries this cycle |
| `ftq_empty` | 1 | FTQ is empty (stall fetch) |

#### 3.1.3 Fetch → Decode: `fetch_to_decode`
*(Replaces gem5 TimeBuffer<FetchStruct>)*

> **HW Deviation Note:** The gem5 `FetchStruct` uses only a `size` field (an
> `int`) to indicate how many instructions are valid. This spec adds
> per-instruction valid signals (`fd_valid[MaxWidth]`) which are more natural
> for hardware interfaces.

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `fd_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data (seqNum, PC, staticInst, etc.) |
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions |
| `fd_fetch_fault` | FaultWidth | Fault encountered during fetch |
| `fd_fault_seqnum` | SeqNumWidth | Sequence number of faulting instruction |
| `fd_clear_fault` | 1 | Clear previous fault |

#### 3.1.4 Decode → Rename: `decode_to_rename`
*(Replaces gem5 TimeBuffer<DecodeStruct>. Per-instruction valid signals are a HW deviation — gem5 uses only `size`.)*

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `dr_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data |
| `dr_size` | log2(MaxWidth+1) | Number of valid instructions |

#### 3.1.5 Rename → IEW: `rename_to_iew`
*(Replaces gem5 TimeBuffer<RenameStruct>. Per-instruction valid signals are a HW deviation — gem5 uses only `size`.)*

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `ri_insts[MaxWidth]` | DynInstWidth | Renamed instructions (with physical regs resolved) |
| `ri_size` | log2(MaxWidth+1) | Number of valid instructions |

**Note:** In gem5, this interface is consumed by **both** IEW (for dispatch to IQ/LSQ)
and Commit (for ROB insertion — see Section 3.3.12). The `renameQueue` TimeBuffer is
written by Rename and read by both IEW and Commit via separate wires. For the
hardware-friendly design, we model this as two separate interfaces:
`rename_to_iew` (dispatch path) and `rename_to_commit` (ROB insertion path, below).

#### 3.1.6 Rename → Commit: `rename_to_commit`
*(For ROB entry allocation. In gem5, this is the same `TimeBuffer<RenameStruct>`
read by Commit via a separate wire from the one IEW reads. Per-instruction
valid signals are a HW deviation — gem5 uses only `size`.)*

| Signal | Width | Description |
|--------|-------|-------------|
| `rc_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `rc_insts[MaxWidth]` | DynInstWidth | Renamed instructions (for ROB insertion) |
| `rc_size` | log2(MaxWidth+1) | Number of valid instructions |

#### 3.1.7 IEW → Commit: `iew_to_commit`
*(Replaces gem5 TimeBuffer<IEWStruct>)*

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals (writeback complete) |
| `ic_insts[MaxWidth]` | DynInstWidth | Completed instructions |
| `ic_size` | log2(MaxWidth+1) | Number of completed instructions |
| `ic_mispredict_valid[MaxThreads]` | MaxThreads | Branch mispredict or memory violation squashes the pipeline (gem5: `squash`). This is the valid flag for any IEW-initiated squash. |

> **HW Deviation Note:** In gem5's `IEWStruct`, the squash mechanism uses two
> separate fields: `squash[MaxThreads]` is the valid flag (set to `true` on both
> branch mispredicts at
> [iew.cc:481](file:///home/cp/gem5/src/cpu/o3/iew.cc#L481) and memory
> violations at
> [iew.cc:509](file:///home/cp/gem5/src/cpu/o3/iew.cc#L509)), while
> `mispredictInst[MaxThreads]` is a non-null `DynInstPtr` that serves as the
> branch-vs-violation discriminator — non-null means branch mispredict
> ([iew.cc:488](file:///home/cp/gem5/src/cpu/o3/iew.cc#L488)), null means
> memory violation
> ([iew.cc:513](file:///home/cp/gem5/src/cpu/o3/iew.cc#L513)). Note that
> `IEWStruct.branchMispredict[MaxThreads]`
> ([comm.hh:100](file:///home/cp/gem5/src/cpu/o3/comm.hh#L100)) and
> `IEWStruct.mispredPC[MaxThreads]`
> ([comm.hh:95](file:///home/cp/gem5/src/cpu/o3/comm.hh#L95)) are declared but
> are **dead code** — they are only ever cleared to `false`/`0` during thread
> cleanup and never set to meaningful values. This spec omits these dead fields
> and maps the squash valid flag to `squash`, using `mispredictInst != null`
> as the mispredict indicator.
| `ic_mispredict_inst[MaxThreads]` | DynInstWidth | Instruction that mispredicted (non-null = branch mispredict; null = memory violation). Gem5: `mispredictInst` |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Corrected PC state after mispredict (gem5: `pc`). **Note:** in gem5 this is `std::unique_ptr<PCStateBase>` — a polymorphic type with variable width. Hardware implementations must choose a fixed-width encoding (e.g., a flattened struct with opcode + fixed-size PC array). |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash all younger than this seqNum (gem5: `squashedSeqNum`) |
| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag (gem5: `squash`) |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Include the squash-causing instruction in squash (gem5: `includeSquashInst`) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (gem5: `branchTaken`) |

### 3.2 Backward Control Bus Interface

A single global backward bus carries control signals from later stages to earlier
stages. This replaces gem5's `TimeBuffer<TimeStruct>`.

Note: In gem5 `TimeStruct`, `RenameComm` is an empty struct. The Rename block/unblock
signals are direct members of `TimeStruct` (not nested), and squash/free-entries are
broadcast from `CommitComm` / `IewComm`. Below we organize signals by consumer stage
with annotations showing their gem5 origin.

> **HW Design Note:** There is a design asymmetry in gem5's `TimeStruct`
> block signal nesting:
> - **Fetch:** block/squash signals are nested inside `FetchComm`
>   ([comm.hh:115-121](file:///home/cp/gem5/src/cpu/o3/comm.hh#L115-L121)):
>   `fetchInfo[tid].block`, `fetchInfo[tid].squash`
> - **Decode/Rename/IEW:** `decodeBlock[]`, `renameBlock[]`, `iewBlock[]` are
>   flat `TimeStruct` members
>   ([comm.hh:233-238](file:///home/cp/gem5/src/cpu/o3/comm.hh#L233-L238)).
> A hardware implementation should normalize this to a consistent convention.

#### 3.2.1 `backward_control`

**Fetch section** (consumed by BAC/Fetch, sourced from `FetchComm.block/squash/nextPC`
and various `CommitComm` fields):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_fetch_block[MaxThreads]` | MaxThreads | Block fetch for this thread (**unused in gem5**: field declared but never written or read) | `FetchComm.block` |
| `bc_fetch_squash[MaxThreads]` | MaxThreads | Squash and redirect frontend | `FetchComm.squash` |
| `bc_fetch_next_pc[MaxThreads]` | AddrWidth | New PC after squash/redirect (from BAC redirect) | `FetchComm.nextPC` |
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Corrected next PC after mispredict/squash. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW. | `CommitComm.pc` (*F) |
| `bc_mispredict_inst[MaxThreads]` | DynInstWidth | Instruction that mispredicted | `CommitComm.mispredictInst` (*F) |
| `bc_squash_inst[MaxThreads]` | DynInstWidth | Instruction causing non-mispredict squash | `CommitComm.squashInst` (*F) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Latest retired/squashed seqNum | `CommitComm.doneSeqNum` (*F, R, I) |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Branch actually taken | `CommitComm.branchTaken` (*F) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Interrupt is pending | `CommitComm.interruptPending` (*F) |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Clear pending interrupt | `CommitComm.clearInterrupt` (*F) |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Trap is pending | `CommitComm.trapPending` (*F) |
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode-detected squash (redirects Fetch) | `DecodeComm.squash` |
| `bc_decode_mispredict_inst_to_fetch[MaxThreads]` | DynInstWidth | Decode-detected mispredicting instruction | `DecodeComm.mispredictInst` |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | DynInstWidth | Decode squash-causing instruction (used by BPU recovery in `squashFromDecode`) | `DecodeComm.squashInst` |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | SeqNum of decode-squashed instruction (used by BAC to squash BP state) | `DecodeComm.doneSeqNum` |
| `bc_decode_next_pc_to_fetch[MaxThreads]` | PCStateWidth | Corrected PC from decode mispredict. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW. | `DecodeComm.nextPC` |

> **Note on `doneSeqNum` consumers:** The gem5 code's own annotation at
> [comm.hh:202](file:///home/cp/gem5/src/cpu/o3/comm.hh#L202) says
> `// *F, I` (omitting Rename), but Rename **does** consume `doneSeqNum`:
> at [rename.cc:462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L462) for
`removeFromHistory()` → `freeList->addReg()` register reclamation, and at
> [rename.cc:1363](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1363) for
> squash sequencing. The `(*F, R, I)` annotation above is therefore more
> accurate than the code's own annotation.

**Decode section** (consumed by Decode, sourced from `DecodeComm` and `CommitComm`):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_decode_block[MaxThreads]` | MaxThreads | Block decode | `TimeStruct.decodeBlock` |
| `bc_decode_unblock[MaxThreads]` | MaxThreads | Unblock decode | `TimeStruct.decodeUnblock` |
| `bc_decode_squash[MaxThreads]` | MaxThreads | Squash signal for decode | `CommitComm.squash` (*D) |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | PC for mispredict redirect. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW. | `DecodeComm.nextPC` |
| `bc_decode_mispred_pc[MaxThreads]` | AddrWidth | Mispredicted PC | `DecodeComm.mispredPC` |
| `bc_decode_branch_addr[MaxThreads]` | AddrWidth | Branch address (**unused in gem5**: field declared but never written or read) | `DecodeComm.branchAddr` |
| `bc_decode_control_mispredict[MaxThreads]` | MaxThreads | Control mispredict detected | `DecodeComm.controlMispredict` |
| `bc_decode_branch_mispredict[MaxThreads]` | MaxThreads | Branch mispredict flag | `DecodeComm.branchMispredict` |
| `bc_decode_branch_taken[MaxThreads]` | MaxThreads | Branch taken flag | `DecodeComm.branchTaken` |
| `bc_decode_branch_count[MaxThreads]` | log2(MaxWidth+1) | Number of branches in this cycle | `DecodeComm.branchCount` |
| `bc_decode_rob_squashing[MaxThreads]` | MaxThreads | ROB is in squash mode | `CommitComm.robSquashing` (*D) |

**Rename section** (consumed by Rename, sourced from `TimeStruct` direct members
and `IewComm`/`CommitComm`):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Block rename | `TimeStruct.renameBlock` (direct member) |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Unblock rename | `TimeStruct.renameUnblock` (direct member) |
| `bc_rename_squash[MaxThreads]` | MaxThreads | Squash signal for rename | `CommitComm.squash` (*R) |
| `bc_rename_done_seqnum[MaxThreads]` | SeqNumWidth | Latest committed/squashed seqNum (used by Rename for `removeFromHistory()` → `freeList->addReg()` register reclamation, and for squash sequencing) | `CommitComm.doneSeqNum` (*R) |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | ROB is in squash mode | `CommitComm.robSquashing` (*R) |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | Available IQ entries | `IewComm.freeIQEntries` (*R) |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | Number dispatched this cycle | `IewComm.dispatched` (*R) |
| `bc_used_iq[MaxThreads]` | MaxThreads | IQ was used this cycle (re-read free entries) | `IewComm.usedIQ` (*R) |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | Available LQ entries | `IewComm.freeLQEntries` (*R) |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | Available SQ entries | `IewComm.freeSQEntries` (*R) |
| `bc_used_lsq[MaxThreads]` | MaxThreads | LSQ was used this cycle (re-read free entries) | `IewComm.usedLSQ` (*R) |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | Entries dispatched to LQ this cycle | `IewComm.dispatchedToLQ` (*R) |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | Entries dispatched to SQ this cycle | `IewComm.dispatchedToSQ` (*R) |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Available ROB entries | `CommitComm.freeROBEntries` (*R) |
| `bc_rob_empty[MaxThreads]` | MaxThreads | ROB is empty | `CommitComm.emptyROB` (*R) |
| `bc_used_rob[MaxThreads]` | MaxThreads | ROB entries consumed this cycle | `CommitComm.usedROB` (*R) |

**IEW section** (consumed by IEW/IQ/LSQ, sourced from `CommitComm` and `IewComm` for
Fetch-bound counters):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | Block IEW dispatch | `TimeStruct.iewBlock` (direct member) |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | Unblock IEW dispatch | `TimeStruct.iewUnblock` (direct member) |
| `bc_iew_squash[MaxThreads]` | MaxThreads | Squash signal for IEW | `CommitComm.squash` (*I) |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | ROB is in squash mode | `CommitComm.robSquashing` (*I) |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Non-speculative instruction seqNum | `CommitComm.nonSpecSeqNum` (*I) |
| `bc_strictly_ordered_load[MaxThreads]` | DynInstWidth | Strictly ordered load to replay | `CommitComm.strictlyOrderedLoad` (*I) |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Strictly ordered flag | `CommitComm.strictlyOrdered` (*I) |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | IQ occupancy count (for Fetch/SMT policy) | `IewComm.iqCount` (→Fetch) |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | LSQ occupancy count (for Fetch/SMT policy) | `IewComm.ldstqCount` (→Fetch) |

### 3.3 Block → Stage Internal Interfaces

These replace gem5's direct function calls (e.g., `renameMap->rename()`,
`scoreboard->setReg()`, `freeList->getReg()`, `rob->insertInst()`, etc.).
Each subsection below documents the hardware signal interface and includes a
"gem5 Function Call Mapping" sub-subsection that maps the signals back to the
corresponding gem5 C++ function calls, with source file references.

#### 3.3.1 Rename ↔ RenameMap Interface

##### Rename → RenameMap (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_req_valid` | 1 | Request a rename operation |
| `rmap_rename_arch_reg` | RegIdWidth | Architectural register to rename |
| `rmap_lookup_req_valid` | 1 | Request a lookup |
| `rmap_lookup_arch_reg` | RegIdWidth | Architectural register to look up |
| `rmap_set_req_valid` | 1 | Request to set a mapping |
| `rmap_set_arch_reg` | RegIdWidth | Architectural register |
| `rmap_set_phys_reg` | PhysRegIdWidth | Physical register to map to |

##### RenameMap → Rename (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_resp_valid` | 1 | Rename result valid |
| `rmap_rename_new_phys_reg` | PhysRegIdWidth | New physical register |
| `rmap_rename_prev_phys_reg` | PhysRegIdWidth | Previous physical register |
| `rmap_lookup_resp_valid` | 1 | Lookup result valid |
| `rmap_lookup_phys_reg` | PhysRegIdWidth | Current physical register mapping |
| `rmap_set_resp_done` | 1 | Set mapping acknowledged |

###### gem5 Function Call Mapping

**`renameMap->rename(arch_reg)` → returns `{newPhys, prevPhys}`**

Source: [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc), [rename_map.hh:L114](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L114)

> **Note on misc register handling:** In gem5, `UnifiedRenameMap::rename()` handles
> non-renameable registers (misc registers) inline rather than delegating to
> `SimpleRenameMap::rename()`. For misc registers, it returns `RenameInfo(phys_reg, phys_reg)`
> — the same physical register for both new and previous mappings — without allocating
> from the free list. Hardware implementations may either: (1) handle misc registers
> through the normal rename path (if they have dedicated physical registers), or
> (2) bypass rename entirely for misc registers and handle them directly in the
> commit stage. See [rename_map.hh:208-218](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L208-L218).

**`renameMap->lookup(arch_reg)` → returns `phys_reg`**

Source: [rename_map.hh:L122](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L122)

**`renameMap->setEntry(arch_reg, phys_reg)`**

Source: [rename_map.hh:L135](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L135). Used by both Rename (squash recovery) and Commit (commit update).

---

#### 3.3.2 Rename ↔ FreeList Interface

##### Rename → FreeList (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_req_valid` | 1 | Request physical register allocation |
| `fl_alloc_reg_class` | RegClassWidth | Register class to allocate from |
| `fl_free_req_valid` | 1 | Return a register to free list |
| `fl_free_phys_reg` | PhysRegIdWidth | Physical register to free |

##### FreeList → Rename (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_resp_valid` | 1 | Allocation result valid |
| `fl_alloc_phys_reg` | PhysRegIdWidth | Allocated physical register |
| `fl_alloc_empty` | 1 | Free list empty (allocation failed) |

###### gem5 Function Call Mapping

**`freeList->getReg(reg_class)` → returns `phys_reg`**

Source: [free_list.hh:L162](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L162)

> **Note on call signature:** The hardware interface uses
> `UnifiedFreeList::getReg(RegClassType)` which takes an explicit register class
> parameter. In gem5's software implementation, `SimpleRenameMap::rename()`
> calls `freeList->getReg()` **without** a parameter — it goes through
> `SimpleFreeList::getReg()` (per-register-class free list, see
> [free_list.hh:L95](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L95)),
> which already knows its class. The hardware-friendly interface uses the
> unified form with explicit class selection, which is more natural for
> hardware.

**`freeList->addReg(phys_reg)`**

Source: [free_list.hh:L83](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L83). Used by Commit to reclaim registers.

---

#### 3.3.3 Rename ↔ Scoreboard Interface

##### Rename → Scoreboard (set busy)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_unset_req_valid` | 1 | Mark register as busy (not ready) |
| `sb_unset_phys_reg` | PhysRegIdWidth | Physical register to unset |

###### gem5 Function Call Mapping

**`scoreboard->unsetReg(phys_reg)`**

Source: [scoreboard.hh:L132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132). Called at Rename to mark a destination register as busy.

**`scoreboard->setReg(phys_reg)`**

Source: [scoreboard.hh:L112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112). Called at Writeback to mark a register as ready.

**`scoreboard->getReg(phys_reg)` → returns `bool`**

Source: [scoreboard.hh:L95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95). Called by Rename (source readiness check) and IQ (operand readiness check).

---

#### 3.3.4 Rename ↔ ROB Interface (Structural Hazard Check + Insertion)

> **Note on ROB insertion — intentional hardware deviation:** In gem5, `rob->insertInst()` is called by the **Commit** stage inside `Commit::getInsts()` ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)), not by Rename. The flow is: Rename → (RenameStruct buffer) → Commit reads `fromRename` → Commit calls `rob->insertInst()`. Rename only queries the ROB for free entries via `rob->numFreeEntries(tid)`. This spec deviates by having Rename directly insert into the ROB, which eliminates the latency of waiting for Commit to forward instructions back to the ROB. This is a reasonable hardware optimization: the ROB entry can be allocated as soon as the instruction is renamed, reducing the window where structural hazards are not yet visible. The free-entry query signals (`rob_free_entries_req`, `rob_free_entries`, `rob_is_full`, `rob_is_empty`) remain accurate for both gem5 and this spec.

##### Rename → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid` | 1 | Request to insert instruction (HW deviation: in gem5, Commit inserts, not Rename) |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst` | DynInstWidth | Instruction to insert (see Section 3.4.16 for sub-field breakdown) |
| `rob_free_entries_req` | 1 | Query free ROB entries (combinational read) |

##### ROB → Rename (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack` | 1 | Insertion acknowledged |
| `rob_free_entries` | log2(ROBSize+1) | Number of free ROB entries |
| `rob_is_full` | 1 | ROB is full (per thread or total) |
| `rob_is_empty` | 1 | ROB is empty |

> **Note on ROB insert fields for squash recovery:** Since this spec deviates from
> gem5 by having Rename insert into the ROB directly (rather than Commit), each
> ROB entry must carry sufficient state for squash recovery. In gem5, squash
> recovery uses the Rename history buffer (`historyBuffer`) which stores
> `archReg`, `newPhysReg`, and `prevPhysReg` per rename operation. With direct
> ROB insertion, the ROB entry itself must store the previous physical register
> mapping so that squash can restore the rename map by walking the ROB. See
> Section 3.4.16 for the required fields.

###### gem5 Function Call Mapping

**`rob->insertInst(inst)`**

Source: [rob.hh:L117](file:///home/cp/gem5/src/cpu/o3/rob.hh#L117)

**`rob->numFreeEntries(tid)` → returns `unsigned`**

Source: [rob.hh:L175](file:///home/cp/gem5/src/cpu/o3/rob.hh#L175)

---

#### 3.3.5 IEW/Dispatch → IQ Interface

> **Note on wakeup-select timing:** In hardware, the IQ's wakeup (CAM match of
> producer dest regs against consumer src regs) and select (age-ordered priority
> arbiter per op-class) typically run in the same cycle as a single combined
> operation. The `iq_wakeup_valid` signal (writeback wakeup) triggers CAM
> matches that set ready bits; the `iq_issue_valid` signals are the output of
> the select arbiter running on the updated ready bits. If the wakeup→select
> path cannot close timing in a single cycle, a hardware implementation may
> pipeline it across two cycles (wakeup in cycle N, select in cycle N+1), at the
> cost of one cycle of additional issue latency for wake-and-issue sequences.

##### IEW → IQ (insert / commit / wake)
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid` | 1 | Insert instruction into IQ |
| `iq_insert_inst` | DynInstWidth | Instruction to insert |
| `iq_insert_non_spec` | 1 | Insert as non-speculative |
| `iq_insert_barrier` | 1 | Insert memory/write barrier |
| `iq_wakeup_valid` | 1 | Wake up dependents |
| `iq_wakeup_inst` | DynInstWidth | Completed (producer) instruction |
| `iq_commit_seqnum` | SeqNumWidth | Commit all instructions up to this seqNum (general commit notification; maps to gem5 `IQ::commit(seqNum, tid)`) |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit for |
| `iq_non_spec_seqnum` | SeqNumWidth | Non-speculative instruction scheduling trigger (maps to gem5 `CommitComm.nonSpecSeqNum`; when set, the IQ may schedule the instruction at this seqNum that was previously held as non-speculative) |
| `iq_non_spec_thread` | ThreadIdWidth | Thread for non-speculative scheduling |

##### IQ → IEW (response / issue / status)
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_ack` | 1 | Insertion acknowledged |
| `iq_insert_full` | 1 | IQ is full (insertion rejected) |
| `iq_issue_valid[MaxWidth]` | MaxWidth | Instructions issued this cycle |
| `iq_issue_insts[MaxWidth]` | DynInstWidth | Issued instructions |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions |
| `iq_wake_count` | log2(MaxWidth+1) | Number of dependents woken |
| `iq_free_entries` | log2(IQSize+1) | Available IQ entries |
| `iq_has_ready` | 1 | Has at least one ready instruction |
| `iq_deferred_mem_valid` | 1 | Deferred memory instruction ready |
| `iq_deferred_mem_inst` | DynInstWidth | Deferred mem instruction |
| `iq_blocked_mem_valid` | 1 | Blocked memory instruction ready |
| `iq_blocked_mem_inst` | DynInstWidth | Blocked mem instruction |

###### gem5 Function Call Mapping

**`instQueue->insert(inst)`**

Source: [inst_queue.hh:L277](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L277)

**`instQueue->insertNonSpec(inst)`**

Source: [inst_queue.hh:L280](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L280)

> **Note on interface design:** In gem5, `insertNonSpec()` is a separate method from `insert()`. For hardware efficiency, this spec uses a single insert interface with an `iq_insert_non_spec` qualifier bit rather than separate valid signals. This reduces wire count while maintaining the same semantics.

**`instQueue->wakeDependents(inst)` → returns `count`**

Source: [inst_queue.hh:L332](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L332)

**`instQueue->scheduleReadyInsts()`**

Source: [inst_queue.hh:L320](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L320)

**`instQueue->commit(seqNum, tid)`**

Source: [inst_queue.hh:L329](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L329)

**`instQueue->scheduleNonSpec(seqNum, tid)`**

Source: Triggered by `CommitComm.nonSpecSeqNum` in gem5.

---

#### 3.3.6 IQ ↔ Scoreboard Interface (Dispatch-Time Initialization)

> **Note on timing:** This interface initializes source operand readiness for each instruction as it is dispatched into the IQ. This is an **intentional deviation from gem5** for hardware efficiency.
>
> **What gem5 actually does:** In gem5, the IQ has its own internal `regScoreboard`
> ([inst_queue.hh:533](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)) — a shadow copy
> that mirrors the main Scoreboard. At insert time, the IQ performs a **two-level
> check** ([inst_queue.cc:1466-1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1466-L1475)):
> 1. First checks the instruction's own `_readySrcIdx` bits (set by Rename
>    querying the main Scoreboard at [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113))
> 2. Then checks its internal `regScoreboard` for registers that became ready
>    while the instruction was in flight between stages
>
> **Hardware simplification:** This spec moves initialization to dispatch time
> (IQ queries Scoreboard directly in a single operation), which matches the natural
> hardware boundary where the IQ first sees the instruction. A hardware implementation
> may either (1) query the central Scoreboard at dispatch time, or (2) receive the
> initial ready bits from Rename along with the renamed instruction. The latter avoids
> a separate Scoreboard read port for the IQ. See Section 8.4 for further discussion.
>
> **Note on Scoreboard query consumers:** The Scoreboard is queried by **two
> distinct consumers** with different timing requirements:
> 1. **Rename** queries source register readiness at rename time to populate
>    `_readySrcIdx` in the DynInst bundle ([rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113)).
>    This is a same-cycle read that must complete before the instruction leaves
>    the Rename stage.
> 2. **IQ** queries source register readiness at dispatch time (this section).
>    This read initializes the instruction's ready state in the IQ dependency
>    graph and can be on a separate read port from the Rename query.
>
> A hardware implementation may share a single Scoreboard read port between
> Rename and IQ if the accesses are non-overlapping in time, or provide separate
> read ports for each consumer to avoid port contention.

##### IQ → Scoreboard (query at dispatch)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_valid` | 1 | Query register readiness (one-time at dispatch) |
| `sb_query_phys_reg` | PhysRegIdWidth | Physical register to check |

##### Scoreboard → IQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_ready` | 1 | Register is ready (available for reading) |

---

#### 3.3.7 IQ → FUPool Interface

##### IQ → FUPool (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `fu_alloc_req_valid` | 1 | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | Operation class needed |
| `fu_free_req_valid` | 1 | Free a functional unit |
| `fu_free_fu_idx` | FUIdxWidth | FU index to free |
| `fu_free_next_cycle` | 1 | Free starting next cycle (pipelined) |

##### FUPool → IQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `fu_alloc_resp_valid` | 1 | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | Allocated FU index |
| `fu_alloc_no_need` | 1 | Instruction does not need an FU (gem5: `NoNeedFU = -3` at [fu_pool.hh:150](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L150); e.g., NOPs) |
| `fu_alloc_no_capable` | 1 | No FU in the pool provides this capability (gem5: `NoCapableFU = -2` at [fu_pool.hh:155](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L155)) |
| `fu_alloc_busy` | 1 | FU exists but all are busy (gem5: `NoFreeFU = -1` at [fu_pool.hh:160](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L160)) |
| `fu_op_latency` | LatencyWidth | Operation latency for allocated FU |
| `fu_op_pipelined` | 1 | FU is pipelined (can accept new ops every cycle) |
| `fu_complete_valid` | 1 | FU operation completed (latency elapsed) |
| `fu_complete_fu_idx` | FUIdxWidth | Index of completed FU |
| `fu_complete_inst_seqnum` | SeqNumWidth | Sequence number of completed instruction |

> **Note on `fu_op_pipelined`:** In gem5, `FUPool::isPipelined(OpClass)` indicates whether a functional unit can accept a new operation every cycle (pipelined) or must wait for the current operation to complete before accepting another. This affects the `fu_free_next_cycle` semantics — for non-pipelined FUs, the FU cannot be freed until the operation completes, while for pipelined FUs, it can accept new operations every cycle. Hardware implementations must track this per-FU state to correctly model occupancy.

> **Note on FU completion timing:** In gem5, `FUCompletion` ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)) is an `Event` scheduled at `curTick() + opLatency` cycles. When it fires, it calls `processFUCompletion()` which puts the instruction into the `instsToExecute` list. In hardware, this maps to a **completion counter per FU** that decrements each cycle. The `fu_complete_valid`/`fu_complete_fu_idx` signals above represent this completion event. When an FU completes, the IQ places the instruction into the issue-to-execute queue for the Execute stage. For pipelined FUs, a new operation can be issued in the same cycle that the previous one completes; for non-pipelined FUs, the FU must be freed first via `fu_free_req_valid`.
>
> **Note on `FUCompletion::freeFU` flag:** In gem5, the `FUCompletion` event carries a `freeFU` flag ([inst_queue.hh:203](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L203)) that controls whether the FU is freed when the completion event fires. For **non-pipelined FUs**, `freeFU = true` — the FU is freed on completion since it cannot accept new operations until the current one finishes. For **pipelined FUs**, `freeFU = false` — the FU was already freed via `freeUnitNextCycle()` at issue time, since pipelined FUs can accept a new operation every cycle regardless of when the current operation completes. A hardware implementation must track this distinction: non-pipelined FU completion triggers both `fu_complete_valid` and an implicit FU free, while pipelined FU completion only triggers `fu_complete_valid` (the FU was already freed).

###### gem5 Function Call Mapping

**`fuPool->getUnit(opClass)` → returns `fu_idx`**

Source: [fu_pool.hh](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh)

**`fuPool->freeUnitNextCycle(fu_idx)`**

Source: [fu_pool.hh](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh)

---

#### 3.3.8 IEW/Dispatch → LSQ Interface

> **Note on unified execute interface:** This spec consolidates gem5's separate
> `executeLoad()` and `executeStore()` methods into a single `lsq_execute_req`
> with an `lsq_execute_is_load` qualifier bit. While the request interface is
> unified, the LSQ internally bifurcates into very different code paths: loads
> perform store-to-load forwarding checks before D-cache access, while stores
> compute their address and wait for commit before D-cache writeback. The
> `lsq_execute_is_load` bit selects between these internal paths.
>
> **Note on store-to-load forwarding:** In gem5, the LSQ performs
> store-to-load forwarding by scanning the SQ for address matches before
> accessing the D-cache ([lsq_unit.cc:1408-1590](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1408-L1590)).
> Three outcomes are possible: (1) **full forwarding** — a prior store
> completely covers the load's address range, data is forwarded immediately;
> (2) **partial forwarding** — a prior store partially overlaps, the load must
> stall and re-issue after the store completes; (3) **no forwarding** — the
> D-cache is accessed. The `lsq_forwarding_valid`/`lsq_forwarding_data` signals
> in this interface represent outcome (1). The forwarding comparator (address
> match + size/offset check) is a critical timing path in hardware and typically
> uses a content-addressable structure in the SQ.

##### IEW → LSQ (insert / execute / commit)
| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` | 1 | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Load instruction |
| `lsq_insert_store_valid` | 1 | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Store instruction |
| `lsq_execute_req_valid` | 1 | Request load/store execution |
| `lsq_execute_inst` | DynInstWidth | Instruction to execute |
| `lsq_commit_load_seqnum` | SeqNumWidth | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | Commit stores up to this seqNum |
| `lsq_writeback_req` | 1 | Request store writeback to D-cache |

##### LSQ → IEW (response / status)
| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_ack` | 1 | Insertion acknowledged |
| `lsq_insert_full` | 1 | LSQ full (insertion rejected) |
| `lsq_execute_resp_valid` | 1 | Execute result valid |
| `lsq_execute_fault` | FaultWidth | Fault from memory access |
| `lsq_execute_result` | DataWidth | Load result data |
| `lsq_free_lq_entries` | log2(LQSize+1) | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | Available SQ entries |
| `lsq_store_violation` | 1 | Memory ordering violation detected |
| `lsq_forwarding_data` | DataWidth | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | Forwarding data is valid |
| `lsq_writeback_req_to_dcache` | 1 | Store writeback to D-cache port |
| `lsq_writeback_addr` | AddrWidth | Store address |
| `lsq_writeback_data` | DataWidth | Store data |
| `lsq_writeback_size` | SizeWidth | Store size |

###### gem5 Function Call Mapping

**`lsq->insertLoad(inst)` / `lsq->insertStore(inst)`**

Source: [inst_queue dispatch path in iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)

**`lsq->executeLoad(inst)` → returns `Fault` / `lsq->executeStore(inst)` → returns `Fault`**

Source: [lsq.hh](file:///home/cp/gem5/src/cpu/o3/lsq.hh), called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)

**`lsq->writebackStores()`**

Source: Called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc) during tick

---

#### 3.3.9 LSQ ↔ D-Cache Interface

##### LSQ → D-Cache (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_req_valid` | 1 | D-cache request valid |
| `dcache_req_addr` | AddrWidth | Memory address |
| `dcache_req_is_load` | 1 | 1=Load, 0=Store |
| `dcache_req_data` | DataWidth | Store data (for stores) |
| `dcache_req_size` | SizeWidth | Access size |
| `dcache_req_flags` | FlagsWidth | Request flags |

##### D-Cache → LSQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_resp_valid` | 1 | Response valid |
| `dcache_resp_data` | DataWidth | Load data |
| `dcache_resp_fault` | FaultWidth | Fault encountered |
| `dcache_resp_retry` | 1 | Retry request later |

---

#### 3.3.10 IEW/Writeback → Scoreboard Interface

##### IEW → Scoreboard (set ready)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_set_req_valid` | 1 | Mark register as ready |
| `sb_set_phys_reg` | PhysRegIdWidth | Physical register to set ready |

---

#### 3.3.11 IEW/Execute → PhysRegFile Interface

> **Note on register file port banking:** The spec shows `rf_read_req_valid[MaxWidth]`
> implying one read port per issue width. A real register file has limited read
> ports (typically 2–4 per source operand per bank). A hardware implementation
> must either: (1) bank the register file by register class (int, float, vector,
> etc.) with separate ports per bank, (2) use operand forwarding to bypass the
> register file for back-to-back dependent instructions, or (3) schedule
> register file access across multiple cycles. The `rf_read_req_valid` array
> should be understood as logical requests that are arbitrated by the register
> file's port structure.
>
> **Note on wide register support:** The `rf_read_data` and `rf_write_data` signals
> are shown as `DataWidth` (scalar register width). In gem5, `PhysRegFile::getReg()`
> returns `RegVal` for scalar registers, but `PhysRegFile::getWritableReg()` returns
> a pointer for wide vector/predicate/matrix registers that don't fit in `RegVal`.
> For ISAs with wide vector registers (e.g., 512-bit or 1024-bit), the write interface
> must support either: (1) multiple beats of `DataWidth` over several cycles,
> (2) a wider data bus, or (3) a separate wide-register write port with index-based
> addressing into a vector register file.

##### Execute → PhysRegFile (read)
| Signal | Width | Description |
|--------|-------|-------------|
| `rf_read_req_valid[MaxWidth]` | MaxWidth | Read request for each source operand |
| `rf_read_phys_reg[MaxWidth]` | PhysRegIdWidth | Physical register to read |

##### PhysRegFile → Execute (read data)
| Signal | Width | Description |
|--------|-------|-------------|
| `rf_read_data[MaxWidth]` | DataWidth | Register data values |

##### Execute → PhysRegFile (write)
| Signal | Width | Description |
|--------|-------|-------------|
| `rf_write_req_valid` | 1 | Write request valid |
| `rf_write_phys_reg` | PhysRegIdWidth | Destination physical register |
| `rf_write_data` | DataWidth | Data to write |
| `rf_write_reg_class` | RegClassWidth | Register class (for multi-class RF) |

###### gem5 Function Call Mapping

**`cpu->getReg(phys_reg)` → returns `RegVal`**

Source: [regfile.hh:L173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173)

**`cpu->setReg(phys_reg, val)`**

Source: [regfile.hh:L263](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263)

> Note: Architectural register state is maintained implicitly: the RenameMap
> tracks arch→phys mappings, and the PhysRegFile contains the actual data values.
> Commit updates RenameMap to point to the committed physical register and reclaims
> the old physical register (via FreeList). There is no explicit `getArchReg`/
> `setArchReg` call in gem5 commit.

---

#### 3.3.12 Commit ↔ ROB Interface

##### Commit → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_req` | 1 | Retire head instruction |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |
| `rob_find_req` | 1 | Find instruction by seqNum |
| `rob_find_thread` | ThreadIdWidth | Thread ID for find operation |
| `rob_find_seqnum` | SeqNumWidth | Sequence number to find |

##### ROB → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction data |
| `rob_head_ready` | 1 | Head instruction ready to commit |
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty) |
| `rob_retire_ack` | 1 | Retire acknowledged |
| `rob_squash_ack` | 1 | Squash completed |
| `rob_find_inst` | DynInstWidth | Found instruction |
| `rob_can_commit` | 1 | Some head is committable |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries (per thread) |

###### gem5 Function Call Mapping

**`rob->readHeadInst(tid)` → returns `inst` + `rob->isHeadReady(tid)` → returns `bool`**

Source: [rob.hh:L129](file:///home/cp/gem5/src/cpu/o3/rob.hh#L129), [rob.hh:L160](file:///home/cp/gem5/src/cpu/o3/rob.hh#L160)

**`rob->retireHead(tid)`**

Source: [rob.hh:L154](file:///home/cp/gem5/src/cpu/o3/rob.hh#L154)

**`rob->squash(seqNum, tid)`**

Source: [rob.hh](file:///home/cp/gem5/src/cpu/o3/rob.hh) (squash method)

---

#### 3.3.13 Commit ↔ RenameMap Interface

> **Note on commit rename map update granularity:** In gem5, Commit updates the
> commit rename map by iterating over **all destination registers** of the
> committing instruction, not just one at a time. The code at
> [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265)
> uses `flattenedDestIdx(i)` (architectural register in unified flat space) and
> `renamedDestIdx(i)` (physical register) in a loop:
> ```cpp
> for (int i = 0; i < head_inst->numDestRegs(); i++) {
>     renameMap[tid]->setEntry(head_inst->flattenedDestIdx(i),
>                              head_inst->renamedDestIdx(i));
> }
> ```
> A hardware implementation must support updating up to `MaxDestRegs` rename map
> entries per cycle, or pipeline the updates across multiple cycles.

##### Commit → RenameMap (update committed mapping)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_map_set_req_valid` | 1 | Set committed mapping (one request per dest register) |
| `cmt_map_arch_reg` | RegIdWidth | Architectural register (flattened index across all register classes) |
| `cmt_map_phys_reg` | PhysRegIdWidth | Physical register (committed mapping) |

##### RenameMap → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_map_set_ack` | 1 | Set mapping acknowledged |

---

#### 3.3.14 Commit ↔ FreeList Interface

> **Note on indirect reclamation in gem5:** In gem5, Commit does **not** call
> `freeList->addReg()` directly. Instead, Commit signals `doneSeqNum` to the
> Rename stage (via the backward control bus), and Rename's `removeFromHistory()`
> walks its history buffer to reclaim old physical registers back to the FreeList
> (see [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc)). This
> hardware-friendly spec models a direct Commit→FreeList interface as a
> simplification: in a hardware implementation, register reclamation can be
> performed directly by Commit once it knows the committed sequence number,
> bypassing the need for a history buffer in Rename. The hardware implementation
> must ensure that the old physical register is only freed after the committing
> instruction's new mapping has been established in the commit rename map.
>
> **Note on squash recovery for the rename map:** Since this spec removes the
> Rename history buffer, squash recovery for the speculative rename map must
> be handled differently. In gem5, `Rename::doSquash()`
> ([rename.cc:933-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L933-L988)) walks
> the history buffer **forward** from the oldest entry, removing entries with
> `instSeqNum > squashed_seq_num`, and calling
> `renameMap[tid]->setEntry(hb_it->archReg, hb_it->prevPhysReg)` to restore
> old mappings. Note that gem5 does **not** immediately free squashed physical
> registers — it places them in `freeingInProgress[tid]`
> ([rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)) for delayed
> reclamation after the squash is confirmed, to avoid ownership hazards with
> still-executing instructions in IEW. In this hardware-friendly spec, the ROB
> must be the data source for squash recovery: each ROB entry carries
> `robhi_prev_phys_reg` (Section 3.4.15) for each destination register, which
> records the previous physical register mapping. On squash, the Rename stage
> walks the ROB from the squashed sequence number backward, using `rmap_set_req`
> (Section 3.3.1) to restore each architectural register to its previous physical
> mapping. The freed physical registers are reclaimed via the direct
> Commit→FreeList path once the squash is confirmed.
>
> **Note on delayed-freeing hazard:** A hardware implementation using direct
> Commit→FreeList freeing must ensure that a squashed physical register is not
> reclaimed while any in-flight instruction in IEW may still read it. Options
> include: (A) freeing registers only after all older instructions have
> graduated from IEW, (B) maintaining a reference count per physical register,
> or (C) adding a "safe to free" condition that checks IEW occupancy before
> reclaiming. The gem5 `freeingInProgress` mechanism is a software approximation
> of option (A).
>
> **Recommended hardware mechanism — `freeingInProgress` buffer:** This spec
> adopts gem5's `freeingInProgress` approach as the recommended hardware
> implementation. The mechanism works as follows:
> 1. When a squash occurs, Rename walks the ROB (or history buffer) and
>    identifies physical registers that were allocated to squashed instructions.
> 2. These registers are **not** immediately returned to the FreeList. Instead,
>    they are placed in a per-thread `freeingInProgress` FIFO/buffer.
> 3. The Commit stage monitors `bc_iew_rob_squashing` (or a dedicated
>    `iew_all_squashed` signal). Once the ROB confirms that all instructions
>    younger than the squash point have been removed from IEW (i.e., the squash
>    is complete and IEW is no longer processing squashed instructions), the
>    registers in `freeingInProgress` are safely returned to the FreeList via
>    `cmt_fl_free_req_valid`.
> 4. This avoids the ownership hazard where IEW might still read a physical
>    register that has been reclaimed and reallocated to a newer instruction.
>
> In gem5, `freeingInProgress[tid]` is a `std::vector<PhysRegIdPtr>` declared at
> [rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367), populated
> during `doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966),
> and drained in `checkSignalsAndUpdate()` when
> `!fromCommit->commitInfo[tid].robSquashing`.
> A hardware implementation should replicate this three-phase protocol:
> **Squash detect → Delayed hold → Safe free**.

##### Commit → FreeList (reclaim)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fl_free_req_valid` | 1 | Free a physical register |
| `cmt_fl_free_phys_reg` | PhysRegIdWidth | Physical register to reclaim |

The FreeList → Commit response uses the same `fl_alloc_resp_valid` channel,
but Commit only drives the free path.

---

#### 3.3.15 IQ ↔ MemDepUnit Interface

> **Note on `mdu_violation` direction and routing:** In gem5, memory ordering
> violations are **detected by the LSQ** (not the MemDepUnit). The violation
> signal flows through **two separate paths** from the same detection event:
> 1. **Squash path**: LSQ detects violation → IEW generates backward bus squash
>    (`bc_mem_violation`, `ic_squash`, `ic_squashed_seqnum`, `ic_include_squash_inst=true`)
>    → Commit receives squash → global pipeline squash initiated.
> 2. **StoreSet update path**: LSQ detects violation → IEW calls
>    `instQueue.violation(store, load)` → IQ forwards to
>    `memDepUnit.violation(store, load)` → StoreSet predictor is updated to
>    avoid future violations. The `mdu_violation_valid` signal below represents
>    this second path.
>
> These two paths are independent: the squash path redirects the frontend and
> flushes younger instructions, while the StoreSet update path trains the
> dependence predictor. Both originate from the same LSQ detection event but
> serve different purposes and have different consumers.

> **Note on `regsReady()` model:** In gem5, `regsReady()` is a **notification** (IQ tells MemDepUnit "registers are ready" and MemDepUnit proactively wakes dependents). This spec uses a **query model** (`mdu_ready_query_req`/`mdu_ready_resp`) which is more natural for hardware. This is an intentional deviation: the query model changes timing — the IQ polls instead of receiving proactive wakeups. Hardware implementations may add a `mdu_regs_ready_notify` signal alongside the query if proactive notification is needed for timing closure.

##### IQ → MemDepUnit (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction |
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction into dependence predictor (gem5: `insertNonSpec`) |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative memory instruction |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier into dependence predictor (gem5: `insertBarrier`) |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction |
| `mdu_ready_query_req` | 1 | Query if instruction is ready (deps resolved) |
| `mdu_ready_query_inst` | DynInstWidth | Instruction to query |
| `mdu_violation_valid` | 1 | Memory ordering violation detected (from LSQ via IQ) |
| `mdu_violation_store_inst` | DynInstWidth | Store instruction that caused violation |
| `mdu_violation_load_inst` | DynInstWidth | Load instruction that was violated |
| `mdu_issue_notify` | 1 | Notify MemDepUnit that memory instruction has issued |
| `mdu_issue_inst` | DynInstWidth | Issued instruction |
| `mdu_complete_notify` | 1 | Notify MemDepUnit that memory instruction has completed |
| `mdu_complete_inst` | DynInstWidth | Completed instruction |
| `mdu_non_spec_ready_notify` | 1 | Notify that non-speculative instruction is ready to issue |
| `mdu_non_spec_inst` | DynInstWidth | Non-speculative instruction now ready |

##### MemDepUnit → IQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_ready_resp` | 1 | Instruction is ready (all memory deps satisfied) |

> **Note on MemDepUnit ↔ StoreSet interface:** In gem5, `MemDepUnit` owns a `StoreSet depPred` ([mem_dep_unit.hh:244](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L244)) which is the actual memory dependence predictor. The StoreSet predictor maps load/store PCs to predicted dependency IDs (Store Set IDs), using a CAM-like structure. Key StoreSet methods include `violation(Addr store_PC, Addr load_PC)`, `insertLoad(Addr load_PC, InstSeqNum)`, `insertStore(Addr store_PC, InstSeqNum, ThreadID)`, and `checkClear()`. For hardware, the StoreSet is typically implemented as a direct-mapped or set-associative table indexed by PC hash, with SSID tags and dependency tracking. This internal interface is not exposed in the spec since it is entirely internal to the MemDepUnit block.

###### gem5 Function Call Mapping

**`memDepUnit->insert(inst)`**

Source: [mem_dep_unit.hh](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh)

**`memDepUnit->insertNonSpec(inst)`**

Source: [mem_dep_unit.hh:L127](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L127)

**`memDepUnit->insertBarrier(inst)`**

Source: [mem_dep_unit.hh:L130](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L130)

**`memDepUnit->regsReady(inst)`**

Source: [mem_dep_unit.hh:L133](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L133)

---

#### 3.3.16 IEW → BAC (Frontend Redirect)

##### IEW → BAC (via Backward Control Bus)
| Signal | Width | Description |
|--------|-------|-------------|
| `redirect_valid` | 1 | Frontend redirect required |
| `redirect_pc` | AddrWidth | New PC to fetch from |
| `redirect_thread` | ThreadIdWidth | Thread to redirect |

---

#### 3.3.17 Fetch ↔ ITLB Interface

> **Note on translation model:** In gem5, ITLB translation is asynchronous —
> Fetch calls `cpu->mmu->translateTiming()` at
> [fetch.cc:570-573](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L570-L573) and
> receives the result via a `BaseMMU::Translation` callback. A hardware
> implementation models this as a request/response handshake with potentially
> multi-cycle latency.

##### Fetch → ITLB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID |
| `itlb_req_mode` | 2 | Access mode (Execute=0, Read=1, Write=2) |

##### ITLB → Fetch (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete |
| `itlb_resp_paddr` | AddrWidth | Translated physical address |
| `itlb_resp_fault` | FaultWidth | Translation fault (if any) |

---

#### 3.3.18 Fetch ↔ I-Cache Interface

> **Note on I-cache access model:** In gem5, the I-cache is accessed via a
> `RequestPort` ([fetch.hh:88-106](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L88-L106))
> with `sendTimingReq()`, `recvTimingResp()`, and `recvReqRetry()` methods.
> The Fetch stage enforces a **single outstanding miss** constraint via a
> `cacheBlocked` flag ([fetch.hh:479](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L479))
> — only one I-cache miss can be in flight at a time across all threads. The
> per-thread fetch state machine transitions through the following states
> ([fetch.hh:173-189](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L173-L189)):
> `Running` → `ItlbWait` (ITLB translation in flight) → `IcacheWaitResponse`
> (I-cache access in flight) → `IcacheAccessComplete` (data ready to decode),
> with `IcacheWaitRetry` if the cache NACKs the request. Two additional states
> are relevant: `FtqWait` ([fetch.hh:186](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L186))
> — waiting for the FTQ to provide a fetch target in decoupled front-end mode,
> and `NoGoodAddr` ([fetch.hh:187](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L187))
> — the translated address falls outside physical memory. A hardware
> implementation must replicate this state machine and the single-outstanding-miss
> constraint.

##### Fetch → I-Cache (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Cache request valid |
| `icache_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `icache_req_tid` | ThreadIdWidth | Thread ID |

##### I-Cache → Fetch (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Cache line data valid |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_retry` | 1 | Cache NACK — retry request later (cache out of MSHRs/ports) |

---

#### 3.3.19 LSQ ↔ DTLB Interface

> **Note on DTLB translation model:** In gem5, DTLB translation is asynchronous
> via `LSQRequest` which inherits from `BaseMMU::Translation`
> ([lsq.hh:219](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L219)). The LSQRequest
> has its own state machine: `NotIssued` → `Translation` → `Request`/`Fault`
> ([lsq.hh:257-264](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L257-L264)). Split
> (unaligned) accesses create multiple sub-requests, each translated
> independently. A hardware implementation may simplify this to a single
> translation per access, handling unaligned accesses via a second translation
> cycle.
>
> **Note on `LSQRequest::PartialFault`:** The LSQRequest state machine includes
> a `PartialFault` state ([lsq.hh:263](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L263))
> that occurs when a split (unaligned) access has some fragments that fault and
> others that do not. This state is distinct from `Fault` (all fragments fault)
> and requires special handling to ensure partial results are correctly discarded.
> A hardware implementation that simplifies unaligned accesses to a single
> translation per cycle does not need the `PartialFault` state, but must still
> handle the case where the second translation cycle of an unaligned access faults.

##### LSQ → DTLB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req_valid` | 1 | Translation request valid |
| `dtlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `dtlb_req_tid` | ThreadIdWidth | Thread ID |
| `dtlb_req_is_load` | 1 | 1=Load (Read), 0=Store (Write) |

##### DTLB → LSQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_resp_valid` | 1 | Translation complete |
| `dtlb_resp_paddr` | AddrWidth | Translated physical address |
| `dtlb_resp_fault` | FaultWidth | Translation fault (if any) |

---

#### 3.3.20 D-Cache Snoop → LSQ Interface

> **Note on snoop requirement:** In gem5, the D-cache port is registered as a
> snoop target (`isSnooping()` returns `true` at
> [lsq.hh:84-149](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L84-L149)). When a
> cache invalidation arrives from another core, `checkSnoop()` at
> [lsq_unit.cc:443-502](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L443-L502)
> scans all loads for matching addresses and marks conflicting loads with a
> `ReExec` fault, forcing them to re-execute. Under TSO, **all subsequent loads**
> are squashed. This interface is essential for multi-core memory ordering
> correctness and must be present in any hardware implementation targeting
> multi-core systems.

##### D-Cache → LSQ (snoop invalidation)
| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_inv_valid` | 1 | Snoop invalidation request from another core |
| `snoop_inv_addr` | AddrWidth | Address being invalidated |

##### LSQ → D-Cache (snoop response)
| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_resp_valid` | 1 | Snoop processed |
| `snoop_violation` | 1 | Memory ordering violation detected (load must re-execute) |

---

#### 3.3.21 D-Cache Port Arbitration

> **Note on D-cache port model:** In gem5, the D-cache has **separate load and
> store port counts** ([lsq.hh:926-936](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L926-L936)):
> `cacheLoadPorts`/`usedLoadPorts` and `cacheStorePorts`/`usedStorePorts`. These
> are configurable parameters. A hardware implementation must expose port
> availability to the LSQ so it can arbitrate between concurrent load and store
> requests.

##### D-Cache → LSQ (port status)
| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_load_ports_free` | log2(LoadPorts+1) | Available load ports this cycle |
| `dcache_store_ports_free` | log2(StorePorts+1) | Available store ports this cycle |

---

#### 3.3.22 BAC ↔ BPredUnit Interface

> **Note on BAC-BPredUnit relationship:** In gem5, BAC owns a `BPredUnit *bpu` pointer ([bac.hh:340](file:///home/cp/gem5/src/cpu/o3/bac.hh#L340)) and acts as the interface layer between the pipeline and the branch predictor. The BPredUnit encapsulates BTB, direction predictor, RAS, and history register management. This interface is critical for hardware since the BAC stage's timing is dominated by the BPredUnit lookup latency.

##### BAC → BPredUnit (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_req_valid` | 1 | Request branch prediction |
| `bpu_predict_pc` | AddrWidth | PC to predict |
| `bpu_predict_tid` | ThreadIdWidth | Thread ID |
| `bpu_squash_valid` | 1 | Squash predictor state |
| `bpu_squash_tid` | ThreadIdWidth | Thread to squash |
| `bpu_squash_seqnum` | SeqNumWidth | Sequence number of squashing instruction |
| `bpu_squash_pc` | AddrWidth | Correct PC after squash |
| `bpu_update_valid` | 1 | Update predictor with resolved branch |
| `bpu_update_tid` | ThreadIdWidth | Thread ID |
| `bpu_update_pc` | AddrWidth | PC of resolved branch |
| `bpu_update_taken` | 1 | Branch was actually taken |
| `bpu_update_target` | AddrWidth | Actual target PC |
| `bpu_update_is_uncond` | 1 | Branch is unconditional |

##### BPredUnit → BAC (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_resp_valid` | 1 | Prediction result valid |
| `bpu_predict_taken` | 1 | Branch predicted taken |
| `bpu_predict_target` | AddrWidth | Predicted target PC |
| `bpu_predict_is_branch` | 1 | BTB hit — instruction is a branch |
| `bpu_predict_branch_type` | BranchTypeWidth | Type of branch (conditional, unconditional, indirect, return) |
| `bpu_predict_hist` | HistWidth | Prediction history for rollback |


### 3.4 Compound Type Sub-Field Breakdowns

Where a signal is typed `DynInstWidth`, each pipeline stage carries only a subset
of the full DynInst fields. This section expands each `DynInstWidth` bundle into
its constituent signals per interface. Other compound types (`PhysRegIdWidth`,
`RegIdWidth`, `FaultWidth`) are also expanded where referenced.

#### 3.4.1 Fetch → Decode: `fd_insts` DynInst Fields

Carried in `fetch_to_decode` (Section 3.1.3). Fields set by Fetch at instruction
creation time (see [buildInst](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1005)).

| Signal | Width | Description | Set by |
|--------|-------|-------------|--------|
| `fd_inst_seqnum` | SeqNumWidth | Global instruction sequence number | Fetch |
| `fd_inst_tid` | ThreadIdWidth | Thread ID | Fetch |
| `fd_inst_pc` | AddrWidth | Instruction PC address | Fetch |
| `fd_inst_pred_pc` | AddrWidth | Predicted next PC (for branches) | Fetch |
| `fd_inst_is_macroop` | 1 | Part of a macro-op sequence (derived from `staticInst->isMacroop()`) | Fetch |
| `fd_inst_static_opcode` | OpcodeWidth | Static instruction info / opcode derived from `staticInst` | Fetch |
| `fd_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers | Fetch |
| `fd_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Fetch |
| `fd_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (allocated but populated at Rename) | Fetch |
| `fd_inst_is_nop` | 1 | Instruction is a NOP (derived from `staticInst->isNop()`) | Fetch |

#### 3.4.2 Decode → Rename: `dr_insts` DynInst Fields

Carried in `decode_to_rename` (Section 3.1.4). Decode performs lightweight checks
and passes through; field set is identical to Fetch→Decode.

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_inst_seqnum` | SeqNumWidth | Global instruction sequence number |
| `dr_inst_tid` | ThreadIdWidth | Thread ID |
| `dr_inst_pc` | AddrWidth | Instruction PC address |
| `dr_inst_pred_pc` | AddrWidth | Predicted next PC (for branches) |
| `dr_inst_is_macroop` | 1 | Part of a macro-op sequence (derived from `staticInst->isMacroop()`) |
| `dr_inst_static_opcode` | OpcodeWidth | Static instruction pointer (`staticInst`) |
| `dr_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers |
| `dr_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `dr_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (allocated but populated at Rename) |
| `dr_inst_is_nop` | 1 | Instruction is a NOP (derived from `staticInst->isNop()`) |

#### 3.4.3 Rename → IEW: `ri_insts` DynInst Fields

Carried in `rename_to_iew` (Section 3.1.5). Rename resolves architectural to
physical register mappings and checks structural hazards. All fields from
Decode→Rename are preserved; physical register information is added.

| Signal | Width | Description | Set by |
|--------|-------|-------------|--------|
| `ri_inst_seqnum` | SeqNumWidth | Global instruction sequence number | Fetch |
| `ri_inst_tid` | ThreadIdWidth | Thread ID | Fetch |
| `ri_inst_pc` | AddrWidth | Instruction PC address | Fetch |
| `ri_inst_pred_pc` | AddrWidth | Predicted next PC (for branches) | Fetch |
| `ri_inst_is_macroop` | 1 | Part of a macro-op sequence (derived from `staticInst->isMacroop()`) | Fetch |
| `ri_inst_static_opcode` | OpcodeWidth | Static instruction pointer (`staticInst`) | Fetch |
| `ri_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers | Fetch |
| `ri_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Fetch |
| `ri_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (populated at Rename) | Rename |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Renamed physical destination registers | Rename |
| `ri_inst_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest | Rename |
| `ri_inst_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Renamed physical source registers | Rename |
| `ri_inst_src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag | Rename |
| `ri_inst_ready_regs` | log2(MaxSrcRegs+1) | Count of ready source registers | Rename |
| `ri_inst_is_nop` | 1 | Instruction is a NOP | Fetch |

#### 3.4.4 IEW → Commit: `ic_insts` DynInst Fields

Carried in `iew_to_commit` (Section 3.1.7). After writeback, results are
available. Commit reads these to update architectural state.

| Signal | Width | Description | Set by |
|--------|-------|-------------|--------|
| `ic_inst_seqnum` | SeqNumWidth | Global instruction sequence number | Fetch |
| `ic_inst_tid` | ThreadIdWidth | Thread ID | Fetch |
| `ic_inst_pc` | AddrWidth | Instruction PC address | Fetch |
| `ic_inst_pred_pc` | AddrWidth | Predicted next PC | Fetch |
| `ic_inst_static_opcode` | OpcodeWidth | Static instruction opcode / info | Fetch |
| `ic_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Fetch |
| `ic_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs | Fetch |
| `ic_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers (for freeing old) | Rename |
| `ic_inst_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register (to reclaim at commit) | Rename |
| `ic_inst_result[MaxDestRegs]` | DataWidth | Execution result value per dest register | IEW/WB |
| `ic_inst_fault` | FaultWidth | Fault from execution (NoFault = none) | IEW/Exec |
| `ic_inst_is_mem_ref` | 1 | Instruction is a memory reference | Fetch |
| `ic_inst_is_load` | 1 | Instruction is a load | Fetch |
| `ic_inst_is_store` | 1 | Instruction is a store | Fetch |
| `ic_inst_eff_addr` | AddrWidth | Effective virtual address (memory ops only) | IEW/LSQ |
| `ic_inst_phys_eff_addr` | AddrWidth | Effective physical address (memory ops only) | IEW/LSQ |
| `ic_inst_mem_data` | DataWidth | Memory data (store data or loaded data) | IEW/LSQ |
| `ic_inst_lq_idx` | log2(LQSize+1) | Load queue index | IEW/Disp |
| `ic_inst_sq_idx` | log2(SQSize+1) | Store queue index | IEW/Disp |
| `ic_inst_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Destination misc register indices | Fetch |
| `ic_inst_dest_misc_reg_val[MaxMiscRegs]` | DataWidth | Destination misc register values | IEW/WB |
| `ic_inst_can_commit` | 1 | Instruction is ready to commit | IEW/WB |

#### 3.4.5 IEW → Commit: `ic_mispredict_inst` DynInst Fields

Carried in `iew_to_commit` for branch mispredict reporting. Only branch-specific
fields are needed.

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_misp_inst_seqnum` | SeqNumWidth | Sequence number of mispredicting instruction |
| `ic_misp_inst_tid` | ThreadIdWidth | Thread ID |
| `ic_misp_inst_pc` | AddrWidth | PC of mispredicting branch |
| `ic_misp_inst_pred_pc` | AddrWidth | Predicted target PC |

#### 3.4.6 Backward Control Bus DynInst Fields

**`bc_mispredict_inst`** — instruction that mispredicted (carried from Commit to Fetch):

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_misp_inst_seqnum` | SeqNumWidth | Sequence number of mispredicting instruction |
| `bc_misp_inst_tid` | ThreadIdWidth | Thread ID |
| `bc_misp_inst_pc` | AddrWidth | PC of mispredicting branch |

**`bc_squash_inst`** — instruction causing non-mispredict squash:

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_sq_inst_seqnum` | SeqNumWidth | Sequence number of squashing instruction |
| `bc_sq_inst_tid` | ThreadIdWidth | Thread ID |

**`bc_strictly_ordered_load`** — strictly ordered load to replay (Commit to IEW):

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_sol_inst_seqnum` | SeqNumWidth | Sequence number of strictly ordered load |
| `bc_sol_inst_tid` | ThreadIdWidth | Thread ID |
| `bc_sol_inst_pc` | AddrWidth | PC of load instruction |

#### 3.4.7 IEW → IQ: `iq_insert_inst` DynInst Fields

Carried in `iew_to_iq` (Section 3.3.5). Dispatch writes this to insert into the
IQ scheduler.

| Signal | Width | Description |
|--------|-------|-------------|
| `iqii_seqnum` | SeqNumWidth | Global instruction sequence number |
| `iqii_tid` | ThreadIdWidth | Thread ID |
| `iqii_op_class` | OpClassWidth | Operation class for IQ scheduling |
| `iqii_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers |
| `iqii_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `iqii_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Physical source registers (for dep tracking) |
| `iqii_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical dest registers (for wakeup) |
| `iqii_src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag |
| `iqii_is_mem_ref` | 1 | Instruction is a memory reference |
| `iqii_is_load` | 1 | Instruction is a load |
| `iqii_is_store` | 1 | Instruction is a store |
| `iqii_pc` | AddrWidth | PC (for statistics / debugging) |

#### 3.4.8 IEW → IQ: `iq_wakeup_inst` DynInst Fields

Carried in `iew_to_iq` for writeback wakeup. The IQ matches the producer's dest
regs against waiting consumers' src regs.

| Signal | Width | Description |
|--------|-------|-------------|
| `iqwu_seqnum` | SeqNumWidth | Sequence number of completing instruction |
| `iqwu_tid` | ThreadIdWidth | Thread ID |
| `iqwu_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `iqwu_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical dest registers (matched against consumer src regs) |

#### 3.4.9 IQ → IEW: `iq_issue_insts` DynInst Fields

Carried in `iq_to_iew` (Section 3.3.5). IQ issues a ready instruction to
execute.

| Signal | Width | Description |
|--------|-------|-------------|
| `iqis_seqnum` | SeqNumWidth | Global instruction sequence number |
| `iqis_tid` | ThreadIdWidth | Thread ID |
| `iqis_op_class` | OpClassWidth | Operation class for FU allocation |
| `iqis_fu_idx` | FUIdxWidth | Allocated functional unit index |
| `iqis_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Physical source registers (for RegFile read) |
| `iqis_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical dest registers (for RegFile write) |
| `iqis_is_mem_ref` | 1 | Instruction is a memory reference |
| `iqis_is_load` | 1 | Instruction is a load |
| `iqis_is_store` | 1 | Instruction is a store |
| `iqis_eff_addr` | AddrWidth | Effective address (if memory, from LSQ) |
| `iqis_pc` | AddrWidth | PC |
| `iqis_static_opcode` | OpcodeWidth | Static instruction info for execution |

#### 3.4.10 IQ → IEW: `iq_deferred_mem_inst` / `iq_blocked_mem_inst` DynInst Fields

Deferred or blocked memory instructions that become ready to issue.

| Signal | Width | Description |
|--------|-------|-------------|
| `iqdm_seqnum` | SeqNumWidth | Sequence number |
| `iqdm_tid` | ThreadIdWidth | Thread ID |
| `iqdm_is_load` | 1 | Is a load instruction |
| `iqdm_pc` | AddrWidth | PC |

#### 3.4.11 IEW → LSQ: `lsq_insert_load_inst` / `lsq_insert_store_inst` DynInst Fields

Carried in `iew_to_lsq` for dispatch (Section 3.3.8).

| Signal | Width | Description |
|--------|-------|-------------|
| `lsqii_seqnum` | SeqNumWidth | Global instruction sequence number |
| `lsqii_tid` | ThreadIdWidth | Thread ID |
| `lsqii_pc` | AddrWidth | Instruction PC |
| `lsqii_is_load` | 1 | Is a load (1) or store (0) — implicit from signal name |
| `lsqii_eff_addr` | AddrWidth | Effective virtual address (stores only, if known) |
| `lsqii_mem_size` | SizeWidth | Memory access size in bytes |
| `lsqii_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqii_mem_data` | DataWidth | Store data (stores only) |
| `lsqii_is_atomic` | 1 | Atomic memory operation |

#### 3.4.12 IEW → LSQ: `lsq_execute_inst` DynInst Fields

Carried in `iew_to_lsq` for execution request (Section 3.3.8).

| Signal | Width | Description |
|--------|-------|-------------|
| `lsqei_seqnum` | SeqNumWidth | Sequence number |
| `lsqei_tid` | ThreadIdWidth | Thread ID |
| `lsqei_is_load` | 1 | Is a load instruction |
| `lsqei_eff_addr` | AddrWidth | Effective virtual address |
| `lsqei_phys_eff_addr` | AddrWidth | Physical address (after TLB translation) |
| `lsqei_mem_size` | SizeWidth | Memory access size |
| `lsqei_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqei_mem_data` | DataWidth | Store data (stores) |
| `lsqei_lq_idx` | log2(LQSize+1) | LQ index (loads) |
| `lsqei_sq_idx` | log2(SQSize+1) | SQ index (stores) |
| `lsqei_is_atomic` | 1 | Atomic memory operation |

#### 3.4.13 IQ → MemDepUnit: `mdu_insert_load_inst` / `mdu_insert_store_inst` DynInst Fields

Carried in `iq_to_mdu` (Section 3.3.15).

| Signal | Width | Description |
|--------|-------|-------------|
| `mduii_seqnum` | SeqNumWidth | Sequence number |
| `mduii_tid` | ThreadIdWidth | Thread ID |
| `mduii_is_load` | 1 | Is a load (1) or store (0) |
| `mduii_pc` | AddrWidth | Instruction PC (for Store Set predictor table) |
| `mduii_eff_addr` | AddrWidth | Effective address |

#### 3.4.14 IQ → MemDepUnit: `mdu_ready_query_inst` DynInst Fields

| Signal | Width | Description |
|--------|-------|-------------|
| `mduqi_seqnum` | SeqNumWidth | Sequence number of instruction being queried |
| `mduqi_tid` | ThreadIdWidth | Thread ID |
| `mduqi_is_load` | 1 | Is a load instruction |

#### 3.4.15 Commit ↔ ROB: `rob_head_inst` DynInst Fields

Carried in `rob_to_commit` (Section 3.3.12). ROB head read response. Used by
Commit to determine if the head instruction can commit and to update state.

| Signal | Width | Description |
|--------|-------|-------------|
| `robhi_seqnum` | SeqNumWidth | Sequence number |
| `robhi_tid` | ThreadIdWidth | Thread ID |
| `robhi_pc` | AddrWidth | Instruction PC |
| `robhi_fault` | FaultWidth | Fault status (NoFault if none) |
| `robhi_can_commit` | 1 | All results ready, can be committed |
| `robhi_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `robhi_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs |
| `robhi_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Committed physical destination regs |
| `robhi_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical regs (to reclaim) |
| `robhi_is_store` | 1 | Instruction is a store |
| `robhi_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers |
| `robhi_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices |
| `robhi_dest_misc_reg_val[MaxMiscRegs]` | DataWidth | Dest misc register values |

#### 3.4.16 Commit → ROB: `rob_insert_inst` DynInst Fields

Carried in `commit_to_rob` for ROB entry allocation (Section 3.3.12).

> **Note:** The gem5 ROB stores a full `DynInstPtr` in its `instList`. The
> fields below represent the minimum information needed for ROB tracking
> (seqNum for ordering, tid for thread identification). A hardware
> implementation may need to carry additional fields (e.g., full instruction
> metadata for commit, squash recovery, and statistics) depending on what the
> ROB needs to store and expose to Commit.

| Signal | Width | Description |
|--------|-------|-------------|
| `robii_seqnum` | SeqNumWidth | Sequence number |
| `robii_tid` | ThreadIdWidth | Thread ID |

#### 3.4.17 Compound Type Expansions for Scalar Signals

**PhysRegIdWidth** — expanded for signals like `rmap_lookup_phys` (Section 3.3.1),
`fl_alloc_phys_reg` (Section 3.3.2), `sb_unset_phys_reg` (Section 3.3.3):

| Signal | Width | Description |
|--------|-------|-------------|
| `phys_reg_class` | RegClassWidth | Register class (Int/Float/Vec/VecElem/VecPred/Mat/CC/Misc) |
| `phys_reg_index` | log2(MaxPhysRegs+1) | Index within register class |
| `phys_reg_flat_index` | log2(TotalPhysRegs+1) | Flat index across all register classes |

**FaultWidth** — expanded for signals like `dcache_resp_fault` (Section 3.3.9),
`fd_fetch_fault` (Section 3.1.3), `lsq_execute_fault` (Section 3.3.8):

| Signal | Width | Description |
|--------|-------|-------------|
| `fault_valid` | 1 | Fault is present (1) or NoFault (0) |
| `fault_code` | FaultCodeWidth | Fault type code (page fault, alignment, etc.) |
| `fault_addr` | AddrWidth | Faulting address (if applicable) |

---

## 4. Pipeline Timing Model

The pipeline operates on a single-cycle tick. In each cycle:

1. **BAC** generates fetch targets using BPredUnit, places them in the FTQ.
2. **Fetch** reads FTQ entries, accesses I-cache, creates DynInst entries,
   outputs to Decode via `fetch_to_decode`.
3. **Decode** reads `fetch_to_decode`, performs decode, outputs to Rename
   via `decode_to_rename`.
4. **Rename** reads `decode_to_rename`, allocates physical registers (FreeList),
   looks up mappings (RenameMap), marks destinations busy (Scoreboard),
   checks hazards (ROB/IQ/LSQ capacities from backward bus), outputs to
   IEW via `rename_to_iew`.
5. **IEW/Dispatch** reads `rename_to_iew`, for each instruction routes as
   follows: non-memory ops → IQ; loads → LSQ + IQ; stores → LSQ + IQ
   (store conditionals → LSQ + IQ non-speculative); atomics → LSQ (as stores)
   + IQ non-speculative; barriers → IQ (via insertBarrier); non-speculative
   non-memory ops → IQ non-speculative; NOPs call `recordProducer()` (effectively a no-op, see Section 2.6) but bypass IQ scheduling insertion.

6. **Commit (ROB Insertion)** reads the `rename_to_commit` instruction stream
   (the same Rename→IEW pipeline that feeds dispatch; see Section 3.1.6). It
   inserts the renamed instructions into the ROB via `rob_insert` signals
   (see [commit.cc](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)). This is
   the first of two distinct data paths consumed by Commit each cycle — ROB
   insertion and mark-completed processing both occur within Commit's `tick()`
   in gem5 but are separated here for hardware clarity.

7. **IQ/Schedule** uses its internal dependency graph to track operand readiness
   (newly dispatched instructions check the IQ's internal scoreboard to
   initialize source readiness; subsequent wakeups come from writeback wakeup
   signals). Picks ready
   instructions (oldest first per op-class), allocates FUs via FUPool,
   issues instructions via `iq_issue_*` signals.

8. **Execute** reads PhysRegFile, performs operation, produces result.

9. **IEW/Writeback** writes result to PhysRegFile, sends wakeup signals to IQ
   (matching producer dest regs against consumer src regs in the IQ dependency
   graph), updates Scoreboard, detects branch mispredictions, outputs completed
   instructions to Commit via `iew_to_commit`.

10. **Commit** reads `iew_to_commit`, marks ROB entries completed, reads
   ROB head, commits ready instructions (updates RenameMap via `setEntry()`,
   signals `doneSeqNum` to Rename for register reclamation), initiates
   squashes for traps/interrupts.

11. **Backward Control Bus** aggregates all backward signals (squash,
    block/unblock, free entry counts) and distributes them to all stages.

---

## 6. Special Considerations

### 6.1 Squash Handling

Squashes can originate from Decode (control mispredict), IEW (branch mispredict
at execute, memory ordering violation), or Commit (trap, interrupt).

The squash signal propagates immediately as a combinational path through the
backward control bus. Key signals:
- `bc_*_squash[thread]` — squashes all stages
- `bc_*_rob_squashing[thread]` — ROB is currently processing a squash
- `bc_fetch_next_pc[thread]` — new PC for frontend redirect
- `bc_fetch_squash[thread]` — triggers frontend redirect

### 6.2 Block/Unblock Flow Control

Back-pressure flows upstream via the backward control bus:
- IEW → Rename: `bc_rename_block[thread]` / `bc_rename_unblock[thread]`
- Rename → Decode: `bc_decode_block[thread]` / `bc_decode_unblock[thread]`
- Decode → Fetch: `bc_fetch_block[thread]`

### 6.3 SMT (Simultaneous Multi-Threading)

All interfaces support per-thread signaling where applicable (indexed by
`[MaxThreads]`). The backward control bus carries thread-specific information.
Stage local queues (skid buffers) are per-thread.

### 6.4 Decoupled Frontend Mode

In decoupled mode, the critical path BAC→FTQ→Fetch replaces BAC→Fetch. The
`ftq_to_fetch` interface carries fetch targets, and BAC populates FTQ via
`bac_to_ftq`. The FTQ is a per-thread structure with squash/lock support.

---

## 7. Summary of Interfaces

| From | To | Interface Name | gem5 Equivalent | Direction |
|------|----|---------------|-----------------|-----------|
| BAC | FTQ | `bac_to_ftq` | Direct method calls | Forward |
| FTQ | Fetch | `ftq_to_fetch` | Queue access | Forward |
| Fetch | Decode | `fetch_to_decode` | TimeBuffer\<FetchStruct\> | Forward |
| Decode | Rename | `decode_to_rename` | TimeBuffer\<DecodeStruct\> | Forward |
| Rename | IEW | `rename_to_iew` | TimeBuffer\<RenameStruct\> | Forward |
| Rename | Commit | `rename_to_commit` | TimeBuffer\<RenameStruct\> (ROB insertion — dual-consumer with IEW) | Forward |
| IEW | Commit | `iew_to_commit` | TimeBuffer\<IEWStruct\> (completed/written-back instructions) | Forward |
| IQ | Execute | `iq_to_exec` | TimeBuffer\<IssueStruct\> | Forward |
| All Later | All Earlier | `backward_control` | TimeBuffer\<TimeStruct\> | Backward |
| Rename | RenameMap | `rename_to_rmap` + `rmap_to_rename` | `renameMap->rename/lookup/setEntry()` | Bidirectional |
| Rename | FreeList | `rename_to_freelist` + `fl_to_rename` | `freeList->getReg()` | Bidirectional |
| Rename | Scoreboard | `rename_to_scoreboard` | `scoreboard->unsetReg()` / `scoreboard->setReg()` (squash recovery) | Forward |
| Rename | ROB | `rename_to_rob` + `rob_to_rename` | `rob->numFreeEntries()` (hazard check) | Bidirectional |
| IEW | IQ | `iew_to_iq` + `iq_to_iew` | `instQueue->insert/insertNonSpec/insertBarrier/recordProducer/wakeDependents/scheduleReadyInsts()` | Bidirectional |
| IQ | IQ Internal Scoreboard | `wb_to_iq_sb` | IQ internal `regScoreboard` (shadow of main Scoreboard) | Forward |
| IQ | FUPool | `iq_to_fupool` + `fu_to_iq` | `fuPool->getUnit/freeUnitNextCycle()` | Bidirectional |
| IEW | LSQ | `iew_to_lsq` + `lsq_to_iew` | `lsq->insertLoad/Store/executeLoad/Store` | Bidirectional |
| LSQ | D-Cache | `lsq_to_dcache` + `dcache_to_lsq` | DcachePort access | Bidirectional |
| IEW | Scoreboard | `iew_to_scoreboard_wb` | `scoreboard->setReg()` | Forward |
| Execute | RegFile | `exec_to_regfile` + `rf_to_exec` | `cpu->getReg/setReg()` | Bidirectional |
| Commit | ROB | `commit_to_rob` + `rob_to_commit` | `rob->insertInst/readHeadInst/retireHead/squash()` | Bidirectional |
| Commit | RenameMap | `commit_to_rmap` + `rmap_to_commit` | `renameMap->setEntry()` (commit update) | Bidirectional |
| Commit | FreeList | `commit_to_freelist` | `freeList->addReg()` | Forward |
| IQ | MemDepUnit | `iq_to_mdu` + `mdu_to_iq` | `memDepUnit->insert/ready()` | Bidirectional |
| IEW | BAC | Via `backward_control` | Redirect signals | Backward |

---

*End of specification.*
