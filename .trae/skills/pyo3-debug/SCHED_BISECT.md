# Schedule-Order Bisection: Finding Missing U<U / M<U Constraints

Playbook for diagnosing **schedule-order-dependent** failures in the PyO3
CL model — tests that pass with some update-block schedules and hang/fail
with others (Trap #13 territory). The end product is the **minimal set of
missing scheduling constraints**, which is then added permanently to
`o3_core_cl.py` (or the responsible block) as `U(...) < U(...)` /
`M(...) < U(...)` constraints.

All scripts live in `src/cpu/pyo3/tools/sched_bisect/`:

| Script | Role |
|---|---|
| `pyo3_run_one.py` | Run one ELF with a given perm seed; classify PASS/FAIL/TIMEOUT |
| `dump_sched_hq.py` | Dump the **host-qualified** schedule for a seed |
| `analyze_order.py` | Coarse first look: consistently-inverted pairs (plain names) |
| `compute_candidates.py` | Candidate `U(A)<U(B)` pairs: failing seed reversed vs passing consensus |
| `bisect_run.py` | Run the model with a set of injected `U<U` constraints |
| `greedy_min.py` | Halving + greedy removal → minimal necessary constraint set |
| `probe_resolve.py` | Sanity check that qualified names resolve to real blocks |

## When to suspect a missing constraint

- A test passes or hangs depending on `PYTHONHASHSEED`, pytest vs direct
  run, or random schedule permutation.
- `PYMTL3_DETERMINISTIC_SCHED=1` makes results stable but a random
  schedule sometimes deadlocks — the model has a same-cycle dataflow
  dependency the scheduler does not know about.

The underlying bug is always: **block B reads state that block A updates
within the same cycle, with no constraint forcing A before B.** When the
scheduler happens to place B first, B sees stale state; in an OoO core
this typically ends in deadlock (TIMEOUT), not a wrong answer.

## Step 0 — Make schedules reproducible

`PYMTL3_SCHED_PERM_SEED=<n>` (supported in the local pymtl3 submodule's
schedule passes) applies a deterministic permutation with seed `n` to the
schedule. Same seed → same schedule; different seeds explore different
legal orders.

## Step 1 — Sweep seeds, classify PASS/FAIL

```bash
cd /home/cp/gem5
for s in 0 1 2 3 4 5 6 7 8 9; do
  PYMTL3_SCHED_PERM_SEED=$s \
    python3 src/cpu/pyo3/tools/sched_bisect/pyo3_run_one.py rv64ui-p-add \
    --max-cycles 20000 | grep RESULT
done
```

Record which seeds PASS and which TIMEOUT/FAIL. You need at least one
failing and several passing seeds (7 passing gave a solid consensus in
the 2026-07-30 hunt). Each run must be a **fresh process** (PyMTL3 global
state).

## Step 2 — Dump host-qualified schedules

Plain block names are ambiguous (`up_fu_complete` exists on all 5 IQs).
Dump `host._dsl.full_name::blk.__name__` per seed:

```bash
for s in 0 1 2 3 4 5 6 7 8 9; do
  PYMTL3_SCHED_PERM_SEED=$s DUMP_HQ=/tmp/sched_hq/sched_$s.txt \
    python3 src/cpu/pyo3/tools/sched_bisect/dump_sched_hq.py rv64ui-p-add
done
```

Implementation notes (already handled by the script):
- `get_update_block_host_component` misses the auto-generated
  `s_clk__` / `s_reset__` `@update_ff` blocks; the script builds a full
  block→host map from `all_components` × (`upblks` ∪ `update_ff`).
- Every seed must dump the same block count; if not, the model changed
  between runs.

Optional coarse pass: `analyze_order.py` reports pairs where ALL failing
seeds are ordered opposite to ALL passing seeds. **Finding zero such
pairs does NOT rule out a schedule bug** — different failing seeds can
flip *different* pairs (that is exactly what happened: seed 3 flipped
`up_fu_early_complete` pairs, seed 7 flipped `up_fu_complete`).
Proceed per-seed.

## Step 3 — Compute candidate constraints for one failing seed

```bash
python3 src/cpu/pyo3/tools/sched_bisect/compute_candidates.py 3 \
    --hqdir /tmp/sched_hq --seeds 0,1,2,3,4,5,6,7,8,9 --fail 3,6,7
```

A pair (A,B) is a candidate iff the failing seed has B before A but
**every truly-passing seed** has A before B. Beware: keep other failing
seeds OUT of the consensus (`--fail`), otherwise the consensus is
polluted. Output: `/tmp/candidates_3.txt`, tab-separated `A\tB` lines
meaning "constrain `U(A) < U(B)`".

## Step 4 — Validate the harness, then run the full candidate set

`bisect_run.py` subclasses the testbench and injects the constraints
**at the end of `construct()`** — this is mandatory: the testbench's
subcomponents only exist after `construct` runs (inside `apply()`), so
you cannot resolve `s.core.iew...` on a bare instance, and constraints
must be registered before the schedule pass runs.

```bash
# a) empty set must reproduce the hang (validates the harness):
: > /tmp/empty.txt
PYMTL3_SCHED_PERM_SEED=3 python3 src/cpu/pyo3/tools/sched_bisect/bisect_run.py \
    /tmp/empty.txt rv64ui-p-add 20000        # expect TIMEOUT

# b) full candidate set:
PYMTL3_SCHED_PERM_SEED=3 python3 src/cpu/pyo3/tools/sched_bisect/bisect_run.py \
    /tmp/candidates_3.txt rv64ui-p-add 20000  # expect PASS
```

If (b) passes, the hang is a **top-level ordering bug** and the culprit
is inside the candidate set. If it doesn't, the bug is elsewhere
(intra-SCC internal order, data-dependent) — stop and rethink.

A few `RESOLVE-FAIL` lines are OK (e.g. `s_clk` update_ff blocks aren't
plain attributes); they are skipped and rarely matter.

## Step 5 — Bisect to the minimal necessary set

```bash
PYMTL3_SCHED_PERM_SEED=3 python3 src/cpu/pyo3/tools/sched_bisect/greedy_min.py \
    /tmp/candidates_3.txt --out /tmp/minimal_3.txt
```

Phase 1 halves the set while it still passes; phase 2 greedily removes
one constraint at a time, keeping only those whose removal brings the
hang back. **The failing seed MUST be pinned in the environment** — the
2026-07-30 hunt initially produced garbage because sub-runs used random
schedules that mostly pass on their own.

Repeat steps 3–5 for each failing seed; different seeds may need
different (but usually related) constraints.

## Step 6 — Generalize, validate, apply

1. Read the minimal sets and identify the **pattern** (e.g. all were
   `IQ up_fu_[early_]complete < fetch::up_dispatch` /
   `< lsq.dtlb_probe::up_fire_result`).
2. Write a generalized candidate file covering all symmetric instances
   (all 5 IQs, both markers) and validate it on **all** seeds:
   ```bash
   for s in 0 1 2 3 4 5 6 7 8 9; do
     PYMTL3_SCHED_PERM_SEED=$s python3 \
       src/cpu/pyo3/tools/sched_bisect/bisect_run.py /tmp/fix_candidate.txt \
       rv64ui-p-add 20000 | grep BISECT
   done
   ```
3. Apply as real `s.add_constraints( U(...) < U(...), ... )` inside the
   owning component's `construct` (see the 2026-07-30 fix block in
   `o3_core_cl.py` for the reference pattern), with a comment explaining
   the same-cycle dataflow dependency.
