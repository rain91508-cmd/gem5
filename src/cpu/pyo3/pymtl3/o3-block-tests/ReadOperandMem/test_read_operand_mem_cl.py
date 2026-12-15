"""ReadOperandMemCL tests — STA/STD/LDA routing (ADR 0027, IEW-1 fix).

Tests that STD micro-ops route to LSQ execute_store_data (G5 callable)
and STA/LDA/NONE micro-ops route to FUPool fu_operand.
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_read_operand_mem
from o3.interfaces.iq_issue_ifc import IQIssueReq, MemUopType
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def _make_inst(seqnum=42, tid=0, op_class='MemWriteOp',
               num_src=1, num_dest=0):
    """Helper: build a mock Instruction object for mem micro-ops.

    STD has 1 source (store data rs2), 0 dests.
    STA has 1 source (base addr rs1), 0 dests.
    """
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


# ======================================================================
# IEW-1: STD routing to LSQ
# ======================================================================


class TestSTDRouting:
    """IEW-1: STD micro-ops must route to LSQ execute_store_data, NOT fu_operand."""

    def test_std_calls_lsq_execute_store_data(self):
        """IEW-1 RED: STD op must call the execute_store_data port."""
        dut = make_read_operand_mem()
        dut.rf_read.method = lambda reg: 0xDEAD

        inst = _make_inst(seqnum=10, tid=2, num_src=1)
        req = IQIssueReq(
            inst=inst, fu_idx=0, squashed=False,
            uop_type=MemUopType.STD, sq_idx=5,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(dut._test_lsq_calls) == 1
        call = dut._test_lsq_calls[0]
        assert call["sq_idx"] == 5
        assert call["data"] == 0xDEAD
        assert call["tid"] == 2

    def test_std_does_not_call_fu_operand(self):
        """IEW-1: STD op must NOT call fu_operand."""
        dut = make_read_operand_mem()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0x1234
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(seqnum=10, tid=0, num_src=1)
        req = IQIssueReq(
            inst=inst, fu_idx=0, squashed=False,
            uop_type=MemUopType.STD, sq_idx=3,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 0
        assert len(dut._test_lsq_calls) == 1

    def test_std_passes_three_args(self):
        """IEW-1: STD handoff calls execute_store_data(sq_idx, data, tid)."""
        dut = make_read_operand_mem()
        dut.rf_read.method = lambda reg: 0

        inst = _make_inst(seqnum=1, tid=0, num_src=1)
        req = IQIssueReq(
            inst=inst, fu_idx=0, squashed=False,
            uop_type=MemUopType.STD, sq_idx=7,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(dut._test_lsq_calls[0]) == 3  # (sq_idx, data, tid) only


# ======================================================================
# IEW-1: STA/LDA routing to FUPool (not LSQ)
# ======================================================================


class TestSTALDARouting:
    """IEW-1: STA/LDA micro-ops must route to FUPool fu_operand, NOT LSQ."""

    def test_sta_calls_fu_operand(self):
        """IEW-1: STA op must call fu_operand (AddressCalcFU)."""
        dut = make_read_operand_mem()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0x1000
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(seqnum=20, tid=1, num_src=1)
        req = IQIssueReq(
            inst=inst, fu_idx=2, squashed=False,
            uop_type=MemUopType.STA, sq_idx=5,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        assert len(dut._test_lsq_calls) == 0
        assert fu_calls[0].fu_idx == 2

    def test_lda_calls_fu_operand(self):
        """IEW-1: LDA op must call fu_operand (AddressCalcFU)."""
        dut = make_read_operand_mem()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0x2000
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(seqnum=30, tid=0, num_src=1)
        req = IQIssueReq(
            inst=inst, fu_idx=1, squashed=False,
            uop_type=MemUopType.LDA, lq_idx=4,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        assert len(dut._test_lsq_calls) == 0

    def test_none_uop_calls_fu_operand(self):
        """IEW-1: Non-mem uop (NONE) must call fu_operand."""
        dut = make_read_operand_mem()
        fu_calls = []
        dut.rf_read.method = lambda reg: 0
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(seqnum=40, tid=0, num_src=2, num_dest=1)
        req = IQIssueReq(
            inst=inst, fu_idx=0, squashed=False,
            uop_type=MemUopType.NONE,
        )
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        assert len(dut._test_lsq_calls) == 0
