"""R_FV03: No list.pop() in update blocks or methods (fv-strict)."""

import ast
from typing import List

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_all_nodes_of_type_recursive,
)
from . import Rule


class RFV03NoPopStrict(Rule):
    """fv-strict: .pop() is never allowed in update blocks or methods.

    Checks @update_once, @update_ff, and CalleeIfcCL method bodies for .pop()
    calls, walking recursively through helper functions. This is stricter than
    R24 which only warns on pop — fv-strict makes it an error that cannot be waived.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        funcs_to_check = []
        for func_node in comp.update_once_funcs:
            funcs_to_check.append((func_node, "@update_once"))
        for func_node in comp.update_ff_funcs:
            funcs_to_check.append((func_node, "@update_ff"))
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                context = f"CalleeIfcCL method '{method_name}'"
                funcs_to_check.append((func_node, context))

        for func_node, context in funcs_to_check:
            call_nodes = extract_all_nodes_of_type_recursive(
                func_node, comp.all_construct_funcs, ast.Call
            )
            for call_node, line in call_nodes:
                if not isinstance(call_node.func, ast.Attribute):
                    continue
                if call_node.func.attr != "pop":
                    continue
                # fv-strict: violations are NEVER suppressible
                violations.append(Violation(
                    rule="R_FV03",
                    severity="error",
                    message=(
                        f".pop() call at line {line} in {context}. "
                        "fv-strict: list.pop() is not allowed in update blocks or methods "
                        "and cannot be waived. Pre-allocate to max size and use valid flags "
                        "for occupancy tracking."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
