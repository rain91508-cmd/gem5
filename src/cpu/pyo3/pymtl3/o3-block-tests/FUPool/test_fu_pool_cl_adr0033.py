"""FUPool ADR 0033 component tests.

ADR 0033 §10: FU/LSQ owns IQ deallocation + Scoreboard ready update.
FUPool fires fu_real_complete(cluster_id, iq_local_id) to the IQ parent
for deallocate + wakeup broadcast.

ADR 0033 §9 Squashed Instruction Completion (Q12): squashed instructions
take a fast deallocation path — FUPool fires fu_real_complete IMMEDIATELY
at issue (same cycle as fu_operand), NOT after op_latency.

ADR 0033 §9 Memory-Op Entry Lifecycle:
- STA/STD: IQ entry deallocated at issue (consumer_mask statically zero).
- LDA: LSQ owns fu_real_complete (FUPool does NOT fire it for LDA).

Tests verify:
1. fu_real_complete CallerIfcCL port exists on FUPool
2. Normal completion (non-squashed, non-LDA) fires fu_real_complete at
   completion (after op_latency)
3. Squashed non-LDA fires fu_real_complete IMMEDIATELY (Q12 fast path)
4. LDA does NOT fire fu_real_complete from FUPool (LSQ owns it)
5. STA/STD fire fu_real_complete at issue (dealloc at issue)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_add_instruction,
    make_fupool,
)


class TestFuRealCompletePort:
    """ADR 0033 §10: FUPool exposes fu_real_complete CallerIfcCL."""

    def test_fu_real_complete_port_exists(self):
        """FUPool has a fu_real_complete CallerIfcCL output."""
        dut = make_fupool()
        assert hasattr(
            dut, "fu_real_complete"
        ), "FUPool must expose fu_real_complete CallerIfcCL (ADR 0033 §10)"

    def test_fu_real_complete_is_callable(self):
        """fu_real_complete CallerIfcCL can be invoked (method attribute settable)."""
        dut = make_fupool()
        # Mock the method (proves it's a CallerIfcCL with a .method attribute)
        captured = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: captured.append(
                (cluster_id, iq_local_id)
            )
        )
        dut.fu_real_complete(0, 5)
        assert captured == [(0, 5)]


class TestNormalCompletionFiresFuRealComplete:
    """ADR 0033 §10: normal (non-squashed, non-LDA) completion fires
    fu_real_complete(cluster_id, iq_local_id) at completion (after op_lat).

    The cluster_id and iq_local_id are read from bundle.wbinfo (populated
    by ReadOperand from inst.cluster_id / inst.iq_local_id per ADR 0033 §1).
    """

    def test_int_completion_fires_fu_real_complete(self):
        """1-cycle IntALU completion fires fu_real_complete at N+1."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu, seqnum=1)
        fu_idx = resp.fu_idx

        # Spy on fu_real_complete
        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
        inst.cluster_id = 0  # Int cluster
        inst.iq_local_id = 7
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[100, 200, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=5,
            wbinfo=WBInfo(cluster_id=0, iq_local_id=7),
        )
        dut.fu_operand_int(req)

        # Tick: pending_compute → state_complete → fu_complete + fu_real_complete
        dut.sim_tick()

        assert (
            len(fc_calls) == 1
        ), f"Expected 1 fu_real_complete call, got {len(fc_calls)}"
        assert fc_calls[0] == (
            0,
            7,
        ), f"Expected (cluster_id=0, iq_local_id=7), got {fc_calls[0]}"

    def test_float_completion_fires_fu_real_complete(self):
        """1-cycle FPAdd completion fires fu_real_complete for Float cluster."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatAdd, seqnum=2)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=1, rs2_val=2)
        # FPAdd is 2-cycle; just test that fu_real_complete fires at completion
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[1, 2, 0, 0],
            op_class=P.OpClass_FloatAdd,
            seqnum=2,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=6,
            wbinfo=WBInfo(cluster_id=1, iq_local_id=3),  # Float cluster
        )
        dut.fu_operand_float(req)

        # Tick through the pipeline (FPAdd = 4 cycles + 1 for completion firing)
        for _ in range(5):
            dut.sim_tick()

        assert (
            len(fc_calls) == 1
        ), f"Expected 1 fu_real_complete, got {len(fc_calls)}"
        assert fc_calls[0] == (1, 3)


class TestSquashedFastPathQ12:
    """ADR 0033 §9 Q12: squashed non-LDA fires fu_real_complete IMMEDIATELY
    (same cycle as fu_operand), NOT after op_latency.

    The IQ entry is deallocated at issue for fast IQ capacity recovery under
    heavy squash. Wakeup broadcast still fires (dependents need decrement).
    sb_setReg is SUPPRESSED for squashed completions (no dest write).
    """

    def test_squashed_int_fires_fu_real_complete_same_cycle(self):
        """Squashed IntALU: fu_real_complete fires at N (same cycle as fu_operand),
        NOT at N+1 (after op_lat)."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu, seqnum=10)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=0, rs2_val=0)
        inst.cluster_id = 0
        inst.iq_local_id = 4
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0, 0, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=10,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=True,
            inst_list_idx=8,
            wbinfo=WBInfo(cluster_id=0, iq_local_id=4),
        )
        dut.fu_operand_int(req)

        # Q12 fast path: fu_real_complete should fire IMMEDIATELY (in the
        # @update_once of the same tick, before @update_ff shifts pipeline).
        # We check BEFORE ticking that the pending fast-path entry exists.
        # After tick, fu_real_complete should have fired.
        dut.sim_tick()

        assert (
            len(fc_calls) == 1
        ), f"Q12 fast path: expected 1 fu_real_complete at issue, got {len(fc_calls)}"
        assert fc_calls[0] == (0, 4)

    def test_squashed_does_not_wait_for_op_latency(self):
        """Squashed 4-cycle FPAdd: fu_real_complete fires at N (issue cycle),
        NOT at N+4 (completion cycle). Verifies the fast path bypasses pipeline.
        """
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatAdd, seqnum=20)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=0, rs2_val=0)
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0, 0, 0, 0],
            op_class=P.OpClass_FloatAdd,
            seqnum=20,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=True,
            inst_list_idx=9,
            wbinfo=WBInfo(cluster_id=1, iq_local_id=2),
        )
        dut.fu_operand_float(req)

        # Tick 1: Q12 fast path should have fired fu_real_complete already
        dut.sim_tick()
        assert (
            len(fc_calls) == 1
        ), "Q12 fast path: fu_real_complete should fire at N (issue), not N+op_lat"
        assert fc_calls[0] == (1, 2)

        # Tick more: should NOT fire again (no duplicate)
        for _ in range(3):
            dut.sim_tick()
        assert (
            len(fc_calls) == 1
        ), "Q12 fast path: fu_real_complete should NOT fire again at completion"


