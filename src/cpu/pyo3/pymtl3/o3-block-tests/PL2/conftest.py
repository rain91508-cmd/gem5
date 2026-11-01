"""Shared test infrastructure for PL2CacheCL block tests.

Mirrors `o3-block-tests/ICache/conftest.py`:
  1. Import real pymtl3 FIRST (before any local path manipulation).
  2. Add the local pymtl3/ directory to sys.path for o3.* imports.
  3. Create dummy 'o3' / 'o3.interfaces' package modules so o3/__init__
     does not pull in the full pipeline.

Infrastructure (PL2_Block_Spec.md §9):
  - PL2TestHarness: DUT + connected test models; tests drive the DUT
    CalleeIfcCL inputs through scheduled InputSource components and read
    the CallerIfcCL outputs through capture sinks.
  - StubMem: scriptable memory on the §1.6–§1.7 contract — id-matched
    split-transaction responder with programmable per-request latency,
    byte-addressable backing store, injectable errors, and a request trace
    (tick-stamped) for ordering / counter assertions.
  - CaptureSink: capture-list sinks with test-controlled `rdy()`
    backpressure (used for pl2_refill_push pressure tests).
  - InputSource: scheduled driver for each DUT CalleeIfcCL input.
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
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if getattr(_existing, "__package__", None) != "o3":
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
    if getattr(_existing, "__package__", None) != "o3.interfaces":
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest  # noqa: F401

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    DefaultPassGroup,
    U,
    update_ff,
    update_once,
)

from o3.interfaces.cache_ctrl_ifc import CacheCtrlAck, CacheCtrlCmd
from o3.interfaces.l1d_pl2_ifc import (
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from o3.pl2_cache_cl import PL2MemReq, PL2MemResp  # noqa: E402


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


class _Clock:
    """Shared monotonic tick stamp (advanced by the harness @update_ff)."""

    def __init__(self):
        self.tick = 0


class CaptureSink(Component):
    """Callee-to-list sink with test-controlled rdy() backpressure.

    Records (cycle, message) pairs.  `rdy_en` models the peer's accept
    readiness (used to stall pl2_refill_push / response channels).
    """

    def construct(s, Type, clock, depth=256):
        s._items = []
        s._clock = clock
        s._depth = depth
        s.rdy_en = True

        def _recv(msg):
            s._items.append((s._clock.tick, msg))

        s.recv = CalleeIfcCL(
            method=_recv, rdy=lambda: s.rdy_en and len(s._items) < s._depth,
            Type=Type,
        )

    def pop_all(s):
        out = list(s._items)
        s._items.clear()
        return out

    def count(s):
        return len(s._items)


class InputSource(Component):
    """Scheduled source driving one DUT CalleeIfcCL input.

    Tests set ``s.pending`` to a message; the @update_once block calls the
    DUT when the DUT's rdy() allows, otherwise the message stays pending
    (modeling "L1D holds the request").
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


