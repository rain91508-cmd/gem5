# Plan-set 2026-08-19: end_of_bb release discriminator (ADR 0016)

Authoritative input for the end-of-BB implementer. Validated by analyzer on
`sa-endofbb-release-pymtl3` (baseline: fadd PASS@1300, beq PASS@1877, jal PASS@784,
add PASS@2232, **si-p-dirty FAIL exit=1339@1332** = the pre-leak trap to preserve).

## Free/train predicate (agreed by user grill)

A hist row is freed/trained **only when the ROB commits a `can_commit`, non-squashed
instruction that is its block's end (block-end)** — a plain head-pop of that row, keyed by
the inherited bb_idx and ordered by program order. The free/train never touches an unresolved
(blocked) cond or a squashed entry.

## Mechanism: GATE the walk head-advance

The root issue is NOT the ROB commit (it already blocks unresolved conds at `rob_cl.py:598`
via `can_commit`). It is that `_do_update_step` **releases the hist head unconditionally each
step** (`hist_release_head`, `bpred_unit_cl.py:1162`) while the walk target
(`_next_update_fsm_target`, from `commit_cl.py:1478 = head.robhi_bb_idx`) is the committed
block-end boundary. When the ROB sits on a blocked unresolved cond, the walk keeps head-popping
**past the shared row** that the in-flight cond (and the block's uncond) will later train from —
so when the cond resolves and its squash/commit tries to re-train the row, it is already gone.

**Fix: make the walk's per-step head-advance GATED, not unconditional.** Advance (train +
`hist_release_head`) a step only when that step's release is safe under the free/train predicate
above — i.e. the head being POPPED is a committed block-end (its block fully committed:
`can_commit`, non-squashed). When the head is a shared row whose block-end is an in-flight
unresolved cond, the walk holds the head (does NOT advance), so the shared row stays valid
through the cond's resolve; the walk resumes when that block-end commits.

Concretely this replaces `hist_release_head` unconditional advance with a gated advance keyed
to the same `reached_target && block-end committed` boundary the predicate demands. Non-held
loop rows still drain on their own block-end commit every iteration (no si-p-dirty leak);
a mid-block cond (a `jal` follows) is never parked as a block-end (no beq over-hold).

## end_of_bb flag (OR-accumulated, monotonic) — set-sites

An explicit `end_of_bb` ROB attribute, set (never unset) at:

1. **BAC predict** — the FT's terminal instruction (FTQ `end_pc`/`is_branch`, `ftq_cl.py:65-78`).
2. **decode Case-2 uncond resteer** — the uncond becomes block-end. **Set-site nuance (analyzer
   finding): the ROB entry does NOT exist at decode; the field must ride
   `dr_inst→ri_inst→rob_insert`** (decode_cl.py:1172 dr_inst_bb_idx already rides; add end_of_bb
   alongside, through rename_cl.py:831 → rob_cl.py:1976 `entry.bb_idx` region).
3. **cond mispredict-squash** — a taken cond becomes block-end of its block (younger squashed).
   The promote write exists at `bpred_unit_cl.py:1278` (`entry["pc"]=req.bpu_squash_pc`); the
   commit-origin and decode-origin squash both recover bb_idx via `robhi_bb_idx`.

## Key ordering guarantee (holds by construction)

`resolve < commit` — a cond's flag is set by its IEW mispredict-squash BEFORE its ROB commit, so
the walk's commit-time read of `end_of_bb` never races the set. `can_commit` ordering
(`rob_cl.py:598`) and program-order retirement make "youngest live block-end" unambiguous.

## Validation set (must pass)

- Target: `rv64uf-v-fadd` PASS (goal > cutoff; preserve the ADR-0015 poison fix)
- Regression: `rv64ui-v-beq`, `rv64ui-v-jal`, `rv64ui-v-add` PASS; **`rv64si-p-dirty`
  improve from exit=1339@1332 toward PASS, without reintroducing `no free entries`**
- `o3-block-tests` (394/0 baseline) no new failures

## Hard constraint from the grill

Do NOT reintroduce any prior failed discriminator: blanket-hold (leaks loop rows), the
`condBbIdx<0` per-row gate (over-holds beq's shared row), or the "drop gate ROB-order-only"
form (leaked + regressed fadd). The gate must park ONLY the shared block-end row while its
cond is in-flight, leaving every other row's per-block-end drain running.
