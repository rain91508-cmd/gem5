"""ReadOperandIntCL ADR 0033 §10 Primary path tests.

ADR 0033 §10 Primary path: FU/LSQ fires sb_setReg at cycle N (dest reg
becomes "ready" in Scoreboard). WriteBack fires rf_write at N+1 (dest
value written to PhysRegFile). ReadOperand reads PhysRegFile at cycle N+2
(issue after wakeup). This creates a 1-cycle value bypass hazard:

  Cycle N:   FU completes, sb_setReg(dest) fires → Scoreboard ready
  Cycle N+1: WriteBack rf_write(dest, value) → PhysRegFile (visible N+2)
  Cycle N+1: IQ wakes dependent, issues to ReadOperand
  Cycle N+2: ReadOperand reads PhysRegFile → STALE value (pre-write)
             WriteBack rf_write becomes visible

To resolve this, ReadOperand queries WriteBack's `bypass_query` BEFORE
reading PhysRegFile.  bypass_query CAM-scans WriteBack's
state_completion_buf (pending-write buffer) for the requested phys_reg.
If hit, ReadOperand uses the bypass value (the result that will be
written at N+1).  If miss, ReadOperand falls back to rf_read.

Tests verify:
1. bypass_query CallerIfcCL port exists on ReadOperandIntCL
2. bypass_query is called for each source register (per-source CAM lookup)
3. bypass_query hit → uses bypass value as operand (NOT rf_read value)
4. bypass_query miss → uses rf_read value as operand
5. bypass_query is called BEFORE rf_read (correct priority)
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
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


class TestBypassQueryInterface:
    """ADR 0033 §10 Primary: ReadOperand exposes bypass_query CallerIfcCL."""

    def test_bypass_query_caller_ifc_exists(self):
        """ReadOperandIntCL exposes bypass_query CallerIfcCL."""
        dut = make_read_operand_int()
        assert hasattr(dut, "bypass_query"), (
            "ReadOperandIntCL must expose bypass_query CallerIfcCL for "
            "ADR 0033 §10 Primary path value-bypass hazard resolution"
        )

    def test_bypass_query_is_callable(self):
        """bypass_query is callable (mocked to capture calls)."""
        dut = make_read_operand_int()
        captured = []
        dut.bypass_query.method = lambda phys_reg: captured.append(phys_reg)
        # Call with a phys_reg flat index; expect (hit, data) tuple return
        dut.bypass_query.method = lambda phys_reg: (False, 0)
        # Just verify the .method attribute is settable (proves CallerIfcCL)
        assert hasattr(dut.bypass_query, "method")


class TestBypassQueryCalledPerSourceReg:
    """ADR 0033 §10 Primary: bypass_query is called for each source reg
    before falling through to rf_read."""

    def test_bypass_query_called_for_each_source(self):
        """bypass_query is called once per source register."""
        dut = make_read_operand_int()
        bq_calls = []
        dut.bypass_query.method = lambda phys_reg: bq_calls.append(phys_reg) or (False, 0)
        dut.rf_read.method = lambda reg: 0

        inst = _make_inst(num_src=2)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(bq_calls) == 2, (
            f"bypass_query must be called once per source reg; got "
            f"{len(bq_calls)} calls: {bq_calls}"
        )
        # Source regs have flat_index 1 and 2 (from _make_inst)
        assert bq_calls[0] == 1, (
            f"bypass_query first call must be src_reg[0].flat_index=1; "
            f"got {bq_calls[0]}"
        )
        assert bq_calls[1] == 2, (
            f"bypass_query second call must be src_reg[1].flat_index=2; "
            f"got {bq_calls[1]}"
        )


class TestBypassQueryHitUsesBypassValue:
    """ADR 0033 §10 Primary: when bypass_query returns hit (True, value),
    the bypass value is used as the operand data instead of rf_read."""

    def test_bypass_query_hit_uses_bypass_value(self):
        """bypass_query returns (True, 0xCAFE) → operand data is 0xCAFE,
        NOT the rf_read value."""
        dut = make_read_operand_int()
        rf_calls = []
        dut.bypass_query.method = lambda phys_reg: (True, 0xCAFE)
        dut.rf_read.method = lambda reg: rf_calls.append(reg) or 0xDEAD

        inst = _make_inst(num_src=1, num_dest=1)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        fu_calls = []
        # Re-capture fu_operand to inspect the operand data
        # (the existing mock just discards; need to inspect)
        # The tick already fired fu_operand with the captured req.
        # Re-run with a capturing mock:
        dut.fu_operand.method = lambda req: fu_calls.append(req)
        # Trigger another issue to capture fu_operand
        inst2 = _make_inst(seqnum=43, num_src=1, num_dest=1)
        req2 = IQIssueReq(inst=inst2, fu_idx=0)
        dut.fromIQ(req2)
        dut.sim_tick()

        assert len(fu_calls) == 1, (
            f"Expected 1 fu_operand call; got {len(fu_calls)}"
        )
        fue = fu_calls[0]
        assert fue.operands_data[0] == 0xCAFE, (
            f"bypass_query hit (True, 0xCAFE) → operand must be 0xCAFE; "
            f"got {hex(fue.operands_data[0])}"
        )

    def test_bypass_query_miss_uses_rf_read_value(self):
        """bypass_query returns (False, 0) → operand data is rf_read value."""
        dut = make_read_operand_int()
        dut.bypass_query.method = lambda phys_reg: (False, 0)
        dut.rf_read.method = lambda reg: 0xBEEF

        fu_calls = []
        dut.fu_operand.method = lambda req: fu_calls.append(req)

        inst = _make_inst(num_src=1, num_dest=1)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        assert len(fu_calls) == 1
        fue = fu_calls[0]
        assert fue.operands_data[0] == 0xBEEF, (
            f"bypass_query miss → operand must be rf_read value 0xBEEF; "
            f"got {hex(fue.operands_data[0])}"
        )


class TestBypassQueryPrecedence:
    """ADR 0033 §10 Primary: bypass_query is queried BEFORE rf_read so
    that a hit suppresses the PhysRegFile read entirely."""

    def test_bypass_query_hit_suppresses_rf_read(self):
        """bypass_query hit → rf_read is NOT called for that source reg.
        (Avoids unnecessary PhysRegFile port contention.)"""
        dut = make_read_operand_int()
        rf_calls = []
        dut.bypass_query.method = lambda phys_reg: (True, 0x1234)
        dut.rf_read.method = lambda reg: rf_calls.append(reg) or 0xDEAD

        inst = _make_inst(num_src=2)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        # rf_read must NOT be called because bypass_query hit on both
        assert rf_calls == [], (
            f"bypass_query hit must suppress rf_read; got {rf_calls}"
        )

    def test_bypass_query_partial_hit_suppresses_only_hit_sources(self):
        """bypass_query hit on src[0] but miss on src[1] → rf_read called
        ONLY for src[1]."""
        dut = make_read_operand_int()
        rf_calls = []
        # src[0] hit (flat_index=1), src[1] miss (flat_index=2)
        def _bq(phys_reg):
            if phys_reg == 1:
                return (True, 0x1111)
            return (False, 0)
        dut.bypass_query.method = _bq
        dut.rf_read.method = lambda reg: rf_calls.append(reg) or 0x2222

        inst = _make_inst(num_src=2, num_dest=1)
        req = IQIssueReq(inst=inst, fu_idx=0)
        dut.fromIQ(req)
        dut.sim_tick()

        # rf_read called only for src[1] (flat_index=2)
        assert len(rf_calls) == 1, (
            f"rf_read must be called only for missed source; got {rf_calls}"
        )
        assert rf_calls[0].flat_index == 2, (
            f"rf_read must be called for src[1] (flat_index=2); got {rf_calls[0]}"
        )
