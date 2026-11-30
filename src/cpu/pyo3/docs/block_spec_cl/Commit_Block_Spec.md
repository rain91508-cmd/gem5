# Commit Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [RenameMap_Block_Spec.md](RenameMap_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md), [ROB_Block_Spec.md](ROB_Block_Spec.md)
> **Implementation:** `pymtl3/o3/commit_cl.py` (Next-State Pattern, 5-layer CL)

---

> **Architectural context (pyisa FU integration — [ADR 0002: pyisa Scope Boundary](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)):**
>
> - **Commit operates on the ROB, not the IQ's instList.** The IQ's instList is FU/LSQ-support only (object lifetime: Dispatch → FU/LSQ completion). instList entries are released when FU/LSQ signals done (`fu_or_lsq_done_idx`), not at commit. Commit-related info (seqnum, tid, etc.) lives in the ROB entries. There is no Commit walk of the IQ's instList.
> - **Trap execution uses `op_class`** (trap_type from decode, unconditional). For SYSTEM_PRIV instructions (ECALL/MRET/SRET/WFI), Commit reads `inst.opClass` to dispatch to the appropriate trap handler. `trap_detect` is removed from the completion interface — replaced by `op_class` for unconditional traps.
> - **Fault handling uses `fault_detect` / `fault_type`** (operand-dependent, from pyisa `compute()`), propagated FUPool → WriteBack → IEWControl → Commit.
> - **Sends `squash_boundary[tid]` to IQ for lazy squash.** On any squash (branch mispredict, fault, trap), Commit emits a per-thread `squash_boundary[tid]`; the IQ stores it and checks at issue time (no instList walk).

## 1. Interfaces and Signals

Notation:

- `N_commit = commitWidth × MaxDestRegs`
- `N_free   = MaxWidth × MaxDestRegs`
- `N_fip    = RmapSquashWidth × MaxDestRegs`

> **`N_fip` width rationale (M1):** When `RmapSquashWidth < SquashWidth`, the skid buffer between ROB walk output and RenameMap/FIP writes caps throughput at `RmapSquashWidth × MaxDestRegs` per cycle. `N_fip` therefore tracks the RenameMap-side walk width, not the ROB-side walk width.

All combinational signals are resolved within one CL cycle (`@update_once` or direct wire). Registered signals are latched at the cycle boundary (`@update_ff`).

### 1.1 IEW → Commit: `iew_to_commit` (Registered, 1-cycle)

Carries only squash/redirect information. Instruction completion is written directly into the ROB by the writeback path (`wb_rob_update_*`, see ROB §1.7); the legacy `getInsts()`/`markCompletedInsts()` pull paths are removed — Rename→ROB insertion is direct, and completion is WB-driven.

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Squash request valid |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Non-null for branch mispredict; null for memory violation. The mispredict payload's `ic_misp_sre_id` names the mispredicting branch's SRE (§1.2, §3.7). |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Corrected PC after squash |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash boundary seqNum; **checker/diagnostic only** (§3.7) — it never decides the squash and must agree with the SRE cancel test. |
| `ic_squash_rob_idx[MaxThreads]` | ROBIdxWidth | ROB slot of the instruction the squash is anchored at. Authoritative for the **memory-violation** path (`ic_mispredict_inst` empty); on the mispredict path the anchor comes from `ic_mispredict_inst[0].ic_misp_rob_idx` (ADR 0010). |
| `ic_squash_sre_id[MaxThreads]` | SREIdWidth | SRE id of the requesting instruction, plumbed LSQ → IEW on the memory-violation path (the branch path carries it on `ic_mispredict_inst[0].ic_misp_sre_id`). Sentinel `-1` = not supplied; a missing id is a **hard error** at Commit's guard (SRE id 0 is a legal epoch). |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | If true, include the squashing instruction in the squash — the **range-start selector**: selects which frontier the §3.7 emission carries — the anchor's own stored frontier, or the boundary's pre-dispatch frontier (the previous entry's, or the per-thread post-commit register at the head); the fan-out applies `≥` start in both arms (U-001, RULED 2026-11-12 — the `≥`/`>` selection survives only in the rob_idx-membership rows) (ADR 0043 §20 G-38 as amended by U-001). **On the memory-violation path the bit is presented with the LSQ slot: `raw_nuke` and `breaker` presentations carry include = True; a `rar_flush_after` presentation carries the fire's `include_anchor` field verbatim (U-031 (a)+(i), RULED 2026-11-28 — clear selects the anchor's own frontier (inter-instruction arm, anchor survives); set selects the anchor's pre-dispatch frontier (intra-instruction arm, the anchor instruction dies with its younger siblings)).** |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (mispredict only) |

> **Slot form (ADR-0057, landed 2026-11-26):** the message above is ONE registered message carrying **per-source dedicated slots**, valid-until-consumed: `ic_resolve[tid]` — `IssueWidth_Branch` (= 2) resolve lanes per thread; `ic_squash_branch[tid]` — the branch corrective slot (its identity carries include = False; it also carries the ride-along `companion`, §3.7.1); and `ic_squash_lsq[tid]` — the LSQ slot (include = True by identity), carrying a kind field (`violation` | `breaker` — the breaker value reserves the ADR-0043 §20 LSQv2 breaker). The per-field columns above are the pre-ADR-0057 form, retained where §3.7's guard still names their payloads (seqnum, `rob_idx`, `sre_id`, next_pc, branch_taken ride the corresponding slot). There is no IEW-side arbitration attaching a resolve to whatever message leaves and no first-tid-wins behavior; each slot is filled from its own source only, and §3.7's final-squash selection runs over the two slot arms.

### 1.2 Commit ↔ ROB (Combinational)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rob_read_head_req` | 1 | Commit → ROB | Read head of selected thread |
| `rob_read_head_thread` | ThreadIdWidth | Commit → ROB | Thread for head read |
| `rob_head_valid` | 1 | ROB → Commit | ROB is not empty for the queried thread |
| `rob_head_ready` | 1 | ROB → Commit | Head instruction can commit (`canCommit` set, not squashed) |
| `rob_head_inst` | DynInstWidth | ROB → Commit | Head instruction data |
| `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | ROB → Commit | Per-thread head-exists (for SMT arbitration) |
| `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | ROB → Commit | Per-thread head-ready (for SMT arbitration) |
| `rob_can_commit` | 1 | ROB → Commit | OR-reduction of `rob_head_ready_per_thread`; quick check to short-circuit arbitration |
| `rob_retire_req` | 1 | Commit → ROB | Retire head entry |
| `rob_retire_thread` | ThreadIdWidth | Commit → ROB | Thread for retire |
| `rob_retire_count` | log2(commitWidth+1) | Commit → ROB | Number of entries to retire (0..commitWidth) |
| `rob_retire_squashed_only` | 1 | Commit → ROB | Squashed-head bulk-drain qualifier (step 6, §3.2). When asserted, the ROB retire loop retires only CONTIGUOUS squashed heads — it stops at the first entry with `is_squashed == False` **and** at any squashed entry not yet `reclaimed` (Revision 6j gate, ROB §3.2). Non-squashed `can_commit` entries are NEVER consumed by the drain; they remain for Commit's normal retire path, which performs full accounting. Round-trips through `CommitToROBReq.rob_retire_squashed_only` and `ROBRetireReq.squashed_only` (`commit_rob_ifc.py`). |
| `rob_squash_rob_idx` | ROBIdxWidth | Commit → ROB | P7 boundary transport (ADR 0010): unoffset instruction slot of the squash boundary (`-1` = empty-ROB fallback) |
| `rob_squash_boundary_prev` | 1 | Commit → ROB | P7: "boundary = instruction − 1" flag (`ic_include_squash_inst` at the IEW origin; `True` for trap squashAll) |
| `rob_head_batch_insts[commitWidth]` / `rob_head_batch_valid[commitWidth]` | DynInstWidth × commitWidth | ROB → Commit | Multi-normal-commit export (plan-set 2026-09-26 HD-1): up to `commitWidth` contiguous head entries with full payload (incl. `robhi_bb_idx` for the HD-4 no-BB-span stop) |
| `rob_peek()` | — | Commit → ROB | ADR-0048 P2.1 O(1) slot read for the resolve join (§3.7.1); always ready |
| `rob_retire_count_actual` | log2(commitWidth+1) | ROB → Commit | Number of entries actually retired (may be < `rob_retire_count`) |
| `rob_squash_req` | 1 | Commit → ROB | Squash request |
| `rob_squash_thread` | ThreadIdWidth | Commit → ROB | Thread for squash |
| `rob_squash_seqnum` | SeqNumWidth | Commit → ROB | Squash boundary (younger entries removed). Commit drives the appropriate value depending on the source (see §3.7). |
| `rob_find_req` | 1 | Commit → ROB | Find instruction by slot identity (P1) |
| `rob_find_thread` | ThreadIdWidth | Commit → ROB | Thread for find |
| `rob_find_rob_idx` | ROBIdxWidth | Commit → ROB | Target slot index (P1 identity key) |
| `rob_find_seqnum` | SeqNumWidth | Commit → ROB | Target seqNum — diagnostic payload since P1 |
| `rob_find_inst` | DynInstWidth | ROB → Commit | Found instruction (P1: matched on `rob_idx`, `rob_find_seqnum` diagnostic). Combinational (0-cycle) — direct-index / window scan (ROB §3.7). Used for the mispredict/violation `bb_idx` recovery (§3.7); `bc_squash_inst` itself carries the thin `{seqnum, tid}` payload. |
| `rob_clear_can_commit_req` | 1 | Commit → ROB | Clear `canCommit` on head entry for non-spec scheduling |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Commit → ROB | Thread for clear |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | ROB → Commit | SeqNum of head entry being cleared (debug/consistency; ROB §1.5) |
| `rob_free_entries[MaxThreads]` | log2(ROBSize+1) | ROB → Commit | Per-thread free ROB entries |
| `rob_is_empty[MaxThreads]` | MaxThreads | ROB → Commit | Structural ROB empty (`count[tid] == 0`); distinct from `bc_rob_empty` (§3.9) |
| `rob_squash_done[MaxThreads]` | MaxThreads | ROB → Commit | ROB squash walk complete |
| `rob_entries_changed[MaxThreads]` | MaxThreads | ROB → Commit | One-cycle pulse when `count[tid]` changes (insert or retire); drives `bc_used_rob` |
| `rob_youngest_seqnum[MaxThreads]` | SeqNumWidth × MaxThreads | ROB → Commit | Per-thread youngest valid seqNum (ADR 0001: ROB owns `youngest_seqnum`). **Checker/diagnostic only** since the SRE cancel test became the functional age guard (§3.7): Commit computes the retired seqnum verdict solely to raise on disagreement with the SRE verdict. |
| `rob_sre_query()` | — | ROB → Commit | Combinational CalleeIfcCL read of the per-thread SRE list: `[{state, boundary, boundary_pos}]` per SRE (plus `alloc_count`, `tail_ptr`, `max_entries`) — `boundary_pos` is the SRE's **ROB-slot range** bound in position coordinates (the squash kills a range, ADR 0043 §20 G-38). Always ready. Commit indexes **that one SRE** (`sre_id`, a 4:1 lookup — explicitly NOT a scan/CAM) to evaluate its IEW-squash cancel test (§3.7). This is the query's **second** consumer; the IQ's issue-time squash shadow was the first (ADR 0034 §6). |

### 1.3 Commit ↔ RenameMap (Combinational)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `cmt_map_set_req_valid` | 1 | Commit → RenameMap | Cycle-level request valid (iff `cmt_map_count > 0`); ONE bulk call per cycle (user ruling 2026-09-28) |
| `cmt_map_count` | `ceil(log2(N_commit + 1))` | Commit → RenameMap | Number of valid entries (program order) carried by this cycle's single call |
| `cmt_map_arch_reg[N_commit]` | RegIdWidth × N_commit | Commit → RenameMap | Architectural destination register |
| `cmt_map_phys_reg[N_commit]` | PhysRegIdWidth × N_commit | Commit → RenameMap | Physical register that becomes architectural |
| `cmt_map_is_commit[N_commit]` | N_commit | Commit → RenameMap | Per-entry committed-update flag (entry `i` → `cmt_map_arch_reg[i]`/`cmt_map_phys_reg[i]`) |
| `cmt_map_set_ack` | 1 | RenameMap → Commit | Single accept for the whole commit bundle |
| `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` | N_commit × PhysRegIdWidth | RenameMap → Commit | Per-slot old physical register returned by the write-with-acknowledgment (M6 Option B; bulk one-call-per-cycle protocol since 2026-09-28 — one call carries the whole batch, entry `i`'s old_phys includes intra-call forwarding across entries `0..i-1`). Commit uses this as `prevPhysReg` for FreeList reclamation. |

> **`cmt_map_set_ack` vs `cmt_map_old_phys_reg` (M6 Option B):** `cmt_map_set_ack` remains 1-bit (atomic bundle accept). `cmt_map_old_phys_reg` is a per-slot DATA vector, not a per-slot accept vector.

### 1.4 Commit ↔ FreeList (Combinational)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `cmt_fl_free_req_valid[N_free]` | N_free | Commit → FreeList | Per-slot reclamation request |
| `cmt_fl_free_phys_reg[N_free]` | PhysRegIdWidth × N_free | Commit → FreeList | Physical register to free (class derived from `classValue()`) |

Reclamation is fire-and-forget. FreeList registers the freed entries at the cycle boundary; they are available for Rename allocation in the next cycle.

### 1.5 Rename → Commit: `freeingInProgress` Population (Combinational)

During squash recovery Rename walks the ROB and pushes squashed instructions' newly allocated physical registers into the per-thread `freeingInProgress` FIFO owned by Commit. Commit drains the FIFO to the FreeList via `cmt_fl_free_*` (§3.10). **The walk does NOT push a truncating first-fault load's skipped tail destinations' new physical registers (U-012, RULED 2026-11-20): those destinations are never installed in the architectural map, but no walk visits a committing head, and ROB carries no truncation state by which a walk could distinguish the skipped tails from the installed destinations — they are pushed by Commit §3.4 step 3 itself, at the truncation (the fourth population source, below; F7 fix 2026-11-25). The earlier attribution of this push to the walk stated a path that does not exist and is struck.** **Second population source (F3 held-free, RULED 2026-11-25 — REQUIRED FOR LSQ V2, per the ADR 0043 §20 G-64 dated note):** the LSQ's dest-release push (Parent W48). At an NC SC's verdict delivery the LSQ fires the held destination register to Commit; Commit accepts it into a per-thread pending-release holding — one value per fired release, drained in fire order — and pushes it into the FIFO tail at the first cycle the FIFO accepts a push. Acceptance is at the fire: the value is in Commit's custody from the delivery on, so the store queue entry that carried the mark may free on its ordinary condition without stranding the release (§3.10's conservation invariant — nothing is discarded in transit). While a value sits in the holding or in the FIFO it is not allocatable; that interval is the hold. When the FIP FIFO cannot accept a new beat, Commit asserts `cmt_fip_full` to back-pressure the ROB walk (ADR 0002).

**Third population source (interrupted-head reclaim, RULED (a) 2026-11-25):** the §3.11 interrupt take. When the take retires the interrupted head, Commit pushes each of the head entry's allocated new destination registers — `phys_dest_reg[d]` where `allocated_new[d]` holds, read off the head entry — into the thread's FIFO. The take performs no RenameMap update for the head and the trap boundary (`head − 1`) excludes the head from the squash walk that collects squashed instructions' registers, so without this push the head's new registers are neither committed nor reclaimed. The push is Commit's own (the FIFO is Commit-owned; it does not ride the `cmt_fip_write_*` port, whose producer is Rename — like the second source's tail push out of the holding, the write is internal), it is bounded by one head's `MaxDestRegs` registers per take, and it stands under §3.10's conservation invariant like every push site.

**Fourth population source (U-012 skipped-tail push, F7 fix 2026-11-25 — REQUIRED FOR LSQ V2, ADR 0043 U-012):** Commit §3.4 step 3's first-fault truncation. When a truncating first-fault load commits, step 3 fills no architectural-map entry for the tail uops' destinations (the skip) and pushes each skipped destination's new physical register — `phys_dest_reg[d]` where `allocated_new[d]` holds, read off the committing entry — directly into the thread's FIFO at the truncation. Step 3 is the only site that knows the truncation point as it acts: ROB carries no truncation state, and the squash walk above never visits a committing (non-squashed) head, so the push the earlier text attributed to the walk did not exist. The push is Commit's own (an internal write, like the third source's), bounded by one instruction's tail destinations per truncation, and stands under §3.10's conservation invariant. Marking: step 3 purports to implement ADR 0043's U-012, so completing its reclaim path is required for LSQ v2 in the neighbor-touch sense — this paragraph is the §1.5 statement of that source.

