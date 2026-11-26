"""PhysRegFileCL component tests.

Spec reference: PhysRegFile_Block_Spec.md (all sections)
Covers: §1 overview, §2 interfaces, §3 internal data structures,
        §4 functionalities, §5 timing, §6 data flows, §7 params, §8 consistency.
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_phys_reg_file

# `make_phys_reg_file` is a plain helper function (not a pytest fixture),
# matching the BAC test pattern. Tests call it directly.


# ---------------------------------------------------------------------------
# Spec §3.2 / §3.4 — PhysRegId dual-index scheme + RegClassType enum
# ---------------------------------------------------------------------------


class TestPhysRegIdAndClassEnum:
    """Group 1: PhysRegId dataclass and REG_CLASS_* constants (Spec §3.2, §3.4)."""

    def test_physreg_id_class_index_roundtrip(self):
        """PhysRegId carries reg_class, index, flat_index (Spec §3.2)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            PhysRegId,
        )

        pr = PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)
        assert pr.reg_class == REG_CLASS_INT
        assert pr.index == 5
        assert pr.flat_index == 5
        pr2 = PhysRegId.from_dict(pr.to_dict())
        assert pr2 == pr

    def test_reg_class_enum_encoding(self):
        """RegClassType enum encoding 0=Int..7=FFlags,8=Misc (Spec §3.4, D9)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            REG_CLASS_VEC,
            REG_CLASS_VEC_ELEM,
            REG_CLASS_VEC_PRED,
            REG_CLASS_MAT,
            REG_CLASS_CC,
            REG_CLASS_FFLAGS,
            REG_CLASS_MISC,
        )

        assert REG_CLASS_INT == 0
        assert REG_CLASS_FLOAT == 1
        assert REG_CLASS_VEC == 2
        assert REG_CLASS_VEC_ELEM == 3
        assert REG_CLASS_VEC_PRED == 4
        assert REG_CLASS_MAT == 5
        assert REG_CLASS_CC == 6
        assert REG_CLASS_FFLAGS == 7
        assert REG_CLASS_MISC == 8


# ---------------------------------------------------------------------------
# Spec §2.1 / §2.2 / §3.5 — PhysRegFile interface dataclasses
# ---------------------------------------------------------------------------


class TestPhysRegFileInterfaceDataclasses:
    """Group 2: Per-class per-port write/read dataclasses (Spec §2.2, §3.5)."""

    def test_write_port_dataclass_default(self):
        """PhysRegFileWritePort defaults: valid=False, value=0, ALL_ONES byte_enable."""
        from o3.interfaces.wb_physreg_ifc import PhysRegFileWritePort
        from o3.interfaces.types import PhysRegId
        from o3.params import O3Params as P

        wp = PhysRegFileWritePort()
        assert wp.valid is False
        assert wp.value == 0
        # byte_enable default = ALL_ONES (MaxDataWidth/8 ones)
        assert wp.byte_enable == (1 << (P.MaxDataWidth // 8)) - 1
        assert isinstance(wp.phys_reg, PhysRegId)

    def test_write_port_dataclass_set_fields(self):
        """PhysRegFileWritePort can be constructed with all fields set."""
        from o3.interfaces.wb_physreg_ifc import PhysRegFileWritePort
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        wp = PhysRegFileWritePort(
            valid=True,
            phys_reg=PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10),
            value=0xDEAD,
            byte_enable=0xFF,
        )
        assert wp.valid is True
        assert wp.phys_reg.index == 10
        assert wp.value == 0xDEAD
        assert wp.byte_enable == 0xFF

    def test_read_req_dataclass(self):
        """PhysRegFileReadReq carries a single PhysRegId (Spec §2.1)."""
        from o3.interfaces.wb_physreg_ifc import PhysRegFileReadReq
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        rr = PhysRegFileReadReq(phys_reg=PhysRegId(reg_class=REG_CLASS_INT, index=3))
        assert rr.phys_reg.index == 3
        assert rr.phys_reg.reg_class == REG_CLASS_INT

    def test_read_resp_dataclass(self):
        """PhysRegFileReadResp carries value and ready (Spec §2.1)."""
        from o3.interfaces.wb_physreg_ifc import PhysRegFileReadResp

        rr = PhysRegFileReadResp(value=0xCAFE, ready=True)
        assert rr.value == 0xCAFE
        assert rr.ready is True

    def test_read_resp_default_ready_asserted(self):
        """rf_read_ready permanently asserted by default (Spec §2.1)."""
        from o3.interfaces.wb_physreg_ifc import PhysRegFileReadResp

        rr = PhysRegFileReadResp()
        assert rr.ready is True


# ---------------------------------------------------------------------------
# Spec §4.1 — readReg (combinational read path)
# ---------------------------------------------------------------------------


class TestReadRegCombinational:
    """Group 3: Combinational readReg method (Spec §4.1, §5.1)."""

    def test_read_returns_zero_after_reset(self):
        """readReg returns 0 after reset for an unwritten Int register (Spec §4.4)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        val = dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=0))
        assert val == 0

    def test_read_reg_rdy_permanently_asserted(self):
        """read_reg.rdy() permanently True (Spec §2.1)."""
        dut = make_phys_reg_file()
        assert dut.read_reg.rdy() is True

    def test_read_each_class_returns_zero_after_reset(self):
        """All renameable classes return 0 after reset (Spec §4.4, §3.1)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            REG_CLASS_VEC,
            REG_CLASS_VEC_ELEM,
            REG_CLASS_VEC_PRED,
            REG_CLASS_MAT,
            PhysRegId,
        )

        dut = make_phys_reg_file()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=0)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=0)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC, index=0)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC_ELEM, index=0)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC_PRED, index=0)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_MAT, index=0)) == 0


# ---------------------------------------------------------------------------
# Spec §4.2 / §4.3 / §5.2 / §5.3 — writeReg + commit + no-bypass
# ---------------------------------------------------------------------------


class TestWriteRegAndCommit:
    """Group 4: writeReg buffering + @update_ff commit (Spec §4.2, §4.3, §5.2, §5.3)."""

    def test_write_visible_next_cycle_not_same_cycle(self):
        """No same-cycle write→read bypass (Spec §5.3).

        Write at cycle N buffers to pending_*; new value visible at N+1.
        """
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        # Initial read = 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0
        # Write 0xDEAD at cycle N (buffers to pending_*)
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=10), 0xDEAD)
        # Same-cycle read still returns 0 (no bypass — §5.3)
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0
        # Tick — pending_* commits to state_*
        dut.sim_tick()
        # Next-cycle read returns the new value
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0xDEAD

    def test_multi_port_write_same_cycle(self):
        """Multiple write ports to same class commit in one cycle (Spec §2.2, §4.3)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=1), 0x11)
        dut.writeReg_int_1(PhysRegId(reg_class=REG_CLASS_INT, index=2), 0x22)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=1)) == 0x11
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=2)) == 0x22

    def test_per_class_isolation(self):
        """Int write doesn't affect Float/Vec/etc (Spec §3.1 per-class arrays)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            REG_CLASS_VEC,
            PhysRegId,
        )

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=3), 0xCAFE)
        dut.writeReg_float_0(PhysRegId(reg_class=REG_CLASS_FLOAT, index=3), 0xBEEF)
        dut.writeReg_vec_0(PhysRegId(reg_class=REG_CLASS_VEC, index=3), 0xFEED)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=3)) == 0xCAFE
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=3)) == 0xBEEF
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC, index=3)) == 0xFEED

    def test_write_to_each_class(self):
        """Write+read works for every renameable class (Spec §3.1)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            REG_CLASS_VEC,
            REG_CLASS_VEC_ELEM,
            REG_CLASS_VEC_PRED,
            REG_CLASS_MAT,
            PhysRegId,
        )

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=1), 0xA1)
        dut.writeReg_float_0(PhysRegId(reg_class=REG_CLASS_FLOAT, index=1), 0xA2)
        dut.writeReg_vec_0(PhysRegId(reg_class=REG_CLASS_VEC, index=1), 0xA3)
        dut.writeReg_vecelem_0(PhysRegId(reg_class=REG_CLASS_VEC_ELEM, index=1), 0xA4)
        dut.writeReg_vecpred_0(PhysRegId(reg_class=REG_CLASS_VEC_PRED, index=1), 0xA5)
        dut.writeReg_mat_0(PhysRegId(reg_class=REG_CLASS_MAT, index=1), 0xA6)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=1)) == 0xA1
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=1)) == 0xA2
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC, index=1)) == 0xA3
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC_ELEM, index=1)) == 0xA4
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC_PRED, index=1)) == 0xA5
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_MAT, index=1)) == 0xA6

    def test_overwrite_via_two_writes(self):
        """A second write to the same index in a later cycle overwrites (Spec §4.2)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0x111)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=5)) == 0x111
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0x222)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=5)) == 0x222


# ---------------------------------------------------------------------------
# Spec §4.3 N-2 invariant — duplicate-index assertion
# ---------------------------------------------------------------------------


class TestDuplicateIndexAssertion:
    """Group 5: Duplicate same-cycle write to same (cls, idx) raises (Spec §4.3 N-2)."""

    def test_duplicate_index_same_class_raises(self):
        """Two writes to same (cls, idx) same cycle is fatal (Spec §2.2, §4.3)."""
        import pytest
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0xAA)
        dut.writeReg_int_1(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0xBB)
        with pytest.raises(AssertionError):
            dut.sim_tick()

    def test_duplicate_index_different_classes_ok(self):
        """Same index across different classes is fine (Spec §3.1 per-class arrays)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT, REG_CLASS_FLOAT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=7), 0xAA)
        dut.writeReg_float_0(PhysRegId(reg_class=REG_CLASS_FLOAT, index=7), 0xBB)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=7)) == 0xAA
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=7)) == 0xBB


