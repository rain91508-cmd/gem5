# Known Project Traps (do not re-discover these)

This file is a long-form reference of hard-won pitfalls in the PyO3 CL
model. The main [`SKILL.md`](SKILL.md) points here when a trap is likely
relevant; read the section that matches your symptom, not the whole file.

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

### 5. Don't add a parallel mechanism when an existing one already works — debug the existing one

**General principle.** Before introducing new functional logic to
clear / forward / squash / deliver / invalidate something, verify that
no existing path already holds that responsibility (possibly with a
bug). Adding a *second* mechanism:

1. Duplicates state that must now be kept coherent with the first —
   every future change has to touch both, or they diverge.
2. Hides the real bug in the existing path instead of fixing it, so the
   root cause stays latent and resurfaces under a different symptom.
3. Leaves a second, less-tested path that future maintainers (or
   sub-agents) will not know is redundant.

**Checklist before adding new logic:**
1. Is there an existing path with the same responsibility? (Search for
   the noun — "clear", "squash", "deliver", "invalidate" — before
   writing new code.)
2. If the existing path is buggy, is the bug cheaper to fix than the
   new path is to maintain? Almost always yes.
3. If both must genuinely coexist (e.g. push for delivery, polling for
   training), document *why* and which path owns which invariant, so a
   future reader does not "simplify" one away.

**Concrete instance — the IQ `entry_sq` bypass.** Squashed IQ entries
must wait for `all_srcs_ready` before issuing as NOPs. Do NOT add an
`entry_sq` bypass in select logic to "clear them faster" — the existing
lazy-squash path already handles it: producers deallocate first and
clear their own `consumer_mask` naturally, which retires the squashed
consumers without a second clearing mechanism. The bypass was added
instead of debugging why lazy squash appeared slow, then removed in
commit 992f5956fe once the existing mechanism was confirmed correct.
All IQ-squash ADRs (0033, 0034, IQ_Block_Spec.md §2.5.4) prescribe lazy
squash; the only "early-clear" wording lived in a stale "current code
state (gap)" section of ADR 0033 and was removed 2026-08-03.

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

### 9. REMOVED — rv64ui-p-add/jal are no longer pre-existing failures

This trap previously claimed `tohost=1341` (jal) and `tohost=1343`
(add) were PRE-EXISTING failures (the "known MRET/trap issue"). **This
is stale as of 2026-08-03** — both are now FIXED:

- **jal** — fixed by DEFECT C (GAP-02 decode-squash overwrite guard in
  `fetch_cl.py`); 10/10 seeds PASS.
- **add** — fixed by the W-ext `sext(...,32)` `compute()` fix (DEFECT
  D); 10/10 seeds PASS.

The old advice to "confirm with a `git stash` baseline before treating a
failure as caused by your change" still stands. But do NOT assume
jal/add are "supposed to fail" — they are now regression-sensitive, so a
jal/add TIMEOUT is a real signal that your change broke something.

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

**`PYMTL3_DETERMINISTIC_SCHED=1`** — enables deterministic scheduling in
both `SimpleSchedulePass` and `DynamicSchedulePass` via stable sort by
`(host_component, func_name, src_loc)`. This eliminates schedule-induced
nondeterminism entirely, making debug runs reproducible regardless of
`reset_test_state()` or `random.seed`. Use this when tracing a specific
failure across multiple runs — the schedule will be identical every time.
Without it, `random.shuffle` (default) or `deque.pop` (DynamicSchedulePass)
can produce different orderings, masking or revealing bugs at random.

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

6. **Constraints are SAME-CYCLE only — cross-cycle ordering is `@update_ff`'s job.** The `U(parent.up_process) < U(child.up_process)` anti-pattern in Pattern 1 is a special case of a broader rule: a constraint (M<U or U<U) declares combinational data flow *within one tick* (`@update_once` + CalleeIfcCL are combinational). It cannot and must not express a relationship that spans cycles — the `@update_ff` register boundary does that for free. Using a constraint to "serialize last-cycle's data before this cycle's data" is modeling a combinational loop where hardware has a register; the scheduler rejects it (`UpblkCyclicError`) or, if it slips through, produces wrong same-cycle ordering. For the full discipline + the correct fixes (M<U for same-cycle, U(phase1)<U(phase2) for in-cycle phases, `@update_ff` for cross-cycle), see `pymtl3-modeling` SKILL.md → `### 约束 (add_constraints)` → **约束的边界: 仅同周期数据依赖**.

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

### 19. Environment variables for schedule determinism (seeds cheat-sheet)

There are **four** seed-related env vars in this project. Only **three**
actually do anything. **`PYO3_SCHED_SEED` is a no-op** — it appears only
in markdown docs, never in any `.py` file. The doc claim "read at
`_run_one_test_worker.py:102`" is fabricated; that file does not exist
(anywhere in the repo). Do not use it.

