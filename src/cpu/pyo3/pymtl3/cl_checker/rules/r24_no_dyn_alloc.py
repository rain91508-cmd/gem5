"""R24: No dynamically growing lists/dicts (including helper functions)."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_dynamic_allocations,
    extract_all_nodes_of_type_recursive,
    is_suppressed,
)


class R24NoDynAlloc(BaseRule):
    """R24: No dynamically growing lists/dicts in hardware models.

    Hardware does not support dynamic memory allocation. Lists and dicts
    must be pre-allocated to their maximum size with valid flags for
    occupancy tracking.

    This rule tracks dynamic allocations through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Check @update_once bodies
        for func_node in comp.update_once_funcs:
            self._check_func(comp, source_lines, func_node, "@update_once", violations)

        # Check @update_ff bodies
        for func_node in comp.update_ff_funcs:
            self._check_func(comp, source_lines, func_node, "@update_ff", violations)

        # Check CalleeIfcCL method bodies
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                context = f"CalleeIfcCL method '{method_name}'"
                self._check_func(comp, source_lines, func_node, context, violations)

        return violations

    def _check_func(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        context: str,
        violations: List[Violation],
    ):
        # Recursively extract dynamic allocations through helper functions
        all_call_nodes = extract_all_nodes_of_type_recursive(
            func_node, comp.all_construct_funcs, ast.Call
        )

        for call_node, line in all_call_nodes:
            # Check if this is a dynamic allocation call
            alloc = self._check_dynamic_alloc(call_node)
            if alloc:
                method, target = alloc
                if is_suppressed(source_lines, line, "R24"):
                    continue

                if method in ("append", "extend", "insert"):
                    severity = "error"
                elif method == "pop(0)":
                    severity = "warning"
                else:
                    severity = "warning"

                violations.append(Violation(
                    rule="R24",
                    severity=severity,
                    message=(
                        f"Dynamic allocation '{target}.{method}()' at line {line} "
                        f"in {context}. Hardware does not support dynamic memory. "
                        f"Pre-allocate to max size and use valid flags for occupancy."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

    def _check_dynamic_alloc(self, node: ast.Call) -> tuple:
        """Check if a Call node is a dynamic allocation. Returns (method, target) or None."""
        # Check for .append(), .extend(), .insert(), .pop(), etc.
        if isinstance(node.func, ast.Attribute):
            method = node.func.attr
            # Get the target (e.g., s._queue.append -> s._queue, append)
            target_node = node.func.value
            if isinstance(target_node, ast.Attribute):
                target = f"s.{target_node.attr}"
            elif isinstance(target_node, ast.Name):
                target = target_node.id
            else:
                target = "<expr>"

            if method in ("append", "extend", "insert", "pop"):
                if method == "pop" and len(node.args) == 1:
                    method = "pop(0)"
                return (method, target)
        return None
