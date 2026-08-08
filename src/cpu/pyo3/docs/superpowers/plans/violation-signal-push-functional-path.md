# Plan: Make `violation_signal` the functional IEW delivery path (option B)

## Context

The LSQ→IEW memory-ordering violation path has two parallel mechanisms:

1. **PUSH** — `violation_signal` `CallerIfcCL` on LQCoreCL (aliased to LSQParent). LQCoreCL fires it at two detection sites. In the full-system model it is wired to a **no-op sink** (`_NoOpViolationSink` in `iew_cl.py`) — i.e. **dead code**. It only exists to avoid `NoneType` crashes and to give block tests an observability tap.
2. **POLLING** — IEW's `up_violation` reaches **through two child levels** into LQCoreCL internals: `s.lsq.lq_core.pending_violation_commit*` ([iew_cl.py:738-741](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iew_cl.py#L738)). This is the **functional** path (buffers to `pending_mem_violation`, consumed by `up_mispredict` → commit squash). It is a raw attribute reach-in — a PyMTL3 encapsulation break, invisible to cl_check (R30 only audits interface ports).

The asymmetry: the **dead** path uses a proper interface; the **functional** path is an encapsulation-breaking reach-in. The user chose **option B**: make the push the functional path and delete the IEW reach-in.

### Findings that bound the scope

