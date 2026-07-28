# PyO3 CL Model - Project Status

Last updated: 2026-07-28 (session: bge fix — PB free-list corruption + ic_squash fan-out)

## Current Focus

**Fix rv64ui-p-bge (2026-07-28).** Two independent root causes found
and fixed; verification run pending.

### Root cause 1 — Preload buffer free list corruption

`rv64ui-p-bge` tohost=8 was NOT a branch condition compute bug. The
BGE instruction itself evaluated correctly. The first bug was a
**silent instruction drop** in the Decode preload buffer free list.

In `decode_cl.py` `_pb_alloc_index` / inline PB alloc in `up_decode`
(@update_ff): when allocating the **last** slot, `free_head` correctly
becomes `0` (empty) but `free_tail` is **NOT** reset → stays at a stale
value. When slots are later freed via `_pb_free_index`, the freed slot
is appended via `free_next[stale_tail]`, but `free_head` stays `0`, so
**freed slots become unreachable**. Subsequent `_pb_push_tail` calls
silently fail (capacity check sees `free_head==0` as "full"), causing
fetched instructions to be dropped on the floor.

### Symptom in bge test_9 (`bge ra(-1), sp(1)`, should NOT be taken)

```
0x80000278: bge  ra,sp,0x80000280  # NOT taken → fall to 0x8000027c
0x8000027c: bne  zero,gp,0x80000284 # TAKEN → skip fail branch
0x80000280: bne  zero,gp,fail      # should be SKIPPED
0x80000284: bge  ra,sp,0x80000280  # NOT taken → test_10
```

Trace showed seq=1102 (the BNE at 0x8000027c) was fetched and pushed
to PB, but never popped — silently dropped due to stale `free_tail=16`
while `free_head=0`. Execution fell through to 0x80000280 (the fail
branch), which then jumped to `fail` handler → tohost=8.

### Fix 1 — Reset free_tail when free list empties

Reset `free_tail = 0` whenever `free_head` becomes `0` during allocation,
in 5 places (same pattern bug):
- `decode_cl.py` `_pb_alloc_index` (L694)
- `decode_cl.py` inline PB alloc in `@update_ff` (L2047)
- `decode_cl.py` `_dr_alloc_index` (L860)
- `decode_cl.py` inline DR alloc in `@update_ff` (L2178)
- `fetch_cl.py` `_fq_alloc_index` (L1168)

### Root cause 2 — Wrong-path branch escape via squash propagation gaps

A second, independent class of bugs allowed wrong-path conditional
branches to fire stale mispredicts before `ic_squash` reached them.
Investigation of earlier BGE traces (seq=520 issues before seq=496's
squash propagates; seq=517 BGE mispredicts to fail handler) revealed
multiple gaps in the squash fan-out:

1. **Branch serialization too weak** — younger CondBranch could issue
   before older CondBranch's mispredict propagated back to the IQ
   (2+ cycle latency: WB → iew_to_commit → backward_ctrl → up_control
   → ic_squash → IQ pending_squash).
2. **ReadOperand buffer not squashed** — in-transit instructions in
   `state_fromiq`/`pending_fromiq` (issued by IQ BEFORE the squash,
   with `squashed=False`) escaped to FUPool and fired mispredicts.
3. **Per-entry IQ squash flag missing** — late-arriving wrong-path
   entries (from rename/decode, not in IQ at squash time) had seqnum
   > max_sn and escaped the dynamic boundary check at issue time.
4. **WriteBack completion ordering** — `up_process` iterated
   `state_completion_buf` by slot index, not seqnum, so a younger
   wrong-path branch in a lower slot could fire its mispredict before
   an older correct-path branch.
5. **FUPool bundle reuse** — bundles in `pending_compute_*` are
   reused via swap; a stale `branch_mispredict=True` from a previous
   branch persisted across reuse, triggering false mispredicts in WB.
6. **FU pipeline squash missing** — `state_pipeline_*[fu][stage]`
   shift-register entries were not marked squashed, so an older branch
   in the shift register reached `state_complete_*` with
   `squashed=False` and fired a stale mispredict at the next tick.

### Fix 2 — ic_squash fan-out + sticky IQ flags + WB pre-scan

Six fixes applied across 9 files:

1. `branch_iq_cl.py`: Enable `cfg_serialize_branches=True`. Removed
   the "older branch j has already issued" exemption — younger
   CondBranches must wait until older CondBranches are FULLY
   DEALLOCATED (entry becomes invalid).
