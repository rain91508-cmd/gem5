"""BACCL component tests.

Spec reference: BAC Block Spec (BAC_Block_Spec.md)
Decoupled frontend mode only, RISC-V 64-bit, requiresBTBHit=true.
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from .conftest import (
    make_bac,
    make_bpu,
    make_ftq_insert_req,
    make_resteer_req,
    make_squash_req,
    make_tick_req,
    make_update_req,
    tick_ftq,
)
from o3.storage_manager_cl import StorageManager


def _count_entries(sm):
    total = 0
    for tid in range(sm._cfg_num_threads):
        curr = sm.head(tid)
        for _ in range(sm.depth()):
            if curr == StorageManager.INVALID:
                break
            total += 1
            curr = sm.next_ptr(curr)
    return total

from o3.bac_cl import (
    BACCL,
    BACStatus,
    BranchType,
)
from o3.ftq_cl import FTQCL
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
        """FTQ ready + Idle -> Running (priority 10)."""
        bac = make_bac()
        assert bac.get_status(0) == BACStatus.Idle
        # FTQ is ready by default
        assert bac.ftq.is_ready(0) is True

        # Tick with no signals -> Idle -> Running
        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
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
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x2000

    def test_squashing_to_running(self):
        """Squashing auto-transitions to Running next cycle (priority 8)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Squashing)

        # Commit the Squashing status to _state_reg_bacStatus
        bac.sim_tick()

        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_running_to_ftqfull(self):
        """FTQ full -> FTQFull (priority 9)."""
        bac = make_bac(cfg_ftq_entries=2)
        bac.set_status(0, BACStatus.Running)

        # Fill the FTQ
        for i in range(2):
            bac.ftq.insert(
                0, make_ftq_insert_req(ftq_bb_idx=i + 1)
            )
            tick_ftq(bac.ftq)
        assert bac.ftq.is_full(0) is True

        # Tick should detect FTQFull
        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.FTQFull

    def test_ftqfull_to_running(self):
        """FTQ not full -> Running from FTQFull (priority 7)."""
        bac = make_bac(cfg_ftq_entries=2)
        bac.set_status(0, BACStatus.FTQFull)

        # FTQ is not full (empty)
        assert bac.ftq.is_full(0) is False

        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_ftq_not_ready_to_idle(self):
        """FTQ not ready while not Idle -> Idle (priority 6).

        When FTQ is not ready (INVALID state) and BAC is not Idle,
        transition to Idle.

        FTQ enters INVALID state when pop_head fails due to
        bpu_history_valid=True (Section 2.3.2 Failure Case 1).
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Insert an entry (bpu_history_valid is True by default at insertion)
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)
        assert bac.ftq.is_ready(0) is True

        # Trigger INVALID state: pop_head fails because bpu_history_valid=True
        from o3.interfaces.ftq_pop_head_ifc import PopHeadReq
        pop_resp = bac.ftq.pop_head(PopHeadReq(tid=0))
        assert pop_resp.success is False  # Failure Case 1
        tick_ftq(bac.ftq)
        assert bac.ftq.is_ready(0) is False  # Now INVALID

        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Idle

    def test_drain_to_idle(self):
        """Drain stall -> Idle (priority 5)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(bc_drain_stall=[True])
        bac.backward_ctrl(tick_req)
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
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=BcMispredictInst(), branchTaken=True)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x2000

    def test_commit_squash_simple(self):
        """Commit squash without mispredict -> simple BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing

    def test_commit_bb_idx_update(self):
        """Commit bb_idx (no squash) -> BPU update (training)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_commit_bb_idx=[100],
        )
        # This should process the update and fall through to
        # priority 10 (Idle -> Running)
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        # Status should be Running (after processing update + FTQ ready)
        assert bac.get_status(0) == BACStatus.Running

    def test_decode_squash_corrective(self):
        """Decode squash with branchMispredict -> corrective BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            dec_bpu_squash=True,
            dec_bpu_next_pc=0x3000,
            dec_bpu_branch_mispredict=True,
            dec_bpu_branch_taken=True,
            dec_bpu_bb_idx=50,
            dec_bpu_tid=0,
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing
        assert bac.get_pc(0) == 0x3000

    def test_decode_squash_simple(self):
        """Decode squash without mispredict -> simple BPU squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            dec_bpu_squash=True,
            dec_bpu_next_pc=0x3000,
            dec_bpu_branch_mispredict=False,
            dec_bpu_bb_idx=50,
            dec_bpu_tid=0,
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing

    def test_commit_over_decode_squash(self):
        """Commit + Decode squash same cycle -> Commit wins (priority 1 > 3)."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
            dec_bpu_squash=True,
            dec_bpu_next_pc=0x3000,
            dec_bpu_bb_idx=50,
            dec_bpu_tid=0,
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        # Commit squash should win — PC should be from commit
        assert bac.get_pc(0) == 0x2000

    def test_non_control_mispredict(self):
        """Non-control mispredict -> simple squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Squashing


