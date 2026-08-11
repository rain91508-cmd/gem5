# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-10 (session: **Round 2 COMPLETE — 23/23 rv64uf/ud-p-*
PASS.**) Commits: `9debb2ddf9` (5 mechs + D8/D3 + uimm), `c7b5e8759f` (D4),
`bdcb75dd93` (D9 fflags-rename), `332863f352` (R2-A+B IEEE flag helpers),
`6ad1a39e75` (R2-C fcvt/fclass). **ALL 23 rv64uf/ud-p-* PASS** (fcmp, ldst,
move, recoding, structural, fclass, fcvt, fcvt_w, fadd, fadd_w, fdiv, fmadd,
fmin ×2). rv64ui/um/uc regression green. Full FP feature complete:
R2-A+B added IEEE-754 flag completeness (fadd/fsub/fmul/fsqrt/fmadd via
exact-Fraction helpers) + bit-level fmin/fmax; R2-C fixed fcvt/fclass (RTZ
int conversions, NaN canonicalization, D8 read-side unbox, fcvt_d_s result
width). Remaining known: 4 pre-existing IEW block-test failures (D8 NaN-box
expectation ×2, sret fault_type ×2), rv64mi-p-csr, Zfa fminm/fmaxm/fcvtmod
(untested follow-ups), dynamic frm rounding mode (rtz-only).
2026-08-09 dispatch never ran — all 5 `sa-fp-*-pymtl3/` copies were
byte-identical to canonical, no plan-set doc exists. Re-dispatched 5
analyzers (fp-ifc, fp-div, fp-fcmp, fp-ldst, fp-move) on the SAME shared
copies. **fp-div returned**: crash is raw `fs1/fs2` Python float division
in generated `Fdiv_s.compute()` — but the zero divisor is SPURIOUS
(`flw` base `a0=0` because `mret`/`auipc a0`/`addi a0` never issue —
`DSP_IQ_FULL cluster=2` upstream operand-delivery stall, shared by
fcmp/ldst). Proposed: wire `f32_div`/`f64_div` IEEE-754 helpers into
`decoder.isa`/`isa_header.py`. Flags: spec silent on fflags accumulation;
task's "fdiv has div-by-zero case" assumption FALSE. Waiting on fp-ifc,
fp-fcmp, fp-ldst, fp-move.)**)

## Current Focus

