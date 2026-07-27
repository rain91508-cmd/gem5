# PyO3 CL Model - Project Status

Last updated: 2026-07-27 (session: dispatch-loss fix in DispatchCL — lb/lbu/lhu/lw now PASS)

## Current Focus

**Dispatch-loss bug fix (2026-07-27).** Instructions with `op_class =
No_OpClass` (cluster_id = -1) and `IntAluOp` (cluster_id = 0) share the
same physical IntIQ, but the per-cluster capacity check in
`DispatchCL.up_process` used the raw `cluster_id` as the batch-slot
tracker key. This caused the capacity check to undercount (two separate
keys, -1 and 0, for the same IQ) and `iq_dispatch` to return -1, popping
the instruction from the FIFO and inserting it into the LSQ without ever
reaching the IQ — a silent dispatch-loss that deadlocks the ROB.

Fix in [dispatch_cl.py](../pymtl3/o3/dispatch_cl.py):
1. Normalize `cluster_id` for capacity tracking: `_cap_cluster_id =
   cluster_id if cluster_id >= 0 else P.Cluster_Int` (NoOp routes to
   IntIQ, same as IntAluOp).
2. Defensive safety net: if `iq_dispatch` still returns -1, un-pop the
   instruction (`s.pending_fifo_pops[tid] -= 1`) and block the thread
   so it retries next cycle.

Result: load path now progresses — `lb/lbu/lhu/lw` PASS (previously
deadlocked at `tohost=5/7`). Confirmed seq=1741 ROB deadlock resolved.

**Prior focus — RISC-V ISA instruction semantic fixes.** Three categories
of bugs found and fixed in the generated ISA code
(`pymtl3/pyisa/out/riscv/isa_header.py`), the ISA source
(`pymtl3/pyisa/riscv/isa/decoder.isa`), and the runtime helper
(`pymtl3/pyisa/riscv/runtime.py`):

1. **W-suffix instructions (addw/subw/mulw/sllw/srlw):** Missing 32-bit
   truncation + sign-extension. Fixed by adding explicit `sext(..., 32)`.
   Also fixed `srlw` to mask Rs1 to 32 bits before logical shift.
2. **`rvSelect` rv_type mismatch:** `MachInstWrapper.rv_type` defaults to
   64, but `rvSelect` only accepted `rv_type == 1` as RV64. This caused
   all `rvSelect` calls in `compute()` (which uses `self.machInst.rv_type`)
   to return the RV32 value — limiting shift amounts to 5 bits instead
   of 6 for RV64. Fixed `rvSelect` to accept both 1 and 64 as RV64.
3. **`srli` logical right shift bug:** `Rd = rvSext(Rs1 >> imm)` performs
   arithmetic shift (Python `>>` preserves sign for negative ints). Fixed
   to mask Rs1 to unsigned 64-bit before shifting: `rvSext((Rs1 & 0xFFFFFFFFFFFFFFFF) >> imm)`.
   Also fixed `csrrwi` (replaced undefined `CSRIMMrvSext` with `bits(self.machInst, 19, 15)`).

Test runner improved: `run_all_rv64ui_p.sh` spawns a separate Python
process per test to avoid PyMTL3 state leakage (which caused spurious
hangs when tests shared one process).

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) — sharing one process causes state leakage and spurious failures.
Use `run_all_rv64ui_p.sh` (spawns a subprocess per test).

Full rv64ui-p suite run 2026-07-27 (post dispatch-loss fix) with
PYMTL3_SEED=0, PYTHONHASHSEED=0, each test in a separate process
(44 tests, 60s timeout each):

### PASS (22)

| Test | Notes |
|------|-------|
| rv64ui-p-addi | |
| rv64ui-p-addiw | W-suffix fix (sext 32) |
| rv64ui-p-sub | |
| rv64ui-p-and | |
| rv64ui-p-andi | |
| rv64ui-p-or | |
| rv64ui-p-ori | |
| rv64ui-p-xor | |
| rv64ui-p-xori | |
| rv64ui-p-slt | |
| rv64ui-p-slti | |
| rv64ui-p-srl | |
| rv64ui-p-sra | |
| rv64ui-p-srai | |
| rv64ui-p-sraw | W-suffix fix (sext 32) |
| rv64ui-p-lui | |
| rv64ui-p-auipc | |
| rv64ui-p-bne | |
| rv64ui-p-lb | **NEW PASS** — dispatch-loss fix unblocked load path |
| rv64ui-p-lbu | **NEW PASS** — dispatch-loss fix |
| rv64ui-p-lhu | **NEW PASS** — dispatch-loss fix (was tohost=5) |
| rv64ui-p-lw | **NEW PASS** — dispatch-loss fix (was tohost=7) |

