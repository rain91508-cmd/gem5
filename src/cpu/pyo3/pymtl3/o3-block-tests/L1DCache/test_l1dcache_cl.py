"""L1DCacheCL §5 data-flow tests (LD-1x…LD-6x, LD-11x, LD-12x).

Timing convention: `tick(h, 1)` after injection is the accept cycle (the
request is classified and, on a hit, the response is staged); the LSQ
response is delivered during the NEXT tick (L1_HIT_LAT = 1, FIFO delivery =
enqueue + 1).

Spec: L1DCache_Block_Spec.md §5.1–§5.6, §3.1–§3.5, §0.2 I1–I7/I9/I10.
"""

from conftest import (
    CACHEABLE,
    IO,
    NC,
    fill_line,
    line_addr_of,
    line_byte,
    line_from_bytes,
    make_ctrl_cmd,
    make_harness,
    make_load_req,
    make_pl2_load_resp,
    make_pl2_store_resp,
    make_probe_cancel,
    make_probe_pa,
    make_probe_req,
    make_refill,
    make_store_req,
    tick,
)


def _word_at(line, addr):
    """The `size` bytes at addr right-justified (little-endian line)."""
    off = addr & 63
    return (line >> (off * 8)) & ((1 << 64) - 1)


def _bytes_at(line, addr, size):
    off = addr & 63
    return (line >> (off * 8)) & ((1 << (size * 8)) - 1)


def _pattern_line(seed):
    return line_from_bytes([(seed + i) & 0xFF for i in range(64)])


# ======================================================================
# LD-1x: load hit (§5.1, I10)
# ======================================================================


class TestLD1LoadHit:
    def test_ld_101_load_hit_response_at_accept_plus_1(self):
        h = make_harness()
        data = _pattern_line(0x10)
        fill_line(h.dut, 0x100, data, way=0)
        h.src_load.pending = make_load_req(paddr=0x108, size=8, idx=5, cflow_hint=7)
        tick(h, 1)
        assert h.sink_load.count() == 0  # delivery is accept + 1
        assert h.pl2.load_reqs == []  # hits are never forwarded
        tick(h, 1)
        rs = h.sink_load.pop_all()
        assert len(rs) == 1
        assert rs[0].idx == 5
        assert rs[0].is_frag1 is False
        assert rs[0].fault == 0
        assert rs[0].cflow_hint == 7  # G-41 stamped from the request
        assert rs[0].data == _bytes_at(data, 0x108, 8)

    def test_ld_102_load_hit_size_offset_extraction(self):
        h = make_harness()
        data = _pattern_line(0x30)
        fill_line(h.dut, 0x100, data, way=0)
        for i, (off, size) in enumerate(
            [(0x00, 1), (0x05, 2), (0x0C, 4), (0x38, 8)]
        ):
            h.src_load.pending = make_load_req(
                paddr=0x100 + off, size=size, idx=i
            )
            tick(h, 2)
            r = h.sink_load.pop_all()[0]
            assert r.data == _bytes_at(data, 0x100 + off, size)
            assert r.data < (1 << (size * 8))  # upper bits zero

    def test_ld_103_load_hit_no_pl2_traffic_and_frag_echo(self):
        h = make_harness()
        fill_line(h.dut, 0x200, _pattern_line(0x50), way=1)
        h.src_load.pending = make_load_req(paddr=0x230, size=8, idx=1, is_frag1=True)
        tick(h, 2)
        r = h.sink_load.pop_all()[0]
        assert r.is_frag1 is True
        assert h.pl2.load_reqs == []
        assert h.pl2.store_reqs == []


# ======================================================================
# LD-2x: load miss relay + refill (§5.2, P2, I3/I4, I7)
# ======================================================================


