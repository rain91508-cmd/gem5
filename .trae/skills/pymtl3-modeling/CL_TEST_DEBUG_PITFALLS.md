# CL Model Test Debug Pitfalls

This document catalogs the most expensive time-wasting patterns when debugging CL
model tests.  In every case, the symptom looks like a **model logic bug**, but the
real cause is a test or constraint issue.

---

## Pitfall 1: Missing Method-Ordering Constraints

**You change CL model logic** but the real issue is the scheduler ran `@update_once`
before the `CalleeIfcCL` method stored its data.

### How it looks

```
Cycle N:
  test code:    comp.callee_ifc(data)         ← CalleeIfcCL: writes _pending_data
                                               (e.g. a request, a token, a message)

  sim_tick() schedule (NO constraint — order is non-deterministic):

    Case A (works):   callee_ifc → sets pending → update_once reads fresh
    Case B (broken):  update_once → reads stale  → callee_ifc sets pending
```

The `CalleeIfcCL` writes to `_pending_*` and the `@update_once` reads it.
Without `M(callee_ifc) < U(update_once)`, the scheduler may order them
either way.  When `update_once` runs first, it sees the old value (or
`None`) and the signal is lost for that cycle.

### The dangerous pattern

The test appears to work **some of the time** because the scheduler's order
is non-deterministic (randomized shuffle). The same test may pass 10 times
and fail on the 11th.

### Diagnosis

```bash
# Check if the component has any constraints at all
grep -n "add_constraints" <component>_cl.py

# Look for the pattern:
#   CalleeIfcCL → writes _pending_*
#   @update_once → reads same _pending_*
```

### Fix

```python
s.add_constraints(
    M(s.callee_ifc) < U(up_process),        # method stores before consumer reads
    M(s.callee_ifc.rdy) < U(up_process),    # rdy evaluated before consumer reads
)
```

Place constraints **after** both the `CalleeIfcCL` and the `@update_once` block
are defined — typically at the end of `construct()` just before `@update_ff`.

### 🚩 Red Flag

> The bug is **intermittent** — same test passes sometimes and fails other times.
> This is almost never a logic bug in the CL model. It is a missing constraint.

---

## Pitfall 2: Test Checks at the Wrong Cycle

**You change CL model logic** but the real issue is the test expected same-cycle
state visibility when CL semantics require next-cycle.

### CL timing model

```
sim_tick():
  1. @update_ff     ← commits _next_* (from LAST cycle's @update_once) → _state_*
  2. flip           ← _state_* becomes visible to @update_once
  3. @update_once   ← reads _state_*, writes _next_* (visible NEXT cycle)
```

The key insight: **`@update_once` reads what `@update_ff` just committed, and
writes what `@update_ff` will commit next cycle.**

| Cycle | `@update_once` reads | `@update_once` writes | `@update_ff` commits |
|-------|---------------------|---------------------|---------------------|
| N | `_state_*` from cycle N (just committed) | `_next_*` for cycle N+1 | `_next_*` (from cycle N-1) → `_state_*` |
| N+1 | `_state_*` from cycle N+1 (just committed) | ... | `_next_*` (from cycle N) → `_state_*` |

### Generic example: A buffered request

```python
# Cycle N: send a request via CalleeIfcCL (writes pending buffer)
comp.callee_req(request_data)

# Cycle N: sim_tick()
comp.sim_tick()
#   @update_ff:  commits _next_count (from N-1) → _state_count
#   flip
#   @update_once: reads pending buffer, processes request,
#                 writes processed = True to _next_processed

# Test expects request to be processed — but _state_processed still has old value!
assert comp._state_processed is True   # FAILS — still False (committed next cycle)
```

**One tick is not enough.** The `@update_once` processes the request and writes
`_next_processed = True`, but `@update_ff` only commits `_next_* → _state_*`
in the **next** tick.

### Fix

```python
comp.callee_req(request_data)   # Cycle N: buffer request
comp.sim_tick()                  # Cycle N: @update_once processes, sets _next_processed
comp.sim_tick()                  # Cycle N+1: @update_ff commits _next_processed → _state_processed
assert comp._state_processed is True
```

If you only need to check the `_next_*` value (before `@update_ff` commits),
one tick is sufficient:

```python
comp.sim_tick()
assert comp._next_processed is True   # visible immediately after @update_once
```

### 🚩 Red Flags

