# Handoff: DEFECT D — RR-op bypass race (fresh `isa_header.py`)

## Checkpoint state

Canonical `src/cpu/pyo3/pymtl3/pyisa/out/riscv/isa_header.py` has been updated
to the fresh Spike-correct regeneration (raw generator md5
`d6360ff0977877d6eba7db397bd99e9b`; hook-formatted committed md5
`b25f2a99b69d4e17910a50cf0f064387`). Pre-commit hooks (isort/black/pyupgrade)
only reformatted imports/whitespace/quotes; semantics are unchanged. The legacy
`src/cpu/pyo3/util/pyisa/out/` directory and its `riscv` symlink have been
deleted. This checkpoint is committed.

## Problem

The fresh `isa_header.py` exposes a model-side bypass/forwarding race in the
OoO core. Integer RR-op tests fail under the default (non-deterministic)
schedule and reproducibly under `PYMTL3_SCHED_PERM_SEED=0..4`.

## Repro commands

From `src/cpu/pyo3`:

```bash
# Default schedule — fails deterministically in current tree
python3 _run_one_test_worker.py rv64ui-p-add --max-cycles 5000
python3 _run_one_test_worker.py rv64ui-p-sub --max-cycles 5000
python3 _run_one_test_worker.py rv64ui-p-sraw --max-cycles 5000

# Seeded schedule — reproducible for bisection
for s in 0 1 2 3 4; do
  PYMTL3_SCHED_PERM_SEED=$s \
    python3 _run_one_test_worker.py rv64ui-p-add --max-cycles 5000
done

# Deterministic scheduling (no permutation) — also fails currently
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  python3 _run_one_test_worker.py rv64ui-p-add --max-cycles 5000
```

## Failure signature

| Test | Result | Exit | Cycles (approx) |
|------|--------|------|-----------------|
| rv64ui-p-add | FAIL | 15 | 585 |
| rv64ui-p-addi | FAIL | 15 | 561 |
| rv64ui-p-addiw | FAIL | 11 | 539 |
| rv64ui-p-sub | FAIL | 17 | 593 |
| rv64ui-p-subw | FAIL | 17 | 593 |
| rv64ui-p-sllw | FAIL | 29 | 661 |
| rv64ui-p-srlw | FAIL | 93 | 819 |
| rv64ui-p-sraw | FAIL | 25 | 653 |
| rv64ui-p-lw | FAIL | 7 | 557 |
| rv64ui-p-beq | TIMEOUT | — | 5000 |

Tests that PASS with the fresh file: sltiu, sltu, and, or, xor, lbu, jal.

## Why this is NOT an ISA bug

The generated `isa_header.py` semantics are verified against Spike. The three
semantic fixes carried by the fresh file are:

1. W-ext instructions: `signed_word(Rd & 0xFFFFFFFF)` (Spike `sext32`).
2. `mret`/`sret`/`mnret`: `_result.new_npc = new_npc` (Spike
   `set_pc_and_serialize(mepc)`).
3. `csrrsi`/`csrrci`: raw `CSRIMM(...)` with no `rvSext` (Spike raw 5-bit zimm).

These make `sltiu` (which was failing with stale isa) now PASS. The remaining
failures are model execution-path issues, not instruction semantics.

## Methodology

Use the `pyo3-debug` skill and the schedule-bisection tools in
`src/cpu/pyo3/tools/sched_bisect/`:

```bash
cd src/cpu/pyo3

# Step 1: seed sweep
for s in 0 1 2 3 4 5 6 7 8 9; do
  PYMTL3_SCHED_PERM_SEED=$s \
    python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-add --max-cycles 20000 \
    | grep RESULT
done

# Step 2: dump schedules
mkdir -p /tmp/sched_hq
for s in 0 1 2 3 4 5 6 7 8 9; do
  PYMTL3_SCHED_PERM_SEED=$s DUMP_HQ=/tmp/sched_hq/sched_$s.txt \
    python3 tools/sched_bisect/dump_sched_hq.py rv64ui-p-add
done

# Step 3: candidates for a failing seed (e.g., seed 0)
python3 tools/sched_bisect/compute_candidates.py 0 \
  --hqdir /tmp/sched_hq --seeds 0,1,2,3,4,5,6,7,8,9 --fail 0

# Step 4: validate full candidate set
PYMTL3_SCHED_PERM_SEED=0 python3 tools/sched_bisect/bisect_run.py \
  /tmp/candidates_0.txt rv64ui-p-add 20000

# Step 5: minimal set
PYMTL3_SCHED_PERM_SEED=0 python3 tools/sched_bisect/greedy_min.py \
  /tmp/candidates_0.txt --out /tmp/minimal_0.txt --test rv64ui-p-add
```

