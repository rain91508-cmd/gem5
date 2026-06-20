"""R21: No while loops anywhere in construct or their helper functions."""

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


class R21NoWhileAll(Rule):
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
            # Check for while loops recursively through helper functions
            loops = find_loops_recursive(func_node, comp.all_construct_funcs)
            for loop_node, loop_type, line in loops:
                if loop_type != "While":
                    continue
                if is_suppressed(source_lines, line, "R21"):
                    continue
                violations.append(Violation(
                    rule="R21",
                    severity="error",
                    message=(
                        f"While loop in function '{func_node.name}' (line {line}). "
                        "All loops must use 'for i in range(N)' with compile-time constant N "
                        "for synthesizability and cycle-accuracy."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
