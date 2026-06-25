"""Redundant state invariants tests for fv_cl_rtl (§4.7 / ADR-0008).

Validates the redundant-flag proof GOAL mechanism:
  - FVConfig.redundant_state_invariants field exists and parses from dict
  - _resolve_redundant_array_spec finds specs by cl_name / rtl_name / stripped
  - _collect_array_field_terms collects the right flat-named Z3 terms
  - The four registered builders (any_valid, all_valid, count_eq, range_eq)
    construct correct Z3 expressions over shared state
  - _build_redundant_state_goals returns (spec, goal) pairs, skips missing
    rtl_signal entries, and raises ValueError on unknown defining_expr
  - End-to-end: a drifting flag is caught as a counterexample; a correct
    flag is proven.
"""

import pytest

from z3 import (
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, If, Implies,
    sat, unsat, simplify,
)

from fv_cl_rtl.auto.fv_config import FVConfig, StateMapping, ArraySpec, InputMapping
from fv_cl_rtl.auto.prover import (
    _resolve_redundant_array_spec,
    _collect_array_field_terms,
    _build_redundant_any_valid,
    _build_redundant_all_valid,
    _build_redundant_count_eq,
    _build_redundant_range_eq,
    _build_redundant_state_goals,
    _REDUNDANT_FLAG_BUILDERS,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entries_config(
    dim1=2, dim2=2, params=None, redundant=None,
) -> FVConfig:
    """Build a small FVConfig with a 2D `_state_entries` array of valid bits."""
    aspec = ArraySpec(
        cl_name="_state_entries", rtl_name="entries",
        dim1=dim1, dim2=dim2,
        fields=["valid"],
        field_widths={"valid": 0},
    )
    return FVConfig(
        cl_class_path="o3.x.X",
        rtl_class_path="o3_rtl.x.X",
        params=params or {},
        state_mappings=[
            StateMapping(cl_name="_state_entries", rtl_name="entries",
                         width=0, is_array=True, array_spec="_state_entries"),
        ],
        array_specs=[aspec],
        input_mappings=[],
        redundant_state_invariants=redundant or [],
    )


def _make_shared_state_for_entries(dim1=2, dim2=2) -> dict:
    """Build a dict of Z3 Bool variables matching the flat_name convention."""
    aspec = ArraySpec(
        cl_name="_state_entries", rtl_name="entries",
        dim1=dim1, dim2=dim2,
        fields=["valid"],
        field_widths={"valid": 0},
    )
    state = {}
    for i in range(dim1):
        for j in range(dim2):
            state[aspec.flat_name(i, j, "valid")] = Bool(f"v_{i}_{j}")
    return state


# ---------------------------------------------------------------------------
# FVConfig field
# ---------------------------------------------------------------------------

class TestFVConfigRedundantField:
    """Verify the FVConfig field exists and parses correctly."""

    def test_default_empty_list(self):
        config = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[],
            array_specs=[],
            input_mappings=[],
        )
        assert config.redundant_state_invariants == []

    def test_from_dict_parses_entries(self):
        d = {
            "cl_class_path": "o3.x.X",
            "rtl_class_path": "o3_rtl.x.X",
            "params": {},
            "state_mappings": [],
            "array_specs": [],
            "input_mappings": [],
            "redundant_state_invariants": [
                {
                    "rtl_signal": "valid_dirty",
                    "defining_expr": "any_valid",
                    "array": "_state_entries",
                    "field": "valid",
                    "description": "valid_dirty == any(entries[i].valid)",
                },
            ],
        }
        config = FVConfig.from_dict(d)
        assert len(config.redundant_state_invariants) == 1
        assert config.redundant_state_invariants[0]["rtl_signal"] == "valid_dirty"
        assert config.redundant_state_invariants[0]["defining_expr"] == "any_valid"

    def test_from_dict_default_when_absent(self):
        d = {
            "cl_class_path": "o3.x.X",
            "rtl_class_path": "o3_rtl.x.X",
            "params": {},
            "state_mappings": [],
            "array_specs": [],
            "input_mappings": [],
        }
        config = FVConfig.from_dict(d)
        assert config.redundant_state_invariants == []


