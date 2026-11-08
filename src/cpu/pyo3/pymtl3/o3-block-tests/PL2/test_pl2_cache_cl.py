"""PL2CacheCL §5 data-flow suite (plan T7 step 2: P2-1x…P2-4x, P2-7x,
P2-8x).  Spec coverage: PL2_Block_Spec.md §5.1–§5.4, §5.7, §5.8 and
verification obligations 2/3/4/7/9 (I2/I3/I4/I5, P3/P4, backpressure).

Tick arithmetic (mem_latency=3 default): a request accepted at tick A
issues its memory request at A+1, sees the fill at A+4, pushes at A+5, and
responds at max(fill+1, A+L2_HIT_LAT) = A+10 (I7).
"""

import pytest

from .conftest import (
    L1DPL2LoadReq,
    Recorder,
    assert_one_unanswered_per_line,
    make_pl2_harness,
    mem_reqs,
    mshrs_in_use,
    nc_in_use,
    preload_line,
    push_q_in_use,
    run,
    small_cfg,
)
from o3.interfaces.lsq_dcache_ifc import MemoryType
from o3.params import O3Params as P

L2 = P.L2_HIT_LAT  # 10


def _pat(h, line_addr):
    return h.mem.line_pattern(line_addr)


def _accept(h, rec, **kw):
    """Inject a load and tick until the source has delivered it.

    Returns the accept tick."""
    h.inject_load(**kw)
    rec.tick()
    assert h.load_src.pending is None, "request not accepted"
    return h.clock.tick


def _accept_store(h, rec, **kw):
    h.inject_store(**kw)
    rec.tick()
    assert h.store_src.pending is None, "store not accepted"
    return h.clock.tick


# ======================================================================
# P2-1x: load miss -> fill -> push -> resp (spec §5.1, I2/I3)
# ======================================================================


class TestP21LoadMissFlow:
    def test_p2_1a_load_miss_fill_push_resp(self):
        """P2-1a (§5.1): one MSHR waiter, one 64B fill, byte-exact push,
        cflow_hint echo, resp at max(fill+1, A+L2_HIT_LAT)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        a = _accept(
            h, rec,
            phys_addr=0x2000, size=8, idx=3, is_frag1=False,
            want_refill=True, cflow_hint=7,
        )
        # MSHR committed at the next edge with the waiter's own fields (I2).
        rec.tick()
        ms = mshrs_in_use(h)
        assert len(ms) == 1
        m = ms[0]
        assert m.access_class == 0  # CLS_LOAD
        assert m.num_waiters == 1
        w = m.waiters[0]
        assert (w.idx, w.is_frag1, w.cflow_hint, w.want_refill) == (3, False, 7, True)

        # Exactly one line fill on the mem port (§5.1 step 2).
        rec.until(lambda r: len(mem_reqs(h)) == 1)
        (mt, req) = mem_reqs(h)[0]
        assert req.size == 64 and req.is_write is False
        assert req.paddr == 0x2000
        assert req.memory_type == MemoryType.CACHEABLE.value
        assert mt == a + 1

        # Push carries the byte-exact post-fill line (I3 field equality).
        rec.until(lambda r: len(r.push) == 1)
        (pt, push) = rec.push[0]
        assert push.line_addr == 0x2000
        assert push.line_data == _pat(h, 0x2000)
        fill_tick = h.mem.resps[0][0]
        assert pt == fill_tick + 1  # push enqueued in the fill cycle

        # Response at the I7 floor (fast fill cannot beat accept+L2_HIT_LAT).
        rec.until(lambda r: len(r.load) == 1)
        (rt, resp) = rec.load[0]
        assert rt == a + L2 == max(fill_tick + 1, a + L2)
        assert resp.idx == 3 and resp.is_frag1 is False
        assert resp.cflow_hint == 7  # per-waiter echo (G-41)
        assert resp.fault == 0
        assert resp.data == h.dut._extract_bytes(_pat(h, 0x2000), 0, 8)

        # MSHR frees after resp_issued + push_done.
        rec.until(lambda r: not mshrs_in_use(h))
        assert_one_unanswered_per_line(h)

    def test_p2_1b_miss_resp_uses_fill_term_when_slow(self):
        """P2-1b (§5.1/§4.2): with a slow memory the issue cycle is
        fill+1 (the fill term of max(fill+1, A+L2_HIT_LAT))."""
        h = make_pl2_harness(mem_latency=20, **small_cfg())
        rec = Recorder(h)
        a = _accept(
            h, rec,
            phys_addr=0x2000, size=8, idx=1, want_refill=True,
        )
        rec.until(lambda r: len(r.load) == 1)
        fill_tick = h.mem.resps[0][0]
        (rt, _resp) = rec.load[0]
        assert rt == fill_tick + 1
        assert rt > a + L2  # the fill term dominates

    def test_p2_1c_load_miss_want_refill_false_no_push(self):
        """P2-1c (§5.1): a miss with want_refill=False fills PL2 and
        responds but pushes nothing (push only on request)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2040, size=8, idx=6, want_refill=False)
        rec.until(lambda r: len(r.load) == 1)
        rec.tick(3)
        assert rec.push == []
        assert push_q_in_use(h) == []
        # PL2 still holds the line (a later access hits).
        assert any(
            w for row in h.dut._state_valid for w in row
        )


