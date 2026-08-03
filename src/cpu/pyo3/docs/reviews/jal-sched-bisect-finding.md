# rv64ui-p-jal Schedule Bisection Finding (2026-08-03)

## TL;DR

`rv64ui-p-jal` deadlocks under certain update-block schedules, but the deadlock
is a **FUNCTIONAL bug** (a branch/FENCE.I redirect loop at PC 0x800001e8),
**not a missing-constraint bug**. Per-schedule-seed bisection (SCHED_BISECT
methodology) produces minimal `U<U` constraint sets that each fix one failing
seed while *breaking* previously-passing seeds — the classic signature called
out in `project_memory.md`:

> "A pairwise U<U schedule constraint that fixes one seed but breaks others is
> a strong signal the bug is FUNCTIONAL, not a missing constraint. When a
> constraint fix trades one regression for another, stop chasing constraints
> and look for a functional bug that the schedule is merely exposing."

**No constraint patch is merged.** The jal deadlock is opened as a functional
investigation ticket (see §"Functional characterization" below).

## Scope note: lbu and or do NOT reproduce

The session handoff listed "jal, lbu, or" as the 3 failing tests. Direct
reproduction sweeps show only **jal** fails:

| test | canonical seeds 0–15 | fresh-isa seeds 0–8 | verdict |
|------|----------------------|---------------------|---------|
| rv64ui-p-jal | TIMEOUT on 3, 6, 7, 9 | TIMEOUT on 3, 6, 7 | **real, reproduces** |
| rv64ui-p-lbu | 16/16 PASS | 9/9 PASS | does NOT reproduce |
| rv64ui-p-or  | 16/16 PASS | 9/9 PASS | does NOT reproduce |

(`PYMTL3_SCHED_PERM_SEED` swept 0–15 on canonical and 0–8 on the fresh-isa
copy `sa-fresh-pymtl3`; max-cycles 5000, 60s timeout per run.)

