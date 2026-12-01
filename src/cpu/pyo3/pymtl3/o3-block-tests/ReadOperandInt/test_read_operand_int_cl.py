"""ReadOperandIntCL tests (2026-07-09, Round 8b)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_read_operand_int
from o3.interfaces.iq_issue_ifc import IQIssueReq, MemUopType
from o3.interfaces.fu_operand_ifc import FUOperandReq
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def _make_inst(seqnum=42, tid=0, op_class='INT_ALU_RR',
               num_src=2, num_dest=1):
    """Helper: build a mock Instruction object."""
    src_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+1, flat_index=i+1)
                for i in range(num_src)]
    dest_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+10, flat_index=i+10)
                 for i in range(num_dest)]
    from o3.interfaces.inst_snapshot_ifc import InstSnapshot

    return InstSnapshot(
        seqnum=seqnum, tid=tid, op_class=op_class,
        num_src_regs=num_src, num_dest_regs=num_dest,
        phys_src_reg=src_regs, phys_dest_reg=dest_regs,
    )


class TestReceiveIssue:
    """Receive IQIssueReq from IQ cluster."""

    def test_fromiq_stores_request(self):
        dut = make_read_operand_int()
        inst = _make_inst()
        req = IQIssueReq(inst=inst, fu_idx=2, squashed=False)
        dut.fromIQ(req)
        # ReadOperandBaseCL uses pending_fromiq for buffered 1-tick path.
        assert dut.pending_fromiq is not None
        assert dut.pending_fromiq.inst == inst

    def test_fromiq_rdy_when_not_full(self):
        dut = make_read_operand_int()
        assert dut.fromIQ.rdy() is True


class TestOperandRead:
    """Read Phase A: rf_read phys_src_reg from PhysRegFile."""

    def test_rf_read_called_for_sources(self):
        dut = make_read_operand_int()
        rf_calls = []
        dut.rf_read.method = lambda reg: rf_calls.append(reg)

        inst = _make_inst(num_src=2)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(rf_calls) == 2
        assert rf_calls[0].flat_index == 1
        assert rf_calls[1].flat_index == 2


class TestHandoff:
    """Handoff to FUPool: fu_operand CallerIfcCL."""

    def test_fu_operand_called_after_read(self):
        dut = make_read_operand_int()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(num_src=1, num_dest=1)
        req = IQIssueReq(inst=inst, fu_idx=3)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        fue = fu_calls[0]
        assert fue.inst == inst
        assert fue.fu_idx == 3

    def test_squashed_still_handed_off(self):
        """squashed=True → still handoff to FUPool (bypass compute)."""
        dut = make_read_operand_int()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst()
        req = IQIssueReq(inst=inst, fu_idx=0, squashed=True)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        assert fu_calls[0].inst == inst


class TestWBInfoConstruction:
    """D1: WBInfo built from Instruction object's phys_dest_reg."""

    def test_wbinfo_has_dest_phys_reg(self):
        dut = make_read_operand_int()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(num_src=1, num_dest=2)
        inst.phys_dest_reg = [
            PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5),
            PhysRegId(reg_class=REG_CLASS_INT, index=6, flat_index=6),
        ]
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        wbinfo = fu_calls[0].wbinfo
        assert wbinfo.dest_phys_reg == [5, 6]


class TestDirectComplete:
    """Short-circuit: pre-exec fault, predicate-false."""

    def test_direct_complete_called_for_fault(self):
        pass  # deferred — needs pre-exec fault detection logic
