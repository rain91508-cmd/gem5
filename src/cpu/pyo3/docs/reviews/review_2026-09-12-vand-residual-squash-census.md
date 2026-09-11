# Census: what are the remaining 367 squashes? (2026-09-12)

**Scope.** The `rv64ui-v-and` tree after the ADR-0042 fix landed (`d20ec150e1`,
20874 cycles PASS, `all_squashes` 367). Method: the env-gated `sa-vand-squash-hist.py`
probe (`PYO3_VAND_SQH=1`) instrumenting two sites — the ROB's `all_squashes` increment and
the BPU `_do_squash` handler — one run on `sa-vand-perf-pymtl3` (byte-identical to
canonical). Raw stream: `/tmp/vand_sqhist_FIXED.txt` (395 BPU + 367 ROB lines).

**Probe neutrality verified on this tree:** probe run = 20874 cycles / 367 squashes, identical to
the clean canonical run. (It is NOT neutral on the baseline tree — see the caveat at the end.)

## 1. Composition of the 367

395 BPU squash requests map to 367 ROB squashes (1.08 : 1).

| bucket | n | % of ROB squashes |
|---|---|---|
| **anchor-less / invalid hist row** (corrective, taken=1) | **191** | **52.0 %** |
| **DirectUncond (jal)** — corrective, taken=1 | **81** | **22.1 %** |
| **DirectCond** — genuine direction mispredict | **62** | **16.9 %** |
| IndirectUncond (jalr/ret) | 6 | 1.6 % |
| *corrective subtotal* | *340* | *92.6 %* |
| Simple/bulk — non-branch (pc=0x0, no row, taken=0) | 54 | 14.7 % |

(One corrective has a valid row of class 0; percentages are of the 367 ROB squashes, so the
rows overlap slightly because BPU requests outnumber ROB squashes.)

## 1b. CORRECTION — §1/§2 classify by the *hist row's* type, which is only valid when the row is valid

A follow-up run added the **true branch type carried on the squash request**
(`bpu_squash_branch_type`, `bt`) alongside the row type (`et`). This **overturns** the
row-type-based breakdown below. Authoritative numbers:

**True type of all 395 BPU events:** DirectCond **299 (75.7 %)**, NoBranch 54 (13.7 %, the
non-branch Simple squashes), DirectUncond 35 (8.9 %), IndirectUncond 7 (1.8 %).

So **88 % of the 341 corrective squashes are conditional branches** — not 17 %. Within those 299:

| | n | meaning |
|---|---|---|
| conditional branch, **no valid hist row** | **176** | no prediction existed at all (BTB miss / row invalid) ⇒ predicted not-taken, resolved taken |
| conditional branch, **valid hist row** | **123** | a prediction existed and was wrong |
| — of which the row describes a *different* branch (`et != bt`) | **63 (51 %)** | the anchor row is the wrong/stale branch's row |

**⇒ There are two residual problems, not one:**
- **(A) 176 conditional branches with no usable prediction** — dominated by one site (see §3).
- **(B) 63 conditional branches whose `bb_idx` anchor points at another branch's row** — a
  **row-identity defect** of the same family as the checkpoint-inheritance bug ADR-0042's round-2
  fixed, but on the *hist-row* side, which round-2 did **not** touch. This is the strongest
  candidate for the residual 15 % cond `eq=0` and for the remaining ~5 % cycle gap.
  (Measured: for valid-row events, `et == bt` in only 76/150 = 50.7 %.)

§2 below is retained for the record but should not be quoted.

## 2. The headline: they are overwhelmingly BTB misses, not mispredictions

`anchor-less (191) + jal (81) + jalr (6) = 278`, against the named counter
**`cpred_btb_miss_redirect = 283`** — agreement within 2 %. So **~76 % of the remaining squashes
are "branch not in the BTB ⇒ predicted not-taken ⇒ resolved taken ⇒ fetch redirect"**.

Only **62 (17 %)** are genuine conditional-direction mispredictions. **That population is the one
the fix was aimed at, and it collapsed 637 → 62 (−90 %).** The direction predictor is healthy.

## 3. Two branch sites are half the total

| PC | squashes | bucket | share of all 367 |
|---|---|---|---|
| `0xffffffffffe02494` | **126** | anchor-less (66 % of that bucket) | 34 % |
| `0x8000294c` | **51** | jal (63 % of that bucket) | 14 % |
| `0x800020a4` | 33 | anchor-less | 9 % |

Just two branch sites account for **177/367 = 48 %** of every remaining squash. Remaining
DirectCond mispredicts concentrate on `0x…2794` (23), `0x…26b0` (20), `0x…2138` (14) — the last
of these was the 512-event storm before the fix and is now down to 14.

## 3b. What `0xffffffffffe02494` actually is (asked, answered from the model + the ELF)

**It is a conditional branch (DirectCond), 127/127 events, `is_uncond=0`, all corrective, all
`taken=1`.** It landed in the "anchor-less" bucket only because in **126/127** of its squashes the
hist row exists but has `valid=False` — i.e. **there was no usable prediction**, so it was predicted
not-taken and resolved taken. It is not an unconditional branch and not a jal.

