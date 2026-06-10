"""Shared test infrastructure for FTQ CL component tests.

Provides mock pymtl3 library and o3 package so that unit tests can
import and instantiate CL components without the real PyMTL3 runtime.
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Mock the pymtl3 library BEFORE any o3 imports.
# ---------------------------------------------------------------------------

_mock_pymtl3 = types.ModuleType("pymtl3")


def _update_once(func):
    return func


def _update_ff(func):
    return func


def _update(func):
    return func


class _Component:
    def __init__(self, **kwargs):
        self.reset = False
        self.construct(**kwargs)

    def construct(s, **kwargs):
        raise NotImplementedError("Subclasses must implement construct()")


class _CalleeIfcCL:
    def __init__(self, method=None, rdy=None, Type=None):
        self.method = method
        self.rdy = rdy
        self.Type = Type

    def __call__(self, *args, **kwargs):
        if self.method is not None:
            return self.method(*args, **kwargs)
        return None

    def __ifloordiv__(self, other):
        return self

    def __ilshift__(self, other):
        return self


class _CallerIfcCL:
    def __init__(self, Type=None):
        self.Type = Type
        self._method = None
        self._rdy = None

    def __ifloordiv__(self, other):
        if isinstance(other, _CalleeIfcCL):
            self._method = other.method
            self._rdy = other.rdy
        elif isinstance(other, _CallerIfcCL):
            self._method = other._method
            self._rdy = other._rdy
        return self

    def __ilshift__(self, other):
        return self.__ifloordiv__(other)

    def __call__(self, *args, **kwargs):
        if self._method is not None:
            return self._method(*args, **kwargs)
        return None


_mock_pymtl3.Component = _Component
_mock_pymtl3.CalleeIfcCL = _CalleeIfcCL
_mock_pymtl3.CallerIfcCL = _CallerIfcCL
_mock_pymtl3.update_once = _update_once
_mock_pymtl3.update_ff = _update_ff
_mock_pymtl3.update = _update
_mock_pymtl3.__all__ = [
    "Component",
    "CalleeIfcCL",
    "CallerIfcCL",
    "update_once",
    "update_ff",
    "update",
]
_mock_pymtl3.__path__ = []

sys.modules["pymtl3"] = _mock_pymtl3

for _mod_name in [
    "pymtl3.passes",
    "pymtl3.stdlib",
    "pymtl3.dsl",
    "pymtl3.passes.traces",
    "pymtl3.passes.sverilog",
]:
    if _mod_name not in sys.modules:
        sys.modules[_mod_name] = types.ModuleType(_mod_name)

# ---------------------------------------------------------------------------
# Prevent o3/__init__.py from importing the full pipeline.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_mock_o3 = types.ModuleType("o3")
_mock_o3.__path__ = [os.path.join(_o3_dir, "o3")]
_mock_o3.__package__ = "o3"
sys.modules["o3"] = _mock_o3

_mock_o3_interfaces = types.ModuleType("o3.interfaces")
_mock_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_mock_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _mock_o3_interfaces

import pytest

# ---------------------------------------------------------------------------
# FTQ-specific factory helpers
# ---------------------------------------------------------------------------


def make_ftq(**kwargs):
    """Construct a FTQCL instance with default parameters."""
    from o3.ftq_cl import FTQCL

    defaults = {"ftq_entries": 8, "max_threads": 1}
    defaults.update(kwargs)
    ftq = FTQCL(**defaults)
    ftq.reset = False
    return ftq


def make_ftq_insert_req(**kwargs):
    """Create a FTQInsertReq with default values.

    Note: bpu_history_valid is implicit True at insertion (Section 2.1).
    Note: branch_type is omitted per spec Section 9.3.
    """
    from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq

    return FTQInsertReq(**kwargs)


def make_pop_head_req(**kwargs):
    """Create a PopHeadReq with default values."""
    from o3.interfaces.ftq_pop_head_ifc import PopHeadReq

    return PopHeadReq(**kwargs)


def make_read_head_req(**kwargs):
    """Create a ReadHeadReq with default values."""
    from o3.interfaces.ftq_read_head_ifc import ReadHeadReq

    return ReadHeadReq(**kwargs)


def tick_ftq(ftq):
    """Advance FTQ by one cycle.

    Simulates the @update_ff behavior by calling up_ftq(),
    which processes pending state updates (insert, popHead, squash, etc.)
    and updates head registers (resolve SRAM read bubble).
    """
    ftq.up_ftq()
