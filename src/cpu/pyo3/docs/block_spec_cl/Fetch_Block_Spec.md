# Fetch Block — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/fetch.hh`, `src/cpu/o3/fetch.cc`

---

## 1. Interfaces and Signals

### 1.1 FTQ → Fetch: `ftq_to_fetch` (Combinational)

Provides the current fetch target (PC range, predicted target, branch metadata) from the FTQ head entry. Fetch uses this to determine which instructions to extract and when to transition between fetch targets.

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_head_entry` | FetchTarget struct | Head fetch target: `ft_seqnum`, `start_pc`, `end_pc`, `pred_target`, `is_branch`, `branch_taken`, `bb_idx`, `bpu_history_valid` |
| `ftq_head_valid` | 1 | Head entry is valid and ready for consumption |
| `ftq_entry_count` | log2(FTQSize+1) | Number of valid entries for the active thread |
| `ftq_empty[MaxThreads]` | MaxThreads | Per-thread FTQ is empty |
| `ftq_head_ready[MaxThreads]` | MaxThreads | Per-thread head entry ready for consumption. Primary gating signal |

### 1.2 Fetch → FTQ: Dequeue Control (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `pop_head_req_valid` | 1 | Request to pop the head entry |
| `pop_head_req_tid` | ThreadIdWidth | Thread ID |
| `pop_head_resp_valid` | 1 | Pop completed this cycle |
| `pop_head_resp_success` | 1 | Pop succeeded (1) or failed (0) |
| `pop_head_resp_fail_reason` | 2 | 0: bpu_history_valid still set; 1: FTQ locked |
| `ftq_invalidate[MaxThreads]` | MaxThreads | Invalidate FTQ for this thread. Asserted by `bacResteer()` |

### 1.3 Fetch → Decode: `fetch_to_decode` (Registered, 1-cycle)

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals |
| `fd_insts[MaxWidth]` | DynInstWidth | Dynamic instruction data (see Section 1.4) |
| `fd_size` | log2(MaxWidth+1) | Number of valid instructions (optional — derivable from `fd_valid[]` popcount) |

### 1.4 Fetch → Decode: `fd_insts` DynInst Fields

| Signal | Width | Description |
|--------|-------|-------------|
| `fd_inst_seqnum` | SeqNumWidth (≥48) | Global instruction sequence number |
| `fd_inst_tid` | ThreadIdWidth | Thread ID |
| `fd_inst_pc` | AddrWidth | Instruction PC address |
| `fd_inst_pred_pc` | AddrWidth | Predicted next PC |
| `fd_inst_static_opcode` | OpcodeWidth (16–32) | Decoded static instruction / opcode |
| `fd_inst_op_class` | 4 | Operation class for FU selection |
| `fd_inst_num_srcs` | log2(MaxSrcRegs+1) | Number of source registers |
| `fd_inst_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `fd_inst_src_reg_idx[MaxSrcRegs]` | RegIdWidth (12–16) | Architectural source register indices |
| `fd_inst_dest_reg_idx[MaxDestRegs]` | RegIdWidth | Architectural destination register indices |
| `fd_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Flattened architectural dest register indices |
| `fd_inst_is_nop` | 1 | Instruction is a NOP |
| `fd_inst_is_macroop` | 1 | Part of a macro-op sequence |
| `fd_inst_fault` | FaultWidth (8–16) | Fault encountered during fetch/translation (`NoFault` for normal) |
| `fd_inst_not_an_inst` | 1 | Fault-carrying NOP, not a real instruction |
| `fd_inst_is_delayed_commit` | 1 | Delayed commit semantics (gates interrupt handling) |
| `fd_inst_is_last_microop` | 1 | Last micro-op of a macro-op sequence |
| `fd_inst_micro_pc` | MicroPCWidth (8) | Micro-op PC within macro-op sequence |
| `fd_inst_pred_targ` | AddrWidth | Predicted target address (set on fault-carrying NOPs) |
| `fd_inst_is_branch` | 1 | Instruction is a branch |
| `fd_inst_pred_taken` | 1 | Branch predicted taken |

### 1.5 Fetch ↔ ITLB

**Fetch → ITLB (request):**

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_req_valid` | 1 | Translation request valid |
| `itlb_req_vaddr` | AddrWidth | Virtual address to translate |
| `itlb_req_tid` | ThreadIdWidth | Thread ID |
| `itlb_req_mode` | 2 | Access mode (Execute=0) |

**ITLB → Fetch (response):**

| Signal | Width | Description |
|--------|-------|-------------|
| `itlb_resp_valid` | 1 | Translation complete |
| `itlb_resp_paddr` | AddrWidth | Translated physical address |
| `itlb_resp_fault` | FaultWidth | Translation fault (if any) |
| `itlb_resp_ready` | 1 | Fetch ready to accept response (optional, for clock gating) |

### 1.6 Fetch ↔ I-Cache