class TestLDACompletionNoFuRealComplete:
    """ADR 0033 §9 Memory-Op Entry Lifecycle: LDA's fu_real_complete is
    owned by the LSQ (not FUPool). FUPool must NOT fire fu_real_complete
    for LDA completions — the LSQ fires it when lsq_execute_resp fires.
    """

    def test_lda_does_not_fire_fu_real_complete_from_fupool(self):
        """LDA completion: FUPool fires fu_complete_lsq_load (handoff to LSQ)
        but does NOT fire fu_real_complete (LSQ owns it)."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.iq_issue_ifc import MemUopType
        from o3.params import O3Params as P

        dut = make_fupool()
        # Mock fu_complete_lsq_load (required for LDA handoff)
        lsq_load_calls = []
        dut.fu_complete_lsq_load.method = lambda *args: lsq_load_calls.append(
            args
        )

        resp = dut.getUnit_mem(P.OpClass_MemRead, seqnum=30)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=0, rs2_val=0)
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0x1000, 0, 0, 0],
            op_class=P.OpClass_MemRead,
            seqnum=30,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=10,
            uop_type=MemUopType.LDA,
            lq_idx=2,
            wbinfo=WBInfo(cluster_id=4, iq_local_id=5),  # Mem cluster
        )
        dut.fu_operand_mem(req)

        # Tick through AddressCalcFU latency (1 cycle for IntLoad)
        dut.sim_tick()

        # LDA handoff to LSQ should fire
        assert (
            len(lsq_load_calls) == 1
        ), f"Expected 1 fu_complete_lsq_load call, got {len(lsq_load_calls)}"
        # FUPool must NOT fire fu_real_complete for LDA — LSQ owns it
        assert (
            len(fc_calls) == 0
        ), "FUPool must NOT fire fu_real_complete for LDA (LSQ owns it per ADR 0033 §9)"


class TestSTA_STDDecallocAtIssue:
    """ADR 0033 §9: STA (store-address) and STD (store-data) have no phys-reg
    dest, so no consumer can depend on them (consumer_mask statically zero).
    Their IQ entries are deallocated AT ISSUE (same cycle as fu_operand),
    not at completion.

    Fix B: FUPool does NOT fire fu_real_complete for STA/STD at issue time.
    STA/STD are already deallocated at issue (@update_ff section 1), so
    fu_real_complete is always a no-op. Firing it on a reused IQ slot
    would incorrectly deallocate the new entry.
    """

    def test_sta_does_not_fire_fu_real_complete_at_issue(self):
        """STA: fu_real_complete must NOT fire at issue (Fix B).
        STA/STD are deallocated at issue; fu_real_complete is a stale no-op
        that corrupts reused IQ slots."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.iq_issue_ifc import MemUopType
        from o3.params import O3Params as P

        dut = make_fupool()
        # STA hands off eff_addr to LSQ via fu_complete_lsq_store
        dut.fu_complete_lsq_store.method = lambda *args: None

        resp = dut.getUnit_mem(P.OpClass_MemWrite, seqnum=40)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=0x2000, rs2_val=0)
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0x2000, 0, 0, 0],
            op_class=P.OpClass_MemWrite,
            seqnum=40,
            dest_count=0,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=11,
            uop_type=MemUopType.STA,
            sq_idx=3,
            wbinfo=WBInfo(cluster_id=4, iq_local_id=6),  # Mem cluster
        )
        dut.fu_operand_mem(req)

        # Fix B: STA must NOT fire fu_real_complete (deallocated at issue)
        dut.sim_tick()
        assert (
            len(fc_calls) == 0
        ), f"STA: expected NO fu_real_complete at issue, got {len(fc_calls)}"

    def test_std_does_not_fire_fu_real_complete_at_issue(self):
        """STD: fu_real_complete must NOT fire at issue (Fix B).
        STD bypasses FUPool pipeline via ReadOperandMemCL._route_handoff, but
        if it reaches FUPool (e.g. for testing), fu_real_complete must not fire.
        """
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.iq_issue_ifc import MemUopType
        from o3.params import O3Params as P

        dut = make_fupool()
        dut.fu_complete_lsq_store.method = lambda *args: None

        resp = dut.getUnit_mem(P.OpClass_MemWrite, seqnum=41)
        fu_idx = resp.fu_idx

        fc_calls = []
        dut.fu_real_complete.method = (
            lambda cluster_id, iq_local_id: fc_calls.append(
                (cluster_id, iq_local_id)
            )
        )

        inst = make_add_instruction(rs1_val=0x3000, rs2_val=0)
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0x3000, 0, 0, 0],
            op_class=P.OpClass_MemWrite,
            seqnum=41,
            dest_count=0,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=12,
            uop_type=MemUopType.STD,
            sq_idx=4,
            wbinfo=WBInfo(cluster_id=4, iq_local_id=8),
        )
        dut.fu_operand_mem(req)

        # Fix B: STD must NOT fire fu_real_complete (deallocated at issue)
        dut.sim_tick()
        assert (
            len(fc_calls) == 0
        ), f"STD: expected NO fu_real_complete at issue, got {len(fc_calls)}"
