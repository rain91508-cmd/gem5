"""Shared test infrastructure for BAC CL component tests.

Provides mock pymtl3 library and o3 package so that unit tests can
import and instantiate CL components without the real PyMTL3 runtime.

Spec reference: BAC Block Spec (BAC_Block_Spec.md)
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
        # Run @update_once blocks (init next-state from reg)
        if hasattr(self, 'up_init_next_state') and callable(self.up_init_next_state):
            self.up_init_next_state()
        # Run @update_once tick processing
        if hasattr(self, 'up_tick') and callable(self.up_tick):
            self.up_tick()
        # Run @update_ff on sub-components (FTQ processes buffered ops)
        if hasattr(self, 'ftq') and hasattr(self.ftq, 'up_ftq') and callable(self.ftq.up_ftq):
            self.ftq.up_ftq()
        # Run @update_ff (sees reset=True, clears all state)
        if hasattr(self, 'up_bac') and callable(self.up_bac):
            self.up_bac()
        self.reset = False

    def sim_tick(self):
        """Advance one cycle (matches PyMTL3 framework sim_tick behavior).

        Execution order:
        1. @update_ff on sub-components (FTQ processes buffered ops from
           previous cycle — runs at clock edge before combinational logic)
        2. @update_once blocks (interface logic, combinational)
        3. @update_ff blocks (sequential logic, clock edge)

        NOTE: Does NOT call up_init_next_state() because bac_resteer
        writes to _next_* before sim_tick(), and up_init_next_state
        would overwrite those writes.
        """
        # Run @update_ff on sub-components first (FTQ processes buffered ops)
        if hasattr(self, 'ftq') and hasattr(self.ftq, 'up_ftq') and callable(self.ftq.up_ftq):
            self.ftq.up_ftq()
        # Run @update_once blocks (NOT up_init_next_state)
        if hasattr(self, 'up_tick') and callable(self.up_tick):
            self.up_tick()
        # Run @update_ff blocks
        if hasattr(self, 'up_bac') and callable(self.up_bac):
            self.up_bac()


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
# Test helpers
# ---------------------------------------------------------------------------


def make_bac(**kwargs):
    """Construct a BACCL instance with default parameters.

    Returns the BACCL object after sim_reset() (ready for testing).
    """
    from o3.bac_cl import BACCL

    defaults = {
        "num_threads": 1,
        "ftq_entries": 8,
        "fetch_target_width": 32,
        "max_ft_per_cycle": 1,
        "max_taken_pred_per_cycle": 1,
    }
    defaults.update(kwargs)
    bac = BACCL(**defaults)
    bac.sim_reset()
    return bac


def make_ftq(**kwargs):
    """Construct a FTQCL instance with default parameters."""
    from o3.ftq_cl import FTQCL

    defaults = {"ftq_entries": 8, "max_threads": 1}
    defaults.update(kwargs)
    ftq = FTQCL(**defaults)
    ftq.reset = False
    return ftq


def make_tick_req(**kwargs):
    """Create a BACTickReq with default values (all signals quiesced)."""
    from o3.interfaces.bac_ctrl_ifc import BACTickReq

    return BACTickReq(**kwargs)


def make_ftq_insert_req(**kwargs):
    """Create a FTQInsertReq with default values.

    If ftq_bpu_history_valid is not explicitly provided, it is inferred
    from ftq_bpred_hist (True when bpred_hist != 0).
    """
    from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq

    # Auto-infer ftq_bpu_history_valid from ftq_bpred_hist if not set
    if "ftq_bpu_history_valid" not in kwargs:
        bpred_hist = kwargs.get("ftq_bpred_hist", 0)
        kwargs["ftq_bpu_history_valid"] = bpred_hist != 0

    return FTQInsertReq(**kwargs)


def tick_ftq(ftq):
    """Advance FTQ by one cycle (processes pending operations)."""
    ftq.up_ftq()


def make_resteer_req(**kwargs):
    """Create a FetchToBACResteerReq with default values."""
    from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq

    return FetchToBACResteerReq(**kwargs)


def make_predict_req(**kwargs):
    """Create a BPUPredictReq with default values."""
    from o3.interfaces.bpu_predict_ifc import BPUPredictReq

    return BPUPredictReq(**kwargs)


def make_squash_req(**kwargs):
    """Create a BPUSquashReq with default values."""
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq

    return BPUSquashReq(**kwargs)


def make_update_req(**kwargs):
    """Create a BPUUpdateReq with default values."""
    from o3.interfaces.bpu_update_ifc import BPUUpdateReq

    return BPUUpdateReq(**kwargs)


def make_btb_lookup_req(**kwargs):
    """Create a BPUBTBLookupReq with default values."""
    from o3.interfaces.bpu_btb_lookup_ifc import BPUBTBLookupReq

    return BPUBTBLookupReq(**kwargs)


def make_placeholder_req(**kwargs):
    """Create a BPUPlaceholderReq with default values."""
    from o3.interfaces.bpu_placeholder_ifc import BPUPlaceholderReq

    return BPUPlaceholderReq(**kwargs)


def make_insert_req(**kwargs):
    """Create a BPUInsertReq with default values."""
    from o3.interfaces.bpu_insert_ifc import BPUInsertReq

    return BPUInsertReq(**kwargs)
