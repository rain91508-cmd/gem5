"""Increment 0 harness self-tests: the rig works before the DUT exists.

The PL2 stub is a boundary (plan ground rules), so the rig behavior is
pinned HERE first: PTE-read serving from the MemModel, MSHR backpressure
at the wire (the MMU-T13 surface), and the leaf-PTE compare-and-set
semantics (the MMU-T14/T15 surface).  All green at Increment 0.
"""

import pytest
from pymtl3 import *

from .conftest import (
    MemModel,
    PL2Stub,
    RespSink,
    StubADResp,
    StubADWrite,
    StubPL2Req,
    StubPL2Resp,
    map_page,
    mk_pte,
)


class _StubRig(Component):
    """PL2Stub + response sinks, so the wire behavior is observable."""

    def construct(s, mem, **kw):
        s.pl2 = PL2Stub(mem, **kw)
        s.resp_sink = RespSink(Type=StubPL2Resp)
        s.ad_sink = RespSink(Type=StubADResp)
        s.pl2.mmu_pl2_resp //= s.resp_sink.recv
        s.pl2.mmu_pl2_ad_resp //= s.ad_sink.recv


def _make_rig(**kw):
    mem = kw.pop("mem", None)
    if mem is None:
        mem = MemModel()
    rig = _StubRig(mem, **kw)
    rig.apply(DefaultPassGroup())
    rig.sim_reset()
    return rig, mem


class TestMemModel:
    def test_read_counts_every_access(self):
        mem = MemModel()
        mem.write(0x1000, 0xDEADBEEF)
        assert mem.read(0x1000) == 0xDEADBEEF
        assert mem.read(0x1000) == 0xDEADBEEF
        assert mem.read_count == 2

    def test_alloc_page_is_page_aligned_and_fresh(self):
        mem = MemModel(alloc_base=0x20000)
        a = mem.alloc_page()
        b = mem.alloc_page()
        assert a == 0x20000 and b == 0x21000
        assert a % 0x1000 == 0 and b % 0x1000 == 0


class TestMapPage:
    def test_4k_mapping_places_leaf_pte_in_level0_table(self):
        mem = MemModel()
        root = mem.alloc_page()
        map_page(mem, root, 0x12345000, leaf_ppn=0x77, level=0, r=1, w=1, a=1, d=1)
        vpn2 = (0x12345000 >> 30) & 0x1FF
        vpn1 = (0x12345000 >> 21) & 0x1FF
        vpn0 = (0x12345000 >> 12) & 0x1FF
        t1_pte = mem.read(root + vpn2 * 8)
        assert t1_pte & 0x1, "intermediate PTE must be valid"
        t1 = ((t1_pte >> 10) & 0xFFFFFFFFFFF) << 12
        t0_pte = mem.read(t1 + vpn1 * 8)
        t0 = ((t0_pte >> 10) & 0xFFFFFFFFFFF) << 12
        leaf = mem.read(t0 + vpn0 * 8)
        assert leaf == mk_pte(0x77, r=1, w=1, a=1, d=1)

    def test_2m_mapping_places_leaf_pte_in_level1_table(self):
        # Sv39: a 2M leaf lives in the level-1 table; the root holds the
        # pointer to that table (map_page level=1 mirrors the real walk).
        mem = MemModel()
        root = mem.alloc_page()
        map_page(mem, root, 0x40000000, leaf_ppn=0x300, level=1, r=1, a=1)
        vpn2 = (0x40000000 >> 30) & 0x1FF
        vpn1 = (0x40000000 >> 21) & 0x1FF
        t1_pte = mem.read(root + vpn2 * 8)
        assert t1_pte & 0x1, "root PTE must be a valid table pointer"
        t1 = ((t1_pte >> 10) & 0xFFFFFFFFFFF) << 12
        leaf = mem.read(t1 + vpn1 * 8)
        assert leaf == mk_pte(0x300, r=1, a=1)


class TestPL2Stub:
    def test_serves_pte_read_from_memmodel(self):
        rig, mem = _make_rig()
        pte = mk_pte(0x55, r=1)
        mem.write(0x2000, pte)
        rig.pl2.mmu_pl2_req(StubPL2Req(paddr=0x2000, size=8, id=3))
        rig.sim_tick()
        got = rig.resp_sink.pop_all()
        assert len(got) == 1
        assert got[0].id == 3
        assert got[0].data == pte
        assert got[0].fault == 0
        assert mem.read_count == 1

    def test_mshr_backpressure_at_the_wire(self):
        rig, mem = _make_rig(num_mshrs=1)
        rig.pl2.mmu_pl2_req(StubPL2Req(paddr=0x2000, size=8, id=1))
        assert not rig.pl2.mmu_pl2_req.rdy(), "no MSHR free: rdy must drop"
        rig.sim_tick()
        got = rig.resp_sink.pop_all()
        assert len(got) == 1 and got[0].id == 1
        assert rig.pl2.mmu_pl2_req.rdy(), "response served an MSHR"

    def test_mshr_exhaustion_holds_not_drops(self):
        rig, mem = _make_rig(num_mshrs=2)
        rig.pl2.mmu_pl2_req(StubPL2Req(paddr=0x2000, size=8, id=1))
        rig.pl2.mmu_pl2_req(StubPL2Req(paddr=0x2008, size=8, id=2))
        assert not rig.pl2.mmu_pl2_req.rdy()
        rig.sim_tick()
        rig.sim_tick()
        got = rig.resp_sink.pop_all()
        assert len(got) == 2, "every accepted read must be answered"
        assert sorted(r.id for r in got) == [1, 2]

    def test_cas_success_writes_and_reports(self):
        rig, mem = _make_rig()
        expected = mk_pte(0x55, r=1, a=1)
        mem.write(0x2000, expected)
        new_pte = expected | 0x80  # set D (PTE_D)
        rig.pl2.mmu_pl2_ad_write(
            StubADWrite(paddr=0x2000, expected_pte=expected, new_pte=new_pte, id=5)
        )
        rig.sim_tick()
        got = rig.ad_sink.pop_all()
        assert len(got) == 1 and got[0].id == 5 and got[0].success
        assert mem.read(0x2000) == new_pte

    def test_cas_mismatch_leaves_memory_alone(self):
        rig, mem = _make_rig()
        expected = mk_pte(0x55, r=1, a=1)
        mem.write(0x2000, expected)
        rig.pl2.mmu_pl2_ad_write(
            StubADWrite(paddr=0x2000, expected_pte=expected + 1, new_pte=0x99, id=6)
        )
        rig.sim_tick()
        got = rig.ad_sink.pop_all()
        assert len(got) == 1 and got[0].id == 6 and not got[0].success
        assert mem.read(0x2000) == expected, "mismatch must not write"

    def test_resp_lat_two_delays_serving(self):
        rig, mem = _make_rig(resp_lat=2)
        mem.write(0x2000, 0xAA)
        rig.pl2.mmu_pl2_req(StubPL2Req(paddr=0x2000, size=8, id=1))
        rig.sim_tick()
        assert rig.resp_sink.count() == 0
        rig.sim_tick()
        got = rig.resp_sink.pop_all()
        assert len(got) == 1 and got[0].data == 0xAA
