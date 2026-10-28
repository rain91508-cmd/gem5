# BAC v2 CL model — consolidated code issues

**Date:** 2026-10-28
**Source:** the validated consolidated review
(`bac-v2-spec-cl-review-validated-consolidated-2026-10-28.md`, 26
findings V-01…V-26 from five source reviews R-A…R-E), filtered to
*code* issues only. Spec-text findings are not repeated here except
where a code item needs its spec counterpart to be understood.
**Status of every behavioural item below: OPEN.** The working tree
at the time of writing carries only comment/interface-doc changes
(BAC P1/P3a comments, FTQ `bb_idx_covering_pc` docstring,
`bpu_squash_ifc.py`, BPU §1.4) — no behavioural CL code has been
fixed yet, and nothing in this file is committed. Line numbers are
from the 2026-10-28 tree (branch `pycpu`, `5295483c13` plus the
uncommitted comment edits) and were re-checked against the current
files for the items marked "re-verified".

## How to read this file

The consolidated review's code findings fall into three very
different buckets, and mixing them up is how a fix list gets
either inflated or under-scoped:

- **§1 — a real defect.** One item. It can lose an FT in the
  shipped L2 configuration and it blocks sign-off.
- **§2 — latent defects.** Five items. None is reachable in the
  composed model today (the BPU drains its pending slots every
  pass, one update per tick, one insert per tick), and all five
  become reachable under exactly the conditions the spec's own
  retry/backpressure rules contemplate: a BPU whose squash or
  update port stays busy across a cycle, a multi-retire commit,
  a deeper RTL squash pipeline, or a hostile block-test stub.
  "Latent" is not "harmless" — it is "the invariant that protects
  you is nowhere stated or asserted."
- **§3 — code behaviour that is correct, spec wrong.** Three
  items. These are *not* code fixes. They are in this file so a
  code reader does not "fix" correct code to match a wrong spec
  sentence, and so the dormant risk in each is visible.
- **§4 — hygiene and comment rot.** Small code items and stale
  comments, including which V-21 comment items are already fixed
  and which are still stale. No behavioural impact, but several
  point in the dangerous direction (a reader trusting them will
  reintroduce a fixed defect, which is how V-02 happened).

A cross-cutting theme runs through §§1–2 and is worth stating
once: **the model repeatedly calls a callee without checking its
`rdy()`, and is saved only by invariants that neither the spec
nor the code states or asserts** — at most one insert per tick,
FTQ drained every cycle, at most one update per tick drained per
tick, squash slot drained per pass. Every latent item below is
one of those invariants with a missing assertion. The cheapest
fix in this whole file is C-05's two asserts; it does not fix
C-01, but it turns every future violation of the invariant into a
loud failure instead of a silent drop.

## 1. Confirmed functional defect

### C-01 — BLOCKER (V-01 + V-16, one defect, two findings): L2 finalize-consume can insert into a full FTQ

**Files:** `bac_v2_cl.py:709-799` (`_consume_finalized`),
`:779-792` (insert), `:796` (post-insert full check);
`ftq_cl.py:338-347` (`bac_to_ftq_rdy`), `:374-382`
(`ftq_is_full` on `_state_ftq_count`), `:1012-1027` (drain,
`sm_push_back` returning `INVALID` drops without counter or
error). **Re-verified 2026-10-28:** insert sites at `:779` and
`:1306` still have no `rdy()` check; the consume leg still
checks fullness only after the insert.

