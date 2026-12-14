"""V-2.6b CSRFile tests: the vl/vtype trap_write keys + vlenb seed.

0xC20/0xC21 joined TRAP_WRITE_KEYS (12 -> 14): a TrapUpdateSet
record carrying the vl/vtype slots passed to trap_write must
land in storage at the apply edge (pre-V-2.6 the pair was
silently dropped by the key filter).
0xC22 vlenb is seeded at reset (= VecDataWidth // 8 = 16) and
is NOT trap-writable (it is not in the table — under the F2
record form it has no slot and cannot be expressed at all).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_csr_file
from o3.csr_file_cl import TRAP_IDX_VL, TRAP_IDX_VTYPE
from o3.interfaces.types import TrapUpdateSet


def _vl_vtype_set(vl, vtype):
    tu = TrapUpdateSet()
    tu.values[TRAP_IDX_VL] = vl
    tu.present[TRAP_IDX_VL] = True
    tu.values[TRAP_IDX_VTYPE] = vtype
    tu.present[TRAP_IDX_VTYPE] = True
    return tu


class TestV26VlVtypeHome:
    def test_trap_write_vl_vtype_land(self):
        """trap_write {0xC20: 7, 0xC21: 0xD1} lands after a tick."""
        dut = make_csr_file()
        # Reset values: absent keys read 0.
        assert dut.read(tid=0, csr_num=0xC20) == 0
        assert dut.read(tid=0, csr_num=0xC21) == 0
        dut.trap_write(0, _vl_vtype_set(7, 0xD1))
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0xC20) == 7
        assert dut.read(tid=0, csr_num=0xC21) == 0xD1

    def test_vlenb_seed_reads_16_and_is_not_trap_writable(self):
        """0xC22 reads the reset seed 16; no trap_write can
        change it (not a TRAP_WRITE_KEYS entry — the record
        form has no 0xC22 slot)."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0xC22) == 16
        dut.trap_write(0, _vl_vtype_set(3, 0))
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0xC22) == 16
        # The same record's vl entry DID land (the filter is
        # per-slot, not per-record).
        assert dut.read(tid=0, csr_num=0xC20) == 3
