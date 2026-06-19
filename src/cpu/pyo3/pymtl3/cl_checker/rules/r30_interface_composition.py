"""R30: Sub-component interfaces must be exposed at parent level.

Each CalleeIfcCL/CallerIfcCL on a sub-component should be either:
1. Connected to a parent-level interface (interface composition via //=), OR
2. Exported as a top-level interface of the parent component

This ensures proper interface hierarchy and prevents orphaned/unused sub-component interfaces.
"""

import ast
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from ..violations import Violation
from ..ast_utils import ComponentInfo, is_suppressed
from . import Rule


class R30InterfaceComposition(Rule):
    """Sub-component interfaces should be exposed at parent level."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build interface exposure map from parent construct body
        # An interface is "exposed" if:
        # 1. It appears in a connect() or connect_extra() call with //= syntax
        # 2. It is assigned to a parent-level attribute (export pattern)
        exposed = self._build_exposure_map(comp.construct_body)

        # For each sub-component, check its interfaces
        for sub_attr, sub_class_name in sorted(comp.sub_components.items()):
            sub_ifcs = self._extract_sub_component_interfaces(
                comp.file, sub_class_name
            )
            if sub_ifcs is None:
                continue  # Could not resolve sub-component class

            for port_name, port_line in sub_ifcs:
                if port_name not in exposed:
                    if is_suppressed(source_lines, port_line, "R30"):
                        continue
                    violations.append(Violation(
                        rule="R30",
                        severity="warning",
                        file=comp.file,
                        line=port_line,
                        col=0,
                        message=(
                            f"Sub-component '{sub_attr}' ({sub_class_name}) "
                            f"interface '{port_name}' is not exposed at parent level. "
                            f"Connect it via //= or export it."
                        ),
                    ))

        return violations

    def _build_exposure_map(
        self, construct_body: List[ast.stmt]
    ) -> Dict[str, Tuple[str, int]]:
        """Build a map of interface names that are exposed at parent level.

        Returns: {interface_name: (pattern, line_no)}
        """
        exposed: Dict[str, Tuple[str, int]] = {}

        for stmt in construct_body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                func_name = self._get_call_name(call.func)

                # Pattern 1: connect() calls with //= syntax
                if func_name in ("connect", "connect_extra"):
                    source = ast.unparse(call) if hasattr(ast, "unparse") else ""
                    
                    # Pattern 1a: //= syntax in connect arguments
                    for arg in call.args:
                        arg_src = ast.unparse(arg) if hasattr(ast, "unparse") else ""
                        # Find s.parent_ifc //= s.sub_attr.ifc patterns
                        matches = re.findall(
                            r"s\.(\w+)\s*//=\s*s\.\w+\.(\w+)",
                            arg_src
                        )
                        for parent_ifc, sub_ifc in matches:
                            exposed[parent_ifc] = ("//=", stmt.lineno)
                    
                    # Pattern 1b: connect(s.parent_ifc, s.sub_attr.sub_ifc)
                    # or connect(s.sub_attr.sub_ifc, s.parent_ifc)
                    if len(call.args) >= 2:
                        arg1_src = ast.unparse(call.args[0]) if hasattr(ast, "unparse") else ""
                        arg2_src = ast.unparse(call.args[1]) if hasattr(ast, "unparse") else ""
                        
                        # Check both argument orders
                        for src1, src2 in [(arg1_src, arg2_src), (arg2_src, arg1_src)]:
                            # s.parent_ifc and s.sub.attr pattern
                            m1 = re.match(r"s\.(\w+)$", src1)  # s.parent_ifc
                            m2 = re.match(r"s\.(\w+)\.(\w+)$", src2)  # s.sub.attr
                            if m1 and m2:
                                parent_ifc = m1.group(1)
                                sub_attr, sub_ifc = m2.group(1), m2.group(2)
                                exposed[parent_ifc] = ("connect", stmt.lineno)
                                exposed[sub_ifc] = ("connect", stmt.lineno)

                # Pattern 2: s.parent_ifc = s.sub_attr.ifc (direct export)
                if func_name == "connect":
                    for keyword in call.keywords:
                        if keyword.arg:
                            val_src = ast.unparse(keyword.value) if hasattr(ast, "unparse") else ""
                            m = re.search(r"s\.(\w+)\.(\w+)", val_src)
                            if m:
                                parent_ifc = keyword.arg
                                sub_attr, sub_ifc = m.group(1), m.group(2)
                                exposed[parent_ifc] = ("export", stmt.lineno)

            # Pattern 3: Direct assignment s.parent_ifc = s.sub_attr.ifc
            # (outside connect calls)
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Attribute):
                        if isinstance(target.value, ast.Name) and target.value.id == "s":
                            parent_ifc = target.attr
                            if isinstance(stmt.value, ast.Attribute):
                                if isinstance(stmt.value.value, ast.Name) and stmt.value.value.id == "s":
                                    # s.parent = s.sub.ifc
                                    exposed[parent_ifc] = ("assign", stmt.lineno)

        return exposed

    def _extract_sub_component_interfaces(
        self, parent_filepath: str, class_name: str
    ) -> Optional[List[Tuple[str, int]]]:
        """Extract CalleeIfcCL/CallerIfcCL interface names from a sub-component class.

        Searches in the same directory as parent_filepath and sys.path.
        Returns: [(port_name, line_no), ...] or None if class not found.
        """
        interfaces: List[Tuple[str, int]] = []
        sub_class: Optional[ast.ClassDef] = None

        # Try to find the sub-component class:
        # 1. Same directory as parent file (most common for gem5-style code)
        # 2. Parent's parent directory (for o3/ sub-components)
        # 3. sys.path directories (for installed packages)
        parent_dir = Path(parent_filepath).parent
        search_dirs = [parent_dir, parent_dir.parent] + [
            Path(p) for p in sys.path if Path(p).exists()
        ]

        for search_dir in search_dirs:
            if not search_dir.exists():
                continue
            try:
                candidates = list(search_dir.glob("*.py"))
            except (OSError, IOError):
                continue

            for candidate in candidates:
                try:
                    source = candidate.read_text(encoding="utf-8", errors="ignore")
                except (OSError, IOError):
                    continue
                try:
                    tree = ast.parse(source, filename=str(candidate))
                except SyntaxError:
                    continue

                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef) and node.name == class_name:
                        if node.lineno > 0:
                            sub_class = node
                            break
                if sub_class:
                    break
            if sub_class:
                break

        if sub_class is None:
            return None

        # Find the construct method
        for item in sub_class.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                for stmt in item.body:
                    # s.port_name = CalleeIfcCL(...) or s.port_name = CallerIfcCL(...)
                    if isinstance(stmt, ast.Assign):
                        for target in stmt.targets:
                            if isinstance(target, ast.Attribute):
                                if isinstance(target.value, ast.Name) and target.value.id == "s":
                                    port_name = target.attr
                                    if isinstance(stmt.value, ast.Call):
                                        func_name = self._get_call_name(stmt.value.func)
                                        if func_name in ("CalleeIfcCL", "CallerIfcCL"):
                                            interfaces.append((port_name, stmt.lineno))
                    # Handle: s.port_name //= SubCompIfc(...)
                    elif isinstance(stmt, ast.AugAssign):
                        if isinstance(stmt.value, ast.Call):
                            func_name = self._get_call_name(stmt.value.func)
                            if func_name.endswith("Ifc"):
                                if isinstance(stmt.target, ast.Attribute):
                                    if isinstance(stmt.target.value, ast.Name) and stmt.target.value.id == "s":
                                        interfaces.append((stmt.target.attr, stmt.lineno))

        return interfaces

    def _get_call_name(self, node: ast.AST) -> str:
        """Get the function name from a Call or Attribute node."""
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            return node.attr
        return ""
