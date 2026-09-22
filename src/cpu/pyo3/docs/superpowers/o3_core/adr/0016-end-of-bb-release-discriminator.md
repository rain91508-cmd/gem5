# ADR 0016: end_of_bb Release Discriminator for the Shared Hist Row

**Status: SUPERSEDED (2026-09-22) by the aligned v2 release rule — see BAC v2
§0.1 and BPredUnit v2 §3.3.** The v2 design **removes `end_of_bb` entirely**
from the ROB entry and the commit-release interface, and replaces the release
discriminator with a **`bb_idx`-disagreement rule**: a commit whose `bb_idx`
differs from the hist head frees the head row, relying on the enforced
invariant that every commit for a row carries that row's own `bb_idx`
(assertion A). Rationale and the measurements that forced it are in
`docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md` (F-46/F-47) and the
BAC v2 spec §0 OPEN DECISION: the `end_of_bb`-only discriminator cannot release
a row whose BB has no BTB-resident branch, which starves the pool and stalls the
core. **The ADR's original text below is retained unmodified as the historical
record of the v1 decision.**

---

**Status (v1): Accepted (2026-08-19) — VALIDATED + implemented on the checkpoint side (2026-08-25)**

> **Validation/implementation note (2026-08-25, `-v-` suite cpred-leak arc):** the
> commit-walk release-starve this ADR anticipates was confirmed and fixed for the
> **per-predictor CHECKPOINT rows** (the gshare `cpred.chkpt`, depth=64) that the
> decision text below targets via the ROB `end_of_bb`. As implemented (not the ROB-level
> attribute, but the semantically-equivalent hist-entry marker), `bpred_unit_cl._do_squash`
> stamps the corrected (oldest) mispredicted branch's hist entry `endBlocked=True` (it is
> the effective block terminal after the corrective squash truncates younger entries), and
> `_do_update_step`'s ADR-0016 gate releases that OWN row — its hist + per-predictor
> checkpoint rows — on commit. This is exactly the decision's "mispredict → cond becomes
> the effective terminal" rule, applied at the hist level. Verified: `rv64ui-v-add`,
> `rv64uf-v-fadd`, `rv64ua-v-amoxor_d` PASS exit=1; `rv64si-p-dirty` (the shared-row
> hold this ADR protects) stays PASS; BPredUnit/StorageManager/Fetch/Decode block tests
> green. Do NOT regress this on a future `-v-`/bpred change.

## Context

ADR 0015 §Q4 deferred the release-at-block-end "hold" (parts a–c = the poison fix merged to
canonical in `97472b8950`; part d = the hold, stuck). The open problem was the **free
discriminator**: how the commit-walk `_do_update_step` / `storage_manager.release_head`
distinguishes the **shared hist row that must stay valid through its block's conditional resolve**
from every **normal predicted/loop row that must drain promptly** so the 64-entry hist never
exhausts.

Three forms were tried and failed:

| form | predicate | failure |
|---|---|---|
| blanket `block_end` | free only when `reached_target AND block_end` | leaks **si-p-dirty** (`StorageManager: no free entries`) — loop rows never drain |
| `condBbIdx<0` per-row gate | hold only `reached_target && !block_end && condBbIdx<0` | **over-holds beq** — beq's own shared/no-checkpoint row is also `condBbIdx<0`, parking the free-head |
| drop the gate (ROB-order-only) | theory: `cond.resolve < cond.commit < block-end.commit` always | **did not hold empirically** — reintroduced the leak + regressed fadd |

All fail for the same structural reason: they **infer** "this is the one row to hold" from row
shape (`condBbIdx`/shared) or from a negated block-end test, neither of which isolates the single
held row from every loop/predicted row. The free-head march both *drains* predicted rows and
*identifies* the held row; no inferred predicate holds exactly the one live shared row through its
terminal commit.

## Decision

**Add an explicit, monotonic `end_of_bb` attribute to the ROB entry, set at multiple points, and
re-key the hist free off it: a hist/checkpoint row is freed when the ROB commits the block's
youngest live `end_of_bb` instruction.**

### 1. `end_of_bb` is OR-accumulated onto the ROB entry, from three sources

The flag is set (never unset) by each of:

- **BAC at predict time** — the FT's known terminal instruction (from the FTQ
  `end_pc`/`is_branch` boundary, `ftq_cl.py:65-78`), under the taken-only BTB scheme.
- **decode on a BTB-missed uncond resteer** (ADR-0015 Case-2) — that uncond becomes
  `end_of_bb` (it terminates the FT it restores into; the rest of the block is squashed).
- **a BTB-missed cond on mispredict-resolve** (ADR-0015 promote-in-place) — a taken cond becomes
  `end_of_bb` (younger instructions are squashed; the cond becomes the effective terminal).

