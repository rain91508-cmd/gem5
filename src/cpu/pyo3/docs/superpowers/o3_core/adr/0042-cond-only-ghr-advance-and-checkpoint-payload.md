# ADR 0042: Conditional-only GHR Advance + Checkpoint Payload = the Register's Post-Event Value

**Status: Accepted (2026-09-11, user decision) — LANDED to canonical 2026-09-12 (uncommitted); see the landing addendum at the end.**
**Supersedes the GHR shift policy of ADR-0013's Revision (2026-09-05) — the BTB-invisible
invariant is retained; the "unconditional branches participate" part is dropped.**

## Context — why this decision was forced

`rv64ui-v-and` measured **2.40× slower** at `460efd022e` (ADR-0023 bundle) than at `12a023909b`
(19901 → 47772 cycles, det=1 seed=42, byte-exact A/B). Root cause, measured this session
(`docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md`):

- ADR-0023 changed the cond checkpoint payload from "the GHR the lookup indexed with" to a derived
  `(running_ghr << 1) | <bit>`, i.e. "the GHR in effect at the start of the *next* BB".
- The `<bit>` **landed as `counters[idx] >= 2`** — the counter table's opinion — instead of the
  branch's **final predicted direction** (`predTaken`), which is what actually advances the GHR.
- Those two are the same value for a conditional branch (`pred_taken = cond_taken`,
  `bpred_unit_cl.py:1104`) but **can never agree for an unconditional branch**: `pred_taken` is
  forced `True` (`:1101-1102`) while the stored bit came from a counter that is keyed to the uncond
  branch's own PC and can never be trained (an uncond branch never mispredicts, so it never enters
  the training path) ⇒ permanently 0.
- Measured (prediction-site probe, 15264 events, `docs/reviews/vand_chkinv_probe_HEAD_2026-09-11.txt`):
  `counters[idx] >= 2 == pred_taken` for **1709/1709 conditionals**, and for **0/13555**
  unconditionals (88.8 % of all predictions). Net: **the checkpoint a branch would train with
  equalled the GHR it read with in only 10.2 % of predictions** (3.5 % for conditionals).
- Consequence: the counter was trained at an index it is never read at ⇒ it stays 0 ⇒ the loop-back
  branch is predicted not-taken every iteration and squashes forever; `_do_train`'s restore+replay
  re-injects the offset, so the GHR freezes into a fixed point
  (hot branch: read `0xa7afd`, payload `0xd3d7e`, `0xa7afd == (0xd3d7e << 1) | 1`, constant).

## Decision

1. **GHR advance rule.** The GHR advances **exactly once per BTB-hit conditional branch**, by that
   branch's final predicted direction (`predTaken`). **Every other predicted branch — unconditional,
   RAS/return, indirect, BTB-miss — leaves the GHR unchanged.**
2. **Checkpoint payload rule (the single-value invariant).** The cond checkpoint payload written for
   a branch is **the GHR value the register holds after that branch's event**:
   `(R << 1) | predTaken` for a BTB-hit conditional, `R` (unchanged) otherwise. The payload must
   **never** be computed from the counter table.
3. **Invariant that follows:** the row a branch inherits carries exactly the GHR it reads with, so
   `train_index ≡ lookup_index` **by construction** rather than by assumption.
4. **The `uncond` flag becomes load-bearing.** `CPredUpdateHistReq.cPred_update_hist_uncond`
   (already plumbed at `bpred_unit_cl.py:1174`, dead until now) and a new `cPred_train_uncond` on
   `CPredTrainReq` are the carriers; every GHR writer must honour them.

### Scope of "BTB-hit conditional"

Per ADR-0014, a BTB-miss branch allocates no hist row and no checkpoint and is never looked up by
the composed model (the BAC predicts only on a BTB hit). A BTB-hit branch predicted taken always
gets `targetProvider = BTB`, so the `NoTarget → not-taken` override is **unreachable for a branch
that allocates a cond checkpoint** — therefore "the direction at lookup time" and "the final
`predTaken`" coincide for every branch this ADR governs.

