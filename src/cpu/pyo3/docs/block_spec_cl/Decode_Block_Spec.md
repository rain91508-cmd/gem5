# Decode Block — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/decode.hh`, `src/cpu/o3/decode.cc`

---

## 1. Interfaces and Signals

### 1.1 Fetch → Decode: `fetch_to_decode` (Registered, 1-cycle)

Internal Frontend interface. Instructions arrive from Fetch already pre-decoded (size, type, branch metadata).

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `fd_insts[MaxWidth]` | MaxWidth × DynInstWidth | Dynamic instruction data |
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions (derivable from `fd_valid[]` popcount) |

### 1.2 Decode → Rename: `decode_to_rename` (Registered, 1-cycle)

Frontend→Control boundary interface. Fully decoded instructions with register indices and opClass populated.

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `dr_insts[MaxWidth]` | MaxWidth × DynInstWidth | Dynamic instruction data |
| `dr_size` | log2(MaxWidth+1) | Number of valid instructions (derivable from `dr_valid[]` popcount) |

### 1.3 DynInst Fields at the Decode→Rename Boundary

Per-instruction field bundle. Fields marked (F) are set by Fetch; fields marked (D) are set by Decode. Decode does not add new fields — it populates (D) fields from the instruction encoding and forwards all (F) fields unchanged.

| Signal | Width | Description | Set by |
|--------|-------|-------------|--------|
| `dr_inst_seqnum` | SeqNumWidth (≥48) | Global instruction sequence number | (F) |
| `dr_inst_tid` | ThreadIdWidth | Thread ID | (F) |
| `dr_inst_pc` | AddrWidth | Instruction PC address | (F) |
| `dr_inst_pred_pc` | AddrWidth | Predicted next PC | (F) |
| `dr_inst_pred_taken` | 1 | Branch predicted taken | (F) |
| `dr_inst_fault` | FaultWidth (8–16) | Fault encountered during fetch/translation | (F) |
| `dr_inst_size` | InstSizeWidth (8) | Instruction byte size | (F) |
| `dr_inst_fetch_tick` | TickWidth | Cycle timestamp when fetched | (F) |
| `dr_inst_is_macroop` | 1 | Part of a macro-op sequence | (F) |
| `dr_inst_static_opcode` | OpcodeWidth (16–32) | Decoded static instruction / opcode | (D) |
| `dr_inst_op_class` | 4 | Operation class for FU selection | (D) |
| `dr_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers | (D) |
| `dr_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | (D) |
| `dr_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Flattened architectural dest register indices | (D) |
| `dr_inst_is_nop` | 1 | Instruction is a NOP | (D) |
| `dr_inst_is_branch` | 1 | Instruction is a branch | (D) |
| `dr_inst_is_call` | 1 | Call instruction | (D) |
| `dr_inst_is_return` | 1 | Return instruction | (D) |
| `dr_inst_is_uncond` | 1 | Unconditional branch | (D) |
| `dr_inst_branch_type` | BranchTypeWidth (3) | Branch type encoding | (D) |
| `dr_inst_can_issue` | 1 | Can issue immediately (numSrcRegs == 0) | (D) |

> **Note:** `decodeTick` (gem5's `inst->decodeTick = curTick - inst->fetchTick`) is a software-only profiling field with no hardware equivalent. Omit in hardware.

### 1.4 Decode → Fetch: Internal Frontend Squash/Backpressure Signals

Internal Frontend signals for early mispredict and backpressure. These do NOT go through the backward control bus.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_squash_valid[MaxThreads]` | MaxThreads | Decode → Fetch | Early mispredict detected — redirect Fetch |
| `dec_squash_next_pc[MaxThreads]` | PCStateWidth | Decode → Fetch | Corrected PC from decode mispredict |
| `dec_squash_seqnum[MaxThreads]` | SeqNumWidth | Decode → Fetch | SeqNum of mispredicted instruction |
| `dec_block_fetch[MaxThreads]` | MaxThreads | Decode → Fetch | Stop draining fetchQueue (Rename stall) |
| `dec_unblock_fetch[MaxThreads]` | MaxThreads | Decode → Fetch | Resume draining fetchQueue |

