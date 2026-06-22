"""R_FV09: No Z3 If() function calls in CL models (fv-strict).

The Z3 If() function is a SMT construct, not a Python control flow statement.
CL models must use Python if/elif/else for conditionals. Using If() makes
the model non-translatable by the Z3 visitor (which expects Python control flow).
"""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo
from . import Rule


class RFV09NoZ3IfCall(Rule):
    """fv-strict: No Z3 If() function calls."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for func_node in comp.update_ff_funcs + comp.update_once_funcs + comp.update_funcs:
            for node in ast.walk(func_node):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id == "If":
                        violations.append(Violation(
                            rule="R_FV09",
                            severity="error",
                            message=(
                                f"Z3 If() call at line {node.lineno} in "
                                f"'{func_node.name}'. "
                                "fv-strict: CL models must use Python if/elif/else, "
                                "not Z3 If(). This cannot be waived."
                            ),
                            file=comp.file,
                            line=node.lineno,
                            col=0,
                        ))

        # Also check callee methods
        for method_name, (func_node, _port) in comp.local_methods.items():
            for node in ast.walk(func_node):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id == "If":
                        violations.append(Violation(
                            rule="R_FV09",
                            severity="error",
                            message=(
                                f"Z3 If() call at line {node.lineno} in "
                                f"method '{method_name}'. "
                                "fv-strict: CL models must use Python if/elif/else, "
                                "not Z3 If(). This cannot be waived."
                            ),
                            file=comp.file,
                            line=node.lineno,
                            col=0,
                        ))

        return violations
