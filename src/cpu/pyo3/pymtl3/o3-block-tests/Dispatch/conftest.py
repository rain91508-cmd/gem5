"""Shared test infrastructure for DispatchCL tests (2026-07-09)."""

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
    Component.reset_test_state()


def make_dispatch(**kwargs):
    from o3.dispatch_cl import DispatchCL
    defaults = {}
    defaults.update(kwargs)
    dut = DispatchCL(**defaults)
    dut.apply(DefaultPassGroup())
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
    dut.sim_reset()
    # Mock CallerIfcCL outputs.
    # DISPATCH-5-6-7: iq_dispatch and lsq_insert_load/store are now
    # CallerIfcCL ports (not cfg_ methods). Default rdy=True so existing
    # tests that don't test backpressure still fire normally.
    dut.iq_dispatch.method = lambda req: None
    dut.iq_dispatch.rdy = lambda: True
    dut.lsq_insert_load.method = lambda *a, **k: 0   # returns lq_idx
    dut.lsq_insert_load.rdy = lambda: True
    dut.lsq_insert_store.method = lambda *a, **k: 0  # returns sq_idx
    dut.lsq_insert_store.rdy = lambda: True
    return dut
