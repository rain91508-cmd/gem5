"""R14b: Each next variable must be updated in exactly one @update_once block."""

from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes,
    extract_all_writes_recursive,
    is_suppressed,
    classify_prefix,
)


class R14bSingleWriterNext(BaseRule):
    """R14b: Each next var updated in exactly one @update_once.
    
    This rule tracks writes through helper function calls recursively.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build mapping: var_name -> [(func_name, line)]
        writer_map: dict = {}
        for func_node in comp.update_once_funcs:
            # Recursively extract writes through helper function calls
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            for var_name, line, _ in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix == "next":
                    if var_name not in writer_map:
                        writer_map[var_name] = []
                    writer_map[var_name].append((func_node.name, line))

        # Check for multiple writers (same var in DIFFERENT @update_once blocks)
        for var_name, writers in writer_map.items():
            # Deduplicate by function name — multiple writes in the same block are OK
            unique_funcs = set(fn for fn, _ in writers)
            if len(unique_funcs) > 1:
                func_names = [fn for fn, _ in writers]
                # Report on the first write line
                _, first_line = writers[0]
                if not is_suppressed(source_lines, first_line, "R14b"):
                    violations.append(Violation(
                        rule="R14b",
                        severity="error",
                        message=(
                            f"Next variable 's.{var_name}' is written in multiple "
                            f"@update_once blocks: {func_names}. Each next variable "
                            f"must be updated in exactly one @update_once block."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))

        return violations
