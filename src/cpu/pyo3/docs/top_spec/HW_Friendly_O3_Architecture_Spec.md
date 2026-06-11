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
|                 Backward Control Bus           via Rename→ROB)  |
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
provides prediction results when queried by Fetch (which drives PC updates via
`bac->updatePC()`; see [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291)).
Processes squash signals to redirect the frontend.

> **Note on linked-list StorageManager:** In the hardware model, the frontend
> uses five instances of a unified linked-list `StorageManager` (see
> [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) Section 2.2):
> FTQ, hist_buf, cPred checkpoint, RAS checkpoint, and iPred checkpoint.
> A single `hist_idx` (allocated at `predict()` time) is the universal index
> across all five SRAMs. Squash is O(1) via `squash_to(tid, hist_idx)` —
> tail pointer update in one cycle, with a background FSM freeing entries
> over multiple cycles. Commit walks the hist_buf linked list from
> `head[tid]` in program order, processing up to `commitWidth` entries per
> cycle.

> **Note on BAC-to-Fetch communication:** In gem5, BAC declares a
> `TimeBuffer<FetchStruct>::wire toFetch` ([bac.hh:358](file:///home/cp/gem5/src/cpu/o3/bac.hh#L358)),
> but this wire is **never written to** in `bac.cc`. BAC communicates to Fetch
> **exclusively** through the FTQ (in decoupled mode) or through the backward
> bus via Fetch's `bacResteer()` (in coupled mode). The `toFetch` wire is dead
> code. A hardware implementation should use the FTQ as the sole BAC→Fetch
> communication channel.

> **Note on Fetch→BAC `updatePC()` — same-cycle combinational interface:**
> In gem5, Fetch calls `bac->updatePC(instruction, *next_pc, curFT)` at
> [fetch.cc:1291](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1291) for each
> pre-decoded instruction to advance the PC. This is **not** a registered
> inter-stage interface — it is a same-cycle combinational call within Fetch's
> pipeline stage. BAC's class comment ([bac.hh:64-90](file:///home/cp/gem5/src/cpu/o3/bac.hh#L64-L90))
> explicitly describes this as "the PC calculation part that is tightly coupled
> to the fetch stage." The call signature is:
> ```cpp
> bool updatePC(const DynInstPtr &inst, PCStateBase &fetch_pc, FetchTargetPtr &ft);
> ```
> Behavior:
> - **Non-branch:** Advances `fetch_pc` to the next instruction via
>   `inst->staticInst->advancePC(fetch_pc)`.
> - **Branch (coupled mode):** Calls `bpu->predict()` for a live prediction,
>   sets `inst->setPredTarg()` and `inst->setPredTaken()`.
> - **Branch (decoupled mode):** Retrieves the already-made prediction from
>   the FTQ's `bpuHistory` via `updatePreDecode()` and reconciles it with the
>   actual predecoded instruction.
> - Returns `true` if a branch was predicted taken.
>
> In hardware, this combinational interface lives within the Fetch stage boundary.
> The BPU lookup and PC update logic are part of Fetch's combinational datapath,
> not a separate registered pipeline stage. A hardware implementation should
> treat this as internal Fetch-stage logic, not as an inter-stage signal bundle.

> **Note on BAC thread statuses:** BAC has its own `ThreadStatus` enum at
> [bac.hh:106-115](file:///home/cp/gem5/src/cpu/o3/bac.hh#L106-L115):
> `Idle`, `Running`, `Squashing`, `Blocked`, `FTQFull`, `FTQLocked`,
> `ThreadStatusMax` (sentinel for stat iteration, not used in pipeline control).
> The `FTQFull` and `FTQLocked` states are specific to the decoupled frontend
> and signal FTQ back-pressure to the BAC prediction logic. `FTQFull` is set
> when the FTQ cannot accept more entries
> ([bac.cc:443,753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L443));
> `FTQLocked` is triggered when BAC's pre-decode logic detects a complex
> instruction that requires FTQ locking — either a branch type mismatch between
> BPU prediction and the pre-decoded instruction
> ([bac.cc:808-820](file:///home/cp/gem5/src/cpu/o3/bac.cc#L808-L820)), or a
> multi-branch microcoded instruction
> ([bac.cc:833-846](file:///home/cp/gem5/src/cpu/o3/bac.cc#L833-L846)). In both
> cases, `squashBpuHistories()` is called before `ftq->lock(tid)`. Note that
> these lines call `ftq->lock(tid)` which sets the **FTQ's internal locked
> state**; BAC detects this on the next `checkSignalsAndUpdate()` call and sets
> its own `bacStatus[tid] = FTQLocked` at
> [bac.cc:413](file:///home/cp/gem5/src/cpu/o3/bac.cc#L413). The FTQ is
> unlocked when BAC is reset via a `bacResteer()` call from Fetch. `Blocked`
> is used when the thread is stalled (e.g., by BPU stalls or pipeline
> backpressure).

### 2.2 FTQ — Fetch Target Queue
**Function:** Per-thread queue holding predicted fetch targets (start PC, end PC,
predicted target, branch flags). Decouples branch prediction from instruction
fetch. Supports squash, lock, and invalidate operations.

> **Note on linked-list StorageManager:** In the hardware model, the FTQ is one
> of five `StorageManager` instances in the frontend (see
> [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) Section 2.1).
> Each FTQ entry carries a `bpred_hist` field — the `hist_idx` that links to
> the corresponding hist_buf entry and sub-predictor checkpoints. Squash is
> O(1) via `squash_to(tid, hist_idx)` — tail pointer update in one cycle,
> with a background FSM freeing entries over multiple cycles.

> **Note on `popHead()` failure semantics:** The FTQ's `popHead()` method at
> [ftq.cc:237-265](file:///home/cp/gem5/src/cpu/o3/ftq.cc#L237-L265) can fail
> (return `false`) in two cases:
> 1. **`bpuHistory` not null** (lines 241-246): The head FetchTarget still has
>    an attached BPU history entry. The FTQ transitions to `Invalid` state and
>    returns `false` **without** removing the FT from the queue (early return).
> 2. **FTQ in `Locked` state** (lines 254-259): The FTQ is locked by a complex
>    instruction resteer. The FTQ transitions to `Invalid` state and returns
>    `false`, but **does** pop the FT (execution falls through to `pop_front()`).
>
> In both cases, the caller (Fetch at [fetch.cc:1340-1381](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1340-L1381))
> sets `mispredict = true`, which triggers `bacResteer()` to squash the FTQ
> and redirect BAC. A hardware implementation must handle both failure paths:
> the `bpuHistory` case leaves the stale FT at the head (requiring a full
> invalidation), while the `Locked` case removes the FT but still requires
> a squash to recover predictor state.

### 2.3 Fetch
**Function:** Consumes FTQ entries (decoupled) or PCs (coupled). Accesses the
I-cache and ITLB to fetch instruction bytes. Pre-decodes instructions, creates
dynamic instruction entries, and assigns sequence numbers. Manages SMT fetch
policies.

> **Note on SMT fetch policies:** gem5 supports four `SMTFetchPolicy` modes
> (defined in [SMT.py:42-43](file:///home/cp/gem5/src/cpu/o3/SMT.py#L42-L43)):
> `RoundRobin` (default), `Branch` (favor thread with fewest branches —
> **unimplemented** in gem5, panics at [fetch.cc:1569](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1569)),
> `IQCount` (favor thread with fewest IQ entries), and `LSQCount` (favor
> thread with fewest LSQ entries). The policy selects which thread to fetch
> from on each cycle via a thread priority function at
> [fetch.cc:1443-1454](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1443-L1454).
> A hardware implementation should support at least `RoundRobin` and make the
> fetch policy configurable. See Section 6.3 for additional SMT resource
> sharing policies.

### 2.4 Decode
**Function:** Receives fetched instructions, performs lightweight decode, detects
early control mispredictions. Passes serialization-flagged instructions
through to Rename — `SerializeBefore`/`SerializeAfter` are ISA-level flags
on the `StaticInst` (immutable), so Decode does not need to modify them;
Rename detects them via `inst->isSerializeBefore()` and handles all
serialization logic (see Section 2.5).
Forwards instructions to Rename.

> **Note on delay-slot infrastructure (dead code):** The Decode stage declares
> delay-slot variables `bdelayDoneSeqNum` ([decode.hh:291](file:///home/cp/gem5/src/cpu/o3/decode.hh#L291)),
> `squashInst` ([decode.hh:294](file:///home/cp/gem5/src/cpu/o3/decode.hh#L294)),
> and `squashAfterDelaySlot` ([decode.hh:300](file:///home/cp/gem5/src/cpu/o3/decode.hh#L300))
> that are initialized in the constructor but **never read or written** in
> `decode.cc`. This is legacy MIPS infrastructure. A hardware implementation
> targeting a non-delay-slot ISA should omit this state entirely. (The
> `squashInst` member variable should not be confused with the
> `DecodeComm.squashInst` communication struct field at [comm.hh:129](file:///home/cp/gem5/src/cpu/o3/comm.hh#L129),
> which IS used.)

### 2.5 Rename
**Function:** Renames architectural registers to physical registers. Allocates
physical destination registers from the FreeList, looks up source registers in
the RenameMap. Checks structural hazards (ROB/IQ/LQ/SQ capacities). Maintains
rename history for squash/commit recovery. Handles serializing instructions.

> **Note on `SerializeStall` state:** When Rename encounters a `SerializeBefore`
> instruction, it enters the `SerializeStall` thread status
> ([rename.hh:106](file:///home/cp/gem5/src/cpu/o3/rename.hh#L106)) and stalls
> until the ROB is empty (signaled by `bc_rob_empty` on the backward bus). This
> ensures no other in-flight instructions exist when the serializing instruction
> proceeds. The `SerializeBefore` condition is triggered by: (1) instructions
> that explicitly require serialization (e.g., `mbar`, `sync`), (2) WAW hazards
> on non-serializing fixed-mapping registers (see Section 3.3.1 note on WAW
> hazard detection). The `SerializeAfter` condition is triggered by instructions
> that must not allow younger instructions to execute until they commit (e.g.,
> writes to serializing control registers); these pass through Rename but are
> marked so that younger instructions are held until the serializing instruction
> commits. A hardware implementation should provide a `bc_rename_serialize_stall`
> signal (or equivalent) that gates Rename's output while in `SerializeStall`,
> preventing any instructions from being emitted until the ROB drains. This
> signal is **optional** — a minimal implementation can use `bc_rename_block`
> alone (see the Rename block spec, Section 3.2.3, for the classification
> rationale).
>
> **HW Implementation Note on `SerializeAfter`:** Unlike `SerializeBefore`
> (which stalls in Rename), `SerializeAfter` instructions pass through the
> pipeline but prevent younger instructions from executing until they commit.
> A hardware implementation needs: (1) a `serialize_after` flag in the ROB entry
> for the serializing instruction, (2) a `bc_serialize_after_active` signal from
> Commit to IEW (asserted while a `SerializeAfter` instruction is in-flight but
> not yet committed), and (3) IQ logic to hold younger instructions in the
> not-ready state until the signal is deasserted. When the `SerializeAfter`
> instruction commits, Commit deasserts the signal and the IQ releases the
> held instructions for scheduling. The `bc_serialize_after_active` signal is
> defined in the Rename section of the backward control bus (Section 3.2.1) because
> it is grouped with other Commit→Rename signals; it is produced by Commit and
> consumed by IQ.
>
> **Note on gem5's `SerializeAfter` handling (different from this spec):**
> In gem5, `SerializeAfter` is **not** handled via a Commit→IQ signal. Instead,
> when Rename encounters a `SerializeAfter` instruction, it calls
> `serializeAfter()` at [rename.cc:733-741](file:///home/cp/gem5/src/cpu/o3/rename.cc#L733-L741),
> which marks the **next instruction** in the rename queue as `SerializeBefore`
> via `inst_list.front()->setSerializeBefore()` at
> [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465).
> This converts the `SerializeAfter` into a `SerializeBefore` on the subsequent
> instruction, which then causes Rename to enter `SerializeStall`. Earlier
> stages are indirectly stalled through `renameBlock`. This spec's
> `bc_serialize_after_active` deviation avoids the need to mark the next
> instruction and allows younger instructions to remain in the IQ (ready to
> issue immediately once the serializing instruction commits), rather than
> stalling the entire pipeline in Rename.
>
> **Note on gem5's `serializeOnNextInst` edge case:** In gem5, when a
> `SerializeAfter` instruction is the **last** instruction in the current rename
> batch, there is no "next instruction" to mark as `SerializeBefore`. gem5
> handles this via a per-thread flag `serializeOnNextInst[tid]`
> ([rename.cc:614-621](file:///home/cp/gem5/src/cpu/o3/rename.cc#L614-L621)):
> when the rename batch is empty at the time `serializeAfter()` is called
> ([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)),
> the flag is set to `true` and persists across cycles. At the start of each
> subsequent rename cycle, the flag is re-evaluated: (a) if the ROB is already
> empty and `instsInProgress == 0`, the flag is cleared (serialization
> unnecessary); (b) if new instructions are available, the first one is tagged
> as `SerializeBefore`; (c) otherwise the flag persists. This flag is cleared
> during thread squash/recovery. A hardware implementation using gem5's
> `SerializeBefore`-conversion approach must replicate this edge-case handling.
> The spec's `bc_serialize_after_active` deviation eliminates the need for this
> flag entirely.
>
> **HW Implementation Note on `SerializeStall`:** A hardware implementation
> requires: (1) a per-thread `rename_serialize_stall` state register in Rename,
> (2) a consumer of `bc_rob_empty` (see Section 2.7 for the four-way
> conjunction definition), (3) a consumer of `instsInProgress[tid]`
> (a Rename-local counter — see note below), (4) a holding register for the
> serializing instruction, and (5) a mechanism to re-queue the instruction after
> the ROB drains. The stall-persistence condition at
> [rename.cc:1295-1296](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1295-L1296)
> is: `renameStatus[tid] == SerializeStall && (!emptyROB[tid] || instsInProgress[tid])`.
> This means Rename **keeps stalling** as long as either the ROB is non-empty OR
> there are still in-flight instructions (dispatched but not yet reflected in
> ROB/IQ/LSQ occupancy counts). The stall is released only when **both** the ROB
> is drained **and** `instsInProgress[tid] == 0`.
>
> **Important:** `instsInProgress[tid]` is a Rename-local counter
> ([rename.hh:378-388](file:///home/cp/gem5/src/cpu/o3/rename.hh#L378-L388)),
> NOT part of the `bc_rob_empty` backward bus signal. It tracks instructions that
> have been dispatched by Rename but are not yet visible in the ROB/IQ/LSQ
> occupancy counts (due to pipeline latency). A hardware implementation that uses
> combinational (same-cycle) occupancy readback (Section 4 timing recommendation)
> can eliminate this counter entirely, since the ROB/IQ/LSQ free-entry signals
> already reflect real-time occupancy.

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
  - **Barriers** (read/write) → IQ (via `instQueue.insertBarrier()`) which
    internally calls both `memDepUnit.insertBarrier()` and
    `insertNonSpec()` ([inst_queue.cc:748-753](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L748-L753)).
  - **Non-speculative non-memory ops** → IQ non-speculative
    (via `instQueue.insertNonSpec()`).
  - **NOPs** → Bypass IQ insertion. `instQueue.recordProducer()` is called as a safety measure, but in practice gem5 NOPs have `numDestRegs() == 0`, so the `addToProducers()` loop ([inst_queue.cc:1509](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1509)) never executes — the call is effectively a no-op. NOPs are marked issued/executed/can-commit immediately at dispatch, and since they bypass IQ insertion (`add_to_iq = false` at [iew.cc:1062](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1062)), they never go through the `writebackInsts()` path that calls `wakeDependents()` and `scoreboard->setReg()`.
  **ROB insertion (gem5 behavior):** In gem5, ROB entries are allocated by the
  **Commit** stage inside `Commit::getInsts()` ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)),
  which reads renamed instructions from the shared `renameQueue` TimeBuffer.
  Rename writes, and both IEW (for dispatch) and Commit (for ROB insertion)
  read from it.
  **This spec's deviation:** Rename inserts directly into the ROB
  (Section 3.3.4), eliminating the Commit-side read. See Section 3.3.4 for
  rationale.
- **Issue:** IQ schedules ready instructions to FUs. Tracks register dependencies
  via Scoreboard/DependencyGraph.
- **Execute:** Instructions execute on FUs. Memory ops access D-cache via LSQ.
- **Writeback:** Results written to PhysRegFile, Scoreboard updated, dependent
  instructions woken in IQ. Detects branch mispredicts and initiates squashes.

### 2.7 Commit
**Function:** Commits instructions in program order from the ROB head. Handles
precise exceptions, traps, interrupts by squashing younger instructions. Updates
architectural RenameMap at commit (via `setEntry()`). Directly reclaims old
physical registers to the FreeList via `cmt_fl_free_req` signals (see Section
3.3.14 for the full `freeingInProgress` protocol — this deviates from gem5
where Rename performs reclamation indirectly via `removeFromHistory()`).
Signals committed sequence number (`doneSeqNum`) to IEW, which initiates store
writeback to memory via `commitStores()` (see [iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494)).
Triggers pipeline squashes.

> **Note on `emptyROB` condition:** In gem5, the `emptyROB` signal
> ([commit.cc:886-887](file:///home/cp/gem5/src/cpu/o3/commit.cc#L886-L887)) is
> only asserted when **all four** of the following conditions hold:
> 1. `checkEmptyROB[tid]` is `true` (gating flag — see below)
> 2. `rob->isEmpty(tid)` — the ROB has no entries
> 3. `!iewStage->hasStoresToWB(tid)` — no stores are pending writeback to the
>    D-cache
> 4. `!committedStores[tid]` — no stores were committed this cycle
>    (the `committedStores[tid]` flag is set at
>    [commit.cc:1287-1288](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1287-L1288)
>    when a store or atomic instruction commits, and cleared at the start of
>    each tick at [commit.cc:613](file:///home/cp/gem5/src/cpu/o3/commit.cc#L613))
>
> This **four-way conjunction** ensures that the pipeline does not prematurely
> consider the thread "drained" while store data is still in flight to memory.
> The `committedStores[tid]` guard (condition 4) prevents a race where the ROB
> empties on the same cycle a store commits — without this guard, the `emptyROB`
> signal could fire before the store writeback is initiated. A hardware
> implementation must replicate all four conditions.
>
> The `checkEmptyROB[tid]` gating flag
> ([commit.cc:875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L875)) prevents
> stale `emptyROB` signals. It is set to `true` only when ROB entries change
> (`changedROBNumEntries[tid]`) **AND** the ROB is empty at that point
> ([commit.cc:868-875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L875)).
> It is cleared after the empty condition is evaluated. A hardware implementation
> should replicate this gating: the `emptyROB` signal should only be asserted on
> the cycle when a ROB entry change actually happens (commit or squash) and the
> ROB is empty at that point, not held high indefinitely once the ROB becomes
> empty.

### 2.8 ROB — Reorder Buffer
**Function:** Per-thread circular buffer holding all in-flight instructions in
program order. Tracks instruction status (issued, executed, ready-to-commit).
Handles squashing (removes younger instructions). Manages SMT partitioning.

> **Note on gem5 data structure:** In gem5, the ROB uses
> `std::list<DynInstPtr>` ([rob.hh:289](file:///home/cp/gem5/src/cpu/o3/rob.hh#L289)),
> not a hardware circular buffer. A hardware implementation should use a
> circular SRAM-based ring buffer with head/tail pointers.

> **ROB Entry Format:** The definitive ROB entry data structure with explicit
> field widths, write agents, and timing is defined in
> [ROB_Block_Spec.md](ROB_Block_Spec.md) Section 4.0 (Unified SRAM Entry
> Storage Format). That table is the single authoritative reference for ROB
> entry layout. The top-level spec's Sections 3.4.15 (read view) and 3.4.16
> (write view) describe the same entry from the perspective of the
> Commit↔ROB and Rename↔ROB interfaces respectively; the ROB block spec
> Section 4.0 consolidates both views with explicit bit widths. All block
> specs that reference ROB entry fields (Rename, Commit, IEW) must defer to
> the ROB block spec Section 4.0 for field definitions.

### 2.9 IQ — Instruction Queue
**Function:** Holds dispatched instructions awaiting operand readiness. Maintains
a dependency graph tracking producer-consumer relationships between physical
registers. Maintains an internal scoreboard (`regScoreboard`) — a separate structure from the main Scoreboard that receives the same update events — to track register readiness within the IQ — this avoids querying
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
> [rename.cc:969-975](file:///home/cp/gem5/src/cpu/o3/rename.cc#L969-L975)
> ("This is instead required for fixed mapping registers") is misleading — it
> conflates "fixed mapping" (non-renameable) with "non-serializing" (not
> always-ready). The actual `scoreboard->setReg()` call is at
> [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976). Only
> non-serializing fixed-mapping registers actually benefit from the `setReg`
> call.

Queried at rename (source readiness check) to determine if source operands
are already available. **Note:** the IQ maintains its own internal scoreboard
(see Section 3.3.6) for dependency tracking within the IQ; it does not
directly query the main Scoreboard.

### 2.13 RenameMap
**Function:** Maps architectural registers → physical registers. Per-thread
mapping. Supports `rename()` (allocate new physical reg and return old→new pair),
`lookup()` (find current mapping), and `setEntry()` (update mapping on commit
or squash recovery).

### 2.14 FreeList
**Function:** Queue of free physical registers per register class. `getReg()`
allocates (used by Rename), `addReg()` reclaims. In gem5, `addReg()` is called
by Rename's `removeFromHistory()` on commit and by the `freeingInProgress` drain
on squash completion; in this spec, Commit calls `addReg()` directly (see
Section 3.3.14).

### 2.15 PhysRegFile
**Function:** Stores actual data values for all physical registers. Organized
by register class (int, float, vector, vector-element, predicate, matrix, CC,
misc). The `MiscRegClass` (miscellaneous/control registers) is a special
non-renameable class — it has `PhysRegId` entries and a flat index range in
the scoreboard but no data storage `RegFile` in the `PhysRegFile`
([regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-L103) shows
only `std::vector<PhysRegId> miscRegIds` — no `RegFile miscRegFile`).
Misc registers use a fixed architectural-to-physical mapping
([rename_map.hh:237-241](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L237-L241))
and their actual data values live in the `ThreadContext` (CSR file), NOT in
the `PhysRegFile`. Misc register data is read/written via `ThreadContext` methods
(e.g., `readMiscReg()`, `setMiscReg()`) and is updated only at commit time via
`updateMiscRegs()`. A hardware implementation must provide a separate CSR
register file for misc register data, distinct from the PhysRegFile.
Provides read and write ports for execution units (for renameable register
classes only; misc register reads go through a separate CSR access path).

### 2.16 MemDepUnit — Memory Dependence Unit
**Function:** Predicts memory dependencies between loads and stores (Store Set
predictor). Tracks which memory instructions are safe to issue based on predicted
dependencies.

### 2.17 BPredUnit — Branch Predictor
**Function:** Predicts branch direction and target address. Updates prediction
history on resolution. Used by BAC stage.

> **Note on linked-list StorageManager:** In the hardware model, the BPU's
> speculative history is stored across four `StorageManager` instances:
> hist_buf (prediction metadata), cPred checkpoint (GHR snapshot), RAS
> checkpoint (tos/used), and iPred checkpoint (GHR+path_hist). All four
> share the same `hist_idx` index space. The BTB is a separate structure
> (not checkpointed). See [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md)
> Sections 2.1, 4.1, and 4.2.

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
| `ftq_seqnum` | FTSeqNumWidth | Fetch target sequence number (gem5: `FetchTarget::ftSeqNum` at [ftq.hh:100](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L100)) |
| `ftq_tid` | ThreadIdWidth | Thread ID (gem5: `FetchTarget::tid` at [ftq.hh:103](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L103)) |
| `ftq_start_pc` | PCStateWidth | Start PC of the basic block. **Note:** In gem5 this is `unique_ptr<PCStateBase>` at [ftq.hh:90](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L90), not a raw `Addr`. Requires fixed-width encoding for HW — see Section 5.5. |
| `ftq_end_pc` | PCStateWidth | End PC of the basic block. **Note:** In gem5 this is `unique_ptr<PCStateBase>` at [ftq.hh:93](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L93), not a raw `Addr`. Requires fixed-width encoding for HW — see Section 5.5. |
| `ftq_pred_target` | PCStateWidth | Predicted target PC. **Note:** In gem5 this is `unique_ptr<PCStateBase>` at [ftq.hh:97](file:///home/cp/gem5/src/cpu/o3/ftq.hh#L97), not a raw `Addr`. Valid for all entries. For branch entries, carries the predicted target PC. For non-branch entries, carries the next sequential PC (`end_pc`). The 'Only valid when ftq_is_branch == 1' constraint applied to an earlier design where non-branch entries did not populate this field; the current design always populates it (see FTQ block spec Section 2.1). Requires fixed-width encoding for HW — see Section 5.5. |
| `ftq_is_branch` | 1 | Basic block ends with a branch |
| `ftq_branch_taken` | 1 | Branch predicted taken |
| `ftq_bpred_hist` | HistPtrWidth | Branch prediction `hist_idx` — universal index across all 5 frontend StorageManager instances (FTQ, hist_buf, cPred ckpt, RAS ckpt, iPred ckpt). Allocated at `predict()` time. |

> **HW Design Note — hist_buf Entry (Linked-List StorageManager):** In the
> hardware model, gem5's heap-allocated `PredictorHistory` objects are replaced
> by a fixed-depth **hist_buf** SRAM managed by the linked-list
> `StorageManager` (see [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md)
> Section 2.2). Each hist_buf entry is allocated at `predict()` time and
> carries only the fields needed for commit training and squash recovery.
> Fields that move to the ROB (e.g., `pc`, `actuallyTaken`, `target`) are
> read from the ROB entry at commit/squash time instead of being duplicated
> in hist_buf.
>
> **hist_buf entry payload (slimmed-down PredictorHistory):**
>
> | Field | Width | Description |
> |-------|-------|-------------|
> | `type` | BranchTypeWidth | Branch type (conditional, unconditional, indirect, return, etc.) |
> | `call` | 1 | Whether the instruction was a call |
> | `uncond` | 1 | Whether the instruction was unconditional control flow |
> | `mispredict` | 1 | Whether the branch was mispredicted (set at squash resolution) |
> | `condHistIdx` | HistPtrWidth | Index into cPred checkpoint SRAM for GHR restore |
> | `rasHistIdx` | HistPtrWidth | Index into RAS checkpoint SRAM for tos/used restore |
> | `indHistIdx` | HistPtrWidth | Index into iPred checkpoint SRAM for GHR+path_hist restore |
>
> **Fields removed from hist_buf (now read from ROB entry at commit/squash):**
>
> | Field | Why Removed |
> |-------|-------------|
> | `seqNum` | Commit/squash walk follows linked-list order; seqnum comparison not needed |
> | `tid` | Per-thread `head`/`tail` pointers in StorageManager; no tid field needed |
> | `pc` | Read from ROB entry at commit/squash time |
> | `inst` / `instSize` | Not stored in HW; extracted from StaticInst at prediction time |
> | `predTaken` / `condPred` | Not needed for commit training; actual outcome from ROB |
> | `actuallyTaken` | Read from ROB entry at commit/squash time |
> | `btbHit` / `targetProvider` | Not needed for commit training |
> | `target` | Read from ROB entry at commit/squash time |
> | `bpHistory` / `indirectHistory` / `rasHistory` | Replaced by checkpoint indices (`condHistIdx`, `indHistIdx`, `rasHistIdx`) into separate checkpoint SRAMs |
>
> The `ftq_bpred_hist` signal carries a `hist_idx` — a universal index across
> all five StorageManager instances (FTQ, hist_buf, cPred ckpt, RAS ckpt,
> iPred ckpt). The `hist_idx` is allocated at `predict()` time and flows
> through the pipeline: FTQ entry → ROB entry → commit/squash signal.
> Width: `HistPtrWidth = log2(MaxBPUHistoryDepth+1)`.

#### 3.1.2 FTQ → Fetch: `ftq_to_fetch`
| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entries[MaxWidth]` | Struct | **Logical array** of FTQ entries (start_pc, end_pc, pred_target, is_branch, taken, hist). In hardware, implemented as single-entry `ftq_head_entry` struct with `ftq_head_valid` (see FTQ block spec Sections 3.2, 7.7 for rationale). |
| `ftq_entry_count` | log2(FTQSize+1) | Number of valid entries this cycle |
| `ftq_empty[MaxThreads]` | MaxThreads | Per-thread FTQ is empty (stall fetch for that thread) |
| `ftq_head_ready[MaxThreads]` | MaxThreads | Per-thread head entry is ready for consumption. This is the primary signal Fetch uses to gate FTQ reads — equivalent to `isHeadReady(tid)` in gem5. Distinct from `ftq_empty` which only indicates the queue has zero entries; `ftq_head_ready` also reflects the FTQ status (Invalid → head not ready). |
| `ftq_full[MaxThreads]` | MaxThreads | FTQ is full — back-pressure signal. **Routed via dedicated wire from FTQ to BAC** (not through Fetch). In gem5, BAC checks `ftq->isFull(tid)` and enters the `FTQFull` state ([bac.cc:443,753](file:///home/cp/gem5/src/cpu/o3/bac.cc#L443)). A hardware implementation must route this signal from FTQ to BAC to gate prediction output. Listed here for architectural completeness; the authoritative routing is in the FTQ block spec Section 3.6. |
| `ftq_squash_valid` | 1 | BAC → FTQ | Asserted to squash all FTQ entries and return to Valid(empty) state. See FTQ block spec Section 3.5. |
| `ftq_squash_tid` | ThreadIdWidth | BAC → FTQ | Thread ID for the squash operation. |
| `ftq_lock_valid` | 1 | BAC → FTQ | Asserted to lock the FTQ head entry (complex instruction resteer). See FTQ block spec Section 3.5. |
| `ftq_lock_tid` | ThreadIdWidth | BAC → FTQ | Thread ID for the lock operation. |
| `ftq_invalidate_valid` | 1 | Fetch → FTQ | Asserted to invalidate all FTQ entries (fetch redirect). See FTQ block spec Section 3.3. |
| `ftq_invalidate_tid` | ThreadIdWidth | Fetch → FTQ | Thread ID for the invalidate operation. |

**Note:** The control signals above (ftq_squash, ftq_lock, ftq_invalidate) were added from the FTQ block spec (Sections 3.3, 3.5) to complete the top-level interface documentation. Previously, these signals were only documented in the FTQ block spec.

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
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions. **Optional** — derivable as `popcount(fd_valid[])`. Retained for interface consistency with gem5's `FetchStruct.size`; hardware implementations should derive this from the valid bit vector to avoid redundant routing. |
| `fd_fetch_fault` | FaultWidth | Fault encountered during fetch |
| `fd_fault_seqnum` | SeqNumWidth | Sequence number of faulting instruction |

> **Note on fault communication in gem5:** In gem5, faults are communicated via
> **instruction objects**, not sideband signals. Fetch creates a NOP `DynInst`
> with `instruction->fault = fault` ([fetch.cc:657-679](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L657-L679))
> and pushes it through the pipeline; the fault is handled when the instruction
> reaches Commit. The `FetchStruct` at [comm.hh:67-69](file:///home/cp/gem5/src/cpu/o3/comm.hh#L67-L69)
> declares `fetchFault`, `fetchFaultSN`, and `clearFetchFault` fields, but
> these are **dead code** — never written or read by any stage in the O3
> pipeline. This spec's `fd_fetch_fault` / `fd_fault_seqnum` signals represent
> the fault information carried by the instruction bundle. A hardware
> implementation may choose to use a sideband fault signal (as shown here) or
> embed the fault in the instruction data — both are equivalent.

> **HW Design Note on fetch buffering:** In gem5, Fetch buffers decoded
> instructions in a per-thread `fetchQueue[MaxThreads]`
> ([fetch.hh:508](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L508)) before
> draining them into the `FetchStruct` TimeBuffer. This decouples fetch bandwidth
> from decode bandwidth — Fetch can continue producing instructions even when
> Decode is stalled, up to the fetchQueue capacity. A hardware implementation
> should include a similar output buffer (skid buffer / shallow FIFO) between
> the Fetch and Decode stages to absorb bandwidth mismatches.
>
> **Design parameter: `FetchQueueDepth`** — depth of the per-thread fetch output
> buffer between Fetch and Decode. In gem5, the `fetchQueue` is a `std::deque`
> with no explicit size limit (bounded only by the `fetchWidth` per cycle).
> A hardware implementation should size this to at least `2 × MaxWidth` entries
> (two pipeline stages' worth of instructions) to absorb decode stalls without
> stalling fetch. Typical values: 8–16 entries per thread.

#### 3.1.4 Decode → Rename: `decode_to_rename`
*(Replaces gem5 TimeBuffer<DecodeStruct>. Per-instruction valid signals are a HW deviation — gem5 uses only `size`.)*

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `dr_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data |
| `dr_size` | log2(MaxWidth+1) | Number of valid instructions. **Optional** — derivable as `popcount(dr_valid[])`. Retained for interface consistency; hardware implementations should derive from valid bit vector. |

#### 3.1.5 Rename → IEW: `rename_to_iew`
*(Replaces gem5 TimeBuffer<RenameStruct>. Per-instruction valid signals are a HW deviation — gem5 uses only `size`.)*

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `ri_insts[MaxWidth]` | DynInstWidth | Renamed instructions (with physical regs resolved) |
| `ri_size` | log2(MaxWidth+1) | Number of valid instructions. **Optional** — derivable as `popcount(ri_valid[])`. Retained for interface consistency; hardware implementations should derive from valid bit vector. |

**Note:** In gem5, the `renameQueue` TimeBuffer is shared by IEW and Commit.
**In this spec**, Rename inserts directly into the ROB (Section 3.3.4),
eliminating the Commit read path — see Section 3.1.6 for rationale.

#### 3.1.6 Rename → Commit: `rename_to_commit` — **SUPERSEDED / NOT USED**

> **This interface is superseded by the Rename→ROB direct insertion interface
> (Section 3.3.4).** In gem5, Commit reads `fromRename` to call
> `rob->insertInst()` for ROB entry allocation. This spec deviates by having
> Rename insert directly into the ROB (see Section 3.3.4 note), eliminating
> the need for a separate Rename→Commit forward path. Commit obtains
> instruction metadata by reading ROB entries via the Commit↔ROB interface
> (Section 3.3.12). The `rename_to_iew` interface (Section 3.1.5) remains the
> sole forward pipeline path from Rename.
>
> The gem5 `TimeBuffer<RenameStruct>` wire that Commit reads is **not present**
> in this hardware-friendly design.
>
> **Signal table (for reference):** `rc_valid[MaxWidth]`, `rc_insts[MaxWidth]`,
> `rc_size` — not used in this design.

#### 3.1.7 IEW → Commit: `iew_to_commit`
*(Replaces gem5 TimeBuffer\<IEWStruct\>; signal prefix `ic_` = "IEW-to-Commit")*

> **HW Deviation Note — instruction bundle removed:** In gem5, `IEWStruct`
> carries a full `insts[MaxWidth]` array of `DynInstPtr` objects, which Commit
> uses in `markCompletedInsts()` at
> [commit.cc:1332-1342](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1332-L1342)
> to call `setCanCommit()` on completed instructions. In this hardware-friendly
> design, writeback results are written directly into the ROB (see Section 3.3.22,
> `wb_rob_update_set_can_commit`), making the `ic_insts` instruction bundle
> unnecessary. The `iew_to_commit` interface therefore carries **only squash
> signals**. Completion status is communicated via the WB→ROB direct update path.

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag (gem5: `squash`) — valid flag for any IEW-initiated squash (branch mispredict or memory violation) |
| `ic_squash_is_mispredict[MaxThreads]` | MaxThreads | Squash type discriminator: 1 = branch mispredict, 0 = memory violation. Required hardware encoding replacing the gem5 null-pointer convention on `ic_mispredict_inst` (see IEW block spec Section 3.3). |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Instruction that mispredicted (valid only when `ic_squash_is_mispredict = 1`; don't-care when 0). **Note:** Only branch-specific fields are needed (see Section 3.4.5) — narrower than full `DynInstWidth`. |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Corrected PC state after mispredict (gem5: `pc`). **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW (see Section 5.5). |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash all younger than this seqNum (gem5: `squashedSeqNum`) |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Include the squash-causing instruction in squash (gem5: `includeSquashInst`) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (gem5: `branchTaken`). **Only valid when `ic_squash_is_mispredict = 1`** (i.e., branch mispredict squash). For memory violation squashes (`ic_squash_is_mispredict = 0`), this signal is undefined/Don't-Care. |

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
> and maps the squash valid flag to the single `ic_squash` signal, using
> `ic_squash_is_mispredict` as the explicit hardware-compatible mispredict indicator
> (replacing gem5's null-pointer convention on `ic_mispredict_inst`).

> **HW Design Note on squash signal flow:** IEW-originated squashes follow a
> two-hop path through the pipeline in gem5. IEW writes squash information
> (`ic_squash`, `ic_mispredict_inst`, `ic_squash_seqnum`, `ic_next_pc`, etc.)
> to the forward `iew_to_commit` interface. Commit reads these signals (with a
> one-cycle registered delay from the `iewQueue` TimeBuffer, configured via
> `iewToCommitDelay=1` at [BaseO3CPU.py:123](file:///home/cp/gem5/src/cpu/o3/BaseO3CPU.py#L123))
> and then writes the squash into `CommitComm` on the backward control bus
> ([commit.cc:807-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L807-L836)).
> In gem5, the backward bus is also registered (one-cycle delay via
> `TimeBuffer`), so the total IEW→Fetch squash latency is **two cycles**.
>
> **This spec's timing recommendation (Section 4):** This spec recommends that
> backward squash signals be **combinational (same-cycle)** in hardware,
> eliminating the backward bus register delay. With this recommendation, the
> IEW→Fetch squash latency is reduced to **one cycle** (the forward
> `iew_to_commit` register only). A hardware implementation may further reduce
> latency to **zero cycles** by fanning out the squash directly from IEW to the
> backward bus in the same cycle (bypassing the forward register), at the cost
> of additional wiring.
>
> **Logical IEW→BAC redirect signals (reference):** The logical redirect
> semantics from IEW to BAC are expressed through the following signals, which
> are realized via the two-hop path described above (IEW→Commit forward bus →
> Commit→BAC backward bus). A hardware implementation may optionally add a
> direct IEW→BAC bypass path to reduce squash latency by one cycle.
>
> | Signal | Width | Description |
> |--------|-------|-------------|
> | `redirect_valid` | 1 | Frontend redirect required |
> | `redirect_pc` | AddrWidth | New PC to fetch from |
> | `redirect_thread` | ThreadIdWidth | Thread to redirect |

#### 3.1.8 IQ → Execute: `iq_to_exec`
*(Replaces gem5 TimeBuffer\<IssueStruct\>)*

> **Note:** In gem5, `issueToExecQueue` at
> [iew.hh:322](file:///home/cp/gem5/src/cpu/o3/iew.hh#L322) is a
> `TimeBuffer<IssueStruct>` that carries instructions from the IQ issue logic to
> the Execute stage. `IssueStruct` at
> [comm.hh:105-110](file:///home/cp/gem5/src/cpu/o3/comm.hh#L105-L110) contains
> only `size` and `insts[MaxWidth]`. This is a registered pipeline stage —
> instructions written in cycle N are available to Execute in cycle N+1.

| Signal | Width | Description |
|--------|-------|-------------|
| `ie_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `ie_insts[MaxWidth]` | DynInstWidth | Issued instructions ready for execution |
| `ie_size` | log2(MaxWidth+1) | Number of issued instructions. **Optional** — derivable as `popcount(ie_valid[])`. Retained for interface consistency; hardware implementations should derive from valid bit vector. |

### 3.2 Backward Control Bus Interface

A single global backward bus carries control signals from later stages to earlier
stages. This replaces gem5's `TimeBuffer<TimeStruct>`.

> **Naming convention note:** Backward bus signals use the `bc_` prefix. The
> **preferred** pattern is `bc_{consumer}_{signal}` (e.g., `bc_rename_squash`
> = consumed by Rename). Decode-originated signals that target the frontend
> use the `bc_decode_{signal}_to_fetch` pattern for historical reasons; note
> that the `_to_fetch` suffix reflects the backward-bus routing convention, not
> always the actual consumer — e.g., `bc_decode_branch_mispredict_to_fetch` is
> consumed by **BAC** (at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347)),
> not Fetch. A hardware implementation may rename these signals to follow the
> consumer-based pattern uniformly (e.g., `bc_decode_branch_mispredict_to_bac`)
> if preferred.

**Note:** In gem5 `TimeStruct`, `RenameComm` is an empty struct. The Rename block/unblock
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

**Fetch section** (consumed by BAC/Fetch, sourced from `CommitComm`,
`FetchComm`, and `DecodeComm`):

> **Note on squash signal routing to BAC/Fetch:** BAC and Fetch receive squash
> signals from **two** distinct backward-bus sources:
> 1. **Commit-originated squashes** (`CommitComm.squash`, `CommitComm.pc`,
>    `CommitComm.mispredictInst`, etc.) — these carry IEW-originated redirects
>    (branch mispredicts, memory violations) and Commit-originated redirects
>    (traps, interrupts). IEW-originated squashes follow a two-hop path:
>    IEW→Commit (forward bus)→Commit writes backward bus→BAC/Fetch receive.
> 2. **Fetch-initiated redirects** (`FetchComm.squash`, `FetchComm.nextPC`) —
>    these are written inside Fetch's `bacResteer()` method body at
>    [fetch.cc:766-767](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L766-L767)
>    and consumed by BAC at [bac.cc:362-368](file:///home/cp/gem5/src/cpu/o3/bac.cc#L362-L368).
>    These are NOT the primary IEW redirect path; they handle Fetch-internal
>    redirections (e.g., after a commit squash triggers a BAC re-steer).

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_fetch_squash[MaxThreads]` | MaxThreads | Squash and redirect frontend. **Note:** This signal originates from Fetch's `bacResteer()` (not from IEW directly). IEW-originated squashes reach BAC via `bc_commit_pc` and the Commit-originated squash path. **HW: Superseded by `bac_resteer`** — hardware implementations should use the dedicated `bac_resteer` point-to-point bundle (Section 3.3.22a) instead of these shared backward bus wires, and omit `bc_fetch_squash`/`bc_fetch_next_pc` from the hardware backward bus (see BAC block spec Section 3.3.3). | `FetchComm.squash` |
| `bc_fetch_next_pc[MaxThreads]` | PCStateWidth | New PC after Fetch-initiated redirect. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW (see Section 5.5). **HW: Superseded by `bac_resteer`** — see note above. | `FetchComm.nextPC` |
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Corrected next PC after mispredict/squash. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW. | `CommitComm.pc` (*F) |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Instruction that mispredicted (branch mispredict — `mispredictInst != null` indicates the squash is due to a branch mispredict; the mispredicting instruction is **excluded** from the squash: `includeSquashInst = false`). **Note:** Only branch-specific fields are needed (see Section 3.4.6) — narrower than full `DynInstWidth`. | `CommitComm.mispredictInst` (*F) |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Instruction associated with the squash. Set for **all** IEW-originated squashes (both branch mispredicts and memory violations — [commit.cc:835-836](file:///home/cp/gem5/src/cpu/o3/commit.cc#L835-L836)), to `squashAfterInst[tid]` for squashAfter squashes ([commit.cc:581](file:///home/cp/gem5/src/cpu/o3/commit.cc#L581)), and to `NULL` for trap/TC squashes ([commit.cc:532](file:///home/cp/gem5/src/cpu/o3/commit.cc#L532)). The squashing instruction is **included** in the squash: `includeSquashInst = true`. This asymmetry means: for branch mispredicts, the mispredicting branch itself survives and commits normally (its identity is carried by `bc_mispredict_inst` instead); for traps/TC writes, the faulting instruction itself is also squashed. **Note:** For branch mispredicts, both `bc_mispredict_inst` and `bc_squash_inst` are non-NULL; the frontend should prefer `bc_mispredict_inst` for branch-specific handling (BPU update) and use `bc_squash_inst` for general re-steer information. Only minimal identification fields are needed (see Section 3.4.6) — narrower than full `DynInstWidth`. | `CommitComm.squashInst` (*F) |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Latest retired/squashed seqNum (consumed by Fetch and IEW; Rename uses separate `bc_rename_commit_seqnum`/`bc_rename_squash_seqnum` derived signals — see Rename section below) | `CommitComm.doneSeqNum` (*F, I, R) |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Branch actually taken (only meaningful when accompanied by a branch mispredict squash) | `CommitComm.branchTaken` (*F) |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Interrupt is pending | `CommitComm.interruptPending` (*F) |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Clear pending interrupt | `CommitComm.clearInterrupt` (*F) |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Trap is pending | `CommitComm.trapPending` (*F) |
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode-detected squash (redirects Fetch) | `DecodeComm.squash` |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | SquashInfoWidth | Decode squash-causing instruction (consumed by BAC for BPU recovery via `squashFromDecode` and by Fetch for PC redirect). Only minimal identification fields are needed (seqNum + pc + tid) — narrower than full `DynInstWidth`. **Note:** This maps to `DecodeComm.squashInst`, NOT `DecodeComm.mispredictInst` — the latter is dead code (written at [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never read by any consumer; see Appendix A.2). | `DecodeComm.squashInst` |
| `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Decode-detected branch mispredict flag (consumed by BAC for branch predictor recovery at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347)) | `DecodeComm.branchMispredict` |
| `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Decode-detected branch taken flag (consumed by BAC for branch predictor update at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351)) | `DecodeComm.branchTaken` |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | SeqNum of decode-squashed instruction (used by BAC to squash BP state at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349) and [bac.cc:355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L355)) | `DecodeComm.doneSeqNum` |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Corrected PC from decode mispredict. This is a **single wire** fanned out to BAC (redirect at [bac.cc:344](file:///home/cp/gem5/src/cpu/o3/bac.cc#L344)) and Fetch (PC update at [fetch.cc:957](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L957)). Decode writes this signal but does **not** read it back — the `setPredTarg()` update at [decode.cc:741](file:///home/cp/gem5/src/cpu/o3/decode.cc#L741) writes to the instruction object (SW-only bookkeeping), not to the backward bus. **Note:** polymorphic `PCStateBase` in gem5 — requires fixed-width encoding for HW (see Section 5.5). | `DecodeComm.nextPC` |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Decode signals Fetch to stop sending instructions (backpressure from Decode's skid buffer). **Produced by Decode** at [decode.cc:282](file:///home/cp/gem5/src/cpu/o3/decode.cc#L282), **consumed by Fetch** at [fetch.cc:922-928](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L928). | `TimeStruct.decodeBlock` |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Decode signals Fetch to resume sending instructions (skid buffer drained). **Produced by Decode** at [decode.cc:298](file:///home/cp/gem5/src/cpu/o3/decode.cc#L298), **consumed by Fetch** at [fetch.cc:922-928](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L928). | `TimeStruct.decodeUnblock` |

> **Note on `doneSeqNum` consumers:** The gem5 code's own annotation at
> [comm.hh:202](file:///home/cp/gem5/src/cpu/o3/comm.hh#L202) says
> `// *F, I` (omitting Rename), but Rename **does** consume `doneSeqNum`:
> at [rename.cc:462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L462) for
> `removeFromHistory()` → `freeList->addReg()` register reclamation, and at
> [rename.cc:1363](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1363) for
> squash sequencing. Additionally, BAC (as part of the Fetch stage) consumes
> `doneSeqNum` at [bac.cc:309](file:///home/cp/gem5/src/cpu/o3/bac.cc#L309)
> for branch mispredict squash recovery (`bpu->squash()`), at
> [bac.cc:315](file:///home/cp/gem5/src/cpu/o3/bac.cc#L315) for non-mispredict
> squash, and at [bac.cc:334](file:///home/cp/gem5/src/cpu/o3/bac.cc#L334) for
> normal BPU training (`bpu->update()`). The `*F` annotation implicitly covers
> BAC since BAC is the branch predictor interface within the Fetch stage. In
> this spec, the `bc_done_seqnum` signal above carries `doneSeqNum` to Fetch
> (including BAC) and IEW only (`*F, I`), while Rename receives it via two
> separate signals: `bc_rename_commit_seqnum` (for commit reclamation) and
> `bc_rename_squash_seqnum` (for squash rollback) — see the Rename section below.

**Decode section** (consumed by Decode, sourced from `CommitComm`):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Squash signal for decode (from Commit) | `CommitComm.squash` (*D) |
| `dr_stall_cause[MaxThreads]` | 3 bits | Encoded Decode stall reason for debug/perf monitoring (produced by Decode, not consumed for pipeline control). **Block-spec addition** — defined in Decode Block Spec Section 4.6. Values: `0` = not stalled, `1` = rename stall, `2` = squashing, `3` = blocked, `4` = unblocking. | *(new)* |

> **Note:** Decode does **not** consume `robSquashing`; only Rename and IEW read
> this signal. The gem5 comment at [comm.hh:208](file:///home/cp/gem5/src/cpu/o3/comm.hh#L208)
> says `*F, D, R, I`, but Fetch and BAC also never read `robSquashing` — the
> actual consumers are only Rename ([rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366))
> and IEW ([iew.cc:706](file:///home/cp/gem5/src/cpu/o3/iew.cc#L706),
> [iew.cc:741](file:///home/cp/gem5/src/cpu/o3/iew.cc#L741)).
> The `DecodeComm.branchMispredict` and `DecodeComm.branchTaken` signals
> are consumed by **BAC only** (not Decode or Fetch). BAC reads
> `branchMispredict` at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347)
> and `branchTaken` at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351)
> for branch predictor recovery. Fetch does **not** read these two signals
> (confirmed: zero matches for `branchMispredict`/`branchTaken` in fetch.cc).
> They are therefore listed in the Fetch section above as
> `bc_decode_branch_mispredict_to_fetch` and `bc_decode_branch_taken_to_fetch`
> (the `_to_fetch` suffix reflects the backward-bus routing convention, not the
> actual consumer).

> **Note on `decodeBlock`/`decodeUnblock` direction:** In gem5, `decodeBlock[tid]`
> and `decodeUnblock[tid]` are **produced by Decode** (written to
> `toFetch->decodeBlock[tid]` at [decode.cc:282](file:///home/cp/gem5/src/cpu/o3/decode.cc#L282))
> and **consumed by Fetch** (read at [fetch.cc:922-928](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L922-L928)).
> They are therefore listed in the Fetch section above as
> `bc_decode_block_to_fetch` and `bc_decode_unblock_to_fetch`. Decode itself
> consumes `renameBlock[tid]`/`renameUnblock[tid]` from Rename (via
> `fromRename->renameBlock[tid]` at [decode.cc:495](file:///home/cp/gem5/src/cpu/o3/decode.cc#L495)
> and `fromRename->renameUnblock[tid]` at [decode.cc:499](file:///home/cp/gem5/src/cpu/o3/decode.cc#L499)),
> listed in the Rename section below.

**Rename section** (consumed by Rename, sourced from `TimeStruct` direct members
and `IewComm`/`CommitComm`):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Block rename | `TimeStruct.renameBlock` (direct member) |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Unblock rename | `TimeStruct.renameUnblock` (direct member) |

> **Note on `renameBlock`/`renameUnblock` mutual exclusion:** In gem5, when
> `bc_rename_block` is asserted, `bc_rename_unblock` is simultaneously
> deasserted in the same cycle
> ([rename.cc:896-897](file:///home/cp/gem5/src/cpu/o3/rename.cc#L896-L897)).
> A hardware implementation must enforce this mutual exclusion — a stage cannot
> be simultaneously blocked and unblocked. A single "rename state" signal with
> blocked/unblocked encoding would suffice instead of two independent wires.
| `bc_rename_squash[MaxThreads]` | MaxThreads | Squash signal for rename | `CommitComm.squash` (*R) |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Sequence number of the last committed instruction — Rename uses it for `removeFromHistory()` → `freeList->addReg()` register reclamation ([rename.cc:462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L462)). Only valid when `bc_rename_squash` is **not** asserted. | `CommitComm.doneSeqNum` (*R) |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash point sequence number — Rename uses it for `squash(doneSeqNum)` rollback sequencing ([rename.cc:1363](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1363)). Only valid when `bc_rename_squash` **is** asserted. **HW deviation:** In gem5, both commit and squash use the same `doneSeqNum` wire with the `squash` flag as a context discriminator. This spec splits them into separate signals for hardware clarity — the two operations have different latencies and side effects, and a single wire carrying semantically different information based on a side-band flag is error-prone in hardware. | `CommitComm.doneSeqNum` (*R) |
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
| `bc_rob_empty[MaxThreads]` | MaxThreads | ROB is empty — used by Rename to resolve `SerializeStall` (see Section 2.5). This is a four-way conjunction signal — see Section 2.7 for the full definition (`checkEmptyROB` AND `rob->isEmpty` AND `!hasStoresToWB` AND `!committedStores`). Do not confuse with the simple `rob_is_empty` (Section 3.3.4), which is a direct structural query without the store-writeback guards. For SMT commit arbitration signals (`cmt_thread_select`, `cmt_thread_ready`, `cmt_thread_rob_empty`), see Section 6.3. | `CommitComm.emptyROB` (*R) |
| `bc_used_rob[MaxThreads]` | MaxThreads | ROB entries consumed this cycle | `CommitComm.usedROB` (*R) |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | A `SerializeAfter` instruction is in-flight but not yet committed. **Produced by Commit, consumed by IQ.** IQ must hold younger instructions until this signal is deasserted. See Section 2.5 HW Implementation Note on `SerializeAfter`. | Commit (new signal, no gem5 equivalent — gem5 handles this via instruction flags and `SerializeBefore` conversion on the next instruction at [rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)) |

> **Note on in-flight hazard accounting:** In gem5, Rename tracks
> `instsInProgress[tid]`, `loadsInProgress[tid]`, and
> `storesInProgress[tid]` ([rename.hh:378-388](file:///home/cp/gem5/src/cpu/o3/rename.hh#L378-L388))
> — counters for instructions that have been sent to IQ/ROB/LSQ but are not
> yet reflected in their occupancy counts (due to TimeBuffer pipeline latency).
> The backward bus signals (`bc_free_iq_entries`, `bc_free_rob_entries`, etc.)
> reflect the **committed** occupancy, but these in-flight counts must be
> subtracted to get the true available entries. A hardware implementation must
> either: (1) include these in-flight counts in the hazard check at Rename, or
> (2) ensure that occupancy updates from IQ/ROB/LSQ are visible to Rename in
> the same cycle (combinational read-back) so no in-flight gap exists. Option
> (2) is preferred for hardware — it eliminates the need for separate shadow
> counters by making the structural hazard check use the real-time occupancy
> value.

**IEW section** (produced by IEW, consumed by Rename and IEW internals; signals sourced from `CommitComm`,
`IewComm`, or self-generated by IEW — see per-signal notes below):

| Signal | Width | Description | gem5 Origin |
|--------|-------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | Block IEW dispatch (produced by IEW stage itself when internal resources are full) | `TimeStruct.iewBlock` (direct member) |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | Unblock IEW dispatch (produced by IEW stage itself when resources free up) | `TimeStruct.iewUnblock` (direct member) |

> **HW Design Note on `iewBlock`/`iewUnblock` routing:** These are **self-generated**
> backward bus signals: IEW writes `iewBlock[tid]` at [iew.cc:529](file:///home/cp/gem5/src/cpu/o3/iew.cc#L529)
> to the backward bus, and Rename reads it at [rename.cc:1268](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1268).
> In gem5, this goes through the shared `TimeBuffer<TimeStruct>` broadcast medium.
> **Recommended for hardware:** Use a dedicated IEW→Rename direct wire rather
> than routing through the shared backward bus. These are point-to-point signals
> with a single producer (IEW) and a single consumer (Rename); routing through
> the shared bus adds unnecessary arbitration complexity and timing pressure.
| `bc_iew_squash[MaxThreads]` | MaxThreads | Squash signal for IEW | `CommitComm.squash` (*I) |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | ROB is in squash mode | `CommitComm.robSquashing` (*I) |
| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | IEW/LSQ has stores pending writeback to D-cache. Consumed by Commit for the `emptyROB` four-way conjunction (Section 2.7). In gem5, this is a **cross-stage direct pointer call** `iewStage->hasStoresToWB(tid)` at [commit.cc:887,1133,1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L887) — not a TimeBuffer signal. The call chain is Commit→`IEW::hasStoresToWB()`→`LSQ::hasStoresToWB()`→`LSQUnit::hasStoresToWB()`→`storesToWB` (int counter at [lsq_unit.hh:478](file:///home/cp/gem5/src/cpu/o3/lsq_unit.hh#L478)). **HW note:** In hardware, this must be a dedicated IEW→Commit wire (not routed through the shared backward bus), since it is a real-time status signal needed for cycle-by-cycle commit decisions. The signal is listed in this backward bus section for organizational context, but the `bc_` prefix is omitted to reflect its status as a dedicated point-to-point wire, not a backward bus broadcast signal (see Commit block spec Section 3.6). | `IEW::hasStoresToWB()` (cross-stage pointer call, not a TimeBuffer signal) |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Non-speculative instruction seqNum — triggers scheduling of non-speculative instructions held in the IQ. In gem5, this signal is asserted when **(a)** no instructions have been committed yet this cycle (`inst_num == 0` — where `inst_num` counts already-committed instructions in the current `commitInsts()` loop) **and (b)** there are no stores pending writeback (`!iewStage->hasStoresToWB(tid)`), at [commit.cc:1133](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1133). Both conditions must hold: condition (a) avoids live-lock (the non-speculative instruction itself is **not** committed — it is scheduled for execution via `scheduleNonSpec()` and the `commitHead()` function returns `false`), and condition (b) ensures memory ordering correctness — non-speculative instructions must not be scheduled for execution until all prior stores have completed writeback. **Note on dual guard reuse:** The same two-condition guard (no-commits-yet-this-cycle + no-stores-pending-WB) appears at [commit.cc:1189](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1189), but there it gates **fault handling** (whether to process a faulting instruction's exception), not non-speculative scheduling. The guard ensures fault processing does not proceed while stores from earlier committed instructions are still in flight to the D-cache. The two uses share the same condition pattern but serve distinct purposes. | `CommitComm.nonSpecSeqNum` (*I) |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Strictly ordered load to replay (narrower than full `DynInstWidth` — see Section 3.4.6 for sub-field breakdown: `bc_sol_inst_seqnum` + `bc_sol_inst_tid` + `bc_sol_inst_pc`) | `CommitComm.strictlyOrderedLoad` (*I) |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Strictly ordered flag | `CommitComm.strictlyOrdered` (*I) |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | IQ occupancy count (for Fetch/SMT policy; written to `toFetch` at [iew.cc:1516](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1516)) | `IewComm.iqCount` (→Fetch) |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | LSQ occupancy count (for Fetch/SMT policy; written to `toFetch` at [iew.cc:1518](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1518)) | `IewComm.ldstqCount` (→Fetch) |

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

Source: [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc), declaration at [rename_map.hh:L114](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L114), implementation at [rename_map.cc:L91](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L91) (calls `freeList->getReg()` without parameter via `SimpleFreeList`)

> **Note on misc register handling:** In gem5, `UnifiedRenameMap::rename()` handles
> non-renameable registers (misc registers) inline rather than delegating to
> `SimpleRenameMap::rename()`. For misc registers, it returns `RenameInfo(phys_reg, phys_reg)`
> — the same physical register for both new and previous mappings — without allocating
> from the free list. Hardware implementations may either: (1) handle misc registers
> through the normal rename path (if they have dedicated physical registers), or
> (2) bypass rename entirely for misc registers and handle them directly in the
> commit stage. See [rename_map.hh:208-218](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L208-L218).
>
> **Note on pinned-writes bookkeeping for misc registers:** In gem5, when a
> non-`isAlwaysReady()` misc register is "renamed" (re-mapped to itself), the
> `UnifiedRenameMap::rename()` function calls
> `phys_reg->setNumPinnedWrites()` and `phys_reg->setNumPinnedWritesToComplete()`
> at [rename_map.hh:211-215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215).
> This bookkeeping is essential for the pinned-writes gating mechanism described
> in Section 3.3.10 — the Scoreboard is only updated when the last pinned write
> completes. A hardware implementation must replicate this: when a non-serializing
> fixed-mapping register is "renamed" (re-mapped to itself), the pinned-writes
> counters must be incremented so that the writeback path correctly gates the
> Scoreboard update.

> **Note on WAW hazard detection for non-serializing fixed-mapping registers:**
> In gem5, `handleMiscRegWaW()` at
> [rename.cc:1174-1203](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1174-L1203)
> checks whether a misc register destination already has an in-flight producer
> (scoreboard not ready). If so, the instruction is marked `SerializeBefore`,
> forcing it to stall in Rename until the ROB is empty before proceeding. This
> mechanism is necessary because the IQ's dependency tracking cannot handle WAW
> (Write-After-Write) hazards for fixed-mapping registers — since `newPhysReg ==
> prevPhysReg` for these registers, two in-flight producers would both write the
> same physical register, and the dependency graph cannot distinguish them.
> Non-serializing fixed-mapping registers (e.g., ARM TPIDR_EL0/EL1/EL2/EL3
> thread-pointer registers, where `isAlwaysReady()` returns `false` despite
> `isFixedMapping()` returning `true`) are particularly affected: their writes
> are non-speculative (only at commit), but they can have outstanding pinned
> writes tracked by the Scoreboard. A hardware implementation **must** replicate
> this WAW hazard detection: when a non-serializing fixed-mapping register
> destination is encountered and the Scoreboard indicates a prior write is still
> in-flight, the instruction must be forced to serialize (stall until the ROB
> drains). This can be implemented as a simple Scoreboard read on the destination
> register at rename time, with a `SerializeBefore` flag that gates the
> instruction's progress through the pipeline. For the full
> `isAlwaysReady`/`isSerializing` (on `RegClass`)/`isFixedMapping` chain
> analysis and the `SerializeBefore`/`SerializeAfter` mechanism, see Section 2.12.

**`renameMap->lookup(arch_reg)` → returns `phys_reg`**

Source: [rename_map.hh:L122](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L122)

**`renameMap->setEntry(arch_reg, phys_reg)`**

Source: [rename_map.hh:L135](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L135). Used by both Rename (squash recovery) and Commit (commit update).

> **Note on RenameMap checkpoint signals:** The RenameMap checkpoint save/restore
> signals (`rmap_ckpt_*`) are defined in Section 3.3.22b. They are cross-referenced
> here for discoverability. Similarly, the FreeList checkpoint signals (`fl_ckpt_*`)
> are defined in Section 3.3.22b and are required for atomic checkpoint save/restore
> (the RenameMap and FreeList checkpoint signals must be asserted simultaneously).

---

#### 3.3.2 Rename ↔ FreeList Interface

> **Note on signal supersession:** The `fl_free_req_valid` and `fl_free_phys_reg`
> signals (Rename → FreeList for register reclamation) present in gem5's
> interface are **removed** in this spec. All reclamation flows through Commit
> via the `cmt_fl_free_req_*` interface (Section 3.3.14). See FreeList block
> spec Section 7.5 for the full rationale.

##### Rename → FreeList (allocation request)

Vectorized to `MaxWidth × MaxDestRegs` slots, supporting simultaneous allocation
for all destination registers across all instructions renamed in a cycle:

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Per-slot allocation request. Slot `(i, d)` = `d`-th dest of `i`-th instruction. |
| `fl_alloc_req_reg_class[MaxWidth × MaxDestRegs]` | `RegClassWidth × MaxWidth × MaxDestRegs` | Register class to allocate from per slot |

##### FreeList → Rename (allocation response)

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_resp_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Per-slot allocation result valid. Deasserted if class is empty. |
| `fl_alloc_resp_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Allocated physical register per slot |
| `fl_alloc_empty[NumRegClasses_renameable]` | `NumRegClasses_renameable` | Per-class empty flag. Always valid — not gated by any request. Used by `canRename()`. |
| `fl_alloc_count[NumRegClasses_renameable]` | `ceil(log2(NumPhysRegs_max + 1)) × NumRegClasses_renameable` | Per-class free register count. Always valid — not gated by any request. Used by `canRenameBundle()` for bundle-level admission control. See FreeList block spec Section 3.1.3 for full specification. |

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

Source: [free_list.hh:L83](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L83) (`SimpleFreeList::addReg()`; `UnifiedFreeList::addReg()` delegates at [line 173](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L173)). In gem5, called by Rename's `removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030) to reclaim old physical registers when instructions commit (Rename receives `doneSeqNum` from Commit via the backward bus and walks its history buffer). In this hardware-friendly spec, this indirect path is replaced by the direct Commit→FreeList interface (Section 3.3.14).

---

#### 3.3.3 Rename ↔ Scoreboard Interface

> **Note on Scoreboard query consumers:** The Scoreboard is queried by **two
> distinct consumers** with different timing requirements:
> 1. **Rename** queries source register readiness at rename time to populate
>    `_readySrcIdx` in the DynInst bundle ([rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113)).
>    This is a same-cycle read that must complete before the instruction leaves
>    the Rename stage.
> 2. **IQ** queries source register readiness at dispatch time (Section 3.3.6).
>    This read initializes the instruction's ready state in the IQ dependency
>    graph and can be on a separate read port from the Rename query.
>
> A hardware implementation may share a single Scoreboard read port between
> Rename and IQ if the accesses are non-overlapping in time, or provide separate
> read ports for each consumer to avoid port contention.

##### Rename → Scoreboard (set busy)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_unset_req_valid` | `MaxRenameWidth × MaxDestRegs` | Mark register as busy (not ready) per slot |
| `sb_unset_phys_reg` | `MaxRenameWidth × MaxDestRegs × PhysRegIdWidth` | Physical register to unset per slot |

##### Rename → Scoreboard (query readiness)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_rename_query_valid` | `MaxRenameWidth × MaxSrcRegs` | Query register readiness at rename time (for source operand check) |
| `sb_rename_query_phys_reg` | `MaxRenameWidth × MaxSrcRegs × PhysRegIdWidth` | Physical register to check |

##### Scoreboard → Rename (readiness response)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_rename_query_ready` | `MaxRenameWidth × MaxSrcRegs` | Register is ready (maps to `scoreboard->getReg()` return value) per query slot |

##### Rename → Scoreboard (squash recovery set ready)
| Signal | Width | Description |
|--------|-------|-------------|
| `sq_sb_set_req_valid` | `SquashWidth × MaxDestRegs` | Request to mark register as ready (squash recovery: Rename calls `scoreboard->setReg()` to restore prev phys reg readiness at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976)). **HW requirement:** Must be filtered to assert only for non-serializing fixed-mapping registers (`!isAlwaysReady() && !isRenameable()`). See Scoreboard block spec Section 3.4. |
| `sq_sb_set_phys_reg` | `SquashWidth × MaxDestRegs × PhysRegIdWidth` | Physical register to set ready — this is the squashed instruction's **`newPhysReg`** (the speculative mapping being rolled back), not `prevPhysReg`. |

###### gem5 Function Call Mapping

**`scoreboard->unsetReg(phys_reg)`**

Source: [scoreboard.hh:L132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132). Called at Rename to mark a destination register as busy.

**`scoreboard->setReg(phys_reg)`**

Source: [scoreboard.hh:L112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112). Called at Writeback to mark a register as ready. Also called during rename squash recovery. `setReg()` internally short-circuits for `isAlwaysReady()` registers — see Section 2.12 for the full analysis of which register classes are affected and the interaction with non-serializing fixed-mapping registers.

**`scoreboard->getReg(phys_reg)` → returns `bool`**

Source: [scoreboard.hh:L95-L97](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95-L97). Called by Rename (source readiness check) and IQ (operand readiness check). `getReg()` short-circuits for `isAlwaysReady()` registers (check at line 97), always returning `true` — see Section 2.12.

##### CPU Control → Scoreboard (reset)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_reset_valid` | 1 | Pulse-signaled reset. When asserted, all Scoreboard entries are set to ready on the next clock edge. Required for hardware implementations that support runtime reset or power-up initialization. The pipeline must be fully drained before asserting this signal. See Scoreboard block spec Section 2.7 for the reset protocol. |

---

#### 3.3.4 Rename ↔ ROB Interface (Insertion + Structural Hazard Check)

> **Note on ROB insertion — intentional hardware deviation:** In gem5, `rob->insertInst()` is called by the **Commit** stage inside `Commit::getInsts()` ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)), not by Rename. This spec consolidates both the free-entry query and insertion into a single Rename→ROB interface, eliminating the indirection through Commit. This is a reasonable hardware optimization: the ROB entry can be allocated immediately at rename time, reducing the window where structural hazards are not yet visible and removing one cycle of pipeline latency. The free-entry query signals (`rob_free_entries_req`, `rob_free_entries`, `rob_is_full`, `rob_is_empty`) remain accurate.
>
> Since Rename now directly inserts into the ROB, the `rename_to_commit` forward interface is superseded — see Section 3.1.6 for the authoritative rationale.
>
> Physical register reclamation on squash is handled via the `freeingInProgress`
> protocol — see Section 3.3.14 for the full three-phase protocol
> (Squash detect → Delayed hold → Safe free).

##### Rename → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-instruction request to insert (HW deviation: in gem5, Commit inserts, not Rename). Vectorized to `InsertWidth` (= `min(MaxWidth, RenameWidth)`) slots: `rob_insert_req_valid[i]` controls slot `i`. |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instruction to insert (see Section 3.4.16 for sub-field breakdown). Array index `i` selects instruction slot. |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Mark instruction as commit-ready at insert time (dispatch-time `setCanCommit()`). **Required for non-speculative instructions** that bypass normal writeback: NOPs ([iew.cc:1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1056)), store conditionals (`setCanCommit()` at [iew.cc:1035](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035), `insertNonSpec()` at [iew.cc:1036](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1036)), barriers (`setCanCommit()` at [iew.cc:1047](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1047), `insertBarrier()` at [iew.cc:1048](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1048)), and general non-speculative ops (`setCanCommit()` at [iew.cc:1073](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1073), `insertNonSpec()` at [iew.cc:1076](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1076)). In gem5, these call `setCanCommit()` at dispatch time rather than waiting for writeback. For NOPs specifically, this flag AND `rob_insert_set_executed` are the **only** mechanism by which NOPs become commit-eligible — NOPs bypass IQ entirely and never go through WB→ROB updates. For other non-speculative instructions that DO go through writeback, this is an early enable. |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Mark instruction as already executed at insert time. **Only NOPs** — these bypass IQ entirely and call `setExecuted()` at dispatch ([iew.cc:1054](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1054)). When set, no WB→ROB update will ever arrive. Must be accompanied by `rob_insert_set_can_commit = 1`. See ROB block spec Section 2.2. |
| `rob_free_entries_req` | 1 | Query free ROB entries (combinational read) |

##### ROB → Rename (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-instruction insertion acknowledged. Array index `i` corresponds to `rob_insert_req_valid[i]`. |
| `rob_free_entries` | log2(ROBSize+1) | Number of free ROB entries |
| `rob_is_full` | MaxThreads | Per-thread ROB fullness. `rob_is_full[tid] = 1` when thread `tid` cannot insert more instructions. Per-thread vector allows per-partition fullness tracking across SMT threads. |
| `rob_is_empty` | 1 | ROB is empty (simple structural check — `rob->isEmpty(tid)`). Used by Rename for ROB capacity hazard checking. **Do not confuse with `bc_rob_empty`** (Section 3.2.1), which is the four-way conjunction signal (`checkEmptyROB && rob->isEmpty && !hasStoresToWB && !committedStores`) used for `SerializeStall` exit detection. The simple `rob_is_empty` is insufficient for `SerializeStall` exit because it does not account for in-flight store writebacks. |

##### Rename → ROB (squash recovery read)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk for squash recovery |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Starting sequence number (squash point) |

##### ROB → Rename (squash recovery read response — `SquashWidth` entries per cycle)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Walk entry is valid (array: one per walk slot) |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | Walk complete (all entries from start to tail processed) |
| `rob_squash_walk_abort` | 1 | Abort current walk. Asserted when a superseding squash targets an earlier seqNum while a walk is in progress. See ROB block spec §2.7.2 for superseding squash behavior. |

> **Note on ROB walk interface purpose:** This interface is required for the
> ROB-based squash recovery algorithm (Section 3.3.14). In gem5, squash recovery
> walks the Rename `historyBuffer` (a `std::list<RenameHistory>` at
> [rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) using
> `Rename::doSquash()` at [rename.cc:933-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L933-L988).
> Since this spec replaces the history buffer with ROB-carried prev-phys-reg
> arrays, the ROB must provide a sequential read interface for the walk. The walk
> proceeds from the squash point toward the tail (newer entries) at `SquashWidth`
> entries per cycle. For each entry, Rename issues `rmap_set_req(archReg, prevPhysReg)` to
> restore the rename map and populates the `freeingInProgress` buffer with the
> squashed `newPhysReg` values. See Section 5.1 for the checkpoint-based
> optimization that bounds walk latency.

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
>
> **Design parameter:** `IQ_WAKE_SELECT_CYCLES` — default `1` (combined
> wakeup+select in same cycle; gem5 models this at [iew.cc:1455-1463](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1455-L1463)
where `writebackInsts()` → `wakeDependents()` and `scheduleReadyInsts()`
are called sequentially within the same `IEW::tick()`. Note that gem5's own
comment at [iew.cc:1461-1462](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1461)
states that `scheduleReadyInsts()` schedules "for instructions that will be
executed next cycle" — the woken dependents are picked up by `executeInsts()`
in the **next** cycle's `tick()` call, not in the same cycle). Set to `2` if timing cannot close — this adds 1
> cycle of issue latency but relaxes the critical path. See Section 5.6 for timing
> analysis.

##### IEW → IQ (insert / commit / wake)
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_valid[MaxWidth]` | MaxWidth | Per-slot insert valid. Up to MaxWidth instructions may be inserted per cycle. |
| `iq_insert_inst[MaxWidth]` | DynInstWidth each | Per-slot instruction payload (see Section 3.4.7 for fields) |
| `iq_insert_qualifier[MaxWidth]` | 2 each | Per-slot insert type qualifier: `00` = normal speculative, `01` = non-speculative, `10` = barrier (implies non-speculative + MemDepUnit barrier insertion). `11` = reserved — hardware must treat this encoding as a fatal error. See note below on encoding rationale. |
| `iq_insert_size` | log2(MaxWidth+1) | Number of valid insert slots this cycle. **Optional** — derivable as `popcount(iq_insert_valid[])`. |
| `iq_wakeup_valid[MaxWidth]` | MaxWidth | Per-slot wakeup valid. Up to MaxWidth producers may complete per cycle. |
| `iq_wakeup_inst[MaxWidth]` | DynInstWidth each | Per-slot completed (producer) instruction (see Section 3.4.8 for fields) |
| `iq_commit_seqnum` | SeqNumWidth | Commit all instructions up to this seqNum (general commit notification; maps to gem5 `IQ::commit(seqNum, tid)`) |
| `iq_commit_thread` | ThreadIdWidth | Thread to commit for |
| `iq_non_spec_seqnum` | SeqNumWidth | Non-speculative instruction scheduling trigger (maps to gem5 `CommitComm.nonSpecSeqNum`; when set, the IQ may schedule the instruction at this seqNum that was previously held as non-speculative) |
| `iq_non_spec_thread` | ThreadIdWidth | Thread for non-speculative scheduling |
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | `SerializeAfter` instruction is in-flight but not yet committed. **Produced by Commit, consumed by IQ.** IQ must hold younger instructions until this signal is deasserted. See Section 2.5 HW Implementation Note on `SerializeAfter`. Also defined in the backward control bus (Section 3.2.1). |

##### IQ → IEW (response / issue / status)
| Signal | Width | Description |
|--------|-------|-------------|
| `iq_insert_ack[MaxWidth]` | MaxWidth | Per-slot insertion acknowledged (1 bit per slot) |
| `iq_insert_full` | 1 | IQ is full (insertion rejected) |
| `iq_issue_valid[MaxWidth]` | MaxWidth | Instructions issued this cycle |
| `iq_issue_insts[MaxWidth]` | DynInstWidth | Issued instructions |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions. **Optional** — derivable as `popcount(iq_issue_valid[])`. |
| `iq_wake_count` | log2(IQSize+1) | Number of dependents woken |
| `iq_free_entries` | log2(IQSize+1) | Available IQ entries |
| `iq_has_ready` | 1 | Has at least one ready instruction |
| `iq_deferred_mem_valid` | 1 | Deferred memory instruction ready |
| `iq_deferred_mem_inst` | DynInstWidth | Deferred mem instruction |
| `iq_blocked_mem_valid` | 1 | Blocked memory instruction ready |
| `iq_blocked_mem_inst` | DynInstWidth | Blocked mem instruction |
| `iq_can_issue[MaxThreads]` | MaxThreads | **Optional.** Per-thread signal: at least one ready instruction is actually eligible for issue (i.e., `iq_has_ready && !bc_serialize_after_active[tid] && !all_gated_by_broadcast_wakeup`). Provides a more accurate indication of actual issue capability than `iq_has_ready` alone. See IQ block spec Section 3.2. |

###### gem5 Function Call Mapping

**`instQueue->insert(inst)`**

Source: [inst_queue.hh:L277](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L277)

**`instQueue->insertNonSpec(inst)`**

Source: [inst_queue.hh:L280](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L280)

> **Note on interface design:** In gem5, `insertNonSpec()` is a separate method from `insert()`. For hardware efficiency, this spec uses a single insert interface with a 2-bit `iq_insert_qualifier` encoding rather than separate valid signals. This reduces wire count while maintaining the same semantics. The encoding uses `00` = normal, `01` = non-speculative, `10` = barrier (which implies non-speculative). In gem5, `insertBarrier()` at [inst_queue.cc:748-753](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L748-L753) calls both `memDepUnit[tid].insertBarrier()` and `insertNonSpec()` internally — a barrier is always non-speculative. The 2-bit encoding captures this semantic relationship: asserting barrier (`10`) without non-speculative (`01`) is an impossible state that the encoding prevents.
>
> **Note on `insertNonSpec()` dependency tracking:** In gem5,
> `insertNonSpec()` ([inst_queue.cc:707-745](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L707))
> deliberately **skips `addToDependents()`** — non-speculative instructions do
> NOT register dependency edges in the dependency graph. They only call
> `addToProducers()` (their dest regs are still tracked as producers) and
> `memDepUnit.insertNonSpec()` (for memory barriers). They also skip
> `addIfReady()` — they are not eligible for immediate issue even if sources
> are ready, but instead wait for an explicit commit signal (`iq_non_spec_seqnum`
> from the backward bus) to become schedulable via `scheduleNonSpec()`. A
> hardware implementation using the `iq_insert_qualifier` encoding must replicate
> this behavior: when the qualifier is `01` (non-spec) or `10` (barrier), do not
> register source-operand dependency edges.

> **Note on `iq_insert_qualifier = 10` (barrier) internal behavior:** In gem5, `insertBarrier()`
> ([inst_queue.cc:748-753](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L748-L753))
> is a superset of `insertNonSpec()`: it first calls
> `memDepUnit[tid].insertBarrier(barr_inst)` to register the barrier in the
> memory dependence unit, then delegates to `insertNonSpec(barr_inst)` for the
> IQ insertion. A hardware implementation must replicate this two-step behavior:
> when `iq_insert_qualifier = 10` (barrier) is asserted, the IQ must (1) insert the barrier into
> the MemDepUnit via `mdu_insert_barrier_req` (Section 3.3.15), and (2) insert
> the instruction into the IQ's non-speculative tracking structure.

**`instQueue->recordProducer(inst)`** — NOTE: implicit in IQ insert

Source: [inst_queue.hh:L302](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L302)

> **Note on `recordProducer()` vs `addToProducers()`:** In gem5, normal IQ inserts
> call `addToProducers()` internally at [inst_queue.cc:696](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L696)
> and [inst_queue.cc:736](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L736).
> The separate `recordProducer()` method is called **only for NOPs** that bypass
> IQ insertion (see [iew.cc:1058](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1058),
> where `add_to_iq = false`). For non-NOP instructions, `recordProducer()` is not
> called — the `insert()` path handles producer registration via `addToProducers()`.
> In hardware, this is implicit in the IQ insert operation: the instruction's
> destination physical registers are written into the wakeup CAM's producer table
> during insertion. No explicit `recordProducer` signal is needed — it is part of
> the semantics of `iq_insert_valid`.
>
> **Note on double-produce invariant:** In gem5, `addToProducers()` panics if
> the dependency graph entry for a destination register is already occupied
> ([inst_queue.cc:1521-1526](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1521)).
> This means two in-flight instructions must never claim the same physical
> destination register. A hardware implementation should treat a double-produce
> as a fatal error condition — the IQ dependency graph entry for a destination
> register must be empty when the instruction is inserted as a producer.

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
> ([inst_queue.hh:533](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)) — a separate structure
> from the main Scoreboard that receives the same update events. At insert time, the IQ performs a **two-level
> check** ([inst_queue.cc:1466-1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1466-L1475)):
> 1. First checks the instruction's own `_readySrcIdx` bits (set by Rename
>    querying the main Scoreboard at [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113))
> 2. Then checks its internal `regScoreboard` for registers that became ready
>    while the instruction was in flight between stages
>
> **`regScoreboard` update timing:** The IQ's internal `regScoreboard` is:
> - **Cleared** (set to `false` / busy) in `addToProducers()` at
>   [inst_queue.cc:1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531)
>   when an instruction is dispatched and claims a destination register.
> - **Set** (to `true` / ready) in `wakeDependents()` at
>   [inst_queue.cc:1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168)
>   after the producer completes and all dependents have been woken. This
>   shadows the main Scoreboard's `setReg()` call that happens in the Writeback
>   stage, ensuring the IQ's scheduling decisions use a locally-consistent view
>   of register readiness.
>
> **Hardware simplification:** This spec moves initialization to dispatch time
> (IQ queries Scoreboard directly in a single operation), which matches the natural
> hardware boundary where the IQ first sees the instruction. A hardware implementation
> may either (1) query the central Scoreboard at dispatch time, or (2) receive the
> initial ready bits from Rename along with the renamed instruction. The latter avoids
> a separate Scoreboard read port for the IQ.
>
> **Scoreboard query consumers:** The Scoreboard is queried by both Rename and IQ
> with different timing requirements — see Section 3.3.3 for the full analysis of
> read port sharing vs. separate ports.
>
> **HW Design Note on IQ regScoreboard squash behavior:** When a squash occurs,
> the IQ must invalidate all entries younger than the squash point. The IQ's
> internal `regScoreboard` does **not** need explicit rollback — it is implicitly
> corrected as follows: (1) squashed instructions' destination registers are
> removed from the IQ, so their `regScoreboard` entries (set to `false`/busy in
> `addToProducers()`) become stale but harmless (the physical registers will be
> reclaimed and eventually re-allocated, at which point `addToProducers()` will
> set them busy again); (2) the main Scoreboard's squash recovery `setReg` calls
> (Section 3.3.3) restore correct readiness state for non-squashed producers.
> The IQ's `regScoreboard` is a **separate structure** from the main Scoreboard that receives the same update events: it is updated on the
> same events as the main Scoreboard (producer dispatch clears, writeback sets),
> so squash recovery of the main Scoreboard does not require a separate IQ-side
> recovery pass.

##### IQ → Scoreboard (query at dispatch)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_valid` | `MaxDispatchWidth × MaxSrcRegs` | Query register readiness (one-time at dispatch) |
| `sb_query_phys_reg` | `MaxDispatchWidth × MaxSrcRegs × PhysRegIdWidth` | Physical register to check |

##### Scoreboard → IQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `sb_query_ready` | `MaxDispatchWidth × MaxSrcRegs` | Register is ready (available for reading) per query slot |

> **Width note — scalar vs. vectorized:** The IQ block spec defines `sb_query_*` signals as scalar (one query at a time), matching the sequential `addToDependents()` usage pattern. This top-level spec uses vectorized widths (`MaxDispatchWidth × MaxSrcRegs`) representing the full physical bundle. The two conventions are compatible — scalar describes per-slot semantics, vectorized describes the full interface. For configurations with `MaxRenameWidth ≥ 8`, Rename-initiated propagation (forwarding ready bits from Rename) eliminates this interface entirely. See Scoreboard block spec Section 2.6 and IQ block spec Section 3.3 for the full analysis.

---

#### 3.3.7 IQ → FUPool Interface

This section is the authoritative top-level reference for the FUPool interface. The detailed block-level specification is in [FUPool_Block_Spec.md](FUPool_Block_Spec.md).

##### IQ → FUPool (request)
| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `fu_alloc_req_valid` | 1 | Combinational | Request functional unit |
| `fu_alloc_op_class` | OpClassWidth | Combinational | Operation class needed |
| `fu_alloc_inst_seqnum` | SeqNumWidth | Combinational | Sequence number of the requesting instruction. Stored in the FUPool's per-FU `completionSeqNum` register at allocation time for later completion signaling. |
| `fu_free_req_valid` | 1 | Combinational | Free a functional unit (appended to `unitsToBeFreed`; actual free at end of cycle via `processFreeUnits()`). All frees are deferred to end-of-cycle — the deferred-free behavior is an implicit design invariant of this interface. |
| `fu_free_fu_idx` | FUIdxWidth | Combinational | FU index to free |
| `fu_squash_valid` | 1 | Combinational | Pipeline squash — cancel in-flight FU operations and free all busy FUs. Derived from backward bus `bc_iew_squash[tid]`. **Safe only for full pipeline flushes** — for per-thread squashes in SMT, the IQ must not assert this signal (see squash note below). |
| `fu_squash_seqnum` | SeqNumWidth | Combinational | Squash all instructions younger than this sequence number. The FUPool compares against `completionSeqNum[fu_idx]` for each active FU. |

##### FUPool → IQ (response)
| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `fu_alloc_resp_valid` | 1 | Combinational (same cycle) | Allocation result valid |
| `fu_alloc_fu_idx` | FUIdxWidth | Combinational | Allocated FU index (valid when `fu_alloc_resp_valid && !fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | Combinational | No FU in the pool provides this capability (gem5: `NoCapableFU = -2` at [fu_pool.hh:156](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L156)) |
| `fu_alloc_busy` | 1 | Combinational | FU exists but all are busy (gem5: `NoFreeFU = -1` at [fu_pool.hh:163](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L163)) |
| `fu_op_latency` | LatencyWidth | Combinational | Operation latency for allocated FU (`maxOpLatencies[opClass]`, pool-level maximum). Valid when allocation succeeds. |
| `fu_alloc_fu_pipelined` | 1 | Combinational | Per-FU pipelined flag for the allocated FU (`capabilityMatrix[fu_idx][opClass].pipelined`). Valid when allocation succeeds. The IQ uses this flag to determine whether to free the FU at issue time (pipelined) or at completion time (non-pipelined). This is a per-FU flag, not the pool-level `pipelined[opClass]` summary, allowing correct treatment of pipelined FUs in mixed pools. See FUPool block spec Sections 2.4 and 2.8. |
| `fu_actual_latency` | LatencyWidth | Combinational | Per-FU, per-opClass operation latency for the allocated FU (`capabilityMatrix[fu_idx][opClass].opLatency`). This is the actual latency used by the FUPool's internal completion counter, which may be shorter than the pool-level `fu_op_latency`. The IQ can use this for tighter wakeup scheduling. Valid when allocation succeeds. See FUPool block spec Sections 3.2 and 7.12. |
| `fu_complete_valid` | 1 | Combinational (same cycle as counter→0) | FU operation completed (latency counter reached 0) |
| `fu_complete_fu_idx` | FUIdxWidth | Combinational | Index of completed FU |
| `fu_complete_inst_seqnum` | SeqNumWidth | Combinational | Sequence number of completed instruction (sourced from `completionSeqNum[fu_idx]` loaded at allocation) |
| `fu_complete_free_fu` | 1 | Combinational | **Indicative signal** (not a command): `1` = this FU is non-pipelined (per-FU flag from `completionPipelined[fu_idx]`), and the FUPool is freeing it now as part of the completion process — the IQ must **not** issue a separate `fu_free_req_valid`; `0` = this FU is pipelined (per-FU flag), and was already freed at issue time via `fu_free_req_valid` — no additional free action is needed. Derived from per-FU `completionPipelined[fu_idx]` (stored at allocation time from `fu_alloc_fu_pipelined`), not the pool-level `pipelined[opClass]`. See FUPool block spec Sections 2.8 and 3.5. |

> **Note on `fu_alloc_no_need` removal:** The `NoNeedFU` condition (`opClass == No_OpClass`) is determined by the IQ **before** sending an allocation request — the FUPool never generates this response. The `fu_alloc_no_need` signal from the FUPool→IQ interface has been removed. The IQ skips the FU allocation request entirely for instructions that do not need an FU (e.g., NOPs, register move bypass). See FUPool block spec Sections 2.6 and 3.2.

> **Note on `fu_free_next_cycle` removal:** The `fu_free_next_cycle` signal has been removed from the IQ→FUPool interface. In gem5, `freeUnitNextCycle()` always defers the free to end-of-cycle ([fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193)), making the signal functionally constant (`1`). The deferred-free behavior is now an implicit design invariant: all `fu_free_req_valid` requests are processed at end-of-cycle via `processFreeUnits()`. See FUPool block spec Section 3.3.

> **Note on `fu_alloc_fu_pipelined` (per-FU vs pool-level):** The `fu_alloc_fu_pipelined` signal returns the **per-FU** `capabilityMatrix[fu_idx][opClass].pipelined` flag at allocation time, not the pool-level `pipelined[opClass]` flag (from `fuPool->isPipelined(opClass)` at [fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198)). This is a hardware improvement over gem5's C++ implementation, which uses the pool-level flag conservatively — when the pool contains a mix of pipelined and non-pipelined FUs for the same op class, the pool-level flag is `false`, causing the IQ to treat all FUs for that op class as non-pipelined. The per-FU flag allows the IQ to correctly free pipelined FUs at issue time even when non-pipelined FUs exist for the same op class, eliminating the throughput penalty for mixed pools. The per-FU flag is stored in `completionPipelined[fu_idx]` at allocation time for use at completion (see `fu_complete_free_fu`). See FUPool block spec Sections 2.4 and 2.8.

> **Note on FU completion timing:** In gem5, `FUCompletion` ([inst_queue.hh:185-213](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L185-L213)) is an `Event` scheduled at `curTick() + opLatency - 1` cycles. When it fires, it calls `processFUCompletion()` which places the instruction into the `instsToExecute` list. In hardware, this maps to a **per-FU completion counter** that decrements each cycle. The `fu_complete_valid`/`fu_complete_fu_idx`/`fu_complete_inst_seqnum` signals represent this completion event. For pipelined FUs, a new operation can be issued in the same cycle that the previous one completes; for non-pipelined FUs, the FUPool frees the FU internally on completion (signaled via `fu_complete_free_fu = 1`).

> **Note on `fu_complete_free_fu` flag:** In gem5, the `FUCompletion` event carries a `freeFU` flag ([inst_queue.hh:203](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L203)) that controls whether the FU is freed when the completion event fires. In hardware, `fu_complete_free_fu` is an **indicative signal** derived from the per-FU `completionPipelined[fu_idx]` register (stored at allocation time from `fu_alloc_fu_pipelined`), not the pool-level `pipelined[opClass]` flag. For **non-pipelined FUs** (`completionPipelined[fu_idx] == false`), `fu_complete_free_fu = 1` — the FUPool is freeing the FU as part of the completion process; the IQ must **not** issue a separate `fu_free_req_valid`. For **pipelined FUs** (`completionPipelined[fu_idx] == true`), `fu_complete_free_fu = 0` — the FU was already freed at issue time via `fu_free_req_valid`; no additional free action is needed. This per-FU derivation replaces gem5's pool-level `pipelined[opClass]` flag, eliminating the conservative treatment of pipelined FUs in mixed pools. See FUPool block spec Sections 2.4, 2.8, and 3.5.

> **Note on squash:** The FUPool uses an **eager-free** squash policy: when `fu_squash_valid` is asserted, all in-flight FU operations for instructions younger than `fu_squash_seqnum` are cancelled immediately, completion counters are cleared, and busy flags are released. This differs from gem5's lazy-free behavior where squashed FUCompletion events still fire and FUs are freed lazily. **SMT limitation:** Because sequence numbers are globally unique across all threads, `fu_squash_valid` frees ALL FUs with `completionSeqNum > fu_squash_seqnum` regardless of thread — it is safe only for **full pipeline flushes** where all threads are squashed. For per-thread squashes in SMT systems, the IQ must not assert `fu_squash_valid` and must instead ignore completions for squashed instructions (matching gem5's C++ behavior). See FUPool block spec Sections 2.9, 3.4, and 7.8.

###### gem5 Function Call Mapping

**`fuPool->getUnit(opClass)` → returns `fu_idx`**

Source: [fu_pool.hh:178](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L178), [fu_pool.cc:165](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L165)

In hardware, the `seqNum` parameter is added to the interface (`fu_alloc_inst_seqnum`) since the FUPool must track which instruction owns each FU for completion signaling.

**`fuPool->freeUnitNextCycle(fu_idx)`**

Source: [fu_pool.hh:181](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L181), [fu_pool.cc:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L193)

**`fuPool->processFreeUnits()`**

Source: [fu_pool.cc:200](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L200)

**`fuPool->getOpLatency(opClass)` → returns `Cycles`**

Source: [fu_pool.hh:193](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L193)

**`fuPool->isPipelined(opClass)` → returns `bool`**

Source: [fu_pool.hh:198](file:///home/cp/gem5/src/cpu/o3/fu_pool.hh#L198)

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
>
> **HW Design Note on memory replay/retry paths:** In gem5, there are four
> distinct paths for handling memory instruction failures, which a hardware
> implementation must differentiate:
>
> 1. **Reschedule** (`rescheduleMemInst()` at [inst_queue.cc:1198-1208](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1198-L1208)):
>    Marks a memory instruction for later re-issue. Called for: (a) **partial
>    store-to-load forwarding** — a store partially overlaps the load's address
>    but does not fully cover it ([lsq_unit.cc:1574](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1574));
>    (b) **strictly-ordered loads** not yet at commit head
>    ([lsq_unit.cc:1359](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1359)).
>    The instruction is marked as needing re-issue but is NOT immediately
>    scheduled back onto the ready list.
>
> 2. **Replay** (`replayMemInst()` at [inst_queue.cc:1211-1214](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1211-L1214)):
>    Triggers the memory dependence unit to put all previously rescheduled
>    instructions back onto the ready list. Called when the blocking store
>    completes ([lsq_unit.cc:1078](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1078),
>    [lsq_unit.cc:1201](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1201)), or
>    when a strictly-ordered load is cleared at commit. This is the **second
>    phase** of the two-phase reschedule→replay protocol.
>
> 3. **Retry** (`retryMemInst()` at [inst_queue.cc:1234-1237](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1234-L1237)):
>    When a D-cache NAK occurs and the cache is NOT blocked, the instruction is
>    pushed onto a retry list for re-issue next cycle
>    ([lsq_unit.cc:1625](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1625)).
>
> 4. **Block** (`blockMemInst()` at [inst_queue.cc:1223-1231](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1223-L1231)):
>    When a D-cache NAK occurs and the cache IS blocked, the instruction is
>    blocked indefinitely until `cacheUnblocked()` is called
>    ([lsq_unit.cc:1627](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1627)),
>    which moves all blocked instructions to the retry list.
>
> **Note on blocked store retry path:** The LSQ block spec identifies a fifth
> path — **blocked store retry** — which is a store-specific mechanism distinct
> from the load retry/block paths above. The store retry path uses
> `writebackBlockedStore()` which is called from `writebackStores()` (when
> `isStoreBlocked` is true) and from `recvRetry()`. Unlike the load paths which
> go through the IQ's retry/blocked lists, the store retry path is handled
> entirely within the LSQ via the `isStoreBlocked` flag and the `storeWBIt`
> iterator. A hardware implementation must implement all five paths.
>
> **Note:** Memory ordering violations (store-to-load ordering detected at
> execute) follow a completely different path: they trigger a **full pipeline
> squash** via `squashDueToMemOrder()` at [iew.cc:1334-1337](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1334-L1337),
> not a reschedule. The `lsq_store_violation` signal in this interface triggers
> the squash path, while the `mdu_violation_valid` signal (Section 3.3.15) trains
> the StoreSet predictor to avoid future violations.
>
> **HW Design Note on LSQ squash handling:** When a squash occurs (signaled via
> `bc_iew_squash` or `bc_rob_squashing`), the LSQ must invalidate all loads and
> stores younger than the squash point (`squashedSeqNum`). In gem5, this is done
> by walking the LQ and SQ and calling `squash()` on each entry with
> `seqNum > squashed_seq_num` ([lsq_unit.cc](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc)).
> A hardware implementation must replicate this: the LQ and SQ are walked at
> `SquashWidth` entries per cycle (Section 5.1), and entries younger than the
> squash point are invalidated. In-flight D-cache requests from squashed loads
> must be cancelled or their responses discarded. Squashed stores that were
> already committed to the SQ but not yet written to D-cache are simply
> invalidated. Any LL/SC reservations younger than the squash point must also
> be cleared.

##### IEW → LSQ (insert / execute / commit)
| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_load_valid` | 1 | Insert load into LQ |
| `lsq_insert_load_inst` | DynInstWidth | Load instruction |
| `lsq_insert_store_valid` | 1 | Insert store into SQ |
| `lsq_insert_store_inst` | DynInstWidth | Store instruction |
| `lsq_insert_is_atomic` | 1 | Insert as atomic (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_store_cond`. |
| `lsq_insert_is_store_cond` | 1 | Insert as store conditional (non-speculative store; goes to SQ + IQ non-speculative). Mutually exclusive with `lsq_insert_is_atomic`. In gem5, store conditionals are a subset of stores — both go to SQ via `insertStore()` — but store conditionals use `insertNonSpec()` for IQ insertion instead of `insert()`. |
| `lsq_insert_thread` | ThreadIdWidth | Thread ID for the inserted instruction |
| `lsq_execute_req_valid` | 1 | Request load/store execution |
| `lsq_execute_is_load` | 1 | 1=Load execution, 0=Store execution (selects internal LSQ path: loads perform store-to-load forwarding check before D-cache; stores compute address and wait for commit) |
| `lsq_execute_inst` | DynInstWidth | Instruction to execute |
| `lsq_commit_load_seqnum` | SeqNumWidth | Commit loads up to this seqNum |
| `lsq_commit_store_seqnum` | SeqNumWidth | Commit stores up to this seqNum |
| `lsq_commit_thread` | ThreadIdWidth | Thread ID for commit operations |
| `lsq_writeback_req` | 1 | Request store writeback to D-cache |
| `lsq_squash_seqnum` | SeqNumWidth | Sequence number for squash operation. All instructions with `seqNum > lsq_squash_seqnum` are invalidated in the LQ and SQ (subject to `canWB` survival for committed stores). |
| `lsq_squash_thread` | ThreadIdWidth | Thread ID for the squash operation |

> **HW Design Note on TSO single-store-in-flight constraint:** Under TSO
> (Total Store Order) memory ordering, the LSQ must enforce that at most one
> store is in flight to the D-cache at a time. In gem5, this is implemented
> via a `storeInFlight` boolean flag ([lsq_unit.hh:514](file:///home/cp/gem5/src/cpu/o3/lsq_unit.hh#L514))
> that gates the `writebackStores()` loop condition at
> [lsq_unit.cc:823](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L823):
> `((!needsTSO) || (!storeInFlight))`. The flag is set when a store packet is
> sent to the cache ([lsq_unit.cc:1093](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1093))
> and cleared when the store response returns
> ([lsq_unit.cc:1207](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1207)).
> A hardware implementation targeting TSO must replicate this: even if D-cache
> store ports are available, only one store may be outstanding at a time. This
> constraint does not apply under relaxed memory models (e.g., ARM's weak
> ordering).
>
> **HW Design Note on store writeback pipeline delay:** In gem5,
> `writebackStores()` is called **before** `commitStores()` within the same
> IEW tick ([iew.cc:1480](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1480) vs
> [iew.cc:1494](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494)). This means
> stores committed in cycle N are not written back to the D-cache until cycle
> N+1 at the earliest (the writeback uses "leftover bandwidth" from the current
> tick). A hardware implementation must account for this one-cycle pipeline delay
> between the commit marking and the actual D-cache writeback. The
> `lsq_writeback_req` signal above represents the writeback request, which is
> asserted one or more cycles after the store's commit signal.

##### LSQ → IEW (response / status)
| Signal | Width | Description |
|--------|-------|-------------|
| `lsq_insert_ack` | 1 | Insertion acknowledged |
| `lsq_insert_full` | 1 | LSQ full (insertion rejected) |
| `lsq_execute_resp_valid` | 1 | Execute result valid. **Timing depends on execution path** (6 timing classes; see LSQ block spec Section 3.2 for the authoritative timing classification table): (1) **Store-to-load forwarding (SQ hit):** combinational, `DTLB_HIT_CYCLES + FORWARDING_LATENCY` cycles after request. (2) **D-cache load (no SQ hit):** asynchronous, `DCACHE_HIT_CYCLES` cycles (hit) or variable (miss). (3) **Store execute:** combinational, 0 cycles (same cycle, address compute only). (4) **AMO execute:** combinational, 0 cycles (address compute) + asynchronous second response with old memory value via `recvTimingResp()`. (5) **Predicated-false load:** combinational, 0 cycles (no D-cache access). (6) **Load prefetch:** asynchronous, same as D-cache load. `FORWARDING_LATENCY = 1` is recommended for `SQSize ≥ 16` (see LSQ block spec Section 2.24.5). See Section 3.3.9 for the `DCACHE_HIT_CYCLES` design parameter. |
| `lsq_execute_resp_is_load` | 1 | Response is for a load (1) or store (0). Distinguishes response semantics: for loads, `lsq_execute_result` carries the loaded data (arriving asynchronously from D-cache via `completeAcc()`); for stores, `lsq_execute_result` is unused and only `lsq_execute_fault` is meaningful (the store computed its effective address but does not return data). AMOs follow the store path but also produce a load-like result (previous memory value) in `lsq_execute_result`. |
| `lsq_execute_fault` | FaultWidth | Fault from memory access |
| `lsq_execute_result` | DataWidth | Load result data (valid only for loads and AMOs; unused for stores) |
| `lsq_free_lq_entries` | log2(LQSize+1) | Available LQ entries |
| `lsq_free_sq_entries` | log2(SQSize+1) | Available SQ entries |
| `lsq_store_violation` | 1 | Memory ordering violation detected |
| `lsq_store_violator_seqnum` | SeqNumWidth | Sequence number of the violating load instruction. Valid only when `lsq_store_violation = 1`. **One-shot signal:** Calling `getMemDepViolator()` clears the violation flag, so this signal is valid for exactly one cycle per violation event. The consumer (IEW) must capture the seqNum in the same cycle. **Hardware alternative:** A sticky-bit design where `lsq_store_violation` remains asserted until explicitly cleared by `lsq_store_violation_ack` from IEW is recommended for hardware implementations — it relaxes the timing constraint at the cost of one additional signal per thread. |
| `lsq_forwarding_data` | DataWidth | Store-to-load forwarded data |
| `lsq_forwarding_valid` | 1 | Forwarding data is valid |
| `lsq_writeback_req_to_dcache` | 1 | Store writeback to D-cache port |
| `lsq_writeback_addr` | AddrWidth | Store address |
| `lsq_writeback_data` | DataWidth | Store data |
| `lsq_writeback_size` | SizeWidth | Store size |
| `lsq_load_retry_valid` | 1 | Load instruction should be retried next cycle (D-cache NAK, cache not blocked) |
| `lsq_load_retry_seqnum` | SeqNumWidth | Sequence number of the load to retry |
| `lsq_load_block_valid` | 1 | Load instruction is blocked indefinitely until D-cache unblocks |
| `lsq_load_block_seqnum` | SeqNumWidth | Sequence number of the blocked load |
| `lsq_load_retry_ready` | 1 | D-cache has unblocked; all blocked loads should be moved to the retry list |
| `lsq_update_next_cycle` | 1 | LSQ internal state changed this cycle; IEW must update LSQ-related state on the next cycle |
| `lsq_drain_done` | MaxThreads | Per-thread drain status. Asserted when both LQ and SQ are empty and no in-flight requests exist |
| `lsq_squash_complete` | MaxThreads | Per-thread squash walk completion handshake for multi-cycle squash |
| `mdu_violation_valid` | 1 | Violation notification from LSQ to IEW for StoreSet predictor training. This is a side-channel distinct from `lsq_store_violation` (which triggers the pipeline squash via `bc_mem_violation`). The full routing path is: LSQ → IEW (this signal) → IQ → MemDepUnit (see Section 3.3.15 for the IQ→MemDepUnit segment). Valid for one cycle per violation event. See LSQ block spec Section 3.2 for the detailed routing diagram. |

###### gem5 Function Call Mapping

**`lsq->insertLoad(inst)` / `lsq->insertStore(inst)`**

Source: [inst_queue dispatch path in iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)

**`lsq->executeLoad(inst)` → returns `Fault` / `lsq->executeStore(inst)` → returns `Fault`**

Source: [lsq.hh](file:///home/cp/gem5/src/cpu/o3/lsq.hh), called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc)

**`lsq->writebackStores()`**

Source: Called from [iew.cc](file:///home/cp/gem5/src/cpu/o3/iew.cc) during tick

> **HW Design Note on LL/SC (Load-Linked / Store-Conditional) protocol:**
> In gem5, LL/SC is managed by the LSQ via `handleLockedWrite()`
> ([lsq_unit.cc](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc)). The protocol
> requires three signals for hardware implementation:
>
> - **LL set reservation:** When a load-linked instruction executes, the LSQ
>   records the linked address. Use `lsq_ll_set_reservation` with the load's
>   address as payload.
> - **SC check reservation:** When a store-conditional executes, the LSQ checks
>   whether the linked address still matches and the reservation is valid. Use
>   `lsq_sc_check_reservation` returning a boolean pass/fail.
> - **SC clear reservation:** Any remote store or cache eviction that matches
>   the linked address must clear the reservation. Use
>   `lsq_ll_clear_reservation` (triggered from D-cache snoop path or squashes).
>
> The linked address and reservation flag are per-thread state internal to the
> LSQ. On squashes, reservations younger than the squash point are cleared.

> **HW Design Note on AMO (Atomic Memory Operation) completion:**
> In gem5, AMOs are dispatched as stores to the SQ (for address tracking) and
> simultaneously as non-speculative entries in the IQ. They follow the **store
> execution path** through the LSQ (`lsq_execute_req` with writeback to D-cache),
> but produce a **load-like result** (the previous memory value) that must be
> written back to the destination register. The `lsq_execute_resp_valid` signal
> with `lsq_execute_result` provides this value. A hardware implementation
> must route the AMO read result (old value) from the LSQ execute response
> to the writeback→PhysRegFile data path, in addition to the store writeback
> to D-cache. AMOs are non-speculative — they are issued only after all prior
> instructions have committed — so they do not participate in squash recovery.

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
| `dcache_req_byte_enable` | MaxDataBytes | Byte enable mask for partial writes. For normal stores, derived from `dcache_req_size`; for masked stores, independently set by ISA |
| `dcache_req_tid` | ThreadIdWidth | Thread ID for per-thread port accounting and response routing in SMT configurations |

##### D-Cache → LSQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_resp_valid` | 1 | Response valid |
| `dcache_resp_data` | DataWidth | Load data |
| `dcache_resp_fault` | FaultWidth | Fault encountered |
| `dcache_resp_retry` | 1 | Retry request later |
| `dcache_req_retry` | 1 | Per-port retry grant from D-cache. Indicates the D-cache can now accept a previously NAK'd request |
| `dcache_resp_stall` | 1 | Back-pressure from LSQ response buffer to D-cache. Asserted when the LSQ's response buffer is full |

> **Note on D-cache port model:** In gem5, the D-cache has **separate load and
> store port counts** ([lsq.hh:926-936](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L926-L936)):
> `cacheLoadPorts`/`usedLoadPorts` and `cacheStorePorts`/`usedStorePorts`.
> The `dcache_req_is_load` signal above selects between load and store request
> types, but a hardware implementation must also expose port availability to
> the LSQ for arbitration — see Section 3.3.20 for the port status signals
> (`dcache_load_ports_free`, `dcache_store_ports_free`).

> **Design parameter on D-cache hit latency:** `DCACHE_HIT_CYCLES` — the number
> of cycles from `dcache_req_valid` assertion to `dcache_resp_valid` for a cache
> hit. In gem5, the D-cache uses an asynchronous timing model: the cache model
> calls back via `recvTimingResp()` at [lsq_unit.cc:91](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L91)
> whenever the response is ready, with latency delegated entirely to the external
> cache configuration. A hardware implementation must fix this latency. A
> single-cycle hit (`DCACHE_HIT_CYCLES = 1`) simplifies the LSQ state machine
> (load result available next cycle, enabling single-cycle load-to-use). A
> multi-cycle hit requires additional pipeline staging between LSQ execute and
> result writeback, and increases the load replay window. Store-to-load
> forwarding (SQ hit) is combinational in gem5 — same-cycle at
> [lsq_unit.cc:1543](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1543).
> A hardware implementation should treat forwarding latency as parameterizable
> via `FORWARDING_LATENCY` (0 or 1 cycle); `FORWARDING_LATENCY = 1` is
> recommended for `SQSize ≥ 16` (see LSQ block spec Section 2.24.5 for rationale).

---

#### 3.3.10 IEW/Writeback → Scoreboard Interface

> **Note on pinned-writes handling:** In gem5, `writebackInsts()` at
> [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) calls
> `scoreboard->setReg()` only when `inst->getNumPinnedWritesToComplete() == 0`.
> Pinned writes are used for multi-register destination instructions (e.g., ARM
> vector operations that produce multiple destination physical registers across
> several micro-ops). The `getNumPinnedWritesToComplete()` counter tracks how
> many remaining writeback events are pending for the instruction; the Scoreboard
> is only updated when the **last** pinned write completes. A hardware
> implementation must replicate this gating: the `wb_sb_set_req_valid` signal
> should only be asserted when the instruction's pinned-write counter reaches
> zero. The pinned-writes counter is tracked **IEW-internally** — the Scoreboard
> only receives the gated `wb_sb_set_req_valid` signal. See IEW block spec
> Section 3.9 and Scoreboard block spec Section 3.7 for the full specification.
>
> **Note on pinned-writes two-step flow and timing dependency:** The pinned-write
> counter is decremented in `InstructionQueue::wakeDependents()`
> ([inst_queue.cc:1127](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1127)),
> **not** in the writeback logic itself. The writeback logic only **checks**
> the counter value. This creates a same-cycle timing dependency: `wakeDependents()`
> must execute before the Scoreboard update check within the same cycle. In a
> hardware implementation, this means the IQ wakeup path (which decrements the
> counter) must complete in the phase of the cycle that precedes the Scoreboard
> write port assertion. If the IQ and Scoreboard are in different clock domains
> or if the wakeup path is pipelined across two cycles, the writeback logic must
> maintain a local copy of the pinned-write counter and decrement it based on
> IQ wakeup acknowledgments, rather than reading the counter from the IQ
> directly.

##### IEW → Scoreboard (set ready — writeback path)
> **Note on signal naming:** The `wb_sb_set_*` signals below are the **writeback** path
> (IEW→Scoreboard), distinct from the `sb_set_*` signals in Section 3.3.3 which are
> the **Rename squash recovery** path (Rename→Scoreboard). Both paths write to the same
> Scoreboard but originate from different producers. A hardware implementation must
> arbitrate between these two write ports.
>
> **Scoreboard write port arbitration priority:** The Scoreboard has **three**
> write sources that must be arbitrated:
> 1. **Rename squash recovery `setReg`** (Section 3.3.3, `sq_sb_set_req_valid`) —
>    restores correct architectural state by rolling back speculative mappings.
>    **Highest priority** — must take precedence over all other writes.
> 2. **Rename `unsetReg`** (Section 3.3.3, `sb_unset_req_valid`) — marks a
>    destination register as busy when allocated at rename time. This is a
>    "clear" (busy) operation, semantically distinct from the two "set" (ready)
>    operations below.
> 3. **Writeback `setReg`** (this section, `wb_sb_set_req_valid`) — marks a
>    register as ready after execution completes. **Lowest priority**.
>
> When sources (1) and (3) attempt to write the same Scoreboard entry in the
> same cycle, **squash recovery must take priority**. During a squash, the
> recovery `setReg` calls are restoring correct architectural state; a concurrent
> writeback `setReg` from a squashed instruction would be stale and incorrect.
> In gem5, this priority is implicit because squash recovery runs in Rename
> before writeback processing in IEW within the same tick, but a hardware
> implementation with parallel pipelines must make this priority explicit.
>
> Source (2) (`unsetReg`) does not conflict with sources (1) or (3) in normal
> operation: `unsetReg` clears a bit while `setReg` sets it. However, if a
> register is both allocated (unset) and squash-recovered (set) in the same
> cycle — which can happen when a squash redirects Rename while new
> destinations are being allocated — the squash recovery (priority 1) must take
> priority over the unset (priority 2), since the squashed allocation is being
> rolled back.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_sb_set_req_valid` | `wbWidth × MaxDestRegs` | Mark register as ready per slot (assert only when `pinnedWritesToComplete == 0`, gated by the IEW writeback logic — see Scoreboard block spec Section 2.4 for the gating flow) |
| `wb_sb_set_phys_reg` | `wbWidth × MaxDestRegs × PhysRegIdWidth` | Physical register to set ready per slot |

> **Width note — scalar vs. vectorized:** The IEW block spec previously used scalar widths (width 1 / `PhysRegIdWidth`) and has been updated to vectorized widths (`wbWidth × MaxDestRegs` / `wbWidth × MaxDestRegs × PhysRegIdWidth`) to match this top-level spec and the physical interface where all destination registers of all writeback instructions are presented simultaneously.
>
> **Note on pinned-writes tracking approach:** The pinned-writes counter is tracked **IEW-internally** (approach (a)) — the check `pinnedWritesToComplete == 0` is performed before asserting `wb_sb_set_req_valid`, matching gem5 C++ behavior at [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416). This is the **required** approach per the Scoreboard block spec §3.7. Approach (b) (passing a `wb_sb_set_pinned_writes_remaining` signal to the Scoreboard for internal tracking) is **not recommended** — it adds per-register counter state to the Scoreboard, increasing area and complexity. All block specs now consistently use approach (a). See Scoreboard block spec Section 3.7 and IEW block spec Section 3.9 for the full specification.

---

#### 3.3.11 IEW/Execute → PhysRegFile Interface

> **Note on dimensions:** The interface below uses `MaxWidth × MaxSrcRegs` for
> read signals — each source operand of each issued instruction consumes one read
> port. This matches the PhysRegFile block spec per-source-operand port model.
> See [PhysRegFile_Block_Spec.md](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec/PhysRegFile_Block_Spec.md)
> Section 3 for the full per-operand decomposition and Section 6 for the per-class
> port banking strategy.
>
> **Note on register file port banking:** A real register file has limited read
> ports (typically 2–4 per source operand per bank). A hardware implementation
> must either: (1) bank the register file by register class (int, float, vector,
> etc.) with separate ports per bank, (2) use operand forwarding to bypass the
> register file for back-to-back dependent instructions, or (3) schedule
> register file access across multiple cycles. The `rf_read_req_valid` array
> represents logical requests that are arbitrated by the register file's port
> structure.
>
> **Note on wide register support:** The `rf_read_data` and `rf_write_data` signals
> carry `DataWidth` (scalar register width) per channel. Wide registers (vector,
> predicate, matrix) use either: (1) `WIDE_REGISTER_MODE = WIDE_BUS` with
> extended `MaxDataWidth` data paths, (2) `WIDE_REGISTER_MODE = MULTI_BEAT` with
> a beat-counting protocol over the `DataWidth` bus, or (3) `WIDE_REGISTER_MODE =
> DEDICATED_PORT` with separate wide-register ports. See
> [PhysRegFile_Block_Spec.md](file:///home/cp/gem5/src/cpu/pyo3/docs/block_spec/PhysRegFile_Block_Spec.md)
> Sections 2.3, 3.4, and 3.5 for the multi-beat protocol and Section 7 for
> `WIDE_REGISTER_MODE`/`WideBeats` parameters.
>
> ##### Execute → PhysRegFile (read)
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × 1 | Execute → PhysRegFile | Per-source-operand read request valid |
> | `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | Execute → PhysRegFile | Physical register to read per source operand |
> | `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | Execute → PhysRegFile | Register class per source operand (for sub-file dispatch) |
> | `rf_read_ready` | 1 | PhysRegFile → Execute | Read port ready (backpressure) |
>
> ##### PhysRegFile → Execute (read data response)
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | PhysRegFile → Execute | Read data for each accepted source operand |
> | `rf_read_data_valid` | 1 | PhysRegFile → Execute | Read data valid (used when `RF_READ_LATENCY ≥ 1`; **omitted when `RF_READ_LATENCY = 0`**) |
> | `rf_ecc_corrected` | 1 | PhysRegFile → Execute | Pulse: single-bit ECC error was corrected on the current read data |
> | `rf_ecc_uncorrectable` | 1 | PhysRegFile → Execute | Pulse: uncorrectable (double-bit) ECC error detected on the current read data |
>
> ##### Writeback → PhysRegFile (write)
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `rf_write_req_valid[WritebackWidth]` | WritebackWidth × 1 | Writeback → PhysRegFile | Per-writeback-slot write request valid |
> | `rf_write_phys_reg[WritebackWidth]` | WritebackWidth × PhysRegIdWidth | Writeback → PhysRegFile | Destination physical register per slot |
> | `rf_write_data[WritebackWidth]` | WritebackWidth × DataWidth | Writeback → PhysRegFile | Data to write per slot |
> | `rf_write_reg_class[WritebackWidth]` | WritebackWidth × RegClassWidth | Writeback → PhysRegFile | Register class per slot (for sub-file dispatch) |
> | `rf_write_byte_enable[WritebackWidth]` | WritebackWidth × MaxDataWidth/8 | Writeback → PhysRegFile | Per-byte write enable mask per slot |
>
> ##### Writeback → PhysRegFile (wide register multi-beat write)
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `rf_write_wide_valid` | 1 | Writeback → PhysRegFile | Wide write in progress |
> | `rf_write_wide_phys_reg` | PhysRegIdWidth | Writeback → PhysRegFile | Destination physical register for the wide write (held stable across all beats) |
> | `rf_write_wide_beat` | log2(WideBeats) | Writeback → PhysRegFile | Beat index (0 to WideBeats-1) |
> | `rf_write_wide_data` | DataWidth | Writeback → PhysRegFile | Beat data |
> | `rf_write_wide_byte_enable` | DataWidth/8 | Writeback → PhysRegFile | Per-byte write enable mask for current beat |
> | `rf_write_wide_last` | 1 | Writeback → PhysRegFile | Last beat indicator |
>
> Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`.
>
> ##### PhysRegFile → Execute (wide register multi-beat read response)
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `rf_read_wide_valid` | 1 | PhysRegFile → Execute | Wide read response in progress |
> | `rf_read_wide_beat` | log2(WideBeats) | PhysRegFile → Execute | Beat index (0 to WideBeats-1) |
> | `rf_read_wide_data` | DataWidth | PhysRegFile → Execute | Beat data |
> | `rf_read_wide_last` | 1 | PhysRegFile → Execute | Last beat indicator |
>
> Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`.
>
> ##### Design Invariants
>
> - **No double-write:** No two writeback slots in the same cycle may target the
>   same physical register. The writeback stage must enforce this invariant,
>   either by ensuring the IQ never issues instructions with conflicting
>   destinations in the same issue group, or by comparing destination registers
>   at writeback and deferring one write to the next cycle.
> - **Pinned-write metadata ownership:** The pinned-write counter
>   (`pinnedWritesToComplete`) is maintained by the IEW writeback logic, not by
>   the PhysRegFile. The Scoreboard update (`wb_sb_set_req_valid`) is gated by
>   `pinnedWritesToComplete == 0` in the IEW writeback stage. The PhysRegFile
>   itself has no pinned-write awareness — it is a pure data storage element that
>   writes whatever data is presented. See IEW block spec Section 2.4.1 and the
>   Scoreboard block spec Section 2.4 for the full gating flow.
>
> ##### gem5 Function Call Mapping
>
> **`cpu->getReg(phys_reg)` → returns `RegVal`**
>
> Source: [regfile.hh:L173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173)
>
> **`cpu->setReg(phys_reg, val)`**
>
> Source: [regfile.hh:L263](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263)
>
> > Note: Architectural register state is maintained implicitly: the RenameMap
> > tracks arch→phys mappings, and the PhysRegFile contains the actual data values.
> > Commit updates RenameMap to point to the committed physical register and reclaims
> > the old physical register (via FreeList). There is no explicit `getArchReg`/
> > `setArchReg` call in gem5 commit.

---

#### 3.3.12 Commit ↔ ROB Interface

##### Commit → ROB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_req` | 1 | Retire head instruction(s) |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_count` | log2(commitWidth+1) | Number of instructions to retire (up to `commitWidth`) |
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |
| `rob_find_req` | 1 | Find instruction by seqNum |
| `rob_find_thread` | ThreadIdWidth | Thread ID for find operation |
| `rob_find_seqnum` | SeqNumWidth | Sequence number to find |
| `rob_clear_can_commit_req` | 1 | Clear `canCommit` flag on head instruction (used when non-speculative instruction at ROB head has not yet executed) |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Thread ID for clear canCommit |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | Sequence number of the entry to clear (always the head instruction's seqnum — ROB block spec §2.6.3 mandates head_ptr short-circuit, bypassing associative lookup) |

##### ROB → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction data |
| `rob_head_ready` | 1 | Head instruction ready to commit |
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty) |
| `rob_retire_ack` | 1 | Retire acknowledged |
| `rob_retire_count_actual` | log2(commitWidth+1) | Number of instructions actually retired this cycle |
| `rob_squash_ack` | 1 | Squash completed |
| `rob_find_inst` | DynInstWidth | Found instruction |
| `rob_can_commit` | 1 | Some head is committable |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries (per thread) |
| `rob_youngest_seqnum` | SeqNumWidth | Sequence number of the youngest (most recently inserted) instruction per thread. Used by Commit for squash validation (`squashedSeqNum <= rob_youngest_seqnum`). See ROB block spec §2.2 for ownership rationale. |
| `rob_entries_changed` | MaxThreads | Per-thread pulsed signal asserted for one cycle when `count[tid]` changes (insert, retire, squash completion). Used by Commit to gate `checkEmptyROB` and broadcast free-entry counts to IEW. See ROB block spec §2.10 for capture requirement. |
| `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | Per-thread head readiness vector. Replaces global `rob_head_ready` for SMT thread selection. See ROB block spec §2.3.1 for the global pointer elimination rationale. |
| `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | Per-thread head validity vector. Replaces global `rob_head_valid` for SMT thread selection. |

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
| `cmt_map_set_req_valid[commitWidth × MaxDestRegs]` | `commitWidth × MaxDestRegs` | Per-slot set committed mapping. Each slot corresponds to one destination register of one committing instruction. |
| `cmt_map_arch_reg[commitWidth × MaxDestRegs]` | `RegIdWidth × commitWidth × MaxDestRegs` | Architectural register per slot (flattened index across all register classes) |
| `cmt_map_phys_reg[commitWidth × MaxDestRegs]` | `PhysRegIdWidth × commitWidth × MaxDestRegs` | Physical register per slot (committed mapping) |
| `cmt_map_is_commit` | 1 | When asserted, this `setEntry()` is a commit update — update both speculative and architectural maps. **Granularity:** This is a **global cycle qualifier** (1 bit for all slots), not a per-slot signal. In any given cycle, either all `setEntry` operations are commit updates (Commit driving `cmt_map_set_req_valid`) or all are squash-recovery updates (Rename driving `rmap_set_*`), never both simultaneously for the same thread. See RenameMap block spec Section 3.2.1. |

##### RenameMap → Commit (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_map_set_ack` | 1 | Set mapping acknowledged |

---

#### 3.3.14 Commit → FreeList Interface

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
> **Critical distinction — two register reclamation paths:** There are two
> fundamentally different reclamation paths, and the spec must keep them separate:
>
> 1. **Commit-time reclamation (immediate):** When an instruction commits, its
>    `prevPhysReg` (the old mapping that is now dead because the new mapping has
>    been committed) is freed **immediately** to the FreeList. This is safe because
>    no instruction can reference the old mapping after commit. In gem5, this is
>    done by `Rename::removeFromHistory()` at [rename.cc:1030](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1030):
>    `freeList->addReg(hb_it->prevPhysReg)`. In this spec, Commit performs this
>    directly via `cmt_fl_free_req(prevPhysReg)` signals below.
>
> 2. **Squash-time reclamation (delayed via `freeingInProgress`):** When a squash
>    occurs, the squashed instruction's `newPhysReg` (the register that was
>    **allocated** to it but never committed) goes into a per-thread
>    `freeingInProgress` buffer for **delayed** reclamation. This is necessary
>    because the register may still be read by in-flight instructions in IEW that
>    have not yet been squashed. In gem5, this is done by `Rename::doSquash()` at
>    [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966):
>    `freeingInProgress[tid].push_back(hb_it->newPhysReg)`. The buffer is drained
>    to the FreeList only after the squash is confirmed (see the three-phase
>    protocol below).
>
> **Note on squash recovery for the rename map:** Since this spec removes the
> Rename history buffer, squash recovery for the speculative rename map must
> be handled differently. In gem5, `Rename::doSquash()`
> ([rename.cc:933-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L933-L988)) walks
> the history buffer from the **newest** entry toward the oldest (since entries
> are inserted via `push_front` at [rename.cc:1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1153),
> `begin()` points to the newest entry), removing entries with
> `instSeqNum > squashed_seq_num`, and calling
> `renameMap[tid]->setEntry(hb_it->archReg, hb_it->prevPhysReg)` to restore
> old mappings. This spec replaces the history buffer with ROB-based recovery —
> see the proposed algorithm below and the recommended `freeingInProgress`
> hardware mechanism (which handles the delayed reclamation that gem5's
> `doSquash()` performs via `freeingInProgress[tid]` at
> [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)).
>
> **Proposed ROB-based squash recovery algorithm:** In this hardware-friendly
> spec, the ROB replaces the Rename history buffer as the data source for squash
> recovery. Each ROB entry carries `robhi_prev_phys_reg` (Section 3.4.15) for
> each destination register, which records the previous physical register
> mapping.
>
> 1. **Trigger:** Squash at sequence number `SQ`.
> 2. **Rename map restoration:** Walk the ROB from the entry with `seqNum = SQ`
>    **toward the tail** (newer/younger entries, larger seqNums), at
>    `SquashWidth` entries per cycle. For each entry, issue
>    `rmap_set_req(archReg, prevPhysReg)` for all destination registers
>    **where `phys_dest_reg != prev_phys_reg`** — this guard skips misc/zero
>    registers where no actual rename occurred (in gem5,
>    `Rename::doSquash()` at [rename.cc:957](file:///home/cp/gem5/src/cpu/o3/rename.cc#L957)
>    has the same guard: `if (hb_it->newPhysReg != hb_it->prevPhysReg)`).
>    Similarly, only add to `freeingInProgress` entries where this guard holds.
>    **Note on traversal direction vs. gem5:** This ROB walk traverses from
>    older toward newer entries (toward the tail), undoing progressively younger
>    mappings. In contrast, gem5's `Rename::doSquash()` at
>    [rename.cc:936-966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L936) walks
>    the **history buffer** from `begin()` (newest, because entries are inserted
>    via `push_front` at [rename.cc:1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1153))
>    toward `end()` (oldest), undoing the youngest mappings **first**. The
>    traversal orders are **opposite**: gem5 goes newest→oldest, while the ROB
>    walk goes from the squash point toward the tail (newer). Both approaches
>    undo all mappings with `seqNum > SQ`, so the final rename map state is
>    identical — but the per-cycle intermediate state differs. For rename map
>    restoration (which only needs the final result), either direction is
>    correct. The ROB walk direction is natural for hardware since ROB entries
>    are stored in program order with the tail containing the most recently
>    renamed entries.
> 3. **Rename stage stall:** The Rename stage must be stalled during the walk —
>    intermediate rename map state is invalid until the walk completes.
> 4. **`freeingInProgress` population:** Simultaneously, add each squashed
>    instruction's `physDestReg` to a per-thread `freeingInProgress` FIFO/buffer
>    (see the recommended mechanism below).
> 5. **Complete:** After the walk finishes, `bc_rob_squashing` is deasserted,
>    and `freeingInProgress` is drained to the FreeList.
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
> implementation. In gem5, `freeingInProgress[tid]` is a
> `std::vector<PhysRegIdPtr>` declared at
> [rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367), populated
> during `doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966),
> and drained in `checkSignalsAndUpdate()` when
> `!fromCommit->commitInfo[tid].robSquashing` at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377).
> **In gem5, Rename owns both populating and draining** — Commit never touches
> `freeingInProgress` (confirmed: zero references in `commit.cc` or `commit.hh`).
> The drain logic iterates the buffer and calls `freeList->addReg()` for each
> entry, then clears the buffer.
>
> **This spec's deviation:** In this spec, Commit directly frees registers to
> the FreeList (via `cmt_fl_free_req` signals), so the ownership model changes:
> **Rename populates the buffer** (during ROB walk for squash recovery), and
> **Commit drains the buffer** (when squash is confirmed complete). This
> deviation is a deliberate hardware simplification — it eliminates the need
> for Rename to also drive `freeList->addReg()` signals, consolidating all
> FreeList reclamation in Commit. The buffer is physically located in Commit
> (since Commit drives the `cmt_fl_free_req` signals to the FreeList and
> performs the drain), with Rename writing entries via the `cmt_fip_write_*`
> interface (Section 3.3.4). The mechanism
> works as a three-phase protocol: **Squash detect → Delayed hold → Safe free**.
> 1. When a squash occurs, Rename walks the ROB (or history buffer) and
>    identifies physical registers that were allocated to squashed instructions.
>    These registers are **not** immediately returned to the FreeList — they are
>    placed in a per-thread `freeingInProgress` FIFO/buffer.
> 2. The Commit stage monitors the squash state. While squashing is in progress,
>    the registers remain held in `freeingInProgress`.
> 3. Once the ROB confirms that all instructions younger than the squash point
>    have been removed from IEW, the registers in `freeingInProgress` are safely
>    returned to the FreeList via `cmt_fl_free_req_valid`.
>
> **Note on drain condition for Commit→FreeList model:** In gem5, the
> `freeingInProgress` drain is gated on
> `!fromCommit->commitInfo[tid].robSquashing` (read by Rename from the backward
> bus at [rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366)).
> In this spec's deviation where Commit directly frees registers, Commit must
> use an **internal** `squash_in_progress[tid]` flag (set when initiating a
> squash, cleared when the ROB walk completes) rather than reading its own
> `robSquashing` output from the backward bus. This avoids a circular dependency
> where Commit would read a signal it produced itself.
> This avoids the ownership hazard where IEW might still read a physical
> register that has been reclaimed and reallocated to a newer instruction. The
> Commit→FreeList reclamation interface (this section, below) provides the
> "Safe free" phase. See also Section 3.3.4 (Rename↔ROB) for the "Squash detect"
> and "Delayed hold" phases.
>
> **HW Design Note on `freeingInProgress` buffer depth:** The worst case is a
> full ROB squash where every instruction has `MaxDestRegs` destination registers.
> The buffer must hold up to `ROBSize × MaxDestRegs` entries per thread. In
> practice, most instructions have 1–2 destination registers, so a depth of
> `ROBSize × 2` is sufficient for most ISAs. The buffer is drained at up to
`MaxWidth × MaxDestRegs` entries per cycle (full reclamation port bandwidth,
via the vectorized `cmt_fl_free_req_*` interface) when drain is active.
>
> **Note on checkpoint restore interface:** Section 5.1 recommends rename map
> checkpointing (Option 3: hybrid checkpoint + ROB walk) as mandatory for ROBs
> larger than 64 entries. The checkpoint mechanism is implementation-specific and
> not part of gem5's O3 model (gem5 uses the history buffer approach exclusively).
> A hardware implementation using checkpointing needs: (1) a checkpoint save
> interface (`rmap_ckpt_save_valid`, `rmap_ckpt_save_id`) triggered at
> branch prediction points, (2) a checkpoint restore interface
> (`rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id`) triggered on squash,
> which bulk-restores the rename map from the checkpoint SRAM, and (3) a
> parallel `freeingInProgress` walk of the ROB (between the checkpoint and the
> squash point) to identify squashed physical registers for delayed reclamation.
> The checkpoint SRAM holds `NumArchRegs × NumRegClasses_renameable` physical register
> mappings per checkpoint. The RenameMap checkpoint signals are defined in
> Section 3.3.22b. The FreeList checkpoint signals (`fl_ckpt_save_valid`,
> `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`,
> `fl_ckpt_restore_done`) are also defined in Section 3.3.22b — they must be
> asserted simultaneously with the RenameMap checkpoint signals to ensure atomic
> save/restore of both the rename map and FreeList state.

##### Commit → FreeList (reclamation request)

Vectorized to `MaxWidth × MaxDestRegs` slots. Commit internally multiplexes
commit-time frees (priority) and `freeingInProgress` drain onto these ports
(see FreeList block spec Section 2.10 for the arbitration policy):

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fl_free_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Per-slot free a physical register. Commit internally multiplexes commit-time frees and `freeingInProgress` drain. |
| `cmt_fl_free_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Physical register to reclaim per slot. Class dispatch by `classValue()` — no explicit class signal needed. |

No response channel exists from FreeList back to Commit. Reclamation is a
fire-and-forget operation: the FreeList unconditionally accepts all valid
free requests. The `fl_alloc_resp_valid` channel is exclusively for the
FreeList → Rename allocation response (Section 3.3.2).

##### Rename → Commit (FIP buffer population)

Rename writes squashed physical registers into the `freeingInProgress` buffer
(located in Commit) during the ROB walk for squash recovery:

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Per-slot FIP buffer write valid. Each slot corresponds to one destination register of one squashed instruction. |
| `cmt_fip_write_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Physical register to add to `freeingInProgress` buffer per slot. |
| `cmt_fip_write_thread` | ThreadIdWidth | Thread ID for FIP buffer write |

---

#### 3.3.15 IQ ↔ MemDepUnit Interface

> **Note on `mdu_violation` direction and routing:** In gem5, memory ordering
> violations are **detected by the LSQ** (not the MemDepUnit). The violation
> signal flows through **two separate paths** from the same detection event:
> 1. **Squash path**: LSQ detects violation → IEW generates backward bus squash
>    (`bc_mem_violation`, `ic_squash`, `ic_squash_seqnum`, `ic_include_squash_inst=true`)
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

> **Note on push/wakeup model:** In gem5, `regsReady()` is a **notification** (IQ tells MemDepUnit "registers are ready" and MemDepUnit proactively calls `moveToReady()` to push instructions into the IQ's ready queue via `iqPtr->addReadyMemInst()` at [mem_dep_unit.cc:603-612](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L603-L612)). This is a **push/callback model** — the IQ never polls the MemDepUnit. This spec adopts the same **proactive push model with IQ-internal scoreboard shadow**, consistent with both the MemDepUnit block spec ([MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) Section 7.1) and the IQ block spec ([IQ_Block_Spec.md](IQ_Block_Spec.md) Sections 3.4, 3.5, 7.1).
>
> **Interface model:**
> - The IQ notifies the MemDepUnit of register readiness via `mdu_regs_ready_notify` / `mdu_regs_ready_inst`. If the instruction has no memory dependencies (`memDeps == 0`), the MemDepUnit pushes a wakeup in the next cycle.
> - When a store completes or a barrier resolves, the MemDepUnit pushes wakeup signals for all dependent instructions via `mdu_wakeup_valid` / `mdu_wakeup_seqnum`.
> - The IQ maintains a per-entry `mem_deps_ready` scoreboard bit that is set by `mdu_wakeup_valid` / `mdu_wakeup_seqnum` and checked during the select phase.
> - This model avoids a combinational query path on the IQ's critical scheduling path. Wakeups are registered (pipelined) — the IQ sets `mem_deps_ready` in cycle N+1 and the instruction becomes eligible for selection in cycle N+2.
>
> **Timing (push model):**
> ```
> Cycle N:   mdu_complete_notify asserted for store S
> Cycle N+1: MemDepUnit asserts mdu_wakeup_valid + mdu_wakeup_seqnum for dependent D
>            IQ sets mem_deps_ready[D] ← 1
> Cycle N+2: D is eligible for IQ select (if regs_ready == 1)
>
> Cycle N:   mdu_regs_ready_notify asserted for instruction I (memDeps == 0)
> Cycle N+1: MemDepUnit asserts mdu_wakeup_valid + mdu_wakeup_seqnum for I
>            IQ sets mem_deps_ready[I] ← 1
> Cycle N+2: I is eligible for IQ select
> ```
>
> **Wakeup arbitration:** When multiple events generate wakeups in the same cycle, the MemDepUnit processes them in priority order: completion > regs-ready > replay > non-spec-ready. Up to `MDU_WakeupWidth` wakeups are pushed per cycle; excess wakeups are buffered in `pendingWakeups` (see MemDepUnit block spec Section 2.11).

##### IQ → MemDepUnit (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_insert_load_req` | 1 | Insert load into dependence predictor |
| `mdu_insert_load_inst` | DynInstWidth | Load instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.1) |
| `mdu_insert_store_req` | 1 | Insert store into dependence predictor |
| `mdu_insert_store_inst` | DynInstWidth | Store instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.1) |
| `mdu_insert_non_spec_req` | 1 | Insert non-speculative memory instruction into dependence predictor (gem5: `insertNonSpec`) |
| `mdu_insert_non_spec_inst` | DynInstWidth | Non-speculative memory instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.1) |
| `mdu_insert_barrier_req` | 1 | Insert memory barrier into dependence predictor (gem5: `insertBarrier`) |
| `mdu_insert_barrier_inst` | DynInstWidth | Barrier instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.2) |
| `mdu_regs_ready_notify` | 1 | Register operands ready notification (gem5: `regsReady(inst)`). IQ notifies MemDepUnit that all source registers for a memory instruction are available. If the instruction also has no memory dependencies (`memDeps == 0`), the MemDepUnit pushes a wakeup next cycle. |
| `mdu_regs_ready_inst` | DynInstWidth | Instruction with registers ready (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.3) |
| `mdu_violation_valid` | 1 | Memory ordering violation detected (from LSQ via IQ). Asserted for one cycle. Trains the StoreSet predictor; does NOT trigger a pipeline squash (that uses `bc_mem_violation` path). |
| `mdu_violation_store_inst` | DynInstWidth | Store instruction that caused violation (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.4) |
| `mdu_violation_load_inst` | DynInstWidth | Load instruction that was violated (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.4) |
| `mdu_issue_notify` | 1 | Notify MemDepUnit that memory instruction has issued |
| `mdu_issue_inst` | DynInstWidth | Issued instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.5) |
| `mdu_complete_notify` | 1 | Notify MemDepUnit that memory instruction or barrier has completed (gem5: `completeInst(inst)`) |
| `mdu_complete_inst` | DynInstWidth | Completed instruction (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.6) |
| `mdu_non_spec_ready_notify` | 1 | Notify that non-speculative instruction is ready to issue (gem5: `nonSpecInstReady(inst)`) |
| `mdu_non_spec_inst` | DynInstWidth | Non-speculative instruction now ready (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.3) |
| `mdu_squash_valid` | 1 | Squash signal for MemDepUnit (gem5: `squash(squashed_num, tid)`) |
| `mdu_squash_seqnum` | SeqNumWidth | Squash all instructions younger than this seqNum |
| `mdu_squash_tid` | ThreadIdWidth | Thread to squash |
| `mdu_reschedule_req` | 1 | Re-queue instruction for replay (gem5: `reschedule(inst)`) |
| `mdu_reschedule_inst` | DynInstWidth | Instruction to reschedule (fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.3) |
| `mdu_replay_req` | 1 | Flush replay queue (gem5: `replay()`) |

##### MemDepUnit → IQ (wakeup)
| Signal | Width | Description |
|--------|-------|-------------|
| `mdu_wakeup_valid` | MDU_WakeupWidth | Per-port wakeup valid. The MemDepUnit pushes up to `MDU_WakeupWidth` wakeups per cycle. When asserted, the IQ sets `mem_deps_ready` for the instruction identified by `mdu_wakeup_seqnum[i]`. Instructions with both `regs_ready` and `mem_deps_ready` are eligible for select. See IQ block spec Section 3.5. |
| `mdu_wakeup_seqnum` | SeqNumWidth × MDU_WakeupWidth | Sequence numbers of woken instructions (one per wakeup port, fields: see [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.7). Maps to gem5 `iqPtr->addReadyMemInst(woken_inst_entry->inst)` at [mem_dep_unit.cc:611](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.cc#L611). |
| `mdu_squash_done` | 1 | Squash walk complete acknowledgment. Asserted by the MemDepUnit when its internal squash walk has finished. Used for multi-cycle squash handshake coordination between the IQ and MemDepUnit. See IQ block spec Section 3.5 and MemDepUnit block spec Section 3.2 and Section 5.6. |
| `mdu_drain_done` | 1 | Drain complete acknowledgment. Asserted by the MemDepUnit when it has no remaining in-flight memory dependencies. Used for CPU drain/sleep transitions. See IQ block spec Section 3.5 and MemDepUnit block spec Section 3.2 and Appendix A.1. |
| `mdu_insert_full` | 1 | MemDepEntry pool full. Asserted when the MemDepEntry pool has no free entries available. The IQ must stall dispatch of memory instructions when this signal is asserted. See MemDepUnit block spec Section 3.2 and Section 6 (`MDU_EntryPoolSize`). |

> **Note on MemDepUnit ↔ StoreSet interface:** In gem5, `MemDepUnit` owns a `StoreSet depPred` ([mem_dep_unit.hh:244](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L244)) which is the actual memory dependence predictor. The StoreSet predictor maps load/store PCs to predicted dependency IDs (Store Set IDs), using a set-associative cache (`AssociativeCache<SSITEntry>`) for the SSIT and direct-indexed arrays for the LFST. Key StoreSet methods include `violation(Addr store_PC, Addr load_PC)`, `insertLoad(Addr load_PC, InstSeqNum)`, `insertStore(Addr store_PC, InstSeqNum, ThreadID)`, and `checkClear()`. For hardware, the SSIT is a direct-mapped or set-associative SRAM indexed by PC hash, with SSID tags and replacement policy. This internal interface is not exposed in the spec since it is entirely internal to the MemDepUnit block (see [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) Sections 4.5, 9).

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

#### 3.3.16 Fetch ↔ ITLB Interface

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
| `itlb_resp_ready` | 1 | Fetch is ready to accept ITLB response. Part of valid/ready handshake protocol. |

---

#### 3.3.17 Fetch ↔ I-Cache Interface

> **Note on I-cache access model:** In gem5, the I-cache is accessed via a
> `RequestPort` ([fetch.hh:88-106](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L88-L106))
> with `sendTimingReq()`, `recvTimingResp()`, and `recvReqRetry()` methods.
> The Fetch stage enforces a **single outstanding miss** constraint via a
> `cacheBlocked` flag ([fetch.hh:479](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L479))
> — only one I-cache miss can be in flight at a time across all threads. The
> per-thread fetch state machine transitions through the following states
> ([fetch.hh:166-187](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L166-L187)):
>
> **Operational states:**
> - `Running` — normal fetch operation
> - `Idle` — thread has no work to do
> - `Squashing` — thread is being squashed/redirected
> - `Blocked` — thread is blocked (e.g., waiting for I-cache)
> - `Fetching` ([fetch.hh:179](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L179)) — **dead code**: declared in the enum but never assigned to `fetchStatus[tid]` or compared anywhere in the O3 codebase. A hardware implementation should omit this state.
> - `TrapPending` ([fetch.hh:178](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L178)) — trap is pending
>
> **I-cache access states:**
> - `ItlbWait` — ITLB translation in flight
> - `IcacheWaitResponse` — I-cache access in flight
> - `IcacheAccessComplete` — data ready to decode
> - `IcacheWaitRetry` — cache NACK'd the request, retry later
>
> **FTQ/address states:**
> - `FtqWait` ([fetch.hh:186](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L186)) — waiting for FTQ to provide a fetch target in decoupled front-end mode
> - `NoGoodAddr` ([fetch.hh:187](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L187)) — translated address falls outside physical memory
>
> **Quiesce state:**
> - `QuiescePending` ([fetch.hh:181](file:///home/cp/gem5/src/cpu/o3/fetch.hh#L181)) — thread is entering a low-power quiesce state
>
> A hardware implementation must replicate this full state machine (12 operational states, excluding the dead `Fetching` state)
> and the single-outstanding-miss constraint.

##### Fetch → I-Cache (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Cache request valid |
| `icache_req_paddr` | AddrWidth | Physical address (post-ITLB translation) |
| `icache_req_tid` | ThreadIdWidth | Thread ID |
| `icache_req_ready` | 1 | I-Cache is ready to accept a new request. Part of valid/ready handshake protocol. |

##### I-Cache → Fetch (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Cache line data valid |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_retry` | 1 | Cache NACK — retry request later (cache out of MSHRs/ports) |
| `icache_resp_ready` | 1 | Fetch is ready to accept I-Cache response data. Part of valid/ready handshake protocol. |

---

#### 3.3.18 LSQ ↔ DTLB Interface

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
> **Key semantic difference:** loads in `PartialFault` state still require memory
> access (`isMemAccessRequired()` returns true for `PartialFault + isLoad` at
> [lsq.hh:523-526](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L523-L526)), while
> stores in `PartialFault` do not. A hardware implementation that simplifies
> unaligned accesses to a single translation per cycle does not need the
> `PartialFault` state, but must still handle the case where the second
> translation cycle of an unaligned access faults.

##### LSQ → DTLB (request)
| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req_valid` | 1 | Translation request valid |
| `dtlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `dtlb_req_tid` | ThreadIdWidth | Thread ID |
| `dtlb_req_is_load` | 1 | 1=Load (Read), 0=Store (Write) |
| `dtlb_req_tag` | ReqTagWidth | Request tag for matching response to request. Recommended encoding: LQ/SQ index as tag value |

##### DTLB → LSQ (response)
| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_resp_valid` | 1 | Translation complete |
| `dtlb_resp_paddr` | AddrWidth | Translated physical address |
| `dtlb_resp_fault` | FaultWidth | Translation fault (if any) |
| `dtlb_resp_miss` | 1 | Translation miss — page table walk required. When asserted, the instruction must be stalled and re-issued after the walk completes. In gem5, this corresponds to `LSQRequest` being in the `Translation` state ([lsq.hh:258](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L258)) with `isTranslationDelayed() == true` ([dyn_inst.hh:446-454](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L446-L454)). The LSQ detects this condition in `executeLoad`/`executeStore` at [lsq_unit.cc:632-633](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L632) and returns early without completing the access. When the page table walk finishes, the DTLB re-asserts `dtlb_resp_valid` with the translated address or a fault. |
| `dtlb_resp_tag` | ReqTagWidth | Request tag echoed from `dtlb_req_tag` for response matching |

---

#### 3.3.19 D-Cache Snoop → LSQ Interface

> **Note on snoop requirement:** In gem5, the D-cache port is registered as a
> snoop target (`isSnooping()` returns `true` at
> [lsq.hh:84-149](file:///home/cp/gem5/src/cpu/o3/lsq.hh#L84-L149)). When a
> cache invalidation arrives from another core, `checkSnoop()` at
> [lsq_unit.cc:443-522](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L443-L522)
> scans all loads for matching addresses and marks conflicting loads with a
> `ReExec` fault, forcing them to re-execute. Under TSO, **all subsequent loads**
> are squashed (not just the matching one) — this is a conservative but correct
> approach that ensures no load reordering past the invalidated address. This
> interface is essential for multi-core memory ordering correctness and must be
> present in any hardware implementation targeting multi-core systems.

##### D-Cache → LSQ (snoop invalidation)
| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_inv_valid` | 1 | Snoop invalidation request from another core |
| `snoop_inv_addr` | AddrWidth | Address being invalidated |
| `snoop_inv_is_resp` | 1 | 1 = snoop arrived as part of a D-cache response (`ReadRespWithInvalidate`); 0 = direct snoop request. When 1, `completeDataAccess()` must be called before `checkSnoop()` to prevent `ReExec` fault from being overwritten |

##### LSQ → D-Cache (snoop response)
| Signal | Width | Description |
|--------|-------|-------------|
| `snoop_resp_valid` | 1 | Snoop processed |
| `snoop_violation` | 1 | Memory ordering violation detected (load must re-execute) |

---

#### 3.3.20 D-Cache Port Arbitration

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

#### 3.3.21 BAC ↔ BPredUnit Interface

> **Note on BAC-BPredUnit relationship:** In gem5, BAC owns a `BPredUnit *bpu` pointer ([bac.hh:340](file:///home/cp/gem5/src/cpu/o3/bac.hh#L340)) and acts as the interface layer between the pipeline and the branch predictor. The BPredUnit encapsulates BTB, direction predictor, RAS, and history register management. This interface is critical for hardware since the BAC stage's timing is dominated by the BPredUnit lookup latency.
>
> **Note on unified prediction interface:** The hardware model consolidates
> gem5's separate `predict()`, `BTBValid()`, `branchPlaceholder()`, and
> `insertPredictorHistory()` calls into a single `predict_req` interface.
> BTB lookup is part of the unified prediction pipeline. Placeholder entries
> are eliminated — `updatePreDecode` calls `predict()` directly for BTB-miss
> branches. `insertPredictorHistory()` is eliminated — hist_buf entries are
> allocated at `predict()` time. See [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md)
> Sections 6.6 and 7.4 for the full rationale.
>
> **HW Design Note on critical vs non-critical signals:** The signals in this
> interface fall into two timing categories:
> - **Critical path (prediction):** `bpu_predict_req_valid`/`bpu_predict_pc` →
>   `bpu_predict_resp_valid`/`bpu_predict_taken`/`bpu_predict_target` are on
>   the **fetch critical path** — they determine the next-cycle fetch address.
>   These must complete within one cycle (or be pipelined with the FTQ
>   absorbing the latency).
> - **Non-critical path (update/squash):** `bpu_update_*`, `bpu_squash_*`,
>   and `bpu_squash_history_*` signals are **training/recovery** operations
>   that happen off the critical path. They can be registered (multi-cycle)
>   without affecting performance.

##### BAC → BPredUnit (prediction request)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_req_valid` | 1 | Request branch prediction (unified: BTB lookup + cPred + RAS + iPred). Returns `hist_idx`. |
| `bpu_predict_pc` | AddrWidth | PC to predict |
| `bpu_predict_tid` | ThreadIdWidth | Thread ID |
| `bpu_predict_seqnum` | SeqNumWidth | Sequence number for this prediction (allocates hist_buf entry + checkpoints) |
| `bpu_predict_req_branch_type` | BranchTypeWidth | Branch type from pre-decode (request direction). Valid when `requiresBTBHit=false` |

##### BAC → BPredUnit (squash — corrective)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_valid` | 1 | Corrective squash: carries `hist_idx` of mispredicted branch |
| `bpu_squash_hist_idx` | HistPtrWidth | `hist_idx` of the mispredicted branch entry in hist_buf |
| `bpu_squash_tid` | ThreadIdWidth | Thread to squash |
| `bpu_squash_target` | PCStateWidth | Corrected target PC after squash |
| `bpu_squash_taken` | 1 | Actual branch direction for RAS correction |
| `bpu_squash_from_commit` | 1 | Whether corrective squash originates from Commit (vs. Decode). `[Optional — HW may omit]` (statistics attribution only) |

##### BAC → BPredUnit (squash — bulk FTQ-anchored)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_squash_history_valid` | 1 | Bulk squash of FTQ-anchored speculative histories |
| `bpu_squash_history_oldest_anchor` | HistPtrWidth | `hist_idx` of the oldest FTQ-anchored bpu_history. All sub-predictors and hist_buf execute `squash_to(tid, oldest_anchor)` — O(1) tail pointer update. |

##### BAC → BPredUnit (update — multi-cycle linked-list commit walk)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_update_valid` | 1 | Commit training: walk hist_buf linked list from `head[tid]`, process up to `commitWidth` entries per cycle |
| `bpu_update_tid` | ThreadIdWidth | Thread ID |
| `bpu_update_done` | 1 | Commit walk complete for this cycle (all entries with committed seqnum processed) |

> **Note on update flow:** Unlike gem5's batch `update(done_sn, tid)` which
> walks the deque comparing seqnums, the hardware model walks the hist_buf
> linked list from `head[tid]` in program order. Each cycle processes up to
> `commitWidth` entries. For each entry, the BPU reads the ROB entry (via
> `hist_idx`) to get `pc`, `actuallyTaken`, and `target`, then trains
> sub-predictors and releases checkpoints via `release_head(tid)`. See
> [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) Section 3.4.

##### BPredUnit → BAC (prediction response)
| Signal | Width | Description |
|--------|-------|-------------|
| `bpu_predict_resp_valid` | 1 | Prediction result valid |
| `bpu_predict_taken` | 1 | Branch predicted taken |
| `bpu_predict_target` | PCStateWidth | Predicted target PC |
| `bpu_predict_is_branch` | 1 | BTB hit — instruction is a branch |
| `bpu_predict_resp_branch_type` | BranchTypeWidth | Branch type from BTB (response direction) |
| `bpu_predict_hist_idx` | HistPtrWidth | Universal `hist_idx` — index across all 5 StorageManager instances (hist_buf, cPred ckpt, RAS ckpt, iPred ckpt, FTQ). Allocated at `predict()` time. |
| `bpu_hist_full` | 1 | hist_buf / checkpoint SRAM full — BAC must not assert `bpu_predict_req_valid` until deasserted |
| `bpu_predict_req_ready` | 1 | BPU ready to accept new prediction request. `[Optional — multi-cycle BPU only]` |

##### Eliminated Interfaces (vs. gem5 C++)

| gem5 Interface | Why Eliminated |
|----------------|---------------|
| `bpu_btb_lookup_req` (standalone) | Merged into `predict_req`. BTB lookup is part of the unified prediction pipeline. |
| `bpu_placeholder_*` | Eliminated. `updatePreDecode` calls `predict()` directly for BTB-miss branches instead of a separate lightweight placeholder. |
| `bpu_insert_history_*` | Eliminated. hist_buf entries are allocated at `predict()` time via `StorageManager.alloc()`, not inserted later. |

> **Note on `HistPtrWidth`:** The `bpu_predict_hist_idx`, `bpu_squash_hist_idx`,
> and `bpu_squash_history_oldest_anchor` signals carry `hist_idx` values —
> universal indices across all five StorageManager instances. In hardware,
> these are indices into fixed-depth SRAMs managed by the linked-list
> `StorageManager`, not full history structures. The width is
> `log2(MaxBPUHistoryDepth+1)`. See [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md)
> Section 3.1 for the full `hist_idx` lifecycle.

#### 3.3.22 WB → ROB Interface

> **Note on WB→ROB data path:** See Section 3.1.7 HW Deviation Note for the design
> decision that eliminates the instruction bundle from `iew_to_commit` and routes
> completion status via the WB→ROB direct update path instead. In gem5, writeback
> communicates result status via shared `DynInstPtr` (pointer sharing makes
> `setExecuted()`/`setCanCommit()` immediately visible to the ROB). In hardware,
> the ROB is a monolithic register file requiring an explicit write interface.
> Additionally, `checkMisprediction()` at [iew.cc:1595-1625](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1595-L1625)
> is called from `LSQUnit::writeback()` at [lsq_unit.cc:1158](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1158)
> to detect load-value-dependent branch mispredictions — when a load completes
> and its data changes the outcome of a dependent branch, the misprediction is
> caught here and a squash is initiated via `squashDueToBranch()`.

##### WB → ROB (completion status update — up to MaxWidth per cycle)
| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals (up to `wbWidth` instructions complete per cycle) |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | ROB entry to update (sequence number) |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Execution result data |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Fault encountered during execution (extension width; 0 = no fault) |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Mark instruction as execution-complete (gem5: `setExecuted()`) |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Mark instruction as commit-ready (gem5: `setCanCommit()`) |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` | DataWidth × MaxMiscRegs | Misc register destination values (gem5: `inst->destMiscRegVal[i]`). Written to ROB entry `dest_misc_reg_val[]` for commit-time `updateMiscRegs()`. |
| `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]` | RegIdWidth × MaxMiscRegs | Misc register destination indices (gem5: `inst->destMiscRegIdx[i]`). Identifies which misc register each value corresponds to. Used by Commit to dispatch `updateMiscRegs()` to the correct CSR. See IEW block spec Section 3.11. |
| `wb_rob_update_branch_taken[MaxWidth]` | 1 | Actual branch direction (resolved at execute) |
| `wb_rob_update_branch_mispredict[MaxWidth]` | 1 | Branch mispredict detected |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Effective address for load/store (for store-forwarding and fault reporting) |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates this cycle. **Optional** — derivable as `popcount(wb_rob_update_valid[])`. |

#### 3.3.22a Fetch → BAC: `bac_resteer` (Fetch-Initiated Redirect)

> **Note:** This interface is defined in the BAC block spec Section 3.6 and is
> included here for top-level completeness. `bacResteer()`
> ([fetch.cc:762-770](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L762-L770)) is a
> Fetch-stage method that initiates BAC/FTQ redirects. In gem5, it writes the
> backward bus signals (`squash` and `nextPC`) directly. In hardware, this must
> be formalized as a distinct point-to-point signal bundle between Fetch and BAC,
> separate from the generic backward bus. The `bc_fetch_squash` and
> `bc_fetch_next_pc` signals on the backward bus (Section 3.2.1) are the gem5
> equivalent; a hardware implementation should use a dedicated point-to-point
> bundle to avoid the round-trip latency of the shared backward control bus.

##### Fetch → BAC (resteer request)
| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_req_valid` | 1 | Resteer request: redirect BAC to a new PC |
| `bac_resteer_req_pc` | PCStateWidth | New PC to redirect to |
| `bac_resteer_req_tid` | ThreadIdWidth | Thread being resteered |
| `bac_resteer_req_invalidate_ftq` | 1 | Also invalidate the FTQ (gem5 calls `ftq->invalidate(tid)`) |

##### BAC → Fetch (resteer acknowledgment)
| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_ack` | 1 | Acknowledged (BAC has processed the redirect) |

> **Protocol:** Fetch asserts `bac_resteer_req_valid` with the new PC. BAC
> processes it on the next cycle by calling `squashBpuHistories(tid)` (bulk
> `squash_to(tid, oldest_anchor)` across all 5 StorageManager instances) +
> `ftq.squash(tid)`. If `bac_resteer_req_invalidate_ftq` is set, BAC also
> calls `ftq->squash(tid)`. BAC asserts `bac_resteer_ack` when the squash is
> complete (after the one-cycle `Squashing` → `Running` transition). Fetch
> **must not** issue a new `bac_resteer_req_valid` request until the previous
> request's `bac_resteer_ack` has been received.
>
> **Timing:**
> ```
> Cycle N:   Fetch asserts bac_resteer_req_valid
> Cycle N+1: BAC processes squash (Squashing state), asserts bac_resteer_ack
> Cycle N+2: BAC in Running state, Fetch may issue new resteer if needed
> ```
>
> **Use cases:**
> 1. PC out of fetch target range (Fetch detects `this_pc` not within `curFT` range)
> 2. FTQ mispredict detected during pre-decode
> 3. FTQ invalidity (FTQ becomes invalid after a squash)

#### 3.3.22b RenameMap Checkpoint Save/Restore Interface

> **Note:** This interface supports the rename map checkpointing mechanism
> recommended in Section 5.1 (Option 3: hybrid checkpoint + ROB walk). It is
> **not** part of gem5's O3 model (gem5 uses the history buffer approach
> exclusively). The checkpoint mechanism is mandatory for ROBs larger than
> 64 entries per Section 5.1. The signals below are the minimum interface
> required; the internal checkpoint SRAM structure is implementation-specific.

##### Rename → RenameMap (checkpoint save)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_ckpt_save_valid` | 1 | Save current rename map state to checkpoint SRAM |
| `rmap_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Checkpoint slot ID to save into |
| `rmap_ckpt_tid` | ThreadIdWidth | Thread ID |

##### RenameMap → Rename (checkpoint save acknowledgment)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_ckpt_save_done` | 1 | Checkpoint save complete |
| `rmap_ckpt_save_done_id` | `ceil(log2(NumCheckpoints))` | Checkpoint slot ID that was saved |

##### Rename → RenameMap (checkpoint restore)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_ckpt_restore_valid` | 1 | Restore rename map from checkpoint SRAM |
| `rmap_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Checkpoint slot ID to restore from |
| `rmap_ckpt_restore_tid` | ThreadIdWidth | Thread ID |

##### RenameMap → Rename (checkpoint restore acknowledgment)
| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_ckpt_restore_done` | 1 | Checkpoint restore complete |
| `rmap_ckpt_restore_done_id` | `ceil(log2(NumCheckpoints))` | Checkpoint slot ID that was restored |

> **Design parameter: `NumCheckpoints`** — number of rename map
> checkpoints per thread. Must be at least as large as the maximum number of
> in-flight branch predictions. Typical values: 32–128 (one per predicted
> branch). Each checkpoint holds `NumArchRegs × NumRegClasses_renameable` physical
> register mappings plus FreeList state (head, tail, count per class).
> The checkpoint SRAM is indexed by `rmap_ckpt_save_id`.
>
> **Checkpoint save trigger:** Checkpoints are saved at branch prediction
> points (each predicted branch allocates a checkpoint slot). The checkpoint
> ID is typically derived from the FTQ entry's sequence number or a dedicated
> checkpoint allocator.
>
> **Checkpoint restore trigger:** On squash, the nearest checkpoint before the
> squash point is restored. The ROB is then walked from the checkpoint to the
> squash point only for `freeingInProgress` register identification (see
> Section 3.3.14 for the full protocol).

##### Rename ↔ FreeList (checkpoint save/restore)

> **Note:** The FreeList checkpoint signals must be asserted simultaneously with
> the RenameMap checkpoint signals above to ensure atomic save/restore of both
> the rename map and FreeList state. See FreeList block spec Section 2.11 for
> the full checkpoint mechanism details.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fl_ckpt_save_valid` | 1 | Rename → FreeList | Request to save FreeList state into checkpoint slot |
| `fl_ckpt_save_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Checkpoint slot ID to save into |
| `fl_ckpt_restore_valid` | 1 | Rename → FreeList | Request to restore FreeList state from checkpoint slot |
| `fl_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → FreeList | Checkpoint slot ID to restore from |
| `fl_ckpt_restore_done` | 1 | FreeList → Rename | Restore completed (asserted 1 cycle after `fl_ckpt_restore_valid` request) |

#### 3.3.23 Commit ↔ Exception Handler / Interrupt Controller Interface — **OUT OF SCOPE**

> **Note:** This spec focuses on the pipeline microarchitecture and does not
> specify the interface between Commit and the exception handler / interrupt
> controller. In gem5, exception handling is mediated through the
> `ThreadContext` and `BaseCPU` infrastructure (e.g., `generateTrapEvent()`,
> `handleInterrupt()` at [commit.hh:218,280](file:///home/cp/gem5/src/cpu/o3/commit.hh#L218)).
> A hardware implementation must define:
> - A `commit_trap_valid` / `commit_trap_cause` / `commit_trap_pc` interface
>   from Commit to the exception handler
> - An `interrupt_pending` / `interrupt_cause` interface from the interrupt
>   controller to Commit (consumed via `bc_interrupt_pending`)
> - A trap return mechanism that restores the PC and pipeline state
>
> These interfaces are ISA-specific and outside the scope of this
> microarchitecture spec.

#### 3.3.24 D-Cache ↔ Coherence Controller Interface — **OUT OF SCOPE**

> **Note:** This spec defines the LSQ ↔ D-Cache interface (Section 3.3.9) and
> the D-Cache Snoop → LSQ interface (Section 3.3.19), but does not specify the
> interface between the D-Cache and the coherence controller (L2 cache / memory
> bus). A hardware implementation targeting multi-core systems must define:
> - Cache line fill/eviction interfaces to L2
> - Coherence request/response interfaces (e.g., MESI/MOESI state transitions)
> - Snoop filter interface for incoming coherence requests
>
> These interfaces are coherence-protocol-specific and outside the scope of this
> single-core microarchitecture spec.

#### 3.3.25 Commit ↔ ThreadContext (CSR File) Interface — **OUT OF SCOPE**

> **Note:** As noted in Section 2.15, miscellaneous (control/status) register
> data lives in the `ThreadContext`, not in the `PhysRegFile`. In gem5, Commit
> calls `updateMiscRegs()` at [commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025)
> to write committed misc register values back to the `ThreadContext`. A
> hardware implementation must provide:
> - A `cmt_csr_write_valid` / `cmt_csr_write_idx` / `cmt_csr_write_data`
>   interface from Commit to the CSR register file
> - A `csr_read_valid` / `csr_read_idx` / `csr_read_data` interface for
>   execution units that read CSR values (e.g., `mrs` instructions on ARM)
>
> The CSR register file is architecturally committed state and is **not**
> subject to speculative rollback — writes occur only at commit time.

#### 3.3.26 Additional Out-of-Scope Items

> **HTM (Hardware Transactional Memory):** gem5 supports HTM via
> `htmStarts`/`htmStops`/`inHtmTransactionalState()` in the Commit stage and
> `ldstQueue` HTM state tracking. HTM transaction boundaries affect squash
> recovery (abort signaling) and memory ordering. This spec does not define HTM
> interfaces — they are ISA-specific and outside the scope of this
> microarchitecture spec.

> **Checker CPU interface:** gem5 supports a checker CPU (`cpu->checker`) that
> verifies committed instructions against a reference model. This is a
> **simulation artifact** and has no hardware equivalent. A hardware
> implementation should omit all checker-related logic.

> **Statistics and debug infrastructure:** gem5 has extensive statistics
> (`CommitStats`, `IEWStats`, etc.) and `DPRINTF` debug infrastructure. These
> are simulation artifacts and have no hardware equivalent. A hardware
> implementation should replace these with standard debug/trace interfaces
> (e.g., ARM CoreSight, RISC-V debug spec).

### 3.4 Compound Type Sub-Field Breakdowns

Where a signal is typed `DynInstWidth`, each pipeline stage carries only a subset
of the full DynInst fields. This section expands each `DynInstWidth` bundle into
its constituent signals per interface. Other compound types (`PhysRegIdWidth`,
`RegIdWidth`, `FaultWidth`) are also expanded where referenced.

> **HW Design Note on `DynInstWidth` bundle width:** The `DynInstWidth` bundles
> shown below carry many sub-signals per instruction, multiplied by `MaxWidth`.
> For a 4- or 6-wide machine, this results in thousands of wires per interface.
> In practice, only the fields needed by the **consumer** stage must be wired —
> the rest can be omitted. For example, the IQ does not need `fd_inst_pred_pc`
> or `fd_inst_is_macroop`; these fields should not be wired on the
> `iq_insert_inst` interface. A hardware implementation should carefully prune
> each `DynInstWidth` bundle to only the fields consumed by the receiving block,
> significantly reducing wire count and routing complexity.
>
> **Recommended practice:** Define per-interface width type aliases instead of
> using the generic `DynInstWidth` everywhere. For example:
> - `IQInsertInstWidth` — only the ~12 fields in Section 3.4.7
> - `LSQInsertInstWidth` — only the ~9 fields in Section 3.4.11
> - `ROBInsertInstWidth` — only the ~15 fields in Section 3.4.16
> - `WBUpdateInstWidth` — only the ~5 fields needed for WB→ROB completion
>
> Each sub-section below (3.4.1–3.4.17) defines the exact field set for its
> interface. Use these field sets as the width definitions for hardware signal
> bundles, not the full `DynInstWidth`.
>
> **Note on gem5's implementation:** In gem5, all inter-stage structs carry
> `DynInstPtr insts[MaxWidth]` — a reference-counted **pointer** to the same
> mutable `DynInst` object. This means all stages share a single copy with no
> data duplication. In hardware, the actual field values must be carried on
> wires, making per-interface pruning essential.

#### 3.4.0 Canonical DynInst Field Superset

The following table defines the **canonical superset** of all DynInst fields
that may appear across any interface in this spec. Each per-interface sub-section
(3.4.1–3.4.17) specifies which subset of these fields is carried on that
interface. Block specs must reference this canonical field set and specify only
which subset they carry — they must not define new field names that are not
present in this superset.

| Field | Width | Description | First Set By |
|-------|-------|-------------|--------------|
| `seqnum` | SeqNumWidth | Global instruction sequence number | Fetch |
| `tid` | ThreadIdWidth | Thread ID | Fetch |
| `pc` | AddrWidth | Instruction PC address | Fetch |
| `pred_pc` | AddrWidth | Predicted next PC (for branches) | Fetch |
| `is_macroop` | 1 | Part of a macro-op sequence | Fetch |
| `static_opcode` | OpcodeWidth | Static instruction info / opcode | Fetch |
| `num_srcs` | log2(MaxSrcRegs+1) | Number of source registers | Fetch |
| `num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Fetch |
| `flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register indices | Fetch |
| `is_nop` | 1 | Instruction is a NOP | Fetch |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Renamed physical destination registers | Rename |
| `prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest | Rename |
| `phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Renamed physical source registers | Rename |
| `src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag | Rename |
| `op_class` | OpClassWidth | Operation class for IQ scheduling | Decode |
| `fu_idx` | FUIdxWidth | Allocated functional unit index | IQ Issue |
| `is_mem_ref` | 1 | Instruction is a memory reference | Decode |
| `is_load` | 1 | Instruction is a load | Decode |
| `is_store` | 1 | Instruction is a store | Decode |
| `is_atomic` | 1 | Atomic memory operation | Decode |
| `eff_addr` | AddrWidth | Effective address (memory ops) | Execute |
| `mem_size` | SizeWidth | Memory access size in bytes | Decode |
| `mem_req_flags` | FlagsWidth | Memory request flags | Decode |
| `mem_data` | DataWidth | Store data (stores only) | Decode |
| `lq_idx` | log2(LQSize+1) | LQ index (loads) | Dispatch |
| `sq_idx` | log2(SQSize+1) | SQ index (stores) | Dispatch |
| `is_read_barrier` | 1 | Is a read barrier / load-acquire | Decode |
| `is_write_barrier` | 1 | Is a write barrier / store-release | Decode |
| `is_htm_cmd` | 1 | Is an HTM command | Decode |
| `ready_to_issue` | 1 | All register operands ready at dispatch | Rename |
| `num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers | Decode |
| `dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices | Decode |

> **Convention:** Per-interface sub-sections use a prefix derived from the
> interface name (e.g., `fd_inst_seqnum` for Fetch→Decode, `ri_inst_seqnum`
> for Rename→IEW). The suffix after the prefix always matches the canonical
> field name above (e.g., `_seqnum`, `_tid`, `_pc`). Block specs must use
> this naming convention to ensure cross-spec field traceability.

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
| `fd_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register indices (allocated from `staticInst` at Fetch; flattened at Rename) | Fetch |
| `fd_inst_is_nop` | 1 | Instruction is a NOP (derived from `staticInst->isNop()`) | Fetch |
| `fd_inst_pred_taken` | 1 | Predicted branch direction (1=taken, 0=not-taken). Set by BAC/BPU prediction. | Fetch |
| `fd_inst_is_branch` | 1 | Whether this instruction is a control flow instruction (branch/jump/call/return). | Fetch |
| `fd_inst_is_call` | 1 | Whether this instruction is a call (function entry). | Fetch |
| `fd_inst_is_return` | 1 | Whether this instruction is a return (function exit). | Fetch |
| `fd_inst_is_uncond` | 1 | Whether this instruction is an unconditional control transfer. | Fetch |
| `fd_inst_branch_type` | BranchTypeWidth (3) | Encoded branch type (NotBranch=0, Conditional=1, Unconditional=2, Call=3, Return=4, Indirect=5). | Fetch |
| `fd_inst_fault` | FaultWidth | Embedded fault object (NoFault if no fault). Primary fault communication mechanism. | Fetch |
| `fd_inst_not_an_inst` | 1 | Instruction is a fault-carrying NOP, not a real instruction (`instruction->notAnInst`) | Fetch |
| `fd_inst_cur_macroop` | MacroopIdWidth | Parent macro-op identifier (null/0 if not a micro-op) | Fetch |
| `fd_inst_is_delayed_commit` | 1 | Instruction has delayed commit semantics (gates interrupt handling) | Fetch |
| `fd_inst_is_last_microop` | 1 | Instruction is the last micro-op of a macro-op sequence | Fetch |
| `fd_inst_micro_pc` | MicroPCWidth | Micro-op PC within a macro-op sequence | Fetch |
| `fd_inst_pred_targ` | AddrWidth | Predicted target address (set on fault-carrying NOPs to the faulting PC) | Fetch |
| `fd_inst_fetch_tick` | TickWidth (48-64) | Cycle counter at fetch time. Optional -- may omit if no performance monitoring. | Fetch |
| `fd_inst_size` | InstSizeWidth (8) | Instruction size in bytes. Optional -- derivable from opcode. | Fetch |

**Note:** The Fetch block spec (Section 3.3) is the authoritative source for the complete `fd_insts` field set. The table above includes the union of fields from both the original top-level spec and the Fetch block spec. Fields `fd_inst_not_an_inst`, `fd_inst_cur_macroop`, `fd_inst_is_delayed_commit`, `fd_inst_is_last_microop`, `fd_inst_micro_pc`, and `fd_inst_pred_targ` were added from the Fetch block spec to complete the interface documentation.

#### 3.4.2 Decode → Rename: `dr_insts` DynInst Fields

Carried in `decode_to_rename` (Section 3.1.4). **Nearly identical to the Fetch→Decode field set** (Section 3.4.1) — Decode performs lightweight checks and passes through without adding significant DynInst fields. Minor modifications: Decode sets `inst->decodeTick` for timing measurement ([decode.cc:703](file:///home/cp/gem5/src/cpu/o3/decode.cc#L703), not relevant for hardware) and calls `inst->setCanIssue()` for zero-source-register instructions ([decode.cc:690](file:///home/cp/gem5/src/cpu/o3/decode.cc#L690), which marks them as ready to issue immediately). The `setCanIssue()` behavior is implicitly captured by the `ri_inst_src_ready` flags at the Rename stage (all sources ready for zero-source instructions). All signals, widths, and descriptions are the same as `fd_insts`.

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
| `ri_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Flattened architectural dest register IDs (arch regs derived from `staticInst` at Fetch; flattening computed at Rename via `flattenedDestIdx()`) | Rename |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Renamed physical destination registers | Rename |
| `ri_inst_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest | Rename |
| `ri_inst_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Renamed physical source registers | Rename |
| `ri_inst_src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag (bitmask: bit i = 1 means source i is ready). The IQ uses these per-source flags to determine *which* specific source operands are ready for dependency tracking. A count alone is insufficient. | Rename |
| `ri_inst_is_nop` | 1 | Instruction is a NOP | Fetch |

#### 3.4.4 IEW → Commit: Instruction Data Path (via WB→ROB)

> **Design decision: writeback updates ROB directly — no instruction bundle on
> `iew_to_commit`.** This spec adopts the optimization where the writeback path
> updates the ROB entry directly (writing result/fault/ready bits into the ROB
> via the `wb_rob_update_*` signals in Section 3.3.22) rather than carrying a
> full instruction bundle through `iew_to_commit`. The ROB is the single source
> of truth for Commit. The `iew_to_commit` interface carries **only squash
> signals** (see Section 3.1.7).
>
> In gem5, `IEWStruct.insts[MaxWidth]` carries completed `DynInstPtr` objects
> from IEW to Commit, where `markCompletedInsts()` at
> [commit.cc:1332-1342](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1332-L1342)
> calls `setCanCommit()` on each. In this hardware-friendly design, that
> function is replaced by the `wb_rob_update_set_can_commit` signal (Section
> 3.3.22), which directly marks the ROB entry as commit-ready.
>
> The complete ROB entry field list (including both rename-time and
> writeback-time fields) is documented in Section 3.4.15.

> **Note:** This table is a subset of the full `rob_head_inst` fields in Section
> 3.4.15, showing only the fields that Commit actually reads during commit
> processing. The WB→ROB update path also writes execution result data
> (`wb_rob_update_result`, `wb_rob_update_effective_addr`) into the ROB entry,
> but these are consumed internally by the ROB for store writeback and are not
> read by Commit's commit logic.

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

**`bc_squash_inst`** — instruction causing the squash (set for **all** IEW-originated squashes, including branch mispredicts and memory violations; NULL for trap/TC squashes — see Section 3.2 signal table for full semantics):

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
| `lsqei_mem_size` | SizeWidth | Memory access size |
| `lsqei_mem_req_flags` | FlagsWidth | Memory request flags |
| `lsqei_mem_data` | DataWidth | Store data (stores) |
| `lsqei_lq_idx` | log2(LQSize+1) | LQ index (loads) |
| `lsqei_sq_idx` | log2(SQSize+1) | SQ index (stores) |
| `lsqei_is_atomic` | 1 | Atomic memory operation |

> **Note on `physEffAddr`:** The physical effective address (`physEffAddr`) is
> **not** an input to the LSQ execute interface. It is an LSQ-internal result of
> DTLB translation, computed by the `finish()` callback
> ([lsq.cc:859](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L859)) and stored on the
> `DynInst`. The LSQ uses the physical address internally for D-cache access and
> snoop comparison. The IEW stage provides only the virtual effective address
> (`lsqei_eff_addr`) to the LSQ; the LSQ performs translation and populates
> `physEffAddr` internally.

#### 3.4.13 IQ → MemDepUnit: `mdu_insert_load_inst` / `mdu_insert_store_inst` / `mdu_insert_non_spec_inst` DynInst Fields

Carried in `iq_to_mdu` (Section 3.3.15). See [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.1 for the authoritative field definition.

| Signal | Width | Description |
|--------|-------|-------------|
| `mduii_seqnum` | SeqNumWidth | Sequence number |
| `mduii_tid` | ThreadIdWidth | Thread ID |
| `mduii_is_load` | 1 | Is a load (1) or store (0) |
| `mduii_is_atomic` | 1 | Is an atomic (acts as both load and store) |
| `mduii_pc` | AddrWidth | Instruction PC (for StoreSet SSIT lookup) |
| `mduii_is_read_barrier` | 1 | Is a read barrier / load-acquire |
| `mduii_is_write_barrier` | 1 | Is a write barrier / store-release |
| `mduii_is_htm_cmd` | 1 | Is an HTM command |
| `mduii_ready_to_issue` | 1 | All register operands are ready at dispatch |

#### 3.4.14 IQ → MemDepUnit: `mdu_regs_ready_inst` / `mdu_non_spec_inst` / `mdu_reschedule_inst` DynInst Fields

Carried in `iq_to_mdu` (Section 3.3.15). See [MemDepUnit block spec](MemDepUnit_Block_Spec.md) Section 4.7.3 for the authoritative field definition.

| Signal | Width | Description |
|--------|-------|-------------|
| `mduri_seqnum` | SeqNumWidth | Sequence number of instruction |

#### 3.4.15 Commit ↔ ROB: `rob_head_inst` DynInst Fields

Carried in `rob_to_commit` (Section 3.3.12). ROB head read response. Used by
Commit to determine if the head instruction can commit and to update state.
This is the **top-level interface view** of the ROB entry (read perspective);
the **authoritative** ROB entry field definition with explicit bit widths is
in [ROB_Block_Spec.md](ROB_Block_Spec.md) Section 4.0. Section 3.4.4
explains the design decision for why the `iew_to_commit` instruction bundle
was removed, and Section 3.4.16 documents the rename-time write interface.

> **Note on overlap with Section 3.4.16:** The ROB entry is a single physical structure.
> Fields marked "Rename insert" below are written once at ROB allocation time
> (same fields as Section 3.4.16 `robii_*`). Fields marked "WB→ROB update" are written
> later by the writeback path (Section 3.3.22). Both sections describe the same
> ROB entry from different access perspectives (read vs write).

| Signal | Width | Description | Source |
|--------|-------|-------------|--------|
| `robhi_seqnum` | SeqNumWidth | Sequence number | Rename insert |
| `robhi_tid` | ThreadIdWidth | Thread ID | Rename insert |
| `robhi_pc` | AddrWidth | Instruction PC | Rename insert |
| `robhi_status` | 2 | Instruction status: InROB(0), CanCommit(1), Squashed(2). See ROB block spec Section 2.4 for truth table. | WB→ROB update or Squash |
| `robhi_executed` | 1 | Execution complete flag. Informational for ROB; consumed by Commit for non-speculative dispatch decisions. | WB→ROB update or Rename insert (NOPs) |
| `robhi_fault` | FaultWidth | Fault status (NoFault if none) | WB→ROB update |
| `robhi_can_commit` | 1 | All results ready, can be committed | WB→ROB update |
| `robhi_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Rename insert |
| `robhi_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs | Rename insert |
| `robhi_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Speculative physical destination regs (committed on retire) | Rename insert |
| `robhi_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical regs (to reclaim) | Rename insert |
| `robhi_is_store` | 1 | Instruction is a store | Rename insert |
| `robhi_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers | Rename insert |
| `robhi_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices | Rename insert |
| `robhi_dest_misc_reg_val[MaxMiscRegs]` | DataWidth | Dest misc register values | WB→ROB update |

#### 3.4.16 Rename → ROB: `rob_insert_inst` DynInst Fields

Carried in `rename_to_rob` for ROB entry allocation (Section 3.3.4). This is the Rename→ROB insert interface, which is an intentional HW deviation from gem5 — in gem5, Commit reads from `fromRename` and calls `rob->insertInst()` (see Section 3.3.4 note).

> **Note on required fields for squash recovery:** Since this spec removes the
> Rename history buffer (see Section 3.3.14), each ROB entry **must** carry
> sufficient state for squash recovery. On squash, the Rename stage walks the
> ROB from the squashed sequence number and uses `rmap_set_req` (Section 3.3.1)
> to restore each architectural register to its previous physical mapping. This
> requires the ROB entry to store the previous physical register mapping for
> each destination register. The fields below include these squash-recovery-
> critical fields. In gem5, the ROB stores a full `DynInstPtr` which carries
> all this information implicitly; a hardware implementation must store these
> fields explicitly in the ROB entry.
>
> **Note on squash recovery atomicity:** In gem5, `Rename::doSquash()` walks the
> history buffer in a single software loop (unbounded). In hardware, the ROB
> walk during squash recovery has a fixed per-cycle bandwidth — `SquashWidth`
> entries per cycle (Section 3.3.4, Section 5.1). The rename map is updated incrementally as the ROB walk
> proceeds. While the squash is in progress, the rename map is in a partially
> restored state; the Rename stage must be stalled until the walk completes.
> Alternatively, a bulk-restore can accumulate `prevPhysReg` values during the
> ROB walk and apply all `rmap_set_req` operations atomically after completion;
> this avoids exposing intermediate rename map state but adds a buffer.

| Signal | Width | Description |
|--------|-------|-------------|
| `robii_seqnum` | SeqNumWidth | Sequence number |
| `robii_tid` | ThreadIdWidth | Thread ID |
| `robii_pc` | AddrWidth | Instruction PC |
| `robii_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `robii_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (full `RegId` carrying register class + index — see note below; for squash recovery: used with `rmap_set_req` to restore arch→phys mappings) |
| `robii_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers (for commit: used to identify which phys regs are now committed) |
| `robii_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest (critical for squash recovery: `rmap_set_req(archReg, prevPhysReg)` restores the old mapping) |
| `robii_is_store` | 1 | Instruction is a store (for commit store writeback) |
| `robii_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers |
| `robii_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices (for commit `updateMiscRegs()`) |

> **Important structural difference:** `RenameHistory` has one entry per
> **destination register**, while the ROB has one entry per **instruction**.
> The ROB entry therefore carries arrays (`robii_flat_dest_reg[]`,
> `robii_phys_dest_reg[]`, `robii_prev_phys_reg[]`) indexed by destination
> register number within the instruction. This means the ROB walk processes
> one instruction per step (with potentially multiple dest regs per step),
> while the history buffer walk processed one dest reg per step.
>
> **Mapping from gem5 `RenameHistory` to ROB entry fields:** Since this spec
> removes the Rename history buffer (see Section 3.3.14), the ROB entry must
> carry all information that was previously in `RenameHistory`
> ([rename.hh:301-320](file:///home/cp/gem5/src/cpu/o3/rename.hh#L301-L320)).
> The mapping is:
>
> | `RenameHistory` field | ROB entry field | Purpose |
> |-----------------------|-----------------|---------|
> | `instSeqNum` | `robii_seqnum` | Instruction identification |
> | `archReg` | `robii_flat_dest_reg[MaxDestRegs]` | Architectural register for squash recovery: `rmap_set_req(archReg, prevPhysReg)` restores the old mapping. **Note:** In gem5, `archReg` is of type `RegId` ([rename.hh:314](file:///home/cp/gem5/src/cpu/o3/rename.hh#L314)) which carries both the register class (IntRegClass, FloatRegClass, MiscRegClass, etc.) and the index within that class. The "flat" in gem5's `flattenedDestIdx()` refers to the unified index within a single instruction's dest register list, not a global flat index. A hardware implementation must carry the full register class + index to correctly dispatch `rmap_set_req` to the per-class rename map. |
> | `newPhysReg` | `robii_phys_dest_reg[MaxDestRegs]` | Physical register allocated by this instruction; used at commit to identify the committed mapping and at squash for `freeingInProgress` |
> | `prevPhysReg` | `robii_prev_phys_reg[MaxDestRegs]` | Previous physical register; critical for squash recovery (`rmap_set_req(archReg, prevPhysReg)`) and for commit-time reclamation (`cmt_fl_free_req(prevPhysReg)`) |
>
> **Note on gem5's squash recovery data source:** gem5 uses a **separate history
> buffer** (`std::list<RenameHistory> historyBuffer[tid]` at
> [rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) for squash
> recovery, **not** the ROB. The `doSquash()` method at
> [rename.cc:936-966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L936) walks
> this history buffer to restore rename map entries. The history buffer is
> populated at rename time via `push_front` ([rename.cc:1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1153)).
> This spec replaces the history buffer with ROB-based recovery — each ROB entry
> carries the `prevPhysReg` array, eliminating the need for a separate history
> structure. This is a deliberate hardware-friendly deviation from gem5.

#### 3.4.17 Compound Type Expansions for Scalar Signals

**PhysRegIdWidth** — expanded for signals like `rmap_lookup_phys` (Section 3.3.1),
`fl_alloc_phys_reg` (Section 3.3.2), `sb_unset_phys_reg` (Section 3.3.3):

| Signal | Width | Description |
|--------|-------|-------------|
| `phys_reg_class` | RegClassWidth | Register class (Int/Float/Vec/VecElem/VecPred/Mat/CC/Misc) |
| `phys_reg_index` | log2(MaxPhysRegs+1) | Index within register class |
| `phys_reg_flat_index` | log2(TotalPhysRegs+1) | Flat index across all register classes (derivable from class + index via a lookup table; included for convenience but need not be a separate wire in a hardware implementation) |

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

> **Note on pipeline register latency:** In gem5, the `TimeBuffer` introduces a
> one-cycle delay between stages — a value written by stage N is visible to
> stage N-1 only on the next cycle. This applies to **all** TimeBuffer-based
> interfaces in gem5, including the backward bus (squash, block/unblock,
> occupancy signals). This spec's timing recommendations below deviate from
> gem5 by recommending **combinational (same-cycle)** visibility for backward
> control signals, eliminating the backward bus register delay. This is a
> hardware-friendly optimization that removes the need for `instsInProgress`
> shadow counters (see the note on in-flight hazard accounting in Section 3.2.1).
> For forward data paths (instruction bundles), a one-cycle pipeline register
> delay is assumed between each stage. The IEW→Commit forward path also has a
> one-cycle registered delay (see Section 3.1.7 for squash latency analysis).

**Recommended signal classification:**

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| Forward instruction bundles (`*_to_*`) | `*_valid`, `*_insts`, `*_size` | **Registered** (next-cycle) | Pipeline register between stages; written in cycle N, visible in N+1 |
| Backward squash | `bc_*_squash`, `bc_*_squash_seqnum`, `bc_rob_squashing` | **Combinational** (same-cycle) | Squash must reach all stages immediately to prevent execution of wrong-path instructions |
| Backward block/unblock | `bc_*_block`, `bc_*_unblock` | **Combinational** (same-cycle) | Stalls must take effect immediately to prevent buffer overflow |
| Structural hazard occupancy | `bc_free_*_entries`, `bc_used_*`, `bc_rob_empty` | **Combinational** (same-cycle) | Must reflect real-time occupancy to eliminate `instsInProgress` shadow counters |
| IQ wakeup (WB→IQ) | `iq_wakeup_valid`, `iq_wakeup_inst` | **Combinational** (same-cycle, default) | Back-to-back dependent issue requires producer's result to wake consumer in same cycle (critical timing path). Configurable via `IQ_WAKE_SELECT_CYCLES` (default 1; set to 2 if timing cannot close — adds 1 cycle of issue latency). See Section 3.3.5 for the parameter definition and Section 5.6 for timing analysis. |
| WB→Scoreboard | `wb_sb_set_req_*` | **Combinational** (same-cycle) | Enables next-cycle reads to see updated state |
| WB→ROB | `wb_rob_update_*` | **Combinational** (same-cycle) | Commit must see completion status immediately for cycle-by-cycle commit decisions |
| IQ→Execute | `ie_valid`, `ie_insts`, `ie_size` | **Registered** (next-cycle) | Pipeline register between issue and execute stages |
| Rename→ROB insert | `rob_insert_*` | **Combinational** (same-cycle) | Must take effect in same cycle for commit to see the ROB state. **Timing concern:** If Rename inserts and Commit reads the ROB head in the same cycle, a read-after-write hazard may arise. A hardware implementation may use a half-cycle boundary (Rename writes in first phase, Commit reads in second phase) or register the insertion (visible to Commit next cycle) with a corresponding adjustment to the structural hazard check. |
| Commit→RenameMap | `cmt_rmap_set_*` | **Combinational** (same-cycle) | Architectural state update must be visible for next fetch/rename cycle |
| Commit→FreeList | `cmt_fl_free_*` | **Combinational** (same-cycle) | PhysReg reclamation must be visible to Rename in next cycle |
| BAC↔BPredUnit | prediction request/response | **Combinational** (same-cycle request, registered for multi-cycle BPU) | BPU lookup latency may span multiple cycles; pipeline accordingly. `hist_idx` allocated at `predict()` time, flows through pipeline. |

> **Note on timing closure:** The IQ wakeup (CAM match) + select (arbitration)
> path is the dominant critical path in O3 processors. If timing cannot close
> with combinational wakeup, a hardware implementation may register the wakeup
> signals (pipeStage=1 cycle), at the cost of one additional cycle of latency
> for back-to-back dependent instructions.

1. **BAC** generates fetch targets using BPredUnit (unified `predict_req` — BTB
   lookup + cPred + RAS + iPred), allocates `hist_idx` across all 5
   StorageManager instances, places fetch targets in the FTQ.
2. **Fetch** reads FTQ entries, accesses I-cache, creates DynInst entries,
   outputs to Decode via `fetch_to_decode`.
3. **Decode** reads `fetch_to_decode`, performs decode, outputs to Rename
   via `decode_to_rename`.
4. **Rename** reads `decode_to_rename`, allocates physical registers (FreeList),
   looks up mappings (RenameMap), marks destinations busy (Scoreboard),
   checks hazards (ROB/IQ/LSQ capacities from backward bus), outputs to
   IEW via `rename_to_iew`. **Serializing instructions** (marked
   `SerializeBefore` or `SerializeAfter`) stall in Rename until the ROB
   is empty — see Section 2.5 for the full mechanism and trigger conditions.
5. **IEW/Dispatch** reads `rename_to_iew`, for each instruction routes as
   follows: non-memory ops → IQ; loads → LSQ + IQ; stores → LSQ + IQ
   (store conditionals → LSQ + IQ non-speculative); atomics → LSQ (as stores)
   + IQ non-speculative; barriers → IQ (via insertBarrier); non-speculative
   non-memory ops → IQ non-speculative; NOPs call `recordProducer()` (which internally calls `addToProducers()` — this executes but is effectively a no-op since NOPs have `numDestRegs() == 0`, so the producer-registration loop body never runs; see Section 2.6) but bypass IQ scheduling insertion (`add_to_iq = false`).

6. **Rename (ROB Insertion)** — as part of the rename operation, Rename
   inserts each renamed instruction directly into the ROB via `rob_insert`
   signals (Section 3.3.4). This is an intentional HW deviation from gem5;
   see Section 3.3.4 note for rationale and alternative approach.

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

10. **Commit** reads squash signals from `iew_to_commit` (Section 3.1.7),
    reads ROB head entries (Section 3.3.12), marks ROB entries completed
    via WB→ROB direct update (Section 3.3.22), commits ready instructions
    (updates RenameMap via `setEntry()`, reclaims old physical registers
    directly to FreeList via `cmt_fl_free_req` signals — see Section 3.3.14
    for the full `freeingInProgress` protocol), initiates squashes for
    traps/interrupts.

11. **Backward Control Bus** aggregates all backward signals (squash,
    block/unblock, free entry counts) and distributes them to all stages.

---

## 5. Hardware Implementation Considerations

### 5.1 Squash Bandwidth and ROB Walk Recovery

A squash must invalidate all instructions younger than the squash point across
every pipeline stage and structure (IQ, LSQ, ROB, Rename history). The squash
bandwidth — the number of instructions that can be removed per cycle — directly
affects the pipeline's recovery latency. In gem5, squash is handled by iterating
over internal data structures (e.g., `ROB::squash()` walks the ROB, `IQ::squash()`
walks the IQ), which is unbounded in software. A hardware implementation must
choose a fixed squash width (e.g., 4–8 instructions per cycle) and account for
multi-cycle squash latency when the number of squashed instructions exceeds this
width. The `bc_*_rob_squashing` signal must remain asserted until the squash is
fully drained.

**Design parameter: `SquashWidth`** — the number of instructions that can be
invalidated per cycle in each structure (IQ, LSQ, ROB). Typical values: 4–8.
This parameter must be defined alongside `MaxWidth`, `ROBSize`, `IQSize`, etc.

> **Critical concern: ROB walk for squash recovery.** This spec replaces the
> Rename history buffer with ROB walking for squash recovery (Section 3.3.14).
> With a 1-entry/cycle ROB walk bandwidth (without checkpointing), a full
> 256-entry ROB squash takes 256 cycles — unacceptable for a high-performance O3 core. A hardware
> implementation **must** address this with one of:
>
> 1. **Rename map checkpointing (recommended)** — snapshot the rename map at
>    every branch prediction point (or at fixed intervals, e.g., every 16–32
>    instructions). On squash, restore the nearest checkpoint and walk only the
>    ROB entries between the checkpoint and the squash point for
>    `freeingInProgress` register identification. This is the approach used by
>    most real O3 processors (e.g., ARM Cortex-A series, Intel P6-family) because
>    it bounds squash recovery latency to `checkpoint_interval + SquashWidth`
>    cycles regardless of ROB size. The checkpoint SRAM area is modest: one
>    checkpoint holds `NumArchRegs × NumRegClasses_renameable` physical register mappings
>    (typically 200–400 entries × log2(NumPhysRegs) bits each). With per-branch
>    checkpointing, squash recovery completes in `SquashWidth` cycles (just the
>    `freeingInProgress` walk). See Section 3.3.14 for the `freeingInProgress`
>    protocol that operates in parallel with checkpoint restore.
>
> 2. **Wider ROB walk bandwidth** — read and process `SquashWidth` ROB entries
>    per cycle (e.g., 4–8 entries/cycle). This requires multi-port ROB read
>    capability but preserves the single-structure recovery approach. Simpler
>    than checkpointing but scales poorly: a 512-entry ROB with 8-wide walk
>    still takes 64 cycles.
>
> 3. **Hybrid: checkpoint + ROB walk** — use checkpoints for the rename map
>    restoration (fast, bounded latency), and walk the ROB only for
>    `freeingInProgress` register identification (can be done lazily in the
>    background while the pipeline resumes). This decouples the critical
>    rename-map restore (needed before Rename can resume) from the non-critical
>    register reclamation (can lag behind).
>
> **This spec's requirement: Option 3 (hybrid) is mandatory** for any ROB
> larger than 64 entries. Pure ROB walking (Option 2) without checkpointing is
> **non-viable** for production designs — a 256-entry ROB with 1-entry/cycle walk
> takes 256 cycles to recover (with `SquashWidth=1`), during which the entire
> pipeline is stalled. For small ROBs (≤64 entries), Option 2 with
> `SquashWidth = 4–8` is acceptable but still suboptimal. The hybrid approach decouples the critical rename-map restore
> (needed before Rename can resume) from the non-critical `freeingInProgress`
> register identification (can lag behind). The `SquashWidth` parameter applies
> to both the structure invalidation (IQ, LSQ) and the `freeingInProgress` drain.
>
> **Design parameter: `SquashCheckpointInterval`** — number of instructions
> between rename map checkpoints. Default: per-branch (every predicted branch
> instruction). Larger values reduce checkpoint area at the cost of longer
> worst-case squash recovery. Must satisfy:
> `SquashCheckpointInterval × MaxDestRegs ≤ freeingInProgress_buffer_depth`.

### 5.2 Forwarding Bypass Paths

The writeback→IQ wakeup path (Section 3.3.5, `iq_wakeup_valid`) and the
writeback→Scoreboard update path (Section 3.3.10, `wb_sb_set_req_valid`) form a
critical loop: a producing instruction's result must be forwarded to dependent
instructions in the IQ within the same cycle (or next cycle, depending on timing)
to enable back-to-back issue. A hardware implementation should provide a
forwarding bypass from the execute/writeback stage directly to the IQ's CAM
match logic, bypassing the register file for dependent instructions issued in
the next cycle. This is the standard "wake-and-issue" bypass path in out-of-order
processors.

### 5.3 FTQ History Encoding

As noted in Section 3.1.1, the `ftq_bpred_hist` signal carries a `hist_idx` —
a universal index across all five frontend `StorageManager` instances (FTQ,
hist_buf, cPred checkpoint, RAS checkpoint, iPred checkpoint). This replaces
gem5's `PredictorHistory` object, which contains branch predictor metadata
including opaque pointers to sub-predictor state (`bpHistory`, `indirectHistory`,
`rasHistory`).

**This spec's chosen approach — linked-list `hist_idx`.** The `hist_idx` is
allocated at `predict()` time and flows through the pipeline: FTQ entry →
ROB entry → commit/squash signal. All five StorageManager instances share the
same index space, synchronized at the same `hist_idx`. On squash,
`squash_to(tid, hist_idx)` updates the tail pointer in one cycle (O(1)
restart), and a background FSM frees entries over multiple cycles. On commit,
the linked list is walked from `head[tid]` in program order, processing up to
`commitWidth` entries per cycle. This approach:
- Eliminates seqnum comparisons (program order is explicit in `next` pointers)
- Eliminates per-entry `tid` fields (per-thread `head`/`tail` pointers)
- Provides O(1) squash restart latency
- Supports middle insertion for placeholder entries (via `insert_after()`)

See [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) Sections 2.2
and 3.1 for the full `StorageManager` specification and `hist_idx` lifecycle.

### 5.4 Register File Port Arbitration

As noted in Section 3.3.11, the register file has limited read/write ports. The
spec shows `rf_read_req_valid[MaxWidth × MaxSrcRegs]` logical requests (one per
source operand per issued instruction), but a physical register file typically
has 2–4 read ports per bank. The arbitration protocol between concurrent
requestors (multiple issue slots reading source operands, multiple writeback
ports writing results) must be defined by the hardware implementation. Common
approaches include:

- **Banking by register class:** Separate int, float, and vector register files
  with independent ports.
- **Time-multiplexing:** Spread register file access across multiple cycles for
  wide issue widths.
- **Operand forwarding:** Bypass the register file entirely for back-to-back
  dependent instructions, reading the result directly from the writeback bus.

### 5.5 PCStateBase Fixed-Width Encoding

Several signals in this spec carry PC state (e.g., `bc_commit_pc`, `ic_next_pc`,
`bc_decode_next_pc`). In gem5, these are `std::unique_ptr<PCStateBase>`
— a polymorphic type whose size varies by ISA (e.g., ARM `PCState` carries
additional instruction-set-state fields beyond the PC). A hardware implementation
must choose a fixed-width encoding. Recommended approach: define a flattened
struct with a fixed-size PC field (e.g., 64 bits) plus a small ISA-specific
extension field (e.g., 16–32 bits for ARM IT state, RISC-V CSR state, etc.).
The extension field width is an ISA-specific design parameter.

### 5.6 Critical Path Timing

The following paths dominate cycle time in an O3 processor and must be
carefully designed for timing closure:

| Path | Description | Dominant Sub-Path | Mitigation Strategies |
|------|-------------|-------------------|----------------------|
| **Wakeup→Select** | WB writes result → IQ CAM matches dest against consumer src regs → ready bits set → select arbiter picks oldest ready per op-class | CAM match + priority arbiter | (1) Pipeline wakeup and select across 2 cycles (adds 1 cycle of issue latency); (2) Bank the IQ by op-class for parallel CAM; (3) Use age-ordered pickers with prefix-sum instead of full priority arbiter |
| **Store→Load Forwarding** | Load address computed → SQ CAM for address match → size/offset overlap check → forwarding mux | SQ content-addressable memory (CAM) | (1) Partition SQ into sub-banks searched in parallel; (2) Limit forwarding to most recent N stores; (3) Use bloom filters for fast negative match |
| **Rename** | Read map table → allocate free physical registers → check scoreboard readiness → check structural hazards (ROB/IQ/LSQ occupancy) → write map table | Map table read + free list allocation + structural hazard comparison | (1) Pre-compute hazard checks from previous cycle's occupancy values; (2) Pipeline rename across 2 cycles (rename + dispatch); (3) Use register cache to reduce map table port pressure |
| **BPU Lookup** | BAC provides PC → unified `predict_req` (BTB + cPred + RAS + iPred) → returns `hist_idx` + target | BTB address translation + RAM access | (1) Decoupled front-end with FTQ absorbing BPU latency; (2) Override BTB with next-line predictor for faster access; (3) Use smaller L0 BTB with single-cycle access |
| **Forward Bus Squash** | IEW detects mispredict → squash sent to Commit forward bus → Commit writes backward bus → all stages receive | Broadcast fan-out across all pipeline stages | (1) Fan out squash directly from IEW to backward bus (bypass Commit); (2) Use dedicated global squash wire instead of shared bus; (3) Pipeline squash propagation across 2 cycles |

> **Note on timing budget allocation:** In a typical 1 GHz design (1 ns cycle
> time), each critical path should target ≤ 800 ps to leave margin for wire
> delay and clock uncertainty. The wakeup→select path is typically the tightest
> and may require ~50% of the total cycle budget. If timing cannot close,
> consider pipelining (Wakeup=cycle N, Select=cycle N+1) which adds 1 cycle of
> issue latency for wake-and-issue chains but relieves the CAM/arbiter critical
> path.

### 5.7 Design Parameter Summary

The following table consolidates all design parameters referenced throughout this
specification. A hardware implementation must define values for all parameters
before beginning RTL design.

| Parameter | Description | Typical Value | Referenced In |
|-----------|-------------|---------------|---------------|
| `MaxWidth` | Maximum fetch/decode/rename width (instructions per cycle) | 4–8 | Sections 3.1.2–3.1.5, 3.2.1 |
| `IssueWidth` | Maximum issue width (instructions issued per cycle; typically ≤ `MaxWidth`, often 2–4 for 4–8 wide fetch) | 2–4 | Sections 3.3.5, 3.3.7 |
| `MaxThreads` | Number of hardware threads (SMT) | 1–4 | Throughout |
| `ROBSize` | Reorder Buffer entries per thread | 128–512 | Sections 3.2.1, 3.3.4, 5.1 |
| `IQSize` | Instruction Queue entries per thread | 32–128 | Sections 3.2.1, 3.3.5 |
| `LQSize` | Load Queue entries per thread | 32–64 | Sections 3.2.1, 3.3.8 |
| `SQSize` | Store Queue entries per thread | 32–64 | Sections 3.2.1, 3.3.8 |
| `MaxSrcRegs` | Maximum source registers per instruction | 4–8 | Sections 3.4.1, 3.4.7 |
| `MaxDestRegs` | Maximum destination registers per instruction | 2–4 | Sections 3.4.1, 3.3.14 |
| `MaxMiscRegs` | Maximum misc register destinations per instruction | 1–2 | Section 3.4.16 |
| `NumPhysRegs` | Total physical registers per class | 256–512 | Section 3.4.17 |
| `NumArchRegs` | Architectural registers per class | 32–64 | Section 5.1 |
| `NumRegClasses` | Number of register classes (int, float, vec, etc.) | 4–8 | Section 5.5 |
| `SquashWidth` | Instructions invalidated per cycle during squash | 4–8 | Section 5.1 |
| `SquashCheckpointInterval` | Instructions between rename map checkpoints | Per-branch or 16–32 | Section 5.1 |
| `FreeInProgressBufDepth` | Per-thread `freeingInProgress` buffer depth (max squashed phys regs held before safe free). Must be ≥ `ROBSize × MaxDestRegs` to guarantee no overflow for any ISA. A smaller depth (e.g., `ROBSize × 2`) is valid only when `MaxDestRegs ≤ 2` for all instructions; otherwise, walk throttling logic is required. | `ROBSize × MaxDestRegs` (worst-case safe) | Section 3.3.14 |
| `FetchQueueDepth` | Per-thread fetch output buffer depth (Fetch→Decode) | 8–16 | Section 3.1.3 |
| `DCACHE_HIT_CYCLES` | D-cache hit latency in cycles | 1–4 | Section 3.3.9 |
| `DTLB_HIT_CYCLES` | DTLB hit latency in cycles (0=combinational, 1=registered) | 1 | Section 3.3.18 |
| `FORWARDING_LATENCY` | Store-to-load forwarding latency in cycles (0=combinational, 1=registered). `1` recommended for `SQSize ≥ 16` | 1 | Section 3.3.8 |
| `ReqTagWidth` | DTLB request tag width for response matching. `log2(LQSize + SQSize)` bits | 6–7 | Section 3.3.18 |
| `IQ_WAKE_SELECT_CYCLES` | IQ wakeup+select latency (1=same cycle, 2=pipelined) | 1–2 | Section 3.3.5 |
| `SeqNumWidth` | Sequence number bit width | 48–64 | Throughout |
| `PCStateWidth` | PC state encoding width (ISA-specific) | 64–96 | Section 5.5 |
| `LoadPorts` | Number of D-cache load ports | 2–4 | Section 3.3.20 |
| `StorePorts` | Number of D-cache store ports | 1–2 | Section 3.3.20 |
| `MaxBPUHistoryDepth` | Maximum outstanding BPU history checkpoint entries | 32–128 | Section 3.3.21 |
| `MaxPinnedWrites` | Maximum pinned writes per instruction (multi-register dest) | 2–4 | Section 3.3.10 |
| `MaxCheckpoints` | Maximum rename map checkpoints per thread (mandatory for ROB > 64 entries) | 32–128 | Sections 3.3.22b, 5.1 |
| `FaultCodeWidth` | Fault type code bit width | 4–8 | Section 3.4.17 |
| `WritebackWidth` | Maximum simultaneous writeback slots | 2–4 | Section 3.3.11 |
| `DataWidth` | Scalar register data width (arch-width) | 64 | Section 3.3.11 |
| `MaxDataWidth` | Widest register data width across all classes | 512–4096 | PhysRegFile block spec Section 7 |
| `RF_READ_LATENCY` | Register file read latency in cycles (0=combinational, 1=registered, 2=double-registered) | 0, 1, or 2 | PhysRegFile block spec Section 4.1 |
| `RF_WRITE_LATENCY` | Register file write latency in cycles (0=same-cycle commit, 1=registered input) | 0 or 1 | PhysRegFile block spec Section 4.2 |
| `WIDE_REGISTER_MODE` | Wide register transfer mode | `MULTI_BEAT`, `WIDE_BUS`, or `DEDICATED_PORT` | PhysRegFile block spec Section 2.3 |
| `WideBeats` | Beats per wide register transfer (if `MULTI_BEAT`) | `ceil(MaxDataWidth / DataWidth)` | PhysRegFile block spec Section 2.3 |
| `rf_wide_endian` | Byte ordering for multi-beat wide register transfers | `Little` (default) or `Big` | PhysRegFile block spec Section 2.3 |
| `CSR_READ_LATENCY` | CSR file read latency in cycles (0=combinational, 1=registered) | 0 or 1 | PhysRegFile block spec Section 5.3 |
| `RF_BACKPRESSURE_MODE` | Read backpressure granularity (`SINGLE_BIT` or `PER_CLASS`) | `SINGLE_BIT` | PhysRegFile block spec Section 3.1 |
| `RF_DEDUP_READS` | Duplicate source-operand read port sharing (`TRUE` or `FALSE`) | `TRUE` | PhysRegFile block spec Section 6.1 |

---

## 6. Special Considerations

### 6.1 Squash Handling

Squashes can originate from Decode (control mispredict), IEW (branch mispredict
at execute, memory ordering violation), or Commit (trap, interrupt).

> **Note on frontend squash flow:** In the hardware model, frontend squashes
> use the linked-list `StorageManager`'s `squash_to(tid, hist_idx)` operation:
> the tail pointer is updated in **one cycle** (O(1) restart), and a background
> FSM frees entries from the old tail to `hist_idx` over multiple cycles.
> For FTQ-anchored squashes (`squashBpuHistories`), all five StorageManager
> instances (FTQ, hist_buf, cPred ckpt, RAS ckpt, iPred ckpt) execute
> `squash_to(tid, oldest_anchor)` simultaneously. For corrective squashes
> (commit/decode mispredict), the `hist_idx` of the mispredicted branch is
> carried in the squash signal, and the BPU corrects that entry then squashes
> all younger entries via `squash_to(tid, hist_idx)`. See
> [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) Sections 3.5
> and 7.2 for the full flow and rationale.

The squash signal propagates immediately as a combinational path through the
backward control bus (see Section 3.2.1 for full signal definitions). Key signals:
- `bc_*_squash[thread]` — squashes all stages
- `bc_*_rob_squashing[thread]` — ROB is currently processing a squash
- `bc_fetch_next_pc[thread]` — new PC for frontend redirect
- `bc_fetch_squash[thread]` — triggers frontend redirect

> **Note on `SerializeAfter` and squash interaction:** The `squashAfter`
> mechanism below is distinct from the `SerializeAfter` mechanism described in
> Section 2.5. `squashAfter` defers a squash to the next cycle (Commit cannot
> commit and squash simultaneously), while `SerializeAfter` holds younger
> instructions until a serializing instruction commits. See Section 2.5 for the
> `bc_serialize_after_active` signal and the `serializeOnNextInst` edge case.

### 6.1.1 `squashAfter` Two-Phase Deferred Squash

> In gem5, certain squash-triggering events cannot commit AND squash in the same
> cycle. The `squashAfter` mechanism defers the squash to the next cycle:
>
> **Phase 1 (Cycle N):** During `commitInsts()`, when a squash-triggering event
> is detected (e.g., instruction with `IsSquashAfter` flag at
> [commit.cc:1042-1043](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1042), drain
> pending at [commit.cc:1052](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1052),
> or quiesce live-lock avoidance at
> [commit.cc:1092](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1092)), the
> `squashAfter()` method is called
> ([commit.cc:588-597](file:///home/cp/gem5/src/cpu/o3/commit.cc#L588)). This
> sets `commitStatus[tid] = SquashAfterPending` and stores the squash-causing
> instruction in `squashAfterInst[tid]`. The instruction has already committed
> at this point, but further commits are stalled.
>
> **Phase 2 (Cycle N+1):** At the start of the next cycle's `commit()`, before
> `commitInsts()` runs, the `SquashAfterPending` status is detected at
> [commit.cc:776-780](file:///home/cp/gem5/src/cpu/o3/commit.cc#L776) and
> `squashFromSquashAfter()` is called
> ([commit.cc:571-586](file:///home/cp/gem5/src/cpu/o3/commit.cc#L571)). This:
> 1. Calls `squashAll(tid)` to squash all in-flight instructions
> 2. Sets `toIEW->commitInfo[tid].squashInst = squashAfterInst[tid]` for
>    frontend re-steer
> 3. Sets `commitStatus[tid] = ROBSquashing`
>
> A hardware implementation needs: (1) a per-thread `commit_squash_after_pending`
> state register, (2) a holding register for the squash-causing instruction
> (`squashAfterInst[tid]`), and (3) logic to check this pending state at the
> start of each commit cycle, before processing new commits.

### 6.2 Block/Unblock Flow Control

Back-pressure flows upstream via the backward control bus (see Section 3.2.1
for signal definitions; signal names use **producer-based** naming convention):
- IEW → Rename: `bc_iew_block[thread]` / `bc_iew_unblock[thread]`
  (maps to `TimeStruct.iewBlock`, produced by IEW at [iew.cc:529](file:///home/cp/gem5/src/cpu/o3/iew.cc#L529))
- Rename → Decode: `bc_rename_block[thread]` / `bc_rename_unblock[thread]`
  (maps to `TimeStruct.renameBlock`, produced by Rename)
- Decode → Fetch: `bc_decode_block_to_fetch[thread]` / `bc_decode_unblock_to_fetch[thread]`
  (maps to `TimeStruct.decodeBlock`, produced by Decode at [decode.cc:282](file:///home/cp/gem5/src/cpu/o3/decode.cc#L282))

> **Note:** gem5's `FetchComm.block` ([comm.hh:117](file:///home/cp/gem5/src/cpu/o3/comm.hh#L117)) is **dead code** —
> it is never written or read by any stage (see Appendix A.2). Fetch is blocked
> by Decode's `bc_decode_block_to_fetch` signal, not by a signal from Fetch itself.

### 6.2.1 Skid Buffer / Stall Protocol

> **Critical for hardware correctness.** In gem5, inter-stage communication
> uses `TimeBuffer` objects with one-cycle latency. When a downstream stage
> blocks, instructions that were already written into the TimeBuffer by the
> upstream stage are still in flight and will arrive at the downstream stage
> on the next cycle. These in-flight instructions must not be lost.

In gem5, the IEW stage implements a **skid buffer** mechanism
([iew.cc:621-639](file:///home/cp/gem5/src/cpu/o3/iew.cc#L621-L639)):

1. **Block detection:** When IEW's internal resources (IQ, LSQ) are full,
   `IEW::block(tid)` is called, which sets `iewBlock[tid] = true` on the
   backward bus and calls `skidInsert(tid)` to drain any instructions
   already in the `fromRename` TimeBuffer into a per-thread skid buffer
   (`skidBuffer[tid]`).

2. **Skid buffer drain:** While blocked, IEW transitions to `Unblocking`
   status. On each subsequent cycle, it continues to drain instructions
   from the skid buffer. New instructions arriving from Rename (which may
   have been sent before the block signal propagated) are also captured
   into the skid buffer.

3. **Unblock:** When the skid buffer is empty and internal resources are
   available, IEW asserts `iewUnblock[tid] = true` and transitions back
   to `Running` status.

A hardware implementation **must** replicate this protocol for every
pipeline stage boundary where back-pressure can occur. The primary cases are:

1. **Rename→IEW** (documented above): IEW blocks when IQ/LSQ are full.
   Skid buffer sized for `pipeline_latency × issue_width` instructions.

2. **Decode→Rename**: Rename blocks when ROB/IQ/LSQ free entries are
   insufficient (structural hazard). Decode has its own skid buffer
   (`skidBuffer[MaxThreads]`, [decode.hh](file:///home/cp/gem5/src/cpu/o3/decode.hh))
   and follows the same Blocked→Unblocking→Running state machine as IEW.
   The `renameBlock`/`renameUnblock` signals (produced by Rename, consumed by
   Decode) on the backward bus control this.

3. **Fetch→Decode**: Decode blocks when Rename is blocked (back-pressure
   propagates upstream). The `decodeBlock`/`decodeUnblock` signals (produced by
   Decode, consumed by Fetch) on the backward bus propagate the block to Fetch.
   Fetch must capture any instructions already in the inter-stage register into
   a skid buffer.

The required mechanism for all boundaries is:

- **Per-thread skid buffer** at each stage boundary, sized to hold at
  least `pipeline_latency × issue_width` instructions (the number of
  instructions that can be in flight in the inter-stage pipeline
  registers at any time).
- **Block signal timing:** The block signal must be asserted in the same
  cycle that the downstream stage detects it cannot accept more
  instructions. The upstream stage must stop sending new instructions
  on the next cycle after observing the block signal.
- **Skid capture:** On the cycle the block signal is asserted, any
  instructions already in the inter-stage pipeline registers must be
  captured into the skid buffer — they cannot be dropped.
- **Drain before unblock:** The downstream stage must not assert unblock
  until the skid buffer is fully drained and internal resources are
  available.

### 6.3 SMT (Simultaneous Multi-Threading)

All interfaces support per-thread signaling where applicable (indexed by
`[MaxThreads]`). The backward control bus carries thread-specific information.
Stage local queues (skid buffers) are per-thread.

> **Resource Sharing and Arbitration Policies:** gem5 supports three
> `SMTQueuePolicy` modes for shared queue resources, configurable per structure:
> - **Dynamic** — all entries shared across threads (no per-thread limit)
> - **Partitioned** — entries evenly divided among threads (default for IQ and ROB)
> - **Threshold** — each thread guaranteed a percentage of total entries
>
> Per-structure gem5 defaults and policies:
>
> | Resource | Policy | gem5 Config | Notes |
> |----------|--------|-------------|-------|
> | **IQ entries** | Partitioned (default) | `smtIQPolicy` at [inst_queue.cc:69](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L69) | Per-thread `maxEntries[tid]` tracked via `count[MaxThreads]` at [inst_queue.hh:103](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L103) |
> | **ROB entries** | Partitioned (default) | `robPolicy` at [rob.hh:90](file:///home/cp/gem5/src/cpu/o3/rob.hh#L90) | Same Dynamic/Partitioned/Threshold options as IQ |
> | **FU pool** | Thread-agnostic (global) | `FUPool::getUnit()` at [fu_pool.cc:165](file:///home/cp/gem5/src/cpu/o3/fu_pool.cc#L165) | No per-thread arbitration — first ready instruction that calls `getUnit()` wins. Thread priority is implicitly determined by the IQ's age-based scheduling order. |
> | **Commit** | RoundRobin (default) or OldestReady | `CommitPolicy` enum at [commit.cc:1449](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1449) | RoundRobin rotates thread priority after each commit; OldestReady picks the thread whose head ROB entry has the smallest seqNum. |
> | **Fetch** | Per-thread interleaving | Fetch interleaves threads across I-cache accesses | Per-thread fetch state machines are independent (Section 3.3.17) |
>
> Commit in gem5 reads the **CommitPolicy** parameter at startup to determine the scheduling policy ([commit.cc:1449](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1449)). A hardware implementation must replicate this policy selection, typically as a configurable register or compile-time parameter.

A hardware implementation needs the following commit arbitration signals:

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_thread_select[MaxThreads]` | MaxThreads | One-hot thread selection for commit this cycle |
| `cmt_thread_ready[MaxThreads]` | MaxThreads | Per-thread ROB head is ready to commit |
| `cmt_thread_rob_empty[MaxThreads]` | MaxThreads | Per-thread ROB is empty |

The commit arbiter evaluates `cmt_thread_ready` using the selected policy (RoundRobin rotates priority after each commit; OldestReady picks the thread whose head ROB entry has the smallest seqNum) and asserts `cmt_thread_select` for exactly one thread per cycle.

A hardware implementation must define the sharing policy for each resource.
The IQ and ROB partitioning policies are particularly important: they affect
how many instructions each thread can have in-flight, which directly impacts
single-thread performance in mixed workloads. The FU pool's thread-agnostic
design means thread fairness depends entirely on the IQ scheduling order
(oldest-first per op-class priority queue at [inst_queue.cc:849](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L849)).

> **Consolidated SMT Policy Summary:** The following table consolidates all
> SMT-related policies across the pipeline for hardware implementation
> reference. Each policy is configurable unless noted as fixed.

> | Resource / Decision | Policy | Config Key | Default | Notes |
> |---------------------|--------|------------|---------|-------|
> | **IQ entries** | Partitioned / Dynamic / Threshold | `smtIQPolicy` | Partitioned | Per-thread `maxEntries[tid]` tracked via `count[MaxThreads]` |
> | **ROB entries** | Partitioned / Dynamic / Threshold | `robPolicy` | Partitioned | Same options as IQ |
> | **LQ entries** | Partitioned / Dynamic / Threshold | `smtLSQPolicy` | Partitioned | Per-thread LQ limits |
> | **SQ entries** | Partitioned / Dynamic / Threshold | `smtLSQPolicy` | Partitioned | Per-thread SQ limits |
> | **FU pool** | Thread-agnostic (global) | N/A | N/A | No per-thread arbitration; thread priority implicit in IQ age-based scheduling |
> | **Commit arbitration** | RoundRobin / OldestReady | `CommitPolicy` | RoundRobin | RoundRobin rotates after each commit; OldestReady picks smallest seqNum |
> | **Fetch arbitration** | RoundRobin / Branch / IQCount / LSQCount | `SMTFetchPolicy` | RoundRobin | Branch is unimplemented in gem5; IQCount/LSQCount favor threads with fewer in-flight ops |
> | **Rename serialization** | Per-thread SerializeStall | N/A | N/A | SerializeBefore stalls until `bc_rob_empty` (four-way conjunction); SerializeAfter uses `bc_serialize_after_active` |
> | **Squash recovery** | Per-thread | N/A | N/A | Each thread squashes independently; `bc_*_squash[tid]` indexed by thread |
> | **FreeList sharing** | Global across threads | N/A | N/A | Physical registers shared; allocation is first-come-first-served |
> | **Scoreboard** | Global across threads | N/A | N/A | Single scoreboard indexed by physical register; no per-thread partitioning |
> | **RenameMap** | Per-thread | N/A | N/A | Separate speculative and commit maps per thread |

### 6.4 Decoupled Frontend Mode

In decoupled mode, the critical path BAC→FTQ→Fetch replaces BAC→Fetch. The
`ftq_to_fetch` interface carries fetch targets, and BAC populates FTQ via
`bac_to_ftq`. The FTQ is a per-thread structure with squash/lock support.

> **Note on linked-list StorageManager:** In the hardware model, the FTQ is
> one of five `StorageManager` instances in the frontend. All five share the
> same `hist_idx` index space. The `ftq_bpred_hist` field in each FTQ entry
> carries the `hist_idx` that links to the corresponding hist_buf entry and
> sub-predictor checkpoints. Squash is O(1) via `squash_to(tid, hist_idx)`.
> See [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md) for the
> full frontend subsystem specification.

---

## 7. Summary of Interfaces

| From | To | Interface Name | gem5 Equivalent | Direction |
|------|----|---------------|-----------------|-----------|
| BAC | FTQ | `bac_to_ftq` | Direct method calls | Forward |
| FTQ | Fetch | `ftq_to_fetch` | Queue access | Forward |
| Fetch | Decode | `fetch_to_decode` | TimeBuffer\<FetchStruct\> | Forward |
| Decode | Rename | `decode_to_rename` | TimeBuffer\<DecodeStruct\> | Forward |
| Rename | IEW | `rename_to_iew` | TimeBuffer\<RenameStruct\> | Forward |
| Rename | Commit | `rename_to_commit` | ~~TimeBuffer\<RenameStruct\>~~ **SUPERSEDED** — not used in this spec; Rename inserts directly into ROB via Section 3.3.4; authoritative rationale in Section 3.1.6; signal table in Appendix A.1 | Forward |
| IEW | Commit | `iew_to_commit` | TimeBuffer\<IEWStruct\> (squash signals only; instruction completion via WB→ROB direct update) | Forward |
| IQ | Execute | `iq_to_exec` | TimeBuffer\<IssueStruct\> | Forward |
| All Later | All Earlier | `backward_control` | TimeBuffer\<TimeStruct\> | Backward |
| Rename | RenameMap | `rename_to_rmap` + `rmap_to_rename` | `renameMap->rename/lookup/setEntry()` | Bidirectional |
| Rename | FreeList | `rename_to_freelist` + `fl_to_rename` | `freeList->getReg()` | Bidirectional |
| Rename | Scoreboard | `rename_to_scoreboard` + `scoreboard_to_rename` | `scoreboard->unsetReg()` / `scoreboard->setReg()` (squash recovery) / `scoreboard->getReg()` (source readiness query) | Bidirectional |
| Rename | ROB | `rename_to_rob` + `rob_to_rename` | `rob->numFreeEntries()` (hazard check) + `rob->insertInst()` (HW deviation: in gem5 Commit calls this, here Rename does) | Bidirectional |
| IEW | IQ | `iew_to_iq` + `iq_to_iew` | `instQueue->insert/insertNonSpec/insertBarrier/recordProducer/wakeDependents/scheduleReadyInsts()` | Bidirectional |
| IQ | IQ Internal Scoreboard | `wb_to_iq_sb` | IQ internal `regScoreboard` (shadow of main Scoreboard; internal to IQ block, not an external interface) | Internal |
| IQ | FUPool | `iq_to_fupool` + `fu_to_iq` | `fuPool->getUnit/freeUnitNextCycle()` | Bidirectional |
| IEW | LSQ | `iew_to_lsq` + `lsq_to_iew` | `lsq->insertLoad/Store/executeLoad/Store` | Bidirectional |
| LSQ | D-Cache | `lsq_to_dcache` + `dcache_to_lsq` | DcachePort access | Bidirectional |
| IEW | Scoreboard | `iew_to_scoreboard_wb` | `scoreboard->setReg()` (writeback path, with pinned-writes gating; distinct from Rename squash recovery path in Section 3.3.3) | Forward |
| Execute | RegFile | `exec_to_regfile` + `rf_to_exec` | `cpu->getReg/setReg()` | Bidirectional |
| WB (IEW) | ROB | `wb_to_rob` | Implicit via shared `DynInstPtr` in gem5; explicit interface required for HW (Section 3.3.22) | Forward |
| Fetch | BAC | `bac_resteer` | `bacResteer()` — Fetch-initiated redirect (decoupled mode); defined in BAC block spec Section 3.6, top-level spec Section 3.3.22a | Bidirectional |
| Rename | RenameMap | `rmap_ckpt` | Checkpoint save/restore for rename map (not in gem5 O3; mandatory for ROB > 64 entries per Section 5.1; Section 3.3.22b) | Bidirectional |
| IQ | Scoreboard | `iq_to_scoreboard` | IQ dispatch-time readiness query (Section 3.3.6) | Bidirectional |
| CPU Control | Scoreboard | `cpu_to_scoreboard_reset` | `sb_reset_valid` — Scoreboard reset for runtime reset or power-up initialization (Section 3.3.3) | Forward |
| Commit | ROB | `commit_to_rob` + `rob_to_commit` | `rob->readHeadInst/retireHead/squash()` | Bidirectional |
| Commit | RenameMap | `commit_to_rmap` + `rmap_to_commit` | `renameMap->setEntry()` (commit update) | Bidirectional |
| Commit | FreeList | `commit_to_freelist` | `freeList->addReg()` (in gem5, called by Rename's `removeFromHistory()`; in this spec, called directly by Commit — see Section 3.3.14) | Forward |
| IQ | MemDepUnit | `iq_to_mdu` + `mdu_to_iq` | `memDepUnit->insert/ready()` | Bidirectional |
| Fetch | ITLB | `itlb_req` + `itlb_resp` | `cpu->mmu->translateTiming()` (async callback) | Bidirectional |
| Fetch | I-Cache | `icache_req` + `icache_resp` | `sendTimingReq()` / `recvTimingResp()` via `RequestPort` | Bidirectional |
| LSQ | DTLB | `dtlb_req` + `dtlb_resp` | `LSQRequest` translation (async callback) | Bidirectional |
| D-Cache | LSQ | `snoop_inv` + `snoop_resp` | `checkSnoop()` snoop invalidation path | Bidirectional |
| D-Cache | LSQ | `dcache_load_ports_free` + `dcache_store_ports_free` | `cacheLoadPorts` / `cacheStorePorts` port availability | Forward |
| BAC | BPredUnit | `bpu_predict` + `bpu_update` + `bpu_squash` + `bpu_squash_history` | `bpu->predict()` (unified: BTB + cPred + RAS + iPred), `bpu->update()` (multi-cycle linked-list commit walk), `bpu->squash()` (corrective, carries `hist_idx`), `bpu->squashHistory()` (bulk FTQ-anchored, carries `oldest_anchor`). Eliminated vs. gem5: `BTBValid()` (merged into predict), `branchPlaceholder()` (replaced by predict), `insertPredictorHistory()` (allocated at predict time). | Bidirectional |
| IEW | BAC | Via `backward_control` | Redirect signals | Backward |
| Commit | Exception Handler | (out of scope) | `generateTrapEvent()` / `handleInterrupt()` — ISA-specific, see Section 3.3.23 | Forward |
| D-Cache | Coherence Controller | (out of scope) | L2/memory bus interface — coherence-protocol-specific, see Section 3.3.24 | Bidirectional |
| Commit | ThreadContext (CSR) | (out of scope) | `updateMiscRegs()` — ISA-specific, see Section 3.3.25 | Forward |

> **Note on `bc_serialize_after_active`:** This signal is listed in the Rename
> section of the backward control bus (Section 3.2.1) but is produced by Commit
> and consumed by IQ. Its placement in the backward bus table reflects routing
> through the shared bus, not its producer/consumer relationship. See Section 2.5
> for the full `SerializeAfter` mechanism and the rationale for this deviation.

---

*End of specification.*

---

## Appendix A: Superseded Interface Reference

### A.1 `rename_to_commit` (Superseded)

This interface is **not present** in this hardware-friendly design. See Section 3.1.6 for the authoritative rationale and Section 3.3.4 for the replacement (Rename→ROB direct insertion).

### A.2 Dead Code Omissions from Backward Control Bus

The following gem5 `TimeStruct` fields are **omitted** from this spec's backward
control bus (Section 3.2.1) because they are **dead code** in gem5 — declared but
never written to a meaningful value, or written but never consumed:

| Signal | gem5 Origin | Status |
|--------|-------------|--------|
| `bc_fetch_block[MaxThreads]` | `FetchComm.block` | Never written or read. This is the same signal as `FetchComm.block` in the nested `TimeStruct` communication struct ([comm.hh:117](file:///home/cp/gem5/src/cpu/o3/comm.hh#L117)). This signal is dead code — it is never asserted by any stage. Fetch is blocked by Decode's `bc_decode_block_to_fetch` signal (see Section 6.2). |
| `bc_decode_mispredict_inst_to_fetch[MaxThreads]` | `DecodeComm.mispredictInst` | Written at [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never read by any consumer (Fetch and BAC use `squashInst` instead) |
| `bc_decode_mispred_pc[MaxThreads]` | `DecodeComm.mispredPC` | Never written or read |
| `bc_decode_branch_addr[MaxThreads]` | `DecodeComm.branchAddr` | Never written or read |
| `bc_decode_control_mispredict[MaxThreads]` | `DecodeComm.controlMispredict` | Written at [decode.cc:318](file:///home/cp/gem5/src/cpu/o3/decode.cc#L318) but never read |
| `bc_decode_branch_count[MaxThreads]` | `DecodeComm.branchCount` | Never written or read |

Additionally, `IEWStruct.branchMispredict[MaxThreads]` and
`IEWStruct.mispredPC[MaxThreads]` are **dead code** — they are only ever cleared
to `false`/`0` during thread cleanup and never set to meaningful values. These
are already omitted from the `iew_to_commit` interface (Section 3.1.7).

---

## Appendix B: Review Issue Resolutions

This section documents the cross-cutting issues identified during the block spec
review process, whether each was validated, and what changes were made to this
spec to address them.

### B.1 DS Review Issues

#### CC-S1 (SIGNIFICANT): ROB Entry Format Not Defined
- **Status:** VALIDATED
- **Claim:** Multiple block specs reference ROB entry fields but no spec defines the ROB entry data structure.
- **Validation:** The top-level spec's Sections 3.4.15 and 3.4.16 described ROB entry fields from interface perspectives but did not provide a definitive entry format table with explicit field widths. The ROB block spec (Section 4.0) now provides this.
- **Change:** Added cross-reference in Section 2.8 (ROB block description) pointing to [ROB_Block_Spec.md](ROB_Block_Spec.md) Section 4.0 as the authoritative entry format definition. Updated Section 3.4.15 to clarify it is a "top-level interface view" rather than the authoritative definition, and added the cross-reference to the ROB block spec Section 4.0.

#### CC-S2 (SIGNIFICANT): DynInst Width Not Standardized
- **Status:** PARTIALLY VALIDATED
- **Claim:** The `DynInstWidth` parameter appears in multiple interface signal bundles but each bundle has a different set of DynInst sub-fields, and block specs occasionally use different field names or omit fields.
- **Validation:** The top-level spec already had per-interface sub-field breakdowns (Sections 3.4.1–3.4.17) and a HW Design Note recommending per-interface width type aliases. However, there was no single canonical field set that block specs must reference, allowing field name drift across specs.
- **Change:** Added Section 3.4.0 (Canonical DynInst Field Superset) defining the authoritative set of all DynInst fields with naming conventions. Block specs must now reference this canonical set and specify only which subset they carry. Added naming convention requiring per-interface prefixes to use canonical field name suffixes for cross-spec traceability.

#### CC-S3 (SIGNIFICANT): Redundant Size Signals
- **Status:** VALIDATED
- **Claim:** The `fd_size`, `dr_size`, `ri_size`, `ie_size` signals are derivable from popcount of their corresponding `*_valid[]` signals, wasting routing in hardware.
- **Validation:** All `*_size` signals in the forward pipeline interfaces are indeed derivable from their corresponding valid bit vectors. The same applies to `iq_issue_size` and `wb_rob_update_size` in the block interfaces.
- **Change:** Marked all six `*_size` signals as **Optional** with a note that hardware implementations should derive them from `popcount(*_valid[])`. The signals are retained in the spec for interface consistency with gem5's `size` fields but are not required in hardware implementations. Affected signals: `fd_size` (Section 3.1.3), `dr_size` (Section 3.1.4), `ri_size` (Section 3.1.5), `ie_size` (Section 3.1.8), `iq_issue_size` (Section 3.3.5), `wb_rob_update_size` (Section 3.3.22).

### B.2 GLM Review Issues

#### CC-S1 (SIGNIFICANT): ROB Entry Format Undefined
- **Status:** SAME AS DS CC-S1 — resolved above.

#### CC-S2 (SIGNIFICANT): Rename→ROB Direct Insertion Interface Undefined
- **Status:** NOT VALIDATED
- **Claim:** The `rob_insert_*` signals are described in the ROB spec but not listed in the top-level spec's interface signal bundle section.
- **Validation:** The Rename→ROB interface IS fully defined in the top-level spec Section 3.3.4 (Rename ↔ ROB Interface), including `rob_insert_req_valid`, `rob_insert_thread`, `rob_insert_inst`, `rob_insert_set_can_commit`, `rob_insert_set_executed`, `rob_free_entries_req`, and all response signals. The Summary of Interfaces (Section 7) also lists this interface. The issue may have arisen from the signals being in Section 3.3 (Block → Stage Internal Interfaces) rather than Section 3.1 (Forward Pipeline Interfaces), but this placement is correct — the Rename→ROB interface is an internal block interface, not a pipeline-stage-to-pipeline-stage forward path.
- **Change:** No change needed. The interface is already fully defined.

#### CC-S3 (SIGNIFICANT): Top-Level Spec Interface Definitions Incomplete
- **Status:** PARTIALLY VALIDATED
- **Claim:** Multiple interfaces defined in block specs are not present in the top-level spec's interface signal bundle section.
- **Validation of each claimed missing interface:**

| Interface | Claimed Missing | Actually Present | Action |
|-----------|----------------|------------------|--------|
| Commit→FreeList (`cmt_fl_free_req_*`) | Yes | Yes — Section 3.3.14 | None |
| Commit→RenameMap (`cmt_map_set_req_*`) | Yes | Yes — Section 3.3.13 | None |
| IQ→Scoreboard (`sb_iq_query_*`) | Yes | Yes — Section 3.3.6 (as `sb_query_valid`/`sb_query_phys_reg`) | None |
| IEW→Scoreboard (`wb_sb_set_req_*`) | Yes | Yes — Section 3.3.10 | None |
| Rename→ROB (`rob_insert_*`) | Yes | Yes — Section 3.3.4 | None |
| Checkpoint save/restore signals | Yes | **No** — only mentioned as "implementation-specific" in Section 3.3.14 note | **Added** |
| `bac_resteer` signal | Yes | **No** — only defined in BAC block spec Section 3.6 | **Added** |
| FUPool completion signals | Yes | Yes — Section 3.3.7 (`fu_complete_*`) | None |

- **Changes:**
  1. Added Section 3.3.22a (Fetch → BAC: `bac_resteer`) with full signal table, protocol description, and timing diagram. Cross-referenced BAC block spec Section 3.6.
  2. Added Section 3.3.22b (RenameMap Checkpoint Save/Restore Interface) with full signal tables for save and restore operations, design parameter `MaxCheckpoints`, and trigger conditions.
  3. Updated Summary of Interfaces (Section 7) to include three previously missing entries: Fetch→BAC (`bac_resteer`), Rename→RenameMap (`rmap_ckpt`), and IQ→Scoreboard (`iq_to_scoreboard`).
  4. Added `MaxCheckpoints` parameter to Design Parameter Summary (Section 5.7).

### B.3 Kimi Review Issues

#### Add SMT Summary Section
- **Status:** PARTIALLY VALIDATED
- **Claim:** Add SMT summary section to top-level spec consolidating all SMT policies.
- **Validation:** Section 6.3 already exists with SMT resource sharing policies, but the information is scattered across the section and not consolidated in a single reference table.
- **Change:** Added a "Consolidated SMT Policy Summary" table to Section 6.3 that consolidates all SMT-related policies across the pipeline (IQ, ROB, LQ, SQ, FU pool, commit arbitration, fetch arbitration, rename serialization, squash recovery, FreeList, Scoreboard, RenameMap) with their policy options, gem5 config keys, defaults, and notes.

#### Add Unified Signal Naming Consideration
- **Status:** ALREADY ADDRESSED
- **Claim:** Add unified signal naming consideration.
- **Validation:** The spec already has naming convention notes in Section 3.2 (backward bus `bc_` prefix, `bc_{consumer}_{signal}` pattern) and the new Section 3.4.0 (canonical DynInst field naming convention). No additional changes needed.
- **Change:** None needed. The naming convention is already documented and the canonical DynInst field superset (Section 3.4.0) reinforces it.

#### Add Parameter Cross-Reference Table
- **Status:** ALREADY ADDRESSED
- **Claim:** Add parameter cross-reference table.
- **Validation:** Section 5.7 (Design Parameter Summary) already provides a comprehensive parameter table with descriptions, typical values, and section references. The new `MaxCheckpoints` parameter was added as part of the GLM CC-S3 resolution.
- **Change:** None needed beyond the `MaxCheckpoints` addition already made.
