# Audit: BAC/BPU CL changes and L2 TAGE implementation, `4a539195db..82f99a86e1`

**Date:** 2026-10-30
**Range audited:** `4a539195db` (our last push, 2026-10-28) through
`82f99a86e1` ("cpu: land BAC/BPU/FTQ/Fetch review fixes", 2026-10-31),
branch `pycpu`, repo `rain91508-cmd/gem5`.
**Pull result:** `git pull --ff-only origin pycpu` reported "Already
up to date" — HEAD was already `82f99a86e1` and in sync with
`origin/pycpu` before this audit, so there were no new commits to
fetch. The audit is of the five commits landed since our push, not
of a fresh pull.
**Baseline for comparison:** the consolidated code-issues review
(C-01…C-11, `bac-v2-cl-code-issues-consolidated-2026-10-28.md`) and
the TAGE spec review (T-01…T-10,
`bpu-l2-tage-spec-review-2026-10-28.md`).

## Method and limits — read first

This audit is a **diff-and-code reading audit**, not a test
re-run. I read the diffs of the five commits, re-checked the
current code at the cited lines, and cross-checked the two
response documents (the TAGE response, 2026-10-29, and ADR-0056,
2026-10-31) against the code they describe. I did **not**
independently re-run the test suites: this VM has no `pymtl3`
module and no `pytest` (`ModuleNotFoundError`, confirmed
2026-10-30), so the gate numbers below (suites, 204/204,
byte-identical streams) are **as reported in the commit message,
ADR-0056, and `docs/status.md`**, not as verified by this audit.
Where a claim rests only on those gates, the audit says so.
Nothing in this file is a new finding about the old code; every
verdict below is about whether the landed change matches the
finding it claims to close, and what residual it leaves behind.

## 1. Commit map

| Commit | Date | What it is | Code relevance |
|---|---|---|---|
| `dec0aaea31` | 2026-10-28 | "add reviews" | Reviews only (FTQ/Fetch, commit-rob, decode, dispatch-rename-IQ consolidated reviews). No BAC/BPU code. Already pulled before this audit. |
| `4e1a9f8b1d` | 2026-10-29 | "docs: answer the L2 TAGE spec review; amend §1.6.2a" | Spec-only. BPU §1.6.2a rewritten (245 lines changed), the TAGE response document (311 lines), BAC §9 TAGE row, `params.py` comment. No model code. |
| `9f5a1d3d10` | 2026-10-29 | "cpu: L2 TAGE_v2 phase 2B — model, BPU transport, checkpoint, composition" | **The TAGE implementation.** New `tage_v2_cl.py` (1,381 lines), BPU integration (467 lines changed), 10 new TAGE test files (113 test functions), TDD plan (443 lines). |
| `24729b472e` | 2026-10-30 | "FTQ/Fetch spec apply pass: G1-G10, VQ-01, U1-U3, plus reviews" | Spec-only for BAC/BPU purposes (FTQ/Fetch specs + reviews); one FTQ code touch (8 lines, see §4). |
| `82f99a86e1` | 2026-10-31 | "cpu: land BAC/BPU/FTQ/Fetch review fixes" | **The BAC/BPU code fixes.** `bac_v2_cl.py` (176 lines changed), `bpred_unit_v2_cl.py` (37), `ftq_cl.py` (187), plus new/changed block tests. ADR-0056 records the rulings. |

Total range: 60 files changed, +11,210/−885, most of it reviews,
specs, plans, and tests. The BAC/BPU behavioural code change is
concentrated in `82f99a86e1`; the TAGE behavioural code is
concentrated in `9f5a1d3d10`.

## 2. BAC/BPU code issues C-01…C-11 — disposition

Verdict key: **Closed** = the code change matches the finding's
fix and the cited mechanism is present in the current tree.
**Closed (residual)** = the finding is closed by a documented
design decision that leaves a stated, accepted residual — the
residual is the audit's watch item, not a reopened defect.
**Partial** = part of the item is closed, part is not evidenced
in this range.

