# PyO3 CL Model - Project Status

> **History moved to** **[session\_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

***

Last updated: 2026-09-02 (session: pyo3-debug — 2026-09-02 CI 复测回归)

## Current Focus

**2026-09-02 CI 复测回归 3 项 — 全部 COMPLETE + MERGED + VERIFIED (STAGED, 未 commit)。**
HEAD `277d631e1d`(ADR0018 解耦 icache 预取 + M1 storeset 合入后)首次全量复测: `rv64ua-p-lrsc`
TIMEOUT + 系统性 `-v-` FAIL(exit=841)+ 3 FrontEnd 块测试 FAIL。two-phase 流程 + grill gate PASSED
(用户共识)。合并顺序 P2→P3→P1,全部 STAGED 为一个 verified checkpoint。完整根因/机制/验证见
plan-set `2026-09-02-plan-set-lrsc-vv-frontend-regression.md` 与 session_log 2026-09-02 条目。
- **P2 系统性 `-v-` FAIL exit=841**: ADR0018 line-attributed fetch fault 丢弃 within-line 情形 →
  恢复 Fetch_Block_Spec §3.9 within-line surfacing(per_thread_fetch_cl.py)。VERIFIED。
- **P3 3 FrontEnd 块测试 FAIL**: STALE TEST — test-only 修复(conftest.py spy + 3 用例)。VERIFIED(72/72)。
- **P1 rv64ua-p-lrsc TIMEOUT**: loop-exit `bnez a1`(0x210)mis-predict storm,根因 0x208(mostly-not-
  taken)speculative 0-shift 毒化共享 GHR。用户权威机制: mostly-not-taken 分支不装 BTB + BTB/gshare
  训练用 last-2-byte 地址(bpred_unit_cl.py + gshare_cl.py)。VERIFIED(canonical): lrsc PASS @51346 cyc、
  rv64ua-p-\* 18/18、BPredUnit 35/35、rv64ui-p 零回归。

Ready for next task.

## Test Status

**M1 — StoreSet 依赖释放门控修复,已合入 canonical(STAGED,2026-09-01)。**
`sq_store_cl.py` 广播门控追加 `eff_addr_valid and data_valid`(恢复 SQStoreCL §3.8
条件)。副本验证 p-lrsc violation 1007→57(↓94%)、cycles 54572→28844、ON/OFF 显著
不同、sw 零回归;canonical 合并后块测试 StoreSet 19/SQStore 117/LSQParent 265/
LQCore 118 全绿。用户裁决:只合 storeset,fetch 侧由并行会话负责。**已知耦合**:
M1 单独存在时 p/v lrsc 会 TIMEOUT(触发既有潜伏 fetch/decode bug:数据字节误解码 →
毒化 redirect → fault 被 discarded-drain 吞掉),待并行会话 fetch 修复合入 master 后
由用户触发复测。plan-set: `docs/superpowers/plans/2026-08-31-plan-set-storeset-squash-reduction.md`。

**rv64uc-p-rvc FIXED + committed (`f270ad69df`).** **`-v-`** **Sv39 livelock class
DIAGNOSED but implementation BLOCKED by grill-timeout (2026-08-31).** Two-phase
workflow round 1 (commit-side wrong-path guard) PROVEN WRONG; round 2 root cause:
0x4ffe is an architecturally **correct** redirect (Spike also retires `addi
a1,a1,1` at `0x4ffe`, gold line 12488) — the real bug is an **Sv39 instruction-TLB
fault-RECOVERY failure**: after `handle_fault` maps page 0x4fc0 and `sret`
returns to `0x4ffe`, the ITLB holds a stale negative/fault entry, so the refetch
never translates → livelock (`scause=0xc`, `stval=0x4fc0`). Proposed mechanism:
sfence.vma/fence.i must invalidate the ITLB entry + ICache re-probe must yield an
`itlb_resp_valid` completion. This is a NEW mechanism with a **spec-gap** (ITLB
re-map recovery contract unspecified); per user instruction "stop if the grill
gate times out", implementation is **halted awaiting user direction**. No
canonical code change. Plan-set
`2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`. Previous focus (rvc -p-)
in session\_log.md.

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state` fixture) —
one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic repro
standard; `det=0` is `id()`-based/path-dependent (Trap #19).

**All rows below were re-run on 2026-08-31** on canonical `aa4c9f9a3e`
(= lrsc Revision 7 `c0098f384b` + script updates), `PYMTL3_SEED=0
PYTHONHASHSEED=0`, `det` unset (=0), parallel `-j 8` on 16 cores. Cycle counts
are only quoted where that sweep recorded them; the parallel runners printed
wall-seconds then, and now also emit `cyc=<n>` per PASS line.

**2026-09-02 CI 复测 (HEAD `277d631e1d` 之后,ADR0018+M1 合入后) — 3 项回归全修 + VERIFIED on canonical (STAGED, 未 commit):**
- **rv64ua-p-\* (19):** 19/19 PASS — **lrsc FIXED** (was TIMEOUT@60K, now PASS @51346 cyc)。P1(bpred/gshare)。
- **`-v-` 系统性 exit=841:** FIXED — P2 within-line fetch-fault surfacing (per_thread_fetch_cl.py)。
  VERIFIED: rv64ua-v-lrsc PASS(136162)、rv64uf-v-fadd PASS(110284)、rv64uc-v-rvc PASS(113454)。
- **FrontEnd 块测试:** FIXED — P3 stale-test (test-only), 72 passed / 0 failed。
- 回归: rv64ui-p-add/sw PASS (零回归)。
- 行数 2026-08-31 表为上一状态;本会话新增验证如上。

| Suite                       | Result (2026-08-31) | Prev. | Notes                                                                                                                                                                                                                                        |
| --------------------------- | ------------------- | ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| rv64ui-p-\* (54)            | **54/54 PASS**      | 54/54 | auipc + rvc regressions fixed (`5e47c902e6`); fence\_i/ld\_st hold.                                                                                                                                                                          |
| rv64um-p-\* (13)            | **13/13 PASS**      | 13/13 | <br />                                                                                                                                                                                                                                       |
| rv64uc-p-\* (1)             | **1/1 PASS**        | 1/1   | **rvc FIXED (2026-08-31): predictor indexing granularity (cfg\_inst\_shift=1) + true-width BTB training. exit=1 @1227 cyc, 2 runs.** Was FAIL\@1319 exit=1343.                                                                               |
| rv64ua-p-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (222 s wall, 60K cap) — Revision 7 re-verified in machine mode.                                                                                                                                                                |
| rv64uf-p-\* (11)            | **11/11 PASS**      | 11/11 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64ud-p-\* (12)            | **12/12 PASS**      | 12/12 | FP feature COMPLETE.                                                                                                                                                                                                                         |
| rv64uz-p-\* (63)            | **63/63 PASS**      | 63/63 | Z-suite COMPLETE (`9b9ca838c3`); uziccid-p passes (only its `-v-` twin fails).                                                                                                                                                               |
| rv64mi-p-\* (17)            | **17/17 PASS**      | 17/17 | illegal + ma\_fetch + breakpoint all PASS.                                                                                                                                                                                                   |
| rv64si-p-\* (7)             | **7/7 PASS**        | 7/7   | dirty + icache-alias PASS.                                                                                                                                                                                                                   |
| rv64ssvnapot-p-\* (1)       | **1/1 PASS**        | 1/1   | Sv39 MMU interface + TB walker (`9610128bb0`).                                                                                                                                                                                               |
| rv64mzicbo-p-\* (1)         | **1/1 PASS**        | 1/1   | CBO ops via core→cache interface (`c3acdbf405`).                                                                                                                                                                                             |
| hypervisor-p-\* + svadu (5) | **5/5 PASS**        | 5/5   | `*_hs` variants hold (ROB-head trap-gen, medeleg delegation).                                                                                                                                                                                |
| rv64ui-v-\* (54)            | **53/54 PASS** ⚠    | 53/54 | **REGRESSION: ld\_st FAIL, tohost=`0x0101000000000041`** **@30531 cycles.** Was PASS\@97129 at the raised cap. add/addw det=0 still PASS.                                                                                                    |
| rv64um-v-\* (13)            | **13/13 PASS**      | 13/13 | M-suite under VM.                                                                                                                                                                                                                            |
| rv64uc-v-\* (1)             | **0/1 TIMEOUT** ⚠   | 1/1   | **v-rvc still stalls (2026-08-31): deterministic no-commit stall at seq=22804, kernel VA 0xffffffffffe00150 — known** **`-v-`** **Sv39 livelock class (see ziccid-v), separate from the fixed** **`-p-`** **BTB aliasing.** Was PASS\@70584. |
| rv64ua-v-\* (19)            | **19/19 PASS**      | 19/19 | **lrsc PASS** (491 s wall at the 200K cap) — Revision 7 re-verified under Sv39.                                                                                                                                                              |
| rv64uf-v-\* (11)            | **11/11 PASS**      | 11/11 | fadd + fcvt\_w within the 200K cap.                                                                                                                                                                                                          |
| rv64ud-v-\* (12)            | **12/12 PASS**      | 12/12 | fcvt\_w within the 200K cap.                                                                                                                                                                                                                 |
| rv64uz\*-v-\* (63)          | **62/63 PASS**      | 62/63 | uziccid-v-ziccid TIMEOUT again (705 s, 200K cap) — unchanged known bug, still open.                                                                                                                                                          |

**`-v-`** **root cause (2026-08-25): cpred/gshare checkpoint StorageManager leak —
MERGED + VERIFIED on canonical.** Old sweep (36/105 PASS, 64 ERROR) ERRORs were
`StorageManager: no free entries (depth=64)` from the checkpoint release-starve,
NOT page-walk traffic (REFUTED by analyzers). Fix in `bpred_unit_cl.py` (Part 1
endBlocked mispredict-as-block-end release + Part 2 checkpoint-full backpressure).
**CAP NOTE:** `run_all_vv_80000.sh` runs the whole `-v-` suite at
`VV_CYCLES=200000` (it was 80000 when the note above was written) to cover the
slow Sv39 tail — fcvt\_w, ma\_data, fadd, rvc. Whether 200K is enough is exactly
what the two `-v-` regressions above are now questioning.

**Full sweep 2026-08-31 (canonical** **`aa4c9f9a3e`,** **`run_regression_status.sh`** **+
`run_all_vv_80000.sh`, PYMTL3\_SEED=0 PYTHONHASHSEED=0, parallel** **`-j 8`):
`-p-`** **203/204 (1 FAIL: uc-p-rvc — now FIXED, see above) and** **`-v-`** **170/173
(1 FAIL: ui-v-ld\_st, 2 TIMEOUT: uc-v-rvc, uziccid-v-ziccid); block tests 2279
passed / 5 failed.**
Both lrsc tests PASS in both modes — the Revision 7 fix held under re-sweep.
Prior sweeps for context: 2026-08-25 204/204 `-p-`; 2026-08-27 `-p-` 204/204 and
`-v-` 171/173 (lrsc + ziccid, since fixed/known). Earlier narrative in
`session_log.md`.

### Block-level unit tests (canonical, PYMTL3\_SEED=0)

**2026-08-31 re-sweep: 2279 passed / 5 failed** — all 5 diagnosed as STALE TESTS and
fixed (merged + verified on canonical): **now 2284/2284 PASS.** The 5 were:

- `LSQParent/test_lsq_parent_cl.py` — 3 SC-path tests
  (`TestN2DecodeInfoAtInsert::test_sc_fast_complete_path_via_parent`,
  `TestEndToEndIntegration::test_e2e_sc_failure_fast_complete`,
  `TestEndToEndIntegration::test_e2e_ll_sc_success`): stale — drove `commit_stores`
  but lrsc Revision 6 made SC SQ `canWB` RELEASE-ONLY (set only by
  `non_spec_release`). Updated to drive `nonSpecInstReady(seqnum=...)`.

- `O3Control/test_o3_control_cl.py` — 2 squash-propagation tests
  (`TestBackwardBusPropagation::test_squash_reaches_rename`,
  `test_squash_seqnum_reaches_rename`): oversensitive — asserted transient rename
  Squashing status that exits within one tick (walk completes in one beat).
  Updated to assert `commit.get_bc_rename_squash(0) is True` (bus signal).

Post-fix canonical verification (one pytest process per suite dir): LSQParent 265 /
O3Control 45 / SQStore 117 / LQCore 118 / Commit 65 / ROB 59 / Rename 84 — all PASS.
Details in plan-set `2026-08-31-plan-set-block-test-stale-fix-sc-squash.md` +
`session_log.md`.

Everything else is green, including every dir the lrsc merge touched:
ROB 59 / Rename 84 / Commit 65 / SQStore 117 / LQCore 118 / WriteBack 89 = 532
passed (SQStore incl. the 6b `clear_youngest_pointer` mock + Rev-6 release-only
tests; ROB incl. the 3 walk tests). All 4 stale-test fixes listed below still
pass — note the two O3Control ones there (`test_fault_sets_trap_pending`,
`test_squash_walk_bridge_activated`) are DIFFERENT tests from the two
squash-propagation failures above.

**Runner note:** 5 of the 30 dirs (`Dispatch`, `IEW`, `IQ`, `ReadOperandInt`,
`ReadOperandMem`) have **no** **`pytest.ini`**, so anything that filters on that file
silently skips them (311 tests). Run per-dir with
`python3 -m pytest -q -p no:pymtl3 -p no:hypothesis` to cover all 30 uniformly;
that is what the `pyo3-block-tests` CI job does.
The 4 previously-failing tests are fixed:

- FUPool `test_end_to_end_fadds_through_fupool` — stale test updated
  (stamp `mstatus_fs=DIRTY` per ReadOperandBaseCL Execute-time capture)

- IEW `test_csr_read_returns_misa_default` — stale test updated
  (assert `MISA_DEFAULT` 0x...112D per Fetch\_Block\_Spec §2.5 GRILL
  DECISION 3)

- O3Control `test_fault_sets_trap_pending` — stale test updated (assert
  the 1-cycle TrapPending transient per Commit\_Block\_Spec §3.6)

- O3Control `test_squash_walk_bridge_activated` — **real model bug**
  (cold-start squash CAM-miss double-alloc) fixed with a boot checkpoint
  (slot 0 seeded at reset; plan-set
  `2026-08-25-plan-set-block-test-stale-fixes.md`)

IEW `test_branch_cluster_has_dedicated_fus` updated for NumFUs\_Branch 2→3
(ADR 0040 CSR SFU).

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM\_MISMATCH.

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation\_check full-range scan (D4)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)` bounded
walk. Defensive hardening; per-entry overlap/seqnum/TSO logic unchanged.

### ADR 0040 - CSR SFU vs Commit\_Block\_Spec §3.6

The spec says Commit calls `do_ecall()/do_mret()/do_sret()/do_wfi()` directly;
the model places the trap semantics in the CSR SFU's compute (the instruction
executes there, Commit retires the fault) — functionally equivalent,
hardware-faithful. Recommend a one-line spec amendment.