> **Block/unblock encoding:** Prefer a 2-bit encoded signal: `00` = no change, `01` = block, `10` = unblock, `11` = reserved. This avoids simultaneous block+unblock on the same thread.

### 1.5 Decode → BAC: Internal Frontend BPU Correction Signals

Internal Frontend signals for BPU correction on early mispredict. BAC consumes these to correct branch predictor state immediately (does not wait for IEW writeback).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_bpu_mispredict[MaxThreads]` | MaxThreads | Decode → BAC | Branch mispredict detected at Decode |
| `dec_bpu_branch_taken[MaxThreads]` | MaxThreads | Decode → BAC | Branch actually taken (direct branch resolved) |
| `dec_bpu_done_seqnum[MaxThreads]` | SeqNumWidth | Decode → BAC | SeqNum of mispredicted instruction (BPU squash point) |
| `dec_bpu_redirect_pc[MaxThreads]` | PCStateWidth | Decode → BAC | Corrected target PC for BAC redirect |

> **Note:** These signals replace the gem5 backward bus signals `bc_decode_branch_mispredict_to_fetch`, `bc_decode_branch_taken_to_fetch`, `bc_decode_done_seqnum_to_fetch`, and `bc_decode_next_pc` (BAC consumer). Since both Decode and BAC are now in the Frontend, these are internal Frontend signals, not backward bus signals.

### 1.6 Backward Bus Signals Consumed by Decode

Signals from Rename and Commit that affect Decode behavior. These arrive via the backward control bus (Control → Frontend).

| Signal | Width | Source | Timing | Description |
|--------|-------|--------|--------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Rename | Combinational (same-cycle) | Rename stall — Decode must absorb instructions |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Rename | Combinational (same-cycle) | Rename unstall — Decode may resume forwarding |
| `bc_commit_squash[MaxThreads]` | MaxThreads | Commit | Combinational (same-cycle) | Pipeline squash from Commit |

> **Note:** Decode does NOT consume `robSquashing` — only Rename and IEW read it.

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `decodeStatus[tid]` | 3-bit enum | FSM state (5 states, see Section 6) |
| `stalls[tid].rename` | 1 | Rename backpressure active |
| `insts[tid]` | FIFO ≤ MaxWidth entries | Per-thread instruction queue from current cycle's `fetch_to_decode`. Populated by `sortInsts()`. Sized for `MaxWidth` (not `decodeWidth`) because Fetch may deliver up to `MaxWidth` instructions for a single thread. |
| `skidBuffer[tid]` | FIFO ≤ SkidBufferMax entries | Overflow buffer for instructions that cannot be forwarded due to downstream stall. Drained during Unblocking. |
| `skidBufferEmpty[tid]` | 1 | Skid buffer is empty |

### 2.2 Skid Buffer

The skid buffer absorbs instructions when Rename stalls. It is a register-based circular buffer with the following properties:

- **Depth:** `SkidBufferMax = (FetchToDecodeDelay + 1) × decodeWidth`. Derivation: when Decode asserts `dec_block_fetch[tid]`, Fetch stops sending, but instructions already in the `fetch_to_decode` pipeline registers continue to arrive. The TimeBuffer has `FetchToDecodeDelay + 1` slots, each carrying up to `decodeWidth` instructions. In the worst case, all slots contain valid instructions for the blocked thread.
- **Purpose:** When Rename asserts `bc_rename_block`, Decode cannot forward instructions. Incoming instructions from Fetch are absorbed into the skid buffer. When Rename unstalls (`bc_rename_unblock`), the skid buffer is drained first before new instructions are forwarded.
- **Squash behavior:** On squash (from Commit or internal early mispredict), the skid buffer is flushed entirely.
- **Implementation:** Single write port (from `skidInsert`), single read port (to Rename during Unblocking). Head/tail pointers and occupancy counter (`log2(SkidBufferMax + 1)` bits).

### 2.3 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `toRenameIndex` | log2(MaxWidth+1) | Global instruction slot counter for `decode_to_rename` output. Shared across all threads — total instructions forwarded per cycle cannot exceed `decodeWidth`. |
| `wroteToTimeBuffer` | 1 | Activity flag: Decode produced output or drove backward signals this cycle |

---

## 3. Functionalities

### 3.1 Instruction Sorting (`sortInsts`)

**Description:** Partition incoming `fd_insts[]` into per-thread `insts[tid]` queues based on each instruction's `tid` field. Executed at the start of each cycle before signal processing.

**Trigger:** Start of cycle (phase 2).

**Input data:** `fd_valid[]`, `fd_insts[]` from `fetch_to_decode`.

**Output data:** Per-thread `insts[tid]` queues populated.

**Pseudo code:**
```
for i in 0..MaxWidth-1:
    if fd_valid[i]:
        tid = fd_insts[i].tid
        insts[tid].push(fd_insts[i])
