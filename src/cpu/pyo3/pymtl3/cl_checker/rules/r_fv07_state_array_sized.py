"""R_FV07: State array variables must be pre-allocated with explicit size (fv-strict)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo
from . import Rule


class RFV07StateArraySized(Rule):
    """fv-strict: state arrays must be pre-allocated with an explicit size.

    Valid patterns are:
      - [Type() for _ in range(N)]   (ast.ListComp)
      - [None] * N                    (ast.BinOp Mult with a List operand)
      - [X, Y, Z]                     (ast.List with explicit elements)

    Empty allocations such as ``[]`` or ``list()`` are errors that cannot be waived.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for var_name, var_info in comp.variables.items():
            if var_info.prefix not in ("state", "other"):
                continue
            init_node = var_info.init_node
            # Only examine array-like initializers
            if not (var_info.is_array or self._looks_like_array(init_node)):
                continue
            if self._is_valid_sized(init_node):
                continue
            # fv-strict: violations are NEVER suppressible
            violations.append(Violation(
                rule="R_FV07",
                severity="error",
                message=(
                    f"State array 's.{var_name}' (line {var_info.line}) is not pre-allocated "
                    f"with an explicit size. fv-strict: state arrays must use explicit sizing "
                    f"such as [X] * N, [Type() for _ in range(N)], or [X, Y, Z]. "
                    f"This cannot be waived."
                ),
                file=comp.file,
                line=var_info.line,
                col=0,
            ))

        return violations

    def _looks_like_array(self, node: ast.expr) -> bool:
        """Heuristic: does this initializer look like a list/array?"""
        if isinstance(node, ast.List):
            return True
        if isinstance(node, ast.ListComp):
            return True
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            return (isinstance(node.left, ast.List)
                    or isinstance(node.right, ast.List))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "list"):
            return True
        return False

    def _is_valid_sized(self, node: ast.expr) -> bool:
        """Check if an array-like initializer is explicitly sized."""
        # [X, Y, Z] — explicit non-empty elements
        if isinstance(node, ast.List):
            return len(node.elts) > 0
        # [Type() for _ in range(N)] — comprehension produces a sized list
        if isinstance(node, ast.ListComp):
            return True
        # [None] * N — multiplication with a list operand
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            return (isinstance(node.left, ast.List)
                    or isinstance(node.right, ast.List))
        # list(...) call
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "list"):
            if not node.args:
                return False  # list() — empty
            arg = node.args[0]
            if isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Mult):
                return (isinstance(arg.left, ast.List)
                        or isinstance(arg.right, ast.List))
            if isinstance(arg, ast.ListComp):
                return True
            if isinstance(arg, ast.List):
                return len(arg.elts) > 0
            return True
        # Unknown form — don't false-positive
        return True
