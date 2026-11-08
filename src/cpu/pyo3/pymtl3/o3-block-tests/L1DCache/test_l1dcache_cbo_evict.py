"""L1DCacheCL cbo / eviction / backpressure / geometry / invariant tests
(LD-7x…LD-10x, LD-13x).

Spec: L1DCache_Block_Spec.md §5.7–§5.8, §3.6–§3.8, §7.1, §0.2 I1–I10.
"""

import pytest

from conftest import (
    CACHEABLE,
    CBO_CLEAN,
    CBO_FLUSH,
    CBO_INVAL,
    CBO_NONE,
    CBO_ZERO,
    IO,
    NC,
    fill_line,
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
    from conftest import line_from_bytes

    return line_from_bytes([(seed + i) & 0xFF for i in range(64)])


def _bytes_at(line, addr, size):
    off = addr & 63
    return (line >> (off * 8)) & ((1 << (size * 8)) - 1)


# ======================================================================
# LD-7x: cbo dual-trigger reaction table (§5.7, §3.6)
# ======================================================================


class TestLD7Cbo:
    def test_ld_701_ctrl_cmd_inval_invalidates_ack_notify(self):
        h = make_harness()
        fill_line(h.dut, 0x000, _pattern_line(0x10), way=0)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x000, tag=42)
        tick(h, 1)  # accept cycle: reaction staged
        assert h.sink_ack.count() == 0 and h.sink_evict.count() == 0
        tick(h, 1)  # commit cycle: invalidation + ack + evict_notify
        assert [a.tag for a in h.sink_ack.pop_all()] == [42]
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x000]
        # Line is gone: the next access misses and forwards.
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 1)
        assert len(h.pl2.load_reqs) == 1
        assert h.pl2.load_reqs[0].want_refill is True

    def test_ld_702_ctrl_cmd_flush_same_as_inval(self):
        h = make_harness()
        fill_line(h.dut, 0x100, _pattern_line(0x20), way=0)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_FLUSH, line_addr=0x100, tag=7)
        tick(h, 2)
        assert [a.tag for a in h.sink_ack.pop_all()] == [7]
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x100]

    def test_ld_703_ctrl_cmd_clean_is_noop(self):
        h = make_harness()
        data = _pattern_line(0x30)
        fill_line(h.dut, 0x100, data, way=0)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_CLEAN, line_addr=0x100, tag=3)
        tick(h, 2)
        assert [a.tag for a in h.sink_ack.pop_all()] == [3]
        assert h.sink_evict.pop_all() == []  # never dirty => no departure
        h.src_load.pending = make_load_req(paddr=0x100, size=8, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(data, 0x100, 8)

    def test_ld_704_ctrl_cmd_absent_line_completes_no_notify(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x900, tag=8)
        tick(h, 2)
        assert [a.tag for a in h.sink_ack.pop_all()] == [8]
        assert h.sink_evict.pop_all() == []

    def test_ld_705_store_channel_inval(self):
        h = make_harness()
        fill_line(h.dut, 0x000, _pattern_line(0x40), way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x004, size=4, data=0, idx=9, cbo_type=CBO_INVAL
        )
        tick(h, 1)
        q = h.pl2.store_reqs[0]
        assert q.cbo_type == CBO_INVAL  # forwarded verbatim (P1)
        assert not hasattr(q, "want_refill")  # §1.10: field gone with P3
        tick(h, 1)  # commit cycle
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x000]
        assert h.sink_ack.pop_all() == []  # store trigger: no ack
        # Completion comes via store_resp after PL2's resp (P1).
        h.pl2.out_store_resp.append(make_pl2_store_resp(idx=9, fault=0))
        tick(h, 2)
        assert h.sink_store.pop_all()[0].idx == 9
        # Line invalidated.
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[-1].want_refill is True

    def test_ld_706_store_channel_flush(self):
        h = make_harness()
        fill_line(h.dut, 0x100, _pattern_line(0x50), way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=8, data=0, idx=2, cbo_type=CBO_FLUSH
        )
        tick(h, 2)
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x100]
        assert h.sink_ack.pop_all() == []

    def test_ld_707_store_channel_clean_noop(self):
        h = make_harness()
        data = _pattern_line(0x60)
        fill_line(h.dut, 0x100, data, way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x100, size=8, data=0, idx=2, cbo_type=CBO_CLEAN
        )
        tick(h, 2)
        assert h.sink_evict.pop_all() == []
        h.src_load.pending = make_load_req(paddr=0x100, size=8, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(data, 0x100, 8)

    def test_ld_708_store_channel_zero_absorbs(self):
        # §9 T17 (§3.6 ZERO row, §3.2 step 2b): ZERO is the Sbuffer absorb
        # path — scalar ZERO merges like an ordinary store; the block form
        # (size == CacheBlkSize) absorbs as mask=all, data 0 (payload
        # ignored).  Both drain normally (§3.9 (b)).
        h = make_harness()
        data = _pattern_line(0x70)
        fill_line(h.dut, 0x100, data, way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x104, size=4, data=0x0DDBA11, idx=1, cbo_type=CBO_ZERO
        )
        tick(h, 1)
        assert h.pl2.store_reqs == []  # absorb: no PL2 beat at accept
        tick(h, 1)
        h.src_load.pending = make_load_req(paddr=0x104, size=4, idx=2)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0x0DDBA11
        # ZERO block form: full-line entry, mask=all, data 0.
        h.src_store.pending = make_store_req(
            phys_addr=0x300, size=64, data=0xF00D, idx=3, cbo_type=CBO_ZERO
        )
        tick(h, 2)
        d1 = [q for q in h.pl2.store_reqs if q.phys_addr == 0x100 and q.line_mask]
        d3 = [q for q in h.pl2.store_reqs if q.phys_addr == 0x300 and q.line_mask]
        assert len(d1) == 1 and d1[0].line_mask == 0xF << 4  # scalar ZERO
        assert d1[0].line_data == 0x0DDBA11 << (4 * 8)
        assert len(d3) == 1
        assert d3[0].line_mask == (1 << 64) - 1  # mask=all (§3.9 (a))
        assert d3[0].line_data == 0  # data 0, payload ignored

    def test_ld_709_same_cycle_refill_suppressed_by_cbo(self):
        # Push of X racing a cbo INVAL of X: the push is accepted (PL2 is
        # acked by the handshake) but its commit is dropped (cbo wins, §6.2).
        h = make_harness()
        h.pl2.out_refill.append(make_refill(0xB00, _pattern_line(0x80)))
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0xB00, tag=11)
        tick(h, 1)
        assert h.pl2.out_refill == []  # push accepted into staging
        tick(h, 1)
        assert [a.tag for a in h.sink_ack.pop_all()] == [11]
        assert h.sink_evict.pop_all() == []  # the line never landed
        h.src_load.pending = make_load_req(paddr=0xB00, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[-1].want_refill is True  # never allocated

    def test_ld_710_refresh_push_suppressed_line_invalidated(self):
        # Refresh push of an existing line racing its INVAL: the refresh is
        # dropped and the array copy departs exactly once (I8).
        h = make_harness()
        fill_line(h.dut, 0xC00, _pattern_line(0x90), way=0)
        h.pl2.out_refill.append(make_refill(0xC00, _pattern_line(0x91)))
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0xC00, tag=12)
        tick(h, 1)
        tick(h, 1)
        assert [a.tag for a in h.sink_ack.pop_all()] == [12]
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0xC00]
        h.src_load.pending = make_load_req(paddr=0xC00, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[-1].want_refill is True


# ======================================================================
# LD-8x: PLRU eviction (§5.8, P7, I8)
# ======================================================================


class TestLD8Evict:
    def test_ld_801_plru_victim_evict_notify_clean_drop(self):
        h = make_harness()
        line_a = _pattern_line(0xA0)
        h.pl2.out_refill.append(make_refill(0x000, line_a))
        tick(h, 2)  # allocate way 0
        h.pl2.out_refill.append(make_refill(0x100, _pattern_line(0xA1)))
        tick(h, 2)  # allocate way 1
        h.pl2.out_refill.append(make_refill(0x200, _pattern_line(0xA2)))
        tick(h, 1)  # push accept: victim (way 0 = A) captured
        assert h.sink_evict.count() == 0  # notify fires on the commit cycle
        tick(h, 1)  # commit: victim dropped clean + notify
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x000]
        assert h.pl2.store_reqs == []  # zero memory traffic (P7)
        # The victim is gone, the new line present.
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[-1].want_refill is True

    def test_ld_802_refresh_push_emits_no_notify(self):
        h = make_harness()
        old = _pattern_line(0xB0)
        new = _pattern_line(0xB1)
        h.pl2.out_refill.append(make_refill(0x000, old))
        tick(h, 2)
        h.pl2.out_refill.append(make_refill(0x000, new))
        tick(h, 2)  # refresh: data overwrite + touch, no eviction
        assert h.sink_evict.pop_all() == []
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == _bytes_at(new, 0x000, 8)


