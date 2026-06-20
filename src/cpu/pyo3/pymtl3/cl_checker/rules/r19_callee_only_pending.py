"""R19: CalleeIfcCL methods only write pending_* variables."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_all_writes_recursive,
    classify_prefix,
    is_suppressed,
)


class R19CalleeOnlyPending(BaseRule):
    """R19: CalleeIfcCL methods must only write to pending_* variables.

    CalleeIfcCL methods receive external requests and should buffer them
    into pending_* variables. Processing should happen in @update_once
    or @update_ff.
    
    This rule tracks writes through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Iterate over local methods that are CalleeIfcCL methods
        # (second tuple element != "" means it's a CalleeIfcCL method)
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port == "":
                continue

            # Recursively extract writes through helper function calls
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)

            for var_name, line, _ in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)

                if prefix == "other" or prefix == "state":
                    severity = "error"
                elif prefix == "next":
                    severity = "warning"
                else:
                    # prefix == "pending" — allowed
                    continue

                if is_suppressed(source_lines, line, "R19"):
                    continue

                violations.append(Violation(
                    rule="R19",
                    severity=severity,
                    message=(
                        f"CalleeIfcCL method '{method_name}' writes to "
                        f"'s.{var_name}' (line {line}). "
                        f"CalleeIfcCL methods must only write to pending_* "
                        f"variables. Buffer the request through pending_* "
                        f"and process in @update_once or @update_ff."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