| Env var | Read where (verified 2026-08-04) | What it does | When to use |
|---------|----------------------------------|--------------|-------------|
| `PYMTL3_SCHED_PERM_SEED` | `pymtl3_submodule/pymtl3/passes/sim/DynamicSchedulePass.py:96`; logged by `tools/sched_bisect/dump_sched_hq.py:84` | Forces a reproducible per-seed **permutation** of the update-block schedule. Implicitly enables deterministic scheduling (stable-sort base, then seeded `random.shuffle` of the sorted list). Same seed → byte-identical schedule; different seeds explore different legal orders. | **The primary knob for reproducing schedule-sensitive failures.** Use for seed sweeps and A/B comparison. See [SCHED_BISECT.md](SCHED_BISECT.md). |
| `PYMTL3_DETERMINISTIC_SCHED` | `DynamicSchedulePass.py:95`, `SimpleSchedulePass.py:66`, `tools/sched_bisect/pyo3_run_one.py:62` | Enables **deterministic scheduling** via stable sort by `(host_component, func_name, src_loc)`. No permutation — just a reproducible base order. Eliminates `random.shuffle` entirely. | Use when you want a reproducible schedule WITHOUT varying the seed (e.g., to confirm a fix is schedule-independent). `PYMTL3_SCHED_PERM_SEED` implicitly enables this. |
| `PYMTL3_SEED` | `tools/diag/commit_log.py:25` (default 42), `tools/sched_bisect/pyo3_run_one.py:59` (default 42), set by `tools/run_o3_trace.py:216` | Seeds Python's `random.seed()` at the **application level** (component reset test state, test infra). Does NOT control the PyMTL3 schedule pass. | Used by pyo3 tools for reproducible test-state RNG. `run_o3_trace.py --seed N` sets both `PYMTL3_SEED` and `PYTHONHASHSEED` to `N`. |
| `PYO3_SCHED_SEED` | **NOWHERE** (not read by any `.py` file — verified repo-wide) | **Nothing.** A legacy/harness knob that appears only in markdown docs. | **Do not use.** Use `PYMTL3_SCHED_PERM_SEED` instead. |

**Quick guide — which seed do I set?**

- **"This test sometimes hangs, sometimes passes"** → sweep
  `PYMTL3_SCHED_PERM_SEED=0..9` to find a failing seed, then bisect
  (see [SCHED_BISECT.md](SCHED_BISECT.md)).
- **"I want byte-stable reproducibility for tracing"** →
  `PYMTL3_DETERMINISTIC_SCHED=1` (or `PYMTL3_SCHED_PERM_SEED=0` for a
  specific reproducible permutation).
- **"A/B compare two code versions"** → use `PYMTL3_SCHED_PERM_SEED=<n>`
  (same `n` for both) OR `PYMTL3_DETERMINISTIC_SCHED=1`. **Never use the
  default schedule (det=0)** — it is PATH-DEPENDENT: the same
  byte-identical source at different directory paths produces stably
  opposite results, because the default "stable min-key tie-break"
  depends on `id()`/memory layout.
- **"I need reproducible test RNG (not schedule)"** → `PYMTL3_SEED=<n>`
  + `PYTHONHASHSEED=<n>`.

**Key lessons (from project memory):**

1. **`PYMTL3_SEED` alone does NOT make runs reproducible under det=0.**
   SCHEDHASH varied across runs even at `PYMTL3_SEED=0`/`PYTHONHASHSEED=0`
   (`random.shuffle` schedule). Use `PYMTL3_DETERMINISTIC_SCHED=1` for
   byte-stable schedules.
2. **`PYO3_SCHED_SEED` is NOT a real knob.** Every doc that mentions it
   should be treated with suspicion; the real knobs are the three
   `PYMTL3_*` vars above. The bisection playbook
   ([SCHED_BISECT.md](SCHED_BISECT.md)) uses `PYMTL3_SCHED_PERM_SEED`;
   `PYO3_SCHED_SEED` is a legacy/harness name that was never wired up.
3. **Default schedule (det=0) is PATH-DEPENDENT.** Always use det=1 or
   `PYMTL3_SCHED_PERM_SEED` for reliable A/B comparison.

### 20. M(m) edges are silently dead when m is called only through construct-local helpers

pymtl3's GenDAGPass propagates `U(a) < M(m)` edges only through method calls visible in
each block's OWN AST (`all_upblk_calls`). If the callee method `m` is invoked only inside
construct-local helper functions (e.g. `_do_squash`, `_do_update_step`), the call is
NEVER recorded, so the M-edge generates NO ordering — silently, with no warning.
Symptom: an "expressed" constraint has no effect; a same-cycle buffering order you
believe you pinned (e.g. BTB install via `U(up_bpu_comb) < M(s.btb_update_req)`,
bpred_unit_cl.py, found 2026-09-06) simply does not exist in the derived schedule.
Fix: express the ordering as an explicit U<U edge on the callee's dispatch block instead
(`U(up_bpu_comb) < U(s.btb.up_process)`), which enters `top._dag.all_constraints`
directly. Audit technique: dump the derived schedule (tools/sched_bisect/dump_sched_hq.py)
and check the pair you meant to order is actually in the order you need.
Found during the BTB install->visibility fix (session_log 2026-09-06); candidate fix for
the four equally-dead M-form edges (`cpred.update_hist_req`, `cpred.train_req`,
`cpred.squash_to_req`, `btb_update_req`) is deferred pending a PendingVarCheckPass
baseline decision.

### 21. Hand-rolled `git show … > file` loops inside `wsl -e bash -lc "…"` silently write ZERO-BYTE files

Building a baseline copy by looping over changed paths inside a `wsl -e bash -lc "…"`
one-liner is a trap: the nested quoting mangles `$f` / `${f#prefix}`, so `git show` is
invoked with an empty path and the redirection creates an **empty** file. Worse, the
obvious verification (`diff <(git show <rev>:$f) "$DEST/$rel"`) mangles the same way and
compares **two empty streams**, reporting `OK` for every file.
Symptom: `ImportError: cannot import name 'O3CoreBareMetalTbCL' from 'o3_testbench.…'`
for a class that is plainly present in the file — because the file is 0 bytes.
Fix: do the overlay from a Python helper (subprocess + explicit `len(data)` check +
byte compare against `git show` output written to a temp file), and always assert
`wc -c > 0`. Reusable helpers: `src/cpu/pyo3/sa-revert-group.py` (group setter,
byte-verified, rejects zero-length). Found 2026-09-11 while building the
`sa-vand-base-pymtl3` A/B baseline.

### 22. Perf-regression attribution: byte-exact baselines, ONE injection state, and never equate squash count with cycle cost

Four independent lessons from the `rv64ui-v-and` attribution (2026-09-11,
`docs/superpowers/plans/2026-09-11-plan-set-vand-perf.md`):

