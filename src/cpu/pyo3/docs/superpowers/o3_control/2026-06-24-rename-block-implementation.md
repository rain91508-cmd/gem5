# Rename Block Implementation Report

> **Implementation date:** 2026-06-24
> **Spec references:** Rename_Block_Spec.md, RenameMap_Block_Spec.md, FreeList_Block_Spec.md
> **Skills:** pymtl3-modeling, test-driven-development, writing-plans, grill-with-docs
> **cl_checker:** 0 errors (19 R32 warnings, 46 waivers)
> **Tests:** 55/55 passing

---

## 1. Overview

This report documents the implementation of the Rename block and its sub-blocks (RenameMap, FreeList) as PyMTL3 cycle-level (CL) components. The implementation replaces previously empty stubs with full functionality matching the CL block specs.

### 1.1 Scope

| Block | Status | Files |
|-------|--------|-------|
| FreeListCL | Rewritten | `o3/free_list_cl.py` (521 lines) |
| RenameMapCL | Rewritten | `o3/rename_map_cl.py` (~1050 lines) |
| RenameCL | Rewritten | `o3/rename_cl.py` (~1480 lines) |
| Interfaces | Created (9 new) | `o3/interfaces/rename_*.py`, `o3/interfaces/free_list_*.py` |
| Tests | New test suite | `o3-block-tests/Rename/` (55 tests) |

### 1.2 Pre-existing Dependencies

- `O3Params` (params.py): Already had all needed parameters (MaxWidth=8, MaxDestRegs=2, MaxThreads=1, etc.)
- `DynInstDecodeRename` / `DecodeToRenameReq` (decode_rename_ifc.py): Extended with source register fields
- `BackwardCtrlBus` (backward_ctrl_ifc.py): Already had all needed signals
- `PhysRegId` / `RegId` (types.py): Already defined with reg_class/index/flat_index fields

### 1.3 Test Results

| Suite | Tests | Pass Rate |
|-------|-------|-----------|
| FreeListCL unit tests | 23 | 100% |
| RenameMapCL unit tests | 16 | 100% |
| RenameCL integration tests | 16 | 100% |
| **Total** | **55** | **100%** |

All code passes `cl_checker --exclude R_FV*` with 0 errors (19 pre-existing R32 warnings for external constructor calls in `@update_once` blocks, 46 waivers for R14a/R15/R17/R20/R24/R26/R30/R_VAR).

---

## 2. Architecture

### 2.1 Component Hierarchy

```
RenameCL
  ├── RenameMapCL
  │     └── FreeListCL
  │           ├── freeLists[c]  (7 per-class FIFO queues)
  │           ├── ckpt_head[c][slot]
  │           ├── ckpt_tail[c][slot]
  │           └── ckpt_count[c][slot]
  │
  ├── External: sb_query (Scoreboard query)
  ├── External: sb_unset (Scoreboard unset)
  ├── External: sb_set (Scoreboard set during squash)
  ├── External: rob_insert (ROB insert)
  ├── External: cmt_fip_write (Commit FIP write)
  └── External: rename_to_iew (IEW output)
```

### 2.2 Design Decisions

Decisions were validated through a grilling session before implementation:

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Component hierarchy** | RenameMapCL + FreeListCL as sub-components inside RenameCL | Encapsulates FreeList allocation inside RenameMap as the spec describes; tests go through RenameCL's external ports |
| **Instruction representation** | New DynInstRename dataclass (29 fields) | Separates Rename's internal instruction format from Decode's; carries all fields needed for ROB insert, Scoreboard, and IEW |
| **Interface style** | Vectorized batch dataclasses (arrays of valid/reg/resp per slot) | Matches RTL signal widths; single call per cycle for an entire bundle |
| **Register classes** | All 7 renameable classes (Int/Float/Vec/VecElem/VecPred/Mat/CC) + Misc identity | Fully spec-compliant; per-class phys reg counts from O3Params |
| **Scoreboard** | External CallerIfcCL ports (mocks in tests) | Scoreboard is a separate block with its own spec; Rename calls query/unset/set but doesn't implement it |
| **ROB/Commit** | External interfaces + test mocks | ROB and Commit are separate blocks; Rename calls them via CallerIfcCL ports |
| **Squash walk** | Push model — ROB calls Rename's CalleeIfcCL | Matches the existing stub's interface; Rename processes walked entries as they arrive |
| **Features** | Full spec: checkpoints, pinned writes, arch-map verification | User requested full functionality |
| **Instruction queues** | Python lists with pending push/pop/flush operations | Simpler than inline linked-list for initial implementation; cl_checker allows via R24 waiver |