- **`pending_violation_commit*` cannot be deleted.** It has two OTHER consumers: StoreSet training ([lsq_parent_cl.py:1746-1749](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py#L1746), ADR 0017/0024 D2) and the LQCoreCL sticky-guard commit ([lq_core_cl.py:2277-2292](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py#L2277)). So option B removes **only the IEW reach-in**; the state stays for LSQ-internal use. The push and state are both already set at the fire sites — B just changes IEW's consumption from reach-in to push-consume.
- **The push is consumed ONLY by IEW** (StoreSet reads state directly). So its signature can be exactly what IEW needs.
- **ADR 0028 is mis-cited** in the code comments — it is "Combined IQ Entry + wb_wake_destreg Wakeup Interface", unrelated to violations. No ADR governs push-vs-poll. Relevant specs: IEW Spec §2.5 ("sticky+ack per ADR 0003", memory violation > branch mispredict), ADR 0020 (LSQ-owns-reexec).
- **`o3_core_cl.py` / testbench do NOT wire `violation_signal`** — only `iew_cl.py` does. Low wiring burden.

## Design

### 1. Push signature → `(tid, load_seq, load_pc)`

IEW's `up_mispredict` consumes exactly `(tid, load_seq, load_pc)` (squash from `load_seq`, refetch from `load_pc`). The current 4-arg push `(producer_seq, producer_pc, violator_seq, violator_pc)` lacks `tid` and carries `producer_seq/pc` that **no consumer ever reads** (StoreSet reads state). Redefine the push to carry exactly the squash target:

- Site 1201 (load-on-load, snoop): `s.violation_signal(ltid, older_seq, older_pc)` — `older_*` is the invalidated load = squash target (matches `pending_violation_commit_load_seq/pc`).
- Site 1485 (store-on-load): `s.violation_signal(vtid, violator_seqnum, violator_pc)`.

### 2. `_NoOpViolationSink` → `_ViolationSink` (functional capture) — `iew_cl.py`

Replace the no-op sink with one that captures the push into a single-slot buffer:
```python
class _ViolationSink(Component):
    def construct(s):
        s.pending = None  # (tid, load_seq, load_pc) or None
        def _capture(tid, load_seq, load_pc):
            s.pending = (tid, load_seq, load_pc)
        s.violation_signal = CalleeIfcCL(method=_capture, rdy=lambda: True)
```
Keep the child-Component + `//=` wiring (`s.violation_sink = _ViolationSink()`; `s.lsq.violation_signal //= s.violation_sink.violation_signal`) — these are required (confirmed earlier: bare-lambda `.method` breaks `GenDAGPass`; a self-port `//=` fails `elaborate_top`; an underscore-prefixed attr is skipped by `__setattr_for_elaborate__`). Single-slot overwrite semantics mirrors today's `pending_violation_commit` pulse (two violations in one cycle already lose the first today — no regression).

### 3. `up_violation` reads the sink, not the reach-in — `iew_cl.py`

```python
@update_once
def up_violation():
    if s.violation_sink.pending is not None:
        tid, load_seq, load_pc = s.violation_sink.pending
        s.pending_mem_violation = (tid, load_seq, load_pc)
        s.violation_sink.pending = None  # consume
```
`up_mispredict` is unchanged (still consumes `pending_mem_violation`).

### 4. Scheduling — keep the existing manual constraint

The sink's `pending` is written inside a `CalleeIfcCL` method (invisible to PyMTL3 dataflow), so the scheduler cannot infer detector-before-`up_violation`. The existing manual constraint already enforces it and stays load-bearing:
`U(up_once_violation_process) < U(up_process) < U(up_once_load_translated) < U(up_violation) < U(up_mispredict)` ([lq_core_cl.py:2109](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py#L2109), [lq_core_cl.py:1999](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py#L1999), [iew_cl.py:824](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iew_cl.py#L824), [iew_cl.py:818](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iew_cl.py#L818)). No new constraints.

### 5. Block-test updates

- **`LSQParent/test_lsq_parent_cl.py:837`** (`test_violation_signal_delivered_with_separate_args`): update the fixed 4-param `capture(store_seq, store_pc, load_seq, load_pc)` + docstring to the new 3-arg `(tid, load_seq, load_pc)` form. Value asserts are already commented out; only `len(fired)==1` matters. Other captures use `*a` — unchanged.
- **`IEW/conftest.py:119-123`**: the post-apply `dut.lsq.violation_signal.method = lambda *a, **kw: None` override now defeats the functional sink in IEW block tests (routes calls to the no-op lambda). **Keep the override** (IEW block tests don't assert violation squash; removing it could surprise existing tests) but **fix the stale comment** (it claims IEWCL doesn't wire `violation_signal` — it now does, via the sink).
- **Add one new IEW block test** `test_violation_push_sink_to_mempending` that constructs IEWCL, overrides `violation_signal.method` with a capturing mock (or drives the sink directly), fires a violation via `lsq.violation_check`, and asserts `s.violation_sink.pending` → `up_violation` → `s.pending_mem_violation` carries `(tid, load_seq, load_pc)`. Closes the verification gap (the functional sink is otherwise only exercised by the failing rv64ui-p store tests).

### 6. Spec/comment fixes (spec-first)

- Replace mis-cited "ADR 0028" in `iew_cl.py` (`up_violation`/`up_mispredict` comments) and `lq_core_cl.py` fire-site comments → cite **IEW Spec §2.5** + **ADR 0003** (sticky+ack) + **ADR 0020** (LSQ-owns-reexec).
- Add a short note to IEW Block Spec §2.5 documenting: "`violation_signal` push is the functional LSQ→IEW delivery path; `pending_violation_commit*` is LSQ-internal (StoreSet training + sticky guard)."

## Files to modify

- `src/cpu/pyo3/pymtl3/o3/iew_cl.py` — `_ViolationSink` (functional), `up_violation` reads sink, comment fixes.
- `src/cpu/pyo3/pymtl3/o3/lq_core_cl.py` — push signature at sites ~1218 and ~1503 → `(tid, load_seq, load_pc)`; comment fixes.
- `src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/test_lsq_parent_cl.py` — update capture at ~837 + docstring.
- `src/cpu/pyo3/pymtl3/o3-block-tests/IEW/conftest.py` — fix stale comment at ~119.
- `src/cpu/pyo3/pymtl3/o3-block-tests/IEW/test_iew_cl.py` — add `test_violation_push_sink_to_mempending`.
- `src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md` — short §2.5 note.

## Verification

1. **Block tests** (each in a separate process, `PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out" PYMTL3_SEED=0`):
   - `pytest pymtl3/o3-block-tests/LSQParent/ -q` — expect 265 pass (incl. updated `test_violation_signal_delivered_with_separate_args`).
   - `pytest pymtl3/o3-block-tests/LQCore/ -q` — expect 116 pass.
   - `pytest pymtl3/o3-block-tests/IEW/ -q` — expect 112 pass (111 + new sink test).
   - Full block sweep across all 29 dirs — expect 0 failures.
2. **rv64ui-p regression** (`bash run_all_rv64ui_p.sh 600 5000`): expect **42 PASS / 4 TIMEOUT / 1 FAIL** — identical to baseline (the 42 passing tests don't trigger violations; store tests unchanged). Confirms no scheduling regression from the dataflow change.
3. **cl_check**: `U(up_violation)` no longer reads `s.lsq.lq_core.pending_violation_commit*`; confirm `PendingVarCheckPass` / R14b / R17 still 0 violations (the sink's `pending` write inside a `CalleeIfcCL` method follows the same pattern as `bac_cl.py`'s `updatepc` CalleeIfcCL — established as cl_check-clean).

## Out of scope / notes

- `pending_violation_commit*` state stays (StoreSet + sticky guard) — B does not eliminate the dual representation, only the IEW reach-in.
- The functional sink is defeated by the IEW block-test conftest override (kept for safety); it's truly exercised only in full-system + the new dedicated sink test.
- `sre_id`/SRE work, DEFECT A/B (store-test failures), and the FreeList assertion are unrelated and untouched.
