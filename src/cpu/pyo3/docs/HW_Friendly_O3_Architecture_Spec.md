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
| `rmap_rename_new_phys` | PhysRegIdWidth | New physical register |
| `rmap_rename_prev_phys` | PhysRegIdWidth | Previous physical register |
| `rmap_lookup_resp_valid` | 1 | Lookup result valid |
| `rmap_lookup_phys` | PhysRegIdWidth | Current physical register mapping |
| `rmap_set_resp_done` | 1 | Set mapping acknowledged |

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

#### 3.3.3 Rename ↔ Scoreboard Interface

##### Rename → Scoreboard (set busy)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_unset_req_valid` | 1 | Mark register as busy (not ready) |
| `sb_unset_phys_reg` | PhysRegIdWidth | Physical register to unset |

##### Rename → Scoreboard (readiness query)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_req_valid` | 1 | Query register readiness |
| `sb_query_phys_reg` | PhysRegIdWidth | Physical register to check |

##### Scoreboard → Rename (readiness response)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_ready` | 1 | Register is ready (1) or busy (0) |

#### 3.3.4 Rename ↔ ROB Interface (Structural Hazard Check)

Rename queries the ROB to check remaining capacity before allowing instructions
to proceed downstream. In gem5, `rob->insertInst()` is not called from Rename
but from Commit; see Section 3.3.12 for the ROB insert interface.

##### Rename → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_free_entries_req` | 1 | Query free ROB entries (combinational read) |

##### ROB → Rename (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_free_entries` | log2(ROBSize+1) | Number of free ROB entries |
| `rob_is_full` | 1 | ROB is full (per thread or total) |
| `rob_is_empty` | 1 | ROB is empty |

#### 3.3.5 IEW/Dispatch → IQ Interface

##### IEW → IQ (insert / commit / wake)
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid` | 1 | Insert instruction into IQ |
| `iq_insert_inst` | DynInstWidth | Instruction to insert |
| `iq_insert_non_spec` | 1 | Insert as non-speculative |
| `iq_insert_barrier` | 1 | Insert memory/write barrier |
| `iq_wakeup_valid` | 1 | Wake up dependents |
| `iq_wakeup_inst` | DynInstWidth | Completed (producer) instruction |
| `iq_commit_seqnum` | SeqNumWidth | Commit up to this seqNum |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit for |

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

#### 3.3.6 IQ Internal Scoreboard

In gem5, the IQ maintains its **own internal scoreboard** (`regScoreboard` in
[inst_queue.hh](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)), separate
from the main Scoreboard (Section 2.12). The IQ's internal scoreboard is a
secondary tracking structure that mirrors the main Scoreboard but is maintained
locally within the IQ:

- **Set `false`** when a producer is added to the IQ
  ([inst_queue.cc:L1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531)).
- **Set `true`** when writeback wakes dependents
  ([inst_queue.cc:L1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168)).
- **Queried** when adding consumers to the dependency graph — if a source
  register has become ready between dispatch and IQ insertion, the consumer
  is immediately marked ready instead of being added to the dependency graph
  ([inst_queue.cc:L1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1475)).

> **ISA Note:** Both the main Scoreboard and the IQ internal scoreboard
> respect `isAlwaysReady()` semantics, which can be overridden per-ISA. On
> ARM, certain `MiscRegClass` registers (e.g., read-only ID registers like
> `ID_PFR0_EL1`) are **non-serializing** (`isAlwaysReady() == false`) despite
> being in a non-renameable register class (see `.serializing(false)`
> declarations at [misc.cc:5573+](file:///home/cp/gem5/src/arch/arm/regs/misc.cc#L5573)).
> These registers are tracked in the scoreboard
> and dependency graph like renameable registers. A hardware implementation
> must ensure the scoreboard logic correctly handles the ISA-specific
> `isAlwaysReady()` classification.

For the hardware-friendly design, this internal scoreboard is updated by
**two independent sources**:
1. **Writeback** sets entries to `true` (same timing as the main Scoreboard
   `setReg`).
2. **Dispatch** clears entries to `false` when a producer instruction is
   inserted into the IQ (same timing as the instruction entering the scheduler).

Because the clear happens at dispatch time (not at rename time like the main
Scoreboard), the IQ scoreboard is **not** a pure read-only shadow. A hardware
implementation must provide the dispatch path with its own write port or
combined update mechanism.

##### IQ Internal Scoreboard Signals
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_sb_set_valid` | 1 | Mark register as ready (from writeback) |
| `iq_sb_set_phys_reg` | PhysRegIdWidth | Physical register to mark ready |
| `iq_sb_unset_valid` | 1 | Mark register as not ready (from dispatch) |
| `iq_sb_unset_phys_reg` | PhysRegIdWidth | Physical register to mark not ready |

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
| `fu_alloc_busy` | 1 | No compatible FU available |
| `fu_op_latency` | LatencyWidth | Operation latency for allocated FU |

