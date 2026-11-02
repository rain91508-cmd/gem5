"""R17: Variables declared in construct must be reset in @update_ff 'if s.reset:'.

All state_*, next_*, and pending_* variables declared in construct must appear
in an @update_ff 'if s.reset:' branch with a value that exactly matches their
construct initial value.

Also: any variable written in an @update_ff else branch must also be written
in the corresponding reset branch (no uninitialized after reset state).
"""

import ast
from typing import Dict, List, Set, Tuple

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    VarInfo,
    extract_reset_branches,
    extract_reset_writes_values,
    classify_prefix,
    ast_literal_equal,
    is_suppressed,
)


class R17ExplicitReset(BaseRule):
    """R17: All variables must be reset with exact initial value match.

    The reset value is compared structurally against the construct initial
    value (see ast_literal_equal), so two copies of the same expression —
    including ListComps such as `[_ITLBEntry() for _ in range(N)]` — match
    even though they carry different line numbers.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Track which variables appear in reset branches across all @update_ff
        all_reset_vars: Set[str] = set()

        # Track reset values for each variable (name -> (line, rhs_node))
        reset_values: Dict[str, Tuple[int, ast.expr]] = {}

        for func_node in comp.update_ff_funcs:
            reset_vars, else_vars = extract_reset_branches(func_node)
            all_reset_vars.update(reset_vars)

            # Check 1: variables written in else but missing in reset
            for var in else_vars:
                if var not in reset_vars:
                    line = func_node.lineno
                    if is_suppressed(source_lines, line, "R17"):
                        continue
                    violations.append(
                        Violation(
                            rule="R17",
                            severity="error",
                            message=(
                                f"Variable 's.{var}' is assigned in @update_ff "
                                f"({func_node.name}) else branch but has no reset value "
                                f"in 'if s.reset:' branch. Every variable must be "
                                f"explicitly reset."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

            # Collect reset values for value-matching check
            for var_name, line, rhs_node in extract_reset_writes_values(func_node):
                if var_name not in reset_values:
                    reset_values[var_name] = (line, rhs_node)

        # Check 2: every state_/next_/pending_ variable must appear in SOME reset branch
        # and its reset value must match the construct initial value
        for var_name, var_info in comp.variables.items():
            # Only check state, next, pending — skip cfg and other
            if var_info.prefix not in ("state", "next", "pending"):
                continue

            line = var_info.line

            # Check presence in reset
            if var_name not in all_reset_vars:
                if is_suppressed(source_lines, line, "R17"):
                    continue
                violations.append(
                    Violation(
                        rule="R17",
                        severity="error",
                        message=(
                            f"Variable 's.{var_name}' is declared in construct but never "
                            f"assigned a reset value in any @update_ff 'if s.reset:' "
                            f"branch. Every variable must be explicitly reset."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    )
                )
                continue  # Skip value check if missing entirely

            # Check value match with construct initial value
            if var_name in reset_values:
                reset_line, reset_rhs = reset_values[var_name]
                init_node = var_info.init_node

                if init_node is not None and not ast_literal_equal(reset_rhs, init_node):
                    if is_suppressed(source_lines, reset_line, "R17"):
                        continue
                    violations.append(
                        Violation(
                            rule="R17",
                            severity="error",
                            message=(
                                f"Variable 's.{var_name}' has reset value at line "
                                f"{reset_line} that differs from its construct initial "
                                f"value. Reset value must exactly match the initial "
                                f"value declared in construct."
                            ),
                            file=comp.file,
                            line=reset_line,
                            col=0,
                        )
                    )

        return violations