"""BPredUnitV2CL — the L1/L2 configuration surface (plan 2A.1).

Spec: BPredUnit_CL_v2_Block_Spec.md §7.1 (parameters), §1.8/§3.9 (what they
select).  ADR: 0049 §2/§12.  Plan: 2026-09-28-plan-2a-l1-l2-transport.md 2A.1.

2A.1 adds ONLY the surface: the knobs, and an L2 array that exists when enabled
and is touched by nothing.  That last part is what the inertness pins below
prove.  Their premise — that the transport could be built at zero latency and
that no cycle value may move until the latency opens — was SUPERSEDED on
2026-09-29 by ruling A: the accept/finalize split cannot be inert at latency 0
(BAC's `up_tick` precedes the BPU's `up_process`), so `cfg_l2_enable` now selects
the transport as well as the array.  What the pins still guard is the narrower,
still-true half: the ANSWER must not change, and the L2 array must stay empty
until a stage actually probes it.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowReq  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    mk_rec,
    predict,
)
from test_bpu_v2_btb_install import correct  # noqa: E402

WBASE = 0x1000


def build(**over):
    """A BPredUnitV2CL with the block-test geometry, plus any 2A.1 overrides."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    cfg = dict(
        cfg_cpred_type="gshare",
        cfg_hist_depth=16,
        cfg_ghr_width=8,
        cfg_num_counters=256,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_ras_depth=8,
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def one_predict(dut):
    """One real `predict_ft` (allocates a row) and the ticks that commit it.

    2A.4' T3a: the window now spends `predict_latency x maxFTPerCycle` cycles in
    the in-flight ring before `_do_finalize` emits it, and one more edge before
    the record is in the `_state_*` view a reader sees — so the settle is
    `bound + 1` ticks, which is exactly the two ticks these pins used at bound 1
    and says out loud where the extra cycle at a wider bound comes from.
    """
    resp = predict(dut, WBASE, [mk_rec(0, target=0x9000)])
    for _ in range(dut._cfg_inflight_bound + 1):
        dut.sim_tick()
    return resp


def read_l2(dut, pc):
    """L2's window read, through the port of the bank that owns `pc` (#52)."""
    return dut.l2.banks[dut.l2.bank_of(pc)].window_req(
        BTBWindowReq(start_pc=pc, tid=0)
    )


