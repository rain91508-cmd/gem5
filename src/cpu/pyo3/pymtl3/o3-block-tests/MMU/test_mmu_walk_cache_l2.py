"""Increment 2 RED tests (MMU_Test_Plan.md section 3).

Spec rows pinned (MMU_Block_Spec.md):

  T02  (§3.4, D2/D5)  a later walk for a page in the same 2M region
                      resumes from the cached pointer: ONE table read.
  T07  (§3.3, D6/D18) 1G leaf -> native DTLB hit; the L2 holds ONLY the
                      containing 2M unit.
  T22  (§3.3, D18)    600 distinct 2M units of one 1G region -> the L2
                      accrues only the units actually requested, one per
                      request; no 512-entry splinter ever materializes.
  §3.3 step 3         an L2 hit refills the requesting L1 and answers
                      from the refilled entry (zero PTE reads).
  §3.4/§2.4           the MMUTC holds pointers only, both levels, never
                      answers a translation by itself.

Read COUNTS are the oracle (the plan: "the test counts PL2 reads, not
just outcomes -- a resume that re-reads the root fails").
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


# ---------------------------------------------------------------------------
# Introspection helpers (harness convention: DUT internal state)
# ---------------------------------------------------------------------------


def l2_valid_count(h):
    return sum(sum(1 for v in row if v) for row in h.dut._state_l2_valid)


def l2_entries(h):
    out = []
    for si, row in enumerate(h.dut._state_l2_valid):
        for w, v in enumerate(row):
            if v:
                out.append(
                    dict(
                        set=si,
                        way=w,
                        base=h.dut._state_l2_base[si][w],
                        size=h.dut._state_l2_size[si][w],
                        ppn=h.dut._state_l2_ppn[si][w],
                        asid=h.dut._state_l2_asid[si][w],
                    )
                )
    return out


def mmutc_valid_count(h):
    return sum(1 for e in h.dut._state_mmutc if e.valid)


# ---------------------------------------------------------------------------
# MMU-T02 — walk-cache resume: one table read
# ---------------------------------------------------------------------------


class TestT02WalkCacheResume:
    def test_neighbouring_page_same_2m_region_one_table_read(self):
        # T02's resume mechanism needs an L2 MISS on the second walk (with
        # a shared L2 the first walk's leaf would answer it at 0 reads --
        # that path is pinned by test_l2_hit_refills_l1_without_walk).
        # Shape: two 2M regions under ONE 1G root pointer.  Walk 1 = root
        # PTE + 2M leaf (2 reads, MMUTC caches the root pointer).  Walk 2
        # = MMUTC hit on the root pointer + the leaf read = exactly 1.
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        region_a = 0x40000000
        region_b = 0x40200000  # next 2M unit, same 1G region
        map_page(mem, root, region_a, leaf_ppn=region_a >> 12, level=1, r=1, x=1, a=1)
        map_page(mem, root, region_b, leaf_ppn=region_b >> 12, level=1, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=region_a + 0x1FF000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert resp.paddr == region_a + 0x1FF000
        assert mem.read_count == 2, "2M-leaf walk = root PTE + leaf"
        assert mmutc_valid_count(h) == 1, "the root pointer must be cached"

        # Walk 2 (I-side, the SECOND 2M region): ITLB cold, L2 holds only
        # region_a's leaf -> L2 miss; the walk resumes from the cached root
        # pointer and reads exactly ONE table entry (region_b's leaf).
        resp2 = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=4,
                itlb_req_vaddr=region_b + 0x1000,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert resp2.itlb_resp_fault == ITLB_FAULT_NONE
        assert resp2.itlb_resp_paddr == region_b + 0x1000
        assert mem.read_count == 3, (
            "the second walk must cost exactly ONE table read "
            "(resume from the cached pointer), got +%d"
            % (mem.read_count - 2)
        )

    def test_l2_hit_refills_l1_without_walk(self):
        # §3.3 step 3: D-side walk fills DTLB + L2 (2M entry).  An I-side
        # request in the same region misses the (cold) ITLB, HITS the
        # shared L2, refills the ITLB, and answers with zero PTE reads.
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        base_pa = 0x40000000
        map_page(mem, root, base_pa, leaf_ppn=base_pa >> 12, level=1, r=1, x=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=base_pa + 0x1FF000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        reads_after_walk = mem.read_count
        assert l2_valid_count(h) == 1

        resp = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=7,
                itlb_req_vaddr=base_pa + 0x4000,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert resp.itlb_resp_paddr == base_pa + 0x4000
        assert mem.read_count == reads_after_walk, "L2 hit must not read PTEs"

        # The refill makes a second I-side request an ITLB hit (still 0).
        resp2 = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=8,
                itlb_req_vaddr=base_pa + 0x8000,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert resp2.itlb_resp_paddr == base_pa + 0x8000
        assert mem.read_count == reads_after_walk


# ---------------------------------------------------------------------------
# MMU-T07 — 1G leaf: native DTLB hit; L2 holds only the containing 2M unit
# ---------------------------------------------------------------------------


class TestT07L2One2MUnit:
    def test_1g_leaf_native_hit_l2_holds_containing_unit(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        base_pa = 0x10000000000  # 1G-aligned
        # Address X in 2M unit 2 of the region (non-trivial derivation).
        x = base_pa + 2 * 0x200000 + 0x1234
        map_page(mem, root, base_pa, leaf_ppn=base_pa >> 12, level=2, r=1, a=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_d(
            h,
            make_translate_req(tag=1, vaddr=x, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        assert resp.paddr == x
        assert resp.l1_hit is False  # walked
        assert mem.read_count == 1, "1G leaf = root-table leaf, one read"

        # A request elsewhere in the region hits the native 1G DTLB entry.
        reads = mem.read_count
        resp2 = translate_d(
            h,
            make_translate_req(
                tag=2, vaddr=base_pa + 0x30000000, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert resp2.paddr == base_pa + 0x30000000
        assert resp2.l1_hit is True
        assert mem.read_count == reads

        # The L2 holds ONLY the containing 2M unit of X -- not a splinter.
        entries = l2_entries(h)
        assert len(entries) == 1, "L2 must hold exactly the containing unit"
        e = entries[0]
        assert e["size"] == 1, "the L2 entry is a 2M unit (size encoding 1)"
        # base is the block-base VPN (the L1 vtag convention)
        assert e["base"] == (x >> 12) & ~0x1FF
        # unit PPN = the containing unit's base PA >> 12 (D18: derived from
        # the same leaf, base adjusted to that unit)
        assert e["ppn"] == (x & ~0x1FFFFF) >> 12
        assert e["asid"] == 1


# ---------------------------------------------------------------------------
# MMU-T22 — 600 units accrue on demand; no 512-entry splinter
# ---------------------------------------------------------------------------


class TestT22NoSplinter:
    def test_600_units_accrue_one_per_request(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        # 600 2M units span TWO 1G regions (512 units each); map both 1G
        # leaves under the same root so every unit walks from one root.
        base_pa = 0x10000000000
        x0 = base_pa + 0x1000  # unit 0
        map_page(mem, root, base_pa, leaf_ppn=base_pa >> 12, level=2, r=1, x=1, a=1)
        map_page(
            mem, root, base_pa + (1 << 30),
            leaf_ppn=(base_pa + (1 << 30)) >> 12, level=2, r=1, x=1, a=1,
        )
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        translate_d(
            h,
            make_translate_req(tag=1, vaddr=x0, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        reads_walk1 = mem.read_count
        assert reads_walk1 == 1
        # THE anti-splinter assert: after the first walk the L2 holds the
        # one containing unit -- an eager splinter would hold 512.
        assert l2_valid_count(h) == 1

        # 600 distinct 2M units, each request a MISS on both L1s so each
        # one walks: ASIDs rotate mod 32 (the 16-entry ITLB evicts an
        # ASID's entry after 16 other distinct-ASID walks, so every
        # request walks).  Every walk accrues its unit's 2M entry in the
        # shared L2 -- one per request, no splinter.  (With a single
        # ASID the native 1G L1 entry would hit forever and only one
        # walk would ever happen; the spec's tags make ASID part of the
        # key, which is exactly the T22 stimulus's leverage.)
        units = 600
        for k in range(1, units + 1):
            va = base_pa + k * 0x200000 + 0x1000
            asid = 1 + (k % 32)
            resp = translate_i(
                h,
                make_itlb_req(
                    itlb_req_txn_id=k,
                    itlb_req_vaddr=va,
                    itlb_req_cur_priv=1,
                    itlb_req_satp=mk_satp(mode=8, asid=asid, ppn=root >> 12),
                ),
            )
            assert resp.itlb_resp_fault == ITLB_FAULT_NONE
            assert resp.itlb_resp_paddr == va

        # One L2 entry per requested unit (+ the walk-1 unit): 601 total.
        assert l2_valid_count(h) == 1 + units, (
            "the L2 accrues exactly the units actually requested "
            "(got %d, expected %d)" % (l2_valid_count(h), 1 + units)
        )
        assert mem.read_count == reads_walk1 + units

        # Spot-check a late unit's translation math via the D-side (DTLB
        # was never filled for these units; it walks once and hits after).
        va_late = base_pa + 550 * 0x200000 + 0xABC
        resp = translate_d(
            h,
            make_translate_req(
                tag=99, vaddr=va_late, cmd=CMD_LD, satp=satp, cur_priv=1
            ),
        )
        assert resp.paddr == va_late
