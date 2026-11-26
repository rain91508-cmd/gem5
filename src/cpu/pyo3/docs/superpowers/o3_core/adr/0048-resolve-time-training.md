# ADR 0048: Resolve-Time Training — One Predictor-Write Event, Read-First Ports

**Status: Accepted (grilled 2026-09-26).** Plan:
[`2026-09-26-plan-set-resolve-training.md`](../../plans/2026-09-26-plan-set-resolve-training.md).
Supersedes `BPredUnit_CL_v2_Block_Spec.md:577-579` (the commit-mode/TAGE
training claim) and amends ADR-0021 §4 (the one-image claim). Prerequisite for
ADR-0021's L1/L2 configuration.

> **Modified by the L1/L2 grill (2026-09-27/28),**
> [`2026-09-26-plan-set-l1-l2-tage.md`](../../plans/2026-09-26-plan-set-l1-l2-tage.md):
> **ruling S6 reverses this ADR's §3 `install_arms` residency suppression** (and
> with it Step 1's ruling R8, which had kept it): a resident direct conditional
> installs when its record is **stale**, not never. The training column of §3's
> table is unaffected — only the install arm. **Ruling S21** adds the 2-byte slot
> fold to the index this ADR's §4 argument relies on; the argument is unchanged
> because the fold is a pure function of the key, applied identically at predict
> and at resolve.

## Context

v2 trains its predictors on **mispredictions only**. The sole reachable cPred
write is `_do_squash` step 1 (`o3/bpred_unit_v2_cl.py:1712-1745`,
`squashed=1`). The commit arm at `:1555-1566` is structurally dead:
`SUPPORTED_TRAIN_MODES = ("squash",)` (`:131`) raises at construct otherwise,
and its payload fields have no producer on the frozen `BPUUpdateReq`. So a
correctly predicted branch produces **no event at all**, and a counter can only
ever move when the predictor was wrong — it can never *strengthen*.

Survivable for gshare; fatal for TAGE, whose mechanism is provider-counter and
useful-bit strengthening on the correct-but-disagreed case — exactly the case
with no event. ADR-0021 §9 puts TAGE at cPred-L2, so the multi-cycle
configuration cannot be built or evaluated on this substrate.

Two written claims were checked against the code and are superseded here:

- **`:577`** — "members are trained at resolve, including leading members".
  False: `_kcnt_of`/`_gprime_of` (`:1748-1755`) fold leading members into the
  **history** and write **no counter** for any of them. History is not training.
- **`:579`** — "commit mode is required for TAGE (per-member path bits live only
  on the branch event)". The path-bit premise is false (§4: an interior
  member's index is derivable), and the direction premise is moot once the
  resolve event exists. Commit-mode training is deleted, not implemented.

## Decision

### 1. The resolve event

A branch resolution becomes a frontend event. It carries the **resolved**
outcome, not the prediction:

```
BranchResolve = {
  valid, tid, rob_idx, gen,             # identity: ADR-0009 tag, NOT seqnum
  pc, inst_size, branch_type,
  is_call, is_uncond,
  taken, target,                        # resolved outcome
  bb_idx,                               # the row that predicted it
  mispredict                            # selects squash+reapply, not training
}
```

No `pred_taken`/`pred_target`: the BPU holds the prediction in the row, and a
second copy on the wire re-creates the `pred == 0` sentinel ambiguity
ADR-0042/0047 exist to prevent. No correctness bit is needed for training
either — residency answers it (§3) — but `mispredict` rides along because it is
what *additionally* triggers the corrective.

Identity follows **ADR-0009**: `(rob_idx, 2-bit window-generation)`, because
"bare mod-M rob_idx distance is unsound" and seqnum is now diagnostic payload
only. **This ADR reads no seqnum anywhere.** (A seqnum-compare validity check
was drafted and withdrawn: it would reinstate a dependency the in-flight
seqnum-removal program is deleting.)

### 2. One writer; training vs re-application

