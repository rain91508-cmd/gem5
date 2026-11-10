"""PL2CacheCL MSHR / writeback / cbo / arbitration suite (plan T7 step 3:
P2-5x, P2-6x, P2-9x…P2-13x).  Spec coverage: PL2_Block_Spec.md §5.5, §5.6,
§3.7 (dual-trigger cbo table), §3.9, §3.10, §4.2 (I7), §6.3/§7.1 and
verification obligations 1/5/6/8/10/11 (I1/I6/I7, P8).
"""

import pytest

from .conftest import (
    Recorder,
    assert_one_unanswered_per_line,
    make_pl2,
    make_pl2_harness,
    mem_reqs,
    mshrs_in_use,
    nc_in_use,
    preload_line,
    push_q_in_use,
    run,
    small_cfg,
    wb_in_use,
)
from o3.interfaces.lsq_dcache_ifc import CboType, MemoryType
from o3.params import O3Params as P

L2 = P.L2_HIT_LAT  # 10
INVAL = CboType.INVAL.value
CLEAN = CboType.CLEAN.value
FLUSH = CboType.FLUSH.value


def _pat(h, line_addr):
    return h.mem.line_pattern(line_addr)


def _accept(h, rec, **kw):
    h.inject_load(**kw)
    rec.tick()
    assert h.load_src.pending is None
    return h.clock.tick


def _accept_store(h, rec, **kw):
    h.inject_store(**kw)
    rec.tick()
    assert h.store_src.pending is None
    return h.clock.tick


def _accept_ctrl(h, rec, **kw):
    h.inject_ctrl(**kw)
    rec.tick()
    assert h.ctrl_src.pending is None
    return h.clock.tick


# ======================================================================
# P2-5x: dirty eviction writeback (§5.5, I1/I6)
# ======================================================================