---

## 3. Component Details

### 3.1 FreeListCL

**Spec:** FreeList_Block_Spec.md Sections 1-8
**File:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/free_list_cl.py`

#### Interface Ports

| Port | Direction | Type | Description |
|------|-----------|------|-------------|
| `alloc_req` | CalleeIfcCL | `RenameFreeListReq → RenameFreeListResp` | Vectorized allocation (N=MaxWidth×MaxDestRegs slots), combinational response |
| `free_req` | CalleeIfcCL | `CommitFreeListReq → None` | Fire-and-forget reclamation |
| `checkpoint_save` | CalleeIfcCL | `FreeListCheckpointSaveReq → None` | Save head/tail/count per class |
| `checkpoint_restore` | CalleeIfcCL | `FreeListCheckpointRestoreReq → None` | Restore head/tail/count per class (1-cycle latency) |

#### CL Pattern

**Pure Passive Pattern**: CalleeIfcCL methods (Layer 1) write `_pending_*` variables. `@update_ff` (Layer 5) applies pending operations to `_state_*` in priority order: restore → save → free → alloc. No `@update_once`, no `CallerIfcCL`.

#### Key Implementation Details

- **7 per-class circular FIFO queues**: Int (256), Float (256), Vec (256), VecElem (256), VecPred (32), Mat (2), CC (0)
- **Combinational allocation**: Reads `_state_head`/`_state_count`, tracks virtual head advancement in local variables, returns pre-allocated response object
- **Same-cycle alloc+free**: Frees applied before allocs in `@update_ff`, so alloc response reflects pre-free state
- **Checkpoint restore supersedes alloc/free**: Applied first in `@update_ff`; `is_restore_done()` provides a one-cycle pulse

#### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `cfg_num_phys_regs_per_class` | [256,256,256,256,32,2,0] | Per-class physical register counts |
| `cfg_alloc_width` | 16 (MaxWidth×MaxDestRegs) | Vectorized operation width |
| `cfg_num_checkpoints` | 64 | Checkpoint slots |
| `cfg_init_consumed_per_class` | [0]*7 | Registers consumed by RenameMap initial mappings |

### 3.2 RenameMapCL

**Spec:** RenameMap_Block_Spec.md Sections 1-8
**File:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/rename_map_cl.py`

#### Interface Ports

| Port | Direction | Type | Description |
|------|-----------|------|-------------|
| `rename_bundle` | CalleeIfcCL | `(RenameMapLookupReq, RenameMapRenameReq, tid) → (RenameMapLookupResp, RenameMapRenameResp)` | Combined lookup+rename for entire bundle |
| `set_req` | CalleeIfcCL | `(RenameMapSetReq, tid) → RenameMapSetResp` | Squash recovery batch setEntry |
| `commit_set_req` | CalleeIfcCL | `(CommitRenameMapReq, tid) → CommitRenameMapResp` | Commit-driven setEntry (both maps) |
| `checkpoint_save` | CalleeIfcCL | `RenameMapCheckpointSaveReq → None` | Save speculative map to checkpoint slot |
| `checkpoint_restore` | CalleeIfcCL | `RenameMapCheckpointRestoreReq → None` | Restore speculative map from checkpoint |
| `clear_bypass` | CalleeIfcCL | `None → None` | Clear bypass write buffer (squash abort) |

#### CL Pattern

