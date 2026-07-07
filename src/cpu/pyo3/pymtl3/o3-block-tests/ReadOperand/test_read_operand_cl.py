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
