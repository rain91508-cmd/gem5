"""ADR-0057 §6 point 2 (2026-11-26): release invalidation of the BAC
training buffer.

The rule: when a BB history row is released, any buffered training
anchored to that row is invalidated AT RELEASE TIME — the BPU records
freed rows as held state at its two release sites (commit catch-up
release, squash truncation) and BAC pulls the record at the head of
its resolve leg, BEFORE the drain, removing named entries into the
stale census class.

Why the drain-time reachability check is not enough (the bug this
closes): a freed slot can be REALLOCATED and finalized ~2 cycles
after the free, inside a buffered entry's residence.  Reachability
then reads True again — for a DIFFERENT row — and the stale entry
would train under the new row's context, silently.  The stub's
reachability below has exactly that blindness (any non-negative row
reads reachable), so test (ii) fails on a BAC without the pull: the
entry is delivered.  With the pull it is removed at the pull and
never delivered.

The census identity (v) is asserted at the end of every test:
    presented == filtered_at_bac + drop_oldest + drop_arrival
                 + stale_drop + delivered + buffered_now.
"""

from o3.interfaces.backward_ctrl_ifc import (
    BcMispredictInst,
    BranchResolve,
    CommitInfo,
    TrainPresentationSlot,
)
from o3.bpred_unit_v2_cl import TrainFilterOwed
from o3.params import O3Params as P
from test_bac_v2_cl import cycle, make_bac_v2, make_tick_req

_COUNTER_ONLY = TrainFilterOwed(
    counter_write_owed=True,
    install_owed=False,
    tage_work_owed=False,
)


def _resolve_row(rob_idx, bb_idx, pc, mispredict=False):
    return BranchResolve(
        bc_resolve_valid=True,
        bc_resolve_tid=0,
        bc_resolve_rob_idx=rob_idx,
        bc_resolve_bb_idx=bb_idx,
        bc_resolve_pc=pc,
        bc_resolve_inst_size=1,
        bc_resolve_taken=False,
        bc_resolve_target=0,
        bc_resolve_branch_type=0,
        bc_resolve_mispredict=mispredict,
    )


def _req(*resolves):
    assert len(resolves) <= P.IssueWidth_Branch
    slots = [
        TrainPresentationSlot(
            valid=True, tid=r.bc_resolve_tid, resolve=r
        )
        for r in resolves
    ]
    while len(slots) < P.IssueWidth_Branch:
        slots.append(TrainPresentationSlot())
    return make_tick_req(
        commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        train_presentation=slots,
    )


def _buffer_rob_idx(dut):
    return [ev.bc_resolve_rob_idx for ev, _ in dut._next_train_buffer[0]]


def _assert_census_identity(dut):
    census = dut.get_train_census()
    assert census["presented"] == (
        census["filtered_at_bac"]
        + census["drop_oldest"]
        + census["drop_arrival"]
        + census["stale_drop"]
        + census["delivered"]
        + census["buffered_now"]
    )


def _age_order(tid, bb_idx, pc, bound_bb_idx, bound_pc):
    if bb_idx == bound_bb_idx:
        return bound_pc is None or pc <= bound_pc
    return bb_idx < bound_bb_idx


def _squash_cycle_req(anchor_bb, misp_pc, resolves=()):
    assert len(resolves) <= P.IssueWidth_Branch
    slots = [
        TrainPresentationSlot(
            valid=True, tid=r.bc_resolve_tid, resolve=r
        )
        for r in resolves
    ]
    while len(slots) < P.IssueWidth_Branch:
        slots.append(TrainPresentationSlot())
    return make_tick_req(
        commit_info=[
            CommitInfo(
                pc=0x9000,
                mispredictInst=BcMispredictInst(
                    bc_misp_inst_pc=misp_pc,
                    bc_misp_inst_size=4,
                ),
            )
        ],
        bc_commit_squash=[True],
        bc_bb_idx=[anchor_bb],
        train_presentation=slots,
    )


