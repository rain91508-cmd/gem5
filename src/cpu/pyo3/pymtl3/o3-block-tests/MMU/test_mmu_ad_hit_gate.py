"""Q3-A tests (plan-set 2026-11-11 P2) — the §3.1 step-4 A/D hit gate.

Spec rows pinned (MMU_Block_Spec.md + _docs_delta/MMU_Block_Spec_delta.md):

  1.  Store/AMO to a D=0 page faults on the HIT path: an entry filled by a
      load walk carries d=0; a later store hits it and is treated as a
      MISS — the walk applies §3.7 (Svadu CAS where ADUE=1, page fault
      where ADUE=0).  The walk path already checked D; only the hit path
      leaked (the ruled root cause).
  2.  Access to an A=0 page faults per ADUE modes (§3.7 step 5): ADUE=0
      ⇒ page fault by access type; ADUE=1 ⇒ CAS sets A before the answer.
      The hit-path form: ANY access on an a=0 entry is treated as a MISS
      and walked (white-box seeded entry).
  3.  Waiter-coalescing AD command UNION (§3.7 / §3.6): the AD step's
      access class is the union of the walker's request and every
      coalesced waiter's command — a load-walk-filled entry must not
      release a store waiter when d=0.  ADUE=1: the CAS sets D under the
      union and BOTH are released; ADUE=0: the walk faults and every
      waiter receives the fault under its own key (§3.6 step 4).

Run with PYO3_MMU_INVARIANT=1: D15 single-match is asserted on every fill.
"""

import pytest

from o3.interfaces.itlb_ifc import (
    ITLB_FAULT_INSTR_PAGE_FAULT,
    ITLB_FAULT_NONE,
    ITLB_PERM_R,
    ITLB_PERM_W,
    ITLB_PERM_X,
)
from o3.mmu_cl import _TLBEntry