### FAIL (3)

| Test | tohost | Notes |
|------|--------|-------|
| rv64ui-p-sltiu | 13 | Immediate SLT unsigned — comparison bug |
| rv64ui-p-bge | 8 | Branch greater-or-equal — branch resolution bug |
| rv64ui-p-lwu | 25 | Load word unsigned — partial progress past dispatch-loss |

### TIMEOUT (22)

| Test | Notes |
|------|-------|
| rv64ui-p-add | Nondeterministic — passes in other runs (7s) |
| rv64ui-p-addw | Nondeterministic — passes in other runs (10s) |
| rv64ui-p-subw | Nondeterministic — passes in other runs (7s) |
| rv64ui-p-sltu | Nondeterministic — passes in other runs (7s) |
| rv64ui-p-sll | Nondeterministic — passes in other runs (11s) |
| rv64ui-p-slli | Nondeterministic — passes in other runs (5s) |
| rv64ui-p-sllw | Nondeterministic — passes in other runs (11s) |
| rv64ui-p-srli | Nondeterministic — passes in other runs (5s) |
| rv64ui-p-srlw | Nondeterministic — passes in other runs (8s) |
| rv64ui-p-beq | Branch path deadlock |
| rv64ui-p-bgeu | Nondeterministic — passes in other runs (3s) |
| rv64ui-p-blt | Branch resolution bug + nondeterminism |
| rv64ui-p-bltu | Branch path deadlock |
| rv64ui-p-jal | Nondeterministic — passes in other runs (2s) |
| rv64ui-p-jalr | Target computation bug + nondeterminism |
| rv64ui-p-lh | Nondeterministic — dispatch-loss fix should apply |
| rv64ui-p-ld | Load double — needs investigation |
| rv64ui-p-sb | Store path deadlock |
| rv64ui-p-sh | Store path deadlock |
| rv64ui-p-sw | Store path deadlock |
| rv64ui-p-sd | Store path deadlock |
| rv64ui-p-fence_i | Depends on store path |

**Nondeterminism note:** Many TIMEOUTs above are NOT hard failures —
`add/addw/subw/sltu/sll/slli/sllw/srli/srlw/bgeu/jal` all PASS in other
runs with the same code+seeds. This is the known `SimpleSchedulePass`
`random.shuffle` nondeterminism issue (see Open Issues). The previous
run (pre-dispatch-fix, 2026-07-27) had 24 PASS / 12 FAIL / 11 TIMEOUT;
the dispatch-loss fix converted load FAILs to PASSes but the run-to-run
variance shifted which tests hit the TIMEOUT bucket.

### Other tests

| Test | Status | Notes |
|------|--------|-------|
| test_riscv_tests_smoke_add | PASS | |
| test_double_beq_lifo_invalidation | PASS individually; FAIL in TestIntegrationCheckpointRestore suite (state leakage) | Pre-existing, not from LSQ fixes. |
| test_jal_then_beq_uses_correct_checkpoint | PASS individually; FAIL in suite (state leakage) | |
| TestIntegrationCheckpointRestore (5) | 5/5 PASS individually; 3/5 as a group (state leakage) | |
| rename_map unit tests | 27/27 PASS | incl. LIFO invalidation + CAM lookup |

Block-level unit tests (verified 2026-07-23 against HEAD):

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 51/51 PASS | incl. ADR0033 squash tests |
| FTQ | 82/82 PASS | |
| Rename | 34/34 PASS | |
| Dispatch | 26/26 PASS | |
| IQ | 136/136 PASS | incl. adr0033 |
| IEW | 111/111 PASS | 6 CSR-wiring failures FIXED 2026-07-23. |
| RenameMap | 27/27 PASS | |
| LQCore | 117/117 PASS | incl. ADR0033 L1/L2 shift reg tests |
| SQStore | 116/116 PASS | (was 119 — 3 dead `store_execute` tests removed) |
| LSQParent | 265/265 PASS | `test_e2e_tlbi_full_flow` FIXED 2026-07-26 (stale-mark direct-write) |

## Recent Changes

Moved to [session_log.md](session_log.md). For the latest session entries,
see the top of that file (reverse chronological order: dispatch-loss fix,
RISC-V ISA semantics, LSQ constraint cycles, CL checker R15 fix, etc.).

## Open Issues / TODOs

### RESOLVED — LSQ constraint cycles (2026-07-26)

