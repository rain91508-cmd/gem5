"""PL2CacheCL push-queue-full backpressure + cbo.zero install (spec §3.6.3,
§3.5 amended 2026-11-01, §5.8).

Ruling R2 (2026-11-02): a refill-push upsert is emitted only when the queue
has a free entry or the line is already queued; otherwise the producer
backpressures — the MSHR stays in PUSH_PENDING and retries, an intake
request keeps its accept slot.  No path drops a push (the only exception
remains P8 suppression).
"""

from .conftest import (
    Recorder,
    make_pl2_harness,
    mem_reqs,
    mshrs_in_use,
    preload_line,
    push_q_in_use,
    small_cfg,
)
from o3.interfaces.lsq_dcache_ifc import CboType, MemoryType
from o3.params import O3Params as P

L2 = P.L2_HIT_LAT  # 10


def _pat(h, line_addr):
    return h.mem.line_pattern(line_addr)


def _accept_load(h, rec, **kw):
    h.inject_load(**kw)
    rec.tick()
    assert h.load_src.pending is None, "load not accepted"
    return h.clock.tick


class TestP214PushQueueFull:
    def test_p2_14a_full_queue_defers_install_push(self):
        """R2 (§3.6.3): with the push queue full, a completing fill keeps
        its MSHR in PUSH_PENDING instead of dropping the upsert; once the
        queue drains, every line is pushed exactly once."""
        h = make_pl2_harness(mem_latency=3, **small_cfg(cfg_push_queue_depth=2))
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        lines = [0x2000, 0x2080, 0x2100]
        for i, la in enumerate(lines):
            _accept_load(
                h, rec, phys_addr=la, size=8, idx=i + 1, want_refill=True
            )

        # Two entries fit; the third fill cannot enqueue and is deferred.
        rec.until(lambda r: len(push_q_in_use(h)) == 2, maxn=40)
        rec.tick(6)
        assert len(push_q_in_use(h)) == 2, "queue must not exceed its depth"
        assert rec.push == []
        deferred = [
            m
            for m in mshrs_in_use(h)
            if m.push_needed and not m.push_done
        ]
        assert deferred, "a producing MSHR must stay in PUSH_PENDING"
        assert all(m.state == 3 for m in deferred)  # ST_PUSH_PENDING

        # Drain: every line is pushed once, no MSHR is left behind.
        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.push) == 3 and not mshrs_in_use(h), maxn=40)
        pushed = {p.line_addr for (_t, p) in rec.push}
        assert pushed == set(lines), "no push may be dropped (R2)"
        assert len(rec.push) == 3
        for (_t, p) in rec.push:
            assert p.line_data == _pat(h, p.line_addr)
        assert len(rec.load) == 3
        assert mem_reqs(h), "fills still issued"

    def test_p2_14b_full_queue_backpressures_intake_hit_refresh(self):
        """R2: a want_refill hit whose refresh push has no queue entry is
        not accepted (it keeps its accept slot) and completes once the
        queue drains."""
        h = make_pl2_harness(mem_latency=3, **small_cfg(cfg_push_queue_depth=2))
        h.push_sink.rdy_en = False
        rec = Recorder(h)
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)
        _accept_load(h, rec, phys_addr=0x2000, size=8, idx=1, want_refill=True)
        _accept_load(h, rec, phys_addr=0x2080, size=8, idx=2, want_refill=True)
        rec.until(lambda r: len(push_q_in_use(h)) == 2, maxn=40)
        # PL2 keeps the line address of 0x3000 resident?  Re-preload after the
        # two fills land (1 set / 2 ways may have evicted it).
        preload_line(h, 0x3000, _pat(h, 0x3000), dirty=False, way=0)

        h.inject_store(
            phys_addr=0x3000, size=4, data=0xAAAA5555, idx=9, want_refill=True
        )
        rec.tick(6)
        assert h.dut._pending_store_reqs[0] is not None, (
            "push_full must keep the store in its accept slot (no drop)"
        )
        assert len(push_q_in_use(h)) == 2, "queue depth is a hard bound"
        assert rec.store == []
        assert rec.push == []

        h.push_sink.rdy_en = True
        rec.until(lambda r: len(r.store) == 1 and len(r.push) >= 3, maxn=40)
        assert h.dut._pending_store_reqs[0] is None, "store accepted after drain"
        # The refresh push carries the merge and follows the completion gate.
        merged = h.dut._merge_bytes(_pat(h, 0x3000), 0, 4, 0xAAAA5555)
        push_tick = None
        for (t, p) in rec.push:
            if p.line_addr == 0x3000:
                assert p.line_data == merged, "refresh push is post-merge (I3)"
                push_tick = t
        assert push_tick is not None, "the deferred refresh push must be sent"
        assert rec.store[0][0] >= push_tick, "completion gated on push accept"


class TestP215CboZeroInstall:
    def test_p2_15a_zero_block_install_without_fetch(self):
        """§3.5 amended (R3): a size-64 cbo.zero miss installs the line as
        zeros (dirty) with NO memory fetch and answers once (§3.4)."""
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        rec = Recorder(h)
        a = h.clock.tick
        h.inject_store(
            phys_addr=0x2500,
            size=64,
            data=0xDEADBEEF,
            cbo_type=CboType.ZERO.value,
            idx=7,
            want_refill=False,
            memory_type=MemoryType.CACHEABLE.value,
        )
        rec.tick()
        assert h.store_src.pending is None, "cbo.zero must be accepted"
        rec.until(lambda r: len(r.store) == 1, maxn=40)
        assert mem_reqs(h) == [], "a full-line zero needs no fetch (§3.5)"
        assert rec.store[0][0] == a + 1 + L2  # accept + I7 floor
        assert rec.push == []
        line_addr = 0x2500 & ~63
        assert h.dut.peek_line(line_addr) == 0
        index = h.dut._index_of(line_addr)
        tag = h.dut._tag_of(line_addr)
        ways = [
            w
            for w in range(h.dut._cfg_assoc)
            if h.dut._state_valid[index][w]
            and h.dut._state_tag[index][w] == tag
        ]
        assert len(ways) == 1
        assert h.dut._state_dirty[index][ways[0]] is True
        assert h.dut._state_data[index][ways[0]] == 0
        rec.until(lambda r: not mshrs_in_use(h))


class TestP216DefaultGeometry:
    def test_p2_16a_default_geometry_miss_roundtrip(self):
        """Sanity at the spec geometry (512KB/8-way/16 MSHRs, 60 response
        tokens): a load miss still fills, pushes once and answers at
        accept+L2."""
        h = make_pl2_harness(mem_latency=3)
        rec = Recorder(h)
        a = _accept_load(
            h, rec, phys_addr=0x8000, size=8, idx=5, want_refill=True
        )
        rec.until(lambda r: len(r.push) == 1 and len(r.load) == 1, maxn=90)
        assert rec.push[0][1].line_data == _pat(h, 0x8000)
        assert rec.load[0][0] == a + L2
        rec.until(lambda r: not mshrs_in_use(h))
        assert mem_reqs(h)[0][1].size == 64
