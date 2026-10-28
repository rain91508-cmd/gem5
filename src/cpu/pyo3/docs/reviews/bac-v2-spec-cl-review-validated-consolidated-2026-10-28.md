# BAC v2 spec / CL — validated consolidated review

**Date:** 2026-10-28
**Scope:** `src/cpu/pyo3/docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (834 lines),
`src/cpu/pyo3/pymtl3/o3/bac_v2_cl.py` (1,673 lines), the BAC/BPU/FTQ
interfaces, and the companion `BPredUnit_CL_v2_Block_Spec.md` only where the
BAC spec cites it. L2 TAGE is out of scope as an implementation, as in all
four source reviews; BAC's coupling to TAGE configuration is in scope
(see V-18).

**What this document is.** A second-order review: it takes the four
independent BAC v2 reviews listed below, re-checks every distinct claim
against the spec text and the CL source, deduplicates them, and keeps only
what survives that check. Where a claim did not survive, it says so and why.
Where four reviewers agreed but were all wrong, or where only one reviewer
caught something, that is stated explicitly — agreement is not treated as
validation.

**Amendment (second pull, same day).** After the first version of this
consolidated review, a fresh `git pull` fast-forwarded `pycpu` from
`3ad6afaffc` to `5295483c13` ("add 1 bac v2 review", Chen Peng,
2026-10-27 23:25 EDT), adding exactly one further review, which was
then validated the same way and integrated below as **R-E**. The
verdict does not change. The new findings are V-23–V-26 and the
new refuted/partial items R-8–R-10; V-08 is refined by R-E's age
argument (see R-8). No earlier verdict was reversed by R-E except
where stated: R-E joins R-B, R-C, and R-D in missing V-01, so the
transport defect was missed by four of the five source reviews.

**The five source reviews** (short names used in the attribution column):

- **R-A** — `review_2026-10-28-bac-v2-spec-cl-independent.md`
  (H1–H2, M1–M9, L1–L11)
- **R-B** — `review_2026-10-28-bacv2-spec-cl-independent-comprehensive.md`
  (F-01–F-17)
- **R-C** — `review_2026-10-28-bacv2-spec-cl-consolidated.md`
  (A-1–A-11, B-1–B-5, C-2–C-5)
- **R-D** — `bac-v2-spec-cl-review-2026-10-28.md`
  (S-1–S-10, C-1–C-9, L-1–L-5, F-1–F-4)
- **R-E** — `review_2026-10-28-bac-v2-spec-cl-main-agent-review.md`
  (§1.1–§1.8, §2.1–§2.5, §3.1–§3.6, §4.1–§4.7; added by commit
  `5295483c13`)

**Validation method.** Each claim was traced to (a) the normative spec
sentence it cites, (b) the CL code it cites, and (c) the surrounding code
that decides whether the cited path is reachable in the composed model or
only in a block-test stub. Line numbers are from the tree as reviewed.
Verdicts used:

- **Confirmed** — the spec sentence, the code, and the reachable behaviour
  all agree with the claim.
- **Confirmed, refined** — the claim is right in substance, but its
  severity, scope, or mechanism needs correction (the refinement is the
  validated finding).
- **Latent only** — the defect is real under the spec's own premises
  (e.g. backpressure that can persist), but is not reachable in the
  composed CL as shipped, because another component drains the port every
  cycle. These are still spec/CL defects: the spec states the premise, and
  RTL built from the spec will not inherit the CL's accidental protection.
- **Refuted** — the claim does not hold as stated; the section says what
  does hold instead. Refuted claims are not carried into the fix list
  except as a one-line spec clarification where the wording invited the
  misreading.
- **Unverified here** — could not be checked in this session for the reason
  stated; it is not treated as confirmed.

**Important limitation — tests were not re-run in this session.** All four
source reviews report the BACV2 block suite passing (99 passed). In this
checkout that claim could **not** be reproduced: `pymtl3_submodule/` is
empty (the PyMTL3 submodule is not initialised here) and there is no
`venv/bin/python` in the tree, so no block test was executed for this
consolidated review. Nothing in this document relies on a test result I
did not see; test citations below are reported as the source reviews'
evidence, and the one place where that matters most (V-01) is flagged as
needing a real-FTQ test precisely because the existing suite does not
cover it. A future run of the BACV2 suite in a complete checkout should
confirm the 99-pass baseline before any fix is landed.

## 1. Verdict

**Do not sign this off yet as a complete, hardware-ready spec, and do not
sign off the L2 (multi-cycle) configuration as functionally correct.**

The one-cycle core is sound. The spec's conceptual chapters (§0, §0.1,
§0.2) and the CL's one-cycle generation, squash, and reject machinery
match each other and survive every check in this consolidation
(see §2). That is not a small thing: the last-2-byte convention, the
absolute member bitmap, the FT-end laws, and the squash/retry laws are
the hard part, and they are right.

What fails is the rest, in three distinct ways:

1. **One functional defect in the L2 transport (V-01, Blocker).** The
   finalize-consume leg can insert into an already-full FTQ. Three of
   the four source reviews said the transport "conforms"; that verdict
   is overturned here. The defect is L2-only: the one-cycle path is
   protected by its entry test, the consume path is not.
2. **Spec text that an implementer would follow into a measured defect
   (V-02, V-03, Blocker/High).** The type-1 squash anchor is named as
   the wrong signal, and the priority chain conditions the commit walk
   on `!P1` while also calling it non-exclusive. Both are unanimous
   across all four reviews and both are confirmed. Either one, coded
   from the spec alone, reproduces a defect the CL's own comments
   document as measured.
3. **A spec that is not self-contained where it claims to be (V-04–V-07,
   V-13, High).** Whole shipped mechanisms — the serialize-after BTB
   flush, the transport ports and state books, the resolve port, the
   decode type-0 covering rung — have no BAC-side statement, and the
   tick order is given in three incompatible numberings. The
   "self-contained" claim on page 1 is false for the multi-cycle
   configuration and for BAC's own interface tables. R-B's verdict
   that the spec is "largely self-contained" is too generous and is
   not adopted here.

Everything else in the fix list is a real but smaller defect: latent
correctness gaps that the composed CL accidentally avoids, hardware
budget statements that do not close, and stale text left by successive
rulings. None of it requires rethinking the design. V-01 requires a
code fix; V-02/V-03/V-05/V-06 require spec edits before any RTL
handoff; the rest can be fixed in the same spec pass.

## 2. What is good — verified, not merely uncomplained about

All four reviews agree on this list, and re-checking confirms it. Do
not let the fix pass disturb these:

- **Last-2-byte keying (§0.2).** `l2b = pc + sz − 2`; FT end
  `window_base + 2·offset + 2` with no size term; `term_slot =
  (end_pc − window_base)/2 − 1` serving both the taken-terminal and
  the window-edge case; the absolute bitmap from `rec.offset`
  (`_slots_bitmap`, `bac_v2_cl.py:113-132`); the key filter keeping
  equality as a real member (`:1205-1213`); `k_cnt` derived at the key
  with the window guard (`bpred_unit_v2_cl.py:1807-1821`, key-based
  `_member_ft_off` at `:1749-1770`). No `k_cnt` field exists on any
  BAC port.
- **One-cycle generation order (§3.3).** Entry test → one window read
  → key filter → one `predict_ft` call (including `count = 0`) →
  insert → advance → post-insert fullness check. A `hist_full`
  reject emits nothing and holds both PCs; the window is re-read on
  retry. In the one-cycle path the post-insert check's one-cycle
  staleness (V-16) is harmless because the next cycle's entry test
  reads the updated count before any further insert.
- **Squash machinery (§1.4, §3.2).** A P1/P3a squash sets `Squashing`
  so the same cycle's generation cannot run; no separate cancel
  path is needed. `pending_squash` is a register, the issue budget
  is an explicit per-tick local, `Squashing` holds while a squash
  is un-issued, and a retried squash restores `Running` the cycle
  after it lands. R9 retry-never-drop holds for the issue itself;
  the caveat is only about which event survives a merge (V-08).
- **Anchor validation (§1.5, §1.6).** `_anchor_or_fail`
  (`bac_v2_cl.py:417-448`) rejects absent, negative, or unreachable
  anchors, naming the origin. There is no fallback for the commit
  type-0 arm. The decode arm's covering rung is the exception, and
  it is a spec defect (V-07), not a code accident.
- **Catch-up release (§0.1, BPU §3.3).** The release walk keyed on
  `commit_bb_idx != head`, bounded per cycle by
  `cfg_max_releases_per_cycle` (default 1) and resumed from the
  retained target, is coherent — *given* the weak form of
  Assertion A. The strong form is a separate, unproven obligation
  (V-12).
- **No CAM in BAC's datapath.** One window read per FT, 16 parallel
  offset comparators, an OR-tree bitmap. The CAM-like structures
  that do exist are outside BAC's steady-state path or are
  assertion-only (V-15).
- **Throughput, steady state.** 1 FT/cycle, ≤32 B per FT, ≤1 taken
  terminal per FT, FTQ depth 8. The straddle cost (+1 FTQ entry,
  +1 predict, +1 row read) is stated and measured in §0.2(7).

## 3. Validated findings

Findings are ordered by severity, not by source review. "Sources"
names every source review that raised the substance of the finding;
a finding raised by only one review is not demoted for that reason —
V-01 is the proof.

### V-01 — BLOCKER: L2 finalize-consume can insert into a full FTQ (functional defect, L2 only)

**Sources:** R-A (H1) only. R-B, R-C, and R-D all described the
transport as conforming; that description is **overturned**.

**Verdict: Confirmed as a design gap; the exact symptom (silent drop
vs. assertion failure) is unverified here and must be pinned by a
test.**

**Evidence.** BAC §4.6 and BPU §3.9 state the law as "FTQ full,
checked at **finalize**; a full FTQ stalls finalize and transitively
`ready`". The consume leg in the CL does not implement that law at
the point where it matters:

- `_consume_finalized` (`bac_v2_cl.py:709-799`) runs whenever
  `_next_bacStatus == Running` (`:1501-1506`). It has **no
  pre-insert fullness check**. It marks the record consumed, calls
  `s.ftq_insert(...)` (`:779-792`), advances `bacPC`, and only then
  checks `s.ftq_is_full(tid)` (`:796`).
- `ftq_is_full` reads `_state_ftq_count` (`ftq_cl.py:374-382`), a
  committed count that does not include an insert issued this
  cycle. So the cycle that fills the FTQ does not latch `FTQFull`;
  the latch lands one cycle later — and in the consume leg, the
  next thing that runs is another consume, because the status is
  still `Running`.
- The FTQ's own guard does not save it: `bac_to_ftq_rdy`
  (`ftq_cl.py:340-347`) returns False when the storage manager is
  full, but BAC calls `ftq_insert` without consulting that `rdy`,
  and the FTQ's drain (`ftq_cl.py:1012-1027`) calls
  `sm_push_back(tid)` and, when it returns `INVALID` (free list
  empty), simply does not increment the count and does not record
  the loss — no counter, no error on that branch.
- The interleaving is therefore reachable: FTQ count 7 at cycle X,
  BAC consumes a record and inserts (count 8 at X+1); the
  post-insert check at X reads 7, status stays `Running`; the BPU
  at X also finalized a further window into the skid, because
  BAC's level at X said "not full". At X+1 the FTQ is full and
  `notify_ftq_full` stalls the BPU's *new* finalize — but the
  record already in the skid is still there, BAC's status is
  still `Running`, so BAC consumes it and pushes into a full
  storage manager. `bacPC` advances past the dropped FT, and the
  `rec.start_pc == bacPC` assert (`:744-749`) does not catch it,
  because the next record starts exactly where the dropped one
  ended. The FTQ stream is missing one FT and its fetch range is
  never fetched.
- The BPU comment that argues this cannot happen
  (`bpred_unit_v2_cl.py:3527-3536`, "the record cannot be LOST;
  it can only be HELD") assumes the consumer checks fullness
  before taking the record. BAC's consume leg does not. The
  comment's premise is false for this leg, so the argument
  collapses.
- Why the existing suite misses it: the finalize/consume tests
  script `ftq_is_full` as a harness boolean and never forward it
  to the real FTQ's count, and the one test that claims to pin
  the order flips `full` from inside the insert, which proves
  call order but not that the real storage manager can accept
  the entry.

**Symptom caveat (honest, not a retreat).** Whether a call into a
not-ready `bac_to_ftq` callee in PyMTL3 CL buffers the request
(silent drop at the storage manager, as R-A describes) or raises
on the `rdy` violation cannot be settled from this checkout,
because the PyMTL3 submodule is empty here and its interface
source is not available to read. Either outcome is a failure of
the same law — a lost FT or a dead run — and either outcome is
fixed by the same change. The consolidated verdict is therefore
"confirmed gap, symptom to be pinned by test", not "confirmed
silent drop".

**Fix (either option, not both).** (a) Make FTQ fullness
pending-inclusive (`_state_ftq_count + pending inserts − pending
pops` in `is_full`/`is_ready`), so the cycle whose insert fills
the FTQ latches `FTQFull` post-insert and gates both consume and
generation next cycle — this also fixes V-16's semantics; or
(b) add a pre-insert gate in `_consume_finalized`: if
`ftq_is_full(tid)`, return without marking the record consumed,
without moving `bacPC`, without decrementing
`windows_in_flight`, and without accepting a new window (the
"finalize stalled ⇒ `ready` low" posture §4.6 already states).
In both cases add a test with the **real FTQ**: fill it via BAC's
own inserts with no pops, verify the pending record is not
consumed until a slot frees, that no insert is dropped, and that
the emitted FT stream is contiguous.

### V-02 — BLOCKER: the type-1 squash anchor is named as the wrong signal in the spec

**Sources:** R-A (H2), R-B (F-01), R-C (A-1), R-D (in §2
conformance table). Unanimous.

**Verdict: Confirmed.**

**Evidence.** BAC §1.5's `bc_commit_bb_idx` row says the signal
"walks/updates (§3.6) **and anchors type-1 squash**"; BAC §3.2's
P1 pseudocode passes `bc_commit_bb_idx` as the type-1 anchor;
BPU §1.4 repeats it. The model anchors **both** squash types at
`tick_req.bc_bb_idx[tid]` (`bac_v2_cl.py:910-918`), and the
comment at `:891-909` explains why: `bc_commit_bb_idx` is the
commit head's row, which sat at the list tail while the
mispredicting branch's row was older, so `hist_squash_to` freed
almost nothing and stranded every flushed row (the measured
F-73 defect). The interfaces agree with the model:
`bac_ctrl_ifc.py:41-46` describes `bc_bb_idx` as "for squash"
and `bc_commit_bb_idx` as "for training walk boundary";
`commit_cl.py` and `o3_control_cl.py:409-414` say the same.
The spec also never declares `bc_bb_idx` in its §1.5 table at
all; it appears only in §1.4 prose. A reader implementing from
§1.5/§3.2/BPU §1.4 rebuilds the measured defect.

**Fix.** Split the §1.5 row: `bc_bb_idx` (row of the
squashing/correcting instruction, both squash types) and
`bc_commit_bb_idx` (P2 walk only, §3.6). Fix §3.2's P1
pseudocode and BPU §1.4's type-1 bullet the same way, and fix
the shared interface doc `bpu_squash_ifc.py:35-38`, which still
documents `bb_idx` for type 0 as the FTQ-oldest anchor (see
V-07).

### V-03 — HIGH: §3.2's `P2 … && !P1` contradicts its own prose, the model, and soundness

**Sources:** R-A (M1), R-B (F-03), R-C (A-2), R-D (C-1).
Unanimous.

**Verdict: Confirmed; the model is right, the spec text is wrong.**

**Evidence.** §3.2's chain writes `P2 bc_commit_bb_idx valid
&& !P1: update_req(bb_idx) (non-exclusive; falls through)`.
The guard and the parenthetical contradict each other: P1 ends
in a `return`, so a `!P1`-conditioned P2 *is* exclusive. The
model orders P2 **above** P1 (`bac_v2_cl.py:835-883`) and fires
it unconditionally, with the stated reason that a commit event
arriving on a `bc_commit_squash` cycle would otherwise be
dropped by P1's early return; the behaviour is pinned by
`TestBACV2CommitEventSurvivesCommitSquash`. The spec's rule, if
implemented, strands a row on every mispredict cycle: under
BPU §3.3's catch-up release rule a row frees only when a later
commit names a different row, and a mispredicting branch commits
on its own squash cycle — suppressing that event strands its
row, one row per mispredict, until the arena pins.

**Fix.** Delete `&& !P1` from the chain; state the executed
order once (resolve, P2 walk, P1, P3a, then the status legs,
with P8 and the retry leg ahead of the chain — see V-04).

### V-04 — HIGH: three incompatible tick numberings, and P8/P0a/P1.5/P1.6 are missing or misplaced

**Sources:** R-A (M2), R-C (A-10), R-D (S-1). R-B does not raise
it; the omission does not weaken it.

**Verdict: Confirmed.**

**Evidence.** §3.1 numbers P1 = `checkSignalsAndUpdate`,
P2 = generate. §3.2 numbers P1 = commit squash, P2 = commit
walk, P3a = decode squash, P6–P10 = status legs. §4.1 numbers
P0 = check, P1 = generate, P2 = the `@update_ff`. The model
executes, per `up_tick` (`bac_v2_cl.py:1379-1558`): P8
(Squashing→Running auto-transition) → P0a (squash retry) →
P1 chain (resolve, P2, P1, P3a, status legs) → deactivate →
P1.5 finalize-consume → P1.6 retry-consume → generation.
P8's before-the-chain placement is load-bearing: if it ran
after a same-cycle squash it would immediately undo the
`Squashing` set by P1 and the cycle's generation would not be
cancelled, contradicting §3.2's own "squash cancels this
prediction". The spec's own list of "leg markers present in the
code" omits P8 and P0a.

**Fix.** One numbering, used once, with phases and priority
legs labelled distinctly (e.g. phases for the tick, legs for
the priority chain), and an explicit statement of P8/P0a's
position and why, plus the P1.5/P1.6 position from V-13.

### V-05 — HIGH: the serialize-after BTB flush is a shipped mechanism with no spec statement, and §0.2(6) contradicts it

**Sources:** R-A (M3 item 1), R-B (F-02), R-C (A-4), R-D
(§4 conformance). Unanimous on the missing statement; R-B
additionally notes the contradiction.

**Verdict: Confirmed.**

**Evidence.** `bc_serialize_after_squash` (input,
`bac_ctrl_ifc.py:47-54`) is seeded per tick
(`bac_v2_cl.py:1415-1418`), and `_squash` pulses
`btb_flush_req` once per redirect when the level is set
(`:614-615`), with scheduling edges to the L1 and L2 banks
(`:1646-1673`). `test_bac_v2_btb_flush.py` covers it. The BAC
spec contains zero mentions of either signal (verified by
grep in R-B and R-C; the strings "serialize" and "btb_flush"
do not occur in it). Worse, BAC §0.2(6)'s final sentence still
states that the BTB keeps a taken record for a branch that
self-modifying code removed "because the flush port has no
producer" — as of the closed task #55 (2026-10-26, recorded in
the project status board), the producer is BAC itself. The
spec's only BAC-side text on the flush port says the opposite
of the shipped design.

**Fix.** Add a §1.5 row (`bc_serialize_after_squash`), a §1.6
row (`btb_flush_req`, one pulse per serialize-after redirect,
`rdy` = buffered-flush AND), a §3.2/§3.4 sentence placing the
pulse at `_squash`, and replace §0.2(6)'s #55 clause with the
closed semantics (flush-at-redirect, plus the remaining
I-cache-late caveat only if it is still real). State the
pulse-drop law too: `rdy()` False means a flush is already
buffered this cycle, and because the flush is global one
buffered flush covers consecutive redirects — that reasoning
currently lives only in a code comment (`bac_v2_cl.py:604-614`).

### V-06 — HIGH: BAC's own port and state inventory is incomplete; one listed port is a phantom

**Sources:** R-A (M3), R-B (F-06), R-C (A-4/A-5), R-D (S-2,
L-1). Unanimous in substance.

**Verdict: Confirmed.**

**Missing from BAC §1.5/§1.6/§1.7 (all implemented in the CL):**

| Surface | Where it actually lives today |
|---|---|
| `resolve_req` + `BranchResolve` fields | §3.2's ADR-0048 note and §8's delta row only; no §1.6 row |
| `bpu_void_inflight`, `bpu_notify_ftq_full`, `bpu_retry_pending` | BPU §1.8 (shapes, pull-order); BAC §4.6 (mechanisms) — no BAC-side port statement |
| `btb_flush_req`, `bc_serialize_after_squash` | ADR-0054 only + CL (see V-05) |
| `ftq_bb_idx_covering` (decode type-0 rung 2) | §1.3 prose only; not in §1.2's port list (see V-07) |
| `lookaheadPC`, `windows_in_flight`, `consumed_record` | CL only; BAC §2.1 omits all three, and §4.6 claims BAC owns "exactly one new view: `lookaheadPC`" — contradicted by the two books the consume leg needs |
| `bc_bb_idx` | §1.4 prose only (see V-02) |

**Phantom in the other direction:** §1.7 lists `updatepc`
("thread start/commit pc reload") as a retained v2 port. No
such port exists in `bac_v2_cl.py` or `frontend_cl.py`. The
real mechanisms are the plain accessor
`clear_states(tid, committed_pc)` (`bac_v2_cl.py:1358-1366`,
called only by block tests, never by the composed core) and
the bus field `bc_committed_pc` (`bac_ctrl_ifc.py:79`, filled
in `frontend_cl.py:240`), which **no code reads**. Either
specify the mechanism that exists (and whether composed runs
ever reload) or delete the row.

**Fix.** Add the missing rows to §1.5–§1.7 (or a new §1.8
"auxiliary control edges" table) with one line of law and a
pointer each, and correct §2.1 to list the transport state
with its bounds (in-flight bound
`predict_latency × maxFTPerCycle`, V-13) and census laws.

### V-07 — HIGH: the FTQ-anchor ban is overstated, and the real decode rule is missing

**Sources:** R-A (M5), R-B (§1.3 cascade, F-07), R-C (A-4),
R-D (S-9). Unanimous in substance.

**Verdict: Confirmed.**

**Evidence.** Three normative statements cannot all be true:

- BAC §1.2: "**No anchor is read from the FTQ.**"
- BAC §1.3: the anchor may be "the `bb_idx` of the FTQ entry
  covering the correcting branch / resume PC".
- BAC §1.4: an absent, negative, or unreachable value **FAILS
  the run**; "there is deliberately no `valid=0` escape and no
  repair-only mode"; the withdrawn fallbacks are "the measured
  cause of the `rv64ua-p-lrsc` strand".

The model implements the §1.3 rung for decode type-0 only:
`_decode_type0_anchor` (`bac_v2_cl.py:488-526`) accepts the
stamped row if `hist_is_reachable`, else tries the covering
row via `ftq_bb_idx_covering`, else fails. The commit type-0
arm has no covering rung — its fallback is NONE. So an
*unreachable* decode stamp silently switches anchors to a
live covering row instead of failing, which is the opposite of
§1.4's law, and it makes `hist_is_reachable` (an O(depth)
list walk in `storage_manager_cl.py:420-437`, whose own
comment calls it debug-only) a **functional selector** on the
decode-squash path, not an assertion. In RTL that becomes a
membership/range unit on a redirect path. The interface doc
`bpu_squash_ifc.py:35-38` still teaches the withdrawn rule
("type=0: `bb_idx` = `ftq_anchor_idx` (oldest FTQ anchor)"),
and `ftq_cl.py:543-575` (`get_oldest_bpu_anchor`) still
claims the retired role, with no caller.

**Fix — a decision, not just an edit.** Either (a) the
coherent rule: the decode producer **must** stamp a live row,
reachability is assert-only like every other source, and an
absent stamp fails the run — which deletes the covering unit
entirely; or (b) the covering rung stays as a real rung, in
which case delete §1.2's ban, declare `ftq_bb_idx_covering`
in §1.2/§1.3 with its 8-entry range-match form and
oldest-matching-entry priority, and state that the §1.4
fail-on-unreachable law applies to the *covering* result, not
to the stamp alone. What must not remain is the current
combination, where the spec simultaneously bans, sanctions,
and fails the same substitution. The same decision also
settles V-15's second CAM-like structure: under (a) it is
assertion-only; under (b) it is a declared unit.

### V-08 — HIGH (latent): the squash-merge "superset" property is asserted, never enforced, and oldest-wins can retain the wrong redirect

**Sources:** R-A (M6), R-B (F-10), R-C (A-11), R-D (C-2).
Unanimous that the property is unproven; R-A adds the
precedence argument adopted here.

**Verdict: Confirmed, latent only in the composed CL.**

**Evidence.** §3.2: "the retained event's anchor must free a
**superset** of what the discarded event's anchor would free —
otherwise dropping the younger event would strand the rows it
was going to free." The model simply drops a younger event
when the slot is occupied (`_buffer_retry`,
`bac_v2_cl.py:562-564`; P1/P3a early return via
`_squash_this_cycle`), with no check of the superset
relation and no proof that event age orders anchors. The
spec's argument that age implies the property is not stated,
and it is false in one important case: program order is not
arrival order. A decode Case-1 squash can be pending (BPU
slot busy) when a **commit** squash arrives. The commit's
redirect is authoritative — its causing instruction is older,
and everything younger, including the decoded instruction, is
killed. Keeping the decode's `next_pc` and dropping the
commit's `pc` leaves the frontend at a PC the backend has
already discarded, and the retained (younger) anchor frees a
*subset*, violating the spec's own rule; the rows between the
two anchors are stranded because their instructions will never
retire and therefore never trigger a catch-up release.

**Why it is latent, not live, in the composed CL.** The BPU
drains its `_pending_squash` every pass
(`bpred_unit_v2_cl.py:5411-5422`), so `squash_req.rdy()`
cannot stay False across a cycle in the composed model, and
the whole R9 retry path is exercised only by block tests with
a hostile stub. In the one-cycle window where a retry and a
new squash coincide, the retry clears the slot before the
chain runs, so the new squash buffers (and its redirect is
applied immediately) rather than being dropped. The hole
opens only if backpressure can persist — which is exactly
what R9's "retry, never drop" premise contemplates, and what
an RTL BPU with a deeper squash pipeline may exhibit.

**Why R-B's rescue argument does not save it.** R-B argues a
dropped younger redirect is re-established downstream when the
re-fetched path re-detects the condition. That holds for a
dropped younger *corrective* whose branch is wrong-path and
re-trains on the correct path, and for a dropped decode
redirect on a path that is actually re-fetched. It does **not**
hold for the commit-over-decode case above: the decoded
instruction is younger than the commit mispredict, its path
is dead, and it will not be re-fetched after the commit
redirect — so there is no re-detection to rescue it.

**Fix.** State a **program-order precedence** rule (a commit
squash always supersedes a pending decode squash; the pending
decode redirect is replaced, not retained), and make the
superset property a checked assertion in the merge path (or
state the in-order-commit/wrong-path-decode premise that
makes it hold, if the designers can prove it). Keep
oldest-wins for equal/precedence-ordered sources. Also fix
the `_buffer_retry` docstring (`bac_v2_cl.py:555-560`):
"The redirect is applied IMMEDIATELY, and the status does
NOT hold" is false — the code sets `Squashing` and P8 gates
on the empty slot, and the spec says the hold is
load-bearing. A stale docstring in the dangerous direction.

### V-09 — MEDIUM (latent): `clear_states` / `set_pc` / deactivate do not clear the pending squash

**Sources:** R-A (M7), R-C (A-7), R-D (C-6). R-B does not
raise it.

**Verdict: Confirmed, latent only.**

**Evidence.** §3.5 says "`bacStatus ← Running; bacPC ←
committed_pc; ack/pending cleared` (+ `ftq_reset_state`)".
`clear_states` (`bac_v2_cl.py:1358-1366`) sets status and
PCs and resets the FTQ, but never clears
`_next_pending_squash` (nor `_state_pending_squash`); the
same is true of `set_pc` and the deactivate leg. A thread
reset landing while a squash is pending leaves P0a to retry
the **old** squash after the reset, against the new front,
and `_anchor_or_fail` will fail the run against a possibly
dead anchor. Latent today for the same reason as V-08 (the
pending slot cannot persist in the composed model), but it
is exactly the kind of state §3.5 says must be cleared.

**Fix.** Clear the pending slot (and the per-tick budget) in
`clear_states`, `set_pc`, and deactivate, or change §3.5's
sentence to state the intended survival — and add a block
test for reset-with-pending-squash. The §3.5 sentence also
references deleted v1 state (`_next_resteer_ack`,
`_pending_bac_resteer`); delete those references in the same
edit.

### V-10 — MEDIUM (latent): `update_req` has no backpressure rule in the spec and no `rdy` check in the model

**Sources:** R-C (C-2), R-D (C-5), R-A (L8, partial).
Unanimous that the rule is missing; the reachability caveat
below is this consolidation's refinement.

**Verdict: Confirmed, latent only.**

**Evidence.** §1.6 gives `update_req` an `rdy` ("train slot
free (commit mode) else always"); BPU §4.3 assumes
"`update_req` buffered"; **nothing states what BAC does when
`rdy()` is False**, and the model just calls it
(`bac_v2_cl.py:876-883`) — no `rdy()` check, unlike
`resolve_req`, which raises (`:824-832`). The BPU's pending
slot is single-entry per tid and `_buffer_update`
**overwrites** it (`bpred_unit_v2_cl.py:3823-3830`), and
`_update_rdy` (`:3965-3969`) is an any-tid reduction. The
code comment's claim that a back-pressured mark "is retried
next cycle, because the committing instruction … so the mark
fires again" is false on its face: the commit event is one
cycle and `bc_commit_bb_idx` re-arms to `None`
(`bac_v2_cl.py:871-875`, in the same comment block). A future
multi-retire or drain stall would silently drop a release
and pin a row.

**Why latent.** The BPU drains its pending update every
pass, and at most one update per tick meets a per-tick drain,
so no loss is reachable in the composed model today. That
does not make the spec gap go away: the invariant ("≤1
update/tick, drained per tick") is stated nowhere on either
side.

**Fix.** Check `rdy()` and raise (same law as resolve), or
state and assert the "≤1 update/tick, drained per tick"
invariant on both sides. Also note the any-tid reduction:
at `MaxThreads > 1` one tid's pending update closes the
port for all tids; §9 should either state the
`MaxThreads = 1` restriction or define the per-tid port.

### V-11 — MEDIUM: "forwarded verbatim" is false for the corrective payload, in two places

**Sources:** R-B (F-08), R-C (C-3, C-4), R-D (C-4, C-8).
R-A does not raise it as a finding (it notes the payload in
passing).

**Verdict: Confirmed; the code is right, the spec sentence is
wrong.**

**Evidence.** BAC §1.5 lists the corrective payload as
"forwarded verbatim to `squash_req`", including `bc_is_call`
and `bc_inst_size`. `BcMispredictInst` carries `{seqnum, tid,
pc, branch_type, is_uncond, size}` — **no `is_call`, no
`target`**. The commit leg hardcodes
`bpu_squash_is_call=False` (`bac_v2_cl.py:952`) while the
decode leg forwards the real value (`:1036`); the commit leg
uses `commit_info.pc` as the target (`:940`). For
commit-origin correctives, call-ness reaches the BPU only via
`branch_type` (if the producer populates
`CallDirect`/`CallIndirect` there). For size, Commit's
`bc_misp_inst_size` is a raw byte count (2 or 4) while the
BPU's `squash_inst_size` is the 0/1 enum; the conversion
lives in one helper (`_size_bytes_to_enum`,
`bac_v2_cl.py:102-110`, 4 → 1, anything else → 0), whose
comment records that passing 4 through unconverted
previously masked a 4-byte branch to 0 and put it in the
wrong window slot.

**Fix.** Drop `bc_is_call` from the §1.5 table and
`BPUSquashReq`, or extend the carrier; state how call-ness
is recovered (via `branch_type`); and state the units at
each port — bytes on the commit bundle, enum on the squash
request — instead of "verbatim". Dormant today because the
BTB install is armed by the resolve event, which carries its
own `is_call`, but a future consumer of the squash payload
would train a mispredicted call as a non-call.

### V-12 — MEDIUM: Assertion A, strong form, is stated as enforced and is not

**Sources:** R-D (S-4) only. R-B (§3 item 10) describes the
weak/strong split as "coherent"; that description is
incomplete, not wrong about the weak form.

**Verdict: Confirmed, refined.**

**Evidence.** BAC §0.1 says, in the same passage: "Assertion
A must be ENFORCED, not assumed"; the normative predicate is
`not is_reachable(tid, ev.bb_idx)` — "the commit names a row
no longer reachable from the hist head"; "the predicate
tests the **weak** form (the named row is still live).
Requirement 4 is the **strong** form — *a commit carries its
row's own `bb_idx`* — so a weak-form pass alone does not
satisfy requirement 4; **both must hold**." The CL enforces
only part of this. The BPU asserts the event carries *a*
non-`None` `bb_idx` (`bpred_unit_v2_cl.py:4420-4428`,
producer validity, also enforced at `commit_cl.py` by
refusing to emit an unstamped committing head) and counts a
violation when the named row is *not reachable*
(`:4472-4478`). Nothing anywhere checks that the named row
is the *committing instruction's own* row: `_do_update`
looks the row up and checks it is valid, not that it belongs
to the committer. A live-but-wrong row — a producer
mis-stamp that names a different live row — passes every
check in BAC and BPU and then drives the catch-up release
against the wrong target.

**Refinement vs. R-D.** R-D's wording ("stated as ENFORCED,
but BAC/BPU only check the weak form") is accurate, but the
full picture is finer: validity (non-`None`) *is* enforced at
producer and consumer; identity (own row) is enforced
nowhere and rests entirely on the commit producer stamping
correctly, which BAC/BPU never verify. That is a spec
overclaim ("ENFORCED") plus a latent correctness hole if
the producer ever mis-stamps, not a demonstrated bug in the
shipped producer.

**Fix.** Either downgrade §0.1's "ENFORCED" to "producer
obligation, verified by [the named producer check]", with
the weak-form check stated as what it is (a liveness check,
not an identity check); or add a real identity check (e.g.
the commit event carrying the stamped row's epoch/owner, or
a debug-only cross-check against the ROB entry's stamp).
Do not leave "both must hold" next to a predicate that can
only test one of them.

### V-13 — HIGH (spec): BAC §4.6 cannot be implemented from BAC alone, and its phase order is reversed

**Sources:** R-D (L-1), R-A (M9, phase order), R-C (A-4,
transport ports). R-B describes the transport as faithful
in code, which is true of the code and does not cure the
spec gap.

**Verdict: Confirmed.**

**Evidence.** BAC §4.6 is a nine-row delta table. The CL
implements, in addition to that table, all of the following,
none of which is specified in BAC §1, §2, or §3:
`lookaheadPC` (register, reset, parity assert against
`bacPC`); `windows_in_flight` and its bound
`predict_latency × maxFTPerCycle`; `consumed_record` and the
object-identity law for the BPU skid (a level, not a pulse;
identity of the message, never a payload field or seqnum);
the finalize-consume leg's order, `Running` gate, verbatim
insert, terminal-rule advance, post-insert latch, and
`rec.start_pc == bacPC` continuity assert; the retry-consume
leg's order (after finalize-consume, before generation), its
*not* being gated on `Running`, its `window_base ≤ bacPC <
window_base + FT_SIZE` validation, and its consumed/
superseded census; the `void_transport` kill set (BPU
`void_inflight` call, skid record marked consumed, windows
zeroed, PCs reset together); `notify_ftq_full` driven every
cycle at the top of the tick, in both directions; `ready` as
`predict_ft.rdy()`, an any-tid reduction, with the hold
sitting before the window read (because a held cycle that
still reads the BTB has already taken its MRU promotion).
The message shapes live in BPU §1.8, the finalize law in
BPU §3.9, and the census laws in code comments — not in
BAC. On top of that, §4.6's phase table says "P1 issues
`predict_req` and consumes a provisional response for an
older window; **P2 latches `bacPC`/FTQ insert from a
finalized record**", while the model runs the finalized
consume **before** generation (`bac_v2_cl.py:1486-1556`,
"P1.5 … strictly BEFORE generation") and its comment claims
§4.6 "names this leg P2 and moves generation behind it" —
which is not what §4.6 says.

**Why the phase reversal is not itself a bug.** The two
orders are functionally equivalent as written: under L2,
generation touches only `lookaheadPC` and the in-flight
count, while the consume moves only committed state and its
assert reads `bacPC`. An implementer must not have to prove
that, though, and the model's comment misreading the spec
proves the spec is not clear enough to copy.

**Fix (one of two, not neither).** Expand BAC §4.6 into a
full multi-cycle section — state, ports, tick order,
consume/retry/void legs, bounds, census — with BPU §1.8/§3.9
as the companion for the BPU-internal finalize law, not as
a substitute for the BAC side; **or** narrow the claim and
state explicitly that BAC §4.6 is a summary and that the
normative multi-cycle specification for BAC is BPU §1.8 +
§3.9 + the CL's transport comments, and that the BAC spec
alone is not an RTL handoff for `L2Enable`. What must not
remain is the current combination: a self-containment claim
plus a delta table. Fix the phase table and the P1.5
comment in the same edit, and state the invariant that
makes the order irrelevant (committed state moves only in
the consume; the consume's gate is the pre-update status).

### V-14 — MEDIUM (spec wording, not a bug): the resolve-before-truncation law looks violated by the retry leg

**Sources:** R-B (F-09) only.

**Verdict: Partial — the wording gap is confirmed; the
functional hole is refuted.**

**Evidence.** §3.2 (ADR-0048 note) is normative that the
resolve is validated and delivered "**FIRST, above every
leg that can truncate a row**". In `up_tick`, the P0a retry
leg (`bac_v2_cl.py:1460-1462`) issues a pending `squash_req`
*before* `_check_signals_and_update` delivers the resolve
(`:810-833`). Read as a BAC-tick order, R-B's claimed window
— a retry landing the same cycle as a resolve naming a row
the retry frees, hitting `_anchor_or_fail` — is real. But
the resolve and the squash are not applied in BAC's tick:
both are buffered calls drained in the BPU's `up_process`,
which drains resolve **before** squash in the same pass
(`bpred_unit_v2_cl.py:5395-5422`, "resolve (§3.8) — BEFORE
the corrective", ADR-0048 R5). The BPU-side order is the
order that decides truncation, and it is correct. The
spec's "FIRST" is therefore true at the drain, false at
the BAC tick, and the spec never says which level it means.

**Fix.** Carve the retry out in text ("above every *chain*
leg; the BPU drains resolve before squash in the same pass,
so the retry's truncation cannot precede the resolve's
train") and pin it with a block test for same-cycle retry +
resolve. Do not move the resolve delivery ahead of P0a in
the CL — that would change a working order to satisfy a
misreading.

**Coupled, still-open part of F-09 (confirmed, Low-Medium).**
The whole chain — resolve delivery included — runs only
when a tick beat is buffered (`bac_v2_cl.py:1465`), while
generation runs regardless (see V-19). "Training is never
deferred or dropped" (§3.2 note 1) is therefore guaranteed
only if `tick_req_ifc` is driven every cycle — a producer
law nowhere stated in BAC §1.5 or §3.1. State it: every
cycle carries a beat, or state what a skipped beat re-drives
(see V-19).

### V-15 — MEDIUM: the spec's timing/HW budget does not close (≤8 vs 16, serial vs parallel)

**Sources:** R-A (M4), R-B (F-11), R-C (B-1), R-D (§6.2).
Unanimous.

**Verdict: Confirmed.**

**Evidence.** BAC §4.1: "window SRAM read, **≤8** batch
counter reads, terminal select and target mux all fit in
P1". But BAC §9 sets `cfg_ft_max_branches = 16 =
FT_SIZE/minInstSize`; BPU §1.1's `count` is "≤16 always"
with a 16-bit `taken_mask`; `CPredNumBanks = 16`
(`params.py:233`); and BPU §1.6.2 (ADR-0050 R10) says the
counter read is "the WINDOW, not the member list … the
hardware reads **every 2-byte granule** in the window's key
range" — i.e. **16** counter reads per FT, not ≤8. The "≤8"
looks like a leftover from an earlier geometry (or from
the pre-R10 member-counted access, which BPU §1.6.2 itself
calls the superseded form). BAC §4.1 also describes a
**serial** chain (window read → filter → predict), which
is what the CL's call order looks like, while BPU §1.6.2
R10 says the BTB and cPred reads are **parallel** ("the BTB
and cPred are read in parallel, so which slots hold branches
is not known when the counter read is issued"). The
hardware critical path is `max(BTB read, cPred read)` →
member select → terminal/target mux, which is better than
the spec says; an implementer following §4.1 literally
would serialize the two reads and lose the design. The
model's "exactly ONE window read per FT" also conceals up
to 16 **target** reads behind it
(`btb_bank_v2_cl.py:474-487`, "one SRAM read per record"),
plus a 16-way compaction of raw records into
`records[0..count-1]` — a crossbar the spec never names.
Whatever the intended RTL is (target stored with the
record, or a wide target bank; raw window + mask into
`predict_ft`, or a compaction stage), the BAC spec's timing
claim must be consistent with it.

**Fix.** Re-derive the P1 budget against 16 members (or
state the real cap that makes ≤8 true), give one stage
table (read stage: BTB window + cPred window + RAS/iPred;
select stage: member select, terminal, target mux; write
stage: FTQ insert, `bacPC`, status), and distinguish the
CL's serial call order from the RTL's parallel reads.
Until that table exists, §4.1's "fits in P1" is an assertion,
not a budget — and the multi-cycle configuration (ADR-0049,
§4.6) exists precisely because this chain is long.

### V-16 — MEDIUM: FTQ fullness/ready are registered views, not the "combinational, post-insert" semantics the spec states

**Sources:** R-A (M8), R-D (L-2, reframed here). R-C and
R-B do not raise it as a separate finding.

**Verdict: Confirmed, reframed; this is V-01's root cause,
not a second defect.**

**Evidence.** BAC §1.3 calls the FTQ→BAC status
"**combinational**"; §3.3 says "the insert MUST precede
the fullness check: **the fullness observed is
post-insert**". The model reads `_state_ftq_count` /
`_state_ftq_status` (`ftq_cl.py:374-391`) — committed
registers, one edge behind a pending insert or pop.
Consequences: the post-insert latch fires only when the
queue was *already* full before the insert; after a fetch
pop frees a slot, BAC still observes "full" for one more
cycle (a one-cycle bubble on every FTQFull release). In
the one-cycle path that bubble is the whole impact, because
the next cycle's entry test catches the updated count. In
the multi-cycle path the same staleness is V-01: the
consume leg's post-insert latch cannot protect an insert
that already filled the queue.

**Fix.** State the intended observation point (committed
vs. pending-inclusive) and, for hardware, provide a
pending-inclusive occupancy/ready so the insert-then-check
and the pop relief are same-cycle. Fix V-01 and V-16
together; do not count them as two fixes.

### V-17 — MEDIUM: two associative queries are mandated without a hardware form or cost statement

**Sources:** R-C (B-2), R-D (§6.1), R-A (M5, for the
reachability query). R-B notes the FTQ covering lookup as
"acceptable, bounded" without costing it.

**Verdict: Confirmed.**

1. `ftq_bb_idx_covering(tid, pc)` — "the FTQ entry covering
   pc" is an **8-entry range compare** (`start_pc ≤ pc <
   end_pc`, `ftq_cl.py:601-639`): a small CAM, used only on
   the decode type-0 fallback rung. The CL walks it serially;
   fine in hardware, but the spec never names the port
   (V-06), let alone its cost. Under V-07's option (a) this
   unit disappears; under option (b) it must be declared
   and sized.
2. `hist_is_reachable(tid, row)` — runs on **every resolve
   and every squash anchor** (`bac_v2_cl.py:444`, via
   `_anchor_or_fail`). The CL walks a list. The spec's
   age-order claim (§0.1) makes the hardware form an O(1)
   head/tail range check *if* the hist pool is an ordered
   ring — which should be said. If an implementer instead
   tags a 192-row arena to answer "reachable", that is a
   large CAM for a validation path. As an assertion it
   costs nothing in RTL (SVA-only); the model uses it as an
   assertion everywhere **except** the V-07 fallback
   selector, where it becomes functional. Freeze it as
   assertion-only (V-07 option (a)) or declare the unit.

**Fix.** One line each in the spec: the query, its
hardware form (range check vs. walk vs. CAM), and its
evaluated frequency. Also fix the start-filter wording:
with absolute slot keys the filter is `offset ≥ start_off`,
a 4-bit compare against a decoded mask, not an
address-comparator reading — say "mask by
`(start_pc − window_base)/2`".

### V-18 — MEDIUM (documentation): TAGE configuration is overclaimed in the BPU spec and under-specified in BAC §9

**Sources:** R-D (L-3), R-C (C-5, "absence as expected").
R-A and R-B do not raise the overclaim.

**Verdict: Confirmed, refined — R-D's framing is corrected
here.**

**Evidence.** (a) BPU §1.6.2a §8 says, in the present tense,
"`TageV2CL` (`o3/tage_v2_cl.py`) implements the L2 direction
engine's `window_at`, `train_req` and `counter_at` ports".
No such file exists in this tree, and the BPU construct
rejects TAGE (`CPRED_L2_TYPES_NOT_IMPLEMENTED = ("TAGE",)`,
supported L2 types are gshare/bimodal only). The same
section's scope paragraph says the current model "rejects
`TAGE` until the phase-2B implementation lands" — §8
contradicts its own section. (b) BAC §9 lists
`predict_latency = 2` as the multi-cycle value. R-D called
this "wrong for TAGE". That framing is overstated: 2 is the
default for the **shipped** L2 (gshare/bimodal), and BPU
§7.1 states TAGE requires 4 as an exception, not as the
default. The defect is narrower and still real: a BAC
configurator following BAC §9 alone has no TAGE row to
follow, and will construct a BAC that the BPU rejects.
(c) `params.py:191` still comments "`BPULatency = 1 #
Default single-cycle; set to 2 for TAGE`", which disagrees
with the required latency of 4.

**Fix.** Correct BPU §1.6.2a §8 to "will implement / phase
2B target"; add a BAC §9 TAGE row (`L2Enable = true`,
`predict_latency = 4`, in-flight bound = 4) or state that
TAGE is not a BAC configuration until phase 2B, and that
`L2Enable` today means gshare/bimodal L2 only (the BPU
construct already enforces this — the BAC spec should
document the expectation); fix the `params.py` comment.
None of this criticises deferring TAGE, which all four
reviews agree is the correct decision and is correctly
rejected rather than silently falling back to a bigger
gshare table.

### V-19 — MEDIUM (spec): the tick-beat model is unstated, and status legs and generation are gated differently

**Sources:** R-D (C-9), R-B (F-09 part 2). R-A and R-C do
not raise it.

**Verdict: Confirmed as an unstated assumption; not a live
bug.**

**Evidence.** `up_tick` runs `_check_signals_and_update` —
and therefore P6 (FTQ not ready → Idle), P7 (FTQFull
re-arm), P9 (FTQ full → FTQFull), and P10 (Idle + ready →
Running) — **only if** `_pending_tick_req[tid]` is not
`None` (`bac_v2_cl.py:1465`). Generation, by contrast,
runs whenever `_next_bacStatus` is `Running`, whether or
not a beat arrived (`:1553-1556`). BAC §3.1 presents
`tick()` as an unconditional per-cycle operation. In the
composed frontend this is mitigated: `frontend_cl.py`
forwards the backward bus every cycle it can, and
`tick_req_rdy` is False only while a previous beat is
still pending (`bac_v2_cl.py:373-375`), which `up_tick`
consumes each cycle — so the frontend's "best-effort: skip
if BAC isn't ready (it catches up next cycle)" comment
(`frontend_cl.py:268`) is defensive, not a normal path,
and a skipped beat's signals are held in the pending
buffer rather than lost. But BAC §3.1 does not state any
of that: is a beat guaranteed every cycle, is it a level
or a pulse, and what is re-driven on the next cycle if one
is skipped?

**Fix.** State the beat model explicitly in §3.1: a
tick-req beat is expected every cycle; a beat already
pending blocks the next (the `rdy` rule); signals on a
pending beat are processed on the next tick, while
generation and the transport legs (P8, P0a, P1.5, P1.6)
run on status, not on the beat. Until that is stated, the
conditional execution of the status FSM is an unreviewed
assumption.

### V-20 — MEDIUM: the last-2-byte guard test has two blind spots, and two spec texts already exploit them

**Sources:** R-C (A-6), R-B (F-04). R-A and R-D do not
raise it.

**Verdict: Confirmed — two distinct instances of one root
cause.**

**Evidence.** BAC §0.2 claims
"`test_spec_last2byte_keying.py` scans this file plus its
two dependents so a start-slot formulation cannot re-enter
silently." The guard's `FORBIDDEN` list matches the literal
phrase `"(PC - WINDOW_BASE) >> 1"` after `_norm()`, which
collapses whitespace *runs* to single spaces but does not
remove spaces. Two start-slot formulations already in the
specs pass it:

- **BAC §4.2 (attach row):** `slot = (pc−window_base)>>1`
  — the instruction's **start**. The delta spec's same row
  (§3 / N+2) says `slot = (pc+inst_size−2−window_base)>>1
  (key slot, §2.1)`, and §0.2(1)/(4) key `ftq_slots_valid`
  on the last-2-byte slot. For every 32-bit instruction the
  two differ by one granule. The unspaced form normalizes
  to `(PC-WINDOW_BASE)>>1`, which does not contain the
  spaced forbidden phrase. The row is also stale in its
  field set (`{pred, size, bb_idx}` predates D16's
  `{bb_idx, is_member}` + mark ①). R-C verified this
  programmatically.
- **BPU §3.4 step 2 (k_cnt derivation):** `ft_off = (Z.pc −
  R.ft_wbase) >> 1`, guard `align_down(Z.pc) ≠ R.ft_wbase
  ⇒ 0` — the superseded **start** form, which BAC §0 says
  "is one slot low for every 32-bit branch" and "holds only
  by accident". The code is correct:
  `bpred_unit_v2_cl.py:1749-1770` (`_member_ft_off`,
  key-based, I-D guard on the key), and the BPU §0 restatement
  is key-based — so §3.4-2 contradicts both its own spec's
  §0 and the implementation. The guard misses it because
  the variable names differ (`Z.PC`/`R.FT_WBASE` vs
  `PC`/`WINDOW_BASE`), so the normalized line never
  contains the literal forbidden phrase. The re-entry the
  guard exists to prevent has already happened in the one
  section BAC §0 cites by number.

**Fix.** Rewrite BAC §4.2's row in key form and BPU
§3.4-2 in key form; generalise the guard's `FORBIDDEN`
patterns to a shape (variable-agnostic, whitespace-free —
strip all whitespace in `_norm`, and match
`pc − wbase >> 1` regardless of the names on either side)
and confirm the guard fails on the old text. This is the
governance clause ADR-0051 exists for ("any change to the
identifier, to the slot a record occupies, or to the
Fetch/Decode carry that follows from them requires the
user's audit") — the audit tool must actually catch the
change.

### V-21 — LOW-MEDIUM: stale, dead, and dangling spec entries (grouped; fix in one pass)

**Sources:** all four, in pieces. Each item below was
checked against the spec text or code cited; none is
carried on a reviewer's say-so alone.

- **§2.1 `stalls_drain[tid]`** is still listed as
  per-thread state, although §1.5 records the drain leg's
  deletion and nothing implements it. (R-A L2, R-B F-13,
  R-C A-7, R-D S-2.)
- **§1.1 note "`bpu_history_valid` implicit 1 at insert
  (as v1)"** contradicts §7 A-5, which says the bit, its
  clear, and the pop refusal are **deleted** (ADR-0052 D13).
  Delete the note. (R-A L1, R-B F-05.)
- **§2.1 `_num_taken`** is described as a budget, but the
  model keeps only a dead local (`bac_v2_cl.py:1392`,
  assigned 0, never read) and nothing enforces
  `maxTakenPredPerCycle` — safe only because 1 FT/cycle
  implies ≤1 taken terminal, i.e. structurally. Say so, or
  delete the row. The same applies to the unenforced
  `maxFTPerCycle` and the global FTQ `_pending_bac_insert`
  slot at `MaxThreads > 1` (R-A L7): §9 should either state
  the `MaxThreads = 1` restriction or define the global
  budget.
- **§1.2 `ftq_squash(tid)`** is described as "flush ≥
  `squash_pc`'s FT", but the interface takes **no pc** and
  the FTQ implements a full per-tid clear
  (`ftq_cl.py:509-519` → `sm_clear(tid)`,
  `:899-916`). The partial-flush phrasing is the only
  statement of a range flush and would mislead an RTL
  implementer into building one. (R-C A-3, R-A §1.2
  table.) Note BAC calls `ftq_squash`/`ftq_reset_state`
  without consulting `rdy()`; benign today (the pending
  bit is idempotent) but the same protocol pattern R9
  polices elsewhere.
- **§3.5 reset** references deleted v1 state (see V-09)
  and is silent on `pending_squash`.
- **§1.6/§3.6 "train_*" payload:** the commit event is
  said to carry per-member train fields; the interface
  carries only `{valid, tid, bb_idx}`
  (`bpu_update_ifc.py:26-63`) and training is resolve-only
  (ADR-0048). Remove the bracket. (R-A L10.)
- **§1.7 `bpu_drain_complete(tid)`** is described as
  per-tid; the CL calls `s.bpu_drain_complete(None)`
  inside an all-thread `drain_complete()`
  (`bac_v2_cl.py:1368-1376`). Harmless at `MaxThreads = 1`,
  wrong signature in the table. (R-B F-17.)
- **Parameters mentioned but never tabulated:** BAC §0.1
  uses `max_releases_per_cycle` (defined only in BPU
  §3.3, default 1 via `cfg_max_releases_per_cycle` in the
  storage manager), §0.1 mentions `BBRowDepth` without a
  value, and FTQ size 8 is given with no sizing argument.
  BAC §9 claims parameter completeness for the block; it
  is not. (R-D S-6, R-B F-13/F-14.) Related: BPU §3.3's
  last line still says "Walk latency: release is O(1) at
  the event; **≤1 release/cycle**" alongside the
  parameterised bounded walk — consistent at the default
  value of 1, but the hardcoded 1 contradicts the
  parameterised wording; write "≤
  `max_releases_per_cycle` (default 1)".
- **Dangling and wrong cross-references:** §8 cites a
  non-existent BAC §3.8 for the resolve (it is BPU §3.8);
  §5.4 cites §1.7 for the BPU's resolve; §1.1 cites "§6
  A-2" for the over-cap truncation (A-2 is in §7); §2.1's
  shadow discussion cites §2.2 for a rule that lives
  elsewhere; §6 defers the whole FSM transition table to
  the **replaced** v1 spec; marks ①/② are used in §1.1
  and §5.4 but defined only in the delta spec and BPU
  §2.4/§3.3, with no definition or pointer in BAC.
  (R-D S-3, R-A L4, R-B F-13, R-C A-9.)
- **Malformed normative tables:** §1.6's `squash_req` row
  spills across four malformed table rows (lines 401-405
  read as signal rows but are one note); §9's `FT_SIZE`
  row has a stray `| minInstSize |` cell. The anchor law —
  the spec's most re-litigated rule — is unreadable in
  its own port table. (R-B F-16, R-C A-9, R-A L5.)
- **§4.4's "commit 2 / decode 1" latency table** never
  says where the extra cycle lives. Both signals ride the
  same registered `tick_req` bundle and BAC handles them
  in the same leg with the same latency
  (`bac_v2_cl.py:886/995`); the difference can only come
  from the producers' assertion timing. One clause
  ("commit's signal is asserted one cycle after the
  event; BAC sees both at N") fixes it. (R-C A-8, R-A L9.)
- **§0.2(6)–(7) carry history and measurements as
  normative text** (the #55 clause in V-05, the "cost is
  unmeasured, not saved" paragraph, the straddle
  measurements). History is useful provenance; it should
  not be the only statement of a rule, and a reader should
  not have to excavate the rule from the history. (R-D
  S-5, R-A §5 verdict.)
- **Size-domain boundary** (see V-11): one line in §1.5
  stating bytes on the commit bundle, enum on the squash
  request.
- **Record-ordering law** (R-B F-12 only, confirmed):
  `terminal_idx` = "first taken record index" over
  `records[]` "in FT-relative order" is sound only if the
  window read hands records back in ascending slot order.
  The CL provides it (`btb_bank_v2_cl.py:777-787`,
  `_read_offsets_of_num` iterates offsets ascending), but
  BAC §3.3 / BPU §1.2 ("raw, unfiltered") state no
  ordering law at all. One sentence in §1.2 ("records are
  returned in ascending `offset`") turns an implementation
  habit into a contract that BAC's filter+slice and the
  BPU's terminal selection both consume.
- **Doc-comment rot (no behavioural impact, but the
  dangerous direction):** `_decode_type0_anchor`'s docstring
  lists rung "2." twice (`bac_v2_cl.py:500-503`); the P1
  comment (`:905-906`) and P3a comment (`:1002`) name
  the removed "FTQ-oldest" fallback; `ftq_cl.py:543-575`
  and `:601-623` still claim the retired anchor role and
  a fallback to it; `BACTickResp` is imported and
  `_next_status_change`/`_next_activity` maintained, but
  no response object is ever assembled or returned.
  (R-B F-15, R-C §D, R-D C-3.) Fix the comments with the
  spec pass, because the next reader will trust them over
  the spec — that is how V-02 happened.

### V-22 — LOW: test-coverage gaps (what the 99-pass suite does not prove)

**Sources:** R-D (F-3), R-A (H1 test gap). The 99-pass
figure itself is unverified here (see the limitation at
the top); the gaps below are structural, not a claim about
a failing test.

No test in the BACV2 list, as named by the source reviews,
covers: update backpressure (V-10); clear/set/deactivate
with a pending squash (V-09); a cross-cycle pending squash
plus a younger decode squash with a different target (the
V-08 precedence case); lowered-cap truncation (A-2 is
asserted away at the default cap, so the truncation path
itself is untested by construction); the FTQ-covering
fallback and its failure (V-07); ready-hold / any-tid
`rdy()` at `MaxThreads > 1` (V-10, V-19); a BAC-level TAGE
rejection (V-18); and, most importantly, finalize-consume
against the **real** FTQ at full (V-01). The v1
`BAC_Test_Plan.md`, if it still exists in the tree, should
be marked superseded so it is not mistaken for coverage of
v2.

### V-23 — MEDIUM: §3.4 and §6 defer normatively to the replaced v1 spec (self-containment, second instance)

**Sources:** R-E (§1.1) only. V-21 already recorded the §6
instance; R-E adds §3.4 and the argument is stronger than the
§6 instance alone.

**Verdict: Confirmed.**

**Evidence.** BAC §3.4 is three lines: "As v1 §3.5 minus
type=2: one `squash_req` carries anchor + corrective payload;
`squash_to` on predictor SRAMs is BPU-internal … Latencies
unchanged (v1 §4.4 table)." The squash-handling function
itself is never restated in BAC; it is defined by
subtraction from a document the header says this spec
**replaces** ("no v1 back-compat required"). BAC §6 is the
same shape: "Identical to v1 §6.1 four-state FSM
(Idle/Running/Squashing/FTQFull), transition table T1–T9
minus **T2b (placeholder)**; priority encoder rule (v1
§6.3) unchanged" — and the T1–T9 table is **not in this
document**. An implementer cannot build the FSM or the
squash function from this spec alone. V-21's "defers the
whole FSM transition table to the replaced v1 spec" is
therefore not a lone hygiene item: together, §3.4 and §6
mean two of the block's core behaviours are specified by
reference to a superseded document, which is exactly what
the page-1 self-containment claim forbids.

**Fix.** Either restate the FSM table (T1–T9 minus T2b)
and the squash function inline (true self-containment),
or drop the self-contained claim and mark v1 as a
normative dependency for those two sections. Do not leave
the claim and the deferral standing together.

### V-24 — MEDIUM: §3.3 presents a live truncation branch that §7 A-2 declares dead, and lowering the cap crashes instead of truncating

**Sources:** R-E (§3.2) only, in this sharp form. R-D
(S-7) and V-22 noted A-2 as "asserted away" and untested;
R-E's contribution is the §3.3-vs-A-2 contradiction and
the false-configurability consequence.

**Verdict: Confirmed.**

**Evidence.** §3.3's pseudocode contains a live over-cap
path: `trunc = len(recs) > cfg_ft_max_branches; recs =
recs[:cfg_ft_max_branches]`, and in the no-terminal arm
`if trunc: end_pc = wbase + 2*recs[-1].offset + 2  # A-2`.
§7 A-2 says the path is "**DEAD at the default**
(`cfg_ft_max_branches = 16 = FT_SIZE/minInstSize` ⇒
`len(recs) ≤ cap` always, so `trunc` never fires).
Retained for other configurations; do not implement or
test the truncation path unless the cap is lowered."
The implementation follows A-2's first half only: it
**asserts** `n <= cfg_ft_max_branches`
(`bac_v2_cl.py:1219`, "§7 A-2's over-cap truncation path
is unreachable and not implemented") and never truncates
(the no-terminal branch always uses `wbase + FT_SIZE`,
`:1281`). So A-2's second half — "retained for other
configurations" — is false as implemented: lowering
`cfg_ft_max_branches` below 16 does not select a
truncation path, it trips the assert and crashes. The
spec advertises configurability the model cannot honour,
and a reader implementing from §3.3 writes dead code
that the model then refuses to run.

**Fix.** Either implement the truncation branch behind
the lowered cap (with its end-pc law and a test at a
lowered cap), or state in A-2 and §3.3 that lowering the
cap is unsupported (assert-by-design) and remove the
`trunc` branch from the §3.3 pseudocode. Do not keep a
live-looking branch, a "retained" claim, and an assert
that fires on the retained configuration all at once.

### V-25 — MEDIUM (latent): `ftq_insert` is issued without checking `rdy()` at both call sites

**Sources:** R-E (§3.3) only, in this form. V-01 covered
the full-FTQ consequence at the consume site; R-E's
contribution is the unchecked-call pattern itself, at
both sites, including the overwrite angle.

**Verdict: Confirmed, latent only in the composed model;
linked to V-01, not a duplicate of it.**

**Evidence.** `bac_to_ftq_rdy()` returns False when the
storage manager is full **or** a `_pending_bac_insert` /
`_pending_insert` is already buffered
(`ftq_cl.py:338-343`), and the insert method overwrites
`_pending_bac_insert` unconditionally (`:334`). BAC calls
`s.ftq_insert(...)` at `bac_v2_cl.py:779` (consume) and
`:1302` (generation) **without** consulting `.rdy()`.
In the composed model this is protected by invariants,
not by a check: under L2, generation returns early
without inserting (`:1236-1263`, lookahead only), so a
tick has at most one insert; under one-cycle, the entry
test gates generation on `not ftq_is_full` and there is
one insert per tick; and the FTQ drains its pending
insert in `up_ftq_sm` each cycle, before the next BAC
tick can overwrite it. The second producer behind
`_pending_insert` (`ftq_cl.py:442-459`, the FTQ's `insert`
port) has no composed-model caller in BAC's path, so the
overwrite case is test/stub-only today. But nothing —
neither spec nor code — states the invariant that makes
the unchecked insert safe, and the spec even mandates
"an FT produced by an accepted prediction is **always**
inserted" (§3.3), which reads as permission to insert
unconditionally.

**Fix.** Add an explicit `assert s.ftq_insert.rdy()`
before both calls (which would turn V-01's silent drop
into a loud failure even before the proper gate is
added), or state the invariant in §3.3 — one insert per
tick, FTQ drained every cycle, entry-test gate — and
where it is enforced. Prefer both: the assert as a
should-never-fire guard, the invariant as the spec law.
This does not replace V-01's fix (a pre-insert gate or
pending-inclusive fullness); it makes any future
violation of V-01's invariant visible instead of silent.