from .conftest import (
    CMD_ATOM_W,
    CMD_LD,
    CMD_ST,
    PTE_A,
    PTE_D,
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


def _leaf_pte_paddr(mem, root, va):
    """The leaf PTE's memory address (non-counting peek)."""
    vpn2 = (va >> 30) & 0x1FF
    vpn1 = (va >> 21) & 0x1FF
    vpn0 = (va >> 12) & 0x1FF
    t1 = ((mem.peek(root + vpn2 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    t0 = ((mem.peek(t1 + vpn1 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    return t0 + vpn0 * 8


# ---------------------------------------------------------------------------
# Row 1 — store/AMO to a D=0 page faults on the HIT path
# ---------------------------------------------------------------------------


class TestStoreToD0PageOnHitPath:
    def test_store_hit_d0_adue0_walks_and_faults(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # The load walk fills the entry (a=1, d=0).
        r1 = translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=False,
            )
        )
        assert not r1.fault.fault_valid and r1.paddr == 0x11000
        reads_after_load = mem.read_count

        # The store HITS the entry but d=0 (Q3-A): treated as a MISS —
        # the walk re-reads the PTEs and applies §3.7 (ADUE=0 ⇒ page
        # fault 15, no A/D update, no fill).
        r2 = translate_d(
            h, make_translate_req(
                tag=2, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1,
                hade_m=False,
            )
        )
        assert r2.fault.fault_valid, (
            "a store to a D=0 page must fault even on a hit-path answer"
        )
        assert r2.fault.fault_code == 15, (
            "store page fault (mcause 15), got %d" % r2.fault.fault_code
        )
        assert mem.read_count == reads_after_load + 1, (
            "the A/D-deficient hit must WALK (the leaf PTE is re-read; "
            "the warm MMUTC serves both pointer levels, §3.4), not be "
            "answered from the entry"
        )
        assert pl2.cas_attempts == 0, "ADUE=0: no CAS, the walk faults"

    def test_amo_hit_d0_adue0_walks_and_faults(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=False,
            )
        )
        r2 = translate_d(
            h, make_translate_req(
                tag=2, vaddr=va, cmd=CMD_ATOM_W, satp=satp, cur_priv=1,
                hade_m=False,
            )
        )
        assert r2.fault.fault_valid and r2.fault.fault_code == 15, (
            "AMO is a store-class command: D=0 must fault on the hit path"
        )

    def test_store_hit_d0_adue1_walks_cas_sets_d_then_hits(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=True,
            )
        )
        # Store on the d=0 hit → walk → Svadu CAS sets D (ADUE=1) →
        # the response follows the CAS (§3.7 step 4 ordering).
        r2 = translate_d(
            h, make_translate_req(
                tag=2, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1,
                hade_m=True,
            )
        )
        assert not r2.fault.fault_valid and r2.paddr == 0x11000
        assert pl2.cas_attempts == 1, "one Svadu CAS for the D shortfall"
        _paddr, _exp, new_pte, ok = pl2.cas_log[0]
        assert ok and (new_pte & PTE_D), "the CAS must set D"
        assert mem.read(_leaf_pte_paddr(mem, root, va)) & PTE_D, (
            "D must be visible in the PTE before the response"
        )
        # The filled entry now carries d=1: the NEXT store answers from
        # the hit path with no walk.
        reads_before = mem.read_count
        r3 = translate_d(
            h, make_translate_req(
                tag=3, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1,
                hade_m=True,
            )
        )
        assert not r3.fault.fault_valid and r3.l1_hit is True
        assert mem.read_count == reads_before, (
            "a d=1 entry must answer the store from the hit path"
        )


# ---------------------------------------------------------------------------
# Row 2 — access to an A=0 page faults per ADUE modes
# ---------------------------------------------------------------------------


class TestA0PagePerAdueModes:
    def test_load_a0_adue0_faults_13(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=0, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        r = translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=False,
            )
        )
        assert r.fault.fault_valid and r.fault.fault_code == 13, (
            "A=0 with ADUE=0 faults the load (13), got %d" % r.fault.fault_code
        )
        assert pl2.cas_attempts == 0

    def test_fetch_a0_adue0_faults_12(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, x=1, a=0, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        r = translate_i(
            h, make_itlb_req(
                itlb_req_txn_id=1, itlb_req_vaddr=va, itlb_req_cur_priv=1,
                itlb_req_satp=satp, itlb_req_hade_m=False,
            )
        )
        assert r.itlb_resp_fault == ITLB_FAULT_INSTR_PAGE_FAULT, (
            "A=0 with ADUE=0 faults the fetch (12)"
        )
        assert pl2.cas_attempts == 0

    def test_load_a0_adue1_cas_sets_a(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=0, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        r = translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=True,
            )
        )
        assert not r.fault.fault_valid and r.paddr == 0x11000
        _paddr, _exp, new_pte, ok = pl2.cas_log[0]
        assert ok and (new_pte & PTE_A), "the CAS must set A"
        assert mem.read(_leaf_pte_paddr(mem, root, va)) & PTE_A

    def test_hit_path_a0_entry_treated_as_miss(self):
        # White-box: a=0 entries never land via a walk (the AD step sets A
        # or faults first); a seeded a=0 entry pins the hit-path half of
        # the rule — ANY access on a=0 is treated as a MISS and walked.
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        h.dut._state_dtlb[0] = _TLBEntry(
            valid=True,
            vtag=va >> 12,
            ppn=0x11,
            size=0,
            asid=1,
            perm=ITLB_PERM_R | ITLB_PERM_W,
            a=False,
            d=True,
        )
        reads_before = mem.read_count
        r = translate_d(
            h, make_translate_req(
                tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
                hade_m=True,
            )
        )
        assert not r.fault.fault_valid and r.paddr == 0x11000
        assert mem.read_count == reads_before + 3, (
            "an a=0 hit must be treated as a MISS and walked (3 PTE reads)"
        )


# ---------------------------------------------------------------------------
# Row 3 — waiter-coalescing AD command union
# ---------------------------------------------------------------------------


def _coalesce_load_then_store(hade_m):
    """One load walk with a store waiter coalesced onto it.

    Returns (h, mem, pl2, root, va, responses-by-tag).
    """
    h, mem, pl2 = make_mmu_harness(pl2_resp_lat=3)
    root = mem.alloc_page()
    va = 0x10000
    map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
    satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

    # Walk 1 starts (the load).
    drive_d(
        h,
        make_translate_req(
            tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
            epoch=0xB, tlb_hint=0xA, hade_m=hade_m,
        ),
    )
    h.sim_tick()
    h.sim_tick()

    # The store miss with the same key attaches as a waiter (§3.6).
    drive_d(
        h,
        make_translate_req(
            tag=2, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1,
            epoch=0xD, tlb_hint=0xC, hade_m=hade_m,
        ),
    )
    for _ in range(3):
        h.sim_tick()
    assert sum(1 for w in h.dut._state_walkers if w.active) == 1, (
        "the store must coalesce onto the load's walk, not start its own"
    )
    assert len(h.dut._state_walkers[0].waiters) == 1, (
        "the store must be attached as a waiter"
    )

    got = []
    for _ in range(160):
        h.sim_tick()
        got.extend(collect_d(h))
        if len(got) >= 2:
            break
    return h, mem, pl2, root, va, {r.tag: r for r in got}


class TestWaiterCoalescingAdCommandUnion:
    def test_load_walk_store_waiter_adue1_cas_sets_d_and_releases_both(self):
        h, mem, pl2, root, va, by_tag = _coalesce_load_then_store(hade_m=True)
        assert len(by_tag) == 2, "both the load and the store waiter answer"
        assert not by_tag[1].fault.fault_valid and by_tag[1].paddr == 0x11000
        assert not by_tag[2].fault.fault_valid and by_tag[2].paddr == 0x11000
        # The AD step ran under the COMMAND UNION: the CAS set D even
        # though the walk's own request was a load (Q3-A).
        assert pl2.cas_attempts == 1, "one CAS under the union"
        _paddr, _exp, new_pte, ok = pl2.cas_log[0]
        assert ok and (new_pte & PTE_D), (
            "the union's store command must drive the D bit in the CAS"
        )
        # The released entry carries d=1: a load-walk-filled entry must
        # not release a store waiter when d=0 (the ruled invariant).
        entry = h.dut._state_dtlb[0]
        assert entry.valid and entry.d is True and entry.a is True
        # ONE walk: exactly 3 PTE reads; the waiter added none (the CAS's
        # own memory read is not a PTE read).
        assert pl2.reads_accepted == 3, (
            "coalescing must not issue a second walk (reads: %d)"
            % pl2.reads_accepted
        )

    def test_load_walk_store_waiter_adue0_split_release(self):
        # P2R (revision round 1): with ADUE=0 the union's D shortfall
        # SPLITS the release per waiter — the load requester releases
        # normally with the entry FILLED (a=1, d=0), only the store
        # waiter faults (15) under its own key.  (The v1 union fan-out
        # that over-faulted the load with 13 is SUPERSEDED.)
        h, mem, pl2, root, va, by_tag = _coalesce_load_then_store(hade_m=False)
        assert len(by_tag) == 2
        assert not by_tag[1].fault.fault_valid, (
            "P2R: the load requester releases normally (D-shortage "
            "splits), got fault code %s" % by_tag[1].fault.fault_code
        )
        assert by_tag[2].fault.fault_valid and by_tag[2].fault.fault_code == 15, (
            "the store waiter receives the fault under its own key (15), "
            "got %s" % by_tag[2].fault.fault_code
        )
        assert pl2.cas_attempts == 0, "ADUE=0: no CAS"
        # P2R: the split's load side releases with the entry filled
        # (a=1, d=0) — the leaf's own bits.
        entry = h.dut._state_dtlb[0]
        assert entry.valid, "P2R split fill: the entry is filled (a=1, d=0)"
        assert entry.a is True and entry.d is False
