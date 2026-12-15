# Rename Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md), [ROB_Block_Spec.md](ROB_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`

---

## 1. Interfaces and Signals

Notation:

- `N_lookup = MaxWidth × MaxSrcRegs`
- `N_rename = MaxWidth × MaxDestRegs`
- `N_squash = RmapSquashWidth × MaxDestRegs` (RenameMap `set_req` width during squash recovery)
- `N_walk = SquashWidth × MaxDestRegs` (ROB squash-walk beat width; consumed by Rename)
- `InsertWidth = MaxWidth` (Rename inserts up to `MaxWidth` instructions into the ROB per cycle)

### 1.1 Decode → Rename: `decode_to_rename` (Registered, 1-cycle)

The Frontend→Control boundary. Decoded instructions arrive from the Decode stage with architectural register indices, opClass, and other DynInst metadata.

| Signal | Width | Description |
|--------|-------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `dr_insts[MaxWidth]` | DynInstWidth | Decoded instruction data |
| `dr_size` | log2(MaxWidth+1) | Number of valid instructions (optional; derivable from `dr_valid[]`) |

> **Single-tid-per-beat invariant:** All instructions in a `decode_to_rename` beat share the same tid. Decode selects one thread per cycle ([Decode §1.1/§3.1](Decode_Block_Spec.md)). The per-instruction `dr_inst_tid` field is redundant at the bundle level but kept for DynInst self-description and uniform `insts[tid]` distribution.

Key `dr_insts` fields consumed by Rename:

| Field | Description |
|-------|-------------|
| `dr_inst_seqnum` | Global sequence number |
| `dr_inst_tid` | Thread ID |
| `dr_inst_num_srcs` | Number of source registers |
| `dr_inst_num_dests` | Number of destination registers |
| `dr_inst_flat_src_reg[MaxSrcRegs]` | Flattened architectural source register IDs |
| `dr_inst_flat_dest_reg[MaxDestRegs]` | Flattened architectural destination register IDs |
| `dr_inst_op_class` | Operation class |
| `dr_inst_is_nop` | NOP (bypasses IQ) |
| `dr_inst_is_load` | Load instruction |
| `dr_inst_is_store` / `is_atomic` | Store / atomic instruction |
| `dr_inst_serialize_before` / `serialize_after` | Serialization flags |
| `dr_inst_is_non_speculative` / `is_barrier` / `is_store_conditional` | Commit-ready hints for ROB insert |

### 1.2 Rename → IEW: `rename_to_iew` (CalleeIfcCL method; consumed same cycle in the CL baseline)

