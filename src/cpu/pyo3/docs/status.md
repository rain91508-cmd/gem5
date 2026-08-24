# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-24 (session: P4 dirty + ma_fetch — RESOLVED + COMMITTED)

## Current Focus

Ready for next task. P4 work (rv64si-p-dirty + rv64mi-p-ma_fetch) is complete,
fully regression-tested, and committed — see `session_log.md` and
`2026-08-23-plan-set-dirty-and-mafetch.md`.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state` fixture) —
one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic repro
standard; `det=0` is `id()`-based/path-dependent (Trap #19).

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* | 51/51 PASS | auipc + rvc regressions fixed (`5e47c902e6`); fence_i/ld_st re-verified. |
| rv64um-p-* (13) | 13/13 PASS | |
| rv64uc-p-* (1) | 1/1 PASS | rvc PASS@1141. |
| rv64ua-p-* (19) | 19/19 PASS @60K | lrsc sole 20K-cap known-slow (PASSes @60K). |
| rv64uf-p-* (11) | 11/11 PASS | FP feature COMPLETE. |
| rv64ud-p-* (12) | 12/12 PASS | FP feature COMPLETE. |
| rv64uz-p-* (62) | 62/62 PASS | Z-suite COMPLETE (`9b9ca838c3`). |
| rv64mi-p-* (17) | **16/17** | illegal PASS (ADR 0040); **ma_fetch now PASS (completion-guarantee, Route A)**; breakpoint pre-existing unrelated FAIL. |
| rv64si-p-* (7) | **7/7** | **dirty PASS (fence.vma-squash)** + icache-alias PASS; csr/sbreak/scall/wfi/ma_fetch PASS. |
| rv64ssvnapot-p-* (1) | 1/1 PASS | Sv39 MMU interface + TB walker (`9610128bb0`). |
| rv64mzicbo-p-* (1) | 1/1 PASS | CBO ops via core→cache interface (`c3acdbf405`). |
| hypervisor-p-* + svadu (5) | 3/5 | Two-stage MMU + H CSRs (`dc816456cf`). The 2 `*_hs` variants (`load_error_hs`, `store_error_hs`) FAIL exit=5 on BASELINE HEAD too (pre-existing, unrelated to the P4 dirty/ma_fetch fixes). |

### Block-level unit tests (canonical, PYMTL3_SEED=0)

All PASS across 29 dirs (2026-08-11 baseline). Known pre-existing failures:
FUPool `test_end_to_end_fadds_through_fupool`, IEW
`test_csr_read_returns_misa_default` (misa 0x112d vs 0x1129 expectation).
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

## Open Issues / TODOs

- **[OPEN] — hypervisor `*_hs` tests FAIL exit=5 (pre-existing, newly
  documented 2026-08-24):** `hypervisor-p-2-stage_translation_implicit_load_
  error_hs` + `hypervisor-svadu-p-2-stage_translation_implicit_store_error_hs`
  fail exit=5 at det=1 (1369/1493 cyc), identically on baseline HEAD. Pending
  grill → not part of any current arc; separate analyze session.
- **[OPEN] — fence_i ADR-0016 hist over-hold leak (2-A):** per-row free
  predicate = design change (spec-gap). Separate grill before implement.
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
- **[LOW] — IEW test_fence_complete_clears_lq_sq_fence_entries pre-existing
  failure:** fails identically with and without recent fixes.
- **[LOW] — rv64mi-p-breakpoint (pre-existing unrelated FAIL):** fails
  identically on baseline; outside the dirty/ma_fetch arc.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
