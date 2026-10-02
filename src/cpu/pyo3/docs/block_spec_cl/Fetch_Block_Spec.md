# Fetch Block — Block Specification

> **Parent spec:** [Frontend\_Block\_Spec.md](Frontend_Block_Spec.md)  
> **Top spec:** [HW\_Friendly\_O3\_Architecture\_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)  
> **Sibling specs:** [BAC\_Block\_Spec.md](BAC_Block_Spec.md), [FTQ\_Block\_Spec.md](FTQ_Block_Spec.md), [BPredUnit\_Block\_Spec.md](BPredUnit_Block_Spec.md)  
> **gem5 reference:** `src/cpu/o3/fetch.hh`, `src/cpu/o3/fetch.cc`

---

## 1. Interfaces and Signals

### 1.1 FTQ → Fetch: `ftq_to_fetch` (Combinational)

Provides the current fetch target (PC range, predicted target, branch metadata) from the FTQ head entry. Fetch uses this to determine which instructions to extract and when to transition between fetch targets.

| Signal                       | Width              | Description                                                                                                        |
| ---------------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------ |
| `ftq_head_entry`             | FetchTarget struct | Head fetch target: `start_pc`, `end_pc`, `pred_target`, `is_branch`, `branch_taken`, `bb_idx`, `bpu_history_valid` |
| `ftq_head_valid`             | 1                  | Head entry is valid and ready for consumption                                                                      |
| `ftq_entry_count`            | log2(FTQSize+1)    | Number of valid entries for the active thread                                                                      |
| `ftq_empty[MaxThreads]`      | MaxThreads         | Per-thread FTQ is empty                                                                                            |
| `ftq_head_ready[MaxThreads]` | MaxThreads         | Per-thread head entry ready for consumption. Primary gating signal                                                 |

### 1.2 Fetch → FTQ: Dequeue Control (Combinational)

| Signal                               | Width              | Description                                                                                                                                     |
| ------------------------------------ | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `pop_head_req_valid`                 | 1                  | Request to pop the head entry                                                                                                                   |
| `pop_head_req_tid`                   | ThreadIdWidth      | Thread ID                                                                                                                                       |
| `pop_head_resp_valid`                | 1                  | Pop completed this cycle                                                                                                                        |
| `pop_head_resp_success`              | 1                  | Pop succeeded (1) or failed (0)                                                                                                                 |
| `pop_head_resp_fail_reason`          | 1                  | 0: bpu_history_valid still set                                                                                                                  |
| `ftq_clear_head_history[MaxThreads]` | MaxThreads         | Clear `bb_idx` and `bpu_history_valid` on FTQ head entry. Asserted by Fetch before `popHead()` on normal match                                  |
| `ftq_invalidate[MaxThreads]`         | MaxThreads         | Invalidate FTQ for this thread. Asserted by `bacResteer()`                                                                                      |
| `ftq_peek_peek[MaxThreads]`          | FetchTarget struct | FTQ peek read — the next-FT entry at the SM 2nd (peek) read port's position (ADR 0017). Used by Fetch to issue the next-FT-line I-cache request |
| `ftq_peek_valid[MaxThreads]`         | MaxThreads         | FTQ peek is positioned on an entry                                                                                                              |
| `ftq_peek_read_stall[MaxThreads]`    | MaxThreads         | FTQ SM 1st port is read-stalled (a pop may not advance past the peek)                                                                           |
| `ftq_peek_advance[MaxThreads]`       | MaxThreads         | Advance the FTQ peek one entry (routed to the SM 2nd port). Paired with every FTQ-pop (same-cycle 3-action)                                     |
| `ftq_peek_reset[MaxThreads]`         | MaxThreads         | Reset the FTQ peek to the current head + clear read-stall (on squash/reset)                                                                     |

### 1.3 Fetch → Decode: `fetch_to_decode` (Registered, 1-cycle)

Carries pre-decoded instructions from Fetch to Decode via round-robin drain. Also exposes per-thread fetchQueue status for backpressure and wakeup.

| Signal                         | Width                               | Description                                                                                |
| ------------------------------ | ----------------------------------- | ------------------------------------------------------------------------------------------ |
| `fd_valid[MaxWidth]`           | MaxWidth                            | Per-instruction valid signals                                                              |
| `fd_insts[MaxWidth]`           | DynInstWidth                        | Dynamic instruction data (see Section 1.4)                                                 |
| `fd_size`                      | log2(MaxWidth+1)                    | Number of valid instructions in this beat                                                  |
| `fd_tid`                       | ThreadIdWidth                       | Thread ID of drained instructions (all instructions in one cycle are from the same thread) |
| `fd_tid_not_empty[MaxThreads]` | MaxThreads                          | Per-thread fetchQueue has at least 1 entry (for Decode selection)                          |
| `fd_tid_count[MaxThreads]`     | log2(fetchQueueSize+1) × MaxThreads | Per-thread fetchQueue occupancy (for Decode selection balance)                             |
| `fd_tid_not_full[MaxThreads]`  | MaxThreads                          | Per-thread fetchQueue has room (for backpressure)                                          |

### 1.4 Fetch → Decode: `fd_insts` DynInst Fields

Per-instruction field bundle. Fields marked with (D) are populated by Decode, not Fetch. Fetch sets only the fields it can produce; remaining fields default to 0/False and are filled downstream.

