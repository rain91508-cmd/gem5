"""Counterexample tests for fv_cl_rtl (§4.2, §4.3).

Validates the counterexample generation pipeline:
  - _decode_z3_value() correctly decodes Z3 Bool and BitVec model values
  - _generate_counterexample_test() produces a runnable Python test source
    string with ACTIVE state-setting, input-setting, and assertion code
    (per ADR-0004 / §4.3 — not commented-out templates)
  - The generated test source is syntactically valid Python (compile() succeeds)

These tests use a synthetic Z3 model (constructed directly via z3.Solver()
with conflicting assertions) rather than running the full prover, so they
run fast and don't depend on CL/RTL model elaboration.
"""

import pytest

from z3 import (
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, sat,
)

from fv_cl_rtl.auto.fv_config import FVConfig, StateMapping, ArraySpec, InputMapping
from fv_cl_rtl.auto.prover import (
    _decode_z3_value, _generate_counterexample_test,
    _build_flat_name_to_path_maps, _build_input_cl_to_rtl_signal_map,
)


# ---------------------------------------------------------------------------
# _decode_z3_value
# ---------------------------------------------------------------------------

class TestDecodeZ3Value:
    """Verify _decode_z3_value on concrete Z3 values."""

    def test_decode_bool_true(self):
        assert _decode_z3_value(BoolVal(True)) == "True"

    def test_decode_bool_false(self):
        assert _decode_z3_value(BoolVal(False)) == "False"

    def test_decode_bitvec_zero(self):
        # 0 → "0x0"
        assert _decode_z3_value(BitVecVal(0, 8)) == "0x0"

    def test_decode_bitvec_small(self):
        # 255 → "0xFF"
        assert _decode_z3_value(BitVecVal(255, 8)) == "0xFF"

    def test_decode_bitvec_large(self):
        # 16-bit value 0x1234
        assert _decode_z3_value(BitVecVal(0x1234, 16)) == "0x1234"


# ---------------------------------------------------------------------------
# _build_flat_name_to_path_maps
# ---------------------------------------------------------------------------

class TestBuildPathMaps:
    """Verify flat-name → attribute-path conversion for scalar and array state."""

    def test_scalar_state(self):
        config = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[
                StateMapping(cl_name="head", rtl_name="head", width=3),
            ],
            array_specs=[],
            input_mappings=[],
        )
        cl_paths, rtl_paths = _build_flat_name_to_path_maps(config)
        assert cl_paths == {"head": "head"}
        assert rtl_paths == {"head": "head"}

    def test_scalar_state_different_names(self):
        config = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[
                StateMapping(cl_name="_state_head", rtl_name="head", width=3),
            ],
            array_specs=[],
            input_mappings=[],
        )
        cl_paths, rtl_paths = _build_flat_name_to_path_maps(config)
        assert cl_paths == {"_state_head": "_state_head"}
        assert rtl_paths == {"_state_head": "head"}

    def test_2d_array_state(self):
        aspec = ArraySpec(
            cl_name="_state_entries", rtl_name="entries",
            dim1=2, dim2=2,
            fields=["valid", "tag"],
            field_widths={"valid": 0, "tag": 4},
        )
        config = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[
                StateMapping(cl_name="_state_entries", rtl_name="entries",
                             width=0, is_array=True, array_spec="_state_entries"),
            ],
            array_specs=[aspec],
            input_mappings=[],
        )
        cl_paths, rtl_paths = _build_flat_name_to_path_maps(config)
        assert cl_paths["_state_entries_0_0_valid"] == "_state_entries[0][0].valid"
        assert cl_paths["_state_entries_1_1_tag"] == "_state_entries[1][1].tag"
        assert rtl_paths["_state_entries_0_0_valid"] == "entries[0][0].valid"
        assert rtl_paths["_state_entries_1_1_tag"] == "entries[1][1].tag"

    def test_1d_array_state_degenerate(self):
        aspec = ArraySpec(
            cl_name="_state_free_head", rtl_name="free_head",
            dim1=4, dim2=1,
            fields=["ptr"],
            field_widths={"ptr": 3},
        )
        config = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[
                StateMapping(cl_name="_state_free_head", rtl_name="free_head",
                             width=3, is_array=True, array_spec="_state_free_head"),
            ],
            array_specs=[aspec],
            input_mappings=[],
        )
        cl_paths, rtl_paths = _build_flat_name_to_path_maps(config)
        # dim2=1 → omit the j index
        assert cl_paths["_state_free_head_0_ptr"] == "_state_free_head[0].ptr"
        assert rtl_paths["_state_free_head_3_ptr"] == "free_head[3].ptr"


# ---------------------------------------------------------------------------
# _generate_counterexample_test (scalar-state synthetic model)
# ---------------------------------------------------------------------------

