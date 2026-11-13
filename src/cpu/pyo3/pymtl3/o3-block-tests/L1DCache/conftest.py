"""Shared test infrastructure for L1DCacheCL block tests.

Mirrors o3-block-tests/ICache/conftest.py: import real pymtl3 first, then a
local sys.path + dummy o3/o3.interfaces package bootstrap so the test suite
imports o3.* modules without pulling the full pipeline.

The harness wires L1DCacheCL against a scripted PL2 responder stub and a
scripted CacheCtrl driver (spec §9: block tests stub PL2 and CacheCtrl).
All DUT inputs are driven by scheduled sources so injection precedes the
DUT's @update_once phases (explicit U(src.up_drive) < U(dut.up_once_*)
constraints).
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------

import pymtl3  # noqa: F401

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
    if getattr(_existing, "__path__", None) != [_o3_path]:
        _existing.__path__ = [_o3_path]
    _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    if getattr(_existing, "__path__", None) != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest  # noqa: E402

from pymtl3 import *  # noqa: E402,F401,F403

from o3.interfaces.cache_ctrl_ifc import (  # noqa: E402
    CacheCtrlAck,
    CacheCtrlCmd,
    EvictNotify,
)
from o3.interfaces.l1d_pl2_ifc import (  # noqa: E402
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from o3.interfaces.lsq_dcache_ifc import (  # noqa: E402
    CboType,
    LoadDCacheResp,
    LoadToDCacheReq,
    MemoryType,
    StoreDCacheResp,
    StoreToDCacheReq,
    VAProbeCancel,
    VAProbePA,
    VAProbeReq,
    VAProbeResp,
)

CACHEABLE = MemoryType.CACHEABLE.value
NC = MemoryType.NC.value
IO = MemoryType.IO.value
CBO_NONE = CboType.NONE.value
CBO_INVAL = CboType.INVAL.value
CBO_CLEAN = CboType.CLEAN.value
CBO_FLUSH = CboType.FLUSH.value
CBO_ZERO = CboType.ZERO.value


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests (LQCore precedent)."""
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()
    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()


# ---------------------------------------------------------------------------
# Test models
# ---------------------------------------------------------------------------


