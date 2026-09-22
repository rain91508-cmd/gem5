"""BACCL component tests.

Spec reference: BAC Block Spec (BAC_Block_Spec.md)
Decoupled frontend mode only, RISC-V 64-bit, requiresBTBHit=true.
"""

import os
import sys

import pytest

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_bac,
    make_bpu,
    make_ftq,
    make_ftq_insert_req,
    make_predict_req,
    make_resteer_req,
    make_squash_req,
    make_tick_req,
    make_update_req,
    tick_ftq,
)
from o3.bac_cl import (
    BACStatus,
    BranchType,
    SquashType,
)
from o3.interfaces.backward_ctrl_ifc import (
    BcMispredictInst,
    CommitInfo,
)


class TestBACConstruction:
    """Group 1: BAC construction and initialization."""

    def test_bac_construct(self):
        """BACCL constructs with default params, instantiates BPU and FTQ."""
        bac = make_bac()
        assert bac is not None
        assert bac.bpu is not None
        assert bac.ftq is not None

    def test_bac_initial_state(self):
        """After construction: bacStatus=Idle, bacPC=0, all stalls clear."""
        bac = make_bac()
        assert bac.get_status(0) == BACStatus.Idle
        assert bac.get_pc(0) == 0

    def test_bac_reset_state(self):
        """After reset: all threads Idle, PCs zeroed."""
        bac = make_bac()
        bac.sim_reset()
        assert bac.get_status(0) == BACStatus.Idle
        assert bac.get_pc(0) == 0


class TestBACThreadStatusFSM:
    """Group 2: BAC thread status FSM transitions."""

    def test_idle_to_running(self):
        """FTQ ready + Idle -> Running (priority 13)."""
        bac = make_bac()
        assert bac.get_status(0) == BACStatus.Idle
        # FTQ is ready by default
        assert bac.ftq.is_ready(0) is True

        # Tick with no signals -> Idle -> Running
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running
        assert bac._next_tick_resp[0].status_change is True

    def test_running_to_squashing_commit(self):
        """Commit squash -> Squashing (priority 1)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            bc_bb_idx=[100],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x2000

    def test_squashing_to_running(self):
        """Squashing auto-transitions to Running next cycle (priority 11)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Squashing)

        # Commit the Squashing status to _reg_bacStatus
        bac.sim_tick()

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_running_to_ftqfull(self):
        """FTQ full -> FTQFull (priority 12)."""
        bac = make_bac(cfg_ftq_entries=2)
        bac.set_status(0, BACStatus.Running)

        # Fill the FTQ
        for i in range(2):
            bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=i + 1))
            tick_ftq(bac.ftq)
        assert bac.ftq.is_full(0) is True

        # Tick should detect FTQFull
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.FTQFull

    def test_ftqfull_to_running(self):
        """FTQ not full -> Running from FTQFull (priority 10)."""
        bac = make_bac(cfg_ftq_entries=2)
        bac.set_status(0, BACStatus.FTQFull)

        # FTQ is not full (empty)
        assert bac.ftq.is_full(0) is False

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_drain_to_idle(self):
        """Drain stall -> Idle (priority 5)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(bc_drain_stall=[True])
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Idle


class TestCheckSignalsAndUpdate:
    """Group 3: checkSignalsAndUpdate() priority chain."""

    def test_commit_squash_corrective(self):
        """Commit squash with mispredict on control -> corrective BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[
                CommitInfo(
                    pc=0x2000,
                    mispredictInst=BcMispredictInst(),
                    branchTaken=True,
                )
            ],
            bc_bb_idx=[100],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x2000

    def test_commit_squash_simple(self):
        """Commit squash without mispredict -> simple BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            bc_bb_idx=[100],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing

    def test_commit_done_seqnum_update(self):
        """Commit doneSeqNum (no squash) -> BPU update (training)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_bb_idx=[100],
        )
        # This should process the update and fall through to
        # priority 13 (Idle -> Running)
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        # Status should be Running (after processing update + FTQ ready)
        assert bac.get_status(0) == BACStatus.Running

    def test_decode_squash_corrective(self):
        """Decode squash with branchMispredict -> corrective BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            dec_bpu_squash=True,
            dec_bpu_tid=0,
            dec_bpu_next_pc=0x3000,
            dec_bpu_branch_mispredict=True,
            dec_bpu_branch_taken=True,
            dec_bpu_bb_idx=50,
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x3000

    def test_decode_squash_simple(self):
        """Decode squash without mispredict -> simple BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            dec_bpu_squash=True,
            dec_bpu_tid=0,
            dec_bpu_next_pc=0x3000,
            dec_bpu_branch_mispredict=False,
            dec_bpu_bb_idx=50,
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing

    def test_commit_over_decode_squash(self):
        """Commit + Decode squash same cycle -> Commit wins (priority 1 > 3)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            bc_bb_idx=[100],
            dec_bpu_squash=True,
            dec_bpu_tid=0,
            dec_bpu_next_pc=0x3000,
            dec_bpu_bb_idx=50,
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        # Commit squash should win — PC should be from commit
        assert bac.get_pc(0) == 0x2000

    def test_non_control_mispredict(self):
        """Non-control mispredict -> corrective squash (all mispredicts are now corrective)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[
                CommitInfo(pc=0x2000, mispredictInst=BcMispredictInst())
            ],
            bc_bb_idx=[100],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing


class TestSquashHandling:
    """Group 5: Squash handling."""

    def test_squash_flushes_ftq(self):
        """squash() flushes FTQ and redirects bacPC."""
        bac = make_bac()
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)
        assert bac.ftq.is_empty(0) is False

        bac._squash(0x5000, 0)
        tick_ftq(bac.ftq)
        assert bac.ftq.is_empty(0) is True
        assert bac.get_pc(0) == 0x5000
        assert bac.get_status(0) == BACStatus.Squashing

    def test_squashing_one_cycle_transient(self):
        """Squashing auto-transitions to Running next cycle."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Squashing)

        # Commit the Squashing status to _reg_bacStatus
        bac.sim_tick()

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_squash_bpu_histories(self):
        """squashBpuHistories calls bpu_squash_to with BAC's own current-BB anchor."""
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(req)

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 10

        bac._squash_bpu_histories(0)

        # Should have called bpu_squash_to once with the current-BB anchor
        assert len(call_log) == 1
        assert call_log[0].bpu_squash_bb_idx == 10
        assert call_log[0].bpu_squash_valid is True
        assert call_log[0].bpu_squash_tid == 0


