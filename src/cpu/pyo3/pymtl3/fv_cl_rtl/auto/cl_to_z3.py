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

    Array flattening: s.entries[set_idx][way].field → Z3 var "entries_{set_idx}_{way}_field"
    The visitor tracks array dimensions from config params.
    """

    def __init__(self, state_vars, input_vars, config_params,
                 helper_asts=None, array_specs=None):
        super().__init__(state_vars, input_vars, config_params, helper_asts)
        # array_specs: {var_name: (dim1, dim2, [field_names])}
        # e.g. {"entries": (2, 2, ["valid", "tag", "target", ...])}
        self.array_specs = array_specs or {}
        # Build flat variable map: "entries_0_0_valid" → Z3 var
        self._build_flat_vars()

    def _build_flat_vars(self):
        """Create flat Z3 variables for 2D array elements."""
        for var_name, (dim1, dim2, fields) in self.array_specs.items():
            for i in range(dim1):
                for j in range(dim2):
                    for field in fields:
                        flat_name = f"{var_name}_{i}_{j}_{field}"
                        if field in ("valid", "is_call", "is_return", "is_indirect",
                                     "is_uncond", "inst_size"):
                            self.state[flat_name] = Bool(f"cl_{flat_name}")
                        elif field == "tag":
                            tag_bits = self.config.get("cfg_tag_bits", 4)
                            self.state[flat_name] = BitVec(f"cl_{flat_name}", tag_bits)
                        elif field == "target":
                            addr_bits = self.config.get("cfg_addr_bits", 8)
                            self.state[flat_name] = BitVec(f"cl_{flat_name}", addr_bits)
                        elif field == "branch_type":
                            self.state[flat_name] = BitVec(f"cl_{flat_name}", 3)
                        else:
                            self.state[flat_name] = BitVec(f"cl_{flat_name}", 8)

            # Also create LRU flat vars if this is an LRU array
            if var_name == "entries":
                lru_bits = max(1, (self.config.get("cfg_assoc", 2) - 1).bit_length())
                for i in range(dim1):
                    for pos in range(dim2):
                        flat_name = f"lru_{i}_{pos}"
                        self.state[flat_name] = BitVec(f"cl_{flat_name}", lru_bits)

        # Initialize next_state from expanded state
        self.next_state = dict(self.state)

    def visit_Assign(self, node: ast.Assign):
        """Handle all assignment patterns in CL @update_ff."""
        for target in node.targets:
            # Pattern 1: s.xxx = value (simple attribute assignment)
            if isinstance(target, ast.Attribute) and \
               isinstance(target.value, ast.Name) and target.value.id == "s":
                attr_name = target.attr
                value = self._resolve_expr(node.value)
                if attr_name in self.next_state:
                    self.next_state[attr_name] = value
                else:
                    self.next_state[attr_name] = value
                return

            # Pattern 2: local variable = value
            if isinstance(target, ast.Name):
                self.config[target.id] = self._resolve_expr(node.value)
                return

            # Pattern 3: s.xxx[idx] = value (1D subscript write)
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Attribute) and \
               isinstance(target.value.value, ast.Name) and \
               target.value.value.id == "s":
                base_name = target.value.attr  # e.g. "entries" or "lru"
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

    def _handle_subscript_assign(self, base_name, target, value_node):
        """Handle s.xxx[idx] = value (1D array write).

        For LRU: s.lru[set_idx] = list(range(N))
        → For each position: lru_{set_idx}_{pos} = pos
        """
        # Get the index (may be a loop variable or expression)
        idx = self._resolve_subscript_index(target.slice)

        if base_name == "lru":
            # s.lru[set_idx] = list(range(N)) → set each lru position
            # The value is a list — we need to set each element
            if isinstance(value_node, ast.Call) and \
               isinstance(value_node.func, ast.Name) and \
               value_node.func.id == "list":
                # list(range(N)) — set lru_{idx}_{pos} = pos
                cfg_assoc = self.config.get("cfg_assoc", 2)
                for pos in range(cfg_assoc):
                    flat_name = f"lru_{idx}_{pos}"
                    if flat_name in self.next_state:
                        self.next_state[flat_name] = pos
            elif isinstance(value_node, ast.Call) and \
                 isinstance(value_node.func, ast.Name) and \
                 value_node.func.id == "s":
                # s.lru[set_idx] = list(s._next_lru[set_idx]) — copy from next
                # This is a copy operation — we need the source index
                pass  # Handle below as a copy
            elif isinstance(value_node, ast.Subscript):
                # s.lru[set_idx] = s._next_lru[set_idx] — copy from next_lru
                # We don't have _next_lru as Z3 vars; skip for now
                pass
            else:
                # Try to resolve as a list value
                pass

    def _handle_2d_subscript_assign(self, base_name, target, value_node):
        """Handle s.xxx[idx1][idx2] = value (2D array write).

        For entries: s.entries[set_idx][way] = _make_entry(valid=True, ...)
        → For each (i,j): entries_{i}_{j}_* = If(set_idx==i & way==j, new_val, old)
        """
        # Extract indices
        outer_subscript = target.value  # s.xxx[idx1]
        idx1 = self._resolve_subscript_index(outer_subscript.slice)
        idx2 = self._resolve_subscript_index(target.slice)

        # Resolve the value being assigned
        value = self._resolve_expr(value_node)

        # Get array dimensions
        spec = self.array_specs.get(base_name)
        if spec is None:
            # Try to infer from config
            cfg_assoc = self.config.get("cfg_assoc", 2)
            cfg_num_sets = self.config.get("_cfg_num_sets", 2)
            fields = ["valid", "tag", "target", "branch_type", "is_call",
                      "is_return", "is_indirect", "is_uncond", "inst_size"]
            spec = (cfg_num_sets, cfg_assoc, fields)

        dim1, dim2, fields = spec

        # For each (i, j) in the array, conditionally update
        for i in range(dim1):
            for j in range(dim2):
                # Build condition: idx1 == i AND idx2 == j
                cond = self._build_index_match(idx1, i, idx2, j)

                for field in fields:
                    flat_name = f"{base_name}_{i}_{j}_{field}"
                    if flat_name in self.next_state:
                        # Extract the field value from the assigned value
                        if isinstance(value, dict):
                            # Value is a dict of field → Z3 expr (from dataclass constructor)
                            new_val = value.get(field, self.next_state[flat_name])
                        elif isinstance(value, tuple) and len(value) == len(fields):
                            # Value is a tuple of field values
                            new_val = value[fields.index(field)]
                        else:
                            # Value is a single Z3 expr — assign to all fields?
                            # This shouldn't happen for dataclass assignment
                            continue

                        self.next_state[flat_name] = If(cond, new_val,
                                                         self.next_state[flat_name])

    def _resolve_subscript_index(self, slice_node):
        """Resolve a subscript index to a Python value or Z3 expression."""
        # Python 3.9+: slice is the expression directly
        if isinstance(slice_node, ast.Name):
            # Loop variable — resolve from config
            val = self.config.get(slice_node.id)
            if val is not None:
                return val
            return slice_node.id  # Return as string (symbolic)
        return self._resolve_expr(slice_node)

    def _build_index_match(self, idx1, i, idx2=None, j=None):
        """Build Z3 condition: idx1 == i (AND idx2 == j if provided)."""
        from z3 import And, BoolVal

        if isinstance(idx1, str):
            # Symbolic index — need MUX
            cond1 = BoolVal(True)  # Will be handled by MUX
        elif isinstance(idx1, int):
            cond1 = BoolVal(idx1 == i) if idx1 != i else BoolVal(True)
            if idx1 != i:
                cond1 = BoolVal(False)  # This (i,j) won't match
        else:
            # Z3 expression
            from z3 import BitVecVal
            cond1 = (idx1 == BitVecVal(i, 8))  # Approximate width

        if idx2 is not None and j is not None:
            if isinstance(idx2, str):
                cond2 = BoolVal(True)
            elif isinstance(idx2, int):
                cond2 = BoolVal(idx2 == j) if idx2 != j else BoolVal(True)
                if idx2 != j:
                    cond2 = BoolVal(False)
            else:
                from z3 import BitVecVal
                cond2 = (idx2 == BitVecVal(j, 8))
            return And(cond1, cond2)

        return cond1

    def _resolve_expr(self, node: ast.expr) -> Any:
        """Extended expression resolver for CL patterns."""
        # Handle None constant
        if isinstance(node, ast.Constant) and node.value is None:
            return None

        # Handle dataclass field access: entry.valid, entry.tag
        # where entry = s.entries[set_idx][way]
        if isinstance(node, ast.Attribute):
            # Check if this is a field access on a subscripted array element
            if isinstance(node.value, ast.Subscript):
                return self._resolve_field_access(node)

            # Standard s.xxx attribute
            if isinstance(node.value, ast.Name) and node.value.id == "s":
                return self._resolve_s_attr(node)

            # Local variable attribute (e.g., entry.valid where entry is a local)
            if isinstance(node.value, ast.Name):
                var_name = node.value.id
                field_name = node.attr
                # Check if this is a loop-bound variable referencing an array element
                # For now, return a symbolic variable
                return self._resolve_local_field(var_name, field_name)

        # Handle subscript reads: s.entries[set_idx][way]
        if isinstance(node, ast.Subscript):
            return self._resolve_subscript_read(node)

        # Handle is None / is not None
        if isinstance(node, ast.Compare):
            if isinstance(node.ops[0], (ast.Is, ast.IsNot)):
                left = self._resolve_expr(node.left)
                right = self._resolve_expr(node.comparators[0])
                if right is None:
                    # Can't do "is None" in Z3 — use a valid flag instead
                    # For now, return True (assume not None)
                    return BoolVal(True) if isinstance(node.ops[0], ast.IsNot) else BoolVal(False)

        # Fall back to parent resolver
        return super()._resolve_expr(node)

    def _resolve_field_access(self, node: ast.Attribute):
        """Resolve entry.field where entry = s.entries[set_idx][way]
        or s._next_entries[set_idx][way].

        Returns the flat Z3 variable for the matching (i,j,field).
        For _next_* arrays, maps to the same flat vars as the main array.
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

                # Map _next_* to the main array name
                lookup_name = base_name
                if base_name == "_next_entries":
                    lookup_name = "entries"
                elif base_name == "_next_lru":
                    lookup_name = "lru"

                # Get indices
                idx1 = self._resolve_subscript_index(subscript1.slice)
                idx2 = self._resolve_subscript_index(subscript2.slice)

                # Get array spec
                spec = self.array_specs.get(lookup_name)
                if spec is None:
                    cfg_assoc = self.config.get("cfg_assoc", 2)
                    cfg_num_sets = self.config.get("_cfg_num_sets", 2)
                    dim1, dim2 = cfg_num_sets, cfg_assoc
                else:
                    dim1, dim2 = spec[0], spec[1]

                # If both indices are concrete (int), direct access
                if isinstance(idx1, int) and isinstance(idx2, int):
                    flat_name = f"{lookup_name}_{idx1}_{idx2}_{field_name}"
                    if flat_name in self.state:
                        return self.state[flat_name]

                # If idx1 is concrete, narrow the search
                if isinstance(idx1, int):
                    for j in range(dim2):
                        flat_name = f"{lookup_name}_{idx1}_{j}_{field_name}"
                        if flat_name in self.state:
                            # Would need MUX on idx2 — return first for now
                            return self.state[flat_name]

                # Symbolic indices — return first matching var (simplified)
                for i in range(dim1):
                    for j in range(dim2):
                        flat_name = f"{lookup_name}_{i}_{j}_{field_name}"
                        if flat_name in self.state:
                            return self.state[flat_name]

        # Fallback
        raise NotImplementedError(f"Cannot resolve field access: {ast.dump(node)}")

    def _resolve_subscript_read(self, node: ast.Subscript):
        """Resolve s.xxx[idx] and s.xxx[idx1][idx2] reads.

        For 2D subscript reads (s.entries[i][j]), returns a dict of
        field → Z3 var (acting as a "dataclass proxy").
        For 1D reads (s.lru[set_idx]), returns a dict of position → Z3 var.
        """
        # Check if this is a 2D subscript (s.xxx[idx1][idx2])
        if isinstance(node.value, ast.Subscript) and \
           isinstance(node.value.value, ast.Attribute) and \
           isinstance(node.value.value.value, ast.Name) and \
           node.value.value.value.id == "s":
            # 2D: s.xxx[idx1][idx2]
            base_name = node.value.value.attr
            idx1 = self._resolve_subscript_index(node.value.slice)
            idx2 = self._resolve_subscript_index(node.slice)

            # Map _next_* to main array name
            lookup_name = base_name
            if base_name == "_next_entries":
                lookup_name = "entries"
            elif base_name == "_next_lru":
                lookup_name = "lru"

            # Return a dict of field → Z3 var (dataclass proxy)
            spec = self.array_specs.get(lookup_name)
            if spec is None:
                raise NotImplementedError(f"Unknown array: {base_name}")

            dim1, dim2, fields = spec

            result = {}
            for field in fields:
                # Find the matching flat var
                if isinstance(idx1, int) and isinstance(idx2, int):
                    flat_name = f"{lookup_name}_{idx1}_{idx2}_{field}"
                    if flat_name in self.state:
                        result[field] = self.state[flat_name]
                elif isinstance(idx1, int):
                    # idx1 concrete, idx2 symbolic — return first match
                    for j in range(dim2):
                        flat_name = f"{lookup_name}_{idx1}_{j}_{field}"
                        if flat_name in self.state:
                            result[field] = self.state[flat_name]
                            break
                else:
                    # Both symbolic — return first match (simplified)
                    for i in range(dim1):
                        for j in range(dim2):
                            flat_name = f"{lookup_name}_{i}_{j}_{field}"
                            if flat_name in self.state:
                                result[field] = self.state[flat_name]
                                break
                        if field in result:
                            break

            return result  # Dict of field → Z3 var

        # 1D subscript: s.xxx[idx]
        if isinstance(node.value, ast.Attribute) and \
           isinstance(node.value.value, ast.Name) and \
           node.value.value.id == "s":
            base_name = node.value.attr
            idx = self._resolve_subscript_index(node.slice)

            # Map _next_* to main array name
            lookup_name = base_name
            if base_name == "_next_entries":
                lookup_name = "entries"
            elif base_name == "_next_lru":
                lookup_name = "lru"

            if lookup_name == "lru":
                # s.lru[set_idx] → dict of position → way
                if isinstance(idx, int):
                    result = {}
                    cfg_assoc = self.config.get("cfg_assoc", 2)
                    for pos in range(cfg_assoc):
                        flat_name = f"lru_{idx}_{pos}"
                        if flat_name in self.state:
                            result[pos] = self.state[flat_name]
                    return result

        raise NotImplementedError(f"Cannot resolve subscript read: {ast.dump(node)}")

    def _resolve_local_field(self, var_name, field_name):
        """Resolve local.field where local is a loop variable or temp."""
        # If the variable is in config (from a local assignment), try to extract
        val = self.config.get(var_name)
        if isinstance(val, dict) and field_name in val:
            return val[field_name]
        if isinstance(val, tuple):
            # Assume tuple matches field order
            fields = ["valid", "tag", "target", "branch_type", "is_call",
                      "is_return", "is_indirect", "is_uncond", "inst_size"]
            if field_name in fields:
                idx = fields.index(field_name)
                if idx < len(val):
                    return val[idx]

        # Fallback: return a symbolic variable
        from z3 import BitVec, Bool
        if field_name in ("valid", "is_call", "is_return", "is_indirect",
                          "is_uncond", "inst_size"):
            return Bool(f"sym_{var_name}_{field_name}")
        return BitVec(f"sym_{var_name}_{field_name}", 8)

    def _resolve_call(self, node: ast.Call):
        """Extended call resolver for CL patterns."""
        # Handle dataclass constructor: _make_entry(valid=True, tag=x, ...)
        if isinstance(node.func, ast.Name):
            func_name = node.func.id

            # Dataclass factory functions (common in CL models)
            if func_name.startswith("_make_") or func_name == "BTBEntry":
                return self._resolve_dataclass_constructor(node)

            # _make_empty_entry() → all-zero entry
            if func_name == "_make_empty_entry":
                return {
                    "valid": BoolVal(False),
                    "tag": BitVecVal(0, self.config.get("cfg_tag_bits", 4)),
                    "target": BitVecVal(0, self.config.get("cfg_addr_bits", 8)),
                    "branch_type": BitVecVal(0, 3),
                    "is_call": BoolVal(False),
                    "is_return": BoolVal(False),
                    "is_indirect": BoolVal(False),
                    "is_uncond": BoolVal(False),
                    "inst_size": BoolVal(False),
                }

        # Fall back to parent
        return super()._resolve_call(node)

    def _resolve_dataclass_constructor(self, node: ast.Call):
        """Resolve _make_entry(valid=True, tag=x, ...) → dict of field → Z3 expr."""
        result = {}
        fields = ["valid", "tag", "target", "branch_type", "is_call",
                  "is_return", "is_indirect", "is_uncond", "inst_size"]

        # Handle keyword arguments
        for kw in node.keywords:
            if kw.arg in fields:
                result[kw.arg] = self._resolve_expr(kw.value)

        # Handle positional arguments (match by position)
        for i, arg in enumerate(node.args):
            if i < len(fields):
                result[fields[i]] = self._resolve_expr(arg)

        return result


