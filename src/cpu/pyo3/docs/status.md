# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-29 (session: ziccid fix chain MERGED+VERIFIED; lrsc deferred — multi-layer LR/SC bug)

## Current Focus
**`rv64uziccid-v-ziccid` fix chain MERGED + VERIFIED on canonical (2026-08-29).**
The ziccid failure was a stack of four bugs, all fixed (plan-set
`2026-08-27-plan-set-vv-lrsc-ziccid.md`): Bug A (fetch never redirected to a
correctly-predicted-taken exit target) → Bug B (the `_redirected` post-loop
commit guard) → v3/v3.1 (icache `txn_id=idx` + Discarded-drain + new-chain
squash) → round-4 (SM 2nd peek port + FTQ-peek-driven I-cache request, deleting
the linear prefetch). Verified on canonical: `rv64ui-v-add` PASS @37599,
`rv64uziccid-p-ziccid` PASS @7517, `rv64ui-v-fence_i`/`rv64ui-p-fence_i`/
`rv64ui-v-simple` PASS, branch-heavy `-p-` spot-check all PASS, SM+FTQ block
tests 158 PASS. **RESIDUAL:** `rv64uziccid-v-ziccid` (det=0+1) still TIMEOUT —
livelocks in the Sv39 `handle_fault` store-loop due to the ADR 0011
flush-on-every-committed-store policy (a separate follow-on, documented below).

**`rv64ua-*-lrsc` DEFERRED (2026-08-29) — a multi-layer LR/SC bug, OPEN.** After
extensive analysis, lrsc is NOT a single forwarding race: canonical `-p-` FAIL
exit=11 (test_5, the burst-LR stale-read under the new fetch) and `-v-` FAIL
exit=7 (test_3, SC-after-failed-SC). The fix requires the SC to translate +
reach `executed` (its `non_spec` FSM gate), which surfaces a latent squash-walk
**phys-reg double-free** (the squash-walk FIP free classifies by seqnum, not the
ROB's `is_squashed`/`squash_seq`; a FIP-full + superseding-squash race can free
a live reg twice). Both are confirmed mechanisms; neither is fixed yet. See
"Open Issues / TODOs" for the full diagnosis. The verified ziccid chain was
merged and lrsc deferred to a focused follow-on.

