"""Level 1 skeleton generator (ADR-0009).

Emits a per-module ``prove_<module>.py`` template with pre-filled state/schema
boilerplate derived from an :class:`FVConfig`.  The user fills in the two
transition functions (``cl_next_state`` and ``rtl_next_state``) and runs the
script directly — no FV tool import required at run time.

This is the lowest-automation tier of the three-level stack:

* **Level 1** (this module): user writes both transition functions by hand;
  the skeleton provides Z3 variable construction, coupling invariant, solver
  setup, and result reporting.
* **Level 2** (``prove_equivalence()`` manual mode): user supplies transition
  functions as Python callables; the prover constructs variables and runs the
  solver internally.
* **Level 3** (``prove_with_config()``): both transition functions are
  auto-translated from CL/RTL source.

The skeleton generator is a pure function ``FVConfig -> str`` — it does not
import or elaborate the CL/RTL models, which makes it usable as an escape
hatch for modules that fail ``--fv-strict`` or whose CL is too complex for
``cl_to_z3.py``.

Usage (CLI)::

    python -m fv_cl_rtl.auto.prover generate-skeleton \\
        --config btb_fv_config.py -o prove_btb.py

Usage (library)::

    from fv_cl_rtl.auto.skeleton import generate_skeleton
    from fv_cl_rtl.auto.fv_config import FVConfig
    config = FVConfig.load('btb_fv_config.py')
    src = generate_skeleton(config)
    open('prove_btb.py', 'w').write(src)
"""

from typing import Any, Dict, List, Optional, Tuple

from .fv_config import ArraySpec, FVConfig, InputMapping, StateMapping


# ============================================================
# Internal helpers
# ============================================================

def _z3_decl(var_name: str, width: int) -> str:
    """Return a Z3 constructor expression for a variable of the given width.

    ``width == 0`` means Bool; otherwise ``BitVec(name, width)``.
    """
    if width == 0:
        return f"Bool({var_name!r})"
    return f"BitVec({var_name!r}, {width})"


def _infer_input_width(field_name: str, config: FVConfig) -> int:
    """Infer input width using the same heuristic as ``prover._infer_input_width``.

    Kept here (rather than imported) so the skeleton module has no dependency
    on ``prover`` — the skeleton generator must remain importable even if the
    prover module has heavy import-time side effects.
    """
    if field_name in config.input_widths:
        return config.input_widths[field_name]
    if "valid" in field_name or "val" in field_name:
        return 0
    if "pc" in field_name:
        return config.params.get("cfg_addr_bits", 8)
    if "tag" in field_name:
        return config.params.get("cfg_tag_bits", 4)
    if "target" in field_name:
        return config.params.get("cfg_addr_bits", 8)
    if "type" in field_name:
        return 3
    if any(s in field_name for s in
           ("call", "return", "indirect", "uncond", "size")):
        return 0
    return 0


def _collect_state_entries(
    config: FVConfig,
) -> List[Tuple[str, int, bool, Optional[ArraySpec], Optional[StateMapping]]]:
    """Collect (flat_name, width, is_array, aspec, sm) for every state slot.

    For scalar mappings the flat_name is ``sm.cl_name``.
    For array mappings the flat_name follows :meth:`ArraySpec.flat_name`.
    The CL name is used as the canonical shared key (matching the prover).
    """
    entries: List[Tuple[str, int, bool, Optional[ArraySpec],
                        Optional[StateMapping]]] = []
    for sm in config.state_mappings:
        if sm.is_array and sm.array_spec:
            aspec = None
            for a in config.array_specs:
                if a.cl_name == sm.array_spec:
                    aspec = a
                    break
            if aspec is None:
                # Skip silently — prover will surface this as an error at
                # proof time. The skeleton should still emit valid Python.
                continue
            for i in range(aspec.dim1):
                for j in range(aspec.dim2):
                    for field_name in aspec.fields:
                        flat = aspec.flat_name(i, j, field_name)
                        width = aspec.field_widths.get(field_name, 8)
                        entries.append((flat, width, True, aspec, sm))
        else:
            entries.append((sm.cl_name, sm.width, False, None, sm))
    return entries


def _collect_input_entries(
    config: FVConfig,
) -> List[Tuple[str, int]]:
    """Collect (cl_input_name, width) for every shared input.

    Mirrors the prover's input construction: iterate ``input_mappings``,
    use the *value* of each ``rtl_signals`` entry (the CL-side name) as the
    shared input key, infer width via :func:`_infer_input_width`, and add the
    canonical ``flush_val`` / ``update_val`` / ``access_val`` operation-valid
    inputs.
    """
    seen: Dict[str, int] = {}
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            if cl_field not in seen:
                seen[cl_field] = _infer_input_width(cl_field, config)
    for op_name in ("flush_val", "update_val", "access_val"):
        if op_name not in seen:
            seen[op_name] = 0
    return list(seen.items())


