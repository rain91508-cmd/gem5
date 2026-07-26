"""CL Static Checker — main orchestration."""

import ast
import json
import sys
from pathlib import Path
from typing import List, Optional

from .ast_utils import extract_components
from .violations import Violation
from .rules import Rule
from .rules.r05_no_while import R05NoWhile
from .rules.r14_single_writer_state import R14SingleWriterState
from .rules.r14a_single_writer_pending import R14aSingleWriterPending
from .rules.r14b_single_writer_next import R14bSingleWriterNext
from .rules.r15_no_state_outside_ff import R15NoStateOutsideFF
from .rules.r16_no_ifc_in_ff import R16NoIfcInFF
from .rules.r17_explicit_reset import R17ExplicitReset
from .rules.r18_ifc_call_location import R18IfcCallLocation
from .rules.r19_callee_only_pending import R19CalleeOnlyPending
from .rules.r20_rdy_checks_pending import R20RdyChecksPending
from .rules.r21_no_while_all import R21NoWhileAll
from .rules.r22_no_recursion import R22NoRecursion
from .rules.r23_range_only import R23RangeOnly
from .rules.r24_no_dyn_alloc import R24NoDynAlloc
from .rules.r26_use_ifc_ports import R26UseIfcPorts
from .rules.r27_rdy_required import R27RdyRequired
from .rules.r28_dataclass_types import R28DataclassTypes
from .rules.r29_no_unused_ports import R29NoUnusedPorts
from .rules.r37_callback_warn import R37CallbackWarn
from .rules.r_var_prefix import RVarPrefix
from .rules.r30_interface_composition import R30InterfaceComposition
from .rules.r31_cfg_prefix import R31CfgPrefix
from .rules.r32_external_calls import R32ExternalCalls
from .rules.r33_string_to_enum import R33StringToEnum
from .rules.r34_callee_in_construct import R34CalleeInConstruct
from .rules.fv_strict import FV_STRICT_RULES


ALL_RULES = {
    "R05": R05NoWhile,
    "R14": R14SingleWriterState,
    "R14a": R14aSingleWriterPending,
    "R14b": R14bSingleWriterNext,
    "R15": R15NoStateOutsideFF,
    "R16": R16NoIfcInFF,
    "R17": R17ExplicitReset,
    "R18": R18IfcCallLocation,
    "R19": R19CalleeOnlyPending,
    "R20": R20RdyChecksPending,
    "R21": R21NoWhileAll,
    "R22": R22NoRecursion,
    "R23": R23RangeOnly,
    "R24": R24NoDynAlloc,
    "R26": R26UseIfcPorts,
    "R27": R27RdyRequired,
    "R28": R28DataclassTypes,
    "R29": R29NoUnusedPorts,
    "R30": R30InterfaceComposition,
    "R31": R31CfgPrefix,
    "R32": R32ExternalCalls,
    "R33": R33StringToEnum,
    "R34": R34CalleeInConstruct,
    "R37": R37CallbackWarn,
    "R_VAR": RVarPrefix,
}

# Merge fv-strict rules into ALL_RULES
ALL_RULES.update(FV_STRICT_RULES)


