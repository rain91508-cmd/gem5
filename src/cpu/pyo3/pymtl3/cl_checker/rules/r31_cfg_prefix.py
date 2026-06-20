"""R31: Component parameters and config variables should have _cfg or cfg prefix.

Component constructor parameters (arguments passed to construct) should use
the _cfg or cfg prefix to indicate they are configuration parameters.

Variables that are assigned only from parameters (not modified at runtime)
should also use cfg/_cfg prefix, not state/_state prefix.

NOTE: R31 only flags variables that already have a recognized prefix
(pending_, next_, state_, cfg_, _cfg_). If a variable lacks ANY prefix,
R_VAR will flag it instead.

A variable is a config variable ONLY if:
1. Has exactly one assignment in construct() at top-level (not inside if/else/for/while)
2. That assignment's RHS only uses parameters and constants
3. No augmented assignments (+=, -=) anywhere in the component
4. No reassignments in @update_ff or @update_once blocks

Examples:
    def construct(s, _cfg_param1, cfg_param2):  # OK
    def construct(s, param1, param2):           # R31 violation
    
    s._cfg_ftq_entries = cfg_ftq_entries        # OK
    s._state_ftq_entries = ftq_entries          # R31 violation (should be _cfg)
    
    s._state_ftq_count = [0] * max_threads      # OK (has += later, so NOT cfg)
    s._pu_type = [""] * max_pending_updates      # No R31 (R_VAR will flag it)
"""

import ast
from typing import List, Set, Tuple

from ..violations import Violation
from ..ast_utils import ComponentInfo, is_suppressed, RECOGNIZED_PREFIXES
from . import Rule