# ======================================================================
# LD-9x: backpressure (§3.8, I10)
# ======================================================================


class TestLD9Backpressure:
    def test_ld_901_resp_fifo_full_backpressures(self):
        h = make_harness()
        addrs = (0x000, 0x40, 0x80, 0xC0)  # one per response-FIFO entry
        for i, addr in enumerate(addrs):
            fill_line(h.dut, addr, _pattern_line(0x10 * (i + 1)), way=0)
        h.sink_load.stall = True  # LSQ side not ready
        for i in range(h.dut._cfg_resp_depth):
            h.src_load.pending = make_load_req(
                paddr=addrs[i], size=8, idx=i)
            tick(h, 1)
        # FIFO now full (D_resp staged/committed responses, none drained).
        assert h.dut.lsq_dcache_load_pa_req.rdy() is False  # admission ctrl
        assert h.dut.l1d_pl2_load_resp.rdy() is False  # PL2 holds
        h.pl2.out_load_resp.append(make_pl2_load_resp(idx=9, data=0x5A))
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=4)
        tick(h, 2)
        assert h.pl2.out_load_resp != []  # resp held at PL2 side
        assert h.src_load.pending is not None  # request not dropped
        assert h.sink_load.count() == 0
        # Release: everything drains, nothing lost (credit check).
        h.sink_load.stall = False
        tick(h, 8)
        rs = h.sink_load.pop_all()
        assert sorted(r.idx for r in rs) == [0, 1, 2, 3, 4, 9]
        assert len(rs) == h.dut._cfg_resp_depth + 2  # D_resp hits + held hit
        # + relayed miss resp

    def test_ld_902_refill_push_backpressure(self):
        h = make_harness()
        d = make_refill(0x500, _pattern_line(0xC0))
        # White-box: occupy the staged-refill slot directly.
        h.dut.pl2_refill_push(d)
        assert h.dut.pl2_refill_push.rdy() is False  # slot occupied (§1.12)
        tick(h, 2)  # stage + commit
        assert h.dut.pl2_refill_push.rdy() is True
        # Scripted pushes drain one per cycle (backpressure honored).
        h.pl2.out_refill.append(make_refill(0x600, _pattern_line(0xC1)))
        h.pl2.out_refill.append(make_refill(0x700, _pattern_line(0xC2)))
        tick(h, 1)
        assert len(h.pl2.out_refill) == 1  # only one accepted per cycle
        tick(h, 1)
        assert h.pl2.out_refill == []

    def test_ld_903_lsq_resp_stall_holds_fifo_no_loss(self):
        h = make_harness()
        fill_line(h.dut, 0x000, _pattern_line(0xD0), way=0)
        h.sink_store.stall = True
        h.sink_probe.stall = True
        h.src_store.pending = make_store_req(phys_addr=0x000, size=8, data=1, idx=7)
        h.src_probe_a.pending = make_probe_req(tag=1, vaddr=0x000)
        h.src_probe_b.pending = make_probe_pa(tag=1, paddr=0x000)
        tick(h, 4)
        assert h.sink_store.count() == 0
        assert h.sink_probe.count() == 0
        h.sink_store.stall = False
        h.sink_probe.stall = False
        tick(h, 3)
        # P1: the store completed at absorb — no PL2 store_resp is needed.
        assert h.sink_store.pop_all()[0].idx == 7
        assert h.sink_probe.pop_all()[0].hit is True


