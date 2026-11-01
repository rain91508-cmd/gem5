# BPU L2 TAGE (cPred-L2 TAGE_v2, phase 2B) — spec-only review

**Date:** 2026-10-28
**Subject:** BPU v2 spec §1.6.2a (cPred-L2 TAGE_v2), with its couplings to
BPU §§1.6.2, 1.8, 3.8, 3.9, 7.1, BAC §9, and `params.py`.
**Status of the thing reviewed:** a normative spec section for an
implementation that does not exist yet. There is no `o3/tage_v2_cl.py`,
the BPU construct rejects `cfg_cpred_l2_type = "TAGE"`
(`bpred_unit_v2_cl.py:144-147, 244-256`, `CPRED_L2_TYPES_NOT_IMPLEMENTED`),
and `params.py:217` keeps the default at `"gshare"`. This review therefore
evaluates the *proposal* — hardware feasibility, functional correctness
as specified, and architectural correctness — and validates the other
reviewers' TAGE points. It does not re-run tests (there is no TAGE model
to test), does not simulate accuracy, and does not synthesise timing.
Those three limits are stated, not hidden: an accuracy claim for TAGE
over the shipped gshare L2 cannot be confirmed from this spec alone,
because the spec makes no accuracy claim and cites no measurement.

## Verdict

- **Hardware feasible: yes, with two analyses still owed.** The geometry,
  banking, port law, and four-stage pipeline are all constructible from
  the spec as written, and the arithmetic checks out (§2). What is not
  yet shown is a stage-3 timing budget (T-05) and a write-buffer drain
  bound under continuous window traffic (T-04). Neither is a reason to
  reject the proposal; both are reasons not to start implementation
  without closing them, because the stage-3 split decision changes
  `predict_latency` if it goes the wrong way.
- **Functionally correct as specified: not yet.** The core algorithm —
  provider/alternate selection, counter and useful updates, allocation,
  base handling, D6 withholding — is standard TAGE and internally
  consistent (§3). Four spec gaps must be ruled before an implementer
  can build it without inventing answers: the interior-member training
  correspondence (T-01, the most serious), the path write/restore order
  (T-02), useful-bit aging (T-03), and train backpressure (T-04).
- **Architecturally correct: yes.** A branch predictor is advisory:
  every prediction is validated by resolve/commit and repaired by
  squash, so predictor-state errors degrade accuracy, not architectural
  state. The TAGE proposal keeps that property: it owns no architectural
  state, its transport (latency 4, in-flight bound 4, one FT/cycle)
  matches the multi-cycle transport, and its checkpoint lives outside
  the TAGE in the existing L1-owned list. The one architectural-adjacent
  caveat is §3.9's exact-restore argument, which depends on the path
  restore being right — that is T-02 again, not a separate defect.
- **Do not sign off the section as implementable yet.** Sign-off needs
  T-01 and T-02 ruled, T-03 and T-04 specified, and the documentation
  defects in T-09 fixed. None of those requires redesigning the
  predictor.

## 1. What the proposal actually is

The section is short enough to restate completely, which is part of why
it is reviewable at all:

- **Selection:** `cfg_cpred_l2_type = "TAGE"` selects TAGE as the L2
  direction stage only; L1 stays gshare or bimodal. Requires
  `L2Enable = true` and `predict_latency = 4`; no single-cycle TAGE
  exists (BPU §1.6.2a scope, §7.1 `predict_latency` row).
- **Geometry:** 8 tagged tables × 1024 entries, direct-mapped,
  32 banks × 32 entries per table, 1RW per bank; entry
  `{valid, tag[12], counter[2], useful[2]}` = 17 bits; a separate base
  table, 1024 × 2 bits, same 32-bank geometry; per-bank 2-entry write
  buffers, read-first, with write-to-read bypass.
- **History:** a 400-bit branch-PC path, 10 bits per branch; history
  lengths `L = [4, 8, 16, 32, 64, 128, 256, 400]` *bits* of that path;
  `H_i` is the xor-fold of the most recent `L_i` bits (LSB newest,
  partial slice zero-extended); `G_i = rotl10(H_i, i)`; the checkpoint
  stores the eight `H_i` (80 bits) and derives `G_i`.