## Working copies (sa-\*-pymtl3)

Per-problem copies created by `tools/make_pymtl3_copy.sh` — NOT canonical, NOT
committed. Canonical is always the source of truth; copies are reference/debug
state.

| Copy                | Holds                                                 | What's in it                                                                                                                                                                                                                           |
| ------------------- | ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sa-vv-lrsc-pymtl3` | **MERGED + COMMITTED (2026-08-31,** **`c0098f384b`)** | The full lrsc mechanism stack (6a/6b/6c/6i/6j + Revision 7) is MERGED + VERIFIED + COMMITTED in canonical `pymtl3/o3/`. Copy DELETED (problem complete). History: plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md` + `session_log.md`. |

**Merge discipline:** sub-agents work only in copies; canonical is edited only
by the main agent after a verified merge. Copies are deleted after a problem's
fix is verified+merged.

## Open Issues / TODOs

- **\[TODO, perf/HW-realism] — ADR 0029 aq/rl dispatch bar-scan (2026-08-29):**
  `is_load_barred`/`is_store_barred` (lsq\_parent\_cl.py:1017-1057, consumed at
  the LSQ dispatch `:1587`/`:1753`) enforce aq/rl/fence ordering by FULL-array
  polling per pending dispatch slot (valid ∧ older-seqnum ∧ flag ∧ ¬completed),
  and a barred op occupies the SINGLE pending insert slot
  (`pending_insert_load`/`pending_insert_store`), backpressuring all younger
  same-type ops at the FU→LSQ handoff. Functionally correct, but too costly and
  not HW-realizable as-is (unbounded-scan CAM per slot per cycle). Optimization
  TODO (e.g. completion-count/vector mechanism). No current test failure.