# ---------------------------------------------------------------------------
# _resolve_redundant_array_spec
# ---------------------------------------------------------------------------

class TestResolveRedundantArraySpec:
    """Verify ArraySpec lookup by cl_name / rtl_name / stripped."""

    def test_lookup_by_cl_name(self):
        config = _make_entries_config()
        aspec = _resolve_redundant_array_spec("_state_entries", config)
        assert aspec is not None
        assert aspec.cl_name == "_state_entries"

    def test_lookup_by_rtl_name(self):
        config = _make_entries_config()
        aspec = _resolve_redundant_array_spec("entries", config)
        assert aspec is not None
        assert aspec.rtl_name == "entries"

    def test_lookup_by_stripped_name(self):
        config = _make_entries_config()
        aspec = _resolve_redundant_array_spec("state_entries", config)
        assert aspec is not None

    def test_lookup_missing_returns_none(self):
        config = _make_entries_config()
        aspec = _resolve_redundant_array_spec("nonexistent", config)
        assert aspec is None


# ---------------------------------------------------------------------------
# _collect_array_field_terms
# ---------------------------------------------------------------------------

class TestCollectArrayFieldTerms:
    """Verify term collection uses ArraySpec.flat_name correctly."""

    def test_collects_all_terms_2d(self):
        config = _make_entries_config(dim1=2, dim2=2)
        state = _make_shared_state_for_entries(dim1=2, dim2=2)
        aspec = config.array_specs[0]
        terms = _collect_array_field_terms(state, aspec, "valid")
        assert len(terms) == 4  # 2*2

    def test_collects_all_terms_1d(self):
        config = _make_entries_config(dim1=4, dim2=1)
        aspec = config.array_specs[0]
        state = {}
        for i in range(4):
            state[aspec.flat_name(i, 0, "valid")] = Bool(f"v_{i}")
        terms = _collect_array_field_terms(state, aspec, "valid")
        assert len(terms) == 4

    def test_skips_missing_terms(self):
        config = _make_entries_config(dim1=2, dim2=2)
        # Only populate one element — others should be skipped
        aspec = config.array_specs[0]
        state = {aspec.flat_name(0, 0, "valid"): Bool("v_00")}
        terms = _collect_array_field_terms(state, aspec, "valid")
        assert len(terms) == 1


# ---------------------------------------------------------------------------
# Builder: any_valid
# ---------------------------------------------------------------------------

class TestBuildRedundantAnyValid:
    """Verify any_valid builder constructs an OR-reduction."""

    def test_returns_or_of_all_terms(self):
        config = _make_entries_config(dim1=2, dim2=2)
        state = _make_shared_state_for_entries(dim1=2, dim2=2)
        spec = {"array": "_state_entries", "field": "valid"}
        expr = _build_redundant_any_valid(state, config, spec)
        # expr should be Or(v_0_0, v_0_1, v_1_0, v_1_1)
        # Verify by substituting all False → False, one True → True
        s_all_false = Solver()
        s_all_false.add(expr)
        for v in state.values():
            s_all_false.add(v == BoolVal(False))
        assert s_all_false.check() == unsat  # OR of all False is False
        s_one_true = Solver()
        s_one_true.add(expr)
        s_one_true.add(state["_state_entries_0_0_valid"] == BoolVal(True))
        for k, v in state.items():
            if k != "_state_entries_0_0_valid":
                s_one_true.add(v == BoolVal(False))
        assert s_one_true.check() == sat  # one True → OR is True

    def test_missing_array_returns_false(self, capsys):
        config = _make_entries_config()
        state = _make_shared_state_for_entries()
        spec = {"array": "no_such_array", "field": "valid"}
        expr = _build_redundant_any_valid(state, config, spec)
        # Should be BoolVal(False)
        s = Solver()
        s.add(expr)
        s.add(BoolVal(True))
        assert s.check() == unsat  # False ∧ True → unsat
        captured = capsys.readouterr()
        assert "not found in config.array_specs" in captured.out

    def test_no_terms_returns_false(self, capsys):
        config = _make_entries_config(dim1=2, dim2=2)
        # Empty state — no matching terms
        spec = {"array": "_state_entries", "field": "valid"}
        expr = _build_redundant_any_valid({}, config, spec)
        s = Solver()
        s.add(expr)
        s.add(BoolVal(True))
        assert s.check() == unsat
        captured = capsys.readouterr()
        assert "no state vars found" in captured.out