### C-01 — BLOCKER (V-01+V-16): Closed

**What landed (`82f99a86e1`, FTQ side + BAC side, ADR-0056 §1).**
`ftq_cl.py` now computes fullness as committed count plus
buffered inserts: `_count_with_pending(tid)` adds
`_pending_insert` and `_pending_bac_insert` for the thread, and
`is_full` / `numFreeEntries` use it. The pop half is
**deliberately not subtracted**, with the reason stated in the
code and in ADR-0056: the storage manager applies `push_back`
(Step 1b) before `pop_front` (Step 5), so a buffered pop cannot
free a slot for a same-pass insert; subtracting it would make
`rdy` true while the apply pass still refuses the entry. The
pop's capacity appears one cycle later — the one-cycle
full-release bubble the original review already accepted.
`bac_to_ftq_rdy` now uses `_has_insert_capacity()` =
`not sm_is_full()` on the same reasoning, and the FTQ counts
capacity refusals separately from deliberate control drops
(`_pending_perf_ftq_inserts_refused` vs
`_pending_perf_ftq_inserts_dropped_control`, F-03), so a
capacity refusal can no longer hide among test-only drops.
The BPU comment that claimed a record "cannot be LOST, only
HELD" on a false premise (`bpred_unit_v2_cl.py`, T3a area)
is corrected to cite C-01's pending-inclusive level and C-05's
checked insert. BAC §4.6's FTQ-full row now reads "checked
after the insert, and the answer includes the buffered
insert."

**Audit check.** This is fix option (a) from the code-issues
review, with the pop caveat made explicit rather than glossed
over — that is the right variant, because the naive
pending-inclusive form (`count + inserts − pops`) would have
been wrong for this SM's apply order. The mechanism I verified
in the current tree: `_count_with_pending` at
`ftq_cl.py:406-417`, `is_full` using it, refusal counters at
`:251-257, :269`. New tests: `test_ftq_full_pending.py`
(145 lines) and `test_bac_v2_ftq_contract.py` (167 lines);
ADR-0056 reports C-01 non-vacuity (the no-tick-request BAC
test fails when only the pending-insert count is reverted —
the 8th insert is followed by a 9th attempted into a full
SM). **The sign-off blocker is removed by this change, on
the code evidence.** The one thing this audit did not do is
re-run that non-vacuity test here (see Method).

**Do not "optimise" this.** ADR-0056 states it explicitly and
this audit concurs: subtracting the pending pop is only valid
if the SM apply order changes first.

### C-02 — squash-merge precedence (V-08): Closed, with a held-commit nuance that is correct, not a gap

**What landed (`82f99a86e1`, BAC side, ADR-0056 §3).** BAC now
tracks squash origin per tick: `_SQ_SRC_COMMIT = 0`,
`_SQ_SRC_DECODE = 1`, `issued_source[tid]`, and the pending
slot carries the source as its fifth element. The rules as
implemented:
- Same origin: oldest wins, younger event dropped (unchanged).
- Commit arriving while a decode event is **pending but
  un-issued**: the commit supersedes it — P1 clears the slot
  first (`_buffer_retry` only stores the winning event, with
  an assert that the cleared event was decode).
- Commit arriving after the decode **already issued this
  tick**: the commit cannot unsend the decode event, so it is
  held via `_buffer_retry` for the next cycle rather than
  dropped. The decode redirect applies this cycle; the commit
  redirect applies next cycle.

