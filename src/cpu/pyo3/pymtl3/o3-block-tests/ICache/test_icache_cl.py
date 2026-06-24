"""Tests for ICacheCL top-level component.

Spec reference: /home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/ICache_Block_Spec.md
"""

import pytest

from .conftest import (
    make_fetch_req,
    make_flush_req,
    make_icache,
    make_icache_harness,
    make_itlb_resp,
    make_mem_resp,
)

from o3.icache_cl import (
    FAULT_MEMORY_ERROR,
    FAULT_NONE,
    FAULT_PAGE_FAULT,
    FAULT_PERM_DENIED,
    INVALID_MSHR_ID,
)
from o3.interfaces.icache_flush_ifc import (
    FLUSH_INVALIDATE_ALL,
    FLUSH_INVALIDATE_BY_RANGE,
    FLUSH_INVALIDATE_BY_VA,
)


def _line_base(vaddr, line_width=64):
    return vaddr & ~(line_width - 1)


def _tick(harness):
    """Advance one cycle and return responses produced this cycle."""
    harness.sim_tick()
    return harness.resp_sink.pop_all()


def _inject_fetch(harness, txn_id, vaddr, tid=0):
    """Schedule a fetch request for the next cycle."""
    req = make_fetch_req(
        icache_req_valid=True,
        icache_req_vaddr=vaddr,
        icache_req_tid=tid,
        icache_req_txn_id=txn_id,
    )
    harness.fetch_src.pending = req


def _inject_mem_resp(harness, mshr_id, data, error=False):
    resp = make_mem_resp(
        mem_resp_valid=True,
        mem_resp_data=data,
        mem_resp_mshr_id=mshr_id,
        mem_resp_error=error,
    )
    harness.mem_resp_src.pending = resp


def _inject_itlb_resp(harness, mshr_id, paddr, fault=0, perm=0x7):
    resp = make_itlb_resp(
        itlb_resp_valid=True,
        itlb_resp_mshr_id=mshr_id,
        itlb_resp_paddr=paddr,
        itlb_resp_fault=fault,
        itlb_resp_perm=perm,
    )
    harness.itlb_resp_src.pending = resp


def _inject_flush(harness, **kwargs):
    req = make_flush_req(**kwargs)
    harness.flush_src.pending = req


def _fill_cache_line(dut, vaddr, data, way=0, perm=0x7):
    """Manually preload a cache line (used for hit tests)."""
    index = dut._extract_index(vaddr)
    vtag = dut._extract_vtag(vaddr)
    dut._state_tag_vtag[index][way] = vtag
    dut._state_tag_valid[index][way] = True
    dut._state_tag_perm[index][way] = perm
    dut._state_data[index][way] = data


# ======================================================================
# I-1: Construction and initial state
# ======================================================================


class TestICacheConstruction:
    """I-1 through I-10: construction and reset tests."""

    def test_i0_default_construction(self):
        """I-1: ICacheCL constructs with default parameters."""
        dut = make_icache()
        assert dut is not None

    def test_i2_derived_parameters(self):
        """I-2: Derived parameters are computed correctly (Spec Section 2.1)."""
        dut = make_icache(cfg_cache_size=256, cfg_assoc=2, cfg_cache_line_width=64)
        assert dut._cfg_num_sets == 2
        assert dut._cfg_index_width == 1
        assert dut._cfg_block_offset_width == 6
        assert dut._cfg_vtag_width == 57  # 64 - 1 - 6

    def test_i3_initial_tag_array_invalid(self):
        """I-3: All cache tag valid bits are False after reset (Spec Section 6.6)."""
        dut = make_icache()
        for st in range(dut._cfg_num_sets):
            for way in range(dut._cfg_assoc):
                assert dut._state_tag_valid[st][way] is False

    def test_i4_initial_plru_zero(self):
        """I-4: PLRU state is zero after reset (Spec Section 6.6)."""
        dut = make_icache()
        for st in range(dut._cfg_num_sets):
            assert dut._state_repl_bits[st] == 0

    def test_i5_initial_mshr_free(self):
        """I-5: All MSHRs are free after reset (Spec Section 6.6)."""
        dut = make_icache(cfg_num_mshrs=4)
        for m in dut._state_mshr:
            assert m.valid is False
        assert dut._state_mshr_free_count == 4

    def test_i6_initial_response_queue_empty(self):
        """I-6: Response queue is empty after reset."""
        dut = make_icache()
        assert dut._state_resp_queue_count == 0

    def test_i7_initial_asid_zero(self):
        """I-7: Per-thread ASID is zero after reset (Spec Section 6.6)."""
        dut = make_icache(cfg_max_threads=2)
        for t in range(dut._cfg_max_threads):
            assert dut._state_asid[t] == 0

    def test_i8_initial_flush_inactive(self):
        """I-8: Flush is not in progress after reset."""
        dut = make_icache()
        assert dut._state_flush_in_progress is False

    def test_i9_custom_cache_size(self):
        """I-9: Construction with custom cache size and associativity."""
        dut = make_icache(cfg_cache_size=512, cfg_assoc=4)
        assert dut._cfg_num_sets == 2
        assert dut._cfg_assoc == 4

    def test_i10_custom_mshr_config(self):
        """I-10: Construction with custom MSHR and waiter counts."""
        dut = make_icache(cfg_num_mshrs=8, cfg_max_waiters=16)
        assert dut._cfg_num_mshrs == 8
        assert dut._cfg_max_waiters == 16


