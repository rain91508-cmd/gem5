"""Increment 7 tests (MMU_Test_Plan.md section 8) — MMU-T16/T17 + the
two-stage fault shapes + the Q24(a) tag-scope sweep binding.

Spec rows pinned (MMU_Block_Spec.md):

  MMU-T16 (§3.8, D12)  Walk to a level-1 PTE with the V bit clear -> a fault
      response with the SINGLE-STAGE page-fault code of the access type
      (12 fetch / 13 load / 15 store), NO translation entry filled in any
      structure, and the FAULTING LEVEL'S POINTER NEVER CACHED.  Negative
      assertion on the walk cache (not just "no entry"): the faulting
      pointer is asserted ABSENT after the walk, while the partial pointer
      fill from the level completed before the fault STANDS (§3.8 step 2).
  MMU-T17 (§3.5, D13)  A forced two-stage request (``force_virt``) -> the
      nested walk (guest tables via ``vsatp``; every guest table READ is
      itself translated through the ``hgatp`` G stage), ONE combined VA->PA
      entry tagged (ASID, VMID) with the two stages' permissions FOLDED
      (intersection); a second request for the same VA hits in ONE lookup:
      zero additional PTE reads, no second walk.  The cold walk is pinned at
      D13's ruled worst case: nine dependent table reads.
  §3.4/§3.5 nested G  The G walk is a walk in its own right with PER-STAGE
      walk-cache keying ((stage, level, prefix, ASID, VMID, global)): S/VS/G
      pointers are distinct MMUTC entries and never alias; a warm walk
      cache turns the worst case into the leaf reads only.
  §3.8 two-stage faults  VS-stage fail vs G-stage fail are told apart by
      ``fault_addr2``: 0 on a VS-stage fail, the faulting-PTE GPA >> 2 on a
      G-stage fail; ``fault_addr`` is the faulting GVA; the code is the
      two-stage guest family (0x14 fetch / 0x15 load / 0x17 store/AMO).
      No fill on fault; a faulting pointer is NEVER cached; partial pointer
      fills from levels completed before the fault STAND.
  Q24(a) (spec §2 Tag scope / §3.10 step 2, ruled 2026-11-08, BINDING)  A
      combined entry and a single-stage entry share tag scope under the
      INTERSECTION test ("some request's tag triple would match both"): a
      combined fill with the same ASID + overlapping range must evict a
      co-matchable single-stage entry and vice versa; a combined entry's
      VMID — including VMID 0 — intersects only its own; a single-stage
      entry's VMID 0 intersects every VMID; ``global`` intersects every
      ASID.
  Q26(a) (spec §3.1 step 2, ruled 2026-11-09, BINDING)  A combined
      two-stage entry matches a lookup ONLY when ``vmid == request VMID``;
      a single-stage entry carries VMID 0 and does not match on VMID at
      all.  The entry's combined/single kind (not its VMID value) selects
      the match rule.  Two combined entries of the same ASID and different
      VMIDs are different tag scope (Q24(a)) — legal cohabitants even with
      overlapping ranges — and each answers ONLY its own VMID's lookup.

The two-stage table builders (guest VS tables whose pages are G-mapped by
the hgatp G-stage tables) are test-infra mechanics per the plan; the G
stage is built with the same Sv39 PTE helpers (map_page) the single-stage
suites use, keyed on GPA.
"""

from types import SimpleNamespace

import pytest

from o3.interfaces.itlb_ifc import (
    ITLB_PERM_R,
    ITLB_PERM_W,
    ITLB_PERM_X,
)
from o3.mmu_cl import _MMUTCEntry, _TLBEntry

from .conftest import (
    CMD_LD,
    CMD_ST,
    collect_d,
    collect_i,
    drive_d,
    drive_i,
    make_itlb_req,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_pte,
    mk_satp,
    translate_d,
    translate_i,
)


# ---------------------------------------------------------------------------
# Wire-level fault codes (MMU §3.8, amended by Q25(a))
# ---------------------------------------------------------------------------

PAGE_FAULT_FETCH = 12
PAGE_FAULT_LOAD = 13
PAGE_FAULT_STORE = 15
GUEST_FAULT_FETCH = 0x14
GUEST_FAULT_LOAD = 0x15
GUEST_FAULT_STORE = 0x17


def mk_hgatp(mode=8, vmid=0, ppn=0):
    """Assemble a 64-bit hgatp (RV64: MODE[63:60], VMID[57:44], PPN[43:0]
    — the tree's own Spike ``HGATP64_VMID`` mask, 14-bit VMID)."""
    return ((mode & 0xF) << 60) | ((vmid & 0x3FFF) << 44) | (ppn & 0xFFFFFFFFFFF)


# ---------------------------------------------------------------------------
# Introspection helpers (harness convention, cf. test_mmu_fences.py)
# ---------------------------------------------------------------------------


