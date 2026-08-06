# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-06 (session: **Problem 5b FIXED — rv64ui-p-fence_i now PASS (det=0 + det=1). Root cause: sq_store insert constraint misuse — `U(s.sq_store.up_process) < U(up_process)` in lsq_parent_cl.py:2005 forced cross-cycle ordering via constraints (that's @update_ff's job), causing a pending_insert_processed overwrite race that orphaned the self-modifying-code store, dropped iew_has_stores prematurely, released fence.i, and fetch read stale bytes. Fix: split sq_store.up_process into up_process_insert + up_process_forward, add same-cycle M<U (insert/set_phys_addr/forward_query/violation_check), delete the misused U<U, extract violation_check call from up_once_store_translated into up_once_violation_push (mirrors the already-validated LQ path, Trap #17 Pattern 1). Constraint checker 0 violations, no UpblkCyclicError. ALSO discovered: rv64ui-p-sd TIMEOUTs on canonical (status.md was stale — said PASS@1791 but actually hangs with PHYS_REG DOUBLE-ALLOC livelock; pre-existing, NOT a regression from this fix).**)

**Current rv64ui-p-* summary (canonical, 2026-08-06):** 50 tests — 49 PASS, 0 FAIL, 1 TIMEOUT (sd, pre-existing livelock, newly discovered). fence_i FIXED.
- **Problem 2 (StoreSet LFST redesign) — COMMITTED.** ADR 0035 (reverses
  ADR 0024 D5) realized as 5 parts: LFST keyed by `sq_idx`; populate at
  dispatch; clear at store address translation; in-flight check at
  `set_dependent`; squash recompute with `sq_idx`. Verified on canonical:
  sh deadlock broken. Block tests 100% (StoreSet 19, SQStore 116, LQCore
  116, LSQParent 265). ADR:
  `docs/superpowers/o3_execute/adr/0035-lfst-reverse-0024-d5.md`.
- **Problem 3 (LQ ring head-stuck-at-hole) — VERIFIED CORRECT + INNOCENT
  + COMMITTED.** Two-part fix in `lq_core_cl.py`: (A) `commit_loads`
  hole-skip (advance `state_lq_head` past squashed invalid entries instead
  of breaking — restores the `head = oldest VALID load` invariant); (B)
  `violation_check` full-range scan with `valid`/`tid` guards (replaces the
  head/tail-bounded walk — defensive, matches §3.7 snoop pattern).
  Verified on canonical (det=1): sh/sb/sw/sd PASS; add/lw PASS; block
  tests 100%. **INNOCENT of the det=0 load regression** — isolation A/B
  confirmed Problem 1+2 ALONE (no P3) already fails lb/lbu/lhu/ld det=0.
  Plan-set:
  `docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md`.
