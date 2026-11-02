"""Tests for ITLBCL — external instruction TLB with its own Sv39 walker.

Spec reference: docs/block_spec_cl/ICache_Block_Spec.md Sections 1.5, 1.6,
2.2, 3.2, 3.3 (plan-set 2026-10-31 Q2/Q9/Q10, §4.1).

Pinned behaviors (plan-set §4.1 block tests):
  T1 identity translation when satp mode 0 (paddr == vaddr, full perm)
  T2 TLB hit: preloaded entry -> correct paddr (offset preserved), perm, LRU
  T3 miss -> walk -> fill -> response, second lookup hits (no second walk)
  T4 ASID mismatch does not hit; global entries hit regardless of ASID
  T5 LRU eviction: 17th distinct page evicts the LRU entry
  T6 walk failure -> fault 12 with fault_addr = faulting VA
  T7 out-of-order: translations completing in reverse order are delivered
     txn-matched (here: a hit completes while an earlier request's walk is
     still in flight — the walk engine is serialized per the ruled mechanism)
  T8 a slow walk does not block a hit for a different txn (late response
     discipline)
  T10 all-entries invalidate pulse (Spec Section 1.7 type 0, Q16): filled
      entries drop; the next lookup re-walks and refills.  In-flight walks
      are NOT cancelled — they complete and their fills land as fresh
      entries (the ruled in-flight policy).

Additional pins (plan-set 2026-11-02 P2):
  - superpage leaves at level 1 (2 MiB) and level 2 (1 GiB): the PA is
    composed from the PTE's PPN high bits and the VA's vpn low bits, and the
    walk terminates at the leaf's level;
  - walkq-full hold (a full bounded walk queue holds the miss, never drops it)
    and respq-full park (a walk that terminates with no response room parks in
    ``_state_walk.done`` and is emitted when the sink drains);
  - back-to-back invalidate pulses (same cycle and consecutive cycles) and the
    post-reset state assertion;
  - the ``cfg_resp_queue_size >= 2`` construct precondition.
"""

import pytest

from .conftest import (
    collect,
    drive,
    make_itlb_harness,
    make_itlb_req,
    map_page,
    mk_pte,
    mk_satp,
    preload_entries,
    preload_entry,
    translate,
)


# Root page-table page used by most walk tests.
ROOT_PPN = 0x10  # -> root_paddr 0x10000


def _sv39_req(**kwargs):
    """An ITLBReq in S-mode against the default Sv39 satp."""
    kwargs.setdefault("itlb_req_valid", True)
    kwargs.setdefault("itlb_req_cur_priv", 1)  # S-mode fetch
    kwargs.setdefault("itlb_req_satp", mk_satp(mode=8, asid=0, ppn=ROOT_PPN))
    return make_itlb_req(**kwargs)


# ======================================================================
# Construction / reset
# ======================================================================


class TestITLBConstruction:
    def test_reset_state(self):
        """All entries invalid, recency clock zero, queues empty (Spec 6.6)."""
        h, mem = make_itlb_harness()
        dut = h.dut
        assert dut._cfg_itlb_size == 16
        assert dut._cfg_asid_width == 16  # Spec Section 7
        assert all(not e.valid for e in dut._state_entries)
        assert dut._state_recency_clock == 0
        assert dut._state_walkq_count == 0
        assert dut._state_walkq_head == 0
        assert dut._state_walkq_tail == 0
        assert dut._state_respq_count == 0
        assert dut._state_respq_head == 0
        assert dut._state_respq_tail == 0
        assert not dut._state_walk.active
        assert not dut._state_walk.done

    def test_resp_queue_size_precondition(self):
        """cfg_resp_queue_size < 2 is a construct precondition: two slots are
        reserved for the same-cycle response producers, so a smaller queue has
        no usable slot and no request could ever be accepted (deadlock)."""
        from o3.itlb_cl import ITLBCL

        with pytest.raises(AssertionError):
            ITLBCL(cfg_resp_queue_size=1).elaborate()


# ======================================================================
# T1: identity translation when satp mode 0
# ======================================================================