# ======================================================================
# I-11: Cache hit path
# ======================================================================


class TestCacheHit:
    """I-11 through I-15: VIVT cache hit tests."""

    def test_i11_single_hit(self):
        """I-11: Cache hit returns data with no fault (Spec Section 3.1)."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000
        data = 0xAABBCCDD_EEFF0011
        _fill_cache_line(dut, vaddr, data)

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_txn_id == 1
        assert resps[0].icache_resp_data == data
        assert resps[0].icache_resp_fault == FAULT_NONE

    def test_i12_multiple_hits_same_cycle(self):
        """I-12: Multiple hits in different sets are independent."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr0 = 0x1000
        vaddr1 = 0x1040  # different set in 2-set cache
        _fill_cache_line(dut, vaddr0, 0x1111)
        _fill_cache_line(dut, vaddr1, 0x2222)

        _inject_fetch(harness, txn_id=1, vaddr=vaddr0)
        resps = _tick(harness)
        assert len(resps) == 1
        assert resps[0].icache_resp_data == 0x1111

        _inject_fetch(harness, txn_id=2, vaddr=vaddr1)
        resps = _tick(harness)
        assert len(resps) == 1
        assert resps[0].icache_resp_data == 0x2222

    def test_i13_hit_updates_plru(self):
        """I-13: Cache hit updates PLRU state (Spec Section 3.7)."""
        harness = make_icache_harness(cfg_assoc=2)
        dut = harness.dut
        vaddr = 0x1000
        _fill_cache_line(dut, vaddr, 0x1234, way=0)
        _fill_cache_line(dut, vaddr + 0x1000, 0x5678, way=1)

        initial_plru = dut._state_repl_bits[dut._extract_index(vaddr)]
        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # PLRU state commit is visible after next @update_ff
        updated_plru = dut._state_repl_bits[dut._extract_index(vaddr)]

        assert updated_plru != initial_plru

    def test_i14_hit_does_not_allocate_mshr(self):
        """I-14: Cache hit does not allocate an MSHR."""
        harness = make_icache_harness()
        dut = harness.dut
        _fill_cache_line(dut, 0x1000, 0x1234)

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs

    def test_i15_miss_after_hit_line_invalidated(self):
        """I-15: After invalidation, previously-hit line becomes a miss."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000
        _fill_cache_line(dut, vaddr, 0x1234)
        dut._state_tag_valid[dut._extract_index(vaddr)][0] = False

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        # Should allocate MSHR for miss
        assert dut._state_mshr_free_count == dut._cfg_num_mshrs - 1


# ======================================================================
# I-16: Cache miss / memory fill
# ======================================================================


class TestCacheMissFill:
    """I-16 through I-25: cache miss, memory fetch, and fill tests."""

    def test_i16_miss_allocates_mshr(self):
        """I-16: Cache miss allocates an MSHR (Spec Section 3.4)."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs - 1
        m = dut._state_mshr[0]
        assert m.valid is True
        assert m.itlb_hit is True
        assert m.num_waiters == 1
        assert m.waiters[0] == 1

    def test_i17_miss_issues_memory_request(self):
        """I-17: MSHR allocation leads to a memory request (Spec Section 3.5)."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        # Memory request is issued in the cycle after allocation
        _tick(harness)

        assert len(harness.mem.reqs) == 1
        req = harness.mem.reqs[0]
        assert req.mem_req_paddr == _line_base(vaddr + 0x1000)
        assert req.mem_req_size == 64
        assert req.mem_req_mshr_id == 0

    def test_i18_fill_completes_miss(self):
        """I-18: Memory response fills cache and returns data (Spec Section 3.6)."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000
        fill_data = 0xDEADBEEF_CAFE0000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=fill_data)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_txn_id == 1
        assert resps[0].icache_resp_data == fill_data
        assert resps[0].icache_resp_fault == FAULT_NONE

    def test_i19_fill_writes_cache(self):
        """I-19: Fill writes the cache line so a subsequent request hits."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000
        fill_data = 0xBADC0FFE_E

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=fill_data)
        _tick(harness)

        _inject_fetch(harness, txn_id=2, vaddr=vaddr)
        resps = _tick(harness)
        assert len(resps) == 1
        assert resps[0].icache_resp_data == fill_data

    def test_i20_miss_frees_mshr_after_fill(self):
        """I-20: MSHR is freed after cache fill (Spec Section 3.6)."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0x1234)
        _tick(harness)
        _tick(harness)

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs


# ======================================================================
# I-26: MSHR coalescing
# ======================================================================


class TestMSHRCoalescing:
    """I-26 through I-30: coalescing tests (Spec Section 3.4 / 5.5)."""

    def test_i26_two_requests_same_line_coalesce(self):
        """I-26: Two misses to the same line coalesce into one MSHR."""
        harness = make_icache_harness()
        dut = harness.dut
        base = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=base)
        _tick(harness)
        _inject_fetch(harness, txn_id=2, vaddr=base + 4)
        _tick(harness)
        _tick(harness)  # coalesce state committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs - 1
        m = next(m for m in dut._state_mshr if m.valid)
        assert m.num_waiters == 2
        assert m.waiters[0] == 1
        assert m.waiters[1] == 2

    def test_i27_coalesced_waiters_both_respond(self):
        """I-27: One fill responds to all coalesced waiters."""
        harness = make_icache_harness()
        dut = harness.dut
        base = 0x1000
        fill_data = 0xCAFEBABE

        _inject_fetch(harness, txn_id=1, vaddr=base)
        _tick(harness)
        _inject_fetch(harness, txn_id=2, vaddr=base + 4)
        _tick(harness)
        _tick(harness)  # issue memory request

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=fill_data)
        resps = _tick(harness)

        txn_ids = {r.icache_resp_txn_id for r in resps}
        assert txn_ids == {1, 2}
        for r in resps:
            assert r.icache_resp_data == fill_data

    def test_i28_different_lines_allocate_separate_mshrs(self):
        """I-28: Misses to different lines allocate separate MSHRs."""
        harness = make_icache_harness(cfg_num_mshrs=4)
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _inject_fetch(harness, txn_id=2, vaddr=0x2000)
        _tick(harness)
        _tick(harness)  # second MSHR allocation committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs - 2

    def test_i29_coalesce_only_same_line(self):
        """I-29: Requests to different lines do not coalesce."""
        harness = make_icache_harness(cfg_num_mshrs=4)
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _inject_fetch(harness, txn_id=2, vaddr=0x2000)
        _tick(harness)
        _tick(harness)  # second MSHR allocation committed

        valid_mshrs = [m for m in dut._state_mshr if m.valid]
        assert len(valid_mshrs) == 2
        for m in valid_mshrs:
            assert m.num_waiters == 1


# ======================================================================
# I-31: ITLB fault and permission
# ======================================================================


