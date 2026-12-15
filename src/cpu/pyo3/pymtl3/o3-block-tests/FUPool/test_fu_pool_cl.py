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
    make_add_pyisa_instruction,
    make_csr_instruction,
    make_fcvt_h_w_instruction,
    make_float_add_instruction,
    make_fmv_x_h_instruction,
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
        )
        dut.fu_operand_int(req)

        # Check pending_compute is populated
        assert dut.pending_compute_int[fu_idx].valid is True
        assert dut.pending_compute_int[fu_idx].seqnum == 1
        assert dut.pending_compute_int[fu_idx].squashed is False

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
        inst, _enc = make_add_pyisa_instruction()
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

        inst, _enc = make_add_pyisa_instruction()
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
        )
        dut.fu_operand_float(req)

        # D4 GREEN: compute should succeed, not fault
        assert dut.pending_compute_float[fu_idx].valid is True
        assert (
            dut.pending_compute_float[fu_idx].fault_detect is False
        ), "FPU_RR compute faulted"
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


# ---------------------------------------------------------------------------
# F1 (grill Q2, 2026-11-18) — tval class table: fault producers stamp the
# architectural tval into bundle.fault_info.fault_addr at detection.
# ---------------------------------------------------------------------------


class TestFaultTvalStampingF1:
    """Group 10: execute-time fault tval stamping (F1, grill Q2)."""

    def _run_unknown(self, mach_inst):
        """Drive the decoder-unknown sentinel through fu_operand and return
        the completed bundle's fault fields.

        The sentinel carries the UNKNOWN class stamp (inst_snapshot_ifc
        UNKNOWN_CLASS / UNKNOWN_CATEGORY) - the values the snapshot
        factory stamps when the decoder produces no instruction.
        Decode failure is a class in the taxonomy, not an absence:
        the seam serves it by contract (the illegal-fault result),
        and FUPool's F1 choke point stamps the tval asserted below.
        (The mach_inst words are tval payloads; their own decode
        identity is not the subject here.)
        """
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.interfaces.inst_snapshot_ifc import (
            UNKNOWN_CATEGORY,
            UNKNOWN_CLASS,
            InstSnapshot,
        )
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx
        inst = InstSnapshot(
            mnemonic="unknown",
            pyisa_class=UNKNOWN_CLASS,
            category=UNKNOWN_CATEGORY,
            mach_inst=mach_inst,
        )
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0, 0, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=7,
            dest_count=0,
            fu_idx=fu_idx,
            squashed=False,
        )
        dut.fu_operand_int(req)
        return dut.pending_compute_int[fu_idx]

    def test_illegal_fault_info_carries_encoding(self):
        """illegal (2) -> zero-extended insn encoding (Spike insn.bits())."""
        b = self._run_unknown(0x74445073)
        assert b.fault_detect is True
        assert b.fault_type == 2
        assert b.fault_info.fault_addr == 0x74445073

    def test_illegal_tval_rvc_masked_to_16_bits(self):
        """16-bit pattern for RVC — the same normalization the cosim readout
        applies to .encoding (mask_encoding)."""
        b = self._run_unknown(0xAAAA8082)  # low 2 bits != 0b11 -> 2 bytes
        assert b.fault_detect is True
        assert b.fault_type == 2
        assert b.fault_info.fault_addr == 0x8082

    def test_ebreak_tval_is_fault_pc(self):
        """breakpoint (3) from EBREAK -> fault PC (Spike trap_breakpoint
        tval = pc)."""
        from riscv.decoder import Decoder

        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        fu_idx = resp.fu_idx
        from o3.interfaces.inst_snapshot_ifc import snapshot_from_pyisa

        inst = snapshot_from_pyisa(
            Decoder().decode_inst(0x00100073, 1), 0x00100073
        )  # ebreak
        inst.pc = 0x80000100
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[0, 0, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=8,
            dest_count=0,
            fu_idx=fu_idx,
            squashed=False,
        )
        dut.fu_operand_int(req)
        b = dut.pending_compute_int[fu_idx]
        assert b.fault_detect is True
        assert b.fault_type == 3
        assert b.fault_info.fault_addr == 0x80000100