def _mk_synthetic_counterexample():
    """Build a synthetic Z3 model + state/input dicts for counterexample gen.

    Constructs a tiny "mismatch" scenario:
      - shared state: head (8-bit BitVec)
      - shared inputs: push_val (Bool)
      - cl_next_state["head"] and rtl_next_state["head"] are forced to differ

    Returns: (model, shared_inputs, shared_state, cl_state, rtl_state,
              cl_next_state, rtl_next_state, mismatched_keys)
    """
    cl_head = BitVec("cl_head", 8)
    rtl_head = BitVec("rtl_head", 8)
    cl_next_head = BitVec("cl_next_head", 8)
    rtl_next_head = BitVec("rtl_next_head", 8)
    inp_push_val = Bool("inp_push_val")

    s = Solver()
    s.add(cl_head == 0x10)
    s.add(rtl_head == 0x10)
    s.add(cl_next_head == 0x11)
    s.add(rtl_next_head == 0x22)
    s.add(inp_push_val == True)
    assert s.check() == sat
    model = s.model()

    shared_state = {"head": cl_head}
    shared_inputs = {"push_val": inp_push_val}
    cl_state = {"head": cl_head}
    rtl_state = {"head": rtl_head}
    cl_next_state = {"head": cl_next_head}
    rtl_next_state = {"head": rtl_next_head}
    mismatched_keys = ["head"]

    return (
        model, shared_inputs, shared_state,
        cl_state, rtl_state, cl_next_state, rtl_next_state, mismatched_keys,
    )


def _mk_synthetic_config():
    """Build a minimal FVConfig for counterexample generation."""
    return FVConfig(
        cl_class_path="o3.fake_cl.FakeCL",
        rtl_class_path="o3_rtl.fake_rtl.FakeRTL",
        params={"cfg_depth": 4},
        state_mappings=[
            StateMapping(cl_name="head", rtl_name="head", width=8),
        ],
        array_specs=[],
        input_mappings=[
            InputMapping(cl_method="push",
                         rtl_signals={"push_val_in": "push_val"}),
        ],
        output_mappings=[],
    )


class TestGenerateCounterexampleTest:
    """Verify _generate_counterexample_test produces a valid test source."""

    def setup_method(self, method):
        (
            self.model, self.shared_inputs, self.shared_state,
            self.cl_state, self.rtl_state,
            self.cl_next_state, self.rtl_next_state,
            self.mismatched_keys,
        ) = _mk_synthetic_counterexample()
        self.config = _mk_synthetic_config()
        self.test_src = _generate_counterexample_test(
            self.model, self.config,
            self.shared_inputs, self.shared_state,
            self.cl_state, self.rtl_state,
            self.cl_next_state, self.rtl_next_state,
            self.mismatched_keys,
        )

    def test_returns_nonempty_string(self):
        assert isinstance(self.test_src, str)
        assert len(self.test_src) > 0

    def test_source_is_valid_python(self):
        compile(self.test_src, "<counterexample_test>", "exec")

    def test_source_contains_imports(self):
        assert "from pymtl3 import" in self.test_src
        assert "from o3.fake_cl import FakeCL" in self.test_src
        assert "from o3_rtl.fake_rtl import FakeRTL" in self.test_src

    def test_source_contains_test_function(self):
        assert "def test_counterexample(" in self.test_src

    def test_source_contains_model_instantiation(self):
        assert "cl.elaborate()" in self.test_src
        assert "rtl.elaborate()" in self.test_src
        assert "cl.sim_reset()" in self.test_src
        assert "rtl.sim_reset()" in self.test_src

    def test_source_contains_active_cl_state_assignment(self):
        # CL pre-state: active `cl.head = 0x10` (not just a comment)
        assert "cl.head = 0x10" in self.test_src

    def test_source_contains_active_rtl_state_assignment(self):
        # RTL pre-state: active `rtl.head @= 0x10` (not just a comment)
        assert "rtl.head @= 0x10" in self.test_src

    def test_source_contains_active_input_assignment(self):
        # RTL input: active `rtl.push_val_in @= True` (not just a comment)
        assert "rtl.push_val_in @= True" in self.test_src

    def test_source_contains_sim_tick(self):
        assert "cl.sim_tick()" in self.test_src
        assert "rtl.sim_tick()" in self.test_src

    def test_source_contains_active_assertion(self):
        # Active assertion (not commented out): `assert cl.head == rtl.head, ...`
        # The assertion must NOT be prefixed with `#` (which would comment it out)
        assert "assert cl.head == rtl.head" in self.test_src

    def test_source_assertion_not_commented_out(self):
        # The assertion line must not start with `#` (commented out)
        for line in self.test_src.split("\n"):
            stripped = line.lstrip()
            if stripped.startswith("assert cl.head == rtl.head"):
                return  # Found an active (uncommented) assertion
        pytest.fail("No active (uncommented) assertion for 'head' found")

    def test_source_contains_mismatched_field_values(self):
        # The mismatch comment should show CL=0x11, RTL=0x22
        assert "0x11" in self.test_src
        assert "0x22" in self.test_src

    def test_source_contains_fallback_note(self):
        # Per ADR-0004, the test should include a note about the
        # directly-settable-state limitation
        assert "AttributeError" in self.test_src or "directly settable" in self.test_src
