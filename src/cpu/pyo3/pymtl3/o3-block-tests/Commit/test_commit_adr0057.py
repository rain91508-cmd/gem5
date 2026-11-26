"""ADR-0057 directed tests at Commit: §4 classification (the gate-3
fix) and §5 final-squash selection.

Gate-3 regression: a branch OLDER than a memory-violating load, whose
resolve shares the violation's message, was silently dropped by the
pre-ADR foreign-squash suppression.  Under §4 it is classified against
the CHOSEN boundary (the load's position − 1): not younger → it
assembles and trains.

§5 selection: with both slots occupied, the OLDEST effective boundary
is enacted; the younger is subsumed with its side-effects preserved
(a subsumed violation still fires violation_ack; a subsumed
mispredict emits no corrective).

§6 presentation form (Decision 13 as amended): Commit publishes ONE
machine-wide array of exactly IssueWidth_Branch shared slots — the
BranchFUs are shared, so the width is machine-wide, not per-thread —
filled from the per-thread backlogs by the round-robin arbiter, each
slot carrying its owner tid.
"""

from .conftest import make_commit, make_head_inst, make_iew_req, make_rob_resp


def _window_resp():
    resp = make_rob_resp(youngest_seqnum=[100])
    # alloc_ptr=10, alloc_count=20, window 16:
    # pos(5)=15, pos(6)=16, pos(7)=17.
    resp.rob_alloc_ptr_per_thread = [10]
    resp.rob_alloc_count_per_thread = [20]
    resp.rob_max_entries_per_thread = [16]
    resp.rob_last_retired_alloc_no_per_thread = [0]
    return resp


def _resolve(rob_idx, bb_idx=3, tid=0):
    from o3.interfaces.backward_ctrl_ifc import BranchResolve

    return BranchResolve(
        bc_resolve_valid=True,
        bc_resolve_tid=tid,
        bc_resolve_rob_idx=rob_idx,
        bc_resolve_bb_idx=bb_idx,
        bc_resolve_pc=0x100,
        bc_resolve_inst_size=1,
        bc_resolve_taken=False,
        bc_resolve_target=0,
        bc_resolve_branch_type=0,
    )


def _peek(rob, rob_idx, bb_idx=3):
    from o3.interfaces.commit_rob_ifc import ROBFindResp

    rob.next_peek = ROBFindResp(
        found=True,
        inst=make_head_inst(seqnum=10, rob_idx=rob_idx, pc=0x100, bb_idx=bb_idx),
    )


class TestGate3OlderBranchTrains:
    def test_branch_older_than_violating_load_trains(self):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, 5)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # Violation at rob_idx 6 (chosen boundary = pos(6)-1 = 15) and
        # the resolve of an OLDER branch at rob_idx 5 (pos 15) in the
        # SAME message — the exact gate-3 shape.
        iew = make_iew_req(
            squash=True,
            tid=0,
            seqnum=10,
            next_pc=0x2000,
            include_squash_inst=True,
            squash_rob_idx=6,
            resolve=_resolve(5),
        )
        c.iew_from(iew)
        h.sim_tick()
        # The violation squash is enacted...
        assert c.get_bc_squash(0) is True
        # ...and the older branch's resolve still trains: it occupies a
        # slot of the ONE machine-wide presentation array (ADR-0057 §6,
        # Decision 13 as amended — there is no per-thread resolve list).
        from o3.params import O3Params as P

        pres = c._next_train_presentation
        assert len(pres) == P.IssueWidth_Branch, (
            "the presentation is a single machine-wide array of exactly "
            "IssueWidth_Branch shared slots"
        )
        filled = [s for s in pres if s.valid]
        assert len(filled) == 1, (
            "gate-3 regression: an older branch's resolve was dropped "
            "by the violation's squash"
        )
        assert filled[0].tid == 0
        assert filled[0].resolve.bc_resolve_rob_idx == 5


