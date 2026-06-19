"""R29: No unused CallerIfcCL/CalleeIfcCL ports."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_calls_on_s,
    is_suppressed,
    _get_s_attr_name,
)


class R29NoUnusedPorts(BaseRule):
    """R29: No unused CallerIfcCL/CalleeIfcCL ports.

    Unused interface ports add clutter and may indicate missing
    connections or dead code. They should be removed or documented
    with a suppression comment.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Check CallerIfcCL: not called and not connected
        for port_name, caller in comp.caller_ifcs.items():
            if not caller.is_called and not caller.is_connected:
                line = caller.line
                if is_suppressed(source_lines, line, "R29"):
                    continue

                violations.append(Violation(
                    rule="R29",
                    severity="warning",
                    message=(
                        f"CallerIfcCL 's.{port_name}' is declared but never "
                        f"called or connected. Unused interface ports should "
                        f"be removed or documented."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        # Check CalleeIfcCL: check if port name appears in any //= connection
        # or is referenced outside its declaration
        callee_referenced = self._find_callee_references(comp)

        for port_name, callee in comp.callee_ifcs.items():
            if port_name not in callee_referenced:
                line = callee.line
                if is_suppressed(source_lines, line, "R29"):
                    continue

                violations.append(Violation(
                    rule="R29",
                    severity="warning",
                    message=(
                        f"CalleeIfcCL 's.{port_name}' is declared but never "
                        f"referenced outside its declaration. Unused interface "
                        f"ports should be removed or documented."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations

    def _find_callee_references(self, comp: ComponentInfo) -> set:
        """Find CalleeIfcCL port names referenced in update blocks or //= connections.

        Returns a set of port names that are referenced.
        """
        referenced = set()

        # Check //= connections (AugAssign with MatMult) — handled during extraction
        # We check if the port name appears in any @update_once/@update_ff body
        all_funcs = list(comp.update_once_funcs) + list(comp.update_ff_funcs)

        for func_node in all_funcs:
            class RefVisitor(ast.NodeVisitor):
                def visit_Attribute(self, node):
                    attr = _get_s_attr_name(node)
                    if attr and attr in comp.callee_ifcs:
                        referenced.add(attr)
                    self.generic_visit(node)

                def visit_AugAssign(self, node):
                    # Check for //= connections
                    if isinstance(node.op, ast.MatMult):
                        attr = _get_s_attr_name(node.target)
                        if attr and attr in comp.callee_ifcs:
                            referenced.add(attr)
                    self.generic_visit(node)

            RefVisitor().visit(func_node)

        return referenced
