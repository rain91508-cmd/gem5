# ADR-0008: Redundant State Invariants as Proof Goals

**Date:** 2026-06-25
**Status:** Accepted

## Context

ADR-0002 decided that pipeline verification needs "no new machinery" — the existing `common_keys` intersection in `prove_with_config()` automatically excludes extra RTL state (pipeline registers, skid buffers, etc.) from the equivalence check. This works because pipeline registers are *informationally equivalent* to CL state (just delayed by a cycle), so their correctness is inferred from shared-state matching.

However, this reasoning does not cover **redundant flags** — RTL state that is a *function* of shared state, not a delayed copy. Examples:

- `s.valid_dirty` mirrors `any(entries[i].valid for i in range(N))`
- `s.is_full` mirrors `count == cfg_depth`
- `s.has_pending` mirrors `head != tail`

Redundant flags are excluded by `common_keys` (they have no CL counterpart), so the base proof never verifies that the flag equals its defining function. If the flag drifts — e.g., `valid_dirty` is `False` but some `entries[i].valid` is `True` — the proof still passes. The bug is invisible to the equivalence check.

This is a real verification gap. Redundant flags exist in production RTL (dirty bits, full/empty summaries, valid aggregates) and their correctness matters — a stale `valid_dirty` flag can cause incorrect writeback decisions, a stale `is_full` flag can cause incorrect stall behavior.

## Decision

FVConfig supports a new declarative field `redundant_state_invariants` that declares each redundant flag's defining function and verifies it as a proof **GOAL** (negated), not an antecedent.

### Schema

```python
"redundant_state_invariants": [
    {
        "rtl_signal": "valid_dirty",           # The redundant RTL flag
        "defining_expr": "any_valid_entries",  # Name of a registered builder
        "description": "valid_dirty == any(entries[i].valid)"
    },
    {
        "rtl_signal": "is_full",
        "defining_expr": "count_eq_depth",     # Another registered builder
        "description": "is_full == (count == cfg_depth)"
    },
]
```

Each entry pairs:
- `rtl_signal`: the redundant RTL flag's signal name (looked up in `rtl_next_state`)
- `defining_expr`: a named builder function that constructs the Z3 expression for the flag's expected value, given the shared state variables. Builders are registered in the prover (mirroring ADR-0001's invariant builder registry).
- `description`: human-readable documentation of the invariant (shown in counterexample diagnostics)

### Proof structure

The redundant flag invariant is added to the goal disjunction (negated):

```
Goal (negated for solver):
  next_equiv ∧ output_equiv ∧ rdy_equiv
  ∧ (rtl_next[flag] == defining_expr(shared_state))   ← NEW: redundant flag goal

Solver check:
  antecedent ∧ ¬goal → unsat
```

If `sat`, the counterexample shows the flag's RTL value and the expected value from the defining function, making the drift visible.

### Why a GOAL, not an antecedent?

A redundant flag's correctness must be *verified*, not assumed. If we placed `flag == defining_expr` in the antecedent, we would:
1. Constrain the proof space to states where the flag is already correct — masking exactly the bug we want to catch.
2. Never surface a counterexample when the flag drifts.

This mirrors ADR-0006's reasoning for output/rdy equivalence: properties that the module is responsible for maintaining are goals, not assumptions. The flag is RTL-driven (the module computes it), so its correctness is a proof obligation.

### Relationship to ADR-0001 and ADR-0002

- **ADR-0001** (declarative invariants): `redundant_state_invariants` reuses the declarative pattern — a config field + registered builder — but with a different proof role. ADR-0001's `state_invariants` are antecedents (assumed true of the pre-state); `redundant_state_invariants` are goals (verified true of the RTL next-state). Both use the same builder registry mechanism.
- **ADR-0002** (no new machinery): This is a narrow exception. ADR-0002's "no new machinery" applies to pipeline registers (informationally equivalent, auto-excluded). Redundant flags are functionally derived, not informationally equivalent, so they require explicit declaration and verification. The exception adds a declarative config field, not new prover architecture.

## Considered Options

- **Option A: Add `redundant_state_invariants` config field (chosen).** Closes the gap declaratively. Builders are registered per-pattern (e.g., `any_valid`, `count_eq_depth`), mirroring ADR-0001. Effort: medium — new config field, new builder registry, goal construction in prover.

- **Option B: Document as a known limitation.** Add to the skill's "Limitations" section: "redundant RTL flags are not verified; if your RTL has redundant flags, manually verify them." Lower effort but leaves the gap open. Rejected because redundant flags are common in production RTL and their correctness matters.

- **Option C: Reject the gap.** Argue that redundant flags are an RTL design smell and should be eliminated (compute them combinationally from shared state instead of storing them). Rejected because real RTL often stores redundant flags for timing closure (avoiding a long combinational path on every cycle), and the FV tool should verify their maintenance logic, not forbid the pattern.

## Consequences

- **Positive**: Closes the redundant-flag verification gap. Stale dirty bits, full/empty summaries, and valid aggregates are now caught.
- **Positive**: Declarative — adding a redundant flag invariant requires only a new `redundant_state_invariants` entry and a builder function, no prover code changes.
- **Positive**: Consistent with ADR-0006's philosophy — module-driven properties are goals, not assumptions.
- **Negative**: Users must declare each redundant flag explicitly. If a flag is missing from the config, it remains unverified (same limitation as `output_mappings` — the config is only as complete as the user makes it).
- **Negative**: Each defining-function pattern requires a registered builder. Common patterns (`any`, `all`, `count_eq`) are easy; unusual patterns require custom builders. This is the same trade-off as ADR-0001's invariant builders.
- **Negative**: Narrows ADR-0002's "no new machinery" claim. ADR-0002 is updated to note this exception.

## Implementation plan

1. Add `redundant_state_invariants: List[Dict[str, Any]]` field to `FVConfig` (default empty list).
2. Add a builder registry for redundant-flag defining functions (mirroring ADR-0001's invariant builder registry).
3. Implement common builders: `any_valid` (OR-reduction over array field), `all_valid` (AND-reduction), `count_eq` (count == constant), `range_eq` (field in range).
4. In `prove_with_config()`, build the redundant-flag goal: for each entry, `Or(..., rtl_next[flag] != builder(shared_state))`.
5. Update counterexample diagnostics to show the flag's RTL value and expected value when a redundant-flag goal fails.
6. Update ADR-0002 to note this exception (done).
7. Document in the skill's FV Config section.
