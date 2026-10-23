"""ADR-0052 D16 step 2 (#101): Decode fetch-target stream-continuity tests.

The law: for two consecutive instructions (a, b) in the stream Decode
walks, b.fd_inst_pc MUST equal expected_next(a) = a.fd_inst_pred_pc if
a.fd_inst_pred_taken else a.fd_inst_pc + a.fd_inst_size.  A violation is
squared as Decode's Case-1 pair of acts — squash b and everything younger,
resteer the front to expected_next(a), set dec_bpu_squash WITHOUT
dec_bpu_branch_mispredict (the BPU is not trained).

Coverage pinned here (functional-spec rules 1-4, 6 + the observability
counter):
  - within-cycle pair, non-taken a:  fires, redirect PC, flags, counter.
  - negative control:                b.pc == a.pc+a.size → nothing fires.
  - predicted-taken a:               b.pc == a.pred_pc → no fire (this is
                                     the pair that used to be Fetch's
                                     stop-and-jump); b.pc != a.pred_pc →
                                     fires with a.pred_pc.
  - cross-cycle pair:                record from last cycle's `a` fires
                                     once, and the squash cleared the
                                     record so the next cycle stays quiet.
  - fault pin (rule 4):              a faulting a or b skips the check.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from .conftest import make_decode

from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode


# ======================================================================
# Helpers
# ======================================================================


def _inst(seqnum, pc, size=4, pred_taken=False, pred_pc=None, fault=0):
    """ADDI x1, x0, 0 (0x00000093) — a plain non-control IntAlu instruction.

    Destination x1 keeps it out of the true-NOP drop (num_dests stays 1),
    so every fixture instruction here is one Decode genuinely sends on.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=0,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc if pred_pc is not None else pc + size,
        fd_inst_static_opcode=0x00000093,
        fd_inst_size=size,
        fd_inst_pred_taken=pred_taken,
        fd_inst_fault=fault,
    )


def _jal(seqnum, pc, pred_pc, pred_taken=True, size=4):
    """JAL x0, 8 (0x0080006F) — real target = pc + 8."""
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=0,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc,
        fd_inst_static_opcode=0x0080006F,
        fd_inst_size=size,
        fd_inst_pred_taken=pred_taken,
        fd_inst_ftq_is_branch=True,
    )


def _req(insts):
    from o3.interfaces.fetch_decode_ifc import FetchToDecodeReq

    valid = [False] * 8
    for i in range(min(len(insts), 8)):
        valid[i] = True
    return FetchToDecodeReq(
        fd_valid=valid,
        fd_insts=list(insts),
        fd_size=len(insts),
        fd_tid=0,
    )


def _feed(dut, insts):
    """Hand one batch to Decode before the tick (fetch_from is combinational)."""
    dut.fetch_from(_req(insts))


def _squash_obj(dut):
    """The persistent pre-allocated squash request.

    Phase 1 of up_dispatch re-zeroes it every cycle, so after a firing
    cycle it holds that cycle's squash; after a quiet cycle dec_squash_valid
    reads False. (The _next_caller_* buffer is None on quiet cycles because
    Phase 1 also clears it.)"""
    return dut._pre_squash_req


def _bpu_obj(dut):
    """The persistent pre-allocated BPU-correction request, Phase 1-zeroed
    like the squash request."""
    return dut._pre_bpu_req


# ======================================================================
# Within-cycle pair
# ======================================================================


