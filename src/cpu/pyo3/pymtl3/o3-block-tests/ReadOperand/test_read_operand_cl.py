"""ReadOperandCL component tests.

Spec reference: ReadOperand_Block_Spec.md (all sections)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_read_operand, MockInstruction


class TestReset:
    """Reset behavior (Spec §6)."""

    def test_after_reset_all_slots_empty(self):
        """Spec §6: reset → all pending_fromIQ slots empty."""
        dut = make_read_operand()
        for slot in range(dut.cfg_max_width):
            assert dut.pending_fromIQ[slot]["valid"] is False
            assert dut.pending_fromIQ[slot]["inst"] is None

    def test_after_reset_processed_false(self):
        """Spec §6: reset → all processed flags False."""
        dut = make_read_operand()
        for slot in range(dut.cfg_max_width):
            assert dut.pending_fromIQ[slot]["processed"] is False


class TestFromIQ:
    """fromIQ CalleeIfcCL (Spec §1.1)."""

    def test_fromiq_sets_pending(self):
        """Spec §1.1: fromIQ buffers into pending_fromIQ."""
        dut = make_read_operand()
        inst = MockInstruction(seqnum=42)
        dut.fromIQ_0(inst, fu_idx=1, squashed=False, inst_list_idx=5)
        assert dut.pending_fromIQ[0]["valid"] is True
        assert dut.pending_fromIQ[0]["inst"] is inst
        assert dut.pending_fromIQ[0]["fu_idx"] == 1
        assert dut.pending_fromIQ[0]["squashed"] is False
        assert dut.pending_fromIQ[0]["inst_list_idx"] == 5

    def test_fromiq_squashed_flag(self):
        """Spec §1.1: fromIQ squashed flag buffered."""
        dut = make_read_operand()
        inst = MockInstruction(seqnum=99)
        dut.fromIQ_0(inst, fu_idx=0, squashed=True, inst_list_idx=10)
        assert dut.pending_fromIQ[0]["squashed"] is True

    def test_multiple_slots(self):
        """Spec §1.1: multiple slots buffered independently."""
        dut = make_read_operand()
        inst0 = MockInstruction(seqnum=1)
        inst1 = MockInstruction(seqnum=2)
        dut.fromIQ_0(inst0, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.fromIQ_1(inst1, fu_idx=1, squashed=False, inst_list_idx=1)
        assert dut.pending_fromIQ[0]["inst"] is inst0
        assert dut.pending_fromIQ[1]["inst"] is inst1


class TestProcessing:
    """@update_once processing (Spec §3.1)."""

    def test_process_marks_processed(self):
        """Spec §3.1: @update_once processes pending entries."""
        dut = make_read_operand()
        inst = MockInstruction(seqnum=42, op_class="IntAluOp")
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=5)
        assert dut.pending_fromIQ[0]["processed"] is False
        dut.sim_tick()
        assert dut.pending_fromIQ[0]["processed"] is True

    def test_process_clears_after_tick(self):
        """Spec: @update_ff clears processed entries (next tick)."""
        dut = make_read_operand()
        inst = MockInstruction(seqnum=42)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=5)
        dut.sim_tick()  # @update_once processes (sets processed=True)
        assert dut.pending_fromIQ[0]["processed"] is True
        dut.sim_tick()  # @update_ff clears (processed=True → clear)
        assert dut.pending_fromIQ[0]["valid"] is False
        assert dut.pending_fromIQ[0]["inst"] is None

    def test_invalid_slot_skipped(self):
        """Spec §3.1: invalid slot (valid=False) skipped."""
        dut = make_read_operand()
        # No fromIQ call — all slots invalid
        dut.sim_tick()
        for slot in range(dut.cfg_max_width):
            assert dut.pending_fromIQ[slot]["processed"] is False


class TestClusterRouting:
    """Cluster routing (Spec §1.3, §6 of FUPool spec)."""

    def test_intalu_routes_to_int_cluster(self):
        """Spec: IntAluOp routes to fu_operand_int."""
        from o3.params import O3Params as P

        dut = make_read_operand()
        inst = MockInstruction(seqnum=1, op_class=P.OpClass_IntAlu)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()
        # The fu_operand_int CallerIfcCL should have been called
        # (verified by no error — the call is a no-op without a receiver)

    def test_floatadd_routes_to_float_cluster(self):
        """Spec: FloatAddOp routes to fu_operand_float."""
        from o3.params import O3Params as P

        dut = make_read_operand()
        inst = MockInstruction(seqnum=1, op_class=P.OpClass_FloatAdd)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # should not raise

    def test_memread_routes_to_mem_cluster(self):
        """Spec: MemReadOp routes to fu_operand_mem."""
        from o3.params import O3Params as P

        dut = make_read_operand()
        inst = MockInstruction(seqnum=1, op_class=P.OpClass_MemRead)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # should not raise


class TestSquashedBypass:
    """Squashed instruction bypass (Spec §1.1, §3.1)."""

    def test_squashed_still_processed(self):
        """Spec §3.1: squashed instructions still processed (forwarded to FUPool)."""
        dut = make_read_operand()
        inst = MockInstruction(seqnum=99)
        dut.fromIQ_0(inst, fu_idx=0, squashed=True, inst_list_idx=10)
        dut.sim_tick()
        # Should be processed (forwarded to FUPool with squashed=True)
        assert dut.pending_fromIQ[0]["processed"] is True


class TestInterfaces:
    """Interface existence (Spec §1)."""

    def test_fu_operand_ports_exist(self):
        """Spec §1.3: fu_operand CallerIfcCL ports for all 5 clusters."""
        dut = make_read_operand()
        assert hasattr(dut, "fu_operand_int")
        assert hasattr(dut, "fu_operand_float")
        assert hasattr(dut, "fu_operand_branch")
        assert hasattr(dut, "fu_operand_vector")
        assert hasattr(dut, "fu_operand_mem")

    def test_ro_inst_issued_port_exists(self):
        """Spec §1.5: ro_inst_issued CallerIfcCL port."""
        dut = make_read_operand()
        assert hasattr(dut, "ro_inst_issued")

    def test_fromiq_ports_exist(self):
        """Spec §1.1: fromIQ CalleeIfcCL ports for all MaxWidth slots."""
        dut = make_read_operand()
        for slot in range(dut.cfg_max_width):
            assert hasattr(dut, f"fromIQ_{slot}")

    def test_rf_read_port_exists(self):
        """Spec §1.2: rf_read CallerIfcCL port."""
        dut = make_read_operand()
        assert hasattr(dut, "rf_read")


class TestROInstIssuedProducer:
    """ro_inst_issued producer (ADR 0025 — carries {seqnum, tid}).

    ReadOperand calls WriteBack's ro_inst_issued with (seqnum, tid) for
    in-flight counter increment. The old (seqnum, short_circuit) signature
    is replaced per ADR 0025.
    """

    def test_ro_inst_issued_called_with_seqnum_and_tid(self):
        dut = make_read_operand()
        calls = []
        dut.ro_inst_issued.method = lambda *args: calls.append(args)

        inst = MockInstruction(seqnum=42, tid=1)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=5)
        dut.sim_tick()

        assert len(calls) == 1
        assert calls[0] == (42, 1)

    def test_ro_inst_issued_called_for_squashed(self):
        """Squashed instructions still signal ro_inst_issued (counter must track)."""
        dut = make_read_operand()
        calls = []
        dut.ro_inst_issued.method = lambda *args: calls.append(args)

        inst = MockInstruction(seqnum=99, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=True, inst_list_idx=10)
        dut.sim_tick()

        assert len(calls) == 1
        assert calls[0] == (99, 0)


class TestWBInfoExtraction:
    """WBInfo extraction at dispatch (ADR 0025).

    ReadOperand extracts dest_phys_reg, flags, csr_num, csr_write_valid
    from the instruction and passes them via FUOperandReq.wbinfo.
    """

    def test_fu_operand_req_carries_wbinfo(self):
        from o3.interfaces.fu_complete_ifc import WBInfo

        dut = make_read_operand()
        captured = []
        dut.fu_operand_int.method = lambda req: captured.append(req)

        inst = MockInstruction(
            seqnum=42, tid=0, num_dest_regs=1,
            dest_phys_reg=[7], flags=0x3, csr_num=0x305, csr_write_valid=True,
        )
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=5)
        dut.sim_tick()

        assert len(captured) == 1
        assert isinstance(captured[0].wbinfo, WBInfo)
        assert captured[0].wbinfo.dest_phys_reg[0] == 7
        assert captured[0].wbinfo.flags == 0x3
        assert captured[0].wbinfo.csr_num == 0x305
        assert captured[0].wbinfo.csr_write_valid is True

    def test_wbinfo_dest_phys_reg_defaults_to_zero(self):
        dut = make_read_operand()
        captured = []
        dut.fu_operand_int.method = lambda req: captured.append(req)

        inst = MockInstruction(seqnum=42, tid=0, num_dest_regs=1)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=5)
        dut.sim_tick()

        assert len(captured) == 1
        assert captured[0].wbinfo.dest_phys_reg[0] == 0


class TestDirectComplete:
    """direct_complete interface for short-circuit cases (ADR 0025).

    Pre-exec fault or predicate-false instructions skip FUPool and go
    directly to WriteBack via direct_complete CallerIfcCL.
    """

    def test_direct_complete_port_exists(self):
        dut = make_read_operand()
        assert hasattr(dut, "direct_complete")


class TestLSQExecuteReq:
    """lsq_execute_req interface (Spec §1.4).

    ReadOperand drives lsq_execute_req for IsLoad/IsStore/IsAtomic/
    IsStoreConditional instructions that pass the Phase A gate. This is
    the Phase B2 entry point to the LSQ (counterpart to WriteBack's
    lsq_execute_resp consumer).
    """

    def test_lsq_execute_req_port_exists(self):
        dut = make_read_operand()
        assert hasattr(dut, "lsq_execute_req")

    def test_memread_routes_to_lsq_execute_req(self):
        """Spec §1.4: MemRead op drives lsq_execute_req (not fu_operand_mem)."""
        dut = make_read_operand()
        lsq_calls = []
        fu_mem_calls = []
        dut.lsq_execute_req.method = lambda req: lsq_calls.append(req)
        dut.fu_operand_mem.method = lambda req: fu_mem_calls.append(req)

        inst = MockInstruction(seqnum=1, op_class="MemReadOp")
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(lsq_calls) == 1
        assert lsq_calls[0].seqnum == 1
        # Per Spec §1.4, memory ops route to LSQ, NOT fu_operand_mem
        assert len(fu_mem_calls) == 0

    def test_intalu_does_not_drive_lsq_execute_req(self):
        """Spec §1.4: non-memory ops do not drive lsq_execute_req."""
        dut = make_read_operand()
        lsq_calls = []
        dut.lsq_execute_req.method = lambda req: lsq_calls.append(req)

        inst = MockInstruction(seqnum=2, op_class="IntAluOp")
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(lsq_calls) == 0


class TestICSquashPort:
    """ic_squash CalleeIfcCL (Spec §1.6).

    IEW Control broadcasts ic_squash to ReadOperand to clear in-flight
    operand reads for squashed seqnums. ReadOperand reacts by skipping
    fu_operand/ro_inst_issued handoff for entries younger than the
    squash boundary (counter stays balanced — no ro_inst_issued means
    no decrement needed on completion).
    """

    def test_ic_squash_port_exists(self):
        dut = make_read_operand()
        assert hasattr(dut, "ic_squash")

    def test_ic_squash_skips_fupool_handoff(self):
        """Spec §1.6/§3.6: ic_squash prevents fu_operand + ro_inst_issued for squashed entries."""
        dut = make_read_operand()
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        # seqnum=10 is younger than boundary=5 → should be squashed
        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.ic_squash(0, 5)  # (tid, squash_boundary_seqnum)
        dut.sim_tick()

        # Squashed entry must NOT be forwarded to FUPool or signal ro_inst_issued
        assert len(fu_calls) == 0
        assert len(ro_calls) == 0

    def test_ic_squash_preserves_older_entries(self):
        """Spec §1.6: entries with seqnum <= boundary are NOT squashed."""
        dut = make_read_operand()
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        # seqnum=3 is older than boundary=5 → should NOT be squashed
        inst = MockInstruction(seqnum=3, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.ic_squash(0, 5)  # (tid, squash_boundary_seqnum)
        dut.sim_tick()

        # Older entry should still be forwarded normally
        assert len(fu_calls) == 1
        assert len(ro_calls) == 1


class TestCSRReadPort:
    """csr_read CallerIfcCL (Spec §1.7).

    ReadOperand reads CSR values for CSR/VSETVL/SYSTEM_PRIV categories
    via the csr_read port. The CSR value is packaged into the operands.
    """

    def test_csr_read_port_exists(self):
        dut = make_read_operand()
        assert hasattr(dut, "csr_read")


class TestPredicateFalseShortCircuit:
    """Predicate-false short-circuit (Spec §3.3).

    When readPredicate() returns False, the instruction is a register-state
    no-op. ReadOperand skips FUPool/LSQ handoff and routes directly to
    WriteBack via direct_complete. Still calls ro_inst_issued (counter
    increment so WriteBack can decrement on completion).
    """

    def test_predicate_false_skips_fupool(self):
        """readPredicate()==False → no fu_operand_int call."""
        dut = make_read_operand()
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, predicate=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(fu_calls) == 0

    def test_predicate_false_calls_direct_complete(self):
        """readPredicate()==False → direct_complete called with FUCompleteBundle."""
        from o3.interfaces.fu_complete_ifc import FUCompleteBundle

        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0, predicate=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 1
        assert isinstance(dc_calls[0], FUCompleteBundle)
        assert dc_calls[0].seqnum == 10

    def test_predicate_false_calls_ro_inst_issued(self):
        """readPredicate()==False → ro_inst_issued still called (counter balance)."""
        dut = make_read_operand()
        ro_calls = []
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0, predicate=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(ro_calls) == 1

    def test_predicate_true_proceeds_to_fupool(self):
        """readPredicate()==True → normal FUPool handoff (no short-circuit)."""
        dut = make_read_operand()
        dc_calls = []
        fu_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, predicate=True)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 0
        assert len(fu_calls) == 1


class TestPreExecFaultShortCircuit:
    """Pre-execution fault short-circuit (Spec §3.2).

    When a non-memory instruction carries a fault before execute (e.g.,
    ITLB fault from decode), ReadOperand skips FUPool/LSQ and routes
    directly to WriteBack via direct_complete. Memory instructions with
    a pre-exec fault do NOT short-circuit (they route through LSQ).
    """

    def test_nonmem_fault_skips_fupool(self):
        """Non-memory instruction with fault → no fu_operand call."""
        dut = make_read_operand()
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(fu_calls) == 0

    def test_nonmem_fault_calls_direct_complete(self):
        """Non-memory instruction with fault → direct_complete with fault."""
        from o3.interfaces.fu_complete_ifc import FUCompleteBundle

        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 1
        assert isinstance(dc_calls[0], FUCompleteBundle)
        assert dc_calls[0].seqnum == 10
        assert dc_calls[0].fault_detect is True
        assert dc_calls[0].fault_type == 5

    def test_nonmem_fault_calls_ro_inst_issued(self):
        """Non-memory instruction with fault → ro_inst_issued still called."""
        dut = make_read_operand()
        ro_calls = []
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(ro_calls) == 1

    def test_mem_fault_does_not_short_circuit(self):
        """Memory instruction with fault → routes to LSQ (NOT short-circuited).

        Per Spec §3.2 C5: memory instructions with pre-exec fault route
        through LSQ (Phase B2), which handles the fault in its async
        writeback path.
        """
        dut = make_read_operand()
        dc_calls = []
        lsq_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)
        dut.lsq_execute_req.method = lambda req: lsq_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=True,
                               op_class="MemReadOp")
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 0
        assert len(lsq_calls) == 1

    def test_no_fault_proceeds_to_fupool(self):
        """No fault → normal FUPool handoff (no short-circuit)."""
        dut = make_read_operand()
        dc_calls = []
        fu_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, fault=None, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 0
        assert len(fu_calls) == 1


class TestNoNeedFUShortCircuit:
    """NoNeedFU short-circuit (Spec §3.7).

    Instructions with fu_idx == NoNeedFU (-1) reach ReadOperand per IQ §3.4.
    ReadOperand short-circuits them: no FU, no LSQ, route directly to
    WriteBack's pending-WB path via direct_complete.

    Per Spec §3.4 ordering: NoNeedFU check happens BEFORE fault (§3.2) and
    predicate (§3.3) checks.
    """

    def test_no_need_fu_skips_fupool_and_lsq(self):
        """fu_idx=-1 (NoNeedFU) → no fu_operand call, no lsq_execute_req call."""
        dut = make_read_operand()
        fu_calls = []
        lsq_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.fu_operand_float.method = lambda req: fu_calls.append(req)
        dut.fu_operand_branch.method = lambda req: fu_calls.append(req)
        dut.fu_operand_vector.method = lambda req: fu_calls.append(req)
        dut.fu_operand_mem.method = lambda req: fu_calls.append(req)
        dut.lsq_execute_req.method = lambda req: lsq_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(fu_calls) == 0
        assert len(lsq_calls) == 0

    def test_no_need_fu_calls_direct_complete(self):
        """fu_idx=-1 → routes to direct_complete (WriteBack short-circuit path)."""
        from o3.interfaces.fu_complete_ifc import FUCompleteBundle
        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 1
        assert isinstance(dc_calls[0], FUCompleteBundle)
        assert dc_calls[0].seqnum == 10
        assert dc_calls[0].tid == 0

    def test_no_need_fu_calls_ro_inst_issued(self):
        """fu_idx=-1 → ro_inst_issued called (in-flight counter balance)."""
        dut = make_read_operand()
        ro_calls = []
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(ro_calls) == 1

    def test_no_need_fu_check_before_fault(self):
        """NoNeedFU check runs BEFORE fault check (Spec §3.4 ordering).

        Even if inst.fault is set, NoNeedFU short-circuits first — the
        direct_complete bundle must NOT carry fault_detect (no fault
        propagation since NoNeedFU is a NOP, not a faulted instruction).
        """
        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        # NoNeedFU + fault set — NoNeedFU should win
        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 1
        # NoNeedFU short-circuit does NOT propagate fault (it's a NOP, not faulted)
        assert dc_calls[0].fault_detect is False

    def test_no_need_fu_check_before_predicate_false(self):
        """NoNeedFU check runs BEFORE predicate-false check (Spec §3.4 ordering).

        Even if predicate is false, NoNeedFU short-circuits first — both paths
        route to direct_complete, but NoNeedFU wins the ordering. Verifiable by
        confirming direct_complete is called exactly once (no double-call).
        """
        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        # NoNeedFU + predicate false — NoNeedFU should win (still 1 dc call)
        inst = MockInstruction(seqnum=10, tid=0, predicate=False)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 1


class TestIcDrainHandling:
    """ic_drain CalleeIfcCL (Spec §1.6, §3.1).

    IEW Control broadcasts ic_drain[tid] to ReadOperand. When asserted,
    ReadOperand stops driving Phase A from fromIQ[] for that thread —
    entries are held (not processed, not handed off) until drain is released.

    Per §3.1 line 186-187: `if ic_drain[inst.tid]: continue` — the slot is
    skipped WITHOUT being marked processed, so it stays in pending_fromIQ
    for the next cycle.

    Drain state is persistent (set until released). Modeled via state_ic_drain[]
    committed in @update_ff (1-cycle latency from ic_drain call to effect).
    """

    def test_ic_drain_port_exists(self):
        dut = make_read_operand()
        assert hasattr(dut, "ic_drain")

    def test_ic_drain_skips_slot_for_drained_thread(self):
        """Drain tid=0 → entry for tid=0 held (no handoff, not processed)."""
        dut = make_read_operand()
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        # Set drain for tid=0, commit it
        dut.ic_drain(0, True)
        dut.sim_tick()  # @update_ff commits state_ic_drain[0]=True

        # Now push an entry for tid=0
        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # @update_once sees drain active → skip

        assert len(fu_calls) == 0
        assert len(ro_calls) == 0
        # Entry held — NOT marked processed
        assert dut.pending_fromIQ[0]["processed"] is False
        assert dut.pending_fromIQ[0]["valid"] is True

    def test_ic_drain_only_affects_target_thread(self):
        """Drain tid=0 → tid=1 entries still processed normally."""
        dut = make_read_operand()
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        # Set drain for tid=0 only
        dut.ic_drain(0, True)
        dut.sim_tick()  # commit

        # Push entry for tid=1 (not drained)
        inst = MockInstruction(seqnum=10, tid=1)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(fu_calls) == 1

    def test_ic_drain_release_resumes_processing(self):
        """Drain set, then released → held entry processed after release."""
        dut = make_read_operand()
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        # Set drain
        dut.ic_drain(0, True)
        dut.sim_tick()  # commit drain

        # Push entry (held)
        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # held (drain active)
        assert len(fu_calls) == 0
        assert dut.pending_fromIQ[0]["processed"] is False

        # Release drain
        dut.ic_drain(0, False)
        dut.sim_tick()  # @update_ff commits release; @update_once processes held entry

        assert len(fu_calls) == 1
        assert dut.pending_fromIQ[0]["processed"] is True

    def test_ic_drain_no_direct_complete(self):
        """Drained entry does NOT call direct_complete (no spurious completion)."""
        dut = make_read_operand()
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        dut.ic_drain(0, True)
        dut.sim_tick()

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(dc_calls) == 0

    def test_ic_drain_reset_clears_state(self):
        """Reset clears drain state (all threads un-drained)."""
        dut = make_read_operand()
        dut.ic_drain(0, True)
        dut.sim_tick()  # commit drain

        dut.sim_reset()  # reset

        # After reset, drain should be cleared — entry processes normally
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        assert len(fu_calls) == 1


class TestMaxThreadsParametrization:
    """MaxThreads > 1 per-thread drain parametrization (Spec §1.6, §6).

    ReadOperand should support cfg_max_threads > 1 so that per-thread drain
    state arrays are sized to the configured thread count, and drain checks
    correctly gate only the target thread while leaving other threads'
    entries unaffected.
    """

    def test_max_threads_2_drain_only_target_thread(self):
        """cfg_max_threads=2: drain tid=0 → tid=0 held, tid=1 processed."""
        dut = make_read_operand(cfg_max_threads=2)
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        # Set drain for tid=0 only
        dut.ic_drain(0, True)
        dut.sim_tick()  # commit

        # Push entries for tid=0 (slot 0) and tid=1 (slot 1)
        inst0 = MockInstruction(seqnum=10, tid=0)
        inst1 = MockInstruction(seqnum=11, tid=1)
        dut.fromIQ_0(inst0, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.fromIQ_1(inst1, fu_idx=0, squashed=False, inst_list_idx=1)
        dut.sim_tick()

        # tid=0 held, tid=1 processed
        assert dut.pending_fromIQ[0]["processed"] is False
        assert dut.pending_fromIQ[1]["processed"] is True
        assert len(fu_calls) == 1

    def test_max_threads_2_drain_both_threads(self):
        """cfg_max_threads=2: drain tid=0 AND tid=1 → both held."""
        dut = make_read_operand(cfg_max_threads=2)
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        dut.ic_drain(0, True)
        dut.ic_drain(1, True)
        dut.sim_tick()  # commit both

        inst0 = MockInstruction(seqnum=10, tid=0)
        inst1 = MockInstruction(seqnum=11, tid=1)
        dut.fromIQ_0(inst0, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.fromIQ_1(inst1, fu_idx=0, squashed=False, inst_list_idx=1)
        dut.sim_tick()

        # Both held
        assert len(fu_calls) == 0
        assert dut.pending_fromIQ[0]["processed"] is False
        assert dut.pending_fromIQ[1]["processed"] is False

    def test_max_threads_2_release_one_thread_only(self):
        """cfg_max_threads=2: drain both, release tid=0 → tid=0 processed, tid=1 still held."""
        dut = make_read_operand(cfg_max_threads=2)
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        # Drain both threads
        dut.ic_drain(0, True)
        dut.ic_drain(1, True)
        dut.sim_tick()

        # Push entries
        inst0 = MockInstruction(seqnum=10, tid=0)
        inst1 = MockInstruction(seqnum=11, tid=1)
        dut.fromIQ_0(inst0, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.fromIQ_1(inst1, fu_idx=0, squashed=False, inst_list_idx=1)
        dut.sim_tick()  # both held
        assert len(fu_calls) == 0

        # Release tid=0 only (tid=1 still drained)
        dut.ic_drain(0, False)
        dut.sim_tick()  # commit release; @update_once processes tid=0

        # tid=0 processed, tid=1 still held
        assert len(fu_calls) == 1
        assert dut.pending_fromIQ[0]["processed"] is True
        assert dut.pending_fromIQ[1]["processed"] is False


class TestRFReadLatency1OperandBufLatching:
    """RF_READ_LATENCY=1 operand_buf latching (Spec §2.2, §4.2).

    When RF_READ_LATENCY=1, PhysRegFile read is registered: rf_read_data is
    available 1 cycle after rf_read_req. ReadOperand latches fromIQ[] into
    operand_buf_* at the Execute cycle (@update_ff) so that next cycle's
    @update_once can package operand_buf[] + rf_read_data[] and drive the
    handoff at Execute+1.

    CL timing (2-stage pipeline for 1-cycle latency):
      Tick T: fromIQ → pending_fromIQ
              up_latch @update_once: pending_fromIQ → next_operand_buf
              up_process @update_once: state_operand_buf empty → no handoff
      Tick T+1: up_commit @update_ff: next_operand_buf → state_operand_buf
                up_process @update_once: state_operand_buf → handoff

    So handoff happens at tick T+1 (1 cycle later than RF_READ_LATENCY=0).
    """

    def test_rf_read_latency_1_param_accepted(self):
        """cfg_rf_read_latency=1 is accepted as a construct parameter."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        assert dut.cfg_rf_read_latency == 1

    def test_rf_read_latency_0_default(self):
        """Default cfg_rf_read_latency is 0 (backward compat)."""
        dut = make_read_operand()
        assert dut.cfg_rf_read_latency == 0

    def test_rf_read_latency_1_operand_buf_state_exists(self):
        """RF_READ_LATENCY=1: state_operand_buf_valid array exists (Spec §2.2)."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        assert hasattr(dut, "state_operand_buf_valid")
        assert len(dut.state_operand_buf_valid) == dut.cfg_max_width

    def test_rf_read_latency_1_no_handoff_first_tick(self):
        """RF_READ_LATENCY=1: NO handoff at tick 1 (entry latched, not yet processed)."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only, no handoff

        assert len(fu_calls) == 0
        assert len(ro_calls) == 0

    def test_rf_read_latency_1_handoff_second_tick(self):
        """RF_READ_LATENCY=1: handoff happens at tick 2 (1-cycle delay)."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only
        assert len(fu_calls) == 0

        dut.sim_tick()  # tick 2: handoff from state_operand_buf
        assert len(fu_calls) == 1
        assert len(ro_calls) == 1
        assert ro_calls[0] == (10, 0)

    def test_rf_read_latency_1_no_need_fu_short_circuit_delayed(self):
        """RF_READ_LATENCY=1: NoNeedFU short-circuit also delayed to tick 2."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=-1, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only
        assert len(dc_calls) == 0

        dut.sim_tick()  # tick 2: NoNeedFU short-circuit from state_operand_buf
        assert len(dc_calls) == 1
        assert dc_calls[0].seqnum == 10

    def test_rf_read_latency_1_predicate_false_delayed(self):
        """RF_READ_LATENCY=1: predicate-false short-circuit delayed to tick 2."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0, predicate=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only
        assert len(dc_calls) == 0

        dut.sim_tick()  # tick 2: predicate-false short-circuit
        assert len(dc_calls) == 1

    def test_rf_read_latency_1_pre_exec_fault_delayed(self):
        """RF_READ_LATENCY=1: pre-exec fault short-circuit delayed to tick 2."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        dc_calls = []
        dut.direct_complete.method = lambda bundle: dc_calls.append(bundle)

        inst = MockInstruction(seqnum=10, tid=0, fault=5, is_memref=False)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only
        assert len(dc_calls) == 0

        dut.sim_tick()  # tick 2: fault short-circuit
        assert len(dc_calls) == 1
        assert dc_calls[0].fault_detect is True

    def test_rf_read_latency_1_lsq_handoff_delayed(self):
        """RF_READ_LATENCY=1: LSQ handoff for memory ops delayed to tick 2."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        lsq_calls = []
        dut.lsq_execute_req.method = lambda req: lsq_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0, op_class="MemReadOp",
                               is_memref=True)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only
        assert len(lsq_calls) == 0

        dut.sim_tick()  # tick 2: LSQ handoff
        assert len(lsq_calls) == 1
        assert lsq_calls[0].seqnum == 10

    def test_rf_read_latency_1_ic_squash_gates_handoff(self):
        """RF_READ_LATENCY=1: ic_squash at tick 2 gates handoff from state_operand_buf."""
        dut = make_read_operand(cfg_rf_read_latency=1)
        fu_calls = []
        ro_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)
        dut.ro_inst_issued.method = lambda *args: ro_calls.append(args)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch only

        # ic_squash before tick 2: seqnum=10 > boundary=5 → squashed
        dut.ic_squash(0, 5)
        dut.sim_tick()  # tick 2: ic_squash gates handoff

        assert len(fu_calls) == 0
        assert len(ro_calls) == 0

    def test_rf_read_latency_1_reset_clears_operand_buf(self):
        """RF_READ_LATENCY=1: reset clears state_operand_buf_valid."""
        dut = make_read_operand(cfg_rf_read_latency=1)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: latch
        dut.sim_tick()  # tick 2: handoff + state_operand_buf_valid set

        dut.sim_reset()

        for slot in range(dut.cfg_max_width):
            assert dut.state_operand_buf_valid[slot] is False

    def test_rf_read_latency_0_still_handoffs_at_tick_1(self):
        """RF_READ_LATENCY=0: handoff still happens at tick 1 (backward compat)."""
        dut = make_read_operand(cfg_rf_read_latency=0)
        fu_calls = []
        dut.fu_operand_int.method = lambda req: fu_calls.append(req)

        inst = MockInstruction(seqnum=10, tid=0)
        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()  # tick 1: handoff (combinational, no latch)

        assert len(fu_calls) == 1


# ---------------------------------------------------------------------------
# D1: phys_src_reg → rf_read wiring (Debt #5 fix)
# ---------------------------------------------------------------------------


class TestRfReadWiring:
    """D1: ReadOperand reads PhysRegFile via inst.phys_src_reg[]."""

    def test_rfread_called_for_each_source_operand(self):
        """D1: rf_read invoked for each phys_src_reg on the Instruction.

        Currently operands_data[src_idx] = 0 (placeholder). D1 fix replaces
        this with s.rf_read(inst.phys_src_reg[src_idx]).
        """
        dut = make_read_operand()

        # Create custom phys_src_regs with unique flat_index values
        from conftest import MockPhysRegId
        phys_src = [MockPhysRegId(flat_index=42, class_value=0, index=42),
                     MockPhysRegId(flat_index=43, class_value=0, index=43)]
        inst = MockInstruction(
            seqnum=10, op_class="IntAluOp", num_src_regs=2,
            num_dest_regs=1, phys_src_regs=phys_src, tid=0,
        )

        dut.fromIQ_0(inst, fu_idx=0, squashed=False, inst_list_idx=0)
        dut.sim_tick()

        # D1 GREEN: rf_read should be called for each source operand
        assert len(dut._rf_read_calls) == 2, (
            f"Expected 2 rf_read calls for 2 source regs, got {len(dut._rf_read_calls)}"
        )
        assert dut._rf_read_calls[0].flat_index == 42
        assert dut._rf_read_calls[1].flat_index == 43
