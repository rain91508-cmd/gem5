"""R16: @update_ff must not contain interface calls or their helper functions.

@update_ff blocks are purely combinational state-update logic and must
not invoke CallerIfcCL or CalleeIfcCL methods.  The .rdy() read access
is allowed since it is a query, not a call.

This rule tracks calls through helper function calls recursively.
"""

import ast
from typing import List, Tuple

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_calls_on_s,
    extract_all_calls_recursive,
    is_suppressed,
)


def _is_rdy_call(node: ast.Call) -> bool:
    """Return True if this is an s.port.rdy() pattern (a read, not a call)."""
    # node.func must be Attribute where attr == "rdy"
    # and node.func.value must be Attribute on s (s.port)
    if not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr != "rdy":
        return False
    # Check that the value is s.port
    inner = node.func.value
    if isinstance(inner, ast.Attribute):
        if isinstance(inner.value, ast.Name) and inner.value.id == "s":
            return True
    return False


class R16NoIfcInFF(BaseRule):
    """R16: @update_ff must not contain interface calls."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        for func_node in comp.update_ff_funcs:
            # Walk the AST directly to find calls and filter out .rdy()
            self._check_ff(comp, source_lines, func_node, violations)

        return violations

    def _check_ff(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        violations: List[Violation],
    ):
        # Collect all s.XXX(...) calls recursively through helper functions
        all_calls = extract_all_calls_recursive(func_node, comp.all_construct_funcs)

        for port, full_call_str, line in all_calls:
            # Check if this is actually an s.port.rdy() call by walking AST
            if self._is_rdy_call_in_func(func_node, line):
                continue

            if port in comp.caller_ifcs or port in comp.callee_ifcs:
                if is_suppressed(source_lines, line, "R16"):
                    continue
                violations.append(
                    Violation(
                        rule="R16",
                        severity="error",
                        message=(
                            f"Interface call 's.{port}(...)' found in @update_ff "
                            f"({func_node.name}, line {line}). @update_ff must not "
                            f"call CallerIfcCL or CalleeIfcCL methods. Move the call "
                            f"to an @update_once block."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    )
                )

    def _is_rdy_call_in_func(
        self, func_node: ast.FunctionDef, target_line: int
    ) -> bool:
        """Walk the AST to check if the call at target_line is an s.port.rdy() call."""

        class RdyVisitor(ast.NodeVisitor):
            def __init__(self):
                self.found = False

            def visit_Call(self, node):
                if node.lineno == target_line and _is_rdy_call(node):
                    self.found = True
                self.generic_visit(node)

        visitor = RdyVisitor()
        visitor.visit(func_node)
        return visitor.found