#### 3.3.8 IEW/Dispatch → LSQ Interface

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

#### 3.3.10 IEW/Writeback → Scoreboard Interface

##### IEW → Scoreboard (set ready)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_set_req_valid` | 1 | Mark register as ready |
| `sb_set_phys_reg` | PhysRegIdWidth | Physical register to set ready |

#### 3.3.11 IEW/Execute → PhysRegFile Interface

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

#### 3.3.12 Commit ↔ ROB Interface

##### Commit → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid` | 1 | Request to insert instruction |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst` | DynInstWidth | Instruction to insert |
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_req` | 1 | Retire head instruction |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |
| `rob_find_req` | 1 | Find instruction by seqNum |
| `rob_find_seqnum` | SeqNumWidth | Sequence number to find |

##### ROB → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack` | 1 | Insertion acknowledged |
| `rob_head_inst` | DynInstWidth | Head instruction data |
| `rob_head_ready` | 1 | Head instruction ready to commit |
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty) |
| `rob_retire_ack` | 1 | Retire acknowledged |
| `rob_squash_ack` | 1 | Squash completed |
| `rob_find_inst` | DynInstWidth | Found instruction |
| `rob_can_commit` | 1 | Some head is committable |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries (per thread) |

#### 3.3.13 Commit ↔ RenameMap Interface

##### Commit → RenameMap (update committed mapping)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_map_set_req_valid` | 1 | Set committed mapping |
| `cmt_map_arch_reg` | RegIdWidth | Architectural register |
| `cmt_map_phys_reg` | PhysRegIdWidth | Physical register (committed mapping) |

##### RenameMap → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_map_set_ack` | 1 | Set mapping acknowledged |

#### 3.3.14 Commit ↔ FreeList Interface

##### Commit → FreeList (reclaim)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fl_free_req_valid` | 1 | Free a physical register |
| `cmt_fl_free_phys_reg` | PhysRegIdWidth | Physical register to reclaim |

The FreeList → Commit response uses the same `fl_alloc_resp_valid` channel,
but Commit only drives the free path.

#### 3.3.15 IQ ↔ MemDepUnit Interface

##### IQ → MemDepUnit (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction |
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative memory instruction |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction |
| `mdu_ready_query_req` | 1 | Query if instruction is ready (deps resolved) |
| `mdu_ready_query_inst` | DynInstWidth | Instruction to query |

##### MemDepUnit → IQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_ready_resp` | 1 | Instruction is ready (all memory deps satisfied) |
| `mdu_violation` | 1 | Memory ordering violation detected |

#### 3.3.16 IEW → BAC (Frontend Redirect)

##### IEW → BAC (via Backward Control Bus)
| Signal | Width | Description |
|--------|-------|-------------|
| `redirect_valid` | 1 | Frontend redirect required |
| `redirect_pc` | AddrWidth | New PC to fetch from |
| `redirect_thread` | ThreadIdWidth | Thread to redirect |

