"""Shared test infrastructure for Fetch CL component tests.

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
    func._is_update_once = True
    return func


def _update_ff(func):
    func._is_update_ff = True
    return func


def _update(func):
    return func


class _Component:
    def __init__(self, **kwargs):
        self.reset = False
        self.construct(**kwargs)
        # Collect update blocks
        self._update_once_blocks = []
        self._update_ff_blocks = []
        for name in dir(self):
            attr = getattr(self, name, None)
            if callable(attr):
                if hasattr(attr, '_is_update_once'):
                    self._update_once_blocks.append(attr)
                elif hasattr(attr, '_is_update_ff'):
                    self._update_ff_blocks.append(attr)

    def construct(s, **kwargs):
        raise NotImplementedError("Subclasses must implement construct()")

    def sim_reset(self):
        """Simulate reset for one cycle (matches PyMTL3 framework behavior).

        Sets reset=True, runs @update_once blocks then @update_ff, then
        sets reset=False.
        """
        self.reset = True
        if hasattr(self, 'up_dispatch') and callable(self.up_dispatch):
            self.up_dispatch()
        if hasattr(self, 'up_tick') and callable(self.up_tick):
            self.up_tick()
        if hasattr(self, 'up_fetch') and callable(self.up_fetch):
            self.up_fetch()
        self.reset = False

    def sim_tick(self):
        """Advance one cycle (matches PyMTL3 framework sim_tick behavior).

        Execution order per pymtl3 skill:
        1. @update_once blocks (interface logic, combinational)
        2. @update_ff blocks (sequential logic, clock edge)
        """
        if hasattr(self, 'up_dispatch') and callable(self.up_dispatch):
            self.up_dispatch()
        if hasattr(self, 'up_tick') and callable(self.up_tick):
            self.up_tick()
        if hasattr(self, 'up_fetch') and callable(self.up_fetch):
            self.up_fetch()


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

# Add Fetch directory to sys.path so test files can import from conftest
_fetch_dir = os.path.dirname(os.path.abspath(__file__))
if _fetch_dir not in sys.path:
    sys.path.insert(0, _fetch_dir)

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
# Test helpers
# ---------------------------------------------------------------------------


def make_fetch(**kwargs):
    """Construct a FetchCL instance with default parameters."""
    from o3.fetch_cl import FetchCL

    defaults = {
        "fetch_width": 8,
        "max_threads": 1,
        "fetch_queue_size": 32,
        "fetch_buffer_size": 16,
        "cache_blk_size": 64,
        "inst_size": 4,
        "decode_width": 8,
        "max_ft_per_cycle": 2,
        "max_taken_pred_per_cycle": 2,
    }
    defaults.update(kwargs)
    fetch = FetchCL(**defaults)
    fetch.reset = False
    return fetch


def make_per_thread_fetch(**kwargs):
    """Construct a PerThreadFetchCL instance with default parameters."""
    from o3.per_thread_fetch_cl import PerThreadFetchCL

    defaults = {
        "tid": 0,
        "fetch_width": 8,
        "fetch_queue_size": 32,
        "fetch_buffer_size": 16,
        "cache_blk_size": 64,
        "inst_size": 4,
    }
    defaults.update(kwargs)
    pt = PerThreadFetchCL(**defaults)
    pt.reset = False
    return pt


def make_ftq_head_entry(**kwargs):
    """Create an FtqHeadEntry with default values."""
    from o3.interfaces.ftq_fetch_ifc import FtqHeadEntry

    return FtqHeadEntry(**kwargs)


def make_backward_ctrl_bus(**kwargs):
    """Create a BackwardCtrlBus with default values (all signals quiesced)."""
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus

    return BackwardCtrlBus(**kwargs)


def make_icache_req(**kwargs):
    """Create a FetchToICacheReq with default values."""
    from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

    return FetchToICacheReq(**kwargs)


def make_icache_resp(**kwargs):
    """Create an ICacheToFetchResp with default values."""
    from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

    return ICacheToFetchResp(**kwargs)


def make_itlb_req(**kwargs):
    """Create a FetchToITLBReq with default values."""
    from o3.interfaces.fetch_itlb_ifc import FetchToITLBReq

    return FetchToITLBReq(**kwargs)


def make_itlb_resp(**kwargs):
    """Create an ITLBToFetchResp with default values."""
    from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp

    return ITLBToFetchResp(**kwargs)


def make_fetch_to_decode_req(**kwargs):
    """Create a FetchToDecodeReq with default values."""
    from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

    return FetchToDecodeReq(**kwargs)


def make_per_thread_tick_req(**kwargs):
    """Create a PerThreadFetchTickReq with default values."""
    from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickReq

    return PerThreadFetchTickReq(**kwargs)


def make_dyn_inst(**kwargs):
    """Create a DynInstFetchDecode with default values."""
    from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode

    return DynInstFetchDecode(**kwargs)
