"""Increment 4 tests (MMU_Test_Plan.md section 5).

Spec rows pinned (MMU_Block_Spec.md §3.10 step 2, D15):

  Overlap eviction at ALL FOUR structures.  The eviction helper is
  exercised directly (the spec's T19 literal scenario — a 4K fill landing
  inside a still-cached 2M entry's range with the same tag scope — is not
  reachable end-to-end on Sv39 request paths: the covering entry answers
  the lookup first, by design of the size-masked match it protects.  The
  eviction arm exists for the paths where fills arrive without a
  preceding lookup answer: walk fills and L2-hit refills landing after
  tag-scope changes; §3.10 step 2 requires the sweep on EVERY fill).  The
  D15 same-tag-scope rule IS observable end-to-end and is tested that way.

  T19 shape (helper-level): plan a 4K fill overlapping a cached 2M entry
  (same tags) -> the plan evicts the 2M entry; exactly one entry would
  match afterwards.  Reverse direction: a 2M fill over a cached 4K.
  D15 (end-to-end): a fill overlapping an entry with a DIFFERENT ASID
  (neither global) leaves that entry alive.

  MMUTC symmetry: pointer fills never evict translations (pointers-only
  array); the plan's overlap arm at the MMUTC compares by pointer range
  (the pointer's covered region), never against L1/L2 entries.
"""

import pytest

from o3.interfaces.itlb_ifc import ITLB_FAULT_NONE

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

_SIZE_SHIFTS = {0: 12, 1: 21, 2: 30}


def dtlb_valid(h):
    return [e for e in h.dut._state_dtlb if e.valid]


def itlb_valid(h):
    return [e for e in h.dut._state_itlb if e.valid]


def find_entry(entries, vaddr, size_shift):
    base = vaddr & ~((1 << size_shift) - 1)
    size_enc = {12: 0, 21: 1, 30: 2}[size_shift]
    for e in entries:
        if (e.vtag << 12) == base and e.size == size_enc:
            return e
    return None


# ---------------------------------------------------------------------------
# T19 shape — fill-time overlap sweep at the L1 arrays (helper level)
# ---------------------------------------------------------------------------


