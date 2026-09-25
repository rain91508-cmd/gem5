# ADR 0009: Checkpoint Tag — rob_idx + Window-Generation Extended Distance

## Status: Accepted (implemented 2026-09-25)

Seqnum-removal plan P8; rulings D1/D7 in
`docs/superpowers/plans/2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`.

## Context

RenameMap checkpoint tags were the trigger instruction's 48-bit fetch
seqnum; restore ran a max-seqnum CAM ("newest at-or-before the squash
boundary"). P8 re-keys the tag to the trigger's rob_idx (~log2(ROBSize)
bits). Bare mod-M rob_idx distance is **unsound for tags older than one
partition window**: an ancient tag wraps and can outrank a fresh one in the
restore CAM (e.g. partition 192, tag saved at alloc 152, alloc now 18 →
age 60 beats a genuinely-newer tag at 40), restoring a stale map whose
physical registers were freed. Under seqnum keys this was impossible
(max-seqnum ≤ bound is a total order). Ancient tags legitimately exist:
rotation removes a checkpoint only after `NumCheckpoints` newer saves, and
the trap path re-seeds slot 0. Exposure is config-dependent —
`NumCheckpoints × SquashCheckpointInterval ≥ partition` already holds for
SMT-partitioned (8×16=128 ≥ 96/64); MaxThreads=1 escapes by margin (128 < 192).

## Decision

- **Tag** = `(rob_idx, 2-bit window-generation)`; generation is the ROB's
  per-thread alloc-wrap counter (pure index state — **zero seqnum reads**).
- **Restore ranking** = extended distance `genΔ × maxE + age(e)`,
  `age(e) = (alloc_ptr − e) mod maxE`; qualify `valid ∧ tid ∧ ext ≥
  ext(boundary)`; select the **minimum** extended distance (the youngest
  qualifying checkpoint — identical outcome to the old max-seqnum ≤ bound
  select). The extended key is monotonic across 4 windows: an
  out-of-window tag can never outrank an in-window one.
- **Invalidation**: strictly-newer tags than the restored one
  (`ext < ext(restored)`).
- **Construction-time assert** `NumCheckpoints × SquashCheckpointInterval <
  per-thread partition` as the second, independent layer.
- **Boot slot**: trap arch-restore re-seed also resets the checkpoint free
  pointer; slot 0 is exempt from the duplicate-save assert.
- **Boundary keys**: mispredict = `ic_misp_rob_idx`; trap = fault-slot
  rob_idx / `robhi_rob_idx`; squashAfter = head `robhi_rob_idx`.
- **Dual-key transition**: the ROB walk Phase-2 bound and rename beat
  classification stay seqnum-keyed until P7 (squash ranges).
- Seqnum columns remain as diagnostic payload.

## Consequences

### Positive
- Checkpoint keys shrink 48b → ~10b; CAM comparators become
  subtract-and-compare on narrow indices.
- Wrap-aliasing is structurally impossible (generation ranking), independent
  of config.
- Restore selection outcome is provably identical to the seqnum scheme while
  all qualifiers are in-window (dual-predicate instrument: 69/69 agreement,
  0 CAM-misses on the verification runs).

### Negative / notes
- The ROB save path consumes `ROBCkptSaveReq.rob_idx`: `tail_ptr % max_e`
  (the pre-P8 implicit tag) is the FIRST-insert slot of a bundle, not the
  trigger's slot when the trigger sits at offset > 0 (ADR 0005 C5).
- Restore is min-extended-distance, NOT max-age (an earlier plan draft said
  "max age" — wrong; max-age would select the OLDEST qualifying checkpoint).
- Two transition keys coexist until P7 lands (walk bound stays seqnum).
- Verification: Rename 91 / ROB 59 / Commit 70 / O3Control 45 suites PASS;
  rv64ui-p-add smoke commit-log byte-identical (cycle count shifted 2454 →
  1836/1835 by the ADR-0041 fence-port deletion's elaboration reordering —
  proven not attributable to P8); rv64mi-p-csr PASS.
- Pre-existing hazard NOT fixed here (own grill): the newest ≤ boundary
  checkpoint may have a retired trigger when the in-flight window is small
  (checkpoint trimming unimplemented); P8 does not widen it.
