# PyO3 CL Model - Project Status

Last updated: 2026-07-28 (session: fix IQ wakeup race + FUPool ic_squash max_seqnum gate)

## Current Focus

**rv64ui-p-bge deadlock root-caused and partially fixed (2026-07-28).** Two
bugs identified via Spike gold trace diff + Branch IQ state tracing:

1. **IQ wakeup race** (`int_iq_cl.py`, `mem_iq_cl.py`): `fu_real_complete`/
   `fu_early_complete` captured `consumer_mask` from committed `state_*`
   state, missing same-cycle `add_consumer` calls (buffered in
   `pending_add_consumers`). When a producer completed in the same
   @update_once cycle that dispatch set a dependency on it, the wakeup
   broadcast missed the new consumer's bit → `pending_src_count` stuck at 1
   → branch serialization blocked all younger CondBranches → deadlock.
   Fix: scan `pending_add_consumers` in `fu_real_complete`/`fu_early_complete`
   to include same-cycle consumer bits. Added `M(add_consumer) < M(fu_*)`
   constraints.

2. **FUPool ic_squash recovery-path squash** (`fu_pool_cl.py`):
   `_ic_squash_method` marked ALL in-flight bundles with `seqnum > boundary`
   as squashed, without checking `max_seqnum`. A delayed ic_squash (mispredict
   signal path takes 1+ cycles) incorrectly squashed recovery-path bundles
   that entered FUPool during the delay. Fix: pass `max_seqnum` from IEW to
   FUPool's ic_squash; only squash bundles with `boundary < seqnum <=
   max_seqnum`.

**Result:** `rv64ui-p-bge` now PASSES with PYMTL3_SEED=1/42/99999 (was 0/5
seeds). Seed 0 and 1337 still timeout due to remaining `SimpleSchedulePass`
nondeterminism. Block tests: 136 IQ + 51 FUPool + 111 IEW + 265 LSQParent all
PASS. PendingVarCheckPass: 0 violations.

**Next:** Run full rv64ui-p suite regression. Address seed-0/1337 timeout
(likely another scheduling-order-dependent deadlock path).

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
| rv64ui-p-bge | PASS | PASS with SEED=1/42/99999; TIMEOUT with SEED=0/1337 (nondeterminism) |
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
| LSQParent | 265/265 PASS | +3 tests adjusted for 1-cycle @update_ff commit delay |

Constraint checker:

| Tool | Status | Notes |
|------|--------|-------|
| PendingVarCheckPass | 0 violations | Was 6; final fix in `LQCoreCL.set_pending_producers` + `lsq_parent_cl.py` + 3 LSQParent tests |

## Recent Changes

Moved to [session_log.md](session_log.md). For the latest session entries,
see the top of that file (reverse chronological order: dispatch-loss fix,
RISC-V ISA semantics, LSQ constraint cycles, CL checker R15 fix, etc.).

## Open Issues / TODOs

### HIGH — SimpleSchedulePass run-to-run nondeterminism

`SimpleSchedulePass` uses `random.shuffle(Q)` to order unconstrained
`@update_once` blocks. Same test+seed produces different PASS/TIMEOUT
outcomes across runs (e.g., `add/addw/subw/sll/srli/jal/bgeu` all PASS in
some runs, TIMEOUT in others with identical code+seeds).

The `M(s.ic_squash) < U(up_fire_completions)` constraint added to FUPool
fixed the `andi`-specific symptom (andi now PASSes consistently), but the
broader nondeterminism persists: many tests flake between PASS and TIMEOUT.

Fix options:
(a) Patch `SimpleSchedulePass` to use fixed iteration order (e.g., sorted
    by block name) instead of `random.shuffle`. Cleanest fix.
(b) Audit all remaining same-host M<U gaps via PendingVarCheckPass and
    add constraints until the schedule is fully determined. Largest
    effort but matches the "constraints, not luck" design philosophy.

### HIGH — Store path deadlock (sb/sh/sw/sd)

All store tests TIMEOUT. The store execution path
(`execute_store_addr` → DTLB → `set_phys_addr` → `up_once_store_translated`
→ `up_once_waiting_data_to_executed` → `up_once_store_execute_resp`)
deadlocks somewhere. `fence_i` also TIMEOUTs (depends on stores).

Needs pipeline trace to find where stores stall — likely a missing
wakeup, an LSQ completion that never fires, or a WriteBack drain that
never observes the store completion.

### HIGH - Branch resolution bugs (bge, beq, bltu, blt) - PARTIALLY FIXED 2026-07-28

Root cause for `bge` deadlock identified and fixed: IQ wakeup race
(`fu_real_complete` missed same-cycle `add_consumer` calls) + FUPool
`ic_squash` missing `max_seqnum` gate (recovery-path bundles incorrectly
squashed). See Current Focus for details.

`rv64ui-p-bge` now PASSES with SEED=1/42/99999. Still TIMEOUT with
SEED=0/1337 due to `SimpleSchedulePass` nondeterminism.

Pre-fix status (2026-07-27 baseline):
- `rv64ui-p-bge` FAIL tohost=8 - silent BNE drop in test_9
- `rv64ui-p-beq` TIMEOUT - branch-equal path deadlocks
- `rv64ui-p-bltu` TIMEOUT - branch-less-than-unsigned deadlocks
- `rv64ui-p-blt` TIMEOUT/FAIL - branch-less-than + nondeterminism

Post-fix: re-run beq, bltu, blt, then full rv64ui-p suite.

### MEDIUM — jalr target computation

`rv64ui-p-jalr` FAIL tohost=5 (or TIMEOUT). Target computation or
link-register writeback is wrong. Passes in some runs (nondeterminism),
so may share root cause with the SimpleSchedulePass issue above.

### MEDIUM — Remaining load path gaps (lh, lwu, ld)

After the dispatch-loss fix, `lb/lbu/lhu/lw` PASS. Still failing:
- `rv64ui-p-lwu` FAIL tohost=25 — load word unsigned.
- `rv64ui-p-lh` TIMEOUT — load half (nondeterministic, dispatch-loss
  fix should apply; needs re-verification).
- `rv64ui-p-ld` TIMEOUT — load double.

Likely sign-extension or size-decode bugs. Check `_extract_is_signed`
and `_extract_mem_size` in decode_cl.py against the specific opcodes.

### MEDIUM — sltiu comparison bug

`rv64ui-p-sltiu` FAIL tohost=13. Immediate SLT unsigned comparison
returns wrong result. Likely a sign/zero-extension of the 12-bit
immediate before the unsigned comparison.

### LOW — PendingVarCheckPass false positives (0 remaining)

PendingVarCheckPass now reports **0 violations**. The previous 6 were on
`LQCoreCL.set_pending_producers` writing `state_lq` directly; they were
fixed by converting the method to the standard `pending_*` → `@update_ff`
commit pattern (2026-07-28). The 1-cycle deferral is safe because a newly
inserted load cannot reach `up_once_load_translated` until DTLB translation
completes (>= 1 cycle). Three LSQParent tests were adjusted for the extra
@update_ff commit tick.

The pass still cannot match user-declared M-constraints in sub-components
(GenDAGPass propagates `M(s.x) < U(up_y)` to `U(caller_block) < U(up_y)`,
but the pass can't reverse the propagation). Any future violations should
be treated as real until proven otherwise.

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule commit `23ec3ea5` misattributes the reader host for some
same-host violations. This only affects reporting text, not the violation
count. Needs a fix in the pymtl3 submodule, not the o3 model. Low impact
now that the violation count is 0.

### LOW — FENCE / No_OpClass spec compliance

The dispatch-loss fix (2026-07-27) normalized `No_OpClass` routing: it now
correctly targets IntIQ via `_cap_cluster_id` and the dispatch-loss
safety net prevents silent drops. The remaining spec violation: FUPool
spec says IQ should detect `No_OpClass` and skip FU allocation, but
current code routes NoOp through Int IQ (works, but not spec-compliant).
FENCE has `IsNonSpeculative=False` (ISA definition missing the flag).
No test failures from this. Fix when spec compliance is needed.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
- Skill: `pyo3-debug` (Traps #13–#16 cover constraint cycles and
  PendingVarCheckPass workflow).
- Runner: `src/cpu/pyo3/run_pending_var_check.py` — constructs the O3
  model and runs the PendingVarCheckPass with debug logging.
