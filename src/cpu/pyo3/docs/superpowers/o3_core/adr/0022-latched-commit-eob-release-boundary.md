# ADR 0022: Latched Committed-Block-End Release Boundary (Part 2) + Leak Asserts (Part 3)

**Status: Accepted (2026-09-08, REVISED) — implemented on `sa-predict-reach-pymtl3` copy (M-B revision), validated with M-A. Part 1 (type-0 squash `endBlocked` promote) is DROPPED by the 2026-09-08 grill gate; Parts 2+3 retained.**

> **REVISION (2026-09-08, user grill gate — supersedes the Part-1 decision below):**
> The round-2 trigger analyzer PROVED Part 1's type-0 promote fires on
> **FETCH-RESTEER** squashes (BAC priority 4 `bac_resteer` →
> `_squash_bpu_histories` → `bpu_squash_to`, bac_cl.py:996) that are NOT traps
> and NOT branch resolutions. Promoting a never-resolved conditional's row
> makes its commit walk train cPred + shift GHR + release hist + release the
> checkpoint + re-install BTB → the checkpoint SM pins at 64 → the M-A stall
> becomes permanent → `rv64uc-v-rvc` / `rv64si-p-dirty` TIMEOUT. Part 1 is
> also structurally **UNREACHABLE for actual traps** in the current wiring
> (the BPU has ONE pending-squash slot per thread and `_buffer_squash`
> overwrites it before processing; the commit-origin Simple sends `bb_idx=-1`
> → OOB early-return) — so it was dead code for the `+796` trap-storm leak it
> was written to fix. **User decision: DROP Part 1.** Type-0 squash restores
> canonical semantics: `_bulk_squash_to` only — a resteer installs BTB but
> never trains/releases the anchor. `PYO3_MB_DISABLE=part1` is retired
> (no-op). **Parts 2 (latched committed-block-end release boundary) and 3
> (leak asserts) are RETAINED** — Part 2 alone was measured sound (rvc-v
> PASS@59,418 with P1 off), and the Part-3 asserts validated silent in
> legitimate runs / firing on the negative check (`PYO3_MB_DISABLE=part2`).
> The spec gaps this surfaced — (a) the one-slot squash-overwrite handshake,
> (b) `bb_idx=-1` on commit-origin Simple, (c) the `rv64si-p-dirty` TIMEOUT
> (proved INDEPENDENT of Part 1 — pre-existing in this copy) — are tracked
> SEPARATELY, not by this fix. The Part-1 sections below are kept as
> historical context; do NOT re-implement them.

> **IMPLEMENTATION VALIDATION FLAG (Phase-2 implementer, 2026-09-08) — HISTORICAL
> (round-1 M-B Part 1+2+3 validation; superseded by the REVISION above; kept for
> the record):**
> `rv64ud-v-fmadd` PASSES at 48,027 cycles (M-B active), but **neither target
> converges and both ADR-0016 guards regress**:
> - `rv64uziccid-v-ziccid` (primary target): **250,000-cycle TIMEOUT** with Part 1
>   AND Part 2, and **still 250,000 TIMEOUT with Part 1 disabled (Part 2 only)** —
>   the held head is still pinned (the assert is silent, i.e. it is not a
>   Part-1-only problem; the Part-2 drain never reaches it).
> - `rv64uc-v-rvc`: true canonical 39,673 → **250,000 TIMEOUT with both Parts**;
>   with **Part 1 disabled** (Part 2 only) it passes at 59,418 — so Part 1's
>   `endBlocked` promote is the rvc regression source (a shared `[beq,jal]` row is
>   promoted by a type-0 **resteer/drain** squash, the exact ADR-0016 case the plan
>   flagged).
> - `rv64si-p-dirty`: **250,000 TIMEOUT with both Parts AND with Part 2 only** —
>   regressed even without Part 1, so the Part-2 latch itself corrupts the
>   shared-row hold.
>
> **Why Part 2 cannot fix the leak:** the committed-block-end latch
> (`_next_commit_eob_boundary[tid]`) is **cleared on every squash** (so it cannot
> alias a reused slot). But the leak *is produced by* the Sv39 trap-squash storm —
> each trap squash truncates the rows the latch covered AND clears the latch, so
> between commits the latch is `INVALID`, the walk-re-arm cannot fire, and the
> held committed head is never released. The "head is oldest ⇒ a live latch covers
> it" invariant only holds for a *contiguous, uninterrupted* committed prefix; the
> trap-squash pattern interleaves clears with the latch, defeating the drain the
> part is meant to provide.
>
> **Conclusion:** as authorised (per-thread latched boundary + type-0 promote), the
> mechanism does not drain the held-committed heads it was designed to drain and
> regresses the two guard tests. This is a MECHANISM gap, not a translation error
> — re-grill required (a latch/promote that survives the trap-squash storm, and a
> trap-vs-resteer discriminator for Part 1). The Part-3 asserts are validated
> sound (silent in correct runs; fire on the negative check) and are independently
> useful. DO NOT merge Parts 1/2 as-is.


