"""Layer 0 harness tests for the v2 frontend block tests.

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §3 (L0.2).

These tests prove the HARNESS, not any v2 block behavior.  Every helper is
proven by asserting its effect on a real DUT — never by asserting the
helper's own return value (testing-anti-patterns: never test a mock).
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup (house idiom, cf.
# ../BAC/test_bac_cl.py).
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    install_window,
    make_btb_v2,
    mk_records,
    tick,
)


def test_make_btb_v2_elaborates():
    """make_btb_v2 builds a BTB_v2 DUT that elaborates and resets."""
    btb = make_btb_v2()
    assert btb is not None
    # Elaboration actually completed: the CL component has its sim methods
    # bound by the DefaultPassGroup pass (a failed elaborate() would not).
    assert hasattr(btb, "sim_tick")
    assert hasattr(btb, "sim_reset")


def test_tick_advances_the_dut():
    """tick(dut, n) advances the DUT's simulation cycle count by exactly n.

    Asserts the DUT's own cycle counter (its effect on the DUT), not the
    helper's return value.
    """
    btb = make_btb_v2()
    before = btb.sim_cycle_count()
    tick(btb, 3)
    assert btb.sim_cycle_count() == before + 3


def test_install_window_makes_the_window_readable_from_the_dut():
    """install_window's effect lands IN the DUT: a window read returns the
    records that were installed, at their absolute offsets."""
    btb = make_btb_v2()
    wbase = 0x1000  # 32B-aligned
    install_window(btb, wbase, mk_records(0, 3, 7))

    from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowReq

    resp = btb.window_req(BTBWindowReq(start_pc=wbase, tid=0))
    assert resp.window_base == wbase
    assert resp.count == 3
    assert sorted(r.offset for r in resp.records[: resp.count]) == [0, 3, 7]


def test_mk_records_places_records_at_the_given_offsets():
    """mk_records' effect lands IN the DUT: the offsets read back are the
    offsets requested, not the positional indices 0..n-1.

    (Catches a mk_records that ignores its arguments and enumerates.)
    """
    btb = make_btb_v2()
    wbase = 0x2000
    install_window(btb, wbase, mk_records(2, 5))

    from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowReq

    resp = btb.window_req(BTBWindowReq(start_pc=wbase, tid=0))
    offsets = sorted(r.offset for r in resp.records[: resp.count])
    assert offsets == [2, 5]
    assert offsets != [0, 1]
