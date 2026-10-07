"""BPredUnitV2CL — 2A.6 T7b B2b: §3.9's RETRY leg, the fills that make it converge,
and §1.8's retry edge to BAC.

Spec: BPredUnit_CL_v2_Block_Spec.md §3.9 (the `finalize(w)` block: the compare sits
ABOVE the allocation; `RETRY: lookahead views <- front; kill w and every younger
window; re-form w from the L2 results already computed`; `L2 is authoritative`;
"retries target the oldest in-flight window only"), §1.8 (the `retry` row and its
`{in_flight_id, window_base}` payload), §7.1 (the array-port rows: a fill is a write).
BAC spec §4.6 (the `Retry` row: BAC restores `lookaheadPC`, discards its younger
in-flight window records, and consumes the signal BEFORE generation).
ADR: 0049 §6/§7/§8 ("a hit landing mid-stall performs its register-only restore
bookkeeping immediately and holds the re-predict until stage 1 resumes").
Plan: 2026-09-28-plan-2a-l1-l2-transport.md §"T7 — decomposition", T7b.

THE RULING THESE PINS IMPLEMENT (2026-10-07). Two facts decided it, both measured:

  * At shipped L1/L2 capacity with the counter arrays UNBANKED, `median` produces 495
    triple disagreements and **every one of them is a direction disagreement** —
    `l1count == l2count`, the same slot set in both arrays, `member_disagreements 693`,
    zero whole-window BTB misses. A retry that only rewound BAC and re-read L1 would
    form the identical provisional triple forever.
  * There is no cPred `L1 <- L2` path in the model, and §3.9's fill line was BTB-only.

So the retry REPAIRS both arrays: the BTB window fill (unchanged condition) plus a new
cPred-L1 install of L2's cells, keyed by the window's own `tag_image`. A fill is a
WRITE, not a read-modify-write — it charges the bank's write port and no read port,
which is why it needs no place in D3's train buffer and why §3.9's `fill -> update`
priority is expressible on this array at all.

WHAT THESE PINS DO NOT PROVE: the direction-driven class is UNREACHABLE at the shipped
default geometry — banking (R10) changed which cells alias, and shipped-geometry
`median` now reports `retry_total == 0` (pinned and unpinned alike). The beds that fire
the leg are `--cpred-banks 1 --cpred-l2-banks 1` (269 disagreements) and
`--l1-sets 1 --l1-ways 1` (8068), and the composed numbers live in the status entry,
not here.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import test_bpu_v7_triple_compare as V7  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    ckpt_count,
    rows,
)
from test_bpu_v2_transport_t1 import (  # noqa: E402
    SECOND,
    WBASE,
    accept,
    accept_armed,
    build,
    one_member,
    ring_empty,
    taken_member,
)


def perf(b):
    return b.get_perf()


def settle(b, extra=None):
    """v7's settle, spelled once: `bound + extra` ticks. This file's fixtures are
    v7's (`arm_window` seeds on that depth), so mixing v2's `bound + 1` default in
    would read a state one edge early and call it a model defect."""
    if extra is None:
        V7.settle(b)
    else:
        V7.settle(b, extra=extra)


def _direction_veto(b):
    """The composed class, reached without an ELF: both arrays HOLD the window, and
    the two counter tables disagree about the terminal's direction.

    This is the shape the shipped-geometry evidence produced — `l1count == l2count`,
    identical slot sets, only the direction differing — and it is the only kind of
    disagreement the model can actually repair. A fixture that hands `predict_ft`
    records neither array holds invents a request payload no L1 read could return;
    the veto there has nothing to install and the retry correctly repeats.
    """
    k_int, k_term = V7.arm_window(b)
    V7.seed_l2(b, k_term, V7.STRONG_NT)
    settle(b, extra=0)
    V7.drive(b)
    settle(b)
    return k_int, k_term


class TestRetryLeg:
    """§3.9's `RETRY` line, and the §1.8 edge that hands it to BAC."""

    def test_a_triple_disagreement_kills_the_window_and_names_it_to_bac(self):
        """The veto must be TOTAL: nothing allocated, nothing emitted, the ring
        emptied, and BAC told which window to re-form."""
        b = build()
        _direction_veto(b)
        p = perf(b)
        assert p["retry_shape"] == 1 and p["retry_total"] == 1, p
        assert p["finalize_count"] == 0, (
            "a vetoed window finalized — §3.9 returns from `finalize(w)` before "
            "the allocation, so this is the retry decision being read but not obeyed"
        )
        assert p["alloc_total"] == 0 and rows(b) == 0 and ckpt_count(b) == 0, (
            f"the veto spent an allocation: alloc={p['alloc_total']} — §3.9's "
            "'no allocation rollback exists' depends on finalize being the only "
            "spender and the retry returning before it"
        )
        assert b.finalized_record(0) is None, (
            "the skid holds a record for a killed window; BAC's consume leg would "
            "insert a path the L2 stage vetoed"
        )
        assert ring_empty(
            b
        ), "kill w AND every younger window: the ring drained"
        pulse = b.retry_pending(0)
        assert pulse is not None, (
            "§1.8's `retry` row has a producer and no signal — BAC would keep "
            "running its lookahead past a window that no longer exists"
        )
        assert (pulse.window_base, pulse.tid) == (WBASE, 0), pulse
        assert p["void_retry"] >= 1 and p["voided_count"] == (
            p["void_squash"] + p["void_retry"]
        ), p

    def test_the_retry_pulse_lives_for_exactly_one_cycle(self):
        """BAC consumes it BEFORE generation (§4.6), and a level that outlives that
        cycle would rewind a front end that has already moved on.

        The pulse is `up_process`-cleared and edge-published, so it is readable for
        exactly one tick after the retry — which is also why a squash landing in that
        same tick can supersede it without losing information: the squash's own
        restore is strictly stronger.
        """
        b = build()
        _direction_veto(b)
        assert b.retry_pending(0) is not None
        b.sim_tick()
        assert b.retry_pending(0) is None, (
            "a second tick still reports a retry: the pulse became a level and BAC "
            "would rewind on a cycle that never asked for it"
        )

    def test_a_killed_window_leaves_the_front_view_where_it_was(self):
        """§3.9's order is allocate, then ADVANCE. B2a placed the front advance above
        the compare because nothing could cross it; B2b moved it below, so a window
        whose provisional shape was vetoed must not have its bits committed to the
        front view. The front must also equal the restored lookahead afterwards —
        `lookahead <- front` is only an exact restore if the front was untouched.
        """
        b = build()
        front_before = b.cpred._state_ghr_front[0]
        _direction_veto(b)
        assert b.cpred._state_ghr_front[0] == front_before, (
            "the retry advanced the FRONT view with the killed window's provisional "
            "bits: the restore that follows every later retry would then rewind to a "
            "shape that was vetoed"
        )
        assert b.cpred._state_ghr[0] == b.cpred._state_ghr_front[0], (
            "after `lookahead views <- front` the two still differ, so the restore "
            "did not run (or ran before the accept-time pushes it must undo)"
        )

    def test_a_reissued_window_after_the_repair_finalizes(self):
        """THE convergence pin. A retry that repairs nothing re-derives the same
        answer; this re-issues the same window after the fills and requires an emit.

        It is the composed behavior in one cycle pair, and it is what distinguishes
        §3.9's retry from a stall: `accept == 2`, one voided, one finalized.
        """
        b = build()
        _direction_veto(b)
        p0 = perf(b)
        assert p0["retry_total"] == 1, p0
        # BAC's rewind is a RE-ISSUE of the same window from the committed front.
        # The lookahead and the front both read 0 here (the killed window's pushes
        # were undone and the front never moved), so the re-issued predict consults
        # exactly the cells the install rewrote.
        V7.drive(b)
        settle(b)
        p = perf(b)
        assert p["retry_total"] == 1, (
            f"the disagreement repeated after the repair: {p} — the installs did "
            "not converge L1 onto L2, which is the whole content of the ruling"
        )
        assert p["finalize_count"] == 1, (
            f"the re-issued window did not finalize: {p} — the repair landed but "
            "the compare still fails, which is the retry as a loop"
        )
        assert b.finalized_record(0) is not None