Because the flag is monotonic (OR-ed), an **older flagged instruction that was later squashed may
still carry the bit** — that is fine: its squash invalidated it, so at commit it is neither freed
nor trained.

### 2. The free rule: youngest *live* `end_of_bb` at commit

At the ROB head, the commit-walk frees the oldest outstanding hist row **only when the committing
instruction is the youngest live `end_of_bb` of its block**. All older flagged-but-squashed
instructions neither free nor train. Two orderings make this sound:

- **`resolve < commit` always** — a taken cond's flag is set by its mispredict-squash *before* any
  ROB commit of it. The free's commit-time read never races the set; by the time the youngest live
  `end_of_bb` reaches the ROB head, its flag is already in place.
- **a mispredict squash invalidates every younger instruction in the BB** — so the "youngest live
  block-end" at commit is unambiguous, and the freed row's owner (the terminal) has fully trained
  (its own resolve + all older owners' resolves already committed, in program order).

### 3. The `[beq, jal]` shared-FT case becomes safe by construction

Both the cond `beq` and the uncond `jal` train from the one shared row (ADR-0015 promote; the
end-of-BB flag is *not* a "one per FT" bit — it may be present on several instructions). The free
is keyed to the **youngest live** `end_of_bb`, so:

- a younger resteer that invalidates `beq`'s flag path → `beq` is squashed → not youngest-live → no
  free, no train at its commit; or
- `beq` is live and is the youngest-live-end → then no younger `end_of_bb` exists in its block →
  the row is freed after `beq` fully trains (and after the `jal`, if present, already had its turn).

The row is freed only after the **last owner commits** — never at an earlier owner's commit that
would drop a later owner's training.

## Why this is coherent (and where it fits)

- **It replaces the `condBbIdx<0` / blanket / ROB-order discriminators** — the flag is
  *architectural* (declared per instruction) rather than inferred from row shape or walk state.
- **It drains loop rows**: every loop branch is the `end_of_bb` of its own block, so its freshly
  `_lvb`-allocated row frees on its own commit, every iteration (fixes the si-p-dirty leak).
- **It resolves beq over-hold**: a cheap conditional is only *held* when it is genuinely the
  youngest live block-end; a mid-block cond (a `jal` follows) is never parked.
- **Pure no-branch FTs allocate no hist row** (the BAC's `hist_alloc` at `bpred_unit_cl.py:989`
  runs only inside `_complete_prediction`, gated on a detected branch; a no-branch FT gets a
  literal default `bb_idx=0`, not a row handle). So a non-allocating terminal has nothing to free —
  a no-op, not a corruption.

## Tasks (planned / not yet done)

The mechanism is accepted at the design level from the grills; implementation has NOT started.

1. **Analyzer (Phase 1)** — validate against the real `_do_update_step` /
   `storage_manager.release_head` and the three `end_of_bb` set-sites, per the pyo3-debug flow:
   confirm (a) the multi-source OR-ed placement, (b) the youngest-live-end free rule, (c)
   `resolve < commit` holds with no race on the flag read, (d) non-allocating / squashed entries
   are safely non-freeing. Return the 5-part functional spec + any spec-gap flags.
2. **Grill gate** — synthesize analyzer findings into the plan-set; confirm the free re-key and
   set-site wiring to consensus.
3. **Implementer (Phase 2)** — realize the mechanism once in a working copy; validate
   fadd/beq/jal/si-p-dirty + block tests.
4. **Merge + commit** — progressive staging, verification sub-agent, `git diff HEAD` review,
   status.md update.

## Consequences / what this supersedes

- Supersedes ADR 0015 §Q4's deferred part-d (the three stuck hold forms) with the `end_of_bb`
  youngest-live discrimininator.
- Extends ADR 0015's promote-in-place model: the uncond resteer and the taken cond can now *mark*
  the shared row's block-end, giving the free a positive identity instead of a negated guess.
- Touches: ROB entry fields (`rob_cl.py:83` region, set at dispatch), the `robhi_*` emit
  (`rob_cl.py:1937`), the free/train path (`bpred_unit_cl.py:1032-1169`), and the three set-sites
  (bac predict, decode Case-2, cond mispredict-squash).

## Related

ADR 0013 (taken-only FDP GHR), ADR 0014 (BTB-miss no-hist; guardrail — only conditional branches
carry a cpred `condBbIdx`), ADR 0015 (promote-in-place; §Q4 deferred hold), `bpred_unit_cl.py:989`
(hist_alloc only on detected branch), `bpred_unit_cl.py:1032-1169` (commit-walk train+release),
`bac_cl.py:821` (no-branch FT `bb_idx=0` default), `ftq_cl.py:65-78` (end_pc/is_branch boundary).