class TestLD2LoadMiss:
    def test_ld_201_load_miss_forwarded_want_refill(self):
        h = make_harness()
        h.src_load.pending = make_load_req(
            paddr=0x204, size=4, idx=3, is_frag1=True, cflow_hint=9
        )
        tick(h, 1)  # accept cycle: classification + forwarding
        assert len(h.pl2.load_reqs) == 1
        q = h.pl2.load_reqs[0]
        assert q.phys_addr == 0x204
        assert q.size == 4
        assert q.idx == 3
        assert q.is_frag1 is True
        assert q.memory_type == CACHEABLE
        assert q.want_refill is True  # P2/I4
        assert q.cflow_hint == 9
        assert h.sink_load.count() == 0

    def test_ld_202_miss_response_relayed_with_span_echo(self):
        h = make_harness()
        h.src_load.pending = make_load_req(
            paddr=0x204, size=4, idx=3, cflow_hint=9
        )
        tick(h, 1)
        # PL2 answers with a distinctive echo (proves relay, not re-stamp)
        # and echoes the request span (G-span ruling 2026-11-08, §1.9) —
        # the overlay span source for §3.5.  With an empty Sbuffer the
        # freshest-view overlay is the identity on the payload.
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(
                idx=3,
                data=0xDEAD,
                fault=3,
                cflow_hint=17,
                phys_addr=0x204,
                size=4,
            )
        )
        tick(h, 1)  # PL2 resp accepted + relayed
        assert h.sink_load.count() == 0  # delivery is resp accept + 1
        tick(h, 1)
        r = h.sink_load.pop_all()[0]
        assert r.idx == 3
        assert r.data == 0xDEAD  # §3.5: payload overlaid (empty buffer)
        assert r.fault == 3  # I7 fault pass-through
        assert r.cflow_hint == 17  # G-41 echo from PL2

    def test_ld_203_refill_push_allocates_later_load_hits(self):
        h = make_harness()
        data = _pattern_line(0x60)
        h.src_load.pending = make_load_req(paddr=0x208, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[0].want_refill is True
        h.pl2.out_refill.append(make_refill(0x200, data))
        tick(h, 2)  # push accept (staged) + commit
        h.src_load.pending = make_load_req(paddr=0x208, size=8, idx=2)
        tick(h, 2)
        r = h.sink_load.pop_all()[0]
        assert r.idx == 2
        assert r.data == _bytes_at(data, 0x208, 8)  # byte-exact
        assert len(h.pl2.load_reqs) == 1  # second access hit

    def test_ld_204_no_allocation_at_miss(self):
        h = make_harness()
        h.src_load.pending = make_load_req(paddr=0x300, size=8, idx=1)
        tick(h, 1)
        # Before any push the arrays never gained the line (I4).
        h.src_probe_a.pending = make_probe_req(tag=3, vaddr=0x300)
        h.src_probe_b.pending = make_probe_pa(tag=3, paddr=0x300)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is False
        assert r.data == 0
        # A second load to the line misses again and forwards again.
        h.src_load.pending = make_load_req(paddr=0x300, size=8, idx=2)
        tick(h, 1)
        assert len(h.pl2.load_reqs) == 2

    def test_ld_205_push_after_phase_a_commits_its_own_line(self):
        # R5 (2026-11-02): a push that lands AFTER Phase A in its accept
        # cycle must be staged and committed on a later edge -- never
        # committed against the previous cycle's victim/data staging.
        # A between-tick recv is exactly that late arrival.
        h = make_harness()
        data = _pattern_line(0x71)
        h.dut.pl2_refill_push(make_refill(0x200, data))
        assert h.dut.pending_refill is not None  # landed after Phase A
        tick(h, 1)  # Phase A stages it and clears the slot (R5)
        assert h.dut.pending_refill is None
        assert h.dut.next_refill_target is not None
        tick(h, 1)  # that edge commits the staged line
        assert h.dut.next_refill_target is None
        h.src_load.pending = make_load_req(paddr=0x208, size=8, idx=1)
        tick(h, 2)
        r = h.sink_load.pop_all()[0]
        assert r.data == _bytes_at(data, 0x208, 8)  # pushed content, not 0
        assert h.pl2.load_reqs == []  # hit: no refill request


# ======================================================================
# LD-3x: store absorb-completion (§5.3, P1, I1/I5) — §9 T3
# ======================================================================


class TestLD3StoreHit:
    def test_ld_301_store_absorbed_completion_before_pl2_traffic(self):
        # §9 T3 (§5.3, P1, I1/I5): lsq_dcache_store_resp at accept+1,
        # BEFORE any PL2 traffic; no array write at absorb (I5).
        h = make_harness()
        fill_line(h.dut, 0x300, _pattern_line(0x70), way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x304, size=4, data=0xAABBCCDD, idx=8, cbo_type=0
        )
        tick(h, 1)  # accept cycle: absorb staged + completion enqueued
        assert h.pl2.store_reqs == []  # P1: absorb sends no PL2 beat
        assert h.sink_store.count() == 0  # delivery is accept + 1
        assert h.dut.sbuf_empty == 0  # §1.17: absorbed, not yet drained
        idx = h.dut._extract_index(0x300)
        assert h.dut.state_data[idx][0] == _pattern_line(0x70)  # I5
        tick(h, 1)
        r = h.sink_store.pop_all()[0]
        assert r.idx == 8
        assert r.is_frag1 is False
        assert r.fault == 0  # I7: absorb-completed stores carry fault 0

    def test_ld_302_load_hit_sees_freshest_view(self):
        # §9 T5/I9 (§3.9 (f)): read paths return the freshest view — the
        # arrays overlaid with the buffered bytes (buffer wins where
        # masked; arrays fill the rest).
        h = make_harness()
        data = _pattern_line(0x80)
        fill_line(h.dut, 0x300, data, way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x304, size=4, data=0xCAFEBABE, idx=8
        )
        tick(h, 2)  # accept + absorb commit
        h.src_load.pending = make_load_req(paddr=0x304, size=4, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0xCAFEBABE
        # Only the addressed bytes differ from the array line (§3.9 (f)).
        h.src_load.pending = make_load_req(paddr=0x300, size=4, idx=2)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(data, 0x300, 4)
        h.src_load.pending = make_load_req(paddr=0x308, size=4, idx=3)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(data, 0x308, 4)

    def test_ld_303_store_completes_at_absorb_not_pl2_resp(self):
        # §9 T3 (superseded: "completes only after PL2 resp" — P1 now
        # completes at absorb): no PL2 store_resp is scripted at all.
        h = make_harness()
        fill_line(h.dut, 0x300, _pattern_line(0x90), way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x300, size=8, data=1, idx=4
        )
        tick(h, 2)
        r = h.sink_store.pop_all()[0]  # absorb-completion at accept + 1
        assert r.idx == 4 and r.fault == 0
        assert h.pl2.out_store_resp == []  # completion did not wait on PL2


# ======================================================================
# LD-4x: absorbed store on a cold line (§5.3/§5.4, P3 retired) — §9 T4
# ======================================================================


class TestLD4StoreMiss:
    def test_ld_401_miss_absorbed_no_array_write_drain_beat(self):
        # §9 T4 (§5.3/§5.4, P3, I5): absorb writes no array byte and never
        # allocates; the drain write is one masked cacheline write per
        # entry (fire-and-forget, no resp).  Hit rule (§3.9 (f)):
        # entry-partial + arrays-absent => MISS.
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0x408, size=4, data=0x12345678, idx=2
        )
        tick(h, 1)
        assert h.pl2.store_reqs == []  # P1: no forward at absorb
        assert h.dut.sbuf_empty == 0
        # 4 of the 8 word bytes covered, arrays absent => probe MISS.
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x408)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x408)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is False
        # The fire-and-forget drain write carries the merged bytes (§1.10
        # kind 1) exactly once — no response follows it (I10).
        drains = [q for q in h.pl2.store_reqs if q.line_mask != 0]
        assert len(drains) == 1
        q = drains[0]
        assert q.phys_addr == 0x400  # line_addr (§1.10 kind 1)
        assert q.size == 64
        assert not hasattr(q, "want_refill")  # §1.10: field gone with P3
        assert q.line_mask == 0xF << 8  # bytes 8..11 of the line
        assert q.line_data == 0x12345678 << (8 * 8)
        assert h.pl2.out_store_resp == []  # fire-and-forget (§1.11)

    def test_ld_402_later_push_cannot_clobber_buffered_bytes(self):
        # §9 T5 (§5.5, P4, I9): a refill push accepted while the store is
        # buffered cannot clobber the buffered bytes — the array commit
        # applies the freshest-view overlay (§3.9 (f), the no-clobber note).
        h = make_harness()
        base = _pattern_line(0xA0)
        h.pl2.store_rdy = False  # stall the drain; the entry stays (§3.8)
        h.src_store.pending = make_store_req(
            phys_addr=0x408, size=4, data=0x12345678, idx=2
        )
        tick(h, 2)  # absorbed + live (drain stalled)
        h.pl2.out_refill.append(make_refill(0x400, base))  # stale fill
        tick(h, 2)  # push staged + committed under the overlay (P4)
        h.src_load.pending = make_load_req(paddr=0x408, size=4, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0x12345678  # buffer wins
        h.src_load.pending = make_load_req(paddr=0x400, size=8, idx=3)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(base, 0x400, 8)


# ======================================================================
# LD-5x: push vs buffered store (§5.5, P4/I9) — §9 T5
# ======================================================================


class TestLD5PushStoreRace:
    def test_ld_501_push_same_cycle_store_overlay_at_commit(self):
        # §9 T5 (§5.5, P4/I9): the same-cycle store absorbs into the
        # Sbuffer (the staged-line merge of §3.4 (b) is SUPERSEDED); the
        # same-cycle read and the commit see/keep the freshest view.
        h = make_harness()
        base = _pattern_line(0xB0)
        h.pl2.out_refill.append(make_refill(0x500, base))
        h.src_store.pending = make_store_req(
            phys_addr=0x508, size=4, data=0xCAFEBABE, idx=2
        )
        tick(h, 1)  # push staged + store absorbed (same cycle)
        assert h.pl2.store_reqs == []  # P1: absorb is not a PL2 forward
        tick(h, 1)  # commit keeps the buffered bytes (P4 overlay)
        h.src_load.pending = make_load_req(paddr=0x508, size=4, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0xCAFEBABE
        h.src_load.pending = make_load_req(paddr=0x500, size=8, idx=3)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(base, 0x500, 8)

    def test_ld_502_push_same_cycle_load_sees_buffered_bytes(self):
        # §9 T5 (§4.3 hazard (2)): a same-cycle store's bytes are visible
        # to the same-cycle read through the freshest-view overlay (§3.9
        # (f)) — no staged-line merge needed.
        h = make_harness()
        base = _pattern_line(0xC0)
        h.pl2.out_refill.append(make_refill(0x500, base))
        h.src_store.pending = make_store_req(
            phys_addr=0x508, size=4, data=0x11112222, idx=2
        )
        h.src_load.pending = make_load_req(paddr=0x508, size=4, idx=1)
        tick(h, 2)
        r = h.sink_load.pop_all()[0]
        assert r.data == 0x11112222  # P4 forwarding: freshest view

    def test_ld_503_push_same_cycle_probe_sees_staged_data(self):
        h = make_harness()
        base = _pattern_line(0xD0)
        h.pl2.out_refill.append(make_refill(0x500, base))
        h.src_probe_a.pending = make_probe_req(tag=9, vaddr=0x508)
        h.src_probe_b.pending = make_probe_pa(tag=9, paddr=0x508)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is True  # staged-refill forwarding (P4/P6)
        assert r.data == _bytes_at(base, 0x508, 8)

    def test_ld_504_stale_fill_cannot_bypass_buffered_writes(self):
        # §9 T5 (§5.5 step 4, no-clobber note): a stale fill pushed after
        # the store was buffered never bypasses the buffered bytes — the
        # freshest-view overlay covers the commit and every read.
        h = make_harness()
        base = _pattern_line(0xE0)
        h.pl2.store_rdy = False  # stall the drain; the entry stays (§3.8)
        h.src_store.pending = make_store_req(
            phys_addr=0x608, size=4, data=0x77778888, idx=2
        )
        tick(h, 2)  # absorbed + live
        h.pl2.out_refill.append(make_refill(0x600, base))  # stale fill
        tick(h, 2)  # push committed under the overlay (P4)
        h.src_load.pending = make_load_req(paddr=0x608, size=4, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0x77778888
        expect = (base & ~(((1 << 32) - 1) << (8 * 8))) | (
            0x77778888 << (8 * 8)
        )
        assert h.dut.peek_line(0x600)[0] == expect  # §1.16 freshest view

    def test_ld_505_store_to_victim_line_dies_with_victim(self):
        # Store absorbed for line A while line C is pushed into A's PLRU
        # victim way: the local drain merge dies with the victim (§4.3
        # step 4) — the bytes already rode the fire-and-forget drain
        # write (§3.9 (b)) — and C is not corrupted.
        h = make_harness()
        line_a = _pattern_line(0x00)
        line_c = _pattern_line(0x22)
        fill_line(h.dut, 0x000, line_a, way=0)
        fill_line(h.dut, 0x100, _pattern_line(0x11), way=1)
        h.pl2.out_refill.append(make_refill(0x200, line_c))
        h.src_store.pending = make_store_req(
            phys_addr=0x004, size=4, data=0x55555555, idx=6
        )
        tick(h, 1)
        assert h.pl2.store_reqs == []  # P1: absorb is not a PL2 forward
        tick(h, 1)  # C commits over way 0 (PLRU victim), A departs
        ev = [e.line_addr for e in h.sink_evict.pop_all()]
        assert ev == [0x000]
        h.src_load.pending = make_load_req(paddr=0x200, size=8, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(line_c, 0x200, 8)
        # The absorbed store's bytes still reached PL2 via its drain write.
        drains = [q for q in h.pl2.store_reqs if q.line_mask != 0]
        assert len(drains) == 1
        assert drains[0].phys_addr == 0x000
        assert drains[0].line_mask == 0xF << 4


# ======================================================================
# LD-6x: NC/IO pass-through (§5.6, P5, I6)
# ======================================================================


class TestLD6NCIO:
    def test_ld_601_nc_load_never_cached(self):
        h = make_harness()
        h.src_load.pending = make_load_req(
            paddr=0x708, size=4, idx=2, memory_type=NC, cflow_hint=5
        )
        tick(h, 1)
        q = h.pl2.load_reqs[0]
        assert q.want_refill is False  # P5/I6 forced False
        assert q.memory_type == NC
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(
                idx=2, data=0x99, fault=0, cflow_hint=5,
                phys_addr=0x708, size=4,  # G-span echo (§1.9)
            )
        )
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0x99
        assert h.pl2.out_refill == []  # no push ever follows
        # A probe of the region fires (CG-1) and cannot hit (P5).
        h.src_probe_a.pending = make_probe_req(tag=4, vaddr=0x708)
        h.src_probe_b.pending = make_probe_pa(tag=4, paddr=0x708, memory_type=NC)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is False
        # The arrays never gained the line: a CACHEABLE access misses too.
        h.src_load.pending = make_load_req(paddr=0x708, size=4, idx=3)
        tick(h, 1)
        assert len(h.pl2.load_reqs) == 2
        assert h.pl2.load_reqs[1].want_refill is True

    def test_ld_602_io_store_pass_through(self):
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0x800, size=8, data=0x1, idx=1, memory_type=IO
        )
        tick(h, 1)
        q = h.pl2.store_reqs[0]
        assert not hasattr(q, "want_refill")  # §1.10: field gone with P3
        assert q.memory_type == IO
        h.src_probe_a.pending = make_probe_req(tag=6, vaddr=0x800)
        h.src_probe_b.pending = make_probe_pa(tag=6, paddr=0x800)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is False


# ======================================================================
# LD-11x: two-phase VIPT probe (§3.3, P6)
# ======================================================================


class TestLD11Probe:
    def test_ld_1101_probe_hit_word_extraction(self):
        h = make_harness()
        data = _pattern_line(0xF0)
        fill_line(h.dut, 0x100, data, way=0)
        for off in (0x00, 0x0C, 0x38):
            h.src_probe_a.pending = make_probe_req(tag=off, vaddr=0x100 + off)
            h.src_probe_b.pending = make_probe_pa(tag=off, paddr=0x100 + off)
            tick(h, 2)  # Phase B accept + delivery
            r = h.sink_probe.pop_all()[0]
            assert r.tag == off
            assert r.hit is True
            word_off = off & 0x38
            assert r.data == _bytes_at(data, 0x100 + word_off, 8)

    def test_ld_1102_probe_miss(self):
        h = make_harness()
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x100)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x100)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is False
        assert r.data == 0

    def test_ld_1103_probe_staged_refill_forwarding(self):
        h = make_harness()
        base = _pattern_line(0x01)
        h.pl2.out_refill.append(make_refill(0x900, base))
        h.src_probe_a.pending = make_probe_req(tag=2, vaddr=0x900)
        h.src_probe_b.pending = make_probe_pa(tag=2, paddr=0x900)
        tick(h, 2)
        r = h.sink_probe.pop_all()[0]
        assert r.hit is True
        assert r.data == _bytes_at(base, 0x900, 8)

    def test_ld_1104_pa_leg_memory_type_meaningful(self):
        h = make_harness()
        fill_line(h.dut, 0x100, _pattern_line(0x02), way=0)
        # PA leg NC: cannot hit even though the tag matches (I6, B5).
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x100, memory_type=NC)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x100, memory_type=NC)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is False
        # VA leg don't-care: VA-leg NC with PA-leg CACHEABLE hits.
        h.src_probe_a.pending = make_probe_req(tag=2, vaddr=0x100, memory_type=NC)
        h.src_probe_b.pending = make_probe_pa(tag=2, paddr=0x100, memory_type=CACHEABLE)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is True

    def test_ld_1105_probe_key_mismatch_asserts(self):
        h = make_harness()
        h.src_probe_b.pending = make_probe_pa(tag=99, paddr=0x100)
        with_exception = False
        try:
            tick(h, 1)
        except AssertionError:
            with_exception = True
        assert with_exception  # missing key = hard protocol error (§1.2)

    def test_ld_1106_probe_hits_do_not_touch_plru(self):
        # 2-way set 0: push A->way0, push B->way1 (PLRU=0).  Probe A (hit).
        # If probes touched PLRU the next victim would be B; uncached
        # policy keeps the victim at A (§11.2 decision 2).
        h = make_harness()
        h.pl2.out_refill.append(make_refill(0x000, _pattern_line(0x03)))
        tick(h, 2)
        h.pl2.out_refill.append(make_refill(0x100, _pattern_line(0x04)))
        tick(h, 2)
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x000)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x000)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is True
        h.pl2.out_refill.append(make_refill(0x200, _pattern_line(0x05)))
        tick(h, 2)
        ev = [e.line_addr for e in h.sink_evict.pop_all()]
        assert ev == [0x000]

    def test_ld_1107_cancel_frees_track_and_synthesizes_abort(self):
        # ADR 0059 cancel leg: a cancelled probe frees its parked track
        # entry and completes with the synthesized hit=False abort —
        # exactly one response per accepted probe (§3.3 abort semantics).
        h = make_harness()
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x100)
        tick(h, 1)  # Phase A parked
        assert h.dut.pending_probe_req[0] is not None
        h.src_probe_cancel.pending = make_probe_cancel(tag=1)
        tick(h, 2)  # cancel accept + abort delivery
        rs = h.sink_probe.pop_all()
        assert len(rs) == 1  # exactly one response for the accepted probe
        assert rs[0].tag == 1
        assert rs[0].hit is False  # synthesized abort
        assert rs[0].data == 0
        # Track entry released (both intake legs empty).
        assert all(e is None for e in h.dut.pending_probe_req)
        assert all(e is None for e in h.dut.pending_probe_cancel)
        tick(h, 2)
        assert h.sink_probe.pop_all() == []  # nothing further
        # The freed key is reusable: a fresh probe pair completes normally.
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x100)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x100)
        tick(h, 2)
        r2 = h.sink_probe.pop_all()[0]
        assert r2.tag == 1
        assert r2.hit is False  # empty arrays — plain miss, not an abort

    def test_ld_1108_cancel_releases_probe_track_slot(self):
        # The probe track is N_rd wide (§2.4): a full track blocks new
        # probes; a cancel frees its slot and its synthesized abort keeps
        # the response stream synchronized.
        h = make_harness()
        for tag in (1, 2, 3):
            h.src_probe_a.pending = make_probe_req(tag=tag, vaddr=0x100 * tag)
            tick(h, 1)  # park one track slot per probe
        assert all(e is not None for e in h.dut.pending_probe_req)
        # 4th probe cannot park — held at the source.
        h.src_probe_a.pending = make_probe_req(tag=4, vaddr=0x400)
        tick(h, 1)
        assert h.src_probe_a.pending is not None
        # Cancel tag=2: slot released, held probe parks; abort synthesized.
        h.src_probe_cancel.pending = make_probe_cancel(tag=2)
        tick(h, 2)
        assert h.src_probe_a.pending is None  # tag=4 accepted into the slot
        rs = h.sink_probe.pop_all()
        assert len(rs) == 1
        assert rs[0].tag == 2 and rs[0].hit is False
        # No PA for the cancelled key is accepted — the pair is complete.
        # (A PA here would be a protocol violation; the missing-key assert
        # is the same hard error the §1.2 contract states.)


