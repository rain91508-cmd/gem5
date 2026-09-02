# Debugging Workflow for pyo3 Failures

This is the step-by-step debugging playbook for the PyO3 CL model. The
main [`SKILL.md`](SKILL.md) links here whenever a failing test needs to
be diagnosed; follow the steps in order and do not skip ahead.

### A. Symptom → failing test

```
rv64ui-p-<test> exits with tohost != 1
  PASS = 1, FAIL = (test_num << 1) | 1
  e.g. 1341 = test_num 670, 1343 = test_num 671
```

`tohost` is written to `0x80001000`. The testbench's magic-store
detector returns the stored value as `exit_code`. `exit_code == 1`
means PASS, anything else is the failing TESTNUM.

### B. Isolate the failing test_num

The riscv-tests `isa/rv64ui-p-*.S` files contain many
`TEST_BR2_OP_TAKEN(n, ...)` / `TEST_CASE(n, ...)` blocks. The
TESTNUM is the `n` argument. Find it in the disassembly dump
(`<test>.dump`) to see exactly which instruction class is failing.

### C. Confirm pre-existing vs. introduced

```
git stash push -- <files you modified>
# re-run the test
git stash pop
```

If the failure is identical with your changes stashed, it's
pre-existing — document it and move on. Do NOT fix unrelated
pre-existing bugs in the same change.

### D. Get a gold trace from riscv-isa-sim (Spike) FIRST

For any test program that can run on riscv-isa-sim (this includes all
`rv64ui-p-*`, `rv64um-p-*`, `rv64mi-p-*` riscv-tests ELFs), obtain a
golden reference trace from Spike **before** debugging the CL model.
Cross-referencing the gold trace against the CL python trace is the
fastest way to pinpoint the first divergence — and you should always
debug from the **first mismatch**, not a later symptom.

**Why:** The CL model is an out-of-order pipeline with many in-flight
instructions. A wrong register value observed at commit is often a
*symptom* of a much earlier bug (wrong fetch, wrong prediction, wrong
operand read). Without a gold trace you will chase symptoms; with one
you find the root cause immediately.

**Setup:** Spike is already built as a submodule at
`src/cpu/pyo3/riscv-isa-sim/` with install at
`src/cpu/pyo3/spike-install/bin/spike`. Full build instructions are in
`src/cpu/pyo3/docs/superpowers/o3_testbench/spike-trace-generation.md`.
`dtc` must be on PATH (built at `src/cpu/pyo3/spike-deps/dtc-src/dtc`).

**Windows environment note:** On Windows, Spike and the toolchain
(`dtc`, `g++`, `make`) run in **WSL**, not native Windows. The repo is
shared between the two via the filesystem: it is `z:\home\cp\gem5` from
Windows and `/home/cp/gem5` from WSL — same files, two views. Run all
Spike commands in a WSL shell using the Linux path. The generated trace
(`spike-traces/<test-name>.trace`) is then readable from both sides
without copying.

**Generate the gold trace** (run in WSL):
```bash
cd /home/cp/gem5/src/cpu/pyo3
export PATH="$PWD/spike-deps/dtc-src:$PATH"
mkdir -p spike-traces
spike-install/bin/spike --isa=rv64gc -l --log-commits \
  --log=spike-traces/<test-name>.trace \
  riscv-tests/isa/<test-name>
```

**Trace format** (one line per retired instruction):
```
core   0: 0x0000000080000040 (0xfc3f2223) sw   gp, -60(t5)
core   0: 3 0x0000000080000040 (0xfc3f2223) mem 0x0000000080001000 0x00000001
```
- First line: `pc (encoding) mnemonic operands`
- `3` line (when present): register writeback `xN value` or
  `mem addr value`

**Cross-reference procedure:**

The repository provides two diagnostic tools under
`src/cpu/pyo3/tools/diag/` to automate step 2 (finding the first
divergence):

