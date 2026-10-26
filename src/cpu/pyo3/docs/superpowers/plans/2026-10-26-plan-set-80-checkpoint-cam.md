# Plan-set — #80: dhrystone armed DOUBLE-ALLOC, the checkpoint CAM miss

Date: 2026-10-26. User-ruled fix scope (the full four-part fix), with one hard constraint:
**the checkpoint's functional logic must not use seqnum; seqnum is debug/diagnosis only.**

## 1. Root cause (measured)

`dhrystone --l2 2` asserts at c=2610 in `rename_map_cl.check_phys_reg_invariant`
(`DOUBLE-ALLOC`, six x10–x15 dests renamed c=2547–2591, `free_count=224`). Chain:

1. A squash's restore selected an **ancient** checkpoint (slot 5 / seq 2880) instead of a
   recent one; the `(rob_idx, 2-bit gen)` CAM ranking aliases once the live checkpoint span
   exceeds the tag window.
2. That restore invalidated the younger checkpoints (correct: they were wrong-path).
3. The later squash at seq 3945 falls before the next interval save (seq 3953), so no recent
   checkpoint covers it — the same coverage hole the model already fixes for **trap**
   squashes (`rename_cl.py:1257-1283` arms the interval counter and forces a save on the first
   post-trap instruction). The non-trap restore does not arm it.
4. The surviving ancient checkpoints exist but their 2-bit tags alias, so the CAM cannot rank
   them; the CAM mirror and the map also disagree on slot 5's tag (mirror `(185,1)` vs map
   `(185,0)`).
5. The miss path proceeds with `ckpt_seqnum=0`, no restore, while the FIP free walk releases
   the wrong-path regs; `spec_map` keeps mapping them → `free ∩ mapped ≠ ∅`.

Capacity arithmetic: the P8 D7 plan (`2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`, D7)
requires a construction assert `NumCheckpoints × Interval < tag span`; the shipped
`64 × 16 = 1024` exceeds the 2-bit-generation span `4 × ROBSize = 768`; the assert was never
implemented. Dark dhrystone is not stuck (865k instructions, ~4.3M cycles at 0.20 IPC); the
plan's 35,313 was a compares count, not cycles.

## 2. Ruled mechanism

| Part | Change |
|---|---|
| **Size + assert** | Derive the max checkpoint count from the tag window and the interval (at ROBSize 192 / Interval 16 the bound is 47: `47×16=752 < 768`), set `MaxCheckpoints` to it, and implement D7's construction assert from the same expression (no magic literal). |
| **Coverage re-arm** | Apply the trap path's fix to **every** restore: arm the interval counter to its threshold and force a checkpoint save on the first post-restore renamed instruction (the new target), so the next squash has a covering checkpoint inside the interval. |
| **One tag source** | The CAM and the map must read the same `(rob_idx, gen)` tag; remove the stale mirror or refresh it from the single source. |
| **Miss hardening** | A CAM miss is a construction/protocol error after the above: assert (and never the silent `no-restore` + free path). The `ckpt_seqnum=0` functional fallback is removed. |
| **Seqnum** | The restore selection, ranking, coverage and tags use `(rob_idx, gen)` + counters only. `ckpt_seqnum`/`squash_sq` stay diagnostic/reporting payload. Do not introduce a seqnum comparison into any restore/ranking path. Audit the existing uses and report any functional one as a finding (do not silently change it). |

## 3. Tests

- Construction: `MaxCheckpoints × Interval < tag span` holds; a too-large config asserts.
- CAM age: rotate checkpoints past the 2-bit window and prove the tag still ranks them (no
  alias) at the capped pool.
- Re-arm: after a non-trap restore, the first post-restore renamed instruction saves a
  checkpoint; a squash inside the former coverage hole finds it.
- Miss: a forced miss asserts; no free without a restore.
- Regression: `Rename`/`RenameMap` suites; `dhrystone --l2 2` and `--l2 1` past c=2610 with
  no assert (and ideally to halt at a high cap); `-p-` 204 armed (the armed config is where
  the defect manifests) and dark; six committed streams identical; checker/scan clean.

## 4. Stop rules

A committed stream moves; the re-arm cannot be expressed without seqnum functional logic
(report the plan gap); the tag-source unification needs a third structure; a suite fails
untraceably; or 10 fix-test cycles exhausted.

## As built (2026-10-27, merged into canonical, uncommitted)

Four parts landed plus the boundary edge found by the O3Control fixtures:

1. **Tag-only functional key.** The CAM lives only in `RenameMapCL`; Rename keeps no tag
   mirror. Selection is `ext(m) = genΔ×M + age` over `(rob_idx, 2-bit gen)`; invalidation is
   by the same distance. `ckpt_seqnum` is returned and recorded as diagnostic payload; the
   Phase 2/3 classification consumes the ROB walk's phase bit, not the seqnum (the P7
   directive had already removed the seqnum re-classification). A CAM miss **asserts**; the
   silent `ckpt_seqnum=0`+free path is deleted.
2. **Pool sized per instance.** `MaxCheckpoints` derives from the instance's ROB
   (`(4 × M − 1) // Interval`; 47 at M=192), asserted at construction. The Rename construct
   derives the count when none is passed, so block tests with small ROBs (16/32) get 3/7 and
   the O3Control fixtures no longer trip the assert on a global 64.
3. **Coverage re-arm on every restore.** The trap path's two-part fix (arm the interval
   counter; force a save on the first post-restore renamed instruction) now applies to all
   restores. The forced save's tag comes from the ROB position/gen, never a seqnum.
4. **Boot boundary.** A squash-everything boundary (`B < 0`, from `include_squash_inst` on
   the oldest instruction) is clamped to 0 for the distance key, selecting the boot
   checkpoint; the O3Control fixtures proved the need.

Analyzer diagnostics (`PHYS_DIAG`, the free-list prints and the invariant's extra payload)
are stripped; `free_list_cl.py` was reverted to canonical (diagnostics only).

Measured: Rename 94, O3Control 45, Commit 72, ROB 59; six committed streams identical;
cycles versus post-#55: add 2466, illegal 4817, move 2720, memcpy 37826, median **49605**
(+1274), fence_i 1981. `dhrystone --l2 2` and `--l2 1` run past c=2610 with no assertion;
the 120k progress run times out cleanly (the halt needs ≈4.3M cycles). Checker at baseline
(rename_cl 2 errors/1 warning, rename_map 4/0, one fewer waiver). Pending: `-p-` 204 dark
and armed.
