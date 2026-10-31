# O3 Control Subsystem — Domain Context

## Glossary

### Component Roles

- **ROBCL**: Reorder Buffer. Per-thread circular SRAM ring buffer tracking all in-flight instructions in program order. Accepts inserts from Rename, WB updates from execution, and commit/squash commands from Commit. Drives squash recovery walks for Rename.
- **CommitCL**: Commit stage. Retires instructions from the ROB head in program order. Handles normal retirement, squashed-head drain, non-speculative instruction scheduling, fault/trap processing, squash initiation (IEW-originated, trap-originated, TC-originated, squashAfter), interrupt handling, SMT thread arbitration, and FIP (freeingInProgress) register reclamation.
- **RenameCL**: Rename stage. Receives decoded instructions from Decode, renames architectural registers to physical registers, and forwards renamed instructions to IEW. Handles squash recovery, serialization stalls, and block/unblock flow control with skid buffering.
- **RenameMapCL**: Rename Map Table. Per-thread architectural-to-physical register mapping. Maintains a speculative map (updated on every rename and squash recovery) and an architectural (commit) map (updated only at retirement). Used by Rename (lookup + rename) and Commit (setEntry).
- **FreeListCL**: Free List. Manages the pool of available physical registers for each renameable register class (Int, Float, Vec, VecElem, VecPred, Mat, CC). Supports allocation (from Rename), reclamation (from Commit), and checkpoint save/restore.
- **O3ControlCL**: Orchestrator component that wires Rename, Commit, RenameMap, FreeList, and ROB together. Manages the backward control bus, squash walk bridge, and inter-component interface connections.

### State Update Patterns

- **Pure Pending-Process Pattern (used by ROBCL)**: `@update_ff` directly applies pending operations to `state_*`. `@update_once` only copies `state_*` → `next_*` (for compatibility with the 5-layer convention). The `next_*` variables are consumed by `@update_ff` but the real mutation logic lives in `@update_ff` itself, not `@update_once`. This gives 1-cycle latency for all operations (insert, retire, WB update, squash) at the cost of breaking the strict "Layer 4 processes, Layer 5 commits" pattern.

- **Next-State Pattern (used by CommitCL, RenameCL)**: `@update_once` copies `state_*` → `next_*`, processes pending operations, writes results to `next_*`, and makes CallerIfcCL calls. `@update_ff` then commits `next_*` → `state_*`. All accessors read `next_*` (not `state_*`) to provide 1-cycle visibility. This is the canonical 5-layer pattern.

- **Pure Passive Pattern (used by FreeListCL, RenameMapCL)**: Only CalleeIfcCL methods (Layer 1) + `@update_ff` (Layer 5). No `@update_once`, no `CallerIfcCL`. These are passive storage components that respond combinationally to requests and buffer operations in `pending_*` for `@update_ff` to apply.

### Key Design Decisions

- **WB → commit eligibility latency**: 1 cycle (not 0-cycle same-cycle as ROB spec Section 4.1 suggests). The ROB applies WB updates in `@update_ff`, so `can_commit` is visible to Commit reads in the next cycle. This matches Commit_Block_Spec 4.2 "1 cycle default" and is a conscious simplification from two-phase SRAM timing.

- **Commit throughput**: N-wide batch per cycle per thread (plan-set 2026-09-26 Rev 3, HD-1…HD-8). Up to `commitWidth=8` contiguous same-BB head entries retire per cycle; head-time actions (trap/MCE/interrupt/non-spec) remain 1 per cycle. ~~The `commitInsts()` loop processes a single instruction per thread per cycle.~~ **[SUPERSEDED 2026-09-28 by the multi-normal-commit ruling.]**

- **squashAfter SerializeAfter proxy**: The `head.robhi_is_store` flag is used as a proxy for `serialize_after` in squashAfter Phase 1 detection (Commit_Block_Spec Section 3.8). A full implementation would use a dedicated `serialize_after` field in the ROB entry.