### V-26 — LOW: three small spec/code alignment items from R-E

**Sources:** R-E (§4.5, §2.5, §4.6) only. Each was
checked against the cited text or code.

**Verdict: All three confirmed; fix in the hygiene pass
(V-21).**

- **`bc_commit_pc` vs. `commit_info.pc`.** BAC §1.5
  lists `bc_commit_pc[tid]` = "Corrected PC", and §3.2's
  P1 pseudocode writes `bacPC ← bc_commit_pc`. There is
  no `bc_commit_pc` field in `bac_ctrl_ifc.py`; the
  implementation reads the redirect target from
  `ci.pc` (the `CommitInfo.pc` field,
  `bac_v2_cl.py:940, 986, 991`). The bus *does* carry a
  differently named `bc_committed_pc` (for
  `clearStates`, unread by any code — see V-06), which
  is not the same field. Align the §1.5 table with the
  actual `CommitInfo` carrier, or define `bc_commit_pc`
  explicitly as an alias for `ci.pc`.
- **`//2` vs. `>>1` in normative text.** BAC §1.1's
  `ftq_term_slot` description prints
  `(ftq_end_pc - ftq_window_base) / 2 - 1`, while the
  code uses `(end_pc - wbase) // MIN_INST_SIZE - 1`
  (`bac_v2_cl.py:1290, 776`) and comments elsewhere
  stress power-of-two masks as "synthesizable, unlike /
  and %". The `/2` form is not mathematically wrong, but
  for a hardware spec the shift form is the correct one
  to print wherever the divisor is a power of two.
  Print `>>1` in §1.1 and §0's `ft_off` (which already
  uses `>>1` — the inconsistency is the point).