1. **A hand-reverted "pre" copy is not a baseline.** Such a copy accumulates drift
   (hand-rebuilt files after a diagnostic-strip accident, leftover diagnostics). One such
   copy measured 45451 (= 2.28x canonical) and produced a whole session's false conclusion
   that "the regression is not in this commit". The true baseline was 19901 = 1.0x. Only a
   **byte-identical reconstruction** of the commit (revert exactly `git diff <rev> HEAD`,
   then `cmp` every file against `git show <rev>:<path>`) is a trustworthy reference.
2. **Injected diagnostics perturb the cycle count.** Adding an env-gated diagnostic (even
   default-OFF) to a *scheduled* CL module changes the deterministic schedule — measured
   +3 cycles on the baseline and +23 on HEAD here. **All arms of an A/B sweep must be
   measured in ONE injection state**, or the deltas are noise.
3. **Cycle count does NOT track squash count.** An arm with **1648** squashes ran *faster*
   (42991) than one with **949** (47772). Attribute CPI directly (NOCOMMIT fraction,
   non-squash cycle count) — never size a regression as `squashes × cycles-per-squash`;
   that arithmetic was published once and was self-refuting (942 x 51.9 = 48900 > 47795).
4. **A coarse squash-source flag lies.** `dec_bpu_squash` also fires on commit/resolve cpred
   corrections, so attributing by flag produced "942 decode-origin squashes" where direct
   instrumentation of the firing site gave **27**. Instrument the site, not the flag.

Corollary for coupled regressions: if `revert group X` recovers only ~10 % while
`revert everything` recovers 100 %, the effect is coupled — switch from backward
elimination to a **forward cumulative bisect from the exact baseline** and look for
non-additivity (`base+G4` alone = 83 % of the gap *and* `base+{G1,G2}` alone = 90 %,
while `base+{G1,G2,G4}` ≈ the latter) to identify substitute levers.

### 23. A predictor can be trained perfectly and still predict nothing — check TRAIN-INDEX vs READ-INDEX

The trap: a regression looks like "the branch was never installed / never trained", you check the
install and train paths, they are all present and firing — and you conclude "the mechanism exists,
so it must be something else". The real fault is that the **index written is not the index read**,
so the training is a no-op.

Seen on `rv64ui-v-and` / `460efd022e` (2026-09-11): the direction predictor's counter was
saturated to fully-taken **at index 3299** while **all 572** predict-time lookups of the same
branch read **index 2144 with counter 0**. Globally: 91 distinct `(pc, idx)` trained vs 498 read,
**overlap 1**; **2/922 (0.2 %)** of trains landed on any later-read `(pc, idx)`; **99.8 %** of
lookups (15234/15267) read counter 0. ⇒ the predictor had effectively no direction state at all.

Rules that follow:

1. **Measure the pair, not each side.** Log the lookup `(pc, ghr, idx, counter, taken)` AND the
   train `(pc, bb_idx, ghr, idx, counter_before, taken)`, then compute the **overlap of the
   trained vs read index sets**. "Train count > 0" proves nothing.
2. **A lookup is only reachable on a BTB hit** — so a lookup count *is* a BTB-hit count. If a
   branch is looked up, the install already landed; stop hunting for a missing install.
3. **When `gshare`-style GHR indexing is involved, audit the TWO GHR representations**: the
   running register used to *read* (`_state_ghr`, advanced speculatively once per predicted
   branch) and the checkpoint chain used to *write* (stored at lookup). They must be
   bit-identical; nothing in the code enforces it. An ADR's "consumer audit" that only checks
   the readers of a checkpoint has **not** checked this pair.
   **CONFIRMED CAUSE (2026-09-11, `rv64ui-v-and` 2.40×):** the checkpoint payload was changed from
   the read value (`ghr = _state_ghr[tid]`) to a derived one
   (`ghr = (_state_ghr[tid] << 1) | (counters[idx] >= 2)`).
   **Measured decomposition — do not generalize the wrong half:**
   - *conditional*: the stored bit and `pred_taken` are the **same variable**
     (`pred_taken = cond_taken`, `bpred_unit_cl.py:1104`) → **1709/1709 agree**. The conditional
     store is NOT the bug.
   - *unconditional* (jal/jalr/ret): `pred_taken` is forced `True` (`:1101-1102`) while the store
     still appends the *conditional* counter's opinion — a counter indexed at the uncond branch's
     own PC, which **never trains** (an uncond branch never mispredicts), so it is permanently 0.
     → **13555/13555 disagree = 88.8 % of all predictions**: the row gets bit 0 while the register
     shifts in 1.
   Net: the checkpoint a branch will TRAIN with equals the GHR it READ with in only **10.2 %** of
   predictions (1559/15264; 3.5 % for conditionals). Because `_do_train` writes the checkpoint value
   back into `_next_ghr` before replaying, the offset is re-injected on every squash — the register
   becomes a **fixed point** that never advances (`read == (train << 1) | 1`, constant in 512/572
   predictions of the hot branch).
   **Spec anchor (`BPredUnit_Block_Spec.md` §3.3 `predict()`) — the spec has ONE direction bit.**
   Phase 1: `uncond ← (branch_type is unconditional); if uncond: condPred ← true; predTaken ←
   condPred`; Phase 3: `cPred.updateHistories(tid, pc, uncond, predTaken, target, condHistIdx)`.
   Both the GHR shift *and* the checkpoint must consume that same post-override bit. A consumer that
   instead re-reads `counters[idx]` has forked it — that is this bug.
   **Do NOT "fix" it by excluding unconditional branches from the GHR.** ADR-0013's Revision
   (2026-09-05) makes *all-branch GHR over BTB-visible branches* the **policy of record** ("visible
   branches — taken or not-taken — shift their direction bit"; the operative invariant is that
   **BTB-invisible** branches must not shift). An uncond BTB hit is visible and taken ⇒ it shifts a
   **1** under both the original taken-only decision and the revision. Narrowing the policy to
   conditional-only is an **ADR-level change** requiring a superseding ADR + a §3.3 spec edit, and it
   moves every conditional index — re-measure as a whole, never assume it is better.
   **Role assignment — settle this before blaming the row index.** The row a branch trains with is
   **not** the one it just allocated; it is its **own BB's** row, allocated by the **previous ending
   branch** (`bpred_unit_cl.py:1292` returns the hist tail as `bpu_predict_bb_idx`; the new
   checkpoint rides on the `prealloc_target` row for the *next* BB, `:1299-1322`). So "the train
   reads a checkpoint another branch wrote" is **correct ADR-0023 design**, not the bug — measured
   512/512 trains on the hot branch used the row written by the immediately preceding branch.
   **Fingerprint of the closed loop.** When the stored bit comes from the *counter table* while the
   register is advanced by `pred_taken`, the train index sits one bit off the read index; the
   counter at the read index is therefore never trained, stays 0, and `counters[idx] >= 2` keeps
   answering not-taken — so the next store appends 0 again. Measured: **15266/15267 rows stored bit
   0** and 79.4 % of adjacent pairs disagreed by exactly that bit. A near-constant stored bit is the
   signature: the counter is reading its own untrained state, not the branch's history.
   **Dominant reason comes first:** 88.8 % of the predictions are **unconditional** branches, and
   those always store 0 — so a "stored bit is nearly always 0" reading is explained by branch
   composition alone, and must be split by class before any conclusion is drawn.
   **Recipe for the split:** instrument the *prediction* site and log per branch
   `{pc, is_uncond, counter_bit, pred_taken, target_provider, ghr, own_checkpoint_idx,
   own_checkpoint_ghr, own_checkpoint_ghr == ghr}`. The last field is the invariant that matters
   ("the row I will train with carries the GHR I am reading with") and it needs no timing inference.
   **Diagnostic recipe:** log at BOTH ends — at the checkpoint alloc, record `{slot: value}`; at the
   train, compare the read-back against the recorded value. If they match, the *value* is wrong (a
   source/writer bug); if they differ, the slot was recycled (a lifetime bug). Here 720/720 matched,
   which is what ruled out recycling in one run. Note the checkpoint index is a **direct storage
   slot**, not a linked-list position (`StorageManager.get_by_index` → `_state_data[idx]`), so
   lifetime bugs are plausible in principle and must be tested, not assumed.
   **Fix direction:** one direction bit, one chain — the checkpoint payload and the register advance
   must be produced by the same event with the same bit.
