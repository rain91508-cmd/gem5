"""R_FV02: All range() calls must have compile-time constant bounds (fv-strict)."""

import ast
from typing import List, Set

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    find_loops_recursive,
)
from . import Rule


class RFV02RangeConstantBound(Rule):
    """fv-strict: range() bounds must be compile-time constants. Cannot be waived.

    A bound is provably constant if it is:
      - an integer literal (ast.Constant)
      - a cfg_ prefixed variable (from comp.variables)
      - a BinOp involving only constants and cfg_ variables (e.g. cfg_assoc - 1)
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Collect the names of all cfg_ variables
        cfg_names: Set[str] = set()
        for var_name, var_info in comp.variables.items():
            if var_info.prefix == "cfg":
                cfg_names.add(var_info.name)
                cfg_names.add(var_info.base_name)

        # Collect all function bodies to check
        all_funcs = []
        for func_node in comp.update_ff_funcs:
            all_funcs.append(func_node)
        for func_node in comp.update_once_funcs:
            all_funcs.append(func_node)
        for func_node in comp.update_funcs:
            all_funcs.append(func_node)
        for func_name, (func_node, _port) in comp.local_methods.items():
            all_funcs.append(func_node)

        for func_node in all_funcs:
            loops = find_loops_recursive(func_node, comp.all_construct_funcs)
            for loop_node, loop_type, line in loops:
                if loop_type != "For":
                    continue
                if not isinstance(loop_node.iter, ast.Call):
                    continue
                if not isinstance(loop_node.iter.func, ast.Name):
                    continue
                if loop_node.iter.func.id != "range":
                    continue
                # Verify every argument to range() is provably constant
                for arg in loop_node.iter.args:
                    if not self._is_constant_bound(arg, cfg_names):
                        # fv-strict: violations are NEVER suppressible
                        violations.append(Violation(
                            rule="R_FV02",
                            severity="error",
                            message=(
                                f"range() bound at line {line} is not a compile-time "
                                f"constant ('{ast.dump(arg)}'). fv-strict: range bounds must "
                                f"be integer literals, cfg_ variables, or BinOps over constants "
                                f"and cfg_ variables. This cannot be waived."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        ))
                        break

        return violations

    def _is_constant_bound(self, node: ast.expr, cfg_names: Set[str]) -> bool:
        """Check if an expression is provably a compile-time constant bound."""
        if isinstance(node, ast.Constant):
            return True
        if isinstance(node, ast.Name):
            return node.id in cfg_names
        if isinstance(node, ast.Attribute):
            # s.<cfg_var> access
            if (isinstance(node.value, ast.Name) and node.value.id == "s"
                    and node.attr in cfg_names):
                return True
            return False
        if isinstance(node, ast.BinOp):
            return (self._is_constant_bound(node.left, cfg_names)
                    and self._is_constant_bound(node.right, cfg_names))
        if isinstance(node, ast.UnaryOp):
            return self._is_constant_bound(node.operand, cfg_names)
        return False