def walkers_active(h):
    return sum(1 for w in h.dut._state_walkers if w.active)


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


def mmutc_find(h, stage, level, prefix):
    """Every valid MMUTC entry under the (stage, level, prefix) key."""
    return [
        e
        for e in mmutc_valid(h)
        if e.stage == stage and e.level == level and e.prefix == prefix
    ]


# ---------------------------------------------------------------------------
# Two-stage table builders (guest VS tables + hgatp G-stage tables)
#
# Convention: the guest's page-table PAGES live at GPA == their host PA (the
# G stage maps those GPAs identity with 4K G leaves), so a guest parent PTE's
# PPN field (a GPA) equals the child table's PA PPN and map_page builds the
# guest tables unchanged.  The guest LEAF's GPA is mapped to an arbitrary
# host PA by the G stage, so a translation that comes out right proves both
# stages really ran.
# ---------------------------------------------------------------------------


def _vpn_tables(mem, root_paddr, vaddr):
    """(t1, t0) host addresses of the intermediate tables map_page built."""
    vpn2 = (vaddr >> 30) & 0x1FF
    vpn1 = (vaddr >> 21) & 0x1FF
    t1 = ((mem.peek(root_paddr + vpn2 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    t0 = ((mem.peek(t1 + vpn1 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    return t1, t0


def build_two_stage(
    mem,
    gva,
    data_gpa=0x23000,
    data_pa=0x41000,
    vs_leaf=None,
    g_leaf=None,
    asid=1,
    vmid=5,
):
    """Build guest VS tables for ``gva -> data_gpa`` and G tables mapping
    every guest table page identity plus ``data_gpa -> data_pa``.

    Returns a SimpleNamespace with the roots/regs and the request helpers.
    ``vs_leaf`` / ``g_leaf`` are PTE flag dicts for the two leaves.
    """
    vs_leaf = dict(r=1, w=1, a=1, d=1) if vs_leaf is None else dict(vs_leaf)
    g_leaf = dict(r=1, w=1, a=1, d=1) if g_leaf is None else dict(g_leaf)

    vs_root = mem.alloc_page()
    map_page(mem, vs_root, gva, leaf_ppn=data_gpa >> 12, level=0, **vs_leaf)
    vs_t1, vs_t0 = _vpn_tables(mem, vs_root, gva)

    # G stage: 4K leaves, identity for the guest table pages, data page to
    # data_pa.  (map_page reuses the G intermediate tables across calls.)
    g_root = mem.alloc_page()
    for gpa, pa in (
        (vs_root, vs_root),
        (vs_t1, vs_t1),
        (vs_t0, vs_t0),
        (data_gpa, data_pa),
    ):
        map_page(mem, g_root, gpa, leaf_ppn=pa >> 12, level=0, **g_leaf)
    g_t1, g_t0 = _vpn_tables(mem, g_root, data_gpa)

    return SimpleNamespace(
        mem=mem,
        gva=gva,
        data_gpa=data_gpa,
        data_pa=data_pa,
        vs_root=vs_root,
        vs_t1=vs_t1,
        vs_t0=vs_t0,
        g_root=g_root,
        g_t1=g_t1,
        g_t0=g_t0,
        asid=asid,
        vmid=vmid,
        vsatp=mk_satp(mode=8, asid=asid, ppn=vs_root >> 12),
        hgatp=mk_hgatp(mode=8, vmid=vmid, ppn=g_root >> 12),
    )


def two_stage_req(t, **kwargs):
    defaults = dict(
        vaddr=t.gva,
        cmd=CMD_LD,
        cur_priv=1,
        force_virt=True,
        vsatp=t.vsatp,
        hgatp=t.hgatp,
        satp=0,
        hade_m=True,
        hade_h=True,
    )
    defaults.update(kwargs)
    return make_translate_req(**defaults)


# ---------------------------------------------------------------------------
# MMU-T16 — V clear at level 1: fault, no fill, faulting pointer not cached
# ---------------------------------------------------------------------------


def _build_v_clear_level1(mem, va, leaf_ppn=0x41):
    """Sv39 tables where the level-1 PTE (the would-be 2M leaf) has V clear.

    The root PTE is a VALID non-leaf pointer (so the walk completes level 2
    and its pointer fill must STAND), and the level-1 PTE is invalid.
    """
    root = mem.alloc_page()
    t1 = mem.alloc_page()
    vpn2 = (va >> 30) & 0x1FF
    vpn1 = (va >> 21) & 0x1FF
    mem.write(root + vpn2 * 8, mk_pte(t1 >> 12))  # valid non-leaf
    mem.write(t1 + vpn1 * 8, mk_pte(leaf_ppn, v=0, r=1, w=1))  # V CLEAR
    return root, t1


class TestT16FaultingPointerNotCached:
    def test_load_v_clear_level1_code13_no_fill_partial_pointer_stands(self):
        h, mem, pl2 = make_mmu_harness()
        va = 0x40001000
        root, t1 = _build_v_clear_level1(mem, va)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        r = translate_d(
            h, make_translate_req(tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1)
        )

        # Fault response with the single-stage LOAD code (T16).
        assert r.fault.fault_valid
        assert r.fault.fault_code == PAGE_FAULT_LOAD, (
            "T16: load walk's page fault is mcause 13, got %d"
            % r.fault.fault_code
        )
        assert r.fault.fault_addr == va

        # No translation entry filled in ANY structure (T16 / §3.8 step 2).
        assert not dtlb_valid(h), "T16: no fill in the DTLB"
        assert not itlb_valid(h), "T16: no fill in the ITLB"
        assert not l2_valid_rows(h), "T16: no fill in the L2 TLB"

        # Partial pointer fills STAND (§3.8 step 2): the level-2 pointer the
        # walk read successfully before the fault is still cached.
        root_ptr = mmutc_find(h, 0, 2, va >> 30)
        assert len(root_ptr) == 1, (
            "the partial root-pointer fill from the level completed before "
            "the fault must stand (§3.8 step 2)"
        )
        assert root_ptr[0].next_ppn == t1 >> 12

        # NEGATIVE ASSERTION (exit gate, mandatory): the faulting level's
        # pointer is asserted ABSENT from the walk cache after the walk —
        # explicit absence, not merely "no assertion about an entry".
        assert h.dut._mmutc_lookup(0, 1, va >> 21, 1) == -1, (
            "T16 exit gate: the faulting level's pointer must be absent "
            "from the walk cache (never cached, §3.8 step 2)"
        )
        assert mmutc_find(h, 0, 1, va >> 21) == [], (
            "T16 exit gate: no MMUTC entry may cover the faulting level"
        )

    def test_store_v_clear_level1_code15(self):
        h, mem, pl2 = make_mmu_harness()
        va = 0x40002000
        root, t1 = _build_v_clear_level1(mem, va)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        r = translate_d(
            h, make_translate_req(tag=2, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1)
        )
        assert r.fault.fault_valid
        assert r.fault.fault_code == PAGE_FAULT_STORE, (
            "T16: store walk's page fault is mcause 15 by access type "
            "(Q25(a) family), got %d" % r.fault.fault_code
        )
        assert r.fault.fault_addr == va
        assert not dtlb_valid(h) and not l2_valid_rows(h)
        assert h.dut._mmutc_lookup(0, 1, va >> 21, 1) == -1

    def test_fetch_v_clear_level1_code12(self):
        h, mem, pl2 = make_mmu_harness()
        va = 0x40003000
        root, t1 = _build_v_clear_level1(mem, va)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        resp = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=3, itlb_req_vaddr=va,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        assert resp.itlb_resp_fault == PAGE_FAULT_FETCH, (
            "T16: fetch walk's page fault is mcause 12, got %d"
            % resp.itlb_resp_fault
        )
        assert resp.itlb_resp_fault_addr == va
        assert not itlb_valid(h) and not l2_valid_rows(h)
        assert h.dut._mmutc_lookup(0, 1, va >> 21, 1) == -1


# ---------------------------------------------------------------------------
# MMU-T17 — forced two-stage: one combined entry, folded perms, one-lookup hit
# ---------------------------------------------------------------------------


class TestT17TwoStageCombinedEntry:
    def test_forced_two_stage_one_combined_entry_second_hit_one_lookup(self):
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, gva=0x1234)

        r = translate_d(h, two_stage_req(t, tag=1))

        # The nested walk produced the true host PA (both stages ran).
        assert r.fault.fault_code == 0
        assert r.paddr == t.data_pa | (t.gva & 0xFFF), (
            "T17: combined GVA->PA translation, got %#x" % r.paddr
        )
        assert r.l1_hit is False  # it was a walk

        # D13's ruled worst case: nine dependent table reads (cold walk
        # cache; per-stage keying, 4K G pages over one 2M GPA region).
        assert mem.read_count == 9, (
            "T17/D13: the cold two-stage walk is nine dependent table "
            "reads, got %d" % mem.read_count
        )

        # ONE combined VA->PA entry, tagged (ASID, VMID), permissions FOLDED
        # (intersection of the two stages' leaves: R|W & R|W).
        entries = dtlb_valid(h)
        assert len(entries) == 1, "T17: exactly one combined entry filled"
        e = entries[0]
        assert e.asid == t.asid and e.vmid == t.vmid, (
            "T17: the combined entry is tagged (ASID %d, VMID %d), got "
            "(%d, %d)" % (t.asid, t.vmid, e.asid, e.vmid)
        )
        assert e.perm == (ITLB_PERM_R | ITLB_PERM_W), (
            "T17: permissions folded as the intersection of both stages"
        )
        assert e.vtag == (t.gva >> 12) and e.ppn == ((t.data_pa | (t.gva & 0xFFF)) >> 12)

        # Second request for the same VA: ONE lookup hit, zero additional
        # PTE reads, no walk (T17 exit observable).
        reads_before = mem.read_count
        r2 = translate_d(h, two_stage_req(t, tag=2))
        assert r2.l1_hit is True, (
            "T17: the second request must hit the combined entry in one "
            "lookup"
        )
        assert r2.paddr == t.data_pa | (t.gva & 0xFFF)
        assert mem.read_count == reads_before, (
            "T17: one-lookup hit — zero additional PTE reads"
        )
        assert pl2.reads_accepted == 9, (
            "T17: no second walk may issue any PTE read"
        )
        assert walkers_active(h) == 0, "T17: no second walk started"

    def test_permissions_folded_intersection_store_faults_guest_code(self):
        # VS leaf read-only (R), G leaf R|W -> folded = R.  A store HITS the
        # combined entry and faults with the two-stage guest store code
        # (0x17): the hit-time permission check runs against the FOLDED perm.
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, gva=0x2234, data_gpa=0x25000, data_pa=0x43000,
                            vs_leaf=dict(r=1, w=0, a=1, d=1))

        r = translate_d(h, two_stage_req(t, tag=1))
        assert r.fault.fault_code == 0
        e = dtlb_valid(h)[0]
        assert e.perm == ITLB_PERM_R, (
            "permissions folded: R & (R|W) == R, got %#x" % e.perm
        )

        rs = translate_d(h, two_stage_req(t, tag=2, cmd=CMD_ST))
        assert rs.fault.fault_valid
        assert rs.fault.fault_code == GUEST_FAULT_STORE, (
            "a two-stage permission fault carries the guest store code "
            "0x17, got %d" % rs.fault.fault_code
        )
        assert rs.fault.fault_addr == t.gva


# ---------------------------------------------------------------------------
# §3.5 nested G — per-stage walk-cache keying ((G, level, prefix) vs VS/S)
# ---------------------------------------------------------------------------


class TestNestedGWalkPerStageKeying:
    def test_g_stage_mmutc_keying_distinct_entries_and_warm_leaf_only(self):
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, gva=0x1234)

        r = translate_d(h, two_stage_req(t, tag=1))
        assert r.fault.fault_code == 0 and r.paddr == t.data_pa | (t.gva & 0xFFF)

        # Per-stage walk-cache keying (§3.4 step 2): G pointers and VS
        # pointers with the SAME (level, prefix) are DISTINCT entries and
        # never alias; S/VS/G are three separate key spaces.
        g_root_ptr = mmutc_find(h, 2, 2, t.data_gpa >> 30)
        g_l1_ptr = mmutc_find(h, 2, 1, t.data_gpa >> 21)
        vs_root_ptr = mmutc_find(h, 1, 2, t.gva >> 30)
        vs_l1_ptr = mmutc_find(h, 1, 1, t.gva >> 21)
        assert len(g_root_ptr) == 1 and len(g_l1_ptr) == 1, (
            "the G walk caches its pointers as G-stage MMUTC entries"
        )
        assert len(vs_root_ptr) == 1 and len(vs_l1_ptr) == 1, (
            "the VS walk caches its pointers as VS-stage MMUTC entries"
        )
        # Same (level=1, prefix=0) key material — but distinct entries:
        assert g_l1_ptr[0] is not vs_l1_ptr[0], "S/VS/G never alias"
        assert g_l1_ptr[0].vmid == t.vmid and vs_l1_ptr[0].asid == t.asid
        assert vs_l1_ptr[0].vmid == t.vmid  # a VS pointer is (ASID, VMID)
        # No single-stage pointer was created by this walk.
        assert [e for e in mmutc_valid(h) if e.stage == 0] == []

        # Second forced two-stage walk (neighbouring GVA, same guest tables,
        # fresh data GPA): a WARM walk cache turns the worst case into the
        # leaf reads only — one VS leaf read + one G leaf read (the VS
        # pointers hit in the MMUTC, the guest-table GPAs hit the G-stage
        # L2 leaves, and the fresh data GPA's G translation resumes from the
        # cached G pointers: 1 read, not 3).
        map_page(mem, t.vs_root, 0x2000, leaf_ppn=0x24, level=0, r=1, w=1, a=1, d=1)
        map_page(mem, t.g_root, 0x24000, leaf_ppn=0x42, level=0, r=1, w=1, a=1, d=1)
        reads_before = mem.read_count
        r2 = translate_d(h, two_stage_req(t, tag=2, vaddr=0x2000))
        assert r2.fault.fault_code == 0
        assert r2.paddr == 0x42000
        assert mem.read_count == reads_before + 2, (
            "warm walk cache: the second two-stage walk costs the leaf "
            "reads only (VS leaf + G leaf), got +%d"
            % (mem.read_count - reads_before)
        )
        # The reads landed where the keying says they must: walk 1 reads
        # the VS leaf once (guest t0 page) + ONE G leaf per G-translated
        # GPA (G t0 page: 3 guest-table reads + the leaf GPA = 4); walk 2's
        # warm cache leaves exactly one VS leaf + one G leaf (2 + 5).
        vs_reads = [a for a, _ in pl2.reads_log if t.vs_t0 <= a < t.vs_t0 + 0x1000]
        g_reads = [a for a, _ in pl2.reads_log if t.g_t0 <= a < t.g_t0 + 0x1000]
        assert len(vs_reads) == 2 and len(g_reads) == 5, (
            "walk 1: one VS leaf read + one G leaf per G-translated GPA "
            "(4); walk 2: one VS leaf + one G leaf (got vs=%d g=%d)"
            % (len(vs_reads), len(g_reads))
        )


# ---------------------------------------------------------------------------
# §3.8 two-stage fault shapes: fault_addr2 tells VS-stage from G-stage fails
# ---------------------------------------------------------------------------


class TestTwoStageFaultShapes:
    def test_vs_stage_fail_guest_code_addr2_zero(self):
        h, mem, pl2 = make_mmu_harness()
        gva = 0x1234
        vs_root = mem.alloc_page()
        vs_t1 = mem.alloc_page()
        vpn2 = (gva >> 30) & 0x1FF
        vpn1 = (gva >> 21) & 0x1FF
        # Guest root pointer valid; the level-1 guest PTE has V CLEAR.
        mem.write(vs_root + vpn2 * 8, mk_pte(vs_t1 >> 12))
        mem.write(vs_t1 + vpn1 * 8, mk_pte(0x23, v=0, r=1, w=1))
        # The G stage maps the two guest table pages identity (4K leaves).
        g_root = mem.alloc_page()
        for gpa in (vs_root, vs_t1):
            map_page(mem, g_root, gpa, leaf_ppn=gpa >> 12, level=0,
                     r=1, w=1, a=1, d=1)
        vsatp = mk_satp(mode=8, asid=1, ppn=vs_root >> 12)
        hgatp = mk_hgatp(mode=8, vmid=5, ppn=g_root >> 12)

        r = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=gva, cmd=CMD_LD, cur_priv=1, force_virt=True,
                vsatp=vsatp, hgatp=hgatp, satp=0, hade_m=True, hade_h=True,
            ),
        )
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_LOAD, (
            "a two-stage page fault carries the guest load code 0x15, got "
            "%d" % r.fault.fault_code
        )
        assert r.fault.fault_addr == gva, "fault_addr is the faulting GVA"
        assert r.fault.fault_addr2 == 0, (
            "VS-stage fail: fault_addr2 is 0 (§3.8 step 1)"
        )

        # No TRANSLATION entry (the faulting leaf fills nothing, §3.8 step
        # 2): no L1 entry and no combined/single-stage L2 row.  The nested
        # G sub-walks COMPLETED before the fault — their G-stage GPA->PA
        # leaves stand exactly like the partial pointer fills do ("they are
        # valid ... read successfully", §3.8 step 2; the G walk is a walk
        # in its own right, §3.5).
        assert not dtlb_valid(h) and not itlb_valid(h)
        non_g_rows = [
            (si, w)
            for si, w in l2_valid_rows(h)
            if h.dut._state_l2_kind[si][w] != 2
        ]
        assert not non_g_rows, (
            "the faulting leaf fills no translation entry in the L2"
        )
        # The faulting VS pointer is absent while the completed levels'
        # pointer fills stand (§3.8 step 2).
        assert h.dut._mmutc_lookup(1, 1, gva >> 21, 1, 5) == -1, (
            "the faulting VS-stage pointer is never cached"
        )
        assert mmutc_find(h, 1, 2, gva >> 30), "the VS root pointer fill stands"
        assert mmutc_find(h, 2, 2, vs_root >> 30), "the G pointer fills stand"

    def test_g_stage_fail_addr2_faulting_pte_gpa_shifted(self):
        h, mem, pl2 = make_mmu_harness()
        gva = 0x1234
        vs_root = mem.alloc_page()
        map_page(mem, vs_root, gva, leaf_ppn=0x23, level=0, r=1, w=1, a=1, d=1)
        # G stage: the root pointer is valid, the level-1 G PTE has V CLEAR:
        # the G translation of the guest root PTE's GPA faults at level 1.
        g_root = mem.alloc_page()
        g_t1 = mem.alloc_page()
        mem.write(g_root + 0 * 8, mk_pte(g_t1 >> 12))  # valid G root pointer
        mem.write(g_t1 + 0 * 8, mk_pte(0x41, v=0, r=1, w=1))  # V CLEAR
        vsatp = mk_satp(mode=8, asid=1, ppn=vs_root >> 12)
        hgatp = mk_hgatp(mode=8, vmid=5, ppn=g_root >> 12)

        # The faulting-PTE GPA is the guest root PTE's GPA (the implicit
        # access whose G translation failed).
        faulting_pte_gpa = vs_root + ((gva >> 30) & 0x1FF) * 8

        r = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=gva, cmd=CMD_LD, cur_priv=1, force_virt=True,
                vsatp=vsatp, hgatp=hgatp, satp=0, hade_m=True, hade_h=True,
            ),
        )
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_LOAD, (
            "a G-stage fail is still a two-stage guest fault, got %d"
            % r.fault.fault_code
        )
        assert r.fault.fault_addr == gva
        assert r.fault.fault_addr2 == faulting_pte_gpa >> 2, (
            "G-stage fail: fault_addr2 = faulting-PTE GPA >> 2 (got %#x, "
            "want %#x)" % (r.fault.fault_addr2, faulting_pte_gpa >> 2)
        )

        # No fill anywhere; the faulting G pointer is ABSENT while the G
        # root pointer fill from the completed level stands (§3.8 step 2).
        assert not dtlb_valid(h) and not l2_valid_rows(h)
        assert h.dut._mmutc_lookup(2, 1, 0, 0, 5) == -1, (
            "the faulting G-stage pointer is never cached"
        )
        assert mmutc_find(h, 2, 2, 0), "the completed G root pointer fill stands"

    def test_two_stage_store_fault_code_is_guest_store(self):
        # The guest-code family maps by access type: 0x17 for a store/AMO.
        h, mem, pl2 = make_mmu_harness()
        gva = 0x3234
        vs_root = mem.alloc_page()
        vs_t1 = mem.alloc_page()
        vpn2 = (gva >> 30) & 0x1FF
        vpn1 = (gva >> 21) & 0x1FF
        mem.write(vs_root + vpn2 * 8, mk_pte(vs_t1 >> 12))
        mem.write(vs_t1 + vpn1 * 8, mk_pte(0x23, v=0, r=1, w=1))
        g_root = mem.alloc_page()
        for gpa in (vs_root, vs_t1):
            map_page(mem, g_root, gpa, leaf_ppn=gpa >> 12, level=0,
                     r=1, w=1, a=1, d=1)
        vsatp = mk_satp(mode=8, asid=1, ppn=vs_root >> 12)
        hgatp = mk_hgatp(mode=8, vmid=5, ppn=g_root >> 12)

        r = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=gva, cmd=CMD_ST, cur_priv=1, force_virt=True,
                vsatp=vsatp, hgatp=hgatp, satp=0, hade_m=True, hade_h=True,
            ),
        )
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_STORE, (
            "two-stage store page fault is mcause 0x17, got %d"
            % r.fault.fault_code
        )


