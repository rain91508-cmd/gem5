"""PL2CacheCL TB peek (observation API) tests — PL2_Block_Spec.md §1.12.

`peek_line(s, line_addr) -> Optional[int]` is a CL method call, NOT a
port: it returns the freshest 512-bit line content the block will commit
(valid array line — including a staged fill install — plus pending/unmerged
store merges the block has accepted) or None, read-only.  The TB checks
L1D BEFORE PL2 (§0 note); at rest the two peeks agree.
"""

from .conftest import (
    L1DPL2StoreReq,
    make_pl2,
    make_pl2_harness,
    preload_line,
    run,
    small_cfg,
)


def _merged(base, addr, size, data):
    off = addr & 63
    mask = ((1 << (size * 8)) - 1) << (off * 8)
    return (base & ~mask) | ((data & ((1 << (size * 8)) - 1)) << (off * 8))


def _pat(base_byte):
    return sum(((base_byte + i) & 0xFF) << (8 * i) for i in range(64))


class TestPL2Peek:
    def test_pl2_peek_hit_and_miss(self):
        dut = make_pl2(**small_cfg())
        data = _pat(0x11)
        la = 0x40
        assert dut.peek_line(la) is None  # miss: unknown line
        index = dut._index_of(la)
        way = 0
        dut._state_valid[index][way] = True
        dut._state_tag[index][way] = dut._tag_of(la)
        dut._state_data[index][way] = data
        assert dut.peek_line(la) == data  # hit: full 512-bit line
        assert dut.peek_line(0xC0) is None  # other line still unknown
        assert dut.peek_line(la + 4) == data  # any byte addr in the line

    def test_pl2_peek_pending_merge_visible(self):
        # REWRITTEN onto the drain-write form (dead-path deletion
        # 2026-11-08, ruling Q3): the staged-merge visibility property
        # (§1.12) survives on the §3.5 kind-1 masked cacheline merge;
        # scalar NONE/ZERO store beats are a protocol violation now
        # (§3.5 step 4).
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        base = _pat(0x22)
        la = 0x40
        preload_line(h, la, base, dirty=False, way=0)
        mask = 0xF << (8 * 8)  # line bytes 8..11
        h.inject_store(
            phys_addr=la, size=64, data=0,
            line_data=0xAABBCCDD << (8 * 8), line_mask=mask,
        )
        run(h, 1)  # accepted; merge staged, not yet committed
        expect = h.dut._merge_masked(base, mask, 0xAABBCCDD << (8 * 8))
        assert h.dut.peek_line(la) == expect  # pending merge visible
        index = h.dut._index_of(la)
        assert h.dut._state_data[index][0] == base  # commit still pending
        run(h, 1)  # commit
        assert h.dut.peek_line(la) == expect

    def test_pl2_peek_pending_slot_overlay(self):
        dut = make_pl2(**small_cfg())
        base = _pat(0x33)
        la = 0x40
        index = dut._index_of(la)
        dut._state_valid[index][0] = True
        dut._state_tag[index][0] = dut._tag_of(la)
        dut._state_data[index][0] = base
        # Accepted-but-unprocessed drain write in the intake slot
        # (gray-box; REWRITTEN onto the §3.5 kind-1 form — scalar store
        # beats are a protocol violation now, §3.5 step 4).
        mask = 0xF << (4 * 8)  # line bytes 4..7
        dut._pending_store_reqs[0] = L1DPL2StoreReq(
            phys_addr=la, size=64, data=0,
            line_data=0x11223344 << (4 * 8), line_mask=mask,
        )
        assert dut.peek_line(la) == dut._merge_masked(
            base, mask, 0x11223344 << (4 * 8)
        )
        # A maintenance op in the slot carries no store bytes: no overlay.
        dut._pending_store_reqs[0] = L1DPL2StoreReq(
            phys_addr=la + 4, size=4, data=0x11223344, cbo_type=1
        )
        assert dut.peek_line(la) == base
        # A drain write for another line does not touch this one.
        dut._pending_store_reqs[0] = L1DPL2StoreReq(
            phys_addr=la + 64, size=64, data=0,
            line_data=0x55667788, line_mask=0xF,
        )
        assert dut.peek_line(la) == base

    def test_pl2_peek_staged_install_visible(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        la = 0x40
        expect = h.mem.line_pattern(la)
        h.inject_load(phys_addr=la, size=8, idx=1, want_refill=False)
        seen_staged = False
        for _ in range(40):
            run(h, 1)
            if h.dut._next_arr_install:
                # The between-tick staged-install window: content known,
                # arrays not yet written.
                index = h.dut._index_of(la)
                assert not any(h.dut._state_valid[index])
                assert h.dut.peek_line(la) == expect
                seen_staged = True
                break
        assert seen_staged
        run(h, 1)  # commit
        index = h.dut._index_of(la)
        assert any(h.dut._state_valid[index])
        assert h.dut.peek_line(la) == expect

    def test_pl2_peek_is_read_only(self):
        h = make_pl2_harness(mem_latency=3, **small_cfg())
        base = _pat(0x55)
        la = 0x40
        preload_line(h, la, base, dirty=True, way=0)
        dut = h.dut
        before = (
            [row[:] for row in dut._state_valid],
            [row[:] for row in dut._state_data],
            [row[:] for row in dut._state_dirty],
            dut._state_repl_bits[:],
            [m.valid for m in dut._state_mshr],
        )
        for _ in range(3):
            assert dut.peek_line(la) == base
            assert dut.peek_line(0x1000) is None
        after = (
            [row[:] for row in dut._state_valid],
            [row[:] for row in dut._state_data],
            [row[:] for row in dut._state_dirty],
            dut._state_repl_bits[:],
            [m.valid for m in dut._state_mshr],
        )
        assert before == after  # no PLRU touch, no state change
