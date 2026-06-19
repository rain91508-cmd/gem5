"""R_VAR: Variables must have pending_/next_/state_ prefix."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    classify_prefix,
    is_suppressed,
)


class RVarPrefix(BaseRule):
    """R_VAR: Variables must have a recognized prefix (pending_/next_/state_).

    The prefix convention encodes the variable's role in the CL model:
    - pending_*: Written by CalleeIfcCL methods, consumed by @update_ff
    - next_*: Written by @update_once, consumed by @update_ff
    - state_*: Written only by @update_ff
    Variables without a recognized prefix should be renamed.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Build usage map: for each variable, track which contexts write to it
        usage_map = self._build_usage_map(comp)

        for var_name, var_info in comp.variables.items():
            if var_info.prefix != "other":
                continue

            line = var_info.line
            if is_suppressed(source_lines, line, "R_VAR"):
                continue

            # Determine suggested prefix based on usage
            usage = usage_map.get(var_name, set())
            suggested_prefix = self._suggest_prefix(usage)
            base_name = var_info.base_name

            # Build usage description
            usage_desc = ", ".join(sorted(usage)) if usage else "unknown"

            violations.append(Violation(
                rule="R_VAR",
                severity="error",
                message=(
                    f"Variable 's.{var_name}' lacks a recognized prefix "
                    f"(pending_/next_/state_). Based on usage ({usage_desc}), "
                    f"suggest renaming to 's._{suggested_prefix}_{base_name}'. "
                    f"Add '# cl_check: allow' to suppress if the naming is "
                    f"intentional."
                ),
                file=comp.file,
                line=line,
                col=0,
            ))

        return violations

    def _build_usage_map(self, comp: ComponentInfo) -> dict:
        """Build a map of variable name -> set of usage contexts.

        Contexts: "update_ff", "update_once", "callee_method"
        """
        usage_map = {}

        # @update_ff writes
        for func_node in comp.update_ff_funcs:
            for write in extract_writes(func_node):
                if write.name not in usage_map:
                    usage_map[write.name] = set()
                usage_map[write.name].add("update_ff")

        # @update_once writes
        for func_node in comp.update_once_funcs:
            for write in extract_writes(func_node):
                if write.name not in usage_map:
                    usage_map[write.name] = set()
                usage_map[write.name].add("update_once")

        # CalleeIfcCL method writes
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                for write in extract_writes(func_node):
                    if write.name not in usage_map:
                        usage_map[write.name] = set()
                    usage_map[write.name].add("callee_method")

        return usage_map

    def _suggest_prefix(self, usage: set) -> str:
        """Suggest a prefix based on usage contexts."""
        if "callee_method" in usage:
            return "pending"
        if "update_once" in usage:
            return "next"
        if "update_ff" in usage:
            return "state"
        return "state"
