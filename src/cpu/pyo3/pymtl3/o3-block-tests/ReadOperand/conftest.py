"""Shared test infrastructure for ReadOperandBaseCL component tests.

Migrated from the old monolithic ReadOperandCL to the per-cluster
ReadOperandBaseCL architecture (Round 8b, 2026-07-09). Uses
ReadOperandIntCL as the concrete subclass for testing the base class
logic.
"""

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
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)
    """
    import os
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()  # linecache + GC + random.seed(42)

    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()  # reseed from system entropy (truly random)


def make_read_operand(**kwargs):
    """Construct a ReadOperandIntCL instance (extends ReadOperandBaseCL).

    ReadOperandIntCL is the simplest concrete subclass - it uses the base
    class logic directly without any overrides. This makes it ideal for
    testing ReadOperandBaseCL behavior.

    The old ReadOperandCL was a monolithic component handling all 5 clusters
    with per-slot fromIQ_{N} ports and per-cluster fu_operand_{cluster} ports.
    The new architecture splits this into 5 per-cluster components, each
    extending ReadOperandBaseCL with a single fromIQ and single fu_operand.
    """
    from o3.read_operand_int_cl import ReadOperandIntCL, ReadOperandCfg

    defaults = {}
    defaults.update(kwargs)
    dut = ReadOperandIntCL(cfg=ReadOperandCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    dut.fu_operand.method = lambda req: None
    dut.ro_inst_issued.method = lambda *args: None
    dut.direct_complete.method = lambda bundle: None
    dut.csr_read.method = lambda *args: 0
    dut.read_triggers.method = lambda *args: None
    dut.completion_done.method = lambda *args: None
    dut.rf_read.method = lambda *args: 0
    # ADR 0033 §10 Primary path: bypass_query default miss → fall through
    # to rf_read. Tests that verify bypass behavior override this mock.
    dut.bypass_query.method = lambda phys_reg: (False, 0)
    # Capture rf_read calls for testing
    dut._rf_read_calls = []

    def _capturing_rf_read(phys_reg):
        dut._rf_read_calls.append(phys_reg)
        return 0x42  # return known value

    dut.rf_read.method = _capturing_rf_read
    return dut


from o3.interfaces.types import PhysRegId as _PhysRegId


class MockPhysRegId(_PhysRegId):
    """PhysRegId for testing rf_read invocations.

    The real dataclass, not a duck-typed stand-in: the model reads
    .reg_class directly (the getattr() normalization removed the
    default that used to mask this mock's missing field). The
    legacy class_value kwarg maps onto reg_class.
    """

    def __init__(self, flat_index=0, class_value=0, index=0):
        super().__init__(
            reg_class=class_value, index=index, flat_index=flat_index
        )
        self.class_value = class_value


class MockInstruction:
    """Mock pyisa Instruction object for testing.

    Compatible with both the old ReadOperandCL interface (seqNum, opClass,
    numSrcRegs) and the new ReadOperandBaseCL interface (seqnum, op_class,
    numSrcRegs via attribute, phys_src_reg/phys_dest_reg arrays).
    """

    def __init__(
        self,
        seqnum=1,
        op_class="IntAluOp",
        num_src_regs=2,
        num_dest_regs=1,
        tid=0,
        dest_phys_reg=None,
        flags=0,
        csr_num=0,
        csr_write_valid=False,
        predicate=True,
        fault=None,
        is_memref=False,
        phys_src_regs=None,
        phys_dest_regs=None,
    ):
        self.seqnum = seqnum
        self.seqNum = seqnum  # backward compat
        self.op_class = op_class
        self.opClass = op_class  # backward compat
        self.numSrcRegs = num_src_regs
        self.numDestRegs = num_dest_regs
        self.tid = tid
        self._dest_phys_reg = (
            dest_phys_reg if dest_phys_reg is not None else [0] * num_dest_regs
        )
        self.flags = flags
        self.csr_num = csr_num
        self.csr_write_valid = csr_write_valid
        self._predicate = predicate
        self.fault = fault
        self._is_memref = is_memref
        # Physical register arrays (set by Rename at dispatch)
        self.phys_src_reg = (
            phys_src_regs
            if phys_src_regs is not None
            else [MockPhysRegId(i) for i in range(num_src_regs)]
        )
        if phys_dest_regs is not None:
            self.phys_dest_reg = phys_dest_regs
        else:
            self.phys_dest_reg = [
                MockPhysRegId(flat_index=v) for v in self._dest_phys_reg
            ]

    def readPredicate(self):
        return self._predicate

    def isMemRef(self):
        return self._is_memref


def make_iq_issue_req(inst, fu_idx=0, squashed=False):
    """Build an IQIssueReq for the new ReadOperandBaseCL fromIQ interface.

    The old ReadOperandCL used per-slot fromIQ_{N}(inst, fu_idx, squashed, inst_list_idx).
    The new ReadOperandBaseCL uses a single fromIQ(IQIssueReq) port.
    """
    from o3.interfaces.iq_issue_ifc import IQIssueReq
    from o3.interfaces.inst_snapshot_ifc import InstSnapshot

    if isinstance(inst, MockInstruction):
        inst = InstSnapshot(
            seqnum=inst.seqnum,
            tid=inst.tid,
            op_class=inst.op_class,
            num_src_regs=inst.numSrcRegs,
            num_dest_regs=inst.numDestRegs,
            phys_src_reg=inst.phys_src_reg,
            phys_dest_reg=inst.phys_dest_reg,
            flags=inst.flags,
            csr_num=inst.csr_num,
            csr_write_valid=inst.csr_write_valid,
            fault=inst.fault if isinstance(inst.fault, int) else 0,
            predicate=inst.readPredicate(),
            mach_inst=(inst.csr_num & 0xFFF) << 20,
            cluster_id=getattr(inst, "cluster_id", 0),
            iq_local_id=getattr(inst, "iq_local_id", 0),
        )
    return IQIssueReq(inst=inst, fu_idx=fu_idx, squashed=squashed)
