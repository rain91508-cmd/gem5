"""Shared test infrastructure for Frontend CL integration tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' and 'o3.interfaces' package modules to
     prevent o3/__init__.py from importing the full pipeline (O3CoreCL)
"""

import os
import sys
import types

# Step 1: Import pymtl3
import pymtl3
from pymtl3 import DefaultPassGroup

# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def make_frontend(**kwargs):
    """Construct a FrontendCL instance with default parameters using real pymtl3.
    
    Applies DefaultPassGroup(), then calls sim_reset().
    """
    from o3.frontend_cl import FrontendCL
    
    defaults = {
        "max_threads": 1,
        "fetch_width": 8,
        "decode_width": 8,
        "rename_width": 8,
        "ftq_entries": 8,
        "fetch_queue_size": 32,
        "fetch_buffer_size": 16,
        "cache_blk_size": 64,
        "preload_buf_size": 16,
        "decode_rename_buf_size": 16,
    }
    defaults.update(kwargs)
    fe = FrontendCL(**defaults)
    fe.apply(DefaultPassGroup())
    fe.sim_reset()
    return fe


def make_tick_req(**kwargs):
    """Create a BACBackwardCtrlBus with default values (all signals quiesced)."""
    from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus
    return BACBackwardCtrlBus(**kwargs)


def make_backward_ctrl_bus(**kwargs):
    """Create a BackwardCtrlBus with default values (all signals quiesced)."""
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus
    return BackwardCtrlBus(**kwargs)


def make_icache_resp(**kwargs):
    """Create an ICacheToFetchResp with default values."""
    from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp
    return ICacheToFetchResp(**kwargs)


def make_itlb_resp(**kwargs):
    """Create an ITLBToFetchResp with default values."""
    from o3.interfaces.fetch_itlb_ifc import ITLBToFetchResp
    return ITLBToFetchResp(**kwargs)