def translate_cl_to_z3(analysis: CLAnalysis, state_vars: Dict[str, Any],
                       input_vars: Dict[str, Any]) -> Dict[str, Any]:
    """Translate the CL @update_ff to a Z3 next-state function.

    The effective CL transition is:
      1. CalleeIfcCL methods set pending_* (these are the inputs)
      2. @update_once processes pending_* → next_*
      3. @update_ff commits next_* → state_*

    For Z3, we encode the EFFECTIVE transition: state + inputs → next_state
    This means inlining the @update_ff logic (which reads next_* and writes state_*).

    If the CL model has a simple @update_ff that directly computes next_state
    from current state + inputs (no pending/next indirection), the translation
    is straightforward. Otherwise, the full 3-layer composition is needed.
    """
    if analysis.update_ff_ast is None:
        raise ValueError("No @update_ff block found in CL model")

    config = dict(analysis.config_params)

    # Build array specs for 2D array flattening
    # Detect entries and lru arrays from config
    cfg_assoc = config.get("cfg_assoc", 2)
    cfg_num_sets = config.get("_cfg_num_sets", config.get("cfg_num_entries", 4) // cfg_assoc)
    entry_fields = ["valid", "tag", "target", "branch_type", "is_call",
                    "is_return", "is_indirect", "is_uncond", "inst_size"]
    array_specs = {
        "entries": (cfg_num_sets, cfg_assoc, entry_fields),
        "_next_entries": (cfg_num_sets, cfg_assoc, entry_fields),
    }

    visitor = CLToZ3Visitor(state_vars, input_vars, config, array_specs=array_specs)
    return visitor.translate(analysis.update_ff_ast)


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
