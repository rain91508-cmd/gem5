"""C-02/C-03 — commit-over-decode squash precedence and reset clearing.

The review's latent defect: `_buffer_retry` kept the oldest pending event
regardless of origin.  A decode squash can be pending while a commit squash
arrives; the commit's causing instruction is older, so the commit must replace
the decode event (the decode never issued).  If the decode event already issued
this cycle, the commit is HELD for the next cycle, not dropped.  Same-origin
events keep oldest-wins.

C-03: `set_pc`, `clear_states` and deactivate must clear the pending slot, or
P0a retries the old squash after the reset.

The tests drive the scripted BPU harness: `squash_rdy=False` holds the pending
slot, and `bpu.squash_calls` records the payloads that actually reached the
BPU when the port frees.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from o3.bac_v2_cl import BACStatusV2  # noqa: E402
from o3.interfaces.backward_ctrl_ifc import CommitInfo  # noqa: E402
from test_bac_v2_cl import (  # noqa: E402
    FTP_RUNNING,
    cycle,
    make_bac_v2,
    make_stubs,
    make_tick_req,
)


def _build():
    bpu, ftq = make_stubs()
    dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
    dut.set_status(0, FTP_RUNNING)
    bpu.squash_rdy = False
    return dut, bpu, ftq


def _decode(pc=0x2000, row=5):
    return make_tick_req(
        dec_bpu_squash=True,
        dec_bpu_tid=0,
        dec_bpu_next_pc=pc,
        dec_bpu_branch_mispredict=True,
        dec_bpu_branch_taken=True,
        dec_bpu_bb_idx=row,
        dec_bpu_pc=0x1000,
        dec_bpu_branch_type=0,
        dec_bpu_is_uncond=False,
        dec_bpu_inst_size=1,
    )


def _commit(pc=0x3000, row=5):
    return make_tick_req(
        bc_commit_squash=[True],
        commit_info=[CommitInfo(pc=pc, mispredictInst=None)],
        bc_bb_idx=[row],
    )


def _arm_pending(dut, bpu):
    assert bpu.squash_rdy is False
    cycle(dut, _decode(0x2000))
    assert dut.get_pc(0) == 0x2000
    assert dut._next_pending_squash[0] is not None
    assert bpu.squash_calls == []


class TestCommitPrecedence:
    def test_a_commit_squash_replaces_a_pending_decode_squash(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        cycle(dut, _commit(0x3000))

        assert dut.get_pc(0) == 0x3000, (
            "the commit squash did not replace the younger decode redirect"
        )
        pending = dut._next_pending_squash[0]
        assert pending is not None
        assert pending[2].bpu_squash_target == 0x3000
        assert bpu.squash_calls == [], (
            "the superseded decode event was still issued"
        )

        bpu.squash_rdy = True
        cycle(dut, make_tick_req())
        assert [p.bpu_squash_target for p in bpu.squash_calls] == [0x3000]

    def test_a_commit_is_held_after_the_decode_issued_this_cycle(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        # P0a frees and issues the pending decode; P1 must hold the commit.
        bpu.squash_rdy = True
        cycle(dut, _commit(0x3000))

        assert [p.bpu_squash_target for p in bpu.squash_calls] == [0x2000]
        assert dut.get_pc(0) == 0x3000, (
            "the commit redirect was not applied while the commit was held"
        )
        assert dut._next_pending_squash[0] is not None

        cycle(dut, make_tick_req())
        assert [p.bpu_squash_target for p in bpu.squash_calls] == [
            0x2000,
            0x3000,
        ], "the held commit was never issued"

    def test_same_origin_oldest_wins(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        # A second decode event while the first is pending is younger.
        cycle(dut, _decode(0x2400))
        assert dut.get_pc(0) == 0x2000

        bpu.squash_rdy = True
        cycle(dut, make_tick_req())
        assert [p.bpu_squash_target for p in bpu.squash_calls] == [0x2000]


class TestResetClearsPending:
    def test_set_pc_drops_a_pending_squash(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        dut.set_pc(0, 0x4000)
        bpu.squash_rdy = True
        cycle(dut, make_tick_req())

        assert bpu.squash_calls == []
        assert 0x4000 <= dut.get_pc(0) < 0x4200, (
            "the reset front was not preserved; the old squash may have "
            f"redirected it (pc={dut.get_pc(0):#x})"
        )

    def test_clear_states_drops_a_pending_squash(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        dut.clear_states(0, 0x5000)
        bpu.squash_rdy = True
        cycle(dut, make_tick_req())

        assert bpu.squash_calls == []
        assert 0x5000 <= dut.get_pc(0) < 0x5200, (
            "the cleared front was not preserved; the old squash may have "
            f"redirected it (pc={dut.get_pc(0):#x})"
        )
        assert dut.get_status(0) == BACStatusV2.Running

    def test_deactivate_drops_a_pending_squash(self):
        dut, bpu, _ = _build()
        _arm_pending(dut, bpu)

        dut.deactivate_thread_ifc(0)
        bpu.squash_rdy = True
        cycle(dut, make_tick_req())

        assert bpu.squash_calls == []
        assert dut.get_status(0) == BACStatusV2.Idle
