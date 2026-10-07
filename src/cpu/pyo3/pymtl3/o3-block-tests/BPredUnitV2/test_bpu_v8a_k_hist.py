"""BPredUnitV2CL — 2A.8a: the conditional-members-per-window histogram.

Spec: BPredUnit_CL_v2_Block_Spec.md §1.5 (the perf pulses this extends), §1.2
(a window carries at most `FT_MAX_BRANCHES` records, which is what bounds the
histogram's bucket count), §3.1 step 6 (an ending FT is where `count` becomes a
window fact at all).
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md §2A.8a.
ADR: 0050 §3 step 1 — D2's bank count is sized on this distribution and on
nothing else.

Why these pins exist at all: task #38 found `multimember_ft` had no producer,
and the first composed measurement (ten `rv64ui-p-*` ELFs, both configurations)
came back `kmax == 1` — no window with two conditional members was ever formed
by a locally-runnable test. A census that cannot fire is indistinguishable from
a census that does not work, so the non-vacuity half of this file is the point:
it presents a two-member window to the BPU directly and requires bucket 2 to
move. The rest pins the two identities the instrument is judged by, because a
histogram that cannot be tied back to the counters it explains is a new way to
be silently wrong.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_bpu_v2_transport_t1 import (  # noqa: E402
    SECOND,
    WBASE,
    accept,
    accept_armed,
    build,
    one_member,
    settle,
    taken_member,
)

# The histogram is exported flattened (`ft_k0`..`ft_k16`) so every perf row stays
# an int like every other row. `hist()` reads it back as the list the model
# keeps, because the assertions below are about BUCKETS, not about a sum.
_K_BUCKETS = 17


def hist(dut):
    perf = dut.get_perf()
    return [perf.get(f"ft_k{i}", -1) for i in range(_K_BUCKETS)]


def _no_missing_buckets(dut):
    h = hist(dut)
    assert -1 not in h, (
        f"a bucket row is absent from get_perf: {h} — the census exports "
        f"{_K_BUCKETS} rows (0..FT_MAX_BRANCHES) and a tool reading a missing "
        "row cannot tell it from a zero"
    )


class TestBucketAssignment:
    """One window, one bucket, chosen by its record count."""

    def test_a_two_member_window_lands_in_bucket_2(self):
        """The non-vacuity pin #38 needs. `multimember_ft` has been reported as
        dead since the day it was written, and the only claim that fixes that is
        "here is a window that makes it move" — which is exactly the k>=2 case
        §6.5's branch-dense anchor names and no ISA test in this tree produces.
        """
        dut = build()
        accept_armed(dut, WBASE, taken_member())
        settle(dut)
        _no_missing_buckets(dut)
        perf = dut.get_perf()
        assert hist(dut)[2] == 1, f"bucket 2 did not move: {hist(dut)}"
        assert perf["multimember_ft"] == 1, (
            "the histogram says k==2 and the census it must agree with says "
            f"{perf['multimember_ft']} — the two are the same expression at the "
            "same site, so this is a second writer, not a rounding difference"
        )

    def test_a_one_member_window_lands_in_bucket_1_and_is_not_multimember(
        self,
    ):
        dut = build()
        accept(dut, WBASE, one_member())
        settle(dut)
        h = hist(dut)
        assert (
            h[1] == 1 and h[0] == 0 and h[2] == 0
        ), f"a single-member window must occupy exactly bucket 1: {h}"

    def test_a_branch_less_window_lands_in_bucket_0(self):
        """Bucket 0 is not "unknown" — it is the branch-less window, and it is the
        overwhelming majority of what the ten ISA ELFs produce (~98% of every
        window measured). Reading it as an unattributed bucket would hide that
        the histogram's headline is a distribution over almost-nothing."""
        dut = build()
        accept(dut, WBASE, [])
        settle(dut)
        h = hist(dut)
        assert (
            h[0] == 1 and sum(h[1:]) == 0
        ), f"a window with no records is bucket 0, not an empty pass: {h}"

    def test_the_same_window_histograms_identically_with_the_transport_dark(
        self,
    ):
        """§1.5's pulses are configuration-agnostic, and 2A.8a reports both
        configurations, so a dark run must produce the same bucket for the same
        window. If it did not, the L2-on numbers would be describing the
        transport rather than the code."""
        armed = build()
        dark = build(cfg_l2_enable=False)
        accept_armed(armed, WBASE, taken_member())
        accept_armed(dark, WBASE, taken_member())
        settle(armed)
        settle(dark)
        assert hist(armed)[2] == 1, hist(armed)
        assert hist(dark)[2] == 1, (
            f"the one-cycle configuration histograms a two-member window "
            f"differently: {hist(dark)}"
        )


class TestIdentities:
    """The two checks the instrument is judged by.

    Both are asserted to hold *by expression* in the model — the pulse is one
    `count` read at one site — so a failure here means a second writer appeared
    or the site moved, which is precisely the class of defect these rows exist to
    catch on a run where nobody is reading the source.
    """

    def _mixed(self, dut):
        """Four windows: branch-less, one member, two members, one member."""
        plan = ([], one_member(), taken_member(), one_member())
        for i, recs in enumerate(plan):
            accept_armed(dut, WBASE + SECOND * 0 + 0x20 * i, recs)
            settle(dut)

    def test_the_buckets_sum_to_the_predicted_ft_census(self):
        dut = build()
        self._mixed(dut)
        perf = dut.get_perf()
        assert sum(hist(dut)) == perf["predicted_ft"], (
            f"histogram {hist(dut)} sums to {sum(hist(dut))} but "
            f"`predicted_ft` is {perf['predicted_ft']}"
        )

    def test_the_upper_buckets_sum_to_multimember_ft(self):
        dut = build()
        self._mixed(dut)
        perf = dut.get_perf()
        assert sum(hist(dut)[2:]) == perf["multimember_ft"], (
            f"buckets 2+ = {sum(hist(dut)[2:])}, `multimember_ft` = "
            f"{perf['multimember_ft']}"
        )

    def test_the_distribution_this_pin_describes_is_one_two_one_in_buckets(
        self,
    ):
        """Reading the mixed run off the buckets, not off the test names: k=0
        once, k=1 twice, k=2 once. Cheap, and it is the only pin here that fails
        if a window is counted twice (the accumulate-across-ticks case the
        `_next_`/`_state_` mirror exists to get right)."""
        dut = build()
        self._mixed(dut)
        assert hist(dut)[:3] == [1, 2, 1], hist(dut)
