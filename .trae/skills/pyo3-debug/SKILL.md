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

## Iron Rule: Spec First, Code Second (and when to STOP)

**NEVER base your understanding solely on reading the `.py` CL code.**
The CL code is an *implementation* of a written spec. When the code and
the spec disagree, the spec is the source of truth — the code has a bug.

The previous session burned hours implementing
`bundle.branch_mispredict = extracted.branch_taken` by reading only the
FUPool code. The Decode Block Spec §3.3 Case 2 uses
`inst.readPredTarg` (BPU predicted target), NOT `fd_inst_pred_pc` (PC+4).
The spec would have revealed this in 2 minutes.

### Mandatory cross-reference order

Before proposing ANY fix to a pyo3 block, read in this order:

1. **CL Block Spec** for the block you're touching
   (`src/cpu/pyo3/docs/block_spec_cl/<Block>_Block_Spec.md`)
2. **Grilling ADRs and CONTEXT.md** for that block's review session
   (`src/cpu/pyo3/docs/changes/<area>/adr/*.md` + `CONTEXT.md`).
   **ADRs can be superseded or overturned** — always check the `## Status:`
   line at the top of each ADR before trusting it. Read ALL ADRs on a
   given topic (not just the first), prefer the highest-numbered, and
   treat any ADR marked `Superseded by ADR XXXX` or `Deferred` as
   historical context only. See "ADR supersession" below.
3. **Project memory** for previously-hit pitfalls
   (`c:\Users\chenpeng\.trae-cn\memory\projects\-z-home-cp-gem5\project_memory.md`)
4. **Only then** the `.py` implementation
   (`src/cpu/pyo3/pymtl3/o3/<block>_cl.py`)

The ADR/CONTEXT files record *why* the spec says what it says. Skipping
them means re-litigating decisions already made in grilling.

### ADR supersession

ADRs are numbered chronologically per area. Later ADRs can overturn or
supersede earlier ones. Known status markers (check the top of each file):

- `## Status: Implemented` — live, trusted
- `## Status: Superseded by ADR XXXX` — **overturned**, read the newer one
- `## Status: Deferred` — not yet applied, do NOT assume it's in the code
- `> **Status:** Implemented (date)` — live
- `**Status:** Accepted` — design agreed, may not be implemented yet

**Example trap:** `cl_model_checklist_review/adr/0001-pop-on-reserve-cancel-on-squash.md`
is `Superseded by ADR 0004`. Following ADR 0001's "pop-on-reserve" approach
would violate CL discipline — ADR 0004's "pending-buffer-all" pattern is
the correct one. Reading only ADR 0001 would lead you to reintroduce a
known-bad pattern.

**When multiple ADRs touch the same topic:** read them in numerical order
(low→high) to follow the reasoning evolution, but IMPLEMENT per the
highest-numbered non-superseded ADR. If two ADRs seem to conflict and
neither is marked superseded, check the block's review reports
(`docs/reviews/`) for the resolution.

### STOP when a spec gap / design change is needed

While debugging, you may discover that the **block spec itself does not
consider the situation** you've found, or that the current spec's
functionality **cannot handle it** without a design change. Examples:

- The spec assumes single-thread, but the bug is a cross-thread
  interaction with no defined behavior.
- The spec's squash model has no concept of "trap squash vs mispredict
  squash" but the bug requires distinguishing them.
- The spec says component A owns state X, but the bug proves ownership
  must move to component B (an architectural change).
- The spec's interface has no field for the value you need to propagate.

**When this happens: STOP coding immediately.** Do NOT patch the code
around the spec gap — that creates an implementation that disagrees with
the documented design and will mislead the next debugger.

Instead:
1. Clearly state the spec gap in your own words (what situation, what
   the spec says or omits, why a code-only patch is insufficient).
2. Use `AskUserQuestion` to ask the user for direction. Offer concrete
   options (e.g., "extend the spec with a new field", "add a new ADR",
   "treat as out-of-scope and document as known limitation").
3. Only resume implementation once the user confirms the design
   direction. If the user directs a spec/ADR change, make that change
   FIRST, then implement to match.

### Block → spec/ADR map

| Block | Spec | ADR/CONTEXT dir |
|-------|------|-----------------|
| Fetch, BAC, FTQ, Decode, Frontend | `block_spec_cl/` | `changes/o3_core/` |
| Rename, Commit, ROB, RenameMap | `block_spec_cl/` | `changes/o3_control/` |
| Dispatch, IQ, FUPool, LSQ, WriteBack, Scoreboard, PhysRegFile | `block_spec_cl/` | `changes/o3_execute/` |
| O3CoreCL composition | `top_spec/` | `changes/o3_core/CONTEXT.md` |
| Testbench | — | `changes/o3_testbench/` |
| pyisa compute() adaptation | — | `changes/pyisa_Execute_Adaptation/` |

## Known Project Traps (do not re-discover these)

### 1. pyisa `out/` is GENERATED — fix the source, never the output

