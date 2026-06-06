"""Shared test infrastructure for BPredUnit CL component tests.

Provides mock pymtl3 library and o3 package so that unit tests can
import and instantiate CL components without the real PyMTL3 runtime.

Spec reference: BPredUnit Block Spec (BPredUnit_Block_Spec.md)
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Mock the pymtl3 library BEFORE any o3 imports.
#
# The real pymtl3 library is not installed in this environment, so we
# create a mock module with stub implementations of Component,
# CalleeIfcCL, CallerIfcCL, update_once, update_ff, etc.
# This must happen before `from pymtl3 import *` is executed by any
# o3 sub-module.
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

    def __ilshift__(self, other):
        return self


class _CallerIfcCL:
    def __init__(self, Type=None):
        self.Type = Type
        self._method = None
        self._rdy = None

    def __ilshift__(self, other):
        if isinstance(other, _CalleeIfcCL):
            self._method = other.method
            self._rdy = other.rdy
        return self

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