# ---------------------------------------------------------------------------
# Q24(a) binding — the overlap sweep runs the INTERSECTION tag-scope rule
# ---------------------------------------------------------------------------


def _seed_dtlb(h, idx, **kwargs):
    # A real filled entry carries the leaf's A/D bits (Q3-A); the fixture
    # default represents an A/D-satisfied fill so the §3.1 step-4 A/D rule
    # does not divert seeded fixtures into walks.
    kwargs.setdefault("a", True)
    kwargs.setdefault("d", True)
    h.dut._state_dtlb[idx] = _TLBEntry(valid=True, **kwargs)


class TestQ24TagScopeIntersectionSweep:
    REGION = 0x40000000

    def test_combined_fill_evicts_comatchable_single_stage(self):
        # Q24(a): a single-stage entry's VMID 0 intersects every VMID, so a
        # combined fill (same ASID, overlapping range) MUST name the
        # single-stage entry as its overlap victim.
        h, mem, pl2 = make_mmu_harness()
        _seed_dtlb(h, 0, vtag=self.REGION >> 12, ppn=0x71, size=1, asid=1)
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 1,
            vmid=5, combined=True,
        )
        assert len(plan["overlaps"]) == 1, (
            "Q24(a): a combined fill must evict the co-matchable "
            "single-stage entry"
        )

    def test_single_fill_evicts_comatchable_combined(self):
        # ... and vice versa.
        h, mem, pl2 = make_mmu_harness()
        _seed_dtlb(
            h, 0, vtag=self.REGION >> 12, ppn=0x71, size=1, asid=1,
            vmid=5, combined=True,
        )
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 1,
        )
        assert len(plan["overlaps"]) == 1, (
            "Q24(a): a single-stage fill must evict the co-matchable "
            "combined entry"
        )

    def test_combined_vmid_intersects_only_its_own(self):
        # Q24(a): a combined entry's VMID — including VMID 0 — intersects
        # only its own; combined VMID 7 is NOT a victim of a VMID 5 fill.
        h, mem, pl2 = make_mmu_harness()
        _seed_dtlb(
            h, 0, vtag=self.REGION >> 12, ppn=0x71, size=1, asid=1,
            vmid=7, combined=True,
        )
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 1,
            vmid=5, combined=True,
        )
        assert len(plan["overlaps"]) == 0, (
            "Q24(a): a combined entry's VMID intersects only its own"
        )

        # A combined VMID-0 entry (legal hgatp value) is still COMBINED: it
        # intersects only combined VMID 0, not a VMID-5 fill.
        h2, mem2, pl22 = make_mmu_harness()
        _seed_dtlb(
            h2, 0, vtag=self.REGION >> 12, ppn=0x71, size=1, asid=1,
            vmid=0, combined=True,
        )
        plan = h2.dut._plan_l1_fill(
            h2.dut._state_dtlb, h2.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 1,
            vmid=5, combined=True,
        )
        assert len(plan["overlaps"]) == 0, (
            "Q24(a): VMID 0 does not make a combined entry single-stage"
        )
        # ... but it DOES intersect a single-stage fill (whose VMID 0
        # intersects every VMID).
        plan2 = h2.dut._plan_l1_fill(
            h2.dut._state_dtlb, h2.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 1,
        )
        assert len(plan2["overlaps"]) == 1, (
            "Q24(a): a single-stage fill is co-matchable with a combined "
            "VMID-0 entry"
        )

    def test_global_intersects_every_asid(self):
        h, mem, pl2 = make_mmu_harness()
        _seed_dtlb(h, 0, vtag=self.REGION >> 12, ppn=0x71, size=1, asid=9,
                   global_=True)
        plan = h.dut._plan_l1_fill(
            h.dut._state_dtlb, h.dut._cfg_dtlb_size,
            self.REGION + 0x4000, 0, 2,
            vmid=5, combined=True,
        )
        assert len(plan["overlaps"]) == 1, (
            "Q24(a): global intersects every ASID"
        )