> Test writes to a `_pending_*` buffer and reads `_state_*` after a single
> `sim_tick()` expecting the effect to be visible.

> State value is "one cycle behind" expectations.

---

## Pitfall 3: Test Calls Internal `@update_ff` Methods Directly

**You change CL model logic** but the real issue is the test bypassed the normal
CL execution order by calling internal methods directly instead of `sim_tick()`.

### Why tests do this

Tests call internal methods (e.g., `_process_update_ff()`, `sm._process_pending()`)
when they want to advance a sub-component's state without running the full
scheduler.  This is common when testing a parent component (like BAC) that
contains a sub-component (like FTQ): the test wants to pre-load the FTQ with
entries before exercising BAC logic, and uses a manual "tick" helper to avoid
elaborating a full pipeline.

### Why it breaks

```python
# The manual helper:
def tick_sub(comp):
    comp._process_update_ff()    # calls @update_ff logic directly
    # BUT: @update_once blocks don't run
    #      the double-buffer flip doesn't happen
    #      scheduler ordering is bypassed

# Later in the test:
comp.callee_ifc(data)
tick_sub(comp)                    # manually processes the request
comp.sim_tick()                   # real scheduler runs — may DOUBLE-PROCESS
```

After `tick_sub`, `_state_*` is correct from the manual processing. But
`_next_*` shadow registers still hold stale values. When the real
`@update_ff` runs during `sim_tick()`, it commits stale `_next_*` back
into `_state_*`, silently undoing the manual tick's work.

### Fix: use `sim_tick()` exclusively

**Never call `_process_update_ff()` or other internal methods directly.**
Instead, use `sim_tick()` and choose the right cycle to check.

```python
# BAD — manual tick bypasses scheduler, causes double-processing
tick_sub(comp)
comp.sim_tick()

# GOOD — use sim_tick exclusively, check after the right number of ticks
comp.callee_ifc(data)
comp.sim_tick()          # @update_once processes request
comp.sim_tick()          # @update_ff commits to _state_*
assert comp._state_ready is True
```

### If you must have a manual tick helper (legacy code)

If a custom `tick_*` helper already exists and is deeply embedded in tests,
the minimum fix is to sync shadow registers so the real `@update_ff` doesn't
corrupt state:

```python
def tick_sub(comp):
    comp.sm._process_pending()
    comp._process_update_ff()

    # CRITICAL: sync _next_* to match _state_* so the real @update_ff
    # doesn't overwrite with stale values when sim_tick() runs later.
    for tid in range(comp._cfg_max_threads):
        comp._next_count[tid] = comp._state_count[tid]
        comp._next_status[tid] = comp._state_status[tid]
```

But the long-term fix is to eliminate manual tick helpers entirely and use
`sim_tick()` for everything.

### 🚩 Red Flags

> Test has a custom `tick_*` helper that calls `_process_update_ff()` or
> `_process_pending()` directly.

> After the manual tick, a subsequent `sim_tick()` seems to "reset" state
> back to an older value.

---

## Pitfall 4: Mock Doesn't Propagate Through `//=` Chain

**You change CL model logic** but the real issue is the mock was set on the
wrong object in the `CallerIfcCL → //= → CalleeIfcCL` forwarding chain.

### Why tests do mocking at all

CL model tests often mock sub-components to:
1. **Avoid elaborate setup** — e.g., mocking the BTB avoids filling it with
   entries, mocking the BPU predictor avoids configuring branch prediction state
2. **Force specific responses** — e.g., make the BTB always hit/miss, make the
   predictor always taken/not-taken
3. **Capture calls** — verify that the component under test called the
   sub-component with the expected arguments

After R26 compliance (routing all cross-component calls through CallerIfcCL
ports), the call path is:

```
ComponentUnderTest.CallerIfcCL  →  //=  →  SubComponent.CalleeIfcCL
                                           (test mocks this .method)
```

### Why the mock doesn't propagate

`GenDAGPass` hard-copies `CalleePort.method` to `CallerPort.method` at
elaboration:

```python
# GenDAGPass does this at elaboration (one-time copy):
CallerPort.method = CalleePort.method   # hard copy of the function reference
```

Post-elaboration, replacing `CalleeIfcCL.method` replaces the `CalleePort`
but **does not update** the `CallerPort.method` — the caller still holds
a reference to the original function.

### Wrong vs Right

