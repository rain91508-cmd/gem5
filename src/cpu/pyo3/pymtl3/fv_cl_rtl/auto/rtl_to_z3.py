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

import z3
from z3 import (
    BitVec, BitVecVal, BitVecSort, Bool, BoolVal, BoolRef, ArithRef, Solver, And, Or, Not, If, Implies,
    sat, unsat, unknown, simplify, LShR, Extract, Concat, ZeroExt, SignExt,
    ULT, UGT, ULE, UGE, Xor, Array, Store, Select, ArraySort,
)


def _sort_of(v):
    """Return a human-readable sort description for a Z3 value."""
    if hasattr(v, "sort"):
        s = v.sort()
        if hasattr(s, "size"):
            return f"BitVec({s.size()})"
        return str(s)
    return type(v).__name__


def _bitwise_op(left, right, bv_op, bool_op):
    """Apply a bitwise operator, falling back to boolean ops for BoolRef."""
    # Normalize Python bools to Z3 bools
    if isinstance(left, bool):
        left = BoolVal(left)
    if isinstance(right, bool):
        right = BoolVal(right)
    # Mixed BoolRef / int — treat int as a boolean (0/1)
    if isinstance(left, BoolRef) and isinstance(right, int):
        right = BoolVal(bool(right))
    if isinstance(right, BoolRef) and isinstance(left, int):
        left = BoolVal(bool(left))
    if isinstance(left, BoolRef) and isinstance(right, BoolRef):
        return bool_op(left, right)
    return bv_op(left, right)


def _coerce_eq_operands(left, right):
    """Coerce operands of == / != so Z3 can compare them.

    Handles mixing Python ints with Z3 BoolRef/BitVecRef, and bools with
    BitVec(1).
    """
    # bool vs BoolRef
    if isinstance(left, bool) and isinstance(right, BoolRef):
        left = BoolVal(left)
    if isinstance(right, bool) and isinstance(left, BoolRef):
        right = BoolVal(right)
    # int vs BoolRef
    if isinstance(left, int) and isinstance(right, BoolRef):
        left = BoolVal(bool(left))
    if isinstance(right, int) and isinstance(left, BoolRef):
        right = BoolVal(bool(right))
    # int vs BitVec
    if isinstance(left, int) and hasattr(right, 'sort') and \
       right.sort().name() == 'bv':
        left = BitVecVal(left, right.sort().size())
    if isinstance(right, int) and hasattr(left, 'sort') and \
       left.sort().name() == 'bv':
        right = BitVecVal(right, left.sort().size())
    # bool vs BitVec(1)
    if isinstance(left, bool) and hasattr(right, 'sort') and \
       right.sort().name() == 'bv' and right.sort().size() == 1:
        left = BitVecVal(int(left), 1)
    if isinstance(right, bool) and hasattr(left, 'sort') and \
       left.sort().name() == 'bv' and left.sort().size() == 1:
        right = BitVecVal(int(right), 1)
    return left, right


def _compare_op(left, right, bv_op, unsigned_op):
    """Apply a comparison operator, using unsigned ordering for BitVec.

    PyMTL3 Bits comparisons are unsigned by default.  Python's >=/< on
    Z3 BitVecRef uses signed ordering, which mis-compares small unsigned
    values (e.g. 2-bit way index 1 vs constant 2 becomes 1 >= -2 = True).
    """
    import os
    # Normalize Python bools to Z3 bools
    if isinstance(left, bool):
        left = BoolVal(left)
    if isinstance(right, bool):
        right = BoolVal(right)
    # Mixed BoolRef / int — convert BoolRef to BitVec(1) for ordering comparisons
    # (BoolRef supports == and != but not <, >, <=, >=)
    if isinstance(left, BoolRef) or isinstance(right, BoolRef):
        if isinstance(left, int):
            left = BitVecVal(int(bool(left)), 1)
        if isinstance(right, int):
            right = BitVecVal(int(bool(right)), 1)
        if isinstance(left, BoolRef):
            left = If(left, BitVecVal(1, 1), BitVecVal(0, 1))
        if isinstance(right, BoolRef):
            right = If(right, BitVecVal(1, 1), BitVecVal(0, 1))
        # Now both are BitVec — use unsigned comparison
        return unsigned_op(left, right)
    # Coerce Python int to BitVec matching the other operand's width
    if hasattr(left, 'sort') and left.sort().name() == 'bv' and isinstance(right, int):
        right = BitVecVal(right, left.sort().size())
    if hasattr(right, 'sort') and right.sort().name() == 'bv' and isinstance(left, int):
        left = BitVecVal(left, right.sort().size())
    # BitVec: use unsigned comparison to match hardware semantics
    if hasattr(left, 'sort') and left.sort().name() == 'bv' and \
       hasattr(right, 'sort') and right.sort().name() == 'bv':
        result = unsigned_op(left, right)
        if os.environ.get("DEBUG_CL_FEC"):
            print(f"[_compare_op] {left} {unsigned_op.__name__} {right} -> {result}")
        return result
    # Fall back to signed/default comparison otherwise
    return bv_op(left, right)


def _coerce_arith_operands(left, right):
    """Coerce operands of arithmetic ops (+, -, *) to compatible Z3 sorts.

    Handles:
    - int vs BitVec → convert int to BitVecVal matching the other's width
    - BitVec(w1) vs BitVec(w2) → zero-extend the narrower to match the wider
    - bool/BoolRef vs int → convert bool to int (0/1)
    """
    # Normalize Python bools to ints
    if isinstance(left, bool):
        left = int(left)
    if isinstance(right, bool):
        right = int(right)
    # int vs BitVec
    if isinstance(left, int) and hasattr(right, 'sort') and right.sort().name() == 'bv':
        left = BitVecVal(left, right.sort().size())
    if isinstance(right, int) and hasattr(left, 'sort') and left.sort().name() == 'bv':
        right = BitVecVal(right, left.sort().size())
    # BitVec(w1) vs BitVec(w2) — zero-extend the narrower
    if hasattr(left, 'sort') and hasattr(right, 'sort') and \
       left.sort().name() == 'bv' and right.sort().name() == 'bv':
        lw = left.sort().size()
        rw = right.sort().size()
        if lw < rw:
            left = ZeroExt(rw - lw, left)
        elif rw < lw:
            right = ZeroExt(lw - rw, right)
    # BoolRef vs int — convert BoolRef to BitVec(1) then to int
    if isinstance(left, BoolRef) and isinstance(right, int):
        left = If(left, BitVecVal(1, 1), BitVecVal(0, 1))
        right = BitVecVal(right, 1)
    if isinstance(right, BoolRef) and isinstance(left, int):
        right = If(right, BitVecVal(1, 1), BitVecVal(0, 1))
        left = BitVecVal(left, 1)
    # ArithRef (Z3 Int) vs BitVec — convert ArithRef to BitVec by
    # rewriting If() expressions.  This handles cases where If(cond, 1, 0)
    # produced a Z3 Int instead of a BitVec.
    if isinstance(left, ArithRef) and hasattr(right, 'sort') and right.sort().name() == 'bv':
        left = _arithref_to_bv(left, right.sort().size())
    if isinstance(right, ArithRef) and hasattr(left, 'sort') and left.sort().name() == 'bv':
        right = _arithref_to_bv(right, left.sort().size())
    # ArithRef vs int — convert both to BitVec(8) as a fallback
    if isinstance(left, ArithRef) and isinstance(right, int):
        left = _arithref_to_bv(left, 8)
        right = BitVecVal(right, 8)
    if isinstance(right, ArithRef) and isinstance(left, int):
        right = _arithref_to_bv(right, 8)
        left = BitVecVal(left, 8)
    return left, right


def _arithref_to_bv(expr, width: int):
    """Convert a Z3 ArithRef (integer sort) to a BitVec(width).

    Handles If() expressions by recursively converting branches.
    Falls back to BitVecVal(0, width) for unsupported expressions.
    """
    if isinstance(expr, If):
        cond = expr.arg(0)
        then_val = expr.arg(1)
        else_val = expr.arg(2)
        if isinstance(then_val, ArithRef):
            then_bv = _arithref_to_bv(then_val, width)
        elif isinstance(then_val, int):
            then_bv = BitVecVal(then_val, width)
        else:
            then_bv = BitVecVal(0, width)
        if isinstance(else_val, ArithRef):
            else_bv = _arithref_to_bv(else_val, width)
        elif isinstance(else_val, int):
            else_bv = BitVecVal(else_val, width)
        else:
            else_bv = BitVecVal(0, width)
        return If(cond, then_bv, else_bv)
    # For concrete ArithRef (IntNumRef), extract the integer value
    try:
        val = expr.as_long()
        return BitVecVal(val, width)
    except Exception:
        return BitVecVal(0, width)


def _is_reset_test(node: ast.expr) -> bool:
    """Return True if *node* is ``s.reset`` (the common reset guard)."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "s"
        and node.attr == "reset"
    )


def _strip_reset_branch(stmts: List[ast.stmt]) -> List[ast.stmt]:
    """Remove the ``if s.reset:`` branch from an @update_ff body.

    Formal equivalence verification checks the one-step state transition
    under normal (non-reset) operation.  The reset branch initializes
    state to known constants and is verified separately.  This function
    replaces a top-level ``if s.reset: ... else: ...`` with its else body.
    """
    result = []
    for stmt in stmts:
        if isinstance(stmt, ast.If) and _is_reset_test(stmt.test):
            if stmt.orelse:
                result.extend(stmt.orelse)
        else:
            result.append(stmt)
    return result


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
    # Extracted array/type info for Z3 flattening
    array_specs: Dict[str, Tuple[int, int, List[str]]] = field(default_factory=dict)
    field_widths: Dict[str, int] = field(default_factory=dict)
    type_aliases: Dict[str, Any] = field(default_factory=dict)
    # Wire array element widths extracted from the elaborated model.
    # Maps wire-array name (e.g. "free_entries") → element bit width.
    wire_array_widths: Dict[str, int] = field(default_factory=dict)
    # Wire array sizes (number of elements) extracted from the elaborated model.
    # Maps wire-array name (e.g. "free_entries") → array length.
    wire_array_sizes: Dict[str, int] = field(default_factory=dict)


def _eval_const(node: ast.expr, config: Dict[str, Any]) -> Any:
    """Evaluate a constant or config-referencing expression to a Python value."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return config.get(node.id)
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "s":
            return config.get(node.attr)
    if isinstance(node, ast.BinOp):
        left = _eval_const(node.left, config)
        right = _eval_const(node.right, config)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Div):
            return left // right
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
    return None


