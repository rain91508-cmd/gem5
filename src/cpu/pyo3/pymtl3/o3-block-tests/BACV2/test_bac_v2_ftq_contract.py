"""C-01/C-05 — BAC against the REAL FTQ, not a scripted full bit.

The existing BACV2 harness scripts ``ftq_is_full`` as a harness boolean, so the
finalize-consume path never met the storage manager's actual capacity.  These
pins build BAC's real FTQ and un-script the three FTQ status queries.

The law under test:

* the insert that reaches capacity latches ``FTQFull`` in the same cycle;
* no ninth insert is attempted and none is refused;
* a pop's freed slot is visible one cycle later (the SM applies push_back
  before pop_front), and the queue resumes without a lost entry;
* a back-pressured insert is a LOUD failure, not a silent drop.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from o3.bac_v2_cl import BACStatusV2  # noqa: E402
from test_bac_v2_cl import (  # noqa: E402
    FTP_RUNNING,
    cycle,
    make_bac_v2,
    make_stubs,
    make_tick_req,
)

L2 = dict(cfg_l2_enable=True, cfg_predict_latency=1)


def _build_l2():
    bpu, ftq = make_stubs()
    dut = make_bac_v2(
        bpu=bpu,
        ftq=ftq,
        cfg_initial_pc=0x1000,
        real_predict=True,
        real_ftq_status=True,
        bpu_script={"window_records": []},
        **L2,
    )
    dut.set_status(0, FTP_RUNNING)
    return dut, bpu, ftq


def _build_one_cycle():
    bpu, ftq = make_stubs()
    dut = make_bac_v2(
        bpu=bpu,
        ftq=ftq,
        cfg_initial_pc=0x1000,
        real_ftq_status=True,
        bpu_script={"window_records": []},
    )
    dut.set_status(0, FTP_RUNNING)
    return dut, bpu, ftq


def _fill_one_cycle(dut, n=8):
    for _ in range(20):
        cycle(dut, make_tick_req())
        if dut.ftq.size(0) == n:
            return
    pytest.fail(
        f"one-cycle generation never reached {n} entries: "
        f"{dut.ftq.size(0)}"
    )


class TestRealFTQFullness:
    def test_the_insert_that_fills_the_ftq_latches_full_in_the_same_cycle(self):
        """The no-tick-request cycle is the one C-01 is about.

        ``check_signals_and_update`` (and therefore P9's full check) only runs
        when a tick request arrives.  A cycle without one still runs P1.5, so
        the consume leg can insert into a full FTQ.  Without a same-cycle
        post-insert latch, the 8th insert leaves the status Running, the same
        cycle accepts a younger window, and the next no-request cycle consumes
        it into a full SM and loses it.
        """
        dut, _, _ = _build_l2()

        # Fill to seven with normal requests; the next consume is the 8th.
        for _ in range(40):
            if dut.ftq.size(0) == 7 and dut.ftq._pending_bac_insert is None:
                break
            cycle(dut, make_tick_req())
        else:
            pytest.fail(f"BAC never reached seven entries: {dut.ftq.size(0)}")

        # No tick request: P9 cannot screen the consume, so the post-insert
        # fullness check is the only latch.
        cycle(dut, None)
        assert dut.get_status(0) == BACStatusV2.FTQFull, (
            "the 8th insert did not latch FTQFull in its own cycle; a "
            "no-request cycle can now consume into a full queue"
        )
        assert dut.ftq.size(0) == 8
        assert dut.ftq.get_perf()["ftq_inserts"] == 8
        assert dut.ftq.get_perf()["ftq_inserts_refused"] == 0

        # The younger window accepted in the old build is now absent; a second
        # no-request cycle must not insert (and must not refuse) anything.
        cycle(dut, None)
        assert dut.ftq.size(0) == 8
        assert dut.ftq.get_perf()["ftq_inserts"] == 8
        assert dut.ftq.get_perf()["ftq_inserts_refused"] == 0

    def test_a_pop_reopens_the_queue_after_its_shadow_commits(self):
        """The SM's apply order and the FTQ's shadow make the slot visible later.

        The pop is applied to the FTQ's `_next` shadow in the request cycle and
        commits at the next edge.  BAC therefore sees the freed slot one tick
        after the pop commits, and the insert is visible one edge after that.
        The important law is unchanged: no entry is lost, and the queue never
        exceeds eight.
        """
        dut, _, _ = _build_one_cycle()
        _fill_one_cycle(dut)
        assert dut.get_status(0) == BACStatusV2.FTQFull

        dut.ftq.pop_head(_make_pop(0))

        # Pop request: the FTQ applies it to `_next`; committed count is still 8.
        cycle(dut, make_tick_req())
        assert dut.ftq.size(0) == 8
        assert dut.ftq.get_perf()["ftq_pops"] == 0
        assert dut.get_status(0) == BACStatusV2.FTQFull

        # The pop commits; BAC sees 7 and generation inserts (the FTQ's shadow
        # holds the new insert, so the committed size is still 7 here).
        cycle(dut, make_tick_req())
        assert dut.ftq.size(0) == 7, "the pop did not commit"
        assert dut.ftq.get_perf()["ftq_pops"] == 1
        assert dut.get_status(0) == BACStatusV2.FTQFull

        # The insert commits; the queue is back to eight with no loss.
        cycle(dut, make_tick_req())
        assert dut.ftq.size(0) == 8, "the freed slot was never reused"
        assert dut.ftq.get_perf()["ftq_inserts"] == 9
        assert dut.ftq.get_perf()["ftq_inserts_refused"] == 0


class TestCheckedInsert:
    def test_a_backpressured_finalize_insert_raises_not_drops(self):
        dut, _, _ = _build_l2()
        cycle(dut, make_tick_req())  # accept W0; no insert yet

        dut.ftq_insert.rdy.method = lambda: False
        with pytest.raises(AssertionError, match="rdy"):
            cycle(dut, make_tick_req())  # consume W0 -> unchecked insert

    def test_a_backpressured_generation_insert_raises_not_drops(self):
        dut, _, _ = _build_one_cycle()
        dut.ftq_insert.rdy.method = lambda: False
        with pytest.raises(AssertionError, match="rdy"):
            cycle(dut, make_tick_req())


def _make_pop(tid):
    from o3.interfaces.ftq_pop_head_ifc import PopHeadReq

    return PopHeadReq(tid=tid, ft_end_pc=0)
