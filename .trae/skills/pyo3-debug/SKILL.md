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

## Execution Strategy: Two-Phase Analyze → Implement with User Review Gate

When tests fail, **do not trace and fix them serially in the main agent
context** — that burns the main context window on trace dumps. Instead,
**separate analysis from implementation** so the user can review every
fix mechanism before code is written, and so an implementation agent
cannot make unauthorized design decisions or run too long. The workflow
has two phases with a user-review grill gate between them:

1. **Phase 1 — Analyze:** parallel analyzer agents diagnose root cause and
   propose a fix/feature *mechanism* (a functional spec, NOT code).
2. **Grill gate:** the main agent synthesizes all analyzer plans into one
   plan-set doc, flags cross-fix conflicts, and grills the user to
   consensus. The revised plan-set is the implementers' authoritative
   input.
3. **Phase 2 — Implement:** parallel implementation agents realize the
   authorized mechanism in their own copies, test, and report. They may
   NOT change the mechanism — only translate it to code.

### Roles

- **Main agent** — orchestrator only. Owns `status.md`, the plan-set doc,
  git state, and the merge. **Never analyzes or debugs a failing test
  itself** — always dispatches an analyzer. Decides which
  tests/hypotheses to dispatch, assigns each problem a unique name
  (stamps its working-copy directory), reviews analyzer/implementer
  reports, resolves conflicts, and applies the merged change to the real
  CL files.
- **Analyzer agent** — diagnoses root cause and proposes the
  fix/feature **mechanism** as a functional spec. May add **env-gated
  diagnostic-only** instrumentation in its own copy to confirm root cause
  (the existing §8 `BGE_DEBUG` pattern); **never proposes a behavioral
  fix as code** — the deliverable is the mechanism, not a diff.
- **Implementation agent** — realizes the authorized mechanism in its
  copy, creates/runs tests to validate, and reports. May make local
  code-translation decisions (variable names, exact guards, test-infra
  mechanics) but **may NOT change the mechanism** — a mechanism change is
  a plan gap to report back.

### Dispatch rules (both phases)

1. **Main agent never debugs or analyzes failures itself.** Never analyze
   a test failure, load traces to find root cause, or devise a fix on its
   own. Always spawn an analyzer for diagnosis.
2. **One test or one hypothesis per sub-agent.** Each analyzer or
   implementer solves exactly one problem and stops.
3. **Include the required context only.** In the sub-agent prompt give:
   the failing test name / ELF path; the symptom (tohost, timeout,
   assertion); relevant spec/ADR paths; the exact commands to run
   (`run_o3_trace.py`, `diff_spike.py`); and a reminder to report back
   only key findings. For implementers, also point to the plan-set doc
   section.
4. **Sub-agents never edit canonical.** Both analyzers and implementers
   work only inside their own copied directory tree
   (`sa-{problem-name}-pymtl3/`), never `src/cpu/pyo3/pymtl3/o3/`
   directly. This prevents collisions when sub-agents run in parallel.
5. **Sub-agents must read IMPORTANT.md and load the `pymtl3-modeling`
   skill** (mandatory — apply its discipline: caller/callee wiring,
   `@update_ff` boundaries, and the SAME-CYCLE constraint rule). The main
   agent must put "MUST load `pymtl3-modeling`" in every sub-agent prompt.
   Violating the constraint rule is the root cause of Traps #14/#16/#17.

### Sub-agent prompt requirements (main agent MUST include)

A sub-agent is a **fresh context** — it does NOT know its role or any
restriction in this skill unless the main agent puts it in the prompt.
If the prompt omits the role or any restriction, the sub-agent defaults
to the old "diagnose-and-fix everything" behavior and the split is
defeated. Build every prompt from the checklist below, pulling the
detail from the referenced sections (point the sub-agent to them, or
quote them — do not silently paraphrase):

**Spawn config:** use `general-purpose` (write + execute to the copy),
not a read-only agent like `Explore` — both roles write to their copy
(analyzer: env-gated diagnostics; implementer: the fix) and run the
model/tests.

