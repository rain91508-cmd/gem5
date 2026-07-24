# ADR 0005: Split @update_once to Break Constraint Cycles

## Status: Accepted

## Context

PyMTL3's `SimpleSchedulePass` uses `random.shuffle(Q)` to order unconstrained
`@update_once` blocks. When a `CalleeIfcCL` method writes state that an
`@update_once` block reads, a `M(callee) < U(update_once)` constraint is
required to guarantee correct ordering. Missing constraints cause the scheduler
to randomly order the two, producing nondeterministic results across runs.

However, adding constraints can create **cycles**. A cycle occurs when a single
`@update_once` block both:

1. Calls a `CalleeIfcCL` (CalleeA) that writes a pending buffer, AND
2. Calls a `CalleeIfcCL` (CalleeB) that reads a different pending buffer
   populated by a different `@update_once` block that fires CallerA.

Example (encountered in rv64ui-p-andi debugging):

```
ReadOperand.up_process calls:
  - fu_operand (FUPool) -> writes pending_fast_path_completes
  - bypass_query (WriteBack) -> reads state_completion_buf

FUPool.up_fire_completions:
  - reads pending_fast_path_completes
  - fires fu_complete (WriteBack) -> writes pending_completion_inserts
    -> @update_ff commits to state_completion_buf (next cycle)

Constraints needed:
  M(fu_operand) < U(up_fire_completions)  [pending_fast_path_completes]
  M(fu_complete) < M(bypass_query)        [pending_completion_inserts]

Result: ReadOperand.up_process < FUPool.up_fire_completions
      < ReadOperand.up_process  = CYCLE
```

## Decision

When a constraint cycle is found between `@update_once` blocks, **split the
`@update_once` block into phases** with explicit `U(phase1) < U(phase2)`
constraints, rather than:

- **Accepting 1-cycle delays**: Pending buffers may lose entries if the
  reader clears the list before the writer appends. The 1-cycle delay is
  NOT always safe.
- **Using @update_ff as a cycle breaker**: Adds unnecessary latency to
  paths that could be combinational.
- **Architectural redesign**: Too drastic for most cases.

### Splitting Pattern

Split the `@update_once` block into two (or more) blocks:

```python
@update_once
def up_process_phase1():
    # Calls CalleeIfcCL methods that write pending buffers
    # consumed by OTHER components' @update_once blocks
    s.fu_operand(req)

@update_once
def up_process_phase2():
    # Calls CalleeIfcCL methods that read pending buffers
    # populated by OTHER components' @update_once blocks
    val = s.bypass_query(phys_reg)

s.add_constraints(
    U(up_process_phase1) < U(up_process_phase2),
)
```

The key principle: **a single `@update_once` block must not both produce
data for AND consume data from the same component's `@update_once` block**.
If it does, split it so the production phase runs before the consumption
phase, with the other component's `@update_once` block scheduled between them.

## Consequences

- More `@update_once` blocks (slightly higher scheduling overhead)
- Each phase has a clear single responsibility (easier to reason about)
- Guarantees deterministic behavior regardless of `random.shuffle` ordering
- The `SimpleSchedulePass` can keep using `random.shuffle` (no framework patch
  needed) - all ordering is enforced by explicit constraints
- Falsification testing (running tests without a fixed random seed) can verify
  that all constraints are correct: if results are identical across 50+ random
  runs, the constraints are complete

## Alternatives Considered

1. **Accept 1-cycle delay**: Risky - pending buffers with list-clear semantics
   (`pending_fast_path_completes = []`) can lose entries if the reader runs
   first. Only safe for buffers with idempotent semantics (set/add, no clear).

2. **@update_ff cycle breaker**: Adds 1-cycle latency to combinational paths.
   Overkill when the cycle can be broken by splitting @update_once.

3. **Patch SimpleSchedulePass to use deterministic ordering** (e.g., sorted
   by block name): Hides missing constraints instead of fixing them. A missing
   constraint is still a bug even if the deterministic ordering happens to be
   correct - a future code change could shift the ordering and reintroduce
   the bug.

4. **Architectural redesign**: Move bypass_query to a separate component, or
   change the completion model. Too drastic for most cycle cases.
