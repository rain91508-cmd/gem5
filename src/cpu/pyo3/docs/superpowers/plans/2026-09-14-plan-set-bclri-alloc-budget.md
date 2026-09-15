# 2026-09-14 Plan-set: `rv64uzbs-v-bclri` ERROR — hist_buf alloc-buffer-full

Source: pyo3-ci report on commit `a18db3ed62`, perm `711016624`. Only failing `rv64uzbs-v-*`;
the same `AssertionError: StorageManager: alloc buffer full (cfg_max_allocs_per_cycle=2)` also
fails 4 block-Testbench tests (`rv64ui-p-addw/sltiu/srai/sub`). Phase-1 analyzer dispatched
on copy `sa-bclri-alloc-pymtl3` (verified to reproduce the ERROR); returned this report.

---

## Root cause

In a single `@update_once` phase, **three** `hist_buf` (PredictorHistory StorageManager,
`cfg_max_allocs_per_cycle = max(threads*2,2) = 2`) allocation requests collide:
1. resolve-time corrective-squash **promotion** (`_do_squash` → `hist_alloc`, from
   `up_bpu_comb`) — fires first under perm 711016624;
2. concurrent cold-start `_complete_prediction` **own** row alloc;
3. cold-start **target** prealloc row alloc.

The 3rd (cold-target) trips the ADR-0004 pending-budget assert at `storage_manager_cl.py:1121`.

**Landmark corrected (vs my initial note):** the asserting manager is `s.hist_buf`
(hist/bb rows), NOT the cpred checkpoint SM — that is gshare's `s.chkpt` with
`cfg_max_allocs=8` (gshare_cl.py:133). The v-clz P2 fix (ck-pool-full backpressure) is a
sibling but does NOT cover this hist_buf pending-budget case.

## Evidence (firing cycle tract, perm 711016624)

```
[ALLOCBURST-BURST] free=34 tid=0 prev_count=0  up_bpu_comb:995 < _do_squash:2189  (resolve-promo hist alloc)
[ALLOCBURST-BURST] free=0  tid=0 prev_count=1  _predict:1222 < _complete_prediction:1635 (cold-start OWN row)
[ALLOCBURST-BURST] free=15 tid=0 prev_count=2  _predict:1222 < _complete_prediction:1663 (cold-start TARGET row -> EXCEEDS, asserts)
```
`_pending_pa_count` 0→1→2→3. The promo alloc @2189 sits under `except (RuntimeError, AssertionError)`
so it is swallowed; the cold-target alloc @1663 is not under such a guard and propagates →
`AssertionError` → status=ERROR. Hence the schedule-dependence: whichever perm orders the promo
before the cold-start double-alloc crashes (perm 711016624), else it passes (perm 0, PASS @18412).

## Affected block(s)/functions

`bpred_unit_cl.py`: `_predict`/`_complete_prediction` (hist_alloc sites ~1558/1635/1663) and the
resolve-time promotion in `_do_squash`/`_do_update_step` (`hist_alloc` @2189).
`storage_manager_cl.py:1121` assert remains as the invariant guard.

## Proposed mechanism (functional spec — the upstream design direction to grill)

**Invariant restored:** a single cycle never issues more hist_buf allocation requests than the
pending buffer can hold (`_pending_pa_count < cfg_max_allocs`), deterministically; the ADR-0004
assert becomes unreachable under legal scheduling (removes the schedule-dependent silent-drop-vs-crash
divergence).

1. **Gate every `hist_alloc` in `_complete_prediction`** (warm-target, cold-own, cold-target) on the
   pending-alloc budget (a `rdy()`-style check covering both free-rows AND
   `_pending_pa_count < cfg_max_allocs`). On mid-predict budget exhaustion, return the existing
   backpressure response `BPUPredictResp(bpu_predict_resp_valid=False, bpu_hist_full=True)` (mirror
   the pool-full paths @1590-1600 / 1636-1641) so BAC retries the same PC next cycle.
2. **Gate the promo `hist_alloc` on the same budget and skip the promotion cleanly** instead of
   depending on the broad `except (AssertionError, RuntimeError)` swallow — makes the outcome
   schedule-independent (no silent row-drop on some schedules).
3. **BACKPRESSURE, not a capacity bump.** Do NOT raise `cfg_max_allocs` to 3 — that adds an SRAM
   write port (HW-unfaithful). The >2 cycle is *legitimately architected* under ADR-0023
   (cold-start 2 + co-scheduled promo 1); real HW serializes via backpressure.