# ---------------------------------------------------------------------------
# Q26(a) binding — combined-entry lookups match STRICTLY on VMID (§3.1 step 2)
# ---------------------------------------------------------------------------


def _seed_l2(h, si, way, vtag, ppn, size, asid, vmid):
    """Plant one combined VA->PA L2 row (kind 1) directly — the same
    direct test-setup convention as _seed_dtlb above."""
    h.dut._state_l2_valid[si][way] = 1
    h.dut._state_l2_kind[si][way] = 1
    h.dut._state_l2_base[si][way] = vtag
    h.dut._state_l2_size[si][way] = size
    h.dut._state_l2_ppn[si][way] = ppn
    h.dut._state_l2_perm[si][way] = ITLB_PERM_R
    h.dut._state_l2_a[si][way] = True  # AD-satisfied fill (Q3-A fixture)
    h.dut._state_l2_d[si][way] = True
    h.dut._state_l2_user[si][way] = False
    h.dut._state_l2_pbmt[si][way] = 0
    h.dut._state_l2_asid[si][way] = asid
    h.dut._state_l2_global[si][way] = False
    h.dut._state_l2_vmid[si][way] = vmid


class TestQ26CombinedVmidStrictMatch:
    """Q26(a) (spec §3.1 step 2, ruled 2026-11-09, BINDING): a combined
    two-stage entry matches ONLY when ``vmid == request VMID``; a
    single-stage entry carries VMID 0 and matches on VMID not at all.

    Two combined entries with the SAME ASID and DIFFERENT VMIDs are
    different tag scope (Q24(a): a combined entry's VMID intersects only
    its own) — legal cohabitants even with overlapping VA ranges — and
    each must answer ONLY its own VMID's lookup.  Run with
    PYO3_MMU_INVARIANT=1: single-match per lookup is asserted (D15)."""

    BASE = 0x40000000

    def _vmid_req(self, tag, va, vmid, satp):
        # The lookup is UNDER a VMID (the request's hgatp VMID field, §2.8)
        # — the request carries VMID X; the regime stays single-stage, so a
        # miss faults against the satp tables and fills nothing.
        return make_translate_req(
            tag=tag, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1,
            hgatp=mk_hgatp(mode=8, vmid=vmid),
        )

    def test_q26_vmid_strict_match_each_combined_entry_answers_own_vmid(self):
        h, mem, pl2 = make_mmu_harness()
        va_in = self.BASE + 0x1000  # inside BOTH entries' ranges
        va_out = self.BASE + 0x2000  # inside the 2M entry's range only
        # Same ASID (1), different VMIDs (5 / 7), OVERLAPPING ranges: a 4K
        # combined entry (vmid=5) inside a 2M combined entry (vmid=7).
        _seed_dtlb(h, 0, vtag=va_in >> 12, ppn=0x71, size=0, asid=1,
                   vmid=5, combined=True, perm=ITLB_PERM_R)
        _seed_dtlb(h, 1, vtag=self.BASE >> 12, ppn=0x800, size=1, asid=1,
                   vmid=7, combined=True, perm=ITLB_PERM_R)
        assert len(dtlb_valid(h)) == 2, (
            "Q24(a): different-VMID combined entries legally coexist"
        )
        # satp root PPN 0: the root PTE reads as invalid, so a MISSED
        # lookup faults without filling anything (no overlap eviction of
        # the cohabitants).
        satp = mk_satp(mode=8, asid=1, ppn=0)

        # Lookup under VMID 5: the VMID-5 entry answers (l1_hit=True), the
        # VMID-7 entry MISSES it (single-match per lookup, D15).
        r5 = translate_d(h, self._vmid_req(1, va_in, 5, satp))
        assert r5.l1_hit is True and r5.paddr == 0x71000, (
            "Q26(a): the VMID-5 lookup must be answered by the VMID-5 "
            "entry (l1_hit=True, its ppn), got l1_hit=%r paddr=%#x"
            % (r5.l1_hit, r5.paddr)
        )

        # ... and symmetrically under VMID 7.
        r7 = translate_d(h, self._vmid_req(2, va_in, 7, satp))
        assert r7.l1_hit is True and r7.paddr == 0x801000, (
            "Q26(a): the VMID-7 lookup must be answered by the VMID-7 "
            "entry (l1_hit=True, its ppn), got l1_hit=%r paddr=%#x"
            % (r7.l1_hit, r7.paddr)
        )

        # Miss for the other: a VA only the VMID-7 entry covers must MISS
        # under VMID 5 — the covering VMID-7 entry may not answer it.
        r5b = translate_d(h, self._vmid_req(3, va_out, 5, satp))
        assert r5b.l1_hit is False, (
            "Q26(a): the VMID-7 entry must MISS the VMID-5 lookup — it "
            "matches only its own VMID"
        )

        # The VMID-7 entry still answers its own VMID's lookup for that VA.
        r7b = translate_d(h, self._vmid_req(4, va_out, 7, satp))
        assert r7b.l1_hit is True and r7b.paddr == 0x802000, (
            "Q26(a): the VMID-7 entry answers its own VMID's lookup, got "
            "l1_hit=%r paddr=%#x" % (r7b.l1_hit, r7b.paddr)
        )
        # Both entries coexist throughout (the faulting probe filled
        # nothing; Q24(a) different scope forbids no coexistence here).
        assert len(dtlb_valid(h)) == 2, (
            "the two combined entries must coexist (Q24(a) different scope)"
        )

    def test_q26_vmid_strict_match_l2_rows_answer_own_vmid(self):
        # The same strict rule at the shared L2 (§3.3 step 1 restates §3.1
        # for the L2): two combined rows, same ASID, different VMIDs,
        # overlapping ranges — each answers ONLY its own VMID's lookup,
        # with zero PTE reads (the L2 answered; no walk ran).
        h, mem, pl2 = make_mmu_harness()
        va_in = self.BASE + 0x1000
        si = (va_in >> 21) & (h.dut._cfg_l2_sets - 1)
        _seed_l2(h, si, 0, vtag=va_in >> 12, ppn=0x71, size=0, asid=1,
                 vmid=5)
        _seed_l2(h, si, 1, vtag=self.BASE >> 12, ppn=0x800, size=1, asid=1,
                 vmid=7)
        satp = mk_satp(mode=8, asid=1, ppn=0)

        r5 = translate_d(h, self._vmid_req(1, va_in, 5, satp))
        assert r5.l1_hit is False and r5.paddr == 0x71000, (
            "Q26(a): the VMID-5 L2 row must answer the VMID-5 lookup, got "
            "l1_hit=%r paddr=%#x" % (r5.l1_hit, r5.paddr)
        )
        assert mem.read_count == 0, "the L2 answered — no walk ran"

        r7 = translate_d(h, self._vmid_req(2, va_in, 7, satp))
        assert r7.l1_hit is False and r7.paddr == 0x801000, (
            "Q26(a): the VMID-7 L2 row must answer the VMID-7 lookup (the "
            "VMID-5 row misses it), got l1_hit=%r paddr=%#x"
            % (r7.l1_hit, r7.paddr)
        )
        assert mem.read_count == 0, "the L2 answered — no walk ran"
        # The refilled L1 entries (one per VMID) coexist (Q24(a)).
        assert len(dtlb_valid(h)) == 2, (
            "the two refilled combined entries must coexist (Q24(a) "
            "different scope), one per VMID"
        )