class TestOldestWinsSelection:
    def _run_both_slots(self, branch_rob_idx, lsq_rob_idx):
        h, c, rob, _, _, _ = make_commit()
        _peek(rob, branch_rob_idx)
        resp = _window_resp()
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        acked = []
        c.violation_ack.method = lambda tid: acked.append(tid)
        c.violation_ack.rdy.method = lambda: True
        from o3.interfaces.iew_commit_ifc import (
            IEWCommitBranchSquash,
            IEWCommitLsqSquash,
            IEWToCommitReq,
        )

        req = IEWToCommitReq()
        req.ic_squash_branch[0] = IEWCommitBranchSquash(
            seqnum=20,
            tid=0,
            next_pc=0x5000,
            branch_taken=True,
            rob_idx=branch_rob_idx,
            sre_id=0,
        )
        req.ic_squash_lsq[0] = IEWCommitLsqSquash(
            seqnum=10,
            tid=0,
            next_pc=0x2000,
            rob_idx=lsq_rob_idx,
            sre_id=0,
            kind="violation",
        )
        c.iew_from(req)
        h.sim_tick()
        return c, acked

    def test_lsq_older_wins_branch_subsumed(self):
        # LSQ eff boundary = pos(6)-1 = 15; branch boundary = pos(7) = 17.
        c, acked = self._run_both_slots(branch_rob_idx=7, lsq_rob_idx=6)
        assert c.get_bc_squash(0) is True
        # Enacted = the violation: refetch at the load's PC, boundary
        # seqnum = load seqnum - 1 (include), NO corrective.
        assert c.get_bc_commit_pc(0) == 0x2000
        assert c.get_bc_mispredict_inst(0) is None
        assert acked == [0]

    def test_branch_older_wins_violation_subsumed_but_acked(self):
        # Branch boundary = pos(5) = 15; LSQ eff = pos(7)-1 = 16.
        c, acked = self._run_both_slots(branch_rob_idx=5, lsq_rob_idx=7)
        assert c.get_bc_squash(0) is True
        # Enacted = the corrective: redirect to the branch target, the
        # corrective is emitted...
        assert c.get_bc_commit_pc(0) == 0x5000
        assert c.get_bc_mispredict_inst(0) is not None
        # ...and the subsumed violation STILL fires its ack (only the
        # ack clears LQCore's sticky violation state).
        assert acked == [0]


class TestMachineWidePresentation:
    """§6 presentation form: ONE machine-wide array of exactly
    IssueWidth_Branch shared slots (not a per-thread list), filled by
    the round-robin arbiter from the per-thread backlogs."""

    def test_idle_presentation_is_one_empty_shared_array(self):
        from o3.params import O3Params as P

        h, c, rob, _, _, _ = make_commit()
        resp = make_rob_resp(youngest_seqnum=[0])
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        h.sim_tick()
        pres = c._next_train_presentation
        assert len(pres) == P.IssueWidth_Branch
        assert all(not s.valid for s in pres)

    def test_round_robin_alternates_first_served_thread(self):
        from o3.params import O3Params as P

        h, c, rob, _, _, _ = make_commit(max_threads=2)
        resp = make_rob_resp(youngest_seqnum=[0, 0], max_threads=2)
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # Seed both threads' backlogs with two ASSEMBLED entries each
        # (assembly is not under test here — the arbiter's fill of the
        # shared slots is).  Both the _state_ and _next_ mirrors are
        # seeded: the harness's sim_tick commits _next_ into _state_
        # at the tick edge before up_commit re-seeds _next_ from
        # _state_, so a _state_-only seed would be overwritten by the
        # stale _next_ mirror first.
        for _tid, _idxs in ((0, (10, 11)), (1, (20, 21))):
            _entries = [
                (True, _resolve(_i, tid=_tid)) for _i in _idxs
            ]
            c._state_resolve_backlog[_tid] = list(_entries)
            c._next_resolve_backlog[_tid] = list(_entries)
        # Cycle 1: the arbiter starts at thread 0 and fills both shared
        # slots from thread 0's backlog, each slot carrying its tid...
        h.sim_tick()
        pres = c._next_train_presentation
        assert len(pres) == P.IssueWidth_Branch
        assert [s.tid for s in pres if s.valid] == [0, 0]
        assert [
            s.resolve.bc_resolve_rob_idx for s in pres if s.valid
        ] == [10, 11]
        # ...and the arbiter advances past the last thread served, so
        # cycle 2 serves thread 1 — the round-robin fairness the
        # amendment requires (a fixed tid order would starve thread 1
        # whenever thread 0's backlog is non-empty).
        h.sim_tick()
        pres = c._next_train_presentation
        assert [s.tid for s in pres if s.valid] == [1, 1]
        assert [
            s.resolve.bc_resolve_rob_idx for s in pres if s.valid
        ] == [20, 21]