Cross-checked against the binary (`riscv-tests/isa/rv64ui-v-and`, linked at `0x80000000`,
`.text` at `0x80002000`): the PC is an Sv39 **high-half virtual address** (bits 63..39 all ones,
bit 38 = 1 ⇒ canonical). Its page offset `0x494` matches PA `0x80002494`, which disassembles to

```
80002494:  fd169ce3   bne a3,a7,8000246c <handle_fault+0x114>
```

— **the loop-closing `bne` of `handle_fault`, the Sv39 page-fault handler.**

### It is a MISPREDICT, not a BTB miss (settled with a predict-side probe)

`sa-vand-pred-probe.py` (`PYO3_VAND_PRED=1`) logs every prediction attempt in `_predict`
(`pc, btb_hit, branch_detected, pred_taken, branch_type`); 4603 records, and the run is still
20874 / 367, so the probe is neutral here.

| measure | value |
|---|---|
| prediction attempts at this PC | **278** |
| `btb_hit` | **278 / 278 = 100 %** |
| `branch_detected` | 278 / 278 |
| `pred_taken = 0` (predicted not-taken) | **190** |
| `pred_taken = 1` | 88 |
| squashes at this PC (all `taken=1`) | 127 |

The arithmetic closes exactly: of the 190 not-taken predictions, **127 are wrong** (resolved taken
⇒ the 127 squashes) and 63 are right; the 88 taken predictions are all right. So
`correct = 88 + 63 = 151`, `278 − 151 = 127` squashes. **Every one of the 127 squashes is a
"predicted not-taken, actually taken" direction mispredict. There is no BTB-miss component.**

**And it is a badly wrong prediction, not an unlearnable branch:** the branch is actually taken
`88 + 127 = 215` out of 278 = **77 %**, yet the predictor calls not-taken 190/278 = **68 %**. A
2-bit counter should learn a 77 %-taken loop branch within a few iterations — "always predict
taken" would score 77 %, the predictor scores 55 %. **The predictor has this branch backwards.**

Contrast with the healthy hot branches in the same run: `0x80002078` 1803/1803 predicted taken,
`0xffffffffffe02288` 933/933 taken, `0xffffffffffe02138` 560/594 taken (the old storm branch, now
fine). This PC is the outlier.

**⇒ The counter it reads is not the counter being trained** — i.e. the same read/write index
divergence class that ADR-0042 fixed, still present for this site. Supporting signal: at squash
time the anchor row is invalid in 126/127 events, and §1b problem (B) found 63/150 valid-row
events where the anchor row describes a *different* branch.

**Corollary — withdraw problem (A).** Because `_predict` sees `btb_hit=1` in **4603/4603**
attempts, `ev=0` ("row invalid") at squash time does **not** indicate a BTB miss: BTB misses
never enter `_predict` at all, and the anchor row can simply already have been truncated by the
time `_do_squash` reads it. The "176 conditional branches with no prediction" figure in §1b is
therefore **not established**; only problem (B) (row-identity mismatch on rows that *are* valid)
stands. Likewise the `cpred_btb_miss_redirect = 283` counter must not be read as "these squashes
had no prediction" — it counts branches that were never offered to `_predict`.

That is conspicuous: a branch executed 126 times should be resident in the BTB after a few
iterations. Each visit apparently starts with no valid row — which makes it the single best
target for problem **(A)** above (and worth checking whether the handler's row is being invalidated
on `sret`/fault entry, or never installed at all).

For the record, the other two hot sites are also conditional, not unconditional as the row-type
reading claimed: `0x8000294c` = DirectCond 54/54 (ELF `bne t1,a4,…` in `vm_boot`), and
`0x800020a4` = DirectCond 35/35 (ELF `bltu a5,a4,…` in `memset`), 33 of them with no valid row.

## 3c. Per-instance GHR pairs for this branch (asked, answered)

One run with `sa-vand-chkinv-probe.py` + `sa-vand-slot-trace.py` (both neutral here: still
20874 / 367). Predict side 278 events, train side 127. Index function
`((key >> 1) ^ ghr) % 4096` with `key = 0xffffffffffe02496`; **validated 127/127** against the
logged train indices.

### Q1 — same instance: predict GHR vs train GHR? **They do NOT land on the same counter.**

| read idx | reads | predicted not-taken | trains | counter before train |
|---|---|---|---|---|
| **238** | 44 | **44** | **0** | — |
| **1762** | 44 | **44** | **0** | — |
| **1889** | 43 | **43** | **0** | — |
| **2270** | 44 | **44** | **0** | — |
| 2841 | 45 | 2 | 41 | **3 (×38)** |
| 1793 | 45 | 2 | 40 | **3 (×37)** |
| 2079 | 2 | 0 | 40 | **3 (×37)** |

**The counter the branch reads is never the counter it trains.** Four entries are read 175 times
and trained **zero** times, so they stay at 0 ⇒ always predict not-taken. Three *other* entries
absorb 121 of the 127 trains and are **already saturated at 3** (strongly taken) — training them
changes nothing.

Mechanism: the train GHR is the read GHR **shifted right by one** (one advance behind) — e.g. read
`0x952a5` (idx 238) trains at `0x4a952` (idx 2841), and `0x952a5 >> 1 == 0x4a952` exactly; likewise
`0x54a95 → 0x2a54a` and `0xa54a9 → 0x52a54`. So each mispredict increments an entry one history
context away from the one that caused it.

**Where the wrong GHR comes from:** **126 of the 127 trains take the promotion path**
(`rv=1`, `bb=-1`), i.e. they restore `cPred_train_restore_ghr` supplied by BPredUnit's
resolve-time promotion instead of reading the branch's own checkpoint. That is precisely the
code-vs-ADR contradiction flagged in round 1 ("922/922 promotion restores show
`live_ghr != anchor_chkpt_ghr`"; ADR-0023's own *Consumer audit* says the restore must come from
the row's **stored checkpoint**) — deprioritised then, and it is the **dominant** train path here.

**⚠ Our A1 acceptance metric is measuring the wrong pair.** `eq` compares the register against
`checkpoint[condBbIdx]`, but the train actually consumes the promotion path's restore value.
`eq=1` is 82 % on this branch (228/278) while the read/train *indices* are effectively disjoint —
so A1 looked healthy and hid this. A1 must be redefined as "read index == train index".

### Q2 — across instances: the GHR is NOT stable, it rotates through 6 contexts

25 distinct read GHRs, but 6 values cover 92.8 %; they are **cyclic shifts of one another**
(`0x4a952 → 0x952a5 → 0x2a54a → 0x54a95 → 0xa952a → 0x52a54 → 0xa54a9 → 0x4a952 …`), i.e. the
loop contributes one bit per conditional branch and the same branch therefore reappears in ~6
rotating history contexts. That rotation is legitimate gshare behaviour — the defect is only that
training does not land in the context that was read.

## 4. Why the fixed tree is still ~5 % above the pre-regression baseline

The baseline (`12a023909b`, 19901 cycles, 412 squashes) routed BTB-miss branches through the
**decode-time Case-3 placeholder**: the census on the baseline sees **1460 `PlaceholderOnly`
(type-2) BPU squash requests**, almost all `taken=0` — a cheap redirect that does NOT cost a
pipeline flush. ADR-0015 §1 removed that placeholder (this is the "G4" lever, worth +83 % of the
original gap on its own).

So the accounting is now clean:

- The **regression's cause** (checkpoint payload / row inheritance) is fixed — direction
  mispredicts 637 → 62.
- The **residual 5 %** (20874 vs 19901) is the price of the placeholder's removal: BTB-miss
  branches now pay a full corrective squash instead of a cheap redirect.

**⇒ The next lever, if you want to reach or beat 19901, is BTB-miss handling / coverage
(front-end), not the direction predictor.** Candidates in priority order:
1. The two hot sites above — are they genuine BTB misses (cold/aliasing) or install failures?
2. ADR-0014's still-missing `btb_hit` gate on `cpred_lookup_req` (`bpred_unit_cl.py` ~`:1026`,
   issued ungated while `branch_detected` is computed later) — a latent correctness gap.
3. Only then consider restoring a cheap no-redirect absorber for BTB-miss branches (which would
   reverse ADR-0015 §1 and needs an ADR).

**Open small item:** the 54 Simple/bulk squashes (14.7 %) carry `pc=0x0`, `bb=-1`, no hist row
and `store_violation_squash=0`, so they are not branch events and not store violations. Their
source is unidentified — worth one look if the last 5 % matters, but it is not a BPU issue.

## 5. CAUTION — the probe is NOT neutral on every tree

Measured while preparing this (all on the exact-baseline copy `sa-vand-basec-pymtl3`,
byte-identical to `sa-vand-base-pymtl3`):

| run | probe injected | `__pycache__` | cycles | `all_squashes` |
|---|---|---|---|---|
| A | no | cleared | **19901** | **412** |
| B | yes | cleared | 19825 | 334 |
| C | yes | left from `make_pymtl3_copy.sh` | 19825 | 334 |

Runs B and C reproduce each other exactly, and A reproduces the documented baseline exactly
(19901 / 412 / `cpred_predicted=1147` / `cpred_mispred_squash=549`). So the injected probe is
**measurement-neutral on the fixed tree (20874 / 367 both ways) but shifts the baseline by
−0.4 % cycles and −19 % squashes.** Mechanism not established; it does not appear to be
`__pycache__` (B cleared it too).

**Consequence:** the baseline composition quoted in §4 (1460 placeholders) is *indicative* — the
placeholder mechanism exists only in the baseline and ADR-0015 §1 removed it, so the qualitative
conclusion is safe — but its exact counts should not be quoted as the 412-squash baseline's
composition. Re-derive with a probe verified neutral on that tree if exact numbers are needed.
Generalised as **TRAPS #25**: verify probe neutrality on *every* tree, not just the one the probe
was developed on.