class TestITLBFault:
    """I-31 through I-35: ITLB fault tests (Spec Section 3.1 / 5.4)."""

    def test_i31_translation_fault_response(self):
        """I-31: ITLB fault produces fault response (Spec Section 3.1)."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (vaddr + 0x1000, FAULT_PAGE_FAULT, 0x7)
        )
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_txn_id == 1
        assert resps[0].icache_resp_fault == FAULT_PAGE_FAULT

    def test_i32_permission_denied_no_execute(self):
        """I-32: Page without execute permission faults (Spec Section 3.1)."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (vaddr + 0x1000, 0, 0x3)  # R/W but no X
        )
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_fault == FAULT_PERM_DENIED

    def test_i33_fault_does_not_allocate_mshr(self):
        """I-33: Fault responses do not allocate MSHRs."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (vaddr + 0x1000, FAULT_PAGE_FAULT, 0x7)
        )
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs

    def test_i34_hit_permission_denied(self):
        """I-34: Cache hit with stored non-execute permission faults."""
        harness = make_icache_harness()
        dut = harness.dut
        _fill_cache_line(dut, 0x1000, 0x1234, perm=0x3)  # R/W but no X

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_fault == FAULT_PERM_DENIED


# ======================================================================
# I-36: External ITLB miss / PTW
# ======================================================================


class TestExternalITLBMiss:
    """I-36 through I-40: external ITLB miss and late response tests."""

    def test_i36_itlb_miss_allocates_ptw_mshr(self):
        """I-36: ITLB miss allocates a PTW-waiting MSHR."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (None, 0, 0)
        )
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        m = next(m for m in dut._state_mshr if m.valid)
        assert m.itlb_hit is False
        assert m.issued is False
        assert m.vaddr == vaddr

    def test_i37_itlb_late_response_retrys_miss(self):
        """I-37: Late ITLB response turns PTW MSHR into a normal miss."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (None, 0, 0)
        )
        dut = harness.dut
        vaddr = 0x1000
        paddr = 0x80001000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        mshr_id = next(i for i, m in enumerate(dut._state_mshr) if m.valid)
        _inject_itlb_resp(harness, mshr_id=mshr_id, paddr=paddr)
        _tick(harness)
        _tick(harness)  # late ITLB translation committed

        m = dut._state_mshr[mshr_id]
        assert m.itlb_hit is True
        assert m.paddr == paddr
        assert m.issued is False

    def test_i38_itlb_late_fault_responds(self):
        """I-38: Late ITLB fault responds to waiters and frees MSHR."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (None, 0, 0)
        )
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        mshr_id = next(i for i, m in enumerate(dut._state_mshr) if m.valid)
        _inject_itlb_resp(harness, mshr_id=mshr_id, paddr=0, fault=FAULT_PAGE_FAULT)
        resps = _tick(harness)
        _tick(harness)  # MSHR free committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs
        assert len(resps) == 1
        assert resps[0].icache_resp_fault == FAULT_PAGE_FAULT

    def test_i39_itlb_late_perm_denied(self):
        """I-39: Late ITLB response without execute permission faults."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (None, 0, 0)
        )
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        mshr_id = next(i for i, m in enumerate(dut._state_mshr) if m.valid)
        _inject_itlb_resp(harness, mshr_id=mshr_id, paddr=0x80001000, perm=0x3)
        resps = _tick(harness)
        _tick(harness)  # MSHR free committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs
        assert len(resps) == 1
        assert resps[0].icache_resp_fault == FAULT_PERM_DENIED

    def test_i40_ptw_then_fill(self):
        """I-40: Full PTW miss -> late ITLB response -> memory fill -> response."""
        harness = make_icache_harness(
            itlb_lookup_fn=lambda vaddr: (None, 0, 0)
        )
        dut = harness.dut
        vaddr = 0x1000
        paddr = 0x80001000
        fill_data = 0xF00D1234

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)  # MSHR allocation committed

        mshr_id = next(i for i, m in enumerate(dut._state_mshr) if m.valid)
        _inject_itlb_resp(harness, mshr_id=mshr_id, paddr=paddr)
        _tick(harness)
        _tick(harness)  # late ITLB translation committed, memory request issued
        _tick(harness)  # memory request state committed

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=fill_data)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_data == fill_data
        assert resps[0].icache_resp_fault == FAULT_NONE


# ======================================================================
# I-41: Flush / invalidate
# ======================================================================


class TestFlush:
    """I-41 through I-50: flush/invalidate tests (Spec Section 3.8)."""

    def test_i41_flush_all_invalidates_everything(self):
        """I-41: Flush all invalidates every cache line."""
        harness = make_icache_harness()
        dut = harness.dut
        _fill_cache_line(dut, 0x1000, 0x1)
        _fill_cache_line(dut, 0x2000, 0x2)

        _inject_flush(
            harness,
            flush_req_valid=True,
            flush_req_type=FLUSH_INVALIDATE_ALL,
        )
        _tick(harness)
        _tick(harness)  # flush invalidation committed

        for st in range(dut._cfg_num_sets):
            for way in range(dut._cfg_assoc):
                assert dut._state_tag_valid[st][way] is False

    def test_i42_flush_all_ack(self):
        """I-42: Flush all produces a flush acknowledge."""
        harness = make_icache_harness()

        _inject_flush(
            harness,
            flush_req_valid=True,
            flush_req_type=FLUSH_INVALIDATE_ALL,
        )
        _tick(harness)

        acks = harness.flush_sink.pop_all()
        assert len(acks) == 1
        assert acks[0].flush_ack is True

    def test_i43_flush_by_va_invalidates_match(self):
        """I-43: Flush by VA invalidates matching tag."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr = 0x1000
        _fill_cache_line(dut, vaddr, 0x1)

        _inject_flush(
            harness,
            flush_req_valid=True,
            flush_req_type=FLUSH_INVALIDATE_BY_VA,
            flush_req_vaddr=vaddr,
        )
        _tick(harness)
        _tick(harness)  # flush invalidation committed

        index = dut._extract_index(vaddr)
        for way in range(dut._cfg_assoc):
            assert dut._state_tag_valid[index][way] is False

    def test_i44_flush_by_va_preserves_unrelated(self):
        """I-44: Flush by VA does not touch unrelated lines."""
        harness = make_icache_harness()
        dut = harness.dut
        vaddr0 = 0x1000
        vaddr1 = 0x2000
        _fill_cache_line(dut, vaddr0, 0x1)
        _fill_cache_line(dut, vaddr1, 0x2)

        _inject_flush(
            harness,
            flush_req_valid=True,
            flush_req_type=FLUSH_INVALIDATE_BY_VA,
            flush_req_vaddr=vaddr0,
        )
        _tick(harness)

        index1 = dut._extract_index(vaddr1)
        assert any(dut._state_tag_valid[index1][way] for way in range(dut._cfg_assoc))

    def test_i45_flush_by_range(self):
        """I-45: Flush by range invalidates lines in the range."""
        harness = make_icache_harness()
        dut = harness.dut
        _fill_cache_line(dut, 0x1000, 0x1)
        _fill_cache_line(dut, 0x2000, 0x2)
        _fill_cache_line(dut, 0x3000, 0x3)

        _inject_flush(
            harness,
            flush_req_valid=True,
            flush_req_type=FLUSH_INVALIDATE_BY_RANGE,
            flush_req_vaddr=0x0800,
            flush_req_vaddr_end=0x2800,
        )
        _tick(harness)

        # Lines at 0x1000 and 0x2000 are in range; 0x3000 is not
        for vaddr in (0x1000, 0x2000):
            index = dut._extract_index(vaddr)
            for way in range(dut._cfg_assoc):
                if dut._state_tag_vtag[index][way] == dut._extract_vtag(vaddr):
                    assert dut._state_tag_valid[index][way] is False

        index3 = dut._extract_index(0x3000)
        assert any(dut._state_tag_valid[index3][way] for way in range(dut._cfg_assoc))