```

### 3.2 Stall Signal Processing (`readStallSignals`)

**Description:** Read backward bus signals from Rename each cycle. Update per-thread stall state.

**Trigger:** Start of signal processing (phase 3).

**Input data:** `bc_rename_block[tid]`, `bc_rename_unblock[tid]`.

**Output data:** `stalls[tid].rename` updated.

**Pseudo code:**
```
if bc_rename_block[tid]:
    stalls[tid].rename = true
if bc_rename_unblock[tid]:
    stalls[tid].rename = false
```

> **Mutual exclusion:** `bc_rename_block` and `bc_rename_unblock` must not be simultaneously asserted for the same thread. Spurious unblock (when `stalls[tid].rename == false`) is a no-op in hardware.

### 3.3 Instruction Forwarding (`decodeInsts`)

**Description:** Forward instructions from `insts[tid]` (or `skidBuffer[tid]` if Unblocking) to `decode_to_rename`, up to `decodeWidth` per cycle globally. For each instruction, populate (D) fields from the instruction encoding.

**Trigger:** `decodeStatus[tid] == Running` or `Unblocking`, and instructions available.

**Input data:** `insts[tid]` (Running) or `skidBuffer[tid]` (Unblocking).

**Output data:** `dr_valid[]`, `dr_insts[]` on `decode_to_rename`.

**Pseudo code:**
```
source = (decodeStatus[tid] == Unblocking) ? skidBuffer[tid] : insts[tid]

while toRenameIndex < decodeWidth && !source.empty:
    inst = source.pop()

    // Skip squashed instructions
    if inst.isSquashed(): continue

    // Populate (D) fields from instruction encoding
    inst.opClass      = decode_opClass(machInst)
    inst.numSrcRegs   = decode_numSrcRegs(machInst)
    inst.numDestRegs  = decode_numDestRegs(machInst)
    inst.flatDestReg[] = decode_destRegIdx(machInst)
    inst.isNop        = (inst.opClass == No_OpClass)
    inst.canIssue     = (inst.numSrcRegs == 0)

    // Forward to rename
    dr_valid[toRenameIndex] = 1
    dr_insts[toRenameIndex] = inst
    toRenameIndex++

    // Early mispredict check (Section 3.4)
    if checkEarlyMispredict(inst, tid): break
```

> **SMT bandwidth:** `decodeWidth` is a global budget shared across all threads. The `toRenameIndex` counter is shared — total instructions forwarded per cycle across all threads cannot exceed `decodeWidth`. Use round-robin arbitration across active threads for fair sharing.

### 3.4 Early Mispredict Detection

**Description:** For direct PC-relative branches, compute the actual branch target and compare against the predicted target. On mismatch, squash Fetch and correct BPU internally within Frontend. Also detect control-miss (non-control instruction predicted as taken).

**Trigger:** During `decodeInsts()`, for each instruction after forwarding.

**Input data:** Current instruction's `isDirectCtrl`, `isUncondCtrl`, `readPredTaken`, `readPredTarg`, `pc`, encoded branch offset.

**Output data:** Internal Frontend squash signals to Fetch and BPU correction signals to BAC.

**Pseudo code:**
```
checkEarlyMispredict(inst, tid):
    // Case 1: Control miss — predicted taken but not a control instruction
    if inst.readPredTaken && !inst.isControl:
        corrected_pc = inst.pc + inst.size    // fallthrough
        initiateDecodeSquash(inst, tid, corrected_pc, control_miss=true)
        return true

    // Case 2: Direct branch mispredict
    if inst.isDirectCtrl && (inst.isUncondCtrl || inst.readPredTaken):
        actual_target = inst.pc + sign_extend(inst.branch_offset)  // branch target adder
        if actual_target != inst.readPredTarg:
            initiateDecodeSquash(inst, tid, actual_target, control_miss=false)
            return true

    return false
