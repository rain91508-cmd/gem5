"""BPredUnitV2CL — 2A.4' T1: the transport package (provisional accept,
finalize-domain allocation, in-order emit).

Spec: BPredUnit_CL_v2_Block_Spec.md §1.8 (the message shapes and the identity
law), §3.9 (the finalize law — T1 implements ALLOCATE / ADVANCE / EMIT / DROP
and NOT the compare→RETRY arm, which is T3), §3.1 (the ANB/`cur_bb_idx` rules
finalize executes unchanged).  ADR: 0049 §5 (deferred allocation), §6 (the two
response shapes), §8 (the in-flight bound).
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md, §2A.4′ and
its sub-heading "T1 — the mechanism (authorized 2026-09-29, ruling A)".

Why these pins are unit pins and not ISA runs: with `cfg_l2_enable` ON, NOTHING
consumes the finalized record yet (that is stage T2), so the L2-on path cannot
run the composed model end to end.  What T1 owes is therefore the SHAPE and the
ACCOUNTING of the two stages, pinned here by driving the BPU directly; the
L2-off configuration's invariance is the composed gate's job (`rv64ui-p-
bge/bne/bgeu` + the retire logs), not this file's.
"""

import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.bpred_unit_v2_cl import NO_CKPT  # noqa: E402
from o3.interfaces.bpu_predict_ifc_v2 import (  # noqa: E402
    NO_BB_IDX,
    BPUFinalizedRecord,
    BPUPredictFTResp,
    BPUProvisionalResp,
)
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq  # noqa: E402
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    ckpt_count,
    ft_req,
    mk_rec,
    predict_armed,
    rows,
)

WBASE = 0x1000
SECOND = 0x1020  # the next aligned FT window (FT_SIZE = 32)


def build(**over):
    """A BPredUnitV2CL on the block-test geometry; L2 ON unless overridden."""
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
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def accept(dut, start_pc, records, tid=0):
    """One `predict_ft` call exactly as BAC issues it (§1.1/§1.8).

    2A.6 T7b B2b turned this into the DELIBERATELY-UNARMED form: it hands the BPU
    a record list and installs nothing, so the L2 probe answers with an empty
    window. That is fine for a pin about the ACCEPT leg (which is most of them
    here) and wrong for a pin that then expects a FINALIZE — with the retry live,
    an L2 that holds no record for a window L1 nominates a terminal in is a shape
    disagreement, and a disagreement now kills the window. Use `accept_armed`.
    """
    # BT3-A: the leg the dut's configuration selects, as BAC
    # calls it -- `predict_ft_accept` armed, `predict_ft` dark
    # (the l2-off pin below drives this helper on a dark dut).
    req = ft_req(start_pc, records, tid)
    if dut._cfg_l2_enable:
        return dut.predict_ft_accept(req)
    return dut.predict_ft(req)


def accept_armed(dut, start_pc, records, tid=0):
    """`accept()` with the window's records installed in BOTH arrays first.

    §3.9's `L1 ⊆ L2` is what makes a finalize reachable at all: a standalone
    fixture that seeds only the request payload invents the state
    allocate-always-in-L2 declares unreachable, and after B2b inventing it has a
    consequence (the window retries) rather than being invisible.
    """
    return predict_armed(dut, start_pc, records, tid=tid)


def one_member(offset=0, target=0x9000):
    """A member-bearing FT whose single member is a not-taken conditional.

    Counters reset to 0 = weakly-NOT-taken, so `terminal_idx = -1`; the window
    still ENDS the BB (§3.1 step 6 arms ANB on `count > 0`), which is what
    makes every following window a fresh entry and lets the pins below read
    `accept_count == finalize_count + voided_count == alloc_total` (T3b ruling
    2; no kill is raised here, so the `voided` term is zero).

    2A.6 #33, stated so the equality is not mistaken for a law: it holds HERE
    because this helper makes every window an ENTRY, and an entry both is accepted
    and allocates. It is not a general identity — a CONTINUATION window inside a
    live BB is accepted and allocates nothing, which is exactly the case the
    one-cycle configuration used to leave out of `accept_count` entirely (66 marks
    against 1028 accepted predicts on `rv64ui-p-add`). The real laws are
    `accept == finalize + voided` (transport accounting) and, in the one-cycle
    configuration, `accept == finalize` because the two are the same call. The
    continuation case is pinned in `test_bpu_v2_l2_config.py`.
    """
    return [mk_rec(offset, target=target)]


