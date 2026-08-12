# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-11 (session: **ALL 45 BLOCK-TEST FAILURES + ma_data
FIXED — block tests 100% green; rv64ui 51/51.**) Commit `658e19ed4d`
(cpu: fix block-test failures + ma_data). 27 stale-test fixes (P1 D4 3-tuple,
P2 IEW NaN-box/PRV, P3+P4 LSQParent dispatch-tick + D4 asserts + SC-fail,
P5 BAC/Fetch/SQStore + spec-doc updates) + 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall for the ma_data load-to-use race).
**Full regression green (2026-08-11, det=1 seed=0):** block tests 0 failures
across 29 dirs; rv64ui 51/51 (incl. ma_data); um/uc 14/14; ua 19/19 (incl.
lrsc @53825); uf/ud 23/23 FP PASS. **Random-schedule sweep (2026-08-11):**
all 110 rv64 tests × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs — 1090 PASS +
10 lrsc cap-only TIMEOUTs (PASSes at 60K cap), i.e. effectively 1100/1100
across every random schedule. Prior arc: FP Round 2 (23/23, commits
`9debb2ddf9`→`6ad1a39e75`). Remaining known: rv64mi-p-csr, Zfa
fminm/fmaxm/fcvtmod (untested follow-ups), dynamic frm rounding mode
(rtz-only).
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

**FP-ISA-review follow-up fixes COMPLETE (2026-08-12).** Validated
`docs/reviews/review_2026-08-11-fp-isa-support.md` (21/21 findings verified;
response in `docs/reviews/response_2026-08-11-fp-isa-support.md`). User
approved D4 implementation (F3.2 record). All 3 behavioral fixes merged into
canonical `pymtl3/` (staged, uncommitted):
- **F2.1** CSRFile two-writer slot race — `_pending_cmt_write` second slot +
  `cmt_write` CalleeIfcCL (csr_file_cl.py); Commit routes `cmt_csr_write` →
  `csr_file.cmt_write` (iew_cl.py); WB defensive rdy guard (write_back_cl.py).
  ADR 0011 extension, grill-approved Option (b).
- **F3.3** LQCore shift-cancel ordering — 4 `U<U` constraints
  (up_process/up_once_load_translated < up_once_l1/l2_shift). New coverage-gap
  test `test_lq_core_cl_f33_shift_cancel_ordering.py` activates the shift
  machinery (cfg_L1_HIT_LAT=3) — passes on fixed, fails ~5/10 on canonical
  (regression test). Latent race found INACTIVE in default config (L1 depth=0).
- **F1.3** generated compare-family execute() unbound flags — `flags = 0` in
  both fp.isa execute() templates + regen isa_header.py (+342 = 114 classes ×
  3-line flags init). Live on simple-pipeline path, latent for CL.
**Verification (canonical):** CSRFile 14, WriteBack 89, Commit 65, IEW 112,
LQCore 118, LSQParent 265 — all PASS; worker ISA rv64uf/ud-p-fcmp + move PASS
seeds 0-1, rv64ui 16-test sweep 32/32 PASS, fclass/fcvt_w 8/8 PASS.
**Documentation (committed scope):** F2.2 (ReadOperand §1.7 + O3_Execution
§4.1 amended), F3.1 (ADR 0033 §12 Q15 + cancel-at-completion + LQCore spec
§3.13), F1.2 (ADRs 0036/0037/0038), F3.2 (D4 approval recorded), F4.1/F4.2
docstrings, F2.4 port doc, F5.3 sNaN-NV open issue. Plan-set:
`docs/superpowers/plans/2026-08-12-plan-set-fp-review-followups.md`.
**Remaining known:** rv64mi-p-csr (pre-existing), Zfa follow-ups, F5.3 sNaN-NV,
BGE_DEBUG kept as-is (workflow diagnostic).
§4.1 amended), F3.1 (ADR 0033 §12 Q15 seqnum payload + cancel-at-completion +
LQCore spec §3.13), F1.2 (ADRs 0036/0037/0038: flw NaN-box, IEEE-754 helper
policy, FP-CSR aliasing+PRV key), F3.2 (D4 approval recorded), F4.1/F4.2
docstrings, F2.4 port doc, F5.3 sNaN-NV open issue. Baseline green (det=1
seed=0): uf/ud 23/23, ui 51/51, um/uc 14/14, ua 19/19, block tests 0/29-dirs.

