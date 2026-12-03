"""ADR-0057 §6 directed tests (plan-set 2026-11-25, T-P6 + T-P8).

T-P8: the BAC training buffer — filter-query drop (counted), buffered
drain at 1/thread/cycle, drop-oldest on enqueue-to-full selecting only
unpinned counter-write-only entries, and the census identity
    presented == filtered_at_bac + drop_oldest + drop_arrival
                 + stale_drop + delivered + buffered_now.
(drop_arrival is the train-path completion's class for an arrival that
can displace nothing at an all-pinned buffer.)
T-P6: fault-pair pinning — mispredict entries are PINNED: they are
never drop-oldest victims; with an all-pinned full buffer the incoming
entry takes the counted drop instead.

Presentation form (Decision 13 as amended): the trainings arrive on
ONE machine-wide array of exactly IssueWidth_Branch shared slots —
`train_presentation` on the tick request — each occupied slot carrying
its owner tid.  There is no per-thread resolve list anywhere on the
path (CommitInfo carries none).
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
_NOTHING_OWED = TrainFilterOwed(
    counter_write_owed=False,
    install_owed=False,
    tage_work_owed=False,
)


def _resolve(rob_idx, mispredict=False, taken=False):
    return BranchResolve(
        bc_resolve_valid=True,
        bc_resolve_tid=0,
        bc_resolve_rob_idx=rob_idx,
        bc_resolve_bb_idx=3,
        bc_resolve_pc=0x2000 + 4 * rob_idx,
        bc_resolve_inst_size=1,
        bc_resolve_taken=taken,
        bc_resolve_target=0,
        bc_resolve_branch_type=0,
        bc_resolve_mispredict=mispredict,
    )


def _req(*resolves):
    """Build a tick request presenting `resolves` on the machine-wide
    train_presentation array: exactly IssueWidth_Branch shared slots,
    the given entries in the leading slots (each carrying its tid), the
    rest invalid."""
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


class TestMachineWidePresentationForm:
    def test_slots_are_one_shared_array_of_issue_width(self):
        req = _req(_resolve(1))
        # Exactly IssueWidth_Branch slots exist in the one array,
        # however much is presented.
        assert len(req.train_presentation) == P.IssueWidth_Branch
        slot = req.train_presentation[0]
        assert slot.valid is True
        assert slot.tid == 0  # the entry carries its owner tid
        assert slot.resolve.bc_resolve_rob_idx == 1
        assert all(
            not s.valid for s in req.train_presentation[1:]
        )
        # The per-thread record carries NO resolve list: the ruled form
        # has no per-tid presentation to fall back to.
        assert not hasattr(req.commit_info[0], "resolve")

    def test_foreign_tid_slot_is_not_intaken_by_this_thread(self):
        # The array is machine-wide: BAC's per-thread leg selects slots
        # by their tid.  A slot owned by another thread is not this
        # thread's intake (at MaxThreads=1 Commit never emits one; the
        # pin is on the selection rule, not on production).
        foreign = _resolve(9)
        foreign.bc_resolve_tid = 1
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _COUNTER_ONLY}
        )
        cycle(dut, _req(foreign))
        census = dut.get_train_census()
        assert census["presented"] == 0
        assert census["buffered_now"] == 0


def _buffer_rob_idx(dut):
    return [ev.bc_resolve_rob_idx for ev, _ in dut._next_train_buffer[0]]


class TestTP8FilterQuery:
    def test_owing_nothing_is_dropped_at_bac_counted(self):
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _NOTHING_OWED}
        )
        cycle(dut, _req(_resolve(1)))
        cycle(dut, _req())
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["filtered_at_bac"] == 1
        assert census["buffered_now"] == 0
        assert census["delivered"] == 0
        assert dut.bpu.resolve_calls == []

    def test_counter_owed_entry_buffers_and_drains(self):
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _COUNTER_ONLY}
        )
        cycle(dut, _req(_resolve(1), _resolve(2)))
        census = dut.get_train_census()
        assert census["presented"] == 2
        assert census["buffered_now"] == 2
        # Drain: one per cycle.
        cycle(dut, _req())
        assert len(dut.bpu.resolve_calls) == 1
        assert dut.bpu.resolve_calls[0].bc_resolve_rob_idx == 1
        cycle(dut, _req())
        assert len(dut.bpu.resolve_calls) == 2
        assert dut.bpu.resolve_calls[1].bc_resolve_rob_idx == 2
        # Census identity at quiescence.
        census = dut.get_train_census()
        assert census["buffered_now"] == 0
        assert census["presented"] == (
            census["filtered_at_bac"]
            + census["drop_oldest"]
            + census["drop_arrival"]
            + census["stale_drop"]
            + census["delivered"]
            + census["buffered_now"]
        )


class TestTP8DropOldest:
    def test_oldest_unpinned_is_the_victim(self):
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,  # no drain: the buffer fills
            }
        )
        for i in [1, 2, 3, 4]:
            cycle(dut, _req(_resolve(i)))
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        cycle(dut, _req(_resolve(5)))
        census = dut.get_train_census()
        assert census["drop_oldest"] == 1
        assert _buffer_rob_idx(dut) == [2, 3, 4, 5]


class TestTP6PinnedEntries:
    def test_mispredict_entries_are_never_victims(self):
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
            }
        )
        # [pinned A, unpinned B, pinned C, pinned D]
        cycle(dut, _req(_resolve(1, mispredict=True)))
        cycle(dut, _req(_resolve(2)))
        cycle(dut, _req(_resolve(3, mispredict=True)))
        cycle(dut, _req(_resolve(4, mispredict=True)))
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        # Enqueue-to-full: the victim is B (the only unpinned), not the
        # oldest entry A.
        cycle(dut, _req(_resolve(5)))
        census = dut.get_train_census()
        assert census["drop_oldest"] == 1
        assert _buffer_rob_idx(dut) == [1, 3, 4, 5]

    def test_all_pinned_full_buffer_drops_incoming(self):
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
            }
        )
        for i in [1, 2, 3, 4]:
            cycle(dut, _req(_resolve(i, mispredict=True)))
        cycle(dut, _req(_resolve(5, mispredict=True)))
        census = dut.get_train_census()
        # Train-path completion (B3): an arrival that can displace
        # nothing is counted in its OWN class (drop_arrival), not in
        # drop_oldest — nothing was evicted.
        assert census["drop_arrival"] == 1
        assert census["drop_oldest"] == 0
        # The four pinned entries survive intact.
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]


# ---------------------------------------------------------------------------
# Decision 15 (2026-11-25): squash in priority, selective buffer clear.
# The drain-or-flush gate (hold the squash while the older prefix drains)
# was experimentally falsified and is DELETED: a squash issues the cycle
# it arrives, and at issue the buffer loses exactly its younger-than-
# bound entries (stale class).  Rows in these tests are age ranks — a
# smaller bb_idx is an OLDER branch — and `_age_order` scripts the BPU
# ordering callee to that rank order (same row -> the pc test, as the
# real callee).
# ---------------------------------------------------------------------------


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


def _age_order(tid, bb_idx, pc, bound_bb_idx, bound_pc):
    if bb_idx == bound_bb_idx:
        return bound_pc is None or pc <= bound_pc
    return bb_idx < bound_bb_idx


def _squash_cycle_req(anchor_bb, misp_pc, resolves=()):
    """One tick presenting a P1 corrective squash (bound = the anchor
    row + the mispredicted branch's pc), plus any train presentation
    slots given."""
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


class TestTG1SquashInPriority:
    def test_squash_issues_in_arrival_cycle_with_buffered_prefix(self):
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,  # the buffer cannot drain
                "not_younger_hook": _age_order,
            }
        )
        dut.set_status(0, BACStatusV2.Running)
        # Two buffered entries OLDER than the coming squash's bound —
        # under the deleted gate, exactly these held the squash back.
        cycle(dut, _req(_resolve_row(1, 1, 0x2100)))
        cycle(dut, _req(_resolve_row(2, 2, 0x2200)))
        assert _buffer_rob_idx(dut) == [1, 2]
        assert dut.bpu.squash_calls == []
        # The squash arrives: it reaches the BPU in THIS cycle, and
        # nothing is parked in the retry slot.
        cycle(dut, _squash_cycle_req(anchor_bb=3, misp_pc=0x2300))
        assert len(dut.bpu.squash_calls) == 1
        assert dut.bpu.squash_calls[0].bpu_squash_bb_idx == 3
        assert dut._next_pending_squash[0] is None
        # The older entries were not cleared either — they are not
        # younger than the bound.
        assert _buffer_rob_idx(dut) == [1, 2]
        _assert_census_identity(dut)


class TestTG2SelectiveClear:
    def test_younger_cleared_older_and_at_boundary_kept(self):
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
                "not_younger_hook": _age_order,
            }
        )
        dut.set_status(0, BACStatusV2.Running)
        # Seed: older (row 1), at-boundary (row 2 at the bound pc),
        # younger (row 3).
        cycle(dut, _req(_resolve_row(1, 1, 0x2100)))
        cycle(dut, _req(_resolve_row(2, 2, 0x2200)))
        cycle(dut, _req(_resolve_row(3, 3, 0x2300)))
        assert _buffer_rob_idx(dut) == [1, 2, 3]
        # The middle branch's own corrective: bound = (row 2, 0x2200).
        cycle(dut, _squash_cycle_req(anchor_bb=2, misp_pc=0x2200))
        assert len(dut.bpu.squash_calls) == 1
        census = dut.get_train_census()
        # Exactly the younger entry is gone, in the stale class.
        assert census["stale_drop"] == 1
        assert _buffer_rob_idx(dut) == [1, 2]
        # The survivors drain in order once the skid frees.
        dut.bpu.script(resolve_rdy=True)
        cycle(dut, _req())
        cycle(dut, _req())
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [1, 2]
        census = dut.get_train_census()
        assert census["delivered"] == 2
        _assert_census_identity(dut)


class TestTG3OwnEntryDrainsAfterCorrective:
    def test_own_at_boundary_entry_survives_and_drains_after(self):
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "not_younger_hook": _age_order,
            }
        )
        dut.set_status(0, BACStatusV2.Running)
        # The squashing branch's own train rides the SAME cycle's
        # presentation as its corrective.
        own = _resolve_row(7, 2, 0x2200, mispredict=True)
        cycle(
            dut,
            _squash_cycle_req(
                anchor_bb=2, misp_pc=0x2200, resolves=(own,)
            ),
        )
        # The corrective issued this cycle.  The own train was NOT
        # delivered before it (it entered the buffer at intake, after
        # that cycle's drain) and was NOT cleared by it (it sits AT
        # the boundary).
        assert len(dut.bpu.squash_calls) == 1
        assert dut.bpu.resolve_calls == []
        assert _buffer_rob_idx(dut) == [7]
        census = dut.get_train_census()
        assert census["stale_drop"] == 0
        # It drains on a later cycle — after its corrective — and is
        # delivered exactly once.
        cycle(dut, _req())
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [7]
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["delivered"] == 1
        _assert_census_identity(dut)
