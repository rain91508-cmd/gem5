# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-05 (session: **Fix B + Fix C merged & verified —
duplicate checkpoint resolved; IQ deadlock remains open**)

## Current Focus

**[INCOMPLETE] IQ deadlock after squash recovery (rv64ui-p-sh TIMEOUT)** —
after a memory-violation squash, IQ cluster 0 fills (free=0) and never
drains, blocking the dispatch FIFO → `rename_to_iew.rdy()` permanently
False → rename stuck in Unblocking → TIMEOUT at 5000 cy. Store-path
specific (sh/sb/sw); sd fails separately (DEFECT B). Leading hypothesis:
DEFECT A — `mem_iq_cl.py` `paired_idx` STA→STD wakeup (linkage ~1182/1185,
reset-to-(-1) on squash/realloc ~351, propagation firing ~1243/1342/1428).
NOT in fenced sq_store_cl / lsq_parent_cl.

Context: 6 files **staged but NOT committed** (Fix B + Fix C + phys-reg /
duplicate-ckpt assertions, +283/−95) — verified on canonical: Rename 84/84,
FUPool 51/51, ROB 59/59 PASS; add/jal/bne/lw PASS; sh no longer
assertion-crashes (duplicate resolved) but TIMEOUTs. Handover:
`docs/handover.md`.

Next step: dispatch analyzer for IQ deadlock → grill gate → implementer →
verify → merge + commit.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Use `run_all_rv64ui_p.sh`
(subprocess per test). Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

### Full rv64ui-p regression (canonical, PYMTL3_SEED=0, max-cycles=5000)

**42 PASS / 4 TIMEOUT / 1 FAIL** (2026-08-04 baseline; Fix B+C re-verified
add/jal/bne/lw + sh on 2026-08-05):

| Test | Status | Cycles | Notes |
|------|--------|--------|-------|
| rv64ui-p-add | PASS | 2016 | |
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
| rv64ui-p-lb | PASS | 1172 | |
| rv64ui-p-lbu | PASS | 1172 | |
| rv64ui-p-lh | PASS | 1198 | |
| rv64ui-p-lhu | PASS | 1173 | |
| rv64ui-p-lw | PASS | 1185 | |
| rv64ui-p-lwu | PASS | 1294 | |
| rv64ui-p-ld | PASS | 1572 | |
| rv64ui-p-sb | TIMEOUT | 5000 | store-path (DEFECT A family) |
| rv64ui-p-sh | TIMEOUT | 5000 | (was assertion crash; Fix C resolved duplicate-ckpt) IQ deadlock — current focus |
| rv64ui-p-sw | TIMEOUT | 5000 | store-path |
| rv64ui-p-sd | FAIL | 513 | exit=5; DEFECT B (store sn=1912 wrong base) |
| rv64ui-p-fence_i | TIMEOUT | 5000 | known FENCE.i-flush race |

### Block-level unit tests (validated 2026-08-04, PYMTL3_SEED=0)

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
| IEW | 111/111 | incl. violation push test |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | +violation_signal (2 paths) |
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
| StoreSet | 19/19 | |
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
invariant holds. NOTE: the older "store failures are NOT from IQ wakeup"
claim predates Fix C (2026-08-05) — re-verification pending; DEFECT A
(`paired_idx` wakeup) is again the leading hypothesis for the sh deadlock.

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

## Open Issues / TODOs

- **[INCOMPLETE] 2026-08-05:** 6 files staged (Fix B + Fix C + phys-reg /
  duplicate-ckpt assertions, +283/−95) — NOT committed. Commit after IQ
  deadlock resolution.

- **HIGH — IQ deadlock after squash (rv64ui-p-sh TIMEOUT):** cluster 0 full
  (free=0), never drains → dispatch FIFO blocked → deadlock; store-path
  specific. Leading hypothesis: DEFECT A — `mem_iq_cl.py` `paired_idx`
  STA→STD wakeup (linkage 1182/1185, reset 351, propagation 1243/1342/1428).
  NOT in fenced sq_store_cl / lsq_parent_cl. Workflow: analyzer → grill
  gate → implementer → verify → merge. Handover: `docs/handover.md`.

- **HIGH — DEFECT B instrumentation (rv64ui-p-sd), text-only ticket, needs
  owner:** `docs/reviews/sw-trap-semantics-residual.md` §8 — five
  debug-gate widenings (read_operand_base_cl.py:219, rename_cl.py:1842/873,
  free_list_cl.py:351/424) to log store sn=1912/preg 227. All five touch
  fenced files — apply + run by an UN-FENCED owner. Repro:
  `BGE_DEBUG=1 PYMTL3_SCHED_PERM_SEED=0` rv64ui-p-sd, seed 0, ~1405cy.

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
  `docs/reviews/sw-trap-semantics-residual.md` (§8 = DEFECT B ticket).
- Handover: `docs/handover.md` (rewritten 2026-08-05).
- Skill: `pyo3-debug`. Runner: `src/cpu/pyo3/run_pending_var_check.py`.