**Audit check.** This matches the fix the code-issues review
asked for (program-order precedence) and goes one step
further than the review's wording by handling the
already-issued case explicitly instead of leaving it to
"replace, not retain." The held-commit transient is not a
correctness hole on the evidence: generation is gated by the
`Squashing` status while a squash is pending (P8), so no new
fetch target is generated from the decode redirect before the
commit redirect supersedes it — the final redirect is the
commit's, which is the authoritative one. The
`_buffer_retry` docstring's false "status does NOT hold"
sentence is also corrected ("the `Squashing` status itself
**does hold** until the pending slot is empty and P8 runs").
New tests: `test_bac_v2_squash_merge.py` (168 lines);
ADR-0056 reports both the commit-over-decode and held-commit
tests fail against the pre-fix merge (non-vacuity). **Closed.**

### C-03 — reset clears pending squash (V-09): Closed

**What landed (`82f99a86e1`, BAC side, ADR-0056 §4).**
`set_pc`, `clear_states`, and the deactivate leg each set
`_pending_squash_clear[tid] = True` and clear
`_next_pending_squash[tid]`. The `up_tick` seed checks the
flag **before P0a** — `if _pending_squash_clear or
_pending_deactivate: _next_pending_squash = None, else seed
from state` — and then clears the flag. The flag exists
because a reset can run before the seed in the same tick;
without it the seed would resurrect the event the reset
cleared (the comment at the declaration says exactly this).
Deactivate sets the flag in its callee (an idempotent level,
so setting an already-true flag loses nothing).

**Audit check.** All three sites the finding named are
covered, and the seed-ordering subtlety (reset-before-seed)
is handled rather than assumed away. ADR-0056 reports all
three reset tests fail when the clear is removed.
**Closed.**

### C-04 — `update_req` rdy (V-10): Closed as single-thread scope (residual: multi-thread unsupported by design)

**What landed (`82f99a86e1`, both sides, ADR-0056 §5).** BAC
asserts `update_req.rdy()` before the call, with a message
naming the one-update-per-tick / drained-per-tick invariant.
The BPU side does not add a per-tid port; instead
`_buffer_update` asserts `cfg_num_threads == 1` and the
docstring states the one-slot-per-tid buffer plus the any-tid
`_update_rdy` reduction **is** the single-thread contract.

**Audit check.** This is the "check and raise" half of the
finding's fix, plus the scope statement the finding asked for
as the alternative ("state the `MaxThreads = 1` restriction
or define the per-tid port"). The choice made is the former,
explicitly. **Closed, with the residual that a multi-thread
configuration has no defined update port** — that is now a
stated scope limit enforced by an assert, not a silent
any-tid reduction. New tests: `test_bac_v2_update_port.py`
(32 lines), `test_bpu_update_scope.py` (26 lines).
**Closed (residual).**

### C-05 — checked `ftq_insert` (V-25): Closed

**What landed (`82f99a86e1`, BAC side, ADR-0056 §2).** Both
insert sites now assert `ftq_insert.rdy()` before the call —
the finalize-consume leg and the generation leg — with
messages stating the one-insert-per-tick /
FTQ-drained-every-cycle invariant. This is exactly the
two-line fix the code-issues review recommended doing first,
and it does what the review said it would: it turns any
future violation of C-01's invariant into a loud failure
instead of a silent drop, independently of the C-01 gate
itself.

**Audit check.** Both sites verified in the current tree;
the assert messages name the invariant, so a future reader
gets the law with the failure. **Closed.** (It does not
replace C-01, and the landed code does not claim it does —
the two fixes are separate, as the review required.)

### C-06 — Assertion A identity (V-12): Closed as documentation (residual: identity remains a producer obligation)

**What landed (`82f99a86e1`, spec + BPU comment).** BAC §0.1
now reads "Assertion A is a producer obligation plus a
liveness check, not an identity check (C-06, 2026-10-31)":
the model enforces requirement 4 (every commit event
carries a non-`None` `bb_idx`) and the consumer's liveness
predicate (`is_reachable`), treats a violation as a
should-never-fire count, and "does **not** prove that the
named row belongs to the committing instruction: a
live-but-wrong row passes. No identity token is added; the
strong form is the producer's obligation." The BPU's
`_do_update` carries the same comment.

**Audit check.** This is the "downgrade" half of the
finding's either/or fix, chosen explicitly over adding an
identity token, and ADR-0056 §6 records that choice.
**Closed (residual):** a producer mis-stamp naming a
different live row still passes every check. That residual
is now stated in the spec, in the code comment, and in the
ADR — it is no longer an overclaim. Whether that residual
is acceptable long-term is a design decision, not an audit
finding; the audit's only note is that no test can pin it
without an identity token, so it will stay a stated risk
until one is added.

### C-07 — corrective payload (V-11): Closed spec-side; code unchanged by design

The landed commit's message lists "payload … spec
corrections" under C-06…C-09, and the BAC diff contains no
change to the commit leg's `bpu_squash_is_call=False` or to
`_size_bytes_to_enum` — which is correct, because the
finding's verdict was "code is right, spec sentence is
wrong." The dormant risk the code-issues review recorded
(a future consumer of the squash payload training a
mispredicted call as a non-call) is unchanged by this range
and remains dormant for the same reason (the BTB install is
armed by the resolve event, which carries its own
`is_call`). **Closed (spec-side); no code action was due,
and none was taken — correctly.**

### C-08 — key-guard tool (V-20): Closed

**What landed (`82f99a86e1`, test tool).** The guard gains
shape patterns (`START_SLOT_SHAPES`: any `*PC - *BASE >> 1`
formulation, whatever the variable names or spacing, matched
after stripping all whitespace) alongside the literal list,
plus a dedicated test that all three spellings — spaced,
unspaced, and the `Z.pc - R.ft_wbase` form that previously
escaped — are forbidden. The spec rows themselves were
rewritten in key form in the spec passes (BAC §4.2, BPU
§3.4-2, tracked in the FTQ/Fetch spec apply pass).

**Audit check.** This is exactly the fix the finding asked
for (variable-agnostic, whitespace-free shape), and the new
test pins the previously-missed form by name.
**Closed.**

### C-09 — associative-query hardware forms (V-17): Partial

The covering query's hardware form (8-entry range compare)
was already declared in BAC §1.3/§1.6 under V-07, before this
range, and is unchanged here. For `hist_is_reachable`, this
range contains **no evidenced hardware-form freeze**: the
CL still walks a list, called from `_anchor_or_fail` on
every resolve and squash anchor, and BPU §2.2 still lists it
as "kept, load-bearing" for the pre-`squash_to` assert. The
finding's ask — one line stating the form (O(1) head/tail
range check on an ordered ring vs. CAM vs. assertion-only)
— is not in the `82f99a86e1` diff I examined, and the
commit message does not claim it. **Partially closed:**
covering declared, `hist_is_reachable` form still open.
This is the one C-series item this audit cannot mark
closed, and it is a spec line, not a code defect — the CL
walk is fine as a model.

### C-10 — unused parameter (V-26): Closed

`_slots_bitmap(recs, n, min_inst_size)` is now
`_slots_bitmap(recs, n)`, and the sole caller
(`:1392` area, generation leg) is updated. No other caller
existed. **Closed.**

### C-11 — hygiene and comment rot (V-21): Closed, and stronger than asked

**What landed (`82f99a86e1`):**
- `BACTickResp` deleted from `bac_ctrl_ifc.py` (dataclass
  plus `to_dict`/`from_dict`) and its import removed from
  `bac_v2_cl.py`; `_next_status_change` / `_next_activity`
  maintenance removed from the tick and `@update_ff` paths.
- `get_oldest_bpu_anchor` / `find_oldest_bpu_anchor`
  **deleted** from the FTQ (not merely re-commented) — this
  resolves the most dangerous stale comment the code-issues
  review flagged (the docstring still claiming "this IS the
  type-0 resteer's squash anchor") by removing the function
  the comment described. BAC's anchor code no longer
  references it (the `_decode_type0_anchor` docstring's
  duplicate "2." rung is also fixed in the same pass).
- `_buffer_retry` docstring corrected (see C-02).
- Dead-control cleanup recorded in ADR-0056's consequences:
  `NoGoodAddr`, the predicted-branch control, the vacuous
  `pt_icache_req_valid` veto, and dead txn counters deleted.
- The BPU's squash-flush record is now read only through
  the FTQ getter (`ftq.get_sq_flush(tid)`), never by
  reaching into `_state_sq_flush_*` (F-09/G6) — this is the
  interface fix the FTQ/Fetch grilling asked for (G6), landed
  here as a side effect of the same commit.

**Audit check.** Deletion is a stronger fix than the
comment correction the review asked for, and it is the
right one: a function with no BAC caller and a docstring
teaching a retired rule should not survive as a trap for
the next reader. **Closed.** (The `_num_taken` spec-row
alignment noted in C-11 was already a comment-only
situation; the tick code still carries the per-tick-budget
comment, unchanged, which is consistent with the review's
account.)

### Summary table

| Item | Finding | Disposition in this range |
|---|---|---|
| C-01 | FTQ-full gate (blocker) | **Closed** — pending-inclusive insert fullness, refusal counters |
| C-02 | Squash-merge precedence | **Closed** — origin tracking, supersede-or-hold |
| C-03 | Reset clears pending squash | **Closed** — flag + seed check, all three sites |
| C-04 | `update_req` rdy | **Closed (residual)** — assert + single-thread scope |
| C-05 | Checked `ftq_insert` | **Closed** — asserts at both sites |
| C-06 | Assertion A identity | **Closed (residual)** — downgrade, no identity token |
| C-07 | Payload verbatim | **Closed (spec-side)** — code correctly unchanged |
| C-08 | Key-guard tool | **Closed** — shape guard + pinned tests |
| C-09 | Query hardware forms | **Partial** — covering declared; `hist_is_reachable` form still open |
| C-10 | Unused parameter | **Closed** |
| C-11 | Hygiene / comment rot | **Closed** — deletions stronger than asked |

Net: **9 closed outright, 2 closed with stated residuals
(C-04, C-06), 1 partial (C-09, spec line only). No C-series
behavioural defect from the consolidated review remains
open as a code defect**, except insofar as the two residuals
are design decisions a future reviewer may revisit.

## 3. L2 TAGE implementation — audit against T-01…T-10

**Status change (the headline).** TAGE is no longer
spec-only. `tage_v2_cl.py` exists (1,381 lines), the BPU
selects it (`SUPPORTED_CPRED_L2_TYPES` now includes
`"TAGE"`, `bpred_unit_v2_cl.py:151`), the construct enforces
`L2Enable = true` and `predict_latency = 4` for TAGE
(`:253-260`), the default remains `"gshare"`
(`params.py:220`, TAGE is opt-in — no silent behaviour
change for the shipped configuration), and 10 new TAGE test
files carry 113 test functions (component, core, reads,
select, tables, train, transport, checkpoint, path,
ckpt-transport). The BPU §1.6.2a §8 sentence that the
original review flagged as a present-tense overclaim
("`TageV2CL` implements…") is now true, and BAC §9 has the
TAGE row the review asked for. T-09 is therefore closed
in full, including the `params.py` comment correction.

**How the response document was used.** This audit did
not take the TAGE response (2026-10-29) at face value; it
checked its rulings against the code and the amended spec,
and in three places the response **corrects the original
review** — the audit accepts those corrections, because the
code and the reasoning support them:

- **T-01 cost correction (accepted).** The review's "1.8 Kib
  skid carriage" for per-member provider identity was
  wrong: identity must survive from finalize to **resolve**
  (commit time), so it cannot live only in the four
  in-flight skid slots. The correct comparison is a per-row
  side structure, 16 members × 28 b × 32 rows = 14 Kib
  (1.75 KiB) for the provider alone, 28 Kib (3.5 KiB) with
  the alternate. The landed design keeps S16 (recompute
  interior members, accept the overwrite risk) and now
  **states the risk, its bound (one misdirected counter
  update on one entry), and that the recompute trains the
  table that currently matches (or the base)**. The
  review's overwrite test is adopted as a behaviour pin,
  not a correctness gate. Audit verdict: the original
  T-01 finding stands as an observation, but its remedy
  (carry the identity) was correctly rejected on cost and
  on the S16 ruling; the residual is a stated, bounded
  accuracy risk, not a functional defect. **T-01 closed
  (residual, by ruling).**
- **T-02 law correction (accepted) + R-1, the defect the
  review missed.** The review's proposed law ("finalize
  for the path is `front ← lookahead`") is wrong with up
  to four in-flight windows: `lookahead` is `front` plus
  every older *and younger* window's predicted keys, so
  copying it at the oldest window's finalize would jump
  the committed path over the younger windows. The landed
  law (spec §1.6.2a §6, §3.9, and
  `tage_v2_cl.py:726-757` `PathState`) is: stage 1 advances
  `lookahead.P` with the accepted FT's keys; finalize
  writes the **pre-window raw `P`** into the checkpoint
  (plus carried `H_i` + GHR and terminal fields) and then
  advances `front.P` with the FT's final branch keys and
  `front` GHR with the final direction bits; resolve
  mutates no history (A4); a corrective restores `front.P`
  from the anchor checkpoint and re-applies the leading
  members' keys + `Z`'s key; a retry does
  `lookahead ← front`. Underneath this sits **R-1**, which
  the original review did not catch and which is the
  largest correction in the response: the 80-bit folded
  `H_i` image is **lossy and not closed under the 10-bit
  shift** (e.g. the new `H_2` needs low bits of a branch
  that `H_2` no longer retains), so it could neither
  restore `front.P` nor support the lookahead advance.
  The ruling is raw `P` + `H_i` in the checkpoint
  (`TageCheckpoint`, `tage_v2_cl.py:634-702`,
  `checkpoint_alloc` taking the pre-window front `P`),
  payload 576 bits + valid (`TAGE_CKPT_STORE_BITS = 576`,
  `:48`) — not the review's ≈168-bit estimate, which
  assumed the folded image was the state. The code's
  `PathState.finalize / squash_restore / retry_restore`
  implement exactly the landed law. **T-02 closed;
  R-1 closed; T-06's numbers corrected (576 b, not 168 b).**
- **T-03 (already ruled, not newly decided).** S17 / ADR-0049
  §11 rule classic TAGE policy with **no global useful
  reset**, accepting the residual risk that useful bits lock
  onto stale entries, with a measurement trigger ("if
  measurement shows allocation pressure starving new
  entries, an adaptive reset returns"). The code implements
  exactly that: disagreement-only useful updates
  (`tage_v2_cl.py:551-556`, saturating 2-bit), no reset
  path anywhere in the file. The spec now states the
  trigger and the 2B plan adds the `uroom = 0` rate
  measurement and a long-run saturation test. Audit
  verdict: the review's "add a reset or argue with a
  bound" is answered by a pre-existing ruling plus a
  measurement trigger, not by a new policy — that is a
  legitimate closure, provided the measurement actually
  runs. **T-03 closed (residual: measurement not yet
  reported).**

**Remaining T findings, checked against code:**

- **T-04 — train backpressure: closed, and expanded beyond
  the review.** Buffer depth is 4, not 2
  (`TAGE_TRAIN_BUF_DEPTH = 4`, `tage_v2_cl.py:118`,
  adopting ADR-0050 D5's measured L2 depth). A refused
  atomic event is held by the caller and re-offered, never
  dropped: the BPU carries `_state_pending_tage_train` /
  `_next_pending_tage_train` (`bpred_unit_v2_cl.py:1486-1489`)
  and the TAGE tables expose `can_enqueue` /
  `enqueue_atomic` (`tage_v2_cl.py:221-235`). The arbiter
  rule the review did not state is also in the spec: a
  buffered write takes its bank after at most one
  read-first deferral (the "16 idle banks" claim does not
  cover a member's own bank, which the window read also
  uses), and a repeated window alternates read/write with
  a pipeline bubble; if arrivals still exceed drain, the
  event is held — a stall, never a lost update.
  `skid_full` stays should-never-fire. **Closed**, with
  the hot-window drain test and held-event non-vacuity
  test still owed by the 2B plan (they are test debt, not
  design debt).
- **T-05 — stage-3 timing: closed as a budget, not as
  synthesis.** The amended spec §4 gives a NAND2-equivalent
  design estimate (stage 1 ≈ 10–12, stage 2 ≈ 10–14 with
  the SRAM read at 4–6, stage 3 ≈ 8–13, stage 4 ≈ 6–9),
  states the 144 compares are shallow and the 9-way
  priority ≈ 4 levels, and — critically — **rules the
  remedy**: if a stage does not close at implementation,
  the only allowed change is to split select and raise
  `predict_latency` to 5, updating the transport bound and
  BAC §9 together; silently re-staging is not legal.
  **Closed as a spec commitment;** the estimate is not a
  synthesis result, and this audit does not present it as
  one.
- **T-07 — port shapes and carriage: closed.** The amended
  spec §8 now has a port table; `counter_at` is explicitly
  a debug/FV single-cell read, **not** the fill or triple
  source (those use the stage-3 values); the 16-slot
  snapshot is stage-3 internal and only its terminal slot
  reaches the checkpoint (spec §7 area, `window_result`
  carrying `{in_flight_id, slots[16], h_i}`). **Closed.**
- **T-08 — accuracy notes: accepted as INFO, still
  unmeasured.** The code implements the reviewed geometry
  (8 × 1024, 17-bit entries, L in bits, PC-only path, no
  outcome bit, `G_i = rotl10(H_i, i)`) faithfully, and the
  spec now states the L=4/8 intent. But **no accuracy
  comparison against the shipped gshare L2 is reported in
  this range** — the gates are functional (204/204 dark,
  armed, and TAGE-armed) and stream-identity gates, not
  accuracy gates. TAGE being functionally correct does not
  by itself show it predicts better at this geometry.
  **Open as measurement, not as a defect.**
- **T-10 — positive findings: confirmed, not re-litigated.**
  The rejection behaviour, transport fit, abstention and
  `L1 ⊆ L2` inheritance, D6 provider-only withholding,
  and the L1-owned checkpoint list are all preserved in
  the implementation; the BPU §7.1 TAGE row now says
  4-entry buffers and the 576-bit checkpoint, consistent
  with the code.

**TAGE residuals (watch list, not defects):** (1) T-01's
accepted overwrite risk, bounded to one event, pinned by a
behaviour test that is adopted but whose result is not
reported in this range; (2) T-03's useful-lock-in
measurement trigger, not yet reported; (3) T-04's
hot-window drain and held-event tests, still owed by the
2B plan; (4) accuracy vs. gshare L2, unmeasured; (5) the
BPU `cl_checker` baseline (39 errors / 3 warnings, per
ADR-0056) is unchanged by this range — it is a recorded
baseline, not a TAGE regression, but it is not clean either.

## 4. What else changed in range (context, not deep-audited)

The `82f99a86e1` commit also lands FTQ/Fetch review fixes
that are outside this audit's BAC/BPU + TAGE scope but share
its code: F-01/F-02 (IALIGN fault sealing and the top
ledger slot free — the FTQ/Fetch review's H1/H3), the
squash-flush getter (F-09/G6, §3.9's interface fix, see
C-11), and dead-control cleanup. The `24729b472e` commit is
spec-only for BAC/BPU purposes. This audit does **not**
re-verify those FTQ/Fetch items beyond noting their commit
messages and ADR-0056's gate claims; the FTQ/Fetch
code-issues file (`ftq-fetch-cl-code-issues-consolidated-2026-10-30.md`,
433 lines, landed in the same range) is the primary record
for them, and its items should be audited on their own
terms if a full-range audit is wanted.

## 5. Gates as reported (not re-verified by this audit)

Per commit `82f99a86e1` and ADR-0056: block suites Fetch 268,
FTQ 159, BACV2 110, BPredUnitV2 693 + 2 xfail, FrontEnd 21,
ICache 63, Decode 122, Commit 74, O3Control 45, Testbench
134 + 1 xfail; `-p-` 204/204 dark, armed, and TAGE-armed
(`PYO3_L2=4 PYO3_L2_TYPE=TAGE`); five committed streams
byte-identical (add 2466, rvc 1723, ziccid 13287, memcpy
37826, median 49605 — note the memcpy count differs by 10
from an earlier status entry's 37816, which this audit did
not investigate and does not present as a discrepancy, only
as a number to check if stream identity is ever re-based);
`cl_checker --fv-strict` clean on the non-BPU changed files,
BPU at the recorded 39-error / 3-warning baseline;
`spec_law_scan.py` clean. Non-vacuity pins are reported for
C-01 (revert the pending-insert count → the 9th insert
attempts a full SM), C-02 (pre-fix merge fails both new
tests), and C-03 (removing the clear fails all three reset
tests). **This audit accepts these as reported gates; it
did not re-run them** (no `pymtl3`/`pytest` in this VM), and
any future sign-off that depends on them should re-run them
in an environment that has the toolchain.

## 6. Verdict

- **BAC/BPU code issues:** effectively closed. The
  sign-off blocker C-01 is fixed by a mechanism that is
  correct for this SM's apply order (pending-inclusive
  inserts, pop deliberately not subtracted), and the five
  latent defects are fixed or scoped with asserts and
  tests. The only C-series item left open is C-09's
  `hist_is_reachable` hardware form, a spec line.
- **TAGE implementation:** landed as specified, with the
  spec's own corrections applied (raw `P` checkpoint,
  finalize-advance path law, 576-bit payload, depth-4
  train buffers, hold/retry, stage-3 budget with a
  latency-5 remedy rule). The original review's verdict
  ("not implementable yet") is superseded: the section
  is now implemented, and its three most serious findings
  (T-01, T-02, T-03) are closed by ruling, correction, and
  pre-existing ruling respectively — with the residuals
  in §3 stated rather than hidden.
- **What would change this verdict:** a re-run of the
  reported gates in a toolchain environment (especially
  the C-01 non-vacuity test and the TAGE-armed 204/204
  set); the T-01 behaviour pin result; the T-03
  `uroom = 0` measurement; a TAGE-vs-gshare accuracy
  comparison; and the C-09 hardware-form line. None of
  those is a reason to hold the audit file, but all of
  them are reasons not to treat this audit as a test
  report — it is a code-reading audit, and it says so.

## 7. Sources

- Range: `git log 4a539195db..82f99a86e1` (5 commits),
  `git show 82f99a86e1` (BAC/FTQ/BPU diffs),
  `git show 9f5a1d3d10` (TAGE diff),
  `git show 4e1a9f8b1d` (TAGE spec response diff).
- Code re-checked at HEAD (`82f99a86e1`): `bac_v2_cl.py`
  (squash origin, `_buffer_retry`, consume/generation
  asserts, reset clears, `_slots_bitmap`),
  `ftq_cl.py` (`_count_with_pending`, `is_full`,
  `_has_insert_capacity`, refusal counters,
  `get_sq_flush`, deleted `get_oldest_bpu_anchor`),
  `bpred_unit_v2_cl.py` (TAGE selection and latency
  enforcement, `_buffer_update` assert, `_do_update`
  comment, flush getter, pending TAGE train),
  `tage_v2_cl.py` (geometry, `TageTables`,
  `plan_train`/`train_resolve`, `TageCheckpoint`,
  `PathState`, `TageV2CL`, buffer depth),
  `params.py` (default still `"gshare"`).
- Documents: ADR-0056 (rulings, gates, consequences),
  TAGE response 2026-10-29 (rulings R-1…T-10, corrections
  to the original review), BPU §1.6.2a as amended (stage
  budget, port table, checkpoint table), `docs/status.md`
  (gate numbers).
- Prior reviews audited against: C-series
  (`bac-v2-cl-code-issues-consolidated-2026-10-28.md`),
  T-series (`bpu-l2-tage-spec-review-2026-10-28.md`).
