"""Shared test infrastructure for MMU block tests (MMU_Test_Plan.md Inc 0).

The test rig exists before any MMU code: this conftest mirrors
o3-block-tests/ITLB/conftest.py (import strategy, Sv39 PTE helpers,
MemModel, RespSink / InputSource, drive / collect / translate helpers).
The sibling package name carries a hyphen and cannot be imported as a
module, so the ITLB helpers are mirrored here instead of imported.

The PL2 stub is a BOUNDARY, not a mock of the unit under test (plan
ground rules): it stands in for PL2CacheCL behind the MMU wire forms of
MMU_Block_Spec.md Section 1.5-1.7 --

  mmu_pl2_req      (paddr, size = 8, id)             rdy = MSHRs free
  mmu_pl2_resp     (id, data, fault)                 served from MemModel
  mmu_pl2_ad_write (paddr, expected_pte, new_pte, id)
  mmu_pl2_ad_resp  (id, success, fault)              leaf-PTE CAS result

An MSHR is consumed at read issue and freed when the response is served;
a test pins the MMU-T13 stall by setting mshrs_free on the stub, not
by mocking the MMU.  The A/D compare-and-set writes the MemModel only on
an exact expected_pte match (the MMU-T14/T15 surface).

The DUT (o3.mmu_cl.MMUCL) is imported lazily inside make_mmu_harness, so
at Increment 0 the harness self-tests run green while the MMU-behavior
tests fail with "No module named o3.mmu_cl" -- the expected red of the
plan.  The real wire dataclasses land in o3/interfaces/mmu_ifc.py at
Increment 1 and are pinned by test_mmu_frozen_ports.py; until then the
stub runs on its own duck-typed shapes below.
"""

import os
import sys
import types
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Step 1: import real pymtl3 FIRST (ITLB conftest import strategy)
# ---------------------------------------------------------------------------

import pymtl3

