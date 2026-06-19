# ADR 0002: Multi-Cycle History Walk FSM

## Status: Proposed

## Context

`bpred_unit_cl.py`'s `_do_update()` method walks the history buffer from head to commit boundary in a single cycle, calling `train_req()` on each predictor for every entry. With `max_hist_depth=64`, this generates up to 67 pending updates per predictor per cycle. This has three consequences:

1. **Dynamic list bound is impractically large**: Replacing `_pending_updates = []` with a fixed-size array requires 67+ slots, mostly wasted.
2. **O(max_hist_depth) combinational logic**: The walk loop is O(max_hist_depth) per cycle, creating a timing bottleneck.
3. **Not RTL-realistic**: RTL cannot process 64 train operations in a single cycle. The walk MUST be multi-cycle in hardware.

## Decision

Restructure `_do_update()` into a multi-cycle FSM that processes one history entry per cycle:

- **IDLE state**: No walk in progress. On update request, transition to WALKING.
- **WALKING state**: Process one entry per cycle. Call `train_req()` on each predictor for the current entry. Advance to next entry. If current entry equals commit boundary, transition to IDLE.
- **New commits extend the target**: If a new commit arrives while WALKING, update the commit boundary. The FSM continues walking to the new boundary.
- **Predictions proceed during walk**: The FSM only reads history and trains predictors. Predictions can fire concurrently. Partial training during the walk is acceptable.

### Partial Training Acceptance

A prediction during the walk may see partially-trained predictor state (some entries trained, others not yet). This is acceptable because:

1. The predictor is already speculative and approximate. Partial training is no worse than any other timing approximation.
2. The RTL implementation will have the same behavior since it uses the same FSM.
3. Self-correcting: once the walk completes, the predictor is fully trained. Any mispredictions during the walk are recovered by the normal misprediction path.

## Consequences

### Positive

- `_pending_updates` bound drops from `max_hist_depth + 3` to approximately `4` (1 update_hist + 1 train + 1 squash_to + 1 commit per cycle)
- O(1) per cycle instead of O(max_hist_depth)
- RTL-realistic: the FSM maps directly to hardware
- Simpler fixed-size array replacement for dynamic lists

### Negative

- Commit-to-train latency increases from 1 cycle to O(max_hist_depth) cycles
- Predictions during walk see partially-trained state (accepted as performance impact, not correctness)
- More complex state machine in bpred_unit_cl.py

### Risks

- If the walk falls behind (new commits arrive faster than the FSM processes), the history buffer could fill up. Need back-pressure or overflow handling.
- The FSM must correctly handle the case where a squash arrives during a walk (cancel the walk, restore to checkpoint).
