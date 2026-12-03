"""Shared test infrastructure for ITLBCL block tests.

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

from o3.interfaces.itlb_ifc import ITLBReq, ITLBResp

# ---------------------------------------------------------------------------
# Sv39 PTE helpers (bit layout mirrors the TB's functional Sv39 walker)
# ---------------------------------------------------------------------------

PTE_V = 0x001
PTE_R = 0x002
PTE_W = 0x004
PTE_X = 0x008
PTE_U = 0x010
PTE_G = 0x020
PTE_A = 0x040
PTE_D = 0x080


def mk_pte(ppn, v=1, r=0, w=0, x=0, u=0, g=0, a=0, d=0):
    """Assemble a 64-bit Sv39 PTE.  Default: a valid non-leaf (table) PTE."""
    return (
        ((ppn & 0xFFFFFFFFFFF) << 10)
        | (v * PTE_V)
        | (r * PTE_R)
        | (w * PTE_W)
        | (x * PTE_X)
        | (u * PTE_U)
        | (g * PTE_G)
        | (a * PTE_A)
        | (d * PTE_D)
    )


def mk_satp(mode=8, asid=0, ppn=0):
    """Assemble a 64-bit satp (Sv39: MODE[63:60], ASID[59:44], PPN[43:0])."""
    return ((mode & 0xF) << 60) | ((asid & 0xFFFF) << 44) | (ppn & 0xFFFFFFFFFFF)


class MemModel:
    """Sparse byte memory backing the injected mem_read callback.

    ``read(paddr)`` is called by the DUT's walker (8-byte little-endian word
    at ``paddr``) and counts every invocation, so tests can pin "no second
    walk" via ``read_count``.
    """

    def __init__(self, alloc_base=0x20000):
        self.mem = {}
        self.read_count = 0
        self._next_page = alloc_base

    def alloc_page(self):
        """Allocate a fresh 4 KiB-aligned physical page for page tables."""
        pa = self._next_page
        self._next_page += 0x1000
        return pa

    def write(self, addr, value, size=8):
        for i in range(size):
            self.mem[addr + i] = (value >> (8 * i)) & 0xFF

    def read(self, paddr):
        self.read_count += 1
        val = 0
        for i in range(8):
            val |= self.mem.get(paddr + i, 0) << (8 * i)
        return val


def map_page(mem, root_paddr, vaddr, leaf_ppn, level=0, **flags):
    """Install an Sv39 mapping so a walk from ``root_paddr`` reaches a leaf
    for ``vaddr``'s page.  ``level`` selects the leaf level (0 = 4 KiB,
    1 = 2 MiB superpage, 2 = 1 GiB superpage).  Intermediate table PTEs are
    V-only; leaf flags come from ``**flags`` (mk_pte keywords).
    """
    vpn2 = (vaddr >> 30) & 0x1FF
    vpn1 = (vaddr >> 21) & 0x1FF
    vpn0 = (vaddr >> 12) & 0x1FF
    if level == 2:
        mem.write(root_paddr + vpn2 * 8, mk_pte(leaf_ppn, **flags))
        return
    t1 = mem.alloc_page()
    mem.write(root_paddr + vpn2 * 8, mk_pte(t1 >> 12))
    if level == 1:
        mem.write(t1 + vpn1 * 8, mk_pte(leaf_ppn, **flags))
        return
    t0 = mem.alloc_page()
    mem.write(t1 + vpn1 * 8, mk_pte(t0 >> 12))
    mem.write(t0 + vpn0 * 8, mk_pte(leaf_ppn, **flags))


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


class RespSink(Component):
    """Callee-to-list sink for ITLBResp.

    Captures responses immediately when the DUT calls the callee, so tests
    can observe same-cycle responses after sim_tick.  ``blocked`` is a test
    hook (not a port): setting it between ticks drops ``rdy()`` so a test can
    backpressure the DUT's response queue.
    """

    def construct(s, Type, depth=64):
        s._items = []
        s.blocked = False

        def _recv(msg):
            s._items.append(msg)

        s.recv = CalleeIfcCL(
            method=_recv,
            rdy=lambda: (not s.blocked) and len(s._items) < depth,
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

    Tests set ``s.pending`` to a request; the source's @update_once block
    calls the output port and clears the pending slot.  The request is held
    (and retried next cycle) while the DUT's ``rdy()`` is False, so a backed-
    up DUT never loses an injected request.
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


class _MemReadSource(Component):
    """CalleeIfcCL source wrapping the harness MemModel's read."""

    def construct(s, cfg_read=None):
        s.read = CalleeIfcCL(method=cfg_read, rdy=lambda: True)