class R31CfgPrefix(Rule):
    """Component parameters and config variables should have _cfg or cfg prefix."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        construct_func = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                construct_func = item
                break

        if not construct_func:
            return violations

        # Collect parameters
        params: Set[str] = set()
        for arg in construct_func.args.args[1:]:
            param_name = arg.arg
            params.add(param_name)
            
            has_cfg_prefix = (
                param_name.startswith("_cfg") or 
                param_name.startswith("cfg")
            )
            
            if not has_cfg_prefix:
                line = arg.lineno
                if is_suppressed(source_lines, line, "R31"):
                    continue
                violations.append(Violation(
                    rule="R31",
                    severity="warning",
                    file=comp.file,
                    line=line,
                    col=0,
                    message=(
                        f"Component parameter '{param_name}' lacks 'cfg' or '_cfg' prefix. "
                        f"Use 'cfg_{param_name}' or '_cfg_{param_name}' for configuration parameters."
                    ),
                ))

        # Collect update_ff and update_once function bodies
        update_ff_stmts = []
        update_once_stmts = []
        
        # Use the correct fields from ComponentInfo
        for func_def in comp.update_ff_funcs:
            update_ff_stmts.extend(func_def.body)
        
        for func_def in comp.update_once_funcs:
            update_once_stmts.extend(func_def.body)

        # Find all self assignments in construct
        all_assignments = self._find_all_self_assignments(construct_func)
        
        for var_name, assignments in all_assignments.items():
            # Skip variables with other recognized prefixes
            has_other_prefix = (
                var_name.startswith("_pending") or var_name.startswith("pending") or
                var_name.startswith("_next") or var_name.startswith("next")
            )
            if has_other_prefix:
                continue
            
            has_state_prefix = var_name.startswith("_state") or var_name.startswith("state")
            
            # Check if this is a config variable using stricter logic
            is_config = self._is_config_variable(
                var_name, assignments, params, 
                construct_func, update_ff_stmts, update_once_stmts
            )
            
            if is_config:
                # This should use cfg prefix
                if has_state_prefix:
                    # Find the top-level assignment line
                    top_level_assigns = [a for a in assignments if self._is_top_level_assignment(a, construct_func)]
                    if top_level_assigns:
                        line = top_level_assigns[0][1]  # (value, lineno)
                        if is_suppressed(source_lines, line, "R31"):
                            continue
                        violations.append(Violation(
                            rule="R31",
                            severity="error",
                            file=comp.file,
                            line=line,
                            col=0,
                            message=(
                                f"Variable '{var_name}' uses 'state' prefix but is a config variable. "
                                f"Use 'cfg' prefix instead (e.g., '{var_name.replace('_state', '_cfg')}' or '{var_name.replace('state', 'cfg')}')."
                            ),
                        ))
                elif not (var_name.startswith("_cfg") or var_name.startswith("cfg")):
                    # Skip if R_VAR would flag this variable (no recognized prefix)
                    has_recognized_prefix = any(
                        var_name.startswith(prefix) for prefix in RECOGNIZED_PREFIXES
                    )
                    if not has_recognized_prefix:
                        # R_VAR will flag this variable, so R31 should not
                        continue
                    
                    top_level_assigns = [a for a in assignments if self._is_top_level_assignment(a, construct_func)]
                    if top_level_assigns:
                        line = top_level_assigns[0][1]
                        if is_suppressed(source_lines, line, "R31"):
                            continue
                        violations.append(Violation(
                            rule="R31",
                            severity="warning",
                            file=comp.file,
                            line=line,
                            col=0,
                            message=(
                                f"Variable '{var_name}' is a config variable but lacks 'cfg' or '_cfg' prefix. "
                                f"Use 'cfg_{var_name}' or '_cfg_{var_name}' for configuration variables."
                            ),
                        ))

        return violations

    def _is_config_variable(
        self, 
        var_name: str, 
        assignments: List[Tuple[ast.AST, int]], 
        params: Set[str],
        construct_func: ast.FunctionDef,
        update_ff_stmts: List[ast.stmt],
        update_once_stmts: List[ast.stmt]
    ) -> bool:
        """Check if a variable is a config variable using stricter logic."""
        
        # 1. Check for exactly one top-level assignment
        top_level_assigns = [a for a in assignments if self._is_top_level_assignment(a, construct_func)]
        if len(top_level_assigns) != 1:
            return False
        
        # 2. Check if RHS only uses params or constants
        first_assign_value, _ = top_level_assigns[0]
        if not self._uses_only_params_or_constants(first_assign_value, params):
            return False
        
        # 3. Check for augmented assignments in construct
        if self._has_augmented_assignment(var_name, construct_func):
            return False
        
        # 4. Check for reassignments in update_ff/update_once
        if self._has_reassignment_in_update(var_name, update_ff_stmts, update_once_stmts):
            return False
        
        return True

    def _is_top_level_assignment(self, assignment: Tuple[ast.AST, int], func: ast.FunctionDef) -> bool:
        """Check if an assignment is at top-level (not inside if/else/for/while)."""
        _, line = assignment
        
        # Walk the function body and check if the assignment is nested
        for stmt in func.body:
            if self._contains_line(stmt, line):
                # Check if stmt is a simple Assign (not nested in control flow)
                if isinstance(stmt, ast.Assign) and stmt.lineno == line:
                    return True
                # If it's inside a control flow statement, it's not top-level
                if isinstance(stmt, (ast.If, ast.For, ast.While, ast.With)):
                    return False
        
        return False

    def _contains_line(self, stmt: ast.stmt, line: int) -> bool:
        """Check if a statement or its children contains the given line."""
        if hasattr(stmt, 'lineno') and stmt.lineno == line:
            return True
        for child in ast.iter_child_nodes(stmt):
            if hasattr(child, 'lineno') and child.lineno == line:
                return True
            if isinstance(child, list):
                for item in child:
                    if self._contains_line(item, line):
                        return True
        return False

    def _uses_only_params_or_constants(self, expr: ast.AST, params: Set[str]) -> bool:
        """Check if an expression only references parameters or constants."""
        for node in ast.walk(expr):
            if isinstance(node, ast.Name):
                if node.id not in params:
                    return False
            # Allow constants (Num, Str, Constant, List, etc.)
            # But disallow references to other variables
        return True

    def _has_augmented_assignment(self, var_name: str, func: ast.FunctionDef) -> bool:
        """Check if there are any augmented assignments (+=, -=) to this variable."""
        for stmt in ast.walk(func):
            if isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.target, ast.Attribute):
                    if isinstance(stmt.target.value, ast.Name) and stmt.target.value.id == "s":
                        if stmt.target.attr == var_name:
                            return True
                # Also check for subscript assignments: s.var[idx] += 1
                if isinstance(stmt.target, ast.Subscript):
                    if isinstance(stmt.target.value, ast.Attribute):
                        if isinstance(stmt.target.value.value, ast.Name) and stmt.target.value.value.id == "s":
                            if stmt.target.value.attr == var_name:
                                return True
        return False

    def _has_reassignment_in_update(
        self, 
        var_name: str, 
        update_ff_stmts: List[ast.stmt],
        update_once_stmts: List[ast.stmt]
    ) -> bool:
        """Check if there are reassignments in update_ff or update_once blocks."""
        all_stmts = update_ff_stmts + update_once_stmts
        
        # Use ast.walk to recursively check all nested statements
        for stmt in all_stmts:
            for node in ast.walk(stmt):
                # Check for regular assignments
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Attribute):
                            if isinstance(target.value, ast.Name) and target.value.id == "s":
                                if target.attr == var_name:
                                    # Self-assignment (s.x = s.x) is allowed in reset
                                    if self._is_self_assignment(node):
                                        continue
                                    return True
                        # Check for subscript: s.var[idx] = ...
                        if isinstance(target, ast.Subscript):
                            if isinstance(target.value, ast.Attribute):
                                if isinstance(target.value.value, ast.Name) and target.value.value.id == "s":
                                    if target.value.attr == var_name:
                                        return True
        
                # Check for augmented assignments
                if isinstance(node, ast.AugAssign):
                    if isinstance(node.target, ast.Attribute):
                        if isinstance(node.target.value, ast.Name) and node.target.value.id == "s":
                            if node.target.attr == var_name:
                                return True
                    if isinstance(node.target, ast.Subscript):
                        if isinstance(node.target.value, ast.Attribute):
                            if isinstance(node.target.value.value, ast.Name) and node.target.value.value.id == "s":
                                if node.target.value.attr == var_name:
                                    return True
        
        return False

    def _is_self_assignment(self, stmt: ast.Assign) -> bool:
        """Check if an assignment is a self-assignment (s.x = s.x)."""
        if len(stmt.targets) != 1:
            return False
        target = stmt.targets[0]
        value = stmt.value
        
        # Check if target and value are the same attribute
        if isinstance(target, ast.Attribute) and isinstance(value, ast.Attribute):
            if isinstance(target.value, ast.Name) and isinstance(value.value, ast.Name):
                if target.value.id == value.value.id == "s":
                    if target.attr == value.attr:
                        return True
        
        return False

    def _find_all_self_assignments(self, func: ast.FunctionDef) -> dict:
        """Find ALL s.var = value assignments in the function."""
        assignments = {}
        
        for stmt in ast.walk(func):
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                        if target.value.id == "s":
                            var_name = target.attr
                            if var_name not in assignments:
                                assignments[var_name] = []
                            assignments[var_name].append((stmt.value, stmt.lineno))
            elif isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.target, ast.Attribute) and isinstance(stmt.target.value, ast.Name):
                    if stmt.target.value.id == "s":
                        var_name = stmt.target.attr
                        if var_name not in assignments:
                            assignments[var_name] = []
                        assignments[var_name].append((stmt.value, stmt.lineno))
        
        return assignments