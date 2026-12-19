"""V-3b ReadOperandMemCL vec-LSU pack tests.

The pack translates the snapshot's spec-position sources
into the generated arms' lane layout (pricing SS3.1);
the STD intercept hands the SQ the operative low lane of
the packed datum (shape (ii), fourth-instance landing
2026-12-17: no consumer reads bits >= 64 of a vec entry's
store_data - the walk drains per-element).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_read_operand_mem
from o3.interfaces.inst_snapshot_ifc import InstSnapshot
from o3.interfaces.iq_issue_ifc import IQIssueReq, MemUopType
from o3.interfaces.types import (
    REG_CLASS_INT,
    REG_CLASS_VEC,
    PhysRegId,
)

LOAD_CAT = "VEC_LSU_UNIT_STRIDE_LOAD"
STORE_CAT = "VEC_LSU_UNIT_STRIDE_STORE"

BASE = 0x1000
STRIDE = 24
IDX = (0x9 << 64) | 0x5
DATA = (0xCAFE << 64) | 0xBEEF
OLD_VD = (0xB9 << 64) | 0xA9
OLD_FLAT = 90


def lanes_of(value):
    return [value & ((1 << 64) - 1), (value >> 64) & ((1 << 64) - 1)]


def _inst(category, srcs, op_class, num_dest=1):
    return InstSnapshot(
        seqnum=7,
        tid=0,
        op_class=op_class,
        num_src_regs=len(srcs),
        num_dest_regs=num_dest,
        phys_src_reg=[
            PhysRegId(reg_class=c, index=f, flat_index=f)
            for c, f in srcs
        ],
        phys_dest_reg=[
            PhysRegId(reg_class=REG_CLASS_VEC, index=9, flat_index=9)
        ]
        if num_dest
        else [],
        phys_old_dest_reg=PhysRegId(
            reg_class=REG_CLASS_VEC, index=9, flat_index=OLD_FLAT
        )
        if num_dest
        else PhysRegId(),
        category=category,
    )


def _drive(dut, inst, uop_type, values, lq_idx=0, sq_idx=0):
    captured = []
    dut.fu_operand.method = lambda req: captured.append(req)
    dut.rf_read.method = lambda reg: values[reg.flat_index]
    req = IQIssueReq(
        inst=inst,
        fu_idx=0,
        squashed=False,
        uop_type=uop_type,
        lq_idx=lq_idx,
        sq_idx=sq_idx,
    )
    dut.fromIQ(req)
    dut.sim_tick()
    return captured


class TestVecLsuPack:
    def test_unit_stride_load_base_only(self):
        dut = make_read_operand_mem()
        inst = _inst(LOAD_CAT, [(REG_CLASS_INT, 1)], "MemReadOp")
        cap = _drive(
            dut, inst, MemUopType.LDA, {1: BASE, OLD_FLAT: OLD_VD},
            lq_idx=3)
        assert len(cap) == 1
        assert cap[0].operands_data == (
            [BASE, 0, 0, 0, 0, 0] + lanes_of(OLD_VD))

    def test_strided_load_base_stride(self):
        dut = make_read_operand_mem()
        inst = _inst(
            LOAD_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_INT, 2)],
            "MemReadOp",
        )
        cap = _drive(
            dut, inst, MemUopType.LDA,
            {1: BASE, 2: STRIDE, OLD_FLAT: OLD_VD}, lq_idx=3
        )
        assert cap[0].operands_data == (
            [BASE, STRIDE, 0, 0, 0, 0] + lanes_of(OLD_VD))

    def test_indexed_load_index_lanes(self):
        dut = make_read_operand_mem()
        inst = _inst(
            LOAD_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_VEC, 4)],
            "MemReadOp",
        )
        cap = _drive(
            dut, inst, MemUopType.LDA,
            {1: BASE, 4: IDX, OLD_FLAT: OLD_VD}, lq_idx=3
        )
        assert cap[0].operands_data == (
            [BASE, 0, 0x5, 0x9, 0, 0] + lanes_of(OLD_VD))

    def test_store_sta_pack_data_lanes(self):
        dut = make_read_operand_mem()
        inst = _inst(
            STORE_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_VEC, 4)],
            "MemWriteOp",
            num_dest=0,
        )
        cap = _drive(
            dut, inst, MemUopType.STA, {1: BASE, 4: DATA}, sq_idx=2
        )
        assert len(cap) == 1
        assert cap[0].operands_data == [
            BASE, 0, 0, 0, 0xBEEF, 0xCAFE, 0, 0,
        ]

    def test_store_std_hands_off_low_lane(self):
        dut = make_read_operand_mem()
        inst = _inst(
            STORE_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_VEC, 4)],
            "MemWriteOp",
            num_dest=0,
        )
        _drive(
            dut, inst, MemUopType.STD, {1: BASE, 4: DATA}, sq_idx=2
        )
        assert len(dut._test_lsq_calls) == 1
        assert dut._test_lsq_calls[0]["data"] == 0xBEEF
        assert dut._test_lsq_calls[0]["sq_idx"] == 2

    def test_load_unstamped_old_dest_asserts(self):
        """A vec load without a stamped phys_old_dest_reg
        fails loudly, by name (V-5b)."""
        import pytest

        dut = make_read_operand_mem()
        inst = _inst(LOAD_CAT, [(REG_CLASS_INT, 1)], "MemReadOp")
        inst.phys_old_dest_reg = PhysRegId()
        with pytest.raises(AssertionError, match="phys_old_dest_reg"):
            _drive(dut, inst, MemUopType.LDA, {1: BASE}, lq_idx=3)

    def test_scalar_load_pack_is_identity(self):
        dut = make_read_operand_mem()
        inst = _inst("", [(REG_CLASS_INT, 1)], "MemReadOp")
        cap = _drive(dut, inst, MemUopType.LDA, {1: BASE}, lq_idx=3)
        assert cap[0].operands_data == [BASE]


class TestVecLsuPackV5e:
    """V-5e: the authored strided / indexed store shapes
    in the pack census."""

    def test_strided_store_pack(self):
        """[RS1, RS2, VS3] -> base od[0], stride od[1],
        data od[4..5]."""
        dut = make_read_operand_mem()
        inst = _inst(
            STORE_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_INT, 2),
             (REG_CLASS_VEC, 4)],
            "MemWriteOp",
            num_dest=0,
        )
        cap = _drive(
            dut, inst, MemUopType.STA,
            {1: BASE, 2: STRIDE, 4: DATA}, sq_idx=2
        )
        assert len(cap) == 1
        assert cap[0].operands_data == [
            BASE, STRIDE, 0, 0, 0xBEEF, 0xCAFE, 0, 0,
        ]

    def test_indexed_store_pack(self):
        """[RS1, VS2, VS3] -> base od[0], data od[4..5],
        index od[6..7] (the store arm's vec_src_1 slots;
        the load arm's are od[2..3])."""
        dut = make_read_operand_mem()
        inst = _inst(
            STORE_CAT,
            [(REG_CLASS_INT, 1), (REG_CLASS_VEC, 4),
             (REG_CLASS_VEC, 5)],
            "MemWriteOp",
            num_dest=0,
        )
        cap = _drive(
            dut, inst, MemUopType.STA,
            {1: BASE, 4: IDX, 5: DATA}, sq_idx=2
        )
        assert len(cap) == 1
        assert cap[0].operands_data == [
            BASE, 0, 0, 0, 0xBEEF, 0xCAFE, 0x5, 0x9,
        ]