4. **Verify the PC key separately.** Here it was *not* the bug — both sides used `_last2byte_key`
   (confirmed numerically: `(lookup_pc>>shift) & 0xFFF == (train_pc>>shift) & 0xFFF`). Do this
   check first; it is cheap and it eliminates a tempting wrong answer.

Tooling: `src/cpu/pyo3/sa-vand-lookup-probe.py` (idempotent inject / `--strip`) and
`sa-vand-lookup-analyze.py` (overlap report); `sa-vand-slot-trace.py` (records `{slot: value}` at
alloc and diffs it at train — the more decisive of the two). All are gshare-specific in their
anchors but the pattern — log both ends of a table access and diff the key sets — is the general
lesson.

### 24. Windows-side tooling silently rewrites the WSL source tree with CRLF — the diff explodes

**Symptom.** `diff -u pymtl3/o3/gshare_cl.py sa-<problem>-pymtl3/o3/gshare_cl.py` prints the
**entire file** as removed and re-added (`-line` / `+line` pairs that look identical), and the
`git diff HEAD` review surface for the merge becomes unusable. A change that touched 4 lines appears
to touch 2 200.

**Cause.** A file in the WSL tree was written by a Windows-side writer — PowerShell
`Set-Content`/`Out-File`, a Windows `python.exe`, or any editor that defaults to CRLF. The
canonical tree is pure LF, so every line now differs by one invisible byte.

**Diagnose in one command** (WSL python, no heredoc):
`python3 -c 'd=open("PATH","rb").read(); print(d.count(b"\r\n"), d.count(b"\n"))'` — equal
non-zero counts on BOTH = CRLF contamination.

**Rules.**
1. **All execution goes through the host-appropriate path** — on a Windows host that means
   `wsl -e bash -lc "…"` for every command; a Windows-side shell is also what produces the
   zero-byte/heredoc failure of TRAPS #21. See `IMPORTANT.md` → "Execution environment".
2. **Write files with the file-editing tool on the `Z:\home\cp\gem5\…` path** (it writes LF and is
   the same file WSL sees); if you must generate a file from inside WSL, use a WSL python script
   and then verify the byte content.
3. **Verify before reporting / merging:** CRLF count 0 on every touched file, and
   `diff --strip-trailing-cr` for the semantic change set. `diff --strip-trailing-cr -u A B | grep '^[+-]'`
   is the review surface when line endings are suspect.
4. **Normalize (mechanical, no semantic change)** with a WSL one-liner before merging:
   `python3 -c 'import sys;p=sys.argv[1];d=open(p,"rb").read().replace(b"\r\n",b"\n");open(p,"wb").write(d)' <file>`
5. The main agent owns the merge, so contamination found at review time is **not** a reason to
   re-do the implementation — normalize, re-diff, then merge the semantic hunks only.

## Trap #25 — A "read-only" probe can change behaviour on a DIFFERENT tree

**Symptom.** You run an env-gated logging probe (prints / appends to a file, touches no model
state) on tree A and confirm it is neutral (identical cycles and counters with and without it).
You then run the *same* probe on tree B and the numbers move — sometimes a lot. Because the
probe "only logs", you assume tree B's numbers are real and attribute the difference to the model.