class TestITLBIdentity:
    def test_t1_identity_satp_mode0(self):
        """T1: satp mode 0 -> paddr == vaddr, full R/W/X, no fault."""
        h, mem = make_itlb_harness()
        vaddr = 0x80001234
        req = make_itlb_req(
            itlb_req_valid=True,
            itlb_req_txn_id=1,
            itlb_req_vaddr=vaddr,
            itlb_req_cur_priv=1,  # S-mode, satp.MODE = 0: bare
            itlb_req_satp=mk_satp(mode=0),
        )
        resp = translate(h, req)
        assert resp.itlb_resp_txn_id == 1
        assert resp.itlb_resp_paddr == vaddr
        assert resp.itlb_resp_perm == 0x7  # full R/W/X
        assert resp.itlb_resp_fault == 0
        assert resp.itlb_resp_fault_addr == 0
        # Bare translation never reads PTEs and fills nothing.
        assert mem.read_count == 0
        assert all(not e.valid for e in h.dut._state_entries)

    def test_t1_m_mode_fetch_is_bare(self):
        """T1: M-mode fetch never translates (MPRV/MPP do not apply, F5),
        even with an Sv39 satp."""
        h, mem = make_itlb_harness()
        vaddr = 0x1234ABCD
        req = make_itlb_req(
            itlb_req_valid=True,
            itlb_req_txn_id=2,
            itlb_req_vaddr=vaddr,
            itlb_req_cur_priv=3,  # M-mode fetch: bare
            itlb_req_satp=mk_satp(mode=8, asid=0, ppn=ROOT_PPN),
        )
        resp = translate(h, req)
        assert resp.itlb_resp_paddr == vaddr
        assert resp.itlb_resp_perm == 0x7
        assert resp.itlb_resp_fault == 0
        assert mem.read_count == 0

    def test_t1_two_stage_non_goal_identity(self):
        """T1: v/force_virt (two-stage translation) is a NON-GOAL — the
        request identity-translates instead of walking vsatp/hgatp."""
        h, mem = make_itlb_harness()
        vaddr = 0x40005678
        for txn, kw in ((3, {"itlb_req_v": True}), (4, {"itlb_req_force_virt": True})):
            req = make_itlb_req(
                itlb_req_valid=True,
                itlb_req_txn_id=txn,
                itlb_req_vaddr=vaddr,
                itlb_req_cur_priv=1,
                itlb_req_satp=mk_satp(mode=8, asid=0, ppn=ROOT_PPN),
                **kw,
            )
            resp = translate(h, req)
            assert resp.itlb_resp_paddr == vaddr
            assert resp.itlb_resp_perm == 0x7
            assert resp.itlb_resp_fault == 0
        assert mem.read_count == 0


# ======================================================================
# T2: TLB hit (preloaded entry)
# ======================================================================


class TestITLBHit:
    def test_t2_hit_paddr_perm_and_lru_update(self):
        """T2: preloaded entry hit — paddr keeps the page offset, perm comes
        from the entry, and the hit updates the true-LRU recency."""
        h, mem = make_itlb_harness()
        preload_entries(
            h,
            [dict(index=2, vpage=0x123, ppage=0x456, asid=0, perm=0x5, lru_ts=3)],
        )
        clock_before = h.dut._state_recency_clock  # == 3
        vaddr = (0x123 << 12) | 0x321
        resp = translate(h, _sv39_req(itlb_req_txn_id=7, itlb_req_vaddr=vaddr))

        assert resp.itlb_resp_txn_id == 7
        assert resp.itlb_resp_paddr == (0x456 << 12) | 0x321  # offset preserved
        assert resp.itlb_resp_perm == 0x5
        assert resp.itlb_resp_fault == 0
        assert resp.itlb_resp_fault_addr == 0
        assert mem.read_count == 0  # hit: no walk

        # LRU update: entry 2 becomes the most-recently used entry.
        assert h.dut._state_recency_counter[2] == clock_before + 1
        for i in range(h.dut._cfg_itlb_size):
            if i != 2:
                assert h.dut._state_recency_counter[i] < h.dut._state_recency_counter[2]


# ======================================================================
# T3: miss -> walk -> fill -> response; second lookup hits
# ======================================================================