- **Index/tag:** `group = key >> 2`; `slot_fold = SLOT_FOLD_MASK % 32`
  (19, odd) when the slot bit is set, else 0;
  `bank = bank_field(key, 32, 2)` (raw PC bits, as §1.6.2);
  `within_i = (group ^ slot_fold ^ H_i) % 32`;
  `index_i = (within_i << 5) | bank`;
  `tag_i = (group ^ G_i) & 0xFFF`; base index uses the same form
  without history.
- **Pipeline:** stage 1 accept + index (L1 batch read, BTB window read,
  path lookahead, `window_at`); stage 2 TAGE read (9 arrays, 144 reads:
  16 slots × 9 arrays, 16 active banks/table, 16 idle); stage 3 select
  (144 tag compares, 16 × 9 longest-match priority, provider/alternate/
  base, 16 final counters, terminal snapshot); stage 4 finalize (BPU
  per-member vetting, L2 triple, retry, L1 fill, D6 sat, checkpoint
  write, emit/FTQ). In-flight bound and skid depth are 4.
- **Prediction:** provider = longest matching tagged table, alternate =
  next matching tagged table or the base, base = provider when nothing
  matches; final counter = provider's 2-bit counter (base counter when
  the base is the provider).
- **Training (sole event: §3.8 resolve, `train_req {key, taken,
  ckpt_idx}`):** provider and base counters updated every resolve,
  saturating; useful updated only on provider/alternate disagreement
  (provider right → up, provider wrong → down, 2-bit saturating);
  allocation only on mispredict, in the two longest-history tables
  other than the provider whose entry is not useful (`uroom` 0..2),
  with weak actual direction (taken → 2, not-taken → 1) and
  `useful = 0`; no allocation on a correct resolve. D6 withholds only
  the provider counter RMW when saturated in the row's direction;
  useful updates, both allocations, and the base counter always
  execute. The four writes (provider counter+useful, two allocations,
  base) are accepted atomically iff all four target banks' buffers
  have room, and counted once as one event.
- **Checkpoint:** outside the TAGE, owned by the L1 cPred; payload is
  the compact terminal map (path 80 + GHR 20 + provider 28 + alternate
  28 + sat 1 + base 11 + valid/spare ≈ 168 bits + valid); path and GHR
  at allocation, terminal fields at stage 4; interior members are not
  stored and are recomputed at resolve from the checkpoint path and
  the member key; provider/alternate counters, current useful bits,
  allocation candidates, and the base counter are read from the tables
  at resolve, never from the checkpoint.
- **Composition:** the L2 triple, retry, L1 fill, abstention, `L1 ⊆ L2`,
  D6, and bank/slot partition are §3.9's; the L1 fill installs the
  TAGE final counter into the L1 cell; the model paragraph names
  `TageV2CL` (`o3/tage_v2_cl.py`) with `window_at`, `train_req`,
  `counter_at`, a snapshot query, and path/checkpoint readers.

## 2. Hardware feasibility — the arithmetic checks out

These were recomputed, not taken from the spec's prose:

- **Storage:** 8 × 1024 × 17 = 139,264 bits (17 KiB) tagged, plus
  1024 × 2 = 2,048 bits base: **17.25 KiB** total. That is a small
  predictor by modern standards and needs no exotic array.
- **Bank conflict-freedom:** the bank field is raw PC bits, so history
  cannot move a member between banks (§1.6.2's rule, applied per
  table). A 32-byte-aligned window holds 8 groups × 2 slots; the bank
  field `(group ^ (slot_parity << 4)) & 31` gives 16 distinct banks
  for the 16 slots (group low 3 bits × slot parity, with the window's
  constant high bits shared). The 16-active/16-idle claim therefore
  holds for every window, not just aligned ones — the FT never crosses
  a window, so the window is always 32-byte aligned. The same argument
  covers the base array, which shares the bank field.
- **Ports:** 144 reads per window is 16 reads per array, one per active
  bank, so no bank is read twice in a window read. Each bank is 1RW,
  so a window read occupies each active bank's read port for one cycle
  and leaves the 16 idle banks for writes — the port law is satisfiable
  at one window per cycle, which is the transport's maximum
  (`maxFTPerCycle = 1`).
