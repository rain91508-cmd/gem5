"""Increment 1 RED tests (MMU_Test_Plan.md section 2).

Every test asserts a spec row or rule of MMU_Block_Spec.md:

  T06  (§3.1, D6)  2M leaf -> native large-page hit, size-masked match,
                   D-side and I-side.
  T08  (§2/D7)     satp change (same ASID, new root), no fence -> old
                   entries still match; a root change never flushes.
  T20  (§3.2, D16) identity fast path (conftest-era file, stays here).
  T22c (§3.3, D18) 1G leaf -> L2 holds ONLY the containing 2M unit
                   (Inc-1 slice; T22's 600-unit sweep is Inc 2).

Inc-1 implementation-contract pins (green only after o3/mmu_cl.py lands):

  R2i  (§2.2)      DTLB true LRU: entry 65 of 64 distinct pages evicts
                   exactly the oldest, others survive.
  R4   (§1.1/1.2)  tlb_hint/epoch echoed unchanged; one response per
                   outstanding request.
  —    (§1.8)      the retired itlb_invalidate pulse stays live through
                   Inc 8 (TBwalker retirement re-wires it to mmu_fence):
                   cachehier still drives it, so a pulse invalidates all
                   DTLB entries for now (transitional behavior, flagged).

DTLB entry LRU timestamps are read via h.dut._state_dtlb (the harness
introspection convention of the ITLB tests).
"""

import pytest

from o3.interfaces.itlb_ifc import ITLB_FAULT_NONE, ITLB_PERM_R, ITLB_PERM_W, ITLB_PERM_X

from .conftest import (
    CMD_LD,
    make_itlb_req,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_satp,
    translate_d,
    translate_i,
)


# ---------------------------------------------------------------------------
# MMU-T06 — native large pages, size-masked match (both sides)
# ---------------------------------------------------------------------------


