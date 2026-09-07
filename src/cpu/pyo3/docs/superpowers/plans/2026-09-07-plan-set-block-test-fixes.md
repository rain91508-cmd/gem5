# Plan-set: Block-test failures from pyo3-ci report (2026-09-07)

Source: pyo3-ci report for commit `33b12449fa` — 18 block-level failures
(ReadOperand ×2, ReadOperandInt ×9, ReadOperandMem ×6, Testbench-sw ×1).
All 18 reproduce on local canonical HEAD `7f47a26fe0` (ground-truthed
2026-09-07).

Two independent problems. No file is touched by both plans (conftest/test
files vs `lsq_parent_cl.py`), so no cross-fix conflict.

---

## Problem 1 — `ro_inst_issued` signature: 15 stale tests
(`ReadOperand` ×2, `ReadOperandInt` ×9, `ReadOperandMem` ×6)

### Root cause
The model fires `ro_inst_issued(inst.tid)` — ONE arg (bare `tid`) — at
`read_operand_base_cl.py:475`, and its consumer
`write_back_cl.py:230 def method(tid)` accepts ONE arg. But the
`ReadOperandInt`/`ReadOperandMem` conftests mock
`dut.ro_inst_issued.method = lambda seqnum, tid: None` (TWO args), and the
`ReadOperand` producer tests assert 2-tuples `(42, 1)` / `(99, 0)`. The
tests are STALE against the model's current bare-`tid` contract.

### Evidence
```
E  assert (0,) == (99, 0)      # ReadOperand/test_read_operand_cl.py:195
E  TypeError: make_read_operand_int.<locals>.<lambda>() missing 1 required
             positional argument: 'tid'   # read_operand_base_cl.py:475 →
                                          # conftest.py:59/85
```

### Affected (test-only — no model change)
- `ReadOperandInt/conftest.py:59`, `ReadOperandMem/conftest.py:85` —
  2-arg `ro_inst_issued` mocks → `lambda tid: None`.
- `ReadOperand/test_read_operand_cl.py` `TestROInstIssuedProducer`
  (lines 168–195): class docstring "(ADR 0025 - carries {seqnum, tid})"
  and asserts `(42, 1)` / `(99, 0)` → `(inst.tid,)`.
- Stale-doc correction (same batch, no behavior change):
  `ReadOperand_Block_Spec.md` §1.5 update-note (line 96) and ADR 0025 both
  describe `{seqnum, tid}` — amend to note the bare-`tid` contract per
  DEBT_PAYDOWN_PLAN S1 / seqnum-removal plan-set.

### Invariant restored
The producer test verifies the model fires `ro_inst_issued(tid)` — exactly
one arg, the tid — matching the consumer `write_back_cl.py:230 def method(tid)`.

### Validation set
- Target: ReadOperand (2→pass), ReadOperandInt (9), ReadOperandMem (6).
- Regression (already consistent with bare-tid, must stay green): WriteBack
  (conftest aliases `ro_inst_issued → ro_inst_issued_int`), IEW (varargs).

---

## Problem 2 — `rv64ui-p-sw` MEMIQ_SINGLEFIRE: genuine model bug

### Root cause
The G1a squash-walk gate is under-constrained. `up_squash_walk`
(`lsq_parent_cl.py:1976`) is ordered only
`U(s.lq_core.up_process) < U(up_squash_walk)` (line 2118), but a
forward-hit LDA completion fires from `up_once_load_translated`
(`lq_core_cl.py:2568`) — the LAST writer in the shallow-aliased chain —
which is NOT ordered before the walk. Under a legal schedule where the walk
runs between `up_process` and `up_once_load_translated`, the G1a
`completed` gate (reads live `next_lq_A[idx]["completed"]`, line 2002)
observes the not-yet-completed dict → walk fires `fu_real_complete` for a
same-tick-completing load, then the real completion fires it again → genuine
H2 double-fire → unconditional assert `[MEMIQ_SINGLEFIRE]` in
`mem_iq_cl.py:1332` (§3c). This is a REAL model bug (duplicate
`broadcast_wakeup` → double `pending_src_count` decrement in §3d), NOT an
oversensitive assert.

### Evidence (analyzer, CI-equivalent mode)
- Reproduced the exact CI failure at `cyc=1398 idx=0`, 41/41 PYTHONHASHSEEDs
  0–40, in CI-equivalent pytest mode (no det/perm env; conftest
  entropy-seeds `random`). Det+perm mode (the `run_all_*.sh` path) NEVER
  fires across perm seeds 0–100 — why local validation missed it.
- Gate state at walk time: `A_is_G=True` (shallow-aliased buffers),
  `A_completed=False` for the in-flight `lda_issued=True` load — the
  forward-hit completion (`lq_core_cl.py:2568`) hadn't run yet.

