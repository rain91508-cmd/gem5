"""Q29(a) pins — latency-agnostic walker, responses never dropped
(ruled Q29(a), 2026-11-10; MMU_Block_Spec.md §1.6 / ADR 0057 §4).

Spec rows pinned:

  Q29(a)  The walker is latency-agnostic INCLUDING latency 0: an
          unclaimed ``mmu_pl2_resp`` is HELD until the issuing walker can
          claim it (pop only when deliverable / the claim consults the
          STAGED walker state as well as the committed one); a response is
          never dropped.  A same-cycle serve — the response lands in the
          SAME tick the walker issues the read, the cachehier TB's ruled
          serve-tap shape — must complete the walk.

The same-cycle rig (``make_mmu_harness(same_cycle_serve=True)``) hard-
constrains ``up_walk < pl2.up_serve < up_pl2_collect``, the exact shape of
that serve tap.  Before the Q29(a) fix its same-cycle PTE-read responses
were popped before the issue's ``wait_resp`` committed at the edge and
dropped, wedging every full-core page-table walk at its first read (the
Inc 9 Spike-gold finding).
"""

from o3.interfaces.itlb_ifc import ITLB_FAULT_NONE

from .conftest import (
    CMD_LD,
    StubPL2Resp,
    collect_d,
    collect_i,
    drive_d,
    drive_i,
    make_itlb_req,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_satp,
)
from .test_mmu_faults_twostage import build_two_stage, two_stage_req


class TestQ29SameCycleServe:
    """Walk completion when the PTE-read response is served same-cycle."""

    def test_same_cycle_serve_single_stage_walk_completes(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1, same_cycle_serve=True)
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        drive_d(
            h,
            make_translate_req(tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        got = []
        for _ in range(40):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1, (
            "Q29(a): same-cycle PTE-read response dropped — walk never "
            "completes (wedged walker)"
        )
        assert got[0].paddr == 0x11000
        assert not got[0].fault.fault_valid

    def test_same_cycle_serve_two_stage_walk_completes(self):
        # Nested walk: every one of the 9 cold reads (3 guest + 6 G) is
        # answered same-cycle; one dropped response wedges the walk.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1, same_cycle_serve=True)
        t = build_two_stage(mem, gva=0x2000, data_gpa=0x23000, data_pa=0x41000)

        drive_d(h, two_stage_req(t, tag=2))
        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1, (
            "Q29(a): nested two-stage walk wedged on same-cycle serve"
        )
        assert got[0].paddr == 0x41000
        assert not got[0].fault.fault_valid

    def test_same_cycle_serve_itlb_walk_completes(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1, same_cycle_serve=True)
        root = mem.alloc_page()
        va = (1 << 30) + 0x2000  # distinct vpn2: no cross-test MMUTC reuse
        map_page(mem, root, va, leaf_ppn=0x22, level=0, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=7,
                itlb_req_vaddr=va,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        got = []
        for _ in range(40):
            h.sim_tick()
            got.extend(collect_i(h))
            if got:
                break
        assert len(got) == 1, (
            "Q29(a): I-side walk wedged on same-cycle serve"
        )
        assert got[0].itlb_resp_paddr == 0x22000
        assert got[0].itlb_resp_fault == ITLB_FAULT_NONE


class TestQ29NeverDrop:
    """The never-drop law, pinned at the response FIFO itself."""

    def test_unclaimed_response_is_held_not_dropped(self):
        # A response no walker can claim yet (slot 0 idle) must be HELD in
        # _pending_pl2_resps — it must never disappear unclaimed.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        h.dut.mmu_pl2_resp(StubPL2Resp(id=0, data=0xDEADBEEF, fault=0))
        for _ in range(5):
            h.sim_tick()
        pending = h.dut._pending_pl2_resps
        assert len(pending) == 1, (
            "Q29(a): unclaimed response disappeared — a response is never "
            "dropped (pop only when deliverable)"
        )
        assert pending[0].data == 0xDEADBEEF
