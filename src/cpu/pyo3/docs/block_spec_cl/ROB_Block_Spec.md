# ROB Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md), [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md)
> **Implementation:** `pymtl3/o3/rob_cl.py` (Pure Pending-Process Pattern, 1-cycle WB→commit latency per ADR 0004)

---

## 1. Interfaces and Signals

### 1.1 Rename → ROB: Insert Request (`rename_to_rob`)

Combinational request. Rename asserts the request and the ROB returns an acknowledge in the same cycle. Entry allocation is registered at the next clock edge (Pure Pending-Process Pattern — insert takes effect in cycle N+1).

`rob_insert_set_can_commit` and `rob_insert_set_executed` are produced combinationally by IEW and forwarded to Rename. `INSERT_FLAG_LATENCY` is 0 for the combinational model used here.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-slot insert request |
| `rob_insert_thread` | ThreadIdWidth | Thread ID for all slots in this request |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instruction payload (Section 2.2). Maps to top-spec `robii_*` bundle |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Set `can_commit` at insert time (NOPs, non-speculative ops) |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Set `is_executed` at insert time (NOPs only; no WB update will arrive for these entries) |
| `rob_insert_allocated_new[InsertWidth][MaxDestRegs]` | InsertWidth × MaxDestRegs | Per-destination flag, set at rename: `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`. Computed by Rename (which has `prev_phys_reg` from RenameMap); consumed by ROB at insert |

**`prev_phys_reg` not passed to ROB (ADR 0005).** `prev_phys_reg` is NOT passed to the ROB. Rename computes `allocated_new` and discards `prev_phys_reg`. Commit derives `prevPhysReg` from `arch_map[arch]` at commit time (per ADR 0005).

**Ack semantics (3 conditions).** `rob_insert_ack[i]` is de-asserted when (1) the slot is not requested, (2) the ROB is full (§2.1 Full conditions), or (3) **SRE exhaustion** (ADR 0034 §2): no IDLE SRE remains in the thread's SRE pool (all `SQUASHING`) and no DISPATCHING SRE is active — insert-side back-pressure that blocks dispatch until an SRE drains. Condition (3) is the sole insert-side SRE stall (the ADR-0045 ledger R6 gate is deleted per ADR 0046 §3).

**P1 identity + P7 position response.** The ROB assigns each ack'd slot its identity key and allocation position combinationally at the request: `rob_insert_rob_idx[i] = tail_ptr % max_entries` (the slot index the entry will occupy — P1, plan-set 2026-09-05) and `rob_insert_alloc_no[i] = alloc_count + i` (the entry's allocation position — P7, ADR 0010; captured by Rename for the checkpoint save request). `rob_insert_sre_id[i]` returns the slot's assigned SRE (ADR 0034 §2). All three are combinational and equal the values `@update_ff` commits.

### 1.2 ROB → Rename: Insert Response (`rob_to_rename`)

Combinational response, valid in the same cycle as the request.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-slot acknowledge. De-asserted if the slot is not requested, the ROB is full, or SRE exhaustion (§1.1) |
| `rob_insert_sre_id[InsertWidth]` | `log2(NumSREs)` × InsertWidth | SRE assigned to each ack'd slot (ADR 0034 §2) — threaded Rename → Dispatch → IQ for the issue-time squash shadow |
| `rob_insert_rob_idx[InsertWidth]` | ROBIdxWidth × InsertWidth | Slot index the entry will occupy (P1 identity key) |
| `rob_insert_alloc_no[InsertWidth]` | PositionWidth × InsertWidth | Allocation position of the entry (P7, ADR 0010) |
| `rob_free_entries_req` | 1 | Free-entry query request (may be tied to `rob_insert_req_valid` OR reduction) |
| `rob_free_entries` | log2(ROBSize+1) | Free entries for `rob_insert_thread` (per SMT policy, Section 2.3) |
| `rob_is_full[MaxThreads]` | MaxThreads | Per-thread ROB full flag; returned bit is `rob_is_full[rob_insert_thread]` |
| `rob_is_empty[MaxThreads]` | MaxThreads | Per-thread ROB empty flag; returned bit is `rob_is_empty[rob_insert_thread]` |

**Per-thread-vector convention.** `rob_is_full[MaxThreads]`, `rob_is_empty[MaxThreads]`, and `rob_free_entries[MaxThreads]` (Section 1.7) are per-thread vectors consumed by Commit (which performs SMT thread selection). The scalar `rob_is_full` / `rob_is_empty` / `rob_free_entries` observed by Rename (Rename_Block_Spec §1.6) is the projected bit `rob_is_full[rob_insert_thread]` / etc., following the same convention as the scalar `rob_free_entries` (Section 3.8). Rename's scalar declaration is a projection, not a divergence.

### 1.3 Rename → ROB: Squash Recovery Walk Request

One-cycle pulse. Initiated when Rename begins restoring the rename map after a squash.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Walk request pulse |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Squash-point sequence number (SQ) — **diagnostic payload** since P7; the functional bound is `rob_squash_walk_start_rob_idx` |
| `rob_squash_walk_ckpt_seqnum` | SeqNumWidth | Checkpoint seqNum — **diagnostic payload** since P7/B2. The caller leaves it 0; Phase 2's start is canonical (oldest live entry, §3.6.1) |
| `rob_squash_walk_start_rob_idx` | ROBIdxWidth | P7 boundary transport (ADR 0010 `(slot, prev)` form): the unoffset instruction slot of the squash boundary; `-1` = empty-ROB fallback (last-retired position). The ROB derives `SQ_pos = alloc_no_of(slot) − prev` |
| `rob_squash_walk_boundary_prev` | 1 | P7: the "boundary = instruction − 1" flag (`ic_include_squash_inst` semantics at the IEW origin; `True` for trap squashAll) |

**Synchronization (per gem5 ref §2.7.5).** Rename issues `rob_squash_walk_req` in the same cycle Commit asserts `rob_squash_req`. The ROB accepts the walk request while in `ROBSquashing` state.

### 1.4 ROB → Rename: Squash Recovery Walk Response

Streaming multi-cycle response. Phase 2 (forward replay) streams to Rename and is not FIP-limited — Rename is stalled during recovery and must accept every beat. Phase 3 (free collection) pushes to FIP and is back-pressured by `cmt_fip_full` (ADR 0002: small FIP FIFO + back-pressure); when `cmt_fip_full` is asserted, the ROB holds `free_walk_ptr[tid]` and `rob_squash_walk_valid[]` stable across the stall cycle.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Per-entry valid in the current beat |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Entry sequence number |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | Architectural destination register IDs |
| `rob_squash_walk_allocated_new[SquashWidth][MaxDestRegs]` | 1 × SquashWidth × MaxDestRegs | Per-destination flag, skip setEntry/FIP push if 0 |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Allocated physical register (to be freed after squash) |
| `rob_replay_walk_done` | 1 | Phase 2 (forward replay) walk complete |
| `rob_free_walk_done` | 1 | Phase 3 (free collection) walk complete |
| `rob_squash_walk_abort` | 1 | Asserted when `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`. Both walks must be aborted |

### 1.5 Rename → ROB: Checkpoint Metadata Update