# ---------------------------------------------------------------------------
# F4 C-9 (grill Q1=B, 2026-11-18) — misaligned AMO/SC/LR raise at EA-compute
# (pyisa ADR 0002) and never reach the memory system.  Cause per the cosim
# gold Spike --isa=rv64gc_zicclsm (probe-verified against the vendored fork
# mmu.cc): misaligned LR -> load access fault (5); misaligned SC/AMO ->
# store/AMO access fault (7).  tval = the bad EA (F1 class table 5/7 -> EA).
# Scalar misaligned ld/st keep executing (ADR 0005/0043 profile) — NOT
# covered here.
# ---------------------------------------------------------------------------

# lr.w a1,(a0) / sc.w a1,x0,(a0) / amoadd.w a1,x0,(a0) — real encodings
# (fork encoding.h MATCH_LR_W=0x1000202f, MATCH_SC_W=0x1800202f,
#  MATCH_AMOADD_W=0x0000202f; rd=a1, rs1=a0, rs2=x0).
_LR_W = 0x100525AF
_SC_W = 0x180525AF
_AMOADD_W = 0x000525AF


class TestMisalignedAtomicsC9:
    """Group 11: misaligned AMO/SC/LR C-9 raise (F4, grill Q1=B)."""

    def _run_atomic(self, mach_inst, ea, uop_type):
        """Drive one atomic through fu_operand and return the bundle."""
        from riscv.decoder import Decoder

        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_mem(P.OpClass_MemRead)
        fu_idx = resp.fu_idx
        from o3.interfaces.inst_snapshot_ifc import snapshot_from_pyisa

        inst = snapshot_from_pyisa(
            Decoder().decode_inst(mach_inst, 1), mach_inst
        )
        inst.pc = 0x80000400
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[ea, 0, 0, 0],
            op_class=P.OpClass_MemRead,
            seqnum=9,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            uop_type=uop_type,
            lq_idx=0,
            sq_idx=0,
        )
        dut.fu_operand_mem(req)
        return dut, dut.pending_compute_mem[fu_idx]

    def test_misaligned_lr_raises_load_access_fault(self):
        """misaligned LR -> fault_type 5, fault_addr = bad EA."""
        from o3.interfaces.iq_issue_ifc import MemUopType

        _, b = self._run_atomic(_LR_W, 0x80000201, MemUopType.LDA)
        assert b.fault_detect is True
        assert b.fault_type == 5
        assert b.fault_info.fault_addr == 0x80000201

    def test_misaligned_sc_raises_store_access_fault(self):
        """misaligned SC -> fault_type 7, fault_addr = bad EA."""
        from o3.interfaces.iq_issue_ifc import MemUopType

        _, b = self._run_atomic(_SC_W, 0x80000202, MemUopType.SC)
        assert b.fault_detect is True
        assert b.fault_type == 7
        assert b.fault_info.fault_addr == 0x80000202

    def test_misaligned_amo_raises_store_access_fault(self):
        """misaligned AMO -> fault_type 7, fault_addr = bad EA."""
        from o3.interfaces.iq_issue_ifc import MemUopType

        _, b = self._run_atomic(_AMOADD_W, 0x80000203, MemUopType.AMO)
        assert b.fault_detect is True
        assert b.fault_type == 7
        assert b.fault_info.fault_addr == 0x80000203

    def test_aligned_atomics_do_not_raise(self):
        """Aligned LR/SC/AMO complete benignly (C-9 is misalign-only)."""
        from o3.interfaces.iq_issue_ifc import MemUopType

        for mach, uop in (
            (_LR_W, MemUopType.LDA),
            (_SC_W, MemUopType.SC),
            (_AMOADD_W, MemUopType.AMO),
        ):
            _, b = self._run_atomic(mach, 0x80000200, uop)
            assert b.fault_detect is False, f"aligned uop {uop} raised"

    def test_faulted_atomics_never_reach_lsq(self):
        """C-9: the faulted bundle follows the LDA/STA faulted rows —
        fault routing only (fu_complete), NO fu_complete_lsq_* firing."""
        from o3.interfaces.iq_issue_ifc import MemUopType

        for mach, uop in (
            (_LR_W, MemUopType.LDA),
            (_SC_W, MemUopType.SC),
            (_AMOADD_W, MemUopType.AMO),
        ):
            dut, b = self._run_atomic(mach, 0x80000201, uop)
            assert b.fault_detect is True

            fired = {"wb": 0, "lsq_load": 0, "lsq_store": 0}
            _wb = dut.fu_complete.method
            _ll = dut.fu_complete_lsq_load.method
            _ls = dut.fu_complete_lsq_store.method

            def _swb(bundle, _o=_wb):
                fired["wb"] += 1
                _o(bundle)

            def _sll(*a, _o=_ll):
                fired["lsq_load"] += 1
                _o(*a)

            def _sls(*a, _o=_ls):
                fired["lsq_store"] += 1
                _o(*a)

            dut.fu_complete.method = _swb
            dut.fu_complete_lsq_load.method = _sll
            dut.fu_complete_lsq_store.method = _sls

            fu_idx = 0
            dut.sim_tick()  # pending -> complete -> up_fire_completions

            assert fired["wb"] == 1, f"{uop}: fault routing must fire WB"
            assert fired["lsq_load"] == 0, f"{uop}: faulted uop hit the LQ"
            assert fired["lsq_store"] == 0, f"{uop}: faulted uop hit the SQ"


