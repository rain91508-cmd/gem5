# O3 CL Model Refactoring — Domain Context

## Glossary

### State Update Patterns

- **Two-Phase Allocation (Reserve-Then-Commit)**: `alloc()`/`push_back()`/`insert_after()` only reserve an index and buffer data in `_pa_*`/`_pi_*` arrays. The actual SRAM write and linked list update happen in `_commit_pending_allocs()`, called from `@update_ff`. This is CORRECT CL discipline: combinational methods only touch pending buffer state; `@update_ff` updates persistent state (`free_head`, `data[]`, `_head[]`, `_tail[]`, `_next_ptr[]`).
- **_next_/_reg_ Pattern**: `_next_*` are next-state wires written by combinational methods; `_reg_*` is registered state written only by `@update_ff`. `_next_*` is committed to `_reg_*` in `@update_ff`. This is correct CL discipline, not "multiple writers."
- **Pending Buffer Pattern**: CalleeIfcCL methods buffer requests in pending variables; `@update_ff` processes them. Adds 0 or 1 cycle latency depending on whether the result is needed same-cycle.
- **Double-Buffer Pattern**: Registered state (`_*`) and next-state (`_next_*`) copies. Methods write to `_next_*`; `@update_ff` commits to `_*`. Used for fetch queues, decode buffers, and per-thread fetch state.

### StorageManagerCL Concepts

- **BPU Mode** (`support_squash_at_idx=True`): Per-thread linked lists with O(1) squash_to. `_count[]` is NOT maintained. Used by predictor checkpoints.
- **FTQ Mode** (`support_squash_at_idx=False`): Per-thread FIFO with pop_front/push_back. `_count[]` IS maintained. Used by FTQ.
- **Pending-Buffer-All (implemented in ADR 0004)**: ALL CalleeIfcCL methods (including `squash_to`, `release_head`, `pop_front`, `clear`, `reset`) use the pending buffer pattern. StorageManager's `@update_ff` processes everything in order: cancel allocs for squashed threads → commit remaining allocs → execute squashes → releases → pops → clears → resets. Host `@update_ff` does NOT call `_commit_pending_allocs()` or mutation methods explicitly.

### Component Roles

- **BPredUnitCL**: Branch prediction unit. Orchestrates BTB, conditional predictors, RAS, indirect predictor, and history buffer. Parent of all predictor sub-components.
- **BACCL**: Branch Address Calculator. Calls BPU for predictions and updates. Should NOT reach through BPU to access sub-sub-components (e.g., `s.bpu.btb`).
- **StorageManagerCL**: Unified linked-list SRAM with per-thread head/tail pointers. Used by all predictor components for checkpoint storage and by FTQ for fetch target storage.

## Completed Refactoring

### Step 1: StorageManager Pending-Buffer-All (ADR 0004)

- Added `_ps_*` (pending squash), `_pr_*` (pending release), `_pp_*` (pending pop), `_pc_*` (pending clear), `_prst_*` (pending reset) buffers
- StorageManager's `@update_ff` processes in order: cancel → commit → squash → release → pop → clear → reset
- Removed `_commit_pending_allocs()` calls from 7 host files
- Host `@update_ff` no longer calls mutation methods explicitly
- Key invariant: No same-cycle read-after-write

### Step 2: Dynamic Lists → Fixed-Size Arrays

- All `_pending_updates = []` replaced with `_pu_type[]` / `_pu_req[]` / `_pu_count` pattern
- RAS: 3 separate lists → `_pw_*`, `_ps_*`, `_pc_*` arrays
- BPredUnitCL: `_pending_updates` → `_pu_req[]` (sized by `num_threads`), `_pending_squashes` → `_ps_req[]` (sized by 1)
- Assertions on overflow (protocol violation)

### Step 3: Dicts → @dataclass

All checkpoint/target entry dicts converted to per-predictor `@dataclass` types: `BimodalChkptEntry`, `GshareChkptEntry`, `TAGETaggedEntry`/`TAGEChkptEntry`, `IPredTargetEntry`/`IPredChkptEntry`, `RASChkptEntry`, `BTBEntry`.

### Step 4: _do_update FSM

