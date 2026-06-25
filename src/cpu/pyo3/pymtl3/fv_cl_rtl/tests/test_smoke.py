"""Smoke tests for the fv_cl_rtl API surface (§4.2).

Validates the basic plumbing:
  - FVConfig.load() succeeds on the bundled BTB and StorageManager configs
  - FVConfig fields are populated (state_mappings, array_specs, etc.)
  - get_shared_state_names() / get_array_spec_dict() / get_field_widths()
    return non-empty data
  - ProofResult dataclass is constructible

These tests do NOT run the Z3 solver — they verify the config-loading
contract that everything downstream depends on. Running the full proof
is the job of test_translator.py and test_counterexample.py.
"""

import os

import pytest

from fv_cl_rtl.auto.fv_config import (
    FVConfig, ArraySpec, StateMapping, InputMapping, OutputMapping,
)
from fv_cl_rtl.auto.prover import ProofResult
from fv_cl_rtl.auto.schema import FieldSpec, StateSchema


# ---------------------------------------------------------------------------
# FVConfig.load()
# ---------------------------------------------------------------------------

class TestFVConfigLoad:
    """Verify FVConfig.load() on the bundled config files."""

    def test_load_btb_config(self, btb_fv_config_path):
        config = FVConfig.load(btb_fv_config_path)
        assert config.cl_class_path == "o3.btb_cl.BTBCL"
        assert config.rtl_class_path == "o3_rtl.btb_rtl.BTBRTL"
        # BTB has 2 state arrays (_state_entries, _state_lru)
        assert len(config.state_mappings) == 2
        # 4 array specs: _state_entries, _state_lru, _next_entries, _next_lru
        assert len(config.array_specs) == 4
        # 3 input mappings (access, update, flush)
        assert len(config.input_mappings) == 3
        # 3 output mappings (per ADR-0006)
        assert len(config.output_mappings) == 3

    def test_load_storage_manager_config(self, storage_manager_fv_config_path):
        config = FVConfig.load(storage_manager_fv_config_path)
        assert config.cl_class_path.startswith("o3.")
        assert config.rtl_class_path.startswith("o3_rtl.")
        assert len(config.state_mappings) >= 1
        assert len(config.input_mappings) >= 1

    def test_load_missing_file_raises(self, tmp_path):
        bad = tmp_path / "no_such_config.py"
        with pytest.raises((FileNotFoundError, ValueError)):
            FVConfig.load(str(bad))

    def test_load_config_without_CONFIG_dict_raises(self, tmp_path):
        bad = tmp_path / "empty_config.py"
        bad.write_text("# no CONFIG dict here\nx = 1\n")
        with pytest.raises(ValueError, match="CONFIG"):
            FVConfig.load(str(bad))


# ---------------------------------------------------------------------------
# FVConfig accessors
# ---------------------------------------------------------------------------

class TestFVConfigAccessors:
    """Verify the get_* helper methods on FVConfig."""

    def test_btb_shared_state_names_nonempty(self, btb_fv_config_path):
        config = FVConfig.load(btb_fv_config_path)
        names = config.get_shared_state_names()
        # Only _state_entries and _state_lru are in state_mappings (not
        # _next_* — those are intermediates). 2 sets * 2 ways * 9 fields
        # for entries + 2 sets * 2 ways * 1 field for lru = 36 + 4 = 40.
        assert len(names) == 40, f"Expected 40 shared state names, got {len(names)}"
        # Names use the CL-side cl_name prefix (_state_entries, _state_lru)
        assert "_state_entries_0_0_valid" in names
        assert "_state_entries_1_1_tag" in names
        assert "_state_lru_0_0_way" in names

    def test_btb_array_spec_dict(self, btb_fv_config_path):
        config = FVConfig.load(btb_fv_config_path)
        specs = config.get_array_spec_dict()
        # Both cl_name and rtl_name keys should be present for each spec
        assert "_state_entries" in specs
        assert "entries" in specs
        dim1, dim2, fields = specs["entries"]
        assert dim1 == 2
        assert dim2 == 2
        assert "valid" in fields
        assert "tag" in fields
        assert len(fields) == 9

    def test_btb_field_widths(self, btb_fv_config_path):
        config = FVConfig.load(btb_fv_config_path)
        widths = config.get_field_widths()
        assert widths["valid"] == 0       # Bool
        assert widths["tag"] == 4         # cfg_tag_bits
        assert widths["target"] == 8      # cfg_addr_bits
        assert widths["branch_type"] == 3

    def test_btb_params(self, btb_fv_config_path):
        config = FVConfig.load(btb_fv_config_path)
        assert config.params["cfg_num_entries"] == 4
        assert config.params["cfg_assoc"] == 2
        assert config.params["cfg_tag_bits"] == 4


# ---------------------------------------------------------------------------
# Dataclass construction (no file I/O)
# ---------------------------------------------------------------------------

class TestDataclasses:
    """Verify the config dataclasses can be constructed directly."""

    def test_array_spec_flat_name_2d(self):
        aspec = ArraySpec(
            cl_name="entries", rtl_name="entries",
            dim1=2, dim2=2,
            fields=["valid", "tag"],
            field_widths={"valid": 0, "tag": 4},
        )
        assert aspec.flat_name(0, 0, "valid") == "entries_0_0_valid"
        assert aspec.flat_name(1, 1, "tag") == "entries_1_1_tag"

    def test_array_spec_flat_name_1d_degenerate(self):
        # dim2=1 → omit the j index (matches the 1D access style)
        aspec = ArraySpec(
            cl_name="head", rtl_name="head",
            dim1=4, dim2=1,
            fields=["ptr"],
            field_widths={"ptr": 3},
        )
        assert aspec.flat_name(0, 0, "ptr") == "head_0_ptr"
        assert aspec.flat_name(3, 0, "ptr") == "head_3_ptr"

    def test_state_mapping_scalar(self):
        sm = StateMapping(cl_name="count", rtl_name="count", width=3)
        assert sm.is_array is False
        assert sm.array_spec is None

    def test_output_mapping_defaults(self):
        om = OutputMapping(
            cl_method="access_req",
            return_fields={"hit": "hit_out"},
        )
        assert om.rtl_val is None
        assert om.rtl_rdy is None
        assert om.method_args == {}

    def test_proof_result_constructible(self):
        r = ProofResult(status="proven", message="ok")
        assert r.status == "proven"
        assert r.counterexample is None
        assert r.counterexample_test is None
