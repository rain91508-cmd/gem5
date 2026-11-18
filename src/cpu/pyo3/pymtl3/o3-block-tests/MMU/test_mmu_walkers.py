"""Increment 3 RED tests (MMU_Test_Plan.md section 4).

Spec rows pinned (MMU_Block_Spec.md):

  T01 (§1/ADR D1)   a D-side and an I-side miss concurrently: ONE MMU,
                    shared L2 + walker pool, SEPARATE L1s (a fill never
                    writes a side's L1 it was not requested from, §3.10).
  T03 (§2.6, D3)    5 concurrent misses, 4 walkers: 4 walk, the 5th
                    waits in the miss queue; nothing is dropped.
  T04 (§3.6, D3/D4) a second miss with the same key while the first
                    walks attaches as a waiter: one walk, both answered
                    under their own keys (echo per waiter).
  T05 (§3.11, D3)   work-conserving round-robin: grants alternate while
                    both sides are queued; an idle side's turn is
                    skipped, never burning a walker slot.

Walker-pool introspection (harness convention): ``h.dut._state_walkers``
(list of per-walker FSM states), ``_state_missq_d_count`` /
``_state_missq_i_count``, ``_state_rr_side``.
"""

import pytest

from o3.interfaces.itlb_ifc import ITLB_FAULT_NONE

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
    translate_d,
    translate_i,
)


def walkers_active(h):
    return sum(1 for w in h.dut._state_walkers if w.active)


def missq_total(h):
    return h.dut._state_missq_d_count + h.dut._state_missq_i_count


def waiters_of(h, widx):
    return h.dut._state_walkers[widx].waiters


# ---------------------------------------------------------------------------
# MMU-T01 — one MMU, shared pool/L2, separate L1s
# ---------------------------------------------------------------------------


