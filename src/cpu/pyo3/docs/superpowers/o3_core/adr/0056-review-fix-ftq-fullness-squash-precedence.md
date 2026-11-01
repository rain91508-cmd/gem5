# ADR 0056: Review-Fix Rulings — FTQ Fullness, Squash Precedence, Single-Thread Update

**Status: ACCEPTED (user rulings 2026-10-31), LANDED 2026-10-31.** Closes the
blocking/latent items in
`docs/reviews/bac-v2-cl-code-issues-consolidated-2026-10-28.md` and
`docs/reviews/ftq-fetch-cl-code-issues-consolidated-2026-10-30.md`. Related: ADR-0048
(resolve-time training), ADR-0051 (last-2-byte keying), ADR-0052 (fetch unit and the
FTQ/Fetch pair law).

## Context

Two reviews found four design-level gaps that a local code patch would only hide:

1. **C-01 (blocker).** BAC's post-insert FTQ-full check read committed state, which
   excludes the insert buffered in the same pass. A cycle without a tick request skips
   P9 entirely, so the consume leg can hand the storage manager an entry it has no slot
   for; the entry is dropped with no counter and no error.
2. **C-02 (latent).** The BAC squash merge kept the oldest pending event regardless of
   origin. A commit squash can arrive while a decode squash is pending; commit is
   architecturally older and must win. If the decode already issued this cycle, the
   commit must be held, not dropped.
3. **C-03 (latent).** `set_pc`, `clear_states` and deactivate did not clear the pending
   squash, so P0a could retry it against the new front.
4. **C-04 (latent).** `update_req` was called without checking `rdy()`, saved only by an
   unstated one-update-per-tick invariant; the any-tid reduction has no defined
   multi-thread contract.

C-06 is a documentation overclaim: validity and liveness are enforced, but identity is
not, and no identity token exists.

## Decision

1. **FTQ fullness is pending-inclusive for INSERT slots.** `isFull`/`numFreeEntries`
   count `_state_ftq_count + buffered plain insert + buffered bac_to_ftq insert`, so the
   cycle whose insert reaches capacity latches `FTQFull`. **A buffered pop is not
   subtracted:** the SM applies `push_back` (Step 1b) before `pop_front` (Step 5), so a
   pop cannot free a slot for a same-pass insert. The pop's capacity appears after it
   applies; the one-cycle full-release bubble the review accepts remains. Insert `rdy`
   is therefore `not sm_is_full()`, not a pending-pop-derived room.
2. **C-05 asserts both BAC insert sites are `rdy`-checked.** A refusal is a lost FT, not
   a condition to absorb. F-03 adds `ftq_inserts_refused` (capacity refusal) and
   `ftq_inserts_dropped_control` (G8's test-only Invalid/squash contract).
3. **Commit supersedes an un-issued decode squash.** Same-origin events keep
   oldest-wins. A commit arriving after the decode already issued this cycle is held
   (redirect applied, BPU event retried next cycle). The superset premise is stated, not
   history-walked: a retired commit is architecturally older than any decoded
   instruction.
4. **`set_pc`/`clearStates`/deactivate clear the pending squash before P0a.** The clear
   is a same-tick flag consumed by `up_tick`'s seed, because the reset can run before
   the seed.
5. **The commit-update port is single-thread scoped (`MaxThreads = 1`).** BAC asserts
   `update_req.rdy()`; the BPU refuses a multi-thread call. No per-tid port is added.
6. **Assertion A is a producer obligation plus a liveness check, not an identity
   check.** Validity (non-`None`) and reachability are enforced; identity (the row
   belongs to the committing instruction) is assumed and is stated as a residual risk.
   No identity token is added.

## Consequences

- The C-01 blocker is closed by the same-cycle latch; the F-03 counter remains as the
  witness for a future producer that ignores `rdy`.
- C-02/C-03/C-04 are latent in today's composed model; their pins are block tests with
  a real FTQ or a scripted BPU backpressure slot.
- The FTQ's full-release path keeps one cycle of conservatism when a pop is pending;
  the review explicitly accepts that bubble. Do not "optimize" it by subtracting the
  pending pop unless the SM apply order changes first.
- `get_oldest_bpu_anchor` / `find_oldest_bpu_anchor`, `NoGoodAddr`, the
  predicted-branch control, the vacuous `pt_icache_req_valid` veto, `BACTickResp` and
  the dead txn counters are deleted; the key-form guard is strengthened to a
  variable-agnostic shape.

## Gates

- Block suites: Fetch, FTQ, BACV2, BPredUnitV2, FrontEnd, ICache, Decode, Commit,
  O3Control, Testbench (one pytest session per directory).
- Six committed streams byte-identical (`ziccid` PASS + illegal combination never
  committed); `-p-` 204/204 dark and armed.
- `cl_checker --fv-strict` clean on the non-BPU changed files; BPU 39 errors / 3 warnings
  (the recorded baseline); `spec_law_scan.py` clean.
- C-01 non-vacuity: the no-tick-request BAC test fails when only the pending-insert
  count is reverted (the 8th insert is followed by a ninth attempted into a full SM).
- C-02 non-vacuity: the commit-over-decode and held-commit tests fail against the
  pre-fix merge; C-03's three reset tests fail when the clear is removed.

Measured landing: Fetch 268, FTQ 159, BACV2 110, BPredUnitV2 693 + 2 xfail, FrontEnd 21,
ICache 63, Decode 122, Commit 74, O3Control 45, Testbench 134 + 1 xfail; `-p-` 204/204 dark,
armed and TAGE-armed; five committed streams byte-identical (add 2466, rvc 1723, ziccid 13287,
memcpy 37826, median 49605).
