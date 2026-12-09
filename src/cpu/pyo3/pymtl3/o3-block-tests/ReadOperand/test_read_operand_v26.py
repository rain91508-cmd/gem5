"""V-2.6c ReadOperand tests: the vl/vtype stamp rail.

ReadOperandBaseCL.up_process stamps inst.old_vl / old_vtype
from committed CSRFile state for exactly the two categories
whose dialect arms read them (VEC_ALU_VV, SYSTEM_VSETVL) --
one site in the base serving both consumers (vsetvl via the
Int cluster, VV via the Vector cluster). Unwired csr_read
leaves the defaults (the placeholder guard).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup

from conftest import make_iq_issue_req, make_read_operand
from o3.interfaces.inst_snapshot_ifc import InstSnapshot
from o3.interfaces.types import PhysRegId
from o3.read_operand_vector_cl import ReadOperandVectorCL

CSR_VALS = {0xC20: 7, 0xC21: 0xD1}
VEC = 2


def _capture(dut):
    dut.captured = []
    dut.fu_operand.method = lambda req: dut.captured.append(req)
    return dut


def _drive(dut, snap):
    dut.fromIQ(make_iq_issue_req(snap, fu_idx=0))
    dut.sim_tick()
    dut.sim_tick()
    assert len(dut.captured) == 1
    return dut.captured[0]


class TestV26VlVtypeStamp:
    def test_vsetvl_stamped_via_int_ro(self):
        """SYSTEM_VSETVL through the Int cluster (its production
        route): old_vl/old_vtype come from the wired csr_read."""
        dut = _capture(make_read_operand())
        dut.csr_read.method = lambda tid, num: CSR_VALS.get(num, 0)
        snap = InstSnapshot(
            category="SYSTEM_VSETVL", pyisa_class="Vsetvli",
            op_class="SimdConfigOp", seqnum=1, tid=0,
            num_src_regs=0, num_dest_regs=1,
        )
        req = _drive(dut, snap)
        assert req.inst.old_vl == 7
        assert req.inst.old_vtype == 0xD1

    def test_vv_stamped_via_vector_ro(self):
        """VEC_ALU_VV through the Vector cluster: same base
        stamp site, same values."""
        dut = ReadOperandVectorCL()
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        _capture(dut)
        dut.ro_inst_issued.method = lambda *args: None
        dut.direct_complete.method = lambda bundle: None
        dut.completion_done.method = lambda *args: None
        dut.read_triggers.method = lambda *args: None
        dut.csr_read.method = lambda tid, num: CSR_VALS.get(num, 0)
        dut.rf_read.method = lambda phys_reg: 0
        dut.bypass_query.method = lambda flat: (False, 0)
        phys = [PhysRegId(reg_class=VEC, index=i, flat_index=2000 + i)
                for i in range(4)]
        snap = InstSnapshot(
            category="VEC_ALU_VV", pyisa_class="Vadd_vv",
            op_class="SimdAddOp", seqnum=1, tid=0,
            num_src_regs=2, num_dest_regs=1,
            phys_src_reg=phys,
            phys_dest_reg=[PhysRegId(reg_class=VEC, index=3,
                                     flat_index=2003)],
            phys_mask_reg=PhysRegId(reg_class=VEC, index=0,
                                    flat_index=2000),
            phys_old_dest_reg=PhysRegId(reg_class=VEC, index=3,
                                        flat_index=2099),
        )
        req = _drive(dut, snap)
        assert req.inst.old_vl == 7
        assert req.inst.old_vtype == 0xD1

    def test_stamp_overwrites_with_reset_state(self):
        """A CSRFile at reset (vl/vtype absent -> read 0) stamps
        0 over whatever the snapshot carried: the stamp is a
        write of the read value, not a fill-if-empty. (A fully
        unwired csr_read is not a live RO configuration -- the
        base's trigger-metadata stamp reads priv_mode through
        the same port for every instruction.)"""
        dut = _capture(make_read_operand())
        dut.csr_read.method = lambda tid, num: 0
        snap = InstSnapshot(
            category="SYSTEM_VSETVL", pyisa_class="Vsetvli",
            op_class="SimdConfigOp", seqnum=1, tid=0,
            num_src_regs=0, num_dest_regs=1,
        )
        snap.old_vl = 99
        snap.old_vtype = 99
        req = _drive(dut, snap)
        assert req.inst.old_vl == 0
        assert req.inst.old_vtype == 0