| Signal                               | Width                  | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | Set by |
| ------------------------------------ | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| `fd_inst_seqnum`                     | SeqNumWidth (≥48)      | Global instruction sequence number                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Fetch  |
| `fd_inst_tid`                        | ThreadIdWidth          | Thread ID                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | Fetch  |
| `fd_inst_pc`                         | AddrWidth              | Instruction PC address                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | Fetch  |
| `fd_inst_pred_pc`                    | AddrWidth              | Predicted next PC                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Fetch  |
| `fd_inst_pred_taken`                 | 1                      | Branch predicted taken                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | Fetch  |
| `fd_inst_fault`                      | FaultWidth (8–16)      | Fault encountered during fetch/translation (`NoFault` for normal)                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Fetch  |
| `fd_inst_bb_idx`                     | log2(ftq_entries) bits | Basic-block-history anchor (the FTQ entry's propagated `bb_idx`) — carried on every DynInst so Decode can forward the BTB-miss placeholder's anchor to BAC (`dec_bpu_bb_idx`) and the ROB can carry it to Commit for the `bc_commit_bb_idx` BTB-training walk. **2026-08-16 (rv64vv arc):** this field was previously undocumented (a spec gap — Decode §3.3 used `inst.bb_idx` but the Fetch carrier was missing); it is now populated by `build_inst` from the FTQ head's propagated `bb_idx` (the `pt_ftq_bb_idx` signal). | Fetch  |
| `fd_inst_size`                       | InstSizeWidth (8)      | Instruction byte size                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | Fetch  |
| `fd_inst_fetch_tick`                 | TickWidth              | Cycle timestamp when fetched                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Fetch  |
| `fd_inst_is_macroop`                 | 1                      | Part of a macro-op sequence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | Fetch  |
| `fd_inst_static_opcode`              | OpcodeWidth (16–32)    | Decoded static instruction / opcode                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | (D)    |
| `fd_inst_op_class`                   | 4                      | Operation class for FU selection                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | (D)    |
| `fd_inst_num_srcs`                   | log2(MaxSrcRegs+1)     | Number of source registers                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | (D)    |
| `fd_inst_num_dests`                  | log2(MaxDestRegs+1)    | Number of destination registers                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | (D)    |
| `fd_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth             | Flattened architectural dest register indices                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | (D)    |
| `fd_inst_is_nop`                     | 1                      | Instruction is a NOP                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | (D)    |
| `fd_inst_is_branch`                  | 1                      | Instruction is a branch                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | Fetch  |
| `fd_inst_is_call`                    | 1                      | Call instruction                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | Fetch  |
| `fd_inst_is_return`                  | 1                      | Return instruction                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Fetch  |
| `fd_inst_is_uncond`                  | 1                      | Unconditional branch                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | Fetch  |
| `fd_inst_branch_type`                | BranchTypeWidth (3)    | Branch type encoding                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | Fetch  |

### 1.5 Fetch ↔ I-Cache

Fetch issues requests with virtual PC addresses. The I-cache handles ITLB translation internally and returns cache line data or fault information in the response. Supports multiple outstanding requests per thread with transaction IDs; responses may arrive out-of-order.

> **Update (ADR o3_core 0003, 2026-07-23):** The claim that "the I-cache handles ITLB translation internally" is stale. FrontendCL does NOT instantiate ICacheCL; ITLB translation is handled by the **external memory system** (pyo3_cpu_cl.py). Fetch's `icache_req` carries the VA directly to the external MMU/cache model, which translates and returns data. The interface signal names (`icache_req`, `icache_resp`) and the VA-carrying request semantics remain correct per ADR o3_core 0002 and are unchanged — only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

**Fetch → I-Cache (request):**

| Signal              | Width         | Description                                       |
| ------------------- | ------------- | ------------------------------------------------- |
| `icache_req_valid`  | 1             | Cache request valid                               |
| `icache_req_ready`  | 1             | Cache ready to accept                             |
| `icache_req_vaddr`  | AddrWidth     | Virtual address (cache-line-aligned)              |
| `icache_req_tid`    | ThreadIdWidth | Thread ID                                         |
| `icache_req_txn_id` | TxnIdWidth    | Transaction ID for out-of-order response matching |

**I-Cache → Fetch (response):**

| Signal               | Width          | Description                      |
| -------------------- | -------------- | -------------------------------- |
| `icache_resp_valid`  | 1              | Cache line data valid            |
| `icache_resp_ready`  | 1              | Fetch ready to accept data       |
| `icache_resp_data`   | CacheLineWidth | Cache line data                  |
| `icache_resp_txn_id` | TxnIdWidth     | Transaction ID (matches request) |
| `icache_resp_fault`  | FaultWidth     | Translation fault (0 = no fault) |

Valid/Ready handshake:

| `icache_req_valid` | `icache_req_ready` | Action           |
| :----------------: | :----------------: | ---------------- |
|          1         |          1         | Request accepted |
|          0         |          X         | No request       |

| `icache_resp_valid` | `icache_resp_ready` | Action                                           |
| :-----------------: | :-----------------: | ------------------------------------------------ |
|          1          |          1          | Data accepted → write to reorder buffer          |
|          1          |          0          | Fetch cannot accept → I-cache must hold response |
|          0          |          X          | No response                                      |

> **Note:** ITLB translation is handled internally by the I-cache. Fetch never sees physical addresses or ITLB states. Translation faults are reported in the I-cache response via `icache_resp_fault`.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The "handled internally by the I-cache" wording above is stale. ITLB translation is now handled by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` (carrying the VA) is aliased directly to O3CoreCL's external I-side interface. The signal names (`icache_req`, `icache_resp`) and `icache_resp_fault` fault-reporting mechanism remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

### 1.7 Fetch → BAC: `bac_resteer` (Registered, 1-cycle)

Redirects BAC to a new PC on misprediction or FTQ mismatch. Also invalidates the FTQ. Uses acknowledgment to prevent multiple outstanding resteers per thread.

| Signal                           | Width         | Description             |
| -------------------------------- | ------------- | ----------------------- |
| `bac_resteer_req_valid`          | 1             | Resteer request valid   |
| `bac_resteer_req_pc`             | PCStateWidth  | New PC to redirect to   |
| `bac_resteer_req_tid`            | ThreadIdWidth | Thread being resteered  |
| `bac_resteer_req_invalidate_ftq` | 1             | Also invalidate the FTQ |

Fetch tracks `resteering[tid]` flag: set on `bac_resteer_req_valid`, cleared on `bac_resteer_ack`. While set, no new resteer for same thread.

### 1.8 Fetch ← BAC: `bac_resteer_ack` (CalleeIfcCL)

BAC provides a single-cycle registered pulse acknowledgment. FetchCL buffers it via `bac_resteer_from_bac` CalleeIfcCL into `_bac_resteer_ack_buf[tid]`.

| Signal            | Width | Description                                                   |
| ----------------- | ----- | ------------------------------------------------------------- |
| `bac_resteer_ack` | 1     | Single-cycle registered pulse: BAC has processed the redirect |

### 1.10 Backward Bus Signals Consumed by Fetch

Squash, redirect, and stall signals from Commit. Decode signals are internal Frontend signals (Section 1.11), not on the backward bus. Drain and interrupt signals provide flow control.


| Signal                             | Width           | Source | Description                         |
| ---------------------------------- | --------------- | ------ | ----------------------------------- |
| `commitInfo[tid].squash`           | 1               | Commit | Squash signal for thread            |
| `commitInfo[tid].pc`               | PCStateWidth    | Commit | Corrected next PC after squash      |
| `commitInfo[tid].mispredictInst`   | BranchInfoWidth | Commit | Mispredicting branch instruction    |
| `commitInfo[tid].doneSeqNum`       | SeqNumWidth     | Commit | Latest retired/squashed seqNum      |
| `commitInfo[tid].branchTaken`      | 1               | Commit | Branch actually taken               |
| `commitInfo[tid].interruptPending` | 1               | Commit | Interrupt pending (FullSystem only) |
| `commitInfo[tid].clearInterrupt`   | 1               | Commit | Clear interrupt (FullSystem only)   |
| `commitInfo[tid].trapPending`      | 1               | Commit | Trap pending                        |

Same-cycle signals (no pipeline register):

| Signal                 | Source | Description                                                           |
| ---------------------- | ------ | --------------------------------------------------------------------- |
| `stalls_drain[tid]`    | CPU    | Sets `stalls[tid].drain` immediately (asserted; deasserted on resume) |
| `wakeFromQuiesce(tid)` | CPU    | Sets `fetchStatus[tid] = Running`                                     |

IEW→Fetch (SMT policy only):

| Signal                    | Width | Description                             |
| ------------------------- | ----- | --------------------------------------- |
| `iewInfo[tid].iqCount`    | —     | IQ occupancy for `IQCount` SMT policy   |
| `iewInfo[tid].ldstqCount` | —     | LSQ occupancy for `LSQCount` SMT policy |

### 1.11 Decode → Fetch (Internal Frontend)

Internal Frontend signals for early mispredict from Decode. These are NOT on the backward control bus. Decode has `decode_squash_to_fetch` CallerIfcCL; Fetch has `decode_squash_to_fetch` CalleeIfcCL. FrontendCL wires: `s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch`.

| Signal               | Width         | Description                                                              |
| -------------------- | ------------- | ------------------------------------------------------------------------ |
| `dec_squash_valid`   | 1             | Decode-detected mispredict squash (only one thread can squash per cycle) |
| `dec_squash_next_pc` | PCStateWidth  | Corrected PC from decode mispredict                                      |
| `dec_squash_seqnum`  | SeqNumWidth   | SeqNum of mispredicted instruction                                       |
| `dec_squash_tid`     | ThreadIdWidth | Thread ID being squashed                                                 |

> **No block/unblock signals from Decode.** Backpressure is handled by preload buffer capacity — Fetch stops draining when `preload_not_full[tid]` is false.

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable                    | Type                     | Description                                                                                                                                                   |
| --------------------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fetchStatus[tid]`          | 4-bit enum               | FSM state (9 states, see Section 6)                                                                                                                           |
| `pc[tid]`                   | PCStateWidth             | Current PC                                                                                                                                                    |
| `fetchOffset[tid]`          | AddrWidth                | Byte offset from PC to next decoder byte (persistent across cycles)                                                                                           |
| `fetchBuf[tid][2]`          | CacheLineWidth bytes × 2 | Double-buffered instruction byte buffer: `fetchBuf[0]` = active (being consumed by pre-decode), `fetchBuf[1]` = shadow (being filled by I-cache or next line) |
| `fetchBufPC[tid][2]`        | AddrWidth × 2            | Aligned PC of each buffered cache line                                                                                                                        |
| `fetchBufValid[tid][2]`     | 2                        | Per-buffer valid flags                                                                                                                                        |
| `fetchBufActive[tid]`       | 1                        | Which buffer is active (0 or 1). Swaps on line boundary crossing                                                                                              |
| `fetchBufMerge[tid]`        | CacheLineWidth bytes     | Merge register for instructions spanning cache line boundary                                                                                                  |
| `fetchBufMergeValid[tid]`   | 1                        | Merge register contains valid partial tail bytes from previous line                                                                                           |
| `fetchBufMergeLen[tid]`     | log2(CacheLineWidth+1)   | Number of valid bytes in merge register                                                                                                                       |
| `macroop[tid]`              | MacroopIdWidth           | Current macro-op being expanded (0 if none)                                                                                                                   |
| `delayedCommit[tid]`        | 1                        | Prevents interrupt handling during micro-op sequences                                                                                                         |
| `resteering[tid]`           | 1                        | Outstanding `bac_resteer` awaiting acknowledgment                                                                                                             |
| `fault_pending_valid[tid]`  | 1                        | Deferred translation fault waiting                                                                                                                            |
| `fault_pending_data[tid]`   | FaultDataWidth           | Fault and request data for deferred injection                                                                                                                 |
| `stalls[tid].decode`        | 1                        | Decode backpressure active                                                                                                                                    |
| `stalls[tid].drain`         | 1                        | Drain stall active                                                                                                                                            |
| `issuePipelinedIfetch[tid]` | 1                        | Pipelined I-cache prefetch requested this cycle                                                                                                               |
| `_bac_resteer_ack_buf[tid]` | 1                        | Buffered BAC resteer acknowledgment (set by `bac_resteer_from_bac` CalleeIfcCL)                                                                               |

### 2.2 Global State

| Variable            | Type              | Description                                                                                                                                                                                   |
| ------------------- | ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `instSeqNum`        | SeqNumWidth (≥48) | Global instruction sequence counter (monotonically increasing, SMT-shared)                                                                                                                    |
| `numInst`           | log2(MaxWidth+1)  | Instructions fetched this cycle (shared budget across threads)                                                                                                                                |
| `wroteToTimeBuffer` | 1                 | Activity flag: instructions were fetched or drained                                                                                                                                           |
| `interruptPending`  | 1                 | Interrupt pending (FullSystem only)                                                                                                                                                           |
| `globalStatus`      | 1                 | Active/Inactive (any thread in Running, Squashing, or IcacheAccessComplete)                                                                                                                   |
| `fetchQueue`        | StorageManager    | Shared DynInst FIFO pool with per-thread linked lists (see Section 2.3)                                                                                                                       |
| `icacheLinkedBuf`   | LinkedBuffer      | Shared I-cache outstanding request pool with per-thread linked lists (see Section 2.6)                                                                                                        |
| `nextTxnId`         | TxnIdWidth        | Global transaction ID counter (globally unique across all threads) — multi-thread generalization; the single-thread CL model encodes txn_id as the allocated transaction-buffer index instead |

### 2.3 Fetch Queue (Shared StorageManager)

Shared DynInst FIFO pool with per-thread linked lists (same StorageManager design as FTQ/BAC, see Frontend_Block_Spec Section 2.2). All threads share a common SRAM pool with dynamic capacity sharing (soft quota). Each thread has its own head/tail/count for independent FIFO ordering.

- Total depth: `fetchQueueSize × numThreads` (shared pool)
- Soft quota: `fetchQueueSize` entries per thread (may exceed if other threads are below quota)
- Payload: DynInst fields (Section 1.4)
- `push_tail(tid, inst)`: Append DynInst at thread's tail (O(1))
- `pop_head(tid)`: Remove oldest DynInst from thread's head (O(1))
- `flush_all(tid)`: Clear all entries for thread on squash — set `head[tid]/tail[tid] = INVALID`, `count[tid] = 0`, background FSM clears valid bits
- No explicit identifier/index needed (unlike FTQ's `bb_idx`) — consumed only by drain logic in program order

### 2.4 SMT Priority Arbiter

| Policy                 | Arbiter Type              | Backward Bus Dependency   |
| ---------------------- | ------------------------- | ------------------------- |
| `RoundRobin` (default) | Rotating priority pointer | None                      |
| `IQCount`              | Min-value comparator      | `iewInfo[tid].iqCount`    |
| `LSQCount`             | Min-value comparator      | `iewInfo[tid].ldstqCount` |

### 2.5 Decoder Interface

Pre-decoder for instruction size and type extraction. For RISC-V, supports both 32-bit (base) and 16-bit (compressed RVC) instructions. Fetch needs instruction size to advance PC and instruction type (branch/call/return) to resteer or update BAC.

| Signal            | Direction | Width                | Description                                            |
| ----------------- | --------- | -------------------- | ------------------------------------------------------ |
| `dec_bytes_in`    | Input     | `CacheLineWidth × 8` | Raw cache line bytes from fetch buffer                 |
| `dec_bytes_valid` | Input     | 1                    | Input bytes are valid                                  |
| `dec_pc`          | Input     | AddrWidth            | Current PC (determines byte offset into cache line)    |
| `dec_inst_ready`  | Output    | 1                    | Complete instruction decoded                           |
| `dec_inst_size`   | Output    | 2                    | Instruction byte size (2 or 4 for RISC-V)              |
| `dec_is_branch`   | Output    | 1                    | Instruction is a branch (conditional or unconditional) |
| `dec_is_call`     | Output    | 1                    | Call instruction                                       |
| `dec_is_return`   | Output    | 1                    | Return instruction                                     |
| `dec_is_uncond`   | Output    | 1                    | Unconditional branch                                   |
| `dec_branch_type` | Output    | BranchTypeWidth (3)  | Branch type encoding                                   |

> **Note:** Register index fields (`num_src_regs`, `num_dest_regs`, `src_reg_idx[]`, `dest_reg_idx[]`), `op_class`, and `is_nop` are NOT produced by Fetch. These are decoded in the Decode stage.

> **GRILL DECISION 3 (2026-08-13, plan-set mi-mafetch) — IALIGN-dependent instruction size:**  
> The base spec assumed RVC-always-on: a fetch at any even PC decodes a 2-byte  
> instruction when bits[1:0] != 0b11. With the instruction-fetch-misalignment  
> trap, the effective `minInstSize` and the legal fetch alignment depend on  
> `misa.C` (bit 2 of misa, read from the CSRFile each cycle as `pt_misa_c`):
>
> - `misa.C == 1` (IALIGN=16, RVC enabled): a 2-mod-4 PC decodes a legal 2-byte  
>   (compressed) instruction, and 4-byte instructions may start at any even PC.  
>   `minInstSize = 2`.
> - `misa.C == 0` (IALIGN=32, RVC disabled): only 4-aligned PCs are fetchable.  
>   A fetch to a 2-mod-4 PC is the **instruction-address-misaligned fault**  
>   (mcause=0, `FAULT_TYPE_MISALIGNED_FETCH`), raised as a fault DynInst at the  
>   misaligned PC instead of decoding 2 bytes. `minInstSize = 4`.
>
> The branch-target variant is raised at the FUPool when a control-flow  
> instruction resolves to a 2-mod-4 target while `misa.C == 0` (mepc = the  
> branch PC, mtval = the misaligned target — Spike gold trace epc=0x80000270,  
> tval=0x80000276); the fetch-side IALIGN check catches sequential/redirected  
> fetches that reach the misaligned PC before the branch's fault squashes.  
> `minInstSize`/`maxInstSize` (`_has_enough_data`, §9 parameters) therefore  
> become `misa.C`-dependent: `minInstSize = 2 if misa.C else 4`.


### 2.6 I-Cache Outstanding Request Mechanism

Fetch supports multiple outstanding I-cache requests per thread with out-of-order responses, managed by a shared modified linked-buffer StorageManager. All threads share a common SRAM pool with per-thread linked lists (same soft quota pattern as FTQ). The linked buffer uses `txn_id` to match each response to its allocated entry and supports two-phase allocation (request → response), bypass to shadow fetchBuf, and O(1) squash with background cleanup.

**Key properties:**

- 1 I-cache request per cycle per thread — **demand XOR peek (ADR 0017)**: the demand path (`_fetch_cache_line`, current line) and the FTQ-peek path (`_issue_peek_icache_request`, next-FT line) are mutually exclusive, so the single-slot request buffer is never a two-writer race
- Shared SRAM pool with per-thread linked lists and soft quota
- `txn_id` uniquely identifies an outstanding request entry — I-cache response carries `txn_id` only, no `tid` needed. In the single-thread CL model the `txn_id` IS the allocated transaction-buffer index (`txn_id = free_idx`); the globally-unique `nextTxnId++` counter is the multi-thread generalization
- Responses may arrive out-of-order (matched by `txn_id`)
- Bypass optimization: when response matches thread's head `txn_id`, write directly to shadow fetchBuf (skip buffer storage)
- Squash: O(1) — mark all entries Discarded, allocate new head; Discarded entries free on their (out-of-order) response; delivery is head-ordered per chain

**Linked buffer StorageManager:**

Based on the StorageManager design in Frontend_Block_Spec Section 2.2, with modifications for two-phase allocation, discard support, and per-thread linked lists over a shared SRAM pool.

| Component    | Description                                                                                                                                                                        |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `data[N]`    | Payload SRAM: `{vaddr, data[CacheLineWidth], fault[FaultWidth]}`                                                                                                                   |
| `next[N]`    | Link SRAM: `log2(N)`-bit next-pointer                                                                                                                                              |
| `state[N]`   | 2-bit entry state per entry (see state encoding below)                                                                                                                             |
| `head[tid]`  | Index of oldest entry for thread `tid` (`INVALID` if empty)                                                                                                                        |
| `tail[tid]`  | Index of newest entry for thread `tid` (`INVALID` if empty)                                                                                                                        |
| `count[tid]` | Number of non-Free entries for thread `tid`                                                                                                                                        |
| `nextTxnId`  | Global transaction ID counter (globally unique, shared across threads) — multi-thread generalization; single-thread CL model uses the allocated transaction-buffer index as txn_id |

**Entry state encoding:**

| State       | Code | Description                                                        |
| ----------- | ---- | ------------------------------------------------------------------ |
| `Free`      | 00   | Entry unoccupied, available for allocation                         |
| `Allocated` | 01   | I-cache request sent, waiting for response                         |
| `DataValid` | 10   | I-cache response received, data ready for pop                      |
| `Discarded` | 11   | Marked for discard on squash; waiting for I-cache response to free |

**Two-phase allocate:**

```
// Phase 1: Allocate entry and issue I-cache request
allocate(tid, vaddr) -> txn_id:
    free_idx = priority_encode(~state[] == Free)    // find free entry
    state[free_idx] = Allocated
    data[free_idx].vaddr = vaddr
    data[free_idx].data = 0
    data[free_idx].fault = 0
    // Link into thread's chain
    if count[tid] > 0:
        next[tail[tid]] = free_idx
    else:
        head[tid] = free_idx
    next[free_idx] = INVALID
    tail[tid] = free_idx
    count[tid]++
    // Single-thread CL model: txn_id IS the allocated transaction-buffer
    // index (unique by construction — the index is the entry).  The
    // nextTxnId++ global-counter encoding is the multi-thread generalization.
    txn_id = free_idx      // (generalization: txn_id = nextTxnId++)
    return txn_id

// Phase 2: I-cache response arrives, write data to storage
writeResponse(txn_id, resp):
    entry = lookup by txn_id

    if state[entry] == Discarded:
        // Stale response: ack + free
        state[entry] = Free
        count[tid]--
        return

    // Bypass optimization: if this is the head entry, write directly to shadow fetchBuf
    if entry == head[tid]:
        shadow = !fetchBufActive[tid]    // write to inactive (shadow) buffer
        if resp.fault != 0:
            handleFault(tid, resp.fault)
        else:
            fetchBuf[tid][shadow] = resp.data
            fetchBufPC[tid][shadow] = resp.vaddr
            fetchBufValid[tid][shadow] = 1
            fetchStatus[tid] = IcacheAccessComplete
        // Free the entry (bypass: no need to store in buffer)
        state[entry] = Free
        head[tid] = next[entry]
        count[tid]--
        if count[tid] == 0: tail[tid] = INVALID
        return

    // Normal path: store data in buffer for later pop
    data[entry].data = resp.data
    data[entry].fault = resp.fault
    state[entry] = DataValid
```

**Pop (head entry with DataValid):**

```
popHead(tid):
    // Precondition: state[head[tid]] == DataValid
    entry = head[tid]
    shadow = !fetchBufActive[tid]    // write to inactive (shadow) buffer
    if data[entry].fault != 0:
        handleFault(tid, data[entry].fault)
    else:
        fetchBuf[tid][shadow] = data[entry].data
        fetchBufPC[tid][shadow] = data[entry].vaddr
        fetchBufValid[tid][shadow] = 1
        fetchStatus[tid] = IcacheAccessComplete
    // Free entry
    state[entry] = Free
    head[tid] = next[entry]
    count[tid]--
    if count[tid] == 0: tail[tid] = INVALID
```

**Squash (O(1) with background cleanup):**

> **ADR 0011 flush interaction (2026-08-28):** on a committed store  
> (`icacheFlush`), the fetch path squashes the linked buffer (mark-Discarded)  
> and fires an I-Cache flush request.  It does NOT drop a pending I-Cache  
> response: with `txn_id = idx` + the Discarded-drain, a stale response routed  
> to a Discarded entry is consumed to FREE it (never delivers data).  Dropping  
> the pending response would orphan the Discarded entry (its response never  
> arrives, the free list stays empty, fetch livelocks).

```
onSquashOrResteer(tid, new_pc):
    // Mark ALL entries as Discarded (including head)
    saved_head = head[tid]
    saved_chain = walk from head[tid] following next[] pointers

    // Reset: allocate new head for squash PC
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0

    // Issue new I-cache request for squash PC
    txn_id = allocate(tid, cacheLineAlignPC(new_pc))
    icache_req_valid = 1
    icache_req_vaddr = cacheLineAlignPC(new_pc)
    icache_req_tid = tid
    icache_req_txn_id = txn_id

    // Invalidate double buffer
    fetchBufValid[tid][0] = 0
    fetchBufValid[tid][1] = 0
    fetchBufMergeValid[tid] = 0

    // Background FSM: walk saved_chain, mark each entry as Discarded
    // When I-cache response arrives for a Discarded entry: ack + free
    // Entries that never receive a response remain Discarded until
    //   background FSM times them out or I-cache guarantees no further responses
```

**Wait condition:**

- Pre-decode checks `fetchBufValid[tid][fetchBufActive[tid]]` (fast path)
- If active buffer invalid, check shadow buffer: if valid, swap `fetchBufActive[tid]`
- If both invalid, checks if head entry state is `DataValid` → pop to shadow buffer
- If head entry state is `Allocated` → stall (waiting for I-cache response)
- If no entry for current PC's cache line → issue new I-cache request via `allocate()`
- Thread has "enough data" when: `fetchBufValid[tid][active]` AND remaining bytes in active buffer ≥ `minInstSize` (2 for RVC, 4 for standard)

**Buffer sizing:**

- Total depth `N` = `maxOutstandingIcacheReqs × numThreads` (shared pool)
- Soft quota: `maxOutstandingIcacheReqs` entries per thread (default 4)
- `TxnIdWidth` = `log2(N)` bits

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

**Description:** Issue I-cache requests for missing cache lines. Uses virtual PC addresses; ITLB translation is handled by the I-cache. Supports multiple outstanding requests with transaction IDs. Double-buffered: I-cache responses fill the shadow buffer while pre-decode consumes the active buffer.

> **Update (ADR o3_core 0003, 2026-07-23):** The "ITLB translation is handled by the I-cache" claim is stale. ITLB translation is handled by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` carries the VA to the external MMU/cache model. The interface signal names (`icache_req`, `icache_resp`) and VA-carrying request semantics remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

**Trigger:** Active buffer invalid or PC doesn't match, and no pending request for this cache line. Also triggered by `prepareMerge()` when shadow buffer needs the next cache line.

**Input data:** Aligned virtual fetch address (`cacheLineAlignPC(vaddr)`).

**Output data:** I-cache request with `txn_id`; response fills shadow `fetchBuf[tid][shadow]` (see Section 2.6 bypass/pop).

**Pseudo code:**

```
issueIcacheRequest(tid, vaddr):
    aligned_addr = cacheLineAlignPC(vaddr)

    // Check if request already pending for this cache line
    if hasPendingRequest(tid, aligned_addr): return

    // Check if shadow buffer already has this line
    shadow = !fetchBufActive[tid]
    if fetchBufValid[tid][shadow] && fetchBufPC[tid][shadow] == aligned_addr: return

    // Issue request via linked buffer (Section 2.6)
    txn_id = allocate(tid, aligned_addr)
    icache_req_valid = 1
    icache_req_vaddr = aligned_addr
    icache_req_tid = tid
    icache_req_txn_id = txn_id

processIcacheResponses():
    // Process all arrived responses (see Section 2.6 response flow)
    // Bypass/pop fills shadow fetchBuf[tid][shadow]
```


### 3.3 Pre-Decode and Instruction Extraction

**Description:** Extract instructions from double-buffered fetch buffer, handle line boundary merging, feed bytes to decoder, create DynInst entries, push to fetchQueue. If a thread lacks enough raw data, skip it and select another thread.

**Trigger:** `fetchStatus[tid] == Running` and `fetchBufValid[tid][active] == 1` and enough bytes available.

**Input data:** `fetchBuf[tid][active]` bytes at `blkOffset`, plus `fetchBufMerge[tid]` for spanning instructions.

**Output data:** DynInst entries pushed to `fetchQueue`.

**"Enough data" check (per thread):**

```
hasEnoughData(tid):
    active = fetchBufActive[tid]
    if !fetchBufValid[tid][active]: return False
    remaining = CacheLineWidth - fetchOffset[tid]
    // Need at least minInstSize bytes (2 for RVC, 4 for standard)
    if remaining >= minInstSize: return True
    // Partial: check if merge register has tail bytes + shadow buffer has head bytes
    if fetchBufMergeValid[tid]: return True    // merge already prepared
    shadow = !active
    if remaining > 0 && fetchBufValid[tid][shadow]:
        // Can merge tail of active + head of shadow
        return True
    return False
```

**Line boundary merge:**

```
prepareMerge(tid):
    active = fetchBufActive[tid]
    remaining = CacheLineWidth - fetchOffset[tid]
    if remaining == 0:
        // Exactly at line boundary: swap buffers
        fetchBufActive[tid] = !fetchBufActive[tid]
        fetchOffset[tid] = 0
        // Issue prefetch for next line into now-shadow buffer
        nextLinePC = fetchBufPC[tid][active] + CacheLineWidth
        if !fetchBufValid[tid][!fetchBufActive[tid]] ||
           fetchBufPC[tid][!fetchBufActive[tid]] != nextLinePC:
            allocate(tid, nextLinePC)    // prefetch next line
        return

    if remaining > 0 && remaining < maxInstSize:
        // Partial instruction at line boundary: merge with next line
        shadow = !active
        if fetchBufValid[tid][shadow] &&
           fetchBufPC[tid][shadow] == fetchBufPC[tid][active] + CacheLineWidth:
            // Shadow has the next line: build merged instruction bytes
            fetchBufMerge[tid] = fetchBuf[tid][active][fetchOffset[tid]:] +
                                 fetchBuf[tid][shadow][0:maxInstSize-remaining]
            fetchBufMergeLen[tid] = remaining + min(CacheLineWidth, maxInstSize - remaining)
            fetchBufMergeValid[tid] = 1
        else:
            // Shadow not ready: stall this thread, select another
            stall_thread(tid)
```

**Loop termination conditions:**

| Condition                                                              | HW Stall Signal                         |
| ---------------------------------------------------------------------- | --------------------------------------- |
| `numInst >= fetchWidth`                                                | `bw_stall`                              |
| `fetchQueue[tid].size >= fetchQueueSize`                               | `fq_full_stall`                         |
| `predictedBranch`                                                      | `branch_stall`                          |
| `quiesce`                                                              | `quiesce_stall`                         |
| `blkOffset >= numInsts`                                                | `buf_exhausted`                         |
| `!fetchBufValid[active]` or block mismatch                             | `buf_miss`                              |
| Not enough data (partial line, shadow not ready)                       | `data_stall`                            |
| FTQ exhausted (decoupled)                                              | `ftq_stall`                             |
| Interrupt pending                                                      | `intr_stall`                            |
| FT end reached at a branch (`pc == ftq_end_pc` and `pred_target != 0`) | `ftq_end_stall` (uniform stop-and-jump) |

> **FTQ-bounded fetch — uniform stop-and-jump at the FT end (grill 2026-08-27, FINAL — "fetch follows the FTQ"):** fetch's forward progress is bounded by the current FTQ head's range. When the extraction loop consumes the FT's EXIT instruction — i.e. `pc == ftq_end_pc` AND the FT ends at a branch (`ftq_pred_target != 0`, which BAC sets to the branch target when taken, to `end_pc + instSize` when not-taken) — the fetch STOPS and jumps: `pc[tid] = ftq_pred_target` (the next FT's start), a per-cycle `redirected` flag is set, `pt_ftq_pop_req = 1`, `pt_ftq_clear_head_history = 1`, `fetchStatus[tid] = FtqWait`, and the loop breaks. This applies at BOTH hard-stop sites (the normal main-path site and the merge-path site when the exit instruction spans a cache-line boundary), and to BOTH taken and not-taken exits (the not-taken case's `pred_target = end_pc + instSize` is the next sequential FT; the taken case's `pred_target` is the branch target — especially a BACKWARD target BEFORE `end_pc`, which the linear continuation would skip). Fetch NEVER emits an instruction whose PC is past `ftq_end_pc`; the FQ can only ever hold in-range instructions, so a taken redirect never carries stale wrong-path bytes. The post-loop commit `pc[tid] = current_pc` (the normal linear-stop commit) must NOT clobber the deliberate redirect — it is guarded by `if insts_fetched > 0 and not redirected`. The `current_pc > ftq_end_pc` post-loop pop remains for the no-branch FTs (`pred_target == 0`). Decode Case-1 control-miss and Case-2 mispredict squashes remain the correction path for prediction errors; this mechanism only fixes the correctly-predicted redirect (fetch follows the FTQ).

**Thread selection (SMT):**

```
selectThread():
    for tid in round_robin(active_threads, rotating_start):
        if fetchStatus[tid] == Running && hasEnoughData(tid):
            return tid
    return INVALID    // no thread has enough data
```

**Pseudo code (inner extraction loop):**

```
tid = selectThread()
if tid == INVALID: return    // all threads waiting for I-cache data

active = fetchBufActive[tid]
while numInst < fetchWidth && fetchQueue.size < fetchQueueSize
      && !predictedBranch && !quiesce:

    fetchAddr = pc[tid].instAddr()
    fetchOffset[tid] = fetchAddr - fetchBufPC[tid][active]
    remaining = CacheLineWidth - fetchOffset[tid]

    // Handle line boundary
    if remaining < maxInstSize:
        if fetchBufMergeValid[tid]:
            // Use merged bytes spanning line boundary
            machInst = fetchBufMerge[tid]
            instSize = decode_inst_size(machInst)
        else:
            prepareMerge(tid)
            if !fetchBufMergeValid[tid]:
                break    // shadow not ready, stall this thread
    else:
        // Normal: extract from active buffer
        machInst = fetchBuf[tid][active][fetchOffset[tid] : fetchOffset[tid] + maxInstSize]
        instSize = decode_inst_size(machInst)

    // Decode instruction
    staticInst = decoder.decode_inst(machInst)

    // Build DynInst
    inst = buildInst(tid, staticInst, pc[tid], next_pc)
    fetchQueue.push(inst)
    numInst++

    // Advance PC and offset
    pc[tid] += instSize
    fetchOffset[tid] += instSize
    if fetchBufMergeValid[tid] && fetchOffset[tid] >= CacheLineWidth:
        // Consumed past merge point: swap buffers
        fetchBufActive[tid] = !fetchBufActive[tid]
        fetchOffset[tid] = instSize - remaining    // offset into shadow buffer
        fetchBufMergeValid[tid] = 0
        // Prefetch next line into now-shadow buffer
        nextLinePC = fetchBufPC[tid][active] + CacheLineWidth
        allocate(tid, nextLinePC)

    // PC update
    set(next_pc, pc[tid])
    predictedBranch |= pc[tid].branching()
    // Pre-decode reconciliation: compare with FTQ entry prediction
    if decoder.isBranch:
        if decoder.isUncond || decoder.isCall || decoder.isReturn:
            // Unconditional: target is known from pre-decode
            actual_taken = 1
            actual_target = computeTarget(staticInst, pc[tid])
        else:
            // Conditional: taken/not-taken unknown at fetch; trust prediction
            actual_taken = curFT.pred_taken
            actual_target = curFT.pred_target
        if actual_taken != curFT.pred_taken || (actual_taken && actual_target != curFT.pred_target):
            // Mismatch: resteer BAC with correct target
            bacResteer(actual_target, tid)
            break
        // Match: continue normally; Fetch calls clear_head_history() before popHead()
    else:
        // Control miss: pre-decoded instruction is non-branch but FTQ predicted taken
        if curFT.pred_taken:
            // Resteer BAC with fallthrough PC, pop FTQ head, clear head history
            pt_bac_resteer_req_valid = 1
            pt_bac_resteer_req_pc = pc[tid] + instSize
            pt_ftq_pop_req = 1
            pt_ftq_clear_head_history = 1
            break

    // FTQ-bounded uniform stop-and-jump (grill 2026-08-27 FINAL — fetch
    // follows the FTQ): when the fetched instruction IS the FT's exit branch
    // (pc == ftq_end_pc) and the FT ends at a branch (pred_target != 0),
    // stop, redirect pc[tid] to the predicted target (the next FT's start),
    // pop the consumed head, and wait.  Applies at BOTH the main-path site
    // (here) and the merge-path site (exit instruction spanning a line).
    // Runs AFTER the pre-decode reconciliation so mispredictions still
    // resteer via the correction path.
    if ftq_head_valid && pc[tid] == ftq_end_pc && pred_target != 0:
        pc[tid] = pred_target          // next FT's start
        redirected = 1                 // per-cycle flag
        pt_ftq_pop_req = 1
        pt_ftq_clear_head_history = 1
        fetchStatus[tid] = FtqWait
        break

    newMacro |= pc[tid].instAddr() != next_pc.instAddr()
    set(pc[tid], next_pc)

    if newMacro:
        fetchAddr = pc[tid].instAddr() & pcMask
        blkOffset = (fetchAddr - fetchBufPC[tid][fetchBufActive[tid]]) / instSize
        pcOffset = 0
        macroop[tid] = NULL
```