**Fetch → I-Cache (request):**

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_req_valid` | 1 | Cache request valid |
| `icache_req_ready` | 1 | Cache ready to accept (0 = NACK, save retry) |
| `icache_req_paddr` | AddrWidth | Physical address (post-ITLB) |
| `icache_req_tid` | ThreadIdWidth | Thread ID |

**I-Cache → Fetch (response):**

| Signal | Width | Description |
|--------|-------|-------------|
| `icache_resp_valid` | 1 | Cache line data valid |
| `icache_resp_ready` | 1 | Fetch ready to accept data |
| `icache_resp_data` | CacheLineWidth | Cache line data |
| `icache_resp_retry` | 1 | Cache NACK — retry later |

Valid/Ready handshake:

| `icache_req_valid` | `icache_req_ready` | Action |
|:---:|:---:|--------|
| 1 | 1 | Request accepted → `IcacheWaitResponse` |
| 1 | 0 | NACK → save `retryPkt[tid]`, `cacheBlocked[tid]=1`, `IcacheWaitRetry` |
| 0 | X | No request |

| `icache_resp_valid` | `icache_resp_ready` | Action |
|:---:|:---:|--------|
| 1 | 1 | Data accepted → copy to `fetchBuffer[tid]` |
| 1 | 0 | Fetch cannot accept → silently discard stale response |
| 0 | X | No response |

### 1.7 Fetch → BAC: `bac_resteer` (Registered, 1-cycle)

Redirects BAC to a new PC on misprediction or FTQ mismatch. Also invalidates the FTQ. Uses acknowledgment to prevent multiple outstanding resteers per thread.

| Signal | Width | Description |
|--------|-------|-------------|
| `bac_resteer_req_valid` | 1 | Resteer request valid |
| `bac_resteer_req_pc` | PCStateWidth | New PC to redirect to |
| `bac_resteer_req_tid` | ThreadIdWidth | Thread being resteered |
| `bac_resteer_req_invalidate_ftq` | 1 | Also invalidate the FTQ |
| `bac_resteer_ack` | 1 | BAC acknowledgment |

Fetch tracks `resteering[tid]` flag: set on `bac_resteer_req_valid`, cleared on `bac_resteer_ack`. While set, no new resteer for same thread.

### 1.8 Fetch → BAC: `updatePC` (Combinational, same-cycle)

Queries BAC for the predicted next PC on each extracted instruction. BAC returns whether the branch is predicted taken and the target PC. Combinational within the Fetch stage boundary.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `updatepc_inst` | OpcodeWidth | Fetch → BAC | Current instruction's static opcode and PC |
| `updatepc_pred_taken` | 1 | BAC → Fetch | Branch predicted taken |
| `updatepc_next_pc` | PCStateWidth | BAC → Fetch | Predicted next PC (valid when `updatepc_pred_taken`) |

### 1.9 Fetch → BAC: `updatePreDecode` (Combinational, same-cycle)

Reconciles pre-decoded instruction type with BPU prediction. BAC may clear the FTQ entry's `bb_idx`, request a squash + new prediction, or allocate a new `bb_idx` for a BTB-miss branch. Called after `updatePC` within F5 stage.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `upd_predec_bb_idx` | BasicBlockIdxWidth | Fetch → BAC | `bb_idx` from current FTQ head entry |
| `upd_predec_branch_type` | BranchTypeWidth | Fetch → BAC | Pre-decoded branch type |
| `upd_predec_is_branch` | 1 | Fetch → BAC | Pre-decoded instruction is a branch |
| `upd_predec_pc` | AddrWidth | Fetch → BAC | PC of the pre-decoded instruction |
| `upd_predec_ftq_cleared` | 1 | BAC → Fetch | FTQ entry's `bb_idx` cleared (Cases 1, 4) |
| `upd_predec_squash_required` | 1 | BAC → Fetch | `squashBpuHistories()` + FTQ lock required (Cases 2, 3) |
| `upd_predec_new_bb_idx` | BasicBlockIdxWidth | BAC → Fetch | New `bb_idx` allocated by `predict()` (Cases 2–4) |
| `upd_predec_pred_taken` | 1 | BAC → Fetch | New prediction result (Cases 2–4) |
| `upd_predec_pred_target` | AddrWidth | BAC → Fetch | New predicted target (Cases 2–4) |

### 1.10 Backward Bus Signals Consumed by Fetch

Squash, redirect, and stall signals from Commit and Decode. Commit squashes carry the corrected PC and latest seqNum; Decode squashes carry the mispredicted instruction and corrected PC. Drain and interrupt signals provide flow control.

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Commit | Corrected next PC after squash |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Commit | Squash-causing instruction |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Commit | Mispredicting branch instruction |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Commit | Latest retired/squashed seqNum |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Commit | Branch actually taken |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Commit | Interrupt pending (FullSystem only) |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Commit | Clear interrupt (FullSystem only) |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Commit | Trap pending |
| `bc_decode_squash_to_fetch[MaxThreads]` | MaxThreads | Decode | Decode-detected squash |
| `bc_decode_squash_inst_to_fetch[MaxThreads]` | DynInstWidth | Decode | Decode squash-causing instruction |
| `bc_decode_done_seqnum_to_fetch[MaxThreads]` | SeqNumWidth | Decode | SeqNum of decode-squashed instruction |
| `bc_decode_next_pc[MaxThreads]` | PCStateWidth | Decode | Corrected PC from decode mispredict |
| `bc_decode_block_to_fetch[MaxThreads]` | MaxThreads | Decode | Stop draining fetchQueue |
| `bc_decode_unblock_to_fetch[MaxThreads]` | MaxThreads | Decode | Resume draining fetchQueue |

Same-cycle signals (no pipeline register):

| Signal | Source | Description |
|--------|--------|-------------|
| `drainStall(tid)` | Commit | Sets `stalls[tid].drain` immediately |
| `drainResume()` | Commit | Clears `stalls[tid].drain` for all threads |
| `wakeFromQuiesce(tid)` | CPU | Sets `fetchStatus[tid] = Running` |

IEW→Fetch (SMT policy only):

| Signal | Width | Description |
|--------|-------|-------------|
| `iewInfo[tid].iqCount` | — | IQ occupancy for `IQCount` SMT policy |
| `iewInfo[tid].ldstqCount` | — | LSQ occupancy for `LSQCount` SMT policy |

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `fetchStatus[tid]` | 4-bit enum | FSM state (11 states, see Section 6) |
| `pc[tid]` | PCStateWidth | Current PC |
| `fetchOffset[tid]` | AddrWidth | Byte offset from PC to next decoder byte (persistent across cycles) |
| `fetchBuffer[tid]` | CacheLineWidth bytes | Per-thread instruction byte buffer (full cache line) |
| `fetchBufferPC[tid]` | AddrWidth | Aligned PC of the buffered cache line |
| `fetchBufferValid[tid]` | 1 | Whether `fetchBuffer[tid]` contains valid data |
| `cacheLineValid[tid]` | 1 | Full cache line buffer valid (for full-line buffering) |
| `cacheLinePC[tid]` | AddrWidth | PC of the cached line (for segment matching) |
| `fetchQueue[tid]` | DynInst FIFO | Per-thread decoded instruction buffer (depth = `fetchQueueSize`) |
| `cacheBlocked[tid]` | 1 | Per-thread I-cache miss outstanding flag |
| `memReq[tid]` | ReqIdWidth | Outstanding I-cache request ID (for stale response detection) |
| `retryPkt[tid]` | PacketWidth | Per-thread saved I-cache retry packet |
| `macroop[tid]` | MacroopIdWidth | Current macro-op being expanded (0 if none) |
| `delayedCommit[tid]` | 1 | Prevents interrupt handling during micro-op sequences |
| `resteering[tid]` | 1 | Outstanding `bac_resteer` awaiting acknowledgment |
| `fault_pending_valid[tid]` | 1 | Deferred translation fault waiting |
| `fault_pending_data[tid]` | FaultDataWidth | Fault and request data for deferred injection |
| `stalls[tid].decode` | 1 | Decode backpressure active |
| `stalls[tid].drain` | 1 | Drain stall active |
| `issuePipelinedIfetch[tid]` | 1 | Pipelined I-cache prefetch requested this cycle |

### 2.2 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `instSeqNum` | SeqNumWidth (≥48) | Global instruction sequence counter (monotonically increasing, SMT-shared) |
| `numInst` | log2(MaxWidth+1) | Instructions fetched this cycle (shared budget across threads) |
| `wroteToTimeBuffer` | 1 | Activity flag: instructions were fetched or drained |
| `interruptPending` | 1 | Interrupt pending (FullSystem only) |
| `globalStatus` | 1 | Active/Inactive (any thread in Running, Squashing, or IcacheAccessComplete) |

### 2.3 DynInst Pool

Globally shared fixed-size instruction buffer pool with credit-based allocation.

- Pool size ≥ `fetchQueueSize × numThreads + MaxWidth`
- Per-thread credit counter: allocation decrements credit, recycle (squash/commit) increments credit
- Allocation: free-list head pop (combinational)
- Deallocation: free-list push

### 2.4 SMT Priority Arbiter

| Policy | Arbiter Type | Backward Bus Dependency |
|--------|-------------|------------------------|
| `RoundRobin` (default) | Rotating priority pointer | None |
| `IQCount` | Min-value comparator | `iewInfo[tid].iqCount` |
| `LSQCount` | Min-value comparator | `iewInfo[tid].ldstqCount` |

### 2.5 Decoder Interface

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `dec_bytes_in` | Input | `instSize × 8` | Raw instruction bytes from fetch buffer |
| `dec_bytes_valid` | Input | 1 | Input bytes are valid |
| `dec_pc` | Input | AddrWidth | Current PC |
| `dec_inst_ready` | Output | 1 | Complete instruction decoded |
| `dec_need_more_bytes` | Output | 1 | More bytes needed |
| `dec_op_class` | Output | 4 | Operation class |
| `dec_num_src_regs` | Output | 3 | Number of source registers |
| `dec_num_dest_regs` | Output | 3 | Number of destination registers |
| `dec_src_reg_idx[0..3]` | Output | 6 each | Architectural source register indices |
| `dec_dest_reg_idx[0..3]` | Output | 6 each | Architectural destination register indices |

---

## 3. Functionalities

### 3.1 FTQ Consumption and Fetch Target Processing

**Description:** Consume FTQ entries to obtain fetch targets (start PC, end PC, predicted target, bb_idx). Primary gating signal is `ftq_head_ready[tid]`.

**Trigger:** `fetchStatus[tid] == Running || IcacheAccessComplete` and `ftq_head_ready[tid] == 1`.

**Input data:** `ftq_head_entry` from FTQ.

**Output data:** `curFT` (current fetch target pointer), `fetchAddr`.

**Pseudo code:**
```
if !ftq_head_ready[tid]:
    fetchStatus[tid] = FtqWait
    return

curFT = ftq_head_entry

// Range check
if !curFT.inRange(pc[tid].instAddr()):
    bacResteer(pc[tid], tid)
    fetchStatus[tid] = FtqWait
    return

// Fetch target exhausted → pop and reload
if curFT.hasExceeded(pc[tid].instAddr()):
    if num_ft < maxFTPerCycle && num_taken < maxTakenPredPerCycle:
        resp = popHead(tid)
        if !resp.success:
            mispredict = true
            bacResteer(pc[tid], tid)
            return
        curFT = readHead(tid)    // 1-cycle SRAM bubble if non-empty
```

### 3.2 I-Cache Access

**Description:** Access I-cache to fetch instruction bytes. Uses per-thread `cacheBlocked[tid]` flag and full cache line buffering.

**Trigger:** `fetchBufferValid[tid] == 0` or `fetchBufferPC[tid] != fetchBufferBlockPC` during fetch loop.

**Input data:** Aligned fetch address (`fetchBufferAlignPC(vaddr)`).

**Output data:** `fetchBuffer[tid]` populated with cache line data, `fetchBufferValid[tid] = 1`.

**Pseudo code:**
```
fetchCacheLine(tid):
    if cacheBlocked[tid]: return
    if fault_pending_valid[tid]: return   // fault injection has priority

    fetchBufferPC[tid] = aligned_addr
    fetchBufferValid[tid] = false
    memReq[tid] = new_request(aligned_addr, INST_FETCH)

    // ITLB translate
    itlb_req_valid = 1
    itlb_req_vaddr = aligned_addr
    fetchStatus[tid] = ItlbWait