# ---------------------------------------------------------------------------
# Spec §3.1 / §4.4 — CC class omitted when NumPhysCCRegs=0 (RISC-V)
# ---------------------------------------------------------------------------


class TestCCClassOmission:
    """Group 6: CC class omitted when NumPhysCCRegs=0 (Spec §3.1, §4.4)."""

    def test_cc_class_omitted_when_zero(self):
        """No writeReg_cc_* methods when NumPhysCCRegs=0 (Spec §3.1)."""
        dut = make_phys_reg_file(cfg_num_cc_regs=0)
        assert not hasattr(dut, "writeReg_cc_0")
        assert not hasattr(dut, "writeReg_cc_1")

    def test_cc_read_returns_zero_when_omitted(self):
        """Defensive zero-return for CC read when NumPhysCCRegs=0 (Spec §2.1)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_CC

        dut = make_phys_reg_file(cfg_num_cc_regs=0)
        val = dut.read_reg(PhysRegId(reg_class=REG_CLASS_CC, index=0))
        assert val == 0

    def test_cc_class_present_when_nonzero(self):
        """CC write/read works when NumPhysCCRegs>0 (Spec §3.1)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_CC

        dut = make_phys_reg_file(cfg_num_cc_regs=64)
        assert hasattr(dut, "writeReg_cc_0")
        dut.writeReg_cc_0(PhysRegId(reg_class=REG_CLASS_CC, index=4), 0xCC)
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_CC, index=4)) == 0xCC