The `pymtl3/pyisa/out/riscv/` and `util/pyisa/out/riscv/` directories
contain **generated code** (isa_header.py, decoder.py, __init__.py).
Hand-editing these files is wrong — changes will be lost on the next
regen and the two copies will drift.

**Correct fix flow:**
1. Edit the SOURCE files:
   - Instruction semantics / compute() → `pymtl3/pyisa/riscv/isa/*.isa`
     (e.g. `standard.isa` for MRET/SRET/MNRET)
   - Runtime behavior → `pymtl3/pyisa/riscv/runtime.py`,
     `riscv_isa.py`, `fp.py`, `rvk.py`
2. Regenerate: `python pymtl3/pyisa/gen_riscv.py`
   (reads `riscv/isa/main.isa`, writes to `pymtl3/pyisa/out/riscv/`)
3. Sync to the runtime copy: copy `pymtl3/pyisa/out/riscv/` →
   `util/pyisa/out/riscv/` (Python path resolution loads `util/pyisa`
   at runtime, NOT `pymtl3/pyisa`)
4. Verify which file is loaded at runtime:
   ```python
   type(req.inst).compute.__code__.co_filename
   ```

The `util/pyisa/out/riscv/` directory exists only because the runtime
path setup adds `util/pyisa` to `sys.path` before `pymtl3/pyisa`. It is
a deploy copy of generated output, not a second source.

### 2. PYTHONHASHSEED nondeterminism

Set-based and dict-iteration order affects dispatch routing. Use
`sorted(distinct_producers)` whenever iterating producers. Some bugs
only manifest with specific hash seeds — if a test passes once but
hangs on re-run, suspect this.

### 3. M<U violation for cross-component CalleeIfcCL calls

`M(s.fu_real_complete) < U(up_fu_complete)` is NOT respected for
cross-component method calls. FUPool's `up_fire_completions` calls
`fu_real_complete`, so the `@update_once` block runs BEFORE the method
appends to the pending list. Fix: fire `broadcast_wakeup`/`broadcast_nack`
DIRECTLY inside the CalleeIfcCL method body, and keep the `@update_once`
block as `pass` to preserve M<U registration. Applies to BOTH
`int_iq_cl.py` AND `mem_iq_cl.py`.

### 4. Spec_map ownership

Rename is the SOLE writer of `spec_map`. Commit does not update it.
Checkpoint save/restore must capture spec_map snapshots with CAM
lookup for largest `ckpt_seqnum <= SQ` and LIFO invalidation of
younger slots (Spec §4.6 Phase 1 step 4, Constraint 7). This LIFO
path is IMPLEMENTED and passing: `test_double_beq_lifo_invalidation`
(two consecutive mispredicts) and the unit test
`test_checkpoint_restore_invalidates_younger` both PASS across
PYTHONHASHSEED 0/1/42/1337/99999 (verified 2026-07-24). The LIFO
invalidation loop lives in `rename_map_cl.py` `up_rename_map`:
invalidate every slot `m` where `ckpt_valid[m] and ckpt_tid[m]==tid
and ckpt_seqnum[m] > restored_seqnum`. Do NOT regress this — if a
two-squash test ever deadlocks, suspect a missing invalidation branch
(trap squash uses a separate "invalidate ALL for tid" path; mispredict
restore uses the seqnum-gated LIFO path above).

### 5. Squashed IQ entry bypass

Squashed IQ entries must wait for `all_srcs_ready` before issuing as
NOPs. Do NOT add an `entry_sq` bypass in select logic — producers must
deallocate first so they clear their own `consumer_mask` naturally.
Removed in commit 992f5956fe.

### 6. SQ storesToWB underflow

`sq_store_cl.py` `up_once_writeback_stores` must only decrement
`storesToWB` when skipping entries with `canWB=True`. Unconditional
decrement on squashed stores causes underflow → valid store never
reaches DCache → BEQ timeout after squash recovery.

### 7. O3Control squash status

Verify backward bus `bc_rename_squash[0]` signal, NOT transient rename
status. Same-tick status transitions cause assertion failures.

### 8. op_class mask width

Use `& 0x1F` (5 bits), not `& 0xF` (4 bits), in rename and decode
interfaces. The op_class field is 5 bits.

### 9. Pre-existing rv64ui-p-add/jal failures

`tohost=1341` (jal) and `tohost=1343` (add) are PRE-EXISTING — they
fail identically with the fix stashed. This is the known MRET/trap
issue, NOT a regression. Always confirm with a `git stash` baseline
before treating a failure as caused by your change.

### 10. Cluster base consolidation

`Cluster_Base_Int`, `Cluster_Base_Mem`, etc. must live on `O3Params`
as class attributes. Local copies cause duplication drift.

### 11. Test platform parity

Test results are IDENTICAL between Windows and WSL/Linux. A failure
is never "a Windows issue" — it's a CL model bug.

