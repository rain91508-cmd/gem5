"""Q30(a)/Q31(b) fault-descriptor pins (MMU_Block_Spec.md §3.7 step 2,
§3.8 step 1, §1.4; ADR 0057 §4 rows ruled 2026-11-10).

Q30(a) — walk-time G-W check + tinst taxonomy
  On a two-stage walk the Svadu A/D write-back is an implicit STORE to the
  VS page table and is permission-checked as one (§3.7 step 2): before the
  CAS the walker checks G-stage WRITE permission for the VS-page-table GPA
  the PTE fetch was translated through.  Denial = walk fault (no fill,
  §3.8 step 2) with the GUEST CODE OF THE ORIGINAL ACCESS (0x14/0x15/0x17),
  fault_addr = GVA, fault_addr2 = the AD-target VS-PTE GPA >> 2, and
  fault_inst = 0x3020.  The symmetric implicit PTE-fetch G denial takes the
  same shape with fault_inst = 0x3000.

  The fault_inst taxonomy (§3.8 step 1): 0x3000 when the G-stage fail was
  on an implicit VS-page-table PTE fetch (load), 0x3020 when on the Svadu
  A/D write-back (store) — fixed pseudoinstructions derived from the
  IMPLICIT-ACCESS DIRECTION (never the request cmd: a store whose PTE
  fetch G-faults must report 0x3000, a load whose A write-back G-faults
  must report 0x3020) — and 0 on VS-stage fails, final-access G fails,
  single-stage faults, and hit-time faults (Spike 0/0 for addr2+inst).

Q31(b) — itlb_resp carries the full FaultInfo descriptor (census extended)
  An I-side fault response carries the full descriptor (fault_code /
  fault_addr / fault_addr2 / fault_inst) pinned at the itlb_resp boundary
  (§1.4): an I-side two-stage fault can attribute its stage exactly as the
  D-side does.
"""

from types import SimpleNamespace

from o3.interfaces.itlb_ifc import (
    ITLB_PERM_R,
    ITLB_PERM_W,
    ITLB_PERM_X,
)
from o3.mmu_cl import _TLBEntry

from .conftest import (
    CMD_LD,
    CMD_ST,
    make_itlb_req,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_pte,
    mk_satp,
    translate_d,
    translate_i,
)


PAGE_FAULT_FETCH = 12
GUEST_FAULT_FETCH = 0x14
GUEST_FAULT_LOAD = 0x15
GUEST_FAULT_STORE = 0x17

# §3.8 step 1 fixed pseudoinstructions for implicit VS-page-table accesses.
TINST_PTE_FETCH = 0x3000
TINST_AD_WRITEBACK = 0x3020


def mk_hgatp(mode=8, vmid=0, ppn=0):
    return ((mode & 0xF) << 60) | ((vmid & 0x3FFF) << 44) | (ppn & 0xFFFFFFFFFFF)


