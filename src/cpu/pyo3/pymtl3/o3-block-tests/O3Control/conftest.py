"""Shared test infrastructure for O3ControlCL orchestrator tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------

import pymtl3

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
# ---------------------------------------------------------------------------

_o3_path = os.path.join(_o3_dir, "o3")
if "o3" in sys.modules:
    _existing = sys.modules["o3"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3":
        _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3.interfaces":
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest

from pymtl3 import DefaultPassGroup


# ---------------------------------------------------------------------------
# Prevent global state leakage between tests (Pitfall 5)
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()


# ---------------------------------------------------------------------------
# Factory functions
# ---------------------------------------------------------------------------

def make_o3_control(**kwargs):
    """Create an O3ControlCL DUT with real pymtl3 simulation setup.

    Accepts short parameter names and translates to cfg_ prefixed names.
    Default config uses small sizes for faster testing.
    """
    from o3.o3_control_cl import O3ControlCL

    param_map = {
        "max_threads": "cfg_max_threads",
        "rob_size": "cfg_rob_size",
        "rename_width": "cfg_rename_width",
        "commit_width": "cfg_commit_width",
        "num_phys_regs_per_class": "cfg_num_phys_regs_per_class",
        "num_arch_regs_per_class": "cfg_num_arch_regs_per_class",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_max_threads": 1,
        "cfg_rob_size": 16,
        "cfg_rename_width": 8,
        "cfg_commit_width": 4,
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0],
        "cfg_num_arch_regs_per_class": [8, 8, 4, 4, 2, 1, 0],
    }
    defaults.update(translated)
    dut = O3ControlCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut
