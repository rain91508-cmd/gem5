# 2026-09-14 Plan-set: pyo3-ci block-test audit (36 failures on HEAD `a18db3ed62`)

Source: pyo3-ci regression report (commit `a18db3ed62`, FAIL 36/2672). Phase-1 analyzers
dispatched 2026-09-14 on copies `sa-alloc-real-pymtl3` / `sa-bac-stale-pymtl3` /
`sa-bpu-fe-stale-pymtl3`; all returned.
Cross-ref ADRs: ADR-0023 (per-BB hist-row + FT-end exclusive end), ADR-0042 (conditional-only GHR
advance), ADR-0043 (carry predict-time read GHR), ADR-0015 §1 (Case-3 placeholder removed), debug15
P1 round-21/28 (commit-origin Simple squash anchor from `head.robhi_bb_idx`).

---

## Decision summary (READ FIRST)

The 36 failures split into **two populations**:

1. **18 STALE TESTS** — assert behavior superseded by a live ADR/landed change. **These get RE-WRITTEN
   (test-only).** This plan-set authorizes the re-writes (Problems A+B).
2. **~14 REAL over-allocation (alloc-buffer-full) — NOT a test-update.** The `hist` StorageManager
   cap `cfg_max_allocs_per_cycle = max(threads*2, 2) = 2` (`bpred_unit_cl.py:510`) is undersized for
   ADR-0023's per-BB cold-start own+target double-alloc (2/cyc) plus a coalescing 2nd event
   (promote-alloc or a 2nd predict) → >2 allocs/cyc → assert `_pending_pa_count < _cfg_max_allocs`
   (`storage_manager_cl.py:1121`) fires. **This is a model/config capacity fix, NOT a test rewrite.**
   It overlaps the parallel session `sa-bclri-alloc-pymtl3` (same bpred hist SM). See flagged
   finding **C**. **Do NOT mask it by editing test assertions.**

**Cross-fix conflicts:** no two stale-test plans touch the same file lines. Problem A rewrites
`o3-block-tests/BAC/test_bac_cl.py`; Problem B rewrites `o3-block-tests/BPredUnit/{test_bpred_unit_cl.py,
test_bpu_update_train_cl.py}` + `o3-block-tests/FrontEnd/test_frontend_cl.py`. The model alloc-cap
change (finding C, parallel session) touches `o3/bpred_unit_cl.py` — **no overlap** with any test-only
edit. Problems A & B run in parallel; finding C is coordinated with the parallel bclri session (merge
the model cap there and re-run these tests after).

---

## Problem A — BAC stale tests (9)

Copy: `sa-bac-stale-pymtl3`. All confirmed stale on copy.

### A1. squash-TO (7) — squash anchor source changed
`TestBPUSMTAndValidation::test_squash_to_uses_bpu_history_valid`,
`TestBPUSquashTo::{test_squash_to_calls_bpu_squash_to, test_squash_to_clears_bpred_hist,
test_squash_to_skips_zero_hist}`, `TestSpecCrossCheckGaps::{test_squash_to_passes_tid,
test_squash_to_passes_tid_nonzero}`, `TestSquashHandling::test_squash_bpu_histories`.
- **New contract:** `_squash_bpu_histories(tid)` reads the anchor from BAC's OWN
  `_next_last_valid_bb_idx[tid]` (NOT `ftq_get_oldest_bpu_anchor`), and issues
  `bpu_squash_to(BPUSquashReq(valid=True, tid=tid, bb_idx=anchor))` iff `anchor >= 0`.
- **Rewrite:** drop the `bac.ftq_get_oldest_bpu_anchor.method = lambda tid: X` mock and the FTQ-insert
  setup (now dead); set `bac._next_last_valid_bb_idx[tid] = X` directly; keep the `bpu_squash_to`
  mock; assert exactly one call carrying `anchor=X` + correct `tid`. For the `-1` case assert zero
  calls. Reconcile the docstring of the not-failing `test_squash_to_empty_ftq` (its premise changed).

### A2. end_pc exclusive-end (2) — ADR-0023 item 9
`TestGenerateFetchTargets::{test_btb_hit_with_taken_prediction, test_btb_hit_with_not_taken_prediction}`.
- **New contract:** FT-end `end_pc = branch_pc + inst_size_bytes` (exclusive), not `branch_pc`.
- **Rewrite:** update expected `end_pc` accordingly (taken branch at `0x1000` → `end_pc 0x1004`;
  not-taken at `0x1004` → `end_pc 0x1008`); `get_pc`/target assertions unchanged.

### Problem A validation
9 rewritten tests pass on `sa-bac-stale` + full `o3-block-tests/BAC/test_bac_cl.py` green + seed sweep
(`PYMTL3_SCHED_PERM_SEED`/`PYTHONHASHSEED`) to exclude schedule dependence.

---

## Problem B — BPredUnit + FrontEnd stale tests (9)

Copy: `sa-bpu-fe-stale-pymtl3`. All confirmed stale on copy.

### B1. Placeholder class (5) — ADR-0015 §1 / ADR-0023 item 2: Case-3 type-2 placeholder removed
`test_bpred_unit_cl.py::TestPlaceholderAllocation::test_placeholder_commit_time_corrective_squash`;
`test_frontend_cl.py::{TestBPUSquashInPlaceholder::test_bpu_placeholder_squash_issued,
TestEndToEndBTBMissAndTraining::{test_btb_miss_placeholder_detection, test_btb_miss_then_training_flow,
test_prediction_switch_not_taken_to_taken}}`.
- **New contract:** no caller emits `squash_type==2`. The no-lookup conditional flows through decode and
  is owned by resolve-time **type-1 promotion** (`_do_squash` invalid-anchor path, incl. `chkpt_alloc_ghr`).
- **Rewrite:** assert **0** type-2 squashes; exercise resolve-time type-1 promotion on an
  invalid/anchor-missing entry; assert promotion owns the row (pc/target written, `endBlocked=True`,
  BTB installed, `cpred_btb_miss_redirect` pulse); BAC stays Running. Prediction-switch test driven by
  counter learning, not a placeholder.

### B2. GHR-advance / training (2) — ADR-0042 conditional-only GHR + last-2-byte keys
`test_bpu_update_train_cl.py::TestBPUTrainPipeline::{test_combined_training_pipeline,
test_combined_training_pipeline_commit_mode}`.
- **New contract:** GHR advances once per BTB-hit **conditional** branch by its predicted direction;
  uncond/RAS/indirect/BTB-miss leave GHR unchanged. Counter indexed at last-2-byte key.
- **NOTE (cross-cutting):** these 2 currently crash on the alloc-buffer-full assert FIRST under det-sched
  (per-BB own+target + boot alloc). Their rewrite therefore ALSO needs either (a) the model alloc-cap
  fix (finding C) to land first, or (b) harness pacing (insert `sim_tick()` between predicts) so they
  reach the (updated) assertion. Authorize (b) as a test-only mechanism so Problem B is independent of
  the parallel model fix.
- **Rewrite:** bootstrap under pended-per-cycle alloc discipline; assert not-taken-till-threshold and
  counter value at the conditional-shifted last-2-byte key; commit-walk arm trains per
  `cfg_cpred_train_mode`.

### B3. Drain-complete (1) — ADR-0016 release gate + ADR-0042 finalization
`test_bpred_unit_cl.py::TestDrainComplete::test_drain_complete_true_after_commit`.
- **Rewrite:** `drain.complete` True only after the full commit-walk drain AND pending cpred ops flush
  (more ticks); assert transition on the released row rather than a fixed 2-tick True.

### B4. BTB-update skip (1) — last-2-byte + install-on-first-taken / Return-First-Write
`test_bpred_unit_cl.py::TestSkipBTBUpdateNoRequiresBTBHit::test_btb_update_skip_logic`.
- **Rewrite:** assert the call installs the entry at its last-2-byte set/way (tag match), return/indirect
  not installed — addressing-agnostic, not an exact global count.

### Problem B validation
9 rewritten tests pass on `sa-bpu-fe-stale` + full BPredUnit & FrontEnd suites clean
(no new failures) + seed sweep.

---

## Flagged finding C — alloc-buffer-full = REAL (NOT a test update)

**Affected (14):** Testbench `rv64ui_p` {rv64ui-p-addw, -sltiu, -srai, -sub} (real ISA runs, schedule-
dependent: PASS in `p-` 204/204 same CI run, FAIL under `PYMTL3_SCHED_PERM_SEED=711016624`), BAC
`test_update_pc_forwards_is_uncond`, BPredUnit (7) squash_to_removes / placeholder_allocates_after /
placeholder_no_squash_to / predict_return_pops_ras / simple_squash_removes / ras_overrides_btb_target /
update_commits_oldest_entries, BPredUnit combined_training ×2 (assert reached only with harness pacing).

**Root cause (analyzer A confirmed):** `hist_buf` `cfg_max_allocs_per_cycle = max(threads*2,2)=2`
undersized vs ADR-0023 per-BB own+target (2/cyc) + a coalescing 2nd event (promote @`_do_squash:2189`
or a 2nd predict) => 3-4 allocs/cyc.

