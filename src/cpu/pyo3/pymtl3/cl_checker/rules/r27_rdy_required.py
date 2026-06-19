"""R27: All CalleeIfcCL have rdy() method defined."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
)


class R27RdyRequired(BaseRule):
    """R27: All CalleeIfcCL interfaces should have an explicit rdy() guard.

    Without a rdy() method, the interface is always ready, which may
    silently drop requests when internal buffers are full. If always
    ready is intended, use rdy=lambda: True to make it explicit.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for port_name, callee in comp.callee_ifcs.items():
            # rdy is absent if rdy_func_name is None/"" and not a lambda
            rdy_absent = (
                (callee.rdy_func_name is None or callee.rdy_func_name == "")
                and not callee.rdy_is_lambda
            )

            if rdy_absent:
                line = callee.line
                if is_suppressed(source_lines, line, "R27"):
                    continue

                violations.append(Violation(
                    rule="R27",
                    severity="warning",
                    message=(
                        f"CalleeIfcCL '{port_name}' has no rdy() method "
                        f"defined. All CalleeIfcCL interfaces should have "
                        f"an explicit rdy() guard. If always ready, use "
                        f"rdy=lambda: True."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
