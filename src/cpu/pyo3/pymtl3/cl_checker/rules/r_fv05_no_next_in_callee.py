"""R_FV05: CalleeIfcCL methods must not write next_* variables (fv-strict)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
)
from . import Rule


class RFV05NoNextInCallee(Rule):
    """fv-strict: CalleeIfcCL methods must not write next_* variables.

    For each CalleeIfcCL method, extract writes and check if the written
    variable's prefix is "next" (looked up via comp.variables). R19 only
    warns on next_ writes; fv-strict makes it an error that cannot be waived.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port == "":
                continue

            writes = extract_writes(func_node)
            for write in writes:
                var_info = comp.variables.get(write.name)
                if var_info is None:
                    continue
                if var_info.prefix != "next":
                    continue
                # fv-strict: violations are NEVER suppressible
                violations.append(Violation(
                    rule="R_FV05",
                    severity="error",
                    message=(
                        f"CalleeIfcCL method '{method_name}' writes to next_* variable "
                        f"'s.{write.name}' (line {write.line}). "
                        "fv-strict: CalleeIfcCL methods must not write next_* variables and "
                        "this cannot be waived. Buffer the request through pending_* and "
                        "process in @update_ff."
                    ),
                    file=comp.file,
                    line=write.line,
                    col=write.col,
                ))

        return violations
