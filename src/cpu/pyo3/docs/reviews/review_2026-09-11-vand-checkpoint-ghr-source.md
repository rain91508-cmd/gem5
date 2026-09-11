# Review — rv64ui-v-and perf regression: the checkpoint GHR is no longer the
# GHR the lookup indexed with (2026-09-11)

**Scope:** why `rv64ui-v-and` is 2.40× slower at `460efd022e` than at
`12a023909b` (19901 → 47772 cycles), and specifically why the GHR read at
*lookup* differs from the GHR used at *train*.

**Status:** root cause IDENTIFIED and measured. Supersedes
`review_2026-09-11-vand-ghr-index-divergence.md` §"why" (that note established
the symptom — train index ≠ read index — but attributed it to ADR-0023's
restore *source*; the actual defect is the restore *value*, and it is a one-line
change in `o3/gshare_cl.py::_lookup_req_method`).

---

## 1. The regression is one expression

`o3/gshare_cl.py::_lookup_req_method`, the value stored into the checkpoint that
a basic block's histogram row carries:

```python
# 12a023909b  (baseline)
ghr = s._state_ghr[tid]                      # <-- the SAME value the index used

# 460efd022e  (HEAD)
adv_ghr = ((s._state_ghr[tid] << 1) | (1 if taken else 0)) & s._cfg_ghr_mask
ghr = adv_ghr                                # <-- derived, one branch ahead
```

Everything else on the path is structurally unchanged: `_do_train` is
byte-identical in shape, and `_train_req_method` / `_chkpt_ghr_at` /
`_curr_ghr` are unchanged. Only the *payload* of the checkpoint changed.

Read/write asymmetry that this creates:

| | value used |
|---|---|
| predict-time index (`_lookup_req_method`) | `s._state_ghr[tid]` — the live register |
| squash-time index (`_do_train` Step 1.5) | the row's checkpoint = `(state_ghr@E_{n-1} << 1) \| bit` |

Baseline: both were `s._state_ghr[tid]`-derived, so `train_idx ≡ lookup_idx` **by
construction**. HEAD: the train index is computed from a *derived* value that is
only *assumed* to equal the register. Nothing enforces it.

## 1b. Role assignment — who writes a row, who trains with it (correction)

The store site and the train site are **different branches**. The reading "one branch stores a
value and later trains with that same value" is **wrong**; the correct ADR-0023 assignment is:

- A predicted (BTB-hit) branch `E`, at detect, takes as its **own** BB row the hist row that the
  **previous ending branch** pre-allocated for it, and **keeps that row's `condBbIdx`** — i.e. the
  checkpoint written by the *previous* branch. That row index is what the predict response returns
  (`bpu_predict_bb_idx = bb_idx`, `bpred_unit_cl.py:1292`, returned at `:1370`), so it is what the
  FTQ carries (`bac_cl.py:526/549`) and what a later squash trains with.
  See `bpred_unit_cl.py:1211-1330`.
- The checkpoint `E` itself allocates in `_lookup_req_method` is **not consumed by `E`**. It rides
  on the `prealloc_target` row `R_{n+1}` (`bpred_unit_cl.py:1299-1322`) and is inherited by the
  **next** BB. `E`'s own value for training purposes is `R_n`'s payload = the previous ending
  branch's advance = `E`'s BB-start GHR.

So the intended invariant is exactly what §1 asserts for the *consumer* side: the row `E` inherits
holds "the GHR in effect at the start of `E`'s BB", which must equal the register `E` reads at
lookup.

**Measured (archived slot trace, hot branch `0xffffffffffe0213a`, 512 train records):**
`alloc_pc = 0xffffffffffe02122` in **512/512**, `alloc_val = 0xd3c7e`, `alloc_ghr_used = 0xe9e3f`,
`nalloc = 70`, `rv = 0` (owner path) — one row, one writer, stable for the whole run. Row
inheritance **is** doing what ADR-0023 prescribes; only the value it carries is wrong.

## 2. `bit` is taken from the wrong source

