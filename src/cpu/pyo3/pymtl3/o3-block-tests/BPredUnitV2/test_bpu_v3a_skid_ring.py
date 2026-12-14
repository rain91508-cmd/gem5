"""BPredUnitV2CL — 2A.4' T3a: the accept skid widened to the bound.

Spec: BPredUnit_CL_v2_Block_Spec.md §1.8 (the in-flight window record and the
identity law), §3.9 (finalize strictly in order, one window per cycle; the kill
set "a commit squash or a resteer voids ALL in-flight windows"), §7.1
(`predict_latency` = 2 = the in-flight bound = the skid depth, `maxFTPerCycle` =
1 "asserted by BAC").  ADR: 0049 §8 (bound = latency x maxFTPerCycle, Little's
law, "skid buffer depth = bound", "a global squash clears the skid and all
in-flight records").
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md, sub-heading
"T3a — widen the accept skid to the bound", its six numbered mechanism points.

What each pin here is the evidence FOR
--------------------------------------
* The ring keeps `bound` records (point 1) — T1/T2a kept ONE latch per tid, so a
  latency of 2 had nowhere to live and `params.py` had to be lowered to 1.
* The refusal is an OCCUPANCY test on the pending-inclusive view (point 2), the
  same pattern `_can_cover_entry()` uses for `hist_is_full`/`chkpt_alloc.rdy`:
  the committed occupancy plus what this cycle's callee has already accepted.
  The pin below therefore proves the refusal fires while the committed ring is
  still EMPTY — reading `_state_inflight_occupancy` alone would over-accept.
* `maxFTPerCycle == 1` is ASSERTED, not assumed (point 3): a cycle carrying more
  than one accept mark per tid is counted in `accept_multift_cycles`.
* Finalize takes the HEAD, one emit per cycle, strictly in order, and a void
  empties the WHOLE ring and resets head + occupancy (point 4 — with depth > 1
  T2a's one-slot void is a bug that leaves younger windows alive, so the
  ring-wide kill travels WITH the widening, it is not an add-on).
* Visibility (point 5): a window is in the ring for `bound` cycles and BAC reads
  the COMMITTED record one cycle later, so a window's front-end cost is
  `predict_latency + 1`.  `test_a_window_is_due_after_predict_latency_cycles`
  counts those cycles instead of quoting them.

Why the multi-entry states are driven with same-cycle accepts
------------------------------------------------------------
At `maxFTPerCycle == 1` one window is accepted per cycle and one is emitted per
cycle, so the ring's STEADY-STATE occupancy is `bound - 1`: the widening shows
its depth only when accepts outrun emits.  Two things make that reachable in a
unit pin — a same-cycle pair of accepts (exactly the sequence the census of
point 3 exists to catch, and the reason the refusal must read the pending view),
and a stalled finalize, which is 2A.6's and not this package's.  The composed
run's own in-flight count DOES reach the bound, because an emitted record waits
one more cycle for BAC: that is `tools/diag/transport_census.py`'s
`peak windows_in_flight`, quoted in the package report.

Reading the ring: `_next_*` vs `_state_*`
-----------------------------------------
In CL mode `@update_ff` runs BEFORE `@update_once` inside a tick, so after
`sim_tick()` the `_next_*` view is the one THAT pass wrote while `_state_*`
still shows the pass before it.  Helpers below name which one they read;
`settle()` adds the extra tick a `_state_*` read needs.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpu_v2_transport_t1 import (  # noqa: E402
    SECOND,
    WBASE,
    accept,
    one_member,
    pending_allocs,
    pending_writes,
    settle,
)

THIRD = 0x1040  # the third aligned FT window (FT_SIZE = 32)


def build(bound=2, **over):
    """A BPredUnitV2CL with L2 armed at `bound` = `cfg_predict_latency`."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    cfg = dict(
        cfg_cpred_type="gshare",
        cfg_hist_depth=16,
        cfg_ghr_width=8,
        cfg_num_counters=256,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_ras_depth=8,
        cfg_l2_enable=True,
        cfg_predict_latency=bound,
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def occ(dut, tid=0):
    """The ring's occupancy as the LAST pass left it (`_next_*` view)."""
    return dut._next_inflight_occupancy[tid]


def ring_bases(dut, tid=0):
    """The `window_base` of every window in the ring, `_next_*` view."""
    return sorted(r.window_base for r in dut._next_inflight[tid] if r)


