"""L1DCacheCL Sbuffer tests — spec §9 T14–T18 (ADR 0045, §3.9).

T14 Sbuffer merge order (§3.9 (a), P1); T15 Sbuffer forwarding matrix
(§3.9 (f), I11 — incl. the load-miss response overlay over a stale fill,
span echo ruling 2026-11-08); T16 ORDERED + NC/IO gate (§3.9 (d)–(e),
P5); T17 CMO pre-reaction (§3.6, P8); T18 Sbuffer backpressure (§3.8).

CL timing note: a store is absorbed (staged) in its accept cycle and its
entry commits at the next edge (P1: the accept IS the absorb — the LSQ
response fires at accept+1 regardless).  `h.pl2.store_rdy = False` stalls
only the drain-write channel (§3.8: the entry stays) so tests can hold
entries live.
"""

from conftest import (
    CBO_CLEAN,
    CBO_FLUSH,
    CBO_INVAL,
    NC,
    fill_line,
    line_from_bytes,
    make_ctrl_cmd,
    make_harness,
    make_load_req,
    make_pl2_load_resp,
    make_pl2_store_resp,
    make_probe_pa,
    make_probe_req,
    make_refill,
    make_store_req,
    tick,
)


def _pattern_line(seed):
    return line_from_bytes([(seed + i) & 0xFF for i in range(64)])


def _bytes_at(line, addr, size):
    off = addr & 63
    return (line >> (off * 8)) & ((1 << (size * 8)) - 1)


def _merged(base, addr, size, data):
    off = addr & 63
    mask = ((1 << (size * 8)) - 1) << (off * 8)
    return (base & ~mask) | ((data & ((1 << (size * 8)) - 1)) << (off * 8))


def _drains(h):
    return [q for q in h.pl2.store_reqs if q.line_mask != 0]


# ======================================================================
# T14 Sbuffer merge order (§3.9 (a), P1)
# ======================================================================


class TestT14MergeOrder:
    def test_t14_same_line_stores_one_entry_later_wins(self):
        # §9 T14: N same-line stores => 1 entry; overlapping bytes
        # later-wins in program order (arrival = program order); per-store
        # absorb-completion (P1).
        h = make_harness()
        h.pl2.store_rdy = False  # hold entries live (§3.8 drain stall)
        # S1: bytes 0..3, S2: bytes 2..5 (overlaps S1), S3: bytes 4..7
        # (overlaps S2).  Later-wins => bytes 0..1 S1, 2..3 S2, 4..7 S3.
        for i, (off, data) in enumerate(
            [(0, 0x11111111), (2, 0x22222222), (4, 0x33333333)]
        ):
            h.src_store.pending = make_store_req(
                phys_addr=0x100 + off, size=4, data=data, idx=i
            )
            tick(h, 2)  # absorb + absorb-completion delivered (accept+1)
            assert h.sink_store.pop_all()[0].idx == i  # per-store completion
        live = [e for e in h.dut.state_sbuf if e.valid]
        assert len(live) == 1  # ONE entry for the line (CAM merge, §3.9 (a))
        e = live[0]
        assert e.line_addr == 0x100
        assert e.line_mask == 0xFF  # bytes 0..7 covered
        assert e.line_data & ((1 << 64) - 1) == 0x3333333322221111

    def test_t14_live_entry_never_replaced(self):
        # §9 T14: a live entry is never replaced — a different-line store
        # allocates another entry and the first keeps its bytes.
        h = make_harness()
        h.pl2.store_rdy = False
        h.src_store.pending = make_store_req(
            phys_addr=0x104, size=4, data=0xAAAAAAAA, idx=1
        )
        tick(h, 2)
        h.src_store.pending = make_store_req(
            phys_addr=0x200, size=8, data=0xBBBBBBBBBBBBBBBB, idx=2
        )
        tick(h, 2)
        live = {e.line_addr: e for e in h.dut.state_sbuf if e.valid}
        assert set(live) == {0x100, 0x200}  # two entries, no replacement
        assert live[0x100].line_data == 0xAAAAAAAA << (4 * 8)
        assert live[0x100].line_mask == 0xF << 4
        assert live[0x200].line_mask == 0xFF
        # Releasing the drain writes each entry exactly once (fire-and-
        # forget, §1.10 kind 1) and empties the buffer (§1.17).
        h.pl2.store_rdy = True
        tick(h, 6)
        assert sorted((q.phys_addr, q.line_mask) for q in _drains(h)) == [
            (0x100, 0xF << 4),
            (0x200, 0xFF),
        ]
        assert h.dut.sbuf_empty == 1