# ---------------------------------------------------------------------------
# F3 (plan-set 2026-11-18 P4, grill Q4) — fcsr/fflags/frm accesses with
# FS=Off raise illegal-instruction (Spike verify_permissions parity)
# ---------------------------------------------------------------------------


class TestFpCsrAccessFsOff:
    """F3 scope extension: fcsr/fflags/frm CSR accesses (0x001/0x002/0x003)
    with mstatus.FS == OFF raise illegal-instruction (reads AND writes);
    with FS != OFF they execute cleanly; non-FP CSRs are not FS-gated."""

    @staticmethod
    def _run_csr_access(csr_num, fs):
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P

        dut = make_fupool()
        resp = dut.getUnit_branch(P.OpClass_IprAccess)
        fu_idx = resp.fu_idx
        inst = make_csr_instruction(csr_num)
        assert inst.category == "CSR"
        # ReadOperandBaseCL stamps inst.mstatus_fs at Execute time for CSR
        # ops (read_operand_base_cl.py CSR block) — mirror it here.
        inst.mstatus_fs = fs
        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[1, 0, 0, 0],
            op_class=P.OpClass_IprAccess,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
        )
        dut.fu_operand_branch(req)
        return dut.pending_compute_branch[fu_idx]

    def test_fcsr_family_access_with_fs_off_is_illegal(self):
        from pyisa.riscv.fp import FPUStatus
        from pyisa.riscv.riscv_isa import RiscvISA

        for csr_num in (0x001, 0x002, 0x003):  # fflags / frm / fcsr
            bundle = self._run_csr_access(csr_num, FPUStatus.OFF)
            assert bundle.fault_detect is True, f"CSR 0x{csr_num:03x}"
            assert (
                bundle.fault_type == RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
            ), f"CSR 0x{csr_num:03x}"

    def test_fcsr_family_access_with_fs_initial_is_clean(self):
        from pyisa.riscv.fp import FPUStatus

        for csr_num in (0x001, 0x002, 0x003):
            bundle = self._run_csr_access(csr_num, FPUStatus.INITIAL)
            assert bundle.fault_detect is False, f"CSR 0x{csr_num:03x}"
            assert bundle.fault_type == 0, f"CSR 0x{csr_num:03x}"

    def test_non_fp_csr_access_with_fs_off_is_clean(self):
        from pyisa.riscv.fp import FPUStatus

        bundle = self._run_csr_access(0x305, FPUStatus.OFF)  # mtvec
        assert bundle.fault_detect is False
        assert bundle.fault_type == 0