def state_ring_empty(dut, tid=0):
    """The ring empty in the COMMITTED view — the one the bound reads."""
    return (
        all(r is None for r in dut._state_inflight[tid])
        and all(a == 0 for a in dut._state_inflight_age[tid])
        and dut._state_inflight_occupancy[tid] == 0
    )


def next_ring_empty(dut, tid=0):
    """The ring empty in the view the last pass wrote."""
    return (
        all(r is None for r in dut._next_inflight[tid])
        and all(a == 0 for a in dut._next_inflight_age[tid])
        and dut._next_inflight_occupancy[tid] == 0
        and dut._next_inflight_head[tid] == 0
    )


def pending_empty(dut, tid=0):
    return all(
        r is None for r in dut._pending_inflight[tid]
    ) and dut._pending_inflight_count[tid] == 0


class TestT3aRingHoldsTheBound:
    """Mechanism points 1 and 4: `bound` slots, head-first, one emit per cycle."""

    def test_the_ring_is_sized_from_the_bound_not_from_a_literal(self):
        for bound in (1, 2, 3):
            dut = build(bound=bound)
            assert dut._cfg_inflight_bound == bound, (
                "§7.1/S18: bound == predict_latency x maxFTPerCycle"
            )
            assert len(dut._state_inflight[0]) == bound
            assert len(dut._next_inflight[0]) == bound
            assert len(dut._next_inflight_age[0]) == bound
            assert len(dut._pending_inflight[0]) == bound, (
                "point 1: fixed-size slots per tid, sized at construct time "
                "from the configuration — no dynamic allocation, no literal 2"
            )

    def test_two_distinct_windows_travel_independently_together(self):
        """The property T2a could not express: two windows alive at once."""
        dut = build(bound=2)
        assert accept(dut, WBASE, one_member()).accepted is True
        assert accept(dut, SECOND, one_member()).accepted is True
        dut.sim_tick()  # promote both: nothing is due yet at bound 2
        assert occ(dut) == 2, (
            "the ring HOLDS TWO windows — at bound 1 that is unreachable, and "
            "it is exactly what T3a exists to change"
        )
        assert ring_bases(dut) == [WBASE, SECOND]
        assert dut._next_finalize_count == 0, (
            "one emit per cycle: the second window does not ride out with the "
            "first, and neither is due before its own cycle"
        )

    def test_finalize_takes_the_head_first_and_the_tail_next(self):
        """§3.9 "strictly in order": the ring is a FIFO, not a stack."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())  # the OLDEST
        accept(dut, SECOND, one_member())  # the youngest
        dut.sim_tick()  # both admitted, age 1: nothing due
        dut.sim_tick()  # the head ages to `bound` and is emitted; tail stays
        assert dut._next_finalized[0].window_base == WBASE, (
            "the HEAD was emitted, not the tail — accept order is emit order"
        )
        assert occ(dut) == 1, "the tail is still in flight"
        assert ring_bases(dut) == [SECOND]
        assert dut.finalized_record(0) is None, (
            "point 5: the record reaches the `_state_*` view BAC reads only at "
            "the NEXT edge — that is the +1 of `predict_latency + 1`"
        )
        dut.sim_tick()
        assert dut.finalized_record(0).window_base == WBASE
        assert dut._next_finalized[0].window_base == SECOND, (
            "ONE record per cycle: the tail follows the head in the cycle "
            "after it, it neither overtakes nor arrives with it"
        )
        dut.sim_tick()
        assert dut.finalized_record(0).window_base == SECOND
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (2, 2)
        assert perf["provisional_alloc"] == 0

    def test_a_window_is_due_after_predict_latency_cycles(self):
        """Point 5's first half: the ring holds a window `bound` cycles."""
        for bound in (1, 2, 3):
            dut = build(bound=bound)
            accept(dut, WBASE, one_member())
            emitted_at = None
            for n in range(1, bound + 4):
                dut.sim_tick()
                if dut._next_finalize_count > 0:
                    emitted_at = n
                    break
            assert emitted_at == bound, (
                f"bound {bound}: the window finalized in cycle {emitted_at}. "
                "The ring's depth IS the latency — a window becomes due "
                "exactly `predict_latency` cycles after it is accepted"
            )

    def test_an_empty_cycle_emits_nothing(self):
        """With no accept in flight the ring cannot invent a record."""
        dut = build(bound=2)
        settle(dut, ticks=4)
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (0, 0)
        assert occ(dut) == 0