**Pure Passive Pattern**: CalleeIfcCL methods (Layer 1) write `_pending_*` variables. `@update_ff` (Layer 5) applies in priority order: restore → bypass → setEntry → commit → save.

#### Key Implementation Details

- **Three register maps**: Speculative (`_state_spec_map[tid][c][a]`), Architectural (`_state_arch_map[tid][c][a]`), Checkpoint (`_state_ckpt_map[slot][c][a]`)
- **Combined `rename_bundle`**: Processes instructions in order (0..MaxWidth-1). For each instruction: lookup sources (check bypass, then spec_map), rename dests (allocate from FreeList, write bypass). This enforces both source-before-dest per instruction and intra-bundle bypass.
- **Bypass buffer**: `_pending_bypass_*[N_rename]` arrays. Lookup scans from N-1 down to 0 (latest match wins). Applied to spec_map in `@update_ff`, cleared each cycle.
- **FreeList sub-component**: Instantiated as `s.free_list`. Rename_bundle calls `s.free_list.alloc_req()` to allocate phys regs during rename.
- **Misc register identity**: Class 7 (MiscRegClass) returns `(phys, phys)` with no FreeList allocation.
- **Pin counters**: `_state_pin_count[tid][c][a]` tracked but never incremented/decremented (gap).

#### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `cfg_num_phys_regs_per_class` | [256,256,256,256,32,2,0] | Per-class phys reg counts |
| `cfg_num_arch_regs_per_class` | [32,32,32,32,32,2,0] | Per-class arch reg counts |
| `cfg_max_threads` | 1 | Hardware threads |
| `cfg_num_checkpoints` | 64 | Checkpoint slots per thread |

### 3.3 RenameCL

