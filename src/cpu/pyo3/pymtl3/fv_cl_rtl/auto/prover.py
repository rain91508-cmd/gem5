"""Automated CL↔RTL formal equivalence prover.

This module orchestrates the full proof:
1. Analyze the CL model (source code → schema + AST)
2. Analyze the RTL model (elaboration → schema + AST)
3. Compare schemas (detect extra RTL state → refinement mapping needed)
4. Translate both transition functions to Z3
5. Set up the equivalence proof (coupling invariant + negation)
6. Run Z3 solver
7. Report: PROVEN equivalent or COUNTEREXAMPLE found

Usage:
    from fv_cl_rtl.auto.prover import prove_equivalence
    result = prove_equivalence(
        cl_class=BTBCL,
        rtl_class=BTBRTL,
        rtl_params={"cfg_num_entries": 4, "cfg_assoc": 2, ...},
    )
"""

import importlib
import os
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from z3 import (
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, If, Implies,
    sat, unsat, unknown, simplify, ULT, UGE, ZeroExt,
)

from .schema import FieldSpec, StateSchema, schemas_match, find_extra_rtl_state
from .rtl_to_z3 import analyze_and_translate_rtl, analyze_rtl_model, translate_rtl_to_z3
from .cl_to_z3 import (
    analyze_and_translate_cl, analyze_cl_model, translate_cl_to_z3,
    translate_cl_rdy_to_z3, translate_cl_method_to_z3,
)
from .fv_config import FVConfig, ArraySpec, OutputMapping


def _sort_str(v) -> str:
    """Return a human-readable sort/width description for a value."""
    if hasattr(v, "sort"):
        s = v.sort()
        if hasattr(s, "size"):
            return f"BitVec({s.size()})"
        return str(s)
    if isinstance(v, bool):
        return "Bool"
    return f"{type(v).__name__}"


def _build_input_invariants(shared_inputs: Dict[str, Any], config: FVConfig) -> List[Any]:
    """Build input-range invariants to exclude illegal values.

    For storage-manager-like models, thread IDs must be < cfg_num_threads
    and array indices must be < cfg_depth.  These are assumptions about
    the legal input space; the equivalence proof only needs to hold for
    inputs that satisfy the interface contract.
    """
    constraints = []
    num_threads = config.params.get("cfg_num_threads", 1)
    depth = config.params.get("cfg_depth", 4)

    for name, var in shared_inputs.items():
        # Skip boolean inputs
        if not hasattr(var, "sort") or var.sort().name() != "bv":
            continue

        # Thread IDs must be in [0, cfg_num_threads)
        if name.endswith("_tid"):
            limit = num_threads
            if limit < (1 << var.sort().size()):
                constraints.append(ULT(var, BitVecVal(limit, var.sort().size())))

        # Direct array indices must be in [0, cfg_depth)
        if name in ("write_idx",):
            limit = depth
            if limit < (1 << var.sort().size()):
                constraints.append(ULT(var, BitVecVal(limit, var.sort().size())))

    return constraints


# ============================================================
# Proof Result
# ============================================================

@dataclass
class ProofResult:
    """Result of an equivalence proof."""
    status: str           # "proven" | "counterexample" | "unknown" | "error"
    message: str
    counterexample: Optional[Dict[str, Any]] = None
    cl_schema: Optional[StateSchema] = None
    rtl_schema: Optional[StateSchema] = None
    extra_rtl_state: Optional[List[FieldSpec]] = None
    counterexample_test: Optional[str] = None  # Runnable Python test source (ADR-0004)

    def __str__(self):
        lines = [f"Status: {self.status.upper()}", f"Message: {self.message}"]
        if self.counterexample:
            lines.append("Counterexample:")
            for k, v in self.counterexample.items():
                lines.append(f"  {k} = {v}")
        if self.counterexample_test:
            lines.append("\nRunnable test case:")
            lines.append(self.counterexample_test)
        return "\n".join(lines)


# ============================================================
# Automated Prover
# ============================================================

def prove_equivalence(
    cl_class,
    rtl_class,
    rtl_params: Dict[str, Any],
    cl_next_state_func: Optional[Any] = None,
    rtl_next_state_func: Optional[Any] = None,
    timeout_ms: int = 30000,
    cl_schema: Optional[StateSchema] = None,
    rtl_schema: Optional[StateSchema] = None,
) -> ProofResult:
    """Prove formal equivalence between CL and RTL models.

    Two modes:
    1. **Auto mode**: Provide cl_class and rtl_class. The prover automatically
       analyzes both models and generates Z3 transition functions.
    2. **Manual mode**: Provide cl_next_state_func and rtl_next_state_func
       (Python callables that take (state_dict, input_dict) and return
       next_state_dict). Also provide cl_schema and rtl_schema if available.

    Args:
        cl_class: PyMTL3 CL Component class (auto mode) or None (manual mode)
        rtl_class: PyMTL3 RTL Component class (auto mode) or None (manual mode)
        rtl_params: RTL constructor parameters (auto mode only)
        cl_next_state_func: Manual Z3 transition function for CL
        rtl_next_state_func: Manual Z3 transition function for RTL
        timeout_ms: Z3 solver timeout in milliseconds
        cl_schema: Pre-built CL schema (manual mode)
        rtl_schema: Pre-built RTL schema (manual mode)

    Returns:
        ProofResult with status and details.
    """
    print("=" * 60)
    print("Automated CL ↔ RTL Formal Equivalence Proof")
    print("=" * 60)

    # Determine mode
    manual_mode = cl_class is None and cl_next_state_func is not None

    if manual_mode:
        # Manual mode: use provided schemas or create a simple one
        print("\nManual mode: using provided transition functions.")

        if cl_schema is None:
            return ProofResult(
                status="error",
                message="Manual mode requires cl_schema to be provided.",
            )

        schema = cl_schema
        cl_state = {}
        rtl_state = {}
        cl_inputs = {}
        for f in schema.state_fields:
            if f.is_bool:
                cl_state[f.name] = Bool(f"cl_{f.name}")
                rtl_state[f.name] = Bool(f"rtl_{f.name}")
            else:
                cl_state[f.name] = BitVec(f"cl_{f.name}", f.width)
                rtl_state[f.name] = BitVec(f"rtl_{f.name}", f.width)
        for f in schema.input_fields:
            if f.is_bool:
                cl_inputs[f.name] = Bool(f"inp_{f.name}")
            else:
                cl_inputs[f.name] = BitVec(f"inp_{f.name}", f.width)

        cl_ns = cl_next_state_func
        rtl_ns = rtl_next_state_func
        extra_rtl = []
        rtl_schema = cl_schema  # Same schema in manual mode

        print(f"  State fields: {len(schema.state_fields)}")
        print(f"  Input fields: {len(schema.input_fields)}")

    else:
        # Auto mode: analyze both models
        # Step 1: Analyze CL model
        print("\nStep 1: Analyzing CL model...")
        try:
            cl_schema_auto, cl_state_auto, cl_inputs_auto, cl_ns_auto, cl_reset = \
                analyze_and_translate_cl(cl_class)
            print(f"  CL model: {cl_schema_auto.name}")
            print(f"  State fields: {len(cl_schema_auto.state_fields)}")
            print(f"  Input fields: {len(cl_schema_auto.input_fields)}")
        except Exception as e:
            return ProofResult(
                status="error",
                message=f"CL analysis failed: {e}",
            )

        # Step 2: Analyze RTL model
        print("\nStep 2: Analyzing RTL model...")
        try:
            rtl_schema_auto, rtl_state_auto, rtl_inputs_auto, rtl_ns_auto, rtl_reset = \
                analyze_and_translate_rtl(rtl_class, rtl_params)
            print(f"  RTL model: {rtl_schema_auto.name}")
            print(f"  State fields: {len(rtl_schema_auto.state_fields)}")
            print(f"  Input fields: {len(rtl_schema_auto.input_fields)}")
        except Exception as e:
            return ProofResult(
                status="error",
                message=f"RTL analysis failed: {e}",
            )

        # Step 3: Compare schemas
        print("\nStep 3: Comparing schemas...")
        extra_rtl = find_extra_rtl_state(cl_schema_auto, rtl_schema_auto)
        if extra_rtl:
            print(f"  WARNING: RTL has {len(extra_rtl)} extra state fields (pipeline/skid):")
            for f in extra_rtl:
                print(f"    - {f.name} ({f.width} bits)")
            print("  Refinement mapping required. See formal-equivalence-checking.md.")

        if not schemas_match(cl_schema_auto, rtl_schema_auto):
            print("  Schemas do not match exactly (different state/input fields).")
            print("  Attempting proof on common fields only...")
            common_state = set(cl_schema_auto.state_field_names()) & set(rtl_schema_auto.state_field_names())
            if not common_state:
                return ProofResult(
                    status="error",
                    message="No common state fields between CL and RTL. Cannot prove.",
                    cl_schema=cl_schema_auto,
                    rtl_schema=rtl_schema_auto,
                    extra_rtl_state=extra_rtl,
                )
        else:
            print("  Schemas match. Simple equivalence proof applicable.")

        # Step 4: Get transition functions
        print("\nStep 4: Generating Z3 transition functions...")
        cl_ns = cl_next_state_func if cl_next_state_func else cl_ns_auto
        rtl_ns = rtl_next_state_func if rtl_next_state_func else rtl_ns_auto

        if cl_ns is None and rtl_ns is None:
            print("  Both auto-translations failed. Manual transition functions required.")
            return ProofResult(
                status="error",
                message=(
                    "Automated translation failed for both CL and RTL. "
                    "Provide manual cl_next_state_func and rtl_next_state_func. "
                    "See formal-equivalence-checking.md for the manual workflow."
                ),
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
                extra_rtl_state=extra_rtl,
            )

        if cl_ns is None:
            print("  CL auto-translation failed. Provide manual cl_next_state_func.")
            return ProofResult(
                status="error",
                message="CL→Z3 auto-translation incomplete. Provide manual transition function.",
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
            )

        if rtl_ns is None:
            print("  RTL auto-translation failed. Provide manual rtl_next_state_func.")
            return ProofResult(
                status="error",
                message="RTL→Z3 auto-translation incomplete. Provide manual transition function.",
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
            )

        print("  Both transition functions generated successfully.")

        schema = cl_schema_auto
        cl_state = cl_state_auto
        rtl_state = rtl_state_auto
        cl_inputs = cl_inputs_auto
        cl_schema = cl_schema_auto
        rtl_schema = rtl_schema_auto

    # Step 5: Set up equivalence proof
    print("\nSetting up equivalence proof...")

    # Use shared state/input variables (from CL schema, since they match)
    shared_state = cl_state
    shared_inputs = cl_inputs

    # Coupling invariant: CL state == RTL state (for matching fields)
    state_equiv_constraints = []
    for f in cl_schema.state_fields:
        if f.name in rtl_state:
            cl_var = cl_state[f.name]
            rtl_var = rtl_state[f.name]
            state_equiv_constraints.append(cl_var == rtl_var)

    if not state_equiv_constraints:
        return ProofResult(
            status="error",
            message="No common state variables to compare.",
        )

    state_equiv = And(*state_equiv_constraints)

    # Compute next states using the shared transition functions
    cl_next = cl_ns(shared_state, shared_inputs)
    rtl_next = rtl_ns(rtl_state, shared_inputs)

    # Next-state equivalence: all common fields must match
    next_diff_constraints = []
    for f in cl_schema.state_fields:
        if f.name in cl_next and f.name in rtl_next:
            next_diff_constraints.append(cl_next[f.name] != rtl_next[f.name])

    if not next_diff_constraints:
        return ProofResult(
            status="error",
            message="No common next-state variables to compare.",
        )

    next_diff = Or(*next_diff_constraints)

    # Step 6: Run Z3 solver
    print("\nStep 6: Running Z3 solver...")
    print(f"  Timeout: {timeout_ms}ms")

    solver = Solver()
    solver.set("timeout", timeout_ms)

    # Check: state_equiv ∧ ¬next_equiv → unsat means PROVEN
    solver.add(state_equiv)
    solver.add(next_diff)

    result = solver.check()

    if result == unsat:
        print("  PROVEN: Next states are equivalent for all states/inputs.")
        return ProofResult(
            status="proven",
            message="CL and RTL models are PROVEN equivalent for all states and inputs.",
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )

    elif result == sat:
        print("  COUNTEREXAMPLE FOUND!")
        model = solver.model()

        # Extract counterexample values
        counterexample = {}
        for f in cl_schema.input_fields:
            var = cl_inputs[f.name]
            val = model.eval(var, model_completion=True)
            counterexample[f"input.{f.name}"] = str(val)

        for f in cl_schema.state_fields:
            if f.name in cl_state:
                cl_val = model.eval(cl_state[f.name], model_completion=True)
                counterexample[f"state.{f.name}"] = str(cl_val)

        # Show differing next-state values
        for f in cl_schema.state_fields:
            if f.name in cl_next and f.name in rtl_next:
                cl_val = model.eval(cl_next[f.name], model_completion=True)
                rtl_val = model.eval(rtl_next[f.name], model_completion=True)
                if str(cl_val) != str(rtl_val):
                    counterexample[f"MISMATCH.{f.name}"] = f"CL={cl_val}, RTL={rtl_val}"

        return ProofResult(
            status="counterexample",
            message="CL and RTL models differ for some state/input combination.",
            counterexample=counterexample,
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )

    else:
        print(f"  UNKNOWN (timeout or undecidable): {result}")
        return ProofResult(
            status="unknown",
            message=f"Z3 returned {result}. Try increasing timeout or reducing parameters.",
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )


# ============================================================
# Config-Based Proof (solves schema mismatch)
# ============================================================

def _import_class(class_path: str):
    """Import a class from a dotted module path (e.g. 'o3.btb_cl.BTBCL')."""
    module_path, class_name = class_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def _build_lru_invariant(state_vars: Dict[str, Any], config: FVConfig) -> Any:
    """Build a coupling invariant that LRU arrays are valid permutations.

    The BTB proof (and similar cache-like structures) can produce
    counterexamples where the LRU list contains duplicates or out-of-range
    values.  Such states are unreachable from reset if the update logic
    preserves the permutation property.  Asserting the invariant on the
    pre-state excludes these spurious counterexamples and lets the one-step
    equivalence proof focus on reachable states.

    The invariant asserts, for each LRU set:
      - every way index is in [0, cfg_assoc)
      - all way indices within a set are pairwise distinct
    """
    cfg_assoc = config.params.get("cfg_assoc", 2)
    if cfg_assoc <= 1:
        return BoolVal(True)

    constraints = []
    for aspec in config.array_specs:
        if aspec.cl_name not in ("lru", "_state_lru"):
            continue
        for i in range(aspec.dim1):
            positions = []
            for j in range(aspec.dim2):
                flat = aspec.flat_name(i, j, "way")
                var = state_vars.get(flat)
                if var is None:
                    continue
                positions.append(var)
                # Range: 0 <= var < cfg_assoc
                constraints.append(UGE(var, BitVecVal(0, var.size())))
                constraints.append(ULT(var, BitVecVal(cfg_assoc, var.size())))
            # Pairwise distinct
            for a_idx, a_var in enumerate(positions):
                for b_var in positions[a_idx + 1:]:
                    constraints.append(a_var != b_var)

    if not constraints:
        return BoolVal(True)
    return And(*constraints)


def _build_storage_manager_invariant(state_vars: Dict[str, Any], config: FVConfig) -> Any:
    """Build a coupling invariant for StorageManager reachable states.

    In FTQ mode (cfg_support_squash_at_idx=False), the per-thread count,
    head, tail, and next-pointers form a consistent singly-linked list.
    Without these invariants, Z3 can pick unreachable pre-states (e.g.
    count=4 while head==tail) and report spurious differences.

    The invariant asserts, for each thread:
      - count == 0  <=>  head == INVALID and tail == INVALID
      - count > 0   =>  head != INVALID, tail != INVALID, nxt_ptr[tail] == INVALID
      - count == c  =>  tail is the (c-1)-th node reachable from head
      - count == c  =>  exactly c nodes are reachable from head
      - all reachable nodes are in [0, cfg_depth)
    """
    support_squash = config.params.get("cfg_support_squash_at_idx", True)
    if support_squash:
        # BPU mode: count is not maintained; no count-based invariant.
        return BoolVal(True)

    head = state_vars.get("_state_head")
    tail = state_vars.get("_state_tail")
    count = state_vars.get("_state_count")
    free_head = state_vars.get("_state_free_head")
    if head is None or tail is None or count is None or free_head is None:
        return BoolVal(True)

    # Only scalar case is supported (num_threads=1 via scalar_mappings).
    if not (hasattr(head, "sort") and head.sort().name() == "bv"):
        return BoolVal(True)

    ptr_bits = head.size()
    depth = config.params.get("cfg_depth", 4)
    INVALID = BitVecVal((1 << ptr_bits) - 1, ptr_bits)
    count_width = count.size()

    # Collect nxt_ptr state variables as a flat list nxt_ptr[i].
    nxt_ptr: List[Any] = []
    for i in range(depth):
        flat = f"_state_nxt_ptr_{i}_value"
        var = state_vars.get(flat)
        if var is None:
            return BoolVal(True)
        nxt_ptr.append(var)

    def _sym_nxt(idx: Any) -> Any:
        """Symbolic read of nxt_ptr[idx]."""
        result = INVALID
        for j in range(depth):
            result = If(idx == BitVecVal(j, ptr_bits), nxt_ptr[j], result)
        return result

    def _kth_node(k: int) -> Any:
        """Return the k-th node reachable from head, or INVALID."""
        idx = head
        for _ in range(k):
            idx = _sym_nxt(idx)
        return idx

    def _reachable_len(start: Any) -> Any:
        """Return the number of nodes reachable from start (capped at depth)."""
        result = BitVecVal(0, count_width)
        idx = start
        for _ in range(depth):
            valid = (idx != INVALID)
            result = If(valid, result + BitVecVal(1, count_width), result)
            idx = If(valid, _sym_nxt(idx), INVALID)
        return result

    def _is_reachable(start: Any, target: Any) -> Any:
        """Return True iff target is reachable from start within depth steps."""
        result = BoolVal(False)
        idx = start
        for _ in range(depth):
            valid = (idx != INVALID)
            result = Or(result, And(valid, idx == target))
            idx = If(valid, _sym_nxt(idx), INVALID)
        return result

    constraints = [
        # Empty <=> head/tail are INVALID
        Implies(count == BitVecVal(0, count_width),
                And(head == INVALID, tail == INVALID)),
        Implies(And(head == INVALID, tail == INVALID),
                count == BitVecVal(0, count_width)),
        # Non-empty => head/tail valid and tail.next == INVALID
        Implies(count != BitVecVal(0, count_width),
                And(head != INVALID,
                    tail != INVALID,
                    _sym_nxt(tail) == INVALID)),
        # Thread list length equals count
        _reachable_len(head) == count,
        # Free list length equals depth - count
        _reachable_len(free_head) == (BitVecVal(depth, count_width) - count),
    ]

    # For each possible non-zero count, tail must be the (count-1)-th node.
    for c in range(1, depth + 1):
        constraints.append(
            Implies(count == BitVecVal(c, count_width),
                    tail == _kth_node(c - 1))
        )

    # All reachable nodes are valid indices in [0, depth); thread and free
    # lists are disjoint.
    for i in range(depth):
        idx_val = BitVecVal(i, ptr_bits)
        in_list = _is_reachable(head, idx_val)
        in_free = _is_reachable(free_head, idx_val)
        constraints.append(Implies(in_list, ULT(idx_val, BitVecVal(depth, ptr_bits))))
        constraints.append(Implies(in_free, ULT(idx_val, BitVecVal(depth, ptr_bits))))
        constraints.append(Not(And(in_list, in_free)))

    return And(*constraints)


# Dispatch table for module-specific state invariant builders.
# Each builder receives the shared Z3 state variables and the FVConfig.
_INVARIANT_BUILDERS = {
    "lru": _build_lru_invariant,
    "storage_manager": _build_storage_manager_invariant,
}


# ============================================================
# Output and handshake equivalence constraints (ADR-0006)
# ============================================================

