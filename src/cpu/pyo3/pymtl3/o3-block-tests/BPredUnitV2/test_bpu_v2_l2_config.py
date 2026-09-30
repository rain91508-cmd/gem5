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
from test_bpred_unit_v2_cl import mk_rec, predict  # noqa: E402
from test_bpu_v2_btb_install import correct  # noqa: E402

WBASE = 0x1000


def build(**over):
    """A BPredUnitV2CL with the block-test geometry, plus any 2A.1 overrides."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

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
    dut = BPredUnitV2CL(**cfg)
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
    return dut.l2.window_req(BTBWindowReq(start_pc=pc, tid=0))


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

    def test_enabling_builds_the_l2_geometry(self):
        """`L2Entries = 16 × L1Entries`, `L2Ways = 8`, same window structure."""
        b = build(cfg_l2_enable=True)
        assert getattr(b, "l2", None) is not None
        assert b.l2._cfg_num_sets == b.btb._cfg_num_sets * 16, (
            "L2 sets must be the multiplier times L1's (§7.1 `L2SetsMultiplier`)"
        )
        assert b.l2._cfg_ways == 8
        assert (
            b.l2._cfg_ft_size == b.btb._cfg_ft_size
        ), "L2 is the SAME window organization, not a second array design"
        assert b.l2._cfg_slots == b.btb._cfg_slots

    def test_predict_latency_is_stored_and_defaults_to_two(self):
        """2A.4' T3a restores §7.1's architectural default of 2.  T2b had
        lowered it to the depth the storage could keep (one record per tid) and
        RAISED on anything above that; the accept skid is now a ring of exactly
        `predict_latency x maxFTPerCycle` slots, so the default is the spec's
        again and `params.py` carries the same value."""
        b = build(cfg_l2_enable=True)
        assert b._cfg_predict_latency == 2
        assert b._cfg_inflight_bound == 2, (
            "bound == latency x maxFTPerCycle (S18), and the ring is that deep"
        )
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
        with pytest.raises(ValueError, match="cfg_predict_latency must be >= 1"):
            build(cfg_l2_enable=True, cfg_predict_latency=0)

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
        assert fin is not None and fin.bb_idx >= 0, (
            "the finalized record is the first place a row index appears"
        )

    def test_nothing_ever_reaches_the_l2_array(self):
        """A predict plus a taken resolve/corrective must leave L2 EMPTY.

        RULING A amends the *drive*, not the claim: with the transport armed the
        resolve must name the row the FINALIZE produced, because the accept
        response names none. The strong form stays — no request was ever served
        by the L2 — because T1 implements the transport only; the L2 probe is a
        later stage, so any L2 traffic here is a bug.
        """
        b = build(cfg_l2_enable=True)
        one_predict(b)
        fin = b.finalized_record(0)
        assert fin is not None, "the window must have finalized to be resolved"
        # The resolve + corrective pair a mispredict really produces: the one
        # path that writes an array today (ADR-0048 R2/R6).
        correct(b, fin.bb_idx, WBASE, 0x9000, True)
        assert b.l2.window_req(BTBWindowReq(start_pc=WBASE, tid=0)).count == 0, (
            "the L2 array must still be empty after a predict + a taken "
            "resolve/corrective pair; something probed or installed into it"
        )
        # The L1 array, by contrast, did take the install.
        assert b.btb.window_req(BTBWindowReq(start_pc=WBASE, tid=0)).count == 1

    def test_the_l2_ports_are_never_called_by_the_one_cycle_path(self):
        """Replacement state is the observable: any L2 read or install would
        have promoted a way, and 2A.1 must not touch it at all."""
        b = build(cfg_l2_enable=True)
        before = list(b.l2._state_lru)
        one_predict(b)
        assert (
            list(b.l2._state_lru) == before
        ), "L2 replacement state moved — the array was probed or written"