```

**`initiateDecodeSquash(inst, tid, corrected_pc, control_miss)`:**
```
    // Signal Fetch (internal Frontend)
    dec_squash_valid[tid] = 1
    dec_squash_next_pc[tid] = corrected_pc
    dec_squash_seqnum[tid] = inst.seqNum

    // Signal BAC for BPU correction (internal Frontend)
    dec_bpu_mispredict[tid] = 1
    dec_bpu_branch_taken[tid] = inst.readPredTaken || inst.isUncondCtrl
    dec_bpu_done_seqnum[tid] = inst.seqNum
    dec_bpu_redirect_pc[tid] = corrected_pc

    // Clear backpressure if Blocked/Unblocking
    if decodeStatus[tid] in {Blocked, Unblocking}:
        dec_unblock_fetch[tid] = 1

    // Thread state
    decodeStatus[tid] = Squashing

    // Mark younger instructions in current bundle as squashed
    for younger_inst in insts[tid] where younger_inst.seqNum > inst.seqNum:
        younger_inst.setSquashed()

    // Drain queues
    insts[tid].clear()
    skidBuffer[tid].clear()
```

> **Why no backward bus broadcast?** The mispredicted branch is still in Decode — it has not reached Rename yet. All younger wrong-path instructions are still in the Fetch→Decode pipeline (fetchQueue, insts, skid buffer). No wrong-path instructions exist in Rename/ROB/IEW, so there is nothing for Rename or Commit to squash. BPU correction is handled internally within Frontend via Decode→BAC signals.

> **Single mispredict per cycle per thread:** On mispredict, `decodeInsts()` breaks out of the instruction loop immediately. Only the first (lowest seqNum) mispredict is detected per thread per cycle. Younger mispredicts are discarded by the queue drain.

> **Branch target adder:** A dedicated hardware adder computes `PC + sign_extended_immediate`. For `decodeWidth ≥ 8`, gate the adder with `isDirectCtrl` to reduce active adder count to 1–2 per cycle. For high-frequency targets, consider pipelining the adder at the cost of 1 additional cycle of mispredict detection latency.

### 3.5 Squash-from-Commit Processing

**Description:** When `bc_commit_squash[tid]` is asserted, Decode enters Squashing state for that thread.

**Trigger:** `bc_commit_squash[tid]` from backward bus.

**Input data:** `bc_commit_squash[tid]`.

**Output data:** `dec_unblock_fetch[tid]` (if was Blocked/Unblocking), `decodeStatus[tid] = Squashing`.

**Pseudo code:**
```
squashFromCommit(tid):
    // Clear backpressure if Blocked/Unblocking
    if decodeStatus[tid] in {Blocked, Unblocking}:
        dec_unblock_fetch[tid] = 1

    decodeStatus[tid] = Squashing

    // Mark all instructions in current bundle for this thread as squashed
    for inst in insts[tid]:
        inst.setSquashed()

    // Drain queues
    insts[tid].clear()
    skidBuffer[tid].clear()
