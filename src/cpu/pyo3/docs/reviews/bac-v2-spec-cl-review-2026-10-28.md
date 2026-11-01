# BAC v2 spec / CL — consolidated independent review

**Date:** 2026-10-28
**Scope:** BAC-CL v2 only, as a spec and as a CL model.
**Primary documents reviewed, in full:**

- `src/cpu/pyo3/docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (834 lines)
- `src/cpu/pyo3/pymtl3/o3/bac_v2_cl.py` (1,673 lines)
- `src/cpu/pyo3/pymtl3/o3/interfaces/bac_ctrl_ifc.py`,
  `bpu_predict_ifc_v2.py`, `bpu_btb_ifc_v2.py`, `bpu_squash_ifc.py`,
  `bpu_update_ifc.py`, `backward_ctrl_ifc.py` (interface shapes only)

**Companion documents used only where the BAC spec itself delegates to them:**

- `src/cpu/pyo3/docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md`
  (§0, §1.1, §1.4, §1.6.2, §1.6.2a, §1.7, §1.8, §2.1–§2.2, §3.1, §3.3, §3.4,
  §3.8, §3.9, §4.1–§4.4, §6.1, §7.1)
- `src/cpu/pyo3/pymtl3/o3/bpred_unit_v2_cl.py` (only the BAC-facing ports,
  the demotion step, `_update_rdy` / `_squash_rdy`, and the TAGE rejection),
  `ftq_cl.py` (`is_full` / `is_ready` / `bb_idx_covering_pc`),
  `storage_manager_cl.py` (`is_reachable`), `frontend_cl.py`
  (the backward-bus forward), `params.py` (geometry knobs)
- BACV2 block-test names in `src/cpu/pyo3/pymtl3/o3-block-tests/BACV2/`
  (used to check coverage, not as evidence of correctness)

**Independence statement.** This review was written from the spec, the CL
code, the interfaces and the companion BPU sections listed above. No prior
review report was opened, quoted, or used as a source for any finding below.
Where a finding agrees with a well-known project decision (an ADR, a dated
ruling, a measured number already printed in the spec itself), the spec or
code location is cited, not another review.

**Tree reviewed:** branch `pycpu`, HEAD `3ad6afaffc`.
**Explicitly out of scope, as instructed:** the L2 TAGE *algorithm*
(BPU §1.6.2a) as an implementation. It is assessed here only where BAC
couples to it: configuration, latency, in-flight bound, and the fact that
it is not implemented. The multi-cycle *transport* (provisional / finalize /
retry, L1/L2 gshare or bimodal) **is** in scope, because BAC CL implements
it and BAC §4.6 purports to specify it.

**How to read the severities.**

- **Blocker:** the spec or the model cannot be signed off until this is
  fixed; a reader or implementer following the document as written will
  build the wrong thing, or a stated invariant has no enforcement.
- **High:** a real correctness, completeness, or hardware risk; fix before
  the spec is used as an RTL handoff.
- **Medium:** a spec/CL mismatch, an unproven safety argument, or a gap
  that needs a stated precondition, a test, or a spec sentence — not yet
  shown to break a run.
- **Low:** a cross-reference, wording, or comment error that misleads a
  reader but does not by itself change behaviour.

---

## 1. Verdict

**Do not sign this spec off as a complete, self-contained, hardware-ready
specification. Do not treat the CL model as a faithful implementation of
the spec as written, either.**

That is not a verdict that the design is wrong. The core that matters
most — the last-2-byte convention, one FT per cycle, the window read,
the key filter, the absolute member bitmap, the squash-retry rule, and
the anchor-validation rule — is coherent, and the CL implements that
core faithfully for the default one-cycle configuration (see §2). The
failures are concentrated in exactly the places a handoff reader cannot
afford them:

1. **The BAC spec is not self-contained for the configuration the CL
   actually ships.** Its §4.6 multi-cycle section is a delta table, not
   a specification. The state, ports, ordering, and census that the CL
   implements for L2 transport are absent from BAC §2, §1, and §3
   (§5 below).
2. **The spec contradicts itself, and contradicts the code, on the
   priority chain and on phase numbering** — the two things a new
   implementer must get exactly right (§3, findings S-1, S-2, C-1).
3. **A load-bearing invariant, Assertion A in its strong form, is
   stated as enforced but is only checked in its weak form** (§3,
   finding S-4). That is the single most important correctness gap in
   the document.
4. **The hardware story is asserted, not shown.** BAC itself uses no
   CAM, which is good, but the anchor-validation and FTQ-covering
   searches the spec mandates are list walks in the CL, the one-cycle
   combinational chain is asserted to "fit in P1" with no timing
   budget, and the batch-read count in the spec disagrees with the
   window-wide read the BPU spec now mandates (§6).

None of these requires redesigning BAC. Every one of them requires a
spec edit, a stated precondition, or a test — and in three cases
(C-3, C-5, C-6) a small code or interface change. The consolidated
fix list is in §8, in priority order.

---

## 2. What is good — verified conformance, not just absence of complaints

These were checked line by line against the code, not assumed from the
spec's own claims.

| Area | Spec | CL | Result |
|---|---|---|---|
| FT end, both sizes | §0.2(2): `window_base + 2*offset + 2`, no `inst_size` at the end site | `_generate_fetch_target`: `wbase + MIN_INST_SIZE * (recs[term].offset + 1)`; finalize-consume uses the record's `end_pc` the same way | **Match.** The 16-bit `c.j` / 32-bit `j` split cannot disagree at this site. |
| Key filter, equality case | §0.2(5), §7 A-1: filter by key, `l2b >= start_pc`, equality is a real member (straddler) | Filter: `wbase + MIN_INST_SIZE * r.offset >= start_pc` | **Match.** |
| Member bitmap | §1.1: absolute 2-byte slots, bit `i` = last-2-byte slot, bit-for-bit the row's `ft_bitmap` | `_slots_bitmap`: `mask \|= 1 << recs[j].offset` | **Match.** No conversion exists, as claimed. |
| One FT / cycle, insert order | §3.3: entry test → window read → predict → INSERT → advance → FTQFull check | `_generate_fetch_target` follows that order exactly, including the post-insert fullness check | **Match.** |
| hist_full reject | §4.5: emit nothing, hold `bacPC`, stay Running, retry unchanged | `presp is None or not presp.valid: return False`, no PC or status write | **Match** (with the `None` caveat in C-7). |
| Squash cancels prediction | §3.2: a P1/P3a squash sets Squashing, so P2's `Running` gate is false that cycle | `_squash` sets `_next_bacStatus = Squashing`; `up_tick` generates only while `Running` | **Match.** |
| Squash retry, never drop | §1.4 R9, §3.2: one winner per cycle, retried to completion, status holds while un-issued | `_state_pending_squash` register, `_retry_squash` in `up_tick` before the priority chain, P8 gated on the pending slot being empty | **Match in behaviour** (the `_buffer_retry` *comment* contradicts it — see C-3). |
| Anchor validation, no fallback | §1.3/§1.5, BPU §1.4: absent, negative, or unreachable anchor fails the run; no `cur_bb_idx`, no FTQ-oldest fallback | `_anchor_or_fail`, `_type0_anchor`, `_decode_type0_anchor` assert exactly that | **Match**, subject to the FTQ-covering exception in S-9 and the strong-form gap in S-4. |
| Resolve before corrective | §3.2 (ADR-0048): resolve validated and delivered before any leg that can truncate its row | `_check_signals_and_update` delivers `resolve` before P2 and P1; `resolve_req.rdy() == False` raises | **Match in code order** (the spec's priority list omits it — see C-1). |
| Target-less terminal demotion | §1.1 / §7 A-3: producer demotes a taken terminal with no target; `TAKEN + target 0` is forbidden | BPU `_predict_ft` step 4b demotes `terminal_idx` to −1 when `pred_target == 0`, so BAC never receives the forbidden pair in the one-cycle path | **Match, by delegation.** BAC itself does not re-check it (see C-8). |
| No BAC row state | §2.1: BAC carries `bb_idx` on inserts but maintains no row | No `_last_valid_bb_idx` equivalent; anchors are queried from the BPU each time | **Match** for the one-cycle configuration. It stops matching once §4.6 state is counted (S-2). |
| Over-cap truncation at default | §7 A-2: dead at `cfg_ft_max_branches = 16 = FT_SIZE/minInstSize` | Code asserts `n <= cfg_ft_max_branches` and states A-2 is deliberately not implemented | **Match at default; trap off default** (see S-7). |

The last-2-byte section (§0.2) is the strongest part of the document.
Its eight consequences are mutually consistent, and the code follows
them at every site the reviewer checked: keying, end-pc, bitmap, and
the straddler's slot-0 membership. The problems below are not in that
core; they are in the surrounding specification machinery — priority,
state, parameters, multi-cycle transport, and hardware claims — which
is precisely what an RTL handoff depends on.

---

## 3. Spec consistency, clarity, and self-containment

### S-1 — Blocker: three different phase/priority numberings for one tick

BAC §3.1 says the tick is:

```
P1  checkSignalsAndUpdate
P2  if Running: generateFetchTarget
```

BAC §4.1 says the phases inside cycle N are:

```
P0  checkSignalsAndUpdate
P1  generateFetchTarget
P2  @update_ff
```

`bac_v2_cl.py:up_tick` actually runs, in order:

```
P8  Squashing -> Running (auto, gated on pending empty)
P0a retry a back-pressured squash
P1  checkSignalsAndUpdate (P2-update, P1-commit-squash, P3a-decode-squash, P6/P7/P9/P10)
P0  (multi-cycle only) notify_ftq_full, at the top of the tick
P1.5 finalize-consume (multi-cycle only, gated on Running)
P1.6 retry-consume (multi-cycle only, NOT gated on Running)
P2  generateFetchTarget (gated on Running)
@update_ff
```

The P8/P0a/P1.5/P1.6 ordering is load-bearing in the multi-cycle
configuration — consume-before-retry is what moves `bacPC` onto the
retried window's start before the lookahead is rewound, and retry
before the priority chain is what gives a retained squash single
ownership — but none of it appears in BAC §3.1 or §4.1. A reader who
implements from BAC §3.1 alone will get the multi-cycle tick wrong,
and a reader who implements from §4.1 alone will miss the squash
retry entirely. The spec must contain **one** normative tick order,
with the multi-cycle legs in it, and the other two tables must be
deleted or made to reference it.

### S-2 — High: the §2.1 state table omits the state the CL actually owns

BAC §2.1 lists `bacPC`, `bacStatus`, `stalls_drain`, the deleted
resteer fields, `pending_squash`, `issued_tick`, and `_num_taken`.
It does not list any of the following, all of which exist in
`bac_v2_cl.py` and all of which are load-bearing in the multi-cycle
configuration:

- `lookaheadPC` — named in §4.6 ("BAC owns exactly one new view") but
  absent from §2.1;
- `windows_in_flight` and its bound;
- `consumed_record` and its object-identity law (never a payload
  field, never a seqnum — a rule stated only in a code comment);
- `ready_hold_cycles`, `retry_consumes`, `retry_superseded`,
  `void_tick`.

Conversely, `stalls_drain` is listed as a per-thread latch while §1.5
says the drain leg is deleted and "no producer sets `stalls_drain` in
any composed run". The code has no `stalls_drain` state at all; it has
a per-tick local, `serialize_after_tick`, derived from a *different*
signal, `bc_serialize_after_squash`. The state table is therefore
simultaneously incomplete for the shipped configuration and stale for
the deleted one. An RTL implementer cannot size registers from it.

### S-3 — High: dangling and wrong cross-references, in the normative path

These are not typos in footnotes; each one sends a reader to a section
that does not say what the sentence claims:

- **§8, resolve row:** "the model's only predictor-training site
  (§3.8)". There is no BAC §3.8. The resolve is BPU §1.7 / §3.8.
  The same error recurs in the code's resolve error message
  ("ADR-0048 §3.8"), which is at least a BPU reference, but the spec
  presents it as its own section.
- **§5.4, BTB-miss lifecycle:** "the RESOLVE event (§1.7 …)".
  BAC §1.7 is "Other ports". The resolve interface is BPU §1.7.
- **§2.1, `pending_squash`:** "like every other shadow (§2.2)".
  BAC §2.2 is "BPU structures visible to BAC", not a shadow-register
  convention. The shadow convention is a CL pattern, and if it is
  normative it needs its own statement.
- **§1.1, `ftq_end_pc`:** "over-cap truncation (§6 A-2)". A-2 is in
  §7; §6 is the FSM.
- **§1.5 / §3.6:** `bc_commit_bb_idx` is said to "walk/update (§3.6)".
  BAC §3.6 is a three-sentence trigger section: it fires
  `update_req{bb_idx}` and states that "the release decision … live[s]
  in BPU v2 §3.3". It describes no walk. The walk is BPU §3.3.
- **§3.2, resolve paragraph:** "an install may be abandoned (§3.5
  condition 6)". BAC §3.5 is `clearStates`. The condition-6 install
  rule, if it exists, is BPU §3.5's, and it is not identified as such.

A spec that claims, on page 1, "all rules it depends on are stated
here (or in the companion BPU v2 spec it names)" cannot afford this
density of misdirected citations in its normative sections. Each one
should be fixed to name the owning document and section, or the
rule should be restated in BAC.

### S-4 — Blocker: Assertion A, strong form, is stated as enforced and is not

BAC §0.1 is explicit, twice over:

> "Assertion A must be ENFORCED, not assumed."
> "Requirement 4 is the **strong** form — *a commit carries its row's
> own `bb_idx`* — so a weak-form pass alone does not satisfy
> requirement 4; both must hold."

The normative predicate given immediately afterwards is only the
**weak** form:

```
violation  <=>  not is_reachable(tid, ev.bb_idx)
```

and that is exactly what the code checks, in `_anchor_or_fail` and in
BPU `_do_update`: reachability from the hist head. Reachability proves
the named row is *live*; it does not prove it is *this commit's own
row*. A commit naming a live but wrong row — a younger row, or a row
belonging to a different instruction stream that happens to be live —
passes every check in BAC and BPU, and the §3.3 release rule then
frees every row older than it, on the authority of a proof
("a commit naming a newer row proves every older row is complete")
whose antecedent has not been established.

The spec's own text concedes the gap in the next paragraph
("a weak-form pass alone does not satisfy requirement 4") and then
never closes it: no port, no producer assertion, and no test is named
in BAC that checks own-row-ness at the BAC/BPU boundary. The BPU code
does assert that a commit carries *a* `bb_idx` (not `None`), which is
again the weak form's precondition, not the strong form. Either:

1. the strong form is enforced somewhere that must be cited
   (e.g. a named `commit_cl.py` assertion that the stamped row is the
   retiring instruction's own row, with a test that fires it on a
   constructed violation), or
2. the spec must downgrade §0.1 to state that BAC/BPU enforce
   reachability only, and that own-row-ness is a *producer*
   obligation whose violation is outside the BAC/BPU checkable
   surface — in which case the release rule's safety proof must be
   restated as conditional on that producer obligation, not as
   "ENFORCED".

As written, a handoff reader will believe the release rule is safe
because BAC checks it. It does not.

Related, smaller point: **Assertion B** ("the commit `bb_idx` is at
the head, except on the release cycle itself") is stated in BAC §0.1
but is not a check anywhere in BAC CL, and its exception ("the cycle
where the disagreement is observed") is not defined against the
multi-cycle release walk, where a release resumes over several
cycles from a retained latch `L`. The spec should either make B a
checked property with a precise cycle definition, or demote it to an
observation about the one-cycle walk.

### S-5 — Medium: §0.2(6)–(7) carry history and measurements as normative text

§0.2(6) is a good rule buried in a long historical narrative: the
deleted Fetch resteer leg, defect #108, task #116, the "one day on
the record" aside, and the claim that the Fetch leg "counted 0 on all
six programs". §0.2(7) then gives *two* measurements of the same
quantities (e.g. `straddle_emitted` 624 / 322 / 55, then "re-measured
on the 2026-10-25 tree: 626 / 26, 323 / 21, 55 / 34"), and states a
cost as "unmeasured, not saved".

A normative spec should state the rule, the cost model, and *one*
measurement with its tree and workload, and move the defect history
to a changelog or ADR. As written, a reader cannot tell which numbers
are the current claim, whether the "lost cycle" for a Decode Case 1
correction on a straddler is a measured cost or a worst-case bound,
or whether any counter in §9 exists to reproduce the measurement.
The rule itself (Fetch assembles from AB0/AB1 in the predecessor's
cycle; Decode Case 1 is the sole correction; the key-owning FT's
`bb_idx` is attached, never re-derived) is clear and is the part
that should survive the edit.

### S-6 — Medium: parameters the spec mentions but never tabulates

- **`max_releases_per_cycle`.** BAC §0.1(2) bounds the commit
  release walk by it and says the walk "resumes on later cycles".
  BAC §9 does not list it. BPU code defaults it to 1
  (`bpred_unit_v2_cl.py`, StorageManager construction), and BPU §3.3
  ends by saying "release is O(1) at the event; ≤1 release/cycle" —
  which contradicts the BAC §0.1 description of a *budgeted* walk
  unless the budget is in fact 1, in which case the "fell behind
  allocation" history in §0.1(2) (113 allocs vs 67+14 releases) is
  not actually fixed by the shipped value. The shipped value, the
  sizing argument that it is enough, and the resume rule must all be
  in BAC §9, or the release walk's throughput claim is uncheckable.
- **`BBRowDepth` / `BBRowIdxWidth`.** BAC §9 gives the width as
  `log2(BBRowDepth)` and says "depth from BPU sizing §7", but BPU §7
  does not give a single depth number in the sections BAC cites, and
  no BAC section states what happens when the depth is exceeded
  other than `hist_full` backpressure. For a hardware reader, pool
  depth *is* the sizing decision.
- **`FTQSize = 8`.** BAC §9 says "sizing relation as v1 §7" — but the
  spec also says "no v1 back-compat required" and does not restate
  the relation. With a 2-cycle enqueue-to-consumption latency, a
  2-cycle commit squash latency, and a 1-FT/cycle generation rate,
  8 entries may or may not hide the frontend pipeline; the spec
  gives no argument either way.
- **TAGE latency.** BAC §9 lists `L2Enable / predict_latency` as
  `false / 2`. BPU §1.6.2a and §7.1 require `predict_latency = 4`
  for TAGE. BAC §9 must list the TAGE row, or a configurator will
  set the BAC default (2) with TAGE and get a BPU rejection at
  construction — which is what the CL does today, correctly, but
  silently as far as BAC is concerned (see §5, finding L-3).

### S-7 — Medium: A-2 is "retained" in the spec and asserted away in the code

BAC §7 A-2 says the over-cap truncated FT "ends at last included
member's exclusive end", then immediately says it is "DEAD at the
default" and "do not implement or test the truncation path unless
the cap is lowered". BAC §3.3 nevertheless shows the truncation
slice (`recs[:cfg_ft_max_branches]`) and the truncated end-pc law,
and BAC §1.1 repeats the over-cap end-pc rule. The code resolves
the ambiguity by *asserting* (`assert n <= cfg_ft_max_branches`)
instead of truncating.

That means: at any configuration where the cap is lowered — the
only configuration where A-2 matters — the model does not truncate,
it fails. A retained-but-unimplemented law in a normative spec is
worse than a deleted law, because a configurator or RTL implementer
will implement the §3.3 snippet and diverge from the CL. Either
delete A-2 and the §3.3 truncation branches from the spec, or
implement truncation in the CL and test it at a lowered cap. Do not
leave it in both places in different states.

### S-8 — Medium: the BTB-miss lifecycle is not traceable from BAC alone

BAC §5.4 says a BTB-miss branch "retires marked ②" and that commit
"releases its row". Mark ② is never defined in BAC: §1.1 defines
mark ① (from `ftq_is_branch`), but ② appears only here, and the
marking itself is done by Fetch attach, not by BAC. A reader cannot
verify from BAC + BAC CL that a promoted branch's commit actually
releases the *inherited* row, because BAC CL never produces mark ②
and BAC §3.6 never mentions promotion. The lifecycle is probably
correct — resolve trains, corrective promotes, commit releases —
but the spec's central example of that lifecycle depends on a symbol
it does not define. Define ① and ② in BAC §0 or §1.1 with their
producers, or delete the mark notation from §5.4 and describe the
release in terms of `bb_idx` alone.

### S-9 — High: the FTQ anchor ban is overstated, and the real rule is missing

BAC §1.3 says, twice, "No anchor is read from the FTQ", and that
`get_oldest_bpu_anchor()` is "not a permitted anchor". The code
does read an anchor from the FTQ — not the oldest, but the
*covering* entry: `_decode_type0_anchor` falls back to
`ftq_bb_idx_covering(tid, pc)`, the `bb_idx` of the FTQ entry whose
`[start_pc, end_pc)` contains the decode branch's PC. That is, on
its face, the correct "FT that contains the branch" rule, and it is
distinct from the banned oldest-entry rule for exactly the reason
§1.3 gives (entries pop at fetch while rows free at commit, so the
oldest queued entry is near the tail on a wrong-path burst).

But BAC §3.2's P3a description never states the covering rung at
all: it says only that a decode type-0 squash anchors at the FT
that contains the branch, without saying how that FT is found when
the decode bundle's stamped row is absent or stale. The spec must:

1. narrow the §1.3 ban to the *oldest* rule it actually bans;
2. state the covering rung, its search (up to `FTQEntries` entries
   from the committed head, exclusive end, `None` on no cover —
   the FTQ code's own contract), and its reachability re-check;
3. state what happens when neither the stamped row nor a covering
   entry is live (the code fails the run via `_anchor_or_fail`;
   the spec currently implies, but does not state, that failure).

As written, a reader who obeys §1.3 literally will not implement
the code's fallback, and a reader who follows the code will think
they are violating §1.3.

### S-10 — Low: clarity defects that will mislead a careful reader

- **§1.6 squash row is broken across table rows.** The
  `squash_req` entry's validation text ("`BPU.cur_bb_idx` and never
  the FTQ's oldest queued row; BAC validates it … and fails the run
  if it is absent/negative/unreachable") is rendered as separate
  orphan rows. The port table is the spec's contract; it must
  render as one row.
- **§3.2 "leg markers present in the code are P2, P1, P3a, P6, P7,
  P9, P10".** That list omits P8, which §3.2 itself relies on for
  the hold, and it lists P2 first while the priority list above it
  lists P1 first. See C-1.
- **§4.4 decode latency.** "N: `dec_bpu_squash` → N+1: Running"
  counts status, not the first FT insert (which registers at N+1
  and is visible to Fetch at N+2, per §4.2). The commit row counts
  to "first FT of redirect target" at N+2. The two rows therefore
  count different endpoints. State both endpoints for both rows.
- **§2.1, `issued_tick`:** described as a "plain per-tick local"
  and as "v1 keeps the analogous `num_taken` a local" — but the
  code's `issued_tick` is a closure cell shared by helpers and
  re-seeded at the top of `up_tick`, which is the correct CL idiom
  and is *not* the same as a plain local. The spec sentence will
  confuse a CL reader about lifetime; the code comment gets it
  right.

---

## 4. Spec vs CL — one-cycle configuration

### C-1 — High: P2-first in code, P1-first in the spec's priority list

BAC §3.2's priority chain reads:

```
P1  bc_commit_squash …
P2  bc_commit_bb_idx valid && !P1: update_req (non-exclusive; falls through)
```

The code does the opposite order, deliberately and with a long
justification: P2 runs **before** P1, because under P1-first a
commit mark arriving on a `bc_commit_squash` cycle would be dropped
by P1's early `return`, and the code's test
`TestBACV2CommitEventSurvivesCommitSquash` pins that behaviour.
The code is, on the evidence in its comment, right: a commit
release trigger must not be lost because the same cycle also
carries a squash, and P2's `update_req` does not write any state
P1's anchor depends on.

The spec must be fixed to P2-first, with the reason stated, and
with "non-exclusive" replaced by the actual semantics: P2 always
fires when a commit `bb_idx` is present, whether or not P1 fires
that cycle, and P1's early return does not suppress it. The current
`&& !P1` formulation is not a harmless ordering shorthand; it is
the exact bug the code's reorder was written to fix.

The same section's resolve omission compounds this: the priority
list contains no resolve leg at all, yet §3.2's ADR-0048 paragraph
above it says the resolve is "checked FIRST, above every leg that
can truncate a row". A list that omits the first leg is not a
priority list. Add the resolve as leg P0 (or P2.5, matching the
code's comment) in the list itself.

### C-2 — Medium: squash merge is asserted, not proved, and the code drops, not merges

BAC §3.2's merge rule says younger squashes "fuse into the single
older squash" and that "the retained event's anchor must free a
**superset** of what the discarded event's anchor would free —
otherwise dropping the younger event would strand the rows it was
going to free."

The code does not fuse anything. `_buffer_retry` drops a younger
event when the slot is occupied ("a younger request MERGES into
it … and does not displace it" is the comment; the code is a
`return` with no merge of payload, target, or type), and
`_squash_this_cycle` makes P1/P3a return early when a squash is
already issued or pending, so a younger event's redirect
(`ftq_squash`, `bacPC ← target`) is never applied.

That drop is *probably* safe, for a reason the spec never states:
commit is in-order, so a later commit squash is younger than the
pending one, and a decode squash for an instruction fetched before
the pending redirect is wrong-path by construction, so its branch
will be re-fetched and will train / install on its correct path.
But "probably safe, for an unstated reason" is not the same as
the spec's superset claim, which is about *rows freed*, not about
*redirect targets applied*. A younger corrective whose target
differs from the older redirect's target is not made safe by the
older anchor freeing a superset of rows; its target is simply
never taken. The spec must either:

- state the in-order / wrong-path premise that makes the drop
  safe, and rename "merge" to "drop, justified by …", or
- implement an actual merge (e.g. if a younger squash's target is
  on the older redirect's path, keep the older; otherwise, queue
  it — which would violate the one-squash-per-cycle rule and
  therefore needs a different rule).

A test is also missing: pending squash + younger decode squash
with a *different* target, asserting the final `bacPC` is the
older target and the younger branch is re-fetched. The existing
`TestSquashMergeOldestWins` covers the same-cycle case; the
cross-cycle pending case is the one the spec's argument does not
cover.

### C-3 — Medium: a code comment contradicts the spec, and the spec's hold, on the same page

`_buffer_retry`'s docstring says, in bold:

> "The redirect is applied IMMEDIATELY, and the status does NOT
> hold. … Holding `Squashing` for the retry would stall the
> redirect for cycles that do not need it."

BAC §3.2 says the opposite, also in bold, and calls it
"load-bearing, not cosmetic":

> "The status HOLDS `Squashing` while a squash is un-issued …
> P8's auto-transition is gated on the pending slot being empty."

The *behaviour* follows the spec, not the comment: `_buffer_retry`
sets `_next_bacStatus = Squashing`, `up_commit` latches it, and
next cycle's P8 sees a non-empty pending slot and does not
transition, so generation stays gated. The comment is stale — it
describes a design that was considered and rejected, or an earlier
iteration in which the redirect was not yet gated by status. It
should be deleted or rewritten to say: the redirect (FTQ flush,
`bacPC`) is applied immediately, *and* the status holds until the
BPU-side issue lands, which is why the retry does not shorten the
§4.4 latency. A future editor who trusts the comment over the
spec will break R9's latency guarantee while believing they are
fixing a stall.

### C-4 — Medium: `bc_is_call` is claimed "forwarded verbatim" and is hardcoded to False on the commit leg

BAC §1.5 lists `bc_is_call` among the corrective payload fields
"forwarded verbatim to `squash_req`". The actual commit interface
has no such field: `BcMispredictInst` carries `{seqnum, tid, pc,
branch_type, is_uncond, size}` only. The code therefore hardcodes
`bpu_squash_is_call=False` on the P1 commit leg, while correctly
forwarding `dec_bpu_is_call` on the P3a decode leg.

Functional impact appears limited, and the reviewer did not find
a breaking consumer: BPU admission (`_btb_install_allowed`) returns
true for `CallDirect` / `CallIndirect` by `br_type` regardless of
the flag, and the BTB record's `is_call` is a fallback for
`NoBranch` records. But the trio — spec, interface, code — cannot
all be right, and the BTB record installed by a commit corrective
will carry a wrong `is_call` for any call whose `br_type` is ever
read without its class. The fix is small and should be chosen
explicitly: either add `is_call` to `BcMispredictInst` and forward
it, or delete `is_call` from the squash payload and derive it
from `br_type` in the BPU, and update BAC §1.5 to say which. Do
not leave "forwarded verbatim" describing a field that does not
exist on the wire.

### C-5 — Medium: `update_req` is called without an `rdy` check, on an unproven re-fire assumption

BAC §1.6 says `update_req`'s `rdy` is "train slot free (commit
mode) else always". The code calls `s.update_req(...)` in P2 with
no `rdy()` check at all, and justifies it in a comment: if the
port is back-pressured, "the mark is retried next cycle, because
the committing instruction leaves the ROB only when it commits,
so the mark fires again."

That re-fire property is not stated in BAC, in BPU §1.7/§3.3, or
in the commit interface. It is a producer property of `commit_cl`,
and it is not obvious for the squash cycle itself: a commit that
fires P2 and P1 together, and whose squash is taken, does not
obviously re-fire its release mark on the next cycle, because the
instruction has already left the ROB. If `CallerIfcCL` drops or
asserts on a call when `rdy()` is false, a lost `update_req` is a
lost release trigger — the exact "pinned arena" failure §0.1(2)
describes. Two further facts sharpen this:

- BPU `_update_rdy` is an **any-tid** reduction: it is false when
  *any* thread's pending update slot is full. At `MaxThreads = 1`
  that is the per-thread statement; above 1, one thread's pending
  update blocks another thread's release, and BAC §9 lists
  `MaxThreads = 1` as a default, not as a hard limit.
- No BACV2 block test in the list reviewed covers
  `update_req` backpressure (there are tests for squash retry,
  for commit-survives-squash, and for anchor freeing, but none
  named for update backpressure).

The spec should state the `update_req` `rdy` semantics precisely
(per-tid or any-tid, what a false value means, and whether the
caller must retry), and the code should either check it or cite
the producer guarantee that makes the check unnecessary. As it
stands, P2 is the one BAC leg with no backpressure story at all,
while P1, P3a, resolve, and predict all have one.

### C-6 — Medium: `clear_states` / `set_pc` / deactivate do not clear the pending squash the spec says is cleared

BAC §3.5 says reset is "`bacStatus ← Running; bacPC ←
committed_pc; ack/pending cleared` (+ `ftq_reset_state`)".
`bac_v2_cl.py:clear_states` sets status and both PCs, resets the
FTQ, and (under L2) voids the transport — but it does **not**
clear `_state_pending_squash` or `_next_pending_squash`.
`set_pc` and the deactivate leg have the same omission: they move
both PCs and void the transport under L2, but leave a pending
squash in place.

If any of those entry points is ever called with a squash still
outstanding — a back-pressured squash that has not yet issued —
the stale anchor and payload will retry on the next tick, after
the reset, and issue a `squash_req` for a thread whose front has
been re-based. That is exactly the class of stale-anchor defect
the anchor law exists to prevent. The fix is either:

- clear the pending squash in all three entry points (and state
  that in §3.5), or
- state a precondition in §3.5 that `clear_states` / `set_pc` /
  deactivate are only called when quiesced with no outstanding
  squash, and add an assertion for it.

The reviewer did not find a composed caller that violates the
precondition today — `clear_states` appears to be a test / reset
entry point rather than a composed-cycle path — which is why this
is Medium, not High. But a spec sentence ("pending cleared") that
the code does not implement is a defect in one of the two
documents, regardless of whether a caller trips it today.

### C-7 — Low: silent `None` stalls in generation

`_generate_fetch_target` returns `False` (hold, no status change,
no error) if `btb_window_req` returns `None`, and likewise if
`predict_ft` returns `None`. The spec defines only one reject
shape: `predict_ft` returning `{valid=0, hist_full=1}`, side-effect
free. It says the window request's `rdy()` is "structurally
always" free. A `None` return is therefore either unreachable —
in which case the branches are dead code that hides a protocol
violation — or reachable on a port-protocol failure, in which
case the spec must define it as a stall, a retry, or an error.
The same applies to the multi-cycle `presp.accepted == False`
branch, which the code itself notes is "unreachable on the bound
path now" but retains. Dead-or-unspecified branches in the
generation path are how a backpressure bug hides as a silent
stall; each one should be an assertion or a specified stall.

### C-8 — Low: "forwarded verbatim" is false for `inst_size` as well

BAC §1.5 says the corrective payload is "forwarded verbatim".
For `inst_size` it is not, and correctly so: Commit's
`bc_misp_inst_size` is a raw byte count (2 or 4), while the BPU's
`squash_inst_size` is the 0/1 enum. The code's
`_size_bytes_to_enum` (4 → 1, anything else → 0) is the one
conversion point, and its comment records that passing 4 through
unconverted previously masked a 4-byte branch to 0 and put it in
the wrong window slot. The spec should state the units at each
port — bytes on the commit bundle, enum on the squash request —
instead of "verbatim". This is Low because the code is right; it
matters because "verbatim" is the sentence a future editor will
trust when they next touch the payload.

### C-9 — Medium: status transitions run only on a tick-req beat; generation does not

`up_tick` runs `_check_signals_and_update` — and therefore P6
(FTQ not ready → Idle), P7 (FTQFull re-arm), P9 (FTQ full →
FTQFull), and P10 (Idle + ready → Running) — **only if**
`_pending_tick_req[tid]` is not `None`. Generation, by contrast,
runs whenever `_next_bacStatus` is `Running`, whether or not a
beat arrived. BAC §3.1 presents `tick()` as an unconditional
per-cycle operation.

In the composed frontend this is mitigated: `frontend_cl.py`
forwards the backward bus every cycle it can, and `ftq_ready`
is only the FTQ's INVALID status, not a per-cycle valid, so a
missed beat is unlikely to change the ready/full picture
mid-run. But the frontend's own comment calls the forward
"best-effort: skip if BAC isn't ready (it catches up next
cycle)", which means a beat *can* be skipped, and BAC §3.1 does
not state what "catches up" means for a squash, a release mark,
or a status transition that was on the skipped beat. The spec
should state the beat model explicitly: is a tick-req beat
guaranteed every cycle, is it a level or a pulse, and what is
re-driven on the next cycle if one is skipped? Until that is
stated, the conditional execution of the status FSM in the code
is an unreviewed assumption.

---

## 5. Spec vs CL — multi-cycle configuration (L1/L2 transport, TAGE excluded)

This is where the spec/CL gap is widest, and it is not a matter
of a few missing sentences. BAC §4.6 is a nine-row delta table.
The CL implements, in addition to that table, all of the
following, none of which is specified in BAC §1, §2, or §3:

| CL mechanism | Where in code | In BAC spec? |
|---|---|---|
| `lookaheadPC` register, its reset, and its parity assert against `bacPC` in the one-cycle configuration | `construct`, `_generate_fetch_target`, `up_commit` | Named in §4.6 prose only; absent from §2.1 |
| `windows_in_flight` count and its bound `predict_latency × maxFTPerCycle` | `_generate_fetch_target`, `_consume_finalized`, `_consume_retry` | Bound not stated anywhere in BAC |
| `consumed_record` and the object-identity law for the BPU skid (a level, not a pulse; identity of the message, never a payload field or seqnum) | `_consume_finalized`, `_void_transport` | Absent; the identity law is in BPU §1.8, not BAC |
| Finalize-consume leg: order, gating on `Running`, insert-verbatim, advance by the record's terminal rule, FTQFull latch after insert, and the `rec.start_pc == bacPC` continuity assertion | `_consume_finalized`, `up_tick` P1.5 | §4.6 says only "the finalized record's `FTQInsertReq` shape, inserted verbatim" |
| Retry-consume leg: order (after finalize-consume, before generation), NOT gated on `Running`, the `window_base ≤ bacPC < window_base + FT_SIZE` validation, and the superseded census | `_consume_retry`, `up_tick` P1.6 | §4.6 says only "BAC restores `lookaheadPC` … counted, never dropped" |
| `void_transport` kill set: BPU `void_inflight` call, skid record marked consumed, windows zeroed, PCs reset together | `_void_transport`, called from `_squash`, `set_pc`, `clear_states`, deactivate | Absent; BPU §3.9 states the kill set for the BPU side only |
| `notify_ftq_full` driven every cycle at the top of the tick, in both directions, as the FTQ-full term of the finalize stall | `up_tick` P0 | Absent from BAC §1.6; present as a BPU §1.8 control call |
| `ready` as `predict_ft.rdy()`, any-tid reduction, hold counted in `ready_hold_cycles`, window read also held (because a held cycle that still reads the BTB has already taken its MRU promotion) | `_generate_fetch_target` | §4.6 says only "`ready` … the stall signal; `generateFetchTarget` is gated by it" |
| Serialize-after BTB flush pulse from `_squash`, once per redirect, gated on the bus level, with global-flush semantics | `_squash`, `btb_flush_req` | Absent from BAC entirely (see §3, S-2 and §4, C-10) |
| Scheduling edges: `U(bac.up_tick) < U(bpu.up_process)` under L2, and `U(up_tick) < M(btb_flush_req)` plus per-bank edges, unconditionally | end of `construct` | Absent from BAC; BPU §4.6 lists BPU-internal edges only |

### L-1 — High: BAC §4.6 cannot be implemented from BAC alone

A reader with only the BAC spec cannot reproduce the CL's
multi-cycle behaviour, because the spec does not give the message
shapes (those are BPU §1.8), the state (above), the tick order
(S-1), or the census laws. The spec's page-1 claim of
self-containment is therefore false for the multi-cycle
configuration. The honest fix is one of two:

- **Expand BAC §4.6 into a full multi-cycle section** — state,
  ports, tick order, consume/retry/void legs, bounds, and census
  — with BPU §1.8/§3.9 as the companion for the BPU-internal
  finalize law, not as a substitute for the BAC side; or
- **Narrow the claim:** state explicitly that BAC §4.6 is a
  summary and that the normative multi-cycle specification for
  BAC is BPU §1.8 + §3.9 + the CL's transport comments, and that
  the BAC spec alone is not an RTL handoff for L2Enable.

What must not remain is the current combination: a
self-containment claim plus a delta table.

### L-2 — Medium: FTQ-full has three overlapping gates and no stated authority

BAC §4.6 says FTQ full is "checked at finalize; a full FTQ
stalls finalize and transitively `ready`". The code implements
three gates that can all fire on the same condition:

1. `notify_ftq_full` at the top of the tick, which the BPU uses
   to stall finalize;
2. the finalize-consume leg's post-insert `ftq_is_full` latch
   to `FTQFull`;
3. generation's `predict_ft.rdy()` gate, which deasserts when
   finalize stalls.

The code comment for (1) acknowledges the overlap: driving it at
the top of the tick is "one cycle conservative rather than one
cycle late", because the skid record is held, never overwritten.
That conservatism — one extra stall cycle on every FTQ-full
transition — is not in the spec, is not quantified, and is not
reconciled with §4.6's statement that §4.2's latency "becomes a
floor, not a fixed latency" in this configuration. The spec
should state which gate is authoritative, what the stall latency
is when FTQ fills and drains, and whether the conservative cycle
is intentional or a scheduling artefact to be removed.

### L-3 — High: TAGE configuration is not gated at the BAC level, and BPU §1.6.2a §8 overclaims

As instructed, TAGE itself is not reviewed as an implementation.
The BAC coupling is reviewed, and it has three defects:

1. **BAC §9 is wrong for TAGE.** It lists `predict_latency = 2`
   as the multi-cycle value. BPU §1.6.2a and §7.1 require
   `predict_latency = 4` for TAGE, and the BPU construct rejects
   TAGE at any other value. A BAC configurator following BAC §9
   will therefore construct a BAC that the BPU rejects. BAC §9
   must carry the TAGE row (L2Enable = true, latency = 4,
   in-flight bound = 4) or must state that TAGE is not a BAC
   configuration at all until phase 2B.
2. **BAC passes `cfg_cpred_l2_type` through without a BAC-level
   check.** `bac_v2_cl.py` forwards the knob to the BPU, which
   rejects `"TAGE"` (`CPRED_L2_TYPES_NOT_IMPLEMENTED`,
   `SUPPORTED_CPRED_L2_TYPES = ("gshare", "bimodal")`). That
   rejection is correct behaviour — TAGE must not silently build
   a bigger gshare table — but the BAC spec never states it, so
   a BAC-level test or configurator has no documented expectation
   for what happens when TAGE is selected. State it in BAC §9:
   L2Enable today means gshare/bimodal L2 only.
3. **BPU §1.6.2a §8 says `TageV2CL` (`o3/tage_v2_cl.py`)
   "implements" the L2 direction engine.** At the tree reviewed,
   no such file exists, and the BPU construct raises on TAGE.
   That sentence must be corrected to "will implement" / "phase
   2B target", or BAC readers will look for a TAGE implementation
   that is not there and conclude the BAC coupling is broken
   when it is in fact correctly rejected. (Ancillary: `params.py`
   still comments `BPULatency = 1  # … set to 2 for TAGE`, which
   disagrees with the required latency of 4. That comment should
   be fixed with the same edit.)