class TestP25EvictionWriteback:
    def test_p2_5a_dirty_victim_writes_back(self):
        """P2-5a (§5.5, I1/I6): a dirty victim is captured before the fill
        overwrites the way and produces exactly one 64B writeback."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        data_a = 0xA5A5A5A5A5A5A5A5
        preload_line(h, 0x1000, data_a, dirty=True, way=0)   # victim (PLRU)
        preload_line(h, 0x1040, _pat(h, 0x1040), dirty=False, way=1)
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x1080, size=8, idx=1, want_refill=False)
        rec.until(lambda r: len(r.load) == 1)
        reqs = mem_reqs(h)
        fills = [x for x in reqs if not x[1].is_write]
        wbs = [x for x in reqs if x[1].is_write]
        assert len(fills) == 1 and fills[0][1].paddr == 0x1080
        assert len(wbs) == 1, "exactly one writeback per dirty victim (I1)"
        (wt, wb) = wbs[0]
        assert wb.paddr == 0x1000 and wb.size == 64
        assert wb.data == data_a, "capture-before-overwrite (I6 field equality)"
        assert wt > fills[0][0], "capture at fill, issue afterwards"
        # The victim way now holds the new line.
        rec.tick()
        idx = h.dut._index_of(0x1080)
        assert h.dut._state_tag[idx][0] == h.dut._tag_of(0x1080)
        assert_one_unanswered_per_line(h)

    def test_p2_5b_clean_victim_no_memory_traffic(self):
        """P2-5b (§5.5): a clean victim is dropped with zero memory traffic."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, _pat(h, 0x1000), dirty=False, way=0)
        preload_line(h, 0x1040, _pat(h, 0x1040), dirty=False, way=1)
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x1080, size=8, idx=1, want_refill=False)
        rec.until(lambda r: len(r.load) == 1)
        assert [x for x in mem_reqs(h) if x[1].is_write] == []
        assert len(mem_reqs(h)) == 1

    def test_p2_5c_writeback_before_refill_same_line(self):
        """P2-5c (§5.5/§3.10(3), I6): re-requesting an evicted dirty line
        shows the writeback accepted BEFORE its refill, and the refill is
        not issued while the writeback is unanswered."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        data_a = 0x0BADF00DCAFEF00D
        preload_line(h, 0x1000, data_a, dirty=True, way=0)
        preload_line(h, 0x1040, _pat(h, 0x1040), dirty=False, way=1)
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x1080, size=8, idx=1, want_refill=False)
        rec.tick(4)  # C's fill at t5 -> install + WB capture commit at t6
        _accept(h, rec, phys_addr=0x1000, size=8, idx=2, want_refill=False)
        rec.until(lambda r: len(r.load) == 2, maxn=60)

        reqs = mem_reqs(h)
        wb = [x for x in reqs if x[1].is_write and x[1].paddr == 0x1000]
        refill = [x for x in reqs if not x[1].is_write and x[1].paddr == 0x1000]
        assert len(wb) == 1 and len(refill) == 1
        assert wb[0][1].data == data_a
        assert wb[0][0] < refill[0][0], "writeback-before-refill per line (I6)"
        # The refill waits until the writeback response is consumed.
        wb_resp_tick = [t for (t, r) in h.mem.resps if r.id == wb[0][1].id][0]
        assert refill[0][0] > wb_resp_tick, "FILL blocked while WB unanswered"
        assert_one_unanswered_per_line(h)


# ======================================================================
# P2-6x: cbo reactions + dual trigger (§5.6, §3.7, P8)
# ======================================================================


class TestP26CboReactions:
    def test_p2_6a_inval_drops_dirty_without_writeback(self):
        """P2-6a (§3.7 INVAL): dirty data is dropped with NO writeback
        (Zicbom-legal discard); queued pushes for the line are suppressed."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x5151515151515151, dirty=True, way=0)
        rec = Recorder(h)
        a = _accept_store(
            h, rec,
            phys_addr=0x1000, size=8, cbo_type=INVAL, idx=6,
            memory_type=MemoryType.CACHEABLE.value,
        )
        rec.until(lambda r: len(r.store) == 1)
        (st, resp) = rec.store[0]
        assert st == a + 1, "local drop committed next edge (judgment call 1)"
        assert resp.idx == 6 and resp.fault == 0
        assert mem_reqs(h) == [], "INVAL never writes back (P8)"
        rec.tick(3)
        assert h.dut._state_valid[h.dut._index_of(0x1000)][0] is False
        assert mshrs_in_use(h) == []
        assert rec.push == [] and push_q_in_use(h) == []

    def test_p2_6b_inval_suppresses_queued_push_and_releases_gates(self):
        """P2-6b (§3.6(4)/P8): a queued refill push for an invalidated line
        is dropped instead of sent; the stalled producers still complete
        (judgment call 2)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        a = _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=True)
        rec.tick(6)  # fill at 5; push queued (held)
        assert push_q_in_use(h), "push must be queued before the cbo"
        c = _accept_ctrl(h, rec, op=INVAL, line_addr=0x2000, tag=0x77)
        rec.until(lambda r: len(r.ack) == 1)
        assert rec.ack[0][1].tag == 0x77  # verbatim echo (§1.9)
        assert rec.ack[0][0] == c + 1
        assert push_q_in_use(h) == [], "queued push dropped (P8)"
        # The load response is NOT gated on the push (§3.4).
        rec.until(lambda r: len(r.load) == 1)
        assert rec.load[0][0] == a + L2
        h.push_sink.rdy_en = True
        rec.tick(5)
        assert rec.push == [], "suppressed push is never sent"
        rec.until(lambda r: not mshrs_in_use(h))

    def test_p2_6c_clean_writeback_keeps_line_valid(self):
        """P2-6c (§3.7 CLEAN): writeback iff dirty, line stays valid, ack
        only after the writeback is ACCEPTED on pl2_mem_req."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        data_a = 0xC1EA000D00C1EA00 & ((1 << 64) - 1)
        preload_line(h, 0x1000, data_a, dirty=True, way=0)
        rec = Recorder(h)
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1000, tag=0x55)
        rec.until(lambda r: len(r.ack) == 1)
        (at, ack) = rec.ack[0]
        assert ack.tag == 0x55
        wbs = [x for x in mem_reqs(h) if x[1].is_write]
        assert len(wbs) == 1
        (wt, wb) = wbs[0]
        assert wb.paddr == 0x1000 and wb.size == 64 and wb.data == data_a
        assert at == wt, "ack at writeback ACCEPT (§1.9/§3.7)"
        rec.tick()
        idx = h.dut._index_of(0x1000)
        assert h.dut._state_valid[idx][0] is True, "CLEAN keeps valid"
        assert h.dut._state_dirty[idx][0] is False, "CLEAN clears dirty"

    def test_p2_6d_flush_writeback_and_invalidate(self):
        """P2-6d (§3.7 FLUSH): writeback if dirty, then invalidate; queued
        pushes for the line are suppressed."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        data_a = 0xF1005EF1005EF100 & ((1 << 64) - 1)
        preload_line(h, 0x1000, data_a, dirty=True, way=0)
        rec = Recorder(h)
        _accept_ctrl(h, rec, op=FLUSH, line_addr=0x1000, tag=0x66)
        rec.until(lambda r: len(r.ack) == 1)
        assert rec.ack[0][1].tag == 0x66
        wbs = [x for x in mem_reqs(h) if x[1].is_write]
        assert len(wbs) == 1 and wbs[0][1].data == data_a
        rec.tick()
        idx = h.dut._index_of(0x1000)
        assert h.dut._state_valid[idx][0] is False
        assert h.dut._state_dirty[idx][0] is False

    def test_p2_6e_absent_line_completes_immediately(self):
        """P2-6e (§3.7): a command on an absent line completes with no
        memory traffic (idempotence)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        c = _accept_ctrl(h, rec, op=CLEAN, line_addr=0x5000, tag=0x11)
        rec.until(lambda r: len(r.ack) == 1)
        assert rec.ack[0][0] == c + 1
        a = _accept_store(
            h, rec,
            phys_addr=0x5080, size=8, cbo_type=INVAL, idx=3,
            memory_type=MemoryType.CACHEABLE.value,
        )
        rec.until(lambda r: len(r.store) == 1)
        assert rec.store[0][0] == a + 1
        assert mem_reqs(h) == []

    def test_p2_6f_idempotent_retrigger(self):
        """P2-6f (§3.7): re-triggering an applied op is a no-op — a second
        CLEAN produces no second writeback."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x1010101010101010, dirty=True, way=0)
        rec = Recorder(h)
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1000, tag=1)
        rec.until(lambda r: len(r.ack) == 1)
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1000, tag=2)
        rec.until(lambda r: len(r.ack) == 2)
        assert [t for (t, a) in rec.ack] and rec.ack[1][1].tag == 2
        assert len([x for x in mem_reqs(h) if x[1].is_write]) == 1
        _accept_ctrl(h, rec, op=INVAL, line_addr=0x1000, tag=3)
        rec.until(lambda r: len(r.ack) == 3)
        assert len([x for x in mem_reqs(h) if x[1].is_write]) == 1

    def test_p2_6g_maintenance_never_allocates_or_pushes(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x2020202020202020, dirty=True, way=0)
        rec = Recorder(h)
        _accept_store(
            h, rec,
            phys_addr=0x1000, size=8, cbo_type=FLUSH, idx=2,
            memory_type=MemoryType.CACHEABLE.value,
        )
        rec.until(lambda r: len(r.store) == 1)
        rec.tick(4)
        assert mshrs_in_use(h) == []
        assert nc_in_use(h) == []
        assert rec.push == [] and push_q_in_use(h) == []

    def test_p2_6h_invalid_ctrl_op_asserts(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.inject_ctrl(op=0, line_addr=0x1000, tag=1)
        with pytest.raises(AssertionError):
            run(h)

    def test_p2_6i_dual_trigger_same_reaction_table(self):
        """P2-6i (§3.7 dual trigger): the store-channel cbo_type and
        cache_ctrl_cmd drive ONE reaction table — CLEAN via each trigger
        produces identical writebacks on their own completion channels."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x3030303030303030, dirty=True, way=0)
        preload_line(h, 0x1040, 0x4040404040404040, dirty=True, way=1)
        rec = Recorder(h)
        _accept_store(
            h, rec,
            phys_addr=0x1000, size=8, cbo_type=CLEAN, idx=4,
            memory_type=MemoryType.CACHEABLE.value,
        )
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1040, tag=0x42)
        rec.until(lambda r: len(r.store) == 1 and len(r.ack) == 1)
        assert rec.ack[0][1].tag == 0x42
        wbs = {x[1].paddr: x[1].data for x in mem_reqs(h) if x[1].is_write}
        assert wbs == {
            0x1000: 0x3030303030303030,
            0x1040: 0x4040404040404040,
        }
        # Both lines still valid and clean.
        rec.tick()
        for la in (0x1000, 0x1040):
            idx = h.dut._index_of(la)
            for w in range(h.dut._cfg_assoc):
                if h.dut._state_tag[idx][w] == h.dut._tag_of(la):
                    assert h.dut._state_valid[idx][w]
                    assert h.dut._state_dirty[idx][w] is False


