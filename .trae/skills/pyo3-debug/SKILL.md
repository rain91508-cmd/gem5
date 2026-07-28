---
name: pyo3-debug
description: Debug and fix the PyO3 CL model. Invoke when a pyo3 test fails, hangs, returns wrong tohost/exit_code, or when modifying files under src/cpu/pyo3/pymtl3/o3/. Maintains status.md, stops on spec gaps, cross-refs Spike gold traces.
---

# PyO3 CL Model Debugging Guide

Debugging the PyO3 out-of-order CPU CL model. Captures hard-won pitfalls,
the spec-first methodology, and the project-specific traps that waste hours
when ignored.

Three operating rules apply to every session:

1. **Status tracking** — Maintain `src/cpu/pyo3/docs/status.md`; update it
   after every debug/implementation run (see "Project Status Tracking"
   below).
2. **Stop on spec gaps** — If debugging reveals a situation the block spec
   does not consider or cannot handle, STOP and ask the user for design
   direction before coding (see "STOP when a spec gap / design change is
   needed" below).
3. **Gold trace first** — For tests runnable on riscv-isa-sim, generate a
   Spike gold trace and cross-reference the CL trace to find the first
   mismatch; debug from there (see "D. Get a gold trace" below).

## Execution Strategy: Parallel Sub-Agent Debugging

When multiple tests fail, **do not trace and fix them serially in the main
agent context**. That burns the main context window on trace dumps and
repeated tool runs. Instead, use the Agent tool to dispatch focused
sub-agents in parallel.

### Roles

- **Main agent** — orchestrator. It owns `status.md`, decides which
  hypotheses/tests to dispatch, reviews sub-agent reports, resolves
  conflicts, and applies the final merged change to the real CL files.
- **Sub-agents** — single-problem workers. Each is given one failing test
  (or one narrow root-cause hypothesis) and runs the debug loop to
  completion on that one problem.

### Dispatch rules

1. **One test or one hypothesis per sub-agent.** A sub-agent should solve
   exactly one problem and then stop. Do not give a sub-agent a laundry
   list of unrelated failures.
2. **Include the required context only.** In the sub-agent prompt, give:
   - The failing test name / ELF path.
   - The symptom (tohost value, timeout, assertion, etc.).
   - Relevant spec/ADR paths to read first.
   - The exact commands to run (e.g. `run_o3_trace.py`, `diff_spike.py`).
   - A reminder to report back only key findings.
3. **Sub-agents do not edit shared files.** They should produce an
   isolated patch or a copy of the fixed file (e.g.
   `/tmp/<test>_fix_<file>.py`), not modify `src/cpu/pyo3/pymtl3/o3/`
   directly. This prevents conflicting edits when multiple sub-agents run
   in parallel.
4. **Sub-agents must read IMPORTANT.md and use pymtl3-modeling
   conventions.** Before touching code, they must follow the spec-first
   iron rule and the PyMTL3 modeling conventions in the `pymtl3-modeling`
   skill (caller/callee wiring, @update_ff discipline, CL interface
   patterns, etc.).

### Sub-agent report format

When a sub-agent finishes, its final message should be concise and
structured:

- **Root cause** — one or two sentences.
- **Evidence** — first divergent instruction, cycle number, or assertion
  message. Not a full trace dump.
- **Affected files/blocks** — which CL files need to change.
- **Proposed fix** — a unified diff or a path to the isolated fixed file
  the sub-agent created.
- **Verification** — which test(s) pass with the fix, and whether block
  tests show regressions.

### Main-agent merge flow

1. Read all sub-agent reports.
2. If two sub-agents propose changes to the same file, inspect the diffs
   and merge them manually; do not blindly apply both.
3. Apply the merged changes to the real CL files in
   `src/cpu/pyo3/pymtl3/o3/`.
4. Re-run the affected tests **in the main agent** (or spawn verification
   sub-agents) to confirm the merged fix works across all previously
   failing tests.
5. Update `status.md` with the results and start the next round.

### Context-window discipline

- Sub-agents may load and analyze trace files; the main agent should not.
- The main agent only keeps in context: the list of failing tests, the
  sub-agent summaries, and the diffs under review.
- If a trace file must be shown to the main agent, quote at most 5-10
  lines around the event, never the whole file.
- Keep status.md updates short; move long narrative to session_log.md.

### When not to use sub-agents

For a single obvious failure, a one-line fix, or a quick regression check,
run it directly in the main agent. Only parallelize when there are
multiple independent failures or when a single failure needs several
competing hypotheses explored at once.

## Important Rules and References

Before debugging or modifying anything, read
[IMPORTANT.md](IMPORTANT.md). It contains the spec-first iron rule, ADR
supersession rules, the STOP-on-spec-gap policy, and the reference links.
Both main agents and sub-agents must read it at the start of every task.

## Known Project Traps

A detailed list of project-specific pitfalls lives in
[TRAPS.md](TRAPS.md). Consult it when:

- You suspect PYTHONHASHSEED nondeterminism (Trap #2).
- A test passes sometimes and fails sometimes, or differs between pytest
  and direct runs (Trap #13 — missing M<U constraints).
- `PendingVarCheckPass` reports violations (Trap #15).
- You hit an `UpblkCyclicError` when adding constraints (Traps #14, #16,
  #17).
- You are about to edit `pyisa/out/` generated files (Trap #1), set
  `inst.pred_target` in tests (Trap #12), or add an IQ bypass for
  squashed entries (Trap #5).

Do not read the whole TRAPS.md front-to-back; jump to the trap number
that matches your symptom.

## Debugging Workflow for pyo3 Failures

The full step-by-step debugging playbook is in
[WORKFLOW.md](WORKFLOW.md). Use it when:

- A sub-agent (or you) needs to diagnose a failing test.
- You need to generate a Spike gold trace and find the first divergence
  (Section D).
- You need to add narrow CL interface tracing or use `run_o3_trace.py`
  (Section E).
- You need to walk a value propagation chain (Section F) or guard
  branch-only logic (Section G).

Main agents dispatching sub-agents should include a link to the
relevant WORKFLOW.md section in the sub-agent prompt so each worker
follows the same diagnostic steps.

## Project Status Tracking

`src/cpu/pyo3/docs/status.md` is the live project status board.
Detailed rules for when and how to update it are in
[STATUS_TRACKING.md](STATUS_TRACKING.md); the main agent should read
that file at the start of every session and follow it when moving work
between `## Current Focus`, `## Open Issues / TODOs`, and
`session_log.md`. Sub-agents should generally NOT edit `status.md`
unless explicitly asked — their job is to return findings, and the main
agent updates status.

## Running Tests

Commands, Python version notes, and cycle-budget guidance are in
[WORKFLOW.md](WORKFLOW.md) under "Running Tests". Read it before starting
any test run.
