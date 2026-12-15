"""ReadOperandVectorCL FP pack-arm tests (V-4c).

The vector FP classes mostly fall inside the V-2.5b
census layouts; three named families are exceptions,
keyed on pyisa_class in _pack_layout (see
o3/read_operand_vector_cl.py):

    [VD, VS1, VS2]       -> slots 2, 0, 1  (widening MAC .vv)
    [VD, RS1, VS2]       -> slots 2, -, 1  (widening MAC .vf)
    [VS1, RS1, VS2, VS3] -> 0, -, 1, 2 with the scalar
                            diverted to a ninth lane od[8]
                            (FMA .vf; the dialect's per-tag
                            override sources scalar_val
                            from od[8] for exactly these
                            tags)

These tests pin the three arms, the plain-FP generic
shapes, and the shape guard (a named class with an
off-census shape leaves the pack the identity).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup

from conftest import make_iq_issue_req
from o3.interfaces.inst_snapshot_ifc import InstSnapshot
from o3.interfaces.types import PhysRegId
from o3.read_operand_vector_cl import ReadOperandVectorCL

INT = 0
VEC = 2

SCALAR = 0x1234
V0 = (0xE0 << 64) | 0xD0
OLD_VD = (0xB9 << 64) | 0xA9
OLD_FLAT = 2013


def vec_val(idx):
    return ((0xB0 + idx) << 64) | (0xA0 + idx)


def make_vector_ro(rf_values):
    dut = ReadOperandVectorCL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.captured = []
    dut.fu_operand.method = lambda req: dut.captured.append(req)
    dut.ro_inst_issued.method = lambda *args: None
    dut.direct_complete.method = lambda bundle: None
    dut.completion_done.method = lambda *args: None
    dut.csr_read.method = lambda *args: 0
    dut.read_triggers.method = lambda *args: None
    rf_values = {OLD_FLAT: OLD_VD, **rf_values}
    dut.rf_read.method = lambda phys_reg: rf_values[phys_reg.flat_index]
    dut.bypass_query.method = lambda flat: (False, 0)
    return dut


def vec_snap(pyisa_class, srcs, mask_flat=2000):
    phys = [
        PhysRegId(reg_class=c, index=i, flat_index=f) for c, i, f in srcs
    ]
    while len(phys) < 4:
        phys.append(PhysRegId())
    return InstSnapshot(
        category="VEC_ALU_VV",
        pyisa_class=pyisa_class,
        op_class="SimdFloatAddOp",
        seqnum=1,
        tid=0,
        num_src_regs=len(srcs),
        num_dest_regs=1,
        phys_src_reg=phys,
        phys_dest_reg=[PhysRegId(reg_class=VEC, index=3, flat_index=2003)],
        phys_mask_reg=PhysRegId(
            reg_class=VEC, index=0, flat_index=mask_flat
        ),
        phys_old_dest_reg=PhysRegId(
            reg_class=VEC, index=3, flat_index=OLD_FLAT
        ),
    )


def drive(dut, snap):
    dut.fromIQ(make_iq_issue_req(snap, fu_idx=0))
    dut.sim_tick()
    dut.sim_tick()
    assert len(dut.captured) == 1
    return dut.captured[0]


def lanes_of(value):
    return [value & ((1 << 64) - 1), (value >> 64) & ((1 << 64) - 1)]


class TestFpPackArms:
    def test_wmacc_vv_vd_to_slot2(self):
        """[VD, VS1, VS2] -> vd at lanes 6..7, vs1 at 0..1,
        vs2 at 2..3."""
        rf = {2003: vec_val(3), 2004: vec_val(4), 2005: vec_val(5),
              2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vfwmacc_vv",
            [(VEC, 3, 2003), (VEC, 4, 2004), (VEC, 5, 2005)],
        )
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(vec_val(5))
            + lanes_of(V0) + lanes_of(vec_val(3))
            + [0] + lanes_of(OLD_VD)
        )

    def test_wmacc_vf_layout(self):
        """[VD, RS1, VS2] -> vd at lanes 6..7, the scalar
        overlay at od[0], vs2 at 2..3."""
        rf = {2003: vec_val(3), 1006: SCALAR, 2005: vec_val(5),
              2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vfwmacc_vf",
            [(VEC, 3, 2003), (INT, 6, 1006), (VEC, 5, 2005)],
        )
        req = drive(dut, snap)
        assert req.operands_data == (
            [SCALAR, 0] + lanes_of(vec_val(5))
            + lanes_of(V0) + lanes_of(vec_val(3))
            + [0] + lanes_of(OLD_VD)
        )

    def test_fma_vf_nine_lanes(self):
        """[VS1, RS1, VS2, VS3] -> 11 lanes: vs1 at 0..1,
        vs2 at 2..3, vs3 at 6..7, the scalar at od[8], the
        old vd at od[9..10] (V-5b); od[0] is vs1's low lane,
        NOT the scalar."""
        rf = {2004: vec_val(4), 1006: SCALAR, 2005: vec_val(5),
              2003: vec_val(3), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vfmacc_vf",
            [(VEC, 4, 2004), (INT, 6, 1006), (VEC, 5, 2005),
             (VEC, 3, 2003)],
        )
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(vec_val(5))
            + lanes_of(V0) + lanes_of(vec_val(3)) + [SCALAR]
            + lanes_of(OLD_VD)
        )
        assert len(req.operands_data) == 11

    def test_fp_vv_generic_shape(self):
        """Vfadd_vv [VS1, VS2] rides the generic census."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vfadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(vec_val(5))
            + lanes_of(V0) + [0, 0] + [0] + lanes_of(OLD_VD)
        )

    def test_fp_vf_generic_shape(self):
        """Vfadd_vf [RS1, VS2] rides the generic census:
        scalar overlay at od[0], vs2 at slot 1."""
        rf = {1006: SCALAR, 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vfadd_vf", [(INT, 6, 1006), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data == (
            [SCALAR, 0] + lanes_of(vec_val(5)) + lanes_of(V0)
            + [0, 0] + [0] + lanes_of(OLD_VD)
        )

    def test_wmacc_shape_guard_identity(self):
        """A named WMACC class with an off-census shape
        (here two sources) leaves the pack the identity."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vfwmacc_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data == [vec_val(4), vec_val(5)]