**Both roles:**
- **Role + place in the flow:** analyzer (Phase 1) or implementer
  (Phase 2), and that a user-review grill gate sits between them — so
  the implementer acts only on an authorized plan.
- **The problem:** failing test name / ELF path, symptom, the ONE
  test/hypothesis to solve.
- **Read first:** [IMPORTANT.md](IMPORTANT.md) AND **MUST load the
  `pymtl3-modeling` skill** — apply its discipline before any CL/constraint
  work.
- **Spec/ADR paths** and the exact commands to run.
- **Copy discipline** — Dispatch rules §4 + Phase 1 §2.
- **One problem only** — Dispatch rules §2.
- **Report concisely** — Context-window discipline (≤5-10 lines quoted).

**Analyzer-only — pull from:**
- Gold-trace-first — Phase 1 §3 / [WORKFLOW.md](WORKFLOW.md) §D.
- Diagnostic-only instrumentation, never a behavioral fix — Phase 1 §3.
- Deliverable = the MECHANISM as a functional spec, not a diff —
  Phase 1 §4 ("Proposed mechanism").
- The analyzer report format — Phase 1 §4.
- On a spec gap: report UP as a flagged finding, do not patch around it
  or ask the user directly — IMPORTANT.md "STOP when a spec gap…",
  step 2.

**Implementer-only — pull from:**
- Authorized mechanism from the plan-set doc section; realize ONCE —
  Phase 2 §2–3.
- Translation-only fixes; no test-semantics change — Phase 2 §3.
- The stop rule (no mechanism iteration; report plan gap on the listed
  triggers) — Phase 2 §4.
- Hard budget: 10 fix-test cycles, then "stuck" — Phase 2 §5.
- Keep the analyzer's diagnostics in the copy — Phase 2 §2.
- The implementer report format — Phase 2 §6.

### Phase 1 — Parallel analysis

1. **Start every session with a clean git repo** (`git status` clean on
   `src/cpu/pyo3/pymtl3/o3/`). This makes `git diff HEAD` a precise
   review/revert surface later and prevents canonical pollution by stray
   edits (a prior incident: a sub-agent edited canonical directly and had
   to be reverted).
2. **Create the per-problem copy BEFORE spawning the analyzer.** The
   copy is per-PROBLEM, shared by that problem's analyzer and
   implementer across both phases:
   ```bash
   cd src/cpu/pyo3
   COPY=$(tools/make_pymtl3_copy.sh {problem-name})   # e.g. rob-div
   # to overwrite an existing copy: tools/make_pymtl3_copy.sh --force {problem-name}
   export PYO3_PYMTL3_COPY="$COPY"
   ```
   The helper never deletes or writes the original `pymtl3/`, and stops
   if the destination exists (unless `--force`). Pass `PYO3_PYMTL3_COPY`
   into the sub-agent's environment so every pyo3 tool
   (`pyo3_run_one.py`, `run_o3_trace.py`, `commit_log.py`,
   `dump_sched_hq.py`, `probe_resolve.py`) uses the copy and prints
   `[pymtl3] using COPY : <path>` at startup. With the variable unset the
   tools fall back to the original `pymtl3/`.
3. **Dispatch one analyzer per problem** (one test/hypothesis each),
   gold-trace-first (see WORKFLOW.md §D). The analyzer reads spec/ADR/code,
   adds env-gated **diagnostic-only** prints in its copy to confirm root
   cause (never a behavioral fix), and reports. Diagnostics are
   evidence-gathering only — they are never merged.
