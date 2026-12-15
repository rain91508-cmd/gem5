"""Shared test infrastructure for FUPoolCL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick(). Also sets up pyisa imports for real
Instruction object construction via Decoder.

Spec reference: FUPool_Block_Spec.md
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------
import pymtl3

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Add pyisa paths for real Instruction object construction
# ---------------------------------------------------------------------------
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

# ---------------------------------------------------------------------------
# Step 4: Create dummy 'o3' and 'o3.interfaces' package modules so that
#         o3/__init__.py (which imports the full pipeline) is bypassed,
#         while still allowing `from o3.fu_pool_cl import FUPoolCL`
#         and `from o3.interfaces.types import ...`.
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Inter-test state cleanup
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_fupool(**kwargs):
    """Construct a FUPoolCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    Returns the FUPoolCL object ready for testing.

    Spec reference: FUPool_Block_Spec.md §1, §7.
    """
    from o3.fu_pool_cl import FUPoolCL, FUPoolCfg

    defaults = {}
    defaults.update(kwargs)
    dut = FUPoolCL(cfg=FUPoolCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()

    # Mock CallerIfcCL outputs that are not wired to a parent.
    # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue time).
    dut.fu_complete.method = lambda *a, **kw: None
    # ADR 0033 §10: fu_real_complete fired by FUPool for IQ dealloc + wakeup.
    dut.fu_real_complete.method = lambda *a, **kw: None
    # ADR 0033 §12: fu_early_complete fired by FUPool for speculative wakeup.
    dut.fu_early_complete.method = lambda *a, **kw: None
    # ADR 0030: fu_complete_lsq_load/store for STA/LDA eff_addr handoff.
    dut.fu_complete_lsq_load.method = lambda *a, **kw: None
    dut.fu_complete_lsq_store.method = lambda *a, **kw: None
    # ADR 0033 §10 Primary path: sb_setReg fired by FUPool directly to
    # Scoreboard at completion cycle N (replaces WriteBack→sb_setReg at N+1).
    dut.sb_setReg.method = lambda phys_reg: None

    return dut


def _snap(inst, encoding):
    from o3.interfaces.inst_snapshot_ifc import snapshot_from_pyisa

    return snapshot_from_pyisa(inst, encoding)


def make_add_pyisa_instruction():
    """Decode a real pyisa ADD instruction via Decoder.

    Constructs ADD x10, x10, x11 (opcode=0x33, funct3=0, funct7=0,
    rd=10, rs1=10, rs2=11). Returns (Instruction, encoding) — the
    live pyisa object itself, for tests whose subject is the
    pyisa compute (the snapshot no longer carries the object:
    no-handle contract, 2026-12-06).
    """
    from riscv.decoder import Decoder

    # ADD x10, x10, x11
    # Encoding: funct7=0, rs2=11, rs1=10, funct3=0, rd=10, opcode=0x33
    encoding = (
        (0 << 25) | (11 << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x33
    )
    decoder = Decoder()
    inst = decoder.decode_inst(encoding, 1)  # rv_type=1 for RV64
    return inst, encoding


def make_add_instruction(rs1_val=100, rs2_val=200):
    """Create the ADD instruction's InstSnapshot via Decoder.

    Returns:
        InstSnapshot of ADD x10, x10, x11.
    """
    inst, encoding = make_add_pyisa_instruction()
    return _snap(inst, encoding)


def make_float_add_instruction(rd=10, rs1=8, rs2=9):
    """Create a real pyisa FADD.S instruction via Decoder.

    Constructs FADD.S f10, f8, f9 (opcode=0x53, funct7=0x00,
    funct3=rm=0, rd=10, rs1=8, rs2=9). Returns the Instruction
    object with category='FPU_RR' and compute() method.

    Returns:
        Instruction object (Fadd_s class instance)
    """
    from riscv.decoder import Decoder

    # FADD.S: funct7=0x00, rs2, rs1, rm=0, rd, opcode=0x53
    encoding = (
        (0x00 << 25) | (rs2 << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x53
    )
    decoder = Decoder()
    inst = decoder.decode_inst(encoding, 1)
    return _snap(inst, encoding)


def make_fcvt_h_w_instruction(rd=10, rs1=10):
    """Create a real pyisa FCVT.H.W instruction via Decoder.

    Constructs FCVT.H.W f10, x10 (opcode=0x53, funct7=0x6A, rs2=0).
    Returns the Instruction object (Fcvt_h_w class instance,
    category='FPU_INT_TO_FLOAT').

    Returns:
        Instruction object (Fcvt_h_w class instance)
    """
    from riscv.decoder import Decoder

    # FCVT.H.W: funct7=0x6A, rs2=0, rs1, rm=0, rd, opcode=0x53
    encoding = (
        (0x6A << 25) | (0 << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x53
    )
    decoder = Decoder()
    inst = decoder.decode_inst(encoding, 1)
    return _snap(inst, encoding)


def make_fmv_x_h_instruction(rd=10, rs1=10):
    """Create a real pyisa FMV.X.H instruction via Decoder.

    Constructs FMV.X.H x10, f10 (opcode=0x53, funct7=0x72, rs2=0).
    Returns the Instruction object (Fmv_x_h class instance,
    category='FPU_FLOAT_TO_INT').

    Returns:
        Instruction object (Fmv_x_h class instance)
    """
    from riscv.decoder import Decoder

    # FMV.X.H: funct7=0x72, rs2=0, rs1, rm=0, rd, opcode=0x53
    encoding = (
        (0x72 << 25) | (0 << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x53
    )
    decoder = Decoder()
    inst = decoder.decode_inst(encoding, 1)
    return _snap(inst, encoding)


def make_csr_instruction(csr_num, rs1=1, rd=0, funct3=1):
    """Create a real pyisa CSRRW-family instruction via Decoder.

    Constructs CSRRW rd, csr, rs1 (opcode=0x73, funct3=1). Returns the
    Instruction object with category='CSR' and compute() method (which
    stamps inst.csr_num from the encoding).
    """
    from riscv.decoder import Decoder

    encoding = (
        ((csr_num & 0xFFF) << 20)
        | (rs1 << 15)
        | (funct3 << 12)
        | (rd << 7)
        | 0x73
    )
    decoder = Decoder()
    inst = decoder.decode_inst(encoding, 1)
    return _snap(inst, encoding)


def make_add_operands(src_val_0=100, src_val_1=200):
    """Create IntAluRROperands for ADD instruction."""
    from pyisa.riscv.phase_dataclasses import IntAluRROperands

    return IntAluRROperands(src_val_0=src_val_0, src_val_1=src_val_1)