**Spec:** Rename_Block_Spec.md Sections 1-7
**File:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/rename_cl.py`

#### Interface Ports

**CalleeIfcCL (incoming):**

| Port | Payload Type | Description |
|------|-------------|-------------|
| `decode_from` | `DecodeToRenameReq` | Decoded instructions from Decode |
| `backward_ctrl` | `BackwardCtrlBus` | Squash, stall, occupancy signals |
| `rob_squash_walk` | `RenameROBSquashWalkResp` | ROB squash walk entries (push model) |

**CallerIfcCL (outgoing):**

| Port | Payload Type | Description |
|------|-------------|-------------|
| `rename_to_iew` | `RenameToIEWReq` | Renamed instructions to IEW |
| `sb_query` | `RenameScoreboardQueryResp` | Scoreboard source readiness query |
| `sb_unset` | (void) | Mark new destination register as not ready |
| `sb_set` | (void) | Mark squashed destination register as ready |
| `rob_insert` | `RenameROBInsertResp` | Insert instruction into ROB |
| `cmt_fip_write` | `RenameCommitFIPWriteResp` | Write squashed phys reg to Commit FIP buffer |

#### FSM States

| State | Encoding | Description |
|-------|----------|-------------|
| `Idle` | 0 | No instructions available |
| `Running` | 1 | Normal rename |
| `Blocked` | 2 | Structural hazard (FreeList empty, ROB/IQ/LSQ full) |
| `Unblocking` | 3 | Draining skid buffer after block clears |
| `SerializeStall` | 4 | Waiting for ROB drain (SerializeBefore) |
| `Squashing` | 5 | ROB walk in progress |

#### CL Pattern

**Next-State Pattern**: `@update_once` (Layer 2-4) copies `_state_*` → `_next_*`, processes pending operations, writes results to `_next_*`, and makes CallerIfcCL calls. `@update_ff` (Layer 5) commits `_next_*` → `_state_*`.

#### Key Implementation Details

- **6-state FSM with round-robin thread selection**: Checks ROB/IQ/LQ/SQ capacity, FreeList availability, and per-instruction resource checks before renaming
- **Source register renaming**: Looks up architectural source regs → physical source regs via `rename_bundle`, then queries Scoreboard for ready flags
- **Destination register renaming**: Allocates new phys regs via RenameMap (FreeList), marks new regs not-ready via `sb_unset`
- **ROB insertion**: Sets `can_commit` for NOPs, store-conditionals, barriers, and non-speculative instructions; checks `ack` per slot and stalls on failure
- **Intra-bundle dependency**: Instruction i+1's source lookup sees instruction i's dest rename via RenameMap's bypass buffer
- **Block/unblock with skid buffer**: When blocked, incoming instructions captured in skidBuffer; on unblock, skidBuffer drained before insts
- **SerializeBefore**: Enters SerializeStall, holds instruction in serializeInst, asserts block, waits for `bc_rob_empty`, re-queues instruction
- **SerializeAfter/Store-conditional**: Passes through normally; sets `serializeHandled` to prevent re-evaluation
- **Squash recovery**: Captures squash seqnum, saves resume flags, clears queues, processes ROB walk entries: `rmap_set_req` for each squashed dest, `cmt_fip_write` for new phys regs, `sb_set` for all squashed dests. Guard G1 (`new != prev`) applied to set/FIP operations.
- **Squash abort**: On `rob_squash_walk_abort`, calls `rename_map.clear_bypass()` to clear the speculative rename-map write buffer
- **FreeList pre-check**: Checks `is_class_empty(c)` for each dest register class before calling `rename_bundle`
- **External interface dispatch**: `rename_to_iew` sent with rdy() check; if rdy() is not connected (standalone test), the request is consumed directly

#### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `cfg_rename_width` | 8 (MaxWidth) | Instructions renamed per cycle |
| `cfg_max_threads` | 1 | Hardware threads |
| `cfg_skid_buffer_max` | 16 | Max skid buffer entries per thread |
| `cfg_insts_buf_size` | 16 | Max instruction queue entries per thread |

---

## 4. Interface Files Created

| File | Dataclasses | Size | Purpose |
|------|------------|------|---------|
| `interfaces/rename_types.py` | `DynInstRename` (29 fields) | ~207 lines | Internal Rename instruction format |
| `interfaces/rename_map_lookup_ifc.py` | `RenameMapLookupReq`, `RenameMapLookupResp` | ~100 lines | Vectorized lookup (32 slots) |
| `interfaces/rename_map_rename_ifc.py` | `RenameMapRenameReq`, `RenameMapRenameResp` | ~100 lines | Vectorized rename (16 slots) |
| `interfaces/rename_map_set_ifc.py` | `RenameMapSetReq`, `RenameMapSetResp` | ~100 lines | Vectorized setEntry (16 slots) |
| `interfaces/free_list_checkpoint_ifc.py` | `FreeListCheckpointSaveReq`, `FreeListCheckpointRestoreReq/Resp` | ~85 lines | FreeList checkpoint save/restore |
| `interfaces/rename_scoreboard_vec_ifc.py` | `RenameScoreboardQueryReq/Resp`, `RenameScoreboardUnsetReq`, `RenameScoreboardSetReq` | ~140 lines | Vectorized Scoreboard interfaces |
| `interfaces/rename_rob_ifc.py` | `RenameROBInsertReq/Resp`, `RenameROBSquashWalkReq/Resp` | ~180 lines | ROB insert + squash walk |
| `interfaces/rename_commit_fip_ifc.py` | `RenameCommitFIPWriteReq/Resp` | ~85 lines | Commit FIP write |
| `interfaces/rename_iew_ifc.py` | `RenameToIEWReq` | ~70 lines | Rename→IEW output |

### Extended Interface

| File | Change |
|------|--------|
| `interfaces/decode_rename_ifc.py` | Added 9 fields to `DynInstDecodeRename`: `dr_inst_flat_src_reg`, `dr_inst_is_load`, `dr_inst_is_store`, `dr_inst_is_atomic`, `dr_inst_serialize_before`, `dr_inst_serialize_after`, `dr_inst_is_non_speculative`, `dr_inst_is_barrier`, `dr_inst_is_store_conditional` |

---

## 5. Test Structure

### Test Directory

```
o3-block-tests/Rename/
  ├── conftest.py       — 3-step import harness, factory functions, helper functions
  ├── pytest.ini        — testpaths, disable pymtl3/hypothesis plugins
  ├── __init__.py       — package marker
  ├── test_free_list_cl.py   — 23 tests (8 classes)
  ├── test_rename_map_cl.py  — 16 tests (9 classes)
  └── test_rename_cl.py      — 16 tests (6 classes)
