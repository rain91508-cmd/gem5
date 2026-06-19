"""R26: Cross-component calls use CalleeIfcCL/CallerIfcCL."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
    _get_s_attr_name,
)


class R26UseIfcPorts(BaseRule):
    """R26: Cross-component calls must use CalleeIfcCL/CallerIfcCL interfaces.

    Direct method calls on sub-components (e.g. s.sub_comp.some_method(...))
    bypass the interface mechanism and should be replaced with proper
    CalleeIfcCL/CallerIfcCL port connections.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Collect all function bodies to check
        func_bodies = []
        for func_node in comp.update_once_funcs:
            func_bodies.append(func_node)
        for func_node in comp.update_ff_funcs:
            func_bodies.append(func_node)
        for method_name, (func_node, _) in comp.local_methods.items():
            func_bodies.append(func_node)

        # Known interface port names
        known_ports = set(comp.callee_ifcs.keys()) | set(comp.caller_ifcs.keys())

        for func_node in func_bodies:
            calls = self._extract_sub_comp_calls(func_node, comp.sub_components, known_ports)

            for sub, method, line, col in calls:
                if is_suppressed(source_lines, line, "R26"):
                    continue

                violations.append(Violation(
                    rule="R26",
                    severity="error",
                    message=(
                        f"Direct method call 's.{sub}.{method}(...)' at line "
                        f"{line}. Cross-component calls must use "
                        f"CalleeIfcCL/CallerIfcCL interfaces. Define an "
                        f"interface port and connect with //=."
                    ),
                    file=comp.file,
                    line=line,
                    col=col,
                ))

        return violations

    def _extract_sub_comp_calls(
        self,
        node: ast.AST,
        sub_components: dict,
        known_ports: set,
    ) -> List[tuple]:
        """Find s.sub_comp.some_method(...) patterns.

        Returns [(sub_comp_name, method_name, line, col)].
        """
        results = []

        class Visitor(ast.NodeVisitor):
            def visit_Call(self, call_node):
                # Pattern: s.sub_comp.method(...)
                # func is Attribute(attr="method", value=Attribute(value=Name("s"), attr="sub_comp"))
                if isinstance(call_node.func, ast.Attribute):
                    method = call_node.func.attr
                    if isinstance(call_node.func.value, ast.Attribute):
                        inner_attr = _get_s_attr_name(call_node.func.value)
                        if inner_attr and inner_attr in sub_components:
                            # This is a call on a sub-component
                            # Check if it's a known interface port
                            if method not in known_ports:
                                results.append((
                                    inner_attr,
                                    method,
                                    call_node.lineno,
                                    call_node.col_offset,
                                ))
                self.generic_visit(call_node)

        Visitor().visit(node)
        return results
