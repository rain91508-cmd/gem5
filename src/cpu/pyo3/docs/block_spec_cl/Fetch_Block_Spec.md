# Fetch Block — Block Specification

> **Parent spec:** [Frontend\_Block\_Spec.md](Frontend_Block_Spec.md)  
> **Top spec:** [HW\_Friendly\_O3\_Architecture\_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)  
> **Sibling specs:** [BAC\_Block\_Spec.md](BAC_Block_Spec.md), [FTQ\_Block\_Spec.md](FTQ_Block_Spec.md), [BPredUnit\_Block\_Spec.md](BPredUnit_Block_Spec.md)  
> **gem5 reference:** `src/cpu/o3/fetch.hh`, `src/cpu/o3/fetch.cc`

---

## 1. Interfaces and Signals

### 1.1 FTQ → Fetch: head delivery — DELETED (ADR-0052 D13 ruling 1, 2026-10-18)

**What was removed.** `ftq_to_fetch` (the combinational head delivery: `ftq_head_entry`, `ftq_head_valid`,
`ftq_entry_count`, `ftq_empty`, `ftq_head_ready`) and, on Fetch's side, the per-thread **cached head** that held
the last delivered entry — Fetch's `_state_ftq_head`, its pending buffer, `_pending_clear_ftq_head`,
`_head_ft_stamp` and the `_pending_ftq_*` head latch. `FTQHeadEntry` survives as the type of the peek response (BAC's own `read_head` port was deleted
by task #109: wired and never called), not as anything Fetch stores.

**What replaced it.** Two things, and neither is a head view:

- **The request cursor's presentation** (FTQ §1.2): the front end's only read of the queue. A seated cursor *is*
  an unconsumed presentation, and requesting from it — allocate the prefetch entry, raise the I-cache request,
  consume the cursor — happens in one cycle or not at all (ADR-0052 D15).
- **The assemble stage's FT stamp** (§2.1, §2.6): the `{start_pc, end_pc, bb_idx, window_base, slots_valid,
  pred_target, is_branch, term_kind, term_slot}` created when the target was *requested* and travelling with its
  bytes into `AB0`/`AB1`. The stamp is what says which fetch target a stage holds, and it is the only head view
  the walk has: the attribution and the terminal the walk stops at both read it (Fetch §3.1).
  `term_kind`/`term_slot` are the terminal as BAC stated it (ADR-0052 D16) — the assembly consumes the **position**
  instead of deriving one from `end_pc`, and it derives no address from it either: where execution continues is
  the queue's decision, not one the stage makes. **Encoding (G1):** `term_slot` is a 4-bit spec field holding
  0–15; the spec encoding has **no `-1` sentinel** as a live value. A stamp with no boundary in view carries
  `term_kind=NO_TERMINAL` with an **inert slot** that no exit test reads as a position — exit-ness is gated on
  `term_kind`, never on a slot comparison against a sentinel. (The CL's out-of-band `-1` defaults and `>= 0`
  guards are not part of the spec encoding and are retired with the sentinel; this is a spec-encoding statement,
  not a claim that the CL already uses a 4-bit field.) A terminal-less FT is a different case: its boundary is
  the window edge, and its `term_slot` is the window's last granule (§3.3).

**Why, not what.** The cached head was a copy of a target the queue could destroy. The FTQ's push ran earlier in
the cycle than Fetch dispatched a squash, so a delivery could name the very head the redirect was killing;
ADR-0052 D11 made the clear consume the in-flight push, D12's registered ledger still livelocked `median` on the
same class, and D13's ruling is the user's model statement: *"in my model there should be no cached FTQ head,
only the AB (assembly buffer)"*. With no copy there is nothing to keep honest, and the compensations that existed
to hide the disagreement — an in-flight name ban with a two-cycle age, a walk skip, `_stage_names_head`, and
`FtqWait`'s veto of the request port — deleted with it. See FTQ §8 for the same deletion from the queue's side.

**Consequences for the interface.** There is no `ftq_head_ready` gating signal and no "FTQ empty" status for
Fetch to park in: a cycle whose `AB0` is empty, unstamped, or held under a **fault seal** simply writes no status
(ADR-0052 D9.4
ruling (1), D14 rule 1) — the refusal lives at the request port, not in a state. The per-thread tick request
carries only the **peek** fields (`pt_ftq_peek_*`); the head fields (`pt_ftq_head_valid`,
`pt_ftq_head_start_pc`, …) are deleted (D13 ruling 1).

### 1.2 Fetch → FTQ: Dequeue Control (Combinational)

| Signal                               | Width              | Description                                                                                                                                     |
| ------------------------------------ | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `pop_head_req_valid`                 | 1                  | Request to free the queue's head position. **Raised by exactly one event: an assemble-stage fill** (§2.6, ADR-0052 D13 ruling 3, D14 rule 3). Consumption, retirement, abandonment, a pointer that has walked off the assembled stage, and a fault DynInst retired from a stage all raise nothing |
| `pop_head_req_tid`                   | ThreadIdWidth      | Thread ID                                                                                                                                       |
| `pop_head_req_end_pc`                | AddrWidth          | **Report only.** The keying boundary of the target the fill claims, compared with the queue head to count `pop_name_mismatch`. It may not choose, refuse or retry an entry — the pop is positional, because a fetch target's endpoints are not identities (a redirect moves `start_pc`, a re-form under a newer prediction moves `end_pc`) |
| ~~`pop_head_resp_valid`~~            | — | **DELETED (ADR-0052 D13 ruling 5).** See FTQ §1.4: the pop's only failure case read a bit that only the pop's own same-cycle clear could clear, and its response was read by nobody. The pop is unconditional, so a request is the whole conversation |
| ~~`pop_head_resp_success`~~          | — | **DELETED (ADR-0052 D13 ruling 5)** |
| ~~`pop_head_resp_fail_reason`~~      | — | **DELETED (ADR-0052 D13 ruling 5)** — its one encoding was "0: `bpu_history_valid` still set", and that field no longer exists (FTQ §3.1) |
| ~~`ftq_clear_head_history[MaxThreads]`~~ | — | **DELETED (ADR-0052 D13 ruling 5).** It cleared `bb_idx` and `bpu_history_valid` on the head entry before `popHead()`. Neither is clearable now, and the law it protected — never zero `bb_idx`, because a cleared row silently trains row 0 — survives as a prohibition (FTQ §4.5) |
| ~~`ftq_invalidate[MaxThreads]`~~     | — | **No producer.** The FTQ keeps an `invalidate_ifc` callee (it is the only writer of the `Invalid` status), but nothing in the composed front end asserts it: Fetch never carried an "invalidate the FTQ" flag on any request, and since ADR-0052 D16 it carries no resteer request at all (§1.7); a squash reaches the queue through BAC's `ftq_squash` (FTQ §3.4, §5.2 T9) |
| `ftq_peek_peek[MaxThreads]`          | `FTQHeadEntry` | **The presentation** — the fetch target at the request cursor's seat (FTQ §1.2). It is Fetch's only read of the queue, and it is what the requester stamps its prefetch entry from. Three cursor seat states, one observable: NEVER-SEATED names the head, SEATED names its node, PARKED names nothing (ADR-0052 D13 ruling 2 and its measurement) |
| `ftq_peek_valid[MaxThreads]`         | MaxThreads         | The presentation names an entry. `0` covers both "queue empty" and "cursor parked on a non-empty queue" — the two are different states and are distinguished inside the storage manager, not by Fetch |
| ~~`ftq_peek_read_stall[MaxThreads]`~~ | — | **Deleted (ADR-0052 D9.2):** the pop no longer consults the request cursor, so there is no stall to report |
| `ftq_peek_advance[MaxThreads]`       | MaxThreads         | Consume the presentation and move the cursor. Raised **only** in the same cycle as the allocation and the I-cache request for the target it names (ADR-0052 D15) — so it is the handshake's accept, never a step-over. See §3.10 |
| `ftq_peek_reset[MaxThreads]`         | MaxThreads         | Re-seat the request cursor on the current head (squash / ledger destroy); idempotent per thread and honoured as a **standing request** when a head exists (ADR-0052 D9.2) |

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
| `fd_inst_seqnum`                     | SeqNumWidth (≥48)      | Global instruction sequence number — assigned at drain to Decode (§3.6), counter starting at 1; `buildInst` carries 0 as a placeholder (G10b)                                                                                                                                                                                                                                                                                                                                                                                                                                            | Fetch  |
| `fd_inst_tid`                        | ThreadIdWidth          | Thread ID                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | Fetch  |
| `fd_inst_pc`                         | AddrWidth              | Instruction PC address — **a description of the assembly pointer's position** (the staged window's base plus the granule the pointer names, ADR-0052 D16), never stored state and never a decision: nothing in the assembly reads an address to choose where to assemble                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | Fetch  |
| `fd_inst_pred_pc`                    | AddrWidth              | Predicted next PC — the **pair** that steered fetch, written together with `fd_inst_pred_taken` from the staged target's stated terminal: the target's predicted target where that terminal is `TAKEN` on this instruction, the sequential fall-through everywhere else (§3.5, ADR-0052 D16)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Fetch  |
| `fd_inst_pred_taken`                 | 1                      | Branch predicted taken. **Exit-scoped**: true only on the instruction the target's terminal lands on (key slot `>= term_slot`), so a non-exit instruction inside a taken target never inherits the prediction (§3.5, delta §2.1)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | Fetch  |
| `fd_inst_fault`                      | FaultWidth (8–16)      | Fault encountered during fetch/translation (`NoFault` for normal)                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Fetch  |
| `fd_inst_bb_idx`                     | BasicBlockIdxWidth (8 bits) | The BB row the instruction is attributed to — carried on every DynInst so Decode can forward the anchor to BAC (`dec_bpu_bb_idx`) and the ROB can carry it to Commit for the `bc_commit_bb_idx` BTB-training walk. **Populated by `build_inst` from the assemble stage's FT stamp**, i.e. the row of the generation that was *requested* (ADR-0052 D13 ruling 4), not from a copy of the queue's head (deleted, §1.1) and not inherited from an earlier branch (deleted, delta §1.2: every FT carries the index the BPU returned for it). One consequence is accepted rather than discovered: when BAC re-forms the same range under a fresh row, Fetch assembles it with the row of the generation that got requested and does not notice. For the straddle the row comes from the **successor's** stage stamp, which is sound because a target cannot be re-formed before its predecessor is released (§3.3, FTQ §1.2). **2026-08-16 (rv64vv arc):** this field was previously undocumented (a spec gap — Decode §3.3 used `inst.bb_idx` but the Fetch carrier was missing). | Fetch  |
| `fd_inst_size`                       | InstSizeWidth (8)      | Instruction byte size                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | Fetch  |
| `fd_inst_fetch_tick`                 | TickWidth              | Carried at 0 / unpopulated (G10b): built as 0 by Fetch, assigned nowhere, and forwarded unchanged by Decode — it is NOT a cycle timestamp in the CL                                                                                                                                                                                                                                                                                                                                                                                                                           | Fetch  |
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

Fetch issues requests at a **fetch-target window** granularity, not a cache-line one. The I-cache response
wire stays line-wide: Fetch's usable value is the **window extracted from the full-line payload by
shift-and-mask** (ADR-0052 D2), not `FT_SIZE` bytes back. The line is not a front-end concept (ADR-0052 D7):
Fetch aligns to and asks for `FT_SIZE`, and the memory system's line width never enters a Fetch decision.

**Fetch → I-Cache (request):**

| Signal              | Width         | Description                                       |
| ------------------- | ------------- | ------------------------------------------------- |
| `icache_req_valid`  | 1             | Cache request valid                               |
| `icache_req_ready`  | 1             | Cache ready to accept                             |
| `icache_req_vaddr`  | AddrWidth     | Virtual address, **aligned to the requested width** — for the front end, `align_down(start_pc, FT_SIZE)` (ADR-0052 D1/D2) |
| `icache_req_size`   | log2(CacheBlkSize)+1 | **The width wanted** (ADR-0052 D2). A power-of-two divisor of the line. It is a memory fact, not a fetch-target fact: the cache is never told about fetch targets, BB rows or predictions, and the FT's own byte count is computed locally by Fetch from the stamp it holds |
| `icache_req_tid`    | ThreadIdWidth | Thread ID                                         |
| `icache_req_txn_id` | TxnIdWidth    | Transaction ID for out-of-order response matching. **In this model the allocated prefetch-buffer index IS the `txn_id`** (ADR-0052 D9.1/D14), which is what makes "which entry does this response belong to" a lookup rather than an inference — and why a slot may not be freed while its transaction is outstanding |

**I-Cache → Fetch (response):**

| Signal               | Width          | Description                      |
| -------------------- | -------------- | -------------------------------- |
| `icache_resp_valid`  | 1              | Response valid                   |
| `icache_resp_ready`  | 1              | Fetch ready to accept           |
| `icache_resp_data`   | CacheLineWidth | The requested **window** of the line, as a shift-and-mask of a full-line payload (ADR-0052 D2); the fill from memory is always a whole line |
| `icache_resp_txn_id` | TxnIdWidth     | Transaction ID (matches request) |
| `icache_resp_fault`  | FaultWidth     | Translation fault (0 = no fault) |
| `icache_resp_fault_addr` | AddrWidth | The faulted WINDOW's base VA — the fault identity carried in buffer entries. NOT the `mtval` value by itself: the fault-DynInst builder stamps `FaultInfo.fault_addr` = `max(inst_pc, window_base)` = the faulting fetch access VA (F1 class table + RISC-V priv §3.1.17/§4.3.1; **P13 amendment 2026-11-23** overturns the old "window's address rather than the current PC" rule) |

**One request per fetch target** (ADR-0052 D8): two fetch targets that name the same window each get their own
request and their own prefetch-buffer entry. Duplicate fetches of one window are **legal traffic**, not a bug, and
Fetch's address dedup that used to suppress them is deleted — any correctness argument that leaned on "we would
never ask twice" is void. Coalescing survives only inside the cache (same line, same width).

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

> **The request is held when refused (#129, 2026-10-25).** `icache_req_ready = 0` does not
> drop the request: it is kept in one persistent pending slot with its `txn_id`, and
> re-presented unchanged until accepted. While the slot is occupied, every per-thread
> requester receives `pt_icache_req_blocked = True` and returns **before** allocating a
> prefetch-buffer entry or advancing the cursor, so a refused target is asked for later,
> never skipped, and one slot has one writer by construction. A squash of the holding
> thread clears the hold **and frees the entry the never-sent request had allocated**
> (`abandon_unsent_icache_entry`): no response will ever drain it, so leaving it
> `Discarded` would leak the slot. This is the law the TB's outstanding-cap responder
> exercises; with a responder that never refuses, the hold is empty and the behavior is
> byte-identical to the old per-cycle buffer.

> **Note:** ITLB translation is handled internally by the I-cache. Fetch never sees physical addresses or ITLB states. Translation faults are reported in the I-cache response via `icache_resp_fault`.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The "handled internally by the I-cache" wording above is stale. ITLB translation is now handled by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` (carrying the VA) is aliased directly to O3CoreCL's external I-side interface. The signal names (`icache_req`, `icache_resp`) and `icache_resp_fault` fault-reporting mechanism remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

