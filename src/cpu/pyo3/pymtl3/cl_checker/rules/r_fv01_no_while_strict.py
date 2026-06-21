"""R_FV01: No while loops anywhere (fv-strict — cannot be waived)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    find_loops_recursive,
)
from . import Rule


class RFV01NoWhileStrict(Rule):
    """fv-strict: While loops are never allowed anywhere and cannot be waived.

    Checks ALL function bodies (update_ff, update_once, update, local methods)
    and walks recursively through helper functions using comp.all_construct_funcs.
    """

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
            # Check for while loops recursively through helper functions
            loops = find_loops_recursive(func_node, comp.all_construct_funcs)
            for loop_node, loop_type, line in loops:
                if loop_type != "While":
                    continue
                # fv-strict: violations are NEVER suppressible
                violations.append(Violation(
                    rule="R_FV01",
                    severity="error",
                    message=(
                        f"While loop in function '{func_node.name}' (line {line}). "
                        "fv-strict: while loops are never allowed and cannot be waived. "
                        "Use 'for i in range(N)' with compile-time constant N."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