### Affected (model change — hard-decision → grill)
- `lsq_parent_cl.py` `add_constraints` (line ~2118): add
  `U(s.lq_core.up_once_load_translated) < U(up_squash_walk)` alongside the
  existing `U(s.lq_core.up_process) < U(up_squash_walk)`.
- `lq_core_cl.py` `up_once_load_translated` — the missing writer the walk
  must be ordered after.
- `mem_iq_cl.py`/`int_iq_cl.py` §3c single-fire assert — correct, keep.

### Invariant restored (functional spec)
The squash walk's G1a gate must observe every same-tick LDA completion;
therefore the walk must be ordered after EVERY block that can write
`completed=True` + fire `fu_real_complete` in that tick (currently
`up_process` and `up_once_load_translated`). This is a legal same-cycle U<U
data dependency (shared-dict `completed` write→read), not the cross-cycle B3
trap (no cycle: the walk's `lq_squash_entry` is a pending-buffer append
consumed by `up_clear` @update_ff, not a same-cycle U<U back-edge).

### Spec/ADR ref + flags
- **ADR 0033** G1a text (line 641–653) names only `lq_core.up_process` as
  the ordering — **spec-gap**: amend to state the walk must be ordered after
  ALL same-tick LDA completion writers (`up_process` AND
  `up_once_load_translated`).
- **Hard-decision flag:** model-behavior change (scheduling constraint) →
  grill-gated. Alternative rejected: refining the assert to be
  identity/ownership-aware — the double-fire is genuine duplication with real
  harm, not a benign ordering.
- **CI-robustness note:** the block-test job runs pytest with no det/perm
  env, so `PYO3_BASE_SEED=run_id` does NOT reach Testbench — the schedule is
  genuinely random per CI run. Consider setting
  `PYMTL3_DETERMINISTIC_SCHED=1` + a perm seed in the block-test job (Trap
  #19 / SCHED_BISECT discipline). Deferred — not part of this fix.

### Validation set
- sw + sb/sh/sd/lw/ld/lb/lbu + add (rv64ui-p) across hashseeds 0–100 in
  CI-equivalent mode; LSQParent suite (esp.
  `test_lsq_parent_cl_adr0033_squash_force_ack.py` 6/6 — proves the walk's
  legitimate fires are preserved); IQ suite on canonical (not the copy);
  full Testbench store/load/ctrl subset.

---

## Grill gate (2026-09-07) — user decisions

- **Problem 1:** APPLY AS PROPOSED (test-only fix + doc correction). No model
  change.
- **Problem 2:** APPROVED as a model fix, contingent on verifying the
  constraint is aligned to the read-after-write data dependency of the
  `@update_once` methods.

**RAW-dependency verification (main agent, answering the user's question):**
CONFIRMED — the proposed constraint is a true same-cycle RAW dependency:

- `up_squash_walk` (`lsq_parent_cl.py:2002`) reads
  `s.lq_core.next_lq_A[idx].get("completed", False)` — the G1a gate.
- `up_once_load_translated` (`lq_core_cl.py:2529-2530`) writes
  `entry["completed"] = True` then fires `fu_real_complete` (line 2568) in
  the forward-hit path.
- The buffers are shallow-aliased through the staged chain, so the per-entry
  dict OBJECTS are shared: `up_once_violation_process` sets
  `next_lq_B = state_lq` (line 2039); `up_process` sets
  `next_lq_A = list(next_lq_B)` (line 1336, shallow); `up_once_load_translated`
  sets `next_lq_G = list(next_lq_tlbi)` (line 2394, shallow). Hence
  `next_lq_G[idx]` IS `next_lq_A[idx]` (same dict), and the walk's read of
  `next_lq_A[idx]["completed"]` observes the writer's
  `entry["completed"] = True`.
- Therefore `U(up_once_load_translated) < U(up_squash_walk)` is a legal
  same-cycle U<U data dependency (write→read on the shared `completed`
  field), consistent with the pymtl3-modeling SAME-CYCLE constraint rule and
  the existing `U(up_process) < U(up_squash_walk)`. No cycle (the walk's
  `lq_squash_entry` is a pending-buffer append consumed by `up_clear`
  @update_ff, not a same-cycle back-edge).

Also approved: amend ADR 0033 G1a text to name BOTH ordering constraints
(`up_process` AND `up_once_load_translated`).

## Execution / merge order
No file overlap between Problem 1 (test files, conftests) and Problem 2
(`lsq_parent_cl.py`). Run the two implementers in parallel on their shared
copies (`sa-ro-inst-issued-tid-pymtl3`, `sa-sw-singlefire-pymtl3`). Merge
order: independent — either first; verify each via sub-agent on canonical.
Strip Problem-2 diagnostics at merge (SF_DIAG/SF_DIAG2 stay in the copy).