# ---------------------------------------------------------------------------
# Builder: all_valid
# ---------------------------------------------------------------------------

class TestBuildRedundantAllValid:
    """Verify all_valid builder constructs an AND-reduction."""

    def test_returns_and_of_all_terms(self):
        config = _make_entries_config(dim1=2, dim2=2)
        state = _make_shared_state_for_entries(dim1=2, dim2=2)
        spec = {"array": "_state_entries", "field": "valid"}
        expr = _build_redundant_all_valid(state, config, spec)
        # AND of all True → True
        s_all_true = Solver()
        s_all_true.add(Not(expr))
        for v in state.values():
            s_all_true.add(v == BoolVal(True))
        assert s_all_true.check() == unsat  # Not(AND of True) → unsat
        # AND with one False → False
        s_one_false = Solver()
        s_one_false.add(expr)
        for k, v in state.items():
            if k == "_state_entries_0_0_valid":
                s_one_false.add(v == BoolVal(False))
            else:
                s_one_false.add(v == BoolVal(True))
        assert s_one_false.check() == unsat


# ---------------------------------------------------------------------------
# Builder: count_eq
# ---------------------------------------------------------------------------

class TestBuildRedundantCountEq:
    """Verify count_eq builder constructs (count == constant)."""

    def test_count_equals_constant_true(self):
        config = _make_entries_config(dim1=4, dim2=1, params={"cfg_depth": 4})
        aspec = config.array_specs[0]
        state = {aspec.flat_name(i, 0, "valid"): Bool(f"v_{i}")
                 for i in range(4)}
        spec = {"array": "_state_entries", "field": "valid",
                "constant": "cfg_depth"}
        expr = _build_redundant_count_eq(state, config, spec)
        # Set all 4 valid → count == 4 → expr True
        s = Solver()
        s.add(Not(expr))
        for v in state.values():
            s.add(v == BoolVal(True))
        assert s.check() == unsat  # Not(True) → unsat

    def test_count_equals_constant_false_when_count_differs(self):
        config = _make_entries_config(dim1=4, dim2=1, params={"cfg_depth": 4})
        aspec = config.array_specs[0]
        state = {aspec.flat_name(i, 0, "valid"): Bool(f"v_{i}")
                 for i in range(4)}
        spec = {"array": "_state_entries", "field": "valid",
                "constant": "cfg_depth"}
        expr = _build_redundant_count_eq(state, config, spec)
        # Set only 3 valid → count == 3 != 4 → expr False
        s = Solver()
        s.add(expr)
        keys = list(state.keys())
        for i, k in enumerate(keys):
            s.add(state[k] == BoolVal(i != 0))  # one False, three True
        assert s.check() == unsat  # expr False → unsat

    def test_count_eq_with_int_constant(self):
        config = _make_entries_config(dim1=2, dim2=1)
        aspec = config.array_specs[0]
        state = {aspec.flat_name(i, 0, "valid"): Bool(f"v_{i}")
                 for i in range(2)}
        spec = {"array": "_state_entries", "field": "valid", "constant": 1}
        expr = _build_redundant_count_eq(state, config, spec)
        # Exactly one True → count == 1 → expr True
        s = Solver()
        s.add(Not(expr))
        s.add(state[aspec.flat_name(0, 0, "valid")] == BoolVal(True))
        s.add(state[aspec.flat_name(1, 0, "valid")] == BoolVal(False))
        assert s.check() == unsat


# ---------------------------------------------------------------------------
# Builder: range_eq
# ---------------------------------------------------------------------------