class TestITLBWalk:
    def test_t3_walk_fill_then_hit(self):
        """T3: a miss runs the Sv39 walk (3 PTE reads), fills an entry and
        responds with the PTE's paddr/perm; the next lookup to the same page
        hits the entry — no second walk (mem_read invocation count)."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        resp = translate(h, _sv39_req(itlb_req_txn_id=7, itlb_req_vaddr=vaddr,
                                      itlb_req_satp=satp))
        assert resp.itlb_resp_txn_id == 7
        assert resp.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert resp.itlb_resp_perm == 0x5  # R|X, returned faithfully
        assert resp.itlb_resp_fault == 0
        assert mem.read_count == 3  # one PTE read per Sv39 level

        # The entry was filled (Spec Section 3.3).
        vpage = vaddr >> 12
        filled = [e for e in h.dut._state_entries if e.valid and e.vpage == vpage]
        assert len(filled) == 1
        assert filled[0].ppage == 0x800
        assert filled[0].perm == 0x5

        # Second lookup to the same page hits — no second walk.
        resp2 = translate(
            h,
            _sv39_req(itlb_req_txn_id=8, itlb_req_vaddr=(0x40000 << 12) | 0x123,
                      itlb_req_satp=satp),
        )
        assert resp2.itlb_resp_txn_id == 8
        assert resp2.itlb_resp_paddr == (0x800 << 12) | 0x123
        assert resp2.itlb_resp_perm == 0x5
        assert mem.read_count == 3  # unchanged: no second walk


# ======================================================================
# T4: ASID matching
# ======================================================================


class TestITLBASID:
    def test_t4_asid_mismatch_and_global(self):
        """T4: an ASID-mismatched entry does not hit (the walk's translation
        wins); a global entry hits regardless of ASID."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp6 = mk_satp(mode=8, asid=6, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0x010
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        # Stale entry for the same vpage under ASID 5 (with a different ppage).
        preload_entries(
            h,
            [dict(index=3, vpage=0x40000, ppage=0x456, asid=5, perm=0x7, lru_ts=1)],
        )

        resp = translate(
            h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr, itlb_req_satp=satp6)
        )
        # ASID 5 != 6 and not global: must NOT hit; the walk answers.
        assert resp.itlb_resp_paddr == (0x800 << 12) | 0x010
        assert resp.itlb_resp_fault == 0
        assert mem.read_count == 3

        # Global entry: hit regardless of the request's ASID.
        preload_entry(
            h,
            index=4,
            vpage=0x50000,
            ppage=0x900,
            asid=9,
            perm=0x3,
            global_=True,
            lru_ts=2,
        )
        resp2 = translate(
            h,
            _sv39_req(
                itlb_req_txn_id=2,
                itlb_req_vaddr=(0x50000 << 12) | 0x222,
                itlb_req_satp=satp6,  # ASID 6 still
            ),
        )
        assert resp2.itlb_resp_paddr == (0x900 << 12) | 0x222
        assert resp2.itlb_resp_perm == 0x3
        assert resp2.itlb_resp_fault == 0
        assert mem.read_count == 3  # global hit: no walk


# ======================================================================
# T5: LRU eviction
# ======================================================================


class TestITLBEviction:
    def test_t5_lru_eviction_order(self):
        """T5: with all 16 entries valid, the 17th distinct page evicts the
        true-LRU entry (smallest recency counter)."""
        h, mem = make_itlb_harness()
        # index i has recency i+1: index 0 is the LRU, index 15 the MRU.
        preload_entries(
            h,
            [
                dict(index=i, vpage=0x100 + i, ppage=0x200 + i, asid=0,
                     perm=0x5, lru_ts=i + 1)
                for i in range(16)
            ],
        )
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x200 << 12) | 0x000  # 17th distinct vpage
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        resp = translate(
            h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr, itlb_req_satp=satp)
        )
        assert resp.itlb_resp_paddr == 0x800000

        # The LRU entry (index 0 / vpage 0x100) was evicted; the fill took
        # its slot; the other 15 entries survive.
        assert all(e.vpage != 0x100 or not e.valid for e in h.dut._state_entries)
        assert h.dut._state_entries[0].valid
        assert h.dut._state_entries[0].vpage == 0x200
        assert h.dut._state_entries[0].ppage == 0x800
        for i in range(1, 16):
            assert h.dut._state_entries[i].valid
            assert h.dut._state_entries[i].vpage == 0x100 + i


# ======================================================================
# T6: walk failure -> fault 12
# ======================================================================


