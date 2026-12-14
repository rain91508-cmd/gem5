"""2A.4' T2 — BAC consumes the finalized record.

Spec: BAC_CL_v2_Block_Spec.md §3.1/§3.2/§3.3/§4.5/§4.6, BPredUnit_CL_v2_Block_
Spec.md §1.8/§3.9, ADR-0049 §6/§8.
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md, §2A.4' T2
(ruling A, authorized 2026-09-29).

What is under test here is the CONSUME leg only — T2a.  The retry leg, the
`ready` port and the L2-vs-provisional triple compare are T3/T2b and are
deliberately not driven.

Why these tests use the REAL child BPU
--------------------------------------
`test_bac_v2_cl.py`'s harness SCRIPTS `predict_ft` (it answers from
`bpu.predict_hook` and never forwards), because the one-cycle contract it pins
is a callee return.  The transport does not live in that return: accept,
`_do_finalize` and the one-deep skid are all inside the child.  So every test
here builds with `real_predict=True`, which RECORDS BAC's `predict_ft` call and
FORWARDS it to the child, while the BTB window read stays scripted — that is how
a test names the members the predictor sees without re-implementing the BTB.

The cycle arithmetic these pins quote is the composition edge, not a guess:
`U(bac.up_tick) < U(bpu.up_process)` (documented in `bpred_unit_v2_cl.py`'s
`_predict_ft` note and added as an edge by `frontend_cl.py:385`).  A window
accepted in BAC's tick is finalized later in the SAME tick by the BPU and lands
in `_state_finalized` at the next clock edge, so BAC reads it in tick N+1: a
one-cycle consume, which is what `cfg_predict_latency=1` means.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402  (after the path bootstrap above)
from o3.interfaces.backward_ctrl_ifc import CommitInfo  # noqa: E402
from o3.interfaces.bpu_predict_ifc_v2 import (  # noqa: E402
    BPUPredictFTReq,
    BPUPredictFTResp,
)
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq  # noqa: E402
from o3.interfaces.types import BranchType, TermKind  # noqa: E402
from test_bac_v2_cl import (  # noqa: E402
    FTP_RUNNING,
    cycle,
    make_bac_v2,
    make_stubs,
    make_tick_req,
    mk_rec,
)

L2 = dict(cfg_l2_enable=True, cfg_predict_latency=1)
ONE_CYCLE_BB_IDX = 7  # the scripted one-cycle response's row, a distractor here


def inflight_empty(bpu, tid=0):
    """2A.4' T3a: "nothing is accepted-but-unfinalized", in ring terms.

    Before T3a this was one read — `_pending_inflight[tid] is None`, the single
    accept latch.  The accept skid is now a ring of `_cfg_inflight_bound` slots
    plus a same-cycle pending buffer, so the statement needs both halves empty:
    no window waiting to be promoted AND no window promoted-but-not-yet-emitted.
    At the `cfg_predict_latency=1` these pins drive, promotion and emit share a
    cycle, so the ring is empty exactly when the old latch was.
    """
    return (
        all(r is None for r in bpu._pending_inflight[tid])
        and bpu._pending_inflight_count[tid] == 0
        and all(r is None for r in bpu._state_inflight[tid])
        and bpu._state_inflight_occupancy[tid] == 0
    )


def _insert_fields(req):
    """The payload fields §1.8's insert-verbatim law binds BAC to.

    ADR-0052 D16 takes `ftq_term_slot` OUT of this tuple deliberately.  Every
    other field is copied; the terminal's position is BAC's own statement of the
    boundary it forms (`(end_pc - window_base)/2 - 1`), because the record carries
    no slot -- `_terminal_slot_of` never leaves the BPU's provisional triple.  A
    comparison that demanded the slot be "verbatim" would be asserting a mapping
    that does not exist; it is pinned instead as consistency with `end_pc` right
    after the equality below.
    """
    return (
        req.ftq_tid,
        req.ftq_start_pc,
        req.ftq_end_pc,
        req.ftq_pred_target,
        req.ftq_is_branch,
        req.ftq_term_kind,
        req.ftq_bb_idx,
        req.ftq_window_base,
        req.ftq_slots_valid,
    )


def _record_fields(rec):
    """The same ten in the `BPUFinalizedRecord` spelling (§1.8: the
    `FTQInsertReq` shape minus the `ftq_` prefix)."""
    return (
        rec.tid,
        rec.start_pc,
        rec.end_pc,
        rec.pred_target,
        rec.is_branch,
        int(TermKind.TAKEN)
        if rec.terminal_idx >= 0
        else int(TermKind.NO_TERMINAL),
        rec.bb_idx,
        rec.window_base,
        rec.slots_valid,
    )


def cond_at(offset, target=0x9000):
    """One DirectCond member at an ABSOLUTE window slot."""
    return mk_rec(
        offset,
        target=target,
        br_type=int(BranchType.DirectCond),
    )


def uncond_at(offset, target):
    """One always-taken member: its class is forced taken (BPU §2.4), so the
    terminal and the target do not depend on cPred's state."""
    return mk_rec(
        offset,
        target=target,
        br_type=int(BranchType.DirectUncond),
    )