4. Re-validate all seeds with an **empty** candidate file (exercises the
   production constraints), plus the default no-seed run. Watch for
   `UpblkCyclicError` — over-constraining creates cycles (Traps #14/#16/#17).
5. Update `status.md` per STATUS_TRACKING.md.

## Pitfalls checklist

- **Never name a script `bisect.py`** — it shadows the stdlib `bisect`
  module (imported by `random`) and breaks in confusing ways.
- Fresh process per simulation; call `Component.reset_test_state()` first.
- Pin `PYMTL3_SCHED_PERM_SEED` for *every* run in a bisection.
- Exclude all failing seeds from the passing consensus.
- Constraints go in `construct()`, not after instantiation.
- Host-qualify block names; plain names are ambiguous across instances.
- No consistent FAIL-vs-PASS inversion ≠ no schedule bug; bisect per seed.

## Case study (2026-07-30, rv64ui-p-add deadlock)

Seeds 3/6/7 hung, 7 passed. 85 candidates for seed 3 → PASS → minimal
set of **2** (`mem_iq::up_fu_early_complete < fetch::up_dispatch`,
`float_iq::up_fu_early_complete < dtlb_probe::up_fire_result`); seed 7
minimal set of **1** (`mem_iq::up_fu_complete < fetch::up_dispatch`).
Root cause: dispatch/dtlb-fire read IQ state updated same-cycle by the
IQ completion blocks. Fix: 20 `U<U` constraints (5 IQs × 2 markers × 2
consumers) in `o3_core_cl.py`; all 10 seeds pass. Full write-up in
`src/cpu/pyo3/docs/status.md`.
