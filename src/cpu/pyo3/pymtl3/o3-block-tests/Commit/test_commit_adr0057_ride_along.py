"""ADR-0057 train-path completion directed tests at Commit (2026-11-26):
the ride-along EXTRACTION (A2) and CARRIAGE (A3), plus the point-1
age stamp (B1).

At final-squash selection, the WINNING branch slot's embedded
companion (IEW's join of the branch's own mispredict resolve) is
assembled through `_assemble_resolve` — the same TrapPending gate and
ROB join as a lane — but DIVERTED out of the backlog: it rides the
squash beat on `bc_train_companion`.  The matching lane and any
backlog copy are suppressed by (tid, rob_idx) identity, so the
winning branch's training is never presented as an ordinary arrival.

The two C6 arms:
  (i)  guard REJECTS the winner → no squash beat is emitted; the
       already-assembled companion re-enters the ordinary backlog and
       presents through the lane path;
  (ii) winner ABSORBED by SquashAfterPending → the companion waits in
       Commit's companion hold and rides the fence's emitted bulk
       beat when Phase 2 fires.
"""

from o3.commit_cl import CommitStatus
from o3.rob_cl import SreQueryEntry

from .conftest import make_commit, make_head_inst, make_rob_resp


def _window_resp(nt=1):
    resp = make_rob_resp(youngest_seqnum=[100] * nt, max_threads=nt)
    # alloc_ptr=10, alloc_count=20, window 16:
    # pos(5)=15, pos(6)=16, pos(7)=17.
    resp.rob_alloc_ptr_per_thread = [10] * nt
    resp.rob_alloc_count_per_thread = [20] * nt
    resp.rob_max_entries_per_thread = [16] * nt
    resp.rob_last_retired_alloc_no_per_thread = [0] * nt
    return resp


def _resolve(rob_idx, tid=0, mispredict=True):
    from o3.interfaces.backward_ctrl_ifc import BranchResolve

    return BranchResolve(
        bc_resolve_valid=True,
        bc_resolve_tid=tid,
        bc_resolve_rob_idx=rob_idx,
        bc_resolve_bb_idx=0,  # the join overwrites from the ROB record
        bc_resolve_pc=0,
        bc_resolve_inst_size=1,
        bc_resolve_taken=True,
        bc_resolve_target=0x4000,
        bc_resolve_branch_type=0,
        bc_resolve_mispredict=mispredict,
    )


def _peek(rob, rob_idx, bb_idx=3):
    from o3.interfaces.commit_rob_ifc import ROBFindResp

    rob.next_peek = ROBFindResp(
        found=True,
        inst=make_head_inst(
            seqnum=10, rob_idx=rob_idx, pc=0x100, bb_idx=bb_idx
        ),
    )


def _winner_req(tid, rob_idx, seqnum, companion, nt=1):
    """An IEW message whose branch slot for `tid` wins, carrying
    `companion` in the slot and the same branch's resolve in lane 0
    (IEW sends both — the companion is a copy, not a move)."""
    from o3.interfaces.iew_commit_ifc import (
        IEWCommitBranchSquash,
        IEWToCommitReq,
    )

    req = IEWToCommitReq(max_threads=nt)
    req.ic_squash_branch[tid] = IEWCommitBranchSquash(
        seqnum=seqnum,
        tid=tid,
        next_pc=0x5000,
        branch_taken=True,
        rob_idx=rob_idx,
        sre_id=0,
        companion=companion,
    )
    req.ic_resolve[tid][0] = _resolve(rob_idx, tid=tid)
    return req


def _presented_rob_idx(c):
    return [
        s.resolve.bc_resolve_rob_idx
        for s in c._next_train_presentation
        if s.valid
    ]


class TestAcceptedWinnerRides:
    def test_companion_extracted_joined_and_carried_lane_suppressed(self):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, 5)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        comp = _resolve(5)
        c.iew_from(_winner_req(0, 5, 20, comp))
        h.sim_tick()
        # The corrective beat fired...
        assert c.get_bc_squash(0) is True
        assert c.get_bc_mispredict_inst(0) is not None
        # ...and the companion rides it: the SAME resolve object,
        # completed by the ROB join (pc / bb_idx) and stamped with
        # its absolute allocation position (B1: pos(5) = 15).
        carried = c.get_bc_train_companion(0)
        assert carried is comp
        assert carried.bc_resolve_pc == 0x100
        assert carried.bc_resolve_bb_idx == 3
        assert carried.bc_resolve_alloc_pos == 15
        # The lane copy is suppressed: the winning branch's training
        # is NOT presented as an ordinary arrival, and no backlog copy
        # of it remains.
        assert _presented_rob_idx(c) == []
        assert all(
            e[1].bc_resolve_rob_idx != 5
            for e in c._next_resolve_backlog[0]
        )