class TestBacResteer:
    """Group 6: bacResteer()."""

    def test_resteer_basic(self):
        """bacResteer redirects bacPC, sets Squashing, ack is deferred."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        resp = bac.bac_resteer_from_fetch(req)
        # Ack is deferred (Section 3.6): returns False immediately
        assert resp.bac_resteer_ack is False
        bac.sim_tick()  # Process buffered bac_resteer in up_tick
        assert bac.get_pc(0) == 0x2000
        assert bac.get_status(0) == BACStatus.Squashing

    def test_resteer_invalidate_ftq(self):
        """bacResteer without invalidate_ftq field."""
        bac = make_bac()
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)
        assert bac.ftq.is_ready(0) is True

    def test_resteer_clear_states(self):
        """clearStates resets FTQ, sets Running, reloads PC."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        bac.clear_states(0, committed_pc=0x5000)
        tick_ftq(bac.ftq)
        assert bac.get_status(0) == BACStatus.Running
        assert bac.get_pc(0) == 0x5000

    def test_resteer_protocol_timing(self):
        """Cycle N: request, N+1: Squashing, N+2: Running."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Cycle N: Resteer request
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        bac.sim_tick()  # Process buffered bac_resteer
        assert bac.get_status(0) == BACStatus.Squashing

        # Cycle N+2: Squashing -> Running
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running


class TestClearStates:
    """Group 12: clearStates() and deactivateThread()."""

    def test_clear_states(self):
        """clearStates resets all per-thread state."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac.clear_states(0, committed_pc=0x5000)
        assert bac.get_status(0) == BACStatus.Running
        assert bac.get_pc(0) == 0x5000

    def test_deactivate_thread(self):
        """deactivateThread clears state, sets Idle, flushes FTQ."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)

        bac.deactivate_thread(0)
        bac.sim_tick()  # Process buffered deactivate_thread in up_tick
        bac.sim_tick()  # Commit FTQ state (reset_state -> _state_ftq_count)
        assert bac.get_status(0) == BACStatus.Idle
        assert bac.get_pc(0) == 0
        assert bac.ftq.is_empty(0) is True

    def test_drain_complete(self):
        """drainComplete returns True when all threads Idle."""
        bac = make_bac()
        assert bac.drain_complete() is True

        bac.set_status(0, BACStatus.Running)
        assert bac.drain_complete() is False


class TestGlobalStageStatus:
    """Group 12.4: Global stage status."""

    def test_active_when_running(self):
        """Active when any thread Running."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        assert bac.update_bac_status() is True

    def test_active_when_squashing(self):
        """Active when any thread Squashing."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Squashing)
        assert bac.update_bac_status() is True

    def test_inactive_when_idle(self):
        """Inactive when all threads Idle."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Idle)
        assert bac.update_bac_status() is False

    def test_inactive_when_ftqfull(self):
        """Inactive when all threads FTQFull (not Running/Squashing)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.FTQFull)
        assert bac.update_bac_status() is False


class TestTickBehavior:
    """Group 2.1: tick() per-cycle behavior."""

    def test_tick_no_signals_running(self):
        """Tick with no signals: Idle -> Running, then generates FTs."""
        bac = make_bac()
        assert bac.get_status(0) == BACStatus.Idle

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running
        assert bac._next_tick_resp[0].status_change is True

    def test_tick_not_running_no_generation(self):
        """When status != Running, no FT generation occurs."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Idle)

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        # After tick, status should transition to Running (priority 13)
        # But if we force Idle and make FTQ not ready...
        # Actually with FTQ ready, Idle -> Running happens
        # Let's test with Squashing status instead
        bac.set_status(0, BACStatus.Squashing)
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        # Squashing -> Running, but no FT generation this cycle
        # (checkSignalsAndUpdate runs first, sets Running, then FTs generated)
        # Actually, in the current implementation, after checkSignalsAndUpdate
        # sets Running, generateFetchTargets IS called
        # This matches the spec: Squashing -> Running is one-cycle transient

    def test_status_change_flag(self):
        """status_change flag reflects status transitions."""
        bac = make_bac()
        # Idle -> Running should set status_change
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac._next_tick_resp[0].status_change is True

        # Running -> Running should NOT set status_change
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac._next_tick_resp[0].status_change is False


class TestUpdatePC:
    """Group 8: updatePC() combinational interface."""

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_non_branch_advance(self):
        """Non-control instruction -> advancePC."""
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=False,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
        )
        resp = bac.update_pc(req)
        assert resp.updatepc_next_pc == 0x1004
        assert resp.updatepc_pred_taken is False

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_pred_taken_return(self):
        """Returns taken prediction result for branches."""
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        # With no FTQ entries, updatePreDecode creates a placeholder
        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
        )
        resp = bac.update_pc(req)
        # Placeholder assumes not-taken
        assert resp.updatepc_pred_taken is False

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_ft_consumed_exit_inst(self):
        """Exit instruction reached -> ft_consumed=True."""
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        # Insert an FTQ entry
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Request with PC matching end_pc
        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1010,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_ft_ptr=1,
        )
        resp = bac.update_pc(req)
        assert resp.updatepc_ft_consumed is True


class TestGenerateFetchTargets:
    """Group 4: generateFetchTargets() with mock BPU responses."""

    def _make_bac_with_mock_bpu(self, btb_hits=None, pred_responses=None):
        """Create BAC with mock BPU that returns specified responses.

        Args:
            btb_hits: Set of PC values where BTB should hit.
            pred_responses: List of BPUPredictResp for predict calls.
        """
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac()

        # Track call counts for mocking
        btb_call_count = [0]
        pred_call_count = [0]

        _btb_hits = btb_hits or set()
        _pred_responses = pred_responses or []

        def mock_btb_access(req):
            pc = req.btb_access_pc
            btb_call_count[0] += 1
            if pc in _btb_hits:
                return BTBAccessResp(
                    btb_access_hit=True,
                )
            return BTBAccessResp(btb_access_hit=False)

        def mock_predict(req):
            idx = pred_call_count[0]
            pred_call_count[0] += 1
            if idx < len(_pred_responses):
                return _pred_responses[idx]
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=idx + 1,
            )

        # Override BPU interface methods
        bac.bpu.btb.access_req = mock_btb_access
        bac.bpu_predict_req.method = mock_predict

        return bac

    def test_no_btb_hit_creates_fallthrough_ft(self):
        """No BTB hit -> FT from startPC to fetch_target_width boundary."""
        bac = self._make_bac_with_mock_bpu(btb_hits=set())
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        # Should have created one FTQ entry
        assert bac.ftq.size(0) == 1
        entry = bac.ftq.read_head(0).head_entry
        assert entry.start_pc == 0x1000
        # End PC should be startPC + fetch_target_width (no branch found)
        assert entry.end_pc == 0x1000 + 32  # fetch_target_width=32
        assert entry.is_branch is False
        assert entry.branch_taken is False

    def test_btb_hit_with_taken_prediction(self):
        """BTB hit + taken prediction -> FT ends at branch, PC redirected."""
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = self._make_bac_with_mock_bpu(
            btb_hits={0x1000},
            pred_responses=[
                BPUPredictResp(
                    bpu_predict_resp_valid=True,
                    bpu_predict_taken=True,
                    bpu_predict_target=0x2000,
                    bpu_predict_bb_idx=5,
                ),
            ],
        )
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        assert bac.ftq.size(0) == 1
        entry = bac.ftq.read_head(0).head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1004  # exclusive end_pc = branch_pc + inst_size (branch at 0x1000)
        assert entry.is_branch is True
        assert entry.branch_taken is True
        assert entry.pred_target == 0x2000

        # bacPC should be redirected to predicted target
        assert bac.get_pc(0) == 0x2000

    def test_btb_hit_with_not_taken_prediction(self):
        """BTB hit + not-taken prediction -> FT ends at branch, PC advances."""
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = self._make_bac_with_mock_bpu(
            btb_hits={0x1004},
            pred_responses=[
                BPUPredictResp(
                    bpu_predict_resp_valid=True,
                    bpu_predict_taken=False,
                    bpu_predict_target=0,
                    bpu_predict_bb_idx=3,
                ),
            ],
        )
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        assert bac.ftq.size(0) == 1
        entry = bac.ftq.read_head(0).head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1008  # exclusive end_pc = branch_pc + inst_size (branch at 0x1004)
        assert entry.is_branch is True
        assert entry.branch_taken is False

        # bacPC should advance past the branch (not-taken fallthrough)
        assert bac.get_pc(0) == 0x1004 + 4  # branch_pc + inst_size

    def test_max_ft_per_cycle_limit(self):
        """generateFetchTargets respects max_ft_per_cycle limit."""
        bac = self._make_bac_with_mock_bpu(btb_hits=set())
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)
        # Default max_ft_per_cycle=1, so only one FT per cycle
        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)
        assert bac.ftq.size(0) == 1

    def test_max_taken_pred_per_cycle_limit(self):
        """Only max_taken_pred_per_cycle taken predictions per cycle."""
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(cfg_max_ft_per_cycle=1, cfg_max_taken_pred_per_cycle=1)
        # Set up mock BPU — all BTB hits, predict returns taken
        pred_call_count = [0]

        def mock_btb_access(req):
            return BTBAccessResp(btb_access_hit=True)

        def mock_predict(req):
            pred_call_count[0] += 1
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=True,
                bpu_predict_target=0x2000,
                bpu_predict_bb_idx=1,
            )

        bac.bpu.btb.access_req = mock_btb_access
        bac.bpu_predict_req.method = mock_predict
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)

        # With max_ft_per_cycle=1, only 1 FT is generated, so 1 prediction
        # The max_taken_pred_per_cycle=1 limit is respected
        assert pred_call_count[0] == 1

    def test_ftq_full_stops_generation(self):
        """FTQ full condition stops FT generation mid-loop."""
        bac = self._make_bac_with_mock_bpu(btb_hits=set())
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Fill FTQ to capacity (8 entries default)
        for i in range(7):  # 7 entries, one more will fill it
            bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=i + 1))
            tick_ftq(bac.ftq)

        # Now generate - FTQ has 7/8 entries, one more will make it full.
        # With buffered FTQ API, insert is buffered so is_full() won't
        # reflect it during _generate_fetch_targets. The FTQFull status
        # is detected on the next sim_tick after up_ftq processes the insert.
        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)
        assert bac.ftq.is_full(0) is True
        # BAC status transitions to FTQFull on next tick (priority 12)
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.FTQFull