None of this is a criticism of the decision to defer TAGE. It is
a criticism of presenting a deferred engine as if it were a
configuration the BAC spec already covers.

### L-4 — Medium: retry validation asserts where the spec says "counted"

BAC §4.6's retry row says a same-tick squash or reset
"supersedes" a retry signal and is "counted, never dropped".
The code does count superseded retries (`retry_superseded`).
But the code's retry validation — the inequality
`window_base ≤ bacPC < window_base + FT_SIZE` — *asserts* on
failure, with the message that §3.9's oldest-window law broke.
The spec gives no failure mode for a retry that names a window
that is not the oldest, other than the census law
`retry_total == retry_consumes + retry_superseded`, which an
assertion failure does not satisfy (the run dies, it does not
count). If the assertion is the intended behaviour, the spec
should say so: a non-oldest retry is a should-never-fire
failure, not a counted event. If the census is the intended
behaviour, the code should count it as a third category. As
written, the spec and the code disagree about what a bad retry
*is*.

### L-5 — Low: the skid-survival distinction is only in code comments

BPU §3.9 states that only a squash discards an already-emitted
finalized record, while a retry's elders survive because nothing
younger than the retry point had finalized. BAC §4.6 does not
state the BAC half of that distinction: `_void_transport`
(squash/reset) marks the skid record as consumed and discards
it, while `_consume_retry` (retry) deliberately leaves the skid
alone. A BAC reader who implements retry by reusing the squash
void will discard a finalized record that should have been
inserted; a reader who implements squash by reusing the retry
rewind will re-insert a dead-path record. The distinction needs
one normative paragraph in BAC §4.6, not two code comments.

