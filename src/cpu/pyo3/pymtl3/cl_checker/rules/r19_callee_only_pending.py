"""R19: CalleeIfcCL methods only write pending_* variables."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    classify_prefix,
    is_suppressed,
)


class R19CalleeOnlyPending(BaseRule):
    """R19: CalleeIfcCL methods must only write to pending_* variables.

    CalleeIfcCL methods receive external requests and should buffer them
    into pending_* variables. Processing should happen in @update_ff.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Iterate over local methods that are CalleeIfcCL methods
        # (second tuple element != "" means it's a CalleeIfcCL method)
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port == "":
                continue

            writes = extract_writes(func_node)

            for write in writes:
                base_name = write.name.lstrip("_")
                prefix = classify_prefix(base_name)

                if prefix == "other" or prefix == "state":
                    severity = "error"
                elif prefix == "next":
                    severity = "warning"
                else:
                    # prefix == "pending" — allowed
                    continue

                if is_suppressed(source_lines, write.line, "R19"):
                    continue

                violations.append(Violation(
                    rule="R19",
                    severity=severity,
                    message=(
                        f"CalleeIfcCL method '{method_name}' writes to "
                        f"'s.{write.name}' (line {write.line}). "
                        f"CalleeIfcCL methods must only write to pending_* "
                        f"variables. Buffer the request through pending_* "
                        f"and process in @update_ff."
                    ),
                    file=comp.file,
                    line=write.line,
                    col=write.col,
                ))

        return violations