2. `iew_cl.py`: Fan out `ic_squash` to all ReadOperand clusters
   (`ro_int/float/branch/vector/mem`) and add cross-component U<U
   constraints (Trap #3 pattern):
   - `U(up_control) < U(write_back.up_process)`
   - `U(up_control) < U(ro_*.up_process)`
   - `U(up_control) < U(iq.*.up_process)`
3. `read_operand_base_cl.py`: Add `ic_squash` CalleeIfcCL method to
   mark `state_fromiq`/`pending_fromiq` instructions younger than the
   squash boundary as `squashed=True`. Local `M<U` constraint added.
4. `int_iq_cl.py` + `mem_iq_cl.py`: Add sticky per-entry `"squashed"`
   flag:
   - Set at INSERT time if seqnum > effective boundary (catches
     late-arriving wrong-path entries that escape max_sn).
   - Set at `ic_squash` time for EXISTING entries with seqnum > boundary.
   - Checked FIRST at issue time, before the dynamic boundary check.
   - Uses effective boundary (`pending_squash` if set, else
     `state_squash_boundary`) to close the 1-cycle race between
     `ic_squash` and `@update_ff` commit.
   - Recovery-path entries are NOT marked thanks to the max_sn upper
     bound.
5. `write_back_cl.py`:
   - Pre-scan `state_completion_buf` for the oldest mispredict and mark
     all younger completions as squashed BEFORE the main loop processes
     them.
   - Mark bundles in `pending_completion_inserts` as squashed if
     `ic_squash` fired THIS cycle (`pending_squash_boundary > 0`).
   - `ic_squash` method also marks existing `state_completion_buf`
     bundles with seqnum > boundary as `squashed=True`.
6. `fu_pool_cl.py`:
   - Clear `branch_mispredict=False` explicitly for non-branch
     instructions (bundle reuse via swap left stale True values).
   - FU pipeline squash: mark `state_pipeline_*[fu][stage]` entries
     younger than the squash seqnum as `squashed=True`.

### Debug tracing (temp, env-gated)

The fix commit also includes `BGE_DEBUG`/`BGE_DBG` env-gated debug
tracing to aid future branch resolution debugging. These are
no-ops when the env vars are unset. Tracing added in:
- `bac_cl.py` — FTQ entries around problematic PC range
- `commit_cl.py` — committed PC tracking (`get_bc_committed_pc(tid)`)
- `fu_pool_cl.py` — FU entry/exit, branch resolution, ic_squash
- `decode_cl.py` — PB push/pop/flush, DEC_POP, DEC_MISPRED
- `fetch_cl.py` — fetch queue drain

These should be removed once branch resolution bugs are fully
verified and stable, or kept behind env gates if deemed useful for
future debugging.

### Verification status

**PENDING** — `run_bge_quick.py` was created to verify exit_code=1 (PASS).
Context was compressed before the run completed. Re-run needed:

```
$env:PYTHONHASHSEED="0"; $env:PYMTL3_SEED="0"; python run_bge_quick.py
```

If bge passes, also re-run regressions: `beq`, `bltu`, `blt` (these
were TIMEOUT/FAIL in the 2026-07-27 baseline and may now pass).

### Hypothesis for other tests

The same two root causes likely affected other branch tests:
- PB free-list corruption: `beq`/`bltu`/`blt` TIMEOUT (any test
  exercising PB/DR free list to exhaustion hits the silent drop).
- ic_squash fan-out gaps: any test with back-to-back conditional
  branches where the older branch mispredicts (the wrong-path younger
  branch escapes squash and fires a stale redirect).

Re-run the full rv64ui-p suite after confirming bge.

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

### HIGH — Branch resolution bugs (bge, beq, bltu, blt) — PARTIALLY FIXED 2026-07-28

Root cause for `bge` identified: preload buffer free list corruption in
`decode_cl.py` (see Current Focus above). Fix applied but NOT yet
verified by test run. The same corruption likely explains the
`beq`/`bltu`/`blt` TIMEOUTs — any test exercising PB/DR free list to
exhaustion would hit the silent instruction drop.

Pre-fix status (2026-07-27 baseline):
- `rv64ui-p-bge` FAIL tohost=8 — silent BNE drop in test_9
- `rv64ui-p-beq` TIMEOUT — branch-equal path deadlocks
- `rv64ui-p-bltu` TIMEOUT — branch-less-than-unsigned deadlocks
- `rv64ui-p-blt` TIMEOUT/FAIL — branch-less-than + nondeterminism

Other branches PASS (`bne`, `bgeu`, `jal`) — they didn't exercise the
free list to exhaustion.

Post-fix verification: re-run bge, beq, bltu, blt, then full rv64ui-p suite.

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

### LOW — PendingVarCheckPass false positives (6 remaining)

PendingVarCheckPass now reports only 6 violations (down from 34), all on
`LQCoreCL.set_pending_producers` writing `state_lq` directly. This is the
INTENTIONAL direct-write pattern (ADR 0033: same-tick visibility required,
same as `SQStoreCL.set_dependent_by_seq` and `store_complete`). The pass
flags them as `cl_discipline` violations, but they are by-design direct
writes with a 24-waiver set already applied for the analogous cases.

The pass still cannot match user-declared M-constraints in sub-components
(GenDAGPass propagates `M(s.x) < U(up_y)` to `U(caller_block) < U(up_y)`,
but the pass can't reverse the propagation). All M<M/M<U violations from
this limitation are now gone (constraint additions + the direct-write
pattern eliminated the rest).

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule commit `23ec3ea5` misattributes the reader host. Same-host
violations are reported with `[reader host: ReadOperandFloatCL]` (a
different component that inherits `up_process`). Count unaffected (6/6),
only host attribution is wrong. Needs a fix in the pymtl3 submodule, not
the o3 model. Low impact now that the violation count is so low.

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
