"""Shared test infrastructure for Fetch CL component tests.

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
# Step 1: Import real pymtl3 FIRST — must be in sys.modules before any
#         local path manipulation so that `from pymtl3 import *` inside
#         o3 CL files resolves to the real package.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports.
#         Since pymtl3 is already in sys.modules, `from pymtl3 import *`
#         inside o3 CL files will use the real package, not the local
#         directory.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 2b: Add pyisa paths for riscv.decoder (generated) and
#          pyisa.riscv.runtime (source). per_thread_fetch_cl.py and
#          decode_cl.py import these at module load time. The source
#          files' own path setup points at a non-existent util/pyisa/out,
#          so the conftest must add the correct paths here.
# ---------------------------------------------------------------------------
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules to
# prevent o3/__init__.py from importing O3CoreCL (which triggers
# the full pipeline import chain). The __path__ attribute allows
# Python to find sub-modules like o3.per_thread_fetch_cl.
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
# Test helpers
# ---------------------------------------------------------------------------


def make_fetch(**kwargs):
    """Create a FetchCL DUT with real pymtl3 simulation setup."""
    from o3.fetch_cl import FetchCL, FetchCfg

    defaults = {
        "cfg_fetch_width": 8,
        "cfg_max_threads": 1,
        "cfg_fetch_queue_size": 32,
        "cfg_fetch_buffer_size": 16,
        "cfg_cache_blk_size": 64,
        "cfg_inst_size": 4,
        "cfg_decode_width": 8,
    }
    defaults.update(kwargs)
    fetch = FetchCL(cfg=FetchCfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in defaults.items()}))
    fetch.apply(DefaultPassGroup())
    fetch.sim_reset()
    return fetch


def make_per_thread_fetch(**kwargs):
    """Create a PerThreadFetchCL DUT with real pymtl3 simulation setup."""
    from o3.per_thread_fetch_cl import (
        PerThreadFetchCfg,
        PerThreadFetchCL,
    )

    defaults = {
        "cfg_tid": 0,
        "cfg_fetch_width": 8,
        "cfg_fetch_queue_size": 32,
        "cfg_fetch_buffer_size": 16,
        "cfg_cache_blk_size": 64,
        "cfg_inst_size": 4,
    }
    defaults.update(kwargs)
    pt = PerThreadFetchCL(cfg=PerThreadFetchCfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in defaults.items()}))
    pt.apply(DefaultPassGroup())
    pt.sim_reset()
    return pt


def make_ftq_head_entry(**kwargs):
    """Create an FTQHeadEntry with default values."""
    from o3.interfaces.ftq_head_entry_ifc import FTQHeadEntry

    return FTQHeadEntry(**kwargs)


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
