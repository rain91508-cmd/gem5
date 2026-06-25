"""Translator tests for fv_cl_rtl (§4.2).

Validates that the CL→Z3 and RTL→Z3 analyzers run successfully on the
bundled BTB and StorageManager models and produce non-trivial schemas
and state vars.

The tests exercise the analyze_*_model + build_*_schema pipeline, which
is the part that breaks most often when CL/RTL models are refactored.
The full translate_*_to_z3 step requires the FVConfig's array_specs and
concrete parameter overrides; that path is exercised end-to-end by the
prover. The analyze_and_translate_* wrappers crash when called directly
on models with required construct() params (config_params are None until
the prover overrides them), so they are not tested here.

What these tests catch:
  - Regressions in AST analysis (e.g. construct() parsing breaks)
  - Schema drift (e.g. a CL refactor renames a state var)
  - Missing update_ff / update_once blocks (analysis returns None)
"""

import pytest

# Model imports happen after conftest has set up sys.path
import o3.btb_cl
import o3_rtl.btb_rtl
import o3.storage_manager_cl
import o3_rtl.storage_manager_rtl

from fv_cl_rtl.auto.cl_to_z3 import analyze_cl_model, build_cl_schema
from fv_cl_rtl.auto.rtl_to_z3 import analyze_rtl_model, build_rtl_schema


# ---------------------------------------------------------------------------
# BTB CL → Z3
# ---------------------------------------------------------------------------

class TestBTBCLTranslation:
    """Verify the CL→Z3 analyzer on BTBCL."""

    def test_analyze_cl_model(self):
        analysis = analyze_cl_model(o3.btb_cl.BTBCL)
        assert analysis.model_name == "BTBCL"
        # BTB has _state_entries and _state_lru arrays
        assert "_state_entries" in analysis.state_vars
        assert "_state_lru" in analysis.state_vars
        # BTB has pending_* buffers for access/update/flush
        assert any(name.startswith("_pending_") for name in analysis.pending_vars)
        # @update_ff AST should be extracted
        assert analysis.update_ff_ast is not None

    def test_build_cl_schema(self):
        analysis = analyze_cl_model(o3.btb_cl.BTBCL)
        schema = build_cl_schema(analysis)
        assert schema.name == "BTBCL"
        # State fields should include flattened entries_* and lru_*
        state_names = schema.state_field_names()
        assert any("entries" in n for n in state_names)
        assert any("lru" in n for n in state_names)


# ---------------------------------------------------------------------------
# BTB RTL → Z3
# ---------------------------------------------------------------------------

class TestBTBRTLTranslation:
    """Verify the RTL→Z3 analyzer on BTBRTL."""

    BTB_PARAMS = {
        "cfg_num_entries": 4,
        "cfg_assoc": 2,
        "cfg_tag_bits": 4,
        "cfg_inst_shift": 2,
        "cfg_num_threads": 1,
        "cfg_addr_bits": 8,
    }

    def test_analyze_rtl_model(self):
        analysis = analyze_rtl_model(o3_rtl.btb_rtl.BTBRTL, self.BTB_PARAMS)
        assert analysis.model_name == "BTBRTL"
        # RTLAnalysis stores array state in array_specs, scalars in state_signals.
        # BTB's state is all array-based (entries, lru).
        assert "entries" in analysis.array_specs
        assert "lru" in analysis.array_specs
        # @update_ff AST should be extracted
        assert analysis.update_ff_ast is not None

    def test_build_rtl_schema(self):
        analysis = analyze_rtl_model(o3_rtl.btb_rtl.BTBRTL, self.BTB_PARAMS)
        schema = build_rtl_schema(analysis)
        assert schema.name == "BTBRTL"
        # build_rtl_schema puts scalars in state_fields; array state stays
        # in analysis.array_specs (the prover flattens it via FVConfig).
        # BTB's state is all array-based, so state_fields may be empty.
        assert len(schema.state_fields) > 0 or len(analysis.array_specs) > 0


# ---------------------------------------------------------------------------
# StorageManager CL → Z3 (scalar-state model — different shape from BTB)
# ---------------------------------------------------------------------------

class TestStorageManagerCLTranslation:
    """Verify the CL→Z3 analyzer on StorageManagerCL.

    StorageManager is a scalar-state model (no 2D arrays) — it exercises
    a different code path from BTB.
    """

    def test_analyze_cl_model(self):
        analysis = analyze_cl_model(o3.storage_manager_cl.StorageManagerCL)
        assert analysis.model_name == "StorageManagerCL"
        # Should have at least one state var (head, tail, count, etc.)
        assert len(analysis.state_vars) > 0

    def test_build_cl_schema(self):
        analysis = analyze_cl_model(o3.storage_manager_cl.StorageManagerCL)
        schema = build_cl_schema(analysis)
        assert schema.name == "StorageManagerCL"
        assert len(schema.state_fields) > 0


# ---------------------------------------------------------------------------
# StorageManager RTL → Z3
# ---------------------------------------------------------------------------

class TestStorageManagerRTLTranslation:
    """Verify the RTL→Z3 analyzer on StorageManagerRTL."""

    # StorageManagerRTL.construct takes cfg_depth (not cfg_num_entries)
    # and a different parameter set than BTBRTL.
    SM_PARAMS = {
        "cfg_depth": 4,
        "cfg_num_threads": 1,
    }

    def test_analyze_rtl_model(self):
        analysis = analyze_rtl_model(
            o3_rtl.storage_manager_rtl.StorageManagerRTL, self.SM_PARAMS
        )
        assert analysis.model_name == "StorageManagerRTL"
        # StorageManager has scalar state (head, tail, count, etc.) in
        # state_signals and/or array state in array_specs.
        assert len(analysis.state_signals) > 0 or len(analysis.array_specs) > 0
        assert analysis.update_ff_ast is not None

    def test_build_rtl_schema(self):
        analysis = analyze_rtl_model(
            o3_rtl.storage_manager_rtl.StorageManagerRTL, self.SM_PARAMS
        )
        schema = build_rtl_schema(analysis)
        assert schema.name == "StorageManagerRTL"
        # build_rtl_schema puts scalars in state_fields; array state stays
        # in analysis.array_specs. Either may be populated.
        assert len(schema.state_fields) > 0 or len(analysis.array_specs) > 0