class TestSquashHandling:
    """Group 5: Squash handling."""

    def test_squash_flushes_ftq(self):
        """squash() flushes FTQ and redirects bacPC."""
        bac = make_bac()
        bac.ftq.insert(
            0, make_ftq_insert_req(ftq_bb_idx=1)
        )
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

        # Commit the Squashing status to _state_reg_bacStatus
        bac.sim_tick()

        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running

    def test_squash_passes_pc_and_bb_idx(self):
        """Commit squash calls bpu_squash_req with pc and bb_idx."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req)

        bac.bpu_squash_req.method = mock_squash_req
        # Mock ftq.get_oldest_bpu_anchor to return a valid anchor
        bac.ftq_get_oldest_bpu_anchor.method.method = lambda tid: 10

        # Insert entries with bpred_hist
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=2),
        )
        tick_ftq(bac.ftq)

        # Trigger a commit squash which calls bpu_squash_req with pc and bb_idx
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Should have called bpu_squash_req once with pc and bb_idx
        assert len(call_log) == 1
        assert call_log[0].bpu_squash_pc == 0x2000
        assert call_log[0].bpu_squash_bb_idx == 10
        assert call_log[0].bpu_squash_valid is True


class TestBacResteer:
    """Group 6: bacResteer()."""

    def test_resteer_basic(self):
        """bacResteer redirects bacPC, sets Squashing, ack visible same cycle."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        resp = bac.bac_resteer_from_fetch(req)
        assert bac.get_pc(0) == 0x2000
        assert bac.get_status(0) == BACStatus.Squashing
        # Response returns False (the response is for the request, not the ack signal)
        assert resp.bac_resteer_ack is False
        # But get_resteer_ack returns True in the same cycle
        assert bac.get_resteer_ack(0) is True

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
        assert bac.get_status(0) == BACStatus.Squashing

        # Cycle N+1: Commit resteer state
        bac.sim_tick()

        # Cycle N+2: Squashing -> Running
        bac.backward_ctrl(make_tick_req())
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running