> Supersedes the *instantaneous-flag* reading of the ADR-0016 commit-walk release
> gate. ADR-0016 §1 ties hist/checkpoint release to the ROB entry's monotonic
> `end_of_bb` (the *youngest live* block-end). The implementation conflated that
> with "the *newest-committing instruction right now* has its `end_of_bb` flag
> set", which is a different, non-monotonic predicate. This ADR corrects the
> reading: the release is keyed to a **latched committed-block-end boundary**, a
> monotonic per-thread latch, not the instantaneous commit flag. ADR-0016's
> shared-row hold (`[beq, jal]`) is **preserved**, not loosened.

## Context

Plan-set `2026-09-07` Problem B (M-B, round-1 release-cadence analyzer). Under
the Sv39 page-fault / trap storm (rv64uziccid-v-ziccid, rv64ud-v-fmadd) the
`hist_buf` row pool (depth 64) ratchets to full and never drains. Mechanism
M-A (the rejected-predict back-pressure) correctly stops the wrong-path fall-
through deadlock, but it exposed the underlying drain starvation: M-A throttles
fetch once the pool is full, so the tests time out (149,014 / 215,355 cycles →
TIMEOUT) instead of leaking a wrong bb_idx=0 forever.

The only steady-state drain is `hist_release_head`, gated by the ADR-0016 block-
end gate in `_do_update_step`:

    if not bpu_update_tgt_end and not endBlocked: hold   # release nothing

Two leaks starve that gate:

1. **Type-0 (trap/simple) squash leaks held heads.** `_bulk_squash_to` truncates
   every hist row *younger* than the anchor but never marks the anchor; only the
   type-1 corrective sets `endBlocked`. A committed mid-block conditional anchor
   (the byte-loop `beq@0x2138`, `condOwnAlloc=1 uncond=0 endBlocked=0`) is left
   held with its younger chain gone — and its block's real terminal was squashed
   away, so no fresh `end_of_bb` will ever cover it.
2. **The instantaneous-flag cadence.** Even when a block-end *does* commit, the
   gate releases only while the *current* newest commit carries the flag. Rows
   from a committed backlog are examined on later cycles where the flag is long
   gone, so a committed head can be re-held.

The analyzer's fill trajectory is the signature:
`hist_alloc_pred = +3175` vs `hist_rel_commit = +1764 + hist_rel_squash = +615`
⇒ net **+796** rows retained → pool pins at 64.

## Decision

**Re-anchor the commit-walk release on a latched committed-block-end boundary,
promote type-0 squash conditional anchors to `endBlocked`, and add a leak assert.**
Three coordinated parts (the user chose all three). **Revised 2026-09-08 (grill
gate): Part 1 DROPPED — see the REVISION block at the top; Parts 2+3 retained.**

### Part 1 — type-0 squash sets `endBlocked` on a committed conditional anchor — **DROPPED (2026-09-08)**

When a type-0 squash truncates the younger hist chain, if the anchor row is a
conditional that OWNS its cPred checkpoint (`condOwnAlloc=1`, `condBbIdx>=0`,
`!uncond`) and its younger chain is now gone, set `endBlocked=True` on it. This
mirrors the type-1 corrective rule and ADR-0016 §2: after the squash the anchor
is the effective terminal of its own block, so the commit walk frees its OWN
hist + checkpoint rows.

**Shared rows stay protected.** A not-taken / unowned anchor (`condOwnAlloc=0`)
and a non-conditional anchor are NOT promoted. The ADR-0015 promote-in-place
`[beq, jal]` shared-row hold (the rv64si-p-dirty case) is unchanged: `condOwnAlloc`
and `cpredSquashTrained` remain the protection, and an in-flight shared row is
never an "owned conditional with its younger chain squashed away".

### Part 2 — release keyed to a latched committed-block-end boundary

