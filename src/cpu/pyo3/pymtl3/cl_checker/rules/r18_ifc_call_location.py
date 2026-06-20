"""R18: Interface call location restrictions.

Allowed locations for CallerIfcCL calls:
  - CalleeIfcCL methods
  - @update_once blocks

Allowed locations for CalleeIfcCL calls:
  - CalleeIfcCL methods
  - @update_once blocks

Not allowed in:
  - @update_ff blocks
  - @update blocks
  (except .rdy() reads which are always allowed)

This rule tracks calls through helper function calls recursively.
"""

import ast
from typing import List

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
    if not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr != "rdy":
        return False
    inner = node.func.value
    if isinstance(inner, ast.Attribute):
        if isinstance(inner.value, ast.Name) and inner.value.id == "s":
            return True
    return False


def _find_rdy_lines(func_node: ast.FunctionDef) -> set:
    """Return the set of line numbers containing s.port.rdy() calls."""

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.rdy_lines: set = set()

        def visit_Call(self, node):
            if _is_rdy_call(node):
                self.rdy_lines.add(node.lineno)
            self.generic_visit(node)

    v = Visitor()
    v.visit(func_node)
    return v.rdy_lines


class R18IfcCallLocation(BaseRule):
    """R18: Interface call location restrictions.

    Allowed for CallerIfcCL calls:
      - CalleeIfcCL methods
      - @update_once blocks

    Allowed for CalleeIfcCL calls:
      - CalleeIfcCL methods
      - @update_once blocks

    Not allowed in @update_ff or @update blocks.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # ---- Check @update_ff — no interface calls allowed (except .rdy()) ----
        for func_node in comp.update_ff_funcs:
            # Recursively collect calls through helper functions
            all_calls = extract_all_calls_recursive(func_node, comp.all_construct_funcs)
            for port, _full_str, line in all_calls:
                if self._is_rdy_call_at_line(func_node, line):
                    continue
                if port in comp.caller_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"CallerIfcCL call 's.{port}(...)' found in "
                                f"@update_ff ({func_node.name}, line {line}). "
                                f"CallerIfcCL calls are only allowed in "
                                f"CalleeIfcCL methods or @update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )
                if port in comp.callee_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"CalleeIfcCL call 's.{port}(...)' found in "
                                f"@update_ff ({func_node.name}, line {line}). "
                                f"CalleeIfcCL calls are only allowed in "
                                f"CalleeIfcCL methods or @update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        # ---- Check @update — no interface calls allowed (except .rdy()) ----
        for func_node in comp.update_funcs:
            # Recursively collect calls through helper functions
            all_calls = extract_all_calls_recursive(func_node, comp.all_construct_funcs)
            for port, _full_str, line in all_calls:
                if self._is_rdy_call_at_line(func_node, line):
                    continue
                if port in comp.caller_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"CallerIfcCL call 's.{port}(...)' found in "
                                f"@update ({func_node.name}, line {line}). "
                                f"CallerIfcCL calls are only allowed in "
                                f"CalleeIfcCL methods or @update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )
                if port in comp.callee_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"CalleeIfcCL call 's.{port}(...)' found in "
                                f"@update ({func_node.name}, line {line}). "
                                f"CalleeIfcCL calls are only allowed in "
                                f"CalleeIfcCL methods or @update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        return violations

    def _is_rdy_call_at_line(self, func_node: ast.FunctionDef, target_line: int) -> bool:
        """Check if the call at target_line is an s.port.rdy() call."""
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