**Mechanism.** `_consume_finalized` runs whenever status is
`Running`. It has no pre-insert fullness check: it marks the
record consumed, calls `ftq_insert`, advances `bacPC`, and only
then checks `ftq_is_full`. That check reads the committed
`_state_ftq_count`, which excludes this cycle's insert, so the
cycle that fills the FTQ does not latch `FTQFull`. The BPU at
the same cycle finalized a further window into the skid because
BAC's level said "not full"; next cycle the FTQ is full and
`notify_ftq_full` stalls the BPU's *new* finalize, but the
record already in the skid is still consumed and pushed into a
full storage manager. `bacPC` advances past the dropped FT and
the `rec.start_pc == bacPC` assert (`:744-749`) does not catch
it, because the next record starts exactly where the dropped
one ended. The FTQ stream is missing one FT and its fetch
range is never fetched. The BPU comment arguing this cannot
happen (`bpred_unit_v2_cl.py:3527-3536`, "the record cannot be
LOST; it can only be HELD") assumes the consumer checks
fullness before taking the record; BAC's consume leg does not,
so the argument collapses.

**V-16 is this defect's root cause, not a second defect.**
BAC §1.3 calls the FTQ→BAC status "combinational" and §3.3 says
"the insert MUST precede the fullness check: the fullness
observed is post-insert." The model reads committed registers,
one edge behind a pending insert or pop. In the one-cycle path
the only cost is a one-cycle bubble on every FTQFull release
(BAC still observes "full" for one cycle after a pop frees a
slot). In the multi-cycle path the same staleness is C-01.
Fix them together; do not count them as two fixes.

**Symptom caveat (from the consolidated review, unchanged).**
Whether a call into a not-ready `bac_to_ftq` callee in PyMTL3
CL buffers the request (silent drop at the storage manager)
or raises on the `rdy` violation cannot be settled from this
checkout (the PyMTL3 submodule is empty here). Either outcome
is a failure of the same law — a lost FT or a dead run — and
either is fixed by the same change. The existing suite misses
it because the finalize/consume tests script `ftq_is_full` as
a harness boolean and never forward it to the real FTQ's
count, and the one test claiming to pin the order flips
`full` from inside the insert, which proves call order but
not that the real storage manager can accept the entry.

**Fix (either option, not both).** (a) Make FTQ fullness
pending-inclusive (`_state_ftq_count + pending inserts −
pending pops` in `is_full`/`is_ready`), so the cycle whose
insert fills the FTQ latches `FTQFull` post-insert and gates
both consume and generation next cycle; or (b) add a pre-insert
gate in `_consume_finalized`: if `ftq_is_full(tid)`, return
without marking the record consumed, without moving `bacPC`,
without decrementing `windows_in_flight`, and without accepting
a new window (the "finalize stalled ⇒ `ready` low" posture
BAC §4.6 already states). **Test required, with the real
FTQ:** fill it via BAC's own inserts with no pops, verify the
pending record is not consumed until a slot frees, that no
insert is dropped, and that the emitted FT stream is
contiguous. This is the only item in this file that blocks
sign-off of the L2 configuration; the one-cycle configuration
is unaffected (its entry test gates generation on
`not ftq_is_full`, and the bubble above is its whole impact).

## 2. Latent defects

### C-02 — HIGH, latent (V-08): squash-merge oldest-wins can retain the wrong redirect; superset property never enforced

**Files:** `bac_v2_cl.py:562-564` (`_buffer_retry`: younger
squash dropped when the slot is occupied, "oldest wins"),
`:555-560` (docstring, see §4), P1/P3a early return via
`_squash_this_cycle`. **Refinement from R-E (R-8, partial):**
R-E's age argument covers same-cycle and Commit-first cases,
but *not* the case that breaks the property — see below.

**Mechanism.** BAC §3.2 requires the retained event's anchor
to free a *superset* of what the discarded event's anchor
would free, otherwise dropping the younger event strands the
rows it was going to free. The model checks nothing: it drops
the younger event with no superset check and no proof that
event age orders anchors. Program order is not arrival order.
A decode Case-1 squash can be pending (BPU slot busy) when a
commit squash arrives. The commit's redirect is authoritative
— its causing instruction is older, and everything younger,
including the decoded instruction, is killed. Keeping the
decode's `next_pc` and dropping the commit's `pc` leaves the
frontend at a PC the backend has already discarded, and the
retained (younger) anchor frees a *subset*; the rows between
the two anchors are stranded because their instructions will
never retire and therefore never trigger a catch-up release.

**Why latent today.** The BPU drains its `_pending_squash`
every pass (`bpred_unit_v2_cl.py:5411-5422`), so
`squash_req.rdy()` cannot stay False across a cycle in the
composed model, and in the one-cycle window where a retry and
a new squash coincide, the retry clears the slot before the
chain runs, so the new squash buffers rather than being
dropped. The hole opens only if backpressure can persist —
exactly what the "retry, never drop" premise contemplates,
and what an RTL BPU with a deeper squash pipeline may
exhibit. R-B's rescue argument (a dropped younger redirect
is re-established by re-detection downstream) does not save
the commit-over-decode case: the decoded instruction is
younger than the commit mispredict, its path is dead, and it
will not be re-fetched after the commit redirect, so there
is no re-detection to rescue it (consolidated R-4).