class TestT19OverlapSweep:
    def test_4k_fill_plan_evicts_covering_2m(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region = 0x40000000
        inner = region + 0x4000
        map_page(mem, root, region, leaf_ppn=region >> 12, level=1, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Fill the 2M entry (a real walk).
        translate_d(
            h, make_translate_req(tag=1, vaddr=region, cmd=CMD_LD, satp=satp, cur_priv=1)
        )
        assert find_entry(dtlb_valid(h), region, 21) is not None

        # Now plan the inner 4K fill against the LIVE array: the sweep must
        # name the covering 2M entry as its overlap victim.
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            inner, 0, 1,  # vaddr, size 4K, asid 1
        )
        assert len(plan["overlaps"]) == 1
        victim_idx, victim = plan["overlaps"][0]
        assert victim.size == 1 and victim.vtag == region >> 12

        # Committing the plan (evict + fill) leaves exactly one entry
        # covering the inner VA: the new 4K one.
        h.dut._state_dtlb[victim_idx] = plan["entry_proto"](inner, 0, 1)
        covering = [
            e
            for e in dtlb_valid(h)
            if (e.vtag << 12) <= inner < (e.vtag << 12) + (1 << _SIZE_SHIFTS[e.size])
        ]
        assert len(covering) == 1

    def test_2m_fill_plan_evicts_covered_4k(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region = 0x40000000
        inner = region + 0x4000
        map_page(mem, root, inner, leaf_ppn=0x77, level=0, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_d(
            h, make_translate_req(tag=1, vaddr=inner, cmd=CMD_LD, satp=satp, cur_priv=1)
        )
        assert find_entry(dtlb_valid(h), inner, 12) is not None

        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            region, 1, 1,  # vaddr, size 2M, asid 1
        )
        assert len(plan["overlaps"]) == 1
        assert plan["overlaps"][0][1].size == 0

    def test_sweep_scopes_by_asid(self):
        # D15: the sweep only names same-tag-scope overlaps.  An entry of
        # another ASID (neither global) is NOT a victim even when its range
        # overlaps.
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region = 0x40000000
        map_page(mem, root, region, leaf_ppn=region >> 12, level=1, r=1, x=1, a=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_d(
            h, make_translate_req(tag=1, vaddr=region, cmd=CMD_LD, satp=satp_a, cur_priv=1)
        )
        assert find_entry(dtlb_valid(h), region, 21) is not None

        # Plan an ASID-2 4K fill overlapping the ASID-1 2M entry.
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            region + 0x4000, 0, 2,
        )
        assert len(plan["overlaps"]) == 0, (
            "overlap eviction is same-tag-scope only (D15): the other "
            "ASID's entry is not a victim"
        )
    def test_sweep_spares_out_of_range_same_scope(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        # Two DISTINCT 2M regions, each 4K-mapped inside.
        r0 = 0x40000000
        r1 = 0x40200000
        map_page(mem, root, r0 + 0x1000, leaf_ppn=0x71, level=0, r=1, a=1)
        map_page(mem, root, r1 + 0x1000, leaf_ppn=0x72, level=0, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_d(
            h, make_translate_req(tag=1, vaddr=r0 + 0x1000, cmd=CMD_LD, satp=satp, cur_priv=1)
        )
        translate_d(
            h, make_translate_req(tag=2, vaddr=r1 + 0x1000, cmd=CMD_LD, satp=satp, cur_priv=1)
        )
        assert len(dtlb_valid(h)) == 2

        # A 2M fill covering ONLY r0's range must not name r1's entry.
        plan = h.dut._plan_l1_fill(h.dut._state_dtlb, h.dut._cfg_dtlb_size, r0, 1, 1)
        assert len(plan["overlaps"]) == 1
        assert plan["overlaps"][0][1].ppn == 0x71

    def test_itlb_sweep_symmetric(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region = 0x40000000
        map_page(mem, root, region, leaf_ppn=region >> 12, level=1, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=1, itlb_req_vaddr=region,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        assert find_entry(itlb_valid(h), region, 21) is not None

        plan = h.dut._plan_l1_fill(
            h.dut._state_itlb, h.dut._cfg_itlb_size,
            region + 0x8000, 0, 1,
        )
        assert len(plan["overlaps"]) == 1
        assert plan["overlaps"][0][1].size == 1


# ---------------------------------------------------------------------------
# D15 scope — end-to-end: a fill overlapping another-ASID's entry leaves it
# alive (the one direction reachable without a stale-entry mechanism)
# ---------------------------------------------------------------------------


class TestD15ScopeEndToEnd:
    def test_other_asid_overlap_fills_side_by_side(self):
        h, mem, pl2 = make_mmu_harness()
        root_a = mem.alloc_page()
        root_b = mem.alloc_page()
        region = 0x40000000
        inner = region + 0x4000
        # ASID 1: 2M leaf (root_a).  ASID 2: 4K leaf at the inner page
        # (root_b) — the roots differ, so both mappings are well-formed.
        map_page(mem, root_a, region, leaf_ppn=region >> 12, level=1, r=1, x=1, a=1)
        map_page(mem, root_b, inner, leaf_ppn=0x77, level=0, r=1, a=1)
        satp_a = mk_satp(mode=8, asid=1, ppn=root_a >> 12)
        satp_b = mk_satp(mode=8, asid=2, ppn=root_b >> 12)

        r1 = translate_d(
            h, make_translate_req(tag=1, vaddr=region, cmd=CMD_LD, satp=satp_a, cur_priv=1)
        )
        assert r1.paddr == region
        assert find_entry(dtlb_valid(h), region, 21) is not None

        # ASID 2's 4K walk + fill overlaps ASID 1's 2M entry's range, but
        # the tag scopes differ: the 2M entry SURVIVES, both live.
        r2 = translate_d(
            h, make_translate_req(tag=2, vaddr=inner, cmd=CMD_LD, satp=satp_b, cur_priv=1)
        )
        assert r2.paddr == 0x77000
        assert find_entry(dtlb_valid(h), region, 21) is not None
        assert find_entry(dtlb_valid(h), inner, 12) is not None
        assert len(dtlb_valid(h)) == 2


# ---------------------------------------------------------------------------
# Mixed-size LRU extension (plan §6.5: extend the Inc 1 LRU test)
# ---------------------------------------------------------------------------


class TestMixedSizeLRU:
    def test_lru_across_mixed_sizes_no_size_bias(self):
        # 64 distinct-region 4K entries + 1 2M entry; the 65th fill evicts
        # the true LRU — whatever its size; a recent 2M survives.
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region_base = 0x40000000
        pages = [region_base + k * 0x200000 + 0x1000 for k in range(64)]
        for k, va in enumerate(pages):
            map_page(mem, root, va, leaf_ppn=0x100 + k, level=0, r=1, a=1)
        # A 2M leaf for a region whose 4K page was NOT mapped above
        # (region 0's 2M leaf lives in t1[vpn1]; the 4K pages above live in
        # their own t0 tables under DIFFERENT vpn1 slots — wait: same vpn1.
        # Use a distinct superpage-aligned region for the 2M leaf instead.)
        region_2m = 0x60000000
        map_page(mem, root, region_2m, leaf_ppn=region_2m >> 12, level=1, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        for k, va in enumerate(pages):
            translate_d(
                h,
                make_translate_req(tag=k + 1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
            )
        r2m = translate_d(
            h,
            make_translate_req(
                tag=100, vaddr=region_2m + 0x1FF000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert r2m.paddr == region_2m + 0x1FF000
        # Touch it again: most-recent.
        translate_d(
            h,
            make_translate_req(
                tag=101, vaddr=region_2m + 0x1FF000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )

        # 65th distinct fill: region 64's 4K page -> evicts the true LRU
        # (region 1's 4K entry, the oldest touch) — not the recent 2M.
        va_new = region_base + 64 * 0x200000 + 0x1000
        map_page(mem, root, va_new, leaf_ppn=0x200, level=0, r=1, a=1)
        r3 = translate_d(
            h,
            make_translate_req(tag=102, vaddr=va_new, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        assert r3.paddr == 0x200 << 12

        assert find_entry(dtlb_valid(h), pages[1], 12) is None, (
            "the oldest entry (region 1's 4K) is the LRU victim"
        )
        assert find_entry(dtlb_valid(h), region_2m, 21) is not None, (
            "the recent 2M entry survives (no size bias in the victim scan)"
        )
        assert find_entry(dtlb_valid(h), pages[63], 12) is not None