The sub-agent patches in `sa-or-pymtl3/o3/write_back_cl.py` (6 ×
`M(ic_squash) < M(bypass_query*)`) and `sa-lbu-pymtl3/o3/o3_core_cl.py` (5 ×
`U(up_fire_completions) < U(<iq>.up_process)`) address failures that do not
reproduce under any schedule seed. They are **NOT merged**. The or-patch
comment itself concedes incompleteness ("remaining schedule-sensitive failures
… left for a future functional fix"). Both patches remain in their `sa-*`
copies for reference if a future reproduction surfaces.

## jal bisection evidence

Reproduced on canonical `pymtl3/o3/` (the fix target). `PYMTL3_SCHED_PERM_SEED`
is the correct knob — it is read by
`pymtl3_submodule/pymtl3/passes/sim/DynamicSchedulePass.py:96` and forces a
reproducible per-seed schedule permutation.

- **Failing seeds:** 3, 6, 7, 9 (TIMEOUT, max-cycles 5000)
- **Passing seeds:** 0, 1, 2, 4, 5, 8

### Step 2 — host-qualified schedule dumps

`tools/sched_bisect/dump_sched_hq.py` dumped 10 schedules (94 blocks each,
unique HQHASH per seed) to `/tmp/jal_hq/sched_{0..9}.txt`.

### Step 3 — candidate pairs per failing seed

`compute_candidates.py` (failing order reversed vs passing consensus
0,1,2,4,5,8):

| failing seed | candidates | minimal set (greedy_min) |
|--------------|-----------:|--------------------------|
| 3            | 100        | `int_iq::up_fu_early_complete < iew::up_aggregate_bc` |
| 6            | 103        | **full candidate set did NOT pass** (deeper) |
| 7            |  43        | `branch_iq::up_sre_decrement < lsq::up_bc_contribute` |
| 9            |  90        | `int_iq::up_fu_early_complete < bac.bpu.cpred.chkpt::up_process` |

11 pairs are common to all 4 failing seeds; the dominant cluster is
`frontend.bac::up_tick` / `frontend.fetch::up_dispatch` ordering vs
control/IEW/BPU consumers — i.e. the jump/branch-redirect path jal exercises.

### Step 4/5 — the constraints trade seeds (functional signature)

Each minimal constraint fixes its target seed but **breaks previously-passing
seeds** when applied alone across all 10 seeds (`bisect_run.py`):

| constraint (alone) | fixes | breaks (was PASS → TIMEOUT) |
|--------------------|-------|------------------------------|
| seed3 pair | 3 | **0** |
| seed7 pair | 7 | **0, 4** |
| seed9 pair | 9 | **0, 2, 4** |

The 3-constraint union set fails on 2, 3, 9 (seed 3's own constraint cannot
rescue it once seed 7/9 constraints are added) and newly breaks seed 2.
Combined with seed 6's full-candidate-set TIMEOUT, this is conclusive: **the
bug is not a top-level ordering bug** (SCHED_BISECT Step 4 fallback criterion:
"If it doesn't pass, the bug is elsewhere — intra-SCC or data-dependent —
stop and rethink").

## Functional characterization (where jal deadlocks)

`tools/run_o3_trace.py` under `PYMTL3_SCHED_PERM_SEED=3` (max-cycles 560)
shows the model stalls at PC **0x800001e8**:

```
... 0x800001d0 seq=265 (ra=1)
... 0x800001d4 seq=266 (ra=2)
... 0x800001d8 seq=267 (t2=3)
... 0x800001dc seq=268          <- BEQ (gap of 46 seqnums: mispredict squash)
... 0x800001e4 seq=314          <- fence.i  (0x0ff0000f)
... 0x800001e8 seq=315          <- BEQ 0x00018063  (BEQ x3,x0,+12 -> 0x800001f4)
... 0x800001e8 seq=338          <- SAME PC re-commits
... 0x800001e8 seq=360          <- SAME PC re-commits
... 0x800001e8 seq=382          <- SAME PC re-commits
```

The BEQ at 0x800001e8 (`BEQ x3, x0, +12`; taken target 0x800001f4 = `li a0,93`
exit setup, fall-through 0x800001ec) commits repeatedly with advancing seqnums
(315→338→360→382, ~22 seqnums consumed per iteration, ~22 younger instrs
squashed per loop). Neither the taken target (0x800001f4) nor the fall-through
(0x800001ec) equals 0x800001e8, yet fetch keeps returning to 0x800001e8.

The preceding `fence.i` at 0x800001e4 is the leading suspect: FENCE.I flushes
fetch and refetches, and `rv64ui-p-fence_i` is a known TIMEOUT in `status.md`
("store-path dependent, DEFECT A/B family"). A FENCE.I refetch whose target
points back at the BEQ — or a BEQ redirect that races with the FENCE.I flush
same-cycle — would produce exactly this self-loop under specific update-block
orders. The schedule-sensitivity is the race; the loop itself is functional.

### Suggested next investigation (not done here)

1. Trace the FENCE.I flush path in `frontend` (fetch/BAC/FTQ): where does the
   post-flush refetch PC come from? Confirm whether it can equal the BEQ PC.
2. Trace the BEQ redirect-target computation in BAC and compare against the
   squash/refetch PC the FTQ state machine lands on.
3. Check whether the BEQ and the preceding FENCE.I interact same-cycle
   (FENCE.I forces a fetch restart that clobbers an in-flight BEQ redirect).
4. The 11 common candidate pairs (bac::up_tick / fetch::up_dispatch before
   control/IEW/BPU consumers) name the *components* involved in the race —
   they are the right place to instrument, even though they are not the fix.

## Artifacts

- Schedule dumps: `/tmp/jal_hq/sched_{0..9}.txt`
- Candidate files: `/tmp/jal_cand_{3,6,7,9}.txt`
- Minimal sets: `/tmp/jal_min_{3,7,9}.txt` (seed 6: none, full set TIMEOUT)
- Trace: `/tmp/jal_trace/rv64ui-p-jal.{commit,line}.trace`
- Sub-agent speculative patches (NOT merged): `sa-or-pymtl3/o3/write_back_cl.py`,
  `sa-lbu-pymtl3/o3/o3_core_cl.py` (+ `lq_core_cl.py` LBU_TRACE probe)