class StubMem(Component):
    """Scriptable memory on the PL2 §1.6–§1.7 memory port.

    - id-matched split-transaction responder: accepts pl2_mem_req into a
      fixed pending table, responds on pl2_mem_resp after a programmable
      latency (default `latency`; per-request override via
      `latency_script`).
    - backing store: `mem` maps line_addr -> 512-bit line data; unmapped
      lines read as `line_pattern(line_addr)` (byte i = line_no + i).
    - error injection: `fail_next` (countdown) and `fail_ids` (id set).
    - `reqs` is a tick-stamped trace of accepted requests for ordering /
      counter assertions.
    """

    def construct(s, latency=3, clock=None, capacity=64):
        s.latency = latency
        s.latency_script = []
        s.fail_next = 0
        s.fail_ids = set()
        s.rdy_en = True
        s.mem = {}
        s.reqs = []  # (tick, PL2MemReq)
        s.resps = []  # (tick, PL2MemResp)
        s._clock = clock if clock is not None else _Clock()
        s._pending = []  # dicts: req, countdown, resp, sent
        s._next_sent = []

        def _line_pattern(line_addr):
            base = (line_addr >> 6) & 0xFF
            line = 0
            for i in range(64):
                line |= ((base + i) & 0xFF) << (8 * i)
            return line

        s.line_pattern = _line_pattern

        def _line_of(paddr):
            return paddr & ~63

        def _resp_payload(req):
            error = s.fail_next > 0 or req.id in s.fail_ids
            if error:
                return PL2MemResp(id=req.id, data=0, error=True)
            if req.is_write:
                line_addr = _line_of(req.paddr)
                if req.size == 64:
                    s.mem[line_addr] = req.data & ((1 << 512) - 1)
                else:
                    line = s.mem.get(line_addr, _line_pattern(line_addr))
                    off = req.paddr & 63
                    mask = ((1 << (req.size * 8)) - 1) << (8 * off)
                    line = (line & ~mask) | (
                        (req.data & ((1 << (req.size * 8)) - 1)) << (8 * off)
                    )
                    s.mem[line_addr] = line
                return PL2MemResp(id=req.id, data=0, error=False)
            if req.size == 64:
                data = s.mem.get(_line_of(req.paddr), _line_pattern(req.paddr))
            else:
                line = s.mem.get(_line_of(req.paddr), _line_pattern(req.paddr))
                off = req.paddr & 63
                data = (line >> (8 * off)) & ((1 << (req.size * 8)) - 1)
            return PL2MemResp(id=req.id, data=data, error=False)

        def _recv_req(req: PL2MemReq):
            assert len(s._pending) < capacity, "StubMem: request table full"
            s.reqs.append((s._clock.tick, req))
            resp = _resp_payload(req)  # before fail_next decrement
            if s.fail_next > 0:
                s.fail_next -= 1
            if s.latency_script:
                lat = s.latency_script.pop(0)
            else:
                lat = s.latency
            s._pending.append({"req": req, "countdown": lat, "resp": resp})

        s.recv_req = CalleeIfcCL(
            method=_recv_req,
            rdy=lambda: s.rdy_en and len(s._pending) < capacity,
            Type=PL2MemReq,
        )

        s.resp = CallerIfcCL(Type=PL2MemResp)

        @update_ff
        def up_advance():
            if s.reset:
                s._pending = []
                s._next_sent = []
            else:
                for idx in s._next_sent:
                    s._pending[idx]["sent"] = True
                s._pending = [
                    e for e in s._pending if not e.get("sent", False)
                ]
                s._next_sent = []
                for e in s._pending:
                    if e["countdown"] > 0:
                        e["countdown"] -= 1

        @update_once
        def up_send():
            for (i, e) in enumerate(s._pending):
                if e.get("sent", False) or e["countdown"] > 0:
                    continue
                if not s.resp.rdy():
                    return
                s.resp(e["resp"])
                s.resps.append((s._clock.tick, e["resp"]))
                s._next_sent.append(i)
                return  # one response per cycle (DUT intake is 1-deep)

        s.up_send = up_send


class PL2TestHarness(Component):
    """PL2CacheCL DUT + stub memory + capture sinks + input sources."""

    def construct(s, mem_latency=3, **pl2_kwargs):
        from o3.pl2_cache_cl import PL2CacheCL

        s.clock = _Clock()
        s.dut = PL2CacheCL(**pl2_kwargs)
        s.mem = StubMem(latency=mem_latency, clock=s.clock)
        s.load_sink = CaptureSink(Type=L1DPL2LoadResp, clock=s.clock)
        s.store_sink = CaptureSink(Type=L1DPL2StoreResp, clock=s.clock)
        s.push_sink = CaptureSink(Type=PL2RefillPush, clock=s.clock)
        s.ack_sink = CaptureSink(Type=CacheCtrlAck, clock=s.clock)

        s.load_src = InputSource(Type=L1DPL2LoadReq)
        s.store_src = InputSource(Type=L1DPL2StoreReq)
        s.ctrl_src = InputSource(Type=CacheCtrlCmd)

        # Wiring (§1.1–§1.9)
        s.load_src.send //= s.dut.l1d_pl2_load_req
        s.store_src.send //= s.dut.l1d_pl2_store_req
        s.ctrl_src.send //= s.dut.cache_ctrl_cmd
        s.mem.resp //= s.dut.pl2_mem_resp
        s.dut.pl2_mem_req //= s.mem.recv_req
        s.dut.l1d_pl2_load_resp //= s.load_sink.recv
        s.dut.l1d_pl2_store_resp //= s.store_sink.recv
        s.dut.pl2_refill_push //= s.push_sink.recv
        s.dut.cache_ctrl_ack //= s.ack_sink.recv

        # Same-cycle ordering: sources/memory inject before DUT processing.
        s.add_constraints(
            U(s.load_src.up_drive) < U(s.dut.up_once_intake),
            U(s.store_src.up_drive) < U(s.dut.up_once_intake),
            U(s.ctrl_src.up_drive) < U(s.dut.up_once_intake),
            U(s.mem.up_send) < U(s.dut.up_once_fill),
        )

        @update_ff
        def up_clock():
            if not s.reset:
                s.clock.tick += 1

    # ---- test driving helpers (called between sim_ticks) ----------------

    def inject_load(s, **kwargs):
        assert s.load_src.pending is None, "load source still busy"
        s.load_src.pending = L1DPL2LoadReq(**kwargs)

    def inject_store(s, **kwargs):
        assert s.store_src.pending is None, "store source still busy"
        s.store_src.pending = L1DPL2StoreReq(**kwargs)

    def inject_ctrl(s, **kwargs):
        assert s.ctrl_src.pending is None, "ctrl source still busy"
        s.ctrl_src.pending = CacheCtrlCmd(**kwargs)


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------

