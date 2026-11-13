"""Increment 5 tests (MMU_Test_Plan.md section 6) — fences.

Spec rows pinned (MMU_Block_Spec.md §1.8/§3.9, D8/D9/D13, Q19/Q21 rulings):

  MMU-T10 (§3.9 step 3, D8/D13)  ``hfence.gvma`` VMID-only -> every combined
      entry carrying that VMID dies at ALL FOUR structures (ITLB, DTLB,
      L2 TLB, MMUTC); single-stage entries and other-VMID combined entries
      survive.
  MMU-T11 (§3.9 step 4/6, D9)    ``mmu_fence`` with two walks in flight and
      a fill landing during the drain -> the fence waits for both walks, the
      sweep kills the in-scope fill that landed during the drain, and the
      fence completes only after the sweep.
  MMU-T12 (§3.9 step 5, D9/Q21)  a miss accepted after the fence mark, with
      the pre-fence walk still in flight -> never attaches to that walk
      (fence-generation gate), queues, and gets its own post-sweep walk.
  MMU-T18 (§3.9 step 3, D13)     ``hfence.vvma`` all-ASID kills the combined
      entry; ``hfence.gvma`` all-VMID likewise; single-stage entries survive
      both (the sweep is scoped "for the fence's stage scope").
  Q19 test                       a fence.i flush raise is cache-lines-only:
      the cachehier TB bridge forwards the raise to the ICache and calls NO
      MMU fence/invalidate at all (the ``itlb_invalidate`` pulse is retired,
      §1.8/Q9 — its landed ordering contradicted drain-then-sweep).

Combined-entry seeding (T10/T18): a combined two-stage entry is FILLED by a
two-stage walk, which lands at Increment 7.  At Inc 5 the tests plant the
entries directly in the four arrays (the same direct test-setup convention
the Inc-4 overlap tests use on ``_state_dtlb``), because the SWEEP — the
mechanism under test — must already kill them per D13.  The entries carry
``vmid != 0``: MMU §2.1 "vmid ... 0 for single-stage fills".

T12's fence form: ``hfence.vvma`` all-ASID is out of scope for the S-stage
walk (§3.9 step 2), so the pre-fence walk stays in flight across the fence —
exactly the row's "while the pre-fence walk is still in flight" stimulus and
the case where Q21's attachment gate (a post-fence miss never attaches to a
pre-fence in-flight walk) is load-bearing at the grant-point coalescer.
"""

import types

import pytest

from o3.interfaces.itlb_ifc import ITLB_PERM_R
from o3.interfaces.mmu_ifc import (
    FENCE_HFENCE_GVMA,
    FENCE_HFENCE_VVMA,
    FENCE_SFENCE_VMA,
    MMUFence,
    MMUFenceScope,
)
from o3.mmu_cl import _MMUTCEntry, _TLBEntry

from .conftest import (
    CMD_LD,
    collect_d,
    drive_d,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_satp,
    translate_d,
)
from .test_mmu_faults_twostage import mk_hgatp


# ---------------------------------------------------------------------------
# Introspection helpers (harness convention, cf. test_mmu_walkers.py)
# ---------------------------------------------------------------------------


def walkers_active(h):
    return sum(1 for w in h.dut._state_walkers if w.active)


def missq_total(h):
    return h.dut._state_missq_d_count + h.dut._state_missq_i_count


def dtlb_valid(h):
    return [e for e in h.dut._state_dtlb if e.valid]


def itlb_valid(h):
    return [e for e in h.dut._state_itlb if e.valid]


def l2_valid_rows(h):
    out = []
    for si in range(h.dut._cfg_l2_sets):
        for w in range(h.dut._cfg_l2_ways):
            if h.dut._state_l2_valid[si][w]:
                out.append((si, w))
    return out


def mmutc_valid(h):
    return [e for e in h.dut._state_mmutc if e.valid]


def issue_fence(h, form, scope):
    """Accept one mmu_fence (Layer-1 call between ticks, test convention)."""
    assert h.dut.mmu_fence.rdy(), "mmu_fence not ready (a fence is in flight)"
    h.dut.mmu_fence(MMUFence(form=form, scope=scope))
    assert not h.dut.mmu_fence.rdy(), (
        "mmu_fence.rdy() must fall as soon as the fence is taken"
    )