class TestBuildRedundantRangeEq:
    """Verify range_eq builder constructs (min <= field < max)."""

    def test_in_range_true(self):
        config = _make_entries_config()
        # Use a BitVec scalar in shared state
        head = BitVec("head", 4)
        state = {"head": head}
        spec = {"field": "head", "min": 0, "max": 8}
        expr = _build_redundant_range_eq(state, config, spec)
        s = Solver()
        s.add(Not(expr))
        s.add(head == BitVecVal(5, 4))
        assert s.check() == unsat  # 0 <= 5 < 8 → expr True → Not True unsat

    def test_out_of_range_false(self):
        config = _make_entries_config()
        head = BitVec("head", 4)
        state = {"head": head}
        spec = {"field": "head", "min": 0, "max": 8}
        expr = _build_redundant_range_eq(state, config, spec)
        s = Solver()
        s.add(expr)
        s.add(head == BitVecVal(10, 4))
        assert s.check() == unsat  # 10 >= 8 → expr False

    def test_param_name_resolves(self):
        config = _make_entries_config(params={"cfg_depth": 8})
        head = BitVec("head", 4)
        state = {"head": head}
        spec = {"field": "head", "min": 0, "max": "cfg_depth"}
        expr = _build_redundant_range_eq(state, config, spec)
        s = Solver()
        s.add(Not(expr))
        s.add(head == BitVecVal(7, 4))
        assert s.check() == unsat  # 0 <= 7 < 8 → True

    def test_missing_field_returns_false(self, capsys):
        config = _make_entries_config()
        spec = {"field": "missing_field", "min": 0, "max": 8}
        expr = _build_redundant_range_eq({}, config, spec)
        s = Solver()
        s.add(expr)
        s.add(BoolVal(True))
        assert s.check() == unsat
        captured = capsys.readouterr()
        assert "not found in shared state" in captured.out


# ---------------------------------------------------------------------------
# _build_redundant_state_goals
# ---------------------------------------------------------------------------

class TestBuildRedundantStateGoals:
    """Verify the top-level goal builder returns (spec, goal) pairs."""

    def test_empty_config_returns_empty(self):
        config = _make_entries_config()
        pairs = _build_redundant_state_goals({}, {}, config)
        assert pairs == []

    def test_returns_spec_goal_pairs(self):
        config = _make_entries_config(
            dim1=2, dim2=1,
            redundant=[{
                "rtl_signal": "valid_dirty",
                "defining_expr": "any_valid",
                "array": "_state_entries",
                "field": "valid",
                "description": "valid_dirty == any(...)",
            }],
        )
        state = _make_shared_state_for_entries(dim1=2, dim2=1)
        rtl_next = {"valid_dirty": Bool("rtl_valid_dirty")}
        pairs = _build_redundant_state_goals(state, rtl_next, config)
        assert len(pairs) == 1
        spec, goal = pairs[0]
        assert spec["rtl_signal"] == "valid_dirty"
        # goal should be a Z3 expression (has .sort() or is a BoolRef)
        assert hasattr(goal, "sort")

    def test_unknown_builder_raises_valueerror(self):
        config = _make_entries_config(
            redundant=[{
                "rtl_signal": "flag",
                "defining_expr": "nonexistent_builder",
                "array": "_state_entries",
                "field": "valid",
            }],
        )
        state = _make_shared_state_for_entries()
        rtl_next = {"flag": Bool("flag")}
        with pytest.raises(ValueError, match="Unknown redundant_state_invariants"):
            _build_redundant_state_goals(state, rtl_next, config)

    def test_missing_rtl_signal_skipped_with_warning(self, capsys):
        config = _make_entries_config(
            dim1=2, dim2=1,
            redundant=[{
                "rtl_signal": "missing_flag",
                "defining_expr": "any_valid",
                "array": "_state_entries",
                "field": "valid",
            }],
        )
        state = _make_shared_state_for_entries(dim1=2, dim2=1)
        rtl_next = {"other_signal": Bool("other")}
        pairs = _build_redundant_state_goals(state, rtl_next, config)
        assert pairs == []  # skipped
        captured = capsys.readouterr()
        assert "missing_flag" in captured.out
        assert "not found in rtl_next_state" in captured.out

    def test_bv_flag_vs_bool_expected_coerced(self):
        """A Bits1 RTL flag compared against a Bool expected is coerced."""
        config = _make_entries_config(
            dim1=2, dim2=1,
            redundant=[{
                "rtl_signal": "valid_dirty",
                "defining_expr": "any_valid",
                "array": "_state_entries",
                "field": "valid",
            }],
        )
        state = _make_shared_state_for_entries(dim1=2, dim2=1)
        # RTL flag is a 1-bit BitVec, expected (any_valid) is a Bool
        rtl_next = {"valid_dirty": BitVec("rtl_vd", 1)}
        pairs = _build_redundant_state_goals(state, rtl_next, config)
        assert len(pairs) == 1
        _, goal = pairs[0]
        # The goal should be a Z3 Bool (the coercion wraps it as Bool).
        # Z3 Bool sort name is "Bool" (capitalized).
        assert goal.sort().name() == "Bool"