def build(records=(), initial_pc=0x1000, **kwargs):
    """A BACV2 with the transport armed and its REAL child BPU answering
    `predict_ft`."""
    merged = dict(L2)
    merged.update(kwargs)
    bpu, ftq = make_stubs()
    dut = make_bac_v2(
        bpu=bpu,
        ftq=ftq,
        cfg_initial_pc=initial_pc,
        real_predict=True,
        bpu_script=dict(
            merged.pop("bpu_script", {}), window_records=list(records)
        ),
        **merged,
    )
    dut.set_status(0, FTP_RUNNING)
    return dut, bpu, ftq


def refuse_next_window(dut, at_call=2):
    """Let the window read answer normally, then return `None` on the
    `at_call`-th read: generation then ends before the accept, so the cycle
    that consumes does NOT accept a successor window.

    Returns the number of reads seen (a mutable one-element list).
    """
    orig_window = dut.btb_window_req.method.method
    seen = [0]

    def window_once(req):
        seen[0] += 1
        if seen[0] == at_call:
            return None
        return orig_window(req)

    dut.btb_window_req.method.method = window_once
    return seen


# ---------------------------------------------------------------------------
# Pin 1 — the consume leg inserts at N+1, verbatim
# ---------------------------------------------------------------------------


class TestBACV2FinalizeConsume:
    """§4.6's multi-cycle row: "FTQ insert — the finalized record's
    `FTQInsertReq` shape, inserted verbatim"."""

    def test_a_window_accepted_at_n_is_inserted_at_n_plus_one(self):
        dut, bpu, ftq = build(records=[cond_at(2), uncond_at(6, 0x9000)])

        # --- cycle N: the accept leg only.
        cycle(dut, make_tick_req())
        assert len(bpu.predict_calls) == 1
        assert ftq.inserts == [], (
            "T2 moved the insert off the accept leg: nothing may be in the FTQ "
            "in the cycle the window was accepted"
        )

        # --- cycle N+1: the record `_do_finalize` emitted in cycle N is here.
        cycle(dut, make_tick_req())
        rec = dut.bpu.finalized_record(0)
        assert rec is not None, (
            "the skid is empty one cycle after an accept — the window never "
            "finalized"
        )
        assert (
            rec.start_pc == 0x1000
        ), "the record consumed now is the one accepted last cycle"
        assert len(ftq.inserts) == 1, "exactly one insert, one cycle late"

        ins = ftq.inserts[0]
        assert isinstance(ins, FTQInsertReq)
        # D16: the position is stated in the same frame as the boundary.
        assert ins.ftq_term_slot == (
            (ins.ftq_end_pc - ins.ftq_window_base) // 2 - 1
        )
        assert _insert_fields(ins) == _record_fields(rec), (
            "§1.8's finalized-record law: BAC maps the record's fields onto the "
            "insert WITHOUT re-deriving or editing any of them"
        )
        # `bb_idx` is the field a re-derivation cannot produce: the provisional
        # response carries the `NO_BB_IDX` sentinel, so a value here can only
        # have come from the finalize stage.
        assert rec.bb_idx >= 0, "finalize stamped a real row"
        assert ins.ftq_bb_idx == rec.bb_idx
        assert ins.ftq_bb_idx != ONE_CYCLE_BB_IDX

    def test_bacpc_advances_by_the_record_s_own_terminal_rule(self):
        """The advance is `pred_target` when the terminal is taken, `end_pc`
        otherwise — the same rule §3.3 applies to the one-cycle response, now
        evaluated on the record instead of on the callee return."""
        dut, bpu, ftq = build(records=[uncond_at(4, 0x9000)])
        cycle(dut, make_tick_req())  # accept
        cycle(dut, make_tick_req())  # consume + accept the next window
        rec = dut.bpu.finalized_record(0)
        assert rec.terminal_idx >= 0, "an always-taken class is the terminal"
        assert rec.pred_target == 0x9000
        assert rec.end_pc != 0x9000, "the pin discriminates target from end_pc"
        # The front moved to the TAKEN target, not to `end_pc`.
        assert dut.get_pc(0) == 0x9000

    def test_a_not_taken_record_advances_bacpc_to_end_pc(self):
        """The other arm of the same rule: no terminal -> `end_pc`."""
        dut, bpu, ftq = build(records=[cond_at(2)])
        cycle(dut, make_tick_req())
        cycle(dut, make_tick_req())
        rec = dut.bpu.finalized_record(0)
        if rec.terminal_idx < 0:
            assert rec.pred_target == 0
            assert dut.get_pc(0) == rec.end_pc == 0x1020
        else:
            assert dut.get_pc(0) == rec.pred_target
        assert ftq.inserts[0].ftq_is_branch is True, (
            "a member set, even all-not-taken, ENDS the BB (§1.1 `is_branch`)"
        )

    def test_the_insert_precedes_the_ftqfull_latch(self):
        """BAC §3.3: "the insert MUST precede the fullness check" — and the
        consume leg is no exception.  An FTQ that becomes full at the insert
        still takes the FT and only THEN latches FTQFull."""
        from o3.bac_v2_cl import BACStatusV2

        dut, bpu, ftq = build(records=())
        # Flip the scripted fullness from inside the insert, i.e. after it.
        orig_insert = dut.ftq_insert.method.method

        def insert_then_full(req):
            r = orig_insert(req)
            ftq.script(full=True)
            return r

        dut.ftq_insert.method.method = insert_then_full

        cycle(dut, make_tick_req())  # accept
        cycle(dut, make_tick_req())  # consume -> insert -> post-insert full
        assert len(ftq.inserts) == 1, "the FT was dropped by a post-insert full"
        assert dut.get_status(0) == BACStatusV2.FTQFull

    def test_a_branch_less_window_still_finalizes_and_inserts(self):
        """§3.9: a branch-less window is still a window.  It is accepted, it
        finalizes, and it INSERTS — reusing the BB row, because once ANB is
        cleared there is no entry allocation left for it to do."""
        dut, bpu, ftq = build(records=())  # an empty window => count == 0
        cycle(dut, make_tick_req())
        assert bpu.predict_calls[0].count == 0
        assert ftq.inserts == []
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1, "a branch-less FT is still an FT"
        first = ftq.inserts[0]
        assert first.ftq_is_branch is False
        assert first.ftq_term_kind == int(TermKind.NO_TERMINAL)
        assert first.ftq_pred_target == 0  # §7 A-3 sentinel
        assert first.ftq_slots_valid == 0
        assert first.ftq_end_pc == first.ftq_window_base + 32
        assert first.ftq_bb_idx >= 0, "the first FT of a BB allocates its row"
        # The next window of the SAME BB reuses that row (§3.9's allocate line).
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 2
        assert (
            ftq.inserts[1].ftq_bb_idx == first.ftq_bb_idx
        ), (
            "§3.9: a later branch-less window of the same BB reuses "
            "`front_cur_bb_idx` unchanged"
        )

    def test_a_consumed_record_is_never_inserted_twice(self):
        """The skid is a LEVEL, not a pulse: `_state_finalized` holds its entry
        until the NEXT finalize overwrites it.  So the consumer has to mark what
        it took, or a cycle that consumes but does not accept re-inserts the
        same FT."""
        dut, bpu, ftq = build(records=())
        # Make exactly one window read come back empty, so the cycle after that
        # consume has no new record to overwrite the skid with.
        refuse_next_window(dut, at_call=2)

        cycle(dut, make_tick_req())  # accept W0
        cycle(dut, make_tick_req())  # consume W0; the window read is refused
        assert len(ftq.inserts) == 1
        assert (
            dut.bpu.finalized_record(0) is dut._next_consumed_record[0]
        ), "the skid still holds the record BAC already delivered"
        cycle(dut, make_tick_req())  # the consume leg sees that SAME entry again
        assert len(ftq.inserts) == 1, (
            "the same finalized record was inserted twice — the consume leg "
            "took delivery of it but nothing marked it delivered"
        )


