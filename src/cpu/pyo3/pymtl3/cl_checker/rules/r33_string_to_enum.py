"""R33: Variables assigned string literals should use Enum instead.

String literals used as enum-like values (state names, status codes, etc.)
should be replaced with proper Enum types for better type safety and IDE support.
"""

import ast
from typing import (
    List,
    Set,
    Tuple,
)

from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
)
from ..violations import Violation
from . import Rule as BaseRule


class R33StringToEnum(BaseRule):
    """R33: Suggest using Enum instead of string literals.

    When variables are assigned string literals, especially when used as
    enum-like values (comparisons, state machines, status codes), suggest
    replacing them with proper Enum types.

    Examples:
        # Bad: string comparison
        if s._state == "READY":

        # Good: enum comparison
        if s._state == State.READY:
    """

    def check(
        self, comp: ComponentInfo, source_lines: List[str]
    ) -> List[Violation]:
        violations: List[Violation] = []

        # Find all string assignments and string comparisons
        string_assignments = self._find_string_assignments(comp)
        string_comparisons = self._find_string_comparisons(comp)

        # Group by variable to find patterns
        var_string_uses = {}
        for var_name, line in string_assignments:
            if var_name not in var_string_uses:
                var_string_uses[var_name] = {"assigns": [], "compares": []}
            var_string_uses[var_name]["assigns"].append(line)

        for var_name, line in string_comparisons:
            if var_name not in var_string_uses:
                var_string_uses[var_name] = {"assigns": [], "compares": []}
            var_string_uses[var_name]["compares"].append(line)

        # Report violations for variables that use string values
        for var_name, uses in var_string_uses.items():
            all_lines = sorted(set(uses["assigns"] + uses["compares"]))
            first_line = all_lines[0]

            if is_suppressed(source_lines, first_line, "R33"):
                continue

            location = "assignment" if uses["assigns"] else "comparison"
            violation_type = "assigned" if uses["assigns"] else "compared"

            violations.append(
                Violation(
                    rule="R33",
                    severity="warning",
                    file=comp.file,
                    line=first_line,
                    col=0,
                    message=(
                        f"Variable 's.{var_name}' is {violation_type} string literal(s) "
                        f"(line {', '.join(map(str, all_lines[:3]))}{'...' if len(all_lines) > 3 else ''}). "
                        f"Consider using Enum for better type safety and IDE support. "
                        f"Example: from enum import Enum; class X(Enum): VALUE = 'value'"
                    ),
                )
            )

        return violations

    def _find_string_assignments(
        self, comp: ComponentInfo
    ) -> List[Tuple[str, int]]:
        """Find all 's.var = string_literal' assignments."""
        results = []

        def is_string_literal(node):
            """Check if node is a string literal."""
            if isinstance(node, ast.Constant):
                return isinstance(node.value, str)
            if isinstance(node, ast.Str):
                return True
            return False

        def contains_string(node):
            """Check if node or its children contain a string literal.

            String constants used as subscript slices (dict keys, e.g.
            entry["paddr"]) are NOT counted — they are key lookups, not
            assigned string values.
            """
            if is_string_literal(node):
                return True
            if isinstance(node, ast.Subscript):
                # Walk the subscripted base, but skip the slice when it is
                # a string literal (a dict key, not an assigned value).
                if contains_string(node.value):
                    return True
                if is_string_literal(node.slice):
                    return False
                return contains_string(node.slice)
            for child in ast.iter_child_nodes(node):
                if contains_string(child):
                    return True
            return False

        # Check construct() for top-level assignments
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                for stmt in item.body:
                    if isinstance(stmt, ast.Assign):
                        for target in stmt.targets:
                            if self._is_s_attr(target):
                                if contains_string(stmt.value):
                                    results.append((target.attr, stmt.lineno))

        # Check @update_ff, @update_once, and CalleeIfcCL methods
        for func_node in comp.update_ff_funcs + comp.update_once_funcs:
            results.extend(self._find_strings_in_func(func_node))

        for method_name, (
            func_node,
            callee_port,
        ) in comp.local_methods.items():
            if callee_port != "":  # Only CalleeIfcCL methods
                results.extend(self._find_strings_in_func(func_node))

        return results

    def _find_string_comparisons(
        self, comp: ComponentInfo
    ) -> List[Tuple[str, int]]:
        """Find all 's.var == string' or 'string == s.var' comparisons."""
        results = []

        for func_node in comp.update_ff_funcs + comp.update_once_funcs:
            results.extend(self._find_comparisons_in_func(func_node))

        for method_name, (
            func_node,
            callee_port,
        ) in comp.local_methods.items():
            if callee_port != "":
                results.extend(self._find_comparisons_in_func(func_node))

        return results

    def _find_strings_in_func(
        self, func_node: ast.FunctionDef
    ) -> List[Tuple[str, int]]:
        """Find s.var = string assignments in a function."""
        results = []

        def is_s_attr(node):
            return (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "s"
            )

        def is_string_literal(node):
            """Check if node is a string literal."""
            if isinstance(node, ast.Constant):
                return isinstance(node.value, str)
            if isinstance(node, ast.Str):
                return True
            return False

        def contains_string(node):
            """Check if node or its children contain a String literal.

            String constants used as subscript slices (dict keys, e.g.
            entry["paddr"]) are NOT counted — they are key lookups, not
            assigned string values.
            """
            if is_string_literal(node):
                return True
            if isinstance(node, ast.Subscript):
                # Walk the subscripted base, but skip the slice when it is
                # a string literal (a dict key, not an assigned value).
                if contains_string(node.value):
                    return True
                if is_string_literal(node.slice):
                    return False
                return contains_string(node.slice)
            for child in ast.iter_child_nodes(node):
                if contains_string(child):
                    return True
            return False

        class StringAssignVisitor(ast.NodeVisitor):
            def visit_Assign(self, node):
                for target in node.targets:
                    if is_s_attr(target):
                        if contains_string(node.value):
                            results.append((target.attr, node.lineno))
                self.generic_visit(node)

        StringAssignVisitor().visit(func_node)
        return results

    def _find_comparisons_in_func(
        self, func_node: ast.FunctionDef
    ) -> List[Tuple[str, int]]:
        """Find s.var == string or string == s.var comparisons in a function."""
        results = []

        def is_s_attr(node):
            return (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "s"
            )

        def is_string_literal(node):
            """Check if node is a string literal."""
            if isinstance(node, ast.Constant):
                return isinstance(node.value, str)
            if isinstance(node, ast.Str):
                return True
            return False

        class StringCompareVisitor(ast.NodeVisitor):
            def visit_Compare(self, node):
                # Check left side: s.var == "string"
                if is_s_attr(node.left):
                    if is_string_literal(node.comparators[0]):
                        results.append((node.left.attr, node.lineno))
                # Check right side: "string" == s.var
                elif is_string_literal(node.left):
                    if is_s_attr(node.comparators[0]):
                        results.append((node.comparators[0].attr, node.lineno))
                self.generic_visit(node)

        StringCompareVisitor().visit(func_node)
        return results

    def _is_s_attr(self, node: ast.AST) -> bool:
        """Check if node is 's.attr'."""
        return (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "s"
        )