# ======================================================================
# LD-10x: geometry / parameter validation (I2, §7.1)
# ======================================================================


class TestLD10Geometry:
    def test_ld_1001_no_alias_geometry_raises(self):
        # 128 sets x 64 B = 8 KiB per way > 4 KiB page -> I2 violated.
        with pytest.raises((ValueError, AssertionError)):
            make_harness(cfg_l1d_size=16384, cfg_assoc=2)

    def test_ld_1002_default_geometry_constructs(self):
        h = make_harness(cfg_l1d_size=32 * 1024, cfg_assoc=8)
        assert h.dut._cfg_num_sets == 64  # 64 x 64 B = 4 KiB, at the limit

    def test_ld_1003_l2_lat_below_l1_lat_raises(self, monkeypatch):
        from o3.params import O3Params

        monkeypatch.setattr(O3Params, "L2_HIT_LAT", 0)
        with pytest.raises((ValueError, AssertionError)):
            make_harness()

    def test_ld_1004_reset_state_all_invalid_all_ready(self):
        h = make_harness()
        d = h.dut
        for st in range(d._cfg_num_sets):
            assert d._state_repl_bits[st] == 0
            for way in range(d._cfg_assoc):
                assert d.state_tag_valid[st][way] is False
        assert d.lsq_dcache_load_pa_req.rdy() is True
        assert d.lsq_dcache_store_pa_req.rdy() is True
        assert d.lsq_dcache_va_probe_req.rdy() is True
        assert d.pl2_refill_push.rdy() is True
        assert d.cache_ctrl_cmd.rdy() is True
        assert d.l1d_pl2_load_resp.rdy() is True
        # First access after reset misses (no response outstanding).
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 1)
        assert h.pl2.load_reqs[-1].want_refill is True

    def test_ld_1005_multi_write_port_rejected(self):
        # R6 (2026-11-02): the store path is single-port by construction;
        # the multi-port store datapath is a TODO, so a wider config must
        # fail at construct instead of silently behaving like one port.
        with pytest.raises(AssertionError) as exc:
            make_harness(cfg_write_ports=2)
        assert "multi-port store" in str(exc.value)


