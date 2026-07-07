"""Shared test infrastructure for ReadOperandCL component tests."""

import os
import sys
import types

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


def make_read_operand(**kwargs):
    """Construct a ReadOperandCL instance."""
    from o3.read_operand_cl import ReadOperandCL
    defaults = {}
    defaults.update(kwargs)
    dut = ReadOperandCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


class MockInstruction:
    """Mock pyisa Instruction object for testing."""
    def __init__(self, seqnum=1, op_class="IntAluOp", num_src_regs=2,
                 num_dest_regs=1, category="INT_ALU_RR"):
        self.seqNum = seqnum
        self.opClass = op_class
        self.numSrcRegs = num_src_regs
        self.numDestRegs = num_dest_regs
        self.category = category
        self.pc = 0x1000

    def get_src_reg_idx(self, i):
        return i