The resolve owns **predictor training**: the cPred counter write and the §3.5
BTB install. `_do_squash` step 1 is deleted. The corrective keeps **anchor
validation, row/checkpoint truncation, the GHR restore (`_gprime_of` +
`set_ghr`), and re-application** — the RAS push/pop (step 6, `:1820`) and
`iPred correct` (step 7, `:1842-1856`).

The line is not "state write" but *why* the write happens: steps 6-7 re-apply a
known outcome to speculative state the squash just destroyed, and their position
**after** step 5's truncation is load-bearing (the fresh RAS checkpoint must land
immediately after the anchor, §2.4/R12). Training has no such dependency — the
row and its image are at their most valid *before* a truncation.

Consequence: double-training is impossible by construction (the events are
disjoint), so no dedup mechanism and no `trained[]` state is added.

### 3. The training predicate

Training and installing are gated by **BTB residency after the event**. At the
resolve, against `R = rows[bb_idx]`, `off = (pc - R.ft_wbase) >> 1`:

```
resident_now = (window(pc) == R.ft_wbase) and ((R.ft_bitmap >> off) & 1)
install_arms = resolved_taken and not (class DirectCond and resident_now)   # §3.5 1-5b
trains_cpred = conditional_class(pc) and (resident_now or install_arms)
```

*(Install arm superseded by ruling S6 — `install_arms` additionally holds when the
resident record is **stale** (`record.target != ev.actual_target` or
`record.br_type != ev.class`); `trains_cpred` is exactly as written here. The
normative form is BPredUnit v2 §3.5/§3.8.)*

| Case | Trains cPred | Installs BTB |
|---|---|---|
| Resident member, correct NT | **yes** (pulls toward weak-NT) | no |
| Resident member, correct taken | **yes** (saturates) | ~~suppressed by 5b~~ **only when the record agrees** (S6) |
| BTB-miss, resolves taken | **yes** (seeds the counter the install asserts) | yes (allocate) |
| BTB-miss, resolves NT | **no** | no |
| Always-taken class | **no** (counter unreadable) | yes (conditions 3-4) |

`resident_now` **reuses** the condition-5b primitive — window compare *before*
the bit test, because `_member_ft_off` clamps an out-of-window PC to offset 0
and would read another branch's bit.

Two exclusions are asserted, not asked:
- **Conditional-class only**: `:57-61` — "an always-taken class is forced 1
  regardless of what its counter says", so writing its counter is dead.
- **No history mutation** at the resolve: the FT's speculative advance happened
  at predict and the corrective repairs it.

### 4. Interior members need no new machinery (verified)

`gshare_v2_cl.py:198-206` reads `ghr = s._state_ghr[tid]` **once** and derives
every member's index from that one image (`_counter_index(keys[i], ghr)`), and
I1 asserts the row's stored image equals the live register at predict. So
`row.ckpt_idx` + `_last2byte_key(pc, size)` reproduces the predict-time index of
**any** member, not just the terminal's. This is why "every resolved member
trains" needs no per-member history notion — and why `:579`'s path-bit premise
was false.

### 5. Placement: carrier, assembler, priority

- **Carrier = the existing chain** FUPool → WriteBack → IEW → Commit → backward
  bus → BAC → BPU. No new block-to-block edge, preserving ADR-0004 (BAC's bus
  merged into the backward control bus). Beyond convenience: sharing a carrier
  fixes the resolve/corrective order *by construction*; separate paths let a
  train land after the squash that truncated its row, which reads as an I1
  violation and double-counts a write.
- **Assembler = Commit**, joining the ROB through a new **O(1) `rob_peek`** —
  `_phys_index(tid, rob_idx)` then a self-check `entry.rob_idx == rob_idx`.
  `rob_find` was rejected on cost, not on keying: P8 already re-keyed it to
  `rob_idx` (`rob_cl.py:810-812`), but it walks `for i in range(rob_size)` from
  the head, which is an O(ROBSize) scan per resolve at branch rate — the rare
  corrective lookup can afford that, the training path cannot. `rob_idx` already
  reaches IEW from WriteBack (`iew_cl.py:170-182`), and the ROB retains
  `ri_inst_bb_idx`/`ri_inst_pred_pc` (`rename_cl.py:793,813`), so no
  instruction/bundle widening is needed.