class TestFillLegs:
    """§3.9's `L1 <- L2 fill`, extended to the counter table by the 2026-10-07 ruling."""

    def test_the_retry_installs_l2s_cell_into_l1_as_a_write(self):
        """The install is a plain value write: L1's cell ends equal to L2's, and the
        bank's READ port is not charged for it (§7.1: a train is an RMW, a fill is not).
        """
        b = build()
        k_int, k_term = V7.arm_window(b)
        V7.seed_l2(b, k_term, V7.STRONG_NT)
        settle(b, extra=0)
        before = V7.l1_index(k_term, 0)
        V7.drive(b)
        settle(b)
        p = perf(b)
        assert p["retry_fill_cpred"] >= 1, p
        assert b.cpred._state_counters[before] == V7.STRONG_NT, (
            f"L1's terminal cell is {b.cpred._state_counters[before]} after the "
            "retry, not L2's 0: the install ran at the wrong index or the wrong "
            "image"
        )
        assert p["retry_fill_btb"] >= 1, (
            "§3.9 keeps the fill on its own line, INDEPENDENT of the retry "
            "decision; skipping it leaves L1 blind to a record L2 holds forever"
        )
        fills = b.cpred.get_perf()
        assert fills["cpred_fills"] >= 1, fills
        # No resolve ran in this fixture, so every RMW read in the table's census
        # came from a train; a fill that charged the read port would show up here.
        assert fills["port_rmw_reads"] == 0, (
            f"a fill charged the read port: {fills} — R9 makes a TRAIN an RMW and "
            "the ruling's whole point is that a fill is not one"
        )
        # The cells agree now, in both tables, at the image the restored register
        # holds. Reaching the same cell in both engines is the H0-reader rule doing
        # its job: the fill carried the window's own image, and after
        # `lookahead <- front` that image IS the live register — which is why the
        # request names the field instead of letting the engine read it.
        key = b.cpred.last2byte_key(WBASE + 2 * 4, 0)
        l1v = b.cpred._state_counters[
            b.cpred._counter_index(key, b.cpred._state_ghr[0])
        ]
        l2v = b.cpred_l2._state_counters[
            b.cpred_l2._counter_index(key, b.cpred_l2._state_ghr[0])
        ]
        assert l1v == l2v, (
            f"L1={l1v} L2={l2v} after the repair: the retry installed a cell the "
            "re-entered predict does not read, so the disagreement would repeat"
        )

    def test_a_second_disagreement_on_a_new_window_retries_again(self):
        """The retry is not one-shot state. Nothing in §3.9 arms or disarms a mode:
        each finalize evaluates the compare, so a second vetoed window must produce a
        second pulse and a second repair."""
        b = build()
        _direction_veto(b)
        assert perf(b)["retry_total"] == 1, perf(b)
        # A second veto on a different window: the repair made the FIRST one agree,
        # so re-arm and disagree again by moving L2's cell once more.
        _direction_veto(b)
        p = perf(b)
        assert p["retry_total"] == 2, p
        assert p["retry_fill_cpred"] >= 2, p
        assert p["void_retry"] == p["voided_count"], p


class TestDarkStaysDark:
    def test_the_transport_dark_retries_supersede_and_pulses_nothing(self):
        """`L2Enable=false` has no finalize stage, so §3.9's retry cannot arise: every
        new census key must read 0 while the window still finalizes normally.
        """
        b = build(cfg_l2_enable=False)
        accept_armed(b, WBASE, taken_member())
        settle(b)
        p = perf(b)
        for k in (
            "retry_total",
            "retry_shape",
            "retry_target",
            "void_retry",
            "retry_fill_btb",
            "retry_fill_cpred",
            "void_squash",
        ):
            assert p[k] == 0, (k, p)
        assert p["finalize_count"] >= 1, p
        assert b.retry_pending(0) is None, (
            "a retry pulse in the one-cycle configuration: the accept leg IS the "
            "finalize there, so there is nothing to veto"
        )
        assert p["voided_count"] == 0, p