**Fifth population source (faulting-head retire accounting, RULED (a) 2026-11-26):** Commit §3.6's fault retire. When the fault retire settles the retired head's destinations (§3.6's faulting-head retire note), both arms push into the thread's FIFO: the commit arm pushes the displaced old physical register of each destination the writeback path wrote into, and the reclaim arm pushes `phys_dest_reg[d]` itself for each allocated destination nothing was written into. The retire is the only site that performs this accounting — the trap boundary (`head − 1`) excludes the head from the squash walk and the §3.4 batch never sees a faulted head — so without this source a written destination's old register and an unwritten destination's new register would both leak. The pushes are Commit's own (internal writes, like the third and fourth sources'), bounded by one head's `MaxDestRegs` registers per fault retire, and stand under §3.10's conservation invariant. Marking: the commit arm implements ADR 0043 §20 G-49, so completing this register path is required for LSQ v2 in the neighbor-touch sense — this paragraph is the §1.5 statement of that source.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `cmt_fip_write_valid[N_fip]` | N_fip | Rename → Commit | Per-slot valid for FIP push |
| `cmt_fip_write_phys_reg[N_fip]` | PhysRegIdWidth × N_fip | Rename → Commit | Physical register (`newPhysReg`) to push |
| `cmt_fip_write_thread` | ThreadIdWidth | Rename → Commit | Target thread (all slots in one cycle target the same thread) |
| `cmt_fip_full` | 1 | Commit → Rename | FIP FIFO full; Rename must stall its squash walk this cycle (ADR 0002) |

### 1.6 Backward Control Bus Produced by Commit (Combinational)

`bc_rename_squash`, `bc_iew_squash`, and `bc_decode_squash` are all sourced from the same internal Commit squash flag and must fire simultaneously for a given `tid`.

#### To Fetch / BAC

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_commit_pc[MaxThreads]` | PCStateWidth | Corrected next PC after squash |
| `bc_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicting branch info (branch mispredict only) |
| `bc_squash_inst[MaxThreads]` | SquashInfoWidth | Instruction causing the IEW-originated squash (branch mispredict, memory violation, etc.); invalid for trap/TC squashes |
| `bc_done_seqnum[MaxThreads]` | SeqNumWidth | Latest retired **or** squashed seqNum. On normal commit (§3.4 step 5): set to the batch tail's `seqNum`. On IEW squash (§3.7): set to `squashed_inst`. |
| `bc_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction |
| `bc_interrupt_pending[MaxThreads]` | MaxThreads | Interrupt is pending |
| `bc_clear_interrupt[MaxThreads]` | MaxThreads | Acknowledge/clear interrupt |
| `bc_trap_pending[MaxThreads]` | MaxThreads | Trap is pending |
| `bc_bb_idx[MaxThreads]` | BBIdxWidth | bpred arc: bb_idx anchor of the squashing/committed branch or commit-origin Simple squash anchor (I6: `-1` = no anchor). Drives BAC's corrective (type=1) / Simple squash row release |
| `bc_commit_bb_idx[MaxThreads]` | BBIdxWidth | bb_idx of the normally-committed batch tail (HD-4: constant across the batch) — drives the BAC BPU training walk (Frontend §3.4). **Load-bearing precondition (2026-09-25 ruling 5):** every commit carries a valid `bb_idx` (assert) |
| `bc_trap_squash[MaxThreads]` | MaxThreads | Distinguishes trap/fault squash from branch-mispredict squash — Rename restores `spec_map` from `arch_map` (precise state) instead of a stale checkpoint |
| `train_presentation[IssueWidth_Branch]` | TrainPresentationSlot × IssueWidth_Branch | ADR-0057 §6 (supersedes the ADR-0048 P2.4 per-thread `bc_resolve` slot): the per-cycle training presentation — ONE **machine-wide** array of `IssueWidth_Branch` slots (the branch FUs are shared, so the width is machine-wide, not per-thread), each filled slot carrying its owner tid, filled round-robin across threads from Commit's per-thread backlogs (§3.7.1). Commit does not limit training width beyond this array; each entry is assembled from IEW's outcome half + the `rob_peek` static half (§3.7.1) |
| `bc_train_companion[MaxThreads]` | ResolveInfoWidth | Ride-along (2026-11-26): the winning branch squash's companion resolve, extracted at final-squash selection and carried on the squash side to BAC (§3.7.1) — never presented as an ordinary `train_presentation` arrival |

#### To Rename

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Squash signal |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Last committed seqNum (valid when `bc_rename_squash` is deasserted) |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash boundary seqNum (valid when `bc_rename_squash` is asserted) |
| `bc_rename_squash_tail_pos[MaxThreads]` | PositionWidth | Alloc position of the ROB tail **at squash time** (`alloc_count - 1`), driven at every squash origin (trap / `squashAfter` / IEW corrective). The walk kills the position **range** `(boundary_pos, tail_pos]`; IEW forwards this as the pre-squash upper bound of the `ic_squash` fan-out so FUPool/WB mark the full pre-squash in-flight population regardless of IQ residency (ADR-0048 Amendment 2026-09-29). `-1` = no bound. |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | ROB is actively squashing |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Available ROB entries |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Single-cycle pulse: four-way conjunction (§3.9) |
| `bc_used_rob[MaxThreads]` | MaxThreads | ROB entry count changed this cycle (sourced from `rob_entries_changed`, ROB input) |
| `bc_rename_squash_rob_idx[MaxThreads]` | ROBIdxWidth | P8 (ruling D7): boundary slot index (pre-offset form) for the `(rob_idx, gen)` checkpoint-tag restore |
| `bc_rename_squash_instr_rob_idx[MaxThreads]` | ROBIdxWidth | P7: UNOFFSET instruction slot of the boundary (`-1` = no anchor) + `bc_rename_squash_boundary_prev[MaxThreads]` (the "boundary = instr − 1" flag) — the wrap-proof `(slot, prev)` pair (ADR 0010) |
| `bc_rename_squash_pos[MaxThreads]` | PositionWidth | P7: computed squash-boundary **position** (fan-out key for FU/WB/IQ/LSQ position windows) |
| `bc_rob_alloc_count` / `bc_rob_max_entries` / `bc_rob_alloc_ptr` / `bc_rob_gen` / `bc_last_retired[MaxThreads]` | PositionWidth × MaxThreads | P7/P8 ROB window-state export (refreshed from `rob_read_head` every cycle) — Rename's restore CAM and gen-at-save stamping |

#### To IEW / IQ

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Squash signal. Drives the IQ to latch `bc_squash_boundary[tid]` for lazy squash (issue-time detection); the IQ does NOT walk instList on squash. |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | ROB is actively squashing |
| `bc_squash_boundary[MaxThreads]` | SeqNumWidth | Per-thread squash boundary seqNum sent to the IQ on any squash (branch mispredict, fault, trap). Control signal only — the IQ stores it and uses it for issue-time squash detection (lazy squash, no walk). Replaces any "IQ squash walk" behavior. |
| `squash_vsq_snap[MaxThreads]` | `VSQIdW` = `IdxW(VSQSize) + 2` | **Squash-range emission (ADR 0043 §20 G-38 as amended by U-001, RULED 2026-11-12):** the RANGE START for the squash — the boundary's `vsq_snap` exclusive frontier (ROB §2.2) — read off the anchored slot at squash emission (§3.7: the anchor's own stored frontier when ¬include, the boundary's pre-dispatch frontier — the previous entry's, or the per-thread post-commit register at the head — when include; the ROB's arbitrary-index read, declared at ROB §1.6/§1.7) and driven out **alongside the boundary slot the squash names**, in the same emission branch as `bc_squash[tid]` (§3.7). Source: the ROB entry (or the §2.1 post-commit register at the head), not other Commit state. Valid on the emission cycle. It is the **VSQ-id range bound** the LSQ fan-out consumes directly (LSQParentCL §3.2 orders 2/3/7b/8 — `cancel_after`/`redirect_clean`/NSQ park/StoreSet), with the fan-out applying `≥` start in both arms (`ic_include_squash_inst` selected the start source at the emission, not the comparison — the `≥`/`>` selection survives only in the rob_idx-membership rows). No ~~`(rob_idx, uop_idx)`~~ pair and no `uop_idx` rides the squash path. |
| `squash_lq_snap[MaxThreads]` | `LQIdW` = `IdxW(VLQSize) + 2` | **Squash-range emission (ADR 0043 §20 G-38 as amended by U-001, RULED 2026-11-12; width per §20 G-33):** the RANGE START for the squash — the boundary's `lq_snap` exclusive frontier (ROB §2.2) — read and driven exactly as `squash_vsq_snap` (§3.7; ROB §1.6/§1.7), same emission-cycle validity. It is the **LQ-position range bound** the LSQ fan-out consumes directly (LSQParentCL §3.2 orders 1/5 — the VLQ `boundary_pos` carry and the LRQ `squash_cancel` range), with the fan-out applying `≥` start in both arms (same start-source selection). |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Release non-speculative instruction for issue. **P2 (plan-set 2026-09-05): the field is `rob_idx`-carrying** — it holds the released instruction's ROB slot index (the IQ/LSQ release match is `rob_idx`-keyed); the historical field name is retained. The IQ uses it to mark the entry ready to issue (`nonSpecInstReady` also fires point-to-point, ADR 0008). |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Strictly-ordered instruction commit |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Strictly-ordered load replay info (**OPEN:** not populated by the current CL — CONTEXT Known Gap #26) |
| ~~`bc_serialize_after_active[MaxThreads]`~~ | — | **Dead in the current CL (Known Gap #10): never asserted** — the live serialize-after carrier is the LEVEL `bc_serialize_after_squash` below. Retained as a tombstone for the IQ/LSQ `rob_insert_is_serialize_after` cross-reference |
| `bc_serialize_after_squash[MaxThreads]` | MaxThreads | Serialize-after BTB invalidation LEVEL: high while `commitStatus[tid] == SquashAfterPending`, refreshed from committed FSM state every cycle — survives back-pressure-deferred bus beats |
| ~~`nc_head_auth[MaxThreads]`~~ | — | **STRUCK as a Commit output (ADR 0043 §20 G-44 — the local-derivation ruling):** Commit drives no head-authorization term — the struck row's transport never existed (LoadUnit expected it "via parent", the parent has no mesh/publication row for it, and Block §3.1 has no port). **The one clause that replaces it: the head-authorization is a LOCAL DERIVATION at the consumer** — the NC pass derives it from the already-published head signal, the **parent status publication table's `rob_head` row** (a `rob_idx`; Block §3.6 / LSQParentCL §3.4 — the same published head the LoadUnit's `C_SO` gate already reads), **AND** its own **`¬isCacheable(memory_type)`** (E2's field) — no new port, no new FF, no combinational LoadUnit→Commit read and no second head-comparison mechanism; and **no "pass waiting to issue" clause exists on this side** (Commit cannot observe LoadUnit's issue state — that clause is deleted with the row). §20 G-44's effect is unchanged: an NC/MMIO load holds until it is the ROB head — nothing older outstanding — then issues EXACTLY ONE access, completes and retires; interrupts drain around a completed access (R2's drain-then-trap already orders this way), and a pre-head squash re-executes it harmlessly (the pass never issued). **[SUPERSEDED 2026-10-17 — §20 G-44 CORRECTED: the head-authorization local derivation is replaced by the LRQ head-gated selection (LRQ §3.3); the gate is IO/device-only via PMA side-effect, not `¬isCacheable`.]** |

#### To Decode (Frontend)

| Signal | Width | Description |
|--------|-------|-------------|
| `bc_decode_squash[MaxThreads]` | MaxThreads | Squash signal for Decode |

> **`bc_done_seqnum` consumer list:** Broadcast to Fetch/BAC (redirect), IEW (store-commit trigger: advancement past a store's seqNum permits LSQ store writeback to memory), and Rename (history reclamation / checkpoint trimming).

### 1.7 IEW → Commit: `iew_has_stores_to_wb` (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | IEW/LSQ has stores pending D-cache writeback. Dedicated point-to-point wire, not a backward-bus broadcast. This is the store-pending gate used by the canonical non-spec release (§3.5). **[ADR 0045 amendment:]** the producer-side aggregation is now `(SQ not empty) OR (Sbuffer not empty)` — since absorb-completion, a store's LSQ departure no longer implies it reached the caches; absorbed-but-undrained stores live in the L1D-owned Sbuffer, and the gate must see them empty before a fence/release/fault path may proceed (PL2 I8; PSQ §3.5). Consumer-side usage is unchanged. |

### 1.8 CPU Control Interface

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cpu_drain_req` | 1 | CPU → Commit | Level | Request pipeline drain |
| `cpu_drain_resume` | 1 | CPU → Commit | Pulse | Resume after drain |

### 1.9 Interrupt Interface (core-owned trap state — plan-set 2026-08-25 G-A, ADR 0040)

