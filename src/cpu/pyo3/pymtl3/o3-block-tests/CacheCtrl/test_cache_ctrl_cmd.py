"""CacheCtrlCL command-path tests (CC-2x/CC-3x/CC-4x): fan-out, ack
aggregation, validation, reset, and cross-path independence.

Spec: CacheCtrl_Block_Spec.md §3.2–§3.4, §5.2/§5.3/§5.5, invariants
I2 (one command at a time), I3 (fan-out identity), I4 (aggregate ack,
tag echo), I5 (op domain), I6 (reset).
"""

import pytest

from conftest import (
    CBO_CLEAN,
    CBO_FLUSH,
    CBO_INVAL,
    make_ack,
    make_ctrl_cmd,
    make_evict,
    make_harness,
    tick,
)


def _wait_until(pred, h, max_ticks=60):
    for _ in range(max_ticks):
        if pred():
            return
        tick(h, 1)
    raise AssertionError("timeout waiting for condition")


def _cmd_sig(c):
    return (c.op, c.line_addr, c.tag)


def _wait_dispatch(h, n):
    _wait_until(
        lambda: len(h.target_l1d.cmds) >= n and len(h.target_pl2.cmds) >= n,
        h,
    )


def _ack_both(h, tag):
    h.target_l1d.out_ack.append(make_ack(tag=tag))
    h.target_pl2.out_ack.append(make_ack(tag=tag))


def _ack_tags(h):
    return [a.tag for a in h.sink_ack.pop_all()]


class TestCC2CmdFanout:
    def test_cc_201_fanout_to_both_targets(self):
        h = make_harness()
        cmd = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=5)
        h.src_ctrl.pending = cmd
        _wait_dispatch(h, 1)
        assert _cmd_sig(h.target_l1d.cmds[0]) == (CBO_INVAL, 0x40, 5)
        assert _cmd_sig(h.target_pl2.cmds[0]) == (CBO_INVAL, 0x40, 5)
        # No aggregate before both targets ack.
        _ack_both(h, 5)
        tick(h, 1)
        assert h.sink_ack.count() == 0
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [5]

    def test_cc_202_fanout_verbatim_across_cmds(self):
        h = make_harness()
        specs = [
            (CBO_CLEAN, 0x80, 0x11),
            (CBO_FLUSH, 0x12340, 0x22),
            (CBO_INVAL, 0xC0, 0x1234),
        ]
        for op, la, tag in specs:
            h.src_ctrl.pending = make_ctrl_cmd(op=op, line_addr=la, tag=tag)
            _wait_dispatch(h, len(h.target_l1d.cmds) + 1)
            _ack_both(h, tag)
            _wait_until(lambda: h.sink_ack.count() >= 1, h)
            assert _ack_tags(h) == [tag]
        for target in (h.target_l1d, h.target_pl2):
            assert [_cmd_sig(c) for c in target.cmds] == specs

    def test_cc_203_slow_target_holds_its_dispatch(self):
        h = make_harness()
        h.target_l1d.cmd_rdy = False
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=5)
        _wait_until(lambda: len(h.target_pl2.cmds) == 1, h)
        tick(h, 3)
        assert h.target_l1d.cmds == []  # held: per-target rdy backpressure
        # The fast target's ack alone must NOT complete the command.
        h.target_pl2.out_ack.append(make_ack(tag=5))
        tick(h, 4)
        assert h.sink_ack.count() == 0
        # Release the slow target: same cmd (same tag) fans out late.
        h.target_l1d.cmd_rdy = True
        _wait_until(lambda: len(h.target_l1d.cmds) == 1, h)
        assert _cmd_sig(h.target_l1d.cmds[0]) == (CBO_INVAL, 0x40, 5)
        h.target_l1d.out_ack.append(make_ack(tag=5))
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [5]

    def test_cc_204_one_command_at_a_time(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=11)
        tick(h, 1)  # cmd1 accepted
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_CLEAN, line_addr=0x80, tag=22)
        _wait_dispatch(h, 1)
        tick(h, 3)
        # cmd2 buffers at the intake while cmd1 is in flight (I2).
        assert [c.tag for c in h.target_l1d.cmds] == [11]
        assert [c.tag for c in h.target_pl2.cmds] == [11]
        _ack_both(h, 11)
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        _wait_dispatch(h, 2)
        assert [c.tag for c in h.target_l1d.cmds] == [11, 22]
        assert [c.tag for c in h.target_pl2.cmds] == [11, 22]
        _ack_both(h, 22)
        _wait_until(lambda: h.sink_ack.count() == 2, h)
        assert _ack_tags(h) == [11, 22]

    @pytest.mark.parametrize("bad_op", [0, 4, 5])
    def test_cc_205_invalid_op_asserts(self, bad_op):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=bad_op, line_addr=0x40, tag=1)
        with pytest.raises(AssertionError):
            tick(h, 1)

    def test_cc_206_unaligned_line_addr_asserts(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x41, tag=1)
        with pytest.raises(AssertionError):
            tick(h, 1)