def _build_output_constraints(
    cl_analysis,
    cl_state: Dict[str, Any],
    cl_inputs: Dict[str, Any],
    rtl_next_state: Dict[str, Any],
    shared_inputs: Dict[str, Any],
    config: FVConfig,
) -> Tuple[List[Any], List[Any]]:
    """Build output/rdy equivalence GOALS and val-consistency ASSUMPTIONS.

    Per ADR-0006, output and rdy equivalence are proof GOALS (negated and
    checked by the solver), not assumptions.  Only val consistency
    (``RTL.recv.val == CL.val``) is an assumption — both models observing
    the same input transaction is part of the interface contract.

    For each ``OutputMapping`` in the config:
      - Translate the CL method body to Z3 → ``cl_return`` (dict or scalar)
      - For each ``return_fields`` entry: build goal
        ``CL.return[field] == RTL.output_signal``
      - If ``rtl_val`` is set: build goal ``CL.val == RTL.send.val``
        (where ``CL.val`` mirrors the input val, since both models see
        the same transaction)
      - If ``rtl_rdy`` is set: translate the CL ``rdy()`` function and
        build goal ``CL.rdy() == RTL.recv.rdy``

    Args:
        cl_analysis: CLAnalysis from ``analyze_cl_model``.
        cl_state: Z3 state variables (pre-state).
        cl_inputs: Z3 input variables.
        rtl_next_state: RTL translator output (where @update wires land).
        shared_inputs: Shared input Z3 variables (for val consistency).
        config: FVConfig with output_mappings.

    Returns:
        (goals, assumptions) where:
          - goals: list of Z3 boolean expressions that must hold (negated
            and checked by the solver as part of the combined goal).
          - assumptions: list of Z3 boolean expressions added to the
            antecedent (val consistency).
    """
    from z3 import Bool, BoolVal, And, Or, Implies, If

    goals: List[Any] = []
    assumptions: List[Any] = []

    for om in config.output_mappings:
        cl_method = om.cl_method

        # --- Locate the CL method AST -------------------------------------
        # callee_method_asts is keyed by method name (the function def name).
        method_ast = cl_analysis.callee_method_asts.get(cl_method)
        if method_ast is None:
            # Try matching by stripping common suffixes (e.g., "_method")
            for name, ast in cl_analysis.callee_method_asts.items():
                if name == cl_method or cl_method.startswith(name):
                    method_ast = ast
                    break
        if method_ast is None:
            print(f"  WARNING: No CL method '{cl_method}' found for output mapping")
            continue

        # --- Resolve method_args (for methods with runtime arguments) -----
        # method_args maps a parameter name to either:
        #   - a string: the shared input name (scalar argument)
        #   - a dict: {field_name: shared_input_name} for struct arguments
        #     (e.g., req.btb_access_pc → shared input access_pc)
        #   - an int: a constant value (e.g., tid=0 for cfg_num_threads=1)
        resolved_args = {}
        for arg_name, arg_spec in om.method_args.items():
            if isinstance(arg_spec, dict):
                # Struct argument: build a dict of field→Z3 expr
                struct_val = {}
                for field_name, input_name in arg_spec.items():
                    if input_name in shared_inputs:
                        struct_val[field_name] = shared_inputs[input_name]
                    else:
                        print(f"  WARNING: method_arg '{arg_name}.{field_name}' "
                              f"references unknown input '{input_name}' for "
                              f"method '{cl_method}'")
                resolved_args[arg_name] = struct_val
            elif isinstance(arg_spec, int) and not isinstance(arg_spec, bool):
                # Constant integer argument (e.g., tid=0 for cfg_num_threads=1)
                # Determine width from input_widths config or default to 8 bits
                width = config.input_widths.get(f"{arg_name}", 8)
                if width == 0:
                    # Boolean argument
                    resolved_args[arg_name] = BoolVal(bool(arg_spec))
                else:
                    resolved_args[arg_name] = BitVecVal(arg_spec, width)
            else:
                # Scalar argument — shared input name
                if arg_spec in shared_inputs:
                    resolved_args[arg_name] = shared_inputs[arg_spec]
                else:
                    print(f"  WARNING: method_arg '{arg_name}' references "
                          f"unknown input '{arg_spec}' for method '{cl_method}'")

        # --- Translate the CL method body to Z3 ---------------------------
        try:
            cl_return = translate_cl_method_to_z3(
                cl_analysis, method_ast, cl_state, cl_inputs,
                pending_mappings=config.pending_mappings,
                array_specs=config.get_array_spec_dict(),
                field_widths=config.get_field_widths(),
                scalar_mappings=config.scalar_mappings,
                method_args=resolved_args,
            )
        except Exception as e:
            import os
            if os.environ.get("DEBUG_RTL_FV"):
                import traceback
                traceback.print_exc()
            print(f"  WARNING: Failed to translate method '{cl_method}': {e}")
            continue

        import os
        if os.environ.get("DEBUG_RTL_FV"):
            print(f"  [output] method '{cl_method}' return type: {type(cl_return).__name__}")
            if isinstance(cl_return, dict):
                print(f"  [output]   keys: {list(cl_return.keys())}")

        if cl_return is None:
            # Void method — no return value to compare.  Still may have
            # rdy/val to verify.
            pass

        # --- Build return-value equivalence goals -------------------------
        if cl_return is not None and om.return_fields:
            for cl_field, rtl_signal in om.return_fields.items():
                rtl_expr = rtl_next_state.get(rtl_signal)
                if rtl_expr is None:
                    print(f"  WARNING: RTL output '{rtl_signal}' not found "
                          f"in rtl_next_state for method '{cl_method}'")
                    continue

                # Extract the CL-side field value.
                if isinstance(cl_return, dict):
                    cl_expr = cl_return.get(cl_field)
                elif cl_field == "_return":
                    cl_expr = cl_return
                else:
                    # Scalar return but field name is not "_return" —
                    # treat the whole return as the field value.
                    cl_expr = cl_return

                if cl_expr is None:
                    print(f"  WARNING: CL return field '{cl_field}' not found "
                          f"for method '{cl_method}'")
                    continue

                # Coerce both sides to compatible sorts before comparing.
                cl_expr, rtl_expr = _coerce_output_pair(cl_expr, rtl_expr)
                if cl_expr is not None and rtl_expr is not None:
                    goals.append(cl_expr == rtl_expr)

        # --- Build rdy equivalence goal -----------------------------------
        if om.rtl_rdy is not None:
            rtl_rdy_expr = rtl_next_state.get(om.rtl_rdy)
            if rtl_rdy_expr is None:
                print(f"  WARNING: RTL rdy '{om.rtl_rdy}' not found "
                      f"in rtl_next_state for method '{cl_method}'")
            else:
                # Locate and translate the CL rdy() function.
                rdy_ast = cl_analysis.rdy_method_asts.get(cl_method)
                if rdy_ast is None:
                    for port_name, ast in cl_analysis.rdy_method_asts.items():
                        if port_name == cl_method or cl_method.startswith(port_name):
                            rdy_ast = ast
                            break
                if rdy_ast is not None:
                    try:
                        cl_rdy_expr = translate_cl_rdy_to_z3(
                            cl_analysis, rdy_ast, cl_state, cl_inputs,
                            pending_mappings=config.pending_mappings,
                            array_specs=config.get_array_spec_dict(),
                            field_widths=config.get_field_widths(),
                            scalar_mappings=config.scalar_mappings,
                        )
                    except Exception as e:
                        print(f"  WARNING: Failed to translate rdy() for "
                              f"'{cl_method}': {e}")
                        cl_rdy_expr = None

                    if cl_rdy_expr is not None:
                        cl_rdy_expr, rtl_rdy_expr = _coerce_output_pair(
                            cl_rdy_expr, rtl_rdy_expr)
                        if cl_rdy_expr is not None and rtl_rdy_expr is not None:
                            goals.append(cl_rdy_expr == rtl_rdy_expr)
                # If no rdy AST: skip (the CL model has no rdy for this method)

        # --- Build val equivalence goal (for SendIfcRTL outputs) ----------
        if om.rtl_val is not None:
            rtl_val_expr = rtl_next_state.get(om.rtl_val)
            if rtl_val_expr is None:
                print(f"  WARNING: RTL val '{om.rtl_val}' not found "
                      f"in rtl_next_state for method '{cl_method}'")
            else:
                # For SendIfcRTL outputs, CL.val mirrors the input val
                # (the CL method is "called" when the input val is true).
                # Find the CL-side val input for this method from the
                # corresponding InputMapping.
                cl_val_expr = None
                for im in config.input_mappings:
                    if im.cl_method == cl_method:
                        for rtl_sig, cl_field in im.rtl_signals.items():
                            if cl_field.endswith("_val"):
                                cl_val_expr = shared_inputs.get(cl_field)
                                break
                        if cl_val_expr is not None:
                            break
                if cl_val_expr is not None:
                    cl_val_expr, rtl_val_expr = _coerce_output_pair(
                        cl_val_expr, rtl_val_expr)
                    if cl_val_expr is not None and rtl_val_expr is not None:
                        goals.append(cl_val_expr == rtl_val_expr)

    # --- Build val consistency ASSUMPTIONS (input-side val agreement) ----
    # For each InputMapping, RTL.recv.val == CL.val (both models see the
    # same input transaction).  This is an assumption, not a goal.
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            if cl_field.endswith("_val"):
                cl_val = shared_inputs.get(cl_field)
                rtl_val = shared_inputs.get(cl_field)  # shared_inputs are shared
                # The RTL side reads the same shared input, so val consistency
                # is implicit.  We only need to assert it when the RTL signal
                # name differs from the CL field name AND both map to the same
                # shared input.  In practice this is already handled by the
                # shared_inputs construction, so no explicit constraint needed.
                break

    return goals, assumptions


def _coerce_output_pair(cl_expr: Any, rtl_expr: Any) -> Tuple[Any, Any]:
    """Coerce a CL output expression and RTL output expression to compatible
    Z3 sorts so that ``==`` comparison succeeds.

    Handles:
    - Python bool/int vs Z3 Bool/BitVec
    - BitVec width mismatches (extend the narrower side)
    - Bool vs BitVec(1)
    """
    from z3 import BitVecVal, BoolVal, BoolRef

    # Normalize Python bools to Z3 BoolVal.
    if isinstance(cl_expr, bool):
        cl_expr = BoolVal(cl_expr)
    if isinstance(rtl_expr, bool):
        rtl_expr = BoolVal(rtl_expr)

    # Normalize Python ints to BitVec matching the other side.
    if isinstance(cl_expr, int) and not isinstance(cl_expr, bool):
        if hasattr(rtl_expr, "sort") and rtl_expr.sort().name() == "bv":
            cl_expr = BitVecVal(cl_expr, rtl_expr.sort().size())
        else:
            cl_expr = BoolVal(bool(cl_expr))
    if isinstance(rtl_expr, int) and not isinstance(rtl_expr, bool):
        if hasattr(cl_expr, "sort") and cl_expr.sort().name() == "bv":
            rtl_expr = BitVecVal(rtl_expr, cl_expr.sort().size())
        else:
            rtl_expr = BoolVal(bool(rtl_expr))

    # Bool vs BitVec(1): convert Bool to BitVec(1).
    if isinstance(cl_expr, BoolRef) and \
       hasattr(rtl_expr, "sort") and rtl_expr.sort().name() == "bv" and \
       rtl_expr.sort().size() == 1:
        cl_expr = If(cl_expr, BitVecVal(1, 1), BitVecVal(0, 1))
    if isinstance(rtl_expr, BoolRef) and \
       hasattr(cl_expr, "sort") and cl_expr.sort().name() == "bv" and \
       cl_expr.sort().size() == 1:
        rtl_expr = If(rtl_expr, BitVecVal(1, 1), BitVecVal(0, 1))

    # BitVec width mismatch: zero-extend the narrower side.
    if hasattr(cl_expr, "sort") and hasattr(rtl_expr, "sort") and \
       cl_expr.sort().name() == "bv" and rtl_expr.sort().name() == "bv" and \
       cl_expr.sort().size() != rtl_expr.sort().size():
        cl_w = cl_expr.sort().size()
        rtl_w = rtl_expr.sort().size()
        if cl_w < rtl_w:
            cl_expr = ZeroExt(rtl_w - cl_w, cl_expr)
        else:
            rtl_expr = ZeroExt(cl_w - rtl_w, rtl_expr)

    return cl_expr, rtl_expr


