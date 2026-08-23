# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-22 (session: P3 rv64mi-p-illegal — BPU checkpoint leak + CSR SFU, committed)

## Current Focus

**rv64mi-p-illegal RESOLVED + COMMITTED `d4da141e78` (2026-08-22) — BPU checkpoint
leak + CSR SFU trap path (ADR 0040).** PASS (exit=1, 2710cy) — was ERROR-deadlock
(gshare_chkpt full after ~4 traps) then exit=5 (SRET/SPP bug).

- **P3 checkpoint leak:** bulk squash-to freed hist rows but never released the
  gshare checkpoint rows they referenced. Fixed with the user-grilled O(1)
  per-predictor squash_to + record-all-idxs (`_bulk_squash_to` truncates each
  checkpoint list from the anchor's recorded idxs; INVALID → whole-SM clear).
- **CSR SFU (ADR 0040):** the SRET privilege restore used MPP instead of SPP
  (RISC-V priv §3.1.6.4) in the TB cpu_trap handler. Trap/return ISA-state
  updates moved into the core: SYSTEM_PRIV/CSR_*/fence.i route to a dedicated
  Branch-cluster CsrSFU; CSRFileCL gains a per-CSR `trap_write` port (atomic
  multi-CSR commit); the FUPool computes per-CSR dicts applied at the ROB head
  only (SFU commit update SPP/MPP + fault-taken update via a shared
  oldest-non-squashed per-thread fault slot); TB reduced to external effects.

**Verified on canonical:** illegal PASS; auipc/rvc/add/jal/csr PASS;
icache-alias PASS (1854cy); touched block tests PASS (FUPool fadds + IEW misa
pre-existing; IEW dedicated-fus updated for NumFUs_Branch 2→3).

**Known residuals (separate tasks):**
- **rv64si-p-dirty exit=9** — store-page-fault-retry store-forward race
  (sfence.vma/PTE-visibility class, memory-subsystem; NOT the CSR SFU).
- **rv64mi-p-ma_fetch TIMEOUT** (pre-existing P3b).
- Pending grills: fence_i ADR-0016 hist leak (2-A); mid-block-branch bpred gap.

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
| rv64mi-p-* (17) | **16/17** | **illegal PASS (2710cy)** — BPU leak + CSR SFU fixed (`d4da141e78`); ma_fetch TIMEOUT (pre-existing P3b); breakpoint re-check. |
| rv64si-p-* (7) | **6/7** | **icache-alias PASS (1854cy)**; **dirty FAIL exit=9** (store-forward race — separate task); csr/sbreak/scall/wfi/ma_fetch PASS. |
| rv64ssvnapot-p-* (1) | 1/1 PASS | Sv39 MMU interface + TB walker (`9610128bb0`). |
| rv64mzicbo-p-* (1) | 1/1 PASS | CBO ops via core→cache interface (`c3acdbf405`). |
| hypervisor-p-* + svadu (5) | 5/5 PASS | Two-stage MMU + H CSRs (`dc816456cf`). |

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

- **[OPEN] — rv64si-p-dirty exit=9 (2026-08-22):** store-page-fault-retry
  store-forward race (sfence.vma/PTE-visibility class), exposed by the CSR SFU
  trap-timing change. Memory-subsystem (LQ/SQ/walker), NOT the CSR SFU. Needs
  a dedicated analyze→grill→implement session.
- **[OPEN] — rv64mi-p-ma_fetch TIMEOUT (pre-existing P3b):** re-check after
  the dirty store-forward race is understood — may share the root cause.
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

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