class ITLBTestHarness(Component):
    """ITLBCL DUT + connected test models."""

    def construct(s, cfg_mem_read=None, **itlb_kwargs):
        from o3.itlb_cl import ITLBCL

        s.dut = ITLBCL(**itlb_kwargs)
        if cfg_mem_read is not None:
            s.mem_read_src = _MemReadSource(cfg_read=cfg_mem_read)
            s.dut.mem_read //= s.mem_read_src.read
        s.resp_sink = RespSink(Type=ITLBResp)
        s.req_src = InputSource(Type=ITLBReq)

        s.req_src.send //= s.dut.itlb_req
        s.dut.itlb_resp //= s.resp_sink.recv

        # Source must drive inputs before the DUT processes them.
        s.add_constraints(
            U(s.req_src.up_drive) < U(s.dut.up_process_requests),
        )


def make_itlb_harness(mem=None, **itlb_kwargs):
    """Create an ITLBCL DUT in a test harness with simulation setup.

    Returns (harness, mem).  The MemModel's read is wired to the
    DUT's ``mem_read`` walker port.
    """
    if mem is None:
        mem = MemModel()
    harness = ITLBTestHarness(cfg_mem_read=mem.read, **itlb_kwargs)
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness, mem


def make_itlb_req(**kwargs):
    """Create an ITLBReq with default values."""
    return ITLBReq(**kwargs)


def make_itlb_resp(**kwargs):
    """Create an ITLBResp with default values."""
    return ITLBResp(**kwargs)


def preload_entry(harness, index, vpage, ppage, asid=0, perm=0x5,
                  global_=False, lru_ts=0):
    """Directly preload one TLB entry and its recency counter.

    ``lru_ts`` must be consistent with the harness's recency clock (larger =
    more recently used); ``preload_entries`` maintains that invariant.
    """
    from o3.itlb_cl import _ITLBEntry

    harness.dut._state_entries[index] = _ITLBEntry(
        valid=True,
        vpage=vpage,
        ppage=ppage,
        asid=asid,
        perm=perm,
        global_=global_,
    )
    harness.dut._state_recency_counter[index] = lru_ts


def preload_entries(harness, specs):
    """Preload several entries: specs = list of dicts with preload_entry
    keys.  Maintains the recency-clock invariant (clock = max lru_ts)."""
    max_ts = 0
    for spec in specs:
        preload_entry(harness, **spec)
        max_ts = max(max_ts, spec.get("lru_ts", 0))
    harness.dut._state_recency_clock = max_ts


def drive(harness, req):
    """Schedule a translation request for the next cycle."""
    harness.req_src.pending = req


def collect(harness):
    """Return (and clear) the responses delivered this cycle."""
    return harness.resp_sink.pop_all()


def translate(harness, req, max_cycles=60):
    """Drive one request and return its single response (asserts exactly
    one response arrives)."""
    drive(harness, req)
    got = []
    for _ in range(max_cycles):
        harness.sim_tick()
        got.extend(collect(harness))
        if got:
            break
    assert got, f"no itlb_resp within {max_cycles} cycles"
    assert len(got) == 1, f"expected exactly 1 response, got {len(got)}"
    return got[0]