### 3.4 Pre-Decode Reconciliation

**Description:** Verify BPU prediction against pre-decoded instruction. Fetch reads the prediction directly from the FTQ entry and compares with pre-decode results. If they disagree, Fetch calls `bacResteer()` with the correct target. BAC handles all BPU state management (bb_idx, hist_buf, bpu_history_valid) internally — Fetch never manipulates these fields.

**Trigger:** After instruction extraction in F1 stage (combinational, same-cycle).

**Input data:** Pre-decoded instruction type from decoder (`is_branch`, `is_call`, `is_return`, `is_uncond`, `branch_type`); FTQ entry prediction (`pred_taken`, `pred_target`).

**Output data:** None to BAC directly. If mismatch detected, `bacResteer()` is called (see Section 3.7). On control miss (non-branch predicted taken), uses `pt_bac_resteer_req_valid`, `pt_bac_resteer_req_pc`, `pt_ftq_pop_req`, `pt_ftq_clear_head_history` in PerThreadFetchTickResp.

**Reconciliation logic:**

```
reconcilePreDecode(tid, decoder, curFT):
    if !decoder.isBranch:
        // Control miss: non-branch but FTQ predicted taken
        if curFT.pred_taken:
            // Resteer BAC with fallthrough PC
            pt_bac_resteer_req_valid = 1
            pt_bac_resteer_req_pc = pc[tid] + instSize
            pt_ftq_pop_req = 1
            pt_ftq_clear_head_history = 1
        return

    // Determine actual behavior from pre-decode
    if decoder.isUncond || decoder.isCall || decoder.isReturn:
        // Unconditional branch: target is known from pre-decode
        actual_taken = 1
        actual_target = computeTarget(staticInst, pc[tid])
    else:
        // Conditional branch: taken/not-taken unknown at fetch time
        // Trust the BPU prediction; actual resolution happens in Execute
        actual_taken = curFT.pred_taken
        actual_target = curFT.pred_target

    // Compare with FTQ entry prediction
    if actual_taken != curFT.pred_taken
       || (actual_taken && actual_target != curFT.pred_target):
        // Mismatch: resteer BAC with correct target
        bacResteer(actual_target, tid)
    // else: match — no action needed; BAC auto-cleanup on popHead()
```

