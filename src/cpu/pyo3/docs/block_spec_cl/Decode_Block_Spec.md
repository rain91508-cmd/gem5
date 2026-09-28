# Decode Block — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/decode.hh`, `src/cpu/o3/decode.cc`

---

## 1. Interfaces and Signals

### 1.1 Fetch → Decode: Per-Thread Availability + Data Interface

Internal Frontend interface. Fetch exposes per-thread instruction availability; Decode pulls instructions from a selected thread. Instructions arrive already pre-decoded (size, type, branch metadata).

**Availability signals (combinational, from Fetch's fetchQueue):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fd_tid_not_empty[MaxThreads]` | MaxThreads | Fetch → Decode | Per-thread: fetchQueue has ≥1 instruction available |
| `fd_tid_count[MaxThreads]` | log2(fetchQueueSize+1) × MaxThreads | Fetch → Decode | Per-thread: number of instructions available in fetchQueue |
| `fd_tid_not_full[MaxThreads]` | MaxThreads | Fetch → Decode | Per-thread: fetchQueue has room for more entries |

**Data interface (registered, 1-cycle, pull model):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fd_tid_sel` | log2(MaxThreads) | Decode → Fetch | Thread selected by Decode for this cycle's pull |
| `fd_tid_sel_valid` | 1 | Decode → Fetch | Decode is pulling instructions this cycle |
| `fd_valid[MaxWidth]` | MaxWidth | Fetch → Decode | Per-instruction valid signals (all from selected thread) |
| `fd_insts[MaxWidth]` | MaxWidth × DynInstWidth | Fetch → Decode | Dynamic instruction data |
| `fd_size` | log2(MaxWidth+1) | Fetch → Decode | Number of valid instructions |

> **Pull model:** Decode selects which thread to accept (`fd_tid_sel`). Fetch drains that thread's fetchQueue and presents the data on `fd_valid`/`fd_insts`. All instructions in one beat belong to the same thread — no sorting needed.

### 1.2 Decode → Rename: `decode_to_rename` Buffer Interface

> **[REVIEW 2026-07-05]** This section is pending rewrite to a flat single-tid push interface (`dr_push_valid`/`dr_push_tid`/`dr_push_insts[decodeWidth]`/`dr_push_count`) to align with Rename §1.1 (flat registered pipeline register, 1-cycle). The StorageManager per-thread linked-list buffer is replaced by Rename's `insts[tid]` queue. The per-thread status signals (`dr_tid_count`/`dr_tid_not_empty`/`dr_tid_not_full`) are eliminated; backpressure collapses to `bc_rename_block[tid]` only.

Frontend→Control boundary. A shared StorageManager-based buffer with per-thread linked lists (same pattern as fetchQueue). Decode pushes to the selected thread's tail; Rename pops from its thread's head.

**Data write port (from Decode):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dr_push_valid` | 1 | Decode → Buffer | Push valid this cycle |
| `dr_push_tid` | log2(MaxThreads) | Decode → Buffer | Thread to push instructions for |
| `dr_push_insts[decodeWidth]` | decodeWidth × DynInstWidth | Decode → Buffer | Decoded instruction data |
| `dr_push_count` | log2(decodeWidth+1) | Decode → Buffer | Number of instructions pushed |

**Data read port (for Rename):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dr_pop_tid[MaxThreads]` | MaxThreads | Rename → Buffer | Per-thread pop request |
| `dr_pop_insts[MaxThreads][renameWidth]` | MaxThreads × renameWidth × DynInstWidth | Buffer → Rename | Per-thread popped instruction data |
| `dr_pop_count[MaxThreads]` | log2(renameWidth+1) × MaxThreads | Buffer → Rename | Per-thread: number of instructions popped |

**Per-thread status (combinational, for both Decode and Rename):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dr_tid_count[MaxThreads]` | log2(decodeRenameBufSize+1) × MaxThreads | Buffer → Decode, Rename | Per-thread: number of entries in buffer |
| `dr_tid_not_empty[MaxThreads]` | MaxThreads | Buffer → Decode, Rename | Per-thread: buffer has ≥1 entry |
| `dr_tid_not_full[MaxThreads]` | MaxThreads | Buffer → Decode, Rename | Per-thread: buffer has room for more entries |

> **StorageManager design:** Shared SRAM pool with per-thread linked lists and soft quota (same pattern as fetchQueue, see [Fetch_Block_Spec.md](Fetch_Block_Spec.md) Section 2.3). Total depth: `decodeRenameBufSize × numThreads`. Soft quota: `decodeRenameBufSize` entries per thread.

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
| `dr_inst_flat_src_reg[MaxSrcRegs]` | RegIdWidth | Flattened architectural source register indices | (D) |
| `dr_inst_is_nop` | 1 | Instruction is a NOP | (D) |
| `dr_inst_is_branch` | 1 | Instruction is a branch | (D) |
| `dr_inst_is_call` | 1 | Call instruction | (F) |
| `dr_inst_is_return` | 1 | Return instruction | (F) |
| `dr_inst_is_uncond` | 1 | Unconditional branch | (F) |
| `dr_inst_branch_type` | BranchTypeWidth (3) | Branch type encoding | (F) |
| `dr_inst_can_issue` | 1 | Can issue immediately (numSrcRegs == 0) | (D) |

> **[REVIEW 2026-07-05]** The following fields are carried through as (F)-fields from the pyisa `staticInst` (not re-derived at Decode): `dr_inst_is_load`, `dr_inst_is_store`, `dr_inst_is_atomic`, `dr_inst_serialize_before`, `dr_inst_serialize_after`, `dr_inst_is_non_speculative`, `dr_inst_is_barrier`, `dr_inst_is_store_conditional`, `dr_inst_branch_confidence_high` (per-instruction, valid when `dr_inst_is_branch` and the branch is conditional). These are consumed by Rename but not listed individually in the (D)-field table above because Decode does not populate them.

> **Note:** `decodeTick` (gem5's `inst->decodeTick = curTick - inst->fetchTick`) is a software-only profiling field with no hardware equivalent. Omit in hardware.

### 1.4 Decode → Fetch: Internal Frontend Squash Signals (`decode_squash_to_fetch`)

Internal Frontend signals for early mispredict. These do NOT go through the backward control bus. Decode has `decode_squash_to_fetch` CallerIfcCL; Fetch has `decode_squash_to_fetch` CalleeIfcCL. FrontendCL wires: `s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_squash_valid` | 1 | Decode → Fetch | Early mispredict detected — redirect Fetch |
| `dec_squash_next_pc` | PCStateWidth | Decode → Fetch | Corrected PC from decode mispredict |
| `dec_squash_seqnum` | SeqNumWidth | Decode → Fetch | SeqNum of mispredicted instruction |
| `dec_squash_tid` | ThreadIdWidth | Decode → Fetch | Thread ID being squashed |

> **No block/unblock signals needed.** Backpressure is handled by the preload buffer's natural capacity — when the preload buffer for a thread is full, Fetch stops draining that thread's fetchQueue. The preload buffer exposes `preload_not_full[tid]` to Fetch.

### 1.5 Decode → BAC: Internal Frontend BPU Correction Signals

Internal Frontend signals for BPU correction on early mispredict. BAC consumes these to correct branch predictor state immediately (does not wait for IEW writeback).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_bpu_squash` | 1 | Decode → BAC | Decode-detected mispredict squash valid |
| `dec_bpu_tid` | ThreadIdWidth | Decode → BAC | Thread being squashed |
| `dec_bpu_branch_mispredict` | 1 | Decode → BAC | Corrective vs. simple squash |
| `dec_bpu_branch_taken` | 1 | Decode → BAC | Actual branch direction |
| `dec_bpu_bb_idx` | BasicBlockIdxWidth | Decode → BAC | `bb_idx` of decode-squashed branch |
| `dec_bpu_next_pc` | PCStateWidth | Decode → BAC | Corrected PC from decode mispredict |
| `dec_bpu_btb_miss` | — | — | **DELETED (2026-09-25)** — there is no decode-time BTB-miss signal (v2 delta §3.1: Case 3 is deferred to resolve). The BPU *derives* a direct conditional's BTB residency from its own row instead (BPredUnit v2 §3.5 condition 5b). **ADR-0048 ruling:** Decode keeps **install** authority and trains **nothing** — it can hold ground truth for a direct branch's *target* (the immediate) but never for a conditional's *direction*, which only the resolve supplies. Double-install is impossible because §3.6 reuses the allocated slot in place |

> **Note:** These are internal Frontend signals (not backward bus). Only one thread can squash per cycle. BPU correction uses `bb_idx` directly.

### 1.6 Backward Bus Signals Consumed by Decode

Signals from Rename and Commit that affect Decode behavior. These arrive via the backward control bus (Control → Frontend).

| Signal | Width | Source | Timing | Description |
|--------|-------|--------|--------|-------------|
| `renameInfo[tid].block` | 1 | Rename | Combinational (same-cycle) | Rename stall — Decode should not select this thread (**1-cycle pulse** on block transition) |
| `renameInfo[tid].unblock` | 1 | Rename | Combinational (same-cycle) | Rename unstall — Decode may resume selecting this thread (**1-cycle pulse** on unblock transition) |
| `commitInfo[tid].squash` | 1 | Commit | Combinational (same-cycle) | Pipeline squash from Commit |

> **Note:** Decode does NOT consume `robSquashing` — only Rename and IEW read it. Backpressure is no longer signaled via `dec_block_fetch`/`dec_unblock_fetch` — the preload buffer and decode-to-rename buffer handle backpressure through their natural capacity management.

---

## 2. Internal Data Structures

### 2.1 Preload Buffer (Shared StorageManager)

Replaces the gem5 `insts[tid]` and `skidBuffer[tid]` with a single unified buffer using the same StorageManager pattern as fetchQueue (see [Fetch_Block_Spec.md](Fetch_Block_Spec.md) Section 2.3).

Shared DynInst FIFO pool with per-thread linked lists. All threads share a common SRAM pool with dynamic capacity sharing (soft quota). Each thread has its own head/tail/count for independent FIFO ordering.

- **Total depth:** `preloadBufSize × numThreads` (shared pool)
- **Soft quota:** `preloadBufSize` entries per thread (may exceed if other threads are below quota)
- **Payload:** DynInst fields (same as fetchQueue)
- **Operations:**
  - `push_tail(tid, inst)`: Append DynInst at thread's tail (O(1)) — from Fetch pull
  - `pop_head(tid)`: Remove oldest DynInst from thread's head (O(1)) — to Decode processing
  - `flush_all(tid)`: Clear all entries for thread on squash — set `head/tail = INVALID`, `count = 0`, background FSM clears valid bits
- **Status signals:**
  - `preload_not_empty[tid]`: Per-thread has ≥1 entry (for Decode thread selection)
  - `preload_count[tid]`: Per-thread occupancy (for Decode thread selection balance)
  - `preload_not_full[tid]`: Per-thread has room (for Fetch backpressure)

> **Role:** The preload buffer is the staging area between Fetch and Decode processing. It can be bypassed (instructions flow directly from Fetch to Decode in the same cycle) or used as a true staging buffer that cuts the path from the Fetch interface to Decode logic. When Decode selects a thread, it pops instructions from the preload buffer and processes them in the same cycle.

### 2.2 Decode-to-Rename Buffer (Shared StorageManager)

Same StorageManager pattern as preload buffer. Decode pushes decoded instructions; Rename pops them.

- **Total depth:** `decodeRenameBufSize × numThreads` (shared pool)
- **Soft quota:** `decodeRenameBufSize` entries per thread
- **Operations:**
  - `push_tail(tid, inst)`: From Decode
  - `pop_head(tid)`: From Rename
  - `flush_all(tid)`: On squash
- **Status signals:**
  - `dr_tid_not_empty[tid]`: Per-thread has ≥1 entry (for Rename)
  - `dr_tid_count[tid]`: Per-thread occupancy (for Decode thread selection balance and Rename)
  - `dr_tid_not_full[tid]`: Per-thread has room (for Decode push decision)

### 2.3 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `decodeStatus[tid]` | 2-bit enum | FSM state (3 states: Running, Idle, Squashing — see Section 6) |
| `stalls[tid].rename` | 1 | Rename backpressure active (from `bc_rename_block`) |

### 2.4 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `rr_ptr` | log2(MaxThreads) | Round-robin arbitration pointer for thread selection |
| `wroteToTimeBuffer` | 1 | Activity flag: Decode produced output or drove signals this cycle |

---

## 3. Functionalities

### 3.1 Thread Selection (`selectThread`)

**Description:** Select which thread to decode this cycle using round-robin arbitration with decode-to-rename buffer balance check. Decode processes exactly one thread per cycle — all `decodeWidth` slots go to the selected thread.

**Trigger:** Start of decode phase (phase 3).

**Input data:** `fd_tid_not_empty[tid]`, `dr_tid_not_full[tid]`, `dr_tid_count[tid]`, `bc_rename_block[tid]`, `bc_rename_unblock[tid]`, `rr_ptr`.

**Output data:** `fd_tid_sel`, `fd_tid_sel_valid`.

**Pseudo code:**
```
selectThread():
    // Update stall state from backward bus
    for tid in 0..MaxThreads-1:
        if bc_rename_block[tid]:   stalls[tid].rename = true
        if bc_rename_unblock[tid]: stalls[tid].rename = false

    // Round-robin with balance check
    start = rr_ptr
    for i in 0..MaxThreads-1:
        tid = (start + i) % MaxThreads
        // Thread eligible: has data, rename not stalled, decode-to-rename not full
        if fd_tid_not_empty[tid]
           && !stalls[tid].rename
           && dr_tid_not_full[tid]:
            fd_tid_sel = tid
            fd_tid_sel_valid = 1
            rr_ptr = (tid + 1) % MaxThreads   // advance for next cycle
            return tid

    // No eligible thread
    fd_tid_sel_valid = 0
    return -1
```

> **Balance consideration:** Threads with fewer entries in the decode-to-rename buffer (`dr_tid_count[tid]` is lower) are naturally preferred because `dr_tid_not_full[tid]` is more likely to be true. For finer-grained balance, the arbiter can skip threads whose `dr_tid_count[tid]` exceeds a threshold (e.g., skip if `dr_tid_count[tid] > decodeRenameBufSize / 2`).

### 3.2 Instruction Accept + Process (`decodeInsts`)

**Description:** Pull instructions from the selected thread's preload buffer (or directly from Fetch), populate (D) fields from the instruction encoding, perform early mispredict check, and push to the decode-to-rename buffer. All in the same cycle.

**Trigger:** `selectThread()` returned a valid tid.

**Input data:** `fd_valid[]`, `fd_insts[]` from Fetch (for selected thread), or `preloadBuffer[tid]` head entries.

**Output data:** Decoded instructions pushed to `decode_to_rename` buffer.

**Pseudo code:**
```
decodeInsts(tid):
    count = 0

    // Source: preload buffer head entries (may include data from this cycle's Fetch pull)
    while count < decodeWidth && preloadBuffer[tid].count > 0:
        inst = preloadBuffer[tid].pop_head()

        // Skip squashed instructions
        if inst.isSquashed(): continue

        // Populate (D) fields from instruction encoding
        inst.opClass       = decode_opClass(machInst)
        inst.numSrcRegs    = decode_numSrcRegs(machInst)
        inst.numDestRegs   = decode_numDestRegs(machInst)
        inst.flatDestReg[] = decode_destRegIdx(machInst)
        inst.isNop         = (inst.opClass == No_OpClass)
        inst.canIssue      = (inst.numSrcRegs == 0)

        // Early mispredict check (Section 3.3)
        if checkEarlyMispredict(inst, tid): break

        // Push to decode-to-rename buffer
        decodeToRenameBuf.push_tail(tid, inst)
        count++
```

> **True-NOP elimination — see ADR 0012:** a true NOP (IntAlu/IntMult/IntDiv ∧
> `num_dests==0` ∧ no fault ∧ ¬serialize_after ∧ ¬is_branch ∧ ¬is_return) is
> pushed to the decode→rename buffer with `dr_valid=False` (`decode_cl.py:1978-2015`),
> so Rename skips the slot and the instruction is never renamed / ROB-inserted /
> dispatched. The ADR records the cross-block seqnum-gap invariants this
> relaxation relies on.

> **Same-cycle accept + process:** Instructions pulled from Fetch this cycle are pushed to the preload buffer first, then immediately popped by `decodeInsts()`. The preload buffer can be bypassed (combinational path) for the selected thread — instructions flow directly from Fetch through decode logic to the decode-to-rename buffer without intermediate register staging.

### 3.3 Early Mispredict Detection

**Description:** For direct PC-relative branches, compute the actual branch target and compare against the predicted target. On mismatch, squash Fetch and correct BPU internally within Frontend. Also detect control-miss (non-control instruction predicted as taken).

**Trigger:** During `decodeInsts()`, for each instruction after populating (D) fields.

**Input data:** Current instruction's `isDirectCtrl`, `isUncondCtrl`, `readPredTaken`, `readPredTarg`, `pc`, encoded branch offset.

**Output data:** Internal Frontend squash signals to Fetch and BPU correction signals to BAC.

**Pseudo code:**
```
checkEarlyMispredict(inst, tid):
    // Case 1: Control miss — predicted taken but not a control instruction
    if inst.readPredTaken && !inst.isControl:
        corrected_pc = inst.pc + inst.size    // fallthrough
        initiateDecodeSquash(inst, tid, corrected_pc)
        return true

    // Case 2: Direct branch mispredict
    if inst.isDirectCtrl && (inst.isUncondCtrl || inst.readPredTaken):
        actual_target = inst.pc + sign_extend(inst.branch_offset)  // branch target adder
        if actual_target != inst.readPredTarg:
            initiateDecodeSquash(inst, tid, actual_target)
            return true

    return false
```

**`initiateDecodeSquash(inst, tid, corrected_pc)`:**
```
    // Signal Fetch via decode_squash_to_fetch (internal Frontend)
    dec_squash_valid = 1
    dec_squash_next_pc = corrected_pc
    dec_squash_seqnum = inst.seqNum
    dec_squash_tid = tid

    // Signal BAC for BPU correction (internal Frontend)
    dec_bpu_squash = 1
    dec_bpu_tid = tid
    dec_bpu_branch_mispredict = 1
    dec_bpu_branch_taken = inst.readPredTaken || inst.isUncondCtrl
    dec_bpu_bb_idx = inst.bb_idx
    dec_bpu_next_pc = corrected_pc
    // dec_bpu_btb_miss DELETED (2026-09-25): no decode-time BTB-miss signal.

    // Thread state
    decodeStatus[tid] = Squashing

    // Flush preload buffer for this thread
    preloadBuffer.flush_all(tid)

    // Flush decode-to-rename buffer entries for this thread
    decodeToRenameBuf.flush_all(tid)
```

> **Why no backward bus broadcast?** The mispredicted branch is still in Decode — it has not reached Rename yet. All younger wrong-path instructions are still in the Frontend (fetchQueue, preload buffer). No wrong-path instructions exist in Rename/ROB/IEW, so there is nothing for Rename or Commit to squash.

> **Single mispredict per cycle per thread:** On mispredict, `decodeInsts()` breaks out of the instruction loop immediately. Only the first (lowest seqNum) mispredict is detected per thread per cycle.

> **Branch target adder:** A dedicated hardware adder computes `PC + sign_extended_immediate`. For `decodeWidth ≥ 8`, gate the adder with `isDirectCtrl` to reduce active adder count to 1–2 per cycle. For high-frequency targets, consider pipelining the adder at the cost of 1 additional cycle of mispredict detection latency.

### 3.4 Squash-from-Commit Processing

**Description:** When `bc_commit_squash[tid]` is asserted, Decode enters Squashing state for that thread.

**Trigger:** `bc_commit_squash[tid]` from backward bus.

**Input data:** `bc_commit_squash[tid]`.

**Output data:** `decodeStatus[tid] = Squashing`, preload buffer and decode-to-rename buffer flushed for tid.

**Pseudo code:**
```
squashFromCommit(tid):
    decodeStatus[tid] = Squashing
    preloadBuffer.flush_all(tid)
    decodeToRenameBuf.flush_all(tid)
```

> **Squash priority:** When both `bc_commit_squash[tid]` and a decode-initiated mispredict are detected in the same cycle, the commit squash takes priority.

### 3.5 Micro-Op and Serialization Pass-Through

**Description:** Decode does not perform micro-op expansion (happens in Fetch) or serialization handling (happens in Rename). Both pass through unchanged.

- **Micro-ops:** Each micro-op is an independent `DynInst` with its own `seqNum`, indistinguishable from non-micro-op instructions.
- **Serialization:** `SerializeBefore`/`SerializeAfter` flags are ISA-level immutable properties. Rename detects them and handles serialization. A `SerializeBefore` instruction causes Rename to assert `bc_rename_block`, which prevents Decode from selecting that thread.

---

## 4. Timing

### 4.1 Per-Cycle Phase Ordering

| Phase | Action | Signals Read | Signals Written |
|-------|--------|-------------|-----------------|
| 1. Reset | Clear `wroteToTimeBuffer` | — | — |
| 2. Fetch pull | If thread selected, pull instructions from Fetch into preload buffer | `fd_tid_not_empty[]`, `dr_tid_not_full[]` | `fd_tid_sel`, `fd_tid_sel_valid`, preload buffer write |
| 3. Thread selection + decode | `selectThread()` + `decodeInsts(tid)` — select thread, process instructions | `bc_commit_squash[]`, `bc_rename_block[]`, `bc_rename_unblock[]`, preload buffer, decode-to-rename buffer status | `decodeStatus[]`, decode-to-rename buffer write, `dec_squash_*`, `dec_bpu_*` |
| 4. Status update | `updateStatus()` — global Active/Inactive | `decodeStatus[]` | Global `_status` |
| 5. Activity check | If `wroteToTimeBuffer`, notify CPU | `wroteToTimeBuffer` | — |

### 4.2 Pipeline Latency Summary

| Path | Latency | Notes |
|------|---------|-------|
| Fetch → Decode (preload buffer) | 0 cycles (bypass) or 1 cycle (staged) | Preload buffer can be bypassed or used as staging register |
| Decode → Rename (decode-to-rename buffer) | 1 cycle (registered pipeline register, per Rename §1.1) | Rename reads directly from buffer head |
| Rename → Decode (block/unblock) | Combinational (same-cycle) | Per top-level spec timing recommendation |
| Commit → Decode (squash) | Combinational (same-cycle) | Per top-level spec timing recommendation |
| Decode → Fetch (squash/redirect) | Combinational (same-cycle) | Internal Frontend signal via `decode_squash_to_fetch` |
| Decode → BAC (BPU correction) | Combinational (same-cycle) | Internal Frontend signal |

### 4.3 Early Mispredict Recovery Timeline

```
Cycle N (phase 3):   Detect mispredict during decodeInsts()
                     Drive dec_squash_* and dec_bpu_* signals (combinational)
                     Fetch and BAC see signals same cycle
                     Set decodeStatus[tid] = Squashing
                     Flush preload buffer and decode-to-rename buffer for tid

Cycle N+1:           decodeStatus[tid] = Running (if no commit squash, no rename stall)
                     Fetch resumes from corrected PC
                     BAC resumes generateFetchTargets() from corrected PC

Cycle N+1+FetchLatency:
                     First instructions from corrected PC arrive in fetchQueue
                     → available for Decode selection
```

**Total mispredict penalty:** 1 cycle of Squashing + fetch latency until corrected-path instructions are available.

---

## 5. Major Data Flows

### 5.1 Normal Decode Flow

```
Fetch (fetchQueue) → fd_tid_not_empty[] → Decode selectThread()
    ↓ (pull selected thread)
Preload buffer (bypass or staged) → decodeInsts()
    ↓ populate (D) fields, early mispredict check
Decode-to-rename buffer → Rename (pop_head)
```

### 5.2 Early Mispredict Flow

```
Decode detects direct PC-relative branch target mismatch
    → dec_squash_* (internal Frontend signal to Fetch via decode_squash_to_fetch)
    → dec_bpu_* (internal Frontend signal to BAC for BPU correction)
    → Fetch: doSquash(corrected_pc) on next cycle
    → BAC: squashBpuHistories() + bpu.squash() + redirect
    → Decode: flush preload buffer + decode-to-rename buffer for tid
    → No backward bus broadcast needed
```

### 5.3 Backpressure Flow

```
Rename stalls → bc_rename_block[tid] → Decode
    → Decode skips this thread in selectThread()
    → Preload buffer for tid accumulates instructions from Fetch
    → When preload buffer full: Fetch stops draining that thread's fetchQueue
      (natural backpressure via preload_not_full[tid])

Rename unstalls → bc_rename_unblock[tid] → Decode
    → Decode may select this thread again in selectThread()
    → Preload buffer drains naturally as Decode processes the thread
```

### 5.4 Commit Squash Flow

```
Commit squash → bc_commit_squash[tid] → Decode
    → decodeStatus[tid] = Squashing
    → Flush preload buffer and decode-to-rename buffer for tid
    → Next cycle: Running (if rename not stalled)
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread Decode FSM (3 States)

```
   ┌─────────┐    squash from     ┌───────────┐
   │ Running  │───Commit or──────→│ Squashing │
   │  / Idle  │   decode mispr    └───────────┘
   └─────────┘                         │
        ▲                              │ next cycle
        │                              ▼
        └────────────────────── ┌─────────┐
                                 │ Running │
                                 └─────────┘
```

### 6.2 State Descriptions

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal decode. Eligible for thread selection. Preload buffer may have instructions. |
| `Idle` | 1 | No instructions to process. Functionally identical to `Running` — same code path. Distinction for statistics tracking only. |
| `Squashing` | 2 | Thread is squashing. Buffers flushed. Not eligible for thread selection. |

> **No Blocked/Unblocking states needed.** When Rename stalls for a thread, Decode simply skips that thread in `selectThread()`. The preload buffer naturally absorbs instructions from Fetch. No separate skid buffer or block/unblock protocol is required.

### 6.3 State Transition Table

| Current State | Condition | Next State | Actions |
|---------------|-----------|------------|---------|
| Running/Idle | `bc_commit_squash[tid]` | Squashing | `squashFromCommit(tid)` — flush preload buffer and decode-to-rename buffer |
| Running/Idle | Early mispredict detected | Squashing | `initiateDecodeSquash()` — drive internal Frontend squash + BPU correction signals, flush buffers |
| Running/Idle | No squash, eligible for selection | Running | `selectThread()` + `decodeInsts(tid)` |
| Running/Idle | No squash, not selected | Running | No work this cycle for this thread |
| Squashing | Next cycle | Running | Resume normal operation (may be immediately skipped by `selectThread()` if rename stall persists) |

> **Transition priority:** Commit squash > decode-initiated mispredict > normal decode.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `decodeWidth` | 8 | Max instructions decoded per cycle (all from one thread) |
| `renameWidth` | 8 | Max instructions sent to Rename per cycle |
| `MaxWidth` | 8 | Maximum instructions per cycle (pipeline width). `decodeWidth ≤ MaxWidth`. |
| `MaxThreads` | 1 | Maximum hardware threads |
| `preloadBufSize` | 16 | Per-thread soft quota for preload buffer (shared pool: `preloadBufSize × numThreads`) |
| `decodeRenameBufSize` | 16 | Per-thread soft quota for decode-to-rename buffer (shared pool: `decodeRenameBufSize × numThreads`) |
| `fetchQueueSize` | 16 | Per-thread soft quota for Fetch's fetchQueue (see [Fetch_Block_Spec.md](Fetch_Block_Spec.md)) |