**FP (rv64uf-p-* / rv64ud-p-*) — Phase: Phase 1 analysis (5 analyzers
dispatched on per-problem copies).** Goal: pass all 11 rv64uf-p-* + 12
rv64ud-p-* tests. Baseline (det=0, PYMTL3_SEED=0, PYTHONHASHSEED=0,
max-cycles 5000): 0/23 PASS. The FP pipeline scaffolding exists
(float_iq_cl.py, read_operand_float_cl.py, FUPool FPU_* operand builders +
categories, phys-reg-file float arrays, pyisa Fpu* dataclasses/executor) but
was never validated. 5 problems dispatched: **fp-ifc** (FpuRIOperands `imm`
TypeError — blocks 19 tests), **fp-div** (ZeroDivisionError), **fp-fcmp**
(FAIL exit=5 = test_num 2), **fp-ldst** (FAIL exit=5 = test_num 2), **fp-move**
(FAIL exit=7 = test_num 3; ud-move's TypeError belongs to fp-ifc). Gold traces
generated for all 5 targets. Plan-set pending analyzer reports +
grill-with-docs gate.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic
repro standard; `det=0` (default) is `id()`-based/path-dependent (Trap #19).
Both are clean for the suites below.

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* (50) | 50/50 PASS | fixed-seed det=0+det=1; **500/500** across all 50 × PERM_SEED 0-9. `fence_i` needs 6463 cyc — TIMEOUTs at run_all's 5000-cyc cap only (pre-existing; PASSes @20000). |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| rv64uc-p-* (1) | 1/1 PASS | Problem 9 (C-extension). **2026-08-08 regression FIXED**: `rvc` PASS@1605 (det=0) / PASS@1617 (det=1), matching the pre-regression baseline. Root cause: A-extension dispatch OR'd pyisa `IsLoad`/`IsStore` class attrs into the memory classification; the generated metadata marks every compressed-store class (`C_sw`/`C_sd`/`C_swsp`/`C_sdsp`) `IsLoad=True AND IsStore=True`, so each C-store allocated a bogus paired LQ entry, drained the 32-entry LQ, blocked dispatch, and deadlocked. Fix: dispatch classifies LQ/SQ allocation strictly from rename-carried flags; the pyisa object is consulted only for AMO/LR/SC-only details. See `docs/superpowers/plans/2026-08-08-plan-set-rvc-regression-fix.md`. |
| rv64ua-p-* (19) | 19/19 PASS | Problem 10 (A-extension, committed `5729807d49`). AMO 18/18; **`rv64ua-p-lrsc` FIXED (2026-08-08): PASS@53,820 cyc (det=0) / @53,827 (det=1)** — was a 4-layer deadlock chain, now functionally correct. Runner `run_all_rv64ua_p.sh` raises lrsc's cap to 60000 (genuine throughput: 1024 serialized non-spec SC iterations). See the open issue + plan `2026-08-08-plan-set-lrsc-deadlock-fix.md`. |
| rv64uf-p-* (11) | 0/11 PASS | **FP feature, baseline 2026-08-09 (det=0, seed=0):** fcmp/ldst FAIL exit=5, move FAIL exit=7, fdiv ERROR (ZeroDivisionError), rest ERROR (FpuRIOperands `imm` TypeError). Phase 1 analysis in progress. |
| rv64ud-p-* (12) | 0/12 PASS | **FP feature, baseline 2026-08-09:** same pattern as rv64uf (fdiv ERROR, fcmp/ldst FAIL exit=5, all others ERROR incl. move — move.ud ERROR vs move.uf FAIL). Phase 1 analysis in progress. |

### Block-level unit tests (canonical, PYMTL3_SEED=0)

**Total: 2214/2216 pass; 2 pre-existing failures (Fetch `test_f35_ineligible_states`,
BAC `test_resteer_guard_while_squashing` — identical on HEAD).** Constraint
checker (PendingVarCheckPass, R14b, R17): 0 violations.

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 95/96 | 1 pre-existing: `test_resteer_guard_while_squashing` |
| BPredUnit | 93/93 | |
| Commit | 65/65 | |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 47/47 | backpressure (R24) fixed |
| DTLBProbe | 29/29 | |
| Fetch | 185/186 | 1 pre-existing: `test_f35_ineligible_states` |
| FrontEnd | 72/72 | squash-forward fixed |
| FTQ | 130/130 | |
| FUPool | 51/51 | incl. ADR0033 squash + CSR legality |
| ICache | 53/53 | |
| IEW | 112/112 | incl. violation push test |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | +violation_signal (2 paths); Part A/B fix |
| LSQParent | 265/265 | ring-wrap + violation push fixed |
| O3Control | 45/45 | |
| PhysRegFile | 27/27 | |
| ReadOperand | 48/48 | |
| ReadOperandInt | 14/14 | |
| ReadOperandMem | 6/6 | |
| Rename | 84/84 | incl. RenameMap |
| ROB | 59/59 | +squash_seq Phase-3 walk fix |
| Scoreboard | 54/54 | |
| SQStore | 117/117 | ring-wrap + sq_head fixed (note: 117 pass now — +1 vs the 116/116 recorded table, from A-extension work) |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | ADR 0035 LFST redesign |
| TlbiController | 11/11 | |
| WriteBack | 89/89 | +wrong-path prescan fix |
| Testbench | 52/52 | excl. test_riscv_tests_isa.py (riscv-tests, crashes sandbox) |

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM_MISMATCH → `consumer_mask` clearing
invariant holds. NOTE: DEFECT A (`paired_idx` STA→STD wakeup) was REFUTED
as the sh deadlock cause by the 2026-08-05 analyzers — the real root cause
was mnstatus (Problem 1) + StoreSet stale-prediction (Problem 2) + LQ ring
mis-management (Problem 3); all three now COMMITTED (session_log.md).

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation_check full-range scan (D4, Problem 3 Part B)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)`
bounded walk (Spec §3.4 Stage C). Defensive hardening (matches the §3.7
snoop pattern): correct regardless of ring head/tail state. Per-entry
overlap/seqnum/TSO logic unchanged; only the iteration schedule changed.
Spec-clarification: the spec is implicitly clear (head = oldest load) but
explicitly silent on `commit_loads` skipping invalid head entries;
recommend adding one sentence to §1.3/§2 stating `commit_loads` skips
invalid (squashed) head entries to hold "head = oldest VALID load."

## Open Issues / TODOs

- **RESOLVED — rv64uc-p-rvc REGRESSION (2026-08-08):** fixed in
  `dispatch_cl.py` (memory classification from rename-carried flags only;
  pyisa consulted only for 0x2F AMO/LR/SC details). rvc PASS@1605/1617,
  all suites green. See Test Status rv64uc row + the regression-fix plan.

- **RESOLVED — rv64ua-p-lrsc (2026-08-08): merged + 19/19 PASS.** The lrsc
  TIMEOUT was a **4-layer pre-existing deadlock chain**, NOT slowness: (1)
  FAILed SC wedged the SQ head; (2) SC reservation check raced execution
  (phys_addr=0 spurious FAIL); (3) LDA-lifecycle mem-IQ slots leaked on
  squash (wrong-path SCs + executed-then-squashed loads/AMOs — incl. a
  ghost-identity bug that regressed rv64ui-p-sd); (4) squashed SC/STD
  wakeups. Merged fix set (4 files): sq_store_cl Fix A (FAILed SC →
  store_complete batch-pop), Fix B (SC check gated on eff_addr_valid &&
  data_valid), Fix 4 (SQ insert resets identity); lq_core_cl Fix 4 (LQ
  insert resets identity); lsq_parent_cl Fix 1 (SC bypass fires
  fu_real_complete), Fix 2 (squash-walk fires for executed-not-completed
  LDA), Fix 3 (execute-path complement); mem_iq_cl buffer 8→12. **lrsc now
  PASS@53,820 (det0) / @53,827 (det1)** — the 20K-cap TIMEOUT is genuine
  throughput (1024 serialized non-spec SC iterations). New runner
  `run_all_rv64ua_p.sh` raises lrsc's cap to 60000. Full regression green:
  rv64ua 19/19, rv64ui 50/50, rv64um 13/13, rv64uc 1/1, block tests.
  Plan: `docs/superpowers/plans/2026-08-08-plan-set-lrsc-deadlock-fix.md`.

- **LOW — Problem 1 CSR-trap follow-up:** `csrwi mnstatus` converges with
  Spike via silent no-op (fall-through PC = mtvec), NOT via an
  illegal-instruction trap. The FUPool `validate_csr_access_for_prv`
  legality check does not raise a runtime fault for unknown CSRs. Benign
  for the store family (converges) but the trap-redirect path is
  unverified for genuinely-illegal CSRs.

- **LOW — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations
  (text only, count=0). Fix in pymtl3 submodule.

- **LOW — FENCE / No_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant). FENCE `IsNonSpeculative=False` (ISA flag missing).
  No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
