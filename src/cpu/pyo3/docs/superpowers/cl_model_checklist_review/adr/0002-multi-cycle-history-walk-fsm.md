# ADR 0002: Multi-Cycle History Walk FSM

## Status: Implemented

## Context

`bpred_unit_cl.py`'s `_do_update()` method originally walked the predictor history buffer from head to the commit boundary in a single cycle. With `max_hist_depth=64`, this generated up to 64 train/commit operations per predictor per cycle. This had three consequences:

1. **Dynamic list bound is impractically large**: `_pending_updates = []` is a Python list. Replacing it with a fixed-size array requires 64+ slots, mostly wasted.
2. **O(max_hist_depth) combinational logic**: The walk loop is O(max_hist_depth) per cycle, creating a timing bottleneck.
3. **Not RTL-realistic**: RTL cannot process 64 train operations in a single cycle. The walk MUST be multi-cycle in hardware.

### Current code state (after implementation)

- [`bpred_unit_cl.py`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L245-L257) uses a per-thread multi-cycle FSM:
  - `_state_update_fsm_active` / `_state_update_fsm_target` (committed by `@update_ff`)
  - `_next_update_fsm_active` / `_next_update_fsm_target` (computed by `@update_once`)
  - `_pending_update_req` / `_pending_update_valid` (one pending update per thread, written by the `update_req` CalleeIfcCL method)