def dtlb_valid(h):
    return [e for e in h.dut._state_dtlb if e.valid]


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
    """Guest VS tables for ``gva -> data_gpa`` + G tables mapping every
    guest table page identity and ``data_gpa -> data_pa`` (4K G leaves).
    Mirrors test_mmu_faults_twostage.build_two_stage."""
    vs_leaf = dict(r=1, w=1, a=1, d=1) if vs_leaf is None else dict(vs_leaf)
    g_leaf = dict(r=1, w=1, a=1, d=1) if g_leaf is None else dict(g_leaf)

    vs_root = mem.alloc_page()
    map_page(mem, vs_root, gva, leaf_ppn=data_gpa >> 12, level=0, **vs_leaf)
    vpn2 = (gva >> 30) & 0x1FF
    vpn1 = (gva >> 21) & 0x1FF
    vpn0 = (gva >> 12) & 0x1FF
    vs_t1 = ((mem.peek(vs_root + vpn2 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    vs_t0 = ((mem.peek(vs_t1 + vpn1 * 8) >> 10) & 0xFFFFFFFFFFF) << 12

    g_root = mem.alloc_page()
    for gpa, pa in (
        (vs_root, vs_root),
        (vs_t1, vs_t1),
        (vs_t0, vs_t0),
        (data_gpa, data_pa),
    ):
        map_page(mem, g_root, gpa, leaf_ppn=pa >> 12, level=0, **g_leaf)

    return SimpleNamespace(
        mem=mem,
        gva=gva,
        data_gpa=data_gpa,
        data_pa=data_pa,
        vs_root=vs_root,
        vs_t1=vs_t1,
        vs_t0=vs_t0,
        g_root=g_root,
        vpn2=vpn2,
        vpn1=vpn1,
        vpn0=vpn0,
        vs_pte_gpa=vs_t0 + vpn0 * 8,  # the LEAF VS PTE (AD target) GPA
        root_pte_gpa=vs_root + vpn2 * 8,  # the first PTE fetch GPA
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


def remap_g_page(t, gpa, **flags):
    """Rewrite the G-stage leaf mapping one GPA page (intermediate G tables
    are reused, so this overwrites just that leaf slot)."""
    map_page(
        t.mem, t.g_root, gpa, leaf_ppn=gpa >> 12, level=0, **flags
    )


# ---------------------------------------------------------------------------
# Q30(a) — the AD write-back G-W denial (walk fault, inst 0x3020)
# ---------------------------------------------------------------------------


class TestQ30AdWritebackGStoreDenial:
    def test_store_walk_g_denies_writeback_guest_store_addr2_inst3020(self):
        # Svadu: VS leaf A/D clear -> the walker would CAS the VS PTE, an
        # implicit STORE to the VS page table.  The G mapping of that
        # table page grants R but not W -> the implicit G-store is denied:
        # walk fault with the guest code of the ORIGINAL access (0x17),
        # fault_addr2 = AD-target VS-PTE GPA >> 2, fault_inst = 0x3020.
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(
            mem, 0x1234,
            vs_leaf=dict(r=1, w=1, a=0, d=0),   # A/D clear -> write-back
            g_leaf=dict(r=1, w=0, a=1, d=1),    # G grants R, denies W
        )
        r = translate_d(h, two_stage_req(t, cmd=CMD_ST))
        assert r.fault.fault_valid, (
            "the denied AD write-back must fault (walk fault, no fill)"
        )
        assert r.fault.fault_code == GUEST_FAULT_STORE, (
            "denial carries the guest code of the ORIGINAL access (0x17), "
            "got %#x" % r.fault.fault_code
        )
        assert r.fault.fault_addr == t.gva, "fault_addr is the faulting GVA"
        assert r.fault.fault_addr2 == t.vs_pte_gpa >> 2, (
            "fault_addr2 = AD-target VS-PTE GPA >> 2 (got %#x, want %#x)"
            % (r.fault.fault_addr2, t.vs_pte_gpa >> 2)
        )
        assert r.fault.fault_inst == TINST_AD_WRITEBACK, (
            "fault_inst = 0x3020 (write-back pseudoinstruction), got %#x"
            % r.fault.fault_inst
        )
        assert not dtlb_valid(h), (
            "§3.8 step 2: the denial fills no combined entry"
        )

    def test_load_walk_a_writeback_denial_inst3020_guest_load(self):
        # Key on the IMPLICIT-access direction, not the request cmd: a
        # LOAD whose speculative A write-back is G-denied still reports
        # fault_inst = 0x3020 (the write-back is a store) while the code
        # stays the guest code of the original access (0x15).
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(
            mem, 0x1234,
            vs_leaf=dict(r=1, w=1, a=0, d=1),   # A clear -> A write-back
            g_leaf=dict(r=1, w=0, a=1, d=1),    # G denies W
        )
        r = translate_d(h, two_stage_req(t, cmd=CMD_LD))
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_LOAD
        assert r.fault.fault_addr2 == t.vs_pte_gpa >> 2
        assert r.fault.fault_inst == TINST_AD_WRITEBACK, (
            "the write-back pseudoinstruction keys on the implicit STORE, "
            "not the request cmd: got %#x" % r.fault.fault_inst
        )


# ---------------------------------------------------------------------------
# Q30(a) — the symmetric implicit PTE-fetch G denial (inst 0x3000)
# ---------------------------------------------------------------------------


class TestQ30PteFetchGDenial:
    def test_pte_fetch_g_structural_fail_inst3000(self):
        # G-stage fail on the implicit VS-PTE fetch (the G leaf for the
        # VS root PTE's GPA is invalid): guest code of the ORIGINAL
        # access, addr2 = the fetch's GPA >> 2, inst = 0x3000 (the
        # PTE-fetch pseudoinstruction) even though the request is a
        # STORE (this is the Inc 9 implicit_load_error gold shape).
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        remap_g_page(t, t.vs_root, v=0, r=1, w=1, a=1, d=1)
        r = translate_d(h, two_stage_req(t, cmd=CMD_ST))
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_STORE
        assert r.fault.fault_addr == t.gva
        assert r.fault.fault_addr2 == t.root_pte_gpa >> 2
        assert r.fault.fault_inst == TINST_PTE_FETCH, (
            "a store whose PTE fetch G-faults reports 0x3000 (implicit "
            "fetch direction), got %#x" % r.fault.fault_inst
        )
        assert not dtlb_valid(h)

    def test_pte_fetch_g_read_denied_inst3000_no_fill(self):
        # The G leaf for the VS root PTE's GPA is VALID but grants no R:
        # the implicit PTE fetch (a load at the G stage) is denied ->
        # the same shape with inst = 0x3000, and nothing is filled.
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        remap_g_page(t, t.vs_root, v=1, r=0, w=0, x=1, a=1, d=1)
        r = translate_d(h, two_stage_req(t, cmd=CMD_ST))
        assert r.fault.fault_valid, (
            "a G-denied implicit PTE fetch must walk-fault"
        )
        assert r.fault.fault_code == GUEST_FAULT_STORE
        assert r.fault.fault_addr2 == t.root_pte_gpa >> 2
        assert r.fault.fault_inst == TINST_PTE_FETCH
        assert not dtlb_valid(h)


# ---------------------------------------------------------------------------
# Q30(a) — taxonomy zeros (Spike 0/0 outside the two implicit-access cases)
# ---------------------------------------------------------------------------


class TestQ30TaxonomyZeros:
    def test_vs_stage_fail_keeps_addr2_and_inst_zero(self):
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        # The guest leaf for gva is invalid -> VS-stage fail.
        mem.write(t.vs_t0 + t.vpn0 * 8, mk_pte(t.data_gpa >> 12, v=0, r=1, w=1))
        r = translate_d(h, two_stage_req(t, cmd=CMD_ST))
        assert r.fault.fault_valid
        assert r.fault.fault_addr2 == 0, (
            "VS-stage fail: fault_addr2 is 0 (§3.8 step 1)"
        )
        assert r.fault.fault_inst == 0, (
            "VS-stage fail: fault_inst stays 0 (§3.8 step 1)"
        )

    def test_final_access_g_fail_keeps_inst_zero(self):
        # G-stage fail on the FINAL access GPA (not an implicit VS-PT
        # access): addr2 = the access GPA >> 2 (Spike s2xlate: gpa >> 2,
        # page offset included), inst = 0.
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        remap_g_page(t, t.data_gpa, v=0, r=1, w=1, a=1, d=1)
        r = translate_d(h, two_stage_req(t, cmd=CMD_LD))
        assert r.fault.fault_valid
        assert r.fault.fault_addr2 == (t.data_gpa | (t.gva & 0xFFF)) >> 2
        assert r.fault.fault_inst == 0, (
            "final-access G fail: fault_inst stays 0 (§3.8 step 1)"
        )

    def test_single_stage_fault_keeps_addr2_and_inst_zero(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        t1 = mem.alloc_page()
        gva = 0x1234
        map_page(mem, root, gva, leaf_ppn=0x23, level=0, v=0, r=1, w=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        r = translate_d(
            h,
            make_translate_req(
                tag=1, vaddr=gva, cmd=CMD_ST, cur_priv=1, satp=satp,
            ),
        )
        assert r.fault.fault_valid
        assert r.fault.fault_code == 15
        assert r.fault.fault_addr2 == 0
        assert r.fault.fault_inst == 0

    def test_hit_time_w_fault_keeps_addr2_and_inst_zero(self):
        # A combined entry filled earlier denies W; the hit-time fallback
        # keeps Spike's 0/0 for both descriptor tails.
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        h.dut._state_dtlb[0] = _TLBEntry(
            valid=True,
            vtag=t.gva >> 12,
            ppn=t.data_pa >> 12,
            size=0,
            asid=t.asid,
            vmid=t.vmid,
            perm=ITLB_PERM_R | ITLB_PERM_X,
            a=True,  # AD-satisfied fill (Q3-A fixture)
            d=True,
            combined=True,
        )
        r = translate_d(h, two_stage_req(t, cmd=CMD_ST))
        assert r.fault.fault_valid
        assert r.fault.fault_code == GUEST_FAULT_STORE
        assert r.fault.fault_addr2 == 0, (
            "hit-time fault: fault_addr2 stays 0 (Spike 0/0)"
        )
        assert r.fault.fault_inst == 0, (
            "hit-time fault: fault_inst stays 0 (Spike 0/0)"
        )


# ---------------------------------------------------------------------------
# Q31(b) — itlb_resp carries the full descriptor (pinned at the boundary)
# ---------------------------------------------------------------------------


class TestQ31ItlbRespFullDescriptor:
    def test_i_side_two_stage_fault_carries_full_descriptor(self):
        h, mem, pl2 = make_mmu_harness()
        t = build_two_stage(mem, 0x1234)
        remap_g_page(t, t.vs_root, v=0, r=1, w=1, a=1, d=1)
        r = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=7,
                itlb_req_vaddr=t.gva,
                itlb_req_cur_priv=1,
                itlb_req_force_virt=True,
                itlb_req_vsatp=t.vsatp,
                itlb_req_hgatp=t.hgatp,
                itlb_req_hade_m=True,
                itlb_req_hade_h=True,
            ),
        )
        assert r.itlb_resp_fault == GUEST_FAULT_FETCH, (
            "I-side two-stage G fail carries guest fetch code 0x14, got "
            "%#x" % r.itlb_resp_fault
        )
        assert r.itlb_resp_fault_addr == t.gva
        assert r.itlb_resp_fault_addr2 == t.root_pte_gpa >> 2, (
            "itlb_resp fault_addr2 attributes the G stage (got %#x, want "
            "%#x)" % (r.itlb_resp_fault_addr2, t.root_pte_gpa >> 2)
        )
        assert r.itlb_resp_fault_inst == TINST_PTE_FETCH, (
            "itlb_resp fault_inst carries the implicit-fetch "
            "pseudoinstruction (got %#x)" % r.itlb_resp_fault_inst
        )

    def test_i_side_single_stage_fault_descriptor_tails_zero(self):
        h, mem, pl2 = make_mmu_harness()
        root = mem.alloc_page()
        gva = 0x1234
        map_page(mem, root, gva, leaf_ppn=0x23, level=0, v=0, r=1, w=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        r = translate_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=3,
                itlb_req_vaddr=gva,
                itlb_req_cur_priv=1,
                itlb_req_satp=satp,
            ),
        )
        assert r.itlb_resp_fault == PAGE_FAULT_FETCH
        assert r.itlb_resp_fault_addr == gva
        assert r.itlb_resp_fault_addr2 == 0
        assert r.itlb_resp_fault_inst == 0