class InputSource(Component):
    """Scheduled source driving one DUT CalleeIfcCL input.

    Tests set ``s.pending``; the source's @update_once sends it when the
    DUT is ready and clears the slot (holds + retries otherwise).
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


class RespSink(Component):
    """Callee-to-list sink with test-controlled backpressure."""

    def construct(s, Type, depth=64):
        s._items = []
        s.stall = False

        def _recv(msg):
            s._items.append(msg)

        s.recv = CalleeIfcCL(
            method=_recv,
            rdy=lambda: (not s.stall) and len(s._items) < depth,
            Type=Type,
        )

    def pop_all(s):
        out = list(s._items)
        s._items.clear()
        return out

    def count(s):
        return len(s._items)


class StubPL2(Component):
    """Scripted PL2 responder (spec §9).

    - Every forwarded l1d_pl2_load_req / l1d_pl2_store_req is recorded in
      ``s.load_reqs`` / ``s.store_reqs`` for want_refill / unconditional
      forward assertions.
    - Tests script responses and refill pushes by appending to
      ``s.out_load_resp`` / ``s.out_store_resp`` / ``s.out_refill``; the
      source drains one entry per cycle per port, rdy()-guarded (so the
      DUT's pl2_refill_push backpressure is naturally exercised).
    - ``s.req_rdy`` gates the two request channels (backpressure knob);
      ``s.store_rdy`` gates only the store channel (scripted drain-write
      stalls, §3.8 — the load channel keeps flowing).
    """

    def construct(s):
        s.load_reqs = []
        s.store_reqs = []
        s.out_load_resp = []
        s.out_store_resp = []
        s.out_refill = []
        s.req_rdy = True
        s.store_rdy = True

        def _load_req_recv(msg: L1DPL2LoadReq):
            s.load_reqs.append(msg)

        def _store_req_recv(msg: L1DPL2StoreReq):
            s.store_reqs.append(msg)

        s.load_req = CalleeIfcCL(
            method=_load_req_recv, rdy=lambda: s.req_rdy, Type=L1DPL2LoadReq
        )
        s.store_req = CalleeIfcCL(
            method=_store_req_recv,
            rdy=lambda: s.req_rdy and s.store_rdy,
            Type=L1DPL2StoreReq,
        )

        s.load_resp_send = CallerIfcCL(Type=L1DPL2LoadResp)
        s.store_resp_send = CallerIfcCL(Type=L1DPL2StoreResp)
        s.refill_send = CallerIfcCL(Type=PL2RefillPush)

        @update_once
        def up_drive():
            if s.out_load_resp and s.load_resp_send.rdy():
                s.load_resp_send(s.out_load_resp.pop(0))
            if s.out_store_resp and s.store_resp_send.rdy():
                s.store_resp_send(s.out_store_resp.pop(0))
            if s.out_refill and s.refill_send.rdy():
                s.refill_send(s.out_refill.pop(0))

        s.up_drive = up_drive


class L1DTestHarness(Component):
    """DUT + stub PL2 + scheduled sources + capture sinks."""

    def construct(s, **dut_kwargs):
        from o3.l1dcache_cl import L1DCacheCL

        s.dut = L1DCacheCL(**dut_kwargs)
        s.pl2 = StubPL2()

        s.src_load = InputSource(Type=LoadToDCacheReq)
        s.src_store = InputSource(Type=StoreToDCacheReq)
        s.src_probe_a = InputSource(Type=VAProbeReq)
        s.src_probe_b = InputSource(Type=VAProbePA)
        s.src_probe_cancel = InputSource(Type=VAProbeCancel)
        s.src_ctrl = InputSource(Type=CacheCtrlCmd)

        s.sink_load = RespSink(Type=LoadDCacheResp)
        s.sink_store = RespSink(Type=StoreDCacheResp)
        s.sink_probe = RespSink(Type=VAProbeResp)
        s.sink_ack = RespSink(Type=CacheCtrlAck)
        s.sink_evict = RespSink(Type=EvictNotify)

        # Sources -> DUT callee inputs
        s.src_load.send //= s.dut.lsq_dcache_load_pa_req
        s.src_store.send //= s.dut.lsq_dcache_store_pa_req
        s.src_probe_a.send //= s.dut.lsq_dcache_va_probe_req
        s.src_probe_b.send //= s.dut.lsq_dcache_va_probe_pa
        s.src_probe_cancel.send //= s.dut.lsq_dcache_va_probe_cancel
        s.src_ctrl.send //= s.dut.cache_ctrl_cmd
        s.pl2.load_resp_send //= s.dut.l1d_pl2_load_resp
        s.pl2.store_resp_send //= s.dut.l1d_pl2_store_resp
        s.pl2.refill_send //= s.dut.pl2_refill_push

        # DUT caller outputs -> sinks / stub
        s.dut.lsq_dcache_load_resp //= s.sink_load.recv
        s.dut.lsq_dcache_store_resp //= s.sink_store.recv
        s.dut.lsq_dcache_va_probe_resp //= s.sink_probe.recv
        s.dut.cache_ctrl_ack //= s.sink_ack.recv
        s.dut.evict_notify //= s.sink_evict.recv
        s.dut.l1d_pl2_load_req //= s.pl2.load_req
        s.dut.l1d_pl2_store_req //= s.pl2.store_req

        # Injection precedes DUT processing (spec §4.1 M(recv) < U(...)).
        s.add_constraints(
            U(s.src_load.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.src_store.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.src_probe_a.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.src_probe_b.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.src_probe_cancel.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.src_ctrl.up_drive) < U(s.dut.up_once_stage_refill),
            U(s.pl2.up_drive) < U(s.dut.up_once_stage_refill),
            # Probe Phase A is buffered before Phase B matches its key.
            U(s.src_probe_a.up_drive) < U(s.src_probe_b.up_drive),
            # A cancel never passes its own req (same pairing rule).
            U(s.src_probe_a.up_drive) < U(s.src_probe_cancel.up_drive),
        )


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------

# Small deterministic geometry: 512 B, 2-way -> 4 sets (plan T6 Step 1).
_SMALL_CFG = {
    "cfg_l1d_size": 512,
    "cfg_assoc": 2,
}


def make_l1dcache(**kwargs):
    """Bare L1DCacheCL DUT (small geometry default), applied + reset."""
    from o3.l1dcache_cl import L1DCacheCL

    cfg = dict(_SMALL_CFG)
    cfg.update(kwargs)
    dut = L1DCacheCL(**cfg)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_harness(**kwargs):
    """Fully wired L1D harness (small geometry default), applied + reset."""
    cfg = dict(_SMALL_CFG)
    cfg.update(kwargs)
    h = L1DTestHarness(**cfg)
    h.apply(DefaultPassGroup())
    h.sim_reset()
    return h


def make_load_req(**kwargs):
    return LoadToDCacheReq(**kwargs)


def make_store_req(**kwargs):
    return StoreToDCacheReq(**kwargs)


def make_probe_req(**kwargs):
    return VAProbeReq(**kwargs)


def make_probe_pa(**kwargs):
    return VAProbePA(**kwargs)


def make_probe_cancel(**kwargs):
    return VAProbeCancel(**kwargs)


def make_pl2_load_resp(**kwargs):
    return L1DPL2LoadResp(**kwargs)


def make_pl2_store_resp(**kwargs):
    return L1DPL2StoreResp(**kwargs)


def make_refill(line_addr, line_data):
    return PL2RefillPush(line_addr=line_addr, line_data=line_data)


def make_ctrl_cmd(**kwargs):
    return CacheCtrlCmd(**kwargs)


# ---------------------------------------------------------------------------
# Address / line helpers
# ---------------------------------------------------------------------------


def line_addr_of(addr):
    return addr & ~63


def line_from_bytes(byte_vals):
    """Build a 512-bit line: byte_vals[i] is byte i of the line."""
    data = 0
    for i, b in enumerate(byte_vals):
        data |= (b & 0xFF) << (8 * i)
    return data


def make_line(fill=0x11):
    """A line whose 64 bytes are all `fill`, except byte i == i for tests
    that need position-distinctive content is built via line_from_bytes."""
    return line_from_bytes([fill] * 64)


def line_byte(line, i):
    return (line >> (8 * i)) & 0xFF


def fill_line(dut, addr, data, way):
    """Gray-box preload: install `data` at (set(addr), way) as a valid line."""
    idx = dut._extract_index(addr)
    dut.state_tag_valid[idx][way] = True
    dut.state_tag_tag[idx][way] = dut._extract_tag(addr)
    dut.state_data[idx][way] = data


def tick(h, n=1):
    for _ in range(n):
        h.sim_tick()


def wait_for(h, sink, n, max_ticks=50):
    """Tick until `sink` holds >= n items; returns ticks consumed."""
    for i in range(max_ticks):
        if sink.count() >= n:
            return i
        h.sim_tick()
    raise AssertionError(f"timeout waiting for {n} items (got {sink.count()})")