- **Rename sub-component hierarchy**: RenameCL instantiates RenameMapCL as an internal sub-component; RenameMapCL in turn instantiates FreeListCL. This encapsulation means RenameCL exposes RenameMap and FreeList operations through its own CalleeIfcCL/CallerIfcCL ports (e.g., `sb_query`, `sb_unset`, `rob_insert`), not through sub-component port exposure.

- **Rename intra-bundle bypass**: RenameMapCL uses an explicit bypass write buffer (`_pending_bypass_*`) to provide same-cycle read-after-write visibility within a rename bundle. Instruction i+1's source lookup sees instruction i's dest rename in the same cycle, without going through the registered spec_map.

- **Rename combined rename_bundle method**: Source and destination renaming for an entire bundle (MaxWidth instructions) is handled by a single `rename_bundle` CalleeIfcCL call that processes instructions in order (source-before-dest per instruction), allocating physical registers from FreeList and updating the bypass buffer.

- **Rename squash walk**: Push model — ROB pushes walked entries to Rename via the `rob_squash_walk` CalleeIfcCL. Rename does not initiate or poll the walk; it processes entries as they arrive.

### O3C Review Resolutions (2026-06-25)

Resolved during the O3 Control CL spec review (5 block specs: Commit, FreeList, ROB, RenameMap, Rename). See `adr/0001`–`adr/0004` for hard-to-reverse decisions and `2026-06-25-o3c-review-resolutions.md` for the full spec-change inventory.

