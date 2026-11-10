"""ADR 0045 fence-gate term at the parent-level aggregation.

PSQ §3.5 ADR-0045 amendment: `has_stores_to_wb = (SQ not empty) OR
(Sbuffer not empty)` — a store absorbed-but-undrained in the L1D-owned
Sbuffer (L1D §1.17 `sbuf_empty` = 0) must keep the fence/release gate
asserted even after its LSQ entry is gone ("without it a fence could
retire over buffered writes").  The term enters on `stores_pending_ext`
(1 = Sbuffer not empty; tie-off 0 = nothing buffered) and joins the
`bc_iew_has_stores_to_wb` build in `up_bc_contribute`.  Commit's §1.7
consumer-side usage is unchanged.

These tests observe the aggregation at the lowest level where the bus is
observable (bc_contribution capture) and FAIL if the term is tied off or
dropped from the build: with the SQ empty the gate would read False.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent  # noqa: E402

from pymtl3 import b1  # noqa: E402


def _capture_bus(dut):
    bus_seen = []
    dut.bc_contribution.method = lambda bus, *a, **k: bus_seen.append(bus)
    return bus_seen


class TestSbufTermJoinsAggregation:
    def test_absorbed_store_holds_gate_over_empty_sq(self):
        """The gate is (SQ not empty) OR (Sbuffer not empty): with the SQ
        empty, an absorbed-but-undrained Sbuffer store alone holds it, and
        the gate drops when the Sbuffer drains."""
        dut = make_lsq_parent()
        bus_seen = _capture_bus(dut)
        nt = dut.cfg_max_threads

        # Baseline: SQ empty, nothing buffered -> gate clear.
        dut.sim_tick()
        assert dut.has_stores_to_wb() is False
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [False] * nt

        # Sbuffer reports non-empty (L1D §1.17 sbuf_empty = 0): the fence/
        # release gate stays asserted although the SQ itself is empty.
        dut.stores_pending_ext @= b1(1)
        dut.sim_tick()
        assert dut.has_stores_to_wb() is False  # SQ term alone unchanged
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [True] * nt
        # Held across cycles (a gate over a still-undrained buffer).
        dut.sim_tick()
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [True] * nt

        # Sbuffer drained -> term drops -> gate clears again.
        dut.stores_pending_ext @= b1(0)
        dut.sim_tick()
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [False] * nt

    def test_term_ors_with_sq_term(self):
        """OR truth table: the two terms are independent; either holds the
        gate (PSQ §3.5: (SQ not empty) OR (Sbuffer not empty))."""
        dut = make_lsq_parent()
        bus_seen = _capture_bus(dut)
        nt = dut.cfg_max_threads

        # SQ not empty (122 fixture: one write-eligible entry), sbuf empty.
        entry = dut.sq_store.state_sq[0]
        entry["valid"] = True
        entry["canWB"] = True
        entry["completed"] = False
        dut.sim_tick()
        assert dut.sq_store.state_storesToWB[0] == 1
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [True] * nt

        # Both terms assert -> still True.
        dut.stores_pending_ext @= b1(1)
        dut.sim_tick()
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [True] * nt

        # SQ clears but the Sbuffer term keeps the gate asserted.
        entry["valid"] = False
        dut.sim_tick()
        assert dut.sq_store.state_storesToWB[0] == 0
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [True] * nt

    def test_tieoff_default_reports_nothing_buffered(self):
        """An undriven stores_pending_ext reads 0 (nothing buffered): the
        default/bare-metal harnesses are behaviorally unchanged."""
        dut = make_lsq_parent()
        bus_seen = _capture_bus(dut)
        for _ in range(3):
            dut.sim_tick()
            assert bus_seen[-1].bc_iew_has_stores_to_wb == (
                [False] * dut.cfg_max_threads
            )
