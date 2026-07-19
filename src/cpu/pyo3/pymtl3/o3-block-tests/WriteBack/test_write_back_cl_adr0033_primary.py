"""WriteBackCL ADR 0033 §10 Primary path tests.

Tests the migration from the "Alternative" path (WriteBack fires sb_setReg
at N+1) to the "Primary" path (FU/LSQ fires sb_setReg at N, WriteBack
exposes a value-bypass CAM to resolve the 1-cycle value-bypass hazard).

Per ADR 0033 §10 Primary path:
  - FU/LSQ fires sb_setReg(dest_phys_reg) at cycle N (completion cycle)
  - FU/LSQ fires fu_real_complete(cluster_id, iq_local_id) at cycle N
  - WriteBack does NOT fire sb_setReg (moved to FU/LSQ)
  - WriteBack exposes bypass_query(phys_reg_flat) -> (hit, value) CalleeIfcCL
    over its state_completion_buf (pending-write CAM)
  - ReadOperand queries bypass_query before reading PhysRegFile; if hit,
    uses the bypassed value instead of the (stale) PhysRegFile value

TDD: these tests were written BEFORE the implementation. They verify the
new contract (bypass_query exists and works, sb_setReg is NOT fired by
WriteBack).
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_write_back, capture_rf_write
from o3.interfaces.fu_complete_ifc import (
    FUCompleteBundle,
    FUDestResult,
    WBInfo,
)


# ---------------------------------------------------------------------------
# 1. bypass_query CalleeIfcCL existence (ADR 0033 §10 Primary path)
# ---------------------------------------------------------------------------

class TestBypassQueryInterface:
    """ADR 0033 §10: WriteBack exposes bypass_query CalleeIfcCL."""

    def test_bypass_query_port_exists(self):
        """bypass_query CalleeIfcCL must exist on WriteBackCL."""
        dut = make_write_back()
        assert hasattr(dut, "bypass_query"), \
            "ADR 0033 §10: bypass_query CalleeIfcCL must exist on WriteBack"

    def test_bypass_query_returns_miss_when_buf_empty(self):
        """Empty buffer → (hit=False, value=0)."""
        dut = make_write_back()
        hit, value = dut.bypass_query(42)
        assert hit is False, \
            f"Empty buf must miss; got hit={hit}"
        assert value == 0, \
            f"Miss value must be 0; got {value}"

    def test_bypass_query_returns_miss_for_unknown_phys_reg(self):
        """Buf has an entry for phys_reg=10, query for phys_reg=99 → miss."""
        dut = make_write_back()
        bundle = FUCompleteBundle(
            valid=True, seqnum=1, dest_count=1,
            wbinfo=WBInfo(dest_phys_reg=[10, 0]),
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=999)
        dut.fu_complete(bundle)
        dut.sim_tick()  # @update_ff applies pending → state
        hit, value = dut.bypass_query(99)
        assert hit is False
        assert value == 0

    def test_bypass_query_returns_hit_for_matching_phys_reg(self):
        """Buf has entry for phys_reg=10 with value=999 → query(10) hits."""
        dut = make_write_back()
        bundle = FUCompleteBundle(
            valid=True, seqnum=1, dest_count=1,
            wbinfo=WBInfo(dest_phys_reg=[10, 0]),
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=999)
        dut.fu_complete(bundle)
        dut.sim_tick()  # @update_ff applies pending → state
        hit, value = dut.bypass_query(10)
        assert hit is True, \
            f"phys_reg=10 is in buf; must hit; got hit={hit}"
        assert value == 999, \
            f"bypassed value must be 999; got {value}"

    def test_bypass_query_returns_hit_for_second_dest(self):
        """Multi-dest completion: bypass_query finds dest_phys_reg[1]."""
        dut = make_write_back()
        bundle = FUCompleteBundle(
            valid=True, seqnum=1, dest_count=2,
            wbinfo=WBInfo(dest_phys_reg=[5, 9]),
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=200)
        bundle.result_data[1] = FUDestResult(valid=True, data=300)
        dut.fu_complete(bundle)
        dut.sim_tick()
        # Query for the second dest
        hit, value = dut.bypass_query(9)
        assert hit is True
        assert value == 300

    def test_bypass_query_misses_for_squashed_completion(self):
        """Squashed completions don't write PhysRegFile → no bypass.

        ADR 0033 §10: squashed completions suppress sb_setReg + rf_write.
        The consumer reads the OLD PhysRegFile value (restored by
        setRegSquash at squash time). bypass_query must miss so the
        consumer falls through to PhysRegFile.
        """
        dut = make_write_back()
        bundle = FUCompleteBundle(
            valid=True, seqnum=1, squashed=True, dest_count=1,
            wbinfo=WBInfo(dest_phys_reg=[10, 0]),
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=999)
        dut.fu_complete(bundle)
        dut.sim_tick()
        hit, value = dut.bypass_query(10)
        assert hit is False, \
            "Squashed completions must NOT be bypassed"


# ---------------------------------------------------------------------------
# 2. sb_setReg removed from WriteBack (ADR 0033 §10 Primary path)
# ---------------------------------------------------------------------------

class TestSbSetRegRemovedFromWriteBack:
    """ADR 0033 §10: WriteBack does NOT fire sb_setReg (moved to FU/LSQ).

    On the Primary path, FU/LSQ fires sb_setReg directly at cycle N.
    WriteBack's role is narrowed to: rf_write, wb_rob_update, wb_fault,
    wb_csr_write. The sb_setReg CallerIfcCL is REMOVED from WriteBack.
    """

    def test_sb_setReg_caller_ifc_removed(self):
        """sb_setReg CallerIfcCL no longer exists on WriteBackCL."""
        dut = make_write_back()
        assert not hasattr(dut, "sb_setReg"), \
            "ADR 0033 §10: sb_setReg CallerIfcCL must be REMOVED from " \
            "WriteBack (moved to FU/LSQ on the Primary path)"

    def test_normal_completion_does_not_fire_sb_setReg(self):
        """Even if sb_setReg somehow exists, WriteBack.up_process must
        not call it. Verifies the firing is removed from the logic.

        This is a defensive test: the contract is that sb_setReg is
        removed entirely (test above). If a future refactor re-adds the
        CallerIfcCL for any reason, this test catches the firing.
        """
        dut = make_write_back()
        # If sb_setReg exists (regression), mock it to record calls.
        sb_calls = []
        if hasattr(dut, "sb_setReg"):
            dut.sb_setReg.method = lambda idx: sb_calls.append(idx)
        # Insert a normal (non-squashed) completion with 1 dest reg
        bundle = FUCompleteBundle(
            valid=True, seqnum=1, dest_count=1,
            wbinfo=WBInfo(dest_phys_reg=[10, 0]),
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=999)
        dut.fu_complete(bundle)
        dut.sim_tick()  # apply pending → state
        dut.sim_tick()  # up_process processes the completion
        assert len(sb_calls) == 0, \
            f"ADR 0033 §10: WriteBack must NOT fire sb_setReg; got {sb_calls}"