class TestITLBWalkFault:
    def test_t6_walk_failure_fault12(self):
        """T6: walk failure responds mcause 12 with fault_addr = the faulting
        VA; no entry is filled."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        # Invalid (V=0) level-2 PTE: the walk fails at the first read.
        vpn2 = (vaddr >> 30) & 0x1FF
        mem.write(root + vpn2 * 8, mk_pte(0, v=0))

        resp = translate(
            h, _sv39_req(itlb_req_txn_id=9, itlb_req_vaddr=vaddr, itlb_req_satp=satp)
        )
        assert resp.itlb_resp_txn_id == 9
        assert resp.itlb_resp_fault == 12  # instruction page fault
        assert resp.itlb_resp_fault_addr == vaddr  # mtval = faulting VA
        assert resp.itlb_resp_paddr == 0
        assert resp.itlb_resp_perm == 0
        assert mem.read_count == 1
        # Failed walks fill nothing.
        assert all(not e.valid for e in h.dut._state_entries)


# ======================================================================
# T7/T8: out-of-order service and late-response discipline
# ======================================================================


class TestITLBOutOfOrder:
    def test_t7_reverse_completion_txn_matched(self):
        """T7: two requests whose translations complete in reverse order are
        delivered txn-matched.  The walk engine is serialized (ruled
        mechanism), so the reverse completion is a hit served while an
        earlier request's walk is still in flight."""
        h, mem = make_itlb_harness(cfg_walk_latency=2)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr_a = (0x40000 << 12) | 0xABC  # slow: Sv39 walk
        map_page(mem, root, vaddr_a, leaf_ppn=0x800, r=1, x=1, a=1)
        # Page B is a preloaded hit.
        preload_entry(h, index=1, vpage=0x50000, ppage=0x900, asid=0,
                      perm=0x3, lru_ts=1)

        req1 = _sv39_req(itlb_req_txn_id=11, itlb_req_vaddr=vaddr_a,
                         itlb_req_satp=satp)
        req2 = _sv39_req(itlb_req_txn_id=22,
                         itlb_req_vaddr=(0x50000 << 12) | 0x111,
                         itlb_req_satp=satp)
        drive(h, req1)
        h.sim_tick()
        drive(h, req2)
        h.sim_tick()

        batches = []
        for _ in range(40):
            h.sim_tick()
            got = collect(h)
            if got:
                batches.append(got)
            if sum(len(b) for b in batches) >= 2:
                break
        flat = [r for b in batches for r in b]
        assert len(flat) == 2

        # Translations completed in reverse request order...
        assert flat[0].itlb_resp_txn_id == 22
        assert flat[1].itlb_resp_txn_id == 11
        # ...and each response is txn-matched to its own translation.
        assert flat[0].itlb_resp_paddr == (0x900 << 12) | 0x111
        assert flat[0].itlb_resp_perm == 0x3
        assert flat[0].itlb_resp_fault == 0
        assert flat[1].itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert flat[1].itlb_resp_perm == 0x5
        assert flat[1].itlb_resp_fault == 0

    def test_t8_slow_walk_does_not_block_hit(self):
        """T8: while a slow walk is in flight, a hit for a different txn is
        accepted and answered (late-response discipline); the walk's own
        response follows late, txn-matched."""
        h, mem = make_itlb_harness(cfg_walk_latency=4)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr_a = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr_a, leaf_ppn=0x800, r=1, x=1, a=1)
        preload_entry(h, index=1, vpage=0x50000, ppage=0x900, asid=0,
                      perm=0x3, lru_ts=1)

        req1 = _sv39_req(itlb_req_txn_id=11, itlb_req_vaddr=vaddr_a,
                         itlb_req_satp=satp)
        req2 = _sv39_req(itlb_req_txn_id=22,
                         itlb_req_vaddr=(0x50000 << 12) | 0x111,
                         itlb_req_satp=satp)

        drive(h, req1)
        h.sim_tick()  # walk queued/starting
        drive(h, req2)  # issued WHILE the walk is in progress

        first = None
        for _ in range(40):
            h.sim_tick()
            got = collect(h)
            if got:
                first = got[0]
                break
        assert first is not None
        # The hit for txn 22 is served while the walk is still in flight...
        assert first.itlb_resp_txn_id == 22
        assert first.itlb_resp_paddr == (0x900 << 12) | 0x111
        assert first.itlb_resp_perm == 0x3
        assert mem.read_count < 3  # the walk's PTE reads are not even done

        # ...and the walk's response arrives late, matched to its own txn.
        rest = []
        for _ in range(40):
            h.sim_tick()
            rest.extend(collect(h))
            if rest:
                break
        assert rest and rest[0].itlb_resp_txn_id == 11
        assert rest[0].itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert rest[0].itlb_resp_perm == 0x5
        assert mem.read_count == 3

    def test_t9_queued_misses_no_lost_requests(self):
        """Ruled property: multiple outstanding translations queue behind the
        serialized walk engine — none is lost and each is answered with its
        own txn_id (in order)."""
        h, mem = make_itlb_harness(cfg_walk_latency=2)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr_a = (0x40000 << 12) | 0xABC
        vaddr_b = (0x80000 << 12) | 0x000  # different 1 GiB region -> second walk
        map_page(mem, root, vaddr_a, leaf_ppn=0x800, r=1, x=1, a=1)
        map_page(mem, root, vaddr_b, leaf_ppn=0x801, r=1, x=1, a=1)

        drive(h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr_a,
                           itlb_req_satp=satp))
        h.sim_tick()
        drive(h, _sv39_req(itlb_req_txn_id=2, itlb_req_vaddr=vaddr_b,
                           itlb_req_satp=satp))

        got = []
        for _ in range(40):
            h.sim_tick()
            got.extend(collect(h))
            if len(got) >= 2:
                break
        assert len(got) == 2
        assert got[0].itlb_resp_txn_id == 1
        assert got[0].itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert got[1].itlb_resp_txn_id == 2
        assert got[1].itlb_resp_paddr == (0x801 << 12) | 0x000
        assert mem.read_count == 6  # two full 3-level walks