**Measured instance (2026-09-12, `rv64ui-v-and`).** The squash-census probe
`sa-vand-squash-hist.py` is *exactly* neutral on the ADR-0042 fixed tree — 20874 cycles / 367
squashes both with and without it. On the pre-regression baseline `12a023909b` the same probe
gives **19825 / 334** while the clean tree gives **19901 / 412** — a −0.4 % cycle and **−19 %
squash** shift, and it reproduces deterministically. It is *not* a `__pycache__` artifact: the
contaminated run reproduces identically after `find <copy> -name __pycache__ -prune -exec rm -rf`.

**Rules.**
1. **Probe neutrality is a property of (probe × tree), not of the probe.** Re-verify it on every
   tree you compare — run clean, run instrumented, diff cycles *and* the counters you plan to
   quote. A probe validated on the tree you are fixing says nothing about the baseline.
2. **Never quote a composition/census from a tree where neutrality was not verified.** Either
   re-derive it with a probe that is neutral there, or label it explicitly as indicative and say
   which way it is skewed.
3. If two trees disagree and one of them was only ever measured with a probe, **re-run the clean
   measurement first** — do not start a root-cause hunt on a number the probe may have moved.
4. Cheap discriminator: if the probe is on, does the *named counter* you trust (e.g.
   `all_squashes`) also move? If yes, the probe perturbed behaviour, not just observation.

**See** `docs/reviews/review_2026-09-12-vand-residual-squash-census.md` §5 for the full table.

## Trap #26 — Authoring env-gated probes in pymtl3 update blocks: the five ways they fail silently

**Symptom.** You add a few lines to a model file to observe or assert something, `py_compile` passes,
and the run either crashes with an opaque AST error, or — worse — reports nothing at all and you
conclude "the invariant holds".

**Measured instance (2026-09-12, checkpoint pair/alignment/FTQ campaign).** Five distinct failures,
each costing a run:

1. **`del lst[:]` inside `@update_ff` is rejected.**
   `TypeError: Wrong ast node context <class 'ast.Del'>` from `pymtl3/dsl/AstHelper.py::visit_Subscript`
   — pymtl3 walks the block's AST and has no case for `Delete`. Use `lst.clear()` (a `Call`, fine).
2. **A nested `def` inside an update block breaks pymtl3's source rewriting.**
   `IndentationError: unindent does not match any outer indentation level (<unknown>, line N)` —
   the failure is reported against a *synthetic* file (`<unknown>`), so the traceback does not point
   at your function. Inline the logic (duplicate the loop for each case) instead of a local helper.
3. **`import os` inside an update block is fine** (unlike the two above) — the standard shape is
   `if os.environ.get("PYO3_XXX") == "1":` at the top of the injected block, with the whole body in
   `try/except Exception: pass` so an instrumentation fault can never change model behaviour.
4. **Stripping must delete WHOLE marker lines, and you MUST re-run after stripping.**
   A stripped helper (`_vand_ca_cr`) left a *reference* to it in a non-probe line (the promo-tail fix),
   so `py_compile` passed, `grep -c '_vand_ca_cr'` was 0, and the tree only failed at runtime with
   `NameError` in `_do_squash`. Grep for the helper name *without* the marker, and always re-run the
   test after `--strip` (a compile check does not execute the path).
5. **`cPred_train_pc` is the last-2-byte KEY, not the branch PC.**
   Joining a predict-site log to a train-site log by raw `pc` gave **326/326 no-reference**; the train
   field carries `_last2byte_key(pc, inst_size) = (pc + inst_size - 1) & ~1` (all TR keys were exactly
   `pc+2` for 4-byte instructions). Key BOTH sides by the same transform, or the join silently
   produces "no data" instead of an error.

**Handy facts for read-only probes from a grandparent (e.g. BAC).** Calling a grandchild's callee
ports works and is the cheapest way to observe predictor state without new plumbing:
`s.bpu.cpred.chkpt.head(tid)` / `.next_ptr(idx)` / `.get_by_index(idx)` / `.chkpt_ghr_at(tid, idx)`
(what training will read) and `s.bpu.cpred.curr_ghr(tid)` (= `_state_ghr[tid]`, the live committed GHR).

**See** `sa-vand-chkpair-probe.py`, `sa-vand-tralign-probe.py`, `sa-vand-ftqchk-probe.py`; and
Trap #25 for the neutrality rule that still applies to every one of them.

## Trap #27 — An assertion downstream of a buffered write reads the PRE-write value (and extra buffer reads move the schedule)

**Symptom.** You add a correctness assertion at a downstream point in the pipeline (e.g. FTQ
insertion) against a value that some upstream block updated *this same cycle*. The assertion fails
in a small, stable, PC-concentrated set. You classify it as a design defect and start hunting.

**Measured instance (2026-09-12, `rv64ui-v-and`, three assertions live).** The FTQ-handoff assertion
`chkpt_ghr_at(tid, bb_idx) == curr_ghr(tid)` failed **271 / 4545** inserts, concentrated on 31 PCs
(trap-handler + boot). Adding one extra field to the probe — "is there a write buffered for this
slot this cycle, and what value does it carry?" — split it perfectly:

| committed read | effective read (pending write wins) | pending write this cycle | count |
|---|---|---|---|
| equal | equal | no  | 4250 |
| **differs** | **equal** | **yes (carries exactly `live`)** | **271** |
| equal | equal | yes | 24 |

All 271 "failures" are the same-cycle heal (`bpred_unit_cl.py`, round-2 route 1: write the live GHR
into a stale inherited checkpoint). Its write goes through the StorageManager's pending
`write_entry` buffer and is committed by that SM's `@update_ff` at the end of the cycle, so a reader
in the same cycle still sees the stale entry. **Against the effective value the assertion holds
4545/4545 = 100 %**, and in strict mode (raise on mismatch) it runs the whole test without firing.

**Rules.**
1. Before declaring a defect, ask **who writes this state and when**. If the writer buffers and the
   commit happens in `@update_ff`, a same-cycle reader is *supposed* to see the old value; compare
   against the **effective** value (pending buffer if present, else committed) or accept the lag.