# ======================================================================
# P2-2x: coalesced misses (spec §5.2, I5)
# ======================================================================


class TestP22CoalescedMisses:
    def test_p2_2a_load_load_coalesce(self):
        """P2-2a (§5.2): same-line load misses coalesce into ONE MSHR;
        each waiter keeps its own idx/cflow_hint/want_refill; ONE push."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        a1 = _accept(
            h, rec,
            phys_addr=0x2000, size=8, idx=1, want_refill=True, cflow_hint=11,
        )
        a2 = _accept(
            h, rec,
            phys_addr=0x2008, size=4, idx=2, is_frag1=True,
            want_refill=True, cflow_hint=22,
        )
        assert a2 == a1 + 1
        rec.tick()
        ms = mshrs_in_use(h)
        assert len(ms) == 1, "same-class same-line must coalesce (I5)"
        m = ms[0]
        assert m.num_waiters == 2
        assert (m.waiters[0].idx, m.waiters[0].cflow_hint) == (1, 11)
        assert (m.waiters[1].idx, m.waiters[1].cflow_hint) == (2, 22)
        assert m.waiters[1].is_frag1 is True
        assert m.push_needed is True

        rec.until(lambda r: len(r.load) == 2 and len(r.push) == 1)
        assert len(mem_reqs(h)) == 1, "one memory transaction for the line"
        # ONE push (want_refill dedup, §5.2 step 2).
        assert len(rec.push) == 1
        assert rec.push[0][1].line_data == _pat(h, 0x2000)

        # Per-waiter I7 floors: A at a1+L2, B at a2+L2.
        by_idx = {m2.idx: (t, m2) for (t, m2) in rec.load}
        assert by_idx[1][0] == a1 + L2
        assert by_idx[2][0] == a2 + L2
        assert by_idx[1][1].cflow_hint == 11
        assert by_idx[2][1].cflow_hint == 22
        assert by_idx[1][1].data == h.dut._extract_bytes(
            _pat(h, 0x2000), 0, 8
        )
        assert by_idx[2][1].data == h.dut._extract_bytes(
            _pat(h, 0x2000), 8, 4
        )
        rec.until(lambda r: not mshrs_in_use(h))
        assert_one_unanswered_per_line(h)

    def test_p2_2b_store_to_load_mshr_line_serialized(self):
        """P2-2b (§5.2 step 3): a store on a LOAD-MSHR line does NOT
        coalesce — it allocates a second (STORE) MSHR whose fetch waits
        for the first to retire; the pushed line carries the store."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=True)
        _accept_store(
            h, rec,
            phys_addr=0x2008, size=2, data=0xAAAA, idx=5,
            want_refill=True,
        )
        rec.tick()
        ms = mshrs_in_use(h)
        assert len(ms) == 2, "cross-class must not coalesce (I5)"
        assert {m.access_class for m in ms} == {0, 1}

        rec.until(lambda r: len(r.load) == 1 and len(r.store) == 1, maxn=120)
        rec.until(lambda r: len(r.push) >= 1, maxn=40)
        # Serialized memory traffic: second fill issued after the first
        # response (one outstanding transaction per line, I5).
        assert len(mem_reqs(h)) == 2
        first_resp_tick = h.mem.resps[0][0]
        assert mem_reqs(h)[1][0] > first_resp_tick
        assert_one_unanswered_per_line(h)

        # The STORE-class push carries the fetched line + merged bytes.
        merged = h.dut._merge_bytes(_pat(h, 0x2000), 8, 2, 0xAAAA)
        assert any(p.line_data == merged for (_t, p) in rec.push)
        # Store completion after its push accept (P3 gate).
        push_ticks = [t for (t, p) in rec.push if p.line_data == merged]
        store_tick = rec.store[0][0]
        assert store_tick >= push_ticks[0]

    def test_p2_2c_staged_load_coalesces_never_overlay_fill_line(self):
        """P2-2c (§5.2 / I3 / R3 fresh-view): LOAD-class waiter bytes must
        NEVER overlay a line.  Three same-line load coalesces staged in the
        fill cycle must not phantom-merge their unpopulated waiter `data`
        (§2.2: waiter `data` is "STORE class only ... ignored for LOAD";
        ADR 0044 F4-20: a read carries no write data) into the fill line:
        every loaded byte must equal the fill data, and the install / refill
        push must be byte-exact (regression pin for the rv64ui-p-lhu
        tohost=9 phantom merge)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        la = 0x2000
        # W allocates the LOAD-class MSHR (committed before the fill cycle).
        a = _accept(
            h, rec,
            phys_addr=la + 0x00, size=8, idx=1, want_refill=True,
            cflow_hint=1,
        )
        rec.tick(3)  # stamps a+1..a+3; the fill (mem resp) lands next tick
        assert h.mem.resps == [], "fill must not have arrived yet"
        # Three same-line loads accepted in ONE cycle (the TB's 3 read
        # ports): gray-box Layer-1 intake-slot fill — the InputSource is
        # single-slot (test_pl2_peek pokes the same slots).  Each coalesces
        # into the committed LOAD MSHR as a same-tick staged coalesce; the
        # fill resolves in the SAME cycle (intake < fill, §3.11).
        same_line = [
            (la + 0x04, 2, 2),  # (phys_addr, size, idx) — the lhu shape
            (la + 0x08, 8, 3),
            (la + 0x18, 4, 4),
        ]
        for i, (pa, sz, idx) in enumerate(same_line):
            h.dut._pending_load_reqs[i] = L1DPL2LoadReq(
                phys_addr=pa, size=sz, idx=idx, want_refill=True,
                cflow_hint=idx,
            )
        rec.tick()  # the fill cycle: 3 staged coalesces + fill resolve
        assert len(h.mem.resps) == 1, "fill must resolve in this cycle"
        assert h.mem.resps[0][0] == a + 4  # §5.1 tick arithmetic

        pat = h.mem.line_pattern(la)
        rec.until(lambda r: len(r.load) == 4)
        # Every loaded byte equals the FILL data, not zero (F4-20).
        by_idx = {m2.idx: (t, m2) for (t, m2) in rec.load}
        for (pa, sz, idx) in [(la, 8, 1)] + same_line:
            exp = h.dut._extract_bytes(pat, pa & 63, sz)
            assert by_idx[idx][1].data == exp, (
                f"load idx={idx} must read fill data {exp:#x}, got "
                f"{by_idx[idx][1].data:#x} (phantom load-waiter merge)"
            )
        # I3: the refill push carries the byte-exact post-fill line —
        # fill data, NO load-waiter bytes.
        assert len(rec.push) == 1
        (pt, push) = rec.push[0]
        assert push.line_addr == la
        assert push.line_data == pat, (
            "refill push must carry pure fill data: load waiter bytes must "
            "never overlay a line (I3/R3)"
        )
        # The committed line is byte-exact (fresh-view / peek §1.12).
        assert h.dut.peek_line(la) == pat
        rec.until(lambda r: not mshrs_in_use(h))
        assert_one_unanswered_per_line(h)


# ======================================================================
# P2-3x: store miss -> fetch -> merge -> push -> complete (§5.3, P3/I3)
# ======================================================================


class TestP23StoreMiss:
    def test_p2_3a_store_miss_fetch_merge_push_complete(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        a = _accept_store(
            h, rec,
            phys_addr=0x2010, size=4, data=0xDEADBEEF, idx=9,
            want_refill=True,
        )
        rec.tick()
        ms = mshrs_in_use(h)
        assert len(ms) == 1 and ms[0].access_class == 1  # CLS_STORE
        rec.until(lambda r: len(r.push) == 1 and len(r.store) == 1)
        (pt, push) = rec.push[0]
        expected = h.dut._merge_bytes(_pat(h, 0x2010), 0x10, 4, 0xDEADBEEF)
        assert push.line_addr == 0x2010 & ~63  # line address (§0.1)
        assert push.line_data == expected, "push must be post-merge (I3)"
        fill_tick = h.mem.resps[0][0]
        assert pt == fill_tick + 1
        # Store resp only after merge + push ACCEPT (§3.4 / P1).
        (st, resp) = rec.store[0]
        assert st >= pt
        assert resp.idx == 9 and resp.fault == 0
        assert st == max(fill_tick + 1, a + L2)
        # The install is dirty (store merged).
        rec.tick()
        idx = h.dut._index_of(0x2010)
        assert any(h.dut._state_dirty[idx])
        rec.until(lambda r: not mshrs_in_use(h))

    def test_p2_3b_store_completion_waits_for_push_accept(self):
        """P2-3b (§5.3/§5.8): with pl2_refill_push backpressured the store
        completion stalls at the pipeline exit until the push is accepted."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        a = _accept_store(
            h, rec,
            phys_addr=0x2010, size=8, data=0x1234, idx=2, want_refill=True,
        )
        # Long past the I7 floor: no push, no completion.
        rec.tick(a + L2 + 4 - h.clock.tick)
        assert rec.push == []
        assert rec.store == [], "store must wait for push acceptance (P3)"
        assert push_q_in_use(h), "push must be queued, not dropped"
        assert mshrs_in_use(h), "MSHR stalls in PUSH_PENDING (§5.8)"
        assert mshrs_in_use(h)[0].state == 3  # ST_PUSH_PENDING

        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 1 and len(r.store) == 1)
        (pt, _p) = rec.push[0]
        (st, _s) = rec.store[0]
        assert st >= pt
        assert st >= a + L2, "I7 floor still holds after release"
        rec.until(lambda r: not mshrs_in_use(h))


