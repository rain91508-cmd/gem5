"""Schema tests for fv_cl_rtl (§4.2).

Validates the StateSchema / FieldSpec dataclasses and the
schemas_match / find_extra_rtl_state helpers. These are pure data
operations — no Z3, no model elaboration.
"""

import pytest

from fv_cl_rtl.auto.schema import (
    FieldSpec, StateSchema, schemas_match, find_extra_rtl_state,
)


def _mk_state_field(name, width):
    return FieldSpec(name=name, width=width, role="state")


def _mk_input_field(name, width):
    return FieldSpec(name=name, width=width, role="input")


def _mk_config_field(name, width):
    return FieldSpec(name=name, width=width, role="config")


# ---------------------------------------------------------------------------
# FieldSpec
# ---------------------------------------------------------------------------

class TestFieldSpec:
    def test_bool_field(self):
        f = _mk_state_field("valid", 0)
        assert f.is_bool is True
        assert f.is_array is False

    def test_bitvec_field(self):
        f = _mk_state_field("tag", 4)
        assert f.is_bool is False
        assert f.width == 4

    def test_array_field(self):
        f = FieldSpec(name="entries", width=8, role="state",
                      is_array=True, array_dims=[2, 2], array_elem_width=8)
        assert f.is_array is True
        assert f.array_dims == [2, 2]

    def test_z3_var_name(self):
        f = _mk_state_field("head", 3)
        assert f.z3_var_name() == "head"
        assert f.z3_var_name("s_") == "s_head"


# ---------------------------------------------------------------------------
# StateSchema.all_fields / *_field_names
# ---------------------------------------------------------------------------

class TestStateSchema:
    def _mk_simple_schema(self, name="TestModel"):
        state = [_mk_state_field("head", 3), _mk_state_field("tail", 3)]
        inputs = [_mk_input_field("push_val", 0)]
        config = [_mk_config_field("cfg_depth", 8)]
        return StateSchema(
            name=name,
            state_fields=state,
            input_fields=inputs,
            config_fields=config,
            reset_values={"head": 0, "tail": 0},
        )

    def test_all_fields_concatenates(self):
        s = self._mk_simple_schema()
        names = [f.name for f in s.all_fields()]
        assert names == ["head", "tail", "push_val", "cfg_depth"]

    def test_state_field_names(self):
        s = self._mk_simple_schema()
        assert s.state_field_names() == ["head", "tail"]

    def test_input_field_names(self):
        s = self._mk_simple_schema()
        assert s.input_field_names() == ["push_val"]


# ---------------------------------------------------------------------------
# schemas_match
# ---------------------------------------------------------------------------

class TestSchemasMatch:
    def test_matching_schemas(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [], [], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 3)], [], [], {})
        assert schemas_match(cl, rtl) is True

    def test_extra_rtl_state_mismatch(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [], [], {})
        rtl = StateSchema("RTL",
                          [_mk_state_field("head", 3),
                           _mk_state_field("skid_buf", 8)],
                          [], [], {})
        # Different state field sets → not a match
        assert schemas_match(cl, rtl) is False

    def test_width_mismatch(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [], [], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 4)], [], [], {})
        assert schemas_match(cl, rtl) is False

    def test_input_mismatch(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)],
                         [_mk_input_field("push_val", 0)], [], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 3)],
                          [_mk_input_field("pop_val", 0)], [], {})
        assert schemas_match(cl, rtl) is False

    def test_config_fields_ignored(self):
        # Config fields don't need to match — they're model-specific
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [],
                         [_mk_config_field("cfg_depth", 8)], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 3)], [],
                          [_mk_config_field("cfg_assoc", 2)], {})
        assert schemas_match(cl, rtl) is True


# ---------------------------------------------------------------------------
# find_extra_rtl_state
# ---------------------------------------------------------------------------

class TestFindExtraRTLState:
    def test_no_extra_state(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [], [], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 3)], [], [], {})
        extras = find_extra_rtl_state(cl, rtl)
        assert extras == []

    def test_finds_pipeline_register(self):
        cl = StateSchema("CL", [_mk_state_field("head", 3)], [], [], {})
        rtl = StateSchema("RTL",
                          [_mk_state_field("head", 3),
                           _mk_state_field("skid_buf_valid", 0),
                           _mk_state_field("skid_buf_data", 8)],
                          [], [], {})
        extras = find_extra_rtl_state(cl, rtl)
        extra_names = [f.name for f in extras]
        assert "skid_buf_valid" in extra_names
        assert "skid_buf_data" in extra_names
        assert "head" not in extra_names

    def test_cl_extra_state_ignored(self):
        # find_extra_rtl_state only reports RTL-side extras
        cl = StateSchema("CL",
                         [_mk_state_field("head", 3),
                          _mk_state_field("cl_only", 8)], [], [], {})
        rtl = StateSchema("RTL", [_mk_state_field("head", 3)], [], [], {})
        extras = find_extra_rtl_state(cl, rtl)
        assert extras == []