- **\[OPEN,** **`-v-`** **only, BLOCKED on grill] — Sv39 DATA-path demand-paging
  recovery (2026-08-31):** `rv64uc-v-rvc` and `rv64uziccid-v-ziccid` livelock
  (`scause=0xc`, `stval=0x4fc0`). Four analysis rounds converged to R5:
  R1 commit-guard (wrong), R2 ITLB-invalidate (no TB object), R3 HADE writeback
  (HADE=0 correct), R4 PTE store-visibility (disproven — walker DOES see the
  store and fetch recovers correctly, delivering `addi x11,x0,0` at 0x4ffe).
  **R5 (live): the core stalls on the DATA access of the recovered code** — a
  DATA-path demand-paging / store-page-fault-recovery gap (`_sv39_walk` D-branch,
  dcache store-response / ROB single-slot), matching Spike's continued execution.
  The earlier DTLB "clean" (no negative cache, ADR 0039) did NOT cover this
  data-side demand-paging. Plan-set
  `2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md`; copy
  `sa-vv-storeloop-pymtl3` (COH/PTEV diagnostics) kept for R5 analysis.

- **\[OPEN, REGRESSION] — rv64ui-v-ld\_st FAIL (2026-08-31 re-sweep):** exit-code
  read back as 72339069014638657 (tohost `0x0101000000000041` — a data/pointer
  value, not a tohost write) at 30531 cycles; previously PASS\@97129 at the raised
  cap. Distinct from the rvc/ITLB failures (different value, different test),
  though all three showed up in the same sweep. Not diagnosed.

