# ADR-0001: Declarative State Invariants in FVConfig

**Date:** 2026-06-24
**Status:** Accepted

## Context

The formal verification prover (`prove_with_config`) needs to exclude unreachable pre-states to avoid spurious counterexamples. Currently, invariants are built by hand-written Python functions registered in `_INVARIANT_BUILDERS`:

- `_build_lru_invariant` — asserts LRU arrays are valid permutations
- `_build_storage_manager_invariant` — asserts linked-list consistency for FTQ mode

Each new module type that needs invariants requires writing a new Python builder function. This couples invariant logic to Python code in the prover, making it harder to add invariants for new modules and harder to review what invariants are being applied.

## Decision

State invariants will be expressed **declaratively in FVConfig** rather than as hand-written Python builder functions. The FVConfig `state_invariants` list will support a set of declarative invariant types, and the prover will auto-generate Z3 constraints from these declarations.

### Supported Declarative Invariant Types

| Type | Declaration | Generated Z3 Constraint |
|------|------------|------------------------|
| `permutation` | `{"type": "permutation", "array": "lru", "field": "way", "domain": [0, "cfg_assoc")}` | Each element in range, all pairwise distinct |
| `linked_list` | `{"type": "linked_list", "head": "_state_head", "tail": "_state_tail", "count": "_state_count", "free_head": "_state_free_head", "nxt_ptr": "_state_nxt_ptr", "depth": "cfg_depth"}` | Count/head/tail consistency, reachability, disjointness |
| `range` | `{"type": "range", "field": "field_name", "min": 0, "max": "cfg_depth"}` | `0 <= field < cfg_depth` |
| `implication` | `{"type": "implication", "antecedent": "count == 0", "consequent": "head == INVALID"}` | `count == 0 → head == INVALID` |

### Migration Path

1. Keep the existing `_INVARIANT_BUILDERS` dispatch as the implementation backend
2. Add a `_build_declarative_invariant()` function that parses the declarative spec and calls the appropriate builder
3. Existing configs using `{"type": "lru"}` continue to work — the dispatch recognizes both shorthand and declarative forms
4. New configs use the declarative form

## Consequences

- **Positive**: Invariants are visible in the FV config file, not buried in prover Python code. Reviewers can see what invariants are applied without reading the prover source.
- **Positive**: Adding invariants for new modules does not require modifying the prover — only the FV config.
- **Positive**: The declarative form is self-documenting and can be validated by schema checks.
- **Negative**: The declarative language is less expressive than arbitrary Python. Complex invariants may still need hand-written builders, but these can be added as new declarative types when the pattern stabilizes.
- **Negative**: The `implication` type requires a mini expression language for antecedents/consequents, which adds complexity. Start with the structured types (`permutation`, `linked_list`, `range`) and add `implication` only when needed.