- **Problem 4 (det=0 lb/lbu/lhu/ld latent nondeterminism) — OPEN.** A
  missing scheduling constraint (Trap #13/#19) exposed by Problem 1/2's
  code-change schedule shift. det=1 + all 50 `PYMTL3_SCHED_PERM_SEED`
  (0–49) PASS; the failure is ONLY reachable via canonical's default
  id()-based det=0 (path-dependent — the working copy does not reproduce).
  **SCHED_BISECT N/A** (requires a failing perm seed; none in 0–49).
  Diagnosis path: isolate P1 vs P2 (swap `store_set_cl.py` /
  `sq_store_cl.py` / `lsq_parent_cl.py` / `riscv_isa.py` to HEAD one at a
  time, det=0), then manual constraint analysis / PendingVarCheckPass. NOT
  a P3 regression; does not block the store-family win.

**Committed:** Problem 1+2+3 as one unit (user-approved 2026-08-05, handover
§7). Problem 4 logged as a separate open track (diagnose on user request).

**Fence policy (2026-08-05): LIFTED.** The session-specific file fence is no
longer in effect — no CL model files are fenced; analyzers/implementers may
work on any file in their own copies (the grill gate still governs fix
*mechanisms* before code changes). Previously-fenced files were:
`lsq_parent_cl.py`, `sq_store_cl.py`, `lq_core_cl.py`, `free_list_cl.py`,
`rename_cl.py`, `read_operand_base_cl.py`. See plan-set doc
(`docs/superpowers/plans/2026-08-05-plan-set-iq-deadlock-sh.md`).

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Use `run_all_rv64ui_p.sh`
(subprocess per test). Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

**Scheduling regimes:** `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the
project's deterministic repro standard. `det=0` (default) is
`id()`-based/path-dependent (Trap #19) and currently has the Problem 4
latent load failures.

### Full rv64ui-p regression (canonical, PYMTL3_SEED=0, max-cycles=5000)

**Post-Problem-1+2+3 (2026-08-05):**

- **det=1 (deterministic):** sh/sb/sw/sd PASS, add/lw PASS, lb/lbu/lhu/ld
  PASS. (Store family fixed; the determinism standard is clean.)
- **det=0 (default, full sweep, pre-Problem-4-fix baseline):** 42 PASS / 4
  FAIL / 1 TIMEOUT — sh/sb/sw/sd PASS (+4 vs the 2026-08-04 baseline), but
  lb/lbu/lhu/ld FAIL exit=19 (Problem 4, latent, was masked in the
  pre-P1+2 baseline). fence_i TIMEOUT (pre-existing). Same 42-PASS count,
  different set. **After Problem 4 fix + Problem 5 deadlock fix (current):
  49 PASS / 1 FAIL (fence_i) / 0 TIMEOUT.**

| Test | det=0 Status | Cycles | Notes |
|------|--------|--------|-------|
| rv64ui-p-add | PASS | 2028 | det=1 also PASS |
| rv64ui-p-addi | PASS | 1144 | |
| rv64ui-p-addiw | PASS | 1138 | |
| rv64ui-p-addw | PASS | 2006 | |
| rv64ui-p-sub | PASS | 2000 | |
| rv64ui-p-subw | PASS | 1992 | |
| rv64ui-p-and | PASS | 2168 | |
| rv64ui-p-andi | PASS | 1118 | |
| rv64ui-p-or | PASS | 2236 | |
| rv64ui-p-ori | PASS | 1102 | |
| rv64ui-p-xor | PASS | 2226 | |
| rv64ui-p-xori | PASS | 1102 | |
| rv64ui-p-slt | PASS | 1994 | |
| rv64ui-p-slti | PASS | 1128 | |
| rv64ui-p-sltu | PASS | 2028 | |
| rv64ui-p-sltiu | PASS | 1128 | |
| rv64ui-p-sll | PASS | 2138 | |
| rv64ui-p-slli | PASS | 1190 | |
| rv64ui-p-sllw | PASS | 2136 | |
| rv64ui-p-srl | PASS | 2168 | |
| rv64ui-p-srli | PASS | 1214 | |
| rv64ui-p-srlw | PASS | 2148 | |
| rv64ui-p-sra | PASS | 2088 | |
| rv64ui-p-srai | PASS | 1178 | |
| rv64ui-p-sraw | PASS | 2160 | |
| rv64ui-p-lui | PASS | 538 | |
| rv64ui-p-auipc | PASS | 524 | |
| rv64ui-p-beq | PASS | 1676 | |
| rv64ui-p-bge | PASS | 1819 | |
| rv64ui-p-bgeu | PASS | 2069 | |
| rv64ui-p-blt | PASS | 1678 | |
| rv64ui-p-bltu | PASS | 1953 | |
| rv64ui-p-bne | PASS | 1701 | DEFECT E fix |
| rv64ui-p-jal | PASS | 501 | DEFECT C fix (GAP-02) |
| rv64ui-p-jalr | PASS | 1173 | DEFECT E fix (int_iq pre-pass + rob_cl squash_seq guard) |
| rv64ui-p-lb | PASS | 1182 | **Problem 4 FIXED** (was det=0 FAIL exit=19) |
| rv64ui-p-lbu | PASS | 1182 | **Problem 4 FIXED** (was det=0 FAIL exit=19) |
| rv64ui-p-lh | PASS | 1198 | det=0 + det=1 PASS |
| rv64ui-p-lhu | PASS | 1198 | **Problem 4 FIXED** (was det=0 FAIL exit=19) |
| rv64ui-p-lw | PASS | 1185 | det=0 + det=1 PASS |
| rv64ui-p-lwu | PASS | 1294 | det=0 + det=1 PASS |
| rv64ui-p-ld | PASS | 1185 | **Problem 4 FIXED** (was det=0 FAIL exit=19) |
| rv64ui-p-sb | PASS | 2154 | Problem 3 fix (was TIMEOUT 5000) |
| rv64ui-p-sh | PASS | 2719 | Problem 3 fix (was FAIL@2277 exit=45) |
| rv64ui-p-sw | PASS | 2786 | Problem 3 fix (was TIMEOUT 5000) |
| rv64ui-p-sd | TIMEOUT | >5000 | **PRE-EXISTING livelock (newly discovered 2026-08-06).** status.md was stale (said PASS@1791). Actually hangs: HALTED=False at 5000 cycles, repeating PHYS_REG DOUBLE-ALLOC invariant violations. Pre-existing — NOT a regression from Problem 5b fix. New open issue (Problem 6). |
| rv64ui-p-fence_i | PASS | ~550 | **Problem 5b FIXED (was FAIL exit=5 det=0 / exit=7 det=1).** Root cause: sq_store insert constraint misuse (cross-cycle U<U). Fix: split up_process, add same-cycle M<U, extract violation_check into up_once_violation_push (mirrors LQ path, Trap #17 Pattern 1). PASS both det=0 and det=1. |

### Block-level unit tests (validated 2026-08-05, PYMTL3_SEED=0)

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 96/96 | resteer_ack premature clear fixed |
| BPredUnit | 93/93 | |
| Commit | 65/65 | |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 47/47 | backpressure (R24) fixed |
| DTLBProbe | 29/29 | |
| Fetch | 186/186 | |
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
| SQStore | 116/116 | ring-wrap + sq_head fixed |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | ADR 0035 LFST redesign |
| TlbiController | 11/11 | |
| WriteBack | 89/89 | +wrong-path prescan fix |
| Testbench | 52/52 | excl. test_riscv_tests_isa.py (riscv-tests, crashes sandbox) |

**Total: ~1930 pass / ~0 fail across 29 block dirs.** Constraint checker
(PendingVarCheckPass, R14b, R17): 0 violations.

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM_MISMATCH → `consumer_mask` clearing
invariant holds. NOTE: DEFECT A (`paired_idx` STA→STD wakeup) was REFUTED
as the sh deadlock cause by the 2026-08-05 analyzers — the real root cause
was mnstatus (Problem 1) + StoreSet stale-prediction (Problem 2) + LQ ring
mis-management (Problem 3); all three now COMMITTED.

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

- **FIXED — Problem 4 (det=0 lb/lbu/lhu/ld):** Two complementary fixes
  (FuPool stale-branch-metadata clear + PerThreadFetch `M(tick_ifc) <
  M(squash_ifc)` constraint). All 4 tests PASS under det=0 and det=1.
  Verified 2026-08-06.

- **HIGH — Problem 6 (rv64ui-p-sd livelock, newly discovered 2026-08-06):**
  `rv64ui-p-sd` TIMEOUTs on canonical — `HALTED=False` at 5000 cycles with
  repeating `PHYS_REG_INVARIANT: DOUBLE-ALLOC` warnings (physical-register
  double-allocation invariant violation every cycle). status.md was stale
  (said PASS@1791 from the 2026-08-05 Problem 3 session — that result did
  not stick / was environment-specific). Pre-existing — confirmed via
  `git stash` that sd TIMEOUTs both pre- and post-Problem-5b-merge. NOT a
  regression from the fence_i fix. Root cause: likely a livelock in
  rename/free-list logic for the store-double test case. Next step:
  dispatch an analyzer (gold-trace-first) to diagnose the DOUBLE-ALLOC
  source. This is now the only remaining rv64ui-p-* failure.

- **LOW — Problem 1 CSR-trap follow-up:** `csrwi mnstatus` converges with
  Spike via silent no-op (fall-through PC = mtvec), NOT via an
  illegal-instruction trap. The FUPool `validate_csr_access_for_prv`
  legality check does not raise a runtime fault for unknown CSRs. Benign
  for the store family (converges) but the trap-redirect path is
  unverified for genuinely-illegal CSRs. Separate follow-up.

- **LOW — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations
  (text only, count=0). Fix in pymtl3 submodule.

- **LOW — FENCE / No_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant). FENCE `IsNonSpeculative=False` (ISA flag missing).
  No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological; top = 2026-08-05 Fix B+C).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md` (§8 = DEFECT B ticket, now
  largely moot).
- Handover: `docs/handover.md` (rewritten 2026-08-05).
- Skill: `pyo3-debug`. Runner: `src/cpu/pyo3/run_pending_var_check.py`.
