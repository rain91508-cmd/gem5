"""L1DCacheCL TB peek (observation API) tests — spec §1.16.

`peek_line(s, line_addr) -> Optional[int]` is a CL method call, NOT a
port: it returns the P4 freshest view (arrays/staged content overlaid
with the line's live Sbuffer entry bytes and same-cycle intake store
bytes — §3.9 (f)) or None, with no PLRU touch and no state change.  The
TB checks L1D BEFORE PL2 (§0 note): an in-flight write-through window
makes L1D fresher than PL2; at rest they agree (freshness-order test
below wires the real L1D against the real PL2 through registered channel
stubs).
"""

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    DefaultPassGroup,
    U,
    update_ff,
    update_once,
)

from conftest import (
    InputSource,
    RespSink,
    fill_line,
    line_from_bytes,
    make_harness,
    make_refill,
    make_store_req,
    tick,
)
from o3.interfaces.cache_ctrl_ifc import CacheCtrlAck, CacheCtrlCmd, EvictNotify
from o3.interfaces.l1d_pl2_ifc import (
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from o3.interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    LoadToDCacheReq,
    StoreDCacheResp,
    StoreToDCacheReq,
    VAProbePA,
    VAProbeReq,
    VAProbeResp,
)
from o3.pl2_cache_cl import PL2MemReq, PL2MemResp

# ----------------------------------------------------------------------
# Freshness-order harness: real L1DCacheCL + real PL2CacheCL.
#
# Direct L1D<->PL2 wiring does not elaborate (same-tick scheduling loop
# through the two blocks' internal M(recv)<U(...) chains), so the channels
# are registered 1-entry stubs (recv -> @update_ff register -> forward).
# That register boundary is also exactly the "in-flight write-through
# window" the §0 freshness note describes.
# ----------------------------------------------------------------------


class RegChannel(Component):
    """Registered 1-entry channel (see module docstring)."""

    def construct(s, Type):
        s.pending_in = None
        s.pending_out = None

        def _recv(msg):
            s.pending_in = msg

        s.recv = CalleeIfcCL(
            method=_recv, rdy=lambda: s.pending_in is None, Type=Type
        )
        s.send = CallerIfcCL(Type=Type)

        @update_ff
        def up_reg():
            if s.reset:
                s.pending_in = None
                s.pending_out = None
            else:
                if s.pending_out is None and s.pending_in is not None:
                    s.pending_out = s.pending_in
                    s.pending_in = None

        @update_once
        def up_fwd():
            if s.pending_out is not None and s.send.rdy():
                s.send(s.pending_out)
                s.pending_out = None

        s.up_fwd = up_fwd


class MemStub(Component):
    """Minimal auto-responding memory (no traffic in the peek tests)."""

    def construct(s, latency=4):
        s.latency = latency
        s.reqs = []
        s._pending = []
        s._mem = {}

        def _recv(req: PL2MemReq):
            s.reqs.append(req)
            line_addr = req.paddr & ~63
            line = s._mem.get(line_addr, 0)
            if req.is_write:
                data = 0
            elif req.size == 64:
                data = line
            else:
                off = req.paddr & 63
                data = (line >> (off * 8)) & ((1 << (req.size * 8)) - 1)
            s._pending.append({"id": req.id, "data": data, "left": s.latency})

        s.recv_req = CalleeIfcCL(
            method=_recv, rdy=lambda: len(s._pending) < 16, Type=PL2MemReq
        )
        s.resp = CallerIfcCL(Type=PL2MemResp)

        @update_ff
        def up_adv():
            if s.reset:
                s._pending = []
            else:
                for e in s._pending:
                    if e["left"] > 0:
                        e["left"] -= 1

        @update_once
        def up_send():
            for i in range(len(s._pending)):
                e = s._pending[i]
                if e["left"] > 0 or not s.resp.rdy():
                    continue
                s.resp(PL2MemResp(id=e["id"], data=e["data"], error=False))
                s._pending.pop(i)
                return

        s.up_send = up_send