`taken` in `_lookup_req_method` is `s._state_counters[idx] >= 2` — **the counter
table's own opinion**. But the register is advanced by `_do_update_hist` using
`cPred_update_hist_taken = pred_taken` (`bpred_unit_cl.py:1169-1178`) — the
**final branch prediction**, which is forced/overridden for unconditional
branches, the `NoTarget → not-taken` step, RAS and iPred paths.

ADR-0023 §3 specifies `(running_ghr << 1) | E_{n-1}.predicted` and the ADR's own
summary line says "advanced by the previous ending branch's **predicted
direction**". The landing used the counter direction. **This is ADR drift**, and
it is measurable.

**Measured (single run, det=1, seed=42, `rv64ui-v-and`, HEAD content):** over
15266 consecutive lookup pairs,

| relation between the register's next value and the stored checkpoint | count |
|---|---|
| identical | 1559 (10.2 %) |
| differ **only in the appended bit** | **12125 (79.4 %)** |
| differ by more | 1582 (10.4 %) |

79.4 % is the signature of "the register appended 1, the checkpoint stored 0".
Concrete instance from the trace — but see **§2b**: the branch that did this is
**unconditional**, not the conditional counter-vs-`pred_taken` divergence I first assumed:

```
AL slot=28 pc=0xffffffffffe02122 ghr_used=0xe9e3f adv=0xd3c7e   <- stored bit 0
AL slot=27 pc=0xffffffffffe0214e ghr_used=0xd3c7f               <- register bit 1
```

**Re-measured directly on the archived alloc stream** (`sa-vand-slot-trace.py` output,
15267 alloc events, one per predicted branch; helper `/tmp/vand_bit_align.py`), comparing each
event's payload with the register the *next* predicted branch read:

| relation (adjacent alloc pair) | count | share |
|---|---|---|
| next register **== this row's payload** (aligned) | 1559 | 10.2 % |
| next register differs by **ONLY the appended bit** | **12125** | **79.4 %** |
| other (a restore/redirect sits between the two) | 1582 | 10.4 % |

And the stored bit itself: **15266 / 15267 rows stored bit 0** (not-taken), only 1 stored bit 1.
That is the closed-loop fingerprint — see §3.

## 2b. Decomposition (measured) — WHICH branches drop the bit

A second run instrumented the prediction site itself (`sa-vand-chkinv-probe.py`, env-gated
`PYO3_VAND_CHK`, default OFF, cycle-neutral: 47772, identical to clean HEAD; 15264 events;
archived at `docs/reviews/vand_chkinv_probe_HEAD_2026-09-11.txt`). For each predicted branch it
records `is_uncond`, the counter bit `ct` (= `counters[idx] >= 2`, the bit actually stored), the
final `pred_taken` `pt`, the target provider, the register `ghr`, the branch's **own** checkpoint
index `ck`, that checkpoint's stored GHR `ckghr`, and `eq = (ckghr == ghr)`.

**Q1 — is the stored bit `counters[idx] >= 2` always `pred_taken`? No. Exactly:**

| class | events | `ct == pt` | `ct != pt` |
|---|---|---|---|
| conditional | 1709 (11.2 %) | **1709 (100 %)** | 0 |
| unconditional | 13555 (88.8 %) | 0 | **13555 (100 %)** |
| all | 15264 | 1709 (11.2 %) | **13555 (88.8 %)** |

- **For a conditional branch they are literally the same value.** `pred_taken = cond_taken`
  (`bpred_unit_cl.py:1104`) and `cond_taken` *is* the `taken` that `_lookup_req_method` stored.
  → **My earlier claim that the conditional store bit is the bug is REFUTED by this measurement.**
- **For an unconditional branch they can never agree.** `pred_taken` is forced `True`
  (`bpred_unit_cl.py:1101-1102`) while the store still appends the *conditional* counter's opinion.
  That counter is indexed at the uncond branch's own PC, and because an unconditional branch never
  mispredicts it never enters the training path — so the counter stays 0 forever and the stored bit
  is **always 0** while the register shifts in **1**. All 13555 disagreements are exactly these.
  → **This is the ADR-0023 §3 drift**: `E_{n-1}.predicted` means the *final* predicted direction,
  and for ~89 % of the predictions in this test that is not what got stored. It also explains the
  `15266/15267 stored zeros` statistic above.