# ======================================================================
# T15 Sbuffer forwarding matrix (§3.9 (f), I11; span echo ruling)
# ======================================================================


class TestT15Forwarding:
    def test_t15_half_buffer_half_array_word_on_load_hit(self):
        # §9 T15: a load-hit word may be half-buffer/half-array — the
        # freshest view is a per-byte overlay, not a hit-priority mux.
        h = make_harness()
        base = _pattern_line(0x60)
        fill_line(h.dut, 0x100, base, way=0)
        h.pl2.store_rdy = False  # keep the entry live (arrays stay stale)
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 2)  # absorbed + live
        h.src_load.pending = make_load_req(paddr=0x108, size=8, idx=2)
        tick(h, 2)
        expect = (_merged(base, 0x108, 4, 0xCAFEBABE) >> (8 * 8)) & (
            (1 << 64) - 1
        )
        assert h.sink_load.pop_all()[0].data == expect  # bytes 8..11 buffer

    def test_t15_load_miss_response_overlay_over_stale_fill(self):
        # §9 T15 + span-echo ruling 2026-11-08 (§3.5 step 2): the miss
        # response payload is overlaid with the freshest view over the
        # echoed phys_addr/size span — a stale fill can never bypass
        # buffered writes.  Hit rule (§3.9 (f)): entry-partial +
        # arrays-absent => MISS; the overlay lands when the response
        # relays.
        h = make_harness()
        h.pl2.store_rdy = False  # the entry must outlive the miss roundtrip
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 2)  # absorbed + live (covers line bytes 8..11 only)
        # Load bytes 8..15: entry-partial, arrays absent => MISS.
        h.src_load.pending = make_load_req(paddr=0x108, size=8, idx=7)
        tick(h, 1)
        assert len(h.pl2.load_reqs) == 1  # forwarded (want_refill=True)
        assert h.pl2.load_reqs[0].want_refill is True
        stale = 0xA1A2A3A4A5A6A7A8
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(
                idx=7, data=stale, fault=0,
                phys_addr=0x108, size=8,  # G-span echo (§1.9)
            )
        )
        tick(h, 2)  # relayed (overlay applied) + delivered
        r = h.sink_load.pop_all()[0]
        # payload bytes 0..3 (line bytes 8..11) <- buffer; rest <- stale.
        expect = (stale & 0xFFFFFFFF00000000) | 0xCAFEBABE
        assert r.data == expect

    def test_t15_probe_word_overlay_and_hit_rule(self):
        # §9 T15: probe word overlay (half-buffer/half-array) and the
        # hit rule matrix: buffer-covers-word + arrays-absent => HIT.
        h = make_harness()
        base = _pattern_line(0x70)
        fill_line(h.dut, 0x100, base, way=0)
        h.pl2.store_rdy = False
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 2)  # absorbed + live (word 8..15 half covered)
        # (a) arrays-hit + entry-partial => hit, word half/half.
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x108)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x108)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is True
        assert r.data == ((_merged(base, 0x108, 4, 0xCAFEBABE) >> (8 * 8))
                          & ((1 << 64) - 1))
        # (b) arrays-absent + entry covers the whole word => HIT (§3.9 (f)).
        h.src_store.pending = make_store_req(
            phys_addr=0x208, size=8, data=0x1234567890ABCDEF, idx=2
        )
        tick(h, 2)  # absorbed + live (covers word bytes 8..15)
        h.src_probe_a.pending = make_probe_req(tag=2, vaddr=0x208)
        h.src_probe_b.pending = make_probe_pa(tag=2, paddr=0x208)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is True  # buffer covers the whole 64-bit word
        assert r.data == 0x1234567890ABCDEF  # over a zero base
        # (c) arrays-absent + entry-partial word => MISS (test_ld_401 pins
        # the load-span variant of the same rule).
        h.src_store.pending = make_store_req(
            phys_addr=0x308, size=4, data=0x55555555, idx=3
        )
        tick(h, 2)  # absorbed + live (covers only bytes 8..11)
        h.src_probe_a.pending = make_probe_req(tag=3, vaddr=0x308)
        h.src_probe_b.pending = make_probe_pa(tag=3, paddr=0x308)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is False and r.data == 0

    def test_t15_peek_overlay_matrix(self):
        # §9 T15: peek_line returns (data, cover_mask) (§1.16 per-lane
        # freshness): arrays overlaid with the entry bytes; Sbuffer-only
        # content is partial-by-contract (cover_mask = buffered bytes);
        # None when nothing is known.
        h = make_harness()
        base = _pattern_line(0x80)
        assert h.dut.peek_line(0x100) is None
        h.pl2.store_rdy = False
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 2)  # absorbed + live; arrays do not hold the line
        res = h.dut.peek_line(0x100)
        assert res is not None
        data, cover = res
        assert data == 0xCAFEBABE << (8 * 8)  # zero base
        # Partial-by-contract: cover_mask = the 4 buffered bytes (8..11).
        assert cover == ((1 << 32) - 1) << (8 * 8)
        h.pl2.out_refill.append(make_refill(0x100, base))
        tick(h, 2)  # push committed under the overlay (P4)
        res2 = h.dut.peek_line(0x100)
        assert res2 is not None
        assert res2[0] == _merged(base, 0x108, 4, 0xCAFEBABE)
        # Arrays now hold the line: full coverage.
        assert res2[1] == (1 << 512) - 1
        assert h.dut.peek_line(0x140) is None  # unknown line stays None