- **Buffers:** 9 arrays × 32 banks × 2 entries = 576 buffer entries,
  each compared on `(bank, index)` — a 2-entry associative compare
  per bank, which is acceptable and is not a CAM in any sense that
  matters (contrast the 192-row arena walks elsewhere in this design;
  this is the opposite shape).
- **In-flight bound:** `predict_latency × maxFTPerCycle = 4 × 1 = 4`,
  matching the four stages and the stated skid depth. No off-by-one
  between the pipeline depth and the transport bound was found.
- **Checkpoint storage:** ≈168 bits + valid per entry × `CkDepth =
  BBRowDepth` (default 32 rows, BPU §7) ≈ **5.4 Kib per thread** for
  the TAGE payload, against 20 bits per entry for the gshare-only
  payload. That is feasible, but see T-06: the spec never states the
  total, so an implementer sizing the checkpoint SRAM from §1.6.2a
  alone would under-size it by 8×.

The feasibility verdict is therefore positive, subject to T-04 and
T-05, which are about *rates and timing*, not about whether the
structure can be built.

## 3. Functional correctness — the algorithm is standard; the spec has gaps

### 3.1 What is right

Provider/alternate/base selection, saturating counter updates,
disagreement-only useful updates, mispredict-only allocation with
weak actual direction, always-updated base, and D6 provider-only
withholding are all textbook TAGE (S17 in the spec's own terms) and
are mutually consistent: no rule contradicts another, and no rule
requires a table the geometry does not provide. The atomic four-write
acceptance rule is the correct shape for a multi-table update — it
prevents a partially applied training event, which is exactly the
failure a per-array acceptance rule would allow. The base carrying no
tag and no useful bit is correct, not an omission. The terminal-only
checkpoint is a legitimate economy *provided* the interior recompute
is sound, which is the subject of T-01.

### 3.2 Findings

#### T-01 — HIGH (spec gap): interior-member training correspondence is unproven

§1.6.2a §3 stores only the terminal's provider/alternate and
recomputes interior members at resolve from the checkpoint path and
the member key, reading "provider/alternate counters, current useful
bits, allocation candidates and the base counter from the tables at
resolve, never from the checkpoint." That sentence is doing more work
than it admits. Provider *identity* — which table's counter to step,
which entry's useful bit to move, which tables are allocation
candidates — is a function of tag matches at predict time. Between a
branch's prediction and its resolve, other branches resolve and may
allocate into the very entry that was the younger branch's provider:
allocation targets the two longest non-useful tables, and nothing in
§1.6.2a forbids an allocation landing on a pending younger branch's
provider entry. At resolve, the recomputed provider can then be a
different table (or the base) from the one that actually predicted,
and training steps the wrong entry, moves the wrong useful bit, and
allocates from the wrong candidate set.

The terminal is immune: its snapshot is stored. Interior members —
up to 15 of the 16 slots in a window — are not. This is not the same
as the gshare case, where a counter index is a pure function of
(key, retained GHR) and updating "the counter at that index" is
well-defined even if intervening resolves moved it: a shared counter
has no identity beyond its index. A TAGE provider does.

Two defences are available, and the spec gives neither. (a) Argue
that resolve order plus the allocation rule prevents the overwrite —
that would need a proof, since §3.8's own ordering note *accepts*
that "an older branch's corrective can be seen after a younger branch
already trained" and calls that pollution accepted and counted. That
doctrine covers counter drift; it has not been shown to cover
provider-identity substitution, which changes *which* entry is
trained, not just its value. (b) Store the per-member provider
snapshot through finalize — the stage-3 snapshot already exists per
slot, so this is a carriage cost (16 slots × ~28 bits per in-flight
window, × 4 in flight ≈ 1.8 Kib in the BPU skid), not a redesign.
Either ruling closes the finding; silence does not, because an
implementer following §1.6.2a literally will build the recompute and
inherit the race. Severity is high for the *spec's* functional
correctness claim, not for architectural correctness: a wrongly
trained provider still only mispredicts later branches, which resolve
and squash correctly.

#### T-02 — MEDIUM (spec inconsistency): path write and restore order is stated three ways

Three statements in the proposal and its couplings do not agree on
when the checkpoint path is written or what finalize does to it:

1. §1.6.2a §3: "the path and GHR at allocation (or the in-flight
   commit), and the terminal provider/alternate/useful/sat/base at
   stage 4" — path written early, from the pre-window image.
