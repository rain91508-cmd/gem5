"""R05: No while loops in @update/@update_ff."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo, contains_while, is_suppressed
from . import Rule


class R05NoWhile(Rule):
    """While loops are not allowed in @update/@update_ff — not synthesizable."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        for func_list, decorator in [
            (comp.update_funcs, "update"),
            (comp.update_ff_funcs, "update_ff"),
        ]:
            for func_node in func_list:
                while_lines = contains_while(func_node)
                for line in while_lines:
                    if is_suppressed(source_lines, line, "R05"):
                        continue
                    violations.append(Violation(
                        rule="R05",
                        severity="error",
                        message=(
                            f"While loop in @{decorator} ({func_node.name}, line {line}). "
                            "While loops are not allowed in @update/@update_ff — not synthesizable. "
                            "Use 'for i in range(N)' with compile-time constant N."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    ))

        return violations
