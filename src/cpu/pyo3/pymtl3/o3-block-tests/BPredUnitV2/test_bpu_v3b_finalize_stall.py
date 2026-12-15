"""BPredUnitV2CL — 2A.4' T3b: the FINALIZE STALL (§3.9's first line).

Spec: BPredUnit_CL_v2_Block_Spec.md §3.9 (`finalize(w): if pools_short or
ftq_full: STALL finalize; deassert ready  # no predict reject`), §1.8's `ready`
row ("Deasserted at the in-flight bound, and transitively when finalize
stalls"), BAC_CL_v2 §4.6 ("FTQ full | checked at **finalize**; a full FTQ stalls
finalize and transitively `ready`").  ADR-0049 §8 (bound = latency x
maxFTPerCycle; skid depth = bound; "Responses are never dropped for lack of
buffering").
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md, "T3b
(authorized as the fix, not a workaround)".

What this file is the evidence for
----------------------------------
T3a widened the accept ring to the bound and the armed latency-2 run then died
on BAC's own §4.6 gap assert: at bound 2 the BPU emitted a fresh record EVERY
cycle it finalized, so one FTQFull cycle in BAC let the next emit overwrite a
record BAC had never taken.  At bound 1 the accept bound and the delivery
capacity were the same number, so the design was accidentally safe.  §3.9's
stall is what makes a deeper ring safe, and these pins test the stall itself:

* a stalled finalize does NOTHING — no allocate, no emit, no drop, no census
  (`test_a_stalled_finalize_...`);
* the window stays at the ring HEAD, in order, so the stall is one condition
  and not a second queue — a delivery FIFO is the shape this replaces, and the
  head/order assertions are what distinguish the two;
* `pools_short` is the SAME condition as `ftq_full`, proven by a stall that
  happens with the level LOW, so only the pools term can explain it;
* releasing the stall delivers the HELD record first and CONTIGUOUSLY:
  `next.start_pc == previous.end_pc` is the block-level form of the assert that
  caught T3a's loss;
* `ready` is transitive, not a second port: the stall stops the head draining,
  the ring fills, and the existing bound refusal refuses the accept — and the
  identical sequence WITHOUT the stall accepts that window, which is what makes
  the refusal non-vacuous.

Driving the level from the test
-------------------------------
`notify_ftq_full` is the mechanism: BAC owns the FTQ, so BAC informs this block
and this block stalls.  It is a LEVEL that BAC re-drives every cycle, so the
pins below re-drive it before each tick rather than treating one call as a
pulse; `test_a_level_left_high_stalls_every_later_cycle` pins that reading.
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
    settle,
)
from test_bpu_v3a_skid_ring import occ, ring_bases  # noqa: E402

THIRD = 0x1040  # the third aligned FT window (FT_SIZE = 32)


def build(bound=2, **over):
    """A BPredUnitV2CL with the transport armed at `bound`."""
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


def stall(dut, tid=0):
    """Drive the FTQ-full LEVEL high, exactly as BAC's tick does."""
    dut.notify_ftq_full(tid, True)


def unstall(dut, tid=0):
    """Drive it low.  This is the ONLY clearing mechanism: "stop informing" is a
    low level on the same port, not a second port, pulse or edge."""
    dut.notify_ftq_full(tid, False)


def tick(dut, level=None):
    """One cycle, with the level re-driven first the way BAC re-drives it."""
    if level is not None:
        dut.notify_ftq_full(0, level)
    dut.sim_tick()


def head_age(dut, tid=0):
    return dut._next_inflight_age[tid][dut._next_inflight_head[tid]]


def emitted(dut, tid=0):
    """The record the LAST pass put in the skid (`_next_*` view)."""
    rec = dut._next_finalized[tid]
    return None if rec is None else (rec.start_pc, rec.end_pc)


def fill_under_stall(dut, bases):
    """Accept one window per cycle while the stall is armed, so the ring fills.

    The stall must be armed FIRST and it must be armed at all: at
    `maxFTPerCycle == 1` an unstalled ring reaches a steady-state occupancy of
    `bound - 1` (one accept and one emit per cycle), so at bound 2 the depth is
    only reachable once the head stops draining.  That is T3b's point — the
    depth exists FOR the stall — and T3a reached 2 only by accepting twice in
    one cycle, which is the very thing its `accept_multift` census catches.
    """
    for i, b in enumerate(bases):
        assert accept(dut, b, one_member()).accepted is True, (
            f"accept {i} refused: occupancy is "
            f"{dut._state_inflight_occupancy[0]}+pending"
        )
        tick(dut, level=True)
    return dut


