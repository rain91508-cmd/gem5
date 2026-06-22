"""R_FV11: State array dimensions must be compile-time constants (fv-strict).

Z3 needs fixed-size arrays with known dimensions at translation time.
State arrays initialized with variable dimensions (e.g., s._state_buf = [None] * get_size())
cannot be translated to Z3.
"""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo
from . import Rule


class RFV11ArrayConstDim(Rule):
    """fv-strict: State array dimensions must be compile-time constants."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for var_name, var_info in comp.variables.items():
            if var_info.prefix not in ("state", "other"):
                continue
            if not (var_info.is_array or self._looks_like_array(var_info.init_node)):
                continue

            # Check [X] * N pattern — N must be cfg_ or int
            if isinstance(var_info.init_node, ast.BinOp) and \
               isinstance(var_info.init_node.op, ast.Mult):
                # [X] * N or N * [X]
                right = var_info.init_node.right
                left = var_info.init_node.left
                multiplier = right if isinstance(var_info.init_node.left, ast.List) else left
                if not self._is_const_bound(multiplier):
                    violations.append(Violation(
                        rule="R_FV11",
                        severity="error",
                        message=(
                            f"State array 's.{var_name}' (line {var_info.line}) has "
                            f"a non-constant dimension. "
                            f"fv-strict: array dimensions must be cfg_ params or "
                            f"integer literals. This cannot be waived."
                        ),
                        file=comp.file,
                        line=var_info.line,
                        col=0,
                    ))

            # Check list comprehension: [X for _ in range(N)] — N must be const
            if isinstance(var_info.init_node, ast.ListComp):
                for gen in var_info.init_node.generators:
                    if isinstance(gen.iter, ast.Call) and \
                       isinstance(gen.iter.func, ast.Name) and \
                       gen.iter.func.id == "range":
                        for arg in gen.iter.args:
                            if not self._is_const_bound(arg):
                                violations.append(Violation(
                                    rule="R_FV11",
                                    severity="error",
                                    message=(
                                        f"State array 's.{var_name}' (line {var_info.line}) "
                                        f"has a non-constant range bound. "
                                        f"fv-strict: range bounds must be cfg_ params "
                                        f"or integer literals. This cannot be waived."
                                    ),
                                    file=comp.file,
                                    line=var_info.line,
                                    col=0,
                                ))

        return violations

    def _looks_like_array(self, node: ast.expr) -> bool:
        if isinstance(node, (ast.List, ast.ListComp)):
            return True
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            return isinstance(node.left, ast.List) or isinstance(node.right, ast.List)
        return False

    def _is_const_bound(self, node: ast.expr) -> bool:
        """Check if a node is a compile-time constant bound."""
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return True
        if isinstance(node, ast.Name):
            base = node.id.lstrip("_")
            return base.startswith("cfg_") or base.startswith("_cfg_")
        if isinstance(node, ast.Attribute):
            attr = node.attr.lstrip("_")
            return attr.startswith("cfg_") or attr.startswith("_cfg_")
        # BinOp of constants (e.g., cfg_num_entries // cfg_assoc)
        if isinstance(node, ast.BinOp):
            return self._is_const_bound(node.left) and self._is_const_bound(node.right)
        return False