class TestT3aBoundRefusal:
    """Point 2: the occupancy bound, read on the PENDING-INCLUSIVE view.

    2A.6 consolidation rewrote the three pins below from "refuses" to "raises".
    A refusal was a tolerant path: it let a caller that never consulted §1.8's
    `ready` keep running with the violation buried in a census.  Now the bound has
    ONE predicate (`_ready_now`) and ONE surface: §1.8's `ready` IS
    `predict_ft_accept.rdy()` (BT3-A; the 2A.6 fold's surface, R20 waived),
    the callee past the bound is a protocol violation.  What the pins still
    measure is unchanged and is the part that protects the model: the raise
    happens before any lookup, push, RAS/iPred touch or allocation.
    """

    def test_the_bound_plus_one_th_accept_raises_side_effect_free(self):
        dut = build(bound=2)
        before_alloc = pending_allocs(dut)
        before_writes = pending_writes(dut)
        assert accept(dut, WBASE, one_member()).accepted is True
        assert accept(dut, SECOND, one_member()).accepted is True
        assert dut.predict_ft_accept.rdy() is False
        with pytest.raises(RuntimeError, match="while `predict_ft_accept.rdy\\(\\)` is False"):
            accept(dut, THIRD, one_member())
        assert pending_allocs(dut) == before_alloc, (
            "no lookup, no push, no allocation: the bound test is the FIRST "
            "thing the callee does"
        )
        assert pending_writes(dut) == before_writes
        assert all(
            r is None or r.window_base != THIRD
            for r in dut._pending_inflight[0]
        ), "the violating window left no record in the pending buffer"
        assert dut._pending_accept[0] == 2, "two marks, not three"
        assert dut._pending_predict[0] is None, (
            "a violation buffers no register effects either. NOTE: with the "
            "transport armed this slot is never written at all (the accept leg "
            "allocates nothing and `_do_finalize` returns its effects to "
            "`up_process`), so this arm can only fail if the callee starts "
            "buffering a record it has no row for. The arm that actually bites "
            "is the `(accept_count, finalize_count) == (2, 2)` equality below."
        )
        # bound accepts + one emit per cycle: draining both takes `bound`
        # cycles for the head plus one per further window.
        settle(dut, ticks=dut._cfg_inflight_bound + 2)
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (2, 2), (
            "the violating accept is neither an accept nor a finalize"
        )

    def test_the_bound_reads_the_pending_view_not_the_committed_one(self):
        """§3.9/T1 decision 2's precedent, made load-bearing.

        At the moment of the violation NOTHING is committed: both windows are
        still in the same-cycle pending buffer, so a bound test that read
        `_state_inflight_occupancy` alone would have accepted a third window and
        over-filled the ring.
        """
        dut = build(bound=2)
        assert dut._state_inflight_occupancy[0] == 0
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        assert dut._state_inflight_occupancy[0] == 0, (
            "still nothing committed — the whole bound lives in the pending view"
        )
        assert dut._pending_inflight_count[0] == 2
        assert dut.predict_ft_accept.rdy() is False, (
            "R20: the port's own guard sees the same pending-inclusive view "
            "`predict_ft_accept.rdy()` is the guard for"
        )
        assert dut.predict_ft_accept.rdy() is False
        with pytest.raises(RuntimeError, match="over-accept|predict_ft_accept.rdy"):
            accept(dut, THIRD, one_member())
        # And the ring really cannot be over-filled: promoting this cycle's
        # accepts lands exactly `bound` records, never `bound + 1`.
        dut.sim_tick()
        assert occ(dut) == 2

    def test_accept_up_to_the_bound_in_one_cycle_cannot_over_accept(self):
        """The arithmetic, at every configured depth: exactly `bound` accepts,
        then the next call raises rather than being declined."""
        for bound in (1, 2, 3):
            dut = build(bound=bound)
            for i in range(bound):
                assert accept(dut, WBASE + 0x20 * i, one_member()).accepted
            assert dut.predict_ft_accept.rdy() is False, (
                f"bound {bound}: `ready` still asserts with the ring full"
            )
            with pytest.raises(RuntimeError):
                accept(dut, WBASE + 0x20 * bound, one_member())
            assert dut._pending_inflight_count[0] == bound, (
                f"bound {bound}: the ring holds {dut._pending_inflight_count[0]} "
                "— it admitted more than its depth, or the raise let a window in"
            )