# ---------------------------------------------------------------------------
# Builder registry
# ---------------------------------------------------------------------------

class TestRedundantFlagBuilderRegistry:
    """Verify the dispatch table is populated with the documented builders."""

    def test_registry_has_four_builders(self):
        assert set(_REDUNDANT_FLAG_BUILDERS.keys()) == {
            "any_valid", "all_valid", "count_eq", "range_eq",
        }

    def test_registry_values_are_callables(self):
        for name, fn in _REDUNDANT_FLAG_BUILDERS.items():
            assert callable(fn), f"{name} is not callable"


# ---------------------------------------------------------------------------
# End-to-end: drifting flag caught as counterexample
# ---------------------------------------------------------------------------

class TestRedundantFlagEndToEnd:
    """Verify a drifting redundant flag produces a sat counterexample,
    and a correct flag produces unsat (proven)."""

    def _setup_proof(self, flag_should_match: bool):
        """Build a minimal antecedent+goal proof for a redundant flag.

        - shared_state: 2 Bool vars (entries_0_valid, entries_1_valid)
        - rtl_next[valid_dirty]: a free Bool (the RTL flag value)
        - goal: rtl_next[valid_dirty] == any_valid(shared_state)
        - antecedent: entries_0_valid == True, entries_1_valid == False
        - if flag_should_match: also constrain rtl_next[valid_dirty] == True
          (matching the any_valid result) → unsat
        - else: constrain rtl_next[valid_dirty] == False (drift) → sat
        """
        config = _make_entries_config(
            dim1=2, dim2=1,
            redundant=[{
                "rtl_signal": "valid_dirty",
                "defining_expr": "any_valid",
                "array": "_state_entries",
                "field": "valid",
            }],
        )
        state = _make_shared_state_for_entries(dim1=2, dim2=1)
        rtl_next = {"valid_dirty": Bool("rtl_valid_dirty")}
        pairs = _build_redundant_state_goals(state, rtl_next, config)
        assert len(pairs) == 1
        _, goal = pairs[0]

        solver = Solver()
        # Antecedent: entries_0_valid=True, entries_1_valid=False
        solver.add(state["_state_entries_0_valid"] == BoolVal(True))
        solver.add(state["_state_entries_1_valid"] == BoolVal(False))
        # Flag constraint
        if flag_should_match:
            solver.add(rtl_next["valid_dirty"] == BoolVal(True))
        else:
            solver.add(rtl_next["valid_dirty"] == BoolVal(False))
        # Goal negation: we want to check if the goal can be violated
        solver.add(Not(goal))
        return solver

    def test_drifting_flag_is_counterexample(self):
        """Flag = False but any_valid = True → goal (flag == any_valid) is False,
        so Not(False) = True → sat (counterexample found)."""
        solver = self._setup_proof(flag_should_match=False)
        assert solver.check() == sat

    def test_correct_flag_is_proven(self):
        """Flag = True and any_valid = True → goal is True,
        so Not(True) = False → unsat (proven)."""
        solver = self._setup_proof(flag_should_match=True)
        assert solver.check() == unsat