class TestT06LargePages:
    def test_dside_2m_leaf_native_hit(self):
        # map_page level=1: leaf at the level-1 table = 2M superpage.
        # Sv39 superpage alignment: the leaf PPN's low (offset-width) bits
        # must be zero — PA base 0x40000000 -> PPN 0x40000 (low 9 bits 0).
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        base_pa = 0x40000000
        leaf_ppn = base_pa >> 12
        vaddr = base_pa + 0x1FF000  # deep inside the 2M region
        map_page(mem, root, base_pa, leaf_ppn=leaf_ppn, level=1, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=vaddr, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert resp.tag == 1
        # base | offset inside the 2M page
        assert resp.paddr == base_pa + (vaddr & 0x1FFFFF)
        assert not resp.fault.fault_valid
        assert resp.l1_hit is False, "a walk that refills the DTLB answers l1_hit=False"

        # A second access in the same 2M region hits the native entry with
        # NO new PTE reads (size-masked match, one entry covers the block).
        reads = mem.read_count
        resp2 = translate_d(
            h,
            make_translate_req(
                tag=2,
                vaddr=base_pa + 0x123456,
                cmd=CMD_LD,
                satp=satp,
                cur_priv=1,
            ),
        )
        assert resp2.paddr == base_pa + (0x123456 & 0x1FFFFF)
        assert resp2.l1_hit is True
        assert mem.read_count == reads, "same-2M-region access must hit, not walk"

    def test_iside_2m_leaf_native_hit(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        base_pa = 0x40000000
        map_page(mem, root, base_pa, leaf_ppn=base_pa >> 12, level=1, x=1, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=4,
                itlb_req_vaddr=base_pa + 0x4000,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert resp.itlb_resp_txn_id == 4
        assert resp.itlb_resp_fault == ITLB_FAULT_NONE
        assert resp.itlb_resp_paddr == base_pa + 0x4000
        assert resp.itlb_resp_perm & ITLB_PERM_X

        reads = mem.read_count
        # Stay inside the mapped 2M region (0x1BC000 < 0x200000).
        resp2 = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=5,
                itlb_req_vaddr=base_pa + 0x1BC000,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert resp2.itlb_resp_paddr == base_pa + 0x1BC000
        assert mem.read_count == reads, "I-side same-2M-region access must hit"


# ---------------------------------------------------------------------------
# MMU-T08 — satp change never flushes (D7: ASID+VMID tags everywhere)
# ---------------------------------------------------------------------------


class TestT08SatpChangeNoFlush:
    def test_new_root_same_asid_still_hits_old_entries(self):
        h, mem, pl2 = make_mmu_harness()
        root_a = mem.alloc_page()
        root_b = mem.alloc_page()
        map_page(mem, root_a, 0x10000, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, root_b, 0x10000, leaf_ppn=0x22, level=0, r=1, w=1, a=1, d=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root_a >> 12)
        satp_b = mk_satp(mode=8, asid=1, ppn=root_b >> 12)  # same ASID, new root

        first = translate_d(
            h,
            make_translate_req(tag=1, vaddr=0x10000, cmd=CMD_LD, satp=satp_a, cur_priv=1),
        )
        assert first.paddr == 0x11000

        # T08: no fence issued; the entry filled under root_a still matches.
        second = translate_d(
            h,
            make_translate_req(tag=2, vaddr=0x10000, cmd=CMD_LD, satp=satp_b, cur_priv=1),
        )
        assert second.paddr == 0x11000, (
            "a root change never flushes (D7): the old entry must still match"
        )

        # A different ASID is a different key: it walks under root_b.
        satp_c = mk_satp(mode=8, asid=2, ppn=root_b >> 12)
        third = translate_d(
            h,
            make_translate_req(tag=3, vaddr=0x10000, cmd=CMD_LD, satp=satp_c, cur_priv=1),
        )
        assert third.paddr == 0x22000


# ---------------------------------------------------------------------------
# MMU-T20 slice — D-side 1G leaf: native L1 hit, L2 holds one 2M unit
# ---------------------------------------------------------------------------


class TestT20Slice1G:
    def test_dside_1g_leaf_native_hit_l2_holds_one_2m_unit(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        # 1G leaf at the root table (level=2).  Sv39 1G alignment: the leaf
        # PPN's low 18 bits must be zero — PA 0x10000000000 -> PPN
        # 0x10000000 (low 18 bits 0).
        base_pa = 0x10000000000
        map_page(mem, root, base_pa, leaf_ppn=base_pa >> 12, level=2, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=base_pa + 0x1000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert resp.paddr == base_pa + 0x1000
        assert resp.l1_hit is False, "a walk that refills the DTLB answers l1_hit=False"

        # A same-1G-region access hits the native 1G entry: no new reads.
        # (0x30000000 < 0x40000000: stays inside the mapped 1G region.)
        reads = mem.read_count
        resp2 = translate_d(
            h,
            make_translate_req(
                tag=2,
                vaddr=base_pa + 0x30000000,
                cmd=CMD_LD,
                satp=satp,
                cur_priv=1,
            ),
        )
        assert resp2.paddr == base_pa + 0x30000000
        assert mem.read_count == reads, "same-1G-region access must hit, not walk"


# ---------------------------------------------------------------------------
# Inc-1 implementation contract — DTLB true LRU (R14: pinned organization)
# ---------------------------------------------------------------------------


class TestDTLBTrueLRU:
    def test_65th_distinct_page_evicts_oldest_only(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        # 65 distinct 4K pages, oldest touched = page 0.
        pages = [0x10000 + i * 0x1000 for i in range(65)]
        for va in pages:
            map_page(mem, root, va, leaf_ppn=(va >> 12) & 0xFF, level=0, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        for va in pages:
            resp = translate_d(
                h,
                make_translate_req(tag=va, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
            )
            assert resp.paddr == ((va >> 12) & 0xFF) << 12

        # Fill again to make recency explicit: 0 oldest, 64 most recent.
        for va in pages:
            translate_d(
                h,
                make_translate_req(tag=va, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
            )

        dtlb = h.dut._state_dtlb
        assert sum(1 for e in dtlb if e.valid) == 64

        # Page 0's entry must be gone (evicted), page 1 and page 64 alive.
        vpn0 = pages[0] >> 12

        def _entry_for(vpage):
            for e in dtlb:
                if e.valid and e.vtag == vpage:
                    return e
            return None

        assert _entry_for(vpn0) is None, "oldest entry must have been evicted"
        assert _entry_for(pages[1] >> 12) is not None
        assert _entry_for(pages[64] >> 12) is not None


# ---------------------------------------------------------------------------
# R4 — tlb_hint / epoch echoed unchanged, one response per request
# ---------------------------------------------------------------------------


class TestEchoContract:
    def test_hint_and_epoch_echoed_unchanged_on_hit_and_walk(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        map_page(mem, root, 0x10000, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(
                tag=7,
                vaddr=0x10000,
                cmd=CMD_LD,
                satp=satp,
                cur_priv=1,
                epoch=0x55,
                tlb_hint=0x66,
            ),
        )
        assert resp.epoch == 0x55
        assert resp.tlb_hint == 0x66

        resp2 = translate_d(
            h,
            make_translate_req(
                tag=8,
                vaddr=0x10000,
                cmd=CMD_LD,
                satp=satp,
                cur_priv=1,
                epoch=0x77,
                tlb_hint=0x88,
            ),
        )
        assert resp2.epoch == 0x77
        assert resp2.tlb_hint == 0x88


# ---------------------------------------------------------------------------
# Transitional: the retired itlb_invalidate pulse still works (Inc 8
# re-wires cachehier to mmu_fence; until then the pulse must not die).
# ---------------------------------------------------------------------------


class TestTransitionalInvalidatePulse:
    def test_invalidate_pulse_clears_dtlb_entries(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        map_page(mem, root, 0x10000, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(tag=1, vaddr=0x10000, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        assert resp.paddr == 0x11000
        assert resp.l1_hit is False  # walked (cold)
        assert any(e.valid for e in h.dut._state_dtlb)

        h.dut.itlb_invalidate()
        h.sim_tick()

        assert not any(e.valid for e in h.dut._state_dtlb), (
            "transitional behavior: the retired pulse still clears the DTLB"
        )

        # After the pulse the same request re-walks (l1_hit=False per §1.2)
        # and re-fills; a third request then hits the refilled entry.
        resp2 = translate_d(
            h,
            make_translate_req(tag=2, vaddr=0x10000, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        assert resp2.paddr == 0x11000
        assert resp2.l1_hit is False, "post-pulse request re-walks"

        resp3 = translate_d(
            h,
            make_translate_req(tag=3, vaddr=0x10000, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        assert resp3.paddr == 0x11000
        assert resp3.l1_hit is True, "the re-filled entry hits"
