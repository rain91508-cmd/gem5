"""R32: No calls to methods defined outside construct().

Calls to functions defined outside construct() (including imports and class methods)
should be avoided in decorated functions. Use local helper functions defined in
construct() or component interfaces instead.

Built-in functions (range, len, zip, enumerate, etc.) are allowed, as are the
built-in exception constructors (`raise AssertionError(...)`) and calls to a
config-injected callable held in a `s._cfg_*` / `s.cfg_*` attribute.

This ensures proper CL discipline where all state mutations go through tracked paths.
"""

import ast
from typing import List, Set

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_local_calls,
    is_suppressed,
)

# Python built-in functions that are safe to use
BUILTIN_FUNCTIONS = {
    'range', 'len', 'zip', 'enumerate', 'map', 'filter', 'reversed',
    'sorted', 'any', 'all', 'sum', 'min', 'max', 'abs', 'round',
    'list', 'dict', 'set', 'tuple', 'str', 'int', 'float', 'bool',
    'isinstance', 'issubclass', 'hasattr', 'getattr', 'setattr',
    'print', 'hex', 'bin', 'oct', 'ord', 'chr', 'slice',
}

# Built-in exception constructors. Constructing an exception object neither reads
# nor writes component state, so `raise AssertionError(...)` is not external coupling.
BUILTIN_EXCEPTIONS = {
    'BaseException', 'Exception', 'ArithmeticError', 'AssertionError',
    'AttributeError', 'BufferError', 'EOFError', 'ImportError',
    'LookupError', 'MemoryError', 'NameError', 'OSError', 'IOError',
    'EnvironmentError', 'ReferenceError', 'RuntimeError', 'StopIteration',
    'StopAsyncIteration', 'SyntaxError', 'SystemError', 'SystemExit',
    'KeyboardInterrupt', 'GeneratorExit', 'TypeError', 'ValueError',
    'ZeroDivisionError', 'FloatingPointError', 'OverflowError',
    'IndexError', 'KeyError', 'NotImplementedError', 'RecursionError',
    'UnboundLocalError', 'FileNotFoundError', 'FileExistsError',
    'PermissionError', 'IsADirectoryError', 'NotADirectoryError',
    'TimeoutError', 'ConnectionError', 'BrokenPipeError', 'UnicodeError',
    'UnicodeDecodeError', 'UnicodeEncodeError', 'Warning', 'UserWarning',
    'DeprecationWarning', 'RuntimeWarning', 'FutureWarning',
}

# `s.<attr>()` whose attribute is a config-injected callable (R_VAR/R31 prefix):
# a configuration value, not component state.
CFG_CALLABLE_PREFIXES = ('_cfg_', 'cfg_')


def _collect_cfg_callable_attrs(func_node: ast.AST) -> Set[str]:
    """Attribute names called as ``s.<_cfg_|cfg_>*()`` inside a function."""
    names: Set[str] = set()

    class CfgCallVisitor(ast.NodeVisitor):
        def visit_Call(self, node):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == 's'
                and func.attr.startswith(CFG_CALLABLE_PREFIXES)
            ):
                names.add(func.attr)
            self.generic_visit(node)

    CfgCallVisitor().visit(func_node)
    return names


class R32ExternalCalls(BaseRule):
    """R32: No calls to external methods.

    Warns about function calls in decorated functions that don't reference
    local helpers defined in construct(). This includes:
    - Calls to imported functions
    - Calls to class methods defined elsewhere
    - Calls to methods on sub-components not tracked by R26
    - Built-in function calls that may have side effects

    Note: Component interface calls (s.ifc_name()) are checked by other rules.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Get set of all local function names
        local_funcs = set(comp.all_construct_funcs.keys())

        # Check all decorated functions
        functions_to_check = (
            list(comp.update_ff_funcs) +
            list(comp.update_once_funcs) +
            list(comp.update_funcs)
        )

        # Also check CalleeIfcCL methods
        for func_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":  # Only CalleeIfcCL methods
                functions_to_check.append(func_node)

        for func_node in functions_to_check:
            self._check_function(
                comp, source_lines, func_node,
                local_funcs, violations
            )

        return violations

    def _check_function(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        local_funcs: Set[str],
        violations: List[Violation],
    ):
        """Check a function for external calls."""
        func_name = func_node.name if hasattr(func_node, 'name') else '<anonymous>'

        # Extract local calls (simple function calls like _helper())
        local_calls = extract_local_calls(func_node)

        # s.<_cfg_|cfg_>*() callees are configuration callables, not external code
        cfg_calls = _collect_cfg_callable_attrs(func_node)

        # Also check for method calls that might be external
        external_calls = self._find_external_calls(func_node)

        for callee_name, line in local_calls:
            # Skip if it's a local helper defined in construct
            if callee_name in local_funcs:
                continue

            # Skip if it's a built-in function (safe to use)
            if callee_name in BUILTIN_FUNCTIONS:
                continue

            # Skip if it's a built-in exception constructor (safe to raise)
            if callee_name in BUILTIN_EXCEPTIONS:
                continue

            # Skip if it's a config-injected callable: s._cfg_foo() / s.cfg_foo()
            if callee_name in cfg_calls:
                continue

            # Skip if it's a CallerIfcCL or CalleeIfcCL interface port call
            # (s.port_name() where port_name is a known interface)
            if callee_name in comp.caller_ifcs or callee_name in comp.callee_ifcs:
                continue

            # Skip if suppressed
            if is_suppressed(source_lines, line, "R32"):
                continue

            # It's an external call - report it
            violations.append(Violation(
                rule="R32",
                severity="warning",
                message=(
                    f"External function call '{callee_name}()' at line {line} in "
                    f"'{func_name}'. Use local helper functions defined in construct() "
                    f"or component interfaces instead."
                ),
                file=comp.file,
                line=line,
                col=0,
            ))

        for call_info in external_calls:
            callee_name, line, call_type = call_info
            if is_suppressed(source_lines, line, "R32"):
                continue

            violations.append(Violation(
                rule="R32",
                severity="warning",
                message=(
                    f"External {call_type} call '{callee_name}' at line {line} in "
                    f"'{func_name}'. Use local helper functions defined in construct() "
                    f"or component interfaces instead."
                ),
                file=comp.file,
                line=line,
                col=0,
            ))

    def _find_external_calls(self, func_node: ast.FunctionDef) -> List[tuple]:
        """Find method calls and attribute calls that might be external.

        Returns list of (name, line, call_type) tuples.
        """
        external = []

        class CallVisitor(ast.NodeVisitor):
            def visit_Call(self, node):
                # Skip simple function calls (handled by extract_local_calls)
                if isinstance(node.func, ast.Name):
                    self.generic_visit(node)
                    return

                # Check for method calls on objects
                if isinstance(node.func, ast.Attribute):
                    # Skip s.XXX interface calls (handled elsewhere)
                    if (isinstance(node.func.value, ast.Name) and
                        node.func.value.id == 's'):
                        self.generic_visit(node)
                        return

                    # Check for method calls like self.method() or obj.method()
                    if isinstance(node.func.value, ast.Name):
                        obj_name = node.func.value.id
                        method_name = node.func.attr

                        # self.method() calls
                        if obj_name == 'self':
                            external.append((f"self.{method_name}", node.lineno, "method"))

                    self.generic_visit(node)
                    return

                self.generic_visit(node)

        CallVisitor().visit(func_node)
        return external