class TestT3aVoidEmptiesTheRing:
    """Point 4's kill set: a void clears a MULTI-ENTRY ring."""

    def test_a_void_clears_every_window_in_a_two_entry_ring(self):
        """T2a's one-slot void, run against a ring of two, is the bug this pins.

        A squash flushes the FTQ, so ANY window still in flight would re-insert
        a dead path once it aged out.  Neither may emit, and the ring must come
        back genuinely empty — slots, ages, head cursor and occupancy together,
        not just a count set to zero.
        """
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        dut.sim_tick()
        assert occ(dut) == 2, "the ring holds two"

        dut.void_inflight(0)  # exactly what BAC's `_void_transport` calls
        dut.sim_tick()
        assert next_ring_empty(dut), (
            "the WHOLE ring is empty — a void that cleared one slot would "
            "leave the younger window alive here"
        )
        assert pending_empty(dut)
        assert dut._next_finalized[0] is None
        dut.sim_tick()
        assert state_ring_empty(dut), "and it stays empty in the committed view"
        assert dut.finalized_record(0) is None

        perf1 = dut.get_perf()
        assert perf1["finalize_count"] == 0, "the killed windows emitted nothing"
        # Give the ring the cycles it would have needed to drain on its own.
        settle(dut, ticks=4)
        perf2 = dut.get_perf()
        assert perf2["finalize_count"] == perf1["finalize_count"] == 0, (
            "NEITHER window ever emits: the older would have been due one cycle "
            "after the void and the younger one after that"
        )
        assert perf2["voided_count"] == 2, (
            "T3b ruling 2: the kill set discards them, so they are VOIDED, not "
            "finalized and not lost — this is the census term that lets the "
            "transport's law hold at bound > 1, where a squash always finds "
            "windows in flight"
        )
        assert perf2["accept_count"] == (
            perf2["finalize_count"] + perf2["voided_count"]
        ), "`accept == finalize + voided`: the two accepts are accounted for"
        assert perf2["alloc_total"] == 0, (
            "§3.9: no allocation rollback exists because a killed window never "
            "allocated — the pair is spent by finalize, which this pre-empted"
        )
        assert dut.finalized_record(0) is None

    def test_a_void_clears_a_COMMITTED_multi_entry_ring(self):
        """The kill set against a ring whose entries are in `_state_*`.

        `test_a_void_clears_every_window_in_a_two_entry_ring` voids while the
        batch is still in the views the promotion pass wrote.  This one lets the
        ring age into the REGISTERED state first (`bound + 1` cycles of depth for
        `bound` windows) and then kills it, so the clear must reach the committed
        slots, the ages, the occupancy AND the head cursor: leaving any of them
        behind lets a window of the dead path finalize one cycle later and
        re-insert into the FTQ the squash already flushed.
        """
        dut = build(bound=3)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        accept(dut, THIRD, one_member())
        dut.sim_tick()  # three admits, age 1: none due at bound 3
        assert occ(dut) == 3
        dut.sim_tick()  # the edge publishes all three; they age to 2, still none
        assert dut._state_inflight_occupancy[0] == 3, (
            "the ring is multi-entry in the COMMITTED view — what the bound and "
            "the void both have to empty"
        )
        assert dut.get_perf()["finalize_count"] == 0

        dut.void_inflight(0)
        dut.sim_tick()  # this is the pass in which the head would have been due
        assert next_ring_empty(dut)
        dut.sim_tick()
        assert state_ring_empty(dut)
        perf1 = dut.get_perf()
        assert perf1["finalize_count"] == 0, "nothing emitted at the void's edge"
        # Age alone would have made all three due by now: 3 windows, one per
        # cycle, all of them dead.
        settle(dut, ticks=5)
        perf2 = dut.get_perf()
        assert perf2["finalize_count"] == perf1["finalize_count"] == 0, (
            "NO window of the killed batch ever emits — a void that cleared one "
            "slot leaves the other two to age out into a flushed FTQ"
        )
        assert perf2["accept_count"] == 3, (
            "the accepts themselves are still counted: the kill set removes "
            "them from flight, it does not un-accept them"
        )
        assert perf2["voided_count"] == 3, (
            "and the census that balances them is `voided`: three committed "
            "windows died in the ring, none of them finalized"
        )
        assert perf2["accept_count"] == (
            perf2["finalize_count"] + perf2["voided_count"]
        )
        assert perf2["alloc_total"] == 0

    def test_a_void_also_kills_the_accepts_of_its_own_cycle(self):
        """Ordering is load-bearing: the void runs ahead of the promotion."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        dut.void_inflight(0)
        dut.sim_tick()
        assert pending_empty(dut) and next_ring_empty(dut), (
            "the accepts of the void's own cycle died with it — a void that "
            "only cleared the committed ring would promote them anyway"
        )
        settle(dut, ticks=4)
        assert dut.get_perf()["finalize_count"] == 0
        perf = dut.get_perf()
        assert perf["voided_count"] == 2, (
            "the pending accepts counted here are the term RULING 2 says "
            "`accept == finalize` could never carry: they were accepted, they "
            "were never promoted, and they were never finalized"
        )
        assert perf["accept_count"] == (
            perf["finalize_count"] + perf["voided_count"]
        )

    def test_the_ring_refills_and_drains_cleanly_after_a_void(self):
        """Liveness after the kill set: the cursor is usable, not wedged."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        dut.sim_tick()
        dut.void_inflight(0)
        dut.sim_tick()
        assert dut.get_perf()["finalize_count"] == 0
        accept(dut, THIRD, one_member())
        settle(dut)
        rec = dut.finalized_record(0)
        assert rec is not None and rec.window_base == THIRD, (
            "the window accepted after the void finalizes normally — the reset "
            "head cursor still points at a slot the ring can use"
        )
        assert dut.get_perf()["provisional_alloc"] == 0
        assert dut.get_perf()["accept_count"] == 3
        assert dut.get_perf()["finalize_count"] == 1

    def test_one_window_per_cycle_still_drains_at_the_wider_bound(self):
        """A lone window is not stranded in a ring that is wider than one.

        The ring ages on the CLOCK, not on arrivals: a window becomes due
        `bound` cycles after its accept whether or not another ever arrives,
        which is what a pipelined array does (ADR-0049 §8) and what a
        "drain when full" rule would not survive.
        """
        dut = build(bound=3)
        accept(dut, WBASE, one_member())
        settle(dut)
        rec = dut.finalized_record(0)
        assert rec is not None and rec.window_base == WBASE, (
            "the single window of a three-deep ring finalized anyway"
        )
        assert state_ring_empty(dut)