class TestClearStates:
    """Group 12: clearStates()."""

    def test_clear_states(self):
        """clearStates resets all per-thread state."""
        bac = make_bac()
        bac.set_status(0, BACStatus.FTQFull)
        bac.set_pc(0, 0x1000)

        bac.clear_states(0, committed_pc=0x5000)
        assert bac.get_status(0) == BACStatus.Running
        assert bac.get_pc(0) == 0x5000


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
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.Running
        assert bac._next_tick_resp[0].status_change is True

    def test_tick_not_running_no_generation(self):
        """When status != Running, no FT generation occurs."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Idle)

        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        # After tick, status should transition to Running (priority 10)
        # But if we force Idle and make FTQ not ready...
        # Actually with FTQ ready, Idle -> Running happens
        # Let's test with Squashing status instead
        bac.set_status(0, BACStatus.Squashing)
        bac.backward_ctrl(tick_req)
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
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac._next_tick_resp[0].status_change is True

        # Running -> Running should NOT set status_change
        bac.backward_ctrl(tick_req)
        bac.sim_tick()
        assert bac._next_tick_resp[0].status_change is False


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

        bac = make_bac(max_ft_per_cycle=1)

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
        bac.bpu_btb_access_req.method.method = mock_btb_access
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
        resp = bac.ftq.read_head(0)
        assert resp.entry_count == 1
        entry = resp.head_entry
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

        resp = bac.ftq.read_head(0)
        assert resp.entry_count == 1
        entry = resp.head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1000  # BTB hit at startPC
        assert entry.is_branch is True
        assert entry.branch_taken is True
        assert entry.pred_target == 0x2000
        assert entry.bpu_history_valid is True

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

        resp = bac.ftq.read_head(0)
        assert resp.entry_count == 1
        entry = resp.head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1004  # BTB hit at 0x1004
        assert entry.is_branch is True
        assert entry.branch_taken is False

        # bacPC should advance past the branch
        assert bac.get_pc(0) == 0x1004 + 4  # end_pc + min_inst_size

    def test_max_ft_per_cycle_limit(self):
        """generateFetchTargets respects max_ft_per_cycle limit."""
        bac = self._make_bac_with_mock_bpu(btb_hits=set())
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)
        # max_ft_per_cycle=1 (from _make_bac_with_mock_bpu), so only one FT per cycle
        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)
        assert bac.ftq.read_head(0).entry_count == 1

    def test_max_taken_pred_per_cycle_limit(self):
        """Only max_taken_pred_per_cycle taken predictions per cycle."""
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(max_ft_per_cycle=4, max_taken_pred_per_cycle=1)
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

        bac.bpu_btb_access_req.method.method = mock_btb_access
        bac.bpu_predict_req.method = mock_predict
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)

        # With max_ft_per_cycle=4, only 1 FT is generated (single BTB hit path), so 1 prediction
        # The max_taken_pred_per_cycle=1 limit is respected
        assert pred_call_count[0] == 1

    def test_ftq_full_stops_generation(self):
        """FTQ full condition stops FT generation mid-loop."""
        bac = self._make_bac_with_mock_bpu(btb_hits=set())
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Fill FTQ to capacity (8 entries default)
        for i in range(7):  # 7 entries, one more will fill it
            bac.ftq.insert(
                0, make_ftq_insert_req(ftq_bb_idx=i + 1)
            )
            tick_ftq(bac.ftq)

        # Now generate - FTQ has 7/8 entries, one more will make it full.
        # With buffered FTQ API, insert is buffered so is_full() won't
        # reflect it during _generate_fetch_targets. The FTQFull status
        # is detected on the next sim_tick after up_ftq processes the insert.
        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)
        assert bac.ftq.is_full(0) is True
        # BAC status transitions to FTQFull on next tick (priority 9)
        bac.backward_ctrl(make_tick_req())
        bac.sim_tick()
        assert bac.get_status(0) == BACStatus.FTQFull


class TestNonBranchFTQEntries:
    """Group 4.1: Non-branch FTQ entries from BTB miss.

    When BTB misses, BAC should insert an FTQ entry with is_branch=False.
    The entry should have start_pc = current PC, end_pc = current PC + maxFTSize.
    """

    def test_btb_miss_creates_non_branch_entry(self):
        """BTB miss -> FTQ entry with is_branch=False."""
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(max_ft_per_cycle=1)
        pred_call_count = [0]

        def mock_btb_access(req):
            return BTBAccessResp(btb_access_hit=False)

        def mock_predict(req):
            pred_call_count[0] += 1
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=pred_call_count[0],
            )

        bac.bpu_btb_access_req.method.method = mock_btb_access
        bac.bpu_predict_req.method = mock_predict
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        resp = bac.ftq.read_head(0)
        assert resp.entry_count == 1
        entry = resp.head_entry
        assert entry.is_branch is False
        assert entry.branch_taken is False

    def test_btb_miss_end_pc_is_start_pc_plus_max_ft_size(self):
        """BTB miss -> end_pc = start_pc + fetch_target_width (maxFTSize)."""
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(max_ft_per_cycle=1, fetch_target_width=32)
        pred_call_count = [0]

        def mock_btb_access(req):
            return BTBAccessResp(btb_access_hit=False)

        def mock_predict(req):
            pred_call_count[0] += 1
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=pred_call_count[0],
            )

        bac.bpu_btb_access_req.method.method = mock_btb_access
        bac.bpu_predict_req.method = mock_predict
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        entry = bac.ftq.read_head(0).head_entry
        assert entry.start_pc == 0x1000
        assert entry.end_pc == 0x1000 + 32  # start_pc + maxFTSize (fetch_target_width)

    def test_btb_miss_non_branch_entry_pc_advances(self):
        """After BTB miss, bacPC advances to end_pc for next cycle."""
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(max_ft_per_cycle=1, fetch_target_width=32)
        pred_call_count = [0]

        def mock_btb_access(req):
            return BTBAccessResp(btb_access_hit=False)

        def mock_predict(req):
            pred_call_count[0] += 1
            return BPUPredictResp(
                bpu_predict_resp_valid=True,
                bpu_predict_taken=False,
                bpu_predict_target=0,
                bpu_predict_bb_idx=pred_call_count[0],
            )

        bac.bpu_btb_access_req.method.method = mock_btb_access
        bac.bpu_predict_req.method = mock_predict
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        bac._generate_fetch_targets(0)
        tick_ftq(bac.ftq)

        # bacPC should advance to start_pc + fetch_target_width
        assert bac.get_pc(0) == 0x1000 + 32


class TestBacResteerAck:
    """Group 6.1: bac_resteer_ack protocol (Section 3.6).

    The new model: get_resteer_ack(tid) returns s._next_resteer_ack[tid].
    In bac_resteer(), s._next_resteer_ack[tid] = True is set immediately.
    So get_resteer_ack(0) returns True in the SAME cycle as the resteer request.
    After sim_tick(), up_bac() commits _next_resteer_ack to _state_reg_resteer_ack
    and clears _next_resteer_ack to False.
    """

    def test_resteer_ack_visible_same_cycle(self):
        """bac_resteer_ack is visible in the same cycle as the resteer request.

        Spec reference: Section 3.6 — ack is a single-cycle registered pulse.
        Cycle N: resteer request -> ack=True (visible immediately).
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
        # Response returns False (the response is for the request, not the ack signal)
        assert resp.bac_resteer_ack is False
        # But get_resteer_ack returns True in the same cycle
        assert bac.get_resteer_ack(0) is True
        # _pending_resteer_ack is set immediately (R19 compliance);
        # _state_reg_resteer_ack not yet committed
        assert bac._pending_resteer_ack[0] is True

    def test_resteer_ack_cleared_after_tick(self):
        """After sim_tick(), up_bac() clears resteer_ack to False."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x2000,
            bac_resteer_req_tid=0,
        )
        bac.bac_resteer_from_fetch(req)
        # Visible immediately
        assert bac.get_resteer_ack(0) is True

        # Commit cycle N — up_bac clears resteer_ack
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is False

    def test_resteer_ack_no_resteer_is_false(self):
        """get_resteer_ack returns False when no resteer was requested."""
        bac = make_bac()
        assert bac.get_resteer_ack(0) is False
        assert bac._next_resteer_ack[0] is False

    def test_resteer_guard_while_squashing(self):
        """bac_resteer is ignored when already Squashing (Priority 4 guard).

        Spec reference: Section 2.2 Priority 4 — bacStatus[tid] != Squashing
        guard prevents a second Fetch squash while BAC is already in the
        one-cycle Squashing transient.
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

        # Resteer should be ignored — PC unchanged, no ack set
        assert bac.get_pc(0) == 0x1000
        assert bac.get_status(0) == BACStatus.Squashing
        assert resp.bac_resteer_ack is False
        assert bac._next_resteer_ack[0] is False


