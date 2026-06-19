"""R14a: Each pending variable must be updated in exactly one CalleeIfcCL method."""

from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes_with_values,
    extract_all_writes_recursive,
    is_suppressed,
    classify_prefix,
)


class R14aSingleWriterPending(BaseRule):
    """R14a: Each pending var updated in exactly one callee method.
    
    Exception: Pending variables can be cleared to None in any method, but
    must be cleared in exactly one method (multiple clears within same method OK).
    This allows @update_once blocks or other methods to reset pending flags.
    
    This rule tracks writes through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build mapping: var_name -> [(func_name, line, is_none)]
        writer_map: dict = {}
        for func_name, (func_node, callee_port_name) in comp.local_methods.items():
            # Only consider CalleeIfcCL methods (callee_port_name != "")
            if callee_port_name == "":
                continue
            # Recursively extract writes through helper function calls
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            for var_name, line, is_none in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix == "pending":
                    if var_name not in writer_map:
                        writer_map[var_name] = []
                    writer_map[var_name].append((func_name, line, is_none))

        # Check for multiple writers (same var in DIFFERENT methods)
        for var_name, writers in writer_map.items():
            # Separate None assignments from non-None assignments
            non_none_writers = [(func, line) for func, line, is_none in writers if not is_none]
            none_writers = [(func, line) for func, line, is_none in writers if is_none]
            
            # Check for multiple non-None writers (actual updates)
            unique_non_none_funcs = set(fn for fn, _ in non_none_writers)
            if len(unique_non_none_funcs) > 1:
                func_names = [fn for fn, _ in non_none_writers]
                # Report on the first non-None write line
                _, first_line = non_none_writers[0]
                if not is_suppressed(source_lines, first_line, "R14a"):
                    violations.append(Violation(
                        rule="R14a",
                        severity="error",
                        message=(
                            f"Pending variable 's.{var_name}' is written in multiple "
                            f"methods: {func_names}. Each pending variable "
                            f"must be updated in exactly one method."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))
            
            # Check for multiple None writers (clear operations)
            unique_none_funcs = set(fn for fn, _ in none_writers)
            if len(unique_none_funcs) > 1:
                func_names = [fn for fn, _ in none_writers]
                # Report on the first None write line
                _, first_line = none_writers[0]
                if not is_suppressed(source_lines, first_line, "R14a"):
                    violations.append(Violation(
                        rule="R14a",
                        severity="error",
                        message=(
                            f"Pending variable 's.{var_name}' is cleared to None in "
                            f"multiple methods: {func_names}. Each pending variable "
                            f"must be cleared to None in exactly one method."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))

        return violations