# ======================================================================
# P2-4x: store hit merge, want_refill=False (§5.4, P4 policy)
# ======================================================================


class TestP24StoreHit:
    def test_p2_4a_store_hit_no_push_when_no_refill(self):
        """P2-4a (§5.4): store hit with want_refill=False merges (dirty=1),
        responds at exactly accept+L2_HIT_LAT, and pushes NOTHING."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        way = preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        rec = Recorder(h)
        a = _accept_store(
            h, rec,
            phys_addr=0x3000, size=8, data=0x1122334455667788, idx=4,
            want_refill=False,
        )
        rec.until(lambda r: len(r.store) == 1)
        (st, resp) = rec.store[0]
        assert st == a + L2  # hit at exactly accept + L2_HIT_LAT (I7)
        assert resp.idx == 4 and resp.fault == 0
        assert rec.push == [], "no push when want_refill=False (§5.4)"
        assert push_q_in_use(h) == []
        # Merge committed at N+1 (§4.2 S0) and the line is dirty (I8).
        rec.tick()
        idx = h.dut._index_of(0x3000)
        assert h.dut._state_dirty[idx][way] is True
        assert h.dut._state_data[idx][way] == h.dut._merge_bytes(
            _pat(h, 0x3000), 0, 8, 0x1122334455667788
        )
        assert mem_reqs(h) == []

    def test_p2_4b_store_hit_want_refill_pushes_post_merge(self):
        """P2-4b (§3.5 hit + want_refill): the refresh push carries the
        post-merge line and gates the response on its acceptance."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        rec = Recorder(h)
        a = _accept_store(
            h, rec,
            phys_addr=0x3004, size=4, data=0xAABBCCDD, idx=8,
            want_refill=True,
        )
        rec.until(lambda r: len(r.push) == 1 and len(r.store) == 1)
        (pt, push) = rec.push[0]
        expected = h.dut._merge_bytes(_pat(h, 0x3000), 4, 4, 0xAABBCCDD)
        assert push.line_data == expected, "hit refresh push is post-merge (I3)"
        (st, _resp) = rec.store[0]
        assert st >= pt, "response gated on push accept (§3.5)"
        assert st >= a + L2