**Step 1 — Generate the CL commit log:**
```bash
cd /home/cp/gem5
PYTHONHASHSEED=1 python3 src/cpu/pyo3/tools/diag/commit_log.py \
    --test rv64ui-p-add --max-cycles 960 \
    > /tmp/cl_commit.log
```
This produces one line per committed instruction in Spike-compatible
format.  Use `--test` to select any ELF under `riscv-tests/isa/`, or
`--elf` to point at an arbitrary binary.

**Step 2 — Diff against the Spike gold trace:**
```bash
python3 src/cpu/pyo3/tools/diag/diff_spike.py \
    --spike src/cpu/pyo3/spike-traces/rv64ui-p-add.trace \
    --cl /tmp/cl_commit.log
```
Output:
```
Spike instructions: 5506
CL instructions:   287

*** DIVERGENCE at instruction #210: PC=0x80000398 reg value mismatch ***
  x4: spike=0x2  cl=0x1
  --- context (Spike wb) ---
    [207] 0x8000038c wb=[(2, 11)]
    [208] 0x80000390 wb=[(14, 24)]
    [209] 0x80000394 wb=[(6, 24)]
    [210] 0x80000398 wb=[(4, 2)] >>
    [211] 0x8000039c wb=[(5, 2)]
    [212] 0x800003a0 wb=[]
```
The **first instruction where they diverge** — whether in PC, register
value, or memory write — is the bug's root cause.  Everything after
that first divergence is a downstream symptom; ignore it until the
first divergence is fixed.  Walk backwards from the first divergent
instruction to find which pipeline stage produced the wrong value (use
step E below).

**Step 3 — Narrow the pipeline stage** (use step E below or add custom
instrumentation).

**Spike pass/fail encoding** differs from the testbench:
- Spike: `tohost == 1` → pass, `tohost == (failnum << 1) | 1` → fail
- Testbench: `exit_code == 1` → pass, else fail
Both should agree on pass; if Spike passes but the CL model fails, the
bug is definitively in the CL model (not the test program).

### E. Add narrow tracing, do NOT guess

Before proposing a fix, instrument the specific pipeline stage. The
repository now supports selective text tracing of CL interface method
calls via `CLLineTracePass`; use it instead of hand-patching individual
`CalleeIfcCL.method` hooks.

#### CL interface text tracing

Enable with `DefaultPassGroup(linetrace=True, cl_ifc_trace=True)`. By
default this traces every interface method call and is very noisy, so
set an include/exclude filter via metadata:

```python
from pymtl3 import DefaultPassGroup
from pymtl3.passes.tracing.CLLineTracePass import CLLineTracePass

dut.apply(DefaultPassGroup(linetrace=True, cl_ifc_trace=True))
# or selective:
dut.set_metadata(CLLineTracePass.text_trace, True)
dut.set_metadata(CLLineTracePass.text_trace_include,
                 ["*.int_iq.fu_real_complete", "*.branch_iq.*"])
dut.set_metadata(CLLineTracePass.text_trace_exclude,
                 ["*.rdy"])  # only meaningful if text_trace_rdy is True
dut.apply(DefaultPassGroup(linetrace=True))
```

Output lines look like:
```
cyc=  47 CALL s.core.iew.iq.int_iq.fu_real_complete(5) -> None
cyc=  47 CALL s.core.iew.iq.branch_iq.fu_real_complete(2)
```

Useful for debugging wakeup races, squash propagation, and cross-
component handshake ordering. Combine with `text_trace_output` to
capture to a file or StringIO instead of stderr.

Other `CLLineTracePass` metadata keys:

- `text_trace_output` — file-like object or callable sink (default:
  `sys.stderr.write`).
- `text_trace_max_len` — maximum argument/return string length before
  truncation (default: `120`). Set to `0` to disable truncation and
  emit full payloads such as `BackwardCtrlBus` or `IQDispatchReq`
  (produces much larger traces, useful for focused debug runs).
- `text_trace_exclude` — list of glob patterns to skip even if they
  match `text_trace_include`.
- `text_trace_rdy` — if `True`, also log `RDY` probes for
  `NonBlockingIfc` (default: `False`, log method calls only).

