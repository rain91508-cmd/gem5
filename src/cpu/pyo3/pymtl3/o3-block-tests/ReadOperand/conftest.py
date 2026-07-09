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
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    # Per Pitfall 4: CallerIfcCL uses .method = mock (replaces CallerPort).
    dut.fu_operand_int.method = lambda req: None
    dut.fu_operand_float.method = lambda req: None
    dut.fu_operand_branch.method = lambda req: None
    dut.fu_operand_vector.method = lambda req: None
    dut.fu_operand_mem.method = lambda req: None
    dut.ro_inst_issued.method = lambda *args: None
    dut.direct_complete.method = lambda bundle: None
    dut.lsq_execute_req.method = lambda req: None
    dut.csr_read.method = lambda *args: 0
    dut.rf_read.method = lambda *args: 0
    # D1: capture rf_read calls for testing
    dut._rf_read_calls = []
    def _capturing_rf_read(phys_reg):
        dut._rf_read_calls.append(phys_reg)
        return 0x42  # return known value
    dut.rf_read.method = _capturing_rf_read
    return dut


class MockPhysRegId:
    """Mock PhysRegId for testing rf_read invocations."""
    def __init__(self, flat_index=0, class_value=0, index=0):
        self.flat_index = flat_index
        self.class_value = class_value
        self.index = index


class MockInstruction:
    """Mock pyisa Instruction object for testing."""
    def __init__(self, seqnum=1, op_class="IntAluOp", num_src_regs=2,
                 num_dest_regs=1, category="INT_ALU_RR", tid=0,
                 dest_phys_reg=None, flags=0, csr_num=0, csr_write_valid=False,
                 predicate=True, fault=None, is_memref=False,
                 phys_src_regs=None, phys_dest_regs=None):
        self.seqNum = seqnum
        self.opClass = op_class
        self.numSrcRegs = num_src_regs
        self.numDestRegs = num_dest_regs
        self.category = category
        self.pc = 0x1000
        self.tid = tid
        self._dest_phys_reg = dest_phys_reg if dest_phys_reg is not None else [0] * num_dest_regs
        self.flags = flags
        self.csr_num = csr_num
        self.csr_write_valid = csr_write_valid
        self._predicate = predicate
        self.fault = fault
        self._is_memref = is_memref
        # D1: physical register arrays (set by Rename at dispatch)
        self.phys_src_reg = phys_src_regs if phys_src_regs is not None else [
            MockPhysRegId(i) for i in range(num_src_regs)
        ]
        if phys_dest_regs is not None:
            self.phys_dest_reg = phys_dest_regs
        else:
            self.phys_dest_reg = [MockPhysRegId(flat_index=v) for v in self._dest_phys_reg]

    def get_src_reg_idx(self, i):
        return i

    def get_dest_phys_reg(self, i):
        if i < len(self._dest_phys_reg):
            return self._dest_phys_reg[i]
        return 0

    def readPredicate(self):
        return self._predicate

    def isMemRef(self):
        return self._is_memref
