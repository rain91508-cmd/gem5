"""Block tests for ICacheV2CL (VIPT instruction cache).

Spec reference: docs/block_spec_cl/ICache_Block_Spec.md (2026-10-31 VIPT
restate); plan-set 2026-10-31-plan-set-icache-vipt.md rulings Q1-Q7.

Pinned behaviors (task test list):
  1. hit returns the requested window (window offset within the line) in
     2 cycles
  2. miss -> full-line mem fetch -> fill -> window response; the tag is the
     PHYSICAL tag (a synonym VA mapping to the same ptag HITS; a different
     ptag in the same set misses)
  3. coalescing: same translated line + same width -> one fetch, each waiter
     gets ITS OWN window; different widths -> two MSHRs, two fetches
  4. park + re-lookup: a late translation parks in the TWB; a fill landing
     while parked is seen by the re-lookup (fresh set read)
  5. translation fault -> mcause 12 + fault_addr = vaddr, no MSHR, cache
     still serves later requests
  6. execute-perm denial (!(perm & X)) -> fault 1
  7. memory error -> fault 1 to ALL coalesced waiters (own vaddrs), MSHR freed
  8. geometry: IndexWidth + BlockOffsetWidth > 12 is refused at construct
  9. flush type 0 / type 1 (matching ptag way only) / type 2 (range)
 10. backpressure: TWB-full and MSHR-full each deassert icache_req_ready;
     reassert when capacity frees
 11. PLRU victim order across a fill sequence
"""

import pytest

from .conftest import (
    await_resp,
    distinct_line,
    fill_cache_line,
    inject_fetch,
    inject_mem_resp,
    make_flush_req,
    make_icache_v2,
    make_icache_v2_harness,
    run,
    tick,
    window_of,
)


# Default test geometry (DEFAULT_CFG): 512 B / 2-way / 64 B line -> 4 sets.
# index = (vaddr >> 6) & 3, ptag = paddr >> 8.


def _map_translate(mapping, default=None):
    """translate_fn mapping vaddr -> paddr (identity by default)."""

    def fn(req):
        va = req.itlb_req_vaddr
        if va in mapping:
            return (mapping[va], 0, 0, 0x7)
        if default is not None:
            return default(req)
        return (va, 0, 0, 0x7)

    return fn


# ======================================================================
# 1. Hit path: correct window, 2-cycle latency
# ======================================================================


class TestHitWindow:
    def test_hit_returns_the_requested_window_in_two_cycles(self):
        """A sized hit returns the window at the request's in-line offset.

        The response arrives on the SECOND cycle (C0 accept/translate-issue,
        C1 lookup + respond) -- not before.
        """
        h = make_icache_v2_harness()
        line = distinct_line()
        fill_cache_line(h.dut, 0x1000, 0x1000, line, way=0)

        inject_fetch(h, txn_id=1, vaddr=0x1020, size=32)
        assert tick(h) == [], "hit responded before the translation arrived"

        resps = tick(h)
        assert len(resps) == 1
        r = resps[0]
        assert r.icache_resp_txn_id == 1
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == window_of(line, 0x1020, 32), (
            "response is not the upper window of the line at the request's "
            "own offset"
        )
        assert r.icache_resp_data == line >> (32 * 8)
        assert r.icache_resp_data != line, "a window request returned the line"

    def test_hit_returns_the_lower_window_too(self):
        """The lower window is the case a >> slip would pass: both halves."""
        h = make_icache_v2_harness()
        line = distinct_line()
        fill_cache_line(h.dut, 0x1000, 0x1000, line, way=0)

        inject_fetch(h, txn_id=2, vaddr=0x1000, size=32)
        r = await_resp(h, 2)
        assert r.icache_resp_data == window_of(line, 0x1000, 32)
        assert r.icache_resp_data == line & ((1 << (32 * 8)) - 1)


# ======================================================================
# 2. Miss -> fetch -> fill; tag stored as PTAG (synonym handling)
# ======================================================================


class TestMissFillPhysTag:
    def test_miss_fetches_the_full_line_and_answers_with_the_window(self):
        # 0x1000 -> PA 0x5000 (index 0, ptag 0x50)
        h = make_icache_v2_harness(translate_fn=_map_translate({0x1000: 0x5000}))
        line = distinct_line()

        inject_fetch(h, txn_id=1, vaddr=0x1000, size=32)
        run(h, 5)
        assert len(h.mem.reqs) == 1, "miss did not issue exactly one mem fetch"
        mreq = h.mem.reqs[0]
        assert mreq.mem_req_paddr == 0x5000
        assert mreq.mem_req_size == 64, "memory fetch is not a full line"

        inject_mem_resp(h, mshr_id=0, data=line)
        r = await_resp(h, 1)
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == window_of(line, 0x1000, 32), (
            "fill answered with the wrong window"
        )

    def test_synonym_va_hits_the_filled_line_and_other_ptag_misses(self):
        """Physical tag compare: VA 0x9000 (-> same PA) hits what 0x1000
        filled; VA 0x1100 (-> different PA, same set) misses."""
        h = make_icache_v2_harness(
            translate_fn=_map_translate(
                {0x1000: 0x5000, 0x9000: 0x5000, 0x1100: 0x5100}
            )
        )
        line = distinct_line()

        inject_fetch(h, txn_id=1, vaddr=0x1000, size=64)
        run(h, 5)
        inject_mem_resp(h, mshr_id=0, data=line)
        await_resp(h, 1)

        # Synonym: different VA, same translated PA -> must HIT.
        inject_fetch(h, txn_id=2, vaddr=0x9000, size=64)
        r = await_resp(h, 2)
        assert r.icache_resp_data == line
        assert len(h.mem.reqs) == 1, (
            "the synonym VA missed: the stored tag is not the physical tag"
        )

        # Same set (index 0), different physical tag -> must MISS.
        inject_fetch(h, txn_id=3, vaddr=0x1100, size=64)
        run(h, 5)
        assert len(h.mem.reqs) == 2, (
            "a different ptag in the same set hit the filled line"
        )


# ======================================================================
# 3. Coalescing: physical line + equal width
# ======================================================================


class TestCoalescing:
    def test_same_line_same_width_coalesces_to_one_fetch_with_own_windows(self):
        h = make_icache_v2_harness(
            translate_fn=_map_translate({0x1000: 0x5000, 0x9020: 0x5000})
        )
        line = distinct_line()

        inject_fetch(h, txn_id=1, vaddr=0x1000, size=32)
        tick(h)
        inject_fetch(h, txn_id=2, vaddr=0x9020, size=32)
        run(h, 5)

        assert len(h.mem.reqs) == 1, (
            "two misses to one physical line at one width did not coalesce"
        )

        inject_mem_resp(h, mshr_id=0, data=line)
        r1 = await_resp(h, 1)
        r2 = await_resp(h, 2)
        # Each waiter gets the window its OWN vaddr names (ADR-0052 D2).
        assert r1.icache_resp_data == window_of(line, 0x1000, 32)
        assert r2.icache_resp_data == window_of(line, 0x9020, 32)
        assert r1.icache_resp_data != r2.icache_resp_data, (
            "both waiters were answered with the same window"
        )

    def test_different_widths_do_not_coalesce(self):
        h = make_icache_v2_harness(translate_fn=_map_translate({0x1000: 0x5000}))

        inject_fetch(h, txn_id=3, vaddr=0x1000, size=32)
        tick(h)
        inject_fetch(h, txn_id=4, vaddr=0x1000, size=64)
        run(h, 6)

        assert len(h.mem.reqs) == 2, (
            "different requested widths shared one MSHR"
        )


# ======================================================================
# 4. Park + re-lookup (late translation, fresh set read)
# ======================================================================