2. §1.6.2a §6, stage 4: "`front ← lookahead`; the checkpoint payload
   receives the 80-bit path" — path written late, from the
   post-prediction lookahead.
3. §3.9 finalize: "advance front GHR / path history with the FINAL
   direction bits, program order" — path advanced by *direction bits*,
   while the TAGE path advances by *PC shifts* (10 bits per branch),
   and §1.6.2a §6 says finalize is `front ← lookahead`, not an
   advance at all.

These cannot all be the rule. If (2) overwrites the allocation path
with the lookahead path, then a squash that restores from that
checkpoint reintroduces the mispredicted branch's PC into the path —
the restore would restore the wrong history. If (1) is authoritative,
(2) must be read as "the payload becomes complete at stage 4" rather
than "the path is written at stage 4," and (3) must be explicitly
overridden for the TAGE path (direction-bit advance is the GHR's rule,
not the path's). The fix is one paragraph naming the authoritative
order — allocation path is the restore base, stage 4 writes terminal
fields only, finalize for the path is `front ← lookahead` — but until
it exists, two implementers will build different restore behaviour
from the same spec. This also interacts with §3.9's exact-restore
argument (`lookahead ← front` is exact because elders' pushed bits
equal their final bits): for the path, that argument holds only if
the restore base is the pre-window path, which is exactly what (1)
says and (2) appears to contradict.

#### T-03 — MEDIUM (spec gap): useful bits have no aging or reset policy

Useful is 2-bit saturating, moved only on provider/alternate
disagreement, and allocation requires a *not-useful* entry. An entry
that is always the provider and always right therefore stays useful
forever: nothing in §1.6.2a ever clears it. Classic TAGE avoids the
resulting allocation starvation (uroom collapsing to 0, so
mispredicts allocate nowhere and the predictor stops learning new
patterns) with a periodic useful reset. The spec's disagreement-only
rule does not substitute for one, because disagreement is precisely
what a permanently-useful entry stops producing — once it is useful
and right, it never disagrees. The consequence is accuracy
degradation over long runs, not a hang and not a wrong prediction:
the provider and base still answer. But a spec that defines an
allocation rule whose precondition can become permanently false, and
never says what happens then, is incomplete. Either add a reset
policy (period, scope — per table, global, or on allocation
failure) or argue, with a bound, that useful-down events suffice in
this geometry. The argument would need to address the
always-right-provider case directly.

#### T-04 — MEDIUM (spec gap): train backpressure has no caller behaviour

§1.6.2a §5 states `train_req.rdy()` is true iff all four target
banks' 2-entry buffers have room, and that acceptance enqueues all
four writes atomically. It never states what the caller does when
`rdy()` is false. The general D5 law for this design is that a lost
counter update is unrecoverable, so a buffer *refuses, never drops*
(BPU §7.1 `cpred_train_buf_depth` row) — but §3.8's resolve is a
one-per-cycle sequential chain with no stated train-retry leg, and
§1.6.2a does not import the D5 refusal rule explicitly for the
four-write event. The implementer must therefore choose between
stalling the resolve (which interacts with §3.8's ordering and the
one-resolve-per-cycle budget), counting the event as
`cpred_l2_train_skid_full` and dropping it (which D5 forbids for
counter updates), or deferring it into a skid (which is a new
structure with its own ordering rules). A related rate question is
unstated: on 1RW banks, a train is a read-modify-write needing two
port cycles, window reads arrive every cycle, and the buffer depth
is 2 — the spec gives no drain bound and no worst-case resolve stall
under continuous window traffic. The atomicity rule is good; the
refusal rule is missing.

#### T-05 — MEDIUM (hardware): stage 3 has no timing budget

Stage 3 does, in one cycle: 144 × 12-bit tag compares, 16 × 9
longest-match priority selections, 16 final-counter muxes, and
terminal snapshot assembly, plus the BPU snapshot query. Stage 1's
work (8 xor-folds of the path, once per window, plus per-slot
bank/within XORs) and stage 2's work (144 banked SRAM reads, one per
active bank) are both lighter. The spec presents the four stages as
if they were balanced — R-D's §6.2 note in the earlier review already
flagged stage 3 as the imbalance to watch — but gives no frequency,
no cycle budget, and no logic-depth estimate for any stage, so
"four stages" is a latency claim without a timing argument. The
structure is feasible in principle (a 12-bit compare is shallow, a
9-way priority is ~4 levels, a counter mux is shallow), and the
registered stage-2 outputs (144 × {tag 12 + entry 17} = 4,176 bits
≈ 4.1 Kib of flops) are affordable — but those numbers should be in the spec,
because if stage 3 does not close timing, the remedy is splitting
select into two sub-stages, which changes `predict_latency` from 4
to 5 and therefore changes the transport bound, the skid depth, and
BAC §9. That decision must be made at spec time, not discovered
during implementation.

