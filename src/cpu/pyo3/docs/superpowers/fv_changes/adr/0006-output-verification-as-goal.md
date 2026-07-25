# ADR-0006: Output and Handshake Verification as Proof Goals

**Date:** 2026-06-25
**Status:** Accepted
**Supersedes:** ADR-0003 (rdy/output moved from assumption to goal)

## Context

The formal verification flow proves CL↔RTL equivalence by checking `state_equiv ∧ invariants ∧ ¬next_equiv → unsat`. ADR-0003 added "handshake equivalence" constraints via `solver.add(cl_rdy == rtl_rdy)` — placing them in the **antecedent** rather than the goal.

Three problems surfaced during investigation:

1. **rdy is searched in the wrong dict.** `_build_handshake_constraints()` looks up `rtl_rdy` in `rtl_inputs`, but `recv.rdy` is a module-driven **output** written by `@update`, so it lives in `rtl_next_state`. The lookup always returns `None`, and the code falls back to `cl_rdy == True` — proving nothing.

2. **Assumptions can't catch bugs.** Even if the lookup were fixed, `solver.add(cl_rdy == rtl_rdy)` constrains the proof space rather than checking the equivalence. A real rdy mismatch would narrow the search and potentially hide a counterexample, never surfacing the divergence.

3. **Outputs are not verified at all.** The `common_keys` intersection only includes keys present in `shared_state` (built from `state_mappings`). Combinational outputs computed by RTL `@update` wires (e.g., `access_resp.msg.target`, `head_out`, `is_full_out`) are silently dropped. CL `CalleeIfcCL` method return values are never translated to Z3.

## Decision

Output and rdy equivalence are **proof goals** (negated and checked), not assumptions. Only `val consistency` (`RTL.recv.val == CL.val`) remains an assumption — both models observing the same input transaction is part of the interface contract, not a correctness obligation of the module.

### Proof structure

```
Antecedent (assumptions):
  state_equiv ∧ state_invariants ∧ input_invariants ∧ val_consistency

Goal (negated for solver):
  next_equiv ∧ output_equiv ∧ rdy_equiv

Solver check:
  state_equiv ∧ ... ∧ val_consistency ∧ ¬(next_equiv ∧ output_equiv ∧ rdy_equiv) → unsat
```

A single solver call verifies all three. If `sat`, the counterexample indicates which diverged (next-state field, output field, or rdy).

### Output categories

| Category | Example | CL source | RTL source | Verified as |
|----------|---------|-----------|------------|-------------|
| Combinational read | `head_out`, `is_full_out` | Method return value | `@update` wire | output goal |
| Output handshake (val/msg) | `access_resp.val`, `access_resp.msg.target` | Method return value | `@update` wire | output goal |
| Module-driven rdy | `access_req.rdy`, `alloc_recv[0].rdy` | `rdy()` function | `@update` wire | rdy goal |
| Consumer-driven rdy | `access_resp.rdy` | N/A (environment) | Free Z3 input | Not verified |
| Status mirror | `alloc_out_valid` | Same as `alloc_recv[0].rdy` | `@update` wire | Covered by rdy goal |

### FVConfig: `output_mappings`

A new declarative section pairs CL method return fields with RTL output signals:

```python
"output_mappings": [
    {
        "cl_method": "access_req",
        "return_fields": {
            "hit": "access_resp_msg_hit",
            "target": "access_resp_msg_target",
            # ...
        },
        "rtl_val": "access_resp_val",      # SendIfcRTL.val (optional)
        "rtl_rdy": "access_req_rdy",        # RecvIfcRTL.rdy (optional)
    },
    {
        "cl_method": "alloc",
        "return_fields": {"_return": "alloc_out_idx_0"},
        "rtl_rdy": "alloc_recv_0_rdy",
    },
    {
        "cl_method": "is_full",
        "return_fields": {"_return": "is_full_out"},
        # No rtl_val/rtl_rdy — always-available combinational read
    },
]
```