# ======================================================================
# I-46: PLRU replacement
# ======================================================================


class TestPLRU:
    """I-46 through I-50: pseudo-LRU tests (Spec Section 3.7)."""

    def test_i46_plru_replace_initial(self):
        """I-46: Initial PLRU replacement selects way 0."""
        dut = make_icache(cfg_assoc=2)
        dut._state_repl_bits[0] = 0
        assert dut._plru_replace(0) == 0

    def test_i47_plru_replace_after_access(self):
        """I-47: Accessing way 0 makes way 1 the next victim."""
        dut = make_icache(cfg_assoc=2)
        dut._state_repl_bits[0] = 0
        dut._plru_update(0, 0)
        assert dut._plru_replace(0) == 1

    def test_i48_fill_uses_plru_victim(self):
        """I-48: Cache fill uses PLRU-selected victim way."""
        harness = make_icache_harness(cfg_assoc=2)
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)
        _tick(harness)  # memory request state committed

        victim = dut._plru_replace(dut._extract_index(vaddr))
        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0xABCD)
        _tick(harness)
        _tick(harness)  # cache fill committed

        index = dut._extract_index(vaddr)
        assert dut._state_tag_valid[index][victim] is True
        assert dut._state_data[index][victim] == 0xABCD

    def test_i49_plru_updates_on_fill(self):
        """I-49: Fill updates PLRU to point away from the new way."""
        harness = make_icache_harness(cfg_assoc=2)
        dut = harness.dut
        vaddr = 0x1000

        _inject_fetch(harness, txn_id=1, vaddr=vaddr)
        _tick(harness)
        _tick(harness)
        _tick(harness)  # memory request state committed

        index = dut._extract_index(vaddr)
        victim = dut._plru_replace(index)
        before = dut._state_repl_bits[index]
        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0xABCD)
        _tick(harness)
        _tick(harness)  # cache fill and PLRU update committed
        after = dut._state_repl_bits[index]

        assert after != before
        assert dut._plru_replace(index) != victim


