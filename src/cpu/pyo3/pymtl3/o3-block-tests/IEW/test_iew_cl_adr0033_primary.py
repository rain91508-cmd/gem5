"""ADR 0033 §10 Primary path: IEWCL rewiring tests (RED → GREEN).

Verifies that IEWCL has been rewired to use the Primary path (FU/LSQ own
sb_setReg, WriteBack exposes bypass_query) instead of the legacy
Alternative path (WriteBack owned sb_setReg).

ADR 0033 §10 (Primary path):
  - FU/LSQ fires sb_setReg at cycle N (Scoreboard ready at N).
  - WriteBack fires rf_write at cycle N+1 (PhysRegFile visible at N+2).
  - bypass_query CAM at WriteBack resolves the 1-cycle value-bypass hazard:
    ReadOperand queries WriteBack.bypass_query BEFORE reading PhysRegFile.
  - pymtl3 //= is 1-to-1, so Scoreboard exposes TWO CalleeIfcCL ports
    (wb_set_req + wb_set_req_from_lsq) both routing to the same internal
    _wb_set_req_method — mirrors IQ's fu_real_complete +
    fu_real_complete_from_lsq pattern. WriteBack exposes FIVE CalleeIfcCL
    ports (bypass_query_int/float/branch/vector/mem) all routing to the
    same _bypass_query_method — mirrors PhysRegFile's read_reg_* pattern.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_iew
from o3.interfaces.types import PhysRegId


# ---------------------------------------------------------------------------
# ADR 0033 §10 Primary path: sb_setReg wiring (FU/LSQ → Scoreboard)
# ---------------------------------------------------------------------------


class TestSbSetRegWiringADR0033Primary:
    """Verify sb_setReg is wired from FUPool and LSQ to Scoreboard.

    Legacy Alternative path had `s.write_back.sb_setReg //= s.scoreboard.wb_set_req`
    at IEW construct. Primary path replaces this with two separate //=
    connections from FU/LSQ to Scoreboard's two CalleeIfcCL ports.
    """

    def test_write_back_has_no_sb_setReg_caller(self):
        """Verify legacy WriteBack.sb_setReg CallerIfcCL is REMOVED."""
        dut = make_iew()
        assert not hasattr(dut.write_back, "sb_setReg"), (
            "WriteBackCL.sb_setReg CallerIfcCL must be REMOVED per "
            "ADR 0033 §10 (sb_setReg now owned by FU/LSQ)"
        )

    def test_fu_pool_sb_setReg_propagates_to_scoreboard(self):
        """FUPool.sb_setReg(phys_reg) must update Scoreboard.pending_wb_set.

        Drives FUPool.sb_setReg (CallerIfcCL side) with a known phys_reg
        and verifies Scoreboard.pending_wb_set captures it.
        """
        dut = make_iew()
        # Clear scoreboard pending_wb_set to a known empty state
        for slot in dut.scoreboard.pending_wb_set:
            slot.valid = False
        # Fire FUPool.sb_setReg (CallerIfcCL side)
        dut.fu_pool.sb_setReg(PhysRegId(flat_index=42))
        # Verify Scoreboard.pending_wb_set was updated
        hit = any(
            slot.valid and slot.phys_reg.flat_index == 42
            for slot in dut.scoreboard.pending_wb_set
        )
        assert hit, (
            "FUPool.sb_setReg must propagate to Scoreboard.pending_wb_set "
            "(ADR 0033 §10 Primary path: FU owns sb_setReg at cycle N)"
        )

    def test_lsq_sb_setReg_propagates_to_scoreboard(self):
        """LSQ.sb_setReg(phys_reg) must update Scoreboard.pending_wb_set.

        Drives LSQ.sb_setReg (CallerIfcCL side, aliased to LQCoreCL.sb_setReg)
        with a known phys_reg and verifies Scoreboard.pending_wb_set captures
        it via the secondary wb_set_req_from_lsq CalleeIfcCL port.
        """
        dut = make_iew()
        for slot in dut.scoreboard.pending_wb_set:
            slot.valid = False
        dut.lsq.sb_setReg(PhysRegId(flat_index=99))
        hit = any(
            slot.valid and slot.phys_reg.flat_index == 99
            for slot in dut.scoreboard.pending_wb_set
        )
        assert hit, (
            "LSQ.sb_setReg must propagate to Scoreboard.pending_wb_set "
            "(ADR 0033 §10 Primary path: LSQ owns sb_setReg for LDA at cycle N)"
        )

    def test_scoreboard_has_wb_set_req_from_lsq_port(self):
        """ScoreboardCL must expose wb_set_req_from_lsq CalleeIfcCL.

        Since pymtl3 //= is 1-to-1, two Callers (FUPool + LSQ) cannot
        share one Callee. Scoreboard exposes wb_set_req (for FUPool) and
        wb_set_req_from_lsq (for LSQ) — both route to the same internal
        _wb_set_req_method (mirrors IQ's fu_real_complete_from_lsq pattern).
        """
        dut = make_iew()
        assert hasattr(dut.scoreboard, "wb_set_req_from_lsq"), (
            "ScoreboardCL must expose wb_set_req_from_lsq CalleeIfcCL for "
            "LSQ.sb_setReg //= connection (pymtl3 //= is 1-to-1)"
        )


# ---------------------------------------------------------------------------
# ADR 0033 §10 Primary path: bypass_query wiring (ReadOperand → WriteBack)
# ---------------------------------------------------------------------------


class TestBypassQueryWiringADR0033Primary:
    """Verify bypass_query is wired from each ReadOperand cluster to WriteBack.

    pymtl3 //= is 1-to-1, so WriteBackCL exposes FIVE CalleeIfcCL ports
    (bypass_query_int/float/branch/vector/mem) all routing to the same
    internal _bypass_query_method — mirrors PhysRegFile's read_reg_*
    fan-out pattern.
    """

    def test_all_five_ro_bypass_query_wired_to_write_back(self):
        """Each ReadOperand cluster's bypass_query CallerIfcCL must be
        //= wired to WriteBack.bypass_query_<cluster> CalleeIfcCL.

        A dangling CallerIfcCL (no //= target) has method=None after
        elaboration. A wired CallerIfcCL has a non-None method that
        dispatches to the WriteBack CalleeIfcCL.
        """
        dut = make_iew()
        for ro_name in ("ro_int", "ro_float", "ro_branch",
                        "ro_vector", "ro_mem"):
            ro = getattr(dut, ro_name)
            assert hasattr(ro, "bypass_query"), (
                f"{ro_name}.bypass_query CallerIfcCL must exist "
                "(ADR 0033 §10 Primary path)"
            )
            # After //= wiring + sim_reset, a connected CallerIfcCL's
            # method should dispatch to the CalleeIfcCL's method.
            # An unwired CallerIfcCL raises on call.
            try:
                # Empty WriteBack.state_completion_buf → miss → (False, 0)
                result = ro.bypass_query(0)
                assert result == (False, 0), (
                    f"{ro_name}.bypass_query(0) on empty completion buf "
                    f"must return (False, 0); got {result}"
                )
            except Exception as e:
                raise AssertionError(
                    f"{ro_name}.bypass_query is not //= wired to "
                    f"WriteBack.bypass_query: {e}"
                )

    def test_bypass_query_returns_hit_when_completion_pending(self):
        """Verify bypass_query propagates to WriteBack's CAM.

        Injects a fake pending completion into WriteBack.state_completion_buf
        and verifies the query returns (True, value) through the //= wiring.
        """
        dut = make_iew()
        # Inject a fake pending completion at slot 0.
        # Need to look at WriteBackCL's state_completion_buf structure.
        buf = dut.write_back.state_completion_buf[0]
        buf.valid = True
        buf.squashed = False
        buf.dest_count = 1
        buf.wbinfo.dest_phys_reg = [123]
        buf.result_data = [type("R", (), {"data": 0xBEEF})()]
        # Query through ro_int.bypass_query
        hit, value = dut.ro_int.bypass_query(123)
        assert hit is True, (
            "ro_int.bypass_query(123) must hit on injected completion"
        )
        assert value == 0xBEEF, (
            f"ro_int.bypass_query(123) must return injected value 0xBEEF; "
            f"got {hex(value) if isinstance(value, int) else value}"
        )