---

## 6. Hardware friendliness

### 6.1 CAM: BAC itself is clean; the spec's mandated searches are not

**BAC's own datapath uses no CAM, and that is a genuine strength
of the design.** The BTB is window-organized: one aligned-window
SRAM read returns up to 16 records, indexed by `window_base`,
not searched by branch address. The filter is 16 parallel
comparators on 4-bit offsets. The member bitmap is a 16-bit OR
tree. The terminal is a priority selection in the BPU, not an
associative search in BAC. The FTQ insert is one entry per
cycle. Nothing in `_generate_fetch_target` requires an
associative array, a content-addressable lookup, or a sequential
scan over a large structure.

The CAM-like costs are hidden one level down, in mechanisms the
BAC spec mandates but does not cost:

| Mandated operation | CL implementation | Hardware cost if taken literally |
|---|---|---|
| Anchor validation: `is_reachable(tid, bb_idx)` on every squash and every resolve | `storage_manager_cl.py:_is_reachable`: O(depth) pointer walk from the head, following `next` pointers | Either an O(depth)-cycle pointer chase (unacceptable on the squash/resolve path), or a parallel structure: a valid-bit vector over the pool plus an age/epoch comparison, or a CAM over live `bb_idx` values. The spec gives no implementation, no depth, and no cycle budget for it. The SM code itself calls the walk "Debug-only … acceptable for a debug assertion" — but BAC uses it as a normative, every-event validation, not a debug assertion. That contradiction must be resolved: either reachability is a debug-only check in the model and the hardware uses a different invariant (e.g. epoch + valid bit), or the hardware cost of a parallel reachability check must be stated. |
| Decode type-0 fallback: FTQ entry covering a PC | `ftq_cl.py:bb_idx_covering_pc`: sequential walk over up to `FTQEntries` (8) entries from the committed head | 8 parallel range comparators (`start_pc ≤ pc < end_pc`) plus a priority selection — cheap at FTQ depth 8, and the spec should say so, instead of leaving a sequential walk as the only description. The cost grows linearly with FTQ depth; if FTQSize is ever raised, this search must be re-costed. |
| Commit release walk | BPU §3.3: walk the head while it disagrees with the retained latch `L`, bounded per cycle | Sequential head-pointer walk, bounded by `max_releases_per_cycle` (shipped 1, see S-6). At bound 1 this is not a CAM, but it is a throughput limiter: the walk can fall behind allocation, which is the failure §0.1(2) already records. The spec must state the bound and the sizing argument together. |
| Squash truncation | `squash_to`: O(1) tail update + background free (SM design) | No CAM. This is the right design, and it is why the anchor *validation* cost above matters more than the truncation cost: truncation is cheap once the anchor is known; knowing the anchor is the expensive part. |
| TAGE (future, not BAC) | BPU §1.6.2a: 144 tag compares per window (16 slots × 9 arrays), 16 × 9 longest-match priority, per-bank 2-entry write buffers with write-to-read bypass compare | The bypass buffers are small associative structures (2 entries per bank, compared on `(bank, index)`), which is acceptable. The 144 tag compares and the longest-match priority are the stage-3 combinational cost (see §6.2). BAC's coupling cost is only that it must absorb the resulting 4-cycle latency and the in-flight bound of 4. |

