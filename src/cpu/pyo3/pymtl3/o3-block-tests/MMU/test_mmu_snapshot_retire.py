"""Increment 8 tests (MMU_Test_Plan.md section 9) — snapshot + TB walker retirement.

Spec rows pinned (MMU_Block_Spec.md §2.8/§3.11, D17; ADR 0057 Decision 17 + §5):

  MMU-T21 (§3.11 step 1, D17)  start a walk, then change ``satp`` mid-walk ->
      the walk completes under the LATCHED root and the fill is tagged with
      the LATCHED ASID/VMID (the resulting paddr comes from the old table
      and the entry's tags are the old ones).  There is no re-read of any
      CSR during a walk and no walk is redirected by a CSR write (§3.11).
      The mid-walk change is supplied "via the harness context": every
      request the harness issues from that point carries the new satp /
      vsatp / hgatp (new root and/or new ASID/VMID) — the in-flight walk's
      latched context must be unaffected, and the fill tags must be the
      OLD ones while the new requests translate under the NEW context.

  Retirement (ADR 0057 §1/§5, plan §9; Q28(a) ruled 2026-11-09)  the TB
      walker is not consulted ON THE CACHEHIER TB — that TB is the
      MMU-INTEGRATED TB and gets every translation (both sides) from the
      in-core MMU.  Asserted exactly per the plan: disable the TB walk
      path in the harness and observe IDENTICAL responses (same paddr /
      fault results as with the path present-and-uncalled).  "Not
      consulted" is pinned directly too: the walk path's consultation
      count over the workload is zero (``up_tlb_resp`` /
      ``_sv39_walk`` / ``_sv39_walk_fetch`` / ``_two_stage_walk``).
      Q28 boundary (expected and correct): the bare-metal TB permanently
      keeps its TB-side MMU as its translation source and DOES consult
      it — the "zero live call sites" gate is scoped to the cachehier
      path only.
"""

import os
import sys

from o3.interfaces.itlb_ifc import ITLB_PERM_R, ITLB_PERM_W