- `return_fields` maps CL return value fields to RTL output signal names. `"_return"` is the convention for scalar returns (int/bool).
- `rtl_val` is the `SendIfcRTL.val` output name (optional — only for output handshake ports).
- `rtl_rdy` is the `RecvIfcRTL.rdy` output name (optional — the module-driven ready on the input side).

### CL method return value translation

`translate_cl_method_to_z3` generalizes the existing `translate_cl_rdy_to_z3`:

1. Reuses `CLToZ3Visitor` with the same state/inputs/array_specs/field_widths.
2. Uses `_eliminate_returns` to convert multi-branch returns into a single `If()` expression — handles BTB's `_access` with hit/miss branches.
3. Inlines helpers from `helper_asts` (e.g., `s._index(pc)`, `s._find_way(set, tag)`).
4. Visits local variable assignments (`set_idx = s._index(req.btb_access_pc)`) via the existing `visit_Assign`.
5. **Ignores `_pending_*` writes** — side effects that affect next-state, not the return value, are not part of the output.
6. Returns the return expression: a dict for dataclass returns, a scalar for int/bool returns.

### Fix to `_resolve_dataclass_constructor`

The current implementation hardcodes the "entries" array spec for field names, so `BTBAccessResp(btb_access_hit=True, ...)` would fail. The fix infers field names from the constructor call's keyword arguments:

```python
# Before:
fields = self.array_specs.get("entries", (0, 0, []))[2]

# After:
if node.keywords:
    fields = [kw.arg for kw in node.keywords if kw.arg is not None]
else:
    # Fall back to array_specs for _make_entry/_make_empty_entry
    fields = self.array_specs.get(func_name.replace("_make_", ""), (0, 0, []))[2]
```

### RTL output extraction

No new RTL-side machinery. The RTL translator already computes `@update` wires in `rtl_next_state`. The output constraints look up signal names directly:

```python
rtl_output_expr = rtl_next_state.get(rtl_signal_name)
if rtl_output_expr is None:
    print(f"WARNING: RTL output '{rtl_signal_name}' not found")
```

If certain `@update` patterns (e.g., nested `s.access_resp.msg.hit @= value`) aren't currently translated, `visit_AugAssign` needs extending — to be discovered during implementation.

## Consequences

- **Positive**: Closes a critical verification gap. Output and rdy mismatches are now caught rather than hidden.
- **Positive**: Single solver call — minimal performance overhead beyond translating CL method bodies once per output.
- **Positive**: Config-driven — adding outputs for a new block requires only an `output_mappings` entry, no prover code changes.
- **Positive**: Generalizes the CL translator rather than per-module hand-written Z3.
- **Negative**: CL method bodies must be translatable to Z3. Complex control flow (loops, multiple helper calls) may expose visitor limitations. There is no `rdy_expr`-style escape hatch — if `cl_to_z3.py` cannot translate a CL rdy/return function, the CL model must be simplified (the fv-strict philosophy is that CL models must be mechanically translatable). The previously-referenced ADR-0003 escape hatch was never implemented and is removed.
- **Negative**: `_resolve_dataclass_constructor` fix is a behavior change — existing callers that relied on the hardcoded "entries" field list need re-validation.
- **Negative**: Supersedes ADR-0003's assumption model. Any code or docs that assumed `solver.add(cl_rdy == rtl_rdy)` was the final word must be updated.

## Implementation plan

1. Fix `_resolve_dataclass_constructor` to infer field names from kwargs.
2. Add `translate_cl_method_to_z3` (generalize `translate_cl_rdy_to_z3`).
3. Add `_build_output_constraints` (replaces broken `_build_handshake_constraints`).
4. Update `prove_with_config`: add output/rdy goals to solver via `Or(next_diff, output_diff, rdy_diff)`.
5. Add `output_mappings` to BTB and StorageManager FVConfig.
6. Extend RTL `visit_AugAssign` if nested attribute writes aren't handled.
7. Run BTB and StorageManager verification; debug and fix.
8. Remove debug prints.