# ---------------------------------------------------------------------------
# Plan-set P10 (Zfh) — 16-bit half NaN-boxing at the FUPool boundaries
# ---------------------------------------------------------------------------


class TestZfhHBox16:
    """Plan-set P10 (D8 width-generalized): 16-bit half NaN-boxing.

    Write side: every architectural write of a 16-bit half into a 64-bit FP
    physical register is NaN-boxed (|= 0xFFFFFFFFFFFF0000) before result_data.
    Read side (ADR 0038 D8 mirror): a 16-bit FP-register read whose upper 48
    bits are not all 1s yields the canonical h-NaN 0x7E00 (Spike
    defaultNaNF16UI).
    """

    def test_fcvt_h_w_result_nan_boxed_16bit(self):
        """fcvt.h.w float-dest result is NaN-boxed with the 48-bit mask.

        Spike gold (rv64uzfh-v-fcvt @4512): fcvt.h.w f10,a0 writes
        0xffffffffffff4000, not the raw 0x4000.
        """
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P
        from pyisa.riscv.fp import FPUStatus

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatCvt)
        fu_idx = resp.fu_idx

        inst = make_fcvt_h_w_instruction(rd=10, rs1=10)
        assert inst.category == "FPU_INT_TO_FLOAT"
        # ReadOperandBaseCL stamps inst.mstatus_fs at Execute time (see
        # test_end_to_end_fadds_through_fupool): without the stamp the FS=off
        # illegal-instruction trap fires and no result is packaged.
        inst.mstatus_fs = FPUStatus.DIRTY

        req = FUOperandReq(
            valid=True,
            inst=inst,
            operands_data=[2, 0, 0, 0],
            op_class=P.OpClass_FloatCvt,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            wbinfo=WBInfo(dest_phys_reg=[P.FlatIndexBase_Float + 8, 0]),
        )
        dut.fu_operand_float(req)

        assert dut.pending_compute_float[fu_idx].valid is True
        assert (
            dut.pending_compute_float[fu_idx].fault_detect is False
        ), "fcvt.h.w should compute cleanly"
        # fcvt.h.w of 2 -> half 2.0 = 0x4000, boxed |= 0xFFFFFFFFFFFF0000
        assert (
            dut.pending_compute_float[fu_idx].result_data[0].data
            == 0xFFFFFFFFFFFF4000
        )

    def test_fmv_x_h_read_unbox_bad_box_is_canonical_hnan(self):
        """ADR 0038 D8 mirror (16-bit): fmv.x.h of a badly-boxed reg yields
        the canonical h-NaN 0x7E00, not the raw low 16 bits."""
        from o3.interfaces.fu_complete_ifc import WBInfo
        from o3.interfaces.fu_operand_ifc import FUOperandReq
        from o3.params import O3Params as P
        from pyisa.riscv.fp import FPUStatus

        dut = make_fupool()
        resp = dut.getUnit_float(P.OpClass_FloatCvt)
        fu_idx = resp.fu_idx

        inst = make_fmv_x_h_instruction(rd=10, rs1=10)
        assert inst.category == "FPU_FLOAT_TO_INT"
        inst.mstatus_fs = FPUStatus.DIRTY

        req = FUOperandReq(
            valid=True,
            inst=inst,
            # raw 0x4000 in the 64-bit reg: NOT a legal 0xffffffffffff box
            operands_data=[0x0000000000004000, 0, 0, 0],
            op_class=P.OpClass_FloatCvt,
            seqnum=1,
            dest_count=1,
            fu_idx=fu_idx,
            squashed=False,
            # INT dest: the write-side box never applies to x-reg results
            wbinfo=WBInfo(dest_phys_reg=[8, 0]),
        )
        dut.fu_operand_float(req)

        assert dut.pending_compute_float[fu_idx].valid is True
        assert dut.pending_compute_float[fu_idx].fault_detect is False
        # read unbox -> canonical h-NaN 0x7E00 (sign-extends to itself)
        assert dut.pending_compute_float[fu_idx].result_data[0].data == 0x7E00

    def test_nan_box_fp_operand_width_rules(self):
        """D8 width-parameterized read mirror: 16/32-bit bad box collapses to
        the canonical NaN (0x7E00 / 0x7FC00000); well-boxed values pass their
        low bits; 64-bit values pass through untouched."""
        from o3.fu_pool_cl import _nan_box_fp_operand

        # 16-bit (Zfh): the upper 48 bits must be all 1s
        assert _nan_box_fp_operand(0x0000000000004000, 16) == 0x7E00
        assert _nan_box_fp_operand(0xFFFFFFFFFFFF4000, 16) == 0x4000
        assert _nan_box_fp_operand(0xFFFFFFFFFFFFBC66, 16) == 0xBC66
        # 32-bit D8 rule unchanged
        assert _nan_box_fp_operand(0x0000000040800000, 32) == 0x7FC00000
        assert _nan_box_fp_operand(0xFFFFFFFF40800000, 32) == 0x40800000
        # 64-bit passes through
        assert (
            _nan_box_fp_operand(0x123456789ABCDEF0, 64) == 0x123456789ABCDEF0
        )
        # Signed delivery (CI fix batch, 2026-12-15): a properly
        # boxed value can arrive as a sign-extended NEGATIVE Python
        # int (the seam delivers register values signed).  The box
        # check masks to the 64-bit register value first, so the
        # signed form of a good box passes its low bits exactly
        # like the positive form -- before the fix, val >> k was -1
        # for every negative val and each of these canonicalized
        # (rv64ud-p-move test 43: fmv of 0xffffffff12345678).
        assert _nan_box_fp_operand(0xFFFFFFFF12345678 - (1 << 64), 32) == (
            0x12345678
        )
        assert _nan_box_fp_operand(0xFFFFFFFF40800000 - (1 << 64), 32) == (
            0x40800000
        )
        assert _nan_box_fp_operand(0xFFFFFFFFFFFF4000 - (1 << 64), 16) == (
            0x4000
        )
        assert _nan_box_fp_operand(0xFFFFFFFFFFFFBC66 - (1 << 64), 16) == (
            0xBC66
        )
        # A signed, IMPROPERLY boxed value still canonicalizes.
        assert _nan_box_fp_operand(0xFFFFFFFE12345678 - (1 << 64), 32) == (
            0x7FC00000
        )
        assert _nan_box_fp_operand(0xFFFFFFFFFFFE4000 - (1 << 64), 16) == (
            0x7E00
        )

    def test_sb_nan_box_signed_representation_parity(self):
        """The seam's _sb_nan_box (generated port of
        _nan_box_fp_operand in static_isa_compute.py) follows the
        same signed-delivery rule as the model original: mask
        before comparing, at both widths."""
        from o3.fu_pool_cl import _nan_box_fp_operand
        from o3.interfaces.static_isa_compute import _sb_nan_box

        cases = [
            (0xFFFFFFFF12345678 - (1 << 64), 32),
            (0xFFFFFFFF40800000 - (1 << 64), 32),
            (0xFFFFFFFE12345678 - (1 << 64), 32),
            (0xFFFFFFFF40800000, 32),
            (0x0000000040800000, 32),
            (0xFFFFFFFFFFFF4000 - (1 << 64), 16),
            (0xFFFFFFFFFFFE4000 - (1 << 64), 16),
            (0xFFFFFFFFFFFFBC66, 16),
            (0x0000000000004000, 16),
            (0x123456789ABCDEF0, 64),
        ]
        for val, width in cases:
            assert _sb_nan_box(val, width) == _nan_box_fp_operand(val, width)
        # The failing CI case, pinned literally.
        assert _sb_nan_box(0xFFFFFFFF12345678 - (1 << 64), 32) == 0x12345678
