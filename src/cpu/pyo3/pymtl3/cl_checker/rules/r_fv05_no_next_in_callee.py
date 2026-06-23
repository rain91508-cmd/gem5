"""R_FV05: CalleeIfcCL methods must not write next_* variables (fv-strict)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_all_writes_recursive,
)
from . import Rule


class RFV05NoNextInCallee(Rule):
    """fv-strict: CalleeIfcCL methods must not write next_* variables.

    Tracks writes through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port == "":
                continue

            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            for var_name, line, _ in writes:
                var_info = comp.variables.get(var_name)
                if var_info is None:
                    continue
                if var_info.prefix != "next":
                    continue
                violations.append(Violation(
                    rule="R_FV05",
                    severity="error",
                    message=(
                        f"CalleeIfcCL method '{method_name}' writes to next_* variable "
                        f"'s.{var_name}' (line {line}). "
                        "fv-strict: CalleeIfcCL methods must not write next_* variables and "
                        "this cannot be waived. Buffer the request through pending_* and "
                        "process in @update_ff."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations