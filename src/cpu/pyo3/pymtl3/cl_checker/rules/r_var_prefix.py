"""R_VAR: Variables must have pending_/next_/state_ prefix."""

import ast
from typing import Dict, List, Set, Tuple

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_all_writes_recursive,
    extract_all_non_reset_writes_recursive,
    classify_prefix,
    is_suppressed,
    detect_name_collisions,
)


class RVarPrefix(BaseRule):
    """R_VAR: Variables must have a recognized prefix (pending_/next_/state_).

    The prefix convention encodes the variable's role in the CL model:
    - pending_*: Written by CalleeIfcCL methods, consumed by @update_ff
    - next_*: Written by @update_once, consumed by @update_ff
    - state_*: Written only by @update_ff
    - cfg_*/_cfg_*: Configuration values (assigned from params, never modified)

    Checks:
    1. Every variable must have a recognized prefix
    2. Name collisions: variables differing only by leading underscore
    3. Multiple write contexts → error (with pending_ clear exception)
    4. Prefix-usage mismatch → error
    """

    def _placeholder_none_waived(self, comp, var_name,
                                 source_lines, no_suppress):
        """SM checker arm (static-members landing): the
        placeholder-None waiver. A member whose construct
        assignments are ONLY a None placeholder (plain or via
        setattr) and component constructions (Call values)
        is a conditionally-instantiated component slot, not a
        state variable - e.g. gshare_v2_cl's chkpt, which is a
        StorageManager when the checkpoint is local and a
        None placeholder when it lives on the parent. For
        exactly that shape, a '# cl_check: allow=R_VAR'
        comment on ANY of the member's construct assignment
        lines waives the prefix requirement. Any real data
        assignment disqualifies the member, and without the
        comment the violation stands."""
        values = []
        lines = []

        def collect(node):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if (isinstance(t, ast.Attribute)
                            and isinstance(t.value, ast.Name)
                            and t.value.id == "s"
                            and t.attr == var_name):
                        values.append(node.value)
                        lines.append(node.lineno)
            elif isinstance(node, ast.Expr) \
                    and isinstance(node.value, ast.Call):
                call = node.value
                if (isinstance(call.func, ast.Name)
                        and call.func.id == "setattr"
                        and len(call.args) == 3
                        and isinstance(call.args[0], ast.Name)
                        and call.args[0].id == "s"
                        and isinstance(call.args[1], ast.Constant)
                        and call.args[1].value == var_name):
                    values.append(call.args[2])
                    lines.append(node.lineno)
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef,
                                      ast.AsyncFunctionDef,
                                      ast.Lambda, ast.ClassDef)):
                    continue
                collect(child)

        for stmt in comp.construct_body:
            collect(stmt)
        if not values:
            return False
        for v in values:
            if isinstance(v, ast.Constant) and v.value is None:
                continue
            if isinstance(v, ast.Call):
                continue
            return False
        return any(
            is_suppressed(source_lines, ln, "R_VAR", no_suppress)
            for ln in lines)

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []
        # no_suppress is set by CLChecker.__init__ (defaults to False if
        # the rule is used standalone, e.g., in unit tests).
        no_suppress = getattr(self, "no_suppress", False)

        # 1. Name collision detection
        collisions = detect_name_collisions(comp.variables)
        for name1, name2, line in collisions:
            if not is_suppressed(source_lines, line, "R_VAR", no_suppress):
                violations.append(Violation(
                    rule="R_VAR",
                    severity="error",
                    message=(
                        f"Name collision: 's.{name1}' and 's.{name2}' differ only "
                        f"by a leading underscore. This is ambiguous and must be "
                        f"resolved. Rename one of them."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        # 2. Build usage map: which contexts write to each variable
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
                    if not is_suppressed(source_lines, line, "R_VAR", no_suppress):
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
            if is_suppressed(source_lines, line, "R_VAR", no_suppress):
                continue
            if self._placeholder_none_waived(
                    comp, var_name, source_lines, no_suppress):
                continue

            # Determine suggested prefix based on usage
            raw_usage = usage_map.get(var_name, set())
            contexts = self._extract_contexts(raw_usage)
            suggested_prefix = self._suggest_prefix(contexts)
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
            usage_desc = ", ".join(sorted(contexts)) if contexts else "unknown"

            # Build message with appropriate guidance
            if contexts:
                message = (
                    f"Variable 's.{var_name}' lacks a recognized prefix "
                    f"(pending_/next_/state_). Based on usage ({usage_desc}), "
                    f"suggest renaming to 's._{suggested_prefix}_{base_name}'.{cfg_hint} "
                    f"Add '# cl_check: allow' to suppress if the naming is "
                    f"intentional."
                )
            else:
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
        """Check if a variable looks like a config variable."""
        construct_func = None
        for item in comp.node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "construct":
                construct_func = item
                break

        if not construct_func:
            return False

        found_assignment = False
        for stmt in construct_func.body:
            if self._is_simple_assignment_to(stmt, var_name):
                found_assignment = True
                if not self._uses_only_params_or_constants(stmt, params):
                    return False
            elif self._assigns_to(stmt, var_name):
                return False

        if not found_assignment:
            return False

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
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Attribute):
                    if (isinstance(target.value, ast.Name) and
                        target.value.id == "s" and
                        target.attr == var_name):
                        return True
        return False

    def _assigns_to(self, stmt: ast.stmt, var_name: str) -> bool:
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
        for stmt in func_node.body:
            if self._assigns_to(stmt, var_name):
                return True
        return False

    def _uses_only_params_or_constants(self, stmt: ast.stmt, params: Set[str]) -> bool:
        if isinstance(stmt, ast.Assign):
            for node in ast.walk(stmt.value):
                if isinstance(node, ast.Name):
                    if node.id not in params and node.id != "s":
                        return False
        return True

    def _build_usage_map(self, comp: ComponentInfo) -> Dict[str, Set[Tuple[str, int]]]:
        """Build a map of variable name -> set of (context, line) tuples.

        Uses recursive write discovery. Reset-branch writes in @update_ff
        are excluded. Clear writes to pending_* variables in @update_ff
        else-branch are also excluded (they are reset/clear, not data flow).

        Contexts: "update_ff", "update_once", "callee_method"
        """
        usage_map: Dict[str, Set[Tuple[str, int]]] = {}

        # Build initial values dict from component variables
        init_values: Dict[str, ast.expr] = {}
        for name, info in comp.variables.items():
            init_values[name] = info.init_node

        def _recursive_update_ff_entries(func_node):
            """Extract (name, line, is_cleared) from @update_ff excluding reset branch."""
            writes = extract_all_non_reset_writes_recursive(
                func_node, comp.all_construct_funcs, init_values)
            return {(name, line, is_cleared) for name, line, is_cleared in writes}

        def _recursive_write_entries(func_node):
            """Extract (name, line, is_cleared) recursively through helpers."""
            writes = extract_all_writes_recursive(
                func_node, comp.all_construct_funcs, init_values)
            return {(name, line, is_cleared) for name, line, is_cleared in writes}

        # @update_ff writes (non-reset only), with clear-write filtering
        for func_node in comp.update_ff_funcs:
            for name, line, is_cleared in _recursive_update_ff_entries(func_node):
                var_info = comp.variables.get(name)
                if var_info and var_info.prefix == "pending" and is_cleared:
                    continue
                if name not in usage_map:
                    usage_map[name] = set()
                usage_map[name].add(("update_ff", line))

        # @update_once writes (recursive through helpers), with clear-write filtering
        for func_node in comp.update_once_funcs:
            for name, line, is_cleared in _recursive_write_entries(func_node):
                var_info = comp.variables.get(name)
                if var_info and var_info.prefix == "pending" and is_cleared:
                    continue
                if name not in usage_map:
                    usage_map[name] = set()
                usage_map[name].add(("update_once", line))

        # CalleeIfcCL method writes (recursive through helpers)
        for method_name, (func_node, callee_port) in comp.local_methods.items():
            if callee_port != "":
                for name, line, is_cleared in _recursive_write_entries(func_node):
                    if name not in usage_map:
                        usage_map[name] = set()
                    usage_map[name].add(("callee_method", line))

        # Lambda-delegated CalleeIfcCL methods
        for port_name, callee in comp.callee_ifcs.items():
            if callee.delegate_name and callee.delegate_name in comp.all_construct_funcs:
                delegate_func = comp.all_construct_funcs[callee.delegate_name]
                for name, line, is_cleared in _recursive_write_entries(delegate_func):
                    if name not in usage_map:
                        usage_map[name] = set()
                    usage_map[name].add(("callee_method", line))

        return usage_map

    def _extract_contexts(self, usage: Set[Tuple[str, int]]) -> Set[str]:
        """Extract just the context names from a usage set of (context, line) tuples."""
        return {ctx for ctx, _ in usage}

    def _suggest_prefix(self, usage: Set[str]) -> str:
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

        Checks in order:
        1. Multiple write contexts → error (with pending_ clear exception)
        2. Prefix-usage mismatch:
           - next_ + ONLY {update_ff} → state_
           - state_ + ONLY {callee_method} → pending_
           - next_ + callee in usage (no update_once) → pending_
           - pending_ + ONLY {update_ff} → state_
        """
        prefix = var_info.prefix
        raw_usage = usage_map.get(var_name, set())
        contexts = self._extract_contexts(raw_usage)

        if not contexts:
            return ""  # No writes detected — can't determine mismatch

        base = var_info.base_name

        # Check 1: Multiple contexts → suggest split or unify
        if len(contexts) > 1:
            lines_str = ""
            for ctx, line in sorted(raw_usage, key=lambda x: x[1]):
                lines_str += f"\n    - line {line} ({ctx})"

            contexts_str = ", ".join(sorted(contexts))
            clear_hint = ""
            split_hint = ""
            if prefix == "pending":
                clear_hint = (
                    f"\n    Non-callee writes to 'pending_' variables should be "
                    f"clear writes (assigning back to construct initial value, None, or 0). "
                    f"Verify the writes above restore the cleared state."
                )
            if "update_once" in contexts and "callee_method" in contexts:
                split_hint = (
                    f"\n    Suggestion: split into 'pending_' (callee buffers incoming "
                    f"requests) and 'next_' (@update_once drives next-state wires into "
                    f"@update_ff)."
                )
            elif "update_ff" in contexts and "callee_method" in contexts:
                split_hint = (
                    f"\n    Suggestion: split into 'pending_' (callee buffers incoming "
                    f"requests) and 'state_' (@update_ff manages persistent state)."
                )
            elif "update_once" in contexts and "update_ff" in contexts:
                split_hint = (
                    f"\n    Suggestion: split into 'next_' (@update_once drives next-state "
                    f"wires) and 'state_' (@update_ff commits to persistent state)."
                )

            suggested = self._suggest_prefix(contexts)
            if suggested == prefix:
                return (
                    f"Variable 's.{var_name}' has prefix '{prefix}_' but is written "
                    f"in multiple contexts: {contexts_str}. Write locations:{lines_str}"
                    f"{clear_hint}{split_hint}"
                    f"\n    Add '# cl_check: allow' if this is intentional."
                )
            else:
                return (
                    f"Variable 's.{var_name}' has prefix '{prefix}_' but is written "
                    f"in multiple contexts: {contexts_str}. Write locations:{lines_str}"
                    f"{clear_hint}{split_hint}"
                    f"\n    Based on write contexts, "
                    f"'s._{suggested}_{base}' is suggested. "
                    f"Add '# cl_check: allow' if this is intentional."
                )

        # Check 2: next_ + ONLY {update_ff} → state_
        if prefix == "next" and contexts == {"update_ff"}:
            return (
                f"Variable 's.{var_name}' has 'next_' prefix but is only written "
                f"in @update_ff. Variables written in @update_ff are persistent "
                f"state and should use 'state_' prefix. "
                f"Rename to 's._state_{base}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # Check 3: state_ + ONLY {callee_method} → pending_
        if prefix == "state" and contexts == {"callee_method"}:
            return (
                f"Variable 's.{var_name}' has 'state_' prefix but is only written "
                f"in CalleeIfcCL methods. Variables written in callee methods are "
                f"pending buffers and should use 'pending_' prefix. "
                f"Rename to 's._pending_{base}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # Check 4: next_ + callee_method (no update_once) → pending_
        if prefix == "next" and "callee_method" in contexts and "update_once" not in contexts:
            return (
                f"Variable 's.{var_name}' has 'next_' prefix but is written "
                f"in CalleeIfcCL methods. Variables written in callee methods are "
                f"pending buffers and should use 'pending_' prefix. "
                f"Rename to 's._pending_{base}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        # Check 5: pending_ + ONLY {update_ff} → state_
        if prefix == "pending" and contexts == {"update_ff"}:
            return (
                f"Variable 's.{var_name}' has 'pending_' prefix but is only written "
                f"in @update_ff. Variables written in @update_ff are persistent "
                f"state and should use 'state_' prefix. "
                f"Rename to 's._state_{base}' or add "
                f"'# cl_check: allow' if the naming is intentional."
            )

        return ""
