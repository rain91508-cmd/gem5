"""Shared test infrastructure for IQCL component tests (2026-07-09 grilling)."""

import os
import sys
import types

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


def make_int_iq(**kwargs):
    """Create a standalone IntIQCL with mocked outputs for unit testing."""
    from o3.int_iq_cl import IntIQCL

    defaults = {}
    defaults.update(kwargs)
    dut = IntIQCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    dut.iq_issue.method = lambda req: None
    dut.iq_issue.rdy.method = lambda: True
    # ADR 0033: mock broadcast_wakeup CallerIfcCL (fires to IQ parent).
    # Capture calls for verification; use a list to collect wakeup masks.
    if hasattr(dut, "broadcast_wakeup"):
        dut.broadcast_wakeup.method = lambda *args: None
        dut.broadcast_wakeup.rdy.method = lambda: True
    # ADR 0033 §12: mock broadcast_nack CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_nack"):
        dut.broadcast_nack.method = lambda *args: None
        dut.broadcast_nack.rdy.method = lambda: True
    # ADR 0034: mock sre_decrement CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "sre_decrement"):
        dut.sre_decrement.method = lambda *args: None
        dut.sre_decrement.rdy.method = lambda: True
    return dut


def make_mem_iq(**kwargs):
    """Create a standalone MemIQCL with mocked outputs for unit testing.

    Mocks iq_issue, broadcast_wakeup, broadcast_nack CallerIfcCLs.
    Used by ADR 0033 tests (test_mem_iq_cl_adr0033.py).
    """
    from o3.mem_iq_cl import MemIQCL

    defaults = {}
    defaults.update(kwargs)
    dut = MemIQCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    dut.iq_issue.method = lambda req: None
    dut.iq_issue.rdy.method = lambda: True
    # ADR 0033: mock broadcast_wakeup CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_wakeup"):
        dut.broadcast_wakeup.method = lambda *args: None
        dut.broadcast_wakeup.rdy.method = lambda: True
    # ADR 0033 §12: mock broadcast_nack CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_nack"):
        dut.broadcast_nack.method = lambda *args: None
        dut.broadcast_nack.rdy.method = lambda: True
    # ADR 0034: mock sre_decrement CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "sre_decrement"):
        dut.sre_decrement.method = lambda *args: None
        dut.sre_decrement.rdy.method = lambda: True
    return dut


def make_iq(**kwargs):
    """Create a standalone IQCL parent with mocked cluster outputs.

    Mocks each cluster's iq_issue CallerIfcCL so the parent can be tested
    without a downstream ReadOperand connection.
    """
    from o3.iq_cl import IQCL

    defaults = {}
    defaults.update(kwargs)
    dut = IQCL(**defaults)
    dut.apply(DefaultPassGroup())
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
    dut.sim_reset()
    # Mock all 5 cluster iq_issue CallerIfcCL outputs.
    for name in (
        "iq_issue_int",
        "iq_issue_float",
        "iq_issue_branch",
        "iq_issue_vector",
        "iq_issue_mem",
    ):
        port = getattr(dut, name)
        port.method = lambda req: None
        port.rdy.method = lambda: True
    return dut
