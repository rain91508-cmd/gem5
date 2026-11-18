"""Increment 6 tests (MMU_Test_Plan.md section 7) — MMU-T13/T14/T15.

Spec rows pinned (MMU_Block_Spec.md):

  T13 (§1.5, D10)  Fill the PL2 MSHRs, then start a walk: the walker
                   STALLS AT PTE-READ ISSUE (never drops), and the walk
                   proceeds when an MSHR frees.
  T14 (§3.7, D11)  Store to a page whose leaf has A set, D clear, ADUE=1:
                   D set by the atomic compare-and-set through PL2 BEFORE
                   the response, as a STORE-class write (§1.7).
  T15 (§3.7, D11)  Same with ADUE=0: fault response, NO A/D update, NO
                   fill.

Exit gate (plan §7, mandatory): the A/D compare-and-set is asserted
VISIBLE IN THE PL2 MEMORY MODEL before the causing access's response is
sent — the ordering is asserted on the timeline, not just the final bit.

The PL2 boundary stub models MSHR occupancy (``mshrs_free``), the leaf-PTE
compare-and-set, and logs every accepted read (``reads_log``) and every
CAS (``cas_log``) so the ordering is observable; the MMU itself is never
mocked (plan ground rules).
"""

import pytest

from .conftest import (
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
    mk_pte,
    mk_satp,
)


