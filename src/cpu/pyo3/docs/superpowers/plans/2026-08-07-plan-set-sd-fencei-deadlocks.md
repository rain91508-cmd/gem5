# Plan-Set: rv64ui-p-sd and rv64ui-p-fence_i Deadlocks (Problem 7 continuation)

**Date:** 2026-08-07
**Status:** Pending grill-gate approval

---

## Cross-fix-conflict section

Both fixes touch `frontend_cl.py`. The sd fix touches `per_thread_fetch_cl.py` (state machine). The fence_i fix adds a constraint in `frontend_cl.py`. No conflict: the fence_i constraint is in `construct()` (add_constraints), the sd fix is in `_check_signals_and_update` (logic). Merge order: fence_i first (constraint), then sd (logic).

---

## Problem 7a: rv64ui-p-sd FTQ drain deadlock

### Root cause

Fetch's per-thread state machine (`per_thread_fetch_cl.py` `_check_signals_and_update`) has no exit transition from `TrapPending` when `trap_pending` is cleared. The spec's priority chain (Section 3.8) only defines `Blocked/Squashing -> Running` (priority 6) and `FtqWait -> Running` (priority 7) -- `TrapPending` is absent. When commit's trap cycle re-asserts `trap_pending` every 4 cycles, Fetch oscillates `TrapPending -> Squashing -> FtqWait -> TrapPending` without ever reaching `Running`, so it never consumes FTQ entries. BAC fills the FTQ to capacity (8) and enters `FTQFull`. Deadlock.

### Evidence

- `per_thread_fetch_cl.py` lines 714-784: Priority 3 sets TrapPending and returns. No priority checks for `TrapPending` exit when `trap_pending` is False.
- Fetch Block Spec Section 3.8: priority 6 lists `Blocked/Squashing -> Running`, NOT `TrapPending -> Running`.
- Commit trap cycle (trapLatency=1): Running(trap detected) -> TrapPending(trapSquash) -> ROBSquashing -> Running(trap re-detected) -> TrapPending. 4-cycle loop.

### Proposed mechanism (Fix A - primary)

Add `TrapPending -> Running/FtqWait` exit transition in `per_thread_fetch_cl.py` `_check_signals_and_update`, immediately after priority 3 (when `trap_pending` is False):
- **Condition**: `_state_status == TrapPending` AND `_state_trap_pending == False` AND `_pending_trap_pending == False`
- **Action**: Transition to `Running` if `ftq_head_valid` is True, or `FtqWait` if FTQ is empty.
- **Spec update**: Fetch Block Spec Section 3.8 priority 6 should include `TrapPending` in source states.

### Repro + validation
- `PYMTL3_SCHED_PERM_SEED=0 python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-sd --max-cycles 5000`
- Must PASS at ALL 20 perm seeds (0-19). No regression on other rv64ui-p-*.

---

## Problem 7b: rv64ui-p-fence_i icache response drop deadlock

### Root cause

After `fence.i`'s `serializeAfter` squash, Fetch's I-cache response is silently dropped by `FrontendCL._icache_resp_method` when `s.call_fetch_icache.rdy()` returns False (because `_pending_icache_resp` is still occupied). The dropped response leaves `icache_buf` permanently in `Allocated` state. Missing `M(s.icache_resp) < M(s.call_fetch_icache)` constraint in `frontend_cl.py`.

### Evidence

- `frontend_cl.py` lines 248-253: `_icache_resp_method` silently drops response if `s.call_fetch_icache.rdy()` is False.
- `frontend_cl.py` has M<M for `backward_ctrl` but NOT for `icache_resp`.
- `fetch_cl.py` lines 408-414: `icache_resp` rdy checks `_pending_icache_resp_valid` and stale refs.
- `per_thread_fetch_cl.py` lines 1104-1108: `_icache_buf_has_pending()` returns True forever after response is dropped.

### Proposed mechanism (M<M constraint - primary)

Add M<M constraint in `frontend_cl.py` `construct()`:
```
M(s.icache_resp) < M(s.call_fetch_icache)
```

This is the direct analog of the existing `M(s.backward_ctrl) < M(s.call_*)` constraints. It completes the CalleeIfcCL call chain: `TB.up_icache_resp -> FrontendCL.icache_resp -> (s.call_fetch_icache) -> FetchCL.icache_resp`.

### Repro + validation
- `PYMTL3_SCHED_PERM_SEED=0 python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-fence_i --max-cycles 5000`
- Must PASS at ALL 10 perm seeds (0-9). No regression on other rv64ui-p-*.

---

## Spec gaps

1. **Fetch Block Spec Section 3.8**: Does not define `TrapPending -> Running` exit transition. Spec update needed.
2. **Frontend Block Spec**: Does not mandate M<M constraints for all internal CallerIfcCL->CalleeIfcCL forwarding paths. The `icache_resp` M<M was missed when `backward_ctrl` M<M was added.