def _build_state_invariants(state_vars: Dict[str, Any], config: FVConfig) -> Any:
    """Build all module-specific state invariants declared in the config.

    Supports both shorthand types (lru, storage_manager) and declarative
    types (permutation, linked_list, range). Returns a single Z3 expression
    (And of all invariants) or True if no invariants are configured.
    """
    constraints = []
    for inv in config.state_invariants:
        inv_type = inv.get("type")

        # Shorthand types — dispatch to existing builders
        if inv_type in _INVARIANT_BUILDERS:
            constraints.append(_INVARIANT_BUILDERS[inv_type](state_vars, config))
            continue

        # Declarative types (ADR-0001)
        builder = _DECLARATIVE_INVARIANT_BUILDERS.get(inv_type)
        if builder is None:
            raise ValueError(
                f"Unknown state invariant type '{inv_type}'. "
                f"Supported shorthand: {list(_INVARIANT_BUILDERS.keys())}, "
                f"declarative: {list(_DECLARATIVE_INVARIANT_BUILDERS.keys())}"
            )
        constraints.append(builder(state_vars, config, inv))

    if not constraints:
        return BoolVal(True)
    return And(*constraints)


# ============================================================
# Declarative state invariant builders (ADR-0001)
# ============================================================

def _build_permutation_invariant(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build a permutation invariant for an array field.

    Declares that the specified array field is a valid permutation of
    [0, domain_size). Every element must be in range and all elements
    must be pairwise distinct.

    Declaration format:
        {"type": "permutation", "array": "lru", "field": "way",
         "dim1": 2, "dim2": 2, "domain": "cfg_assoc"}
    """
    from z3 import BitVecVal, And, ULT, UGE

    array_name = spec.get("array", "")
    field_name = spec.get("field", "way")
    dim1 = spec.get("dim1", 0)
    dim2 = spec.get("dim2", 1)
    domain_param = spec.get("domain", "cfg_assoc")
    domain_size = config.params.get(domain_param, 2)

    if dim1 == 0:
        # Infer from array specs
        for aspec in config.array_specs:
            if aspec.cl_name == array_name or aspec.cl_name.lstrip("_") == array_name.lstrip("_"):
                dim1 = aspec.dim1
                dim2 = aspec.dim2
                break

    if dim1 == 0:
        return BoolVal(True)

    constraints = []
    for i in range(dim1):
        positions = []
        for j in range(dim2):
            # Try both 1D and 2D flat name patterns
            flat = f"{array_name}_{i}_{j}_{field_name}"
            if flat not in state_vars:
                flat = f"{array_name}_{i}_{field_name}"
            var = state_vars.get(flat)
            if var is None:
                continue
            positions.append(var)
            # Range: 0 <= var < domain_size
            constraints.append(UGE(var, BitVecVal(0, var.size())))
            constraints.append(ULT(var, BitVecVal(domain_size, var.size())))
        # Pairwise distinct
        for a_idx, a_var in enumerate(positions):
            for b_var in positions[a_idx + 1:]:
                constraints.append(a_var != b_var)

    if not constraints:
        return BoolVal(True)
    return And(*constraints)


def _build_range_invariant(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build a range invariant for a scalar field.

    Declares that the specified field must be in [min, max).

    Declaration format:
        {"type": "range", "field": "head", "min": 0, "max": "cfg_depth"}
    """
    from z3 import BitVecVal, And, ULT, UGE

    field_name = spec.get("field", "")
    min_val = spec.get("min", 0)
    max_param = spec.get("max", "")
    max_val = config.params.get(max_param, spec.get("max_val", 0))

    var = state_vars.get(field_name)
    if var is None:
        return BoolVal(True)

    constraints = []
    constraints.append(UGE(var, BitVecVal(min_val, var.size())))
    constraints.append(ULT(var, BitVecVal(max_val, var.size())))

    return And(*constraints)


def _build_linked_list_invariant(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build a linked-list consistency invariant.

    This is a declarative wrapper around _build_storage_manager_invariant
    that extracts parameters from the declaration instead of inferring them.

    Declaration format:
        {"type": "linked_list",
         "head": "_state_head", "tail": "_state_tail",
         "count": "_state_count", "free_head": "_state_free_head",
         "nxt_ptr": "_state_nxt_ptr", "depth": "cfg_depth"}
    """
    # Delegate to the existing storage_manager builder, which already
    # implements the full linked-list consistency check.
    # The declarative form is just a more explicit way to request it.
    return _build_storage_manager_invariant(state_vars, config)


# Dispatch table for declarative invariant types.
_DECLARATIVE_INVARIANT_BUILDERS = {
    "permutation": _build_permutation_invariant,
    "range": _build_range_invariant,
    "linked_list": _build_linked_list_invariant,
}


# ============================================================
# Redundant state invariants (ADR-0008)
#
# These are proof GOALS (negated and checked by the solver), not
# antecedents.  Each entry declares a redundant RTL flag and the Z3
# expression it should equal as a function of shared state.  The prover
# builds `rtl_next[flag] == defining_expr(shared_state)` and adds its
# negation to the goal disjunction — if sat, the counterexample shows
# the flag's RTL value and the expected value, making drift visible.
# ============================================================

def _resolve_redundant_array_spec(
    array_name: str, config: FVConfig,
) -> Optional[ArraySpec]:
    """Look up an ArraySpec by cl_name or rtl_name (or either stripped of '_')."""
    for aspec in config.array_specs:
        if aspec.cl_name == array_name or aspec.rtl_name == array_name:
            return aspec
        if aspec.cl_name.lstrip("_") == array_name.lstrip("_"):
            return aspec
        if aspec.rtl_name.lstrip("_") == array_name.lstrip("_"):
            return aspec
    return None


def _collect_array_field_terms(
    state_vars: Dict[str, Any], aspec: ArraySpec, field_name: str,
) -> List[Any]:
    """Collect the Z3 terms for every (i,j) element's `field_name` of `aspec`.

    Uses ArraySpec.flat_name to match the convention used to flatten the
    array into Z3 variables.  Returns only the terms actually present in
    `state_vars` (skips missing keys silently — callers decide whether
    an empty list is an error).
    """
    terms = []
    for i in range(aspec.dim1):
        for j in range(aspec.dim2):
            flat = aspec.flat_name(i, j, field_name)
            var = state_vars.get(flat)
            if var is not None:
                terms.append(var)
    return terms


def _build_redundant_any_valid(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build Z3 expr: Or(arr[i][j].field for all elements).

    The redundant flag should equal this OR-reduction.  Used for flags
    like `valid_dirty == any(entries[i].valid)`.

    Declaration format:
        {"rtl_signal": "valid_dirty", "defining_expr": "any_valid",
         "array": "_state_entries", "field": "valid"}
    """
    array_name = spec.get("array", "")
    field_name = spec.get("field", "valid")
    aspec = _resolve_redundant_array_spec(array_name, config)
    if aspec is None:
        print(f"  WARNING: redundant_state_invariants: array '{array_name}' "
              f"not found in config.array_specs")
        return BoolVal(False)
    terms = _collect_array_field_terms(state_vars, aspec, field_name)
    if not terms:
        print(f"  WARNING: redundant_state_invariants: no state vars found "
              f"for array '{array_name}' field '{field_name}'")
        return BoolVal(False)
    return Or(*terms)


def _build_redundant_all_valid(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build Z3 expr: And(arr[i][j].field for all elements).

    The redundant flag should equal this AND-reduction.  Used for flags
    like `all_valid == all(entries[i].valid)`.

    Declaration format:
        {"rtl_signal": "all_valid", "defining_expr": "all_valid",
         "array": "_state_entries", "field": "valid"}
    """
    array_name = spec.get("array", "")
    field_name = spec.get("field", "valid")
    aspec = _resolve_redundant_array_spec(array_name, config)
    if aspec is None:
        print(f"  WARNING: redundant_state_invariants: array '{array_name}' "
              f"not found in config.array_specs")
        return BoolVal(False)
    terms = _collect_array_field_terms(state_vars, aspec, field_name)
    if not terms:
        print(f"  WARNING: redundant_state_invariants: no state vars found "
              f"for array '{array_name}' field '{field_name}'")
        return BoolVal(False)
    return And(*terms)


def _build_redundant_count_eq(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build Z3 expr: (count of arr[i][j].field == constant).

    The redundant flag (Bool) should be True iff the number of array
    elements whose `field` is True equals `constant`.  Used for flags
    like `is_full == (count == cfg_depth)`.

    Declaration format:
        {"rtl_signal": "is_full", "defining_expr": "count_eq",
         "array": "_state_entries", "field": "valid",
         "constant": "cfg_depth"}    # int or config param name

    The count is computed as a Z3 Int (sum of If(field, 1, 0)) and
    compared to the constant; the result is a Bool, matching a 1-bit
    redundant flag.
    """
    from z3 import If, Int, Sum

    array_name = spec.get("array", "")
    field_name = spec.get("field", "valid")
    constant_spec = spec.get("constant", 0)
    aspec = _resolve_redundant_array_spec(array_name, config)
    if aspec is None:
        print(f"  WARNING: redundant_state_invariants: array '{array_name}' "
              f"not found in config.array_specs")
        return BoolVal(False)
    terms = _collect_array_field_terms(state_vars, aspec, field_name)
    if not terms:
        print(f"  WARNING: redundant_state_invariants: no state vars found "
              f"for array '{array_name}' field '{field_name}'")
        return BoolVal(False)
    # Resolve constant: either an int or a config param name (string).
    if isinstance(constant_spec, str):
        constant = config.params.get(constant_spec, 0)
    else:
        constant = constant_spec
    count_expr = Sum([If(t, 1, 0) for t in terms])
    return count_expr == constant


def _build_redundant_range_eq(
    state_vars: Dict[str, Any], config: FVConfig, spec: Dict[str, Any],
) -> Any:
    """Build Z3 expr: (min <= scalar_field < max).

    The redundant flag (Bool) should be True iff a scalar shared-state
    field lies in [min, max).  Used for flags like
    `head_in_range == (0 <= head < cfg_depth)`.

    Declaration format:
        {"rtl_signal": "head_in_range", "defining_expr": "range_eq",
         "field": "_state_head_0",          # flat Z3 name of the scalar
         "min": 0, "max": "cfg_depth"}      # int or config param name

    `min` defaults to 0; `max` may be an int or a config param name.
    """
    from z3 import BitVecVal, And, ULT, UGE

    field_name = spec.get("field", "")
    min_spec = spec.get("min", 0)
    max_spec = spec.get("max", 0)
    var = state_vars.get(field_name)
    if var is None:
        print(f"  WARNING: redundant_state_invariants: field '{field_name}' "
              f"not found in shared state")
        return BoolVal(False)
    min_val = (config.params.get(min_spec, 0)
               if isinstance(min_spec, str) else min_spec)
    max_val = (config.params.get(max_spec, 0)
               if isinstance(max_spec, str) else max_spec)
    return And(
        UGE(var, BitVecVal(min_val, var.size())),
        ULT(var, BitVecVal(max_val, var.size())),
    )


# Dispatch table for redundant-flag defining-function builders.
_REDUNDANT_FLAG_BUILDERS = {
    "any_valid": _build_redundant_any_valid,
    "all_valid": _build_redundant_all_valid,
    "count_eq": _build_redundant_count_eq,
    "range_eq": _build_redundant_range_eq,
}


def _build_redundant_state_goals(
    shared_state: Dict[str, Any],
    rtl_next_state: Dict[str, Any],
    config: FVConfig,
) -> List[Tuple[Dict[str, Any], Any]]:
    """Build redundant-flag proof GOALS (ADR-0008).

    For each entry in ``config.redundant_state_invariants``:
      - Look up the builder by ``defining_expr``.
      - Build the expected value expression from ``shared_state``.
      - Build the goal ``rtl_next_state[rtl_signal] == expected``.

    Returns a list of (spec, goal_expr) pairs so callers can correlate
    diagnostics with the original declaration (entries may be skipped
    if the ``rtl_signal`` is missing from ``rtl_next_state``).

    Raises ValueError if a builder name is unknown.  Emits a warning
    and skips the entry if the ``rtl_signal`` is not found in
    ``rtl_next_state`` (the flag is RTL-only; if the translator did not
    surface it, we cannot verify it).
    """
    pairs: List[Tuple[Dict[str, Any], Any]] = []
    for spec in config.redundant_state_invariants:
        rtl_signal = spec.get("rtl_signal", "")
        defining_expr = spec.get("defining_expr", "")
        builder = _REDUNDANT_FLAG_BUILDERS.get(defining_expr)
        if builder is None:
            raise ValueError(
                f"Unknown redundant_state_invariants defining_expr "
                f"'{defining_expr}' (rtl_signal='{rtl_signal}'). "
                f"Supported: {list(_REDUNDANT_FLAG_BUILDERS.keys())}"
            )
        expected = builder(shared_state, config, spec)
        rtl_actual = rtl_next_state.get(rtl_signal)
        if rtl_actual is None:
            print(f"  WARNING: redundant_state_invariants: rtl_signal "
                  f"'{rtl_signal}' not found in rtl_next_state "
                  f"(available keys: {sorted(rtl_next_state.keys())[:10]}...). "
                  f"Skipping this goal.")
            continue
        # Coerce Bool expected to match a 1-bit BitVec flag if needed.
        # RTL flags are typically Bits1; expected may be a Z3 Bool from Or/And.
        # Z3 sort names: BitVec → "bv", Bool → "Bool" (capitalized).
        if (hasattr(rtl_actual, "sort") and rtl_actual.sort().name() == "bv"
                and not hasattr(expected, "sort")):
            # expected is a Python bool — wrap it.
            expected = BoolVal(expected)
        if (hasattr(rtl_actual, "sort") and hasattr(expected, "sort")
                and rtl_actual.sort().name() == "bv"
                and expected.sort().name() == "Bool"):
            # rtl flag is Bits1, expected is Bool — compare via != 0
            from z3 import BitVecVal
            zero = BitVecVal(0, rtl_actual.sort().size())
            pairs.append((spec, (rtl_actual != zero) == expected))
        elif (hasattr(rtl_actual, "sort") and hasattr(expected, "sort")
                and rtl_actual.sort().name() == "Bool"
                and expected.sort().name() == "bv"):
            from z3 import BitVecVal
            zero = BitVecVal(0, expected.sort().size())
            pairs.append((spec, rtl_actual == (expected != zero)))
        else:
            pairs.append((spec, rtl_actual == expected))
    return pairs


# ============================================================
# Pre-proof gates
# ============================================================

def _check_fv_strict(config: FVConfig) -> Optional[str]:
    """Run cl_checker --fv-strict on the CL model source file.

    Returns None if the CL model passes, or an error message string if it fails.
    """
    import os
    import subprocess

    # Resolve the CL model source file path from the class path
    # cl_class_path is "module.path.ClassName" — drop the class name
    parts = config.cl_class_path.split(".")
    cl_module_path = "/".join(parts[:-1]) + ".py"
    # Try to find the file relative to known search paths
    cl_file = None
    for search_root in ["src/cpu/pyo3/pymtl3", "."]:
        candidate = os.path.join(search_root, cl_module_path)
        if os.path.isfile(candidate):
            cl_file = candidate
            break
    # Fallback: import the module and use its __file__
    if cl_file is None:
        try:
            import importlib
            cl_module = importlib.import_module(".".join(parts[:-1]))
            cl_file = getattr(cl_module, "__file__", None)
        except Exception:
            cl_file = None
    if cl_file is None:
        return f"Cannot find CL source file for {config.cl_class_path}"

    # Run cl_checker --fv-strict
    cmd = [
        sys.executable, "-m", "cl_checker", "--fv-strict", cl_file,
    ]
    env = dict(os.environ)
    env["PYTHONPATH"] = "src/cpu/pyo3/pymtl3:" + env.get("PYTHONPATH", "")
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30, env=env,
        )
    except subprocess.TimeoutExpired:
        return "cl_checker timed out"
    except FileNotFoundError:
        return "cl_checker not found (is cl_checker installed?)"

    if result.returncode != 0:
        return f"cl_checker found violations:\n{result.stdout}\n{result.stderr}"
    return None


def _check_verilog_synthesis(config: FVConfig) -> Optional[str]:
    """Verify the RTL model can be translated to Verilog.

    Returns None if synthesis succeeds, or an error message string if it fails.
    """
    if os.environ.get("FV_CL_RTL_SKIP_VERILOG_GATE"):
        print("  Skipping Verilog synthesis gate (FV_CL_RTL_SKIP_VERILOG_GATE set).")
        return None

    try:
        from pymtl3.passes.backends.verilog import VerilogTranslationPass
    except ImportError:
        # pymtl3 Verilog backend not available — skip with a warning
        print("  WARNING: pymtl3 Verilog backend not available, skipping gate.")
        return None

    try:
        rtl_class = _import_class(config.rtl_class_path)
    except (ImportError, AttributeError) as e:
        return f"Cannot import RTL class: {e}"

    # Instantiate and elaborate the RTL model, then enable Verilog translation.
    # Note: DefaultPassGroup is intentionally NOT applied here because it
    # changes single-element interface arrays into scalar interfaces, which
    # breaks the RTLIR type check during Verilog translation.  Elaboration
    # alone is sufficient for the synthesis gate.
    try:
        params = dict(config.params)
        rtl = rtl_class(**params)
        rtl.elaborate()
    except Exception as e:
        return f"RTL elaboration failed: {e}"

    # Try Verilog translation
    try:
        rtl.set_metadata(VerilogTranslationPass.enable, True)
        rtl.set_metadata(VerilogTranslationPass.no_synthesis, True)
        rtl.apply(VerilogTranslationPass())
    except Exception as e:
        import traceback
        return f"Verilog translation failed: {e}\n{traceback.format_exc()}"

    return None


def _infer_input_width(field_name: str, config: FVConfig) -> int:
    """Infer the bit width of an input field.

    Priority:
    1. Explicit width from config.input_widths (0 = Bool)
    2. Heuristic based on field name substrings

    Returns 0 for Bool, N for BitVec(N).
    """
    # 1. Check explicit config
    if field_name in config.input_widths:
        return config.input_widths[field_name]

    # 2. Heuristic fallback
    if "valid" in field_name or "val" in field_name:
        return 0  # Bool
    elif "pc" in field_name:
        return config.params.get("cfg_addr_bits", 8)
    elif "tag" in field_name:
        return config.params.get("cfg_tag_bits", 4)
    elif "target" in field_name:
        return config.params.get("cfg_addr_bits", 8)
    elif "type" in field_name:
        return 3
    elif "call" in field_name or "return" in field_name or \
         "indirect" in field_name or "uncond" in field_name or "size" in field_name:
        return 0  # Bool
    else:
        return 0  # Bool (safe default)


def prove_with_config(config: FVConfig) -> ProofResult:
    """Prove CL↔RTL equivalence using an FV config file.

    The config file (produced during CL→RTL conversion) defines the exact
    mapping between CL and RTL state variables, array specs, and input mappings.
    This eliminates the schema mismatch problem.

    Args:
        config: FVConfig loaded from a config file

    Returns:
        ProofResult with status and details.
    """
    print("=" * 60)
    print("Config-Based CL ↔ RTL Formal Equivalence Proof")
    print("=" * 60)
    print(f"  CL:  {config.cl_class_path}")
    print(f"  RTL: {config.rtl_class_path}")
    print(f"  Params: {config.params}")
    print(f"  State mappings: {len(config.state_mappings)}")
    print(f"  Array specs: {len(config.array_specs)}")
    print(f"  Timeout: {config.timeout_ms}ms")

    # Build shared Z3 state variables from config
    from z3 import BitVec, Bool, BitVecVal, BoolVal, And, Or, If, Solver, sat, unsat

    # Step 0a: fv-strict compliance gate
    print("\nStep 0a: Checking CL model fv-strict compliance...")
    fv_error = _check_fv_strict(config)
    if fv_error:
        return ProofResult(
            status="error",
            message=f"fv-strict gate failed: {fv_error}",
        )
    print("  CL model passes fv-strict.")

    # Step 0b: Verilog synthesis gate
    print("\nStep 0b: Checking RTL Verilog synthesizability...")
    verilog_error = _check_verilog_synthesis(config)
    if verilog_error:
        return ProofResult(
            status="error",
            message=f"Verilog synthesis gate failed: {verilog_error}",
        )
    print("  RTL model is synthesizable.")

    print("\nStep 1: Building shared Z3 state variables from config...")

    shared_state = {}
    shared_state_names = []

    for sm in config.state_mappings:
        if sm.is_array and sm.array_spec:
            # Find the array spec
            aspec = None
            for a in config.array_specs:
                if a.cl_name == sm.array_spec:
                    aspec = a
                    break
            if aspec is None:
                return ProofResult(
                    status="error",
                    message=f"Array spec '{sm.array_spec}' not found in config",
                )

            # Create flat Z3 variables for each (i, j, field)
            for i in range(aspec.dim1):
                for j in range(aspec.dim2):
                    for field_name in aspec.fields:
                        flat_name = aspec.flat_name(i, j, field_name)
                        width = aspec.field_widths.get(field_name, 8)
                        if width == 0:
                            shared_state[flat_name] = Bool(f"s_{flat_name}")
                        else:
                            shared_state[flat_name] = BitVec(f"s_{flat_name}", width)
                        shared_state_names.append(flat_name)

            # Special handling for LRU arrays (single "way" field)
            if aspec.cl_name in ("lru", "_state_lru"):
                for i in range(aspec.dim1):
                    for j in range(aspec.dim2):
                        # LRU uses "way" as the field name
                        flat_name = aspec.flat_name(i, j, "way")
                        if flat_name not in shared_state:
                            width = aspec.field_widths.get("way", 1)
                            shared_state[flat_name] = BitVec(f"s_{flat_name}", width)
                            shared_state_names.append(flat_name)
        else:
            # Scalar state variable
            if sm.width == 0:
                shared_state[sm.cl_name] = Bool(f"s_{sm.cl_name}")
            else:
                shared_state[sm.cl_name] = BitVec(f"s_{sm.cl_name}", sm.width)
            shared_state_names.append(sm.cl_name)

    print(f"  Created {len(shared_state)} shared Z3 state variables")

    # Build RTL → canonical (CL) state name map so the RTL translator can
    # resolve signals that use RTL naming (e.g. state_head) against the
    # shared-state keys that use CL naming (e.g. _state_head).
    rtl_to_cl_state_name = {}
    for sm in config.state_mappings:
        rtl_to_cl_state_name[sm.rtl_name] = sm.cl_name

    # Build Z3 input variables from config
    print("\nStep 2: Building Z3 input variables from config...")

    shared_inputs = {}
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            if cl_field not in shared_inputs:
                width = _infer_input_width(cl_field, config)
                if width == 0:
                    shared_inputs[cl_field] = Bool(f"inp_{cl_field}")
                else:
                    shared_inputs[cl_field] = BitVec(f"inp_{cl_field}", width)

    # Also add operation-level inputs (flush, update, access)
    for op_name in ["flush_val", "update_val", "access_val"]:
        if op_name not in shared_inputs:
            shared_inputs[op_name] = Bool(f"inp_{op_name}")

    # Add operation data inputs
    for data_name in ["update_pc", "update_target", "update_tag", "update_type",
                      "update_call", "update_ret", "update_ind", "update_unc", "update_isz",
                      "access_pc"]:
        if data_name not in shared_inputs:
            width = _infer_input_width(data_name, config)
            if width == 0:
                shared_inputs[data_name] = Bool(f"inp_{data_name}")
            else:
                shared_inputs[data_name] = BitVec(f"inp_{data_name}", width)

    # Shared reset input so both models see the same reset signal
    if "reset" not in shared_inputs:
        shared_inputs["reset"] = Bool("inp_reset")

    print(f"  Created {len(shared_inputs)} Z3 input variables")

    # Step 3: Import and translate CL model to Z3
    print("\nStep 3: Importing and translating CL model...")

    from z3 import BoolRef

    try:
        cl_class = _import_class(config.cl_class_path)
    except (ImportError, AttributeError) as e:
        return ProofResult(
            status="error",
            message=f"Failed to import CL class '{config.cl_class_path}': {e}",
        )
    print(f"  CL class: {cl_class.__name__}")

    try:
        cl_analysis = analyze_cl_model(cl_class)
        # Override extracted config params with concrete values from FV config
        cl_analysis.config_params.update(config.params)
    except Exception as e:
        return ProofResult(
            status="error",
            message=f"CL analysis failed: {e}",
        )
    # Warn about constraint order issues
    for warning in cl_analysis.constraint_warnings:
        print(f"  WARNING: {warning}")

    # Create independent CL state Z3 variables (cl_ prefix)
    # Inputs are shared between CL and RTL so the same inputs drive both models
    cl_state = {}
    for k, v in shared_state.items():
        if isinstance(v, BoolRef):
            cl_state[k] = Bool(f"cl_{k}")
        else:
            cl_state[k] = BitVec(f"cl_{k}", v.size())
    cl_inputs = shared_inputs

    try:
        cl_next_state, cl_asserts_antecedents, cl_asserts_goals = (
            translate_cl_to_z3(
                cl_analysis, cl_state, cl_inputs,
                array_specs=config.get_array_spec_dict(),
                field_widths=config.get_field_widths(),
                pending_mappings=config.pending_mappings,
                scalar_mappings=config.scalar_mappings,
                lift_cl_asserts=config.lift_cl_asserts,
            )
        )
    except (NotImplementedError, ValueError, TypeError) as e:
        import traceback
        traceback.print_exc()
        return ProofResult(
            status="error",
            message=f"CL→Z3 translation failed: {e}",
        )
    if cl_next_state is None:
        return ProofResult(
            status="error",
            message="CL→Z3 translation produced no result.",
        )
    print(f"  CL next-state: {len(cl_next_state)} fields")
    if cl_asserts_antecedents:
        print(f"  CL assert antecedents (@update_once/callee): "
              f"{len(cl_asserts_antecedents)}")
    if cl_asserts_goals:
        print(f"  CL assert goals (@update_ff): {len(cl_asserts_goals)}")

    # Step 4: Import and translate RTL model to Z3
    print("\nStep 4: Importing and translating RTL model...")

    try:
        rtl_class = _import_class(config.rtl_class_path)
    except (ImportError, AttributeError) as e:
        return ProofResult(
            status="error",
            message=f"Failed to import RTL class '{config.rtl_class_path}': {e}",
        )
    print(f"  RTL class: {rtl_class.__name__}")

    try:
        rtl_analysis = analyze_rtl_model(rtl_class, config.params)
    except Exception as e:
        return ProofResult(
            status="error",
            message=f"RTL analysis failed: {e}",
        )

    # Create independent RTL state Z3 variables (rtl_ prefix)
    rtl_state = {}
    for k, v in shared_state.items():
        if isinstance(v, BoolRef):
            rtl_state[k] = Bool(f"rtl_{k}")
        else:
            rtl_state[k] = BitVec(f"rtl_{k}", v.size())

    # Map shared CL input names to RTL signal names using the FV config.
    # This ensures the same Z3 input variables drive both translations.
    rtl_inputs = {"reset": shared_inputs["reset"]}
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            if cl_field in shared_inputs:
                rtl_inputs[rtl_sig] = shared_inputs[cl_field]

    try:
        rtl_next_state = translate_rtl_to_z3(
            rtl_analysis, rtl_state, rtl_inputs,
            array_specs=config.get_array_spec_dict(),
            field_widths=config.get_field_widths(),
            state_name_map=rtl_to_cl_state_name,
            scalar_mappings=config.scalar_mappings,
        )
    except (NotImplementedError, ValueError) as e:
        return ProofResult(
            status="error",
            message=f"RTL→Z3 translation failed: {e}",
        )
    if rtl_next_state is None:
        return ProofResult(
            status="error",
            message="RTL→Z3 translation produced no result.",
        )
    print(f"  RTL next-state: {len(rtl_next_state)} fields")

    # Step 5: Set up equivalence proof
    print("\nStep 5: Setting up equivalence proof...")

    # Coupling invariant: CL state == RTL state == shared schema state.
    # shared_state variables are also used for auxiliary invariants, so they
    # must be pinned to the actual CL/RTL pre-states.
    state_equiv = And(*[
        And(cl_state[k] == shared_state[k], rtl_state[k] == shared_state[k])
        for k in shared_state
    ])

    # Additional state invariants: exclude unreachable states (e.g. invalid LRU)
    state_invariants = _build_state_invariants(shared_state, config)

    # Negation of next-state equivalence: CL next != RTL next for some field
    common_keys = (set(cl_next_state.keys()) & set(rtl_next_state.keys())
                   & set(shared_state.keys()))
    if not common_keys:
        return ProofResult(
            status="error",
            message=(
                "No common next-state variables between CL and RTL translations. "
                f"CL keys: {sorted(cl_next_state.keys())[:10]}..., "
                f"RTL keys: {sorted(rtl_next_state.keys())[:10]}..."
            ),
        )
    # Diagnose sort mismatches before building the disjunction
    for k in common_keys:
        cl_v = cl_next_state[k]
        rt_v = rtl_next_state[k]
        cl_sort = _sort_str(cl_v)
        rt_sort = _sort_str(rt_v)
        if cl_sort != rt_sort:
            print(f"  SORT MISMATCH on {k}: CL={cl_sort} RTL={rt_sort}")
            print(f"    CL value: {cl_v}")
            print(f"    RTL value: {rt_v}")

    next_diff = Or(*[cl_next_state[k] != rtl_next_state[k] for k in common_keys])

    # Input-range invariants: exclude illegal input values
    input_invariants = _build_input_invariants(shared_inputs, config)
    if input_invariants:
        print(f"  Input invariants: {len(input_invariants)} constraints")

    # Output/rdy equivalence constraints (ADR-0006)
    # Output and rdy equivalence are GOALS (negated and checked), not
    # assumptions.  Only val consistency is an assumption.
    output_goals, output_assumptions = _build_output_constraints(
        cl_analysis, cl_state, cl_inputs, rtl_next_state, shared_inputs, config,
    )
    if output_goals:
        print(f"  Output/rdy equivalence goals: {len(output_goals)} constraints")
    if output_assumptions:
        print(f"  Val-consistency assumptions: {len(output_assumptions)} constraints")

    # Redundant state invariants (ADR-0008): proof GOALS, not antecedents.
    # Each goal is `rtl_next[flag] == defining_expr(shared_state)`.  If the
    # flag drifts, the solver finds a counterexample showing the mismatch.
    redundant_goal_pairs = _build_redundant_state_goals(
        shared_state, rtl_next_state, config,
    )
    redundant_goals = [g for _, g in redundant_goal_pairs]
    if redundant_goals:
        print(f"  Redundant-flag goals: {len(redundant_goals)} constraints")

    print(f"  Coupling invariant: {len(shared_state)} state fields")
    print(f"  Next-state comparison: {len(common_keys)} common fields")

    # Step 6: Run Z3 solver
    print("\nStep 6: Running Z3 solver...")
    print(f"  Timeout: {config.timeout_ms}ms")

    solver = Solver()
    solver.set("timeout", config.timeout_ms)
    # Antecedents (assumptions)
    solver.add(state_equiv)
    solver.add(state_invariants)
    for inv in input_invariants:
        solver.add(inv)
    for asm in output_assumptions:
        solver.add(asm)
    # CL assert antecedents (@update_once/callee asserts — ADR-0007):
    # these are state invariants assumed true of the current state.
    for _, ant in cl_asserts_antecedents:
        solver.add(ant)
    # Goal: next-state AND output AND rdy AND redundant-flag AND
    # CL-assert-post-conditions all hold.
    # Negation: Or(next_diff, ¬output_goal, ¬redundant_goal, ¬cl_assert_goal).
    cl_assert_goal_exprs = [g for _, g in cl_asserts_goals]
    goal_negations = (
        [Not(g) for g in output_goals]
        + [Not(g) for g in redundant_goals]
        + [Not(g) for g in cl_assert_goal_exprs]
    )
    if goal_negations:
        solver.add(Or(next_diff, *goal_negations))
    else:
        solver.add(next_diff)

    result = solver.check()

    if result == unsat:
        print("  PROVEN: Next states, outputs, rdy signals, redundant "
              "flags, and CL post-condition asserts are equivalent for "
              "all states/inputs.")
        return ProofResult(
            status="proven",
            message="CL and RTL models are PROVEN equivalent for all states "
                    "and inputs (including outputs, rdy signals, redundant "
                    "flags, and CL post-condition asserts).",
        )
    elif result == sat:
        print("  COUNTEREXAMPLE FOUND!")
        model = solver.model()
        counterexample = {}
        for k in shared_inputs:
            val = model.eval(shared_inputs[k], model_completion=True)
            counterexample[f"input.{k}"] = str(val)
        for k in shared_state:
            cl_val = model.eval(cl_state[k], model_completion=True)
            rtl_val = model.eval(rtl_state[k], model_completion=True)
            counterexample[f"state.{k}"] = f"CL={cl_val}, RTL={rtl_val}"
        mismatched_keys = []
        for k in common_keys:
            cl_val = model.eval(cl_next_state[k], model_completion=True)
            rtl_val = model.eval(rtl_next_state[k], model_completion=True)
            if str(cl_val) != str(rtl_val):
                counterexample[f"MISMATCH.next_state.{k}"] = f"CL={cl_val}, RTL={rtl_val}"
                mismatched_keys.append(k)
        # Report output/rdy mismatches
        for i, g in enumerate(output_goals):
            g_val = model.eval(g, model_completion=True)
            if str(g_val) != "True":
                counterexample[f"MISMATCH.output_goal_{i}"] = str(g)
        # Report redundant-flag drift (ADR-0008)
        for spec, g in redundant_goal_pairs:
            g_val = model.eval(g, model_completion=True)
            if str(g_val) != "True":
                rtl_sig = spec.get("rtl_signal", "?")
                desc = spec.get("description", "")
                rtl_actual = rtl_next_state.get(rtl_sig)
                rtl_val_str = (
                    str(model.eval(rtl_actual, model_completion=True))
                    if rtl_actual is not None else "?"
                )
                counterexample[f"MISMATCH.redundant_flag.{rtl_sig}"] = (
                    f"rtl_next={rtl_val_str}, expected={desc}"
                )
        # Report violated CL post-condition asserts (ADR-0007)
        import ast as _ast
        for assert_node, g in cl_asserts_goals:
            g_val = model.eval(g, model_completion=True)
            if str(g_val) != "True":
                try:
                    src = _ast.unparse(assert_node.test)
                except Exception:
                    src = "<unparseable>"
                msg = ""
                if assert_node.msg is not None:
                    try:
                        msg = _ast.unparse(assert_node.msg)
                    except Exception:
                        msg = "<unparseable>"
                counterexample["MISMATCH.cl_assert_goal"] = (
                    f"assert {src} violated (msg: {msg})"
                )

        # Generate runnable test case (ADR-0004)
        test_source = _generate_counterexample_test(
            model, config, shared_inputs, shared_state,
            cl_state, rtl_state, cl_next_state, rtl_next_state,
            mismatched_keys,
        )

        return ProofResult(
            status="counterexample",
            message="CL and RTL models differ for some state/input combination "
                    "(next-state, output, or rdy mismatch).",
            counterexample=counterexample,
            counterexample_test=test_source,
        )
    else:
        print(f"  UNKNOWN (timeout or undecidable): {result}")
        return ProofResult(
            status="unknown",
            message=f"Z3 returned {result}. Try increasing timeout or reducing parameters.",
        )


# ============================================================
# Counterexample test generation (ADR-0004)
# ============================================================

def _decode_z3_value(val) -> str:
    """Decode a Z3 model value to a Python literal string."""
    s = str(val)
    # Z3 bool: True / False
    if s == "True":
        return "True"
    if s == "False":
        return "False"
    # Z3 BitVec: stored as decimal or hex
    # Try to parse as int for clean output
    try:
        int_val = int(s)
        return f"0x{int_val:X}"
    except ValueError:
        return s


def _decode_z3_value_as_literal(val) -> str:
    """Decode a Z3 model value to a Python literal expression.

    Like _decode_z3_value but returns a value suitable for embedding in
    generated Python source (e.g., `0xFF` for an 8-bit BitVec, `True`
    for a Bool). Used by _generate_counterexample_test.
    """
    return _decode_z3_value(val)


def _build_flat_name_to_path_maps(
    config: FVConfig,
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Build maps from flat Z3 state names to CL and RTL attribute paths.

    For scalar state (e.g., "head"), the path is just the name.
    For 1D array elements (e.g., "free_head_0_ptr" with dim2=1), the
    path is "free_head[0].ptr".
    For 2D array elements (e.g., "entries_0_0_valid"), the path is
    "entries[0][0].valid".

    Returns:
        (cl_path_map, rtl_path_map) — flat_name → attribute path for
        CL and RTL respectively. CL uses cl_name (e.g., "_state_entries"),
        RTL uses rtl_name (e.g., "entries").
    """
    cl_paths = {}
    rtl_paths = {}
    for sm in config.state_mappings:
        if sm.is_array and sm.array_spec:
            # Find the ArraySpec by name
            aspec = None
            for a in config.array_specs:
                if a.cl_name == sm.array_spec or a.rtl_name == sm.array_spec:
                    aspec = a
                    break
            if aspec is None:
                continue
            for i in range(aspec.dim1):
                for j in range(aspec.dim2):
                    for field_name in aspec.fields:
                        flat = aspec.flat_name(i, j, field_name)
                        if aspec.dim2 == 1:
                            cl_paths[flat] = f"{sm.cl_name}[{i}].{field_name}"
                            rtl_paths[flat] = f"{sm.rtl_name}[{i}].{field_name}"
                        else:
                            cl_paths[flat] = f"{sm.cl_name}[{i}][{j}].{field_name}"
                            rtl_paths[flat] = f"{sm.rtl_name}[{i}][{j}].{field_name}"
        else:
            cl_paths[sm.cl_name] = sm.cl_name
            rtl_paths[sm.cl_name] = sm.rtl_name
    return cl_paths, rtl_paths


def _build_input_cl_to_rtl_signal_map(
    config: FVConfig,
) -> Dict[str, str]:
    """Build a map from CL input field name → RTL signal name.

    Used to emit `rtl.<signal> @= <value>` lines in the generated test.
    """
    cl_to_rtl = {}
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            cl_to_rtl[cl_field] = rtl_sig
    return cl_to_rtl


def _generate_counterexample_test(
    model,
    config: FVConfig,
    shared_inputs: Dict[str, Any],
    shared_state: Dict[str, Any],
    cl_state: Dict[str, Any],
    rtl_state: Dict[str, Any],
    cl_next_state: Dict[str, Any],
    rtl_next_state: Dict[str, Any],
    mismatched_keys: List[str],
) -> str:
    """Generate a runnable Python test case from a Z3 counterexample model.

    The generated test instantiates both CL and RTL models, sets the
    pre-state and inputs from the counterexample, runs one cycle, and
    asserts that the mismatched fields match (the assertions will fail,
    demonstrating the bug).

    Per ADR-0004, the generated test emits ACTIVE state-setting and
    assertion code (not commented-out templates). The raw counterexample
    values are also preserved in comments for fallback debugging when
    the CL model's state is not directly settable.
    """
    cl_class_path = config.cl_class_path
    rtl_class_path = config.rtl_class_path
    params = config.params
    cl_module = cl_class_path.rsplit('.', 1)[0]
    cl_cls = cl_class_path.rsplit('.', 1)[1]
    rtl_module = rtl_class_path.rsplit('.', 1)[0]
    rtl_cls = rtl_class_path.rsplit('.', 1)[1]

    # Build path maps for state and input signals
    cl_state_paths, rtl_state_paths = _build_flat_name_to_path_maps(config)
    cl_input_to_rtl = _build_input_cl_to_rtl_signal_map(config)

    lines = [
        '"""Auto-generated counterexample test — CL↔RTL mismatch.',
        f"Source: {cl_class_path} ↔ {rtl_class_path}",
        f"Mismatched fields: {', '.join(mismatched_keys[:10])}",
        '"""',
        "",
        "from pymtl3 import *",
        f"from {cl_module} import {cl_cls}",
        f"from {rtl_module} import {rtl_cls}",
        "",
        "",
        "def test_counterexample():",
        "    # Model parameters",
        f"    params = {params}",
        "",
        "    # Instantiate models",
        f"    cl = {cl_cls}()",
        "    cl.elaborate()",
        "    cl.apply(DefaultPassGroup())",
        "    cl.sim_reset()",
        "",
        f"    rtl = {rtl_cls}(**params)",
        "    rtl.elaborate()",
        "    rtl.apply(DefaultPassGroup())",
        "    rtl.sim_reset()",
        "",
        "    # --- Pre-state (from counterexample) ---",
        "    # NOTE: If a state attribute is not directly settable (computed",
        "    # property, @cached_property, etc.), the assignment will raise",
        "    # AttributeError. In that case, fall back to the raw values in",
        "    # the comments and manually reconstruct the state-setting logic.",
    ]

    # Emit CL state-setting lines (active assignments)
    lines.append("    # CL pre-state:")
    for k in sorted(shared_state.keys()):
        cl_val = model.eval(cl_state[k], model_completion=True)
        cl_decoded = _decode_z3_value_as_literal(cl_val)
        cl_path = cl_state_paths.get(k, k)
        lines.append(f"    # state.{k}: CL={cl_decoded}")
        lines.append(f"    cl.{cl_path} = {cl_decoded}")

    # Emit RTL state-setting lines (active @= assignments)
    lines.append("")
    lines.append("    # RTL pre-state:")
    for k in sorted(shared_state.keys()):
        rtl_val = model.eval(rtl_state[k], model_completion=True)
        rtl_decoded = _decode_z3_value_as_literal(rtl_val)
        rtl_path = rtl_state_paths.get(k, k)
        lines.append(f"    # state.{k}: RTL={rtl_decoded}")
        lines.append(f"    rtl.{rtl_path} @= {rtl_decoded}")

    # Emit input-setting lines
    lines.append("")
    lines.append("    # --- Apply inputs (from counterexample) ---")
    for k in sorted(shared_inputs.keys()):
        val = model.eval(shared_inputs[k], model_completion=True)
        decoded = _decode_z3_value_as_literal(val)
        rtl_sig = cl_input_to_rtl.get(k)
        lines.append(f"    # input.{k} = {decoded}")
        if rtl_sig:
            lines.append(f"    rtl.{rtl_sig} @= {decoded}")
        else:
            lines.append(f"    # (no RTL signal mapping for CL input '{k}')")

    # Emit sim_tick calls
    lines.append("")
    lines.append("    # --- Advance one cycle ---")
    lines.append("    cl.sim_tick()")
    lines.append("    rtl.sim_tick()")

    # Emit active assertions for mismatched fields
    lines.append("")
    lines.append("    # --- Assert equivalence (these will fail, showing the mismatch) ---")
    for k in mismatched_keys[:20]:  # Limit to 20 assertions
        cl_val = model.eval(cl_next_state[k], model_completion=True)
        rtl_val = model.eval(rtl_next_state[k], model_completion=True)
        cl_decoded = _decode_z3_value_as_literal(cl_val)
        rtl_decoded = _decode_z3_value_as_literal(rtl_val)
        cl_path = cl_state_paths.get(k, k)
        rtl_path = rtl_state_paths.get(k, k)
        lines.append(f"    # MISMATCH {k}: CL={cl_decoded}, RTL={rtl_decoded}")
        lines.append(
            f'    assert cl.{cl_path} == rtl.{rtl_path}, \\'
        )
        lines.append(
            f'        f"MISMATCH {k}: CL={{cl.{cl_path}}}, RTL={{rtl.{rtl_path}}}"'
        )

    lines.append("")
    lines.append("    # NOTE: If state-setting assignments above raised AttributeError,")
    lines.append("    # the CL model's state is not directly settable. Comment out the")
    lines.append("    # `cl.<path> = <value>` lines and use the raw values in comments")
    lines.append("    # to manually reconstruct the pre-state via the model's API.")

    return "\n".join(lines)


# ============================================================
# CLI Entry Point
# ============================================================

def _run_prove_cli(argv):
    """Existing flag-based proof CLI (backward-compatible).

    Two modes:
      1. Config-based:  --config path/to/fv_config.py
      2. Manual/auto:   --cl module.Class --rtl module.Class --params ...

    Usage (config mode):
        python -m fv_cl_rtl.auto.prover --config btb_fv_config.py \
            -I src/cpu/pyo3/pymtl3

    Usage (auto mode):
        python -m fv_cl_rtl.auto.prover --cl o3.btb_cl.BTBCL --rtl o3_rtl.btb_rtl.BTBRTL \
            --params "cfg_num_entries=4,cfg_assoc=2,cfg_tag_bits=4,cfg_inst_shift=2,cfg_num_threads=1,cfg_addr_bits=8" \
            -I src/cpu/pyo3/pymtl3
    """
    import argparse
    import importlib

    parser = argparse.ArgumentParser(
        description="Automated CL↔RTL formal equivalence prover using Z3",
    )
    parser.add_argument("--config", default=None,
                        help="Path to FV config file (config-based proof mode)")
    parser.add_argument("--cl", default=None, help="CL model import path (module.Class)")
    parser.add_argument("--rtl", default=None, help="RTL model import path (module.Class)")
    parser.add_argument("--params", default="", help="RTL constructor params as key=value,...")
    parser.add_argument("-I", "--include-path", action="append", default=[],
                        help="Add to Python path")
    parser.add_argument("--timeout", type=int, default=30000, help="Z3 timeout in ms")
    parser.add_argument("--check-fv-strict", action="store_true",
                        help="Run cl_checker --fv-strict before proving")

    args = parser.parse_args(argv)

    # Add include paths
    for p in args.include_path:
        if p not in sys.path:
            sys.path.insert(0, p)

    # Config-based mode: load FV config and call prove_with_config()
    if args.config:
        config = FVConfig.load(args.config)
        if args.timeout:
            config.timeout_ms = args.timeout
        result = prove_with_config(config)
        print("\n" + "=" * 60)
        print(result)
        print("=" * 60)
        return 0 if result.status == "proven" else 1

    # Auto/manual mode: require --cl and --rtl
    if not args.cl or not args.rtl:
        parser.error("--cl and --rtl are required when --config is not provided")

    # Parse params
    params = {}
    if args.params:
        import ast as ast_mod
        for part in args.params.split(","):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    v = ast_mod.literal_eval(v.strip())
                except (ValueError, SyntaxError):
                    pass
                params[k.strip()] = v

    # Optionally check fv-strict
    if args.check_fv_strict:
        print("Running cl_checker --fv-strict on CL model...")
        try:
            from cl_checker.checker import CLChecker
            cl_module_path = args.cl.rsplit(".", 1)[0]
            # Find the file
            cl_module = importlib.import_module(cl_module_path)
            cl_file = cl_module.__file__
            checker = CLChecker(fv_strict=True)
            violations = checker.check_file(cl_file)
            errors = [v for v in violations if v.severity == "error"]
            if errors:
                print(f"  {len(errors)} fv-strict violations found:")
                for v in errors:
                    print(f"    {v}")
                print("  Fix fv-strict violations before proving.")
                return 1
            else:
                print("  CL model passes fv-strict checks.")
        except Exception as e:
            print(f"  Warning: fv-strict check failed: {e}")

    # Import model classes
    cl_module_path, cl_class_name = args.cl.rsplit(".", 1)
    rtl_module_path, rtl_class_name = args.rtl.rsplit(".", 1)

    cl_module = importlib.import_module(cl_module_path)
    rtl_module = importlib.import_module(rtl_module_path)

    cl_class = getattr(cl_module, cl_class_name)
    rtl_class = getattr(rtl_module, rtl_class_name)

    # Run the proof
    result = prove_equivalence(
        cl_class=cl_class,
        rtl_class=rtl_class,
        rtl_params=params,
        timeout_ms=args.timeout,
    )

    print("\n" + "=" * 60)
    print(result)
    print("=" * 60)

    return 0 if result.status == "proven" else 1


def _run_generate_skeleton_cli(argv):
    """Level 1 skeleton generator CLI (ADR-0009).

    Emits a per-module ``prove_<module>.py`` template with pre-filled
    state/schema boilerplate derived from an FVConfig.

    Usage:
        python -m fv_cl_rtl.auto.prover generate-skeleton \\
            --config btb_fv_config.py -o prove_btb.py
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="fv_cl_rtl generate-skeleton",
        description="Generate a Level 1 proof skeleton (ADR-0009) from an FVConfig",
    )
    parser.add_argument("--config", required=True,
                        help="Path to FV config file")
    parser.add_argument("-o", "--output", default=None,
                        help="Output file path (default: prove_<module>.py)")
    parser.add_argument("-I", "--include-path", action="append", default=[],
                        help="Add to Python path (for FVConfig imports)")

    args = parser.parse_args(argv)

    # Add include paths (needed if the FVConfig imports model modules)
    for p in args.include_path:
        if p not in sys.path:
            sys.path.insert(0, p)

    # Load the FVConfig
    config = FVConfig.load(args.config)

    # Generate the skeleton
    from .skeleton import (
        _collect_state_entries, _collect_input_entries,
        default_output_path, generate_skeleton,
    )
    src = generate_skeleton(config)
    n_state = len(_collect_state_entries(config))
    n_inputs = len(_collect_input_entries(config))

    # Write to the output file (default: prove_<module>.py)
    out_path = args.output or default_output_path(config)
    with open(out_path, "w") as f:
        f.write(src)

    print(f"Generated Level 1 proof skeleton: {out_path}")
    print(f"  CL:  {config.cl_class_path}")
    print(f"  RTL: {config.rtl_class_path}")
    print(f"  State fields: {n_state}")
    print(f"  Input fields: {n_inputs}")
    print(f"  Output: {out_path}")
    print()
    print("Next steps:")
    print(f"  1. Edit {out_path} — fill in cl_next_state() and rtl_next_state()")
    print(f"  2. Run:  python3 {out_path}")
    print(f"  3. unsat = PROVEN, sat = COUNTEREXAMPLE (printed)")
    return 0


def main(argv=None):
    """CLI entry point for the automated prover.

    Subcommands:
      generate-skeleton    Generate a Level 1 proof skeleton (ADR-0009)

    If no subcommand is given, falls back to the legacy flag-based proof CLI
    (``--config`` / ``--cl`` / ``--rtl`` / ``--params`` / ``-I`` / ``--timeout``
    / ``--check-fv-strict``) for backward compatibility.

    Usage (generate-skeleton):
        python -m fv_cl_rtl.auto.prover generate-skeleton \\
            --config btb_fv_config.py -o prove_btb.py

    Usage (config-based proof, legacy):
        python -m fv_cl_rtl.auto.prover --config btb_fv_config.py \\
            -I src/cpu/pyo3/pymtl3

    Usage (auto-mode proof, legacy):
        python -m fv_cl_rtl.auto.prover --cl o3.btb_cl.BTBCL --rtl o3_rtl.btb_rtl.BTBRTL \\
            --params "cfg_num_entries=4,cfg_assoc=2,..." -I src/cpu/pyo3/pymtl3
    """
    if argv is None:
        argv = sys.argv[1:]
    else:
        argv = list(argv)

    # Dispatch to the skeleton subcommand if requested.
    if argv and argv[0] == "generate-skeleton":
        return _run_generate_skeleton_cli(argv[1:])

    # Legacy flag-based proof CLI.
    return _run_prove_cli(argv)


if __name__ == "__main__":
    sys.exit(main())