# ---------------------------------------------------------------------------
# Spec §4.4 — Reset clears pending_*
# ---------------------------------------------------------------------------


class TestResetClearsPending:
    """Group 7: Reset clears pending_* valid bits (Spec §4.4)."""

    def test_reset_clears_pending(self):
        """sim_reset clears pending_*; subsequent tick does not commit (Spec §4.4)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=10), 0xDEAD)
        # Reset mid-cycle clears pending
        dut.sim_reset()
        dut.sim_tick()
        # Pending was cleared, so no write occurred
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0

    def test_reset_clears_pending_each_class(self):
        """Reset clears pending for every class (Spec §4.4)."""
        from o3.interfaces.types import (
            REG_CLASS_INT,
            REG_CLASS_FLOAT,
            REG_CLASS_VEC,
            PhysRegId,
        )

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=1), 0x1)
        dut.writeReg_float_0(PhysRegId(reg_class=REG_CLASS_FLOAT, index=1), 0x2)
        dut.writeReg_vec_0(PhysRegId(reg_class=REG_CLASS_VEC, index=1), 0x3)
        dut.sim_reset()
        dut.sim_tick()
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=1)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=1)) == 0
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_VEC, index=1)) == 0


# ---------------------------------------------------------------------------
# Spec §2.2 / §7 — Write port count params
# ---------------------------------------------------------------------------


class TestPerClassWritePortsParams:
    """Group 8: Per-class WritePorts derivation (Spec §2.2, §7).

    ADR-0057 §1 supersedes ADR-0010's capped derivation: the global
    WritebackWidth is deleted and WritePorts[class] := the per-class
    writeback width, itself a formula over the FU tables.
    """

    def test_params_per_class_writeports(self):
        """Per-class WritePorts equal the ADR-0057 §1 class widths."""
        from o3.params import O3Params as P

        assert not hasattr(P, "WritebackWidth")
        assert P.WritebackWidth_Int == (
            P.NumFUs_Int + P.DcacheReadPorts + 1
        )
        assert P.WritebackWidth_Float == (
            P.NumFUs_Float + P.DcacheReadPorts
        )
        assert P.WritebackWidth_Vec == P.NumFUs_Vector + P.VLoadPorts
        assert P.WritebackWidth_FFlags == P.NumFUs_Float
        assert P.WritebackWidth_VecElem == P.IssueWidth_Vector
        assert P.WritebackWidth_VecPred == P.IssueWidth_Vector
        assert P.WritebackWidth_Mat == P.IssueWidth_Vector
        assert P.WritePorts_Int == P.WritebackWidth_Int
        assert P.WritePorts_Float == P.WritebackWidth_Float
        assert P.WritePorts_Vec == P.WritebackWidth_Vec
        assert P.WritePorts_VecElem == P.WritebackWidth_VecElem
        assert P.WritePorts_VecPred == P.WritebackWidth_VecPred
        assert P.WritePorts_Mat == P.WritebackWidth_Mat
        assert P.WritePorts_CC == P.WritebackWidth_CC
        assert P.WritePorts_FFlags == P.WritebackWidth_FFlags

    def test_write_ports_match_constructed_methods(self):
        """PhysRegFileCL exposes WritePorts[cls] writeReg_<cls>_<w> methods per class."""
        from o3.params import O3Params as P

        dut = make_phys_reg_file()
        # Int: WritePorts_Int methods
        for w in range(P.WritePorts_Int):
            assert hasattr(dut, f"writeReg_int_{w}")
        assert not hasattr(dut, f"writeReg_int_{P.WritePorts_Int}")
        # Float
        for w in range(P.WritePorts_Float):
            assert hasattr(dut, f"writeReg_float_{w}")
        # Vec, VecElem, VecPred, Mat
        for w in range(P.WritePorts_Vec):
            assert hasattr(dut, f"writeReg_vec_{w}")
        for w in range(P.WritePorts_VecElem):
            assert hasattr(dut, f"writeReg_vecelem_{w}")
        for w in range(P.WritePorts_VecPred):
            assert hasattr(dut, f"writeReg_vecpred_{w}")
        for w in range(P.WritePorts_Mat):
            assert hasattr(dut, f"writeReg_mat_{w}")
        # CC default = 0 (RISC-V)
        assert not hasattr(dut, "writeReg_cc_0")


# ---------------------------------------------------------------------------
# Spec §5 — Timing
# ---------------------------------------------------------------------------


class TestTiming:
    """Group 9: Cycle-accurate timing (Spec §5.1 read=0cyc, §5.2 write=1cyc, §5.5 phase)."""

    def test_read_latency_zero_cycles(self):
        """readReg returns state_* combinationally (Spec §5.1)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        # No tick needed — read returns immediately
        val = dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=0))
        assert val == 0

    def test_write_latency_one_cycle(self):
        """writeReg at N → state visible at N+1 (Spec §5.2)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=2), 0xBEEF)
        # Before tick: not visible
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=2)) == 0
        dut.sim_tick()
        # After tick: visible
        assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=2)) == 0xBEEF

    def test_chained_writes_each_cycle(self):
        """Writes in successive cycles each commit at the next edge (Spec §5.2)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_phys_reg_file()
        for i in range(4):
            dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=i), 0x10 + i)
            dut.sim_tick()
            assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=i)) == 0x10 + i