# ======================================================================
# P2-9x: L2_HIT_LAT timing contract (§4.2, I7)
# ======================================================================


class TestP29Timing:
    def test_p2_9a_hit_resp_exactly_accept_plus_lat(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        rec = Recorder(h)
        a = _accept(h, rec, phys_addr=0x3000, size=8, idx=5, want_refill=False)
        rec.tick(L2 - 1)  # up to accept + L2 - 1
        assert rec.load == [], "no response before accept + L2_HIT_LAT (I7)"
        rec.tick()
        assert len(rec.load) == 1
        assert rec.load[0][0] == a + L2, "hit at exactly accept + L2_HIT_LAT"

    def test_p2_9b_miss_resp_floored_at_accept_plus_lat(self):
        """Fast memory cannot beat the I7 floor: resp at accept+L2_HIT_LAT,
        not fill+1."""
        h = make_pl2_harness(mem_latency=1, **small_cfg())
        rec = Recorder(h)
        a = _accept(h, rec, phys_addr=0x2000, size=8, idx=5, want_refill=False)
        rec.until(lambda r: len(r.load) == 1)
        fill_tick = h.mem.resps[0][0]
        assert rec.load[0][0] == a + L2
        assert a + L2 > fill_tick + 1

    # test_p2_9c DELETED (dead-path deletion 2026-11-08, ruling Q3): its
    # property — a scalar-store completion gated on refill-push accept (P3)
    # — died with P3 (§3.4: store waiters retired; drain writes are
    # fire-and-forget with no response, §1.4; scalar completions are kind
    # 2/3 only and ride their own paths, test_p2_6x/test_p2_7c).

    def test_p2_9d_construct_enforces_lat_invariant(self):
        """I7 construct check: L2_HIT_LAT >= L1_HIT_LAT (§7.1)."""
        with pytest.raises(AssertionError):
            make_pl2(cfg_l2_hit_lat=0)
        dut = make_pl2(cfg_l2_hit_lat=P.L1_HIT_LAT)  # boundary is legal
        assert dut._cfg_l2_hit_lat == P.L1_HIT_LAT


# ======================================================================
# P2-10x: memory-port arbitration (§3.10)
# ======================================================================


class TestP210Arbitration:
    def test_p2_10a_one_request_per_cycle(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=False)
        _accept(h, rec, phys_addr=0x2080, size=8, idx=2, want_refill=False)
        _accept(h, rec, phys_addr=0x4000, size=4, idx=3,
                memory_type=MemoryType.NC.value, want_refill=False)
        _accept(h, rec, phys_addr=0x4040, size=4, idx=4,
                memory_type=MemoryType.NC.value, want_refill=False)
        rec.until(lambda r: len(r.load) == 4, maxn=80)
        ticks = [t for (t, _r) in mem_reqs(h)]
        assert len(ticks) == 4
        assert len(set(ticks)) == 4, "at most one pl2_mem_req per cycle"
        assert ticks == sorted(ticks)

    def test_p2_10b_round_robin_fairness(self):
        """P2-10b (§3.10(2)): with FILL and NCIO both backlogged, the
        round-robin grants each class a slot within any 3-cycle window."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=False)
        _accept(h, rec, phys_addr=0x4000, size=4, idx=3,
                memory_type=MemoryType.NC.value, want_refill=False)
        _accept(h, rec, phys_addr=0x2080, size=8, idx=2, want_refill=False)
        _accept(h, rec, phys_addr=0x4040, size=4, idx=4,
                memory_type=MemoryType.NC.value, want_refill=False)
        rec.until(lambda r: len(r.load) == 4, maxn=80)
        classes = [
            "NCIO" if r.size < 64 else "FILL"
            for (_t, r) in mem_reqs(h)
        ]
        assert "FILL" in classes and "NCIO" in classes
        # No class runs more than 2 consecutive grants while both pending.
        for i in range(len(classes) - 2):
            assert len(set(classes[i:i + 3])) > 1, f"starvation in {classes}"

    def test_p2_10c_wb_credit_priority(self):
        """P2-10c (§3.10(1)): at occupancy >= WB_PRIO_THRESHOLD the WB class
        wins the port outright — dirty writebacks drain before fills."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x0101010101010101, dirty=True, way=0)
        preload_line(h, 0x1040, 0x0202020202020202, dirty=True, way=1)
        h.mem.rdy_en = False  # stall the port to build WB occupancy
        rec = Recorder(h)
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1000, tag=1)
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1040, tag=2)
        _accept(h, rec, phys_addr=0x1080, size=8, idx=1, want_refill=False)
        _accept(h, rec, phys_addr=0x10C0, size=8, idx=2, want_refill=False)
        rec.tick(4)
        assert mem_reqs(h) == [], "no issue while the port is stalled"
        assert len(wb_in_use(h)) == 2
        h.mem.rdy_en = True
        rec.until(lambda r: len(r.ack) == 2 and len(r.load) == 2, maxn=80)
        first_two = [r for (_t, r) in mem_reqs(h)[:2]]
        assert all(r.is_write for r in first_two), (
            "WB credit priority: occupancy 2 >= threshold 2"
        )
        assert {r.paddr for r in first_two} == {0x1000, 0x1040}
        fills = [r for (_t, r) in mem_reqs(h) if not r.is_write]
        assert {r.paddr for r in fills} == {0x1080, 0x10C0}

    def test_p2_10d_wb_full_backpressures_cbo(self):
        """P2-10d: a full writeback buffer stalls new CLEAN captures (the
        trigger retries) and never overflows; nothing is lost on release."""
        cfg = small_cfg(cfg_pl2_size=512, cfg_assoc=8, cfg_num_wb_entries=2)
        h = make_pl2_harness(mem_latency=3, **cfg)
        lines = [0x1000 + 0x40 * i for i in range(8)]
        for (i, la) in enumerate(lines):
            preload_line(h, la, 0x100 * (i + 1), dirty=True, way=i)
        h.mem.rdy_en = False
        rec = Recorder(h)
        # Two CLEANs capture the only two writeback entries; the third is
        # held in the accept slot (its reaction retries each cycle).
        for i in range(3):
            h.inject_ctrl(op=CLEAN, line_addr=lines[i], tag=i + 1)
            rec.tick()
        assert len(wb_in_use(h)) == 2
        assert h.dut._pending_ctrl_cmd is not None, "trigger held (backpressure)"
        assert h.dut.cache_ctrl_cmd.rdy() is False
        assert mem_reqs(h) == []
        h.mem.rdy_en = True
        for i in range(3, 8):
            while h.ctrl_src.pending is not None:
                rec.tick()
            h.inject_ctrl(op=CLEAN, line_addr=lines[i], tag=i + 1)
            rec.tick()
        rec.until(lambda r: len(r.ack) == 8, maxn=200)
        assert len([x for x in mem_reqs(h) if x[1].is_write]) == 8
        assert sorted(a.tag for (_t, a) in rec.ack) == list(range(1, 9))