```python
# WRONG — replaces CalleeIfcCL.method (the CalleePort), doesn't propagate
comp.sub.callee_port.method = mock_fn

# RIGHT — replaces the CallerPort.method (the actual forwarding target)
comp.caller_port.method.method = mock_fn
```

### Rule of thumb

| Interface type | `.method = mock` | `.method.method = mock` |
|---------------|------------------|------------------------|
| `CallerIfcCL` | ✅ Works (replaces the `CallerPort` entirely) | N/A |
| `CalleeIfcCL` | ❌ Doesn't propagate to connected `CallerPort`s | ✅ Works (replaces the `CallerPort`'s internal method) |

### When you might hit this

```python
# Scenario: testing BAC's fetch-target generation
# BAC calls: s.bpu_btb_access_req(req) which forwards to BPU's btb.access_req
#
# To force BTB to always hit, you might try:
bac.bpu.btb.access_req.method = mock_btb   # WRONG — .method on CalleeIfcCL

# Instead:
bac.bpu_btb_access_req.method.method = mock_btb  # RIGHT — .method.method on CallerIfcCL
```

### 🚩 Red Flag

> Mock is set but never called. The call path goes through
> `CallerIfcCL → //= → CalleeIfcCL`.

---

## Pitfall 5: Global State Leaks Between Tests

**You change CL model logic** but the real issue is a preceding test polluted
PyMTL3's global scheduler state.

### Why

Three sources of global state accumulate across tests:

1. **`linecache.cache`** — `GenDAGPass` and `SimpleSchedulePass` write compiled
   net-block functions to Python's module-level `linecache.cache` dict. These
   are keyed by generated function names and persist indefinitely.

2. **`random.shuffle` in `SimpleSchedulePass.schedule_intra_cycle()`** —
   The scheduler uses `random.shuffle()` for topological-sort tiebreaking.
   Without explicit constraints, the update-block execution order is
   **non-deterministic** and depends on the global `random` state, which
   changes based on which tests ran before.

3. **Greenlet references** — `WrapGreenletPass` creates greenlets for update
   blocks that call blocking methods. These greenlets hold references to old
   component state and are only cleaned up by garbage collection.

### Symptom

- Test passes in isolation (`pytest test::Name`) but fails in the full suite
- Failure disappears when you reorder tests
- Scheduler produces different block orderings depending on which tests ran
- A test that always passes when run first in the session may fail when run
  15th, because accumulated `linecache` entries change compiled-code identity
  and `random` state produces different block ordering

### Fix

PyMTL3 `Component` provides a `reset_test_state()` classmethod that cleans
all three sources between tests.  Add an autouse fixture to your `conftest.py`:

```python
@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()
```

This fixture:
  - Clears `linecache.cache` entries generated by PyMTL3 passes
  - Seeds `random` with a fixed value (`random.seed(42)`) for deterministic
    schedule ordering within the test session
  - Runs `gc.collect()` to release stale greenlet references

Without the fixture, the following patterns also avoid global state pollution:

```python
# BAD — elaborates component, pollutes global state for subsequent tests
comp = make_component()
sig = inspect.signature(comp.some_method)

# GOOD — reads source, no side effects
import inspect, re
source = inspect.getsource(MyComponent)
m = re.search(r"def some_method\(([^)]*)\)", source)
params = m.group(1).split(",")
assert "required_param" in params
```

### 🚩 Red Flags

> Test passes in isolation but fails in the suite. The failing assertion
> shows a value that is exactly 1 cycle behind expectations.

> A test that worked before your model change now fails only when run
> in a specific position in the test file (e.g., always the 3rd test,
> never the 1st).  This is almost certainly global state pollution,
> not a logic bug.

---

## Pitfall 6: Model Emits Extra Requests During sim_tick()

**The test looks flaky (Pitfall 5 symptom)** but the `reset_test_state()` fixture
is already present and the flakiness persists. The real cause is that the test
manually drives a `CallerIfcCL` (e.g. `icache_req`) **and** calls `sim_tick()`,
while the model's own internal logic (e.g. the Fetch unit) drives the **same**
`CallerIfcCL` during that `sim_tick()`. The test asserts an exact response
count and fails when the model's internal request produces an additional
response.

### How it looks

```
Test code:
  dut.core.icache_req(my_req)   # manual drive, txn_id=1
  dut.sim_tick()                # also runs Fetch, which emits icache_req(txn_id=0)

Responder (@update_once):
  processes ALL pending requests → emits 2 responses (txn_id=1 AND txn_id=0)

Test assertion:
  assert len(responses) == 1     # FAILS — got 2
```