#### Convenience wrapper: `src/cpu/pyo3/tools/run_o3_trace.py`

A ready-to-use wrapper is checked in under
`src/cpu/pyo3/tools/run_o3_trace.py`. It constructs
`O3CoreBareMetalTbCL` once and produces up to three trace files in a
single run:

1. **Interface trace** (`*.ifc.trace`) — selective text log of CL method
   calls (via `CLLineTracePass`).
2. **Line trace** (`*.line.trace`) — per-cycle visual line trace from
   PyMTL3.
3. **Commit trace** (`*.commit.trace`) — Spike-compatible commit log of
   retired instructions.

```bash
# All three traces for rv64ui-p-bge
python3 src/cpu/pyo3/tools/run_o3_trace.py rv64ui-p-bge \
    -o /tmp/traces --seed 1

# Only interface trace, focused on IQ/branch traffic with full args
python3 src/cpu/pyo3/tools/run_o3_trace.py rv64ui-p-bge \
    --no-line-trace --no-commit-trace \
    -o /tmp/traces \
    --include '*.branch_iq.*' '*.iew.iq_bc_in' \
    --max-len 0 --seed 1

# Custom ELF
python3 src/cpu/pyo3/tools/run_o3_trace.py /path/to/my.elf \
    -o /tmp/traces --max-cycles 500000
```

Key options:

- `test` — ELF path or `rv64ui-p-*` name (resolved in
  `src/cpu/pyo3/riscv-tests/isa/`).
- `-o/--output-dir` — directory for trace files (default: current dir).
- `--ifc-output`, `--line-output`, `--commit-output` — override individual
  trace file paths.
- `--no-ifc-trace`, `--no-line-trace`, `--no-commit-trace` — disable one
  or more trace types.
- `--include/--exclude` — glob patterns for interface paths.
- `--max-len` — argument truncation limit; `0` disables truncation.
- `--seed` — seeds `random`, `PYMTL3_SEED`, and `PYTHONHASHSEED` for
  reproducibility.
- `PYMTL3_DETERMINISTIC_SCHED=1` — enables deterministic scheduling in
  `SimpleSchedulePass` and `DynamicSchedulePass` (stable sort by component,
  function name, source location). Without this, `random.shuffle` determines
  `@update_once` block order, which can produce different results across runs
  even with the same `PYTHONHASHSEED`. Set this when debugging to eliminate
  schedule-induced nondeterminism. See Trap #13 in TRAPS.md.
- `--max-cycles`, `--mem-latency`, `--tlb-latency`, `--trace-rdy`.

For branch mispredict debugging, print at the FUPool boundary:

```python
if extracted.branch_taken or extracted.actual_target:
    pred_target = getattr(req.inst, 'pred_target', 0)
    _pt = pred_target if pred_target is not None else 0
    print(f"seq={req.seqnum} pc=0x{req.inst.pc:x} "
          f"actual=0x{extracted.actual_target:x} "
          f"pred=0x{_pt:x} taken={extracted.branch_taken}")
```

Look for:
- Non-branch instructions spuriously flagged (missing guard)
- `pred_target=0` (propagation chain broken — check FTQ → fetch →
  decode → rename → dispatch)
- `actual_target=0` for taken branches (compute() not setting `new_npc`)

### F. Trace the full propagation chain

When a field is wrong at the consumer, walk the producer chain
backwards. Example for `pred_target`:

```
FUPool reads inst.pred_target
  ← dispatch_cl.py sets inst.pred_target = inst_dict["ri_inst_pred_pc"]
    ← rename copies dr_inst_pred_pc → ri_inst_pred_pc (rename_types.py)
      ← decode copies fd_inst_pred_pc → dr_inst_pred_pc
        ← per_thread_fetch_cl.py sets fd_inst_pred_pc
          ← fetch_cl.py extracts pt_ftq_pred_target from FTQHeadEntry
            ← bac_cl.py writes pred_target into FTQ
              ← BPU produces bpu_predict_target
```

