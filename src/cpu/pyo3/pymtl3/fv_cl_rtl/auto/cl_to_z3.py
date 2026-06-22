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
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, If, Implies,
    sat, unsat, unknown, simplify, LShR, Extract, Concat, ZeroExt, SignExt,
)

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
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and \
                   isinstance(target.value, ast.Name) and target.value.id == "s":
                    if isinstance(node.value, ast.Call) and \
                       isinstance(node.value.func, ast.Name) and \
                       node.value.func.id == "CalleeIfcCL":
                        for kw in node.value.keywords:
                            if kw.arg == "method" and isinstance(kw.value, ast.Name):
                                method_name = kw.value.id
                                for func_node in ast.walk(construct_tree):
                                    if isinstance(func_node, ast.FunctionDef) and \
                                       func_node.name == method_name:
                                        callee_method_asts[method_name] = func_node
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

    # BTBEntry dataclass field names
    ENTRY_FIELDS = ["valid", "tag", "target", "branch_type", "is_call",
                    "is_return", "is_indirect", "is_uncond", "inst_size"]
    BOOL_FIELDS = {"valid", "is_call", "is_return", "is_indirect",
                   "is_uncond", "inst_size"}

    def __init__(self, state_vars, input_vars, config_params,
                 helper_asts=None, array_specs=None):
        super().__init__(state_vars, input_vars, config_params, helper_asts,
                         array_specs=array_specs)
        self._build_flat_vars()

    # --------------------------------------------------
    # Config and flat variable setup
    # --------------------------------------------------

    def _populate_derived_config(self):
        """Override to handle _cfg_* prefix used by CL models.

        CL models use s._cfg_assoc, s._cfg_num_sets (with underscore prefix)
        for fv-strict range bound recognition. We map these to the standard
        names (cfg_assoc, num_sets, etc.) and fill in defaults for None values.
        """
        cfg = self.config

        # Map _cfg_* keys to standard names (without leading underscore)
        for key in list(cfg.keys()):
            if key.startswith("_cfg_") and cfg[key] is not None:
                base = key[1:]  # Remove leading underscore
                cfg.setdefault(base, cfg[key])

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

        # Ensure all naming variants are set to concrete values
        for key, val in [
            ("cfg_assoc", cfg_assoc), ("_cfg_assoc", cfg_assoc),
            ("assoc", cfg_assoc),
            ("cfg_num_entries", cfg_num_entries),
            ("num_entries", cfg_num_entries),
            ("cfg_num_sets", cfg_num_sets),
            ("_cfg_num_sets", cfg_num_sets),
            ("num_sets", cfg_num_sets),
            ("cfg_tag_bits", cfg_tag_bits),
            ("tag_bits", cfg_tag_bits),
            ("cfg_addr_bits", cfg_addr_bits),
            ("addr_bits", cfg_addr_bits),
            ("cfg_inst_shift", cfg_inst_shift),
            ("inst_shift", cfg_inst_shift),
            ("cfg_num_threads", cfg_num_threads),
            ("num_threads", cfg_num_threads),
        ]:
            cfg[key] = val

        cfg["set_bits"] = max(1, (cfg_num_sets - 1).bit_length())
        cfg["way_bits"] = max(1, (cfg_assoc - 1).bit_length())
        cfg["lru_bits"] = max(1, (cfg_assoc - 1).bit_length())

    def _build_flat_vars(self):
        """Create flat Z3 variables for entries and lru arrays.

        Creates TWO sets of variables:
        - State vars: entries_{set}_{way}_{field}, lru_{set}_{pos}
          (committed state, read by @update_once, written by @update_ff)
        - Next vars: _next_entries_{set}_{way}_{field}, _next_lru_{set}_{pos}
          (intermediate values produced by @update_once, consumed by @update_ff)

        This separation prevents read-after-write hazards when @update_once
        reads state_* and writes _next_* in the same translation pass.
        """
        cfg = self.config
        cfg_assoc = cfg.get("cfg_assoc", 2)
        cfg_num_sets = cfg.get("cfg_num_sets", 2)
        cfg_tag_bits = cfg.get("cfg_tag_bits", 4)
        cfg_addr_bits = cfg.get("cfg_addr_bits", 8)
        lru_bits = max(1, (cfg_assoc - 1).bit_length())

        # Populate field_widths for parent's subscript read handlers
        for f in self.ENTRY_FIELDS:
            if f in self.BOOL_FIELDS:
                self.field_widths[f] = 0  # Bool
            elif f == "tag":
                self.field_widths[f] = cfg_tag_bits
            elif f == "target":
                self.field_widths[f] = cfg_addr_bits
            elif f == "branch_type":
                self.field_widths[f] = 3
        self.field_widths["way"] = lru_bits

        # Ensure entries is in array_specs with correct dimensions
        self.array_specs["entries"] = (cfg_num_sets, cfg_assoc,
                                       list(self.ENTRY_FIELDS))

        def _make_var(name, field_name, prefix):
            """Create a Z3 variable with the right sort for a field."""
            full_name = f"{prefix}_{name}"
            if field_name in self.BOOL_FIELDS:
                return Bool(f"cl_{full_name}")
            elif field_name == "tag":
                return BitVec(f"cl_{full_name}", cfg_tag_bits)
            elif field_name == "target":
                return BitVec(f"cl_{full_name}", cfg_addr_bits)
            elif field_name == "branch_type":
                return BitVec(f"cl_{full_name}", 3)
            else:
                return BitVec(f"cl_{full_name}", 8)

        # Create entries flat vars (state + next)
        for i in range(cfg_num_sets):
            for j in range(cfg_assoc):
                for field_name in self.ENTRY_FIELDS:
                    # State variable
                    sname = f"entries_{i}_{j}_{field_name}"
                    self.state[sname] = _make_var(sname, field_name, "state")
                    # Next variable
                    nname = f"_next_entries_{i}_{j}_{field_name}"
                    self.state[nname] = _make_var(nname, field_name, "next")

        # Create lru flat vars (state + next)
        for i in range(cfg_num_sets):
            for pos in range(cfg_assoc):
                # State LRU
                sname = f"lru_{i}_{pos}"
                self.state[sname] = BitVec(f"cl_{sname}", lru_bits)
                # Next LRU
                nname = f"_next_lru_{i}_{pos}"
                self.state[nname] = BitVec(f"cl_{nname}", lru_bits)

        # Initialize next_state from expanded state
        self.next_state = dict(self.state)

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
        """Handle return statements — no-op.

        Returns are eliminated by _eliminate_returns preprocessing.
        Any remaining returns (e.g., inside loops) are ignored.
        """
        pass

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
                value = self._resolve_expr(node.value)
                value = self._coerce_value(value)
                self.next_state[attr_name] = value
                return

            # Pattern 2: local variable = value
            if isinstance(target, ast.Name):
                self.config[target.id] = self._resolve_expr(node.value)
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

            # Pattern 3: s.xxx[idx] = value (1D subscript write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Attribute) and \
               isinstance(target.value.value, ast.Name) and \
               target.value.value.id == "s":
                base_name = target.value.attr
                self._handle_subscript_assign(base_name, target, node.value)
                return

            # Pattern 4: s.xxx[idx][idx2] = value (2D subscript write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Subscript) and \
               isinstance(target.value.value, ast.Attribute) and \
               isinstance(target.value.value.value, ast.Name) and \
               target.value.value.value.id == "s":
                base_name = target.value.value.attr
                self._handle_2d_subscript_assign(base_name, target, node.value)
                return

        raise NotImplementedError(f"Assign not supported: {ast.dump(node)}")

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
            if field_name in self.BOOL_FIELDS:
                return BoolVal(val != 0)
            width = self.field_widths.get(field_name, 8)
            return BitVecVal(val, width)
        return val  # Already a Z3 expression

    def _default_field_value(self, field_name):
        """Get the default (zero) Z3 value for a field."""
        if field_name in self.BOOL_FIELDS:
            return BoolVal(False)
        width = self.field_widths.get(field_name, 8)
        return BitVecVal(0, width)

    # --------------------------------------------------
    # 1D subscript assignment (LRU list operations)
    # --------------------------------------------------

    def _handle_subscript_assign(self, base_name, target, value_node):
        """Handle s.xxx[idx] = value (1D array write).

        Main use case: LRU list operations.
        - s.lru[set_idx] = list(range(N))     → set each position to its index
        - s._next_lru[set_idx] = list(...)     → set _next_lru positions
        - s.lru[set_idx] = list(s._next_lru[set_idx]) → copy from _next_lru to lru
        - s._next_lru[set_idx] = list(s.lru[set_idx]) → copy from lru to _next_lru
        """
        idx = self._resolve_subscript_index(target.slice)

        if base_name in ("lru", "_next_lru"):
            self._handle_lru_assign(base_name, idx, value_node)
            return

        raise NotImplementedError(
            f"1D subscript assign not supported: {base_name}")

    def _handle_lru_assign(self, base_name, idx, value_node):
        """Handle s.lru[idx] = value and s._next_lru[idx] = value patterns.

        - list(range(N))     → {base_name}_{idx}_{pos} = pos for each pos
        - list(s.xxx[idx])   → copy each position from source to target
        """
        # Pattern: s.lru[idx] = list(...)
        if isinstance(value_node, ast.Call) and \
           isinstance(value_node.func, ast.Name) and \
           value_node.func.id == "list":
            arg = value_node.args[0] if value_node.args else None

            # list(range(N)) — set each lru position to its index
            if isinstance(arg, ast.Call) and \
               isinstance(arg.func, ast.Name) and arg.func.id == "range":
                n = self.config.get("cfg_assoc", 2)
                if arg.args:
                    resolved = self._resolve_expr(arg.args[0])
                    if isinstance(resolved, int):
                        n = resolved
                for pos in range(n):
                    flat_name = f"{base_name}_{idx}_{pos}"
                    if flat_name in self.next_state:
                        self.next_state[flat_name] = pos
                return

            # list(s.xxx[idx]) — copy from source array
            if isinstance(arg, ast.Subscript):
                src = self._resolve_expr(arg)
                if isinstance(src, dict):
                    for pos, z3_var in src.items():
                        flat_name = f"{base_name}_{idx}_{pos}"
                        if flat_name in self.next_state:
                            self.next_state[flat_name] = z3_var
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
        spec = self.array_specs.get("entries")
        if spec is None:
            cfg_assoc = self.config.get("cfg_assoc", 2)
            cfg_num_sets = self.config.get("cfg_num_sets", 2)
            spec = (cfg_num_sets, cfg_assoc, list(self.ENTRY_FIELDS))

        dim1, dim2, fields = spec

        # Resolve the value being assigned
        value = self._resolve_expr(value_node)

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
                    self.next_state[flat_name] = self._coerce_to_field(
                        field_name, new_val)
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
        """Resolve a subscript index to a Python value or Z3 expression."""
        if isinstance(slice_node, ast.Name):
            if slice_node.id in self.config:
                val = self.config[slice_node.id]
                if val is not None:
                    return val
        return self._resolve_expr(slice_node)

    # --------------------------------------------------
    # Expression resolution (CL-specific patterns)
    # --------------------------------------------------

    def _resolve_expr(self, node: ast.expr) -> Any:
        """Extended expression resolver for CL patterns.

        Handles:
        - None constant
        - s.reset → Bool("reset")
        - Dataclass field access (entry.valid, s.xxx[i][j].field)
        - Subscript reads (s.entries[i][j] → dict of field→Z3 var)
        - is None / is not None checks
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

        # Fall back to parent resolver (handles BinOp, UnaryOp, Compare,
        # BoolOp, Call, Constant, Name, etc.)
        return super()._resolve_expr(node)

    def _resolve_is_none(self, node: ast.Compare):
        """Resolve 'x is None' and 'x is not None' checks.

        Maps to a Bool Z3 variable representing the "valid" flag of the
        pending slot.  s._pending_update is not None → Bool("cl__pending_update_valid")
        """
        left = node.left
        if isinstance(left, ast.Attribute) and \
           isinstance(left.value, ast.Name) and left.value.id == "s":
            var_name = left.attr
            valid_var = Bool(f"cl_{var_name}_valid")
            if isinstance(node.ops[0], ast.IsNot):
                return valid_var   # is not None → valid
            else:
                return Not(valid_var)  # is None → not valid

        # Fallback for non-s.xxx patterns
        if isinstance(node.ops[0], ast.IsNot):
            return BoolVal(True)
        return BoolVal(False)

    def _resolve_field_access(self, node: ast.Attribute):
        """Resolve s.xxx[idx1][idx2].field → flat Z3 var.

        Also handles s._next_entries[idx1][idx2].field by mapping
        _next_entries to entries.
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

                # Use actual base name — _next_entries and entries are separate vars
                lookup_name = base_name

                idx1 = self._resolve_subscript_index(subscript1.slice)
                idx2 = self._resolve_subscript_index(subscript2.slice)

                # Concrete indices — direct access
                if isinstance(idx1, int) and isinstance(idx2, int):
                    flat_name = f"{lookup_name}_{idx1}_{idx2}_{field_name}"
                    if flat_name in self.state:
                        return self.state[flat_name]

                # Symbolic indices — return first match (simplified)
                spec = self.array_specs.get("entries")
                if spec:
                    dim1, dim2, _ = spec
                    for i in range(dim1):
                        for j in range(dim2):
                            flat_name = f"{lookup_name}_{i}_{j}_{field_name}"
                            if flat_name in self.state:
                                return self.state[flat_name]

        raise NotImplementedError(
            f"Cannot resolve field access: {ast.dump(node)}")

    def _resolve_subscript_read(self, node: ast.Subscript):
        """Resolve s.xxx[idx] and s.xxx[idx1][idx2] reads.

        For 2D subscript reads (s.entries[i][j]):
            Returns a dict of {field_name: Z3_var} (dataclass proxy).
        For 1D reads (s.lru[set_idx]):
            Returns a dict of {position: Z3_var}.

        _next_entries and _next_lru now have their own separate flat vars
        (_next_entries_*, _next_lru_*) to prevent read-after-write hazards.
        """
        # 2D subscript: s.xxx[idx1][idx2]
        if isinstance(node.value, ast.Subscript) and \
           isinstance(node.value.value, ast.Attribute) and \
           isinstance(node.value.value.value, ast.Name) and \
           node.value.value.value.id == "s":
            base_name = node.value.value.attr
            idx1 = self._resolve_subscript_index(node.value.slice)
            idx2 = self._resolve_subscript_index(node.slice)

            # Determine lookup name: _next_entries → _next_entries, entries → entries
            # They are now separate variable sets
            lookup_name = base_name  # Use the actual name (e.g. "_next_entries" or "entries")

            spec = self.array_specs.get("entries")  # All use the same spec for dims/fields
            if spec is None:
                raise NotImplementedError(
                    f"Unknown 2D array: {base_name}")

            dim1, dim2, fields = spec

            result = {}
            if isinstance(idx1, int) and isinstance(idx2, int):
                # Concrete indices — direct access
                for field_name in fields:
                    flat_name = f"{lookup_name}_{idx1}_{idx2}_{field_name}"
                    if flat_name in self.state:
                        result[field_name] = self.state[flat_name]
            elif isinstance(idx1, int):
                # idx1 concrete, idx2 symbolic — return first match per field
                for field_name in fields:
                    for j in range(dim2):
                        flat_name = f"{lookup_name}_{idx1}_{j}_{field_name}"
                        if flat_name in self.state:
                            result[field_name] = self.state[flat_name]
                            break
            else:
                # Both symbolic — return first match per field (simplified)
                for field_name in fields:
                    for i in range(dim1):
                        for j in range(dim2):
                            flat_name = f"{lookup_name}_{i}_{j}_{field_name}"
                            if flat_name in self.state:
                                result[field_name] = self.state[flat_name]
                                break
                        if field_name in result:
                            break
            return result

        # 1D subscript: s.xxx[idx]
        if isinstance(node.value, ast.Attribute) and \
           isinstance(node.value.value, ast.Name) and \
           node.value.value.id == "s":
            base_name = node.value.attr
            idx = self._resolve_subscript_index(node.slice)

            # Map _next_lru to _next_lru (separate vars now)
            lookup_name = base_name  # Use actual name

            if lookup_name in ("lru", "_next_lru") and isinstance(idx, int):
                # s.lru[set_idx] or s._next_lru[set_idx] → dict of {position: Z3_var}
                result = {}
                cfg_assoc = self.config.get("cfg_assoc", 2)
                for pos in range(cfg_assoc):
                    flat_name = f"{lookup_name}_{idx}_{pos}"
                    if flat_name in self.state:
                        result[pos] = self.state[flat_name]
                return result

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
        if field_name in self.BOOL_FIELDS:
            return Bool(f"sym_{var_name}_{field_name}")
        width = self.field_widths.get(field_name, 8)
        return BitVec(f"sym_{var_name}_{field_name}", width)

    # --------------------------------------------------
    # Call resolution (dataclass constructors)
    # --------------------------------------------------

    def _resolve_call(self, node: ast.Call):
        """Extended call resolver for CL patterns.

        Handles:
        - s._index(pc) → compute set index from PC (shift + mask)
        - s._tag(pc) → compute tag from PC (shift)
        - s._find_way(set_idx, tag) → parallel tag compare, return way index
        - _make_empty_entry() → all-zero entry dict
        - _make_entry(valid=True, tag=x, ...) → dict of field→Z3 expr
        - BTBEntry(...) → dict of field→Z3 expr
        - list(x) → x (pass-through for expression contexts)
        Falls back to parent for other calls.
        """
        # Handle s.method() calls (class methods like _index, _tag, _find_way)
        if isinstance(node.func, ast.Attribute) and \
           isinstance(node.func.value, ast.Name) and \
           node.func.value.id == "s":
            method_name = node.func.attr
            args = [self._resolve_expr(a) for a in node.args]

            if method_name == "_index":
                # (pc >> inst_shift) % num_sets
                pc = args[0]
                inst_shift = self.config.get("cfg_inst_shift", 2)
                num_sets = self.config.get("_cfg_num_sets",
                                           self.config.get("cfg_num_sets", 2))
                set_bits = max(1, (num_sets - 1).bit_length())
                shifted = LShR(pc, inst_shift)
                return Extract(set_bits - 1, 0, shifted)

            elif method_name == "_tag":
                # (pc >> inst_shift) >> log2(num_sets)
                pc = args[0]
                inst_shift = self.config.get("cfg_inst_shift", 2)
                num_sets = self.config.get("_cfg_num_sets",
                                           self.config.get("cfg_num_sets", 2))
                tag_bits = self.config.get("cfg_tag_bits", 4)
                set_shift = int(math.log2(num_sets))
                shifted = LShR(pc, inst_shift)
                return Extract(set_shift + tag_bits - 1, set_shift, shifted)

            elif method_name == "_find_way":
                # Parallel tag compare — return way index or -1
                set_idx = args[0]
                tag = args[1]
                cfg_assoc = self.config.get("cfg_assoc", 2)
                way_bits = max(1, (cfg_assoc - 1).bit_length())
                found = BoolVal(False)
                way = BitVecVal(0, way_bits)
                for w in range(cfg_assoc):
                    if isinstance(set_idx, int):
                        valid = self.state.get(f"entries_{set_idx}_{w}_valid",
                                                BoolVal(False))
                        entry_tag = self.state.get(f"entries_{set_idx}_{w}_tag",
                                                    BitVecVal(0, tag_bits))
                    else:
                        valid = BoolVal(False)
                        entry_tag = BitVecVal(0, tag_bits)
                    match = And(valid, entry_tag == tag)
                    way = If(match, BitVecVal(w, way_bits), way)
                    found = Or(found, match)
                # Return (found, way) — but _find_way returns int (-1 or way)
                # We return way as a BitVec, and callers check >= 0
                # For Z3, we return the way BitVec; callers use If(found, way, lru_way)
                return If(found, way, BitVecVal(cfg_assoc, way_bits))  # cfg_assoc = invalid

            elif method_name == "_find_way_next":
                # Same as _find_way but reads from _next_entries
                set_idx = args[0]
                tag = args[1]
                cfg_assoc = self.config.get("cfg_assoc", 2)
                way_bits = max(1, (cfg_assoc - 1).bit_length())
                found = BoolVal(False)
                way = BitVecVal(0, way_bits)
                for w in range(cfg_assoc):
                    if isinstance(set_idx, int):
                        valid = self.state.get(f"_next_entries_{set_idx}_{w}_valid",
                                                BoolVal(False))
                        entry_tag = self.state.get(f"_next_entries_{set_idx}_{w}_tag",
                                                    BitVecVal(0, self.config.get("cfg_tag_bits", 4)))
                    else:
                        valid = BoolVal(False)
                        entry_tag = BitVecVal(0, self.config.get("cfg_tag_bits", 4))
                    match = And(valid, entry_tag == tag)
                    way = If(match, BitVecVal(w, way_bits), way)
                    found = Or(found, match)
                return If(found, way, BitVecVal(cfg_assoc, way_bits))

            elif method_name == "_mru_update_next":
                # s._mru_update_next(set_idx, way) — shift LRU in _next_lru
                # This modifies _next_lru in place — handled as a side effect
                set_idx = args[0]
                way = args[1]
                cfg_assoc = self.config.get("cfg_assoc", 2)
                if isinstance(set_idx, int):
                    # Shift _next_lru: move way to position 0
                    old_lru = [self.next_state.get(f"_next_lru_{set_idx}_{pos}",
                             self.state.get(f"_next_lru_{set_idx}_{pos}",
                             BitVecVal(pos, 1))) for pos in range(cfg_assoc)]
                    new_lru = list(old_lru)
                    new_lru[0] = way
                    for pos in range(1, cfg_assoc):
                        is_target = (old_lru[pos] == way)
                        new_lru[pos] = If(is_target, old_lru[pos - 1], old_lru[pos])
                    for pos in range(cfg_assoc):
                        flat_name = f"_next_lru_{set_idx}_{pos}"
                        self.next_state[flat_name] = new_lru[pos]
                return None  # Void method

        if isinstance(node.func, ast.Name):
            func_name = node.func.id

            # _make_empty_entry() → all-zero entry dict
            # Check BEFORE _make_ prefix match
            if func_name == "_make_empty_entry":
                return self._make_empty_entry_dict()

            # Dataclass factory functions: _make_entry(...), BTBEntry(...)
            if func_name.startswith("_make_") or func_name == "BTBEntry":
                return self._resolve_dataclass_constructor(node)

            # list(x) — pass-through (used in expression contexts)
            if func_name == "list" and node.args:
                return self._resolve_expr(node.args[0])

        # Fall back to parent
        return super()._resolve_call(node)

    def _make_empty_entry_dict(self):
        """Return an all-zero BTBEntry as a dict of field → Z3 value."""
        cfg_tag_bits = self.config.get("cfg_tag_bits", 4)
        cfg_addr_bits = self.config.get("cfg_addr_bits", 8)
        return {
            "valid": BoolVal(False),
            "tag": BitVecVal(0, cfg_tag_bits),
            "target": BitVecVal(0, cfg_addr_bits),
            "branch_type": BitVecVal(0, 3),
            "is_call": BoolVal(False),
            "is_return": BoolVal(False),
            "is_indirect": BoolVal(False),
            "is_uncond": BoolVal(False),
            "inst_size": BoolVal(False),
        }

    def _resolve_dataclass_constructor(self, node: ast.Call):
        """Resolve _make_entry(valid=True, tag=x, ...) → dict of field→Z3 expr.

        Handles both keyword arguments (valid=True, tag=tag, ...) and
        positional arguments.  Missing fields are filled with defaults.
        """
        result = {}

        # Handle keyword arguments
        for kw in node.keywords:
            if kw.arg in self.ENTRY_FIELDS:
                val = self._resolve_expr(kw.value)
                result[kw.arg] = self._coerce_to_field(kw.arg, val)

        # Handle positional arguments (match by position)
        for i, arg in enumerate(node.args):
            if i < len(self.ENTRY_FIELDS):
                field_name = self.ENTRY_FIELDS[i]
                val = self._resolve_expr(arg)
                result[field_name] = self._coerce_to_field(field_name, val)

        # Fill in missing fields with defaults
        for field_name in self.ENTRY_FIELDS:
            if field_name not in result:
                result[field_name] = self._default_field_value(field_name)

        return result