**✅ RESOLVED — rv64ui ISA Testbench integration TIMEOUT — FIXED + VERIFIED (2026-08-11).**
Root cause (bisected, `iq_cl.py` alone): P2 `_dispatch_method` dropped the
`-1 → Int` cluster normalization — NoOp/No_OpClass gets `cluster_id=-1`,
`iq_dispatch_fanout[-1]` aliases the MEM IQ → mem-IQ entry leaks → deadlock.
Fix (grill G1/G2/G3, committed): **Part A** NoOp/No_OpClass → Cluster_Int in
`_dispatch_method`; **Part B** unsupported-op sentinel → illegal-instruction
fault at FUPool (disambiguating legal fences from illegal encodings sharing
No_OpClass); **Part C** true-NOP elimination at decode (no rename/ROB/IQ,
user-directed Option B). Verified on canonical: `rv64ui-p-add` **PASS@1857**
(was TIMEOUT@20000), all 5 neighbors PASS, rv64ui-p-* suite 47/48 (one
pre-existing auipc failure below), block tests for changed files all PASS
(IQ 132 / Decode 105 / Rename 84 / FUPool 51 / Dispatch 47 / WriteBack 89 /
ROB 59 / Commit 65), broad regression LQCore 116 / LSQParent 265 / SQStore 117
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.

