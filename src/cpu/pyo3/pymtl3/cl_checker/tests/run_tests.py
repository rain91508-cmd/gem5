"""Test runner for the CL static checker.

Verifies that each rule correctly detects its intended violations.

Usage:
    python -m cl_checker.tests.run_tests
"""

import sys
from pathlib import Path
from typing import (
    Dict,
    List,
    Tuple,
)

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from cl_checker.checker import CLChecker
from cl_checker.violations import Violation

# Every rule the checker knows about, for fixtures asserting "none of these".
ALL_RULE_NAMES: List[str] = [
    "R05",
    "R14",
    "R14a",
    "R14b",
    "R15",
    "R16",
    "R17",
    "R18",
    "R19",
    "R20",
    "R21",
    "R22",
    "R23",
    "R24",
    "R26",
    "R27",
    "R28",
    "R29",
    "R30",
    "R31",
    "R32",
    "R33",
    "R34",
    "R37",
    "R_VAR",
    "R_FV01",
    "R_FV02",
    "R_FV03",
    "R_FV04",
    "R_FV05",
    "R_FV06",
    "R_FV07",
    "R_FV08",
    "R_FV09",
    "R_FV10",
    "R_FV11",
    "R_FV12",
]

# Test cases: (fixture_file, expected_rules, unexpected_rules)
# expected_rules: rules that SHOULD fire (the target violations)
# unexpected_rules: rules that should NOT fire (any other rules)
#
# Note: R29 (unused ports) and R20 (rdy check) often cascade because test fixtures
# don't fully wire up interfaces. These are listed in unexpected_rules where
# the primary target rule is being tested.
TEST_CASES: Dict[str, Tuple[List[str], List[str]]] = {
    # --- Good fixture: no violations expected ---
    "good_cl_model.py": (
        [],  # No violations expected
        [
            "R05",
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R05: while in @update/@update_ff ---
    "bad_r05_while.py": (
        ["R05"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
        # Note: R21 also fires (while in @update_ff caught by R21's "anywhere" check)
    ),
    # --- R05: while loop in helper function ---
    "bad_r05_helper_while.py": (
        ["R05"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R14: state var in multiple @update_ff ---
    "bad_r14_multi_state_writer.py": (
        ["R14"],  # Primary target
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R14a: pending var in multiple CalleeIfcCL methods ---
    "bad_r14a_multi_pending_writer.py": (
        ["R14a"],  # Primary target
        [
            "R14",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R14b: next var in multiple @update_once ---
    "bad_r14b_multi_next_writer.py": (
        ["R14b"],  # Primary target
        [
            "R14",
            "R14a",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R15: state mutation outside @update_ff ---
    "bad_r15_state_outside_ff.py": (
        ["R15"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R16",
            "R18",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
        # Note: R19 also fires (state_ prefix is not pending_ prefix)
    ),
    # --- R16: interface call in @update_ff ---
    "bad_r16_ifc_in_ff.py": (
        ["R16"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
        # Note: R18 also fires (interface call in @update_ff) — same violation
    ),
    # --- R16: interface call in helper function ---
    "bad_r16_helper_ifc_call.py": (
        ["R16"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R17: state without explicit reset ---
    "bad_r17_no_reset.py": (
        ["R17"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R19: CalleeIfcCL writes non-pending ---
    "bad_r19_callee_writes_state.py": (
        [
            "R19",
            "R14",
            "R_VAR",
        ],  # R14: counter never written in @update_ff; R_VAR: no prefix
        ["R14a", "R14b", "R16", "R18", "R20", "R22", "R23", "R24", "R26"],
        # Note: R15 also fires (non-pending var = "other" = state in callee method)
    ),
    # --- R20: rdy() doesn't check pending buffer ---
    "bad_r20_rdy_not_checking_pending.py": (
        ["R20"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R21: while anywhere in construct ---
    "bad_r21_while_anywhere.py": (
        ["R21"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R21: while loop in helper function ---
    "bad_r21_helper_while.py": (
        ["R21"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R22: recursive algorithms ---
    "bad_r22_recursion.py": (
        ["R22"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R23: non-range for loop ---
    "bad_r23_non_range_for.py": (
        ["R23"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R24",
            "R26",
        ],
        # Note: R17 fires (state_queue not reset in @update_ff reset branch)
    ),
    # --- R23: non-range for loop in helper function ---
    "bad_r23_helper_non_range.py": (
        ["R23"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R24",
            "R26",
        ],
    ),
    # --- R24: dynamic list operations ---
    "bad_r24_dynamic_alloc.py": (
        # R15 also fires correctly: s._state_queue.append() in @update_once
        # is a state_ write outside @update_ff (detected after mutator-call
        # write tracking was added to extract_writes).
        ["R15", "R24"],  # Primary target plus expected R15
        [
            "R14",
            "R14a",
            "R14b",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R26",
        ],
    ),
    # --- R24: dynamic allocation in helper function ---
    "bad_r24_helper_dyn_alloc.py": (
        ["R24"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R26",
        ],
    ),
    # --- R26: direct sub-component call ---
    "bad_r26_direct_sub_call.py": (
        [
            "R26",
            "R14",
            "R_VAR",
        ],  # R14: _internal_val never in @update_ff; R_VAR: no prefix
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
        ],
    ),
    # --- R27: CalleeIfcCL without rdy ---
    "bad_r27_no_rdy.py": (
        ["R27"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR: variable lacks prefix ---
    "bad_r_var_prefix.py": (
        [
            "R_VAR",
            "R14",
        ],  # R14: counter/temp_val/_internal never in @update_ff
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR: name collision (_state_a vs state_a) ---
    "bad_rvar_name_collision.py": (
        ["R_VAR"],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR: multi-context (state_ written in callee AND update_ff else) ---
    "bad_rvar_multi_context.py": (
        ["R_VAR"],  # R15, R19 also fire but are side effects
        [
            "R14",
            "R14a",
            "R14b",
            "R16",
            "R18",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR: next_ prefix but written in callee method ---
    "bad_rvar_next_in_callee.py": (
        ["R_VAR"],  # R19 also fires (next_ in callee = warning)
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR: pending_ prefix but ONLY written in @update_ff ---
    "bad_rvar_pending_only_ff.py": (
        ["R_VAR"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- SM checker arm: placeholder-None waiver ---
    "good_rvar_placeholder_none.py": (
        ["R14"],  # waiver honored: no R_VAR. R14 cascade:
        # the minimal fixture's placeholder member has no
        # @update_ff writes through it (the real gshare
        # chkpt does), so R14 classifies it as state.
        ["R05", "R14a", "R14b", "R15", "R16", "R17", "R18", "R19", "R20", "R21", "R22", "R23", "R24", "R26", "R27", "R28", "R30", "R31", "R32", "R33", "R34", "R37", "R_FV01", "R_FV02", "R_FV03", "R_FV04", "R_FV05", "R_FV06", "R_FV07", "R_FV08", "R_FV09", "R_FV10", "R_FV11", "R_FV12", "R_VAR", "R29"],
    ),
    "bad_rvar_placeholder_none_noallow.py": (
        ["R_VAR", "R14"],  # same shape, no waiver comment:
        # R_VAR fires (R14 cascade as above)
        ["R05", "R14a", "R14b", "R15", "R16", "R17", "R18", "R19", "R20", "R21", "R22", "R23", "R24", "R26", "R27", "R28", "R30", "R31", "R32", "R33", "R34", "R37", "R_FV01", "R_FV02", "R_FV03", "R_FV04", "R_FV05", "R_FV06", "R_FV07", "R_FV08", "R_FV09", "R_FV10", "R_FV11", "R_FV12"],
    ),
    # --- Good: proper next_ usage (update_once writer, update_ff commit) ---
    "good_rvar_next_proper.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- Good: proper state_ usage (only in @update_ff) ---
    "good_rvar_state_proper.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- Good: pending_ with clear in @update_ff else (back to init) ---
    "good_rvar_pending_clear.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R17: reset value differs from construct initial ---
    "bad_r17_wrong_reset_value.py": (
        ["R17"],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R17: next_ variable missing from @update_ff reset ---
    "bad_r17_next_missing_reset.py": (
        ["R17"],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- Good: R14a clear with construct initial value ---
    "good_r14a_clear_initial.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R_VAR / R15 overlap: "other" prefix written outside @update_ff ---
    # R_VAR should fire; R15 should NOT (R_VAR resolves first).
    # R19 also fires because _bad_var is written in a callee method.
    "bad_r15_rvar_overlap.py": (
        [
            "R_VAR",
            "R19",
            "R14",
        ],  # R14 fires: _bad_var never written in @update_ff
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R29: exported interfaces should not trigger R29 ---
    "good_r29_exported.py": (
        [],  # No violations expected (exported interfaces)
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R30: sub-component interfaces not exposed ---
    "bad_r30_interface_composition.py": (
        ["R30"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
        # Note: R20, R27, R29 may fire due to incomplete interface wiring in test
    ),
    # --- R30: good case (interfaces properly exposed) ---
    "good_r30_interface_composition.py": (
        [],  # No R30 violations expected
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R31: component parameters without cfg prefix ---
    "bad_r31_cfg_prefix.py": (
        ["R31"],  # Primary target
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R31: good case (parameters have cfg prefix) ---
    "good_r31_cfg_prefix.py": (
        [],  # No R31 violations expected
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- R32: external function calls ---
    "bad_r32_external_calls.py": (
        ["R17", "R31", "R32"],  # Primary target plus expected violations
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- Helper function test cases ---
    # R14: State written through helper in multiple @update_ff
    "bad_r14_helper_multi_writer.py": (
        ["R14", "R31"],  # Primary target plus expected violations
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # R14: State written through multi-level helper chain
    "bad_r14_helper_chain.py": (
        ["R14", "R31"],  # Primary target plus expected violations
        [
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # R15: State written in helper from @update_once
    "bad_r15_helper_outside_ff.py": (
        [
            "R14",
            "R15",
            "R27",
            "R31",
        ],  # Primary target plus expected violations
        [
            "R14a",
            "R14b",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # R19: Non-pending var written in helper from CalleeIfcCL
    "bad_r19_helper_in_callee.py": (
        ["R15", "R19", "R27"],  # Primary target plus expected violations
        [
            "R14",
            "R14a",
            "R14b",
            "R16",
            "R18",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R31",
        ],
    ),
    # Good: Proper helper usage
    "good_helper_usage.py": (
        ["R17", "R27", "R31"],  # Expected: multiple rules flagged
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
        ],
    ),
    # --- Checker fixes (2026-08-11 plan-set, Class 2) ---
    # Item 1: is_suppressed scans the full statement span. The waiver is on
    # the closing-paren line BELOW the reported call line; R32 must be
    # suppressed (old checker only scanned line + 1 above).
    "good_r32_span_suppress.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # R32 exemptions (2026-11-02 plan-set, cache audit): a built-in exception
    # constructor is not "an external function not defined in construct".
    "good_r32_builtin_exception.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # R32 exemption: s._cfg_foo() / s.cfg_foo() is a config-injected callable,
    # not external code (and not state).
    "good_r32_cfg_callable.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # Item 4: R_FV08 _BUILTINS includes any()/all(). Neither may be flagged
    # as an unknown function in @update_ff.
    "good_fv08_any_all_builtins.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # Item 6: R33 must not treat dict-key string literals (subscript slices
    # like entry["paddr"]) as assigned string values.
    "good_r33_dict_key_subscript.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # Item 7: cfg vars assigned inside if/else bodies must register as cfg_
    # variables so range(s.cfg_*) is a provably-constant bound (R_FV02).
    "good_cfg_if_else_registration.py": (
        [],
        [
            "R14",
            "R14a",
            "R14b",
            "R15",
            "R16",
            "R18",
            "R19",
            "R20",
            "R21",
            "R22",
            "R23",
            "R24",
            "R26",
            "R17",
            "R27",
            "R28",
            "R30",
            "R31",
            "R32",
            "R33",
            "R34",
            "R37",
            "R_VAR",
            "R_FV02",
            "R_FV08",
            "R_FV12",
        ],
    ),
    # --- Checker fixes (2026-11-02 plan-set P0) ---
    # R_FV08: a construct-local helper marked `# cl_check: const_func` is a
    # pure constant factory (R_FV12's contract) — calling it from @update_ff
    # must not be reported as an impure helper call.
    "good_fv08_const_func.py": (
        [],
        ALL_RULE_NAMES,
    ),
    # R17: two copies of the same ListComp initializer are the same value, so
    # the reset assignment matches and R17 must not fire.  R_FV12/R_FV04 still
    # (correctly) report the raw comprehensions — that is the ITLB shape the
    # const_func factories remove in P2.
    "good_r17_listcomp_reset.py": (
        ["R_FV04", "R_FV12"],
        [r for r in ALL_RULE_NAMES if r not in ("R_FV04", "R_FV12")],
    ),
    # R_FV10: an *lru*-named recency counter is not a permutation array —
    # warning only (see EXPECTED_WARNING_CASES), never the permutation ERROR.
    "good_fv10_counter_lru.py": (
        [],
        [r for r in ALL_RULE_NAMES if r != "R_FV10"],
    ),
}

# Rules that must fire as WARNINGS only.  A listed rule reported with severity
# "error" fails the case: these fixtures exercise the warning shape of a rule
# and must never see its blocking shape.
EXPECTED_WARNING_CASES: Dict[str, List[str]] = {
    # R_FV10 on a name-only *lru*/*mru* match whose initializer is not a
    # permutation: "recency-counter structure, not a permutation".
    "good_fv10_counter_lru.py": ["R_FV10"],
}


def get_fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"


def run_tests() -> bool:
    """Run all test cases and report results."""
    fixtures_dir = get_fixtures_dir()
    checker = CLChecker()

    all_passed = True
    total_tests = 0
    passed_tests = 0

    print("=" * 70)
    print("CL Checker - Test Suite")
    print("=" * 70)

    for fixture_name, (expected_rules, unexpected_rules) in sorted(
        TEST_CASES.items()
    ):
        fixture_path = fixtures_dir / fixture_name
        total_tests += 1

        if not fixture_path.exists():
            print(f"\n[SKIP] {fixture_name} - file not found")
            continue

        violations = checker.check_file(str(fixture_path))
        found_rules = sorted({v.rule for v in violations})
        found_error_rules = {v.rule for v in violations if v.severity == "error"}

        expected_warnings = EXPECTED_WARNING_CASES.get(fixture_name, [])

        # Check expected rules (errors plus rules expected as warnings)
        expected_set = set(expected_rules) | set(expected_warnings)
        found_set = set(found_rules)
        unexpected_set = set(unexpected_rules)

        # Rules that should have fired but didn't
        missing = expected_set - found_set
        # Rules that fired unexpectedly (excluding R29 since it's heuristic-based)
        # R29 is allowed to fire on all test fixtures since they don't fully wire ifcs
        extra = (found_set & unexpected_set) - {"R29"}
        # A rule expected as a warning that is reported as an error
        wrong_severity = sorted(set(expected_warnings) & found_error_rules)

        if missing or extra or wrong_severity:
            all_passed = False
            status = "FAIL"
        else:
            passed_tests += 1
            status = "PASS"

        print(f"\n[{status}] {fixture_name}")
        print(f"       Expected: {expected_rules or 'no violations'}")
        if expected_warnings:
            print(f"       Expected warnings: {sorted(expected_warnings)}")
        print(f"       Found:    {found_rules or 'no violations'}")

        if missing:
            print(f"       MISSING:  {sorted(missing)}")
        if extra:
            print(f"       EXTRA:    {sorted(extra)}")
        if wrong_severity:
            print(
                f"       WRONG SEVERITY (expected warning, got error): "
                f"{wrong_severity}"
            )

        # Show detailed violations
        if violations:
            for v in violations[:5]:  # Show first 5
                print(
                    f"         - {v.rule} @ line {v.line}: {v.message[:60]}..."
                )
            if len(violations) > 5:
                print(f"         ... and {len(violations) - 5} more")

    print("\n" + "=" * 70)
    print(f"Results: {passed_tests}/{total_tests} passed")
    print("=" * 70)

    return all_passed


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