### 1.7 Fetch → BAC resteer — DELETED (ADR-0052 D16, 2026-10-21)

**What was removed.** The whole Fetch→BAC correction leg: Fetch's request bundle
(`bac_resteer_req_valid`/`_pc`/`_tid`/`_bb_idx`), the caller port that fired it, the per-thread response fields that
carried it up from the assembly, the dispatch arm that turned a response into a BAC request, and the counter that
counted it. Fetch now sends BAC nothing.

**What replaced it.** Ownership of every front-end correction moved to the stages that can *name a causing
instruction*: a control miss (a predicted-taken exit whose instruction is not a control) is Decode's Case 1 alone, a
target disagreement is Decode's Case 2, a discontinuity in the assembled stream is Decode's stream-continuity check,
and a retired mispredict or trap is Commit's squash. Each of those already reaches BAC through its own path, so the
deleted leg was a second owner of one repair — and it was the weaker owner, because the assembly had no full decode
and could only ever act on a pre-decode fact (ADR-0052 D16). The cost of the transfer is stated rather than assumed:
where the leg once stopped a wrong path before it was fetched, the same event now costs a decode squash and the
younger work it discards. That cost is **unmeasured**, not saved — the leg's counter read 0 on every workload, so no
figure exists either way.

**What #116 finished.** The leg's other half — BAC's resteer *input*, its resteer buffer,
the tick leg that consumed it, and the acknowledgment it answered — was deleted on
2026-10-22. An input whose only producer has been removed is not a dormant protocol; it is
a surface that reads like one, and its own suite keeps it green while pinning an interface
instead of a behaviour. Nothing in either block mentions the leg as live any more
(BAC v2 §1.4).

### 1.8 Fetch ← BAC: `bac_resteer_ack` — DELETED (ADR-0052 D16 #116, 2026-10-22)