class TestGuardRejectedWinner:
    def test_rejected_winner_training_reenters_via_lane_path(self):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, 5)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # SRE guard rejects: the winner's SRE is SQUASHING with a
        # boundary (10) older than the request position (pos(5)=15);
        # the seqnum checker agrees (seqnum 101 > youngest 100).
        h.sre_mock.sres_shadow[0][0] = SreQueryEntry(
            state=2,
            boundary_pos=10,
            boundary=0,
        )
        comp = _resolve(5)
        c.iew_from(_winner_req(0, 5, 101, comp))
        h.sim_tick()
        # No squash beat is emitted for a rejected winner, so the
        # companion has no carrier...
        assert c.get_bc_squash(0) is False
        assert c.get_bc_train_companion(0) is None
        # ...and its training instead re-enters the ordinary stream:
        # presented this same cycle through the lane path, exactly
        # once (the lane copy itself stays suppressed).
        assert _presented_rob_idx(c) == [5]


class TestTrapPendingWinner:
    def test_trappending_winner_no_companion_no_presentation(self):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, 5)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # Both mirrors seeded (the harness convention — cf. the
        # round-robin test's backlog seeding): the tick edge commits
        # _next_ into _state_ before up_commit re-seeds from _state_.
        c._state_commit_status[0] = CommitStatus.TrapPending
        c._next_commit_status[0] = CommitStatus.TrapPending
        comp = _resolve(5)
        c.iew_from(_winner_req(0, 5, 20, comp))
        h.sim_tick()
        # The ruled suppression: assembly's TrapPending gate drops
        # the resolve silently — no companion, no beat, no
        # presentation count for the winning branch.
        assert c.get_bc_train_companion(0) is None
        assert c.get_bc_squash(0) is False
        assert _presented_rob_idx(c) == []


class TestAbsorbedWinner:
    def test_absorbed_companion_rides_the_fence_beat(self):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, 5)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # Drive the FSM into the fence dwell: SquashAfterPending with
        # the mmu_fence outstanding (the Phase-2 arm cannot fire
        # while the fence is incomplete).  Both state mirrors are
        # seeded (the harness convention — see the TrapPending test).
        c._state_commit_status[0] = CommitStatus.SquashAfterPending
        c._next_commit_status[0] = CommitStatus.SquashAfterPending
        c._state_mmu_fence_pending[0] = True
        c._next_mmu_fence_pending[0] = True
        c._state_squash_after_pc[0] = 0x104
        c._next_squash_after_pc[0] = 0x104
        c._state_squash_after_seqnum[0] = 10
        c._next_squash_after_seqnum[0] = 10
        c._state_squash_after_rob_idx[0] = 5
        c._next_squash_after_rob_idx[0] = 5
        c._state_cmt_simple_bb_idx[0] = 3
        c._next_cmt_simple_bb_idx[0] = 3
        fence_rdy = [False]
        c.mmu_fence.method = lambda req: None
        c.mmu_fence.rdy.method = lambda: fence_rdy[0]
        comp = _resolve(5)
        c.iew_from(_winner_req(0, 5, 20, comp))
        h.sim_tick()
        # Absorbed: no beat this cycle (neither corrective nor bulk),
        # and the companion waits in Commit's hold — not presented,
        # not lost.
        assert c.get_bc_squash(0) is False
        assert c.get_bc_train_companion(0) is None
        held = c._next_train_companion_hold[0]
        assert held is comp
        assert _presented_rob_idx(c) == []
        # The fence completes: Phase 2 fires the bulk beat and the
        # held companion rides THIS beat (there is no mispredict beat
        # for it).
        fence_rdy[0] = True
        h.sim_tick()
        assert c.get_bc_squash(0) is True
        assert c.get_bc_mispredict_inst(0) is None  # bulk arm
        carried = c.get_bc_train_companion(0)
        assert carried is comp
        assert carried.bc_resolve_pc == 0x100  # joined at extraction
        assert c._next_train_companion_hold[0] is None


class TestTwoThreadsBothRide:
    def test_two_winners_in_one_cycle_both_ride(self):
        h, c, rob, _, _, _ = make_commit(max_threads=2)
        _peek(rob, 5)
        resp = _window_resp(nt=2)
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        from o3.interfaces.iew_commit_ifc import (
            IEWCommitBranchSquash,
            IEWToCommitReq,
        )

        req = IEWToCommitReq(max_threads=2)
        comps = {}
        for tid, rob_idx, seq in ((0, 5, 20), (1, 6, 21)):
            comp = _resolve(rob_idx, tid=tid)
            comps[tid] = comp
            req.ic_squash_branch[tid] = IEWCommitBranchSquash(
                seqnum=seq,
                tid=tid,
                next_pc=0x5000,
                branch_taken=True,
                rob_idx=rob_idx,
                sre_id=0,
                companion=comp,
            )
            req.ic_resolve[tid][0] = _resolve(rob_idx, tid=tid)
        c.iew_from(req)
        h.sim_tick()
        # Both extractions fit the shared assembly budget
        # (IssueWidth_Branch = 2, machine-wide) and both beats carry
        # their companions.
        assert c.get_bc_squash(0) is True
        assert c.get_bc_squash(1) is True
        assert c.get_bc_train_companion(0) is comps[0]
        assert c.get_bc_train_companion(1) is comps[1]
        assert c.get_bc_train_companion(0).bc_resolve_alloc_pos == 15
        assert c.get_bc_train_companion(1).bc_resolve_alloc_pos == 16
        # Neither winner's training is presented as an ordinary
        # arrival.
        assert _presented_rob_idx(c) == []