class TestL2ConfigurationSurface:
    """§7.1: the knobs exist, and the L2 array is sized as ADR-0049 §2 says."""

    def test_the_default_configuration_builds_no_l2_array(self):
        b = build()
        assert b._cfg_l2_enable is False
        assert getattr(b, "l2", None) is None, (
            "L2Enable=false constructs no L2 array. NOTE the reason for the "
            "conditional form is memory/elaboration cost, not the timing story "
            "first written here: a `None` placeholder was measured (merged tree, "
            "fixed perm seed, plus a schedule dump) to change NEITHER the cycle "
            "count NOR the realized order — as do inert public and private "
            "attributes. The +1874 I attributed to it was my own A/B confound."
        )
        # 2A.4' T6 (amend, not delete): the SAME law governs the second
        # DIRECTION stage — cPred-L2 is constructed with the transport and by
        # nothing else, so the one-cycle configuration still holds exactly ONE
        # counter table and the dark tree stays bit-identical.
        assert getattr(b, "cpred_l2", None) is None, (
            "L2Enable=false constructs no cPred-L2 either (§7.1: the two-stage "
            "direction path is selected by `L2Enable`, like the two-stage "
            "target path); a second counter table in the dark configuration "
            "would be an unused port elaborated into the gate tree"
        )
        assert b.cfg_cpred_l2_type == "gshare", (
            "T6: the knob EXISTS and defaults to gshare even while inert — "
            "validating it only when the transport is armed would leave its "
            "failure mode unseen by every composed run"
        )

    def test_enabling_builds_the_l2_geometry(self):
        """`L2Sets = 16 × L1Sets`, `L2Ways >= L1Ways`, same window structure.

        RESTATED 2026-10-08 under ADR-0050 R11, which moved the value this test
        used to read literally: `L2Ways = 8` became 4.  Not taste.  `L1 ⊆ L2` is
        what makes L2 the refill authority (§3.9) and it is a CAPACITY property, so
        `ways(L2) >= ways(L1)` became a construction law, and the shipped point sat
        down ON that boundary because the extra ways measured as pure cost: median
        (48023 cycles) and dhrystone's counters are identical at 4 and at 8, while
        ziccid at 8 pays 121 pool-pressure evictions and 18 retries and pays neither
        at 4.  L2 keeps its role through its SETS — 4x L1's window capacity.
        """
        b = build(cfg_l2_enable=True)
        assert getattr(b, "l2", None) is not None
        assert (
            b.l2._cfg_num_sets == b.btb._cfg_num_sets * 16
        ), "L2 sets must be the multiplier times L1's (§7.1 `L2SetsMultiplier`)"
        assert b.l2._cfg_ways >= b.btb._cfg_ways, (
            "R11: with fewer ways than L1, L2 can replace a window L1 still "
            "carries — the one shape §3.9's add-only refill cannot repair"
        )
        assert b.l2._cfg_ways == 4, (
            "the shipped point sits ON the R11 boundary; the measurement is in the "
            "docstring, not in this number's inertia"
        )
        assert (
            b.l2._cfg_ft_size == b.btb._cfg_ft_size
        ), "L2 is the SAME window organization, not a second array design"
        assert b.l2._cfg_slots == b.btb._cfg_slots
        # 2A.4' T6 (amend): the direction stage's own geometry — same engine
        # CLASS (plan T6 point 1: "the same family at a larger geometry", which
        # is what makes this gshare-vs-gshare rather than a TAGE landing), a
        # LARGER table, and the bank field §10 requires.
        assert getattr(b, "cpred_l2", None) is not None
        assert type(b.cpred_l2) is type(b.cpred), (
            "cPred-L2 is the same frozen cPred_v2 port surface at a different "
            "geometry, not a second predictor design"
        )
        assert (
            b.cpred_l2._cfg_num_counters > b.cpred._cfg_num_counters
        ), "the L2 counter table is the larger geometry the plan names"
        assert b.cpred_l2._cfg_num_banks >= 2, (
            "ADR-0049 §10: the bank bit comes from the PC's 2-byte slot field, "
            "which needs at least two banks to exist at all"
        )
        assert b.cpred._cfg_num_banks == 1, (
            "cPred-L1 keeps §1.6.2's unbanked rule verbatim — the fold above "
            "the bank bit is the L2 stage's law and must not reach L1"
        )

    def test_predict_latency_is_stored_and_defaults_to_two(self):
        """2A.4' T3a restores §7.1's architectural default of 2.  T2b had
        lowered it to the depth the storage could keep (one record per tid) and
        RAISED on anything above that; the accept skid is now a ring of exactly
        `predict_latency x maxFTPerCycle` slots, so the default is the spec's
        again and `params.py` carries the same value."""
        b = build(cfg_l2_enable=True)
        assert b._cfg_predict_latency == 2
        assert (
            b._cfg_inflight_bound == 2
        ), "bound == latency x maxFTPerCycle (S18), and the ring is that deep"
        assert len(b._state_inflight[0]) == b._cfg_inflight_bound, (
            "the ring is SIZED FROM the bound at construct time — there is no "
            "literal depth anywhere for the two to disagree"
        )
        assert b._cfg_bpu_latency == 1, (
            "S9: the L1 stage answers in the cycle it is asked; latency is the "
            "L2's, and it is generic — nothing may assume a particular value"
        )

    def test_a_latency_of_two_is_constructible_and_sizes_the_ring(self):
        """2A.4' T3a DROPS T2b's `latency > 1` raise.  That guard was honest
        while the skid held one record — refusing beat degrading — but its
        premise was the storage, not the specification, and the storage now
        keeps the whole bound.  What must still be refused is a bound the ring
        cannot be sized from."""
        b = build(cfg_l2_enable=True, cfg_predict_latency=2)
        assert b._cfg_inflight_bound == 2
        assert len(b._pending_inflight[0]) == 2
        assert len(b._next_inflight[0]) == 2
        assert len(b._next_inflight_age[0]) == 2

    def test_a_latency_of_three_sizes_the_ring_to_three(self):
        """No hard-coded 2: the depth is the configuration, not a constant this
        file happens to have tested."""
        b = build(cfg_l2_enable=True, cfg_predict_latency=3)
        assert b._cfg_inflight_bound == 3
        assert len(b._next_inflight[0]) == 3

    def test_a_zero_latency_with_l2_enabled_is_rejected(self):
        with pytest.raises(
            ValueError, match="cfg_predict_latency must be >= 1"
        ):
            build(cfg_l2_enable=True, cfg_predict_latency=0)

    def test_l2_with_fewer_ways_than_l1_is_rejected(self):
        """ADR-0050 R11: the two arrays' way RATIO is a construction law, not a
        performance knob, because `L1 ⊆ L2` is what makes L2 the refill authority.

        Measured while it was still only a comment, at L1 8 / L2 4 on
        `rv64uziccid-p-ziccid --l2 2`: 19,713 subset samples, EVERY one
        `L2 win_count=0` (L2 had replaced the whole window L1 still carried),
        6,551 shape retries that performed ZERO fills of either array
        (`retry_fill_btb = 0`, `retry_fill_cpred = 0` — the fill leg runs only when
        L2's answer is non-empty), and no halt inside 20,000 cycles.  This raise is
        that same configuration saying its name instead of spinning.
        """
        with pytest.raises(
            ValueError, match="cfg_l2_ways must be >= cfg_btb_ways"
        ):
            build(cfg_l2_enable=True, cfg_btb_ways=8, cfg_l2_ways=4)

    def test_the_way_ratio_guard_is_inert_when_l2_is_dark(self):
        """Non-vacuity in the other direction, and the same shape as the latency
        guard's: the law relates TWO arrays, so with no L2 array constructed it
        must not reject an L1 geometry that has nothing to be compared to."""
        b = build(cfg_l2_enable=False, cfg_btb_ways=8, cfg_l2_ways=4)
        assert b._cfg_l2_enable is False
        assert b.btb._cfg_ways == 8, (
            "the guard must not have quietly clamped the L1 geometry it rejected "
            "in the armed case"
        )

    def test_latency_below_one_without_l2_is_not_rejected(self):
        """The guard is about the in-flight bound, so it must not fire when no
        pipeline exists — otherwise the one-cycle configuration becomes
        unconstructible for a parameter it does not use."""
        b = build(cfg_predict_latency=0)
        assert b._cfg_l2_enable is False


