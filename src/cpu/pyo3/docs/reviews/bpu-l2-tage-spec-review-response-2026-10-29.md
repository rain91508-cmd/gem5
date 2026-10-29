# Response to the L2 TAGE (phase 2B) spec review

**Date:** 2026-10-29
**Review answered:** `bpu-l2-tage-spec-review-2026-10-28.md`
**Subject:** BPU v2 §1.6.2a, with BPU §§1.6.2/3.8/3.9/7.1, BAC §9, `params.py`
**Status:** every finding dispositioned; four rulings recorded and applied to
the spec. The review's "not implementable yet" verdict is revised: T-01 and
T-03 were already ruled in the design record, so they needed spec text rather
than new decisions; R-1/T-02 and T-04 needed rulings and now have them; the
rest are documentation/completeness fixes.

## Verdict

The review is correct on the arithmetic (17.25 KiB tagged + base, 16 active
banks per window, 144 reads, in-flight bound 4), on the bank conflict-freedom
argument, and on the documentation defects (T-09). Its completeness calls
(T-05, T-06, T-07) and its accuracy notes (T-08) are accepted. Its two
highest findings, T-01 and T-03, describe risks that are already ruled and
accepted in **S16/S17 of the plan-set and ADR-0049 §10/§11** — documents the
review reports as not in this tree but which are present under
`docs/superpowers/`. T-02's diagnosis is right, but its proposed authoritative
order (`front ← lookahead` at finalize) is wrong against the shipped gshare
and ADR-0049 §5. T-04 is the review's most valuable hardware finding and is
accepted with an expanded read-port analysis.

The review also misses a structural defect underneath T-02: the 80-bit folded
path image cannot restore or advance the 400-bit path. That is recorded here
as **R-1** and is now ruled.

## Rulings (2026-10-29, user)