---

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

## 4. Conversion Mapping: gem5 Function Calls → Hardware Signal Interfaces

This section explicitly maps each gem5 function-call-based interface to its
hardware signal counterpart, with full signal-level detail.

### 4.1 Rename Stage — RenameMap Interface

#### `renameMap->rename(arch_reg)` → returns `{newPhys, prevPhys}`

Source: [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc), [rename_map.hh:L114](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L114)

Note: In gem5's software implementation, `SimpleRenameMap::rename()` internally
calls `freeList->getReg()` to allocate a new physical register
(see [rename_map.cc:L91](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L91)).
In this hardware-friendly spec, the FreeList allocation is modeled as a
separate interface (Section 4.2), but the `rename()` response implicitly
depends on the FreeList having provided a register. The hardware
implementation should ensure the FreeList allocation completes before the
RenameMap update.

**Request (Rename → RenameMap):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_req_valid` | 1 | Request a rename operation |
| `rmap_rename_arch_reg` | RegIdWidth | Architectural register to rename (class + index) |

**Response (RenameMap → Rename):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_resp_valid` | 1 | Rename result valid |
| `rmap_rename_new_phys_reg` | PhysRegIdWidth | Newly allocated physical register (see 3.4.17 for sub-fields) |
| `rmap_rename_prev_phys_reg` | PhysRegIdWidth | Previous physical register that arch reg mapped to |

#### `renameMap->lookup(arch_reg)` → returns `phys_reg`

Source: [rename_map.hh:L121](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L121)

**Request (Rename → RenameMap):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_lookup_req_valid` | 1 | Request a lookup operation |
| `rmap_lookup_arch_reg` | RegIdWidth | Architectural register to look up |

**Response (RenameMap → Rename):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_lookup_resp_valid` | 1 | Lookup result valid |
| `rmap_lookup_phys_reg` | PhysRegIdWidth | Current physical register for the arch register (see 3.4.17) |

#### `renameMap->setEntry(arch_reg, phys_reg)`

Source: [rename_map.hh:L135](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L135). Used by both Rename (squash recovery) and Commit (commit update).

**Request (Stage → RenameMap):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_set_req_valid` | 1 | Request to set a mapping |
| `rmap_set_arch_reg` | RegIdWidth | Architectural register to remap |
| `rmap_set_phys_reg` | PhysRegIdWidth | Physical register to map to |

**Response (RenameMap → Stage):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_set_resp_done` | 1 | Set mapping acknowledged (writes are posted) |

### 4.2 Rename Stage — FreeList Interface

#### `freeList->getReg(reg_class)` → returns `phys_reg`

Source: [free_list.hh:L162](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L162)

> **Note on gem5 vs HW interface:** In gem5, `SimpleRenameMap::rename()`
> calls `SimpleFreeList::getReg()` (no parameter) because each
> `SimpleRenameMap` already holds a `SimpleFreeList*` for a single register
> class (see [rename_map.hh:86](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L86)
> and [rename_map.cc:91](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L91)).
> The `UnifiedFreeList::getReg(RegClassType)` at free_list.hh:L162 is the
> unified interface that dispatches to the correct per-class `SimpleFreeList`.
> This hardware-friendly spec uses the `UnifiedFreeList`-style interface
> (with explicit `reg_class` parameter) because the HW FreeList needs to
> know which class to allocate from in a single request.