- Single-cycle O(max_hist_depth) loop → multi-cycle FSM (1 entry/cycle)
- State: `_update_fsm_active[tid]`, `_update_fsm_bb_idx[tid]`
- Squashes cancel active walk; new commits extend walk target

### Step 7: Interface Fixes

- BAC layering: `s.bpu.btb.access_req()` → `s.bpu.btb_access_req()` delegation
- `max_allocs_per_cycle` corrected from `hist_depth=64` to `1` across all 6 predictor files

### Step 8: Dead Code Cleanup

- Removed `latch_state()` no-op, unused `static_inst` parameter

### Step 9: Documentation

- Power-of-2 asserts: RAS depth, fetch_queue_size, num_sets (BTB), max_hist_depth (bpred_unit)
- Interrupt/trap pending: `_next_*` double-buffer with 1-cycle latency

### Step 10: 5-Layer CL Design Pattern Compliance

Applied the 5-layer decomposition to all frontend and sub-predictor components:

**Level B — Sub-predictor Layer 4 (@update_once) added:**
- `btb_cl.py`, `gshare_cl.py`, `bimodal_cl.py`, `tage_cl.py`, `ras_cl.py`
- Added `_next_*` state wires for all persistent state
- Added `@update_once up_process` block that reads `pending_*` and writes `_next_*`
- `@update_ff` now ONLY: resets OR commits `_next_*` → `state_*`
- No interface calls, no complex logic in Layer 5

**Level A — Known CL discipline violations fixed:**
- `fetch_cl.py`: FQ operations (`_fq_push/pop/flush`) buffer to `_pending_fq_*`. `@update_ff` applies after committing `_next_*` → state.
- `decode_cl.py`: PB/DR operations (`_pb_*`, `_dr_*`) buffer to `_pending_pb_*`/`_pending_dr_*`. `_dr_pop_method` (CalleeIfcCL) now buffers instead of directly mutating state. `@update_ff` applies all pending ops.

**Key invariants established:**
- Layer 1 (CalleeIfcCL): reads `state_*`, stores to `pending_*`
- Layer 4 (@update_once): reads `pending_*`, writes `_next_*`
- Layer 5 (@update_ff): ONLY reset or commit `_next_*` → `state_*`
- `@update_ff` MUST NOT clear `pending_*` buffers (set by Layer 1, consumed by Layer 4; `@update_ff` runs BEFORE `@update_once` in CL mode)
- Inline StorageManager arrays (`_fq_*`, `_pb_*`, `_dr_*`) use pending-ops pattern (track counts, walk linked list for same-cycle multi-op visibility) rather than full `_next_`/`_reg_` copies

## Pending Refactoring (Deferred)

### Step 6: Per-Thread Fetch I-Cache Buffer → StorageManagerCL

- Inline linked-list in per_thread_fetch_cl.py structurally identical to StorageManagerCL
- Acknowledged violation — I-cache buffer state modified in combinational phase

## Priority Ordering for Simultaneous Operations

Per-state priority when multiple operations arrive in the same cycle:

**GHR (Global History Register):**
- `squash_to_req` > `update_hist_req` (squash discards speculative update)
- `train_req` does NOT modify GHR (independent)

**Checkpoint SRAM (StorageManager):**
- `train_req` (release_head) > `squash_to_req` (free chain) > `update_hist_req` (alloc)
- Rationale: train releases the head entry first; squash_to then frees from anchor to the new head; alloc adds after squash

**Predictor Counters (bimodal/tage tables):**
- `train_req` only modifier; no conflict with squash_to or update_hist

## Known Issues

1. **decode_drain_sel port**: Architecturally required (Spec Change 7: pull model) and wired through `frontend_cl.py`. However, `_select_drain_thread()` in decode_cl.py is never called — the driver side was never integrated. Tests drive `fe.fetch.decode_drain_sel()` directly.
2. **Fetch→Decode handshake**: Without the pull model driver, instructions accumulate in the shared FQ and never reach decode. Tests work by bypassing decode's selection logic.
3. **I-cache buffer**: Inline linked-list in per_thread_fetch_cl.py not yet StorageManagerCL.
4. **Fetch/decode state discipline**: `_fq_*`, `_pb_*`, `_dr_*` state mutated in `@update_once`. ADR 0003 proposed but deferred.