A new per-thread latch `_state_commit_eob_boundary[tid]` (committed by
`@update_ff`, mirroring the existing `_state_update_fsm_*` walk state) holds the
`bpu_update_bb_idx` of the most recent commit whose instruction is the block
terminal (`bpu_update_tgt_end`). The commit-walk gate becomes:

    release the head iff bpu_update_tgt_end OR endBlocked
                        OR (a committed-block-end boundary is latched)

Because the walk only ever examines the head — the OLDEST live row — a live
latch (a committed terminal row still in the chain) means the head is at-or-
older than that terminal, hence its own block retired (in-order commit) and it
may drain. The latch is cleared when the boundary row itself is released, and on
any squash (which truncates the rows the latch covered). The walk is re-armed
from a live latch even after a squash de-activated it, so a committed backlog
drains autonomously at up to **1 row/cycle** instead of 1-per-instant-end-of-bb.

This is **state-latch logic inside the existing `up_bpu_comb` / `_do_update_step`
blocks** — no new `@update_ff` interface call, no new scheduling constraint. The
per-row "has the boundary passed this head" is read as the head index vs the
latched boundary index; no chain walk is added to `up_bpu_comb` (a chain walk via
`hist_next_ptr`/`count_entries` from `up_bpu_comb` closed an
`hist_buf.up_process ↔ up_bpu_comb` DAG cycle — deliberately avoided).

### Part 3 — leak-detection assertion (user request)

- **Primary (precise, the `+796` signature).** A live head that owns its cPred
  checkpoint (`condOwnAlloc=1`, `condBbIdx>=0`) while a block-end boundary is
  latched (its block has committed) must be released within `_MB_LEAK_BOUND`
  (≤4) cycles. Checked on the `_do_update_step` hold path; per-row `holdAge`
  counter on the hist entry (reset on release via a fresh entry). Fires exactly
  on a held-committed-head that is not draining.
- **Secondary (at-exit conservation).** At a quiescent point (every thread's
  `hist_buf` empty — i.e. `drain-complete`), assert
  `hist_alloc_total == hist_rel_commit_total + hist_rel_squash_total + live`,
  live = 0 at that point. Evaluated in the `@update_once` phase (where the SM is
  already read) to avoid the DAG cycle; bounded by a per-cycle in-flight slack so
  the one-cycle pending-buffer skew between the BPU counters and the SM cannot
  false-fire. Counts the squash-freed rows from the *reachable* chain (matching
  the SM's tolerant squash_to) so the counter tracks the SM exactly.

Both asserts are silent in legitimate runs (including the ADR-0016 shared-row
holds) and provably fire with Part 1/Part 2 disabled (negative test:
`PYO3_MB_DISABLE=part1,part2`). The M-C revision lesson is honored: the assert
catches the real leak without firing on correct behavior.

## Why this is coherent

- Restores ADR-0016's *intended* monotonic `end_of_bb` semantics (the latch is
  monotonic until drained; the instantaneous flag was not).
- HW-faithful: gem5 `bpred_unit.cc` commits and frees per-branch, not
  per-end-of-bb; the per-thread latch + 1-row/cycle drain is the period-accurate
  form of that.
- Both parts reduce to "a hist row frees when its owning block retires, not when
  the newest commit happens to be end-of-bb."

## Consequences

- Touches `bpred_unit_cl.py`: hist-entry factory (new `commitSeen`-free age
  counter `holdAge`), `up_bpu_comb` (latch advance + clear, walk re-arm, squash
  boundary clear), `_do_update_step` (release gate re-key + primary assert),
  `_do_squash` (Part-1 promote), `_bulk_squash_to` (squash-freed row count).
- `cfg_max_hist_depth` is NOT bumped (defers the ceiling — rejected); M-A stall
  and checkpoint SM sizing are untouched.
- Do NOT regress on a future `-v-`/bpred change: the rv64si-p-dirty shared-row
  hold is the guardrail for Part 1's promotion condition.

## Related

ADR 0016 (end_of_bb release discriminator — this corrects its instantaneous-flag
reading), ADR 0014 (1:1 hist↔checkpoint discipline), ADR 0015 (promote-in-place;
`condOwnAlloc`/shared-row protection), M-A (rejected-predict back-pressure,
BPredUnit §1.1/§6.1 + BAC §3.3/§3.4), plan-set `2026-09-07-plan-set-vv-failures.md`
Problem B.
