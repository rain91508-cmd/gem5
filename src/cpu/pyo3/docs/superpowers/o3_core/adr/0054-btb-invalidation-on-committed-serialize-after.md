# ADR 0054: The BTB Is Invalidated by a Committed Serialize-After Redirect

**Status: ACCEPTED (user ruling 2026-10-26), landed as task #55.** Supersedes the "wired,
never driven" state recorded by ADR-0050's #54 ruling. Related: ADR-0049 (the two BTB arrays
and their flush), ADR-0052 D10 (the I-cache flush deletion, which this does not revive),
ADR-0051 (last-2-byte keying).

## Context

`BTBv2CL.flush_req` has existed since v1 and was never issued in either configuration: the only
event that wants it is a committed serializing instruction, and `fence.i` reached the front end
only as a squash-after, never as an invalidate. #54 (ADR-0050) kept the surface rather than
deleting it, on the grounds that a stale BTB target is repaired before commit (Decode Case 1 /
the D16 continuity check, or resolve), so the absence is an accuracy gap rather than a wrong
answer. That repair attribution is the correct one and is restated here; the gap it leaves is
the one this ADR closes: after self-modifying code and a `fence.i`, the BTB can keep predicting
a branch that no longer exists, and a stale **L2** window in particular can re-install on the
next probe (ADR-0049 §13 requires a flush to clear both arrays).

## Decision

**Trigger.** Every **committed serialize-after** event — `fence.i`, the CSR writes decode marks
serialize-after, and `sfence.vma`. Not only `fence.i`: the commit FSM's `SquashAfterPending`
state is already the architecture's "serialize instruction fetch" event, a BTB clear on a CSR
or `sfence.vma` is harmless, and narrowing to `fence.i` would need a new per-instruction bit
carried from Decode to the ROB. The user ruled for the broad event; the measured cost on the
six ELFs is recorded below, and the narrow bit remains an option if a workload shows it matters.

**Owner and timing.** Commit raises a per-thread **level** `bc_serialize_after_squash` while
its FSM is in `CommitStatus.SquashAfterPending`. The level is on the backward bus (a new field;
the dead `bc_serialize_after_active` is **not** overloaded — it asserts before commit and
deasserts at Phase 1, so it is absent at the Phase-2 redirect). BAC owns the BPU and is the only
block applying the redirect, so **BAC turns the level into exactly one pulse** at the `_squash`
it dispatches. A one-cycle Commit pulse would be lost when the squash dispatch is deferred by
back-pressure; a level plus a pulse at the redirect is one flush per redirect regardless of the
dwell.

**Scope and fan-out.** The flush is **global** (`BTBFlushReq` has `valid` only): no tid, no
address, all banks/sets/ways/window records/target pools of **L1 and, when armed, L2**. An
L1-only flush is not a flush, because a stale L2 window re-installs on the next probe.

**Ordering.** Two constraints are load-bearing: `U(BAC.up_tick) < M(BAC.btb_flush_req)` and,
inside `BTBv2CL`, `M(s.flush_req) < U(s.banks[b].up_process)` for every bank. Without them the
bank's `up_process` can run before the broadcast, applying the flush a pass late — too late for
the first post-redirect read at R+1. The bank latches the flush in the redirect cycle R and
commits it at the R→R+1 edge; a same-cycle read answers from committed state and is not
protected, but no post-redirect read occurs in R.

## Alternatives

- **`fence.i` only (new ROB bit).** More precise, more plumbing (Decode→ROB carrier, a second
  Commit field, tests). Not taken: the broad event is already the architecture's serialize
  point, and the only measured cost is on CSR-heavy tests (below). Revisit if a workload shows
  the CSR flushes matter.
- **No flush (#54 status quo).** Keeps the accuracy gap and, specifically, the L2
  stale-window re-install; a stale target is still repaired before commit, so this is not a
  wrong-answer hole, but it is a real one for SMC.
- **Per-bank / per-tid invalidation.** Rejected: the flush carries no address by design
  (§1.6.1), and a partial flush is the one state the port's "no address" carve-out exists to
  make unrepresentable (ADR-0050 #54).

## Consequences

- Committed streams are unchanged on the six measured ELFs — the flush repairs a prediction,
  not an architectural result. Cycles move where a serialize-after occurs: on the 2026-10-26
  tree `add` 2462, `illegal` 4775 (+155), `move` 2726, `memcpy` 37816, `median` 48331 (+390),
  `fence_i` 1972. The `illegal`/`median` cost is the broad trigger's CSR flushes, recorded
  rather than explained away.
- The `btb_v2_cl.py` "WIRED, NEVER DRIVEN" block and the BPU spec §1.6.1 are restated; ADR-0050
  #54's ruling is amended, not deleted (the port was kept for this event).
- The earlier "caught by mispredict recovery" shorthand is corrected: the repair is Decode
  Case 1 / the D16 continuity check (or resolve), and it is why the absence was an accuracy gap
  rather than a wrong answer.

## Gates

BPredUnitV2 568 + 1 xfail, Commit 72, BACV2 97, FrontEnd 21, O3Control 45; the flush fixture's
7 tests (including the one-pulse and L1+L2 pins); six committed streams byte-identical;
`-p-` **204/204 dark and 204/204 armed** (`/tmp/55_pm_*.log`).
