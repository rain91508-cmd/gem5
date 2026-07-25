# ADR 0003: Decode/Fetch Double-Buffer with 1-Cycle Pop Latency

## Status: Deferred

This refactoring was deferred after completing Steps 1-4, 7-9 of the CL model refactoring plan. The inline FQ in fetch_cl.py is structurally identical to StorageManagerCL FTQ mode and should be replaced with a StorageManagerCL instance in a future session.

## Context

`fetch_cl.py` and `decode_cl.py` mutate inline buffer state (`_fq_*`, `_pb_*`, `_dr_*`) in `@update_once` instead of `@update_ff`, violating CL state update discipline. Additionally, `decode_cl.py`'s `_dr_pop_method` (CalleeIfcCL) directly mutates `_dr_*` state, which can be invoked from any context.

## Decision

Apply the double-buffer pattern to all inline buffer state:

- **Registered state** (`_fq_*`, `_pb_*`, `_dr_*`): only written by `@update_ff`
- **Next-state wires** (`_next_fq_*`, `_next_pb_*`, `_next_dr_*`): written by methods, committed by `@update_ff`
- **CalleeIfcCL pop methods**: buffer the pop request in a pending variable; `@update_ff` processes the pop and makes the result available next cycle via a separate response field or interface

### 1-Cycle Pop Latency

The decode-to-rename pop adds 1 cycle of latency: the pop request is buffered in cycle N, the popped instruction is available in cycle N+1. This is acceptable because:

1. The rename stage can wait one cycle for the decoded instruction.
2. This matches the RTL pipeline timing where the pop requires a register boundary.
3. The alternative (same-cycle pop from next-state wires) would create a combinational dependency between the CalleeIfcCL caller and the decode component's internal state.

## Consequences

### Positive

- All state mutations now occur in `@update_ff`, satisfying CL discipline
- CalleeIfcCL methods no longer directly mutate state
- Consistent with `per_thread_fetch_cl.py`'s existing double-buffer pattern for its fetch queue

### Negative

- 1-cycle latency added to decode-to-rename handshake
- More state variables (double the buffer state)
- More complex `@update_ff` blocks (must process pending operations)

### Risks

- The 1-cycle latency must be accounted for in the pipeline performance model. If rename was previously assuming same-cycle instruction availability, its throughput may decrease.
- The pending pop buffer must have a bound. With at most 1 pop per cycle (from rename), the bound is 1.