**Bottom line on CAM:** BAC minimises CAM well. The spec does
not minimise it *demonstrably*, because it never states the
hardware form of its two searches. Add a short hardware-mapping
note for each: reachability (parallel valid/epoch check, not a
walk) and FTQ covering (8-way parallel range compare).

### 6.2 Logic-level balance: asserted, not demonstrated

BAC §4.1 states, as a "structural statement":

> "window SRAM read, ≤8 batch counter reads, terminal select and
> target mux all fit in P1 — v1's repeated-probe accumulation is
> gone."

Three problems with that sentence:

1. **The count is wrong or stale.** BPU §4.1 repeats "≤8 pure
   counter reads", but BPU §1.6.2 (ADR-0050 R10) now mandates a
   **window-wide** read: the BTB and cPred are read in parallel
   before it is known which slots hold branches, so the hardware
   reads **every 2-byte granule in the window's key range** —
   16 slots, not 8, and not just the `k` members. BAC §4.1 and
   BPU §4.1 must be updated to 16, with the banked-read
   explanation (one counter per bank per cycle, banks chosen by
   the fold field), or the "≤8" must be explained as a
   per-something bound that is not the window read.
2. **No timing budget is given.** A one-cycle chain that
   includes a BTB SRAM read, a cPred bank read (gshare index
   XOR + fold), a 16-way terminal priority, RAS/iPred access
   behind terminal select, and a target mux is a long chain.
   The spec gives no cycle-time target, no per-operation delay
   estimate, and no stage breakdown, so "fits in P1" is an
   assertion, not a result. The multi-cycle configuration is
   supposed to relieve this, but BAC §4.6 does not say *which*
   operations move to *which* stage — it only says provisional
   vs finalized. BPU §1.6.2a does give four TAGE stages, but
   for the shipped gshare/bimodal L2, no stage assignment is
   given in BAC at all.
