"""R34: CalleeIfcCL methods should be defined inside construct().

For proper CL discipline and RTL convertibility, CalleeIfcCL methods should be
defined inside the construct() method, not as class methods outside construct().

This ensures:
1. All component logic is localized in construct()
2. Easier RTL conversion
3. Better encapsulation

Handles both patterns:
1. method=_method_name (simple name - tracked in local_methods)
2. method=s._method_name (attribute access - detected via CalleeIfcCL analysis)
"""

import ast
from typing import List, Set, Tuple

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import ComponentInfo, is_suppressed


class R34CalleeInConstruct(BaseRule):
    """R34: CalleeIfcCL methods should be defined inside construct().

    CalleeIfcCL interfaces should reference methods defined inside construct(),
    not class methods defined outside construct().
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # comp.node is the ClassDef - get construct from its body
        construct_node = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                construct_node = item
                break

        if not construct_node:
            return violations

        # Get line range of construct
        construct_start = construct_node.lineno
        construct_end = construct_node.end_lineno or construct_node.lineno

        # Collect all class methods (FunctionDefs in class body, not in construct)
        class_methods = {}
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name != "construct":
                class_methods[item.name] = item

        # Find all CalleeIfcCL method references
        callee_method_refs = self._find_callee_method_refs(construct_node, class_methods)

        # Check each CalleeIfcCL method
        for method_name, func_def in callee_method_refs:
            if func_def is None:
                continue  # Method not found as a FunctionDef

            # Check if the method is defined inside construct
            if not self._is_in_construct(func_def, construct_start, construct_end):
                line = func_def.lineno
                if is_suppressed(source_lines, line, "R34"):
                    continue

                violations.append(Violation(
                    rule="R34",
                    severity="warning",
                    file=comp.file,
                    line=line,
                    col=0,
                    message=(
                        f"CalleeIfcCL method '{method_name}' is defined at line {line} "
                        f"outside construct(). Define CalleeIfcCL methods inside construct() "
                        f"for proper CL discipline and RTL convertibility."
                    ),
                ))

        return violations

    def _find_callee_method_refs(
        self, construct_node: ast.FunctionDef, class_methods: dict
    ) -> List[Tuple[str, ast.FunctionDef]]:
        """Find all CalleeIfcCL method references.

        Returns list of (method_name, FunctionDef or None) tuples.
        Handles both:
        - method=_method_name (simple name)
        - method=s._method_name (attribute access)
        """
        results = []
        seen = set()

        # Walk construct body to find CalleeIfcCL definitions
        for node in ast.walk(construct_node):
            if isinstance(node, ast.Call):
                # Check if this is a CalleeIfcCL call
                if self._is_callee_call(node):
                    # Find the method= keyword argument
                    for keyword in node.keywords:
                        if keyword.arg == "method":
                            method_name = self._extract_method_name(keyword.value)
                            if method_name and method_name not in seen:
                                seen.add(method_name)
                                # Look up the FunctionDef in class methods
                                func_def = class_methods.get(method_name)
                                results.append((method_name, func_def))

        return results

    def _is_callee_call(self, node: ast.Call) -> bool:
        """Check if this is a CalleeIfcCL() call."""
        if isinstance(node.func, ast.Name):
            return node.func.id == "CalleeIfcCL"
        if isinstance(node.func, ast.Attribute):
            return node.func.attr == "CalleeIfcCL"
        return False

    def _extract_method_name(self, node: ast.expr) -> str:
        """Extract method name from method= argument."""
        # method=_method_name (simple name)
        if isinstance(node, ast.Name):
            return node.id
        # method=s._method_name (attribute access)
        # s._method_name is Attribute(attr="_method_name", value=Attribute(value=Name("s")))
        if isinstance(node, ast.Attribute):
            # For s._method_name, node.attr is "_method_name"
            return node.attr
        return None

    def _is_in_construct(
        self, func_node: ast.FunctionDef, construct_start: int, construct_end: int
    ) -> bool:
        """Check if a function is defined inside construct's line range."""
        return construct_start <= func_node.lineno <= construct_end
