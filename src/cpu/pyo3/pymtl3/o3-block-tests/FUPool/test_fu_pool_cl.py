"""FUPoolCL component tests.

Spec reference: FUPool_Block_Spec.md (all sections)
Covers: §1 interfaces, §2 internal data structures, §3 functionalities,
        §4 timing, §5 data flows, §6 clusters, §7 params.

Uses real pyisa Instruction objects via Decoder (grilling session decision).
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 + pyisa setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_add_instruction,
    make_add_operands,
    make_float_add_instruction,
    make_fupool,
)

# ---------------------------------------------------------------------------
# Spec §3.6, §8.1 — Reset clears all pipelines
# ---------------------------------------------------------------------------


class TestReset:
    """Group 1: Reset behavior (Spec §3.6, §8.1)."""

    def test_after_reset_all_pipelines_empty(self):
        """Spec §8.1: reset → all pipeline stages valid=False."""
        dut = make_fupool()
        for fu in range(dut.cfg_num_fus_int):
            for stage in range(dut.cfg_max_op_latency):
                assert dut.state_pipeline_int[fu][stage].valid is False
            assert dut.state_in_flight_int[fu] == 0

    def test_after_reset_fu_drained_true(self):
        """Spec §1.8: fu_drained=True after reset (all pipelines empty)."""
        dut = make_fupool()
        assert dut.fu_drained() is True

    def test_after_reset_rr_ptrs_zero(self):
        """Spec §8.1: round-robin pointers start at 0."""
        dut = make_fupool()
        assert dut.state_rr_ptr_int == 0
        assert dut.state_rr_ptr_float == 0


# ---------------------------------------------------------------------------
# Spec §1.4, §3.1 — getUnit allocation
# ---------------------------------------------------------------------------


class TestGetUnit:
    """Group 2: getUnit allocation (Spec §1.4, §3.1)."""

    def test_getunit_returns_fu_idx_for_supported_opclass(self):
        """Spec §1.4: getUnit returns fu_idx for IntAluOp."""
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        assert resp.valid is True
        assert resp.no_capable is False
        assert resp.busy is False
        assert resp.fu_idx < dut.cfg_num_fus_int
        assert resp.actual_latency >= 1

    def test_getunit_returns_no_capable_for_unsupported_opclass(self):
        """Spec §1.4: getUnit returns no_capable=True for unknown opClass."""
        dut = make_fupool()
        resp = dut.getUnit_int("UnknownOpClass")
        assert resp.valid is True
        assert resp.no_capable is True

    def test_getunit_returns_op_latency(self):
        """Spec §1.5: getUnit returns actual_latency matching FU config."""
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        # IntALU has latency 1
        assert resp.actual_latency == 1

    def test_getunit_float_cluster(self):
        """Spec §1.4: getUnit works for Float cluster."""
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatAdd)
        assert resp.valid is True
        assert resp.no_capable is False
        assert resp.actual_latency >= 1

    def test_getunit_mem_cluster(self):
        """Spec §1.4: getUnit works for Mem cluster."""
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_mem(P.OpClass_MemRead)
        assert resp.valid is True
        assert resp.no_capable is False


# ---------------------------------------------------------------------------
# Spec §1.1, §3.2 — fu_operand + compute
# ---------------------------------------------------------------------------


class TestFuOperand:
    """Group 3: fu_operand compute handoff (Spec §1.1, §3.2)."""

    def test_fu_operand_stores_result_in_pending_compute(self):
        """Spec §3.2: fu_operand calls inst.compute() and stores result."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        # Allocate FU first
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx

        # Create real ADD instruction
        inst = make_add_instruction(rs1_val=100, rs2_val=200)

        # Send fu_operand request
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
        )
        dut.fu_operand_int(req)

        # Check pending_compute is populated
        assert dut.pending_compute_int[fu_idx].valid is True
        assert dut.pending_compute_int[fu_idx].seqnum == 1
        assert dut.pending_compute_int[fu_idx].squashed is False
        assert dut.pending_compute_int[fu_idx].inst_list_idx == 5

    def test_fu_operand_squashed_bypass_skips_compute(self):
        """Spec §3.2: squashed=True skips compute, sets squashed=True."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx

        # Send squashed request (no inst needed)
        req = FUOperandReq(
            valid=True,
            inst=None,  # squashed, no compute
            operands_data=[0, 0, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=42,
            dest_count=0,
            fu_idx=fu_idx,
            squashed=True,
            inst_list_idx=10,
        )
        dut.fu_operand_int(req)

        # Check pending_compute has squashed=True
        assert dut.pending_compute_int[fu_idx].valid is True
        assert dut.pending_compute_int[fu_idx].squashed is True
        assert dut.pending_compute_int[fu_idx].seqnum == 42


# ---------------------------------------------------------------------------
# Spec §4.3 — N+opLatency completion timing
# ---------------------------------------------------------------------------


class TestCompletionTiming:
    """Group 4: Completion timing (Spec §4.3)."""

    def test_1_cycle_op_completes_next_cycle(self):
        """Spec §4.3: opLatency=1 → fu_complete fires at N+1."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx
        assert resp.actual_latency == 1  # IntALU is 1-cycle

        # Spy on fu_complete to capture the fired bundle
        captured = []
        _orig = dut.fu_complete.method

        def _spy(bundle, _o=_orig):
            captured.append(bundle)
            _o(bundle)

        dut.fu_complete.method = _spy

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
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
        )
        dut.fu_operand_int(req)

        # Cycle N: pending_compute set, no completion yet
        assert dut.state_complete_int[fu_idx].valid is False

        # Tick (cycle N → N+1): @update_ff moves pending_compute → state_complete,
        # then @update_once fires fu_complete and clears state_complete.
        dut.sim_tick()

        # After tick: fu_complete fired with the correct bundle.
        assert (
            len(captured) == 1
        ), f"Expected 1 fu_complete, got {len(captured)}"
        bundle = captured[0]
        assert bundle.seqnum == 1
        assert bundle.result_data[0].data == 300  # 100 + 200
        # R15: state_complete slot is NOT cleared in @update_once —
        # the clear is deferred to the next tick's @update_ff via
        # pending_complete_fired flag.
        assert (
            dut.state_complete_int[fu_idx].valid is True
        )  # fired but not yet recycled
        assert dut.pending_complete_fired_int[fu_idx] is True
        # pending_compute was consumed
        assert dut.pending_compute_int[fu_idx].valid is False
        # Pipeline is empty (1-cycle op bypassed pipeline)
        assert dut.state_in_flight_int[fu_idx] == 0

        # Tick again: @update_ff recycles the slot (deferred clear)
        dut.sim_tick()
        assert dut.state_complete_int[fu_idx].valid is False
        assert dut.pending_complete_fired_int[fu_idx] is False

    def test_fu_drained_false_when_pipeline_occupied(self):
        """Spec §1.8: fu_drained=False when multi-cycle op in pipeline."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        # Use IntMult (lat=3) so the op stays in pipeline
        resp = dut.getUnit_int(P.OpClass_IntMult)
        fu_idx = resp.fu_idx
        assert resp.actual_latency == 3  # IntMult is 3-cycle

        inst = (
            make_add_instruction()
        )  # reuse ADD inst (compute works for testing)
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[100, 200, 0, 0],
            op_class=P.OpClass_IntMult,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=5,
        )
        dut.fu_operand_int(req)
        dut.sim_tick()

        # After 1 tick, 3-cycle op should be in pipeline (in_flight=1)
        assert dut.state_in_flight_int[fu_idx] == 1
        assert dut.fu_drained() is False


# ---------------------------------------------------------------------------
# Spec §1.2 — fu_complete bundle fields
# ---------------------------------------------------------------------------


class TestFuCompleteBundle:
    """Group 5: FUCompleteBundle dataclass (Spec §1.2)."""

    def test_fu_complete_bundle_default_fields(self):
        """Spec §1.2: FUCompleteBundle defaults."""
        from o3.interfaces.fu_complete_ifc import (
            FUCompleteBundle,
            FUDestResult,
        )

        b = FUCompleteBundle()
        assert b.valid is False
        assert b.seqnum == 0
        assert b.squashed is False
        assert len(b.result_data) == 2  # MaxDestRegs
        assert b.result_data[0].valid is False
        assert b.eff_addr == 0
        assert b.fault_detect is False
        assert b.branch_taken is False
        assert b.branch_mispredict is False
        assert b.actual_target == 0
        assert b.inst_list_idx == 0

    def test_fu_complete_bundle_no_trap_fields(self):
        """Spec §1.2: FUCompleteBundle has NO trap_detect/trap_type (pyisa ADR 0002)."""
        from o3.interfaces.fu_complete_ifc import FUCompleteBundle

        b = FUCompleteBundle()
        assert not hasattr(b, "trap_detect")
        assert not hasattr(b, "trap_type")
        assert not hasattr(b, "trap_cause")

    def test_fu_complete_bundle_has_branch_mispredict(self):
        """Spec §1.2: FUCompleteBundle has branch_mispredict (grilling decision)."""
        from o3.interfaces.fu_complete_ifc import FUCompleteBundle

        b = FUCompleteBundle(branch_mispredict=True)
        assert b.branch_mispredict is True


# ---------------------------------------------------------------------------
# Spec §2.1, §6, §7 — Cluster configuration
# ---------------------------------------------------------------------------


class TestClusterConfig:
    """Group 6: Cluster configuration (Spec §2.1, §6, §7)."""

    def test_5_clusters_present(self):
        """Spec §2.1: 5 clusters (Int, Float, Branch, Vector, Mem)."""
        dut = make_fupool()
        assert dut.cfg_num_fus_int > 0
        assert dut.cfg_num_fus_float > 0
        # Branch cluster has 0 FUs (branches use Int cluster in decoder)
        assert dut.cfg_num_fus_vector > 0
        assert dut.cfg_num_fus_mem > 0

    def test_int_cluster_has_intalu_intmult_intdiv(self):
        """Spec §6: Int cluster has IntALU, IntMult, IntDiv FUs."""
        dut = make_fupool()
        # 4 IntALU (lat=1) + 1 IntMult (lat=3) + 1 IntDiv (lat=20) = 6 FUs
        assert dut.cfg_num_fus_int == 6
        assert dut.cfg_fu_latency_int == [1, 1, 1, 1, 3, 20]

    def test_float_cluster_has_fpadd_fpmult_fpdiv(self):
        """Spec §6: Float cluster has FPAdd, FPMult, FPDiv FUs."""
        dut = make_fupool()
        # 2 FPAdd (lat=4) + 1 FPMult (lat=4) + 1 FPDiv (lat=12) = 4 FUs
        assert dut.cfg_num_fus_float == 4
        assert dut.cfg_fu_latency_float == [4, 4, 4, 12]

    def test_mem_cluster_has_address_calc_fu(self):
        """Spec §6: Mem cluster has AddressCalcFU (lat=1)."""
        dut = make_fupool()
        # 2026-09-30 parameter tree (Batch 2 / G8 ruling):
        # NumFUs_Mem = LoadPorts(3) + storeAddrPorts(2) = 5 AGUs,
        # all AddressCalcFU (lat=1). (Was 2 pre-Batch-2.)
        assert dut.cfg_num_fus_mem == 5
        assert dut.cfg_fu_latency_mem == [1, 1, 1, 1, 1]

    def test_max_op_latency_is_20(self):
        """Spec §7: MaxOpLatency=20 (IntDiv)."""
        dut = make_fupool()
        assert dut.cfg_max_op_latency == 20


# ---------------------------------------------------------------------------
# Spec §1.1, §3.2 — pyisa integration (real ADD instruction)
# ---------------------------------------------------------------------------


class TestPyisaIntegration:
    """Group 7: Real pyisa Instruction integration (Spec §3.2, pyisa ADR 0002)."""

    def test_real_add_instruction_compute(self):
        """Test that real pyisa ADD instruction compute() works."""
        inst = make_add_instruction(rs1_val=100, rs2_val=200)
        operands = make_add_operands(src_val_0=100, src_val_1=200)
        result = inst.compute(operands)
        # ADD x10, x10, x11 → 100 + 200 = 300
        assert result.result_0 == 300

    def test_real_add_instruction_category(self):
        """Test that ADD instruction has category='INT_ALU_RR'."""
        inst = make_add_instruction()
        assert inst.category == "INT_ALU_RR"

    def test_end_to_end_add_compute_and_extract(self):
        """Spec §3.2: end-to-end compute + extract_results for ADD."""
        from pyisa.riscv.phase_executor import extract_results

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
        operands = make_add_operands(src_val_0=100, src_val_1=200)
        result = inst.compute(operands)
        extracted = extract_results(inst.category, result)
        assert extracted.dest_vals[0] == 300
        assert extracted.fault_detect is False

    def test_end_to_end_add_through_fupool(self):
        """Spec §3.2: full end-to-end ADD through FUPoolCL."""
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx

        inst = make_add_instruction(rs1_val=100, rs2_val=200)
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
        )
        dut.fu_operand_int(req)

        # Verify compute ran and result is in pending_compute
        assert dut.pending_compute_int[fu_idx].valid is True
        assert dut.pending_compute_int[fu_idx].result_data[0].valid is True
        assert dut.pending_compute_int[fu_idx].result_data[0].data == 300

    def test_end_to_end_fadds_through_fupool(self):
        """D4: end-to-end FADD.S through FUPoolCL (FPU_RR category).

        Computes cleanly when the Execute-time mstatus_fs stamp is present.
        """
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P
        from pyisa.riscv.fp import FPUStatus

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatAdd)
        fu_idx = resp.fu_idx

        inst = make_float_add_instruction(rd=10, rs1=8, rs2=9)
        assert inst.category == "FPU_RR"
        # ReadOperandBaseCL captures mstatus.FS at Execute time and stamps
        # inst.mstatus_fs for IsFloating ops (read_operand_base_cl.py). A
        # bare decoded Instruction handed to fu_operand_float must carry the
        # same stamp; the getattr default 0 (OFF) would otherwise make
        # FUPool's FS=off illegal-instruction trap fire (spec §2.4).
        inst.mstatus_fs = FPUStatus.DIRTY

        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[1, 2, 0, 0],
            op_class=P.OpClass_FloatAdd,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            inst_list_idx=7,
        )
        dut.fu_operand_float(req)

        # D4 GREEN: compute should succeed, not fault
        assert dut.pending_compute_float[fu_idx].valid is True
        assert (
            dut.pending_compute_float[fu_idx].fault_detect is False
        ), "FPU_RR not handled by _build_operands"
        assert dut.pending_compute_float[fu_idx].fault_type == 0


# ---------------------------------------------------------------------------
# Spec §1.6 — freeFU (no-op in fully pipelined model)
# ---------------------------------------------------------------------------


class TestFreeFU:
    """Group 8: freeFU (Spec §1.6)."""

    def test_freefu_is_noop_in_pipelined_model(self):
        """Spec §1.6: freeFU is a no-op in fully pipelined model."""
        dut = make_fupool()
        # freeFU should not raise
        dut.freeFU_int(0)
        # No state change expected
        assert dut.state_in_flight_int[0] == 0


# ---------------------------------------------------------------------------
# Spec §2.2 — Per-cluster FU state
# ---------------------------------------------------------------------------


class TestPerClusterState:
    """Group 9: Per-cluster FU state (Spec §2.2)."""

    def test_per_cluster_pipeline_arrays_exist(self):
        """Spec §2.2: each cluster has its own pipeline array."""
        dut = make_fupool()
        assert hasattr(dut, "state_pipeline_int")
        assert hasattr(dut, "state_pipeline_float")
        assert hasattr(dut, "state_pipeline_branch")
        assert hasattr(dut, "state_pipeline_vector")
        assert hasattr(dut, "state_pipeline_mem")

    def test_per_cluster_in_flight_arrays_exist(self):
        """Spec §2.2: each cluster has its own in_flight array."""
        dut = make_fupool()
        assert hasattr(dut, "state_in_flight_int")
        assert hasattr(dut, "state_in_flight_float")
        assert hasattr(dut, "state_in_flight_vector")
        assert hasattr(dut, "state_in_flight_mem")

    def test_pipeline_stages_sized_to_max_op_latency(self):
        """Spec §2.5: each FU's pipeline has MaxOpLatency stages."""
        dut = make_fupool()
        for fu in range(dut.cfg_num_fus_int):
            assert len(dut.state_pipeline_int[fu]) == dut.cfg_max_op_latency
