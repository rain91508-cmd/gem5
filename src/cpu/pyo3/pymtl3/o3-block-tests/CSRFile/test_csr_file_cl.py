"""CSRFileCL component tests.

Spec reference: ADR 0011 (CSRFileCL inside IEW)

Tests the CSR file component in isolation before wiring into IEWCL.
Covers: construction, read, write, defaults, rdy guards, reset.
"""

import os
import sys

from pymtl3 import CalleeIfcCL

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_csr_file


class TestConstruction:
    """CSRFileCL constructs and exposes the expected ports."""

    def test_constructs_with_default_params(self):
        """CSRFileCL constructs with no arguments."""
        dut = make_csr_file()
        assert dut is not None

    def test_exposes_read_callee_ifc(self):
        """CSRFileCL exposes a 'read' CalleeIfcCL port."""
        dut = make_csr_file()
        assert hasattr(dut, "read")
        assert isinstance(dut.read, CalleeIfcCL)

    def test_exposes_write_callee_ifc(self):
        """CSRFileCL exposes a 'write' CalleeIfcCL port."""
        dut = make_csr_file()
        assert hasattr(dut, "write")
        assert isinstance(dut.write, CalleeIfcCL)

    def test_read_rdy_is_true_after_reset(self):
        """read.rdy() returns True after reset (always readable)."""
        dut = make_csr_file()
        assert dut.read.rdy() is True


class TestRead:
    """CSRFileCL.read() returns CSR values."""

    def test_read_uninitialized_csr_returns_zero(self):
        """Reading a CSR that was never written returns 0."""
        dut = make_csr_file()
        # CSR 0xC00 (cycle) was never written — should return 0
        val = dut.read(tid=0, csr_num=0xC00)
        assert val == 0

    def test_read_misa_returns_default_after_reset(self):
        """Reading misa (0x301) after reset returns the RV64G default."""
        dut = make_csr_file()
        val = dut.read(tid=0, csr_num=0x301)
        assert val == 0x8000000000141129


class TestWrite:
    """CSRFileCL.write() stores values readable on the next cycle."""

    def test_write_then_read_returns_value_after_tick(self):
        """Writing a CSR then ticking makes the value readable."""
        dut = make_csr_file()
        # Write CSR 0x340 (mscratch) = 0xDEADBEEF
        dut.write(tid=0, csr_num=0x340, value=0xDEADBEEF)
        # Before tick: not yet committed
        assert dut.read(tid=0, csr_num=0x340) == 0
        # Tick to commit the write
        dut.sim_tick()
        # After tick: value is readable
        assert dut.read(tid=0, csr_num=0x340) == 0xDEADBEEF

    def test_write_rdy_false_when_pending(self):
        """write.rdy() is False when a write is pending (not yet committed)."""
        dut = make_csr_file()
        assert dut.write.rdy() is True
        dut.write(tid=0, csr_num=0x340, value=42)
        assert dut.write.rdy() is False
        dut.sim_tick()
        assert dut.write.rdy() is True


class TestMultiThread:
    """CSRFileCL isolates CSR state per thread."""

    def test_write_tid0_does_not_affect_tid1(self):
        """Writing a CSR on tid=0 doesn't affect tid=1's view."""
        dut = make_csr_file(cfg_max_threads=2)
        dut.write(tid=0, csr_num=0x340, value=0xAAAA)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x340) == 0xAAAA
        assert dut.read(tid=1, csr_num=0x340) == 0


class TestOverwriteAndReset:
    """CSRFileCL handles overwrite and reset correctly."""

    def test_overwrite_csr_returns_latest_value(self):
        """Writing the same CSR twice returns the latest value."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x340, value=0x1111)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x340, value=0x2222)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x340) == 0x2222

    def test_reset_restores_misa_default(self):
        """After sim_reset(), misa is restored to default."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x301, value=0x1234)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x301) == 0x1234
        dut.sim_reset()
        assert dut.read(tid=0, csr_num=0x301) == 0x8000000000141129


class TestTwoWriterSlots:
    """ADR 0011 extension (F2.1): WB write and Commit write use SEPARATE
    pending slots — firing both in the same cycle lands both after a tick.

    The two-writer shape: WriteBack's wb_csr_write (non-fcsr CSR completion,
    e.g. 0x340) and Commit's cmt_csr_write (retired fflags dest → 0x003
    fcsr composite) are both registered writes. Before the F2.1 fix both
    routed to the SAME _pending_write slot, so a same-cycle fire silently
    lost one write (the second overwrote the first). Now they use
    _pending_write / _pending_cmt_write respectively, both consumed by the
    same @update_ff (up_csr_write).
    """

    def test_wb_and_cmt_write_same_cycle_both_land(self):
        """Fire write() + cmt_write() same cycle → BOTH committed after tick."""
        dut = make_csr_file()
        # WriteBack writer: non-fcsr CSR (0x340 = mscratch).
        dut.write(tid=0, csr_num=0x340, value=0xDEADBEEF)
        # Commit writer: retired fflags dest → fcsr composite (0x003).
        # Pass an unmasked value to verify the & 0xFF composite mask.
        dut.cmt_write(tid=0, csr_num=0x003, value=0x1AB)
        # Both slots occupied → both rdy guards deassert.
        assert dut.write.rdy() is False
        assert dut.cmt_write.rdy() is False
        # Before tick: neither committed.
        assert dut.read(tid=0, csr_num=0x340) == 0
        assert dut.read(tid=0, csr_num=0x003) == 0
        dut.sim_tick()
        # After tick: both committed (0x1AB masked to 8-bit composite 0xAB).
        assert dut.read(tid=0, csr_num=0x340) == 0xDEADBEEF
        assert dut.read(tid=0, csr_num=0x003) == 0xAB

    def test_wb_and_cmt_write_same_cycle_rdy_restore(self):
        """After the tick that lands both, both rdy guards reassert."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x340, value=1)
        dut.cmt_write(tid=0, csr_num=0x003, value=2)
        dut.sim_tick()
        assert dut.write.rdy() is True
        assert dut.cmt_write.rdy() is True

    def test_cmt_write_field_merge_preserves_frm(self):
        """cmt_write folds the fflags field into the composite like write."""
        dut = make_csr_file()
        # Set frm = 0b111 (7) via the composite first.
        dut.cmt_write(tid=0, csr_num=0x003, value=0xE0)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x003) == 0xE0
        # fflags view write must preserve the untouched frm field:
        # fflags 0x1A | frm 0x7 → composite 0xFA.
        dut.cmt_write(tid=0, csr_num=0x001, value=0x1A)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x003) == 0xFA
        assert dut.read(tid=0, csr_num=0x001) == 0x1A
