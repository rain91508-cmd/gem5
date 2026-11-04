"""Shared test infrastructure for CacheCtrlCL block tests.

Mirrors o3-block-tests/L1DCache/conftest.py: import real pymtl3 first, then a
local sys.path + dummy o3/o3.interfaces package bootstrap so the test suite
imports o3.* modules without pulling the full pipeline.

The harness wires CacheCtrlCL against two scripted CacheCtrl targets
(L1D/PL2 stand-ins, spec §9: block tests stub the caches) and capture
sinks for the `release` and aggregated `cache_ctrl_ack` outputs.  The
DUT's intake is registered (recv -> @update_ff), so no same-cycle
scheduling constraints are required; tests drive inputs through the
scheduled InputSource components.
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

import pytest  # noqa: F401

from pymtl3 import *  # noqa: E402,F401,F403

from o3.interfaces.cache_ctrl_ifc import (  # noqa: E402
    CacheCtrlAck,
    CacheCtrlCmd,
    EvictNotify,
)

CBO_INVAL = 1
CBO_CLEAN = 2
CBO_FLUSH = 3


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests (L1DCache precedent)."""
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


class StubTarget(Component):
    """Scripted CacheCtrl target (L1D/PL2 stand-in, spec §9).

    - Every fanned-out cache_ctrl_cmd is recorded in ``s.cmds``.
    - Tests script acks by appending to ``s.out_ack``; the source drains one
      entry per cycle, rdy()-guarded (mirrors the target's registered ack).
    - ``s.cmd_rdy`` gates the command channel (per-target backpressure knob).
    """

    def construct(s):
        s.cmds = []
        s.out_ack = []
        s.cmd_rdy = True

        def _cmd_recv(msg: CacheCtrlCmd):
            s.cmds.append(msg)

        s.cmd = CalleeIfcCL(
            method=_cmd_recv, rdy=lambda: s.cmd_rdy, Type=CacheCtrlCmd
        )

        s.ack_send = CallerIfcCL(Type=CacheCtrlAck)

        @update_once
        def up_drive():
            if s.out_ack and s.ack_send.rdy():
                s.ack_send(s.out_ack.pop(0))

        s.up_drive = up_drive


class CacheCtrlTestHarness(Component):
    """DUT + two stub targets + scheduled sources + capture sinks."""

    def construct(s, **dut_kwargs):
        from o3.cache_ctrl_cl import CacheCtrlCL

        s.dut = CacheCtrlCL(**dut_kwargs)

        s.target_l1d = StubTarget()
        s.target_pl2 = StubTarget()

        s.src_evict = InputSource(Type=EvictNotify)
        s.src_ctrl = InputSource(Type=CacheCtrlCmd)

        s.sink_release = RespSink(Type=EvictNotify)
        s.sink_ack = RespSink(Type=CacheCtrlAck)

        # Sources -> DUT callee inputs
        s.src_evict.send //= s.dut.evict_notify
        s.src_ctrl.send //= s.dut.cache_ctrl_cmd

        # DUT fan-out -> stub targets; scripted acks back
        s.dut.cache_ctrl_cmd_l1d //= s.target_l1d.cmd
        s.dut.cache_ctrl_cmd_pl2 //= s.target_pl2.cmd
        s.target_l1d.ack_send //= s.dut.cache_ctrl_ack_l1d
        s.target_pl2.ack_send //= s.dut.cache_ctrl_ack_pl2

        # DUT caller outputs -> sinks (v1: TB sinks both — spec §1.2/§1.8)
        s.dut.release //= s.sink_release.recv
        s.dut.cache_ctrl_ack //= s.sink_ack.recv


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------


def make_harness(**kwargs):
    """Fully wired CacheCtrl harness (default release queue depth 8)."""
    h = CacheCtrlTestHarness(**kwargs)
    h.apply(DefaultPassGroup())
    h.sim_reset()
    return h


def make_ctrl_cmd(**kwargs):
    return CacheCtrlCmd(**kwargs)


def make_ack(**kwargs):
    return CacheCtrlAck(**kwargs)


def make_evict(line_addr):
    return EvictNotify(line_addr=line_addr)


def tick(h, n=1):
    for _ in range(n):
        h.sim_tick()
