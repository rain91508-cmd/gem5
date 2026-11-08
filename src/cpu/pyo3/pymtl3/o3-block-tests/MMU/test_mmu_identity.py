"""MMU-T20 (MMU_Block_Spec.md 6.2 row T20, 3.2 Identity Fast Path, R16/D16).

Bare / M-mode answers VA as PA on the wire form with no walk, no walker
occupancy, no fill; identity is never cached.  RED at Increment 0 (the
expected no-MMU failure); green at Increment 1.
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


def test_dside_bare_mode_identity_no_walk():
    h, mem, pl2 = make_mmu_harness()
    req = make_translate_req(
        tag=1, vaddr=0x1234, cmd=CMD_LD, satp=mk_satp(mode=0, asid=1), cur_priv=1
    )
    resp = translate_d(h, req)
    assert resp.tag == 1
    assert resp.paddr == 0x1234
    assert not resp.fault.fault_valid
    assert mem.read_count == 0, "identity path must not read PTEs"


def test_iside_bare_fetch_identity_full_perm():
    h, mem, pl2 = make_mmu_harness()
    req = make_itlb_req(
        itlb_req_txn_id=7,
        itlb_req_vaddr=0x2000,
        itlb_req_cur_priv=1,
        itlb_req_satp=mk_satp(mode=0),
    )
    resp = translate_i(h, req)
    assert resp.itlb_resp_txn_id == 7
    assert resp.itlb_resp_paddr == 0x2000
    assert resp.itlb_resp_perm == (ITLB_PERM_R | ITLB_PERM_W | ITLB_PERM_X)
    assert resp.itlb_resp_fault == ITLB_FAULT_NONE
    assert mem.read_count == 0


def test_iside_mmode_fetch_identity_even_with_satp_enabled():
    # spec 3.2: a fetch with cur_priv == M answers identity (F5: MPRV/MPP
    # do not apply to fetch -- M-mode fetch never walks).
    h, mem, pl2 = make_mmu_harness()
    req = make_itlb_req(
        itlb_req_txn_id=9,
        itlb_req_vaddr=0x3000,
        itlb_req_cur_priv=3,
        itlb_req_satp=mk_satp(mode=8, asid=1, ppn=0x10),
    )
    resp = translate_i(h, req)
    assert resp.itlb_resp_paddr == 0x3000
    assert mem.read_count == 0


def test_identity_is_never_cached_t20():
    h, mem, pl2 = make_mmu_harness()
    root = mem.alloc_page()
    map_page(mem, root, 0x5000, leaf_ppn=0x77, level=0, r=1, w=1, a=1, d=1)

    bare = translate_d(
        h,
        make_translate_req(
            tag=1, vaddr=0x5000, cmd=CMD_LD, satp=mk_satp(mode=0), cur_priv=1
        ),
    )
    assert bare.paddr == 0x5000
    assert mem.read_count == 0

    sv39_satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
    resp = translate_d(
        h,
        make_translate_req(tag=2, vaddr=0x5000, cmd=CMD_LD, satp=sv39_satp, cur_priv=1),
    )
    assert resp.paddr == 0x77000, "identity leaked into the TLB"
    assert mem.read_count > 0

    reads_after_walk = mem.read_count
    resp2 = translate_d(
        h,
        make_translate_req(tag=3, vaddr=0x5000, cmd=CMD_LD, satp=sv39_satp, cur_priv=1),
    )
    assert resp2.paddr == 0x77000
    assert mem.read_count == reads_after_walk, (
        "second Sv39 request must hit the DTLB, not re-walk"
    )
