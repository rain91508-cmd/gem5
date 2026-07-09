"""Shared test infrastructure for WriteBackCL component tests."""

import os, sys, types
import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup

@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()

def make_write_back(**kwargs):
    from o3.write_back_cl import WriteBackCL
    defaults = {}
    defaults.update(kwargs)
    dut = WriteBackCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    # Per Pitfall 4: CallerIfcCL uses .method = mock (replaces CallerPort).
    dut.wb_wake_destreg.method = lambda payload: None  # ADR 0028: (dest_regs[], decr_wb_outstanding)
    # ADR 0010: rf_write is per-class per-port 2D list.
    for cls_ports in dut.rf_write:
        for port in cls_ports:
            port.method = lambda payload: None
    dut.sb_setReg.method = lambda idx: None
    dut.wb_mispredict.method = lambda info: None
    dut.wb_fault.method = lambda info: None
    dut.wb_rob_update.method = lambda info: None
    dut.wb_csr_write.method = lambda payload: None  # WB-G4: (csr_num, data) tuple
    # G3: alias ro_inst_issued → ro_inst_issued_int for backward compat
    dut.ro_inst_issued = dut.ro_inst_issued_int
    return dut


def capture_rf_write(dut):
    """Capture all rf_write calls (all classes, all ports) into a list.

    ADR 0010: rf_write is a 2D list rf_write[cls][w]. This helper mocks
    every port to append its payload to a single list, preserving FIFO
    order within each cycle (crossbar processes slots in order).
    """
    calls = []
    for cls_ports in dut.rf_write:
        for p in cls_ports:
            p.method = lambda payload: calls.append(payload)
    return calls