# ======================================================================
# P2-11x: accept-side backpressure (§3.2/§2.5)
# ======================================================================


class TestP211Backpressure:
    def test_p2_11a_mshr_full_backpressure_no_loss(self):
        """P2-11a: MSHR exhaustion deasserts intake rdy(); held requests
        retry and all complete without loss."""
        h = make_pl2_harness(mem_latency=3, **small_cfg(cfg_num_mshrs=2))
        rec = Recorder(h)
        lines = [0x2000 + 0x80 * i for i in range(6)]
        saw_stall = False
        for (i, la) in enumerate(lines):
            for _ in range(40):
                if h.load_src.pending is None:
                    break
                if not h.dut.l1d_pl2_load_req.rdy():
                    saw_stall = True
                rec.tick()
            h.inject_load(phys_addr=la, size=8, idx=i, want_refill=False)
            rec.tick()
            if not h.dut.l1d_pl2_load_req.rdy():
                saw_stall = True
        assert saw_stall, "expected intake backpressure with 2 MSHRs"
        rec.until(lambda r: len(r.load) == 6, maxn=120)
        assert sorted(m.idx for (_t, m) in rec.load) == list(range(6))
        rec.until(lambda r: not mshrs_in_use(h), maxn=40)

    def test_p2_11b_nc_slot_full_backpressure_no_loss(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg(cfg_num_nc_slots=2))
        rec = Recorder(h)
        for i in range(5):
            for _ in range(40):
                if h.load_src.pending is None:
                    break
                rec.tick()
            h.inject_load(
                phys_addr=0x4000 + 0x40 * i, size=4, idx=i,
                memory_type=MemoryType.NC.value, want_refill=False,
            )
            rec.tick()
        assert not h.dut.l1d_pl2_load_req.rdy(), "NC slots exhausted"
        rec.until(lambda r: len(r.load) == 5, maxn=80)
        assert sorted(m.idx for (_t, m) in rec.load) == list(range(5))
        rec.tick(2)  # slot frees commit at the next edge
        assert nc_in_use(h) == []

    def test_p2_11c_mem_resp_slot_and_resting_rdy(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        assert h.dut.pl2_mem_resp.rdy() is True
        assert h.dut.l1d_pl2_load_req.rdy() is True
        assert h.dut.l1d_pl2_store_req.rdy() is True
        assert h.dut.cache_ctrl_cmd.rdy() is True
        assert h.dut._pending_mem_resp is None


# ======================================================================
# P2-12x: fault propagation (§3.9)
# ======================================================================


class TestP212Faults:
    def test_p2_12a_fill_error_faults_all_load_waiters(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        h.mem.fail_next = 1
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1,
                want_refill=True, cflow_hint=21)
        _accept(h, rec, phys_addr=0x2008, size=4, idx=2, cflow_hint=22)
        rec.until(lambda r: len(r.load) == 2, maxn=60)
        for (_t, m) in rec.load:
            assert m.fault == 1 and m.data == 0
        assert rec.load[0][1].cflow_hint == 21
        assert rec.load[1][1].cflow_hint == 22
        assert rec.push == [], "faulted fill: no install, no push (§3.9)"
        rec.tick(3)
        assert push_q_in_use(h) == []
        for row in h.dut._state_valid:
            for v in row:
                assert v is False
        rec.until(lambda r: not mshrs_in_use(h), maxn=30)

    # test_p2_12b DELETED (dead-path deletion 2026-11-08, ruling Q3): a
    # scalar-store waiter's fill-error fault response died with P3 (§3.4:
    # store waiters retired).  The surviving fill-error shape for store-
    # class fetch-merges is the sticky debug flag with no install and no
    # response — superseded by test_p2_17e (§3.5 kind 1 / §3.9).

    def test_p2_12c_nc_error_faults_single_response(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        h.mem.fail_next = 1
        _accept(h, rec, phys_addr=0x4000, size=4, idx=1,
                memory_type=MemoryType.NC.value, want_refill=False)
        rec.until(lambda r: len(r.load) == 1)
        assert rec.load[0][1].fault == 1 and rec.load[0][1].data == 0
        h.mem.fail_next = 1
        _accept_store(h, rec, phys_addr=0x4040, size=8, idx=2,
                      memory_type=MemoryType.IO.value)
        rec.until(lambda r: len(r.store) == 1)
        assert rec.store[0][1].fault == 1

    def test_p2_12d_wb_error_sets_sticky_flag_and_continues(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x1000, 0x1111111111111111, dirty=True, way=0)
        rec = Recorder(h)
        h.mem.fail_next = 1  # the writeback is the next request
        _accept_ctrl(h, rec, op=CLEAN, line_addr=0x1000, tag=9)
        rec.until(lambda r: len(r.ack) == 1, maxn=40)
        assert rec.ack[0][1].tag == 9, "ack does not wait for the response"
        rec.until(lambda r: h.dut._state_wb_err_sticky, maxn=20)
        assert wb_in_use(h) == [], "writeback still retires (§3.9)"
        # Flow continues afterwards.
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=False)
        rec.until(lambda r: len(r.load) == 1, maxn=40)
        assert rec.load[0][1].fault == 0


# ======================================================================
# P2-13x: reset + validation (§6.3/§7.1)
# ======================================================================


class TestP213ResetValidation:
    def test_p2_13a_reset_state_census(self):
        dut = make_pl2()
        for row in dut._state_valid:
            for v in row:
                assert v is False
        for row in dut._state_dirty:
            for v in row:
                assert v is False
        for row in dut._state_tag:
            assert all(t == 0 for t in row)
        for row in dut._state_data:
            assert all(d == 0 for d in row)
        assert all(b == 0 for b in dut._state_repl_bits)
        assert all(not m.valid for m in dut._state_mshr)
        assert all(not w.valid for w in dut._state_wb_buf)
        assert all(not n.valid for n in dut._state_nc_slot)
        assert all(not p.valid for p in dut._state_push_q)
        assert all(not t.valid for t in dut._state_resp_tok)
        assert dut._state_mem_id_alloc == 0
        assert dut._state_wb_err_sticky is False
        assert dut._state_cycle == 0
        assert dut.l1d_pl2_load_req.rdy() is True
        assert dut.l1d_pl2_store_req.rdy() is True
        assert dut.pl2_mem_resp.rdy() is True
        assert dut.cache_ctrl_cmd.rdy() is True

    def test_p2_13b_first_access_misses(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=False)
        rec.until(lambda r: len(r.load) == 1, maxn=40)
        assert len(mem_reqs(h)) == 1, "first access against empty array misses"
        assert mem_reqs(h)[0][1].is_write is False

    def test_p2_13c_geometry_validation(self):
        with pytest.raises(AssertionError):
            make_pl2(cfg_pl2_size=3072, cfg_assoc=8)  # 6 sets: not pow2
        with pytest.raises(AssertionError):
            make_pl2(cfg_pl2_size=128, cfg_assoc=3)  # assoc not pow2
        with pytest.raises(AssertionError):
            make_pl2(cfg_pl2_size=192, cfg_assoc=2)  # size mismatch
        with pytest.raises(AssertionError):
            make_pl2(cfg_num_mshrs=3)
        with pytest.raises(AssertionError):
            make_pl2(cfg_num_mshrs=1)  # below the >= 2 floor
        with pytest.raises(AssertionError):
            make_pl2(cfg_num_wb_entries=3)
        with pytest.raises(AssertionError):
            make_pl2(cfg_num_nc_slots=3)
        with pytest.raises(AssertionError):
            make_pl2(cfg_push_queue_depth=5)
        with pytest.raises(AssertionError):
            make_pl2(cfg_max_waiters=3)  # must cover a full-cycle intake
        with pytest.raises(AssertionError):
            make_pl2(cfg_cache_line_width=32)
        # Default (real) geometry constructs: 512 KiB / 8-way / 64B.
        from pymtl3 import DefaultPassGroup

        from o3.pl2_cache_cl import PL2CacheCL

        dut = PL2CacheCL()
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        assert dut._cfg_num_sets == 1024


# ======================================================================
# Gap G3 (acceptance-round ruling Q2a; plan-set §Test-plan item 8,
# PL2 §3.5 kind 1 / §3.7 FLUSH, I1): N drain writes merged into ONE line
# make it dirty ONCE — on its departure (cbo.flush) exactly ONE 64B
# writeback memory request leaves, carrying all N merged stores' bytes.
# ======================================================================


class TestGapG3MergedDrainWriteback:
    def test_gap_g3_n_drain_writes_one_line_single_writeback(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        way = preload_line(h, 0x1000, _pat(h, 0x1000), dirty=False, way=0)
        preload_line(h, 0x1040, _pat(h, 0x1040), dirty=False, way=1)
        rec = Recorder(h)
        # N = 3 drain writes (merged stores) to ONE line, disjoint bytes.
        merged = _pat(h, 0x1000)
        for i in range(3):
            mask = 0xFF << (8 * (2 * i))  # bytes 2i..2i+1
            data = ((0xA0 + i) << (8 * (2 * i))) | (
                (0xB0 + i) << (8 * (2 * i + 1))
            )
            _accept_store(
                h, rec,
                phys_addr=0x1000, size=64, data=0,
                line_data=data, line_mask=mask,
            )
            merged = h.dut._merge_masked(merged, mask, data)
        rec.tick()
        idx = h.dut._index_of(0x1000)
        assert h.dut._state_dirty[idx][way] is True, "merged once, dirty once"
        assert h.dut._state_data[idx][way] == merged
        assert mem_reqs(h) == [], "drain-write hits issue no memory traffic"
        # cbo.flush: exactly ONE 64B writeback for the N stores.
        _accept_ctrl(h, rec, op=FLUSH, line_addr=0x1000, tag=7)
        rec.until(lambda r: len(r.ack) == 1, maxn=40)
        wbs = [x for x in mem_reqs(h) if x[1].is_write]
        assert len(wbs) == 1, "exactly ONE writeback for N merged stores (I1)"
        (_wt, wb) = wbs[0]
        assert wb.paddr == 0x1000 and wb.size == 64
        assert wb.data == merged, "the writeback carries all N merged stores"
        assert len(mem_reqs(h)) == 1, "no fetch and no second writeback"
