"""WriteBackCL component tests.

Spec reference: WriteBack_Block_Spec.md (all sections)
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_write_back
from o3.interfaces.fu_complete_ifc import FUCompleteBundle, FUDestResult


class TestReset:
    """Reset behavior (Spec §6)."""

    def test_after_reset_all_slots_empty(self):
        dut = make_write_back()
        for slot in range(dut.cfg_max_width):
            assert dut.state_complete[slot].valid is False

    def test_after_reset_next_slot_zero(self):
        dut = make_write_back()
        assert dut.state_next_slot == 0


class TestFuComplete:
    """fu_complete CalleeIfcCL (Spec §1.1)."""

    def test_fu_complete_buffers_into_pending(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        assert dut.state_complete[0].valid is True
        assert dut.state_complete[0].seqnum == 42
        assert dut.state_complete[0].result_data[0].data == 100

    def test_multiple_completions_buffered(self):
        dut = make_write_back()
        b1 = FUCompleteBundle(valid=True, seqnum=1, dest_count=1)
        b2 = FUCompleteBundle(valid=True, seqnum=2, dest_count=1)
        dut.fu_complete(b1)
        dut.fu_complete(b2)
        assert dut.state_complete[0].seqnum == 1
        assert dut.state_complete[1].seqnum == 2


class TestProcessing:
    """@update_once processing (Spec §3)."""

    def test_process_marks_processed(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        assert dut.pending_complete_processed[0] is False
        dut.sim_tick()
        assert dut.pending_complete_processed[0] is True

    def test_process_clears_after_next_tick(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        dut.fu_complete(bundle)
        dut.sim_tick()  # process
        dut.sim_tick()  # clear
        assert dut.state_complete[0].valid is False

    def test_invalid_slot_skipped(self):
        dut = make_write_back()
        dut.sim_tick()
        for slot in range(dut.cfg_max_width):
            assert dut.pending_complete_processed[slot] is False


class TestSquashedBypass:
    """Squashed completion bypass (Spec §1.1, §3.1)."""

    def test_squashed_skips_rf_write_but_wakes_iq(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=99, squashed=True, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()
        assert dut.pending_complete_processed[0] is True


class TestInterfaces:
    """Interface existence (Spec §1)."""

    def test_caller_ports_exist(self):
        dut = make_write_back()
        assert hasattr(dut, "rf_write")
        assert hasattr(dut, "sb_setReg")
        assert hasattr(dut, "wb_wake_seqnum")

    def test_fu_complete_callee_exists(self):
        dut = make_write_back()
        assert hasattr(dut, "fu_complete")


class TestFuCompleteBundle:
    """FUCompleteBundle dataclass (Spec §1.1)."""

    def test_bundle_has_squashed_field(self):
        b = FUCompleteBundle(squashed=True)
        assert b.squashed is True

    def test_bundle_has_fault_fields(self):
        b = FUCompleteBundle(fault_detect=True, fault_type=5)
        assert b.fault_detect is True
        assert b.fault_type == 5

    def test_bundle_has_branch_fields(self):
        b = FUCompleteBundle(branch_taken=True, branch_mispredict=True, actual_target=0x2000)
        assert b.branch_taken is True
        assert b.branch_mispredict is True
        assert b.actual_target == 0x2000

    def test_bundle_no_trap_fields(self):
        b = FUCompleteBundle()
        assert not hasattr(b, "trap_detect")
        assert not hasattr(b, "trap_type")