- **Unused `_slots_bitmap` parameter.**
  `_slots_bitmap(recs, n, min_inst_size)`
  (`bac_v2_cl.py:113`) never uses `min_inst_size` — the
  mask is `1 << recs[j].offset` — and its only caller
  passes `MIN_INST_SIZE` (`:1313`). Drop the parameter
  or use it; a dead parameter on a bitmap function is
  exactly the kind of thing a later editor will
  "fix" by using it wrongly.

## 4. Claims that did not survive validation

These are included so that a reader of the four source
reviews is not misled by them, and so that the fix list
does not contain work that would make the code worse.

### R-1 — "Retry validation asserts where the spec says 'counted'" (R-D L-4) — REFUTED as stated

BAC §4.6's retry row says a same-tick squash or reset
"supersedes" a retry signal and is "counted, never dropped".
The code **does** count superseded retries
(`retry_superseded`) and consumed retries (`retry_consumes`),
satisfying the census law `retry_total == retry_consumes +
retry_superseded`. The `window_base ≤ bacPC < window_base +
FT_SIZE` check in `_consume_retry`
(`bac_v2_cl.py:692-706`) is a **validation** assert on a
different question — whether the retry named the oldest
in-flight window at all — not a third census category.
The spec's "counted" is about pulses, not about validation
failures, so there is no spec/code disagreement about what
a bad retry *is*. The only fix needed is one sentence in
§4.6: a non-oldest retry is a should-never-fire failure
(the assert), distinct from a superseded retry (the
census). Do not add a third census category and do not
remove the assert.