# ======================================================================
# LD-12x: fault pass-through (I7)
# ======================================================================


class TestLD12Fault:
    def test_ld_1201_load_fault_verbatim(self):
        h = make_harness()
        h.src_load.pending = make_load_req(paddr=0xA00, size=8, idx=7)
        tick(h, 1)
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(idx=7, data=0, fault=2, cflow_hint=7)
        )
        tick(h, 2)
        assert h.sink_load.pop_all()[0].fault == 2

    def test_ld_1202_nc_store_fault_verbatim(self):
        # I7 (§1.7): absorb-completed cacheable stores carry fault 0;
        # NC/IO and cbo completions relay the PL2 fault verbatim.
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0xA00, size=8, data=0, idx=9, memory_type=NC
        )
        tick(h, 1)  # NC one-shot beat issues (Sbuffer empty, §3.9 (d))
        assert h.pl2.store_reqs[0].memory_type == NC
        h.pl2.out_store_resp.append(make_pl2_store_resp(idx=9, fault=5))
        tick(h, 2)
        assert h.sink_store.pop_all()[0].fault == 5

    def test_ld_1204_cacheable_store_fault_is_zero(self):
        # I7: an absorb-completed cacheable store carries fault 0 even if
        # the (fire-and-forget) drain path later reports a PL2 fault —
        # that lands in PL2's sticky debug flag (I7, §3.9 PL2 pattern).
        h = make_harness()
        h.src_store.pending = make_store_req(
            phys_addr=0xA08, size=4, data=0, idx=9
        )
        tick(h, 2)
        r = h.sink_store.pop_all()[0]
        assert r.idx == 9 and r.fault == 0

    def test_ld_1203_hit_paths_never_fault(self):
        h = make_harness()
        fill_line(h.dut, 0x100, _pattern_line(0x06), way=0)
        h.src_load.pending = make_load_req(paddr=0x100, size=8, idx=1)
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x100)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x100)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].fault == 0
        assert h.sink_probe.pop_all()[0].hit is True
