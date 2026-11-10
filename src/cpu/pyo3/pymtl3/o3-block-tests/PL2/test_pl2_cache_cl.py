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


def _find_way(h, line_addr):
    """Array way currently holding `line_addr`, or -1 (white-box)."""
    idx = h.dut._index_of(line_addr)
    tag = h.dut._tag_of(line_addr)
    for w in range(len(h.dut._state_valid[idx])):
        if h.dut._state_valid[idx][w] and h.dut._state_tag[idx][w] == tag:
            return w
    return -1


def _mk_line(val=0x0123456789ABCDEF):
    """512-bit line of repeated 8-byte `val` (distinct from mem pattern)."""
    line = 0
    for i in range(0, 64, 8):
        line |= val << (8 * i)
    return line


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
        # G-span echo (ruled 2026-11-08, §1.2): the response echoes the
        # request's phys_addr/size from the same waiter record.
        assert resp.phys_addr == 0x2000 and resp.size == 8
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
        """P2-2b (§5.2 step 3), REWRITTEN onto the drain-write form
        (dead-path deletion 2026-11-08, Q3): a drain write on a LOAD-MSHR
        line does NOT coalesce — it allocates a second (STORE) MSHR whose
        fetch waits for the first to retire (one outstanding transaction
        per line, I5).  The former scalar store drove the same cross-class
        serialization; its push/completion legs died with P3 (drain writes
        are fire-and-forget, §1.4)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        _accept(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=True)
        _accept_store(
            h, rec,
            phys_addr=0x2000, size=64, data=0,
            line_data=0xAAAA << (8 * 8), line_mask=0xFF << (8 * 8),
        )
        rec.tick()
        ms = mshrs_in_use(h)
        assert len(ms) == 2, "cross-class must not coalesce (I5)"
        assert {m.access_class for m in ms} == {0, 1}

        rec.until(lambda r: len(r.load) == 1, maxn=120)
        # Serialized memory traffic: the second fill is issued only after
        # the first response (one outstanding transaction per line, I5).
        rec.until(lambda r: len(mem_reqs(h)) == 2, maxn=120)
        first_resp_tick = h.mem.resps[0][0]
        assert mem_reqs(h)[1][0] > first_resp_tick
        assert_one_unanswered_per_line(h)
        rec.until(lambda r: not mshrs_in_use(h), maxn=80)
        # The drain write rides no response and no push (§1.4, P3) — the
        # only push is the load's own (want_refill, P2).
        assert rec.store == []
        assert len(rec.push) == 1 and rec.push[0][1].line_addr == 0x2000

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
# P2-3x / P2-4x DELETED (dead-path deletion 2026-11-08, ruling Q3):
# the legacy scalar NONE/ZERO store branch (former §3.5 kind 4) is gone —
# a scalar cacheable store beat is a protocol violation (§3.5 step 4).
#   test_p2_3a (store miss fetch-merge + push + complete): superseded by
#     TestP217 — the fetch-merge survives as test_p2_17c/17d (dirty
#     install included); its push/completion legs died with P3 (§3.4:
#     store waiters retired; drain writes are fire-and-forget, §1.4).
#   test_p2_3b (store completion waits for push accept): property died
#     with P3 — the P3 completion gate no longer exists (D3 absorb-
#     completion; no l1d_pl2_store_resp for drain writes).
#   test_p2_4a (store hit merge, no push): superseded by test_p2_17a
#     (hit byte-merge + dirty, no resp, no push) and test_p2_17f.
#   test_p2_4b (store hit want_refill post-merge push): property died
#     with P3 — store-driven pushes retired entirely (P2: pushes are
#     load-driven only).
# ======================================================================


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
            memory_type=MemoryType.NC.value,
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
        """P2-8b (§2.3 upsert), REWRITTEN (dead-path deletion 2026-11-08):
        repeated refresh pushes of one line share a single queue entry;
        the sent content is the newest post-merge.  Formerly driven by
        want_refill scalar stores (store-driven pushes retired with P3 —
        pushes are load-driven only, P2); the §2.3 upsert property
        survives on the load-driven refresh push (§3.1 step 4), with a
        drain write (§3.5 kind 1) versioning the line content."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        # Load hit #1 (want_refill): first refresh push of the line.
        _accept(h, rec, phys_addr=0x3000, size=4, idx=1, want_refill=True)
        # A drain write merges new bytes (fire-and-forget, no push).
        _accept_store(
            h, rec,
            phys_addr=0x3000, size=64, data=0,
            line_data=0xAAAA5555, line_mask=0x000000000000000F,
        )
        rec.tick(2)  # the masked merge commits at the edge
        # Load hit #2 (want_refill): second refresh push, same line.
        _accept(h, rec, phys_addr=0x3004, size=4, idx=2, want_refill=True)
        rec.tick(3)
        q = [p for p in push_q_in_use(h) if p.line_addr == 0x3000]
        assert len(q) == 1, "upsert keeps one entry per line (§2.3)"
        assert rec.push == [] and rec.store == []
        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 1 and len(r.load) == 2, maxn=30)
        expected = h.dut._merge_bytes(_pat(h, 0x3000), 0, 4, 0xAAAA5555)
        assert rec.push[0][1].line_data == expected, (
            "the sent content is the newest post-merge (§2.3)"
        )
        assert rec.store == [], "no completion rides a drain write (§1.4)"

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


# ======================================================================
# P2-17x: Sbuffer drain writes — masked cacheline form (§1.3 kind 1,
# §3.5 kind 1, §5.3, §9 row 7; ADR 0045 / P3).  Fire-and-forget: NO
# l1d_pl2_store_resp, NO refill push (pushes are load-driven only).
# ======================================================================


class TestP217DrainWrite:
    def test_p2_17a_drain_hit_byte_merge_dirty_no_resp_no_push(self):
        """P2-17a (§3.5 kind 1 hit): a partial-mask drain write on a hit
        byte-merges into state_data and sets dirty — NO response, NO push,
        NO memory traffic."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        way = preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        rec = Recorder(h)
        mask = 0x00FF0000000000FF  # bytes 0-7 and 48-55
        payload = 0x1122334455667788 | (0xAABBCCDDEEFF0011 << (48 * 8))
        _accept_store(
            h, rec,
            phys_addr=0x3000, size=64, data=0, line_data=payload,
            line_mask=mask,
        )
        rec.tick(3)
        idx = h.dut._index_of(0x3000)
        assert h.dut._state_data[idx][way] == h.dut._merge_masked(
            _pat(h, 0x3000), mask, payload
        ), "masked bytes merged, unmasked bytes untouched"
        assert h.dut._state_dirty[idx][way] is True
        rec.tick(L2 + 2)  # long past any completion window
        assert rec.store == [], "drain writes produce no response (§1.4)"
        assert rec.push == [], "drain writes never push (P3 retired)"
        assert mem_reqs(h) == [], "hit: no memory traffic"
        assert mshrs_in_use(h) == []

    def test_p2_17b_drain_full_mask_miss_installs_no_fetch(self):
        """P2-17b (§3.5 kind 1, line_mask == all): a full-line overwrite
        miss installs the line as line_data, dirty, with NO memory request
        (generalized R3 ZERO form)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        all_mask = (1 << 64) - 1
        payload = _mk_line(0x0123456789ABCDEF)
        _accept_store(
            h, rec,
            phys_addr=0x2000, size=64, data=0, line_data=payload,
            line_mask=all_mask,
        )
        rec.until(lambda r: _find_way(h, 0x2000) >= 0)
        rec.tick(2)
        idx = h.dut._index_of(0x2000)
        way = _find_way(h, 0x2000)
        assert h.dut._state_data[idx][way] == payload, (
            "full-line overwrite installs line_data"
        )
        assert h.dut._state_dirty[idx][way] is True
        assert mem_reqs(h) == [], "full-line write needs NO fetch (§3.5)"
        rec.until(lambda r: not mshrs_in_use(h))
        rec.tick(L2 + 2)
        assert rec.store == [] and rec.push == []

    def test_p2_17c_drain_partial_miss_one_fetch_merged_install(self):
        """P2-17c (§3.5 kind 1 partial-miss): exactly ONE 64B fetch; the
        masked bytes merge at install (dirty); no response, no push."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        mask = 0x00FF00FF00FF00FF  # bytes 0-7, 16-23, 32-39, 48-55
        payload = _mk_line(0x5A5A5A5A5A5A5A5A)
        _accept_store(
            h, rec,
            phys_addr=0x2080, size=64, data=0, line_data=payload,
            line_mask=mask,
        )
        rec.until(lambda r: len(mem_reqs(h)) == 1)
        (mt, req) = mem_reqs(h)[0]
        assert req.size == 64 and req.is_write is False
        assert req.paddr == 0x2080
        assert req.memory_type == MemoryType.CACHEABLE.value
        ms = mshrs_in_use(h)
        assert len(ms) == 1 and ms[0].access_class == 1  # CLS_STORE
        assert ms[0].push_needed is False, "no store-driven pushes (P3)"
        assert ms[0].waiters[0].drain_mask == mask
        rec.until(lambda r: _find_way(h, 0x2080) >= 0)
        rec.tick(2)
        idx = h.dut._index_of(0x2080)
        way = _find_way(h, 0x2080)
        assert h.dut._state_data[idx][way] == h.dut._merge_masked(
            _pat(h, 0x2080), mask, payload
        ), "masked bytes merged over the fetched line at install"
        assert h.dut._state_dirty[idx][way] is True
        assert len(mem_reqs(h)) == 1, "exactly one 64B fetch"
        rec.until(lambda r: not mshrs_in_use(h))
        assert rec.store == [] and rec.push == []
        assert_one_unanswered_per_line(h)

    def test_p2_17d_second_drain_coalesces_into_fetch_merge(self):
        """P2-17d (§3.5 kind 1 note, I5 same-class): a second drain write
        while the fetch-merge is pending coalesces — ONE memory
        transaction, both masks merged at install (later-wins overlap)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        mask_a = 0x00000000000000FF  # byte 0
        mask_b = 0x000000000000FFFF  # bytes 0-1 (overlaps byte 0)
        _accept_store(
            h, rec,
            phys_addr=0x2400, size=64, data=0, line_data=0x5A,
            line_mask=mask_a,
        )
        _accept_store(
            h, rec,
            phys_addr=0x2400, size=64, data=0, line_data=0x1122,
            line_mask=mask_b,
        )
        rec.until(lambda r: len(mem_reqs(h)) == 1)
        ms = mshrs_in_use(h)
        assert len(ms) == 1, "second drain write must coalesce (I5)"
        m = ms[0]
        assert m.num_waiters == 2
        assert m.waiters[0].drain_mask == mask_a
        assert m.waiters[1].drain_mask == mask_b
        rec.until(lambda r: _find_way(h, 0x2400) >= 0)
        rec.tick(2)
        idx = h.dut._index_of(0x2400)
        way = _find_way(h, 0x2400)
        expected = h.dut._merge_masked(
            h.dut._merge_masked(_pat(h, 0x2400), mask_a, 0x5A),
            mask_b,
            0x1122,
        )
        assert h.dut._state_data[idx][way] == expected, (
            "arrival-order merge at install, later-wins per byte"
        )
        assert h.dut._state_dirty[idx][way] is True
        assert len(mem_reqs(h)) == 1, "coalesced: one memory transaction"
        rec.until(lambda r: not mshrs_in_use(h))
        assert rec.store == [] and rec.push == []
        assert_one_unanswered_per_line(h)

    def test_p2_17e_fetch_merge_fill_error_sticky_no_install(self):
        """P2-17e (§3.5 kind 1 / §3.9): a fetch-merge fill error installs
        nothing and lands in the sticky debug flag — no response exists to
        carry the fault (fire-and-forget)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        h.mem.fail_next = 1
        _accept_store(
            h, rec,
            phys_addr=0x2800, size=64, data=0,
            line_data=0xAB << (8 * 1), line_mask=0x000000000000FF00,
        )
        rec.until(
            lambda r: h.dut._state_drain_err_sticky is True,
            maxn=40,
        )
        rec.tick(3)
        assert h.mem.resps and h.mem.resps[0][1].error is True
        assert h.dut.peek_line(0x2800) is None, "no install on fill error"
        for row in h.dut._state_valid:
            for v in row:
                assert v is False
        assert mshrs_in_use(h) == [], "faulted fetch-merge MSHR frees"
        assert h.dut._state_wb_err_sticky is False
        assert rec.store == [], "no response is produced (§1.4)"
        assert rec.push == []

    def test_p2_17f_drain_writes_never_respond_or_push(self):
        """P2-17f (§9 row 7 counters): across all three drain-write forms
        the store-resp and refill-push channels stay silent — pushes are
        load-driven only (P2; P3 retired)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        all_mask = (1 << 64) - 1
        line_a = 0x2000
        line_b = 0x2040
        # full-mask miss + partial-mask miss ...
        _accept_store(
            h, rec,
            phys_addr=line_a, size=64, data=0,
            line_data=_mk_line(0xCC), line_mask=all_mask,
        )
        _accept_store(
            h, rec,
            phys_addr=line_b, size=64, data=0,
            line_data=0x77 << (8 * 9), line_mask=0x0000FF0000000000,
        )
        rec.until(
            lambda r: _find_way(h, line_a) >= 0 and _find_way(h, line_b) >= 0
        )
        # ... then a hit on the installed full-mask line.
        _accept_store(
            h, rec,
            phys_addr=line_a, size=64, data=0,
            line_data=0x11, line_mask=0x00000000000000FF,
        )
        rec.until(lambda r: not mshrs_in_use(h), maxn=40)
        rec.tick(L2 + 2)
        assert rec.store == [], "no l1d_pl2_store_resp for drain writes"
        assert rec.push == [], "no pl2_refill_push for drain writes"
        assert h.store_sink.count() == 0
        assert h.push_sink.count() == 0
        assert len(mem_reqs(h)) == 1, (
            "only the partial-mask miss fetched (full-mask needs none)"
        )
        assert all(not r.is_write for (_t, r) in mem_reqs(h))
        # The hit form landed: byte 0 of line_a = 0x11 (masked merge).
        idx = h.dut._index_of(line_a)
        way = _find_way(h, line_a)
        assert h.dut._extract_bytes(h.dut._state_data[idx][way], 0, 1) == 0x11

    @pytest.mark.parametrize("cbo", [0, 4])  # NONE / the scalar ZERO form
    def test_p2_17g_scalar_cacheable_store_is_protocol_violation(self, cbo):
        """P2-17g (§3.5 step 4 — dead-path deletion ruling 2026-11-08):
        a `line_mask == 0` cacheable store beat (NONE or the scalar-ZERO
        legacy form) is a protocol violation asserted at intake; scalar
        beats are legal only as kind 2 (cbo maintenance) or kind 3
        (NC/IO)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        h.inject_store(
            phys_addr=0x2010, size=8, data=0xDEADBEEF, idx=9, cbo_type=cbo,
        )
        with pytest.raises(AssertionError):
            run(h)


# ======================================================================
# Gap G1-remnant (acceptance-round ruling Q2c; PL2 §1.2/§3.2/§3.3/§3.9):
# two load misses may complete out of request order (MSHR fills complete
# out of order), each response key-matched to its own request.
# ======================================================================


class TestGapG1Remnant:
    def test_gap_g1_load_misses_complete_out_of_request_order(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        h.mem.latency_script = [20, 3]  # A slow, B fast (per-request lat)
        rec = Recorder(h)
        a1 = _accept(
            h, rec,
            phys_addr=0x2000, size=8, idx=1, want_refill=False, cflow_hint=11,
        )
        a2 = _accept(
            h, rec,
            phys_addr=0x2088, size=4, idx=2, is_frag1=True,
            want_refill=False, cflow_hint=22,
        )
        assert a2 == a1 + 1
        # Request order: A first (its fill is issued first).
        rec.until(lambda r: len(mem_reqs(h)) == 2, maxn=10)
        assert [r.paddr for (_t, r) in mem_reqs(h)] == [0x2000, 0x2080]
        # Completions arrive OUT of request order: B (fast) beats A (slow).
        rec.until(lambda r: len(r.load) == 2, maxn=60)
        (t_b, rb) = rec.load[0]
        (t_a, ra) = rec.load[1]
        assert t_b < t_a, "B must complete before A (out of request order)"
        # Each response carries ITS OWN request's payload and echoes —
        # key-matched by (idx, is_frag1), not FIFO-ordered (§1.2).
        assert (rb.idx, rb.is_frag1, rb.cflow_hint) == (2, True, 22)
        assert (rb.phys_addr, rb.size) == (0x2088, 4)
        assert rb.data == h.dut._extract_bytes(_pat(h, 0x2080), 8, 4)
        assert (ra.idx, ra.is_frag1, ra.cflow_hint) == (1, False, 11)
        assert (ra.phys_addr, ra.size) == (0x2000, 8)
        assert ra.data == h.dut._extract_bytes(_pat(h, 0x2000), 0, 8)
        assert rb.fault == 0 and ra.fault == 0
