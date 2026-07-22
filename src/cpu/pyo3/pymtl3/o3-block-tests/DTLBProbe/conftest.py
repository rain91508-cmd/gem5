"""Shared test infrastructure for DTLBProbeCL tests."""
import os, sys, types
import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup

@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    if hasattr(Component, 'reset_test_state'):
        Component.reset_test_state()

def make_dtlb_probe(**kwargs):
    from o3.dtlb_probe_cl import DTLBProbeCL
    defaults = {}
    defaults.update(kwargs)
    dut = DTLBProbeCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # C9: Default no-op mocks for external CallerIfcCLs that are not yet
    # wired to the parent's external ports. These are sub-block outputs
    # going to external DTLB/D-Cache/parent. Tests that verify specific
    # outputs override these mocks.
    dut.dtlb_req.method = lambda *a, **k: None
    dut.dcache_va_probe_req.method = lambda *a, **k: None
    dut.dcache_va_probe_pa.method = lambda *a, **k: None
    dut.translate_result.method = lambda *a, **k: None
    return dut