# ======================================================================
# P2-7x: NC/IO one-shot (§5.7, I4/P5)
# ======================================================================


class TestP27Uncached:
    def test_p2_7a_nc_load_one_shot(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(
            h, rec,
            phys_addr=0x4000, size=4, idx=2, cflow_hint=33,
            memory_type=MemoryType.NC.value, want_refill=False,
        )
        rec.until(lambda r: len(r.load) == 1)
        assert len(mem_reqs(h)) == 1
        (mt, req) = mem_reqs(h)[0]
        assert req.paddr == 0x4000  # exact access address
        assert req.size == 4  # access-sized (I4)
        assert req.is_write is False
        assert req.memory_type == MemoryType.NC.value
        (rt, resp) = rec.load[0]
        assert resp.idx == 2 and resp.cflow_hint == 33
        assert resp.fault == 0
        assert resp.data == h.dut._extract_bytes(_pat(h, 0x4000), 0, 4)
        rec.tick(5)
        assert rec.push == [], "NC/IO never pushes (I4)"
        assert mshrs_in_use(h) == [], "no MSHR for NC/IO (I4)"
        assert nc_in_use(h) == [], "slot freed after the single response"
        # No array mutation (I4 state census).
        for row in h.dut._state_valid:
            for v in row:
                assert v is False
        assert mem_reqs(h)[0][1].id == mem_reqs(h)[0][1].id  # single txn

    def test_p2_7b_io_identical_to_nc(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(
            h, rec,
            phys_addr=0x4040, size=8, idx=1, cflow_hint=5,
            memory_type=MemoryType.IO.value, want_refill=False,
        )
        rec.until(lambda r: len(r.load) == 1)
        assert len(mem_reqs(h)) == 1
        (_mt, req) = mem_reqs(h)[0]
        assert req.size == 8 and req.is_write is False
        assert req.memory_type == MemoryType.IO.value
        assert len(rec.load) == 1 and rec.push == []
        assert mshrs_in_use(h) == []

    def test_p2_7c_nc_store_one_shot(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept_store(
            h, rec,
            phys_addr=0x4080, size=8, data=0xFEEDFACECAFEBABE, idx=7,
            memory_type=MemoryType.NC.value, want_refill=False,
        )
        rec.until(lambda r: len(r.store) == 1)
        assert len(mem_reqs(h)) == 1
        (_mt, req) = mem_reqs(h)[0]
        assert req.is_write is True and req.size == 8
        assert req.paddr == 0x4080
        assert req.data == 0xFEEDFACECAFEBABE
        assert rec.store[0][1].fault == 0
        rec.tick(5)
        assert rec.push == [] and mshrs_in_use(h) == []
        # The write landed in the backing store (byte-exact).
        line = h.mem.mem[0x4080 & ~63]
        got = (line >> (8 * (0x4080 & 63))) & ((1 << 64) - 1)
        assert got == 0xFEEDFACECAFEBABE

    def test_p2_7d_nc_with_want_refill_asserts(self):
        """I4 intake assertion: want_refill must be False for NC/IO."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.inject_load(
            phys_addr=0x4000, size=4, idx=1,
            memory_type=MemoryType.NC.value, want_refill=True,
        )
        with pytest.raises(AssertionError):
            run(h)


# ======================================================================
# P2-8x: refill-push backpressure (§5.8)
# ======================================================================


class TestP28PushBackpressure:
    def test_p2_8a_held_push_stalls_mshr_not_load_resp(self):
        """P2-8a (§5.8): a held pl2_refill_push.rdy() stalls MSHR
        retirement but NOT the load response (responses are not gated on
        push acceptance, §3.4)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        a = _accept(
            h, rec,
            phys_addr=0x2000, size=8, idx=1, want_refill=True,
        )
        rec.until(lambda r: len(r.load) == 1)
        assert rec.load[0][0] == a + L2
        assert rec.push == []
        assert push_q_in_use(h), "push waits in the queue (never dropped)"
        ms = mshrs_in_use(h)
        assert len(ms) == 1 and ms[0].state == 3  # ST_PUSH_PENDING
        assert ms[0].push_needed and not ms[0].push_done

        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 1)
        assert rec.push[0][1].line_data == _pat(h, 0x2000)
        rec.until(lambda r: not mshrs_in_use(h))

    def test_p2_8b_upsert_absorbs_repeated_pushes(self):
        """P2-8b (§2.3 upsert): repeated refresh pushes of one line share a
        single queue entry; the sent content is the newest post-merge."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        a1 = _accept_store(
            h, rec,
            phys_addr=0x3000, size=4, data=0xAAAA5555, idx=1, want_refill=True,
        )
        a2 = _accept_store(
            h, rec,
            phys_addr=0x3004, size=4, data=0x11112222, idx=2, want_refill=True,
        )
        rec.tick(3)
        q = [p for p in push_q_in_use(h) if p.line_addr == 0x3000]
        assert len(q) == 1, "upsert keeps one entry per line (§2.3)"
        assert rec.push == [] and rec.store == []
        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 1 and len(r.store) == 2)
        expected = h.dut._merge_bytes(
            h.dut._merge_bytes(_pat(h, 0x3000), 0, 4, 0xAAAA5555),
            4, 4, 0x11112222,
        )
        assert rec.push[0][1].line_data == expected
        # Both completions gated on the single accept, each on its own
        # per-waiter I7 floor.
        by_idx = {m.idx: st for (st, m) in rec.store}
        assert by_idx[1] == a1 + L2
        assert by_idx[2] == a2 + L2
        assert by_idx[1] >= rec.push[0][0]
        assert by_idx[2] >= rec.push[0][0]

    def test_p2_8c_one_push_per_cycle_drain(self):
        """P2-8c (§4.5): queued pushes drain at one per cycle on release."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=True)
        _accept(h, rec, phys_addr=0x2080, size=8, idx=2, want_refill=True)
        rec.tick(8)  # let both fills land
        assert push_q_in_use(h)
        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 2, maxn=20)
        (t1, p1), (t2, p2) = rec.push
        assert abs(t2 - t1) == 1, "exactly one push per cycle (§4.5)"
        assert {p1.line_addr, p2.line_addr} == {0x2000, 0x2080}
        assert len(rec.load) == 2
