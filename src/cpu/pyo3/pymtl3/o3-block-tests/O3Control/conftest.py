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

import pymtl3

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------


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
    if (
        not hasattr(_existing, "__package__")
        or _existing.__package__ != "o3.interfaces"
    ):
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
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)
    """
    import os
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()  # linecache + GC + random.seed(42)

    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()  # reseed from system entropy (truly random)


# ---------------------------------------------------------------------------
# Factory functions
# ---------------------------------------------------------------------------


def make_o3_control(**kwargs):
    """Create an O3ControlCL DUT with real pymtl3 simulation setup.

    Accepts short parameter names and translates to cfg_ prefixed names.
    Default config uses small sizes for faster testing.
    """
    from o3.o3_control_cl import O3ControlCL, O3ControlCfg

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
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0, 8],
        "cfg_num_arch_regs_per_class": [8, 8, 4, 4, 2, 1, 0, 1],
    }
    defaults.update(translated)
    dut = O3ControlCL(cfg=O3ControlCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


# ---------------------------------------------------------------------------
# Mock receiver component and factory
# ---------------------------------------------------------------------------

from pymtl3 import (
    CalleeIfcCL,
    Component,
)


class MockCapture(Component):
    """Component with a CalleeIfcCL that captures received messages.

    Captured messages are accessible via .calls / .num_calls.
    rdy() always returns True — the mock is always ready to receive.
    """

    def construct(s, msg_type=None):
        s._captured = []

        def _method(msg):
            s._captured.append(msg)

        s.recv = CalleeIfcCL(method=_method, rdy=lambda: True, Type=msg_type)

    @property
    def calls(self):
        """Return the list of captured messages."""
        try:
            return list(object.__getattribute__(self, "_captured"))
        except AttributeError:
            return []

    @property
    def num_calls(self):
        """Number of messages received."""
        return len(self.calls)


class O3ControlWithMocks(Component):
    """Wrapper that instantiates O3ControlCL and connects mock receivers.

    Mock receivers capture calls on the external CallerIfcCL ports.
    Access via .rename_to_iew_mock.calls, .backward_ctrl_out_mock.calls,
    .cpu_trap_mock.calls.
    """

    def construct(s, **kwargs):
        from o3.o3_control_cl import O3ControlCL, O3ControlCfg

        s.dut = O3ControlCL(cfg=O3ControlCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in kwargs.items()}))

        s.rename_to_iew_mock = MockCapture()
        s.backward_ctrl_out_mock = MockCapture()
        s.cpu_trap_mock = MockCapture()

        # Connect mocks to the actual sub-component CallerIfcCL ports.
        # O3ControlCL uses an intercept pattern: Rename's rename_to_iew
        # (CallerIfcCL) //= O3Control's rename_to_iew (CalleeIfcCL intercept),
        # which forwards to call_rename_to_iew (external CallerIfcCL).
        # The mock must connect to call_rename_to_iew (the external output),
        # NOT to s.dut.rename.rename_to_iew (already internally connected).
        s.dut.call_rename_to_iew //= s.rename_to_iew_mock.recv

        # backward_ctrl_out is driven by O3ControlCL's up_backward_bus
        # bridge, NOT by a sub-component port.
        s.dut.backward_ctrl_out //= s.backward_ctrl_out_mock.recv

        # cpu_trap is driven by CommitCL
        s.dut.commit.cpu_trap //= s.cpu_trap_mock.recv


def make_o3_control_with_mocks(**kwargs):
    """Create O3ControlCL with connected mock receivers.

    Accepts same kwargs as make_o3_control().  Returns the wrapper,
    which has:
      - .dut: the O3ControlCL instance
      - .rename_to_iew_mock: MockCapture (with .calls / .num_calls)
      - .backward_ctrl_out_mock: MockCapture
      - .cpu_trap_mock: MockCapture
    """
    from o3.o3_control_cl import O3ControlCL, O3ControlCfg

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
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0, 8],
        "cfg_num_arch_regs_per_class": [8, 8, 4, 4, 2, 1, 0, 1],
    }
    defaults.update(translated)
    wrapper = O3ControlWithMocks(**defaults)
    wrapper.apply(DefaultPassGroup())
    wrapper.sim_reset()
    return wrapper
