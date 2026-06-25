"""CL → Z3 automated translator for fv-strict-compliant CL models.

Extracts the state transition function from a PyMTL3 CL model that passes
the --fv-strict checker and generates Z3 constraints.

The translator works by:
1. Parsing the CL model's Python source code (AST)
2. Extracting variable declarations from construct() — classified by prefix
3. Extracting CalleeIfcCL method bodies → input-to-pending assignments
4. Extracting @update_once bodies → pending-to-next processing
5. Extracting @update_ff body → next-to-state transition
6. Visiting the AST to generate Z3 expressions for the effective transition

Prerequisites: The CL model must pass `cl_checker --fv-strict`.
"""

import ast
import inspect
import math
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from z3 import (
    BitVec, BitVecVal, BitVecSort, Bool, BoolVal, Solver, And, Or, Not, If, Implies,
    sat, unsat, unknown, simplify, LShR, Extract, Concat, ZeroExt, SignExt,
    ULT, UGT, ULE, UGE,
)
import z3

from .schema import FieldSpec, StateSchema
from .rtl_to_z3 import RTLIRToZ3Visitor  # Reuse the same visitor


# ============================================================
# CL Model Analyzer
# ============================================================

@dataclass
class CLAnalysis:
    """Analysis results from a CL model source file."""
    model_name: str
    config_params: Dict[str, Any]          # cfg_* parameters
    state_vars: Dict[str, Tuple[int, bool]]  # name → (width, is_array)
    pending_vars: Dict[str, Tuple[int, bool]]
    next_vars: Dict[str, Tuple[int, bool]]
    input_vars: Dict[str, Tuple[int, bool]]   # from CalleeIfcCL methods
    reset_values: Dict[str, Any]
    update_ff_ast: Optional[ast.FunctionDef]
    update_once_asts: List[ast.FunctionDef]
    callee_method_asts: Dict[str, ast.FunctionDef]  # method_name → AST
    class_method_asts: Dict[str, ast.FunctionDef] = field(
        default_factory=dict)  # class-level helper methods → AST
    helper_asts: Dict[str, ast.FunctionDef] = field(
        default_factory=dict)  # all inlinable helpers (class + construct-internal)
    entry_fields: List[str] = field(default_factory=list)  # dataclass field names for entries
    constraint_warnings: List[str] = field(default_factory=list)  # add_constraints validation issues
    rdy_method_asts: Dict[str, ast.FunctionDef] = field(
        default_factory=dict)  # method_name → rdy function AST


def _extract_constraint_warnings(construct_tree: ast.AST) -> List[str]:
    """Parse add_constraints calls and validate execution order assumptions.

    The translator assumes:
      1. M(callee) < U(update_once) — callee methods run before @update_once
      2. U(update_ff) < U(update_once) — @update_ff commits before @update_once

    Returns a list of warning strings for any constraints that violate
    these assumptions.
    """
    warnings = []

    for node in ast.walk(construct_tree):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if not isinstance(call.func, ast.Attribute):
            continue
        if call.func.attr != "add_constraints":
            continue

        for arg in call.args:
            # Each constraint is a Compare: M(x) < U(y) or U(x) < U(y)
            if not isinstance(arg, ast.Compare):
                continue
            if not isinstance(arg.ops[0], ast.Lt):
                continue

            left = arg.left
            right = arg.comparators[0]

            # Extract M() or U() wrapper
            def _unwrap(n):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                    return n.func.id, n.args[0]
                return None, n

            left_kind, left_inner = _unwrap(left)
            right_kind, right_inner = _unwrap(right)

            # Validate: M(callee) < U(update_once) is expected
            #           U(update_ff) < U(update_once) is expected
            # Flag: U(update_once) < U(update_ff) would be WRONG
            if left_kind == "U" and right_kind == "U":
                # U(x) < U(y) — both are update blocks
                left_name = getattr(left_inner, "id", str(left_inner))
                right_name = getattr(right_inner, "id", str(right_inner))
                # Check if this is update_ff < update_once (expected)
                # vs update_once < update_ff (would break our assumption)
                # We can't know which is which without knowing the function
                # decorators, but we can check names heuristically.
                left_is_ff = "btb" in left_name.lower() or "state" in left_name.lower()
                right_is_once = "process" in right_name.lower()
                if not (left_is_ff and right_is_once):
                    # Unexpected order — warn
                    if "process" in left_name.lower():
                        warnings.append(
                            f"Constraint U({left_name}) < U({right_name}) may "
                            f"violate assumed order (@update_ff before @update_once). "
                            f"Translation may be incorrect."
                        )

    return warnings


def analyze_cl_model(model_class) -> CLAnalysis:
    """Analyze a CL model by parsing its source code.

    Args:
        model_class: The PyMTL3 CL Component class (e.g. BTBCL)

    Returns:
        CLAnalysis with extracted state/input schema and AST.
    """
    model_name = model_class.__name__

    # Get the source code of the construct method
    # inspect.getsource returns indented source (method inside class),
    # so we need to dedent it before parsing
    import textwrap
    construct_src = inspect.getsource(model_class.construct)
    construct_src = textwrap.dedent(construct_src)
    construct_tree = ast.parse(construct_src)

    # Extract config params from construct signature
    # Include ALL params (with or without defaults) — they're all compile-time constants
    config_params = {}
    sig = inspect.signature(model_class.construct)
    for param_name, param in sig.parameters.items():
        if param_name == "s":
            continue
        if param.default != inspect.Parameter.empty:
            config_params[param_name] = param.default
        else:
            # Required parameter — will be set to a concrete value by the caller
            # For now, use a placeholder that can be overridden
            config_params[param_name] = None

    # Extract variable declarations from construct body
    state_vars = {}
    pending_vars = {}
    next_vars = {}
    input_vars = {}
    all_s_vars = {}  # All s.xxx = ... assignments, name → init_node

    for node in ast.walk(construct_tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and \
                   isinstance(target.value, ast.Name) and target.value.id == "s":
                    var_name = target.attr
                    all_s_vars[var_name] = node.value
                    # Classify by prefix
                    base = var_name.lstrip("_")
                    if base.startswith("cfg_"):
                        config_params[var_name] = _eval_init(node.value, config_params)
                    elif base.startswith("state_"):
                        width = _infer_width(node.value, config_params)
                        state_vars[var_name] = (width, _is_array(node.value))
                    elif base.startswith("pending_"):
                        width = _infer_width(node.value, config_params)
                        pending_vars[var_name] = (width, _is_array(node.value))
                    elif base.startswith("next_"):
                        width = _infer_width(node.value, config_params)
                        next_vars[var_name] = (width, _is_array(node.value))
                    # else: unclassified — will be classified by write location below

    # Extract @update_ff, @update_once, and CalleeIfcCL method ASTs
    update_ff_ast = None
    update_once_asts = []
    callee_method_asts = {}

    for node in ast.walk(construct_tree):
        if isinstance(node, ast.FunctionDef):
            for decorator in node.decorator_list:
                dec_name = ""
                if isinstance(decorator, ast.Name):
                    dec_name = decorator.id
                elif isinstance(decorator, ast.Attribute):
                    dec_name = decorator.attr
                if dec_name == "update_ff":
                    update_ff_ast = node
                elif dec_name == "update_once":
                    update_once_asts.append(node)
                elif dec_name == "non_blocking":
                    callee_method_asts[node.name] = node

    # Also look for CalleeIfcCL(method=func_name, ...) to find method functions
    # and extract rdy=rdy_func_name for handshake equivalence
    rdy_method_asts = {}
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and \
                   isinstance(target.value, ast.Name) and target.value.id == "s":
                    if isinstance(node.value, ast.Call) and \
                       isinstance(node.value.func, ast.Name) and \
                       node.value.func.id == "CalleeIfcCL":
                        # Extract the port name (s.PORT = CalleeIfcCL(...))
                        port_name = target.attr
                        for kw in node.value.keywords:
                            if kw.arg == "method" and isinstance(kw.value, ast.Name):
                                method_name = kw.value.id
                                for func_node in ast.walk(construct_tree):
                                    if isinstance(func_node, ast.FunctionDef) and \
                                       func_node.name == method_name:
                                        # Key by both method name and port name
                                        # so the prover can match
                                        # OutputMapping.cl_method (port name) → AST
                                        callee_method_asts[method_name] = func_node
                                        callee_method_asts[port_name] = func_node
                                        break
                            if kw.arg == "rdy":
                                rdy_node = None
                                if isinstance(kw.value, ast.Name):
                                    rdy_name = kw.value.id
                                    for func_node in ast.walk(construct_tree):
                                        if isinstance(func_node, ast.FunctionDef) and \
                                           func_node.name == rdy_name:
                                            rdy_node = func_node
                                            break
                                elif isinstance(kw.value, ast.Lambda):
                                    # Inline lambda — synthesize a FunctionDef
                                    # wrapping the lambda body so the existing
                                    # translate_cl_rdy_to_z3 / visitor can
                                    # process it.  The synthetic function takes
                                    # no args and returns the lambda body.
                                    synth = ast.FunctionDef(
                                        name=f"_rdy_{port_name}",
                                        args=ast.arguments(
                                            posonlyargs=[], args=[], vararg=None,
                                            kwonlyargs=[], kw_defaults=[], kwarg=None,
                                            defaults=[],
                                        ),
                                        body=[ast.Return(value=kw.value.body)],
                                        decorator_list=[],
                                        returns=None,
                                    )
                                    ast.fix_missing_locations(synth)
                                    rdy_node = synth
                                if rdy_node is not None:
                                    # Key by port name so the prover can
                                    # match InputMapping.cl_method → rdy AST
                                    rdy_method_asts[port_name] = rdy_node

    # Also handle @non_blocking decorators which embed rdy as a lambda
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.FunctionDef):
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Call) and \
                   isinstance(decorator.func, ast.Name) and \
                   decorator.func.id == "non_blocking":
                    # @non_blocking(rdy_func) — the method name is the port name
                    # and the first arg is the rdy lambda/function
                    if decorator.args:
                        rdy_arg = decorator.args[0]
                        if isinstance(rdy_arg, ast.Lambda):
                            # Inline lambda — wrap in a FunctionDef-like AST
                            # by creating a synthetic function that returns the lambda body
                            rdy_method_asts[node.name] = node  # use the method itself
                        elif isinstance(rdy_arg, ast.Name):
                            rdy_name = rdy_arg.id
                            for func_node in ast.walk(construct_tree):
                                if isinstance(func_node, ast.FunctionDef) and \
                                   func_node.name == rdy_name:
                                    rdy_method_asts[node.name] = func_node
                                    break

    # Classify unclassified variables by WHERE they're written
    # Variables written in @update_ff (with = or <<=) are state
    # Variables written in @update_once are next
    # Variables written in CalleeIfcCL methods are pending
    if update_ff_ast:
        for node in ast.walk(update_ff_ast):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and \
                       isinstance(target.value, ast.Name) and target.value.id == "s":
                        var_name = target.attr
                        if var_name not in state_vars and var_name not in config_params:
                            init = all_s_vars.get(var_name)
                            width = _infer_width(init, config_params) if init else 0
                            state_vars[var_name] = (width, _is_array(init) if init else False)

    # Input vars = pending vars (they represent the inputs)
    input_vars = dict(pending_vars)

    # Collect construct-internal function definitions (e.g. _make_entry,
    # _make_empty_entry) — these are inlined by the visitor when resolving
    # bare-name calls.
    helper_asts = {}
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.FunctionDef):
            helper_asts[node.name] = node

    # Extract class-level methods (e.g. _index, _tag, _find_way) by parsing
    # the full class source.  These are inlined when resolving s.method() calls.
    import textwrap
    class_src = textwrap.dedent(inspect.getsource(model_class))
    class_tree = ast.parse(class_src)
    for node in ast.walk(class_tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name != "construct":
                    helper_asts[item.name] = item

    # Derive entry field names from the _make_entry construct-internal function
    # parameter list (the canonical field order for the entry dataclass).
    entry_fields = []
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_make_entry":
            entry_fields = [arg.arg for arg in node.args.args]
            break
    if not entry_fields:
        # Fallback: try BTBEntry-like dataclass in the module
        import dataclasses as _dc
        module = inspect.getmodule(model_class)
        if module:
            for _name, _obj in inspect.getmembers(module):
                if _dc.is_dataclass(_obj) and "Entry" in _name:
                    entry_fields = [f.name for f in _dc.fields(_obj)]
                    break

    # Validate add_constraints match assumed execution order
    constraint_warnings = _extract_constraint_warnings(construct_tree)

    return CLAnalysis(
        model_name=model_name,
        config_params=config_params,
        state_vars=state_vars,
        pending_vars=pending_vars,
        next_vars=next_vars,
        input_vars=input_vars,
        reset_values={},  # Extracted from @update_ff reset branch
        update_ff_ast=update_ff_ast,
        update_once_asts=update_once_asts,
        callee_method_asts=callee_method_asts,
        helper_asts=helper_asts,
        entry_fields=entry_fields,
        constraint_warnings=constraint_warnings,
        rdy_method_asts=rdy_method_asts,
    )


def _is_array(init_node: ast.expr) -> bool:
    """Check if the initializer is an array (list)."""
    return isinstance(init_node, ast.List)


def _infer_width(init_node: ast.expr, config: Dict[str, Any]) -> int:
    """Infer the bit width of a variable from its initializer.

    This is a heuristic — for exact widths, the model should use mk_bits(N).
    """
    if isinstance(init_node, ast.Constant):
        if isinstance(init_node.value, int):
            return max(1, init_node.value.bit_length())
        if isinstance(init_node.value, bool):
            return 1  # Bool
    if isinstance(init_node, ast.List):
        return 0  # Array — width depends on element type
    if isinstance(init_node, ast.Constant) and init_node.value is None:
        return 0  # None → valid flag
    return 8  # Default width


def _eval_init(node: ast.expr, config: Dict[str, Any]) -> Any:
    """Safely evaluate a constant or BinOp initializer."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.BinOp):
        left = _eval_init(node.left, config)
        right = _eval_init(node.right, config)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
    if isinstance(node, ast.Name):
        # Reference to a config parameter
        return config.get(node.id)
    return None


# ============================================================
# CL Schema Builder
# ============================================================

def build_cl_schema(analysis: CLAnalysis) -> StateSchema:
    """Build a StateSchema from CL analysis."""
    state_fields = []
    for name, (width, is_array) in sorted(analysis.state_vars.items()):
        state_fields.append(FieldSpec(
            name=name, width=width, role="state", is_array=is_array,
        ))

    input_fields = []
    for name, (width, is_array) in sorted(analysis.input_vars.items()):
        input_fields.append(FieldSpec(
            name=name, width=width, role="input", is_array=is_array,
        ))

    config_fields = []
    for name, val in sorted(analysis.config_params.items()):
        if isinstance(val, int):
            config_fields.append(FieldSpec(
                name=name, width=max(1, val.bit_length()), role="config",
            ))

    return StateSchema(
        name=analysis.model_name,
        state_fields=state_fields,
        input_fields=input_fields,
        config_fields=config_fields,
        reset_values=analysis.reset_values,
    )


# ============================================================
# CL → Z3 Translator
# ============================================================

class ArrayAlias:
    """Tracks a local variable that aliases a slice of a 2D array.

    Pattern: lru = s._next_lru[set_idx]  (set_idx may be symbolic)
    The alias refers to base_name[set_idx][*].  Reads/writes through the
    local variable are translated into muxes or conditional updates over
    the concrete sets of the underlying array.
    """

    def __init__(self, base_name: str, index: Any, dim2: int):
        self.base_name = base_name
        self.index = index
        self.dim2 = dim2
        # Local shadow dict stores the current value for each position.
        # Positions are populated lazily by reads and updated by writes.
        self.local = {}


class CLToZ3Visitor(RTLIRToZ3Visitor):
    """Extended visitor for CL models.

    Handles the CL-specific patterns:
    - Python = assignments (instead of <<=)
    - None checks (is None / is not None)
    - 2D list indexing (s.entries[set_idx][way])
    - Subscript writes (s.entries[i][j] = val → conditional If on flat vars)
    - Dataclass field access (entry.valid, entry.tag → flat Z3 var)
    - Dataclass constructor calls (_make_entry(valid=True, ...) → Z3 tuple)
    - List assignment (s.lru[set_idx] = list(range(N)) → per-element assignment)
    - Early return elimination (if cond: ...; return → if/else)

    Array flattening: s.entries[set_idx][way].field → Z3 var "entries_{set_idx}_{way}_field"
    The _next_entries and _next_lru arrays have their own separate flat Z3 vars
    (_next_entries_*, _next_lru_*) to prevent read-after-write hazards when
    @update_once reads state and writes _next in the same pass.
    """

    def __init__(self, state_vars, input_vars, config_params,
                 helper_asts=None, array_specs=None, field_widths=None,
                 pending_mappings=None, scalar_mappings=None,
                 lift_cl_asserts=True):
        super().__init__(state_vars, input_vars, config_params, helper_asts,
                         array_specs=array_specs, field_widths=field_widths)
        # Return/break tracking for helper inlining
        self._helper_returned = False
        self._helper_return_value = None
        # Config-driven pending→input mappings
        self.pending_mappings = pending_mappings or {}
        # Config-driven CL array→scalar mappings (e.g. _state_head[0] → "head")
        self.scalar_mappings = scalar_mappings or {}
        # When True, visit_Assign skips writes to _pending_* variables
        # (used by translate_cl_method_to_z3 for output equivalence —
        # side effects on pending buffers don't affect the return value).
        self._translating_method = False
        # CL assert lifting (ADR-0007).  Context tracks which function the
        # visitor is currently translating so visit_Assert can classify
        # each assert as an antecedent (@update_once/callee) or a goal
        # (@update_ff).  Collections hold (ast.Assert, z3_expr) pairs.
        self._lift_cl_asserts = lift_cl_asserts
        self._current_context = "update_once"  # default: assume invariant
        self.cl_asserts_antecedents = []  # @update_once/callee asserts
        self.cl_asserts_goals = []        # @update_ff asserts
        self._build_flat_vars()

    # --------------------------------------------------
    # Config and flat variable setup
    # --------------------------------------------------

    def _populate_derived_config(self):
        """Override to handle _cfg_* prefix used by CL models.

        CL models use s._cfg_assoc, s._cfg_num_sets (with underscore prefix)
        for fv-strict range bound recognition. We map these bidirectionally:
        - _cfg_X → cfg_X (so RTL-style config lookups work)
        - cfg_X → _cfg_X (so CL-style config lookups work after prover sets cfg_X)
        """
        cfg = self.config

        # Bidirectional mapping: _cfg_X ↔ cfg_X
        for key in list(cfg.keys()):
            if key.startswith("_cfg_") and cfg[key] is not None:
                base = key[1:]  # Remove leading underscore
                cfg.setdefault(base, cfg[key])
            elif key.startswith("cfg_") and cfg[key] is not None:
                # Also set _cfg_ variant
                cfg.setdefault(f"_{key}", cfg[key])

        # Resolve concrete values, handling None (params may be unset at
        # analysis time and overridden by the prover later)
        cfg_assoc = cfg.get("cfg_assoc") or cfg.get("_cfg_assoc") or 2
        cfg_num_entries = cfg.get("cfg_num_entries") or 4
        cfg_num_sets = (cfg.get("cfg_num_sets") or cfg.get("_cfg_num_sets")
                        or (cfg_num_entries // cfg_assoc))
        cfg_tag_bits = cfg.get("cfg_tag_bits") or 4
        cfg_addr_bits = cfg.get("cfg_addr_bits") or 8
        cfg_inst_shift = cfg.get("cfg_inst_shift") or 2
        cfg_num_threads = cfg.get("cfg_num_threads") or 1
        cfg_depth = cfg.get("cfg_depth") or cfg.get("_cfg_depth") or cfg_num_entries

        # Ensure all naming variants are set to concrete values
        for key, val in [
            ("cfg_assoc", cfg_assoc), ("_cfg_assoc", cfg_assoc),
            ("assoc", cfg_assoc),
            ("cfg_num_entries", cfg_num_entries),
            ("_cfg_num_entries", cfg_num_entries),
            ("num_entries", cfg_num_entries),
            ("cfg_num_sets", cfg_num_sets),
            ("_cfg_num_sets", cfg_num_sets),
            ("num_sets", cfg_num_sets),
            ("cfg_tag_bits", cfg_tag_bits),
            ("tag_bits", cfg_tag_bits),
            ("cfg_addr_bits", cfg_addr_bits),
            ("addr_bits", cfg_addr_bits),
            ("cfg_inst_shift", cfg_inst_shift),
            ("_cfg_inst_shift", cfg_inst_shift),
            ("inst_shift", cfg_inst_shift),
            ("cfg_num_threads", cfg_num_threads),
            ("_cfg_num_threads", cfg_num_threads),
            ("num_threads", cfg_num_threads),
            ("cfg_depth", cfg_depth),
            ("_cfg_depth", cfg_depth),
            ("depth", cfg_depth),
        ]:
            cfg[key] = val

        cfg["set_bits"] = max(1, (cfg_num_sets - 1).bit_length())
        cfg["way_bits"] = max(1, (cfg_assoc - 1).bit_length())
        cfg["lru_bits"] = max(1, (cfg_assoc - 1).bit_length())
        cfg["tid_bits"] = max(1, (cfg_num_threads - 1).bit_length())
        cfg["ptr_bits"] = max(1, (cfg_depth - 1).bit_length())
        cfg["count_bits"] = max(1, cfg_depth.bit_length())

        # CL models often use INVALID = -1 as a sentinel for empty pointers.
        # Store it in config so s.INVALID resolves correctly.
        cfg.setdefault("INVALID", cfg.get("_INVALID", -1))

    def _resolve_scalar_mapping(self, base_name, idx):
        """Check if a CL array subscript maps to a scalar state variable.

        Returns the scalar variable name if mapped, or None.
        e.g., _state_head with idx=0 → "head" (when num_threads=1)
        """
        if base_name not in self.scalar_mappings:
            return None
        mapping = self.scalar_mappings[base_name]
        # mapping is a dict: {0: "head"} or {0: "head", 1: "head_t1", ...}
        if isinstance(idx, int) and idx in mapping:
            return mapping[idx]
        # If idx is symbolic, check all concrete indices
        # (for num_threads=1, only index 0 exists)
        if 0 in mapping:
            return mapping[0]
        return None

    def _infer_field_width(self, field_name: str) -> int:
        """Infer bit width for a field name (0 = Bool)."""
        if field_name == "valid" or field_name.startswith("is_") or \
           field_name == "inst_size":
            return 0  # Bool
        elif field_name == "tag":
            return self.config.get("cfg_tag_bits", 4)
        elif field_name == "target":
            return self.config.get("cfg_addr_bits", 8)
        elif field_name == "branch_type":
            return 3
        elif field_name == "way":
            return max(1, (self.config.get("cfg_assoc", 2) - 1).bit_length())
        else:
            return 8  # Default

    def _build_flat_vars(self):
        """Create flat Z3 variables for all array specs (entries, lru, storage-manager).

        Creates TWO sets of variables:
        - State vars: entries_{set}_{way}_{field}, lru_{set}_{pos}
          (committed state, read by @update_once, written by @update_ff)
        - Next vars: _next_entries_{set}_{way}_{field}, _next_lru_{set}_{pos}
          (intermediate values produced by @update_once, consumed by @update_ff)

        This separation prevents read-after-write hazards when @update_once
        reads state_* and writes _next_* in the same translation pass.

        Additionally, creates flat variables for ALL array_specs registered
        in the FV config (e.g. _state_data, _state_nxt_ptr, _next_nxt_ptr,
        next_data, etc.) so that subscript writes and reads inside
        @update_once / @update_ff have a backing Z3 variable.
        """
        cfg = self.config
        cfg_assoc = cfg.get("cfg_assoc", 2)
        cfg_num_sets = cfg.get("cfg_num_sets", 2)
        cfg_tag_bits = cfg.get("cfg_tag_bits", 4)
        cfg_addr_bits = cfg.get("cfg_addr_bits", 8)
        lru_bits = max(1, (cfg_assoc - 1).bit_length())

        # Derive entry fields from array_specs (set by the prover from FV config)
        entries_spec = self.array_specs.get("entries")
        if entries_spec:
            entry_fields = entries_spec[2]
        else:
            entry_fields = ["valid", "tag", "target", "branch_type",
                            "is_call", "is_return", "is_indirect", "is_uncond",
                            "inst_size"]
            self.array_specs["entries"] = (cfg_num_sets, cfg_assoc,
                                           list(entry_fields))

        # Populate field_widths for parent's subscript read handlers
        for f in entry_fields:
            if f not in self.field_widths:
                self.field_widths[f] = self._infer_field_width(f)
        self.field_widths.setdefault("way", lru_bits)

        def _make_var(name, field_name, prefix):
            """Create a Z3 variable with the right sort for a field."""
            full_name = f"{prefix}_{name}"
            width = self.field_widths.get(field_name, 8)
            if width == 0:
                return Bool(f"cl_{full_name}")
            else:
                return BitVec(f"cl_{full_name}", width)

        # Create entries flat vars (state + next)
        # Reuse state vars already provided by the prover; only create
        # fresh variables for the intermediate _next_* arrays.
        for i in range(cfg_num_sets):
            for j in range(cfg_assoc):
                for field_name in entry_fields:
                    # State variable
                    sname = f"entries_{i}_{j}_{field_name}"
                    if sname not in self.state:
                        self.state[sname] = _make_var(sname, field_name, "state")
                    # Next variable
                    nname = f"_next_entries_{i}_{j}_{field_name}"
                    if nname not in self.state:
                        self.state[nname] = _make_var(nname, field_name, "next")

        # Create lru flat vars (state + next)
        # NOTE: FV config/RTL use the field suffix "_way" for LRU entries
        # (lru_{set}_{pos}_way), so CL must use the same names to stay coupled.
        for i in range(cfg_num_sets):
            for pos in range(cfg_assoc):
                # State LRU
                sname = f"lru_{i}_{pos}_way"
                if sname not in self.state:
                    self.state[sname] = BitVec(f"cl_{sname}", lru_bits)
                # Next LRU
                nname = f"_next_lru_{i}_{pos}_way"
                if nname not in self.state:
                    self.state[nname] = BitVec(f"cl_{nname}", lru_bits)

        # --- Generic flat-variable creation for all array_specs ---
        # Storage-manager and other modules register arrays (e.g. _state_data,
        # _state_nxt_ptr, _next_nxt_ptr, next_data, etc.) in array_specs.
        # These are NOT in the shared state (only _state_* mappings are), so
        # we must create Z3 variables for them here so that subscript writes
        # and reads inside @update_once/@update_ff have a backing variable.
        for spec_name, spec_tuple in self.array_specs.items():
            # Skip entries/lru — already handled above
            if spec_name in ("entries", "_next_entries", "lru", "_next_lru"):
                continue
            dim1, dim2, fields = spec_tuple
            for i in range(dim1):
                for j in range(dim2):
                    for field_name in fields:
                        flat_name = f"{spec_name}_{i}_{j}_{field_name}"
                        if flat_name not in self.state:
                            width = self.field_widths.get(field_name, 8)
                            if width == 0:
                                self.state[flat_name] = Bool(f"cl_{flat_name}")
                            else:
                                self.state[flat_name] = BitVec(f"cl_{flat_name}", width)

        # Initialize next_state from expanded state
        self.next_state = dict(self.state)

    # --------------------------------------------------
    # Storage-manager pending-index precomputation
    # --------------------------------------------------

    def _precompute_storage_manager_indices(self):
        """Compute pending alloc/push_back/insert indices from the free list.

        In the StorageManagerCL model, CalleeIfcCL methods (alloc, push_back,
        insert_after) call _find_free() to reserve an entry and store the
        resulting index in _pending_*_idx buffers.  The formal proof bypasses
        callee methods, so we replicate the free-list walk here and assign
        entries to operation slots in the same order the RTL uses:
        allocs first, then push_backs, then inserts.

        The computed index lists are stored in self.config so that reads of
        s._pending_pa_idx[i], s._pending_pb_idx[i], and s._pending_pi_idx[i]
        inside _compute_next resolve to the correct Z3 expressions.
        """
        # Only run for storage-manager-like models
        if "_pending_pa_count" not in self.pending_mappings:
            return

        ptr_bits = self.config.get("ptr_bits", 3)
        INVALID = BitVecVal((1 << ptr_bits) - 1, ptr_bits)
        depth = self.config.get("cfg_depth") or self.config.get("_cfg_depth", 4)
        max_allocs = (self.config.get("_cfg_max_allocs") or
                      self.config.get("cfg_max_allocs", 1))
        max_inserts = (self.config.get("_cfg_max_inserts") or
                       self.config.get("cfg_max_inserts", 0))
        needed = max_allocs + max_allocs + max_inserts

        # Read committed free-list state
        free_head = self.state.get("_state_free_head", INVALID)
        nxt_ptr = [self.state.get(f"_state_nxt_ptr_{i}_value", INVALID)
                   for i in range(depth)]

        # Walk the free list for `needed` entries.
        # Use Z3 Array for O(1) symbolic reads of nxt_ptr[curr] instead of
        # building O(depth) If-chains per step (which produces O(depth^needed)
        # expressions).  The Array is built once from the flat state variables.
        nxt_ptr_arr = z3.K(z3.BitVecSort(ptr_bits), INVALID)
        for i in range(depth):
            nxt_ptr_arr = z3.Store(nxt_ptr_arr, BitVecVal(i, ptr_bits), nxt_ptr[i])

        free_entries = []
        curr = free_head
        # Coerce free_head to ptr_bits if needed (it may be a wider BitVec
        # from the shared state variable).
        curr = self._coerce_to_bv_width(curr, ptr_bits)
        for _ in range(needed):
            free_entries.append(curr)
            # O(1) symbolic read via Z3 Array Select
            curr = z3.Select(nxt_ptr_arr, curr)

        def select_entry(pos):
            """Return free_entries[pos] with bounds checking."""
            result = INVALID
            for k in range(len(free_entries) - 1, -1, -1):
                result = If(pos == k, free_entries[k], result)
            return result

        def pending_count(name):
            pm = self.pending_mappings.get(name, {})
            valid = pm.get("valid_input")
            if valid and valid in self.inputs:
                return self.inputs[valid]
            return BoolVal(False)

        pa_count = pending_count("_pending_pa_count")
        pb_count = pending_count("_pending_pb_count")
        pi_count = pending_count("_pending_pi_count")

        # Allocs occupy the first max_allocs free entries
        pa_idx = []
        for i in range(max_allocs):
            pa_idx.append(select_entry(i))
        self.config["_pending_pa_idx"] = pa_idx

        # Push_backs occupy the next max_allocs entries, shifted by the
        # number of valid allocs
        pb_idx = []
        pb_base = If(pa_count, BitVecVal(1, ptr_bits), BitVecVal(0, ptr_bits))
        for i in range(max_allocs):
            pos = pb_base + i
            pb_idx.append(select_entry(pos))
        self.config["_pending_pb_idx"] = pb_idx

        # Inserts occupy the next max_inserts entries, shifted by allocs + push_backs
        pi_idx = []
        pb_valid = If(pb_count, BitVecVal(1, ptr_bits), BitVecVal(0, ptr_bits))
        pi_base = pb_base + pb_valid
        for i in range(max_inserts):
            pos = pi_base + i
            pi_idx.append(select_entry(pos))
        self.config["_pending_pi_idx"] = pi_idx

        # Materialize the remaining pending field arrays as concrete lists.
        # CL pending buffers like _pending_pp_tid are scalar arrays indexed by
        # slot.  The FV config maps each slot's payload to a shared input, so
        # we populate a Python list so that s._pending_xx_y[i] resolves to the
        # correct Z3 expression.
        self._materialize_pending_field_arrays()

    def _materialize_pending_field_arrays(self):
        """Populate self.config with concrete lists for scalar pending buffers.

        For every pending_mapping that carries a field (e.g. _pending_pp_tid
        maps to pop_tid), create a list of length max_slots whose elements are
        the shared input variable.  This lets _resolve_subscript_read serve
        s._pending_xx_y[i] reads inside _compute_next.

        Buffers that always carry None (e.g. _pending_pb_data) are filled with
        None so that `if data is not None` checks in _compute_next work.
        """
        if not self.pending_mappings:
            return

        # Map pending-buffer prefixes to their max-slot config key.
        prefix_to_max = {
            "_pending_pa_": "_cfg_max_allocs",
            "_pending_pb_": "_cfg_max_allocs",
            "_pending_pi_": "_cfg_max_inserts",
            "_pending_ps_": "_cfg_max_squashes",
            "_pending_pr_": "_cfg_max_releases",
            "_pending_pp_": "_cfg_max_pops",
            "_pending_pc_": "_cfg_max_clears",
            "_pending_prst_": "_cfg_max_resets",
            "_pending_we_": "_cfg_max_write_entries",
        }

        for var_name, pm in self.pending_mappings.items():
            fields = pm.get("fields", {})
            if not fields:
                continue
            parts = var_name.split("_")
            if len(parts) < 3:
                continue
            prefix = "_".join(parts[:3]) + "_"
            max_key = prefix_to_max.get(prefix)
            if max_key is None:
                continue
            max_slots = self.config.get(max_key, 1)
            if max_slots <= 0:
                continue

            # Each storage-manager pending array carries exactly one scalar field.
            field_name, input_name = next(iter(fields.items()))
            inp = self.inputs.get(input_name)
            if inp is None:
                width = self._infer_field_width(field_name)
                if width == 0:
                    inp = Bool(f"cl_{var_name}")
                else:
                    inp = BitVec(f"cl_{var_name}", width)

            self.config[var_name] = [inp] * max_slots

        # Push_back never carries data in the FTQ interface; fill its data
        # buffer with None so `_compute_next` skips the data write.
        max_pb = self.config.get("_cfg_max_allocs", 1)
        if max_pb > 0 and "_pending_pb_data" not in self.config:
            self.config["_pending_pb_data"] = [None] * max_pb

    # --------------------------------------------------
    # Array read/write helpers (symbolic index support)
    # --------------------------------------------------

    def _is_next_array(self, base_name: str) -> bool:
        """Return True if base_name is a _next_* intermediate array."""
        return base_name.startswith("_next_")

    def _z3_arrays_storage_is_next(self, lookup_base: str) -> bool:
        """CL override: _next_* arrays live in next_state, _state_* in state.

        The CL translator reads _next_* from next_state (updated by
        @update_once) and _state_* from state (committed values).
        Both are also mirrored in next_state by _build_flat_vars, so
        defaulting to next_state is safe.
        """
        if lookup_base.startswith("_next_"):
            return True
        # _state_* arrays are in both state and next_state; next_state is
        # a superset (initialized from state), so use next_state.
        return True

    def _z3_array_flat_name(self, lookup_base: str, i: int,
                            field_name: str, dim2: int) -> str:
        """CL override: always include the way index (j) in flat names.

        The CL translator creates flat variables as ``base_{i}_{j}_{field}``
        (see _build_flat_vars), even for 1D arrays where j=0.  This differs
        from the RTL convention which omits j for 1D arrays.
        """
        if dim2 == 1:
            return f"{lookup_base}_{i}_0_{field_name}"
        return f"{lookup_base}_{i}_0_{field_name}"

    def _array_storage(self, base_name: str) -> Dict[str, Any]:
        """Return the storage dict (state or next_state) for the array.

        _next_* arrays are intermediates produced/consumed within @update_once,
        so reads must see the latest next_state value.  Committed arrays are
        read from state.
        """
        return self.next_state if self._is_next_array(base_name) else self.state

    def _build_set_mux(self, base_name: str, set_idx: Any, way: int,
                       field_name: str):
        """Build If-mux for base_name[set_idx][way].field with symbolic set_idx."""
        cfg_num_sets = self.config.get("cfg_num_sets", 2)
        storage = self._array_storage(base_name)
        result = None
        for s in range(cfg_num_sets - 1, -1, -1):
            flat_name = f"{base_name}_{s}_{way}_{field_name}"
            val = storage.get(flat_name)
            if val is None:
                val = self._default_field_value(field_name)
            if result is None:
                result = val
            else:
                result = If(set_idx == s, val, result)
        return result

    def _build_lru_set_mux(self, base_name: str, set_idx: Any, pos: int):
        """Build If-mux for base_name[set_idx][pos] with symbolic set_idx."""
        cfg_num_sets = self.config.get("cfg_num_sets", 2)
        lru_bits = self.config.get("lru_bits", 1)
        storage = self._array_storage(base_name)
        result = None
        for s in range(cfg_num_sets - 1, -1, -1):
            flat_name = f"{base_name}_{s}_{pos}_way"
            val = storage.get(flat_name)
            if val is None:
                val = BitVecVal(pos, lru_bits)
            if result is None:
                result = val
            else:
                result = If(set_idx == s, val, result)
        return result

    def _read_entry_field(self, base_name: str, set_idx: Any, way: Any,
                          field_name: str):
        """Read a single entry field, handling symbolic set/way indices.

        For 1D arrays (dim2==1) with a symbolic index, use Z3 Array Select
        for O(1) read instead of building an O(dim1) If-chain.  This is
        critical for free-list traversals that would otherwise produce
        O(depth^depth) expressions.

        For 1D arrays that have been promoted to authoritative mode (via
        a symbolic-index Store), concrete-index reads also use Select
        because flat variables are stale.
        """
        # If the array is authoritative (has been Store'd), read from the
        # Z3 Array — flat variables are stale.
        if self._z3_array_is_authoritative(base_name):
            spec = self.array_specs.get(base_name)
            if spec is not None:
                dim1, dim2, fields = spec
                if dim2 == 1 and len(fields) == 1 and fields[0] == field_name:
                    arr = self._get_or_build_z3_array(base_name)
                    if arr is not None:
                        # For 1D arrays, set_idx is the index; way must be 0.
                        idx = set_idx if not isinstance(set_idx, int) else set_idx
                        idx_sort = arr.sort().domain()
                        idx_bv = self._coerce_to_bv_width(idx, idx_sort.size())
                        return z3.Select(arr, idx_bv)

        if isinstance(set_idx, int) and isinstance(way, int):
            flat_name = f"{base_name}_{set_idx}_{way}_{field_name}"
            storage = self._array_storage(base_name)
            val = storage.get(flat_name)
            if val is not None:
                return val
            return self._default_field_value(field_name)

        # 1D array (way is concrete, set_idx is symbolic) — try Z3 Array.
        if isinstance(way, int) and not isinstance(set_idx, int):
            spec = self.array_specs.get(base_name)
            if spec is not None:
                dim1, dim2, fields = spec
                if dim2 == 1 and len(fields) == 1 and fields[0] == field_name:
                    arr = self._get_or_build_z3_array(base_name)
                    if arr is not None:
                        idx_sort = arr.sort().domain()
                        idx_bv = self._coerce_to_bv_width(set_idx, idx_sort.size())
                        return z3.Select(arr, idx_bv)

        # Symbolic set index: build a mux over concrete sets.
        cfg_num_sets = self.config.get("cfg_num_sets", 2)
        cfg_assoc = self.config.get("cfg_assoc", 2)
        storage = self._array_storage(base_name)
        result = None
        for s in range(cfg_num_sets - 1, -1, -1):
            for w in range(cfg_assoc - 1, -1, -1):
                if isinstance(way, int) and w != way:
                    continue
                flat_name = f"{base_name}_{s}_{w}_{field_name}"
                val = storage.get(flat_name)
                if val is None:
                    val = self._default_field_value(field_name)
                cond = (set_idx == s)
                if not isinstance(way, int):
                    cond = And(cond, way == w)
                if result is None:
                    result = val
                else:
                    result = If(cond, val, result)
        return result if result is not None else self._default_field_value(field_name)

    def _read_lru_pos(self, base_name: str, set_idx: Any, pos: Any):
        """Read an LRU position, handling symbolic set index."""
        if isinstance(pos, int) and pos < 0:
            cfg_assoc = self.config.get("cfg_assoc", 2)
            pos = cfg_assoc + pos  # -1 -> assoc-1
        if isinstance(set_idx, int) and isinstance(pos, int):
            flat_name = f"{base_name}_{set_idx}_{pos}_way"
            storage = self._array_storage(base_name)
            val = storage.get(flat_name)
            if val is not None:
                return val
            lru_bits = self.config.get("lru_bits", 1)
            return BitVecVal(pos, lru_bits)
        return self._build_lru_set_mux(base_name, set_idx, pos)

    def _write_lru_alias_pos(self, alias: ArrayAlias, pos: Any, value: Any):
        """Write through a local LRU alias to the underlying _next_lru array.

        Updates next_state for every concrete set, guarded by the (possibly
        symbolic) set index.  Does NOT cache in alias.local — this ensures
        visit_If's save/restore of next_state correctly isolates writes
        between if-body and else-body during helper inlining.
        """
        base_name = alias.base_name
        set_idx = alias.index
        cfg_num_sets = self.config.get("cfg_num_sets", 2)
        lru_bits = self.config.get("lru_bits", 1)

        if isinstance(pos, int) and pos < 0:
            cfg_assoc = self.config.get("cfg_assoc", 2)
            pos = cfg_assoc + pos

        # Update next_state for each concrete set conditionally
        for s in range(cfg_num_sets):
            cond = (set_idx == s)
            flat_name = f"{base_name}_{s}_{pos}_way"
            if flat_name in self.next_state:
                old_val = self.next_state[flat_name]
                if not hasattr(value, 'sort'):
                    new_val = BitVecVal(value, lru_bits)
                else:
                    new_val = value
                    # Coerce to lru_bits if BitVec width differs
                    if hasattr(new_val, 'sort') and \
                       new_val.sort().name() == 'bv' and \
                       new_val.sort().size() != lru_bits:
                        if new_val.sort().size() > lru_bits:
                            new_val = Extract(lru_bits - 1, 0, new_val)
                        else:
                            new_val = ZeroExt(lru_bits - new_val.sort().size(),
                                            new_val)
                self.next_state[flat_name] = If(cond, new_val, old_val)

    # --------------------------------------------------
    # Translation entry point
    # --------------------------------------------------

    def translate(self, func_ast: ast.FunctionDef) -> Dict[str, Any]:
        """Translate the function body and return next_state dict.

        Pre-processes the AST to eliminate early returns (common in CL
        @update_ff reset-then-commit patterns) before visiting.
        """
        body = self._eliminate_returns(func_ast.body)
        for stmt in body:
            self.visit(stmt)
        # Flush authoritative Z3 Arrays back to flat variables so the
        # returned next_state dict reflects all symbolic-index Stores.
        self._flush_z3_arrays_to_flats()
        return self.next_state

    def _eliminate_returns(self, stmts: List[ast.stmt]) -> List[ast.stmt]:
        """Transform early returns in if-bodies into if/else.

        Pattern:
            if cond:
                ...
                return
            subsequent_code

        Transforms to:
            if cond:
                ...
            else:
                subsequent_code

        This allows the parent's visit_If to correctly merge the two
        branches with Z3 If() expressions.
        """
        result = []
        i = 0
        while i < len(stmts):
            stmt = stmts[i]
            if isinstance(stmt, ast.If):
                # Recursively process nested if-bodies
                stmt.body = self._eliminate_returns(stmt.body)
                stmt.orelse = self._eliminate_returns(stmt.orelse)

                if self._has_return(stmt.body):
                    # Move subsequent statements into the else branch
                    subsequent = self._eliminate_returns(stmts[i + 1:])
                    # Remove return statements from the if-body
                    stmt.body = [s for s in stmt.body
                                 if not isinstance(s, ast.Return)]
                    if stmt.orelse:
                        stmt.orelse = subsequent + stmt.orelse
                    else:
                        stmt.orelse = subsequent
                    result.append(stmt)
                    return result
                else:
                    result.append(stmt)
            else:
                result.append(stmt)
            i += 1
        return result

    @staticmethod
    def _has_return(stmts: List[ast.stmt]) -> bool:
        """Check if a statement list contains a top-level return."""
        for stmt in stmts:
            if isinstance(stmt, ast.Return):
                return True
        return False

    def visit_Return(self, node: ast.Return):
        """Handle return statements during helper inlining.

        When inlining a helper, return sets the return value and marks
        that the helper has returned.  Outside of inlining, returns are
        eliminated by _eliminate_returns preprocessing and are no-ops.
        """
        if self._inlining_stack:
            if node.value is not None:
                val = self._resolve_expr(node.value)
                # Coerce Python ints to Z3 BitVec for proper If() merging
                if isinstance(val, int) and not isinstance(val, bool):
                    width = max(8, val.bit_length() + 1)
                    val = BitVecVal(val, width)
                self._helper_return_value = val
            self._helper_returned = True

    def visit_Break(self, node: ast.Break):
        """Handle break inside inlined helper loops.

        Sets the _loop_broken flag so visit_For's post-iteration merge
        can guard subsequent iterations.
        """
        self.config['_loop_broken'] = BoolVal(True)

    def visit_For(self, node: ast.For):
        """Override to support break/return inside loops during helper inlining.

        When not inlining a helper, defers to the parent's unrolling.
        When inlining, unrolls with post-iteration state merging to handle
        conditional returns (first-match) and breaks.
        """
        if not self._inlining_stack:
            return super().visit_For(node)

        # Parse range() arguments
        if not isinstance(node.iter, ast.Call) or \
           not isinstance(node.iter.func, ast.Name) or \
           node.iter.func.id != "range":
            raise NotImplementedError("Only range() loops supported")

        args = [self._resolve_expr(a) for a in node.iter.args]
        if len(args) == 1:
            start, stop, step = 0, args[0], 1
        elif len(args) == 2:
            start, stop, step = args[0], args[1], 1
        elif len(args) == 3:
            start, stop, step = args[0], args[1], args[2]
        else:
            raise NotImplementedError("range() with >3 args")

        loop_var = node.target.id
        saved_loop_var = self.config.get(loop_var)

        # Check if loop body contains break or return
        has_break = any(isinstance(n, ast.Break) for n in ast.walk(node))
        has_return = any(isinstance(n, ast.Return) for n in ast.walk(node))
        needs_merge = has_break or has_return

        if needs_merge:
            # Use post-iteration merging to handle break/return
            saved_broken = self.config.get('_loop_broken')
            if has_break:
                self.config['_loop_broken'] = BoolVal(False)

            for i in range(start, stop, step):
                # Save pre-iteration state
                pre_state = dict(self.next_state)
                pre_config = dict(self.config)
                pre_returned = self._helper_returned
                pre_return_value = self._helper_return_value

                self.config[loop_var] = i
                for stmt in node.body:
                    self.visit(stmt)

                # Build guard: if returned or broken before this iteration,
                # undo this iteration's changes
                from z3 import BoolVal as _BV
                guard_parts = []
                if pre_returned:
                    guard_parts.append(BoolVal(True))
                elif has_return:
                    guard_parts.append(pre_config.get('_helper_returned', _BV(False)))
                if has_break:
                    guard_parts.append(pre_config.get('_loop_broken', _BV(False)))

                if len(guard_parts) == 1:
                    pre_guard = guard_parts[0]
                elif len(guard_parts) == 2:
                    pre_guard = Or(*guard_parts)
                else:
                    pre_guard = BoolVal(False)

                # Merge next_state: if guarded, keep pre-iteration values
                for k in list(self.next_state.keys()):
                    if k in pre_state:
                        old = pre_state[k]
                        new = self.next_state[k]
                        if id(old) != id(new):
                            try:
                                if hasattr(old, 'sort') or hasattr(new, 'sort'):
                                    cv, ov = self._coerce_pair(new, old)
                                    self.next_state[k] = If(pre_guard, ov, cv)
                            except Exception:
                                pass

                # Merge config keys that are Z3 expressions and changed
                for k in list(self.config.keys()):
                    if k == loop_var:
                        continue
                    pre_val = pre_config.get(k)
                    post_val = self.config.get(k)
                    if pre_val is None or post_val is None:
                        continue
                    if id(pre_val) == id(post_val):
                        continue
                    if not (hasattr(pre_val, 'sort') or hasattr(post_val, 'sort')):
                        continue
                    try:
                        cv, ov = self._coerce_pair(post_val, pre_val)
                        self.config[k] = If(pre_guard, ov, cv)
                    except Exception:
                        pass

            # Restore _loop_broken
            if has_break:
                if saved_broken is not None:
                    self.config['_loop_broken'] = saved_broken
                elif '_loop_broken' in self.config:
                    del self.config['_loop_broken']
        else:
            # Simple unrolling (no break/return in loop body)
            for i in range(start, stop, step):
                self.config[loop_var] = i
                for stmt in node.body:
                    self.visit(stmt)

        # Restore loop var
        if saved_loop_var is not None:
            self.config[loop_var] = saved_loop_var
        elif loop_var in self.config:
            del self.config[loop_var]

    # --------------------------------------------------
    # Helper inlining (extends parent's _inline_helper)
    # --------------------------------------------------

    def _inline_helper(self, func_name: str, call_node: ast.Call) -> Any:
        """Inline a helper by visiting its body statements.

        Handles:
        - Simple return: return expr
        - If/else with returns (via visit_If + config merge)
        - Loops with conditional returns (first-match, via visit_For
          post-iteration merge)
        - Void methods with side effects on s.* (e.g. _mru_update_next)
        - Break inside loops (via _loop_broken flag + post-iteration merge)
        """
        if func_name in self._inlining_stack:
            raise NotImplementedError(f"Recursive helper: {func_name}")

        helper_ast = self.helper_asts[func_name]
        params = [arg.arg for arg in helper_ast.args.args if arg.arg != "s"]

        # Bind arguments to parameters (positional and keyword)
        saved_config = {}
        # Positional arguments
        for param_name, arg_node in zip(params, call_node.args):
            arg_value = self._resolve_expr(arg_node)
            saved_config[param_name] = self.config.get(param_name)
            self.config[param_name] = arg_value
        # Keyword arguments
        for kw in call_node.keywords:
            param_name = kw.arg
            if param_name is None:
                continue  # **kwargs — not supported
            arg_value = self._resolve_expr(kw.value)
            if param_name not in saved_config:
                saved_config[param_name] = self.config.get(param_name)
            self.config[param_name] = arg_value

        # Find default return value (last return in body, for initialization)
        default_return_value = None
        for stmt in reversed(helper_ast.body):
            if isinstance(stmt, ast.Return):
                if stmt.value is not None:
                    try:
                        default_return_value = self._resolve_expr(stmt.value)
                        if isinstance(default_return_value, int) and \
                           not isinstance(default_return_value, bool):
                            width = max(8, default_return_value.bit_length() + 1)
                            default_return_value = BitVecVal(
                                default_return_value, width)
                    except Exception:
                        pass
                break

        # Set up return tracking
        saved_returned = self._helper_returned
        saved_return_value = self._helper_return_value
        self._helper_returned = False
        self._helper_return_value = default_return_value

        self._inlining_stack.append(func_name)
        try:
            # Eliminate top-level early returns (convert to if/else)
            body = self._eliminate_returns(helper_ast.body)
            for stmt in body:
                if self._helper_returned:
                    break
                if isinstance(stmt, ast.Return):
                    if stmt.value is not None:
                        val = self._resolve_expr(stmt.value)
                        if isinstance(val, int) and not isinstance(val, bool):
                            width = max(8, val.bit_length() + 1)
                            val = BitVecVal(val, width)
                        self._helper_return_value = val
                    self._helper_returned = True
                    break
                # Skip docstrings
                if isinstance(stmt, ast.Expr) and \
                   isinstance(stmt.value, ast.Constant) and \
                   isinstance(stmt.value.value, str):
                    continue
                self.visit(stmt)

            result = self._helper_return_value
        finally:
            self._inlining_stack.pop()
            self._helper_returned = saved_returned
            self._helper_return_value = saved_return_value
            # Restore config (iterate over all bound params, not just positional ones)
            for param_name, saved_val in saved_config.items():
                if saved_val is not None:
                    self.config[param_name] = saved_val
                elif param_name in self.config:
                    del self.config[param_name]

        if result is None and not any(
                isinstance(n, ast.Return) for n in ast.walk(helper_ast)):
            # Void method — no return value expected
            return None
        return result

    # --------------------------------------------------
    # Assignment handling (Python = instead of <<=)
    # --------------------------------------------------

    def visit_Assign(self, node: ast.Assign):
        """Handle all assignment patterns in CL @update_ff.

        CL models use Python = (not <<=) in @update_ff blocks.
        Patterns:
        1. s.xxx = value          — simple attribute write
        2. local = value          — local variable (stored in config)
        3. s.xxx[idx] = value     — 1D subscript write (LRU list)
        4. s.xxx[i][j] = value    — 2D subscript write (entries)
        """
        for target in node.targets:
            # Pattern 1: s.xxx = value (simple attribute assignment)
            if isinstance(target, ast.Attribute) and \
               isinstance(target.value, ast.Name) and \
               target.value.id == "s":
                attr_name = target.attr
                # When translating a CL method body for output equivalence,
                # skip writes to _pending_* variables — they are side effects
                # that affect next-state, not the return value.
                if self._translating_method and attr_name.startswith("_pending_"):
                    return
                value = self._resolve_expr(node.value)
                value = self._coerce_value(value)
                # Coerce to match existing state variable's sort
                if attr_name in self.next_state:
                    value = self._coerce_to_state_var(value, self.next_state[attr_name])
                self.next_state[attr_name] = value
                return

            # Pattern 2: local variable = value
            if isinstance(target, ast.Name):
                val = self._resolve_expr(node.value)
                self.config[target.id] = val
                # DEBUG
                import os
                if os.environ.get("DEBUG_CL_FEC"):
                    print(f"[CL assign {target.id}] {val}")
                    if target.id == "way":
                        print(f"[CL assign way] stored config[way]={self.config.get('way')} id={id(self.config)}")
                return

            # Pattern 2b: tuple unpacking: a, b = s.xxx
            if isinstance(target, ast.Tuple):
                value = self._resolve_expr(node.value)
                for i, elt in enumerate(target.elts):
                    if isinstance(elt, ast.Name):
                        if isinstance(value, tuple) and i < len(value):
                            self.config[elt.id] = value[i]
                        elif isinstance(value, dict):
                            # Dict with integer keys (from LRU read)
                            self.config[elt.id] = value.get(i)
                        elif hasattr(value, '__getitem__'):
                            try:
                                self.config[elt.id] = value[i]
                            except (TypeError, KeyError):
                                pass
                return

            # Pattern 2c: local_array[pos] = value (ArrayAlias write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Name):
                alias = self.config.get(target.value.id)
                if isinstance(alias, ArrayAlias):
                    pos = self._resolve_subscript_index(target.slice)
                    value = self._resolve_expr(node.value)
                    self._write_lru_alias_pos(alias, pos, value)
                    return

            # Pattern 3: s.xxx[idx] = value (1D subscript write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Attribute) and \
               isinstance(target.value.value, ast.Name) and \
               target.value.value.id == "s":
                base_name = target.value.attr
                # When translating a CL method body for output equivalence,
                # skip writes to _pending_* arrays — they are side effects.
                if self._translating_method and base_name.startswith("_pending_"):
                    return
                self._handle_subscript_assign(base_name, target, node.value)
                return

            # Pattern 4: s.xxx[idx][idx2] = value (2D subscript write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Subscript) and \
               isinstance(target.value.value, ast.Attribute) and \
               isinstance(target.value.value.value, ast.Name) and \
               target.value.value.value.id == "s":
                base_name = target.value.value.attr
                # When translating a CL method body for output equivalence,
                # skip writes to _pending_* arrays — they are side effects.
                if self._translating_method and base_name.startswith("_pending_"):
                    return
                self._handle_2d_subscript_assign(base_name, target, node.value)
                return

        raise NotImplementedError(f"Assign not supported: {ast.dump(node)}")

    def visit_AugAssign(self, node: ast.AugAssign):
        """Handle augmented assignments: s.xxx[idx] += 1, s.xxx += 1.

        Transforms into a regular assign:
          s.xxx[idx] += 1  →  s.xxx[idx] = s.xxx[idx] + 1
          s.xxx += 1       →  s.xxx = s.xxx + 1
        """
        target = node.target

        # When translating a CL method body for output equivalence,
        # skip writes to _pending_* variables — they are side effects
        # that affect next-state, not the return value.
        if self._translating_method:
            if isinstance(target, ast.Attribute) and \
               isinstance(target.value, ast.Name) and \
               target.value.id == "s" and \
               target.attr.startswith("_pending_"):
                return
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Attribute) and \
               isinstance(target.value.value, ast.Name) and \
               target.value.value.id == "s" and \
               target.value.attr.startswith("_pending_"):
                return

        # Subscript target: s.xxx[idx] += value
        if isinstance(target, ast.Subscript):
            # Read current value: s.xxx[idx]
            current = self._resolve_expr(target)
            # Compute new value
            rhs = self._resolve_expr(node.value)
            if isinstance(node.op, ast.Add):
                new_val = current + rhs if not isinstance(current, dict) else current
            elif isinstance(node.op, ast.Sub):
                new_val = current - rhs if not isinstance(current, dict) else current
            else:
                # For unsupported ops on dicts, just skip
                if isinstance(current, dict):
                    return
                raise NotImplementedError(
                    f"AugAssign op not supported: {type(node.op).__name__}")

            # If current is a dict (BitStruct), we can't do arithmetic on it
            if isinstance(current, dict):
                return

            # Write back: s.xxx[idx] = new_val
            # Build a fake Assign node and delegate to visit_Assign
            if isinstance(target.value, ast.Attribute) and \
               isinstance(target.value.value, ast.Name) and \
               target.value.value.id == "s":
                base_name = target.value.attr
                # Create a Constant node for the value
                # We can't easily create an AST node for a Z3 expression,
                # so directly call _handle_subscript_assign with a wrapper
                self._handle_subscript_assign_value(base_name, target, new_val)
                return

            # ArrayAlias subscript (local variable)
            if isinstance(target.value, ast.Name):
                alias = self.config.get(target.value.id)
                if isinstance(alias, ArrayAlias):
                    pos = self._resolve_subscript_index(target.slice)
                    self._write_lru_alias_pos(alias, pos, new_val)
                    return

        # Simple attribute target: s.xxx += value
        if isinstance(target, ast.Attribute) and \
           isinstance(target.value, ast.Name) and target.value.id == "s":
            attr = target.attr
            current = self._resolve_s_attr(target)
            rhs = self._resolve_expr(node.value)
            if isinstance(node.op, ast.Add):
                new_val = current + rhs
            elif isinstance(node.op, ast.Sub):
                new_val = current - rhs
            else:
                raise NotImplementedError(
                    f"AugAssign op not supported: {type(node.op).__name__}")
            if attr in self.next_state:
                self.next_state[attr] = new_val
            return

        # Local variable target: new_count += value
        if isinstance(target, ast.Name):
            current = self.config.get(target.id, 0)
            rhs = self._resolve_expr(node.value)
            if isinstance(node.op, ast.Add):
                new_val = current + rhs
            elif isinstance(node.op, ast.Sub):
                new_val = current - rhs
            else:
                raise NotImplementedError(
                    f"AugAssign op not supported: {type(node.op).__name__}")
            self.config[target.id] = new_val
            return

        # Fall back to parent for other patterns
        return super().visit_AugAssign(node)

    def _handle_subscript_assign_value(self, base_name, target, value):
        """Handle s.xxx[idx] = z3_value (value is already a Z3 expression)."""
        idx = self._resolve_subscript_index(target.slice)

        # Check scalar_mappings
        scalar_name = self._resolve_scalar_mapping(base_name, idx)
        if scalar_name is not None:
            if scalar_name in self.next_state:
                self.next_state[scalar_name] = value
            return

        # Check array_specs
        spec = self.array_specs.get(base_name)
        if spec is None:
            stripped = base_name.lstrip("_")
            spec = self.array_specs.get(stripped)
            if spec is not None:
                base_name = stripped

        if spec is not None:
            dim1, dim2, fields = spec
            if dim2 > 1:
                # 2D array — write to each field if value is a dict
                if isinstance(value, dict):
                    for field_name in fields:
                        if field_name in value:
                            self._write_row_field(base_name, idx, field_name, value[field_name])
                else:
                    if fields:
                        self._write_row_field(base_name, idx, fields[0], value)
            else:
                field_name = fields[0] if fields else "val"
                self._write_row_field(base_name, idx, field_name, value)
            return

        # Pending buffer writes — silently ignore
        if base_name.startswith("_pending_"):
            return

    def visit_Expr(self, node: ast.Expr):
        """Evaluate expression statements for side effects.

        CL @update_once often calls helper methods such as
        `s._mru_update_next(set_idx, way)` for their side effects.
        The parent class skips expression statements, which drops these
        updates.  We resolve the call so the side effect is recorded.
        """
        self._resolve_expr(node.value)

    def visit_Assert(self, node: ast.Assert):
        """Lift CL `assert` statements into Z3 constraints (ADR-0007).

        Context-dependent semantics based on ``_current_context``:
          - ``"update_ff"``: assert is a transition post-condition on the
            next state → recorded in ``cl_asserts_goals`` (verified by
            the prover as a negated goal).
          - ``"update_once"`` / ``"callee"``: assert is a state invariant
            on the current state → recorded in ``cl_asserts_antecedents``
            (added to the solver as an assumption).

        When ``_lift_cl_asserts`` is False, asserts are silently ignored
        (pre-ADR-0007 behavior).  When the assert's test expression
        cannot be translated (raises NotImplementedError), a warning is
        printed and the assert is skipped — this keeps translation
        resilient to asserts that reference unsupported constructs.
        """
        if not self._lift_cl_asserts:
            return
        try:
            test_expr = self._resolve_expr(node.test)
        except (NotImplementedError, ValueError, AttributeError) as e:
            import ast as _ast
            try:
                src = _ast.unparse(node.test)
            except Exception:
                src = "<unparseable>"
            print(f"  WARNING: CL assert lifting skipped (unsupported "
                  f"expression '{src}'): {e}")
            return
        # Coerce BitVec to Bool: a non-zero BitVec is "true" for assert
        # purposes (CL asserts typically use boolean comparisons, but
        # some use bare integers like `assert s.count`).
        if (hasattr(test_expr, "sort") and test_expr.sort().name() == "bv"):
            from z3 import BitVecVal
            test_expr = test_expr != BitVecVal(0, test_expr.sort().size())
        elif not hasattr(test_expr, "sort"):
            # Python bool/int — wrap as BoolVal
            test_expr = BoolVal(bool(test_expr))
        # Record in the context-appropriate collection.
        if self._current_context == "update_ff":
            self.cl_asserts_goals.append((node, test_expr))
        else:
            self.cl_asserts_antecedents.append((node, test_expr))

    def _coerce_value(self, value):
        """Coerce Python None/bool/int to Z3 values for next_state storage."""
        if value is None:
            return BoolVal(False)
        if isinstance(value, bool):
            return BoolVal(value)
        if isinstance(value, int):
            return BitVecVal(value, 8)
        return value

    def _coerce_to_field(self, field_name, val):
        """Coerce a Python value to the Z3 sort for the given field name."""
        if val is None:
            return self._default_field_value(field_name)
        if isinstance(val, bool):
            return BoolVal(val)
        if isinstance(val, int):
            if self.field_widths.get(field_name, 8) == 0:
                return BoolVal(val != 0)
            width = self.field_widths.get(field_name, 8)
            return BitVecVal(val, width)
        return val  # Already a Z3 expression

    def _default_field_value(self, field_name):
        """Get the default (zero) Z3 value for a field."""
        if self.field_widths.get(field_name, 8) == 0:
            return BoolVal(False)
        width = self.field_widths.get(field_name, 8)
        return BitVecVal(0, width)

    # --------------------------------------------------
    # 1D subscript assignment (LRU list operations)
    # --------------------------------------------------

    def _handle_subscript_assign(self, base_name, target, value_node):
        """Handle s.xxx[idx] = value (1D array write).

        Generalized: works with any 1D array registered in array_specs.
        The value can be:
        - A list literal (e.g., [v0, v1, ...]) → write each element
        - A list(range(N)) → write sequential indices
        - A list(s.yyy[idx]) → copy from source array
        - A single value (e.g., a BitStruct dict or Z3 expr)

        For arrays with a single field, the flat variable name is:
            {base_name}_{idx}_{field}

        idx may be symbolic (e.g., from s._index(pc)); writes are translated
        into conditional updates over all concrete indices.
        """
        idx = self._resolve_subscript_index(target.slice)

        # Check if this is a known array in array_specs.
        # CL models often use leading underscores (s._next_ptr), so check
        # both the raw name and the stripped version.
        spec = self.array_specs.get(base_name)
        if spec is None:
            stripped = base_name.lstrip("_")
            spec = self.array_specs.get(stripped)
            if spec is not None:
                # Use the stripped name for flat variable lookup
                base_name = stripped
        if spec is None:
            # Try _next_ variant
            if base_name.startswith("_next_") and base_name[6:] in self.array_specs:
                spec = self.array_specs[base_name[6:]]
            elif base_name in ("lru", "_next_lru"):
                # LRU arrays — use dedicated handler
                self._handle_lru_assign(base_name, idx, value_node)
                return

        if spec is None:
            # Check scalar_mappings: CL array subscript → scalar state var
            # e.g., s._state_head[0] → "head" (when num_threads=1)
            scalar_name = self._resolve_scalar_mapping(base_name, idx)
            if scalar_name is not None:
                val = self._resolve_expr(value_node)
                if isinstance(val, dict):
                    for field_name, field_val in val.items():
                        flat = f"{scalar_name}_{field_name}"
                        if flat in self.next_state:
                            field_val = self._coerce_to_state_var(field_val, self.next_state[flat])
                            self.next_state[flat] = field_val
                elif scalar_name in self.next_state:
                    val = self._coerce_to_state_var(val, self.next_state[scalar_name])
                    self.next_state[scalar_name] = val
                return

            # Pending buffer writes (_pending_* arrays) are buffer management
            # operations (cancellation, compaction). In the Z3 encoding, pending
            # buffers are inputs (not writable), so silently ignore these writes.
            if base_name.startswith("_pending_"):
                return

            raise NotImplementedError(
                f"1D subscript assign not supported: {base_name} "
                f"(not in array_specs or scalar_mappings)")

        dim1, dim2, fields = spec

        # If it's a 2D array spec, treat this as writing a full row
        # (s.data[idx] = [entry0, entry1, ...] or s.data[idx] = entry)
        if dim2 > 1:
            # Writing a whole row — value should be a list
            self._handle_1d_row_assign(base_name, idx, value_node, dim2, fields)
            return

        # Single-field 1D array (like next_ptr)
        field_name = fields[0] if fields else "val"
        self._handle_1d_scalar_assign(base_name, idx, value_node, field_name)

    def _handle_1d_scalar_assign(self, base_name, idx, value_node, field_name):
        """Write a scalar value to s.base_name[idx].field_name."""
        val = self._resolve_expr(value_node)
        if isinstance(val, dict):
            # BitStruct dict — extract the field
            val = val.get(field_name, val)

        spec = self.array_specs.get(base_name)
        cfg_dim1 = spec[0] if spec else self.config.get(
            "cfg_num_sets", self.config.get("_cfg_num_sets", 2))

        # If this is a registered 1D single-field array, use Z3 Array Store
        # for both concrete and symbolic indices to avoid flat-naming
        # mismatches and If-chain blowup.
        if spec and spec[1] == 1 and len(spec[2]) == 1:
            if self._z3_array_store(base_name, idx, val):
                return

        # Flat-variable path (for arrays not supported by Z3 Array).
        # CL flat variables use the format base_{i}_0_{field} (with way=0
        # for 1D arrays, matching _build_flat_vars).
        if isinstance(idx, int):
            flat_name = f"{base_name}_{idx}_0_{field_name}"
            if flat_name in self.next_state:
                val = self._coerce_to_state_var(val, self.next_state[flat_name])
                self.next_state[flat_name] = val
            self._invalidate_z3_array(base_name)
        else:
            # Symbolic index — If-chain fallback
            for i in range(cfg_dim1):
                flat_name = f"{base_name}_{i}_0_{field_name}"
                if flat_name in self.next_state:
                    coerced = self._coerce_to_state_var(val, self.next_state[flat_name])
                    cond = (idx == i)
                    old_val = self.next_state[flat_name]
                    self.next_state[flat_name] = If(cond, coerced, old_val)
            self._invalidate_z3_array(base_name)

    def _handle_1d_row_assign(self, base_name, idx, value_node, dim2, fields):
        """Write a full row to s.base_name[idx] = [v0, v1, ...] or s.base_name[idx] = entry."""
        # Check for list(range(N)) pattern
        if isinstance(value_node, ast.Call) and \
           isinstance(value_node.func, ast.Name) and \
           value_node.func.id == "list" and value_node.args and \
           isinstance(value_node.args[0], ast.Call) and \
           isinstance(value_node.args[0].func, ast.Name) and \
           value_node.args[0].func.id == "range":
            # s.data[idx] = list(range(N)) — write sequential indices
            self._handle_list_range_assign(base_name, idx, dim2, fields)
            return

        # Check for list(s.yyy[idx]) copy pattern
        if isinstance(value_node, ast.Call) and \
           isinstance(value_node.func, ast.Name) and \
           value_node.func.id == "list":
            # list(source) — copy from source
            inner = value_node.args[0] if value_node.args else None
            if inner and isinstance(inner, ast.Subscript):
                self._handle_list_copy_assign(base_name, idx, inner, dim2, fields)
                return

        # Check for list literal [v0, v1, ...]
        if isinstance(value_node, ast.List):
            self._handle_list_literal_assign(base_name, idx, value_node, dim2, fields)
            return

        # Single value (e.g., a BitStruct dict or dataclass constructor)
        val = self._resolve_expr(value_node)
        if isinstance(val, dict):
            # Write each field from the dict
            for field_name in fields:
                if field_name in val:
                    self._write_row_field(base_name, idx, field_name, val[field_name])
        else:
            # Single scalar — write to first field
            if fields:
                self._write_row_field(base_name, idx, fields[0], val)

    def _write_row_field(self, base_name, idx, field_name, val):
        """Write val to base_name[idx].field_name, handling symbolic idx.

        For symbolic indices, uses Z3 Array Store (O(1)) to avoid the
        O(dim1) If-chain blowup on repeated symbolic-index writes.
        For concrete indices, updates flat variables directly (and the
        Z3 Array if the array has been promoted to authoritative mode).
        """
        cfg_dim1 = self.config.get("cfg_num_sets",
                                    self.config.get("_cfg_num_sets", 2))
        spec = self.array_specs.get(base_name)
        if spec:
            cfg_dim1 = spec[0]

        if isinstance(idx, int):
            # Concrete-index write.
            # If the array is authoritative (has been Store'd), keep
            # writing through the Array so it stays consistent.
            if self._z3_array_is_authoritative(base_name):
                self._z3_array_store(base_name, idx, val)
                return
            flat_name = f"{base_name}_{idx}_{field_name}"
            if flat_name in self.next_state:
                val = self._coerce_to_state_var(val, self.next_state[flat_name])
                self.next_state[flat_name] = val
            self._invalidate_z3_array(base_name)
        else:
            # Symbolic-index write — use Z3 Array Store to avoid
            # O(dim1) If-chain blowup on repeated writes.
            if self._z3_array_store(base_name, idx, val):
                return
            # Fallback: If-chain (for arrays not in array_specs)
            for i in range(cfg_dim1):
                flat_name = f"{base_name}_{i}_{field_name}"
                if flat_name in self.next_state:
                    coerced = self._coerce_to_state_var(val, self.next_state[flat_name])
                    cond = (idx == i)
                    old_val = self.next_state[flat_name]
                    self.next_state[flat_name] = If(cond, coerced, old_val)
            self._invalidate_z3_array(base_name)

    def _coerce_to_state_var(self, val, target_var):
        """Coerce a Python int/bool or Z3 expr to match the target state variable's sort."""
        # Python list/tuple: extract first element (for scalar-mapped arrays
        # where the CL model assigns a whole list like s._state_head = [INVALID]).
        if isinstance(val, (list, tuple)):
            if len(val) > 0:
                return self._coerce_to_state_var(val[0], target_var)
            return val
        # Python None
        if val is None:
            return val
        # Python dict: treat as a single entry; extract the first field value
        if isinstance(val, dict):
            if len(val) > 0:
                first_val = next(iter(val.values()))
                return self._coerce_to_state_var(first_val, target_var)
            return val
        # Python int/bool (not a Z3 expression)
        if isinstance(val, (int, bool)):
            if hasattr(target_var, 'sort'):
                sort = target_var.sort()
                if sort.name() == 'Bool':
                    return BoolVal(bool(val))
                elif sort.name() == 'bv':
                    return BitVecVal(int(val), sort.size())
            return val
        # Z3 expr — coerce BitVec width if needed.
        # Use a more specific check: AstRef is the base class for all Z3
        # expressions.  Avoids false positives on Python objects that happen
        # to have a .sort() method (e.g. list.sort returns None).
        from z3 import AstRef
        if isinstance(val, AstRef) and hasattr(target_var, 'sort'):
            if val.sort().name() == 'bv' and target_var.sort().name() == 'bv':
                if val.sort().size() != target_var.sort().size():
                    return self._coerce_to_sort(val, target_var.sort())
            elif val.sort().name() == 'Bool' and target_var.sort().name() == 'bv':
                return If(val, BitVecVal(1, target_var.sort().size()),
                          BitVecVal(0, target_var.sort().size()))
            elif val.sort().name() == 'bv' and target_var.sort().name() == 'Bool':
                return val != 0
            elif val.sort().name() == 'Int' and target_var.sort().name() == 'bv':
                # Int expressions arise when If() branches are Python ints.
                # Simplify to a constant if possible, otherwise cast to BitVec.
                simplified = simplify(val)
                if hasattr(simplified, 'as_long'):
                    return BitVecVal(simplified.as_long(), target_var.sort().size())
                from z3 import Int2BV
                return Int2BV(val, target_var.sort().size())
        return val

    def _handle_list_range_assign(self, base_name, idx, dim2, fields):
        """Handle s.data[idx] = list(range(N)) — write sequential indices."""
        for j in range(dim2):
            field_name = fields[j] if j < len(fields) else f"field_{j}"
            self._write_row_field(base_name, idx, field_name, j)

    def _handle_list_copy_assign(self, base_name, idx, source_node, dim2, fields):
        """Handle s.data[idx] = list(s.other[idx]) — copy from source."""
        source_base = None
        source_idx = None
        if isinstance(source_node, ast.Subscript):
            if isinstance(source_node.value, ast.Attribute) and \
               isinstance(source_node.value.value, ast.Name) and \
               source_node.value.value.id == "s":
                source_base = source_node.value.attr
                source_idx = self._resolve_subscript_index(source_node.slice)

        if source_base is None:
            raise NotImplementedError("Cannot resolve list copy source")

        cfg_dim1 = self.config.get("cfg_num_sets",
                                    self.config.get("_cfg_num_sets", 2))
        spec = self.array_specs.get(base_name)
        if spec:
            cfg_dim1 = spec[0]

        for j in range(dim2):
            field_name = fields[j] if j < len(fields) else f"field_{j}"
            # Read source[source_idx][j].field_name
            src_val = self._read_entry_field(source_base, source_idx, j, field_name)
            self._write_row_field(base_name, idx, field_name, src_val)

    def _handle_list_literal_assign(self, base_name, idx, value_node, dim2, fields):
        """Handle s.data[idx] = [v0, v1, ...] — write each element."""
        for j, elt in enumerate(value_node.elts):
            if j >= dim2:
                break
            field_name = fields[j] if j < len(fields) else f"field_{j}"
            val = self._resolve_expr(elt)
            if isinstance(val, dict) and field_name in val:
                val = val[field_name]
            self._write_row_field(base_name, idx, field_name, val)

    def _handle_lru_assign(self, base_name, idx, value_node):
        """Handle s.lru[idx] = value and s._next_lru[idx] = value patterns.

        - list(range(N))     → {base_name}_{idx}_{pos} = pos for each pos
        - list(s.xxx[idx])   → copy each position from source to target

        idx may be symbolic (e.g., from s._index(pc)); writes are translated
        into conditional updates over all concrete sets.
        """
        cfg_num_sets = self.config.get("cfg_num_sets", 2)
        cfg_assoc = self.config.get("cfg_assoc", 2)
        lru_bits = self.config.get("lru_bits", 1)

        def _set_pos_value(pos, new_val):
            """Write new_val to base_name[idx][pos], handling symbolic idx."""
            if isinstance(idx, int):
                flat_name = f"{base_name}_{idx}_{pos}_way"
                if flat_name in self.next_state:
                    if not hasattr(new_val, 'sort'):
                        new_val = BitVecVal(new_val, lru_bits)
                    self.next_state[flat_name] = new_val
            else:
                for s in range(cfg_num_sets):
                    cond = (idx == s)
                    flat_name = f"{base_name}_{s}_{pos}_way"
                    if flat_name in self.next_state:
                        old_val = self.next_state[flat_name]
                        if not hasattr(new_val, 'sort'):
                            nv = BitVecVal(new_val, lru_bits)
                        else:
                            nv = new_val
                        self.next_state[flat_name] = If(cond, nv, old_val)

        # Pattern: s.lru[idx] = list(...)
        if isinstance(value_node, ast.Call) and \
           isinstance(value_node.func, ast.Name) and \
           value_node.func.id == "list":
            arg = value_node.args[0] if value_node.args else None

            # list(range(N)) — set each lru position to its index
            if isinstance(arg, ast.Call) and \
               isinstance(arg.func, ast.Name) and arg.func.id == "range":
                n = cfg_assoc
                if arg.args:
                    resolved = self._resolve_expr(arg.args[0])
                    if isinstance(resolved, int):
                        n = resolved
                for pos in range(n):
                    _set_pos_value(pos, pos)
                return

            # list(s.xxx[idx]) — copy from source array
            if isinstance(arg, ast.Subscript):
                src = self._resolve_expr(arg)
                if isinstance(src, dict):
                    for pos, z3_var in src.items():
                        _set_pos_value(pos, z3_var)
                elif isinstance(src, ArrayAlias):
                    for pos in range(cfg_assoc):
                        val = self._read_lru_pos(src.base_name, src.index, pos)
                        _set_pos_value(pos, val)
                return

        raise NotImplementedError(
            f"LRU assign not supported: {ast.dump(value_node)}")

    # --------------------------------------------------
    # 2D subscript assignment (entries operations)
    # --------------------------------------------------

    def _handle_2d_subscript_assign(self, base_name, target, value_node):
        """Handle s.xxx[idx1][idx2] = value (2D array write).

        Patterns:
        - s.entries[i][j] = _make_empty_entry()       → set all fields to zero
        - s.entries[i][j] = _make_entry(valid=True, ...) → set fields from ctor
        - s.entries[i][j] = s._next_entries[i][j]     → copy from _next to state
        """
        outer_subscript = target.value  # s.xxx[idx1]
        idx1 = self._resolve_subscript_index(outer_subscript.slice)
        idx2 = self._resolve_subscript_index(target.slice)

        # Use the actual variable name as the prefix for flat vars
        # _next_entries writes to _next_entries_* vars
        # entries writes to entries_* vars
        lookup_name = base_name  # Don't map — use actual name

        # Get array spec (all arrays share the same spec for dims/fields)
        spec = self.array_specs.get(base_name) or self.array_specs.get("entries")
        if spec is None:
            cfg_assoc = self.config.get("cfg_assoc", 2)
            cfg_num_sets = self.config.get("cfg_num_sets", 2)
            entries_spec = self.array_specs.get("entries")
            fallback_fields = entries_spec[2] if entries_spec else []
            spec = (cfg_num_sets, cfg_assoc, fallback_fields)

        dim1, dim2, fields = spec

        # Resolve the value being assigned
        value = self._resolve_expr(value_node)

        import os
        if os.environ.get("DEBUG_CL_FEC") and lookup_name.startswith("_next_entries"):
            print(f"[2d write] {lookup_name}[{idx1}][{idx2}] = {value}")
        if isinstance(idx1, int) and isinstance(idx2, int):
            # Concrete indices — direct update
            for field_name in fields:
                flat_name = f"{lookup_name}_{idx1}_{idx2}_{field_name}"
                if flat_name in self.next_state:
                    if isinstance(value, dict):
                        new_val = value.get(field_name,
                                            self.next_state[flat_name])
                    else:
                        new_val = value
                    new_val = self._coerce_to_field(field_name, new_val)
                    # DEBUG
                    if os.environ.get("DEBUG_CL_FEC") and lookup_name.startswith("_next_entries"):
                        old = self.next_state.get(flat_name)
                        print(f"[copy] {flat_name} := {new_val} (old={old})")
                    self.next_state[flat_name] = new_val
        else:
            # Symbolic indices — conditional update with If()
            for i in range(dim1):
                for j in range(dim2):
                    cond = self._build_index_match(idx1, i, idx2, j)
                    for field_name in fields:
                        flat_name = f"{lookup_name}_{i}_{j}_{field_name}"
                        if flat_name in self.next_state:
                            old_val = self.next_state[flat_name]
                            if isinstance(value, dict):
                                new_val = value.get(field_name, old_val)
                            else:
                                new_val = value
                            new_val = self._coerce_to_field(
                                field_name, new_val)
                            # Coerce old_val to match new_val's sort
                            if hasattr(new_val, 'sort') and hasattr(old_val, 'sort'):
                                if new_val.sort() != old_val.sort():
                                    old_val = self._coerce_to_field(
                                        field_name, old_val)
                            try:
                                self.next_state[flat_name] = If(
                                    cond, new_val, old_val)
                            except Exception:
                                # Sort mismatch — keep old value
                                pass

    # --------------------------------------------------
    # Subscript index resolution
    # --------------------------------------------------

    def _resolve_subscript_index(self, slice_node):
        """Resolve a subscript index to a Python value or Z3 expression.

        Handles negative indices: -1 → assoc-1, -2 → assoc-2, etc.
        """
        # Handle negative integer literals: ast.UnaryOp(USub, Constant(N))
        if isinstance(slice_node, ast.UnaryOp) and \
           isinstance(slice_node.op, ast.USub) and \
           isinstance(slice_node.operand, ast.Constant):
            neg_val = -slice_node.operand.value
            cfg_assoc = self.config.get("cfg_assoc", 2)
            return cfg_assoc + neg_val  # -1 → assoc-1, -2 → assoc-2

        # Handle negative constant directly
        if isinstance(slice_node, ast.Constant) and isinstance(slice_node.value, int) and slice_node.value < 0:
            cfg_assoc = self.config.get("cfg_assoc", 2)
            return cfg_assoc + slice_node.value

        if isinstance(slice_node, ast.Name):
            if slice_node.id in self.config:
                val = self.config[slice_node.id]
                if val is not None:
                    return val
        return self._resolve_expr(slice_node)

    # --------------------------------------------------
    # Expression resolution (CL-specific patterns)
    # --------------------------------------------------

    def _resolve_s_attr(self, node: ast.Attribute) -> Any:
        """Override to handle CL-specific s.xxx patterns.

        Maps pending variables to input variables using config-driven
        pending_mappings when available, falling back to heuristic
        patterns for backward compatibility.

        pending_mappings format:
            {
                "_pending_update": {
                    "valid_input": "update_val",
                    "fields": {"btb_update_pc": "update_pc", ...}
                },
                "_pending_flush": {
                    "valid_input": "flush_val",
                    "fields": {}  # direct bool, no dataclass
                },
                ...
            }
        """
        if not isinstance(node.value, ast.Name) or node.value.id != "s":
            return super()._resolve_s_attr(node)

        attr = node.attr

        # s.reset → shared reset input if available
        if attr == "reset":
            return self.inputs.get("reset", Bool("reset"))

        # Config-driven pending variable resolution
        if attr in self.pending_mappings:
            pm = self.pending_mappings[attr]
            fields = pm.get("fields", {})
            if not fields:
                # Direct bool pending var → return the valid input
                valid_name = pm.get("valid_input", attr)
                return self.inputs.get(valid_name, Bool(f"cl_{attr}"))
            # Dataclass pending var → return dict of field→input var
            result = {}
            for cl_field, input_name in fields.items():
                if input_name in self.inputs:
                    result[cl_field] = self.inputs[input_name]
                else:
                    # Create a symbolic fallback with inferred width
                    width = self._infer_field_width(cl_field)
                    if width == 0:
                        result[cl_field] = Bool(f"cl_{attr}_{cl_field}")
                    else:
                        result[cl_field] = BitVec(f"cl_{attr}_{cl_field}", width)
            return result

        # Special case: _pending_mru_update → computed from access state
        # This is a derived pending var, not a simple input mapping
        if attr == "_pending_mru_update":
            found, set_idx, way = self._compute_access_mru_update()
            return (set_idx, way)

        # Fall back to parent for all other s.xxx patterns
        result = super()._resolve_s_attr(node)
        import os
        if os.environ.get("DEBUG_CL_FEC") and attr == "_cfg_assoc":
            print(f"[_resolve_s_attr] _cfg_assoc resolves to {result!r}")
        return result

    def _compute_access_mru_update(self):
        """Compute the access-hit MRU update tuple from state + access_pc.

        Returns (found: BoolRef, set_idx: BitVecRef, way: BitVecRef).
        The result is cached in self.config so is-None checks stay consistent.

        Uses inlined helpers (_index, _tag, _find_way) from helper_asts
        when available, falling back to direct Z3 construction.
        """
        if "_pending_mru_update_hit" in self.config:
            found = self.config["_pending_mru_update_hit"]
            set_idx = self.config.get("_pending_mru_update_set")
            way = self.config.get("_pending_mru_update_way")
            return found, set_idx, way

        cfg_assoc = self.config.get("cfg_assoc", 2)
        cfg_num_sets = self.config.get("_cfg_num_sets",
                                       self.config.get("cfg_num_sets", 2))
        cfg_tag_bits = self.config.get("cfg_tag_bits", 4)
        cfg_inst_shift = self.config.get("cfg_inst_shift", 2)
        set_bits = max(1, (cfg_num_sets - 1).bit_length())
        way_bits = max(1, cfg_assoc.bit_length())

        access_pc = self.inputs.get(
            "access_pc", BitVec("cl_access_pc",
                                self.config.get("cfg_addr_bits", 8)))

        # Compute set_idx and tag using inlined helpers when available.
        # We temporarily bind the access_pc value as a config variable so
        # the inlined helper can resolve it via _resolve_expr(Name("access_pc")).
        saved_access_pc = self.config.get("access_pc")
        self.config["access_pc"] = access_pc

        try:
            if "_index" in self.helper_asts:
                call_node = ast.Call(
                    func=ast.Attribute(
                        value=ast.Name(id="s", ctx=ast.Load()),
                        attr="_index", ctx=ast.Load()),
                    args=[ast.Name(id="access_pc", ctx=ast.Load())],
                    keywords=[])
                set_idx = self._inline_helper("_index", call_node)
            else:
                shifted = LShR(access_pc, cfg_inst_shift)
                set_idx = Extract(set_bits - 1, 0, shifted)

            if "_tag" in self.helper_asts:
                call_node = ast.Call(
                    func=ast.Attribute(
                        value=ast.Name(id="s", ctx=ast.Load()),
                        attr="_tag", ctx=ast.Load()),
                    args=[ast.Name(id="access_pc", ctx=ast.Load())],
                    keywords=[])
                tag = self._inline_helper("_tag", call_node)
            else:
                shifted = LShR(access_pc, cfg_inst_shift)
                tag = Extract(set_bits + cfg_tag_bits - 1, set_bits, shifted)

            if "_find_way" in self.helper_asts:
                # Bind set_idx and tag as config vars for _find_way resolution
                saved_set_idx = self.config.get("set_idx")
                saved_tag = self.config.get("tag")
                self.config["set_idx"] = set_idx
                self.config["tag"] = tag
                call_node = ast.Call(
                    func=ast.Attribute(
                        value=ast.Name(id="s", ctx=ast.Load()),
                        attr="_find_way", ctx=ast.Load()),
                    args=[ast.Name(id="set_idx", ctx=ast.Load()),
                          ast.Name(id="tag", ctx=ast.Load())],
                    keywords=[])
                way = self._inline_helper("_find_way", call_node)
                # _find_way returns cfg_assoc when not found
                found = ULT(way, cfg_assoc)
                # Restore set_idx/tag
                if saved_set_idx is not None:
                    self.config["set_idx"] = saved_set_idx
                elif "set_idx" in self.config:
                    del self.config["set_idx"]
                if saved_tag is not None:
                    self.config["tag"] = saved_tag
                elif "tag" in self.config:
                    del self.config["tag"]
            else:
                # Direct Z3 construction (fallback for models without helpers)
                found = BoolVal(False)
                way = BitVecVal(cfg_assoc, way_bits)
                for w in range(cfg_assoc):
                    valid = self._read_entry_field(
                        "entries", set_idx, w, "valid")
                    entry_tag = self._read_entry_field(
                        "entries", set_idx, w, "tag")
                    match = And(valid, entry_tag == tag, Not(found))
                    way = If(match, BitVecVal(w, way_bits), way)
                    found = Or(found, match)
        finally:
            # Restore access_pc
            if saved_access_pc is not None:
                self.config["access_pc"] = saved_access_pc
            elif "access_pc" in self.config:
                del self.config["access_pc"]

        self.config["_pending_mru_update_hit"] = found
        self.config["_pending_mru_update_set"] = set_idx
        self.config["_pending_mru_update_way"] = way
        return found, set_idx, way

    def _resolve_expr(self, node: ast.expr) -> Any:
        """Extended expression resolver for CL patterns.

        Handles:
        - None constant
        - s.reset → Bool("reset")
        - Dataclass field access (entry.valid, s.xxx[i][j].field)
        - Subscript reads (s.entries[i][j] → dict of field→Z3 var)
        - is None / is not None checks
        - way < 0 → way >= cfg_assoc (find_way not-found check)
        Falls back to parent for arithmetic, comparisons, etc.
        """
        # Handle None constant
        if isinstance(node, ast.Constant) and node.value is None:
            return None

        # Handle ast.Attribute (field access)
        if isinstance(node, ast.Attribute):
            # Field access on subscripted array: s.xxx[i][j].field
            if isinstance(node.value, ast.Subscript):
                return self._resolve_field_access(node)

            # Standard s.xxx attribute (including s.reset)
            if isinstance(node.value, ast.Name) and node.value.id == "s":
                return self._resolve_s_attr(node)

            # Local variable attribute (e.g., entry.valid where entry is local)
            if isinstance(node.value, ast.Name):
                return self._resolve_local_field(
                    node.value.id, node.attr)

        # Handle subscript reads: s.entries[set_idx][way], s.lru[set_idx]
        if isinstance(node, ast.Subscript):
            return self._resolve_subscript_read(node)

        # Handle is None / is not None
        if isinstance(node, ast.Compare):
            if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Is, ast.IsNot)):
                return self._resolve_is_none(node)
            # For == and != comparisons, coerce BitVec sorts before comparing.
            # This handles cases where a helper returns a full-width BitVec
            # (e.g. _tag returns BitVec(8)) but is compared with a narrower
            # field (e.g. entry.tag is BitVec(4)).
            if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
                left = self._resolve_expr(node.left)
                right = self._resolve_expr(node.comparators[0])
                left, right = self._coerce_compare_pair(left, right)
                if isinstance(node.ops[0], ast.Eq):
                    return left == right
                else:
                    return left != right

        # Handle IfExp (Python ternary: x if cond else y → Z3 If(cond, x, y))
        if isinstance(node, ast.IfExp):
            cond = self._resolve_expr(node.test)
            # Coerce to Bool
            if isinstance(cond, bool):
                cond = BoolVal(cond)
            elif isinstance(cond, int):
                cond = BoolVal(cond != 0)
            elif hasattr(cond, 'sort') and cond.sort().name() == 'bv':
                cond = cond != 0
            then_val = self._resolve_expr(node.body)
            else_val = self._resolve_expr(node.orelse)
            # Coerce sorts if needed
            if hasattr(then_val, 'sort') and hasattr(else_val, 'sort'):
                if then_val.sort() != else_val.sort():
                    if then_val.sort().name() == 'bv' and else_val.sort().name() == 'bv':
                        max_size = max(then_val.sort().size(), else_val.sort().size())
                        then_val = self._coerce_to_sort(then_val, BitVecSort(max_size))
                        else_val = self._coerce_to_sort(else_val, BitVecSort(max_size))
            return If(cond, then_val, else_val)

        # Fall back to parent resolver (handles BinOp, UnaryOp, Compare,
        # BoolOp, Call, Constant, Name, etc.)
        return super()._resolve_expr(node)

    def _coerce_compare_pair(self, left, right):
        """Coerce a pair of Z3 BitVec values to compatible sorts for comparison.

        When comparing BitVecs of different widths, truncates the wider one
        to the narrower width (Extract low bits).  This matches Python's
        value-based comparison semantics for integers.
        """
        # Normalize Python bools/ints to Z3
        if isinstance(left, bool):
            left = BoolVal(left)
        if isinstance(right, bool):
            right = BoolVal(right)
        if hasattr(left, 'sort') and hasattr(right, 'sort'):
            if left.sort().name() == 'bv' and right.sort().name() == 'bv':
                if left.sort().size() != right.sort().size():
                    min_size = min(left.sort().size(), right.sort().size())
                    if left.sort().size() > min_size:
                        left = Extract(min_size - 1, 0, left)
                    if right.sort().size() > min_size:
                        right = Extract(min_size - 1, 0, right)
        return left, right

    def _resolve_is_none(self, node: ast.Compare):
        """Resolve 'x is None' and 'x is not None' checks.

        Maps pending variable None checks to input valid signals using
        config-driven pending_mappings when available.

        pending_mappings format:
            {"_pending_update": {"valid_input": "update_val", ...}}
        """
        left = node.left
        if isinstance(left, ast.Attribute) and \
           isinstance(left.value, ast.Name) and left.value.id == "s":
            var_name = left.attr

            # Config-driven valid input lookup
            if var_name in self.pending_mappings:
                pm = self.pending_mappings[var_name]
                valid_name = pm.get("valid_input", f"{var_name}_valid")
                valid_var = self.inputs.get(valid_name, Bool(f"cl_{var_name}_valid"))
            elif var_name == "_pending_mru_update":
                # Derived pending var: valid when access hits
                found, _, _ = self._compute_access_mru_update()
                access_val = self.inputs.get("access_val",
                                             Bool("cl_access_val"))
                valid_var = And(access_val, found)
            else:
                valid_var = Bool(f"cl_{var_name}_valid")

            if isinstance(node.ops[0], ast.IsNot):
                return valid_var   # is not None → valid
            else:
                return Not(valid_var)  # is None → not valid

        # Local / subscript patterns: resolve the operand and decide.
        # A Python None means the value is absent; a Z3 expression means present.
        try:
            left_val = self._resolve_expr(left)
        except NotImplementedError:
            left_val = None

        if left_val is None:
            is_none = True
        elif isinstance(left_val, (bool, int)) and not isinstance(left_val, bool):
            is_none = False
        elif hasattr(left_val, "sort"):
            is_none = False
        else:
            # Unknown object (e.g. dict proxy) — treat as present
            is_none = False

        if isinstance(node.ops[0], ast.IsNot):
            return BoolVal(not is_none)
        return BoolVal(is_none)

    def _resolve_field_access(self, node: ast.Attribute):
        """Resolve s.xxx[idx1][idx2].field → Z3 expression.

        Handles both committed arrays (entries) and intermediate arrays
        (_next_entries), and both concrete and symbolic set/way indices.
        """
        subscript2 = node.value  # s.xxx[idx1][idx2]
        if isinstance(subscript2, ast.Subscript):
            subscript1 = subscript2.value  # s.xxx[idx1]
            if isinstance(subscript1, ast.Subscript) and \
               isinstance(subscript1.value, ast.Attribute) and \
               isinstance(subscript1.value.value, ast.Name) and \
               subscript1.value.value.id == "s":
                base_name = subscript1.value.attr
                field_name = node.attr
                idx1 = self._resolve_subscript_index(subscript1.slice)
                idx2 = self._resolve_subscript_index(subscript2.slice)
                return self._read_entry_field(base_name, idx1, idx2, field_name)

        raise NotImplementedError(
            f"Cannot resolve field access: {ast.dump(node)}")

    def _resolve_subscript_read(self, node: ast.Subscript):
        """Resolve s.xxx[idx], s.xxx[idx1][idx2], and local alias[idx] reads.

        For 2D subscript reads (s.entries[i][j]):
            Returns a dict of {field_name: Z3_expr} (dataclass proxy).
        For 1D reads (s.lru[set_idx]):
            Returns either a dict of {position: Z3_expr} or an ArrayAlias.
        """
        # Local 1D subscript: lru[pos] where lru is an ArrayAlias
        if isinstance(node.value, ast.Name):
            alias = self.config.get(node.value.id)
            if isinstance(alias, ArrayAlias):
                pos = self._resolve_subscript_index(node.slice)
                # Always read from next_state — don't use alias.local cache.
                # This ensures visit_If's save/restore of next_state correctly
                # isolates reads in the else-branch from if-branch writes.
                return self._read_lru_pos(alias.base_name, alias.index, pos)

        # 2D subscript: s.xxx[idx1][idx2]
        if isinstance(node.value, ast.Subscript) and \
           isinstance(node.value.value, ast.Attribute) and \
           isinstance(node.value.value.value, ast.Name) and \
           node.value.value.value.id == "s":
            base_name = node.value.value.attr
            idx1 = self._resolve_subscript_index(node.value.slice)
            idx2 = self._resolve_subscript_index(node.slice)

            # LRU 2D subscript: s.lru[set_idx][pos] or s._next_lru[set_idx][pos]
            if base_name in ("lru", "_next_lru"):
                return self._read_lru_pos(base_name, idx1, idx2)

            # Standard 2D array: entries[set][way]
            spec = self.array_specs.get(base_name) or self.array_specs.get("entries")
            if spec is None:
                raise NotImplementedError(
                    f"Unknown 2D array: {base_name}")

            dim1, dim2, fields = spec

            result = {}
            for field_name in fields:
                result[field_name] = self._read_entry_field(
                    base_name, idx1, idx2, field_name)
            return result

        # 1D subscript: s.xxx[idx]
        if isinstance(node.value, ast.Attribute) and \
           isinstance(node.value.value, ast.Name) and \
           node.value.value.id == "s":
            base_name = node.value.attr
            idx = self._resolve_subscript_index(node.slice)

            if base_name in ("lru", "_next_lru"):
                cfg_assoc = self.config.get("cfg_assoc", 2)
                if isinstance(idx, int):
                    # s.lru[set_idx] with concrete set → dict of positions
                    result = {}
                    for pos in range(cfg_assoc):
                        result[pos] = self._read_lru_pos(base_name, idx, pos)
                    return result
                else:
                    # Symbolic set index → return ArrayAlias
                    return ArrayAlias(base_name, idx, cfg_assoc)

            # Check scalar_mappings: s._state_head[0] → "head" scalar
            scalar_name = self._resolve_scalar_mapping(base_name, idx)
            if scalar_name is not None:
                if scalar_name in self.state:
                    return self.state[scalar_name]
                if scalar_name in self.next_state:
                    return self.next_state[scalar_name]
                # Not in shared state — return a symbolic
                return self._get_or_create_symbolic(scalar_name)

            # Check array_specs (with underscore stripping)
            stripped = base_name.lstrip("_")
            spec = self.array_specs.get(base_name) or self.array_specs.get(stripped)
            if spec is not None:
                use_name = base_name if base_name in self.array_specs else stripped
                dim1, dim2, fields = spec
                if dim2 > 1:
                    # 2D array 1D read → return dict of fields
                    result = {}
                    for field_name in fields:
                        result[field_name] = self._read_entry_field(
                            use_name, idx, 0, field_name)
                    return result
                else:
                    # Single-field 1D array → return scalar
                    field_name = fields[0] if fields else "val"
                    return self._read_entry_field(use_name, idx, 0, field_name)

            # Pending buffer reads → return symbolic (inputs handle the values)
            if base_name.startswith("_pending_"):
                # Pending index buffers (alloc/push_back/insert) are precomputed
                # from the free list so that _compute_next sees the same indices
                # the CL callee methods would have stored.
                buf = self.config.get(base_name)
                if isinstance(buf, list):
                    idx = self._resolve_subscript_index(node.slice)
                    if isinstance(idx, int) and 0 <= idx < len(buf):
                        return buf[idx]
                    # Symbolic index — build a mux over concrete slots
                    result = None
                    for i, val in enumerate(buf):
                        cond = (idx == i)
                        if result is None:
                            result = val
                        else:
                            result = If(cond, val, result)
                    return result if result is not None else self._get_or_create_symbolic(base_name)
                return self._get_or_create_symbolic(base_name)

        raise NotImplementedError(
            f"Cannot resolve subscript read: {ast.dump(node)}")

    def _resolve_local_field(self, var_name, field_name):
        """Resolve local.field where local holds a dict (dataclass proxy).

        When entry = s.entries[set_idx][way] assigns a dict of field→Z3_var,
        entry.valid returns the Z3 var for the "valid" field.
        """
        val = self.config.get(var_name)
        if isinstance(val, dict) and field_name in val:
            return val[field_name]

        # Fallback: create a symbolic variable
        if self.field_widths.get(field_name, 8) == 0:
            return Bool(f"sym_{var_name}_{field_name}")
        width = self.field_widths.get(field_name, 8)
        return BitVec(f"sym_{var_name}_{field_name}", width)

    # --------------------------------------------------
    # Call resolution (dataclass constructors)
    # --------------------------------------------------

    def _resolve_call(self, node: ast.Call):
        """Generalized call resolver for CL patterns.

        Handles:
        - math.log2(x) → concrete float (for _tag helper)
        - s.method() → inlined from helper_asts (e.g. _index, _tag, _find_way)
        - _make_empty_entry() → all-zero entry dict
        - _make_entry(...) / BTBEntry(...) → dict of field→Z3 expr
        - bare-name functions → inlined from helper_asts (construct-internal)
        - list(x) → x (pass-through for expression contexts)
        Falls back to parent for other calls.
        """
        # Handle math.log2(x) and similar math module calls
        if isinstance(node.func, ast.Attribute) and \
           isinstance(node.func.value, ast.Name) and \
           node.func.value.id == "math":
            args = [self._resolve_expr(a) for a in node.args]
            if node.func.attr == "log2":
                if isinstance(args[0], (int, float)):
                    return math.log2(args[0])
                raise NotImplementedError(
                    f"math.log2 with non-constant argument")
            raise NotImplementedError(
                f"math.{node.func.attr} not supported")

        # Handle s.method() calls — inline from helper_asts
        if isinstance(node.func, ast.Attribute) and \
           isinstance(node.func.value, ast.Name) and \
           node.func.value.id == "s":
            method_name = node.func.attr
            if method_name in self.helper_asts:
                return self._inline_helper(method_name, node)

        # Handle bare-name calls
        if isinstance(node.func, ast.Name):
            func_name = node.func.id

            # Try inlining from helper_asts FIRST (construct-internal
            # functions like _make_access_resp_hit, _index, _find_way).
            # This must come before the _make_ / constructor checks below
            # so that helpers like _make_access_resp_hit (which take
            # positional args and delegate to a dataclass constructor
            # internally) are inlined rather than misinterpreted as
            # dataclass constructors.
            if func_name in self.helper_asts:
                return self._inline_helper(func_name, node)

            # _make_empty_entry() → all-zero entry dict
            if func_name == "_make_empty_entry":
                return self._make_empty_entry_dict()

            # cfg_entry_factory() → fresh entry dict (StorageManager).
            # The CL model uses cfg_entry_factory() to produce a "fresh
            # default" entry when freeing an SRAM slot.  The RTL writes
            # EntryType(0) (zero) in the same situation.  For equivalence,
            # the CL fresh entry must also be zero.  We derive the field
            # set and widths from the _state_data array spec.
            if func_name == "cfg_entry_factory":
                return self._make_fresh_entry_dict()

            # Dataclass factory functions and constructors:
            #   - _make_* helpers (e.g., _make_entry, _make_access_resp_hit)
            #   - Capitalized names (BTBEntry, BTBAccessResp, BTBUpdateReq, ...)
            #     — these are dataclass/BitStruct constructors with kwargs.
            if func_name.startswith("_make_") or \
               (func_name and func_name[0].isupper()):
                return self._resolve_dataclass_constructor(node)

            # list(x) — pass-through (used in expression contexts)
            if func_name == "list" and node.args:
                return self._resolve_expr(node.args[0])

            # int(x) — convert concrete values; pass Z3 expressions as-is
            if func_name == "int" and node.args:
                val = self._resolve_expr(node.args[0])
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    return int(val)
                if val is None:
                    return 0  # Default to 0 for unresolved values
                return val  # Z3 expression — int() is identity

            # min(a, b, ...) → z3.If chain (ADR-0005)
            if func_name == "min" and node.args:
                args = [self._resolve_expr(a) for a in node.args]
                if len(args) == 1:
                    return args[0]
                result = args[0]
                for arg in args[1:]:
                    result = If(ULT(arg, result), arg, result)
                return result

            # max(a, b, ...) → z3.If chain (ADR-0005)
            if func_name == "max" and node.args:
                args = [self._resolve_expr(a) for a in node.args]
                if len(args) == 1:
                    return args[0]
                result = args[0]
                for arg in args[1:]:
                    result = If(UGT(arg, result), arg, result)
                return result

            # abs(x) → z3.If(x >= 0, x, -x) (ADR-0005)
            if func_name == "abs" and node.args:
                val = self._resolve_expr(node.args[0])
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    return abs(val)
                # For Z3 BitVec: abs(x) = If(x >= 0, x, -x)
                # Use unsigned comparison since most CL state is unsigned
                return If(UGE(val, BitVecVal(0, val.size())), val, -val)

            # sum(iterable) → add chain (ADR-0005)
            if func_name == "sum" and node.args:
                arg = node.args[0]
                # Handle sum over a list literal
                if isinstance(arg, ast.List):
                    vals = [self._resolve_expr(e) for e in arg.elts]
                    if not vals:
                        return 0
                    result = vals[0]
                    for v in vals[1:]:
                        result = result + v
                    return result
                # Handle sum over a generator expression (e.g., sum(s.valid[i] for i in range(N)))
                if isinstance(arg, ast.GeneratorExp):
                    return self._resolve_sum_generator(arg)
                # Fallback: try to resolve as a single value
                return self._resolve_expr(arg)

            # Try inlining from helper_asts (construct-internal functions)
            if func_name in self.helper_asts:
                return self._inline_helper(func_name, node)

        # Fall back to parent
        return super()._resolve_call(node)

    def _resolve_sum_generator(self, node: ast.GeneratorExp):
        """Resolve sum(x for i in range(N)) → add chain (ADR-0005).

        Handles the common pattern: sum(s.valid[i] for i in range(N))
        by unrolling the generator and adding all elements.
        """
        gen = node.generators[0]
        # The iterable must be range(N) with constant N
        if not (isinstance(gen.iter, ast.Call) and
                isinstance(gen.iter.func, ast.Name) and
                gen.iter.func.id == "range"):
            raise NotImplementedError(
                "sum() over non-range generator is not supported")

        # Evaluate range bounds
        range_args = [self._resolve_expr(a) for a in gen.iter.args]
        if len(range_args) == 1:
            start, stop, step = 0, range_args[0], 1
        elif len(range_args) == 2:
            start, stop, step = range_args[0], range_args[1], 1
        else:
            start, stop, step = range_args

        if not all(isinstance(v, int) for v in (start, stop, step)):
            raise NotImplementedError(
                "sum() over non-constant range is not supported")

        # Unroll the generator and sum the elements
        total = None
        for i in range(start, stop, step):
            # Bind the loop variable
            old_vars = dict(self._local_vars) if hasattr(self, '_local_vars') else {}
            if not hasattr(self, '_local_vars'):
                self._local_vars = {}
            self._local_vars[gen.target.id] = i

            val = self._resolve_expr(node.elt)

            # Restore local vars
            self._local_vars = old_vars

            if total is None:
                total = val
            else:
                total = total + val

        return total if total is not None else 0

    def _make_empty_entry_dict(self):
        """Return an all-zero entry dict, with fields derived from array_specs."""
        entries_spec = self.array_specs.get("entries", (0, 0, []))
        fields = entries_spec[2]
        result = {}
        for f in fields:
            result[f] = self._default_field_value(f)
        return result

    def _make_fresh_entry_dict(self):
        """Return a fresh (all-zero) entry dict for StorageManager.

        The CL model calls cfg_entry_factory() to produce a default entry
        when freeing an SRAM slot.  The RTL writes EntryType(0) (zero) in
        the same situation.  We model the fresh entry as a dict of
        all-zero fields, derived from the _state_data array spec so the
        field names and widths match the payload SRAM layout.
        """
        data_spec = self.array_specs.get("_state_data", (0, 0, []))
        fields = data_spec[2]
        if not fields:
            # Fallback: single "data" field of entry_nbits (default 8)
            return {"data": BitVecVal(0, self.field_widths.get("data", 8))}
        result = {}
        for f in fields:
            result[f] = self._default_field_value(f)
        return result

    def _resolve_dataclass_constructor(self, node: ast.Call):
        """Resolve a dataclass/BitStruct-style constructor call to a dict of
        field → Z3 expr.

        Handles both keyword arguments (e.g., ``BTBAccessResp(btb_access_hit=True,
        btb_access_target=target, ...)``) and positional arguments.  Field
        names are inferred from:

          1. The keyword argument names (when kwargs are present), OR
          2. The array spec matching the constructor name (for
             ``_make_entry`` / ``_make_empty_entry`` / ``_make_access_resp_*``
             helpers that delegate to a dataclass constructor), OR
          3. The "entries" array spec as a last-resort fallback.

        Missing fields are filled with defaults.  This is general enough to
        handle both entry constructors (BTBEntry with the entries spec) and
        response constructors (BTBAccessResp with its own kwargs).
        """
        # Determine the field list to use for positional-argument matching
        # and default-filling.  Prefer kwargs when present; otherwise look
        # up an array spec by stripping common "_make_" prefixes.
        func_name = ""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id

        # Infer field names from keyword arguments first — this handles
        # any dataclass constructor (BTBEntry, BTBAccessResp, ...) without
        # needing a registered array spec.
        kwarg_fields = [kw.arg for kw in node.keywords if kw.arg is not None]

        if kwarg_fields:
            fields = kwarg_fields
        else:
            # No kwargs — positional-only call.  Look up an array spec by
            # stripping "_make_" / "_make_empty_" prefixes, or fall back to
            # the "entries" spec for backward compatibility.
            spec_key = func_name
            for prefix in ("_make_empty_", "_make_"):
                if spec_key.startswith(prefix):
                    spec_key = spec_key[len(prefix):]
                    break
            spec = self.array_specs.get(spec_key)
            if spec is not None:
                fields = list(spec[2])
            else:
                entries_spec = self.array_specs.get("entries", (0, 0, []))
                fields = list(entries_spec[2])

        result = {}

        # Handle keyword arguments — the primary path for dataclass
        # constructors.  Each kw.arg is the field name.
        for kw in node.keywords:
            if kw.arg is None:
                # **kwargs expansion — not supported, skip.
                continue
            val = self._resolve_expr(kw.value)
            result[kw.arg] = self._coerce_to_field(kw.arg, val)

        # Handle positional arguments (match by position against `fields`).
        # Only used when the call has no kwargs (e.g., _make_entry(v, t, ...)).
        if not node.keywords:
            for i, arg in enumerate(node.args):
                if i < len(fields):
                    field_name = fields[i]
                    val = self._resolve_expr(arg)
                    result[field_name] = self._coerce_to_field(field_name, val)

        # Fill in missing fields with defaults.
        for field_name in fields:
            if field_name not in result:
                result[field_name] = self._default_field_value(field_name)

        return result


