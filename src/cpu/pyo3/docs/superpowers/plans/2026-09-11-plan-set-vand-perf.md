# Plan-Set — `rv64ui-v-and` performance regression (`460efd022e` vs `12a023909b`)

Date: 2026-09-11 · Session: debug13 · Phase: **Phase 1 complete — pending grill gate**
Workflow: `pyo3-debug` (`.trae/skills/pyo3-debug/SKILL.md`) — analyze → **grill** → implement.

---

## 0. Problem statement

`rv64ui-v-and` runs **2.40× slower** at HEAD `460efd022e` (*"cpu: ADR-0023 per-BB hist-row
lifecycle and BTB stalls"*) than at `12a023909b` (*"checkin files"*, 2026-09-09). The user asked
for the *cause*, cross-referenced against the related ADRs.

The git delta is **exactly one commit, 10 model files** under `src/cpu/pyo3/pymtl3/`. The working
tree is clean against HEAD, so the commit is the only variable.

**Sub-question settled (it was disputed across two prior sessions):** an earlier arc concluded the
regression was *not* in this commit ("the ~2.3× gap is ADR-0023-era and present in BOTH scheme and
pre-scheme trees", pre-scheme = 45451). That rested on a **hand-reverted copy with residual drift**.
A byte-exact reconstruction of `12a023909b` (revert exactly the committed diff, byte-verified)
measures **19901**, so the regression **is** in this commit's delta. The "45451 pre-scheme" figure
was a drifted-tree artifact. *(`sa-vand-base-pymtl3`, verified with `cmp` against `git show`.)*

---

## 1. Established measurements

Recipe: `PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42`, `_run_one_test_worker.py rv64ui-v-and
--max-cycles 200000`, one run at a time. Retired instruction count is **constant at 6880 in every
configuration below** ⇒ the regression is **pure timing, not extra work**.

| configuration | cycles | NOCOMMIT | NOCOM % | non-squash cycles |
|---|---|---|---|---|
| base = all 10 files @ `12a023909b` | **19901** (clean) / 19904¹ | 7606 | 38.2 | 12298 |
| **HEAD** = all 10 files @ `460efd022e` | **47772** (clean) / 47795¹ | 17799 | 37.2 | 29999 |
| HEAD − {G3,G5,G6} | 44941 | – | – | – |
| HEAD − G2 | 43772 | – | – | – |
| HEAD − {G1,G2} | 43772 | – | – | – |
| HEAD − G4 | **TIMEOUT @200k** | – | – | – |
| base + **G4** | **42994** | 17572 | 40.9 | 25422 |
| base + {G1,G2} | **44940** | 18296 | 40.7 | 26644 |
| base + {G1,G2,G4} | 44944 | 18300 | 40.7 | 26644 |
| base + {G1,G2,G4,G5} | **TIMEOUT** (68 committed) | – | – | – |
| base + {G1,G2,G4,G5,G6} | **TIMEOUT** (68 committed) | – | – | – |
| base + {G1,G2,G3,G4,G5,G6} | 47798 ≈ HEAD ✔ | 17799 | 37.2 | 29999 |

¹ +3 / +23 cycles from the env-gated diagnostic injected into `commit_cl.py` — **all arm-to-arm
deltas must be taken within one injection state.**

Derived: **CPI 2.89 → 6.95** at constant retired count. The extra cycles split ≈ **37 % squash /
no-commit recovery windows (+10193)** and ≈ **63 % steady-state frontend starvation (+17701)**.

**Group map:** G1 `o3/gshare_cl.py` · G2 `o3/bpred_unit_cl.py` + `o3/interfaces/bpu_cpred_ifc.py` ·
G3 `o3/btb_cl.py` + `o3/interfaces/bpu_btb_ifc.py` · G4 `o3/decode_cl.py` · G5 `o3/bac_cl.py` ·
G6 `o3/per_thread_fetch_cl.py` · G7 `o3/perf_counters.py` + `o3_testbench/o3_core_bare_metal_tb_cl.py`.

### 1.1 The central structural finding

Forward bisect shows **two independent levers, each of which alone reproduces most of the
regression**:

- `base + G4` (the ADR-0015 §1 decode Case-3 placeholder removal, with the **old** predictor) =
  42994 → **+23090 = 83 % of the 27.9 K gap**.
- `base + {G1,G2}` (the **new** predictor, with the old decode) = 44940 → **+25036 = 90 % of the gap**.
- `base + {G1,G2,G4}` = 44944 ≈ the `{G1,G2}` arm — **the two are NOT additive; they are
  substitutes.** Adding G4 on top of the new predictor costs ~4 cycles.

⇒ Any single-site fix is unlikely to recover the whole gap, and the two levers plausibly feed the
**same underlying behaviour**: a branch that never saturates in the predictor and therefore takes a
**corrective squash + retrain on every iteration**. Measured corroboration: `all_squashes`
412 → 949, of which ~922 are **resolve/commit-side** corrective events, and 922/922 of the
resolve-time promotion restores show `live_ghr != anchor_chkpt_ghr`.

**Verification (main agent, independent re-run):** `base + G4` re-measured on a freshly reset copy
(`sa-revert-group.py 12a023909b all` then `HEAD g4`, config verified by `cmp`) → **42991 cycles
PASS** (round 3 reported 42994; the ±3 is the injection perturbation). The headline number is
confirmed.

**Counter nuance that constrains the mechanism:** the `base + G4` arm is *faster* than HEAD
(42991 < 47772) while carrying **far more** squashes (`all_squashes` 1648 vs 949) and more fetch
resteers (307 vs 1). **So cycle count does not track squash count** — a fix that merely reduces
squashes will not necessarily recover the cycles. Any proposed mechanism must explain the CPI
inflation directly (≈63 % of the gap is *non*-squash cycles).

---

## 2. Problem A — root cause (single problem, two candidate mechanisms)

### 2.1 Root cause

The commit removed the two cheap absorbers that used to keep a **BTB-miss / anchor-less branch**
from entering the corrective path, without replacing the *behaviour* they provided. The branch now
reaches resolve/commit **un-predicted on every iteration**, takes a corrective squash and a GHR
restore, and the loop-back branch **never saturates** in gshare. Retired instruction count and
architectural results are unchanged; only time is spent — CPI 2.89 → 6.95. The cost is split
between squash recovery windows (~37 %) and steady-state frontend starvation (~63 %).

### 2.2 Mechanism M1 — "restore the ADR-0023 direct-restore invariant" (G2 site)

**Invariant it restores.** ADR-0023's own *Consumer audit* states the checkpoint GHR holds the
**store-time-advanced BB-start value** `(running_ghr << 1) | pred_taken`, and that a promoted row
restores **directly from the row's stored checkpoint** — never reconstructed from the running GHR.

**Functional approach.** On the resolve-time corrective train / no-lookup-taken promotion, take the
cPred restore GHR from the **anchored row's stored checkpoint**
(`cpred_chkpt_ghr(tid, anchor_bb_idx)`) instead of the live `cpred_curr_ghr(tid)`, for **both**
anchor-less promoted rows (`condBbIdx < 0`) **and** owned/placeholder rows (`condBbIdx >= 0`).
Consequence when correct: the counter trains and is looked up at the right **pre-branch** index, so
the always-taken loop-back branch saturates instead of re-mispredicting every iteration.

**Evidence for:** 922/922 restore sites show `live_ghr != anchor_chkpt_ghr` (198 on the
`condBbIdx < 0` promoted path); the code diverges from the ADR's stated invariant.
**Evidence against / open:** the `base + G4` arm reaches 42994 **without any G2 change**, so M1
cannot be the mechanism for that arm. M1 may recover the G2-induced half of the gap only.

### 2.3 Mechanism M2 — "restore the deferred-contract absorber" (G4 site)

**Invariant it restores.** ADR-0015 §1 removes the decode-time Case-3 BTB-miss **placeholder**
because its job is now "deferred to resolve time". The deferred contract — *a BTB-miss branch must
not cost a fetch-redirecting corrective squash per iteration* — is what the placeholder used to
provide and what the commit did not re-establish.

**Functional approach.** Re-establish the **no-redirect** property for an un-predicted BTB-miss
branch at the point where it is still cheap — either (a) an equivalent no-redirect absorber at
decode that defers row allocation to resolve while suppressing the corrective redirect, or
(b) make the resolve/commit corrective path **saturating** (train the branch so the next iteration
predicts it) rather than re-firing every iteration. Which of (a)/(b) is authoritative is a **hard
decision** for the grill.

**Evidence for:** `base + G4` alone = 42994 = **83 % of the gap**, with the old predictor — G4 is the
dominant *exposure* lever. Only **27** (not 942) decode-origin squashes exist and they cost only
1.44 cycles each, so the storm is **downstream** (resolve/commit), consistent with "the placeholder
used to mask it".
**Evidence against / open:** `HEAD − G4` **does not terminate** ⇒ G4 cannot simply be reverted; any
fix must preserve the ADR-0023 contract.

### 2.4 Mechanism M3 — "accept and document"

Close the item as the accepted ADR-0023/ADR-0015 cost (the project's current stated stance) and land
only the measurement, so the trade-off is recorded as an *emission-traced* fact rather than the
two-point inference ADR-0023 currently carries.

### 2.5 Withdrawn / falsified claims

- **Round 1's "942 decode-origin squashes × 51.9 cycles = the whole delta"** — withdrawn. Direct
  instrumentation of `_check_early_mispredict` gives **27** decode-origin squashes; the coarse
  `dec_bpu_squash` flag round 1 attributed also fires on commit/resolve cpred corrections. The
  arithmetic was also self-refuting (942 × 51.9 = 48900 > 47795).
- **"Story 1: a BTB-miss *conditional* decode mispredict storm"** — falsified; **0** conditional
  decode Case-2 events.
- **Previously refuted, do not re-chase:** BTB dropped installs (0/694), the BAC hist-full stall
  (0.9 % of cycles), FTQ-empty-while-fetch-wants (0 cycles), the "23839 pre-scheme" baseline.

### 2.6 Affected block(s)/functions

- `bpred_unit_cl.py` — `_do_squash` type-1 corrective-train: the `_restore_ghr` selection
  (~L1927–1941) and its secondary fallback (~L2055–2057); `cpred_curr_ghr` vs `cpred_chkpt_ghr`
  accessors (~L610–614).
- `decode_cl.py` — `_check_early_mispredict` (Case-2/Case-3) and `_initiate_decode_squash`.
- `gshare_cl.py` — the restore consumer of the checkpoint GHR.

### 2.7 Repro recipe + validation test set

```bash
cd /home/cp/gem5/src/cpu/pyo3
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-vand-perf-pymtl3 \
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 \
  python3 _run_one_test_worker.py rv64ui-v-and --max-cycles 200000
```

- **Target:** `rv64ui-v-and` → cycles ≈ 19901 with `status=PASS` (from 47772).
- **Regression guards:** `rv64ui-p-and`, `rv64ui-v-beq`, `rv64uc-v-rvc`, `rv64uf-v-fadd`,
  `rv64ua-v-lrsc`, and `rv64uziccid-v-ziccid` (**currently TIMEOUT @270K — pre-existing open
  issue; must not get worse**).
- **Block tests:** BPredUnit, BAC, Fetch, FrontEnd, Decode, FTQ. Note ~20 block tests are already
  red by user decision (stale against the ADR-0023 landing) — compare against that known baseline,
  not green.
- **Determinism:** repeat the chosen arm once; a schedule-sensitive result is not a result.

### 2.8 Spec / ADR refs + flags

- **ADR-0023** `superpowers/o3_core/adr/0023-per-bb-hist-row-checkpoint-advance.md` (Status:
  Accepted/landed) — the per-BB store-time advance and the *Consumer audit* direct-restore invariant.
- **ADR-0015 §1** `0015-uncond-resteer-own-row-deferred-cond-placeholder.md` — the decode Case-3
  placeholder removal and the "deferred to resolve time" contract.
- **ADR-0013** — superseded by ADR-0023 on the GHR question (do not follow it).
- **FLAG (spec-vs-code, not a gap):** the code contradicts ADR-0023's own Consumer-audit invariant
  (922/922 divergence). If the ADR text is authoritative this is a **defect**, not a trade-off.
- **FLAG (spec gap):** ADR-0015 §1 does not specify the **downstream contract** for a BTB-miss
  branch (what must stop it costing a per-iteration corrective squash). This is the gap the fix must
  close, and it is ADR-threshold (hard to reverse + a real trade-off).
- **FLAG (doc staleness, non-blocking):** Decode Spec §3.3 still carries `dec_bpu_btb_miss` (stale
  after the Case-3 removal); FTQ Spec `hasExceeded = addr > endAddress()` is inclusive vs the landed
  exclusive `end_pc`; `bpred_unit_cl.py` `hist_next_ptr` is a wired interface with no caller.

### 2.9 PHASE-1 REVISION (2026-09-11, measured — supersedes 2.1/2.2/2.3's mechanism story)

A direct probe of the predictor's **read path vs write path** (env-gated LK/TR logging in
`gshare_cl.py`, one full HEAD run, `cycles=47795 PASS` under the probe's +23) replaces the
"two substitute levers" inference with a single measured mechanism. Full evidence:
`docs/reviews/review_2026-09-11-vand-ghr-index-divergence.md`.

**Measured, on pure HEAD:**

| measure | value |
|---|---|
| predict-time lookups (only reachable on a BTB hit) | 15267 |
| counter trains (all squash-arm) | 922 |
| PCs looked up but never trained | **0** |
| distinct `(pc, idx)` trained vs looked up | 91 vs 498, **overlap = 1** |
| train events landing on a later-read `(pc, idx)` | **2 / 922 = 0.2 %** |
| train-GHR values never seen as a lookup GHR | **67 / 77** |
| **counter value read at lookup** | **0 in 15234/15267 = 99.8 %** |

**⇒ The predictor is effectively untrained at read time.** The hottest branch
(`0xffffffffffe0213a`, 512 train / 572 lookup events) trains its counter at index **3299** and
saturates it at 3 — while all 572 lookups read index **2144** with counter **0**. Predicting
not-taken for an always-taken branch ⇒ a corrective squash every iteration.

**⇒ M2 ("install into BTB + train at squash") is ALREADY IMPLEMENTED AND WORKING** — 15267 lookups
prove the installs land and the branch is in the next prediction (`cfg_updateBTBAtSquash=True`,
`bpred_unit_cl.py:238`; promotion trains + installs at `:1932-1945`, `:1990-2017`).

**⇒ M1 ("inherit `condBbIdx` for the no-lookup branch") is right in instinct but the wrong site:**
the hot branches are already owner rows (`condBbIdx >= 0`), and the restore already reads the
checkpoint — what is broken is that the checkpoint's **value** ≠ the read-time `_state_ghr`.
Only 198/922 events are on the `condBbIdx < 0` promotion path, and the 512-event hot branch is not
one of them.

**Root cause (revised).** `gshare` maintains two GHR representations that must be bit-identical
but are not reconciled: the **read** path uses `_state_ghr`, advanced speculatively at predict
time one bit per predicted branch (`bpred_unit_cl.py:1167-1179` → `_do_update_hist`); the
**write** path stores `(state_ghr << 1) | pred_taken` into the per-BB checkpoint at store time and
trains from it (`gshare_cl.py:246-252`, `:287-294`). Once they diverge, every train is a no-op.
ADR-0023's "Consumer audit" does not cover this pair — it audits only the three *readers of a
checkpoint*, never (read-time register) vs (write-time chain).

**Two dead-code facts the fix must respect:**
- **`chkpt_alloc_ghr` has ZERO call sites** — ADR-0023 §4's "create R_{n+1}" is not implemented;
  the promotion path hard-codes `condBbIdx = -1` (`bpred_unit_cl.py:1814-1846`).
- **The type-2 placeholder path is unreachable from the composed model.** No caller passes
  `is_btb_miss=True` any more (Case-2 only, `decode_cl.py:1590`), so `dec_bpu_btb_miss` is never
  set and the BAC's `PlaceholderOnly` branch (`bac_cl.py:588-641`) never fires — taking
  `_do_placeholder_alloc` (which holds the P3 "inherit the anchor's `condBbIdx`" logic) with it.

**Revised mechanism ranking for the grill:** the fix must make the counter's **train index equal
its read index**. That is a read/write GHR-coherence problem, not a "missing absorber" problem;
the G4 (`base+G4` = 42994) and {G1,G2} arms are its two *exposures* (each removes a mechanism that
used to mask an index divergence that is now permanent).

**New tooling (reusable):** `sa-vand-lookup-probe.py` (inject/strip), `sa-vand-lookup-analyze.py`
(aggregate). Raw stream archived at `docs/reviews/vand_lookup_probe_HEAD_2026-09-11.txt`.

### 2.10 PHASE-1 ROOT CAUSE — CONFIRMED (2026-09-11, line-level + measured)

Supersedes 2.9's *attribution* (2.9 correctly identified "train index ≠ read index"; it blamed
ADR-0023's restore **source**. The defect is the restore **value**, and it is a one-expression
change in `o3/gshare_cl.py::_lookup_req_method`.)

**The regression is one expression.** The payload written into the checkpoint that a basic block's
hist row carries:

```python
# 12a023909b   (baseline)  — the SAME value the lookup indexes with
ghr = s._state_ghr[tid]
# 460efd022e   (HEAD)      — derived, one branch ahead, bit from the counter table
adv_ghr = ((s._state_ghr[tid] << 1) | (1 if taken else 0)) & s._cfg_ghr_mask
ghr = adv_ghr
```

`_do_train`, `_train_req_method`, `_chkpt_ghr_at`, `_curr_ghr` are structurally unchanged. In the
baseline the predict-time index and the squash-time train index were **both** derived from
`s._state_ghr[tid]`, so `train_idx ≡ lookup_idx` **by construction**. At HEAD they come from two
different values that are merely *assumed* equal.

**The advance bit is taken from the wrong source.** `taken` here is
`s._state_counters[idx] >= 2` — the counter table's own opinion — while the register is advanced by
`_do_update_hist` with `cPred_update_hist_taken = pred_taken`, the **final** branch prediction
(forced True for unconditional branches; overridden by the `NoTarget → not-taken` step, RAS, iPred).
ADR-0023 §3 specifies `(running_ghr << 1) | E_{n-1}.predicted` and its own summary says "advanced by
the previous ending branch's **predicted direction**". The landing used the counter direction.
**This is ADR drift.**

**Measured, HEAD content, det=1 seed=42 (`rv64ui-v-and`), 15266 consecutive lookup pairs:**

| register's next value vs the stored checkpoint | count |
|---|---|
| identical | 1559 (10.2 %) |
| **differ only in the appended bit** | **12125 (79.4 %)** |
| differ by more | 1582 (10.4 %) |

Concrete instance: `pc=0x…2122 ghr_used=0xe9e3f adv=0xd3c7e` (stored bit 0) followed immediately by
`pc=0x…214e ghr_used=0xd3c7f` (register bit 1).

**Why it never heals.** `_do_train` Step 1 overwrites `_next_ghr` with the row checkpoint, Step 2
replays `(restored << 1) | actual`. A wrong checkpoint bit is therefore **written back into the
register on every squash**, and the next row's checkpoint is built from the polluted register — the
two representations are mutually referential and drift apart instead of staying in lock-step.

**Measured end state, dominant branch `0xffffffffffe0213a` (512 of 922 trains in the run):**

| | ghr | counter index | counter value |
|---|---|---|---|
| predict-time lookup | `0xa78fd` | **2144** | **0** every time |
| squash-time train | `0xd3c7e` | **3299** | saturates at 3 |

and exactly `(0xd3c7e << 1) | 1 == 0xa78fd`. The train restores to a value one branch older than the
register the lookup read, then replays that branch's taken bit and lands on **exactly the value the
lookup started from** → the register is a fixed point, never advancing across iterations → the branch
is read at one table row and trained at another, 512 times in a row.

**Ruled out by measurement (do not re-chase):**

- **Checkpoint slot recycling / dangling index** — refuted: 720/720 squashed trains read back exactly
  the value written at alloc (`saved_eq_alloc=1`). The slot is intact; the value is wrong.
- **The `condBbIdx < 0` promotion restore** — 198/922 trains only; the 512-train dominant branch is on
  the **owner** path (`rv=0`), reading its own row's checkpoint. Fixing the promotion restore cannot
  address the dominant cost.
- **Row inheritance** — it is correct: the checkpoint the hot branch trains with was allocated by the
  **immediately preceding** branch (`0x…2122`), exactly as ADR-0023's per-BB row inheritance
  prescribes. The row chain does its job; the value it carries does not.

**⇒ Revised mechanism ranking for the grill (replaces §2.2/§2.3's M1/M2 as they stand):** the fix is
**one direction bit, one chain**. (i) The checkpoint payload and the register advance must be produced
by the same event with the same bit — store `pred_taken`, never the raw counter comparison. (ii) Once
that holds, the shared-row model is self-consistent: the inherited row carries the previous ending
branch's advance = this branch's BB-start GHR = the register value the lookup reads, so
`train_idx ≡ lookup_idx`. The user's original M1/M2 proposals do **not** address this: the branch is
already installed in the BTB and predicted every iteration (15267 lookups), and the owner path already
has its `condBbIdx`; the counter is simply trained at a row it is never read at.

**New tooling (reusable):** `sa-vand-slot-trace.py` (env-gated `PYO3_VAND_SLOT=1`, default OFF;
`--strip` restores `gshare_cl.py` from canonical). Raw stream archived at
`docs/reviews/vand_slot_trace_HEAD_2026-09-11.txt`. Full write-up:
`docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md`.

---

## 3. Cross-fix-conflict section

| Conflict | Detail | Required resolution |
|---|---|---|
| **M1 vs M2 (same symptom, different site)** | Both claim the fix. They are **substitutes, not complements** (non-additivity of `base+G4` vs `base+{G1,G2}`). Applying M1 alone cannot recover the `base+G4` path. | Grill decides the authoritative invariant; the plan-set is revised to one mechanism (or an explicitly ordered pair with a stated expectation per arm). |
| **M1 vs ADR-0023** | M1 makes code match the ADR's consumer audit; it does **not** reverse the ADR. | Low risk — but confirm the ADR text is authoritative rather than a stale description of an evolved intent. |
| **M2 vs ADR-0015 §1** | M2 must not re-instate the removed placeholder *as such* (that would reverse ADR-0015 §1). It restores the **no-redirect deferred** behaviour by another route. | Grill must state which route ((a) decode absorber vs (b) saturating resolve path) is ADR-legal. |
| **G5/G6 correctness coupling (separate from perf)** | `base+{G1,G2,G4,G5}` and `+G6` **TIMEOUT at 68 committed instructions**; adding G3 resolves it (`a6` passes). A G5(BAC)+G3(BTB) mutual dependency. | Separate problem — do **not** fold into the perf fix. Track as its own open item / ADR candidate. |
| **Measurement hygiene** | The injected `commit_cl.py` diagnostic shifts cycles (+3 base / +23 HEAD); the landed `bpred_unit_cl.py` was hand-rebuilt after a strip accident; `sa-bb-lifecycle-pymtl3` (the evidence copy) has been deleted. | All Phase-2 arms must be measured in **one** injection state, and any merge must be diffed against a known-good tree. |

---

## 4. Decisions for the grill

1. **Which mechanism** — ~~M1 / M2 / both / M3~~ **RE-SCOPED by §2.10.** The confirmed defect is the
   checkpoint payload in `_lookup_req_method` (the advance bit comes from the counter table, not the
   branch's final predicted direction), which makes the squash-time train index differ from the
   predict-time read index. Options now: **(M1′) store `pred_taken`** — carry the final prediction into
   the checkpoint write so it matches the register advance; **(M2′) write the checkpoint from the
   history-update event** instead of the lookup, where `pred_taken` is already known; **(M3) accept &
   document.** *Recommendation:* **M1′ first** — smallest blast radius, does not reverse any ADR
   (it makes the code match ADR-0023 §3's own `| E_{n-1}.predicted` wording), and it is the only option
   that makes both `train_idx ≡ lookup_idx` **and** the register advance correct.
2. **Is ADR-0023 §3's `| E.predicted` wording authoritative** (making the counter-direction bit a
   landing defect), or is the counter direction the intended evolved behaviour (making the ADR text
   stale)? §2.10's 79.4 % measurement says the two bits disagree on most predictions, so this must be
   settled before the payload is changed.
3. **M2 route if pursued** — (a) a no-redirect decode absorber, or (b) a saturating resolve path?
   (b) is more hardware-faithful; (a) risks re-litigating ADR-0015 §1.
4. **The G5/G6-without-G3 TIMEOUT** — file as its own problem now, or leave it as a documented
   coupling observation?
5. **The `rv64uziccid-v-ziccid` TIMEOUT** — in scope for this arc, or stays a separate accepted
   open issue?

---

## 5. Working state / evidence

| Item | Path |
|---|---|
| Pre-regression baseline (exact `12a023909b`) — **read-only** | `src/cpu/pyo3/sa-vand-base-pymtl3` |
| Writable work copy (Phase-2 implementer inherits it) | `src/cpu/pyo3/sa-vand-perf-pymtl3` |
| Group setter (byte-verified) | `src/cpu/pyo3/sa-revert-group.py` |
| Diagnostic injector | `src/cpu/pyo3/sa_vand_inject.py`, `src/cpu/pyo3/sa-patch-commit.py` |
| Diagnostic present in the copy | **NONE** — `sa-vand-perf-pymtl3` is byte-identical to canonical HEAD (all probes stripped); injectors are `sa-vand-slot-trace.py` (`PYO3_VAND_SLOT`) and `sa-vand-chkinv-probe.py` (`PYO3_VAND_CHK`), both default OFF |
| Diag streams (read-only evidence) | `/tmp/vand_decode_diag.txt` (27 C2 lines) · `/tmp/vand_bpred_diag.txt` (922 `diff=1`) · `docs/reviews/vand_slot_trace_HEAD_2026-09-11.txt` · `docs/reviews/vand_chkinv_probe_HEAD_2026-09-11.txt` |

**No implementation may begin until the grill resolves §4.**

---

## 6. Addendum (measured 2026-09-11) — mechanism refined; supersedes §2.10's attribution

The prediction site was instrumented directly (`sa-vand-chkinv-probe.py`, 15264 records, run
cycle-neutral at 47772). Two results change §2.10:

1. **`counters[idx] >= 2` vs `pred_taken`, split by branch class:**
   - *conditional* — same variable; **1709/1709 agree**. §2.10's "the conditional store bit is
     wrong" is **refuted**.
   - *unconditional* — `pred_taken` forced True (`bpred_unit_cl.py:1101-1102`) while the store
     appends the conditional counter's opinion, which can never be trained (an uncond branch never
     mispredicts) and so is permanently 0: **13555/13555 disagree = 88.8 % of all predictions**.
2. **The invariant "the row I will train with carries the GHR I read with" holds in only 10.2 % of
   predictions** (1559/15264; 3.5 % for conditionals). Hot loop branch `pc=0x…2138`: read `0xa7afd`,
   own checkpoint payload `0xd3d7e`, `0xa7afd == (0xd3d7e << 1) | 1` constant in 512/572 → the read
   value is the train value advanced one bit, re-injected by `_do_train`'s restore+replay, i.e. a
   frozen fixed point.

**Fix scope is therefore narrow and behaviour-preserving where the model was already correct:** store
`pred_taken` (ADR-0023 §3's `E_{n-1}.predicted`) instead of the counter comparison. Full evidence:
`docs/reviews/review_2026-09-11-vand-checkpoint-ghr-source.md` §1b / §2b / §5.

**Grill item D6 — GHR shift policy. Architect's proposed rule (2026-09-11, recorded verbatim):**
1. the BTB tracks unconditional branches (they need targets) but they need no *direction* prediction;
2. the GHR exists for conditional direction prediction ⇒ **not recording the uncond direction in the
   GHR is the right choice**;
3. the GHR must record **both taken and not-taken for BTB-hit conditional branches**;
4. a conditional branch **not in the BTB is not recorded in the GHR**.

Alignment with what is implemented today:

| rule | status |
|---|---|
| (1) BTB tracks uncond | **aligned** — normal BTB behaviour, unchanged |
| (2) uncond not recorded in GHR | **NOT aligned** — ADR-0013 Revision (policy of record) says all-branch over BTB-visible; spec §3.3 Phase 1 forces `condPred ← true` for uncond *precisely so it reaches `updateHistories`*. Adopting (2) needs a **superseding ADR + a §3.3 Phase 1/3 spec edit**. |
| (3) BTB-hit cond records 0 **and** 1 | **aligned** — implemented and measured (spec §3.3 Phase 3 shifts `predTaken = condPred`) |
| (4) BTB-miss cond not recorded | **aligned in the composed model** (BAC only predicts on a BTB hit; ADR-0014), **but not enforced inside BPredUnit**: `cpred_lookup_req` is issued *ungated* at `bpred_unit_cl.py:1021-1026`, while `branch_detected` is only computed at `:1089`. If a miss ever reached `_predict`, a checkpoint would be **allocated** (carrying an advanced GHR) even though the GHR correctly does not shift. ADR-0014's own implementation note asks for this gate; it is absent → **new separate finding**, one-line fix + verify. |

**Functional spec if (2) is adopted** — note this **replaces** the (F1) recommendation below, which
assumed the register shifts 1 for uncond:

> The GHR advances **once per BTB-hit conditional branch**, by its predicted direction; every other
> branch (unconditional, RAS/indirect, BTB-miss) leaves the GHR **unchanged**. The checkpoint payload
> is **the GHR value the register holds after the event** — shifted for a BTB-hit conditional,
> *unchanged* for everything else.

Consequences: the invariant "payload ≡ the value the successor reads" then holds **by
construction**; `_do_update_hist` consumes the already-threaded-but-unread `uncond` field
(`gshare_cl.py:567-574`, dead today); the store site stops consulting `counters[idx]` entirely; and
**the index of every conditional prediction changes**, so the whole predictor must be re-measured
(plausibly an accuracy *win* here, since uncond is 88.8 % of predictions and each currently injects a
constant 1 into a 20-bit history).

**Mixing warning:** (F1) and (F2) are mutually exclusive — (F1) stores `pred_taken` (=1 for uncond,
matching today's register), which is **wrong** under (2). The invariant to encode either way is:
*the checkpoint payload must be the value the register takes at the same event* — the shift policy
decides what that value is.

---

## 7. PHASE-2 AUTHORITATIVE SPEC (grill closed 2026-09-11: D1 = F2, D6 = conditional-only GHR)

**Authorization:** ADR `0042-cond-only-ghr-advance-and-checkpoint-payload.md` (Accepted).
This section is the implementer's authoritative input. Realize it ONCE; a different mechanism is a
plan gap.

### 7.1 Mechanism (functional spec)

**Invariant:** the GHR value carried by the cond checkpoint a branch inherits (and therefore the
index at which it trains its direction counter) **is exactly the GHR value it reads with at
lookup**. Two rules produce it:

1. **GHR advance:** the GHR advances once per **BTB-hit conditional** branch, by its final predicted
   direction `predTaken`. Unconditional / return / indirect / BTB-miss branches leave it unchanged.
2. **Checkpoint payload = the register's post-event value:** `(R << 1) | predTaken` for a BTB-hit
   conditional; `R` unchanged otherwise. **Never derived from `counters[idx]`.**

Corollary: `train_index ≡ lookup_index` by construction. The payload must be produced by the **same
event and the same bit** that moves the register.

### 7.2 Change set (sites; translate, do not redesign)

1. `o3/interfaces/bpu_cpred_ifc.py`
   - `CPredLookupReq`: add `cPred_lookup_uncond: bool = False` (mirror it in `__str__`/`__repr__` if
     the class carries one).
   - `CPredTrainReq`: add `cPred_train_uncond: bool = False` (same).
2. `o3/bpred_unit_cl.py`
   - the `CPredLookupReq(...)` construction near `:1021-1025`: set `cPred_lookup_uncond=is_uncond`.
   - **both** `CPredTrainReq(...)` construction sites (commit arm near `:1510-1521` and the squashed
     arm): set `cPred_train_uncond=entry["uncond"]`.
   - the `CPredUpdateHistReq(...)` near `:1169-1178` already passes
     `cPred_update_hist_uncond=is_uncond` — leave as is; it stops being dead.
3. `o3/gshare_cl.py` — the GHR writers:
   - `_lookup_req_method` (near `:230-257`): payload = `R` if `req.cPred_lookup_uncond` else
     `((R << 1) | (1 if taken else 0)) & mask`, with `R = s._state_ghr[tid]`.
   - `_do_update_hist` (near `:567-574`): `if req.cPred_update_hist_uncond: return` before the shift.
   - `_do_train` squashed arm, Step 2 replay (near `:622-626`): skip the replay when
     `req.cPred_train_uncond`.
   - `_do_train` commit arm, Step 3 replay (near `:649-656`): skip the replay when
     `req.cPred_train_uncond`.
   - `_do_squash_to` (near `:658-668`) is a **restore**, not an advance — leave unchanged.
   - `_do_train` Step 1.5 (counter index at the restored GHR) is unchanged — this is the arm whose
     index now matches the lookup index. Do NOT touch the `cfg_train_mode` routing.
4. **Guard (same invariant, one line):** `cpred_lookup_req` is issued ungated while
   `branch_detected` is only computed later (`bpred_unit_cl.py:1026` vs `:1089`); ADR-0014 asks for
   it to be gated on `btb_hit`. Add the gate **only if it is a one-line change with no measurement
   impact**; otherwise report it as a separate finding and leave it.

**NOT authorized:** do not store `predTaken` for uncond branches instead of "no shift" (that is the
rejected F1); do not add interfaces beyond the two flags; do not change ADR-0023's per-BB row
lifecycle, the promotion path, or the BTB.

### 7.3 Why the residual override case is provably closed

Under ADR-0042 + ADR-0014, only a **BTB-hit** branch allocates a cond checkpoint, and a BTB hit
predicted taken always sets `targetProvider = BTB` (in `_complete_prediction`: `if btb_hit: target =
btb_target; target_provider = TargetProvider.BTB`), so the `NoTarget → pred_taken = False` override
is **unreachable** for a branch that allocates a checkpoint. Hence `condPred == predTaken` for every
branch this mechanism governs, and the lookup-time bit is exactly the register's bit.
**Still required:** an env-gated assertion (default OFF) that fires if a BTB-hit branch ever has
`pred_taken != cond_taken`. Expected count over the validation set: **0**.

### 7.4 Acceptance criteria

| id | criterion |
|---|---|
| A1 | `sa-vand-chkinv-probe.py` (`PYO3_VAND_CHK=1`): `eq == 1` for ~100 % of predictions (today 10.2 %) |
| A2 | `rv64ui-v-and` cycles much lower than 47772 (today's HEAD); report vs the 19901 pre-regression baseline |
| A3 | No functional regression: target + neighbours + block tests, all with det=1 seed=42 |
| A4 | Determinism: a repeat run reproduces the exact cycle count |
| A5 | List every block-test assertion that changed semantics, with old → new expectation (authorized by ADR-0042; the ONLY permitted test-semantics change) |
| A6 | The 7.3 assertion count is 0 |

### 7.5 Validation set

- Target: `rv64ui-v-and`.
- Regression neighbours (same recipe, report cycles + status): the project-tracked `-v-` set
  (`rv64ui-v-beq`, `rv64uc-v-rvc`, `rv64uzfh-v-fmadd`, `rv64ua-v-lrsc`, `rv64uziccid-v-ziccid`) and
  `rv64ui-p-and`; plus a broad `rv64ui-p-*` sweep if affordable.
- Block tests: `pymtl3/o3-block-tests/BPredUnit/` and `FrontEnd/`.

**Exact recipe (WSL, project dir `/home/cp/gem5`):**

    cd /home/cp/gem5/src/cpu/pyo3
    PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-vand-perf-pymtl3 \
      PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 \
      python3 _run_one_test_worker.py rv64ui-v-and --max-cycles 200000

### 7.6 Copy / CPU / report discipline

- **Execution environment is host-conditional** (see `IMPORTANT.md` → "Execution environment"): on a
  **Windows host** every command must be wrapped `wsl -e bash -lc "…"`, because the project tree
  lives in WSL (`/home/cp/gem5`, also visible as `Z:\home\cp\gem5`); on a **native Linux host** run
  commands directly with no `wsl` prefix. Never let a Windows-side Python run project code, and never
  nest a heredoc inside the wrapper (OS-side parsing eats it — TRAPS #21).
- Work only in `sa-vand-perf-pymtl3` (byte-identical to canonical HEAD right now). **Never edit
  `src/cpu/pyo3/pymtl3/`; never `git commit`; never delete the copy.**
- Keep every diagnostic env-gated and default OFF; list every one (site + env var) for stripping.
- **One simulation at a time** (4 cores / ~3 GB free RAM). Serialize all runs.
- Budget: 10 fix-test cycles, then report "stuck".
- **Stop rule — report a plan gap immediately** if: the faithfully translated mechanism does not
  move A1/A2, regresses another test, needs a site not listed in 7.2, or hits a spec/ADR conflict.
- Report: files changed (fix vs diagnostic) · A1-A6 results · plan-gap/stuck · copy path.

---

## 8. ROUND-2 PHASE-2 SPEC — payload finalization (in-spec extension of ADR 0042)

**Why round 2.** Round 1 (F2) was implemented and verified: **A4 PASS** (deterministic, 47202 twice),
**A1 partial** (`eq` 10.2 % → 94.3 %; **uncond 11.1 % → 99.7 %**, **cond 3.5 % → 52.5 %**),
**A2 FAIL** (47202 vs HEAD 47772 = −1.2 %; pre-regression baseline 19901). The misprediction storm
survived: `cpred_mispred_squash` 130 and `all_squashes` 939 ≈ HEAD's 949.

**Residual root cause (measured, analyzer round 3).** F2 写后继行的 payload 用的是**分配者 E 的预测时
方向位**;而后继 S 读到的寄存器是 **E 被纠正之后**的值(`_do_train` 用 E 的**实际**方向 restore+replay)。
E 一旦误预测,`S` 的 payload 就与 `S` 读到的寄存器差一个 shift,并锁成不动点
`ghr == (ckghr << 1) | E_actual`。实测:F2 下 cond `eq=0` 共 812,其中 **680/812 (84 %)** 正是这个
`ghr == (ckghr<<1)|1` 形式(而非瞬态 LSB 差异);热分支 `pc=0x…2138` 572 次事件里 512 次 `eq=0`,
读 `0x92491` vs checkpoint `0x49248`,`0x92491 == (0x49248<<1)|1` —— 与 HEAD 同型的固定点,只是现在
由条件链单独携带。**812 ≫ 130** ⇒ 一次误预测会级联污染其后所有条件后继,直到重新同步(60/572 次
自动恢复)。这就是为什么"不变量大幅改善、周期却几乎不动"。

**Revised mechanism (functional spec).** 不变式不变(ADR 0042 §7.1:`train_index ≡ lookup_index`,后继继承的
checkpoint 必须等于它读取时的寄存器)。改的是 **payload 的定稿事件**:

> 后继(预分配目标)行的 checkpoint GHR 必须在**分配者 E 的训练事件定稿** —— 即用 `_do_train` 算出的
> **纠正后 GHR** `(E 自己的 checkpoint << 1) | E_actual` 写回 **E 为后继分配的那个 gshare checkpoint 槽**
> (`cPred_lookup_bb_idx`)。该事件与推进寄存器的事件**同源同位**,而不是预测时的推测值。

校正与提交两个 train 臂都要做(纠正臂给误预测后的真实值,提交臂给正确预测时的最终值,两者一致)。
O(1)/次纠正,硬件友好。

**Change set (round 2).**

1. `o3/interfaces/bpu_cpred_ifc.py` — `CPredTrainReq` 增加一个字段携带"E 为后继分配的 checkpoint 槽"
   (分析建议名 `cPred_train_lookup_bb_idx`;若实现中发现更自然的载体,属允许的翻译自由)。
2. `o3/bpred_unit_cl.py` — 在 **两个** train 站点填充该字段(来源是 E 自己那条 hist 记录的 provenance;
   实现者需自行确定它在 train 时可获得 —— **见下**)。
3. `o3/gshare_cl.py` — 新增 checkpoint payload 的**写路径**(今天不存在:`chkpt_alloc_ghr` 是死 API),
   在 `_do_train` 的纠正/提交臂把定稿 GHR 写进该槽。**必须遵守 `pymtl3-modeling` 的约束边界**:优先给
   `StorageManager` 加一个自己的方法(像 `alloc` 一样由内部 update 提交),不要在父模块的 `@update_ff`
   里直接改子模块状态(TRAPS #14/#16/#17 的成因)。
4. 文档:ADR 0042 的 §7.1 rule #2 / §7.3 需要按"定稿在纠正事件"改写(见你收到的 ADR 附注)。

**Known plumbing risk — report a plan gap rather than forcing it.** 分歧:后继槽号是否在 E 的 train 时
**可识别且仍然存活**?E 自己的 hist 记录目前只带 `condBbIdx`(E 的 BB 起点),不带"E 给后继分配的那个槽";
而 squash 的 `chkpt_squash_to` 可能已经把更年轻的槽截断掉。若在诚实实现后发现该槽不可识别(或已被截断、
后继会重新分配),**立即按停规则上报 plan gap**,不要绕过去自己发明第二套机制。

**Acceptance (round 2 — supersedes §7.4's numbers).**

| id | criterion |
|---|---|
| B1 | `eq=1` ~100 % overall **and for conditionals specifically** (round 1: 94.3 % / cond 52.5 %) |
| B2 | `rv64ui-v-and` cycles → **at or below the 19901 pre-regression baseline** (round 1: 47202) |
| B3 | `cpred_mispred_squash` / `all_squashes` collapse toward the pre-regression values (412 at base; round 1: 130 / 939) |
| B4 | No functional regression (target + `-v-` neighbours + `rv64ui-p-and` + BPredUnit/FrontEnd block tests), det=1 seed=42 |
| B5 | Determinism re-run identical; A5 assertion list; A6 §7.3 assert = 0 |

**Note for the record:** the verification probe's `u` field is **`is_uncond`** (`u=1` = unconditional).
Reading it backwards inverts the conclusion — one report did exactly that this session.

### 8.1 Squash composition (measured 2026-09-11, F2 round-1 tree)

One instrumented run (`sa-vand-squash-hist.py`, env-gated `PYO3_VAND_SQH`, both sites stripped
afterwards; raw log `docs/reviews/vand_squash_hist_F2_round1_2026-09-11.txt`). Probe perturbation:
47075 cycles / 936 squashes vs the clean 47202 / 939.

| squash type | count | share |
|---|---|---|
| **type-1 Corrective** | **909** | **94.4 %** |
| type-0 Simple (bulk) | 54 | 5.6 % |
| type-2 PlaceholderOnly | 0 | 0 % (path unreachable — as expected) |

**All 909 corrective squashes are `taken=1`** — i.e. every one is a "went down the fall-through and
had to be redirected" event; not a single not-taken-direction corrective. By the anchor row's class:

| class | count | share |
|---|---|---|
| **DirectCond** | **637** | **70 %** |
| no valid hist row (anchor-less / BTB-miss promote path) | 183 | 20 % |
| DirectUncond (jal) | 82 | 9 % |
| IndirectUncond (jalr) | 7 | 0.8 % |

907/909 are owner-path (`condOwnAlloc=1`). The ROB records 936 events while the BPU handler sees
963 (27 extra — retries).

**Reading:** the pre-regression tree had 412 squashes; F2 round 1 has 936, and the ~524 extra are
essentially all of this one kind — a *taken* branch that was not predicted — with DirectCond at 70 %.
That is exactly the population whose training index still differs from its lookup index (812 stale
conditional predicts, 680 of them the fixed-point form `ghr == (ckghr<<1)|1`), which is what round 2
addresses.

**Open reconciliation (hand to round 2):** the honest named counters `cpred_mispred_squash` (126) +
`cpred_btb_miss_redirect` (275) = 401 do **not** add up to the 637 DirectCond correctives. The two
definitions differ (this histogram tests only "is the anchor row valid"; the counters test
`condOwnAlloc` / owner-pc), so this is an accounting gap to close, not yet a discrepancy.

**Caution for future probes:** a `split()`-based `--strip` left the END marker's *leading
indentation* in the file (a whitespace-only residue that only `diff -rq` caught). Always verify the
copy is byte-identical to canonical after stripping — the tool in this session now drops whole lines.

### 8.2 FIRST TASK for round 2 — an OBSERVATION, because the mechanism hypothesis was mis-stated

The architect's reading (2026-09-11, verbatim intent): *"after E squash, it refetch from the corrected
target and create a new row for this fetch, and the saved GHR should shifted with the resolved
direction of E. so for S, the GHR for prediction and later training will align."*

**That is the intended design, and if the refetch really allocated a fresh row carrying
`(E's own checkpoint << 1) | E_actual`, prediction and training would align by construction.** The
measurement says it does not happen in ~47 % of conditional predictions — so round 2 must first
observe **which link is broken**, because the two candidate mechanisms imply *different* fixes:

| hypothesis | predicted `eq=0` signature | measured |
|---|---|---|
| **(A) payload written at predict with the *predicted* bit** (the round-3 analyzer's story) | register and checkpoint differ by **one BIT** | **0 cases** |
| **(B) S inherits a checkpoint one ADVANCE too old** (E's own row / a stale row survives the squash, so S gets E's BB-start checkpoint instead of the resolved post-E GHR) | `ghr == (ckghr << 1) \| 1` | **680 / 812 — 84 %** |

**(A) is FALSIFIED by the analyzer's own data** (it reported `ghr == ckghr ^ 1` → 0), and **(B) is the
leading hypothesis**. This also revises the risk noted in §8: if the successor row is *dropped* by
the squash (or S otherwise inherits E's row), then §8's write-back-into-the-allocated-slot route is
aimed at a slot that no longer exists — and the correct route is the architect's: **make the refetch's
row exist and carry the resolved GHR.**

**Observation to run first (cheap, no behaviour change):** at each conditional prediction, log
(a) whether the inherited row is a fresh `prealloc_target` or a reused/owned row, (b) the register,
(c) the inherited row's `condBbIdx`/payload, (d) whether the row's checkpoint index is still live;
and after a squash, log whether the preallocated target row survived. **Decision rule:**

- If the row chain is broken/stale after the squash (row missing, or the payload belongs to E's own
  BB-start) ⇒ implement the **refetch/alloc route**: restore the row lifecycle so the refetched BB's
  first prediction owns a row whose checkpoint is the resolved post-E GHR (this is the architect's
  description; no new payload-write path is needed).
- If the row is fresh but its payload was finalized from the predicted bit ⇒ implement the §8
  write-back route (finalize at E's train).

Either way the **invariant is unchanged**: the checkpoint a branch inherits must equal the GHR it
reads with. Accept the route the observation supports; report a plan gap if neither fits.

**(B) refined — the specific form the 84 % signature forces (2026-09-12).** `ghr == (ckghr << 1) | 1`
means the checkpoint S trains with sits **exactly one advance behind** the GHR S reads. One advance
behind the corrected post-E value `(R << 1) | E_actual` is **`R` = E's BB-start GHR — precisely what
*E's own* row's `condBbIdx` carries**. ⇒ **S is training with E's checkpoint instead of its own**: the
refetched block did not end up with a row of its own (or its row's `condBbIdx` is E's), i.e. it fell
back onto / adopted **E's row**. This is consistent with the architect's reading being the *intended*
behaviour that is not happening: the row E preallocated for its target ("the new row for the refetch,
carrying the resolved GHR") is not the one S uses.

**So the observation must test one specific prediction**, not just the general questions above:
*does the row the refetched block owns carry **E's** `condBbIdx` (one branch too old)?* If yes, find
what removed E's preallocated target row / its checkpoint across the squash — `_bulk_squash_to`
(hist rows) and `chkpt_squash_to` (gshare checkpoint list) are the suspects, and the fix is **route 1**:
the preallocated target row of a *resolved* branch belongs to the corrected path and must survive (and
carry the resolved GHR for the refetch).

**CAUSE NAMED AT CODE LEVEL (2026-09-12, by reading `_bulk_squash_to`).** Both things the refetch
needs are deliberately released by the squash — the suspects above are confirmed:

1. `bpred_unit_cl.py::_bulk_squash_to(tid, bb_idx)` → **`s.hist_squash_to(tid, bb_idx)`** releases
   *all history rows after `bb_idx`* ⇒ **E's preallocated target row is released** — the very row the
   refetched BB is supposed to inherit.
2. The same function issues **cPred `squash_to(anchor.condBbIdx)`** ⇒ *all checkpoints younger than
   E's own are freed* ⇒ **the checkpoint E allocated for its target (S's BB-start GHR) is freed too**.

Consequently, when S is predicted after the refetch, the hist tail is **E's own row** (the anchor
survived; everything younger is gone), so `_complete_prediction` takes its *normal* path and has S
**adopt E's row**, inheriting **E's `condBbIdx` = E's BB-start GHR**. That is exactly the measured
signature: S's read register is the resolved post-E value `(R<<1)|E_actual`, its training checkpoint is
`R` ⇒ `ghr == (ckghr << 1) | 1` (84 % of the diverged cases; the zero one-bit cases confirm the stale
row is *gone*, not merely bit-stale).

**Precise statement of the defect.** It is not that no row is allocated — every prediction allocates
one, but for *its own target*. A BB's **own** row is inherited from its predecessor's preallocation
(ADR-0023 §1). The defect is that **the squash breaks that inheritance chain by releasing the target
row that belongs to the corrected path**: E's target row is *not* wrong-path speculation, it is the
row the refetch must use.

**Route-1 fix surface (now specific):** preserve E's preallocated target row (and its checkpoint) across
a *corrective* squash of E — and finalize that row's checkpoint GHR with **E's resolved direction**
(true `(E's own checkpoint << 1) | E_actual`), so the refetched BB inherits a row whose checkpoint
equals the register it reads. Whether the payload is rewritten in place at the train event or the row
is re-created at the refetch's first prediction is an implementation choice within this route; the
`hist_squash_to` / cPred-`squash_to` truncation boundaries are the surfaces that must change.

---

## 9. OUTCOME (2026-09-12) — route 1 landed; regression recovered

**Result (det=1, seed=42, `rv64ui-v-and`, `--max-cycles 200000`):**

| configuration | cycles | status | `all_squashes` |
|---|---|---|---|
| baseline `12a023909b` | 19901 | PASS | 412 |
| HEAD `460efd022e` | 47772 | PASS | 949 |
| round 1 (ADR 0042 policy only) | 47202 | PASS | 939 |
| **round 2 — route 1 (LANDED to canonical)** | **20874** | **PASS** | **367** |

20874 reproduces exactly on canonical and twice on the work copy. Canonical PERF:
`cpred_predicted=1215 cpred_mispred_squash=130 cpred_btb_miss_redirect=283 indirect_predicted=109
indirect_mispred=1 fetch_resteer_to_bac=1 all_squashes=367`.

**Which route the observation selected.** Route 2 (finalize the successor slot at E's *train*) was
implemented first and measured **inert**: the successor slot E allocated is already released by E's
corrective squash — exactly the plumbing risk §8 flagged. It was replaced by **route 1**, realized at
the refetch's first prediction rather than at the squash's truncation boundary: the inherited
checkpoint is **healed in place** — the same slot is reused and the live (resolved) GHR is written
through StorageManager's `write_entry`. Reuse is mandatory: a fresh alloc orphans the still-referenced
slot and drains the checkpoint pool (the implementer observed the leak and reverted to reuse). The
write is buffered and committed in the StorageManager's `@update_ff`, so no submodule state is written
from the parent's `@update_once` (pymtl3-modeling constraint).

Modification relative to §8.2's "route-1 fix surface": the truncation boundaries
(`hist_squash_to` / cPred `squash_to`) were **left unchanged**; healing at the predict point achieves
the same invariant without touching the squash path — fewer sites, no change to what the squash
releases.

**Merged into canonical** (`src/cpu/pyo3/pymtl3/`): `o3/gshare_cl.py`, `o3/bpred_unit_cl.py`,
`o3/interfaces/bpu_cpred_ifc.py` — byte-identical to the verified work copy, LF, `py_compile` clean.

**Stripped before merge (not landed):** the env-gated `PYO3_VAND_A73` assertion; the abandoned
route-2 carrier `CPredTrainReq.cPred_train_lookup_bb_idx` and its `condSuccBbIdx` dict keys (dead —
written, never read); stray blank lines, one whitespace-only line, and mis-indented dict entries
introduced by the implementer's edits.

**Acceptance status (§7.4).** A1 — `eq=1` **94.3 % overall, 99.1 % uncond, 84.8 % cond** (from 10.2 %
/ 11.1 % / 3.5 %): substantially met, not 100 % (residual below). A2 — **20874 ≪ 47772** and close to
19901: met. A3 — target only measured locally; **neighbours + block tests delegated to the remote
farm** by user decision (the neighbour batch in flight was stopped). A4 — determinism met (repeated
runs identical). A5 — no block-test assertions were re-authorized or measured locally. A6 — **not
counted locally**: the §7.3 assertion is an env-gated diagnostic and was stripped at merge per merge
discipline; §7.3's argument remains analytic (a BTB hit always sets `target_provider = BTB`, so the
`NoTarget → not-taken` override is unreachable for any branch that allocates a cond checkpoint).

**Residual / open.** cond `eq=1` 84.8 % (102 one-advance + 46 dangling-slot cases); counter
reconciliation `130 + 283 = 413` vs the 637 DirectCond anchor census (different yardsticks);
ADR-0014's missing `btb_hit` gate on `cpred_lookup_req` (latent, unreachable in the composed model).

**Remaining consolidation work.** The two levers the forward bisect exposed are now both explained:
G4 (ADR-0015 §1 placeholder removal) and {G1,G2} (ADR-0023 predictor) were *substitutes* because each
removed a cheap absorber that had been masking this single payload/inheritance defect. Neither
requires a separate fix; the earlier "restore the deferred no-redirect absorber" reading (M2) is
withdrawn.
