# CL Checker — Glossary

## Variable Prefixes

- **`pending_*`**: Written by CalleeIfcCL methods (Layer 1), consumed by `@update_ff` (Layer 3). Buffered request data entering the component.
- **`next_*`**: Written by `@update_once` (Layer 4), committed by `@update_ff` (Layer 3). Next-cycle state wires.
- **`state_*`**: Written only by `@update_ff` (Layer 3). Persistent registered state.
- **`cfg_*` / `_cfg_*`**: Configuration values, assigned from parameters in `construct`, immutable at runtime.

## Write Contexts

- **callee_method**: A function registered as a CalleeIfcCL method (via `method=` argument).
- **update_once**: A function decorated with `@update_once`.
- **update_ff**: A function decorated with `@update_ff`, **excluding** the `if s.reset:` branch.

## Key Concepts

- **Interface array**: A `construct`-level assignment whose RHS (recursively) contains `CallerIfcCL()` or `CalleeIfcCL()` constructor calls — e.g. nested list comprehensions (`[[CallerIfcCL() for ...] for ...]`), list literals (`[CallerIfcCL(), ...]`), or `[CallerIfcCL()] * N`. Interface arrays are **registered in `caller_ifcs`/`callee_ifcs`** for R18/R29 checking but **NOT registered as variables** — they are invisible to R_VAR and R_FV12. Detected by `_contains_ifc_constructor()` which walks `ListComp`, `GeneratorExp`, `List`, `Tuple`, `BinOp`, and `IfExp` nodes. Subscript-based calls (`s.port[idx](...)`) are recognized by `extract_calls_on_s` and `_find_connections_and_usage`.
- **Interface alias**: A direct alias of a sub-component's interface port — `s.X = s.sub.port`. Registered in `caller_ifcs` with `is_connected=True` (suppresses R29), NOT in `variables` (suppresses R_VAR/R_FV12). R18 still checks that aliases are not called internally. Detected by `_is_ifc_alias()` which matches `s.<sub>.<port>` two-level attribute chains.
- **Reset write**: Any write inside a `@update_ff`'s `if s.reset:` branch. These are excluded from prefix usage analysis — they are initialization, not data flow.
- **Clear write**: Assigning a `pending_*` variable back to its initial state (None, 0, or the exact value declared in `construct`). Allowed in non-callee methods without triggering multi-context errors. For array subscript writes (`s._pending_arr[i] = val`), the element initial value is extracted from the array initializer (e.g., `[s.INVALID] * N` → `s.INVALID`).
- **Initial value**: The literal value assigned in the `construct()` declaration. Used for exact matching in reset checks and clear-write detection.
- **Name collision**: Two variables that differ only by a leading underscore (e.g., `s._state_a` and `s.state_a`). These are flagged as errors.

## Rules Involving Prefixes

- **R_VAR**: All variables must have a recognized prefix. Multiple write contexts → error (with pending_ clear exception). Prefix-usage mismatch → error.
- **R14**: Each `state_*` variable must be written in exactly one `@update_ff`.
- **R14a**: Each `pending_*` variable must be written in exactly one CalleeIfcCL method (non-clear writes). Clear writes must be in exactly one method.
- **R14b**: Each `next_*` variable must be written in exactly one `@update_once`.
- **R15**: `state_*` variables must not be written outside `@update_ff`.
- **R17** (replacement): All `state_*`, `next_*`, `pending_*` variables must appear in `@update_ff` reset with a value structurally identical to the construct initial value (two copies of the same expression, ListComps included, match).
- **R19**: CalleeIfcCL methods may only write `pending_*` variables.
- **R20**: `rdy()` guards must reference pending variables written by the callee method.
- **R_FV05**: CalleeIfcCL methods must not write `next_*` (fv-strict, non-waivable).
- **R_FV06**: `cfg_*` variables are immutable in update blocks/methods (fv-strict).
- **R_FV12**: Construct initial values must be constant expressions — literals, cfg_ params, class constants (`s.INVALID`), and expressions on these. No method calls or mutable variable references (fv-strict, non-waivable).