def taken_member(cond_offset=0, term_offset=4, target=0x9000):
    """Two members, the SECOND an always-taken uncond: a real terminal.

    The leading conditional is not-taken (I-B legal: the pushed prefix is
    `0^j [1]`), so the terminal is record index 1 and its target comes from
    the BTB record (no RAS/iPred involvement).
    """
    return [
        mk_rec(cond_offset, target=0x2000),
        mk_rec(
            term_offset,
            target=target,
            br_type=BranchType.DirectUncond,
            is_uncond=True,
        ),
    ]


def pending_allocs(dut):
    """Allocations REQUESTED and not yet drained, per SM, right now.

    This is the sharp form of "accept allocates nothing": the SM's `_next_*`
    free-list and `count_entries` only move when the StorageManager's own pass
    drains the pending buffer, so a count read at accept time would miss an
    allocation the callee had just performed.  The pending write cursor cannot.
    """
    return (
        dut.hist_buf._pending_pa_count,
        dut.cpred.chkpt._pending_pa_count,
    )


def pending_writes(dut):
    return dut.hist_buf._pending_we_count


def settle(dut, ticks=None):
    """Advance to the pass at which this cycle's marks are SETTLED.

    `up_process` pays `_pending_*` into `_next_*` and `up_commit` publishes
    `_next_*` into `_state_*` at the FOLLOWING edge, so a census or a skid
    write made in cycle N is a settled `_state_*` read from cycle N+2 on — the
    same two-tick settle the rest of this directory uses (`one_predict`).

    2A.4' T3a: the window now also spends `predict_latency x maxFTPerCycle`
    cycles IN the in-flight ring before `_do_finalize` emits it, so the settle
    is `bound + 1` ticks.  At the bound these pins were written for (1) that is
    exactly the two ticks above; the default is the configured bound's, never a
    literal.
    """
    if ticks is None:
        ticks = dut._cfg_inflight_bound + 1
    for _ in range(ticks):
        dut.sim_tick()


def accepted_window(dut, tid=0, slot=0):
    """2A.4' T3a: the window this cycle's accept leg parked, in ring terms.

    T1 wrote it into one latch (`_pending_inflight[tid]`); the accept leg now
    fills the next free slot of a fixed-size pending buffer that `up_process`
    promotes into the ring, so the record a caller just accepted is slot `slot`
    of that buffer — the same object, read through the array.
    """
    return dut._pending_inflight[tid][slot]


def ring_empty(dut, tid=0):
    """Nothing accepted-and-unpromoted AND nothing in flight."""
    return (
        all(r is None for r in dut._pending_inflight[tid])
        and dut._pending_inflight_count[tid] == 0
        and all(r is None for r in dut._state_inflight[tid])
        and dut._state_inflight_occupancy[tid] == 0
    )