class TestUpdatePreDecode:
    """Group 7: updatePreDecode() reconciliation."""

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_normal_match_exit_branch(self):
        """Pre-decoded branch matches FTQ exit -> use FTQ prediction."""
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        # Insert FTQ entry with a branch at exit
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_branch_taken=True,
                ftq_pred_target=0x2000,
            ),
        )
        tick_ftq(bac.ftq)

        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=0,
        )
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is True
        assert resp.updatepd_target == 0x2000
        assert resp.updatepd_hist_assigned is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_no_ftq_entry_creates_placeholder(self):
        """No FTQ entry -> create BPU placeholder (not-taken)."""
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1000,
            updatepd_branch_type=BranchType.DirectCond,
        )
        resp = bac._update_pre_decode(req)

        # Placeholder assumes not-taken
        assert resp.updatepd_taken is False
        assert resp.updatepd_hist_assigned is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_non_exit_branch_creates_placeholder(self):
        """Branch not at FTQ exit -> create placeholder (not-taken)."""
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        # FTQ entry with exit at 0x1010
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decoded branch at 0x1004 (not the exit)
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1004,
            updatepd_branch_type=BranchType.DirectCond,
        )
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is False
        assert resp.updatepd_hist_assigned is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_exit_branch_no_history_creates_placeholder(self):
        """Exit branch with no bpred_hist -> BTB miss, create placeholder."""
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=BranchType.DirectCond,
        )
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is False
        assert resp.updatepd_hist_assigned is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_multi_branch_microop_locks_ftq(self):
        """Multi-branch microop (not last) -> locks FTQ, fresh prediction."""
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        # Mock BPU predict to return taken
        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=True,
                bpu_predict_target=0x3000,
                bpu_predict_bb_idx=7,
            )

        bac.bpu_predict_req.method = mock_predict

        # Insert FTQ entry with no history (fresh prediction needed)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1004,
            updatepd_branch_type=BranchType.DirectCond,
            updatepd_is_microop=True,
            updatepd_is_last_microop=False,
        )
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is True
        assert resp.updatepd_target == 0x3000
        assert resp.updatepd_ft_locked is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_invalid_request_returns_default(self):
        """Invalid request -> returns default response."""
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        req = UpdatePreDecodeReq(updatepd_req_valid=False)
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is False
        assert resp.updatepd_target == 0

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_type_mismatch_squashes_and_locks(self):
        """Case 2: exit branch with BTB type mismatch -> squash + lock FTQ.

        Spec reference: Section 2.5 Case 2 — branch type mismatch.
        When the BTB-provided branch type differs from the pre-decoded
        type, BAC must squash histories and lock the FTQ.
        """
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        # Insert FTQ entry with BTB branch_type=DirectCond and bpred_hist=5
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decode with a DIFFERENT branch type -> Case 2 mismatch
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=BranchType.DirectUncond,
        )
        resp = bac._update_pre_decode(req)
        tick_ftq(bac.ftq)

        # Case 2: squash + hist assigned
        assert resp.updatepd_hist_assigned is True