def _leaf_pte_paddr(mem, root, va):
    """The leaf PTE's memory address, derived from the mapped tables with
    non-counting peeks (must not perturb walk-read accounting)."""
    vpn2 = (va >> 30) & 0x1FF
    vpn1 = (va >> 21) & 0x1FF
    vpn0 = (va >> 12) & 0x1FF
    t1 = ((mem.peek(root + vpn2 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    t0 = ((mem.peek(t1 + vpn1 * 8) >> 10) & 0xFFFFFFFFFFF) << 12
    return t0 + vpn0 * 8


# ---------------------------------------------------------------------------
# MMU-T13 — PL2 MSHRs full: stall at PTE-read issue, never drop
# ---------------------------------------------------------------------------


class TestT13Pl2MshrBackpressure:
    def test_walk_stalls_at_pte_read_issue_until_an_mshr_frees(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x10000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

        # Fill the PL2 MSHRs (the stub's documented test hook), then start
        # a walk (spec 1.5 / T13 stimulus).
        pl2.mshrs_free = 0
        drive_d(
            h,
            make_translate_req(tag=1, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        for _ in range(12):
            h.sim_tick()
            assert pl2.reads_accepted == 0, (
                "no PTE read may issue while no MSHR is free (stall-at-issue)"
            )
            assert collect_d(h) == []

        # The walk WAS started and is parked AT the PTE-read issue step:
        # walker active, no read in flight (§1.5: it stalls at read issue —
        # it never drops).
        w = h.dut._state_walkers[0]
        assert w.active, "the walk must be granted and running, not stuck in the queue"
        assert not w.wait_resp, "stall is at READ ISSUE: no read is in flight"

        # One MSHR frees → the stalled read issues and the walk proceeds
        # (the stub frees MSHRs as it serves, carrying the walk forward).
        pl2.mshrs_free = 1
        got = []
        for _ in range(60):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1
        # leaf_ppn 0x11: the mapped PA, not the VA.
        assert got[0].paddr == 0x11000

        # No read dropped and none duplicated: exactly the 3 PTE reads of
        # one 4K walk (root, L1 pointer, leaf), each issued exactly once.
        assert pl2.reads_accepted == 3
        assert mem.read_count == 3


# ---------------------------------------------------------------------------
# MMU-T14 — Svadu: store with A set, D clear, ADUE=1 → CAS sets D
# ---------------------------------------------------------------------------


class TestT14SvaduSetDBeforeResponse:
    def test_store_adue1_sets_d_via_pl2_cas_visible_before_response(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x20000
        # A set, D clear, writable (T14 stimulus).
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        pte_before = mk_pte(0x11, r=1, w=1, a=1, d=0)
        leaf_paddr = _leaf_pte_paddr(mem, root, va)
        assert mem.peek(leaf_paddr) == pte_before

        drive_d(
            h,
            make_translate_req(
                tag=7, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1, hade_m=True
            ),
        )

        # Timeline observation (exit gate, mandatory): record WHEN the D
        # bit becomes visible in the PL2 memory model and WHEN the causing
        # access's response is sent — the visibility must be strictly
        # BEFORE the response, not just eventually consistent.
        vis_tick = None
        resp_tick = None
        got = []
        for i in range(60):
            h.sim_tick()
            if vis_tick is None and (mem.peek(leaf_paddr) & PTE_D):
                vis_tick = i
            got.extend(collect_d(h))
            if got:
                resp_tick = i
                break

        assert len(got) == 1
        resp = got[0]
        assert resp.fault.fault_code == 0
        # leaf_ppn 0x11: the mapped PA, not the VA.
        assert resp.paddr == 0x11000

        # ORDERING ASSERTION (exit gate): the A/D update is visible in the
        # PL2 memory model before the causing access's response is sent.
        assert vis_tick is not None, "D never became visible in the memory model"
        assert resp_tick is not None
        assert vis_tick < resp_tick, (
            "A/D update must be visible in the PL2 memory model BEFORE the "
            "causing access's response (vis=%d resp=%d)" % (vis_tick, resp_tick)
        )

        # STORE-class write (§1.7): the update crossed mmu_pl2_ad_write —
        # the PL2 STORE-class wire — as an atomic compare-and-set of the
        # leaf PTE: exact expected value in, D-only change out.
        assert pl2.cas_attempts == 1
        paddr, expected, new, succ = pl2.cas_log[0]
        assert paddr == leaf_paddr
        assert expected == pte_before
        assert new == pte_before | PTE_D
        assert succ

        # Final state: D set in the PL2 memory model (A unchanged).
        assert mem.peek(leaf_paddr) == pte_before | PTE_D


# ---------------------------------------------------------------------------
# MMU-T15 — ADUE=0: fault, no A/D update, no fill
# ---------------------------------------------------------------------------


class TestT15SvaduAdueOffFaults:
    def test_store_adue0_faults_no_ad_update_no_fill(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x30000
        # Same leaf shape as T14: A set, D clear.
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        pte_before = mk_pte(0x11, r=1, w=1, a=1, d=0)
        leaf_paddr = _leaf_pte_paddr(mem, root, va)

        # ADUE=0 (hade_m False: Svadu unimplemented behavior, §3.7 step 5).
        drive_d(
            h,
            make_translate_req(
                tag=3, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1, hade_m=False
            ),
        )
        got = []
        for _ in range(60):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1
        resp = got[0]

        # Fault response (§3.7 step 5): a clear required D bit with ADUE=0
        # faults instead of being updated — store-class fault code 15.
        assert resp.fault.fault_valid
        assert resp.fault.fault_code == 15
        assert resp.fault.fault_addr == va

        # No A/D update (T15): no compare-and-set was ever issued, and the
        # leaf PTE is byte-identical to its pre-walk value.
        assert pl2.cas_attempts == 0
        assert mem.peek(leaf_paddr) == pte_before

        # No fill (§3.8 step 2 / T15): no translation entry in any
        # structure — neither the DTLB nor the shared L2 holds anything.
        assert all(not e.valid for e in h.dut._state_dtlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)


# ---------------------------------------------------------------------------
# Defect pins — Inc 6 F1/F2 (walker A/D response path; F2 ruled Q25(a),
# 2026-11-08, spec §3.7 step 6 / §3.8 steps 1+4)
#
# F1: the §3.7 step-4 CAS-mismatch leaf re-read issues through READ_PTE's
#     stall-not-drop path (§6.1 / §1.5 / D10): no MSHR free → hold and
#     retry issue every cycle — never hangs, never drops, never re-fills
#     before the re-read lands.
# F2: a walker-leg MEMORY fault — the PTE-store CAS fault (§3.7 step 6)
#     and the PTE-read access fault at the PL2 leg (§3.8 step 4) — is
#     reported IMMEDIATELY as a walker fault carrying the RISC-V
#     access-fault mcause of the ORIGINAL access type: 1 fetch, 5 load,
#     7 store/AMO.  It is NEVER folded into the CAS-mismatch retry loop
#     (a compare-and-set failure is a mismatch; a faulting write is not).
#     The stub's fault wire value is a SENTINEL (2) in every case: the
#     mcause is derived from the access type, never echoed from the wire.
#
#     Untouched and still pinned above: ADUE=0 (T15, page-fault code 15)
#     and the true CAS-mismatch retry.
# ---------------------------------------------------------------------------


class TestF1CasMismatchReReadMshrStall:
    def test_f1_cas_retry_mshr_exhaustion_no_hang(self):
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x60000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        stale_pte = mk_pte(0x11, r=1, w=1, a=1, d=0)
        # The PTE changes under the walker (Svadu step 7): another agent's
        # update lands after the leaf read captured its value.
        fresh_pte = mk_pte(0x22, r=1, w=1, a=1, d=1)
        leaf_paddr = _leaf_pte_paddr(mem, root, va)
        assert mem.peek(leaf_paddr) == stale_pte

        drive_d(
            h,
            make_translate_req(
                tag=9, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1, hade_m=True
            ),
        )
        # Let the walk issue its three PTE reads (root, L1 pointer, leaf);
        # the leaf read captured the STALE PTE at issue.
        for _ in range(60):
            h.sim_tick()
            assert collect_d(h) == []
            if pl2.reads_accepted == 3:
                break
        assert pl2.reads_accepted == 3, "the walk must reach the leaf read"
        # The PTE changes under the walker before the CAS lands.
        mem.write(leaf_paddr, fresh_pte)
        # Next tick: the leaf response lands and the CAS is issued against
        # the stale expected value — a MISMATCH (the fresh value differs).
        h.sim_tick()
        assert pl2.cas_attempts == 1
        assert not pl2.cas_log[0][3], "stimulus: the CAS must mismatch"
        # Exhaust the PL2 MSHRs BEFORE the re-read attempts issue.
        pl2.mshrs_free = 0
        h.sim_tick()  # the mismatch response lands → the re-read is pending

        # The re-read must STALL AT ISSUE (§6.1 READ_PTE / §1.5): held and
        # retried every cycle until an MSHR frees — no hang, no drop.
        for _ in range(12):
            h.sim_tick()
            assert pl2.reads_accepted == 3, "the leaf re-read stalls at issue"
            assert collect_d(h) == []
        w = h.dut._state_walkers[0]
        assert w.active, "the walk holds its state at READ_PTE (never hangs)"
        assert not w.wait_resp, "stall is at READ ISSUE: no read is in flight"
        # Never re-fills before the re-read lands (§3.7 step 4).
        assert all(not e.valid for e in h.dut._state_dtlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)

        # One MSHR frees → the stalled re-read issues and the walk completes
        # on the FRESH leaf.
        pl2.mshrs_free = 1
        got = []
        for _ in range(60):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1, (
            "the walk must complete once an MSHR frees (F1: no hang)"
        )
        assert got[0].fault.fault_code == 0
        # The FRESH leaf is used (ppn 0x22), not the stale one.
        assert got[0].paddr == 0x22000
        # The re-read was actually performed: 3 walk reads + 1 leaf re-read.
        assert pl2.reads_accepted == 4
        assert pl2.reads_log[3] == (leaf_paddr, 0)
        assert pl2.cas_attempts == 1, "one CAS round-trip: mismatch → re-read"


class TestF2WalkerLegMemoryFaultCodes:
    def test_f2_ad_fault_access_code_store(self):
        # (a) store/AMO walk whose AD write faults (ad_resp.fault) → the
        # store/AMO access-fault code 7, reported immediately: no retry
        # fold, no fill, the faulting PTE store never lands.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x70000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        pte_before = mk_pte(0x11, r=1, w=1, a=1, d=0)
        leaf_paddr = _leaf_pte_paddr(mem, root, va)
        pl2.ad_fault = 2  # PMA/PMP-violating PTE store (sentinel wire value)

        drive_d(
            h,
            make_translate_req(
                tag=1, vaddr=va, cmd=CMD_ST, satp=satp, cur_priv=1, hade_m=True
            ),
        )
        got = []
        for _ in range(30):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1, (
            "the AD-write fault must be reported IMMEDIATELY (bounded), "
            "never folded into the CAS-mismatch retry loop"
        )
        resp = got[0]
        assert resp.fault.fault_valid
        assert resp.fault.fault_code == 7, (
            "store/AMO walk: access-fault mcause 7 (Q25(a)), not %d"
            % resp.fault.fault_code
        )
        assert resp.fault.fault_addr == va
        # No retry fold: at most ONE CAS round-trip (no retry storm).
        assert pl2.cas_attempts <= 1
        # No fill in any structure (§3.8 step 2).
        assert all(not e.valid for e in h.dut._state_dtlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)
        # The faulting PTE store never landed in the memory model.
        assert mem.peek(leaf_paddr) == pte_before

    def test_f2_ad_fault_access_code_load(self):
        # (b) load walk's speculative A update (§3.7 step 3) faults →
        # the load access-fault code 5.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x71000
        # A clear (speculative A update), load-readable.
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, a=0, d=0)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        pl2.ad_fault = 2

        drive_d(
            h,
            make_translate_req(
                tag=2, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1, hade_m=True
            ),
        )
        got = []
        for _ in range(30):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1, "the AD-write fault must be reported immediately"
        resp = got[0]
        assert resp.fault.fault_valid
        assert resp.fault.fault_code == 5, (
            "load walk: access-fault mcause 5 (Q25(a)), not %d"
            % resp.fault.fault_code
        )
        assert pl2.cas_attempts <= 1
        assert all(not e.valid for e in h.dut._state_dtlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)

    def test_f2_pte_read_fault_access_code_fetch(self):
        # (c) fetch walk's PTE-read fault at the PL2 leg (pl2_resp.fault,
        # §3.8 step 4) → the instruction access-fault code 1.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x72000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, x=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        root_read = root + ((va >> 30) & 0x1FF) * 8
        pl2.read_faults[root_read] = 2  # sentinel wire value

        drive_i(
            h,
            make_itlb_req(
                itlb_req_txn_id=5, itlb_req_vaddr=va,
                itlb_req_cur_priv=1, itlb_req_satp=satp,
            ),
        )
        got = []
        for _ in range(30):
            h.sim_tick()
            got.extend(collect_i(h))
            if got:
                break
        assert len(got) == 1
        resp = got[0]
        assert resp.itlb_resp_fault == 1, (
            "fetch walk: access-fault mcause 1 (Q25(a)), not %d"
            % resp.itlb_resp_fault
        )
        assert resp.itlb_resp_fault_addr == va
        # No fill anywhere; the faulting pointer is never cached (§3.8 step 2).
        assert all(not e.valid for e in h.dut._state_itlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)
        assert all(not e.valid for e in h.dut._state_mmutc)

    def test_f2_pte_read_fault_access_code_load(self):
        # (d) load walk's PTE-read fault at the PL2 leg → code 5.
        h, mem, pl2 = make_mmu_harness(pl2_resp_lat=1)
        root = mem.alloc_page()
        va = 0x73000
        map_page(mem, root, va, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
        satp = mk_satp(mode=8, asid=1, ppn=root >> 12)
        root_read = root + ((va >> 30) & 0x1FF) * 8
        pl2.read_faults[root_read] = 2

        drive_d(
            h,
            make_translate_req(tag=3, vaddr=va, cmd=CMD_LD, satp=satp, cur_priv=1),
        )
        got = []
        for _ in range(30):
            h.sim_tick()
            got.extend(collect_d(h))
            if got:
                break
        assert len(got) == 1
        resp = got[0]
        assert resp.fault.fault_valid
        assert resp.fault.fault_code == 5, (
            "load walk: access-fault mcause 5 (Q25(a)), not %d"
            % resp.fault.fault_code
        )
        assert resp.fault.fault_addr == va
        assert all(not e.valid for e in h.dut._state_dtlb)
        assert all(all(not v for v in row) for row in h.dut._state_l2_valid)
        assert all(not e.valid for e in h.dut._state_mmutc)
