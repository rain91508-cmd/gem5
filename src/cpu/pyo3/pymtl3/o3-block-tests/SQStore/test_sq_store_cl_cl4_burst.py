"""CL-4 rework: bounded (2-entry) violation-push FIFO under a burst.

The bounded design (user ruling 2026-11-29) caps SQStoreCL's
violation_push_fifo at 2 payloads.  When more pushes are staged than
the FIFO can accept, the excess waits in the staging buffer (the
transfer stalls) and drains at one violation_check per cycle --
nothing is dropped, order is preserved.

This test stages the worst single-cycle burst the split-store path
can produce: TWO split stores whose completing fragments land in the
same cycle -> 4 pushes contend at once.  It asserts:

  * the transfer stalls: after the burst cycle, 2 payloads are still
    staged (under the previous unbounded FIFO they would all have
    transferred, leaving 3 sitting in the FIFO after the issue);
  * the FIFO never holds more than 2 payloads;
  * exactly one violation_check issues per cycle during the drain;
  * every staged payload issues exactly once, in staging order
    (A.frag0, A.frag1, B.frag0, B.frag1);
  * the sq_oldest_unscanned watermark stays at the oldest un-issued
    store for the whole drain and clears to -1 only after the last
    scan issues.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_sq_store
from o3.interfaces.lsq_types import SplitRecord


class TestCL4BoundedFifoBurst:
    def test_two_split_completions_same_cycle(self):
        dut = make_sq_store()
        calls = []

        def _record(*a, **k):
            # len(fifo) is sampled inside up_once_violation_push, right
            # after the head was popped for this call -- so the in-block
            # occupancy peak for this cycle is len + 1.
            calls.append((a, len(dut.violation_push_fifo) + 1))

        dut.violation_check.method = _record

        # Two 8B stores, both crossing a 64B line (frag 7/1 split).
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.insert(1, seqnum=2, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x2039,
            frag0_size= 7,
            frag1_paddr= 0x2040,
            frag1_size= 1,
        )
        dut.state_sq[1].split = SplitRecord(            frag0_paddr= 0x3039,
            frag0_size= 7,
            frag1_paddr= 0x3040,
            frag1_size= 1,
        )

        # frag0 of BOTH stores lands in one cycle: pair incomplete for
        # both, so nothing is staged and nothing issues.
        dut.set_phys_addr(idx=0, phys_addr=0x2039, is_frag1=False)
        dut.set_phys_addr(idx=1, phys_addr=0x3039, is_frag1=False)
        dut.sim_tick()
        assert calls == []
        assert dut.pending_violation_push_count == 0

        # frag1 of BOTH stores lands in one cycle: 4 pushes staged at
        # once, contending for the 2-entry FIFO.
        dut.set_phys_addr(idx=0, phys_addr=0x2040, is_frag1=True)
        dut.set_phys_addr(idx=1, phys_addr=0x3040, is_frag1=True)

        trace = []
        for _ in range(7):
            dut.sim_tick()
            trace.append(
                (
                    len(calls),
                    len(dut.violation_push_fifo),
                    dut.pending_violation_push_count,
                    dut.state_sq_oldest_unscanned_sent[0],
                )
            )

        # Exactly the 4 staged payloads, exactly once each, in staging
        # order (paddr, size are call args 0 and 1).
        assert [(a[0], a[1]) for a, _ in calls] == [
            (0x2039, 7),  # A frag0
            (0x2040, 1),  # A frag1
            (0x3039, 7),  # B frag0
            (0x3040, 1),  # B frag1
        ], f"violation_check sequence wrong: {calls}"

        # FIFO occupancy never exceeded its 2-entry capacity (the
        # recorder sampled the in-block peak at every issue).
        assert all(peak <= 2 for _, peak in calls), f"FIFO overflow: {calls}"

        # Burst cycle: 1 issue, FIFO holds 1 after the issue, and the
        # other 2 payloads are STILL STAGED -- the transfer stalled
        # instead of dropping or over-filling.
        assert trace[0][0] == 1, f"burst cycle must issue exactly 1: {trace}"
        assert trace[0][1] == 1, f"post-issue FIFO occupancy: {trace}"
        assert trace[0][2] == 2, f"transfer must stall with 2 staged: {trace}"

        # Drain: exactly one issue per cycle, staging drains 2 -> 1 -> 0,
        # then the FIFO empties; no further calls afterwards.
        assert [t[0] for t in trace[:4]] == [1, 2, 3, 4], f"drain rate: {trace}"
        assert [t[2] for t in trace[:3]] == [2, 1, 0], f"staging drain: {trace}"
        assert trace[3][1] == 0, f"FIFO empty after last issue: {trace}"
        assert trace[-1][0] == 4, f"no duplicate issues: {trace}"

        # Watermark: the oldest un-issued store (A, sq_alloc 0) holds
        # the watermark through the burst cycle; it clears to -1 only
        # once every scan has issued.
        assert trace[0][3] == 0, f"watermark must hold at A during drain: {trace}"
        assert trace[-1][3] == -1, f"watermark must clear after drain: {trace}"
