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
when the `StaticInst` is created inside Fetch. Micro-op expansion also happens
in Fetch: each micro-op of a macro-op is emitted as a separate `DynInst` with
its own `seqNum`, and Decode treats micro-ops identically to regular
instructions (see Section 5.7). The `SerializeBefore`/
`SerializeAfter` flags are ISA-level properties on the `StaticInst` that pass
through unchanged; Rename detects them and handles all serialization logic
(see top-level spec Section 2.5).

---

## 2. Design Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `MaxWidth` | int | Maximum instructions per cycle (pipeline width). `decodeWidth <= MaxWidth`. |
| `MaxThreads` | int | Maximum number of simultaneous hardware threads (SMT). |
| `SkidBufferMax` | uint | Per-thread skid buffer capacity. Computed as `(fetchToDecodeDelay + 1) * decodeWidth`. Typical: `2 * decodeWidth` when `fetchToDecodeDelay = 1`. **Derivation:** When Decode asserts `bc_decode_block_to_fetch[tid]`, Fetch stops sending new instructions, but instructions already in the `fetch_to_decode` pipeline registers continue to arrive. The TimeBuffer has `fetchToDecodeDelay + 1` slots (indices `-fetchToDecodeDelay` through `0`), each carrying up to `decodeWidth` instructions. In the worst case, all slots contain valid instructions for the blocked thread, so the skid buffer must hold `(fetchToDecodeDelay + 1) * decodeWidth` entries. This matches the C++ assertion at [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436) and the constructor computation at [decode.cc:100](file:///home/cp/gem5/src/cpu/o3/decode.cc#L100). |
| `FetchToDecodeDelay` | Cycles | Pipeline latency from Fetch to Decode (TimeBuffer offset for `fromFetch` wire). |
| `RenameToDecodeDelay` | Cycles | Pipeline latency from Rename to Decode (TimeBuffer offset for `fromRename` wire). |
| `CommitToDecodeDelay` | Cycles | Pipeline latency from Commit to Decode (TimeBuffer offset for `fromCommit` wire). |
| `IewToDecodeDelay` | Cycles | Pipeline latency from IEW to Decode (TimeBuffer offset for `fromIEW` wire — unused by current logic but wire is allocated). |
| `decodeWidth` | int | Instructions forwarded per cycle by Decode. Must satisfy `decodeWidth <= MaxWidth`. Independent from Rename `renameWidth` and IEW `issueWidth`; determined by pipeline balancing. Typical: same as `MaxWidth`. |
| `DecodeToRenameDelay` | Cycles | Pipeline latency from Decode to Rename on the `decodeQueue` (forward path). Instructions written by Decode arrive at Rename after this delay. Typical: `1`. |
| `DecodeQueueDepth` | int | Depth of the Decode-to-Rename pipeline register (FIFO). Computed as `DecodeToRenameDelay + 1`. This is the number of pipeline register stages in the `decodeQueue` TimeBuffer — Decode writes to slot 0 and Rename reads from slot `-DecodeToRenameDelay`, so the buffer must hold `DecodeToRenameDelay + 1` entries. Under the combinational backpressure model (Section 8.2), this depth is sufficient. If a registered (1-cycle delayed) backward bus is used instead, the effective depth must be at least `DecodeToRenameDelay + 2` to absorb one additional cycle of Decode output (see Section 4.3). |
| `DecodeToFetchDelay` | Cycles | **Omit in hardware.** Pipeline latency from Decode to Fetch on the backward bus (gem5 TimeBuffer offset for the `toFetch` wire). Controls how quickly Decode's block/unblock and squash signals reach Fetch. In gem5, `toFetch = timeBuffer->getWire(0)` so this is effectively 0 for gem5's registered TimeBuffer. **In hardware with combinational backward bus (per Section 8.2), this parameter is not applicable** — backward bus signals reach Fetch combinationally in the same cycle. Retained in this table for gem5 cross-reference only. |

> **Bandwidth mismatch: `decodeWidth` vs. `renameWidth`.** These are
> independent parameters in gem5 (both default to 8 in
> `BaseO3CPU.py`). The back-pressure mechanism (`bc_rename_block` /
> `bc_rename_unblock`) naturally handles the mismatch:
>
> | Scenario | Effect | Mechanism |
> |----------|--------|-----------|
> | `decodeWidth > renameWidth` | Decode can produce more instructions per cycle than Rename can consume. Rename asserts `bc_rename_block[tid]` when its input buffer fills, stalling Decode. Decode absorbs excess instructions in its skid buffer and asserts `bc_decode_block_to_fetch[tid]` to throttle Fetch. | Back-pressure via `bc_rename_block` (Section 5.2) and skid buffer (Section 5.6) |
> | `decodeWidth < renameWidth` | Rename has spare input capacity. No stall occurs. Decode fully utilizes its bandwidth; Rename processes all Decode output with room to spare. | No special handling needed |
> | `decodeWidth == renameWidth` | Balanced pipeline. Stalls occur only when Rename encounters structural hazards (ROB/IQ/LQ/SQ full) or serialization. | Normal operation |
>
> A hardware implementation should typically set `decodeWidth == renameWidth`
> for a balanced pipeline. If `decodeWidth > renameWidth`, the skid buffer
> and `decodeQueue` must absorb the transient overflow. The steady-state
> throughput is limited by `min(decodeWidth, renameWidth)` when both stages
> are active.

---

## 3. Per-Thread State

Decode maintains independent state for each hardware thread `tid` in
`0 .. MaxThreads-1`.

| State Element | Type | Initial Value | Description |
|---------------|------|---------------|-------------|
| `decodeStatus[tid]` | ThreadStatus enum | `Idle` | Current decode state for this thread (see Section 6). |
| `stalls[tid].rename` | bool | `false` | Rename is backpressuring this thread. |
| `insts[tid]` | FIFO queue of `DynInstPtr` | empty | Incoming instructions from Fetch this cycle, sorted by thread. Must be sized for `MaxWidth` entries (not `decodeWidth`), since Fetch may deliver up to `MaxWidth` instructions for a single thread in one cycle. |
| `skidBuffer[tid]` | FIFO queue of `DynInstPtr` | empty | Overflow buffer holding instructions that could not be forwarded due to downstream stall. Drained during unblocking. |

**Drained condition:** A thread is fully drained when `insts[tid]` and
`skidBuffer[tid]` are both empty **and** `decodeStatus[tid]` is `Running`
or `Idle` (`isDrained()` at [decode.cc:233-242](file:///home/cp/gem5/src/cpu/o3/decode.cc#L233-L242)).

---

## 4. Interfaces

### 4.1 Forward Pipeline Input: `fetch_to_decode`

*(Replaces gem5 `TimeBuffer<FetchStruct>`. See top-level spec Section 3.1.3.)*

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth bits | Input | Registered (FetchToDecodeDelay) | Per-instruction valid flags |
| `fd_insts[MaxWidth]` | MaxWidth × DynInstWidth | Input | Registered (FetchToDecodeDelay) | Dynamic instruction data (seqNum, PC, staticInst, predicted target, size, etc.) |
| `fd_size` | log2(MaxWidth+1) bits | Input | Registered (FetchToDecodeDelay) | Number of valid instructions this cycle. **Derivable** from the set-bit count of `fd_valid[]` — included for consistency with the top-level spec (Section 3.1.3); a hardware implementation may omit and derive from `fd_valid[]`. |
| `fd_fetch_fault` | FaultWidth | Input | Registered (FetchToDecodeDelay) | **Optional** — sideband fault signal. Fault encountered during fetch. In gem5, faults are carried inside instruction objects; in hardware, this sideband signal carries the same information (see top-level spec Section 3.1.3 note on fault communication). A hardware implementation may use this sideband signal or embed the fault in the instruction data (`fd_inst_fault` in `fd_insts`) — both are equivalent (see Fetch Block Spec Section 3.2). **Note:** The equivalent gem5 `FetchStruct.fetchFault`/`fetchFaultSN` fields are dead code (never written or read in gem5). These sideband signals are a hardware-friendly addition for fault communication, not a direct mapping of the dead gem5 fields. |
| `fd_fault_seqnum` | SeqNumWidth | Input | Registered (FetchToDecodeDelay) | **Optional** — sideband fault signal. Sequence number of the faulting instruction. Valid only when `fd_fetch_fault` is asserted. |

> **HW Deviation Note:** gem5's `FetchStruct` uses only a scalar `size` field;
> this spec adds per-instruction valid signals for hardware clarity.
> `fd_size` is retained for interface consistency with the top-level spec
> but is redundant with the set-bit count of `fd_valid[]`.

### 4.2 Forward Pipeline Output: `decode_to_rename`

*(Replaces gem5 `TimeBuffer<DecodeStruct>`. See top-level spec Section 3.1.4.)*

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth bits | Output | Registered (DecodeToRenameDelay) | Per-instruction valid flags |
| `dr_insts[MaxWidth]` | MaxWidth × DynInstWidth | Output | Registered (DecodeToRenameDelay) | Dynamic instruction data — nearly identical to `fd_insts` field set (Section 3.4.2 of top-level spec) |
| `dr_size` | log2(MaxWidth+1) bits | Output | Registered (DecodeToRenameDelay) | Number of valid instructions this cycle. **Derivable** from the set-bit count of `dr_valid[]` — included for consistency with the top-level spec (Section 3.1.4); a hardware implementation may omit and derive from `dr_valid[]`. |

The `dr_insts` field set mirrors `fd_insts` (see top-level spec Section 3.4.1
for the complete DynInst field list carried on forward pipeline interfaces).
Specifically, every field present in `fd_insts` is forwarded unchanged on
`dr_insts` except: (1) `decodeTick` is omitted (software-only, see HW Note
below); (2) `setCanIssue()` is implicit (captured by Rename source-ready flags).
No new DynInst fields are added by Decode. Two modifications occur during
forwarding:

| Modification | gem5 Reference | HW Note |
|-------------|----------------|---------|
| `inst->decodeTick = curTick() - inst->fetchTick` | [decode.cc:703](file:///home/cp/gem5/src/cpu/o3/decode.cc#L703) | Software profiling field: records the cycle count elapsed from when the instruction was fetched (`fetchTick`) to when it reaches Decode. Used by gem5 for per-instruction timing statistics. Has no functional effect on pipeline behavior or instruction data. **Omit in hardware** — no equivalent signal needed on `decode_to_rename`. |
| `inst->setCanIssue()` for zero-source instructions | [decode.cc:690](file:///home/cp/gem5/src/cpu/o3/decode.cc#L690) | Implicitly captured by Rename stage source-ready flags for zero-source instructions. No explicit action needed. |

> **HW Note on `decodeTick`:** gem5 computes `decodeTick` as the wall-clock time delta between fetch and decode for each instruction. This is a software-only profiling mechanism with no hardware equivalent — a hardware implementation does not need to track per-instruction stage transit times. The `fetchTick` and `decodeTick` fields on the DynInst are gem5-specific and are not carried on the `decode_to_rename` interface.

> **HW Note on `setCanIssue()` for zero-source instructions:** gem5 calls
> `inst->setCanIssue()` for instructions with `numSrcRegs() == 0`
> at [decode.cc:690](file:///home/cp/gem5/src/cpu/o3/decode.cc#L690).
> This is implicitly captured by Rename stage source-ready flags for
> zero-source instructions. No explicit action needed in Decode hardware.

### 4.3 `decodeQueue` Buffering

gem5 uses a `TimeBuffer<DecodeStruct>` called `decodeQueue` to carry
instructions from Decode to Rename across pipeline stages. This is analogous
to Fetch's `fetchQueue` (see Fetch Block Spec Section 2.7). The buffer
introduces `DecodeToRenameDelay` cycles of latency between when Decode writes
and when Rename reads.

- **Write side:** Decode writes to `decodeQueue[0]` (current cycle slot)
  via the `toRename` wire. Each instruction is placed at
  `toRename->insts[toRenameIndex]` and `toRename->size` is incremented.
- **Read side:** Rename reads from `decodeQueue[-DecodeToRenameDelay]`
  after the specified latency.
- **Thread cleanup:** On `clearStates(tid)`, Decode iterates over all
  `decodeQueue` slots (past through future) and calls
  `removeCommThreadInsts(tid, slot)` to purge instructions belonging to the
  cleared thread, adjusting `size` accordingly
  ([decode.cc:123-127](file:///home/cp/gem5/src/cpu/o3/decode.cc#L123-L127)).
- **Hardware mapping:** Replace with a simple pipeline register or FIFO of
  depth `DecodeQueueDepth = DecodeToRenameDelay + 1` (see Section 2). The
  `removeCommThreadInsts` cleanup is only needed for thread teardown; normal
  operation writes only to slot 0.

- **SMT organization:** For hardware, a single shared FIFO of depth
  `DecodeQueueDepth` with per-entry thread-ID tags is sufficient; per-thread
  FIFOs are also valid. On squash, all entries with `tid == squashed_thread`
  and `seqNum > squash_seq_num` are invalidated. The C++ implementation uses
  a single shared `TimeBuffer<DecodeStruct>` with per-thread cleanup in
  `clearStates()`.

- **Write port strategy for shared FIFO:** With a shared FIFO, multiple
  threads may attempt to write in the same cycle. The C++ code uses a single
  global `toRenameIndex` counter at [decode.cc:696-700](file:///home/cp/gem5/src/cpu/o3/decode.cc#L696-L700)
  that serializes writes from all threads — each instruction is placed at
  `toRename->insts[toRenameIndex]` and the index is incremented. This maps
  directly to a single write port on the shared FIFO in hardware, with
  per-thread arbitration determining write order. The recommended approach is:
  (a) a single write port with round-robin thread arbitration (consistent
  with the SMT thread arbitration in Section 9), writing instructions
  sequentially within a cycle — arbitration is **per-instruction** (matching
  the C++ `toRenameIndex` behavior where each instruction increments the
  global index); or (b) multiple write ports (one per thread)
  if timing permits. **Recommendation: use option (a) — a single write port
  with round-robin per-instruction arbitration.** This is simpler, matches
  the C++ behavior, and avoids the area overhead of multi-ported register
  files.

**Decode-to-Rename skid buffer:** No separate skid buffer is required on the
Decode-to-Rename path under the combinational backpressure model (Section 8.2).
When Rename asserts `bc_rename_block[tid]`, Decode sees the stall in the same
cycle and stops writing to the `decodeQueue` output immediately — `block(tid)`
is called before `decodeInsts(tid)` executes, so no new instructions are
enqueued into `toRename` while stalled. Instructions already written to the
`decodeQueue` pipeline registers in prior cycles remain in place and are
consumed by Rename when it deasserts the stall. The `decodeQueue` pipeline
registers (depth `DecodeQueueDepth`) naturally absorb these in-flight
instructions.

If a hardware implementation uses a registered (1-cycle delayed) backward bus
instead of combinational backpressure, Decode will continue producing for one
additional cycle after Rename asserts the stall, because the stall signal is
not visible until the next cycle. In that case, the `decodeQueue` pipeline registers must absorb this overflow: the effective depth must be at least
`DecodeQueueDepth + 1`, or a 1-entry skid buffer must be added at the
Decode output to capture the extra cycle of production. The overflow is bounded
to at most `decodeWidth` instructions because Decode stops producing on the
cycle after the stall becomes visible.

### 4.4 Backward Bus — Consumed Signals

*(See top-level spec Section 3.2.1.)*

Decode reads the following signals from the backward control bus:

| Signal | Width | Source | gem5 Origin | Timing | Usage |
|--------|-------|--------|-------------|--------|-------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Commit | `CommitComm.squash` (*D) | Combinational (same-cycle) | When asserted for `tid`, triggers a full squash of all in-flight instructions for that thread. |

Decode does **not** consume `robSquashing` (only Rename and IEW read it). The gem5 comment at [comm.hh:208](file:///home/cp/gem5/src/cpu/o3/comm.hh#L208) annotates `robSquashing` with `*F, D, R, I` (Fetch, Decode, Rename, IEW), but this is incorrect — Fetch and Decode never read `robSquashing` in the current codebase. Only Rename ([rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366)) and IEW ([iew.cc:706](file:///home/cp/gem5/src/cpu/o3/iew.cc#L706), [iew.cc:741](file:///home/cp/gem5/src/cpu/o3/iew.cc#L741)) consume it.

> **Naming note:** `bc_decode_squash` uses consumer-based naming (named after
> the consumer Decode), consistent with the top-level spec Section 3.2.1
> where this signal appears as `bc_decode_squash[MaxThreads]`. The top-level
> spec's general convention is producer-based naming, but the squash signals
> from Commit to each stage are an exception — they use consumer-based naming
> to distinguish the per-stage fanout of the same `CommitComm.squash` source
> (cf. `bc_rename_squash`, `bc_iew_squash`). This naming is consistent across
> the top-level spec and all block specs.

### 4.5 Backward Bus — Consumed Signals (from Rename)

| Signal | Width | Source | gem5 Origin | Timing | Usage |
|--------|-------|--------|-------------|--------|-------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Rename | `TimeStruct.renameBlock` | Combinational (same-cycle) | When asserted, Decode stalls for `tid` — sets `stalls[tid].rename = true`. |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Rename | `TimeStruct.renameUnblock` | Combinational (same-cycle) | When asserted, clears the rename stall — sets `stalls[tid].rename = false`. |

> **Mutual exclusion:** `bc_rename_block` and `bc_rename_unblock` must not be
> simultaneously asserted for the same thread. A single encoded "rename state"
> signal is preferred for hardware. Recommended 2-bit encoding: `00` = no
> change, `01` = block (set `stalls[tid].rename = true`), `10` = unblock
> (clear `stalls[tid].rename = false`), `11` = reserved/illegal.

### 4.6 Backward Bus — Produced Signals (to Fetch / BAC)

Decode writes the following signals onto the backward control bus for
consumption by Fetch and BAC:

| Signal | Width | Direction | Consumer | gem5 Origin | Timing | Description |
|--------|-------|-----------|----------|-------------|--------|-------------|
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch, BAC | `DecodeComm.squash` | Combinational (same-cycle) | Decode-detected squash — redirects frontend. |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | SquashInfoWidth | Output | BAC, Fetch | `DecodeComm.squashInst` | Combinational (same-cycle) | Instruction that caused the squash. **Width note:** `SquashInfoWidth` carries only the fields needed for redirect: `seqNum` (SeqNumWidth), `pc` (AddrWidth), `tid` (ThreadIdWidth). This is narrower than the full `DynInstWidth` and follows the same convention as `bc_squash_inst` (top-level spec Section 3.2.1, which also uses `SquashInfoWidth` with the note "Only minimal identification fields are needed"). **Consumer note:** BAC does **not** read this signal directly — it uses `bc_decode_done_seqnum_to_fetch[tid]` (for BPU squash point) and `bc_decode_next_pc[tid]` (for redirect target) instead. Fetch may use this signal for instruction-identification purposes in `squashFromDecode()`, but the primary redirect mechanism is `bc_decode_next_pc[tid]`. **Discrepancy with top-level spec:** The top-level spec Section 3.2.1 currently assigns `DynInstWidth` to this signal, while this block spec uses `SquashInfoWidth`. The narrower width is correct for hardware — neither BAC nor Fetch needs the full instruction data for redirect. The top-level spec should be updated to use `SquashInfoWidth` for consistency with the `bc_squash_inst` convention already established in the same section. |
| `bc_decode_branch_mispredict_to_fetch[MaxThreads]` | MaxThreads | Output | BAC | `DecodeComm.branchMispredict` | Combinational (same-cycle) | Decode-detected branch mispredict flag. BAC uses for branch predictor recovery at [bac.cc:347](file:///home/cp/gem5/src/cpu/o3/bac.cc#L347). |
| `bc_decode_branch_taken_to_fetch[MaxThreads]` | MaxThreads | Output | BAC | `DecodeComm.branchTaken` | Combinational (same-cycle) | Branch actually taken flag. BAC uses for branch predictor update at [bac.cc:351](file:///home/cp/gem5/src/cpu/o3/bac.cc#L351). |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Output | BAC, Fetch | `DecodeComm.doneSeqNum` | Combinational (same-cycle) | SeqNum of the decode-squashed instruction. BAC uses to squash BP state at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349). Fetch reads this in `squashFromDecode()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959) to call `cpu->removeInstsUntil(doneSeqNum, tid)`, which squashes younger instructions in all downstream stages. |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Output | BAC, Fetch | `DecodeComm.nextPC` | Combinational (same-cycle) | Corrected PC from mispredict. A single wire fanned to BAC (redirect) and Fetch (PC update). **Width note:** `PCStateWidth = AddrWidth` for hardware implementations (gem5's polymorphic `PCStateBase` collapses to a fixed-width address). **Consumer note:** Decode does **not** consume its own `bc_decode_next_pc` output — it writes to `toFetch->decodeInfo[tid].nextPC` at [decode.cc:322](file:///home/cp/gem5/src/cpu/o3/decode.cc#L322) but never reads it back. The `setPredTarg()` update at [decode.cc:741](file:///home/cp/gem5/src/cpu/o3/decode.cc#L741) writes to the instruction object (SW-only bookkeeping), not to the backward bus. The top-level spec Section 3.2.1 lists "BAC, Fetch, and Decode itself" as consumers; the "Decode itself" entry is incorrect and should be removed. |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch | `TimeStruct.decodeBlock` | Combinational (same-cycle) | Backpressure: tells Fetch to stop sending instructions for `tid`. |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Output | Fetch | `TimeStruct.decodeUnblock` | Combinational (same-cycle) | Resume: tells Fetch to resume sending instructions for `tid`. |
| `dr_stall_cause[MaxThreads]` | 3 bits | Output | Debug / Perf | *(new)* | Registered (next-cycle) | Encoded reason Decode is stalled for `tid`. Values: `0` = not stalled, `1` = rename stall, `2` = squashing, `3` = blocked (rename stall persistent), `4` = unblocking (draining skid). Values `5`–`7` are reserved for future use. **Optional** — for debug and performance monitoring only; does not affect pipeline control. Connects to an external performance monitoring unit (PMU) or debug scan chain. May be omitted in production hardware. **Timing note:** "Registered (next-cycle)" means the signal is captured from the stall reason determined in phase 3 (`checkSignalsAndUpdate`) into a flop at the end of the cycle — the value driven in cycle N reflects the stall reason determined during cycle N, and is visible to consumers starting in cycle N+1. This is not on the critical path. **Top-level spec placement note:** The top-level spec (Section 3.2.1) places `dr_stall_cause` in the "Decode section (consumed by Decode)" table, but this signal is **produced** by Decode (not consumed). The description in the top-level spec correctly identifies it as "produced by Decode, not consumed for pipeline control," but the table placement may cause confusion about signal direction. |

> **Dead code note:** gem5's `DecodeComm.mispredictInst` is written at
> [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never
> read by any consumer. It is omitted from this spec. No other section of this
> spec references `DecodeComm.mispredictInst` as a live signal. Note that
> `CommitComm.mispredictInst` (a different field in a different struct) IS
> live — it is read by BAC and Commit — but that field is unrelated to Decode's
> output. `DecodeComm.controlMispredict` is also written but only consumed through
> the `mispredictInst` null-check path; the squash instruction itself carries
> all necessary information.

> **Naming convention note for `_to_fetch` suffix:** Several Decode-produced
> backward bus signals use the `_to_fetch` suffix following the backward-bus
> routing convention (all Decode-to-frontend signals travel on the same bus
> segment), but not all are consumed by Fetch. Specifically,
> `bc_decode_branch_mispredict_to_fetch` and `bc_decode_branch_taken_to_fetch`
> are consumed by **BAC only** (not Fetch). `bc_decode_done_seqnum_to_fetch`
> is consumed by **both BAC and Fetch** (BAC for BPU squash at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349);
> Fetch for `removeInstsUntil()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959)).
> The `_to_fetch` suffix reflects the bus routing, not the consumer.
> This naming is consistent with the top-level spec Section 3.2.1 convention.
> A hardware implementation may optionally rename these to consumer-based
> names (e.g., `bc_decode_branch_mispredict_to_bac`) for clarity.

---

## 5. Detailed Functionality

### 5.1 Instruction Sorting (`sortInsts`)

At the start of each cycle, Decode reads `fd_valid[]` / `fd_insts[]` from the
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

> **HW behavior for spurious unblock:** The C++ assertion at
> [decode.cc:500](file:///home/cp/gem5/src/cpu/o3/decode.cc#L500)
> (`assert(stalls[tid].rename)`) makes a spurious `bc_rename_unblock[tid]`
> (asserted when `stalls[tid].rename == false`) a fatal error in gem5. In
> hardware, this condition should be treated as a **no-op** — silently ignore
> the unblock signal when no stall is active. A spurious unblock is a design
> error that should never occur in correct hardware, but a robust
> implementation should not lock up or produce undefined behavior if it does.

### 5.3 Squash-from-Commit Processing

When `bc_decode_squash[tid]` is asserted (Commit signals a squash), Decode
enters `Squashing` state for that thread:

1. Clear backpressure if currently Blocked/Unblocking (to prevent Fetch
   deadlock). In FullSystem mode, assert `bc_decode_unblock_to_fetch[tid]`
   unconditionally. In SE (syscall emulation) mode, if a pending
   `bc_decode_block_to_fetch[tid]` is already set on the same cycle, clear
   it instead of asserting unblock (to avoid simultaneous block+unblock)
   ([decode.cc:373-386](file:///home/cp/gem5/src/cpu/o3/decode.cc#L373-L386)).

   > **HW recommendation:** A hardware implementation should always assert
   > `bc_decode_unblock_to_fetch[tid]` on squash-while-blocked (the
   > FullSystem behavior). The SE-mode path (clearing a pending block
   > instead of asserting unblock) is a gem5 artifact for syscall
   > emulation where both block and squash can occur in the same cycle
   > due to a syscall. In hardware, the mutual-exclusion logic in
   > `block(tid)` already handles the block+unblock race
   > ([decode.cc:279-284](file:///home/cp/gem5/src/cpu/o3/decode.cc#L279-L284)),
   > so always asserting unblock is safe and simpler. See also Section 5.6
   > for the full block/unblock mutual exclusion protocol.
2. Set `decodeStatus[tid] = Squashing`.
3. Mark all instructions in the current fetch bundle belonging to `tid` as
   squashed (`setSquashed()`).
4. Drain both `insts[tid]` and `skidBuffer[tid]`.

> **Note:** Unlike the decode-initiated squash path (Section 5.5),
> `squash(tid)` does **not** call `cpu->removeInstsUntil()` — the Commit
> stage itself handles pipeline cleanup when it signals the squash.

This is the `squash(tid)` overload at [decode.cc:368-413](file:///home/cp/gem5/src/cpu/o3/decode.cc#L368-L413).

> **Squash priority:** When both a commit-initiated squash (`bc_decode_squash[tid]`)
> and a decode-initiated mispredict are detected in the same cycle, the
> commit-initiated squash takes priority. This is enforced by the evaluation
> order in `checkSignalsAndUpdate()` at [decode.cc:505-559](file:///home/cp/gem5/src/cpu/o3/decode.cc#L505-L559):
> `bc_decode_squash[tid]` is checked first (line 520), and if asserted,
> `squash(tid)` is called and the function returns immediately, skipping
> the `decodeInsts()` call that could detect a mispredict. A
> decode-initiated mispredict can only be detected in cycles where no
> commit squash is active for the same thread.
>
> **Commit-squash vs. rename-block same-cycle interaction:** When both
> `bc_decode_squash[tid]` and `bc_rename_block[tid]` are asserted in the
> same cycle, the commit squash takes priority. `readStallSignals(tid)`
> still executes first and sets `stalls[tid].rename = true`, but the
> subsequent squash check causes `squash(tid)` to be called immediately,
> transitioning the thread to `Squashing` and returning before the stall
> check is reached. The stall flag `stalls[tid].rename` remains set but
> has no effect while `Squashing`. On the following cycle, if the squash
> is no longer active (`bc_decode_squash[tid]` deasserted), the thread
> does **not** pass through a `Running` window — `readStallSignals()`
> re-reads the stall state first, and if `stalls[tid].rename` is still
> true (because `bc_rename_unblock[tid]` has not been asserted),
> `checkStall(tid)` returns true and `block(tid)` is called, transitioning
> directly `Squashing → Blocked` within `checkSignalsAndUpdate()`. The
> `Squashing → Running` transition at [decode.cc:545-553](file:///home/cp/gem5/src/cpu/o3/decode.cc#L545-L553)
> is only reached if `checkStall(tid)` returns false (i.e., the rename
> stall has been cleared by `bc_rename_unblock[tid]`). Therefore,
> `decodeInsts(tid)` never executes while the thread has an active rename
> stall — the `checkSignalsAndUpdate()` function ensures the thread is
> either `Blocked` or the stall is genuinely cleared before `decodeInsts()`
> is called.

### 5.4 Early Mispredict Detection (`decodeInsts`)

> **Phase reference:** The cycle-accurate timing tables below reference
> "phase 2", "phase 3", "phase 4" corresponding to the per-cycle signal
> evaluation order defined in Section 8.1. Briefly: phase 1 = reset,
> phase 2 = input sort (`sortInsts`), phase 3 = signal check
> (`checkSignalsAndUpdate`), phase 4 = decode (`decodeInsts`), phase 5 =
> status update, phase 6 = activity check.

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

      > **HW behavior on control miss:** When a non-control instruction was
      > incorrectly predicted as taken, the frontend was redirected to a wrong
      > target. On detection, Decode must redirect the frontend to the
      > instruction's correct sequential next PC (fallthrough PC). The
      > `bc_decode_next_pc[tid]` signal on the backward bus should carry this
      > corrected PC. Since the instruction is not a branch, `branchTarget()`
      > is architecturally undefined; the hardware implementation must compute
      > the fallthrough as `inst.pc + inst.size` and drive it onto
      > `bc_decode_next_pc[tid]`.
      >
      > **`inst.size` availability:** `inst.size` is the instruction byte size
      > (e.g., 4 for RISC-V, 4 for ARM A64). It is not typically a separate
      > wire in a hardware implementation — it can be derived from the ISA
      > encoding carried in `fd_insts` (e.g., a fixed constant for fixed-width
      > ISAs, or a 1–2 bit field in the instruction decode for variable-width
      > ISAs like x86). In gem5, `inst->staticInst->size()` is available via
      > the `StaticInst` pointer. In hardware, for fixed-width ISAs, the size
      > is a compile-time constant; for variable-width ISAs, the pre-decode
      > stage in Fetch determines the size and it passes through as an implicit
      > property of the instruction encoding.
      >
      > **Cycle-accurate timing for control miss recovery:**
      >
      > | Cycle | Decode Action | Side Effect |
      > |-------|--------------|-------------|
      > | N (phase 4) | Detect `readPredTaken() && !isControl()` during `decodeInsts()` | — |
      > | N (phase 4) | Call `squash(inst, true, tid)`: drive backward bus signals (`bc_decode_squash_to_fetch[tid]`, `bc_decode_next_pc[tid] = inst.pc + inst.size`, `bc_decode_branch_mispredict_to_fetch[tid]`, `bc_decode_branch_taken_to_fetch[tid]`, `bc_decode_done_seqnum_to_fetch[tid]`) | Fetch and BAC see squash signals combinationally in same cycle |
      > | N (phase 4) | Clear backpressure if Blocked/Unblocking: assert `bc_decode_unblock_to_fetch[tid]` | Fetch unblocked |
      > | N (phase 4) | Set `decodeStatus[tid] = Squashing` | — |
      > | N (phase 4) | Mark instructions in `fromFetch` with `seqNum > inst.seqNum` as squashed | — |
      > | N (phase 4) | Drain `insts[tid]` and `skidBuffer[tid]` | Both queues empty |
      > | N+1 | `checkSignalsAndUpdate(tid)`: `decodeStatus[tid] == Squashing` and no `bc_decode_squash[tid]` from Commit → transition to `Running` | State = Running |
      > | N+1 | `decodeInsts(tid)`: process instructions from Fetch (if any available) | May forward new instructions to Rename |
      > | N+1 | Fetch resumes from corrected PC (`inst.pc + inst.size`) | New fetch begins |
      > | N+1+FetchToDecodeDelay | First instructions from corrected PC arrive at Decode | Normal decode resumes |
      >
      > Total control miss penalty: **1 cycle** of Squashing (cycle N+1 where no
      > useful decode occurs) plus **FetchToDecodeDelay** cycles of fetch bubble
      > before corrected-path instructions arrive. The mispredicted-path
      > instructions that were already written to the `decodeQueue` in prior
      > cycles are squashed by the backward bus `bc_decode_done_seqnum_to_fetch`
      > signal — Rename and downstream stages discard instructions with
      > `seqNum > inst.seqNum` for `tid`.
      >
      > **Note on validation:** The control-miss path is dead code in gem5
      > (`panic()` at [decode.cc:708](file:///home/cp/gem5/src/cpu/o3/decode.cc#L708)
      > terminates the simulator before the squash executes). The penalty
      > described above is a **hardware requirement** based on the same squash
      > mechanism used for direct branch mispredicts, not behavior validated
      > against gem5 simulation.

   e. **Direct branch resolution** — if `inst.isDirectCtrl()` AND
      (`inst.isUncondCtrl()` OR `inst.readPredTaken()`):
      - Compute the actual target via a **branch target adder**: a dedicated
        hardware adder that sums `inst.pc` with the instruction's encoded
        branch offset (sign-extended immediate field). In gem5, this is the
        virtual function call `inst.branchTarget()` which dispatches to
        ISA-specific `StaticInst::branchTarget()` implementations. In
        hardware, this maps to a dedicated adder with the PC and sign-extended
        immediate as inputs, producing `target` in the same cycle.
      - Compare against predicted target: `inst.readPredTarg()`
      - If `target != predicted`: **mispredict detected**. Squash with
        `control_miss = false`, update predicted target, break.
      ([decode.cc:722-744](file:///home/cp/gem5/src/cpu/o3/decode.cc#L722-L744))

      > **HW note on `setPredTarg()`:** After detecting a direct branch
      > mispredict, the C++ code updates the instruction's predicted target
      > via `inst->setPredTarg(*target)` at [decode.cc:741](file:///home/cp/gem5/src/cpu/o3/decode.cc#L741).
      > In hardware, this update is implicit — the correct target is carried
      > on `bc_decode_next_pc[tid]` and does not need to be written back to
      > the instruction object. The C++ `setPredTarg()` call is a
      > software-only bookkeeping operation with no hardware equivalent.

      > **Cycle-accurate timing for direct branch mispredict recovery:**
      >
      > | Cycle | Decode Action | Side Effect |
      > |-------|--------------|-------------|
      > | N (phase 2) | `sortInsts()`: partition incoming `fd_insts[]` into per-thread `insts[tid]` | Instructions from Fetch available in `insts[tid]` |
      > | N (phase 3) | `checkSignalsAndUpdate(tid)`: no commit squash, no rename stall → no state change | `decodeStatus[tid]` remains `Running` |
      > | N (phase 4) | `decodeInsts(tid)`: process instruction `inst` — detect `isDirectCtrl() && (isUncondCtrl() \|\| readPredTaken())`, compute `target` via branch target adder, compare `target != readPredTarg()` → **mispredict** | — |
      > | N (phase 4) | Call `squash(inst, false, tid)`: drive backward bus signals — `bc_decode_squash_to_fetch[tid]=1`, `bc_decode_squash_inst_to_fetch[tid]=inst`, `bc_decode_branch_mispredict_to_fetch[tid]=1`, `bc_decode_branch_taken_to_fetch[tid]=inst.readPredTaken() \|\| inst.isUncondCtrl()`, `bc_decode_done_seqnum_to_fetch[tid]=inst.seqNum`, `bc_decode_next_pc[tid]=target` | Fetch and BAC see all squash signals combinationally in same cycle |
      > | N (phase 4) | BAC receives `bc_decode_squash_to_fetch[tid]` and `bc_decode_branch_mispredict_to_fetch[tid]`: calls `squashBpuHistories(tid)`, then `squash(nextPC, tid)` to redirect BAC, then `bpu->squash(doneSeqNum, nextPC, branchTaken, tid, false)` to correct branch predictor state ([bac.cc:338-355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L338-L355)) | BPU state corrected immediately; BAC PC redirected to `target` |
      > | N (phase 4) | Fetch receives `bc_decode_squash_to_fetch[tid]` and `bc_decode_next_pc[tid]`: flushes fetch queue, resets PC to `target` | Fetch will begin fetching from corrected target next cycle |
      > | N (phase 4) | Clear backpressure if Blocked/Unblocking: assert `bc_decode_unblock_to_fetch[tid]` | Fetch unblocked (if was blocked) |
      > | N (phase 4) | Set `decodeStatus[tid] = Squashing` | — |
      > | N (phase 4) | Mark instructions in `fromFetch` with `seqNum > inst.seqNum` as squashed | Younger instructions in fetch bundle discarded |
      > | N (phase 4) | Drain `insts[tid]` and `skidBuffer[tid]` | Both queues empty |
      > | N (phase 4) | `cpu->removeInstsUntil(inst.seqNum, tid)`: squash younger instructions in all downstream pipeline stages | Rename, IEW, Commit discard younger instructions |
      > | N+1 | `checkSignalsAndUpdate(tid)`: `decodeStatus[tid] == Squashing` and no `bc_decode_squash[tid]` from Commit → transition to `Running` | State = Running |
      > | N+1 | `decodeInsts(tid)`: process instructions from Fetch (if any available) | May forward new instructions to Rename |
      > | N+1 | Fetch resumes from corrected target (`target`) | New fetch begins from correct branch target |
      > | N+1+FetchToDecodeDelay | First instructions from corrected target arrive at Decode | Normal decode resumes |
      >
      > Total direct branch mispredict penalty: **1 cycle** of Squashing
      > (cycle N+1 where no useful decode occurs) plus
      > **FetchToDecodeDelay** cycles of fetch bubble before
      > corrected-path instructions arrive. The mispredicted-path
      > instructions that were already written to the `decodeQueue` in
      > prior cycles are squashed by `cpu->removeInstsUntil()` in gem5;
      > in hardware, the backward bus `bc_decode_done_seqnum_to_fetch`
      > signal triggers Rename and downstream stages to discard
      > instructions with `seqNum > inst.seqNum` for `tid`.

> **BPU update on early mispredict:** When Decode detects a mispredict, the
> backward bus signals `bc_decode_branch_mispredict_to_fetch[tid]`,
> `bc_decode_branch_taken_to_fetch[tid]` are consumed by BAC's
> `squashFromDecode()` handler ([bac.cc:344-355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L344-L355)),
> which invokes `bpu->squash()` to correct the branch predictor state
> immediately. This means the BPU is updated at Decode time — it does not
> wait for IEW writeback. Early BPU correction improves prediction accuracy
> for subsequent fetches along the corrected path.
> `bc_decode_done_seqnum_to_fetch[tid]` is also consumed by
> Fetch in `squashFromDecode()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959) to call
> `cpu->removeInstsUntil()` for downstream squash.

> **Critical path note — branch target adder array:** For a wide decode
> implementation (e.g., `decodeWidth = 8`), up to 8 parallel branch target
> adders and comparators may be active in the same cycle. Each adder computes
> `PC + sign_extended_immediate` and the comparator checks the result against
> the predicted target. This forms a combinational path from the instruction
> register through the sign-extension logic, adder, comparator, and into the
> squash signal generation. For a 64-bit adder with 12-bit sign-extended
> immediate (e.g., RISC-V B-type) and a 64-bit comparator, each branch
> target slot is approximately 200–400 gates. At `decodeWidth = 8`, the
> adder+comparator array is 1,600–3,200 gates of combinational logic on the
> critical path. Gating with `isDirectCtrl` reduces the active adder count
> to 1–2 per cycle, effectively reducing the critical path to a single
> adder+comparator. For implementations targeting high clock frequencies,
> consider: (1) only checking branches that are actually direct-control
> instructions (gating the adder with `isDirectCtrl`), which typically reduces
> the active adder count to 1–2 per cycle; (2) pipelining the target
> computation into a second stage if the adder+comparator path exceeds timing
> budget, at the cost of one additional cycle of mispredict detection latency.
>
> **Pipelined adder impact on squash:** If the branch target adder is
> pipelined (1-cycle detection latency), one additional cycle of wrong-path
> instructions may have been written to the `decodeQueue` before the
> mispredict is detected. The `bc_decode_done_seqnum_to_fetch[tid]` signal
> must still correctly identify the mispredicted instruction boundary — all
> instructions with `seqNum > squash_seq_num` for `tid` in the `decodeQueue`
> and downstream stages are squashed. **Note:** With a pipelined adder, the
> mispredicted instruction itself may have already been written to the
> `decodeQueue` and forwarded to Rename before the mispredict is detected.
> In this case, the mispredicted instruction must be included in the squash
> (i.e., the squash boundary is the mispredicted instruction's own `seqNum`,
> and all instructions with `seqNum >= squash_seq_num` for `tid` in the
> `decodeQueue` and downstream are squashed). This differs from the
> combinational case where the mispredicted instruction is still in
> `insts[tid]` at detection time and is discarded by the `squash()` drain
> before reaching the `decodeQueue`. The total mispredict penalty increases
> by one cycle (2 cycles of Squashing instead of 1), plus the additional
> wrong-path instructions in the pipeline that must be discarded.
>
> **Summary: combinational vs. pipelined branch target adder:**
>
> | Aspect | Combinational (single-cycle) | Pipelined (1-cycle detection latency) |
> |--------|------------------------------|---------------------------------------|
> | Mispredict detection | Same cycle as instruction processing | 1 cycle after instruction processing |
> | Mispredicted instruction location | Still in `insts[tid]` — discarded by `squash()` drain | May have been written to `decodeQueue` and forwarded to Rename |
> | Squash boundary | `seqNum > squash_seq_num` (mispredicted instruction survives) | `seqNum >= squash_seq_num` (mispredicted instruction must be included in squash) |
> | Total mispredict penalty | 1 cycle Squashing + FetchToDecodeDelay fetch bubble | 2 cycles Squashing + FetchToDecodeDelay fetch bubble + additional wrong-path instructions |
> | Critical path concern | Adder+comparator array on critical path for `decodeWidth >= 6` | Adder+comparator off critical path; fits higher frequency targets |
> | Gate count (active) | 1,600–3,200 gates at `decodeWidth = 8` (reduced to 200–400 with `isDirectCtrl` gating) | Same, but spread across 2 pipeline stages |
> | Recommendation | Preferred for `decodeWidth <= 4`; acceptable for `decodeWidth <= 6` with `isDirectCtrl` gating | Consider for `decodeWidth >= 8` at high frequency (>2 GHz) |
>
> **Branch target adder input widths by ISA:** The adder width equals
> `AddrWidth` (the virtual address width). The sign-extended immediate width
> varies by ISA and instruction encoding:
>
> | ISA | AddrWidth | Conditional branch immediate | Unconditional branch immediate | Adder effective width |
> |-----|-----------|------------------------------|-------------------------------|----------------------|
> | RISC-V (RV64) | 64 bits | 12 bits (B-type) | 20 bits (J-type for JAL), 12 bits (C.J) | 64-bit adder |
> | RISC-V (RV32) | 32 bits | 12 bits (B-type) | 20 bits (J-type for JAL) | 32-bit adder |
> | ARM A64 | 64 bits | 19 bits (B.cond), 14 bits (TBZ/TBNZ) | 26 bits (B), 14 bits (B.cond unconditional) | 64-bit adder |
> | ARM A32 | 32 bits | 24 bits (B.cond) | 24 bits (B) | 32-bit adder |
> | x86-64 | 64 bits | 8/32 bits (relative) | 8/32 bits (relative) | 64-bit adder |
>
> For fixed-width ISAs (RISC-V, ARM), the immediate field position and width
> are known at decode time from the instruction encoding, so the sign-extension
> logic is a simple bit-select + replicate. For variable-width ISAs (x86), the
> pre-decode stage in Fetch must extract and align the immediate before it
> reaches Decode; the adder input is then a fixed-width sign-extended value
> carried as part of the instruction metadata on `fd_insts`.

3. If instructions remain unconsumed (output bandwidth exhausted), call
   `block(tid)` to backpressure Fetch.
   ([decode.cc:749-751](file:///home/cp/gem5/src/cpu/o3/decode.cc#L749-L751))

> **Mispredict `break` behavior:** When a mispredict is detected (step 2d or
> 2e), `decodeInsts()` breaks out of the instruction processing loop
> immediately (`break` at [decode.cc:716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L716)
> and [decode.cc:742](file:///home/cp/gem5/src/cpu/o3/decode.cc#L742)). The
> `squash()` function drains both `insts[tid]` and `skidBuffer[tid]`, so the
> source queue (`insts_to_decode`) is empty by the time the loop-exit check
> at [decode.cc:749](file:///home/cp/gem5/src/cpu/o3/decode.cc#L749) is
> evaluated. Therefore, `block(tid)` is **not** called after a
> decode-initiated squash — the remaining instructions in the current bundle
> are discarded by the drain, not buffered. A hardware implementation must
> ensure the same behavior: on mispredict, stop processing the current bundle,
> drain all per-thread queues, and do not assert backpressure (the squash
> already redirects the frontend).
>
> **Single mispredict per cycle per thread:** Because the `break` statement
> exits the instruction processing loop after the first mispredict, only one
> mispredict is detected per thread per cycle. If two direct branches in the
> same fetch bundle are both mispredicted, only the first (lowest `seqNum`)
> triggers a squash — the second is discarded along with all other younger
> instructions when `squash()` drains the queues. This is correct behavior:
> the first mispredict renders all younger instructions invalid, so detecting
> a second mispredict in the same cycle would be redundant.

### 5.5 Decode-Initiated Squash

When a mispredict is detected (step 2d or 2e above), `squash(inst, control_miss, tid)`
at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366) executes:

> **`control_miss` parameter semantics:** The `control_miss` parameter in
> `squash(inst, control_miss, tid)` distinguishes two mispredict scenarios:
> - `control_miss = true` — the instruction was predicted as a branch but is
>   not actually a control instruction (the control-miss case from step 2d).
>   The frontend is redirected to the fallthrough PC (`inst.pc + inst.size`).
> - `control_miss = false` — the instruction is a direct branch whose target
>   was mispredicted (the direct branch mispredict case from step 2e). The
>   frontend is redirected to the computed branch target.

1. **Signal to frontend** via backward bus:
   - `bc_decode_squash_to_fetch[tid] = true`
   - `bc_decode_squash_inst_to_fetch[tid] = inst` (carries squash-causing
     instruction metadata; BAC does **not** read this directly — it uses
     `bc_decode_done_seqnum_to_fetch[tid]` and `bc_decode_next_pc[tid]`
     instead. Fetch may use this signal for instruction-identification
     purposes, but the primary redirect mechanism is `bc_decode_next_pc[tid]`)
   - `bc_decode_branch_mispredict_to_fetch[tid] = true`
   - `bc_decode_branch_taken_to_fetch[tid] = inst.readPredTaken() || inst.isUncondCtrl()`
   - `bc_decode_done_seqnum_to_fetch[tid] = inst.seqNum`
   - `bc_decode_next_pc[tid] = inst.branchTarget()` (for `control_miss = false`);
     for `control_miss = true`, see Section 5.4 step 2d HW behavior note.

2. **Clear backpressure** — if `Blocked` or `Unblocking`, assert
   `bc_decode_unblock_to_fetch[tid]` to prevent Fetch deadlock.

3. **Thread state** — set `decodeStatus[tid] = Squashing`.

4. **Squash younger instructions** — mark all instructions in the current
   fetch bundle with `seqNum > squash_seq_num` as squashed.

5. **Drain queues** — clear `insts[tid]` and `skidBuffer[tid]`.

6. **Pipeline cleanup** — in gem5, this is done via `cpu->removeInstsUntil(squash_seq_num, tid)`
   which iterates over all pipeline stages and squashes younger instructions.
   In hardware, this maps to driving the squash signals onto the backward bus
   (steps 1–5 above): the backward bus `bc_decode_squash_to_fetch[tid]` and
   `bc_decode_done_seqnum_to_fetch[tid]` signals propagate to all stages,
   triggering each stage to squash instructions with `seqNum > squash_seq_num`
   for `tid`. Specifically:
   - **Fetch** flushes its fetch queue and resets PC from `bc_decode_next_pc`. Fetch also reads `bc_decode_done_seqnum_to_fetch[tid]` in `squashFromDecode()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959) to call `cpu->removeInstsUntil()` for downstream squash.
   - **BAC** squashes the branch predictor via `squashFromDecode()`.
   - **Rename** squashes in-flight instructions and rolls back the rename map.
   - **IEW** squashes instructions in the IQ and LSQ.
   - **Commit** drops squashed entries from the ROB.
   No explicit "removeInstsUntil" bus transaction is needed — the squash
   signals already carry the necessary information. The `squash_seq_num`
   provides the boundary: instructions with `seqNum <= squash_seq_num` survive;
   those with `seqNum > squash_seq_num` are squashed.

   In hardware, `cpu->removeInstsUntil()` is replaced by broadcasting
   `bc_decode_squash_to_fetch[tid]` and `bc_decode_done_seqnum_to_fetch[tid]`
   to all downstream stages; each stage independently discards instructions
   with `seqNum > squash_seq_num` for `tid`.

> **Squash timing relative to skid buffer:** A decode-initiated squash drains
> both `insts[tid]` and `skidBuffer[tid]` unconditionally in the same cycle
> the mispredict is detected. Any instructions that were in the skid buffer
> from a prior stall are discarded. New Fetch arrivals that were sorted into
> `insts[tid]` by `sortInsts()` earlier in the same cycle are also discarded
> (they are in `insts[tid]` at the time of the squash). Instructions still
> in flight on the `fetch_to_decode` wire (not yet sorted) are marked
> squashed via the `fromFetch` loop at [decode.cc:347-352](file:///home/cp/gem5/src/cpu/o3/decode.cc#L347-L352).
> After the squash, the skid buffer is guaranteed empty, so the thread
> resumes in `Running` state the following cycle with no residual buffered
> instructions.

### 5.6 Skid Buffer Protocol

The skid buffer absorbs instruction overflow when Decode is stalled by
downstream stages.

| Event | Action |
|-------|--------|
| `block(tid)` called | All remaining instructions in `insts[tid]` are moved to `skidBuffer[tid]` via `skidInsert(tid)`. Assert `bc_decode_block_to_fetch[tid]` (unless already Blocked). |
| `Unblocking` state entered | Instructions are drained from `skidBuffer[tid]` instead of `insts[tid]`. New arrivals from Fetch land in `insts[tid]` via `sortInsts()` and are immediately moved to `skidBuffer[tid]` via `skidInsert(tid)` ([decode.cc:625-628](file:///home/cp/gem5/src/cpu/o3/decode.cc#L625-L628)). Note: `skidInsert(tid)` is only called when `fetchInstsValid()` returns true (i.e., when there are valid instructions from Fetch this cycle, checked at [decode.cc:625](file:///home/cp/gem5/src/cpu/o3/decode.cc#L625)). |
| Skid buffer fully drained | Assert `bc_decode_unblock_to_fetch[tid]`. Transition `Unblocking → Running`. |
| `Squashing` | Both `insts[tid]` and `skidBuffer[tid]` are unconditionally drained. |

**Skid buffer while Blocked:** When a thread is already in `Blocked` state
and the rename stall persists, `checkSignalsAndUpdate()` still calls
`block(tid)` each cycle because `checkStall(tid)` returns true.
`block(tid)` calls `skidInsert(tid)`, which moves any new Fetch arrivals
from `insts[tid]` (populated by `sortInsts()` at cycle start) into
`skidBuffer[tid]`. This ensures no instructions are lost while Blocked —
every cycle, new arrivals are absorbed into the skid buffer
([decode.cc:264-290](file:///home/cp/gem5/src/cpu/o3/decode.cc#L264-L290)).

**Per-phase timing for skid buffer fill while Blocked:**

| Phase | Action | Data Flow |
|-------|--------|-----------|
| 1. Reset | — | — |
| 2. Input sort | `sortInsts()`: partition `fd_insts[]` into `insts[tid]` | `fd_insts[]` → `insts[tid]` |
| 3. Signal check | `checkSignalsAndUpdate(tid)`: `checkStall(tid)` returns true → `block(tid)` called → `skidInsert(tid)` moves `insts[tid]` into `skidBuffer[tid]` | `insts[tid]` → `skidBuffer[tid]` |
| 4. Decode | `decode(status_change, tid)`: `decodeStatus[tid] == Blocked` → no instruction processing | — |
| 5–6 | Status update, activity check | — |

This per-phase flow ensures that instructions arriving from Fetch in phase 2
are captured into the skid buffer in phase 3, before the decode logic
inspects the thread state in phase 4. No instructions are lost.

**Capacity:** `SkidBufferMax = (fetchToDecodeDelay + 1) * decodeWidth`.
The assertion at [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436)
verifies this limit is not exceeded. A hardware implementation must size the
skid buffer to at least this capacity.

**Overflow detection:** In the C++ code, a skid buffer overflow triggers a
fatal assertion at [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436).
In hardware, an overflow indicates a design error (the skid buffer should
always be sized to accommodate the worst case). A hardware implementation
should include an overflow detection signal (e.g., `skid_overflow[tid]`)
that asserts when `skidBuffer[tid].size() > SkidBufferMax`, connected to
an error interrupt or debug scan chain. This signal should never assert in
correct operation; if it does, it indicates a misconfiguration or a bug in
the back-pressure protocol.

**Implementation guidance:** For typical `SkidBufferMax` values (8–16 entries),
a register-based circular buffer is recommended. Each entry is `DynInstWidth`
bits, with a head pointer, tail pointer, and occupancy counter
(`log2(SkidBufferMax + 1)` bits). A single write port (from `skidInsert`) and
single read port (to Rename during Unblocking) are sufficient because
`skidInsert` and skid buffer read occur in different pipeline phases.

**Block/unblock mutual exclusion for the same thread:** When `block(tid)`
transitions from non-Blocked to Blocked, if a pending `decodeUnblock[tid]`
is already set on the backward bus, it is cleared instead of asserting
`decodeBlock[tid]` ([decode.cc:279-284](file:///home/cp/gem5/src/cpu/o3/decode.cc#L279-L284)).
This prevents simultaneous block+unblock on the same cycle.

**Recovery from permanent block:** If Rename never asserts
`bc_rename_unblock[tid]`, Decode remains permanently in `Blocked` state
for that thread. The C++ code has no timeout mechanism. The recovery path
is through the **squash-from-Commit** signal: when `bc_decode_squash[tid]`
is asserted, `squash(tid)` at [decode.cc:373-386](file:///home/cp/gem5/src/cpu/o3/decode.cc#L373-L386)
explicitly handles the Blocked/Unblocking case by asserting
`bc_decode_unblock_to_fetch[tid]` (FullSystem) or clearing
`bc_decode_block_to_fetch[tid]` (SE mode), then transitioning to
`Squashing`. On the following cycle, `checkSignalsAndUpdate()` transitions
to `Running`. This means any pipeline event that triggers a Commit squash
(e.g., IEW-detected mispredict, memory violation, trap) will recover Decode
from a stuck Blocked state. In normal operation, such events are expected
to occur within a bounded number of cycles. A hardware implementation may
additionally implement a watchdog timer that asserts a local unblock if
Decode remains Blocked beyond a threshold (e.g., `SkidBufferMax` cycles),
but this is a hardware safety net not present in the C++ model.

### 5.7 Micro-Op Expansion Pass-Through

In gem5, **micro-op expansion happens in Fetch, not Decode.** When Fetch
encounters a macro-op (`staticInst->isMacroop()`), it iterates through
the macro-op's micro-ops via `curMacroop->fetchMicroop(microPC())`
([fetch.cc:1271](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1271)),
creating a separate `DynInstPtr` for each micro-op with its own `seqNum`.
By the time instructions reach Decode, each micro-op is an independent
instruction indistinguishable from a non-micro-op instruction — Decode
has no special handling for micro-ops.

The `fd_inst_is_macroop` flag (derived from `staticInst->isMacroop()`)
passes through Decode unchanged on the `decode_to_rename` interface.
Additional per-micro-op flags (`isFirstMicroop`, `isLastMicroop`) are
also ISA-level properties on the `StaticInst` that pass through unchanged.

The number of micro-ops per macro-op (`numMicroops` in the ISA-specific
`PredMacroOp` class at
[pred_inst.hh:346](file:///home/cp/gem5/src/arch/arm/insts/pred_inst.hh#L346))
is ISA-dependent and varies per instruction. For example, ARM NEON
load/store macro-ops can expand to 5+ micro-ops, while simple
load/store-pair instructions expand to 2–3. There is no fixed
`MaxUopsPerMacroOp` parameter in gem5 — the expansion is unbounded in
the general case.

> **HW design consideration:** A hardware implementation must define a
> `MaxUopsPerMacroOp` parameter for resource sizing (skid buffer depth,
> rename bandwidth, ROB sizing). This is an ISA-specific design parameter,
> not a Decode-stage parameter. Typical values: 2–4 for RISC-V, 4–8 for
> ARM, 6–12 for x86. The Fetch stage is responsible for emitting all
> micro-ops of a macro-op before moving to the next macro-op; Decode
> simply forwards them. If a macro-op expands to more micro-ops than
> `decodeWidth` in a single cycle, the excess micro-ops remain in
> Fetch's output buffer and are forwarded in subsequent cycles — Decode
> handles this through its normal back-pressure mechanism (skid buffer
> and `bc_decode_block_to_fetch`).

> **Impact on skid buffer sizing:** The skid buffer capacity
> `SkidBufferMax = (fetchToDecodeDelay + 1) * decodeWidth` already
> accounts for the worst case where all pipeline slots are full, regardless
> of how the instructions were generated. However, for ISAs where
> `MaxUopsPerMacroOp > decodeWidth`, a single macro-op's micro-ops can
> span multiple cycles, potentially filling the skid buffer faster than
> expected if multiple macro-ops are in flight simultaneously. The existing
> `SkidBufferMax` formula remains correct because it is derived from the
> pipeline depth, not the micro-op expansion factor. Implementers should
> verify that the `decodeWidth` parameter is sufficient to drain micro-ops
> at the rate they are produced, especially for ISAs with large
> `MaxUopsPerMacroOp` values.

### 5.8 Serialization Flag Pass-Through

Decode does **not** inspect or modify `SerializeBefore`/`SerializeAfter`
flags. These are ISA-level immutable properties on the `StaticInst`. The
instruction passes through Decode unchanged; Rename detects them via
`inst->isSerializeBefore()` and handles all serialization logic
(see top-level spec Section 2.5 for the full pipeline flush mechanism,
including the `SerializeStall` state in Rename and the
`bc_serialize_after_active` signal from Commit to IQ).

> **Note on serialization pipeline impact:** Although Decode is
> transparent to serialization flags, a `SerializeBefore` instruction
> causes Rename to enter `SerializeStall` and assert `bc_rename_block`,
> which stalls Decode via the normal back-pressure path (Section 5.2).
> Decode does not need to know *why* Rename is stalling — it simply
> reacts to `bc_rename_block`/`bc_rename_unblock` as with any other
> rename stall. Similarly, a `SerializeAfter` instruction passes through
> Decode and Rename without stalling; the pipeline flush is handled
> downstream via the `bc_serialize_after_active` signal (see top-level
> spec Section 2.5).

### 5.9 Overall Stage Status

| Global Status | Condition | gem5 Action |
|---------------|-----------|-------------|
| `Active` | Any thread is in `Unblocking` | `cpu->activateStage(CPU::DecodeIdx)` |
| `Inactive` | No thread is in `Unblocking` | `cpu->deactivateStage(CPU::DecodeIdx)` |

The global status tracks whether Decode has internal activity (skid buffer
drain in progress). When Inactive, the CPU may deschedule the stage.

> **Clock gating guidance:** The global `_status` signal (Active/Inactive)
> maps directly to a clock enable for the Decode stage. When `_status` is
> `Inactive` (no thread is Unblocking), the CPU may clock-gate the entire
> Decode stage to save power. The `wroteToTimeBuffer` flag provides a
> finer-grained activity signal: even when the stage is Active, individual
> sub-blocks (branch target adder array, `decodeQueue` write port) may be
> conditionally clock-gated based on whether they are used in the current
> cycle. Specifically: (1) the branch target adder array should be gated
> with `isDirectCtrl` (only 1–2 adders active per cycle in typical
> workloads); (2) the `decodeQueue` write port is idle when
> `toRenameIndex == 0`; (3) the `sortInsts()` demux is idle when
> `fd_valid[]` is all zeros. These conditional clock gates are
> combinational enables that do not affect the pipeline protocol.

### 5.10 Thread Teardown: `clearStates` Hardware Equivalent

gem5's `clearStates(tid)` is called during thread teardown (e.g., context
switch, thread exit) to purge all state belonging to thread `tid` from
Decode's pipeline structures
([decode.cc:117-137](file:///home/cp/gem5/src/cpu/o3/decode.cc#L117-L137)).
In hardware, the equivalent operations are:

1. **Reset per-thread state:**
   - `decodeStatus[tid] = Idle`
   - `stalls[tid].rename = false`

2. **Flush Decode-to-Rename pipeline registers for `tid`:**
   Iterate over all pipeline register stages in the `decodeQueue` FIFO.
   For each stage, invalidate any entry belonging to `tid` (clear the
   corresponding `dr_valid` bit and decrement the stage's valid count).
   This prevents stale instructions from reaching Rename after the thread
   is torn down. In gem5, this is `removeCommThreadInsts(tid, decode_struct)`
   at [decode.cc:123-127](file:///home/cp/gem5/src/cpu/o3/decode.cc#L123-L127).

3. **Clear backward bus pipeline registers for `tid`:**
   Iterate over all pipeline register stages in the backward bus FIFO.
   For each stage, clear the following signals for `tid`:
   - `bc_decode_squash_to_fetch[tid] = false`
   - `bc_decode_squash_inst_to_fetch[tid] = 0`
   - `bc_decode_branch_mispredict_to_fetch[tid] = false`
   - `bc_decode_branch_taken_to_fetch[tid] = false`
   - `bc_decode_done_seqnum_to_fetch[tid] = 0`
   - `bc_decode_next_pc[tid] = 0`
   - `bc_decode_block_to_fetch[tid] = false`
   - `bc_decode_unblock_to_fetch[tid] = false`
   This prevents stale block/unblock or squash signals from reaching
   Fetch after the thread is torn down. In gem5, this is the
   `timeBuffer` loop at [decode.cc:130-136](file:///home/cp/gem5/src/cpu/o3/decode.cc#L130-L136)
   which zeroes `decodeInfo[tid]`, `decodeBlock[tid]`, and
   `decodeUnblock[tid]` across all TimeBuffer slots.

4. **Drain internal queues:**
   - Clear `insts[tid]` (discard any instructions sorted but not yet processed)
   - Clear `skidBuffer[tid]` (discard any buffered instructions)

**Timing:** `clearStates` is not on the critical path — it is invoked
infrequently during thread teardown and may take multiple cycles to
complete the pipeline register flush. A hardware implementation may
perform the flush over multiple cycles by iterating through pipeline
register stages sequentially, or in a single cycle by clearing all
stages in parallel. For `DecodeToRenameDelay ≤ 3` (≤4 slots ×
`decodeWidth` entries), a single-cycle parallel flush is practical.
For deeper pipelines, the flush should be pipelined over
`DecodeToRenameDelay + 1` cycles, with one slot cleared per cycle.
The per-thread state reset (steps 1 and 4) completes in one cycle.

**Thread migration (`takeOverFrom` equivalent):** The C++ code calls
`resetStage()` via `takeOverFrom()` at [decode.hh:133](file:///home/cp/gem5/src/cpu/o3/decode.hh#L133)
during thread migration. In hardware, the migration sequence is:
(1) call `clearStates(migrating_tid)` for the migrating thread,
(2) reset `decodeStatus[migrating_tid] = Idle`, (3) accept the incoming
thread's state via the same `clearStates` mechanism. This uses the same
multi-cycle flush protocol as teardown.

**Drain completion (`drainSanityCheck`/`isDrained` equivalent):** The
C++ code at [decode.cc:225-231](file:///home/cp/gem5/src/cpu/o3/decode.cc#L225-L231)
asserts both `insts[tid]` and `skidBuffer[tid]` are empty during drain.
In hardware, a `bc_decode_drained[MaxThreads]` output signal should
assert when both `insts[tid]` and `skidBuffer[tid]` are empty and
`decodeStatus[tid]` is `Running` or `Idle`. This signal is consumed
by the CPU's drain logic.

### 5.11 Hardware Resource Estimates

The following ballpark estimates assume `MaxWidth = 8`, `MaxThreads = 4`,
`decodeWidth = 8`, `SkidBufferMax = 16` (for `FetchToDecodeDelay = 1`),
and `DynInstWidth ≈ 250–400 bits`. These are order-of-magnitude figures
for initial hardware planning; actual values depend on the ISA, synthesis
tool, and target frequency.

**Storage resources:**

| Resource | Entries | Width (bits) | Total (bits) | Notes |
|----------|---------|-------------|-------------|-------|
| `decodeStatus[MaxThreads]` | 4 | 3 | 12 | 3-bit encoding (5 active states) |
| `stalls[tid].rename[MaxThreads]` | 4 | 1 | 4 | Per-thread rename stall flag |
| `insts[tid]` (per-thread) | ≤ `MaxWidth` | DynInstWidth | ~1,000–1,600 | Transient per-cycle; drained each cycle. Sized for `MaxWidth` (not `decodeWidth`) because Fetch may deliver up to `MaxWidth` instructions for a single thread in one cycle. |
| `skidBuffer[tid]` | `SkidBufferMax` = 16 | DynInstWidth | ~4,000–6,400 | Per-thread circular buffer |
| `decodeQueue` (`DecodeQueueDepth` × `MaxWidth`) | 16 | DynInstWidth | ~4,000–6,400 | Forward pipeline register array |
| Backward bus pipeline registers | `MaxThreads` × 8–10 signals | 1–64 each | ~200–300 | Block/unblock/squash/branch signals |
| `dr_stall_cause[MaxThreads]` | 4 | 3 | 12 | Optional debug signal |
| **Total Decode-internal storage** | — | — | **~9,200–14,700** | ≈ 1.1–1.8 KB; dominated by skid buffer and `decodeQueue` |

**Combinational logic resources:**

| Logic Block | Estimated Gate Count | Notes |
|-------------|----------------------|-------|
| `sortInsts()` per-thread demux | ~960 | `MaxWidth` × `MaxThreads` tid comparison + per-thread enable. **Note:** This estimate covers the comparison and enable logic only. The data routing cost (moving `DynInstWidth` bits from the input bus to the correct per-thread queue) is a wiring/mux cost not captured in gate counts — for `MaxWidth = 8` and `DynInstWidth ≈ 250–400 bits`, this is up to 8 × 400 = 3,200 bits of mux routing per thread, which is a significant interconnect but not a combinational logic bottleneck. |
| `checkSignalsAndUpdate()` priority chain | 50–100 | 4-priority if/else-if chain |
| `block()` / `unblock()` mutual exclusion | 20–40 | Block-vs-unblock race resolution |
| `skidInsert` per-thread routing | ~200 | Source queue → skid buffer routing |
| `decodeInsts()` zero-source check | ~160 | Per-instruction `numSrcRegs == 0` detect |
| Direct branch adder array | 1,600–3,200 | PC + sign-extended immediate → adder + comparator (see Section 5.4 step 2e) |
| Control-miss check | ~240 | `readPredTaken` AND NOT `isControl` |
| `squash()` backward bus driver | 100–200 | Multiplexed signal bundle to `toFetch` |
| `bc_rename_block`/`unblock` consumer | 10–20 | 2-bit decode + set/clear flip-flop |
| `isDrained()` / drain check | ~120 | Per-thread queue empty + status check |
| **Total Decode-internal combinational** | **~3,500–5,200** | Excludes BPU/BAC/Commit squash signal generation |

> **Note:** The branch target adder array is the dominant combinational block.
> Gating with `isDirectCtrl` reduces the active adder count to 1–2 per cycle
> in typical workloads, effectively reducing the critical path to a single
> adder+comparator (~200–400 gates). See Section 5.4 step 2e for detailed
> critical path analysis and pipelining options.

---

## 6. State Machine: Per-Thread Decode States

> **Authoritative reference:** The state transition table (Section 6.1) is the
> authoritative reference for all state transitions. The ASCII diagram below
> and the pseudocode in Section 6.2 are supplementary — the diagram provides
> a visual overview and the pseudocode provides the exact evaluation order,
> but in case of any inconsistency, the transition table takes precedence.

Each thread maintains an independent state machine with the following states:

```
        ┌──────────────────────────────────────────────────┐
        │                                                  │
        ▼                                                  │
   ┌─────────┐  stall from     ┌─────────┐  skid drained  │
   │ Running  │───Rename──────►│ Blocked  │────────────────┤
   └─────────┘                 └─────────┘                │
        │ ▲                        │ ▲                    │
        │ │  squash from           │ │ stall cleared      │
        │ │  Commit                ▼ │                    │
        │ │                   ┌───────────┐               │
        │ │◄──────────────────│Unblocking │               │
        │ │   skid drained    └───────────┘               │
        │ │                    (drains skid)              │
        │ │                                               │
        │ │   squash from    ┌───────────┐                │
        │ └────Commit────────│ Squashing │                │
        │   (or decode       └───────────┘                │
        │    mispredict)          │                       │
        │                         │ next cycle            │
        │                         ▼                       │
        │                    ┌─────────┐                  │
        └────────────────────│ Running │──────────────────┘
                             └─────────┘
                              (resume normal)

        Note: Squashing may also transition directly to Blocked
        if a rename stall persists (see transition table below).
```

| State | Encoding | Description | Per-Cycle Behavior |
|-------|----------|-------------|--------------------|
| **Running** | 0 | Normal operation. Consuming from `insts[tid]`. | Forward up to `decodeWidth` instructions to Rename. If downstream stall, enter `Blocked`. If squash from Commit, enter `Squashing`. If no instructions available, stay `Running` (idle count incremented). |
| **Idle** | 1 | No instructions to process. | **Functionally identical to `Running`** — both states call `decodeInsts(tid)` and follow the same code path ([decode.cc:609-614](file:///home/cp/gem5/src/cpu/o3/decode.cc#L609-L614)). The distinction exists only for statistics tracking. However, the C++ code increments `stats.status[Idle]` whenever `insts_available == 0` at [decode.cc:647](file:///home/cp/gem5/src/cpu/o3/decode.cc#L647), regardless of whether `decodeStatus[tid]` is `Running` or `Idle`. This means a `Running` thread with no available instructions also increments the `Idle` stat counter, not the `Running` counter. This is a C++ stats quirk with no functional impact; a hardware implementation may track per-state cycle counts differently. Transitions to `Running` upon receiving instructions. If squash from Commit, enters `Squashing`. |
| **StartSquash** | 2 | *Not used.* Reserved by gem5 stats (`"Not Used"` at [decode.cc:77](file:///home/cp/gem5/src/cpu/o3/decode.cc#L77)). | Omit in hardware. |
| **Squashing** | 3 | Thread is squashing. All queues drained. | No instruction processing. If `bc_decode_squash[tid]` is deasserted, transition to `Running`. |
| **Blocked** | 4 | Rename backpressure active. Instructions accumulating in skid buffer. | No instruction forwarding. New Fetch arrivals moved to skid buffer via `skidInsert(tid)` each cycle (see Section 5.6). If stall clears, transition to `Unblocking`. If squash from Commit, transition to `Squashing` and assert unblock. |
| **Unblocking** | 5 | Draining skid buffer. New Fetch arrivals go to skid buffer. | Consume from `skidBuffer[tid]` (up to `decodeWidth`). Buffer new Fetch arrivals into skid. When skid empty, assert `bc_decode_unblock_to_fetch[tid]`, transition to `Running`. |

### 6.1 State Transition Table

| Current State | Condition | Next State | Actions |
|---------------|-----------|------------|---------|
| Running/Idle | `bc_decode_squash[tid]` | Squashing | `squash(tid)` — drain queues, signal Fetch. If Blocked/Unblocking, assert `bc_decode_unblock_to_fetch[tid]` or clear `bc_decode_block_to_fetch[tid]` first. |
| Running/Idle | `stalls[tid].rename` (set by `bc_rename_block[tid]`) | Blocked | `block(tid)` — move insts to skid, assert `bc_decode_block_to_fetch[tid]` (unless `bc_decode_unblock_to_fetch[tid]` already pending, in which case clear unblock instead). |
| Running/Idle | No stall, has instructions | Running | `decodeInsts(tid)` — forward to Rename |
| Running/Idle | No stall, no instructions | Running | No work this cycle — increment idle-cycle stat; thread remains `Running` but has nothing to process. (Note: "Idle" in the per-cycle behavior table above refers to the `Idle` state, not the per-cycle idle condition described here.) |
| Blocked | `bc_decode_squash[tid]` | Squashing | Assert `bc_decode_unblock_to_fetch[tid]` (FullSystem) or clear `bc_decode_block_to_fetch[tid]` (SE mode if block pending same cycle), drain queues |
| Blocked | `!stalls[tid].rename` (cleared by `bc_rename_unblock[tid]`) AND `checkStall(tid)` returns false | Unblocking | `decodeStatus = Unblocking`, attempt `unblock(tid)` — if skid buffer empty, immediately assert `bc_decode_unblock_to_fetch[tid]` and transition to `Running` |
| Blocked | `stalls[tid].rename` still set (no `bc_rename_unblock[tid]`) | Blocked | Stay blocked; `skidInsert(tid)` moves new arrivals to skid buffer |
| Unblocking | `bc_decode_squash[tid]` | Squashing | Assert `bc_decode_unblock_to_fetch[tid]`, drain queues |
| Unblocking | Skid buffer empty | Running | Assert `bc_decode_unblock_to_fetch[tid]` |
| Unblocking | Skid buffer not empty | Unblocking | Drain from skid (up to `decodeWidth`), buffer new Fetch arrivals via `skidInsert(tid)`, attempt `unblock(tid)` |
| Squashing | `bc_decode_squash[tid]` deasserted, `!stalls[tid].rename` | Running | Resume normal operation |
| Squashing | `bc_decode_squash[tid]` deasserted, `stalls[tid].rename` still set | Blocked | Direct transition — `checkStall(tid)` returns true before `Squashing→Running` check is reached, so `block(tid)` transitions directly to `Blocked` without a `Running` window. `decodeInsts()` never executes with an active rename stall. |
| Squashing | `bc_decode_squash[tid]` still set | Squashing | Stay squashing |

> **Transition priority:** Within `checkSignalsAndUpdate()`, conditions are
> evaluated in strict order: (1) commit squash, (2) rename stall, (3) was
> Blocked → Unblocking, (4) was Squashing → Running. A commit squash always
> takes priority over a stall condition or a pending unblock.

### 6.2 `checkSignalsAndUpdate` Logic

This function (called once per thread per cycle, before `decode()`) determines
the thread's state transition:

```
readStallSignals(tid)                      // update stalls[tid].rename

if bc_decode_squash[tid]:
    squash(tid)
    return true                            // status changed

if checkStall(tid):
    return block(tid)                      // may change status; calls skidInsert

if decodeStatus[tid] == Blocked:
    decodeStatus[tid] = Unblocking
    unblock(tid)                           // attempt immediate unblock
    return true

if decodeStatus[tid] == Squashing:
    decodeStatus[tid] = Running
    return false                           // no squash signal → resume;
                                           // returns false because updateStatus()
                                           // only tracks Unblocking threads

return false                               // no change
```

([decode.cc:505-559](file:///home/cp/gem5/src/cpu/o3/decode.cc#L505-L559))

> **Return value semantics:** `checkSignalsAndUpdate()` returns `true` when
> the thread's status changes in a way that may affect the global stage
> status (i.e., transitions to `Blocked`, `Unblocking`, or `Squashing`).
> The `Squashing → Running` transition returns `false` because the global
> status only tracks `Unblocking` threads (via `updateStatus()` at
> [decode.cc:450-481](file:///home/cp/gem5/src/cpu/o3/decode.cc#L450-L481));
> resuming from a squash does not change whether any thread is `Unblocking`,
> so `updateStatus()` does not need to be triggered.

> **Stats quirk note:** The pseudocode above focuses on state transitions
> and does not show per-state cycle counting. In the C++ implementation,
> `stats.status[Idle]` is incremented whenever `insts_available == 0` at
> [decode.cc:647](file:///home/cp/gem5/src/cpu/o3/decode.cc#L647),
> regardless of whether `decodeStatus[tid]` is `Running` or `Idle`. This
> means a `Running` thread with no available instructions increments the
> `Idle` stat counter, not the `Running` counter. A hardware implementation
> that requires accurate per-state cycle counting should track the actual
> `decodeStatus[tid]` value rather than relying on instruction availability.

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

> **`status_change` accumulation:** The `status_change` variable is a
> per-cycle accumulator, not a per-thread flag. It is initialized to
> `false` at the start of each cycle and accumulated across all threads
> using `||` (`status_change = checkSignalsAndUpdate(tid) || status_change`
> at [decode.cc:575](file:///home/cp/gem5/src/cpu/o3/decode.cc#L575)).
> If any thread's `checkSignalsAndUpdate()` returns `true`, the global
> `updateStatus()` is called at the end of the cycle.

([decode.cc:561-589](file:///home/cp/gem5/src/cpu/o3/decode.cc#L561-L589))

The `wroteToTimeBuffer` flag tracks whether Decode produced any output this
cycle. It is set to `false` at the start of each cycle and set to `true` when:
- `block(tid)` asserts `bc_decode_block_to_fetch` (writes backward bus)
- `unblock(tid)` asserts `bc_decode_unblock_to_fetch` (writes backward bus)
- `decodeInsts(tid)` writes instructions to `toRename` (forward output)

If `wroteToTimeBuffer` is true at the end of the cycle, the CPU is notified
via `activityThisCycle()` for power management scheduling.

> **`wroteToTimeBuffer` in the squash path:** The decode-initiated
> `squash(inst, control_miss, tid)` function at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366)
> writes to `toFetch->decodeInfo[tid]` (backward bus) but does **not** set
> `wroteToTimeBuffer = true`. A hardware implementation **should** set
> `wroteToTimeBuffer` on squash to prevent CPU descheduling during squash
> recovery. See Section 12 (checklist) for the full rationale and
> recommendation.

Within `decode(status_change, tid)`:

| Thread Status | Action |
|---------------|--------|
| Running / Idle | Call `decodeInsts(tid)` — forward up to `decodeWidth` instructions |
| Blocked | Increment blocked-cycle stat. No instruction forwarding. New Fetch arrivals moved to skid buffer via `skidInsert(tid)` (called from `block(tid)` in `checkSignalsAndUpdate`). |
| Squashing | Increment squash-cycle stat. No instruction processing. |
| Unblocking | Call `decodeInsts(tid)` from skid buffer. Buffer new Fetch arrivals via `skidInsert(tid)`. Attempt `unblock(tid)`. |

> **Ordering note:** `checkSignalsAndUpdate(tid)` runs before `decode(status_change, tid)` for each thread. This means that when a stall is detected, `block(tid)` (which calls `skidInsert(tid)`) executes before `decode()` inspects the thread state. By the time `decode()` sees `Blocked`, the skid buffer has already absorbed the current cycle's instructions. This ordering is critical for correctness — it ensures no instructions are lost during the Running→Blocked transition.

([decode.cc:591-633](file:///home/cp/gem5/src/cpu/o3/decode.cc#L591-L633))

---

## 8. Timing

### 8.1 Per-Cycle Signal Evaluation Order

Within a single cycle, signals are evaluated in the following order relative
to the Decode pipeline stage:

| Phase | Action | Signals Read | Signals Written |
|-------|--------|-------------|-----------------|
| 1. Reset | Clear `wroteToTimeBuffer`, `toRenameIndex` | — | — |
| 2. Input sort | `sortInsts()` — partition `fetch_to_decode` into per-thread `insts[tid]` | `fd_valid[]`, `fd_insts[]` | `insts[tid]` (internal) |
| 3. Signal check (per thread) | `checkSignalsAndUpdate(tid)` — read backward bus, update state machine | `bc_decode_squash[tid]`, `bc_rename_block[tid]`, `bc_rename_unblock[tid]` | `bc_decode_block_to_fetch[tid]`, `bc_decode_unblock_to_fetch[tid]`, `decodeStatus[tid]` |
| 4. Decode (per thread) | `decode(status_change, tid)` — forward or stall | `decodeStatus[tid]`, `insts[tid]`, `skidBuffer[tid]` | `dr_valid[]`, `dr_insts[]`, `bc_decode_squash_to_fetch[tid]`, `bc_decode_next_pc[tid]`, etc. |
| 5. Status update | `updateStatus()` — global Active/Inactive | `decodeStatus[]` (all threads) | Global `_status` |
| 6. Activity check | If `wroteToTimeBuffer`, notify CPU | `wroteToTimeBuffer` | — |

**Key timing constraints:**

- Backward bus signals (`bc_rename_block`, `bc_rename_unblock`,
  `bc_decode_squash`) are **combinational (same-cycle)** — they must be stable
  before the Decode stage evaluates at phase 3. This follows the top-level
  spec's timing recommendation (Section 4) that all backward control signals
  are combinational to eliminate pipeline register latency and avoid the
  need for shadow `instsInProgress` counters.
- Forward output (`dr_valid[]`, `dr_insts[]`) is written at phase 4 and
  available to Rename on the next cycle (after `DecodeToRenameDelay`)
  via a registered pipeline path.
- Block/unblock signals to Fetch (`bc_decode_block_to_fetch`,
  `bc_decode_unblock_to_fetch`) are driven at phase 3–4 and are combinational
  — Fetch sees them in the same cycle.
- Squash signals to Fetch/BAC (`bc_decode_squash_to_fetch`,
  `bc_decode_next_pc`, etc.) are driven at phase 4 and are combinational
  — Fetch and BAC see them in the same cycle.

> **`wroteToTimeBuffer` on squash:** The C++ `squash(inst, control_miss, tid)`
> function writes to `toFetch->decodeInfo[tid]` (backward bus) but does
> **not** set `wroteToTimeBuffer = true`. A hardware implementation
> **should** set the activity flag on decode-initiated squash — see
> Section 12 (checklist) for the full rationale.

### 8.2 Pipeline Latency Summary

| Path | Latency | Notes |
|------|---------|-------|
| Fetch → Decode | `FetchToDecodeDelay` cycles (registered) | Instructions written by Fetch arrive at Decode after this delay. Forward pipeline register. |
| Decode → Rename | `DecodeToRenameDelay` cycles (registered) | Instructions written by Decode arrive at Rename after this delay. Forward pipeline register. |
| Rename → Decode (block/unblock) | **Combinational** (same-cycle) | Stall signals from Rename are visible to Decode in the same cycle they are asserted. Per top-level spec Section 4 timing recommendation. |
| Commit → Decode (squash) | **Combinational** (same-cycle) | Squash signals from Commit are visible to Decode in the same cycle they are asserted. Per top-level spec Section 4 timing recommendation. |
| Decode → Fetch/BAC (squash/redirect) | **Combinational** (same-cycle) | Decode drives squash signals onto the backward bus; Fetch and BAC see them in the same cycle. In gem5, this uses `toFetch = timeBuffer->getWire(0)` (slot 0 write), which is effectively a same-cycle register bypass. |

> **Deviation from gem5:** In gem5, all backward bus signals are registered
> (one-cycle `TimeBuffer` delay). The top-level spec (Section 4) recommends
> combinational backward bus for hardware to eliminate the registered delay,
> which removes the need for `instsInProgress` shadow counters and reduces
> squash latency. This block spec adopts the combinational recommendation.
> A hardware implementation constrained by timing may insert up to one
> register stage on the backward bus at the cost of one additional cycle
> of stall/squash latency.

### 8.3 Skid Buffer Timing

| Event | Timing | Notes |
|-------|--------|-------|
| `block(tid)` → skid buffer fill | Same cycle | `skidInsert(tid)` moves `insts[tid]` to `skidBuffer[tid]` immediately. |
| Skid buffer drain (Unblocking) | 1 cycle per `decodeWidth` instructions | Up to `decodeWidth` instructions drained per cycle from skid to Rename. |
| Unblock signal to Fetch | After skid fully drained | `bc_decode_unblock_to_fetch[tid]` is asserted only when `skidBuffer[tid]` is empty. |
| New arrivals while Blocked | Same cycle | `sortInsts()` → `insts[tid]` → `skidInsert(tid)` → `skidBuffer[tid]` all within one cycle. |

---

## 9. SMT Considerations

- Thread scheduling is determined by the `activeThreads` list, which is
  managed externally by the CPU. Decode iterates over threads in the order
  they appear in `activeThreads`.
- Each thread has independent state (`decodeStatus`, `stalls`, `insts`,
  `skidBuffer`). Threads do not interfere with each other except through
  shared bandwidth (`decodeWidth` is split across all threads in a single
  pass, not per-thread).
- The `decodeWidth` limit is **global** (not per-thread): the `toRenameIndex`
  counter is shared across all threads, so total instructions forwarded per
  cycle across all threads cannot exceed `decodeWidth`.
- **Thread priority:** Unlike Fetch (which has configurable policies such as
  RoundRobin, IQCount, etc.), Decode does not implement an explicit thread
  selection policy. Thread processing order is determined solely by the
  iteration order of `activeThreads`, which is maintained by the CPU. In
  gem5, this list is updated by `cpu->updateThreadPriority()` which
  typically rotates thread order for fairness. The C++ code processes
  threads sequentially in `activeThreads` order, and each thread consumes
  up to `decodeWidth - toRenameIndex` slots via the global `toRenameIndex`
  counter. This is effectively a priority scheme: the first thread in the
  list gets as many slots as it needs (up to `decodeWidth`), and later
  threads receive the remaining bandwidth. A hardware implementation
  should use a round-robin arbitration scheme across active threads to
  ensure fair sharing of the global `decodeWidth` bandwidth, consistent
  with the Fetch stage's round-robin drain policy. The arbiter should
  grant each active thread up to `decodeWidth / NumActiveThreads` slots
  per cycle (or use a rotating priority scheme where the first-granted
  thread rotates each cycle), rather than the sequential first-come-first-
  served behavior of the C++ implementation.

- **Thread activation mid-cycle:** The C++ code iterates over
  `activeThreads` once per cycle at [decode.cc:573-578](file:///home/cp/gem5/src/cpu/o3/decode.cc#L573-L578).
  If a thread is added to `activeThreads` while Decode is mid-cycle
  (e.g., by `cpu->updateThreadPriority()` called from another stage),
  it will not be processed until the next cycle. A hardware
  implementation should sample the thread-active vector once at the
  start of the cycle (phase 1) and use that snapshot for the entire
  cycle, ensuring deterministic behavior.

- **Unblocking thread priority:** When multiple threads are in `Unblocking`
  state, they should receive priority in the round-robin arbitration (or a
  separate drain-priority scheme) to minimize the time Fetch is blocked.
  Draining the skid buffer promptly releases the `bc_decode_block_to_fetch`
  signal, allowing Fetch to resume instruction delivery for that thread.
  A practical approach is to grant Unblocking threads first in the
  arbitration order, then distribute remaining bandwidth to Running/Idle
  threads via round-robin.

- **Round-robin arbiter design:** The recommended arbiter uses a rotating
  priority pointer (`rr_ptr`, `log2(MaxThreads)` bits) that advances each
  cycle. The design operates as follows:

  ```
  // Sample thread-active vector at phase 1
  active_mask = thread_active_vector  // snapshot for this cycle

  // Classify threads by priority
  unblocking_mask = active_mask & (decodeStatus == Unblocking)
  running_mask   = active_mask & (decodeStatus == Running | Idle)

  // Grant order: Unblocking threads first (round-robin among them),
  // then Running/Idle threads (round-robin among them)
  grant_order = concat(round_robin_order(unblocking_mask, rr_ptr),
                       round_robin_order(running_mask, rr_ptr))

  // Per-instruction arbitration: for each of decodeWidth slots
  toRenameIndex = 0
  for each tid in grant_order:
      while toRenameIndex < decodeWidth:
          inst = next_instruction(tid)
          if inst is valid and not squashed:
              write to toRename->insts[toRenameIndex]
              toRenameIndex++
          else:
              break  // no more instructions for this thread
      if toRenameIndex == decodeWidth:
          break  // bandwidth exhausted

  // Advance round-robin pointer at end of cycle
  rr_ptr = (rr_ptr + 1) % MaxThreads
  ```

  The `round_robin_order(mask, ptr)` function returns the set bits in
  `mask` starting from `ptr` and wrapping around, giving each thread a
  fair chance at the first grant slot over consecutive cycles. The
  per-instruction arbitration (inner `while` loop) matches the C++
  `toRenameIndex` behavior: each thread can consume multiple consecutive
  slots up to its available instruction count, subject to the global
  `decodeWidth` limit. This ensures that a thread with many available
  instructions does not starve other threads across cycles, because the
  starting priority rotates. The arbiter is combinational — the grant
  order is determined in phase 4 and the `rr_ptr` update is registered
  for the next cycle.

---

## 10. gem5 Deviations and Omissions

| Item | Status | Rationale |
|------|--------|-----------|
| `bdelayDoneSeqNum[MaxThreads]` | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS delay-slot infrastructure ([decode.hh:291](file:///home/cp/gem5/src/cpu/o3/decode.hh#L291)). See also top-level spec Section 2.4 delay-slot dead-code note. |
| `squashInst[MaxThreads]` (member variable) | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS infrastructure ([decode.hh:294](file:///home/cp/gem5/src/cpu/o3/decode.hh#L294)). Not to be confused with `DecodeComm.squashInst` which IS used. See also top-level spec Section 2.4 delay-slot dead-code note. |
| `squashAfterDelaySlot[MaxThreads]` | **Omitted** | Dead code. Initialized in constructor but never read or written in `decode.cc`. Legacy MIPS infrastructure ([decode.hh:300](file:///home/cp/gem5/src/cpu/o3/decode.hh#L300)). See also top-level spec Section 2.4 delay-slot dead-code note. |
| `DecodeComm.mispredictInst` | **Omitted** | Written at [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never read by any consumer. Dead signal. |
| `DecodeComm.controlMispredict` | **Omitted** | Written but only relevant through the `mispredictInst` path which is dead code. The squash instruction itself carries all necessary information. |
| Control-miss squash path ([decode.cc:710-716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L710-L716)) | **Omitted** | Dead code. After `panic("Instruction predicted as a branch!")` at [decode.cc:708](file:///home/cp/gem5/src/cpu/o3/decode.cc#L708), lines 710–716 (`++stats.controlMispred`, `squash(inst, true, tid)`, `break`) are unreachable. The `panic()` terminates the simulator, so the squash and stat-increment never execute. In hardware, this case IS handled (see Section 5.4 step 2d), but the C++ implementation treats it as fatal. |
| `DecodeComm.branchAddr`, `branchCount` | **Omitted** | Written but never consumed. Dead fields. |
| `DecodeComm.mispredPC` | **Omitted** | Written but never consumed. Dead field. |
| `inst->decodeTick` | **Omitted** | Software profiling field: records cycle count from `fetchTick` to decode completion at [decode.cc:703](file:///home/cp/gem5/src/cpu/o3/decode.cc#L703). Has no functional effect on pipeline behavior or instruction data. Not carried on `decode_to_rename` interface. No hardware equivalent needed. |
| `inst->setCanIssue()` for zero-source | **Implicit** | Handled by Rename's source-ready flags for zero-source instructions. No explicit action in Decode hardware. |
| `StartSquash` state | **Omitted** | Declared in gem5 enum but labeled "Not Used" in stats. Never assigned in `decode.cc`. |
| `iewToDecodeDelay` wire | **Remove from interface** | `fromIEW` wire is set up in `setTimeBuffer()` at [decode.cc:196](file:///home/cp/gem5/src/cpu/o3/decode.cc#L196) but never read in the current logic. **Recommendation:** omit from hardware interface definition entirely. If a future use case arises, the signal can be added back. |
| FetchStruct fault fields | **Passthrough** | gem5 embeds faults in instruction objects. A hardware implementation may use sideband signals or embed in instruction data (see top-level spec Section 3.1.3 note). |
| Per-instruction valid signals | **HW deviation** | gem5 uses only `size` scalar. This spec adds `fd_valid[]` / `dr_valid[]` per-instruction valid bits for hardware interfaces. |
| `dr_size` / `fd_size` scalar | **Optional — recommend omit in hardware** | Redundant with `dr_valid[]` / `fd_valid[]`. The top-level spec (Sections 3.1.3, 3.1.4) marks both signals as **Optional** with a note that hardware implementations should derive the count from `popcount(*_valid[])`. Included in the interface tables (Sections 4.1, 4.2) to match the top-level spec (Sections 3.1.3, 3.1.4). A hardware implementation should derive the count from the set-bit count of the valid signals and omit `dr_size`/`fd_size` from the actual wire interface. |
| `fd_fetch_fault` / `fd_fault_seqnum` | **Optional — recommend omit in hardware** | In gem5, faults are carried inside instruction objects and these `FetchStruct` fields are dead code. Marked as **Optional** in the interface table (Section 4.1) consistent with the Fetch Block Spec (Section 3.2). A hardware implementation may use these sideband signals or embed faults in instruction data (`fd_inst_fault` in `fd_insts`) — both are equivalent. The Fetch Block Spec (Section 3.2) recommends embedded fault only, omitting the sideband signals.

---

## 11. Statistics

| Stat | Type | Description |
|------|------|-------------|
| `status[ThreadStatusMax]` | Vector (Cycles) | Per-state cycle count |
| `branchResolved` | Scalar (Count) | Direct branches resolved at decode |
| `branchMispred` | Scalar (Count) | Branch target mispredictions detected |
| `controlMispred` | Scalar (Count) | Non-control instructions predicted as branches |
| `decodedInsts` | Scalar (Count) | Total instructions forwarded |
| `squashedInsts` | Scalar (Count) | Instructions squashed (skipped) at decode |

---

## 12. Hardware Implementation Checklist

### 12.1 Key Invariants

The following invariants must hold at the end of every cycle (after phase 6).
They serve as formal verification properties for the hardware implementation.

| # | Invariant | Rationale |
|---|-----------|-----------|
| I1 | `skidBuffer[tid].size() <= SkidBufferMax` for all `tid` | Skid buffer overflow indicates a back-pressure protocol violation. The capacity `SkidBufferMax = (fetchToDecodeDelay + 1) * decodeWidth` is derived from the worst-case pipeline drain. Enforced by assertion at [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436). |
| I2 | `!(bc_decode_block_to_fetch[tid] && bc_decode_unblock_to_fetch[tid])` for all `tid` | Block and unblock are mutually exclusive per thread per cycle. Enforced by the `block()` logic at [decode.cc:279-284](file:///home/cp/gem5/src/cpu/o3/decode.cc#L279-L284) which clears a pending unblock instead of asserting block. |
| I3 | `toRenameIndex <= decodeWidth` | Total instructions forwarded per cycle across all threads cannot exceed `decodeWidth`. Enforced by the loop condition at [decode.cc:663](file:///home/cp/gem5/src/cpu/o3/decode.cc#L663). |
| I4 | At most one mispredict detected per thread per cycle | The `break` after the first mispredict ([decode.cc:716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L716), [decode.cc:742](file:///home/cp/gem5/src/cpu/o3/decode.cc#L742)) ensures only the first (lowest `seqNum`) mispredict triggers a squash. |
| I5 | `decodeStatus[tid] ∈ {Running, Idle, Squashing, Blocked, Unblocking}` | Only the 5 active states are valid. `StartSquash` (encoding 2) is never assigned ([decode.cc](file:///home/cp/gem5/src/cpu/o3/decode.cc)). |
| I6 | If `decodeStatus[tid] == Blocked`, then `stalls[tid].rename == true` | A thread is only Blocked due to a rename stall. The stall flag is set by `bc_rename_block[tid]` and cleared by `bc_rename_unblock[tid]`. |
| I7 | If `decodeStatus[tid] == Unblocking`, then `skidBuffer[tid]` was non-empty at the start of the Unblocking phase | Enforced by `assert(!skidsEmpty())` at [decode.cc:618](file:///home/cp/gem5/src/cpu/o3/decode.cc#L618). The skid buffer may become empty during the same cycle (triggering the `Unblocking → Running` transition). |
| I8 | `decodeInsts(tid)` never executes while `stalls[tid].rename == true` | `checkSignalsAndUpdate()` ensures the thread is either `Blocked` or the stall is cleared before `decodeInsts()` is called. The `Squashing → Blocked` direct transition (when stall persists) prevents any `Running` window with an active stall. |
| I9 | After a decode-initiated squash, `insts[tid]` and `skidBuffer[tid]` are both empty | `squash(inst, control_miss, tid)` drains both queues unconditionally ([decode.cc:356-362](file:///home/cp/gem5/src/cpu/o3/decode.cc#L356-L362)). |

### 12.2 Implementation Items

- [ ] Implement per-thread skid buffer with capacity `SkidBufferMax`.
- [ ] Implement per-thread state machine with 5 active states
      (Running, Idle, Squashing, Blocked, Unblocking).
- [ ] Early mispredict detection for direct branches (unconditional and
      predicted-taken conditional) using target comparison.
- [ ] Control miss handling: on `readPredTaken() && !isControl()`, redirect
      frontend to fallthrough PC (`inst.pc + inst.size`). Recovery penalty:
      1 cycle Squashing + FetchToDecodeDelay cycles fetch bubble. **Note:**
      this path is dead code in gem5 (`panic()` at [decode.cc:708](file:///home/cp/gem5/src/cpu/o3/decode.cc#L708));
      the penalty is a hardware requirement, not validated against gem5.
- [ ] Squash-from-Commit handling via `bc_decode_squash[tid]`.
- [ ] Block/unblock signaling to Fetch via backward bus.
- [ ] Stall detection from Rename via `bc_rename_block[tid]` /
      `bc_rename_unblock[tid]`.
- [ ] Global `toRenameIndex` counter limits total throughput to `decodeWidth`.
- [ ] Mutual exclusion between block and unblock for same thread on same cycle.
- [ ] Skid buffer absorbs new Fetch arrivals every cycle while Blocked
      (via `skidInsert` in `block(tid)`).
- [ ] No separate Decode-to-Rename skid buffer needed under combinational
      backpressure; `decodeQueue` pipeline registers absorb in-flight
      instructions. If using registered backpressure, size `decodeQueue`
      to depth `DecodeQueueDepth + 1` or add 1-entry output skid buffer.
- [ ] Thread teardown (`clearStates` equivalent): flush `decodeQueue` and
      backward bus pipeline registers for torn-down thread, reset per-thread
      state, drain internal queues.
- [ ] Round-robin thread arbitration for fair `decodeWidth` sharing (C++ uses
      sequential `activeThreads` order — first thread gets priority; hardware
      should use rotating priority or equal-share arbitration).
- [ ] `dr_stall_cause[MaxThreads]` output for debug/perf monitoring
      (registered on output — value in cycle N reflects cycle N's stall reason,
      visible to consumers in cycle N+1).
- [ ] Omit all dead code listed in Section 10.
- [ ] Remove `iewToDecodeDelay` wire from interface definition (dead code).
- [ ] Omit `dr_size`/`fd_size` from wire interface; derive count from valid-bit population count. Use `dr_valid[]` / `fd_valid[]` exclusively.
- [ ] `fd_fetch_fault` / `fd_fault_seqnum` are **Optional** — may be omitted in hardware (faults can be embedded in instruction data instead; see Fetch Block Spec Section 3.2).
- [ ] `bc_decode_done_seqnum_to_fetch[tid]` is consumed by **both BAC and Fetch** — BAC for BPU squash, Fetch for `removeInstsUntil()` downstream squash.
- [ ] Commit-initiated squash takes priority over decode-initiated mispredict in the same cycle.
- [ ] After Squashing ends, if rename stall persists, thread transitions directly
      `Squashing → Blocked` (no `Running` window — `checkStall()` is evaluated
      before the `Squashing → Running` check in `checkSignalsAndUpdate()`).
- [ ] On squash-while-blocked, always assert `bc_decode_unblock_to_fetch[tid]`
      (the FullSystem behavior); the SE-mode path is a gem5 artifact.
- [ ] BPU is updated at Decode time via BAC's `squashFromDecode()` — no separate BPU update path needed.
- [ ] For wide decode (`decodeWidth >= 6`), evaluate branch target adder critical path; consider gating adders with `isDirectCtrl` or pipelining target computation.
- [ ] `Running` and `Idle` states may be merged into a single state if per-state cycle counting is not required.
- [ ] `bc_decode_next_pc` width is `AddrWidth` (gem5's polymorphic `PCStateBase` collapses to fixed-width address in hardware).
- [ ] Squash-from-Commit is the recovery mechanism for a permanently Blocked Decode; consider optional watchdog timer as hardware safety net.
- [ ] Micro-op expansion is a Fetch-stage responsibility — Decode treats micro-ops identically to regular instructions. No special Decode logic needed.
- [ ] Define ISA-specific `MaxUopsPerMacroOp` parameter for hardware resource sizing (skid buffer, rename bandwidth, ROB). This is not a Decode parameter but affects Decode's skid buffer sizing when `MaxUopsPerMacroOp > decodeWidth`.
- [ ] `decodeWidth` and `renameWidth` are independent; back-pressure via `bc_rename_block` handles the mismatch. Recommend `decodeWidth == renameWidth` for balanced pipeline.
- [ ] `wroteToTimeBuffer` should be set on decode-initiated squash (C++ does not set it; HW should). **Rationale:** The C++ `squash(inst, control_miss, tid)` at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366) writes to `toFetch->decodeInfo[tid]` (backward bus) but does not set `wroteToTimeBuffer = true`. This means a cycle where Decode only squashes (and does not also block/unblock or forward instructions) will not signal CPU activity. If the CPU deschedules Decode during squash recovery, the `checkSignalsAndUpdate()` transition from `Squashing → Running` may be delayed by one or more cycles, extending the squash penalty. In practice, other stages typically generate activity during squash recovery, so the deschedule is usually brief, but a hardware implementation should not rely on this. The C++ behavior may be unintentional — the squash writes to the backward bus, which constitutes pipeline activity.
- [ ] `bc_rename_block`/`bc_rename_unblock` should use a single 2-bit encoded signal (`00`=no change, `01`=block, `10`=unblock, `11`=reserved).
- [ ] A spurious `bc_rename_unblock[tid]` (asserted when `stalls[tid].rename == false`) should be treated as a no-op — silently ignore the unblock signal when no stall is active.
- [ ] Skid buffer: register-based circular buffer with `SkidBufferMax` entries, head/tail pointers, and occupancy counter.
- [ ] `decodeQueue`: single shared FIFO with per-entry thread-ID tags; per-thread FIFOs also valid.
- [ ] `bc_decode_squash_inst_to_fetch` uses `SquashInfoWidth` (seqNum + pc + tid), not full `DynInstWidth`. **Note:** The top-level spec Section 3.2.1 currently assigns `DynInstWidth` to this signal — it should be updated to `SquashInfoWidth` for consistency with the `bc_squash_inst` convention.
- [ ] Unblocking threads receive priority in round-robin arbitration to minimize Fetch block time.
- [ ] `dr_stall_cause` values 5–7 are reserved for future use; signal is optional and connects to external PMU.
- [ ] Branch target adder pipelining: if used, `doneSeqNum` must still correctly identify mispredict boundary; penalty increases by 1 cycle.
- [ ] Thread teardown: for `DecodeToRenameDelay ≤ 3`, single-cycle parallel flush; for deeper pipelines, pipelined over `DecodeToRenameDelay + 1` cycles.
- [ ] Thread migration: use same `clearStates` flush protocol as teardown.
- [ ] Drain completion: `bc_decode_drained[MaxThreads]` output signal for CPU drain logic.
- [ ] `fetchInstsValid()` guard: `skidInsert(tid)` in Unblocking path only called when valid Fetch inputs exist.
- [ ] On decode-initiated mispredict, `decodeInsts()` breaks out of the instruction loop immediately; `squash()` drains both queues so `block(tid)` is NOT called after a mispredict.
- [ ] `decodeQueue` shared FIFO write port: use single write port with round-robin thread arbitration (matches C++ `toRenameIndex` serialization), or multi-port if timing permits.
- [ ] Skid buffer overflow detection: include `skid_overflow[tid]` error signal connected to debug scan chain or error interrupt. Should never assert in correct operation.
- [ ] `insts[tid]` per-thread input queues must be sized for `MaxWidth` entries (not `decodeWidth`), since Fetch may deliver up to `MaxWidth` instructions for a single thread in one cycle.
- [ ] Branch target adder pipelining: if used, the mispredicted instruction itself must be included in the squash (squash boundary is the mispredicted instruction's `seqNum`, and instructions with `seqNum >= squash_seq_num` are squashed in the `decodeQueue` and downstream). This differs from the combinational case where the mispredicted instruction is still in `insts[tid]` and is discarded by the drain.
- [ ] `control_miss` parameter in `squash()`: `true` means the instruction was predicted as a branch but is not actually a control instruction (redirect to fallthrough PC); `false` means the instruction is a direct branch whose target was mispredicted (redirect to computed branch target).
- [ ] Only one mispredict is detected per thread per cycle — the `break` after the first mispredict discards all younger instructions, making a second detection redundant.
- [ ] Thread-active vector should be sampled once at the start of the cycle (phase 1) and used as a snapshot for the entire cycle; threads added mid-cycle are processed starting the next cycle.
- [ ] `decodeQueue` shared FIFO write port arbitration is per-instruction (matching C++ `toRenameIndex` behavior), not per-bundle.
- [ ] Round-robin arbiter: implement rotating priority pointer (`rr_ptr`) with Unblocking-first grant order (see Section 9 for design pseudocode).
- [ ] Verify all key invariants (I1–I9) in Section 12.1 hold at the end of every cycle.
- [ ] Clock gating: use `_status` (Active/Inactive) as stage-level clock enable; gate branch target adder array with `isDirectCtrl`, `decodeQueue` write port with `toRenameIndex == 0`, and `sortInsts()` demux with `fd_valid[] == 0` (see Section 5.9).

---

## 13. Review Issue Resolutions

| Issue ID | Source | Description | Validated? | Change Made |
|----------|--------|-------------|------------|-------------|
| DECODE-S1 | DS, GLM, Kimi | Early mispredict path timing needs explicit cycle-by-cycle diagram. Full path from detection to BAC redirect involves multiple stages and signals. | **Yes** — The spec had a timing diagram only for the `control_miss` case (non-control predicted as branch). The more common direct branch mispredict path lacked a cycle-by-cycle diagram. C++ code at [decode.cc:722-744](file:///home/cp/gem5/src/cpu/o3/decode.cc#L722-L744) and [bac.cc:338-355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L338-L355) confirms the full signal chain from detection through BAC redirect. | Added a cycle-by-cycle timing diagram for direct branch mispredict recovery in Section 5.4 step 2e, covering all phases from `sortInsts()` through BAC `squashFromDecode()` and Fetch PC redirect, with per-phase signal propagation details. |
| DECODE-S2 | DS, GLM | decodeBlock/decodeUnblock protocol lacks timeout/recovery mechanism. If Rename never asserts renameUnblock, Decode remains permanently blocked. | **Partially** — The C++ code at [decode.cc:373-386](file:///home/cp/gem5/src/cpu/o3/decode.cc#L373-L386) confirms there is no timeout, but the squash-from-Commit path (`squash(tid)`) explicitly handles Blocked/Unblocking by asserting unblock or clearing block. This IS the recovery mechanism. | Added "Recovery from permanent block" paragraph in Section 5.6 documenting that squash-from-Commit is the recovery path, with C++ code references. Noted that a hardware watchdog timer is an optional safety net not present in the C++ model. Added corresponding checklist item in Section 12. |
| DECODE-M1 | DS, GLM | BlockedNotify state transition conditions not fully documented in state machine section. | **Partially** — There is no "BlockedNotify" state in the spec (this appears to be a misnomer in the review). However, the Blocked state transition conditions were underspecified: the trigger for `stalls[tid].rename` (i.e., `bc_rename_block[tid]`/`bc_rename_unblock[tid]`) was not explicitly stated, and the block/unblock mutual exclusion during state transitions was not captured in the transition table. | Enhanced the state transition table (Section 6.1) with explicit trigger signals for each condition (e.g., `bc_rename_block[tid]`, `bc_rename_unblock[tid]`), FullSystem vs SE mode distinction for squash-while-blocked, and the block/unblock mutual exclusion during Running→Blocked transition. Added transition priority note documenting the strict evaluation order in `checkSignalsAndUpdate()`. |
| DECODE-M2 | DS, GLM | bc_decode_squash signal name differs from top-level spec's naming convention. | **No** — The signal name `bc_decode_squash` in this spec matches the top-level spec Section 3.2.1 exactly. The top-level spec uses consumer-based naming for Commit→stage squash signals (cf. `bc_rename_squash`, `bc_iew_squash`) to distinguish the per-stage fanout of the same `CommitComm.squash` source. This is an intentional exception to the general producer-based naming convention. | Added a naming note in Section 4.4 explaining the consumer-based naming convention for Commit squash signals and its consistency with the top-level spec and other block specs. No signal name change needed. |
| DECODE-M3 | DS, GLM | fd_size / dr_size signals redundant with fd_valid[] / dr_valid[]. Should be resolved at top level. | **Yes** — The redundancy is already acknowledged in this spec (Sections 4.1, 4.2, 10) with a recommendation to omit in hardware. The resolution (removing from interface) requires a top-level spec change. | Added explicit statement in Section 10 that resolution is pending at the top-level spec — once the top-level spec removes `fd_size`/`dr_size`, this block spec will follow suit. No block-spec-only change is appropriate since these signals exist for top-level interface consistency. |
| Kimi-1 | Kimi | DecodeComm.mispredictInst is dead code — ensure no other spec references it. | **Yes** — Confirmed via C++ code search: `DecodeComm.mispredictInst` is written at [decode.cc:319](file:///home/cp/gem5/src/cpu/o3/decode.cc#L319) but never read by any consumer (BAC reads `CommitComm.mispredictInst`, not `DecodeComm.mispredictInst`). The spec already omits it from interface tables and lists it in Section 10 dead code. No other section of this spec references it as a live signal. | Enhanced the dead code note in Section 4.6 to explicitly confirm no other spec section references `DecodeComm.mispredictInst` as a live signal, and to distinguish it from the live `CommitComm.mispredictInst` field which is unrelated to Decode's output. |
| Kimi-2 | Kimi | Early mispredict path timing could use a diagram. | **Yes** — Same as DECODE-S1. | Same change as DECODE-S1 — added cycle-by-cycle timing diagram for direct branch mispredict in Section 5.4 step 2e. |
| REV-1 | Review | Unreachable control-miss code at [decode.cc:710-716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L710-L716) — `panic()` at line 708 makes subsequent squash path dead code. | **Yes** — Confirmed by reading [decode.cc:707-717](file:///home/cp/gem5/src/cpu/o3/decode.cc#L707-L717). The `panic("Instruction predicted as a branch!")` at line 708 terminates the simulator, making lines 710–716 (`++stats.controlMispred`, `squash(inst, true, tid)`, `break`) unreachable. The spec described HW behavior for this case (Section 5.4 step 2d) but did not list the C++ squash path as dead code. | Added "Control-miss squash path" entry to the dead code table in Section 10, noting that `panic()` makes lines 710–716 unreachable while clarifying that hardware still handles this case (Section 5.4 step 2d). |
| REV-2 | Review | Typo `cem5` → `gem5` in §10 file path for `inst->decodeTick` entry. | **Yes** — Confirmed by searching the spec file. The file path link in the `inst->decodeTick` row of Section 10 contained `file:///home/cem5/` instead of `file:///home/cp/gem5/`. | Fixed typo: `cem5` → `gem5` in the file path link for the `inst->decodeTick` entry in Section 10. |
| GLM-S1 | GLM | Missing signal: `decode_stall` — back-pressure from Rename not documented. | **No** — The back-pressure from Rename is fully documented. `bc_rename_block[tid]` and `bc_rename_unblock[tid]` are documented in Section 4.5 (interface table) and Section 5.2 (stall signal processing). The `dr_stall_cause[tid]` debug signal in Section 4.6 encodes the stall reason. No separate "decode_stall" signal is needed — the existing block/unblock mechanism is the stall interface. | No change needed. The Rename→Decode stall interface is already fully documented. |
| GLM-S2 | GLM, Kimi | Micro-op expansion: the spec doesn't clearly specify how many uops a single macro-op can expand to. | **Yes** — The spec stated "Decode does not perform full ISA decode" but did not clarify that micro-op expansion is a Fetch-stage responsibility, that Decode treats micro-ops identically to regular instructions, or that the number of micro-ops per macro-op is ISA-dependent and unbounded in gem5. C++ code at [fetch.cc:1251-1273](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L1251-L1273) confirms expansion happens in Fetch via `curMacroop->fetchMicroop()`. The `numMicroops` field in [pred_inst.hh:346](file:///home/cp/gem5/src/arch/arm/insts/pred_inst.hh#L346) is ISA-specific with no fixed upper bound. | Added Section 5.7 "Micro-Op Expansion Pass-Through" documenting: (1) expansion happens in Fetch, not Decode; (2) each micro-op is an independent DynInst with its own seqNum; (3) `fd_inst_is_macroop` and `isFirstMicroop`/`isLastMicroop` flags pass through unchanged; (4) `numMicroops` is ISA-dependent with no fixed upper bound in gem5; (5) hardware design consideration for defining `MaxUopsPerMacroOp` as an ISA-specific parameter. Added checklist items in Section 12. |
| GLM-S3 | GLM | Serialize instruction: spec mentions serializeBefore/serializeAfter but doesn't document the full pipeline flush mechanism. | **No** — The full pipeline flush mechanism for serialization is not Decode's responsibility. Decode correctly documents that serialization flags pass through unchanged (now Section 5.8). The full mechanism is documented in the top-level spec Section 2.5 (Rename's `SerializeStall` state, `bc_serialize_after_active` signal). However, the spec could better explain how serialization indirectly affects Decode through Rename back-pressure. | Enhanced Section 5.8 with: (1) explicit cross-reference to top-level spec Section 2.5 for the full pipeline flush mechanism; (2) a note explaining that `SerializeBefore` causes Rename to assert `bc_rename_block`, which stalls Decode through the normal back-pressure path — Decode does not need to know the reason for the stall. |
| GLM-L1 | GLM, Kimi | Missing parameter: DecodeWidth vs. RenameWidth mismatch handling. | **Partially** — The spec documents `decodeWidth` and `renameWidth` as independent parameters (Section 2) and documents the back-pressure mechanism (Sections 4.5, 5.2). However, it does not explicitly discuss the bandwidth mismatch scenario and its implications for pipeline throughput. C++ code confirms both are independent parameters in `BaseO3CPU.py` (both default to 8) and the back-pressure mechanism handles the mismatch naturally. | Added bandwidth mismatch table in Section 2 after the Design Parameters table, documenting the three scenarios (`decodeWidth > renameWidth`, `decodeWidth < renameWidth`, `decodeWidth == renameWidth`) and their effects. Added recommendation to set `decodeWidth == renameWidth` for balanced pipeline. Added checklist item in Section 12. |
| GLM-L2 | GLM | Redundancy between pipeline stage description and signal description. | **No** — The overview (Section 1) provides a high-level summary, while Sections 4–5 provide detailed interface and functionality documentation. This structure follows standard spec conventions and serves different reader needs. The "redundancy" is intentional: the overview gives a quick understanding, while the detailed sections provide implementation-level information. | No change needed. The spec structure is intentional and follows standard documentation conventions. |
| GLM-L3 | GLM | Missing parameter: `MaxUopsPerMacroOp`. | **No** — There is no `MaxUopsPerMacroOp` parameter in gem5's Decode stage or anywhere in the O3 CPU parameters. Micro-op expansion is handled in Fetch, and the number of micro-ops per macro-op is ISA-specific and unbounded in the general case. A hardware implementation does need this parameter for resource sizing, but it is an ISA-level design parameter, not a Decode-stage parameter. | Addressed in the new Section 5.7 "Micro-Op Expansion Pass-Through" which notes that `MaxUopsPerMacroOp` is an ISA-specific hardware design consideration (not a gem5 parameter) and provides typical values per ISA. Added checklist item in Section 12. |
| Kimi-3 | Kimi | Micro-op expansion timing could be more explicit. | **Yes** — Same as GLM-S2. The spec did not document that micro-op expansion happens in Fetch or how Decode handles micro-ops that span multiple cycles. | Same change as GLM-S2. Additionally, the new Section 5.7 notes that if a macro-op expands to more micro-ops than `decodeWidth`, the excess remains in Fetch's output buffer and is forwarded in subsequent cycles through the normal back-pressure mechanism. |
| Kimi-4 | Kimi | Serialize instruction handling could benefit from a state machine diagram. | **No** — Decode has no serialization states. Serialization flags pass through unchanged; the state machine is in Rename (`SerializeStall`). Adding a state machine diagram for serialization in the Decode spec would be misleading — it would imply Decode has serialization logic. The enhanced Section 5.8 now explains how serialization indirectly affects Decode (through Rename back-pressure) without implying Decode has serialization states. | No state machine diagram added. Enhanced Section 5.8 with a note explaining the indirect pipeline impact of serialization on Decode through the back-pressure path. |
| Kimi-5 | Kimi | Missing discussion of Decode-to-Rename bandwidth mismatch. | **Yes** — Same as GLM-L1. | Same change as GLM-L1 — added bandwidth mismatch table in Section 2. |
| MM-1 | MM | Branch target adder width and comparison logic should be specified for variable-width ISAs; `inst.size` derivation should be more concrete. | **Yes** — The spec had a general note about `inst.size` availability (Section 5.4 step 2d) and a critical path note about the adder array, but did not provide ISA-specific adder input widths or explain how variable-width ISAs handle the immediate extraction. C++ code confirms `inst.branchTarget()` dispatches to ISA-specific `StaticInst::branchTarget()` implementations with varying immediate widths. | Added ISA-specific branch target adder input width table in Section 5.4 step 2e, covering RISC-V (RV64/RV32), ARM (A64/A32), and x86-64 with immediate widths and adder effective widths. Added note on sign-extension logic for fixed-width vs. variable-width ISAs. |
| MM-2 | MM | `decodeQueue` hardware mapping should specify the exact number of pipeline stages (`DecodeToRenameDelay + 1`). | **Yes** — The spec mentioned the depth in Section 4.3 but not as a named parameter in Section 2. C++ code at [decode.cc:202-207](file:///home/cp/gem5/src/cpu/o3/decode.cc#L202-L207) confirms `toRename = decodeQueue->getWire(0)` and Rename reads from `-DecodeToRenameDelay`, requiring `DecodeToRenameDelay + 1` slots. | Added `DecodeQueueDepth` as a derived parameter in Section 2 with explicit computation and backpressure model notes. Updated Section 4.3 and Section 12 checklist to reference `DecodeQueueDepth` instead of inline `DecodeToRenameDelay + 1`. |
| MM-3 | MM | Squash priority table should include the case where both commit-squash and rename-block are asserted in the same cycle. | **Yes** — The spec documented commit-squash priority over decode-mispredict (Section 5.3) but not the commit-squash vs. rename-block interaction. C++ code at [decode.cc:517-531](file:///home/cp/gem5/src/cpu/o3/decode.cc#L517-L531) confirms `readStallSignals()` sets `stalls[tid].rename = true` before the squash check, and the squash check returns immediately, leaving the stall flag set but ineffective during Squashing. | Added "Commit-squash vs. rename-block same-cycle interaction" note in Section 5.3. **Correction (Round 2):** The original note incorrectly claimed a "one-cycle Running window" where `decodeInsts()` could forward instructions while a rename stall was active. Re-analysis of [decode.cc:530](file:///home/cp/gem5/src/cpu/o3/decode.cc#L530) shows that `checkStall(tid)` is evaluated BEFORE the `Squashing→Running` check (line 545), so if the stall persists, `block(tid)` transitions directly `Squashing→Blocked` — `decodeInsts()` never runs with an active stall. Corrected the note to accurately describe the `Squashing→Blocked` direct transition. |
| MM-4 | MM | `SkidBufferMax` formula `(fetchToDecodeDelay + 1) * decodeWidth` should include a derivation. | **Yes** — The formula was stated without explanation. C++ code at [decode.cc:100](file:///home/cp/gem5/src/cpu/o3/decode.cc#L100) computes `skidBufferMax = (fetchToDecodeDelay + 1) * params.decodeWidth` and [decode.cc:436](file:///home/cp/gem5/src/cpu/o3/decode.cc#L436) asserts the limit. The derivation follows from the TimeBuffer having `fetchToDecodeDelay + 1` slots, each carrying up to `decodeWidth` instructions. | Added derivation to the `SkidBufferMax` parameter description in Section 2, explaining the TimeBuffer slot count and worst-case instruction accumulation. |
| MM-5 | MM | `dr_insts` field set cross-reference with top-level spec Section 3.4.1 should be made more explicit. | **Yes** — The spec had a brief cross-reference ("mirrors `fd_insts` (see top-level spec Section 3.4.1)") without specifying what changes Decode makes to the field set. | Enhanced the `dr_insts` description in Section 4.2 with explicit statement that every `fd_insts` field is forwarded unchanged except `decodeTick` (omitted) and `setCanIssue()` (implicit), and that no new DynInst fields are added by Decode. |
| MM-6 | MM | Cycle-accurate timing tables reference "phase 4" without defining the phases — phase ordering should be defined upfront. | **Yes** — The phase ordering was defined in Section 8.1 but referenced in Section 5.4 timing tables without a forward reference, making the tables hard to interpret when read sequentially. | Added a phase reference note at the beginning of Section 5.4 with a brief summary of all 6 phases and a cross-reference to Section 8.1 for full details. |
| DS-1 | DS | `Running`/`Idle` state merging — functionally identical states should be merged for hardware simplicity. | **Yes** — C++ code at [decode.cc:609-614](file:///home/cp/gem5/src/cpu/o3/decode.cc#L609-L614) confirms both states call `decodeInsts(tid)` with identical code paths; the only difference is stats tracking. | Already documented in Section 6 state table and Section 12 checklist. No additional change needed — the spec already recommends merging for hardware implementations that don't need per-state cycle counting. |
| DS-2 | DS | `dr_stall_cause` optional signal clarification — should specify whether mandatory or optional. | **Yes** — The signal is already documented as "Debug / Perf" with "does not affect pipeline control" in Section 4.6. | Already adequately addressed. No change needed — the spec clearly marks it as debug-only and optional. |
| R2-1 | Kimi, Temp | Section 5.3 "one-cycle Running window" claim is incorrect. The spec stated `decodeInsts()` may forward instructions during a one-cycle `Running` window after Squashing ends while a rename stall is active. | **Yes** — C++ code at [decode.cc:530](file:///home/cp/gem5/src/cpu/o3/decode.cc#L530) shows `checkStall(tid)` is evaluated BEFORE the `Squashing→Running` check at [decode.cc:545](file:///home/cp/gem5/src/cpu/o3/decode.cc#L545). If the stall persists, `block(tid)` transitions directly `Squashing→Blocked` within `checkSignalsAndUpdate()`, and `decodeInsts()` never runs. The `Squashing→Running` transition is only reached if the stall has been cleared. | Corrected Section 5.3 "Commit-squash vs. rename-block same-cycle interaction" note to accurately describe the `Squashing→Blocked` direct transition. Removed the incorrect "one-cycle Running window" claim. |
| R2-2 | Kimi, Temp, GLM | Section 10 `fd_size`/`dr_size` entry says "resolution is pending at the top-level spec" but the top-level spec already marks these as **Optional**. | **Yes** — The top-level spec (Sections 3.1.3, 3.1.4) marks `fd_size` and `dr_size` as **Optional** with explicit notes that hardware implementations should derive the count from `popcount(*_valid[])`. The block spec's "pending" language was outdated. | Updated Section 10 `dr_size`/`fd_size` entry to reflect the top-level spec's decision: both signals are **Optional** and hardware implementations should derive counts from valid-bit popcount. Removed "resolution is pending" language. |
| R2-3 | Kimi, Temp, GLM | Section 9 SMT arbitration: spec recommends round-robin but does not describe the actual C++ behavior (sequential `activeThreads` order with global `toRenameIndex`). | **Yes** — C++ code at [decode.cc:573-578](file:///home/cp/gem5/src/cpu/o3/decode.cc#L573-L578) processes threads sequentially in `activeThreads` order, and each thread consumes up to `decodeWidth - toRenameIndex` slots. This is effectively a priority scheme (first thread gets priority). | Updated Section 9 to describe the C++ sequential processing behavior and clarify that the round-robin recommendation is a hardware improvement over the C++ first-come-first-served approach. Added arbiter design guidance. |
| R2-4 | Kimi, Temp | Section 4.6 `dr_stall_cause` timing "Registered (next-cycle)" is ambiguous. | **Yes** — The timing description did not clarify whether "next-cycle" means the signal is registered on output or reflects the previous cycle's stall reason. | Added a timing note to Section 4.6 clarifying that "Registered (next-cycle)" means the signal is registered on output: the value driven in cycle N reflects the stall reason determined during cycle N and is visible to consumers starting in cycle N+1. |
| R2-5 | Kimi, Temp | Section 5.4 step 2d control-miss penalty is based on unreachable C++ code (`panic()` at [decode.cc:708](file:///home/cp/gem5/src/cpu/o3/decode.cc#L708)). Should be labeled as hardware-only. | **Yes** — The C++ `panic()` terminates the simulator before the squash executes, so the penalty cannot be validated against gem5. The hardware behavior is correctly specified but should be explicitly noted as unvalidated. | Added "Note on validation" to Section 5.4 step 2d control-miss timing table, stating that the penalty is a hardware requirement based on the same squash mechanism used for direct branch mispredicts, not behavior validated against gem5 simulation. |
| R2-6 | DS | `checkSignalsAndUpdate()` return value: `Squashing→Running` returns `false`, which is non-obvious. | **Yes** — C++ code at [decode.cc:553](file:///home/cp/gem5/src/cpu/o3/decode.cc#L553) returns `false` for the `Squashing→Running` transition. This is intentional because `updateStatus()` only tracks `Unblocking` threads, but the rationale was not documented. | Added "Return value semantics" note to Section 6.2 explaining that `Squashing→Running` returns `false` because the global status only tracks `Unblocking` threads, so `updateStatus()` does not need to be triggered. |
| R2-7 | DS | `status_change` is a per-cycle accumulator, not a per-thread flag. | **Yes** — C++ code at [decode.cc:575](file:///home/cp/gem5/src/cpu/o3/decode.cc#L575) uses `status_change = checkSignalsAndUpdate(tid) \|\| status_change`, accumulating across all threads. | Added "`status_change` accumulation" note to Section 7 explaining the per-cycle `||` accumulation semantics. |
| R2-8 | GLM | Unified HW behavior for squash-while-blocked: C++ has FullSystem vs SE mode distinction; hardware should have one behavior. | **Yes** — C++ code at [decode.cc:373-386](file:///home/cp/gem5/src/cpu/o3/decode.cc#L373-L386) branches on `FullSystem`. The SE-mode path (clearing pending block instead of asserting unblock) is a gem5 artifact for syscall emulation. | Added "HW recommendation" note to Section 5.3 step 1 recommending that hardware always assert `bc_decode_unblock_to_fetch[tid]` on squash-while-blocked (the FullSystem behavior), noting that the SE-mode path is a gem5 artifact. |
| R2-9 | GLM | `DecodeToFetchDelay` parameter is confusing if the backward bus is combinational in hardware. | **Yes** — The parameter exists in the table but is not applicable for hardware with combinational backward bus. This could confuse implementers. | Updated `DecodeToFetchDelay` description in Section 2 to explicitly state that it is not applicable for hardware with combinational backward bus, and is retained for gem5 cross-reference only. |
| R3-1 | GLM, MM | `Idle` stat increment discrepancy: C++ increments `stats.status[Idle]` whenever `insts_available == 0`, regardless of `decodeStatus[tid]`. | **Yes** — C++ code at [decode.cc:647](file:///home/cp/gem5/src/cpu/o3/decode.cc#L647) increments `Idle` stat when `insts_available == 0`, even if `decodeStatus[tid]` is `Running`. The spec incorrectly stated that Running increments the running-cycle stat when instructions are processed. | Updated Section 6 state table for `Idle` to accurately describe the C++ stat increment behavior and note it as a C++ stats quirk. |
| R3-2 | GLM | `wroteToTimeBuffer` not set in decode-initiated squash path. | **Yes** — C++ code at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366) writes to `toFetch->decodeInfo[tid]` but does not set `wroteToTimeBuffer`. A squash-only cycle will not signal CPU activity. | Added note to Section 7 documenting this C++ behavior and recommending that hardware implementations should set `wroteToTimeBuffer` on squash. Added checklist item in Section 12. |
| R3-3 | GLM, MM | `DecodeToFetchDelay` should be more prominently marked as "Omit in hardware." | **Yes** — The "retained for gem5 cross-reference only" language was ambiguous. | Updated `DecodeToFetchDelay` description in Section 2 to begin with "**Omit in hardware.**" |
| R3-4 | GLM, MM | `bc_rename_block`/`bc_rename_unblock` encoding not specified. | **Yes** — The spec recommended a single encoded signal but did not define the encoding. | Added recommended 2-bit encoding (`00`=no change, `01`=block, `10`=unblock, `11`=reserved) to Section 4.5 mutual exclusion note. Added checklist item in Section 12. |
| R3-5 | GLM, MM | Skid buffer HW implementation unspecified. | **Yes** — The spec described the skid buffer at a high level but did not specify the HW implementation. | Added implementation guidance to Section 5.6: register-based circular buffer with head/tail pointers and occupancy counter. Added checklist item in Section 12. |
| R3-6 | GLM, Kimi | `decodeQueue` SMT organization not specified. | **Yes** — The spec did not specify whether per-thread FIFOs or a shared FIFO with thread-ID tags should be used. | Added SMT organization note to Section 4.3: single shared FIFO with per-entry thread-ID tags is sufficient; per-thread FIFOs also valid. Added checklist item in Section 12. |
| R3-7 | GLM | Branch target adder pipelining impact on squash not documented. | **Yes** — The spec mentioned pipelining as an option but did not specify how it affects the squash mechanism. | Added "Pipelined adder impact on squash" note to Section 5.4 step 2e: one additional cycle of wrong-path instructions in `decodeQueue`, `doneSeqNum` must still correctly identify boundary, penalty increases by 1 cycle. Added checklist item in Section 12. |
| R3-8 | GLM, DS, MM | `dr_stall_cause` not marked as optional; unused encoding values undefined; consumer not specified; timing capture phase ambiguous. | **Yes** — Multiple review issues on this signal: (1) not marked optional in interface table; (2) values 5–7 undefined; (3) no consumer defined; (4) timing capture phase not specified. | Updated Section 4.6: marked as **Optional**, added values 5–7 as "reserved for future use," specified consumer as external PMU/debug scan chain, clarified timing capture from phase 3. Added checklist item in Section 12. |
| R3-9 | GLM | `fetchInstsValid()` guard condition not explicit in Unblocking path. | **Yes** — C++ code at [decode.cc:625](file:///home/cp/gem5/src/cpu/o3/decode.cc#L625) calls `skidInsert(tid)` only when `fetchInstsValid()` returns true. The spec described the behavior but not the guard. | Added explicit note about `fetchInstsValid()` guard to Section 5.6 skid buffer protocol table. Added checklist item in Section 12. |
| R3-10 | GLM | `inst->setPredTarg()` after mispredict not documented as HW-implicit. | **Yes** — C++ code at [decode.cc:741](file:///home/cp/gem5/src/cpu/o3/decode.cc#L741) updates the instruction's predicted target. In hardware, this is implicit via `bc_decode_next_pc`. | Added HW note to Section 5.4 step 2e explaining that `setPredTarg()` is software-only bookkeeping with no hardware equivalent. |
| R3-11 | GLM | `fd_fetch_fault`/`fd_fault_seqnum` should clarify they are HW additions, not dead gem5 field mappings. | **Yes** — The top-level spec notes the equivalent gem5 fields are dead code, but the block spec includes them as sideband signals without this clarification. | Added clarification note to Section 4.1 `fd_fetch_fault` description: these are hardware-friendly additions, not direct mappings of dead gem5 `FetchStruct` fields. |
| R3-12 | Kimi | `removeInstsUntil` hardware mapping could be more direct. | **Yes** — The spec described the hardware broadcast mechanism but could state it more directly. | Added explicit hardware mapping sentence to Section 5.5 step 6: `removeInstsUntil` is replaced by broadcasting squash signals to all downstream stages. |
| R3-13 | Kimi | `checkSignalsAndUpdate()` return value inline comment in pseudocode. | **Yes** — The `Squashing→Running` return `false` is non-obvious. | Added inline comment to Section 6.2 pseudocode explaining why `Squashing→Running` returns `false`. |
| R3-14 | Kimi | Cross-reference block/unblock mutual exclusion in Section 5.3. | **Yes** — Section 5.3 describes squash-while-blocked but does not reference the mutual exclusion logic in Section 5.6. | Added cross-reference to Section 5.6 in the Section 5.3 HW recommendation note. |
| R3-15 | MM | Branch target adder area estimate not provided. | **Yes** — The spec identified 8 parallel adders as a critical path concern but did not estimate area cost. | Added area estimate to Section 5.4 step 2e critical path note: ~200–400 gates per slot, 1,600–3,200 gates total at `decodeWidth = 8`. |
| R3-16 | MM | `SquashInfoWidth` vs `DynInstWidth` naming inconsistency for `bc_decode_squash_inst_to_fetch`. | **Yes** — The top-level spec uses `SquashInfoWidth` for squash-instruction signals; the block spec used `DynInstWidth`. The squash field set is narrower (seqNum + pc + tid). | Updated Section 4.6 to use `SquashInfoWidth` with a width note explaining the narrower field set. Added checklist item in Section 12. |
| R3-17 | GLM, MM | Thread arbitration during Unblocking not specified. | **Yes** — When multiple threads are Unblocking, the spec did not specify how `decodeWidth` bandwidth is shared. | Added "Unblocking thread priority" note to Section 9: Unblocking threads should receive priority to minimize Fetch block time. Added checklist item in Section 12. |
| R3-18 | MM | Thread teardown multi-cycle flushing protocol unspecified. | **Yes** — The spec mentioned the flush can be done in one or multiple cycles but did not specify the protocol for deeper pipelines. | Added flushing protocol guidance to Section 5.10: single-cycle parallel flush for `DecodeToRenameDelay ≤ 3`, pipelined over `DecodeToRenameDelay + 1` cycles for deeper pipelines. Added checklist item in Section 12. |
| R3-19 | MM | `drainSanityCheck()` HW equivalent unspecified. | **Yes** — C++ code at [decode.cc:225-231](file:///home/cp/gem5/src/cpu/o3/decode.cc#L225-L231) asserts both queues are empty during drain. | Added drain completion note to Section 5.10: `bc_decode_drained[MaxThreads]` output signal for CPU drain logic. Added checklist item in Section 12. |
| R3-20 | MM | `takeOverFrom()` HW equivalent unspecified. | **Yes** — C++ code at [decode.hh:133](file:///home/cp/gem5/src/cpu/o3/decode.hh#L133) calls `resetStage()` during thread migration. | Added thread migration note to Section 5.10: uses same `clearStates` flush protocol as teardown. Added checklist item in Section 12. |
| R3-21 | DS | Missing cross-reference to top-level spec's delay-slot dead-code note. | **Yes** — The top-level spec Section 2.4 has a note about delay-slot infrastructure being dead code; the block spec's Section 10 entries did not reference it. | Added "See also top-level spec Section 2.4 delay-slot dead-code note" to all three delay-slot entries in Section 10. |
| R4-1 | DS | `robSquashing` gem5 comment at [comm.hh:208](file:///home/cp/gem5/src/cpu/o3/comm.hh#L208) is incorrect — annotates `*F, D, R, I` but Fetch and Decode never read it. | **Yes** — The spec already states Decode does not consume `robSquashing` (Section 4.4), but did not note the incorrect gem5 comment. C++ code confirms only Rename ([rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366)) and IEW ([iew.cc:706](file:///home/cp/gem5/src/cpu/o3/iew.cc#L706), [iew.cc:741](file:///home/cp/gem5/src/cpu/o3/iew.cc#L741)) consume it. | Added C++ evidence to Section 4.4 noting the incorrect gem5 comment and providing the actual consumer references. |
| R4-2 | MM | `decodeInsts()` `break` after mispredict: remaining instructions in the current bundle are discarded, and `block(tid)` is NOT called because `squash()` already drains the queues. | **Yes** — C++ code at [decode.cc:716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L716) and [decode.cc:742](file:///home/cp/gem5/src/cpu/o3/decode.cc#L742) shows `break` after mispredict. `squash()` drains both `insts[tid]` and `skidBuffer[tid]` ([decode.cc:356-362](file:///home/cp/gem5/src/cpu/o3/decode.cc#L356-L362)), so the loop-exit check at [decode.cc:749](file:///home/cp/gem5/src/cpu/o3/decode.cc#L749) finds an empty queue and does not call `block(tid)`. The spec did not document this behavior. | Added "Mispredict `break` behavior" note to Section 5.4 after step 3, explaining that the loop breaks on mispredict, queues are drained by `squash()`, and `block(tid)` is not called. |
| R4-3 | DS, MM | `_to_fetch` suffix naming convention: several Decode-produced backward bus signals use `_to_fetch` suffix but are consumed by BAC only (not Fetch). | **Partially** — The top-level spec Section 3.2.1 uses `_to_fetch` for all Decode-to-frontend signals following the backward-bus routing convention. `bc_decode_branch_mispredict_to_fetch` and `bc_decode_branch_taken_to_fetch` are consumed by BAC only ([bac.cc:344-355](file:///home/cp/gem5/src/cpu/o3/bac.cc#L344-L355)). However, `bc_decode_done_seqnum_to_fetch` is consumed by **both BAC and Fetch** — BAC for BPU squash at [bac.cc:349](file:///home/cp/gem5/src/cpu/o3/bac.cc#L349), Fetch for `removeInstsUntil()` at [fetch.cc:959](file:///home/cp/gem5/src/cpu/o3/fetch.cc#L959). The original review claim that all three are "BAC only" was incorrect. The spec did not document this naming convention nuance. | Added "Naming convention note for `_to_fetch` suffix" to Section 4.6, clarifying that the suffix reflects bus routing (not the consumer), separating BAC-only signals from the shared signal, and noting that a hardware implementation may optionally use consumer-based names. Updated `bc_decode_done_seqnum_to_fetch` consumer column from "BAC" to "BAC, Fetch". |
| R4-4 | MM | Hardware resource estimates not provided — useful for initial hardware planning. | **Yes** — The spec provides critical path analysis for the branch target adder (Section 5.4 step 2e) but does not provide overall storage or combinational logic estimates. C++ code confirms the structural elements (skid buffer capacity, decodeQueue depth, per-thread state). | Added Section 5.11 "Hardware Resource Estimates" with storage resource table (~9,200–14,700 bits total, ≈1.1–1.8 KB) and combinational logic table (~3,500–5,200 gates total), based on typical parameters (`MaxWidth=8`, `MaxThreads=4`, `decodeWidth=8`). |
| R5-D1 | DS, GLM | `bc_decode_squash_inst_to_fetch` width: block spec uses `SquashInfoWidth`, top-level spec uses `DynInstWidth`. The block spec's width note claimed consistency with the top-level spec's `SquashInfoWidth` convention, but the top-level spec row for this signal explicitly shows `DynInstWidth`. | **Yes** — C++ code at [decode.cc:334](file:///home/cp/gem5/src/cpu/o3/decode.cc#L334) writes a full `DynInstPtr` to `DecodeComm.squashInst`, but BAC and Fetch only need `seqNum`, `pc`, and `tid` for redirect. The top-level spec Section 3.2.1 line 763 assigns `DynInstWidth`, while the `bc_squash_inst` signal in the same section (line 756) uses `SquashInfoWidth` with the note "Only minimal identification fields are needed." The narrower `SquashInfoWidth` is correct for hardware. Additionally, BAC does **not** read `bc_decode_squash_inst_to_fetch` directly — it uses `bc_decode_done_seqnum_to_fetch[tid]` and `bc_decode_next_pc[tid]` instead. | Updated the width note in Section 4.6 to acknowledge the top-level spec discrepancy and recommend the top-level spec be updated to `SquashInfoWidth` for consistency with the `bc_squash_inst` convention. Added consumer note clarifying that BAC does not read this signal directly. Updated the Section 12 checklist item to note the top-level spec discrepancy. |
| R5-I1 | DS, GLM | No hardware behavior specified for spurious `bc_rename_unblock` — C++ asserts `stalls[tid].rename` is true before clearing on unblock (`decode.cc:500`), but the spec does not specify hardware behavior for a spurious unblock (asserted when no stall is active). | **Yes** — C++ code at [decode.cc:499-501](file:///home/cp/gem5/src/cpu/o3/decode.cc#L499-L501) asserts `stalls[tid].rename` before clearing it on unblock. A spurious unblock is fatal in gem5 but should be a no-op in hardware. | Added "HW behavior for spurious unblock" note to Section 5.2 recommending that hardware treat a spurious unblock as a no-op. Added checklist item in Section 12. |
| R5-I3 | DS, GLM | `dr_stall_cause` placement in top-level spec is confusing — it appears in the "Decode section (consumed by Decode)" table but is actually produced by Decode. | **Yes** — The top-level spec Section 3.2.1 line 794 places `dr_stall_cause` in the "Decode section (consumed by Decode)" table, but the description correctly identifies it as "produced by Decode, not consumed for pipeline control." The table placement is misleading about signal direction. This is a top-level spec issue, but the block spec should note it to prevent confusion. | Added "Top-level spec placement note" to Section 4.6 `dr_stall_cause` description clarifying that the top-level spec places it in the "consumed by Decode" table but it is actually produced by Decode. |
| R6-1 | GLM | Section 6 has three representations of the state machine (diagram, transition table, pseudocode) but does not state which is authoritative. | **Yes** — All three representations cover the same logic but serve different purposes. Without an authoritative reference, any inconsistency between them would be ambiguous. | Added authoritative reference note at the top of Section 6 stating that the transition table (Section 6.1) is the authoritative reference; the diagram and pseudocode are supplementary. |
| R6-2 | GLM | `insts[tid]` per-thread input queue sizing not specified in Section 3 (Per-Thread State). Only mentioned in Section 5.11 resource estimates. | **Yes** — C++ code at [decode.cc:484-490](file:///home/cp/gem5/src/cpu/o3/decode.cc#L484-L490) shows `sortInsts()` pushes all fetched instructions into per-thread queues. Fetch can deliver up to `MaxWidth` instructions for a single thread, so `insts[tid]` must hold `MaxWidth` entries. | Added sizing note to the `insts[tid]` row in Section 3: "Must be sized for `MaxWidth` entries (not `decodeWidth`), since Fetch may deliver up to `MaxWidth` instructions for a single thread in one cycle." |
| R6-3 | GLM | `decodeQueue` write port arbitration granularity not explicitly stated — spec discusses strategy but does not clarify per-instruction vs. per-bundle. | **Yes** — C++ code at [decode.cc:696-700](file:///home/cp/gem5/src/cpu/o3/decode.cc#L696-L700) increments `toRenameIndex` per-instruction, making arbitration per-instruction. The spec's write port strategy discussion did not state this explicitly. | Added "per-instruction" clarification to Section 4.3 write port strategy: arbitration is per-instruction (matching C++ `toRenameIndex` behavior), not per-bundle. Added checklist item in Section 12. |
| R6-4 | GLM | Only one mispredict detected per thread per cycle — the `break` after first mispredict makes second detection impossible, but this is not explicitly stated. | **Yes** — C++ code at [decode.cc:716](file:///home/cp/gem5/src/cpu/o3/decode.cc#L716) and [decode.cc:742](file:///home/cp/gem5/src/cpu/o3/decode.cc#L742) shows `break` after first mispredict. `squash()` drains all younger instructions, making a second detection redundant. The spec documented the `break` behavior but did not explicitly state the single-mispredict-per-cycle implication. | Added "Single mispredict per cycle per thread" note to Section 5.4 after the mispredict break behavior note, explaining that only the first (lowest `seqNum`) mispredict triggers a squash. Added checklist item in Section 12. |
| R6-5 | GLM | Thread activation/deactivation during operation not specified — what happens if a thread is added to `activeThreads` while Decode is mid-cycle? | **Yes** — C++ code at [decode.cc:573-578](file:///home/cp/gem5/src/cpu/o3/decode.cc#L573-L578) iterates over `activeThreads` once per cycle. A thread added mid-cycle would not be processed until the next cycle. The spec did not document this. | Added "Thread activation mid-cycle" note to Section 9: threads added mid-cycle are processed starting the next cycle; hardware should sample the thread-active vector once at phase 1 and use that snapshot for the entire cycle. Added checklist item in Section 12. |
| R6-6 | GLM | `wroteToTimeBuffer` not set on decode-initiated squash — the recommendation to set it in hardware appears in Section 7 but not in the Section 8.1 timing table. | **Yes** — C++ code at [decode.cc:310-366](file:///home/cp/gem5/src/cpu/o3/decode.cc#L310-L366) confirms `wroteToTimeBuffer` is not set in the squash path. The spec Section 7 documents this as a recommendation, but the timing table in Section 8.1 does not mention it, making the recommendation less visible. | Added `wroteToTimeBuffer` on squash note to Section 8.1 after the timing constraints, noting that hardware should set the activity flag on decode-initiated squash and that this is a deviation from the C++ behavior. |
| R7-1 | DS, GLM, Kimi | `bc_decode_next_pc` consumer list: top-level spec Section 3.2.1 lists "BAC, Fetch, and Decode itself" as consumers, but Decode does not consume its own output. | **Yes** — C++ code at [decode.cc:322](file:///home/cp/gem5/src/cpu/o3/decode.cc#L322) writes `toFetch->decodeInfo[tid].nextPC` but Decode never reads it back. The `setPredTarg()` at [decode.cc:741](file:///home/cp/gem5/src/cpu/o3/decode.cc#L741) writes to the instruction object (SW-only), not the backward bus. The block spec already correctly lists "BAC, Fetch" as consumers. | Added consumer note to Section 4.6 `bc_decode_next_pc` row clarifying that Decode does not consume its own output and that the top-level spec's "Decode itself" entry is incorrect. |
| R7-2 | DS, GLM, Kimi | `wroteToTimeBuffer` squash recommendation appears in three places (Section 7, Section 8.1, Section 12) with full rationale repeated each time. | **Yes** — The same recommendation with full rationale is repeated in Section 7, Section 8.1, and Section 12. This creates maintenance risk if one is updated without the others. | Consolidated: Section 12 (checklist) is now the authoritative location with full rationale. Section 7 and Section 8.1 now contain brief notes with references to Section 12. |
| R7-3 | DS, GLM, Kimi | Branch target adder pipelining discussion is thorough but dense — a summary table comparing combinational vs. pipelined behavior would improve clarity. | **Yes** — The spec discusses combinational and pipelined adder behavior in Section 5.4 step 2e, including critical path analysis, pipelining impact on squash, and ISA-specific adder widths. A summary table would make the trade-offs clearer for hardware implementers. | Added "Summary: combinational vs. pipelined branch target adder" comparison table in Section 5.4 step 2e, covering detection timing, squash boundary, mispredict penalty, critical path concern, gate count, and recommendation. |
| R7-4 | DS | `decodeQueue` write port strategy recommendation is buried in text — option (a) is recommended but not prominently highlighted. | **Yes** — Section 4.3 discusses options (a) and (b) for the shared FIFO write port, with option (a) recommended at the end of the paragraph. The recommendation is not visually prominent. | Added bold "**Recommendation: use option (a)**" statement at the end of the write port strategy paragraph in Section 4.3. |
| R7-5 | DS, Kimi | Skid buffer interaction across phases (sortInsts → block → skidInsert) is explained in text but could benefit from a per-phase timing table. | **Yes** — The "Skid buffer while Blocked" paragraph in Section 5.6 explains the data flow in text, but a per-phase timing table (similar to Section 8.1) would make the phase ordering and data flow clearer for hardware implementers. | Added "Per-phase timing for skid buffer fill while Blocked" table in Section 5.6, showing the data flow from `fd_insts[]` → `insts[tid]` → `skidBuffer[tid]` across phases 2–4. |
