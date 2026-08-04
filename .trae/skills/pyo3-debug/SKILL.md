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
  hypotheses/tests to dispatch, **assigns each sub-agent a unique name**
  (used to stamp its working-copy directories), reviews sub-agent reports,
  resolves conflicts, and applies the final merged change to the real CL
  files.
- **Sub-agents** — single-problem workers. Each is given one failing test
  (or one narrow root-cause hypothesis) and runs the debug loop to
  completion on that one problem.

### Dispatch rules

1. **Main agent never debugs or analyzes failures itself.** The main agent
   must never analyze a test failure, load traces to find root cause, or
   devise the fix on its own. Always spawn a sub-agent for diagnosis and
   fix investigation.
2. **One test or one hypothesis per sub-agent.** A sub-agent should solve
   exactly one problem and then stop. Do not give a sub-agent a laundry
   list of unrelated failures.
3. **Include the required context only.** In the sub-agent prompt, give:
   - The failing test name / ELF path.
   - The symptom (tohost value, timeout, assertion, etc.).
   - Relevant spec/ADR paths to read first.
   - The exact commands to run (e.g. `run_o3_trace.py`, `diff_spike.py`).
   - A reminder to report back only key findings.
4. **Sub-agents do not edit shared files.** They must work only inside
   their own copied directory tree (see "Sub-agent bug fixes flow" below),
   never modify `src/cpu/pyo3/pymtl3/o3/` directly. This prevents
   conflicting edits when multiple sub-agents run in parallel.
5. **Sub-agents must read IMPORTANT.md and use pymtl3-modeling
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
4. Always spawn a verification sub-agent to re-run the affected tests and
   confirm the merged fix across all previously failing tests. The main
   agent must never run verification in its own context.
5. Update `status.md` with the results and start the next round.

### Sub-agent bug fixes flow

To let a sub-agent edit and re-run the model without touching the real
source, the main agent assigns each sub-agent a unique name (e.g. `rob-div`,
`iq-cyclic`), creates an isolated copy for it with the helper, and the
sub-agent works only inside that copy:

1. **Create the copy BEFORE spawning the sub-agent.** The main agent runs the
   helper, which copies the canonical `pymtl3/` tree into `src/cpu/pyo3/sa-{agent-name}-pymtl3/`:
   ```bash
   cd src/cpu/pyo3
   COPY=$(tools/make_pymtl3_copy.sh {agent-name})   # e.g. rob-div
   # or, to overwrite an existing copy: tools/make_pymtl3_copy.sh --force {agent-name}
   export PYO3_PYMTL3_COPY="$COPY"
   ```
   The helper never deletes or writes the original `pymtl3/`, and stops if the destination already
   exists (unless `--force`). The main agent then passes `PYO3_PYMTL3_COPY`
   into the sub-agent's environment so every pyo3 tool (`pyo3_run_one.py`,
   `run_o3_trace.py`, `commit_log.py`, `dump_sched_hq.py`, `probe_resolve.py`)
   uses the copy and prints
   `[pymtl3] using COPY : <path>` at startup. With the variable unset the
   tools fall back to the original `pymtl3/` unchanged.
2. **Edit only inside the copy.** All changes stay under
   `sa-{agent-name}-pymtl3/`. The real `o3/` tree must stay untouched so
   parallel sub-agents never collide. The sub-agent points its run commands at
   the copy by relying on `PYO3_PYMTL3_COPY` (already set in its environment).
3. **Run tests against the copy.** The run commands transparently exercise
   the patched code via `PYO3_PYMTL3_COPY`; no manual `PYTHONPATH` edits
   needed.
4. **Report the isolated path.** The sub-agent gives the `sa-{agent-name}-pymtl3/`
   path and a unified diff; the main agent merges from there into the real
   `o3/` during the merge flow above.
5. **Clean up (main agent only).** The sub-agent must never remove its
   `sa-{agent-name}-pymtl3/` copy — it may still hold the fixed solution the
   main agent merges from. Only the main agent deletes the copy (e.g.
   `rm -rf src/cpu/pyo3/sa-{agent-name}-pymtl3`), after the merge is confirmed
   via the verification sub-agent.

### Context-window discipline

- Sub-agents may load and analyze trace files; the main agent should not.
- The main agent only keeps in context: the list of failing tests, the
  sub-agent summaries, and the diffs under review.
- If a trace file must be shown to the main agent, quote at most 5-10
  lines around the event, never the whole file.
- Keep status.md updates short; move long narrative to session_log.md.

### When not to use sub-agents

For obvious line fixes and simple code inspections (no active test
failure to diagnose), the main agent may apply the change directly. The
main agent must still never analyze or debug a *failing* test itself —
always spawn a sub-agent for that. Only parallelize when there are
multiple independent failures or when a single failure needs several
competing hypotheses explored at once.

## Important Rules and References

Before debugging or modifying anything, read
[IMPORTANT.md](IMPORTANT.md). It contains the spec-first iron rule, ADR
supersession rules, the STOP-on-spec-gap policy, and the reference links.
Both main agents and sub-agents must read it at the start of every task.
ADR/CONTEXT files live under `src/cpu/pyo3/docs/superpowers/<area>/adr/`
(the old `docs/changes/` folder was renamed to `docs/superpowers/`).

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
- You are confused about which seed env var to set, or someone mentioned
  `PYO3_SCHED_SEED` (Trap #19 — it's a no-op; use
  `PYMTL3_SCHED_PERM_SEED`).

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
- A test's result depends on the schedule (hash seed / run method /
  random) — Section H points to [SCHED_BISECT.md](SCHED_BISECT.md), the
  bisection playbook for finding missing scheduling constraints.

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