def fence_in_progress(h):
    return not h.dut.mmu_fence.rdy()


def seed_entry(h, vmid, region, asid=1, global_=False, ppn=None):
    """Plant one entry carrying ``vmid`` at all four structures.

    ``region`` is a distinct 2M-aligned VA region per seeded entry so no two
    seeded entries overlap (the D15 single-hit invariant runs on every
    commit under PYO3_MMU_INVARIANT).  All entries are 4K-class.  ``ppn``
    is the translated page (default: a unique per-seed value).
    """
    vtag = (region & ((1 << 64) - 1)) >> 12
    if ppn is None:
        ppn = 0x500 + (vtag & 0xFFF)

    # ITLB + DTLB: first invalid slot.
    for arr, size in ((h.dut._state_itlb, h.dut._cfg_itlb_size),
                      (h.dut._state_dtlb, h.dut._cfg_dtlb_size)):
        for i in range(size):
            if not arr[i].valid:
                arr[i] = _TLBEntry(
                    valid=True, vtag=vtag, ppn=ppn, size=0, asid=asid,
                    perm=ITLB_PERM_R, global_=global_, vmid=vmid,
                    a=True, d=True,  # AD-satisfied fill (Q3-A fixture)
                )
                break
        else:
            raise AssertionError("seed_entry: L1 array full")

    # L2 TLB: first invalid way of the region's set.
    si = (region >> 21) & (h.dut._cfg_l2_sets - 1)
    for w in range(h.dut._cfg_l2_ways):
        if not h.dut._state_l2_valid[si][w]:
            h.dut._state_l2_valid[si][w] = 1
            h.dut._state_l2_base[si][w] = vtag
            h.dut._state_l2_size[si][w] = 0
            h.dut._state_l2_ppn[si][w] = ppn
            h.dut._state_l2_perm[si][w] = ITLB_PERM_R
            h.dut._state_l2_a[si][w] = True  # AD-satisfied fill (Q3-A)
            h.dut._state_l2_d[si][w] = True
            h.dut._state_l2_user[si][w] = False
            h.dut._state_l2_pbmt[si][w] = 0
            h.dut._state_l2_asid[si][w] = asid
            h.dut._state_l2_global[si][w] = global_
            h.dut._state_l2_vmid[si][w] = vmid
            break
    else:
        raise AssertionError("seed_entry: L2 set full")

    # MMUTC: first invalid slot (a level-1 pointer over the region's 2M).
    for i in range(h.dut._cfg_mmutc_size):
        if not h.dut._state_mmutc[i].valid:
            h.dut._state_mmutc[i] = _MMUTCEntry(
                valid=True, stage=1 if vmid else 0, level=1,
                prefix=(region & ((1 << 64) - 1)) >> 21,
                next_ppn=ppn, asid=asid, vmid=vmid, global_=global_,
            )
            break
    else:
        raise AssertionError("seed_entry: MMUTC full")


def entries_with_vmid(h, vmid):
    """Valid entries carrying ``vmid``, per structure (ITLB, DTLB, L2, MMUTC)."""
    itlb = [e for e in itlb_valid(h) if e.vmid == vmid]
    dtlb = [e for e in dtlb_valid(h) if e.vmid == vmid]
    l2 = [
        (si, w)
        for si, w in l2_valid_rows(h)
        if h.dut._state_l2_vmid[si][w] == vmid
    ]
    mmutc = [e for e in mmutc_valid(h) if e.vmid == vmid]
    return itlb, dtlb, l2, mmutc


# ---------------------------------------------------------------------------
# MMU-T10 — hfence.gvma VMID-only kills combined entries at all four
# ---------------------------------------------------------------------------