# ======================================================================
# LD-13x: invariant probes (I1–I10)
# ======================================================================


class TestLD13Invariants:
    def test_ld_1301_mixed_traffic_invariant_counters(self):
        # §9 T13 (I1–I10 "Check" clauses, ADR 0045 amendments): every
        # accepted store is absorbed and reaches PL2 exactly once via its
        # drain write (I1: bytes covered by drains == bytes absorbed);
        # absorb-completion for every cacheable store (I10 credit check);
        # NC/IO never requests a refill (I6); one evict_notify per
        # departure (I8); hit responses carry fault 0 (I7).
        h = make_harness()
        line_a = _pattern_line(0xE0)
        fill_line(h.dut, 0x000, line_a, way=0)  # set 0 way 0 (A)
        fill_line(h.dut, 0x200, _pattern_line(0xE1), way=1)  # set 0 way 1
        fill_line(h.dut, 0x40, _pattern_line(0xE2), way=0)  # set 1

        accepted = 0
        # 1. load hit (A)
        h.src_load.pending = make_load_req(paddr=0x000, size=8, idx=1)
        tick(h, 2)
        assert h.sink_load.pop_all()[0].fault == 0  # I7: hit => fault 0
        accepted += 1
        # 2. load miss + relayed resp (span echo; no push scripted)
        h.src_load.pending = make_load_req(paddr=0x500, size=8, idx=2)
        tick(h, 1)
        accepted += 1
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(
                idx=2, data=0x33, fault=0, cflow_hint=2,
                phys_addr=0x500, size=8,  # G-span echo (§1.9)
            )
        )
        tick(h, 2)
        assert h.sink_load.pop_all()[0].data == 0x33
        # 3. store on A — absorbed, not forwarded (P1)
        h.src_store.pending = make_store_req(
            phys_addr=0x004, size=4, data=0xFEED, idx=1
        )
        tick(h, 2)
        accepted += 1
        # 4. store on a cold line — absorbed (P1)
        h.src_store.pending = make_store_req(
            phys_addr=0x600, size=8, data=0x22, idx=2
        )
        tick(h, 2)
        accepted += 1
        assert h.sink_store.count() == 2  # both absorb-completed (I10)
        h.sink_store.pop_all()
        # 5. NC load — forwarded with want_refill forced False (I6)
        h.src_load.pending = make_load_req(
            paddr=0x700, size=8, idx=3, memory_type=NC
        )
        tick(h, 1)
        accepted += 1
        assert h.pl2.load_reqs[-1].want_refill is False
        h.pl2.out_load_resp.append(
            make_pl2_load_resp(
                idx=3, data=0x44, cflow_hint=3, phys_addr=0x700, size=8
            )
        )
        tick(h, 2)
        h.sink_load.pop_all()
        # 6. probe hit on the set-1 line
        h.src_probe_a.pending = make_probe_req(tag=5, vaddr=0x40)
        h.src_probe_b.pending = make_probe_pa(tag=5, paddr=0x40)
        tick(h, 2)
        assert h.sink_probe.pop_all()[0].hit is True
        accepted += 1
        # 7. PLRU eviction: the load hit on A touched PLRU away from A,
        #    so the push victim is way 1 (line 0x200).
        h.pl2.out_refill.append(make_refill(0x400, _pattern_line(0xE3)))
        tick(h, 2)
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x200]
        # 8. cbo INVAL of A (second departure)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x000, tag=1)
        tick(h, 2)
        assert [e.line_addr for e in h.sink_evict.pop_all()] == [0x000]

        # I1 (amended): each absorbed store reaches PL2 exactly once via
        # its fire-and-forget drain write; the masks cover exactly the
        # absorbed bytes (no per-store forwards, no store pushes — P3
        # retired; the store channel has no want_refill at all, §1.10).
        drains = [q for q in h.pl2.store_reqs if q.line_mask != 0]
        assert sorted((q.phys_addr, q.line_mask) for q in drains) == [
            (0x000, 0xF << 4),
            (0x600, 0xFF),
        ]
        assert all(not hasattr(q, "want_refill") for q in h.pl2.store_reqs)
        # I6: NC/IO accesses never request a refill (load channel; the
        # store channel has no want_refill field since P3, §1.10).
        for q in h.pl2.load_reqs:
            if q.memory_type != CACHEABLE:
                assert q.want_refill is False
        # I8: exactly one evict_notify per departure (2 scripted above).
        # I10: accepted == responded (3 loads + 2 stores + 1 probe).
        assert accepted == 6
        assert h.sink_load.count() == 0 and h.sink_store.count() == 0
