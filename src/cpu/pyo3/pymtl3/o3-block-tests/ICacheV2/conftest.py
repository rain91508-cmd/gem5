"""Shared test infrastructure for ICacheV2CL (VIPT) block tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy (same as o3-block-tests/ICache/conftest.py):
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)

All DUT inputs are driven by scheduled source components so that the
simulation ordering between testbench injection and DUT @update_once
blocks is well-defined.

The ITLB is stubbed at the port level (o3-block-tests/ITLB/ tests the real
ITLBCL): `StubITLB` answers `itlb_req` over `itlb_resp` with a nominal
one-cycle latency and supports per-txn hold/release for late and
out-of-order translation tests.  Memory is a request recorder plus a
manually driven `mem_resp` source.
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

from o3.interfaces.fetch_icache_ifc import (
    FetchToICacheReq,
    ICacheToFetchResp,
)
from o3.interfaces.icache_flush_ifc import ICacheFlushAck, ICacheFlushReq
from o3.interfaces.icache_mem_ifc import ICacheMemReq, ICacheMemResp
from o3.interfaces.itlb_ifc import ITLBReq, ITLBResp

# Import the DUT module here so its pymtl3 class bindings are established at
# conftest import time (avoids late-import class-identity splits).
import o3.icache_v2_cl  # noqa: F401
from o3.icache_v2_cl import ICacheV2CL


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


class StubITLB(Component):
    """Port-level ITLB stub: `itlb_req` callee / `itlb_resp` caller.

    Nominal one-cycle translation latency: a request received in cycle N is
    answered in cycle N+1 (the real ITLBCL's nominal shape).  Responses are
    matched by txn_id.

    Test controls (mutated between sim_ticks, like the preload helpers in
    o3-block-tests/ITLB/conftest.py):
      - translate_fn(req) -> (paddr, fault, fault_addr, perm)
      - hold: set of txn_ids whose responses park until release(txn)
      - hold_all: park every response until release(txn)
      - release(txn): move a parked response to the send queue
      - sent: log of ITLBResp already delivered
    """

    def construct(s, translate_fn=None):
        if translate_fn is None:
            translate_fn = lambda r: (r.itlb_req_vaddr, 0, 0, 0x7)
        s.translate_fn = translate_fn
        s.hold = set()
        s.hold_all = False
        s.sent = []
        s.received = []

        s._pending_in = []
        s._state_resps = []
        s._state_held = []
        s._next_resps = []
        s._next_resp_pop = False

        def _req_method(req: ITLBReq):
            s._pending_in.append(req)

        def _req_rdy():
            return len(s._pending_in) < 8

        s.itlb_req = CalleeIfcCL(
            method=_req_method, rdy=_req_rdy, Type=ITLBReq
        )
        s.itlb_resp = CallerIfcCL(Type=ITLBResp)

        def _compute(req: ITLBReq) -> ITLBResp:
            paddr, fault, fault_addr, perm = s.translate_fn(req)
            return ITLBResp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=paddr,
                itlb_resp_perm=perm,
                itlb_resp_fault=fault,
                itlb_resp_fault_addr=fault_addr,
            )

        s._compute = _compute

        @update_once
        def up_service():
            # Translate newly arrived requests (same cycle the DUT calls).
            s._next_resps = []
            while s._pending_in:
                req = s._pending_in.pop(0)
                s.received.append(req)
                resp = _compute(req)
                if s.hold_all or req.itlb_req_txn_id in s.hold:
                    s._next_resps.append(("hold", resp))
                else:
                    s._next_resps.append(("send", resp))

        @update_once
        def up_send():
            s._next_resp_pop = False
            if s._state_resps and s.itlb_resp.rdy():
                s.itlb_resp(s._state_resps[0])
                s.sent.append(s._state_resps[0])
                s._next_resp_pop = True

        s.up_service = up_service
        s.up_send = up_send

        @update_ff
        def up_commit():
            if s.reset:
                s._pending_in = []
                s._state_resps = []
                s._state_held = []
            else:
                for kind, resp in s._next_resps:
                    if kind == "send":
                        s._state_resps.append(resp)
                    else:
                        s._state_held.append(resp)
                if s._next_resp_pop and s._state_resps:
                    s._state_resps.pop(0)

        s.add_constraints(
            M(s.itlb_req) < U(up_service),
        )

    def release(s, txn_id):
        for i, r in enumerate(s._state_held):
            if r.itlb_resp_txn_id == txn_id:
                s._state_resps.append(s._state_held.pop(i))
                return True
        return False


class TestMem(Component):
    """Memory request recorder (memory responses are injected by tests)."""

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

    def construct(s, Type, depth=64):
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

    Tests set ``s.pending``; the source's @update_once block calls the output
    port and clears the pending slot.  The request is held (and retried next
    cycle) while the DUT's ``rdy()`` is False, so a backed-up DUT never loses
    an injected request.
    """

    def construct(s, Type):
        s.pending = None
        s.send = CallerIfcCL(Type=Type)

        @update_once
        def up_drive():
            if s.pending is not None and s.send.rdy():
                s.send(s.pending)
                s.pending = None

        s.up_drive = up_drive


class ICacheV2TestHarness(Component):
    """ICacheV2CL DUT + connected test models."""

    def construct(s, translate_fn=None, **icache_kwargs):
        s.dut = ICacheV2CL(**icache_kwargs)
        s.itlb = StubITLB(translate_fn=translate_fn)
        s.mem = TestMem()
        s.resp_sink = RespSink(Type=ICacheToFetchResp)
        s.flush_sink = RespSink(Type=ICacheFlushAck)

        # Scheduled input sources for the DUT's remaining CalleeIfcCL inputs
        s.fetch_src = InputSource(Type=FetchToICacheReq)
        s.mem_resp_src = InputSource(Type=ICacheMemResp)
        s.flush_src = InputSource(Type=ICacheFlushReq)

        s.fetch_src.send //= s.dut.icache_from_fetch
        s.mem_resp_src.send //= s.dut.mem_resp
        s.flush_src.send //= s.dut.flush_req
        s.dut.itlb_req //= s.itlb.itlb_req
        s.dut.itlb_resp //= s.itlb.itlb_resp
        s.dut.mem_req //= s.mem.recv_req
        s.dut.icache_to_fetch //= s.resp_sink.recv
        s.dut.flush_ack //= s.flush_sink.recv

        # Sources must drive inputs before the DUT processes them.
        s.add_constraints(
            U(s.fetch_src.up_drive) < U(s.dut.up_process),
            U(s.mem_resp_src.up_drive) < U(s.dut.up_process),
            U(s.flush_src.up_drive) < U(s.dut.up_process),
        )


DEFAULT_CFG = {
    "cfg_addr_width": 64,
    "cfg_cache_size": 512,
    "cfg_assoc": 2,
    "cfg_cache_line_width": 64,
    "cfg_num_mshrs": 4,
    "cfg_max_waiters": 8,
    "cfg_twb_size": 4,
    "cfg_page_offset_width": 12,
    "cfg_asid_width": 16,
    "cfg_fault_width": 8,
    "cfg_txn_id_width": 16,
    "cfg_max_threads": 1,
    "cfg_thread_id_width": 1,
}


def make_icache_v2_harness(translate_fn=None, **kwargs):
    """Create an ICacheV2CL DUT in a test harness with simulation setup."""
    cfg = dict(DEFAULT_CFG)
    cfg.update(kwargs)
    harness = ICacheV2TestHarness(translate_fn=translate_fn, **cfg)
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness


def make_icache_v2(**kwargs):
    """Create a bare ICacheV2CL DUT with real pymtl3 simulation setup."""
    cfg = dict(DEFAULT_CFG)
    cfg.update(kwargs)
    dut = ICacheV2CL(**cfg)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_fetch_req(**kwargs):
    """Create a FetchToICacheReq with default values."""
    return FetchToICacheReq(**kwargs)


def make_mem_resp(**kwargs):
    """Create an ICacheMemResp with default values."""
    return ICacheMemResp(**kwargs)


def make_flush_req(**kwargs):
    """Create an ICacheFlushReq with default values."""
    return ICacheFlushReq(**kwargs)


def make_itlb_resp(**kwargs):
    """Create an ITLBResp with default values."""
    return ITLBResp(**kwargs)


def tick(harness):
    """Advance one cycle and return fetch responses produced this cycle."""
    harness.sim_tick()
    return harness.resp_sink.pop_all()


def run(harness, n):
    """Advance n cycles, returning all fetch responses seen."""
    resps = []
    for _ in range(n):
        resps.extend(tick(harness))
    return resps


def await_resp(harness, txn_id, max_cycles=40):
    """Tick until the response for txn_id arrives; return it.

    Responses for OTHER transactions seen along the way are stashed on the
    harness and returned by later await_resp calls (coalesced fills answer
    several waiters in one cycle).
    """
    stash = getattr(harness, "_resp_stash", [])
    for r in list(stash):
        if r.icache_resp_txn_id == txn_id:
            stash.remove(r)
            return r
    got = []
    for _ in range(max_cycles):
        got.extend(tick(harness))
        for r in list(got):
            if r.icache_resp_txn_id == txn_id:
                got.remove(r)
                stash.extend(got)
                harness._resp_stash = stash
                return r
    raise AssertionError(
        f"no response for txn {txn_id} within {max_cycles} cycles; got "
        f"{[(r.icache_resp_txn_id, r.icache_resp_fault) for r in got]}"
    )


def inject_fetch(harness, txn_id, vaddr, size=64, tid=0):
    """Schedule a fetch request (held until the DUT accepts it)."""
    harness.fetch_src.pending = make_fetch_req(
        icache_req_valid=True,
        icache_req_vaddr=vaddr,
        icache_req_tid=tid,
        icache_req_txn_id=txn_id,
        icache_req_size=size,
    )


def inject_mem_resp(harness, mshr_id, data, error=False):
    """Schedule a memory response (held until the DUT accepts it)."""
    harness.mem_resp_src.pending = make_mem_resp(
        mem_resp_valid=True,
        mem_resp_data=data,
        mem_resp_mshr_id=mshr_id,
        mem_resp_error=error,
    )


def fill_cache_line(dut, vaddr, paddr, data, way=0):
    """Manually preload one cache line (used by hit/flush tests)."""
    index = dut._extract_index(vaddr)
    ptag = dut._extract_ptag(paddr)
    dut._state_tag_ptag[index][way] = ptag
    dut._state_tag_valid[index][way] = True
    dut._state_data[index][way] = data


def distinct_line():
    """A line in which every byte differs, so a window mix-up cannot hide."""
    line = 0
    for byte in range(64):
        line |= (0x10 + byte) << (byte * 8)
    return line


def window_of(line, vaddr, size):
    """Test-side mirror of the ruled window extraction."""
    if size == 64:
        return line
    offset = vaddr & 63
    return (line >> (offset * 8)) & ((1 << (size * 8)) - 1)
