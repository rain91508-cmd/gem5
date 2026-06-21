"""Shared test infrastructure for ICache CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)

All DUT inputs are driven by scheduled source components so that the
simulation ordering between testbench injection and DUT @update_once
blocks is well-defined.
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------

import pymtl3

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules.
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

from pymtl3 import *
from pymtl3.stdlib.queues import PipeQueueCL

from o3.interfaces.icache_itlb_ifc import ICacheITLBReq, ICacheITLBResp
from o3.interfaces.icache_mem_ifc import ICacheMemReq

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


class TestITLB(Component):
    """Simple external ITLB model for unit tests.

    lookup_fn(vaddr) -> (paddr, fault, perm).  If paddr is None the
    lookup returns invalid (modeling an ITLB miss / external walk).
    The request and response are identified by the MSHR ID supplied by
    the I-cache.
    """

    def construct(s, lookup_fn=None):
        if lookup_fn is None:
            lookup_fn = lambda vaddr: (vaddr + 0x1000, 0, 0x7)
        s.lookup_fn = lookup_fn

        def _lookup(req: ICacheITLBReq):
            paddr, fault, perm = s.lookup_fn(req.itlb_req_vaddr)
            if paddr is None:
                return ICacheITLBResp(
                    itlb_resp_valid=False,
                    itlb_resp_mshr_id=req.itlb_req_mshr_id,
                )
            return ICacheITLBResp(
                itlb_resp_valid=True,
                itlb_resp_mshr_id=req.itlb_req_mshr_id,
                itlb_resp_paddr=paddr,
                itlb_resp_fault=fault,
                itlb_resp_perm=perm,
            )

        s.lookup = CalleeIfcCL(
            method=_lookup,
            rdy=lambda: True,
            Type=ICacheITLBReq,
        )


class TestMem(Component):
    """Simple memory request sink for unit tests."""

    def construct(s):
        s.reqs = []

        def _recv_req(req: ICacheMemReq):
            s.reqs.append(req)

        s.recv_req = CalleeIfcCL(
            method=_recv_req,
            rdy=lambda: True,
            Type=ICacheMemReq,
        )


class RespSink(Component):
    """Callee-to-list sink for ICacheToFetchResp / ICacheFlushAck.

    Captures responses immediately when the DUT calls the callee, so tests
    can observe same-cycle responses after sim_tick.
    """

    def construct(s, Type, depth=16):
        s._items = []

        def _recv(msg):
            s._items.append(msg)

        s.recv = CalleeIfcCL(
            method=_recv,
            rdy=lambda: len(s._items) < depth,
            Type=Type,
        )

    def pop_all(s):
        out = list(s._items)
        s._items.clear()
        return out

    def count(s):
        return len(s._items)


class InputSource(Component):
    """Scheduled source that drives a CalleeIfcCL on the DUT.

    Tests set ``s.pending`` to a request/response object; the source's
    @update_once block calls the output port and clears the pending slot.
    """

    def construct(s, Type):
        s.pending = None
        s.send = CallerIfcCL(Type=Type)

        @update_once
        def up_drive():
            if s.pending is not None:
                s.send(s.pending)
                s.pending = None

        s.up_drive = up_drive


class ICacheTestHarness(Component):
    """DUT + connected test models."""

    def construct(s, itlb_lookup_fn=None, **icache_kwargs):
        from o3.icache_cl import ICacheCL
        from o3.interfaces.fetch_icache_ifc import (
            FetchToICacheReq,
            ICacheToFetchResp,
        )
        from o3.interfaces.icache_flush_ifc import ICacheFlushAck, ICacheFlushReq
        from o3.interfaces.icache_itlb_ifc import ICacheITLBResp
        from o3.interfaces.icache_mem_ifc import ICacheMemResp

        s.dut = ICacheCL(**icache_kwargs)
        s.itlb = TestITLB(lookup_fn=itlb_lookup_fn)
        s.mem = TestMem()
        s.resp_sink = RespSink(Type=ICacheToFetchResp)
        s.flush_sink = RespSink(Type=ICacheFlushAck)

        # Scheduled input sources for all DUT CalleeIfcCL inputs
        s.fetch_src = InputSource(Type=FetchToICacheReq)
        s.mem_resp_src = InputSource(Type=ICacheMemResp)
        s.itlb_resp_src = InputSource(Type=ICacheITLBResp)
        s.flush_src = InputSource(Type=ICacheFlushReq)

        s.fetch_src.send //= s.dut.icache_from_fetch
        s.mem_resp_src.send //= s.dut.mem_resp
        s.itlb_resp_src.send //= s.dut.itlb_resp
        s.flush_src.send //= s.dut.flush_req

        s.dut.itlb_req //= s.itlb.lookup
        s.dut.mem_req //= s.mem.recv_req
        s.dut.icache_to_fetch //= s.resp_sink.recv
        s.dut.flush_ack //= s.flush_sink.recv

        # Sources must drive inputs before the DUT processes them.
        s.add_constraints(
            U(s.fetch_src.up_drive) < U(s.dut.up_process_request),
            U(s.mem_resp_src.up_drive) < U(s.dut.up_process_request),
            U(s.itlb_resp_src.up_drive) < U(s.dut.up_process_request),
            U(s.flush_src.up_drive) < U(s.dut.up_process_request),
        )


def make_icache_harness(itlb_lookup_fn=None, **kwargs):
    """Create an ICacheCL DUT in a test harness with simulation setup."""
    harness = ICacheTestHarness(
        itlb_lookup_fn=itlb_lookup_fn,
        **kwargs
    )
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness


def make_icache(**kwargs):
    """Create an ICacheCL DUT with real pymtl3 simulation setup."""
    from o3.icache_cl import ICacheCL

    defaults = {
        "cfg_addr_width": 64,
        "cfg_cache_size": 256,
        "cfg_assoc": 2,
        "cfg_cache_line_width": 64,
        "cfg_itlb_size": 16,
        "cfg_num_mshrs": 4,
        "cfg_max_waiters": 8,
        "cfg_page_offset_width": 12,
        "cfg_asid_width": 16,
        "cfg_fault_width": 8,
        "cfg_txn_id_width": 16,
        "cfg_max_threads": 1,
        "cfg_thread_id_width": 1,
    }
    defaults.update(kwargs)
    dut = ICacheCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_fetch_req(**kwargs):
    """Create a FetchToICacheReq with default values."""
    from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

    return FetchToICacheReq(**kwargs)


def make_icache_resp(**kwargs):
    """Create an ICacheToFetchResp with default values."""
    from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

    return ICacheToFetchResp(**kwargs)


def make_itlb_resp(**kwargs):
    """Create an ICacheITLBResp with default values."""
    from o3.interfaces.icache_itlb_ifc import ICacheITLBResp

    return ICacheITLBResp(**kwargs)


def make_mem_resp(**kwargs):
    """Create an ICacheMemResp with default values."""
    from o3.interfaces.icache_mem_ifc import ICacheMemResp

    return ICacheMemResp(**kwargs)


def make_flush_req(**kwargs):
    """Create an ICacheFlushReq with default values."""
    from o3.interfaces.icache_flush_ifc import ICacheFlushReq

    return ICacheFlushReq(**kwargs)
