"""R15: No state mutation outside @update_ff.

State variables (prefix 'state_') must only be written inside @update_ff
blocks.  Variables with unrecognized prefix ('other') are handled by
R_VAR — once renamed to pending_/next_/state_, R15 naturally applies.
Pending_ and next_ writes are allowed in their respective contexts
(callee methods and @update_once).

This rule tracks writes through helper function calls recursively.
"""

import ast
import re
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_all_writes_recursive,
    classify_prefix,
    is_suppressed,
)


class R15NoStateOutsideFF(BaseRule):
    """R15: No state mutation outside @update_ff."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # --- @update_once functions ---
        for func_node in comp.update_once_funcs:
            self._check_func(comp, source_lines, func_node, "@update_once", violations)

        # --- @update functions ---
        for func_node in comp.update_funcs:
            self._check_func(comp, source_lines, func_node, "@update", violations)

        # --- CalleeIfcCL method bodies ---
        for func_name, (func_node, callee_port) in comp.local_methods.items():
            # Only check methods that belong to a CalleeIfcCL (callee_port != "")
            if callee_port != "":
                self._check_func(
                    comp, source_lines, func_node, "CalleeIfcCL method", violations
                )

        return violations

    def _check_func(
        self,
        comp: ComponentInfo,
        source_lines: List[str],
        func_node: ast.FunctionDef,
        context: str,
        violations: List[Violation],
    ):
        # Block-level waiver: a `# cl_check: allow R15` comment on the
        # decorator line (e.g. `@update_once  # cl_check: allow R15`) or on
        # the line immediately above the decorator suppresses ALL R15
        # violations within this function.  This is the recommended way to
        # waive an entire @update_once block that intentionally writes
        # state_* for same-tick visibility (a documented CL model exception
        # — see project_memory.md: "@update_ff writes are NOT visible in the
        # same tick").
        block_suppressed = _is_block_suppressed(source_lines, func_node, "R15")

        # Recursively extract writes through helper function calls
        writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
        for var_name, line, _ in writes:
            base_name = var_name.lstrip("_")
            prefix = classify_prefix(base_name)
            if prefix == "state":
                if block_suppressed or is_suppressed(source_lines, line, "R15"):
                    continue
                violations.append(
                    Violation(
                        rule="R15",
                        severity="error",
                        message=(
                            f"State variable 's.{var_name}' is written in {context} "
                            f"({func_node.name}, line {line}). Persistent state must "
                            f"only be modified in @update_ff. If this is intentional, "
                            f"add '# cl_check: allow' comment."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    )
                    )


def _is_block_suppressed(source_lines: List[str], func_node: ast.FunctionDef,
                         rule: str) -> bool:
    """Check if a function has a block-level waiver for `rule`.

    A block-level waiver is a `# cl_check: allow` (or `# cl_check: allow=RULE`)
    comment placed on:
      - the @update_once / @update_ff / @update decorator line itself,
      - the def line itself, or
      - any comment line in the contiguous comment block immediately above
        the first decorator (scans backwards through consecutive comment lines).
    """
    if not source_lines or func_node is None:
        return False
    # func_node.lineno points at the `def` line (1-based).  The decorator(s)
    # are on the lines above.  Walk backwards from the def line.
    def_line = func_node.lineno  # 1-based
    # Check the def line itself (in case of inline waiver)
    if 1 <= def_line <= len(source_lines):
        line_text = source_lines[def_line - 1]
        if "# cl_check: allow" in line_text and _match_rule(line_text, rule):
            return True
    # Walk backwards through decorator lines (lines starting with @) and
    # the contiguous comment block above the first decorator.
    idx = def_line - 2  # 0-based index of line above `def`
    saw_decorator = False
    while idx >= 0:
        stripped = source_lines[idx].strip()
        if stripped.startswith("@"):
            saw_decorator = True
            if "# cl_check: allow" in stripped and _match_rule(stripped, rule):
                return True
            idx -= 1
            continue
        if not saw_decorator:
            # Still below the decorator stack — stop.
            break
        # We're above the first decorator.  Scan backwards through
        # consecutive comment lines (lines whose stripped form starts with #).
        if stripped.startswith("#"):
            if "# cl_check: allow" in stripped and _match_rule(stripped, rule):
                return True
            idx -= 1
            continue
        # Non-comment, non-decorator line — stop scanning.
        break
    return False


def _match_rule(text: str, rule: str) -> bool:
    """Check if a `# cl_check: allow` comment suppresses `rule`."""
    if "# cl_check: allow" not in text:
        return False
    match = re.search(r"# cl_check: allow=([A-Za-z0-9_,]+)", text)
    if match:
        allowed_rules = match.group(1).split(",")
        return rule in allowed_rules
    # General "# cl_check: allow" suppresses all rules
    return True