# ---------------------------------------------------------------------------
# Pin 2 — generation is provisional-only when armed
# ---------------------------------------------------------------------------


class TestBACV2ProvisionalGeneration:
    """§4.6 rule 1: "No provisional value ever enters the committed PC"."""

    def test_the_accept_leg_moves_lookaheadpc_and_nothing_else(self):
        from o3.bac_v2_cl import BACStatusV2

        dut, bpu, ftq = build(records=[uncond_at(4, 0x3000)])
        cycle(dut, make_tick_req())

        assert dut._next_lookaheadPC[0] == 0x3000, (
            "the provisional triple advanced the lookahead"
        )
        assert dut.get_pc(0) == 0x1000, "no bacPC write from the accept leg"
        assert ftq.inserts == [], "no ftq_insert from the accept leg"
        assert (
            dut.get_status(0) == BACStatusV2.Running
        ), "no status write from the accept leg"
        assert dut._next_windows_in_flight[0] == 1

    def test_a_refused_accept_holds_the_lookahead(self):
        """`accepted=0` is the bound/ready refusal (§1.8).  BAC holds the
        lookahead, exactly as §4.5's reject holds the committed PC.

        The refusal is provoked by occupying the BPU's one in-flight slot with a
        window at the CURRENT lookahead: that is the state `ready` (T2b) will
        screen, so what remains to be pinned is the callee's own refusal and the
        fact that BAC advances nothing on it.
        """
        dut, bpu, ftq = build(records=())
        cycle(dut, make_tick_req())  # accept W0 at 0x1000
        lookahead = dut._next_lookaheadPC[0]
        assert lookahead == 0x1020

        # BT3-A: the occupying call is an accept -- the armed leg.
        dut.bpu.predict_ft_accept(
            BPUPredictFTReq(
                valid=True,
                tid=0,
                start_pc=lookahead,
                window_base=lookahead,
                count=0,
                records=[None] * 16,
            )
        )
        cycle(dut, make_tick_req())  # BAC's own predict now hits the bound
        assert (
            dut._next_lookaheadPC[0] == lookahead
        ), "a refused accept advanced the lookahead"
        # The consume leg still ran — the refusal costs the LOOKAHEAD nothing
        # and the committed front still takes delivery of the older window.
        assert len(ftq.inserts) == 1
        assert ftq.inserts[0].ftq_start_pc == 0x1000

    def test_the_two_pcs_diverge_in_flight_and_converge_on_finalize(self):
        """§4.6's replacement for the disarmed parity assert, observed through
        the mechanism rather than by hand-writing a register."""
        dut, bpu, ftq = build(records=())

        # Cycle N: accepted, not consumed -> the two differ, one window in
        # flight, and the bound the plan names covers the difference.
        cycle(dut, make_tick_req())
        assert dut._next_lookaheadPC[0] != dut.get_pc(0)
        assert dut._next_windows_in_flight[0] == 1

        # Cycle N+1: the record finalizes and is consumed, and this cycle's
        # accept immediately re-opens the gap.  To watch the CONVERGED state,
        # make the NEXT window read come back empty so a consume is not followed
        # by an accept.
        refuse_next_window(dut, at_call=2)
        cycle(dut, make_tick_req())
        assert dut._next_lookaheadPC[0] != dut.get_pc(0), (
            "still diverged: cycle N+1 consumed N's window and accepted its own"
        )
        cycle(dut, make_tick_req())
        assert dut._next_windows_in_flight[0] == 0, "nothing in flight any more"
        assert (
            dut._next_lookaheadPC[0] == dut.get_pc(0)
        ), "the committed front caught up: the two re-converged"

    def test_the_strong_parity_assert_is_disarmed_under_l2(self):
        """The divergence a legal transport produces must NOT raise.  Driving
        the same state with L2 off does raise (see `TestBACV2L2OffControlUnchanged`),
        which is what makes this a real disarm rather than a no-op."""
        dut, bpu, ftq = build(records=())
        cycle(dut, make_tick_req())  # accepted at N: lookahead != bacPC
        assert dut._next_lookaheadPC[0] != dut.get_pc(0)
        cycle(dut, make_tick_req())  # no AssertionError out of the check

    def test_the_weak_check_has_teeth_on_a_divergence_with_nothing_in_flight(
        self,
    ):
        """The replacement check, fired directly: a divergence with no window
        to license it is the lost-consume form §4.6 forbids."""
        dut, bpu, ftq = build(records=())
        dut._next_lookaheadPC[0] = 0x3000
        dut._next_windows_in_flight[0] = 0
        with pytest.raises(AssertionError, match="in flight"):
            cycle(dut, make_tick_req())

    def test_the_weak_check_has_teeth_on_an_over_bound_window_count(self):
        """ADR-0049 §8: `in_flight <= predict_latency x maxFTPerCycle`.  With
        latency 1 that is one, and the check is what catches a record that was
        accepted but never consumed."""
        dut, bpu, ftq = build(records=())
        dut._next_windows_in_flight[0] = 2
        with pytest.raises(AssertionError, match="exceed the bound"):
            cycle(dut, make_tick_req())