### R-2 — "Resolve vs. retry is a live ordering hole" (R-B F-09 part 1) — REFUTED as a bug, kept as a wording gap

See V-14. The BPU drains resolve before squash in the
same pass, so the retry cannot truncate the resolve's row
before the resolve trains. The spec wording is imprecise
about which level "FIRST" applies to; the code order is
correct.

### R-3 — "BAC §9's `predict_latency = 2` is wrong for TAGE" (R-D L-3 part 1) — CORRECTED

See V-18. Two is the shipped-L2 default; four is the TAGE
exception. The defect is a missing TAGE row, not a wrong
default.

### R-4 — "A dropped younger squash is rescued by re-detection" (R-B F-10 argument) — INSUFFICIENT

See V-08. Re-detection rescues some dropped events, not
the commit-over-decode case, where the younger path is
dead and will not be re-fetched.

### R-5 — "The multi-cycle transport conforms" (R-B §3 item 7, R-C §D, R-D §5) — OVERTURNED

See V-01. The transport's order, census, and identity laws
do conform; its FTQ-full gate does not. The earlier
verdicts checked the consume order and the census, not the
pre-insert gate, and their test evidence used a stubbed
fullness signal. The transport verdict must be split:
order/census/identity — conforming; FTQ-full — not.

### R-6 — "FTQ fullness has three conflicting gates" (R-D L-2 as originally worded) — REFRAMED

