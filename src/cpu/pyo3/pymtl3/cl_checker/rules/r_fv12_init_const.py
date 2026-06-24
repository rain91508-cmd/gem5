"""R_FV12: Construct initial values must be constant expressions (fv-strict).

Every variable declared in construct() must have an initial value that is:
- A literal constant (int, bool, None, str, float)
- A cfg_ parameter reference
- A class constant reference (s.INVALID, s.MAX_ENTRIES, etc. — anything
  that is not a pending_/next_/state_ variable)
- A call to a function marked with "# cl_check: const_func" on the line above
- A fixed-size list/tuple/expression of the above

NOT allowed:
- Method/function calls (unless marked with # cl_check: const_func)
- References to mutable tracked variables (s._pending_*, s._next_*, s._state_*)

fv-strict: this rule cannot be waived with # cl_check: allow.

Const function purity: functions marked with "# cl_check: const_func" must be
pure — no writes to s.*, no interface calls, and must contain a return statement.
"""

import ast
from typing import List, Set

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_valid_initializer,
    extract_all_writes_recursive,
    extract_calls_on_s,
)
from . import Rule


class RFV12InitConst(Rule):
    """fv-strict: construct initial values must be constant expressions."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Collect cfg_ parameter names from construct()
        cfg_params: Set[str] = set()
        construct_func = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                for arg in item.args.args[1:]:
                    cfg_params.add(arg.arg)
                construct_func = item
                break

        if not construct_func:
            return violations

        # Collect const functions (those preceded by "# cl_check: const_func")
        const_funcs: Set[str] = set()
        const_func_nodes: List[ast.FunctionDef] = []
        for stmt in construct_func.body:
            if isinstance(stmt, ast.FunctionDef):
                # Check if line before the def has "# cl_check: const_func"
                check_line = stmt.lineno - 2  # 1-based, so -2 = line before def
                is_const = False
                if 0 <= check_line < len(source_lines):
                    line_text = source_lines[check_line]
                    if "# cl_check: const_func" in line_text:
                        is_const = True
                if is_const:
                    const_funcs.add(stmt.name)
                    const_func_nodes.append(stmt)

        # Verify each const function is pure
        ifc_names = set(comp.callee_ifcs.keys()) | set(comp.caller_ifcs.keys())
        for func_node in const_func_nodes:
            # Check 1: no writes to s.* (recursive through helpers)
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            if writes:
                targets = ", ".join(name for name, _, _ in writes[:3])
                violations.append(Violation(
                    rule="R_FV12",
                    severity="error",
                    message=(
                        f"Const function '{func_node.name}' writes to s.{targets} "
                        f"(line {func_node.lineno}). Const functions must be pure — "
                        f"no writes to component state. This cannot be waived."
                    ),
                    file=comp.file,
                    line=func_node.lineno,
                    col=0,
                ))
                continue

            # Check 2: no interface calls
            calls = extract_calls_on_s(func_node)
            for port_name, full_str, call_line in calls:
                if port_name in ifc_names:
                    violations.append(Violation(
                        rule="R_FV12",
                        severity="error",
                        message=(
                            f"Const function '{func_node.name}' calls interface "
                            f"s.{port_name} at line {call_line}. Const functions "
                            f"must be pure — no interface calls. This cannot be waived."
                        ),
                        file=comp.file,
                        line=call_line,
                        col=0,
                    ))
                    break

            # Check 3: must have a return statement
            has_return = any(isinstance(n, ast.Return) for n in ast.walk(func_node))
            if not has_return:
                violations.append(Violation(
                    rule="R_FV12",
                    severity="error",
                    message=(
                        f"Const function '{func_node.name}' at line {func_node.lineno} "
                        f"has no return statement. Const factory functions must "
                        f"return a value. This cannot be waived."
                    ),
                    file=comp.file,
                    line=func_node.lineno,
                    col=0,
                ))

        # Scan each statement in construct body for s.XXX = ...
        for stmt in construct_func.body:
            if not isinstance(stmt, ast.Assign):
                continue
            for target in stmt.targets:
                attr_name = _get_s_attr_name(target)
                if attr_name is None:
                    continue
                # Check if this is a tracked variable (has VarInfo)
                if attr_name not in comp.variables:
                    continue
                var_info = comp.variables[attr_name]
                # Only check state, next, pending, other — skip cfg_
                if var_info.prefix == "cfg":
                    continue
                # Check the RHS
                rhs = stmt.value
                if not is_valid_initializer(rhs, cfg_params, const_funcs):
                    violations.append(Violation(
                        rule="R_FV12",
                        severity="error",
                        message=(
                            f"Variable 's.{attr_name}' initial value at line "
                            f"{stmt.lineno} is not a constant expression. "
                            f"Allowed: literals (0, None, False), cfg_ params, "
                            f"method calls with '# cl_check: const_func' annotation at previous line of method declaration, class constants "
                            f"(s.INVALID), cfg aliases (s._cfg_*), "
                            f"and [val] * N (flat/2D). "
                            f"Use [[val]*col]*row for 2D arrays. "
                            f"No comprehensions, range(), list(), or mutable vars. "
                            f"This cannot be waived."
                        ),
                        file=comp.file,
                        line=stmt.lineno,
                        col=0,
                    ))

        return violations


def _get_s_attr_name(node: ast.AST) -> str:
    """Get the attribute name from s.XXX."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "s":
        return node.attr
    return None