4. **Analyzer report format:**
   - **Root cause** — one or two sentences.
   - **Evidence** — first divergent instruction, cycle number, or
     assertion. Quote at most 5-10 lines, never a full trace.
   - **Affected block(s)/functions** — which CL block(s) and which
     function(s) need to change (NOT line-level).
   - **Proposed mechanism** — the fix/feature MECHANISM as a functional
     spec: the invariant it restores, the approach at a functional level.
     NOT a diff, NOT line-level code. This is what the user reviews.
   - **Repro recipe + validation test set** — exact command/seed/cycle to
     reproduce, and the tests the fix must pass (target + regression +
     relevant block tests).
   - **Spec/ADR ref + flags** — cite the spec/ADR the mechanism restores;
     flag any spec-gap (spec silent/conflicting), hard-decision
     (multiple trade-off mechanisms), or HW-unfriendly (mechanism that
     would not translate to hardware — e.g. unbounded loop, polling vs
     scheduling, over-wide CAM).

### Grill gate (user review)

1. **Synthesize the plan-set doc.** After all analyzers return, the main
   agent writes `docs/superpowers/plans/{date}-plan-set-{topic}.md`: one
   section per problem (the 5-part functional spec above) plus a top
   **cross-fix-conflict section** flagging any file/function touched by
   more than one plan (the `rename_cl.py` collision pain).
2. **Grill the user to consensus** via the `grill-with-docs` skill, one
   decision at a time with a recommended answer on each. Resolve
   cross-fix conflicts (assign a merge order for conflicting pairs).
3. **The revised plan-set doc is the implementers' authoritative input.**
   No implementation begins until the user has consensus on the plan-set.

### Phase 2 — Parallel implementation

1. **Assign merge order for conflicting pairs** (from the grill gate).
   Non-conflicting problems run in parallel; conflicting pairs serialize
   by the assigned order (the later one force-re-copies canonical, which
   now contains the earlier merged fix, before implementing).
2. **Dispatch one implementer per problem** on the SAME shared copy
   (`sa-{problem-name}-pymtl3`) the analyzer used — it inherits the
   analyzer's diagnostic instrumentation (useful for mid-flight
   confirmation; the main agent strips diagnostics at merge). Point the
   implementer at its plan-set doc section.
3. **The implementer realizes the mechanism ONCE.** It may fix only
   self-identified concrete translation errors (typos, wrong variable,
   missing import) and test-infra MECHANICS (imports, renamed attrs,
   signatures, path setup) that do not change test semantics. It may
   NOT iterate on the mechanism — a different mechanism is a plan gap.
4. **Stop rule — report a plan gap immediately (no mechanism iteration)
   when:** the faithfully-translated mechanism does not fix the bug,
   regresses, needs a second site, flips a test assertion, or hits a
   spec/ADR conflict. Also report when you cannot identify a concrete
   translation error after trying.
5. **Hard budget: 10 fix-test cycles.** If exceeded without a passing
   test or a clean plan-gap conclusion, report **"stuck"** with the
   current issue so the main agent can decide: relaunch the implementer
   with revised guidance, or escalate to the user.
6. **Implementer report format:**
   - **Files changed** — list of files modified in the copy (NOT a diff;
     the main agent derives the diff from canonical via `git diff HEAD`
     after merge). Mark which changes are fix vs diagnostic.
   - **Test results** — target test passes + regression (block tests +
     rv64ui-p neighbors) show no new failures.
   - **Plan-gap / stuck report** — if applicable, which stop-rule trigger
     was hit.
   - **Copy path** — the `sa-{problem-name}-pymtl3/` path.

### Plan revision loop

When an implementer reports a plan gap or stuck:

