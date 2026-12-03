"""ADR-0057 train-path completion directed tests (2026-11-26):
(A) the END-TO-END RIDE-ALONG — the winning squash's mispredict
training rides the squash beat to BAC and stays on the squash path to
the BPU, never entering the train buffer; (B) POINT 1 for the ordinary
stream — eviction victim = oldest by ALLOCATION POSITION among
evictable residents, and an arrival that can displace nothing is
dropped in the new `drop_arrival` census class.

Census identity asserted across all tests (six terms; `buffered_now`
includes the companion residence — hold slot + riding pending entry):
    presented == filtered_at_bac + drop_oldest + drop_arrival
                 + stale_drop + delivered + buffered_now.

The companion arrives on `bc_train_companion[tid]` of the tick
request, on the same beat as `bc_commit_squash[tid]` — the corrective
arm (mispredictInst set) or the fence-bulk arm (mispredictInst None,
the carrier for a companion absorbed by SquashAfterPending at
Commit).
"""

from o3.bac_v2_cl import SQUASH_TYPE_BULK, SQUASH_TYPE_CORRECTIVE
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
_INSTALL_OWED = TrainFilterOwed(
    counter_write_owed=False,
    install_owed=True,
    tage_work_owed=False,
)
_NOTHING_OWED = TrainFilterOwed(
    counter_write_owed=False,
    install_owed=False,
    tage_work_owed=False,
)


def _resolve(rob_idx, bb_idx=3, pc=None, mispredict=False, alloc_pos=0,
             tid=0):
    return BranchResolve(
        bc_resolve_valid=True,
        bc_resolve_tid=tid,
        bc_resolve_rob_idx=rob_idx,
        bc_resolve_bb_idx=bb_idx,
        bc_resolve_pc=0x2000 + 4 * rob_idx if pc is None else pc,
        bc_resolve_inst_size=1,
        bc_resolve_taken=False,
        bc_resolve_target=0,
        bc_resolve_branch_type=0,
        bc_resolve_mispredict=mispredict,
        bc_resolve_alloc_pos=alloc_pos,
    )


def _empty_req(nt=1):
    return make_tick_req(
        commit_info=[
            CommitInfo(pc=0x2000, mispredictInst=None)
            for _ in range(nt)
        ],
        **(
            {}
            if nt == 1
            else {
                "bc_commit_squash": [False] * nt,
                "bc_bb_idx": [0] * nt,
                "bc_commit_bb_idx": [None] * nt,
                "bc_serialize_after_squash": [False] * nt,
                "bc_train_companion": [None] * nt,
                "bc_committed_pc": [0] * nt,
            }
        ),
    )


def _companion_req(companion, anchor_bb=3, bulk=False, nt=1, tid=0):
    """One tick whose commit-squash beat for `tid` carries `companion`.

    Corrective arm by default (mispredictInst set, anchor = the
    branch's own row); `bulk=True` builds the fence-bulk arm
    (mispredictInst None) that carries an absorbed companion.
    """
    cis = [CommitInfo(pc=0x2000, mispredictInst=None) for _ in range(nt)]
    cis[tid] = CommitInfo(
        pc=0x9000,
        mispredictInst=(
            None
            if bulk
            else BcMispredictInst(
                bc_misp_inst_pc=companion.bc_resolve_pc,
                bc_misp_inst_size=4,
            )
        ),
    )
    squash = [False] * nt
    squash[tid] = True
    bb = [0] * nt
    bb[tid] = anchor_bb
    comps = [None] * nt
    comps[tid] = companion
    return make_tick_req(
        commit_info=cis,
        bc_commit_squash=squash,
        bc_bb_idx=bb,
        bc_train_companion=comps,
    )


def _present_req(*resolves):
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


def _assert_census_identity(dut):
    census = dut.get_train_census()
    assert census["presented"] == (
        census["filtered_at_bac"]
        + census["drop_oldest"]
        + census["drop_arrival"]
        + census["stale_drop"]
        + census["delivered"]
        + census["buffered_now"]
    ), census


def _buffer_rob_idx(dut, tid=0):
    return [ev.bc_resolve_rob_idx for ev, _ in dut._next_train_buffer[tid]]


class TestRideAlongDelivery:
    def test_delivered_in_tick_after_its_squash_never_before(self):
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _COUNTER_ONLY}
        )
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        # The carrying beat: the squash issues THIS cycle (priority,
        # Decision 15) — and the companion is NOT delivered in the
        # squash's own tick (C2: delivery is keyed to the pass AFTER
        # the squash's issue).
        cycle(dut, _companion_req(comp, anchor_bb=3))
        assert len(dut.bpu.squash_calls) == 1
        assert dut.bpu.squash_calls[0].bpu_squash_type == (
            SQUASH_TYPE_CORRECTIVE
        )
        assert dut.bpu.resolve_calls == []
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["delivered"] == 0
        # The companion resides in the HOLD (counted in buffered_now),
        # never in the train buffer.
        assert dut._next_train_companion_hold[0] is comp
        assert _buffer_rob_idx(dut) == []
        assert census["buffered_now"] == 1
        _assert_census_identity(dut)
        # Next tick: delivered, ahead of any buffer drain.
        cycle(dut, _empty_req())
        assert len(dut.bpu.resolve_calls) == 1
        assert dut.bpu.resolve_calls[0] is comp
        census = dut.get_train_census()
        assert census["delivered"] == 1
        assert census["buffered_now"] == 0
        _assert_census_identity(dut)

    def test_backpressured_squash_companion_waits_issue_unimpeded(self):
        # C7/decoupling direction: the squash's issue timing is
        # exactly the pre-existing retry timing — the companion waits
        # with it and never delays or advances it.
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "squash_rdy": False,
            }
        )
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        # Back-pressured: nothing issued, companion riding the
        # pending entry (counted in buffered_now).
        assert dut.bpu.squash_calls == []
        assert dut.bpu.resolve_calls == []
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["buffered_now"] == 1
        assert dut._next_pending_squash[0][5] is comp
        _assert_census_identity(dut)
        # Still back-pressured: the retry fails again; nothing moves.
        cycle(dut, _empty_req())
        assert dut.bpu.squash_calls == []
        assert dut.bpu.resolve_calls == []
        _assert_census_identity(dut)
        # The BPU frees up: the retry issues on the ordinary retry
        # schedule (this tick's P0a) — and the companion is STILL not
        # delivered in the issue tick (C2 covers the retry path too).
        dut.bpu.script(squash_rdy=True)
        cycle(dut, _empty_req())
        assert len(dut.bpu.squash_calls) == 1
        assert dut.bpu.resolve_calls == []
        assert dut._next_train_companion_hold[0] is comp
        _assert_census_identity(dut)
        # The tick after issue: delivered.
        cycle(dut, _empty_req())
        assert len(dut.bpu.resolve_calls) == 1
        assert dut.bpu.resolve_calls[0] is comp
        census = dut.get_train_census()
        assert census["delivered"] == 1
        assert census["buffered_now"] == 0
        _assert_census_identity(dut)

    def test_companion_on_fence_bulk_beat_rides_and_delivers(self):
        # C6(ii) at BAC: the absorbed winner's companion arrives on
        # the fence's BULK beat (no mispredictInst) — same receipt,
        # same hold, same delivery.
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _COUNTER_ONLY}
        )
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3, bulk=True))
        assert len(dut.bpu.squash_calls) == 1
        assert dut.bpu.squash_calls[0].bpu_squash_type == SQUASH_TYPE_BULK
        assert dut.bpu.resolve_calls == []
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["buffered_now"] == 1
        _assert_census_identity(dut)
        cycle(dut, _empty_req())
        assert len(dut.bpu.resolve_calls) == 1
        assert dut.bpu.resolve_calls[0] is comp
        _assert_census_identity(dut)

    def test_companion_has_priority_over_buffer_drain(self):
        # A6(2): drain selection tries the awaiting companion BEFORE
        # the train buffer.
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
            }
        )
        cycle(dut, _present_req(_resolve(1)))
        assert _buffer_rob_idx(dut) == [1]
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        assert dut._next_train_companion_hold[0] is comp
        dut.bpu.script(resolve_rdy=True)
        cycle(dut, _empty_req())
        # Companion first, then the buffered entry (the stub's rdy is
        # level-scripted; the one-per-cycle skid discipline is the
        # BPU's own rdy contract — the pin here is the ORDER).
        assert [
            r.bc_resolve_rob_idx for r in dut.bpu.resolve_calls
        ] == [10, 1]
        census = dut.get_train_census()
        assert census["presented"] == 2
        assert census["delivered"] == 2
        assert census["buffered_now"] == 0
        _assert_census_identity(dut)

    # NOTE: the two-threads-in-one-cycle pin lives at COMMIT level
    # (test_commit_adr0057_ride_along.py): two winners in one cycle
    # both extract and both beats carry companions.  It is not
    # repeated here because BAC's real FTQ child accepts only one
    # clear per cycle (cfg_max_clears_per_cycle=1) — two same-cycle
    # thread squashes overflow it for reasons unrelated to the
    # ride-along (the production configuration is MaxThreads=1, and
    # BAC's receipt/hold/delivery legs are per-thread, each pinned
    # by the tests above).


