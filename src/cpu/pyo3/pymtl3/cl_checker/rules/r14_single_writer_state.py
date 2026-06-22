"""R14: Each state variable must be updated in exactly one @update_ff block."""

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


class R14SingleWriterState(BaseRule):
    """R14: Each state var updated in exactly one @update_ff.

    This rule tracks writes through helper function calls recursively.
    For example, if @update_ff calls _helper() which writes to s._state_x,
    the write is attributed to the @update_ff block.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build mapping: var_name -> [(func_name, line)]
        writer_map: dict = {}
        for func_node in comp.update_ff_funcs:
            # Recursively extract writes through helper function calls
            writes = extract_all_writes_recursive(func_node, comp.all_construct_funcs)
            for var_name, line, _ in writes:
                base_name = var_name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix in ("state", "other"):
                    if var_name not in writer_map:
                        writer_map[var_name] = []
                    writer_map[var_name].append((func_node.name, line))

        # Check for multiple writers (same var in DIFFERENT @update_ff blocks)
        for var_name, writers in writer_map.items():
            # Deduplicate by function name — multiple writes in the same block are OK
            unique_funcs = set(fn for fn, _ in writers)
            if len(unique_funcs) > 1:
                func_names = [fn for fn, _ in writers]
                # Report on the first write line
                _, first_line = writers[0]
                if not is_suppressed(source_lines, first_line, "R14"):
                    violations.append(Violation(
                        rule="R14",
                        severity="error",
                        message=(
                            f"State variable 's.{var_name}' is written in multiple "
                            f"@update_ff blocks: {func_names}. Each state variable "
                            f"must be updated in exactly one @update_ff block."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))

        # Warn about declared state variables never written in any @update_ff
        written_state_vars = set(writer_map.keys())
        for var_name, var_info in comp.variables.items():
            if var_info.prefix in ("state", "other") and var_name not in written_state_vars:
                if not is_suppressed(source_lines, var_info.line, "R14") and \
                   not (var_info.prefix == "other" and is_suppressed(source_lines, var_info.line, "R_VAR")):
                    violations.append(Violation(
                        rule="R14",
                        severity="warning",
                        message=(
                            f"State variable 's.{var_name}' is declared but never "
                            f"written in any @update_ff block."
                        ),
                        file=comp.file,
                        line=var_info.line,
                        col=0,
                    ))

        return violations
