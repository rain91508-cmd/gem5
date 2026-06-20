"""R05: No while loops in @update/@update_ff or their helper functions."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    contains_while,
    find_loops_recursive,
    is_suppressed,
)
from . import Rule


class R05NoWhile(Rule):
    """While loops are not allowed in @update/@update_ff or their helper functions — not synthesizable."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        for func_list, decorator in [
            (comp.update_funcs, "update"),
            (comp.update_ff_funcs, "update_ff"),
        ]:
            for func_node in func_list:
                # Check for while loops recursively through helper functions
                loops = find_loops_recursive(func_node, comp.all_construct_funcs)
                for loop_node, loop_type, line in loops:
                    if loop_type != "While":
                        continue
                    if is_suppressed(source_lines, line, "R05"):
                        continue
                    # Determine which function contains the while loop
                    containing_func = self._find_containing_func(func_node, line)
                    violations.append(Violation(
                        rule="R05",
                        severity="error",
                        message=(
                            f"While loop in @{decorator} ({containing_func}, line {line}). "
                            "While loops are not allowed in @update/@update_ff — not synthesizable. "
                            "Use 'for i in range(N)' with compile-time constant N."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    ))

        return violations

    def _find_containing_func(self, start_func: ast.FunctionDef, line: int) -> str:
        """Find the name of the function that contains the given line."""
        # First check the start function
        if start_func.lineno <= line <= (start_func.end_lineno or start_func.lineno):
            return start_func.name

        # Then check helper functions
        visited = set()

        def find_in_helpers(func_node: ast.FunctionDef, func_name: str):
            if func_name in visited:
                return None
            visited.add(func_name)

            if func_node.lineno <= line <= (func_node.end_lineno or func_node.lineno):
                return func_name

            from ..ast_utils import extract_local_calls
            for callee_name, _ in extract_local_calls(func_node):
                if callee_name in getattr(func_node, '_all_funcs', {}):
                    result = find_in_helpers(
                        func_node._all_funcs[callee_name], callee_name
                    )
                    if result:
                        return result
            return None

        return find_in_helpers(start_func, start_func.name)