# ======================================================================
# T16 ORDERED + NC/IO gate (§3.9 (d)–(e), P5)
# ======================================================================


class TestT16OrderedNcGate:
    def test_t16_barrier_entry_drains_only_when_oldest(self):
        # §9 T16: a barrier store's entry (ORDERED) drains only when it
        # is the oldest live entry — the release store cannot become
        # visible before the older stores it covers (§3.9 (d)).
        h = make_harness()
        h.pl2.store_rdy = False  # hold both entries live
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=4, data=0x11111111, idx=1
        )
        tick(h, 2)  # A absorbed + committed (older, non-ORDERED)
        h.src_store.pending = make_store_req(
            phys_addr=0x200, size=4, data=0x22222222, idx=2, barrier=1
        )
        tick(h, 2)  # B absorbed + committed (ORDERED, younger)
        live = [e for e in h.dut.state_sbuf if e.valid]
        assert len(live) == 2 and sorted(e.ordered for e in live) == [False, True]
        h.pl2.store_rdy = True  # release the drain
        tick(h, 6)
        order = [q.phys_addr for q in _drains(h)]
        # B (ORDERED) must NOT drain before A; with only these two live
        # the first drain is A and B follows once it is the oldest.
        assert order == [0x100, 0x200]
        assert h.dut.sbuf_empty == 1

    def test_t16_nc_oneshot_waits_for_older_entries(self):
        # §9 T16 (§3.9 (d)–(e)): an NC/IO one-shot issues only after all
        # older live Sbuffer entries have drained (device-visible order).
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=4, data=0x11111111, idx=1
        )
        tick(h, 1)  # cacheable store absorbed (staged)
        h.src_store.pending = make_store_req(
            phys_addr=0x800, size=8, data=0x2, idx=2, memory_type=NC
        )
        tick(h, 1)  # NC held: its older entry is live (gate, §3.9 (d))
        assert len(h.pl2.store_reqs) == 1  # only the older entry's drain
        assert h.pl2.store_reqs[0].line_mask != 0
        assert h.pl2.store_reqs[0].phys_addr == 0x100
        tick(h, 1)  # older entry freed => the one-shot issues
        assert len(h.pl2.store_reqs) == 2
        nc = h.pl2.store_reqs[1]
        assert nc.memory_type == NC and nc.line_mask == 0  # scalar beat
        assert nc.phys_addr == 0x800
        assert not hasattr(nc, "want_refill")  # §1.10: field gone with P3
        # Completion via the §3.5 relay (one-shot semantics, G-44).
        h.pl2.out_store_resp.append(make_pl2_store_resp(idx=2, fault=0))
        tick(h, 2)
        # I10 credit: the cacheable store's absorb-completion + the NC
        # one-shot's relayed completion.
        assert sorted(r.idx for r in h.sink_store.pop_all()) == [1, 2]