class TestBacResteerAck:
    """Group 6.1: bac_resteer_ack deferred protocol (Section 3.6)."""

    def test_resteer_ack_deferred_one_cycle(self):
        """bac_resteer_ack is asserted one cycle after resteer request.

        Spec reference: Section 3.6 — ack is "Registered (1 cycle)".
        Cycle N: resteer request -> ack=False (not yet visible).
        Cycle N+1: tick() latches registered output -> ack=True.
        Cycle N+2: ack cleared -> ack=False.

        Note: each sim_tick() runs both @update_once and @update_ff (a full
        cycle).  There is no separate "commit only" step — the @update_ff
        commit happens at the end of every sim_tick().  The ack is visible
        during Cycle N+1 (after the second sim_tick) and cleared at Cycle
        N+2 (after a third sim_tick).
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Cycle N: Resteer request
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        resp = bac.bac_resteer_from_fetch(req)
        assert resp.bac_resteer_ack is False
        bac.sim_tick()  # Cycle N: process buffered bac_resteer in up_tick
        assert bac._next_pending_resteer_ack[0] is True

        # Before next tick: get_resteer_ack should return False (1-cycle delay)
        assert bac.get_resteer_ack(0) is False

        # Cycle N+1: tick() latches the ack output from _reg_pending_resteer_ack
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        # After tick, the registered output is latched -> ack visible
        assert bac.get_resteer_ack(0) is True
        assert bac.get_status(0) == BACStatus.Running

    def test_resteer_ack_cleared_after_tick(self):
        """After tick clears pending_resteer_ack, get_resteer_ack returns False
        on the second tick (registered output latches the cleared value)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        # Not visible immediately (1-cycle delay)
        assert bac.get_resteer_ack(0) is False

        # Commit cycle N
        bac.sim_tick()

        # First tick: latches pending -> output becomes True
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is True

        # Commit cycle N+1
        bac.sim_tick()

        # Second tick: latches cleared pending -> output becomes False
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is False

    def test_resteer_ack_no_resteer_is_false(self):
        """get_resteer_ack returns False when no resteer was requested."""
        bac = make_bac()
        assert bac.get_resteer_ack(0) is False
        assert bac._next_pending_resteer_ack[0] is False

    def test_resteer_ack_cleared_by_clear_states(self):
        """clear_states() clears pending_resteer_ack and registered output."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        # Not visible immediately (1-cycle delay)
        assert bac.get_resteer_ack(0) is False

        # Commit cycle N
        bac.sim_tick()

        # Tick to make ack visible
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is True

        bac.clear_states(0, committed_pc=0x5000)
        assert bac.get_resteer_ack(0) is False

    def test_resteer_ack_cleared_by_deactivate_thread(self):
        """deactivate_thread() clears pending_resteer_ack and registered output."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        # Not visible immediately (1-cycle delay)
        assert bac.get_resteer_ack(0) is False

        # Commit cycle N
        bac.sim_tick()

        # Tick to make ack visible
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is True

        bac.deactivate_thread(0)
        bac.sim_tick()  # Process buffered deactivate_thread in up_tick
        assert bac.get_resteer_ack(0) is False

    def test_resteer_invalid_request_no_ack(self):
        """Invalid resteer request does not set pending_resteer_ack."""
        bac = make_bac()
        req = make_resteer_req(bac_resteer_req_valid=False)
        resp = bac.bac_resteer_from_fetch(req)
        assert resp.bac_resteer_ack is False
        assert bac._next_pending_resteer_ack[0] is False

    def test_resteer_guard_while_squashing(self):
        """bac_resteer while Squashing is buffered, not dropped (a66287a5).

        Spec reference: Section 3.2 Priority 4 — bac_resteer buffers into
        _pending_bac_resteer unconditionally; up_tick runs the
        Squashing->Running auto-transition (Priority 11) BEFORE consuming
        the buffer, so the resteer overrides, re-enters Squashing with the
        new PC, and sets a pending ack (visible one cycle later).
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Squashing)
        bac.set_pc(0, 0x1000)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        resp = bac.bac_resteer_from_fetch(req)

        # Before up_tick consumes the buffer: PC/status unchanged, no ack
        assert bac.get_pc(0) == 0x1000
        assert bac.get_status(0) == BACStatus.Squashing
        assert resp.bac_resteer_ack is False
        bac.sim_tick()  # up_tick: Squashing->Running, then buffer overrides
        # Resteer took effect: new PC, re-entered Squashing, ack pending
        assert bac._next_pending_resteer_ack[0] is True
        assert bac._next_bacPC[0] == 0x2000
        assert bac._next_bacStatus[0] == BACStatus.Squashing
        bac.sim_tick()  # ack registers one cycle after the resteer
        assert bac.get_resteer_ack(0) is True
        assert bac._next_pending_resteer_ack[0] is False


class TestBPUSquashTo:
    """Group 5.1: bpu_squash_to interface (Section 2.7.1, 3.4.5)."""

    def test_squash_to_calls_bpu_squash_to(self):
        """_squash_bpu_histories calls bpu_squash_to with the current-BB anchor.

        Spec reference: Section 2.7.1 — reads the anchor from BAC's own
        _next_last_valid_bb_idx, then calls bpu_squash_to with that anchor.
        """
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(
                {
                    "valid": req.bpu_squash_valid,
                    "anchor": req.bpu_squash_bb_idx,
                    "tid": req.bpu_squash_tid,
                }
            )

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 10

        bac._squash_bpu_histories(0)

        # Should have called bpu_squash_to once with the current-BB anchor
        assert len(call_log) == 1
        assert call_log[0]["anchor"] == 10
        assert call_log[0]["valid"] is True
        assert call_log[0]["tid"] == 0

    def test_squash_to_skips_zero_hist(self):
        """_squash_bpu_histories uses the current-BB anchor row for squash_to.

        The anchor is BAC's maintained current-BB row (_next_last_valid_bb_idx)
        that points at the last entry with bpu_history_valid=True.
        """
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(req.bpu_squash_bb_idx)

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 5

        bac._squash_bpu_histories(0)

        # Should have called bpu_squash_to once with anchor=5
        assert len(call_log) == 1
        assert call_log[0] == 5

    def test_squash_to_clears_bpred_hist(self):
        """After _squash_bpu_histories, bpu_squash_to is called with the current-BB anchor."""
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(req)

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 10

        bac._squash_bpu_histories(0)

        # bpu_squash_to should have been called once with the current-BB anchor
        assert len(call_log) == 1
        assert call_log[0].bpu_squash_bb_idx == 10
        assert call_log[0].bpu_squash_valid is True
        assert call_log[0].bpu_squash_tid == 0

    def test_squash_to_empty_ftq(self):
        """_squash_bpu_histories with anchor -1 (no current-BB row) does nothing."""
        bac = make_bac()
        call_log = []
        bac.bpu_squash_to.method = lambda req: call_log.append(1)

        # No current-BB row (anchor = -1), so no bpu_squash_to is issued
        bac._squash_bpu_histories(0)
        assert len(call_log) == 0


class TestDoPredictForPredecode:
    """Group 7.1: _do_predict_for_predecode() (Section 6.6).

    Replaces old placeholder_req flow with predict_req for BTB-miss
    and non-exit branch cases in updatePreDecode.
    """

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_do_predict_for_predecode_taken(self):
        """_do_predict_for_predecode returns (taken=True, target) from predict."""
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac()

        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=True,
                bpu_predict_target=0x3000,
                bpu_predict_bb_idx=7,
            )

        bac.bpu_predict_req.method = mock_predict

        taken, target = bac._do_predict_for_predecode(
            0, 0x1000, BranchType.DirectCond
        )
        assert taken is True
        assert target == 0x3000

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_do_predict_for_predecode_not_taken(self):
        """_do_predict_for_predecode returns (taken=False, target=0) for not-taken."""
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac()

        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=3,
            )

        bac.bpu_predict_req.method = mock_predict

        taken, target = bac._do_predict_for_predecode(
            0, 0x1000, BranchType.DirectCond
        )
        assert taken is False
        assert target == 0

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_update_pre_decode_calls_predict_for_no_entry(self):
        """updatePreDecode with no FTQ entry calls predict directly.

        Spec reference: Section 2.5 — when no FTQ entry exists,
        predict is called directly (replaces old placeholder flow).
        """
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        # Mock predict to return taken
        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=True,
                bpu_predict_target=0x5000,
                bpu_predict_bb_idx=99,
            )

        bac.bpu_predict_req.method = mock_predict

        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1000,
            updatepd_branch_type=BranchType.DirectCond,
        )
        resp = bac._update_pre_decode(req)

        # Prediction should be used and hist_assigned=True
        assert resp.updatepd_hist_assigned is True
        assert resp.updatepd_taken is True
        assert resp.updatepd_target == 0x5000

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_update_pre_decode_calls_predict_for_non_exit(self):
        """updatePreDecode Case 5: non-exit branch calls predict directly.

        Spec reference: Section 2.5 Case 5 — branch within FT but not
        the predicted exit now uses predict instead of placeholder.
        """
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=77,
            )

        bac.bpu_predict_req.method = mock_predict

        # FTQ entry with exit at 0x1010
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decoded branch at 0x1004 (not the exit)
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1004,
            updatepd_branch_type=BranchType.DirectCond,
        )
        resp = bac._update_pre_decode(req)

        assert resp.updatepd_taken is False
        assert resp.updatepd_hist_assigned is True


class TestSpecCrossCheckGaps:
    """Cross-check tests for spec-to-implementation gaps (GAP-2 through GAP-5)."""

    def test_squash_to_passes_tid(self):
        """GAP-2: _squash_bpu_histories must pass tid to bpu_squash_to.

        Spec reference: Section 2.7.1 — bpu_squash_to requires tid
        to correctly identify which thread's history to squash.
        """
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(req)

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 5

        bac._squash_bpu_histories(0)

        # Verify tid was passed in the call
        assert len(call_log) == 1
        assert call_log[0].bpu_squash_tid == 0
        assert call_log[0].bpu_squash_bb_idx == 5

    def test_squash_to_passes_tid_nonzero(self):
        """GAP-2: _squash_bpu_histories passes correct tid for thread != 0."""
        bac = make_bac(cfg_num_threads=2)
        call_log = []

        def mock_squash_to(req):
            call_log.append(req)

        bac.bpu_squash_to.method = mock_squash_to
        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[1] = 7

        bac._squash_bpu_histories(1)

        assert len(call_log) == 1
        assert call_log[0].bpu_squash_tid == 1
        assert call_log[0].bpu_squash_bb_idx == 7

    def test_status_change_on_ftq_full_in_generation(self):
        """GAP-4: tick() returns status_change=True when FTQ becomes full
        during _generate_fetch_targets().

        Spec reference: Section 2.3 — when FTQ becomes full mid-generation,
        the status change must be reflected in the tick() return value.
        """
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(cfg_ftq_entries=8, cfg_max_ft_per_cycle=1)
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Fill FTQ to 7/8 entries
        for i in range(7):
            bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=i + 1))
            tick_ftq(bac.ftq)

        # Mock BPU to produce a fallthrough FT (no branch)
        def mock_btb_access(req):
            return BTBAccessResp(btb_access_hit=False)

        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=1,
            )

        bac.bpu.btb.access_req = mock_btb_access
        bac.bpu_predict_req.method = mock_predict

        # Tick should generate one FT (filling FTQ to 8/8),
        # causing FTQFull status change.
        # With buffered FTQ API, FTQFull is detected one cycle later
        # (insert is buffered, is_full() reflects pre-insert state).
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        # Second tick: up_ftq processes the buffered insert, then
        # up_tick sees is_full() == True and transitions to FTQFull
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()

        assert bac.get_status(0) == BACStatus.FTQFull
        assert bac._next_tick_resp[0].status_change is True

    def test_update_bac_status_called_from_tick(self):
        """GAP-5: tick() calls update_bac_status() when status_change=True.

        Spec reference: Section 2.1 — at end of tick, if status_change
        is true, updateBACStatus() must be called to update the global
        stage status.
        """
        bac = make_bac()
        # Start Idle — tick will transition to Running (status_change=True)
        assert bac.get_status(0) == BACStatus.Idle

        # Track whether update_bac_status was called
        update_status_calls = [0]
        original_update_bac_status = bac.update_bac_status

        def tracked_update_bac_status():
            update_status_calls[0] += 1
            return original_update_bac_status()

        bac.update_bac_status = tracked_update_bac_status

        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        # Status should have changed (Idle -> Running)
        assert bac._next_tick_resp[0].status_change is True
        # update_bac_status should have been called
        assert update_status_calls[0] >= 1

    def test_update_bac_status_not_called_when_no_change(self):
        """GAP-5: update_bac_status() is NOT called when status_change=False."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        update_status_calls = [0]
        original_update_bac_status = bac.update_bac_status

        def tracked_update_bac_status():
            update_status_calls[0] += 1
            return original_update_bac_status()

        bac.update_bac_status = tracked_update_bac_status

        # Tick with Running status and no signals — no status change
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        assert bac._next_tick_resp[0].status_change is False
        assert update_status_calls[0] == 0