Rename signals checkpoint save/restore events as metadata updates. The ROB consumes these to bound the forward replay range (Phase 2 of §3.6); it does not initiate saves/restores. Checkpoint snapshots (RenameMap/FreeList state) live in RenameMap/FreeList, not in the ROB (per ADR 0005).

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_ckpt_save_valid` | 1 | Rename signals a checkpoint save occurred |
| `rob_ckpt_save_seqnum` | SeqNumWidth | The trigger instruction's seqNum (diagnostic since P8) |
| `rob_ckpt_save_rob_idx` | ROBIdxWidth | The trigger's slot index (P8 tag half) |
| `rob_ckpt_save_alloc_no` | PositionWidth | The trigger's allocation position (P7) — maintained as the **diagnostic mirror** `_state_ckpt_alloc_no`; the Phase-2 walk must NOT read it (defect B2, ADR 0010) |
| `rob_ckpt_save_ckpt_id` | `ceil(log2(NumCheckpoints))` | Global rename-map slot id being saved (P8) |
| `rob_ckpt_restore_valid` | 1 | Rename signals a checkpoint restore occurred (on squash) |
| `rob_ckpt_restore_seqnum` | SeqNumWidth | The restored checkpoint's seqNum (diagnostic since P8) |
| `rob_ckpt_restore_rob_idx` | ROBIdxWidth | P7 boundary transport: unoffset instruction slot of the restore boundary (`-1` = fallback) |
| `rob_ckpt_restore_rob_idx_prev` | 1 | P7: "boundary = instruction − 1" flag |
| `rob_ckpt_restore_ckpt_id` | `ceil(log2(NumCheckpoints))` | Selected checkpoint slot; `≥ 0` selects that slot's stored trigger position as the functional restore bound (P8) |

**Restore-bound derivation (P7/P8).** `restore_pos` = the selected slot's stored `alloc_no` when `restore_ckpt_id ≥ 0`; else `alloc_no_of(rob_idx) − rob_idx_prev`; else the last-retired position (empty-ROB fallback). `ckpt_slot_index` is then recomputed as the **diagnostic mirror**: the first surviving entry strictly younger than `restore_pos` (the position-domain image of "first entry with `seqnum > restore`").

**Note.** The ROB does not initiate saves/restores; it consumes them as metadata updates to bound the forward replay range.

### 1.6 Commit → ROB: Read / Retire / Squash / Find / Clear CanCommit

Commit issues read/retire/clear as combinational operations; squash is a one-cycle pulse that starts a multi-cycle walk.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read the head entry of `rob_read_head_thread` |
| `rob_read_head_thread` | ThreadIdWidth | Thread for head read/free-entry query |
| `rob_read_entry_req` | 1 | Read the entry at `rob_read_entry_rob_idx` — the **arbitrary-index (non-head) entry read, scoped to the squash-anchor use**: Commit's squash emission fetches the boundary entry's `vsq_snap`/`lq_snap` frontiers through it (`rob_entry(anchor)`, Commit §3.7 — ADR 0043 **§20 G-38**). Combinational (0-cycle), like the head read |
| `rob_read_entry_thread` | ThreadIdWidth | Thread whose entry is targeted |
| `rob_read_entry_rob_idx` | ROBIdxWidth | ROB slot to read — the squash boundary anchor (`ic_squash_rob_idx`, or `ic_mispredict_inst[0].ic_misp_rob_idx` on the mispredict path — Commit §3.7) |
| `rob_retire_req` | 1 | Retire up to `rob_retire_count` head instructions |
| `rob_retire_thread` | ThreadIdWidth | Thread to retire |
| `rob_retire_count` | log2(commitWidth+1) | Maximum instructions Commit intends to retire this cycle |
| `rob_squash_req` | 1 | Squash request pulse |
| `rob_squash_seqnum` | SeqNumWidth | Squash boundary seqNum — **diagnostic payload** since P7; the functional boundary is `(rob_squash_rob_idx, rob_squash_boundary_prev)`. Commit drives the appropriate value depending on the source (see Section 3.5.1) |
| `rob_squash_thread` | ThreadIdWidth | Thread to squash |
| `rob_squash_rob_idx` | ROBIdxWidth | P7 boundary transport (ADR 0010): unoffset instruction slot of the squash boundary; `-1` = empty-ROB fallback |
| `rob_squash_boundary_prev` | 1 | P7: "boundary = instruction − 1" flag (Commit §3.7 `ic_include_squash_inst` at the IEW origin; `True` for trap squashAll) |
| `bc_thread_exiting` | MaxThreads | Commit-driven per-thread "thread is exiting" flag. When asserted, the squash invalidation walk overrides its per-cycle count to `count[tid]` (Section 3.5). *Transport note:* the CL carries this as a field of the squash request (`ROBSquashReq.bc_thread_exiting`) rather than a standalone wire — same semantics, one request message |
| `rob_find_req` | 1 | Find instruction by slot identity |
| `rob_find_thread` | ThreadIdWidth | Thread to search |
| `rob_find_rob_idx` | ROBIdxWidth | Target slot index — the **P1 identity key** (match on `entry.rob_idx`) |
| `rob_find_seqnum` | SeqNumWidth | Target sequence number — **diagnostic payload** since P1 |
| `rob_peek_req` / `rob_peek_rob_idx` | ROBIdxWidth | **ADR-0048 P2.1:** O(1) slot read for the branch-resolve join (Commit §3.7.1). Direct slot addressing (`rob_idx` IS the logical pointer) + identity/window/squashed self-check — NOT a window scan; a wrap-recycled slot reads NOT-FOUND. Combinational, always ready |
| `rob_clear_can_commit_req` | 1 | Clear `can_commit` on the head entry (non-speculative scheduling) |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Thread whose head entry is targeted |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | Sequence number of the head entry being cleared; used for debug / consistency checks |
| `rob_sre_query()` | — | Combinational CalleeIfcCL read of the per-thread SRE list: per-thread `{sres: [{state, boundary, boundary_pos}], alloc_count, tail_ptr, max_entries}`, always ready. **Two consumers:** the IQ's issue-time squash shadow (ADR 0034 §6) and, since the IEW-squash guard was re-keyed onto the SRE cancel test, **Commit** (§3.7 of the Commit spec). Commit indexes one SRE by `sre_id` (direct 4:1 lookup, not a scan) to reject a stale squash whose instruction sits above that SRE's `boundary_pos`. Asserts F2 (a SQUASHING SRE's `youngest_pos` is within `2·max_entries` of `alloc_count`). |

**Squash-source agnostic.** All squash types (branch mispredict, memory violation, fault/trap, TC-write, `SquashAfter`, LRQ-full breaker) arrive via the same `rob_squash_req` interface. The ROB does not distinguish between squash sources — it only processes the boundary (`rob_squash_rob_idx` + `rob_squash_boundary_prev`, P7) and `rob_squash_thread`. Commit drives the appropriate boundary for each source (Commit §3.7).

**Why the anchor read is its own port (and not an existing one).** `rob_read_entry_*` exists for exactly one consumer: the §20 G-38 squash emission's read of `rob_entry(anchor).vsq_snap`/`.lq_snap` (Commit §3.7; the entry fields are §2.2's). It is **not** routed through the head read (that returns `head_ptr[tid]`'s entry, §3.2) or through `rob_find_*` (which walks the window from the head): the boundary seqNum is a **diagnostic mirror** of the slot (Commit §1.1's `ic_squash_seqnum` row — it never decides the squash), and §20 G-38 anchors the range on the **slot**, so the frontier read is indexed by `rob_idx`, never by seqnum. No other Commit access needs an arbitrary-index read.

### 1.7 ROB → Commit: Response

Head read and find responses are combinational. Retire and squash acknowledgements are asserted in the request cycle (squash completion is multi-cycle, see Section 3.5).

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction payload (Section 2.2). Maps to top-spec `robhi_*` bundle, including `robhi_status` |
| `rob_head_valid` | 1 | Head exists (`count[tid] > 0`) |
| `rob_head_ready` | 1 | Head is commit-eligible (`can_commit == 1`) |
| `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | Per-thread head-exists signals |
| `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | Per-thread head-ready signals |
| `rob_can_commit` | 1 | OR-reduction of `rob_head_ready_per_thread`; quick check for Commit |
| `rob_entry_vsq_snap` | `VSQIdW` = `IdxW(VSQSize) + 2` | Response to `rob_read_entry_req` (§1.6): the read entry's `vsq_snap` (§2.2) — combinational (0-cycle); the VSQ-id range bound the squash emission drives out (Commit §3.7; ADR 0043 **§20 G-38**) |
| `rob_entry_lq_snap` | `LQIdW` = `IdxW(VLQSize) + 2` | Response to `rob_read_entry_req` (§1.6): the read entry's `lq_snap` (§2.2) — combinational (0-cycle); the LQ-position range bound (§20 G-38; width per **§20 G-33**) |
| `rob_retire_ack` | 1 | Retire request accepted |
| `rob_retire_count_actual` | log2(commitWidth+1) | Number of instructions actually retired |
| `rob_squash_done[MaxThreads]` | MaxThreads | Per-thread squash walk completed |
| `rob_find_inst` | DynInstWidth | Found instruction; invalid if not found |
| `rob_free_entries[MaxThreads]` | log2(ROBSize+1) × MaxThreads | Per-thread free entries |
| `rob_is_empty[MaxThreads]` | MaxThreads | Per-thread structural empty |
| `rob_entries_changed[MaxThreads]` | MaxThreads | One-cycle pulse when `count[tid]` changes (insert or retire); drives `bc_used_rob` |
| `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | Per-thread sequence number of the most recently inserted (or squash-updated) instruction; replaces Commit's internal `youngestSeqNum`. Updated on insert (Section 3.1) and on `rob_squash_req` (Section 3.5.1). ROB owns this state (ADR 0001). **Checker/diagnostic only** since the SRE cancel test became the functional age guard: Commit reads it solely to raise on disagreement with the SRE verdict (Commit §3.7, ADR 0042). |
| `rob_head_batch_insts[commitWidth]` / `rob_head_batch_valid[commitWidth]` | DynInstWidth × commitWidth / commitWidth | **Multi-normal-commit export (plan-set 2026-09-26 HD-1):** up to `commitWidth` CONTIGUOUS head entries in program order, each with the full `ROBHeadInst` payload (incl. `robhi_bb_idx` for the HD-4 no-BB-span stop). Combinational read of committed state; the batch stop conditions (fault/squash/MCE/non-spec/can_commit/BB) live in Commit (§3.2/§3.3), the ROB export stays raw |
| `rob_alloc_ptr_per_thread[MaxThreads]` | log2(ROBSize) × MaxThreads | P8 (ruling D7): per-thread alloc pointer (`tail_ptr`) — checkpoint-tag `(rob_idx, gen)` window state |
| `rob_gen_per_thread[MaxThreads]` | 2 × MaxThreads | P8: per-thread window generation (alloc-wrap counter) |
| `rob_alloc_count_per_thread[MaxThreads]` | PositionWidth × MaxThreads | P7: per-thread allocation counter (position key base) |
| `rob_max_entries_per_thread[MaxThreads]` | log2(ROBSize+1) × MaxThreads | P7: per-thread capacity cap (position modulus) |
| `rob_last_retired_alloc_no_per_thread[MaxThreads]` | PositionWidth × MaxThreads | P7: position of the most recent retire (−1 = none) — the SRE drain marker and empty-ROB boundary fallback |

