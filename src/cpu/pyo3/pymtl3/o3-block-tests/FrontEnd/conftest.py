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

# Step 2b: Add pyisa paths for riscv.decoder (generated) and
#          pyisa.riscv.runtime (source). FrontEndCL imports FetchCL which
#          imports per_thread_fetch_cl.py, which imports these at module
#          load time. The source files' own path setup points at a
#          non-existent util/pyisa/out, so the conftest must add the
#          correct paths here.
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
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

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_frontend(**kwargs):
    """Construct a FrontendCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().

    ADR 0002: FrontendCL now exposes icache_req/decode_to_rename as CallerIfcCL
    aliases (not CalleeIfcCL sinks). To preserve test observability, we spy on
    the CallerIfcCL's .method attribute after apply(). The spy maintains
    backward-compatible attributes:
      _pending_icache_req_count, _pending_decode_to_rename_count,
      _pending_last_icache_req, _pending_last_decode_to_rename_req
    """
    from o3.frontend_cl import FrontendCL

    defaults = {
        "cfg_max_threads": 1,
        "cfg_fetch_width": 8,
        "cfg_decode_width": 8,
        "cfg_rename_width": 8,
        "cfg_ftq_entries": 8,
        "cfg_fetch_queue_size": 32,
        "cfg_fetch_buffer_size": 16,
        "cfg_cache_blk_size": 64,
        "cfg_preload_buf_size": 16,
        "cfg_decode_rename_buf_size": 16,
    }
    # Map legacy parameter names (used by existing tests) to cfg_* names.
    legacy_to_cfg = {
        "max_threads": "cfg_max_threads",
        "fetch_width": "cfg_fetch_width",
        "decode_width": "cfg_decode_width",
        "rename_width": "cfg_rename_width",
        "ftq_entries": "cfg_ftq_entries",
        "fetch_queue_size": "cfg_fetch_queue_size",
        "fetch_buffer_size": "cfg_fetch_buffer_size",
        "cache_blk_size": "cfg_cache_blk_size",
        "preload_buf_size": "cfg_preload_buf_size",
        "decode_rename_buf_size": "cfg_decode_rename_buf_size",
    }
    mapped_kwargs = {}
    for key, value in kwargs.items():
        mapped_kwargs[legacy_to_cfg.get(key, key)] = value
    defaults.update(mapped_kwargs)
    fe = FrontendCL(**defaults)
    fe.apply(DefaultPassGroup())
    fe.sim_reset()

    # ADR 0002: Spy on CallerIfcCL aliases for test observability.
    # The alias pattern exposes s.fetch.icache_req as s.icache_req (CallerIfcCL).
    # We wrap the CallerIfcCL's .method to capture requests while still
    # forwarding to the original (if any). This maintains backward-compatible
    # attributes used by existing tests.
    fe._pending_icache_req_count = 0
    fe._pending_decode_to_rename_count = 0
    fe._pending_last_icache_req = None
    fe._pending_last_decode_to_rename_req = None
    # ADR0017/0018 dual-request interface (demand + FTQ-peek): per-thread
    # fetch issues the DEMAND request for its current line FIRST, then (on
    # later cycles) FTQ-peek prefetch requests for NEXT-FT lines.  Track the
    # demand request separately so tests can drive the response for the line
    # fetch actually extracts from, instead of the last-issued (peek) request.
    fe._pending_demand_icache_req = None

    # CallerIfcCL.method is a MethodPort; .method.method is the actual callable
    # (None when the CallerIfcCL is not wired to a CalleeIfcCL partner).
    _orig_icache_callable = fe.icache_req.method.method
    _orig_dtr_callable = fe.decode_to_rename.method.method

    def _icache_spy(req):
        fe._pending_icache_req_count += 1
        fe._pending_last_icache_req = req
        # Capture the DEMAND request: the request whose vaddr equals the
        # fetch's current (aligned) line.  The FTQ-peek prefetch requests
        # for NEXT-FT lines carry vaddrs ahead of the current line, so they
        # never match and must not overwrite the demand.  Guarded so an
        # unwired/incomplete fetch model cannot crash the spy.
        try:
            pt = fe.fetch._cfg_per_thread[req.icache_req_tid]
            blk = fe.fetch._cfg_cache_blk_size
            demand_line = pt.get_pc() & ~(blk - 1)
        except Exception:
            demand_line = None
        if demand_line is not None and req.icache_req_vaddr == demand_line:
            fe._pending_demand_icache_req = req
        if _orig_icache_callable is not None:
            return _orig_icache_callable(req)

    def _dtr_spy(req):
        fe._pending_decode_to_rename_count += 1
        fe._pending_last_decode_to_rename_req = req
        if _orig_dtr_callable is not None:
            return _orig_dtr_callable(req)

    fe.icache_req.method.method = _icache_spy
    fe.decode_to_rename.method.method = _dtr_spy
    # Provide rdy.method so Fetch/Decode's `s.icache_req.rdy()` calls succeed
    # (CallerIfcCL.rdy() calls rdy.method; None → TypeError).
    if fe.icache_req.rdy.method is None:
        fe.icache_req.rdy.method = lambda: True
    if fe.decode_to_rename.rdy.method is None:
        fe.decode_to_rename.rdy.method = lambda: True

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