**Q2 — does the checkpoint a branch will TRAIN with hold the GHR it READ with?**

| | events | share |
|---|---|---|
| `eq = 1` (aligned) | 1559 | 10.2 % |
| `eq = 0` (diverged) | 13705 | 89.8 % |
| no own checkpoint recorded (`ck = -1`) | 50 | 0.3 % |

Aligned ratio by class: **conditional 59/1709 (3.5 %)**, unconditional 1500/13555 (11.1 %).

So the invariant "the row I inherit carries the GHR I am reading with" fails on ~90 % of
predictions. For the dominant loop branch (`pc = 0xffffffffffe02138`, i.e. the branch whose
last-2-byte key is `0x…213a`; 572 predictions) the unique steady state is:

| | value |
|---|---|
| read at lookup (`ghr`) | `0xa7afd` |
| its own checkpoint (`ck = 15`) payload | `0xd3d7e` |
| relation | **`0xa7afd == (0xd3d7e << 1) | 1`**, constant in 512/572 predictions |

i.e. the read register is exactly the train value **advanced by one bit** — produced by the
previous occurrence's `_do_train` (restore to the row payload, then replay the branch's own taken
bit), which is then read back as the next iteration's lookup history. The GHR is a **frozen fixed
point**: the branch reads index `2144` (counter 0) and trains index `3299`.

## 3. Why it never heals: the squash re-injects the wrong value

`_do_train` Step 1 restores `_next_ghr[tid] = <row checkpoint>`, then Step 2
replays `(restored << 1) | actual`. So a wrong checkpoint bit is **written back
into the register on every squash**, and the next row's checkpoint is then built
from the polluted register. The two representations are mutually referential and
drift apart without bound instead of staying in lock-step.

**Why the stored bit is 0 in 15266/15267 events — two reasons, both measured.** (i) *Structural:*
~89 % of the predictions are unconditional branches, for which the stored bit is a conditional
counter that can never be trained (an uncond branch never mispredicts), so it is permanently 0
(§2b). (ii) *Self-reinforcing:* for the conditionals, the stored bit is read at
`idx = hash(pc, _state_ghr[tid])` — the counter at the *read* index — which is never the counter
being trained (the train index is one bit off), so it too never leaves 0. Symptom and cause are the
same circuit: an untrained counter guarantees the next checkpoint is wrong, which guarantees the
next counter stays untrained. That is why the divergence is permanent rather than converging, and
why the register folds into a fixed point.

Measured end state on the dominant branch (`0xffffffffffe0213a`, 512 of the 922
trains in the run):

| | value | counter index | counter value |
|---|---|---|---|
| predict-time lookup | ghr `0xa78fd` | **2144** | **0**, every time |
| squash-time train | ghr `0xd3c7e` | **3299** | saturates at 3 |

and exactly `(0xd3c7e << 1) | 1 == 0xa78fd`.

So the train restores to a value exactly one branch older than the register the
lookup read, then replays the branch's own taken bit and lands on **exactly the
value the lookup started from**. The register is a fixed point — it never
advances across iterations. And because the loop is periodic, that fixed point
is hit 512 times in a row: the branch is read at one table row and trained at
another, forever.

## 4. Ruled out (measured, do not re-chase)

- **Checkpoint slot recycling / dangling index** — refuted. 720/720 squashed
  trains that read a checkpoint read back *exactly* the value written at alloc
  time (`saved_eq_alloc=1`, and the value matches `alloc_val` byte for byte).
  The slot is intact; the value itself is wrong.
- **Promotion path (`condBbIdx < 0`, the `cpred_curr_ghr` restore)** — only
  198/922 trains; the 512-train dominant branch is on the **owner** path
  (`rv=0`), reading its own row's checkpoint. Fixing the promotion restore
  cannot address the dominant cost.