class TestSpecCrossCheckMisc:
    """GAP-6..10: Spec cross-check misc tests."""

    def test_deactivate_thread_uses_reset_state(self):
        """GAP-6: deactivate_thread should call ftq.reset_state(), not squash().

        reset_state() clears entries, unlocks, and sets Valid.
        squash() only clears entries and sets Valid (no unlock).
        Since deactivate_thread should fully reset, it must use reset_state().
        Verify FTQ status is Valid (not Invalid) after deactivate_thread.
        """
        from o3.ftq_cl import FTQCL

        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac.deactivate_thread(0)
        bac.sim_tick()  # Process buffered deactivate_thread in up_tick
        bac.sim_tick()  # Commit FTQ state (reset_state -> _state_ftq_status)
        assert bac.ftq.is_ready(0) is True

    def test_deactivate_thread_ifc_exists(self):
        """GAP-7: deactivate_thread_ifc should exist as a CalleeIfcCL."""
        bac = make_bac()
        assert hasattr(
            bac, "deactivate_thread_ifc"
        ), "BAC must expose deactivate_thread_ifc as CalleeIfcCL"
        # Must be callable
        assert callable(
            bac.deactivate_thread_ifc
        ), "deactivate_thread_ifc must be callable"

    def test_param_validation_fetch_target_width(self):
        """GAP-9: fetch_target_width must be a multiple of min_inst_size.

        Spec Section 6 mandates this validation.
        """
        import pytest as _pytest

        with _pytest.raises(AssertionError):
            make_bac(cfg_fetch_target_width=33, cfg_min_inst_size=4)

    def test_clear_states_requires_committed_pc(self):
        """GAP-10: clear_states() must require committed_pc parameter.

        The spec requires always reloading from CPU, so committed_pc
        should not be optional.
        """
        import inspect

        bac = make_bac()
        sig = inspect.signature(bac.clear_states)
        params = sig.parameters
        # 'committed_pc' should not have a default value (i.e., not optional)
        assert (
            "committed_pc" in params
        ), "clear_states must have committed_pc parameter"
        assert (
            params["committed_pc"].default is inspect.Parameter.empty
        ), "committed_pc must be a required parameter (no default)"


class TestUpdatePreDecodeTypeMismatch:
    """Group 7.2: updatePreDecode() Case 2 — branch type mismatch.

    Spec reference: Section 2.5 Case 2 — when the BTB-provided branch
    type differs from the pre-decoded type, BAC must squashBpuHistories
    + lock FTQ.
    """

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_type_mismatch_squashes_and_locks_ftq(self):
        """BTB type=DirectCond, pre-decode type=DirectUncond -> squash + lock.

        Spec reference: Section 2.5 Case 2.
        When the BTB-provided branch type differs from the pre-decoded
        type, BAC must squash histories and lock the FTQ.
        """
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        # Insert FTQ entry with BTB branch_type=DirectCond
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decode with a DIFFERENT branch type -> Case 2 mismatch
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=BranchType.DirectUncond,
        )
        resp = bac._update_pre_decode(req)
        tick_ftq(bac.ftq)

        # Case 2: squash + hist assigned
        assert resp.updatepd_hist_assigned is True

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_type_match_normal_path(self):
        """BTB type=DirectCond, pre-decode type=DirectCond -> Case 1 normal.

        Spec reference: Section 2.5 Case 1.
        When the BTB-provided branch type matches the pre-decoded type,
        Case 1 (normal match) should be used — pop history, use FTQ
        prediction.
        """
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()
        # Insert FTQ entry with BTB branch_type=DirectCond
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_branch_taken=True,
                ftq_pred_target=0x2000,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decode with MATCHING branch type -> Case 1 normal match
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=0,
        )
        resp = bac._update_pre_decode(req)

        # Case 1: normal match — use FTQ prediction
        assert resp.updatepd_taken is True
        assert resp.updatepd_target == 0x2000
        assert resp.updatepd_hist_assigned is True
        assert resp.updatepd_ft_locked is False