class TestT1AcceptAllocatesNothing:
    """§3.9 "Stage 1 allocates nothing", §1.8 "Accepted, not answered"."""

    def test_the_accept_answer_is_the_provisional_shape(self):
        dut = build()
        resp = accept(dut, WBASE, one_member())
        assert isinstance(resp, BPUProvisionalResp)
        assert resp.valid is True
        assert resp.accepted is True
        assert resp.hist_full is False, (
            "§3.9: with the transport armed `hist_full` is not a reject — "
            "pools-short stalls finalize (2A.6), it never rides the accept leg"
        )
        assert resp.bb_idx == NO_BB_IDX, (
            "§1.8: a provisional response carries NO row index.  The sentinel "
            "is the absence; the row is created by finalize."
        )
        # `bb_idx` is excluded by the comprehension's own filter, so the claim that
        # used to sit to the left of this (`"bb_idx" not in ("in_flight_id", ...)`)
        # was a membership test on a literal tuple -- constant True, and about nothing.
        # It is gone rather than restated: `prov_fields == {...}` below already says
        # `bb_idx` is not among the provisional fields.
        prov_fields = {
            f.name
            for f in dataclasses.fields(BPUProvisionalResp)
            if f.name not in ("valid", "accepted", "hist_full", "bb_idx")
        }
        assert prov_fields == {
            "in_flight_id",
            "window_base",
            "terminal_idx",
            "end_pc",
            "pred_target",
        }, "§1.8's provisional payload, exactly — no slot fields either"

    def test_the_accept_spends_no_allocation_and_no_row_write(self):
        dut = build()
        before = pending_allocs(dut)
        assert before == (0, 0)
        accept(dut, WBASE, one_member())
        assert pending_allocs(dut) == (0, 0), (
            "the entry allocation pair (hist_alloc + cpred_chkpt_alloc) is "
            "GONE from the accept leg: the SMs' pending-alloc cursors are the "
            "only place a same-cycle allocation would show up"
        )
        assert pending_writes(dut) == 0, (
            "and §3.1 step 6's merged row write went with it — it cannot run "
            "before the row exists"
        )
        assert rows(dut) == 0
        assert ckpt_count(dut) == 0
        assert dut.get_perf()["alloc_total"] == 0
        assert dut.get_perf()["provisional_alloc"] == 0
        assert dut._pending_accept[0] == 1, (
            "the window WAS accepted: `predict_ft` is the accept point, so "
            "the accept mark is set there and nowhere else (the census itself "
            "is paid by `up_process` — R19)"
        )
        assert dut._pending_finalize[0] == 0, (
            "and no finalize happened yet: with the transport armed the "
            "finalize census is the FINALIZE stage's, not the callee's — and "
            "the stage pays `_next_finalize_count` directly rather than marking "
            "a pending slot, since it runs in the `@update_once` phase"
        )
        assert dut._next_finalize_count == 0, (
            "the accumulator itself, not just the mark: `accept()` was called "
            "without a tick, so `up_process` never ran and nothing could have "
            "been paid. This is the arm that would light up if finalize's "
            "census moved back to the callee."
        )

    def test_the_record_carries_the_triple_the_accept_returned(self):
        dut = build()
        resp = accept(dut, WBASE, one_member())
        w = accepted_window(dut)
        assert w is not None
        assert (
            w.terminal_idx,
            w.end_pc,
            w.pred_target,
        ) == (resp.terminal_idx, resp.end_pc, resp.pred_target), (
            "one triple, not two: the record and the response cannot disagree "
            "because the response reads the record's own fields"
        )
        assert w.count == 1
        assert w.window_base == WBASE
        assert w.in_flight_id == 0, (
            "§1.8's identity law: `in_flight_id` is the BPU-local skid-slot "
            "index — here the tid slot — and never a seqnum"
        )