Renamed instructions forwarded to the execution subsystem (IEW/Dispatch). One thread's bundle per
cycle (`RenameToIEWReq`: `ri_valid[MaxWidth]`, `ri_insts[MaxWidth]`, `ri_size`). Flow control is
**rdy() backpressure** (Dispatch's per-thread FIFO; Round-9 grilling 2026-07-09): Rename checks
`rename_to_iew.rdy()` before committing a batch (M0 pre-check) and blocks on false. The CL consumes
the bundle in the same cycle; an RTL may insert a `renameToIEWDelay` register without changing these
contracts. (Revision 2026-10-30: the former "Registered, 1-cycle" pipeline-register statement is
superseded by this method-call contract — see Dispatch_Block_Spec §2.1/§2.2.)

| Signal | Width | Description |
|--------|-------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Per-instruction valid |
| `ri_insts[MaxWidth]` | DynInstWidth | Renamed instruction data |

Fields added or updated by Rename:

| Field | Width | Description |
|-------|-------|-------------|
| `ri_inst_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth × MaxSrcRegs | Physical source register IDs |
| `ri_inst_src_ready[MaxSrcRegs]` | MaxSrcRegs | Per-source ready flag from Scoreboard |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth × MaxDestRegs | New physical destination register IDs |
| `ri_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth × MaxDestRegs | Flattened architectural dest register IDs |
| `ri_inst_rob_idx` | ROBIdxWidth | **ROB slot index returned by `rob_insert`** (P1 identity key, plan-set 2026-09-05) — stamped on the inst and carried to Dispatch/IQ/LSQ payloads for completion/recovery matching |
| `ri_inst_alloc_no` | AllocPosWidth | **Allocation position returned by `rob_insert`** (P7 range key, ADR 0010/0042) — used for squash-range membership and the Dispatch FIFO drain |
| `ri_inst_sre_id` | 2 | **SRE id returned by `rob_insert`** (ADR 0034 §4) — the instruction's speculation epoch; threaded to the IQ entry |
| `ri_inst_static_opcode` | 32 | Machine instruction word (CL re-decode artifact; RTL: micro-op bits ride the bundle) |

> **`prev_phys_reg` removed from `rename_to_iew` (ADR 0005 + review 2026-07-05):** `prev_phys_reg` is no longer forwarded to IEW. ADR 0005 removed it from the ROB entry (replaced by `allocated_new` flag); Commit derives `prevPhysReg` from `arch_map[arch]` via write-with-acknowledgment (M6 Option B). Rename still computes `(newPhys, prevPhys)` internally to derive `allocated_new = (newPhys != prevPhys)`, but discards `prevPhys` after the comparison.

### 1.3 Rename ↔ RenameMap (Combinational)

See [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md) for full signal definitions.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rmap_lookup_req_valid[N_lookup]` | N_lookup | Rename → RenameMap | Per-source lookup request |
| `rmap_lookup_arch_reg[N_lookup]` | RegIdWidth × N_lookup | Rename → RenameMap | Architectural source register |
| `rmap_lookup_phys_reg[N_lookup]` | PhysRegIdWidth × N_lookup | RenameMap → Rename | Current physical mapping |
| `rmap_rename_req_valid[N_rename]` | N_rename | Rename → RenameMap | Per-destination rename request |
| `rmap_rename_arch_reg[N_rename]` | RegIdWidth × N_rename | Rename → RenameMap | Architectural dest register |
| `rmap_rename_new_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | RenameMap → Rename | Newly allocated physical register |
| `rmap_rename_prev_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | RenameMap → Rename | Previous physical mapping |
| `rmap_can_rename_result` | 1 | RenameMap → Rename | True if sufficient free registers exist for the first instruction (pre-check; the per-instruction `canRename(inst)` call inside the loop (§3.2) re-evaluates per-class availability after same-cycle allocations, using the same RenameMap bypass write buffer that handles intra-bundle source-lookup visibility — see intra-bundle note below and RenameMap spec §3.3) |
| `rmap_bypass_stall` | 1 | RenameMap → Rename | Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle |
| `rmap_free_entries[NumRegClasses_renameable]` (optional) | log2(NumPhysRegs+1) × NumRegClasses_renameable | RenameMap → Rename | Per-class free physical register count (pass-through from FreeList). Optional; enables a stronger `canRenameBundle()` pre-scan. Not used by the default `canRenamePreCheck()` path |
| `rmap_set_req_valid[N_squash]` | N_squash | Rename → RenameMap | Restore mapping during squash walk |
| `rmap_set_arch_reg[N_squash]` | RegIdWidth × N_squash | Rename → RenameMap | Architectural register to restore |
| `rmap_set_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Rename → RenameMap | Previous physical register to restore |
| `rmap_set_thread` | ThreadIdWidth | Rename → RenameMap | Thread for squash `setEntry` (selects which per-thread speculative map to update) |
| `rmap_ckpt_save_valid` | 1 | Rename → RenameMap | Checkpoint save request (**MANDATORY** per ADR 0005 — "optional" labels removed) |
| `rmap_ckpt_id` | ceil(log2(NumCheckpoints)) | Rename → RenameMap | Circular save-slot pointer (slot to save into) |
| `rmap_ckpt_tid` | ThreadIdWidth | Rename → RenameMap | Thread to save/restore |
| `rmap_ckpt_save_done` | 1 | RenameMap → Rename | Checkpoint save completed (1-cycle pulse) |
| `rmap_ckpt_save_done_id` | ceil(log2(NumCheckpoints)) | RenameMap → Rename | Slot ID that was saved |
| `rmap_ckpt_restore_valid` | 1 | Rename → RenameMap | Checkpoint restore request |
| `rmap_ckpt_restore_id` | ceil(log2(NumCheckpoints)) | Rename → RenameMap | **Hint only** — RenameMap's internal CAM selects the slot (P8 D7 / #80: single tag source; Rename keeps no mirror) |
| `rmap_ckpt_restore_tid` | ThreadIdWidth | Rename → RenameMap | Thread to restore |
| `rmap_ckpt_restore_done` | 1 | RenameMap → Rename | Checkpoint restore completed (1-cycle pulse) |
| `rmap_ckpt_restore_done_id` | ceil(log2(NumCheckpoints)) | RenameMap → Rename | Slot ID that was restored |
| `rmap_ckpt_overflow` | 1 | RenameMap → Rename | One-cycle pulse when checkpoint save overwrites oldest slot |

> **Intra-bundle dependency handling:** RenameMap lookups must observe same-cycle renames from earlier instructions in the bundle. The RenameMap implements this via a per-cycle bypass write buffer (see RenameMap spec §3.3).
>
> **Per-slot checkpoint metadata (P8 D7 / #80, single tag source):** RenameMap owns the per-slot tag `(rob_idx, 2-bit gen)` + diagnostic seqnum/tid/valid (§3.4) — FreeList checkpoints are removed (ADR 0006). The restore **CAM runs inside RenameMap's `checkpoint_restore`** and returns the selected slot; Rename keeps **no tag mirror** and consumes the returned slot (§3.9). The circular save-slot pointer lives in Rename.

### 1.4 Rename ↔ FreeList (Combinational Allocation)

FreeList allocation is normally encapsulated inside the RenameMap `rename()` operation. The signals below are the underlying allocation interface; in the PyMTL3 CL model they may be internal to the RenameMap module.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fl_alloc_req_valid[N_rename]` | N_rename | RenameMap → FreeList | Per-slot allocation request |
| `fl_alloc_req_reg_class[N_rename]` | RegClassWidth × N_rename | RenameMap → FreeList | Register class per slot |
| `fl_alloc_resp_valid[N_rename]` | N_rename | FreeList → RenameMap | Per-slot allocation success |
| `fl_alloc_resp_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | FreeList → RenameMap | Allocated physical register |
| `fl_alloc_empty[NumRegClasses]` | NumRegClasses | FreeList → RenameMap | Per-class empty flag (always false for MiscRegClass) |

> **Checkpoint interface removed (ADR 0006):** The FreeList no longer has checkpoint save/restore signals. The FreeList state is reconstructed by Phase 3 (freeing squashed registers via `addReg`), not by checkpoint restore. See ADR 0006.

### 1.5 Rename ↔ Scoreboard (Combinational)

> **Mapping to O3_Control_Spec:** The parent spec §5.1 refers to this interface collectively as `rename_sb_req`. The detailed signals below (`sb_unset_req_valid`, `sb_rename_query_*`, `sq_sb_set_req_*`) are the RTL-level decomposition.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_rename_query_valid[N_lookup]` | N_lookup | Rename → Scoreboard | Source readiness query |
| `sb_rename_query_phys_reg[N_lookup]` | PhysRegIdWidth × N_lookup | Rename → Scoreboard | Physical register to query |
| `sb_rename_query_ready[N_lookup]` | N_lookup | Scoreboard → Rename | Ready flag per source |
| `sb_unset_req_valid[N_rename]` | N_rename | Rename → Scoreboard | Mark new dest register busy |
| `sb_unset_phys_reg[N_rename]` | PhysRegIdWidth × N_rename | Rename → Scoreboard | Physical register to unset |
| `sq_sb_set_req_valid[N_squash]` | N_squash | Rename → Scoreboard | Mark squashed destination register ready during squash walk |
| `sq_sb_set_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Rename → Scoreboard | Physical register to set ready |

> **Intra-bundle Scoreboard bypass:** A source query must see a same-cycle `sb_unset` from an earlier instruction in the bundle as **not ready**. The Scoreboard must implement same-cycle unset→query bypass.

### 1.6 Rename → ROB: Insert (Combinational, Half-Cycle Boundary)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-instruction insert request |
| `rob_insert_thread` | ThreadIdWidth | Thread ID |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instruction payload (seqnum, tid, pc, dest regs, prev regs, flags) |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Mark commit-ready at insert time |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Mark executed at insert time (NOPs only) |

ROB insert response:

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-instruction insert accepted |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries |
| `rob_is_full` | 1 | ROB full (scalar projection: per-thread bit selected by `rob_insert_thread`; see ROB spec §1.2/§3.8) |
| `rob_is_empty` | 1 | ROB empty (structural; scalar projection: per-thread bit selected by `rob_insert_thread`) |

> **RAW hazard resolution:** Because Rename inserts into the ROB while Commit reads the ROB head in the same cycle, a half-cycle boundary is required: Rename writes in the first half-cycle; Commit reads in the second half-cycle.

### 1.7 Rename ↔ ROB: Squash Recovery Walk (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Squash point sequence number |
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Walk entry valid per slot |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Entry sequence number |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of dest regs |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × N_squash | Architectural dest register |
| `rob_squash_walk_allocated_new[SquashWidth][MaxDestRegs]` | 1 × N_squash | 1-bit flag per dest: this dest allocated a new physical register (replaces `prev_phys_reg` per ADR 0005) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × N_squash | New physical register |
| `rob_squash_walk_done` | 1 | All squashed entries walked |
| `rob_squash_walk_abort` | 1 | One-cycle pulse when a new squash supersedes the active walk. Rename discards partial data and restarts from the new squash point |

Walk direction (P7 — position-domain; seqnum labels below are diagnostic): Phase 2 (forward replay of survivors) walks entries with alloc position in `(ckpt_alloc_no, boundary_pos]` (oldest→youngest), applying `setEntry(arch, newPhysReg)`. Phase 3 (free collection of squashed) walks position `> boundary_pos` (any direction), pushing `newPhysReg` to FIP. Squashed instructions are SKIPPED in Phase 2.

### 1.8 Rename → Commit: `freeingInProgress` Write (Combinational)

During squash recovery, Rename writes squashed physical registers into Commit's `freeingInProgress` buffer. Commit drains the buffer to the FreeList after the squash completes.

> **Why FIP goes through Commit (not directly to FreeList):** Squashed instructions may still be executing in IEW when the squash is initiated. Their `newPhysReg` cannot be safely recycled until those instructions have drained from the execution pipeline — otherwise a subsequent allocation could hand out a register still being written by an in-flight squashed instruction (use-after-free hazard, FreeList §8 constraint #9). The FIP buffer stages registers until the ROB confirms squash completion (`robSquashing == false`), at which point IQ/LSQ have flushed squashed entries. Additionally, Commit owns the `cmt_fl_free_req_*` interface and arbitrates commit-time frees vs FIP drain (strict priority per ADR 0002).

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fip_write_valid[N_squash]` | N_squash | Per-slot valid for FIP write |
| `cmt_fip_write_phys_reg[N_squash]` | PhysRegIdWidth × N_squash | Physical register to push |
| `cmt_fip_write_thread` | ThreadIdWidth | Target thread buffer |
| `cmt_fip_full` | 1 | FIP buffer full — stall walk |

### 1.9 Backward Control Bus Signals

**Consumed by Rename:**

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit | Squash this thread |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit | Squash point sequence number (valid when `bc_rename_squash` is asserted) |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit | ROB squash walk in progress; drives the `Squashing` state transition (§6.2). New-instruction processing is gated by the FSM `Squashing` state, not by a direct test of this signal in the rename loop |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit | Sequence number of the most recently committed instruction (valid when `bc_rename_squash` is deasserted) |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit | Free ROB entries |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit | ROB empty (includes store-WB completion) |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit | ROB was accessed this cycle |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | IEW | Free IQ entries |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | IEW | Instructions issued from IQ this cycle |
| `bc_used_iq[MaxThreads]` | MaxThreads | IEW | IQ was accessed this cycle |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | IEW | Free load queue entries |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | IEW | Free store queue entries |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | IEW | Loads dispatched to LQ this cycle |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | IEW | Stores/atomics dispatched to SQ this cycle |
| `bc_used_lsq[MaxThreads]` | MaxThreads | IEW | LSQ was accessed this cycle |
| `bc_iew_block[MaxThreads]` | MaxThreads | IEW | IEW is blocking this thread |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | IEW | IEW unblocking this thread |

**Produced by Rename:**

| Signal | Width | Destination | Description |
|--------|-------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Decode | Rename is blocking Decode (**1-cycle pulse** on Blocked state transition) |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Decode | Rename unblocked Decode (**1-cycle pulse** on Unblocking→Running transition) |
| `bc_rename_serialize_stall[MaxThreads]` (optional) | MaxThreads | Decode | Rename is in `SerializeStall` for this thread (implies `bc_rename_block`) (**1-cycle pulse**) |

> **`bc_rename_block`/`bc_rename_unblock` mutual exclusion:** The two signals must never be asserted simultaneously for the same thread. A single encoded rename-state signal is sufficient.
>
> **`bc_serialize_after_active`:** This signal is produced by Commit and consumed by IQ (not Rename) to hold younger instructions while a `SerializeAfter` instruction is in-flight. It is listed here only because it replaces the gem5 `serializeOnNextInst` mechanism; see Section 3.6.
>
> **Occupancy timing prerequisite:** The combinational occupancy signals above assume same-cycle readback with write-bypass: ROB/IQ/LQ/SQ free-entry counts reflect same-cycle Rename inserts and IEW dispatches. Without the bypass, Rename must maintain `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters.

### 1.10 Frontend → Rename: Branch Confidence

Branch confidence is now a **per-instruction** field `dr_inst_branch_confidence_high` carried in the `decode_to_rename` bundle (Decode §1.3), valid when the instruction is a conditional branch. This replaces the previous per-thread `fe_branch_confidence_high[MaxThreads]` signal.

> **Multi-branch-per-bundle resolution (ADR 0005 review 2026-07-05):** The per-thread signal was ambiguous when a bundle contained multiple conditional branches. The per-instruction field resolves this by tagging each branch individually, so the checkpoint-save decision (skip when high-confidence) is made per-branch.

> **Timing note:** The field is a registered Frontend→Rename input (carried through the `decode_to_rename` registered 1-cycle bundle). The previous "NOT on backward bus" note is now moot, since the hint rides inside the decode bundle rather than on a separate point-to-point wire.

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `renameStatus[tid]` | enum | `Running`, `Idle`, `Blocked`, `Unblocking`, `SerializeStall`, `Squashing` |
| `insts[tid]` | deque (or circular FIFO with 1-entry head-bypass register) | Instructions from `decode_to_rename` awaiting rename. `push_front` support required (rare: on `canRename` failure, `rob_insert_ack` failure, and SerializeStall resume) |
| `skidBuffer[tid]` | deque (or circular FIFO with 1-entry head-bypass register) | Instructions captured while blocked (same `push_front` requirement) |
| `serializeInst[tid]` | DynInst | Instruction held during `SerializeStall` |
| `resumeSerialize[tid]` | 1 | Resume `SerializeStall` after squash |
| `resumeUnblocking[tid]` | 1 | Resume `Unblocking` after squash |
| `stalls[tid].iew` | 1 | IEW block signal cached |
| `instsInProgress[tid]` | log2(ROBSize+1) | Shadow count of instructions renamed but not yet retired (used only if `CombinationalOccupancyReadback == false`; see §3.1) |
| `loadsInProgress[tid]` | log2(LQSize+1) | Shadow count of loads renamed but not yet reflected in LQ free-entry count (used only if `CombinationalOccupancyReadback == false`; decremented by `bc_dispatched_to_lq[tid]`) |
| `storesInProgress[tid]` | log2(SQSize+1) | Shadow count of stores/atomics renamed but not yet reflected in SQ free-entry count (used only if `CombinationalOccupancyReadback == false`; decremented by `bc_dispatched_to_sq[tid]`) |
| `freeEntries[tid]` | struct {log2(ROBSize+1), log2(IQSize+1), log2(LQSize+1), log2(SQSize+1)} | Cached free-entry counts for ROB/IQ/LQ/SQ (used only if `CombinationalOccupancyReadback == false`; updated from `bc_free_*_entries` when `bc_used_*` is asserted) |
| `emptyROB[tid]` | 1 | Cached ROB-empty flag (used only if `CombinationalOccupancyReadback == false`; updated from `bc_rob_empty` when `bc_used_rob` is asserted) |
| `freeingInProgress[tid]` | — (Commit-owned) | **Commit-owned, not Rename state** (see §1.8 and Commit spec §2.3). Listed for traceability — gem5 ref §2.13 has it as Rename state, this spec moves it to Commit |
| `serializeOnNextInst[tid]` | — (eliminated) | **Eliminated** by `bc_serialize_after_active` (Commit → IQ; see §3.6 note and gem5 ref §2.7.2) |

### 2.2 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `toIEWIndex` | log2(MaxWidth+1) | Current write slot into `rename_to_iew` |
| `blockThisCycle` | 1 | Any thread needs to block this cycle |
| `wroteToTimeBuffer` | 1 | Activity flag (Rename produced output) |

> **`wroteToTimeBuffer` during squash:** Asserted whenever `renameStatus[tid] == Squashing` and the walk produces any output (`rmap_set_req`, `cmt_fip_write`, or `sq_sb_set_req`).

### 2.3 Queue Sizing

- `insts[tid]`: `decodeRenameBufSize` entries (shared pool quota)
- `skidBuffer[tid]`: `(decodeToRenameDelay + 1) × decodeWidth` entries

---

## 3. Functionalities

### 3.1 Per-Cycle Phase Ordering

> **Prerequisite (controlled by `CombinationalOccupancyReadback` parameter — see §7):** When `CombinationalOccupancyReadback == true` (default), the backward bus provides **same-cycle occupancy readback with write-bypass** (i.e. `bc_free_*_entries` already account for instructions Rename inserts and IEW dispatches in the current cycle), and the shadow counters / cached state in §2.1 are unused. When `CombinationalOccupancyReadback == false`, Rename maintains `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters and `freeEntries` / `emptyROB` cached state, and subtracts the shadow counts from the received free-entry counts.

```
Cycle N:
  Phase 1 (first half-cycle):
    - Read decode_to_rename pipeline register
    - Distribute instructions from decode_to_rename beat:
        if renameStatus[inst.tid] ∈ {Blocked, Unblocking}:
            skidBuffer[inst.tid].push_back(inst)   // capture in-flight
        else:
            insts[inst.tid].push_back(inst)         // normal path
    - Read backward bus signals and occupancy counts
    - Handle squashes and state transitions

  Phase 2 (second half-cycle):
    - For each active thread:
        - Structural hazard / FreeList pre-check
        - Rename source registers (lookup + Scoreboard query)
        - Rename destination registers (FreeList alloc + RenameMap update)
        - WAW / serialization handling
        - Insert into ROB
        - Write to rename_to_iew pipeline register
    - Evaluate blockThisCycle; assert block/unblock signals
```

> **IEW block check (Phase 1):** If `stalls[tid].iew` is asserted, enter `Blocked` and assert `bc_rename_block[tid]` (matches gem5 `checkStall()` at `rename.cc:1283`).
>
> **Checkpoint-save stall is not a separate FSM state:** Pre-rename capture stall (§3.9) is a within-`Running` stall, not a separate FSM state. `renameStatus[tid]` remains `Running`; `blockThisCycle` is asserted and the bundle is held.

### 3.2 Thread Selection and Rename Loop

Rename processes instructions in program order per thread. With SMT, a round-robin pointer selects among active threads each cycle.

```
renameLoop(tid):
    queue = (renameStatus[tid] == Unblocking) ? skidBuffer[tid] : insts[tid]

    if queue.empty: return

    // rmap_bypass_stall check (M1 bug fix): must be FIRST. A saturated bypass
    // buffer means pending writes from the previous cycle have not yet
    // committed to the spec_map; proceeding would drop or mis-order writes.
    if rmap_bypass_stall:
        blockThisCycle = true; block(tid); return

    // FreeList pre-check for the first instruction
    if !rmap_can_rename_result:
        blockThisCycle = true; block(tid); return

    // ROB / IQ capacity check
    min_free = min(bc_free_rob_entries[tid], bc_free_iq_entries[tid])
    if min_free <= 0:
        block(tid); return
    insts_to_rename = min(min_free, queue.count, renameWidth - toIEWIndex)

    while insts_to_rename > 0:
        inst = queue.front()

        // Per-instruction LQ/SQ check
        if inst.isLoad  and bc_free_lq_entries[tid] <= 0: break
        if inst.isStore/atomic and bc_free_sq_entries[tid] <= 0: break

        // Per-instruction FreeList check — bundle contract (revision 2026-10-30):
        // the per-slot `rename_resp_valid` returned by rename_map.rename_bundle is
        // authoritative (a slot fails only when its class queue is empty). The
        // pre-loop `rmap_can_rename_result` check above is the coarse gate; the
        // former per-instruction `renameMap.canRename(inst)` call is removed (it
        // was never defined on the RenameMap interface — RenameMap §4.5 exposes
        // `can_rename()` (all classes non-empty) + per-class counts only).
        // OPEN: spec (partial rename retained, no rollback) vs CL (bundle-atomic
        // abort + clear_bypass/clear_alloc undo on any slot failure) — see
        // review C2; the two recovery contracts must be unified.

        queue.pop_front()
        if inst.isSquashed: continue

        // WAW hazard on fixed-mapping misc registers
        if inst.hasMiscDest and !inst.isSerializeAfter:
            handleMiscRegWaW(inst, tid)

        // SerializeBefore handling
        if inst.serializeBefore and !inst.serializeHandled:
            // A temporary SerializeBefore (from WAW) must be cleared after drain;
            // do not mark it handled.
            if !inst.serializeBeforeTemporary:
                inst.serializeHandled = true
            renameStatus[tid] = SerializeStall
            serializeInst[tid] = inst
            blockThisCycle = true; break

        // SerializeAfter / store-conditional instructions pass through Rename.
        // Commit asserts bc_serialize_after_active while they are in-flight,
        // and IQ holds younger instructions until the signal deasserts.
        if (inst.isSerializeAfter or inst.isStoreConditional) and !inst.serializeHandled:
            inst.serializeHandled = true

        renameSrcRegs(inst, tid)
        renameDestRegs(inst, tid)

        toIEW->insts[toIEWIndex] = inst
        rob_insert(inst, tid)
        if !rob_insert_ack[toIEWIndex]:
            queue.push_front(inst)
            blockThisCycle = true
            break
        // Note: `rob_free_entries` at bundle start may be sufficient for
        // N inserts, but `rob_insert_ack` can still be deasserted for later
        // slots — the thread's own slice filling under the stated
        // Partitioned policy, or a same-cycle insert exhausting the shared
        // SRE pool. The per-slot ack is authoritative;
        // break-and-retry-next-cycle is the correct response.
        // See ROB spec §3.1 (Partitioned full condition:
        // `count[tid] == maxEntries[tid]`; the Dynamic alternative's full
        // condition is `sum(count[tid']) == ROBSize`).
        // (2026-11-24 static-partition conformance)
        toIEW->valid[toIEWIndex] = 1
        toIEWIndex++

        insts_to_rename--

    if insts_to_rename > 0 or blockThisCycle:
        block(tid)

> **Partial rename/insert is retained (no rollback):** If `canRename(inst)` fails for a later instruction in the bundle (line 307) or `rob_insert_ack` is deasserted (line 338), the earlier instructions already renamed and inserted in this cycle are **committed** to the pipeline (written to `rename_to_iew` and the ROB). The failing instruction is pushed back to the front of the queue and retried next cycle. There is no mid-cycle rollback. Matches gem5 ref §2.8 "Partial rename handling" and `rename.cc:625-770`.

> **Shadow counters (`CombinationalOccupancyReadback == false`):** Increment `instsInProgress[tid]` on every successful ROB insert; `loadsInProgress[tid]` for loads, `storesInProgress[tid]` for stores/atomics. Decrement `instsInProgress` by `bc_dispatched_to_*` from IEW; `loadsInProgress` by `bc_dispatched_to_lq`; `storesInProgress` by `bc_dispatched_to_sq`.
>
> **NOP IQ-bypass:** NOPs do not consume IQ entries (§1.1, §3.7). The `min_free` calculation conservatively counts all instructions against IQ capacity; a more precise implementation would subtract `count(NOPs in bundle)` from the IQ demand.

### 3.3 Source Register Renaming

For each source register:

```
renameSrcRegs(inst, tid):
    for s in 0..inst.numSrcRegs-1:
        arch = inst.flat_src_reg[s]
        phys = renameMap.lookup(arch)           // rmap_lookup_*
        inst.phys_src_reg[s] = phys
        inst.src_ready[s] = scoreboard.isReady(phys)   // sb_rename_query_*
```

### 3.4 Destination Register Renaming

For each destination register:

```
renameDestRegs(inst, tid):
    for d in 0..inst.numDestRegs-1:
        arch = inst.flat_dest_reg[d]
        (newPhys, prevPhys) = renameMap.rename(arch)   // rmap_rename_*
        inst.phys_dest_reg[d] = newPhys
        inst.prev_phys_reg[d] = prevPhys
        scoreboard.unsetReg(newPhys)                    // sb_unset_*
```

> **Ordering:** Source registers are renamed **before** destination registers so an instruction does not read its own newly allocated physical register.
> **LSQv2 zero-participation destination aliasing — REQUIRED FOR LSQ V2 (ADR 0043 U25 follow-up, RULED 2026-12-13).** For a destination of a **vector load uop on the LSQv2 path only**, Rename allocates no new physical register when the uop's participating set is empty **by its dispatch-time shape alone**: the instruction is at first execution (`vstart = 0` — a trap-resume re-dispatch is excluded; ADR 0043 §20 G-49's path allocates normally), the tail policy is undisturbed (`vta = 0`), and the uop's element range lies wholly at or after `vl` (range start `chunk_idx · (VLEN/SEW) ≥ vl`; the `vl = 0` instruction is the degenerate case). Every input to the test is a decoded field of the uop and no operand value is read — in particular **mask-based emptiness never qualifies** (the mask is an operand value, known only at execute), and no other instruction class qualifies (no scalar load, no vector arithmetic, no store). For a qualifying destination, `renameDestRegs` sets `phys_dest_reg[d] = prev_phys_reg[d] = renameMap.lookup(arch)` and performs **no** `rmap_rename_*` call and **no** `sb_unset_*` for that destination. The speculative map is unchanged; the previous register's scoreboard state is untouched, so consumers of the architectural register depend on its previous writer — the true dependence, since the uop contributes no element. `allocated_new[d]` derives 0 from the equality (the ROB spec's `allocated_new` definition), so the squash walk's Phase 2/3 skip the destination and Commit reclaims nothing and advances no map for it: the existing pinned-reuse form, with no new bookkeeping. The uop executes and completes on the LSQv2 path exactly as a vacuous uop whose destination is its previous register, and any initialisation write the MergeBuffer makes into that destination writes the value the register already holds (`old_vd` is read from it). This is the rename-time half of U25: the completion-time member (`dest_alias_old`, LSQv2 Block §3.5(b)) covers only the truncation-created case, whose emptiness is unknowable at dispatch. If a sibling's later fault truncates the same instruction, the member's commit action on this uop is vacuous — `allocated_new` is already 0 — and the value result is the same.


### 3.5 WAW Hazard Detection for Fixed-Mapping Registers

For each misc register destination:

```
handleMiscRegWaW(inst, tid):
    for d in 0..inst.numDestRegs-1:
        if inst.flat_dest_reg[d].class == MiscRegClass:
            phys = renameMap.lookup(inst.flat_dest_reg[d])
            if !phys.isAlwaysReady() and !scoreboard.isReady(phys):
                inst.setSerializeBefore()
                inst.serializeBeforeTemporary = true
                return
```

> **`isAlwaysReady()` definition:** See Scoreboard spec §2.3. A physical register is "always ready" if its class is a serializing fixed-mapping class (e.g., most misc registers on x86/RISC-V) — the Scoreboard short-circuits all reads/writes on these registers. (Implementation gap: see CONTEXT.md item 13 — `handleMiscRegWaW` not implemented in the CL model.)

### 3.6 Serialization Handling

**SerializeBefore:**

1. Rename enters `SerializeStall`.
2. Instruction is held in `serializeInst[tid]`.
3. `bc_rename_block[tid]` asserted.
4. Exit when `bc_rob_empty[tid]` is true (with write-bypass) or `bc_rob_empty[tid] && instsInProgress[tid]==0` otherwise.
5. Set `renameStatus[tid] = Unblocking` (always; gem5 `rename.cc:1425`). `unblock()` transitions to `Running` if `skidBuffer[tid]` is empty.
6. Re-queue `serializeInst[tid]` to `skidBuffer[tid].push_front()` if `skidBuffer[tid]` is non-empty, else `insts[tid].push_front()` (gem5 `rename.cc:1435-1438`). Clear the temporary `SerializeBefore` flag (if WAW-induced). The `serializeHandled` flag remains set for ISA-level serializing instructions so they are not re-stalled.

**SerializeAfter / Store-Conditional:**

`SerializeAfter` instructions and store-conditionals pass through Rename normally. They do not stall in Rename; instead, Commit asserts `bc_serialize_after_active` while the instruction is in-flight, and the IQ uses that signal to hold younger instructions until it deasserts. Rename only sets `inst.serializeHandled = true` so the flag is not re-evaluated.

> **Note:** This replaces the gem5-style `serializeAfterPending` mechanism, which forced the next younger instruction to act as `SerializeBefore`.

### 3.7 ROB Insertion

```
rob_insert(inst, tid):
    slot = next free ROB insertion slot
    rob_insert_req_valid[slot] = 1
    rob_insert_thread = tid
    rob_insert_inst[slot] = inst
    rob_insert_set_can_commit[slot] =
        inst.isNop
        || inst.isBarrier
        || inst.isNonSpeculative
        || inst.canCommit()
    // Revision 6c (2026-08-29, user-approved): an SC's can_commit is set ONLY
    // by its SQ writeback ack (the round-6 invariant) — NOT at dispatch. The SC
    // reaches the ROB head as an un-executed head and enters the non-spec
    // release path (release → SQ write → ack → can_commit).
    rob_insert_set_executed[slot] = inst.isNop
```

If `rob_insert_ack[slot]` is deasserted, the instruction remains at the front of the rename queue and `blockThisCycle` is set.

### 3.8 Squash Recovery

When `bc_rename_squash[tid]` is asserted:

1. Capture `squash_seq_num = bc_rename_squash_seqnum[tid]`.
2. Set `resumeSerialize[tid] = true` only if `serializeInst[tid]->seqNum <= squash_seq_num` (the serializing instruction survives the squash); otherwise clear `resumeSerialize[tid]`, null `serializeInst[tid]`, and assert `bc_rename_unblock[tid]` (gem5 `rename.cc:387-399`).
3. Mark instructions in `decode_to_rename` with `seqNum > squash_seq_num && tid` as squashed.
4. Clear `insts[tid]` and `skidBuffer[tid]`.
5. Set `renameStatus[tid] = Squashing`.
6. Initiate ROB squash walk.

While `renameStatus[tid] == Squashing`, the rename loop (§3.2) is skipped for this thread (see §6.2); new instructions for this thread accumulate in `insts[tid]` / `skidBuffer[tid]` and are processed after the walk completes.

During the walk (3-phase forward replay, ADR 0005):

```
// Phase 1: Checkpoint restore (RenameMap only; FreeList reconstructed by Phase 3 addReg per ADR 0006)
ckpt_slot = CAM_lookup(tid, squash_seq_num)  // §3.9
// Interval-counter safety net guarantees ckpt_slot is found (SquashCheckpointInterval ≤ ROBSize)
rmap_ckpt_restore_valid = 1; rmap_ckpt_restore_id = ckpt_slot
stall until rmap_ckpt_restore_done
invalidate_younger_checkpoints(tid, ckpt_slot)  // §3.9

// Phase 2: Forward replay of SURVIVING entries (P7: alloc position in
// (ckpt_alloc_no, boundary_pos]; the seqnum range label is diagnostic)
// Walk OLDEST → YOUNGEST. Apply setEntry(arch, newPhysReg).
// Phase 2 and Phase 3 proceed SIMULTANEOUSLY (disjoint regions).
for each walked entry with ckpt_seqNum < seqNum <= SQ:
    for d in 0..num_dests-1:
        if allocated_new[d]:
            rmap_set_req(arch_reg[d], new_phys_reg[d])
// NO FIP push, NO scoreboard interaction in Phase 2.

// Phase 3: Free collection of SQUASHED entries (seqNum > SQ)
// Walk any direction. Push newPhysReg to FIP; mark scoreboard.
for each walked entry with seqNum > SQ:
    for d in 0..num_dests-1:
        if allocated_new[d]:
            cmt_fip_write_valid = 1
            cmt_fip_write_phys_reg = new_phys_reg[d]
            sq_sb_set_req_valid = 1
            sq_sb_set_phys_reg = new_phys_reg[d]
// scoreboard.setReg is Rename-owned (matches gem5 rename.cc:976)

wroteToTimeBuffer = true  // m6
```

On walk completion (`rob_squash_walk_done`):

- If `resumeSerialize[tid]` and the held serializing instruction survives: `SerializeStall`
- Else if `resumeUnblocking[tid]`: `Unblocking`
- Else: `Running`

**Trap squash (Commit §3.6; plan-set 2026-08-05 trap-handler fix):** when the squash carries
`bc_trap_squash[tid]`, recovery restores `spec_map` from **`arch_map`** (`arch_map_restore` — the
committed mappings are architectural state and must survive the trap), **not** from a checkpoint:
no checkpoint survives a trap's committed prefix. The trap path additionally (1) invalidates all of
the thread's checkpoints in RenameMap, (2) **arms the interval counter to threshold** and (3)
**forces a checkpoint save on the first post-trap instruction** (trigger 5 above — closes the #80
coverage hole where a squash inside the post-trap window CAM-missed), (4) discards any stale
wrong-path `ckpt_save_pending`, and (5) re-seeds the save-slot pointer at slot 0 (boot slot) for
tid 0. Phase-2/3 classification uses the squash point: survivors ≤ boundary (now mapped in
`arch_map`), squashed > boundary (FIP + scoreboard per Phase 3). The mispredict path (above) keeps
checkpoint restore.

If a new squash arrives during the walk, abort the current walk, clear any speculative rename-map write buffer (the RenameMap bypass write buffer self-flushes every cycle after the SRAM write takes effect — see RenameMap spec §3.3 — so on abort the buffer is empty by the next cycle without explicit action; if using the speculative write buffer approach of gem5 ref §3.7.5, explicitly invalidate the buffer entries on abort), and restart from the new squash point (or restore a checkpoint first). The `freeingInProgress` entries accumulated for this thread are **carried, not cleared** (FreeList §6.4 amendment 2026-09-08 — clearing discarded live entries and stranded phys regs; the ROB walk's `reclaimed` marks guarantee free-once).

### 3.9 Checkpoint Save / Restore

Checkpoints are **mandatory for all ROB sizes** (ADR 0005). Forward replay is the only squash-recovery path: checkpoint restore + forward replay of survivors + free collection of squashed (3-phase, §3.8).

**Per-slot state (single source, P8 D7 / #80):** RenameMap owns the per-slot tag `(rob_idx, 2-bit gen)` and the diagnostic seqnum. Rename keeps **no shadow**; it calls `checkpoint_restore` and consumes the returned slot, so the CAM and the map can never disagree.

**CAM lookup (tag-only functional key):** On squash, find the valid slot of the tid whose extended distance `ext(m) = ((cur_gen − tag.gen) mod 4) × M + (A − tag.rob_idx)` is the minimum subject to `ext(m) ≥ ext(B)`, where `B` is the squash boundary's ROB position and `M` is the per-thread ROB partition. A boundary before slot 0 (`B < 0`, "squash everything") is clamped to 0, selecting the boot checkpoint. **The seqnum is never a functional key** — it is diagnostic payload. The pool is sized to the tag window: `NumCheckpoints × SquashCheckpointInterval < 4 × M` (47 at M=192, interval 16), asserted at construction. Every restore re-arms the interval counter and forces a save on the first post-restore renamed instruction, so a checkpoint at the new target exists before the interval window closes. A CAM miss is a construction/protocol error and asserts (#80); there is no silent no-restore path.)

**Slot allocation:** Circular next-free pointer. On wrap-around past a still-valid slot, either stall or evict the oldest (implementation choice). `rmap_ckpt_overflow` pulses on wrap-around.

**Invalidation after restore:** After restoring checkpoint N, clear `ckpt_valid[slot]` for all slots of the tid with `ext(m) < ext(N)` (strictly younger by extended distance; LIFO for nested mispredict recovery). The seqnum is not used.

**Save triggers (4 conditions, per ADR 0005; confidence signal per the 2026-07-05 review amendment):**

1. Conditional branch — SKIP if **`dr_inst_branch_confidence_high`** (per-instruction field in the `decode_to_rename` bundle, §1.10) is asserted. (The per-thread `fe_branch_confidence_high[tid]` spelling of ADR 0005 §5 is superseded — the per-thread signal was ambiguous with multiple conditional branches per bundle.)
2. Indirect branch — ALWAYS save.
3. Interval counter reaches `SquashCheckpointInterval` — ALWAYS save (overrides confidence; safety net).
4. Serialization point — ALWAYS save.
5. (Recovery re-arm, plan-set 2026-08-05 Fix A + the #80 coverage fix: after every squash restore — trap or mispredict — the interval counter is armed to threshold and a checkpoint save is **forced** on the first instruction renamed on the new path, so coverage is re-established before the interval window closes.)

**Capture timing (plan-set 2026-08-05 Fix A — grill-approved; amends ADR 0005 §8's pre-rename wording):** `checkpoint_save` fires **after** the trigger's ROB insert and `rename_to_iew` dispatch succeed, in the same cycle the trigger is renamed: the checkpoint captures `spec_map` **including the trigger's own rename** (bypass applied before the save). The Phase-2 forward-replay bound is therefore the **trigger's alloc position, exclusive** (P7 — the ROB stores it as the checkpoint's walk bound via `rob_ckpt_save(alloc_no)`); younger instructions in the same bundle are not collected after the trigger (C5 stop-collect). The ADR 0005 "capture BEFORE the trigger's dest regs renamed / walk `(ckpt_seqNum, SQ]` includes the trigger" pairing is the equivalent older convention — the two conventions must never be mixed (capture point and walk bound must be paired).

**RTL note:** 1-cycle registered save is the CL model (ADR 0003). RTL derivation must size checkpoint SRAM write ports or adopt multi-cycle save with `CkptSaveWidth`/`CkptRestoreWidth` (see gem5 ref §2.11). SRAM port-width budget is an RTL detail, not specified at CL level (CL uses Pure Pending-Process Pattern, not behavioral SRAM).

### 3.10 Block / Unblock and Skid Buffer

**On block:**
- Assert `bc_rename_block[tid]`.
- Capture instructions arriving from Decode into `skidBuffer[tid]`.

**On unblock:**
- When stall conditions clear, transition to `Unblocking`.
- Drain `skidBuffer[tid]` before reading new `insts[tid]`.
- When skid buffer empty, assert `bc_rename_unblock[tid]` and transition to `Running`.

### 3.11 Drain Handling

Drain is owned by Commit (see Commit spec §3.12). Rename's drain-ready condition: `insts[tid]` and `skidBuffer[tid]` empty for all threads, `renameStatus[tid] ∈ {Idle, Running}`, no active squash walk. When Commit initiates a drain-time `squashAfter`, Rename handles the resulting squash via the normal §3.8 path. (Implementation gap: see CONTEXT.md item 3 — drain interface not yet wired.)

### 3.12 Interrupt Handling

Interrupt handling is owned by Commit (Commit spec §3.11). Rename plays no role in interrupt detection or processing; an interrupt-driven squash reaches Rename via the normal `bc_rename_squash` path (§3.8).

---

## 4. Timing

### 4.1 Pipeline Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **D→R pipeline register** | 1 | Decode output staged for Rename |
| **Rename Phase 1** | 0.5 | Signal processing, state update, hazard pre-check |
| **Rename Phase 2** | 0.5 | Rename loop, resource updates, ROB insert, IEW output |
| **R→IEW pipeline register** | 1 | Renamed instructions staged for IEW |

### 4.2 Interface Timing Summary

| Interface | Timing |
|-----------|--------|
| `decode_to_rename` | Registered (1-cycle) |
| `rename_to_iew` | CalleeIfcCL method, same-cycle consume (CL baseline; rdy() backpressure; RTL may register) |
| Rename ↔ RenameMap | Combinational |
| Rename ↔ FreeList | Combinational (via RenameMap) |
| Rename ↔ Scoreboard | Combinational |
| Rename → ROB insert | Combinational, half-cycle boundary |
| ROB → Rename squash walk | Combinational |
| Rename → Commit FIP write | Combinational |
| Rename → Decode block/unblock | Combinational (same-cycle) |
| `dr_inst_branch_confidence_high` (per-instruction, in `decode_to_rename`) | Registered (1-cycle), valid Phase 1 |
| Commit/IEW → Rename backward bus | Combinational (with write-bypass) |

### 4.3 Critical Paths

1. **RenameMap lookup → Scoreboard query → `src_ready`** (dominant path).
2. **RenameMap rename → FreeList allocation → RenameMap write**.
3. **ROB insert with half-cycle boundary**.
4. **Intra-bundle bypass CAM** for same-cycle dependency resolution.

For wide designs (≥6-wide), consider two-cycle pipelining of the lookup→query chain.

---

## 5. Major Data Flows

### 5.1 Normal Rename Flow

```
Decode → decode_to_rename → Rename
    ├── RenameMap.lookup(src) → phys_src → Scoreboard.query → src_ready
    ├── RenameMap.rename(dest) → (new_phys, prev_phys) → Scoreboard.unset(new_phys)
    └── ROB.insert(inst) + rename_to_iew → IEW
```

### 5.2 Squash Recovery Flow

> **Update (ADR o3_control 0006, 2026-07-23):** `fl_ckpt_restore` was removed per ADR 0006. In the Phase 1 line of the diagram below, ~~`fl_ckpt_restore`~~ (and the "atomic, same slot" pairing) is struck, and ~~"RenameMap/FreeList restored"~~ is replaced with "RenameMap restored (FreeList reconstructed by Phase 3 addReg)". Phase 1 restores ONLY the RenameMap.

```
Commit → bc_rename_squash + bc_rename_squash_seqnum
    ↓
Rename → Squashing; clear insts/skid; CAM-lookup checkpoint (§3.9)
    ↓
Phase 1: rmap_ckpt_restore + ~~fl_ckpt_restore (atomic, same slot)~~ → ~~RenameMap/FreeList restored~~ RenameMap restored (FreeList reconstructed by Phase 3 addReg)
    ↓
ROB → rob_squash_walk_* (Phase 2: ckpt_seqNum+1 → SQ; Phase 3: SQ+1 → tail; simultaneous)
    ↓
Phase 2 (survivors): rmap_set_req(new_phys) → RenameMap replayed (NO FIP, NO scoreboard)
Phase 3 (squashed):  cmt_fip_write(new_phys) → Commit freeingInProgress
                     sq_sb_set_req(new_phys) → Scoreboard ready
    ↓
ROB walk done → Rename resumes (Running / SerializeStall / Unblocking)
    ↓
Commit drains freeingInProgress → cmt_fl_free_req → FreeList
```

### 5.3 Serialization Stall Flow

```
Rename sees SerializeBefore instruction
    ↓
renameStatus[tid] = SerializeStall; bc_rename_block[tid] = 1
    ↓
Wait for bc_rob_empty[tid]
    ↓
Re-queue serializeInst[tid] at front; renameStatus = Running
```

---

## 6. Control FSM States, Transitions and Actions

### 6.1 State Diagram

```
                     insts arrive
         Idle ─────────────────────→ Running
          ↑                            │
          │                            │ stall / canRename fail
          │                            ▼
          │     skid empty           Blocked
          └──── Unblocking ←──────────┘
                │
                │ SerializeBefore
                ▼
          SerializeStall  ←───────┐
                │                 │
                │ bc_rob_empty    │ squash
                ▼                 │
             Running/Unblocking   │
                                  │
                                  ▼
                              Squashing
                squash done ────┘
```

### 6.2 State Descriptions

| State | Description | Entry | Exit |
|-------|-------------|-------|------|
| `Idle` | No instructions available | Reset or queue drained | Instructions arrive |
| `Running` | Normal rename | Default | Stall → `Blocked`; `SerializeBefore` → `SerializeStall`; squash → `Squashing`; no work → `Idle` |
| `Blocked` | Structural hazard | `checkStall()` true or `canRename` fail | Stall clears → `Unblocking` |
| `Unblocking` | Draining skid buffer | `Blocked` or post-squash resume | Skid empty → `Running` |
| `SerializeStall` | Waiting for ROB drain | `SerializeBefore` instruction | `bc_rob_empty[tid]` → `Unblocking` (always; `unblock()` → `Running` if skid empty) |
| `Squashing` | ROB walk in progress | `bc_rename_squash[tid]` | Walk done → `Running` / `SerializeStall` / `Unblocking` |

### 6.3 State Transition Table

| Current | Condition | Next | Action |
|---------|-----------|------|--------|
| Running/Idle | Stall or canRename fail | Blocked | `skidInsert(tid)`, assert `bc_rename_block` |
| Running/Idle | SerializeBefore | SerializeStall | Hold `serializeInst[tid]`, assert `bc_rename_block` |
| Running/Idle | Squash | Squashing | Save resume flags, clear queues, initiate ROB walk |
| Running | `insts[tid]` empty and no squash/block | Idle | — |
| Blocked | Stall clears | Unblocking | Drain skid buffer |
| Blocked | Squash | Squashing | Save `resumeUnblocking[tid]`; clear queues; initiate ROB walk |
| Unblocking | Skid empty and no serialize resume | Running | Assert `bc_rename_unblock` |
| Unblocking | Squash | Squashing | Save `resumeUnblocking[tid]`; clear queues; initiate ROB walk |
| SerializeStall | `bc_rob_empty` true (with write-bypass); or `bc_rob_empty && instsInProgress==0` (non-bypass — see §3.6) | Unblocking | Re-queue serializing instruction (`skidBuffer.push_front` if non-empty, else `insts.push_front`); `unblock()` → `Running` if skid empty |
| SerializeStall | Squash | Squashing | Save `resumeSerialize[tid]` per m3 condition (§3.8 step 2); clear queues; initiate ROB walk |
| Squashing | Walk done, no resume flags | Running | Resume normal rename |
| Squashing | Walk done, `resumeSerialize` | SerializeStall | Resume serialization |
| Squashing | Walk done, `resumeUnblocking` | Unblocking | Drain skid buffer |

### 6.4 Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `renameStatus[tid]` | `Idle` |
| `insts[tid]` | empty |
| `skidBuffer[tid]` | empty |
| `serializeInst[tid]` | null |
| `resumeSerialize[tid]` | false |
| `resumeUnblocking[tid]` | false |
| `stalls[tid].iew` | false |
| `instsInProgress[tid]` | 0 |
| `loadsInProgress[tid]` | 0 |
| `storesInProgress[tid]` | 0 |
| `freeEntries[tid]` | `{0, 0, 0, 0}` (repopulated from `bc_free_*_entries` on first `bc_used_*` assertion) |
| `emptyROB[tid]` | false (repopulated from `bc_rob_empty` on first `bc_used_rob` assertion) |
| `serializeOnNextInst[tid]` | — (eliminated; see §2.1) |
| `freeingInProgress[tid]` (Commit-owned) | empty (Commit's reset; Rename does not reset) |
| `toIEWIndex` | 0 |
| `blockThisCycle` | false |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | 8 | Max rename width (instructions/cycle) |
| `renameWidth` | MaxWidth | Effective rename width (≤ MaxWidth) |
| `decodeWidth` | 8 | Decode throughput |
| `MaxThreads` | 1 | Hardware threads |
| `RenameArbPolicy` | RoundRobin | SMT thread selection policy. Masked by `MaxThreads=1` |
| `MaxSrcRegs` | 4 | Max source registers per instruction |
| `MaxDestRegs` | 2 | Max destination registers per instruction |
| `ROBSize` | 256 | Total ROB entries (ROB spec §7, range 128–512); per-thread capacity = `ROBSize` / `numActiveThreads` under the stated Partitioned policy (2026-11-24 static-partition conformance) |
| `IQSize` | 64 | IQ entries per thread |
| `LQSize` / `SQSize` | 32 / 32 | Load / store queue entries per thread |
| `SeqNumWidth` | 48 | Sequence number width |
| `NumPhysRegs[c]` | 256 | Physical registers per renameable class |
| `NumArchRegs[c]` | 32 | Architectural registers per class |
| `NumRegClasses` | 8 | Total register classes (including Misc) |
| `NumRegClasses_renameable` | 7 | Renameable classes (excluding Misc) |
| `SquashWidth` | 8 | ROB walk bandwidth (entries/cycle) |
| `RmapSquashWidth` | SquashWidth | RenameMap `set_req` width during squash. Defaults to `SquashWidth` |
| `CombinationalOccupancyReadback` | true | If true, backward bus provides same-cycle occupancy readback with write-bypass (§3.1 prerequisite satisfied); shadow counters (`instsInProgress`/`loadsInProgress`/`storesInProgress`) and cached state (`freeEntries`/`emptyROB`) unused. If false, Rename maintains shadow counters and §3.6 SerializeStall exit condition includes `instsInProgress==0` clause |
| `FreeInProgressBufDepth` | `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure via `cmt_fip_full`, per ADR 0002). Alternative: `ROBSize × 2` (large-buffer no-back-pressure). | Per-thread FIP buffer depth |
| `FreeInProgressDrainWidth` | max(1, MaxWidth × MaxDestRegs / 4) | Min FIP drain slots per cycle |
| `NumCheckpoints` | derived: `(4 × M − 1) // SquashCheckpointInterval` (47 at M=192, interval 16) | Checkpoint slots, sized to the `(rob_idx, 2-bit gen)` tag window; the construction assert enforces the strict inequality. No `[tid]` dimension |
| `SquashCheckpointInterval` | 16 | Instructions between interval checkpoints (safety net; §3.9); every restore re-arms the counter |
| `decodeToRenameDelay` | 1 | Decode→Rename pipeline delay |
| `skidBufferMax` | (decodeToRenameDelay + 1) × decodeWidth | Max skid buffer entries per thread |

> **Update (ADR o3_control 0006, 2026-07-23):** The "Must equal FreeList `NumCheckpoints` for atomic save/restore" constraint in the `NumCheckpoints` row above is moot. Per ADR 0006, FreeList has no checkpoints; there is no atomic save/restore pairing between RenameMap and FreeList. `NumCheckpoints` now parameterizes RenameMap checkpoint storage only.