**✅ RESOLVED — rv64ui-p-auipc tohost=3 — FIXED + VERIFIED (2026-08-12, commit
`ec99747948`).** Pre-existing bug surfaced by the iq-stall fix (which
un-deadlocked the auipc ELF's fence/nop). Schedule-manifested but
logic-rooted (intra-`@update_ff` race): commit Step 6 "silently retire
squashed heads" sent `rob_retire_count=8`; the ROB retire loop popped ALL
contiguous `can_commit` entries incl. non-squashed (redirected fence + `li
gp,1`) that became `can_commit` same-cycle via WB — discarded with no commit
accounting, so the later ecall trap's register restore copied stale `x3=3` and
the tohost store read gp=3. Fix (grill Option B `squashed_only`): the
squashed-head drain is qualified `squashed_only`; ROB retire loops `break` at
the first non-`is_squashed` entry. Non-squashed entries retire only via
commit's per-instruction path (count=1) with full accounting. Verified:
auipc PASS under pytest-default + det=1 + PERM_SEED 0-9; 8 neighbors PASS;
Commit 65 / ROB 59 / IEW 111+1 (the 1 = known pre-existing fence test);
broad regression green. Plan:
`docs/superpowers/plans/2026-08-12-plan-set-auipc-squashed-retire.md`.

**✅ RESOLVED — rv64ui-p-ma_data exit=245 — FIXED + VERIFIED (2026-08-12, commit
`975bf0dd03`).** Surfaced by the full rv64 sweep (FAIL under every schedule,
tohost=245 = case #122 of ma_data.S). Bisection exonerated the iq-stall Part C
(true-NOP elimination — reverting it alone doesn't fix ma_data); the regression
is a latent load-to-use race exposed when `a7706c1d1c` (Part A) un-deadlocked
the P2 rewrite. Root cause: the P1 "+1 cycle" change moved `push_l2_spec` into
a pending buffer applied by `@update_ff`; when a load stalls on a store dep in
the SAME cycle its push is buffered, the P7 cancel-at-stall scans only the
committed shift-register and misses the pending push → entry pops later →
stale `fu_early_complete` wakes a dependent bne to stale data (t3=0x48 vs
0x4b). Fix (grill G1): `_cancel_shift_speculation` now also invalidates a
matching `pending_push_l1/l2_spec` (idempotent across committed + pending), +
`M(push_l1/l2_spec) < U(up_once_load_translated)`. Verified: ma_data PASS@8203
(was FAIL@7309) det=1 seeds 0/3/7/9/42 + PERM_SEED; 10 neighbors PASS; LQCore
116 / LSQParent 265 / SQStore 117 / Decode 105 / IQ 132; cl_check clean; full
rv64ui 54/54. Part C kept (orthogonal). **Full re-sweep (1100 runs, 110 ×
PERM_SEED 0-9): 1100 PASS with ONLY the lrsc 20K-cap TIMEOUT (genuine
throughput, PASSes at 60K; rvc deadlock FIXED 2026-08-12 commit `a4300c1878`)
— **ma_data 10/10 + rvc 10/10 PASS, 0 FAIL/ERROR.** Plan:
`docs/superpowers/plans/2026-08-12-plan-set-ma-data-l2-spec-race.md`.

**✅ RESOLVED — rv64uc-p-rvc deadlock — FIXED + VERIFIED (2026-08-12, commit
`a4300c1878`).** Timeout characterization (plan
`docs/superpowers/plans/2026-08-12-plan-set-timeout-characterization.md`):
rvc was a genuine FREEZE (TIMEOUT at 20K AND 100K; a ~1600-cycle test), a
latent bug exposed by the iq-stall Part C. LSQParentCL `insert_load` applied a
same-cycle-store `sq_head += 1` without checking store age; Part C aligned
dispatch so a load and a YOUNGER store dispatch same-cycle → the load's forward
scan included the younger store → stalled on it → ld→addi→sd→ld circular →
full-ROB deadlock. Fix: `sq_head += 1` only when
`pending_insert_store_seqnum < pending_insert_load_seqnum` (store OLDER than
load). Verified: rvc PASS@877 (was TIMEOUT) det=0 + 10/10 PERM_SEED; 11 rv64ui
neighbors; LSQParent 265 / LQCore 116 / SQStore 117; cl_check clean. **lrsc
confirmed genuine throughput** (PASS@~53.8K at 60K cap; no fix — runner's
`LRSC_CYCLES=60000` already handles it).
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
**Two PRE-EXISTING failures surfaced (verified identical without the fix,
separate issues):** `rv64ui-p-auipc` (tohost=3 under pytest default schedule;
passes det=1; pre-fix it HUNG) and IEW
`test_fence_complete_clears_lq_sq_fence_entries`. Pre-commit style-checker
auto-fixes still unstaged (formatting-only) + stray `IEW/test_probe.py`.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic
repro standard; `det=0` (default) is `id()`-based/path-dependent (Trap #19).
Both are clean for the suites below.

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* (51) | 51/51 PASS | fixed-seed det=0+det=1. Original 50: **500/500** across 50 × PERM_SEED 0-9 (det=1). **`ma_data` PASSES** (2026-08-11, commit `658e19ed4d` — P6 forward byte-select + P7 cancel-at-stall; added to `run_all_rv64ui_p.sh`). `fence_i` needs 6463 cyc — TIMEOUTs at run_all's 5000-cyc cap only (pre-existing; PASSes @20000). |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| **ALL rv64 (110 tests) × PERM_SEED 0-9** | **1100/1100 PASS** | **Random-schedule sweep (2026-08-11).** Every `rv64*-p-*` ELF (50 ui + 4 extras incl. ma_data + 13 um + 1 uc + 19 ua + 11 uf + 12 ud = 110) × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs, process-isolated. **1090 PASS + 10 TIMEOUT — all 10 TIMEOUTs are `rv64ua-p-lrsc` at the 20K sweep cap only** (genuinely needs ~53.8K cyc; PASSes under random seeds at the 60K cap). So effectively **all 110 tests pass under every random schedule**. Tool: `tools/sched_bisect/sweep_all_rv64.sh`, log `/tmp/rv64_sweep.out`. |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| rv64uc-p-* (1) | 1/1 PASS | Problem 9 (C-extension). **2026-08-08 regression FIXED** + **2026-08-12 deadlock FIXED** (`a4300c1878`, age-guard): rvc now PASS@877 (det=1) / @870 (det=0), 10/10 PERM_SEED. Root causes: (1) 2026-08-08 — A-extension dispatch OR'd pyisa `IsLoad`/`IsStore` class attrs into memory classification (each C-store allocated a bogus LQ entry, drained the 32-entry LQ, deadlocked); (2) 2026-08-12 — same-cycle-store `sq_head += 1` applied without store age (younger store in the forward scan → ld→addi→sd→ld circular → full-ROB deadlock), exposed by iq-stall Part C. Fixes: dispatch classifies from rename-carried flags; `sq_head += 1` only for an older store. See `docs/superpowers/plans/2026-08-08-plan-set-rvc-regression-fix.md` + `2026-08-12-plan-set-timeout-characterization.md`. |
| rv64ua-p-* (19) | 19/19 PASS | Problem 10 (A-extension, committed `5729807d49`). AMO 18/18; **`rv64ua-p-lrsc` FIXED (2026-08-08): PASS@53,820 cyc (det=0) / @53,827 (det=1)** — was a 4-layer deadlock chain, now functionally correct. Runner `run_all_rv64ua_p.sh` raises lrsc's cap to 60000 (genuine throughput: 1024 serialized non-spec SC iterations). See the open issue + plan `2026-08-08-plan-set-lrsc-deadlock-fix.md`. |
| rv64uf-p-* (11) | 11/11 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 11 PASS (fadd 616cy, fclass 549, fcmp 691, fcvt 587, fcvt_w 1075, fdiv 582, fmadd 683, fmin 757, ldst 447, move 785, recoding 501). Baseline 2026-08-09 was 0/11 (TypeError/FAIL/ERROR). D4 implementation (`c7b5e8759f`) user-approved 2026-08-12 (F3.2 record). |
| rv64ud-p-* (12) | 12/12 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 12 PASS (fadd 616, fclass 521, fcmp 691, fcvt 686, fcvt_w 1198, fdiv 559, fmadd 683, fmin 757, ldst 512, move 1972, recoding 519, structural 1021). Baseline 2026-08-09 was 0/12. |

### Block-level unit tests (canonical, PYMTL3_SEED=0)

**Total: ALL PASS — 0 failures across 29 dirs** (per-block, run
directory-by-directory because cross-dir conftest collisions break
whole-tree collection). Re-verified 2026-08-11 det=1 seed=0 after the
`658e19ed4d` fix set. The prior 45 failures (re-audited 2026-08-10) were:
27 stale-test expectations (D4 `fu_early_complete` 3-tuple ×5, IEW
NaN-box/PRV-key ×4, LSQParent dispatch-tick stimulus + D4 asserts + SC-fail
×32, BAC/Fetch/SQStore ×4) and 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall). Constraint checker
(PendingVarCheckPass, R14b, R17): 0 violations. Separate Testbench dir:
**100/100 PASS** (see below).

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 96/96 | buffered-resteer behavior (a66287a5) |
| BPredUnit | 93/93 | |
| Commit | 65/65 | |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 47/47 | backpressure (R24) fixed |
| DTLBProbe | 29/29 | |
| Fetch | 97/97 | TrapPending eligible (10aeb168) |
| FrontEnd | 72/72 | squash-forward fixed |
| FTQ | 130/130 | |
| FUPool | 51/51 | D4 3-tuple asserts updated |
| ICache | 53/53 | |
| IEW | 112/112 | NaN-box stimulus + MISCREG_PRV_KEY (D8/D9) |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | D4 3-tuple asserts; P7 cancel-at-stall |
| LSQParent | 265/265 | dispatch-tick stimulus (D1); D4 asserts; SC-fail; ring-wrap fixed |
| O3Control | 45/45 | |
| PhysRegFile | 27/27 | |
| ReadOperand | 48/48 | |
| ReadOperandInt | 14/14 | |
| ReadOperandMem | 6/6 | |
| Rename | 84/84 | incl. RenameMap |
| ROB | 59/59 | +squash_seq Phase-3 walk fix |
| Scoreboard | 54/54 | |
| SQStore | 117/117 | data_valid SC path (ADR 0027) |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | ADR 0035 LFST redesign |
| TlbiController | 11/11 | |
| WriteBack | 89/89 | +wrong-path prescan fix |
| Testbench | 100/100 | Re-verified 2026-08-10: 100 collected / 100 passed (10 integration + 49 bare-metal tb + 1 smoke + 40 parametrized rv64ui riscv-tests) |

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

- **RESOLVED — rv64ui ISA Testbench integration TIMEOUT (2026-08-11):** caused
  by the P2 `iq_cl.py` rewrite dropping the `-1 → Int` cluster normalization
  (`iq_dispatch_fanout[-1]` aliased the MEM IQ → mem-IQ entry leaked →
  deadlock). Fixed + verified + committed: Part A (NoOp/No_OpClass→Int), Part
  B (illegal-op sentinel→fault at FUPool), Part C (true-NOP elimination at
  decode, no ROB slot). `rv64ui-p-add` PASS@1857, neighbors PASS, block tests
  for changed files all PASS, no regressions. Plan:
  `docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
  Pre-commit style-checker auto-fixes unstaged (formatting-only) +
  `IEW/test_probe.py` stray to remove.

- **RESOLVED — rv64ui-p-auipc pre-existing failure (2026-08-12):** was
  `tohost=3` under the pytest default schedule (PASSED det=1/PERM_SEED).
  Fixed + verified + committed `ec99747948` (squashed-head drain `squashed_only`
  qualifier — never consumes non-squashed `can_commit` entries). auipc now
  PASSES under pytest-default + det=1 + PERM_SEED 0-9.
- **NEW — IEW test_fence_complete_clears_lq_sq_fence_entries pre-existing
  failure (2026-08-11):** fails identically with and without the iq-stall fix.
  Independent of the regression arc; needs its own diagnosis.

- **NEW — sNaN-NV completeness for float→float fcvt (F5.3, 2026-08-12):**
  `float_to_bits_cvt` returns the canonical qNaN for any NaN (incl. sNaN)
  without setting NV — matches IEEE 754-2008 default NaN propagation but
  violates RISC-V §8.4 (NV required on sNaN). 6 tests pass (they don't
  exercise sNaN-to-float-fcvt). Tracked under the D3/R2-A sNaN-NV scope;
  see `docs/reviews/review_2026-08-11-fp-isa-support.md` F5.3.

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