finishTranslation(tid, fault, paddr):
    // Three-way stale check
    if fetchStatus[tid] != ItlbWait: discard; return
    if req != memReq[tid]: discard; return
    if req.vaddr != memReq[tid].vaddr: discard; return

    if fault != NoFault:
        if fetchQueue[tid].size < fetchQueueSize && numInst < fetchWidth:
            buildInst(tid, NOP, fault=fault)
            fetchStatus[tid] = TrapPending
        else:
            fault_pending_valid[tid] = 1
            fault_pending_data[tid] = {fault, req}
        return

    if !isMemAddr(paddr):
        fetchStatus[tid] = NoGoodAddr
        return

    // Send I-cache request
    if icache_req_ready:
        fetchStatus[tid] = IcacheWaitResponse
    else:
        retryPkt[tid] = pkt
        cacheBlocked[tid] = 1
        fetchStatus[tid] = IcacheWaitRetry

processCacheCompletion(tid, pkt):
    // Stale response discard
    if fetchStatus[tid] != IcacheWaitResponse: discard; return
    if pkt.req != memReq[tid]: discard; return

    fetchBuffer[tid] = pkt.data
    fetchBufferValid[tid] = 1
    if checkStall(tid):
        fetchStatus[tid] = Blocked
    else:
        fetchStatus[tid] = IcacheAccessComplete
```

### 3.3 Pre-Decode and Instruction Extraction

**Description:** Extract instructions from fetch buffer, feed bytes to decoder, create DynInst entries, push to fetchQueue.

**Trigger:** `fetchStatus[tid] == Running` and `fetchBufferValid[tid] == 1`.

**Input data:** `fetchBuffer[tid]` bytes at `blkOffset * instSize`.

**Output data:** DynInst entries pushed to `fetchQueue[tid]`.

**Loop termination conditions:**

| Condition | HW Stall Signal |
|-----------|-----------------|
| `numInst >= fetchWidth` | `bw_stall` |
| `fetchQueue[tid].size >= fetchQueueSize` | `fq_full_stall` |
| `predictedBranch` | `branch_stall` |
| `quiesce` | `quiesce_stall` |
| `blkOffset >= numInsts` | `buf_exhausted` |
| `!fetchBufferValid` or block mismatch | `buf_miss` |
| FTQ exhausted (decoupled) | `ftq_stall` |
| Interrupt pending | `intr_stall` |

**Pseudo code (inner extraction loop):**
```
while numInst < fetchWidth && fetchQueue.size < fetchQueueSize
      && !predictedBranch && !quiesce:

    fetchAddr = (pc[tid].instAddr() + pcOffset) & pcMask
    blkOffset = (fetchAddr - fetchBufferPC[tid]) / instSize

    if blkOffset >= numInsts:
        issuePipelinedIfetch[tid] = 1
        break

    // Feed bytes to decoder
    memcpy(decoder.moreBytesPtr, fetchBuffer[tid] + blkOffset * instSize, instSize)
    if decoder.needMoreBytes:
        pcOffset += instSize
        blkOffset += 1
        continue

    // Decode instruction
    staticInst = decoder.decode_inst(machInst)

    // Build DynInst
    inst = buildInst(tid, staticInst, pc[tid], next_pc)
    fetchQueue[tid].push(inst)
    numInst++

    // PC update
    set(next_pc, pc[tid])
    predictedBranch |= pc[tid].branching()
    predictedBranch |= bac.updatePC(inst, next_pc, curFT)
    // updatePreDecode reconciliation (4 cases, see Section 3.4)
    newMacro |= pc[tid].instAddr() != next_pc.instAddr()
    set(pc[tid], next_pc)

    if newMacro:
        fetchAddr = pc[tid].instAddr() & pcMask
        blkOffset = (fetchAddr - fetchBufferPC[tid]) / instSize
        pcOffset = 0
        macroop[tid] = NULL