## Repro recipe + validation set

```
cd /home/cp/gem5/src/cpu/pyo3
PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-bclri-alloc-pymtl3 \
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  PYMTL3_SCHED_PERM_SEED=711016624 \
  timeout 400 python3 tools/sched_bisect/pyo3_run_one.py rv64uzbs-v-bclri --max-cycles 200000
```
Fix must PASS:
- `rv64uzbs-v-bclri` @perm `711016624` AND @perm `0`;
- twin `rv64uzbs-p-bclri`;
- siblings `rv64uzbs-v-{bset,bseti,bclr,bext,bexti,binv,binvi}`;
- `-v-` guards (ziccid-v, fmadd-v, rvc-v, and rv64ui-v-add);
- block suites BPredUnit + BAC + StorageManager;
- (same root cause) the 4 block-Testbench rows `rv64ui-p-addw/sltiu/srai/sub` — expect them to
  return to PASS.

## Spec/ADR ref + flags

- Ref: `BPredUnit_Block_Spec` §3.4 Phase-0 (reject on no-free-row/ck-SM-full → `resp_valid=0`),
  §6.1 Stalled, §1.1 rejected-predict protocol; the 2026-09-13 v-clz note ("backpressure applies to
  ANY LATER allocation inside this predict"); ADR-0023 (per-BB own+target + resolve promo);
  ADR-0004 (`cl_model_checklist_review`, pending-buffer-all — "asserts guard protocol violation").
- **Spec-GAP (minor, non-blocking):** §3.4 Phase-0 lists only "no free row in hist_buf" as the hist
  reject condition; it does not explicitly name the per-cycle **pending-alloc** budget
  (`cfg_max_allocs`) as a mid-predict backpressure condition. The 2026-09-13 "ANY LATER allocation"
  generality already supplies the contract; recommend a one-line spec amendment (to be confirmed in grill).
- **Resolves the status.md OPEN item** "per-BB own+target double-alloc ... may be a REAL alloc
  excess": confirmed it is *legitimately architected* (needed row count), so the fix is
  backpressure, not removing an excess allocation.

## Grill (one decision at a time)

1. **Mechanism choice:** backpressure (option A, recommended) vs `cfg_max_allocs=3` (option B, adds
   a write port / HW-unfaithful)? Recommend **A**.
2. **Promo-path guard:** clean up the `except (AssertionError, RuntimeError)` swallow at the promo
   site into an explicit budget-gated skip (option A, recommended) vs leave the broad except?
   Recommend cleaning it up so the outcome is schedule-independent.
3. **Spec gap closure:** add the one-line §3.4 amendment naming the pending-alloc budget as a
   backpressure condition?

**GRILLED 2026-09-14 — user approved all three points as recommended:** (1) backpressure, warehouse
no `cfg_max_allocs` bump; (2) clean the promo-path broad except into an explicit budget-gated skip;
(3) one-line `BPredUnit_Block_Spec §3.4` amendment. Phase-2 implementer authorized on the shared
copy `sa-bclri-alloc-pymtl3` (inherits analyzer's `PYO3_ALLOCBURST_DIAG`).

### Phase-2 IMPLEMENTER PLAN-GAP (2026-09-14)

Mechanism realized ONCE faithfully (diff-confirmed: 3 mid-predict budget gates + promo skip; no
`cfg_max_allocs` bump). Result: assert gone but **ERROR → TIMEOUT**, not PASS:
- `rv64uzbs-v-bclri` @`711016624` → `exit=None cycles=200000 status=TIMEOUT`. Self-sustaining stall
  at PC `0xffffffffffe02124`: `BAC:[T0:Running:…a02124:ack=0:ftq=0] BPU:hist=59 FTQ:[cnt=0] Fetch:Active FtqWait` — BAC retries the same PC forever, 59 hist rows held.
- @perm 0 → PASS @18412 (ok); twin p-bclri PASS; siblings PASS; -v- guards PASS (ziccid-v inconclusive).
- **BAC block suite regressed +8** in-copy (baseline 1 fail → 9 fail; e.g. `test_squash_to_clears_bpred_hist`: `bpu_squash_to` not called) — needs attribution.

**PLAN GAP — new mechanism needed (grill trigger):** under perm 711016624 the three hist_alloc
(resolve-promo + cold-own + cold-target) co-schedule **every** cycle, so budget-gating the 3rd defers
forever (backlog never drains) — the ">2 is legitimately architected; HW serializes via backpressure"
premise does NOT terminate for this schedule. OPEN questions for round-2 analyzer:
(a) does warm-path really need a fresh target row every co-scheduled cycle (can the target row be
   reused/own-pinned, i.e. is any of the 3 allocs architecturally redundant — the "REAL alloc excess"
   suspicion reopened)?
(b) what mechanism guarantees that a deferred alloc eventually completes (termination), OR removes
   the need for it, under capacity 2 without a cfg bump (user-rejected HW-unfaithful port add)?
(c) attribute the BAC +8: pre-existing stale vs the promo-guard/gating change (squash_to no longer
   called when budget-exhausted?).

### Phase-2 Round-2 ANALYZER (2026-09-14) — orphaned lookup checkpoint = the 1:1 break

Diagnosed the plan-gap origin precisely (with env-gated `PYO3_CK1TO1_DIAG` in the copy):
- **hist_buf (cap 2) and gshare `s.chkpt` (cap 8) are BOTH depth 64.** ck pins full while hist stays
  near-empty (surplus ck−hist = **+24**, livelock-stable; `lk_ck(3283) − (hW 3055 + hCT 204 = 3259)
  = +24` exactly).
- **The violator = orphaned lookup checkpoint:** `gshare_cl.py:282` `chkpt_alloc` in
  `_lookup_req_method` commits **unconditionally per predict**; the paired warm/cold-target **hist row
  is then vetoed by the hist per-cycle budget gate** (cap 2, co-scheduled resolve-promo + cold-own ate
  it). Predict is rejected `bpu_hist_full` AFTER the ck was committed, with **no rollback**; BAC
  retries the same PC → another orphan ck, no hist. Orphan cks drain only via full squash-truncation,
  which the pinned pool prevents → ck climbs to 64; `cpred_lookup_req.rdy()`=false → early gate
  (bpred:1134) backpressures → no commit/squash → self-sustaining livelock.
- **1:1 invariant IS intended** (ADR-0023: per-BB "one row ↔ one checkpoint"); cold-own ck (bpred
  cold-start `cpred_chkpt_alloc_ghr`) is correctly 1:1 paired (owP:histP=169:169). The break is the
  non-transactional lookup-ck vs hist-alloc.
- BAC block-suite +8 = **STALE** (the 9 fails mock `bpu_squash_to`/never run BAC `up_bac`, persist
  with budget gates off — exonerates the implementer's gate change).

### Phase-2 GRILL (2026-09-14) — AUTHORIZED revised mechanism: "check-all-before-any"

USER-AUTHORIZED ("按这个方案来"). Replace the round-1 hist-alloc-budget-only gates with an atomic
pre-commit gate:
- **(A) Early gate before ANY alloc** (at `_predict`'s entry / before `cpred_lookup_req`): compute
  THIS predict's full per-path pool need (cold = 2 hist [own+target] + 2 ck [lookup+cold-own-ghr];
  warm = 0-1 hist [target] + 1 ck [lookup]; RAS/indirect add their pools for call/return/indirect),
  require **every** needed pool can cover its need; if not, reject with the existing
  `BPUPredictResp(bpu_predict_resp_valid=False, bpu_hist_full=True)` **before committing anything**.
- **(B) Hist budget shared with the resolve-promotion**: the co-scheduled resolve-promotion
  (`_do_squash`) must draw from the SAME hist per-cycle budget accounting, so one cycle's promo cannot
  steal the budget after the predict pre-checked it. Predict path + promo path share one budget check.
- Restores the 1:1 invariant atomically (never commit a doomed ck), terminates the livelock, NO
  `cfg_max_allocs` bump. Rolls back/supersedes round-1's three hist_alloc-site gates (which deferred
  hist but left the orphan ck).

**Pre-implementation verification the implementer MUST confirm (else report plan-gap):** that the
predict path and the resolve-promotion truly share one `@update_once` accounting point and the
pending-alloc budget read at pre-check is stable between the pre-check and the alloc (i.e. the 
promo + predict run in the same combinational phase against the same `_pending_pa_count`; pymtl3
runs each `@update_once` block atomically).

### Phase-2 Round-3 IMPLEMENTER (2026-09-14) — (A)+(B) realized; orphan ck FIXED; residual = deep liveness gap

Realized (A)+(B) faithfully on `sa-bclri-alloc-pymtl3`: atomic `_bpred_atomic_pool_gate` +
`_sm_can_cover` before `cpred_lookup_req`; removed round-1's three mid-predict hist gates; promo
budget gate moved before the promo's `cpred_chkpt_alloc_ghr`. **The 1:1 / orphan mechanism WORKED as
specified:**
- **ck orphan eliminated:** ck pool never pins full (`ck_free≈60`); **hist:ck alloc = 3636:3636 (exact 1:1)**.
- perm 0: **PASS @18296** (no regression on the passing path).
- Ordering verified: predict + promo are separate `@update_once` blocks but share one
  `hist_buf._pending_pa_count`; pymtl3 atomic run ⇒ budget read at pre-check is stable vs a same-cycle promo.

**PLAN-GAP (residual, 2nd revision round → ESCALATE):** target perm `711016624` still **TIMEOUT**
(same terminal lockup PC `0xffffffffffe02124`): `BPU:hist=63 FTQ:[cnt=0] Fetch:FtqWait`, **pipeline
empty** (IEW/ROB/IQ/Decode Idle). Even with exact 1:1, **hist_buf itself fills to 63/64** and the
**PRE-EXISTING `hist_is_full()` early gate (`bpred:1211`)** backpressures BAC; with an empty pipeline
**no commit-walk release and no squash arrive** to drain the 63 speculatively-held hist rows →
self-sustaining livelock. This is the SAME deep liveness gap the P1 illegal/0x1f8 arc already hit:
**FTQ §7 has no reclamation for drained/wrong-path speculative rows** (no conflict with the committed
round-28 commit-anchor fix — here there are NO commits at all to walk).

**Decision fork for the user:** (1) keep the validated 1:1/ck fix (real win, fixes the ck orphan) and
treat the residual as the known pool-permanent-fill liveness gap (also seen in rvc-illegal/known-`-v-`
loops); (2) grill a NEW liveness/drain mechanism for hist_buf permanent-fill under an empty frontend
— with the known P1 round-3 landmines (blanket self-loop-reuse regressed legit `-v-` spins;
wholesale drain-discard livelocked); or (3) hold bclri pending the broader hist-liveness resolution.

### RESOLUTION (2026-09-14) — SCHEDULING CONSTRAINT, not a liveness bug (bisect-verified)

User chose fork 1 (keep the 1:1/ck fix) and asked "is it a schedule issue?" — **YES.** A SCHED_BISECT
on the copy proved the residual TIMEOUT is a **missing same-cycle `U<U` constraint**, not a
schedule-independent liveness gap:
- **Minimal fix = 1 constraint**, generalized to 5 symmetric edges in `o3_core_cl.py construct`:
  `U(<int|mem|float|branch|vector>_iq.up_fu_early_complete) < U(lsq.up_bc_contribute)`.
- Same-cycle dataflow: `lsq::up_bc_contribute` (lsq_parent_cl.py:2439) builds `bc_iew_has_stores_to_wb`
  from the store/branch-completion state updated by the IQ `up_fu_early_complete` marker. On the bad
  perm (`hist_buf.up_process` at pos 49, after `bac::up_tick`/`up_backward_bus`/`up_squash_walk`),
  the BC contribution misses that cycle's completion → the commit-walk release never fires → `hist_buf`
  fills 63/64 → the `hist_is_full()` early gate backpressures BAC → empty frontend → permanent stall.
  The gate ordering makes release-before-predict → rows free in time.

**MERGED to canonical (fix-only, diagnostics stripped) + VERIFIED-PASS:**
- `storage_manager_cl.py`: `_count_free_available()` (fix helper for the atomic gate).
- `bpred_unit_cl.py`: `_sm_can_cover` + `_bpred_atomic_pool_gate` + the `_predict` pre-commit gate call
  (fix). NOTE: the copy's `_ras_cur = s.ras.head(tid)` change was deliberately NOT merged (RAS not
  exercised by bclri; separate concern).
- `o3_core_cl.py`: the 5 `U<U` scheduling edges (fix).
- **Canonical VERIFIED-PASS** (verification sub-agent): `rv64uzbs-v-bclri` PASS @18296 at BOTH perm
  `711016624` and perm `0`, sweep 1-9 all PASS, no `UpblkCyclicError`; twin p-bclri + siblings 7/7 +
  guards (rvc-v/add/fadd-v) PASS; block suites LSQParent 265 / BPredUnit 94p2f (pre-existing stale) /
  StorageManager green — **no net-new**. STAGED (index = last known good).