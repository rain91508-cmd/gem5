"""V-2.6b CSRFile tests: the vl/vtype trap_write keys + vlenb seed.

0xC20/0xC21 joined TRAP_WRITE_KEYS (12 -> 14): a {0xC20, 0xC21}
dict passed to trap_write must land in storage at the apply
edge (pre-V-2.6 it was silently dropped by the key filter).
0xC22 vlenb is seeded at reset (= VecDataWidth // 8 = 16) and
is NOT trap-writable (it is not in the table).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_csr_file


class TestV26VlVtypeHome:
    def test_trap_write_vl_vtype_land(self):
        """trap_write {0xC20: 7, 0xC21: 0xD1} lands after a tick."""
        dut = make_csr_file()
        # Reset values: absent keys read 0.
        assert dut.read(tid=0, csr_num=0xC20) == 0
        assert dut.read(tid=0, csr_num=0xC21) == 0
        dut.trap_write(0, {0xC20: 7, 0xC21: 0xD1})
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0xC20) == 7
        assert dut.read(tid=0, csr_num=0xC21) == 0xD1

    def test_vlenb_seed_reads_16_and_is_not_trap_writable(self):
        """0xC22 reads the reset seed 16; a trap_write carrying
        0xC22 does not change it (not a TRAP_WRITE_KEYS entry)."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0xC22) == 16
        dut.trap_write(0, {0xC22: 99, 0xC20: 3})
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0xC22) == 16
        # The same dict's vl entry DID land (the filter is
        # per-key, not per-dict).
        assert dut.read(tid=0, csr_num=0xC20) == 3