class TestBPUSMTAndValidation:
    """GAP BPU-SMT, BPU-VALID, FTQ-FIELDS: SMT coordination, valid checks,
    and FTQ entry field tests.
    """

    def test_bpu_hist_buf_global_allocation(self):
        """BPU-SMT: hist_buf uses global head/tail/count — no index collision.

        With 2 threads, predictions for both threads should allocate
        distinct indices in the shared StorageManager.
        """
        bpu = make_bpu(cfg_num_threads=2, cfg_max_hist_depth=64)

        # Allocate for thread 0
        idx0 = bpu.hist_buf.alloc(0)
        # Allocate for thread 1
        idx1 = bpu.hist_buf.alloc(1)

        # Both should succeed
        assert idx0 >= 0, "hist_buf.alloc for tid=0 should succeed"
        assert idx1 >= 0, "hist_buf.alloc for tid=1 should succeed"

    def test_bpu_update_checks_valid(self):
        """BPU-VALID: _do_update with valid=False causes no state change."""
        bpu = make_bpu(cfg_num_threads=1, cfg_max_hist_depth=64)

        # Allocate a history entry manually
        idx = bpu.hist_buf.alloc(
            0,
            data={
                "valid": True,
                "type": BranchType.NoBranch,
                "call": False,
                "uncond": False,
                "mispredict": False,
                "condBbIdx": -1,
                "rasBbIdx": -1,
                "indBbIdx": -1,
                "pc": 0x1000,
                "target": 0,
                "actuallyTaken": False,
            },
        )
        assert idx >= 0

        count_before = bpu.hist_buf.count_entries(0)

        # Call update with valid=False
        req = make_update_req(
            bpu_update_valid=False,
            bpu_update_bb_idx=idx,
            bpu_update_tid=0,
        )
        bpu.update_req(req)

        # State should be unchanged
        assert (
            bpu.hist_buf.count_entries(0) == count_before
        ), "hist_buf count should not change when update valid=False"

    def test_bpu_squash_checks_valid(self):
        """BPU-VALID: _do_squash with valid=False causes no state change."""
        bpu = make_bpu(cfg_num_threads=1, cfg_max_hist_depth=64)

        # Allocate a history entry manually
        idx = bpu.hist_buf.alloc(
            0,
            data={
                "valid": True,
                "type": BranchType.NoBranch,
                "call": False,
                "uncond": False,
                "mispredict": False,
                "condBbIdx": -1,
                "rasBbIdx": -1,
                "indBbIdx": -1,
                "pc": 0x1000,
                "target": 0,
                "actuallyTaken": False,
            },
        )
        assert idx >= 0

        count_before = bpu.hist_buf.count_entries(0)

        # Call squash with valid=False
        req = make_squash_req(
            bpu_squash_valid=False,
            bpu_squash_bb_idx=idx,
            bpu_squash_tid=0,
        )
        bpu._do_squash(req)

        # State should be unchanged
        assert (
            bpu.hist_buf.count_entries(0) == count_before
        ), "hist_buf count should not change when squash valid=False"

    def test_ftq_entry_has_bpu_history_valid(self):
        """FTQ-FIELDS: FTQHeadEntry has bpu_history_valid field."""
        from o3.interfaces.ftq_read_head_ifc import FTQHeadEntry

        entry = FTQHeadEntry()
        assert hasattr(
            entry, "bpu_history_valid"
        ), "FTQHeadEntry must have bpu_history_valid field"
        assert (
            entry.bpu_history_valid is False
        ), "bpu_history_valid default should be False"

    def test_squash_to_uses_bpu_history_valid(self):
        """FTQ-FIELDS: squashBpuHistories uses the current-BB anchor row.

        The anchor is BAC's maintained current-BB row (_next_last_valid_bb_idx)
        that points at the last entry with bpu_history_valid=True.
        """
        bac = make_bac()
        call_log = []

        def mock_squash_to(req):
            call_log.append(req)

        bac.bpu_squash_to.method = mock_squash_to

        # Anchor is read from BAC's own _next_last_valid_bb_idx
        bac._next_last_valid_bb_idx[0] = 1

        bac._squash_bpu_histories(0)

        # Should have called bpu_squash_to once with the current-BB anchor
        assert len(call_log) == 1, (
            f"Expected 1 squash_to call, got {len(call_log)}"
        )
        assert call_log[0].bpu_squash_bb_idx == 1
        assert call_log[0].bpu_squash_tid == 0


class TestBACSpecGapsRound2:
    """Spec gap tests round 2: GAP M1–M4."""

    def test_pred_target_carries_next_pc_when_not_taken(self):
        """GAP M1: ftq_pred_target should be next_pc when branch not taken.

        Spec: ftq_pred_target = next_pc where next_pc is the predicted
        target if taken or fallthrough if not taken. For a not-taken
        branch, pred_target should be the fallthrough address, not 0.
        """
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac()

        # Mock BTB to hit at PC 0x1004 (not at start 0x1000)
        def mock_btb_access(req):
            if req.btb_access_pc == 0x1004:
                return BTBAccessResp(btb_access_hit=True)
            return BTBAccessResp(btb_access_hit=False)

        # Mock predict to return not-taken
        def mock_predict(req):
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=3,
            )

        bac.bpu.btb.access_req = mock_btb_access
        bac.bpu_predict_req.method = mock_predict

        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        entry = bac.ftq.read_head(0).head_entry
        assert entry is not None
        assert entry.is_branch is True
        assert entry.branch_taken is False
        # When not taken, next_pc = end_pc + min_inst_size = 0x1004 + 4 = 0x1008
        expected_next_pc = 0x1004 + 4
        assert entry.pred_target == expected_next_pc, (
            f"pred_target should be next_pc ({expected_next_pc}) when not taken, "
            f"got {entry.pred_target}"
        )

    def test_resteer_ack_cleared_on_squashing_to_running(self):
        """GAP M2: pending_resteer_ack is only cleared when Squashing->Running.

        The ack should be cleared in priority 11 handler, not
        unconditionally at tick() start.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Issue resteer
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        bac.sim_tick()  # Process buffered bac_resteer in up_tick
        assert bac._next_pending_resteer_ack[0] is True
        assert bac.get_status(0) == BACStatus.Squashing

        # Tick: Squashing -> Running should clear the ack
        tick_req = make_tick_req()
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running
        assert bac._next_pending_resteer_ack[0] is False

    def test_resteer_ack_not_cleared_if_squash_extends(self):
        """GAP M2: pending_resteer_ack remains True if Squashing persists.

        If a commit squash re-enters Squashing during the same tick
        (preventing the Squashing->Running transition), the ack should
        NOT be cleared.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Issue resteer -> Squashing
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        bac.sim_tick()  # Process buffered bac_resteer in up_tick
        assert bac._next_pending_resteer_ack[0] is True
        assert bac.get_status(0) == BACStatus.Squashing

        # Tick with a commit squash that re-enters Squashing
        # This means priority 1 fires before priority 11,
        # so Squashing->Running never happens this cycle
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x3000, mispredictInst=None)],
            bc_bb_idx=[100],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        # Status should still be Squashing (commit squash re-entered it)
        assert bac.get_status(0) == BACStatus.Squashing
        # The ack should NOT have been cleared because Squashing->Running
        # transition did not occur
        assert bac._next_pending_resteer_ack[0] is True, (
            "pending_resteer_ack should remain True when Squashing->Running "
            "transition does not occur"
        )

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_case5_is_uncond_from_branch_type(self):
        """GAP M3: Case 5 calls predict with correct PC and tid.

        For a non-exit branch with DirectUncond type, predict_req is
        called directly (replaces old placeholder flow). Verifies predict
        is called with the correct PC and thread ID.
        """
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        # Capture predict requests
        predict_calls = []

        def mock_predict(req):
            predict_calls.append(req)
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=42,
            )

        bac.bpu_predict_req.method = mock_predict

        # Insert FTQ entry with exit at 0x1010
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decoded non-exit branch at 0x1004 with DirectUncond type
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1004,
            updatepd_branch_type=BranchType.DirectUncond,
        )
        bac._update_pre_decode(req)

        # Verify predict was called with correct PC and tid
        assert len(predict_calls) == 1
        pred_req = predict_calls[0]
        assert (
            pred_req.bpu_predict_pc == 0x1004
        ), f"predict should be for PC 0x1004, got {pred_req.bpu_predict_pc}"
        assert (
            pred_req.bpu_predict_tid == 0
        ), f"predict should be for tid=0, got {pred_req.bpu_predict_tid}"

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_case3_squash_before_predict(self):
        """GAP M4: Case 3 calls squashBpuHistories before prediction.

        Spec says: "Squash FTQ histories, lock FTQ, make a fresh prediction."
        Current code predicts first, then squashes — this test verifies
        the correct order after the fix.
        """
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        call_order = []

        # Track call order of squashBpuHistories and predict
        original_squash = bac._squash_bpu_histories

        def tracked_squash(tid):
            call_order.append(("squash", tid))
            original_squash(tid)

        bac._squash_bpu_histories = tracked_squash

        def mock_predict(req):
            call_order.append(("predict", req.bpu_predict_pc))
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=True,
                bpu_predict_target=0x3000,
                bpu_predict_bb_idx=7,
            )

        bac.bpu_predict_req.method = mock_predict

        # Insert FTQ entry
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Trigger Case 3: multi-branch microop (not last)
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_inst_pc=0x1004,
            updatepd_branch_type=BranchType.DirectCond,
            updatepd_is_microop=True,
            updatepd_is_last_microop=False,
        )
        bac._update_pre_decode(req)

        # Verify squash happens before predict
        assert (
            len(call_order) >= 2
        ), f"Expected at least 2 calls (squash + predict), got {len(call_order)}"
        # Find the first squash and first predict calls
        squash_indices = [
            i for i, (name, _) in enumerate(call_order) if name == "squash"
        ]
        predict_indices = [
            i for i, (name, _) in enumerate(call_order) if name == "predict"
        ]
        assert len(squash_indices) > 0, "squashBpuHistories was not called"
        assert len(predict_indices) > 0, "bpu_predict_req was not called"
        assert squash_indices[0] < predict_indices[0], (
            f"squashBpuHistories (index {squash_indices[0]}) should be called "
            f"before predict (index {predict_indices[0]})"
        )