#### T-06 — LOW (spec completeness): checkpoint payload size and per-thread scope are unstated

§1.6.2a §7 calls the payload "a fixed-width payload of the compact
map plus a valid bit" without giving the width. Summing its own
table gives ≈168 bits + valid per entry; with `CkDepth = BBRowDepth`
(default 32, BPU §7) that is ≈5.4 Kib per thread, and the L1
checkpoint store widens from 20 bits (GHR only) to ~169 bits whenever
TAGE is configured — the spec says the path fields are zeros for
gshare/bimodal instances, which implies a single widened store, but
never says so or sizes it. Likewise, the `front`/`lookahead` path
registers are never stated to be per-thread, although BPU §7.1 says
state is per-thread everywhere. Both are one-sentence fixes.

#### T-07 — LOW (spec completeness): port shapes and interior-snapshot carriage are unstated

§1.6.2a §8 lists `window_at`, `train_req`, `counter_at`, a snapshot
query, and path/checkpoint readers without message shapes, unlike
BPU §§1.7/1.8 which give shapes for every other port. In particular,
`counter_at`'s purpose (L1 fill? L2 triple?) is never stated, and the
carriage of the 16 per-slot stage-3 snapshots through finalize is
never placed: BAC's in-flight record is `{in_flight_id, window_base,
tag_image, saved_tos}` and has no per-member snapshot field, so the
§3.9 per-member counter install ("installed values are the L2
stage's own, carried from the read it performed") must ride in the
BPU's own skid, not the BAC record — but §1.6.2a never says that.
This is a completeness gap, not a design error: the values exist at
stage 3 and the fill needs them at stage 4, so *some* structure must
carry them, and the spec should name it.

#### T-08 — INFO (accuracy, not correctness): history and tag design choices are unjustified, not wrong

Three choices affect accuracy but not correctness, and the spec
states none of their rationales: (a) history lengths are in *bits*
of path, so the first two tables use less than one branch of history
(L=4, 8 bits against 10 bits per branch) and act as near-PC-indexed
tables overlapping the base — legitimate, but the spec should say
that is intended; (b) the path carries PC bits only, no outcome bit,
so two histories differing only in the outcomes of the same PCs are
indistinguishable — consistent between predict and resolve (both
shift the same PCs), so it cannot mispredict by inconsistency, but
it is strictly less discriminative than outcome history and the
spec never justifies the trade; (c) `G_i = rotl10(H_i, i)` decorrelates
tags across tables, but the tag's top 2 bits are just group bits
(`tag = (group ^ G_i) & 0xFFF` with `G_i` 10 bits), so branches
sharing low PC bits and history alias in the tag by construction.
None of these is a defect. All three are reasons the spec cannot
support an accuracy claim, and the spec wisely makes none — but a
phase-2B plan should include an accuracy comparison against the
shipped gshare L2 on the same streams, or TAGE will be built on
faith that a standard algorithm name implies a win at this geometry
(8 × 1024 entries is small for TAGE; the win is not automatic).

#### T-09 — MEDIUM (documentation, confirmed): the implementation is overclaimed and BAC §9 under-specifies it

This consolidates the reviewers' configuration points, all confirmed
against the current tree:

- **BPU §1.6.2a §8, present tense:** "`TageV2CL` (`o3/tage_v2_cl.py`)
  implements the L2 direction engine's `window_at`, `train_req` and
  `counter_at` ports…" No such file exists and the construct raises
  on TAGE. The BPU header's model-file list carries the qualifier
  "(phase 2B)", which softens it there; §8 has no qualifier and is
  the defect. Fix: "will implement (phase 2B target)" in §8, matching
  the section's own scope paragraph ("the current model rejects
  `TAGE` until the phase-2B implementation lands").
- **BAC §9, missing TAGE row:** BAC §9 lists `L2Enable /
  predict_latency` as false / 2, the shipped-L2 default. There is no
  TAGE row, so a configurator following BAC §9 alone would set
  latency 2 with TAGE and get a BPU rejection at construction — a
  confusing failure, not a silent wrong answer, but a failure the
  spec should prevent. Fix: add the row (`L2Enable = true`,
  `predict_latency = 4`, in-flight bound 4) or state that TAGE is
  not a BAC configuration until phase 2B. Note the correction to
  the earlier review framing (consolidated V-18, R-3): 2 is *not*
  "wrong for TAGE"; 2 is the shipped default and 4 is the TAGE
  exception. The defect is the missing row, not a wrong default.
- **`params.py:191`, stale comment:** `BPULatency = 1  # Default
  single-cycle; set to 2 for TAGE`. Both numbers are wrong for TAGE:
  TAGE is an L2 engine with `predict_latency = 4`, not a
  `BPULatency = 2` configuration, and `BPULatency` is the one-cycle
  configuration's knob. Fix the comment to point at
  `predict_latency = 4` under `L2Enable`, or delete it.
- **What is *not* inconsistent:** BPU §7.1 already states TAGE
  requires 4 and that the construct rejects any other value, and
  `params.py:217` already says `"TAGE" -> phase 2B (raises)`. The
  overclaim is localized to §8/header and BAC §9, not systemic.

#### T-10 — INFO (positive): what checks out and should not be re-litigated

For the phase-2B implementer, the following were verified and need
no further debate: the rejection behaviour itself (raising on TAGE
rather than silently building a bigger gshare is correct, per
`bpred_unit_v2_cl.py:144-147` — a silent fallback would have made
every TAGE run read a gshare while claiming otherwise); the
transport fit (latency 4, bound 4, one FT/cycle, §1.8 provisional/
finalize shapes unchanged); abstention and `L1 ⊆ L2` inheritance
from §3.9 (an empty L2 window abstains and adopts stage 1's triple,
it does not veto); the D6 provider-only withholding logic (withheld
writes are exactly the ones that would not change state); and the
decision to keep the checkpoint list in the L1 cPred rather than
giving the TAGE a second list (which would have duplicated the
truncation/release logic and invited divergence).

## 4. Consolidation and validation of the other reviewers' TAGE points

The five source reviews (R-A…R-E in the validated consolidated
review's naming) say very little about TAGE beyond scope, because
all five were instructed to exclude it as an implementation. What
they do say was checked against the spec and the tree:

| Point | Source | Validation |
|---|---|---|
| TAGE is out of scope / not implemented; `tage_v2_cl.py` does not exist; BPU rejects the TAGE config | R-A (scope note), R-B (exclusion), R-C (scope + C-5), R-D (scope), R-E (scope) | **Confirmed.** File absent, rejection present (`bpred_unit_v2_cl.py:244-256`), default `"gshare"` (`params.py:217`). R-C's C-5 ("absence is as expected") is the right framing: this is a deferred phase, not a missing piece of the shipped configuration. |
| The multi-cycle transport is implemented and tested even though the TAGE engine is not; the model rejects TAGE rather than silently substituting | R-E (§3.2 area, §5) | **Confirmed.** The transport (provisional → finalize, retry, lookaheadPC) is implemented for gshare/bimodal L2 and tested; the TAGE rejection is a distinct, correct behaviour. This is why T-10's transport-fit verdict is available at all. |
| BAC §9 lists `predict_latency = 2`, TAGE requires 4, BPU rejects other values; BPU §1.6.2a §8 overclaims `TageV2CL`; `params.py` comment says "set to 2 for TAGE" | R-D L-3 (3 parts) | **Confirmed with one correction** (see T-09 and consolidated V-18 / R-3): part 1's framing ("BAC §9 is wrong for TAGE") is overstated — 2 is the shipped default, the defect is the missing TAGE row. Parts 2 (BAC-level gating) and 3 (§8 overclaim, params comment) are confirmed as stated. |
| BPU §1.6.2a gives four TAGE stages but stage 3 is the imbalance to watch; the 4-stage latency should not be presented as if stages were balanced | R-D §6.2 | **Confirmed and expanded** as T-05: 144 tag compares + 16 × 9 priority + snapshot assembly in one stage, with no timing budget anywhere in the spec. |
| TAGE configuration is not gated at the BAC level | R-D L-3 part 2, consolidated V-18 | **Confirmed.** BAC §9 has no TAGE row and BAC itself never rejects TAGE; the rejection happens only at BPU construction. Whether BAC *should* gate it is a layering choice (BAC §9 is a parameter table, not a construct), but the table must at least carry the row so the failure is not a surprise. |
| (No reviewer) evaluated the TAGE algorithm, geometry, training, checkpoint, or pipeline in substance | all five | **Not a criticism of the reviewers** — all five were instructed to exclude it. This file is the first substantive evaluation, which is why its findings are numbered T-01…T-10 rather than folded into the V-series. |

No reviewer point was refuted outright. The only correction is the
V-18/R-3 framing correction above (missing row, not wrong default),
which the consolidated review already records.

## 5. What phase 2B must do before implementation starts

In order, not as a wishlist:

1. **Rule T-01** (interior training correspondence): either store the
   per-slot provider snapshot through finalize or prove the overwrite
   cannot happen under resolve order + allocation rules. Do not
   implement the recompute as written without one of these.
2. **Rule T-02** (path order): one paragraph naming allocation path
   as the restore base, stage 4 as terminal-fields-only, and the
   TAGE path rule as overriding §3.9's direction-bit advance.
3. **Specify T-03 and T-04** (useful aging; train refusal behaviour
   and drain bound). Both are small additions to §1.6.2a §5.
4. **Budget T-05** (stage 3): give a logic-depth or cycle budget for
   stage 3, or split select and accept `predict_latency = 5` now,
   with the transport bound and BAC §9 updated to match.
5. **Fix T-09** (documentation): §8 tense, BAC §9 TAGE row, params
   comment. These are one-line fixes and should not wait for phase
   2B code.
6. **Then** implement against §1.6.2a §9's own test list (index/tag
   and bank conflict-freeness, path folds and restore, tables and
   buffers, provider/alternate/base, useful and counters, allocation
   and `uroom`, D6 provider-only, snapshot and checkpoint map, atomic
   four-write train, four-stage timing, composed TAGE-L2 with L1,
   triple/retry/fill/abstention/`L1 ⊆ L2`, ELF streams, `cl_checker
   --fv-strict`, spec-law scan), plus two tests this review adds:
   an interior-member provider-overwrite test for T-01's ruling, and
   a long-run useful-saturation test for T-03's policy.

## 6. Sources

- BPU v2 spec §1.6.2a (the proposal), §§1.6.2 (fold/bank contract),
  1.8 (transport), 3.8 (resolve training), 3.9 (finalize/retry/fill),
  7/7.1 (parameters, including the TAGE row), §0 I1 (checkpoint
  parity).
- BAC v2 spec §9 (parameters, missing TAGE row), §4.6 (multi-cycle
  generation loop), §1.8-adjacent transport couplings.
- `bpred_unit_v2_cl.py:138-147, 216-259, 723-767` (rejection, L2
  engine selection); `params.py:191, 212-217, 235-238, 254, 263-273`
  (defaults, L2 geometry, legacy TAGE knobs); `gshare_v2_cl.py`
  (checkpoint reader interface the TAGE would reuse).
- Status board (`docs/status.md`, 2026-10-28 entry: §1.6.2a written,
  docs-only, no model change; phase-2B plan under task #138).
- Source reviews: R-A (`review_2026-10-28-bac-v2-spec-cl-independent.md`),
  R-B (`...-independent-comprehensive.md`), R-C
  (`...-consolidated.md`, C-5), R-D (`bac-v2-spec-cl-review-2026-10-28.md`,
  L-3 and §6.2), R-E (`...-main-agent-review.md`), and the validated
  consolidated review (V-18, R-3).
- Referenced but not in this tree and therefore not verified here:
  ADR-0049 §10/§11, ADR-0050, and `2026-09-26-plan-set-l1-l2-tage.md`
  S2/S3/S13–S17/S20/S21b. If those documents contradict §1.6.2a on
  any point above (notably the path-write order in T-02), the ADR /
  plan-set governs and §1.6.2a must be corrected to match it, not
  the other way round.