class TestCatchupReleaseInvalidation:
    def test_released_row_entry_invalidated_at_pull_never_delivered(
        self,
    ):
        """(i) An entry whose row is catch-up-released while it sits
        in the buffer is removed at the pull (stale class) and never
        delivered; its buffer neighbour is untouched and drains."""
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,  # entries stay resident
            }
        )
        cycle(dut, _req(_resolve_row(1, 3, 0x2300)))
        cycle(dut, _req(_resolve_row(2, 4, 0x2400)))
        assert _buffer_rob_idx(dut) == [1, 2]

        # The BPU's catch-up release frees row 3; the held record
        # names it.  The skid frees in the same cycle: the pull runs
        # BEFORE the drain, so entry 1 is already gone and only
        # entry 2 can be delivered.
        dut.bpu.script(released_rows_record={3}, resolve_rdy=True)
        cycle(dut, _req())
        census = dut.get_train_census()
        assert census["stale_drop"] == 1
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [2]
        assert _buffer_rob_idx(dut) == []
        # One more cycle: nothing reappears, nothing else is counted.
        cycle(dut, _req())
        census = dut.get_train_census()
        assert census["stale_drop"] == 1
        assert census["delivered"] == 1
        _assert_census_identity(dut)


class TestFreedAndReallocated:
    def test_stale_entry_does_not_train_under_the_reallocated_row(
        self,
    ):
        """(ii) Freed-AND-reallocated: row 3 is freed, the slot is
        reallocated and finalized as a new row — reachability reads
        True again (the stub, like the real check, cannot tell the
        new row from the old).  Only the release record can kill the
        entry.  On a BAC without the pull this test FAILS: the drain
        delivers the stale entry against the live-looking row."""
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
            }
        )
        cycle(dut, _req(_resolve_row(1, 3, 0x2300)))
        assert _buffer_rob_idx(dut) == [1]

        # Release + realloc + finalize of slot 3, all while the entry
        # resides.  The record names row 3; reachability stays True
        # throughout (the stub default), standing in for the
        # reallocated row.
        dut.bpu.script(released_rows_record={3}, resolve_rdy=True)
        cycle(dut, _req())
        cycle(dut, _req())
        census = dut.get_train_census()
        assert dut.bpu.resolve_calls == []
        assert census["stale_drop"] == 1
        assert census["delivered"] == 0
        assert _buffer_rob_idx(dut) == []
        _assert_census_identity(dut)


class TestAnchorSurvivesItsSquash:
    def test_anchor_entry_not_invalidated_by_truncation_record(self):
        """(iii) The squashing branch's own entry sits AT the bound;
        its anchor row is NOT released by the squash (the truncation
        frees strictly-younger rows), so the record pulled after the
        squash names only younger rows and the own entry survives to
        drain after its corrective."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "not_younger_hook": _age_order,
            }
        )
        dut.set_status(0, BACStatusV2.Running)
        own = _resolve_row(7, 2, 0x2200, mispredict=True)
        cycle(
            dut,
            _squash_cycle_req(
                anchor_bb=2, misp_pc=0x2200, resolves=(own,)
            ),
        )
        assert len(dut.bpu.squash_calls) == 1
        assert _buffer_rob_idx(dut) == [7]

        # The BPU's truncation record for that squash: rows 3 and 4
        # (strictly younger than the anchor) — never row 2.
        dut.bpu.script(released_rows_record={3, 4})
        cycle(dut, _req())
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [7]
        census = dut.get_train_census()
        assert census["stale_drop"] == 0
        assert census["delivered"] == 1
        _assert_census_identity(dut)


class TestTruncationOverlapNoDoubleCount:
    def test_precleared_entries_are_absent_for_the_pull(self):
        """(iv) Decision 15's selective clear removes the younger
        entries at squash issue (stale class).  When the truncation's
        release record is pulled a cycle later, those entries are
        simply absent — the pull must not count them a second time."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
                "not_younger_hook": _age_order,
            }
        )
        dut.set_status(0, BACStatusV2.Running)
        cycle(dut, _req(_resolve_row(1, 1, 0x2100)))
        cycle(dut, _req(_resolve_row(2, 2, 0x2200)))
        cycle(dut, _req(_resolve_row(3, 3, 0x2300)))
        assert _buffer_rob_idx(dut) == [1, 2, 3]

        # Squash at (row 2, 0x2200): the clear takes row 3's entry.
        cycle(dut, _squash_cycle_req(anchor_bb=2, misp_pc=0x2200))
        census = dut.get_train_census()
        assert census["stale_drop"] == 1
        assert _buffer_rob_idx(dut) == [1, 2]

        # The truncation record for the same squash names row 3.
        # Pulling it changes nothing: no second stale count, and the
        # survivors still drain in order.
        dut.bpu.script(released_rows_record={3}, resolve_rdy=True)
        cycle(dut, _req())
        cycle(dut, _req())
        census = dut.get_train_census()
        assert census["stale_drop"] == 1
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [1, 2]
        _assert_census_identity(dut)
