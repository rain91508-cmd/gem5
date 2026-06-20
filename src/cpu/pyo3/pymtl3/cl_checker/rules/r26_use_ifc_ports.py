"""R26: Cross-component calls use CalleeIfcCL/CallerIfcCL."""

import ast
from typing import Dict, List, Set, Tuple

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
    _get_s_attr_name,
    extract_local_calls,
)


class R26UseIfcPorts(BaseRule):
    """R26: Cross-component calls must use CalleeIfcCL/CallerIfcCL interfaces.

    Two patterns are flagged:
    1. Direct method calls on sub-components: s.sub_comp.method(...)
       These bypass the interface mechanism entirely.
    2. Internal calls to the component's own CalleeIfcCL ports: s.port(...)
       CalleeIfcCL ports should be called by external components via //=,
       not called internally. Use a CallerIfcCL with //= connection instead.

    Both patterns are checked recursively through helper function calls.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Build a lookup of class-level methods (outside construct) for recursive traversal
        self._class_methods: Dict[str, ast.FunctionDef] = {}
        construct_name = "construct"
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name != construct_name:
                self._class_methods[item.name] = item

        # Collect all function bodies to check:
        # 1. Decorated update blocks (inside construct)
        # 2. CalleeIfcCL method functions (inside construct)
        # 3. Class-level methods (outside construct, like _complete_prediction)
        func_bodies: List[Tuple[ast.FunctionDef, str]] = []
        for func_node in comp.update_once_funcs:
            func_bodies.append((func_node, func_node.name))
        for func_node in comp.update_ff_funcs:
            func_bodies.append((func_node, func_node.name))
        for func_name, (func_node, _) in comp.local_methods.items():
            func_bodies.append((func_node, func_name))

        # Add class-level methods not already included
        included_names = {f.name for f, _ in func_bodies}
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name != construct_name:
                if item.name not in included_names:
                    func_bodies.append((item, item.name))

        # For each top-level function, check it and its helpers recursively
        visited_global: Set[str] = set()
        for func_node, func_name in func_bodies:
            self._check_func_and_helpers(
                func_node, func_name, comp, source_lines,
                visited_global, violations,
            )

        return violations

    def _check_func_and_helpers(
        self,
        func_node: ast.FunctionDef,
        func_name: str,
        comp: ComponentInfo,
        source_lines: List[str],
        visited: Set[str],
        violations: List[Violation],
    ):
        """Check a function and its helper functions recursively."""
        if func_name in visited:
            return
        visited.add(func_name)

        # Pattern 1: Direct sub-component calls in this function
        calls = self._extract_sub_comp_calls(func_node, comp.sub_components)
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

        # Pattern 2: Internal CalleeIfcCL calls in this function
        internal_calls = self._extract_internal_callee_calls(
            func_node, comp.callee_ifcs
        )
        for port, line, col in internal_calls:
            if is_suppressed(source_lines, line, "R26"):
                continue
            violations.append(Violation(
                rule="R26",
                severity="error",
                message=(
                    f"Internal CalleeIfcCL call 's.{port}(...)' at line "
                    f"{line} in '{func_name}'. Calling a component's own "
                    f"CalleeIfcCL port internally bypasses the interface. "
                    f"Use a CallerIfcCL with //= connection instead."
                ),
                file=comp.file,
                line=line,
                col=col,
            ))

        # Recurse into helper functions
        local_calls = extract_local_calls(func_node)
        for callee_name, _ in local_calls:
            if callee_name in comp.all_construct_funcs:
                self._check_func_and_helpers(
                    comp.all_construct_funcs[callee_name],
                    callee_name, comp, source_lines,
                    visited, violations,
                )
            elif callee_name in self._class_methods:
                self._check_func_and_helpers(
                    self._class_methods[callee_name],
                    callee_name, comp, source_lines,
                    visited, violations,
                )

    def _extract_sub_comp_calls(
        self,
        node: ast.AST,
        sub_components: dict,
    ) -> List[tuple]:
        """Find s.sub_comp.some_method(...) patterns.

        Returns [(sub_comp_name, method_name, line, col)].
        """
        results = []

        class Visitor(ast.NodeVisitor):
            def visit_Call(self, call_node):
                if isinstance(call_node.func, ast.Attribute):
                    method = call_node.func.attr
                    if isinstance(call_node.func.value, ast.Attribute):
                        inner_attr = _get_s_attr_name(call_node.func.value)
                        if inner_attr and inner_attr in sub_components:
                            results.append((
                                inner_attr,
                                method,
                                call_node.lineno,
                                call_node.col_offset,
                            ))
                self.generic_visit(call_node)

        Visitor().visit(node)
        return results

    def _extract_internal_callee_calls(
        self,
        node: ast.AST,
        callee_ifcs: dict,
    ) -> List[tuple]:
        """Find s.port(...) calls where port is a CalleeIfcCL owned by this component.

        Returns [(port_name, line, col)].
        """
        results = []

        class Visitor(ast.NodeVisitor):
            def visit_Call(self, call_node):
                # Pattern: s.port(...) where port is in callee_ifcs
                if isinstance(call_node.func, ast.Attribute):
                    attr = _get_s_attr_name(call_node.func)
                    if attr and attr in callee_ifcs:
                        results.append((
                            attr,
                            call_node.lineno,
                            call_node.col_offset,
                        ))
                self.generic_visit(call_node)

        Visitor().visit(node)
        return results