**Fix.** State a program-order precedence rule (a commit
squash always supersedes a pending decode squash; the pending
decode redirect is replaced, not retained), and make the
superset property a checked assertion in the merge path (or
state the in-order-commit/wrong-path-decode premise that
makes it hold, if it can be proved). Keep oldest-wins for
equal/precedence-ordered sources. **Test:** cross-cycle
pending squash with a commit squash arriving while a decode
squash is pending (currently a V-22 coverage gap).

### C-03 — MEDIUM, latent (V-09): `clear_states` / `set_pc` / deactivate do not clear the pending squash

**Files:** `bac_v2_cl.py:1358-1366` (`clear_states`),
`:1340-1347` (`set_pc`), `:1477-1488` (deactivate leg).
**Re-verified 2026-10-28:** none of the three clears
`_next_pending_squash` (nor `_state_pending_squash`); the
deactivate leg clears the deactivate flag and resets status/PCs
and the FTQ, but not the pending squash.

**Mechanism.** BAC §3.5 says "`bacStatus ← Running;
bacPC ← committed_pc; ack/pending cleared` (+
`ftq_reset_state`)". A thread reset landing while a squash is
pending leaves P0a to retry the *old* squash after the reset,
against the new front, and `_anchor_or_fail` will fail the
run against a possibly dead anchor. Latent today for the same
reason as C-02 (the pending slot cannot persist in the
composed model), but it is exactly the kind of state §3.5 says
must be cleared.

**Fix.** Clear the pending slot (and the per-tick budget) in
`clear_states`, `set_pc`, and deactivate, or change §3.5's
sentence to state the intended survival — and add a block
test for reset-with-pending-squash (currently a V-22 gap).
The §3.5 sentence also references deleted v1 state
(`_next_resteer_ack`, `_pending_bac_resteer`); delete those
references in the same edit (spec side).

### C-04 — MEDIUM, latent (V-10): `update_req` called with no `rdy()` check; BPU slot overwrites

**Files:** `bac_v2_cl.py:876-883` (call, no check — contrast
`resolve_req` at `:824-832`, which raises);
`bpred_unit_v2_cl.py:3823-3830` (`_buffer_update` overwrites
the single per-tid pending slot), `:3965-3969` (`_update_rdy`,
an any-tid reduction). **Re-verified 2026-10-28:** the call
site still has no `rdy()` check.

**Mechanism.** BAC §1.6 gives `update_req` an `rdy`
("train slot free (commit mode) else always"); BPU §4.3
assumes "`update_req` buffered"; nothing states what BAC
does when `rdy()` is False. The code comment's claim that a
back-pressured mark "is retried next cycle, because the
committing instruction … so the mark fires again" is false
on its face: the commit event is one cycle and
`bc_commit_bb_idx` re-arms to `None` (`bac_v2_cl.py:871-875`,
in the same comment block). A future multi-retire or drain
stall would silently drop a release and pin a row.

**Why latent.** The BPU drains its pending update every
pass, and at most one update per tick meets a per-tick drain,
so no loss is reachable in the composed model today. That
does not make the gap go away: the invariant ("≤1
update/tick, drained per tick") is stated nowhere on either
side.

**Fix.** Check `rdy()` and raise (same law as resolve), or
state and assert the "≤1 update/tick, drained per tick"
invariant on both sides. Also note the any-tid reduction:
at `MaxThreads > 1` one tid's pending update closes the port
for all tids; the spec should either state the
`MaxThreads = 1` restriction or define the per-tid port.
**Test:** update backpressure (currently a V-22 gap).

### C-05 — MEDIUM, latent (V-25): `ftq_insert` issued without checking `rdy()` at both call sites; insert overwrites the pending slot

**Files:** `bac_v2_cl.py:779` (consume site), `:1306`
(generation site); `ftq_cl.py:338-343` (`bac_to_ftq_rdy`:
False when the storage manager is full *or* a
`_pending_bac_insert` / `_pending_insert` is already
buffered), `:334` (insert method overwrites
`_pending_bac_insert` unconditionally), `:442-459` (the
FTQ's own `insert` port, second producer behind
`_pending_insert`). **Re-verified 2026-10-28.**

**Mechanism.** This is linked to C-01, not a duplicate of
it: C-01 is the full-FTQ consequence at the consume site;
this is the unchecked-call pattern itself, at both sites,
including the overwrite angle. In the composed model it is
protected by invariants, not by a check: under L2, generation
returns early without inserting (`:1236-1263`, lookahead
only), so a tick has at most one insert; under one-cycle,
the entry test gates generation on `not ftq_is_full` and
there is one insert per tick; and the FTQ drains its pending
insert in `up_ftq_sm` each cycle, before the next BAC tick
can overwrite it. The second producer behind
`_pending_insert` has no composed-model caller in BAC's path,
so the overwrite case is test/stub-only today. But nothing —
neither spec nor code — states the invariant that makes the
unchecked insert safe, and BAC §3.3 even mandates "an FT
produced by an accepted prediction is *always* inserted,"
which reads as permission to insert unconditionally.

**Fix.** Add an explicit `assert s.ftq_insert.rdy()`
before both calls (which would turn C-01's silent drop
into a loud failure even before the proper gate is added),
*and* state the invariant in §3.3 — one insert per tick,
FTQ drained every cycle, entry-test gate — and where it is
enforced. Prefer both: the assert as a should-never-fire
guard, the invariant as the spec law. This does **not**
replace C-01's fix (a pre-insert gate or pending-inclusive
fullness); it makes any future violation of C-01's invariant
visible instead of silent. **Do this first among the latent
items: it is two lines and it changes the failure mode of
every other item in this section from silent to loud.**

### C-06 — MEDIUM, latent (V-12): Assertion A checks liveness, not identity — a live-but-wrong row passes every check

**Files:** `bpred_unit_v2_cl.py:4420-4428` (non-`None`
`bb_idx` asserted, producer validity), `:4472-4478`
(reachability counted as violation), `:4377` (`_do_update`:
looks the row up and checks it is valid, not that it belongs
to the committer). BAC §0.1 states "Assertion A must be
ENFORCED, not assumed" and "both must hold" for the weak
form (named row still live) and the strong form (a commit
carries its row's *own* `bb_idx`).

**Mechanism.** Validity (non-`None`) *is* enforced at
producer and consumer, and reachability *is* checked. What
is enforced nowhere is identity: a live-but-wrong row — a
producer mis-stamp that names a different live row — passes
every check in BAC and BPU and then drives the catch-up
release against the wrong target. The consolidated review
refined R-D's wording on exactly this point: R-D said "only
the weak form is checked," which is accurate but incomplete;
the full picture is validity enforced, liveness checked,
identity assumed. That makes this a spec overclaim
("ENFORCED") plus a latent correctness hole *if* the producer
ever mis-stamps, not a demonstrated bug in the shipped
producer (Commit refuses to emit an unstamped committing
head, `commit_cl.py`).

**Fix (either).** Downgrade §0.1's "ENFORCED" to "producer
obligation, verified by [the named producer check]," with
the weak-form check stated as what it is (a liveness check,
not an identity check); *or* add a real identity check
(e.g. the commit event carrying the stamped row's
epoch/owner, or a debug-only cross-check against the ROB
entry's stamp). Do not leave "both must hold" next to a
predicate that can only test one of them. **Test:** a
producer mis-stamp naming a different live row (currently
uncovered).

## 3. Code behaviour confirmed correct — do not "fix" to match the spec

### C-07 — V-11: corrective payload is not forwarded verbatim (code right, spec sentence wrong)

**Files:** `bac_v2_cl.py:952` (commit leg hardcodes
`bpu_squash_is_call=False`), `:1036` (decode leg forwards
the real value), `:940` (commit leg uses `commit_info.pc`
as target), `:102-110` (`_size_bytes_to_enum`: 4 → 1,
anything else → 0). **Re-verified 2026-10-28.**

BAC §1.5 lists the corrective payload as "forwarded verbatim
to `squash_req`", including `bc_is_call` and `bc_inst_size`.
`BcMispredictInst` carries `{seqnum, tid, pc, branch_type,
is_uncond, size}` — no `is_call`, no `target`. For
commit-origin correctives, call-ness reaches the BPU only via
`branch_type` (if the producer populates
`CallDirect`/`CallIndirect` there). For size, Commit's
`bc_misp_inst_size` is a raw byte count (2 or 4) while the
BPU's `squash_inst_size` is the 0/1 enum; the conversion
helper's comment records that passing 4 through unconverted
previously masked a 4-byte branch to 0 and put it in the
wrong window slot. **No code change.** The spec fix is to
drop `bc_is_call` from the §1.5 table and `BPUSquashReq`
(or extend the carrier), state how call-ness is recovered
via `branch_type`, and state the units at each port (bytes
on the commit bundle, enum on the squash request). **Dormant
risk to record, not to fix in code:** today the BTB install
is armed by the resolve event, which carries its own
`is_call`, so the hardcoded False is dormant — but a future
consumer of the squash payload would train a mispredicted
call as a non-call. That consumer must be told, which is why
this item is in a code-issues file at all.

### C-08 — V-20 (BPU side) + the guard tool: code is key-based, spec text and guard are start-based

**Files:** `bpred_unit_v2_cl.py:1749-1770` (`_member_ft_off`,
key-based, I-D guard on the key); BPU §3.4 step 2 (start
form `ft_off = (Z.pc − R.ft_wbase) >> 1`); BAC §4.2 attach
row (start form, spec side); `test_spec_last2byte_keying.py`
(`FORBIDDEN` list matching the literal phrase
`"(PC - WINDOW_BASE) >> 1"` after whitespace-run
collapsing only).

BAC §0.2 claims the guard "scans this file plus its two
dependents so a start-slot formulation cannot re-enter
silently." It cannot, as written: the guard misses the BAC
§4.2 row because the unspaced form normalizes to
`(PC-WINDOW_BASE)>>1`, which does not contain the spaced
forbidden phrase, and misses BPU §3.4-2 because the variable
names differ (`Z.PC`/`R.FT_WBASE` vs `PC`/`WINDOW_BASE`).
The re-entry the guard exists to prevent has already
happened in the one section BAC §0 cites by number. **The
code fix here is to the guard tool, not to the predictor:**
generalise `FORBIDDEN` to a shape (variable-agnostic,
whitespace-free — strip all whitespace in `_norm`, match
`pc − wbase >> 1` regardless of names) and confirm the guard
fails on the old text. The spec fix (rewrite both rows in
key form) is spec-side and is tracked in the BAC/BPU spec
passes, not here. The BPU code itself is correct and must
not be "fixed" toward the start form.

### C-09 — V-17 (model side): associative queries are list walks in the CL — acceptable in the model, not a hardware form

**Files:** `ftq_cl.py:601-639` (`bb_idx_covering_pc`, serial
walk over 8 FTQ entries, range compare `start_pc ≤ pc <
end_pc`); `bac_v2_cl.py:444` (`hist_is_reachable`, list walk,
run on every resolve and every squash anchor via
`_anchor_or_fail`); `storage_manager_cl.py:420-437`
(`hist_is_reachable` implementation, debug-only comment).

Neither walk is a defect in a CL model. The code issue is
only that the walks must not be copied into RTL as-is: the
covering query is a small 8-entry range compare (fine as
hardware, and now declared in BAC §1.3/§1.6 under V-07), while
`hist_is_reachable`'s hardware form is an O(1) head/tail
range check *if* the hist pool is an ordered ring (BAC §0.1's
age-order claim) — or a large CAM over a 192-row arena if it
is not. As an assertion it costs nothing in RTL (SVA-only);
the model uses it as an assertion everywhere except the
(now-removed) oldest-fallback selector, where it was
functional. **No code change;** the spec must freeze the
form (assertion-only vs. declared unit) so an RTL implementer
does not have to guess. Recorded here because it is the one
place where "the CL does it this way" is actively misleading
about hardware cost.

## 4. Hygiene and comment rot

### C-10 — V-26: one real code item (unused parameter); the other two V-26 items are spec-side

**File:** `bac_v2_cl.py:113` (`_slots_bitmap(recs, n,
min_inst_size)`), `:1317` (only caller, passes
`MIN_INST_SIZE`). **Re-verified 2026-10-28.** The parameter
is never used — the mask is `1 << recs[j].offset` — and a
dead parameter on a bitmap function is exactly the kind of
thing a later editor will "fix" by using it wrongly. Drop
it or use it. The other two V-26 items are spec text, not
code, and are tracked in the spec passes: BAC §1.5's
`bc_commit_pc` (no such field in `bac_ctrl_ifc.py`; the code
reads `commit_info.pc` at `:940, 986, 991`, and the bus's
`bc_committed_pc` is a different, unread field — see V-06)
and BAC §1.1's `/2` print (the code already uses
`// MIN_INST_SIZE`, `:776, 1290`).