See V-16. There is one fullness source (`_state_ftq_count`)
used in three places (notify level, consume post-insert
latch, generation `rdy` gate), not three conflicting
authorities. The defect is the *missing* gate — the
consume leg's pre-insert check — not a conflict between
the gates that exist. The "one cycle conservative" notify
behaviour (driving the level at the top of the tick) is a
stated, intentional conservatism in the code comment, not
an unquantified accident; the spec should state it and
its stall latency, but it is not a second defect.

### R-7 — "The spec is largely self-contained" (R-B verdict table) — NOT ADOPTED

See V-06 and V-13. A spec that omits its own ports, its
transport state, and its tick order for the multi-cycle
configuration, and that defers its FSM table to a replaced
document, is not self-contained in the sense its own page-1
claim uses the word — even though its conceptual chapters
are rigorous and its BPU-internal deferrals are legitimate.

### R-8 — "The merge superset holds by age: Commit is older than Decode" (R-E §3.4) — PARTIAL, and it refines V-08 rather than refuting it

R-E supplies the argument V-08 said was missing, but
only for the cases it covers. After #116 deleted the
Fetch resteer, two sources remain — Commit (P1) and
Decode (P3a) — and for the **same-cycle** case the age
argument is correct: a commit-stage instruction is older
than a decode-stage instruction in the same cycle, so
Commit's flush point is an older row whose
strictly-younger set is a superset of Decode's, and the
priority chain (P1 before P3a, P1 returning immediately
after handling Commit, `bac_v2_cl.py:885-991`) makes
Commit win and the Decode signal in that tick's bundle
moot (its path is dead under the commit redirect, so
losing it is correct, not a bug). The same argument
covers the **Commit-pending, Decode-arriving** case:
the retained Commit anchor is the older one.

