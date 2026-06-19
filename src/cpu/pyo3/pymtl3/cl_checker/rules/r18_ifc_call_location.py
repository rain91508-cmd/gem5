"""R18: Interface calls only in @update_once; no CallerIfcCL in callee method.

Part A — No CallerIfcCL calls in CalleeIfcCL methods:
  CalleeIfcCL methods must not call CallerIfcCL ports.  They should
  buffer the request in pending_* and forward via @update_once.

Part B — Interface calls only in @update_once:
  @update_ff and @update blocks must not call CallerIfcCL or CalleeIfcCL
  ports (except .rdy() reads).
"""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_calls_on_s,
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
    """R18: Interface calls only in @update_once; no CallerIfcCL in callee method."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # ---- Part A: No CallerIfcCL calls in CalleeIfcCL methods ----
        for func_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port == "":
                continue  # not a CalleeIfcCL method
            calls = extract_calls_on_s(func_node)
            for port, _full_str, line in calls:
                if port in comp.caller_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"CallerIfcCL call 's.{port}(...)' found in "
                                f"CalleeIfcCL method '{func_name}' (line {line}). "
                                f"CalleeIfcCL methods must not call CallerIfcCL "
                                f"ports. Buffer the request in pending_* and "
                                f"forward via @update_once."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        # ---- Part B: Interface calls only in @update_once ----

        # Check @update_ff — no caller_ifcs or callee_ifcs calls (skip .rdy())
        for func_node in comp.update_ff_funcs:
            rdy_lines = _find_rdy_lines(func_node)
            calls = extract_calls_on_s(func_node)
            for port, _full_str, line in calls:
                if line in rdy_lines:
                    continue
                if port in comp.caller_ifcs or port in comp.callee_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"Interface call 's.{port}(...)' found in "
                                f"@update_ff ({func_node.name}, line {line}). "
                                f"Interface calls are only allowed in "
                                f"@update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        # Check @update — no caller_ifcs calls
        for func_node in comp.update_funcs:
            rdy_lines = _find_rdy_lines(func_node)
            calls = extract_calls_on_s(func_node)
            for port, _full_str, line in calls:
                if line in rdy_lines:
                    continue
                if port in comp.caller_ifcs:
                    if is_suppressed(source_lines, line, "R18"):
                        continue
                    violations.append(
                        Violation(
                            rule="R18",
                            severity="error",
                            message=(
                                f"Interface call 's.{port}(...)' found in "
                                f"@update ({func_node.name}, line {line}). "
                                f"Interface calls are only allowed in "
                                f"@update_once blocks."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        return violations