### C-11 — V-21 code-side items: what is fixed, what is still stale (re-verified 2026-10-28)

- **FIXED (uncommitted, 2026-10-28):** the BAC P1 commit-leg
  comment (`bac_v2_cl.py:~906`) and P3a leg comment
  (`:~1005`) no longer claim an FTQ-oldest fallback (they
  now state latch→fail / stamp→covering→fail); the FTQ
  `bb_idx_covering_pc` docstring (`ftq_cl.py:608`) no
  longer claims a fallback to `get_oldest_bpu_anchor`; the
  `bpu_squash_ifc.py` interface doc no longer teaches
  type-0 as `ftq_anchor_idx`.
- **STILL STALE (fix with the spec pass, because the next
  reader will trust them over the spec):**
  - `ftq_cl.py:543-575`, `get_oldest_bpu_anchor` docstring:
    still says, in present tense, "2026-09-23 (user ruling /
    F-73): this IS the type-0 resteer's squash anchor." That
    ruling is superseded by the V-07 alignment (no BAC
    caller, fail instead of oldest). This is the most
    dangerous remaining stale comment in the tree: it
    teaches the exact rule V-07 retired, in the function
    that implements it.
  - `bac_v2_cl.py:500-503`, `_decode_type0_anchor`
    docstring: lists rung "2." twice (numbering rot; the
    cascade itself is correct).
  - `bac_v2_cl.py:553-560`, `_buffer_retry` docstring:
    "The redirect is applied IMMEDIATELY, and the status
    does NOT hold" — false; the code sets `Squashing` and
    P8 gates on the empty slot, and the spec says the hold
    is load-bearing. (Also listed under C-02; it is the
    same item's documentation half.)
  - `bac_v2_cl.py:42` + `:307, 1398, 1562, 1598`:
    `BACTickResp` is imported and `_next_status_change` /
    `_next_activity` are maintained, but no response object
    is ever assembled or returned. Dead code, no
    behavioural impact; remove or use.
  - `bac_v2_cl.py:1392`: the `_num_taken` situation has
    moved since the consolidated review — there is now no
    `_num_taken` variable in the file at all, only a comment
    explaining it as a per-tick local wire (structurally
    0..1 because 1 FT/cycle implies ≤1 taken terminal).
    The BAC §2.1 row listing it as state is therefore the
    stale side now, not the code; align the spec row with
    the comment's account (or delete the row).
- **Code behaviour confirmed, spec wording wrong (not a
  code fix):** `ftq_squash(tid)` is described in BAC §1.2
  as "flush ≥ `squash_pc`'s FT", but the interface takes
  no pc and the FTQ implements a full per-tid clear
  (`ftq_cl.py:899-916` → `sm_clear(tid)`). A full clear is
  the correct behaviour on a redirect — every queued FT is
  a future fetch target that the redirect discards — so the
  partial-flush phrasing is the defect, and it would mislead
  an RTL implementer into building a range flush. Fix the
  spec sentence, not the clear. Related protocol note: BAC
  calls `ftq_squash`/`ftq_reset_state` without consulting
  `rdy()`; benign today (the pending bit is idempotent)
  but the same unchecked-call pattern §2 polices elsewhere.
- **Spec-side only, not repeated:** `stalls_drain`,
  `bpu_history_valid` note, `train_*` payload bracket,
  `bpu_drain_complete` arity, untabulated parameters,
  dangling cross-references, malformed tables, §4.4 latency
  table, §0.2(6)–(7) history-as-normative-text, and the
  record-ordering law (the CL provides ascending-offset
  records, `btb_bank_v2_cl.py:777-787`, but no spec states
  it). All are tracked in the spec passes.

## 5. Fix priority order

1. **C-01** — the blocker. Pre-insert gate or
   pending-inclusive fullness, plus the real-FTQ test. Do
   not sign off L2 until this lands.
2. **C-05** — two asserts, before anything else latent. It
   changes every other latent failure from silent to loud
   and costs nothing.
3. **C-02** — program-order precedence in the squash merge,
   plus the `_buffer_retry` docstring correction. Test
   with cross-cycle pending squash + commit arrival.
4. **C-03** — clear the pending squash in `clear_states`,
   `set_pc`, and deactivate. Test with
   reset-with-pending-squash.
5. **C-04** — `rdy()` check + raise on `update_req`, or the
   stated-and-asserted invariant. Test with update
   backpressure.
6. **C-06** — downgrade "ENFORCED" or add the identity
   check. This is a spec-or-code decision, not just a code
   edit; do not leave "both must hold" next to a predicate
   that tests one.
7. **§3 items** — no code changes; make sure the spec
   passes do not "fix" C-07/C-08/C-09's code toward the
   wrong spec text, and fix the guard tool (C-08) in the
   same pass as the spec rows it guards.
8. **§4 items** — one hygiene pass: drop the unused
   parameter (C-10), fix the four stale comments (C-11),
   remove or use `BACTickResp`, align the `_num_taken`
   spec row, fix the `ftq_squash` spec sentence.

## 6. What was deliberately excluded, and why

- **Spec-only findings** (V-02, V-03, V-04, V-05, V-06, V-07,
  V-13, V-14, V-15, V-18, V-19, V-23, V-24, and the spec halves
  of V-11, V-12, V-17, V-20, V-21, V-26): tracked in the BAC
  and BPU spec passes. Several are already fixed in the
  working tree (V-02, V-03, V-04, V-05, V-06, V-07, V-24, BPU
  §1.4); the rest are bucket-1 and big-job spec work and are
  not code issues.
- **V-22 (test-only):** not a code defect, but its coverage
  list is the test list for §§1–2 — real-FTQ full (C-01),
  cross-cycle pending squash precedence (C-02),
  reset-with-pending-squash (C-03), update backpressure
  (C-04), producer mis-stamp identity (C-06). A code fix
  without its V-22 test is not a fix.
- **Refuted claims (R-1…R-10):** excluded as claims, with
  two exceptions already folded in above — R-8 refines C-02
  (age argument is partial) and R-4 is the reason C-02's
  rescue argument fails; R-5/R-10 ("transport conforms /
  internally consistent") are overturned by C-01 and must
  not be cited as evidence that the transport is sound.
- **TAGE:** not a code issue — there is no TAGE code. The
  TAGE proposal is reviewed separately
  (`bpu-l2-tage-spec-review-2026-10-28.md`); its findings
  T-01…T-10 are spec gaps for a future implementation, not
  defects in shipped code.
- **Hardware-friendliness (§5 of the consolidated review):**
  mostly a spec/RTL concern (CAM sizes, stage balance). The
  one item with a code face, C-09, is included above; the
  rest belongs to the spec passes and to RTL, not to this
  file.

## 7. Sources

- Validated consolidated review, §§3 (V-01, V-08, V-09, V-10,
  V-11, V-12, V-16, V-17, V-20, V-21, V-25, V-26), §4 (R-4, R-8),
  §7 (fix list) — the sole source for verdicts; nothing here
  is a new finding, only a re-organisation of validated ones
  with two verification updates (C-11's fixed/stale split and
  the `_num_taken` note).
- CL sources re-checked 2026-10-28: `bac_v2_cl.py`
  (`_consume_finalized`, `_buffer_retry`, `clear_states`,
  `set_pc`, deactivate leg, `update_req`, `ftq_insert` sites,
  `_slots_bitmap`, `_decode_type0_anchor`, `_do_update`
  via `bpred_unit_v2_cl.py`), `ftq_cl.py` (`bac_to_ftq_rdy`,
  `is_full`, drain, `get_oldest_bpu_anchor`,
  `bb_idx_covering_pc`, squash/clear), `bpred_unit_v2_cl.py`
  (`_buffer_update`, `_update_rdy`, `_pending_squash` drain,
  `_member_ft_off`, `_do_update`), `storage_manager_cl.py`
  (`hist_is_reachable`), `btb_bank_v2_cl.py`
  (`_read_offsets_of_num`).
- Method limit, carried from the consolidated review: the
  PyMTL3 submodule is empty in this checkout, so C-01's
  exact symptom (silent drop vs. `rdy` assertion) is still
  unverified and must be pinned by the real-FTQ test in §5
  step 1. No other item in this file depends on that
  submodule's internals.