class TestT10GvmaVmidOnly:
    def test_gvma_vmid_only_kills_combined_at_all_four_structures(self):
        h, mem, pl2 = make_mmu_harness()

        # Combined victim (vmid=7), combined control (vmid=8), single-stage
        # control (vmid=0) — one entry of each at all four structures.
        seed_entry(h, vmid=7, region=0x40000000)
        seed_entry(h, vmid=8, region=0x40200000)
        seed_entry(h, vmid=0, region=0x40400000)
        for vm in (7, 8, 0):
            itlb, dtlb, l2, mmutc = entries_with_vmid(h, vm)
            assert itlb and dtlb and l2 and mmutc, (
                "seed entry vmid=%d missing from a structure" % vm
            )

        # hfence.gvma VMID-only for VMID 7.
        issue_fence(h, FENCE_HFENCE_GVMA, MMUFenceScope(vmid=7))
        for _ in range(10):
            h.sim_tick()
            if not fence_in_progress(h):
                break
        assert not fence_in_progress(h), "fence did not complete"

        # Every combined entry with VMID 7 is dead at all four structures.
        itlb, dtlb, l2, mmutc = entries_with_vmid(h, 7)
        assert not itlb and not dtlb and not l2 and not mmutc, (
            "hfence.gvma VMID-only must kill the combined entries carrying "
            "that VMID at all four structures (T10)"
        )
        # Controls survive: another VMID's combined entries, and the
        # single-stage entries (they carry VMID 0, outside the fence scope).
        for vm in (8, 0):
            itlb, dtlb, l2, mmutc = entries_with_vmid(h, vm)
            assert itlb and dtlb and l2 and mmutc, (
                "fence over-scoped: vmid=%d entries must survive (T10)" % vm
            )


# ---------------------------------------------------------------------------
# MMU-T11 — drain-then-sweep: fence waits, sweep kills the mid-drain fill
# ---------------------------------------------------------------------------


