"""R14a: Each pending variable must be updated in exactly one CalleeIfcCL method."""

from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import ComponentInfo, extract_writes, is_suppressed, classify_prefix


class R14aSingleWriterPending(BaseRule):
    """R14a: Each pending var updated in exactly one callee method."""

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        # Build mapping: var_name -> [(callee_port_name, line)]
        writer_map: dict = {}
        for func_name, (func_node, callee_port_name) in comp.local_methods.items():
            # Only consider CalleeIfcCL methods (callee_port_name != "")
            if callee_port_name == "":
                continue
            writes = extract_writes(func_node)
            for w in writes:
                base_name = w.name.lstrip("_")
                prefix = classify_prefix(base_name)
                if prefix == "pending":
                    if w.name not in writer_map:
                        writer_map[w.name] = []
                    writer_map[w.name].append((callee_port_name, w.line))

        # Check for multiple writers (same var in DIFFERENT CalleeIfcCL methods)
        for var_name, writers in writer_map.items():
            # Deduplicate by port name — multiple writes in the same method are OK
            unique_ports = set(pn for pn, _ in writers)
            if len(unique_ports) > 1:
                port_names = [pn for pn, _ in writers]
                # Report on the first write line
                _, first_line = writers[0]
                if not is_suppressed(source_lines, first_line, "R14a"):
                    violations.append(Violation(
                        rule="R14a",
                        severity="error",
                        message=(
                            f"Pending variable 's.{var_name}' is written in multiple "
                            f"CalleeIfcCL methods: {port_names}. Each pending variable "
                            f"must be updated in exactly one CalleeIfcCL method."
                        ),
                        file=comp.file,
                        line=first_line,
                        col=0,
                    ))

        return violations