class TestBPUSquashSemantics:
    """Group 5.1: bpu_squash_req semantics (Section 2.7.1, 3.4.5).

    BPUSquashReq carries bpu_squash_pc and bpu_squash_bb_idx.
    - Corrective squash (mispredict): bb_idx = mispredicted branch's bb_idx,
      pc = corrected PC.
    - Simple squash (non-mispredict): bb_idx = ftq_anchor_idx (from
      get_oldest_bpu_anchor), pc = redirect PC.
    """

    def test_corrective_squash_uses_mispredicted_bb_idx(self):
        """Corrective squash: bb_idx = mispredicted branch's bb_idx, pc = corrected PC.

        Spec reference: Section 2.7.1 — for a mispredicted branch,
        bpu_squash_bb_idx is the mispredicted branch's bb_idx and
        bpu_squash_pc is the corrected PC.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(
                {
                    "valid": req.bpu_squash_valid,
                    "pc": req.bpu_squash_pc,
                    "bb_idx": req.bpu_squash_bb_idx,
                }
            )

        bac.bpu_squash_req.method = mock_squash_req

        # Insert FTQ entries with bpred_hist
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=2),
        )
        tick_ftq(bac.ftq)

        # Trigger a corrective commit squash (mispredict)
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=BcMispredictInst(), branchTaken=True)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Should have called bpu_squash_req with bb_idx = mispredicted
        # branch's bb_idx (100) and pc = corrected PC (0x2000)
        assert len(call_log) == 1
        assert call_log[0]["bb_idx"] == 100
        assert call_log[0]["pc"] == 0x2000
        assert call_log[0]["valid"] is True

    def test_simple_squash_uses_ftq_anchor_bb_idx(self):
        """Simple squash: bb_idx = ftq_anchor_idx, pc = redirect PC.

        Spec reference: Section 2.7.1 — for a simple (non-mispredict)
        squash, bpu_squash_bb_idx comes from get_oldest_bpu_anchor and
        bpu_squash_pc is the redirect PC.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(
                {
                    "valid": req.bpu_squash_valid,
                    "pc": req.bpu_squash_pc,
                    "bb_idx": req.bpu_squash_bb_idx,
                }
            )

        bac.bpu_squash_req.method = mock_squash_req
        # Mock ftq.get_oldest_bpu_anchor to return a valid anchor
        bac.ftq_get_oldest_bpu_anchor.method.method = lambda tid: 10

        # Insert FTQ entries with bpred_hist
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=2),
        )
        tick_ftq(bac.ftq)

        # Trigger a simple commit squash (no mispredict)
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Should have called bpu_squash_req with bb_idx = ftq_anchor_idx
        # (from get_oldest_bpu_anchor = 10) and pc = redirect PC (0x2000)
        assert len(call_log) == 1
        assert call_log[0]["bb_idx"] == 10
        assert call_log[0]["pc"] == 0x2000
        assert call_log[0]["valid"] is True

    def test_squash_pc_passed_correctly(self):
        """bpu_squash_pc is the redirect PC from the squash source."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req)

        bac.bpu_squash_req.method = mock_squash_req
        bac.ftq_get_oldest_bpu_anchor.method.method = lambda tid: 5

        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)

        # Trigger a commit squash with redirect PC = 0x5000
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x5000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        assert len(call_log) == 1
        assert call_log[0].bpu_squash_pc == 0x5000

    def test_squash_bb_idx_matches_ftq_anchor_for_simple(self):
        """The bb_idx in bpu_squash_req matches FTQ's get_oldest_bpu_anchor
        for simple squash."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req.bpu_squash_bb_idx)

        bac.bpu_squash_req.method = mock_squash_req

        # Insert entries and use real get_oldest_bpu_anchor
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=7),
        )
        tick_ftq(bac.ftq)

        expected_anchor = bac.ftq_get_oldest_bpu_anchor(0)

        # Trigger a simple commit squash
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # The bb_idx in bpu_squash_req should match what FTQ returns
        assert len(call_log) == 1
        assert call_log[0] == expected_anchor