class TestCC3AckAggregate:
    def test_cc_301_aggregate_fires_after_both_acks(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_FLUSH, line_addr=0x40, tag=7)
        _wait_dispatch(h, 1)
        h.target_l1d.out_ack.append(make_ack(tag=7))
        tick(h, 4)
        assert h.sink_ack.count() == 0  # one ack is not enough
        assert h.dut.state_cmd.valid is True
        h.target_pl2.out_ack.append(make_ack(tag=7))
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [7]

    def test_cc_302_late_ack_target_holds_aggregate(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x80, tag=9)
        _wait_dispatch(h, 1)
        h.target_pl2.out_ack.append(make_ack(tag=9))  # early ack
        tick(h, 6)
        assert h.sink_ack.count() == 0  # late target holds the aggregate
        h.target_l1d.out_ack.append(make_ack(tag=9))  # late ack
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [9]

    def test_cc_303_aggregate_tag_echoes_command(self):
        h = make_harness()
        for tag in (0x1, 0x1234, 0xFFFF):
            h.src_ctrl.pending = make_ctrl_cmd(
                op=CBO_INVAL, line_addr=0x40, tag=tag
            )
            _wait_dispatch(h, len(h.target_l1d.cmds) + 1)
            _ack_both(h, tag)
            _wait_until(lambda: h.sink_ack.count() >= 1, h)
            assert _ack_tags(h) == [tag]

    def test_cc_304_aggregate_fires_exactly_once(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=3)
        _wait_dispatch(h, 1)
        _ack_both(h, 3)
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        tick(h, 8)  # quiescence: no re-fire
        assert h.sink_ack.count() == 1
        assert h.target_l1d.cmds == h.target_pl2.cmds and len(
            h.target_l1d.cmds
        ) == 1

    def test_cc_305_aggregate_backpressure_blocks_completion(self):
        h = make_harness()
        h.sink_ack.stall = True
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=6)
        _wait_dispatch(h, 1)
        _ack_both(h, 6)
        tick(h, 4)
        assert h.sink_ack.count() == 0  # consumer not ready: held
        assert h.dut.state_cmd.valid is True  # completion not committed
        h.sink_ack.stall = False
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [6]
        # The next command proceeds once the aggregate retired.
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_CLEAN, line_addr=0x80, tag=8)
        _wait_dispatch(h, 2)
        _ack_both(h, 8)
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [8]

    def test_cc_306_wrong_tag_ack_asserts(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=5)
        _wait_dispatch(h, 1)
        h.target_l1d.out_ack.append(make_ack(tag=6))  # tag echo violated
        with pytest.raises(AssertionError):
            _wait_until(lambda: h.sink_ack.count() == 1, h)

    def test_cc_307_unsolicited_ack_asserts(self):
        h = make_harness()
        h.target_l1d.out_ack.append(make_ack(tag=1))  # no command in flight
        with pytest.raises(AssertionError):
            tick(h, 3)


class TestCC4ResetAndInteraction:
    def test_cc_401_reset_clears_inflight_cmd(self):
        h = make_harness()
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=7)
        _wait_dispatch(h, 1)
        assert h.dut.state_cmd.valid is True
        h.sim_reset()
        assert h.dut.state_cmd.valid is False
        h.target_l1d.cmds.clear()
        h.target_pl2.cmds.clear()
        # A fresh command completes cleanly after reset.
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_CLEAN, line_addr=0x80, tag=8)
        _wait_dispatch(h, 1)
        _ack_both(h, 8)
        _wait_until(lambda: h.sink_ack.count() == 1, h)
        assert _ack_tags(h) == [8]

    def test_cc_402_reset_intake_rdy_asserts(self):
        h = make_harness()
        h.sink_ack.stall = True
        h.sink_release.stall = True
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x40, tag=1)
        tick(h, 2)
        h.sim_reset()
        assert h.dut.evict_notify.rdy() is True
        assert h.dut.cache_ctrl_cmd.rdy() is True
        assert h.dut.cache_ctrl_ack_l1d.rdy() is True
        assert h.dut.cache_ctrl_ack_pl2.rdy() is True

    def test_cc_403_evict_and_cmd_paths_are_independent(self):
        h = make_harness()
        h.src_evict.pending = make_evict(0x40)
        h.src_ctrl.pending = make_ctrl_cmd(op=CBO_INVAL, line_addr=0x80, tag=2)
        tick(h, 1)  # both accepted in the same cycle
        _wait_dispatch(h, 1)
        _ack_both(h, 2)
        _wait_until(
            lambda: h.sink_ack.count() == 1 and h.sink_release.count() == 1,
            h,
        )
        assert _ack_tags(h) == [2]
        assert [e.line_addr for e in h.sink_release.pop_all()] == [0x40]
