"""CacheCtrlCL release-path tests (CC-1x): evict_notify -> release forwarding.

Spec: CacheCtrl_Block_Spec.md §3.1, §3.5, §5.1/§5.4, invariants I1/I5/I6.
The `release` edge is TB-sunk this round (v1 ruling, spec §1.2); the block
must still behave exactly as the producer: FIFO order, registered 1/cycle
delivery, rdy backpressure, no loss, no duplication.
"""

import pytest

from conftest import (
    make_evict,
    make_harness,
    tick,
)


def _release_lines(h):
    return [e.line_addr for e in h.sink_release.pop_all()]


def _wait_until(pred, h, max_ticks=40):
    for _ in range(max_ticks):
        if pred():
            return
        tick(h, 1)
    raise AssertionError("timeout waiting for condition")


class TestCC1Release:
    def test_cc_101_single_evict_forwarded_registered(self):
        h = make_harness()
        h.src_evict.pending = make_evict(0x40)
        tick(h, 1)  # accept cycle
        assert h.sink_release.count() == 0  # registered intake: not yet
        tick(h, 1)  # enqueue edge + FIFO drain
        assert _release_lines(h) == [0x40]

    def test_cc_102_forward_order_preserved(self):
        h = make_harness()
        for la in (0x40, 0x80, 0xC0):
            h.src_evict.pending = make_evict(la)
            tick(h, 1)
        tick(h, 3)
        assert _release_lines(h) == [0x40, 0x80, 0xC0]

    def test_cc_103_drain_rate_one_per_cycle(self):
        h = make_harness()
        h.sink_release.stall = True
        for la in (0x40, 0x80, 0xC0, 0x100):
            h.src_evict.pending = make_evict(la)
            tick(h, 1)
        tick(h, 1)  # last notify reaches the queue
        assert h.dut.state_release_count == 4
        assert h.sink_release.count() == 0
        h.sink_release.stall = False
        tick(h, 1)
        assert h.sink_release.count() == 1  # 1/cycle
        tick(h, 1)
        assert h.sink_release.count() == 2
        tick(h, 2)
        assert _release_lines(h) == [0x40, 0x80, 0xC0, 0x100]

    def test_cc_104_backpressure_holds_without_loss(self):
        h = make_harness(cfg_release_q_depth=4)
        h.sink_release.stall = True
        for i in range(5):
            h.src_evict.pending = make_evict(0x40 * (i + 1))
            tick(h, 1)
        tick(h, 2)
        # Queue full (depth 4), the 5th notify held at the source.
        assert h.dut.state_release_count == 4
        assert h.src_evict.pending is not None
        assert h.sink_release.count() == 0
        h.sink_release.stall = False
        _wait_until(lambda: h.sink_release.count() == 5, h)
        assert _release_lines(h) == [0x40, 0x80, 0xC0, 0x100, 0x140]

    def test_cc_105_intake_rdy_deasserts_and_recovers(self):
        h = make_harness(cfg_release_q_depth=2)
        assert h.dut.evict_notify.rdy() is True
        h.sink_release.stall = True
        for i in range(3):
            h.src_evict.pending = make_evict(0x40 * (i + 1))
            tick(h, 1)
        tick(h, 1)
        assert h.dut.state_release_count == 2
        assert h.dut.evict_notify.rdy() is False  # queue full
        assert h.src_evict.pending is not None  # held, not dropped
        h.sink_release.stall = False
        _wait_until(lambda: h.dut.evict_notify.rdy() is True, h)
        _wait_until(lambda: h.sink_release.count() == 3, h)
        assert _release_lines(h) == [0x40, 0x80, 0xC0]

    def test_cc_106_exactly_once_no_duplicates(self):
        h = make_harness()
        for la in (0x40, 0x80, 0xC0):
            h.src_evict.pending = make_evict(la)
            tick(h, 1)
        tick(h, 10)  # long quiescence: nothing re-fires
        assert _release_lines(h) == [0x40, 0x80, 0xC0]

    def test_cc_107_order_survives_intermittent_backpressure(self):
        h = make_harness(cfg_release_q_depth=4)
        lines = [0x40, 0x80, 0xC0, 0x100, 0x140, 0x180]
        got = []
        for i, la in enumerate(lines):
            h.src_evict.pending = make_evict(la)
            h.sink_release.stall = (i % 2 == 0)  # alternate stalls
            tick(h, 2)
        h.sink_release.stall = False
        _wait_until(lambda: h.sink_release.count() >= 6, h)
        got = _release_lines(h)
        assert got == lines

    def test_cc_108_unaligned_line_addr_asserts(self):
        h = make_harness()
        h.src_evict.pending = make_evict(0x41)  # not 64B-aligned
        with pytest.raises(AssertionError):
            tick(h, 1)

    def test_cc_109_reset_drops_queued_releases(self):
        h = make_harness()
        h.sink_release.stall = True
        for la in (0x40, 0x80):
            h.src_evict.pending = make_evict(la)
            tick(h, 1)
        tick(h, 2)
        assert h.dut.state_release_count >= 1
        # sim_reset runs an update pass before the clearing edge, so the
        # sink stays backpressured through the reset window (§6.3: only
        # state accepted pre-reset that was already in flight may race).
        h.sim_reset()
        assert h.dut.state_release_count == 0
        assert h.dut.evict_notify.rdy() is True
        h.sink_release.stall = False
        tick(h, 4)
        assert h.sink_release.count() == 0  # no stale release after reset
        # Fresh notify forwards normally after reset.
        h.src_evict.pending = make_evict(0xC0)
        _wait_until(lambda: h.sink_release.count() == 1, h)
        assert _release_lines(h) == [0xC0]