```

### 3.4 Pre-Decode Reconciliation

**Description:** Verify BPU prediction against pre-decoded instruction. 4 cases with different FTQ/BPU actions.

**Trigger:** After `updatePC()` in F5 stage (combinational, same-cycle).

**Input data:** `upd_predec_bb_idx`, `upd_predec_branch_type`, `upd_predec_is_branch`, `upd_predec_pc`.

**Output data:** `upd_predec_ftq_cleared`, `upd_predec_squash_required`, `upd_predec_new_bb_idx`, `upd_predec_pred_taken`, `upd_predec_pred_target`.

| Case | Condition | BAC Action | FTQ Action | Fetch Effect |
|------|-----------|------------|------------|--------------|
| 1. Normal match | Exit branch found, type matches BTB | No BPU action | Clear `bb_idx`, set `bpu_history_valid=0` | `popHead()` succeeds |
| 2. Type mismatch | Exit branch found, type differs | `squashBpuHistories()` + `predict()` | `ftq.lock(tid)` | `upd_predec_squash_required=1`; new prediction |
| 3. Multi-branch microcoded | Multiple branches in microcoded sequence | `squashBpuHistories()` + `predict()` | `ftq.lock(tid)` | Same as Case 2 |
| 4. BTB miss branch | Branch not detected during `generateFetchTargets` | `predict()` → new `bb_idx` | Clear `bb_idx`, set `bpu_history_valid=0` | `popHead()` succeeds; new prediction |

### 3.5 DynInst Creation (`buildInst`)

**Description:** Allocate sequence number, create DynInst, push to fetchQueue.

**Trigger:** Decoder produces `dec_inst_ready` in F4 stage.

**Input data:** `staticInst`, `pc[tid]`, `next_pc`, `tid`.

**Output data:** DynInst pushed to `fetchQueue[tid]`.

**Pseudo code:**
```
buildInst(tid, staticInst, this_pc, next_pc):
    seq = instSeqNum++
    inst = DynInstPool.alloc()
    inst.seqNum = seq
    inst.tid = tid
    inst.pc = this_pc
    inst.predPC = next_pc
    inst.opClass = decode_opClass(machInst)
    inst.numSrcRegs = decode_numSrcRegs(machInst)
    inst.numDestRegs = decode_numDestRegs(machInst)
    inst.srcRegIdx = decode_srcRegIdx(machInst)
    inst.destRegIdx = decode_destRegIdx(machInst)
    inst.isDelayedCommit = staticInst.isDelayedCommit()
    fetchQueue[tid].push(inst)
    delayedCommit[tid] = inst.isDelayedCommit
```

### 3.6 Fetch Queue Drain to Decode

**Description:** Drain up to `decodeWidth` instructions from fetchQueues to `fetch_to_decode` TimeBuffer.

**Trigger:** End of `tick()`, phase 4.

**Input data:** `fetchQueue[tid]` front entries.

**Output data:** `fd_valid[]`, `fd_insts[]`, `fd_size` on `fetch_to_decode`.

**Pseudo code:**
```
drain_count = 0
for tid in round_robin(active_threads, rotating_start):
    while drain_count < decodeWidth && !fetchQueue[tid].empty
          && !stalls[tid].decode:
        inst = fetchQueue[tid].pop_front()
        fd_valid[drain_count] = 1
        fd_insts[drain_count] = inst
        drain_count++
```

### 3.7 `bacResteer()` — Fetch Redirect

**Description:** Redirect BAC after misprediction or PC mismatch. Uses dedicated `bac_resteer` bundle with acknowledgment.

**Trigger:** PC out of FTQ range, or `popHead()` failure (`bpu_history_valid=True`).

**Input data:** Corrected `next_pc`, `tid`.

**Output data:** `bac_resteer_req_valid`, `bac_resteer_req_pc`, `bac_resteer_req_tid`, `bac_resteer_req_invalidate_ftq`.

**Pseudo code:**
```
bacResteer(new_pc, tid):
    if resteering[tid]: return   // wait for ack
    bac_resteer_req_valid = 1
    bac_resteer_req_pc = new_pc
    bac_resteer_req_tid = tid
    bac_resteer_req_invalidate_ftq = 1
    ftq_invalidate[tid] = 1
    resteering[tid] = 1
```

### 3.8 Squash Handling

**Description:** Handle squashes from Commit and Decode. Both call `doSquash()` for Fetch-internal cleanup.

**Trigger:** Backward bus signals in `checkSignalsAndUpdate()`.

**Priority order:**

| Priority | Condition | Action |
|----------|-----------|--------|
| 1 | `bc_decode_block` / `bc_decode_unblock` | Update `stalls[tid].decode` |
| 2 | `bc_commit_squash` | `squashFromCommit()` → `doSquash()` + `removeInstsNotInROB` |
| 3 | `bc_trap_pending` | `fetchStatus[tid] = TrapPending` |
| 4 | `bc_decode_squash` (if not already squashing) | `squashFromDecode()` → `doSquash()` + `removeInstsUntil` |
| 5 | `checkStall(tid)` | `fetchStatus[tid] = Blocked` |
| 6 | `Blocked`/`Squashing` → `Running` | Transition (or `FtqWait` if FTQ empty) |
| 7 | `FtqWait` && FTQ non-empty | `Running` |

**`doSquash()` actions:**
```
doSquash(new_pc, tid):
    pc[tid] = new_pc
    fetchOffset[tid] = 0
    macroop[tid] = NULL
    decoder[tid].reset()
    memReq[tid] = NULL               // stale response will be discarded
    cacheBlocked[tid] = 0            // per-thread: safe to clear on squash
    retryPkt[tid] = NULL
    fetchStatus[tid] = Squashing
    fetchQueue[tid].clear()           // synchronous head/tail pointer reset
    delayedCommit[tid] = true         // conservative: prevent interrupts during recovery
```

### 3.9 Fault Handling

**Description:** Translation faults are embedded in a NOP DynInst and flow through the pipeline to Commit. If fetchQueue is full, fault is deferred.

**Trigger:** `itlb_resp_fault != NoFault` in `finishTranslation()`.

**Input data:** Fault, request pointer.

**Output data:** NOP DynInst with `fd_inst_fault = fault`, `fd_inst_not_an_inst = 1`.

**Deferred fault mechanism:**
```
// Each cycle, check deferred fault before normal extraction
if fault_pending_valid[tid] && fetchQueue.size < fetchQueueSize && numInst < fetchWidth:
    buildInst(tid, NOP, fault=fault_pending_data[tid].fault)
    fault_pending_valid[tid] = 0
    fetchStatus[tid] = TrapPending
