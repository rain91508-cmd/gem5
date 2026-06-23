"""R_VAR: Variables must have pending_/next_/state_ prefix."""

import ast
from typing import List, Set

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
    - cfg_*/_cfg_*: Configuration values (assigned from params, never modified)

    Variables without a recognized prefix should be renamed.
    If a variable is assigned only from parameters and never modified,
    it could be a config variable with cfg_/_cfg_ prefix instead.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Build usage map: for each variable, track which contexts write to it
        usage_map = self._build_usage_map(comp)

        # Collect parameters for config check
        params = self._collect_params(comp)

        for var_name, var_info in comp.variables.items():
            if var_info.prefix != "other":
                # Check for prefix/usage mismatch on already-prefixed variables
                mismatch = self._check_prefix_usage_mismatch(
                    var_name, var_info, usage_map)
                if mismatch:
                    line = var_info.line
                    if not is_suppressed(source_lines, line, "R_VAR"):
                        violations.append(Violation(
                            rule="R_VAR",
                            severity="error",
                            message=mismatch,
                            file=comp.file,
                            line=line,
                            col=0,
                        ))
                continue

            line = var_info.line
            if is_suppressed(source_lines, line, "R_VAR"):
                continue

            # Determine suggested prefix based on usage
            usage = usage_map.get(var_name, set())
            suggested_prefix = self._suggest_prefix(usage)
            base_name = var_info.base_name

            # Check if this could be a config variable
            is_likely_cfg = self._is_likely_config(var_name, comp, params)
            cfg_hint = ""
            if is_likely_cfg:
                cfg_hint = (
                    f" Or rename to 's._cfg_{base_name}' if this is a "
                    f"configuration value (only assigned from parameters)."
                )

            # Build usage description
            usage_desc = ", ".join(sorted(usage)) if usage else "unknown"

            # Build message with appropriate guidance
            if usage:
                # Known usage → single targeted suggestion
                message = (
                    f"Variable 's.{var_name}' lacks a recognized prefix "
                    f"(pending_/next_/state_). Based on usage ({usage_desc}), "
                    f"suggest renaming to 's._{suggested_prefix}_{base_name}'.{cfg_hint} "
                    f"Add '# cl_check: allow' to suppress if the naming is "
                    f"intentional."
                )
            else:
                # Unknown usage → list all options with judgement criteria
                options = (
                    f"  pending_* : Written in CalleeIfcCL methods (buffered request data)\n"
                    f"  next_*    : Written in @update_once (next-state values, "
                    f"consumed by @update_ff)\n"
                    f"  state_*   : Written only in @update_ff (persistent state)"
                )
                if cfg_hint:
                    options += (
                        f"\n  cfg_*     : Configuration value (only assigned from "
                        f"parameters, never modified)"
                    )
                message = (
                    f"Variable 's.{var_name}' lacks a recognized prefix "
                    f"(pending_/next_/state_). Usage context is unknown — "
                    f"choose a prefix based on the variable's role:\n"
                    f"{options}\n"
                    f"Add '# cl_check: allow' to suppress if the naming is "
                    f"intentional."
                )

            violations.append(Violation(
                rule="R_VAR",
                severity="error",
                message=message,
                file=comp.file,
                line=line,
                col=0,
            ))

        return violations

    def _collect_params(self, comp: ComponentInfo) -> Set[str]:
        """Collect all parameter names from construct()."""
        params = set()
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                for arg in item.args.args[1:]:  # Skip 's'
                    params.add(arg.arg)
                break
        return params

    def _is_likely_config(
        self, var_name: str, comp: ComponentInfo, params: Set[str]
    ) -> bool:
        """Check if a variable looks like a config variable.

        Config variables are:
        1. Only assigned at top-level in construct()
        2. RHS only uses parameters or constants
        3. Never modified elsewhere
        """
        # Find construct function
        construct_func = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                construct_func = item
                break

        if not construct_func:
            return False

        # Check for top-level assignment
        found_assignment = False
        for stmt in construct_func.body:
            if self._is_simple_assignment_to(stmt, var_name):
                found_assignment = True
                # Check if RHS uses only params/constants
                if not self._uses_only_params_or_constants(stmt, params):
                    return False
            elif self._assigns_to(stmt, var_name):
                # Assignment inside control flow - not config
                return False

        if not found_assignment:
            return False

        # Check for any modifications in update blocks
        for func_node in comp.update_ff_funcs:
            if self._assigns_to_func(func_node, var_name):
                return False

        for func_node in comp.update_once_funcs:
            if self._assigns_to_func(func_node, var_name):
                return False

        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                if self._assigns_to_func(func_node, var_name):
                    return False

        return True

    def _is_simple_assignment_to(self, stmt: ast.stmt, var_name: str) -> bool:
        """Check if stmt is a simple 's.var = ...' at top level."""
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Attribute):
                    if (isinstance(target.value, ast.Name) and
                        target.value.id == "s" and
                        target.attr == var_name):
                        return True
        return False

    def _assigns_to(self, stmt: ast.stmt, var_name: str) -> bool:
        """Check if stmt or its children assign to s.var_name."""
        for node in ast.walk(stmt):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute):
                        if (isinstance(target.value, ast.Name) and
                            target.value.id == "s" and
                            target.attr == var_name):
                            return True
            elif isinstance(node, ast.AugAssign):
                target = node.target
                if isinstance(target, ast.Attribute):
                    if (isinstance(target.value, ast.Name) and
                        target.value.id == "s" and
                        target.attr == var_name):
                        return True
        return False

    def _assigns_to_func(self, func_node: ast.FunctionDef, var_name: str) -> bool:
        """Check if func_node assigns to s.var_name."""
        for stmt in func_node.body:
            if self._assigns_to(stmt, var_name):
                return True
        return False

    def _uses_only_params_or_constants(self, stmt: ast.stmt, params: Set[str]) -> bool:
        """Check if assignment's RHS only uses params or constants."""
        if isinstance(stmt, ast.Assign):
            for node in ast.walk(stmt.value):
                if isinstance(node, ast.Name):
                    if node.id not in params and node.id != "s":
                        return False
        return True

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

        # Trace through lambda-delegated CalleeIfcCL methods: a lambda like
        # (lambda msg: s._predict(msg)) delegates to a class-level function.
        # Extract its writes without registering it as a local_method (which
        # would trigger R32 checks on its internal constructor calls).
        for port_name, callee in comp.callee_ifcs.items():
            if callee.delegate_name and callee.delegate_name in comp.all_construct_funcs:
                delegate_func = comp.all_construct_funcs[callee.delegate_name]
                for write in extract_writes(delegate_func):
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

    def _check_prefix_usage_mismatch(
        self, var_name: str, var_info, usage_map: dict
    ) -> str:
        """Check if a variable's prefix matches its actual usage.

        Returns an error message string if mismatched, or empty string if OK.

        Mismatches:
        - next_ prefix but written in @update_ff (should be state_)
        - state_ prefix but written in callee_method (should be pending_)
        - next_ prefix but written in callee_method (should be pending_)
        - pending_ prefix but written in @update_ff (should be state_)
        """
        prefix = var_info.prefix
        usage = usage_map.get(var_name, set())

        if not usage:
            return ""  # No writes detected — can't determine mismatch

        # next_ prefix but written in @update_ff → should be state_
        if prefix == "next" and "update_ff" in usage and "update_once" not in usage:
            return (
                f"Variable 's.{var_name}' has 'next_' prefix but is only written "
                f"in @update_ff. Variables written in @update_ff are persistent "
                f"state and should use 'state_' prefix. "
                f"Rename to 's._state_{var_info.base_name}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # state_ prefix but written in callee_method → should be pending_
        if prefix == "state" and "callee_method" in usage and "update_ff" not in usage:
            return (
                f"Variable 's.{var_name}' has 'state_' prefix but is only written "
                f"in CalleeIfcCL methods. Variables written in callee methods are "
                f"pending buffers and should use 'pending_' prefix. "
                f"Rename to 's._pending_{var_info.base_name}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # next_ prefix but written in callee_method → should be pending_
        if prefix == "next" and "callee_method" in usage and "update_once" not in usage:
            return (
                f"Variable 's.{var_name}' has 'next_' prefix but is only written "
                f"in CalleeIfcCL methods. Variables written in callee methods are "
                f"pending buffers and should use 'pending_' prefix. "
                f"Rename to 's._pending_{var_info.base_name}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # pending_ prefix but written in @update_ff (not callee) → should be state_
        if prefix == "pending" and "update_ff" in usage and "callee_method" not in usage:
            return (
                f"Variable 's.{var_name}' has 'pending_' prefix but is only written "
                f"in @update_ff. Variables written in @update_ff are persistent "
                f"state and should use 'state_' prefix. "
                f"Rename to 's._state_{var_info.base_name}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        return ""