def _module_name_from_config(config: FVConfig) -> str:
    """Derive a short module name from the RTL class path.

    ``o3_rtl.btb_rtl.BTBRTL`` -> ``btb`` (lowercased, ``rtl`` suffix stripped).
    """
    rtl_class = config.rtl_class_path.rsplit(".", 1)[-1]
    name = rtl_class
    for suffix in ("RTL", "Rtl", "rtl"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name.lower() or "module"


def _default_output_path(config: FVConfig) -> str:
    """Default output filename: ``prove_<module>.py``."""
    return f"prove_{_module_name_from_config(config)}.py"


# ============================================================
# Section emitters
# ============================================================

def _emit_header(config: FVConfig) -> str:
    mod_name = _module_name_from_config(config)
    return f'''"""Level 1 proof skeleton for {mod_name} (auto-generated).

This file was generated by ``fv_cl_rtl generate-skeleton`` from:
  CL:  {config.cl_class_path}
  RTL: {config.rtl_class_path}

Fill in the two transition functions (``cl_next_state`` and
``rtl_next_state``) below, then run::

    python3 prove_{mod_name}.py

The proof checks: for all states satisfying the coupling invariant and all
legal inputs, the CL and RTL next-state functions agree on every shared
state field.  ``unsat`` means PROVEN; ``sat`` means a counterexample was
found (printed below).

Cross-references:
  * Level 2 (RTL-auto + CL-manual): ``prove_equivalence()`` in prover.py
  * Level 3 (full automation):      ``prove_with_config()`` in prover.py
  * ADR-0009: design rationale for this skeleton generator
"""

from z3 import (
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, sat, unsat,
)
'''


def _emit_state_section(config: FVConfig) -> Tuple[str, List[str]]:
    """Emit the CL/RTL state variable declarations and dict construction.

    Returns ``(section_source, shared_state_keys)`` where ``shared_state_keys``
    is the list of canonical flat names (used by the coupling invariant and
    goal sections).
    """
    entries = _collect_state_entries(config)
    lines: List[str] = []
    lines.append("# ---------------------------------------------------------------------------")
    lines.append("# Z3 state variables (CL and RTL copies of every shared state field)")
    lines.append("# ---------------------------------------------------------------------------")
    lines.append("cl_state = {}")
    lines.append("rtl_state = {}")
    lines.append("")
    keys: List[str] = []
    for flat, width, is_array, aspec, sm in entries:
        cl_var = f"cl_{flat}"
        rtl_var = f"rtl_{flat}"
        lines.append(f"{cl_var} = {_z3_decl(cl_var, width)}")
        lines.append(f"{rtl_var} = {_z3_decl(rtl_var, width)}")
        lines.append(f"cl_state[{flat!r}] = {cl_var}")
        lines.append(f"rtl_state[{flat!r}] = {rtl_var}")
        lines.append("")
        keys.append(flat)
    return "\n".join(lines) + "\n", keys


def _emit_input_section(config: FVConfig) -> Tuple[str, List[str]]:
    """Emit the shared input variable declarations and dict construction.

    Returns ``(section_source, input_keys)``.
    """
    entries = _collect_input_entries(config)
    lines: List[str] = []
    lines.append("# ---------------------------------------------------------------------------")
    lines.append("# Z3 input variables (shared between CL and RTL)")
    lines.append("# ---------------------------------------------------------------------------")
    lines.append("inputs = {}")
    lines.append("")
    keys: List[str] = []
    for name, width in entries:
        var = f"inp_{name}"
        lines.append(f"{var} = {_z3_decl(var, width)}")
        lines.append(f"inputs[{name!r}] = {var}")
        lines.append("")
        keys.append(name)
    return "\n".join(lines) + "\n", keys


def _emit_transition_function(name: str, doc: str) -> str:
    return f'''def {name}(state, inputs):
    """{doc}

    Replace the empty body with the transition logic.  ``state`` is the
    pre-state dict (flat_name -> Z3 var); ``inputs`` is the input dict
    (input_name -> Z3 var).  Return a dict mapping the same flat_names to
    Z3 expressions for the next-state values.
    """
    ns = {{}}
    # TODO: for each state field, compute ns[flat_name] from state and inputs.
    # Example (scalar):
    #   ns["head"] = state["head"] + BitVecVal(1, 8)
    # Example (array element field):
    #   ns["_state_entries_0_0_valid"] = inputs["update_val"]
    return ns
'''


def _emit_coupling_invariant(keys: List[str]) -> str:
    if not keys:
        body = "state_equiv = BoolVal(True)  # no shared state fields"
    else:
        clauses = ", ".join(f"cl_state[{k!r}] == rtl_state[{k!r}]" for k in keys)
        body = f"state_equiv = And({clauses})"
    return f'''# ---------------------------------------------------------------------------
# Coupling invariant: CL pre-state == RTL pre-state on every shared field
# ---------------------------------------------------------------------------
{body}
'''


def _emit_goal(keys: List[str]) -> str:
    if not keys:
        body = ("next_diff = BoolVal(False)  # no shared fields -> trivially proven "
                "(fill in transition functions first)")
    else:
        clauses = ", ".join(
            f"cl_next[{k!r}] != rtl_next[{k!r}]" for k in keys)
        body = f"next_diff = Or({clauses})"
    return f'''# ---------------------------------------------------------------------------
# Goal (negated): CL and RTL next-states DIFFER on some shared field
# ---------------------------------------------------------------------------
{body}
'''


def _emit_next_state_calls() -> str:
    return '''# ---------------------------------------------------------------------------
# Compute next states (calls the transition functions defined above)
# ---------------------------------------------------------------------------
cl_next = cl_next_state(cl_state, inputs)
rtl_next = rtl_next_state(rtl_state, inputs)

if not cl_next or not rtl_next:
    print("ERROR: transition functions return empty dicts.")
    print("       Fill in cl_next_state() and rtl_next_state() in this file.")
    raise SystemExit(1)
'''


def _emit_solver_and_main(config: FVConfig, mod_name: str) -> str:
    timeout = config.timeout_ms
    return f'''# ---------------------------------------------------------------------------
# Solver setup and proof
# ---------------------------------------------------------------------------
solver = Solver()
solver.set("timeout", {timeout})
solver.add(state_equiv)
solver.add(next_diff)

print("=" * 60)
print("Level 1 proof: {mod_name}")
print("=" * 60)
print(f"  State fields: {{len(cl_state)}}")
print(f"  Input fields: {{len(inputs)}}")
print(f"  Timeout:      {timeout}ms")
print()

result = solver.check()
if result == unsat:
    print("PROVEN: CL and RTL next-states are equivalent for all states/inputs.")
    raise SystemExit(0)
elif result == sat:
    print("COUNTEREXAMPLE found:")
    model = solver.model()
    for name, var in cl_state.items():
        cl_val = model.eval(var, model_completion=True)
        rtl_val = model.eval(rtl_state[name], model_completion=True)
        marker = "  " if str(cl_val) == str(rtl_val) else " *"
        print(f"{{marker}} {{name}}: CL={{cl_val}} RTL={{rtl_val}}")
    print()
    print("Inputs:")
    for name, var in inputs.items():
        print(f"  {{name}} = {{model.eval(var, model_completion=True)}}")
    print()
    print("Next-state values (mismatched fields marked with *):")
    for name in cl_next:
        if name in rtl_next:
            cl_v = model.eval(cl_next[name], model_completion=True)
            rtl_v = model.eval(rtl_next[name], model_completion=True)
            marker = "  " if str(cl_v) == str(rtl_v) else " *"
            print(f"{{marker}} {{name}}: CL={{cl_v}} RTL={{rtl_v}}")
    raise SystemExit(1)
else:
    print(f"UNKNOWN: solver returned {{result}} (try increasing --timeout).")
    raise SystemExit(2)


if __name__ == "__main__":
    pass
'''


# ============================================================
# Public API
# ============================================================

def generate_skeleton(config: FVConfig) -> str:
    """Generate the Level 1 proof skeleton source for the given FVConfig.

    The returned string is syntactically valid Python (passes ``compile()``)
    and runnable as a script, but the transition functions return empty
    dicts — the script will print an error and exit until the user fills
    them in.

    Args:
        config: Loaded :class:`FVConfig`.

    Returns:
        The skeleton source code as a string.
    """
    mod_name = _module_name_from_config(config)
    parts: List[str] = []
    parts.append(_emit_header(config))
    parts.append("")
    state_src, state_keys = _emit_state_section(config)
    parts.append(state_src)
    input_src, input_keys = _emit_input_section(config)
    parts.append(input_src)
    parts.append(_emit_transition_function(
        "cl_next_state",
        "CL next-state function — mirror the CL @update_ff logic."))
    parts.append(_emit_transition_function(
        "rtl_next_state",
        "RTL next-state function — mirror the RTL @update_ff logic."))
    parts.append(_emit_next_state_calls())
    parts.append(_emit_coupling_invariant(state_keys))
    parts.append(_emit_goal(state_keys))
    parts.append(_emit_solver_and_main(config, mod_name))
    return "\n".join(parts).rstrip() + "\n"


def default_output_path(config: FVConfig) -> str:
    """Return the default output filename for a skeleton generated from ``config``."""
    return _default_output_path(config)
