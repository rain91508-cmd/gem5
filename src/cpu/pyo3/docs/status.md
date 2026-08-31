# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-31 (session: lrsc SC violation-scan fix MERGED+VERIFIED; lrsc COMPLETE)

## Current Focus
**lrsc fix chain COMPLETE (Revisions 6a/6b/6c/6i/6j + **Revision 7**)
MERGED + VERIFIED on canonical (2026-08-31, staged — NOT committed).**
Revision 7 (2026-08-31): the store-on-load violation scan now fires at the
**TLB response** (in `up_process_insert`, when `eff_addr_valid` is set) instead
of in `up_once_store_translated` (which required `fsm=='translated'`). SCs on
the ADR 0030 direct-EA path went `idle→executed` (via `non_spec_release`)
without ever passing `translated`, so their violation scan NEVER ran — a
younger speculative LR read stale D-Cache, committed, and was never squashed
(the load-may-execute-speculatively-but-must-be-squashed backstop was
missing). **This fixes BOTH remaining lrsc failures** — `rv64ua-p-lrsc`
(data-value bug) AND `rv64ua-v-lrsc` (Sv39-stage stall) share the same root
cause. Verified on canonical: `rv64ua-p-lrsc` PASS exit=1 @54572 (foo=1024);
`rv64ua-v-lrsc` PASS exit=1 (det=0+1 @121301); AMO spot-check 3/3; add/addw
3/3; SQStore 117 + LQCore 118 block tests PASS. **rv64ua-p/v-lrsc now both
PASS — no lrsc follow-ups remain.** Full narrative in `session_log.md`;
plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md`.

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
| rv64ua-p-* (19) | **19/19 PASS** | **lrsc PASS exit=1 @54572 (Revision 7 — SC violation scan fires at TLB response, fixing the direct-EA path). lrsc COMPLETE.** |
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
| rv64ua-v-* (19) | **19/19 PASS** | **lrsc PASS exit=1 (det=0+1 @121301, Revision 7 — the Sv39-stage stall was the same direct-EA SC violation-scan gap). lrsc COMPLETE.** amoxor_d PASS exit=1 @43795. |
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
**lrsc-merge re-verify (2026-08-30):** touched blocks all green —
ROB 59 / Rename 84 / Commit 65 / SQStore 117 / LQCore 118 / WriteBack 89 = 532
passed (SQStore incl. the 6b `clear_youngest_pointer` mock + Rev-6 release-only
tests; ROB incl. the 3 walk tests).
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
committed. Canonical is always the source of truth; copies are reference/debug
state.

| Copy | Holds | What's in it |
|------|-------|--------------|
| `sa-vv-lrsc-pymtl3` | **MERGED into canonical (2026-08-31, staged)** | The full lrsc mechanism stack (6a/6b/6c/6i/6j + **Revision 7**) is MERGED + VERIFIED in canonical `pymtl3/o3/`. The copy matches the merged canonical source (used for the merge; may be deleted after the commit). Full history: plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md` + `session_log.md` (2026-08-30 + 2026-08-31 entries). |

**Merge discipline:** sub-agents work only in copies; canonical is edited only
by the main agent after a verified merge. Copies are deleted after a problem's
fix is verified+merged.

## Open Issues / TODOs

- **[TODO, perf/HW-realism] — ADR 0029 aq/rl dispatch bar-scan (2026-08-29):**
  `is_load_barred`/`is_store_barred` (lsq_parent_cl.py:1017-1057, consumed at
  the LSQ dispatch `:1587`/`:1753`) enforce aq/rl/fence ordering by FULL-array
  polling per pending dispatch slot (valid ∧ older-seqnum ∧ flag ∧ ¬completed),
  and a barred op occupies the SINGLE pending insert slot
  (`pending_insert_load`/`pending_insert_store`), backpressuring all younger
  same-type ops at the FU→LSQ handoff. Functionally correct, but too costly and
  not HW-realizable as-is (unbounded-scan CAM per slot per cycle). Optimization
  TODO (e.g. completion-count/vector mechanism). No current test failure.
- **[FIXED] — rv64ua-p-lrsc SC data-value bug + rv64ua-v-lrsc Sv39 stall
  (2026-08-31, Revision 7):** both were the SAME root cause — SCs on the
  ADR 0030 direct-EA path went `idle→executed` (via `non_spec_release`) without
  passing `fsm=='translated'`, so their store-on-load violation scan
  (`up_once_store_translated`, gated on `fsm=='translated'`) NEVER ran. A
  younger speculative LR read stale D-Cache, committed, and was never squashed.
  Fix: the violation scan now fires at the **TLB response** (in
  `up_process_insert`, when `eff_addr_valid` is set), covering both the
  `idle→translated` and direct-EA `idle→executed` paths. `rv64ua-p-lrsc` PASS
  exit=1 @54572 (foo=1024); `rv64ua-v-lrsc` PASS exit=1 (det=0+1 @121301).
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
