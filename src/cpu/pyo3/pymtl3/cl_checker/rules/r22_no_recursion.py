"""R22: No recursive algorithms."""

import ast
from typing import Dict, List

from ..violations import Violation
from ..ast_utils import ComponentInfo, detect_recursion, is_suppressed
from . import Rule


class R22NoRecursion(Rule):
    """Recursive algorithms are not synthesizable. Use iterative approach."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build a dict of all local function defs from construct body
        func_defs: Dict[str, ast.FunctionDef] = {}

        # Find the construct method node
        construct_node = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                construct_node = item
                break

        if construct_node:
            # Collect ALL FunctionDefs from construct body (not just decorated ones)
            for stmt in construct_node.body:
                if isinstance(stmt, ast.FunctionDef):
                    func_defs[stmt.name] = stmt

        # Add update block functions (decorated, may also be in construct body)
        for func_node in comp.update_ff_funcs:
            func_defs[func_node.name] = func_node
        for func_node in comp.update_once_funcs:
            func_defs[func_node.name] = func_node
        for func_node in comp.update_funcs:
            func_defs[func_node.name] = func_node

        # Detect recursion
        recursive_calls = detect_recursion(func_defs)

        for caller, callee, line in recursive_calls:
            if is_suppressed(source_lines, line, "R22"):
                continue
            violations.append(Violation(
                rule="R22",
                severity="error",
                message=(
                    f"Recursive call detected: function '{caller}' calls '{callee}' at line {line}. "
                    "Recursive algorithms are not synthesizable. Use iterative approach."
                ),
                file=comp.file,
                line=line,
                col=0,
            ))

        return violations