**Request (Rename → FreeList):**

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_req_valid` | 1 | Request physical register allocation |
| `fl_alloc_reg_class` | RegClassWidth | Register class (Int, Float, Vec, VecElem, VecPred, Mat, CC) |

> **Note:** `MiscRegClass` is **not** a valid value for `fl_alloc_reg_class`. The `UnifiedFreeList::freeLists` array is declared as `std::array<SimpleFreeList, CCRegClass + 1>` ([free_list.hh:132](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L132)), which covers indices 0 through `CCRegClass` only. `MiscRegClass` (value 7) is beyond this range — accessing `freeLists[MiscRegClass]` would be an out-of-bounds access. Furthermore, `MiscRegClass` is non-renameable ([reg_class.hh:143](file:///home/cp/gem5/src/cpu/reg_class.hh#L143)) and uses a fixed architectural-to-physical mapping, so FreeList allocation is never needed for misc registers.

**Response (FreeList → Rename):**

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_resp_valid` | 1 | Allocation result valid |
| `fl_alloc_phys_reg` | PhysRegIdWidth | Allocated physical register (see 3.4.17) |
| `fl_alloc_empty` | 1 | Free list is empty (allocation failed) |

#### `freeList->addReg(phys_reg)`

Source: [free_list.hh:L174](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L174) (UnifiedFreeList);
also [free_list.hh:L83](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L83) (SimpleFreeList).
Used by Commit (via `doneSeqNum`) to reclaim registers.

> **Note on SMT safety:** In gem5, registers freed during squash are placed in
> a `freeingInProgress` list rather than returned immediately to the FreeList.
> This avoids ownership hazards when another thread could allocate the same
> physical register before the squashed instruction has been fully drained from
> the pipeline. A hardware implementation may need a similar delayed-free
> mechanism for multi-threaded designs.

**Request (Commit → FreeList):**

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fl_free_req_valid` | 1 | Free a physical register (return to free list) |
| `cmt_fl_free_phys_reg` | PhysRegIdWidth | Physical register to reclaim |

### 4.3 Rename Stage — Scoreboard Interface

#### `scoreboard->unsetReg(phys_reg)`

Source: [scoreboard.hh:L132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132). Called at Rename to mark a destination register as busy.

**Request (Rename → Scoreboard):**

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_unset_req_valid` | 1 | Mark register as busy (not ready) |
| `sb_unset_phys_reg` | PhysRegIdWidth | Physical register to mark busy (see 3.4.17) |

#### `scoreboard->setReg(phys_reg)`

Source: [scoreboard.hh:L112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112). Called at Writeback to mark a register as ready, and also by Rename during squash recovery (see [rename.cc:L976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976)) to restore the readiness of speculative registers that are being un-squashed.

**Request (IEW/Writeback → Scoreboard):**

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_set_req_valid` | 1 | Mark register as ready |
| `sb_set_phys_reg` | PhysRegIdWidth | Physical register to mark ready (see 3.4.17) |

**Request (Rename/Squash-Recovery → Scoreboard):**

> **HW Deviation Note:** In the gem5 C++ code [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976),
> squash recovery uses the same `scoreboard->setReg()` call — there is no
> separate function. This hardware spec introduces a dedicated signal pair
> (`sb_set_squash_*`) to make timing explicit: squash-recovery `setReg` must
> be processed separately from writeback `setReg` to avoid structural hazards
> on the scoreboard write port.

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_set_squash_req_valid` | 1 | Mark register as ready (squash recovery) |
| `sb_set_squash_phys_reg` | PhysRegIdWidth | Physical register to mark ready during squash recovery |

#### `scoreboard->getReg(phys_reg)` → returns `bool`

Source: [scoreboard.hh:L95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95). Called by Rename (source readiness check). The IQ uses its own internal scoreboard (see Section 3.3.6) rather than querying the main Scoreboard.

**Request (Stage → Scoreboard):**

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_req_valid` | 1 | Query register readiness |
| `sb_query_phys_reg` | PhysRegIdWidth | Physical register to check |

**Response (Scoreboard → Stage):**

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_ready` | 1 | Register is ready (1) or busy (0) |

### 4.4 Rename Stage — ROB Interface (Structural Hazard Check)

In gem5, Rename calls `rob->numFreeEntries()` to check structural hazards but
does not insert into the ROB. `rob->insertInst()` is called from the Commit
stage; for the hardware-friendly mapping see Section 4.9.

#### `rob->numFreeEntries(tid)` → returns `unsigned`