```

### 3.10 Pipelined I-Cache Prefetch

**Description:** Issue next I-cache request on the same cycle the current buffer is exhausted.

**Trigger:** `issuePipelinedIfetch[tid] == 1` at end of `tick()`.

**Pre-conditions (all must be false):** `IcacheWaitResponse`, `ItlbWait`, `FtqWait`, `IcacheWaitRetry`, `QuiescePending`, `curMacroop`, `isRomMicroPC`, `cacheBlocked[tid]`.

**Pseudo code:**
```
pipelineIcacheAccesses(tid):
    if cacheBlocked[tid]: return
    if curMacroop: return
    if isRomMicroPC(pc[tid].microPC()): return
    if fetchStatus[tid] in {IcacheWaitResponse, ItlbWait, IcacheWaitRetry, FtqWait, QuiescePending}: return
    fetchCacheLine(tid)
```

### 3.11 SMT Fetch Policy

**Description:** Select which thread to fetch each cycle.

**Trigger:** Start of `tick()`, phase 2.

**Input data:** Per-thread `fetchStatus`, `iewInfo[tid].iqCount`/`ldstqCount` (for IQCount/LSQCount).

**Output data:** Selected `tid` for fetch.

**Eligibility:** Thread must be in `Running`, `IcacheAccessComplete`, or `Idle`.

**`fetchWidth` is a total per-cycle budget** shared across all threads. When `numFetchingThreads > 1`, sum of instructions across all selected threads must not exceed `fetchWidth`.

### 3.12 Interrupt Handling

**Description:** Check for pending interrupts from Commit.

**Trigger:** `bc_interrupt_pending[tid] == 1` and `delayedCommit[tid] == false`.

**Action:** Fetch stalls. Interrupt is handled by Commit; Fetch sees `bc_clear_interrupt[tid]` to resume.

### 3.13 Drain Stall

**Description:** Stop fetching from a thread at a safe drain point.

**Trigger:** `drainStall(tid)` from Commit (same-cycle, no pipeline register).

**Action:** `stalls[tid].drain = true`, `fetchStatus[tid] = Blocked`.

**Release:** `drainResume()` clears `stalls[tid].drain` for all threads.

**Drain sanity:** `isDrained()` checks: all fetchQueues empty, all threads Idle or Blocked with drain set, no `cacheBlocked[tid]`, no `fault_pending_valid[tid]`, no `interruptPending`, all `memReq[tid] == NULL`.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **F0: PC Select** | 1 | Select thread (SMT policy), compute `fetchAddr` from `pc[tid] + fetchOffset[tid]` |
| **F1: Buffer Check** | 1 | Check `fetchBufferValid[tid]` and `fetchBufferPC[tid] == fetchBufferBlockPC`. If miss, initiate I-cache request |
| **F2: Decode Feed** | 1 | Copy `instSize` bytes from `fetchBuffer[tid]` at `blkOffset` to decoder |
| **F3: Decode** | 1–2 | Decoder produces `staticInst`. For macro-ops, extract micro-op |
| **F4: Build Inst** | 1 | Allocate sequence number, create DynInst, push to `fetchQueue[tid]` |
| **F5: PC Update** | 1 | `bac->updatePC()` + `updatePreDecode()` (combinational within Fetch boundary) |

### 4.2 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Signal Processing (checkSignalsAndUpdate)
    - Read backward bus signals
    - Update fetchStatus[tid]
    - Process drain stall (same-cycle from Commit)
  Phase 2: Fetch Execution (fetch)
    - IcacheAccessComplete → Running transition
    - FTQ head read / range check
    - Inner instruction extraction loop (F0–F5)
  Phase 3: Pipeline Prefetch (pipelineIcacheAccesses)
    - Issue next I-cache request if buffer boundary crossed
  Phase 4: Output Drain
    - Drain fetchQueue → toDecode (up to decodeWidth)
    - Round-robin across active, non-stalled threads
```

### 4.3 I-Cache Access Latency

| Event | Latency | State Transitions |
|-------|---------|-------------------|
| I-cache hit (L1I=2 cycles) | 3 cycles | `Running` → `ItlbWait` → `IcacheWaitResponse` → `IcacheAccessComplete` → `Running` |
| I-cache miss | Variable (10–40+) | `Running` → `IcacheWaitResponse` → (stall) → `IcacheAccessComplete` → `Running` |
| I-cache NACK | 0 (same cycle) | `Running` → `IcacheWaitRetry` → (retry) → `IcacheWaitResponse` |

### 4.4 ITLB Access Latency

| Event | Latency |
|-------|---------|
| ITLB hit | 1 cycle |
| ITLB miss (page table walk) | Variable (5–30+ cycles) |
| ITLB fault | 1+ cycle (deferred if fetchQueue full) |

### 4.5 Backward Bus Signal Delays

| Source → Destination | Delay | Notes |
|---------------------|-------|-------|
| Commit → Fetch | 1 cycle | `commitToFetchDelay` |
| Decode → Fetch | 1 cycle | `decodeToFetchDelay` |
| Fetch → BAC | 1 cycle | `fetchToBacDelay` (via `bac_resteer` bundle) |
| Commit → Fetch (drain) | 0 cycles | Same-cycle wire, bypasses pipeline register |
| IEW → Fetch (SMT policy) | 1 cycle | `iewToFetchDelay` |

### 4.6 Fetch Redirect Timelines

**Commit-originated squash:**
```
Cycle N:   Commit writes squash signals
Cycle N+1: Fetch: doSquash() → Squashing, fetchQueue cleared, PC updated
Cycle N+2: Fetch: Running → resumes from corrected PC
```