class TestL2IsInertUntilLatencyOpens:
    """2A.1's exit criterion, pinned: enabling L2 changes NO prediction."""

    def test_the_same_predict_gives_the_same_answer_either_way(self):
        """RULING A (2A.4' T1) amends this 2A.1 pin. What may not change is the
        ANSWER; what does change is the allocation carrier — with the transport
        armed the accept leg returns a provisional response, whose `bb_idx` is
        ABSENT by §1.8, and the row index appears for the first time on the
        finalized record. `taken_mask`/`end_pc` are not comparable: the mask is
        one-cycle-only and the end PC provisional-only."""
        from o3.interfaces.bpu_predict_ifc_v2 import NO_BB_IDX

        off = build()
        on = build(cfg_l2_enable=True)
        r_off, r_on = one_predict(off), one_predict(on)
        assert (
            r_off.valid,
            r_off.terminal_idx,
            r_off.pred_target,
        ) == (
            r_on.valid,
            r_on.terminal_idx,
            r_on.pred_target,
        )
        assert r_off.bb_idx >= 0, "the one-cycle path answers WITH a row"
        assert r_on.bb_idx == NO_BB_IDX, (
            "§1.8: a provisional response carries no `bb_idx` — stage 1 "
            "allocates nothing, so no row exists to name"
        )
        fin = on.finalized_record(0)
        assert (
            fin is not None and fin.bb_idx >= 0
        ), "the finalized record is the first place a row index appears"

    def test_nothing_ever_reaches_the_l2_array(self):
        """2A.1's inertness pin, AMENDED IN PLACE by 2A.4' T5 — the claim is now
        the OPPOSITE for the armed half, and the dark half is kept whole.

        Plan 2026-09-28 §T5 "Amends, does not delete": *with L2 on, an install
        must reach L2*.  The 2A.1/T1 form of this test asserted `count == 0`
        because the L2 probe and the allocate-always-in-L2 leg did not exist yet
        and any L2 traffic was a bug.  T5 point 3 makes reaching L2 the LAW
        (§1.8/ADR-0021's "always allocates in L2", whose antecedent ADR-0048
        moved to the resolve event), so the pin is reversed rather than removed:
        it is now the check that the dual install really is dual, which is also
        the thing that makes `L1 ⊆ L2` true by construction.

        The half that stays: with `cfg_l2_enable=False` there is no L2 array to
        reach at all and the access path's censuses cannot move.  That is the
        dark path this package must not touch, and it is the L2-off control the
        gate measures.
        """
        # ---- armed: an install MUST reach L2 (and must reach L1 in the same
        # ---- stroke, from the one install request) --------------------------
        b = build(cfg_l2_enable=True)
        one_predict(b)
        fin = b.finalized_record(0)
        assert fin is not None, "the window must have finalized to be resolved"
        # The resolve + corrective pair a mispredict really produces: the one
        # path that writes an array today (ADR-0048 R2/R6).
        correct(b, fin.bb_idx, WBASE, 0x9000, True)
        l2_hit = b.l2.committed_window(WBASE)
        assert l2_hit.count == 1, (
            "T5 point 3: the taken resolve installed into L1 only. Every install "
            "path that writes L1 must install into L2 as well — §1.8/ADR-0021's "
            "allocate-always-in-L2 is what makes L1 eviction harmless."
        )
        assert b.btb.committed_window(WBASE).count == 1, (
            "the same install still reaches L1 — point 3 adds an array, it does "
            "not move the install out of the one that prediction reads"
        )
        # The install that reached L2 carried the SAME payload to BOTH arrays: the
        # one rule applied twice, not a second copy of it.
        assert (
            b.l2.committed_window(WBASE).records[0].target
            == b.btb.committed_window(WBASE).records[0].target
            == 0x9000
        )
        # The accept probed L2 with this window's key (point 1) — one read, and
        # it happened whether or not L1 held the window.
        assert b._state_l2_reads == 1
        assert b._state_l1_subset_violation == 0
        b.assert_should_never_fire()

        # ---- dark: the one-cycle configuration touches NOTHING of the L2 ------
        d = build()
        assert getattr(d, "l2", None) is None, (
            "L2Enable=false constructs no array, so the dark path cannot reach "
            "one — the geometry pin above is the same fact from the cfg side"
        )
        # The one-cycle path allocates at accept, so the row index is on the
        # predict response itself (§3.1's synchronous answer) — and the resolve
        # names that row.
        resp = predict(d, WBASE, [mk_rec(0, target=0x9000)])
        assert resp.bb_idx >= 0
        # The row is allocated through the SM's pending buffer, so the resolve may
        # only name it once the edge has committed it (§4.2's H0 visibility; the
        # same two ticks `one_member_bb` waits in the install suite).
        d.sim_tick()
        d.sim_tick()
        correct(d, resp.bb_idx, WBASE + 0x10, 0x9000, True)
        assert d.btb.committed_window(WBASE).count == 1, (
            "L1's install is unchanged by T5 — the dual leg is additive and the "
            "one-cycle path keeps exactly the array it always wrote"
        )
        # The access path's censuses are dark-configured zeros: the code that
        # moves them does not exist when `cfg_l2_enable` is false.
        assert d._state_l2_reads == 0
        assert d._state_l2_hits == 0
        assert d._state_fill_count == 0
        # ADR-0050 D5: the retired `l1_update_dropped` is now two resources.
        assert d._state_btb_l1_fill_port_lost == 0
        assert d._state_btb_dual_install_queue_full == 0
        assert d._state_l1_subset_violation == 0
        d.assert_should_never_fire()

    def test_the_dual_install_is_atomic_when_the_l2_update_port_refuses(
        self,
    ):
        """§1.8 / T5 point 3 / ADR-0050 D5: the L1+L2 install is ATOMIC.

        When either bank's update port is unavailable, NEITHER array receives
        the record and the queue leg is counted once.  This is the non-vacuity
        half of `L1 subset L2`: a model that wrote L1 while L2 refused would
        leave a record L2 has never seen, which a later L2 eviction cannot
        heal.  The earlier pins assert the counter is 0; this one forces the
        refusal and proves the arithmetic identity is exercised.
        """
        b = build(cfg_l2_enable=True)
        one_predict(b)
        fin = b.finalized_record(0)
        assert fin is not None, "the window must have finalized to be resolved"

        l2_bank = b.l2.bank_of(WBASE)
        b.l2_update_req[l2_bank].rdy = lambda: False
        correct(b, fin.bb_idx, WBASE, 0x9000, True)

        assert (
            b._state_btb_dual_install_queue_full == 1
        ), "the refused dual install was not counted on the queue leg"
        assert b.btb.committed_window(WBASE).count == 0, (
            "L1 accepted an install whose L2 leg was refused: the pair is not "
            "atomic and L1 is no longer a subset of L2"
        )
        assert b.l2.committed_window(WBASE).count == 0
        assert b._state_l1_subset_violation == 0

    def test_the_l2_ports_are_never_called_by_the_one_cycle_path(self):
        """Replacement state is the observable, and T5 sharpens what it means.

        With the transport DARK (`cfg_l2_enable=False`) there is no L2 to call —
        the array is not even constructed, pinned above.  With it ARMED the probe
        does fire, and §1.2's read law still holds it harmless when L2 has no
        answer: a window L2 does not hit promotes NO way, so the first probe of a
        cold array leaves `_state_lru` exactly as reset.  That is the surviving
        half of this 2A.1 pin, and it is the read-first/dark-read property §7.1
        depends on; the hit-promotes half is pinned in `test_bpu_v5_l2_access.py`.
        """
        b = build(cfg_l2_enable=True)
        # #52: an array's replacement state IS its banks' rows, so "exactly as
        # reset" is now checked over every bank — the same claim, stated where the
        # rows actually live.
        before = [list(bank._state_lru) for bank in b.l2.banks]
        one_predict(b)
        assert (
            b._state_l2_reads == 1
        ), "the probe fired — this is no longer a pin of an absent L2 read"
        assert [
            list(bank._state_lru) for bank in b.l2.banks
        ] == before, "a MISS probe promoted a way: the L2 read is not the pure read §1.2 says"