Source: [rob.hh:L175](file:///home/cp/gem5/src/cpu/o3/rob.hh#L175)

**Response (ROB → Rename, via backward control bus):**

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Number of free ROB entries per thread |

### 4.5 IEW Stage — Instruction Queue Interface

#### `instQueue->insert(inst)`

Source: [inst_queue.hh:L277](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L277)

**Request (IEW/Dispatch → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid` | 1 | Insert instruction into IQ |
| `iq_insert_inst` | DynInstWidth | Instruction data (see 3.4.7 for sub-field breakdown) |

**Response (IQ → IEW):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_ack` | 1 | Insertion acknowledged |
| `iq_insert_full` | 1 | IQ is full (insertion rejected) |

#### `instQueue->insertNonSpec(inst)`

Source: [inst_queue.hh:L280](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L280)

**Request (IEW/Dispatch → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_non_spec_valid` | 1 | Insert as non-speculative (serialized behind all prior insts) |
| `iq_insert_non_spec_inst` | DynInstWidth | Instruction data (see 3.4.7) |

#### `instQueue->insertBarrier(inst)`

Source: [inst_queue.hh:L285](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L285)

**Request (IEW/Dispatch → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_barrier_valid` | 1 | Insert as memory/write barrier (serialized, blocks younger insts) |
| `iq_insert_barrier_inst` | DynInstWidth | Barrier instruction data (see 3.4.7) |

#### `instQueue->recordProducer(inst)`

Source: [inst_queue.hh:L307](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L307)

Used for NOPs that bypass IQ insertion. Calls `addToProducers()` ([inst_queue.cc:1500](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1500)), which iterates over `numDestRegs()`. In practice, gem5 NOPs have `numDestRegs() == 0`, so the loop never executes — this call is effectively a no-op (a safety measure). NOPs are marked issued/executed/can-commit immediately at dispatch (see Section 2.6) and never go through the writeback path, so they never trigger `wakeDependents()` or `scoreboard->setReg()`.

> **Note:** If a NOP-like instruction with destination registers (`numDestRegs() > 0`) were introduced, the current dispatch bypass path would need modification — the instruction would need to go through the writeback path to call `wakeDependents()` and `scoreboard->setReg()`, otherwise any consumer waiting on the NOP's destination register would deadlock.

**Request (IEW/Dispatch → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_record_producer_valid` | 1 | Register as producer (NOP bypass — no IQ scheduling insertion) |
| `iq_record_producer_inst` | DynInstWidth | NOP instruction data (dest regs only needed; see 3.4.7) |

#### `instQueue->wakeDependents(inst)` → returns `count`

Source: [inst_queue.hh:L332](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L332)

**Request (IEW/Writeback → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_wakeup_valid` | 1 | Wake up dependents of this completing instruction |
| `iq_wakeup_inst` | DynInstWidth | Completed instruction (see 3.4.8 for sub-field breakdown) |

**Response (IQ → IEW):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_wake_count` | log2(MaxWidth+1) | Number of dependents woken this cycle |

#### `instQueue->scheduleReadyInsts()`

Source: [inst_queue.hh:L320](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L320)

**Response (IQ → IEW, issued instructions):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_issue_valid[MaxWidth]` | MaxWidth | Per-issue-slot valid |
| `iq_issue_insts[MaxWidth]` | DynInstWidth | Issued instructions (see 3.4.9 for sub-field breakdown) |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions |

**Response (IQ → IEW, status):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_has_ready` | 1 | At least one ready instruction exists |
| `iq_free_entries[MaxThreads]` | log2(IQSize+1) | Available IQ entries per thread |
| `iq_deferred_mem_valid` | 1 | Deferred memory instruction now ready |
| `iq_deferred_mem_inst` | DynInstWidth | Deferred mem instruction (see 3.4.10) |
| `iq_blocked_mem_valid` | 1 | Blocked memory instruction now ready |
| `iq_blocked_mem_inst` | DynInstWidth | Blocked mem instruction (see 3.4.10) |

#### `instQueue->commit(seqNum, tid)`

Source: [inst_queue.hh:L329](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L329)

**Request (Commit → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_commit_seqnum` | SeqNumWidth | Commit all committed instructions up to this seqNum |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit from |

### 4.6 IEW Stage — LSQ Interface

#### `lsq->insertLoad(inst)` / `lsq->insertStore(inst)`

Source: [inst_queue dispatch path in iew.cc]

**Request (IEW/Dispatch → LSQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` | 1 | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Load instruction (see 3.4.11) |
| `lsq_insert_store_valid` | 1 | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Store instruction (see 3.4.11) |

**Response (LSQ → IEW):**

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_ack` | 1 | Insertion acknowledged per instruction |
| `lsq_insert_full` | 1 | LSQ full (insertion rejected) |
| `lsq_free_lq_entries[MaxThreads]` | log2(LQSize+1) | Available LQ entries |
| `lsq_free_sq_entries[MaxThreads]` | log2(SQSize+1) | Available SQ entries |

#### `lsq->executeLoad(inst)` → returns `Fault` / `lsq->executeStore(inst)` → returns `Fault`

Source: [lsq.hh], called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)

**Request (IEW → LSQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_execute_req_valid` | 1 | Request load/store execution |
| `lsq_execute_is_load` | 1 | 1=Load, 0=Store |
| `lsq_execute_inst` | DynInstWidth | Instruction to execute (see 3.4.12 for sub-field breakdown) |

**Response (LSQ → IEW):**

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_execute_resp_valid` | 1 | Execute result valid |
| `lsq_execute_fault` | FaultWidth | Fault from memory access (see 3.4.17 for sub-fields) |
| `lsq_execute_result` | DataWidth | Load result data (loads only) |
| `lsq_forwarding_data` | DataWidth | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | Forwarding data is valid (happened this access) |
| `lsq_store_violation` | 1 | Memory ordering violation detected |

#### `lsq->writebackStores()`

Source: Called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc) during tick

**Request (Commit/IEW → LSQ → D-Cache):**

| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_writeback_req` | 1 | Request store writeback to D-cache |
| `lsq_writeback_addr` | AddrWidth | Store address |
| `lsq_writeback_data` | DataWidth | Store data |
| `lsq_writeback_size` | SizeWidth | Store size in bytes |

### 4.7 IQ → FUPool Interface

#### `fuPool->getUnit(opClass)` → returns `fu_idx`

Source: [fu_pool.hh]

**Request (IQ → FUPool):**

| Signal | Width | Description |
|--------|-------|-------------|
| `fu_alloc_req_valid` | 1 | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | Operation class needed (IntAlu, IntMult, FloatAdd, etc.) |

**Response (FUPool → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `fu_alloc_resp_valid` | 1 | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | Allocated FU index |
| `fu_alloc_busy` | 1 | No compatible FU available (0=allocated, 1=business) |
| `fu_op_latency` | LatencyWidth | Operation latency in cycles for the allocated FU |

#### `fuPool->freeUnitNextCycle(fu_idx)`

Source: [fu_pool.hh]

**Request (IQ → FUPool):**

| Signal | Width | Description |
|--------|-------|-------------|
| `fu_free_req_valid` | 1 | Free a functional unit |
| `fu_free_fu_idx` | FUIdxWidth | FU index to free |
| `fu_free_next_cycle` | 1 | Free begins next cycle (accommodates pipelined FU) |

### 4.8 Execute → PhysRegFile Interface

#### `regFile->getReg(phys_reg)` → returns `RegVal`

Source: [regfile.hh:L173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173)

**Request (Execute → Register File, one port per source operand):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rf_read_req_valid[i]` | 1 | Read request for source operand i |
| `rf_read_phys_reg[i]` | PhysRegIdWidth | Physical register to read (see 3.4.17) |

**Response (Register File → Execute):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rf_read_data[i]` | DataWidth | Register data value |

#### `regFile->setReg(phys_reg, val)`

Source: [regfile.hh:L263](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263)

**Request (Execute/Writeback → Register File, one port per dest operand):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rf_write_req_valid` | 1 | Write request valid |
| `rf_write_phys_reg` | PhysRegIdWidth | Destination physical register |
| `rf_write_data` | DataWidth | Data to write |
| `rf_write_reg_class` | RegClassWidth | Register class (for multi-class register file banking) |

Note: Architectural register state is maintained implicitly: the RenameMap
tracks arch→phys mappings, and the PhysRegFile contains the actual data values.
Commit updates RenameMap (via `setEntry()`) to point to the committed physical
register and signals `doneSeqNum` to the Rename stage, which reclaims the old
physical register (via `freeList->addReg()`). There is no explicit `getArchReg`/
`setArchReg` call in gem5 commit.

### 4.9 Commit Stage — ROB Interface

#### `rob->insertInst(inst)`

Source: [rob.hh:L117](file:///home/cp/gem5/src/cpu/o3/rob.hh#L117), called from
[commit.cc:L1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314).

**Request (Commit → ROB):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid` | 1 | Request to insert instruction into ROB |
| `rob_insert_inst` | DynInstWidth | Instruction data (see 3.4.16 for sub-field breakdown) |

**Response (ROB → Commit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack` | 1 | Insertion acknowledged |

#### `rob->readHeadInst(tid)` → returns `inst` + `rob->isHeadReady(tid)` → returns `bool`

Source: [rob.hh:L129](file:///home/cp/gem5/src/cpu/o3/rob.hh#L129), [rob.hh:L160](file:///home/cp/gem5/src/cpu/o3/rob.hh#L160)

**Request (Commit → ROB):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID to read |

**Response (ROB → Commit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty for thread) |
| `rob_head_ready` | 1 | Head instruction is ready to commit |
| `rob_head_inst` | DynInstWidth | Head instruction data (see 3.4.15 for sub-field breakdown) |

#### `rob->retireHead(tid)`

Source: [rob.hh:L154](file:///home/cp/gem5/src/cpu/o3/rob.hh#L154)

**Request (Commit → ROB):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_retire_req` | 1 | Retire head instruction |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |

**Response (ROB → Commit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_retire_ack` | 1 | Retire acknowledged |

#### `rob->squash(seqNum, tid)`

Source: [rob.hh] (squash method)

**Request (Commit → ROB):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all instructions younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |

**Response (ROB → Commit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_ack` | 1 | Squash completed |

### 4.10 MemDepUnit Interface

#### `memDepUnit->insert(inst)`

Source: [mem_dep_unit.hh:L124](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L124)

**Request (IEW/Dispatch → MemDepUnit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction (see 3.4.13 for sub-field breakdown) |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction (see 3.4.13) |

#### `memDepUnit->insertNonSpec(inst)` / `memDepUnit->insertBarrier(inst)`

Source: [mem_dep_unit.hh:L127](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L127),
[mem_dep_unit.hh:L130](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L130)

**Request (IEW/Dispatch → MemDepUnit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative instruction (see 3.4.13) |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction (see 3.4.13) |

#### `memDepUnit->regsReady(inst)` → returns `void`

Source: [mem_dep_unit.hh:L133](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L133)

**Request (IQ → MemDepUnit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_ready_query_req` | 1 | Query if memory instruction is ready |
| `mdu_ready_query_inst` | DynInstWidth | Instruction to query (see 3.4.14 for sub-field breakdown) |

**Response (MemDepUnit → IQ):**

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_ready_resp` | 1 | Instruction is ready (all memory deps satisfied) |

#### Violation Detection

Source: [mem_dep_unit.hh]

**Response (MemDepUnit → LSQ/Commit):**

| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_violation` | 1 | Memory ordering violation detected |

---

## 5. Pipeline Timing Model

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
