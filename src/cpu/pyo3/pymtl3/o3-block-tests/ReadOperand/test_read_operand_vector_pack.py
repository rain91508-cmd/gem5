"""ReadOperandVectorCL operand-pack tests (V-2.5b).

The Vector cluster's pack repacks a VEC_ALU_VV instruction's
sources into the static-ISA dialect's operands_data:

    od[0..1] = vec_src_0 lo/hi      od[2..3] = vec_src_1 lo/hi
    od[4..5] = v0 lo/hi             od[6..7] = vec_src_2 lo/hi
    od[9..10] = vd lo/hi (the OLD dest value, V-5b)
    scalar overlay: od[0] doubles as scalar_val / src_val_0

Slot assignment is by spec position, recovered from
(num_src_regs, per-source reg_class): see
o3/read_operand_vector_cl.py. These tests pin the five
census layouts, the Vmv_v_v [VS1] exception, the non-VV
identity, the unstamped-mask and unstamped-old-dest
guards, and the v0 / old-dest bypass order.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest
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


def make_vector_ro(rf_values, bypass=None):
    """ReadOperandVectorCL with dict-driven rf_read/bypass_query.

    rf_values: {flat_index: value}. bypass: {flat_index: value}
    for bypass hits (absent = miss).
    """
    dut = ReadOperandVectorCL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.captured = []
    dut.rf_calls = []
    dut.fu_operand.method = lambda req: dut.captured.append(req)
    dut.ro_inst_issued.method = lambda *args: None
    dut.direct_complete.method = lambda bundle: None
    dut.completion_done.method = lambda *args: None
    dut.csr_read.method = lambda *args: 0
    dut.read_triggers.method = lambda *args: None

    rf_values = {OLD_FLAT: OLD_VD, **rf_values}

    def _rf_read(phys_reg):
        dut.rf_calls.append(phys_reg.flat_index)
        return rf_values[phys_reg.flat_index]

    dut.rf_read.method = _rf_read
    if bypass is None:
        dut.bypass_query.method = lambda flat: (False, 0)
    else:
        dut.bypass_query.method = lambda flat: (
            (True, bypass[flat]) if flat in bypass else (False, 0)
        )
    return dut


def vec_snap(pyisa_class, srcs, mask_flat=2000, mask_class=VEC):
    """InstSnapshot for a VV inst. srcs: [(reg_class, index, flat)]."""
    phys = [
        PhysRegId(reg_class=c, index=i, flat_index=f) for c, i, f in srcs
    ]
    while len(phys) < 4:
        phys.append(PhysRegId())
    return InstSnapshot(
        category="VEC_ALU_VV",
        pyisa_class=pyisa_class,
        op_class="SimdAddOp",
        seqnum=1,
        tid=0,
        num_src_regs=len(srcs),
        num_dest_regs=1,
        phys_src_reg=phys,
        phys_dest_reg=[PhysRegId(reg_class=VEC, index=3, flat_index=2003)],
        phys_mask_reg=PhysRegId(
            reg_class=mask_class, index=0, flat_index=mask_flat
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


class TestPackLayouts:
    def test_vv_two_vec_sources(self):
        """[VS1, VS2] -> slots 0, 1; v0 at lanes 4..5."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(vec_val(5))
            + lanes_of(V0) + [0, 0] + [0] + lanes_of(OLD_VD)
        )

    def test_mac_three_vec_sources(self):
        """[VS1, VS2, VS3] -> slots 0, 1, 2 (VS3 = old vd)."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2003: vec_val(3), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vmacc_vv", [(VEC, 4, 2004), (VEC, 5, 2005), (VEC, 3, 2003)]
        )
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(vec_val(5))
            + lanes_of(V0) + lanes_of(vec_val(3))
            + [0] + lanes_of(OLD_VD)
        )

    def test_vx_scalar_overlay(self):
        """[RS1, VS2] -> scalar at od[0], od[1] = 0, vec at slot 1."""
        rf = {1006: SCALAR, 2004: vec_val(4), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vadd_vx", [(INT, 6, 1006), (VEC, 4, 2004)])
        req = drive(dut, snap)
        assert req.operands_data == (
            [SCALAR, 0] + lanes_of(vec_val(4)) + lanes_of(V0)
            + [0, 0] + [0] + lanes_of(OLD_VD)
        )

    def test_vi_single_vec_source(self):
        """[VS2] -> slot 1 only (the .vi / whole-reg-move shape)."""
        rf = {2004: vec_val(4), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vadd_vi", [(VEC, 4, 2004)])
        req = drive(dut, snap)
        assert req.operands_data == (
            [0, 0] + lanes_of(vec_val(4)) + lanes_of(V0)
            + [0, 0] + [0] + lanes_of(OLD_VD)
        )

    def test_scalar_only(self):
        """[RS1] (Vmv_v_x) -> scalar at od[0], everything else 0/v0."""
        rf = {1006: SCALAR, 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vmv_v_x", [(INT, 6, 1006)])
        req = drive(dut, snap)
        assert req.operands_data == (
            [SCALAR, 0, 0, 0] + lanes_of(V0) + [0, 0]
            + [0] + lanes_of(OLD_VD)
        )

    def test_vmv_v_v_single_vs1(self):
        """[VS1] (Vmv_v_v, the census exception) -> slot 0."""
        rf = {2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vmv_v_v", [(VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data == (
            lanes_of(vec_val(5)) + [0, 0] + lanes_of(V0)
            + [0, 0] + [0] + lanes_of(OLD_VD)
        )


class TestPackGuards:
    def test_non_vv_identity(self):
        """A non-VV category passes through the Vector RO unpacked."""
        rf = {1001: 0x11, 1002: 0x22}
        dut = make_vector_ro(rf)
        snap = InstSnapshot(
            category="INT_ALU_RR",
            pyisa_class="Add",
            op_class="IntAluOp",
            seqnum=1,
            tid=0,
            num_src_regs=2,
            num_dest_regs=1,
            phys_src_reg=[
                PhysRegId(reg_class=INT, index=1, flat_index=1001),
                PhysRegId(reg_class=INT, index=2, flat_index=1002),
                PhysRegId(),
                PhysRegId(),
            ],
            phys_dest_reg=[PhysRegId(reg_class=INT, index=3, flat_index=1003)],
        )
        req = drive(dut, snap)
        assert req.operands_data == [0x11, 0x22]

    def test_unstamped_mask_reg_asserts(self):
        """VV with an unstamped phys_mask_reg fails loudly, by name."""
        rf = {2004: vec_val(4), 2005: vec_val(5)}
        dut = make_vector_ro(rf)
        snap = vec_snap(
            "Vadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)], mask_class=INT
        )
        dut.fromIQ(make_iq_issue_req(snap, fu_idx=0))
        with pytest.raises(AssertionError, match="phys_mask_reg"):
            dut.sim_tick()
            dut.sim_tick()

    def test_v0_bypass_hit_skips_rf_read(self):
        """v0 comes from bypass_query when it hits; no rf_read for it."""
        rf = {2004: vec_val(4), 2005: vec_val(5)}
        dut = make_vector_ro(rf, bypass={2000: V0})
        snap = vec_snap("Vadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data[4:6] == lanes_of(V0)
        assert 2000 not in dut.rf_calls

    def test_unstamped_old_dest_asserts(self):
        """VV with an unstamped phys_old_dest_reg fails loudly."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf)
        snap = vec_snap("Vadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        snap.phys_old_dest_reg = PhysRegId()
        dut.fromIQ(make_iq_issue_req(snap, fu_idx=0))
        with pytest.raises(AssertionError, match="phys_old_dest_reg"):
            dut.sim_tick()
            dut.sim_tick()

    def test_old_dest_bypass_hit_skips_rf_read(self):
        """The old vd comes from bypass_query when it hits."""
        rf = {2004: vec_val(4), 2005: vec_val(5), 2000: V0}
        dut = make_vector_ro(rf, bypass={OLD_FLAT: OLD_VD})
        snap = vec_snap("Vadd_vv", [(VEC, 4, 2004), (VEC, 5, 2005)])
        req = drive(dut, snap)
        assert req.operands_data[9:11] == lanes_of(OLD_VD)
        assert OLD_FLAT not in dut.rf_calls


def ext_snap(pyisa_class, mask_flat=2000, mask_class=VEC):
    """InstSnapshot for an EXTRACT inst: one vector source
    (vs2), the v0 mask stamp, a scalar dest."""
    return InstSnapshot(
        category="VEC_EXTRACT_TO_SCALAR",
        pyisa_class=pyisa_class,
        op_class="SimdMiscOp",
        seqnum=1,
        tid=0,
        num_src_regs=1,
        num_dest_regs=1,
        phys_src_reg=[
            PhysRegId(reg_class=VEC, index=4, flat_index=2004),
            PhysRegId(), PhysRegId(), PhysRegId(),
        ],
        phys_dest_reg=[
            PhysRegId(reg_class=INT, index=3, flat_index=103)],
        phys_mask_reg=PhysRegId(
            reg_class=mask_class, index=0, flat_index=mask_flat
        ),
    )


class TestExtractPack:
    def test_extract_layout(self):
        """EXTRACT: source at od[0..1], v0 at od[2..3]."""
        rf = {2004: vec_val(4), 2000: V0}
        dut = make_vector_ro(rf)
        req = drive(dut, ext_snap("Vcpop_m"))
        assert req.operands_data == (
            lanes_of(vec_val(4)) + lanes_of(V0)
        )

    def test_extract_unstamped_mask_asserts(self):
        """An EXTRACT instruction without a VEC-class mask
        stamp is a Rename/harness bug: the pack asserts
        instead of packing a wrong v0."""
        dut = make_vector_ro({2004: vec_val(4)})
        with pytest.raises(AssertionError):
            drive(dut, ext_snap("Vcpop_m", mask_class=INT))