# ---------------------------------------------------------------------------
# Step 2: local pymtl3/ on sys.path for o3.* imports; dummy o3 packages
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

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


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests (DTLBProbe conftest pattern).

    PYMTL3_SEED=N pins the schedule; unset reseeds from system entropy.
    """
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
# Sv39 PTE helpers (mirrored from the ITLB conftest)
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
    """Sparse byte memory backing the walker PTE reads (ITLB conftest).

    read(paddr) returns the 8-byte little-endian word at paddr and
    counts every invocation, so tests pin "no walk" via read_count == 0
    and pin walk-read counts (MMU-T02) the same way the ITLB tests do.
    """

    def __init__(self, alloc_base=0x20000):
        self.mem = {}
        self.read_count = 0
        self._next_page = alloc_base

    def alloc_page(self):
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

    def peek(self, paddr):
        """Non-counting read: test observation only, does not bump
        read_count (the MMU-T14/T15 visibility checks must not perturb the
        walk-read accounting)."""
        val = 0
        for i in range(8):
            val |= self.mem.get(paddr + i, 0) << (8 * i)
        return val


def map_page(mem, root_paddr, vaddr, leaf_ppn, level=0, **flags):
    """Install an Sv39 mapping (ITLB conftest; 0 = 4K, 1 = 2M, 2 = 1G leaf).

    Intermediate tables are REUSED when already installed: two VAs in the
    same 2M region share the level-0 table (each call allocating fresh
    tables would overwrite the root/t1 pointer and orphan the earlier
    mapping's leaf -- hit by the Inc-1 LRU test's 65 adjacent pages).
    """
    vpn2 = (vaddr >> 30) & 0x1FF
    vpn1 = (vaddr >> 21) & 0x1FF
    vpn0 = (vaddr >> 12) & 0x1FF

    def _rd(a):
        v = 0
        for i in range(8):
            v |= mem.mem.get(a + i, 0) << (8 * i)
        return v

    if level == 2:
        mem.write(root_paddr + vpn2 * 8, mk_pte(leaf_ppn, **flags))
        return
    root_pte = _rd(root_paddr + vpn2 * 8)
    if root_pte & 0x1:
        # A LEAF at the root (a 1G mapping) must not be reinterpreted as a
        # table pointer: a lower-level map under the same vpn2 is a caller
        # error (the 1G leaf covers the whole region).
        if (root_pte & 0x0E) != 0:
            raise ValueError(
                "map_page: root PTE for vpn2=%d is already a leaf (1G "
                "mapping covers this region)" % vpn2
            )
        t1 = ((root_pte >> 10) & 0xFFFFFFFFFFF) << 12
    else:
        t1 = mem.alloc_page()
        mem.write(root_paddr + vpn2 * 8, mk_pte(t1 >> 12))
    if level == 1:
        mem.write(t1 + vpn1 * 8, mk_pte(leaf_ppn, **flags))
        return
    t1_pte = _rd(t1 + vpn1 * 8)
    if t1_pte & 0x1:
        t0 = ((t1_pte >> 10) & 0xFFFFFFFFFFF) << 12
    else:
        t0 = mem.alloc_page()
        mem.write(t1 + vpn1 * 8, mk_pte(t0 >> 12))
    mem.write(t0 + vpn0 * 8, mk_pte(leaf_ppn, **flags))


# ---------------------------------------------------------------------------
# MMU wire constants and stub-local duck-typed messages
# ---------------------------------------------------------------------------

# D-side cmd field (MMU_Block_Spec.md 1.1 / LSQv2 Block 3.1)
CMD_LD = "ld"
CMD_ST = "st"
CMD_ATOM_W = "atom_w"

# mmu_fence form values (MMU_Block_Spec.md 1.8)
FENCE_SFENCE_VMA = "sfence.vma"
FENCE_HFENCE_VVMA = "hfence.vvma"
FENCE_HFENCE_GVMA = "hfence.gvma"


@dataclass
class StubPL2Req:
    """Duck-typed mmu_pl2_req payload until o3.interfaces.mmu_ifc lands."""

    paddr: int = 0
    size: int = 8
    id: int = 0


@dataclass
class StubPL2Resp:
    id: int = 0
    data: int = 0
    fault: int = 0


@dataclass
class StubADWrite:
    paddr: int = 0
    expected_pte: int = 0
    new_pte: int = 0
    id: int = 0


@dataclass
class StubADResp:
    id: int = 0
    success: bool = False
    fault: int = 0


# ---------------------------------------------------------------------------
# Test components
# ---------------------------------------------------------------------------


class RespSink(Component):
    """Callee-to-list sink for any MMU response message type (ITLB pattern)."""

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
    """Scheduled source driving a CalleeIfcCL on the DUT (ITLB conftest)."""

    def construct(s, Type):
        s.pending = None
        s.send = CallerIfcCL(Type=Type)

        @update_once
        def up_drive():
            if s.pending is not None and s.send.rdy():
                s.send(s.pending)
                s.pending = None

        s.up_drive = up_drive


class PL2Stub(Component):
    """Boundary PL2 substitute behind the spec Section 1.5-1.7 wire forms.

    - PTE reads are served from the MemModel after resp_lat cycles; an
      MSHR is consumed at issue (rdy = MSHRs free) and freed when the
      response is served -- the MMU-T13 stall surface.
    - The A/D compare-and-set writes only on an exact expected_pte
      match (MMU-T14/T15); its read counts in MemModel.read_count.
    - mshrs_free is a plain test hook: a test sets it to 0 to pin the
      stall-at-issue behavior against the wire, never by mocking the MMU.
    """

    def construct(
        s,
        mem,
        num_mshrs=16,
        resp_lat=1,
        ad_lat=1,
        req_type=StubPL2Req,
        resp_type=StubPL2Resp,
        adw_type=StubADWrite,
        adr_type=StubADResp,
    ):
        s._mem = mem
        s.cfg_num_mshrs = num_mshrs
        s.mshrs_free = num_mshrs
        s._resp_lat = max(1, resp_lat)
        s._ad_lat = max(1, ad_lat)
        s._pending = []
        s._ad_pending = []
        s._tick = 0
        s.reads_accepted = 0
        s.cas_attempts = 0
        # Observation logs (test-infra mechanics): reads_log records every
        # accepted PTE read as (paddr, id); cas_log records every A/D
        # compare-and-set as (paddr, expected_pte, new_pte, success) at the
        # tick it became visible in the MemModel.
        s.reads_log = []
        s.cas_log = []
        # Fault-injection hooks (test-infra mechanics, DEFAULT INERT — no
        # behavior change for tests that do not set them):
        #   ad_fault     — when nonzero, every A/D compare-and-set responds
        #                  as a PMA/PMP-FAULTING PTE store (mmu_pl2_ad_resp
        #                  .fault set, no memory access; §3.7 step 6).
        #   read_faults  — paddr -> fault code: a PTE read whose paddr is
        #                  keyed here is served with mmu_pl2_resp.fault set
        #                  (access fault on the table address itself, §1.6)
        #                  and no data; the MSHR is still held until served.
        s.ad_fault = 0
        s.read_faults = {}

        def _pl2_req(req):
            assert s.mshrs_free > 0, "PL2Stub: req accepted with no free MSHR"
            assert req.size == 8, "walker PTE reads are 8-byte (spec 1.5)"
            s.mshrs_free -= 1
            s.reads_accepted += 1
            s.reads_log.append((req.paddr, req.id))
            if req.paddr in s.read_faults:
                resp = StubPL2Resp(
                    id=req.id, data=0, fault=s.read_faults[req.paddr]
                )
            else:
                data = s._mem.read(req.paddr)
                resp = StubPL2Resp(id=req.id, data=data, fault=0)
            s._pending.append((s._tick + s._resp_lat - 1, resp))

        def _ad_write(req):
            s.cas_attempts += 1
            if s.ad_fault:
                # A faulting PTE store: the write never lands (no memory
                # access) and the result is a FAULT, not a CAS mismatch.
                s.cas_log.append((req.paddr, req.expected_pte, req.new_pte, False))
                s._ad_pending.append(
                    (
                        s._tick + s._ad_lat - 1,
                        StubADResp(id=req.id, success=False, fault=s.ad_fault),
                    )
                )
                return
            cur = s._mem.read(req.paddr)
            if cur == req.expected_pte:
                s._mem.write(req.paddr, req.new_pte)
                succ = True
            else:
                succ = False
            s.cas_log.append((req.paddr, req.expected_pte, req.new_pte, succ))
            s._ad_pending.append(
                (s._tick + s._ad_lat - 1, StubADResp(id=req.id, success=succ, fault=0))
            )

        s.mmu_pl2_req = CalleeIfcCL(
            method=_pl2_req, rdy=lambda: s.mshrs_free > 0, Type=req_type
        )
        s.mmu_pl2_ad_write = CalleeIfcCL(
            method=_ad_write, rdy=lambda: True, Type=adw_type
        )
        s.mmu_pl2_resp = CallerIfcCL(Type=resp_type)
        s.mmu_pl2_ad_resp = CallerIfcCL(Type=adr_type)

        @update_once
        def up_serve():
            still = []
            for item in s._pending:
                due, resp = item
                if due <= s._tick and s.mmu_pl2_resp.rdy():
                    s.mmu_pl2_resp(resp)
                    s.mshrs_free += 1
                else:
                    still.append(item)
            s._pending[:] = still
            still_ad = []
            for item in s._ad_pending:
                due, resp = item
                if due <= s._tick and s.mmu_pl2_ad_resp.rdy():
                    s.mmu_pl2_ad_resp(resp)
                else:
                    still_ad.append(item)
            s._ad_pending[:] = still_ad
            if not s.reset:
                s._tick += 1

        s.up_serve = up_serve


def make_pl2_stub(mem, **kwargs):
    """A standalone applied PL2Stub for harness self-tests."""
    stub = PL2Stub(mem, **kwargs)
    stub.apply(DefaultPassGroup())
    stub.sim_reset()
    return stub


# ---------------------------------------------------------------------------
# MMU harness (the DUT arrives at Increment 1; lazy import until then)
# ---------------------------------------------------------------------------


class MMUTestHarness(Component):
    """MMUCL DUT + test models, both wire forms (plan Increment 0)."""

    def construct(s, mem, pl2, same_cycle_serve=False, **mmu_kwargs):
        from o3.mmu_cl import MMUCL
        from o3.interfaces.itlb_ifc import ITLBReq, ITLBResp
        from o3.interfaces.mmu_ifc import TranslateReq, TranslateResult

        # Register the stub as a child FIRST: a component constructed
        # outside a parent defers its construct until elaborate, so its
        # ports do not exist until it is attached.  Assigning it here
        # triggers the child construct at attachment (the same mechanism
        # that makes `s.dut = MMUCL(...)` ports connectable below).
        s.pl2 = pl2

        s.dut = MMUCL(**mmu_kwargs)
        s.resp_sink = RespSink(Type=TranslateResult)
        s.itlb_resp_sink = RespSink(Type=ITLBResp)
        s.d_req_src = InputSource(Type=TranslateReq)
        s.i_req_src = InputSource(Type=ITLBReq)

        s.d_req_src.send //= s.dut.translate_req
        s.dut.translate_result //= s.resp_sink.recv
        s.i_req_src.send //= s.dut.itlb_req
        s.dut.itlb_resp //= s.itlb_resp_sink.recv
        s.dut.mmu_pl2_req //= pl2.mmu_pl2_req
        pl2.mmu_pl2_resp //= s.dut.mmu_pl2_resp
        s.dut.mmu_pl2_ad_write //= pl2.mmu_pl2_ad_write
        pl2.mmu_pl2_ad_resp //= s.dut.mmu_pl2_ad_resp

        # Sources drive before the DUT processes; the stub serves responses
        # before the DUT advances.  (Block names pinned when MMUCL lands.)
        if same_cycle_serve:
            # Q29(a) pin rig: the stub serves the response in the SAME tick
            # the walker issues the read -- hard-constrained between the
            # issue and the collector (up_walk < serve < up_pl2_collect),
            # the exact shape of the cachehier TB's ruled serve tap.  The
            # default serve-before-processing constraint is REPLACED (the
            # two together would close a cycle through up_process_requests
            # < up_walk).
            s.add_constraints(
                U(s.d_req_src.up_drive) < U(s.dut.up_process_requests),
                U(s.i_req_src.up_drive) < U(s.dut.up_process_requests),
                U(s.dut.up_walk) < U(pl2.up_serve),
                U(pl2.up_serve) < U(s.dut.up_pl2_collect),
            )
        else:
            s.add_constraints(
                U(s.d_req_src.up_drive) < U(s.dut.up_process_requests),
                U(s.i_req_src.up_drive) < U(s.dut.up_process_requests),
                U(pl2.up_serve) < U(s.dut.up_process_requests),
            )


def make_mmu_harness(
    mem=None, pl2_num_mshrs=16, pl2_resp_lat=1, same_cycle_serve=False, **mmu_kwargs
):
    """Build the MMU harness.  Returns (harness, mem, pl2).

    ``same_cycle_serve=True`` (Q29(a) pin rig) schedules the stub's serve
    between the DUT's walk issue and the response collector so a PTE-read
    response lands in the SAME tick the walker issues it (pair it with
    ``pl2_resp_lat=1``, whose due tick is the issue tick).  The default
    keeps the serve before the DUT's request processing.

    Raises ModuleNotFoundError until o3.mmu_cl.MMUCL lands (Increment 1) --
    the expected "no MMU" red of Increment 0.

    Construction order matters: the PL2Stub is NOT pre-applied here.  A
    child component's ports do not exist until its top-level apply(), so
    the stub is constructed plain and its ports are connected inside
    MMUTestHarness.construct; the SINGLE harness apply() elaborates both
    (the same pattern as make_pl2_stub, which applies its own stub only
    for the standalone self-test rig).
    """
    if mem is None:
        mem = MemModel()
    pl2 = PL2Stub(mem, num_mshrs=pl2_num_mshrs, resp_lat=pl2_resp_lat)
    harness = MMUTestHarness(
        mem, pl2, same_cycle_serve=same_cycle_serve, **mmu_kwargs
    )
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness, mem, pl2


def make_translate_req(**kwargs):
    """D-side TranslateReq with MMU-test defaults (lazy import: no MMU yet)."""
    from o3.interfaces.mmu_ifc import TranslateReq

    defaults = dict(
        tag=0,
        vaddr=0,
        tid=0,
        cmd=CMD_LD,
        epoch=0,
        tlb_hint=0,
        force_virt=False,
        # per-request VM context (spec 1.1 / ADR 0039 F1)
        size=8,
        cur_priv=1,
        mprv=False,
        mpp=0,
        sum=False,
        mxr=False,
        v=False,
        satp=0,
        vsatp=0,
        hgatp=0,
        hade_m=False,
        hade_h=False,
    )
    defaults.update(kwargs)
    return TranslateReq(**defaults)


def make_itlb_req(**kwargs):
    """I-side ITLBReq with MMU-test defaults (M-mode bare fetch)."""
    from o3.interfaces.itlb_ifc import ITLBReq

    defaults = dict(
        itlb_req_txn_id=0,
        itlb_req_vaddr=0,
        itlb_req_tid=0,
        itlb_req_type=0,
        itlb_req_cur_priv=3,
        itlb_req_satp=0,
        itlb_req_mxr=False,
        itlb_req_sum=False,
        itlb_req_v=False,
        itlb_req_force_virt=False,
        itlb_req_vsatp=0,
        itlb_req_hgatp=0,
        itlb_req_hade_m=False,
        itlb_req_hade_h=False,
    )
    defaults.update(kwargs)
    return ITLBReq(**defaults)


def drive_d(h, req):
    h.d_req_src.pending = req


def collect_d(h):
    return h.resp_sink.pop_all()


def translate_d(h, req, max_cycles=80):
    drive_d(h, req)
    got = []
    for _ in range(max_cycles):
        h.sim_tick()
        got.extend(collect_d(h))
        if got:
            break
    assert got, "no translate_result within %d cycles" % max_cycles
    assert len(got) == 1, "expected exactly 1 translate_result, got %d" % len(got)
    return got[0]


def drive_i(h, req):
    h.i_req_src.pending = req


def collect_i(h):
    return h.itlb_resp_sink.pop_all()


def translate_i(h, req, max_cycles=80):
    drive_i(h, req)
    got = []
    for _ in range(max_cycles):
        h.sim_tick()
        got.extend(collect_i(h))
        if got:
            break
    assert got, "no itlb_resp within %d cycles" % max_cycles
    assert len(got) == 1, "expected exactly 1 itlb_resp, got %d" % len(got)
    return got[0]