class TestParkAndReLookup:
    def test_late_translation_parks_and_relookup_sees_the_fill(self):
        """Falsified by holding the set read: if the lookup were snapshotted
        at accept time, the parked request would miss the line that was
        filled while it waited."""
        h = make_icache_v2_harness(
            translate_fn=_map_translate({0x1000: 0x5000, 0x9000: 0x5000})
        )
        line = distinct_line()

        h.itlb.hold.add(1)
        inject_fetch(h, txn_id=1, vaddr=0x1000, size=64)
        run(h, 2)  # accepted; translation held -> request must park
        assert h.dut._twb_free_count() == h.dut._cfg_twb_size - 1, (
            "the untranslated request is not parked in the TWB"
        )
        assert len(h.mem.reqs) == 0, "lookup ran before the translation"

        # While it is parked, the very line it wants gets filled.
        inject_fetch(h, txn_id=2, vaddr=0x9000, size=64)
        run(h, 5)
        inject_mem_resp(h, mshr_id=0, data=line)
        await_resp(h, 2)

        # Now the late translation lands: the re-lookup must be fresh and
        # hit the filled line.
        assert h.itlb.release(1)
        r = await_resp(h, 1)
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == line
        assert len(h.mem.reqs) == 1, (
            "the parked request missed the line filled while it waited: the "
            "set read was not fresh at re-lookup"
        )

    def test_out_of_order_translations_are_matched_by_txn_id(self):
        h = make_icache_v2_harness()
        line = distinct_line()
        fill_cache_line(h.dut, 0x1000, 0x1000, line, way=0)
        fill_cache_line(h.dut, 0x1400, 0x1400, line ^ ((1 << 512) - 1), way=1)

        h.itlb.hold.update({1, 2})
        inject_fetch(h, txn_id=1, vaddr=0x1000, size=64)
        tick(h)
        inject_fetch(h, txn_id=2, vaddr=0x1400, size=64)
        run(h, 2)

        assert h.itlb.release(2)  # the LATE request answers FIRST
        r2 = await_resp(h, 2)
        assert h.itlb.release(1)
        r1 = await_resp(h, 1)

        assert r1.icache_resp_data == line
        assert r2.icache_resp_data == line ^ ((1 << 512) - 1), (
            "responses were not txn_id-matched (out of order translation)"
        )


# ======================================================================
# 5/6/7. Faults
# ======================================================================


class TestFaults:
    def test_translation_fault_is_mcause12_at_the_vaddr_without_mshr(self):
        def fn(req):
            if req.itlb_req_vaddr == 0x2000:
                return (0, 12, 0x2000, 0)
            return (req.itlb_req_vaddr, 0, 0, 0x7)

        h = make_icache_v2_harness(translate_fn=fn)
        line = distinct_line()
        fill_cache_line(h.dut, 0x1000, 0x1000, line, way=0)

        inject_fetch(h, txn_id=1, vaddr=0x2000)
        r = await_resp(h, 1)
        assert r.icache_resp_fault == 12
        assert r.icache_resp_fault_addr == 0x2000
        assert h.dut._state_mshr_free_count == h.dut._cfg_num_mshrs, (
            "a translation fault allocated an MSHR"
        )

        # The cache still serves later requests.
        inject_fetch(h, txn_id=2, vaddr=0x1000)
        r = await_resp(h, 2)
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == line

    def test_execute_perm_denied_is_fault_1(self):
        h = make_icache_v2_harness(
            translate_fn=lambda r: (r.itlb_req_vaddr, 0, 0, 0x3)  # R/W, no X
        )
        inject_fetch(h, txn_id=1, vaddr=0x1000)
        r = await_resp(h, 1)
        assert r.icache_resp_fault == 1
        assert r.icache_resp_fault_addr == 0x1000
        assert h.dut._state_mshr_free_count == h.dut._cfg_num_mshrs

    def test_memory_error_faults_all_coalesced_waiters_and_frees_the_mshr(self):
        h = make_icache_v2_harness(
            translate_fn=_map_translate({0x1000: 0x5000, 0x9020: 0x5000})
        )
        inject_fetch(h, txn_id=1, vaddr=0x1000, size=32)
        tick(h)
        inject_fetch(h, txn_id=2, vaddr=0x9020, size=32)
        run(h, 5)
        assert len(h.mem.reqs) == 1

        inject_mem_resp(h, mshr_id=0, data=0, error=True)
        r1 = await_resp(h, 1)
        r2 = await_resp(h, 2)
        assert r1.icache_resp_fault == 1
        assert r2.icache_resp_fault == 1
        # fault_addr = the faulting VA of EACH waiter.
        assert r1.icache_resp_fault_addr == 0x1000
        assert r2.icache_resp_fault_addr == 0x9020
        run(h, 1)  # let the MSHR free commit
        assert h.dut._state_mshr_free_count == h.dut._cfg_num_mshrs, (
            "MSHR not freed after a memory error"
        )


# ======================================================================
# 8. VIPT geometry refused at construct
# ======================================================================


class TestGeometry:
    def test_index_plus_offset_beyond_page_offset_is_refused(self):
        # 16KB / 2-way / 64B line -> 128 sets -> IndexWidth 7 + 6 = 13 > 12.
        with pytest.raises(ValueError):
            make_icache_v2(cfg_cache_size=16384)

    def test_the_boundary_configuration_is_accepted(self):
        # 8KB -> 64 sets -> 6 + 6 = 12 == PageOffsetWidth: legal.
        dut = make_icache_v2(cfg_cache_size=8192)
        assert dut._cfg_index_width + dut._cfg_block_offset_width == 12