class TestStreamContinuity:
    def test_within_cycle_discontinuity_fires_case1_acts(self):
        """(a, b) in one batch, b.pc != a.pc+a.size, a not taken:
        squash at b, resteer to expected_next(a), squash flag but NOT
        branch-mispredict, and the want-0 counter increments."""
        dut = make_decode()
        a = _inst(seqnum=11, pc=0x1000, size=4)
        b = _inst(seqnum=12, pc=0x1008, size=4)  # discontinuity: expect 0x1004
        _feed(dut, [a, b])
        # One tick runs the whole chain (Phase 2 pushes the preload pending
        # buffer and the Layer-4 walk sees it same-cycle), so the squash is
        # raised in THIS tick — the request objects must be read before the
        # next tick's Phase-1 re-zero.
        dut.sim_tick()

        sq = _squash_obj(dut)
        assert sq.dec_squash_valid is True
        assert sq.dec_squash_next_pc == 0x1004
        # b is the first discarded instruction.
        assert sq.dec_squash_seqnum == 12

        bpu = _bpu_obj(dut)
        assert bpu.dec_bpu_squash is True
        # The event says "these bytes do not follow", not "this branch went
        # the other way": the BPU must not be trained.
        assert bpu.dec_bpu_branch_mispredict is False
        assert bpu.dec_bpu_next_pc == 0x1004

        dut.sim_tick()  # commit: dr push of a, the counter
        # b was NOT sent on; a was (the break is at b, a commits normally).
        assert dut.get_dr_count(0) == 1
        assert dut.get_perf()["decode_continuity_squashes"] == 1

    def test_within_cycle_continuous_negative_control(self):
        """Negative control: same batch with b.pc == a.pc+a.size — nothing
        fires, nothing is counted, both instructions are sent on."""
        dut = make_decode()
        a = _inst(seqnum=11, pc=0x1000, size=4)
        b = _inst(seqnum=12, pc=0x1004, size=4)
        _feed(dut, [a, b])
        dut.sim_tick()
        dut.sim_tick()
        assert _squash_obj(dut).dec_squash_valid is False
        assert _bpu_obj(dut).dec_bpu_squash is False
        dut.sim_tick()
        assert dut.get_dr_count(0) == 2
        assert dut.get_perf()["decode_continuity_squashes"] == 0

    def test_pred_taken_a_continuous_to_pred_pc_does_not_fire(self):
        """a predicted taken, b.pc == a.fd_inst_pred_pc: the stream
        continues at the predicted target — this pair is legal (it used to
        be Fetch's stop-and-jump point)."""
        dut = make_decode()
        a = _jal(seqnum=11, pc=0x1000, pred_pc=0x1008)  # real target 0x1008
        b = _inst(seqnum=12, pc=0x1008, size=4)
        _feed(dut, [a, b])
        dut.sim_tick()
        dut.sim_tick()
        assert _squash_obj(dut).dec_squash_valid is False
        dut.sim_tick()
        assert dut.get_perf()["decode_continuity_squashes"] == 0

    def test_pred_taken_a_discontinuous_fires_at_pred_pc(self):
        """a predicted taken but b.pc != a.fd_inst_pred_pc: the front is
        carrying a taken prediction and Fetch assembled a target that does
        not follow it — squash at b, resteer to a.fd_inst_pred_pc, no BPU
        training flag."""
        dut = make_decode()
        a = _jal(seqnum=11, pc=0x1000, pred_pc=0x1008)
        b = _inst(seqnum=12, pc=0x2000, size=4)  # expect 0x1008, got 0x2000
        _feed(dut, [a, b])
        dut.sim_tick()  # batch processed: continuity raises on (a, b)
        sq = _squash_obj(dut)
        assert sq.dec_squash_valid is True
        assert sq.dec_squash_next_pc == 0x1008
        assert sq.dec_squash_seqnum == 12
        assert _bpu_obj(dut).dec_bpu_branch_mispredict is False
        dut.sim_tick()  # commit
        assert dut.get_perf()["decode_continuity_squashes"] == 1

    # ==================================================================
    # Cross-cycle pair + rule 2's clear
    # ==================================================================

    def test_cross_cycle_pair_fires_once_and_record_cleared(self):
        """Previous cycle ends with a sent on; this cycle's first batch is
        b alone, discontinuous with a — the registered record fires the
        check across the cycle boundary, exactly once, and because the
        squash invalidates the record the following cycle stays quiet even
        when the next instruction would again disagree with the stale a."""
        dut = make_decode()
        a = _inst(seqnum=11, pc=0x1000, size=4)
        _feed(dut, [a])
        dut.sim_tick()  # a processed and sent on; record := a (pending)
        dut.sim_tick()  # commit: the registered record now names a
        assert dut._state_reg_cont_valid[0] is True
        assert dut._state_reg_cont_pc[0] == 0x1000

        b = _inst(seqnum=12, pc=0x1008, size=4)  # stale a expects 0x1004
        _feed(dut, [b])
        dut.sim_tick()  # b processed: cross-cycle pair (a, b) fires
        sq = _squash_obj(dut)
        assert sq.dec_squash_valid is True
        assert sq.dec_squash_next_pc == 0x1004
        assert sq.dec_squash_seqnum == 12
        assert _bpu_obj(dut).dec_bpu_branch_mispredict is False

        dut.sim_tick()  # commit: counter +1, record stays INVALID (cleared)
        assert dut.get_perf()["decode_continuity_squashes"] == 1
        assert dut._state_reg_cont_valid[0] is False

        # The following cycle: another instruction that disagrees with the
        # STALE a (0x1000+4=0x1004) must NOT fire — first instruction after
        # a squash is unchecked (rule 3), and it re-anchors the record.
        c = _inst(seqnum=13, pc=0x9000, size=4)
        _feed(dut, [c])
        dut.sim_tick()
        assert _squash_obj(dut).dec_squash_valid is False
        dut.sim_tick()
        assert dut.get_perf()["decode_continuity_squashes"] == 1

    # ==================================================================
    # Fault pin (rule 4)
    # ==================================================================

    def test_fault_on_b_skips_the_check(self):
        """b carries a fault: a faulting instruction ends the stream by
        construction (its successor is the trap vector, not pc+size), so
        the discontinuity is NOT raised and not counted."""
        dut = make_decode()
        a = _inst(seqnum=11, pc=0x1000, size=4)
        b = _inst(seqnum=12, pc=0x1008, size=4, fault=12)  # would disagree
        _feed(dut, [a, b])
        dut.sim_tick()
        dut.sim_tick()
        assert _squash_obj(dut).dec_squash_valid is False
        assert _bpu_obj(dut).dec_bpu_squash is False
        dut.sim_tick()
        assert dut.get_perf()["decode_continuity_squashes"] == 0

    def test_fault_on_a_never_anchors_the_record(self):
        """a carries a fault: the check between a and b is skipped, and a
        never becomes the registered `a` — so the next cycle's first
        instruction is also unchecked (no spurious fire against the
        faulted position), and it re-anchors."""
        dut = make_decode()
        a = _inst(seqnum=11, pc=0x1000, size=4, fault=12)
        b = _inst(seqnum=12, pc=0x1008, size=4)  # disagrees with a.pc+size
        _feed(dut, [a, b])
        dut.sim_tick()
        dut.sim_tick()
        assert _squash_obj(dut).dec_squash_valid is False
        dut.sim_tick()
        # The registered record was left invalid by the faulted a...
        assert dut._state_reg_cont_valid[0] is True
        assert dut._state_reg_cont_pc[0] == 0x1008  # ...and b re-anchored it.
        assert dut.get_perf()["decode_continuity_squashes"] == 0