class PeekWireHarness(Component):
    """Real L1D + real PL2 + registered channels + memory stub."""

    def construct(s):
        from o3.l1dcache_cl import L1DCacheCL
        from o3.pl2_cache_cl import PL2CacheCL

        s.l1d = L1DCacheCL(cfg_l1d_size=512, cfg_assoc=2)
        s.pl2 = PL2CacheCL(
            cfg_pl2_size=512,
            cfg_assoc=2,
            cfg_num_mshrs=2,
            cfg_max_waiters=4,
            cfg_num_wb_entries=2,
            cfg_num_nc_slots=2,
            cfg_push_queue_depth=2,
        )

        s.ch_load_req = RegChannel(Type=L1DPL2LoadReq)
        s.ch_store_req = RegChannel(Type=L1DPL2StoreReq)
        s.ch_load_resp = RegChannel(Type=L1DPL2LoadResp)
        s.ch_store_resp = RegChannel(Type=L1DPL2StoreResp)
        s.ch_push = RegChannel(Type=PL2RefillPush)
        s.mem = MemStub()

        # L1D <-> PL2 through registered channels
        s.l1d.l1d_pl2_load_req //= s.ch_load_req.recv
        s.ch_load_req.send //= s.pl2.l1d_pl2_load_req
        s.l1d.l1d_pl2_store_req //= s.ch_store_req.recv
        s.ch_store_req.send //= s.pl2.l1d_pl2_store_req
        s.pl2.l1d_pl2_load_resp //= s.ch_load_resp.recv
        s.ch_load_resp.send //= s.l1d.l1d_pl2_load_resp
        s.pl2.l1d_pl2_store_resp //= s.ch_store_resp.recv
        s.ch_store_resp.send //= s.l1d.l1d_pl2_store_resp
        s.pl2.pl2_refill_push //= s.ch_push.recv
        s.ch_push.send //= s.l1d.pl2_refill_push

        # PL2 memory port + control-plane tie-offs
        s.pl2.pl2_mem_req //= s.mem.recv_req
        s.mem.resp //= s.pl2.pl2_mem_resp
        s.pl2_ctrl_src = InputSource(Type=CacheCtrlCmd)
        s.pl2_ctrl_src.send //= s.pl2.cache_ctrl_cmd
        s.pl2_ack_sink = RespSink(Type=CacheCtrlAck)
        s.pl2.cache_ctrl_ack //= s.pl2_ack_sink.recv

        # LSQ-side sources/sinks for L1D (store/load only exercised here)
        s.src_store = InputSource(Type=StoreToDCacheReq)
        s.src_load = InputSource(Type=LoadToDCacheReq)
        s.src_probe_a = InputSource(Type=VAProbeReq)
        s.src_probe_b = InputSource(Type=VAProbePA)
        s.src_ctrl = InputSource(Type=CacheCtrlCmd)
        s.src_store.send //= s.l1d.lsq_dcache_store_pa_req
        s.src_load.send //= s.l1d.lsq_dcache_load_pa_req
        s.src_probe_a.send //= s.l1d.lsq_dcache_va_probe_req
        s.src_probe_b.send //= s.l1d.lsq_dcache_va_probe_pa
        s.src_ctrl.send //= s.l1d.cache_ctrl_cmd

        s.sink_load = RespSink(Type=LoadDCacheResp)
        s.sink_store = RespSink(Type=StoreDCacheResp)
        s.sink_probe = RespSink(Type=VAProbeResp)
        s.sink_ack = RespSink(Type=CacheCtrlAck)
        s.sink_evict = RespSink(Type=EvictNotify)
        s.l1d.lsq_dcache_load_resp //= s.sink_load.recv
        s.l1d.lsq_dcache_store_resp //= s.sink_store.recv
        s.l1d.lsq_dcache_va_probe_resp //= s.sink_probe.recv
        s.l1d.cache_ctrl_ack //= s.sink_ack.recv
        s.l1d.evict_notify //= s.sink_evict.recv

        s.add_constraints(
            U(s.src_store.up_drive) < U(s.l1d.up_once_stage_refill),
            U(s.src_load.up_drive) < U(s.l1d.up_once_stage_refill),
            U(s.src_probe_a.up_drive) < U(s.l1d.up_once_stage_refill),
            U(s.src_probe_b.up_drive) < U(s.l1d.up_once_stage_refill),
            U(s.src_ctrl.up_drive) < U(s.l1d.up_once_stage_refill),
            U(s.src_probe_a.up_drive) < U(s.src_probe_b.up_drive),
        )


def _preload_pl2(h, line_addr, line_data, way=0):
    dut = h.pl2
    index = dut._index_of(line_addr)
    tag = dut._tag_of(line_addr)
    dut._state_valid[index][way] = True
    dut._state_tag[index][way] = tag
    dut._state_data[index][way] = line_data
    dut._state_dirty[index][way] = False


def _merged(base, addr, size, data):
    off = addr & 63
    mask = ((1 << (size * 8)) - 1) << (off * 8)
    return (base & ~mask) | ((data & ((1 << (size * 8)) - 1)) << (off * 8))