### 12. Test-infra: dispatch overwrites inst.pred_target — set ri_inst_pred_pc instead

When writing IEW/mispredict tests that drive `rename_to_iew`, do NOT
set `inst.pred_target` (or `inst.pred_taken`) directly on the pyisa
Instruction object and expect FUPool to read it. `dispatch_cl.py` is the
SOLE writer of `inst.pred_target` — it reads `inst_dict["ri_inst_pred_pc"]`
(defaulting to PC+4 when absent) and overwrites `real_inst.pred_target`
(L400). This matches the spec: the BPU prediction flows
FTQ→fetch→decode→rename as `ri_inst_pred_pc`, and dispatch propagates it.

Symptom: a test sets `inst.pred_target = 0x1100` (predicted taken), but
FUPool sees `pred_target=0x1004` (PC+4, the default) — no mispredict
detected, `iew_to_commit` never fires, test times out. The BEQ/JAL
variants of this bug PASS by accident: their "wrong" prediction was
"not taken" = PC+4 = the default, so the overwrite happens to match.

Fix: pass the predicted target through the inst_dict via
`_make_inst_dict(..., pred_pc=0x1100)` (which sets `ri_inst_pred_pc`),
NOT by setting `inst.pred_target` directly. The `_make_inst_dict` helper
in `test_iew_cl.py` has a `pred_pc` param (added 2026-07-23) that does
this. Same applies to `pc`/`inst_size` (use `ri_inst_pc`/`ri_inst_size`).

### 13. Missing M<U constraints cause nondeterministic results

`SimpleSchedulePass` uses `random.shuffle(Q)` to order unconstrained
`@update_once` blocks. If a `CalleeIfcCL` method writes state that an
`@update_once` block reads, a `M(callee) < U(update_once)` constraint
is REQUIRED. Without it, the scheduler may order them differently each
run, producing different results with the same PYTHONHASHSEED.

`Component.reset_test_state()` sets `random.seed(42)`, making the
schedule deterministic for pytest. But this only masks the bug - the
constraint is still missing. Direct scripts without `reset_test_state()`
are truly random (different every run).

Symptom: test passes sometimes, fails sometimes, with the same
PYTHONHASHSEED. Or: test passes with `random.seed(42)` but fails with
`random.seed(0)`. Or: test passes when run through pytest but times out
when run directly.

Root cause: FUPool had NO `add_constraints` at all. The `ic_squash`
CalleeIfcCL modifies `state_complete_*` bundles read by
`up_fire_completions` (@update_once). Without `M<U`, `sb_setReg` can
fire for squashed instructions, corrupting the scoreboard.

Fix: `s.add_constraints(M(s.ic_squash) < U(up_fire_completions))`.
Also audit ALL CalleeIfcCL -> @update_once data dependencies in ALL
CL components. See ADR 0005 (split @update_once to break cycles).

Testing: run block tests with `--seed` flag (default: random). If a
test produces different results across 50 runs, it has a missing
constraint. Use `--seed=N` to reproduce a specific failing seed.

### 14. Constraint cycles: split @update_once, don't accept delays

When adding M<U constraints creates a cycle (A < B < A), do NOT accept
a 1-cycle delay or use @update_ff as a cycle breaker. Instead, SPLIT
the @update_once block into phases with `U(phase1) < U(phase2)`.