1. **Path image — raw `P` + `H_i` in the checkpoint.** The checkpoint stores
   the pre-window raw 400-bit `P` (the restore base) and the 80-bit `H_i`
   image (the resolve's index/tag image). Payload 568 b + valid, rounded to
   576 b with spare. A lossy folded image cannot restore `P`; a closed
   per-table shift-register state (908 b) was rejected as more state and a
   different hash definition for no functional gain.
2. **Path law — allocation image + finalize advance.** The checkpoint's path
   is the pre-window `P` at allocation (`front` before that finalize's
   advance); stage 4 writes terminal fields only; finalize advances `front`
   with the FT's final branch keys and the GHR with the final direction bits;
   the resolve mutates no history (A4); a corrective restores `front.P` from
   the anchor checkpoint and re-applies the leading members' keys + `Z`'s key
   (the path analogue of `g'`); a retry does `lookahead ← front`.
3. **T-01 — keep S16, state the accepted risk.** Interior members remain
   recomputed; the spec now states the overwrite risk, its bound, and why the
   per-member identity is not carried. The review's overwrite test is adopted
   as a behaviour pin, not as a correctness gate.
4. **T-04 — depth 4 + hold/retry + active-bank port rule.** The TAGE adopts
   ADR-0050 D5's L2 per-bank depth (4). A refused atomic event is held by the
   caller and re-offered, never dropped; `skid_full` stays should-never-fire.
   The arbiter lets a buffered write take a bank after at most one read-first
   deferral; if the arrival rate exceeds that drain, the event is held — a
   stall, never a lost update.

## Finding-by-finding

### T-01 — interior-member provider correspondence (HIGH as filed; accepted as a spec-text omission)

The observation is right: a provider's identity is a function of the tag
matches, and an older resolve's allocation can replace the entry an interior
member would have used. It is also exactly the risk **S16** ruled and
accepted:

> "store the terminal's, recompute an interior member's ... accepting the
> standard risk that an intervening allocation moved the entry ... Damage
> when recomputation is wrong is one misdirected counter update on a branch
> that was already mispredicting."

ADR-0049 §10 repeats the rule. The spec now states the rule and the accepted
risk explicitly, including that the recompute trains the table that *currently
matches* (or the base) and that the damage is bounded to that one event.

Two corrections to the review's framing:

- **The alternative is not a 1.8 Kib skid carriage.** The identity must
  survive from finalize to **resolve**, which happens at commit, so it cannot
  live only in the four in-flight skid slots. It is a per-row side structure:
  16 members × 28 b × 32 rows = 14 Kib (1.75 KiB) per thread for the provider
  alone, 28 Kib (3.5 KiB) with the alternate. That is the correct comparison
  against S16's "no per-member state", not the review's 1.8 Kib.
- **"One misdirected counter update on a branch that was already mispredicting"
  understates the event class, not the damage.** The provider counter and
  useful update happen on every resolve, correct included; the intervening
  allocation is what was caused by a mispredict. The bound that matters is
  still one event on one entry, which is why S16 accepts it.

The review's proposed interior-overwrite test is adopted as a behaviour pin in
the 2B plan: an intervening allocation that replaces an interior member's
provider must show the resolve training the current match, not a stale
identity. It documents the ruled behaviour; it is not a correctness gate.

### T-02 — path write/restore order (accepted; the proposed fix is corrected)

The contradiction is real, and there are **four** statements, not three. In
the reviewed text, §1.6.2a §5 had a fourth statement (pre-amendment lines
570-573):

> "The resolve also shifts the actual branch into the path ... This is the
> front-path update; the next stage-1 lookahead starts from it ..."

That is wrong twice: it violates A4 ("resolve mutates no history"), and with
finalize also advancing the path it double-counts the branch. The other three
are the review's: §3's path at allocation, §6's `front ← lookahead` plus a
stage-4 path write, and §3.9's "advance front GHR / path history with the
FINAL direction bits".

**The review's proposed authoritative order is wrong.** "Finalize for the path
is `front ← lookahead`" cannot be the law: with up to four in-flight windows,
`lookahead` is `front` plus every older *and younger* window's predicted keys,
so copying it at the oldest window's finalize jumps the committed path over
the younger windows. The shipped gshare and ADR-0049 §5 implement the
opposite: `front` is advanced at finalize with the final bits
(`gshare_v2_cl.py:986-1006, 1979-1988`; `bpred_unit_v2_cl.py:2728-2742`), and
a retry restores `lookahead ← front` (`gshare_v2_cl.py:379-390, 996-1006`).

The law now written in §1.6.2a §6 (and §7/§3.9):

| Event | Path action |
|---|---|
| Stage 1 accept | `lookahead.P` advances with the accepted FT's predicted branch keys; the in-flight record carries `H_i` (80 b) + GHR (20 b) for the read |
| Finalize (stage 4) | the checkpoint receives the **pre-window raw `P`** (`front` before the advance), the carried `H_i` + GHR, and the terminal fields; then `front.P` advances with the FT's final branch keys, and `front` GHR with the final direction bits. Stage 4 never rewrites the checkpoint path |
| Resolve | no history mutation (A4); reads `payload.H_i` for the index/tag |
| Corrective (§3.4) | restore `front.P` from the anchor checkpoint's raw `P`; re-apply the row's leading members' keys and `Z`'s key in program order (`k_cnt + 1` shifts). The GHR's `g'` carries `Z.taken`; the path carries only PCs |
| Retry | `lookahead ← front` (exact; same as the shipped GHR) |

This also answers the review's §3.9 interaction: the exactness argument for
`lookahead ← front` is unchanged, and the path's restore base is the
pre-window image, which is exactly statement (1) of the review's three.

### T-03 — useful aging (already ruled S17; spec text added)

**S17** and ADR-0049 §11 rule: classic TAGE update policy, **no global useful
reset**, accepted residual risk that useful bits lock onto stale entries, and
"if measurement shows allocation pressure starving new entries, an adaptive
reset returns." The spec now states this, including the measurement trigger.
The review's "add a reset or argue with a bound" is answered by the ruling:
the bound is the measured `uroom = 0` rate on mispredicts plus a long-run
saturation test, both added to the 2B plan. Adding a reset now would be a new
policy decision that the design record deliberately deferred, not a missing
sentence.

### T-04 — train backpressure and port rate (accepted and expanded)

This is the substantive hardware finding. Three corrections/expansions:

1. **Depth.** The spec's 2 entries contradicted ADR-0050 D5's measured L2
   depth **4** ("a bank needs two idle port-cycles per arrival"; depth 4,
   measured peak 1 of 4). The TAGE now adopts 4. The four-write atomic event
   checks all four target buffers; a refusal is held by the caller in §3.8's
   single pending slot and re-offered. The shipped BPU's current
   count-and-drop (`cpred_l2_train_skid_full`, lines 4210-4230) is a latent
   defect for a four-bank event and must be replaced by the hold path in 2B;
   `skid_full` stays should-never-fire.
2. **The read budget is larger than "a RMW needs two port cycles".** An
   interior member's provider identity is recomputed, so the resolve reads the
   entries it must inspect — worst case the eight tagged tables' entries at
   the branch's indices plus the base — and the provider counter is one of
   those reads. The four writes are additional. The spec now states this
   worst case; the 2B plan must count `port_train_defers`/refusals under
   continuous window traffic.
3. **"16 idle banks for writes" does not cover a member's own bank.** A
   member's bank is one of the 16 banks the window read uses. A repeated
   window can therefore present a read on that bank every cycle. The arbiter
   now states the rule: a buffered write takes its bank after at most one
   read-first deferral; the affected window read is deferred one cycle (the D3
   bypass serves a same-cell read, and a different-cell read is re-issued), so
   a repeated window alternates read/write and the pipeline takes a bubble. If
   the arrival rate still exceeds the drain, the event is refused and held — a
   stall, never a lost update. The 2B plan must include the hot-window drain
   test and a held-event non-vacuity test.

### T-05 — stage-3 timing budget (accepted; recorded)

The four-stage design was balanced in the design grill; the estimates were not
in the spec. They now are: stage 1 ≈ 10-12, stage 2 ≈ 10-14 (SRAM 4-6),
stage 3 ≈ 8-13, stage 4 ≈ 6-9 NAND2-equivalent. `predict_latency` stays 4. If
synthesis contradicts the stage-3 estimate, the only allowed remedy is to
split select and raise latency to 5 with the transport bound and BAC §9
updated together. The review's "decide at spec time" is satisfied by recording
the budget and the one legal fallback; the 2B plan owns the confirmation.

### T-06 — checkpoint payload width and scope (accepted; numbers corrected for R-1)

The review's 168 b + valid is the pre-R-1 map (5.25 Kib at 32 rows, in
kibibits). The ruled raw-`P` addition takes the payload to **568 b + valid**
(576 b with spare): raw `P` 400 + `H_i` 80 + GHR 20 + terminal provider 28 +
alternate 28 + `sat` 1 + base 11. At 32 rows that is 18,432 b = 18 Kib
(2.25 KiB) per thread. The L1 store widens to this payload whenever the L2
engine is TAGE; path and `H_i` are zeros for gshare/bimodal. The spec now
states the width, the per-thread scope, and that the width is part of the L1
checkpoint store's contract.

The review's "under-size by 8×" is right for its 168-bit map; the current
widen factor against the 20-bit gshare payload is 28.8×, and it is now written
down.

### T-07 — port shapes and stage-3 carriage (accepted)

§1.6.2a §8 now has a port table: `window_at {keys[16], count, tag_image
{ghr, H_i}} → values[16]`; `train_req {key, taken, ckpt_idx}` with hold on
`!rdy()`; `counter_at {key} → value` (debug/fv only, **not** the fill/triple
source); the snapshot query; `chkpt_ghr_at`/`chkpt_path_at`.

The carriage is placed: the 16 final counters (32 b) and the terminal snapshot
(68 b) are registered from stage 3 into the stage-4 slot. The non-terminal
provider/alternate snapshots are **not** carried, because only the terminal's
reaches the checkpoint; the L1 fill needs only the final counter per member.
So the review's 16-full-snapshot × 4-window estimate (1.8 Kib) is higher than
the structure requires. BAC's in-flight record still needs no per-member
snapshot field.

### T-08 — accuracy notes (accepted as INFO)

- **L=4/8:** intentional. Tables 0 and 1 are near-PC-indexed tables that
  overlap the base by construction; the spec now says so.
- **PC-only path:** a ruled design choice (branch-PC path, 10 b/branch). It is
  consistent between predict and resolve, so it cannot mispredict by
  inconsistency; it is less discriminative than outcome history. The 2B plan
  will include an accuracy A/B against the shipped gshare L2 on the same
  streams; the spec makes no accuracy claim.
- **Tag top bits:** the 12-bit tag carries 10 bits of history decorrelation;
  bits [11:10] are group bits. A deliberate tag-width/alias trade, not a
  defect; no change.

### T-09 — documentation (accepted; fixed)

- BPU §1.6.2a §8: "implements" → **"will implement (phase 2B target)"**, with
  the construct's rejection stated in the same bullet.
- BAC §9: added a TAGE row (`L2Enable = true`, `predict_latency = 4`,
  in-flight 4, phase 2B, BPU raises today).
- `params.py`: the `BPULatency` comment now says TAGE is
  `L2Enable + predict_latency = 4`, not this knob.
- The review's framing correction is accepted: 2 is the shipped default and
  is not "wrong for TAGE"; the defect was the missing row. BPU §7.1 already
  had the TAGE row and was not changed.

### T-10 — positive findings

Agreed; no action. The rejection behaviour, transport fit, abstention/`L1 ⊆
L2` inheritance, D6 provider-only withholding, and the L1-owned checkpoint
list are unchanged.

## R-1 — the checkpoint's 80-bit path is not a path

The review's T-02 asks *when* the checkpoint path is written; the prior
question is *what it is*. The spec defines the state as the 400-bit `P` and
the checkpoint image as the eight 10-bit `H_i` folds. A fold is lossy and not
closed under the 10-bit shift:

- `H_2` (L=16) is `newest_key ^ (previous_key & 0x3F)`.
- After the next branch, the new `H_2` needs the low 6 bits of the branch that
  was newest before — information that `H_2` (and every other `H_i`) does not
  retain.

So the checkpoint could neither restore `front.P` on a corrective nor support
the stage-1 lookahead advance if `H_i` were the state. The ruling is raw `P` +
`H_i`; the spec now says `P` is the state and `H_i` is a derived image. This
is the largest correction to the proposal, and it changes T-06's numbers (as
above). Without it, a squash would restore the wrong history even if T-02's
write order were fixed.

## Changes applied to the spec

- **BPU §1.6.2a:** geometry (raw `P`, 4-entry buffers); §1 (`P` vs `H_i`,
  closure, L=4/8 intent); §3 (snapshot/carriage, checkpoint table with raw
  `P`, S16 accepted risk and cost, payload); §4 (stage-3/4 registers, NAND2
  budget); §5 (D6 write-only filter, 4-entry atomic event + hold, resolve
  port budget, no history mutation, no useful reset + trigger); §6 (path
  lifecycle, corrective, retry); §7 (checkpoint width/scope); §8 (tense, port
  table); §9 (tests).
- **BPU §3.9:** the finalize advance now names the TAGE path's final branch
  keys, and the checkpoint allocation notes the raw `P` from the pre-advance
  `front`.
- **BPU §7.1:** the TAGE row now says 4-entry buffers and the 576 b
  checkpoint.
- **BAC §9:** TAGE row added.
- **`pymtl3/o3/params.py`:** `BPULatency` comment corrected (no model change).
- **`spec_law_scan --dir docs/block_spec_cl`:** clean.

## Deferred to the phase-2B plan (#138)

These are measurements or implementation details, not open design questions:

1. Accuracy A/B vs the shipped gshare L2 on the same streams; no accuracy
   claim in the spec.
2. `uroom = 0`-on-mispredict counter and the long-run useful-saturation test
   (T-03's trigger).
3. Train refusal/port-stall counters and the hot-window drain test; a
   non-vacuous held-event test; `skid_full == 0` gate (T-04).
4. Stage-3 synthesis confirmation; if it fails, the only legal change is the
   latency-5 split (T-05).
5. The interior-provider-overwrite behaviour pin (T-01's accepted risk).
6. Raw-`P` checkpoint restore and corrective re-application; `H_i`-not-state
   pins (R-1/T-02).
7. Checkpoint width/scope and port-shape/carriage tests (T-06/T-07).
8. The 4-entry buffer sizing confirmation against ADR-0050 D5's rate law.

No model code exists yet (`TageV2CL` is phase 2B), so no ELF stream or cycle
gate applies until the model lands. The 2B plan must state its own
per-directory suites and its stream oracle before implementation.

## Sources

- BPU v2 spec §1.6.2a (as amended), §§3.8, 3.9, 7.1; BAC v2 §9.
- ADR-0049 §3/§5/§10/§11 (time domains, finalize order, S16, S17);
  ADR-0050 D3/D4/D5 (port model, sat filter, depth 2/4 sizing).
- Plan-set `2026-09-26-plan-set-l1-l2-tage.md` S2/S3/S16/S17/S21b.
- Shipped model: `gshare_v2_cl.py:379-390, 986-1006, 1979-1988`;
  `bpred_unit_v2_cl.py:2728-2742, 4210-4230`; `params.py:191`.
- The review: `docs/reviews/bpu-l2-tage-spec-review-2026-10-28.md`.
