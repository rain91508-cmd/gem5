# Review — `rv64ui-v-and` regression: the direction counter is trained at an index it is never read at

Date: 2026-09-11 · Session: debug13 · Phase 1 (analysis) — evidence report
Scope: `460efd022e` vs `12a023909b`, test `rv64ui-v-and`, det=1 / seed=42 / perm=0.

## Question this report answers

"After a no-lookup branch is squashed it is installed into the BTB and trained, so the next
prediction should include it — **what exactly is missing that still causes the extra squashes?**"

## Measured setup

Probe injected into `<copy>/o3/gshare_cl.py` (env-gated `PYO3_VAND_LOOKUP=1`, default OFF),
logging one line per cpred action:

- `LK pc=… ghr=… idx=… cnt=… taken=…` — a **predict-time lookup** (only reachable on a BTB hit:
  `bpred_unit_cl.py` reaches `_lookup_req_method` via Step 2 of `_predict`).
- `TR pc=… bb=… ghr=… idx=… cnt=… taken=… sq=… node_after=…` — a **counter train**;
  `sq=1` = the squash-time arm (`_do_train`, `cPred_train_squashed`), `sq=0` = commit arm.

Tree: `sa-vand-perf-pymtl3`, reset to **pure HEAD** (`sa-revert-group.py HEAD all`, the
`commit_cl.py` diagnostic stripped) — verified byte-identical to canonical for all 10 files,
plus the gshare probe. Run: `cycles=47795 status=PASS` (baseline 47772; the +23 is the probe's own
cost and is identical to the earlier injection perturbation, so the run is comparable to the
arm set). Instrumentation only — **no behavioural change**.

Tools: `sa-vand-lookup-probe.py` (inject/strip), `sa-vand-lookup-analyze.py` (aggregate).
Raw evidence: `docs/reviews/vand_lookup_probe_HEAD_2026-09-11.txt` (16189 lines).

## Result 1 — the no-lookup branch IS installed and IS predicted (so "install + train at squash" already happens)

| quantity | value |
|---|---|
| predict-time lookups (LK) | **15267** |
| counter trains (TR) | **922** (all `sq=1` — every train in this run is the squash arm) |
| distinct PCs looked up | 47 |
| distinct PCs trained | 59 |
| PCs trained but never looked up | **12** (all with 0–2 events; these are `pc=0x80000002`, `0xffffffffffe0251e`, … ) |
| PCs looked up but never trained | **0** |

`_predict` (hence a cpred lookup) is only reached on a **BTB hit**. 15267 lookups therefore mean
15267 BTB hits: **the installs land, and the branches ARE included in the next prediction.**

Hottest branches:

| pc | TR | LK |
|---|---|---|
| `0xffffffffffe0213a` | 512 | 572 |
| `0xffffffffffe02496` | 127 | 268 |
| `0x8000294e` | 62 | 62 |
| `0xffffffffffe026b2` | 61 | 61 |
| `0xffffffffffe02796` | 61 | 636 |

The top 7 PCs carry **~870 of the 922** train events. So the "storm" is a handful of loop-back
branches, each mispredicting roughly once per loop iteration.

⇒ **The user's M2 ("install into BTB and train so the next prediction includes the cond branch")
is already implemented and empirically working.** `cfg_updateBTBAtSquash=True` by default
(`bpred_unit_cl.py:238`); the resolve-time promotion (`bpred_unit_cl.py:1803-1846`) fires
`cpred_train_req(..., squashed=True)` and `btb_update_req` (`:1990-2017`).

## Result 2 — the counter IS trained, and it DOES saturate — but at an index nobody reads

For `pc=0xffffffffffe0213a` (512 trains / 572 lookups):

| side | GHR used | index | counter observed |
|---|---|---|---|
| **lookup** (read) | `0xa78fd` ×512, `0xfd38b` ×59, `0x3f4eb` ×1 | 2144 / 790 / 1142 | **0, every single time** |
| **train** (write) | `0xd3c7e` ×512 (single value) | 3299 | ramps 0→1→2→3, **saturates at 3**, `taken=1` |

The trained counter reaches the fully-taken state (3) and stays there — but it lives at index
**3299**, while every one of the 572 lookups reads index **2144** (counter 0 ⇒ predicts
not-taken ⇒ for an always-taken branch ⇒ corrective squash ⇒ repeat forever).

Global aggregate:

| measure | value |
|---|---|
| distinct `(pc, idx)` pairs **trained** | 91 |
| distinct `(pc, idx)` pairs **looked up** | 498 |
| **overlap** | **1** |
| train events whose `(pc, idx)` is ever a lookup `(pc, idx)` | **2 / 922 = 0.2 %** |
| distinct GHR values seen at train | 77 — of which **67 never appear at lookup at all** |
| **counter value read at lookup** | `0` in **15234 / 15267 = 99.8 %**; `1` ×32; `2` ×1 |

**The direction predictor is, in effect, untrained at read time.** That is the whole regression:
15234 of 15267 lookups read a cold counter, so nearly every taken conditional is predicted
not-taken, redirects at resolve, and squashes.

## Result 3 — where the read index and the write index come from (code)

Both sides are agreed on the PC key — no PC/width mismatch:

- lookup pc: `_last2byte_key(pc, btb_inst_size)` (`bpred_unit_cl.py:1023`)
- train pc: `_last2byte_key(entry["pc"], …)` (`bpred_unit_cl.py:1473`, `:1906`)
- verified numerically: `(lookup_pc>>shift) & 0xFFF == (train_pc>>shift) & 0xFFF == 0x09D`

The divergence is **purely the GHR value**, and the two GHRs come from two different mechanisms:

- **Read side** — `_state_ghr`, used by `_lookup_req_method` (`gshare_cl.py:239`).
  It is advanced **speculatively at predict time**, one bit per predicted branch
  (`bpred_unit_cl.py:1167-1179` Step 7 → `cpred_update_hist_req` → `gshare_cl.py:567`
  `_do_update_hist`), and restored at squash by `_do_squash_to`.
- **Write side** — the checkpoint GHR, stored at lookup as
  `(state_ghr << 1) | pred_taken` (`gshare_cl.py:246-252`) and read back by
  `_train_req_method` into `_pending_train_saved_ghr` (`gshare_cl.py:287-294`).

`_do_train` trains at the **write-side** value; `_lookup_req_method` reads at the
**read-side** value. These are the same number only if `_state_ghr` and the checkpoint chain are
bit-identical at all times. Measured, they are not — for the hot branch they never coincide, and
67/77 train-GHR values are not lookup-GHR values at all.

This is **not** covered by ADR-0023's "Consumer audit (confirmed self-consistent)": that audit
checked only that the three *readers of a checkpoint* agree with the store-time advance
(`_do_train`, `squash_to`, `_chkpt_ghr_at`). It never audited the pair
**(read-time `_state_ghr` register) vs (write-time checkpoint chain)** — which is the pair that
actually has to match for a counter to be trained where it is read.

## Verdict on the user's two mechanisms

| proposal | verdict |
|---|---|
| **M1** — "the no-lookup branch's `condBbIdx` should be inherited like the hist buf, so at squash time `condBbIdx` can be used for the restore" | **Right instinct, wrong site and insufficient.** The restore already uses the checkpoint via `condBbIdx`; the measured failure is that the checkpoint's *value* ≠ the read-time GHR. And the hot branches are already owner rows (`condBbIdx >= 0`, e.g. `bb=28`), not anchor-less promotions — only 198 of the 922 events are on the `condBbIdx < 0` promotion path, and the 512-event hot branch is not one of them. |
| **M2** — "after the no-lookup branch is squashed it should be installed into the BTB and trained, so the next prediction should include the cond branch" | **Already implemented and empirically working** (Result 1). It cannot be the missing piece. The branch *is* in the next prediction; it is predicted with the wrong direction. |

## What is actually missing

**The invariant "the index a direction counter is trained at is the index it will be looked up
at" is not maintained.** Concretely: `gshare`'s read path (`_state_ghr`) and its write path
(the per-BB checkpoint chain) are two GHR representations with no reconciliation; once they
diverge, training is a no-op and the predictor degenerates to always-not-taken.

Also found, and relevant to the fix shape (not the cause of the 512-event hot loop):

- **`chkpt_alloc_ghr` is dead code.** ADR-0023 §4 requires the promotion to
  "create R_{n+1} = `(R_n GHR << 1) | own_resolved_direction`". The API is wired
  (`bpred_unit_cl.py:616-617`, `gshare_cl.py:193`), but it has **zero call sites**; the promotion
  path (`bpred_unit_cl.py:1814-1846`) creates the row with a hard-coded `condBbIdx = -1`.
- **The type-2 placeholder path is dead in production.** After the ADR-0015 §1 Case-3 removal no
  caller passes `is_btb_miss=True` (`decode_cl.py` now calls `_initiate_decode_squash` only from
  Case-2 with the default `is_btb_miss=False`), so `dec_bpu_btb_miss` is never set and the BAC's
  `SquashType.PlaceholderOnly` branch (`bac_cl.py:588-641`) never fires. Consequently
  `_do_placeholder_alloc` — which carries the P3 "inherit the anchor's `condBbIdx`" logic the user
  is describing — is unreachable from the composed model. This is why "inherit condBbIdx" reads as
  missing: the code that does it exists, on a path nothing drives any more.

## Repro

```bash
cd /home/cp/gem5/src/cpu/pyo3
python3 sa-revert-group.py HEAD all                      # reset the copy to pure HEAD
python3 sa-vand-lookup-probe.py <copy-abs-path>          # inject the probe
PYO3_PYMTL3_COPY=<copy> PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 PYO3_VAND_LOOKUP=1 \
  python3 _run_one_test_worker.py rv64ui-v-and --max-cycles 200000
python3 sa-vand-lookup-analyze.py /tmp/vand_lookup.txt
python3 sa-vand-lookup-probe.py <copy-abs-path> --strip  # remove the probe
```

## Open (Phase-2 discrimination)

The exact provenance of the divergence — whether the checkpoint chain leads/lags `_state_ghr`,
whether it is the store-time `pred_taken` bit vs the squash replay of the *actual* bit, or
checkpoint-row recycling — needs one more probe (log the checkpoint row's `valid`/`ghr`/owner
alongside the train index). What is already established is the failure itself and its size.