- **\[SUPERSEDED — see ITLB above] — rv64uziccid-v-ziccid residual TIMEOUT
  (2026-08-29 hypothesis):** the older ADR 0011 store-flush hypothesis
  (`handle_fault` store-loop; flush invalidating fetch buffers each iteration)
  was **REFUTED** by the 2026-08-31 two-phase analysis (flush ON/OFF reproduce
  the identical stall). ziccid-v is now tracked under the combined Sv39 ITLB
  fault-recovery livelock entry above.

- **\[OPEN] — MCE producer wiring (plan-set 2026-08-25, G-D follow-on):** the
  Commit-side MCE mechanism is complete (step 7 → head-time dict → mcause
  0x13), but the IQ-side `getUnit` at issue (to detect noCapableFU and stamp
  `ri_inst_fault=0xFF`) hit a PyMTL3 constraint — a FUPool method/ref cannot
  be attached to the IQ clusters without tripping `CLLineTracePass`
  elaboration (`MetadataKey` error). Needs a real CallerIfcCL port on the IQ
  parent wired `//=` to FUPool's getUnit. Not exercised by any ISA test.

- **\[OPEN] — fence\_i ADR-0016 hist over-hold leak (2-A):** per-row free
  predicate = design change (spec-gap). Separate grill before implement.