The extra response comes from the model's legitimate behavior (Fetch issuing
for the reset PC), not from global state pollution. Whether both requests land
in the same cycle depends on scheduler tiebreaking between the model's
`@update_once` (Fetch) and the responder's `@update_once` — which varies
because `random.seed(42)` from `reset_test_state()` is consumed by pytest
internals before `apply(DefaultPassGroup())` runs.

### Distinguishing from Pitfall 5

| Signal | Pitfall 5 (global state) | Pitfall 6 (model self-drive) |
|--------|--------------------------|------------------------------|
| `reset_test_state()` fixture | MISSING | PRESENT |
| Extra response/request has | random/stale data | valid model-generated data |
| Fix | add the fixture | filter by unique request ID |

### Diagnosis

```bash
# 1. Confirm the fixture is present
grep -n "reset_test_state" conftest.py

# 2. Check if the test manually drives a CallerIfcCL that the model
#    also drives internally during sim_tick()
grep -n "dut.core\.\(icache_req\|lsq_dcache\|lsq_dtlb\)" test_*.py

# 3. Reproduce: run the suite with NO manual drive, just sim_tick(),
#    and spy on the CallerIfcCL to see what the model emits on its own
```

### Fix

Filter responses by a unique identifier (e.g. `txn_id`) instead of asserting
an exact count. Each test uses a distinct `txn_id`; the model's internal
requests use a different `txn_id` (typically 0).

```python
# BAD — breaks when Fetch also emits an icache_req during sim_tick()
dut.core.icache_req(req)
dut.sim_tick()
assert len(responses) == 1
resp = responses[0]

# GOOD — filter by the test's txn_id; ignore the model's spurious requests
dut.core.icache_req(req)
dut.sim_tick()
my_resp = [r for r in responses if r.icache_resp_txn_id == MY_TXN_ID]
assert len(my_resp) == 1, f"Expected 1 response with txn_id={MY_TXN_ID}, got {len(my_resp)} (all: {responses})"
resp = my_resp[0]
```

### 🚩 Red Flags

> Test asserts `len(responses) == N` and intermittently gets `N+1`. The extra
> response has valid structure but a different `txn_id` (often 0) and
> model-default values (e.g. `vaddr=0x0`, `fault=1`).

> `reset_test_state()` fixture is already in `conftest.py` but the flakiness
> persists. This rules out Pitfall 5 — look for model self-drive.

> The test manually drives a `CallerIfcCL` (`dut.core.<port>(req)`) that an
> internal model block (Fetch, LSQ, etc.) also drives during `sim_tick()`.

---

## Decision Tree

```
Test fails →
  ├─ Intermittent?                      → Missing constraint (Pitfall 1)
  ├─ _state_* wrong by 1 cycle?         → Test checks too early (Pitfall 2)
  ├─ Uses manual tick + sim_tick?       → Shadow register sync (Pitfall 3)
  ├─ Mock set but not called?           → .method.method (Pitfall 4)
  ├─ Passes solo, fails in suite?
  │    ├─ reset_test_state() missing?  → Global state pollution (Pitfall 5)
  │    └─ fixture present, extra resp
  │       has valid txn_id=0?           → Model self-drive (Pitfall 6)
  └─ None of the above?                 → Actual model logic bug
```

## Preventative Checklist

- [ ] Every `CalleeIfcCL` that writes `_pending_*` consumed by `@update_once`
      has `M(callee) < U(update_once)` and `M(callee.rdy) < U(update_once)`
- [ ] Tests checking state after pending-buffer operations use **two**
      `sim_tick()` calls
- [ ] No test calls `_process_update_ff()` or other internal methods directly
- [ ] Tests that only inspect structure (signatures, attributes) do NOT
      call `apply(DefaultPassGroup())`
- [ ] Mocks on CalleeIfcCL use `.method.method = mock` (not `.method = mock`)
- [ ] Every conftest for CL component tests includes the `reset_pymtl3_test_state`
      autouse fixture (see Pitfall 5)
- [ ] When a test passes in isolation but fails in the suite, first add the
      `reset_test_state()` fixture before debugging model logic
- [ ] Tests that manually drive a `CallerIfcCL` the model also drives
      internally (Fetch→`icache_req`, LSQ→`lsq_dcache_*`) filter responses
      by a unique `txn_id` rather than asserting exact count (Pitfall 6)