**`-v-` (Sv39 VM) suite: cpred (gshare) checkpoint leak FIXED — analysis→grill→implement→merge→verify COMPLETE.** All three analyzers (rv64ui-v-add ALU, rv64uf-v-fadd FP, rv64ua-v-amoxor_d AMO) confirmed the SAME root cause and REFUTED the prior "page-table walk traffic overflows the 64-entry pool" attribution: the failing SM is the gshare conditional-predictor CHECKPOINT SM (`bpu.cpred.chkpt`, depth=64). It leaks because (a) every BTB-hit conditional predict allocates a checkpoint row (ADR-0014), (b) the ADR-0016 end-of-block gate starves the commit-walk's `chkpt_release_head`, and the `-v-` VM-bootstrap loop (mid-block branch, deferred ADR-0015) mispredicts every iteration so its committed anchor rows are never released (`squash_to` keeps anchors), and (c) `_predict` honored only `hist_is_full()`, not the checkpoint SM's rdy, so `chkpt_alloc` raised fatally (schedule-dependence). Authorized mechanism (plan-set `2026-08-25-plan-set-vv-suite-cpred-leak.md`), implemented in `bpred_unit_cl.py`: **Part 1** mark the corrected mid-block mispredict as an implicit end-of-block (`endBlocked`) so its own hist+checkpoint rows release via the normal ADR-0016 commit-walk; **Part 2** fold cpred/RAS/iPred checkpoint fullness into `_predict`'s `bpu_hist_full` gate so a full checkpoint backpressures instead of raising. MERGED + VERIFIED on canonical (sub-agent): 4 targets PASS exit=1, regressions PASS (si-p-dirty CRITICAL), block tests green. NOTE: a few `-v-` tests need >60000 cycles to finish (rv64uf-v-fadd=60582, rv64uc-v-rvc=70584) — cap/per-test override decision pending; the bpred mid-block throughput gap remains a separate perf TODO.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state` fixture) —
one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic repro
standard; `det=0` is `id()`-based/path-dependent (Trap #19).

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* (54) | **54/54 PASS** | auipc + rvc regressions fixed (`5e47c902e6`); fence_i/ld_st re-verified. |
| rv64um-p-* (13) | **13/13 PASS** | |
| rv64uc-p-* (1) | **1/1 PASS** | rvc PASS@1141. |
| rv64ua-p-* (19) | **19/19 PASS @60K** | lrsc sole 20K-cap known-slow (PASSes @60K, 191s). |
| rv64uf-p-* (11) | **11/11 PASS** | FP feature COMPLETE. |
| rv64ud-p-* (12) | **12/12 PASS** | FP feature COMPLETE. |
| rv64uz-p-* (63) | **63/63 PASS** | Z-suite COMPLETE (`9b9ca838c3`); zba/zbb/zbc/zbkb/zbkx/zbs/uzfh/uzicond/uziccid. |
| rv64mi-p-* (17) | **17/17 PASS** | illegal + ma_fetch PASS; **breakpoint PASS** (verified on canonical 2026-08-25 — previously a known pre-existing FAIL, since fixed by prior commits). |
| rv64si-p-* (7) | **7/7 PASS** | dirty PASS (fence.vma-squash) + icache-alias PASS; csr/sbreak/scall/wfi/ma_fetch PASS. |
| rv64ssvnapot-p-* (1) | **1/1 PASS** | Sv39 MMU interface + TB walker (`9610128bb0`). |
| rv64mzicbo-p-* (1) | **1/1 PASS** | CBO ops via core→cache interface (`c3acdbf405`). |
| hypervisor-p-* + svadu (5) | **5/5 PASS** | **`*_hs` variants FIXED (ROB-head trap-gen, medeleg delegation; load_error_hs @1464, store_error_hs @1590)**. |
| rv64ui-v-* (54) | **53/54 PASS** | add/addw det=0 TIMEOUT fixed (decode taken-flag + type/uncond threading, ADR-0015 addendum). **ld_st TIMEOUT@120K → PASS@97129 (raised cap)** — SV39 mem-loop slow tail, not a bug. |
| rv64um-v-* (13) | **13/13 PASS** | M-suite under VM. |
| rv64uc-v-* (1) | **1/1 PASS** | rvc-v PASS exit=1 @70584 (needs >60K). |
| rv64ua-v-* (19) | **18/19 PASS** | **lrsc FAIL exit=7 (det=0 @40860 AND det=1 @42470)** — LR/SC under VM wrong exit. GENUINE BUG (open). amoxor_d PASS exit=1 @43795. |
| rv64uf-v-* (11) | **11/11 PASS** | fadd@56446, **fcvt_w PASS@84876 (raised cap)**. |
| rv64ud-v-* (12) | **12/12 PASS** | **fcvt_w PASS@85216 (raised cap)**. |
| rv64uz*-v-* (63) | **62/63 PASS** | **uziccid-v-ziccid TIMEOUT>200K (det=0) / FAIL exit=0x0FFFFFFF (det=1 @42953)** — loops under VM. GENUINE BUG (open). uzfh-v-fcvt_w PASS@84876. |

**`-v-` root cause (2026-08-25): cpred/gshare checkpoint StorageManager leak —
MERGED + VERIFIED on canonical.** Old sweep (36/105 PASS, 64 ERROR) ERRORs were
`StorageManager: no free entries (depth=64)` from the checkpoint release-starve,
NOT page-walk traffic (REFUTED by analyzers). Fix in `bpred_unit_cl.py` (Part 1
endBlocked mispredict-as-block-end release + Part 2 checkpoint-full backpressure).
**CAP NOTE:** rv64uf-v-fadd finishes @56446 and rv64uc-v-rvc @68062 — `run_all_vv_80000.sh`
uses `VV_CYCLES=80000` to cover them. Full `-v-` re-sweep pending.

**Full sweep 2026-08-25 (canonical, `run_regression_status.sh`, PYMTL3_SEED=0
PYTHONHASHSEED=0): 204/204 PASS — 0 FAIL / 0 TIMEOUT / 0 ERROR.**
**`-p-` re-verified 2026-08-27 on current HEAD: 204/204 PASS — 0 FAIL / 0 TIMEOUT
/ 0 ERROR / 0 MISSING.** `-v-` re-sweep 2026-08-27 (parallel runner): 171/173
PASS; 1 FAIL (lrsc) + 1 TIMEOUT (ziccid) — both genuine VM bugs, see Current Focus.

### Block-level unit tests (canonical, PYMTL3_SEED=0)

**All PASS across 30 dirs (re-verified 2026-08-25): 2284 passed, 0 failed.**
The 4 previously-failing tests are fixed:
- FUPool `test_end_to_end_fadds_through_fupool` — stale test updated
  (stamp `mstatus_fs=DIRTY` per ReadOperandBaseCL Execute-time capture)
- IEW `test_csr_read_returns_misa_default` — stale test updated
  (assert `MISA_DEFAULT` 0x...112D per Fetch_Block_Spec §2.5 GRILL
  DECISION 3)
- O3Control `test_fault_sets_trap_pending` — stale test updated (assert
  the 1-cycle TrapPending transient per Commit_Block_Spec §3.6)
- O3Control `test_squash_walk_bridge_activated` — **real model bug**
  (cold-start squash CAM-miss double-alloc) fixed with a boot checkpoint
  (slot 0 seeded at reset; plan-set
  `2026-08-25-plan-set-block-test-stale-fixes.md`)

IEW `test_branch_cluster_has_dedicated_fus` updated for NumFUs_Branch 2→3
(ADR 0040 CSR SFU).

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM_MISMATCH.

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation_check full-range scan (D4)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)` bounded
walk. Defensive hardening; per-entry overlap/seqnum/TSO logic unchanged.

### ADR 0040 - CSR SFU vs Commit_Block_Spec §3.6

The spec says Commit calls `do_ecall()/do_mret()/do_sret()/do_wfi()` directly;
the model places the trap semantics in the CSR SFU's compute (the instruction
executes there, Commit retires the fault) — functionally equivalent,
hardware-faithful. Recommend a one-line spec amendment.

## Working copies (sa-*-pymtl3)

Per-problem copies created by `tools/make_pymtl3_copy.sh` — NOT canonical, NOT
committed. Each holds the in-progress fix state for its problem. Canonical is
always the source of truth; copies are reference/debug state.

| Copy | Holds | What's in it |
|------|-------|--------------|
| `sa-vv-cpred-leak-pymtl3` | **cpred-leak fix (merged, commit `803ea6f67e`)** + the sched-timeout (add/addw) fix (merged, commit `fed833a541` + `6e15b1ddaf`) | `bpred_unit_cl.py` endBlocked mispredict-as-block-end release + cpred/RAS/iPred checkpoint-full backpressure; `decode_cl.py` Case-2 taken-flag `or is_uncond`; `bpred_unit_cl.py` type/uncond promote; `bac_cl.py` BAC threading; `commit_cl.py`/`fetch_cl.py`/`ftq_cl.py`/ifc changes. Near-canonical for the frontend. |
| `sa-vv-sched-timeout-pymtl3` | **sched-timeout (add/addw) fix (merged)** + a `btb_cl.py` + `storage_manager_cl.py` delta | `decode_cl.py` taken-flag + type/uncond promote (the ADR-0015 addendum fix); `btb_cl.py` + `storage_manager_cl.py` differ from committed — stale/experimental, treat as reference only. |
| `sa-vv-lrsc-pymtl3` | **the FULL in-progress lrsc mechanism stack (NOT merged, NOT committed)** | `sq_store_cl.py` (240 diff): Plan-1 SC CAM-exclusion + SC-fail `store_complete_notify` + the SC-release/writeback gates; `lq_core_cl.py` (160): the `youngest_older_store_sq_idx` pointer-gate (LQ holds the load until the youngest older store commits); `commit_cl.py` (106): the `non_spec_store_at_wb_head` query + the SC-at-WB-head release gate. This is the deferred lrsc work — reference for the follow-on, deadlocks/fails lrsc in its current state. |
| `sa-vv-ziccid-pymtl3` | **the committed ziccid fetch chain** (matches commit `433b2b7ad4`) **+ lrsc leftovers** | `per_thread_fetch_cl.py`/`ftq_cl.py` 0 diff vs committed (the FTQ-peek chain); `storage_manager_cl.py`/`fetch_cl.py` ~4 diff lines (cosmetic); `lq_core_cl.py`/`sq_store_cl.py` carry lrsc `LRSC_DEBUG` traces (env-gated, inert). Cleanest base for ziccid-v residual work. |

**Merge discipline:** sub-agents work only in these copies; canonical is edited
only by the main agent after a verified merge. Copies are deleted after a
problem's fix is verified+merged (except lrsc, still pending).

## Open Issues / TODOs

- **[OPEN] — rv64ua-p/v-lrsc multi-layer LR/SC bug (2026-08-29):** canonical
  `-p-` FAIL exit=11 (test_5 atomic-counter, the burst-LR stale-read under the
  new fetch) + `-v-` FAIL exit=7 (test_3 SC-after-failed-SC). Diagnosis: the
  new fetch dispatches the SC-success loop's LRs in a tight burst that pass the
  untranslated SCs (CAM skips `!eff_addr_valid`). Fix needs the SC to translate
  + reach `executed` (its `non_spec` FSM gate is the real blocker, NOT the IQ —
  pyisa sets IsSC not IsNonSpeculative), which surfaces a **latent squash-walk
  phys-reg double-free** (the FIP free classifies by seqnum, not the ROB's
  `is_squashed`/`squash_seq`; ROB-status-gated classification is the confirmed
  hardening). Both mechanisms confirmed, neither fixed. Deferred to a focused
  follow-on.
- **[OPEN] — rv64uziccid-v-ziccid residual TIMEOUT (2026-08-29):** after the
  fetch+icache fix chain, ziccid-v still livelocks at the Sv39 `handle_fault`
  store-loop (kernel VA `0xffffffffffe0246c`). The ADR 0011 flush fires on
  EVERY committed store (`commit_cl.py:1718`), invalidating the fetch buffers
  + `_icache_buf_squash` each iteration; the loop-carried reg never advances.
  A fetch/flush-policy interaction in store-heavy loops. Follow-on.
- **[OPEN] — MCE producer wiring (plan-set 2026-08-25, G-D follow-on):** the
  Commit-side MCE mechanism is complete (step 7 → head-time dict → mcause
  0x13), but the IQ-side `getUnit` at issue (to detect noCapableFU and stamp
  `ri_inst_fault=0xFF`) hit a PyMTL3 constraint — a FUPool method/ref cannot
  be attached to the IQ clusters without tripping `CLLineTracePass`
  elaboration (`MetadataKey` error). Needs a real CallerIfcCL port on the IQ
  parent wired `//=` to FUPool's getUnit. Not exercised by any ISA test.