All three LSQ constraint cycles are RESOLVED. See pyo3-debug skill Trap #17
for the three patterns used:

- **Cycle A (LQ insert/set_phys_addr):** RESOLVED via A1 — split
  `LQCoreCL.up_process` into ordered phases (insert processing before
  violation/continuation), added `force_complete` CalleeIfcCL for parent's
  squashed/predicated LDA paths.
- **Cycle B (LQ violation_check):** RESOLVED via B1+B3 — split
  `up_process` (B1) + symmetric parent-child ordering for SQStoreCL (B3).
- **Cycle C (SQ forward_query):** RESOLVED via C10 — moved dependency
  tracking from SQ `dependents` bitvector (R15 violation) to LQ
  `waiting_sq_idx` field. C1 bounds per-cycle broadcasts to `cfg_load_ports`.

Pre-existing NOTE comments in `lq_core_cl.py` and `sq_store_cl.py` about
"intentional omission" are now STALE — the constraints have been added.

### HIGH — rv64ui-p-andi scheduling nondeterminism [PARTIAL FIX]

FUPool had NO `add_constraints`. `ic_squash` CalleeIfcCL modifies
`state_complete_*` bundles read by `up_fire_completions` (@update_once).
Without `M<U`, `SimpleSchedulePass` (`random.shuffle`) can order them
differently per run → `sb_setReg` fires for squashed instructions →
corrupted scoreboard → wrong results / deadlocks.

Fix applied: `M(s.ic_squash) < U(up_fire_completions)` in FUPool.
Correct but NOT sufficient — test still fails with `tohost=14` (test_7)
even under `random.seed(42)`. The `andi` instruction itself produces the
correct result (0x700); failure is after a branch mispredict.

Debugging is hard: any code change (even print statements) changes the
`@update_once` block count/IDs → `random.shuffle` ordering → behavior.

Next steps:
- Audit DONE via PendingVarCheckPass (see Open Issues below for pass
  limitations). Same-host M<U constraints added.
- Consider patching `SimpleSchedulePass` to use fixed iteration order
  instead of `random.shuffle` (e.g., sorted by block name).

### HIGH — PendingVarCheckPass can't see sub-component M-constraints

All 34/34 remaining violations are false positives because the pass can't
match user-declared M-constraints in sub-components. Verified 2026-07-25:

- `_dsl.all_M_constraints` has 2659 entries (all user-declared M-pairs).
- `_dag.all_constraints` has 163 entries (propagated U<U form).
- `_dag.top_level_callee_constraints` has only 1 entry (constraints where
  BOTH methods are top-level CalleeIfcCL ports on `O3CoreCL`).
- CallerIfcCL resolution is DISABLED
  ([PendingVarCheckPass.py:491-499](../../../../pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py#L491-L499))
  to avoid ISA simulation side effects.

Result: when a sub-component declares `M(s.fu_complete) < M(s.drain_complete)`,
GenDAGPass correctly propagates it to `U(up_fire_completions) < U(up_check_drained)`,
but the pass can't match this back to `(fu_complete, drain_complete)`.

Fix options:
(a) Enable CallerIfcCL resolution safely.
(b) Have the pass directly consult `_dsl.all_M_constraints` (the
    user-declared set) when checking M<M and M<U pairs, matching on
    `(method_func, method_func)` identity.

### MEDIUM — rv64ui-p-* coverage expansion

Only 5 tests verified individually. Blocked on rv64ui-p-andi fix.

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule commit `23ec3ea5` misattributes the reader host. Same-host
violations (BTBCL, DTLBProbeCL, GshareCL, RASCL, StorageManagerCL, etc.
reading their own `_pending_*` vars) are reported with `[reader host:
ReadOperandFloatCL]` (a different component that inherits `up_process`).
This hides real same-host violations. Count unaffected (34/34), only host
attribution is wrong. Needs a fix in the pymtl3 submodule, not the o3 model.

### LOW — FENCE / No_OpClass spec violations

FENCE has `IsNonSpeculative=False` (ISA definition missing the flag). FUPool
spec says IQ should detect `No_OpClass` and skip FU allocation, but current
code routes to Int IQ. No test failures (FENCE works through the Int IQ
path) but spec is violated. Fix when spec compliance is needed.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
- Skill: `pyo3-debug` (Traps #13–#16 cover constraint cycles and
  PendingVarCheckPass workflow).
- Runner: `src/cpu/pyo3/run_pending_var_check.py` — constructs the O3
  model and runs the PendingVarCheckPass with debug logging.