It does **not** cover V-08's case: **Decode-pending,
Commit-arriving**. There the retained event is Decode
(the younger program-order source) and the dropped event
is Commit (the older source), so the retained anchor
frees a subset, not a superset, and R-E's age argument
runs in the wrong direction. R-E's statement that "the
superset property does hold for them on an age argument"
is therefore overstated as a universal claim. The
validated position is: add R-E's age proof to §3.2 for
the cases it covers (same-cycle and Commit-first), and
keep V-08's program-order precedence fix
(Commit supersedes a pending Decode) for the case it
does not. R-E is also right that the code comment
calling the rationale "stale"
(`bac_v2_cl.py:546-552`) refers to the old
`cur_bb_idx`-anchored rationale, not to the age
argument — so the fix is to state the age argument in
the spec and update the comment to name it, not to
treat the comment as evidence that no argument exists.

### R-9 — "'Registered inputs' vs. 'combinational, delay=0' means §4.4's latency is off by one" (R-E §1.7) — TERMINOLOGY CONFIRMED, LATENCY INFERENCE REFUTED

BAC §1.5's header calls the backward-control bundle
"registered inputs", while `bac_ctrl_ifc.py:31` says
"All signals are combinational (delay=0 in decoupled
mode per Section 9.2)". That clash is real and should
be aligned: the honest description is that the bundle
is combinational **within** a tick (the callee buffers
it into `_pending_tick_req`) and its effects are
registered at the tick boundary (`@update_ff`), so
neither bare word alone is accurate. R-E's inference
from the clash — that with a combinational bus the flush
lands one cycle earlier than §4.4's "commit 2 cycles"
table states — does **not** follow: §4.4's count is
consistent with BAC's own register stage (tick issues
the squash, the BPU drains it in the same pass, the
FTQ/status effects commit at the edge, P8 restores
`Running` on the following tick, first post-redirect FT
after that), regardless of whether the bus itself adds a
register. The latency table's remaining defect is the
one already in V-21: it never says the extra cycle
comes from the producers' assertion timing / BAC's
register stage. Fix the terminology and add that one
clause; do not shift §4.4 by a cycle.