def _extract_rtl_type_info(construct_tree: ast.AST,
                           config_params: Dict[str, Any]) -> Tuple[
                               Dict[str, Tuple[int, int, List[str]]],
                               Dict[str, int],
                               Dict[str, Any]]:
    """Extract array specs, field widths, and type aliases from construct().

    Parses the construct() AST to find:
    - 2D Wire array declarations: s.entries = [[Wire(Type) for ...] for ...]
    - Type aliases: WayBitsType = mk_bits(s.way_bits)
    - BitStruct type aliases: EntryBits = mk_btb_entry_bits(...)

    Returns:
        (array_specs, field_widths, type_aliases)
    """
    cfg = dict(config_params)
    # Compute derived config values
    cfg_assoc = cfg.get("cfg_assoc", 2)
    cfg_num_entries = cfg.get("cfg_num_entries", 4)
    cfg["assoc"] = cfg_assoc
    cfg["num_entries"] = cfg_num_entries
    cfg["num_sets"] = cfg_num_entries // cfg_assoc
    cfg["tag_bits"] = cfg.get("cfg_tag_bits", 4)
    cfg["addr_bits"] = cfg.get("cfg_addr_bits", 8)
    cfg["inst_shift"] = cfg.get("cfg_inst_shift", 2)
    cfg["num_threads"] = cfg.get("cfg_num_threads", 1)
    cfg["set_bits"] = max(1, (cfg["num_sets"] - 1).bit_length())
    cfg["way_bits"] = max(1, (cfg_assoc - 1).bit_length())
    cfg["tid_bits"] = max(1, (cfg["num_threads"] - 1).bit_length())
    cfg["ptr_bits"] = max(1, (cfg.get("cfg_depth", 4) - 1).bit_length())
    cfg["count_bits"] = max(1, cfg.get("cfg_depth", 4).bit_length())

    # Extract local variable assignments (e.g. alloc_n = max(1, ...)) so
    # that array-dimension expressions like range(alloc_n) can be evaluated.
    local_vars = _extract_local_vars(construct_tree, cfg)
    cfg.update(local_vars)

    type_aliases: Dict[str, Any] = {}

    # Extract type aliases from local variable assignments
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Call):
                    if isinstance(node.value.func, ast.Name):
                        fn = node.value.func.id
                        if fn == "mk_bits":
                            type_aliases[target.id] = {
                                "kind": "bits",
                                "width_expr": node.value.args[0],
                            }
                        elif fn.startswith("mk_") and "entry" in fn.lower():
                            type_aliases[target.id] = {
                                "kind": "bitstruct",
                                "fields": None,
                            }

    array_specs: Dict[str, Tuple[int, int, List[str]]] = {}
    extra_field_widths: Dict[str, int] = {}

    # Extract 2D and 1D array declarations from list comprehensions
    for node in ast.walk(construct_tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and \
                   isinstance(target.value, ast.Name) and \
                   target.value.id == "s":
                    var_name = target.attr
                    if isinstance(node.value, ast.ListComp):
                        spec = _try_parse_2d_listcomp(
                            node.value, type_aliases, cfg, var_name)
                        if spec is None:
                            spec = _try_parse_1d_listcomp(
                                node.value, type_aliases, cfg, var_name)
                        if spec:
                            if len(spec) == 4:
                                dim1, dim2, fields, fw = spec
                                array_specs[var_name] = (dim1, dim2, fields)
                                # Prefix 1D array field widths with the array
                                # name so different arrays can share a field
                                # name (e.g. "value") with different widths.
                                for f, w in fw.items():
                                    extra_field_widths[f"{var_name}_{f}"] = w
                            else:
                                array_specs[var_name] = spec

    # Compute field widths
    tag_bits = cfg.get("cfg_tag_bits", 4)
    addr_bits = cfg.get("cfg_addr_bits", 8)
    way_bits = cfg["way_bits"]

    field_widths: Dict[str, int] = dict(extra_field_widths)
    for var_name, (dim1, dim2, fields) in array_specs.items():
        for f in fields:
            if f in ("valid", "is_call", "is_return", "is_indirect",
                     "is_uncond", "inst_size"):
                field_widths[f] = 0  # Bool
            elif f == "tag":
                field_widths[f] = tag_bits
            elif f == "target":
                field_widths[f] = addr_bits
            elif f == "branch_type":
                field_widths[f] = 3
            elif f == "way":
                field_widths[f] = way_bits

    # Fill in BitStruct field info from array specs
    for alias_info in type_aliases.values():
        if alias_info["kind"] == "bitstruct" and alias_info["fields"] is None:
            for _arr, (_d1, _d2, fields) in array_specs.items():
                if len(fields) > 1:
                    alias_info["fields"] = list(fields)
                    break

    # If no array_specs found, use defaults based on config
    if not array_specs:
        entry_fields = ["valid", "tag", "target", "branch_type",
                        "is_call", "is_return", "is_indirect", "is_uncond",
                        "inst_size"]
        num_sets = cfg["num_sets"]
        array_specs = {
            "entries": (num_sets, cfg_assoc, entry_fields),
            "lru": (num_sets, cfg_assoc, ["way"]),
        }
        field_widths = {
            "valid": 0, "tag": tag_bits, "target": addr_bits,
            "branch_type": 3, "is_call": 0, "is_return": 0,
            "is_indirect": 0, "is_uncond": 0, "inst_size": 0,
            "way": way_bits,
        }

    return array_specs, field_widths, type_aliases


def _try_parse_2d_listcomp(node: ast.ListComp,
                           type_aliases: Dict[str, Any],
                           config: Dict[str, Any],
                           var_name: str) -> Optional[Tuple[int, int, List[str]]]:
    """Parse a 2D list comprehension to extract dimensions and fields.

    Pattern: [[Wire(Type) for _ in range(N)] for _ in range(M)]
    Returns: (M, N, [field_names]) or None
    """
    # Outer: [... for _ in range(M)]
    if len(node.generators) != 1:
        return None
    outer_gen = node.generators[0]
    if not isinstance(outer_gen.iter, ast.Call) or \
       not isinstance(outer_gen.iter.func, ast.Name) or \
       outer_gen.iter.func.id != "range":
        return None

    outer_args = [_eval_const(a, config) for a in outer_gen.iter.args]
    if len(outer_args) == 1:
        dim1 = outer_args[0]
    elif len(outer_args) == 2:
        dim1 = outer_args[1] - outer_args[0]
    else:
        return None
    if not isinstance(dim1, int):
        return None

    # Inner: [Wire(Type) for _ in range(N)]
    inner = node.elt
    if not isinstance(inner, ast.ListComp):
        return None
    if len(inner.generators) != 1:
        return None
    inner_gen = inner.generators[0]
    if not isinstance(inner_gen.iter, ast.Call) or \
       not isinstance(inner_gen.iter.func, ast.Name) or \
       inner_gen.iter.func.id != "range":
        return None

    inner_args = [_eval_const(a, config) for a in inner_gen.iter.args]
    if len(inner_args) == 1:
        dim2 = inner_args[0]
    elif len(inner_args) == 2:
        dim2 = inner_args[1] - inner_args[0]
    else:
        return None
    if not isinstance(dim2, int):
        return None

    # Get element type and determine fields
    elem = inner.elt
    if isinstance(elem, ast.Call) and isinstance(elem.func, ast.Name) and \
       elem.func.id == "Wire" and len(elem.args) >= 1:
        arg = elem.args[0]
        if isinstance(arg, ast.Name):
            elem_type = arg.id
            if elem_type in type_aliases:
                info = type_aliases[elem_type]
                if info["kind"] == "bitstruct":
                    fields = info.get("fields") or [
                        "valid", "tag", "target", "branch_type",
                        "is_call", "is_return", "is_indirect", "is_uncond",
                        "inst_size",
                    ]
                    return (dim1, dim2, list(fields))
                elif info["kind"] == "bits":
                    return (dim1, dim2, ["way"])
            # Primitive BitsN types: Bits1, Bits3, Bits8, ...
            if elem_type.startswith("Bits"):
                try:
                    width = int(elem_type.replace("Bits", ""))
                except ValueError:
                    width = 8
                return (dim1, dim2, ["_"], {"_": width})
            # Type alias via mk_bits(...)
            if elem_type == "mk_bits" and len(elem.args) >= 1:
                width = _eval_const(elem.args[0], config)
                if width is None:
                    width = 8
                return (dim1, dim2, ["_"], {"_": width})

    return None


def _try_parse_1d_listcomp(node: ast.ListComp,
                           type_aliases: Dict[str, Any],
                           config: Dict[str, Any],
                           var_name: str) -> Optional[Tuple]:
    """Parse a 1D list comprehension to extract dimensions and field width.

    Pattern: s.xxx = [Wire(Type) for _ in range(N)]
    Returns: (N, 1, [field_name], {field_name: width}) or None
    """
    if len(node.generators) != 1:
        return None
    gen = node.generators[0]
    if not isinstance(gen.iter, ast.Call) or \
       not isinstance(gen.iter.func, ast.Name) or \
       gen.iter.func.id != "range":
        return None

    args = [_eval_const(a, config) for a in gen.iter.args]
    if len(args) == 1:
        dim1 = args[0]
    elif len(args) == 2:
        dim1 = args[1] - args[0]
    else:
        return None
    if not isinstance(dim1, int):
        return None

    elem = node.elt
    if not (isinstance(elem, ast.Call) and isinstance(elem.func, ast.Name) and
            elem.func.id == "Wire" and len(elem.args) >= 1):
        return None

    arg = elem.args[0]
    width = None
    field = "value"

    if isinstance(arg, ast.Name):
        elem_type = arg.id
        if elem_type in type_aliases:
            info = type_aliases[elem_type]
            if info["kind"] == "bitstruct":
                fields = info.get("fields") or [
                    "valid", "tag", "target", "branch_type",
                    "is_call", "is_return", "is_indirect", "is_uncond",
                    "inst_size",
                ]
                return (dim1, 1, list(fields))
            elif info["kind"] == "bits":
                width_expr = info.get("width_expr")
                if width_expr is not None:
                    width = _eval_const(width_expr, config)
        if elem_type.startswith("Bits"):
            try:
                width = int(elem_type.replace("Bits", ""))
            except ValueError:
                width = 8
    elif isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name):
        if arg.func.id == "mk_bits" and len(arg.args) >= 1:
            width = _eval_const(arg.args[0], config)

    if width is None:
        width = 8

    return (dim1, 1, [field], {field: width})


def _extract_local_vars(construct_tree: ast.AST,
                        config: Dict[str, Any]) -> Dict[str, Any]:
    """Extract local variable assignments from construct() top-level body.

    Evaluates expressions like:
        idx_bits = max(1, cfg_depth.bit_length())
        count_bits = cfg_depth.bit_length() + 1

    These local variables are needed for type alias resolution
    (mk_bits(idx_bits)) and slice bounds in the RTL translator.
    """
    result = {}

    for stmt in ast.walk(construct_tree):
        if not isinstance(stmt, ast.Assign):
            continue
        # Only top-level assignments (not inside if/for)
        # ast.walk visits all nodes, so we check the target is a simple Name
        for target in stmt.targets:
            if not isinstance(target, ast.Name):
                continue
            var_name = target.id
            # Skip if already in config
            if var_name in config:
                continue
            # Try to evaluate the RHS
            try:
                val = _eval_local_expr(stmt.value, config, result)
                if val is not None:
                    result[var_name] = val
            except Exception:
                pass

    return result


