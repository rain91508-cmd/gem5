"""R_FV06: cfg_ variables must never be written in update blocks or methods (fv-strict)."""

import ast
from typing import List, Set

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
)
from . import Rule


class RFV06CfgImmutable(Rule):
    """fv-strict: cfg_ variables are immutable in update blocks and methods.

    Finds all cfg_ variables, then checks @update_once, @update_ff, @update,
    and CalleeIfcCL method bodies for writes to them. Any write is an error
    that cannot be waived.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Find all cfg_ variables
        cfg_names: Set[str] = set()
        for var_name, var_info in comp.variables.items():
            if var_info.prefix == "cfg":
                cfg_names.add(var_info.name)

        if not cfg_names:
            return violations

        funcs_to_check = []
        for func_node in comp.update_once_funcs:
            funcs_to_check.append((func_node, "@update_once"))
        for func_node in comp.update_ff_funcs:
            funcs_to_check.append((func_node, "@update_ff"))
        for func_node in comp.update_funcs:
            funcs_to_check.append((func_node, "@update"))
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                context = f"CalleeIfcCL method '{method_name}'"
                funcs_to_check.append((func_node, context))

        for func_node, context in funcs_to_check:
            writes = extract_writes(func_node)
            for write in writes:
                if write.name not in cfg_names:
                    continue
                # fv-strict: violations are NEVER suppressible
                violations.append(Violation(
                    rule="R_FV06",
                    severity="error",
                    message=(
                        f"cfg_ variable 's.{write.name}' is written at line {write.line} "
                        f"in {context}. "
                        "fv-strict: cfg_ variables are immutable and cannot be written in "
                        "update blocks or methods. This cannot be waived."
                    ),
                    file=comp.file,
                    line=write.line,
                    col=write.col,
                ))

        return violations
