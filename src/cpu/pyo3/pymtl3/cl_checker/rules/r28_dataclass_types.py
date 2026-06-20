"""R28: All message types use @dataclass."""

import ast
from typing import List

from . import Rule as BaseRule
from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    is_suppressed,
)


# Builtin types that should not be used as interface message types.
# bool and int are excluded — they map directly to RTL values and are
# commonly used for simple flag/status/scalar interfaces.
BUILTIN_TYPES = {"str", "list", "dict", "tuple", "float"}


class R28DataclassTypes(BaseRule):
    """R28: All message types passed across interfaces should use @dataclass.

    Using builtin types as interface messages makes it harder to evolve
    the protocol and can lead to ambiguity. All message types should be
    defined as @dataclass classes.
    """

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations = []

        # Check CalleeIfcCL interfaces
        for port_name, callee in comp.callee_ifcs.items():
            type_arg = callee.type_arg
            if type_arg is None or type_arg == "None":
                continue

            if type_arg in BUILTIN_TYPES:
                line = callee.line
                if is_suppressed(source_lines, line, "R28"):
                    continue

                violations.append(Violation(
                    rule="R28",
                    severity="warning",
                    message=(
                        f"Interface 's.{port_name}' uses Type='{type_arg}' "
                        f"which may not be a @dataclass. All message types "
                        f"passed across interfaces should use @dataclass."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        # Check CallerIfcCL interfaces
        for port_name, caller in comp.caller_ifcs.items():
            type_arg = caller.type_arg
            if type_arg is None or type_arg == "None":
                continue

            if type_arg in BUILTIN_TYPES:
                line = caller.line
                if is_suppressed(source_lines, line, "R28"):
                    continue

                violations.append(Violation(
                    rule="R28",
                    severity="warning",
                    message=(
                        f"Interface 's.{port_name}' uses Type='{type_arg}' "
                        f"which may not be a @dataclass. All message types "
                        f"passed across interfaces should use @dataclass."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

        return violations