### R-10 — "The multi-cycle transport is internally consistent" (R-E §3.6) — OVERTURNED, same as R-5

R-E's transport check (consume/retry/void legs, the
lookahead/committed-PC split, the oldest-window assert,
the in-flight bound, and the finalize-consume test
coverage) is accurate as far as it goes, and it is
adopted here for order, census, and identity. But it
does not check the FTQ-full gate at the consume site,
and its test evidence (`test_bac_v2_finalize_consume.py`)
is the same suite V-01 shows to script fullness rather
than driving the real FTQ. R-E therefore joins R-B,
R-C, and R-D in missing V-01: the transport defect was
missed by four of the five source reviews, and only
R-A caught it. The transport verdict remains split
(see R-5): order/census/identity — conforming;
FTQ-full — not.

## 5. Hardware-friendliness — consolidated assessment

**CAM.** BAC itself is clean: one window SRAM read, 16
parallel offset comparators, OR-tree bitmap, no CAM in
the datapath. The two associative structures in BAC's
blast radius are both small and both off the steady-state
path: the 8-entry FTQ covering-PC range match (decode
type-0 fallback only, V-07/V-17) and the reachability
check (assertion-only under V-07 option (a), a range check
on an ordered ring under any honest implementation). The
start filter is not a CAM: with absolute slot keys it is
`offset ≥ start_off`, a 4-bit compare against a decoded
mask. Do not let an RTL implementer build a CAM for either
query by following the CL's list walks literally — the
spec must state the hardware form (V-17).

**Logic-level balance.** Asserted, not demonstrated, and
currently wrong in the one number that matters (≤8 vs 16,
V-15). The honest statement is: the one-cycle configuration
is a single combinational chain in the CL model (window
read → filter → predict → select → mux → insert), which
is a functional-equivalence statement, not a timing-closure
claim; the RTL stage budget is V-15's table, and the
multi-cycle configuration is the stated escape hatch for
it. The BPU-side additions on the path — the filter mask,
the record compaction crossbar, the bitmap OR tree,
`term_slot` arithmetic, the FTQ insert mux, and up to 16
target reads behind "one window read" — must be named in
that table, or the next reader will repeat the "one window
read" understatement.

**Throughput and cycle latency.** Steady state is 1
FT/cycle and the design is throughput-maximal in its
ordering choices (insert-before-full-check in the
one-cycle path, post-insert latch, commit-redirect holding
`Squashing` so no FT forms through an un-issued redirect).
The stalls are whole-front and unquantified: `hist_full`
reject (≥1 cycle, justified by the anchor-chain hazard and
measured demand-limited in the project status board),
`ready` hold (multi-cycle only, counted in
`ready_hold_cycles`), FTQFull release bubble (1 cycle,
V-16), squash-retry and finalize stalls (multi-cycle,
bounded by the in-flight bound and the finalize-stall
census, but never summed into a front-end availability
figure). The spec should quantify, or at least bound, each
stall's cost and its trigger, instead of stating only the
steady-state rate. `predict_ft.rdy()` is an any-tid
reduction while BAC §9 lists `MaxThreads = 1` only as a
default; at `MaxThreads > 1` one thread's full ring closes
the port for all threads — state the restriction or define
the per-tid port (V-10, V-19).