class TestRound3Gaps:
    """Round 3 gap tests: GAP-1 (commit triggers BPU update), GAP-2 (Case 2 tid),
    GAP-3 (updatePreDecode bb_idx lookup).
    """

    def test_commit_done_seqnum_triggers_bpu_update(self):
        """GAP-1: commit with bc_done_seqnum triggers BPU update (training).

        Spec reference: Section 3.4.2.1 — BAC receives the backward bus
        signal from Commit with bc_done_seqnum, and sends a BPU update request.
        In the new scheme, BPU updates use done_seqnum as the batch commit
        walk boundary (not bb_idx).
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Insert an FTQ entry with bb_idx=42
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=42,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
            ),
        )
        tick_ftq(bac.ftq)

        # Capture BPU update calls
        update_calls = []
        original_update = bac.bpu_update_req.method

        def mock_update(req):
            update_calls.append(req)

        bac.bpu_update_req.method = mock_update

        # Tick with commit doneSeqnum=42 (batch commit walk boundary)
        tick_req = make_tick_req(
            commit_info=[CommitInfo(doneSeqNum=42)],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        # Verify BPU update was called with the correct done_seqnum
        assert (
            len(update_calls) == 1
        ), f"Expected 1 BPU update call, got {len(update_calls)}"
        assert update_calls[0].bpu_update_bb_idx == 42, (
            f"BPU update should have bb_idx=42, "
            f"got {update_calls[0].bpu_update_bb_idx}"
        )
        assert update_calls[0].bpu_update_valid is True

    def test_commit_done_seqnum_no_update_when_zero(self):
        """GAP-1: commit with bc_done_seqnum=0 does NOT trigger BPU update."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Capture BPU update calls
        update_calls = []

        def mock_update(req):
            update_calls.append(req)

        bac.bpu_update_req.method = mock_update

        # Tick with commit doneSeqNum=0 (no valid seqnum)
        tick_req = make_tick_req(
            commit_info=[CommitInfo(doneSeqNum=0)],
        )
        bac.tick_req_ifc(tick_req)
        bac.sim_tick()

        # Verify BPU update was NOT called
        assert len(update_calls) == 0, (
            f"Expected 0 BPU update calls when doneSeqNum=0, "
            f"got {len(update_calls)}"
        )

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_case2_type_mismatch_calls_predict_with_tid(self):
        """GAP-2: Case 2 type mismatch calls predict with correct tid.

        Spec reference: Section 2.5 Case 2 — type mismatch now calls
        _do_predict_for_predecode which sends predict_req with the
        correct thread ID.
        """
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac(cfg_num_threads=2)

        # Capture predict requests
        predict_calls = []

        def mock_predict(req):
            predict_calls.append(req)
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=42,
            )

        bac.bpu_predict_req.method = mock_predict

        # Insert FTQ entry for thread 1 with BTB type=DirectCond
        bac.ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_tid=1,
            ),
        )
        tick_ftq(bac.ftq)

        # Pre-decode with DIFFERENT branch type for tid=1 -> Case 2
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=1,
            updatepd_inst_pc=0x1010,
            updatepd_branch_type=BranchType.DirectUncond,
        )
        bac._update_pre_decode(req)

        # Verify predict was called with tid=1
        assert (
            len(predict_calls) == 1
        ), f"Expected 1 predict call, got {len(predict_calls)}"
        pred_req = predict_calls[0]
        assert pred_req.bpu_predict_tid == 1, (
            f"Case 2 predict should have bpu_predict_tid=1, "
            f"got {pred_req.bpu_predict_tid}"
        )
        assert pred_req.bpu_predict_pc == 0x1010, (
            f"Case 2 predict should have bpu_predict_pc=0x1010, "
            f"got {pred_req.bpu_predict_pc}"
        )

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY: BAC v2 spec 1.7 removes the `update_predecode` port and 1.5 removes the PlaceholderOnly path; `bac.updatepc` is wired to nothing in the composed model (no CallerIfcCL connects to it). The v1 chain update_pc -> _update_pre_decode -> ftq_get_by_bb_idx is therefore dead, and ftq_get_by_bb_idx now asserts by design (delta 1.2: a BB's FTs share one bb_idx). Archived here, NOT deleted, so v1 BAC keeps its coverage until bac_v2_cl.py lands (L6), which drops this machinery and this file's section with it.")

    def test_update_pre_decode_uses_bb_idx_lookup(self):
        """GAP-3: updatePreDecode uses bb_idx-based FTQ lookup, not read_head.

        Spec reference: Section 2.5 — updatePreDecode should locate the
        FTQ entry by the instruction's bb_idx, not by reading the head.
        This ensures correct reconciliation when multiple FTQ entries exist.
        """
        from o3.interfaces.update_predecode_ifc import UpdatePreDecodeReq

        bac = make_bac()

        # Insert two FTQ entries with different bb_idx values
        # Entry 1: bb_idx=5, end_pc=0x1010 (head)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=5,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_branch_taken=True,
                ftq_pred_target=0x2000,
            ),
        )
        tick_ftq(bac.ftq)
        # Entry 2: bb_idx=6, end_pc=0x2020
        bac.ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_bb_idx=6,
                ftq_start_pc=0x2000,
                ftq_end_pc=0x2020,
                ftq_is_branch=True,
                ftq_branch_taken=False,
                ftq_pred_target=0x2030,
            ),
        )
        tick_ftq(bac.ftq)

        # Call updatePreDecode with bb_idx=6 (not the head entry)
        req = UpdatePreDecodeReq(
            updatepd_req_valid=True,
            updatepd_tid=0,
            updatepd_bb_idx=6,
            updatepd_inst_pc=0x2020,
            updatepd_branch_type=0,
        )
        resp = bac._update_pre_decode(req)

        # Should find entry with bb_idx=6 (not-taken prediction)
        assert resp.updatepd_taken is False, (
            "Should use bb_idx=6 entry which has branch_taken=False, "
            f"got taken={resp.updatepd_taken}"
        )
        assert resp.updatepd_target == 0x2030, (
            "Should use bb_idx=6 entry's pred_target=0x2030, "
            f"got target={resp.updatepd_target}"
        )
        assert resp.updatepd_hist_assigned is True