**Important:** the 2026-08-03 `rv64ui-p-jal` bisection showed that
schedule-only fixes can trade seeds (fix one seed, break another). If your
minimal `U<U` set fixes seed 0 but breaks seed 2, stop chasing constraints and
assume a **functional** bypass bug.

## Suspected code areas

When (if) schedule bisection stops converging, instrument in this order:

1. **Operand read / bypass path**
   - `src/cpu/pyo3/pymtl3/o3/read_operand_base_cl.py`
   - Look for same-cycle read-after-write where a producer's result is
     broadcast and a younger instruction reads its source preg in the same
     cycle. The bypass may be using stale data or the wrong ready bit.

2. **FUPool completion → IEW writeback**
   - `src/cpu/pyo3/pymtl3/o3/fu_pool_cl.py`
   - `src/cpu/pyo3/pymtl3/o3/write_back_cl.py`
   - Check whether `bypass_query*` methods see a result that `ic_squash` has
     already invalidated, or whether early/late completion ordering is wrong.

3. **IEW execute / issue interfaces**
   - `src/cpu/pyo3/pymtl3/o3/iew_cl.py`
   - Verify that `execute()` CallerIfcCL calls happen only after operand ready
     and that the result is committed before bypass consumers read it.

4. **Constraints**
   - If a minimal `M(...) < U(...)` or `U(...) < U(...)` constraint reliably
     fixes all seeds without causing `UpblkCyclicError`, add it to the owning
     block's `construct()` with a comment explaining the same-cycle dependency.

## Deliverables

1. A root-cause statement: missing constraint vs. functional bypass bug.
2. If a constraint: the minimal `s.add_constraints(...)` patch and a
   validation run across seeds 0–9 showing `rv64ui-p-add`, `-addi`, `-sub`,
   `-sraw` all PASS.
3. If a functional bug: the file/line fix, a short trace showing the first
   incorrect bypass value, and a validation run.
4. Updated `docs/status.md`:
   - Mark DEFECT D as resolved.
   - Update Test Status with the new pass/fail list.
   - Remove stale `subw` / `sltiu` MEDIUM notes if appropriate.

## Do not do

- Do not revert `pymtl3/pyisa/out/riscv/isa_header.py` to the stale file
  without a clear decision from the team. The stale file has known Spike-wrong
  semantics; the fresh file is the target state.
- Do not claim the issue is "resolved" based on a single seed or a single
  test. Validate across `PYMTL3_SCHED_PERM_SEED` 0–9 and multiple RR-op tests.
- Do not commit speculative constraint patches from the `sa-or-pymtl3` or
  `sa-lbu-pymtl3` copies; those were written for non-reproducing failures.

## Context documents

- `docs/reviews/isa-regen-bypass-race-handoff.md` — original characterization
  of the "formatting-only" regression; explains the bypass-race hypothesis.
- `docs/reviews/jal-sched-bisect-finding.md` — example of schedule bisection
  hitting a functional bug (seed-trading constraints).
- `.trae/skills/pyo3-debug/SCHED_BISECT.md` — full bisection playbook.
- `.trae/skills/pyo3-debug/WORKFLOW.md` — `pyo3-debug` workflow.

## Notes for the next agent

- The `pymtl3_submodule` has an uncommitted local modification to
  `pymtl3/passes/sim/DynamicSchedulePass.py` that adds
  `PYMTL3_SCHED_PERM_SEED` support. This change is part of the current working
  tree and should be left in place; it is required for schedule bisection.
- The `_run_one_test_worker.py` script in `src/cpu/pyo3/` also has uncommitted
  changes supporting copy isolation and `PYO3_SCHED_SEED`. Do not commit these
  unless asked; they are unrelated to DEFECT D.
- `src/cpu/pyo3/util/pyisa/out/` has been deleted; the canonical output is
  `pymtl3/pyisa/out/riscv/`.