**`rob_is_empty` vs `bc_rob_empty`.** `rob_is_empty[tid]` (structural, `count[tid] == 0`) is distinct from `bc_rob_empty` (Commit's four-way conjunction including store-WB completion and `committedStores` — see Commit_Block_Spec.md §3.9). The ROB only exposes the structural signal; the store-aware empty is a Commit derivation.

**`bc_rob_squashing` derivation.** Commit translates `rob_status[tid] == ROBSquashing` (or `!rob_squash_done[tid]`) into the backward-bus `bc_rename_rob_squashing[tid]` and `bc_iew_rob_squashing[tid]` signals (see O3_Control_Spec.md §1.6 and Commit_Block_Spec.md §1.6). The ROB does not drive `bc_*` signals directly.

**Naming note.** The gem5 block spec uses `rob_squash_ack` (1-bit). This spec uses `rob_squash_done[MaxThreads]` (per-thread vector) to match O3_Control_Spec.md §2.4 and Commit_Block_Spec.md §1.2; the two are semantically equivalent (per-thread squash completion).

### 1.8 WB → ROB: Completion Status Update

Combinational update bus. The ROB stores completion flags, fault, and misc-register values. Branch direction/mispredict and `dest_reg`/`result`/`effective_addr` are pass-through to IEW, Commit, IQ, Scoreboard, PhysRegFile, and LSQ.

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction update valid |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates on the bus this cycle |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth × MaxWidth | Target instruction sequence number |
| `wb_rob_update_set_completed[MaxWidth]` | MaxWidth | One uop of the target instruction completed (U-168): decrement the entry's `uops_remaining` counter (§2.2); `is_executed`/`can_commit` set only when the counter reaches 0 (§3.3) |
| `wb_rob_update_set_can_commit[MaxWidth]` | MaxWidth | Set `can_commit = 1` |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth × MaxWidth | Execution fault (0 = no fault); stored in entry |
| `wb_rob_update_branch_taken[MaxWidth]` | MaxWidth | Resolved branch direction; pass-through to IEW/Commit, not stored |
| `wb_rob_update_branch_mispredict[MaxWidth]` | MaxWidth | Branch mispredict flag; pass-through to IEW/Commit, not stored |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` | DataWidth × MaxWidth × MaxMiscRegs | Misc-register destination values; stored in entry |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth × MaxWidth × MaxDestRegs | Destination physical registers; pass-through |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | DataWidth × MaxWidth × MaxDestRegs | Execution result data; pass-through to PhysRegFile |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth × MaxWidth | Load/store effective address; pass-through to LSQ |

---

## 2. Internal Data Structures

### 2.1 Per-Thread Circular SRAM Ring Buffer

Each thread owns a logical ring buffer in the shared ROB SRAM. Pointers and counts are per-thread; the SRAM array is shared and indexed according to the SMT policy (Section 2.3).

| Variable | Type | Description |
|----------|------|-------------|
| `head_ptr[tid]` | log2(ROBSize) | Oldest valid entry |
| `tail_ptr[tid]` | log2(ROBSize) | Next free slot |
| `count[tid]` | log2(ROBSize+1) | Number of valid entries for this thread |
| `maxEntries[tid]` | log2(ROBSize+1) | Per-thread capacity cap (SMT policy) |
| `youngest_seqnum[tid]` | SeqNumWidth | Sequence number of the most recently inserted (or squash-updated) instruction |
| `rob_status[tid]` | 2-bit enum | `Idle`, `Running`, `ROBSquashing` |
| `done_squashing[tid]` | 1 | Squash walk complete flag |
| `squashed_seqnum[tid]` | SeqNumWidth | Squash target sequence number |
| `squash_it[tid]` | log2(ROBSize) | Squash invalidation iterator; initialized to `(tail_ptr - 1) mod ROBSize` |
| `replay_walk_in_progress[tid]` | 1 | Phase 2 (forward replay) walk active. Set on Phase 2 start, cleared on `rob_replay_walk_done` or abort |
| `free_walk_in_progress[tid]` | 1 | Phase 3 (free collection) walk active. Set on Phase 3 start, cleared on `rob_free_walk_done` or abort |
| `replay_walk_ptr[tid]` | log2(ROBSize) | Phase 2 iterator; initialized to `head_ptr[tid]` — the **oldest live entry** (B2 fix, ADR 0010: the walk must NOT read `ckpt_alloc_no`/`ckpt_slot_index`) |
| `free_walk_ptr[tid]` | log2(ROBSize) | Phase 3 iterator; initialized to `(tail_ptr[tid] - 1) mod ROBSize` (youngest squashed entry) |
| `ckpt_seqNum[tid]` | SeqNumWidth | SeqNum of the active checkpoint — **diagnostic** since P8. Updated on `rob_ckpt_save_valid`/`rob_ckpt_restore_valid` |
| `ckpt_slot_index[tid]` | log2(ROBSize) | SRAM slot index of the oldest surviving entry. Set at checkpoint save; recomputed at restore (§1.5's restore-bound derivation) as a diagnostic mirror |
| `alloc_count[tid]` | PositionWidth | P7: running allocation counter — how many entries this thread has ever inserted. A live slot's position is `alloc_count − age(slot)`, `age(slot) = (tail_ptr − slot) mod max_entries` (HW: `(gen, idx)` pair, ADR 0010) |
| `last_retired_alloc_no[tid]` | PositionWidth | P7: position of the most recent retire (−1 = none) — SRE drain marker (`last_retired ≥ youngest_pos` ⇒ IDLE) and empty-ROB boundary fallback |
| `squashed_pos[tid]` | PositionWidth | P7: position-domain squash-boundary walk-stop memory (replaces the functional use of `squashed_seqnum`) |
| `walk_sq_pos[tid]` | PositionWidth | P7: continue-path memory of `SQ_pos` (mirrors `walk_sq`'s seqnum mirror) |
| `ckpt_gen[tid]` | 2 | P8 (D7): window generation — incremented on alloc-pointer wrap; exported for the `(rob_idx, gen)` checkpoint tags |
| `ckpt_alloc_no[tid]` / `ckpt_alloc_no_slots[NumCheckpoints]` | PositionWidth | P7/P8: save/restore-maintained **diagnostic mirrors** of trigger positions; the Phase-2 walk must NOT read them (defect B2) |

**SMT addressing.** Each thread stores its entries in a logically contiguous ring. The physical SRAM index for a thread pointer `ptr` is:

```
// Partitioned / Threshold: fixed per-thread slice
base[tid]  = tid * partitionSize     // partitionSize = ceil(ROBSize / numThreads)
index(ptr) = (base[tid] + ptr) mod ROBSize

// Dynamic: logical pointer roams the full ROB address space
base[tid]  = 0
index(ptr) = ptr mod ROBSize
```

Under `Dynamic`, per-thread pointers may alias in address space; correctness is ensured by the global occupancy check (`sum(count[tid']) <= ROBSize`).

**Full/empty conditions:**

| Condition | Expression |
|-----------|------------|
| Empty | `count[tid] == 0` |
| Full (Partitioned/Threshold) | `count[tid] == maxEntries[tid]` |
| Full (Dynamic) | `sum(count[tid']) == ROBSize` |

When `head_ptr[tid] == tail_ptr[tid]`, `count[tid]` disambiguates empty vs. full.

### 2.2 ROB Entry Format

A single physical entry layout. Fields written by Rename are stable from allocation; fields written by WB update when execution completes.

| Field | Width | Written by | Purpose |
|-------|-------|------------|---------|
| `seqnum` | SeqNumWidth | Rename | Instruction identifier — **diagnostic payload** since P1 |
| `rob_idx` | ROBIdxWidth | Rename (ROB assigns) | **P1 identity key**: the slot index this entry occupies (`tail_ptr % max_entries` at allocation). Lookup key for WB update / find / peek / reclaim; equal to the logical pointer so a wrap-recycled slot reads NOT-FOUND |
| `tid` | ThreadIdWidth | Rename | Thread ownership |
| `pc` | AddrWidth | Rename | Instruction PC |
| `bb_idx` | BBIdxWidth | Rename | Fetch-BB row identity (I6: `None` = no known row, never coerced to 0) — carried to Commit's `bc_bb_idx`/`bc_commit_bb_idx` (BPU training, HD-4) |
| `inst_size` | 3–4 | Rename | Instruction size in bytes (RVC: 2 or 4) — PC advance and corrective BTB training |
| `is_squashed` | 1 | Rename / Squash | Mirrors top-level `isSquashed`. Set by squash invalidation walk |
| `is_executed` | 1 | Rename / WB | Mirrors top-level `isExecuted`. Execution complete. Consumed by Commit for non-speculative scheduling and commit eligibility (see Commit_Block_Spec). Under U-168, WB sets it only at the update that drains `uops_remaining` to 0 (§3.3) — a partial count never sets it |
| `can_commit` | 1 | Rename / WB / Commit clear | Mirrors top-level `canCommit`. Commit-eligibility gate |
| `uops_remaining` | log2(uopNum_max+1) | Rename / WB | **U-168 completion counter (RULED 2026-11-22, option (b)) — the XiangShan `uopState` countdown form.** Completions still owed before this instruction counts as executed. Loaded at insert (§3.1) with the instruction's decoded uop count (1 for a single-uop instruction); legal counts run 1–8 under the kind-split ceiling `uopNum_max = 8` (W2-F15, LSQv2 Block §2), so the counter holds 0–8 and the width is 4 bits. Each `wb_rob_update_set_completed` update decrements it by 1, saturating at 0 (§3.3); `is_executed` sets exactly when it reaches 0. A fault latch forces it to 0 (§3.3). Don't-care while `is_squashed` |
| `status` | 2 | derived | Encoded entry state exported as `robhi_status`: `InROB` (0) if `!is_squashed && !can_commit`, `CanCommit` (1) if `!is_squashed && can_commit`, `Squashed` (2) if `is_squashed` |
| `fault` | FaultWidth | WB | Execution fault (0 = none) |
| `num_dests` | log2(MaxDestRegs+1) | Rename | Number of destination registers |
| `flat_dest_reg[MaxDestRegs]` | RegIdWidth | Rename | Architectural destination register IDs |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Rename | Speculative physical destination registers |
| `allocated_new[MaxDestRegs]` | 1 × MaxDestRegs | Rename | Per-destination flag: 1 if a new physical register was allocated, 0 if pinned reuse. Set at rename: `allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d]) ? 1 : 0`. Used during Phase 2 (skip setEntry if 0) and Phase 3 (skip FIP push if 0) |
| `is_store` | 1 | Rename | Store flag for commit store writeback |
| `reclaimed` | 1 | Phase-3 walk | **Revision 6i (load-bearing):** set when the continuous free-on-complete walk frees this entry's dest phys regs (via FIP); cleared at insert. Guarantees free-once across overlapping/subsumed squash ranges; gates the squashed-only retire (6j) |
| `strictly_ordered` | 1 | Rename | COMMIT-S1: dedicated flag (not `is_store` proxy) for strictly-ordered load release |
| `is_load` / `is_atomic` / `is_lr` / `is_store_conditional` / `inst_word` | 1 / 1 / 1 / 1 / 32 | Rename | Perf-counter classification (plan-set 2026-09-02): carried so Commit counts architecturally-executed loads/LR/stores/SC without re-decoding; `is_lr` derived from the raw word when absent (LR = opcode 0x2F, funct5=2) |
| `serialize_after` | 1 | Rename | Set if instruction has `SerializeAfter` semantics; Commit uses this for squashAfter Phase 1 (batch-tail stop, HD). CL addition; extracted from DynInst |
| `num_misc_dests` | log2(MaxMiscRegs+1) | Rename | Number of misc-destination registers |
| `dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Rename | Misc-register destination indices |
| `dest_misc_reg_val[MaxMiscRegs]` | DataWidth | WB | Misc-register destination values |
| `dest_fflags_val` | 8 | WB | D9: renamed fflags dest value (8-bit fcsr composite). Retire-time record; the committed value is read via the arch-map mapped read (ADR 0050 — no CSRFile commit write) |
| `trap_updates` | dict | WB | ADR 0040 §4 Mechanism 1: the per-CSR trap/return update dict `{csr_num: value}` computed by the FUPool and carried via `wb_rob_update`. For returns (mret/sret/mnret, fault_code==0) Commit applies it unchanged at the trap-take |
| `branch_type` / `is_uncond` | 8 / 1 | Rename | Branch classification for the resolve-join (ADR-0048 P2.4): `bc_resolve_branch_type`/`is_uncond`/`is_call` derivation |
| `vsq_snap` | `VSQIdW` = `IdxW(VSQSize) + 2` (VSQ-id age-key space) | Rename | Dispatch-time **VSQ allocation frontier** at this instruction's dispatch position, sampled **after the instruction's own SQ half reserves** — the EXCLUSIVE post-dispatch frontier (U-001, RULED 2026-11-12): the first VSQ id the instruction did not allocate, so the range `≥` it cancels exactly the instruction's younger entries and spares its own. (Formerly the pre-own-reserve frontier — the per-instruction store of the quantity the execute ports carry per-uop as `sq_snap` — SUPERSEDED for this field by U-001; the uop-carried `sq_snap` itself stays pre-dispatch, LSQv2 Block §0.) Read off the boundary entry by the squash emission (note below) |
| `lq_snap` | `LQIdW` = `IdxW(VLQSize) + 2` (LQ-position age-key space) | Rename | Dispatch-time **VLQ allocation frontier** at this instruction's dispatch position, sampled **after its LQ half reserves** — the load-side counterpart of `vsq_snap`, the exclusive post-dispatch frontier (U-001, RULED 2026-11-12). Same squash-emission read (note below) |
| `fs_idx` | `IdxW(VLQSize)` | Rename (stamped at dispatch) | The MergeBuffer fault-record index (LSQv2 MergeBuffer §2) of this instruction if it is a vector load — born invalid at insertion; stamped at the instruction's first-sibling dispatch accept with the value the accept's combinational `alloc_slot` return carries (the `vsq_snap` composition class: a dispatch-allocation value carried on the entry to retire/squash), and stable from the stamp. Read at the retire batch (Commit §3.4 step 12), by the squash walk (§3.6), and by Commit's fault-retire arm (Commit §3.6) and interrupt take (Commit §3.11) for a head retired outside the batch and the walk, to free the record exactly once (U-049, RULED 2026-11-23; head-arm reads added by the Neon F8 fix, 2026-11-25). **Width (U-049 UPDATE, RULED 2026-11-25): `IdxW(VLQSize)` — the fault-record table's depth is `VLQSize` (MergeBuffer §2), not `ROBSize`.** Invalid for every instruction that is not a vector load. |

> **`vsq_snap`/`lq_snap` — write edge and read edge (ADR 0043 §20 G-38).** The squash boundary is instruction-granular — a **ROB slot** — so these are **two per-entry fields, not a per-uop array** (§20 G-38 rejected the per-uop id array and the ~~`(rob_idx, uop_idx)`~~ pair; the family-wide fan-out contract is LSQParentCL §3.2, the emission Commit §2/§3.7). **Write edge:** both fields ride the `rob_insert_inst` payload (§1.1) and are latched at Rename→ROB insertion (§3.1's payload copy), from the dispatch router's **combinational `enq_alloc` returns** — the VSQ and VLQ both return combinationally (ADR 0024 D1), and the router knows the instruction's own allocation count on the same cycle, so the post-own-reserve (exclusive) frontier is available on the allocation cycle exactly as the pre-own-reserve one was (U-001, RULED 2026-11-12 — the sample is taken at the instruction's dispatch position, AFTER its own SQ/LQ halves reserve). **Read edge:** the squash emission reads the RANGE START off the boundary entry — the ROB slot `ic_squash_rob_idx` names (`rob_entry(anchor).vsq_snap` / `.lq_snap`, Commit §3.7 — or the previous entry's, or the per-thread post-commit register at the head, per §3.7's start selection) — and drives it out alongside it; the fan-out applies `≥` start in both arms (U-001: `ic_include_squash_inst` selects the start source at the emission, and the `≥`/`>` selection survives only in the rob_idx-membership rows) (Commit §1.1/§3.7), and the VSQ/VLQ apply that range against their own indexed pointers — no CAM over `rob_idx`, no `uop_idx` anywhere. Like every Rename-written field the values are stable from allocation; the squash walk (§3.5) modifies only `is_squashed`/`can_commit`, so they survive to the emission.

> **Shared per-thread fault slot (ADR 0040 §4 Mechanism 2).** In addition to the per-entry `fault`/`trap_updates`, the ROB keeps ONE shared per-thread slot holding the **oldest non-squashed faulted** entry's `{seqnum, rob_idx, fault, trap_updates}` (empty ⇔ `!fault_valid`). A younger fault never overwrites an older one; a squashed or retired holder releases the slot (the next-oldest non-squashed fault re-populates it when its WB lands). **Head-read semantics:** when the head IS the slot's entry (matched on `rob_idx`), `rob_head_inst.robhi_fault`/`robhi_trap_updates` are forwarded from the **slot** so Commit takes the correct oldest fault with its update dict; a head that is a different (older, benign) instruction keeps its own entry values. This is what makes the TAKE decision immune to wrong-path younger faults.

### 2.3 SMT Sharing Policies

`robPolicy` selects how total capacity is divided among threads.

| Policy | `maxEntries[tid]` | Free-entry formula |
|--------|-------------------|--------------------|
| `Dynamic` | `ROBSize` | `ROBSize - sum(count[tid'])` |
| `Partitioned` | `ROBSize / numThreads` | `maxEntries[tid] - count[tid]` |
| `Threshold` | `smtROBThreshold` | `maxEntries[tid] - count[tid]` |

> **REQUIRED FOR LSQ V2 (ADR 0043; LSQv2 Block §2.6).** The stated value of `robPolicy` is `Partitioned` (changed 2026-11-24). Under the stated policy each thread's capacity is the total divided by the number of ENABLED threads — `numActiveThreads` in §6.4's recomputation, the divisor the table above and §2.1's addressing form spell `numThreads` — and the enabled thread count must be a power of two, so the division is exact and each thread's entries occupy a disjoint slice (§2.1). `Dynamic` and `Threshold` remain defined as non-stated alternatives; their definitions, arbitration and full conditions are unchanged. This change stands in the ROB spec because LSQ v2 requires it (neighbor-touch rule, 2026-11-24): LSQv2's two virtual queues are statically partitioned over the same enabled-thread count, and their sizing rule is stated against the ROB's stated policy.

Under `Dynamic`, multiple threads **requesting** insertion in the same cycle are arbitrated round-robin (one thread selected per cycle — the `rob_insert_thread` interface is single-tid per request, see §1.1); an empty thread requesting insertion takes priority over non-empty threads to prevent starvation.

**Round-robin pointer rotation.** Under `Dynamic` policy, the round-robin priority pointer must rotate *every cycle*, not only on insert cycles. Rotating only on insert cycles allows a thread that is consistently blocked (e.g., waiting for a squash to complete) to be starved by another thread that always inserts when the pointer happens to favor it. Unconditional rotation gives each thread a fair turn at the highest priority over a `numThreads`-cycle window, even during cycles when no inserts are possible. (CONTEXT.md item 1: this arbitration is not implemented in the current CL model; masked by `MaxThreads = 1`.)

---

## 3. Functionalities

### 3.1 Insert (Rename)

For each requested slot `i` where `rob_insert_req_valid[i]` is asserted:

```
inserted_any = 0
full = (count[tid] == maxEntries[tid]) or
       (robPolicy == Dynamic and sum(count[tid']) == ROBSize)
for i where rob_insert_req_valid[i]:
    if full:
        rob_insert_ack[i] = 0
    else:
        // ADR 0034 §2: SRE assignment BEFORE ack — exhaustion blocks without
        // inflating the count. Share the DISPATCHING SRE across the bundle;
        // allocate an IDLE one for the first slot; none IDLE ⇒ ack=False.
        sre_id = dispatching_sre_id[tid] or allocate_idle_sre()
        if sre_id < 0: rob_insert_ack[i] = 0; continue
        slot = tail_ptr[tid]
        rob_entry[slot] = rob_insert_inst[i]
        rob_entry[slot].rob_idx      = slot                   // P1 identity
        rob_entry[slot].is_squashed  = 0
        rob_entry[slot].is_executed  = rob_insert_set_executed[i]
        rob_entry[slot].can_commit   = rob_insert_set_can_commit[i]
        rob_entry[slot].uops_remaining = 0 if rob_insert_set_executed[i] else rob_insert_inst[i].uopNum   // U-168 (§2.2): the decoded uop count; a preset-executed entry owes no WB update, so it loads drained
        rob_entry[slot].reclaimed    = 0                      // 6i: slot-reuse safety
        for d in 0 .. MaxDestRegs-1:
            rob_entry[slot].allocated_new[d] = rob_insert_allocated_new[i][d]
        youngest_seqnum[tid] = rob_insert_inst[i].seqnum   // insert-time update (Scenario 1, §3.5.1); diagnostic since ADR 0042
        alloc_count[tid] += 1                              // P7 position
        if tail_ptr+1 == maxEntries: ckpt_gen[tid] = (ckpt_gen[tid]+1) mod 4   // P8 wrap
        tail_ptr[tid] = (tail_ptr[tid] + 1) mod ROBSize
        count[tid]   = count[tid] + 1
        rob_insert_ack[i] = 1
        resp.sre_id[i] = sre_id; resp.rob_idx[i] = slot; resp.rob_alloc_no[i] = alloc_count-1
        inserted_any = 1
        full = (count[tid] == maxEntries[tid]) or
               (robPolicy == Dynamic and sum(count[tid']) == ROBSize)
rob_entries_changed[tid] = inserted_any
```

State updates are registered (Pure Pending-Process Pattern: 1-cycle latency). The acknowledge is combinational based on the pre-update count. The `youngest_seqnum[tid]` insert-time update is overridden by the Commit-driven squash update of Section 3.5.1 when both fire in the same cycle. SRE `youngest_pos` advances to each inserted slot's position (the DISPATCHING SRE's epoch).

### 3.2 Head Read and Retire (Commit)

**Head read:**

```
entry = rob_entry[head_ptr[tid]]
rob_head_inst   = entry
rob_head_valid  = (count[tid] > 0)
rob_head_ready  = entry.can_commit
```

**Retire:**

```
retired = 0
limit   = min(rob_retire_count, commitWidth)
while retired < limit and count[tid] > 0 and rob_entry[head_ptr[tid]].can_commit:
    if rob_retire_squashed_only and not entry.is_squashed:
        break        // bulk drain never consumes a non-squashed entry
    if rob_retire_squashed_only and entry.is_squashed and not entry.reclaimed:
        break        // 6j: squashed entries drain only AFTER the free walk
                     // reclaimed their dests (else the dests leak)
    if rob_entry[head_ptr[tid]].is_squashed:
        // drain without architectural effect
    else:
        // normal commit: Commit updates RenameMap/FreeList using head fields
    last_retired_alloc_no[tid] = alloc_no_of(entry)   // P7 SRE-drain marker
    head_ptr[tid] = (head_ptr[tid] + 1) mod ROBSize
    count[tid]   = count[tid] - 1
    retired      = retired + 1
rob_retire_count_actual = retired
rob_retire_ack          = 1
rob_entries_changed[tid] = (retired > 0)
```

`rob_retire_ack` means "request processed" (always 1 when `rob_retire_req` is asserted), not "at least one retired" — use `rob_retire_count_actual` (Commit §3.2 note m2).

### 3.3 WB Update

For each valid update `i` (where `i < wb_rob_update_size`), locate the entry by **`(wb_rob_update_tid[i], wb_rob_update_rob_idx[i])`** — the P1 identity key: `rob_idx` IS the logical pointer, so this is a **direct index computation** (decode `(tid, rob_idx)` → physical slot), not a CAM; `wb_rob_update_seqnum[i]` is a diagnostic payload (`WB_ROB_LOOKUP_LATENCY` is 0 here) — and write:

```
if wb_rob_update_fault[i] != 0:
    # U-168 fault rule: a latched fault is the instruction's last word — the
    # remaining uops are abandoned to the trap squash and never complete, so
    # the counter is forced to 0 (the XiangShan flush-forces-zero form) and
    # the entry becomes executed/committable for the trap. WriteBack's fault
    # arm always pairs the fault with set_completed = 1, so this subsumes
    # that update's decrement.
    entry.uops_remaining = 0
    entry.is_executed = 1
    entry.can_commit  = 1
elif wb_rob_update_set_completed[i]:
    # U-168: one uop of the instruction completed. Saturating decrement —
    # a straggler update at an already-drained counter is absorbed at 0,
    # never wraps. The bits set only when the last owed completion lands.
    entry.uops_remaining = max(entry.uops_remaining - 1, 0)
    if entry.uops_remaining == 0:
        entry.is_executed = 1
        entry.can_commit  = 1
if wb_rob_update_set_can_commit[i]:
    entry.can_commit = 1
entry.fault = wb_rob_update_fault[i]
entry.dest_misc_reg_val[] = wb_rob_update_misc_reg_val[i]
```

Branch direction/mispredict and result data are pass-through and not written into the entry. `status` is derived from `is_squashed`/`can_commit` and exported with `rob_head_inst`. If the target entry already has `is_squashed == 1`, the update is discarded. **U-168 counter rules:** updates apply lane by lane in index order, so two lanes naming the same entry in one cycle each take their decrement in turn — the counter falls by the number of completing lanes that target the entry that cycle. An update with `set_completed = 0` (WriteBack's not-yet-complete forward, for strictly-ordered loads and deferred SCs) is not a completion and never decrements the counter. Before the counter drains, a completing update changes nothing but the counter — the entry is neither executed nor committable on a partial count. A squashed entry's `uops_remaining` is don't-care: `is_squashed` dominates the derived `status`, and the retire path (§3.2) drains squashed entries on `is_squashed`/`reclaimed`, never on the counter.

Per ADR 0004, WB updates applied in `@update_ff` (cycle N) are visible to Commit reads in cycle N+1 — i.e. WB→commit eligibility latency is 1 cycle (Pure Pending-Process Pattern). See Section 4.1.

**U-168 completion-counter scenarios (test obligations, in the §3.5.1 scenario-table form):**

| # | Scenario | Stimulus | Expected |
|---|----------|----------|----------|
| C1 | Multi-uop, out-of-order arrivals | Entry loaded `uops_remaining = 3`; one `set_completed` update per cycle, in any uop order | Counter 3→2→1→0; `is_executed`/`can_commit` stay 0 until the third arrival, then set together |
| C2 | Two uops complete in one cycle | Two lanes in one cycle both carry `set_completed` for an entry loaded 2 | Both decrements apply in the one pass; the counter reaches 0 and the entry is executed/committable from the next cycle |
| C3 | Single-uop instruction | Entry loaded 1; one `set_completed` update | Counter 1→0; `is_executed`/`can_commit` set — identical to the pre-U-168 single-bit behaviour |
| C4 | Fault mid-instruction | Entry loaded 3, counter at 2; an update latches a fault | Counter forced to 0 at the fault latch; `is_executed`/`can_commit` set; the remaining uop is never awaited |
| C5 | Not-yet-complete forward | Update with `set_completed = 0` (strictly-ordered load / deferred SC) | Counter unchanged; neither bit sets |
| C6 | Saturating floor | A `set_completed` update reaches an entry whose counter is already 0 (e.g. a post-fault straggler) | Counter stays 0; no wrap, no other state change |

### 3.4 Clear CanCommit (Non-Speculative Scheduling)

When Commit schedules a non-speculative instruction at the head for execution:

```
entry = rob_entry[head_ptr[tid]]   // clear always targets the head
entry.can_commit = 0
```

The subsequent WB update re-asserts `can_commit` when execution completes — under U-168 (§3.3), at the update that drains the entry's `uops_remaining` counter to 0; the partial decrements before that do not re-assert it.

### 3.5 Squash

**Initiation:**

```
if count[tid] == 0:
    rob_squash_done[tid] = 1          // empty-ROB fast path
else:
    rob_status[tid]      = ROBSquashing
    done_squashing[tid]  = 0
    squashed_seqnum[tid] = rob_squash_seqnum                  // diagnostic
    squashed_pos[tid]    = alloc_no_of(rob_squash_rob_idx)
                           - rob_squash_boundary_prev         // P7 functional bound
                           // empty-ROB fallback: last_retired_alloc_no
    squash_it[tid]       = (tail_ptr[tid] - 1) mod ROBSize
```

**Per-cycle invalidation walk (P7 position-domain stop):**

```
num_insts_to_squash = SquashWidth
if bc_thread_exiting[tid]:                      // thread-exiting override
    num_insts_to_squash = count[tid]             // squash all remaining in one cycle
for i in 0 .. num_insts_to_squash-1:
    entry = rob_entry[squash_it[tid]]
    if alloc_no_of(entry) <= squashed_pos[tid]:   // at-or-older than boundary
        done_squashing[tid] = 1
        break
    entry.is_squashed = 1
    entry.can_commit  = 1                         // drain-able (ADR 0034 §2)
    if shared_fault_slot[tid].rob_idx == entry.rob_idx:
        release_fault_slot(tid)                   // ADR 0040 §4 M2
    if squash_it[tid] == head_ptr[tid]:
        done_squashing[tid] = 1
        break
    squash_it[tid] = (squash_it[tid] - 1) mod ROBSize
```

**Completion:**

```
if done_squashing[tid]:
    rob_status[tid]      = Running
    rob_squash_done[tid] = 1
```

**`rob_squash_done` pulse.** `rob_squash_done[tid]` is a one-cycle registered pulse asserted on the `ROBSquashing → Running` transition cycle.

Squashed entries remain in the ROB and drain through normal retirement (Section 3.2). The invalidation walk only modifies `is_squashed` and `can_commit` (`status` is derived from these); register-mapping fields are preserved for the concurrent recovery walk (Section 3.6). `head_ptr[tid]`, `tail_ptr[tid]`, and `count[tid]` are not changed during squash.

**Thread-exiting override.** When `bc_thread_exiting[tid]` is asserted (Commit-driven input, Section 1.6), the per-cycle walk count is overridden to `count[tid]` — all remaining live entries are squashed in a single cycle, bypassing `SquashWidth` (matches `rob.cc:325-328`: `if (cpu->isThreadExiting(tid)) numInstsToSquash = numEntries;`). The override applies only to the squash invalidation walk, not to the recovery walk (Rename still consumes at `SquashWidth`).

### 3.5.1 `youngest_seqnum` Update on Squash (ADR 0001)

When `rob_squash_req` is asserted, the ROB overrides the insert-time update of `youngest_seqnum[tid]` with the value Commit drives on `rob_squash_seqnum`. The dual-writer arbitration rule is: **Commit's squash-time update takes priority over the ROB's insert-time update in the same cycle.** Since `rob_squash_req` stalls Rename (via `bc_rob_squashing`), no insert occurs during active squash processing, so the dual-writer conflict window is the single cycle when squash is initiated while an insert is also in flight; in that cycle the squash update wins because the inserted instruction will be squashed anyway.

**Update scenarios:**

| # | Scenario | Trigger | Value written | Priority |
|---|----------|---------|---------------|----------|
| 1 | ROB insert | `rob_insert_req_valid` | `rob_insert_inst[i].seqnum` | Lowest |
| 2 | IEW squash | `rob_squash_req` (IEW-initiated) | `rob_squash_seqnum` (squash-causing inst's seqnum) | Highest |
| 3 | `squashAll` | `rob_squash_req` (thread exit/reset) | `lastCommitedSeqNum[tid]` (driven by Commit on `rob_squash_seqnum`) | Highest |

Scenarios 2 and 3 both arrive via `rob_squash_req`; Commit drives the appropriate seqnum on `rob_squash_seqnum` for each case. The invariant `squashedSeqNum <= youngestSeqNum` (gem5 `commit.cc:788`) must hold after every update. (ADR 0001 — ROB owns `youngest_seqnum`.)

> **`youngest_seqnum` is diagnostic/checker-only (plan-set 2026-09-26, ADR 0042).** The gem5 invariant above is preserved as a **checker**, not as the functional age guard: the IEW-squash age decision is now the SRE cancel test (Commit §3.7), and Commit reads `rob_youngest_seqnum` only to raise if the retired seqnum verdict disagrees with the SRE verdict. The ROB still maintains `youngest_seqnum` on insert and squash so the checker and the seqnum trace payload remain valid; nothing in the squash path gates on it.

### 3.6 Squash Recovery Walk — 3-Phase Forward Replay (ADR 0005)

Per ADR 0005, forward replay is the ONLY recovery path (no backward-undo fallback), and checkpoints are MANDATORY for ALL ROB sizes. The recovery consists of two simultaneous walks over disjoint entry regions: Phase 2 (forward replay) re-applies surviving renames to RenameMap; Phase 3 (free collection) pushes squashed physical registers to FIP and marks entries invalid. Phase 3 also frees, for every squashed entry whose `fs_idx` is valid, the MergeBuffer fault record that index names, on the `fault_state_free` edge (Parent W46; LSQv2 MergeBuffer §2): the walk is the record's squash-side free, disjoint from the retire batch's (Commit §3.4 step 12), so each record frees exactly once (U-049, RULED 2026-11-23). A trap's boundary instruction is NOT freed here: it is not a squashed entry — Commit retires it before the walk runs and §3.6.2's membership is strictly younger over live entries — so its record is freed by the fault-retire arm's own fire (Commit §3.6, REQUIRED FOR LSQ V2), and an interrupted head's by the interrupt take's fire (Commit §3.11); the four fires are disjoint per ROB entry (Neon F8 fix, 2026-11-25). Both proceed while the squash invalidation walk (Section 3.5, "Phase 1") runs concurrently; the regions are disjoint so no port conflict arises at CL (Pure Pending-Process Pattern).

`slot_of(seqnum)` uses the same seqnum-to-slot lookup as WB updates.

#### 3.6.1 Phase 2 — Forward Replay (oldest→youngest, surviving entries)

- **Functional range (P7):** allocation positions `alloc_no ≤ SQ_pos`, where `SQ_pos = alloc_no_of(rob_squash_walk_start_rob_idx) − rob_squash_walk_boundary_prev` (empty-ROB fallback: `last_retired_alloc_no`). The seqnum form `ckpt_seqNum < seqNum <= SQ` is the **diagnostic image** only.
- **Start (canonical, B2 fix — ADR 0010):** `replay_walk_ptr[tid] = head_ptr[tid]` — replay begins at the **oldest live entry** and runs to the position stop `alloc_no > SQ_pos`. Do **not** bound the start by `ckpt_alloc_no`/`ckpt_slot_index` (save/restore diagnostic mirrors only): on a mispredict the ckpt-restore and the walk issue in the same cycle, and a tail-side save position > `SQ_pos` would yield **zero** Phase-2 beats (defect B2 → `PHYS_REG_INVARIANT DOUBLE-ALLOC`). A non-empty ROB must always have a start (assert).
- **Direction:** oldest→youngest (REQUIRED — the youngest surviving rename of any arch reg must win).
- **Skip:** entries already `is_squashed` (killed by a previous superseding squash) are skipped — their mappings were already reverted and their dests already freed; re-processing would double-free.
- **Per-cycle streaming:** for each entry, stream `(arch_reg, newPhysReg, seqNum, num_dests, allocated_new)` to Rename, tagged `rob_squash_walk_phase = 0` (Rename consumes the phase bit instead of classifying by range). Rename applies `setEntry(arch, newPhysReg)` for each destination where `allocated_new == 1`.
- **Completion:** `rob_replay_walk_done` when `alloc_no > SQ_pos` is reached (or the saved tail / current tail is reached).
- **Back-pressure:** Phase 2 is NOT FIP-limited (it streams to Rename, not FIP). Rename is stalled during recovery and must accept every beat.

```
replay_walk_in_progress[tid] = 1
replay_walk_ptr[tid]         = head_ptr[tid]        // B2 fix: oldest live entry
for i in 0 .. SquashWidth-1:
    if replay_ptr == walk_tail:                     // all entries at squash time done
        rob_replay_walk_done = 1; replay_walk_in_progress[tid] = 0; break
    entry = rob_entry[replay_walk_ptr[tid]]
    if alloc_no_of(entry) > SQ_pos:                 // past the surviving range
        rob_replay_walk_done          = 1
        replay_walk_in_progress[tid]  = 0
        break
    if entry.is_squashed:                           // already reverted by an older squash
        replay_walk_ptr[tid] = (replay_walk_ptr[tid] + 1) mod ROBSize
        continue
    rob_squash_walk_valid[i]         = 1
    rob_squash_walk_phase[i]         = 0
    rob_squash_walk_seqnum[i]        = entry.seqnum
    rob_squash_walk_num_dests[i]     = entry.num_dests
    rob_squash_walk_arch_reg[i]      = entry.flat_dest_reg
    rob_squash_walk_allocated_new[i] = entry.allocated_new
    rob_squash_walk_new_phys_reg[i]  = entry.phys_dest_reg
    replay_walk_ptr[tid] = (replay_walk_ptr[tid] + 1) mod ROBSize
```

#### 3.6.2 Phase 3 — Free Collection + Invalidation (any direction, squashed entries)

- **Range:** entries member of the **SRE union** (ADR 0046 §1; ADR 0034's Squash
  Range Entry pool) — i.e.
  `∃ sid : SRE[sid].state == SQUASHING ∧ SRE[sid].boundary < seqnum ≤ SRE[sid].youngest`
  — **or**, for the current squash only, `seqnum > SQ` (**rule R5**, the same-cycle
  NEW-walk window; see §3.6.3). *History: this line read the unbounded `seqNum > SQ`;
  revision 6i (plan-set 2026-08-27, USER-AUTHORIZED) moved membership to a range-list
  model but the amendment was never applied here; ADR 0045 closed that with a bounded
  ledger; **ADR 0046 deleted the ledger** and made the SRE pool the range source — the
  definition above.* **P7 (ADR 0010) re-keys this range to allocation positions:**
  `boundary_pos < alloc_no ≤ youngest_pos`, and R5 becomes `alloc_no > SQ_pos` where
  `SQ_pos` is the boundary's position (derived from the `(slot, prev)` pair, or the
  last-retired fallback for an empty ROB).
- **Free-on-complete is load-bearing (P7/ADR 0010, ruling D5).** The Phase-3 gate
  frees only `in_range ∧ can_commit ∧ ¬reclaimed` entries, a persistent free-walk
  repeats until every in-range zombie has drained, and allocation is count-based, so a
  ROB slot becomes allocatable only after its entry reached `can_commit` (FU copy
  consumed, IQ entry released at issue). This is what makes bare position range checks
  on FU/WB/IQ/LSQ in-flight copies sound **without** `sre_id` epoch binding on issue
  bundles. Any change to the free-on-complete discipline must re-run the stream gate.
  **Rescan shape pinned (P5 amendment 2026-11-19):** "repeats until every in-range
  zombie has drained" is implemented as a **full-window rescan** per call — beat
  selection is folded into the full-window `free_done` scan (emit for
  `in-range ∧ can_commit ∧ ¬reclaimed`, youngest→oldest per the §3.6.2 default
  direction); the single-pass `free_ptr` is deleted. A single-pass sweep that advances
  past not-yet-reclaimable entries is NOT conformant (it stalls drain until an
  accidental ring wrap or the next squash restarts it — the P5 secondary defect).
  **Boundary-key law shared (P6 amendment 2026-11-20):** the walk's wrap-proof
  boundary rank `pos(instr_rob_idx) − boundary_prev` is the CANONICAL boundary-key
  law — RenameMap's checkpoint-restore CAM boundary rank must be identical
  ("CAM boundary rank ≡ walk boundary rank", RenameMap §4.6); the two must never
  diverge again (the P6 DOUBLE-ALLOC was a raw non-wrapped key + clamp aliasing a
  slot-0-wrap boundary to the killed trigger's own checkpoint).
- **Membership predicate (implemented as `ROBCL._in_sre_union(tid, alloc_no)`):** a
  pure, constant-bound scan over `range(cfg_num_sres)` reading only
  `SRE[sid] = {state, youngest_pos, boundary_pos}` (P7/ADR 0010 — the seqnum
  `oldest`/`youngest`/`boundary` fields are re-keyed to allocation positions; the
  dead `oldest` field is deleted). `boundary_pos < alloc_no` is the
  wrong-path test (ADR 0034 §5: entries younger than the boundary issue as NOPs);
  `alloc_no ≤ youngest_pos` keeps the scan a **union over epochs**. Callers pass
  the alloc position of a **live** entry, `ROBCL._alloc_no_of(tid, rob_idx) =
  alloc_count[tid] − age(slot)`, `age(slot) = (tail_ptr − slot) mod max_entries`.
  An IDLE slot is `state == 0` and so never matches, and **a SQUASHING SRE always
  carries a real `boundary_pos`** (the squash boundary's position) and a real
  frozen `youngest_pos` — unlike the deleted ledger there is **no empty-slot
  sentinel** to reason about. Positions are the HW `(gen, idx)` pair modulo
  `4·max_e`, ordered wrap-aware inside `2·max_e` (ADR 0010; F2 half-range assert).
- **R5 is the ONLY same-cycle coverage.** The SRE transition to `SQUASHING` is
  **committed in `up_rob_ff`, one cycle after** O3Control fires the NEW walk request
  (the squash is *requested* on cycle N via `rob_squash` — a callee that may only
  buffer — and *committed* on cycle N+1, because the SRE list is `_state_*`,
  mutable only in `@update_ff`). So on the NEW-walk cycle the SRE union covers
  **none** of the current squash's entries, and rule R5 (`rob_squash_walk_req and
  seqnum > SQ`) is what carries them. It is applied at all four of its sites
  verbatim (the Phase-3 beat selection and both `free_done` scans); it is **not**
  folded into the membership predicate. **A pure SRE-union predicate without R5
  would report `free_done=True` before any reclaim is applied** — stranding
  un-reclaimed destinations and terminating the walk early. The per-entry
  `reclaimed` bit and the retire gate do **not** cover this: they gate retirement,
  not the walk's completion test. **P7 (ADR 0010):** R5 is expressed on positions
  (`rob_squash_walk_req and _alloc_no_of(tid, entry.rob_idx) > SQ_pos`) at the same
  four sites; `SQ_pos` is carried through the walk's pending tuple (index 8) and the
  continue path's `_state_walk_sq_pos`.
- **Start:** `free_walk_ptr[tid] = (tail_ptr[tid] - 1) mod ROBSize` (youngest squashed entry).
- **Direction:** ANY (FIP is a set; marking is order-independent). Default youngest→oldest.
- **Per-cycle streaming:** for each entry, push `newPhysReg` to FIP for each destination where `allocated_new == 1`; mark `is_squashed = 1`.
- **Completion:** `rob_free_walk_done` when no in-range entry remains not-yet-`reclaimed` (`free_done`).
- **Back-pressure:** `cmt_fip_full` stalls the walk (ADR 0002).

### 3.6.3 Phase-3 membership rules — **SUPERSEDED** (ADR 0046; was: the Squash-Range Ledger)

> **Status:** the bounded squash-range ledger described here was **deleted by
> ADR 0046** (2026-09-17), which supersedes ADR 0045 in full. The Phase-3 range is
> now the **SRE union** (§3.6.2) plus the retained **R5** same-cycle window. This
> section is kept as the historical record of the ledger's rules, with each rule's
> disposition below. **Do not implement any rule marked DELETED.**

**What replaced the ledger.** `_in_squash_range` (the ledger's membership scan over
`squash_ranges[max]`) is replaced by `ROBCL._in_sre_union(tid, seqnum)` — the same
pure, constant-bound, `range(cfg_num_sres)`-scoped read contract, now over
`_state_sre_list[tid]` (`state == SQUASHING ∧ boundary < sn ≤ youngest`). The
"boundary of responsibility" between the two structures (ADR 0045 §3) is **gone by
construction**: the SRE pool *is* the range source, so there is no second structure to
keep aligned. The measured licence is in ADR 0046 §1: per-cycle covered-set symmetric
difference over the full ROB-entry lifetime was **zero** (`diff_n = 0`, `led_only = 0`,
`sre_only = 0`) because `ledger.tail == SRE.youngest` per epoch, and the ledger's
release (`tail ≤ committed`, R4) and the SRE's drain (`committed ≥ youngest`, §3.5
step 7.5) read the **same post-advance `committed_seqnum` in the same `up_rob_ff`
pass** — so they coincide **same-cycle** (`gap_n = 0`), refuting ADR 0045 §3's premise
that the SRE drains ~1 cycle earlier.

**Rule disposition (R1–R7):**

| Rule | Disposition under ADR 0046 |
|---|---|
| **R1** ABSORB-SUBSUME insert (tail-absorbability scan, collapse with `min` bound / `max` tail) | **DELETED** with the ledger. *What it did:* build one `(bound, tail]` window per wrong-path epoch, collapsing several into one. *Why safe to delete:* the SRE transition (ADR 0034 §3) *is* the collapse — several epochs are already distinct SREs and the Phase-3 predicate is a **union** over them, so no collapsing step is required to answer "does this entry owe a reclaim". The defect R1 was written to repair (6i's bounds-only scan appending nested ranges) cannot recur: the SRE transition has no ordering scan over accumulating windows. |
| **R2** Empty anchor (`b == t` recorded as `(b, b)`) | **DELETED.** A no-op for membership under R1's strict `> bound`; it existed only to give a later SUBSUMES/NEW-ABOVE a stable anchor. With no insert structure there is no anchor to keep. |
| **R3** Squash is NEVER rejected (pool full ⇒ merge into topmost) | **DELETED, and no longer meaningful.** It was a constraint on the ledger's insert path. The SRE transition always lands (boundary lowered by `min`, ADR 0034 §3) and is never gated — the squash path remains ungated, exactly as R3 required. |
| **R4** Release at retire (`tail ≤ _state_committed_seqnum`, at the retire site right after the `committed_seqnum` update, skipping same-cycle ranges) | **DELETED.** *Its job is now done by the SRE drain* (§3.5 step 7.5, `committed_seqnum ≥ youngest` → IDLE), which reads the **same post-advance `committed_seqnum` in the same `up_rob_ff` pass**. ADR 0046 §1 measured the two as same-cycle (`gap_n = 0`), so deleting R4 removes no coverage. **Load-bearing:** the walk's membership now depends on `state == SQUASHING`, so the drain rule is load-bearing for walk **liveness** in a way it was not when the ledger outlived the SREs — any future change to the drain rule must re-run the ADR-0046 covered-set gate. |
| **R5** Same-cycle NEW-walk window (`rob_squash_walk_req and seqnum > SQ`) | **RETAINED VERBATIM and PROMOTED.** Not a footnote to a ledger rule any more: it is the walk's **only** same-cycle coverage, because the SRE transition commits one cycle after the walk request. **P7 (ADR 0010) re-keys the comparison to positions** (`_alloc_no_of(tid, entry.rob_idx) > SQ_pos`) at all four sites — R5's *role* is unchanged; only its key is. See §3.6.2 for the full statement. |
| **R6** Dispatch stall on pool exhaustion (`rob_insert` `ack=False` while `occupancy == cfg_squash_ranges_max`) | **DELETED, NOT re-implemented.** Per ADR 0046 §3 it was a **second `ack=False` condition on a channel ADR-0034 already owns** — the SRE-exhaustion gate at the same site (`sre_id < 0` after the IDLE scan ⇒ `ack=False`), which is the sole owner of the insert-side stall now. The subsumption was verified per-cycle on the corpus (`led_block_not_sre = 0` on all 18 runs; occupancy ordering `#SQUASHING SREs ≥ #live ledger ranges` on every cycle, `cfg_num_sres = 4 < 8`). **Stated accurately — this is a dormancy-for-dormancy swap, not a demonstrated dominance:** both gates were **dormant** on the measured corpus (`led_gate_reach = 0`, `sre_gate_reach = 0`, `led_blocks = 0`, `sre_blocks = 0`), so the subsumption is *provably-by-construction on the measured corpus, not observed-exercised*. Residual couplings: (i) `cfg_num_sres < 8` is a **config invariant, not a proof** — raising `cfg_num_sres` above the deleted pool size invalidates the subsumption and requires re-deriving it (recorded as a documented note at the ROB construct in `rob_cl.py`, not an assert); (ii) the occupancy ordering is untested for **SMT > 1** (per-thread, so apples-to-apples, but only `MaxThreads=1` is covered). |
| **R7** Idempotency carried by the per-entry `reclaimed` bit | **RETAINED (unchanged, and still required).** ADR 0046 §4 keeps both the `reclaimed` bit and the retire gate: membership **re-fires** while an SRE stays SQUASHING, so free-once must still be carried by the bit, and the bit still closes the process-vs-retire window. It never depended on the ledger's shape. |

**Also deleted with the ledger (ADR 0046 §5):** the construct parameter
`cfg_squash_ranges_max`, the `_cfg_squash_range_invalid` empty-slot sentinel, the
`_make_range_bound` / `_make_range_tail` initializers, the three
`_state_squash_range_bound` / `_state_squash_range_tail` / `_state_squash_ranges_tail`
arrays (and their reset lines), the `_range_rel_b` / `_range_rel_t` R4 scratch, the
insert block with its `FV_RANGE_CHECK` I1–I4 assertions, the R4 release block, and the
R6 gate. Note this also removes ADR-0045 §4's **repurposing** of the formerly-dead
`_state_squash_ranges_tail` as the pool occupancy counter — the SRE pool's occupancy,
if ever needed, is derivable from `_state_sre_list` itself.

**Not in scope here:** ADR-0034's `oldest` field (written, never read), left open by
ADR-0045 §4 and unclaimed by ADR-0046, was **deleted by P7 (ADR 0010)** along with the
SRE seqnum fields; the SRE dict is now `{state, youngest_pos, boundary_pos}`.

```
// The operative Phase-3 algorithm (revisions 6i/6j; the pre-6i seqnum-stop
// pseudocode is RETIRED — it spuriously reports done on ring wrap and strands
// squashed dests).
free_walk_in_progress[tid] = 1
free_walk_ptr[tid]         = (tail_ptr[tid] - 1) mod ROBSize   // youngest squashed
fip_stall                  = cmt_fip_full                       // ADR 0002: Phase-3 only
if not fip_stall:
    for i in 0 .. SquashWidth-1:
        entry = rob_entry[free_walk_ptr[tid]]
        in_range = (rob_squash_walk_req and alloc_no_of(entry) > SQ_pos)   // R5
                   or in_sre_union(tid, alloc_no_of(entry))                // §3.6.2
        if in_range and entry.can_commit and not entry.reclaimed:          // free-on-complete
            rob_squash_walk_valid[i]         = 1
            rob_squash_walk_phase[i]         = 1
            rob_squash_walk_seqnum[i]        = entry.seqnum
            rob_squash_walk_num_dests[i]     = entry.num_dests
            rob_squash_walk_arch_reg[i]      = entry.flat_dest_reg
            rob_squash_walk_allocated_new[i] = entry.allocated_new
            rob_squash_walk_new_phys_reg[i]  = entry.phys_dest_reg
            entry.reclaimed = 1                       // free-once (R7)
        if free_walk_ptr[tid] == head_ptr[tid]:
            break
        free_walk_ptr[tid] = (free_walk_ptr[tid] - 1) mod ROBSize
// Completion test (6j): True iff NO in-range ∧ ¬reclaimed entry remains
// anywhere in the ROB — a full live-window scan; the retire gate
// (§3.2 squashed_only ∧ reclaimed) makes the scan retirement-proof.
rob_free_walk_done = not any(in_sre_union(tid, alloc_no_of(e)) and not e.reclaimed
                             for e in live_window(tid))
if rob_free_walk_done:
    free_walk_in_progress[tid] = 0
```

**Simultaneous walks.** Phase 2 and Phase 3 proceed SIMULTANEOUSLY at CL (disjoint entry regions; Pure Pending-Process Pattern — no port constraint at CL). RTL derivation may choose sequential if port budget requires.

**Empty-ROB fast path (M3).** When `count[tid] == 0` and `rob_squash_walk_req` is asserted, combinatorially assert `rob_replay_walk_done = 1` and `rob_free_walk_done = 1`.

**Abort generation.** Assert `rob_squash_walk_abort` when `rob_squash_req && (replay_walk_in_progress[tid] || free_walk_in_progress[tid])`. In the abort cycle: both walk-done signals → 0; `rob_squash_walk_valid[]` → 0; both walk pointers re-initialized from the NEW squash (Phase 2 → `head_ptr`, Phase 3 → new `tail_ptr − 1`; bounds = the new `SQ_pos`/walk tail — never `ckpt_*`, B2).

The new walk begins in the cycle following the abort. Rename must discard any partially-processed walk data upon observing `rob_squash_walk_abort`.

**Position monotonicity precondition (P7).** Both walks' termination tests rely on allocation positions being strictly monotonic within each thread's live ROB range (`alloc_no_of` is a FIFO rank). This holds because allocation is count-based and program-ordered per thread. After a squash, the surviving range `[head_ptr .. tail_ptr-1]` remains monotonic because the squash removes a suffix and preserves the prefix. The seqnum form of the precondition is the diagnostic image only.

### 3.7 Find by Slot Identity (P1)

```
for slot in head_ptr[tid] .. tail_ptr[tid]-1 (modular):
    if rob_entry[slot].rob_idx == rob_find_rob_idx:
        rob_find_inst = rob_entry[slot]
        return
rob_find_inst = invalid
```

The P1 identity match is on `rob_idx` (`rob_find_seqnum` is a diagnostic payload). Because `rob_idx` IS the slot's logical pointer, the indexed variant (`rob_peek`, §1.6) addresses the slot directly and checks the identity + live-window + ¬squashed conditions — that is the branch-rate form; the window scan above is the corrective-lookup form. Both are combinational (0-cycle).

### 3.8 Free-Entry Query

`rob_free_entries[MaxThreads]` is computed per-thread combinationally per the policy table in Section 2.3. The scalar `rob_free_entries` returned to Rename is `rob_free_entries[rob_insert_thread]`. `rob_is_full[MaxThreads]` is true per the `Full` conditions in Section 2.1; the returned bit is `rob_is_full[rob_insert_thread]`. `rob_is_empty[MaxThreads]` is true when `count[tid] == 0`; the returned bit is `rob_is_empty[rob_insert_thread]`.

---

## 4. Timing

### 4.1 Per-Cycle Operations

| Operation | Latency | Notes |
|-----------|---------|-------|
| Insert request → ack | 0 cycles (combinational) | State update registered at the next edge (Pure Pending-Process Pattern) |
| Free-entry query | 0 cycles (combinational) | Based on current `count`/`maxEntries` |
| Head read | 0 cycles (combinational) | `rob_head_inst` valid same cycle as `rob_read_head_req` |
| Retire | 0 cycles (combinational ack) | Pointer/count updates registered |
| WB update → commit eligibility | 1 cycle (Pure Pending-Process Pattern) | Per ADR 0004: WB updates applied in `@update_ff` are visible to Commit reads in the next cycle. Conscious simplification from the gem5 block spec's two-phase SRAM (0-cycle) design; see CONTEXT.md "State Update Patterns" |
| Squash invalidation | `ceil(num_squashed / SquashWidth)` cycles | Rename and Fetch are stalled while `rob_status == ROBSquashing`. Override: `count[tid]` cycles when `bc_thread_exiting[tid]` (Section 3.5) |
| Recovery walk | `ceil(num_squashed / SquashWidth)` + stall cycles when `cmt_fip_full` asserted | Streaming response, done asserted with last beat (ADR 0002: back-pressure when FIP FIFO full) |
| Find / peek by `rob_idx` | 0 cycles (direct index) | P1 identity; `rob_peek` addresses the slot directly |

### 4.2 SRAM Port Schedule

Per ADR 0004, the WB→commit latency is 1 cycle (the half-cycle write/read split is across the cycle boundary, not same-cycle). The schedule below is the recommended RTL port assignment; the CL model uses the Pure Pending-Process Pattern (single `@update_ff` applies all writes; reads see them next cycle).

**RTL reference; CL Pure Pending-Process Pattern.** The CL model uses the Pure Pending-Process Pattern (single `@update_ff`). Simultaneous walks (Phase 2 + Phase 3) at CL; RTL may choose sequential if port budget requires.

**Minimum SRAM ports: 2R/3W** (or 2R/2W with half-cycle time-multiplexing).

| Port | Consumer | Direction | Bandwidth |
|------|----------|-----------|-----------|
| Read port 1 | Commit head read | Read | 1 entry/cycle (head pointer) |
| Read port 2 | Phase 2 (forward replay) + Phase 3 (free collection) recovery walks | Read | Up to `SquashWidth` entries/cycle. May be shared between Phase 2 and Phase 3 (sequential) or split into two read ports (simultaneous); default: simultaneous at CL |
| Write port 1 | Rename insert | Write | Up to `InsertWidth` entries/cycle |
| Write port 2 | WB update + Commit clear canCommit | Write | Up to `MaxWidth + 1` entries/cycle (time-multiplexed: WB first half-cycle, clear canCommit second half-cycle if needed) |
| Write port 3 | Squash invalidation | Write | Up to `SquashWidth` entries/cycle |

A minimum 2R/3W configuration supports all agents without time-multiplexing. With the half-cycle schedule, 2R/2W is sufficient by sharing write port 2 between WB update and squash invalidation across half-cycle phases. The three-stream worst case (insert + WB + squash) is conservative because Rename is stalled during active squash (`bc_rob_squashing`), so `InsertWidth = 0` after the squash-initiation cycle.

**Write priority on conflicting entries (CL `@update_ff` order):** walk-state commit → reclaim stamps → checkpoint metadata → squash initiation → squash invalidation > WB update > insert > retire > clear canCommit. The ordering guarantees: a WB update targeting a just-squashed entry is discarded (§3.3); a same-cycle squash beats the insert-time `youngest_seqnum` update (§3.5.1). `clear canCommit` runs last because it always targets the head while insert targets the tail (they cannot conflict on one slot in a live ring).

---

## 5. Major Data Flows

### 5.1 Normal Operation

```
Rename → rob_insert_* → ROB (tail allocation)
                           ↓
                    WB → wb_rob_update_* (mark complete; 1-cycle latency per ADR 0004)
                           ↓
Commit ← rob_head_* ← ROB (head read)
                           ↓
Commit → rob_retire_* → ROB (head advance)
                           ↓
Commit updates RenameMap/FreeList from retired head fields
```

### 5.2 Squash Recovery

```
Commit → rob_squash_* → ROB (invalidate younger entries; update youngest_seqnum per §3.5.1)
                           ↓
Rename → rob_squash_walk_* → ROB (stream mapping fields; stall on cmt_fip_full per ADR 0002)
                           ↓
Rename applies setEntry(arch, newPhysReg) for surviving entries (Phase 2 forward replay)
Rename pushes new_phys_reg to freeingInProgress (Phase 3, where allocated_new == 1)
                           ↓
Commit drains squashed entries at ROB head
Commit moves freeingInProgress registers to FreeList when squash completes
```

**FIP lifecycle cross-reference.** The `rob_squash_walk_new_phys_reg` values are pushed by Rename into Commit's `freeingInProgress` FIFO via `cmt_fip_write_*` (Rename_Block_Spec §1.8). Commit drains the FIFO to the FreeList via `cmt_fl_free_req_*` using the three-phase protocol (Commit_Block_Spec §2.3; FreeList_Block_Spec §2.5). The ROB's responsibility ends at populating `rob_squash_walk_new_phys_reg`; it does not interact with the FIP FIFO directly.

### 5.3 Non-Speculative Instruction Scheduling

```
Commit reads head → non-speculative & not executed
Commit → rob_clear_can_commit_* → ROB clears can_commit
                           ↓
IEW executes instruction
WB → wb_rob_update_* → ROB sets executed/can_commit
                           ↓
Commit retries retirement
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 Per-Thread ROB FSM

| State | Encoding | Description |
|-------|----------|-------------|
| `Idle` | 0 | Thread inactive or empty; transitions to `Running` on first insert |
| `Running` | 1 | Normal operation |
| `ROBSquashing` | 2 | Squash invalidation walk in progress |

### 6.2 State Transition Table

| Current State | Condition | Next State | Action |
|---------------|-----------|------------|--------|
| `Idle` | Insert request for active thread | `Running` | Allocate entry |
| `Running` | Insert request | `Running` | Allocate entry |
| `Running` | Retire request | `Running` | Advance head |
| `Running` | WB update | `Running` | Mark entry complete (visible next cycle) |
| `Running` | `rob_squash_req` and `count[tid] > 0` | `ROBSquashing` | Start squash walk |
| `Running` | `rob_squash_req` and `count[tid] == 0` | `Running` | Assert `rob_squash_done[tid]` immediately |
| `ROBSquashing` | `done_squashing[tid]` | `Running` | Assert `rob_squash_done[tid]` |
| `ROBSquashing` | New `rob_squash_req` | `ROBSquashing` | Restart squash iterator and both walks (Section 3.6 abort). State re-initialized: `squash_it[tid]`, `replay_walk_ptr[tid]`, `free_walk_ptr[tid]`, `squashed_seqnum[tid]`, `ckpt_seqNum[tid]`, `replay_walk_in_progress[tid]`, `free_walk_in_progress[tid]` |
| `Running` | Thread deactivated or reset | `Idle` | Reset per-thread pointers and counts |
| `Idle` | Thread deactivated or reset | `Idle` | No action |

### 6.3 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `head_ptr[tid]` | 0 |
| `tail_ptr[tid]` | 0 |
| `count[tid]` | 0 |
| `maxEntries[tid]` | per `robPolicy` |
| `rob_status[tid]` | `Idle` |
| `done_squashing[tid]` | 1 |
| `squashed_seqnum[tid]` | 0 |
| `youngest_seqnum[tid]` | 0 (checker/diagnostic only — §3.5.1) |
| `alloc_count[tid]` | 0 (P7 position counter) |
| `last_retired_alloc_no[tid]` | −1 (P7: none retired yet) |
| `squashed_pos[tid]` / `walk_sq_pos[tid]` | 0 (P7; don't-care while `rob_status == Idle`) |
| `ckpt_gen[tid]` | 0 (P8 window generation) |
| `ckpt_alloc_no[tid]` | −1 (P7 diagnostic mirror: before-all) |
| `_state_sre_list[tid][sid]` | All SREs `IDLE` (`{state: IDLE, youngest_pos: 0, boundary_pos: 0}`); `_state_dispatching_sre_id[tid] = -1`. Reset because the SRE list is now read by **both** the IQ and Commit (`rob_sre_query`, §1.6). |
| `replay_walk_in_progress[tid]` | 0 |
| `free_walk_in_progress[tid]` | 0 |
| `replay_walk_ptr[tid]` | 0 (don't-care while `rob_status == Idle`) |
| `free_walk_ptr[tid]` | 0 (don't-care while `rob_status == Idle`) |
| `ckpt_seqNum[tid]` | 0 (sentinel; valid seqnums start at 1) |
| `ckpt_slot_index[tid]` | 0 (don't-care while no checkpoint saved) |
| `rob_squash_done[tid]` | 0 |
| `squash_it[tid]` | 0 (don't-care while `rob_status == Idle`; initialized for determinism) |

SRAM contents need not be zeroed; pointer/count bounds prevent reading stale data.

**Sentinel convention.** Valid sequence numbers start at 1; `squashed_seqnum[tid] = 0` is a "no squash pending" sentinel.

### 6.4 Thread Activation/Deactivation Reset

When the active thread set changes, the ROB recomputes `maxEntries[tid]` per Section 2.3 without invalidating existing entries — only the per-thread capacity caps change. If `count[tid]` exceeds the new `maxEntries[tid]`, no new inserts are permitted until `count[tid]` drops below the new cap. This matches `rob.cc:149-163` (`resetEntries()` recomputes `maxEntries[]` without modifying `instList[]`).

- **Dynamic**: `maxEntries[tid] = ROBSize` regardless of active thread count.
- **Partitioned**: `maxEntries[tid] = ROBSize / numActiveThreads`.
- **Threshold**: single active thread expands to `ROBSize`; multi-thread contracts to `smtROBThreshold`.

(CONTEXT.md item 1 — masked by `MaxThreads = 1`.)

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ROBSize` | 256 (range 128–512) | Total ROB entries |
| `MaxWidth` | 4–8 | Max instructions per pipeline stage per cycle |
| `InsertWidth` | min(MaxWidth, RenameWidth) | Max instructions inserted per cycle per thread |
| `commitWidth` | 4–8 | Max instructions retired per cycle per thread |
| `SquashWidth` | 4–8 | Entries invalidated or walked per cycle during squash |
| `MaxThreads` | 1–4 | Hardware threads |
| `MaxDestRegs` | 2–4 | Max destination registers per instruction |
| `MaxMiscRegs` | 0–4 | Max misc-register destinations per instruction |
| `robPolicy` | Partitioned | SMT sharing policy: `Dynamic`, `Partitioned`, `Threshold` |
| `smtROBThreshold` | — | Per-thread cap for `Threshold` policy |
| `partitionSize` | `ceil(ROBSize / MaxThreads)` | Fixed slice size per thread for `Partitioned` / `Threshold` addressing |
| `INSERT_FLAG_LATENCY` | 0 | Cycles from IEW producing insert flags to Rename using them. 0 for this combinational CL model |
| `WB_ROB_LOOKUP_LATENCY` | 0 | Cycles from WB update to ROB entry modification. 0 for this combinational CL model |
| `WALK_DEST_SERIALIZATION` | 1 | Destination registers streamed per recovery-walk beat; 1 keeps the Rename restore order unambiguous |
| `NumCheckpoints` | 4–8 | Number of rename-map checkpoints per thread (typical for branch-prediction-driven checkpointing). Affects RenameMap/FreeList storage; ROB stores only the active `ckpt_seqNum[tid]` |
| `SquashCheckpointInterval` | — (top-level spec) | Per ADR 0005, rename-map checkpointing is MANDATORY for ALL ROB sizes; the ROB walk recovery (§3.6.1) is bounded by this interval. The ROB stores `ckpt_seqNum[tid]` to bound the forward replay range; checkpoint snapshots live in RenameMap/FreeList. The interval-counter safety net guarantees CAM never misses (`SquashCheckpointInterval ≤ ROBSize`) |
| `SeqNumWidth` | 48–64 | Sequence number width |
| `ThreadIdWidth` | log2(MaxThreads) | Thread ID width |
| `RegIdWidth` | ISA-dependent | Architectural register ID width (class + index) |
| `PhysRegIdWidth` | ISA-dependent | Physical register ID width |
| `MiscRegIdxWidth` | ISA-dependent | Misc-register index width |
| `FaultWidth` | 8–16 | Fault encoding width |
| `DataWidth` | 64 | Register data width |
| `AddrWidth` | 64 | PC/address width |