- **Row inheritance being wrong** — it is right. The checkpoint the hot branch
  trains with was allocated by the **immediately preceding** branch
  (`0xffffffffffe02122`), which is precisely what ADR-0023's per-BB row
  inheritance prescribes. The row chain is doing its job; the value it carries
  is not.
- Previously refuted and still refuted: BTB install drops (0/694), BAC hist-full
  stall (0.9 % of cycles), FTQ-empty-while-fetch-wants (0 cycles), the decode
  Case-2 "storm" (27 events), the "942 decode squashes" arithmetic.

## 5. Fix mechanism (functional spec — not a diff)

**Invariant to restore:** the GHR used to index the direction counter at
*squash-time training* must be bit-identical to the GHR used to index it at
*predict-time lookup* for the same branch occurrence.

**Approach — one direction bit, one chain.** The checkpoint payload and the
register advance must be produced by the *same* event with the *same* bit:

1. The advance bit stored into the checkpoint must be the branch's **final
   predicted direction** (the same `pred_taken` that drives
   `cPred_update_hist_taken`), never the raw counter-table comparison. Either
   pass `pred_taken` into the lookup request, or move the checkpoint-payload
   write to the history-update event where `pred_taken` is known.
   *Measured scope (§2b):* this changes behaviour for the **~89 % unconditional**
   predictions and for any `NoTarget → not-taken` override; for ordinary
   conditional predictions the two already coincide (1709/1709), so the fix is
   behaviour-preserving exactly where the model was already right.
2. Once (1) holds, the ADR-0023 chain becomes self-consistent: the row a branch
   inherits carries the previous ending branch's advance = this branch's
   BB-start GHR = the register value the lookup reads, so `train_idx ≡
   lookup_idx`. This is the *only* property that makes the shared-row model
   correct, so it must be enforced, not assumed.
3. Consider an assertion/diagnostic that the checkpoint payload equals the
   register value at the matching event, so this class of drift cannot land
   silently again.

**HARD DECISION for the grill gate (not resolvable from the code):** *should
unconditional branches participate in the conditional predictor's history at
all?* The register currently shifts in a `1` for every uncond branch
(`pred_taken` forced True) and they are **88.8 % of all predictions** here, so
the GHR is dominated by unconditional bits. Two ADR-consistent options:
(F1) keep them in the history and store `pred_taken` (the literal ADR-0023 §3
reading, minimal change); (F2) exclude them from the conditional history
altogether — then both the register and the checkpoint must skip them, and the
store site must not consult a conditional counter for them.
Supporting evidence that (F2) was once contemplated: `cPred_update_hist_uncond`
is passed at `bpred_unit_cl.py:1174` but **never read** by `_do_update_hist`
(`gshare_cl.py:567-574`) — a dead field.

**Spec/ADR verdict on (F2) — added 2026-09-11 after the question "uncond should never update the
GHR; GHR is for cond branch" was raised.** The current contract **is (F1)**:

- `BPredUnit_Block_Spec.md` §3.3 `predict()` **Phase 1 forces the uncond direction**:
  `uncond ← (branch_type is unconditional); if uncond: condPred ← true; predTaken ← condPred`.
- **Phase 3** then calls `cPred.updateHistories(tid, pc, uncond, predTaken, target, condHistIdx)` —
  every detected branch feeds `predTaken` as its history bit, and `uncond` is passed **alongside**
  it (so a predictor *may* treat them specially, but the bit is `predTaken`).
- ADR-0013 **Revision (2026-09-05) is the policy of record**: "all-branch GHR over BTB-visible
  branches … Visible branches — taken **or not-taken** — shift their direction bit (0/1)", with the
  operative invariant being that **BTB-invisible** branches must not shift. An unconditional BTB hit
  is visible, and its direction is taken ⇒ it shifts a **1** under both the original taken-only
  decision and the revision.

⇒ (F2) is **not a bug fix**: it is a policy change that needs a superseding ADR plus a §3.3
Phase 1/3 spec edit (and it changes the history of *every* conditional prediction, so all indexes
and all measured numbers move — it must be re-measured as a whole, not assumed better).

