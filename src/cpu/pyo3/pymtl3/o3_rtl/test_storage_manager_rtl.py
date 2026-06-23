"""Comprehensive test for StorageManagerRTL.

Tests elaboration, basic simulation, and operation sequencing.
"""

import sys
sys.path.insert(0, 'src/cpu/pyo3/pymtl3')

from pymtl3 import *
from o3_rtl.storage_manager_rtl import StorageManagerRTL
from o3_rtl.interfaces.storage_manager_ifc_rtl import (
    mk_alloc_msg_bits,
    mk_push_back_msg_bits,
    mk_insert_after_msg_bits,
    mk_release_head_msg_bits,
    mk_squash_to_msg_bits,
    mk_write_entry_msg_bits,
    mk_pop_front_msg_bits,
    mk_clear_msg_bits,
    mk_reset_msg_bits,
)


def test_elaborate_bpu():
    """Test BPU mode elaboration."""
    print("Test: BPU mode elaborate")
    dut = StorageManagerRTL(
        cfg_depth=8,
        cfg_num_threads=2,
        entry_nbits=32,
        cfg_support_squash_at_idx=True,
    )
    dut.elaborate()
    dut.apply(DefaultPassGroup())
    print("  PASS")


def test_elaborate_ftq():
    """Test FTQ mode elaboration."""
    print("Test: FTQ mode elaborate")
    dut = StorageManagerRTL(
        cfg_depth=8,
        cfg_num_threads=1,
        entry_nbits=16,
        cfg_support_squash_at_idx=False,
    )
    dut.elaborate()
    dut.apply(DefaultPassGroup())
    print("  PASS")


def test_elaborate_multi_configs():
    """Test various parameter combinations."""
    print("Test: multi-config elaborate")
    for depth in [4, 8, 16]:
        for threads in [1, 2, 4]:
            for mode in [True, False]:
                dut = StorageManagerRTL(
                    cfg_depth=depth,
                    cfg_num_threads=threads,
                    entry_nbits=32,
                    cfg_support_squash_at_idx=mode,
                )
                dut.elaborate()
                dut.apply(DefaultPassGroup())
    print("  PASS")


def test_reset_simulation():
    """Test reset behavior."""
    print("Test: reset simulation")
    dut = StorageManagerRTL(
        cfg_depth=8,
        cfg_num_threads=2,
        entry_nbits=32,
        cfg_support_squash_at_idx=True,
    )
    dut.elaborate()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    print("  PASS")


def test_tick_simulation():
    """Test that tick works without errors."""
    print("Test: tick simulation")
    dut = StorageManagerRTL(
        cfg_depth=4,
        cfg_num_threads=1,
        entry_nbits=16,
        cfg_support_squash_at_idx=False,
    )
    dut.elaborate()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()

    # Tick a few cycles with no inputs
    for _ in range(5):
        dut.sim_tick()

    # Verify read ports are driven correctly after reset
    assert not dut.is_full_out, "Should not be full after reset (8 entries, 0 used)"
    assert dut.is_empty_out[0], "Should be empty after reset"
    assert not dut.get_oldest_valid[0], "Should not have oldest after reset"
    print("  PASS")


def test_alloc_simple():
    """Test a simple alloc cycle in BPU mode."""
    print("Test: alloc cycle")
    from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

    dut = StorageManagerRTL(
        cfg_depth=4,
        cfg_num_threads=1,
        entry_nbits=32,
        cfg_support_squash_at_idx=True,
        cfg_max_allocs_per_cycle=1,
    )
    dut.elaborate()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()

    # Apply an alloc request
    AllocMsg = mk_alloc_msg_bits(1, 32)
    alloc_req = AllocMsg(tid=0, data_valid=0, data=0)

    # Drive alloc interface
    dut.alloc_recv[0].val @= 1
    dut.alloc_recv[0].msg @= alloc_req

    dut.sim_tick()

    # After tick, alloc should have been processed
    # Output should show valid=1 if free entries existed
    print(f"  alloc_out_valid={dut.alloc_out_valid[0]}")
    print(f"  alloc_out_idx={dut.alloc_out_idx[0]}")

    # After one alloc, is_full should still be 0 with depth=4
    assert not dut.is_full_out, "Should not be full with 1 alloc out of 4"

    dut.sim_tick()
    print("  PASS")


if __name__ == "__main__":
    test_elaborate_bpu()
    test_elaborate_ftq()
    test_elaborate_multi_configs()
    test_reset_simulation()
    test_tick_simulation()
    test_alloc_simple()
    print("\nAll tests PASSED")