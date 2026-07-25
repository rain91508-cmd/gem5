# CL Model Refactoring — Pending Tasks & Design Choices

## Status Overview

| Step | Description | Status | Notes |
|------|-------------|--------|-------|
| 1 | StorageManager pending-buffer-all refactor | **Done** | ADR 0004 |
| 2 | Dynamic lists → fixed-size arrays | **Done** | All predictor files |
| 3 | Dicts → @dataclass | **Done** | bimodal, gshare, tage, indirect_pred, ras, btb |
| 4 | _do_update FSM (multi-cycle commit walk) | **Done** | bpred_unit_cl.py |
| 5 | Double-buffer fetch/decode state | **Deferred** | fetch_cl.py, decode_cl.py |
| 6 | Per-thread fetch I-cache → StorageManagerCL | **Deferred** | per_thread_fetch_cl.py |
| 7 | Interface fixes (BAC layering) | **Done** | bpred_unit_cl.py + bac_cl.py |
| 8 | Dead code cleanup | **Done** | latch_state(), static_inst param |
| 9 | Documentation | **Done** | Power-of-2 asserts, interrupt/trap fix |

## Completed Work Details

### Step 1: StorageManager Pending-Buffer-All

- Added `_ps_*` (pending squash), `_pr_*` (pending release), `_pp_*` (pending pop), `_pc_*` (pending clear), `_prst_*` (pending reset) buffers
- StorageManager's `@update_ff` processes in order: cancel allocs for squashed threads → commit remaining allocs → execute squashes → releases → pops → clears → resets
- Removed `_commit_pending_allocs()` calls from 7 host files (bimodal, gshare, tage, indirect_pred, ras, ftq, bpred_unit)
- Host `@update_ff` no longer calls `squash_to()`, `release_head()`, `pop_front()`, `clear()`, `reset()` explicitly
- **Key invariant**: No same-cycle read-after-write needed — all reads (`get_by_index`, `peek_front`) read committed state from previous cycle

### Step 2: Dynamic Lists → Fixed-Size Arrays

- All `_pending_updates = []` replaced with `_pu_type[]` / `_pu_req[]` / `_pu_count` pattern
- RAS had 3 separate lists (`_pending_stack_writes`, `_pending_squash_to`, `_pending_commits`) → `_pw_*`, `_ps_*`, `_pc_*` arrays
- BPredUnitCL: `_pending_updates` → `_pu_req[]` (sized by `num_threads`), `_pending_squashes` → `_ps_req[]` (sized by 1)
- Fetch priority list: `.append()` guarded by assert `<= max_threads`
- Assertions on overflow (protocol violation, not implementation limit)

### Step 3: Dicts → @dataclass

| File | Dataclass(es) |
|------|---------------|
| `bimodal_cl.py` | `BimodalChkptEntry` |
| `gshare_cl.py` | `GshareChkptEntry` |
| `tage_cl.py` | `TAGETaggedEntry`, `TAGEChkptEntry` |
| `indirect_pred_cl.py` | `IPredTargetEntry`, `IPredChkptEntry` |
| `ras_cl.py` | `RASChkptEntry` |
| `btb_cl.py` | `BTBEntry` |

### Step 4: _do_update FSM

- Replaced single-cycle O(max_hist_depth) loop with multi-cycle FSM processing 1 entry/cycle
- State: `_update_fsm_active[tid]`, `_update_fsm_bb_idx[tid]`
- Squashes cancel active FSM walk for the squashed thread
- New commits extend ongoing walk target (`_update_fsm_bb_idx` updated)
- Method: `_do_update_step(tid)` → returns True when walk completes

### Step 7: Interface Fixes

- BAC layering: `s.bpu.btb.access_req()` → `s.bpu.btb_access_req()` delegation via CalleeIfcCL
- `max_allocs_per_cycle` corrected from `hist_depth=64` to `1` across all 6 predictor files
- `_pu_req` in bpred_unit_cl sized by `num_threads` instead of `max_hist_depth`

### Step 8: Dead Code Cleanup

- Removed `decode_drain_sel` dead code from decode_cl.py (restored after review — port is architecturally required but driver is incomplete)
- Removed `latch_state()` no-op from per_thread_fetch_cl.py
- Removed unused `static_inst` parameter from `build_inst()`

### Step 9: Documentation

- Power-of-2 asserts: RAS depth, fetch_queue_size, num_sets (BTB), max_hist_depth (bpred_unit)
- Interrupt/trap pending: converted to `_next_*` double-buffer with 1-cycle latency
- `_interrupt_pending`/`_trap_pending` now committed in `@update_ff` from `_next_*` wires