| Scenario                                    | Condition                                               | Fetch Action                                                                    | BAC Internal Handling                                                                 |
| ------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Non-branch instruction, not predicted taken | `!is_branch && !pred_taken`                             | Continue normally                                                               | No action                                                                             |
| Control miss (non-branch predicted taken)   | `!is_branch && pred_taken`                              | `pt_bac_resteer_req_valid=1`, `pt_ftq_pop_req=1`, `pt_ftq_clear_head_history=1` | BAC resteer with fallthrough PC                                                       |
| Prediction matches pre-decode               | `actual_taken == pred_taken && target matches`          | Continue normally                                                               | Fetch calls `clear_head_history()` then `popHead()`                                   |
| Unconditional branch target mismatch        | `is_uncond \|\| is_call \|\| is_return`, target differs | `bacResteer(actual_target, tid)`                                                | BAC: `squashBpuHistories()` + `predict()` + FTQ invalidate + `generateFetchTargets()` |
| Conditional branch taken/not-taken mismatch | Conditional, `actual_taken != pred_taken`               | `bacResteer(actual_target, tid)`                                                | Same as above                                                                         |

> **Key design principle:** Fetch never directly manipulates BPU state (`bb_idx`, `hist_buf`, `bpu_history_valid`). All BPU state management is handled internally by BAC. Fetch's only interface to BAC for misprediction recovery is `bacResteer()`.

