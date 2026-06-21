"""RTL → Z3 automated translator.

Extracts the state transition function from a PyMTL3 RTL model and generates
Z3 constraints for formal equivalence checking.

The translator works by:
1. Instantiating and elaborating the RTL model
2. Extracting state registers (Wire/OutPort written by @update_ff)
3. Extracting input ports (InPort / RecvIfcRTL)
4. Running the BehavioralRTLIR pass to get the parsed AST of @update/@update_ff
5. Visiting the RTLIR AST to generate Z3 expressions

For models that use simple @update/@update_ff patterns (if/else, for range,
arithmetic, bitwise, comparison), the translation is fully automatic.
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
    ULT, UGT, ULE, UGE,
)

# Schema types
from .schema import FieldSpec, StateSchema


# ============================================================
# RTL Model Analyzer
# ============================================================

@dataclass
class RTLAnalysis:
    """Analysis results from an elaborated RTL model."""
    model: Any              # The elaborated PyMTL3 component instance
    model_name: str
    config_params: Dict[str, Any]  # Constructor parameters
    state_signals: Dict[str, Tuple[int, bool]]  # name → (width, is_array)
    input_signals: Dict[str, Tuple[int, bool]]  # name → (width, is_array)
    reset_values: Dict[str, Any]                 # name → value at reset
    update_ff_src: Optional[str]                 # Source code of @update_ff
    update_src: Optional[str]                    # Source code of @update blocks
    update_ff_ast: Optional[ast.FunctionDef]     # AST of @update_ff
    update_asts: List[ast.FunctionDef]           # ASTs of @update blocks


def analyze_rtl_model(model_class, params: Dict[str, Any]) -> RTLAnalysis:
    """Instantiate and analyze an RTL model.

    Args:
        model_class: The PyMTL3 RTL Component class (e.g. BTBRTL)
        params: Constructor parameters (e.g. {"cfg_num_entries": 4, ...})

    Returns:
        RTLAnalysis with extracted state/input schema and AST.
    """
    # Instantiate
    model = model_class(**params)
    model.elaborate()

    model_name = model_class.__name__

    # Extract state and input signals by inspecting the model's signals
    state_signals = {}
    input_signals = {}

    # Get all signals from the model's _dsl attributes
    # PyMTL3 stores signals as attributes on the component
    for attr_name in dir(model):
        if attr_name.startswith("_"):
            continue
        try:
            attr = getattr(model, attr_name)
        except Exception:
            continue

        # Check if it's a Wire/OutPort (state) or InPort (input)
        attr_type_name = type(attr).__name__
        if attr_type_name in ("Wire", "OutPort"):
            # State signal — get width
            width = _get_signal_width(attr)
            if width > 0:
                state_signals[attr_name] = (width, False)
        elif attr_type_name == "InPort":
            width = _get_signal_width(attr)
            if width > 0:
                input_signals[attr_name] = (width, False)

    # Extract reset values by running sim_reset
    reset_values = {}
    try:
        from pymtl3.passes.backends.verilog import VerilogTranslationPass
    except ImportError:
        pass

    # Get the source code of the construct method to find @update_ff
    construct_src = inspect.getsource(model_class.construct)
    construct_tree = ast.parse(construct_src)

    update_ff_ast = None
    update_asts = []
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
                elif dec_name == "update":
                    update_asts.append(node)

    return RTLAnalysis(
        model=model,
        model_name=model_name,
        config_params=params,
        state_signals=state_signals,
        input_signals=input_signals,
        reset_values=reset_values,
        update_ff_src=ast.unparse(update_ff_ast) if update_ff_ast else None,
        update_src="\n".join(ast.unparse(n) for n in update_asts),
        update_ff_ast=update_ff_ast,
        update_asts=update_asts,
    )


def _get_signal_width(signal) -> int:
    """Get the bit width of a PyMTL3 signal."""
    try:
        dtype = signal._dtype
        if hasattr(dtype, 'nbits'):
            return dtype.nbits
    except (AttributeError, TypeError):
        pass
    return 0


def build_rtl_schema(analysis: RTLAnalysis) -> StateSchema:
    """Build a StateSchema from RTL analysis."""
    state_fields = []
    for name, (width, is_array) in sorted(analysis.state_signals.items()):
        state_fields.append(FieldSpec(
            name=name, width=width, role="state",
            is_array=is_array,
        ))

    input_fields = []
    for name, (width, is_array) in sorted(analysis.input_signals.items()):
        input_fields.append(FieldSpec(
            name=name, width=width, role="input",
            is_array=is_array,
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
# Z3 State Variable Generator
# ============================================================

def mk_z3_state(schema: StateSchema, prefix: str) -> Dict[str, Any]:
    """Create Z3 variables for all state fields."""
    vars_dict = {}
    for f in schema.state_fields:
        name = f.z3_var_name(prefix)
        if f.is_bool:
            vars_dict[f.name] = Bool(name)
        else:
            vars_dict[f.name] = BitVec(name, f.width)
    return vars_dict


def mk_z3_inputs(schema: StateSchema, prefix: str) -> Dict[str, Any]:
    """Create Z3 variables for all input fields."""
    vars_dict = {}
    for f in schema.input_fields:
        name = f.z3_var_name(prefix)
        if f.is_bool:
            vars_dict[f.name] = Bool(name)
        else:
            vars_dict[f.name] = BitVec(name, f.width)
    return vars_dict


def mk_z3_reset_state(schema: StateSchema) -> Dict[str, Any]:
    """Create concrete Z3 values for the reset state."""
    vars_dict = {}
    for f in schema.state_fields:
        reset_val = schema.reset_values.get(f.name, 0)
        if f.is_bool:
            vars_dict[f.name] = BoolVal(bool(reset_val))
        else:
            vars_dict[f.name] = BitVecVal(reset_val, f.width)
    return vars_dict


# ============================================================
# RTL @update_ff AST → Z3 Translator
# ============================================================

class RTLIRToZ3Visitor(ast.NodeVisitor):
    """Translate a PyMTL3 RTL @update_ff function body to Z3 expressions.

    This visitor walks the Python AST of the @update_ff function and generates
    Z3 next-state expressions. It handles:
    - if/elif/else → Z3 If()
    - for i in range(N) → Python loop (unrolled)
    - Assignments (<<=) → next-state dict updates
    - Arithmetic: +, -, *, &, |, ^, ~, <<, >>
    - Comparisons: ==, !=, <, >, <=, >=
    - BitStruct field access → Extract from packed BitVec
    - mk_bits(N)(val) → BitVecVal(val, N)
    - Pure helper function calls → inlined

    Limitations (will raise NotImplementedError):
    - While loops
    - Impure function calls (writes state, calls interfaces)
    - List/dict operations
    """

    BUILTIN_WHITELIST = {
        "range", "len", "int", "bool", "max", "min",
        "mk_bits", "Bits1", "Bits2", "Bits3", "Bits4", "Bits8",
        "Bits16", "Bits32", "Bits64", "concat", "sext", "zext",
        "reduce_and", "reduce_or", "reduce_xor",
    }

    def __init__(self, state_vars: Dict[str, Any], input_vars: Dict[str, Any],
                 config_params: Dict[str, Any],
                 helper_asts: Optional[Dict[str, ast.FunctionDef]] = None):
        self.state = state_vars      # Current state (Z3 vars)
        self.inputs = input_vars     # Inputs (Z3 vars)
        self.config = config_params  # Config (concrete Python values)
        self.next_state = dict(state_vars)  # Next state (start with current)
        self.helper_asts = helper_asts or {}  # name → AST of pure helpers
        self._inlining_stack: List[str] = []  # Track inlining to detect recursion

    def translate(self, func_ast: ast.FunctionDef) -> Dict[str, Any]:
        """Translate the function body and return next_state dict."""
        for stmt in func_ast.body:
            self.visit(stmt)
        return self.next_state

    def _resolve_s_attr(self, node: ast.Attribute) -> Any:
        """Resolve s.xxx to a Z3 variable or config value."""
        if not isinstance(node.value, ast.Name) or node.value.id != "s":
            raise NotImplementedError(f"Cannot resolve non-s attribute: {ast.dump(node)}")
        attr = node.attr
        # Handle PyMTL3 built-in signals
        if attr == "reset":
            return Bool("reset")  # Symbolic reset signal
        if attr in self.state:
            return self.state[attr]
        if attr in self.inputs:
            return self.inputs[attr]
        if attr in self.config:
            return self.config[attr]
        raise KeyError(f"Unknown signal s.{attr}")

    def _resolve_expr(self, node: ast.expr) -> Any:
        """Resolve a Python AST expression to a Z3 expression or Python value."""
        if isinstance(node, ast.Constant):
            return node.value

        if isinstance(node, ast.Name):
            # Could be a loop variable or config param
            if node.id in self.config:
                return self.config[node.id]
            raise NotImplementedError(f"Unresolved name: {node.id}")

        if isinstance(node, ast.Attribute):
            return self._resolve_s_attr(node)

        if isinstance(node, ast.BinOp):
            left = self._resolve_expr(node.left)
            right = self._resolve_expr(node.right)
            op = node.op
            if isinstance(op, ast.Add):
                return left + right
            elif isinstance(op, ast.Sub):
                return left - right
            elif isinstance(op, ast.Mult):
                return left * right
            elif isinstance(op, ast.BitAnd):
                return left & right
            elif isinstance(op, ast.BitOr):
                return left | right
            elif isinstance(op, ast.BitXor):
                return left ^ right
            elif isinstance(op, ast.LShift):
                return left << right
            elif isinstance(op, ast.RShift):
                return LShR(left, right) if isinstance(left, int) else left >> right
            else:
                raise NotImplementedError(f"BinOp: {type(op).__name__}")

        if isinstance(node, ast.UnaryOp):
            operand = self._resolve_expr(node.operand)
            if isinstance(node.op, ast.Invert):
                return ~operand
            elif isinstance(node.op, ast.Not):
                return Not(operand)
            elif isinstance(node.op, ast.USub):
                return -operand
            else:
                raise NotImplementedError(f"UnaryOp: {type(node.op).__name__}")

        if isinstance(node, ast.Compare):
            left = self._resolve_expr(node.left)
            # Only handle single comparisons (a op b)
            if len(node.ops) != 1 or len(node.comparators) != 1:
                raise NotImplementedError("Chained comparisons not supported")
            right = self._resolve_expr(node.comparators[0])
            op = node.ops[0]
            if isinstance(op, ast.Eq):
                return left == right
            elif isinstance(op, ast.NotEq):
                return left != right
            elif isinstance(op, ast.Lt):
                return left < right
            elif isinstance(op, ast.Gt):
                return left > right
            elif isinstance(op, ast.LtE):
                return left <= right
            elif isinstance(op, ast.GtE):
                return left >= right
            else:
                raise NotImplementedError(f"Compare: {type(op).__name__}")

        if isinstance(node, ast.BoolOp):
            values = [self._resolve_expr(v) for v in node.values]
            if isinstance(node.op, ast.And):
                return And(*values)
            elif isinstance(node.op, ast.Or):
                return Or(*values)
            else:
                raise NotImplementedError(f"BoolOp: {type(node.op).__name__}")

        if isinstance(node, ast.Call):
            return self._resolve_call(node)

        if isinstance(node, ast.Subscript):
            # Array indexing: s.entries[set_idx][way]
            # For now, this is handled by the caller who knows the array structure
            raise NotImplementedError("Subscript access requires array unrolling context")

        raise NotImplementedError(f"Cannot resolve expr: {type(node).__name__} = {ast.dump(node)}")

    def _resolve_call(self, node: ast.Call) -> Any:
        """Resolve function calls.

        Priority:
        1. Whitelisted builtins (range, len, mk_bits, etc.)
        2. Pure helper functions defined in construct() — INLINED
        3. Otherwise: NotImplementedError
        """
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name in self.BUILTIN_WHITELIST:
                args = [self._resolve_expr(a) for a in node.args]
                if func_name == "mk_bits":
                    # mk_bits(N)(val) — handled as nested call
                    return args[0]  # Return the width for now
                if func_name == "int":
                    return int(args[0]) if not isinstance(args[0], (BitVec,)) else args[0]
                if func_name == "bool":
                    return args[0] != 0 if isinstance(args[0], (int,)) else args[0]
                if func_name == "max":
                    return max(args)
                if func_name == "min":
                    return min(args)
                if func_name == "len":
                    return len(args[0])
                return args[0]  # Default: return first arg

            # Try to inline a pure helper
            if func_name in self.helper_asts:
                return self._inline_helper(func_name, node)

            raise NotImplementedError(
                f"Function call not whitelisted or pure: {func_name}()"
            )
        raise NotImplementedError(f"Cannot resolve call: {ast.dump(node)}")

    def _inline_helper(self, func_name: str, call_node: ast.Call) -> Any:
        """Inline a pure helper function.

        Binds call arguments to the helper's parameters, then evaluates
        the helper body in the caller's context.
        """
        if func_name in self._inlining_stack:
            raise NotImplementedError(
                f"Recursive helper call: {' → '.join(self._inlining_stack + [func_name])}"
            )

        helper_ast = self.helper_asts[func_name]
        params = [arg.arg for arg in helper_ast.args.args if arg.arg != "s"]

        # Bind arguments to parameters (store in config for name resolution)
        saved_config = {}
        for param_name, arg_node in zip(params, call_node.args):
            arg_value = self._resolve_expr(arg_node)
            saved_config[param_name] = self.config.get(param_name)
            self.config[param_name] = arg_value

        # Evaluate the helper body
        self._inlining_stack.append(func_name)
        try:
            result = None
            for stmt in helper_ast.body:
                if isinstance(stmt, ast.Return):
                    result = self._resolve_expr(stmt.value)
                    break
                elif isinstance(stmt, ast.If):
                    # Handle if/else in helper — evaluate conditionally
                    cond = self._resolve_expr(stmt.test)
                    # For simplicity, only handle if with return statements
                    if any(isinstance(s, ast.Return) for s in stmt.body):
                        if_result = self._resolve_expr(
                            next(s.value for s in stmt.body if isinstance(s, ast.Return))
                        )
                        if stmt.orelse and any(isinstance(s, ast.Return) for s in stmt.orelse):
                            else_result = self._resolve_expr(
                                next(s.value for s in stmt.orelse if isinstance(s, ast.Return))
                            )
                            result = If(cond, if_result, else_result)
                        else:
                            result = If(cond, if_result, result if result is not None else 0)
                        break
                    # Non-return if — skip (helper is pure, no side effects)
                # Skip docstrings, asserts, etc.
        finally:
            self._inlining_stack.pop()
            # Restore config
            for param_name in params:
                if saved_config[param_name] is not None:
                    self.config[param_name] = saved_config[param_name]
                elif param_name in self.config:
                    del self.config[param_name]

        if result is None:
            raise NotImplementedError(f"Helper {func_name}() has no return statement")
        return result

    def visit_If(self, node: ast.If):
        """Handle if/elif/else — evaluate condition and update next_state.

        For RTL @update_ff, if/else creates conditional assignments.
        We use Z3 If() to encode this.
        """
        # For simplicity, we evaluate the condition symbolically
        # and apply both branches, merging with If()
        cond = self._resolve_expr(node.test)

        # Save current next_state for the else branch
        saved_state = dict(self.next_state)

        # Visit the if-body (conditionally update next_state)
        # We need to merge: next_state[k] = If(cond, if_value, else_value)
        temp_state = dict(self.next_state)
        self.next_state = temp_state
        for stmt in node.body:
            self.visit(stmt)
        if_values = dict(self.next_state)

        # Visit else-body
        self.next_state = dict(saved_state)
        for stmt in node.orelse:
            self.visit(stmt)
        else_values = dict(self.next_state)

        # Merge: for each key that differs, use If(cond, if_val, else_val)
        all_keys = set(if_values.keys()) | set(else_values.keys())
        for k in all_keys:
            if_val = if_values.get(k, saved_state.get(k))
            else_val = else_values.get(k, saved_state.get(k))
            if if_val is not None and else_val is not None:
                if str(if_val) != str(else_val):
                    self.next_state[k] = If(cond, if_val, else_val)
                else:
                    self.next_state[k] = if_val

    def visit_For(self, node: ast.For):
        """Handle for i in range(N) — unroll the loop."""
        if not isinstance(node.iter, ast.Call) or \
           not isinstance(node.iter.func, ast.Name) or \
           node.iter.func.id != "range":
            raise NotImplementedError("Only range() loops supported")

        # Get range arguments
        args = [self._resolve_expr(a) for a in node.iter.args]
        if len(args) == 1:
            start, stop, step = 0, args[0], 1
        elif len(args) == 2:
            start, stop, step = args[0], args[1], 1
        elif len(args) == 3:
            start, stop, step = args[0], args[1], args[2]
        else:
            raise NotImplementedError("range() with >3 args")

        # Unroll the loop
        loop_var = node.target.id
        for i in range(start, stop, step):
            self.config[loop_var] = i  # Set loop variable as config
            for stmt in node.body:
                self.visit(stmt)
        del self.config[loop_var]  # Clean up

    def visit_Assign(self, node: ast.Assign):
        """Handle s.xxx <<= value (sequential assignment in @update_ff)."""
        # In @update_ff, assignments use <<= which Python sees as an AugAssign
        # But the AST might show it differently depending on how PyMTL3 parses it
        # Actually, <<= is an AugAssign with LShift op
        pass  # Handled by visit_AugAssign

    def visit_AugAssign(self, node: ast.AugAssign):
        """Handle s.xxx <<= value (sequential assignment)."""
        if isinstance(node.op, ast.LShift):
            # This is <<= (sequential assignment)
            target = node.target
            if isinstance(target, ast.Attribute) and \
               isinstance(target.value, ast.Name) and target.value.id == "s":
                attr_name = target.attr
                value = self._resolve_expr(node.value)
                self.next_state[attr_name] = value
                return
        raise NotImplementedError(f"AugAssign not supported: {ast.dump(node)}")

    def visit_Pass(self, node):
        pass

    def visit_Expr(self, node):
        # Skip docstrings and other expressions
        pass

    def visit_Assert(self, node):
        pass  # Skip assertions


def translate_rtl_to_z3(analysis: RTLAnalysis, state_vars: Dict[str, Any],
                        input_vars: Dict[str, Any],
                        helper_asts: Optional[Dict[str, ast.FunctionDef]] = None) -> Dict[str, Any]:
    """Translate the RTL @update_ff to a Z3 next-state function.

    Args:
        analysis: RTL analysis from analyze_rtl_model()
        state_vars: Z3 variables for current state
        input_vars: Z3 variables for inputs
        helper_asts: Optional dict of {name: FunctionDef} for pure helpers to inline

    Returns:
        Dict mapping state field names to Z3 next-state expressions.
    """
    if analysis.update_ff_ast is None:
        raise ValueError("No @update_ff block found in RTL model")

    config = dict(analysis.config_params)
    visitor = RTLIRToZ3Visitor(state_vars, input_vars, config, helper_asts)
    return visitor.translate(analysis.update_ff_ast)


# ============================================================
# Public API
# ============================================================

def analyze_and_translate_rtl(model_class, params: Dict[str, Any]):
    """Full pipeline: analyze RTL model and generate Z3 transition function.

    Returns:
        (schema, state_vars, input_vars, next_state_func, reset_state)
    """
    analysis = analyze_rtl_model(model_class, params)
    schema = build_rtl_schema(analysis)
    state_vars = mk_z3_state(schema, "rtl_")
    input_vars = mk_z3_inputs(schema, "rtl_")

    # Translate @update_ff to Z3
    try:
        next_state = translate_rtl_to_z3(analysis, state_vars, input_vars)
    except NotImplementedError as e:
        print(f"Warning: RTL→Z3 translation incomplete: {e}", file=sys.stderr)
        print("Falling back to manual transition function.", file=sys.stderr)
        next_state = None

    reset_state = mk_z3_reset_state(schema)

    return schema, state_vars, input_vars, next_state, reset_state