# ---------------------------------------------------------------------------
# Pin 4 — the kill set on a squash or a front reset
# ---------------------------------------------------------------------------


def squash_req(squash_pc=0x9000, bb_idx=5):
    return make_tick_req(
        bc_commit_squash=[True],
        commit_info=[CommitInfo(pc=squash_pc, mispredictInst=None)],
        bc_bb_idx=[bb_idx],
    )


class TestBACV2SquashDiscardsTransport:
    """§3.9's kill set, restricted to its committed-front triggers: "a commit
    squash or a resteer voids all in-flight windows".  The reason is concrete:
    `ftq_squash` already flushed the FTQ, so a record that finalizes after the
    squash would re-insert a dead path.

    The resteer trigger left with ADR-0052 D16 #116; the two surviving arms are
    the commit squash and §3.5's `clear_states`, which is why the group is now
    named for what it can actually be driven with."""

    def test_a_squash_discards_the_record_that_was_about_to_be_consumed(self):
        dut, bpu, ftq = build(records=(), initial_pc=0x1000)

        cycle(dut, make_tick_req())  # N: window at 0x1000 accepted
        assert dut._next_windows_in_flight[0] == 1

        # N+1: the squash arrives BEFORE the consume leg would take delivery.
        cycle(dut, squash_req(0x9000))
        assert (
            ftq.inserts == []
        ), "the squashed window was inserted on the cycle of the squash"
        assert dut.get_pc(0) == 0x9000
        assert dut._next_lookaheadPC[0] == 0x9000
        assert dut._next_windows_in_flight[0] == 0

        # Keep running: the discarded record must never resurface.  Four cycles
        # is more than the latency, so an un-voided record would have landed.
        for _ in range(4):
            cycle(dut, make_tick_req())
        assert ftq.inserts, "nothing was ever inserted after the squash"
        assert not any(
            i.ftq_start_pc == 0x1000 for i in ftq.inserts
        ), "the squashed window re-entered the FTQ"
        assert all(
            i.ftq_start_pc >= 0x9000 for i in ftq.inserts
        ), "an insert from before the squash appeared after it"
        assert dut.get_pc(0) >= 0x9000
        assert (
            dut._next_lookaheadPC[0] == dut.get_pc(0)
            or dut._next_windows_in_flight[0] > 0
        ), "§4.6: diverged with nothing in flight"

    def test_the_bpu_s_in_flight_window_and_latched_record_are_both_voided(self):
        """§3.9's kill set has two halves and this pins both, on the BPU's own
        views: the accepted-but-unfinalized window and the skid entry
        (ADR-0049 §8: "a global squash clears the skid and all in-flight
        records").

        The skid is observed one cycle AFTER the squash because that is when the
        void reaches it: BAC raises the mark inside its own tick, which runs
        ahead of the BPU drain, and `up_commit` is the only writer of the view
        BAC reads."""
        dut, bpu, ftq = build(records=())
        cycle(dut, make_tick_req())  # accept W0
        # `bpu` is the harness's scripted wrapper; the transport lives in the
        # REAL child, which is what these reads must go through (`dut.bpu`).
        assert inflight_empty(dut.bpu)  # finalize already drained it
        assert dut.bpu.finalized_record(0) is None  # committed at the next edge

        cycle(dut, make_tick_req())  # consume W0 + accept W1
        assert inflight_empty(dut.bpu)
        cycle(dut, squash_req(0x9000))  # the squash voids what W1 left behind
        assert inflight_empty(
            dut.bpu
        ), "the accepted window survived the squash"
        cycle(dut, make_tick_req())
        assert (
            dut.bpu.finalized_record(0) is None
        ), "the latched record survived the squash"
        assert not any(
            i.ftq_start_pc == 0x1020 for i in ftq.inserts
        ), "W1, accepted before the squash and latched after it, was inserted"

    def test_clear_states_voids_the_transport_too(self):
        """§3.5's reset is a committed-front reset: the outstanding window and
        the latched record go with it."""
        dut, bpu, ftq = build(records=())
        cycle(dut, make_tick_req())  # accept W0 at 0x1000
        assert dut._next_windows_in_flight[0] == 1
        dut.clear_states(0, 0x9000)
        assert dut._next_windows_in_flight[0] == 0
        assert dut.get_pc(0) == 0x9000 and dut._next_lookaheadPC[0] == 0x9000
        for _ in range(3):
            cycle(dut, make_tick_req())
        assert not any(
            i.ftq_start_pc == 0x1000 for i in ftq.inserts
        ), "clear_states left a dead record to be consumed"