def _eval_local_expr(node: ast.expr, config: Dict[str, Any],
                     local_vars: Dict[str, Any]) -> Any:
    """Evaluate a local variable expression using config + previously eval'd locals."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return config.get(node.id, local_vars.get(node.id))
    if isinstance(node, ast.Attribute):
        # s.cfg_depth → config["cfg_depth"]
        if isinstance(node.value, ast.Name) and node.value.id == "s":
            return config.get(node.attr)
        return None
    if isinstance(node, ast.BinOp):
        left = _eval_local_expr(node.left, config, local_vars)
        right = _eval_local_expr(node.right, config, local_vars)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Div):
            return left // right
    if isinstance(node, ast.Call):
        # max(1, x.bit_length()) or x.bit_length()
        if isinstance(node.func, ast.Name):
            if node.func.id == "max":
                args = [_eval_local_expr(a, config, local_vars) for a in node.args]
                if all(a is not None for a in args):
                    return max(args)
            elif node.func.id == "min":
                args = [_eval_local_expr(a, config, local_vars) for a in node.args]
                if all(a is not None for a in args):
                    return min(args)
            elif node.func.id == "int":
                val = _eval_local_expr(node.args[0], config, local_vars)
                return int(val) if val is not None else None
            elif node.func.id == "len":
                val = _eval_local_expr(node.args[0], config, local_vars)
                return len(val) if val is not None else None
            elif node.func.id.startswith("Bits") and node.func.id[4:].isdigit():
                n = int(node.func.id[4:])
                val = _eval_local_expr(node.args[0], config, local_vars) \
                    if node.args else 0
                if val is not None:
                    return val & ((1 << n) - 1)
                return None
        # Method calls: x.bit_length(), x.bit_length() + 1, etc.
        if isinstance(node.func, ast.Attribute):
            obj = _eval_local_expr(node.func.value, config, local_vars)
            if obj is None:
                return None
            if node.func.attr == "bit_length":
                return obj.bit_length()
    if isinstance(node, ast.IfExp):
        cond = _eval_local_expr(node.test, config, local_vars)
        body = _eval_local_expr(node.body, config, local_vars)
        orelse = _eval_local_expr(node.orelse, config, local_vars)
        if cond is not None and body is not None and orelse is not None:
            return body if cond else orelse
    return None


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
    # Wire array widths: maps wire-array name → element bit width.
    # Used by the translator to create correctly-sized symbolic variables
    # for local wire arrays (free_entries, alloc_idx, tmp_*, etc.) that
    # are not in the FV config's array_specs.
    wire_array_widths: Dict[str, int] = {}
    # Wire array sizes: maps wire-array name → number of elements.
    wire_array_sizes: Dict[str, int] = {}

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
        elif isinstance(attr, list) and attr:
            # Wire array: s.xxx = [Wire(Type) for ... in range(N)]
            # Extract the element width from the first element.
            first = attr[0]
            first_type = type(first).__name__
            if first_type in ("Wire", "OutPort", "InPort"):
                elem_width = _get_signal_width(first)
                if elem_width > 0:
                    wire_array_widths[attr_name] = elem_width
                    wire_array_sizes[attr_name] = len(attr)

    # Extract reset values by running sim_reset
    reset_values = {}
    try:
        from pymtl3.passes.backends.verilog import VerilogTranslationPass
    except ImportError:
        pass

    # Get the source code of the construct method to find @update_ff
    import textwrap
    construct_src = inspect.getsource(model_class.construct)
    construct_src = textwrap.dedent(construct_src)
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

    # Extract array specs, field widths, and type aliases from construct()
    array_specs, field_widths, type_aliases = _extract_rtl_type_info(
        construct_tree, params)

    # Extract local variables from construct() (e.g., idx_bits = max(1, ...))
    # These are needed for type alias resolution (mk_bits(idx_bits))
    local_vars = _extract_local_vars(construct_tree, params)
    config_params_with_locals = dict(params)
    config_params_with_locals.update(local_vars)

    return RTLAnalysis(
        model=model,
        model_name=model_name,
        config_params=config_params_with_locals,
        state_signals=state_signals,
        input_signals=input_signals,
        reset_values=reset_values,
        update_ff_src=ast.unparse(update_ff_ast) if update_ff_ast else None,
        update_src="\n".join(ast.unparse(n) for n in update_asts),
        update_ff_ast=update_ff_ast,
        update_asts=update_asts,
        array_specs=array_specs,
        field_widths=field_widths,
        type_aliases=type_aliases,
        wire_array_widths=wire_array_widths,
        wire_array_sizes=wire_array_sizes,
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
        "reduce_and", "reduce_or", "reduce_xor", "trunc",
    }

    def __init__(self, state_vars: Dict[str, Any], input_vars: Dict[str, Any],
                 config_params: Dict[str, Any],
                 helper_asts: Optional[Dict[str, ast.FunctionDef]] = None,
                 array_specs: Optional[Dict[str, Tuple[int, int, List[str]]]] = None,
                 field_widths: Optional[Dict[str, int]] = None,
                 type_aliases: Optional[Dict[str, Any]] = None,
                 state_name_map: Optional[Dict[str, str]] = None,
                 scalar_mappings: Optional[Dict[str, Dict[int, str]]] = None,
                 wire_array_widths: Optional[Dict[str, int]] = None,
                 wire_array_sizes: Optional[Dict[str, int]] = None):
        self.state = state_vars      # Current state (Z3 vars)
        self.inputs = input_vars     # Inputs (Z3 vars)
        self.config = dict(config_params)  # Config (concrete Python values)
        self.next_state = dict(state_vars)  # Next state (start with current)
        self.helper_asts = helper_asts or {}  # name → AST of pure helpers
        self._inlining_stack: List[str] = []  # Track inlining to detect recursion
        self.array_specs = array_specs or {}   # {name: (dim1, dim2, [fields])}
        self.field_widths = field_widths or {}  # {field_name: width}
        self.type_aliases = type_aliases or {}  # {name: {kind, ...}}
        self.state_name_map = state_name_map or {}  # RTL name → CL/canonical name
        self.scalar_mappings = scalar_mappings or {}  # CL array name → {idx: scalar name}
        self.wire_array_widths = wire_array_widths or {}  # {name: elem_width}
        self.wire_array_sizes = wire_array_sizes or {}    # {name: array_length}
        self._sym_cache: Dict[str, Any] = {}   # Cache for symbolic variables
        # Z3 Array cache for 1D state arrays accessed with symbolic indices.
        # Maps canonical base name → z3.Array value.  Invalidated on any write
        # to the corresponding flat variables so the next read rebuilds it.
        # This prevents the O(dim^n) expression blowup that occurs when a
        # free-list traversal (for _ in range(depth): curr = arr[curr]) is
        # translated to nested If-chains over flat variables.
        self._z3_arrays: Dict[str, Any] = {}
        # Tracks arrays that have been promoted to "Array-authoritative" mode
        # via a symbolic-index Store.  Once promoted, all reads and writes go
        # through the Z3 Array (Select/Store); flat variables are stale until
        # _flush_z3_arrays_to_flats() is called at the end of translation.
        # This prevents the O(N*dim) If-chain blowup from repeated symbolic-
        # index writes (e.g. the StorageManager data-update loop).
        self._z3_arrays_authoritative: set = set()
        self._populate_derived_config()

    def _canonical_state_name(self, rtl_name: str) -> str:
        """Map an RTL state name to the canonical (CL) shared-state key."""
        return self.state_name_map.get(rtl_name, rtl_name)

    # --------------------------------------------------
    # Z3 Array support for symbolic 1D array indexing
    # --------------------------------------------------

    def _z3_array_index_bits(self, dim1: int) -> int:
        """Return the bit width needed to address dim1 elements."""
        return max(1, (dim1 - 1).bit_length()) if dim1 > 1 else 1

    def _z3_array_lookup_base(self, base_name: str) -> Optional[Tuple[str, Tuple]]:
        """Find the canonical base name and array spec for a 1D array.

        Returns (canonical_base, spec) or None if the array is not a 1D
        single-field array registered in array_specs.
        """
        canonical = self._canonical_state_name(base_name)
        spec = self.array_specs.get(canonical)
        lookup_base = canonical
        if spec is None:
            spec = self.array_specs.get(base_name)
            lookup_base = base_name
        if spec is None:
            return None
        dim1, dim2, fields = spec
        # Only 1D arrays (dim2 == 1) with a single field are supported.
        if dim2 != 1 or len(fields) != 1:
            return None
        return lookup_base, spec

    def _get_or_build_z3_array(self, base_name: str) -> Optional[Any]:
        """Build (or return cached) Z3 Array for a 1D state array.

        The Array is built from the current flat variables in next_state
        (or state, for read-only committed arrays).  The cache is
        invalidated by _invalidate_z3_array() whenever a write modifies
        the flat variables.

        Returns a z3.Array of sort Array(BitVecSort(idx_bits), BitVecSort(elem_width)),
        or None if the array is not a supported 1D single-field array.
        """
        lookup = self._z3_array_lookup_base(base_name)
        if lookup is None:
            return None
        lookup_base, spec = lookup
        dim1, dim2, fields = spec
        field_name = fields[0]

        if lookup_base in self._z3_arrays:
            return self._z3_arrays[lookup_base]

        # Determine element width
        prefixed = f"{lookup_base}_{field_name}"
        elem_width = self.field_widths.get(
            prefixed, self.field_widths.get(field_name, 8))
        if elem_width == 0:
            # Bool field — represent as BitVec(1)
            elem_width = 1

        idx_bits = self._z3_array_index_bits(dim1)

        # Build the Array from flat variables.  Use next_state if the
        # flat vars exist there (they always should after _build_flat_vars),
        # otherwise fall back to state.
        storage = self.next_state if self._z3_arrays_storage_is_next(lookup_base) else self.state

        arr = z3.Array(f"z3arr_{lookup_base}",
                       z3.BitVecSort(idx_bits),
                       z3.BitVecSort(elem_width))
        # Populate with Store operations.  We use K (constant array) as the
        # base and Store each element.  Z3 simplifies this efficiently.
        default_val = BitVecVal(0, elem_width)
        arr = z3.K(z3.BitVecSort(idx_bits), default_val)
        for i in range(dim1):
            flat_name = self._z3_array_flat_name(lookup_base, i, field_name, dim2)
            val = storage.get(flat_name)
            if val is None:
                val = default_val
            else:
                # Coerce val to elem_width if needed
                val = self._coerce_to_bv_width(val, elem_width)
            arr = z3.Store(arr, BitVecVal(i, idx_bits), val)

        self._z3_arrays[lookup_base] = arr
        return arr

    def _z3_arrays_storage_is_next(self, lookup_base: str) -> bool:
        """Return True if the array's flat vars live in next_state.

        For the RTL translator, all flat vars are in next_state (which is
        initialized from state).  The CL translator overrides this to
        handle _next_* intermediate arrays.
        """
        return True

    def _z3_array_flat_name(self, lookup_base: str, i: int,
                            field_name: str, dim2: int) -> str:
        """Return the flat variable name for array element i.

        RTL convention: 1D arrays (dim2==1) use ``base_{i}_{field}``;
        2D arrays use ``base_{i}_0_{field}``.
        The CL translator overrides this to always include the way index.
        """
        if dim2 == 1:
            return f"{lookup_base}_{i}_{field_name}"
        return f"{lookup_base}_{i}_0_{field_name}"

    def _coerce_to_bv_width(self, val: Any, width: int) -> Any:
        """Coerce a Z3 value to a BitVec of the specified width."""
        if not hasattr(val, 'sort'):
            if isinstance(val, bool):
                return BitVecVal(int(val), width)
            if isinstance(val, int):
                return BitVecVal(val, width)
            return BitVecVal(0, width)
        sort = val.sort()
        if sort.name() == 'bv':
            if sort.size() == width:
                return val
            if sort.size() > width:
                return Extract(width - 1, 0, val)
            return ZeroExt(width - sort.size(), val)
        if sort.name() == 'Bool':
            return If(val, BitVecVal(1, width), BitVecVal(0, width))
        return BitVecVal(0, width)

    def _invalidate_z3_array(self, base_name: str) -> None:
        """Invalidate the cached Z3 Array for base_name (and its aliases).

        Called after any write to the array's flat variables so that the
        next symbolic read rebuilds the Array from the updated flats.
        """
        canonical = self._canonical_state_name(base_name)
        self._z3_arrays.pop(canonical, None)
        self._z3_arrays.pop(base_name, None)
        # Also invalidate _next_* / _state_* counterparts
        if canonical.startswith("_next_"):
            self._z3_arrays.pop(canonical.replace("_next_", "_state_", 1), None)
        elif canonical.startswith("_state_"):
            self._z3_arrays.pop(canonical.replace("_state_", "_next_", 1), None)

    def _invalidate_all_z3_arrays(self) -> None:
        """Invalidate all cached Z3 Arrays (e.g. after visit_If merge).

        Only clears non-authoritative arrays.  Authoritative arrays (those
        promoted via a symbolic-index Store) are preserved because their
        Array value is the primary storage — flat variables are stale.
        """
        for key in list(self._z3_arrays.keys()):
            if key not in self._z3_arrays_authoritative:
                del self._z3_arrays[key]

    def _z3_array_is_authoritative(self, base_name: str) -> bool:
        """Return True if the array's Z3 Array is the primary storage
        (i.e. a symbolic-index Store has promoted it)."""
        canonical = self._canonical_state_name(base_name)
        return (canonical in self._z3_arrays_authoritative
                or base_name in self._z3_arrays_authoritative)

    def _z3_array_store(self, base_name: str, idx: Any, val: Any) -> bool:
        """Store val at idx in the Z3 Array for base_name.

        Promotes the array to authoritative mode if not already.  Once
        promoted, the Z3 Array is the primary storage; flat variables are
        stale until _flush_z3_arrays_to_flats() runs at the end.

        Returns True if the store succeeded, False if the array is not a
        supported 1D single-field array.
        """
        lookup = self._z3_array_lookup_base(base_name)
        if lookup is None:
            return False
        lookup_base, spec = lookup
        dim1, dim2, fields = spec
        field_name = fields[0]

        # Build or retrieve the current Array value.
        if lookup_base in self._z3_arrays:
            arr = self._z3_arrays[lookup_base]
        else:
            arr = self._get_or_build_z3_array(base_name)
            if arr is None:
                return False

        # Promote to authoritative mode.
        self._z3_arrays_authoritative.add(lookup_base)

        # Determine element width.
        prefixed = f"{lookup_base}_{field_name}"
        elem_width = self.field_widths.get(
            prefixed, self.field_widths.get(field_name, 8))
        if elem_width == 0:
            elem_width = 1

        idx_bits = self._z3_array_index_bits(dim1)

        # Coerce idx and val to the Array's sort.
        idx_bv = self._coerce_to_bv_width(idx, idx_bits)
        val_bv = self._coerce_to_bv_width(val, elem_width)

        # Store and update cache.
        arr = z3.Store(arr, idx_bv, val_bv)
        self._z3_arrays[lookup_base] = arr
        return True

    def _flush_z3_arrays_to_flats(self) -> None:
        """Write Select(arr, i) back to flat variables for all authoritative Arrays.

        Called at the end of translation so the returned next_state dict
        (which the equivalence check compares field-by-field) reflects all
        symbolic-index Stores.
        """
        for lookup_base in list(self._z3_arrays_authoritative):
            arr = self._z3_arrays.get(lookup_base)
            if arr is None:
                continue
            lookup = self._z3_array_lookup_base(lookup_base)
            if lookup is None:
                continue
            _, spec = lookup
            dim1, dim2, fields = spec
            field_name = fields[0]
            idx_bits = self._z3_array_index_bits(dim1)
            storage = (self.next_state
                       if self._z3_arrays_storage_is_next(lookup_base)
                       else self.state)
            for i in range(dim1):
                flat_name = self._z3_array_flat_name(
                    lookup_base, i, field_name, dim2)
                if flat_name in storage:
                    storage[flat_name] = z3.Select(
                        arr, BitVecVal(i, idx_bits))

    def _populate_derived_config(self):
        """Populate derived config values (tag_bits, num_sets, etc.) from cfg_*."""
        cfg = self.config
        if "cfg_assoc" in cfg:
            cfg.setdefault("assoc", cfg["cfg_assoc"])
        if "cfg_num_entries" in cfg and "cfg_assoc" in cfg:
            cfg.setdefault("num_entries", cfg["cfg_num_entries"])
            cfg.setdefault("num_sets", cfg["cfg_num_entries"] // cfg["cfg_assoc"])
        if "cfg_tag_bits" in cfg:
            cfg.setdefault("tag_bits", cfg["cfg_tag_bits"])
        if "cfg_inst_shift" in cfg:
            cfg.setdefault("inst_shift", cfg["cfg_inst_shift"])
        if "cfg_num_threads" in cfg:
            cfg.setdefault("num_threads", cfg["cfg_num_threads"])
        if "cfg_addr_bits" in cfg:
            cfg.setdefault("addr_bits", cfg["cfg_addr_bits"])

        num_sets = cfg.get("num_sets", 2)
        assoc = cfg.get("assoc", 2)
        num_threads = cfg.get("num_threads", 1)
        cfg.setdefault("set_bits", max(1, (num_sets - 1).bit_length()))
        cfg.setdefault("way_bits", max(1, (assoc - 1).bit_length()))
        cfg.setdefault("tid_bits", max(1, (num_threads - 1).bit_length()))

    def _initialize_wire_arrays(self):
        """Initialize wire arrays as local lists of Z3 symbolic variables.

        RTL models declare scratch wire arrays (e.g. s.free_entries,
        s.alloc_idx, s.tmp_nxt_ptr) outside @update and write/read them
        inside @update with @= (combinational assign).  The translator
        tracks these as local lists in self.config so that subscript
        writes and reads are consistent.

        Without this, writes to wire arrays are silently dropped and reads
        return unconstrained symbolic variables, producing incorrect Z3
        constraints.
        """
        for name, width in self.wire_array_widths.items():
            size = self.wire_array_sizes.get(name, 0)
            if size == 0:
                continue
            # Skip if already in array_specs (state arrays are tracked there)
            if name in self.array_specs:
                continue
            # Create a list of Z3 symbolic variables for this wire array.
            # Use width 1 for Bool (width == 0) to allow BitVec operations.
            bv_width = width if width > 0 else 1
            lst = []
            for i in range(size):
                var_name = f"wire_{name}_{i}"
                if bv_width == 1 and width == 0:
                    lst.append(Bool(var_name))
                else:
                    lst.append(BitVec(var_name, bv_width))
            self.config[name] = lst

    def _is_wire_array(self, base_name: str) -> bool:
        """Return True if base_name is a tracked wire array."""
        return base_name in self.wire_array_widths and base_name not in self.array_specs

    def _wire_array_write(self, base_name: str, idx: Any, val: Any) -> bool:
        """Write to a wire array tracked as a local list.

        Returns True if the write was handled, False if base_name is not
        a wire array.
        """
        if not self._is_wire_array(base_name):
            return False
        lst = self.config.get(base_name)
        if not isinstance(lst, list):
            return False
        # Coerce val to the wire array's element width
        width = self.wire_array_widths.get(base_name, 8)
        bv_width = width if width > 0 else 1
        val = self._coerce_to_bv_width(val, bv_width)

        if isinstance(idx, int) and 0 <= idx < len(lst):
            lst[idx] = val
        else:
            # Symbolic index — update each element conditionally
            for i in range(len(lst)):
                cond = (idx == i)
                lst[i] = If(cond, val, lst[i])
        return True

    def _wire_array_read(self, base_name: str, idx: Any) -> Optional[Any]:
        """Read from a wire array tracked as a local list.

        Returns the Z3 value, or None if base_name is not a wire array.
        """
        if not self._is_wire_array(base_name):
            return None
        lst = self.config.get(base_name)
        if not isinstance(lst, list):
            return None
        if isinstance(idx, int) and 0 <= idx < len(lst):
            return lst[idx]
        # Symbolic index — build If-chain mux over elements.
        # For small arrays (depth <= 8) this is manageable.
        result = None
        for i, elem in enumerate(lst):
            if result is None:
                result = elem
            else:
                result = If(idx == i, elem, result)
        return result

    def _infer_signal_width(self, name: str) -> int:
        """Infer the bit width of a signal from its name or field_widths."""
        if name in self.field_widths:
            return self.field_widths[name]
        # Check wire array widths extracted from the elaborated model.
        # The name may be a bare array name (e.g. "free_entries") or a
        # flattened element name (e.g. "free_entries_3").
        if name in self.wire_array_widths:
            return self.wire_array_widths[name]
        base = name.split("_")[0] if "_" in name else name
        # Try progressively longer prefixes for names like "alloc_idx_0"
        parts = name.split("_")
        for i in range(len(parts), 0, -1):
            prefix = "_".join(parts[:i])
            if prefix in self.wire_array_widths:
                return self.wire_array_widths[prefix]
        # Heuristic based on name suffixes
        if any(name.endswith(s) for s in (
                "_val", "_rdy", "_hit", "_pending", "_is_set", "_match",
                "_call", "_return", "_indirect", "_uncond", "_size")):
            return 0  # Bool
        if name == "reset":
            return 0
        if name.endswith("_way") or name == "update_target_way" or \
           name == "access_hit_way" or name == "access_pending_way":
            return self.config.get("way_bits", 1)
        if name.endswith("_set") or name in (
                "access_set_idx", "access_pending_set", "access_hit_set",
                "update_set_idx"):
            return self.config.get("set_bits", 1)
        if name.endswith("_tag") or name in ("access_tag", "update_tag"):
            return self.config.get("tag_bits", 4)
        if "pc" in name:
            return self.config.get("addr_bits", 8)
        if "target" in name:
            return self.config.get("addr_bits", 8)
        if "branch_type" in name:
            return 3
        return 8  # Default

    def _get_or_create_symbolic(self, name: str, width: Optional[int] = None) -> Any:
        """Get a Z3 variable from state/inputs, or create a symbolic one."""
        if name in self.state:
            return self.state[name]
        if name in self.inputs:
            return self.inputs[name]
        if name in self._sym_cache:
            return self._sym_cache[name]
        if width is None:
            width = self._infer_signal_width(name)
        if width == 0:
            sym = Bool(f"sym_{name}")
        else:
            sym = BitVec(f"sym_{name}", width)
        self._sym_cache[name] = sym
        return sym

    def _resolve_subscript_index(self, slice_node: ast.expr) -> Any:
        """Resolve a subscript index to a Python value or Z3 expression."""
        if isinstance(slice_node, ast.Name):
            if slice_node.id in self.config:
                return self.config[slice_node.id]
        return self._resolve_expr(slice_node)

    def translate(self, func_ast: ast.FunctionDef) -> Dict[str, Any]:
        """Translate the function body and return next_state dict."""
        body = _strip_reset_branch(func_ast.body)
        import os
        dbg = os.environ.get("DEBUG_RTL_FV")
        for i, stmt in enumerate(body):
            if dbg:
                print(f"[RTL translate] up_ff stmt {i}: {type(stmt).__name__}", flush=True)
            self.visit(stmt)
            if dbg:
                print(f"[RTL translate] up_ff stmt {i} done", flush=True)
        # Flush authoritative Z3 Arrays back to flat variables so the
        # returned next_state dict reflects all symbolic-index Stores.
        self._flush_z3_arrays_to_flats()
        return self.next_state

    def _resolve_s_attr(self, node: ast.Attribute) -> Any:
        """Resolve s.xxx or nested s.xxx.yyy.zzz to a Z3 variable or config value.

        Handles:
        - s.reset → Bool("reset")
        - s.tag_bits, s.num_sets → config values (derived)
        - s.access_hit, s.access_pending → state/input Z3 vars or symbolic
        - s.access_req.val, s.access_req.msg.pc → flattened name lookup
        """
        # Flatten the attribute chain starting from the base
        parts = []
        cur = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        parts.reverse()

        # If base is a subscript on s.xxx, e.g. s.alloc_recv[i].val,
        # flatten to "xxx_i_val" and look it up.
        if isinstance(cur, ast.Subscript) and \
           isinstance(cur.value, ast.Attribute) and \
           isinstance(cur.value.value, ast.Name) and \
           cur.value.value.id == "s":
            base_name = cur.value.attr
            idx = self._resolve_subscript_index(cur.slice)
            if isinstance(idx, int):
                flat_parts = [base_name, str(idx)] + parts
                flat_name = "_".join(flat_parts)
                if flat_name in self.state:
                    return self.state[flat_name]
                if flat_name in self.inputs:
                    return self.inputs[flat_name]
                if flat_name in self.config:
                    return self.config[flat_name]
                if flat_name in self.next_state:
                    return self.next_state[flat_name]
                return self._get_or_create_symbolic(flat_name)

        if not isinstance(cur, ast.Name):
            raise NotImplementedError(
                f"Cannot resolve attribute: {ast.dump(node)}")

        # If base is not "s", check if it's a local variable (e.g., entry.valid)
        if cur.id != "s":
            return self._resolve_local_attr(cur.id, parts)

        # Single-level: s.xxx
        if len(parts) == 1:
            attr = self._canonical_state_name(parts[0])
            if attr == "reset":
                return self.inputs.get("reset", Bool("reset"))
            if attr in self.state:
                return self.state[attr]
            if attr in self.inputs:
                return self.inputs[attr]
            if attr in self.config:
                return self.config[attr]
            # Wires computed by @update are stored in next_state
            if attr in self.next_state:
                return self.next_state[attr]
            # Create symbolic variable for unknown signals (combinational wires)
            return self._get_or_create_symbolic(attr)

        # Multi-level: s.xxx.yyy.zzz → flatten to "xxx_yyy_zzz"
        parts[0] = self._canonical_state_name(parts[0])
        flat_name = "_".join(parts)
        last_part = parts[-1]

        # Check flat name in state/inputs/config/next_state
        if flat_name in self.state:
            return self.state[flat_name]
        if flat_name in self.inputs:
            return self.inputs[flat_name]
        if flat_name in self.config:
            return self.config[flat_name]
        if flat_name in self.next_state:
            return self.next_state[flat_name]

        # Try last part in inputs (e.g., "pc" for "access_req_msg_pc")
        if last_part in self.inputs:
            return self.inputs[last_part]

        # Try first part as a config/signal name
        if parts[0] in self.config:
            return self.config[parts[0]]

        # Create symbolic variable for unknown nested signals
        return self._get_or_create_symbolic(flat_name)

    def _resolve_local_attr(self, var_name: str, field_parts: List[str]) -> Any:
        """Resolve local_var.field where local_var holds a dict (BitStruct proxy).

        When entry = s.entries[set_idx][way] assigns a dict of field→Z3_var,
        entry.valid returns the Z3 var for the "valid" field.
        """
        val = self.config.get(var_name)
        if val is not None:
            if isinstance(val, dict) and len(field_parts) == 1:
                field = field_parts[0]
                if field in val:
                    return val[field]
            if isinstance(val, dict) and len(field_parts) > 1:
                # Nested dict access
                cur_val = val
                for fp in field_parts:
                    if isinstance(cur_val, dict) and fp in cur_val:
                        cur_val = cur_val[fp]
                    else:
                        break
                else:
                    return cur_val

        # Fallback: create symbolic variable
        flat_name = f"{var_name}_{'_'.join(field_parts)}"
        return self._get_or_create_symbolic(flat_name)

    def _apply_compare_op(self, left: Any, right: Any, op: ast.cmpop) -> Any:
        """Apply a single comparison operator to two resolved values.

        Used by both single and chained comparison handling.  Coerces
        operands for == / != and uses unsigned ordering for <, >, <=, >=
        on BitVec (matching hardware semantics).
        """
        if isinstance(op, ast.Eq):
            left, right = _coerce_eq_operands(left, right)
            return left == right
        elif isinstance(op, ast.NotEq):
            left, right = _coerce_eq_operands(left, right)
            return left != right
        elif isinstance(op, ast.Lt):
            return _compare_op(left, right, lambda a, b: a < b, ULT)
        elif isinstance(op, ast.Gt):
            return _compare_op(left, right, lambda a, b: a > b, UGT)
        elif isinstance(op, ast.LtE):
            return _compare_op(left, right, lambda a, b: a <= b, ULE)
        elif isinstance(op, ast.GtE):
            return _compare_op(left, right, lambda a, b: a >= b, UGE)
        else:
            raise NotImplementedError(f"Compare: {type(op).__name__}")

    def _resolve_expr(self, node: ast.expr) -> Any:
        """Resolve a Python AST expression to a Z3 expression or Python value."""
        if isinstance(node, ast.Constant):
            return node.value

        if isinstance(node, ast.Name):
            # Could be a loop variable or config param
            if node.id in self.config:
                return self.config[node.id]
            # RTL storage manager uses INVALID as a local constant for the
            # all-ones pointer sentinel.
            if node.id == "INVALID":
                ptr_bits = self.config.get("ptr_bits", 3)
                return BitVecVal((1 << ptr_bits) - 1, ptr_bits)
            raise NotImplementedError(f"Unresolved name: {node.id}")

        if isinstance(node, ast.Attribute):
            # Field access on subscript result: s.entries[i][j].field
            if isinstance(node.value, ast.Subscript):
                val = self._resolve_expr(node.value)
                if isinstance(val, dict) and node.attr in val:
                    return val[node.attr]
                # If not a dict, try flat name lookup
                pass
            return self._resolve_s_attr(node)

        if isinstance(node, ast.BinOp):
            left = self._resolve_expr(node.left)
            right = self._resolve_expr(node.right)
            op = node.op
            # Coerce BitVec operands to a common width for arithmetic ops
            if isinstance(op, (ast.Add, ast.Sub, ast.Mult)):
                left, right = _coerce_arith_operands(left, right)
            if isinstance(op, ast.Add):
                return left + right
            elif isinstance(op, ast.Sub):
                return left - right
            elif isinstance(op, ast.Mult):
                return left * right
            elif isinstance(op, ast.BitAnd):
                return _bitwise_op(left, right, lambda a, b: a & b, And)
            elif isinstance(op, ast.BitOr):
                return _bitwise_op(left, right, lambda a, b: a | b, Or)
            elif isinstance(op, ast.BitXor):
                return _bitwise_op(left, right, lambda a, b: a ^ b, Xor)
            elif isinstance(op, ast.LShift):
                return left << right
            elif isinstance(op, ast.RShift):
                if hasattr(right, 'sort'):
                    return LShR(left, right)
                if not isinstance(right, int):
                    right = int(right)
                return LShR(left, right) if isinstance(left, int) else left >> right
            elif isinstance(op, ast.Mod):
                if isinstance(left, int) and isinstance(right, int):
                    return left % right
                # For BitVec, use URem (unsigned modulo)
                from z3 import URem
                if isinstance(left, int) and hasattr(right, 'sort'):
                    left = BitVecVal(left, right.sort().size())
                if isinstance(right, int) and hasattr(left, 'sort'):
                    right = BitVecVal(right, left.sort().size())
                return URem(left, right)
            else:
                raise NotImplementedError(f"BinOp: {type(op).__name__}")

        if isinstance(node, ast.UnaryOp):
            operand = self._resolve_expr(node.operand)
            if isinstance(node.op, ast.Invert):
                if isinstance(operand, BoolRef):
                    return Not(operand)
                return ~operand
            elif isinstance(node.op, ast.Not):
                return Not(operand)
            elif isinstance(node.op, ast.USub):
                return -operand
            else:
                raise NotImplementedError(f"UnaryOp: {type(node.op).__name__}")

        if isinstance(node, ast.Compare):
            left = self._resolve_expr(node.left)
            # Handle chained comparisons (e.g., 0 <= way < cfg_assoc) by
            # expanding to And of pairwise comparisons.  Python's ast
            # represents `a <= b < c` as left=a, ops=[LtE, Lt],
            # comparators=[b, c].
            if len(node.ops) != 1 or len(node.comparators) != 1:
                # Chained comparison: build And of each adjacent pair.
                # left op[0] comparators[0] op[1] comparators[1] ...
                results = []
                cur_left = left
                for op, comp in zip(node.ops, node.comparators):
                    cur_right = self._resolve_expr(comp)
                    results.append(self._apply_compare_op(cur_left, cur_right, op))
                    cur_left = cur_right
                if len(results) == 1:
                    return results[0]
                # Coerce all operands to Z3 Bool before And() — comparison
                # results may be Python bools or BitVec(1) that need coercion.
                coerced = []
                for r in results:
                    if isinstance(r, bool):
                        r = BoolVal(r)
                    elif isinstance(r, int):
                        r = BoolVal(r != 0)
                    elif hasattr(r, "sort") and r.sort().name() == "bv":
                        r = (r != 0)
                    coerced.append(r)
                return And(*coerced)
            right = self._resolve_expr(node.comparators[0])
            return self._apply_compare_op(left, right, node.ops[0])

        if isinstance(node, ast.BoolOp):
            values = [self._resolve_expr(v) for v in node.values]
            if isinstance(node.op, ast.And):
                return And(*values)
            elif isinstance(node.op, ast.Or):
                return Or(*values)
            else:
                raise NotImplementedError(f"BoolOp: {type(node.op).__name__}")

        if isinstance(node, ast.List):
            return [self._resolve_expr(elt) for elt in node.elts]

        if isinstance(node, ast.Call):
            return self._resolve_call(node)

        if isinstance(node, ast.Subscript):
            return self._resolve_subscript_read(node)

        if isinstance(node, ast.ListComp):
            return self._resolve_listcomp(node)

        if isinstance(node, ast.IfExp):
            cond = self._resolve_expr(node.test)
            body = self._resolve_expr(node.body)
            orelse = self._resolve_expr(node.orelse)
            # Coerce Python bool and BitVec(1) to Z3 Bool for If()
            if isinstance(cond, bool):
                cond = BoolVal(cond)
            elif isinstance(cond, int):
                cond = BoolVal(cond != 0)
            elif hasattr(cond, 'sort') and cond.sort().name() == 'bv':
                if cond.sort().size() == 1:
                    cond = cond != BitVecVal(0, 1)
                else:
                    cond = cond != BitVecVal(0, cond.sort().size())
            return If(cond, body, orelse)

        raise NotImplementedError(f"Cannot resolve expr: {type(node).__name__} = {ast.dump(node)}")

    def _resolve_listcomp(self, node: ast.ListComp) -> List[Any]:
        """Resolve a simple list comprehension over range(N).

        Supports patterns like:
            [s.alloc_recv[i].val for i in range(cfg_max_allocs_per_cycle)]
        """
        if len(node.generators) != 1:
            raise NotImplementedError(
                f"Only single-generator list comprehensions supported: {ast.dump(node)}"
            )
        gen = node.generators[0]
        if not isinstance(gen.target, ast.Name):
            raise NotImplementedError(
                f"List comprehension target must be a simple name: {ast.dump(node)}"
            )
        loop_var = gen.target.id
        if gen.ifs:
            raise NotImplementedError(
                f"List comprehension filters not supported: {ast.dump(node)}"
            )

        iter_val = self._resolve_expr(gen.iter)
        if not isinstance(iter_val, int):
            raise NotImplementedError(
                f"List comprehension iterator must be a constant range: {ast.dump(node)}"
            )

        saved = self.config.get(loop_var)
        result = []
        for i in range(iter_val):
            self.config[loop_var] = i
            result.append(self._resolve_expr(node.elt))
        if saved is not None:
            self.config[loop_var] = saved
        elif loop_var in self.config:
            del self.config[loop_var]
        return result

    def _resolve_subscript_read(self, node: ast.Subscript) -> Any:
        """Resolve subscript reads: s.xxx[idx], s.xxx[idx1][idx2], expr[a:b].

        For 2D reads on multi-field arrays (e.g., s.entries[i][j]):
            Returns a dict of {field_name: Z3_var}
        For 2D reads on single-field arrays (e.g., s.lru[i][j]):
            Returns the Z3 var directly
        For 1D reads (e.g., s.update_is_set[i]):
            Returns the Z3 var (symbolic if not in state)
        For bit slices (e.g., shifted[0:s.set_bits]):
            Returns Extract(upper-1, lower, value)
        """
        # Bit slice: expr[a:b] → Extract(b-1, a, expr)
        if isinstance(node.slice, ast.Slice):
            value = self._resolve_expr(node.value)
            lower = self._resolve_expr(node.slice.lower) \
                if node.slice.lower else 0
            upper = self._resolve_expr(node.slice.upper) \
                if node.slice.upper else None
            if isinstance(upper, int) and isinstance(lower, int):
                return Extract(upper - 1, lower, value)
            raise NotImplementedError(
                f"Slice bounds must be constant: {ast.dump(node)}")

        # 2D subscript: s.xxx[idx1][idx2]
        if isinstance(node.value, ast.Subscript) and \
           isinstance(node.value.value, ast.Attribute) and \
           isinstance(node.value.value.value, ast.Name) and \
           node.value.value.value.id == "s":
            base_name = node.value.value.attr
            idx1 = self._resolve_subscript_index(node.value.slice)
            idx2 = self._resolve_subscript_index(node.slice)
            return self._resolve_2d_subscript_read(base_name, idx1, idx2)

        # 1D subscript: s.xxx[idx]
        if isinstance(node.value, ast.Attribute) and \
           isinstance(node.value.value, ast.Name) and \
           node.value.value.id == "s":
            base_name = node.value.attr
            idx = self._resolve_subscript_index(node.slice)
            return self._resolve_1d_subscript_read(base_name, idx)

        # Local list subscript: local_var[idx]
        if isinstance(node.value, ast.Name):
            lst = self.config.get(node.value.id)
            if isinstance(lst, list):
                idx = self._resolve_subscript_index(node.slice)
                if isinstance(idx, int) and 0 <= idx < len(lst):
                    return lst[idx]
                # Symbolic index: build a chain of If() expressions over elements.
                # This works when the list length is small and bounded.
                result = None
                for i, elem in enumerate(lst):
                    cond = (idx == i)
                    if result is None:
                        result = elem
                    else:
                        result = If(cond, elem, result)
                if result is not None:
                    return result

        raise NotImplementedError(
            f"Cannot resolve subscript read: {ast.dump(node)}")

    def _resolve_2d_subscript_read(self, base_name: str, idx1: Any,
                                   idx2: Any) -> Any:
        """Read a 2D array element. Returns dict (multi-field) or Z3 var (single-field).
        
        base_name is canonicalized via state_name_map so RTL names (e.g. 'entries')
        map to the shared CL names (e.g. '_state_entries') used by the prover.
        """
        spec = self.array_specs.get(base_name)
        if spec is None:
            raise NotImplementedError(f"Unknown 2D array: {base_name}")

        dim1, dim2, fields = spec
        canonical_base = self._canonical_state_name(base_name)

        if isinstance(idx1, int) and isinstance(idx2, int):
            if len(fields) == 1:
                # Single-field array (e.g., lru) → return Z3 var directly
                flat_name = f"{canonical_base}_{idx1}_{idx2}_{fields[0]}"
                if flat_name in self.state:
                    return self.state[flat_name]
                if flat_name in self.next_state:
                    return self.next_state[flat_name]
                return self._get_or_create_symbolic(
                    flat_name, self.field_widths.get(fields[0], 8))
            else:
                # Multi-field array (e.g., entries) → return dict
                result = {}
                for field in fields:
                    flat_name = f"{canonical_base}_{idx1}_{idx2}_{field}"
                    if flat_name in self.state:
                        result[field] = self.state[flat_name]
                    elif flat_name in self.next_state:
                        result[field] = self.next_state[flat_name]
                    else:
                        result[field] = self._get_or_create_symbolic(
                            flat_name, self.field_widths.get(field, 8))
                return result

        # Symbolic indices — return first match (simplified for unrolled loops)
        if isinstance(idx1, int):
            for j in range(dim2):
                for field in fields:
                    flat_name = f"{canonical_base}_{idx1}_{j}_{field}"
                    if flat_name in self.state:
                        if len(fields) == 1:
                            return self.state[flat_name]
                        return {f: self.state.get(
                            f"{canonical_base}_{idx1}_{j}_{f}") for f in fields}

        # Both symbolic — return first match
        for i in range(dim1):
            for j in range(dim2):
                for field in fields:
                    flat_name = f"{canonical_base}_{i}_{j}_{field}"
                    if flat_name in self.state:
                        if len(fields) == 1:
                            return self.state[flat_name]
                        return {f: self.state.get(
                            f"{base_name}_{i}_{j}_{f}") for f in fields}

        raise NotImplementedError(
            f"Cannot resolve 2D subscript: {base_name}[{idx1}][{idx2}]")

    def _resolve_1d_subscript_read(self, base_name: str, idx: Any) -> Any:
        """Read a 1D array element (e.g., s.state_nxt_ptr[idx])."""
        canonical_base = self._canonical_state_name(base_name)

        # Wire array check: scratch arrays (free_entries, alloc_idx, etc.)
        # are tracked as local lists in self.config.
        wire_val = self._wire_array_read(base_name, idx)
        if wire_val is not None:
            return wire_val

        # Scalar mapping: per-thread arrays mapped to scalar state vars.
        # The mapping is keyed by the CL/canonical array name.
        scalar_map = self.scalar_mappings.get(canonical_base)
        if scalar_map and isinstance(idx, int) and idx in scalar_map:
            scalar_name = scalar_map[idx]
            if scalar_name in self.state:
                return self.state[scalar_name]
            if scalar_name in self.next_state:
                return self.next_state[scalar_name]
            return self._get_or_create_symbolic(scalar_name)

        # Array spec lookup (by canonical/CL name, fallback to RTL name)
        spec = self.array_specs.get(canonical_base)
        if spec is None:
            spec = self.array_specs.get(base_name)
            lookup_base = base_name
        else:
            lookup_base = canonical_base

        if spec:
            dim1, dim2, fields = spec
            field_name = fields[0] if fields else "value"
            if dim2 == 1:
                # 1D-style flat key: base_idx_field
                def _flat(i):
                    return f"{lookup_base}_{i}_{field_name}"
            else:
                # 2D-style flat key: base_idx_0_field
                def _flat(i):
                    return f"{lookup_base}_{i}_0_{field_name}"

            if isinstance(idx, int):
                # If the array is authoritative (has been Store'd), read
                # from the Z3 Array — flat variables are stale.
                if self._z3_array_is_authoritative(base_name) or \
                   self._z3_array_is_authoritative(canonical_base):
                    arr = self._get_or_build_z3_array(base_name)
                    if arr is not None:
                        idx_bits = self._z3_array_index_bits(dim1)
                        return z3.Select(arr, BitVecVal(idx, idx_bits))
                flat_name = _flat(idx)
                if flat_name in self.state:
                    return self.state[flat_name]
                if flat_name in self.next_state:
                    return self.next_state[flat_name]
                prefixed = f"{lookup_base}_{field_name}"
                width = self.field_widths.get(
                    prefixed, self.field_widths.get(field_name, 8))
                return self._get_or_create_symbolic(flat_name, width)

            # Symbolic index — use Z3 Array for O(1) Select instead of
            # building an O(dim1) If-chain.  This is critical for free-list
            # traversals (for _ in range(depth): curr = arr[curr]) which
            # would otherwise produce O(depth^depth) expressions.
            if dim2 == 1:
                arr = self._get_or_build_z3_array(base_name)
                if arr is not None:
                    # Coerce idx to the Array's index sort
                    idx_sort = arr.sort().domain()
                    idx_bv = self._coerce_to_bv_width(idx, idx_sort.size())
                    return z3.Select(arr, idx_bv)

            # Fallback: build If-chain mux over concrete elements (small arrays)
            result = None
            storage = self.next_state
            for i in range(dim1):
                flat_name = _flat(i)
                val = storage.get(flat_name)
                if val is None:
                    val = self.state.get(flat_name)
                if val is None:
                    continue
                if result is None:
                    result = val
                else:
                    result = If(idx == i, val, result)
            if result is not None:
                return result

        # Legacy fallback for untracked 1D arrays
        if isinstance(idx, int):
            flat_name = f"{lookup_base}_{idx}"
            if flat_name in self.state:
                return self.state[flat_name]
            if flat_name in self.next_state:
                return self.next_state[flat_name]
            return self._get_or_create_symbolic(flat_name)

        return self._get_or_create_symbolic(lookup_base)

    def _resolve_call(self, node: ast.Call) -> Any:
        """Resolve function calls.

        Handles:
        1. Nested calls: mk_bits(N)(val) → BitVecVal(val, N)
        2. Whitelisted builtins (range, len, BitsN, etc.)
        3. Type constructors: WayBitsType(val), SetBitsType(val)
        4. BitStruct constructors: EntryBits(positional_args...)
        5. Pure helper functions — INLINED
        """
        # Handle nested call: mk_bits(N)(val) → BitVecVal(val, N)
        if isinstance(node.func, ast.Call):
            return self._resolve_nested_call(node)

        if isinstance(node.func, ast.Name):
            func_name = node.func.id

            # BitStruct constructors (EntryBits, etc.) — check BEFORE type_aliases
            # because BitStruct types are also in type_aliases
            if self._is_bitstruct_type(func_name):
                return self._resolve_bitstruct_ctor(func_name, node)

            # Type constructors (WayBitsType, SetBitsType, etc.)
            if func_name in self.type_aliases:
                return self._resolve_type_ctor(func_name, node)

            if func_name in self.BUILTIN_WHITELIST:
                args = [self._resolve_expr(a) for a in node.args]
                if func_name == "mk_bits":
                    # mk_bits(N) returns a type — caller handles (val)
                    return args[0]  # Return the width for now
                if func_name.startswith("Bits"):
                    suffix = func_name[4:]  # "1", "2", "3", "4", "8", "16", ...
                    if suffix.isdigit():
                        n = int(suffix)
                        val = args[0] if args else 0
                        if isinstance(val, int):
                            if n == 1:
                                return BoolVal(bool(val))
                            return BitVecVal(val, n)
                        # Z3 expr — ensure correct width
                        if n == 1 and not isinstance(val, bool):
                            return val != 0
                        return val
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
                if func_name == "trunc":
                    # PyMTL3 trunc(value, nbits) -> low nbits of value
                    val, nbits = args[0], args[1]
                    if isinstance(nbits, int) and isinstance(val, int):
                        mask = (1 << nbits) - 1
                        return val & mask
                    if isinstance(nbits, int):
                        if hasattr(val, "sort"):
                            val_width = val.sort().size()
                            if val_width == nbits:
                                return val
                            if val_width < nbits:
                                return ZeroExt(nbits - val_width, val)
                            return Extract(nbits - 1, 0, val)
                        # Fallback for other numeric types
                        return val
                    return val
                return args[0]  # Default: return first arg

            # Try to inline a pure helper
            if func_name in self.helper_asts:
                return self._inline_helper(func_name, node)

            # Unknown function name — might be a type constructor we missed
            # Try treating it as a Bits type constructor
            if func_name.endswith("Type") or func_name.endswith("Bits"):
                return self._resolve_type_ctor(func_name, node)

            raise NotImplementedError(
                f"Function call not whitelisted or pure: {func_name}()"
            )
        raise NotImplementedError(f"Cannot resolve call: {ast.dump(node)}")

    def _resolve_nested_call(self, node: ast.Call) -> Any:
        """Handle nested calls like mk_bits(N)(val) → BitVecVal(val, N)."""
        inner = node.func  # The mk_bits(N) call
        if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name):
            if inner.func.id == "mk_bits":
                width = self._resolve_expr(inner.args[0])
                val = self._resolve_expr(node.args[0]) if node.args else 0
                if isinstance(width, int) and isinstance(val, int):
                    # mk_bits(N)(val) always returns a BitVec, even for N=1
                    return BitVecVal(val, width)
                # If val is a Z3 expr, return it as-is (width already set)
                return val
        raise NotImplementedError(
            f"Cannot resolve nested call: {ast.dump(node)}")

    def _is_bitstruct_type(self, func_name: str) -> bool:
        """Check if a function name is a known BitStruct type."""
        if func_name in self.type_aliases:
            return self.type_aliases[func_name]["kind"] == "bitstruct"
        # Heuristic: names ending in "Bits" that aren't predefined BitsN
        if func_name.endswith("Bits") and not func_name.startswith("Bits"):
            return True
        return False

    def _resolve_type_ctor(self, func_name: str, node: ast.Call) -> Any:
        """Resolve type constructor calls: WayBitsType(val), SetBitsType(val).

        Returns BitVecVal(val, width). Type constructors always produce
        BitVec values (never Bool), even for 1-bit types like WayBitsType.
        """
        val = self._resolve_expr(node.args[0]) if node.args else 0

        if func_name in self.type_aliases:
            info = self.type_aliases[func_name]
            if info["kind"] == "bits":
                width_expr = info.get("width_expr")
                if width_expr is not None:
                    width = self._resolve_expr(width_expr)
                    if isinstance(width, int) and isinstance(val, int):
                        return BitVecVal(val, width)
                    return val
                # Fallback: use width from info
                width = info.get("width", 8)
                if isinstance(val, int):
                    return BitVecVal(val, width)
                return val

        # Unknown type — try to infer width from name
        width = self._infer_type_width(func_name)
        if isinstance(val, int):
            return BitVecVal(val, width)
        return val

    def _infer_type_width(self, type_name: str) -> int:
        """Infer bit width from a type name (WayBitsType → way_bits)."""
        name_lower = type_name.lower()
        if "way" in name_lower:
            return self.config.get("way_bits", 1)
        if "set" in name_lower:
            return self.config.get("set_bits", 1)
        if "tid" in name_lower:
            return self.config.get("tid_bits", 1)
        if "tag" in name_lower:
            return self.config.get("tag_bits", 4)
        if "addr" in name_lower:
            return self.config.get("addr_bits", 8)
        return 8

    def _resolve_bitstruct_ctor(self, func_name: str,
                                node: ast.Call) -> Dict[str, Any]:
        """Resolve BitStruct constructor: EntryBits(positional_args...).

        Returns a dict of {field_name: Z3_value} mapping positional args
        to fields in order.
        """
        # Get field names from type_aliases or array_specs
        fields = None
        if func_name in self.type_aliases:
            fields = self.type_aliases[func_name].get("fields")

        if fields is None:
            # Try to find fields from array_specs
            for _arr, (_d1, _d2, arr_fields) in self.array_specs.items():
                if len(arr_fields) > 1:
                    fields = list(arr_fields)
                    break

        if fields is None:
            # Default entry fields
            fields = ["valid", "tag", "target", "branch_type",
                      "is_call", "is_return", "is_indirect", "is_uncond",
                      "inst_size"]

        # Map positional args to field names
        result = {}
        for i, arg in enumerate(node.args):
            if i < len(fields):
                result[fields[i]] = self._resolve_expr(arg)

        # Handle keyword args
        for kw in node.keywords:
            if kw.arg in fields:
                result[kw.arg] = self._resolve_expr(kw.value)

        return result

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

        Local variables (stored in self.config, e.g. loop vars and CL helpers)
        are also saved/restored and merged with If() so that assignments made
        inside one branch do not leak into the other branch.
        """
        # For simplicity, we evaluate the condition symbolically
        # and apply both branches, merging with If()
        import os
        if os.environ.get("DEBUG_CL_FEC") and 'way' in self.config:
            print(f"[visit_If START] config[way]={self.config['way']} id={id(self.config)}")
        cond = self._resolve_expr(node.test)
        # Coerce Python bool/int and Z3 BitVec(1) to Z3 Bool for If() conditions
        if isinstance(cond, bool):
            cond = BoolVal(cond)
        elif isinstance(cond, int):
            cond = BoolVal(cond != 0)
        elif hasattr(cond, 'sort') and cond.sort().name() == 'bv' and cond.sort().size() == 1:
            # BitVec(1) → Bool: cond != 0
            cond = cond != BitVecVal(0, 1)
        elif hasattr(cond, 'sort') and cond.sort().name() == 'bv':
            # BitVec(N>1) → Bool: cond != 0
            cond = cond != BitVecVal(0, cond.sort().size())

        # Save current next_state and local config for the else branch
        saved_state = dict(self.next_state)
        saved_config = dict(self.config)
        # Save Z3 Array cache — branches may modify flat vars, so each
        # branch starts with the saved cache.  After merge, we invalidate
        # everything so the next read rebuilds from merged flat vars.
        saved_z3_arrays = dict(self._z3_arrays)
        import os
        if os.environ.get("DEBUG_CL_FEC") and 'way' in (set(self.config.keys())):
            print(f"[visit_If SAVED] saved_config[way]={saved_config.get('way')} self.config[way]={self.config.get('way')} id={id(self.config)}")

        # Visit the if-body (conditionally update next_state and config)
        # We need to merge: next_state[k] = If(cond, if_value, else_value)
        temp_state = dict(self.next_state)
        self.next_state = temp_state
        for stmt in node.body:
            self.visit(stmt)
        if_values = dict(self.next_state)
        if_config = dict(self.config)
        # Save if-branch's Z3 Array state for merging authoritative arrays.
        if_z3_arrays = dict(self._z3_arrays)
        if_authoritative = set(self._z3_arrays_authoritative)

        # Visit else-body with restored config
        self.next_state = dict(saved_state)
        self.config = dict(saved_config)
        self._z3_arrays = dict(saved_z3_arrays)
        self._z3_arrays_authoritative = set()  # Reset; will rebuild from saved
        for stmt in node.orelse:
            self.visit(stmt)
        else_values = dict(self.next_state)
        else_config = dict(self.config)
        # Save else-branch's Z3 Array state.
        else_z3_arrays = dict(self._z3_arrays)
        else_authoritative = set(self._z3_arrays_authoritative)

        # Merge Z3 Arrays:
        # - Non-authoritative arrays: clear (they'll be rebuilt from merged
        #   flat variables on next read).
        # - Authoritative arrays (promoted via Store in either branch): merge
        #   with If(cond, if_arr, else_arr).  Z3 supports If() on Array sorts.
        self._z3_arrays.clear()
        self._z3_arrays_authoritative.clear()
        all_auth = if_authoritative | else_authoritative
        for key in all_auth:
            if_arr = if_z3_arrays.get(key, saved_z3_arrays.get(key))
            else_arr = else_z3_arrays.get(key, saved_z3_arrays.get(key))
            if if_arr is not None and else_arr is not None:
                try:
                    merged = If(cond, if_arr, else_arr)
                    self._z3_arrays[key] = merged
                    self._z3_arrays_authoritative.add(key)
                except Exception:
                    # If merge fails, fall back to invalidating (rebuild from flats)
                    pass

        # Merge modified local config variables with If(cond, if_val, else_val)
        # so conditional assignments to locals (e.g. CL way = LRU) stay guarded.
        # DEBUG
        import os
        if os.environ.get("DEBUG_CL_FEC") and "way" in (set(if_config.keys()) | set(else_config.keys())):
            print(f"[visit_If way] cond={cond}")
            print(f"  saved way={saved_config.get('way')}")
            print(f"  if way={if_config.get('way')}")
            print(f"  else way={else_config.get('way')}")
        for key in set(if_config.keys()) | set(else_config.keys()):
            if_val = if_config.get(key)
            else_val = else_config.get(key, saved_config.get(key))
            saved_val = saved_config.get(key)
            if os.environ.get("DEBUG_CL_FEC") and key == "way":
                print(f"[visit_If MERGE way] if_val={if_val}")
                print(f"[visit_If MERGE way] else_val={else_val}")
                print(f"[visit_If MERGE way] saved_val={saved_val}")
                print(f"[visit_If MERGE way] cond={cond}")
            # Only merge keys that actually changed in at least one branch
            if id(if_val) != id(saved_val) or id(else_val) != id(saved_val):
                if if_val is not None and else_val is not None:
                    # Coerce both branches to a common sort so If() succeeds.
                    # Prefer the saved (pre-if) sort; otherwise pick a common sort.
                    target_sort = None
                    if saved_val is not None and hasattr(saved_val, 'sort'):
                        target_sort = saved_val.sort()
                    elif hasattr(if_val, 'sort') and hasattr(else_val, 'sort'):
                        if if_val.sort().name() == 'bv' and else_val.sort().name() == 'bv':
                            target_size = max(if_val.sort().size(), else_val.sort().size())
                            target_sort = BitVecSort(target_size)
                        elif if_val.sort() == else_val.sort():
                            target_sort = if_val.sort()
                    elif isinstance(if_val, int) and isinstance(else_val, int) and \
                         not isinstance(if_val, bool) and not isinstance(else_val, bool):
                        # Both branches are Python ints — use a BitVec sort
                        # wide enough to hold both values (avoids creating Z3
                        # Int sort from If(cond, 1, 0) which is incompatible
                        # with BitVec arithmetic later).
                        max_val = max(abs(if_val), abs(else_val))
                        width = max(8, max_val.bit_length() + 1)
                        target_sort = BitVecSort(width)
                    if target_sort is not None:
                        if os.environ.get("DEBUG_CL_FEC") and key == "way":
                            print(f"[visit_If MERGE way] target_sort={target_sort}")
                        if_val = self._coerce_to_sort(if_val, target_sort)
                        else_val = self._coerce_to_sort(else_val, target_sort)
                    try:
                        if os.environ.get("DEBUG_CL_FEC") and key == "way":
                            print(f"[visit_If MERGE way] cond type={type(cond)} sort={getattr(cond, 'sort', lambda: 'N/A')()}")
                            print(f"[visit_If MERGE way] coerced if_val={if_val} sort={getattr(if_val, 'sort', lambda: 'N/A')()}")
                            print(f"[visit_If MERGE way] coerced else_val={else_val} sort={getattr(else_val, 'sort', lambda: 'N/A')()}")
                        self.config[key] = If(cond, if_val, else_val)
                    except Exception as e:
                        # If If() fails (e.g. mixed sorts), fall back to if-value
                        if os.environ.get("DEBUG_CL_FEC") and key == "way":
                            print(f"[visit_If MERGE way] If() failed: {e}")
                        self.config[key] = if_val
                elif if_val is not None:
                    self.config[key] = if_val
                elif else_val is not None:
                    self.config[key] = else_val
                if os.environ.get("DEBUG_CL_FEC") and key == "way":
                    print(f"  merged way={self.config[key]}")
                if key == "way":
                    self.config['_way_cond'] = cond
                    self.config['_way_saved'] = saved_val
                    self.config['_way_if'] = if_val
                    self.config['_way_else'] = else_val

        # Merge: for each key that differs, use If(cond, if_val, else_val)
        all_keys = set(if_values.keys()) | set(else_values.keys())
        for k in all_keys:
            if_val = if_values.get(k, saved_state.get(k))
            else_val = else_values.get(k, saved_state.get(k))
            if if_val is not None and else_val is not None:
                # Skip dicts (BitStruct proxies) — they should have been expanded
                if isinstance(if_val, dict) or isinstance(else_val, dict):
                    # Use whichever is not a dict
                    if not isinstance(if_val, dict):
                        self.next_state[k] = if_val
                    elif not isinstance(else_val, dict):
                        self.next_state[k] = else_val
                    continue
                # Skip if neither is a Z3 expression
                if not hasattr(if_val, 'sort') and not hasattr(else_val, 'sort'):
                    self.next_state[k] = if_val
                    continue
                # Coerce Python ints/bools to Z3 values matching the other side
                if_val, else_val = self._coerce_pair(if_val, else_val)
                # Check sort compatibility after coercion
                if hasattr(if_val, 'sort') and hasattr(else_val, 'sort'):
                    if if_val.sort() != else_val.sort():
                        # Try to coerce both to match the if_val sort
                        try:
                            else_val = self._coerce_to_sort(else_val, if_val.sort())
                        except Exception:
                            continue  # Skip mismatched sorts
                elif hasattr(if_val, 'sort') and not hasattr(else_val, 'sort'):
                    else_val = self._coerce_to_sort(else_val, if_val.sort())
                elif hasattr(else_val, 'sort') and not hasattr(if_val, 'sort'):
                    if_val = self._coerce_to_sort(if_val, else_val.sort())
                if str(if_val) != str(else_val):
                    try:
                        self.next_state[k] = If(cond, if_val, else_val)
                    except Exception:
                        # If If() fails, use the if_val (more specific)
                        self.next_state[k] = if_val
                else:
                    self.next_state[k] = if_val

    def _coerce_pair(self, if_val: Any, else_val: Any) -> Tuple[Any, Any]:
        """Coerce a pair of values to compatible Z3 sorts.

        Handles Python int/bool values by converting them to Z3 values
        matching the sort of the other value (which should be a Z3 expr).
        """
        def _coerce(val, target):
            """Coerce val to match target's Z3 sort."""
            if not hasattr(val, 'sort') and hasattr(target, 'sort'):
                sort = target.sort()
                sort_name = sort.name()
                if sort_name == 'Bool':
                    if isinstance(val, bool):
                        return BoolVal(val)
                    return BoolVal(val != 0)
                elif sort_name == 'bv':
                    if isinstance(val, bool):
                        return BitVecVal(int(val), sort.size())
                    return BitVecVal(val, sort.size())
            return val

        if_val = _coerce(if_val, else_val)
        else_val = _coerce(else_val, if_val)
        return if_val, else_val

    def _coerce_to_sort(self, val: Any, sort) -> Any:
        """Coerce a Python value to match a Z3 sort."""
        if hasattr(val, 'sort') and val.sort() == sort:
            return val
        sort_name = sort.name()
        if sort_name == 'Bool':
            if isinstance(val, bool):
                return BoolVal(val)
            if isinstance(val, int):
                return BoolVal(val != 0)
            if hasattr(val, 'sort') and val.sort().name() == 'bv':
                return val != BitVecVal(0, val.sort().size())
        elif sort_name == 'bv':
            if isinstance(val, bool):
                return BitVecVal(int(val), sort.size())
            if isinstance(val, int):
                return BitVecVal(val, sort.size())
            if hasattr(val, 'sort') and val.sort().name() == 'Bool':
                return If(val, BitVecVal(1, sort.size()), BitVecVal(0, sort.size()))
            if hasattr(val, 'sort') and val.sort().name() == 'bv':
                old_size = val.sort().size()
                new_size = sort.size()
                if old_size < new_size:
                    return ZeroExt(new_size - old_size, val)
                elif old_size > new_size:
                    return Extract(new_size - 1, 0, val)
        return val

    def _resolve_len(self, seq_expr: ast.expr) -> Any:
        """Resolve len(seq) for enumerate/zip desugaring (ADR-0005).

        Handles:
        - len(s.array) → array_specs dimensions
        - len([x, y, z]) → list literal length
        - len(range(N)) → N
        """
        # len(s.array) — look up in array_specs
        if isinstance(seq_expr, ast.Attribute) and \
           isinstance(seq_expr.value, ast.Name) and \
           seq_expr.value.id == "s":
            arr_name = seq_expr.attr
            if arr_name in self.array_specs:
                dim1, dim2, _ = self.array_specs[arr_name]
                return dim1 * dim2 if dim2 > 1 else dim1

        # len(list_literal)
        if isinstance(seq_expr, ast.List):
            return len(seq_expr.elts)

        # len(range(N))
        if isinstance(seq_expr, ast.Call) and \
           isinstance(seq_expr.func, ast.Name) and \
           seq_expr.func.id == "range":
            args = [self._resolve_expr(a) for a in seq_expr.args]
            if len(args) == 1:
                return args[0]
            elif len(args) == 2:
                return args[1] - args[0]

        # Try resolving as a config variable (might be a list)
        if isinstance(seq_expr, ast.Name):
            val = self.config.get(seq_expr.id)
            if isinstance(val, list):
                return len(val)
            if isinstance(val, int):
                return val

        raise NotImplementedError(
            f"Cannot resolve len() for expression: {ast.dump(seq_expr)}")

    def _resolve_subscript(self, seq_expr: ast.expr, idx: int) -> Any:
        """Resolve seq[idx] for enumerate/zip desugaring (ADR-0005).

        Handles:
        - s.array[i] → array element lookup
        - list_literal[i] → element from literal
        """
        # s.array[i] — look up in array_specs
        if isinstance(seq_expr, ast.Attribute) and \
           isinstance(seq_expr.value, ast.Name) and \
           seq_expr.value.id == "s":
            arr_name = seq_expr.attr
            if arr_name in self.array_specs:
                dim1, dim2, fields = self.array_specs[arr_name]
                if dim2 == 1:
                    # 1D array — return dict of field→Z3 var
                    result = {}
                    for f in fields:
                        flat = f"{arr_name}_{idx}_{f}"
                        if flat in self.state_vars:
                            result[f] = self.state_vars[flat]
                        elif flat in self.input_vars:
                            result[f] = self.input_vars[flat]
                    return result if result else None
                else:
                    # 2D array — return dict of field→Z3 var (using j=idx)
                    # This is a simplification; for 2D arrays, enumerate
                    # typically iterates over one dimension
                    result = {}
                    for f in fields:
                        flat = f"{arr_name}_{idx}_0_{f}"
                        if flat in self.state_vars:
                            result[f] = self.state_vars[flat]
                    return result if result else None

        # list_literal[i]
        if isinstance(seq_expr, ast.List):
            if idx < len(seq_expr.elts):
                return self._resolve_expr(seq_expr.elts[idx])

        # Config variable (might be a list)
        if isinstance(seq_expr, ast.Name):
            val = self.config.get(seq_expr.id)
            if isinstance(val, list) and idx < len(val):
                return val[idx]

        raise NotImplementedError(
            f"Cannot resolve subscript [{idx}] for expression: {ast.dump(seq_expr)}")

    def visit_For(self, node: ast.For):
        """Handle for i in range(N) — unroll the loop.

        Also handles enumerate() and zip() by desugaring to range() (ADR-0005).
        """
        # Handle enumerate(seq) → desugar to range(len(seq))
        if isinstance(node.iter, ast.Call) and \
           isinstance(node.iter.func, ast.Name) and \
           node.iter.func.id == "enumerate":
            # for i, x in enumerate(seq) → for i in range(len(seq)): x = seq[i]
            seq_expr = node.iter.args[0]
            seq_len = self._resolve_len(seq_expr)
            if not isinstance(seq_len, int):
                raise NotImplementedError(
                    "enumerate() over non-constant-length sequence")

            loop_var = node.target
            # node.target is a Tuple: (index_var, value_var)
            if isinstance(loop_var, ast.Tuple) and len(loop_var.elts) == 2:
                idx_var = loop_var.elts[0].id
                val_var = loop_var.elts[1].id
            else:
                raise NotImplementedError(
                    "enumerate() requires tuple unpacking: for i, x in enumerate(...)")

            saved_idx = self.config.get(idx_var)
            saved_val = self.config.get(val_var)
            for i in range(seq_len):
                self.config[idx_var] = i
                # Resolve seq[i] and bind to val_var
                self.config[val_var] = self._resolve_subscript(seq_expr, i)
                for stmt in node.body:
                    self.visit(stmt)
            # Restore
            if saved_idx is not None:
                self.config[idx_var] = saved_idx
            elif idx_var in self.config:
                del self.config[idx_var]
            if saved_val is not None:
                self.config[val_var] = saved_val
            elif val_var in self.config:
                del self.config[val_var]
            return

        # Handle zip(a, b) → desugar to range(min(len(a), len(b)))
        if isinstance(node.iter, ast.Call) and \
           isinstance(node.iter.func, ast.Name) and \
           node.iter.func.id == "zip":
            seqs = node.iter.args
            seq_lens = [self._resolve_len(s) for s in seqs]
            if not all(isinstance(l, int) for l in seq_lens):
                raise NotImplementedError(
                    "zip() over non-constant-length sequences")
            min_len = min(seq_lens)

            loop_var = node.target
            if isinstance(loop_var, ast.Tuple):
                val_vars = [e.id for e in loop_var.elts]
            else:
                raise NotImplementedError(
                    "zip() requires tuple unpacking: for x, y in zip(...)")

            saved_vals = [self.config.get(v) for v in val_vars]
            for i in range(min_len):
                for j, (seq, var) in enumerate(zip(seqs, val_vars)):
                    self.config[var] = self._resolve_subscript(seq, i)
                for stmt in node.body:
                    self.visit(stmt)
            # Restore
            for var, saved in zip(val_vars, saved_vals):
                if saved is not None:
                    self.config[var] = saved
                elif var in self.config:
                    del self.config[var]
            return

        if not isinstance(node.iter, ast.Call) or \
           not isinstance(node.iter.func, ast.Name) or \
           node.iter.func.id != "range":
            raise NotImplementedError("Only range()/enumerate()/zip() loops supported")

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
        saved_loop_var = self.config.get(loop_var)
        import os
        if os.environ.get("DEBUG_RTL_FV"):
            print(f"[RTL For] unrolling range({start},{stop},{step}) "
                  f"var={loop_var} iters={max(0,(stop-start)//step)} "
                  f"stmts={len(node.body)}", flush=True)
        for i in range(start, stop, step):
            self.config[loop_var] = i  # Set loop variable as config
            for stmt in node.body:
                self.visit(stmt)
        # Restore: delete if not previously set, else restore old value
        if saved_loop_var is not None:
            self.config[loop_var] = saved_loop_var
        elif loop_var in self.config:
            del self.config[loop_var]

    def visit_Assign(self, node: ast.Assign):
        """Handle local variable assignments (e.g., entry = s.entries[i][j]).

        In @update blocks, local variables are assigned the result of
        subscript reads. These are stored in self.config for later
        field access (e.g., entry.valid).
        """
        for target in node.targets:
            # Local variable = value (e.g., entry = s.entries[set_idx][way])
            if isinstance(target, ast.Name):
                val = self._resolve_expr(node.value)
                self.config[target.id] = val
                # DEBUG
                import os
                if os.environ.get("DEBUG_CL_FEC"):
                    print(f"[assign {target.id}] {val}")
                return

            # Local list subscript write: local_var[idx] = value
            if isinstance(target, ast.Subscript) and \
               isinstance(target.value, ast.Name):
                lst_name = target.value.id
                lst = self.config.get(lst_name)
                if isinstance(lst, list):
                    idx = self._resolve_subscript_index(target.slice)
                    val = self._resolve_expr(node.value)
                    if isinstance(idx, int) and 0 <= idx < len(lst):
                        lst[idx] = val
                    else:
                        # Symbolic index: update each element conditionally
                        for i in range(len(lst)):
                            cond = (idx == i)
                            lst[i] = If(cond, val, lst[i])
                    return

    def visit_AugAssign(self, node: ast.AugAssign):
        """Handle s.xxx <<= value, s.xxx[i][j] <<= value, and local var +=/-= value.

        Supports both <<= (sequential, @update_ff) and @= (combinational,
        @update) assignments, plus ordinary Python augmented assignment on
        local variables inside @update blocks (e.g. assign_ptr += 1).
        """
        target = node.target

        # Local variable augmented assignment: e.g. assign_ptr += 1
        if isinstance(target, ast.Name):
            current = self.config.get(target.id, 0)
            rhs = self._resolve_expr(node.value)
            if isinstance(node.op, ast.Add):
                self.config[target.id] = current + rhs
            elif isinstance(node.op, ast.Sub):
                self.config[target.id] = current - rhs
            else:
                raise NotImplementedError(
                    f"Local-variable AugAssign op not supported: {type(node.op).__name__}")
            return

        # <<= is LShift, @= is MatMult
        is_seq = isinstance(node.op, ast.LShift)
        is_comb = isinstance(node.op, ast.MatMult)
        if not (is_seq or is_comb):
            raise NotImplementedError(f"AugAssign op not supported: {ast.dump(node)}")

        # Pattern 1: s.xxx <<= value (simple scalar write)
        # Also handles nested s.xxx.yyy.zzz by flattening to "xxx_yyy_zzz".
        if isinstance(target, ast.Attribute):
            parts = []
            cur = target
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            parts.reverse()
            if isinstance(cur, ast.Name) and cur.id == "s":
                attr_name = "_".join(parts)
                value = self._resolve_expr(node.value)
                self.next_state[attr_name] = value
                return

        # Pattern 2: s.xxx[idx1][idx2] <<= value (2D subscript write)
        if isinstance(target, ast.Subscript) and \
           isinstance(target.value, ast.Subscript) and \
           isinstance(target.value.value, ast.Attribute) and \
           isinstance(target.value.value.value, ast.Name) and \
           target.value.value.value.id == "s":
            base_name = target.value.value.attr
            self._handle_2d_subscript_write(base_name, target, node.value)
            return

        # Pattern 3: s.xxx[idx] <<= value (1D subscript write)
        if isinstance(target, ast.Subscript) and \
           isinstance(target.value, ast.Attribute) and \
           isinstance(target.value.value, ast.Name) and \
           target.value.value.id == "s":
            base_name = target.value.attr
            # Check if this is a wire array (scratch array) — handle as
            # local list write instead of state array write.
            idx = self._resolve_subscript_index(target.slice)
            val = self._resolve_expr(node.value)
            if self._wire_array_write(base_name, idx, val):
                return
            self._handle_1d_subscript_write(base_name, target, node.value)
            return

        # Pattern 4: s.xxx[i].field @= value (subscripted interface signal write)
        if isinstance(target, ast.Attribute) and \
           isinstance(target.value, ast.Subscript) and \
           isinstance(target.value.value, ast.Attribute) and \
           isinstance(target.value.value.value, ast.Name) and \
           target.value.value.value.id == "s":
            base_name = target.value.value.attr
            idx = self._resolve_subscript_index(target.value.slice)
            field = target.attr
            if isinstance(idx, int):
                flat_name = f"{base_name}_{idx}_{field}"
                self.next_state[flat_name] = self._resolve_expr(node.value)
            else:
                # Symbolic index — find any matching var and update conditionally
                for key in list(self.next_state.keys()):
                    prefix = f"{base_name}_"
                    suffix = f"_{field}"
                    if key.startswith(prefix) and key.endswith(suffix):
                        try:
                            i = int(key[len(prefix):-len(suffix)])
                        except ValueError:
                            continue
                        old_val = self.next_state[key]
                        cond = self._build_index_match(idx, i)
                        self.next_state[key] = If(
                            cond, self._resolve_expr(node.value), old_val)
                        break
            return

        raise NotImplementedError(f"AugAssign not supported: {ast.dump(node)}")

    def _handle_2d_subscript_write(self, base_name: str, target: ast.Subscript,
                                   value_node: ast.expr):
        """Handle s.xxx[idx1][idx2] <<= value (2D array write).

        For multi-field arrays (entries): updates each flat var
            entries_{i}_{j}_{field} = new_value
        For single-field arrays (lru): updates the single flat var
            lru_{i}_{j}_{field} = new_value

        The base_name is canonicalized via state_name_map so RTL names
        (e.g. 'entries') map to the shared CL names (e.g. '_state_entries')
        used by the prover's coupling invariant.
        """
        outer_sub = target.value  # s.xxx[idx1]
        idx1 = self._resolve_subscript_index(outer_sub.slice)
        idx2 = self._resolve_subscript_index(target.slice)

        # Look up spec by raw base_name (array_specs has both RTL and CL names)
        spec = self.array_specs.get(base_name)
        if spec is None:
            raise NotImplementedError(f"Unknown 2D array: {base_name}")

        dim1, dim2, fields = spec

        # Canonicalize base_name so flat vars use shared CL names
        canonical_base = self._canonical_state_name(base_name)

        # Resolve the value being assigned
        resolved_value = self._resolve_expr(value_node)

        if isinstance(idx1, int) and isinstance(idx2, int):
            # Concrete indices — direct update
            for field_name in fields:
                flat_name = f"{canonical_base}_{idx1}_{idx2}_{field_name}"
                if isinstance(resolved_value, dict):
                    new_val = resolved_value.get(
                        field_name, self.next_state.get(flat_name))
                else:
                    new_val = resolved_value
                self.next_state[flat_name] = new_val
        else:
            # Symbolic indices — conditional update with If()
            for i in range(dim1):
                for j in range(dim2):
                    cond = self._build_index_match(idx1, i, idx2, j)
                    for field_name in fields:
                        flat_name = f"{canonical_base}_{i}_{j}_{field_name}"
                        old_val = self.next_state.get(flat_name)
                        if old_val is None:
                            continue
                        if isinstance(resolved_value, dict):
                            new_val = resolved_value.get(field_name, old_val)
                        else:
                            new_val = resolved_value
                        self.next_state[flat_name] = If(cond, new_val, old_val)
        # Invalidate Z3 Array cache — flat vars changed.
        self._invalidate_z3_array(base_name)

    def _handle_1d_subscript_write(self, base_name: str, target: ast.Subscript,
                                   value_node: ast.expr):
        """Handle s.xxx[idx] <<= value (1D array write)."""
        canonical_base = self._canonical_state_name(base_name)
        idx = self._resolve_subscript_index(target.slice)
        resolved_value = self._resolve_expr(value_node)

        # Scalar mapping: per-thread arrays mapped to scalar state vars.
        scalar_map = self.scalar_mappings.get(canonical_base)
        if scalar_map and isinstance(idx, int) and idx in scalar_map:
            scalar_name = scalar_map[idx]
            self.next_state[scalar_name] = resolved_value
            return

        # Array spec lookup (by canonical/CL name, fallback to RTL name)
        spec = self.array_specs.get(canonical_base)
        if spec is None:
            spec = self.array_specs.get(base_name)
            lookup_base = base_name
        else:
            lookup_base = canonical_base

        if spec:
            dim1, dim2, fields = spec
            field_name = fields[0] if fields else "value"
            if dim2 == 1:
                def _flat(i):
                    return f"{lookup_base}_{i}_{field_name}"
            else:
                def _flat(i):
                    return f"{lookup_base}_{i}_0_{field_name}"

            if isinstance(idx, int):
                # Concrete-index write.
                # If the array is authoritative (has been Store'd), keep
                # writing through the Array so the Array stays consistent.
                if self._z3_array_is_authoritative(base_name) or \
                   self._z3_array_is_authoritative(canonical_base):
                    self._z3_array_store(base_name, idx, resolved_value)
                    return
                flat_name = _flat(idx)
                self.next_state[flat_name] = resolved_value
                self._invalidate_z3_array(base_name)
            else:
                # Symbolic-index write — use Z3 Array Store to avoid
                # O(dim1) If-chain blowup on repeated writes.
                if self._z3_array_store(base_name, idx, resolved_value):
                    return
                # Fallback: If-chain (for arrays not in array_specs)
                for i in range(dim1):
                    flat_name = _flat(i)
                    old_val = self.next_state.get(flat_name)
                    if old_val is not None:
                        cond = self._build_index_match(idx, i)
                        self.next_state[flat_name] = If(
                            cond, resolved_value, old_val)
                self._invalidate_z3_array(base_name)
            return

        # Legacy fallback for untracked 1D arrays
        if isinstance(idx, int):
            flat_name = f"{lookup_base}_{idx}"
            self.next_state[flat_name] = resolved_value
        else:
            for i in range(16):  # arbitrary fallback bound
                flat_name = f"{lookup_base}_{i}"
                old_val = self.next_state.get(flat_name)
                if old_val is not None:
                    cond = self._build_index_match(idx, i)
                    self.next_state[flat_name] = If(
                        cond, resolved_value, old_val)
        self._invalidate_z3_array(base_name)

    def _build_index_match(self, idx1, i, idx2=None, j=None):
        """Build Z3 condition: idx1 == i (AND idx2 == j if provided)."""
        if isinstance(idx1, int):
            cond1 = BoolVal(idx1 == i)
        else:
            cond1 = (idx1 == i)

        if idx2 is not None and j is not None:
            if isinstance(idx2, int):
                cond2 = BoolVal(idx2 == j)
            else:
                cond2 = (idx2 == j)
            return And(cond1, cond2)

        return cond1

    def visit_Pass(self, node):
        pass

    def visit_Expr(self, node):
        """Handle expression statements, including list.append()."""
        value = node.value
        # list.append(value)
        if isinstance(value, ast.Call) and \
           isinstance(value.func, ast.Attribute) and \
           value.func.attr == "append" and \
           isinstance(value.func.value, ast.Name):
            lst_name = value.func.value.id
            lst = self.config.get(lst_name)
            if isinstance(lst, list):
                appended = self._resolve_expr(value.args[0]) if value.args else None
                lst.append(appended)
                return
        # Skip docstrings and other expressions
        pass

    def visit_Assert(self, node):
        pass  # Skip assertions