- **\[OPEN] — Mid-block-branch bpred gap (2026-08-16):** mid-block branches
  that are never FT-exits get no hist placeholder and stay mispredicted →
  rv64ui-v-add needs \~38K cyc. User: "normally there should NOT be a mid-block
  branch — fetch/decode SHOULD insert a placeholder." Pure-perf; -v- passes
  at a raised cap.

- **\[OPEN] — LQ squash-walk latent (2026-08-14):** the LQ squash walk in
  `lsq_parent_cl.py` uses the same break-on-head pattern as the fixed SQ walk.
  Latent same-class issue for loads; not exercised by current tests.

- **\[LOW] — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations (text
  only, count=0).

- **\[LOW] — FENCE / No\_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant); FENCE `IsNonSpeculative=False`. No test failures.

## Reference

- Historical session-by-session log: [session\_log.md](session_log.md)
  (reverse chronological).

- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.

- Handover: `docs/handover.md`.

- Skill: `pyo3-debug`.

- **Runners (parallel, default jobs =** **`nproc`, exit non-zero on any non-PASS,
  optional** **`PYO3_SHARD="k/n"`):** `run_regression_status.sh` (all 204 `*-p-*`
  ELFs) and `run_all_vv_80000.sh` (all 173 `*-v-*` ELFs, 200K cap).
  Per-suite serial runners remain for targeted debugging:
  `run_all_rv64ui_p.sh`, `run_all_rv64ua_p.sh`, `run_all_rv64vv.sh`.

- **Block tests:** `pymtl3/o3-block-tests/` (pytest) — run one process per suite
  dir with `-p no:pymtl3 -p no:hypothesis`; 5 of the 30 dirs have no
  `pytest.ini`, so don't filter on that file.

- Single-ELF driver: `tools/sched_bisect/pyo3_run_one.py`, `_run_one_test_worker.py`.

- **CI:** `.github/workflows/ci-tests.yaml` gates on `pyo3-riscv-tests-p`,
  `pyo3-riscv-tests-v` (4 shards) and `pyo3-block-tests`; the 10 upstream gem5
  jobs are `if: false`. ELFs are built by `pyo3-riscv-tests-build` (they are not
  in git) and shared as an artifact. Shared env:
  `.github/actions/pyo3-env/action.yaml`.
  **Note:** `run_all_vv_80000.sh` and `.github/actions/` are still untracked —
  they must be committed before CI can run the `-v-` job.