**What is genuinely hardware-friendly and should be kept:**
the window read replacing v1's ≤16-probe loop (the design's
main CAM-avoidance win); the single bitmap encoding shared
by FTQ and BPU row "bit-for-bit, no conversion at any
boundary"; one-register squash buffer plus explicit
per-cycle budget instead of queues; the release walk
bounded per cycle; age by list position, not slot
magnitude; and the size-free FT-end law, which removes an
entire mis-specification class.

## 6. Spec vs. CL conformance matrix (validated)

| Spec provision | CL | Notes |
|---|---|---|
| §0/§0.2 last-2-byte, bitmap, FT-end laws | conforms | V-20 guard blind spots are spec-text defects, not code defects |
| §0.1 catch-up release, assertion A weak form | conforms | Strong form unproven (V-12) |
| §3.3 one-cycle generation order, insert-before-full-check | conforms | Fullness semantics registered, not post-insert (V-16); harmless here |
| §3.3 end laws, A-2 truncation at default cap | **contradicts §7 A-2** | §3.3 shows a live `trunc` branch; A-2 says dead; lowering the cap trips the assert, not truncation (V-24) |
| §1.1 FTQ insert bundle | conforms | `bpu_history_valid` note stale (V-21) |
| §1.4 resteer deletion, R9 retry + status hold | conforms in issue | Merge precedence gap (V-08); docstring stale |
| §1.5 anchor contract, `_anchor_or_fail` | conforms, except decode covering rung | V-07; anchor carrier misnamed in spec (V-02) |
| §3.2 priority chain, P2 order | **diverges** | Model right, spec text wrong (V-03, V-04) |
| §3.2 squash merge | **partial** | Drop, not merge; superset unproven (V-08) |
| §3.5 `clearStates` | **partial** | Pending not cleared (V-09) |
| §1.5 corrective payload "verbatim" | **diverges** | `is_call` stubbed, size converted (V-11) |
| §1.6 `update_req` rdy contract | **unchecked** | Latent (V-10) |
| §1.7 `updatepc` | **absent** | Phantom port (V-06) |
| §1.6 resolve, transport, flush ports | **absent from spec** | Implemented in CL (V-05, V-06) |
| §2.1 state table | **incomplete** | Transport books, `stalls_drain` stale (V-06, V-21) |
| §4.1 single-cycle timing | **stale** | ≤8 vs 16, serial vs parallel (V-15) |
| §4.4 redirect latency | **partial** | Producer-timing origin unstated (V-21) |
| §4.6 multi-cycle transport, order/census/identity | conforms | Phase table reversed (V-13); FTQ-full gate missing (V-01) |
| §4.6 multi-cycle, FTQ-full | **fails** | V-01, Blocker |
| §6 FSM | **not self-contained** | Defers to replaced v1 spec (V-21, V-23) |
| §3.4 squash handling | **not self-contained** | "As v1 §3.5 minus type=2"; latencies by v1 §4.4 reference only (V-23) |
| §1.6 `ftq_insert` rdy contract | **unchecked** | Latent; assert `rdy()` or state the one-insert-per-tick invariant (V-25) |
| §1.5 backward bus timing | **terminology clash** | "Registered inputs" vs. interface "combinational, delay=0"; §4.4 latency itself stands (R-9) |
| §9 parameters | **incomplete** | TAGE row, `max_releases_per_cycle`, `BBRowDepth` missing (V-18, V-21) |
| ADR-0054 serialize-after flush | implemented, spec-silent | V-05 |
| L2 TAGE implementation | absent, correctly rejected | Overclaimed in BPU §1.6.2a §8 (V-18) |

## 7. Consolidated fix list, in priority order

**Blockers — fix before any RTL handoff or L2 sign-off:**

1. **V-01** — Fix the L2 finalize-consume FTQ-full gate
   (pending-inclusive fullness or pre-insert gate) and add
   a real-FTQ test at full. This is the only code fix that
   is a blocker; it also resolves V-16.
2. **V-02** — Fix the type-1 anchor carrier in BAC §1.5,
   §3.2, BPU §1.4, and `bpu_squash_ifc.py`.
3. **V-03 + V-04** — Fix the §3.2 priority chain (delete
   `&& !P1`, state the executed order once, including P8,
   P0a, P1.5, P1.6) and unify the three tick numberings.

**High — fix in the same spec pass:**

4. **V-05 + V-06** — Add the missing interface statements
   (serialize-after pair, `resolve_req`, transport ports,
   `ftq_bb_idx_covering`, `bc_bb_idx`, transport state
   books) and delete or specify the phantom `updatepc`.
5. **V-07** — Decide the decode type-0 anchor rule
   (assert-only stamp vs. declared covering rung) and make
   the anchor law one rule; align V-17's hardware form
   with the decision.
6. **V-13** — Expand §4.6 into a full multi-cycle section
   or narrow the self-containment claim; fix the phase
   table and the P1.5 comment.
7. **V-20** — Fix BPU §3.4-2 and BAC §4.2 to key form, and
   harden the last-2-byte guard (whitespace-free,
   variable-agnostic patterns); confirm it fails on the
   old text.

**Medium — fix with the spec pass, or state the invariant
and assert it:**

8. **V-08** — State commit-over-decode merge precedence
   and assert the superset property; fix the
   `_buffer_retry` docstring.
9. **V-09** — Clear the pending squash in `clear_states`,
   `set_pc`, and deactivate; add a test.
10. **V-10** — State the `update_req` backpressure rule
    (raise on not-ready, or assert the ≤1/tick drained
    invariant) and the per-tid vs. any-tid port question.
11. **V-11 + V-12** — Fix the "verbatim" payload sentence
    (units, `is_call` disposition) and the Assertion A
    wording (producer obligation vs. enforced identity).
12. **V-15 + V-17** — Re-derive the P1 budget against 16
    members with a stage table; state the hardware form
    and frequency of the two associative queries.
13. **V-14 + V-19** — State the resolve-drain order and
    the tick-beat model in §3.1/§3.2.
14. **V-18** — Correct BPU §1.6.2a §8 to phase-2B future
    tense, add the BAC §9 TAGE row, fix the `params.py`
    comment.
15. **V-23 + V-24** — Restate the FSM table and squash
    function inline or drop the self-containment claim
    for §3.4/§6; resolve the §3.3 truncation branch
    against §7 A-2 (implement behind a lowered cap, or
    declare lowering the cap assert-by-design).
16. **V-25** — Assert `ftq_insert.rdy()` before both
    call sites and state the one-insert-per-tick /
    FTQ-drained-every-cycle invariant in §3.3.
17. **R-8 + R-9** — Add R-E's Commit-older-than-Decode
    age proof to §3.2 for the cases it covers, keeping
    V-08's precedence fix for Decode-pending; align
    the "registered inputs" / "combinational" wording
    in §1.5 and the interface, without shifting §4.4.

**Low — one hygiene pass:**

15. **V-21** — Delete or correct every stale/dead/dangling
    entry listed there (state rows, `ftq_squash` wording,
    train fields, drain-complete arity, parameters,
    cross-references, malformed tables, latency-table
    origin, record-ordering law, doc-comment rot).
18. **V-26** — Fix the three low alignment items
    (`bc_commit_pc` vs. `commit_info.pc`, `>>1` not
    `/2`, unused `_slots_bitmap` parameter) in the
    hygiene pass.
19. **V-22** — Add the missing block tests (especially
    V-01's real-FTQ test and V-08's precedence test) and
    mark the v1 test plan superseded.
20. **R-1 clarification** — One sentence in §4.6
    distinguishing a non-oldest retry (should-never-fire
    assert) from a superseded retry (census). No code
    change.

**What does not require a change:** the one-cycle core
(§2), the last-2-byte arithmetic, the bitmap and FT-end
laws, the squash-cancel and R9 issue laws, the catch-up
release law given the weak form of Assertion A, and the
decision to defer TAGE (correctly rejected, not silently
approximated).

## 8. Method, limitations, and disagreements resolved

- **Method.** Every distinct claim in R-A, R-B, R-C, and
  R-D was extracted (about 70 finding-units before
  deduplication, 22 validated findings after), then
  re-traced to spec text and CL source. Claims that
  appeared in multiple reviews were counted once, with
  all sources attributed. Claims that appeared in only
  one review were not discounted: the single most
  important finding in this document (V-01) was raised by
  only one of the four reviews. After a second pull,
  R-E's claims were validated the same way and
  integrated as V-23–V-26 and R-8–R-10, bringing the
  total to five source reviews and 26 validated
  findings; R-E's transport PASS is the fourth review
  to miss V-01.
- **Limitations.** (1) No block test was run for this
  consolidation (see the limitation at the top: empty
  PyMTL3 submodule, no venv in this checkout). Code-reading
  validation is therefore the basis for every verdict, and
  any verdict that depends on runtime behaviour (V-01's
  symptom, V-08/V-09/V-10's reachability) is explicitly
  marked latent or symptom-unverified rather than
  asserted. (2) BPU-internal laws (finalize, catch-up
  walk, checkpoint truncation) were checked only where
  BAC depends on them; a full BPU review is a separate
  task. (3) Hardware timing is assessed from the spec's
  own numbers and the CL's call structure, not from
  synthesis or a timing model — V-15's stage table is
  still owed by the spec authors, not supplied here.
- **Disagreements resolved, in one place.** R-B's
  "largely self-contained" verdict is not adopted (V-06,
  V-13, R-7). R-B/R-C/R-D's "transport conforms" verdict
  is overturned for the FTQ-full gate and retained for
  order/census/identity (R-5). R-D's L-4 and L-3(1) are
  refuted/corrected (R-1, R-3). R-B's F-09(1) is refuted
  as a bug and retained as a wording gap (R-2). R-B's
  re-detection rescue is shown insufficient for one case
  (R-4). R-D's L-2 is reframed from conflicting gates to
  a missing gate (R-6). R-E's age proof for the merge
  superset is adopted for the cases it covers and
  shown insufficient for Decode-pending (R-8); R-E's
  registered-vs-combinational latency inference is
  refuted while its terminology clash is kept (R-9);
  R-E's transport PASS is overturned like the other
  three (R-10). Where the five reviews agreed
  (anchor carrier, P2 order, ≤8 vs 16, missing ports,
  merge superset, clear-states, verbatim payload), the
  agreement survived re-checking in every case.

## 9. One-paragraph summary

The design at the centre of BAC v2 is right: last-2-byte
keying, the absolute bitmap, the FT-end laws, and the
squash/retry laws are coherent and correctly implemented
in the one-cycle configuration. The document that is
supposed to hand that design to hardware is not yet ready:
it names the wrong signal for the type-1 squash anchor,
conditions the commit walk on a guard that contradicts its
own prose, gives the tick in three incompatible
numberings, omits whole shipped mechanisms from its own
interface tables, and claims self-containment it does not
have — and the multi-cycle configuration, which three
reviews passed, has a real defect in which a finalized FT
can be consumed into a full FTQ. Fix the FTQ-full gate,
fix the anchor and priority-chain text, and write the
multi-cycle section the spec currently summarises, and
this becomes a signable spec. Until then, sign off the
one-cycle core only, and do not sign off L2.
