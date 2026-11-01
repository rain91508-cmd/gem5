# FTQ/Fetch CL model — consolidated code issues

**Date:** 2026-10-30
**Source:** the validated consolidated review
(`ftq-fetch-spec-cl-review-validated-consolidated-2026-10-28.md`,
24 findings VF-01…VF-24 plus open question VQ-01, consolidating
the pulled review A and the independent review B against spec, ADR
and CL), filtered to *code* issues only. Spec-text findings are not
repeated here except where a code item needs its spec counterpart
to be understood. Grill rulings G1–G10 (G10a–G10q), VQ-01 and the
post-apply follow-ups U1–U3 are all decided, and the corresponding
spec edits are applied in the working tree; this file records only
what the *code* still owes. It is the FTQ/Fetch counterpart of
`bac-v2-cl-code-issues-consolidated-2026-10-28.md` (C-01…C-11).
**Status of every behavioural item below: OPEN.** The working tree
at the time of writing carries spec edits and one CL comment (the
G8 TEST-ONLY comment on FTQ's `insert` port, `ftq_cl.py` +8 lines)
— no behavioural CL code has been fixed yet, and nothing in this
file is committed. Per-thread Fetch line numbers were re-checked
against the current tree for the items below; FTQ line numbers are
as in the validated review, shifted by the +8 G8 comment where they
fall after it.

## How to read this file

The validated review's code findings fall into five very different
buckets, and mixing them up is how a fix list gets either inflated
or under-scoped:

- **§1 — confirmed functional defects.** Two items. F-01 is live
  in the single-thread configuration and blocks sign-off; F-02 is
  a slow capacity leak, not a crash, but it is reachable in the
  composed model today.
- **§2 — latent / conditional defects.** Three items. None is
  reachable in the composed model at the default `MaxThreads = 1`
  with the current wiring, and all three become reachable under
  exactly the conditions the spec's own multi-thread or
  multi-producer rules contemplate. "Latent" is not "harmless" —
  it is "the invariant that protects you is nowhere stated or
  asserted."
- **§3 — code behaviour that is correct, spec was wrong.** Three
  items. These are *not* code fixes. The spec edits of
  2026-10-30 already aligned the spec to the CL on all three, and
  they are in this file so a code reader does not "fix" correct
  code to match a superseded spec sentence.
- **§4 — grill-decided deletions and cleanups.** Five items.
  These are not defects — the code they remove is dead, orphaned,
  or superseded — but they are code edits with test impact, so
  they are listed as work, not as hygiene.
- **§5 — hygiene and comment rot.** Documentation-only items.
  No behavioural impact, but several point in the dangerous
  direction (a reader trusting them will reintroduce a retired
  law, which is how the oldest-anchor confusion survived).

A cross-cutting theme runs through §§1–2 and is worth stating
once: **the model drops things silently where it should count
them.** F-02 leaks a ledger slot with no counter, F-03 drops a
refused insert with no counter or error, and F-05 loses a pop
with no counter. Every one of these would be a loud failure
instead of a slow divergence if the drop site counted. The
cheapest hardening in this whole file is a counter at each of
the three drop sites; none of the three counters fixes its item,
but all three turn a silent divergence into a diagnosable one.

## 1. Confirmed functional defects

### F-01 — BLOCKER (VF-01): IALIGN misaligned-fetch fault does not seal the assembly (D17 violated)

**Files:** `per_thread_fetch_cl.py:_fetch` IALIGN arm (~1526,
`(current_pc & 3) == 2 and pt_misa_c == 0`); the surfaced-fault
arm (~1574) and the deferred-delivery arm (~1429) for contrast.
Fetch §3.9 / ADR-0052 D17 (spec side now states the law; the CL
does not implement it on this arm).

**Mechanism.** D17: the cycle surfacing a fault DynInst seals the
thread; only a squash un-seals. The IALIGN arm builds the fault
DynInst, advances the pointer by 4, and breaks — with no
`_pending_assembly_sealed = True` and no `TrapPending`. The
surfaced and deferred-delivery arms both set the seal, so this
arm is the odd one out, not a design choice. A 2-mod-4 PC + 4
lands on another 2-mod-4 PC, so absent a squash the walk emits
one fault DynInst per cycle, each advancing the pointer past
another misaligned address, instead of stopping at the first
fault as D17 requires.

**Fix:** seal + `TrapPending` in the IALIGN arm of the CL, as
the validated review states. No grill decision is needed and
none is outstanding: this is a code-primary fix, and it is the
single HIGH blocker for the FTQ/Fetch verdict. Do not fold it
into a spec batch — it is a behavioural change with test
impact (any test that counts fault DynInsts per cycle on a
misaligned stream will change its count, correctly).

### F-02 — MEDIUM (VF-02): `abandon_unsent_icache_entry` off-by-one leaks the top ledger slot

**Files:** `per_thread_fetch_cl.py:abandon_unsent_icache_entry`
(def at :2948; guard a few lines below, `idx >=
_cfg_num_icache_entries` in the validated review's reading).

**Mechanism.** Valid ledger indices are `1..entries` (free list
`1→…→8→0`; `_icache_buf_write_response` uses `>`). The abandon
guard uses `>=`, so a held request at the top slot (slot 8),
squashed before send, is never freed. The I-cache linked-buffer
capacity silently drops 8→7 and stays there until
`reset_stage`. This is not a crash and not a wrong-bytes defect
— it is a slow capacity leak on a path (squash of an unsent
request) that the composed model does reach.

**Fix:** `>` not `>=`, plus a top-slot pin in the tests (a
squash-before-send at slot 8, asserting the slot returns to
the free list). One character plus a test; no spec change, no
grill decision outstanding.

## 2. Latent / conditional defects

### F-03 — MEDIUM, conditional (VF-10, silent-drop part): refused FTQ insert dropped with no counter or error

**Files:** `ftq_cl.py` `insert_method` / `bac_to_ftq_method`
and the single `up_ftq_sm` apply pass; `bac_v2_cl.py:355`
(the only composed wiring, `bac_to_ftq`).

**Mechanism.** Each port's `rdy` blocks when either pending
slot is set, but a pending insert that reaches the apply phase
while `sm_push_back` returns INVALID is skipped with no
counter and no error. In the composed model today only
`bac_to_ftq` is wired, BAC gates prediction on `ftq_full`, and
at `MaxThreads = 1` with SM depth == FTQSize the global
`rdy` gate coincides with the per-thread full gate — so the
drop is not reachable in the default configuration. It becomes
reachable the moment a second producer is wired (the plain
`insert` port exists and is documented test-only for exactly
this reason, G8), or the SM depth and FTQSize diverge, or a
second thread contends for the global gate. The G8 spec
documentation (arbiter priority, refused-insert behaviour) now
states the behaviour; it does not remove the silent drop.

**Fix (when, not whether):** a refused-insert counter at the
drop site, and — if a second producer is ever wired in
composition — a per-thread full gate replacing the global SM
gate. Until then, the counter alone is the honest fix: it
converts a future silent FT loss into a visible one. Do not
"fix" this by deleting the plain `insert` port: G8 ruled
against dropping it (133 test call sites, no non-test caller).

### F-04 — MEDIUM, conditional on SMT (VF-11): I-cache response broadcast by per-thread index

**Files:** `fetch_cl.py:icache_resp_method` (copies one
response into every thread's pending buffer); every thread's
ledger searched by `txn_id`, which is the per-thread index
(G10i: index-is-`txn_id` is normative).

**Mechanism.** The response interface carries no tid field, so
one response is broadcast to all threads and each thread's
ledger is searched by its own index. Once `MaxThreads > 1`, a
foreign response can match a same-numbered local entry,
staging foreign bytes (or a foreign fault) under the local
stamp. Partly interface-forced: fixing it properly means a
tid on the response interface, not just a guard. Latent at the
default `MaxThreads = 1`.

**Status:** deferred by G7, not forgotten. The validated scope
is single-thread (`MaxThreads = 1`), declared in `status.md`,
and multi-thread is a TODO there. This item is part of that
TODO, together with F-05 and the global-vs-per-thread full
gate in F-03. Do not implement a partial guard (e.g. matching
on more than the index without a tid) that would look like an
SMT fix while leaving the broadcast in place.

### F-05 — MEDIUM, conditional on SMT, statically read (VF-12): SMT pop-buffer loss

**Files:** `per_thread_fetch_cl.py:_load_stage_at` (raises
`pt_ftq_pop_req` per thread); `fetch_cl.py:up_dispatch` Step 7
(dispatches pops in a loop against FTQ's one-slot pop buffer)
and Step 1 of the next `up_dispatch` (unconditionally clears
`_pending_ftq_pop_req`).

**Mechanism.** Two threads filling in one cycle can raise two
pops against a one-slot buffer; the next dispatch cycle
clears the pending request unconditionally, so the second pop
is lost silently (no counter). Same shape as F-03: a
single-slot buffer with an unconditional clear. Validated
conditionally — statically read from the dispatch code, not
run-proven, and unobservable at `MaxThreads = 1` since only
one thread can fill per cycle.

**Status:** deferred by G7 with F-04, as part of the
multi-thread TODO in `status.md`. The fix, when SMT is
claimed, is per-thread pop buffering or explicit pop
arbitration — not a wider buffer with the same unconditional
clear.

## 3. Code behaviour that is correct, spec was wrong (NOT code fixes)

All three items below were resolved by the 2026-10-30 spec
apply pass, which aligned the spec to the CL. They are listed
so a code reader does not "fix" correct code to match the
pre-pass spec text.

### F-06 — VF-15 code part, as ruled by G10a / G10b / G10p: seqnum point, tick value, data gate, SMT policy

**What the CL does (and the spec now says):** `hasEnoughData`
is not implemented — the walk self-guards via `_ensure_ab0`,
predecode, and the straddle wait, and §3.11 is tick
eligibility while §3.3 is walk selection (G10a). Sequence
numbers are assigned at drain to Decode from a counter
starting at 1; `buildInst` carries 0 as a placeholder (G10b).
`fd_inst_fetch_tick` is carried at 0 / unpopulated and
Decode forwards the 0 (G10b). Only the RoundRobin SMT policy
exists, in fixed list order with one turn per thread per
cycle and no cross-cycle rotation; IQCount/LSQCount are future
(G10p).

**Do not change:** do not move seqnum assignment to
`buildInst`, do not populate `fd_inst_fetch_tick` from a
counter the CL does not have, do not add a `hasEnoughData`
gate to the walk, and do not implement IQCount/LSQCount or
true rotation as part of any FTQ/Fetch fix batch — the last
two belong to the G7 multi-thread TODO, not to this list.

### F-07 — VF-10 arbiter and refusal behaviour, as ruled by G8: plain insert is test-only

**What the CL does (and the spec now says, FTQ §4.1a):**
plain `insert` first, `bac_to_ftq` second in one apply pass;
`rdy` is false while either pending slot is occupied or the
SM is globally full; a buffered-while-not-ready request is
silently dropped if Invalid, squashed/reset, or SM-filled,
and there is no counter, error, or retry. That behaviour is
the contract for the port, not a defect to repair by
buffering — the only composed producer is `bac_to_ftq`, and
the port's 133 call sites are all tests.

**Do not change:** do not wire a second producer to plain
`insert` in composition, and do not add retry buffering to
the port without revisiting G8. The counter in F-03 is the
approved hardening; it observes the behaviour, it does not
alter the arbiter.

### F-08 — Parked-fault seal without TrapPending, as ruled by G10d / G10q: not the VF-01 defect

**What the CL does (and the spec now says, Fetch §3.9):** a
parked (deferred) fault delivery seals the assembly but sets
no `TrapPending` status; `TrapPending` is set only when the
fault DynInst is *surfaced*. A surfaced fault takes the full
latched stage stamp; a parked fault takes the delivery-time
AB0 stamp with terminal-ness forced inert.

**Do not confuse with F-01:** F-01 is the *surfaced* IALIGN
fault missing both the seal and `TrapPending`. Adding
`TrapPending` to parked delivery would not fix F-01 and
would contradict the G10d ruling. The undecided question
touching this area — whether Decode exempts fault DynInsts
from its control-miss check — was explicitly left out of
G10d (Decode was out of scope) and is not a code item here.

## 4. Grill-decided deletions and cleanups (code work, not defects)

### F-09 — G6: squash-flush record getter (interface, not behaviour)

**Files:** `ftq_cl.py` (`_state_sq_flush_bits` / `_seq`,
currently read directly by BPU v2 CL at
`bpred_unit_v2_cl.py:4806` and neighbours); FTQ §4.4a states
the function contract (trigger, payload, width, consumer,
skip rule).

**Work:** add the getter the spec now contracts, and move
the BPU reader onto it. Behaviour must not change: the
getter returns exactly what the direct read returns today
(distinct-`bb_idx` bitmask + per-tid sequence, overwritten
per squash, `bb_idx is None` sets no bit, no record on
`reset_state`). The spec statement is applied; this CL edit
is the outstanding half of G6. Documenting the direct read
as the interface was rejected, so leaving the direct read in
place is leaving G6 half-done, not a stable state.

### F-10 — G10f: delete `ftq_anchor_idx` / `get_oldest_bpu_anchor` (spec + CL + tests)

**Files:** `ftq_cl.py:551` (`get_oldest_bpu_anchor_method`,
unwired `CalleeIfcCL`, port definition nearby); FTQ
`spec_alignment` tests that call it. The spec side is done
(§1.6, §4.8 stub, §5.4 row, §1.5 row deleted in the apply
pass).

**Work:** delete the callee and its port, and delete or
rewrite the FTQ tests that call it. Verified before the
ruling: no model caller exists anywhere (no `//=` wiring,
no BAC/BPU/Fetch/FrontEnd/testbench caller; BAC's
`_decode_type0_anchor` cascades stamped latch →
`ftq_bb_idx_covering` → fail). The BACV2 test asserting
`ftq_get_oldest_bpu_anchor` does *not* exist on the BAC dut
is a guard, not a caller — keep it, or keep its intent, so
the port cannot silently return. The method's own docstring
(still claiming in present tense that this "IS the type-0
resteer's squash anchor") goes with the method; see also
F-14.

### F-11 — G10c: retire `NoGoodAddr` (enum value + hook)

**Files:** `per_thread_fetch_cl.py:216` (enum value 12),
`:3389` (`_is_valid_paddr`, no caller, defaults to always
`True`, citing §5.2 which is actually the I-cache miss flow).

**Work:** delete the enum value and the hook. The spec side
is done (Fetch §6.2/§6.3/§6.4 marked DELETED). This is a
pure deletion: no behaviour changes, since nothing calls the
hook and nothing can produce the state. Check the enum's
numbering on deletion — if other states are numbered around
12, renumber or leave a hole deliberately, and say which in
the commit message; do not silently shift a wire width.

### F-12 — G10m: delete all three dead controls

**Files:**
1. `per_thread_fetch_cl.py:612` (`_pending_predicted_branch`,
   only ever set to `False`), walk check at :1670, setter
   `set_predicted_branch` at :3176 (no caller anywhere in
   the model). The FT terminal law already ends the walk at
   a taken exit; the flag guards nothing.
2. The vacuous `pt_icache_req_valid` veto in
   `_request_next_ft` (:2243). `_pending_resp` is freshly
   built each tick with the flag `False`, and the requester
   runs once per tick, so the flag can only be `False` when
   read. The real guards are the blocked-port veto (G10k)
   and FetchCL's slot assert.
3. `storage_manager_cl.py:1609–1624`
   (`find_oldest_bpu_anchor`, `CalleeIfcCL` with no caller
   in the model). With F-10 it is the last orphan of the
   deleted oldest-anchor family; its docstring repeats the
   deleted inheritance rule (non-branch entries inheriting
   the most recent branch entry's `bb_idx`), whereas v2
   stamps each FT entry with its own row.

**Work:** delete all three. Keeping any of them documented
as unused was rejected. The Fetch spec side is done (the
`predictedBranch` row in §3.3 is deleted; the other two had
no Fetch-spec mentions to remove).

### F-13 — G10i: delete the dead `txn_id` counter fields

**Files:** `per_thread_fetch_cl.py:457,814,961`
(`_state_next_txn_id`, `_pending_next_next_txn_id` — reset
and latched only, never incremented; comments at :2977 and
:3016 in the validated review's reading call them unused).

**Work:** delete the fields and their latch lines. The
normative law is index-is-`txn_id` (allocation returns the
slot index, responses match via
`_icache_buf_find_by_txn_id`), with no-free-while-outstanding
as the safety law (G10i, spec side applied). This is a pure
deletion with one caveat worth stating in the commit: the
model relies on no-free-while-outstanding, since a late
response after slot reuse would write the new target's
bytes. Deleting the dead counter does not weaken that
reliance, but it removes the one field a reader might
mistake for a guard against it.

## 5. Hygiene and comment rot (VF-22, documentation-only)

No behavioural impact, but in a spec-first project these are
the trap the project's `IMPORTANT.md` warns about: a reader
trusting them will reintroduce a retired law.

- **`ftq_cl.py:get_oldest_bpu_anchor` docstring** — still
  asserts the retired type-0 resteer squash-anchor law in
  present tense, against the file's own header (which
  correctly says the role is retired) and against FTQ §4.8.
  Goes away with F-10; if F-10 slips, fix the docstring
  first, since it is the most dangerous stale comment in
  this list.
- **FTQCL "HW encoding: Invalid=0, Valid=1, Locked=2"**
  comment — `Locked` is deleted; the encoding is two states.
- **FTQCL head-register references** — the register does not
  exist (deleted, D13 ruling 1); any comment describing a
  head register, a 1-cycle SRAM read bubble, or a
  `read_head` port describes deleted machinery.
- **`fetch_cl.py:up_dispatch` Step 7 comment** — still says
  "Pop FTQ head entry after consuming its fetch target
  range"; the pop is at the fill now (D13 ruling 3).
- **`set_predicted_branch` docstring** — falsely claims BAC
  calls it; no caller exists (see F-12 item 1). Goes away
  with F-12.
- **`fd_inst_fetch_tick` "Set by FetchCL" comment**
  (`per_thread_fetch_cl.py`, build site) — nothing in either
  Fetch file ever sets it; the field is carried at 0
  (G10b). Fix the comment to say so, or delete it.
- **Resolved by the spec pass, not listed as stale:**
  `fetch_cl.py`'s "Starts at 1 per spec" comment on the
  seqnum counter contradicted the old §6.5 reset table
  (`instSeqNum = 0`); the spec table now reads 1 (G10b), so
  the comment is correct as it stands.

## What is deliberately NOT in this file

- **Spec-primary findings** (VF-03–VF-09, VF-13–VF-14,
  VF-16–VF-21, VF-23, and the VF-24 wording tail): all ruled
  and, where they were spec text, applied in the 2026-10-30
  spec pass. VF-06 (drain stall) needs no code item — the
  mechanism was deleted from the CL on 2026-10-01 and the
  spec now marks it DELETED (G5, U1).
- **The G7 multi-thread TODO as a whole:** F-03 (global gate
  part), F-04 and F-05 are its code items; the TODO itself
  (single-thread validated scope, multi-thread deferred)
  lives in `status.md` and is not re-litigated here.
- **Decode's fault-DynInst exemption:** explicitly undecided
  in G10d (Decode out of scope). It is not a code item until
  it is ruled.
- **VQ-01:** resolved by ruling (mid-window straddle
  unreachable, base check kept as a defensive guard). No
  code change, no code item.

## Fix order (recommended, not a schedule)

1. **F-01** — the blocker, alone. It changes fault-stream
   behaviour and its tests; land it separately so its test
   deltas are readable.
2. **F-02** — one character plus a top-slot pin. Small
   enough to ride with F-01's tests or land on its own;
   never silently inside a larger batch.
3. **F-09, F-10** — interface and deletion work with test
   impact; land together or separately, but keep their test
   deltas separate from F-01's.
4. **F-11, F-12, F-13, §5** — pure deletions and comment
   refreshes. One cleanup batch is fine; it must not contain
   any behavioural change, so that a behavioural regression
   can never hide in it.
5. **F-03 counter, F-04, F-05** — only with the G7
   multi-thread work, or (for the F-03 counter alone) as
   hardening at any time. The counter does not fix F-03;
   it makes F-03 visible.

*Extracted 2026-10-30 from the validated consolidated review
against spec, ADR and CL sources as listed there; code items
were checked against the current tree for the locations cited
above. Nothing in this file is committed.*
