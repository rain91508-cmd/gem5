"""IntIQCL component tests — non-legacy subset (ADR 0033).

Legacy tests (dependGraph, wb_wake_destreg, eager squash, single-request
iq_dispatch, deallocate-at-issue) have been REMOVED per ADR 0033 §15.
The full ADR 0033 behavior is covered in test_int_iq_cl_adr0033.py.

This file retains only tests that:
- Do NOT reference removed interfaces
- Test behavior that is unchanged by ADR 0033 (reset state, squash boundary)
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq


class TestReset:
    def test_after_reset_no_entries(self):
        dut = make_int_iq()
        for i in range(dut.cfg_iq_size):
            assert dut.state_entries[i]["valid"] is False

    def test_after_reset_squash_boundary_zero(self):
        dut = make_int_iq()
        for t in range(dut.cfg_max_threads):
            assert dut.state_squash_boundary[t] == 0


class TestSquash:
    def test_ic_squash_updates_boundary(self):
        """Squash boundary is set on first tick, auto-cleared on second tick
        when no valid entries remain for that tid (ADR 0033 lazy squash)."""
        dut = make_int_iq()
        dut.ic_squash(seqnum=100, tid=0)
        dut.sim_tick()
        # Boundary set on first tick (auto-clear skipped same cycle)
        assert dut.state_squash_boundary[0] == 100
        dut.sim_tick()
        # Auto-clear on second tick: no valid entries for tid=0 → boundary cleared
        assert dut.state_squash_boundary[0] == 0