The TB-owned `int_controller_pending/get/clear` + `int_process` design is **SUPERSEDED** (plan-set 2026-08-25 P-A, grill G-A: eligibility moves into Commit, overturning plan-set 2026-08-14 Decision 1). The interrupt controller (testbench / platform) supplies only a bare per-thread request line; the CORE computes eligibility and owns all trap state.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `interrupt_in[MaxThreads]` | MaxThreads | TB/CPU → Commit | Bare per-thread external interrupt-request bit (`int_controller_pending` semantics, no payload). Always-ready single slot; the latest line wins. Driven 0 in bare-metal (software-set `mip` in the CSRFile is the sole pending source, seen via `csr_read`) |
| `csr_read(tid, csr)` | — | Commit → CSRFile | Combinational committed-CSR read port (the same `csr_file.read` the ReadOperand clusters use). Feeds interrupt eligibility (`mip & mie & mideleg/mstatus/priv` gating, cause pick) and the head-time trap dict generator (§3.6) |
| `trap_write(tid, dict)` | — | Commit → CSRFile | Applies the per-CSR trap/return update dict at the trap-take point (§3.6). Single-slot callee; `@update_ff` commits it |
| ~~`int_controller_get` / `int_controller_clear` / `int_process`~~ | — | — | **Struck** with the redesign: the core builds the interrupt FaultInfo itself (bit-63 sentinel + cause) at capture; `bc_clear_interrupt` is the ack; no TB CSR mutation |

---

## 2. Internal Data Structures