from .conftest import (
    CMD_LD,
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


# ---------------------------------------------------------------------------
# Introspection helpers (harness convention, cf. test_mmu_walkers.py)
# ---------------------------------------------------------------------------


def walkers_active(h):
    return sum(1 for w in h.dut._state_walkers if w.active)


def dtlb_valid(h):
    return [e for e in h.dut._state_dtlb if e.valid]


def itlb_valid(h):
    return [e for e in h.dut._state_itlb if e.valid]


def wait_for_walk_start(h, max_ticks=16):
    for _ in range(max_ticks):
        if walkers_active(h):
            return True
        h.sim_tick()
    return walkers_active(h)


def collect_until(h, want, side="d", max_ticks=120):
    got = []
    for _ in range(max_ticks):
        h.sim_tick()
        got.extend(collect_d(h) if side == "d" else collect_i(h))
        if len(got) >= want:
            return got
    return got


# ---------------------------------------------------------------------------
# MMU-T21 — snapshot at acceptance: the walk completes under the latched
# root and the fill is tagged with the latched ASID/VMID (§2.8/§3.11, D17).
# ---------------------------------------------------------------------------


class TestT21SatpSnapshotMidWalk:
    def test_dside_walk_completes_under_latched_root_and_asid(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        va = 0x40001000
        # Old context (latched at acceptance): root_a, ASID 1 -> leaf 0x11.
        root_a = mem.alloc_page()
        map_page(mem, root_a, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        # New context (the mid-walk satp change): root_b, ASID 2 -> leaf 0x22.
        root_b = mem.alloc_page()
        map_page(mem, root_b, va, leaf_ppn=0x22, level=0, r=1, w=1, a=1, d=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root_a >> 12)
        satp_b = mk_satp(mode=8, asid=2, ppn=root_b >> 12)

        # Start the walk under the latched context (satp_a).
        drive_d(
            h,
            make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp_a, cur_priv=1
            ),
        )
        assert wait_for_walk_start(h), "T21: the walk must have started"

        # Change satp mid-walk (new root AND new ASID) via the harness
        # context: from now on the harness supplies satp_b.  The latched
        # walk is still in flight across the change.
        drive_d(
            h,
            make_translate_req(
                tag=2, vaddr=va, cmd=CMD_LD, satp=satp_b, cur_priv=1
            ),
        )
        assert walkers_active(h), "T21: the latched walk must survive the change"

        got = collect_until(h, 2)
        assert len(got) == 2, "T21: both requests answered, got %d" % len(got)
        by_tag = {r.tag: r for r in got}
        r1, r2 = by_tag[1], by_tag[2]

        # T21: the walk completes under the LATCHED root — the paddr comes
        # from the OLD table (0x11 leaf), never the new one (0x22).
        assert r1.fault.fault_code == 0
        assert r1.paddr == 0x11000 | (va & 0xFFF), (
            "T21: the walk must complete under the latched root "
            "(paddr from the old table), got %#x" % r1.paddr
        )
        # T21: the fill is tagged with the LATCHED ASID (the old one).
        old = [
            e
            for e in dtlb_valid(h)
            if e.vtag == (va >> 12) and e.asid == 1
        ]
        assert old, (
            "T21: the fill must be tagged with the latched ASID 1 "
            "(entries: %s)"
            % [(e.vtag, e.asid, e.vmid) for e in dtlb_valid(h)]
        )

        # The change is effective for NEW requests (non-vacuous stimulus):
        # the post-change request translates under the new root/ASID.
        assert r2.fault.fault_code == 0
        assert r2.paddr == 0x22000 | (va & 0xFFF), (
            "T21: post-change requests must use the new root, got %#x"
            % r2.paddr
        )
        new = [
            e
            for e in dtlb_valid(h)
            if e.vtag == (va >> 12) and e.asid == 2
        ]
        assert new, "T21: the post-change fill is tagged with ASID 2"

    def test_two_stage_fill_carries_latched_asid_and_vmid(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        gva = 0x1234
        # Old latched context: VS root ASID 1, G root VMID 5 -> host 0x41000.
        t_old = build_two_stage(
            mem, gva=gva, data_gpa=0x23000, data_pa=0x41000, asid=1, vmid=5
        )
        # New context (the mid-walk change): ASID 2 / VMID 6 -> host 0x42000.
        t_new = build_two_stage(
            mem, gva=gva, data_gpa=0x23000, data_pa=0x42000, asid=2, vmid=6
        )

        drive_d(h, two_stage_req(t_old, tag=1))
        assert wait_for_walk_start(h), "T21: the two-stage walk must start"

        # Change vsatp/hgatp mid-walk via the harness context.
        drive_d(h, two_stage_req(t_new, tag=2))
        assert walkers_active(h), (
            "T21: the latched two-stage walk must survive the change"
        )

        got = collect_until(h, 2)
        assert len(got) == 2, "T21: both requests answered, got %d" % len(got)
        by_tag = {r.tag: r for r in got}
        r1, r2 = by_tag[1], by_tag[2]

        # T21: the paddr comes from the LATCHED tables (both stages).
        assert r1.fault.fault_code == 0
        assert r1.paddr == 0x41000 | (gva & 0xFFF), (
            "T21: the two-stage walk completes under the latched roots, "
            "got %#x" % r1.paddr
        )
        # T21: the combined fill carries the LATCHED (ASID, VMID).
        old = [
            e
            for e in dtlb_valid(h)
            if e.vtag == (gva >> 12) and e.asid == 1
        ]
        assert old, (
            "T21: the combined fill must be tagged with the latched ASID 1 "
            "(entries: %s)"
            % [(e.vtag, e.asid, e.vmid) for e in dtlb_valid(h)]
        )
        assert old[0].vmid == 5, (
            "T21: the combined fill must be tagged with the latched VMID 5, "
            "got %d" % old[0].vmid
        )

        # The change is effective for new requests (non-vacuous stimulus).
        assert r2.paddr == 0x42000 | (gva & 0xFFF), (
            "T21: post-change requests must use the new roots, got %#x"
            % r2.paddr
        )
        new = [
            e
            for e in dtlb_valid(h)
            if e.vtag == (gva >> 12) and e.asid == 2
        ]
        assert new and new[0].vmid == 6, (
            "T21: the post-change combined fill is tagged (ASID 2, VMID 6)"
        )

    def test_iside_walk_completes_under_latched_root_and_asid(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        va = 0x80001000
        root_a = mem.alloc_page()
        map_page(mem, root_a, va, leaf_ppn=0x31, level=0, r=1, x=1, a=1)
        root_b = mem.alloc_page()
        map_page(mem, root_b, va, leaf_ppn=0x32, level=0, r=1, x=1, a=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root_a >> 12)
        satp_b = mk_satp(mode=8, asid=2, ppn=root_b >> 12)

        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=7,
                itlb_req_vaddr=va,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp_a,
            ),
        )
        assert wait_for_walk_start(h), "T21: the I-side walk must start"

        # Change satp mid-walk via the harness context.
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=8,
                itlb_req_vaddr=va,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp_b,
            ),
        )
        assert walkers_active(h), (
            "T21: the latched I-side walk must survive the change"
        )

        got = collect_until(h, 2, side="i")
        assert len(got) == 2, "T21: both I-side requests answered"
        by_tag = {r.itlb_resp_txn_id: r for r in got}
        r1 = by_tag[7]

        assert r1.itlb_resp_fault == 0
        assert r1.itlb_resp_paddr == 0x31000 | (va & 0xFFF), (
            "T21: the I-side walk completes under the latched root, got "
            "%#x" % r1.itlb_resp_paddr
        )
        old = [
            e
            for e in itlb_valid(h)
            if e.vtag == (va >> 12) and e.asid == 1
        ]
        assert old, (
            "T21: the I-side fill must be tagged with the latched ASID 1"
        )
        # The change is effective for new requests (non-vacuous stimulus).
        assert by_tag[8].itlb_resp_paddr == 0x32000 | (va & 0xFFF)