# ======================================================================
# Free-drain order (acceptance-round ruling Q2d; §3.9 (b), D4 TSO
# relaxation): the free/PLRU drain victim may be the YOUNGER entry while
# the older remains live — cross-line drain order is deliberately NOT
# program order.  This test LOCKS D4's non-FIFO: a future "fix" that
# silently reintroduces FIFO drain order must fail here.
# ======================================================================


class TestFreeDrainOrder:
    def test_free_drain_younger_entry_may_overtake_older(self):
        # Construct per the PLRU victim selection (§2.2 tree-PLRU over the
        # Sbuffer entries): steer `state_sbuf_sel` so the victim walk
        # routes to the younger entry (leaf 1) while both entries are
        # drainable — then assert the overtaking actually happens.
        h = make_harness()
        h.pl2.store_rdy = False  # hold both entries live (§3.8)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=4, data=0x11111111, idx=1
        )
        tick(h, 2)  # older -> entry 0 (stamp 0)
        h.src_store.pending = make_store_req(
            phys_addr=0x200, size=4, data=0x22222222, idx=2
        )
        tick(h, 2)  # younger -> entry 1 (stamp 1)
        live = {e.line_addr: e for e in h.dut.state_sbuf if e.valid}
        assert set(live) == {0x100, 0x200}
        assert live[0x100].stamp < live[0x200].stamp  # 0x100 is OLDER
        # Steer the tree-PLRU to leaf 1 (the younger): node 7 (leaves 0..1)
        # bit = 1 routes the victim walk to entry 1 (§2.2 algorithm).
        h.dut.state_sbuf_sel = 1 << 7
        h.pl2.store_rdy = True
        tick(h, 1)
        drains = _drains(h)
        assert len(drains) == 1 and drains[0].phys_addr == 0x200, (
            "the YOUNGER entry's drain write overtakes the older (D4)"
        )
        # The older entry's beat has NOT issued — it remains live.
        assert any(e.valid and e.line_addr == 0x100 for e in h.dut.state_sbuf)
        tick(h, 4)
        assert [q.phys_addr for q in _drains(h)] == [0x200, 0x100]
        assert h.dut.sbuf_empty == 1


# ======================================================================
# T17 CMO pre-reaction (§3.6, P8)
# ======================================================================