def translate_rtl_to_z3(analysis: RTLAnalysis, state_vars: Dict[str, Any],
                        input_vars: Dict[str, Any],
                        helper_asts: Optional[Dict[str, ast.FunctionDef]] = None,
                        array_specs: Optional[Dict[str, Tuple[int, int, List[str]]]] = None,
                        field_widths: Optional[Dict[str, int]] = None,
                        type_aliases: Optional[Dict[str, Any]] = None,
                        state_name_map: Optional[Dict[str, str]] = None,
                        scalar_mappings: Optional[Dict[str, Dict[int, str]]] = None) -> Dict[str, Any]:
    """Translate the RTL @update_ff to a Z3 next-state function.

    Args:
        analysis: RTL analysis from analyze_rtl_model()
        state_vars: Z3 variables for current state
        input_vars: Z3 variables for inputs
        helper_asts: Optional dict of {name: FunctionDef} for pure helpers to inline
        array_specs: Optional {name: (dim1, dim2, [fields])} — overrides analysis
        field_widths: Optional {field_name: width} — overrides analysis
        type_aliases: Optional {name: {kind, ...}} — overrides analysis
        state_name_map: Optional {RTL state name: canonical shared-state name}
        scalar_mappings: Optional {array name: {index: scalar state name}}

    Returns:
        Dict mapping state field names to Z3 next-state expressions.
    """
    if analysis.update_ff_ast is None:
        raise ValueError("No @update_ff block found in RTL model")

    config = dict(analysis.config_params)
    # Merge provided array_specs/field_widths/type_aliases with analysis defaults.
    # Config values take priority, but analysis-discovered internal arrays
    # (e.g., combinational wires) are preserved.
    arr_specs = dict(analysis.array_specs)
    if array_specs:
        arr_specs.update(array_specs)
    f_widths = dict(analysis.field_widths)
    if field_widths:
        f_widths.update(field_widths)
    t_aliases = dict(analysis.type_aliases)
    if type_aliases:
        t_aliases.update(type_aliases)

    visitor = RTLIRToZ3Visitor(
        state_vars, input_vars, config, helper_asts,
        array_specs=arr_specs, field_widths=f_widths, type_aliases=t_aliases,
        state_name_map=state_name_map, scalar_mappings=scalar_mappings,
        wire_array_widths=analysis.wire_array_widths,
        wire_array_sizes=analysis.wire_array_sizes)

    # Initialize wire arrays (scratch arrays declared outside @update) as
    # local lists of Z3 symbolic variables so that @= writes and reads are
    # tracked consistently.  Without this, wire array writes are silently
    # dropped and reads return unconstrained symbolics.
    visitor._initialize_wire_arrays()

    # ============================================================
    # Phase 1: translate @update blocks (combinational wires)
    # ============================================================
    # RTL models split combinational pre-computation (@update) from state
    # commit (@update_ff).  Wires written by @update are read by @update_ff,
    # so we must evaluate them first and store their values so that
    # @update_ff reads see the correct expressions rather than unconstrained
    # symbolic variables.
    import os
    dbg = os.environ.get("DEBUG_RTL_FV")
    for update_ast in analysis.update_asts:
        if dbg:
            print(f"[RTL translate] Phase 1: @update '{update_ast.name}' "
                  f"with {len(update_ast.body)} stmt(s)", flush=True)
        for i, stmt in enumerate(update_ast.body):
            if dbg:
                print(f"[RTL translate]   up '{update_ast.name}' stmt {i}: "
                      f"{type(stmt).__name__}", flush=True)
            visitor.visit(stmt)
            if dbg:
                print(f"[RTL translate]   up '{update_ast.name}' stmt {i} done",
                      flush=True)

    # ============================================================
    # Phase 2: translate @update_ff (sequential state update)
    # ============================================================
    if dbg:
        print("[RTL translate] Phase 2: @update_ff", flush=True)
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
