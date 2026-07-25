# ADR-0003: Handshake Equivalence in Formal Proof

**Date:** 2026-06-24
**Status:** Superseded by ADR-0006
**Superseded by:** [ADR-0006: Output and Handshake Verification as Proof Goals](./0006-output-verification-as-goal.md)

## Context

The formal prover currently checks state equivalence and next-state equivalence, but does not verify that the CL↔RTL interface handshake protocols match. Specifically, for each `InputMapping` that maps a CL `CalleeIfcCL` method to RTL input signals, the prover should verify:

1. The ready signals agree: `CL.method.rdy() ↔ RTL.recv.rdy`
2. When RTL signals a valid transaction, the CL method was invoked
3. When both valid and ready, the data payloads match

Without this check, the prover could report "PROVEN" even when the RTL accepts transactions that the CL model would reject (rdy mismatch), or when the data seen by RTL differs from what CL sees (payload mismatch).

## Decision

Handshake equivalence constraints will be added to `prove_with_config()` as an additional solver constraint, applied alongside the existing state equivalence and next-state difference constraints.

### Implementation

For each `InputMapping` in the FVConfig:

```python
# 1. Ready equivalence: CL.rdy ↔ RTL.rdy
#    CL.rdy is derived from the CL model's rdy() function (translated to Z3)
#    RTL.rdy is the RTL recv.rdy signal (a Z3 input variable)
solver.add(cl_rdy == rtl_rdy)

# 2. Valid implication: RTL.val → CL method was invoked
#    When RTL asserts valid, the CL model must have been called
solver.add(Implies(rtl_val, cl_method_called))

# 3. Payload equivalence: (val ∧ rdy) → (CL.msg == RTL.msg)
#    When a transaction occurs, data must match
solver.add(Implies(And(rtl_val, rtl_rdy), cl_msg == rtl_msg))
```

### Where the Constraints Fit

The handshake constraints are added in Step 5 of `prove_with_config()`, alongside the existing state equivalence and invariants. They are part of the antecedent: the proof checks whether, given matching states AND matching handshakes, the next states diverge.

### CL rdy() Translation

The CL model's `rdy()` function is a pure Python function that returns a boolean. It must be translated to Z3:
- For simple rdy functions (e.g., `lambda s: s.pending is None`), the existing `cl_to_z3.py` visitor can translate the body
- For complex rdy functions, the FVConfig can provide a manual Z3 expression via `input_mappings[].rdy_expr`

## Consequences

- **Positive**: Closes a critical verification gap. Handshake mismatches are a common source of integration bugs.
- **Positive**: Builds on existing `InputMapping` infrastructure — no new config schema needed.
- **Positive**: The constraints are simple Z3 expressions (equality, implication) that add minimal solver complexity.
- **Negative**: CL `rdy()` functions must be translatable to Z3. Complex rdy functions may need manual Z3 expressions in the FVConfig, which is a maintenance burden. However, fv-strict rules already constrain rdy functions to be simple (they can only reference pending variables), so this should be rare.
- **Negative**: The `cl_method_called` signal is an abstraction — in the CL model, methods are called by external test harness code, not by signals. The prover must model this as a boolean Z3 variable that is true when the method's input data is "active."