class TestT17CmoPreReaction:
    def test_t17_inval_drops_entry_no_writeback(self):
        # §9 T17 (P8): INVAL drops the line's entry (Zicbom-legal
        # discard) — the dropped bytes are never written back.
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 1)  # absorb staged (t1)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=8, data=0, idx=2, cbo_type=CBO_INVAL
        )
        tick(h, 2)  # t2: pre-reaction drops the entry, then the reaction
        assert h.dut.sbuf_empty == 1  # entry gone (drained nothing)
        beats = h.pl2.store_reqs
        assert len(beats) == 1  # the maintenance beat only — no drain beat
        assert beats[0].cbo_type == CBO_INVAL and beats[0].line_mask == 0
        assert h.sink_evict.pop_all() == []  # line never landed: no departure
        # cbo completion is NOT absorb-completed (I7): relayed from PL2.
        h.pl2.out_store_resp.append(make_pl2_store_resp(idx=2, fault=0))
        tick(h, 2)
        assert sorted(r.idx for r in h.sink_store.pop_all()) == [1, 2]

    def test_t17_flush_drains_entry_first(self):
        # §9 T17 (P8, §3.9 (c)): CLEAN/FLUSH drain the line's entry FIRST
        # — the buffered bytes appear in the drain beat before the
        # maintenance beat (they must survive the writeback).
        h = make_harness()
        base = _pattern_line(0x90)
        fill_line(h.dut, 0x100, base, way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 1)  # absorb staged (t1)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=8, data=0, idx=2, cbo_type=CBO_FLUSH
        )
        tick(h, 3)  # t2: drain-first (prio); t3: maintenance + reaction
        beats = h.pl2.store_reqs
        assert [q.line_mask != 0 for q in beats] == [True, False]
        assert beats[0].line_data == 0xCAFEBABE << (8 * 8)  # bytes survive
        assert beats[0].line_mask == 0xF << 8
        assert beats[1].cbo_type == CBO_FLUSH  # AFTER the drain (§3.9 (c))
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x100]
        h.pl2.out_store_resp.append(make_pl2_store_resp(idx=2, fault=0))
        tick(h, 2)
        assert sorted(r.idx for r in h.sink_store.pop_all()) == [1, 2]

    def test_t17_clean_drains_entry_first_no_evict(self):
        # §9 T17: CLEAN drains the entry first; the local array effect is
        # a no-op (L1D is never dirty, I1) — no evict_notify.
        h = make_harness()
        fill_line(h.dut, 0x100, _pattern_line(0x91), way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 1)  # absorb staged (t1)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=8, data=0, idx=2, cbo_type=CBO_CLEAN
        )
        tick(h, 3)  # t2: drain-first (prio); t3: maintenance beat
        beats = h.pl2.store_reqs
        assert [q.line_mask != 0 for q in beats] == [True, False]
        assert beats[1].cbo_type == CBO_CLEAN
        assert h.sink_evict.pop_all() == []

    def test_t17_ctrl_cmd_inval_drops_entry(self):
        # §3.6 dual trigger: the cache_ctrl_cmd path gains the same
        # pre-reaction (drop) while keeping its ack path.
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0x108, size=4, data=0xCAFEBABE, idx=1
        )
        tick(h, 1)  # absorb staged (t1)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x100, tag=11)
        tick(h, 2)  # t2: drop + reaction; t3: entry freed + ack delivered
        assert h.dut.sbuf_empty == 1  # entry dropped (pre-reaction)
        assert _drains(h) == []  # dropped bytes never drain
        assert [a.tag for a in h.sink_ack.pop_all()] == [11]  # ack kept


# ======================================================================
# T18 Sbuffer backpressure (§3.8)
# ======================================================================


class TestT18Backpressure:
    def test_t18_full_deasserts_rdy_never_drops(self):
        # §9 T18 (§3.8): full => lsq_dcache_store_pa_req.rdy() deasserts
        # (never a drop, I10); PL2 rdy low stalls the drain only — absorb
        # continues until full.
        h = make_harness()
        h.pl2.store_rdy = False  # drain stalled (§3.8: entries stay)
        assert h.dut.sbuf_empty == 1
        for i in range(16):  # NumSbufLines = 16 (§7)
            h.src_store.pending = make_store_req(
                phys_addr=0x100 * i, size=4, data=0xA000 + i, idx=i
            )
            tick(h, 1)  # absorb continues while the drain is stalled
            assert h.src_store.pending is None  # accepted, not dropped
        tick(h, 1)  # the 16th entry commits at this edge
        assert h.dut.sbuf_empty == 0
        assert h.dut.lsq_dcache_store_pa_req.rdy() is False  # full (§3.8)
        # A 17th store is held (backpressure), never dropped (I10).
        h.src_store.pending = make_store_req(
            phys_addr=0x1000, size=4, data=0xDEAD, idx=16
        )
        tick(h, 2)
        assert h.src_store.pending is not None  # held by the rdy() deassert
        assert len(h.sink_store.pop_all()) == 16  # the 16 absorbed completed
        # Releasing the drain frees entries one per cycle; the held store
        # is then accepted and completes (credit check: 17 == 17).
        h.pl2.store_rdy = True
        tick(h, 40)
        rs = h.sink_store.pop_all()
        assert len(rs) == 1  # the 17th store's absorb-completion
        assert rs[0].idx == 16
        assert len(_drains(h)) == 17  # one drain write per absorbed store
        assert h.dut.sbuf_empty == 1
        assert h.dut.lsq_dcache_store_pa_req.rdy() is True