### 2.1 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `commitStatus[tid]` | enum | `Running`, `ROBSquashing`, `TrapPending`, `SquashAfterPending` |
| `pc[tid]` | PCStateWidth | Commit PC (updated to head instruction's PC before `commitHead`) |
| `lastCommitedSeqNum[tid]` | SeqNumWidth | SeqNum of last committed instruction (used when ROB is empty during squash) |
| `trapInFlight[tid]` | 1 | Trap event has been scheduled (countdown in progress) |
| `trapPending[tid]` | 1 | Trap is pending (drives `bc_trap_pending`) |
| `trapCount[tid]` | log2(trapLatency+1) | Countdown cycles remaining until `processTrapEvent` fires |
| `trapSquash[tid]` | 1 | Set by `processTrapEvent` after countdown; consumed and cleared by `squashFromTrap` in §3.7 |
| `committedStores[tid]` | 1 | Register: set when a store/atomic commits, cleared at tick start |
| `checkEmptyROB[tid]` | 1 | Combinational pulse: evaluate `bc_rob_empty` this cycle |
| `hasStoresToWB_prev[tid]` | 1 | Previous-cycle value of `iew_has_stores_to_wb[tid]` (for falling-edge detection, §3.9) |
| `squashAfterSeqNum[tid]` | SeqNumWidth | Buffered seqNum for `squashAfter` phase 2 |
| `squashAfterPC[tid]` | PCStateWidth | Buffered PC for `squashAfter` phase 2 |
| `noSquashFromTC[tid]` | 1 | Trap-critical-section guard (asserted around `cpu_trap()` in §3.6); not a TC-squash suppressor |
| `avoidQuiesceLiveLock[tid]` | 1 | Force `squashAfter` on next interrupt enable after a dropped interrupt (per-thread) |
| `fip_fifo[tid]` | FIFO | `freeingInProgress` buffer of physical registers |
| `trap_pc[tid]` | PCStateWidth | Trap redirect PC (set at the fault-take/interrupt-take from the head-time trap dict's `_redirect` or `fault_addr` for returns; fallback 0x80000004) — driven on `bc_commit_pc` at trapSquash |
| `cmt_simple_bb_idx[tid]` | BBIdxWidth | Commit-origin Simple squash anchor: the head's OWN `bb_idx` captured at trap/squashAfter SET time (head still points at the instruction; at squash-fire the head may have advanced). `-1` = no anchor (I6) |
| `trap_retire_sent[tid]` | 1 | One-cycle squash-processing pacing flag set at trap detection (the anti-re-trigger head retire is sent at detection; this delays the `rob_squash_done` check by a cycle) |
| `post_commit_vsq_snap[MaxThreads]` | `VSQIdW` = `IdxW(VSQSize) + 2` | **Per-thread post-commit snap register (U-001, RULED 2026-11-12):** the most recently committed instruction's stored exclusive frontier — its ROB entry's `vsq_snap` — updated at the §3.4 retire edge to the batch tail's value; reset to the initial frontier. The include-case range start when the squash boundary is the ROB head (no previous entry exists). |
| `post_commit_lq_snap[MaxThreads]` | `LQIdW` = `IdxW(VLQSize) + 2` | **Per-thread post-commit snap register (U-001):** the load-side counterpart of `post_commit_vsq_snap` — the most recently committed instruction's stored `lq_snap`, updated and reset with it. |
| `take_squash_anchor_rob_idx[tid]` | ROBIdxWidth | **§3.11 take latch (RULED 2026-11-26):** the interrupted head's ROB slot, captured at the take as its trap squash's boundary anchor. The pair's `rob_squash_boundary_prev` is True by construction (the (slot, prev) form of §1.2). Consumed by the trapSquash emission (§3.7), which drives the latched pair rather than deriving a boundary from the post-retire ROB state |
| `take_squash_vsq_snap[tid]` | `VSQIdW` = `IdxW(VSQSize) + 2` | The take-latched range start: `post_commit_vsq_snap[tid]` sampled at the take — the interrupted head's pre-dispatch frontier (§3.7's include-case start for an anchor that IS the ROB head). Driven on `squash_vsq_snap` by the take's trap emission (§3.11/§3.7) |
| `take_squash_lq_snap[tid]` | `LQIdW` = `IdxW(VLQSize) + 2` | Load-side counterpart of `take_squash_vsq_snap[tid]` — `post_commit_lq_snap[tid]` sampled at the take, driven on `squash_lq_snap` by the take's trap emission |

> **`youngestSeqNum` is NOT Commit state** (ADR 0001): ROB owns `rob_youngest_seqnum[MaxThreads]`; Commit consumes it as a ROB→Commit input (§1.2). Since the IEW-squash guard was re-keyed onto the SRE cancel test (§3.7), Commit uses it **only** as a raising checker against the SRE verdict — it never gates a squash.
>
> **The squash-range fields `vsq_snap`/`lq_snap` are ROB-entry fields, not Commit state (ADR 0043 §20 G-38 as amended by U-001, RULED 2026-11-12).** The squash boundary is a **ROB slot**: each ROB entry stores the EXCLUSIVE post-dispatch frontiers **`vsq_snap`** (the first VSQ id the entry's instruction did not allocate) and **`lq_snap`** — two fields, not an array (the entry format is ROB §2's to declare). Commit reads the RANGE START at squash emission (§3.7) — the anchor's own stored frontier when `¬include`, the boundary's pre-dispatch frontier (the previous entry's, or the per-thread post-commit register at the head) when `include` — and drives it out **alongside `ic_squash_rob_idx`**, with the fan-out applying `≥` start in both arms. The downstream fan-out (LSQParentCL §3.2) consumes the range directly — no ~~`(rob_idx, uop_idx)`~~ pair, no `uop_idx` anywhere on the squash path, no pair→key expansion. The `sq_snap` ≡ `vsq_snap` alias is SPLIT by U-001 (Block §0): the uop-carried `sq_snap` stays the pre-own-reserve frontier, the ROB-stored `vsq_snap` is the exclusive post-dispatch frontier — the same KIND, different samples.
>
> ~~**`nc_head_auth[tid]` is NOT Commit state (ADR 0043 §20 G-44).** It is a combinational product of the ROB-head read Commit already performs (§3.2 step 3 / §3.5's head publication) — no new FF and no new interface: the head-authorization output rides §1.6's existing To-IEW/IQ surface in the `bc_non_spec_seqnum`/`bc_serialize_after_active` head-publication form, feeding the NC load's issue hold (LoadUnit §1.3/§3.1 #3). It asserts only for an NC head whose pass is waiting; cacheable passes never read it.~~ **STRUCK with the §1.6 output row (ADR 0043 §20 G-44, local-derivation ruling): there is no `nc_head_auth` term — Commit state or output — left to annotate; the single clause is §1.6's struck row: the NC head-authorization is a LOCAL DERIVATION at the consumer, from the parent status publication table's `rob_head` row (Block §3.6 / LSQParentCL §3.4) AND the pass's own `¬isCacheable(memory_type)` (§3.2 step 3 / §3.5's head read is the head publication it consumes).** **[SUPERSEDED 2026-10-17 — §20 G-44 CORRECTED: the local-derivation head-auth is replaced by the LRQ head-gated selection (LRQ §3.3); the gate is IO/device-only via PMA side-effect, not `¬isCacheable`.]**
>
> **`changedROBNumEntries` is NOT Commit state**: `bc_used_rob` is sourced directly from `rob_entries_changed` (ROB input).
>
> **`tcSquash[tid]`** (out of scope): TC squash requires an external ThreadContext write interface with no HW equivalent. Retained in state for documentation only; reset value 0; never set. Removed from the §3.7 priority chain.

### 2.2 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `interrupt[MaxThreads]` | FaultWidth | Captured interrupt fault (per-thread SMT extension; gem5 is thread-0-only global) |
| `canHandleInterrupts[MaxThreads]` | MaxThreads | True when last committed instruction is not a delayed-commit microop (per-thread SMT extension; CONTEXT.md Known Gap #7: impl hardcodes `True`) |
| `drainPending` | 1 | CPU has requested drain |
| `drainImminent` | 1 | Drain boundary reached; disables interrupts |
| `wroteToTimeBuffer` | 1 | Activity flag: backward bus was driven this cycle |
| `selected_thread` | ThreadIdWidth | Thread chosen by this cycle's arbitration (§2.4) |
| `rr_ptr` | ThreadIdWidth | Round-robin priority pointer (A′: advances past every EXAMINED Running thread) |

> CPU deschedule activity tracking (`_status`/`_nextStatus`) is simulation-only and omitted.

### 2.3 `freeingInProgress` FIFO

Per-thread FIFO that holds physical registers to be reclaimed after a squash (ADR 0002: small FIFO + back-pressure).

| Property | Value |
|----------|-------|
| Entry width | PhysRegIdWidth |
| Depth | `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure) |
| Write port | `N_fip` slots per cycle from Rename |
| Read port | Shares `N_free` FreeList reclamation slots with commit-time frees |
| Overflow handling | `cmt_fip_full` (§1.5) back-pressures the ROB walk |

### 2.4 SMT Commit Arbiter

| Policy | Description |
|--------|-------------|
| `RoundRobin` | Rotating priority list; selected thread moved to back; **inline backfill** (2026-09-25 ruling, ADR 0008): while commit slots remain and the selected thread's head is not ready (or absent), advance the RR pointer to the next `Running` thread and keep filling; stop at `commitWidth` exhaustion or no ready thread. Backfill never packs commits behind a trap/squash-pending head. `OldestReady` (smallest head seqNum) is REMOVED — superseded by the 2026-09-25 user ruling (fairness + full commit-bandwidth utilization); it also read the 48-bit seqnum functionally, which the seqnum-removal plan eliminates. |

Only one thread receives the full `commitWidth` per cycle. Exiting threads have highest priority. Only `Running` threads are commit-eligible (`Idle` merged into `Running` per §6.1; `FetchTrapPending` dropped as dead code). `cmt_thread_select` is combinational (selected inside `commitInsts()`). Single-thread bypass when `MaxThreads == 1`.

**Commit bandwidth (multi-normal-commit, plan-set 2026-09-26 Rev 3, HD-1…HD-8).** The normal-commit path is an N-wide batch: up to `commitWidth` (8, configurable per ADR §20 G-57) contiguous head entries retire per cycle (§3.2/§3.3), bounded by the batch stop conditions (faulted head — HD-2, first squashed entry — HD-3, fetch-BB boundary — HD-4, MCE head, non-spec candidate, ¬can_commit, SerializeAfter-as-tail, same-cycle IEW-squash truncation). One thread's batch per cycle; head-time actions (trap/MCE/interrupt/non-spec/squashed drain) remain one per cycle. Realizable width is capped naturally by the stop conditions and RenameMap acceptance (HD-5: the commit buffer is `N_commit = commitWidth × MaxDestRegs` wide; the whole batch is accepted or throttled — no silent drop).

---

## 3. Functionalities

### 3.1 Per-Cycle Outline

```
tick():
  clear per-cycle flags (committedStores, checkEmptyROB, ...)
  propagateInterrupt()                       # optional full-system
  continueROBSquash()                        # advance EXISTING ROBSquashing walks first
  processSquashSources()                     # then NEW squashes: trap > squashAfter > IEW
  if not all threads in ROBSquashing:
      commitInsts()
  broadcastBackwardBus()
```

> **Phase ordering:** `continueROBSquash()` runs BEFORE `processSquashSources()` so that threads whose walk just completed transition to `Running` before new squashes are initiated. TC squash is removed from the priority chain (out of scope, §2.1).

### 3.2 `commitInsts()` Loop

Up to `commitWidth` instructions are attempted for the selected thread. Each iteration:

1. Select thread via SMT policy (latched for the whole loop).
2. Check/handle pending interrupt.
3. Read ROB head.
4. Update `pc[tid]` to head instruction's PC.
5. If the head is a `SerializeAfter` instruction and is not yet committed this cycle, note it for squashAfter Phase 1 (batch-tail stop; the live carrier is `bc_serialize_after_squash` — `bc_serialize_after_active` is dead, §1.6).
6. If head is squashed, silently retire it — **in bulk** — and **continue**. When the ROB head is squashed (`rob_head_inst.robhi_status == 2`), Commit issues a single `rob_retire_req` with `rob_retire_count = commitWidth` AND the `rob_retire_squashed_only = True` qualifier (§1.2) instead of per-instruction retires. The ROB retire loop retires up to `commitWidth` CONTIGUOUS squashed-head entries per cycle and **stops at the first non-squashed entry and at any squashed entry not yet `reclaimed`** (6j gate; ROB §3.2). A non-squashed `can_commit` entry behind the squashed region is NEVER consumed by the bulk drain — it remains for Commit's normal retire path, which performs full accounting (`last_cmt` + `commit_set_req` → arch_map). Without the guard, a bulk drain could silently pop a non-squashed instruction that became `can_commit` in the same cycle via the WB update (intra-`@update_ff` race), discarding it with no commit accounting.
7. If head requires a functional unit not present in the FU pool, inject a machine-check exception fault on `head_inst`, set `head_inst.completed = 1`, and follow the fault path in §3.6 (`cpu_trap`, `noSquashFromTC` critical section, `generateTrapEvent`, `TrapPending`). **Break**.
8. Call `commitHead(head_inst, inst_num)`.
9. If `commitHead` returns false, **break** the loop.

> **Batch mode (plan-set 2026-09-26 Rev 3, HD-1…HD-8).** Steps 3–9 execute as an N-wide batch over `rob_head_batch_insts[commitWidth]`: the loop walks up to `commitWidth` contiguous head entries and **stops** at the first of — a same-cycle IEW-squash truncation (entries younger than the last-kept boundary, R2.1), the first squashed entry (HD-3), a faulted entry (**exclusive** — HD-2 leaves it for the next cycle's single trap path), an MCE head (status==3), an un-executed non-spec candidate, `¬can_commit`, or a fetch-BB boundary (HD-4: `bb_idx` must be constant across the batch; the BB's last instruction may be the batch tail). SerializeAfter retires as the batch **tail** and triggers squashAfter Phase 1 (§3.8). Per-entry effects fill the vectors as the loop runs; the **one** bulk `cmt_map_set_req` fires at batch end (§3.4 step 1), `rob_retire_count = batch_count`, and aggregate signals (`bc_done_seqnum`, PC advance, `committedStores`, `commit_stores`/`commit_loads`) are written ONCE from the batch tail. An IEW squash firing the same cycle truncates the batch at its boundary — a batch must never retire past a squash-boundary instruction (retiring younger entries would commit instructions the walk then reclaims: FIP-free of a committed dest = double-alloc).

> **`rob_retire_ack` semantics (m2):** `rob_retire_ack` means "request processed" (always 1 when `rob_retire_req` is asserted), not "at least one instruction retired." Use `rob_retire_count_actual` for the latter.

> **The existing head publication is what the NC hold consumes (ADR 0043 §20 G-44):** step 3's ROB-head read — §3.5's head publication, the same read — is the head term the NC pass reads at the consumer as the parent status publication table's `rob_head` row (a `rob_idx`; Block §3.6 / LSQParentCL §3.4) ANDed there with its own `¬isCacheable(memory_type)`, and Commit publishes no `nc_head_auth` output for it (§1.6's struck row — no new port, no new FF). **[SUPERSEDED 2026-10-17 — §20 G-44 CORRECTED: the consumer is the LRQ head-gated selection (LRQ §3.3), IO/device-only via PMA; the `¬isCacheable` local-derivation gate is superseded.]**

> **The LSQ commit gate — REQUIRED FOR LSQ V2 (ADR 0043; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §3.4):** this block's per-thread head advance is gated by the LSQ's commit pointer. While a thread's ROB head stands at a position the published `psq_cmt_ptr[tid]` fold has not passed, the head does not commit and the loop does not advance past it. The gate is **literal and all-commit**: it blocks head advance regardless of the head instruction's type — it is not a store-only condition — per thread. It **composes by starvation**: the gate adds no term to any conjunction this block evaluates (§3.9's `emptyROB` conjunction included) and writes no ROB state — the ROB's head export stays raw (`rob_head_ready` is `can_commit` alone, ROB §1.7) — while the head is gated it simply does not commit, so the downstream state Commit's conjunctions read does not advance; commit-time physical-register reclamation for the gated thread is zero while the gate holds, and no narrower reclaim-only reading applies. **Read path:** no dedicated commit-gate port exists on this side; the gate is evaluated against the parent's published fold (LSQParentCL §3.4's status publication table, `psq_cmt_ptr` row) through the cross-child mesh discipline (LSQParentCL §1.2a) — the same published-fold read the LSQ side states (LSQParentCL §3.4, gate read path). The gate's dissolution is the LSQ side's (the head case dissolves by waiting, with the same-instruction case covered by the head grant; LSQParentCL §3.4) and its liveness is the LSQ set's (PSQ §3.6). This note is the Commit-side statement of the requirement — it mirrors the LSQ-side predicate and adds no semantics — landed 2026-11-24 (U-066) under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.

### 3.3 `commitHead()` Return Cases

> Squashed-head entries are retired silently in §3.2 step 6 before `commitHead()` is invoked; this table covers only non-squashed cases.

| Condition | Return | Effect |
|-----------|--------|--------|
| Head not executed and non-speculative | `false` | Schedule via `bc_non_spec_seqnum` (P2: `rob_idx`); break |
| Head has fault but guard not met | `false` | Wait for stores / no-commits-yet; break |
| Head has fault and guard met | `false` | Process trap; break |
| Normal executed, fault-free | `true` | Commit; continue loop |

Guard for non-spec and fault paths: `inst_num == 0` **and** `!iew_has_stores_to_wb[tid]` (batch form: `rob_retire_count == 0 && !iew_has_stores_to_wb[tid]`).

**Batch stop conditions (plan-set 2026-09-26 Rev 3, as amended by the grill ruling).** In batch mode a candidate entry halts the batch (leaving the entry for the next cycle's head-time path) at: `¬can_commit`; the first squashed entry within the range (HD-3); a faulted entry (HD-2, **exclusive** — the single trap path takes it); an MCE head (`robhi_status == 3`); an un-executed non-spec release candidate; a fetch-BB boundary (HD-4). SerializeAfter breaks AFTER retiring as batch tail (§3.8 Phase 1 fires on it). An interrupt-take is only ever the cycle's first action (before the batch). The fflags-port stop condition is DISSOLVED (HD-6: all fflags/fcsr/frm access is mapped read/write; no commit-side CSR write).

### 3.4 Normal Commit Actions

For each committed instruction:

1. **RenameMap update**: fill the request vectors — for each destination `d`, set `cmt_map_arch_reg[i] = flattenedDestIdx(d)`, `cmt_map_phys_reg[i] = renamedDestIdx(d)`, `cmt_map_is_commit[i] = 1` (`i` = entry index in program order) — then issue ONE `cmt_map_set_req` call at batch end with `cmt_map_count` = number of filled entries (bulk one-call-per-cycle protocol, user ruling 2026-09-28; per-dest calls within a cycle are not allowed).
2. **MiscReg / CSR update — CL convention (HD-6 / WB-G4):** there is **no commit-time MiscReg/CSR write**. CSR instructions are non-speculative: they block in the IQ until `nonSpecInstReady`, then issue → execute → WriteBack (`wb_csr_write`). All fflags/fcsr/frm access is mapped read/write (HD-6); the committed fflags value is exact in the physical fflags SRAM at the arch-map-mapped register (ADR 0050).
3. **FreeList reclamation + architectural map update**: Read `prevPhysReg = cmt_map_old_phys_reg[i]` (returned by the RenameMap write-with-acknowledgment for the batch's single bulk `cmt_map_set_req` call; response entry `i` corresponds to request entry `i`). Push `prevPhysReg` to FreeList for reclamation (skipped when `old_phys == new_phys`). Pinned-reuse dests (`allocated_new[d] == 0`) skip the arch-map entry. (Per ADR 0005, `prev_phys_reg` is removed from the ROB entry format.) **First-fault truncation partial commit (U-012, RULED 2026-11-20): when a truncating first-fault load commits, its destinations are committed only up to and including the truncating uop; the tail uops' destinations (uops after the truncating uop) are SKIPPED — no architectural-map entry is filled for them (step 1 above excludes them from the request vectors), and their `prevPhysReg` is NOT pushed to the FreeList (it stays architectural, preserving the old value). The skipped destinations' NEW physical registers are reclaimed by THIS STEP's direct push into the `freeingInProgress` FIFO (§1.5's fourth population source) at the truncation — for each skipped destination `d`, push `phys_dest_reg[d]` — draining to the FreeList per §3.10. No walk performs this push: the squash walk's membership is strictly younger over live, squashed entries and never visits a committing head, and ROB carries no truncation state by which any walk could distinguish the skipped tails from the installed destinations (F7 fix, 2026-11-25 — REQUIRED FOR LSQ V2: this step implements ADR 0043's U-012, and the direct push is the reclaim path that ruling presupposed; the earlier via-the-FIFO attribution to the walk stated a path that does not exist). So a skipped destination never leaks. This partial commit applies only when the tail policy is undisturbed; under the agnostic tail policy the truncation commits all destinations normally.** **NC SC dest-release hold (F3 held-free, RULED 2026-11-25 — REQUIRED FOR LSQ V2, per the ADR 0043 §20 G-64 dated note):** each `prevPhysReg` is first compared against the LSQ parent's published per-thread held-dest list `nc_sc_held_dests[tid]` (LSQParentCL §3.4 — the (`vsq_id`, destination) pairs of the thread's NC store-conditionals whose monitor verdict has not been delivered). On a match, the register is pushed to NEITHER the FreeList nor the `freeingInProgress` FIFO: this step fires `mark_dest_release_pending(tid, vsq_id)` (Parent W47) instead, and the register's reclamation is deferred to the verdict, whose delivery fires the release push (Parent W48) into §1.5's second population source. The architectural-map update of this step is NOT deferred — only the reclamation — so the overwriter commits normally and no commit-side stall is introduced. A mark fired in the same cycle as the entry's verdict delivery reads as set at the delivery (the mark-first composition, StoreUnit §3.4 #2). No other class is affected: the list names only NC SC destinations, and a match is possible only for a destination whose owner completes post-commit. **Post-commit load dest skip (RULED 2026-11-26 — REQUIRED FOR LSQ V2):** the compare also ranges over the hart's live commit-gated LRQ entries (the NC LR and device loads whose writeback has not landed, LRQ §3.3): a `prevPhysReg` that is such an entry's destination is likewise pushed to NEITHER the FreeList nor the FIFO — but nothing is fired and no list is consulted; the parent marks the entry `release_owed`, and the LSQ performs the release at the writeback completion on the W48 custody edge (LSQParentCL §3.4). The architectural-map update is likewise NOT deferred.
4. **ROB retire**: one message, `rob_retire_count = batch_count` (batch mode).
5. **Broadcast**: `bc_done_seqnum[tid]` = the **batch tail's** `seqNum` (broadcast to Fetch/BAC, IEW, Rename — §1.6).
6. **Store flag**: if any batch entry is a store/atomic, `committedStores[tid] = 1`.
7. **Interrupt gating**: `canHandleInterrupts[tid] = !head_inst.isDelayedCommit()` (CL gap: hardcoded `True`, Known Gap #7).
8. **PC advance**: `advancePC(pc[tid], head_inst) = head.pc + head.inst_size` (batch tail; RVC-correct).
9. **LSQ pops (HD-8)**: fire `commit_stores`/`commit_loads` ONCE per cycle with the **batch tail's** `(seqnum, alloc_no)` — the LSQ pops every entry `≤` the tail's position via the existing `≤` pop semantics, covering the whole batch in one call.
10. **SerializeAfter / drain / live-lock check**:
   - If `head_inst.isSerializeAfter()` or a drain boundary is reached, call `squashAfter(tid, head_inst)` (batch form: the SerializeAfter entry is the batch tail).
   - If `avoidQuiesceLiveLock[tid]` is set, **the local `interrupt[tid]` latch is empty** (`!interrupt[tid].valid`), **and** an external interrupt request is currently pending (`interrupt_in[tid]` / eligible `mip`), and the instruction is at an interrupt-enable boundary (`onInstBoundary`): call `squashAfter(tid, head_inst)`. **OPEN:** the `avoidQuiesceLiveLock` mechanism is not implemented in the current CL (state exists, never set).
11. **Post-commit snap record (U-001, amending ADR §20 G-38):** at the retire edge, set `post_commit_vsq_snap[tid]` / `post_commit_lq_snap[tid]` to the batch tail's ROB-entry `vsq_snap` / `lq_snap` — the youngest committed instruction's stored exclusive frontier. (The batch tail is the most recently committed instruction; in-order retire makes the youngest the latest.) Reset value: the initial frontier. The registers are the include-case range start when a later squash boundary is the ROB head.
12. **Fault-record free (U-049, RULED 2026-11-23):** for each instruction the batch commits whose ROB entry carries a valid `fs_idx`, fire `fault_state_free(tid, fs_idx)` (Parent W46) — the MergeBuffer fault record allocated at the instruction's first-sibling dispatch accept is freed at commit, by the index read off the retiring entry. An instruction squashed instead is freed by the ROB squash walk (ROB §3.6) off the same field, and a head retired by the §3.6 fault-retire arm or the §3.11 interrupt take is freed by that arm's own fire (stated at those sections, each REQUIRED FOR LSQ V2); the four edges are disjoint per ROB entry, so each record frees exactly once.

> **Dest-release hold at step 3 — REQUIRED FOR LSQ V2 (ADR 0043 §20 G-64 dated note; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2b W47/W48, §3.4):** when a committing overwriter's displaced register is the destination of a still-unverdicted NC store-conditional, step 3 marks the store queue entry (Parent W47) instead of reclaiming the register, and the register enters the `freeingInProgress` FIFO only at the verdict, via the LSQ's release push (Parent W48) into §1.5's second population source. This note is the Commit-side statement of the requirement — it mirrors the LSQ-side mechanism and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.

> **Scope note:** Thread-exit handling is a simulation/OS-layer concern; out of scope. A "thread exit" in HW is a context flush handled by the drain/quiesce path (§3.12).

### 3.5 Non-Speculative Instruction Handling

When the ROB head is non-executed and non-speculative (barrier, store-conditional, atomic, strictly-ordered load):

```
if inst_num == 0 && rob_retire_count == 0 && !iew_has_stores_to_wb[tid]:
    bc_non_spec_seqnum[tid] = head_inst.rob_idx        # P2: slot index key
    nonSpecInstReady(head_inst.rob_idx)                # ADR 0008 point-to-point
    # NOTE: do NOT clear canCommit on the ROB head (Fix 11): the head's
    # can_commit is already False; clearing would prevent the WB re-assert
    # after release and deadlock. rob_clear_can_commit is reserved for
    # designs that insert non-spec entries with can_commit preset.
    if strictly-ordered load:
        bc_strictly_ordered[tid] = 1
        bc_strictly_ordered_load[tid] = load_info      # OPEN: not populated (Gap #26)
    return false
else:
    return false   # break and retry next cycle
```

> **Canonical non-spec release gate (restored — lrsc Revision 6, 2026-08-29):** the
> release condition is the **canonical** `rob_retire_count == 0 && !iew_has_stores_to_wb`
> (the ROB head is un-executed and no store is pending D-Cache writeback). This restores
> the canonical non-spec release semantics and **removes** the 2026-08-29
> `non_spec_store_at_wb_head` "SC at WB head" release-barrier mechanism (deleted from the
> model). **Conformed (C12 fix, 2026-11-25 — REQUIRED FOR LSQ V2, ADR 0043 §17 g-11):** the former sentence at this site — the SC's SQ `canWB` is release-only, set by the resulting `nonSpecInstReady`→`non_spec_release`, never by `commit_stores` — stated retired v1 vocabulary and is struck. On the LSQv2 side `non_spec_release`/`sc_released` are **fully retired** (ADR §17 g-11; the VSQ spec is the retirement's home): in v2 the SC's `canWB` is set by the LSQv2 retire walk — the parent's rob-keyed walk drives `commit_stores` + `set_can_wb` (Parent §3.4; VSQ §3.2 #1a) — and Commit's own contribution to the SC's release ordering is exactly the `nonSpecInstReady` gate above, which stands unchanged: it releases the head for issue; it does not set `canWB`. This statement is the Commit-side statement of the requirement — it mirrors the LSQ-side mechanism and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.
> The `iew_has_stores_to_wb` signal is retained for the fault/trap and interrupt gates
> (§3.6) and the all-empty drain guard.

> **Non-spec scheduling signal (ADR 0002):** `bc_non_spec_seqnum[tid]` is the `scheduleNonSpec_seqnum` signal — the ONLY Commit→IQ signal for non-speculative instruction scheduling. The IQ uses it to look up `nonSpecInsts[seqnum]` and mark the entry ready to issue. Commit does NOT walk the IQ's instList to find the non-spec instruction; the lookup is keyed by seqnum inside the IQ's `nonSpecInsts` map.

### 3.6 Fault and Trap Handling

> **Trap vs fault distinction (ADR 0002 — pyisa Scope Boundary):**
> - **Unconditional traps** are detected at **decode** and dispatched at Commit by reading `inst.opClass` (the `trap_type` from decode). For SYSTEM_PRIV instructions: ECALL → `do_ecall()`, MRET → `do_mret()`, SRET → `do_sret()`, WFI → `do_wfi()`. `trap_detect` is removed from the completion interface — the instruction IS a trap, identified by `op_class`.
> - **Operand-dependent faults** are detected by pyisa `compute()` via `fault_detect` + `fault_type`, propagated FUPool → WriteBack → IEWControl → Commit (via `wb_rob_update_fault`). Examples: misaligned EA, divide-by-zero, illegal SRET (operand/CSR-dependent). On fault: squash younger instructions, write fault CSR state, redirect PC to the trap vector.
>
> Both paths converge on the trap/fault handling sequence below.

When the ROB head carries a fault (operand-dependent, via `fault_detect`/`fault_type`) or is a SYSTEM_PRIV trap (via `op_class`) and the guard (`inst_num == 0 && !iew_has_stores_to_wb[tid]`) is met:

1. Mark head completed.
2. Dispatch the trap/fault: for SYSTEM_PRIV traps (ECALL/MRET/SRET/WFI), read `inst.opClass` and call `do_ecall()` / `do_mret()` / `do_sret()` / `do_wfi()`; for operand-dependent faults, execute `cpu_trap(tid, fault)` to update ISA state (write fault CSR state, redirect PC to the trap vector).
3. Set `noSquashFromTC[tid]` during the critical section.
4. Schedule `processTrapEvent` after `trapLatency` cycles (or `syscallRetryLatency` for `SyscallRetryFault`, CPU-sourced — CONTEXT.md Known Gap #9: impl uses single `trapLatency` only); set `trapInFlight[tid]` and `trapPending[tid]`, `trapCount[tid] = trapLatency` (**m3 ruling: `trapCount = trapLatency`, not `trapLatency − 1`**). The authoritative end-to-end latency is `trapLatency + 1` cycles (round-1 §4.2): cycle N detects fault, cycle N+`trapLatency` sets `trapSquash`, cycle N+`trapLatency+1` drives the backward bus. (The countdown convention is: `trapCount` decrements once per cycle and `processTrapEvent` fires when it reaches 0, i.e. at N+`trapLatency`.)
5. `commitStatus[tid] = TrapPending`.
6. `bc_trap_pending[tid] = 1`.
7. Return false.

> **Head-time trap-state generation (plan-set 2026-08-24/25, ADR 0040 §4).** The per-CSR trap-update dict for **exceptions** (`fault_code > 0`) is built AT the ROB-head fault-taken point by Commit (`_build_head_trap_dict`), from the recorded FaultInfo + `robhi_pc` + **committed** CSR state read via `csr_read`: the enter-M dict (`mcause`/`mepc`=fault PC/`mtval`/`mtval2`/`mtinst`, `mstatus` MPP/MPIE/MIE RMW, `priv`) and the medeleg→S delegation branch (`scause`/`sepc`/`stval`/`htval`/`htinst`, SPP/SPIE/SIE RMW, `priv=S`, `_redirect`→vectored `stvec`); interrupts delegate via `mideleg` (bit-63 cause sentinel) and emit `_redirect` = vectored `mtvec`/`stvec`. The dict is applied via `trap_write`; `_redirect` IS the trap-entry PC (core-owned, G-C). **Returns** (`fault_code == 0`: mret/sret/mnret) keep the FUPool-computed dict carried in `robhi_trap_updates` (Mechanism 1) unchanged. The serializing-CSR invariant (every CSR op is IsSerializeAfter+IsNonSpeculative) makes the committed-state read equal to Execute-time. The MCE noCapableFU sentinel (0xFF / `robhi_status == 3`) maps to `mcause = 0x13` (G-B/G-D).
> **P23 code-conformance note (2026-11-24):** the delegation branch's mstatus RMW was implemented with the enter-M fields (MPP/MPIE/MIE) — a code-vs-spec divergence from the rule above; fixed to SPP←prev-priv / SPIE←SIE / SIE←0 on the pre-trap mstatus (priv §3.1.6.1; Spike gold; plan-set 2026-11-24-plan-set-ci-run-45311573966-p16-p20.md §P23).

> **F1 amendment 2026-11-18 (grill Q2, plan-set 2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md) — tval class table + unconditional tval write.** The 2026-08-24 accommodation ("`fault_addr` kept 0 … tests' mtvec handlers skip the mtval compare when 0") is **OVERTURNED** — it contradicted ADR 0013 D9 Spike parity. Contract ("detector stamps, Commit writes verbatim"): each fault producer stamps the class tval at detection into `FaultInfo.fault_addr`; `_build_head_trap_dict` writes `mtval`@0x343 / `stval`@0x143 **unconditionally** from `fault_info.fault_addr` on EVERY trap entry (delegation branch included; interrupts write 0), and `mtval2`@0x34B / `mtinst`@0x34A (`htval`/`htinst` on the delegation branch) with 0 on non-two-stage entries (Spike `take_trap` parity). Per-class tval values (Spike gold semantics): illegal instruction (cause 2) → zero-extended instruction encoding (Spike `insn.bits()`; 16-bit pattern for RVC); breakpoint (3) → fault PC for EBREAK/execute-trigger, EA for load/store-trigger; misaligned fetch (0/0x100) → the misaligned target; misaligned load/store (4/6) → EA; access/page faults (1/5/7/12/13/15) → faulting VA (unchanged); ECALL (8/9/11) and interrupts → 0; guest faults 0x14–0x17 → GVA. Returns (`fault_code == 0`) deliberately unstamped (`fault_addr` return-target overloading preserved). **P25 record note (2026-11-24):** the cosim trap record's `cause` carries the ARCHITECTURAL mcause — the internal 0x100 misaligned-fetch sentinel (and the 0xFF MCE noCapableFU sentinel → 0x13) are mapped at record construction (`cosim_cl_readout.arch_trap_cause`); internal FaultInfo encodings are unchanged.

> **F3 amendment 2026-11-19 (ADR 0060) — FP-dirty side-port.** At retire, the batch walk ORs `fpWen ‖ fflagsWen` (dest REG_CLASS_FLOAT or REG_CLASS_FFLAGS, incl. fcsr-family CSR ops) and raises the `fp_dirty(tid)` side-port request in the batch's own retire tick (rdy-gated pending-buffer → CSRFile `@update_ff` apply — Commit itself never writes CSR state, preserving HD-6). A one-cycle `_fp_dirty_req` latch lets `_build_head_trap_dict` fold FS=Dirty into a same-window head-time trap dict (same-tick invariant: the dict must not clobber the batch's pending dirty). Only retiring batches set the trigger — fault/interrupt/squashed arms never do (F2 no-commit). Ownership and full contract: ADR 0060.

> **P5 amendment 2026-11-19 (grill, plan-set 2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md) — trap-carrier memory-entry lifecycle.** When the faulting head is retired by the trap (the §3.6 faulting-head retire above), its LSQ memory entries (LQ/SQ entry, and the AMO/SC pair partner) MUST be released **exactly once** — no memory effect, full `storesToWB` credit, regardless of `canWB`/`is_squashed`. **Conformed (C13 fix, 2026-11-25 — REQUIRED FOR LSQ V2, ADR 0043 §20 G-40):** the release vehicle formerly mandated at this site — a `parent.trap_release(tid, rob_idx)` fire from the fault-retire arm, riding `pending_squash_entries` — names a wire that exists nowhere in the LSQv2 set or ADR 0043 (it survives only as a v1 definition in SQStoreCL) and is struck as the mandate's form; no such wire is needed, because the v2 trap squash emission already performs the release. A trap squashAll carries the include flag set (`rob_squash_boundary_prev`, §1.6 — true for trap squashAll), so the emission selects the boundary carrier's **pre-dispatch frontier** as the range start, and the parent's squash fan-out (Parent §3.2 orders 2/3 — the VSQ `cancel_after` and PSQ `redirect_clean` walks, ≥ the range start in both arms) cancels the carrier's own VSQ/PSQ entries exactly once, the credit returned by the ordinary cancel-return arithmetic at the free edge. The kill path is source-independent (ADR §20 G-40: a trap and a mispredict are treated identically), and the carrier never holds `canWB` — `commit_stores` is not fired for it (below) — so the fan-out's canWB hard-raise is not tripped. The trap squash boundary (`head_sn-1`) excludes the carrier from the ROB walk (it retires), and the include-selected frontier is what brings the carrier itself into the fan-out's range, so this emission is the carrier's ONLY release path. This statement is the Commit-side statement of the requirement — it mirrors the LSQ-side mechanism and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does. `commit_stores` is deliberately NOT fired for the faulting head (it would set `canWB` and let the trapping store write memory — traps have no memory effect). This resolves the previously-unspecified carrier lifecycle (spec gap #1) and prevents the trap-carrier SQ orphan that latched `any_stores_to_wb` and deadlocked the non-spec-release gate (the P5 deadlock, unmasked by the F4 C-9 raise). ~~OPEN (recorded, not implemented): the interrupt-take and MCE noCapableFU arms have the same shape (retire a head without the LSQ walk) — an un-executed store-class head there would leak its SQ entry; same-class fix deferred.~~ **RESOLVED (RULED 2026-11-26 — anchored include for heads retired without commit accounting):** a head retired without commit accounting is named as its own trap squash's boundary anchor with the include flag set, so the fan-out's range starts at that head's pre-dispatch frontier and its queue entries cancel exactly once, as the fault carrier's do above. The MCE noCapableFU head reaches that anchor by the path it already follows — §3.2 step 7 sends it through this section's fault path, whose emission names the carrier (verified at this landing; no change there). The interrupt take retires its head as a step of the take, before the trap event's countdown runs, so §3.11 latches the boundary pair and the range start at the take and the emission drives the latched values (REQUIRED FOR LSQ V2, per the head of this note).

> **Fault-record free at the fault retire — REQUIRED FOR LSQ V2 (ADR 0043; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2b W46):** when the head retired by this arm is a vector load whose ROB entry carries a valid `fs_idx`, the arm fires `fault_state_free(tid, fs_idx)` (Parent W46) at the retire, the index read off the head entry — the free of the MergeBuffer fault record (LSQv2 MergeBuffer §2) on this exit (Neon F8 fix, 2026-11-25). The fire is this arm's alone, mirroring the trap-carrier release above (the include-selected trap squash fan-out of the P5 amendment — no `trap_release` wire exists in v2, C13 fix 2026-11-25): the §3.4 retire batch stops before faulted entries (§3.2), so step 12 never sees this head, and the ROB squash walk cannot reach it afterwards — the trap boundary is `head − 1` and the walk's membership is strictly younger over live entries (ROB §3.6.2), so a head retired here stands outside the walk by construction. The four W46 fires (retire batch, squash walk, this arm, the §3.11 take) are disjoint per ROB entry, so each record still frees exactly once; every other head carries `fs_idx` invalid and fires nothing. This note is the Commit-side statement of the requirement — it mirrors the LSQ-side edge and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.
>
> **Faulting-head retire (accepted divergence — plan-set 2026-09-26 HD-2: "the pre-existing spec-vs-code divergence (Commit §3.6 step 7) is left as-is; no spec edit").** The CL retires the faulting head (`rob_retire_count = 1`) at the trap-take so it cannot re-trigger after the squash redirect (the trap boundary is `head − 1`, so the head itself is NOT removed by the squash — without the retire, an ecall would trap forever). The retire is deliberately NOT one of the §3.2 accounting paths. ~~**OPEN:** the retired head's destination register accounting is unspecified — see the G-49 note below and the review's C1/C2.~~ **RESOLVED (RULED (a), 2026-11-26 — complete accounting at the fault retire, form follows what was written):** the retire carries its own destination accounting, performed at the retire itself — the head is settled before `processTrapEvent`/`squashFromTrap` emits the trap's squash (§3.7), so no recovery path ever meets an unsettled head destination. The accounting ranges over every destination `d` of the head entry with `allocated_new[d]` set and settles each by its own write state. **Commit arm:** if the writeback path wrote a result — partial or whole — into `phys_dest_reg[d]`, the destination commits: Commit issues the RenameMap architectural update for it in the §3.4 step 1 form (the architectural map advances to `phys_dest_reg[d]`) and pushes the displaced old physical register — read from the write-with-acknowledgment as §3.4 step 3 reads it — into the thread's `freeingInProgress` FIFO (§1.5's fifth population source). This arm is the G-49 note below: a vector load's written partial below the fault point is architectural state the resume reads. **Reclaim arm:** if nothing was written into `phys_dest_reg[d]`, the destination is reclaimed: `phys_dest_reg[d]` itself is pushed into the FIFO (the same fifth source) and the architectural map is never displaced — the disposition §3.11's take gives an interrupted head's destinations, applied here to the faulting head's unwritten ones. A destination with `allocated_new[d]` clear (pinned reuse) needs no settlement in either arm: nothing was allocated for it and the map already names its register. Both arms' pushes are Commit-internal (the FIFO is Commit-owned), bounded by one head's `MaxDestRegs` registers per fault retire, and drain per §3.10 like every FIFO entry. **The write-state discriminator (J1):** the ROB entry carries no per-destination written bit — its completion state (`is_executed`/`uops_remaining`) is forced by the fault latch (ROB §3.3) and cannot discriminate — so a destination counts as written exactly when the writeback path's own write record for it shows a register write into `phys_dest_reg[d]` before the take: for a vector destination, the MergeBuffer slot's arrival record for the instruction (a first arrival initialises the whole destination and each cflow beat writes its bytes into the renamed destination, so any arrival is a write — MergeBuffer §2/§3.1); for a scalar destination, the writeback path's register write for it (WriteBack's Phase C write, or a split load's per-half partial write, LoadUnit §1.2). (Review C1/C2, faulting-head variant — closed by this ruling; the interrupt variant closed at §3.11.)

> **Trap-entry destination commit (ADR 0043 §20 G-49 — R2's load-side twin).** At trap entry the faulting instruction's destination **commits its partial result**: the partial the writeback path wrote into the destination becomes the committed architectural value (issued through the same RenameMap architectural update Commit owns at §3.4 step 1) **before** `processTrapEvent`/`squashFromTrap` emits the trap's squash (§3.7). ADR 0043 R2's drain-then-trap already makes **memory** byte-exact at the trap (elements `< vstart` written, `≥ vstart` not); the **register** gets the twin guarantee — on resume, `old_vd` (the ordinary Phase-A read of the destination) therefore reads **the committed pre-trap partial result**, which is exactly what below-vstart re-initialisation reproduces (§20 G-49 (ii): without this commit the resume would read a never-committed, renamed-away partial and the preserved `< vstart` elements would not survive). **OPEN (CL gap):** the destination accounting is now specified at the faulting-head retire note above — every allocated destination settled at the retire, this note's commit for destinations the writeback path wrote into and a `freeingInProgress` reclaim for unwritten ones — but the current CL does not implement it: the CL retires the faulting head with no RenameMap/FreeList accounting at all, so neither arm is performed. Behaviour specified; implementation owed.

When `processTrapEvent` fires (countdown reaches 0):

- `trapSquash[tid] = 1`.
- Next cycle `commit()` calls `squashFromTrap()` → `squashAll(tid)`.

> **Multi-cycle trap extension point (optional):** `trap_state[tid]` FSM (`Idle` → `Updating` → `Waiting`) + `trap_update_done` handshake for multi-cycle ISA updates. Default: single-cycle (`trap_update_done` combinational).

### 3.7 Squash Initiation

Processed at the start of each cycle in priority order (TC squash removed — out of scope, §2.1):

1. `trapSquash[tid]`
2. `commitStatus[tid] == SquashAfterPending`
3. `ic_squash[tid]` (IEW-originated)

**Final-squash selection (ADR-0057, landed 2026-11-26).** Per thread per cycle there is exactly **ONE** final squash, **oldest wins**: when both IEW slot arms (`ic_squash_branch[tid]`, `ic_squash_lsq[tid]`) present in the same cycle, the older boundary is chosen and enacted. A younger squash presented in the same cycle is **ignored — subsumed, never deferred and never re-presented** — while its source side-effects are preserved (a subsumed LSQ violation still receives its `violation_ack`, §3.7.2 item 4). Training squash-filtering stands: a branch killed by the chosen squash is never trained (§3.7.1).

For IEW squashes (branch mispredicts, memory violations, etc.) the age guard is
an **SRE cancel test**, not a seqnum boundary compare. Every squash report names
the requesting instruction's SRE (`ic_mispredict_inst[0].ic_misp_sre_id` on the
mispredict path, `ic_squash_sre_id[tid]` on the memory-violation path); Commit
indexes **that one SRE** in the ROB's SRE list via the combinational
`rob_sre_query` (a direct 4:1 indexed lookup — explicitly NOT a scan/CAM) and
rejects iff that SRE is SQUASHING and the instruction sits above its boundary:

```
sre_id = ic_mispredict_inst[0].ic_misp_sre_id if ic_mispredict_inst else ic_squash_sre_id[tid]
assert sre_id >= 0                         # missing id is a HARD ERROR (no seqnum fall-back)
req_pos = pos(requesting instruction)      # its own unoffset allocation position (ADR 0010)
sre     = rob_sre_query()[tid]["sres"][sre_id]
guard_reject = (sre["state"] == SQUASHING) and (req_pos > sre["boundary_pos"])  # the SRE range bound, position (rob_idx) domain
# req_pos / sre["boundary_pos"] are ROB-slot position coordinates — the same range domain the squash emission below carries (ADR 0043 §20 G-38).

if ic_squash[tid] && commitStatus[tid] != TrapPending && !guard_reject:
    # boundary anchor: mispredict path = payload rob_idx (ic_misp_rob_idx,
    # with the P8 include offset); violation path = ic_squash_rob_idx.
    squashed_inst = boundary seqNum (diagnostic mirror of the slot below)
    rob_squash_req = 1; rob_squash_rob_idx = anchor
    rob_squash_boundary_prev = ic_include_squash_inst[tid]
    # §20 G-38 as amended by U-001 (RULED 2026-11-12): the emission carries the
    # RANGE START alongside ic_squash_rob_idx — the exclusive frontier the
    # fan-out applies >= against in both arms. The stored ROB fields are the
    # exclusive post-dispatch frontier (ROB §2.2); the start source is:
    #   not include -> the anchor's own stored frontier (its own entries
    #                  survive, its younger entries die);
    #   include     -> the boundary instruction's pre-dispatch frontier — the
    #                  PREVIOUS entry's stored frontier (the frontier moves
    #                  only at dispatch, so consecutive ROB entries are
    #                  consecutive dispatches and nothing allocates between
    #                  them), or the per-thread post-commit register when the
    #                  anchor IS the ROB head (no previous entry exists).
    # One ROB snap read per emission; the index is muxed onto the existing
    # rob_read_entry_* port (ROB §1.6/§1.7); the previous-slot index is
    # (anchor - 1) mod ROBSize in the thread's ROB order.
    if ic_include_squash_inst[tid]:
        if anchor == rob_head[tid]:
            start_vsq = post_commit_vsq_snap[tid]
            start_lq  = post_commit_lq_snap[tid]
        else:
            start_vsq = rob_entry(anchor - 1).vsq_snap
            start_lq  = rob_entry(anchor - 1).lq_snap
    else:
        start_vsq = rob_entry(anchor).vsq_snap
        start_lq  = rob_entry(anchor).lq_snap
    squash_vsq_snap = start_vsq
    squash_lq_snap  = start_lq
    # The fan-out applies >= start in both arms (the include bit selected the
    # start source above, not the comparison). The rob_idx-membership rows
    # (Parent §3.2 orders 3b/3c/4/6/7/7c) still select >=/> on the boundary
    # slot by the same bit.
    bc_commit_pc[tid] = ic_next_pc[tid]
    bc_squash_inst[tid] = {seqnum: squashed_inst, tid}   # thin payload, every IEW squash
    # mispredict/violation paths additionally rob_find the boundary slot to
    # recover bb_idx/pc/branch_type/inst_size into bc_bb_idx/bc_mispredict_inst
    # (I6: missing row ⇒ -1 no-anchor, never index 0)
    if ic_mispredict_inst[tid] valid:
        bc_mispredict_inst[tid] = ic_mispredict_inst[tid]
        bc_branch_taken[tid] = ic_branch_taken[tid]
    bc_squash[tid] = 1
    bc_rob_squashing[tid] = 1
    bc_done_seqnum[tid] = squashed_inst
    # fip_fifo[tid] carried — no clear, no re-initiation assert (§3.10, M-C)
    commitStatus[tid] = ROBSquashing
```

> **SRE cancel test supersedes the seqnum age guard (plan-set 2026-09-26, Design A′, ADR 0042).** The retired guard `ic_squash_seqnum[tid] <= rob_youngest_seqnum[tid]` is now a **checker only**: Commit computes that seqnum verdict on every request and **raises** if it disagrees with the SRE verdict (`rob_youngest_seqnum` never gates a squash). The load-bearing reason the SRE form is faithful is that the SRE and the mispredict-report path agree by the time the report reaches Commit: `rob_squash` writes the SQUASHING transition in the ROB's tick-N `@update_ff`, so the SRE is authoritative from N+1, and IEW's single `pending_mispredict` slot guarantees two reports are ≥1 tick apart (zero margin, asserted). `sre_id` rides the same path `rob_idx`/`alloc_no` already take (ADR 0010); on the memory-violation path it is plumbed LSQ → IEW → `ic_squash_sre_id`. A request whose position is at or below the SRE's `boundary_pos` is NOT rejected, which is what lets a legitimate post-redirect report through (the mispredicting branch keeps its own boundary, `include=False`). See ADR 0042 for the soundness argument and the ADR 0034 §6 consumer note.

> **The squash boundary is a ROB slot; the emission carries a range (ADR 0043 §20 G-38).** `ic_squash_rob_idx` names the boundary slot, and the emission carries the RANGE START — the boundary's `vsq_snap`/`lq_snap` exclusive frontier (§2's note) — **alongside it**, with the fan-out applying `≥` start in both arms (U-001: `ic_include_squash_inst` selects the start source at the emission — the anchor's own stored frontier, or the boundary's pre-dispatch frontier from the previous entry / post-commit register — and the `≥`/`>` selection survives only in the rob_idx-membership rows). The downstream LSQ fan-out (LSQParentCL §3.2) consumes the range directly in each queue's key space; no ~~`(rob_idx, uop_idx)`~~ pair and no `uop_idx` rides the squash path (the pair form is struck with §20 G-4's surviving-siblings squash key). **Under ADR 0043 §20 G-42 the emission is the MARK payload:** the payload above is unchanged, and the LSQ parent writes it to every child **in the same pass (one cycle)** — parallel mark deliveries, orders as delivery targets; the LSQ-side recovery FSM's multi-step squash phase is struck with it (marks written ⇒ `recovering` clears, dispatch forward-only behind the marked entries — LSQParentCL §3.2/§4.2).

> **LRQ-full squash-breaker receipt (ADR §20 G-59 — LRQ-full IO/dev squash-breaker).** On an LSQ-reported breaker request naming the victim load's `rob_idx` (+ `sre_id`) — the oldest IO/device load, or the stalled thread's oldest blocking waiter under the U-013 extension (LRQ §3.9) — arriving via the existing LSQ → IEW → `ic_squash` path (the parent's `violation_signal` presentation, LSQParentCL §3.5) — Commit initiates an IEW-originated squash anchored at that `rob_idx` with `ic_include_squash_inst = True` (the boundary load itself dies). The emission carries the §20 G-38 range start (`vsq_snap`/`lq_snap` per §3.7's start selection — include reads the boundary load's pre-dispatch frontier, so the boundary load itself dies) so the LSQ fan-out frees the waiters' entries. The SRE guard above applies as for any IEW squash (`sre_id` required — missing id is a hard error). **This is NOT a trap/fault:** no CSR state, no trap vector, no `cpu_trap` — the squashed load re-executes as a fresh dynamic instance on refetch. A possibly-spurious breaker squash is acceptable (squash + re-execute is always correct). The presentation carries `kind=breaker` (ADR §20 G-63). Detection/selection live at LRQ §3.9; routing at LSQParentCL §3.5.

> **RAR flush receipt (U-031 (a)+(i), RULED 2026-11-28).** On an LSQ-reported `rar_flush_after` presentation anchored at the querying load Q's `rob_idx` (+ `sre_id`) — arriving via the existing LSQ → IEW → `ic_squash` path (the parent's `violation_signal` presentation, LSQParentCL §3.5) — Commit initiates the IEW-originated squash with `ic_include_squash_inst` = the presentation's `include_anchor` field: clear ⇒ the emission's range start is the anchor's own stored frontier (Q survives; its result is preserved — the inter-instruction arm); set ⇒ the range start is the anchor's pre-dispatch frontier (Q's instruction dies whole and Q's result is not preserved — the intra-instruction arm, RAR §3.4). The SRE guard above applies as for any IEW squash. No other kind's selection changes.

`trapSquash` calls `squashAll(tid)`, which uses `lastCommitedSeqNum[tid]` if the ROB is empty, otherwise `rob_head_seqnum - 1`. It does **not** drive `bc_squash_inst`. `trapSquash` does **not** clear `fip_fifo[tid]` — the FIP FIFO is carried across superseding squashes (§3.10, M-C 2026-09-07). There is deliberately **no** point-in-time check at this site (a ring carried across a squash is legitimate, not a leak); the conservation asserts live at the real discard sites in §3.10 instead.

**Boundary for the interrupt take's trap (RULED 2026-11-26 — REQUIRED FOR LSQ V2, ADR 0043):** when the `trapSquash` above belongs to a trap raised by the §3.11 interrupt take, `squashAll` drives the boundary pair and range start **latched at the take** (§3.11; §2.1's `take_squash_*` state): `rob_squash_rob_idx` = the interrupted head's slot, `rob_squash_boundary_prev` = True, and `squash_vsq_snap` / `squash_lq_snap` = the head's pre-dispatch frontiers sampled at the take. It does not derive the pair from the post-retire ROB state: after the take's retire the ROB head is the successor, and a pair derived there anchors the fan-out's range on the successor, one position past the retired head. The seqnum derivation above is unchanged (the successor's `rob_head_seqnum − 1` is the interrupted head's own seqnum); it is the (slot, prev) pair and the range start that the latch fixes. The fault arm needs no latch: no retire of its head precedes its emission by a countdown — the head is retired at the trap-take, in the same processing that emits the squash, and the emission names the carrier (§3.6).

In addition to calling `squashAll(tid)`, `trapSquash` processing clears the following state (`fip_fifo[tid]` is carried, not cleared — §3.10):

- `trapPending[tid] = 0`
- `trapInFlight[tid] = 0`
- `trapSquash[tid] = 0`
- `noSquashFromTC[tid] = 0`
- `bc_trap_pending[tid] = 0`

(Matches C++ `squashFromTrap` at `commit.cc:544-549`.)

> **Squash boundary to IQ — lazy squash (ADR 0002):** For every squash source above (trap, `squashAfter`, IEW mispredict / memory violation), Commit drives `bc_squash_boundary[tid]` with the per-thread squash boundary seqNum (the same value driven on `rob_squash_seqnum` for IEW squashes; `lastCommitedSeqNum[tid]` / `rob_head_seqnum - 1` for trap / `squashAll`). This is a control signal: the IQ stores `squash_boundary[tid]` and uses it for issue-time squash detection — it does NOT walk `instList` on squash. Squashed instructions are bypassed at issue and still complete through WriteBack with a `squashed` flag (see ADR 0002 §"IQ internal architecture"). This replaces any "Commit walks IQ instList" or "IQ squash walk" behavior — Commit walks the ROB only.

### 3.7.1 Resolve Assembly and the Stale-Drop Classification (ADR-0048 §5)

On a branch resolve delivered by IEW (an `ic_resolve[tid]` lane, §1.1),
Commit joins the ROB through the O(1) `rob_peek(tid, rob_idx)` (an indexed
lookup + self-check, not a window scan) and classifies the resolve **against
the chosen squash** (§3.7's final-squash selection). The `TrapPending` gate
on assembly is kept: while the thread is `TrapPending`, assembly does not
run and no resolve is presented. The classification is:

1. **Train.** The resolve's slot is live (the `rob_peek` join succeeds) and
   its position is **not younger** than the chosen squash's boundary: the
   resolve is assembled and presented for training. A mispredicting branch's
   own corrective lets its resolve through by this arm (that is the training
   path) — the boundary is the branch itself, not younger than it.
2. **Stale-drop (counted).** The resolve's position is **younger** than the
   chosen boundary — computed in unoffset allocation position (the SRE
   `boundary_pos` domain — the squash **range**'s position coordinates,
   ADR 0043 §20 G-38; the active/most-recent boundary is the minimum
   `boundary_pos` over the thread's SQUASHING SREs via `rob_sre_query` —
   superseding squashes lower SRE boundaries monotonically, ADR 0034 §3.2;
   an SRE stays SQUASHING until its epoch drains, which covers a walk that
   has finished but not drained). It is a legitimate wrong-path resolve —
   its BB row was truncated by the walk, so training it would violate
   ADR-0048's I1 invariant: **count it** (`_next_resolve_stale_drop`,
   reported not gated) and **drop it** (do not train, do not raise).
   Staleness is by boundary, not by slot state: this arm includes a resolve
   whose transport slot is still live.
3. **Identity-bug raise (ADR-0048 §6, preserved).** The slot is dead and no
   covering boundary exists (thread `Running`, no active/recent walk): a
   dead slot has no legitimate explanation — raise, naming the stage, tid,
   `rob_idx` and the offending slot state.

> **Foreign-squash suppression is DELETED STRUCTURALLY (ADR-0057).** The
> pre-ADR-0057 rule — a branch resolve silently discarded, with no census
> counter, because it rode a foreign/LSQ squash message — no longer exists,
> and not by a new check: with per-source dedicated slots (§1.1) a resolve
> can no longer ride a foreign message, so there is nothing to suppress.

The stale-drop arm is a last-line defence: the producer-side fix (ADR-0048
Amendment 2026-09-29: ROB-tail-at-squash bound + WriteBack window hold)
removes the stale population at the source, so this arm observes no events
on the current test corpus.

**Allocation position (ADR-0057).** At assembly, Commit stamps each resolve
with `bc_resolve_alloc_pos` — the branch's absolute allocation position (the
same position domain Commit uses for its boundary decisions above). The raw
`rob_idx` is a recycled slot and cannot order trainings; the stamped
position is BAC's age key for buffer victim selection.

**Training presentation (ADR-0057 §6).** Commit does **not** limit training
width. Assembled trainings are presented on the machine-wide
`train_presentation` array (§1.6): `IssueWidth_Branch` slots per cycle —
machine-wide, not per-thread, because the branch FUs are shared — each slot
carrying its owner tid, arbitrated **round-robin** across threads. Commit
holds any backlog itself (the IEW message is consumed whole; partial
consumption is not expressible on that channel), and assembly per cycle is
bounded by the same width.

**Ride-along extraction (2026-11-26).** At final-squash selection, the
winning branch squash's companion (`IEWCommitBranchSquash.companion`, IEW
spec §2.5) is extracted from the squash slot and passed through the same
assembly as a lane — the `TrapPending` gate above plus the ROB join
completing pc / bb_idx / branch_type, and the `bc_resolve_alloc_pos` stamp.
The matching lane copy and any raw-backlog copy are suppressed by
(tid, `rob_idx`) identity, so the training is presented **exactly once**,
via BAC's squash side (`bc_train_companion[tid]`, §1.6) — never as an
ordinary buffer arrival. Two dispositions of the winner:

- **Enactment guard REJECTS the winner** (§3.7's SRE cancel test): its
  resolve falls back to ordinary step-(1) lane assembly in the same pass.
- **Winner ABSORBED** (`SquashAfterPending`, §3.7.2): its companion is held
  and rides the fence's emitted bulk squash beat.

### 3.7.2 Armed-window concurrent-squash absorb (serialize-after interlock)

While `commitStatus[tid] == SquashAfterPending` — i.e. from Phase 1 (§3.8)
until Phase 2 fires, **including the whole `mmu_fence` completion-hold dwell**
in which Phase 2 has issued the fence and is waiting for it to complete — a
concurrent squash request from `trapSquash[tid]` (§3.7 item 1) or
`ic_squash[tid]` (§3.7 item 3) is **ABSORBED** into the pending
`squashAfter` squash:

1. **No FSM overwrite.** The absorbed request does **not** transition
   `commitStatus[tid]` to `ROBSquashing`. The thread stays in
   `SquashAfterPending`; Phase 2 (§3.8) remains the only source that moves
   this chain to `ROBSquashing`. (The `ROBSquashing`-advance arm only drains
   residual fence-pending state and never re-fires Phase 2, so overwriting
   the FSM here permanently strands the fence's own squash/walk.)
2. **No kill emission.** The absorbed request initiates no ROB squash
   request and drives no kill-side backward-bus state: no `bc_squash`,
   `bc_rename_squash`, `bc_iew_squash`, `bc_decode_squash`,
   `bc_rename_rob_squashing` / `bc_iew_rob_squashing` / `bc_trap_squash`,
   no `bc_squash_inst` / `bc_done_seqnum`, no `bc_commit_pc` redirect, no
   `bc_rename_squash_seqnum` / `bc_rename_squash_rob_idx` /
   `bc_rename_squash_pos` / `bc_rename_squash_tail_pos`, no corrective
   (`bc_mispredict_inst` / `bc_branch_taken`), and no commit-batch
   truncation for this request. The request is consumed (it does not
   re-present on later cycles).
3. **Superset kill.** This is sound because the Phase-2 walk is a true
   superset of the absorbed request's kill set: the fence's walk kills every
   allocation position **> the fence's own position** (§3.8 Phase 2 /
   `squashAll` boundary at the fence's buffered seqNum). An absorbed IEW
   request names a boundary instruction that is younger than the
   already-retired fence (any in-flight instruction is), so its kill range
   `(boundary, tail]` is contained in the fence walk's `(fence_pos, tail]`;
   an absorbed `trapSquash`'s `squashAll` kill (head-and-younger) equals the
   then-un-retired population, which is likewise entirely younger than the
   retired fence. Phase 2 still completes **in order**: `mmu_fence` done →
   squash → walk kills adopted-not-retired (incl. SQWALK of adopted entries)
   → era bump → `fence_pc+4` refetch → post-sweep re-translate.
4. **Training side-effects are NOT suppressed.** The §3.7.1 resolve
   assembly is independent of the squash arms and still publishes the
   resolve (via `train_presentation`, §1.6) for BPU training on the absorbed
   request's own message — except the winning branch squash's companion,
   which follows the §3.7.1 ride-along disposition for an absorbed winner
   (held, riding the fence's emitted bulk squash beat); the §3.7 SRE
   cancel-test checker statistics are still counted;
   and an absorbed **memory-ordering-violation** request still fires
   `violation_ack` (ADR 0008) — the LSQ's sticky violation state is cleared
   only by that ack, so withholding it would suppress later violation
   reports. Any other side-effect of the absorbed request that is neither
   training nor this ack is subsumed by Phase 2 (kill/walk) or by the
   serialize-after BTB invalidation (ADR-0049) fired at the Phase-2
   redirect (the corrective's BTB training is moot behind that flush).
5. **Priority chain unchanged.** §3.7's processing order (trapSquash >
   squashAfter > ic_squash) is unchanged for requests that are *not*
   absorbed; the absorb rule only defines the outcome of a request that
   arrives while the squashAfter chain is armed. The existing IEW-arm
   `!= TrapPending` guard is unchanged and remains in force; the armed
   window and `TrapPending` are disjoint states.

### 3.8 `squashAfter` Two-Phase Handling

When a `SerializeAfter` instruction or drain boundary is detected at the ROB head:

- **Phase 1 (cycle N):** commit the instruction normally, then `commitStatus[tid] = SquashAfterPending` and buffer `(seqNum, PC)` in `squashAfterSeqNum[tid]` / `squashAfterPC[tid]`.
- **Phase 2 (cycle N+1):** `squashFromSquashAfter(tid)` calls `squashAll(tid)`, drives `bc_squash_inst[tid]` valid from the buffered instruction, and transitions to `ROBSquashing`. `fip_fifo[tid]` is **not** cleared — it is carried across this superseding squash (§3.10).
- **Armed window:** a concurrent squash request from `trapSquash[tid]` (§3.7 item 1) or `ic_squash[tid]` (§3.7 item 3) that arrives while the chain is armed — Phase 1 through the Phase-2 `mmu_fence` completion hold — is absorbed into the pending `squashAfter` squash (§3.7.2); Phase 2 remains the only source that moves the chain to `ROBSquashing`.

### 3.9 `emptyROB` Four-Way Conjunction

`bc_rob_empty[tid]` is a single-cycle pulse asserted only when all conditions hold in the same cycle:

1. `checkEmptyROB[tid] == 1`, set when:
   - `rob_entries_changed[tid] && rob_is_empty[tid]`, **or**
   - `stores_wb_falling_edge[tid] && rob_is_empty[tid] && !committedStores[tid]`
   where `stores_wb_falling_edge[tid] = hasStoresToWB_prev[tid] && !iew_has_stores_to_wb[tid]`
2. `rob_is_empty[tid] == 1`
3. `iew_has_stores_to_wb[tid] == 0`
4. `committedStores[tid] == 0`

`checkEmptyROB[tid]` is cleared after evaluation; it never persists across cycles.

> **Synthesis constraints:** `keep_combinational` directive on `checkEmptyROB → bc_rob_empty` path; `set_max_delay = clock_period / 2`.
>
> **Consumer-latch requirements:** Rename latches `rob_empty_latched[tid]`; IEW latches `rob_empty_seen[tid]` on observing `bc_rob_empty`.

> **ROB entry readability invariant (C2-reduced):** ROB entries in the replay/fallback walk range remain readable until the walk completes. The ROB squash walk (tail removal) must not deallocate entries that Rename has not yet read. Two acceptable implementations:
> (a) ROB stalls its squash walk when Rename's walk stalls (e.g., on `cmt_fip_full` for Phase 3).
> (b) ROB provides walk data combinationally at squash initiation (latched in a buffer), decoupling ROB deallocation from Rename consumption.
> Phase 2 (forward replay) is bounded by the checkpoint interval, making (a) trivially tractable.

### 3.10 `freeingInProgress` Drain

**FIP drain condition (ADR 0002: strict priority, NO reservation):** The FIP FIFO is drained whenever it is non-empty, with strict priority:
- During `Running`: commit-time frees occupy the `N_free` FreeList ports first; FIP drain fills leftover slots. **There is NO `MaxDestRegs` minimum reservation** (ADR 0002 rejected it; the earlier imperative in this section is superseded). FIP cannot starve: commit frees are bounded by `commitWidth × MaxDestRegs ≤ N_free` per cycle, so at least one lane is available whenever FIP is non-empty and commit frees do not fill the port.
- During `ROBSquashing`: commit-time frees are zero (commit stalled), so the **full `N_free` bandwidth** is available for FIP drain. Drain proceeds at `N_free` slots per cycle.
- `cmt_fip_full` back-pressure (ADR 0002) remains as a safety net.

With forward-replay recovery (per ADR 0005), FIP is only populated by Phase 3 (free collection); the common path (Phase 2 forward replay) does not push FIP entries. **Population amendment (F3 held-free, RULED 2026-11-25 — REQUIRED FOR LSQ V2):** the FIFO also accepts the LSQ dest-release pushes of §1.5 — one register per NC SC verdict whose destination release was held — entering the tail through Commit's pending-release holding; **and the §3.11 interrupt take's head reclaim (§1.5's third population source, RULED (a) 2026-11-25)** — the interrupted head's allocated new destination registers, pushed by Commit itself at the take; **and the §3.4 step-3 U-012 skipped-tail push (§1.5's fourth population source, F7 fix 2026-11-25)** — the truncating head's skipped tail destinations, pushed by Commit itself at the truncation; **and the §3.6 fault retire's destination accounting (§1.5's fifth population source, RULED (a) 2026-11-26)** — the faulting head's displaced old registers (commit arm) and unwritten new registers (reclaim arm), pushed by Commit itself at the fault retire. 'only populated by Phase 3' scopes the Rename-walk sources. The drain discipline above is source-blind, and the conservation invariant below covers all five sources.

**FIP carried across superseding squashes (M-C revision, plan-set 2026-09-07):** When a new squash is initiated (trap, `squashAfter`, IEW), `fip_fifo[tid]` is **not** cleared. The FIFO is carried across squash initiations and drained by the streaming drain above plus `cmt_fip_full` back-pressure. Rationale: each FIP entry is a dead-instruction destination whose ROB entry was already marked `reclaimed=True` at walk beat-production (ROB rev 6i), so the restarted walk never re-emits it — a clear at that point discards not-yet-drained entries and strands their `newPhysReg`s (Int free-list depletion → rename starvation → fetch freeze; rv64ua-v-lrsc timeout). Conservation invariant: **every physical-register allocation is freed exactly once; nothing is discarded in transit.** The model does **not** assert at the squash re-initiation sites — a non-empty ring carried across a squash is legitimate behaviour (entries pushed at cycle T drain at T+1), and a point-in-time empty check there fires falsely. The asserts live at the **real discard sites** where an entry can genuinely be lost: (1) at the FIP push site, the ring must never be full when a push is accepted (`count < fip_fifo_depth` — `cmt_fip_full` back-pressure makes overflow unreachable, so reaching it means a squashed dest was dropped); (2) at the FIP drain, capping at the `cmt_fl_free_req_*` write port must never drop a commit-time free or pop-and-lose a ring entry (entries that could not be placed stay queued in the ring).

### 3.11 Interrupt Handling (core-owned — plan-set 2026-08-25 P-A/G-A)

Take/capture flow (ruled): **capture latch → `bc_interrupt_pending` (fetch-side TrapPending stall → ROB drain) → take gate at the ROB head → recompute eligibility → head-time dict via `trap_write` → `_redirect` → `trap_pc` → retire head (latching its squash anchor), schedule `trapSquash`, clear latch.** Decision-2 ordering preserved: the take happens at the ROB head, after the MIE-enabling write has retired.

```
# capture (every cycle): core computes eligibility from committed CSRs
#   eligible = mip & mie, gated by mstatus.MIE/SIE, mideleg, priv;
#   cause pick: MEI > MSI > MTI > SEI > SSI > STI > LCOFI
if eligible_cause(tid) and interrupt[tid] latch empty:
    interrupt[tid] = FaultInfo(bit63 | cause)        # one in-flight per thread

# take (at the ROB head, before commitHead):
if interrupt[tid].valid and canHandleInterrupts[tid]
        and rob_retire_count == 0 and !iew_has_stores_to_wb[tid] and !committedStores[tid]:
    noSquashFromTC[tid] = 1
    dict = _build_head_trap_dict(tid, interrupt[tid], head.robhi_pc)   # §3.6 generator
    trap_write(tid, dict)                              # no cpu_trap, no TB mutation
    trap_pc[tid] = dict._redirect                      # core-owned entry PC
    retire the interrupted head (count=1, no commit accounting)
    latch take_squash_anchor_rob_idx[tid] = head entry's rob_idx   # squash anchor — RULED 2026-11-26 (note below)
    latch take_squash_vsq_snap[tid] = post_commit_vsq_snap[tid]    # range start: the head's pre-dispatch frontier (§3.7 include case at the head)
    latch take_squash_lq_snap[tid] = post_commit_lq_snap[tid]      # boundary_prev is True by construction for the latched pair
    if head entry's fs_idx valid: fault_state_free(tid, fs_idx)   # Parent W46 — REQUIRED FOR LSQ V2 (note below)
    for each dest d with head entry's allocated_new[d]:            # dest reclaim — RULED (a) 2026-11-25 (note below)
        push head entry's phys_dest_reg[d] into fip_fifo[tid]      # §1.5 third population source; drains per §3.10
    bc_clear_interrupt[tid] = 1                        # ack + clear the latch
    generateTrapEvent(tid)                             # trapCount = trapLatency
    trapPending[tid] = 1
    commitStatus[tid] = TrapPending
    break
```

> **Fault-record free at the interrupt take — REQUIRED FOR LSQ V2 (ADR 0043; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2b W46):** when the head retired by the take is a vector load whose ROB entry carries a valid `fs_idx`, the take fires `fault_state_free(tid, fs_idx)` (Parent W46) at the retire, the index read off the head entry — the free of the MergeBuffer fault record (LSQv2 MergeBuffer §2) on this exit (Neon F8 fix, 2026-11-25). The take retires the head with no commit accounting, so the §3.4 step-12 fire never sees it, and the trap boundary (`head − 1`) excludes the head from the ROB squash walk — this fire is the record's only free on this path, disjoint from the retire-batch, walk, and §3.6 fault-retire fires, so each record still frees exactly once; every other head carries `fs_idx` invalid and fires nothing. The destination-register accounting flagged below was a separate item when this note landed; it is closed by the (a) ruling of 2026-11-25 stated below — the dispositions are disjoint (this fire frees the fault record; the take's FIP push reclaims the destination registers) and both fire at the same take, each exactly once. This note is the Commit-side statement of the requirement — it mirrors the LSQ-side edge and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.

The gem5 `cpu->instList.empty()` all-threads quiesce guard is **superseded** by the take-at-ROB-head model: `bc_interrupt_pending` stalls fetch first (draining in-flight work), and the take is precise at the head boundary — the interrupted instruction's younger work dies in the trap squash.

> **Async-fault IRQs (RULED 2026-11-26).** An interrupt raised by the external async fault recorder (LSQv2 Block §3.8) is an ordinary platform interrupt for this section: it enters the same capture, is taken at the ROB head by the same take, and its handler identifies the fault by reading the external record. No cause is assigned here — the cause the platform presents the recorder's IRQ under is platform integration, outside this spec.

`bc_interrupt_pending[tid]` is driven by the captured interrupt unless `drainImminent` is set.

**RESOLVED (RULED (a), 2026-11-25 — squash-like reclaim):** the interrupted head's destination registers are reclaimed at the take itself. For each destination `d` with the head entry's `allocated_new[d]` set, the take pushes the head entry's `phys_dest_reg[d]` into the thread's `freeingInProgress` FIFO (§1.5's third population source), draining to the FreeList by the ordinary §3.10 path — the disposition a squashed instruction's new registers receive, which is what these are: speculative allocations of an instruction that will be re-fetched after the handler and renamed fresh. **Invariants:** (i) the old physical register is never displaced — the take performs no RenameMap architectural update for the head (as it never has), so the architectural map names the old register throughout; and the head's speculative rename cannot survive to name the pushed registers either — the head is retired before the trap squash's walk runs, the walk's membership is strictly younger over live entries (ROB §3.6.2), and on the trap path Rename restores the speculative map from the architectural map (§1.6, `bc_trap_squash`), which never took the head's rename — so after the take nothing names the pushed registers, which is what makes the push a reclaim and not a double-free. (ii) The reclaim is disjoint from this section's `fault_state_free` fire (a MergeBuffer fault record vs. physical registers; both fire at the take, each exactly once) and from §3.4 step 3, which never sees this head. **Contrast with §3.6:** a faulting head's destinations are settled per destination by write state (RULED (a), 2026-11-26): a destination the writeback path wrote into takes the trap-entry commit of ADR 0043 §20 G-49, because its partial result is architectural state the resume reads, and only an unwritten destination takes the reclaim. The interrupted head produced no result the resume consumes (a head that had already executed has its result discarded and recomputed on re-execution), so ALL of its destinations take the squash-like reclaim instead. The two sections' accountings differ by design — §3.6's commit arm has no counterpart here — and neither substitutes for the other. (Review C1, interrupt variant — closed; the rejected arm was commit-per-G-49.)

> **Squash anchor at the interrupt take — REQUIRED FOR LSQ V2 (ADR 0043; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §3.2):** the take latches the interrupted head's squash boundary at the take itself (§2.1): `take_squash_anchor_rob_idx[tid]` holds the head's ROB slot with the pair's `rob_squash_boundary_prev` True by construction, and `take_squash_vsq_snap[tid]` / `take_squash_lq_snap[tid]` hold the range start sampled from the post-commit snap registers at the take — the §3.7 include-case start for an anchor that IS the ROB head, i.e. the head's pre-dispatch frontier. The trap squash the take schedules drives the latched pair and range start (§3.7) — never a boundary derived from the post-retire ROB state, whose head is the successor: a pair derived there anchors the fan-out's range on the successor and strands the retired head's queue entries one position outside it. With the latched anchor, the parent's squash fan-out (Parent §3.2 orders 2/3) starts its cancel range at the head's pre-dispatch frontier and cancels the head's own VSQ/PSQ entries — and its LRQ entries, for a load head — exactly once, the credit returned by the ordinary cancel-return arithmetic at the free edge; `commit_stores` is NOT fired for the head (traps have no memory effect), exactly as for the §3.6 fault carrier. The ROB walk is unaffected: the head's slot is already retired, and the walk's membership over live entries strictly younger proceeds as today. The release is disjoint from this section's other two per-head dispositions — the `fault_state_free` fire above (the MergeBuffer fault record) and the dest reclaim below it (the destination registers): three holdings, three releases, each exactly once, mirroring the fault retire's composition. No head class needs a disposition of its own here. An NC LR head needs none in particular: under the commit gate (LoadUnit §3.9, RULED 2026-11-26) an NC LR at a take is necessarily unexecuted — an executed one has committed and left the ROB — so its exclusive-in-flight flag is not set, no registration exists to strand, and its queue entries cancel with the anchored range like any load head's. This note is the Commit-side statement of the requirement — it mirrors the LSQ-side mechanism and adds no semantics — landed 2026-11-26 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.

### 3.12 Drain Handling

When `cpu_drain_req` is asserted, `drainPending` is set. During `commitInsts()`, a drain boundary is recognized only when `pc[tid]` is at a micro-op boundary (`microPC() == 0`), there is no pending interrupt, and there is no pending trap (`!trapPending[tid]`). At that boundary `squashAfter(tid, head_inst)` is invoked, `cpu_commitDrained(tid)` is signaled, and `drainImminent` is set. `drainImminent` suppresses further interrupt handling; `cpu_drain_resume` clears both `drainPending` and `drainImminent`. **OPEN (CL gap, Known Gap #3):** the drain interface (`cpu_drain_req`/`cpu_drain_resume`) is not wired in the current CL — state exists, undriven.

---

## 4. Timing

### 4.1 Per-Cycle Phase Ordering

| Phase | Action | Timing |
|-------|--------|--------|
| 0 | Interrupt propagation, drain flag sampling | Combinational |
| 1 | Continue existing ROB squash walks (check `rob_squash_done`), then initiate new squashes (trap > squashAfter > IEW priority) | Combinational / registered state |
| 2 | `commitInsts()` loop: ROB head read, eligibility, commit | Combinational cascade within cycle |
| 3 | `freeingInProgress` drain to FreeList | Combinational request, registered accept |
| 4 | Backward bus broadcast, clear per-cycle flags | Combinational |

### 4.2 Key Latencies

| Event | Latency | Notes |
|-------|---------|-------|
| IEW squash → backward bus | 1 cycle | `iew_to_commit` register + combinational broadcast |
| Trap detection → backward bus squash | `trapLatency + 1` cycles | Cycle N: fault detected at ROB head, `generateTrapEvent` scheduled (`trapCount = trapLatency`, m3); cycle N+`trapLatency`: `processTrapEvent` sets `trapSquash`; cycle N+`trapLatency+1`: `squashFromTrap` → backward bus. *(OPEN: the CL's countdown-boundary accounting deviates from this table for `trapLatency > 1`, and its `trapLatency ≤ 1` fast path fires at N+1 — cycle-exact alignment not verified.)* |
| `squashAfter` detection → backward bus | 2 cycles | Phase 1 commit + Phase 2 squash |
| WB writes fault → fault visible at ROB head | 1 cycle (default) | Via `wb_rob_update_fault` (not `iew_to_commit`) |
| Commit-time free → available to Rename | 1 cycle | FreeList registered accept |
| Normal batch commit | 1 cycle | Up to `commitWidth` contiguous same-BB entries retire per cycle (HD-1/HD-4); head-time actions (trap/MCE/interrupt/non-spec) 1 per cycle |

---

## 5. Major Data Flows

### 5.1 Normal Commit Flow

```
ROB head → rob_head_ready
    → commitHead()
        → cmt_map_set_*   → RenameMap (architectural map update)
        → cmt_fl_free_*   → FreeList (prevPhysReg reclaim)
        → rob_retire_*    → ROB head advance
        → bc_done_seqnum  → Fetch/BAC, IEW, Rename
```

### 5.2 IEW-Originated Squash Flow

```
IEW detects mispredict / memory violation
    → ic_squash captured at IEW→Commit register (1 cycle)
    → Commit reads ic_squash, runs the SRE cancel test (rob_sre_query[sre_id])
    → rob_squash_req + rob_squash_seqnum → ROB
    → rob_find_req → rob_find_inst → bc_squash_inst
    → bc_squash, bc_rob_squashing, bc_commit_pc, bc_mispredict_inst → backward bus
    → fip_fifo carried across the squash (no clear; §3.10)
    → Fetch/BAC redirect, Rename/IEW flush
```

### 5.3 Trap Flow

```
Fault written to ROB head by WB (1 cycle)
    → Commit reads faulting head
    → cpu_trap() updates ISA state
    → generateTrapEvent(): trapInFlight, trapPending, trapCount = trapLatency
    → wait trapLatency cycles (countdown)
    → processTrapEvent(): trapSquash set
    → next cycle: squashAll() → backward bus squash
```

### 5.4 `squashAfter` / Drain Flow

```
SerializeAfter or drain boundary at ROB head
    → commit instruction normally
    → SquashAfterPending, buffer seqNum/PC
    → next cycle: squashFromSquashAfter()
    → squashAll() with bc_squash_inst valid
    → fip_fifo carried (no clear; §3.10)
    → ROBSquashing until rob_squash_done
```

---

## 6. Control FSM

### 6.1 Per-Thread States

| State | Description |
|-------|-------------|
| `Running` | Normal commit operation. Merged with gem5's `Idle` for hardware. |
| `ROBSquashing` | ROB is walking and removing younger instructions. No commits. |
| `TrapPending` | Trap event scheduled; waiting for `trapLatency` countdown. |
| `SquashAfterPending` | Phase 1 of `squashAfter`; instruction committed, squash deferred. |

### 6.2 State Transitions

| From | To | Condition |
|------|----|-----------|
| `Running` | `ROBSquashing` | IEW squash, trap squash, or `squashFromSquashAfter` |
| `Running` | `TrapPending` | Fault handled at ROB head |
| `Running` | `SquashAfterPending` | `squashAfter()` called during `commitInsts()` |
| `SquashAfterPending` | `ROBSquashing` | Start of next cycle (`squashFromSquashAfter`) |
| `TrapPending` | `ROBSquashing` | `processTrapEvent` fires (`trapSquash` set) |
| `ROBSquashing` | `Running` | `rob_squash_done[tid]` asserted |

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `commitWidth` | 8 | Max instructions committed per cycle per thread — **configurable** (ADR §20 G-57); the batch loop's bound (HD-1: full width, no artificial sub-width constant) |
| `MaxWidth` | 8 | Max pipeline width (`commitWidth ≤ MaxWidth`) |
| `MaxThreads` | — | Max hardware threads |
| `ROBSize` | 256 | Total ROB entries (ROB spec §7); per-thread capacity = `ROBSize` / `numActiveThreads` under the stated Partitioned policy (2026-11-24 static-partition conformance) |
| `MaxDestRegs` | — | Max destination registers per instruction |
| `CommitPolicy` | RoundRobin | Arbitration policy (`OldestReady` removed per 2026-09-25 ruling — ADR 0008) |
| `trapLatency` | ISA-dependent | Cycles from trap event to `processTrapEvent` |
| `syscallRetryLatency` | 10000 | Latency for `SyscallRetryFault` (CPU-sourced, not a Commit-local constant) |
| `iewToCommitDelay` | 1 | IEW→Commit forward bus latency |
| `SquashWidth` | `min(MaxWidth, 8)` | ROB entries processed per cycle during squash walk |

---

## 8. Reset and Initialization

| State | Reset Value |
|-------|-------------|
| `commitStatus[tid]` | `Running` |
| `pc[tid]` | ISA reset PC |
| `lastCommitedSeqNum[tid]` | 0 |
| `trapInFlight[tid]` | 0 |
| `trapPending[tid]` | 0 |
| `trapCount[tid]` | 0 |
| `trapSquash[tid]` | 0 |
| `committedStores[tid]` | 0 |
| `checkEmptyROB[tid]` | 0 |
| `hasStoresToWB_prev[tid]` | 0 |
| `squashAfterSeqNum[tid]` | 0 |
| `squashAfterPC[tid]` | 0 |
| `noSquashFromTC[tid]` | 0 |
| `tcSquash[tid]` | 0 (retained for documentation; never set) |
| `drainPending` / `drainImminent` | 0 |
| `interrupt[tid]` | NoFault |
| `canHandleInterrupts[tid]` | 1 |
| `avoidQuiesceLiveLock[tid]` | 0 |
| `fip_fifo[tid]` | empty |

On `startupStage()`, Commit broadcasts initial ROB state: `bc_free_rob_entries`, `bc_used_rob = 1`, `bc_rob_empty = 1` for all threads.
