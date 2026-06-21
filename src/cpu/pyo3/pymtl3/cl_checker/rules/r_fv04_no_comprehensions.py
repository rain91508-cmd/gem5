"""R_FV04: No list/dict/set comprehensions in update blocks or methods (fv-strict)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo
from . import Rule


class RFV04NoComprehensions(Rule):
    """fv-strict: comprehensions are not allowed in update blocks or methods.

    Checks @update_once, @update_ff, @update, and CalleeIfcCL method bodies for:
      - ast.ListComp (list comprehension)
      - ast.DictComp (dict comprehension)
      - ast.SetComp (set comprehension)

    Walks the AST of each function body recursively (ast.walk). Cannot be waived.
    """

    _TARGET_TYPES = (ast.ListComp, ast.DictComp, ast.SetComp)

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        funcs_to_check = []
        for func_node in comp.update_once_funcs:
            funcs_to_check.append((func_node, "@update_once"))
        for func_node in comp.update_ff_funcs:
            funcs_to_check.append((func_node, "@update_ff"))
        for func_node in comp.update_funcs:
            funcs_to_check.append((func_node, "@update"))
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                context = f"CalleeIfcCL method '{method_name}'"
                funcs_to_check.append((func_node, context))

        for func_node, context in funcs_to_check:
            for node in ast.walk(func_node):
                if not isinstance(node, self._TARGET_TYPES):
                    continue
                node_name = type(node).__name__
                line = getattr(node, "lineno", 0)
                # fv-strict: violations are NEVER suppressible
                violations.append(Violation(
                    rule="R_FV04",
                    severity="error",
                    message=(
                        f"{node_name} at line {line} in {context}. "
                        "fv-strict: comprehensions are not allowed in update blocks or methods "
                        "and cannot be waived. Pre-allocate to a fixed size instead."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