**What the defect actually is under the current contract:** the store path is the *only* consumer
that does not use the spec's overridden `condPred`/`predTaken`; it re-reads `counters[idx]` itself.
The spec's `if uncond: condPred ← true` exists precisely so downstream consumers see the true
direction — and this consumer bypasses it. Under (F1) both consumers of the single bit see the same
value, and the alignment invariant holds by construction.

**If (F2) is instead adopted as a policy change (architect's stated intent, 2026-09-11: "the GHR is
for conditional direction prediction; not recording the uncond direction is the right choice"), then
(F1) is the WRONG fix**, and the change set is:

- **Rule:** the GHR advances once per **BTB-hit conditional** branch by its predicted direction;
  every other branch (unconditional, RAS/indirect, BTB-miss) leaves the GHR **unchanged**.
- **Checkpoint payload = the GHR value the register holds after the event** — shifted for a BTB-hit
  conditional, *unchanged* for everything else. This is the same single-event/single-value invariant;
  only the shift policy differs. It must **not** store `pred_taken` for an uncond branch (=1), because
  under (2) the register does not shift at all for those.
- **Sites:** `gshare_cl.py::_do_update_hist` (consume the `uncond` field already threaded at
  `bpred_unit_cl.py:1174` but never read), `gshare_cl.py::_lookup_req_method` (payload = the
  register's post-event value), spec §3.3 Phase 1/3, and a **superseding ADR** for ADR-0013's
  Revision. Every conditional index changes ⇒ the whole predictor must be re-measured.

**Separate finding surfaced by rule (4) of that same proposal:** `cpred_lookup_req` is issued
**ungated** (`bpred_unit_cl.py:1021-1026`) while `branch_detected` is only computed at `:1089`, so a
BTB-miss reaching `_predict` would **allocate a checkpoint** carrying an advanced GHR while the GHR
itself correctly does not shift. ADR-0014's implementation note asks for `cpred_lookup_req` to be
gated on `btb_hit`; the gate is absent. Today the composed model never gets there (the BAC predicts
only on a BTB hit), so it is latent — one-line fix + a probe that logs `btb_hit` at the lookup site.

**Alternative (larger blast radius, not recommended first):** make the read side
consume the row checkpoint instead of the live register. This also restores
alignment but changes the lookup interface (`CPredLookupReq` would need to carry
a bb_idx) and contradicts the current "predict reads the running register"
design.

## 6. Cross-check on the two ex-levers

The forward bisect showed `base+G4` (42991) and `base+{G1,G2}` (44940) as
substitute levers, each recovering most of the gap. Under this root cause the
explanation is direct: **both removals delete a mechanism that was masking an
index divergence.**

- `{G1,G2}` (ADR-0023 predictor) *introduces* the divergence.
- `G4` (decode Case-3 placeholder removal) removes an absorber that used to
  break the branch out of the corrective loop, so the divergence becomes
  permanently exposed rather than self-correcting.

That is why neither alone is "the fix" and why the cycle count does not track the
squash count.

## 7. Artifacts

- Trace: `docs/reviews/vand_slot_trace_HEAD_2026-09-11.txt` (1.3 MB; `AL` =
  checkpoint alloc records, `TR` = squashed-train records).
- Prediction-site trace: `docs/reviews/vand_chkinv_probe_HEAD_2026-09-11.txt`
  (15264 `PB` records: `u ct pt tp ghr ck ckghr eq`).
- Probes: `src/cpu/pyo3/sa-vand-slot-trace.py` (`PYO3_VAND_SLOT=1`) and
  `src/cpu/pyo3/sa-vand-chkinv-probe.py` (`PYO3_VAND_CHK=1`) — both env-gated,
  default OFF, `--strip` restores the file from canonical.
- Earlier symptom-only note: `review_2026-09-11-vand-ghr-index-divergence.md`.
- Copies: `sa-vand-base-pymtl3` (read-only, exact `12a023909b`) and
  `sa-vand-perf-pymtl3` (left at pure HEAD, all probes stripped).
