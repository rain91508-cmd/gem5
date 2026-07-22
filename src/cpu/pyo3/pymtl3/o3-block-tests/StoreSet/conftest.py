"""Shared test infrastructure for StoreSetCL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick(). Provides a test harness that constructs
StoreSetCL directly (no CallerIfcCL outputs to mock — purely reactive).

Spec reference: StoreSetCL_SubBlock_Spec.md
"""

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


def make_store_set(**kwargs):
    from o3.store_set_cl import StoreSetCL
    defaults = {}
    defaults.update(kwargs)
    dut = StoreSetCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut
