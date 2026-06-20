"""R15: No state mutation outside @update_ff.

State variables (prefix 'state_') must only be written inside @update_ff
blocks.  Variables with unrecognized prefix ('other') are handled by
R_VAR — once renamed to pending_/next_/state_, R15 naturally applies.
Pending_ and next_ writes are allowed in their respective contexts
(callee methods and @update_once).

This rule tracks writes through helper function calls recursively.
"""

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


class R15NoStateOutsideFF(BaseRule):
    """R15: No state mutation outside @update_ff."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # --- @update_once functions ---
        for func_node in comp.update_once_funcs:
            self._check_func(comp, source_lines, func_node, "@update_once", violations)

        # --- @update functions ---
        for func_node in comp.update_funcs:
            self._check_func(comp, source_lines, func_node, "@update", violations)

        # --- CalleeIfcCL method bodies ---
        for func_name, (func_node, callee_port) in comp.local_methods.items():
            # Only check methods that belong to a CalleeIfcCL (callee_port != "")
            if callee_port != "":
                self._check_func(
                    comp, source_lines, func_node, "CalleeIfcCL method", violations
                )

        return violations

    def _check_func(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        context: str,
        violations: List[Violation],
    ):
        # Recursively extract writes through helper function calls
        writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
        for var_name, line, _ in writes:
            base_name = var_name.lstrip("_")
            prefix = classify_prefix(base_name)
            if prefix == "state":
                if is_suppressed(source_lines, line, "R15"):
                    continue
                violations.append(
                    Violation(
                        rule="R15",
                        severity="error",
                        message=(
                            f"State variable 's.{var_name}' is written in {context} "
                            f"({func_node.name}, line {line}). Persistent state must "
                            f"only be modified in @update_ff. If this is intentional, "
                            f"add '# cl_check: allow' comment."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    )
                )
