"""R17: All state has explicit reset value.

Every state variable assigned in an @update_ff else branch must also
appear in the corresponding 'if s.reset:' branch so that the variable
has a defined value after reset.
"""

import ast
from typing import List, Set

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_reset_branches,
    classify_prefix,
    is_suppressed,
)


class R17ExplicitReset(BaseRule):
    """R17: All state has explicit reset value."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Track which state variables appear in any reset branch across all @update_ff
        all_reset_vars: Set[str] = set()
        # Track per-function violations for else-branch vars missing reset
        for func_node in comp.update_ff_funcs:
            reset_vars, else_vars = extract_reset_branches(func_node)
            all_reset_vars.update(reset_vars)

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
                                f"State variable 's.{var}' is assigned in @update_ff "
                                f"({func_node.name}) else branch but has no reset value "
                                f"in 'if s.reset:' branch. Every state variable must be "
                                f"explicitly reset."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        )
                    )

        # Also check: every "state" prefix variable in comp.variables should appear
        # in at least one @update_ff reset branch
        for var_name, var_info in comp.variables.items():
            if var_info.prefix in ("state", "other") and var_name not in all_reset_vars:
                line = var_info.line
                if is_suppressed(source_lines, line, "R17"):
                    continue
                # If this is a public variable with an R_VAR waiver, skip it —
                # the missing prefix has been acknowledged.
                if var_info.prefix == "other" and is_suppressed(source_lines, line, "R_VAR"):
                    continue
                violations.append(
                    Violation(
                        rule="R17",
                        severity="error",
                        message=(
                            f"State variable 's.{var_name}' is declared but never "
                            f"assigned a reset value in any @update_ff 'if s.reset:' "
                            f"branch. Every state variable must be explicitly reset."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    )
                )

        return violations