3. **Stage 3 of TAGE is the imbalance to watch.** In the future
   TAGE pipeline, stage 1 is accept + index formation, stage 2
   is 144 SRAM reads registered, stage 3 is 144 12-bit tag
   compares plus 16 × 9 longest-match priority plus provider /
   alternate / base selection, and stage 4 is finalize and
   checkpoint write. Stage 3 is combinatorially dominant and is
   the obvious candidate for splitting (e.g. tag compare in one
   sub-stage, priority in the next) or for precomputation. The
   spec does not discuss it. This is a review question for
   phase 2B, not a finding against the current BAC, but BAC §4.6
   should not present the 4-stage TAGE latency as if stage
   balance had been shown.

For the shipped one-cycle configuration, the honest statement
is: the chain is long, it is the frontend's critical path, and
its timing has not been demonstrated in this spec. The
multi-cycle transport exists precisely to break it, which is a
good design decision — but the spec should say that, and should
give the stage assignment for the gshare/bimodal L2, not only
for TAGE.

### 6.3 Throughput and cycle latency: good steady state, unquantified stalls

**Steady state is good.** One FT per cycle, up to 16 members
per FT, one taken terminal per FT, one resolve per cycle
(`IssueWidth_Branch = 1`), and one squash per cycle are all
consistent with a 32-byte fetch window at dispatch width 8.
The window organisation is what buys this: prediction
throughput is per *window*, not per branch, and the batch
lookup is banked so that members of one window do not
serialize on one counter port — subject to the bank-conflict
caveat below.