### 3.5 DynInst Creation (`buildInst`)

**Description:** Allocate sequence number, create DynInst, push to fetchQueue.

**Trigger:** Decoder produces `dec_inst_ready` in F4 stage.

**Input data:** `staticInst`, `pc[tid]`, `next_pc`, `tid`.

**Output data:** DynInst pushed to `fetchQueue[tid]`.

**Pseudo code:**

```
buildInst(tid, staticInst, this_pc, next_pc):
    seq = instSeqNum++
    inst = fetchQueue[tid].push_tail()    // StorageManager alloc
    inst.seqNum = seq
    inst.tid = tid
    inst.pc = this_pc
    inst.predPC = next_pc
    inst.size = decoder.instSize
    inst.isBranch = decoder.isBranch
    inst.isCall = decoder.isCall
    inst.isReturn = decoder.isReturn
    inst.isUncond = decoder.isUncond
    inst.branchType = decoder.branchType
    inst.fetchTick = currentTick
    delayedCommit[tid] = staticInst.isDelayedCommit()
```

> **Note:** Register index fields (`numSrcRegs`, `numDestRegs`, `srcRegIdx[]`, `destRegIdx[]`), `opClass`, `staticOpcode`, and `isNop` are NOT set by Fetch. These are populated by the Decode stage.

### 3.6 Fetch Queue Drain to Decode (Pull Model)

**Description:** Decode selects which thread to pull from via `fd_tid_sel`. Fetch drains that thread's fetchQueue in response.

**Trigger:** Decode asserts `fd_tid_sel_valid` with selected `fd_tid_sel`.

**Input data:** `fd_tid_sel`, `fd_tid_sel_valid` from Decode.

**Output data:** `fd_valid[]`, `fd_insts[]`, `fd_size`, `fd_tid` on `fetch_to_decode`.

**Pseudo code:**

```
// Decode selects thread
if fd_tid_sel_valid:
    tid = fd_tid_sel
    drain_count = 0
    while drain_count < decodeWidth && !fetchQueue[tid].empty:
        inst = fetchQueue[tid].pop_front()
        fd_valid[drain_count] = 1
        fd_insts[drain_count] = inst
        drain_count++
    fd_size = drain_count
    fd_tid = tid
```

> **Pull model:** Decode has visibility into per-thread fetchQueue status (`fd_tid_not_empty`, `fd_tid_count`) and selects the thread to drain. All instructions in one beat are from the same thread.

### 3.7 `bacResteer()` — Fetch Redirect

**Description:** Redirect BAC after misprediction or PC mismatch. Uses dedicated `bac_resteer` bundle with acknowledgment. The acknowledgment is a single-cycle registered pulse: set in `bac_resteer()`, committed by @update_ff, cleared next cycle. FetchCL buffers the ack via `bac_resteer_from_bac` CalleeIfcCL into `_bac_resteer_ack_buf[tid]`.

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

| Priority | Condition                                                       | Action                                                                                                                      |
| -------- | --------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| 1        | `bc_decode_block` / `bc_decode_unblock`                         | Update `stalls[tid].decode`                                                                                                 |
| 2        | `bc_commit_squash`                                              | `squashFromCommit()` → `doSquash()` + `removeInstsNotInROB`                                                                 |
| 3        | `bc_trap_pending`                                               | `fetchStatus[tid] = TrapPending`                                                                                            |
| 3a       | `TrapPending` && `trap_pending` cleared && not drain (10aeb168) | `fetchStatus[tid] = Running` (or `FtqWait` if FTQ empty) — requires the thread to be fetch-eligible (§3.11) so it is ticked |
| 4        | `dec_squash_valid` (if not already squashing)                   | `squashFromDecode()` → `doSquash()` + `removeInstsUntil`                                                                    |
| 5        | `checkStall(tid)`                                               | `fetchStatus[tid] = Blocked`                                                                                                |
| 6        | `Blocked`/`Squashing` → `Running`                               | Transition (or `FtqWait` if FTQ empty)                                                                                      |
| 7        | `FtqWait` && FTQ non-empty                                      | `Running`                                                                                                                   |

**`doSquash()` actions:**

```
doSquash(new_pc, tid):
    pc[tid] = new_pc
    fetchOffset[tid] = 0
    macroop[tid] = NULL
    decoder[tid].reset()
    fetchStatus[tid] = Squashing
    fetchQueue.flush_all(tid)         // StorageManager flush: head/tail reset, background FSM clears valid bits
    delayedCommit[tid] = true         // conservative: prevent interrupts during recovery
    resteering[tid] = false           // squash invalidates any pending resteer
    fetchBufValid[tid][0] = false     // invalidate both double-buffer entries
    fetchBufValid[tid][1] = false
    fetchBufMergeValid[tid] = false   // invalidate merge register
    faultPendingValid[tid] = false    // squash cancels deferred faults
    faultPendingData[tid] = 0
    onSquashOrResteer(tid)            // mark outstanding I-cache txn_ids for discard
```

### 3.9 Fault Handling

**Description:** Translation faults (reported by I-cache in `icache_resp_fault`) are embedded in a NOP DynInst and flow through the pipeline to Commit. Faults are deferred if the fetchQueue is full (no room for the fault-carrying NOP) or if `delayedCommit[tid]` is set (during micro-op sequences, faults must wait until the sequence completes).

**Trigger:** `icache_resp_fault != 0` in I-cache response (processed via reorder buffer, Section 2.6).

**Input data:** Fault, request pointer.

**Output data:** NOP DynInst with `fd_inst_fault = fault`, `fd_inst_is_macroop = 0`.

**Deferred fault mechanism:**

```
// In processIcacheResponse() when fault != 0:
if fault != NoFault:
    if fetchQueue.size >= fetchQueueSize || delayedCommit[tid]:
        // Defer: no room or in micro-op sequence
        fault_pending_valid[tid] = 1
        fault_pending_data[tid] = {fault, vaddr}
    else:
        buildInst(tid, NOP, fault=fault)
        fetchStatus[tid] = TrapPending

// Each cycle, check deferred fault before normal extraction
if fault_pending_valid[tid] && fetchQueue.size < fetchQueueSize && numInst < fetchWidth && !delayedCommit[tid]:
    buildInst(tid, NOP, fault=fault_pending_data[tid].fault)
    fault_pending_valid[tid] = 0
    fetchStatus[tid] = TrapPending
```

### 3.10 FTQ-Peek-Driven I-Cache Request (replaces Pipelined I-Cache Prefetch)

**Description:** Issue the (optional) second I-cache request from the **FTQ peek** — the next fetch target's `start_pc` line — so the I-cache request is ALWAYS the next FT's line, INCLUDING non-sequential targets (branch targets). This replaces the blind linear prefetch (`current_line + blkSize`), which was wrong whenever the next FT was non-sequential. **One request source per cycle per thread: demand XOR peek** — the single-slot `_next_caller_icache_req` is never a two-writer race.

**Trigger:** end of `tick()`, after the demand path. Suppressed if the demand path already issued this cycle (XOR invariant), or in wait states / resteering.

**Pre-conditions (all must hold):** peek valid AND NOT peek read-stall AND peek line != current fetch line (skip duplicate) AND no pending request for the peek line AND the peek line is not behind the current fetch position AND the I-cache linked buffer holds fewer than `max_outstanding - 1` requests (reserve a slot for demand).

**Pseudo code:**

```
issuePeekIcacheRequest(tid):
    if fetchStatus[tid] in {FtqWait, QuiescePending, IcacheAccessComplete}: return
    if resteering[tid]: return
    if icache_req_valid (demand already issued this cycle): return
    if !ftq_peek_valid(tid) || ftq_peek_read_stall(tid): return
    peek_line = cacheLineAlignPC(ftq_peek_start_pc)
    if peek_line == cacheLineAlignPC(pc[tid]): return      // duplicate of current line
    if peek_line < cacheLineAlignPC(pc[tid]): return       // peek behind
    if hasPendingRequest(tid, peek_line): return
    if icacheLinkedBuf.count >= max_outstanding - 1: return // reserve demand slot
    txn_id = allocate(tid, peek_line)
    icache_req_valid = 1; icache_req_vaddr = peek_line; icache_req_txn_id = txn_id
    // The peek advances via the same-cycle 3-action at the FTQ-pop sites
    // (each pop pairs with a peek-advance), NOT here — bounding the peek at
    // most ONE FT ahead of the head.
```