- **Commit is the only drop site, and the rule is keyed on *whose* squash it
  is.** A squash and a resolve are both born in Commit, so there is no
  cross-block in-flight window. But a mispredicting branch fires **both**
  WriteBack handlers from one completion scan, so its resolve rides its own
  corrective's message: suppressing on "a squash was published this cycle"
  would leave mispredicts untrained, which is this ADR's defect inverted.
  Implemented in `commit_cl.py`'s resolve block: drop only when the squash names
  a different (`rob_idx`-mismatched, older) instruction, or when the thread is
  `TrapPending`.
- **Priority**: the resolve is a **branch inside the existing BPU entry method**,
  not a second `@update_once` — predict/resolve/corrective/commit remain one
  sequential chain, so no new `U<U` edges are introduced. Only BAC grows a leg.
  Within a cycle: **resolve before corrective**.
- **Commit is the only legitimate drop site.** WriteBack's pre-scan
  (`write_back_cl.py:560-595`) and squash-boundary filter (`:586-589`) already
  discard wrong-path completions, so nothing that reaches BAC should be stale.
  **Amendment (2026-09-29): this premise is FALSE at the squash-publication
  boundary — see the amendment at the end of this file.** The unqualified
  "nothing that reaches BAC should be stale" is replaced by the drop
  classification; Commit remains the only legitimate drop site, but it is now
  also the only site that can *observe* the stale population.
- **Supersession note (2026-11-26): ADR-0057 supersedes this section's
  carrier decision on both hops** — slot co-presentation + Commit assembly
  order + BAC leg order replace carrier co-travel for ordinary resolves.
  "Commit is the only legitimate drop site" is **amended**: BAC is the
  second legitimate drop site, for the counted classes only (filter
  verdict, drop_oldest, drop_arrival, stale — including release
  invalidation). And for the winning mispredict, co-travel is partially
  restored: its training rides in the IEW→Commit squash slot (ADR-0057
  §6 ride-along). Commit remains the only wrong-path authority at
  assembly time.

### 6. Failure law

A resolve naming a row that is absent, sentinel, or unreachable **raises** in
BAC, through the same `_anchor_or_fail` as a corrective (per the absolute anchor
law): name the stage, pc, `bb_idx` and the row state. Same for a stale
`(rob_idx, gen)` tag at the join. Rationale: every legitimate row-death path is
filtered upstream, so a raise is a bug report — and training is the only
mechanism in the model whose *absence* no correctness test can detect (§8).

### 7. Ports: 1R1W, read-first, counted

Predictions happen every cycle; resolutions now write counters at up to the
branch rate (`IssueWidth_Branch = 1`, `params.py:220` — one resolve/cycle, so a
single pending slot and no new backpressure surface). The cPred counter table is
declared **1R1W with read-first semantics**: a same-cycle read+write at the same
index gives the predict the **old** value and the write lands next cycle — an
SRAM's behaviour, and the same "visibility 1 cycle after accept" convention as
§3.5's BTB. Same-index collisions are **counted, never asserted**: the event
that creates the hazard is the event that defines the model. This budget also
makes ADR-0021 §5's in-flight accounting well-defined, which is why it is
declared here rather than deferred.

**Supersession note (2026-11-26):** the one-resolve-per-cycle premise
above (`IssueWidth_Branch = 1`) is superseded at the BAC boundary by
ADR-0057 — `IssueWidth_Branch = 2` and presentation is a machine-wide
`IssueWidth_Branch` trainings per cycle, metered by BAC's buffer. The
BPU's internal consumption of one resolve per thread per pass survives,
as does this section's 1R1W read-first cPred declaration.

### 8. Acceptance gate — why correctness tests cannot cover this

Training never redirects control flow, so `rv64ui-p-*` passes identically
whether the resolve arm exists. That is the `dec_bpu_btb_miss` shape (field with
no producer, arm with no test, both green). Therefore:

