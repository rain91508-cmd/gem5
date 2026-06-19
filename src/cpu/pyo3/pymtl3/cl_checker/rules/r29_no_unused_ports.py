"""R29: No unused CallerIfcCL/CalleeIfcCL ports."""

import ast
import re
from pathlib import Path
from typing import List, Set

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_calls_on_s,
    is_suppressed,
    _get_s_attr_name,
)


def _is_exported(source_lines: List[str], line_no: int) -> bool:
    """Check if an interface is marked as exported for external connection.
    
    Looks for '# @export' or '# exported' comment on the same line or next line.
    """
    if line_no < 1 or line_no > len(source_lines):
        return False
    
    # Check same line
    line_text = source_lines[line_no - 1]
    if re.search(r'#\s*@export|#\s*exported', line_text):
        return True
    
    # Check next line (for multi-line declarations)
    if line_no < len(source_lines):
        next_line = source_lines[line_no]
        if re.search(r'#\s*@export|#\s*exported', next_line):
            return True
    
    return False


def _is_component_instantiated_in_file(filepath: str, class_name: str) -> bool:
    """Check if a component class is instantiated anywhere in the same file.
    
    Returns True if any other component in the file has this class as a sub-component.
    """
    try:
        source = Path(filepath).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=filepath)
    except (OSError, SyntaxError):
        return False
    
    # Search for instantiations: s.attr = ClassName(...)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute):
                    # Check if RHS is a Call with the class name
                    if isinstance(node.value, ast.Call):
                        func_name = ""
                        if isinstance(node.value.func, ast.Name):
                            func_name = node.value.func.id
                        elif isinstance(node.value.func, ast.Attribute):
                            func_name = node.value.func.attr
                        
                        if func_name == class_name:
                            return True
    
    return False


class R29NoUnusedPorts(BaseRule):
    """R29: No unused CallerIfcCL/CalleeIfcCL ports.

    Unused interface ports add clutter and may indicate missing
    connections or dead code. They should be removed or documented
    with a suppression comment or @export annotation.
    
    Exception: Interfaces marked with '# @export' or '# exported' are
    intentionally exposed for external connection (e.g., top-level
    component interfaces wired by parent components).
    
    Auto-waiver: For standalone components (not instantiated in the same file),
    CalleeIfcCL interfaces are auto-waived as they're meant for external connection.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Check if this component is instantiated anywhere in the same file
        is_standalone = not _is_component_instantiated_in_file(comp.file, comp.name)

        # Check CallerIfcCL: not called and not connected
        for port_name, caller in comp.caller_ifcs.items():
            if not caller.is_called and not caller.is_connected:
                line = caller.line
                if is_suppressed(source_lines, line, "R29"):
                    continue
                # Skip if marked as exported
                if _is_exported(source_lines, line):
                    continue

                violations.append(Violation(
                    rule="R29",
                    severity="warning",
                    message=(
                        f"CallerIfcCL 's.{port_name}' is declared but never "
                        f"called or connected. Unused interface ports should "
                        f"be removed or documented. Add '# @export' if this "
                        f"is intentionally exposed for external connection."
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
                # Skip if marked as exported
                if _is_exported(source_lines, line):
                    continue
                # Auto-waive for standalone components (not instantiated in file)
                if is_standalone:
                    continue

                violations.append(Violation(
                    rule="R29",
                    severity="warning",
                    message=(
                        f"CalleeIfcCL 's.{port_name}' is declared but never "
                        f"referenced outside its declaration. Unused interface "
                        f"ports should be removed or documented. Add '# @export' "
                        f"if this is intentionally exposed for external connection."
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