**Read-stall coupling (StorageManager 2nd peek port):** the SM's 1st read port (`pop_front`) may not advance the head PAST the peek. When the peek is positioned on the same entry as the head and no peek-advance is pending, the SM asserts an INTERNAL read-stall and the 1st port's `rdy` DEASSERTS (head is read but not advanced). When a peek-advance IS pending the same cycle, the **same-cycle 3-action** advances BOTH heads and deasserts the stall. See Frontend_Block_Spec §2.2 and ADR 0017.

**Dequeue coupling:** every FTQ-pop site (FT exhausted / control-miss) pairs the pop with a peek-advance so the SM performs the 3-action and never drops a pop.

### 3.11 SMT Fetch Policy

**Description:** Select which thread to fetch each cycle.

**Trigger:** Start of `tick()`, phase 2.

**Input data:** Per-thread `fetchStatus`, `iewInfo[tid].iqCount`/`ldstqCount` (for IQCount/LSQCount).

**Output data:** Selected `tid` for fetch.

**Eligibility:** Thread must be in `Running`, `IcacheAccessComplete`, `Idle`, `FtqWait`, `Squashing`, or `TrapPending`.

> **Eligibility notes (10aeb168):** `Squashing` and `FtqWait` are eligible so the thread is ticked and can take the transient-exit transitions (Squashing→Running/FtqWait, FtqWait→Running) — excluding them causes permanent deadlock. `TrapPending` is eligible so the per-thread fetch is ticked and can take the Priority-3a `TrapPending → Running/FtqWait` transition once the trap clears (see §3.8 and §6.3); otherwise `rv64ui-p-sd` deadlocks with the thread stuck in `TrapPending`.

**`fetchWidth` is a total per-cycle budget** shared across all threads. When `numFetchingThreads > 1`, sum of instructions across all selected threads must not exceed `fetchWidth`.

### 3.12 Interrupt Handling

**Description:** Check for pending interrupts from Commit.

**Trigger:** `bc_interrupt_pending[tid] == 1` and `delayedCommit[tid] == false`.

**Action:** Fetch stalls. Interrupt is handled by Commit; Fetch sees `bc_clear_interrupt[tid]` to resume.

### 3.13 Drain Stall

**Description:** Stop fetching from a thread at a safe drain point.

**Trigger:** `stalls_drain[tid]` from CPU (same-cycle, no pipeline register).

**Action:** `stalls[tid].drain = true`, `fetchStatus[tid] = Blocked`.

**Release:** `stalls_drain[tid]` deasserted by CPU.

**Drain sanity:** `isDrained()` checks: all fetchQueue per-thread lists empty, all threads Idle or Blocked with drain set, no `fault_pending_valid[tid]`, no `interruptPending`, `icacheLinkedBuf` all entries Free.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage                                  | Cycles | Function                                                                                                                                                                                                                                                                                       |
| -------------------------------------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **F0: PC Select + Buffer Check**       | 1      | Select thread with `hasEnoughData(tid)` (SMT policy). Compute `fetchAddr` from `pc[tid] + fetchOffset[tid]`. Check `fetchBufValid[tid][active]` and PC match. If miss or partial line needing shadow, issue I-cache request                                                                    |
| **F1: Pre-Decode + Build + PC Update** | 1      | Extract instruction bytes from `fetchBuf[tid][active]` at `fetchOffset`, merge with shadow if spanning line boundary, pre-decode (size/type), create DynInst, push to `fetchQueue`, compare pre-decode with FTQ entry prediction (combinational). Swap double-buffer on line boundary crossing |

### 4.2 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Signal Processing (checkSignalsAndUpdate)
    - Read backward bus signals
    - Update fetchStatus[tid]
    - Process drain stall (same-cycle from Commit)
  Phase 2: I-Cache Response Processing
    - Process all arrived I-cache responses (reorder, stale check)
    - Populate shadow fetchBuf when next-in-order response available
    - IcacheAccessComplete → Running transition
  Phase 3: Fetch Execution (fetch)
    - FTQ head read / range check
    - Inner instruction extraction loop (F0–F1)
  Phase 4: FTQ-Peek I-Cache Request (issuePeekIcacheRequest)
    - Issue the next-FT-line I-cache request from the FTQ peek (demand XOR peek;
      the linear prefetch pipelineIcacheAccesses was deleted by ADR 0017)
  Phase 5: Output Drain
    - Drain fetchQueue → toDecode (up to decodeWidth)
    - Round-robin across active, non-stalled threads
```

### 4.3 I-Cache Access Latency

| Event                | Latency           | Notes                                                                          |
| -------------------- | ----------------- | ------------------------------------------------------------------------------ |
| I-cache hit (L1I)    | 2–3 cycles        | Request → response (ITLB + cache access handled by I-cache)                    |
| I-cache miss         | Variable (10–40+) | Fetch continues with other cache lines; reorder buffer holds pending responses |
| Multiple outstanding | Pipelined         | 1 request/cycle/thread; responses arrive out-of-order, reordered by `txn_id`   |

### 4.4 Backward Bus Signal Delays

| Source → Destination     | Delay    | Notes                                                                 |
| ------------------------ | -------- | --------------------------------------------------------------------- |
| Commit → Fetch           | 1 cycle  | `commitToFetchDelay`                                                  |
| Decode → Fetch           | 1 cycle  | `decodeToFetchDelay` (via internal Frontend `decode_squash_to_fetch`) |
| Fetch → BAC              | 1 cycle  | `fetchToBacDelay` (via `bac_resteer` bundle)                          |
| Commit → Fetch (drain)   | 0 cycles | Same-cycle wire, bypasses pipeline register                           |
| IEW → Fetch (SMT policy) | 1 cycle  | `iewToFetchDelay`                                                     |

### 4.5 Fetch Redirect Timelines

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
           BAC asserts bac_resteer_ack (single-cycle registered pulse)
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
Fetch: I-cache request (vaddr, txn_id) → I-cache response → icacheLinkedBuf → shadow fetchBuf
    ↓
Fetch: Pre-decode from active fetchBuf (merge with shadow at line boundary) → buildInst() → fetchQueue
    ↓
Fetch: Drain fetchQueue → fetch_to_decode → Decode
```

### 5.2 I-Cache Miss Flow

> **Note:** ITLB translation and I-cache miss handling are performed entirely by the external I-cache. Fetch only issues virtual PC requests and consumes responses. Fetch does not track ITLB states or page table walks.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The wording "performed entirely by the external I-cache" is stale. ITLB translation and I-cache miss handling are performed by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component inside FrontendCL — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req`/`icache_resp` are aliased directly to O3CoreCL's external I-side interface. The signal names and the VA-only request / response semantics remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

```
Fetch detects buffer miss (active fetchBuf invalid or PC mismatch)
    → issue I-cache request (vaddr, txn_id) via icacheLinkedBuf.allocate()
    → select other thread with hasEnoughData() — this thread stalls
    → I-cache response arrives (out-of-order, matched by txn_id)
    → bypass: write directly to shadow fetchBuf if head entry
    → swap active/shadow → IcacheAccessComplete → Running → instruction extraction resumes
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
Fetch extracts instruction -> pre-decode (is_branch, is_call, is_return, is_uncond, branch_type)
    -> read prediction from FTQ entry (pred_taken, pred_target)
    -> compare pre-decode with prediction
    Non-branch + pred_taken:  control miss -> pt_bac_resteer_req_valid, pt_ftq_pop_req, pt_ftq_clear_head_history
    Match:                    continue normally (BAC auto-cleanup on popHead())
    Mismatch:                 bacResteer(correct_target, tid) -> BAC handles all BPU state internally
```

### 5.5 Fault Flow

> **Note:** Translation faults are reported by the I-cache in `icache_resp_fault`. Fetch never interfaces directly with the ITLB.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The "reported by the I-cache" wording is stale. Translation faults are reported by the **external memory system** (pyo3_cpu_cl.py) — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` (carrying the VA) is aliased directly to O3CoreCL's external I-side interface, and the external MMU/cache model returns faults via `icache_resp_fault`. The signal name `icache_resp_fault` and the fault-reporting mechanism remain correct per ADR o3_core 0002 and are unchanged; only the *who reports the fault* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

