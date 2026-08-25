# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-25 (session: all block-level test failures FIXED — 2284 passed / 0 failed, ISA 204/204 PASS)

## Current Focus
ALL block-level test failures FIXED (2026-08-25). The 4 previously-failing
tests are resolved: 3 were stale tests updated to match current ADR/plan
behavior (FUPool `test_end_to_end_fadds_through_fupool` — stamp
`mstatus_fs=DIRTY` per ReadOperandBaseCL; IEW `test_csr_read_returns_misa_default`
— assert `MISA_DEFAULT` (0x...112D) per Fetch_Block_Spec §2.5 GRILL
DECISION 3; O3Control `test_fault_sets_trap_pending` — assert the 1-cycle
TrapPending transient per Commit_Block_Spec §3.6); 1 was a **real model
bug** (O3Control `test_squash_walk_bridge_activated` — cold-start squash
CAM-miss double-alloc) fixed with a **boot checkpoint** (slot 0 seeded at
reset in `rename_map_cl.py` + `rename_cl.py` mirror, plan-set
`2026-08-25-plan-set-block-test-stale-fixes.md`). Full validation:
block sweep **2284 passed / 0 failed**, ISA **204/204 PASS**, no new
pending-var violations. Remaining arcs: MCE producer wiring, fence_i hist
over-hold, mid-block-branch bpred.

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

**Full sweep 2026-08-25 (canonical, `run_regression_status.sh`, PYMTL3_SEED=0
PYTHONHASHSEED=0): 204/204 PASS — 0 FAIL / 0 TIMEOUT / 0 ERROR.**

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

## Open Issues / TODOs

- **[OPEN] — MCE producer wiring (plan-set 2026-08-25, G-D follow-on):** the
  Commit-side MCE mechanism is complete (step 7 → head-time dict → mcause
  0x13), but the IQ-side `getUnit` at issue (to detect noCapableFU and stamp
  `ri_inst_fault=0xFF`) hit a PyMTL3 constraint — a FUPool method/ref cannot
  be attached to the IQ clusters without tripping `CLLineTracePass`
  elaboration (`MetadataKey` error). Needs a real CallerIfcCL port on the IQ
  parent wired `//=` to FUPool's getUnit. Not exercised by any ISA test.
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

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