def translate_cl_to_z3(analysis: CLAnalysis, state_vars: Dict[str, Any],
                       input_vars: Dict[str, Any],
                       array_specs: Optional[Dict[str, Any]] = None,
                       field_widths: Optional[Dict[str, int]] = None,
                       pending_mappings: Optional[Dict[str, Dict[str, Any]]] = None,
                       scalar_mappings: Optional[Dict[str, Dict[int, str]]] = None,
                       lift_cl_asserts: bool = True) -> Tuple[Dict[str, Any], List[Any], List[Any]]:
    """Translate the CL model's effective transition to Z3.

    The CL model's effective transition per cycle is:

      1. CalleeIfcCL methods (Layer 1): Set _pending_* from current inputs
         Constraint: M(callee) < U(update_once) — callee runs before update_once

      2. @update_once (Layer 4): Process _pending_* → write _next_*
         Constraint: U(update_ff) < U(update_once) — update_ff commits BEFORE
                                                     update_once overwrites _next_*

      3. @update_ff (Layer 5): Commit _next_* → state_* (or reset)

    The execution order (from constraints) is:
      @update_ff (commit previous cycle's _next_*) → @update_once (produce this
      cycle's _next_*) → CalleeIfcCL (set _pending_* for next cycle)

    For Z3, the effective one-cycle transition is:
      state + pending → update_once → _next_* → update_ff → state'

    This function composes both layers:
      1. Run update_once on (state, pending) → produces _next_* values
      2. Run update_ff on _next_* → produces state' (final next state)

    The _next_* variables are intermediates — they connect update_once output
    to update_ff input. In the Z3 encoding, _next_entries maps to the same
    flat vars as entries (since _next_* is a copy of state_* that gets
    modified by update_once and then committed by update_ff).

    Returns:
        (next_state, cl_asserts_antecedents, cl_asserts_goals) where:
          - next_state: dict of state_name → Z3 next-state expression
          - cl_asserts_antecedents: list of (ast.Assert, z3_bool) for asserts
            in @update_once/callee contexts — assumed true of current state
            (ADR-0007).  Empty list when lift_cl_asserts=False.
          - cl_asserts_goals: list of (ast.Assert, z3_bool) for asserts in
            @update_ff context — verified true of next state (ADR-0007).
            Empty list when lift_cl_asserts=False.
    """
    if analysis.update_ff_ast is None:
        raise ValueError("No @update_ff block found in CL model")

    config = dict(analysis.config_params)

    # Recompute derived config values that depend on overridden params.
    # The CL analyzer evaluates these with the original (possibly None)
    # parameter values; after the FV config overrides them we must
    # recompute derived values so the translator sees concrete numbers.
    _cfg_depth = config.get("cfg_depth", 0)
    _cfg_num_threads = config.get("cfg_num_threads", 1)
    _cfg_max_allocs = config.get("cfg_max_allocs_per_cycle", 1)
    _cfg_max_releases = config.get("cfg_max_releases_per_cycle", 1)
    _cfg_max_pops = config.get("cfg_max_pops_per_cycle", 1)
    _cfg_max_writes = config.get("cfg_max_write_entries_per_cycle", 1)
    if config.get("_cfg_max_next_data_upd") is None:
        config["_cfg_max_next_data_upd"] = (
            _cfg_depth * _cfg_num_threads
            + _cfg_max_writes
            + _cfg_max_allocs
            + _cfg_max_releases
            + _cfg_max_pops
        )
    # Copy overridden cfg_* values to their _cfg_* counterparts (set in
    # construct via s._cfg_xxx = cfg_xxx).  The analyzer records these
    # with the original None values; the FV config provides concrete
    # numbers only for the bare cfg_* keys.
    for _key in list(config.keys()):
        if _key.startswith("_cfg_") and config[_key] is None:
            _bare = _key[1:]  # strip leading underscore
            if _bare in config and config[_bare] is not None:
                config[_key] = config[_bare]

    # Derive entry fields from analysis (extracted from _make_entry or dataclass)
    entry_fields = analysis.entry_fields or [
        "valid", "tag", "target", "branch_type", "is_call",
        "is_return", "is_indirect", "is_uncond", "inst_size",
    ]

    cfg_assoc = config.get("cfg_assoc") or config.get("_cfg_assoc") or 2
    cfg_num_entries = config.get("cfg_num_entries") or 4
    cfg_num_sets = (config.get("cfg_num_sets") or config.get("_cfg_num_sets")
                    or (cfg_num_entries // cfg_assoc))

    # Use caller-provided array_specs (from FV config) or build from analysis
    if array_specs:
        spec_dict = dict(array_specs)
    else:
        spec_dict = {
            "entries": (cfg_num_sets, cfg_assoc, entry_fields),
            "_next_entries": (cfg_num_sets, cfg_assoc, entry_fields),
            "lru": (cfg_num_sets, cfg_assoc, ["way"]),
            "_next_lru": (cfg_num_sets, cfg_assoc, ["way"]),
        }

    # Ensure _next_* variants mirror their committed counterparts
    if "entries" in spec_dict and "_next_entries" not in spec_dict:
        spec_dict["_next_entries"] = spec_dict["entries"]
    if "lru" in spec_dict and "_next_lru" not in spec_dict:
        spec_dict["_next_lru"] = spec_dict["lru"]

    import os
    dbg = os.environ.get("DEBUG_RTL_FV")
    visitor = CLToZ3Visitor(
        state_vars, input_vars, config,
        helper_asts=analysis.helper_asts,
        array_specs=spec_dict,
        field_widths=field_widths,
        pending_mappings=pending_mappings or {},
        scalar_mappings=scalar_mappings or {},
        lift_cl_asserts=lift_cl_asserts,
    )
    if dbg:
        print("  [CL translate] visitor created")

    # Storage-manager models: precompute pending alloc/push_back/insert indices
    # from the free list, replicating what the CL callee methods do.
    visitor._precompute_storage_manager_indices()
    if dbg:
        print("  [CL translate] precompute done")

    # ============================================================
    # Phase 1: Translate @update_once → compute _next_* from state + pending
    # Context: "update_once" — asserts here are state invariants (antecedents)
    # ============================================================
    visitor._current_context = "update_once"
    if analysis.update_once_asts:
        if dbg:
            print(f"  [CL translate] Phase 1: {len(analysis.update_once_asts)} update_once block(s)")
        for once_ast in analysis.update_once_asts:
            if dbg:
                print(f"    visiting {once_ast.name}...")
            body = visitor._eliminate_returns(once_ast.body)
            if dbg:
                print(f"    eliminated returns, {len(body)} stmt(s)")
            for i, stmt in enumerate(body):
                if dbg:
                    print(f"    stmt {i}: {type(stmt).__name__}")
                visitor.visit(stmt)
        if dbg:
            print("  [CL translate] Phase 1 done")

    next_values = dict(visitor.next_state)

    # ============================================================
    # Phase 2: Translate @update_ff → commit _next_* → state'
    # Context: "update_ff" — asserts here are transition post-conditions (goals)
    # ============================================================
    visitor._current_context = "update_ff"
    if dbg:
        print("  [CL translate] Phase 2: update_ff")
    update_ff_body = visitor._eliminate_returns(analysis.update_ff_ast.body)
    # Strip the reset branch: equivalence verification only checks the
    # non-reset state transition.  Reset behavior is verified separately
    # by checking that both models reset to the same known values.
    update_ff_body = _strip_reset_branch(update_ff_body)
    if dbg:
        print(f"    eliminated returns, {len(update_ff_body)} stmt(s)")
    for i, stmt in enumerate(update_ff_body):
        if dbg:
            print(f"    stmt {i}: {type(stmt).__name__}")
        visitor.visit(stmt)
    if dbg:
        print("  [CL translate] Phase 2 done")

    return (
        visitor.next_state,
        visitor.cl_asserts_antecedents,
        visitor.cl_asserts_goals,
    )


def _strip_reset_branch(stmts: List[ast.stmt]) -> List[ast.stmt]:
    """Remove the ``if s.reset:`` branch from an @update_ff body.

    Formal equivalence verification checks the one-step state transition
    under normal (non-reset) operation.  The reset branch initializes
    state to known constants and is verified separately (both models must
    reset to the same values).  Including the reset branch in the Z3
    translation is both unnecessary and problematic — reset code often
    uses patterns (local list construction, subscript assignment to
    temporaries) that the translator does not support.

    Recognises the common CL pattern::

        @update_ff
        def up():
            if s.reset:
                # ... reset logic ...
                return
            # ... commit logic ...

    After ``_eliminate_returns`` this becomes ``if s.reset: ... else: ...``.
    This function replaces such a top-level ``if`` with its ``else`` body.
    If the ``if`` has no ``else``, it is dropped entirely (the reset
    branch produces no next-state values that we care about).

    Only top-level ``if s.reset`` statements are stripped; nested reset
    checks (if any) are left untouched.
    """
    result = []
    for stmt in stmts:
        if isinstance(stmt, ast.If) and _is_reset_test(stmt.test):
            # Replace the if with its else-branch (the commit logic)
            if stmt.orelse:
                result.extend(stmt.orelse)
            # If no else, the entire if is dropped (reset-only)
        else:
            result.append(stmt)
    return result


def _is_reset_test(node: ast.expr) -> bool:
    """Return True if *node* is ``s.reset`` (the common reset guard)."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "s"
        and node.attr == "reset"
    )


# ============================================================
# Public API
# ============================================================

def analyze_and_translate_cl(model_class):
    """Full pipeline: analyze CL model and generate Z3 transition function.

    Returns:
        (schema, state_vars, input_vars, next_state_func, reset_state)
    """
    analysis = analyze_cl_model(model_class)
    schema = build_cl_schema(analysis)

    state_vars = {}
    for f in schema.state_fields:
        if f.is_bool:
            state_vars[f.name] = Bool(f"cl_{f.name}")
        else:
            state_vars[f.name] = BitVec(f"cl_{f.name}", f.width)

    input_vars = {}
    for f in schema.input_fields:
        if f.is_bool:
            input_vars[f.name] = Bool(f"cl_{f.name}")
        else:
            input_vars[f.name] = BitVec(f"cl_{f.name}", f.width)

    # Translate @update_ff to Z3
    try:
        # translate_cl_to_z3 now returns (next_state, antecedents, goals);
        # this convenience wrapper discards the lifted asserts (callers
        # who need them should call translate_cl_to_z3 directly).
        next_state, _, _ = translate_cl_to_z3(analysis, state_vars, input_vars)
    except NotImplementedError as e:
        print(f"Warning: CL→Z3 translation incomplete: {e}", file=sys.stderr)
        print("Falling back to manual transition function.", file=sys.stderr)
        next_state = None

    reset_state = {}
    for f in schema.state_fields:
        if f.is_bool:
            reset_state[f.name] = BoolVal(False)
        else:
            reset_state[f.name] = BitVecVal(0, f.width)

    return schema, state_vars, input_vars, next_state, reset_state


# ============================================================
# CL rdy() → Z3 translation (for handshake equivalence)
# ============================================================

def translate_cl_rdy_to_z3(
    analysis: CLAnalysis,
    rdy_ast: ast.FunctionDef,
    cl_state: Dict[str, Any],
    cl_inputs: Dict[str, Any],
    pending_mappings: Optional[Dict[str, Dict[str, Any]]] = None,
    array_specs: Optional[Dict[str, Tuple[int, int, List[str]]]] = None,
    field_widths: Optional[Dict[str, int]] = None,
    scalar_mappings: Optional[Dict[str, Dict[int, str]]] = None,
) -> Any:
    """Translate a CL model's rdy() function to a Z3 boolean expression.

    The rdy() function is a pure Python function that returns True/False
    based on the current state (typically checking if a pending_* slot
    is available). This function reuses the CLToZ3Visitor to translate
    the rdy body to Z3.

    Args:
        analysis: CLAnalysis from analyze_cl_model
        rdy_ast: AST of the rdy function
        cl_state: Z3 state variables (pre-state)
        cl_inputs: Z3 input variables
        pending_mappings: pending variable → input mappings from FVConfig
        array_specs: array specifications
        field_widths: field width specifications
        scalar_mappings: array → scalar mappings for degenerate cases

    Returns:
        Z3 boolean expression representing the rdy condition
    """
    visitor = CLToZ3Visitor(
        cl_state, cl_inputs, analysis.config_params,
        helper_asts=analysis.helper_asts,
        array_specs=array_specs or {},
        field_widths=field_widths or {},
        pending_mappings=pending_mappings or {},
        scalar_mappings=scalar_mappings or {},
    )

    # The rdy function is a simple function that returns a boolean.
    # We visit its body and extract the return expression.
    body = rdy_ast.body

    # Handle simple: return <expr>
    for stmt in body:
        if isinstance(stmt, ast.Return):
            return visitor._resolve_expr(stmt.value)

    # Handle if/else return patterns:
    #   def rdy():
    #       if cond: return True
    #       else: return False
    # → z3.If(cond, True, False)
    for stmt in body:
        if isinstance(stmt, ast.If):
            # Walk the if body to find returns
            then_expr = None
            else_expr = None
            for inner in stmt.body:
                if isinstance(inner, ast.Return):
                    then_expr = visitor._resolve_expr(inner.value)
            for inner in stmt.orelse:
                if isinstance(inner, ast.Return):
                    else_expr = visitor._resolve_expr(inner.value)
            if then_expr is not None and else_expr is not None:
                cond = visitor._resolve_expr(stmt.test)
                return If(cond, then_expr, else_expr)
            elif then_expr is not None:
                cond = visitor._resolve_expr(stmt.test)
                return If(cond, then_expr, BoolVal(False))

    # If no return found, default to always ready
    return BoolVal(True)


# ============================================================
# CL method body → Z3 return expression (for output equivalence)
# ============================================================

def _extract_return_expr_from_stmts(
    visitor: "CLToZ3Visitor",
    stmts: List[ast.stmt],
    fallback: Any,
) -> Any:
    """Walk a list of statements and extract the return expression.

    Handles if/else branches with returns by merging via Z3 ``If()``.
    Local variable assignments, expression statements, and other side
    effects are visited (so that local vars land in ``visitor.config``
    and helper calls are inlined) before the return is reached.

    Args:
        visitor: the CLToZ3Visitor instance (mutated — local vars are
            stored in ``visitor.config``).
        stmts: the statement list to walk.
        fallback: the Z3 value to return if no ``return`` statement is
            found (e.g., ``BoolVal(True)`` for rdy, ``None`` for void
            methods).

    Returns:
        A Z3 expression (or dict/scalar for dataclass returns) representing
        the method's return value, or ``fallback`` if none found.
    """
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        # Visit the statement to execute side effects (local var assigns,
        # helper inlining, etc.).  We must NOT visit Return directly —
        # _eliminate_returns should have removed top-level returns, but
        # nested returns inside if-bodies may still be present.
        if isinstance(stmt, ast.Return):
            return visitor._resolve_expr(stmt.value) if stmt.value is not None else fallback

        if isinstance(stmt, ast.If):
            # Visit the if-body (recursively) to find a return, then visit
            # the else-body to find the else-branch return.  Merge with
            # If(cond, then_expr, else_expr).  If only one branch returns,
            # the other branch falls through to subsequent statements.
            cond = visitor._resolve_expr(stmt.test)
            # Save state/config to isolate branch side effects.
            saved_state = dict(visitor.next_state)
            saved_config = dict(visitor.config)
            saved_z3_arrays = dict(visitor._z3_arrays)
            saved_authoritative = set(visitor._z3_arrays_authoritative)

            # Process if-body: find return + execute side effects.
            then_expr = _extract_return_expr_from_stmts(
                visitor, stmt.body, None)

            # Snapshot if-branch state for potential fall-through merging.
            if_config = dict(visitor.config)
            if_next_state = dict(visitor.next_state)
            if_z3_arrays = dict(visitor._z3_arrays)
            if_authoritative = set(visitor._z3_arrays_authoritative)

            # Restore for else branch.
            visitor.next_state = dict(saved_state)
            visitor.config = dict(saved_config)
            visitor._z3_arrays = dict(saved_z3_arrays)
            visitor._z3_arrays_authoritative = set(saved_authoritative)

            # Process else-body.  If the else-body has a return, else_expr
            # captures it.  If not, else_expr is None and we fall through.
            else_expr = _extract_return_expr_from_stmts(
                visitor, stmt.orelse, None)

            if then_expr is None and else_expr is None:
                # Neither branch returns — visit the if normally so side
                # effects (local var assignments) propagate, then continue
                # with subsequent statements.
                visitor.next_state = dict(saved_state)
                visitor.config = dict(saved_config)
                visitor._z3_arrays = dict(saved_z3_arrays)
                visitor._z3_arrays_authoritative = set(saved_authoritative)
                visitor.visit(stmt)
                i += 1
                continue

            if then_expr is not None and else_expr is not None:
                # Both branches return — merge with If().
                return _merge_return_values(cond, then_expr, else_expr)

            if then_expr is not None and else_expr is None:
                # If-branch returns; else falls through to subsequent code.
                # Process subsequent statements under the else-branch state
                # (already restored above) to get the else return value.
                remaining = stmts[i + 1:]
                else_expr = _extract_return_expr_from_stmts(
                    visitor, remaining, None)
                if else_expr is None:
                    else_expr = fallback
                return _merge_return_values(cond, then_expr, else_expr)

            # then_expr is None and else_expr is not None:
            # Else-branch returns; if-branch falls through to subsequent code.
            # Restore if-branch state and process subsequent statements.
            visitor.next_state = dict(if_next_state)
            visitor.config = dict(if_config)
            visitor._z3_arrays = dict(if_z3_arrays)
            visitor._z3_arrays_authoritative = set(if_authoritative)
            remaining = stmts[i + 1:]
            then_expr = _extract_return_expr_from_stmts(
                visitor, remaining, None)
            if then_expr is None:
                then_expr = fallback
            return _merge_return_values(cond, then_expr, else_expr)

        # Not a Return or If — visit normally (executes side effects like
        # local var assignments) and continue.
        visitor.visit(stmt)
        i += 1
    return fallback


def _merge_return_values(cond: Any, then_expr: Any, else_expr: Any) -> Any:
    """Merge two return values from if/else branches via Z3 If().

    Handles scalars (BitVec/Bool/int) and dicts (dataclass returns).
    """
    # Dict-typed returns (dataclass): merge field-by-field.
    if isinstance(then_expr, dict) and isinstance(else_expr, dict):
        result = {}
        all_keys = set(then_expr.keys()) | set(else_expr.keys())
        for k in all_keys:
            tv = then_expr.get(k)
            ev = else_expr.get(k)
            if tv is None:
                result[k] = ev
            elif ev is None:
                result[k] = tv
            else:
                result[k] = _merge_return_values(cond, tv, ev)
        return result

    # Scalar returns.
    # Coerce Python ints/bools to Z3 values so If() succeeds.
    if isinstance(then_expr, bool):
        then_expr = BoolVal(then_expr)
    if isinstance(else_expr, bool):
        else_expr = BoolVal(else_expr)
    if isinstance(then_expr, int) and not isinstance(then_expr, bool):
        # Infer width from else_expr if it's a BitVec.
        if hasattr(else_expr, "sort") and else_expr.sort().name() == "bv":
            then_expr = BitVecVal(then_expr, else_expr.sort().size())
        else:
            then_expr = BitVecVal(then_expr, max(8, then_expr.bit_length() + 1))
    if isinstance(else_expr, int) and not isinstance(else_expr, bool):
        if hasattr(then_expr, "sort") and then_expr.sort().name() == "bv":
            else_expr = BitVecVal(else_expr, then_expr.sort().size())
        else:
            else_expr = BitVecVal(else_expr, max(8, else_expr.bit_length() + 1))

    try:
        return If(cond, then_expr, else_expr)
    except Exception:
        # If If() fails (e.g., incompatible sorts), prefer the then-expr.
        return then_expr


def translate_cl_method_to_z3(
    analysis: "CLAnalysis",
    method_ast: ast.FunctionDef,
    cl_state: Dict[str, Any],
    cl_inputs: Dict[str, Any],
    pending_mappings: Optional[Dict[str, Dict[str, Any]]] = None,
    array_specs: Optional[Dict[str, Tuple[int, int, List[str]]]] = None,
    field_widths: Optional[Dict[str, int]] = None,
    scalar_mappings: Optional[Dict[str, Dict[int, str]]] = None,
    method_args: Optional[Dict[str, Any]] = None,
) -> Any:
    """Translate a CL CalleeIfcCL method body to a Z3 return expression.

    Generalizes ``translate_cl_rdy_to_z3`` to handle full method bodies:
    local variables, helper calls (s._index, s._find_way), multi-branch
    returns, and dataclass constructors (BTBAccessResp, ...).  Used by
    the output equivalence proof to extract the CL-side return value.

    Side effects on ``_pending_*`` variables are ignored — they affect
    next-state, not the return value, and are not part of the output
    equivalence obligation.

    Args:
        analysis: CLAnalysis from ``analyze_cl_model``.
        method_ast: AST of the method (e.g., ``_access``).
        cl_state: Z3 state variables (pre-state).
        cl_inputs: Z3 input variables.
        pending_mappings: pending variable → input mappings from FVConfig.
        array_specs: array specifications.
        field_widths: field width specifications.
        scalar_mappings: array → scalar mappings for degenerate cases.
        method_args: Optional mapping of method parameter name → Z3 expr
            for methods that take runtime arguments (e.g., ``get_by_index(idx)``).
            The parameter names are injected into ``visitor.config`` so
            that references to the parameter inside the body resolve.

    Returns:
        The Z3 expression (or dict for dataclass returns) representing
        the method's return value, or ``None`` if the method has no
        return statement (void method).
    """
    visitor = CLToZ3Visitor(
        cl_state, cl_inputs, analysis.config_params,
        helper_asts=analysis.helper_asts,
        array_specs=array_specs or {},
        field_widths=field_widths or {},
        pending_mappings=pending_mappings or {},
        scalar_mappings=scalar_mappings or {},
    )
    # Mark that we're translating a method body (not an @update block) so
    # visit_Assign skips writes to _pending_* side-effect variables.
    visitor._translating_method = True

    # Inject method parameters (e.g., idx for get_by_index(idx)) into the
    # visitor's config so references resolve to the provided Z3 exprs.
    if method_args:
        for arg_name, arg_val in method_args.items():
            visitor.config[arg_name] = arg_val

    # Do NOT call _eliminate_returns here — it removes return statements
    # from if-bodies (correct for @update_ff control flow, but wrong for
    # method bodies where returns carry values).  Instead, rely on
    # _extract_return_expr_from_stmts to handle returns inline with
    # proper If() merging.
    return _extract_return_expr_from_stmts(visitor, method_ast.body, None)