# ======================================================================
# I-51: Backpressure
# ======================================================================


class TestBackpressure:
    """I-51 through I-55: backpressure tests (Spec Section 3.9)."""

    def test_i51_ready_after_reset(self):
        """I-51: icache_from_fetch is ready after reset."""
        harness = make_icache_harness()
        assert harness.dut.icache_from_fetch.rdy() is True

    def test_i52_not_ready_when_mshr_full(self):
        """I-52: icache_from_fetch deasserts ready when all MSHRs are full."""
        harness = make_icache_harness(cfg_num_mshrs=1)
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        # MSHR allocated but not yet freed
        assert dut.icache_from_fetch.rdy() is False

    def test_i53_ready_after_mshr_freed(self):
        """I-53: icache_from_fetch reasserts ready after MSHR is freed."""
        harness = make_icache_harness(cfg_num_mshrs=1)
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0x1234)
        _tick(harness)
        _tick(harness)  # MSHR free committed

        assert dut.icache_from_fetch.rdy() is True


# ======================================================================
# I-56: Memory error
# ======================================================================


class TestMemoryError:
    """I-56 through I-60: memory error handling tests (Spec Section 3.6)."""

    def test_i56_memory_error_fault(self):
        """I-56: Memory response with error returns fault to waiter."""
        harness = make_icache_harness()
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0, error=True)
        resps = _tick(harness)

        assert len(resps) == 1
        assert resps[0].icache_resp_fault == FAULT_MEMORY_ERROR

    def test_i57_memory_error_frees_mshr(self):
        """I-57: Memory error response frees the MSHR."""
        harness = make_icache_harness()
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0, error=True)
        _tick(harness)
        _tick(harness)  # MSHR free committed

        assert dut._state_mshr_free_count == dut._cfg_num_mshrs

    def test_i58_memory_error_does_not_fill_cache(self):
        """I-58: Memory error does not write the cache line."""
        harness = make_icache_harness()
        dut = harness.dut

        _inject_fetch(harness, txn_id=1, vaddr=0x1000)
        _tick(harness)
        _tick(harness)

        mshr_id = harness.mem.reqs[0].mem_req_mshr_id
        _inject_mem_resp(harness, mshr_id=mshr_id, data=0xDEAD, error=True)
        _tick(harness)

        for st in range(dut._cfg_num_sets):
            for way in range(dut._cfg_assoc):
                assert dut._state_tag_valid[st][way] is False


# ======================================================================
# I-61: Miscellaneous interface checks
# ======================================================================


class TestInterface:
    """I-61 through I-65: interface existence and type checks."""

    def test_i61_fetch_request_port(self):
        """I-61: icache_from_fetch is a CalleeIfcCL."""
        from pymtl3.dsl.Connectable import CalleeIfcCL

        dut = make_icache()
        assert isinstance(dut.icache_from_fetch, CalleeIfcCL)

    def test_i62_fetch_response_port(self):
        """I-62: icache_to_fetch is a CallerIfcCL."""
        from pymtl3.dsl.Connectable import CallerIfcCL

        dut = make_icache()
        assert isinstance(dut.icache_to_fetch, CallerIfcCL)

    def test_i63_itlb_ports(self):
        """I-63: ITLB request/response ports exist."""
        from pymtl3.dsl.Connectable import CalleeIfcCL, CallerIfcCL

        dut = make_icache()
        assert isinstance(dut.itlb_req, CallerIfcCL)
        assert isinstance(dut.itlb_resp, CalleeIfcCL)

    def test_i64_memory_ports(self):
        """I-64: Memory request/response ports exist."""
        from pymtl3.dsl.Connectable import CalleeIfcCL, CallerIfcCL

        dut = make_icache()
        assert isinstance(dut.mem_req, CallerIfcCL)
        assert isinstance(dut.mem_resp, CalleeIfcCL)

    def test_i65_flush_ports(self):
        """I-65: Flush request/ack ports exist."""
        from pymtl3.dsl.Connectable import CalleeIfcCL, CallerIfcCL

        dut = make_icache()
        assert isinstance(dut.flush_req, CalleeIfcCL)
        assert isinstance(dut.flush_ack, CallerIfcCL)
