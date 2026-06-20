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
        # 1. It appears on the RHS of a //= statement (connected to a parent port)
        # 2. It appears in a connect() or connect_extra() call
        # 3. It is assigned to a parent-level attribute (export pattern)
        exposed = self._build_exposure_map(comp.construct_body)

        # For each sub-component, check its interfaces
        if not comp.sub_components:
            return violations
        
        for sub_attr, sub_class_name in sorted(comp.sub_components.items()):
            sub_ifcs = self._extract_sub_component_interfaces(
                comp.file, sub_class_name
            )
            if sub_ifcs is None:
                continue  # Could not resolve sub-component class

            # Find the line where this sub-component is instantiated
            sub_inst_line = self._find_sub_component_line(comp, sub_attr)

            for port_name, port_line in sub_ifcs:
                if port_name not in exposed:
                    # Check suppression at sub-component instantiation site
                    if is_suppressed(source_lines, sub_inst_line, "R30"):
                        continue
                    violations.append(Violation(
                        rule="R30",
                        severity="warning",
                        file=comp.file,
                        line=sub_inst_line,
                        col=0,
                        message=(
                            f"Sub-component '{sub_attr}' ({sub_class_name}) "
                            f"interface '{port_name}' is not exposed at parent level. "
                            f"Connect it via //= or export it. "
                            f"Add '# cl_check: allow R30' at instantiation to suppress."
                        ),
                    ))

        return violations

    def _find_sub_component_line(self, comp: ComponentInfo, sub_attr: str) -> int:
        """Find the line number where a sub-component is instantiated.
        
        Returns the START line of the statement (where suppression comment would be).
        """
        for stmt in comp.construct_body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    attr = self._get_target_attr_name(target)
                    if attr == sub_attr:
                        return stmt.lineno
        return 1  # Default to line 1 if not found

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

            # Pattern 4: Standalone //= statement: s.parent_ifc //= s.sub_attr.sub_ifc
            if isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.op, ast.FloorDiv):  # //= is FloorDiv in AST
                    # Left side: s.parent_ifc
                    if isinstance(stmt.target, ast.Attribute):
                        if isinstance(stmt.target.value, ast.Name) and stmt.target.value.id == "s":
                            parent_ifc = stmt.target.attr
                            exposed[parent_ifc] = ("//=", stmt.lineno)
                    # Right side: s.sub_attr.sub_ifc — extract the terminal attribute
                    rhs_attr = self._get_terminal_attr(stmt.value)
                    if rhs_attr:
                        exposed[rhs_attr] = ("//=", stmt.lineno)

        return exposed

    def _extract_sub_component_interfaces(
        self, parent_filepath: str, class_name: str
    ) -> Optional[List[Tuple[str, int]]]:
        """Extract CalleeIfcCL/CallerIfcCL interface names from a sub-component class.

        Searches in the parent file first, then in the same directory and sys.path.
        Resolves simple aliases (e.g., Foo = FooCL) to the actual class definition.
        Returns: [(port_name, line_no), ...] or None if class not found.
        """
        interfaces: List[Tuple[str, int]] = []
        sub_class: Optional[ast.ClassDef] = None

        # Resolve aliases: if class_name maps to another class via X = Y, follow it
        seen_aliases: Set[str] = set()

        def _resolve_alias(name: str, tree: ast.Module) -> Optional[str]:
            """Resolve a simple alias like Foo = FooCL to FooCL."""
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                        if node.targets[0].id == name:
                            if isinstance(node.value, ast.Name):
                                return node.value.id
            return None

        def _find_class_def(search_name: str, tree: ast.Module) -> Optional[ast.ClassDef]:
            """Find a ClassDef node by name, resolving aliases if needed."""
            visited = set()
            current = search_name
            while current not in visited:
                visited.add(current)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef) and node.name == current:
                        return node
                # Not found as ClassDef — try alias resolution
                resolved = _resolve_alias(current, tree)
                if resolved is None or resolved == current:
                    break
                current = resolved
            return None

        # First, check the parent file itself for the sub-component class
        try:
            source = Path(parent_filepath).read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=parent_filepath)
            sub_class = _find_class_def(class_name, tree)
        except (OSError, IOError, SyntaxError):
            pass

        # If not found in parent file, search other directories
        if sub_class is None:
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

                    sub_class = _find_class_def(class_name, tree)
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
                                        # Only CalleeIfcCL ports need parent-level exposure.
                                        # CallerIfcCL ports are callers (initiate calls) and
                                        # may be internal forwarding ports (e.g., ckpt_alloc
                                        # inside RASCL). They don't receive external calls.
                                        if func_name == "CalleeIfcCL":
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

    def _get_target_attr_name(self, node: ast.AST) -> str:
        """Get the attribute name from an assignment target."""
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "s":
                return node.attr
        return ""

    def _get_terminal_attr(self, node: ast.AST) -> str:
        """Get the terminal (innermost) attribute name from a nested attribute chain.
        
        E.g., s.sm.peek_front -> 'peek_front', s.foo -> 'foo'.
        """
        if isinstance(node, ast.Attribute):
            return node.attr
        return None

    def _build_connected_sub_ifcs(self, construct_body: List[ast.stmt]) -> Set[str]:
        """Build a set of sub-component interface names that are explicitly connected.
        
        These are interfaces that appear on the RHS of //= or connect() statements.
        Only these interfaces need exposure at parent level.
        
        Returns: {sub_component_interface_name, ...}
        """
        connected: Set[str] = set()

        for stmt in construct_body:
            # Pattern 1: Standalone //=: s.parent_ifc //= s.sub_attr.sub_ifc
            if isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.op, ast.FloorDiv):
                    rhs_attr = self._get_terminal_attr(stmt.value)
                    if rhs_attr:
                        connected.add(rhs_attr)

            # Pattern 2: connect() / connect_extra() calls
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                func_name = self._get_call_name(call.func)
                if func_name in ("connect", "connect_extra"):
                    # Check args for s.sub.ifc patterns
                    for arg in call.args:
                        arg_src = ast.unparse(arg) if hasattr(ast, "unparse") else ""
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            # String with //=: e.g., "s.port //= s.sub.ifc"
                            import re
                            for m in re.finditer(r"s\.\w+\.(\w+)", arg.value):
                                connected.add(m.group(1))
                        else:
                            # Direct: s.sub.ifc or s.port //= s.sub.ifc
                            if isinstance(arg, ast.AugAssign) and isinstance(arg.op, ast.FloorDiv):
                                rhs_attr = self._get_terminal_attr(arg.value)
                                if rhs_attr:
                                    connected.add(rhs_attr)
                            else:
                                rhs_attr = self._get_terminal_attr(arg)
                                if rhs_attr:
                                    connected.add(rhs_attr)

        return connected
