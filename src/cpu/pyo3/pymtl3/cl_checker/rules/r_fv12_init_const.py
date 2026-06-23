"""R_FV12: Construct initial values must be constant expressions (fv-strict).

Every variable declared in construct() must have an initial value that is:
- A literal constant (int, bool, None, str, float)
- A cfg_ parameter reference
- A class constant reference (s.INVALID, s.MAX_ENTRIES, etc. — anything
  that is not a pending_/next_/state_ variable)
- A fixed-size list/tuple of the above
- Arithmetic expressions on the above (+, -, <<, *, etc.)

NOT allowed:
- Method/function calls (range(), list(), _make_entry(), etc.)
- References to mutable tracked variables (s._pending_*, s._next_*, s._state_*)

fv-strict: this rule cannot be waived with # cl_check: allow.
"""

import ast
from typing import List, Set

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_valid_initializer,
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
                if not is_valid_initializer(rhs, cfg_params):
                    violations.append(Violation(
                        rule="R_FV12",
                        severity="error",
                        message=(
                            f"Variable 's.{attr_name}' initial value at line "
                            f"{stmt.lineno} is not a constant expression "
                            f"(no method calls, no mutable variable references). "
                            f"fv-strict: construct initial values must be literals, "
                            f"cfg_ params, class constants, or expressions on these. "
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