class TestL1DPeek:
    def test_peek_hit_and_miss(self):
        h = make_harness()
        data = line_from_bytes([0x11] * 64)
        assert h.dut.peek_line(0x40) is None  # miss: unknown line
        fill_line(h.dut, 0x40, data, way=0)
        assert h.dut.peek_line(0x40)[0] == data  # hit: full 512-bit line
        assert h.dut.peek_line(0x80) is None  # other set still unknown
        assert h.dut.peek_line(0x44)[0] == data  # any byte addr in the line

    def test_peek_staged_refill_visible(self):
        h = make_harness()
        data = line_from_bytes([0x22] * 64)
        h.pl2.out_refill.append(make_refill(0x40, data))
        tick(h, 1)  # push accepted, staged (P4); consumer cleared the slot
        assert h.dut.pending_refill is None  # R5: no carry across the edge
        assert h.dut.next_refill_target is not None
        assert h.dut.peek_line(0x40)[0] == data  # staged content visible
        tick(h, 1)  # committed into the arrays
        assert h.dut.next_refill_target is None
        assert h.dut.peek_line(0x40)[0] == data

    def test_peek_staged_refill_same_cycle_store_overlay(self):
        # §9 T5 (P4, §5.5): the staged-line store merge of §3.4 (b) is
        # SUPERSEDED — the freshest-view overlay (§3.9 (f)) makes the
        # same-cycle store's bytes visible over the staged line and keeps
        # them through the commit.
        h = make_harness()
        data = line_from_bytes([0x33] * 64)
        h.pl2.out_refill.append(make_refill(0x40, data))
        h.src_store.pending = make_store_req(
            phys_addr=0x40, size=8, data=0xDEADBEEF, idx=1
        )
        tick(h, 1)  # refill staged + store absorbed; overlay = freshest
        expect = _merged(data, 0x40, 8, 0xDEADBEEF)
        assert h.dut.peek_line(0x40)[0] == expect
        tick(h, 1)
        assert h.dut.peek_line(0x40)[0] == expect  # commit keeps the content

    def test_peek_absorb_writes_no_array_until_drain(self):
        # §1.16 freshest view (§3.9 (f)): the store bytes overlay the
        # array line at peek time, but absorb writes no array byte (I5) —
        # the array merge lands only with the Sbuffer drain commit.
        h = make_harness()
        base = line_from_bytes([0x44] * 64)
        fill_line(h.dut, 0x40, base, way=0)
        h.src_store.pending = make_store_req(
            phys_addr=0x48, size=4, data=0xAABBCCDD, idx=2
        )
        tick(h, 1)  # store absorbed (staged); arrays untouched (I5)
        expect = _merged(base, 0x48, 4, 0xAABBCCDD)
        assert h.dut.peek_line(0x40)[0] == expect  # freshest view (§1.16)
        idx = h.dut._extract_index(0x40)
        assert h.dut.state_data[idx][0] == base  # no array write at absorb
        tick(h, 1)  # drain write + local merge commit (§3.9 (b))
        assert h.dut.peek_line(0x40)[0] == expect

    def test_peek_is_read_only(self):
        h = make_harness()
        base = line_from_bytes([0x55] * 64)
        fill_line(h.dut, 0x40, base, way=0)
        idx = h.dut._extract_index(0x40)
        before = (
            [row[:] for row in h.dut.state_tag_valid],
            [row[:] for row in h.dut.state_data],
            h.dut._state_repl_bits[:],
        )
        for _ in range(3):
            assert h.dut.peek_line(0x40)[0] == base
            assert h.dut.peek_line(0x9999) is None
        after = (
            [row[:] for row in h.dut.state_tag_valid],
            [row[:] for row in h.dut.state_data],
            h.dut._state_repl_bits[:],
        )
        assert before == after  # no PLRU touch, no state change
        assert h.dut._state_repl_bits[idx] == before[2][idx]

    def test_peek_freshness_order_l1d_before_pl2(self):
        h = PeekWireHarness()
        h.apply(DefaultPassGroup())
        h.sim_reset()
        X = 0x40
        base = line_from_bytes([0xA5] * 64)
        fill_line(h.l1d, X, base, way=0)
        _preload_pl2(h, X, base, way=0)
        expect = _merged(base, X, 8, 0x1122334455667788)

        h.src_store.pending = make_store_req(
            phys_addr=X, size=8, data=0x1122334455667788, idx=1
        )
        tick(h, 1)  # L1D accepts + absorbs (Sbuffer); drain not yet done
        # In-flight write-through window: L1D is fresher than PL2.
        assert h.l1d.peek_line(X)[0] == expect
        assert h.pl2.peek_line(X) == base
        tick(h, 2)  # drain write rides the registered channel; PL2 merges
        # At rest they agree.
        assert h.l1d.peek_line(X)[0] == expect
        assert h.pl2.peek_line(X) == expect
        assert h.l1d.peek_line(X)[0] == h.pl2.peek_line(X)