class TestT11DrainThenSweep:
    def test_fence_waits_sweep_kills_drain_fill_completes_after_sweep(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=4)
        root = mem.alloc_page()
        p1 = 0x40000000 + 0x1000
        p2 = 0x40200000 + 0x1000
        map_page(mem, root, p1, leaf_ppn=0x41, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, root, p2, leaf_ppn=0x42, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Two walks in flight (staggered starts so their fills land apart).
        drive_d(h, make_translate_req(tag=1, vaddr=p1, cmd=CMD_LD, satp=satp,
                                      cur_priv=1))
        for _ in range(3):
            h.sim_tick()
        drive_d(h, make_translate_req(tag=2, vaddr=p2, cmd=CMD_LD, satp=satp,
                                      cur_priv=1))
        for _ in range(6):
            h.sim_tick()
        assert walkers_active(h) == 2, "two walks must be in flight"

        # sfence.vma all: both S-stage walks are in scope (§3.9 step 2).
        issue_fence(h, FENCE_SFENCE_VMA, MMUFenceScope())

        got = []
        saw_fill_during_drain = False
        fence_ready_while_walk_active = False
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if fence_in_progress(h):
                if walkers_active(h) > 0:
                    pass  # the fence waits for the in-scope walks (T11)
                if any(e.valid for e in h.dut._state_dtlb):
                    saw_fill_during_drain = True
            else:
                if walkers_active(h) > 0:
                    fence_ready_while_walk_active = True
                break
        assert not fence_in_progress(h), "fence never completed"
        assert not fence_ready_while_walk_active, (
            "the fence completed while a walk was still in flight — it must "
            "drain the in-scope walks before sweeping (T11)"
        )
        assert saw_fill_during_drain, (
            "no fill landed during the drain — the scenario needs one"
        )

        # The sweep killed the fill(s) that landed during the drain, at all
        # four structures, and it did so before the fence completed.
        assert not any(e.valid for e in h.dut._state_dtlb), (
            "the sweep must kill the in-scope fill that landed during the "
            "drain (T11)"
        )
        assert not any(e.valid for e in h.dut._state_itlb)
        assert not l2_valid_rows(h), "the sweep covers the L2 TLB"
        assert not mmutc_valid(h), "the sweep covers the MMUTC"

        # Both walks answered normally under their own keys (the fence never
        # cancels a walk, §3.9 step 2).
        assert len(got) == 2, "both pre-fence walks answer: %r" % got
        by_tag = {r.tag: r for r in got}
        assert by_tag[1].paddr == 0x41000 and by_tag[2].paddr == 0x42000


# ---------------------------------------------------------------------------
# MMU-T12 — post-fence miss: no attach, own post-sweep walk (Q21 gate)
# ---------------------------------------------------------------------------


class TestT12PostFenceMissNoAttach:
    def test_post_fence_miss_never_attaches_and_walks_post_sweep(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=4)
        root = mem.alloc_page()
        va = 0x40000000 + 0x1000
        map_page(mem, root, va, leaf_ppn=0x41, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Pre-fence walk (generation 0) in flight.
        drive_d(h, make_translate_req(tag=1, vaddr=va, cmd=CMD_LD, satp=satp,
                                      cur_priv=1, epoch=0xB, tlb_hint=0xA))
        for _ in range(6):
            h.sim_tick()
        assert walkers_active(h) == 1
        w1_idx = next(
            i for i, w in enumerate(h.dut._state_walkers) if w.active
        )
        reads_before = mem.read_count

        # Fence mark: hfence.vvma all-ASID drains VS/combined walks only —
        # the S-stage walk above is out of scope and stays in flight.
        issue_fence(h, FENCE_HFENCE_VVMA, MMUFenceScope())
        h.sim_tick()

        # Post-fence miss (generation 1), SAME VA + context: the coalescing
        # key is identical (§3.6) — only the fence generation differs.
        drive_d(h, make_translate_req(tag=2, vaddr=va, cmd=CMD_LD, satp=satp,
                                      cur_priv=1, epoch=0xD, tlb_hint=0xC))

        got = []
        saw_second_walk = False
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            # No attach at any point (Q21: a post-fence miss never attaches
            # to a pre-fence in-flight walk).
            assert h.dut._state_walkers[w1_idx].waiters == (), (
                "the post-fence miss attached to the pre-fence walk (Q21 "
                "attachment gate broken)"
            )
            if fence_in_progress(h):
                # New walks do not start during a fence (§4.3): the miss
                # queues for its own POST-SWEEP walk.
                assert walkers_active(h) == 1, (
                    "a walk started while the fence was in progress"
                )
            elif h.dut._state_walkers[w1_idx].active:
                # Fence done, pre-fence walk still in flight: the queued
                # miss must take its own walk, not the coalescing attach
                # the same key would otherwise get (MMU-T04's exact shape).
                if walkers_active(h) == 2:
                    saw_second_walk = True
            if len(got) == 2:
                break

        assert len(got) == 2, "both misses answered: %r" % got
        by_tag = {r.tag: r for r in got}
        assert by_tag[1].paddr == 0x41000 and by_tag[2].paddr == 0x41000
        assert by_tag[1].epoch == 0xB and by_tag[2].epoch == 0xD
        assert by_tag[1].tlb_hint == 0xA and by_tag[2].tlb_hint == 0xC

        # Its own walk ran (a coalesced waiter adds no PTE read at all —
        # T04 pins exactly 3 reads for one walk + waiter; the resumed second
        # walk re-reads at least the leaf).
        assert saw_second_walk or mem.read_count > reads_before, (
            "the post-fence miss never got its own post-sweep walk"
        )
        assert mem.read_count > reads_before, (
            "post-fence miss answered from the pre-fence walk (attached): "
            "reads grew by 0"
        )


# ---------------------------------------------------------------------------
# MMU-T18 — combined entries die to BOTH hfence forms (D13)
# ---------------------------------------------------------------------------


class TestT18CombinedDiesToBothHfences:
    def test_vvma_all_asid_and_gvma_all_vmid_kill_combined(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        # The seeded 4K entries cover exactly their region base, so the
        # lookups below use the region bases themselves.
        va_a = 0x40000000  # phase-1 combined entry's VA
        va_b = 0x40200000  # phase-2 combined entry's VA
        va_c = 0x40400000  # single-stage control VA
        map_page(mem, root, va_a, leaf_ppn=0x41, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, root, va_b, leaf_ppn=0x42, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, root, va_c, leaf_ppn=0x43, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Phase 1: a combined entry (vmid=3) + a single-stage control.  The
        # seeded entries translate to the same PAs the mapped pages do, so
        # the hit/miss observable below is only about entry liveness.
        seed_entry(h, vmid=3, region=0x40000000, ppn=0x41)
        seed_entry(h, vmid=0, region=0x40400000, ppn=0x43)

        # The combined entry answers lookups before the fence.  The lookup
        # is UNDER THE SAME VMID the entry was seeded under — the row's own
        # stimulus ("the same VA under the same VMID"): a combined entry
        # matches only when ``vmid == request VMID`` (§3.1 step 2, Q26(a)).
        guest_hgatp = mk_hgatp(mode=8, vmid=3)
        r = translate_d(
            h, make_translate_req(tag=1, vaddr=va_a, cmd=CMD_LD, satp=satp,
                                  cur_priv=1, hgatp=guest_hgatp),
        )
        assert r.paddr == 0x41000 and r.l1_hit is True

        # hfence.vvma all-ASID kills it (VS scope + combined, D13).
        issue_fence(h, FENCE_HFENCE_VVMA, MMUFenceScope())
        for _ in range(10):
            h.sim_tick()
            if not fence_in_progress(h):
                break
        assert not fence_in_progress(h)
        for itlb, dtlb, l2, mmutc in (entries_with_vmid(h, 3),):
            assert not itlb and not dtlb and not l2 and not mmutc, (
                "hfence.vvma all-ASID must kill the combined entry (T18)"
            )

        # The same VA no longer hits the dead entry (same lookup stimulus:
        # the same VA under the same VMID, Q26(a)).
        r2 = translate_d(
            h, make_translate_req(tag=2, vaddr=va_a, cmd=CMD_LD, satp=satp,
                                  cur_priv=1, hgatp=guest_hgatp),
        )
        assert r2.l1_hit is False, "the combined entry must be dead (T18)"

        # Phase 2: a fresh combined entry (vmid=5); hfence.gvma all-VMID
        # kills it likewise.
        seed_entry(h, vmid=5, region=0x40200000, ppn=0x42)
        issue_fence(h, FENCE_HFENCE_GVMA, MMUFenceScope())
        for _ in range(10):
            h.sim_tick()
            if not fence_in_progress(h):
                break
        assert not fence_in_progress(h)
        itlb, dtlb, l2, mmutc = entries_with_vmid(h, 5)
        assert not itlb and not dtlb and not l2 and not mmutc, (
            "hfence.gvma all-VMID must kill the combined entry (T18)"
        )

        # Stage scope (§3.9 step 3 "for the fence's stage scope"): the
        # single-stage control survives BOTH hfence forms.
        itlb, dtlb, l2, mmutc = entries_with_vmid(h, 0)
        assert itlb and dtlb and l2 and mmutc, (
            "single-stage entries are outside the hfence stage scope (T18)"
        )


# ---------------------------------------------------------------------------
# Q19 — a fence.i flush raise is cache-lines-only, no mmu_fence
# ---------------------------------------------------------------------------


class _FlushBridgeStub:
    """Boundary stand-ins for the cachehier TB's icache + MMU sides.

    ``_ic_flush_to_cache`` is plain Python taking ``s``; the stub records
    every call it makes so the test can assert what the raise reaches.
    """

    def __init__(self):
        self.flush_req_calls = []
        self.mmu_calls = []
        self.icache = types.SimpleNamespace(flush_req=self._flush_req)
        self.mmu = types.SimpleNamespace(
            mmu_fence=self._mmu_call("mmu_fence"),
            itlb_invalidate=self._mmu_call("itlb_invalidate"),
        )

    def _flush_req(self, req):
        self.flush_req_calls.append(req)

    def _mmu_call(self, name):
        def _call(*args, **kwargs):
            self.mmu_calls.append(name)

        return _call


class TestQ19FenceIRaiseIsCacheLinesOnly:
    def test_fence_i_flush_raise_touches_cache_lines_only(self):
        """Q19: the fence.i raise (the type-0 FLUSH_INVALIDATE_ALL event)
        invalidates CACHE LINES only — it is not an MMU event.  The bridge
        must call no ``mmu_fence`` and no (retired) ``itlb_invalidate``."""
        from o3.interfaces.icache_flush_ifc import (
            FLUSH_INVALIDATE_ALL,
            ICacheFlushReq,
        )
        from o3_testbench.o3_core_cachehier_tb_cl import O3CoreCachehierTbCL

        stub = _FlushBridgeStub()
        req = ICacheFlushReq(
            flush_req_valid=True, flush_req_type=FLUSH_INVALIDATE_ALL,
            flush_req_tid=0,
        )
        O3CoreCachehierTbCL._ic_flush_to_cache(stub, req)

        assert stub.flush_req_calls == [req], (
            "the fence.i raise must reach the ICache (cache lines)"
        )
        assert stub.mmu_calls == [], (
            "Q19: a fence.i raise is cache-lines-only — the MMU must see "
            "no mmu_fence and no itlb_invalidate (got %r)" % stub.mmu_calls
        )