BAC used to answer a resteer request with a single-cycle registered pulse, which FetchCL
buffered into a per-thread ack buffer. After §1.7 raised no request, the pulse could not
arrive, nothing consumed the buffer, and the outstanding-resteer flag it gated was
already stuck false. #116 removed the port, the buffer, the flag and the response field
that carried them, together with the message module that held the request and the
acknowledgment's structures.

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
| ~~`stalls_drain[tid]`~~ | — | **DELETED (G5/U1).** The drain-stall signal and the `stalls[tid].drain` flag are gone (removed 2026-10-01); `StallFlags` carries only `decode` |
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
| `fetchStatus[tid]`          | 4-bit enum               | FSM state (see Section 6 — `FtqWait` is deleted, so the state count is not the v1 nine)                                                                        |
| **Assembly pointer**            | granule index over the two stages | **The position assembly is filling next, expressed inside the two assemble stages and nowhere else** (ADR-0052 D16; CONTEXT.md **Assembly pointer**). It names a stage and a granule of that stage, and it is the arbiter of what is assembled next: it advances by the width of the instruction just assembled, it is **seated** at a target's own first granule by every act that makes a new target the `AB0` content (a fill, or a shift of a target the assembly had not entered), **translated** by one stage by a shift of a target it HAD entered (the straddle, whose tail was the look-ahead's first granule) so the straddled instruction is emitted exactly once, and **un-seated** by a squash. An address is never this state: what the walk sits on is a position, and an instruction's address is a *description* of it. A target may begin mid-window — a taken exit's successor starts wherever the target landed — so seating is the target's first granule, not granule 0 |
| ~~`pc[tid]`~~                  | —                        | **DELETED (ADR-0052 D16, 2026-10-21).** The per-thread assembly PC. It was D14 rule 4's arbiter stated as an address, and an address in the assembly is always a decision waiting to be made: the PC-valued assignments that read a range and the PC-valued assignments that jumped were the same defect. The **Assembly pointer** above is the arbiter D14 rule 4 asked for, expressed in the unit the stages actually have |
| ~~`fetchOffset[tid]`~~         | —                        | **DELETED with the assembly PC (ADR-0052 D16).** A second stored position that had to be kept in step with the first. The offset into the assembled stage is now read off the pointer (granule × granule width) and reported to the tick response as a computed view |
| `AB0` / `AB1` (`fetchBuf[2]`) | window bytes × 2       | **The two assemble stages, with FIXED roles** (ADR-0052 D14 rule 1, D3): `AB0` always holds the older bytes — the fetch target being assembled — and `AB1` always holds the successor whose first granule completes a straddle. Each holds one target's bytes, one window's worth (`FT_SIZE`), and that target's **FT stamp** |
| `fetchBufPC[2]`             | AddrWidth × 2            | The window each stage's bytes were fetched for (`align_down(start_pc, FT_SIZE)`)                                                                                |
| `fetchBufValid[2]`          | 2                        | The slot's **stored state: `E` or `V` only**. `E` holds no valid information; a `V` slot holds a fetch target. `C` — "this valid slot's target was used by the assembly in THIS cycle" — is a *combinational* condition, cleared at the top of every tick and never registered (ADR-0052 D14 rule 1) |
| `abUsed[2]`                 | 2                        | The `C` flags above. `E\|V → V` on a fill; `V → E` when the slot is `C` and no fill lands in it. **Abandonment counts as used**: reaching the target's stated terminal, a pointer that has walked off the assembled stage (the window edge), a look-ahead whose whole target the straddle spent, or a retired fault all set `C`. Only `do_squash` forces a slot to `E` directly (D14 rule 2) |
| ~~`fetchBufActive[tid]`~~   | —                        | **DELETED (ADR-0052 D14 rule 1).** The rotating "which stage is active" index. The roles are the stages, so there is no index to keep in step with anything; say `AB0`, not "the active slot" |
| ~~`fetchBufMerge[tid]`~~    | —                        | **DELETED (ADR-0052 C1/D9.4).** The merge register that stitched an instruction spanning a **cache-line** boundary. A line is not a front-end granularity (§1.5, ADR-0052 D7), and the crossing case that actually happens — an instruction spanning a **fetch-target** boundary — is the straddle, assembled from `AB1` in the predecessor's cycle (§3.3) |
| ~~`fetchBufMergeValid[tid]`~~, ~~`fetchBufMergeLen[tid]`~~ | — | **DELETED with the merge register** (`_pending_fetch_buf_merge{,_valid,_len}`, `_prepare_merge` and the `remaining == 0` boundary rotation). ADR-0052 C1 deletes them rather than proving them unreachable |
| ~~FT carry (`_hold_ft_carry` / `_carry_due` / `_complete_ft_carry`)~~ | — | **DELETED (ADR-0052 D9.4; CONTEXT.md, "FT carry").** The two-byte residue plus its latch/complete/drop cycle. It was a third place bytes lived; `AB0`/`AB1` hold everything the walk reads, and a straddle completes from `AB1` in the predecessor's cycle |
| `macroop[tid]`              | MacroopIdWidth           | Current macro-op being expanded (0 if none)                                                                                                                   |
| `delayedCommit[tid]`        | 1                        | Prevents interrupt handling during micro-op sequences                                                                                                         |
| **Fault seal**                | 1 per thread             | **A synchronous fetch fault is an exit, and the cycle that surfaces or delivers one seals the thread** (ADR-0052 D17; CONTEXT.md **Fault seal**). While sealed the assembly does not run, so no stage motion can seat the **Assembly pointer** — which is the point: the target that shifts in behind a fault is a window the execution stream can no longer reach, and it often carries the same fault. Only a squash un-seals. A seal is NOT the `TrapPending` status: that status is released by the very next cycle's priority chain (§3.8), so it could not hold the assembly still across the wait. The delivery of a held (deferred) fault is not blocked by the seal, or the fault it is waiting for would never arrive. Counted as `fetch_fault_seal_cycles`, which is **not a want-0 number**: it replaces a stall that used to be an accident of comparing an address against a staged range |
| ~~`resteering[tid]`~~       | —                        | **DELETED (ADR-0052 D16 #116).** "Outstanding resteer awaiting acknowledgment." Nothing had set it since §1.7 removed the request, so the request veto that read it (§3.10) never fired — a guard that cannot fire is not a safeguard, it is a claim about a protocol that no longer exists. The veto went with the flag |
| `fault_pending_valid[tid]`  | 1                        | Deferred translation fault waiting                                                                                                                            |
| `fault_pending_data[tid]`   | FaultDataWidth           | Fault and request data for deferred injection                                                                                                                 |
| `stalls[tid].decode`        | 1                        | Decode backpressure active                                                                                                                                    |
| ~~`stalls[tid].drain`~~      | —                        | **DELETED (G5/U1).** No drain-stall flag exists; `StallFlags` carries only `decode` |
| `issuePipelinedIfetch[tid]` | 1                        | Pipelined I-cache prefetch requested this cycle                                                                                                               |
| ~~`_bac_resteer_ack_buf[tid]`~~ | —                    | **DELETED (ADR-0052 D16 #116)** with the port of §1.8: a buffer for an acknowledgment that no longer has a request to answer |

**No cached FTQ head appears in this table** — that is the point (§1.1, ADR-0052 D13 ruling 1). The only thing
in Fetch that says "the fetch target now" is the stamp latched off `AB0` when the walk settles a slot, and it is
a copy of the bytes' own provenance, not a copy of the queue.

### 2.2 Global State

| Variable            | Type              | Description                                                                                                                                                                                   |
| ------------------- | ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `instSeqNum`        | SeqNumWidth (≥48) | Global instruction sequence counter (monotonically increasing, SMT-shared)                                                                                                                    |
| `numInst`           | log2(MaxWidth+1)  | Instructions fetched this cycle (shared budget across threads)                                                                                                                                |
| `wroteToTimeBuffer` | 1                 | Activity flag: instructions were fetched or drained                                                                                                                                           |
| `interruptPending`  | 1                 | Interrupt pending (FullSystem only)                                                                                                                                                           |
| `globalStatus`      | 1                 | Active/Inactive (§6.4)                                                                                                                                                                        |
| `fetchQueue`        | StorageManager    | Shared DynInst FIFO pool with per-thread linked lists (see Section 2.3)                                                                                                                       |
| `icacheLinkedBuf`   | LinkedBuffer      | The **prefetch data buffer** — the ledger (§2.6). Shared pool with per-thread linked lists                                                                                                    |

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

**RoundRobin-only as implemented (G10p).** Only `RoundRobin` exists in the CL. Its order is the fixed
list order (`[0, 1, …, MaxThreads-1]`), one turn per thread per cycle, with **no cross-cycle rotation**:
the priority index resets to 0 on every selection, so "rotating" describes neither the list nor the pointer.
`IQCount` and `LSQCount` are **future policies, not current ones** — the CL implements neither, and their
`iewInfo` inputs below are carried for that future use, not consumed by any live selection.

| Policy                 | Arbiter Type              | Backward Bus Dependency   |
| ---------------------- | ------------------------- | ------------------------- |
| `RoundRobin` (default, only implemented policy) | Fixed list order, one turn per thread per cycle, no cross-cycle rotation | None                      |
| `IQCount` (future, not implemented) | Min-value comparator      | `iewInfo[tid].iqCount` (future use only)    |
| `LSQCount` (future, not implemented) | Min-value comparator      | `iewInfo[tid].ldstqCount` (future use only) |

### 2.5 Decoder Interface

Pre-decoder for instruction size and type extraction. For RISC-V, supports both 32-bit (base) and 16-bit (compressed RVC) instructions. Fetch needs the instruction size to advance the **assembly pointer**; the instruction type (branch/call/return) is a fact it records on the DynInst for Decode and the BPU to act on — the pre-decoder does not act on it (ADR-0052 D16).

| Signal            | Direction | Width                | Description                                            |
| ----------------- | --------- | -------------------- | ------------------------------------------------------ |
| `dec_bytes_in`    | Input     | `FT_SIZE` window bytes | Window bytes from the AB stages: the **Assembly pointer** / granule selection names the granule, and no address is a decision input (ADR-0052 D16) |
| `dec_bytes_valid` | Input     | 1                    | Input bytes are valid                                  |
| ~~`dec_pc`~~      | —         | **DELETED (G10h).** The decoder takes window bytes with pointer/granule selection; there is no PC input, and no address is ever a decision input (ADR-0052 D16) |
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


### 2.6 The Ledger (Prefetch Data Buffer) and the Fill

Fetch supports multiple outstanding I-cache requests per thread with out-of-order responses, managed by a shared
modified linked-buffer StorageManager. All threads share a common SRAM pool with per-thread linked lists (same soft
quota pattern as FTQ). The linked buffer uses `txn_id` to match each response to its allocated entry, supports
two-phase allocation (request → response) and O(1) squash with background cleanup.

**It is read as the Ledger** (CONTEXT.md): the record of which fetch targets have been asked for and are not yet
staged, and simultaneously the byte store. One fetch target, one transaction, one entry — the PDB is **1:1 with the
FTQ** by construction, because the one requester asks in fetch-target order (ADR-0052 D8, D9). A staged target has
**no** entry: the fill freed it (§2.6 "The fill").

**Key properties:**

- **1 I-cache request per cycle per thread — one requester (ADR-0052 D6/D9.2)**: `_request_next_ft` is the only
  source, so the single-slot request buffer has exactly one writer. The demand path is gone; what replaces it is
  the cursor's presentation, not a second allocator.
- Shared SRAM pool with per-thread linked lists and soft quota.
- **`txn_id` is the allocated entry index** (`txn_id = free_idx`), so "which entry does this response belong to" is
  a lookup rather than an inference (ADR-0052 D9.1). Two consequences of that identity: a slot may not be freed
  while its transaction is outstanding — a re-allocated index would let the late response write the old target's
  bytes into the new target's entry, which is why the pop is gated on delivery (`pair_pop_undelivered`) — and the
  request port is never blocked by an outstanding or completed transaction, because `IcacheAccessComplete` is set
  *by* a response arriving (D14 ruling (c)).
- **A response marks its own entry and NOTHING else** (ADR-0052 D9.1). There is no order-blind write into a stage
  and no bypass: bytes reach a stage by one route only, the **fill** of the ledger's FIFO head. A non-head
  response records data and claims nothing.
- **Squash: O(1)** — mark the chain's entries Discarded, start a fresh chain, and re-arm the cursor. Discarded
  entries free on their (out-of-order) response and never deliver data; `DataValid` entries are freed immediately,
  because their response has already been consumed and nothing would drain them.
- **Coverage is a protocol fact about the cursor, not a lookup** (ADR-0052 D15). The by-name ledger test
  (`_icache_buf_names_ft`) is deleted, not widened: keyed on `end_pc` it matched a different live target sharing the
  boundary and stepped the cursor past an entry never requested (measured false 3/3 on `add`, 12/12 on `memcpy`,
  53/53 on `median`). "Was THIS target asked for?" is answered by the seat: a seated cursor *is* an unconsumed
  presentation.

**Linked buffer StorageManager:**

Based on the StorageManager design in Frontend_Block_Spec Section 2.2, with modifications for two-phase allocation,
discard support, and per-thread linked lists over a shared SRAM pool.

| Component    | Description                                                                                                                                                                        |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `data[N]`    | Payload SRAM: `{vaddr, data[window bytes], fault[FaultWidth], fault_addr, ft}` — `ft` is the **FT stamp**, created at allocation from the target the request was made for (ADR-0052 D9.1) |
| `next[N]`    | Link SRAM: `log2(N)`-bit next-pointer                                                                                                                                              |
| `state[N]`   | 2-bit entry state per entry (see state encoding below)                                                                                                                             |
| `head[tid]`  | Index of oldest entry for thread `tid` (`INVALID` if empty) — the entry a fill takes                                                                                                 |
| `tail[tid]`  | Index of newest entry for thread `tid` (`INVALID` if empty)                                                                                                                        |
| `count[tid]` | Number of entries on the live chain. It must mean the live chain: discarded entries' increments were left in it once, and that phantom occupancy starved the requester (ADR-0052 D14 ruling (c)) |


**Entry state encoding:**

| State       | Code | Description                                                        |
| ----------- | ---- | ------------------------------------------------------------------ |
| `Free`      | 00   | Entry unoccupied, available for allocation                         |
| `Allocated` | 01   | Request sent, waiting for its response. **`Allocated` IS coverage**: the target has been asked for; a stage holding bytes is not |
| `DataValid` | 10   | Response received; the entry's bytes are in hand, so a fill of this entry can land |
| `Discarded` | 11   | Marked for discard on squash, off the live chain; waits for its own response to free |

**The request and the two-phase allocate:**

```
// The ONLY requester — the cursor's presentation (see §3.10 for its vetoes).
requestNextFt(tid, presentation):
    if no presentation names an entry: return      // cursor PARKED, or an empty queue
    if the request slot is taken, or the thread cannot use a new target: return
                                                   // the cursor STAYS — a presentation
                                                   // is held, never double-claimed
    if free_list_head == EMPTY: return             // the bound is a free slot, nothing else
    window = align_down(presentation.start_pc, FT_SIZE)
    txn_id = allocate(window, stamp(presentation)) // entry index IS txn_id
    icache_req = {window, FT_SIZE, txn_id}
    consume the presentation                       // allocate + request + consume are ONE act
    return

allocate(vaddr, stamp) -> txn_id:
    free_idx = pop free list
    state[free_idx] = Allocated
    data[free_idx] = {vaddr, 0, 0, 0, stamp}       // stamped BEFORE the bytes exist (D9.1)
    link at tail of the chain; count++
    txn_id = free_idx
    return txn_id

// Phase 2: the response arrives.
writeResponse(txn_id, resp):
    entry = lookup by txn_id                       // the index IS the id
    if entry == 0: return                          // stale
    if state[entry] == Discarded: free it; return  // drains, delivers nothing
    data[entry] = resp.data; fault[entry] = resp.fault
    state[entry] = DataValid                       // and NOTHING else: no stage is written here
    if entry == head and resp.fault == 0: status = IcacheAccessComplete  // it is the head's arrival
                                                   // that wakes a walk; a FAULTED head response
                                                   // records the fault but does NOT set
                                                   // IcacheAccessComplete (G10q)
```

**The fill — the only writer of a stage, and the front end's only pop:**

```
// Run ONCE per cycle, at the end of the tick, whether or not the walk did anything
// (ADR-0052 D14 rule 3). Inputs are the CYCLE-ENTRY E/V states plus this cycle's C flags.
serviceStages():
    shift    = (AB0 == E or C) and (AB1 == V and not C)
    fillAB0  = (AB0 == E) or (AB0 == C and (AB1 == E or C))
    fillAB1  = (AB0 != E) and ((AB0 == C and AB1 == V and not C)     // refill after the shift
                               or (AB0 not C and AB1 == E))         // the straddle's pre-fill
    if fillAB0: shift = False                      // G10j: the E|V row is FILL ONLY. The row is
                                                   // reachable only from AB0=C, AB1=V, where the
                                                   // shift fires in that same cycle — so the fill
                                                   // takes the slot rather than one cycle writing
                                                   // it twice (shift-then-fill would drop AB1's
                                                   // already-popped target)
    assert not (fillAB0 and fillAB1)               // exclusivity is a property of the case table
    if shift:   copy AB1 → AB0 and EMPTY AB1       // a MOVE: one target in two slots would put
                                                  // a live claim where its pop has already been paid
    if fillAB0: landed0 = fill(AB0)
    if fillAB1: landed1 = fill(AB1)
    if AB0 == C and not landed0: AB0 = E
    if AB1 == C and not landed1: AB1 = E

fill(stage):
    if the ledger's FIFO head has no bytes yet (Allocated/Discarded): return false   // a fill needs bytes
    stage.bytes, stage.window, stage.fault, stage.stamp = head's bytes, window, fault, stamp
    pairPop()                                       // free the ledger head AND raise the queue's
                                                    // pop for the same target, this cycle
    return true
```

**Bypass-to-shadow-buffer — DELETED (ADR-0052 D9.1).** The old `writeResponse` arm that, when the response
matched the thread's head `txn_id`, wrote the bytes **straight into the inactive fetch buffer and freed the entry
in the same breath** is gone, and so is the separate `popHead(tid)` that used to do the same thing a cycle later.
Three reasons, each measured:

- It was **order-blind**: a response for a *later* fetch target could clobber the stage while an earlier one was
  still outstanding. Its negative control is a single pin — a later target's response must fill no stage.
- Freeing at **delivery** made the ledger forget a target whose bytes had then been overwritten in the two slots
  by a younger delivery, and the only path that could re-ask such a target needed it to become the queue head
  first — a recovery that deadlocked (`memcpy`, 59,986 deferred releases out of 60,000 cycles).
- It put one target's bytes in a slot without that target's stamp, so nothing downstream could say which fetch
  target the slot held (ADR-0052 D9.1/D9.3; CONTEXT.md, **FT stamp**).

Today a response marks its entry and stops. The entry lives until the **fill** of the target it names, and the
fill is a stage's only writer.

**Squash (O(1) with background cleanup):**

> **Squash is the ONLY path that destroys a whole chain of these entries** (amended 2026-10-14,
> ADR-0052 D10; G10q wording correction: "destroys" here means whole-chain invalidation only —
> individual entries also free by the fill's pair pop (§2.6) and by a Discarded entry draining
> on its own response).  ADR 0011 used to run the same invalidation on **every retired
> store** as well as firing an I-Cache flush request; the store trigger was  
> over-specification — without `fence.i` the ISA promises only eventual  
> visibility (Ziccid) — and the flush request was never live, because the  
> configuration that runs the suite answers fetch from live memory.  
> `fence.i` reaches this code through its serialize-after squash.  
> The law this note was really about is unchanged: a squash does NOT drop a  
> pending I-Cache response — with `txn_id = idx` + the Discarded-drain, a stale  
> response routed to a Discarded entry is consumed to FREE it (never delivers  
> data).  Dropping the pending response would orphan the Discarded entry (its  
> response never arrives, the free list stays empty, fetch livelocks).

```
onSquash(tid):                            // was `onSquashOrResteer`; a resteer cannot
                                          // raise this and is deleted (§1.7, #116)
    // Mark the live chain's entries Discarded, start a FRESH chain.
    // Outstanding transactions cannot be cancelled, so each discarded entry
    // frees on its own response and delivers nothing.
    mark every entry on the chain Discarded
    head = INVALID; tail = INVALID; count = 0     // the new chain starts empty

    // Both assemble stages go to `E` DIRECTLY. This is the ONE event that does
    // that (ADR-0052 D14 rule 2); everywhere else a slot becomes empty only via `C`.
    fetchBufValid[0] = 0
    fetchBufValid[1] = 0
    (and every field of both slots — bytes, window, fault, stamp — is cleared,
     so nothing downstream can read a target out of a slot the protocol emptied)

    // Re-arm the request cursor: a STANDING request, honoured when a head exists.
    // Raised on the spot it lost a step-ordering race with the FTQ clear that runs
    // later in the same pass, and the re-seat is idempotent per thread (D9.2).
    peek_reset = 1

    // Issue NOTHING here. The requester (§3.10) asks for the re-seated cursor's
    // target on the next cycle; a squash never allocates a ledger entry itself.
```

**The stage law (what a walk may assemble from):**

- The walk starts every cycle at **`AB0`** — always the older bytes — and continues into `AB1`; the **Assembly
  pointer** decides what is next, advancing by the width of the instruction actually assembled (ADR-0052 D14 rule 4,
  restated as a position by D16). There is no rotating "active" index, no adjacency test to consult, and no address
  anywhere in the assembly that a decision is made with.
- `AB0` is usable when it is `V`, carries a stamp, and the thread is not under a **fault seal**. Nothing else — and
  deliberately no range test. The gate that used to sit here, "the stage's stamp must **name** the queue head (by
  `end_pc`)", is **deleted** (ADR-0052 D13 ruling 1): there is no head copy to name, and requiring one is what
  deadlocked `median` and `memcpy` while it existed. The three-way judgement that replaced it — accept the staged
  target, abandon it forward, or stall because the position had not reached it — is deleted too, because all three
  asked an address where the assembly sits (ADR-0052 D16). Whether the staged targets *form a legal stream* is
  Decode's question, not the assembly's (delta §3, D16 half (ii)).
- **Seating is how a position comes into being** (ADR-0052 D16). Every act that makes a new target the `AB0` content
  seats the pointer at that target's own first granule: a **Fill**, or a shift of a target the assembly had not
  entered. A shift of a target the assembly HAD entered — the straddle, whose tail was the look-ahead's first
  granule — **translates** the pointer by one stage instead, preserving the position, so the straddled instruction is
  emitted exactly once and its successor resumes one granule in. A target may begin mid-window, because a taken
  exit's successor starts wherever the target landed, so seating is the target's first granule and not granule 0. A
  squash un-seats, and a **fault seal** refuses the walk that would consume the seat (§3.9).
- A slot that is `E` is a **STALL**, not a bypass: the cycle ends without writing a status, and the fill that
  could end the stall happens at the end of the same cycle in the two-slot protocol (§2.6). No third state, no
  carried bytes around it (D14 rule 1).
- A pointer that has walked **off** the assembled stage — past the target's stated terminal, or past the window's last
  granule — is a pass-over, so the slot is marked **used** (`C`) and the cycle's fill may replace it (D14 rule 2).
  The row that used to sit beside this one, "the position has not REACHED the staged range", is **deleted with the
  address that expressed it** (ADR-0052 D16): a position inside a stage cannot be below that stage, so the state is
  no longer statable rather than merely unobserved. What the arm was accidentally doing — holding the assembly still
  behind a fetch fault — is now a rule with its own name and its own count, the **fault seal** (§3.9, D17).
- **Bytes reach a stage by one route only**: the fill of the ledger's FIFO head, and only when that head has its
  data (`DataValid`). A response that is not the head's marks its own entry and touches no stage.
- **The fill is the front end's only pop.** Freeing the ledger entry and releasing the queue's head position are
  one act, in one cycle, for whichever slot the target went into — `AB0` or the look-ahead `AB1` both pop
  (ADR-0052 D13 ruling 3, D14 rule 3). The `end_pc` carried with the pop is a report, never a selector.
- Consumption never touches the queue: retiring a target at its stated terminal, walking off the assembled stage,
  the straddle spending a look-ahead's whole target, and a retired fault are all `C`, nothing more. That is why an
  entry that can never be filled can never be freed either — D13's `memcpy` freeze — and why D14 rule 2 counts
  abandonment as *used*.
- A thread has a usable stage when its `AB0` is `V`, carries a stamp, and is unsealed (§3.1). There is no
  separate "enough data" remaining-bytes test (G10a): data sufficiency is enforced by the walk's own
  self-guards — the §3.1 usable-stage predicate and the §3.3 straddle wait. Whether the *successor's* bytes are
  in hand is a question the straddle asks, not the walk (§3.3).

**Buffer sizing:**

- Total depth `N` = `maxOutstandingIcacheReqs × numThreads` (shared pool)
- Soft quota: `maxOutstandingIcacheReqs` entries per thread — **one per fetch target requested**, so the count is
  a fetch-target depth, not a line depth (ADR-0052 D8/D9.2). It is sized in BYTES of lookahead
  (`FetchLookaheadBytes / FT_SIZE`, `FetchPdbEntries` in `params.py`), because an entry is a window and counting
  entries would silently halve the covered address range when the request width moves from a line to a window.
  The depth matches the I-cache's outstanding capacity, since responses may land out of order.
- `TxnIdWidth` = `log2(N)` bits
- The FTQ is sized above this (FTQ §6), and the pairing PDB↔FTQ is 1:1 per fetch target.

---

## 3. Functionalities

### 3.1 The Fetch Target the Walk Assembles (was "FTQ consumption")

**Description:** Establish which fetch target this cycle assembles from, and whether the assembly may run at all.
There is **no FTQ consumption** here any more and no head to gate on: the fetch target is the one the staged `AB0`
was *requested* for, read from that slot's own stamp (ADR-0052 D13 ruling 1, D14 rule 4). And there is no question
"does the PC reach this target?" any more either: since ADR-0052 D16 the assembly's position is the **Assembly
pointer**, which is seated by the stage motion that changes `AB0`'s identity, so the predicate here answers only
"is there anything to assemble" — a valid, stamped, unsealed `AB0`.

**Trigger:** `fetchStatus[tid] == Running || IcacheAccessComplete`. There is no `ftq_head_ready` precondition —
that signal gated a head copy Fetch no longer holds (§1.1).

**Input data:** `AB0`'s bytes, window and **FT stamp**; the **Assembly pointer**; the thread's **fault seal**.

**Output data:** the latched FT view the rest of the cycle reads — `start_pc`, `end_pc`, `bb_idx`, `window_base`,
`slots_valid`, `pred_target`, `is_branch`, `term_kind`, `term_slot` — and, if the pointer was un-seated, the pointer
seated on the staged target's own first granule.

**Pseudo code:**

```
ensureAb0(tid):                              // a PURE PREDICATE — it fills nothing
    if interruptPending and not delayedCommit:
        status = TrapPending; return false
    if not AB0 valid:            return false        // `E`: a STALL. No status is written;
                                                     // the fill at the end of THIS cycle
                                                     // (§2.6) is what can change it
    if AB0.stamp == None:        return false        // cannot be produced by the machine
    if the thread is under a fault seal:             // ADR-0052 D17
        fetch_fault_seal_cycles++                    // a valid, stamped stage that the
        return false                                 // assembly may not run on: a STALL
                                                     // the squash un-seals, never a fill
    if assembly pointer is un-seated:                // a squash, a reset, or a stage that
        seat it at AB0.stamp's own first granule     // was staged without a fill seats it
                                                     // here — the same law the fill applies
    latch AB0's stamp as this cycle's FT view        // the ONLY head view Fetch has
    return true
```

There is **no range test in this predicate**, and that is the point (ADR-0052 D16). The form it used to take —
`start_pc <= pc < end_pc`, with an accept branch, an abandon-forward branch and a stall-below branch — is deleted,
because it made an address the judge of where the assembly sits. Where the old law re-derived a boundary from
`end_pc`, the walk now reads the terminal the producer **stated** (§3.3).

**The things this replaced, and why each is gone:**

| Deleted | Why |
|---|---|
| Reading a **cached FTQ head** to learn `end_pc`/`pred_target`/`bb_idx` | The copy could name a target the queue had destroyed (ADR-0052 D11/D12/D13 ruling 1). The stage's stamp says the same thing and cannot be stale, because it was created for the bytes it travels with |
| The gate "a stage is usable only if its stamp **names the queue head** (by `end_pc`)" (D9.3c law 1) | It was an identity test against a copy. With no copy there is nothing to disagree with, and requiring the match is what deadlocked `median` (157/661 name mismatches) and `memcpy` (D13 ruling 1, CONTEXT.md **Assemble stage**) |
| Parking the thread in **`FtqWait`** when it could not proceed | ADR-0052 D9.4 ruling (1): a cycle that cannot proceed writes **no status**. The state's only load-bearing function was to veto the request port, and a thread-wide veto closed the port on the one cycle the prefetch had, at one FT consumed and one request slot per cycle. The refusal now lives at the port (§3.10), and under D15 even that disappears |
| The three-way range judgement on the staged target — accept / abandon forward / **stall below** | All three read an address to decide where the assembly sits, which is exactly what a predecode stage may not do (ADR-0052 D16). The accept branch is replaced by **seating**, the abandon-forward branch by the pointer walking off the stage, and the stall-below row by expressiveness: a position inside a stage is never below it. The stall the arm was accidentally producing behind a fetch fault is now the **fault seal**, stated as a rule and counted (§3.9, D17) |

**The FT boundary the walk obeys** (restated without an address, per ADR-0052 D16): assembly stops at the staged
target's **terminal** — the position its producer stated (`term_slot`), read in the same absolute window frame as
the key and the member bitmap. The walk never emits an instruction whose position is past it, so the fetch queue can
only ever hold in-range instructions. **There is no stop-and-jump.** A fetch target's terminal says the target is
*finished*; it does not say where execution goes next, and the next target in the queue IS the path the predictor
chose, because BAC moved its own front when it predicted taken (§3.3). Retired with it is every row of the form
"`pred_target != 0` ⇒ redirect at the target's edge": `pred_target` is DynInst data that Decode judges, never a
Fetch decision variable.

### 3.2 I-Cache Access

**Description:** Carry the I-cache request/response exchange that pre-decode uses.
Uses virtual PC addresses. Supports multiple outstanding requests with transaction
IDs, one per fetch target, each entry stamped for the target it was requested for
(ADR-0052 D9).

**This section issues nothing** (ADR-0052 D9.2). It used to describe a demand
requester — "issue a new I-cache request when no entry covers the PC's line" — and
that path is deleted: with two requesters, the prefetch buffer recorded the order
requests happened to go out in rather than fetch-target order, which is what the
pair pop of §2.6/D9 needs. A request goes out only from `_request_next_ft` (§3.10),
and a response only ever marks the entry its `txn_id` names (§2.6). The test the walk asks in its place is a
**pure predicate** (`_ensure_ab0`, §3.1): since ADR-0052 D14 rule 3 the walk neither fills nor swaps, so there
is no "handover is a register move, continue this cycle" arm left — the slot motion is the end-of-cycle
protocol's decision and nothing else's.

> **Update (ADR o3_core 0003, 2026-07-23):** The "ITLB translation is handled by the I-cache" claim is stale. ITLB translation is handled by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` carries the VA to the external MMU/cache model. The interface signal names (`icache_req`, `icache_resp`) and VA-carrying request semantics remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

**Trigger:** none — see the description above.

**Input data:** the **window-aligned** virtual fetch address of the fetch target the cursor is presenting
(`align_down(start_pc, FT_SIZE)`; ADR-0052 D1/D7). The names `cacheLineAlignPC` / `_align_to_buffer` are
historical: since D1 the buffer boundary **is** the window boundary, and the cache line is not a front-end
concept — Fetch never reasons in lines.

**Output data:** an I-cache request carrying the requested **width** (`FT_SIZE`) and a `txn_id` equal to the
allocated entry index (§1.5). The response marks the entry named by that `txn_id` and nothing else; a stage is
filled only when that entry was at the head of the buffer, and only by the fill (§2.6).

**Pseudo code:**

```
processIcacheResponses():
    idx = bufEntryNamingTxn(resp.txn_id)          // the response names ONE entry, and only one
    if idx == 0: return                           // stale
    if entryState[idx] == Discarded: free(idx); return   // drains, delivers no data, creates no fault DynInst
    entryData[idx]  = resp.data                   // the requested window of the line
    entryFault[idx] = resp.fault                  // with fault_addr = the window's VA — the fault
                                                  // IDENTITY; the surfaced fault DynInst stamps
                                                  // tval = max(inst_pc, window_base) (P13, 2026-11-23)
    entryState[idx] = DataValid
    if head == idx and resp.fault == 0: status = IcacheAccessComplete // it is the HEAD's arrival
                                                  // that can wake a walk; a non-head response
                                                  // claims nothing, and a faulted head response
                                                  // records the fault but does NOT set
                                                  // IcacheAccessComplete (G10q)
    // NO stage is written here. `serviceStages()` (§2.6) is a stage's only writer.
```

The **test** the walk asks instead of a request: "does a staged slot serve this PC?" (§3.1). The v1/v2 form of
that question — `fetchCacheLine()`, which answered it by checking a shadow buffer's tagged line, swapping the
active index and, if all else failed, allocating a request on the spot — is deleted, because two requesters
cannot be kept in fetch-target order and the ledger is the record of that order (§2.6, §3.10).


### 3.3 Pre-Decode and Instruction Extraction

**Description:** Extract instructions from the two **assemble stages** — starting at `AB0`, continuing into `AB1` —
pre-decode them, create DynInst entries, push them to the fetchQueue, and apply the staged fetch target's terminal
at its boundary. If a thread has no usable stage, the cycle ends without a status write and without a request from
this side (§2.6, §3.1); the thread-selection layer (§3.11) simply finds it not producing.

**Trigger:** `fetchStatus[tid] == Running` (or `IcacheAccessComplete`, which resolves to `Running` at the top of
the loop) **and** `AB0` is `V` with a stamp, under no **fault seal** (§3.1). No range test, and no jump.

**Input data:** `AB0`'s bytes at the granule the **Assembly pointer** names, its FT stamp; `AB1`'s bytes and stamp
**only** for the straddle (below). There is no merge register and no shadow buffer to consult.

**Output data:** DynInst entries pushed to `fetchQueue`, each carrying an address that is a *description* of the
position it was assembled at.

**"Enough data" gate — DROPPED (G10a).** There is no `hasEnoughData` gate: the CL selects a thread on
status alone, and data sufficiency is enforced by the walk's self-guards — the §3.1 usable-stage predicate
(a valid, stamped, unsealed `AB0`, else the cycle writes no status) and the §3.3 straddle wait (a straddle
whose successor granule is not in `AB1` waits, never guesses). §3.11 states **tick eligibility** (which
threads get ticked); §3.3 states **walk selection** (which ticked thread's stage the walk assembles from,
per §3.1). The remaining-bytes test the old gate carried (`remaining >= minInstSize`) has no counterpart in
the CL and is dropped with the gate; the instruction the old code would have stitched is the STRADDLE, and
it is the SUCCESSOR's instruction (§3.3 below).

**The two boundary mechanisms the v1/v2 text described here are DELETED.** ADR-0052 C1 and D9.4 removed them
rather than proving them unreachable:

| Deleted | What it did | What does that now |
|---|---|---|
| `prepareMerge` / the **merge register** (`fetchBufMerge{,Valid,Len}`) | Stitched a 4-byte instruction whose head sat in the active line's last bytes to its tail in the next line, and rotated the double buffer at `remaining == 0` | The only crossing that exists at this geometry is a fetch-target crossing, and that instruction belongs to the **successor** (BAC §0.2(1)/(6), delta §5.2). It is assembled from `AB1` (§3.3 straddle below) |
| The **line boundary** as a fetch event ("a line end is also a window end", ADR-0051 C7) | Justified the geometry raise `cfg_cache_blk_size >= FT_SIZE` and made the tail-merge unreachable | ADR-0052 D7 inverts the check to `FT_SIZE <= CacheBlkSize` read as a bound on `MaxWidth` (≤ 16); the line is a memory-system fact and Fetch never names one (§1.5) |

**The straddle — completed from `AB1`, in the predecessor's cycle:**

An instruction whose *key* (the last-2-byte address, BAC §0.2(1)) is the granule its own target does not claim — the
target's **terminal slot** — is a 4-byte instruction whose head is the assembled stage's last granule. Its tail, its
BTB record, its BB row and its prediction all belong to the **successor**, so it is emitted with the **successor's**
facts — taken from `AB1`'s stamp, which is the one place a stage's own row is authoritative, because a queued target
cannot be re-formed before its predecessor is released (ADR-0052 D4, D11's closing note, D13 ruling 4's exception).
The trigger is **positional**, `granule == term_slot`, not `pc + 2 == end_pc` (ADR-0052 D16): for a terminal-less
target, whose terminal slot IS the window's last granule, the two forms say the same thing; for a taken exit the
walk never tests past the terminal, and the positional form additionally refuses a hand-made mid-window overrun.

```
if inst_size == 4 and granule == AB0.stamp.term_slot:
    if no room in the budget or the fetchQueue:
        break                       // emit NO half instruction, release nothing; the boundary
                                    // is re-reached next cycle with the predecessor still in place
    if not (AB1 valid and AB1's first granule IS this instruction's key
            and AB1's window is the frame that numbers it):
        straddle_waited++           // a WAIT, never a guess and never a mis-attribution
        break
    emit buildInst(head halfword : AB1's granule 0,
                   attribution = AB1's stamp, fault = AB1's fault)
    // ADR-0052 D16, the seating law: the emission has now ENTERED the look-ahead, and the
    // pointer seats on the successor's SECOND granule, because its first was spent as this
    // instruction's tail. The shift at the end of this cycle TRANSLATES that position by one
    // stage (it becomes `AB0`'s second granule) instead of re-seating it, which is what makes
    // the straddled instruction emit exactly once.
    // There is no jump here. This emission used to apply the look-ahead's OWN terminal —
    // if it spent the whole look-ahead, jump to its pred_target, else to its end_pc — which
    // was the same stop-and-jump the ordinary walk has at its own target edge, reached by a
    // second route and with an address the assembly had chosen for itself (D16). If the
    // emission spent the look-ahead's target, the look-ahead is simply finished-with: it is
    // marked used, it cannot be shifted, and the cycle's FILL of `AB0` seats the pointer on
    // the next presented target — which IS the predicted path, because BAC moved its own
    // front when it predicted taken.
    mark AB0 used
    if spent the look-ahead's whole target (AB1.stamp.term_slot == its first granule):
        mark AB1 used
    break
```

> **Mid-window straddle — unreachable (VQ-01).** An FT ends only at a taken terminal or at the window edge,
> so a mid-window straddle successor cannot be presented. At a taken terminal the successor is the target, not
> a straddle partner: the walk steps over the terminal's key granule and never starts an instruction there —
> which also closes the degenerate `pred_target == end_pc` case. At the window edge the successor starts at a
> window boundary, so its stage base equals the key. And the straddle fires only at `granule == term_slot`
> with size 4. The `_complete_straddle` base check (successor stage base must equal the key) therefore stays
> as a **defensive guard** against hand-made overruns, not as a path the composed machine takes.

**Loop termination conditions:**

| Condition                                                              | HW Stall Signal                         |
| ---------------------------------------------------------------------- | --------------------------------------- |
| `numInst >= fetchWidth`                                                | `bw_stall`                              |
| `fetchQueue[tid].size >= fetchQueueSize`                               | `fq_full_stall`                         |
| `quiesce`                                                              | `quiesce_stall`                         |
| The pointer has walked off the assembled stage, or past its stated terminal | `buf_exhausted` / `target_done` — the slot is marked **used**, never empty (§2.6). This is one test in the code, not two: leaving the stage the pointer named *is* the window edge, and passing the producer's `term_slot` *is* the target's end |
| `AB0` is `E` (no valid information in the slot)                          | `buf_miss` — the cycle writes **no status** (§3.1); there is no `FtqWait` to enter. The stall ends at the cycle's **fill**, never by a walk-side bypass (D14 rule 1) |
| The thread is under a **fault seal**                                     | `fetch_fault_seal_cycles` — the assembly does not run, so the walk can never put a seat to work on a stale successor (ADR-0052 D17, §3.9). Neither `E` nor used: the slot keeps its target and nothing pops, and **only a squash un-seals**. This is NOT a want-0 number. It replaces the row that used to read "the position has not reached the staged target's range", which was the same stall expressed as an accidental address comparison and is deleted with it (D16) |
| The straddle's successor granule is not in `AB1`                        | `data_stall` — a wait, and the request port is NOT vetoed by it (§3.10) |
| Interrupt / trap pending                                                | `intr_stall`                            |
| The emitted instruction carries the target's taken terminal              | `branch_stall` — the walk stops for this cycle. It **jumps nowhere** (§3.1, ADR-0052 D16): the pointer simply stands one granule past the terminal, and the cycle's slot motion decides what `AB0` holds next |

> **The straddle wait, classified (#124, 2026-10-25).** All 2,013 waited cycles measured on `memcpy` / `rvc` /
> `median` (default and random I-cache) are `AB1`-empty — never a wrong stamp, never a base mismatch. They are
> exactly two classes: (a) the successor's claim is `Allocated`, i.e. its response has not marked it `DataValid`
> — absent bytes, the only class that grows with I-cache latency (849/906 on `memcpy` under seed 1, with
> 98-cycle episodes at the memory-latency class); and (b) the successor is `DataValid` but this cycle's single
> fill was scheduled to `AB0`, so its `AB1` fill lands after the walk — exactly one cycle per straddle, and the
> fill **is** the pop. So "the straddle stops waiting for a pop" means **no wait for consumption and no wait for
> the successor to become the queue head**; it does not mean no wait for the fill that stages the successor,
> and it cannot mean no wait for the bytes. An early-fill variant that would remove (b) is filed as optional
> (#127); the mid-window hazard this classification exposed is #128.

> **FT-bounded fetch — the walk stops at the stated terminal; it does not jump (grill 2026-08-27 "fetch follows
> the FTQ", restated 2026-10-19 for ADR-0052 D13/D14 and 2026-10-21 for D16).** Fetch's forward progress is bounded by
> the **position the staged target's producer stated** — `term_slot`, the target's last granule in the same absolute
> window frame as the key and the member bitmap — not by a head copy (§3.1) and not by an arithmetic comparison
> against `end_pc`. When the extraction loop reaches the granule past that terminal, the walk **stops**: the staged
> slot is marked **used** and the loop breaks. **It raises nothing and it chooses nothing**: no pop (the pair left the
> queue and the ledger at the slot's *fill*, D13 ruling 3 / D14 rule 3), no `clear_head_history` (deleted, FTQ §4.5),
> no `FtqWait` (deleted, §6.2), and above all no new address. The uniform **stop-and-jump this section used to state —
> "if the target has a terminal (`pred_target != 0`) then `pc = pred_target`, set the per-cycle `redirected` flag and
> break" — is retired by ADR-0052 D16**, and so is every table row of the form "`pred_target != 0` ⇒ jump at the
> target edge". The reason is not that the jumps were wrong-path — most were the path BAC had already chosen — but
> that they made a predecode stage into a second branch predictor: four separate assignments wrote the assembly's
> position from a predicted target or from an `end_pc`, and the `redirected` flag then existed only to stop a
> post-loop commit from clobbering the jump. Under the pointer law there is no post-loop commitment of an address to
> guard, so there is no flag. **What replaced the jump is the queue:** a target's terminal says the target is
> finished, and the next target in the queue IS the path the predictor chose, because BAC moved its own front when it
> predicted taken. Applies to both taken and terminal-less exits alike: the terminal-less case's `term_slot` is the
> window's last granule, which is the same position the old edge test derived from `end_pc`. Fetch NEVER emits an
> instruction past the stated terminal, so the fetch queue can only hold in-range instructions. Every front-end
> *correction* — the control miss, the target mismatch, a stream discontinuity — is Decode's, and Commit's (§3.4).

**Thread selection (SMT):**

```
selectThread():                            // walk selection (G10a), distinct from §3.11 tick eligibility
    for tid in round_robin(active_threads, rotating_start):
        if fetchStatus[tid] == Running && AB0 usable per §3.1 (valid, stamped, unsealed):
            return tid
    return INVALID    // no thread has a usable stage (§3.1: a stall, not a wait state)
```

**Pseudo code (inner extraction loop):**

```
tid = selectThread()
if tid == INVALID: return    // no thread has a usable stage (§3.1: a stall, not a wait state)

while numInst < fetchWidth && fetchQueue.size < fetchQueueSize && !stallsDecode:

    // THE WALK IS A POSITION, NOT AN ADDRESS. The pointer names a stage and a granule of
    // that stage; the stage it names is `AB0` unless a straddle has just ENTERED `AB1`.
    (stage, granule) = decompose(assembly pointer)

    // One test bounds the walk, replacing both `pc >= end_pc` and the window-edge
    // pass-over: a pointer naming the OTHER stage means the assembly has walked off the
    // target `AB0` holds, and a granule past the producer's `term_slot` means it has
    // passed the target's stated terminal. Either way the slot is finished with.
    if stage != AB0 or granule > AB0.stamp.term_slot:
        mark AB0 used
        break

    // The ADDRESS is a description of the position, computed here and never stored:
    // the staged window's base plus the granule.
    addr = AB0.window + granule * granule width

    // IALIGN=32: with misa.C clear, a fetch at a 2-mod-4 address is the
    // instruction-address-misaligned fault (§2.5). It is a synchronous fetch fault
    // DynInst, so it is an exit and the position moves past it (§3.9, ADR-0052 D17).
    if addr is 2-mod-4 and misa.C == 0:
        buildInst(fault = misaligned fetch, attribution = AB0's stamp)
        advance the pointer past it
        break

    (machInst, instSize) = predecode at granule

    // The straddle, completed from `AB1` in this same cycle (§3.3 above).
    if instSize == 4 and granule == AB0.stamp.term_slot:
        <straddle>                        // seats the pointer on the successor's SECOND
                                          // granule; the cycle's shift TRANSLATES it
        break

    // Build DynInst, attributing from AB0's stamp (the request-time row, §1.4). `pc` and
    // `next_pc` are the DESCRIPTION computed above, carried as DynInst data for Decode,
    // the BPU and the resolver — they are not read by anything here to decide what is next.
    buildInst(addr, addr + instSize, attribution = AB0's stamp, machInst)
    numInst++

    // A predicted-taken terminal ends this cycle's walk; it starts nothing elsewhere
    // (§3.1: no jump, no redirect flag).
    if this instruction carried the target's taken terminal: break

    // ADVANCE THE POINTER by the width just assembled. There is no post-loop commitment
    // of an address, so there is no flag protecting a jump from a clobbering commit.
    assembly pointer += instSize / granule width

// After the walk: the only thing left to say is which target the pointer is done with.
if numInst > 0 and (the pointer names the other stage
                    or the pointer is past AB0.stamp.term_slot):
    mark AB0 used                 // the old post-loop `current_pc >= end_pc` retire,
                                  // restated as a position. No pop: the pair left the
                                  // queue at the stage's FILL (§2.6).
```

### 3.4 Pre-Decode Reconciliation — DELETED from Fetch (ADR-0052 D16, 2026-10-21)

**What was removed.** Fetch's comparison of its own pre-decode against the staged target's prediction, and every
action taken on a disagreement: the request to resteer BAC, the abandonment of the staged target, the discarding of
the ledger and the re-arming of the request cursor that a control miss used to raise. The whole reconciliation is
gone, not narrowed.

**What replaced it: Decode, which already had the same comparison.** A control miss — a predicted-taken exit whose
instruction is not a control — is Decode's Case 1, which resolves it as a squash anchored on the causing instruction
with `is_branch_mispredict=False`, exactly the act Fetch performed. A direction or target disagreement on a real
branch is Decode's Case 2. And because Fetch no longer judges the stream at all, the discontinuity that Fetch's
range tests used to catch by accident is caught on purpose by Decode's stream-continuity check: for consecutive
assembled instructions, the second must sit where the first says the stream continues — at its predicted target if
predicted taken, otherwise at its first byte plus its width; a violation squashes the second and everything younger,
resteers the front end there, and does NOT train the BPU (delta §3). That check is counted
`decode_continuity_squashes` and is want-0.

**Why the transfer, stated as the law it is.** Two owners of one repair is how the front end came to give two
different answers to the same predecode fact, and Fetch was the weaker of them: it had no full decode, so its
correction could only ever be a pre-decode judgement, and the resteer it raised had no causing instruction to anchor
on beyond the DynInst this cycle had already emitted. Under the pointer law it would also have had to *choose an
address* to correct a path, which is precisely the decision D16 takes away from assembly. **The cost is stated, not
assumed**: where Fetch once stopped a wrong path before it was fetched, the same event now costs a decode squash and
the younger work it discards. It is unmeasurable on the current workloads — the leg's counter read 0 on all six
programs and on the 204 `-p-` tests — so the honest claim is *ownership unified, cost unmeasured*.

**What Fetch still does with a prediction.** It **carries** it, and it carries it as stated data: the staged target's
`term_kind`/`term_slot` are attached to the instruction whose key lands on that terminal (§3.5), and nothing else
consumes them here. `is_branch` on the stamp is a separate fact ("a BTB record was hit in this window"), which
Decode's BTB-miss detection reads; it is not terminal-ness (CONTEXT.md **Terminal**).

**Trigger:** none. There is no same-cycle Fetch action that depends on comparing a prediction with a predecode.

**Input data (of what survives):** the staged target's stamp — `term_kind`, `term_slot`, `is_branch`, `pred_target`,
`bb_idx`, `window_base`, `slots_valid` — latched in §3.1.

**Output data:** none to BAC. Fetch sends BAC nothing at all (§1.7).

**The table this section used to carry, and where each row lives now:**

| Scenario                                     | Who owns it now |
| -------------------------------------------- | ------------------------------------------------------------------------------- |
| Non-branch instruction, not predicted taken  | Nothing to own: the walk continues; the target's claim left the queue at its fill (§2.6) |
| Control miss (non-branch carrying a taken terminal) | Decode Case 1: squash the younger stream, anchor on the exit's row, do not train the BPU |
| Prediction matches pre-decode                | Nothing to own. `clear_head_history()` and Fetch's `popHead()` are deleted regardless (§1.2, FTQ §4.3, §4.5) |
| Unconditional branch / call / return target mismatch | Decode Case 2 (a real mispredict: redirect to the resolved target and train) |
| Conditional taken/not-taken mismatch         | Resolution, not fetch — the branch direction is unknown at pre-decode by definition |
| BTB miss discovered at pre-decode            | Neither Fetch nor Decode at fetch/decode time: Decode's Case 3 is **deferred to resolve** and has no decode-time block, and the placeholder squash it used to raise is deleted (Decode §3.3, BPU §3.6). A BTB-missed conditional flows through as a normal instruction |

> **Key design principle, unchanged and now complete:** Fetch never directly manipulates BPU state (`bb_idx`,
> `hist_buf`) and never did manipulate a per-entry history permit — `bpu_history_valid` is deleted (FTQ §3.1, §4.5).
> All BPU state management is internal to BAC, and all *initiation* of a correction is now internal to Decode or
> Commit.

### 3.5 DynInst Creation (`buildInst`)

**Description:** Create DynInst, push to fetchQueue. The sequence number is NOT allocated here: it is
assigned at drain to Decode (§3.6), from a counter starting at 1 (G10b).

**Trigger:** Decoder produces `dec_inst_ready` in F4 stage.

**Input data:** the pre-decoded `staticInst`, the **address described by the assembly pointer** (`pc`, `next_pc` —
computed from the stage's window base and the granule, never read from stored state, ADR-0052 D16), the instruction's
size, and the staged target's stamp (terminal kind and slot, `is_branch`, `bb_idx`, `window_base`, `slots_valid`,
`pred_target`).

**Output data:** DynInst pushed to `fetchQueue[tid]`.

**Which instruction carries the prediction (ADR-0052 D16).** The instruction's key slot and the target's stated
terminal slot are positions in the same absolute window frame, so exit-ness is one positional comparison — key slot
`>=` `term_slot` — and the target's taken terminal attaches to the exit instruction alone (§1.4, delta §2.1's
`>=`-not-`==` ruling). The comparison never reads an inert slot: a stamp with no boundary in view
(`term_kind=NO_TERMINAL` with an inert slot, G1 §1.1) selects no exit by slot comparison — the gate is the
`term_kind`, not a sentinel slot value. (A terminal-less FT is not this case: its boundary is the window edge
and its `term_slot` is the window's last granule.) `{pred_taken, pred_pc}` is written as ONE pair, the pair that steered fetch: a
predicted-taken exit carries the target's predicted target, anything else carries the sequential fall-through. A
taken terminal with no target is not a prediction and is demoted at the **producer**, never repaired here; the
counter that licenses that is `ftq_term_taken_no_target`, want-0 on every program (D16 step 1). The address
arguments are DynInst data for Decode, the BPU and the resolver; no site in this block reads them back to decide
what to assemble.

**Pseudo code:**

```
buildInst(tid, staticInst, this_pc, next_pc):
    // G10b: no sequence number is allocated here. buildInst carries seqNum = 0 as a
    // placeholder; the drain to Decode (§3.6) assigns it from instSeqNum, counting from 1.
    inst = fetchQueue[tid].push_tail()    // StorageManager alloc
    inst.seqNum = 0                       // placeholder; assigned at drain
    inst.tid = tid
    inst.pc = this_pc
    inst.predPC = next_pc
    inst.size = decoder.instSize
    inst.isBranch = decoder.isBranch
    inst.isCall = decoder.isCall
    inst.isReturn = decoder.isReturn
    inst.isUncond = decoder.isUncond
    inst.branchType = decoder.branchType
    inst.fetchTick = 0                    // G10b: carried at 0 / unpopulated — built as 0,
                                          // nothing assigns it, and Decode forwards the 0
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

### 3.7 `bacResteer()` — Fetch Redirect: DELETED (ADR-0052 D16, 2026-10-21)

**What was removed.** Fetch's redirect of BAC: the request, its acknowledgment-gated outstanding flag, the anchor row
it had to name, and the counter that watched it. §1.7 states the deletion at the interface; §3.4 states where the
reconciliation that raised it went.

**What replaced it.** Every front-end correction now originates in a stage that has a causing instruction to anchor
on. Decode's Case 1 owns the control miss, Case 2 owns a target mismatch, Decode's stream-continuity check owns a
discontinuity in the assembled stream (and is the *only* place one can be seen now that assembly judges no ranges —
ADR-0052 D16 half (ii)), and Commit owns a retired mispredict or trap. BAC's own resteer **input**, its buffer and
its acknowledgment went with the request on 2026-10-22 (ADR-0052 D16 #116, BAC §1.4), so no half of the leg survives
to be re-attached.

**Two historical triggers this section used to list, and their present state.** A `popHead()` **failure** is not a
trigger because the pop has no failure case and Fetch raises the pop only at a fill (ADR-0052 D13 ruling 3/5, FTQ
§1.4/§4.3). The PC-below-range case (delta §2.5) is not a trigger either, and no longer even a *state*: the address
comparison that expressed it is deleted with the assembly PC (D16), and the stall it was accidentally producing
behind a synchronous fetch fault is now the **fault seal**, which waits for a squash and never for a resteer (§3.9,
D17).

**Trigger:** none — this function has no caller.

**Input data / Output data:** none. Fetch sends BAC nothing.

### 3.8 Squash Handling

**Description:** Handle squashes from Commit and Decode. Both call `doSquash()` for Fetch-internal cleanup.

**Trigger:** Backward bus signals in `checkSignalsAndUpdate()`.

**Priority order** (restated for ADR-0052 D9.4/D13/D14 — the `FtqWait` arms are removed, because a thread that
cannot proceed writes no status at all and there is no state to arrive at or recover from):

| Priority | Condition                                                       | Action                                                                                                                      |
| -------- | --------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| 1        | `bc_decode_block` / `bc_decode_unblock`                         | Update `stalls[tid].decode`                                                                                                 |
| 2        | `bc_commit_squash`                                              | `squashFromCommit()` → `doSquash()` + `removeInstsNotInROB`                                                                  |
| 3        | `bc_trap_pending`                                               | `fetchStatus[tid] = TrapPending`                                                                                            |
| 3a       | `TrapPending` && `trap_pending` cleared && not `Squashing`-with-`delayedCommit` (R1/R1-EXT) | `fetchStatus[tid] = Running` — requires the thread to be fetch-eligible (§3.11) so it is ticked. There is no "or `FtqWait` if the FTQ is empty" alternative: whether the queue has a target is not a status, it is whether a fill can land (§2.6) |
| 4        | `dec_squash_valid` (if not already squashing)                   | `squashFromDecode()` → `doSquash()` + `removeInstsUntil` (dispatched at FetchCL level) |
| ~~5~~    | ~~drain stall~~                                               | **DELETED (G5, §3.13).** The drain-stall mechanism is gone: no drain field exists on the tick request and `StallFlags` carries only `decode`. Live priorities are therefore 1, 2, 3, 3a, 4, 6, 8 — 5 and 7 are struck, not resequenced, so the numbers match the CL chain (G10q) |
| 6        | `Squashing` → `Running`                                        | Transition on the next cycle, and clear `delayedCommit`. Gated on the **committed** status so the `Squashing` transient survives one edge; it yields to a same-cycle commit squash (R1) and defers `TrapPending` while the transient is live (R1-EXT) |
| 8        | `Idle` → `Running`                                             | When the **request cursor presents an entry** (`pt_ftq_peek_valid`) — ADR-0052 D13: that presentation is the only target-availability signal Fetch can see, replacing the `ftq_head_ready` / non-empty-FTQ gate |
| ~~7~~    | ~~`FtqWait` && FTQ non-empty → `Running`~~                      | **DELETED (ADR-0052 D9.4 ruling (1)).** There is no state to leave. The refusal that needed it lives at the request port (§3.10), keyed per presentation, not per thread |

**`doSquash()` actions** (the one event that forces slots empty rather than used, ADR-0052 D14 rule 2):

```
doSquash(new_pc, tid):
    assembly pointer = UN-SEATED          // ADR-0052 D16: the squash carries a PC and Fetch
                                          // keeps none. The redirected path is the queue's
                                          // next presented target (BAC moved its own front for
                                          // a prediction; Commit's redirect moves it for a trap),
                                          // and the FILL that puts that target in `AB0` seats the
                                          // pointer on its own first granule. `new_pc` is not
                                          // stored: the re-anchored target names the position.
    un-seal the assembly                  // ADR-0052 D17: a squash is the ONLY act outside reset
                                          // that clears the fault seal. The trap a synchronous
                                          // fetch fault provokes is what re-anchors the front end,
                                          // so the un-seal and the un-seat belong to this event.
    macroop[tid] = NULL
    decoder[tid].reset()
    fetchStatus[tid] = Squashing
    fetchQueue.flush_all(tid)         // StorageManager flush: head/tail reset, background clears valid bits
    delayedCommit[tid] = true         // conservative: prevent interrupts during recovery
    AB0 = E; AB1 = E                  // BOTH assemble stages to `E` directly, every field of each
                                      // (bytes, window, fault, stamp) — not a merge register and
                                      // not a "double buffer" pair (§2.1). This is the only place
                                      // a slot is forced empty; everywhere else it is via `C`.
    // no cached FTQ head to null: Fetch holds none (§1.1, ADR-0052 D13 ruling 1).
    // A squash is whole-thread, so Fetch carries no squash position and needs none.
    faultPendingValid[tid] = false    // squash cancels deferred faults
    faultPendingData[tid] = 0
    onSquash(tid)                     // discard the ledger's chain, free `DataValid` entries,
                                      // mark the rest Discarded to drain on their responses,
                                      // and raise the cursor re-arm as a STANDING request (§2.6)
```

### 3.9 Fault Handling and the Fault Seal

**Description:** Translation faults (reported in the I-cache response, §1.5) are embedded in a fault DynInst and flow
through the pipeline to Commit. Faults are deferred if the fetchQueue is full (no room for the fault-carrying entry)
or if `delayedCommit[tid]` is set (during micro-op sequences, faults must wait until the sequence completes).

**A synchronous fetch fault is an exit, and it seals the assembly (ADR-0052 D17).** The cycle that **surfaces** a
fault DynInst from the staged bytes, or that **delivers** a held one, seals the thread: the assembly does not run
while sealed, so the assembly can never put a seat to work on it, and only a squash un-seals. This is a rule about
what a fault *is*, not a recovery expedient. A fault ends the thread's forward progress at that position, and the
target that shifts in behind it is a window the execution stream can no longer reach — and on these tests it very
often carries the same fault. Under the pointer law that combination is not merely inefficient but **unsafe**: a
position can only be placed by a stage, so the stale successor would seat the pointer at its own first granule and the
walk would emit a fresh fault DynInst per window per cycle — wrong-path exceptions younger than the parked fault,
which is what a synchronous exception must not permit. Decode's continuity check is not the catcher, because its
correct redirect would land inside the faulted window.

**The IALIGN=32 fetch check is one of these faults (F-01).** When `misa.C == 0`, a fetch at a 2-mod-4
position is the instruction-address-misaligned fault (§3.3, GRILL DECISION 3). The arm that builds that
fault DynInst is a **surfaced** synchronous fault for seal purposes, exactly like a fault carried by the
staged window: it emits one fault DynInst at the misaligned position, sets `TrapPending`, **seals the
assembly**, and moves the position past the fault by 4 bytes. Without the seal the position would advance
from one 2-mod-4 address to another and emit a fresh fault DynInst per cycle until the target's range ran
out; with it, only the squash the trap provokes un-seals. With `misa.C == 1` a 2-mod-4 position is a legal
compressed instruction, so this arm fires only in the IALIGN=32 configuration.

**Seal, and what it is not.** It is **not** the `TrapPending` status: the priority chain that releases `TrapPending`
to `Running` does so the very next cycle (§3.8, Priority 3a), so a status could not hold the assembly still across a
wait that ends only when a trap reaches the front end. It is its own per-thread state. And **the delivery of a held
fault is not blocked by the seal** — the deferred-fault arm below is what raises the seal and must keep running under
it, or the fault the thread is waiting on would never be emitted at all.

**Counted, and not want-0.** Sealed cycles read `fetch_fault_seal_cycles`. The number replaces `pc_below_stage`,
which was the *same stall* expressed as an accidental address comparison (the assembly standing below the staged
target's range) and is deleted with it (ADR-0052 D16). The substitution is cycle-for-cycle exact where it was
measured — 983 cycles on `rv64ud-p-move`, 886 on `rv64ui-p-ma_data`, matching the old counter's figures — which is
the evidence that the seal does the work the address arm was doing by accident, no more and no less. A stall that is
a rule is worth more than a stall that is an accident, and the count is what lets a gate tell a fault consequence from
a deadlock. It does **not** make the behaviour correct: the front end starving for ~980 cycles after a fetch fault on
tests that then pass is a separate, filed defect — the fault DynInst's path to a trap is not what re-anchors the front
end promptly (ADR-0052 D17's stated still-open consequence).

**Trigger:** a fault carried by the staged window (`icache_resp_fault != 0`, attributed to the entry it landed in),
reached by the walk at the position the pointer names; **the IALIGN=32 arm above** (a 2-mod-4 position with
`misa.C == 0`, §3.3), which is a surfaced fault by the same law; or a held fault whose deferral conditions have cleared.

**Input data:** Fault and the faulted window's base VA (the fault identity). The surfaced fault DynInst stamps `FaultInfo.fault_addr` = `max(inst_pc, window_base)` = the faulting fetch access VA → `mtval`/`stval` (F1 class table; **P13 amendment 2026-11-23**). Straddle surfacing keeps the window base (= the tail parcel VA, Spike-validated ADR 0018 case).

**Output data:** a fault DynInst with `fd_inst_fault = fault`. A **surfaced** fault DynInst takes the **full
latched stage stamp** of the stage that surfaced it (G10d). A **parked (deferred)** fault DynInst takes the
**delivery-time `AB0`'s stamp** — the stage holding at delivery, which need not be the stage that parked it —
with terminal-ness **forced inert** (`term_kind=NO_TERMINAL`, inert slot, G1): a fault is a trap, not a
redirect, and the taken/target pair it must not invent is the pair the prediction-record law forbids. (Whether
Decode exempts fault DynInsts from its control-miss check is undecided and out of scope here; this section
states no such exemption.)

**Fault mechanism:**

```
// at the walk's position, when the staged window carries a fault:
if the staged window has a fault:
    mark the stage used (C)                        // D14 rule 2: a fault DynInst retired from a
                                                   // slot finishes with that slot, whether it is
                                                   // emitted now or parked
    if fetchQueue full or delayedCommit[tid]:
        park {fault, addr} in the deferred registers
        stop this cycle's walk                     // the seal belongs to SURFACING or DELIVERING a
                                                   // fault DynInst; parking the fault is neither
    else:
        buildInst(fault DynInst, attribution = the full latched stage stamp)   // G10d: surfaced
        status = TrapPending
        SEAL the assembly                          // ADR-0052 D17
        stop this cycle's walk

// each cycle, before the walk, ahead of it in priority:
if a fault is parked and the queue has room and not delayedCommit[tid]:
    buildInst(fault DynInst, attribution = the delivery-time AB0's stamp, terminal-ness forced inert)
                                                   // G10d: parked fault, delivery-time stamp
    clear the parked fault
    SEAL the assembly                              // delivery is an exit too, and this arm is the
                                                   // one that runs while the seal holds. Delivery
                                                   // sets NO TrapPending status (G10q): the seal
                                                   // alone blocks assembly
    // (no status = TrapPending here — the surfaced arm above is the one that sets it)
```

### 3.10 The Fetch-Target Requester — the Presentation Handshake

**Description:** ONE I-cache request per cycle per thread, made for a **fetch target** rather than for an
address. It is the front end's only requester: the demand path inside the walk (`_fetch_cache_line`) and the
demand/peek port arbitration are deleted (ADR-0052 D6/D9.2), because two sources could not be kept in
fetch-target order, and the ledger's order is what the pair pop reads (§2.6).

**Trigger:** end of `tick()`, after the walk (so the walk's own state — status and the pointer's seat — is settled) and before
the two-slot protocol runs (which needs the walk's `C` flags). It is the only writer of the single request slot.

**THE LAW (ADR-0052 D15, replacing every signature test).** *A seated cursor IS an unconsumed presentation.
Request if presented, not vetoed, and a free ledger slot exists — and then allocate, raise the I-cache request and
raise the consume in the same cycle. A cycle that cannot grant leaves the cursor on the node, so a presentation is
held, never double-claimed. Asking is what moves the cursor, so it cannot be asked for twice.*

Every alternative basis for the request was measured and rejected:

| Rejected basis | Why |
|---|---|
| `end_pc` coverage in the ledger ("no live entry names this target, so ask") | `end_pc` is a keying **boundary** shared by different live targets, so it matched a target that had never been requested and stepped the cursor past it — this is the law that deadlocked `median`. Its step-overs were false positives **every time they fired**: 3/3 on `add`, 12/12 on `memcpy`, 53/53 on `median`. Deleted, not widened (`_icache_buf_names_ft`) |
| The wider `(start_pc, end_pc)` signature | A *newly created* queue node can carry an *old address* — 17, 169 and 526 post-clear presentations name a range seen before the clear, and `memcpy` shows a re-form with a byte-identical range — so no widening separates a re-form from a fresh claim |
| Reordering the cycle so a fill frees a name before any act asks for it | Bought nothing: `median` halted at 47,925 with a PC-stream identical to canonical, and the name test itself is the defect — the reorder only changed which entry the false match found |
| A per-thread insert serial as the entry's identity | Designed, then found unnecessary: presentations and distinct nodes are **equal** on all three probed programs (1859/1859, 6549/6549, 3867/3867) — no node is ever presented twice. `bb_idx` cannot serve (a generation label that re-forms) and the SM slot index cannot (slots recycle through the free list) |

**What the requester reads, and what it does not.** Only the cursor's presentation. It does **not** read the FTQ
head: since ADR-0052 D13 ruling 2 the cursor is the front end's only queue read, and the head branch that used to
exist for one case — "a target the walk is standing on that nothing has asked for" — is covered by construction,
because a squash is whole-thread (no "squash to an entry"), the cursor is re-seated by a reset, and an **unseated
cursor names the head**. Cold start, post-squash recovery and steady-state prefetch are therefore one rule, which
is what lets Fetch carry no squash position and no head copy.

**The cursor's three seats** (D13 ruling 2, amended by its own measurement — the ruling's premise that "the only
thing that un-seats the cursor is a clear" was false):

| Seat | Names | How it arises |
|---|---|---|
| NEVER-SEATED | the queue's head | reset, cold start |
| SEATED | the node it sits on | a grant moved it forward onto a node |
| PARKED | **nothing** | an advance from the tail landed on the free-list pointer. It is re-seated by the next append that lands past it, and it is NOT the same as "queue empty": reading the head from a parked position would re-name a target the ledger already backs, and because the fill is the only pop, that re-claim is a **second pop for one queue entry** (measured: `ziccid` 32 pops against 29 inserts, asserting on an empty queue) |

**Pre-conditions for the request (all must hold, veto order per the pseudo-code below):** the held-request
port is not blocked (`pt_icache_req_blocked` is false — this veto comes first, G10k, and a blocked cycle changes
no state); the cursor names an entry; no squash re-arm is pending or
unapplied; the thread is not in `QuiescePending`/`TrapPending`; (the outstanding-resteer veto that used to sit in this list is deleted — a veto that cannot fire
is not a safeguard but a claim about a protocol that no longer exists, §1.7/§1.8, #116); **a free ledger slot exists**. There is deliberately **no address test** — two fetch targets
naming one window each get their own request and their own entry (ADR-0052 D8) — and **no outstanding-transaction
test**: a request is never blocked by an outstanding or completed transaction, because `IcacheAccessComplete` is
set *by* a response arriving, so closing the port on it closed the port on the one cycle a transaction finished
(D14 ruling (c)). The bound was therefore moved from "fewer than `max_outstanding` entries" to "a free slot", and
`count` had to be fixed to mean the **live chain**, because discarded entries' increments were still in it —
phantom occupancy that starved the requester.

A **veto stops the request and leaves the cursor where it is** — that is the whole point: a vetoed target is asked
for next cycle, not skipped.

**Pseudo code:**

```
requestNextFetchTarget(tid, presentation):
    if pt_icache_req_blocked: return                     // G10k: THE BLOCKED-PORT VETO COMES FIRST
                                                        // (#129). A blocked cycle changes NO state
                                                        // at all — no allocation, no cursor advance,
                                                        // no request — so the same presentation is
                                                        // asked for once the held request slot frees.
                                                        // It sits before every other arm, including
                                                        // the squash/rearm logic, which loses nothing
                                                        // by waiting a cycle
    if same-cycle squash raised the re-arm: return      // the queue this presentation came from
                                                        // is about to be destroyed; asking now
                                                        // would append an orphan AHEAD of the
                                                        // real successor
    if reArmPending:                                    // a STANDING request, D9.2
        peek_reset = 1                                  // seat the cursor on the head
        reArmPending = 0                                // (it stands until a head exists)
        return
    if !presentation.namesAnEntry: return               // empty queue, or cursor PARKED
    if fetchStatus in {QuiescePending, TrapPending}: return
    if freeListEmpty: return                            // the ONLY capacity bound (D14 (c))
    window = alignToFetchWindow(presentation.start_pc)  // the START's window, not end_pc - 1
    txn_id = allocate(window, stamp(presentation))      // the entry names its target (D9.1)
    if txn_id == 0: return
    icache_req = {valid, window, txn_id}
    peek_advance = 1                                    // CONSUME — same cycle as the allocation
                                                        // and the request, or neither (D15)
```

**Coupling to the pop: none, by design.** The storage manager's head port (`pop_front`) does not consult the
request cursor. It used to refuse a pop whose entry was the cursor's position, assert an internal read-stall,
deassert `rdy`, and then clear the buffered pop anyway — a refused pop is a **lost** pop, which is the deadlock
ADR-0052 D6a measured. The whole read-stall surface is deleted (`_next_read_stall`, `get_read_stall`,
`ftq_peek_read_stall`, `pt_ftq_peek_read_stall`) and `pop_front.rdy()` is now only a buffer-capacity test. What
remains is one directional rule: **a pop that takes the entry the cursor sits on moves the cursor to the new
head** — the popped node's forward link becomes the free-list pointer, so a cursor left there would walk into it.

**Re-seat is idempotent per thread.** Both the FTQ (on squash/reset) and Fetch (after a path destroyed the
prefetch buffer) can ask for the cursor to be seated on the head in the same cycle, and the buffer for that action
is one deep. They ask for the same value, so the duplicate is dropped rather than stacked.

**Dequeue coupling:** none. No pop site raises the cursor, and no consumption raises a pop (§2.6).

**The pairing is now a number, not an inference** (ADR-0052 D15's pairing law): `peek_consumes == pdb_allocs ==
icache_requests`, `allocs − fills − discarded − pdb_live == 0`, and `ab_fills == pair_pop_releases`, all reading
**0/eq on all six measured programs**. Its stated limit matters: these counters count **acts**, not placement —
moving the pop from the fill back to consumption would leave every residual at 0, so where the pop belongs is a
reading of the case table (§2.6), not something the counters settle.

### 3.11 SMT Fetch Policy

**Description:** Select which thread to fetch each cycle.

**Trigger:** Start of `tick()`, phase 2.

**Input data:** Per-thread `fetchStatus` (the implemented RoundRobin selection reads status alone, §2.4).
`iewInfo[tid].iqCount`/`ldstqCount` are inputs of the future `IQCount`/`LSQCount` policies only and are not
consumed by any live selection (G10p).

**Output data:** Selected `tid` for fetch.

**Eligibility:** Thread must be in `Running`, `IcacheAccessComplete`, `Idle`, `Squashing`, or `TrapPending`. (`FtqWait` is deleted, §6.1 — it is gone from this list, and the reason it was on the list is served by `Idle` being eligible instead.)

> **Tick eligibility vs walk selection (G10a).** This list is **tick eligibility**: which threads get
> ticked. It is not walk selection: a ticked thread assembles only if §3.1's usable-stage predicate holds
> (valid, stamped, unsealed `AB0`), and there is no `hasEnoughData` gate between the two (§3.3).

> **Eligibility notes (10aeb168, restated 2026-10-19):** `Squashing` is eligible so the thread is ticked and can take its transient exit (Squashing→Running, Priority 6) — excluding it causes permanent deadlock. `TrapPending` is eligible so the per-thread fetch is ticked and can take the Priority-3a `TrapPending → Running` transition once the trap clears (see §3.8 and §6.3); otherwise `rv64ui-p-sd` deadlocks with the thread stuck in `TrapPending`. `FtqWait`'s old eligibility existed for the same reason — a parked thread has to be ticked to notice the queue is non-empty — and that job is now `Idle`'s: an `Idle` thread is ticked and moves to `Running` when the request cursor presents an entry (§6.3).

**`fetchWidth` is a total per-cycle budget** shared across all threads. When `numFetchingThreads > 1`, sum of instructions across all selected threads must not exceed `fetchWidth`.

### 3.12 Interrupt Handling

**Description:** Check for pending interrupts from Commit.

**Trigger:** `bc_interrupt_pending[tid] == 1` and `delayedCommit[tid] == false`.

**Action:** Fetch stalls. Interrupt is handled by Commit; Fetch sees `bc_clear_interrupt[tid]` to resume.

### 3.13 Drain Stall — DELETED (G5)

**What was removed.** The drain-stall mechanism: the `stalls_drain` trigger, the `stalls[tid].drain` flag, the
`fetchStatus = Idle` action, and the release. `StallFlags` carries only `decode` (the drain flag was removed
2026-10-01); the tick request has no drain field, and no bus writer of a drain stall ever existed. Restoring
the mechanism in the CL was rejected; this section records the deletion, it does not specify the mechanism.
(The §3.8 Priority 5 row is struck with it. Other historical mentions of a drain stall elsewhere in this
file — §1.10, §2.1, §4.2, §6.1–§6.3 — are stale pointers to this deleted section, not live behaviour.)

**What `isDrained()` actually checks (narrowed to the CL, G5).** Only what the CL implements: all
fetchQueue per-thread lists empty, and no `fault_pending_valid[tid]`. The old checklist's other items are
removed: there is no all-threads-`Idle` (or drain-set) condition, no `interruptPending` condition, and no
`icacheLinkedBuf`-all-Free condition in the CL's `is_drained()`.

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage                                  | Cycles | Function                                                                                                                                                                                                                                                                                       |
| -------------------------------------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **F0: Thread Select + Stage Check**       | 1      | Select thread per §3.11 tick eligibility (SMT policy); the walk then applies §3.1's stage check — there is no `hasEnoughData` gate (G10a). Ask the single question the stage law allows: is there a valid, stamped, **unsealed** `AB0` for the pointer to stand on (§3.1). No address is compared to anything, and the byte position read by the walk is the description the pointer yields. If the slot is empty, the cycle writes no status; requesting is §3.10's act, never this one |
| **F1: Pre-Decode + Build + Pointer Advance** | 1      | Extract instruction bytes from the granule the **Assembly pointer** names in `AB0` (continuing into `AB1` when the instruction's key is the target's stated terminal slot — the straddle), pre-decode (size/type), create DynInst whose address is the pointer's *description*, push to `fetchQueue`, advance the pointer by the assembled width. **No comparison of the pre-decode against the staged target's prediction happens here** (§3.4, ADR-0052 D16) and no address is written. No buffer swap and no merge: slot motion is the end-of-cycle protocol's (§2.6) |
| **F2: Slot motion (end of tick)** | 1 (same cycle) | The two-slot assembly protocol: shift `AB1→AB0` (**translating** the pointer when the assembly had entered `AB1`, **re-seating** it when it had not), **fill** `AB0` or `AB1` (at most one, the fill is the only pop, and a fill of `AB0` seats the pointer), then `V and C → E`. Runs whether or not F1 did anything, and it is **not** blocked by a **fault seal** — what the seal stops is the *assembly* (F1), which is the only consumer of a seat (§2.6, §4.2) |

### 4.2 Per-Cycle Phase Ordering

```
Cycle N (tick):
  Phase 1: Signal Processing (checkSignalsAndUpdate)
    - Read backward bus signals
    - Update fetchStatus[tid]
    - ~~Process drain stall~~ — **DELETED (G5/U1):** no drain-stall step exists in Phase 1
  Phase 2: I-Cache Response Processing
    - Process arrived responses; each marks the entry its txn_id names and nothing else
    - IcacheAccessComplete → Running transition
  Phase 3: Fetch Execution (the walk)
    - Settle `AB0`: is there a valid, stamped, **unsealed** stage for the **Assembly pointer**
      to stand on, and seat the pointer if it is un-seated? (§3.1 — a predicate;
      it fills nothing and reads no FTQ head)
    - Inner instruction extraction loop over `AB0`, continuing into `AB1` for the straddle
  Phase 4: The Requester (`_request_next_ft`) — §3.10
    - One request for the cursor's presentation; allocate + request + consume in one cycle
  Phase 5: The two-slot assembly protocol (`_service_stages`) — §2.6
    - Runs UNCONDITIONALLY, whether or not the walk did anything: shift / fill `AB0` / fill
      `AB1`, at most one fill, and the fill is the only pop in the front end
  Phase 6: Output Drain
    - Drain fetchQueue → toDecode (up to decodeWidth)
    - Round-robin across active, non-stalled threads
```

The order of phases 4 and 5 is the built order and it matters to the reading, not to the
correctness: running the protocol **before** the requester (so a fill frees a name before any act asks
whether the ledger covers it) made `median` halt at 47,925 with a PC-stream identical to canonical and was
superseded the same day, because the name test itself was the defect — the reorder only changed which entry
the false match found (ADR-0052 D14, "one reordering that bought nothing"). Under D15 there is no name test
left to reorder around.

### 4.3 I-Cache Access Latency

| Event                | Latency           | Notes                                                                          |
| -------------------- | ----------------- | ------------------------------------------------------------------------------ |
| I-cache hit (L1I)    | 2–3 cycles        | Request → response; translation is the external memory system's (§1.5)          |
| I-cache miss         | Variable (10–40+) | Other fetch targets proceed from the ledger; the entry for a missing window simply stays `Allocated` until its response lands |
| Multiple outstanding | Pipelined         | 1 request/cycle/thread; responses arrive out-of-order and are matched by `txn_id`, which is the entry index (§2.6) |
| A miss in hand        | —                 | An unfilled head is a **wait for the fill**, not a wait state: the walk writes no status that cycle, and the request port is not vetoed thread-wide because of it (§3.10, §6.2) |

### 4.4 Backward Bus Signal Delays

| Source → Destination     | Delay    | Notes                                                                 |
| ------------------------ | -------- | --------------------------------------------------------------------- |
| Commit → Fetch           | 1 cycle  | `commitToFetchDelay`                                                  |
| Decode → Fetch           | 1 cycle  | `decodeToFetchDelay` (via internal Frontend `decode_squash_to_fetch`) |
| ~~Fetch → BAC~~            | —       | **No traffic since ADR-0052 D16** (§1.7), and no latency timeline is retained: BAC's resteer input port was deleted by #116, so the N/N+1/N+2 request→ack timeline this row used to retain is deleted with it (G10o) |
| Commit → Fetch (drain)   | 0 cycles | Same-cycle wire, bypasses pipeline register                           |
| IEW → Fetch (SMT policy) | 1 cycle  | `iewToFetchDelay`                                                     |

### 4.5 Fetch Redirect Timelines

**Commit-originated squash:**

```
Cycle N:   Commit writes squash signals
Cycle N+1: Fetch: doSquash() → Squashing, fetchQueue cleared, BOTH stages forced `E`,
           the Assembly pointer UN-SEATED and the fault seal cleared. No PC is stored: the
           corrected PC is Commit's, and Fetch re-anchors when the successor's FILL seats it
Cycle N+2: Fetch: Running → assembles the first target the queue presents on the redirected path
```

**Decode-originated correction (the timeline this section used to give for a Fetch-originated resteer):**

```
Cycle N:   Decode: pre-decode disagrees with the staged target's terminal, or the assembled
           stream is discontinuous (§3.4) → a decode squash anchored on the causing instruction
Cycle N+1: Fetch: doSquash() as above (the decode squash reaches Fetch through the internal
           Frontend signal, 1 cycle)
           BAC: takes the same event on its OWN correction path (Decode → BAC, 1 cycle, BAC §4.4)
           — the row it is anchored at comes from the causing instruction, never from a Fetch
           request, and the BPU is trained only when the correction is a real mispredict
```

Fetch-originated resteering is **gone from this timeline** (ADR-0052 D16, §1.7/§3.7): BAC moves its own front when it
predicts taken, so the next target in the queue is already the predicted path and there is nothing for a predecode
stage to resteer.

There is no "popHead() failure" entry to this timeline any more: the pop is unconditional and its response was
deleted (FTQ §1.4, ADR-0052 D13 ruling 5). Nor is there a "PC below the staged range" entry: the address comparison
that expressed it is deleted (D16), and the front end's wait behind a fetch fault is now the **fault seal**, which
waits for a squash and was never a resteer (§3.9, D17).

**Squash-to-resume latency:** 2 cycles minimum (1 cycle squash processing + 1 cycle state transition to `Running`).

### 4.6 HW Staging and Budgets (G9)

**Staging (VF-13).** The request path as specified — cursor read → stamp build → allocate → raise the
I-cache request in one cycle (D15), with the end-of-cycle fill simultaneously reading the ledger, freeing
its head, and raising the FTQ pop — is a long combinational path with no staging plan in the CL, which
reads its peek combinationally from committed storage-manager state. The HW staging this spec states is a
**registered peek / storage-manager head-register staging with a one-cycle handshake credit**: the peek
presentation is registered (or the head register is replicated in the storage manager) so the chain is
broken by a register and the handshake absorbs the extra cycle. It is **not** a cached Fetch head view —
that copy was deleted by ADR-0052 D13 (§1.1), and reintroducing it would reintroduce the staleness D13
removed. Accepting the unregistered frequency cost instead was rejected.

**Budgets (VF-14, stated qualitatively except where the review/spec already give a number).** No numeric
frequency budget and no numeric cycle budget for the walks exist in the review or the CL, and none is
invented here — what is bounded, and in what units, is:

- **FIFO-head-only fill (throughput: fills/cycle).** Bytes reach a stage by one route only, the fill of
  the ledger's FIFO head, at most **one fill per cycle** (§2.6). One slow head therefore stalls stage
  fills once `AB0`/`AB1` are exhausted — bounded in units of fills per cycle against miss latency
  (10–40+ cycles, §4.3). This is a stall, not a deadlock: the head's response eventually arrives, or a
  squash discards the chain.
- **Anchor walks (latency: cycles, or area: comparators).** Walks over the queue/ledger depth (e.g. the
  `bb_idx`-covering walk, the squash-flush walk) loop over up to the queue depth — budgeted either as a
  **multi-cycle walk** or as **one comparator per entry in parallel** (area). Neither is on the
  per-cycle throughput path: no walk gates a fill or a request in the same cycle it runs.

---

## 5. Major Data Flows

### 5.1 Normal Fetch Flow (Decoupled Mode)

```
BAC.generateFetchTargets() → predict() → FTQ.insert()
    ↓
the request cursor PRESENTS that entry to the requester (§3.10) — Fetch reads no head
    ↓
requester: allocate a ledger entry, STAMP it with this target, one I-cache request
for the target's window, and consume the presentation — all in the same cycle (D15)
    ↓
I-cache response → marks its own entry only (D9.1)
    ↓
_service_stages: THE FILL moves bytes + stamp into AB0 or AB1 and pops the pair
    ↓
walk: seat the Assembly pointer on the staged target → pre-decode from the position it names
(into AB1 for a straddle) → buildInst() → fetchQueue
    ↓
Fetch: Drain fetchQueue → fetch_to_decode → Decode
```

The three arrows that used to read "FTQ.head → Fetch.readHead() → curFT", "→ shadow fetchBuf" and
"pre-decode from active fetchBuf (merge with shadow at line boundary)" are the deleted head copy (§1.1), the
deleted order-blind delivery write (§2.6) and the deleted merge register (§3.3).

### 5.2 I-Cache Miss Flow

> **Note:** ITLB translation and I-cache miss handling are performed entirely by the external I-cache. Fetch only issues virtual PC requests and consumes responses. Fetch does not track ITLB states or page table walks.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The wording "performed entirely by the external I-cache" is stale. ITLB translation and I-cache miss handling are performed by the **external memory system** (pyo3_cpu_cl.py), not an I-Cache sub-component inside FrontendCL — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req`/`icache_resp` are aliased directly to O3CoreCL's external I-side interface. The signal names and the VA-only request / response semantics remain correct per ADR o3_core 0002 and are unchanged; only the *who handles translation* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

```
the walk finds no stage it may run on (`AB0` is `E`, or the thread is sealed by a fetch fault)
    → it STALLS: no status is written, no request is raised, no state is entered (§3.1)
    → the requester keeps asking for later targets, because a request is bounded only by
      a free ledger slot — never by an outstanding transaction (§3.10, ADR-0052 D14 (c))
    → another thread may be selected this cycle (§3.11)
    → the response arrives (out-of-order, matched by txn_id = the entry index)
    → it marks its own entry; if that entry is the ledger head and the response carries no
      fault, its arrival sets IcacheAccessComplete (a faulted head response records the fault
      but does not set it, G10q), and the end-of-cycle FILL moves bytes+stamp into a slot
      and pops the pair (§2.6)
    → next cycle the walk settles the stage and extracts
```

There is no "bypass: write directly to shadow fetchBuf" step and no "swap active/shadow" step — both deleted
(§2.6, §2.1).

### 5.3 Mispredict Recovery Flow

```
Commit detects mispredict
    → bc_commit_squash + bc_commit_pc → Fetch (1-cycle delay)
    → Fetch: doSquash() → Squashing
    → BAC: squashBpuHistories() + ftq.squash() + bpu.squash()
    → BAC: generateFetchTargets() from corrected PC
    → Fetch: Running → resumes from corrected PC
```

### 5.4 Where a Pre-Decode Disagreement Goes (Fetch raises nothing)

```
Fetch extracts an instruction -> pre-decode (size/type) and attach the STAGED target's
    stated terminal (term_kind / term_slot, is_branch, bb_idx) to the DynInst — carry only,
    no comparison (§3.4, ADR-0052 D16)
    |
    +-- Non-branch carrying a taken terminal (control miss)
    |       -> DECODE Case 1: squash the younger stream, anchor on the exit's row,
    |          do NOT train the BPU. Fetch sends no request (§1.7).
    +-- Branch whose resolved target differs -> DECODE Case 2 (a real mispredict: redirect
    |          and train), or resolution if the direction was simply unknown.
    +-- An assembled instruction that does not follow its predecessor -> DECODE's
    |          stream-continuity check: the only place a discontinuity can be seen now
    |          that assembly judges no ranges (delta §3; want-0 `decode_continuity_squashes`).
    +-- Match -> nothing to own. The target's claim left the queue at its FILL (§2.6).
```

### 5.5 Fault Flow

> **Note:** Translation faults are reported by the I-cache in `icache_resp_fault`. Fetch never interfaces directly with the ITLB.
>
> **Update (ADR o3_core 0003, 2026-07-23):** The "reported by the I-cache" wording is stale. Translation faults are reported by the **external memory system** (pyo3_cpu_cl.py) — FrontendCL does not instantiate ICacheCL. Fetch's `icache_req` (carrying the VA) is aliased directly to O3CoreCL's external I-side interface, and the external MMU/cache model returns faults via `icache_resp_fault`. The signal name `icache_resp_fault` and the fault-reporting mechanism remain correct per ADR o3_core 0002 and are unchanged; only the *who reports the fault* claim is corrected. See `../changes/o3_core/adr/0003-skip-icache.md` and `../changes/o3_core/CONTEXT.md`.

```
a staged window carries a fault, and the walk reaches it
    → fetchQueue has room: build the fault DynInst → TrapPending → SEAL the assembly (§3.9, D17)
    → fetchQueue full or delayedCommit: park {fault, addr}, mark the stage used, stop the walk
      (the seal belongs to surfacing or delivering, not to parking)
    → each cycle, ahead of the walk: a parked fault whose conditions cleared is delivered
      → SEAL (delivery sets no TrapPending status — G10q; the seal alone blocks assembly, and the
      surfaced arm above is the one that sets TrapPending). This arm runs WHILE sealed, or the held fault never leaves.
    → sealed cycles do not assemble; they are counted `fetch_fault_seal_cycles` (not want-0)
    → the fault DynInst flows: Fetch → Decode → Rename → IEW → Commit (handles fault)
    → the trap Commit takes from it is the squash that un-seals and un-seats the thread
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread Fetch FSM

```
    +---------------------+
    | Initial             |
    +---------------------+
         | activation (a separate transition, G10e)
         v
    +---------+   buffer miss / no staged target   +------------------+
    | Running |----------------------------------->| (no transition:  |
    +---------+                                    |  the cycle writes |
      ^   |                                        |  NO status at all |
      |   | commit/decode squash                   +------------------+
      |   v                                              ^  |
      | +-----------+                                    |  | wake / activation
      | |Squashing  |---next cycle---+                   |  |
      | +-----------+                |                   |  v
      |     ^                        v               +-------+
      |     +---- Running <------- Idle ------------| Idle  |
      |         ^                    ^   presentation at the +-------+
      |         |                    |   request cursor (§3.11)  ^
      |         | (drain-stall arm DELETED, G5/U1 — no such transition) |
      |    IcacheAccessComplete (transient, resolves to Running
      |    at the next edge; the walk falls through and extracts)
      |
      +--- QuiescePending / TrapPending exit on their own clear
```

> **Diagram note (G10e).** `reset_stage` gives `Idle`, not `Running` (§6.5): the Initial→Running arrow above
> is the activation transition, a separate act from reset. `clearStates` is a partial reset that leaves
> status untouched — it appears nowhere as an arrow into `Running`.

> **States removed, and why (ADR-0052 D9.4 ruling (1), deleted again by D13/D14):**
>
> | Removed | What it did | What replaced it |
> |---|---|---|
> | `FtqWait` (11) | Parked the thread when it could not proceed against the FTQ head, so the request port could not re-ask the target whose pair pop was still in flight | **Nothing — no state was ever needed.** A cycle that cannot assemble simply does not assemble and **writes no status**; the refusal lives at the request port (§3.10), keyed by the presentation, not by a thread-wide veto. A thread-wide veto was actively costly: it closed the port on the one cycle the prefetch had, at one FT consumed and one request slot per cycle. The in-flight window it guarded disappeared when the pop moved **to** the fill (D13 ruling 3): there is no cycle in which Fetch names a target it has already freed |
> | `Blocked` (3) | Drain stall (mechanism DELETED, G5/U1) | Nothing: `Idle` is reached by presentation, quiesce, or wake — there is no drain-stall transition that parks a thread |
> | `ItlbWait` (7), `IcacheWaitResponse` (8), `IcacheWaitRetry` (9) | ITLB / I-cache miss waits | Nothing: translation and miss handling are outside this block (§1.5). A missing response is an `Allocated` ledger entry and a stalled cycle, not a state (§2.6) |

> **Note:** `IcacheAccessComplete` is the only I-cache-related state — a transient meaning *a fetch target's bytes were
> delivered into the head's slot*: an arrived response marks its own entry, and only the ledger head's arrival can
> reach the stages (ADR-0052 D9.1, §2.6). It resolves to `Running` at the next edge and the walk falls through to
> extraction in the same cycle.

### 6.2 State Descriptions

| State                  | Encoding | Description                                                                                                                      |
| ---------------------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `Running`              | 0        | Normal fetch. Instructions extracted from `AB0` (continuing into `AB1` for a straddle), pushed to fetchQueue. Issues no request of its own (§3.10 is the only requester) |
| `Idle`                 | 1        | No work. Transitions to `Running` when the **request cursor presents an entry** (§3.11) or on activation |
| `Squashing`            | 2        | Being squashed/redirected. FetchQueue flushed, decoder reset, **both slots forced to `E`**, ledger discarded, cursor re-armed (§3.8). Transitions to `Running` next cycle |
| `TrapPending`          | 5        | Fault pending. Stalls until Commit handles it or a squash redirects. **Not the fault seal**: this status is released by Priority 3a the next cycle (§3.8), whereas a seal holds until the squash the fault provokes arrives — the two are different state by design (ADR-0052 D17, §3.9) |
| `QuiescePending`       | 6        | Quiesce instruction detected. Woken by `wakeFromQuiesce(tid)`                                                                    |
| `IcacheAccessComplete` | 10       | Transient: a fetch target's bytes were DELIVERED — its entry was at the head of the ledger and could be moved into a stage (ADR-0052 D9.1). A response that only marks a non-head entry does not reach this state. Resolves to `Running` at the next cycle boundary |
| ~~`NoGoodAddr`~~       | — (12)   | **DELETED (G10c).** Retired like `FtqWait`: no section ever stated an entry condition and no writer exists in the CL (the enum value and the `_is_valid_paddr` hook are a separate code cleanup, not spec behaviour) |
| ~~`FtqWait`~~          | — (11)   | **DELETED (ADR-0052 D9.4 ruling (1), final at D13/D14).** See §6.1's table: a cycle that cannot proceed writes no status, and the refusal it existed to express moved to the request port, where it is keyed per presentation and not per thread |
| ~~`Blocked`~~          | — (3)    | **Removed earlier (G5/U1):** the drain-stall mechanism is deleted; there is no drain-stall transition |

### 6.3 State Transition Table

| Current State          | Condition                                                   | Next State             | Action                                                                                    |
| ---------------------- | ----------------------------------------------------------- | ---------------------- | ----------------------------------------------------------------------------------------- |
| `Running`              | `AB0` is `E`, or carries no stamp            | `Running` (unchanged)  | **Nothing.** The cycle ends with no status write and no request from this side (§3.1); the end-of-cycle protocol may still fill (§2.6) |
| `Running`              | The thread is under a **fault seal**          | `Running` (unchanged)   | **Nothing assembled**, and `fetch_fault_seal_cycles` increments (§3.9, ADR-0052 D17). The two-slot protocol still runs, so the seal is not a state: it is a refusal to consume a seat, and only a squash clears it |
| `Running`              | Requester granted a presentation                             | `Running`              | One I-cache request raised by §3.10 — never by the walk, and never blocked by a seal either (a sealed thread still prefetches; what it must not do is assemble) |
| `Running`              | Ledger head's response arrives                              | `IcacheAccessComplete` | Marks its own entry; the head's arrival is what can wake the walk                          |
| `Running`              | Response with fault, or a fault reached by the walk | `TrapPending` (surfaced only) | Create a fault-carrying DynInst **and seal the assembly** — the fault is an exit (ADR-0052 D17). `TrapPending` is set only when the fault DynInst is **surfaced**; a **parked** (deferred) fault seals but sets no `TrapPending` status (G10q, §3.9) |
| `Running`              | Commit / decode squash                                       | `Squashing`            | `doSquash()`                                                                               |
| ~~`Running`~~          | ~~Drain stall~~                                             | ~~`Idle`~~             | **DELETED (G5/U1)** — no drain-stall arm exists |
| `Running`              | Quiesce instruction                                         | `QuiescePending`       | Halt fetch; §3.10 also refuses to request while quiescing/trap-pending                      |
| `IcacheAccessComplete` | Next cycle boundary                                         | `Running`              | Single-phase FSM: registered transition; falls through to extraction                        |
| `Squashing`            | Next cycle, no new squash                                   | `Running`              | Priority 6, read against the **committed** status so the transient survives one edge; clears `delayedCommit`. The v1 alternative "`FtqWait` if FTQ empty" is deleted (§6.1) |
| `Idle`                 | The request cursor presents an entry                          | `Running`              | **Replaces both v1 arms** "…or `FtqWait` if the FTQ is empty" and "`FtqWait` && FTQ non-empty → `Running`" (§3.8, ADR-0052 D13 ruling 2) |
| `TrapPending`          | Commit squash                                               | `Squashing`            | New squash overrides (R1)                                                                  |
| `TrapPending`          | `trap_pending` cleared && not a live `Squashing` transient (Priority 3a) | `Running` | Requires the thread to be fetch-eligible (§3.11) so it is ticked. **No "`FtqWait` if FTQ empty" alternative.** This transition does **not** clear the **fault seal** — a status that resolves next cycle cannot hold the assembly across a wait, which is exactly why the seal is separate state (ADR-0052 D17, §3.9) |
| `QuiescePending`       | `wakeFromQuiesce(tid)`                                      | `Running`              | Per-thread wake                                                                            |
| ~~`NoGoodAddr`~~       | ~~Squash arrives~~                                          | —                      | **DELETED (G10c)** — the state is retired, so it has no transition                                                        |
| `Idle`                 | `clearStates(tid)`                                          | `Idle` (unchanged)     | **G10e:** partial reset only — stages and ledger cleared, status untouched. `Running` is reached by the presentation arm above, not by `clearStates` |
| Any                    | `bc_trap_pending[tid]`                                      | `TrapPending`          | Deferred while a `Squashing`+`delayedCommit` transient is live (R1-EXT)                     |

### 6.4 Global Status

| Status     | Condition                                                                                 |
| ---------- | ----------------------------------------------------------------------------------------- |
| `Active`   | Any thread in `Running`, `Squashing`, `IcacheAccessComplete` or `TrapPending`              |
| `Inactive` | All threads in `Idle` or `QuiescePending` (`NoGoodAddr` deleted, G10c)                     |

> **10aeb168:** `TrapPending` was added to the `Active` list (and removed from `Inactive`) so a thread in it is
> ticked and can take its exit transition — mirroring the eligibility change in §3.11. A thread parked in
> `TrapPending` after the faulting NOP flows to Commit must still be ticked so the Priority-3a transition can fire
> once `trap_pending` clears; otherwise the thread is never restored and the core deadlocks. **`FtqWait` no longer
> appears on either list**: the state is deleted (§6.1), and the reason it was on the list — that a parked thread
> must be ticked to observe the queue becoming non-empty — is answered instead by the `Idle → Running` arm on the
> cursor's presentation, since an un-ticked `Idle` thread could never see one.

### 6.5 Reset and Initialization

| State                      | Reset Value              |
| -------------------------- | ------------------------ |
| `fetchStatus[tid]` on `reset_stage` | `Idle`            |
| `fetchStatus[tid]` on `clear_states` | **Untouched (G10e)** — `clear_states` is a partial reset (stages + ledger only); it does not set `Running` or any other status |
| **Assembly pointer**         | **un-seated on `reset_stage`** — no position until the first fill of `AB0` seats it on that target's own first granule (ADR-0052 D16). There is no stored start PC: `clearStates` hands BAC the address, and the target that arrives names the position. `clear_states` itself does **not** un-seat the pointer (see the split row below, U2) |
| ~~`pc[tid]`~~                | — **deleted field** (ADR-0052 D16); no reset value, because there is no stored PC to reset |
| ~~`fetchOffset[tid]`~~       | — **deleted field** (ADR-0052 D16), read off the pointer instead |
| **Fault seal**               | false (unsealed) — only reset and a squash clear it (ADR-0052 D17) |
| `fetchBufPC[0..1]`           | 0                        |
| `fetchBufValid[0..1]`        | false (`AB0 = AB1 = E`)  |
| `abUsed[0..1]`               | false — `C` is combinational and is cleared at the top of every tick (§2.1) |
| ~~`fetchBufActive[tid]`~~    | — **deleted field** (ADR-0052 D14 rule 1); there is no index to reset |
| ~~`fetchBufMergeValid[tid]`~~, ~~`fetchBufMergeLen[tid]`~~ | — **deleted fields** (ADR-0052 C1/D9.4) |
| pointer on `doSquash` | **un-seated** — the squash carries a PC for BAC, never one for the assembly (ADR-0052 D16, §3.8) |
| pointer on `clearStates` | **Untouched (U2)** — `clear_states` is a partial reset that does not un-seat the pointer; the next fill re-seats it on the new target's first granule |
| `macroop[tid]`             | NULL                     |
| `delayedCommit[tid]`       | false                    |
| `stalls[tid].decode`       | false                    |
| `stalls[tid].drain`        | false                    |
| ~~`resteering[tid]`~~      | **deleted field** (ADR-0052 D16 §1.7, #116) |
| `fault_pending_valid[tid]` | false                    |
| `fetchQueue`               | empty (all entries Free) |
| `icacheLinkedBuf`          | empty (all entries Free) |
| `instSeqNum`               | 1 (G10b — counter starts at 1, assigned at drain) |
| `interruptPending`         | false                    |

Thread activation: `clearStates(tid)` is a **partial reset** — it clears the per-thread stages and ledger and
leaves `fetchStatus[tid]` untouched (G10e). `Running` is reached by a **separate transition** (the §3.8
Priority 8 presentation arm, or a wake), not by `clearStates`; `reset_stage` is the act that gives `Idle`.
(`nextTxnId` has no row here: deleted, G10i.)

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