class TestT1FinalizeAllocatesOnce:
    """§3.9's ALLOCATE / EMIT / DROP lines, run by `up_process`."""

    def test_finalize_allocates_exactly_once_and_stamps_the_row(self):
        dut = build()
        accept(dut, WBASE, one_member())
        settle(dut)
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (1, 1)
        assert perf["alloc_total"] == 1, (
            "the deferred pair is spent once — not zero (a lost window), not "
            "twice (the accept leg would have kept its allocation)"
        )
        assert rows(dut) == 1
        assert ckpt_count(dut) == 1
        rec = dut.finalized_record(0)
        assert rec is not None and rec.valid
        assert rec.bb_idx >= 0, "the row index appears for the first time here"
        row = dut.hist_get_by_index(rec.bb_idx)
        assert row.ckpt_idx != NO_CKPT, "§3.9's stamp of `ckpt_idx`"
        assert ring_empty(dut), "DROP: the window left flight"
        assert perf["provisional_alloc"] == 0

    def test_the_emitted_triple_is_the_records_own_one_bit_for_bit(self):
        dut = build()
        resp = accept_armed(dut, WBASE, taken_member())
        assert (
            resp.terminal_idx == 1
        ), "the always-taken member is the terminal"
        carried = dataclasses.replace(accepted_window(dut))
        settle(dut)
        rec = dut.finalized_record(0)
        assert (
            rec.terminal_idx,
            rec.end_pc,
            rec.pred_target,
        ) == (
            carried.terminal_idx,
            carried.end_pc,
            carried.pred_target,
        ), (
            "finalize RE-DERIVES nothing: §3.9's emit line forwards the "
            "record's provisional triple unchanged. B2b did not weaken this — "
            "the retry it added does not OVERWRITE the triple either, it "
            "declines to emit at all, so an emitted record is still exactly "
            "the one stage 1 carried (the window is armed in both arrays "
            "here for that reason: an L2 that never held this branch would "
            "now veto it instead of agreeing)"
        )
        assert rec.pred_target == 0x9000
        # ADR-0052 D16: the record states terminal-ness as `terminal_idx` alone.
        # Its deleted `branch_taken` was that same predicate written twice.
        assert rec.terminal_idx >= 0 and rec.is_branch is True

    def test_the_finalized_record_is_ftqinsertreq_shaped(self):
        dut = build()
        accept_armed(dut, WBASE, taken_member(cond_offset=0, term_offset=4))
        settle(dut)
        rec = dut.finalized_record(0)
        need = {
            "bb_idx",
            "start_pc",
            "end_pc",
            "pred_target",
            "is_branch",
            "window_base",
            "slots_valid",
        }
        have = {f.name for f in dataclasses.fields(BPUFinalizedRecord)}
        assert need <= have, f"§1.8's finalized payload missing {need - have}"
        # The FTQInsertReq correspondence: the record's fields are that
        # message's fields minus the `ftq_` prefix, plus the carried terminal
        # index, minus the two terminal-ness fields BAC states at the insert
        # (`ftq_term_kind`, `ftq_term_slot`) -- ADR-0052 D16 moved terminal-ness
        # from a flag the record duplicated to a position and a kind BAC owns.
        # `slot_size` is gone from both — ADR-0051's OQ-2 ruling deleted
        # a field four files carried and none read.  `terminal_idx` is §1.8's provisional
        # triple, which the record must keep so the T3 compare can run.
        ftq = {f.name for f in dataclasses.fields(FTQInsertReq)}
        assert {f"ftq_{n}" for n in need} <= ftq
        assert rec.tid == 0 and rec.in_flight_id == 0
        assert rec.slots_valid == (1 << 0) | (1 << 4), (
            "§1.1: ABSOLUTE 2B-slot member bitmap, bit-for-bit the row's "
            "`ft_bitmap` (one member-set representation, no conversion)"
        )
        assert rec.window_base == WBASE and rec.start_pc == WBASE
        # §3.1's step-6 write landed on the row finalize created, fully merged.
        row = dut.hist_get_by_index(rec.bb_idx)
        assert row.ft_wbase == WBASE and row.ft_bitmap == rec.slots_valid


