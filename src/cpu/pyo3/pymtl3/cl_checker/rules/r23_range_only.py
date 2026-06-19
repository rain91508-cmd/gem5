"""R23: All loops use for i in range(N)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo, contains_non_range_for, is_suppressed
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
            non_range_fors = contains_non_range_for(func_node)
            for line, iter_desc in non_range_fors:
                if is_suppressed(source_lines, line, "R23"):
                    continue
                violations.append(Violation(
                    rule="R23",
                    severity="error",
                    message=(
                        f"Loop at line {line} iterates over '{iter_desc}' instead of range(N). "
                        "All loops must use 'for i in range(N)' with compile-time constant N."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