1. **Value pin**, non-vacuous by construction: a stably-taken conditional's
   counter must reach the saturating maximum (`gshare_v2_cl.py:549` caps at 3;
   taken threshold `>= 2` at `:206`). Unreachable under mispredict-only
   training.
2. **Census** `resolve_train_count` **plus a sever-it proof**: cutting the
   resolve arm drives it to 0 with every other suite green.
3. Predicate coverage for all three training arms; ordering pins (same-cycle
   resolve+corrective → one write; dead row → raise; stale tag → raise).
4. **Install-count equality** before/after the §3.5 move, to prove that move is
   timing-only (see §9).
5. Mispredicts-per-branch and FT/cycle are **reported, never gated**; a perf
   threshold cannot distinguish a real mechanism from one that rewrites the
   corrective's value.

## Consequences

**Accepted, not overlooked:**

- **Wrong-path training grows.** Resolving an older branch's mispredict flushes
  younger branches, and any that resolved first have already trained. The
  present design has the same exposure on a smaller population (it trains
  wrong-path branches that reach a corrective), so the delta is quantified by
  its own counter rather than gated. Without that counter, "training got worse"
  and "training got polluted" are indistinguishable in the census.
- **§3.5's move is timing-only, and that was checked.** Its allocation arms
  (conditions 2, 3) both mean "resolved taken after a not-taken prediction",
  hence always mispredicts, hence already produced a corrective; a resident
  branch's install rewrites a target it already holds. So no install is gained
  or lost — only issued 1-2 cycles earlier, which ADR-0021 §7's
  install-visibility gate prefers.
- **Consequence (b) stays open by ruling.** The resolve now carries the
  mispredict bit, which *could* replace 5b's row derivation and close the
  resident-wrong-target hole. Rejected twice: after §3.6's in-place slot reuse a
  resident target is correct by construction, so the arm would add per-resolve
  traffic for an impossible case. First suspect if a DirectCond re-mispredicts
  with a stable, non-evicting window.
- **Decode retains install authority** and trains nothing (no resolved outcome
  exists at decode). Double-install is impossible because §3.6 reuses the slot
  in place.
- `cfg_cpred_train_mode` and `CPredTrainReqV2.squashed` are **deleted**, along
  with the commit-mode `xfail(strict=True)` test (deleted, not inverted).
- `updateBTBAtSquash` becomes a misnomer and is renamed to a resolve-time knob.

**Step 2 unlocks.** ADR-0021's deferred allocation assumes a train can be
*held* to finalization. That is only expressible once training is an event of
its own; on the corrective-only design it was inseparable from the squash. This
ADR also corrects ADR-0021 §4: with a path-history TAGE there are **two**
images, two checkpoint lists and two restore paths — "one stored image serves
both predictors" holds for gshare's narrow slice only.

**Related:** ADR-0047 (substrate), ADR-0021 §4/§5/§7/§9 (consumer and
beneficiary), ADR-0042 (conditional-only history), ADR-0009 (identity tag),
ADR-0004 (single event stream into BAC), `plan-set
2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`.

## Amendment (2026-09-29) — the squash-publication boundary, the stale resolve

**Defect.** CI reported 4× `rv64mi-p` ERROR (suite p-, exit=None). Locally all
four are ONE defect: a wrong-path branch that was already **issued** (out of the
IQ) when an older mispredict's squash published completes 1–3 ticks later,
slips WriteBack's wrong-path filter, and WB emits BOTH a stale mispredict report
and a branch resolve for a slot the ROB squash walk has already marked
`is_squashed`. IEW attaches the resolve to the branch's own stale mispredict
message, so §5's own-squash arm (correctly) lets it through, `rob_peek` misses,
and §6's failure law raises (`commit_cl.py`, the §5 resolve assembly).