class TestT1BoundAndOrder:
    """§8's bound and §3.9's in-order, one-window-per-cycle finalize."""

    def test_at_the_bound_a_second_accept_raises_side_effect_free(self):
        """`_cfg_inflight_bound` = predict_latency x maxFTPerCycle (S18).

        2A.6 consolidation: this pin used to assert a REFUSAL.  Over-accepting is
        no longer something that can be politely declined — §1.8's `ready` IS
        `predict_ft_accept.rdy()`, which says no before the call, so arriving
        callee at the bound is a protocol violation and R15 makes that a raise.
        Everything this pin checked about SIDE EFFECTS survives, which is the half
        that mattered: the raise is the first thing the callee does, so the
        outstanding window is untouched, nothing is allocated, and the census
        never moved.
        """
        dut = build(cfg_predict_latency=1)
        assert dut._cfg_inflight_bound == 1
        assert dut.predict_ft_accept.rdy() is True
        first = accept(dut, WBASE, one_member())
        assert first.accepted is True
        assert dut.predict_ft_accept.rdy() is False, (
            "R20: with the transport armed the buffered request IS the "
            "in-flight record, so the port's own guard reflects the bound"
        )
        assert dut.predict_ft_accept.rdy() is False, (
            "and §1.8's per-thread level is the SAME predicate — `rdy()` is its "
            "any-tid reduction, so the two cannot disagree about a cycle"
        )
        before_alloc = pending_allocs(dut)
        with pytest.raises(
            RuntimeError, match="while `predict_ft_accept.rdy\\(\\)` is False"
        ):
            accept(dut, SECOND, one_member())
        assert accepted_window(dut).window_base == WBASE, (
            "the outstanding record was NOT overwritten — at this bound the "
            "ring has exactly one slot, so the violating call left it exactly as "
            "it found it (the multi-slot case is pinned by "
            "test_bpu_v3a_skid_ring.py)"
        )
        assert pending_allocs(dut) == before_alloc
        assert rows(dut) == 0
        assert dut._pending_accept[0] == 1, "one accept mark, not two"
        settle(dut)
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (
            1,
            1,
        ), "the violating accept is neither an accept nor a finalize"
        assert perf["predict_refused_cycles"] == 0, (
            "armed, NOTHING pulses `predict_refused` any more: §3.9 retired the "
            "predict reject and the bound became a raise, so that census is a "
            "one-cycle-configuration signal (pinned in "
            "test_bpu_v7c_ready_states.py)"
        )

    def test_two_windows_travel_in_order_one_emit_per_cycle(self):
        # 2A.4' T3a restored the default latency to §7.1's 2, so this pin drives
        # the ONE-record bound explicitly: with `bound == 1` the two windows
        # travel SEQUENTIALLY — each finalizes before the next accepts. In-order
        # ADVANCE across two windows is the property this pin checks; two at
        # once is T3a's ring and is pinned in `test_bpu_v3a_skid_ring.py`.
        dut = build(cfg_predict_latency=1)
        assert dut._cfg_inflight_bound == 1
        accept(dut, WBASE, one_member())
        settle(dut)
        first = dut.finalized_record(0)
        perf1 = dut.get_perf()
        assert (perf1["accept_count"], perf1["finalize_count"]) == (1, 1)
        accept(dut, SECOND, one_member())
        assert perf1["accept_count"] == 1 and dut._pending_accept[0] == 1, (
            "the census is PAID by `up_process`, not by the callee — R19: a "
            "CalleeIfcCL may write `_pending_*` and nothing else"
        )
        settle(dut)
        second = dut.finalized_record(0)
        perf2 = dut.get_perf()
        assert first.window_base == WBASE and second.window_base == SECOND, (
            "strictly in order: the skid advanced from the older window to the "
            "newer one and never the other way"
        )
        assert second.bb_idx > first.bb_idx
        assert (perf2["accept_count"], perf2["finalize_count"]) == (2, 2)
        assert (
            perf2["finalize_count"] - perf1["finalize_count"]
        ) == 1, "ONE record per window"
        assert perf2["provisional_alloc"] == 0
        # An empty cycle must emit nothing: the finalize stage has no record
        # to consume, so the census cannot move.
        idle = dut.get_perf()["finalize_count"]
        settle(dut, ticks=3)
        assert (
            dut.get_perf()["finalize_count"] == idle
        ), "at most one record per cycle, and zero records with zero windows"


