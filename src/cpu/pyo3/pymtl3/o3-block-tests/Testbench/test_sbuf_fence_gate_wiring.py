"""Cachehier wiring pin (ADR 0045) — the sbuf fence-gate term end to end.

Chain under test: real L1D §1.17 `sbuf_empty` status output -> the TB wire
(`s.core.stores_pending_ext //= s.l1d.sbuf_empty`, PSQ §3.5 ADR-0045
amendment) -> the LSQParent `bc_iew_has_stores_to_wb` build ->
iew/o3_control merge -> the Commit §1.7 gate sample.

A store absorbed-but-undrained in the real Sbuffer must hold the gate
(`has_stores_to_wb = (SQ not empty) OR (Sbuffer not empty)`); this test
FAILS if the TB wire is missing or tied off — the gate sample would stay
False while `sbuf_empty` reads 0.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq  # noqa: E402
from o3_testbench.o3_core_cachehier_tb_cl import (  # noqa: E402
    O3CoreCachehierTbCL,
)


def _gate(tb):
    """Commit §1.7 gate sample: the latched iew_has_stores_to_wb level."""
    return tb.core.control.commit.get_has_stores_to_wb_prev(0)


def test_absorbed_store_holds_commit_gate_through_tb_wire():
    tb = O3CoreCachehierTbCL(exit_addr=0x80001000)
    tb.apply(DefaultPassGroup())
    tb.sim_reset()
    tb.wire_handlers()

    # Hold the drain-write channel (RegChannel recv backpressure): the
    # absorbed store stays live in the Sbuffer (§3.8 — the entry frees only
    # on the drain accept).
    tb.ch_d_store_req.recv.rdy.method = lambda: False

    for _ in range(2):
        tb.sim_tick()
    assert int(tb.l1d.sbuf_empty) == 1  # §1.17: nothing buffered yet
    assert _gate(tb) is False  # default tie-off: gate clear

    # One cacheable store into the D-side tap (physical address: the tap
    # queue is post-DTLB, exactly where the core's drain lands).
    tb._d_store_q.append(
        StoreToDCacheReq(phys_addr=0x1000, size=4, data=0xA5A5A5A5, idx=1)
    )
    tb.sim_tick()  # accept: absorb staged (P1) -> sbuf_empty = 0
    assert int(tb.l1d.sbuf_empty) == 0  # absorbed-but-undrained
    tb.sim_tick()  # the aggregation's bus reaches the Commit sample
    assert _gate(tb) is True  # gate held over the buffered write

    # The gate stays asserted while the store sits in the Sbuffer.
    for _ in range(3):
        assert int(tb.l1d.sbuf_empty) == 0
        assert _gate(tb) is True
        tb.sim_tick()

    # Release the drain: once the Sbuffer empties the gate drops (the
    # sample trails the aggregation by one bus transit).
    tb.ch_d_store_req.recv.rdy.method = lambda: True
    for _ in range(8):
        tb.sim_tick()
        if int(tb.l1d.sbuf_empty) == 1 and _gate(tb) is False:
            break
    assert int(tb.l1d.sbuf_empty) == 1  # drained
    assert _gate(tb) is False