**Why §5's premise fails (the root cause).** The execution-side wrong-path
bound (`max_sn_pos`) was computed from entries still **resident in the IQs**.
An issued instruction is no longer IQ-resident, so it was excluded from the
bound exactly when it mattered. The remaining cover — WB's 1-cycle pending
insert-mark and its `state_squash_*` window — auto-clears on in-flight drain and
is bounded by the same snapshot. A completion landing after publication slips
all three. This is structural (latent since this ADR landed; the N-wide commit
re-timed its exposure), not a race in the "unreachable" sense §5 assumed.

**Decision.**
1. **The wrong-path bound is the ROB tail at squash time — not IQ residency.**
   Commit exports `bc_rename_squash_tail_pos[tid]` = `alloc_count - 1` at every
   squash origin (trap / `squashAfter` / IEW corrective); IEW latches it with
   the boundary position and passes it as the `max_sn_pos` upper bound on the
   EXISTING `ic_squash` fan-out (no new bus/edge; FUPool's range guard consumes
   it unchanged). The walk kills `(boundary_pos, tail_pos]`; recovery-path
   bundles are allocated after the redirect and sit above `tail_pos`, so they
   survive by construction.
2. **WriteBack's window is HELD while the thread's walk is active.**
   IEW forwards `bc_iew_rob_squashing` to a new WB input
   (`ic_rob_squash_hold`); the auto-clear in `up_clear` step 5 is gated on the
   level being low, and the step-1 insert-mark spans the held window. Safe
   because positions are monotone: a post-squash completion (`alloc_no >
   tail_pos`) never falls inside `(pos, max_pos]`.
3. **Commit classifies instead of raising unconditionally.** On a `rob_peek`
   miss, the resolve is **counted and dropped** (`_next_resolve_stale_drop`,
   reported not gated) iff its branch position (the same unoffset
   allocation-position domain as the SRE boundary) is **strictly younger** than
   the thread's active/most-recent squash boundary — defined as the minimum
   `boundary_pos` over the thread's SQUASHING SREs via `rob_sre_query`
   (superseding squashes lower SRE boundaries monotonically, ADR 0034 §3.2; SREs
   stay SQUASHING until drain, covering a walk that finished but has not
   drained — the exact window this bug lives in). The raise is **kept** when no
   SQUASHING SRE covers the position (Running, no walk): that is still a true
   identity bug, so §6's failure law is preserved, narrowed to the cases it can
   actually explain. Dropping is semantically exact, not lossy: the walk already
   truncated the branch's BB row, so training it would violate the I1 image
   invariant this ADR's carrier-sharing exists to protect.
4. **Companion half verified — no extension needed.** The same WB report
   carries the branch's own corrective. Traced through the A′ SRE cancel test
   (ADR 0042), it is **rejected** (`sre_rej=1` — the branch's SRE is still
   SQUASHING and `req_pos > boundary_pos`; the shadow seqnum checker agrees,
   `sn_rej=1`, `dis=0` across all gates). Since an SRE cannot close before its
   post-redirect allocations retire, the stale corrective cannot re-anchor a
   walk in the 1–3-tick exposure window; no positional-liveness arm was added.

**Consequence for §5's drop rule.** "Commit is the only drop site, keyed on
whose squash it is" stands, with one added arm: a resolve whose slot is dead
*and* explained by an active/recent walk is a legitimate wrong-path resolve,
counted and dropped; a resolve whose slot is dead with no such walk remains the
§6 raise. Mechanism P2 makes the stale message not exist for the observed
population; the drop arm is the last line of defence for unforeseen ones.

**Evidence.** Merged canonical: 4 mi ELFs PASS (`# HALTED exit=1`) in both pyc
layouts and across ≥5 `PYMTL3_SCHED_PERM_SEED` values; architectural commit
streams byte-identical to pristine (merged = pristine prefix + the tail pristine
never reached before crashing on the same defect); `resolve_train_count` non-zero
(rv64ui-p-bge) with `resolve_stale_drop == 0` post-P2 (the source fix starves
the drop arm — it is exercised as a classification only); block suites green.
Plan-set `2026-09-29-plan-set-mi-resolve-stale-drop.md` (§2 mechanism, §4
validation, §6 rulings D1–D5, §7 verification).