```

> **Squash priority:** When both `bc_commit_squash[tid]` and a decode-initiated mispredict are detected in the same cycle, the commit squash takes priority. Evaluation order: (1) commit squash, (2) rename stall, (3) decode mispredict.

### 3.6 Backpressure Management (Skid Buffer Protocol)

**Description:** When Rename stalls, absorb excess instructions into the skid buffer and signal Fetch to stop sending. When Rename unstalls, drain the skid buffer before forwarding new instructions.

**Trigger:** `bc_rename_block[tid]` or `bc_rename_unblock[tid]` from backward bus.

**Input data:** `bc_rename_block[tid]`, `bc_rename_unblock[tid]`, `insts[tid]`, `skidBuffer[tid]`.

**Output data:** `dec_block_fetch[tid]`, `dec_unblock_fetch[tid]`, `skidBuffer[tid]` updated.

**Pseudo code:**
```
block(tid):
    // Move all remaining insts[tid] to skid buffer
    while !insts[tid].empty:
        skidBuffer[tid].push(insts[tid].pop())
    // Signal Fetch to stop (unless unblock already pending)
    if !dec_unblock_fetch[tid]:
        dec_block_fetch[tid] = 1
    else:
        dec_unblock_fetch[tid] = 0   // clear pending unblock instead

unblock(tid):
    if skidBuffer[tid].empty:
        dec_unblock_fetch[tid] = 1
        decodeStatus[tid] = Running
    else:
        decodeStatus[tid] = Unblocking
```

**Skid buffer while Blocked:** Each cycle, `sortInsts()` populates `insts[tid]` with new Fetch arrivals, then `block(tid)` moves them to `skidBuffer[tid]`. No instructions are lost.

**Skid buffer while Unblocking:** Instructions are drained from `skidBuffer[tid]` (up to `decodeWidth`). New Fetch arrivals are also moved to `skidBuffer[tid]` via `skidInsert()`. When skid buffer empties, assert `dec_unblock_fetch[tid]` and transition to `Running`.

> **Block/unblock mutual exclusion:** When `block(tid)` transitions to Blocked, if a pending `dec_unblock_fetch[tid]` is already set, clear the unblock instead of asserting block. This prevents simultaneous block+unblock on the same cycle.

### 3.7 Micro-Op and Serialization Pass-Through

**Description:** Decode does not perform micro-op expansion (happens in Fetch) or serialization handling (happens in Rename). Both pass through unchanged.

- **Micro-ops:** Each micro-op is an independent `DynInst` with its own `seqNum`, indistinguishable from non-micro-op instructions. The `fd_inst_is_macroop` flag passes through unchanged.
- **Serialization:** `SerializeBefore`/`SerializeAfter` flags are ISA-level immutable properties. Rename detects them and handles serialization logic. Decode does not inspect or modify them. A `SerializeBefore` instruction causes Rename to assert `bc_rename_block`, which stalls Decode via the normal backpressure path.

---

## 4. Timing

### 4.1 Per-Cycle Phase Ordering

| Phase | Action | Signals Read | Signals Written |
|-------|--------|-------------|-----------------|
| 1. Reset | Clear `wroteToTimeBuffer`, `toRenameIndex` | — | — |
| 2. Input sort | `sortInsts()` — partition `fetch_to_decode` into per-thread `insts[tid]` | `fd_valid[]`, `fd_insts[]` | `insts[tid]` |
| 3. Signal check (per thread) | `checkSignalsAndUpdate(tid)` — read backward bus, update state machine | `bc_commit_squash[tid]`, `bc_rename_block[tid]`, `bc_rename_unblock[tid]` | `dec_block_fetch[tid]`, `dec_unblock_fetch[tid]`, `decodeStatus[tid]` |
| 4. Decode (per thread) | `decodeInsts(tid)` — forward or stall | `decodeStatus[tid]`, `insts[tid]`, `skidBuffer[tid]` | `dr_valid[]`, `dr_insts[]`, `dec_squash_*`, `dec_bpu_*` |
| 5. Status update | `updateStatus()` — global Active/Inactive | `decodeStatus[]` | Global `_status` |
| 6. Activity check | If `wroteToTimeBuffer`, notify CPU | `wroteToTimeBuffer` | — |

> **Ordering constraint:** `checkSignalsAndUpdate(tid)` runs before `decodeInsts(tid)` for each thread. When a stall is detected, `block(tid)` (which calls `skidInsert(tid)`) executes before `decode()` inspects the thread state. By the time `decode()` sees `Blocked`, the skid buffer has already absorbed the current cycle's instructions.

### 4.2 Pipeline Latency Summary

| Path | Latency | Notes |
|------|---------|-------|
| Fetch → Decode | `FetchToDecodeDelay` cycles (registered) | Forward pipeline register |
| Decode → Rename | `DecodeToRenameDelay` cycles (registered) | Forward pipeline register |
| Rename → Decode (block/unblock) | Combinational (same-cycle) | Per top-level spec timing recommendation |
| Commit → Decode (squash) | Combinational (same-cycle) | Per top-level spec timing recommendation |
| Decode → Fetch (squash/redirect) | Combinational (same-cycle) | Internal Frontend signal |
| Decode → BAC (BPU correction) | Combinational (same-cycle) | Internal Frontend signal |

### 4.3 Early Mispredict Recovery Timeline

```
Cycle N (phase 4):   Detect mispredict during decodeInsts()
                     Drive dec_squash_* and dec_bpu_* signals (combinational)
                     Fetch and BAC see signals same cycle
                     Set decodeStatus[tid] = Squashing
                     Drain insts[tid] and skidBuffer[tid]