class TestT01OneMMUBothSides:
    def test_d_and_i_miss_concurrent(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=2)
        root = mem.alloc_page()
        page_d = 0x10000
        page_i = (1 << 30) + 0x1000  # distinct vpn2: no MMUTC pointer reuse
        map_page(mem, root, page_d, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, root, page_i, leaf_ppn=0x22, level=0, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        drive_d(h, make_translate_req(tag=1, vaddr=page_d, cmd=CMD_LD, satp=satp, cur_priv=1))
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=4, itlb_req_vaddr=page_i,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        got_d, got_i = [], []
        for _ in range(60):
            h.sim_tick()
            got_d.extend(collect_d(h))
            got_i.extend(collect_i(h))
            if len(got_d) and len(got_i):
                break
        assert len(got_d) == 1 and len(got_i) == 1
        # leaf_ppn 0x11/0x22: the mapped PAs, not the VAs
        assert got_d[0].paddr == 0x11000
        assert got_i[0].itlb_resp_paddr == 0x22000
        assert got_i[0].itlb_resp_fault == ITLB_FAULT_NONE

        # Separate L1s: each side holds ONLY its own fill (§3.10 step 1).
        d_tags = [e.vtag for e in h.dut._state_dtlb if e.valid]
        i_tags = [e.vtag for e in h.dut._state_itlb if e.valid]
        assert (page_d >> 12) in d_tags
        assert (page_i >> 12) not in d_tags
        assert (page_i >> 12) in i_tags
        assert (page_d >> 12) not in i_tags

        # Both sides walked (the walker pool is shared by both requests).
        assert mem.read_count == 6, "two full 3-read walks (no shared pointers)"


# ---------------------------------------------------------------------------
# MMU-T03 — 5 concurrent misses, 4 walkers, the 5th waits
# ---------------------------------------------------------------------------


class TestT03FiveMissesFourWalkers:
    def test_fifth_waits_in_miss_queue_nothing_dropped(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        pages = [(k << 30) + 0x1000 for k in range(5)]
        for k, va in enumerate(pages):
            map_page(mem, root, va, leaf_ppn=0x40 + k, level=0, r=1, a=1)

        # Drive 5 D-side misses, one per cycle; walks are long (resp_lat=3),
        # so all 5 are accepted before any completes.
        for k, va in enumerate(pages):
            drive_d(
                h,
                make_translate_req(tag=k + 1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
            )
            h.sim_tick()
        h.sim_tick()
        h.sim_tick()

        assert walkers_active(h) == 4, "4 walkers in flight"
        assert missq_total(h) == 1, "the 5th miss waits in the miss queue"

        # Nothing dropped: all 5 answered with correct translations.
        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if len(got) == 5:
                break
        assert len(got) == 5
        by_tag = {r.tag: r for r in got}
        assert set(by_tag) == {1, 2, 3, 4, 5}
        for k, va in enumerate(pages):
            # leaf_ppn was 0x40+k: the mapped PA, not the VA.
            assert by_tag[k + 1].paddr == (0x40 + k) << 12, (
                k, hex(by_tag[k + 1].paddr)
            )
        assert missq_total(h) == 0
        assert walkers_active(h) == 0


# ---------------------------------------------------------------------------
# MMU-T04 — duplicate-miss coalescing
# ---------------------------------------------------------------------------


class TestT04Coalescing:
    def test_second_miss_same_va_attaches_one_walk(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Walk 1 starts.
        drive_d(
            h,
            make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                epoch=0xB, tlb_hint=0xA,
            ),
        )
        h.sim_tick()
        h.sim_tick()

        # Second miss, same VA + context, while the first walks: attaches.
        drive_d(
            h,
            make_translate_req(
                tag=2, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                epoch=0xD, tlb_hint=0xC,
            ),
        )
        # Tick 1: the duplicate's miss is pushed; tick 2: the grant point
        # sees the now-active walk 1 and coalesces; tick 3: the merged
        # walker state commits (waiters visible).
        h.sim_tick()
        h.sim_tick()
        h.sim_tick()

        assert walkers_active(h) == 1, "no second walk"
        assert missq_total(h) == 0, "the duplicate attached, it did not queue"
        assert len(waiters_of(h, 0)) == 1

        reads_mid = mem.read_count

        # Both answered under their own keys (echo per waiter, §3.6 step 2).
        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if len(got) == 2:
                break
        assert len(got) == 2
        by_tag = {r.tag: r for r in got}
        # leaf_ppn 0x11: the mapped PA, not the VA
        assert by_tag[1].paddr == 0x11000 and by_tag[2].paddr == 0x11000
        assert by_tag[1].epoch == 0xB and by_tag[1].tlb_hint == 0xA
        assert by_tag[2].epoch == 0xD and by_tag[2].tlb_hint == 0xC

        # ONE walk: exactly 3 PTE reads (4K mapping), the waiter added none.
        assert mem.read_count == 3, (
            "coalescing must not issue a second walk (reads: %d)" % mem.read_count
        )

    def test_d_waiter_paddr_recomposes_own_page_offset(self):
        # §3.6 step 2 (Gap 3, revision round 3): each coalesced waiter's
        # translate_result.paddr is recomposed from THAT waiter's vaddr
        # against the filled entry — never the primary's whole leaf_paddr.
        # Same 4K page (same coalescing key), different page offsets.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        root = mem.alloc_page()
        va1 = 0x10000  # offset 0x000
        va2 = 0x10048  # offset 0x048, same 4K page
        map_page(mem, root, va1, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        drive_d(
            h,
            make_translate_req(
                tag=1, vaddr=va1, cmd=CMD_LD, satp=satp, cur_priv=1,
                epoch=0xB, tlb_hint=0xA,
            ),
        )
        h.sim_tick()
        h.sim_tick()
        drive_d(
            h,
            make_translate_req(
                tag=2, vaddr=va2, cmd=CMD_LD, satp=satp, cur_priv=1,
                epoch=0xD, tlb_hint=0xC,
            ),
        )
        h.sim_tick()
        h.sim_tick()
        h.sim_tick()

        assert walkers_active(h) == 1, "same page key: one walk"
        assert missq_total(h) == 0
        assert len(waiters_of(h, 0)) == 1, "the offset-different miss coalesces"

        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if len(got) == 2:
                break
        assert len(got) == 2
        by_tag = {r.tag: r for r in got}
        # Per-waiter recomposition: page base 0x11000 + EACH requester's
        # own page offset — the waiter must NOT inherit the primary's PA.
        assert by_tag[1].paddr == 0x11000, hex(by_tag[1].paddr)
        assert by_tag[2].paddr == 0x11048, hex(by_tag[2].paddr)
        assert by_tag[1].epoch == 0xB and by_tag[1].tlb_hint == 0xA
        assert by_tag[2].epoch == 0xD and by_tag[2].tlb_hint == 0xC
        # ONE walk: exactly 3 PTE reads, the waiter added none.
        assert mem.read_count == 3, (
            "coalescing must not issue a second walk (reads: %d)" % mem.read_count
        )

    def test_i_waiter_paddr_recomposes_own_page_offset(self):
        # §3.6 step 2 (Gap 3): the I-side itlb_resp fan-out recomposes the
        # waiter's itlb_resp_paddr from the waiter's own itlb_req_vaddr.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        root = mem.alloc_page()
        va1 = 0x10000  # offset 0x000
        va2 = 0x10088  # offset 0x088, same 4K page
        map_page(mem, root, va1, leaf_ppn=0x22, level=0, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=4, itlb_req_vaddr=va1,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        h.sim_tick()
        h.sim_tick()
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=5, itlb_req_vaddr=va2,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        h.sim_tick()
        h.sim_tick()
        h.sim_tick()

        assert walkers_active(h) == 1, "same page key: one walk"
        assert missq_total(h) == 0
        assert len(waiters_of(h, 0)) == 1, "the offset-different miss coalesces"

        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_i(h))
            if len(got) == 2:
                break
        assert len(got) == 2
        by_txn = {r.itlb_resp_txn_id: r for r in got}
        # Per-waiter recomposition: page base 0x22000 + EACH requester's
        # own page offset.
        assert by_txn[4].itlb_resp_paddr == 0x22000, hex(by_txn[4].itlb_resp_paddr)
        assert by_txn[5].itlb_resp_paddr == 0x22088, hex(by_txn[5].itlb_resp_paddr)
        assert by_txn[4].itlb_resp_fault == ITLB_FAULT_NONE
        assert by_txn[5].itlb_resp_fault == ITLB_FAULT_NONE
        assert mem.read_count == 3, (
            "coalescing must not issue a second walk (reads: %d)" % mem.read_count
        )

    def test_different_asid_same_va_walks_separately(self):
        # §3.6 step 3: a different latched context is a DIFFERENT key.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root >> 12)
        satp_b = mk_satp(mode=8, asid=2, ppn=root >> 12)

        drive_d(h, make_translate_req(tag=1, vaddr=va, cmd=CMD_LD, satp=satp_a, cur_priv=1))
        h.sim_tick()
        h.sim_tick()
        drive_d(h, make_translate_req(tag=2, vaddr=va, cmd=CMD_LD, satp=satp_b, cur_priv=1))
        # Pipeline: push commits one tick after the drive, the grant lands
        # one tick later, its commit one tick after that (three committed
        # ticks before both walks are active).
        h.sim_tick()
        h.sim_tick()
        h.sim_tick()

        assert walkers_active(h) == 2, "different context: a second walk starts"
        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect_d(h))
            if len(got) == 2:
                break
        assert len(got) == 2 and all(r.paddr == 0x11000 for r in got)
        assert mem.read_count == 6


# ---------------------------------------------------------------------------
# MMU-T05 — work-conserving round-robin
# ---------------------------------------------------------------------------


class TestT05RoundRobin:
    def _make_four_regions(self, h, mem):
        root = mem.alloc_page()
        pages = [(k << 30) + 0x1000 for k in range(4)]
        for k, va in enumerate(pages):
            map_page(mem, root, va, leaf_ppn=0x40 + k, level=0, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        return pages, satp

    def test_grants_alternate_while_both_sides_queued(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        pages, satp = self._make_four_regions(h, mem)

        # Interleaved D, I, D, I — grants alternate (rr flips per grant).
        drive_d(h, make_translate_req(tag=1, vaddr=pages[0], cmd=CMD_LD, satp=satp, cur_priv=1))
        h.sim_tick()
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=4, itlb_req_vaddr=pages[1],
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        h.sim_tick()
        drive_d(h, make_translate_req(tag=2, vaddr=pages[2], cmd=CMD_LD, satp=satp, cur_priv=1))
        h.sim_tick()
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=5, itlb_req_vaddr=pages[3],
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        h.sim_tick()
        # Settle the push→commit→grant pipeline: each drive's grant commits
        # two ticks after its push; two settled ticks after the last drive
        # put all four grants in the committed walker state.
        h.sim_tick()
        h.sim_tick()

        # 4 grants happened (D, I, D, I): rr flipped back to D (0).
        assert h.dut._state_rr_side == 0
        assert walkers_active(h) == 4

        got_d, got_i = [], []
        for _ in range(150):
            h.sim_tick()
            got_d.extend(collect_d(h))
            got_i.extend(collect_i(h))
            if len(got_d) == 2 and len(got_i) == 2:
                break
        assert len(got_d) == 2 and len(got_i) == 2
        assert {r.tag for r in got_d} == {1, 2}
        assert {r.itlb_resp_txn_id for r in got_i} == {4, 5}
        # leaf_ppn 0x40+k: the mapped PAs, not the VAs
        assert all(r.paddr == (0x40 + 0) << 12 for r in got_d if r.tag == 1)
        assert all(
            r.itlb_resp_paddr == (0x40 + 3) << 12
            for r in got_i
            if r.itlb_resp_txn_id == 5
        )

    def test_idle_side_turn_skipped_never_burns_a_walker(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
        pages, satp = self._make_four_regions(h, mem)

        # 3 D-side misses only (I side idle), then 1 I-side miss.
        for k in range(3):
            drive_d(
                h,
                make_translate_req(
                    tag=k + 1, vaddr=pages[k], cmd=CMD_LD, satp=satp, cur_priv=1
                ),
            )
            h.sim_tick()
        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=9, itlb_req_vaddr=pages[3],
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        h.sim_tick()
        # Settle the push→commit→grant pipeline (same as the alternate test).
        h.sim_tick()
        h.sim_tick()

        # Grants: D (rr->I), D (I idle: skip, rr->I), D (skip, rr->I),
        # I (grant, rr->D).  All 4 walkers occupied; nothing dropped.
        assert walkers_active(h) == 4
        assert h.dut._state_rr_side == 0

        got_d, got_i = [], []
        for _ in range(150):
            h.sim_tick()
            got_d.extend(collect_d(h))
            got_i.extend(collect_i(h))
            if len(got_d) == 3 and len(got_i) == 1:
                break
        assert len(got_d) == 3 and len(got_i) == 1
        assert {r.tag for r in got_d} == {1, 2, 3}
        assert got_i[0].itlb_resp_txn_id == 9