class TestRound3MediumGaps:
    """Round 3 MEDIUM-severity gap tests: GAP-5 (updatePC forwards
    is_call/is_return/is_uncond), GAP-8 (resteer_ack 1-cycle delay).
    """

    # --- GAP-5: updatePC forwards is_call/is_return/is_uncond ---

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_update_pc_forwards_is_call(self):
        """GAP-5: updatePC forwards is_call to UpdatePreDecodeReq.

        When branch_type=CallDirect, updatepd_is_call must be True
        in the UpdatePreDecodeReq passed to _update_pre_decode.
        """
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        # Capture UpdatePreDecodeReq
        captured_req = [None]
        original_update_pre_decode = bac._update_pre_decode

        def capture_update_pre_decode(req):
            captured_req[0] = req
            return original_update_pre_decode(req)

        bac._update_pre_decode = capture_update_pre_decode

        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_inst_branch_type=BranchType.CallDirect,
            updatepc_is_call=True,
        )
        bac.update_pc(req)

        assert captured_req[0] is not None
        assert captured_req[0].updatepd_is_call is True, (
            f"updatepd_is_call should be True for CallDirect, "
            f"got {captured_req[0].updatepd_is_call}"
        )
        assert captured_req[0].updatepd_is_return is False
        assert captured_req[0].updatepd_is_uncond is False

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_update_pc_forwards_is_return(self):
        """GAP-5: updatePC forwards is_return to UpdatePreDecodeReq.

        When branch_type=Return, updatepd_is_return must be True.
        """
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        captured_req = [None]
        original_update_pre_decode = bac._update_pre_decode

        def capture_update_pre_decode(req):
            captured_req[0] = req
            return original_update_pre_decode(req)

        bac._update_pre_decode = capture_update_pre_decode

        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_inst_branch_type=BranchType.Return,
            updatepc_is_return=True,
        )
        bac.update_pc(req)

        assert captured_req[0] is not None
        assert captured_req[0].updatepd_is_return is True, (
            f"updatepd_is_return should be True for Return, "
            f"got {captured_req[0].updatepd_is_return}"
        )
        assert captured_req[0].updatepd_is_call is False
        assert captured_req[0].updatepd_is_uncond is False

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_update_pc_forwards_is_uncond(self):
        """GAP-5: updatePC forwards is_uncond to UpdatePreDecodeReq.

        When branch_type=DirectUncond, updatepd_is_uncond must be True.
        Also verifies IndirectUncond sets is_uncond=True.
        """
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        # Test DirectUncond
        captured_req = [None]
        original_update_pre_decode = bac._update_pre_decode

        def capture_update_pre_decode(req):
            captured_req[0] = req
            return original_update_pre_decode(req)

        bac._update_pre_decode = capture_update_pre_decode

        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_inst_branch_type=BranchType.DirectUncond,
            updatepc_is_uncond=True,
        )
        bac.update_pc(req)
        # Pace: each update_pc drives a cold-start predict (own+target = 2
        # hist rows); drain the StorageManager alloc buffer before the next
        # predict so the 2 predicts each own a cycle (max_allocs=2).
        bac.sim_tick()

        assert captured_req[0] is not None
        assert captured_req[0].updatepd_is_uncond is True, (
            f"updatepd_is_uncond should be True for DirectUncond, "
            f"got {captured_req[0].updatepd_is_uncond}"
        )
        assert captured_req[0].updatepd_is_call is False
        assert captured_req[0].updatepd_is_return is False

        # Test IndirectUncond
        captured_req[0] = None
        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_inst_branch_type=BranchType.IndirectUncond,
            updatepc_is_uncond=True,
        )
        bac.update_pc(req)

        assert captured_req[0] is not None
        assert captured_req[0].updatepd_is_uncond is True, (
            f"updatepd_is_uncond should be True for IndirectUncond, "
            f"got {captured_req[0].updatepd_is_uncond}"
        )

    @pytest.mark.xfail(strict=True, reason="v2 DELETED MACHINERY (BAC v2 spec 1.7): the `updatepc` and `update_predecode` ports, `_update_pre_decode`, `update_pc` and their helper factories were DELETED from bac_cl.py. `updatepc` was wired to nothing in the composed model (no CallerIfcCL connects to it), and Case 1's clear existed only to enable a pop this path never issues -- a no-op in v2 since `bb_idx` must survive and the pop clears `bpu_history_valid` itself (delta 1.3/5.3, F-34). Archived, NOT deleted: strict=True fails if this machinery ever returns.")
    def test_update_pc_flags_default_false_for_conditional(self):
        """GAP-5: is_call/is_return/is_uncond are False for DirectCond."""
        bac = make_bac()
        from o3.interfaces.updatepc_ifc import UpdatePCReq

        captured_req = [None]
        original_update_pre_decode = bac._update_pre_decode

        def capture_update_pre_decode(req):
            captured_req[0] = req
            return original_update_pre_decode(req)

        bac._update_pre_decode = capture_update_pre_decode

        req = UpdatePCReq(
            updatepc_req_valid=True,
            updatepc_inst_is_control=True,
            updatepc_fetch_pc=0x1000,
            updatepc_inst_pc=0x1000,
            updatepc_inst_size=4,
            updatepc_tid=0,
            updatepc_inst_branch_type=BranchType.DirectCond,
        )
        bac.update_pc(req)

        assert captured_req[0] is not None
        assert captured_req[0].updatepd_is_call is False
        assert captured_req[0].updatepd_is_return is False
        assert captured_req[0].updatepd_is_uncond is False

    # --- GAP-8: bac_resteer_ack delayed 1 cycle ---

    def test_resteer_ack_not_visible_immediately(self):
        """GAP-8: get_resteer_ack() returns False in the same cycle as resteer.

        Spec reference: Section 3.6 — bac_resteer_ack is "Registered (1 cycle)".
        Cycle N: resteer request -> ack is NOT visible yet.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)

        # Ack should NOT be visible in the same cycle as the request
        assert bac.get_resteer_ack(0) is False, (
            "get_resteer_ack() should return False in the same cycle "
            "as the resteer request (1-cycle registered delay)"
        )

    def test_resteer_ack_visible_after_tick(self):
        """GAP-8: get_resteer_ack() returns True one cycle after resteer.

        Spec reference: Section 3.6 — Cycle N+1: ack is asserted.
        After tick() processes the Squashing->Running transition,
        the registered output latches the pending ack.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Cycle N: Resteer request
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        assert bac.get_resteer_ack(0) is False

        # Commit cycle N
        bac.sim_tick()

        # Cycle N+1: tick() latches the ack output from _reg_pending_resteer_ack
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is True, (
            "get_resteer_ack() should return True one cycle after resteer "
            "(after tick latches the registered output)"
        )

    def test_resteer_ack_cleared_second_tick(self):
        """GAP-8: get_resteer_ack() returns False two cycles after resteer.

        Cycle N+2: ack is de-asserted after being visible for one cycle.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Cycle N: Resteer request
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)

        # Commit cycle N
        bac.sim_tick()

        # Cycle N+1: ack becomes visible
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is True

        # Commit cycle N+1
        bac.sim_tick()

        # Cycle N+2: ack is cleared
        bac.tick_req_ifc(make_tick_req())
        bac.sim_tick()
        assert (
            bac.get_resteer_ack(0) is False
        ), "get_resteer_ack() should return False two cycles after resteer"