class TestT3aMaxFtPerCycleCensus:
    """Point 3: the assumption the bound arithmetic leans on is COUNTED."""

    def test_a_cycle_with_two_accept_marks_is_counted(self):
        dut = build(bound=2)
        assert dut.get_perf()["accept_multift_cycles"] == 0
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        settle(dut)
        assert dut.get_perf()["accept_multift_cycles"] == 1, (
            "one cycle carried two accept marks for one tid — S18 says that "
            "cannot happen, and this is the instrument that says so out loud"
        )

    def test_one_accept_per_cycle_leaves_the_census_at_zero(self):
        dut = build(bound=2)
        for i in range(4):
            assert accept(dut, WBASE + 0x20 * i, one_member()).accepted
            settle(dut, ticks=1)
        assert dut._next_accept_multift == 0, (
            "the census is not a count of accepts — a legal stream never "
            "trips it"
        )
        # `_state_accept_count` is the view the PREVIOUS edge published, so the
        # read that names all four accepts is the one after a settle tick.
        settle(dut, ticks=1)
        perf = dut.get_perf()
        assert perf["accept_count"] == 4, (
            "and the bound never refused a window that fit: at "
            "maxFTPerCycle == 1 the ring's STEADY-STATE occupancy is bound-1, "
            "so the refusal's `occupancy + accepted-this-cycle` reads bound-1+1 "
            "and lets the next window in"
        )
        assert perf["provisional_alloc"] == 0

    def test_the_census_counts_cycles_not_windows(self):
        """Three cycles of two marks = three counts, whatever the window total.

        Each batch is fully drained before the next one starts, so the bound is
        what limits the batch and not the ring's occupancy — which is the point:
        the census is about the PER-CYCLE rate, not about depth.
        """
        dut = build(bound=2)
        for _ in range(3):
            accept(dut, WBASE, one_member())
            accept(dut, SECOND, one_member())
            # `bound + 2`: `bound + 1` drains the ring in the `_next_*` view the
            # pass writes, and the refusal reads the COMMITTED occupancy, which
            # needs one more edge to catch up.  That one-edge conservatism is the
            # registered bound doing its job: it refuses a window it cannot prove
            # has room for, never the other way round.
            settle(dut, ticks=dut._cfg_inflight_bound + 2)
        perf = dut.get_perf()
        assert perf["accept_multift_cycles"] == 3
        assert perf["accept_count"] == 6