Cycle N+1:           decodeStatus[tid] = Running (if no commit squash, no rename stall)
                     Fetch resumes from corrected PC
                     BAC resumes generateFetchTargets() from corrected PC

Cycle N+1+FetchToDecodeDelay:
                     First instructions from corrected PC arrive at Decode
```

**Total mispredict penalty:** 1 cycle of Squashing + `FetchToDecodeDelay` cycles of fetch bubble.

---

## 5. Major Data Flows

### 5.1 Normal Decode Flow

```
Fetch → fetch_to_decode (registered) → sortInsts() → insts[tid]
    ↓
decodeInsts(): populate (D) fields, forward to decode_to_rename
    ↓
decode_to_rename (registered) → Rename
```

### 5.2 Early Mispredict Flow

```
Decode detects direct PC-relative branch target mismatch
    → dec_squash_*[tid] = 1 (internal Frontend signal to Fetch)
    → dec_bpu_*[tid] = 1 (internal Frontend signal to BAC for BPU correction)
    → Fetch: doSquash(corrected_pc) on next cycle
    → BAC: squashBpuHistories() + bpu.squash() + redirect
    → Decode: drain insts[tid] and skidBuffer[tid]
    → No backward bus broadcast needed
```

### 5.3 Backpressure Flow

```
Rename stalls → bc_rename_block[tid] → Decode
    → block(tid): absorb insts[tid] into skidBuffer[tid]
    → dec_block_fetch[tid] = 1 → Fetch stops draining fetchQueue

Rename unstalls → bc_rename_unblock[tid] → Decode
    → Unblocking: drain skidBuffer[tid] first (up to decodeWidth/cycle)
    → When skidBuffer empty: dec_unblock_fetch[tid] = 1 → Fetch resumes
    → Transition to Running
```

### 5.4 Commit Squash Flow

```
Commit squash → bc_commit_squash[tid] → Decode
    → If Blocked/Unblocking: dec_unblock_fetch[tid] = 1
    → decodeStatus[tid] = Squashing
    → Flush insts[tid] and skidBuffer[tid]
    → Next cycle: Running (or Blocked if rename stall persists)
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread Decode FSM (5 States)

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

### 6.2 State Descriptions

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal decode. Consuming from `insts[tid]`. Forwarding up to `decodeWidth` instructions to Rename. Early mispredict detection active. |
| `Idle` | 1 | No instructions to process. Functionally identical to `Running` — same code path. Distinction exists for statistics tracking only. |
| `Squashing` | 2 | Thread is squashing. All queues drained. No instruction processing. |
| `Blocked` | 3 | Rename backpressure active. Instructions accumulating in skid buffer. No forwarding. |
| `Unblocking` | 4 | Draining skid buffer. New Fetch arrivals also go to skid buffer. When skid empty, assert unblock and transition to `Running`. |