# ---------------------------------------------------------------------------
# Pin 6 — the L2-OFF control: the synchronous path and the strong assert
# ---------------------------------------------------------------------------


def one_cycle_resp(req):
    return BPUPredictFTResp(
        valid=True,
        hist_full=False,
        bb_idx=ONE_CYCLE_BB_IDX,
        taken_mask=0,
        terminal_idx=-1,
        pred_target=0,
    )


class TestBACV2L2OffControlUnchanged:
    """Ruling A: "the one-cycle path stays normative and byte-identical when L2
    is off, and the split legs exist only when it is on"."""

    def test_the_one_cycle_insert_still_lands_in_the_accepting_cycle(self):
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=one_cycle_resp)
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1, (
            "with the transport dark the FT is still produced and inserted in "
            "the same tick — nothing waits for a finalize"
        )
        assert ftq.inserts[0].ftq_bb_idx == ONE_CYCLE_BB_IDX
        assert dut.get_pc(0) == 0x1020
        assert dut._next_lookaheadPC[0] == 0x1020
        assert dut._next_windows_in_flight[0] == 0, (
            "the consume leg's bookkeeping is inert with L2 off"
        )
        assert dut._next_consumed_record[0] is None

    def test_the_strong_parity_assert_stays_armed_when_l2_is_off(self):
        """The disarm is scoped: the one-cycle invariant still guards every
        composed run, which is how 2A.3's reset-site enumeration keeps its
        teeth."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut._next_lookaheadPC[0] = 0x3000  # one register moved: illegal at L0
        with pytest.raises(AssertionError, match="one-cycle configuration"):
            cycle(dut, make_tick_req())

    def test_a_squash_with_l2_off_touches_no_transport_state(self):
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq)
        dut.set_status(0, FTP_RUNNING)
        dut.set_pc(0, 0x1000)
        cycle(dut, squash_req(0x9000))
        assert dut.get_pc(0) == 0x9000
        assert dut._next_windows_in_flight[0] == 0
        assert (
            dut.bpu.finalized_record(0) is None
        ), "with the transport dark there is no finalize stage and no skid"