class TestT3bFinalizeStall:
    """§3.9: `if pools_short or ftq_full: STALL finalize` — one condition."""

    def test_a_stalled_finalize_does_not_allocate_emit_or_drop(self):
        """The four negatives of the stall, taken past the DUE cycle."""
        dut = build(bound=2)
        fill_under_stall(dut, [WBASE, SECOND])
        assert occ(dut) == 2 and ring_bases(dut) == [WBASE, SECOND]
        assert head_age(dut) == dut._cfg_inflight_bound, (
            "the head is DUE: with the stall released this same pass would "
            "emit it, so every assertion below is about a STALL and not about "
            "a window that was simply not ready"
        )

        before_fin = dut._next_finalize_count
        before_occ = occ(dut)
        before_alloc = dut._next_alloc_total
        before_bases = ring_bases(dut)
        for _ in range(3):
            tick(dut, level=True)

        assert emitted(dut) is None, "no emit in any stalled cycle"
        assert dut._next_finalize_count == before_fin == 0, (
            "T3b: the finalize census is FROZEN while the stall is armed, so "
            "`accept == finalize` stays a statement about delivery rather than "
            "about the clock"
        )
        assert dut._next_alloc_total == before_alloc == 0, (
            "and it allocated nothing: §3.9's STALL line precedes its "
            "allocate line, so the row+checkpoint pair is never spent"
        )
        assert all(c == 0 for c in pending_allocs(dut)), (
            "no allocation was even REQUESTED (the SM's pending cursor, which "
            "a settled counter would miss)"
        )
        assert occ(dut) == before_occ and ring_bases(dut) == before_bases, (
            "and it dropped nothing: both windows are still in flight, so the "
            "stall holds rather than discards"
        )
        assert dut._next_accept_count == 2, (
            "stage 1's two accepts are the only traffic the run recorded"
        )

    def test_a_level_left_high_stalls_every_later_cycle(self):
        """The level is a level: one high drive is not a one-cycle pulse.

        This is what distinguishes it from `void_inflight` (an idempotent mark
        its consumer zeroes) and it is why BAC needs no second clearing
        mechanism — re-driving low is the clear, and not re-driving high does
        NOT silently un-stall the block.
        """
        dut = build(bound=2)
        stall(dut)  # driven ONCE, never restated
        accept(dut, WBASE, one_member())
        for _ in range(5):
            dut.sim_tick()
            assert emitted(dut) is None, (
                "a level the caller drove once and never repeated still stalls "
                "finalize — a consumer that cleared it would un-stall here"
            )
        assert occ(dut) == 1 and head_age(dut) > dut._cfg_inflight_bound
        unstall(dut)
        dut.sim_tick()
        assert emitted(dut) is not None, "and driving it low releases it"

    def test_the_stall_holds_the_head_and_the_tail_in_order(self):
        """One condition, not a new queue: nothing is re-ordered or re-armed."""
        dut = build(bound=2)
        fill_under_stall(dut, [WBASE, SECOND])
        for _ in range(4):
            tick(dut, level=True)
            assert ring_bases(dut) == [WBASE, SECOND]
            assert (
                dut._next_inflight[0][dut._next_inflight_head[0]].window_base
                == WBASE
            ), (
                "WBASE is still at the HEAD: the stall keeps the queue ordered "
                "by NOT POPPING, which is why it needs no second buffer and no "
                "delivery FIFO (§3.9 names `w` as the oldest in-flight window)"
            )
        unstall(dut)
        dut.sim_tick()
        assert emitted(dut) is not None and emitted(dut)[0] == WBASE, (
            "the first record out after the stall is the window that was held"
        )

    def test_clearing_the_stall_delivers_the_held_chain_with_no_gap(self):
        """The block-level form of BAC §4.6's `rec.start_pc == bacPC`.

        BAC's gap assert is the instrument that caught T3a's loss; its
        arithmetic content is that consecutive delivered windows tile the
        address space.  This pin holds the chain, releases it and checks the
        tiles, so "the fix makes the armed assert pass" is demonstrated at
        block level and not merely hoped for in the composed run.
        """
        dut = build(bound=2)
        fill_under_stall(dut, [WBASE, SECOND])
        unstall(dut)
        chain = []
        for _ in range(6):
            dut.sim_tick()
            rec = dut._next_finalized[0]
            if rec is not None and (not chain or chain[-1] is not rec):
                chain.append(rec)
        assert [hex(r.start_pc) for r in chain] == [hex(WBASE), hex(SECOND)], (
            f"both held windows came out, in accept order; got "
            f"{[hex(r.start_pc) for r in chain]}"
        )
        for prev, nxt in zip(chain, chain[1:]):
            assert nxt.start_pc == prev.end_pc, (
                f"GAP: {hex(nxt.start_pc)} does not continue "
                f"{hex(prev.end_pc)} — a window was lost or double-delivered"
            )
        settle(dut, ticks=1)
        perf = dut.get_perf()
        assert perf["accept_count"] == perf["finalize_count"] == 2, (
            "and the census closes once the stall clears: the backlog was "
            "HELD, not dropped"
        )
        assert perf["provisional_alloc"] == 0

    def test_pools_short_stalls_the_same_condition_as_ftq_full(self):
        """§3.9 puts `pools_short or ftq_full` in ONE test: two facts, one path.

        The level is LOW for the whole pin, so the only term that can stop
        finalize is `_can_cover_entry()` — the hist row + cPred checkpoint the
        accept leg proved covered but did NOT reserve, because under the
        transport the pair is spent by finalize.  With one row in the arena and
        two windows in flight, the second one finds it gone.
        """
        dut = build(bound=2, cfg_hist_depth=1)
        unstall(dut)
        assert accept(dut, WBASE, one_member()).accepted is True
        dut.sim_tick()
        assert accept(dut, SECOND, one_member()).accepted is True
        dut.sim_tick()  # WBASE finalizes and spends the one row
        assert dut._next_alloc_total == 1, "the first finalize took the row"
        assert not dut._next_ftq_full[0], (
            "and the FTQ-full level was never armed — so any stall from here "
            "is the pools term and not a re-labelled ftq_full"
        )
        before = dut._next_finalize_count
        for _ in range(3):
            dut.sim_tick()
        assert dut._next_finalize_count == before, (
            "pools_short stalled finalize exactly as ftq_full does: no emit, "
            "no drop, census frozen — because §3.9 tests the two together"
        )
        assert ring_bases(dut) == [SECOND] and occ(dut) == 1, (
            "and it is the SECOND window, still at the head, waiting for a row"
        )

    def test_the_stall_deasserts_ready_through_the_bound_not_around_it(self):
        """§1.8: `ready` is deasserted at the bound and TRANSITIVELY stalled.

        The transitiveness is the whole mechanism and it is still not a second
        condition: the stall stops the head draining, the ring fills to `bound`,
        and `predict_ft_accept.rdy()` — which tests ONLY the bound — goes low.
        what a caller that ignores that sees: not a polite refusal but a raise,
        because §3.9 retired the predict reject in this configuration and a
        refusal here would have nothing to mean.  What replaces the old
        "refusal is COUNTED" assertion is the stall's own named signal
        (`finalize_stalled`), which is the armed statement `predict_refused` used
        to be the one-cycle statement of.  Non-vacuity stays the control at the
        end: the same third accept SUCCEEDS with no stall armed, so the deassert
        is the stall's doing and not the geometry's.
        """
        dut = build(bound=2)
        fill_under_stall(dut, [WBASE, SECOND])
        tick(dut, level=True)  # let the bound commit the full occupancy
        assert dut._state_inflight_occupancy[0] == 2
        assert dut.predict_ft_accept.rdy() is False, (
            "the stall holds the ring full, and the bound is what `ready` reads"
        )
        with pytest.raises(RuntimeError, match="while `predict_ft_accept.rdy\\(\\)` is False"):
            accept(dut, THIRD, one_member())
        tick(dut, level=True)
        assert dut._next_finalize_stalled[0] == 1, (
            "and the hold is COUNTED as the stall — the signal §1.8's `ready` "
            "deasserts transitively through"
        )
        assert dut._next_predict_refused[0] == 0, (
            "armed, nothing pulses `predict_refused` any more: §3.9's retire "
            "made that census a one-cycle-configuration signal"
        )

        fresh = build(bound=2)
        for b in (WBASE, SECOND):
            assert accept(fresh, b, one_member()).accepted is True
            tick(fresh, level=False)  # unstalled: the head drains
        tick(fresh, level=False)
        assert fresh._next_finalize_count == 2, "both drained"
        assert accept(fresh, THIRD, one_member()).accepted is True, (
            "and the very same third accept lands with no stall armed: the "
            "deassert above came from the stall, not from the geometry"
        )

    def test_reset_drops_a_level_that_was_driven_before_the_edge(self):
        """The level must not survive `sim_reset()` armed, or the stall is stuck."""
        dut = build(bound=2)
        stall(dut)
        accept(dut, WBASE, one_member())
        dut.sim_reset()
        assert (
            dut._pending_ftq_full[0] is False
            and dut._next_ftq_full[0] is False
            and dut._state_ftq_full[0] is False
        ), "R17: reset mirrors the construct initializers for the level"
        settle(dut, ticks=3)
        assert dut.finalized_record(0) is None, (
            "the ring was reset too, so there is nothing to emit — the point "
            "is that a stale level is not arming a stall over the top of it"
        )
        accept(dut, WBASE, one_member())
        settle(dut)
        assert dut.finalized_record(0) is not None, (
            "and finalize still runs after a reset that followed a driven-high "
            "level: the stall is not latched"
        )

    def test_the_dark_configuration_never_arms_the_stall(self):
        """GATE: L2 off must stay byte-identical, so the stall must not exist.

        With the transport dark there is no finalize stage at all, nothing
        drives the level, and the ring registers are inert — asserted rather
        than assumed, because the composed gate is a differential and a stall
        that fired in the dark would show up there as a cycle delta, not here.
        """
        dut = build(bound=1, cfg_l2_enable=False)
        unstall(dut)
        resp = accept(dut, WBASE, one_member())
        assert resp.hist_full is False and resp.bb_idx >= 0, (
            "the one-cycle path still answers with a real row index, in the "
            "same tick — the shape T2b measured"
        )
        settle(dut, ticks=2)
        assert dut._state_ftq_full[0] is False, (
            "the level was never published while dark"
        )
        perf = dut.get_perf()
        assert perf["accept_count"] == perf["finalize_count"] == 1, (
            "dark accept and finalize are still the same tick"
        )