class TestRideAlongReceiptDispositions:
    def test_owing_nothing_companion_filtered_at_receipt(self):
        # C4: the narrow owing-nothing mispredict configuration
        # (non-TAGE, conditional, mispredicted not-taken, not
        # resident) — the filter drop at receipt is exact: counted,
        # no hold entry, never delivered.
        def _hook(ev):
            if ev.bc_resolve_rob_idx == 10:
                return _NOTHING_OWED
            return _COUNTER_ONLY

        dut = make_bac_v2(bpu_script={"filter_query_hook": _hook})
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        assert len(dut.bpu.squash_calls) == 1
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["filtered_at_bac"] == 1
        assert census["buffered_now"] == 0
        assert dut._next_train_companion_hold[0] is None
        _assert_census_identity(dut)
        cycle(dut, _empty_req())
        assert dut.bpu.resolve_calls == []
        assert dut.get_train_census()["delivered"] == 0
        _assert_census_identity(dut)

    def test_merge_dropped_companion_is_stale_counted(self):
        # A carrying beat that merges into an already-pending commit
        # squash is never issued and never buffered; its companion is
        # stale-counted (its branch is inside the outstanding
        # squash's kill window), keeping the identity exact.
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "squash_rdy": False,
            }
        )
        # First beat (no companion) occupies the pending slot.
        plain = _companion_req(
            _resolve(9, bb_idx=3, pc=0x2200, mispredict=True),
            anchor_bb=3,
        )
        plain.bc_train_companion = [None]
        cycle(dut, plain)
        assert dut._next_pending_squash[0] is not None
        # Second beat carries a companion: merge-dropped.
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["stale_drop"] == 1
        assert census["buffered_now"] == 0
        assert dut.bpu.resolve_calls == []
        _assert_census_identity(dut)