A break anywhere in this chain silently produces `pred_target=0` or
`pred_target=PC+4`. The CL code will not error — it will just misbehave.

### G. Guard non-applicable cases

Branch-only logic must be guarded against non-branch instructions.
Non-branches have `branch_taken=False` and `actual_target=0` (no
`new_npc` in result). Without a guard:

```python
# WRONG — flags every non-branch as mispredict
bundle.branch_mispredict = (extracted.actual_target != pred_target)
# 0 != PC+4 → True → infinite squash → deadlock
```

```python
# RIGHT — only check branches
if extracted.branch_taken or extracted.actual_target:
    bundle.branch_mispredict = (extracted.actual_target != pred_target)
```

### H. Schedule-order hangs → bisect for missing constraints

If a test passes or hangs **depending on the update-block schedule**
(different `PYTHONHASHSEED`, pytest vs direct run, random seeds — see
Trap #13), the bug is a missing `U<U` / `M<U` scheduling constraint:
some block reads state another block updates in the same cycle, with no
ordering enforced.

Do NOT guess constraints. Follow the systematic bisection playbook in
[SCHED_BISECT.md](SCHED_BISECT.md): sweep `PYMTL3_SCHED_PERM_SEED`
values to find failing/passing schedules, dump host-qualified schedules,
compute candidate constraints from the passing consensus, and bisect to
the minimal necessary set. The scripts are checked in under
`src/cpu/pyo3/tools/sched_bisect/`.

## Running Tests

> **Environment (2026-08-31+):** the canonical test environment is **WSL**
> (project at `/home/cp/gem5`; system `python3` 3.10, pymtl3 imported from the
> repo — no pip install needed). Run riscv-tests ELF tests with the per-test
> worker `src/cpu/pyo3/_run_one_test_worker.py` (or the suite runners
> `run_all_rv64ui_p.sh` / `run_all_rv64ua_p.sh` / `run_all_vv_80000.sh` /
> `run_regression_status.sh`). The old Windows-Python-3.12 pytest path below is
> historical; block tests still use pytest but from inside WSL.

### Single ELF test (WSL)

```
cd /home/cp/gem5/src/cpu/pyo3
PYMTL3_SEED=0 PYTHONHASHSEED=0 python3 _run_one_test_worker.py rv64ui-p-bne --max-cycles 20000
# lrsc needs a raised cap: rv64ua-p-lrsc --max-cycles 60000, rv64ua-v-lrsc --max-cycles 200000
# use the copy for instrumentation: export PYO3_PYMTL3_COPY=<sa-*-pymtl3 path>
```

### Single block test (WSL, pytest)

```
cd /home/cp/gem5
PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out" python3 -m pytest \
  "src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/test_riscv_tests_isa.py::test_rv64ui_p[rv64ui-p-bne:branch not equal]" \
  -v --no-header
```

Run block tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state across suites.

### Smoke test (fast)

```
PYMTL3_SEED=0 PYTHONHASHSEED=0 python3 _run_one_test_worker.py rv64ui-p-add --max-cycles 20000
```

### Stability check (5x runs)

Run sequentially, NOT in parallel. Two heavy pymtl3 simulations in
parallel cause extreme CPU contention and apparent hangs.

### Cycle budget

`DEFAULT_MAX_CYCLES = 200_000` in `test_riscv_tests_isa.py`. Most
passing tests finish in ~30s / a few thousand cycles. A test still
running after 5 minutes is almost certainly deadlocked.

## CL Discipline Reminders

- `_*` state is written ONLY in `@update_ff`
- `_next_*` is written by methods, committed by `@update_ff`
- `_pending_*` is written by CalleeIfcCL methods, applied in `@update_ff`
- Public accessors read from `_next_*` for same-cycle visibility
- `do_squash()` writes only to `_next_*`; `@update_ff` commits to `_*`
- IQ `pending_fu_real_completes` clearing belongs in `@update_ff`
  section 3c, NOT in `@update_once`
