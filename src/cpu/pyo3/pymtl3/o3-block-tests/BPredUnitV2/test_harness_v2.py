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
    btb_read,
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


def test_the_array_elaborates_its_banks():
    """#52: the harness builds the PARTITION, so it must prove the parts came with
    it.  A container whose children never ran `construct()` would still elaborate,
    reset and tick — while holding nothing.  So the pin is the shape the container
    exists to create: the bank count asked for, a port set on every bank, and a
    routing accessor that names a bank inside its own array.
    """
    btb = make_btb_v2(cfg_num_banks=4)
    assert btb._cfg_num_banks == 4
    assert len(btb.banks) == 4
    for bank in btb.banks:
        for name in ("window_req", "update_req", "fill_req", "flush_req"):
            assert hasattr(bank, name), f"a bank lost its {name}"
    for w in range(4):
        pc = 0x1000 + 32 * w
        assert 0 <= btb.bank_of(pc) < 4
        assert btb.banks[btb.bank_of(pc)] in btb.banks
        install_window(btb, pc, mk_records(0))
    tick(btb, 2)
    assert btb.total_port_defer_cycles() == 0, (
        "four banks writing four different windows deferred — the write port is "
        "not per-bank, so banking buys nothing"
    )
    assert [btb_read(btb, 0x1000 + 32 * w).count for w in range(4)] == [1, 1, 1, 1]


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

    resp = btb_read(btb, wbase)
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

    resp = btb_read(btb, wbase)
    offsets = sorted(r.offset for r in resp.records[: resp.count])
    assert offsets == [2, 5]
    assert offsets != [0, 1]