def test_dark_accept_counts_every_accepted_predict():
    """2A.6 #33: `accept_count` means ONE unit in both configurations.

    The one-cycle path used to mark accept/finalize at the ANB ALLOCATION, and as a
    FLAG (`_pending_accept[tid] = 1`, not a count), so it counted "cycles in which
    a row was allocated" while armed it counted "windows pushed into the ring" —
    one name, two units, so the dark run could not be the like-for-like control for
    the armed run that 2A.7's acceptance section needs. The magnitude is not
    subtle: `rv64ui-p-add` marked 66 while 1028 predicts were accepted, because a
    BB spans many FTs and only its ENTRY allocates — every continuation window was
    invisible to the census.

    Pinned as the smallest sequence that contains one: two entry windows (each
    allocates) and one CONTINUATION window inside the live BB (allocates nothing,
    is still accepted), giving `accept == finalize == 3` against `alloc_total == 2`.
    `accept == finalize` stays the one-cycle configuration's own law — accept and
    finalize ARE the same call with no transport — but it is now two counters that
    agree, not one site writing both.

    The census is paid by `up_process` into `_next_*` and committed by `up_commit`,
    so `get_perf()` (`_state_*`) needs the file's own two-edge settle.
    """
    d = build()
    assert not d._cfg_l2_enable
    settle = lambda: [d.sim_tick() for _ in range(2)]

    # 1. BB entry, member-bearing: accepted AND allocated.
    r1 = predict(d, WBASE, [mk_rec(0, target=0x9000)])
    settle()
    p1 = d.get_perf()
    assert (r1.valid, p1["accept_count"], p1["alloc_total"]) == (True, 1, 1)

    # 2. A second window that opens a fresh BB: also accepted AND allocated.
    r2 = predict(d, WBASE + 0x20, [])
    settle()
    p2 = d.get_perf()
    assert (r2.valid, p2["accept_count"], p2["alloc_total"]) == (True, 2, 2), (
        "the two entry windows should each have moved both censuses — without this "
        "the third step could not show a continuation being missed"
    )

    # 3. THE MISSED CASE: a continuation inside the live BB. Accepted, emits a
    # prediction, allocates nothing.
    r3 = predict(d, WBASE + 0x40, [mk_rec(0, target=0x9100)])
    settle()
    p3 = d.get_perf()
    assert r3.valid and p3["alloc_total"] == 2, (
        f"step 3 was supposed to allocate nothing (alloc_total={p3['alloc_total']}); "
        "if every window allocates in this geometry the pin has no non-entry case "
        "to demonstrate and must be re-cut, not quietly passed"
    )
    assert p3["accept_count"] == 3, (
        f"accept_count={p3['accept_count']}: an accepted continuation is not being "
        "counted — that is #33's defect still live (the mark is at the allocation, "
        "not at the acceptance)"
    )
    assert (p3["accept_count"], p3["finalize_count"]) == (3, 3), (
        "both legs must move together: in the one-cycle configuration accept and "
        "finalize are the same call, so a mismatch is a marking-site bug"
    )
    assert p3["accept_count"] != p3["alloc_total"], (
        "if accept == alloc_total here the census is still counting allocations "
        "under another name"
    )
    d.assert_should_never_fire()