_SMALL = {
    "cfg_pl2_size": 128,
    "cfg_assoc": 2,
    "cfg_num_mshrs": 4,
    "cfg_max_waiters": 4,
    "cfg_num_wb_entries": 4,
    "cfg_num_nc_slots": 2,
    "cfg_push_queue_depth": 4,
}


def small_cfg(**overrides):
    """Deterministic 1-set/2-way geometry (every 3rd line evicts)."""
    cfg = dict(_SMALL)
    cfg.update(overrides)
    return cfg


def make_pl2_harness(mem_latency=3, **pl2_kwargs):
    """Create a PL2CacheCL DUT in the test harness with simulation set up."""
    harness = PL2TestHarness(mem_latency=mem_latency, **pl2_kwargs)
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness


def make_pl2(**pl2_kwargs):
    """Create a bare PL2CacheCL DUT (construction/reset introspection)."""
    from o3.pl2_cache_cl import PL2CacheCL

    defaults = dict(_SMALL)
    defaults.update(pl2_kwargs)
    dut = PL2CacheCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def preload_line(h, line_addr, line_data, dirty=False, way=None):
    """White-box poke: install a line directly into the arrays.

    Used to set up hit/eviction scenarios without a full miss round trip.
    """
    dut = h.dut
    index = dut._index_of(line_addr)
    tag = dut._tag_of(line_addr)
    if way is None:
        way = dut._plru_walk(dut._state_repl_bits[index])
    dut._state_valid[index][way] = True
    dut._state_tag[index][way] = tag
    dut._state_data[index][way] = line_data
    dut._state_dirty[index][way] = dirty
    return way


def mshrs_in_use(h):
    return [m for m in h.dut._state_mshr if m.valid]


def wb_in_use(h):
    return [w for w in h.dut._state_wb_buf if w.valid]


def nc_in_use(h):
    return [n for n in h.dut._state_nc_slot if n.valid]


def push_q_in_use(h):
    return [p for p in h.dut._state_push_q if p.valid]


def mem_reqs(h):
    """(tick, PL2MemReq) trace."""
    return list(h.mem.reqs)


def run(h, n=1):
    for _ in range(n):
        h.sim_tick()


def collect(h):
    """Pop all responses produced so far as {load, store, push, ack}."""
    return {
        "load": h.load_sink.pop_all(),
        "store": h.store_sink.pop_all(),
        "push": h.push_sink.pop_all(),
        "ack": h.ack_sink.pop_all(),
    }


class Recorder:
    """Tick-and-collect helper: accumulates (tick, msg) responses.

    `tick(n)` advances n cycles; `until(pred)` advances until pred(self)
    holds (timeout raises); `at(tick)` filters a channel by response tick.
    """

    def __init__(self, h):
        self.h = h
        self.load = []
        self.store = []
        self.push = []
        self.ack = []

    def tick(self, n=1):
        for _ in range(n):
            self.h.sim_tick()
            c = collect(self.h)
            self.load.extend(c["load"])
            self.store.extend(c["store"])
            self.push.extend(c["push"])
            self.ack.extend(c["ack"])

    def until(self, pred, maxn=80):
        for _ in range(maxn):
            self.tick()
            if pred(self):
                return self
        raise AssertionError(
            f"timeout after {maxn} ticks; load={self.load} store={self.store} "
            f"push={self.push} ack={self.ack}"
        )

    def all_empty(self):
        return not (self.load or self.store or self.push or self.ack)


def assert_one_unanswered_per_line(h):
    """I5 trace check: at most one unanswered mem transaction per line.

    Fills/writebacks carry the line address in `paddr`; NC/IO (access-
    sized) are excluded — they never coalesce or serialize per line.
    """
    resp_by_id = {}
    for (t, r) in h.mem.resps:
        resp_by_id[r.id] = t
    spans = {}
    for (t, req) in h.mem.reqs:
        if req.size != 64:
            continue
        end = resp_by_id.get(req.id, 1 << 30)
        spans.setdefault(req.paddr, []).append((t, end))
    for line, ivs in spans.items():
        ivs.sort()
        for i in range(len(ivs) - 1):
            assert ivs[i][1] <= ivs[i + 1][0], (
                f"overlapping transactions for line {hex(line)}: {ivs}"
            )