class TestRideAlongReleaseInvalidation:
    def test_held_companion_invalidated_by_release_record(self):
        # A6(1): the point-2 pull applies to the hold — a companion
        # whose row the record names is stale-counted, never
        # delivered (the freed-and-reallocated blindness applies to
        # the hold exactly as to the buffer).
        dut = make_bac_v2(
            bpu_script={"filter_query_hook": lambda ev: _COUNTER_ONLY}
        )
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        assert dut._next_train_companion_hold[0] is comp
        dut.bpu.released_rows_record.add(3)
        cycle(dut, _empty_req())
        assert dut.bpu.released_rows_record == set()  # consumed
        assert dut.bpu.resolve_calls == []
        census = dut.get_train_census()
        assert census["presented"] == 1
        assert census["stale_drop"] == 1
        assert census["delivered"] == 0
        assert census["buffered_now"] == 0
        _assert_census_identity(dut)

    def test_riding_companion_invalidated_by_release_record(self):
        # The same pull reaches a companion still RIDING its
        # back-pressured squash: the training is invalidated, the
        # squash itself is untouched and still issues later.
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "squash_rdy": False,
            }
        )
        comp = _resolve(10, bb_idx=3, pc=0x2300, mispredict=True)
        cycle(dut, _companion_req(comp, anchor_bb=3))
        assert dut._next_pending_squash[0][5] is comp
        dut.bpu.released_rows_record.add(3)
        cycle(dut, _empty_req())
        census = dut.get_train_census()
        assert census["stale_drop"] == 1
        assert census["buffered_now"] == 0
        # The squash entry survives, companion-less.
        assert dut._next_pending_squash[0] is not None
        assert dut._next_pending_squash[0][5] is None
        _assert_census_identity(dut)
        dut.bpu.script(squash_rdy=True)
        cycle(dut, _empty_req())
        assert len(dut.bpu.squash_calls) == 1
        cycle(dut, _empty_req())
        assert dut.bpu.resolve_calls == []
        assert dut.get_train_census()["delivered"] == 0
        _assert_census_identity(dut)


class TestPoint1VictimAndArrival:
    def test_victim_is_oldest_by_alloc_position_not_arrival(self):
        # Arrival-order inversion (completion skew): entries arrive
        # youngest-position-first.  The victim on enqueue-to-full
        # must be the oldest BY POSITION (rob 4, pos 10), not the
        # first arrival (rob 1, pos 40).
        dut = make_bac_v2(
            bpu_script={
                "filter_query_hook": lambda ev: _COUNTER_ONLY,
                "resolve_rdy": False,
            }
        )
        cycle(dut, _present_req(_resolve(1, alloc_pos=40),
                                _resolve(2, alloc_pos=30)))
        cycle(dut, _present_req(_resolve(3, alloc_pos=20),
                                _resolve(4, alloc_pos=10)))
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        cycle(dut, _present_req(_resolve(5, alloc_pos=50)))
        census = dut.get_train_census()
        assert census["drop_oldest"] == 1
        assert census["drop_arrival"] == 0
        assert _buffer_rob_idx(dut) == [1, 2, 3, 5]
        _assert_census_identity(dut)

    def test_drop_arrival_covers_counter_only_and_pinned_arrivals(self):
        # B3: at an all-pinned buffer, ANY arrival class that can
        # displace nothing is counted drop_arrival — a counter-only
        # arrival and an install-owed (pinned-class) arrival alike.
        def _hook(ev):
            if ev.bc_resolve_rob_idx == 6:
                return _INSTALL_OWED
            return _COUNTER_ONLY

        dut = make_bac_v2(
            bpu_script={"filter_query_hook": _hook, "resolve_rdy": False}
        )
        cycle(dut, _present_req(_resolve(1, mispredict=True),
                                _resolve(2, mispredict=True)))
        cycle(dut, _present_req(_resolve(3, mispredict=True),
                                _resolve(4, mispredict=True)))
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        cycle(dut, _present_req(_resolve(5)))
        census = dut.get_train_census()
        assert census["drop_arrival"] == 1
        assert census["drop_oldest"] == 0
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        cycle(dut, _present_req(_resolve(6)))
        census = dut.get_train_census()
        assert census["drop_arrival"] == 2
        assert census["drop_oldest"] == 0
        assert _buffer_rob_idx(dut) == [1, 2, 3, 4]
        _assert_census_identity(dut)
