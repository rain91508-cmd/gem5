"""CSRFileCL component tests.

Spec reference: ADR 0011 (CSRFileCL inside IEW)

Tests the CSR file component in isolation before wiring into IEWCL.
Covers: construction, read, write, defaults, rdy guards, reset.
"""

from pymtl3 import CalleeIfcCL

import os
import sys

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