```
I-cache response with fault != 0
    → fetchQueue has room: buildInst(NOP, fault) → TrapPending
    → fetchQueue full: fault_pending_valid=1 → retry next cycle → TrapPending
    → NOP DynInst flows: Fetch → Decode → Rename → IEW → Commit (handles fault)
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread Fetch FSM (9 States)

```
                        +-----------+
                        |   Idle    |<------------------+
                        +-----+-----+                   |
                              | thread activated        |
                              v                         |
          +-------------------+-------------------+     |
          |                   |                   |     |
     +----v----+    +---------v--------+    +-----v-------+
     | Running  |--->|IcacheAccessComplete|  | Squashing   |<-------+
     +----+----+    +---------+--------+    +-----+-------+        |
          |                   |                   |                 |
          | buffer miss       | data ready        | squash done     |
          | (no pending)      | (next cycle)      |                 |
          +-------> ?         v                   |                 |
          |         |    +----+----+               |                 |
          |         |    | Running |<--------------+                 |
          |         |    +---------+                                 |
          |                                                     |
          +---->+--------+                                      |
                | Blocked |<-------------------------------------+
                +---+----+
                    |
                +---v--------+
                | FtqWait    |
                +------------+
                    |
                +---v--------+    squash
                | NoGoodAddr |-----------+
                +------------+           |
                +---v--------+           |
                |QuiescePending|---------+
                +------------+     squash
                +---v--------+
                |TrapPending |---------+
                +------------+         |
                                       |
                       +---------------+
```

> **Note:** `ItlbWait`, `IcacheWaitResponse`, and `IcacheWaitRetry` states are removed. ITLB and I-cache miss handling are external to the Fetch block. Fetch issues I-cache requests and consumes responses via the reorder buffer mechanism (Section 2.6). `IcacheAccessComplete` is the only I-cache-related state — a transient state indicating data is available.

### 6.2 State Descriptions

| State                  | Encoding | Description                                                                                                                      |
| ---------------------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `Running`              | 0        | Normal fetch. Instructions extracted from fetch buffer, pushed to fetchQueue. May issue I-cache requests for missing cache lines |
| `Idle`                 | 1        | No work. Transitions to `Running` on activation                                                                                  |
| `Squashing`            | 2        | Being squashed/redirected. FetchQueue flushed, decoder reset. Transitions to `Running`/`FtqWait` next cycle                      |
| `Blocked`              | 3        | Drain stall from Commit. No fetchQueue drain                                                                                     |
| `TrapPending`          | 5        | Fault pending. Stalls until Commit handles or squash redirects                                                                   |
| `QuiescePending`       | 6        | Quiesce instruction detected. Woken by `wakeFromQuiesce(tid)`                                                                    |
| `IcacheAccessComplete` | 10       | Transient: I-cache data available for the next-in-order cache line. Resolves to `Running` at next cycle boundary                 |
| `FtqWait`              | 11       | Waiting for FTQ entry (decoupled mode). Transitions to `Running` when FTQ non-empty                                              |
| `NoGoodAddr`           | 12       | Translated address outside physical memory. Stalls until squash                                                                  |

### 6.3 State Transition Table

| Current State          | Condition                                                   | Next State             | Action                                                                                    |
| ---------------------- | ----------------------------------------------------------- | ---------------------- | ----------------------------------------------------------------------------------------- |
| `Running`              | I-cache buffer miss, no pending request for this line       | `Running`              | Issue I-cache request (vaddr, txn_id); continue fetching from other available cache lines |
| `Running`              | I-cache buffer miss, pending request exists                 | `Running`              | Wait for response; continue fetching from other available cache lines                     |
| `Running`              | I-cache response with fault                                 | `TrapPending`          | Create fault-carrying NOP DynInst                                                         |
| `Running`              | Commit squash                                               | `Squashing`            | `doSquash()`                                                                              |
| `Running`              | Decode squash                                               | `Squashing`            | `doSquash()`                                                                              |
| `Running`              | Drain stall                                                 | `Blocked`              | `checkStall()` returns true                                                               |
| `Running`              | Quiesce instruction                                         | `QuiescePending`       | Halt fetch                                                                                |
| `IcacheAccessComplete` | Next cycle boundary                                         | `Running`              | Single-phase FSM: registered transition                                                   |
| `Squashing`            | Next cycle, no squash/block                                 | `Running` or `FtqWait` | `FtqWait` if FTQ empty                                                                    |
| `Blocked`              | Drain stall released                                        | `Running` or `FtqWait` | `FtqWait` if FTQ empty                                                                    |
| `FtqWait`              | FTQ non-empty                                               | `Running`              | `ftq_empty[tid]=0`                                                                        |
| `TrapPending`          | Commit squash                                               | `Squashing`            | New squash overrides                                                                      |
| `TrapPending`          | `trap_pending` cleared && not drain (Priority 3a, 10aeb168) | `Running` or `FtqWait` | `FtqWait` if FTQ empty; requires the thread to be fetch-eligible (§3.11) so it is ticked  |
| `QuiescePending`       | `wakeFromQuiesce(tid)`                                      | `Running`              | Per-thread wake                                                                           |
| `NoGoodAddr`           | Squash arrives                                              | `Squashing`            | New PC redirect                                                                           |
| `Idle`                 | Thread activated                                            | `Running`              | Via `clearStates(tid)`                                                                    |
| Any                    | `bc_trap_pending[tid]`                                      | `TrapPending`          | If not in wait state                                                                      |

### 6.4 Global Status

| Status     | Condition                                                                                 |
| ---------- | ----------------------------------------------------------------------------------------- |
| `Active`   | Any thread in `Running`, `Squashing`, `IcacheAccessComplete`, `FtqWait`, or `TrapPending` |
| `Inactive` | All threads in `Idle`, `Blocked`, `NoGoodAddr`, or `QuiescePending`                       |

> **10aeb168:** `FtqWait` and `TrapPending` were added to the `Active` list (and  
> removed from `Inactive`) so a thread in either state is ticked and can take  
> its exit transition — mirroring the eligibility change in §3.11. A thread  
> parked in `TrapPending` after the faulting NOP flows to Commit must still be  
> ticked so the Priority-3a transition can fire once `trap_pending` clears;  
> otherwise the thread is never restored and the core deadlocks.

### 6.5 Reset and Initialization

| State                      | Reset Value              |
| -------------------------- | ------------------------ |
| `fetchStatus[tid]`         | `Idle`                   |
| `pc[tid]`                  | `cpu->pcState(tid)`      |
| `fetchOffset[tid]`         | 0                        |
| `fetchBufPC[tid][0..1]`    | 0                        |
| `fetchBufValid[tid][0..1]` | false                    |
| `fetchBufActive[tid]`      | 0                        |
| `fetchBufMergeValid[tid]`  | false                    |
| `fetchBufMergeLen[tid]`    | 0                        |
| `macroop[tid]`             | NULL                     |
| `delayedCommit[tid]`       | false                    |
| `stalls[tid].decode`       | false                    |
| `stalls[tid].drain`        | false                    |
| `resteering[tid]`          | false                    |
| `fault_pending_valid[tid]` | false                    |
| `fetchQueue`               | empty (all entries Free) |
| `icacheLinkedBuf`          | empty (all entries Free) |
| `nextTxnId`                | 0                        |
| `instSeqNum`               | 0                        |
| `interruptPending`         | false                    |

Thread activation: `clearStates(tid)` resets per-thread state, sets `fetchStatus[tid] = Running`, adds thread to SMT priority arbiter.

---

## 7. Design Parameters

| Parameter                  | Default                        | Description                                                                                                                                                                                                                                                    |
| -------------------------- | ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fetchWidth`               | 8                              | Max instructions fetched per cycle (shared across threads)                                                                                                                                                                                                     |
| `decodeWidth`              | 8                              | Max instructions drained to decode per cycle                                                                                                                                                                                                                   |
| `fetchQueueSize`           | 16                             | Per-thread fetchQueue soft quota (≥ `2 × MaxWidth`)                                                                                                                                                                                                            |
| `numInsts`                 | `CacheLineWidth / minInstSize` | Max instruction chunks per cache line (derived)                                                                                                                                                                                                                |
| `numThreads`               | 1                              | Hardware threads (≤ `MaxThreads`)                                                                                                                                                                                                                              |
| `numFetchingThreads`       | numThreads                     | Threads fetched per cycle                                                                                                                                                                                                                                      |
| `fetchPolicy`              | RoundRobin                     | SMT arbitration policy                                                                                                                                                                                                                                         |
| `maxFTPerCycle`            | 4                              | Max FTQ entries consumed per cycle                                                                                                                                                                                                                             |
| `maxTakenPredPerCycle`     | 1                              | Max taken predictions consumed per cycle                                                                                                                                                                                                                       |
| `minInstSize`              | 2                              | Minimum instruction byte size (2 for RVC, 4 for base RISC-V). **GRILL DECISION 3 (2026-08-13):** becomes misa.C-dependent — `2 if misa.C else 4` (IALIGN=16 vs 32); the IALIGN=32 case also raises the instruction-address-misaligned fault on a 2-mod-4 fetch |
| `maxInstSize`              | 4                              | Maximum instruction byte size                                                                                                                                                                                                                                  |
| `cacheBlkSize`             | 64                             | I-cache block size in bytes                                                                                                                                                                                                                                    |
| `maxOutstandingIcacheReqs` | 4                              | Max outstanding I-cache requests per thread (soft quota in shared linked buffer)                                                                                                                                                                               |
| `commitToFetchDelay`       | 1                              | Pipeline register delay (cycles)                                                                                                                                                                                                                               |
| `decodeToFetchDelay`       | 1                              | Pipeline register delay (cycles)                                                                                                                                                                                                                               |
| `fetchToBacDelay`          | 1                              | Pipeline register delay (cycles)                                                                                                                                                                                                                               |