# ---------------------------------------------------------------------------
# TB walker retirement (ADR 0057 §1/§5; plan §9; Q28(a) 2026-11-09)
# ---------------------------------------------------------------------------


class TestTBWalkerRetirement:
    """Q28(a) retirement pin (ADR 0057 §1/§5, plan §9 exit gate).

    The CACHEHIER TB is the MMU-integrated TB: both sides' translations
    come from the in-core MMU and the TB walk path (``up_tlb_resp`` /
    ``_sv39_walk`` / ``_sv39_walk_fetch`` / ``_two_stage_walk``) is never
    consulted.  Asserted exactly per the plan: disable the TB walk path in
    the harness and observe IDENTICAL responses (same paddr / fault
    results as with the path present-and-uncalled); "not consulted" is
    pinned directly by zero walk-path consultations over the workload in
    the enabled run (present-and-uncalled) and by the walker pipelines
    (``_tlb_pending`` / ``_icache_pending``) staying empty.

    Q28 boundary (expected and correct): the bare-metal TB permanently
    keeps its TB-side MMU as its translation source and DOES consult it.
    """

    # The workload: bare-identity D-side translations and I-side fetches,
    # driven at the TB's core-facing ports, filtered by tag/txn_id so the
    # core's own spurious reset-PC fetch cannot pollute the streams.  Both
    # fetches land distinct loaded words in ONE cache line (the fetch
    # answer is line-valued, so the words ride one data value).
    _DTLB_JOBS = ((5, 0x1234, True), (6, 0x2000, False))
    _SEGMENT = (
        b"\x13\x01\x13\x00\x00\x00\x00\x00"  # @0x1000 -> 0x130113
        b"\x37\x02\x05\x00\x00\x00\x00\x00"  # @0x1008 -> 0x050237
    )
    _ICACHE_JOBS = ((1, 0x1000), (2, 0x1008))
    _TICKS = 80  # real-cache + MMU latency budget (fills are slow)

    # Every TB-walk-path entry point (Q28's retirement list + the two
    # request-handler entries that feed up_tlb_resp / the TB I-responder).
    _WALK_ENTRIES = (
        "_dtlb_req_method",
        "_icache_req_method",
        "_sv39_walk",
        "_sv39_walk_fetch",
        "_two_stage_walk",
    )

    @classmethod
    def _run_cachehier_workload(cls, disable_walk):
        """One cachehier-TB run of the fixed workload.

        Returns ``(responses, consults, dut)``.  ``disable_walk``
        neutralizes the TB walk path (the disabled configuration of the
        plan's assertion); the enabled configuration counts every
        walk-path consultation and calls through to the BASE-CLASS
        originals (present-and-uncalled observation without tripping the
        cachehier TB's override-to-assert guard).
        """
        from pymtl3 import DefaultPassGroup

        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq
        from o3.interfaces.types import FaultInfo
        from o3_testbench.o3_core_bare_metal_tb_cl import (
            O3CoreBareMetalTbCL,
        )
        from o3_testbench.o3_core_cachehier_tb_cl import (
            O3CoreCachehierTbCL,
        )

        dut = O3CoreCachehierTbCL(exit_addr=0x80001000)
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_segment(0x1000, cls._SEGMENT)

        consults = []

        def _poison_walk(req):
            consults.append("poison")
            return (
                0,
                FaultInfo(fault_valid=True, fault_code=13, fault_addr=0xBAD),
            )

        def _poison_walk_fetch(req):
            consults.append("poison")
            return (
                0,
                FaultInfo(fault_valid=True, fault_code=12, fault_addr=0xBAD),
            )

        _poisons = {
            "_sv39_walk": _poison_walk,
            "_sv39_walk_fetch": _poison_walk_fetch,
            "_two_stage_walk": _poison_walk,
        }
        _bases = {
            "_sv39_walk": O3CoreBareMetalTbCL._sv39_walk,
            "_sv39_walk_fetch": O3CoreBareMetalTbCL._sv39_walk_fetch,
            "_two_stage_walk": O3CoreBareMetalTbCL._two_stage_walk,
        }
        for name in cls._WALK_ENTRIES:
            orig = getattr(dut, name, None)
            if orig is None:
                continue  # already removed: trivially not consulted
            if disable_walk:
                if name in _poisons:
                    setattr(dut, name, _poisons[name])
                else:

                    def _poison_entry(*a, _name=name, **kw):
                        consults.append(_name)
                        return None

                    setattr(dut, name, _poison_entry)
            elif name in _bases:
                base = _bases[name]
                setattr(
                    dut,
                    name,
                    lambda req, _n=name, _b=base: (
                        consults.append(_n),
                        _b(dut, req),
                    )[-1],
                )
            else:

                def _count_entry(*a, _name=name, _orig=orig, **kw):
                    consults.append(_name)
                    return _orig(*a, **kw)

                setattr(dut, name, _count_entry)

        dtlb_resps = []
        icache_resps = []
        _orig_d = dut.core.dtlb_resp.method
        _orig_i = dut.core.icache_resp.method

        def _cap_d(tag, paddr, fault, miss, epoch=0, hint=0):
            dtlb_resps.append(
                (tag, paddr, fault.fault_code, fault.fault_addr, miss)
            )
            _orig_d(tag, paddr, fault, miss, epoch, hint)

        def _cap_i(resp):
            icache_resps.append(
                (
                    resp.icache_resp_txn_id,
                    resp.icache_resp_data,
                    resp.icache_resp_fault,
                    resp.icache_resp_fault_addr,
                )
            )
            _orig_i(resp)

        dut.core.dtlb_resp.method = _cap_d
        dut.core.icache_resp.method = _cap_i

        for tag, vaddr, is_load in cls._DTLB_JOBS:
            dut.core.lsq_dtlb_req(tag, vaddr, 0, is_load)
        dut.core.icache_req(
            FetchToICacheReq(
                icache_req_valid=True,
                icache_req_vaddr=cls._ICACHE_JOBS[0][1],
                icache_req_tid=0,
                icache_req_txn_id=cls._ICACHE_JOBS[0][0],
            )
        )
        for _ in range(cls._TICKS // 2):
            dut.sim_tick()
        # Second fetch spaced out: one I-cache fill in flight at a time.
        dut.core.icache_req(
            FetchToICacheReq(
                icache_req_valid=True,
                icache_req_vaddr=cls._ICACHE_JOBS[1][1],
                icache_req_tid=0,
                icache_req_txn_id=cls._ICACHE_JOBS[1][0],
            )
        )
        for _ in range(cls._TICKS // 2):
            dut.sim_tick()

        mine_d = sorted(r for r in dtlb_resps if r[0] in (5, 6))
        # I-side: the cache answers each fetch with the (line-valued) data
        # word after a run of zero-data hold deliveries; only the NONZERO-
        # data answers are stable across schedules (the hold count is not),
        # so the stream is filtered to those.
        mine_i = sorted(
            r
            for r in icache_resps
            if r[0] in (1, 2) and r[1] != 0 and r[2] == 0
        )
        return (mine_d, mine_i), consults, dut

    @classmethod
    def _run_baremetal_boundary(cls):
        """Q28 boundary: the bare-metal TB DOES consult its TB-MMU."""
        from pymtl3 import DefaultPassGroup

        from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

        dut = O3CoreBareMetalTbCL(exit_addr=0x80001000)
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        dut.wire_handlers()

        consults = []
        orig = dut._sv39_walk

        def _count(req):
            consults.append("_sv39_walk")
            return orig(req)

        dut._sv39_walk = _count
        dut.core.lsq_dtlb_req(5, 0x1234, 0, True)
        for _ in range(3):
            dut.sim_tick()
        return consults

    def test_tb_walk_path_not_consulted_identical_responses(self):
        (resp_on, consults_on, dut_on) = self._run_cachehier_workload(
            disable_walk=False
        )
        (resp_off, consults_off, _dut_off) = self._run_cachehier_workload(
            disable_walk=True
        )

        # The TB walk path is not consulted on the MMU-integrated TB (plan
        # §9 headline, Q28(a) scope): the enabled configuration is
        # PRESENT-AND-UNCALLED — every translation of the workload came
        # from the in-core MMU.
        assert consults_on == [], (
            "TB walker retirement (Q28(a)): the cachehier TB walk path "
            "must not be consulted (both sides get every translation from "
            "the in-core MMU); consultations observed: %r" % consults_on
        )
        # Non-vacuity: the workload really produced translations on BOTH
        # sides (2 D-side results + 2 I-side results), and each fetch's
        # answer carries its loaded words through the cache/MMU path (the
        # response data is line-valued: bytes @0x1000 in the low word,
        # bytes @0x1008 in the next word).
        assert len(resp_on[0]) == 2 and len(resp_on[1]) == 2, (
            "TB walker retirement: the workload must produce 2 D-side + "
            "2 I-side responses, got %r" % (resp_on,)
        )
        assert {r[0] for r in resp_on[1]} == {1, 2}, (
            "TB walker retirement: one I-side answer per fetch, got %r"
            % (resp_on[1],)
        )
        for txn_id, data, fc, fa in resp_on[1]:
            assert (data & 0xFFFFFF) == 0x130113, (
                "TB walker retirement: the @0x1000 word must ride the "
                "fetch answer, got %r" % ((txn_id, data),)
            )
            assert ((data >> 64) & 0xFFFFFF) == 0x050237, (
                "TB walker retirement: the @0x1008 word must ride the "
                "fetch answer, got %r" % ((txn_id, data),)
            )
        # Every D-side translation is the in-core MMU's identity answer
        # (bare M-mode request): paddr == vaddr.
        for tag, paddr, fc, fa, miss in resp_on[0]:
            vaddr = dict((t, v) for t, v, _ in self._DTLB_JOBS)[tag]
            assert paddr == vaddr and fc == 0 and miss is False, (
                "TB walker retirement: unexpected D-side response %r"
                % ((tag, paddr, fc, fa, miss),)
            )
        # Disabling the TB walk path changes nothing: identical responses
        # (same paddr/fault results) as with the path present-and-uncalled.
        assert resp_off == resp_on, (
            "TB walker retirement: disabling the TB walk path must leave "
            "the responses identical\n  enabled : %r\n  disabled: %r"
            % (resp_on, resp_off)
        )
        assert consults_off == [], (
            "TB walker retirement: the disabled walk path must not fire "
            "either: %r" % consults_off
        )
        # up_tlb_resp / the TB I-Cache responder pipelines never engaged:
        # their request buffers stayed empty all run.
        assert dut_on.tlb_pending_count() == 0, (
            "TB walker retirement: up_tlb_resp must never be fed"
        )
        assert dut_on._icache_pending == [], (
            "TB walker retirement: the TB I-Cache responder must never "
            "be fed"
        )

        # Q28 boundary (expected and correct): the bare-metal TB keeps its
        # TB-MMU permanently and DOES consult it as its translation source.
        boundary = self._run_baremetal_boundary()
        assert boundary, (
            "Q28(a) boundary: the bare-metal TB must consult its TB-MMU "
            "(its permanent translation source)"
        )