# ======================================================================
# 9. Flush: type 0 / type 1 / type 2
# ======================================================================


def _flush(h, **kwargs):
    """Drive one flush request; return its flush_ack."""
    h.flush_src.pending = make_flush_req(flush_req_valid=True, **kwargs)
    acks = []
    for _ in range(30):
        h.sim_tick()
        acks.extend(h.flush_sink.pop_all())
        if acks:
            return acks[0]
    raise AssertionError("no flush_ack within 30 cycles")


class TestFlush:
    def test_type0_invalidates_everything(self):
        h = make_icache_v2_harness()
        line = distinct_line()
        fill_cache_line(h.dut, 0x1000, 0x1000, line, way=0)
        fill_cache_line(h.dut, 0x1040, 0x1040, line, way=0)

        ack = _flush(h, flush_req_type=0)
        assert ack.flush_ack is True

        # Both lines are gone: refetching them misses to memory.
        inject_fetch(h, txn_id=1, vaddr=0x1000)
        run(h, 5)
        inject_fetch(h, txn_id=2, vaddr=0x1040)
        run(h, 5)
        assert len(h.mem.reqs) == 2, "flush type 0 left valid lines behind"

    def test_type1_invalidates_only_the_matching_ptag_way(self):
        h = make_icache_v2_harness(
            translate_fn=_map_translate({0x1000: 0x5000, 0x1100: 0x5100})
        )
        line = distinct_line()
        # Same set (index 0), two ways, two physical tags.
        fill_cache_line(h.dut, 0x1000, 0x5000, line, way=0)  # ptag 0x50
        fill_cache_line(h.dut, 0x1100, 0x5100, line, way=1)  # ptag 0x51

        ack = _flush(h, flush_req_type=1, flush_req_vaddr=0x1000)
        assert ack.flush_ack is True

        # The way whose ptag matches the flush VA's translation is gone...
        inject_fetch(h, txn_id=1, vaddr=0x1000)
        run(h, 5)
        assert len(h.mem.reqs) == 1, "flush type 1 did not invalidate the way"

        # ...the other way of the same set survives.
        inject_fetch(h, txn_id=2, vaddr=0x1100)
        r = await_resp(h, 2)
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == line
        assert len(h.mem.reqs) == 1, "flush type 1 invalidated the wrong way"

    def test_type1_flush_translation_carries_the_vm_context(self):
        """Spec 1.7: the flush request's I-side VM context drives the VA->PA
        translation of a type 1/2 flush (not a bare default)."""
        h = make_icache_v2_harness(translate_fn=_map_translate({0x1000: 0x5000}))

        ack = _flush(
            h,
            flush_req_type=1,
            flush_req_vaddr=0x1000,
            flush_req_tid=1,
            flush_req_cur_priv=1,
            flush_req_satp=0x8000000000080123,
            flush_req_mxr=True,
            flush_req_sum=True,
            flush_req_v=True,
            flush_req_force_virt=True,
            flush_req_vsatp=0x8000000000080456,
            flush_req_hgatp=0x8000000000080789,
            flush_req_hade_m=True,
            flush_req_hade_h=True,
        )
        assert ack.flush_ack is True

        flush_reqs = [
            r
            for r in h.itlb.received
            if r.itlb_req_txn_id == h.dut._cfg_flush_txn_id
        ]
        assert len(flush_reqs) == 1, "type 1 flush must translate exactly once"
        t = flush_reqs[0]
        assert t.itlb_req_vaddr == 0x1000
        assert t.itlb_req_tid == 1
        assert t.itlb_req_cur_priv == 1
        assert t.itlb_req_satp == 0x8000000000080123
        assert t.itlb_req_mxr is True
        assert t.itlb_req_sum is True
        assert t.itlb_req_v is True
        assert t.itlb_req_force_virt is True
        assert t.itlb_req_vsatp == 0x8000000000080456
        assert t.itlb_req_hgatp == 0x8000000000080789
        assert t.itlb_req_hade_m is True
        assert t.itlb_req_hade_h is True

    def test_type2_range_invalidates_only_pages_in_the_range(self):
        h = make_icache_v2_harness(
            translate_fn=_map_translate({0x2000: 0x7000, 0x3000: 0x8000})
        )
        line = distinct_line()
        fill_cache_line(h.dut, 0x2000, 0x7000, line, way=0)  # page 0x2000
        fill_cache_line(h.dut, 0x3000, 0x8000, line, way=1)  # page 0x3000

        ack = _flush(
            h,
            flush_req_type=2,
            flush_req_vaddr=0x2000,
            flush_req_vaddr_end=0x3000,  # covers page 0x2000 only
        )
        assert ack.flush_ack is True

        inject_fetch(h, txn_id=1, vaddr=0x2000)
        run(h, 5)
        assert len(h.mem.reqs) == 1, "range flush did not invalidate page 0x2000"

        inject_fetch(h, txn_id=2, vaddr=0x3000)
        r = await_resp(h, 2)
        assert r.icache_resp_fault == 0
        assert r.icache_resp_data == line
        assert len(h.mem.reqs) == 1, "range flush invalidated a page outside it"