**Stalls are whole-front stalls, by design, and their cost is
unquantified:**

- `hist_full` reject: no FT, `bacPC` held, `_ghr` frozen, retry
  next cycle. Correct, and the only safe choice given the
  anchor chain, but the spec gives no stall frequency, no pool
  sizing argument that bounds it, and no interaction with the
  release-walk bound (S-6). If the release walk falls behind,
  `hist_full` is the symptom, not the cause, and the spec's
  own history (§0.1(2)) shows it has happened.
- `ready` stall (multi-cycle): no window read, no predict,
  lookahead and committed front both held. Correct, and
  necessary to avoid a BTB MRU promotion on a held cycle (BPU
  §1.8). But `predict_ft.rdy()` is an **any-tid** reduction in
  the code (its own comment flags this: "the fold costs thread
  granularity … it closes for every thread when one fills its
  ring"), while BAC §9 lists `MaxThreads = 1` as a default.
  Above one thread, one thread's full ring stalls every
  thread's frontend. The spec must either hard-limit
  `MaxThreads = 1` or make `ready` per-tid.
- FTQ full: generation stops at the entry test, and the
  post-insert latch stops the *next* cycle. Correct.
- Squash retry: the redirect is applied immediately, but
  generation stays gated until the cycle *after* the BPU issue
  lands (§4.4). That extra cycle is intentional and is stated
  in the spec — but it means a back-pressured squash costs
  at least 3 cycles from signal to first post-redirect FT
  (signal, squash + flush, Running, FT insert), not the 2
  cycles in the §4.4 table, and the spec does not give the
  back-pressured latency.
- Finalize stall and retry (multi-cycle): §4.2's 2-cycle
  enqueue-to-consumption becomes a floor, not a latency. The
  spec states that, but gives no maximum, no typical value
  under retry, and no interaction between retry rate and
  throughput. A performance model cannot be built from BAC
  §4.6 as written.

**Bank conflicts on the batch push.** The spec's claim that
members land in different banks "by construction" (BPU §7.1,
the fold field) is overstated for the window-wide read: with
16 banks, a 16-slot window "peaks at 2 banks' worth", and with
32 banks at 1 (params.py, ADR-0050 R10 note). The `k` history
pushes for one FT therefore cannot all be assumed to land on
distinct banks in one cycle at 16 banks; the BPU handles this
with train buffers and deferral, but BAC §4.1's "≤8 batch
counter reads … all fit in P1" does not mention bank conflicts
at all. For BAC, the consequence is only that the predict
chain's latency/throughput depends on bank count, which is a
BPU parameter — but BAC §9 should not present the predict
chain as bank-independent.

**Latency summary, as specified (not as measured):**

| Path | Spec latency | Caveat |
|---|---|---|
| FT enqueue → Fetch consumption, one-cycle | 2 cycles (§4.2) | Fixed, by construction. |
| Commit squash → first redirect FT | 2 cycles to Running, FT insert on the Running cycle (§4.4) | 3 cycles to a *visible* FT at Fetch, by §4.2's register step. The table counts status, not visibility. |
| Decode squash → first redirect FT | 1 cycle to Running (§4.4) | Same visibility caveat; back-pressured squash adds at least one cycle (see above). |
| Multi-cycle FT enqueue → consumption | Floor of 2, unbounded above (§4.6) | No maximum stated. |
| TAGE FT (future) | 4-stage pipeline, `predict_latency = 4` | Not implemented; see L-3. |

---

## 7. Functional correctness — other findings

### F-1 — The one-cycle core is functionally sound, within its stated assumptions

Subject to S-4 (strong-form Assertion A) and C-5 (update
backpressure), the reviewer found no functional error in FT
formation, bitmap formation, end-pc, term slot, squash
cancellation, squash retry, or hist_full handling at the
default configuration (`FT_SIZE = 32`, `cfg_ft_max_branches =
16`, `MaxThreads = 1`, L2 off). The BTB-miss lifecycle in §5.4
is coherent *if* the resolve event is delivered exactly once
per resolved branch (BPU §1.7, `IssueWidth_Branch = 1`) and *if*
the corrective's promotion (BPU §3.4) and the commit release
(BPU §3.3) are as stated in the companion spec — both of which
are outside BAC's own code, and both of which BAC correctly
does not re-implement.

### F-2 — The squash-merge superset argument needs its premise (see C-2)

This is repeated here because it is the only functional
argument in BAC §3.2 that the reviewer could not close from
the spec alone. The argument as written is about rows freed;
the code's behaviour is about targets dropped. The missing
premise — in-order commit plus wrong-path decode — is almost
certainly true in the composed model, but "almost certainly
true in the composed model" is not a spec proof, and it is
exactly the kind of premise that breaks when a new squash
source is added. State it, and test the cross-cycle case.

### F-3 — No test in the BACV2 list covers the gaps in this review

The BACV2 block-test classes reviewed by name are strong on
the core: construction, status FSM, entry test, insert order,
FT formation, absolute slot indexing, squash-cancels-prediction,
type-0 anchor sourcing, retry-never-drop, squash-merge,
inst-size boundary, commit-survives-squash, anchor-frees-rows,
L2 pass-through, lookahead PC, resolve leg, finalize-consume,
provisional generation, squash-discards-transport, L2-off
control, and BTB flush. The following are **not** covered by
any test name in that list, and each corresponds to a finding
above:

- `update_req` backpressure / re-fire (C-5);
- `clear_states` / `set_pc` / deactivate with a pending
  squash (C-6);
- pending squash + younger decode squash with a different
  target, cross-cycle (C-2);
- over-cap truncation at a lowered cap, or an explicit test
  that it asserts rather than truncates (S-7);
- FTQ-covering fallback when the stamped decode row is stale,
  and its failure when no entry covers the PC (S-9);
- `ready` hold with a window read suppressed, and the
  any-tid vs per-tid `ready` behaviour above one thread
  (§6.3);
- TAGE configuration rejection at BAC level (L-3).

The older `BAC_Test_Plan.md` in `docs/block_testplan/` is a v1
plan (it still lists `bpu_predict_req`, placeholder, resteer
ack, and FTQLocked) and must not be used as evidence of v2
coverage. It should be marked superseded or replaced by a v2
plan that lists the tests above.

### F-4 — What was *not* found

For the avoidance of doubt, the reviewer checked and did **not**
find: a wrong FT end for any branch class or size at default
geometry; a bitmap bit set from an FT-relative index instead of
an absolute slot; a terminal slot computed from `inst_size`;
a squash that generates in the same cycle; a hist_full path
that emits a fall-through FT; a resolve that is dropped on
`rdy() == False` (it raises, as specified); or a pending
squash that is dropped on a successful retry (it is cleared
only after a successful issue, and P8's gating preserves the
latency). Those are the errors this design's history would
most plausibly contain, and they are not present.

---

## 8. Consolidated fix list, in priority order

**Blockers — fix before sign-off.**

1. **S-4:** Enforce or downgrade Assertion A, strong form.
   Cite the producer check, or restate the release proof as
   conditional on it. Do not leave "ENFORCED" describing a
   reachability check.
2. **S-1:** Replace the three tick numberings with one
   normative tick order including P8, P0a, finalize-consume,
   and retry-consume.
3. **L-1:** Either expand BAC §4.6 into a full multi-cycle
   specification (state, ports, order, bounds, census) or
   narrow the self-containment claim and name BPU §1.8/§3.9
   plus the CL transport as the normative multi-cycle spec.

**High — fix before RTL handoff.**

4. **S-2:** Complete BAC §2.1 with the multi-cycle state, and
   remove or correct `stalls_drain`.
5. **C-1:** Correct the priority list to P2-first and add the
   resolve leg to the list itself.
6. **S-9:** Narrow the FTQ anchor ban to the oldest rule and
   specify the covering rung, its search, and its failure mode.
7. **L-3:** Add the TAGE configuration row to BAC §9
   (latency 4, L2 only, not implemented, BPU rejects), and
   correct BPU §1.6.2a §8's claim that `TageV2CL` implements
   it.
8. **§6.1:** Give a hardware mapping for `is_reachable`
   (parallel valid/epoch check, not a walk) and for FTQ
   covering (8-way parallel range compare), with pool depth
   and FTQ depth as the sizing parameters.

**Medium — fix with the next spec revision.**

9. **S-3:** Fix every dangling/wrong cross-reference listed
   (§8→BPU §3.8, §5.4→BPU §1.7, §2.1 shadow, §1.1 A-2,
   §3.6 walk, §3.2 condition 6).
10. **S-6:** Tabulate `max_releases_per_cycle` (with its
    shipped value and sizing argument), `BBRowDepth`, the
    FTQ sizing relation, and the TAGE latency, in BAC §9.
11. **S-7:** Delete A-2 and its §3.3 branches, or implement
    and test truncation at a lowered cap.
12. **C-2:** State the in-order / wrong-path premise for
    squash dropping, rename "merge" accordingly, and add
    the cross-cycle different-target test.
13. **C-5:** Specify `update_req` `rdy` semantics and the
    re-fire guarantee, or add the `rdy` check to P2; add a
    backpressure test.
14. **C-6:** Clear the pending squash in `clear_states` /
    `set_pc` / deactivate, or state and assert the quiescence
    precondition in §3.5.
15. **C-3:** Correct the `_buffer_retry` comment to match
    the spec's hold.
16. **C-4:** Resolve `bc_is_call`: add it to
    `BcMispredictInst` and forward it, or derive it from
    `br_type` and update §1.5.
17. **L-2:** State the authoritative FTQ-full gate, the
    conservative-cycle cost, and the stall latency in the
    multi-cycle configuration.
18. **L-4:** State the failure mode for a non-oldest retry
    (assertion vs counted category) consistently in spec
    and code.
19. **L-5:** State the skid-survival distinction (squash
    discards, retry preserves) in BAC §4.6.
20. **S-8:** Define marks ① and ② with their producers, or
    remove the notation from §5.4.
21. **C-9:** State the tick-beat model (guaranteed every
    cycle? level or pulse? re-drive on skip?) and reconcile
    it with the conditional status FSM in `up_tick`.
22. **§6.2/§6.3:** Correct "≤8 batch counter reads" to the
    window-wide 16, give a timing budget or an explicit
    "not yet demonstrated" statement for the one-cycle chain,
    and state the stage assignment for the shipped
    gshare/bimodal L2. Hard-limit `MaxThreads = 1` or make
    `ready` per-tid.

**Low — fix opportunistically.**

23. **S-10:** Fix the §1.6 squash table rendering, the P8
    omission in the leg-marker list, the §4.4 endpoint
    counting, and the `issued_tick` lifetime description.
24. **C-7:** Turn the silent `None` returns in generation
    into assertions or specified stalls.
25. **C-8:** State `inst_size` units (bytes vs enum) at each
    port instead of "forwarded verbatim".
26. **S-5:** Move §0.2(6)–(7) history and duplicate
    measurements out of the normative text; keep one
    measurement with tree and workload.
27. **F-3:** Mark the v1 `BAC_Test_Plan.md` superseded and
    replace it with a v2 plan covering the seven untested
    areas listed in F-3.

---

## 9. Method and limitations

- This review is a **spec-to-code audit**, not a run of the
  model. No test was executed for this review, and no trace
  was analysed; test names are cited only to show coverage
  gaps, not to claim pass/fail. The "verified conformance"
  table in §2 is a code-reading verification, not a test
  result.
- BPU-internal laws (ANB allocation, checkpoint management,
  BTB window storage, cPred training, resolve training) were
  taken as stated in the companion BPU spec where BAC
  delegates to them, and were not independently re-audited
  here, except where BAC's own claims depend on them
  (demotion, release walk, `rdy` semantics, TAGE rejection).
- Hardware estimates in §6 are architectural (counts of
  reads, compares, and ports), not synthesis results. No
  gate count, cycle time, or area number is claimed, because
  the spec itself gives none to check against.
- Where this review says a behaviour is "probably safe" or
  "appears limited", that is a deliberate marking of an
  unproven premise, not a softened pass. Each such case has
  a named fix (a stated premise, a test, or a spec sentence)
  in §8.

---

## 10. One-paragraph summary for the grill

BAC v2's core — last-2-byte keying, one window read and one
FT per cycle, absolute bitmaps, squash-retry, and anchor
validation — is sound and is faithfully implemented for the
one-cycle configuration. The spec is not yet a handoff
document: its tick and priority numbering contradict the
code, its state table omits the multi-cycle state the code
ships, its strongest invariant (Assertion A, strong form) is
checked only in its weak form, and its multi-cycle section is
a summary that cannot be implemented from BAC alone. The CL
adds, beyond the spec, a serialize-after BTB flush, a
covering-FT anchor rung, a finalize/retry/void transport with
its own census, and several backpressure behaviours whose
preconditions are unstated. Fix the blockers in §8 first —
Assertion A, the tick order, and the multi-cycle
specification — and the remainder is a revision, not a
redesign.
