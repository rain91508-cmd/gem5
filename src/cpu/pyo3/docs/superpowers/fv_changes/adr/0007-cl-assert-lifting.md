# ADR-0007: CL Assert Lifting with Context-Dependent Semantics

**Date:** 2026-06-25
**Status:** Accepted

## Context

CL models use Python `assert` statements to express correctness properties — e.g., `assert s.count <= cfg_depth` inside `@update_ff`, or `assert s.head != s.tail` inside a callee. These asserts are runtime checks in simulation: if violated, they raise `AssertionError`.

The formal verification tool (`fv_cl_rtl`) does not currently prove CL asserts. The `cl_to_z3.py` visitor has no `ast.Assert` handling — asserts are silently ignored at translation time. A user who writes `assert s.count >= 0` in their CL model may assume the FV tool verifies it, but it does not. Invariants are only verified if separately declared in FVConfig's `state_invariants` field (ADR-0001's declarative approach).

This is a latent documentation gap and a missed verification opportunity. CL asserts are a natural inline mechanism for expressing state invariants and transition post-conditions, and the FV tool should lift them into Z3 constraints.

## Decision

CL `assert` statements are lifted into Z3 constraints with **context-dependent semantics** based on where the assert appears:

| Assert Location | Semantics | Proof Role | Rationale |
|---|---|---|---|
| `@update_ff` | Transition preservation — prove the assert holds on the **next state** after the transition | GOAL (negated) | `@update_ff` writes `s.state_*` (next state). An assert after the writes is a post-condition of the state transition — it should be *verified*, not assumed. |
| `@update_once` | State invariant — assume the assert holds for the **current state** | ANTECEDENT (assumed) | `@update_once` reads `s.state_*` (current state). An assert here is a pre-condition/invariant — it narrows the proof space to reachable states, consistent with `state_invariants` (ADR-0001). |
| Callee method | State invariant — assume the assert holds for the **current state** | ANTECEDENT (assumed) | Callees read `s.state_*` (current state). Same rationale as `@update_once`. |

### Proof structure with CL asserts

```
Antecedent (assumptions):
  state_equiv
  ∧ state_invariants (from FVConfig)
  ∧ cl_asserts[@update_once, callees]   ← NEW: lifted as antecedents
  ∧ input_invariants
  ∧ val_consistency

Goal (negated for solver):
  next_equiv ∧ output_equiv ∧ rdy_equiv
  ∧ cl_asserts[@update_ff]               ← NEW: lifted as transition-preservation goals

Solver check:
  antecedent ∧ ¬goal → unsat
```

### Implementation

1. `cl_to_z3.py` adds `visit_Assert` to `CLToZ3Visitor`. The visitor translates the assert's test expression to Z3 (reusing the existing expression visitor) and records it in a context-aware collection:
   - If the visitor is translating an `@update_ff` function, the assert is added to `cl_asserts_goals` (next-state context — the test expression references next-state variables).
   - If the visitor is translating an `@update_once` function or a callee, the assert is added to `cl_asserts_antecedents` (current-state context).
2. The prover's `prove_with_config()` incorporates the collected asserts:
   - `cl_asserts_antecedents` are added to the solver as antecedents (`solver.add(...)`).
   - `cl_asserts_goals` are negated and added to the goal disjunction: `Or(next_diff, output_diff, rdy_diff, Not(assert1), Not(assert2), ...)`.
3. The assert message (if any) is preserved in the counterexample diagnostics — if a transition-preservation goal fails, the counterexample notes which assert was violated.

### FVConfig field

A new optional field `lift_cl_asserts: bool` (default: `True`) controls whether CL asserts are lifted. Set to `False` to disable lifting (e.g., for CL models with asserts that reference unsupported constructs). When disabled, asserts are silently ignored (current behavior).

## Considered Options

- **Option A: All asserts as antecedents.** Simplest; consistent with `state_invariants` (ADR-0001). Rejected because `@update_ff` asserts are post-conditions that should be *verified*, not assumed — making them antecedents would mask transition bugs (vacuously true if the assert is wrong).

- **Option B: All asserts as goals.** Strongest verification. Rejected because `@update_once`/callee asserts are pre-conditions/invariants of the current state, not transition properties — treating them as goals is semantically incorrect and would conflate state-invariant checking with transition-preservation checking.

- **Option C: Context-dependent (chosen).** Semantically correct: `@update_ff` asserts → goals (transition preservation); `@update_once`/callee asserts → antecedents (state invariants). Matches how asserts are actually used in CL models. More complex than A or B but the complexity is bounded (dispatch based on which function the assert is in).

- **Option D: All asserts as goals on pre-state.** Verifies the invariant holds for all reachable pre-states. Rejected because it doesn't verify transition preservation — it only checks that the pre-state satisfies the assert, not that the post-state does. Combines the weaknesses of A and B.

## Consequences

- **Positive**: CL asserts are now proven, not ignored. Users can express invariants inline in CL source rather than separately in FVConfig's `state_invariants`.
- **Positive**: `@update_ff` asserts verify transition preservation — the FV tool catches CL models whose transitions violate their own post-conditions.
- **Positive**: `@update_once`/callee asserts narrow the proof space to reachable states, reducing spurious counterexamples (same benefit as `state_invariants`).
- **Positive**: The `lift_cl_asserts` flag provides an escape hatch for CL models with asserts that reference unsupported constructs.
- **Negative**: Context-dependent semantics are more complex to implement and document than a uniform policy. The visitor must track which function it is currently translating.
- **Negative**: `@update_ff` asserts that reference both current-state and next-state variables may be ambiguous — the visitor must resolve `s.X` references to next-state variables when the assert follows a write to `s.X`. This is handled by the existing next-state tracking in the visitor, but edge cases may surface.
- **Negative**: If a CL assert is wrong (e.g., `assert s.count >= 0` but count can legitimately be negative), the proof will fail with a counterexample — which is the correct behavior, but may surprise users who expected the assert to be assumed.

## Implementation plan

1. Add `visit_Assert` to `CLToZ3Visitor` in `cl_to_z3.py`, with context tracking (current function type: `update_ff` / `update_once` / callee).
2. Add `cl_asserts_antecedents` and `cl_asserts_goals` collections to the translator's output.
3. Update `prove_with_config()` to incorporate the collections into the proof structure.
4. Add `lift_cl_asserts` field to `FVConfig` (default `True`).
5. Update counterexample diagnostics to note which assert was violated (for goal asserts).
6. Test with BTB and StorageManager CL models (add asserts and verify lifting works).