**Fetch-originated redirect (bacResteer):**
```
Cycle N:   Fetch: popHead() failure or PC out of range
           bacResteer() → bac_resteer_req_valid, ftq_invalidate
Cycle N+1: BAC: squashBpuHistories() + ftq.squash()
Cycle N+2: BAC resumes generateFetchTargets() from corrected PC
```

**Squash-to-resume latency:** 2 cycles minimum (1 cycle squash processing + 1 cycle state transition to `Running`).

---

## 5. Major Data Flows

### 5.1 Normal Fetch Flow (Decoupled Mode)

```
BAC.generateFetchTargets() → predict() → FTQ.insert()
    ↓
FTQ.head → Fetch.readHead() → curFT
    ↓
Fetch: I-cache request → ITLB translate → I-cache response → fetchBuffer
    ↓
Fetch: Pre-decode → buildInst() → fetchQueue
    ↓
Fetch: Drain fetchQueue → fetch_to_decode → Decode
```

### 5.2 I-Cache Miss Flow

```
Fetch detects buffer miss
    → fetchCacheLine() → ITLB translate → ItlbWait
    → finishTranslation() → I-cache request → IcacheWaitResponse
    → processCacheCompletion() → fetchBuffer populated → IcacheAccessComplete
    → Running → instruction extraction resumes
```

### 5.3 Mispredict Recovery Flow

```
Commit detects mispredict
    → bc_commit_squash + bc_commit_pc → Fetch (1-cycle delay)
    → Fetch: doSquash() → Squashing
    → BAC: squashBpuHistories() + ftq.squash() + bpu.squash()
    → BAC: generateFetchTargets() from corrected PC
    → Fetch: Running → resumes from corrected PC
```

### 5.4 Pre-Decode Reconciliation Flow

```
Fetch extracts instruction → updatePC() → updatePreDecode()
    Case 1 (normal): FTQ bb_idx cleared → popHead() succeeds
    Case 2/3 (mismatch): squashBpuHistories() + FTQ lock → new predict()
    Case 4 (BTB miss): predict() allocates new bb_idx → FTQ bb_idx cleared
```

### 5.5 Fault Flow

```
ITLB translation → fault != NoFault
    → fetchQueue has room: buildInst(NOP, fault) → TrapPending
    → fetchQueue full: fault_pending_valid=1 → retry next cycle → TrapPending
    → NOP DynInst flows: Fetch → Decode → Rename → IEW → Commit (handles fault)
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread Fetch FSM (12 States)

```
                        +-----------+
                        |   Idle    |<------------------+
                        +-----+-----+                   |
                              | thread activated        |
                              v                         |
          +-------------------+-------------------+     |
          |                   |                   |     |
     +----v----+    +---------v--------+    +-----v-------+
     | Running  |--->|IcacheWaitResponse|   | Squashing   |<-------+
     +----+----+    +---------+--------+    +-----+-------+        |
          |                   |                   |                 |
          | cache miss        | response          | squash done     |
          |                   v                   |                 |
          |     +=============================+   |                 |
          |     |‖IcacheAccessComplete‖(transient)|                 |
          |     +=============================+   |                 |
          |                   |                   |                 |
          | ITLB request      |                   |                 |
          +---->+--------+    |                   |                 |
                |ItlbWait|    |                   |                 |
                +---+----+    |                   |                 |
                    |         |                   |                 |
          fault     | translated                   |                 |
          +---------+-------+                      |                 |
          |                 |                      |                 |
          v                 v                      |                 |
  +----------+    +---------+-----------+          |                 |
  |TrapPending|   | IcacheWaitRetry     |          |                 |
  +----------+    +---------+-----------+          |                 |
          ^                 | retry                |                 |
          |                 v                      |                 |
          |     +-----------+--------+             |                 |
          +-----|    Blocked         |<------------+                 |
                +--------+----------+              |                 |
                         |                         |                 |
                +--------v--------+                |                 |
                |  FtqWait        |                |                 |
                +-----------------+                |                 |
                         |                         |                 |
                +--------v--------+   squash       |                 |
                |  NoGoodAddr     |----------------+                 |
                +-----------------+                                  |
                         |                                            |
                +--------v--------+                                  |
                | QuiescePending  |----------------------------------+
                +-----------------+    squash
