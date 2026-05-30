# Decode Block Specification — O3 CPU Pipeline

**Block:** Decode
**Status:** Draft
**Parent spec:** `HW_Friendly_O3_Architecture_Spec.md`
**gem5 reference files:**
- `src/cpu/o3/decode.hh` — class declaration, per-thread state, interface wires
- `src/cpu/o3/decode.cc` — tick logic, mispredict detection, skid buffer, block/unblock

---

## 1. Block Overview

Decode is a lightweight pipeline stage between Fetch and Rename. It performs
three primary functions:

1. **Instruction forwarding** — Receives up to `MaxWidth` decoded instructions
   per cycle from Fetch, performs minimal per-instruction checks, and forwards
   them to Rename.
2. **Early control mispredict detection** — Resolves direct PC-relative
   branches (unconditional and predicted-taken conditional) by computing the
   branch target from the instruction encoding and comparing it against the
   predicted target. On mismatch, squashes all younger instructions and
   redirects the frontend via the backward bus.
3. **Backpressure management** — Maintains a per-thread skid buffer that
   absorbs instructions when Rename stalls, and generates block/unblock signals
   to throttle Fetch.

Decode does **not** perform full ISA decode — instructions are already decoded
when the `StaticInst` is created inside Fetch. The `SerializeBefore`/
`SerializeAfter` flags are ISA-level properties on the `StaticInst` that pass
through unchanged; Rename detects them and handles all serialization logic
(see top-level spec Section 2.5).

---

## 2. Design Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `MaxWidth` | int | Maximum instructions per cycle (pipeline width). `decodeWidth <= MaxWidth`. |
| `MaxThreads` | int | Maximum number of simultaneous hardware threads (SMT). |
| `SkidBufferMax` | uint | Per-thread skid buffer capacity. Computed as `(fetchToDecodeDelay + 1) * decodeWidth`. Typical: `2 * decodeWidth` when `fetchToDecodeDelay = 1`. |
| `FetchToDecodeDelay` | Cycles | Pipeline latency from Fetch to Decode (TimeBuffer offset for `fromFetch` wire). |
| `RenameToDecodeDelay` | Cycles | Pipeline latency from Rename to Decode (TimeBuffer offset for `fromRename` wire). |
| `CommitToDecodeDelay` | Cycles | Pipeline latency from Commit to Decode (TimeBuffer offset for `fromCommit` wire). |
| `IewToDecodeDelay` | Cycles | Pipeline latency from IEW to Decode (TimeBuffer offset for `fromIEW` wire — unused by current logic but wire is allocated). |

---

## 3. Per-Thread State

Decode maintains independent state for each hardware thread `tid` in
`0 .. MaxThreads-1`.

| State Element | Type | Description |
|---------------|------|-------------|
| `decodeStatus[tid]` | ThreadStatus enum | Current decode state for this thread (see Section 6). |
| `stalls[tid].rename` | bool | Rename is backpressuring this thread. |
| `insts[tid]` | FIFO queue of `DynInstPtr` | Incoming instructions from Fetch this cycle, sorted by thread. |
| `skidBuffer[tid]` | FIFO queue of `DynInstPtr` | Overflow buffer holding instructions that could not be forwarded due to downstream stall. Drained during unblocking. |

