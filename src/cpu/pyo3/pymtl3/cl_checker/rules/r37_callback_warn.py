"""R37: Callback patterns flagged (warning only)."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
)


class R37CallbackWarn(BaseRule):
    """R37: Callback patterns flagged as warnings.

    Passing a locally defined function as an argument to another function
    creates a callback pattern. Callbacks cross component boundaries and
    may access/modify state in both caller and callee, which should use
    proper CalleeIfcCL/CallerIfcCL interfaces instead.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Build set of local method names
        local_method_names = set(comp.local_methods.keys())

        # Check @update_once bodies
        for func_node in comp.update_once_funcs:
            self._check_func(comp, source_lines, func_node, local_method_names, violations)

        # Check local method bodies (CalleeIfcCL methods, rdy functions, etc.)
        for method_name, (func_node, _) in comp.local_methods.items():
            self._check_func(comp, source_lines, func_node, local_method_names, violations)

        return violations

    def _check_func(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        local_method_names: set,
        violations: List[Violation],
    ):
        """Walk AST for Call nodes where an argument is a local method name."""

        class CallbackVisitor(ast.NodeVisitor):
            def visit_Call(self, call_node):
                for arg in call_node.args:
                    if isinstance(arg, ast.Name) and arg.id in local_method_names:
                        line = call_node.lineno
                        if is_suppressed(source_lines, line, "R37"):
                            continue

                        violations.append(Violation(
                            rule="R37",
                            severity="warning",
                            message=(
                                f"Callback pattern detected: '{arg.id}' "
                                f"passed as argument at line {line}. "
                                f"Callbacks cross component boundaries and "
                                f"may access/modify state in both caller and "
                                f"callee. Ensure proper "
                                f"CalleeIfcCL/CallerIfcCL interfaces."
                            ),
                            file=comp.file,
                            line=line,
                            col=call_node.col_offset,
                        ))

                self.generic_visit(call_node)

        CallbackVisitor().visit(func_node)