# ======================================================================
# 10. Backpressure
# ======================================================================


class TestBackpressure:
    def test_twb_full_deasserts_req_ready_and_reasserts_when_it_drains(self):
        h = make_icache_v2_harness()
        line = distinct_line()
        # Preload all 4 sets so released requests HIT (no MSHR needed).
        for i in range(4):
            va = 0x1000 + (i << 6)
            fill_cache_line(h.dut, va, va, line, way=0)

        h.itlb.hold_all = True
        for txn in range(1, h.dut._cfg_twb_size + 1):
            inject_fetch(h, txn_id=txn, vaddr=0x1000 + ((txn - 1) << 6))
            run(h, 2)  # accept tick + commit tick
            assert (
                h.dut._twb_free_count() == h.dut._cfg_twb_size - txn
            ), f"request {txn} did not park in the TWB"

        assert not h.dut.icache_from_fetch.rdy(), (
            "icache_req_ready stayed high with a full TWB"
        )

        # Reassert as capacity frees.
        assert h.itlb.release(1)
        run(h, 3)
        assert h.dut.icache_from_fetch.rdy(), (
            "icache_req_ready did not reassert when TWB capacity freed"
        )

    def test_mshr_full_deasserts_req_ready_and_reasserts_after_a_fill(self):
        h = make_icache_v2_harness()
        # Four distinct lines -> four MSHRs (no coalescing).
        vaddrs = [0x1000, 0x1100, 0x1200, 0x1300]
        for i, va in enumerate(vaddrs):
            assert h.dut.icache_from_fetch.rdy(), "ready dropped too early"
            inject_fetch(h, txn_id=i + 1, vaddr=va)
            run(h, 3)

        assert h.dut._state_mshr_free_count == 0
        assert not h.dut.icache_from_fetch.rdy(), (
            "icache_req_ready stayed high with all MSHRs allocated"
        )

        inject_mem_resp(h, mshr_id=0, data=distinct_line())
        run(h, 3)
        assert h.dut.icache_from_fetch.rdy(), (
            "icache_req_ready did not reassert after an MSHR freed"
        )


# ======================================================================
# 11. PLRU victim order
# ======================================================================


class TestPLRU:
    def test_fill_victim_order_is_plru(self):
        """With a 2-way tree: fills into one set take ways 0, 1, 0, ..."""
        h = make_icache_v2_harness()
        line = distinct_line()
        # Three lines sharing set 0 (index 0) with distinct physical tags.
        vaddrs = [0x1000, 0x1100, 0x1200]
        paddrs = [0x5000, 0x5100, 0x5200]
        h.itlb.translate_fn = _map_translate(dict(zip(vaddrs, paddrs)))

        for i, (va, pa) in enumerate(zip(vaddrs, paddrs)):
            inject_fetch(h, txn_id=i + 1, vaddr=va)
            run(h, 5)
            inject_mem_resp(h, mshr_id=0, data=line)
            await_resp(h, i + 1)
        run(h, 1)  # let the last fill commit

        tags = h.dut._state_tag_ptag[0]
        valid = h.dut._state_tag_valid[0]
        assert valid[0] and tags[0] == 0x52, (
            f"third fill did not evict way 0 (tags={tags})"
        )
        assert valid[1] and tags[1] == 0x51, (
            f"second fill did not land in way 1 (tags={tags})"
        )