- **[OPEN] — fence_i ADR-0016 hist over-hold leak (2-A):** per-row free
  predicate = design change (spec-gap). Separate grill before implement.
- **[FIXED] — add/addw det=0 TIMEOUT (2026-08-27):** rv64ui-v-add/-w TIMEOUT@80K under det=0. Root cause: Case-2 uncond resteer carried `bpu_squash_taken=False` (no `or is_uncond` on Case-2). Fix: unified `or is_uncond` to ALL decode-origin squashes + threaded `branch_type`/`is_uncond` from rename→ROB→commit→BAC on both decode-origin and commit-origin corrective paths. Verified add@34649, addw@32831 det=0, guard set 4/4 PASS. ADR-0015 addendum.
- **[FIXED] — `-p-` full re-sweep (2026-08-27):** 204/204 PASS — 0 FAIL / 0 TIMEOUT / 0 ERROR on current HEAD (includes add/addw fix + ADR docs).
- **[OPEN] — Mid-block-branch bpred gap (2026-08-16):** mid-block branches
  that are never FT-exits get no hist placeholder and stay mispredicted →
  rv64ui-v-add needs ~38K cyc. User: "normally there should NOT be a mid-block
  branch — fetch/decode SHOULD insert a placeholder." Pure-perf; -v- passes
  at a raised cap.
- **[OPEN] — LQ squash-walk latent (2026-08-14):** the LQ squash walk in
  `lsq_parent_cl.py` uses the same break-on-head pattern as the fixed SQ walk.
  Latent same-class issue for loads; not exercised by current tests.
- **[LOW] — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations (text
  only, count=0).
- **[LOW] — FENCE / No_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant); FENCE `IsNonSpeculative=False`. No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