A cycle occurs when a single @update_once block both:
1. Calls CalleeIfcCL-A (writes a pending buffer read by another
   component's @update_once), AND
2. Calls CalleeIfcCL-B (reads a pending buffer written by that same
   component's @update_once)

Example: ReadOperand.up_process calls fu_operand (FUPool) AND
bypass_query (WriteBack). FUPool.up_fire_completions reads
pending_fast_path_completes (written by fu_operand) and fires
fu_complete (WriteBack). Adding M(fu_operand) < U(up_fire_completions)
AND M(fu_complete) < M(bypass_query) creates:
up_process < up_fire_completions < up_process = CYCLE.

Fix: split ReadOperand.up_process into phase1 (fu_operand) and phase2
(bypass_query), with U(phase1) < U(phase2). See ADR 0005.

**UPDATE (2026-07-24):** Splitting does NOT work for cross-component
cycles. The correct fix is to **register one stage via @update_ff** -
see Trap #16 below for the full pattern and real examples.

### 15. PendingVarCheckPass - automated CalleeIfcCL -> @update_once audit

Trap #13 above says "audit ALL CalleeIfcCL → @update_once data
dependencies." Doing this by hand across ~20 CL components is
error-prone. The repo has a static-analysis pass that does it for you:

**Files:**
- Pass implementation:
  `pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py`
- O3 runner (constructs the model, runs the pass, dedupes and groups
  violations by host component):
  `run_pending_var_check.py` (run from repo root)

**Run it:**
```bash
cd /home/cp/gem5
python3 run_pending_var_check.py
```
Output is grouped by writer host component (the file you should edit
first), then by kind (`missing_m_u`, `missing_m_m`, `missing_u_u`),
then one line per (writer → reader, var) pair. Use `--seed=N` is NOT
needed — this is a static AST/DAG analysis, not a simulation.

**What it detects:**
- `missing_m_u` — a `CalleeIfcCL` method writes a `pending_*`/`next_*`
  variable that an `@update_once` block reads, with no
  `M(callee) < U(block)` constraint.
- `missing_m_m` — same pattern between two CalleeIfcCL methods.
- `missing_u_u` — same pattern between two `@update_once` blocks.

**Known limitations (do NOT treat every line as a real bug):**
1. **Cannot see propagated U<U constraints.** GenDAGPass converts
   `M(method) < U(block)` (where `method` is a CalleeIfcCL called by a
   sibling's `@update_once`) into `U(caller_block) < U(block)`. The pass
   sees the original `M`/`U` pair but not the propagation, so it reports
   a "missing" constraint that is in fact covered transitively. This is
   the largest source of false positives.
2. **Cross-component registered semantics.** When the writer and reader
   live in different host components, a 1-cycle delay is often
   intentional (CalleeIfcCL writes `pending_*` in cycle N, the
   `@update_once` reads it in cycle N+1, because `@update_once` blocks
   are scheduled after all CalleeIfcCL methods in the default schedule).
   In that case adding the suggested constraint creates a **cross-component
   U<U cycle** (Trap #14). Document with a NOTE comment and omit the
   constraint.
3. **Bidirectional read-write relationships (both methods read AND write
   the same state).** The pass detects only ONE direction of the
   read-write relationship — it picks one method as "writer" (the first
   write it encounters in AST traversal) and the other as "reader," then
   suggests `U(writer) < U(reader)`. When both methods read AND write
   the same state variable, this suggestion may be **backwards** — the
   correct direction follows the DATA FLOW (which write must be observed
   by which read), not the AST traversal order. Example (LSQ session
   2026-07-26): `up_once_l1_shift` and `up_once_force_ack_clear` both
   read AND write `state_l1_spec_shift_reg`. The pass sees `l1_shift` as
   writer and `force_ack_clear` as reader, suggesting
   `U(l1_shift) < U(force_ack_clear)`. The correct constraint is the
   REVERSE: `U(force_ack_clear) < U(l1_shift)` — force_ack_clear must
   clear the slot BEFORE l1_shift pops it (ADR §Q16: "pop is silent").
   **How to identify:** if the pass suggests `U(A) < U(B)` for a state
   variable that BOTH methods write, read both method bodies and trace
   the data flow. The correct direction is the one where the writer's
   output is observed by the reader's input — not the AST order.
4. **`.append()` and `+=` calls.** Earlier versions of the pass
   recorded both a read and a write for `pending_x.append(...)` and
   `pending_x[i] += 1`, producing hundreds of spurious `missing_m_m`
   violations between counter-incrementing methods. The current version
   treats these as write-only (AugAssign records only the write; the
   `.append` Call does not visit `node.func`). If you see a flood of
   `missing_m_m` lines on the same counter variable, the pass is stale.
5. **CLLineTracePass must wrap callees.** After CLLineTracePass runs,
   `callee.method.method` is replaced with a lambda, so
   `inspect.getsource` fails. The pass falls back to
   `callee.method.raw_method` (saved by CLLineTracePass). If you run the
   pass manually on a sub-component without applying CLLineTracePass
   first, you may need to skip the wrapper.

**Workflow (the one that produced the current constraint set):**
1. Run `python3 run_pending_var_check.py` and capture the output.
2. Start with the **same-host** violations in `missing_m_u` — these are
   the most likely to be real bugs (Trap #13). Add
   `M(s.<callee>) < U(<block>)` (and the matching `.rdy` lambda)
   in the writer's host component.
3. For each new constraint, immediately try to construct the model
   (`python3 run_pending_var_check.py` itself calls
   `DefaultPassGroup()`, which will raise `AssertionError` on a
   constraint cycle). If a cycle appears, see Trap #14 — split the
   `@update_once` block, OR if the cycle is cross-component and the
   1-cycle delay is intentional, remove the new constraint and add a
   NOTE comment explaining the registered semantics.
4. Leave cross-host `missing_u_u` and `missing_m_m` for last — most are
   false positives from limitation #1. Spot-check a few by reading the
   actual source, but do not bulk-add constraints.
5. After each batch of constraint changes, re-run the relevant block
   tests (FUPool, IEW, LSQParent, etc.) to confirm no regressions.

**False-positive baseline (updated 2026-07-24):** after registering
constraint cycles (Trap #16), the O3 model reports ~248 total / ~203
unique violations. The CSR `write->read` and FUPool `fu_operand->
up_fire` violations are GONE (same-cycle dependencies eliminated by
registration). Remaining violations are mostly cross-component
propagated U<U constraints (limitation #1) and data dependencies where
constraints are already added but the checker reports them regardless.

### 16. Register one stage to break cross-component constraint cycles

**The fundamental problem:** PyMTL3's `pending_*` buffers provide
same-cycle visibility (CalleeIfcCL writes, @update_once reads in the
same cycle). This is an optimization over real hardware, where each
pipeline stage has a 1-cycle register. When two components have
bidirectional `pending_*` dependencies (A sends to B, B sends back to
A), the same-cycle visibility creates a combinational loop.

**How to identify a real cycle (vs false positive):**
1. Run `python3 run_pending_var_check.py` to find violations.
2. Add the suggested constraint.
3. Run `python3 -c "from ... import O3CoreBareMetalTbCL; ... apply(DefaultPassGroup())"`.
4. If it raises `UpblkCyclicError`, it's a REAL cycle. If it succeeds,
   the constraint was just missing (add it and move on).

**The fix pattern (register one stage):**
1. Identify which `pending_*` variable creates the same-cycle dependency.
2. Keep the writer appending to `pending_*` (unchanged).
3. Add `@update_ff` logic: `state_* = pending_*; pending_* = []`.
4. Change the reader to read `state_*` (committed by @update_ff) instead
   of `pending_*` (same-cycle).
5. Do NOT add M<U or M<M for this pair - the @update_ff commit makes
   it unnecessary (@update_ff always runs before @update_once).
6. Add the constraint on the OTHER side of the cycle (now safe).

**Choosing which side to register:**
- Register the path where 1-cycle delay is tolerable (IQ dealloc,
  TLBI re-translation, DTLB response output).
- Do NOT register the path where same-cycle visibility is required
  (value bypass for operand read, scoreboard setReg).

**Verify NOTE comments against actual code:** during this session, we
found multiple NOTE comments that were factually wrong:
- "force_ack is called by WriteBack.up_process" -> actually called by
  `LSQParent.ic_squash` (CalleeIfcCL) via `IEW.up_control`.
- "tlbi_inv is called by LSQParentCL.up_process" -> actually called by
  `TLBIControllerCL` (separate component).
- "bypass reads registered state only" -> `bypass_query` ALSO scans
  `pending_completion_inserts` (same-cycle).
- "read always sees the OLD value" -> `CSRFile.read()` did write-
  forwarding from `_pending_writes` (same-cycle).

**Lesson:** never trust a NOTE comment without reading the actual code
it describes. The NOTE may have been correct when written but the code
changed, or the NOTE may have been wrong from the start. Always verify
by reading the method body and tracing the data flow.

### 17. Three patterns for breaking cross-component constraint cycles (LSQ session 2026-07-26)

Three cycles in the LSQ (A: LQ.insert/set_phys_addr, B: LQ.violation_check, C: SQ.forward_query) were resolved with three distinct patterns. Pick the pattern that matches your cycle's data flow, do NOT copy-paste the same fix to all three.

**Pattern 1 — Split @update_once into ordered phases (Cycle A).**
When parent's `up_process` calls a sub-block's CalleeIfcCL (`insert`, `set_phys_addr`) AND the same `up_process` also writes state the sub-block reads, the `U(parent.up_process) < U(child.up_process)` parent-child ordering creates a cycle. Fix: split `child.up_process` into phase1 (CalleeIfcCL processing — reads `pending_*` written by parent) and phase2 (continuation). Add `U(phase1) < U(phase2)`. Do NOT add `U(parent.up_process) < U(child.up_process)` parent-child ordering — it cycles. **Caveat:** if parent's `up_process` also writes sub-block state directly (e.g., squashed LDA marks `completed=True`), the parent must instead call a NEW CalleeIfcCL (`force_complete`) that buffers to `pending_*` consumed by phase1 — direct state writes would be overwritten by phase1's reset.

**Pattern 2 — Symmetric parent-child ordering (Cycle B).**
When sub-block A's `@update_once` calls sub-block B's CalleeIfcCL, and B's `@update_once` calls A's CalleeIfcCL, adding `M<U` on one side creates a cycle through the existing `U(A) < U(parent) < U(B)` chain. Fix: add symmetric `U(B) < U(parent)` ordering (mirrors the existing `U(A) < U(parent)`). This lets both CalleeIfcCL calls happen in the same cycle without parent having to choose an order. Verify the data flow is truly bidirectional before applying — false cycles come from assumed (not real) dependencies.

**Pattern 3 — Move the dependency to the reader's state (Cycle C).**
When sub-block A's `@update_once` mutates sub-block B's state in-place (e.g., LQ sets `SQ[idx].dependents` bit during `forward_query`), this is an R15 violation AND creates a cycle through `M<U` constraints. Fix: do NOT mutate the writer's state. Instead, store the dependency on the READER's state (LQ `waiting_sq_idx` field), and have the reader's `@update_once` check it against the broadcast `sq_idx`. The writer broadcasts unconditionally (no `any(dependents)` check), so dynamic dependencies get un-stalled. Bound the broadcast scan per cycle with a round-robin cursor persisted in `@update_ff` (match the load issue width — full queue scan is OK, but broadcasts per cycle are capped to `cfg_load_ports`).

**General lessons from this session:**

1. **@update_ff writes are NOT visible in the same tick.** `@update_ff` reads start-of-tick values and writes end-of-tick values. If a test asserts state that an `@update_once` block writes via `pending_*` → `@update_ff` commit, the test needs TWO ticks (one for the @update_once to collect, one for @update_ff to commit). If the test asserts state after one tick, the @update_once must write the state DIRECTLY (not via `pending_*` → `@update_ff`). This bit us on TLBI stale marking: `up_once_tlbi_stale_mark` collected indices into `pending_stale_mark_indices`, `@update_ff` applied them, but `has_stale_translation` wasn't `True` until tick N+1. Fix: apply markings directly in `@update_once` and add `U(scan) < U(mark)` so scan reads the OLD value (avoiding the cross-component cycle through DTLB→parent).

2. **PendingVarCheckPass does NOT detect dict field mutations.** `s.state_lq[idx]["has_stale_translation"] = True` is not flagged as a write to `state_lq`. So moving state writes from `@update_ff` (committed via `pending_*` list) to `@update_once` (direct dict mutation) does NOT change the violation count. Use the pass to find missing M<U/U<U constraints, but manually verify dict-field writes are in the correct `@update_once`/`@update_ff` layer.

3. **Fixed-size array scan: bound per cycle, not the scan range.** User requirement: "scanning the whole queue is OK, but the number of whole scans per cycle should be limited, which usually same as the corresponding load store issue width." Implement as: full `for offset in range(cfg_size)` scan, but break when `broadcasts_this_cycle >= cfg_load_ports`. Persist a round-robin cursor (`state_*` in `@update_ff`, `next_*` working copy in `@update_once`) so progress carries across cycles. This matches hardware (CAM port count = issue width).

4. **Same-tick registered semantics trap.** When you move a state write from `@update_ff` to `@update_once` to fix a 1-cycle delay, the write becomes visible in the SAME tick. If another `@update_once` block reads that state and feeds back to a parent component via CalleeIfcCL, you re-create the constraint cycle. Always pair the direct-write fix with a `U(reader) < U(writer)` constraint so the reader sees the OLD value and re-translates in the NEXT cycle.

5. **Constraint comments must be updated when the code changes.** We found stale comments saying "U(mark)<U(scan) REMOVED - mark now collects indices into pending_stale_mark_indices, @update_ff applies the stale marking" — but the code had been changed to apply directly in `@update_once`. The constraint was then re-added as `U(scan) < U(mark)` (reversed direction). Always update the comment block ABOVE the `s.add_constraints(...)` call to match the current code.

### 18. Add data dependency constraints, not AST-order constraints

**The principle:** `U<U` constraints between two `@update_once` blocks
should follow the **DATA FLOW** (which write must be observed by which
read), not the simple "writer before reader" rule that PendingVarCheckPass
suggests. When both methods read AND write the same state, the pass can
only detect one direction and may suggest the wrong constraint.

**When to apply this trap:**
- PendingVarCheckPass reports `missing_u_u` for a state variable that BOTH
  methods write (not just the one it labels "writer")
- The pass suggests `U(A) < U(B)` but the code already has `U(B) < U(A)`
- You're tempted to label the existing constraint as "intentional reverse"

**How to determine the correct direction:**
1. Read BOTH method bodies completely.
2. List every READ and every WRITE of the shared state variable in each method.
3. Identify which WRITE produces the value that the other method's READ must
   observe. That write → read direction is the correct `U<U` constraint.
4. If both methods read BEFORE writing (read-modify-write pattern), the
   constraint should order the method whose WRITE must be observed by the
   other's READ.

**Example (LSQ `up_once_l1_shift` vs `up_once_force_ack_clear`):**
- `force_ack_clear` reads `state_l1_spec_shift_reg[i]` (scan), writes
  `state_l1_spec_shift_reg[i]` (clear matching slot)
- `l1_shift` reads `state_l1_spec_shift_reg[0]` (pop), writes
  `state_l1_spec_shift_reg[0..-1]` (shift + clear push-side)
- Correct data flow: `force_ack_clear` writes (clears slot) FIRST, then
  `l1_shift` reads (pops slot[0]) — so `U(force_ack_clear) < U(l1_shift)`.
- PendingVarCheckPass sees `l1_shift` as writer, `force_ack_clear` as
  reader, suggests the REVERSE — which is wrong (would cause redundant
  `fu_early_complete` fire before the slot is cleared).

**Anti-pattern: "intentional reverse constraint" labeling.**
Don't label an existing reverse-direction constraint as "intentional
reverse" without verifying the data flow. The LSQ code had a comment
saying "intentional 1-cycle latency: force_ack_clear reads the OLD
value, then l1_shift writes the NEW value" — but both methods run in
the SAME cycle, and the constraint enforces write-before-read ordering,
not 1-cycle latency. The comment was wrong and has been corrected.

**When restructuring is better than a constraint:**
If the bidirectional read-write creates a TRUE cycle (adding either
direction causes `UpblkCyclicError`), then a constraint alone can't fix
it. Restructure instead:
- Merge the two methods (one method does clear-then-pop)
- Register one stage in `@update_ff` (1-cycle delay)
- Move the dependency to the reader's state (Trap #17 Pattern 3)

## Debugging Workflow for pyo3 Failures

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
`src/cpu/pyo3/docs/changes/o3_testbench/spike-trace-generation.md`.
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

## Project Status Tracking

**Maintain `src/cpu/pyo3/docs/status.md` as the single source of truth
for current project state.** This file lives OUTSIDE the skill — it is
project documentation, not skill metadata.

### When to update `status.md`

The `## Current Focus` section is a live status board. Update it at
THREE points in a session:

1. **At the start of every new task** — overwrite `## Current Focus`
   with a one-paragraph summary of the task you are about to begin
   (what test/bug/feature, which block, which spec/ADR it tracks).
   - **Before overwriting:** check whether the PREVIOUS focus is
     complete. If it is NOT (e.g., bug only partially fixed, test still
     failing, feature half-implemented), move the old focus paragraph
     to the `## Open Issues / TODOs` section first, prefixed with the
     date and a `[INCOMPLETE]` marker. Do NOT silently drop an
     incomplete task — the next session needs to know it is pending.
   - If the previous focus IS complete (bug fixed, test passes,
     feature landed), move it to `src/cpu/pyo3/docs/session_log.md`
     under the `## Historical Session Entries` section (prepend, with
     date) and then overwrite `## Current Focus`.

2. **On discovery of key information** — update `## Current Focus`
   mid-session when you discover something that changes the task's
   direction, scope, or root cause. Examples:
   - A "mispredict" bug turns out to be a missing constraint (update
     focus from "branch resolution bug" to "missing M<U constraint in
     FUPool").
   - A spec gap is found that requires user direction (note the gap
     and the pending question in the focus paragraph).
   - The root cause shifts from one block to another (update the
     focus to name the actual culprit block).
   - A previously-passing test starts failing (note the regression).

3. **At the end of the session** (whether the task is done or not):
   - If the task is COMPLETE: move the focus paragraph + a summary of
     what was changed (files, root cause, fix) to `session_log.md`
     under `## Historical Session Entries` (prepend, with date), then
     set `## Current Focus` to a one-line "Ready for next task" or
     leave it describing the just-completed work for the next session
     to overwrite.
   - If the task is INCOMPLETE: leave the current focus paragraph in
     place (it describes the in-progress work) AND add a `[INCOMPLETE]`
     entry to `## Open Issues / TODOs` with what remains.
   - Update the `Last updated:` header line with today's date and a
     brief session id.

### What goes in `session_log.md` vs `status.md`

- **`status.md` `## Current Focus`** — live, single-paragraph
  description of the CURRENT task. Overwritten at task start. Never
  accumulates history.
- **`status.md` `## Open Issues / TODOs`** — **OPEN items only.**
  Unresolved bugs, incomplete tasks (moved here from Current Focus),
  spec gaps escalated to the user. When an item is RESOLVED, it MUST
  be removed from this section and the resolution recorded in
  `session_log.md` (see "Resolving a TODO" below). Do NOT leave
  `### RESOLVED — ...` headers sitting in `status.md` — they bloat
  the file and obscure what's actually still open.
- **`session_log.md` `## Historical Session Entries`** — completed
  work archive. Prepend new entries (reverse chronological). Each
  entry: date, one-line summary, root cause, files changed, test
  results. This is the long-term history; `status.md` points here.
  Resolved TODOs land here as part of the session entry that closed
  them (with a "Resolves: <TODO title>" line).
- **`status.md` `## Test Status`** — current pass/fail/timeout
  table for the test suite. Updated after each full or partial run.

### Resolving a TODO

When a `## Open Issues / TODOs` item is fixed or otherwise closed:

1. **Remove it from `status.md` `## Open Issues / TODOs`** — delete
   the whole `### <priority> — <title>` block. Do NOT leave a
   `### RESOLVED — <title>` stub; the status board should only show
   what is still OPEN.
2. **Record the resolution in `session_log.md`** — either add a new
   session entry (if a distinct debugging/implementation session) or
   append a "Resolves: <TODO title>" line to the current session's
   entry. Include the root cause and the fix (files changed).
3. **If the resolution is non-obvious or a reusable pitfall**, also
   add it to the "Known Project Traps" section of this skill.

This keeps `status.md` concise — a reader scanning `## Open Issues
/ TODOs` sees ONLY work that still needs doing. History lives in
`session_log.md`.

### Keeping `status.md` concise

`status.md` is a status board, not a narrative. Keep it scannable:

- **`## Current Focus`** — ONE paragraph. If it grows past ~10 lines,
  move detail to `session_log.md` and leave a summary + pointer.
- **`## Test Status`** — tables only (PASS/FAIL/TIMEOUT + one-line
  notes). No prose. Long explanations go to `session_log.md` or an
  Open Issues entry.
- **`## Open Issues / TODOs`** — one short paragraph per item
  (symptom + next step). Multi-paragraph root-cause analysis belongs
  in `session_log.md`; the TODO just points at it.
- **`## Recent Changes`** — one-line pointer to `session_log.md`.
  Never accumulates entries.
- **`## Reference`** — links to session_log, skill, runners. Static.

If `status.md` grows past ~300 lines, audit each section for content
that should have moved to `session_log.md`.

### `status.md` format

```markdown
# PyO3 CL Model — Project Status

Last updated: <YYYY-MM-DD> (session: <brief id>)

## Current Focus
<one-paragraph summary of the CURRENT task — what test/bug/feature,
which block, which spec/ADR. Overwrite at task start; update on key
discovery; move to session_log.md or TODO at task end.>

## Test Status
| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | PASS | tohost=1 |
| rv64ui-p-addi | PASS | needs PYTHONHASHSEED=1 |
| ... | ... | ... |

## Recent Changes
Moved to session_log.md.

## Open Issues / TODOs
- [INCOMPLETE] <date>: <task moved here because it was not finished>
- <unresolved items, spec gaps escalated to user, etc.>

## Reference
- Historical session log: [session_log.md](session_log.md)
```

Keep entries concise — this is a status board, not a narrative. Append
to session_log.md rather than overwriting history.

## Running Tests

### Single ELF test

```
C:\Users\chenpeng\AppData\Local\Programs\Python\Python312\python.exe -m pytest ^
  "src\cpu\pyo3\pymtl3\o3-block-tests\Testbench\test_riscv_tests_isa.py::test_rv64ui_p[rv64ui-p-bne:branch not equal]" ^
  -v --no-header
```

Python 3.12 has pymtl3 installed at
`C:\Users\chenpeng\Documents\PyMTL3\pymtl3`. The default `python`
(Python 3.10) does NOT have it — always use the full Python 3.12 path.

### Smoke test (fast)

```
test_riscv_tests_smoke_add  # rv64ui-p-add only
```

### Stability check (5x runs)

Run sequentially, NOT in parallel. Two heavy pymtl3 simulations in
parallel cause extreme CPU contention and apparent hangs.

### Cycle budget

`DEFAULT_MAX_CYCLES = 200_000` in `test_riscv_tests_isa.py`. Most
passing tests finish in ~30s / a few thousand cycles. A test still
running after 5 minutes is almost certainly deadlocked.

## Pre-existing Known Failures (do not fix in passing)

None currently. (`test_double_beq_lifo_invalidation` was previously
listed here as a LIFO-invalidation deadlock in `rename_map_cl.py`, but
verification on 2026-07-24 showed it PASSES — both the integration test
across PYTHONHASHSEED 0/1/42/1337/99999 and the LIFO unit test
`test_checkpoint_restore_invalidates_younger`. The LIFO loop landed in
commit `70f092fd74`. Removed from this list; see Known Trap #4.)

Note: rv64ui-p-add and rv64ui-p-jal were previously listed here as
pre-existing MRET/trap failures but are now FIXED (commit 3273a617fc).
See `src/cpu/pyo3/docs/status.md` for the current test status.

## CL Discipline Reminders

- `_*` state is written ONLY in `@update_ff`
- `_next_*` is written by methods, committed by `@update_ff`
- `_pending_*` is written by CalleeIfcCL methods, applied in `@update_ff`
- Public accessors read from `_next_*` for same-cycle visibility
- `do_squash()` writes only to `_next_*`; `@update_ff` commits to `_*`
- IQ `pending_fu_real_completes` clearing belongs in `@update_ff`
  section 3c, NOT in `@update_once`

## References

- CL Block Specs: `src/cpu/pyo3/docs/block_spec_cl/`
- ADRs: `src/cpu/pyo3/docs/changes/<area>/adr/`
- CONTEXT glossaries: `src/cpu/pyo3/docs/changes/<area>/CONTEXT.md`
- Review reports: `src/cpu/pyo3/docs/reviews/`
- Project status: `src/cpu/pyo3/docs/status.md` (update after every session)
- Spike trace generation: `src/cpu/pyo3/docs/changes/o3_testbench/spike-trace-generation.md`
- Gold traces: `src/cpu/pyo3/spike-traces/<test-name>.trace`
- Spike install: `src/cpu/pyo3/spike-install/bin/spike`
- Project memory: `c:\Users\chenpeng\.trae-cn\memory\projects\-z-home-cp-gem5\project_memory.md`
- Built ELF binaries: `src/cpu/pyo3/riscv-tests/isa/rv64ui-p-*`
- Test runner: `src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/test_riscv_tests_isa.py`
- Testbench conftest: `src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/conftest.py`