class TestT3bVoidedCensus:
    """2A.4' T3b RULING 2: the census gains a third term.

    §3.9's kill set ("a commit squash or a resteer voids ALL in-flight windows")
    was never consistent with `accept == finalize`: at `bound > 1` a squash always
    finds windows accepted and not yet finalized, and those windows are neither
    lost nor finalized — they are VOIDED.  The equality held at bound 1 for one
    reason only: with a depth of one, promotion and emit share a cycle, so the
    ring is empty at every cycle boundary and there is nothing to void.

    These pins are the third term, and the arithmetic form of the law:
    `accept == finalize + voided` with BOTH terms non-zero, which bound 1 can
    never produce.  `voided` is raised at whichever site consumes the kill mark —
    `up_commit` for a void raised between ticks (every pin below) and
    `up_process` for one raised inside the tick, which is what BAC's squash leg
    does and is pinned in `o3-block-tests/BACV2`.
    """

    def test_a_kill_after_a_partial_drain_splits_the_accepts(self):
        """One accept finalized, the other voided: the two terms are not one."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        dut.sim_tick()  # both admitted, age 1: nothing due at bound 2
        assert occ(dut) == 2
        dut.sim_tick()  # the head ages to `bound` and finalizes; the tail stays
        assert dut._next_finalize_count == 1, "WBASE emitted"
        assert occ(dut) == 1, "SECOND is still in flight"

        dut.void_inflight(0)  # raised BETWEEN ticks: `up_commit` applies it
        dut.sim_tick()
        settle(dut, ticks=2)
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (2, 1), (
            "the drain that did happen is still counted"
        )
        assert perf["voided_count"] == 1, (
            "and the window the kill set discarded is counted by the term that "
            "replaces the old equality — one, not zero: the ring was NOT empty "
            "when the squash arrived, which is the bound > 1 case RULING 2 names"
        )
        assert perf["accept_count"] == (
            perf["finalize_count"] + perf["voided_count"]
        ), "`accept == finalize + voided`"

    def test_a_kill_of_an_empty_ring_voids_nothing(self):
        """The census counts windows, not calls: an idempotent mark on a ring
        that has already drained must not invent a void."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        settle(dut)  # promoted, due, emitted, dropped
        perf_before = dut.get_perf()
        assert (perf_before["accept_count"], perf_before["finalize_count"]) == (
            1,
            1,
        )
        dut.void_inflight(0)
        settle(dut, ticks=3)
        perf = dut.get_perf()
        assert perf["voided_count"] == 0, (
            "the void found nothing alive: `voided` is a count of discarded "
            "windows, not of kill calls"
        )
        assert perf["accept_count"] == (
            perf["finalize_count"] + perf["voided_count"]
        )

    def test_every_void_of_a_live_window_is_counted_exactly_once(self):
        """The two apply sites share one one-shot mark; a repeat kill of an empty
        ring adds nothing and a second live kill adds its own windows."""
        dut = build(bound=2)
        accept(dut, WBASE, one_member())
        accept(dut, SECOND, one_member())
        dut.sim_tick()  # both live in the ring
        dut.void_inflight(0)
        dut.sim_tick()  # `up_commit` applies it
        settle(dut, ticks=2)
        assert dut.get_perf()["voided_count"] == 2, "the first kill: two windows"
        dut.void_inflight(0)
        settle(dut, ticks=3)  # a second kill with nothing alive
        assert dut.get_perf()["voided_count"] == 2, (
            "the mark is one-shot and the census counts discarded windows: an "
            "empty ring cannot be voided twice"
        )
        accept(dut, THIRD, one_member())
        dut.void_inflight(0)
        settle(dut, ticks=3)
        perf = dut.get_perf()
        assert perf["voided_count"] == 3, (
            "and the window accepted after the first kill is voided by the "
            "second one — the census tracks the ring, not the call sequence"
        )
        assert perf["accept_count"] == (
            perf["finalize_count"] + perf["voided_count"]
        )

    def test_the_dark_configuration_keeps_voided_at_zero(self):
        """GATE: the L2-off control must stay byte-identical, so its census must
        too.  With the transport dark there is no finalize stage, the kill set is
        inert, and `voided` is the zero term of the new law rather than a new
        number in an old comparison."""
        dut = build(bound=1, cfg_l2_enable=False)
        accept(dut, WBASE, one_member())
        settle(dut)
        perf = dut.get_perf()
        assert perf["voided_count"] == 0
        assert perf["accept_count"] == perf["finalize_count"] == 1, (
            "dark: accept == finalize, exactly as before RULING 2 — the added "
            "term cannot move the control"
        )