## Pending Work (Deferred)

### Step 5: Double-Buffer Fetch/Decode State

**Files**: `fetch_cl.py`, `decode_cl.py`

**Problem**: `_fq_*` (fetch_cl), `_pb_*`/`_dr_*` (decode_cl) state mutated in `@update_once` instead of `@update_ff`.

**ADR**: ADR 0003 (Proposed)

**Approach**:
- Add `_next_fq_*`/`_next_pb_*`/`_next_dr_*` next-state wires
- Methods write to `_next_*`; `@update_ff` commits to `_*`
- CalleeIfcCL pop methods buffer request with 1-cycle latency
- 1-cycle latency on decode-to-rename handshake

**Status**: Deferred. The inline FQ in fetch_cl.py is structurally identical to StorageManagerCL FTQ mode. A future refactoring should replace the inline FQ with a StorageManagerCL instance.

### Step 6: Per-Thread Fetch I-Cache Buffer → StorageManagerCL

**File**: `per_thread_fetch_cl.py`

**Problem**: I-cache linked buffer state modified in-place during combinational phase. Inline linked-list implementation (`_icache_buf_*`) is structurally identical to StorageManagerCL.

**Approach**: Replace inline linked-list with StorageManagerCL sub-component.

**Status**: Deferred. Acknowledged violation — I-cache buffer state modified in combinational phase without double-buffering. Acceptable for now because the buffer is only accessed within the same thread's fetch state machine.

## Design Choices

### 1. Pending Buffer Pattern (ADR 0004)

All CalleeIfcCL methods buffer requests; `@update_ff` processes them. This is the universal pattern for CL discipline.

**Rationale**: PyMTL3 `@update_ff` execution order between components is undefined. By having StorageManager's `@update_ff` handle ALL operations (commit allocs, execute squashes, releases, pops), we eliminate ordering dependencies between host and child `@update_ff` blocks.

### 2. No Same-Cycle Read-After-Write

StorageManager operations that write data (alloc, insert_after) are never read in the same cycle. All reads (`get_by_index`, `peek_front`) access data committed in previous cycles.

**Rationale**: This invariant is what makes the pending-buffer-all pattern work. If a future component needs same-cycle read, this design breaks.

### 3. Fixed-Size Arrays with Assert-on-Overflow

All pending buffers use fixed-size arrays with assertions on overflow.

**Rationale**: Bounds are protocol constraints, not implementation limits. If a caller exceeds the bound, it's a protocol violation that should fail fast.

### 4. Multi-Cycle Commit Walk FSM

The history walk processes 1 entry per cycle instead of up to max_hist_depth entries.

**Rationale**: Reduces pending buffer bounds from max_hist_depth+4 to ~4. Partial training during the walk is acceptable (performance impact, not correctness).

### 5. BAC Layering

BAC accesses BTB through BPredUnitCL delegation (`s.bpu.btb_access_req()`) instead of direct sub-component access (`s.bpu.btb.access_req()`).

**Rationale**: BAC should not reach through BPU to access sub-sub-components. This violates encapsulation and creates tight coupling.

### 6. Interrupt/Trap 1-Cycle Latency

`_interrupt_pending` and `_trap_pending` use the `_next_*` double-buffer pattern with 1-cycle latency.

**Rationale**: Interrupt latency is architecturally invisible (interrupts are not precise in this model). The 1-cycle delay is acceptable.

### 7. max_allocs_per_cycle = 1

All predictor StorageManager instances have `max_allocs_per_cycle=1`.

**Rationale**: Each CalleeIfcCL method is called at most once per cycle (1 lookup/cycle → 1 alloc/cycle). The old value of `hist_depth=64` was copied from `depth` without analysis.

## Known Issues

1. **decode_drain_sel port**: The port is architecturally required (Spec Change 7: pull model) and wired through `frontend_cl.py`. However, `_select_drain_thread()` in decode_cl.py is never called — the driver side was never integrated. Tests drive `fe.fetch.decode_drain_sel()` directly.
2. **Fetch→Decode handshake**: Without the pull model driver, instructions accumulate in the shared FQ and never reach decode. Tests work by bypassing decode's selection logic.
3. **I-cache buffer**: Inline linked-list in per_thread_fetch_cl.py is not StorageManagerCL. Acceptable for now but should be refactored.
4. **Fetch/decode state discipline**: `_fq_*`, `_pb_*`, `_dr_*` state mutated in `@update_once`. ADR 0003 proposed but deferred.
