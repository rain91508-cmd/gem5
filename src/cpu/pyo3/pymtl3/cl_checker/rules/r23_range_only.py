"""R23: All loops use for i in range(N) (including helper functions)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    contains_non_range_for,
    find_loops_recursive,
    is_suppressed,
)
from . import Rule


class R23RangeOnly(Rule):
    """All loops must use 'for i in range(N)' with compile-time constant N."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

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
            # Check for non-range for loops recursively through helper functions
            loops = find_loops_recursive(func_node, comp.all_construct_funcs)
            for loop_node, loop_type, line in loops:
                if loop_type != "For":
                    continue
                # Check if it's a range() loop
                if isinstance(loop_node.iter, ast.Call):
                    if isinstance(loop_node.iter.func, ast.Name):
                        if loop_node.iter.func.id == "range":
                            continue
                # Non-range for loop found
                iter_name = self._get_iter_desc(loop_node.iter)
                if is_suppressed(source_lines, line, "R23"):
                    continue
                violations.append(Violation(
                    rule="R23",
                    severity="error",
                    message=(
                        f"Loop at line {line} iterates over '{iter_name}' instead of range(N). "
                        "All loops must use 'for i in range(N)' with compile-time constant N."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations

    def _get_iter_desc(self, iter_node: ast.expr) -> str:
        """Get a description of the iterable."""
        if isinstance(iter_node, ast.Name):
            return iter_node.id
        if isinstance(iter_node, ast.Attribute):
            return f"s.{iter_node.attr}"
        if isinstance(iter_node, ast.Call):
            if isinstance(iter_node.func, ast.Name):
                return f"{iter_node.func.id}(...)"
        return "<unknown>"
