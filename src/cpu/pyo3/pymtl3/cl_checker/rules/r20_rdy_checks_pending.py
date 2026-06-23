"""R20: rdy() guard checks pending buffer availability."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_all_writes_recursive,
    classify_prefix,
    is_suppressed,
    lambda_references_var,
    func_references_var,
)


class R20RdyChecksPending(BaseRule):
    """R20: rdy() guard must check pending buffer availability.

    When a CalleeIfcCL method writes to pending_* variables, the
    corresponding rdy() guard must reference those same pending variables
    to prevent silent overwrites when the buffer is full.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        for port_name, callee in comp.callee_ifcs.items():
            # Find the method function from comp.local_methods
            method_name = callee.method_func_name
            if method_name not in comp.local_methods:
                continue

            func_node, _ = comp.local_methods[method_name]

            # Extract writes recursively through helper functions, filter to pending prefix vars
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            pending_vars = []
            for var_name, _, _ in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix == "pending":
                    pending_vars.append(var_name)

            if not pending_vars:
                continue

            # Determine rdy description for error messages
            if callee.rdy_func_name:
                rdy_desc = f"s.{callee.rdy_func_name}"
            elif callee.rdy_is_lambda:
                rdy_desc = "lambda"
            else:
                rdy_desc = "None"

            # Check rdy presence and behavior
            for var in pending_vars:
                line = callee.line

                # rdy absent
                if callee.rdy_func_name is None and not callee.rdy_is_lambda:
                    if is_suppressed(source_lines, line, "R20"):
                        continue
                    violations.append(Violation(
                        rule="R20",
                        severity="error",
                        message=(
                            f"CalleeIfcCL '{port_name}' has rdy={rdy_desc} "
                            f"but writes to pending variable '{var}'. "
                            f"The rdy() guard must check pending buffer "
                            f"availability to prevent silent overwrites."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    ))
                    continue

                # rdy always true
                if callee.rdy_always_true:
                    if is_suppressed(source_lines, line, "R20"):
                        continue
                    violations.append(Violation(
                        rule="R20",
                        severity="error",
                        message=(
                            f"CalleeIfcCL '{port_name}' has rdy={rdy_desc} "
                            f"but writes to pending variable '{var}'. "
                            f"The rdy() guard must check pending buffer "
                            f"availability to prevent silent overwrites."
                        ),
                        file=comp.file,
                        line=line,
                        col=0,
                    ))
                    continue

                # rdy is a lambda: check if lambda body references the var
                if callee.rdy_is_lambda and callee.rdy_lambda_node is not None:
                    if not lambda_references_var(callee.rdy_lambda_node, var):
                        if is_suppressed(source_lines, line, "R20"):
                            continue
                        violations.append(Violation(
                            rule="R20",
                            severity="error",
                            message=(
                                f"CalleeIfcCL '{port_name}' has rdy={rdy_desc} "
                                f"but writes to pending variable '{var}'. "
                                f"The rdy() guard must check pending buffer "
                                f"availability to prevent silent overwrites."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        ))
                    continue

                # rdy is a named function: check if function body references the var
                if callee.rdy_func_name and callee.rdy_func_name in comp.local_methods:
                    rdy_func_node, _ = comp.local_methods[callee.rdy_func_name]
                    if not func_references_var(rdy_func_node, var, comp.all_construct_funcs):
                        if is_suppressed(source_lines, line, "R20"):
                            continue
                        violations.append(Violation(
                            rule="R20",
                            severity="error",
                            message=(
                                f"CalleeIfcCL '{port_name}' has rdy={rdy_desc} "
                                f"but writes to pending variable '{var}'. "
                                f"The rdy() guard must check pending buffer "
                                f"availability to prevent silent overwrites."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        ))

        return violations