#### Ownership & Signal Sources
- **`youngestSeqNum` ownership**: ROB owns `rob_youngest_seqnum[MaxThreads]` (single source of truth). Commit consumes it as an input (§1.2). The gem5 C++ has Commit owning it (because gem5's `getInsts()` is in Commit), but the CL model moves `getInsts()` out of Commit (direct Rename→ROB insert), so the ROB is the natural owner. Commit §2.1 `youngestSeqNum[tid]` row removed. See ADR 0001. **Since the IEW-squash guard was re-keyed onto the SRE cancel test (ADR 0042, 2026-09-26), Commit reads `rob_youngest_seqnum` only as a raising checker — the functional age guard indexes the request's `sre_id` in the ROB's SRE list via `rob_sre_query`.**
- **`bc_used_rob` source**: Sourced from `rob_entries_changed[MaxThreads]` (ROB input). Commit's internal `changedROBNumEntries[tid]` is removed (gem5 artifact that becomes incomplete when `getInsts()` moves out of Commit).
- **`bc_done_seqnum` consumers**: Broadcast to Fetch/BAC (redirect), IEW (store-commit trigger: advancement past a store's seqNum permits LSQ store writeback to memory), and Rename (history reclamation / checkpoint trimming).
- **FIP clear-on-abort**: Commit autonomously clears `fip_fifo[tid]` when it initiates a superseding squash (Commit-owned buffer; Rename cannot clear it). Rename §3.8 updated to remove the "clear `freeingInProgress`" instruction; cross-references Commit §3.10.

#### FIP Buffer & Walk Back-pressure
- **FIP drain policy**: Strict priority — commit-time frees consume all `N_free` FreeList write slots; FIP drain fills leftover. FIP cannot starve (commit bounded by `commitWidth × MaxDestRegs`/cycle). Commit §3.10's imperative `MaxDestRegs` reservation is removed (downgraded to advisory). See ADR 0002.
- **FIP buffer sizing**: `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure). Smaller than the previous `ROBSize × MaxDestRegs`. Commit §2.3 updated. See ADR 0002.
- **Walk back-pressure**: `cmt_fip_full` (Commit → Rename) asserted when FIP FIFO cannot accept new entries. ROB §1.4 "must accept every beat" qualified with "unless `cmt_fip_full` is asserted." See ADR 0002.

#### Checkpoint Conventions
- **Checkpoint signal naming**: `_ckpt_` infix + `_done` verb across FreeList, RenameMap, Rename (matches gem5 ref + FreeList). RenameMap/Rename `rmap_checkpoint_*` → `rmap_ckpt_*`; `_save_ack` → `_save_done`; `_restore_ack` → `_restore_done`. FreeList unchanged.
- **Checkpoint slot ID width**: `ceil(log2(NumCheckpoints))` (3 bits for N=8). Parameter name `NumCheckpoints` (rename `MaxCheckpoints` → `NumCheckpoints` in RenameMap/Rename). Drops the undefined `+1` sentinel.
- **Checkpoint storage ownership**: Each block owns its own checkpoint state — FreeList stores `ckpt_head/tail/count`; RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid`. Addressed by a common slot ID asserted atomically by Rename. RenameMap §3.4 `ckpt_freeList_head/tail/count` rows removed (duplicate).
- **Checkpoint save atomicity**: Registered 1-cycle FreeList save (matches RenameMap registered save). Rename is stalled during the save cycle so both observe identical state. See ADR 0003.
- **Checkpoint restore timing**: N+1 (1-cycle registered restore). Spec aligned to impl (Known Gap #21 resolved). Symmetric with the registered save decision.
- **Checkpoint save trigger conditions**: ~~Deferred to RTL — CL model does not initiate checkpoints (Known Gap #17).~~ **[SUPERSEDED 2026-06-28 per ADR 0005]**: Checkpoints are MANDATORY for ALL ROB sizes. Rename initiates checkpoint saves on 4 trigger conditions (conditional branch with confidence gating, indirect branch, interval counter, serialization point). Forward replay is the only recovery path. See ADR 0005.

#### Spec-vs-Impl Alignments
- **ROB WB→commit latency**: 1-cycle (Pure Pending-Process Pattern). ROB spec §4.1 aligned to impl (already recorded in "Key Design Decisions" above). See ADR 0004.
- **FreeList reset `tail[c]`**: `NumPhysRegs[c]` (matches write-then-advance push convention). Spec §4.5 fixed; impl also needs fix from `tail=0` to `NumPhysRegs[c]` (Known Gap #20 resolved).
- **`fl_alloc_empty/count` width**: 8 bits / `NumRegClasses` (Misc slot 7 always-zero/always-false). Matches gem5 + Rename spec. FreeList spec §2.2 updated; Known Gap #19 (impl accessor-only) tracked separately.

#### Cross-Block Signal Additions
- **Missing ROB→Commit signals**: Added to Commit §1.2 — `rob_head_valid_per_thread[MaxThreads]`, `rob_head_ready_per_thread[MaxThreads]`, `rob_can_commit`, `rob_retire_count_actual`, `rob_entries_changed[MaxThreads]`, `rob_youngest_seqnum[MaxThreads]`, `rob_clear_can_commit_seqnum`. Aligns with ROB §1.6 and O3_Control §2.4.
- **`cmt_fip_full`**: Added to Commit §1.5 (Commit → Rename output). Matches Rename §1.8.
- **`rmap_set_thread`**: Added to RenameMap §2.1 request table. Matches Rename §1.3.
- **`rmap_bypass_stall` + `rmap_free_entries`**: Added to Rename §1.3 consumed signals. Matches RenameMap §2.1.
- **`N_squash` definition**: Fixed in Rename §1.3 to `RmapSquashWidth × MaxDestRegs` (was `SquashWidth × MaxDestRegs`). The `rob_squash_walk_*` signals use a separate `N_walk = SquashWidth × MaxDestRegs`.
- **`rob_is_full`/`rob_is_empty` width**: Per-thread vector `[MaxThreads]` in ROB (matches O3_Control §2.4 + Commit §1.2); scalar projection `rob_is_full[rob_insert_thread]` documented in Rename §1.6.

### O3C Round-2 Review Resolutions (2026-06-28)

Resolved during the O3 Control CL spec round-2 review (5 block specs: Commit, FreeList, ROB, RenameMap, Rename). See `adr/0005` for the pivotal hard-to-reverse decision (checkpoint mandate + forward replay) and `2026-06-28-o3c2-review-resolutions.md` for the full spec-change inventory. Sub-agent responses at `docs/reviews/o3c2_response/`.

#### Architectural Reversal (ADR 0005)
- **Checkpoints MANDATORY for ALL ROB sizes**: Reverses round-1's "deferred to RTL" (Known Gap #17). Forward replay is the ONLY recovery path (no backward-undo fallback). The interval-counter safety net guarantees CAM never misses (`SquashCheckpointInterval ≤ ROBSize`).
- **`prev_phys_reg` removed from ROB entry**: Replaced by 1-bit `allocated_new[MaxDestRegs]` flag per entry. Commit derives `prevPhysReg` from `arch_map[arch]` via M6 Option B (write-with-acknowledgment returning `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]`).
- **Forward replay (3-phase)**: Phase 1 checkpoint restore (atomic with FreeList) → Phase 2 forward replay of survivors (`ckpt_seqNum < seqNum <= SQ`, oldest→youngest, `setEntry(arch, newPhysReg)`) → Phase 3 free collection (`seqNum > SQ`, push `newPhysReg` to FIP, mark `is_squashed=1`, `scoreboard.setReg`).
- **`fe_branch_confidence_high[MaxThreads]`**: New point-to-point Frontend→Rename signal. Skip-on-high polarity (deviates from gem5 ref `SkipLowConfidence`). Gates conditional-branch checkpoint saves.
- **Two walks SIMULTANEOUS at CL**: Phase 2 + Phase 3 proceed simultaneously (Pure Pending-Process Pattern — no port constraint at CL). RTL port-budget choice deferred to RTL derivation.
- **Checkpoint slot allocation**: Circular-next-free (replaces oldest-eviction). Pairs with invalidation-after-restore (LIFO for nested mispredict recovery).
- **Checkpoint capture timing**: Pre-rename (ADR 0003-aligned). `ckpt_seqNum = trigger.seqNum`, state captured BEFORE trigger's dest regs renamed.
- **Checkpoint save triggers (4 conditions)**: (1) conditional branch — skip if `fe_branch_confidence_high`; (2) indirect branch — always; (3) interval counter reaches `SquashCheckpointInterval` — always (safety net); (4) serialization point — always.
- **Scoreboard ownership**: Rename-owned during Phase 3 (reject review's M5 IEW-ownership proposal). `scoreboard.setReg(newPhysReg)` stays with Rename (matches gem5 `rename.cc:976`). Phase 2 does NOT touch scoreboard.
- **FIP buffer sizing**: Keep ADR 0002 (`2 × SquashWidth × MaxDestRegs` + `cmt_fip_full` backpressure). §6.4 reconciled.
- **FIP drain during `ROBSquashing`**: Full `N_free` bandwidth available (commit frees are zero during squash). With forward replay, FIP is only populated by Phase 3.

#### Bug Fixes (all VALID → ACCEPT)
- **Commit**: M3 (`noCapableFU` MCE → fault path), M4 (trap state cleanup: clear `trapPending`/`trapInFlight`/`trapSquash`/`noSquashFromTC`/`bc_trap_pending`), m3 (`trapCount = trapLatency` not `trapLatency - 1`), m1/m2/m5/m6.
- **FreeList**: C1 (count double-write — restructure §4.1/§4.2 into single unified commit loop with `count[c] = prev_count + pushes − pops`), C2 (FIP depth contradiction — reconcile §6.4 with ADR 0002).
- **ROB**: C1 (missing `walk_in_progress` state — split into `replay_walk_in_progress` + `free_walk_in_progress`), M2/M3/M6/m1-m8.
- **RenameMap**: M1 (CAM lookup), M2 (`ckpt_tid` essential for SMT), M3/M4/M6/M7/M8/m1-m8.
- **Rename**: M1 (`rmap_bypass_stall` pre-loop check), m1-m12 (FSM transitions, `resumeSerialize` seqNum check, `SerializeStall → Unblocking`, shadow counters, `wroteToTimeBuffer`, slot allocation, etc.).

#### M6 Arch-Map Read Port (Option B)
- **Write-with-acknowledgment**: Commit sends `cmt_map_set_req` with `arch_reg + new_phys_reg`; RenameMap returns `cmt_map_set_ack` (1-bit bundle ack) + `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` (per-slot data vector). Single transaction, no dedicated read port, shorter critical path.

### SMT Sharing Policies

- **Dynamic** (default, `robPolicy = "Dynamic"`): All threads share the full ROB capacity. `maxEntries[tid] = ROBSize`. Free entries = `ROBSize - sum(count)`. Round-robin same-cycle arbitration with empty-thread priority (Spec Section 2.3).

- **Partitioned**: Per-thread fixed slices. `maxEntries[tid] = ceil(ROBSize / numThreads)`. Physical SRAM index = `base[tid] + ptr`. Free entries = `maxEntries[tid] - count[tid]`.

- **Threshold**: Per-thread soft cap. `maxEntries[tid] = smtROBThreshold`. Same SRAM addressing as Partitioned.

### Rename FSM States

| State | Encoding | Description |
|-------|----------|-------------|
| `Idle` | 0 | No instructions available |
| `Running` | 1 | Normal rename |
| `Blocked` | 2 | Structural hazard (FreeList empty, ROB/IQ/LSQ full) |
| `Unblocking` | 3 | Draining skid buffer after block clears |
| `SerializeStall` | 4 | Waiting for ROB drain (SerializeBefore) |
| `Squashing` | 5 | ROB walk in progress |

### Commit FSM States

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal commit operation |
| `ROBSquashing` | 1 | ROB is walking and removing younger instructions; no commits |
| `TrapPending` | 2 | Trap event scheduled; waiting for `trapLatency` to expire |
| `SquashAfterPending` | 3 | Phase 1 of `squashAfter`; instruction committed, squash deferred |

### Commit Arbitration Policies

- **RoundRobin + inline backfill** (ADR 0008, ruling D2 2026-09-25): rotating priority; while commit slots remain and the selected thread's head is not ready (or absent), advance the RR pointer to the next Running thread inline and keep filling. No age comparison, no seqnum read.
- ~~**OldestReady**~~: **REMOVED** (superseded by the 2026-09-25 user ruling; it read the 48-bit seqnum functionally).

### Register Classes Managed

| Index | Class | Managed by FreeList | Managed by RenameMap |
|-------|-------|---------------------|----------------------|
| 0 | `IntRegClass` | Yes | Yes |
| 1 | `FloatRegClass` | Yes | Yes |
| 2 | `VecRegClass` | Yes | Yes |
| 3 | `VecElemClass` | Yes | Yes |
| 4 | `VecPredRegClass` | Yes | Yes |
| 5 | `MatRegClass` | Yes | Yes |
| 6 | `CCRegClass` | Yes (may be 0 regs) | Yes |
| 7 | `MiscRegClass` | No | No (identity mapping) |

---

## Completed Work

### ROB Block (ROBCL)

- **Interface ports**: 4 CalleeIfcCL (rob_insert, rob_commit, rob_wb_update, rob_squash_walk)
- **Insert (Spec 3.1)**: Combinational ack, registered state update, entries_changed pulse, youngest_seqnum tracking, per-SMT-policy full check
- **Head Read (Spec 3.2)**: Combinational head_inst/head_valid/head_ready, per-thread signals
- **Retire (Spec 3.2)**: Single/multi retirement, squashed drain without effect, entries_changed pulse
- **WB Update (Spec 3.3)**: set_completed/set_can_commit/fault storage, discard-on-squashed, misc_reg_val storage
- **Clear CanCommit (Spec 3.4)**: Clear on head entry, WB can re-assert
- **Squash (Spec 3.5)**: Empty-ROB fast path, multi-cycle invalidation walk, done_signal, restart-on-new-squash, pointer/count unchanged during squash
- **Squash Recovery Walk (Spec 3.6)**: Youngest-to-oldest streaming, done with last beat, abort on superseding walk, arch_reg/prev_phys_reg/new_phys_reg fields
- **Find by SeqNum (Spec 3.7)**: Linear scan from head
- **Free-Entry Query (Spec 3.8)**: Per-policy computation, per-thread arrays
- **SMT (Spec 2.3)**: Dynamic/Partitioned/Threshold policies, per-thread addressing

### Commit Block (CommitCL)

- **Interface ports**: 4 CalleeIfcCL (iew_from, rob_resp, fip_write, backward_ctrl_in), 4 CallerIfcCL (rob_req, cmt_rmap_req, cmt_fl_req, cpu_trap)
- **Normal commit (Spec 3.4)**: RenameMap update, FreeList reclamation, ROB retire, done_seqnum broadcast, committed_stores flag
- **Squashed head drain (Spec 3.2 step 6)**: Silently retire without architectural effect
- **Non-speculative (Spec 3.5)**: bc_non_spec_seqnum, clear can_commit, strictly-ordered flag
- **Fault/trap (Spec 3.6)**: Guard checks, cpu_trap call, trap countdown, trapSquash→ROBSquashing
- **IEW squash (Spec 3.7)**: Age validation, rob_squash_req, bc_squash_inst, bc_mispredict_inst
- **squashAfter (Spec 3.8)**: Two-phase: Phase 1 commit + SquashAfterPending, Phase 2 squash
- **emptyROB (Spec 3.9)**: Four-way conjunction (checkEmptyROB + rob_is_empty + !has_stores + !committed_stores)
- **FIP drain (Spec 3.10)**: Commit-time frees priority, FIP FIFO drain when not ROBSquashing
- **SMT arbitration (Spec 2.4)**: RoundRobin and OldestReady policies
- **Backward bus (Spec 1.6)**: All bc_* signals driven, per-thread arrays
- **FSM (Spec 6.1/6.2)**: All 4 states, all 6 transitions

### Rename Block (RenameCL + RenameMapCL + FreeListCL)

- **RenameCL (Rename_Block_Spec.md)**: 6-state FSM, 3 CalleeIfcCL (decode_from, backward_ctrl, rob_squash_walk), 6 CallerIfcCL (rename_to_iew, sb_query, sb_unset, sb_set, rob_insert, cmt_fip_write), rename loop with resource checks, intra-bundle dependency, serialization (SerializeBefore/After), squash recovery walk processing, block/unblock with skid buffering, FreeList pre-check.
- **RenameMapCL (RenameMap_Block_Spec.md)**: Per-thread speculative + architectural maps, combined `rename_bundle` with explicit bypass buffer for intra-bundle visibility, squash recovery `set_req` (batch setEntry), commit-driven `commit_set_req` (both maps when is_commit=True), checkpoint save/restore, misc register identity mapping, pin count tracking.
- **FreeListCL (FreeList_Block_Spec.md)**: Per-class circular FIFO queues (7 classes), vectorized combinational allocation (getReg), fire-and-forget reclamation (addReg), fl_alloc_empty/fl_alloc_count signals, checkpoint save/restore with 1-cycle restore latency.

### Interface Files Created for Rename

| File | Contents |
|------|----------|
| `o3/interfaces/rename_types.py` | DynInstRename dataclass (29 fields) |
| `o3/interfaces/rename_map_lookup_ifc.py` | RenameMapLookupReq/Resp (N_lookup=32 slots) |
| `o3/interfaces/rename_map_rename_ifc.py` | RenameMapRenameReq/Resp (N_rename=16 slots) |
| `o3/interfaces/rename_map_set_ifc.py` | RenameMapSetReq/Resp (N_squash=16 slots) |
| `o3/interfaces/free_list_checkpoint_ifc.py` | FreeListCheckpointSaveReq/RestoreReq/RestoreResp |
| `o3/interfaces/rename_scoreboard_vec_ifc.py` | Scoreboard query/unset/set (vectorized) |
| `o3/interfaces/rename_rob_ifc.py` | ROB insert req/resp + squash walk req/resp |
| `o3/interfaces/rename_commit_fip_ifc.py` | Commit FIP write req/resp |
| `o3/interfaces/rename_iew_ifc.py` | RenameToIEWReq |

### O3ControlCL Orchestrator

- **Wiring**: 5 direct `//=` connections + 2 @update_once bridge blocks
- **Backward bus merge**: IEW resource signals + commit squash signals → single back-pressure bus to Rename
- **Squash walk bridge**: Initiate/continue ROB squash walk based on Commit's squash signals, forward responses to Rename
- **Exported interfaces**: decode_from, iew_from, rob_wb_update, backward_ctrl_in/out, cpu_trap, rename_to_iew

---

## Known Gaps

### ROB Block

1. **Dynamic SMT same-cycle arbitration** (Spec 2.3/3.1): Multi-thread insert arbitration with empty-thread priority not implemented. Currently masked by MaxThreads=1.

### Commit Block

2. **Interrupt handling** (Spec 3.11): ~~No propagateInterrupt/processInterrupt. bc_interrupt_pending/bc_clear_interrupt never driven.~~ **[SUPERSEDED 2026-08-25 plan-set P-A/G-A: core-owned interrupt capture/take is implemented (interrupt_in + csr_read eligibility + head-time dict via trap_write). Residual gap: the interrupted head's dest-register accounting (review O-1).]**
3. **Drain handling** (Spec 3.12): drainPending/drainImminent state exists but undriven. No cpu_drain_req/cpu_drain_resume interface. (Still open.)
4. **tcSquash trigger** (Spec 3.7): No TC-write interface exists; _state_tc_squash never set True. Branch is unreachable.
5. **Multi-instruction commit** (Spec 3.2): ~~commitInsts() loop processes 1 instruction/cycle, not commitWidth=8.~~ **[SUPERSEDED 2026-09-28: N-wide batch commit implemented per plan-set 2026-09-26 Rev 3 HD-1…HD-8.]**
6. **MiscReg/CSR update on commit** (Spec 3.4 step 2): Not implemented — by design (HD-6 / WB-G4): CSR writes happen at WriteBack; all fflags/fcsr/frm access is mapped read/write (ADR 0050).
7. **canHandleInterrupts** (Spec 3.4 step 7): Hardcoded True; does not check isDelayedCommit().
8. **PC advance** (Spec 3.4 step 8): ~~Hardcoded +4~~ **[FIXED: `head.pc + head.inst_size` (RVC-correct; batch tail).]**
9. **syscallRetryLatency** (Spec 3.6): Not used; single trapLatency only.
10. **bc_serialize_after_active** (Spec 3.2 step 5): Never asserted (commented as simplified).
11. **FIP min reservation** (Spec 3.10): **[RESOLVED 2026-06-25, spec edit landed 2026-10-30]**: Strict priority adopted (no reservation); Commit §3.10 now states it. See ADR 0002.
12. **startupStage() broadcast** (Spec 8): Initial ROB state broadcast not performed.

### Rename Block

13. **WAW hazard detection for fixed-mapping registers** (Rename_Block_Spec 3.5): `handleMiscRegWaW` is not implemented. Misc register WAW hazards are not detected, and WAW-induced SerializeBefore is never triggered.
14. **Pinned writes** (RenameMap_Block_Spec 4.2): Pin counter array exists but is never incremented or decremented. The pinned-register reuse path is dead code.
15. **Architectural map background verification** (RenameMap_Block_Spec 2.2): The background speculative-vs-architectural map comparison scan (`rmap_arch_verify_fail`) is not implemented.
16. **Commit setEntry not vectorized** (RenameMap_Block_Spec 2.2): `CommitRenameMapReq` is single-slot, limiting commit throughput to 1 destination per cycle.
17. **Checkpoint initiate by RenameCL** (Rename_Block_Spec 3.9): ~~Optional. Sub-component support (RenameMapCL + FreeListCL) exists but RenameCL never initiates checkpoint save/restore (no branch/interval boundary detection).~~ **[SUPERSEDED 2026-06-28 per ADR 0005]**: Spec correct — checkpoints MANDATORY for ALL ROB sizes. Impl must add checkpoint initiation in RenameCL (branch/interval/serialization detection, CAM lookup, slot allocation, invalidation-after-restore, forward-replay walk orchestration). See ADR 0005.
18. **Checkpoint metadata incomplete** (RenameMap_Block_Spec 3.4): ~~`ckpt_seqNum`, `ckpt_tid`, `ckpt_valid` not stored per checkpoint slot.~~ **[SUPERSEDED 2026-06-28 per ADR 0005]**: Spec correct — per-slot `ckpt_seqNum`/`ckpt_tid`/`ckpt_valid` specified in RenameMap §3.4. Impl must add per-slot storage. See ADR 0005.
19. **`fl_alloc_count` not on response message** (FreeList_Block_Spec 2.2): Per-class free count available only via accessor, not as a combinational output signal.
20. **Reset tail pointer** (FreeList_Block_Spec 4.5): Spec says `tail[c] = NumPhysRegs[c] - 1`. Implementation uses `tail[c] = 0`. **[RESOLVED 2026-06-25]**: Spec to be fixed to `tail[c] = NumPhysRegs[c]` (matches write-then-advance push convention; verified against `free_list.hh:83 push()` + `regfile.cc:154 addRegs`). Impl also needs fix from `tail=0` to `NumPhysRegs[c]`.
21. **Checkpoint timing** (FreeList_Block_Spec 5.3): Spec says registers available at N+2. Implementation makes them available at N+1. **[RESOLVED 2026-06-25]**: Spec aligned to N+1 (1-cycle registered restore, matches impl + registered-save atomicity decision in ADR 0003).
22. **`bc_rename_serialize_stall` not produced** (Rename_Block_Spec 1.9): No separate signal distinguishes serialize stall from structural block.
23. **Queue sizes not enforced** (Rename_Block_Spec 2.3): Python lists grow without bound; configured max sizes not checked for backpressure.
24. **Class match invariant not enforced** (RenameMap_Block_Spec 8.1): No assertion that phys_reg.classValue() == arch_reg.classValue().
25. **Commit/squash mutual exclusion not enforced** (RenameMap_Block_Spec 8.2): Both set_req and commit_set_req can be called in same cycle without error.

### O3ControlCL

26. **bc_strictly_ordered_load** (Spec 5.3): Not populated on the backward bus.
27. **bc_rename_block/bc_rename_unblock**: Not injected into the exported bus by the bridge.

## Priority Ordering for Simultaneous Operations

### Squash source priority (Commit, Spec 3.7):
1. `trapSquash[tid]` — trap event fired after latency
2. `tcSquash[tid]` — TC write (external modification)
3. `commitStatus[tid] == SquashAfterPending` — Phase 2 of serialize-after
4. `ic_squash[tid]` — IEW-originated (branch mispredict, memory violation)

### ROB operation priority (per-cycle, Spec 4.2):
1. Squash recovery walk (streaming)
2. Squash invalidation walk (mark squashed)
3. WB updates (mark complete)
4. Clear canCommit (non-speculative scheduling)
5. Insert (tail allocation)
6. Retire (head advance)

### Rename per-cycle phase ordering (Rename_Block_Spec 3.1):
1. Read decode_to_rename pipeline register
2. Distribute instructions into insts[tid] queues
3. Read backward bus signals and occupancy counts
4. Handle squashes and state transitions
5. For each active thread: FreeList pre-check → source rename → dest rename → ROB insert → IEW output
6. Evaluate blockThisCycle; assert block/unblock signals
