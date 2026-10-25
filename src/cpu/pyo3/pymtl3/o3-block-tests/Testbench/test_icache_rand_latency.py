"""Pins for the opt-in random I-cache responder (plan-set #123).

Three things are pinned here, all TB-local:

1. the 90/9/1 latency-class law over 10,000 seeded draws;
2. the order law `_ic_pick_ready`: only READY entries are eligible, the pick
   is uniform over them (so a later-inserted ready response is reachable, not
   just the head), and a stalled cycle returns None without drawing RNG;
3. default-off: `PYO3_IC_RAND` unset (or the string "0") leaves the legacy
   FIFO path in place and the random queue unused.

Spec reference: plan-set 2026-10-25-plan-set-123-icache-rand-latency §2-§3,
§5 gate 5.
"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_testbench

from o3.params import O3Params as P
from o3_testbench.o3_core_bare_metal_tb_cl import (
    _ic_pick_ready,
    _ic_rand_latency,
)

_DRAW_N = 10_000
_PICK_TRIALS = 200


class TestLatencyDistribution:
    """The class draw is i.i.d. 90/9/1 per accepted request."""

    def test_classes_are_90_9_1_within_two_points(self):
        rng = random.Random(7)
        counts = {P.L1_IC_LATENCY: 0, P.L2_IC_LATENCY: 0, P.MEM_IC_LATENCY: 0}
        for _ in range(_DRAW_N):
            counts[_ic_rand_latency(rng)] += 1
        expected = [
            (P.L1_IC_LATENCY, 90.0),
            (P.L2_IC_LATENCY, 9.0),
            (P.MEM_IC_LATENCY, 1.0),
        ]
        for latency, pct in expected:
            got = 100.0 * counts[latency] / _DRAW_N
            assert abs(got - pct) <= 2.0, (
                f"class {latency}: {got:.2f}% vs {pct}% (+-2), {counts}"
            )

    def test_only_the_three_classes_exist(self):
        rng = random.Random(11)
        seen = {_ic_rand_latency(rng) for _ in range(2_000)}
        assert seen == {
            P.L1_IC_LATENCY,
            P.L2_IC_LATENCY,
            P.MEM_IC_LATENCY,
        }, seen


class TestPickReady:
    """`_ic_pick_ready(queue, now, rng)` is 'random among ready'."""

    def test_later_inserted_ready_entry_is_reachable(self):
        """Non-vacuity: with two ready entries, index 1 is actually picked.

        If the pick were 'the head' (FIFO), `picks` would be {0} and the
        random-order law would be untested.
        """
        rng = random.Random(3)
        queue = [["first", 5], ["later-inserted", 5], ["not-due", 6]]
        picks = set()
        for _ in range(_PICK_TRIALS):
            idx = _ic_pick_ready(queue, now=5, rng=rng)
            assert idx in (0, 1), f"ineligible entry returned: {idx}"
            picks.add(idx)
        assert picks == {0, 1}, f"random order is vacuous: picks={picks}"

    def test_ineligible_entries_never_returned(self):
        rng = random.Random(13)
        queue = [["due", 1], ["not-due-hi", 9], ["due-too", 3]]
        seen = set()
        for _ in range(100):
            idx = _ic_pick_ready(queue, now=3, rng=rng)
            assert idx in (0, 2), f"ineligible entry returned: {idx}"
            seen.add(idx)
        assert seen == {0, 2}, seen

    def test_none_eligible_returns_none_without_drawing(self):
        rng = random.Random(5)
        before = rng.getstate()
        assert _ic_pick_ready([["a", 6], ["b", 7]], now=5, rng=rng) is None
        assert rng.getstate() == before, "a stalled cycle advanced the RNG"

    def test_empty_queue_returns_none(self):
        rng = random.Random(9)
        assert _ic_pick_ready([], now=5, rng=rng) is None


class TestDefaultOff:
    """Unset / non-"1" PYO3_IC_RAND keeps today's zero-latency FIFO path."""

    def test_unset_leaves_legacy_path(self, monkeypatch):
        monkeypatch.delenv("PYO3_IC_RAND", raising=False)
        monkeypatch.delenv("PYO3_IC_RAND_SEED", raising=False)
        dut = make_testbench()
        assert dut._ic_rand_en is False
        assert dut._ic_rand_seed == 1
        assert dut._icache_rand_queue == []
        # No pending request: the responder touches no core port and leaves
        # both queues empty -- the random queue is never populated.
        dut.up_icache_resp()
        assert dut._icache_rand_queue == []
        assert dut._icache_resp_fifo == []

    def test_string_zero_is_off(self, monkeypatch):
        """The `bool(os.environ.get(...))` trap: "0" must NOT enable."""
        monkeypatch.setenv("PYO3_IC_RAND", "0")
        dut = make_testbench()
        assert dut._ic_rand_en is False
        assert dut._icache_rand_queue == []


class TestEnabledConstruct:
    """`=1` turns the mode on, seeds it, and prints the one-line header."""

    def test_seed_and_header(self, monkeypatch, capsys):
        monkeypatch.setenv("PYO3_IC_RAND", "1")
        monkeypatch.setenv("PYO3_IC_RAND_SEED", "7")
        dut = make_testbench()
        assert dut._ic_rand_en is True
        assert dut._ic_rand_seed == 7
        out = capsys.readouterr().out
        assert (
            "[TB] ic_rand=on seed=7 lat=(2,10,100) p=(90,9,1)" in out
        ), out