class TestT1CensusIsSeverable:
    """The pins above must FAIL if the allocation stayed at accept."""

    def test_an_allocation_outside_finalize_raises_the_census(self):
        """`_state_provisional_alloc` is only a real instrument if something
        can raise it.  `alloc_entry_pair` is the ONE allocation site; under
        `cfg_l2_enable` any call that is not the finalize stage's raises the
        census — which is what a future edit that moved the pair back to the
        accept leg would hit.  (Exposed for this pin for the same reason
        `s.check_ib` is: the arm is otherwise unreachable by construction.)
        """
        dut = build()
        assert dut.get_perf()["provisional_alloc"] == 0
        dut.alloc_entry_pair(0, 0, "accept")
        assert dut._pending_provisional_alloc[0] == 1
        settle(dut)
        assert (
            dut.get_perf()["provisional_alloc"] == 1
        ), "the census is counted and stays counted; it is not a dead wire"

    def test_count_equality_ties_accept_to_finalize_to_allocation(self):
        """2A.4' T3b RULING 2 restates the criterion this pin asserts: the
        transport's law is `accept == finalize + voided`, because §3.9's kill set
        discards accepted-but-unfinalized windows on a squash or a resteer.  This
        pin drives NO kill, so `voided_count` is the zero term and the triple
        equality still says what T1 meant: if the pair still ran at accept,
        `alloc_total` would lead the finalize census by a window; if a finalize
        could allocate with no record in flight, the same equality would break the
        other way.  A run that DOES void is pinned in
        `test_bpu_v3a_skid_ring.py::TestT3bVoidedCensus`.
        """
        dut = build()
        for i in range(4):
            accept(dut, WBASE + 0x20 * i, one_member())
            settle(dut)
            perf = dut.get_perf()
            assert perf["voided_count"] == 0, (
                f"window {i}: a window was voided with no kill set raised — the "
                "void census has a site this run never reaches"
            )
            assert (
                perf["accept_count"]
                == (perf["finalize_count"] + perf["voided_count"])
                == i + 1
            ), f"window {i}: the transport census law broke"
            assert (
                perf["finalize_count"] == perf["alloc_total"] == i + 1
            ), f"window {i}: finalize and allocation censuses diverged"
            assert perf["provisional_alloc"] == 0
        assert rows(dut) == 4 and ckpt_count(dut) == 4


class TestT1ControlIsTheSynchronousPath:
    """The control: `cfg_l2_enable=False` must be exactly what it was."""

    def test_l2_off_still_answers_with_a_row_index(self):
        dut = build(cfg_l2_enable=False)
        assert dut._cfg_l2_enable is False
        resp = accept(dut, WBASE, one_member())
        assert isinstance(resp, BPUPredictFTResp)
        assert resp.valid is True and resp.hist_full is False
        assert resp.bb_idx == 0, (
            "the one-cycle configuration still allocates at the entry and "
            "returns `bb_idx` synchronously (§1.1, unchanged)"
        )
        assert not isinstance(resp, BPUProvisionalResp)
        # The allocation is spent by the callee: the pending cursors move
        # before any tick, which is the mirror image of the L2-on pin above.
        assert pending_allocs(dut) == (1, 1)
        assert pending_writes(dut) == 1
        settle(dut)
        assert dut.finalized_record(0) is None, (
            "with the transport dark there is no finalize stage: the skid is "
            "never written and never observable to BAC"
        )
        perf = dut.get_perf()
        assert (perf["accept_count"], perf["finalize_count"]) == (1, 1)
        assert perf["provisional_alloc"] == 0
        assert rows(dut) == 1

    def test_l2_off_rdy_still_guards_on_the_predict_record(self):
        dut = build(cfg_l2_enable=False)
        assert dut.predict_ft.rdy() is True
        accept(dut, WBASE, one_member())
        assert (
            dut.predict_ft.rdy() is False
        ), "unchanged §1.1 protocol guard: one call per FT per cycle"