**Recommended mechanism (to grill):** raise the hist cap to `threads*2 + threads` (=3 @1T) minimum for
the composed collapse, `threads*4` (=4) to also absorb block-harness 2-predict batching; the legit
per-BB need is a hard 2, so this is a FIFO-depth shortfall, not a leak. Alternative: re-pace harnesses
to 1 predict/cycle (test-only) for the 8 block unit tests, but the 4 real-ISA Testbench tests CANNOT be
re-paced and need the model cap.

**Coordination:** the parallel session `sa-bclri-alloc-pymtl3` already pinpoints the same SM/cap
(`bpred_unit_cl.py:510`, `storage_manager_cl.py:1121`). **Land the model alloc-cap change there / a
dedicated model plan — do NOT duplicate it in Problems A/B** (test-only). Re-run Problem A/B tests +
the 4 Testbench ISA once the cap lands.

---

## Grill gate result (2026-09-14)

User did not respond to the 3 grill questions (skipped as unnecessary; original instruction already
authorized "if tests outdated by recent ADR/plan → update tests"). Proceeding with the recommended
defaults: (1) rewrite the 18 stale tests (Problems A+B) test-only; (2) alloc-buffer-full is REAL —
land the model hist cap fix in the parallel `sa-bclri-alloc-pymtl3` session, do NOT mask by editing
test assertions here; (3) re-pace the `combined_training*` harness (insert `sim_tick()`) in Problem B
so the rewritten assertion is reachable independent of the model cap.

## Grill gate result (2026-09-15) — finding-C v2: LAZY-SUCCESSOR supersedes the cap-raise

User-directed design (Q1): "separate the cold start into its own cycle, while stall the prediction so
next cycle the initial fetching BB can have a row." Phase-1 analyzer (copy `sa-lazy-coldstart-pymtl3`)
confirmed and REFINED it: eager successor removal is a **warm+cold collapse**, not cold-only — the eager
successor row R_{n+1} is consumed only by the next predict's warm tail-reuse, so every predict must
self-allocate its own row (1 hist alloc/predict). Result: per-cycle ≤ `1 predict + 1 promote` = 2 ⇒ no
`StorageManager: alloc buffer full`, **fixes the 4 real-rv64ui-p Testbench ISA crashes, NO cap raise
needed (SUPERSEDES the parallel cap-raise direction)**. Checkpoint-GHR `train_index ≡ lookup_index`
holds **by construction** and structurally removes the ADR-0042 route-1 one-advance-stale successor
class. Code: keep `cold-own`(~L1635)+`promo-tail`(~L2189); drop `cold-target`(L1642-1666), warm
tail-reuse(L1443-1472), `warm-target`(L1558); cap `:510` unchanged. **Tests: revert 7 counts** — the 5
`==3→==2` (simple_squash L440, update_commits L552, squash_to L1245, placeholder_allocates L1388,
placeholder_no_squash L1600) + 2 derived `==4→==3` (placeholder_allocates L1410, placeholder_no_squash
L1623). **Spec: ADR-0023 "one row per BB + eager successor" is contradicted → ADR revision needed.**
User skipped the grill question for this pivot (deemed unnecessary) ⇒ defaulting to the recommended
path: implement the lazy warm+cold collapse, revert the 7 counts, update ADR-0023, verify on composed
ISA incl. `-v-`. Phase-2 implementer dispatched on `sa-lazy-coldstart-pymtl3` (inherits `PYO3_LAZY_DIAG`).

---

## Grill gate result (2026-09-14)

User did not respond to the 3 grill questions (skipped as unnecessary; original instruction already
authorized "if tests outdated by recent ADR/plan → update tests"). Proceeding with the recommended
defaults: (1) rewrite the 18 stale tests (Problems A+B) test-only; (2) alloc-buffer-full is REAL —
land the model hist cap fix in the parallel `sa-bclri-alloc-pymtl3` session, do NOT mask by editing
test assertions here; (3) re-pace the `combined_training*` harness (insert `sim_tick()`) in Problem B
so the rewritten assertion is reachable independent of the model cap.

---

## Grill questions (one decision at a time)

1. **Scope confirm** — authorize the 18 stale re-writes (Problems A+B) as test-only updates? (This is
   the "tests outdated by recent ADR → update tests" path you requested.)
2. **Finding C** — the alloc-buffer-full is a REAL model/config capacity issue, NOT a stale test; we
   should NOT edit those tests to mask it. Accept raising the hist `cfg_max_allocs_per_cycle` cap
   (model/config, coordinate with the parallel `sa-bclri-alloc-pymtl3` session), rather than re-pacing
   every harness? (For the 2 combined_training tests, allow test-only harness pacing in Problem B so
   they pass before/without the model cap.)
3. **Combined_training×2** — OK to re-pace the harness (insert `sim_tick()`) in Problem B so the
   rewritten assertion is reachable independent of the model cap?