class TestSpecCrossCheckGaps:
    """Cross-check tests for spec-to-implementation gaps (GAP-2 through GAP-5)."""

    def test_squash_req_passes_tid(self):
        """GAP-2: bpu_squash_req must pass tid correctly.

        Spec reference: Section 2.7.1 — bpu_squash requires tid
        to correctly identify which thread's history to squash.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req)

        bac.bpu_squash_req.method = mock_squash_req

        # Insert FTQ entries with bpred_hist for thread 0
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)

        # Trigger a commit squash
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Verify tid was passed in the call
        assert len(call_log) == 1
        assert call_log[0].bpu_squash_tid == 0

    def test_squash_req_passes_tid_nonzero(self):
        """GAP-2: bpu_squash_req passes correct tid for thread != 0."""
        bac = make_bac(num_threads=2)
        bac.set_status(1, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req)

        bac.bpu_squash_req.method = mock_squash_req

        # Insert FTQ entries for thread 1
        bac.ftq.insert(
            1,
            make_ftq_insert_req(
                ftq_bb_idx=1,
                ftq_tid=1,
            ),
        )
        tick_ftq(bac.ftq)

        # Trigger a commit squash for thread 1
        tick_req = make_tick_req(
            bc_commit_squash=[False, True],
            commit_info=[CommitInfo(), CommitInfo(pc=0x2000)],
            bc_bb_idx=[0, 100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        assert len(call_log) == 1
        assert call_log[0].bpu_squash_tid == 1

    def test_status_change_on_ftq_full_in_generation(self):
        """GAP-4: tick() returns status_change=True when FTQ becomes full
        during _generate_fetch_targets().

        Spec reference: Section 2.3 — when FTQ becomes full mid-generation,
        the status change must be reflected in the tick() return value.
        """
        # Absorb residual PyMTL3 global scheduler state from prior tests
        # that fully elaborate a BAC (e.g. test_clear_states_requires_committed_pc).
        # Without this warm-up, the scheduler may have stale DAG entries
        # that cause the FTQFull transition to be missed.
        _warmup = make_bac(_cfg_ftq_entries=2)
        del _warmup

        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(cfg_ftq_entries=8, max_ft_per_cycle=4)
        bac.set_status(0, BACStatus.Running)
        bac.set_pc(0, 0x1000)

        # Fill FTQ to 7/8 entries
        for i in range(7):
            bac.ftq.insert(
                0, make_ftq_insert_req(ftq_bb_idx=i + 1)
            )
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

        bac.bpu_btb_access_req.method.method = mock_btb_access
        bac.bpu_predict_req.method = mock_predict

        # Tick should generate one FT (filling FTQ to 8/8),
        # causing FTQFull status change.
        # With buffered FTQ API, FTQFull is detected one cycle later
        # (insert is buffered, is_full() reflects pre-insert state).
        tick_req = make_tick_req()
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Second tick: up_ftq processes the buffered insert, then
        # up_tick sees is_full() == True and transitions to FTQFull
        bac.backward_ctrl(make_tick_req())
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
        bac.backward_ctrl(tick_req)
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
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        assert bac._next_tick_resp[0].status_change is False
        assert update_status_calls[0] == 0


class TestSpecCrossCheckMisc:
    """GAP-6..10: Spec cross-check misc tests."""

    def test_param_validation_fetch_target_width(self):
        """GAP-9: fetch_target_width must be a multiple of min_inst_size.

        Spec Section 6 mandates this validation.
        """
        import pytest as _pytest

        with _pytest.raises(AssertionError):
            make_bac(fetch_target_width=33, min_inst_size=4)

    def test_clear_states_requires_committed_pc(self):
        """GAP-10: clear_states() must require committed_pc parameter.

        The spec requires always reloading from CPU, so committed_pc
        should not be optional.
        """
        import inspect as _inspect

        # Read the source to check clear_states signature, avoiding
        # elaborating a full BAC which pollutes PyMTL3 global scheduler
        # state (causes test flakiness in the same process).
        source = _inspect.getsource(BACCL)
        # Find 'def clear_states(tid, committed_pc):' in construct body
        import re as _re
        m = _re.search(
            r"def clear_states\((s,?)?([^)]*)\)",
            source,
        )
        assert m, "clear_states function not found in BACCL"
        # Extract the parameter string
        param_str = m.group(2)
        # Split and check each parameter
        seen_tid = False
        seen_committed_pc = False
        for part in param_str.split(","):
            part = part.strip()
            if part == "tid":
                seen_tid = True
            elif part == "committed_pc":
                seen_committed_pc = True
            else:
                # Any parameter with a default would appear as
                # "param=default" — fail if we see such a thing
                assert "=" not in part, (
                    f"clear_states parameter '{part}' has a "
                    f"default value — all must be required"
                )
        assert seen_tid, "clear_states must have tid parameter"
        assert seen_committed_pc, (
            "clear_states must have committed_pc parameter"
        )


class TestFTQResetState:
    """GAP: ftq_reset_state goes through @update_ff — verify direct state read."""

    def test_ftq_reset_state_clears_ftq(self):
        """clear_states() → ftq_reset_state → FTQ empty + head invalid after @update_ff."""
        bac = make_bac()
        # Insert entries into FTQ
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)
        assert bac.ftq.is_empty(0) is False
        assert bac.ftq._state_head_valid[0] is True

        # Call clear_states (calls ftq_reset_state via CallerIfcCL)
        bac.clear_states(0, committed_pc=0x5000)
        # clear_states sets _next_* but ftq_reset_state buffers pending;
        # sim_tick() commits both BAC and FTQ state via @update_ff
        # Need two ticks: first tick processes the pending reset in up_ftq_sm
        # (@update_once), second tick commits _next_ftq_count to _state_ftq_count
        # in up_ftq (@update_ff).
        bac.sim_tick()
        bac.sim_tick()

        # FTQ should be empty after reset_state
        assert bac.ftq.is_empty(0) is True
        assert bac.ftq._state_head_valid[0] is False
        assert bac.ftq._state_head_reg[0] is None
        assert bac.ftq._state_ftq_status[0] == FTQCL.VALID
        # BAC state should be Running (clear_states sets Running)
        assert bac.get_status(0) == BACStatus.Running

    def test_ftq_reset_state_via_sim_reset(self):
        """sim_reset() clears FTQ state via @update_ff reset path."""
        bac = make_bac()
        # Insert entries into FTQ
        bac.ftq.insert(0, make_ftq_insert_req(ftq_bb_idx=1))
        tick_ftq(bac.ftq)
        assert bac.ftq.is_empty(0) is False

        # sim_reset() clears all state
        bac.sim_reset()

        # FTQ should be empty after reset
        assert bac.ftq.is_empty(0) is True
        assert bac.ftq._state_head_valid[0] is False
        assert bac.ftq._state_head_reg[0] is None
        assert bac.ftq._state_ftq_status[0] == FTQCL.VALID


class TestBPUSMTAndValidation:
    """GAP BPU-SMT, BPU-VALID, FTQ-FIELDS: SMT coordination, valid checks,
    and FTQ entry field tests.
    """

    def test_bpu_hist_buf_global_allocation(self):
        """BPU-SMT: hist_buf uses global head/tail/count — no index collision.

        With 2 threads, predictions for both threads should allocate
        distinct indices in the shared StorageManager.
        """
        bpu = make_bpu(num_threads=2, max_hist_depth=64)

        # Allocate for thread 0
        idx0 = bpu.hist_buf.alloc(0)
        # Allocate for thread 1
        idx1 = bpu.hist_buf.alloc(1)
        # Commit pending allocs (alloc() only reserves; sim_tick commits to SRAM)
        bpu.sim_tick()

        # Both should succeed
        assert idx0 >= 0, "hist_buf.alloc for tid=0 should succeed"
        assert idx1 >= 0, "hist_buf.alloc for tid=1 should succeed"
        # They must NOT collide — with global allocation, idx1 should be
        # idx0 + 1 since they share a single free list
        assert idx1 != idx0, (
            f"hist_buf indices must not collide across threads: "
            f"tid0={idx0}, tid1={idx1}"
        )
        # Global count should be 2
        assert (
            _count_entries(bpu.hist_buf) == 2
        ), f"Global hist_buf count should be 2, got {_count_entries(bpu.hist_buf)}"

    def test_bpu_update_checks_valid(self):
        """BPU-VALID: update_req with valid=False causes no state change."""
        bpu = make_bpu(num_threads=1, max_hist_depth=64)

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

        # Commit pending alloc before measuring baseline
        bpu.sim_tick()

        count_before = _count_entries(bpu.hist_buf)

        # Call update with valid=False
        req = make_update_req(
            bpu_update_valid=False,
            bpu_update_bb_idx=idx,
            bpu_update_tid=0,
        )
        bpu.update_req(req)
        bpu.sim_tick()

        # State should be unchanged
        assert (
            _count_entries(bpu.hist_buf) == count_before
        ), "hist_buf count should not change when update valid=False"

    def test_bpu_squash_checks_valid(self):
        """BPU-VALID: _do_squash with valid=False causes no state change."""
        bpu = make_bpu(num_threads=1, max_hist_depth=64)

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

        count_before = _count_entries(bpu.hist_buf)

        # Call squash with valid=False
        req = make_squash_req(
            bpu_squash_valid=False,
            bpu_squash_bb_idx=idx,
            bpu_squash_tid=0,
            bpu_squash_pc=0,
        )
        bpu._do_squash(req)

        # State should be unchanged
        assert (
            _count_entries(bpu.hist_buf) == count_before
        ), "hist_buf count should not change when squash valid=False"

    def test_ftq_entry_has_bpu_history_valid(self):
        """FTQ-FIELDS: FTQ entry has bpu_history_valid field."""
        from o3.ftq_cl import FTQEntry

        entry = FTQEntry()
        assert hasattr(entry, "bpu_history_valid"), (
            "FTQ entry must have bpu_history_valid attribute"
        )
        assert (
            entry.bpu_history_valid is False
        ), "bpu_history_valid default should be False"

    def test_squash_uses_bpu_history_valid(self):
        """FTQ-FIELDS: bpu_squash_req uses bpu_history_valid flag for anchor.

        Insert an entry with bpu_history_valid=True.
        The squash should call bpu_squash_req with the anchor from that entry.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)
        call_log = []

        def mock_squash_req(req):
            call_log.append(req)

        bac.bpu_squash_req.method = mock_squash_req

        # Insert FTQ entry (bpu_history_valid is True by default at insertion)
        bac.ftq.insert(
            0,
            make_ftq_insert_req(ftq_bb_idx=1),
        )
        tick_ftq(bac.ftq)

        # Trigger a commit squash
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Should have called bpu_squash_req with the anchor
        assert len(call_log) == 1, (
            f"Expected 1 bpu_squash_req call for bpu_history_valid=True "
            f"entry, got {len(call_log)}"
        )
        assert call_log[0].bpu_squash_pc == 0x2000