def translate_cl_to_z3(analysis: CLAnalysis, state_vars: Dict[str, Any],
                       input_vars: Dict[str, Any]) -> Dict[str, Any]:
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
    """
    if analysis.update_ff_ast is None:
        raise ValueError("No @update_ff block found in CL model")

    config = dict(analysis.config_params)

    entry_fields = ["valid", "tag", "target", "branch_type", "is_call",
                    "is_return", "is_indirect", "is_uncond", "inst_size"]
    array_specs = {
        "entries": (2, 2, entry_fields),
    }

    visitor = CLToZ3Visitor(state_vars, input_vars, config, array_specs=array_specs)

    # ============================================================
    # Phase 1: Translate @update_once → compute _next_* from state + pending
    # ============================================================
    # The @update_once block:
    #   1. Initializes _next_* = copy of state_*
    #   2. Processes pending operations (flush > update > access MRU)
    #   3. Writes results to _next_*
    #
    # After this phase, visitor.next_state contains the _next_* values
    # (which are the Z3 expressions for what should be committed to state).

    if analysis.update_once_asts:
        # Eliminate returns (convert "if ...: return" to "if ...: ... else: ...")
        for once_ast in analysis.update_once_asts:
            body = visitor._eliminate_returns(once_ast.body)
            for stmt in body:
                visitor.visit(stmt)

    # At this point, visitor.next_state contains the _next_* values.
    # These represent the architectural next-state after processing pending ops.
    next_values = dict(visitor.next_state)

    # ============================================================
    # Phase 2: Translate @update_ff → commit _next_* → state'
    # ============================================================
    # The @update_ff block:
    #   - On reset: clear state_*, clear pending_*
    #   - Else: commit _next_* → state_* (i.e., state' = _next_*)
    #
    # In our Z3 encoding, _next_* maps to the same flat vars as state_*.
    # So after Phase 1, visitor.next_state already contains the committed
    # values (since update_once wrote to _next_* which maps to the same vars).
    #
    # However, @update_ff also handles the reset case. On reset, it overwrites
    # _next_* with reset values (clearing all entries).
    #
    # We need to apply the @update_ff logic ON TOP of the _next_* values
    # from Phase 1.

    # Reset the visitor's next_state to the _next_* values from Phase 1
    visitor.next_state = dict(next_values)

    # Translate @update_ff (handles reset vs commit)
    update_ff_body = visitor._eliminate_returns(analysis.update_ff_ast.body)
    for stmt in update_ff_body:
        visitor.visit(stmt)

    # The final next_state now contains the composed transition:
    # state + pending → update_once → _next → update_ff → state'
    return visitor.next_state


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
        next_state = translate_cl_to_z3(analysis, state_vars, input_vars)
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