```

### 6.2 State Descriptions

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal fetch. Instructions extracted from fetch buffer, pushed to fetchQueue |
| `Idle` | 1 | No work. Transitions to `Running` on activation |
| `Squashing` | 2 | Being squashed/redirected. FetchQueue cleared, decoder reset. Transitions to `Running`/`FtqWait` next cycle |
| `Blocked` | 3 | Drain stall from Commit. No fetchQueue drain |
| `TrapPending` | 5 | Fault pending. Stalls until Commit handles or squash redirects |
| `QuiescePending` | 6 | Quiesce instruction detected. Woken by `wakeFromQuiesce(tid)` |
| `ItlbWait` | 7 | ITLB translation in flight |
| `IcacheWaitResponse` | 8 | I-cache request in flight |
| `IcacheWaitRetry` | 9 | I-cache NACK'd (MSHR full). `cacheBlocked[tid]=1` |
| `IcacheAccessComplete` | 10 | Transient: I-cache data available. Resolves to `Running` at next cycle boundary (single-phase FSM) |
| `FtqWait` | 11 | Waiting for FTQ entry (decoupled mode). Transitions to `Running` when FTQ non-empty |
| `NoGoodAddr` | 12 | Translated address outside physical memory. Stalls until squash |

### 6.3 State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Running` | I-cache buffer miss | `ItlbWait` | Issue `fetchCacheLine()` → ITLB |
| `Running` | ITLB success, I-cache accepts | `IcacheWaitResponse` | `icache_req_valid=1, icache_req_ready=1` |
| `Running` | ITLB success, I-cache NACK | `IcacheWaitRetry` | Save `retryPkt[tid]`, `cacheBlocked[tid]=1` |
| `Running` | ITLB fault | `TrapPending` | Create fault-carrying NOP DynInst |
| `Running` | Physical address out of range | `NoGoodAddr` | Stall |
| `Running` | Quiesce instruction | `QuiescePending` | Halt fetch |
| `Running` | Commit squash | `Squashing` | `doSquash()` |
| `Running` | Decode squash | `Squashing` | `doSquash()` |
| `Running` | Drain stall | `Blocked` | `checkStall()` returns true |
| `IcacheWaitResponse` | `processCacheCompletion()` | `IcacheAccessComplete` (or `Blocked` if stalled) | Copy data to `fetchBuffer[tid]` |
| `IcacheWaitResponse` | Squash arrives | `Squashing` | `memReq[tid]=NULL`, stale response discarded |
| `IcacheWaitRetry` | Retry succeeds | `IcacheWaitResponse` | Clear `cacheBlocked[tid]` |
| `IcacheWaitRetry` | Squash arrives | `Squashing` | `retryPkt[tid]=NULL`, `cacheBlocked[tid]=0` |
| `ItlbWait` | Translation callback (success) | `IcacheWaitResponse` or `IcacheWaitRetry` | Depends on I-cache response |
| `ItlbWait` | Translation callback (fault, queue has room) | `TrapPending` | Build fault NOP |
| `ItlbWait` | Translation callback (fault, queue full) | `ItlbWait` (deferred) | `fault_pending_valid[tid]=1` |
| `ItlbWait` | Squash arrives | `Squashing` | `memReq[tid]=NULL` |
| `IcacheAccessComplete` | Next cycle boundary | `Running` | Single-phase FSM: registered transition |
| `Squashing` | Next cycle, no squash/block | `Running` or `FtqWait` | `FtqWait` if FTQ empty |
| `Blocked` | Drain stall released | `Running` or `FtqWait` | `FtqWait` if FTQ empty |
| `FtqWait` | FTQ non-empty | `Running` | `ftq_empty[tid]=0` |
| `TrapPending` | Commit squash | `Squashing` | New squash overrides |
| `QuiescePending` | `wakeFromQuiesce(tid)` | `Running` | Per-thread wake |
| `NoGoodAddr` | Squash arrives | `Squashing` | New PC redirect |
| `Idle` | Thread activated | `Running` | Via `clearStates(tid)` |
| Any | `bc_trap_pending[tid]` | `TrapPending` | If not in wait state |

### 6.4 Global Status

| Status | Condition |
|--------|-----------|
| `Active` | Any thread in `Running`, `Squashing`, or `IcacheAccessComplete` |
| `Inactive` | All threads in `Idle`, `Blocked`, `ItlbWait`, `IcacheWaitResponse`, `IcacheWaitRetry`, `FtqWait`, `NoGoodAddr`, `QuiescePending`, or `TrapPending` |

### 6.5 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `fetchStatus[tid]` | `Idle` |
| `pc[tid]` | `cpu->pcState(tid)` |
| `fetchOffset[tid]` | 0 |
| `fetchBufferPC[tid]` | 0 |
| `fetchBufferValid[tid]` | false |
| `cacheBlocked[tid]` | false |
| `memReq[tid]` | NULL |
| `retryPkt[tid]` | NULL |
| `macroop[tid]` | NULL |
| `delayedCommit[tid]` | false |
| `stalls[tid].decode` | false |
| `stalls[tid].drain` | false |
| `fetchQueue[tid]` | empty |
| `resteering[tid]` | false |
| `fault_pending_valid[tid]` | false |
| `instSeqNum` | 0 |
| `interruptPending` | false |

Thread activation: `clearStates(tid)` resets per-thread state, sets `fetchStatus[tid] = Running`, adds thread to SMT priority arbiter.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `fetchWidth` | 8 | Max instructions fetched per cycle (shared across threads) |
| `decodeWidth` | 8 | Max instructions drained to decode per cycle |
| `fetchQueueSize` | 32 | Per-thread fetchQueue depth (≥ `2 × MaxWidth`) |
| `fetchBufferSize` | ≤ cacheBlkSize | Fetch buffer segment size (power of 2) |
| `numInsts` | `fetchBufferSize / instSize` | Max instruction chunks per segment (derived) |
| `numThreads` | 1 | Hardware threads (≤ `MaxThreads`) |
| `numFetchingThreads` | numThreads | Threads fetched per cycle |
| `fetchPolicy` | RoundRobin | SMT arbitration policy |
| `maxFTPerCycle` | 2 | Max FTQ entries consumed per cycle (FTQ spec defaults to 1; CL model uses 2 for higher throughput) |
| `maxTakenPredPerCycle` | 2 | Max taken predictions consumed per cycle (FTQ spec defaults to 1; CL model uses 2 for higher throughput) |
| `instSize` | ISA-dependent | Byte size per decoder feed (4 for RISC-V) |
| `cacheBlkSize` | 64 | I-cache block size in bytes |
| `commitToFetchDelay` | 1 | Pipeline register delay (cycles) |
| `decodeToFetchDelay` | 1 | Pipeline register delay (cycles) |
| `fetchToBacDelay` | 1 | Pipeline register delay (cycles) |