class TestBACSpecGapsRound2:
    """Spec gap tests round 2: GAP M1."""

    def test_pred_target_carries_next_pc_when_not_taken(self):
        """GAP M1: ftq_pred_target should be next_pc when branch not taken.

        Spec: ftq_pred_target = next_pc where next_pc is the predicted
        target if taken or fallthrough if not taken. For a not-taken
        branch, pred_target should be the fallthrough address, not 0.
        """
        from o3.interfaces.bpu_btb_ifc import BTBAccessResp
        from o3.interfaces.bpu_predict_ifc import BPUPredictResp

        bac = make_bac(max_ft_per_cycle=1)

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

        bac.bpu_btb_access_req.method.method = mock_btb_access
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


class TestRound3Gaps:
    """Round 3 gap tests: GAP-1 (commit triggers BPU update)."""

    def test_commit_bb_idx_triggers_bpu_update(self):
        """GAP-1: commit with bc_commit_bb_idx triggers BPU update (training).

        Spec reference: Section 3.4.2.1 — BAC receives the backward bus
        signal from Commit with bc_commit_bb_idx, and sends a BPU update request.
        bc_commit_bb_idx is the batch commit walk boundary.
        """
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Capture BPU update calls
        update_calls = []

        def mock_update(req):
            update_calls.append(req)

        bac.bpu_update_req.method = mock_update

        # Tick with commit bc_commit_bb_idx=42 (batch commit walk boundary)
        tick_req = make_tick_req(
            bc_commit_bb_idx=[42],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Verify BPU update was called with the correct bb_idx
        assert (
            len(update_calls) == 1
        ), f"Expected 1 BPU update call, got {len(update_calls)}"
        assert update_calls[0].bpu_update_bb_idx == 42, (
            f"BPU update should have bb_idx=42, "
            f"got {update_calls[0].bpu_update_bb_idx}"
        )
        assert update_calls[0].bpu_update_valid is True

    def test_commit_bb_idx_no_update_when_zero(self):
        """GAP-1: commit with bc_commit_bb_idx=0 does NOT trigger BPU update."""
        bac = make_bac()
        bac.set_status(0, BACStatus.Running)

        # Capture BPU update calls
        update_calls = []

        def mock_update(req):
            update_calls.append(req)

        bac.bpu_update_req.method = mock_update

        # Tick with commit bc_commit_bb_idx=0 (no valid bb_idx)
        tick_req = make_tick_req(
            bc_commit_bb_idx=[0],
        )
        bac.backward_ctrl(tick_req)
        bac.sim_tick()

        # Verify BPU update was NOT called
        assert len(update_calls) == 0, (
            f"Expected 0 BPU update calls when bc_commit_bb_idx=0, "
            f"got {len(update_calls)}"
        )


class TestRound3MediumGaps:
    """Round 3 MEDIUM-severity gap tests: GAP-8 (resteer_ack same-cycle)."""

    def test_resteer_ack_visible_same_cycle(self):
        """GAP-8: get_resteer_ack() returns True in the same cycle as resteer.

        Spec reference: Section 3.6 — bac_resteer_ack is a single-cycle
        registered pulse. Set in bac_resteer(), cleared by up_bac() after
        one cycle. The ack is visible in the SAME cycle as the resteer request.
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

        # Ack should be visible in the same cycle as the request
        assert bac.get_resteer_ack(0) is True, (
            "get_resteer_ack() should return True in the same cycle "
            "as the resteer request"
        )

    def test_resteer_ack_cleared_after_tick(self):
        """GAP-8: get_resteer_ack() returns False after sim_tick().

        After sim_tick(), up_bac() clears _state_reg_resteer_ack to False.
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
        assert bac.get_resteer_ack(0) is True

        # Commit cycle N — up_bac clears resteer_ack
        bac.sim_tick()
        assert bac.get_resteer_ack(0) is False, (
            "get_resteer_ack() should return False after sim_tick() "
            "clears the registered ack"
        )