1. **Main agent re-dispatches the analyzer** on the shared copy (the
   implementer's failed attempt + diagnostics are there) to diagnose the
   gap and propose a **revised mechanism**. The main agent does NOT
   revise the plan itself — that would be analyzing.
2. **In-spec extension skips the user.** If the revised mechanism is the
   SAME mechanism applied to more sites or a clarifying detail (in-spec),
   the main agent updates the plan-set doc and re-dispatches the
   implementer. No user interrupt.
3. **Three triggers re-grill the user:** (a) a NEW mechanism (different
   invariant/block/structure), (b) a hard decision (multiple trade-off
   mechanisms or spec ambiguity), or (c) HW-unfriendly (the mechanism
   would not translate to hardware). Re-grill via grill-with-docs,
   consensus, update plan-set, re-dispatch.
4. **Cap 2 revision rounds per problem.** After 2 rounds without
   resolution, escalate to the user unconditionally.

### Spec gaps

A **spec gap** (the block spec/ADR set is silent or self-contradictory)
is a grill trigger: route it through the grill gate, NOT a separate
immediate-STOP bureaucracy. The implementer is blocked until the grill
resolves it (no plan = no implementation), so the protective effect is
preserved. A spec-gap resolution for the *model* may still produce a real
ADR under `docs/superpowers/<area>/adr/` per existing convention — that
is separate from this workflow (the split-workflow decision itself lives
in this skill folder, not as a project ADR).

### Main-agent merge flow (progressive staging)

1. **Merge implementer-by-implementer** per the assigned conflict order.
   For each: cherry-pick the **fix-only** code from the implementer's
   copy into canonical `src/cpu/pyo3/pymtl3/o3/`, LEAVING diagnostics
   behind.
2. **Verify via a sub-agent.** Spawn a verification sub-agent to re-run
   the affected tests on canonical. The main agent must never run
   verification in its own context.
3. **Stage a checkpoint on pass.** If verified effective, `git add` the
   merged changes. The **index now holds the last known good state** —
   all verified merges so far, staged.
4. **Revert on fail.** If verification fails or regresses, discard the
   bad merge with `git restore <paths>` where `<paths>` = the files the
   failed merge touched. `git restore` restores the worktree FROM the
   index (the last known good state), keeping all prior verified merges
   staged. This works whether or not prior good fixes are staged.
   - Do NOT use `git restore --staged` — that *unstages* the good merges
     (moves them back to the worktree as unstaged) and does NOT discard
     the bad merge.
   - `git restore` only affects tracked files. If the failed merge added
     brand-new untracked files (e.g. a new test file), remove them with
     `git clean -fd <paths>` or explicit `rm`.
   - Then treat the failure as a plan gap (re-dispatch analyzer).
5. **Review via `git diff HEAD`.** Because the session started clean,
   `git diff HEAD` shows exactly the merged changes (staged + unstaged
   combined) — the main agent's review surface. `git diff --cached`
   shows only the verified-and-staged subset.
6. **Clean up copies (main agent only).** After a problem's merge is
   verified, delete its `sa-{problem-name}-pymtl3/` copy
   (`rm -rf src/cpu/pyo3/sa-{problem-name}-pymtl3`). Sub-agents must
   never delete their own copy — it may hold the solution the main agent
   merges from.
7. **Update `status.md`** with the results and start the next round.

### Trivial-fix carve-out

The main agent may apply a change directly (skipping analyze → grill →
implement) ONLY when BOTH hold: (a) **no behavioral/semantic impact**
(typos, comments, import fixes, mechanical lint/test-infra renames), and
(b) **no active test failure to diagnose**. Any behavioral change, or
any fix for a failing test, MUST go through the full flow. Carve-out
changes are still visible via `git diff HEAD` for after-the-fact review.

### Context-window discipline

- Analyzers and implementers may load and analyze trace files; the main
  agent should not.
- The main agent keeps in context only: the plan-set doc,
  analyzer/implementer summaries, `git diff HEAD` under review, and
  `status.md`.
- If a trace must be shown to the main agent, quote at most 5-10 lines
  around the event, never the whole file.
- Keep `status.md` updates short; move long narrative to `session_log.md`.

### When not to use sub-agents

Only the trivial-fix carve-out (above) lets the main agent act directly.
Otherwise always dispatch analyzers/implementers. Parallelize when there
are multiple independent failures or when a single failure needs several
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
  #17) — caused by violating `pymtl3-modeling`'s SAME-CYCLE constraint
  rule; load that skill before editing constraints.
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