2. Same for identity/alloc: a slot allocated this cycle is not visible until commit
   (`_pending_pa_*`). If you cannot read that buffer without side effects (see rule 3), make the
   check **vacuous** for that case (skip) rather than failing it — and say so explicitly.
3. **"Read-only" does not mean neutral.** Adding reads of internal buffers inside an `@update_once`
   block changes pymtl3's inferred read set / schedule: the same probe with two extra buffer scans
   moved the test from **20737 → 20184 cycles** (deterministic), while the same probe *without* those
   reads reproduced 20737 exactly. Prefer making a case vacuous over adding model-state reads to an
   update block, and always re-verify cycles **and** the counters you quote (Trap #25).
4. A strict assertion is only landable once every class of "failure" has been explained. 271 → 0 by
   *understanding*, not by loosening the check.

**See** `sa-vand-ftqchk-probe.py` (`eff` / `pend` / `eqeff` fields, `PYO3_VAND_FTQC_STRICT=1`);
evidence `docs/reviews/vand_ftqchk_eff_2026-09-12.txt`.

## Trap #28 — A probe's exact SOURCE LAYOUT is part of the experiment (same semantics, different cycles)

**Symptom.** A probe is neutral on a tree (identical cycles/counters with and without it). You then
edit the probe — touching only a *condition* and a `raise` message, nothing the model can read —
re-inject, and the tree now runs **deterministically at a different cycle count**. You attribute it
to the thing you last touched and start "fixing" the model or the probe.

**Measured instance (2026-09-12, `rv64ui-v-and`, three assertions injected).**

| state | cycles | `cpred_predicted` / `all_squashes` |
|---|---|---|
| clean copy (no probes) | **20737** | 1185 / 353 |
| probes injected, layout A | **20737** | 1185 / 353 |
| probes injected, layout B (only a `if`-condition + raise text edited) | **20184** | 1164 / 341 |
| layout B, `PYTHONHASHSEED=0` (twice) and `=1` | **20184** each | — |

Reverting the condition edit did **not** restore 20737, and hash randomization was ruled out
(seeds 0/1/`<unset>` all identical), so the differentiator is the injected block's **layout**
(line layout/byte offsets of the update-block source), not its semantics. pymtl3 caches update-block
AST metadata (`_cache_func_meta`) and derives scheduling from it; a layout change evidently moves
edges between `@update_once` blocks.

**Rules.**
1. **Verify neutrality on the exact injected revision** — a "neutral" probe is neutral for one
   byte-layout, not for the idea. Re-verify after ANY edit, including comments and conditions.
2. When you must compare model numbers, **strip the probes** and measure the clean copy; never
   compare a cycle count taken with probes against one taken without.
3. Keep injected blocks **as small and as stable as possible**; each strip/inject cycle is a new
   layout, so batch edits into one revision instead of iterating inside the block.
4. If cycles move after a probe edit and none of the reads you added are model state, suspect the
   layout before suspecting the model.

**See** `sa-vand-ftqchk-probe.py`, `sa-vand-chkpair-probe.py`; Trap #25 (probe × tree) and Trap #27
(buffered-write visibility) are the companion rules.

## Trap #29 — `_find_in_next_data_upd` returns the FIRST match while the commit applies the LAST (same-slot multi-update reads stale)

**Symptom.** A checkpoint slot is written correctly *at creation* (verified by logging every
`write_entry`), yet a reader — sometimes in a *later* cycle — still sees a stale payload, and a
downstream consumer (the squashed-train GHR restore) trains at the wrong index. You suspect the
writer, then slot aliasing, then the heal; all ruled out.

**Measured instance (2026-09-12/13, `rv64ui-v-and`, heal disabled, FIXC+FIXE).** 108 / 3829
adoptions read a stale ck payload. Logging every `write_entry` (`sa-vand-welog-probe.py`) and
computing the **latest event** (alloc-data or write_entry) on the adopted slot proved
**108/108: the last event carries exactly the live GHR**, yet the committed read returns the
older alloc payload. Root cause: `StorageManager._find_in_next_data_upd` scans the
`_next_data_upd*` buffer **forward and returns the first match**, while the `@update_ff` commit
applies the buffer **in order, so the last write wins**. The cpred cold path allocates a slot
(`chkpt_alloc_ghr`, payload = live-at-that-moment) and then rewrites it in the same cycle (the
A1-v2 payload swap), so any same-or-later-cycle reader of the *buffer* path gets the stale first
entry. Fix (`sa-vand-fixg.py`): scan the buffer **backwards**. Result: adoption invariant
**3829/3829 = 100 %** with the heal removed, `cycles` unchanged (19255), all structural
assertions green.

**Rules.**
1. When a buffer is applied "in order, last wins" at commit, every reader of that buffer must
   also take the **last** match — first-match reads are a latent semantics split between the
   read path and the commit path.
2. To diagnose "written correctly but reads stale", log the *writer events* (alloc-data +
   `write_entry`) per slot and compare the **latest event's value** with the committed read;
   a mismatch localizes the defect to the read path, not the writer.
3. A same-cycle heal/update can *mask* this class: run the experiment with the compensating
   writer disabled (`PYO3_VAND_FIXC_NOH=1`) or the mask becomes self-fulfilling evidence
   (the `pw=1` you observe is the heal's own write).

**See** `sa-vand-fixg.py` (the fix), `sa-vand-welog-probe.py` (the diagnostic),
`sa-vand-refetch-probe.py` (`pw`/`pa`/`eff`/`eqeff` fields); Trap #27 is the same-day companion.

## Trap #30 — A model-tree copy is NOT honored by the block-test conftests (and a run can look green against the wrong tree)

**Symptom.** You set `PYO3_PYMTL3_COPY` to your isolated copy, run pytest from a block-test
directory, and get results that are inexplicably identical to canonical — including for a fix you
just made. Or: your fix appears to do nothing, because nothing you changed was ever loaded.

**Cause.** `PYO3_PYMTL3_COPY` is honored by the **pyo3 tools** (`tools/run_o3_trace.py`,
`sched_bisect/pyo3_run_one.py`, `diag/commit_log.py`), which read the variable and prepend the copy
to `sys.path`. The **block-test conftests do not read it at all.** Each `o3-block-tests/<Block>/conftest.py`
resolves the model tree from *its own file location*:

```python
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")   # -> <pyo3>/pymtl3
```

So `pytest` run from `pymtl3/o3-block-tests/Testbench` loads **`<pyo3>/pymtl3`** — canonical —
regardless of the environment variable.

**Measured (2026-09-22, req-4 row-release campaign).** With
`PYO3_PYMTL3_COPY=<pyo3>/sa-btbend-pymtl3`:

```
conftest _o3_dir   = /home/chenpeng/gem5/src/cpu/pyo3/pymtl3      -> CANONICAL
import o3.bpred_unit_v2_cl -> .../pyo3/pymtl3/o3/bpred_unit_v2_cl.py   (is copy? False)
```

`grep -rn PYO3_PYMTL3_COPY pymtl3/o3-block-tests/*/conftest.py` returns **nothing** — no test
conftest honors the variable.

**Rules.**
1. **Verify the loaded path, never the environment.** Print the module's `__file__`
   (`import o3.bpred_unit_v2_cl as m; print(m.__file__)`) — before trusting any test result run
   against a copy. `run_o3_trace.py`'s `[pymtl3] using COPY :` line is a *tool* guarantee, not a
   *test* guarantee.
2. **To test a copy, run pytest from inside the copy** (`<copy>/o3-block-tests/<Block>`), where the
   conftest's relative resolution lands on the copy's own `o3/`. Never from canonical's test tree.
3. This is the same class as **Trap #25** (a probe can change behaviour on a different tree) and the
   fourth probe/tree-binding instance of that campaign: binding a probe to the wrong port produced a
   confident wrong number three times, and this variant produced a confident *canonical* number while
   a copy was believed under test.

**See** `pymtl3/o3-block-tests/Testbench/conftest.py:19-25`; `tools/run_o3_trace.py:56-59`.

## Trap #31 — Pairing by PC compares ACROSS dynamic instances; and a `CalleeIfcCL` binds nothing

**Symptom.** You observe `X` at one hop and `Y` at another for "the same
instruction" and conclude a value was lost in propagation. The probe records
nothing at all, or records fewer events than the design clearly produces, and you
conclude the path is dormant.

**Two failures, both hit in one dispatch (2026-09-22, req-4 attribution campaign):**

**1. PC pairing compares different dynamic instructions.** A finding claimed
instruction `0x800000d0` commits with `bb_idx = 0` while its fetch attribution is
`1` — a "propagation loss". Both values were real, but they belonged to **two
different dynamic instructions at the same PC**:

- seq **205** — fetched from FT `[0x800000d0,0x800000e0)`, `bb_idx = 0`, **commits**.
- seq **41** — fetched from FT `[0x800000c0,0x800000e0)` (an FT that *spans* the
  branch), `bb_idx = 1`, **squashed at cycle 89, never commits**.

Joined by PC they look like one instruction disagreeing with itself. Joined by
**seqnum** (dynamic instance) they are two instructions, each internally
consistent — and a full sweep showed `fd_inst_bb_idx == rob.bb_idx ==
ftq_bb_idx` **473/473, 0 mismatches**.

**Rule:** pair hop-to-hop observations by **dynamic instance (seqnum)**, never by
PC. A PC that is re-fetched after a squash (or in a loop) yields multiple
instances with legitimately different BB attributions. Repeating `bb_idx` per PC
over time is **correct slot reuse**, not a defect.

**2. A `CalleeIfcCL` is the block's INPUT — hooking it records nothing.** Three
bindings failed in a row before one worked:

| attempted hook | why nothing was recorded |
|---|---|
| `fetch.fetch_to_decode` | it is the **CallerIfcCL**, but the callee body is invoked elsewhere; wrapper not on the call path |
| `decode.fetch_from` | **CalleeIfcCL** — Decode's input; the caller does not dispatch through the wrapper |
| `bac.tick_req_ifc` | **CalleeIfcCL** — BAC's input; checking `ftq_insert_valid` on it finds no such field |
| **`bac.ftq_insert`** | **CallerIfcCL — WORKS** (995 FT inserts recorded) |

**Rule:** to observe what block A sends, hook A's **`CallerIfcCL`** (the egress).
Hooking the peer's `CalleeIfcCL` (the ingress) does not intercept the call.
Verify a probe is live by asserting it records a non-zero count *before*
interpreting any zero.

**See** the F-63 refutation in `docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md` §11;
Trap #30 and Trap #25 are the same campaign's tree-binding variants. **Sixth
binding-class instance in this campaign** — the pattern that keeps recurring is
"a confident conclusion drawn from a probe that was not measuring what its author
believed".

## Trap #32 — `py_compile` green but elaboration explodes: nested `def` inside an `@update_once`, and construct-local helpers called from module-level functions

Two failure modes that pass a whole-file `py_compile` yet blow up at
`dut.apply(DefaultPassGroup())` / first tick (P7 campaign, 2026-09-26):

1. **A nested `def` inside an `@update_once` body breaks PyMTL3's update-block
   AST transform** (`pymtl3/dsl/ComponentLevel3.py` rebuilds the block's source
   with its own printer and mis-indents statements AFTER the nested def).
   Signature: `EXC IndentationError: unindent does not match any outer
   indentation level (<unknown>, line N)` during `construct` — the traceback's
   frame above is `ComponentLevel4.update_once`. **Rule:** update-block helpers
   go at **construct level** (the `_in_sre_union` / `_p7_boundary_pos` idiom),
   never nested inside the block. To get a swallowed traceback out of
   `pyo3_run_one.py` (it prints only `EXC ...`), replicate its construction +
   `dut.apply(DefaultPassGroup())` in a `python3 -c` with `traceback.print_exc`.
2. **A module-level function (`def f(s, ...)` at col 0, e.g.
   `_fill_head_inst`) cannot see construct-local helpers** (they are closures
   over `construct()`'s locals). Signature: `NameError: name '<helper>' is not
   defined` at first tick. **Rule:** expose construct helpers on `s` (`s._h =
   _h`) and call `s._h(...)` from module-level code.

## Trap #33 — a commit-log diff can under-print N-wide commit; check the sampler before believing a wrong-stream claim

Discovered 2026-10-03 while gating a BTB bank split (#52 → #53, closed no-defect).

**Symptom.** Two configurations of the SAME model, compared through
`tools/diag/commit_log.py`, produce different retire COUNTS on a deterministic ELF — one
reports 242 committed instructions, the other 322 — and BOTH end `# HALTED exit=1`. The
missing entries are one instruction after each taken-redirect boundary, which reads
exactly like "a redirect landed one instruction past its target", i.e. like a functional
defect that a config knob can reach.

**Cause.** `commit_log.py` sampled the ROB **head** once per cycle and printed at most one
instruction per committed cycle, while `CommitCL` retires up to `P.commitWidth = 8` per
cycle (`params.py:214`; `rob_retire_count = s._cfg_commit_width`). Any change that shifts
HOW MANY instructions share a commit cycle therefore changes the line count while the
architectural stream is untouched. `tools/run_o3_trace.py:306` documents the correct rule
("emitting only the pre-tick head would drop the rest of the batch"); the lightweight
logger had never been brought in line with it.

**Rule.** Before concluding "the model executed differently", test the INSTRUMENT on data
that does not depend on how many lines it printed:
1. **Compare register VALUES, not line counts.** Here the "wrong" stream still retired
   `add a4,a1,a2 = 2 / 0xa / -32768`, which is impossible unless the supposedly-skipped
   `li a2,1` ran. One such check ends the question.
2. **Look the address up in the gold trace**, in BOTH directions: the model was said to
   skip `0x800001b0`, and `spike-traces/<test>.trace` contains `li a2, 1` at that PC —
   so ask what the CL's own neighborhood looks like before assuming the CL is wrong. Note
   `diff_spike.py` can also mis-align on its own (it reported a mismatch at
   `0x800000e0 csrwi mnstatus, 8`, which the CL does execute).
3. **Never use a seqnum DELTA as a retire count.** `_state_last_committed_seqnum` jumps by
   hundreds across a squash, so `cmt_sn != prev_cmt_sn` counts committed CYCLES; a probe
   built on it reported `max_pops_in_one_cycle=681`, which is nonsense on its face and was
   the signal that the probe, not the model, was wrong.

**Corollary, same trap family — a cycle number means nothing without its harness.** For the
same ELF and same configuration, `transport_census.py` reads 1867 cycles and
`commit_log.py` reads 2454 (each stable on repeat). Sweep and gate numbers are comparable
only within one harness, and a "cycle drift" found by comparing across harnesses is an
artifact. The same session also lost a comparison to a bash bug: `> new_${t}_${b}.log`
inside a loop where `$t_` parses as one name collapses every file to `new__1.log`, so
every ELF silently overwrites the last — quote or brace-test filenames, and hash each run
immediately if you cannot rewrite the loop.

## Trap #34 — IEW block tests inside a `sa-*` copy tree fail on a pymtl3 class-identity split (environmental; canonical is clean)

**Symptom (2026-11-08, ADR 0045 integration round).** The IEW suite run from a
`sa-*-pymtl3` copy fails before any changed code executes: first
`AttributeError: 'CSRFileCL' object has no attribute 'write'` inside `make_iew` (and in an
earlier variant, a `MetadataKey` TypeError). The same suite on canonical runs green (110/110),
and sibling copies with 100% canonical sources fail identically — so the tree content is not
the variable.

**Cause.** A pymtl3 **class-identity split inside the pytest process**: `o3.csr_file_cl` binds
one `pymtl3.dsl` class generation while `o3.iew_cl` binds a later one (measured: `NamedObject`
id mismatch across `__mro__` vs live class). With the split, `NamedObject.__setattr_for_elaborate__`
silently skips `_construct()` for the mismatched child (the no-attribute symptom). Suspected
interaction: the tree roots' `pymtl3`-shadow `__init__.py` ("we replace ourselves with the
installed library in sys.modules") with the venv's editable-pymtl3 finder **under pytest only**.
Ruled out: stale bytecode, plugins, assertion rewriting, import mode, cwd/PYTHONPATH invocation,
`sys.modules` deletions, duplicate module files.

**Rules.**
1. **A copy-tree IEW failure is not evidence about your change.** Characterize it against a
   copy with pristine sources before believing it (same class as Trap #30's wrong-tree family).
2. **IEW verification happens on canonical** via a verification sub-agent (the canonical
   environment is unaffected); in the copy, validate IEW-sensitive edits with a minimal
   standalone reproduction (instantiate `IEWCL` as top + `sim_tick`) and defer suite counts.
3. This artifact **masks regressions**: the first ADR 0045 gate wiring broke `check_top_level_inports`
   for IEW-as-top (89 failed) and the copy artifact hid it for a full round. Any round touching
   `o3/iew_cl.py`/`o3/o3_core_cl.py` MUST have its IEW count confirmed on canonical.

**See** `o3-block-tests/IEW/conftest.py` (`make_iew`); pymtl3 `PrepareSimPass.lock_in_simulation`
identity checks; Trap #30 (copy/conftest binding family), Trap #25.