class CLChecker:
    """Main checker that orchestrates all rules."""

    def __init__(self, rule_names: Optional[List[str]] = None,
                 exclude_names: Optional[List[str]] = None,
                 severity_filter: Optional[str] = None,
                 no_suppress: bool = False,
                 fv_strict: bool = False):
        # Build the list of rule instances
        if rule_names:
            selected = [ALL_RULES[name] for name in rule_names if name in ALL_RULES]
        else:
            selected = list(ALL_RULES.values())

        # In fv-strict mode, always include all FV rules.
        # FV rules (R_FV*) cannot be waived even with --no-suppress off,
        # but base rules (R_VAR, R05, etc.) can still be waived.
        if fv_strict:
            for name, cls in FV_STRICT_RULES.items():
                if cls not in selected:
                    selected.append(cls)
            # Don't force no_suppress — let base rules be waivable.
            # FV rules are already non-waivable by design (they ignore
            # is_suppressed in their check() methods).

        if exclude_names:
            exclude_set = set(exclude_names)
            selected = [r for r in selected
                        if not any(r.__class__.__name__ == n or n in ALL_RULES and ALL_RULES[n] == r
                                   for n in exclude_set)]
            # Simpler: filter by rule name
            selected_names = set()
            for r in selected:
                for name, cls in ALL_RULES.items():
                    if cls == r:
                        selected_names.add(name)
            selected = [ALL_RULES[n] for n in selected_names if n not in (exclude_names or [])]

        self.rules: List[Rule] = [cls() for cls in selected]
        self.severity_filter = severity_filter
        self.no_suppress = no_suppress
        # Propagate no_suppress to each rule instance so is_suppressed()
        # calls inside rule.check() can honor it. Rules that don't read
        # this attribute are unaffected.
        for rule in self.rules:
            rule.no_suppress = no_suppress
        self.total_waivers = 0

    def check_file(self, filepath: str) -> List[Violation]:
        """Check a single Python file."""
        try:
            source = Path(filepath).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=filepath)
        except (SyntaxError, UnicodeDecodeError) as e:
            print(f"Error parsing {filepath}: {e}", file=sys.stderr)
            return []

        source_lines = source.splitlines()
        components = extract_components(tree, filepath)
        violations = []

        # Count waiver comments (excluding those in test files)
        waiver_count = sum(
            1 for line in source_lines
            if "# cl_check: allow" in line
        )

        for comp in components:
            for rule in self.rules:
                try:
                    rule_violations = rule.check(comp, source_lines)
                    violations.extend(rule_violations)
                except Exception as e:
                    print(f"Error running {rule.__class__.__name__} on {comp.name}: {e}",
                          file=sys.stderr)

        # Auto-suppress R_VAR if R34 is flagged for the same file:
        # R_VAR suggestions are unreliable when CalleeIfcCL methods
        # are defined outside construct() — the checker can't see writes
        # inside those methods.
        has_r34 = any(v.rule == "R34" for v in violations)
        if has_r34:
            violations = [v for v in violations if v.rule != "R_VAR"]

        # Apply severity filter
        if self.severity_filter:
            violations = [v for v in violations if v.severity == self.severity_filter]

        # Attach waiver count to violations list for reporting
        self.total_waivers += waiver_count


        return violations

    def check_directory(self, dirpath: str) -> List[Violation]:
        """Check all .py files in a directory recursively."""
        violations = []
        self.total_waivers = 0
        for py_file in sorted(Path(dirpath).rglob("*.py")):
            violations.extend(self.check_file(str(py_file)))
        return violations

    def check_path(self, path: str) -> List[Violation]:
        """Check a file or directory."""
        self.total_waivers = 0
        p = Path(path)
        if p.is_file():
            return self.check_file(str(p))
        elif p.is_dir():
            return self.check_directory(str(p))
        else:
            print(f"Path not found: {path}", file=sys.stderr)
            return []


def format_text(violations: List[Violation], waiver_count: int = 0) -> str:
    """Format violations as human-readable text."""
    if not violations:
        msg = "No violations found."
        if waiver_count:
            msg += f" ({waiver_count} waiver(s) applied)"
        return msg
    lines = []
    for v in violations:
        lines.append(str(v))
    # Summary
    errors = sum(1 for v in violations if v.severity == "error")
    warnings = sum(1 for v in violations if v.severity == "warning")
    summary = f"\n--- Summary: {errors} errors, {warnings} warnings ---"
    if waiver_count:
        summary += f" ({waiver_count} waiver(s) applied)"
    lines.append(summary)
    return "\n".join(lines)


def format_json(violations: List[Violation]) -> str:
    """Format violations as JSON."""
    data = [
        {
            "rule": v.rule,
            "severity": v.severity,
            "message": v.message,
            "file": v.file,
            "line": v.line,
            "col": v.col,
        }
        for v in violations
    ]
    return json.dumps(data, indent=2)