- `_do_update_step(tid)` processes one history entry per `@update_once` cycle and buffers sub-component operations through the existing CallerIfcCL interfaces (`s.cpred_train_req`, `s.ras_commit_req`, `s.btb_update_req`, `s.hist_release_head`, etc.).
- The pending-update buffer is now fixed-size: one slot per thread instead of a dynamic list bounded by `max_hist_depth`.
- The BPU update interface uses `bpu_update_bb_idx` as the commit walk boundary (see [`BPUUpdateReq`](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/interfaces/bpu_update_ifc.py#L26-L38)).
- All `StorageManager` mutations (`release_head`, `squash_to`) are issued through CallerIfcCL interfaces in combinational context (`@update_once`), satisfying ADR 0004 discipline.
- Scheduling constraints ensure `up_bpu_comb` runs before sub-component CalleeIfcCL methods **and** before their `@update_once` dispatch blocks, so buffered operations are processed and committed in the same cycle.

## Decision

Restructure `_do_update()` into a per-thread multi-cycle FSM that processes one history entry per cycle, using `bpu_update_bb_idx` as the walk boundary.

### FSM overview

- **IDLE state**: No walk in progress for a thread. On a valid `update_req`, transition to WALKING and capture the target `bb_idx`.
- **WALKING state**: Process one history entry per cycle. Call `train_req()` on each predictor for the current head entry. Buffer `release_head(tid)` through `hist_buf.release_head` (ADR 0004 pending-buffer pattern). Advance to the next entry. If the current entry's index equals the target `bb_idx`, transition to IDLE.
- **New commits extend the target**: If a new `update_req` arrives while WALKING, overwrite the target `bb_idx` with the new request. The FSM continues walking to the new boundary.
- **Squashes cancel the walk**: If a `squash_req` or `squash_to_req` arrives for a thread with an active FSM, cancel that thread's walk (return to IDLE). The actual history release is performed by the normal squash path.
- **Predictions proceed during walk**: The FSM only reads history and trains predictors. Predictions can fire concurrently. Partial training during the walk is acceptable.

### Walk boundary semantics

`BPUUpdateReq.bpu_update_bb_idx` is the index of the newest history entry that should be committed. The FSM commits entries from `hist_buf.head[tid]` forward, inclusive of the entry whose index equals `bpu_update_bb_idx`. If the target index is no longer reachable (e.g., already released), the walk processes the remaining list and then stops.

### Why this fits ADR 0004

ADR 0004 requires all `StorageManager` mutations to be buffered through `CalleeIfcCL` methods and committed by `StorageManager`'s own `@update_ff`. The FSM therefore executes its combinational step in `@update_once`:

- Read committed FSM state (`_state_update_fsm_*`) and committed `hist_buf.head[tid]`.
- Buffer one `hist_buf.release_head(tid)` per active thread per cycle.
- Compute next FSM state into `_next_update_fsm_*` wires.

`@update_ff` then commits `_next_*` to `_state_*`. `StorageManager`'s `@update_ff` processes the buffered `release_head` requests independently, so no host `@update_ff` ordering dependency is introduced.

### Implemented state variables

```python
# Registered state (written only by @update_ff)
s._state_update_fsm_active   = [False] * num_threads   # walk in progress
s._state_update_fsm_target   = [INVALID] * num_threads # target bb_idx

# Next-state wires (written by @update_once)
s._next_update_fsm_active  = [False] * num_threads
s._next_update_fsm_target  = [INVALID] * num_threads

# Pending update request (one per thread; new request overwrites/extends)
s._pending_update_req      = [None] * num_threads
s._pending_update_valid    = [False] * num_threads
```

### Implemented processing flow

1. **`_buffer_update(req)`** (`CalleeIfcCL` method):
   - If `req.bpu_update_valid`, store it in `s._pending_update_req[tid]` and set `s._pending_update_valid[tid] = True`.
   - Overwrites any pending request for the same thread (latest commit extends the walk).

2. **`up_bpu_comb` (`@update_once`)**:
   - Start from committed FSM state.
   - Process pending squashes first (highest priority — cancels active walks).
   - Process pending update requests (start or extend the walk).
   - Step active update walks one entry per cycle via `_do_update_step(tid)`.

3. **`_do_update_step(tid)`** (called from `@update_once`):
   - Read the current head entry from `hist_buf`.
   - Stop if the history buffer is empty or the target has been passed.
   - Issue `cpred.train_req`, `ipred.commit_req`, `ras.commit_req`, and `btb.update_req` as appropriate.
   - Buffer `s.hist_release_head(tid)`.
   - If the released entry was the target, clear `_next_update_fsm_active[tid]`.

4. **`up_bpu` `@update_ff`**:
   - On reset: clear `_state_update_fsm_*`, `_next_update_fsm_*`, and pending update/squash buffers.
   - Else: copy `_next_update_fsm_*` to `_state_update_fsm_*`.
   - No direct calls to `hist_buf.release_head()`, `hist_buf.squash_to()`, or `commit_pending_allocs()`.

### Scheduling

The following constraints ensure the FSM step happens before sub-component dispatch and state commit:

```python
s.add_constraints(
    U(up_bpu) < U(up_bpu_comb),
    U(up_bpu_comb) < M(s.cpred.update_hist_req),
    U(up_bpu_comb) < M(s.cpred.train_req),
    U(up_bpu_comb) < M(s.cpred.squash_to_req),
    U(up_bpu_comb) < M(s.ras.commit_req),
    U(up_bpu_comb) < M(s.ras.squash_to_req),
    U(up_bpu_comb) < M(s.ras.push_req),
    U(up_bpu_comb) < M(s.ras.pop_req),
    U(up_bpu_comb) < U(s.cpred.up_process),
    U(up_bpu_comb) < U(s.ras.up_process),
)
```

Similar constraints are added for the indirect predictor when present.

### Partial training acceptance

A prediction during the walk may see partially-trained predictor state (some entries trained, others not yet). This is acceptable because:

1. The predictor is already speculative and approximate. Partial training is no worse than any other timing approximation.
2. The RTL implementation will have the same behavior since it uses the same FSM.
3. Self-correcting: once the walk completes, the predictor is fully trained. Any mispredictions during the walk are recovered by the normal misprediction path.

## Consequences

### Positive

- `_pending_updates` bound drops from `max_hist_depth` to `num_threads` (one pending update request per thread).
- O(1) per cycle instead of O(max_hist_depth).
- RTL-realistic: the FSM maps directly to hardware.
- Simpler fixed-size array replacement for dynamic lists.
- Aligns `_do_update()` with the current `BPUUpdateReq.bpu_update_bb_idx` interface.
- Eliminates ADR 0004 violations in `_do_update()` by moving `release_head()` calls into `@update_once` and buffering them through `CalleeIfcCL`.
- Block-level tests pass (97/97 in `o3-block-tests/BPredUnit`).
- Modified files pass the CL static checker with no errors.

### Negative

- Commit-to-train latency increases from 1 cycle to O(max_hist_depth) cycles.
- Predictions during walk see partially-trained state (accepted as performance impact, not correctness).
- More complex state machine in `bpred_unit_cl.py`.

### Risks

- If the walk falls behind (new commits arrive faster than the FSM processes), the history buffer could fill up. Need back-pressure or overflow handling.
- The FSM must correctly handle the case where a squash arrives during a walk (cancel the walk).
- The FSM must be scheduled after squash handling and before `StorageManager`'s `@update_ff` so that buffered `release_head` requests are committed in the same cycle. This is naturally satisfied by the CL schedule (`@update_once` before `@update_ff`) and the explicit cross-component constraints.