## Supersession

- **ADR-0013 Revision (2026-09-05)** — "all-branch GHR over BTB-visible branches … visible branches,
  taken or not-taken, shift their direction bit" — is **superseded** by point (1). Its retained part
  is the operative invariant **"BTB-invisible branches must not shift the GHR"**, which this ADR
  keeps and strengthens.
- The original ADR-0013 "taken-only" decision (2026-08-17) stays unimplemented and unused: this ADR
  is neither taken-only (a not-taken *conditional* still shifts a 0) nor all-branch.
- **ADR-0023 §3's** `(running_ghr << 1) | E_{n-1}.predicted` wording is confirmed, not changed; this
  ADR only makes `E.predicted` unambiguous — it means *the bit the register actually shifted*, i.e.
  nothing at all for a branch the GHR does not track.

## Consequences

- **Every conditional index changes** (the GHR is the history). All predictor accuracy/cycle numbers
  must be re-measured; no prior measurement is comparable.
- Rationale for expecting a net win: in the measured workload **88.8 % of predictions are
  unconditional**, and under the old policy each injected a constant `1` into a 20-bit history, so
  the index hash was dominated by a constant field. Conditional-only history is far more
  informative. (This is a rationale, not a claim — it is measured, not assumed.)
- **Block tests that assert an unconditional branch shifts the GHR must be rewritten** (consequence
  parallel to ADR-0013's "tests asserting a never-taken branch shifts the GHR must be rewritten").
  This rewrite is **authorized by this ADR**; the implementer must list every changed assertion with
  the old/new expectation.
- Spec updates required: `BPredUnit_Block_Spec.md` §3.3 Phase 1/3 (the `uncond` argument to
  `updateHistories` becomes semantic; the checkpoint payload rule), `Frontend_Block_Spec.md` §6 if it
  states the shift policy.
- `_do_train`'s squash/commit GHR replays are gated on the same flag, otherwise the commit walk
  re-introduces the uncond shift.

## Considered options (rejected)

- **(F1) Keep the all-branch policy and store `predTaken`.** Fixes the alignment for the current
  policy, but keeps 88.8 % of the history a constant field, and leaves the payload's value coupled to
  a counter read. Rejected by the user as the wrong design (2026-09-11).
- **Leave the payload sourced from `counters[idx]`.** The status quo; it is the defect.

## Addendum (2026-09-11, added after round-1 verification) — the payload's finalization EVENT

Round 1 implemented rule 2 literally: the payload is written at the allocating branch's **predict**
event as `(R << 1) | predTaken`. Measured on `rv64ui-v-and` (det=1 seed=42):

| | HEAD (before) | round 1 |
|---|---|---|
| cycles | 47772 | 47202 (pre-regression baseline 19901) |
| `eq=1`, unconditional | 11.1 % | **99.7 %** |
| `eq=1`, conditional | 3.5 % | **52.5 %** |

So rule 1 (advance policy) is confirmed correct, and rule 2 as written is **incomplete**.

**Root cause of the residual.** The register a successor reads reflects the allocating branch's
**corrected (actual)** direction — `_do_train` restores to the branch's own checkpoint and replays its
**actual** outcome — while the payload had been written from the **predicted** direction. Whenever the
allocating branch mispredicts, the successor's row is exactly one shift stale and the divergence
**cascades** to every conditional successor until resync: measured `eq=0` for 812 conditional
predictions against only 130 `cpred_mispred_squash`, 680 of the 812 in the fixed-point form
`ghr == (ckghr << 1) | 1` (hot branch `pc=0x…2138`: read `0x92491`, checkpoint `0x49248`).

**Operative statement of rule 2 (supersedes the wording above).** The payload is the GHR value the
register holds after the branch's event **in its final, corrected form**; it is therefore **finalized
at the allocating branch's TRAIN** — the corrective-squash arm and the commit-walk arm, the same
events that finalize the register — and written back into the checkpoint slot that branch allocated
for its successor, as

    (E's own checkpoint GHR << 1) | E_actual

The predict event can only produce a provisional value. Both train arms must agree on the final
value (they do: the squash arm carries the actual, the commit arm replays the actual).

**§7.3's proof is incomplete and must not be relied on.** It argued `condPred == predTaken` for every
branch that allocates a checkpoint. That equality holds at *predict* time, but the **correction**
event supersedes it whenever the branch mispredicts — which is precisely the case that matters.
Likewise the "NoTarget unreachable" argument covers only the predict-time override, not the
post-correction value.

**Status:** rule 1 (conditional-only advance) landed and verified; rule 2's finalization event is the
round-2 change (plan-set §8).

## Landing addendum (2026-09-12) — merged, with the row-lifecycle fix round 1 lacked

**Result.** `rv64ui-v-and` **47772 → 20874 cycles PASS** (det=1 seed=42, `--max-cycles 200000`);
`all_squashes` 949 → **367**, i.e. *fewer* than the pre-regression baseline's 412. 20874 reproduces
exactly on canonical. Merged files: `o3/gshare_cl.py`, `o3/bpred_unit_cl.py`,
`o3/interfaces/bpu_cpred_ifc.py` (byte-identical to the verified work copy, LF, `py_compile` clean,
diagnostics stripped).

**The decision above was necessary but not sufficient.** Round 1 moved the *unconditional* population
to `eq=1` 99.7 % but left *conditional* at 52.5 %, recovering only 1.2 % of the cycles. The residual was
discriminated by the `eq=0` signature: "payload finalized at predict with the *predicted* bit" predicts
a **one-bit** offset and measured **0** cases (falsified); "the refetched block inherits a checkpoint
**one advance too old**" predicts `ghr == (ckghr<<1)|1` and measured **680/812 (84 %)** (confirmed).

**Cause.** A corrective squash calls `_bulk_squash_to`, which (i) via `hist_squash_to(tid, bb_idx)`
releases the row E had pre-allocated for its successor, and (ii) via the cPred `squash_to` releases
E's successor checkpoint. The refetched block therefore re-owned **E's own row** and inherited E's
BB-start GHR — one advance behind the register it reads with. The pre-allocated row of a *resolved*
branch belongs to the corrected path and must not be released.

**Implemented route (1 of 2).** At the refetched branch's predict, heal the inherited checkpoint
**in place**: reuse the slot and write the live (resolved) GHR through StorageManager's `write_entry`.
Reuse rather than a fresh alloc is mandatory — a new slot orphans the still-referenced old one and
drains the checkpoint pool (observed by the implementer, then reverted). The write is buffered and
committed inside the StorageManager's `@update_ff`; no submodule state is written from the parent's
`@update_once`.

**Route 2 (recorded as rejected).** Finalizing the successor slot at E's *train* event was implemented
first and measured **inert** — the successor slot is already released by E's corrective squash, which
is precisely the plumbing risk plan-set §8 had flagged. The `CPredTrainReq.cPred_train_lookup_bb_idx`
carrier added for it was dead code (written, never read) and was stripped before the merge, along with
the `condSuccBbIdx` dict keys.

**Invariant unchanged and now enforced by construction:** the checkpoint a branch inherits equals the
GHR it reads with ⇒ `train_index ≡ lookup_index`.

**Known residual.** `eq=1` for conditional branches is 84.8 %, not 100 % (102 one-advance + 46
dangling-slot cases). Counter reconciliation `cpred_mispred_squash`(130) + `cpred_btb_miss_redirect`(283)
= 413 vs the 637 DirectCond anchor census is unresolved (different yardsticks). ADR-0014's `btb_hit`
gate on `cpred_lookup_req` remains unimplemented (latent; unreachable in the composed model today).

**Verification scope.** Locally: the target test only (20874 PASS), by design — the **remote farm** runs
the full suite and is the authoritative signal.
