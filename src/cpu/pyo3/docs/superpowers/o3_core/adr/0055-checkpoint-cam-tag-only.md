# ADR 0055: The Checkpoint CAM Is Tag-Only, and the Pool Is Sized to Its Tag Window

**Status: ACCEPTED (user ruling 2026-10-27), landed as task #80.** Implements the missing
construction assert of the P8 D7 ruling (`2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`) and
fixes the dhrystone armed `DOUBLE-ALLOC`. Related: ADR-0005 (checkpoint recovery), ADR-0006
(FreeList has no checkpoints).

## Context

Rename's squash recovery selects a checkpoint in `RenameMapCL`'s CAM. The P8 D7 ruling replaced
the spec's seqnum key with a per-slot tag `(rob_idx, 2-bit ROB window generation)` and an
extended distance `genΔ × M + age`, and it required a construction assert
`NumCheckpoints × Interval < 4 × per-thread ROB partition` — the condition under which the
2-bit generation cannot alias. The tag landed; the assert did not, and the pool shipped at 64
checkpoints × 16 instructions = 1024 seqnums against a `4 × 192 = 768` tag window.

The result, measured on `dhrystone --l2 2` at c=2610: a squash's restore selected an ancient
checkpoint (slot 5, seq 2880) after the tags aliased; its invalidation of the younger
checkpoints left the later squash at seq 3945 with no recent checkpoint inside the interval
window; the ancient fallback was also unrankable (aliased tags, plus a CAM-map tag
disagreement); the CAM-miss path then proceeded with `ckpt_seqnum=0`, no restore, while the FIP
free walk released the wrong-path x10–x15 destinations, leaving them in `spec_map` →
`free ∩ mapped ≠ ∅` → `DOUBLE-ALLOC`. It reproduces on the parent of #55 and at `--l2 1`, so it
is pre-existing and armed-only. (Dark dhrystone is not stuck: 865k instructions at ~0.20 IPC,
≈4.3M cycles; the plan's "35,313" was a compares count, not cycles.)

## Decision

1. **The checkpoint's functional key is tag + counters only; seqnum is diagnostic** (user
   ruling). The CAM ranks by `ext(m) = ((cur_gen − tag.gen) mod 4) × M + (A − tag.rob_idx)`,
   selects the minimum `ext(m) ≥ ext(B)`, and invalidates younger slots by the same distance.
   No seqnum comparison is used for selection, ranking, coverage or tags.
2. **The pool is sized to the tag window** from the instance's ROB:
   `MaxCheckpoints = (4 × M − 1) // Interval` (47 at M=192, interval 16), asserted at
   construction with the same expression. The count is derived per instance, not a global: a
   block test with a 16-entry ROB gets 3 checkpoints, the production core gets 47.
3. **Every restore re-arms coverage**: the interval counter is armed and a save is forced on
   the first instruction renamed on the new path (the trap path's existing fix, now on every
   restore), so a checkpoint at the new target exists before the interval window closes.
4. **One tag source**: RenameMap's per-slot arrays run the CAM and return the selected slot;
   Rename keeps no shadow. A CAM miss is a construction/protocol error and **asserts** — the
   silent no-restore-then-free path is deleted.
5. **A boundary before slot 0** (`include_squash_inst` on the oldest in-flight instruction,
   `B < 0`) is clamped to 0 for the distance key, selecting the boot checkpoint — the only
   state that can restore a squash-everything.

## Alternatives

- **Widen the generation to 3 bits, keep 64.** 8 × 192 = 1536 > 1024, sound; but more tag
  plumbing and the same re-arm/miss fixes. Not taken: the cap is the P8 plan's own condition
  and the live pool only needs to cover the save window.
- **Revert the CAM to the spec's seqnum key.** Rejected by the user: seqnum must not be
  functional. The specs are amended to the tag law instead.
- **Keep the silent miss path.** Rejected: it is the actual correctness hole.

## Consequences

- Committed streams are identical on the six measured ELFs. Cycles versus the post-#55 rows:
  `add` 2462 → 2466, `illegal` 4775 → 4817, `move` 2726 → 2720, `memcpy` 37816 → 37826,
  `median` 48331 → **49605** (+1274, the re-arm/smaller-pool cost), `fence_i` 1972 → 1981.
- `dhrystone --l2 2` and `--l2 1` now run past c=2610 with no assertion; a 120k progress run
  times out cleanly (the halt needs ≈4.3M cycles, not run locally). The gate is the progress
  plus the block/composed suites, not a full halt.
- The `Rename_Block_Spec` §3.9 and `RenameMap_Block_Spec` §4.6 Phase 1 are amended to the tag
  law; the CAM-miss-is-impossible wording is replaced by "a miss asserts".

## Gates

Rename 94, RenameMap (inside Rename) 94, O3Control 45, Commit 72, ROB 59; six committed
streams byte-identical; checker at baseline; `-p-` **204/204 dark and 204/204 armed**
(`/tmp/80_pm_*.log`); `dhrystone --l2 2` / `--l2 1` past c=2610 with no assertion (120k
progress; a full halt needs ≈4.3M cycles).