### 6.3 State Transition Table

| Current State | Condition | Next State | Actions |
|---------------|-----------|------------|---------|
| Running/Idle | `bc_commit_squash[tid]` | Squashing | `squashFromCommit(tid)` — drain queues, signal Fetch unblock if was Blocked/Unblocking |
| Running/Idle | `stalls[tid].rename` (set by `bc_rename_block[tid]`) | Blocked | `block(tid)` — move insts to skid, assert `dec_block_fetch[tid]` (unless `dec_unblock_fetch[tid]` pending, then clear unblock) |
| Running/Idle | Early mispredict detected | Squashing | `initiateDecodeSquash()` — drive internal Frontend squash + BPU correction signals, drain queues |
| Running/Idle | No stall, has instructions | Running | `decodeInsts(tid)` — forward to Rename |
| Running/Idle | No stall, no instructions | Running | No work this cycle |
| Blocked | `bc_commit_squash[tid]` | Squashing | Assert `dec_unblock_fetch[tid]`, drain queues |
| Blocked | `!stalls[tid].rename` (cleared by `bc_rename_unblock[tid]`) | Unblocking | `unblock(tid)` — if skid buffer empty, immediately assert `dec_unblock_fetch[tid]` and transition to `Running` |
| Blocked | `stalls[tid].rename` still set | Blocked | Stay blocked; `skidInsert(tid)` moves new arrivals to skid buffer |
| Unblocking | `bc_commit_squash[tid]` | Squashing | Assert `dec_unblock_fetch[tid]`, drain queues |
| Unblocking | Skid buffer empty | Running | Assert `dec_unblock_fetch[tid]` |
| Unblocking | Skid buffer not empty | Unblocking | Drain from skid (up to `decodeWidth`), buffer new Fetch arrivals via `skidInsert(tid)` |
| Squashing | `bc_commit_squash[tid]` deasserted, `!stalls[tid].rename` | Running | Resume normal operation |
| Squashing | `bc_commit_squash[tid]` deasserted, `stalls[tid].rename` still set | Blocked | Direct transition — `checkStall(tid)` returns true before `Squashing→Running` check is reached |
| Squashing | `bc_commit_squash[tid]` still set | Squashing | Stay squashing |

> **Transition priority:** (1) commit squash, (2) rename stall, (3) was Blocked → Unblocking, (4) was Squashing → Running. A commit squash always takes priority over a stall condition or a pending unblock.

### 6.4 `checkSignalsAndUpdate` Logic

```
readStallSignals(tid)                      // update stalls[tid].rename

if bc_commit_squash[tid]:
    squashFromCommit(tid)
    return true                            // status changed

if checkStall(tid):
    return block(tid)                      // may change status; calls skidInsert

if decodeStatus[tid] == Blocked:
    decodeStatus[tid] = Unblocking
    unblock(tid)                           // attempt immediate unblock
    return true

if decodeStatus[tid] == Squashing:
    decodeStatus[tid] = Running
    return false                           // no status change affecting global

return false                               // no change
```

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `decodeWidth` | 8 | Max instructions decoded per cycle (global budget across all threads) |
| `MaxWidth` | 8 | Maximum instructions per cycle (pipeline width). `decodeWidth ≤ MaxWidth`. |
| `MaxThreads` | 1 | Maximum hardware threads |
| `SkidBufferMax` | 2 × decodeWidth | Per-thread skid buffer depth. Computed as `(FetchToDecodeDelay + 1) × decodeWidth`. |
| `FetchToDecodeDelay` | 1 | Pipeline register delay from Fetch to Decode (cycles) |
| `DecodeToRenameDelay` | 1 | Pipeline register delay from Decode to Rename (cycles) |
| `DecodeQueueDepth` | 2 | Depth of Decode-to-Rename pipeline register FIFO. `DecodeToRenameDelay + 1`. |
| `commitToDecodeDelay` | 0 | Combinational (same-cycle) per top-level spec |
| `renameToDecodeDelay` | 0 | Combinational (same-cycle) per top-level spec |