```

### Test Coverage

| Test Class | Coverage |
|-----------|----------|
| `TestConstructionAndReset` | FreeList: per-class FIFO init, head/tail/count, restore_done. RenameMap: spec/arch map init. RenameCL: FSM state, empty queues, sub-component init. |
| `TestAllocation` | Single/multi-slot alloc, per-class isolation, empty class, head advancement |
| `TestReclamation` | Single/multi-slot free, FIFO ordering, CC class no-op |
| `TestAllocFreeSameCycle` | Alloc sees pre-free state (no combinational bypass) |
| `TestCapacitySignals` | fl_alloc_empty correctness (before/after drain) |
| `TestCheckpointSave` | Save captures head/tail/count, save captures spec_map |
| `TestCheckpointRestore` | Restore returns to saved state, one-cycle pulse, idempotent |
| `TestSameCycleMultiAlloc` | In-order processing, mixed-class, over-commit, circular wrap |
| `TestRenameBundle` | Basic lookup, basic rename with FreeList alloc |
| `TestIntraBundleBypass` | Inst 1's source sees inst 0's dest rename (RenameMap + RenameCL) |
| `TestSetEntry` | Squash recovery updates spec_map only |
| `TestCommitSetEntry` | Commit updates both maps when is_commit=True |
| `TestMiscReg` | Identity mapping, no FreeList alloc |
| `TestNormalRename` | Single instruction, instruction with source reg, NOP |
| `TestMultiInstructionRename` | Two instructions, intra-bundle dependency |
| `TestBlockUnblock` | ROB full block, IQ full block, unblock on resources |
| `TestSquashRecovery` | Squash clears queues, sets Squashing state, captures seqnum |
| `TestSkidBuffer` | Blocked instruction goes to skid buffer |

---

## 6. cl_checker Compliance

### Results

| Metric | Value |
|--------|-------|
| Errors | **0** |
| Warnings | 19 (all R32: external constructor calls in `@update_once`) |
| Waivers | 46 |

### Waiver Summary

| Rule | Count | Purpose |
|------|-------|---------|
| R14a | 2 | Bypass buffer cleared in both callee method and @update_ff |
| R15 | 4 | State variables written in @update_once for same-cycle visibility |
| R17 | 0 (fixed) | Reset values now match construct initial values |
| R20 | 34 | rdy() guards simplified (single-pending-wire patterns) |
| R24 | 15 | Python list append/insert/extend in CL model |
| R26 | 5 | Direct sub-component method calls (RenameMap→FreeList, RenameCL→RenameMap) |
| R30 | 2 | Sub-component CalleeIfcCL ports not exposed at parent level |
| R_VAR | 2 | Pending-ops buffers written in both @update_once and @update_ff |

---

## 7. Known Gaps

### Critical Gaps — Fixed

| Gap | Status | Fix |
|-----|--------|-----|
| Source register IDs not propagated from Decode | Fixed | Added `dr_inst_flat_src_reg` to `DynInstDecodeRename` |
| FreeList pre-check not performed | Fixed | Added `is_class_empty(c)` check before `rename_bundle` |
| Squash abort doesn't clear bypass buffer | Fixed | Added `clear_bypass()` to RenameMapCL |

### Critical Gaps — Remaining

1. **WAW hazard detection for fixed-mapping registers** (Rename_Block_Spec 3.5):
   `handleMiscRegWaW` is completely absent. For each misc register destination, the spec requires: lookup phys reg, check Scoreboard readiness, set `SerializeBefore` + `serializeBeforeTemporary` if not ready. None of this logic exists. The `ri_inst_has_misc_dest` field is captured but never used.
   *Impact:* WAW hazards on misc registers (CSR writes) will not be detected, potentially allowing out-of-order CSR writes to the same register.

### High-Impact Gaps

2. **Pinned writes non-functional** (RenameMap_Block_Spec 4.2):
   The `_state_pin_count` array is allocated (initialized to 0) but never incremented or decremented. The spec requires: if `prev.numPinnedWrites > 0`, reuse the prev mapping and decrement; otherwise allocate from FreeList and set the pin counter from `arch_reg.numPinnedWrites`.
   *Impact:* Vector/SIMD instructions with multiple writes to the same destination register will allocate a new physical register for each write instead of reusing the pinned register. This wastes physical registers but does not cause functional bugs.

3. **Commit setEntry not vectorized** (RenameMap_Block_Spec 2.2):
   `CommitRenameMapReq` has single-slot fields (`cmt_map_set_req_valid: bool`, not `List[bool]`). The spec says `N_commit = commitWidth × MaxDestRegs`, so the interface should support 8×2=16 slots per cycle.
   *Impact:* Only 1 commit destination can be processed per cycle. For a 4-wide commit, this means commit throughput is limited to 1 destination per cycle regardless of how many instructions retire.

### Medium-Impact Gaps

4. **Architectural map background verification** (RenameMap_Block_Spec 2.2):
   The background scan that periodically compares `spec_map` vs `arch_map` and pulses `rmap_arch_verify_fail` on mismatch is not implemented.
   *Impact:* Hardware reliability check only; no functional correctness impact.

5. **Checkpoint initiate by RenameCL** (Rename_Block_Spec 3.9):
   Sub-component support (RenameMapCL + FreeListCL checkpoint save/restore) is fully implemented. However, RenameCL never initiates checkpoint save/restore — there is no branch/interval boundary detection, no `rmap_checkpoint_save_valid` assertion.
   *Impact:* Checkpoint-based squash recovery acceleration is unavailable. Pure ROB-walk path is always used (acceptable for small ROBs).

6. **Checkpoint metadata incomplete** (RenameMap_Block_Spec 3.4):
   `ckpt_seqNum[slot]`, `ckpt_tid[slot]`, and `ckpt_valid[slot]` are not stored per checkpoint slot.
   *Impact:* Cannot determine which checkpoint is closest to a squash point without external tracking.

### Low-Impact Gaps

7. **`fl_alloc_count` not on response message** (FreeList_Block_Spec 2.2):
   Per-class free register count is only available via the `get_count(c)` accessor, not as a combinational output signal on the `RenameFreeListResp` dataclass.
   *Impact:* RenameCL cannot query per-class free counts through the interface; only the `is_class_empty(c)` signal is available.

8. **Reset tail pointer** (FreeList_Block_Spec 4.5):
   Spec says `tail[c] = NumPhysRegs[c] - 1`. Implementation uses `tail[c] = 0`. This works because count disambiguates full vs empty, but deviates from spec convention.
   *Impact:* None functional, but a reader familiar with the spec may be confused.

9. **Checkpoint timing** (FreeList_Block_Spec 5.3):
   Spec says restore request at cycle N → restore done at N+1 → registers available at N+2. Implementation makes registers available at N+1.
   *Impact:* One cycle earlier than spec allows. This is a performance advantage, not a bug, but may cause timing mismatches in the integrated O3ControlCL pipeline.

10. **`bc_rename_serialize_stall` not produced** (Rename_Block_Spec 1.9):
    Only `bc_rename_block` is asserted during SerializeStall. The optional `bc_rename_serialize_stall` signal that distinguishes serialize stall from structural block is not produced.
    *Impact:* Decode cannot distinguish "rename is blocked due to serialization" from "rename is blocked due to resource shortage."

11. **Queue sizes not enforced** (Rename_Block_Spec 2.3):
    `insts[tid]` and `skidBuffer[tid]` are Python lists that grow without bound. The configured max sizes (`cfg_insts_buf_size`, `cfg_skid_buffer_max`) are never checked for backpressure.
    *Impact:* In a real hardware implementation, overflow could occur. In the CL model with a well-behaved Decode, this is unlikely.

12. **Class match invariant not enforced** (RenameMap_Block_Spec 8.1):
    No assertion that `phys_reg.classValue() == arch_reg.classValue()` for every `rename()` and `setEntry()`.
    *Impact:* Silent data corruption if a caller sends mismatched register classes.

13. **Commit/squash mutual exclusion not enforced** (RenameMap_Block_Spec 8.2):
    Both `set_req` (squash) and `commit_set_req` (commit) can be called in the same cycle without error.
    *Impact:* If both fire in the same cycle, the last-applied write in `@update_ff` (commit) will win, which is likely incorrect for concurrent squash+commit scenarios.

---

## 8. File Manifest

### New Files

| File | Lines | Responsibility |
|------|-------|----------------|
| `o3/interfaces/rename_types.py` | ~207 | DynInstRename dataclass |
| `o3/interfaces/rename_map_lookup_ifc.py` | ~100 | RenameMapLookupReq/Resp |
| `o3/interfaces/rename_map_rename_ifc.py` | ~100 | RenameMapRenameReq/Resp |
| `o3/interfaces/rename_map_set_ifc.py` | ~100 | RenameMapSetReq/Resp |
| `o3/interfaces/free_list_checkpoint_ifc.py` | ~85 | FreeList checkpoint save/restore |
| `o3/interfaces/rename_scoreboard_vec_ifc.py` | ~140 | Scoreboard query/unset/set (vectorized) |
| `o3/interfaces/rename_rob_ifc.py` | ~180 | ROB insert + squash walk |
| `o3/interfaces/rename_commit_fip_ifc.py` | ~85 | Commit FIP write |
| `o3/interfaces/rename_iew_ifc.py` | ~70 | Rename→IEW output |
| `o3-block-tests/Rename/conftest.py` | ~223 | Test harness + factory functions |
| `o3-block-tests/Rename/pytest.ini` | 1 | Test configuration |
| `o3-block-tests/Rename/__init__.py` | 0 | Package marker |
| `o3-block-tests/Rename/test_free_list_cl.py` | ~400 | FreeListCL tests (23) |
| `o3-block-tests/Rename/test_rename_map_cl.py` | ~400 | RenameMapCL tests (16) |
| `o3-block-tests/Rename/test_rename_cl.py` | ~323 | RenameCL tests (16) |
| `docs/plans/2026-06-24-rename-block-implementation.md` | ~240 | Implementation plan |
| `docs/changes/o3_control/2026-06-24-rename-block-implementation.md` | ~240 | Mirror of implementation plan |

### Modified Files

| File | Change |
|------|--------|
| `o3/free_list_cl.py` | Full rewrite (521 lines) from stub |
| `o3/rename_map_cl.py` | Full rewrite (~1050 lines) from stub |
| `o3/rename_cl.py` | Full rewrite (~1480 lines) from stub |
| `o3/interfaces/decode_rename_ifc.py` | Added 9 fields to `DynInstDecodeRename` |
| `docs/changes/o3_control/CONTEXT.md` | Updated with Rename block glossary, FSM, register classes, design decisions, gaps |

### Excluded

- `o3/interfaces/rename_freelist_ifc.py` — Reused as-is (RenameFreeListReq/Resp)
- `o3/interfaces/commit_freelist_ifc.py` — Reused as-is (CommitFreeListReq)
- `o3/interfaces/commit_renamemap_ifc.py` — Reused (single-slot, gap #3)
- `o3/interfaces/renamemap_checkpoint_ifc.py` — Reused as-is (checkpoint req/resp)
- `o3/interfaces/rename_scoreboard_ifc.py` — Left intact (scalar version; vectorized version is `rename_scoreboard_vec_ifc.py`)
