"""FUPool ADR 0033 §10 Primary path tests.

Tests the FUPool side of the Primary path migration:
  - FUPool exposes sb_setReg CallerIfcCL (fires directly to Scoreboard)
  - FUPool fires sb_setReg(dest_phys_reg[d]) for each dest reg on
    NORMAL (non-squashed) completion at the SAME cycle as fu_real_complete
  - FUPool does NOT fire sb_setReg for squashed completions
    (squashed completions suppress sb_setReg per ADR 0033 §10)

Per ADR 0033 §10 Primary path:
  - FU/LSQ fires sb_setReg(dest_phys_reg) at cycle N (completion cycle)
  - FU/LSQ fires fu_real_complete(cluster_id, iq_local_id) at cycle N
  - WriteBack no longer fires sb_setReg (moved to FU/LSQ)
  - WriteBack exposes bypass_query for ReadOperand to resolve the
    1-cycle value-bypass hazard

TDD: these tests were written BEFORE the sb_setReg CallerIfcCL was
added to FUPool.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_fupool, make_add_instruction


# ---------------------------------------------------------------------------
# 1. sb_setReg CallerIfcCL existence (ADR 0033 §10 Primary path)
# ---------------------------------------------------------------------------

class TestSbSetRegInterface:
    """ADR 0033 §10: FUPool exposes sb_setReg CallerIfcCL."""

    def test_sb_setReg_port_exists(self):
        """sb_setReg CallerIfcCL must exist on FUPoolCL."""
        dut = make_fupool()
        assert hasattr(dut, "sb_setReg"), (
            "ADR 0033 §10: sb_setReg CallerIfcCL must exist on FUPool"
        )

    def test_sb_setReg_is_callable(self):
        """sb_setReg CallerIfcCL can be invoked (method attribute settable)."""
        dut = make_fupool()
        captured = []
        dut.sb_setReg.method = lambda phys_reg: captured.append(phys_reg)
        dut.sb_setReg(42)
        assert captured == [42]


# ---------------------------------------------------------------------------
# 2. Normal completion fires sb_setReg (ADR 0033 §10 Primary path)
# ---------------------------------------------------------------------------

class TestNormalCompletionFiresSbSetReg:
    """ADR 0033 §10: normal (non-squashed) completion fires sb_setReg
    at the SAME cycle as fu_real_complete (cycle N = completion cycle).

    FUPool reads dest_phys_reg[d] from bundle.wbinfo.dest_phys_reg[d]
    and fires sb_setReg(phys_reg) for each dest (d < dest_count).
    """

    def test_int_completion_fires_sb_setReg_for_single_dest(self):
        """1-cycle IntALU completion fires sb_setReg(dest_phys_reg[0])
        at the same cycle as fu_real_complete (N+1 for op_latency=1)."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu, seqnum=1)
        fu_idx = resp.fu_idx

        # Spy on sb_setReg
        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
        inst.cluster_id = 0  # Int cluster
        inst.iq_local_id = 7
        req = FUOperandReq(
            valid=True, inst=inst, operands_data=[100, 200, 0, 0],
            op_class=P.OpClass_IntAlu, seqnum=1, dest_count=1,
            fu_idx=fu_idx, squashed=False, inst_list_idx=5,
            wbinfo=WBInfo(
                cluster_id=0, iq_local_id=7,
                dest_phys_reg=[42, 0],  # dest_phys_reg[0]=42
            ),
        )
        dut.fu_operand_int(req)

        # Tick: pending_compute → state_complete → fu_complete + sb_setReg
        dut.sim_tick()

        assert len(sb_calls) == 1, (
            f"Expected 1 sb_setReg call for single-dest; got {sb_calls}"
        )
        assert sb_calls[0] == 42, (
            f"Expected sb_setReg(42); got sb_setReg({sb_calls[0]})"
        )

    def test_multi_dest_completion_fires_sb_setReg_per_dest(self):
        """dest_count=2 → two sb_setReg calls, one per dest_phys_reg[d]."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu, seqnum=1)
        fu_idx = resp.fu_idx

        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)

        inst = make_add_instruction(rs1_val=1, rs2_val=2)
        inst.cluster_id = 0
        inst.iq_local_id = 3
        req = FUOperandReq(
            valid=True, inst=inst, operands_data=[1, 2, 0, 0],
            op_class=P.OpClass_IntAlu, seqnum=1, dest_count=2,
            fu_idx=fu_idx, squashed=False, inst_list_idx=5,
            wbinfo=WBInfo(
                cluster_id=0, iq_local_id=3,
                dest_phys_reg=[10, 20],  # two dests
            ),
        )
        dut.fu_operand_int(req)
        dut.sim_tick()

        assert len(sb_calls) == 2, (
            f"Expected 2 sb_setReg calls for 2-dest; got {sb_calls}"
        )
        assert sb_calls == [10, 20], (
            f"Expected sb_setReg(10), sb_setReg(20); got {sb_calls}"
        )


# ---------------------------------------------------------------------------
# 3. Squashed completion suppresses sb_setReg (ADR 0033 §10 Primary path)
# ---------------------------------------------------------------------------

class TestSquashedCompletionSuppressesSbSetReg:
    """ADR 0033 §10: squashed completions do NOT fire sb_setReg.

    Squashed instructions don't write their dest phys reg — the OLD phys
    reg was already restored by setRegSquash at squash time, and the NEW
    phys reg returns to FreeList. Firing sb_setReg would erroneously
    mark the stale NEW phys reg as ready.
    """

    def test_squashed_non_lda_completion_skips_sb_setReg(self):
        """Squashed non-LDA completion (Q12 fast path) fires
        fu_real_complete IMMEDIATELY at issue, but does NOT fire sb_setReg."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu, seqnum=1)
        fu_idx = resp.fu_idx

        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
        inst.cluster_id = 0
        inst.iq_local_id = 5
        req = FUOperandReq(
            valid=True, inst=inst, operands_data=[100, 200, 0, 0],
            op_class=P.OpClass_IntAlu, seqnum=1, dest_count=1,
            fu_idx=fu_idx, squashed=True, inst_list_idx=5,  # SQUASHED
            wbinfo=WBInfo(
                cluster_id=0, iq_local_id=5,
                dest_phys_reg=[42, 0],
            ),
        )
        dut.fu_operand_int(req)
        # Q12 fast path: fu_real_complete fires at issue (same tick)
        dut.sim_tick()

        assert len(sb_calls) == 0, (
            f"Squashed completion must NOT fire sb_setReg; got {sb_calls}"
        )
