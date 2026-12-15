"""ADR-0057 §6 point 2 (2026-11-26): the BPU's held release record.

The BPU records every hist row it frees — at BOTH release sites, the
commit catch-up release and the squash truncation — into held state
(`_pending_released_rows`), and BAC consumes the record through the
`released_rows_tid` pull callee (consume-on-read).  BAC invalidates
buffered trainings anchored to recorded rows; that invalidation is
what closes the freed-and-reallocated window (a reallocated slot
reads reachable again, so no state test at drain time can substitute
for the release event).

These pins are on the record itself: both sites write it, the anchor
of a truncation is never in it, an unconsumed record is held (not a
one-cycle pulse), and a pull consumes it exactly once.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_bpred_unit_v2_cl import (  # noqa: E402
    commit,
    make_bpu_v2,
    mk_rec,
    predict,
    rows,
    squash,
)


def _three_rows(b):
    r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
    b.sim_tick()
    r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
    b.sim_tick()
    r2 = predict(b, 0x3000, [mk_rec(0, target=0x4000)])
    b.sim_tick()
    assert rows(b) == 3
    return r0, r1, r2


class TestCatchupReleaseRecord:
    def test_freed_head_is_recorded_and_pull_consumes(self):
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2
        # Nothing freed yet: the record is empty.
        assert set(b.released_rows_tid(0)) == set()

        # The commit naming r1 releases the head r0 (catch-up site).
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert set(b.released_rows_tid(0)) == {r0.bb_idx}
        # Consume-on-read: a second pull sees nothing.
        assert set(b.released_rows_tid(0)) == set()

    def test_unconsumed_record_is_held_not_a_pulse(self):
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        commit(b, r1.bb_idx)
        # Several cycles pass with no pull (BAC's tick may precede
        # this block's pass; the record must survive until consumed).
        for _ in range(5):
            b.sim_tick()
        assert rows(b) == 1
        assert set(b.released_rows_tid(0)) == {r0.bb_idx}


class TestTruncationRecord:
    def test_truncated_rows_recorded_anchor_never_recorded(self):
        b = make_bpu_v2(hist_depth=16)
        r0, r1, r2 = _three_rows(b)
        assert set(b.released_rows_tid(0)) == set()

        # Corrective at r0 truncates r1 and r2 (strictly younger).
        squash(b, r0.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        got = b.released_rows_tid(0)
        assert set(got) == {r1.bb_idx, r2.bb_idx}
        # The anchor frees later, at its retire commit — a squash
        # must never name it, or the squashing branch's own buffered
        # training would be invalidated by its own corrective.
        assert r0.bb_idx not in got
        assert set(b.released_rows_tid(0)) == set()
