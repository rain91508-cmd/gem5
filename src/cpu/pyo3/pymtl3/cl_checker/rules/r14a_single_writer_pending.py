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
    
    Exception: Pending variables can be cleared to None or 0 in any method, but
    must be cleared in exactly one method (multiple clears within same method OK).
    This allows @update_once blocks or other methods to reset pending flags/counters.
    
    This rule tracks writes through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build mapping: var_name -> [(func_name, line, is_cleared)]
        writer_map: dict = {}
        for func_name, (func_node, callee_port_name) in comp.local_methods.items():
            # Only consider CalleeIfcCL methods (callee_port_name != "")
            if callee_port_name == "":
                continue
            # Recursively extract writes through helper function calls
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            for var_name, line, is_cleared in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix == "pending":
                    if var_name not in writer_map:
                        writer_map[var_name] = []
                    writer_map[var_name].append((func_name, line, is_cleared))

        # Check for multiple writers (same var in DIFFERENT methods)
        for var_name, writers in writer_map.items():
            # Separate cleared (None/0) assignments from non-cleared assignments
            non_cleared_writers = [(func, line) for func, line, is_cleared in writers if not is_cleared]
            cleared_writers = [(func, line) for func, line, is_cleared in writers if is_cleared]
            
            # Check for multiple non-cleared writers (actual updates)
            unique_non_cleared_funcs = set(fn for fn, _ in non_cleared_writers)
            if len(unique_non_cleared_funcs) > 1:
                func_names = [fn for fn, _ in non_cleared_writers]
                # Report on the first non-cleared write line
                _, first_line = non_cleared_writers[0]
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
            
            # Check for multiple cleared writers (clear operations)
            unique_cleared_funcs = set(fn for fn, _ in cleared_writers)
            if len(unique_cleared_funcs) > 1:
                func_names = [fn for fn, _ in cleared_writers]
                # Report on the first cleared write line
                _, first_line = cleared_writers[0]
                if not is_suppressed(source_lines, first_line, "R14a"):
                    violations.append(Violation(
                        rule="R14a",
                        severity="error",
                        message=(
                            f"Pending variable 's.{var_name}' is cleared to None/0 in "
                            f"multiple methods: {func_names}. Each pending variable "
                            f"must be cleared to None/0 in exactly one method."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))

        return violations
