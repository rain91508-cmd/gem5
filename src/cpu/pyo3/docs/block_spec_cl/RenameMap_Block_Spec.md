# RenameMap Block — Block Specification

> **Parent spec:** [O3_Control_Spec.md](O3_Control_Spec.md)
> **Sibling specs:** [Rename_Block_Spec.md](Rename_Block_Spec.md), [FreeList_Block_Spec.md](FreeList_Block_Spec.md), [Commit_Block_Spec.md](Commit_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/rename_map.hh`, `src/cpu/o3/rename_map.cc`

---

## 1. Overview

The RenameMap is a shared storage resource that holds the architectural-to-physical register mapping for the O3 control subsystem. It is not a pipeline stage; it is consulted and updated by the Rename stage (for `lookup()` and `rename()`) and by the Commit stage (for `setEntry()` at retirement and during squash recovery).

Three logical views of the mapping state exist:

- **Speculative map** — the active working copy, updated on every `rename()` and squash-recovery `setEntry()`.
- **Architectural (commit) map** — a shadow copy updated only by Commit-driven `setEntry()` (when `cmt_map_is_commit` is asserted). It represents the precise architectural state and serves as a post-squash verification anchor.
- **Checkpoint maps** — periodic snapshots of the speculative map taken at branch prediction points. MANDATORY for ALL ROB sizes per ADR 0005.

Squash recovery uses checkpoint-based forward replay (§4.6). Per ADR 0005, checkpoints are mandatory and forward replay is the only recovery path.

### 1.1 Register Classes Managed

| Index | Class | In RenameMap | Notes |
|-------|-------|--------------|-------|
| 0 | `IntRegClass` | Yes | |
| 1 | `FloatRegClass` | Yes | |
| 2 | `VecRegClass` | Yes | |
| 3 | `VecElemClass` | Yes | |
| 4 | `VecPredRegClass` | Yes | |
| 5 | `MatRegClass` | Yes | |
| 6 | `CCRegClass` | Yes | May be 0 registers |
| 7 | `MiscRegClass` | No | Fixed identity mapping |

`MiscRegClass` registers are never renamed. Their architectural index maps directly to a fixed `PhysRegId` (used only for scoreboard tracking); the actual data values live in the `ThreadContext`/CSR register file and are updated only at commit time.

---

## 2. Interfaces and Signals

Signal widths below are the RTL target. The PyMTL3 CL model uses scalar method-based messages defined in `rename_map_lookup_ifc.py`, `rename_map_rename_ifc.py`, `rename_map_set_ifc.py`, `commit_renamemap_ifc.py`, and `renamemap_checkpoint_ifc.py`; one method call corresponds to one slot of the vectorized signals shown here.

Notation:

- `N_rename = MaxWidth × MaxDestRegs`
- `N_lookup = MaxWidth × MaxSrcRegs`
- `N_squash = RmapSquashWidth × MaxDestRegs` (RenameMap write-port width; `RmapSquashWidth ≤ SquashWidth`)
- `N_commit = commitWidth × MaxDestRegs`
- `NumRegClasses_renameable = 7` (`Int` through `CC`)

### 2.1 Rename ↔ RenameMap

#### Rename → RenameMap (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_req_valid[N_rename]` | `N_rename` | Rename → RenameMap | Combinational | Per-destination rename request valid |
| `rmap_rename_arch_reg[N_rename]` | `RegIdWidth × N_rename` | Rename → RenameMap | Combinational | Architectural destination register to rename |
| `rmap_lookup_req_valid[N_lookup]` | `N_lookup` | Rename → RenameMap | Combinational | Per-source lookup request valid |
| `rmap_lookup_arch_reg[N_lookup]` | `RegIdWidth × N_lookup` | Rename → RenameMap | Combinational | Architectural source register to look up |
| `rmap_set_req_valid[N_squash]` | `N_squash` | Rename → RenameMap | Combinational | Per-destination `setEntry()` request during squash recovery (`RmapSquashWidth` slots per cycle) |
| `rmap_set_arch_reg[N_squash]` | `RegIdWidth × N_squash` | Rename → RenameMap | Combinational | Architectural register to restore |
| `rmap_set_phys_reg[N_squash]` | `PhysRegIdWidth × N_squash` | Rename → RenameMap | Combinational | Previous physical register to restore |
| `rmap_set_thread` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID for the squash `setEntry` operation (selects which per-thread speculative map to update during squash recovery) |

#### RenameMap → Rename (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_resp_valid[N_rename]` | `N_rename` | RenameMap → Rename | Combinational | Per-destination rename result valid |
| `rmap_rename_new_phys_reg[N_rename]` | `PhysRegIdWidth × N_rename` | RenameMap → Rename | Combinational | Newly allocated physical register |
| `rmap_rename_prev_phys_reg[N_rename]` | `PhysRegIdWidth × N_rename` | RenameMap → Rename | Combinational | Previous physical mapping (freed at commit) |
| `rmap_lookup_resp_valid[N_lookup]` | `N_lookup` | RenameMap → Rename | Combinational | Per-source lookup result valid |
| `rmap_lookup_phys_reg[N_lookup]` | `PhysRegIdWidth × N_lookup` | RenameMap → Rename | Combinational | Current physical register mapping |
| `rmap_set_resp_done[N_squash]` | `N_squash` | RenameMap → Rename | Combinational | Per-destination set request accepted (SRAM write visible next cycle) |
| `rmap_can_rename_result` | 1 | RenameMap → Rename | Combinational | True when for all renameable classes `c`, `fl_alloc_empty[c] == 0` (all classes have at least one free register). |
| `rmap_free_entries[NumRegClasses_renameable]` | `log2(max(NumPhysRegs[c])+1) × NumRegClasses_renameable` | RenameMap → Rename | Combinational | Per-class free physical register count (pass-through from FreeList) |
| `rmap_bypass_stall` | 1 | RenameMap → Rename | Combinational | Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle |
| `rmap_arch_verify_fail[MaxThreads]` | `MaxThreads` | RenameMap → Commit/ROB | Registered | Per-thread architectural-map verification fault (deferred-RTL diagnostic). Deferred to RTL derivation; not implemented in CL model (CONTEXT.md item 15). |

> **Per-thread bank selection (SMT):** rename and lookup requests carry an implicit per-thread bank select (driven by `rmap_set_thread` for squash and by the Rename stage's current-thread context for rename/lookup). The spec does not add an explicit `tid` vector to every rename/lookup slot; the active thread is known from the Rename stage context.

> **`rmap_rename_new_phys_reg` is an OUTPUT:** RenameMap allocates the new physical register internally via the FreeList per the encapsulation hierarchy (matches gem5 C++ `rename_map.cc:91`). The FreeList allocation request is an internal RenameMap → FreeList transaction, not exposed on the Rename → RenameMap request interface.

### 2.2 Commit ↔ RenameMap

#### Commit → RenameMap (request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_req_valid` | 1 | Commit → RenameMap | Combinational | Cycle-level request valid (asserted iff `cmt_map_count > 0`). Bulk one-call-per-cycle protocol: Commit issues at most ONE `commit_set_req` call per cycle (user ruling 2026-09-28; supersedes the M6 Option B per-dest call pattern). |
| `cmt_map_count` | `ceil(log2(N_commit + 1))` | Commit → RenameMap | Combinational | Number of valid entries carried by this cycle's single call: entries `0 .. cmt_map_count-1` of the request vectors, in program order. |
| `cmt_map_arch_reg[N_commit]` | `RegIdWidth × N_commit` | Commit → RenameMap | Combinational | Architectural destination register |
| `cmt_map_phys_reg[N_commit]` | `PhysRegIdWidth × N_commit` | Commit → RenameMap | Combinational | Committed physical register |
| `cmt_map_is_commit[N_commit]` | `N_commit` | Commit → RenameMap | Combinational | Per-destination committed-update flag; when set for entry `i`, the architectural map is updated to `cmt_map_phys_reg[i]` (shared-port RTL design — see §4.3 for the PyMTL3 CL model deviation). Deasserted for squash recovery (which uses `rmap_set_*` instead). |

#### RenameMap → Commit (response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_ack` | 1 | RenameMap → Commit | Combinational | Batch accepted (atomic bundle accept for the cycle's single bulk call; write-with-acknowledgment per ADR 0005). |
| `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` | `PhysRegIdWidth × N_commit` | RenameMap → Commit | Combinational | Per-slot old physical register returned for entry `i` of the batch (the old mapping at `cmt_map_arch_reg[i]` BEFORE the update, INCLUDING the mapping effects of entries `0..i-1` of the same batch — intra-call forwarding). Commit uses this as `prevPhysReg` to free via the FreeList — no dedicated read port required. |

> **Implementation note (CONTEXT.md item 16, updated 2026-09-28):** the PyMTL3 CL model now implements the full N_commit-wide interface: ONE bulk `commit_set_req` call per cycle carries the whole commit batch (`cmt_map_count` entries in fixed N_commit-wide vectors); the RenameMap pending buffer is N_commit wide and full-cleared every cycle, so the whole batch is always accepted.

### 2.3 Checkpoint Save/Restore

These signals mirror `renamemap_checkpoint_ifc.py`. Checkpoint-based squash recovery is MANDATORY for ALL ROB sizes per ADR 0005. The RenameMap checkpoint is saved/restored in RenameMap only (FreeList checkpoints removed per ADR 0006).

> **[REVIEW 2026-07-05]** FreeList checkpoint signals (`fl_ckpt_save_valid` / `fl_ckpt_restore_valid`) are removed per ADR 0006. RenameMap checkpoint save/restore is no longer atomic with FreeList; Rename asserts only `rmap_ckpt_save_valid` (to RenameMap). The historical atomic-capture design (gem5 ref §2.9) paired RenameMap and FreeList snapshots in the same cycle with the same slot ID.

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "atomic with FreeList" / "BOTH RenameMap and FreeList" claims below are superseded — Phase 1 restores RenameMap only; FreeList state is reconstructed by Phase 3 `addReg` (see FreeList_Block_Spec.md §3.2 which says "Removed per ADR 0006").

> Per ADR 0003: checkpoint save is a 1-cycle registered operation in both RenameMap and FreeList; Rename is stalled during the save cycle so both snapshots observe identical state. Restore is 1-cycle registered (N+1); see §5.

> Per ADR 0003, 1-cycle save/restore latency applies to BOTH RenameMap and FreeList, asserted together (same slot ID, same cycle) and completed together.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_ckpt_save_valid` | 1 | Rename → RenameMap | Combinational | Save speculative map to checkpoint slot |
| `rmap_ckpt_id` | `ceil(log2(NumCheckpoints))` | Rename → RenameMap | Combinational | Checkpoint slot ID to save into |
| `rmap_ckpt_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID to save |
| `rmap_ckpt_save_done` | 1 | RenameMap → Rename | Registered | Save complete (one-cycle pulse) |
| `rmap_ckpt_save_done_id` | `ceil(log2(NumCheckpoints))` | RenameMap → Rename | Registered | Slot ID that was saved |
| `rmap_ckpt_restore_valid` | 1 | Rename → RenameMap | Combinational | Restore speculative map from checkpoint slot |
| `rmap_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → RenameMap | Combinational | Checkpoint slot ID to restore from |
| `rmap_ckpt_restore_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID to restore |
| `rmap_ckpt_restore_done` | 1 | RenameMap → Rename | Registered | Restore complete (one-cycle pulse) |
| `rmap_ckpt_restore_done_id` | `ceil(log2(NumCheckpoints))` | RenameMap → Rename | Registered | Slot ID that was restored |
| `rmap_ckpt_overflow` | 1 | RenameMap → Rename | Registered | One-cycle pulse when a checkpoint save overwrites the oldest occupied slot |
| `rmap_ckpt_seqnum[NumCheckpoints]` | `SeqNumWidth × NumCheckpoints` | RenameMap → Rename | Combinational | Per-slot sequence number — **diagnostic payload only** (ADR 0009: the functional tag is `(rob_idx, 2-bit gen)`; nothing restore/ranking/invalidation-related reads the seqnum) |
| `rmap_ckpt_tid[NumCheckpoints]` | `ThreadIdWidth × NumCheckpoints` | RenameMap → Rename | Combinational | Per-slot thread ID; SMT CAM filter (essential) |
| `rmap_ckpt_valid[NumCheckpoints]` | `NumCheckpoints` | RenameMap → Rename | Combinational | Per-slot valid bit |

### 2.4 Frontend → Rename: Branch Confidence

> **Note:** This signal is on the **Rename interface**, NOT the RenameMap interface. RenameMap does NOT directly consume it. It is documented here for cross-reference because §4.8's checkpoint save trigger logic consumes it at the Rename stage.

> **Update (ADR o3_control 0005 review 2026-07-05, 2026-07-23):** the per-thread `fe_branch_confidence_high[MaxThreads]` signal is superseded by the per-instruction field `dr_inst_branch_confidence_high` carried in the `decode_to_rename` bundle (per-thread was ambiguous with multiple conditional branches per bundle). The checkpoint-save decision (skip when high-confidence) is made per-branch at Rename; RenameMap does not consume either signal. The stale table is removed — see Rename_Block_Spec.md §1.10.

---

## 3. Internal Data Structures

### 3.1 Per-Thread Speculative Map

| Variable | Type | Description |
|----------|------|-------------|
| `spec_map[tid][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Active arch→phys mapping. Indexed by renameable register class (`0..6`) and architectural index within the class. |

- Updated by `rename()` and by squash-recovery `setEntry()`.
- Implemented as per-class SRAM banks.

### 3.2 Per-Thread Architectural Map

| Variable | Type | Description |
|----------|------|-------------|
| `arch_map[tid][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Committed arch→phys mapping. Same dimensions as `spec_map`. |

- Updated only when Commit asserts `cmt_map_is_commit`.
- Separate SRAM from the speculative map to avoid port conflicts.

> **Architectural map read port for Commit (M6 Option B, ADR 0005; protocol updated 2026-09-28):** Commit derives `prevPhysReg` via write-with-acknowledgment: when Commit issues the cycle's ONE bulk `cmt_map_set_req` call, RenameMap returns `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` (per entry: the old mapping before the update, with intra-call forwarding across the batch). No dedicated read port is needed. The M6 "Option B per-dest write-with-acknowledgment" protocol (one call per destination) is superseded by the bulk one-call vector protocol (user ruling 2026-09-28: calling an interface multiple times in one cycle is not allowed — an interface needing multiple requests per cycle must carry them in ONE call).

> **Architectural map verification (deferred RTL feature):** A background diagnostic scan comparing the speculative map's committed-prefix entries against the architectural map (per gem5 ref §2.8, with `ArchVerifyStealInterval` cycle-stealing) is not implemented in the CL model (CONTEXT.md item 15). The `rmap_arch_verify_fail` fault signal and the scan logic are deferred to the RTL derivation. The architectural map is still maintained (updated at commit) so the verification scan can be added without spec changes.

### 3.3 Bypass Write Buffer *(hardware detail)*

Because speculative-map SRAM writes are registered, a small per-class bypass buffer captures pending writes so that same-cycle `lookup()` requests observe the newest mapping.

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry is pending |
| `arch_idx` | `RegIndexWidth` | Architectural index within the class |
| `phys_reg` | `PhysRegIdWidth` | New physical register |

- The buffer is cleared every cycle after the SRAM write takes effect.
- Lookup priority: latest matching entry wins; `setEntry()` entries take priority over `rename()` entries for the same `arch_idx`.

In the PyMTL3 CL model the map is modeled as updated immediately, so the bypass buffer is implicit.

> **Reset:** On reset, all per-class bypass buffer entries are invalidated (see §4.7).

> **RTL buffer depth (per class):** `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)`. The two terms correspond to mutually exclusive modes (normal rename+commit vs. squash recovery). E.g., `MaxWidth=8, MaxDestRegs=2, RmapSquashWidth=8` → 18 entries/class. See gem5 ref §2.3.1.

> **SRAM write priority (same-cycle conflicting writes to the same `arch_reg`):** (1) Commit `setEntry()` (via `cmt_map_*`, `cmt_map_is_commit` asserted) has highest priority — a concurrent `rename()` write to the same `arch_reg` is discarded and Rename stalls/retries. (2) Squash recovery `setEntry()` (via `rmap_set_*`) never conflicts with `rename()` (Rename is stalled during squash) or with Commit `setEntry()` (a squash stalls the pipeline, preventing Commit). See gem5 ref §4.1.

### 3.4 Checkpoint Storage

| Variable | Type | Description |
|----------|------|-------------|
| `ckpt_map[slot][class][arch_idx]` | `PhysRegIdWidth`-bit entry | Saved speculative mapping |
| `ckpt_seqNum[slot]` | `SeqNumWidth` | Sequence number of the saved point |
| `ckpt_tid[slot]` | `ThreadIdWidth` | Thread ID |
| `ckpt_valid[slot]` | 1 | Slot is occupied |

> Per the cross-block resolution (CONTEXT.md "Checkpoint Conventions"): each block owns its own checkpoint state. RenameMap stores `ckpt_map` + `ckpt_seqNum` + `ckpt_tid` + `ckpt_valid` (addressed by a common slot ID asserted atomically by Rename). FreeList stores its own `ckpt_head`/`ckpt_tail`/`ckpt_count` (see `FreeList_Block_Spec.md` §3.2).

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "FreeList stores its own `ckpt_head`/`ckpt_tail`/`ckpt_count`" claim above is a stale cross-reference — FreeList §3.2 was correctly updated to remove that storage (says "Removed per ADR 0006"). Phase 1 restores RenameMap only; FreeList state is reconstructed by Phase 3 `addReg`.

> `ckpt_tid[slot]` is ESSENTIAL for SMT correctness: the CAM lookup on squash (§4.6 Phase 1) filters by `ckpt_tid[slot] == tid` to avoid restoring another thread's checkpoint. Slot IDs are globally unique across threads (no `[tid]` dimension on the slot), so `ckpt_tid` is the only thread-ownership record.

> **Implementation note (CONTEXT.md item 18):** `ckpt_seqNum`, `ckpt_tid`, `ckpt_valid` are not stored in the current PyMTL3 CL model. The spec is correct; the implementation deviates.

> **Update (ADR o3_control 0009, 2026-09-25 — seqnum-removal P8):** the checkpoint tag is now stored, re-keyed off the 48-bit seqnum: per-slot `ckpt_robidx[slot]` (the trigger instruction's rob_idx, captured from the ROB insert response in the same update that issues the save) plus a 2-bit window-generation `ckpt_gen[slot]` (the ROB's per-thread alloc-wrap counter at save time). Restore selects the **youngest qualifying** checkpoint — minimum extended distance `genΔ × maxE + age(e)` with `age(e) = (alloc_ptr − e) mod maxE` over qualifiers `valid ∧ tid ∧ ext ≥ ext(boundary)` — and younger-checkpoint invalidation drops strictly-newer tags (`ext < ext(restored)`). The extended key is monotonic across 4 windows, so a tag older than one partition can never outrank an in-window one (the wrap-alias fix); a construction-time assert pins `NumCheckpoints × SquashCheckpointInterval < per-thread partition`. The seqnum columns remain as diagnostic payload. Dual-key transition: the ROB walk Phase-2 bound and rename beat classification stay seqnum-keyed until P7 (squash ranges). Boundary keys per restore caller: mispredict = `ic_misp_rob_idx`; trap = fault-slot rob_idx / `robhi_rob_idx`; squashAfter = head `robhi_rob_idx`. Boot slot 0 re-seed (trap arch-restore) also resets the checkpoint free pointer, and slot 0 is exempt from the duplicate-save assert.

### 3.5 Wiring Dependencies and Constants

| Dependency | Target | Description | C++ Source |
|------------|--------|-------------|------------|
| `regFile` | PhysRegFile | Used for `lookup()` of `MiscRegClass` (`getMiscRegId`) and reset initialization (`getInitPhysReg`). In CL: method-based reference; in RTL: read port into PhysRegFile's misc-reg-id array (compile-time constant table). | `rename_map.hh:179` |

| Constant | Value | Description | C++ Source |
|----------|-------|-------------|------------|
| `invalidPhysRegId` | All-zeros sentinel | Returned by `lookup()` for `InvalidRegClass` registers. | `rename_map.hh:173` |

---

## 4. Functionalities

### 4.1 `lookup(arch_reg)` — Read Speculative Mapping

```
if arch_reg.class == InvalidRegClass:
    return invalidPhysRegId
if arch_reg.class == MiscRegClass:
    return regFile.getMiscRegId(arch_reg.index)

bypass = bypass_lookup(arch_reg.class, arch_reg.index)
if bypass.valid:
    return bypass.phys_reg

return spec_map[tid][arch_reg.class][arch_reg.index]
```

- Combinational read.
- Uses the bypass buffer for same-cycle read-after-write correctness.

### 4.2 `rename(arch_reg)` — Allocate and Remap

```
if arch_reg.class not renameable (Misc/Invalid):
    phys = lookup(arch_reg)
    if !phys.isAlwaysReady():
        phys.numPinnedWrites        = arch_reg.numPinnedWrites
        phys.numPinnedWritesToComplete = arch_reg.numPinnedWrites + 1
    return (phys, phys)          // identity mapping

prev = spec_map[tid][arch_reg.class][arch_reg.index]

if prev.numPinnedWrites > 0:
    // Register is pinned: reuse mapping, decrement pin counter
    assert arch_reg.numPinnedWrites == 0   // no double-pinning
    new = prev
    new.decrNumPinnedWrites()
else:
    new = freeList.getReg(arch_reg.class)
    spec_map[tid][arch_reg.class][arch_reg.index] = new   // registered write
    new.numPinnedWrites        = arch_reg.numPinnedWrites
    new.numPinnedWritesToComplete = arch_reg.numPinnedWrites + 1

return (new, prev)
```

- `new` is the physical register used by the instruction; `prev` is the old mapping, which Commit frees later.
- Pin counters (`numPinnedWrites`, `numPinnedWritesToComplete`) are stored in the PhysRegFile metadata, not in the RenameMap SRAM.

> **`pinned` sticky flag:** The `pinned` sticky flag (1 bit per `PhysRegId`, set when `numPinnedWrites` is first set non-zero, never cleared, used during squash recovery) is stored in PhysRegFile metadata, not in the RenameMap SRAM (see PhysRegFile spec). **Implementation note (CONTEXT.md item 14):** in the current PyMTL3 CL model the pin-counter array exists but is never incremented/decremented; the pinned-register reuse path is dead code. The spec describes the intended RTL behavior.

### 4.3 `setEntry(arch_reg, phys_reg, is_commit)` — Update Mapping

```
assert arch_reg.classValue() == phys_reg.classValue()
spec_map[tid][arch_reg.class][arch_reg.index] = phys_reg   // registered write
if is_commit:
    arch_map[tid][arch_reg.class][arch_reg.index] = phys_reg
```

- Commit-driven calls assert `is_commit` and update both maps.
- Squash-recovery calls use `rmap_set_*` and update only the speculative map.
- Commit and squash recovery are mutually exclusive (see §8 Constraint 2).

> **Bulk one-call-per-cycle protocol (2026-09-28):** the M6 "Option B
> per-dest write-with-acknowledgment" protocol — one `commit_set_req`
> call per destination per cycle — is superseded (user ruling
> 2026-09-28: calling an interface multiple times in one cycle is not
> allowed; an interface needing multiple requests per cycle must carry
> them in ONE call).  Commit issues at most ONE `commit_set_req` call
> per cycle, carrying the whole commit batch as `cmt_map_count` entries
> in the fixed N_commit-wide request vectors (§2.2).  RenameMap
> consumes all entries in that single call: entry `i`'s returned
> `cmt_map_old_phys_reg[i]` reflects the mapping effects of entries
> `0..i-1` of the same batch (intra-call forwarding — back-to-back
> commits of the same architectural register inside one batch must not
> read a stale map).  Entries are appended to the N_commit-wide pending
> buffer and applied by `@update_ff` (step 0), which full-clears the
> buffer every cycle.

> **Shared-port RTL design note:** the unconditional `spec_map` write in
> the pseudo-code above models an RTL implementation where commit
> (`cmt_map_*`) and squash-recovery (`rmap_set_*`) share a single SRAM
> write port.  In that design, when commit and rename both target the
> same `arch_reg` in the same cycle, commit's write wins and rename's
> write is discarded (rename stalls and retries — see §3.3 SRAM write
> priority).  The unconditional `spec_map` write is how commit
> communicates "I won, discard the rename" — it is not a redundant
> write in the shared-port model.
>
> **PyMTL3 CL model deviation:** the CL model's `rename_bundle()` writes
> `spec_map` directly via the bypass path (no discard mechanism), so a
> commit-time `spec_map` write would clobber younger speculative
> writes.  The CL implementation therefore deviates from the
> pseudo-code: `commit_set_req` with `is_commit=True` updates
> `arch_map` only and does NOT write `spec_map`.  `spec_map` is owned
> by `rename_bundle()` (and by squash-recovery `setEntry(is_commit=False)`).
> This is a modeling-level deviation only — the architectural state
> observable at cycle boundaries is identical to the RTL design because
> the discard-and-retry path in the RTL produces the same final
> `spec_map` value as the CL model's "rename wins" path.

### 4.4 Misc Register Handling

Misc registers use a fixed identity mapping. `rename()` returns `(phys, phys)` with no FreeList allocation. `setEntry()` for a misc register is a no-op after verifying the mapping is unchanged. WAW hazard detection for in-flight misc writes is performed by the Rename stage using the Scoreboard, not by the RenameMap.

### 4.5 Capacity Check

The Rename stage checks FreeList availability before issuing `rename()` requests. The RenameMap itself does not enforce capacity; it only performs the mapping. It exposes the combinational capacity signals `rmap_free_entries[NumRegClasses_renameable]` (per-class free count pass-through from the FreeList) and `rmap_can_rename_result` (true when every renameable class has at least one free register). The PyMTL3 CL model may read `fl_alloc_empty`/`fl_alloc_count` directly from the FreeList instead.

> The cumulative per-bundle capacity check (`canRenameBundle()`) is performed by the Rename stage using `rmap_free_entries[]` signals; see `Rename_Block_Spec.md` §3.2. RenameMap only provides per-class free counts.

### 4.6 Squash Recovery

When Commit initiates a squash at sequence number `SQ`, RenameMap is restored using **checkpoint-based forward replay** — the only recovery path per ADR 0005 (MANDATORY for ALL ROB sizes; no backward-undo fallback).

**Primary path — Checkpoint-based forward replay (per ADR 0005, MANDATORY for ALL ROB sizes):**

**Phase 1 — Checkpoint restore (1 cycle; RenameMap only — FreeList checkpoints removed per ADR 0006; FreeList state is reconstructed by Phase 3 `addReg`):**

1. CAM lookup (P8 D7 / #80): the functional key is the per-slot tag `(rob_idx, 2-bit gen)`; select the valid slot of the tid with the minimum extended distance `ext(m) = ((cur_gen − tag.gen) mod 4) × M + (A − tag.rob_idx)` subject to `ext(m) ≥ ext_b_eff`, where the boundary rank `ext_b_eff` is computed with the **same wrap-proof law as the ROB free walk**: `ext_b_eff = (A − instr_rob_idx) mod M + boundary_prev`, consuming the bc-bus `(bc_rename_squash_instr_rob_idx, bc_rename_squash_boundary_prev)` pair (P6 amendment 2026-11-20 — **CAM boundary rank ≡ walk boundary rank**; the raw pre-decremented key and its `−1→0` clamp are RETIRED: a clamp aliased the slot-0 ring-wrap boundary to the killed trigger's own checkpoint tag and reinstated a freed mapping — the P6 DOUBLE-ALLOC). `M` is the per-thread ROB partition. The empty-ROB/boot squash is a DISTINCT request case (`boot_squash`, no live anchor): only the boot snapshot qualifies, at max oldness via an explicit sentinel rank/boot tag (a real save clears the slot's boot flag — the tag can never collide with a slot-0/gen-0 save); a boot restore invalidates every real checkpoint (all strictly younger). **The seqnum is diagnostic only.** The pool is sized to the tag window (`NumCheckpoints × SquashCheckpointInterval < 4 × M`, asserted at construction), every restore re-arms interval coverage, and a CAM miss asserts (construction/protocol error). **Ownership (P8 D7):** the CAM is inside `checkpoint_restore`; Rename supplies `rmap_ckpt_restore_id` as a hint only and consumes the returned slot. Save-apply ordering note: the same-call bypass apply precedes the save snapshot, so a checkpoint's content can skew one bundle-mate young (accepted, documented — not observed to bite).
2. Restore `spec_map` from `ckpt_map[slot]`.
3. Invalidate bypass write buffer.
4. Invalidate younger checkpoints: for all valid slots `m` of the tid with `ext(m) < ext(restored)`, set `ckpt_valid[m] = 0` (strictly younger by extended distance; LIFO for nested mispredict recovery). The seqnum is not used.
5. Record the restored tag for Phase 2; the restored seqnum is diagnostic payload only.

**Phase 2 — Forward replay of surviving entries (OLDEST → YOUNGEST):**
1. Walk ROB entries `e` whose **alloc position** is in `(ckpt_alloc_no, boundary_pos]` (P7 — position key; the `ckpt_seqNum < e.seqNum <= SQ` spelling is diagnostic), in program order (oldest → youngest).
2. For each surviving entry, for each destination where `allocated_new == 1`: `setEntry(arch, newPhysReg)` to spec_map.
3. Direction matters: oldest → youngest ensures the youngest surviving rename wins per arch register.
4. Squashed instructions (`seqNum > SQ`) are SKIPPED in Phase 2.
5. NO FIP push, NO scoreboard interaction in Phase 2. (Surviving entries' `newPhysReg` remains in-flight; scoreboard state preserved from original rename.)
6. Throttle to `N_squash = RmapSquashWidth × MaxDestRegs` setEntry writes per cycle; use the §7 skid buffer if `SquashWidth > RmapSquashWidth`.

**Phase 3 — Free collection + invalidation (any direction):**
1. Walk ROB entries `e` where `e.seqNum > SQ` (squashed entries). Direction does NOT matter.
2. For each squashed entry, for each destination where `allocated_new == 1`: push `newPhysReg` to FIP via `cmt_fip_write_*`. If `allocated_new == 0` (pinned reuse), skip.
3. Mark each squashed ROB entry `is_squashed = 1` (triggers IEW's `DynInst::setSquashed()` for pinned-counter restoration, per m1).
4. Drive `scoreboard.setReg(newPhysReg)` for squashed entries where `allocated_new == 1` (required for fixed-mapping misc registers; matches gem5 `rename.cc:976`). **Rename-owned — do NOT move to IEW.** `DynInst::setSquashed()` (`dyn_inst.cc:339-341`) handles only pinned-counter restoration, NOT scoreboard.

**Phase 2 and Phase 3 proceed SIMULTANEOUSLY** (disjoint entry regions; Pure Pending-Process Pattern — no port constraint at CL).

**Note (m1):** Pinned-counter restoration (`incrNumPinnedWrites`, `incrNumPinnedWritesToComplete`) is owned by IEW via `DynInst::setSquashed()` (`dyn_inst.cc:339-341`), not by RenameMap. The forward-replay Phase 2 skips squashed instructions; Phase 3 marking triggers IEW's `setSquashed()`.

### 4.7 Reset and Initialization

On reset or thread activation:

```
for c in 0..NumRegClasses_renameable-1:
    for a in 0..NumArchRegs[c]-1:
        init = regFile.getInitPhysReg(c, a)
        spec_map[tid][c][a] = init
        arch_map[tid][c][a] = init
// Clear bypass write buffer (all per-class entries invalidated)
for c in 0..NumRegClasses_renameable-1:
    bypass_buffer[c].clear_all_entries()
invalidate_all_checkpoints()
```

The FreeList must be initialized before the RenameMap because the initial architectural mappings consume the first `NumArchRegs` physical registers of each class. The bypass write buffer is cleared on reset to prevent stale entries from forwarding incorrect mappings.

### 4.8 Checkpoint Save Triggers

A checkpoint save is triggered when any of the following conditions is met (per ADR 0005):

> **Update (ADR o3_control 0005 review 2026-07-05, 2026-07-23):** The `fe_branch_confidence_high[tid]` references in trigger 1 and in the Pre-rename capture (C5) below are stale. Per Rename_Block_Spec.md §1.10, the per-thread signal was replaced by a per-instruction field `dr_inst_branch_confidence_high` carried in the `decode_to_rename` bundle, because the per-thread signal was ambiguous when a bundle contained multiple conditional branches.

1. **Conditional branch** renamed — BUT skip save if `fe_branch_confidence_high[tid]` is asserted (high confidence = unlikely to mispredict). (C3)
2. **Indirect branch** renamed — always save (no confidence gating).
3. **Interval counter** reaches `SquashCheckpointInterval` — always save (overrides confidence; safety net guaranteeing CAM never misses).
4. **Serialization point** — always save.

**Pre-rename capture (C5):** In all cases, capture state BEFORE the trigger's destination registers are renamed. Sequence: (1) detect trigger; (2) for conditional branches, check `fe_branch_confidence_high[tid]` — if high AND no interval/serialization trigger this cycle, skip save; (3) stall Rename → save (spec_map + FreeList atomic, per ADR 0003) → resume → rename trigger; (4) `ckpt_seqNum = trigger.seqNum`.

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "save (spec_map + FreeList atomic, per ADR 0003)" claim in step (3) above is superseded — Phase 1 restores RenameMap only; FreeList state is reconstructed by Phase 3 `addReg` (see FreeList_Block_Spec.md §3.2 which says "Removed per ADR 0006").

**Slot allocation (M8):** Circular next-free pointer. Slot pointer increments by 1 (modulo `NumCheckpoints`) after each save. On wrap-around past a still-valid slot, either stall or evict the oldest (implementation choice). `rmap_ckpt_overflow` pulses on wrap-around.

**Overflow (m8):** `rmap_ckpt_overflow` pulses ONLY when an actual save finds no free slot; skipped saves do NOT trigger overflow.

**Implementation note (CONTEXT.md item 17):** In the current PyMTL3 CL model, RenameCL does not yet initiate checkpoint save/restore — branch/interval boundary detection and the confidence-gating path must be added per ADR 0005. Sub-component support exists but is unused. Checkpoint-based squash recovery is MANDATORY per ADR 0005 (no ROB-walk fallback).

---

## 5. Timing

| Operation | Latency | Description |
|-----------|---------|-------------|
| `lookup()` | Combinational | SRAM read plus bypass forwarding. Result available same cycle. |
| `rename()` | Combinational response, registered map update | `new_phys_reg`/`prev_phys_reg` returned combinationally; `spec_map` write visible next cycle. Same-cycle lookups hit the bypass buffer. |
| `setEntry()` | Registered write | Speculative (and architectural, if commit) map write visible next cycle. Same-cycle lookups hit the bypass buffer. |
| Checkpoint save | 1-cycle registered | Per ADR 0003: registered save (Rename stalled during save). `rmap_ckpt_save_done` asserted N+1. |
| Checkpoint restore | 1-cycle registered | `rmap_ckpt_restore_done` asserted N+1; restored map visible at N+1. |

> **CL model:** In the PyMTL3 CL model the map is updated immediately (bypass is implicit), so the checkpoint snapshot captures the post-rename state atomically at end-of-cycle — no snapshot buffer or rename stall is needed. The multi-cycle save consistency analysis (snapshot-buffer vs. stall-rename vs. accept-inconsistency) in gem5 ref §2.9 applies to the RTL target.

> **ADR 0003 atomicity (BOTH RenameMap and FreeList):** Per ADR 0003, the 1-cycle save/restore latency applies to BOTH RenameMap and FreeList, asserted together (same slot ID, same cycle) and completed together.

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "BOTH RenameMap and FreeList" claim above is superseded — Phase 1 restores RenameMap only; FreeList state is reconstructed by Phase 3 `addReg` (see FreeList_Block_Spec.md §3.2 which says "Removed per ADR 0006").

---

## 6. Major Data Flows

### 6.1 Normal Rename Flow

```
Decode → Rename
            │
            ├── lookup(src_arch_reg) → src_phys_reg  ──→ Scoreboard (ready check)
            │
            ├── freeList.getReg(class) → new_phys_reg
            │
            ├── rename(dest_arch_reg) → (new_phys_reg, prev_phys_reg)
            │
            └── RenameMap spec_map updated
                        │
                        ▼
                   Rename → IEW (renamed instruction)
```

### 6.2 Commit Update Flow

```
Commit reads ROB head
            │
            ├── cmt_map_set_req(arch_reg[0..count-1], phys_reg[0..count-1])
            │       with cmt_map_is_commit=1 — ONE bulk call per cycle
            │       ├── spec_map updated
            │       └── arch_map updated
            │
            └── cmt_fl_free_req(prev_phys_reg) → FreeList
```

### 6.3 Squash Recovery Flow

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "atomic with FreeList" text and "restore spec_map + FreeList" in the Phase 1 box of the diagram below are superseded — Phase 1 restores RenameMap only; FreeList state is reconstructed by Phase 3 `addReg` (see FreeList_Block_Spec.md §3.2 which says "Removed per ADR 0006").

```
Commit broadcasts squash at SQ
            │
            ▼
    Phase 1: Checkpoint restore (1 cycle, RenameMap only)
            │   CAM lookup (P8 D7 tag: (rob_idx, gen) extended distance; seqnum diagnostic)
            │   restore spec_map; invalidate bypass + younger ckpts
            │
            ▼
    Phase 2 (OLDEST→YOUNGEST, surviving)  +  Phase 3 (any dir, squashed)  [SIMULTANEOUS]
            │                                        │
            ├── rmap_set_req(arch_reg, new_phys_reg) │  [allocated_new==1]
            │   (allocated_new==1, seqNum in          │
            │    (ckpt_seqNum, SQ])                   ├── cmt_fip_write(new_phys_reg) → Commit
            │                                        │      (allocated_new==1, seqNum > SQ)
            │                                        ├── mark is_squashed=1 → IEW setSquashed()
            │                                        └── scoreboard.setReg(new_phys_reg) [Rename-owned]
            │
            ▼
    Walks done → Commit drains freeingInProgress → FreeList
```

---

## 7. Design Parameters

| Parameter | Description | Typical Value |
|-----------|-------------|---------------|
| `NumRegClasses_renameable` | Renameable register classes | 7 (`Int`, `Float`, `Vec`, `VecElem`, `VecPred`, `Mat`, `CC`) |
| `NumArchRegs[c]` | Architectural registers per class | ISA-defined (e.g., 32–64) |
| `NumPhysRegs[c]` | Physical registers per class | 256–512 |
| `PhysRegIdWidth` | Width of physical register ID | `ceil(log2(max(NumPhysRegs[c])))` |
| `RegIdWidth` | Width of architectural register ID | `RegClassWidth + RegIndexWidth` |
| `MaxWidth` | Max rename width (instructions/cycle) | 4–8 |
| `commitWidth` | Max commit width (instructions/cycle) | 4–8 |
| `MaxSrcRegs` | Max source registers per instruction | 4–8 |
| `MaxDestRegs` | Max destination registers per instruction | 2–4 |
| `SquashWidth` | ROB entries read per cycle during squash walk | 4–8 |
| `RmapSquashWidth` | RenameMap `setEntry` slots per cycle during squash recovery | 4–8 (≤ `SquashWidth`) |
| `NumCheckpoints` | Maximum rename map checkpoint slots | 8–16 |
| `SquashCheckpointInterval` | Instructions between interval checkpoints | 16–32 |
| `MaxPinnedWrites` | Max pinned writes per instruction | ISA-dependent (2–4 scalar, up to 255 for wide SIMD) |

> **Skid-buffer requirement (when `RmapSquashWidth < SquashWidth`):** the ROB produces `SquashWidth` walk entries per cycle but the RenameMap consumes only `RmapSquashWidth`. Rename must buffer the excess in a skid buffer of depth `ceil(SquashWidth / RmapSquashWidth) × (SeqNumWidth + log2(MaxDestRegs+1) × (RegIdWidth + 2 × PhysRegIdWidth))` bits and process them over subsequent cycles. See gem5 ref §3.3.1 and `Rename_Block_Spec.md`.

---

## 8. Correctness Constraints

1. **Class match invariant:** `phys_reg.classValue()` must equal `arch_reg.classValue()` for every `rename()` and `setEntry()`. **Implementation note (CONTEXT.md item 24):** the invariant is not enforced in the current PyMTL3 CL model; the spec is correct.
2. **Commit/squash mutual exclusion:** `rmap_set_*` (squash) and `cmt_map_*` (commit) cannot be active in the same cycle. **Implementation note (CONTEXT.md item 25):** in the current PyMTL3 CL model this mutual exclusion is not enforced at the interface — both `rmap_set_*` and `cmt_map_*` can be called in the same cycle without error. The CL model relies on the caller (Commit/Rename) to honor the exclusion. The RTL implementation should add an assertion or arbiter.
3. **Same-cycle read-after-write:** A `lookup()` for an architectural register renamed or committed in the same cycle must observe the new mapping via the bypass path.
4. **Architectural map shadowing:** The architectural map must only be written when `cmt_map_is_commit` is asserted.
5. **Checkpoint atomicity:** A checkpoint must capture a consistent snapshot of the speculative map (RenameMap only — FreeList checkpoints removed per ADR 0006), including same-cycle renames via the bypass buffer.
6. **Reset ordering:** FreeList initialization must complete before the RenameMap consumes initial architectural mappings.
7. **Checkpoint invalidation after restore:** After restoring checkpoint N, all valid slots `m` of the tid with `ext(m) < ext(N)` (strictly younger by extended distance) must be invalidated (`ckpt_valid[m] = 0`). The seqnum is not a key (ADR 0009).
8. **Forward-replay direction:** Phase 2 walks OLDEST → YOUNGEST to ensure the youngest surviving rename wins per arch register. Phase 3 direction is irrelevant (each entry is independent).

> **Update (ADR o3_control 0006, 2026-07-23):** FreeList no longer has checkpoints. ADR 0003's atomicity applies to RenameMap ONLY. The "speculative map and FreeList state" claim in Constraint 5 above is superseded — a checkpoint now captures a consistent snapshot of the speculative map ONLY; FreeList state is reconstructed by Phase 3 `addReg` (see FreeList_Block_Spec.md §3.2 which says "Removed per ADR 0006").