# ======================================================================
# T10: all-entries invalidate (Spec Section 1.7 type 0, Q16)
# ======================================================================


class TestITLBInvalidate:
    def test_t10_invalidate_all_rewalk_and_refill(self):
        """Q16 pin (a): the invalidate pulse drops every filled entry (and
        resets LRU state); the next lookup re-walks (mem.read_count grows)
        and refills, then hits again with no third walk."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        resp = translate(h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr,
                                      itlb_req_satp=satp))
        assert resp.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert mem.read_count == 3  # one walk filled the entry

        # Pulse the all-entries invalidate; applied at the next commit edge.
        h.dut.itlb_invalidate()
        h.sim_tick()
        assert all(not e.valid for e in h.dut._state_entries)
        assert h.dut._state_recency_clock == 0

        # Next lookup misses, re-walks (walk-count callback), and refills.
        resp2 = translate(h, _sv39_req(itlb_req_txn_id=2, itlb_req_vaddr=vaddr,
                                       itlb_req_satp=satp))
        assert resp2.itlb_resp_txn_id == 2
        assert resp2.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert mem.read_count == 6  # a second full 3-level walk
        vpage = vaddr >> 12
        refilled = [e for e in h.dut._state_entries
                    if e.valid and e.vpage == vpage]
        assert len(refilled) == 1
        assert refilled[0].ppage == 0x800

        # The refilled entry hits again — no third walk.
        resp3 = translate(h, _sv39_req(itlb_req_txn_id=3, itlb_req_vaddr=vaddr,
                                       itlb_req_satp=satp))
        assert resp3.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert mem.read_count == 6

    def test_t10_inflight_walk_completes_and_fills(self):
        """Q16 in-flight policy pin: a walk in flight at the invalidate is
        NOT cancelled — it completes, its response is delivered (txn-matched)
        and its fill lands as a FRESH entry after the invalidate (ruled
        policy: fills may land as fresh entries; responses never drop)."""
        h, mem = make_itlb_harness(cfg_walk_latency=4)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        drive(h, _sv39_req(itlb_req_txn_id=5, itlb_req_vaddr=vaddr,
                           itlb_req_satp=satp))
        h.sim_tick()
        h.sim_tick()
        # The miss is in flight (queued or being walked)...
        assert h.dut._state_walkq_count or h.dut._state_walk.active

        # ...when the all-entries invalidate lands.
        h.dut.itlb_invalidate()
        h.sim_tick()
        assert all(not e.valid for e in h.dut._state_entries)

        # The in-flight walk completes: response delivered, fill lands fresh.
        got = []
        for _ in range(60):
            h.sim_tick()
            got.extend(collect(h))
            if got:
                break
        assert len(got) == 1
        assert got[0].itlb_resp_txn_id == 5
        assert got[0].itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert got[0].itlb_resp_fault == 0
        vpage = vaddr >> 12
        fresh = [e for e in h.dut._state_entries
                 if e.valid and e.vpage == vpage]
        assert len(fresh) == 1  # fill landed as a fresh entry
        assert fresh[0].ppage == 0x800


# ======================================================================
# Superpage leaves: the PA composition (ptshift) on both leaf levels
# ======================================================================


class TestITLBSuperpage:
    def test_superpage_level1_leaf(self):
        """A level-1 (2 MiB) leaf composes the PA from the PTE's PPN high bits
        plus the VA's vpn0, and the walk stops at level 1 (2 PTE reads)."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        # vpn2 = 0, vpn1 = 5, vpn0 = 7, page offset = 0x123
        vaddr = (5 << 21) | (7 << 12) | 0x123
        map_page(mem, root, vaddr, leaf_ppn=0x800, level=1, r=1, x=1, a=1)

        resp = translate(
            h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr,
                         itlb_req_satp=satp)
        )
        # ptshift = 9: PA page = (0x800 & ~0x1FF) | vpn0(7) = 0x807.
        assert resp.itlb_resp_paddr == (0x807 << 12) | 0x123
        assert resp.itlb_resp_perm == 0x5
        assert resp.itlb_resp_fault == 0
        assert mem.read_count == 2  # level 2 table PTE, then the level 1 leaf

        filled = [e for e in h.dut._state_entries if e.valid]
        assert len(filled) == 1
        assert filled[0].ppage == 0x807
        assert filled[0].vpage == vaddr >> 12

        # The entry is keyed by the 4 KiB vpage, so the superpage's NEXT 4 KiB
        # page misses and re-walks, composing a different PA page (vpn0 = 9).
        vaddr2 = (5 << 21) | (9 << 12) | 0x0AA
        resp2 = translate(
            h, _sv39_req(itlb_req_txn_id=2, itlb_req_vaddr=vaddr2,
                         itlb_req_satp=satp)
        )
        assert resp2.itlb_resp_paddr == (0x809 << 12) | 0x0AA
        assert resp2.itlb_resp_perm == 0x5
        assert mem.read_count == 4  # a second 2-level walk

    def test_superpage_level2_leaf(self):
        """A level-2 (1 GiB) leaf terminates the walk at the root PTE (1 read)
        and replaces the PPN's low 18 bits with the VA's vpn[1:0]."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        # vpn2 = 1, vpn1 = 0x23, vpn0 = 0x123, page offset = 0x456
        vaddr = (1 << 30) | (0x123 << 12) | 0x456
        map_page(mem, root, vaddr, leaf_ppn=0x80000, level=2, r=1, x=1, a=1)

        resp = translate(
            h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddr,
                         itlb_req_satp=satp)
        )
        # ptshift = 18: PA page = (0x80000 & ~0x3FFFF) | vpn[1:0](0x123).
        assert resp.itlb_resp_paddr == (0x80123 << 12) | 0x456
        assert resp.itlb_resp_paddr != vaddr  # not an identity mapping
        assert resp.itlb_resp_perm == 0x5
        assert resp.itlb_resp_fault == 0
        assert mem.read_count == 1  # the root PTE alone is the leaf

        filled = [e for e in h.dut._state_entries if e.valid]
        assert len(filled) == 1
        assert filled[0].ppage == 0x80123


# ======================================================================
# Walk-queue and response-queue backpressure (fixed-ring queues)
# ======================================================================


class TestITLBWalkQueueFull:
    def test_walkq_full_holds_request(self):
        """A full walk queue holds the next miss in _pending_req (itlb_req.rdy
        goes low) instead of dropping it; every request is answered once the
        engine drains."""
        h, mem = make_itlb_harness(cfg_walk_queue_size=2, cfg_walk_latency=8)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddrs = [
            (0x40000 << 12) | 0x000,
            (0x80000 << 12) | 0x000,
            (0xC0000 << 12) | 0x000,
            (0x100000 << 12) | 0x000,
        ]
        for i, va in enumerate(vaddrs):
            map_page(mem, root, va, leaf_ppn=0x800 + i, r=1, x=1, a=1)

        got = []

        def tick_until(pred, limit=300):
            for _ in range(limit):
                h.sim_tick()
                got.extend(collect(h))
                if pred():
                    return True
            return False

        # The first miss starts the engine; the next two fill the 2-entry ring.
        drive(h, _sv39_req(itlb_req_txn_id=1, itlb_req_vaddr=vaddrs[0],
                           itlb_req_satp=satp))
        assert tick_until(lambda: h.dut._state_walk.active)
        for txn, queued in ((2, 1), (3, 2)):
            drive(h, _sv39_req(itlb_req_txn_id=txn,
                               itlb_req_vaddr=vaddrs[txn - 1],
                               itlb_req_satp=satp))
            assert tick_until(
                lambda: h.dut._state_walkq_count == queued
            ), f"request {txn} did not queue"
        assert h.dut._state_walkq_count == 2

        # The fourth miss is refused by the accept path: the queue is full, so
        # the request is held in _pending_req and rdy() goes low.  Nothing is
        # dropped.
        drive(h, _sv39_req(itlb_req_txn_id=4, itlb_req_vaddr=vaddrs[3],
                           itlb_req_satp=satp))
        assert tick_until(lambda: h.dut._pending_req is not None, limit=6)
        assert h.dut._pending_req.itlb_req_txn_id == 4
        assert not h.dut.itlb_req.rdy()
        assert h.dut._state_walkq_count == 2

        # Drain: the held request is accepted and every txn is answered.
        assert tick_until(lambda: len(got) >= 4)
        assert [r.itlb_resp_txn_id for r in got] == [1, 2, 3, 4]
        assert got[3].itlb_resp_paddr == (0x803 << 12) | 0x000
        assert mem.read_count == 12  # four full 3-level walks
        assert h.dut._state_walkq_count == 0
        assert h.dut._pending_req is None


class TestITLBRespQueueFull:
    def test_respq_full_parks_walk_result(self):
        """A blocked itlb_resp fills the bounded response FIFO; a walk that
        terminates with no room parks its result in _state_walk.done and emits
        it as soon as the sink drains — no response is lost."""
        h, mem = make_itlb_harness(cfg_resp_queue_size=4, cfg_walk_latency=8)
        h.resp_sink.blocked = True

        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        miss_vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, miss_vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        # Three preloaded hits fill the response FIFO while the sink refuses.
        preload_entries(
            h,
            [
                dict(index=i, vpage=0x50000 + i, ppage=0x900 + i, asid=0,
                     perm=0x3, lru_ts=i + 1)
                for i in range(3)
            ],
        )

        def tick_until(pred, limit=300):
            for _ in range(limit):
                h.sim_tick()
                if pred():
                    return True
            return False

        # The miss is accepted first, so its walk runs while the hits queue.
        drive(h, _sv39_req(itlb_req_txn_id=100, itlb_req_vaddr=miss_vaddr,
                           itlb_req_satp=satp))
        assert tick_until(lambda: h.dut._state_walk.active)

        for i, txn in enumerate((101, 102, 103)):
            drive(h, _sv39_req(itlb_req_txn_id=txn,
                               itlb_req_vaddr=((0x50000 + i) << 12) | 0x010,
                               itlb_req_satp=satp))
            assert tick_until(
                lambda: h.dut._state_respq_count == i + 1
            ), f"hit {txn} did not queue a response"

        # The FIFO is at its usable depth (the two reserved slots are not
        # usable while the sink refuses), so the walk's result must park.
        assert h.dut._state_respq_count == 3
        assert tick_until(lambda: h.dut._state_walk.done)
        assert h.dut._state_walk.result.itlb_resp_txn_id == 100
        assert h.resp_sink.count() == 0  # nothing delivered while blocked

        # Drain: the three hits, then the parked walk result.
        h.resp_sink.blocked = False
        got = []
        for _ in range(120):
            h.sim_tick()
            got.extend(collect(h))
            if len(got) == 4:
                break
        assert [r.itlb_resp_txn_id for r in got] == [101, 102, 103, 100]
        assert got[3].itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert not h.dut._state_walk.done
        # The pop of the last delivered response commits one cycle later.
        h.sim_tick()
        assert h.dut._state_respq_count == 0
        assert h.resp_sink.count() == 0


# ======================================================================
# Invalidate pulses and post-reset state
# ======================================================================


class TestITLBInvalidatePulses:
    def test_back_to_back_invalidate_pulses(self):
        """Two pulses in the same cycle collapse into one invalidate (the port
        is always ready, the pulse is an idempotent OR); consecutive-cycle
        pulses behave the same and leave the DUT fully usable."""
        h, mem = make_itlb_harness()
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        resp = translate(h, _sv39_req(itlb_req_txn_id=1,
                                      itlb_req_vaddr=vaddr,
                                      itlb_req_satp=satp))
        assert resp.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert any(e.valid for e in h.dut._state_entries)

        # Same cycle: both pulses accepted, one invalidate applied.
        assert h.dut.itlb_invalidate.rdy()
        h.dut.itlb_invalidate()
        assert h.dut.itlb_invalidate.rdy()  # still ready: idempotent pulse
        h.dut.itlb_invalidate()
        h.sim_tick()
        assert all(not e.valid for e in h.dut._state_entries)
        assert h.dut._state_recency_clock == 0
        assert not h.dut._pending_invalidate

        # Consecutive cycles: same effect, no state left behind.
        h.dut.itlb_invalidate()
        h.sim_tick()
        h.dut.itlb_invalidate()
        h.sim_tick()
        assert all(not e.valid for e in h.dut._state_entries)
        assert h.dut._state_recency_clock == 0

        # The TLB still translates (and refills) after the pulses.
        resp2 = translate(h, _sv39_req(itlb_req_txn_id=2,
                                       itlb_req_vaddr=vaddr,
                                       itlb_req_satp=satp))
        assert resp2.itlb_resp_txn_id == 2
        assert resp2.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert any(e.valid for e in h.dut._state_entries)


class TestITLBPostReset:
    def test_post_reset_state_is_clean(self):
        """A re-applied reset after traffic restores every piece of state
        (entries, recency counter/clock, both ring queues, walk engine, pending
        slots) and the DUT translates correctly from the clean state."""
        h, mem = make_itlb_harness(cfg_walk_latency=2)
        root = mem.alloc_page()
        satp = mk_satp(mode=8, asid=0, ppn=root >> 12)
        vaddr = (0x40000 << 12) | 0xABC
        map_page(mem, root, vaddr, leaf_ppn=0x800, r=1, x=1, a=1)

        resp = translate(h, _sv39_req(itlb_req_txn_id=1,
                                      itlb_req_vaddr=vaddr,
                                      itlb_req_satp=satp))
        assert resp.itlb_resp_fault == 0
        assert any(e.valid for e in h.dut._state_entries)
        assert h.dut._state_recency_clock > 0
        collect(h)

        h.sim_reset()
        # sim_reset's first combinational phase runs with the PRE-reset state,
        # so a response still sitting in the FIFO is delivered once more before
        # the reset commits; drop it.
        collect(h)
        dut = h.dut
        assert all(not e.valid for e in dut._state_entries)
        assert dut._state_recency_counter == [0] * dut._cfg_itlb_size
        assert dut._state_recency_clock == 0
        assert dut._state_walkq_count == 0
        assert dut._state_walkq_head == 0
        assert dut._state_walkq_tail == 0
        assert dut._state_respq_count == 0
        assert dut._state_respq_head == 0
        assert dut._state_respq_tail == 0
        assert not dut._state_walk.active
        assert not dut._state_walk.done
        assert dut._pending_req is None
        assert not dut._pending_invalidate

        # ...and the DUT works from the clean state: the mapping re-walks.
        reads_before = mem.read_count
        resp2 = translate(h, _sv39_req(itlb_req_txn_id=2,
                                       itlb_req_vaddr=vaddr,
                                       itlb_req_satp=satp))
        assert resp2.itlb_resp_txn_id == 2
        assert resp2.itlb_resp_paddr == (0x800 << 12) | 0xABC
        assert mem.read_count == reads_before + 3