**Drained condition:** A thread is fully drained when `insts[tid]` and
`skidBuffer[tid]` are both empty **and** `decodeStatus[tid]` is `Running`
or `Idle` (`isDrained()` at [decode.cc:233-242](file:///home/cp/gem5/src/cpu/o3/decode.cc#L233-L242)).

---

## 4. Interfaces

### 4.1 Forward Pipeline Input: `fetch_to_decode`

*(Replaces gem5 `TimeBuffer<FetchStruct>`. See top-level spec Section 3.1.3.)*

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth bits | Input | Per-instruction valid flags |
| `fd_insts[MaxWidth]` | MaxWidth × DynInstWidth | Input | Dynamic instruction data (seqNum, PC, staticInst, predicted target, etc.) |
| `fd_size` | log2(MaxWidth+1) | Input | Number of valid instructions in this bundle |

> **HW Deviation Note:** gem5's `FetchStruct` uses only a scalar `size` field;
> this spec adds per-instruction valid signals for hardware clarity.
> The fault signals `fd_fetch_fault` / `fd_fault_seqnum` described in the
> top-level spec (Section 3.1.3) are carried inside the instruction objects in
> gem5 and handled at Commit. Decode passes them through transparently.

### 4.2 Forward Pipeline Output: `decode_to_rename`

*(Replaces gem5 `TimeBuffer<DecodeStruct>`. See top-level spec Section 3.1.4.)*

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth bits | Output | Per-instruction valid flags |
| `dr_insts[MaxWidth]` | MaxWidth × DynInstWidth | Output | Dynamic instruction data — nearly identical to `fd_insts` field set (Section 3.4.2 of top-level spec) |
| `dr_size` | log2(MaxWidth+1) | Output | Number of valid instructions forwarded this cycle |

The `dr_insts` field set mirrors `fd_insts` (see top-level spec Section 3.4.1).
Decode does **not** add significant new DynInst fields. Two minor modifications
occur during forwarding:

| Modification | gem5 Reference | HW Note |
|-------------|----------------|---------|
| `inst->decodeTick = curTick() - inst->fetchTick` | [decode.cc:703](file:///home/cp/gem5/src/cpu/o3/decode.cc#L703) | Timing measurement; not relevant for hardware. Omit. |
| `inst->setCanIssue()` for zero-source instructions | [decode.cc:690](file:///home/cp/gem5/src/cpu/o3/decode.cc#L690) | Implicitly captured by Rename stage source-ready flags for zero-source instructions. No explicit action needed. |

### 4.3 Backward Bus — Consumed Signals

*(See top-level spec Section 3.2.1.)*

Decode reads the following signals from the backward control bus:

| Signal | Width | Source | gem5 Origin | Usage |
|--------|-------|--------|-------------|-------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Commit | `CommitComm.squash` (*D) | When asserted for `tid`, triggers a full squash of all in-flight instructions for that thread. |

Decode does **not** consume `robSquashing` (only Rename and IEW read it).

### 4.4 Backward Bus — Consumed Signals (from Rename)

| Signal | Width | Source | gem5 Origin | Usage |
|--------|-------|--------|-------------|-------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Rename | `TimeStruct.renameBlock` | When asserted, Decode stalls for `tid` — sets `stalls[tid].rename = true`. |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Rename | `TimeStruct.renameUnblock` | When asserted, clears the rename stall — sets `stalls[tid].rename = false`. |

> **Mutual exclusion:** `bc_rename_block` and `bc_rename_unblock` must not be
> simultaneously asserted for the same thread. A single encoded "rename state"
> signal is preferred for hardware.

### 4.5 Backward Bus — Produced Signals (to Fetch / BAC)

Decode writes the following signals onto the backward control bus for
consumption by Fetch and BAC:

| Signal | Width | Direction | Consumer | gem5 Origin | Description |
|--------|-------|-----------|----------|-------------|-------------|
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch, BAC | `DecodeComm.squash` | Decode-detected squash — redirects frontend. |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | DynInstWidth | Output | BAC, Fetch | `DecodeComm.squashInst` | Instruction that caused the squash. Used by BAC for `squashFromDecode()` and by Fetch for PC redirect. |
| `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Output | BAC | `DecodeComm.branchMispredict` | Decode-detected branch mispredict flag. BAC uses for branch predictor recovery at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347). |
| `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Output | BAC | `DecodeComm.branchTaken` | Branch actually taken flag. BAC uses for branch predictor update at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351). |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Output | BAC | `DecodeComm.doneSeqNum` | SeqNum of the decode-squashed instruction. BAC uses to squash BP state at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349). |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Output | BAC, Fetch | `DecodeComm.nextPC` | Corrected PC from mispredict. A single wire fanned to BAC (redirect) and Fetch (PC update). |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch | `TimeStruct.decodeBlock` | Backpressure: tells Fetch to stop sending instructions for `tid`. |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch | `TimeStruct.decodeUnblock` | Resume: tells Fetch to resume sending instructions for `tid`. |

> **Dead code note:** gem5's `DecodeComm.mispredictInst` is written at
> [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never
> read by any consumer. It is omitted from this spec.
> `DecodeComm.controlMispredict` is also written but only consumed through
> the `mispredictInst` null-check path; the squash instruction itself carries
> all necessary information.

---

## 5. Detailed Functionality

### 5.1 Instruction Sorting (`sortInsts`)

At the start of each cycle, Decode reads `fd_insts[0 .. fd_size-1]` from the
fetch_to_decode interface and sorts them into per-thread `insts[tid]` FIFOs
based on each instruction's `threadNumber` field ([decode.cc:484-490](file:///home/cp/gem5/src/cpu/o3/decode.cc#L484-L490)).

### 5.2 Stall Signal Processing (`readStallSignals`)

Decode reads backward bus signals from Rename each cycle:

```
if bc_rename_block[tid]:
    stalls[tid].rename = true
if bc_rename_unblock[tid]:
    assert(stalls[tid].rename == true)
    stalls[tid].rename = false
```

The only stall source is Rename. No other stage can stall Decode directly
([decode.cc:244-255](file:///home/cp/gem5/src/cpu/o3/decode.cc#L244-L255)).
The pseudocode above corresponds to `readStallSignals()`
at [decode.cc:492-503](file:///home/cp/gem5/src/cpu/o3/decode.cc#L492-L503).

### 5.3 Squash-from-Commit Processing

When `bc_decode_squash[tid]` is asserted (Commit signals a squash), Decode
enters `Squashing` state for that thread:

1. Clear backpressure if currently Blocked/Unblocking (to prevent Fetch
   deadlock). In FullSystem mode, assert `bc_decode_unblock_to_fetch[tid]`
   unconditionally. In SE (syscall emulation) mode, if a pending
   `bc_decode_block_to_fetch[tid]` is already set on the same cycle, clear
   it instead of asserting unblock (to avoid simultaneous block+unblock)
   ([decode.cc:373-386](file:///home/cp/gem5/src/cpu/o3/decode.cc#L373-L386)).
2. Set `decodeStatus[tid] = Squashing`.
3. Mark all instructions in the current fetch bundle belonging to `tid` as
   squashed (`setSquashed()`).
4. Drain both `insts[tid]` and `skidBuffer[tid]`.

> **Note:** Unlike the decode-initiated squash path (Section 5.5),
> `squash(tid)` does **not** call `cpu->removeInstsUntil()` — the Commit
> stage itself handles pipeline cleanup when it signals the squash.

This is the `squash(tid)` overload at [decode.cc:368-413](file:///home/cp/gem5/src/cpu/o3/decode.cc#L368-L413).

### 5.4 Early Mispredict Detection (`decodeInsts`)

The core decode logic per cycle, for each thread:

1. Select instruction source:
   - If `Unblocking`: read from `skidBuffer[tid]`.
   - Otherwise (`Running` / `Idle`): read from `insts[tid]`.

2. For each instruction, up to `decodeWidth` per cycle:

   a. **Skip squashed instructions** — count and discard.
      ([decode.cc:673-683](file:///home/cp/gem5/src/cpu/o3/decode.cc#L673-L683))

   b. **Zero-source optimization** — if `inst.numSrcRegs() == 0`, mark as
      ready to issue (`setCanIssue()`). This is a hint for the IQ; no
      functional change.
      ([decode.cc:689-691](file:///home/cp/gem5/src/cpu/o3/decode.cc#L689-L691))

   c. **Write to output** — enqueue into `toRename->insts[toRenameIndex]`.
      ([decode.cc:696-700](file:///home/cp/gem5/src/cpu/o3/decode.cc#L696-L700))

   d. **Control mispredict check** — if `inst.readPredTaken() && !inst.isControl()`:
      The instruction was predicted as a branch but is not a control
      instruction. This is a fatal condition in gem5 (`panic`). In hardware,
      squash with `control_miss = true`.
      ([decode.cc:707-717](file:///home/cp/gem5/src/cpu/o3/decode.cc#L707-L717))

   e. **Direct branch resolution** — if `inst.isDirectCtrl()` AND
      (`inst.isUncondCtrl()` OR `inst.readPredTaken()`):
      - Compute the actual target: `target = inst.branchTarget()`
      - Compare against predicted target: `inst.readPredTarg()`
      - If `target != predicted`: **mispredict detected**. Squash with
        `control_miss = false`, update predicted target, break.
      ([decode.cc:722-744](file:///home/cp/gem5/src/cpu/o3/decode.cc#L722-L744))

3. If instructions remain unconsumed (output bandwidth exhausted), call
   `block(tid)` to backpressure Fetch.
   ([decode.cc:749-751](file:///home/cp/gem5/src/cpu/o3/decode.cc#L749-L751))

### 5.5 Decode-Initiated Squash

When a mispredict is detected (step 2d or 2e above), `squash(inst, control_miss, tid)`
at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366) executes:

1. **Signal to frontend** via backward bus:
   - `bc_decode_squash_to_fetch[tid] = true`
   - `bc_decode_squash_inst_to_fetch[tid] = inst` (used by BAC for
     `squashFromDecode` and by Fetch for PC redirect)
   - `bc_decode_branch_mispredict_to_fetch[tid] = true`
   - `bc_decode_branch_taken_to_fetch[tid] = inst.readPredTaken() || inst.isUncondCtrl()`
   - `bc_decode_done_seqnum_to_fetch[tid] = inst.seqNum`
   - `bc_decode_next_pc[tid] = inst.branchTarget()`

2. **Clear backpressure** — if `Blocked` or `Unblocking`, assert
   `bc_decode_unblock_to_fetch[tid]` to prevent Fetch deadlock.

3. **Thread state** — set `decodeStatus[tid] = Squashing`.

4. **Squash younger instructions** — mark all instructions in the current
   fetch bundle with `seqNum > squash_seq_num` as squashed.

5. **Drain queues** — clear `insts[tid]` and `skidBuffer[tid]`.

6. **Pipeline cleanup** — call `cpu->removeInstsUntil(squash_seq_num, tid)`.

### 5.6 Skid Buffer Protocol

The skid buffer absorbs instruction overflow when Decode is stalled by
downstream stages.

| Event | Action |
|-------|--------|
| `block(tid)` called | All remaining instructions in `insts[tid]` are moved to `skidBuffer[tid]` via `skidInsert(tid)`. Assert `bc_decode_block_to_fetch[tid]` (unless already Blocked). |
| `Unblocking` state entered | Instructions are drained from `skidBuffer[tid]` instead of `insts[tid]`. New arrivals from Fetch land in `insts[tid]` via `sortInsts()` and are immediately moved to `skidBuffer[tid]` via `skidInsert(tid)` ([decode.cc:625-628](file:///home/cp/gem5/src/cpu/o3/decode.cc#L625-L628)). |
| Skid buffer fully drained | Assert `bc_decode_unblock_to_fetch[tid]`. Transition `Unblocking → Running`. |
| `Squashing` | Both `insts[tid]` and `skidBuffer[tid]` are unconditionally drained. |

**Capacity:** `SkidBufferMax = (fetchToDecodeDelay + 1) * decodeWidth`.
The assertion at [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436)
verifies this limit is not exceeded. A hardware implementation must size the
skid buffer to at least this capacity.

**Block/unblock mutual exclusion for the same thread:** When `block(tid)`
transitions from non-Blocked to Blocked, if a pending `decodeUnblock[tid]`
is already set on the backward bus, it is cleared instead of asserting
`decodeBlock[tid]` ([decode.cc:279-284](file:///home/cp/gem5/src/cpu/o3/decode.cc#L279-L284)).
This prevents simultaneous block+unblock on the same cycle.

### 5.7 Serialization Flag Pass-Through

Decode does **not** inspect or modify `SerializeBefore`/`SerializeAfter` flags.
These are ISA-level immutable properties on the `StaticInst`. The instruction
passes through Decode unchanged; Rename detects them via
`inst->isSerializeBefore()` and handles all serialization logic
(see top-level spec Section 2.5).

### 5.8 Overall Stage Status

| Global Status | Condition | gem5 Action |
|---------------|-----------|-------------|
| `Active` | Any thread is in `Unblocking` | `cpu->activateStage(CPU::DecodeIdx)` |
| `Inactive` | No thread is in `Unblocking` | `cpu->deactivateStage(CPU::DecodeIdx)` |

The global status tracks whether Decode has internal activity (skid buffer
drain in progress). When Inactive, the CPU may deschedule the stage.

---

## 6. State Machine: Per-Thread Decode States

Each thread maintains an independent state machine with the following states:

```
        ┌──────────────────────────────────────────────────┐
        │                                                  │
        ▼                                                  │
   ┌─────────┐  stall from     ┌─────────┐  skid drained  │
   │ Running  │───Rename──────►│ Blocked  │────────────────┤
   └─────────┘                 └─────────┘                │
        │ ▲                        │                       │
        │ │  squash from           │ stall cleared         │
        │ │  Commit                ▼                       │
        │ │                   ┌───────────┐                │
        │ │◄──────────────────│Unblocking │                │
        │ │   skid drained    └───────────┘                │
        │ │                    (drains skid)               │
        │ │                                                │
        │ │   squash from    ┌───────────┐                 │
        │ └────Commit────────│ Squashing │                 │
        │   (or decode       └───────────┘                 │
        │    mispredict)          │                        │
        │                         │ next cycle             │
        │                         ▼                        │
        │                    ┌─────────┐                   │
        └────────────────────│  Idle   │───────────────────┘
         (no instructions)   └─────────┘
                              (startup / no work)
```

| State | Encoding | Description | Per-Cycle Behavior |
|-------|----------|-------------|--------------------|
| **Running** | 0 | Normal operation. Consuming from `insts[tid]`. | Forward up to `decodeWidth` instructions to Rename. If downstream stall, enter `Blocked`. If squash from Commit, enter `Squashing`. If no instructions available, stay `Running` (idle count incremented). |
| **Idle** | 1 | No instructions to process. | Treated identically to `Running` in the decode logic. Transitions to `Running` upon receiving instructions. If squash from Commit, enters `Squashing`. |
| **StartSquash** | 2 | *Not used.* Reserved by gem5 stats (`"Not Used"` at [decode.cc:77](file:///home/cp/gem5/src/cpu/o3/decode.cc#L77)). | Omit in hardware. |
| **Squashing** | 3 | Thread is squashing. All queues drained. | No instruction processing. If `bc_decode_squash[tid]` is deasserted, transition to `Running`. |
| **Blocked** | 4 | Rename backpressure active. Instructions accumulating in skid buffer. | No instruction processing. If stall clears, transition to `Unblocking`. If squash from Commit, transition to `Squashing` and assert unblock. |
| **Unblocking** | 5 | Draining skid buffer. New Fetch arrivals go to skid buffer. | Consume from `skidBuffer[tid]` (up to `decodeWidth`). Buffer new Fetch arrivals into skid. When skid empty, assert `bc_decode_unblock_to_fetch[tid]`, transition to `Running`. |

### 6.1 State Transition Table

| Current State | Condition | Next State | Actions |
|---------------|-----------|------------|---------|
| Running/Idle | `bc_decode_squash[tid]` | Squashing | `squash(tid)` — drain queues, signal Fetch |
| Running/Idle | `stalls[tid].rename` | Blocked | `block(tid)` — move insts to skid, assert `bc_decode_block_to_fetch` |
| Running/Idle | No stall, has instructions | Running | `decodeInsts(tid)` — forward to Rename |
| Running/Idle | No stall, no instructions | Running | Idle, increment idle stat |
| Blocked | `bc_decode_squash[tid]` | Squashing | Assert `bc_decode_unblock_to_fetch`, drain queues |
| Blocked | `stalls[tid].rename` cleared | Unblocking | `decodeStatus = Unblocking`, attempt `unblock(tid)` |
| Blocked | `stalls[tid].rename` still set | Blocked | Stay blocked, no action |
| Unblocking | `bc_decode_squash[tid]` | Squashing | Assert `bc_decode_unblock_to_fetch`, drain queues |
| Unblocking | Skid buffer empty | Running | Assert `bc_decode_unblock_to_fetch[tid]` |
| Unblocking | Skid buffer not empty | Unblocking | Drain from skid, buffer new Fetch arrivals |
| Squashing | `bc_decode_squash[tid]` deasserted | Running | Resume normal operation |
| Squashing | `bc_decode_squash[tid]` still set | Squashing | Stay squashing |

### 6.2 `checkSignalsAndUpdate` Logic

This function (called once per thread per cycle, before `decode()`) determines
the thread's state transition:

```
readStallSignals(tid)                      // update stalls[tid].rename

if bc_decode_squash[tid]:
    squash(tid)
    return true                            // status changed

if checkStall(tid):
    return block(tid)                      // may change status

if decodeStatus[tid] == Blocked:
    decodeStatus[tid] = Unblocking
    unblock(tid)                           // attempt immediate unblock
    return true

if decodeStatus[tid] == Squashing:
    decodeStatus[tid] = Running
    return false                           // no squash signal → resume

return false                               // no change
```

([decode.cc:505-559](file:///home/cp/gem5/src/cpu/o3/decode.cc#L505-L559))

---

## 7. Per-Cycle Execution Order

The `tick()` function executes the following steps each cycle:

```
tick():
    1. wroteToTimeBuffer = false
    2. toRenameIndex = 0
    3. sortInsts()                          // partition fd_insts into per-thread insts[tid]
    4. for each active thread tid:
        a. checkSignalsAndUpdate(tid)       // read backward bus, update state
        b. decode(status_change, tid)       // run decode logic for this thread
    5. if status_change:
        updateStatus()                      // update global Active/Inactive
    6. if wroteToTimeBuffer:
        cpu->activityThisCycle()            // signal activity for power mgmt
```

([decode.cc:561-589](file:///home/cp/gem5/src/cpu/o3/decode.cc#L561-L589))

Within `decode(status_change, tid)`:

| Thread Status | Action |
|---------------|--------|
| Running / Idle | Call `decodeInsts(tid)` — forward up to `decodeWidth` instructions |
| Blocked | Increment blocked-cycle stat. No instruction processing. |
| Squashing | Increment squash-cycle stat. No instruction processing. |
| Unblocking | Call `decodeInsts(tid)` from skid buffer. Buffer new Fetch arrivals via `skidInsert(tid)`. Attempt `unblock(tid)`. |

([decode.cc:591-633](file:///home/cp/gem5/src/cpu/o3/decode.cc#L591-L633))

---

## 8. SMT Considerations

- Thread scheduling is determined by the `activeThreads` list, which is
  managed externally by the CPU.
- Each thread has independent state (`decodeStatus`, `stalls`, `insts`,
  `skidBuffer`). Threads do not interfere with each other except through
  shared bandwidth (`decodeWidth` is split across all threads in a single
  pass, not per-thread).
- The `decodeWidth` limit is **global** (not per-thread): the `toRenameIndex`
  counter is shared across all threads, so total instructions forwarded per
  cycle across all threads cannot exceed `decodeWidth`.

---

## 9. gem5 Deviations and Omissions

| Item | Status | Rationale |
|------|--------|-----------|
| `bdelayDoneSeqNum[MaxThreads]` | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS delay-slot infrastructure ([decode.hh:291](file:///home/cp/gem5/src/cpu/o3/decode.hh#L291)). |
| `squashInst[MaxThreads]` (member variable) | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS infrastructure ([decode.hh:294](file:///home/cp/gem5/src/cpu/o3/decode.hh#L294)). Not to be confused with `DecodeComm.squashInst` which IS used. |
| `squashAfterDelaySlot[MaxThreads]` | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS infrastructure ([decode.hh:300](file:///home/cp/gem5/src/cpu/o3/decode.hh#L300)). |
| `DecodeComm.mispredictInst` | **Omitted** | Written at [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never read by any consumer. Dead signal. |
| `DecodeComm.controlMispredict` | **Omitted** | Written but only relevant through the `mispredictInst` path which is dead code. The squash instruction itself carries all necessary information. |
| `DecodeComm.branchAddr`, `branchCount` | **Omitted** | Written but never consumed. Dead fields. |
| `DecodeComm.mispredPC` | **Omitted** | Written but never consumed. Dead field. |
| `inst->decodeTick` | **Omitted** | Timing measurement for gem5 stats. Not relevant for hardware. |
| `inst->setCanIssue()` for zero-source | **Implicit** | Handled by Rename's source-ready flags for zero-source instructions. No explicit action in Decode hardware. |
| `StartSquash` state | **Omitted** | Declared in gem5 enum but labeled "Not Used" in stats. Never assigned in `decode.cc`. |
| `iewToDecodeDelay` wire | **Allocated but unused** | `fromIEW` wire is set up in `setTimeBuffer()` but never read in the current logic. Hardware may omit. |
| FetchStruct fault fields | **Passthrough** | gem5 embeds faults in instruction objects. A hardware implementation may use sideband signals or embed in instruction data (see top-level spec Section 3.1.3 note). |
| Per-instruction valid signals | **HW deviation** | gem5 uses only `size` scalar. This spec adds `fd_valid[]` / `dr_valid[]` per-instruction valid bits for hardware interfaces. |

---

## 10. Statistics

| Stat | Type | Description |
|------|------|-------------|
| `status[ThreadStatusMax]` | Vector (Cycles) | Per-state cycle count |
| `branchResolved` | Scalar (Count) | Direct branches resolved at decode |
| `branchMispred` | Scalar (Count) | Branch target mispredictions detected |
| `controlMispred` | Scalar (Count) | Non-control instructions predicted as branches |
| `decodedInsts` | Scalar (Count) | Total instructions forwarded |
| `squashedInsts` | Scalar (Count) | Instructions squashed (skipped) at decode |

---

## 11. Hardware Implementation Checklist

- [ ] Implement per-thread skid buffer with capacity `SkidBufferMax`.
- [ ] Implement per-thread state machine with 5 active states
      (Running, Idle, Squashing, Blocked, Unblocking).
- [ ] Early mispredict detection for direct branches (unconditional and
      predicted-taken conditional) using target comparison.
- [ ] Squash-from-Commit handling via `bc_decode_squash[tid]`.
- [ ] Block/unblock signaling to Fetch via backward bus.
- [ ] Stall detection from Rename via `bc_rename_block[tid]` /
      `bc_rename_unblock[tid]`.
- [ ] Global `toRenameIndex` counter limits total throughput to `decodeWidth`.
- [ ] Mutual exclusion between block and unblock for same thread on same cycle.
- [ ] Omit all dead code listed in Section 9.
