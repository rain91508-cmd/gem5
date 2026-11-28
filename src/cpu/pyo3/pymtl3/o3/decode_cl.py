"""DecodeCL — Decode stage (CL implementation).

Spec reference: Decode Block Spec Sections 1-7

Decodes fetched instructions, performs early mispredict detection for
direct PC-relative branches, and pushes decoded instructions to the
decode-to-rename buffer.

Interface Contract:
  - CalleeIfcCL: fetch_from, backward_ctrl, dr_pop
  - CallerIfcCL: decode_to_rename, decode_squash_to_fetch, decode_bpu_correction

State Invariants:
  - _reg_* is only written by @update_ff (registered state)
  - _next_* is written by methods (next-state wires)
  - Squashing is a one-cycle transient: set in cycle N, cleared in N+1
  - Preload buffer and decode-to-rename buffer use inline StorageManager
    linked-list pattern (same as FetchCL fetchQueue)
  - ADR-0052 D16 step 2: the per-thread _state_reg_cont_* record names the
    last instruction Decode sent on; every instruction Decode processes must
    sit at its expected_next or the front resteers (want-0
    decode_continuity_squashes). Any squash/redirect invalidates the record.
"""

import os
import sys
from dataclasses import (
    dataclass,
    field,
)
from enum import IntEnum

# ---------------------------------------------------------------------------
# Path setup: pymtl3 and pyisa
# ---------------------------------------------------------------------------

# NOTE: Load pyisa BEFORE pymtl3 so the patched pyisa pyisa_dir shadows the
# bundled one. Putting pymtl3 first (as dispatch/per_thread_fetch used to) caused
# the wrong ISA to load and silently broke sltiu sign-extension.
_pyisa_dir = os.path.join(os.path.dirname(__file__), "..", "pyisa", "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pyisa.riscv.runtime import BranchFlags
from pymtl3 import *
from riscv.decoder import Decoder as RiscvDecoder
from riscv.decoder import (
    decode_branch_flag,
    decode_destRegIdx,
    decode_numDestRegs,
    decode_numSrcRegs,
    decode_opClass,
    decode_srcRegIdx,
)

from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.decode_rename_ifc import (
    DecodeToRenameReq,
    DynInstDecodeRename,
)
from .interfaces.fetch_decode_ifc import (
    DynInstFetchDecode,
    FetchToDecodeReq,
)
from .interfaces.types import (
    REG_CLASS_FFLAGS,
    REG_CLASS_INT,
    RegId,
)
from .params import O3Params as P

# ---------------------------------------------------------------------------
# pyisa decoder — per-field decode functions (Spec Section 6)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Decode FSM states (Spec Section 6)
# ---------------------------------------------------------------------------


class DecodeStatus(IntEnum):
    """Per-thread decode FSM state (Spec Section 6.2).

    Running(0): Normal decode.  Eligible for thread selection.
    Idle(1):    No instructions.  Functionally identical to Running.
    Squashing(2): Thread is squashing.  Not eligible for selection.
    """

    Running = 0
    Idle = 1
    Squashing = 2


# ---------------------------------------------------------------------------
# Branch type enum (matches BACCL BranchType, Spec Section 1.3)
# ---------------------------------------------------------------------------


class BranchType(IntEnum):
    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


# ---------------------------------------------------------------------------
# OpClass string → integer mapping (for dr_inst_static_opcode field)
# ---------------------------------------------------------------------------

_OPCLASS_MAP = {
    "No_OpClass": 0,
    "IntAluOp": 1,
    "IntMultOp": 2,
    "IntDivOp": 3,
    "FloatAddOp": 4,
    "FloatCmpOp": 5,
    "FloatCvtOp": 6,
    "FloatMultOp": 7,
    "FloatDivOp": 8,
    "FloatSqrtOp": 9,
    "FloatMemReadOp": 10,
    "FloatMemWriteOp": 11,
    "MemReadOp": 12,
    "MemWriteOp": 13,
    "CondBranchOp": 14,  # ADR 0031: BEQ/BNE/...
    "DirectBranchOp": 15,  # ADR 0031: JAL/JALR/...
    "IprAccessOp": 16,
    "InstPrefetchOp": 17,
    "SimdAddOp": 18,
    "SimdAddAccOp": 19,
    "SimdAluOp": 20,
    "SimdCmpOp": 21,
    "SimdCvtOp": 22,
    "SimdMiscOp": 23,
    "SimdMultOp": 24,
    "SimdMultAccOp": 25,
    "SimdShiftOp": 26,
    "SimdShiftAccOp": 27,
    "SimdSqrtOp": 28,
    "SimdFloatAddOp": 29,
    "SimdFloatAluOp": 30,
    "SimdFloatCmpOp": 31,
    "SimdFloatCvtOp": 32,
    "SimdFloatDivOp": 33,
    "SimdFloatMiscOp": 34,
    "SimdFloatMultOp": 35,
    "SimdFloatMultAccOp": 36,
    "SimdFloatSqrtOp": 37,
    "SimdReduceAddOp": 38,
    "SimdReduceAluOp": 39,
    "SimdReduceCmpOp": 40,
    "SimdReduceCvtOp": 41,
    "SimdReduceDivOp": 42,
    "SimdReduceMiscOp": 43,
    "SimdReduceMultOp": 44,
    "SimdReduceSqrtOp": 45,
    "SimdReduceCvtOp": 46,
    "VectorAluOp": 47,
    "VectorCmpOp": 48,
    "VectorDivOp": 49,
    "VectorMiscOp": 50,
    "VectorMultOp": 51,
    "VectorShiftOp": 52,
    "VectorFloatAddOp": 53,
    "VectorFloatCmpOp": 54,
    "VectorFloatDivOp": 55,
    "VectorFloatMiscOp": 56,
    "VectorFloatMultOp": 57,
    "VectorFloatSqrtOp": 58,
    "VectorFloatCvtOp": 59,
    "VectorReduceAddOp": 60,
    "VectorReduceCmpOp": 61,
    "VectorReduceDivOp": 62,
    "VectorReduceMiscOp": 63,
    "VectorReduceMultOp": 64,
    "VectorReduceSqrtOp": 65,
    "VectorReduceCvtOp": 66,
    "MatrixAluOp": 67,
    "MatrixCmpOp": 68,
    "VectorConfigOp": 69,
    "VectorConfigMovOp": 70,
}

# ---------------------------------------------------------------------------
# Internal Frontend signal request types (Spec Sections 1.4, 1.5)
# ---------------------------------------------------------------------------


@dataclass
class DecodeSquashToFetchReq:
    """Decode -> Fetch internal Frontend squash signals (Spec Section 1.4).
    Only one thread can squash per cycle."""

    dec_squash_valid: bool = False  # Decode-initiated squash valid
    dec_squash_next_pc: int = 0  # Corrected PC for Fetch redirect
    dec_squash_seqnum: int = 0  # SeqNum of squashing instruction
    dec_squash_tid: int = 0  # Thread being squashed


@dataclass
class DecodeBPUCorrectionReq:
    """Decode -> BAC internal Frontend BPU correction signals (Spec Section 1.5).
    Only one thread can squash per cycle."""

    dec_bpu_squash: bool = False  # Any decode-initiated squash
    dec_bpu_branch_mispredict: bool = False  # Branch mispredict specifically
    dec_bpu_branch_taken: bool = False  # Branch actually taken
    dec_bpu_tid: int = 0  # Thread ID of squashing instruction
    dec_bpu_bb_idx: int = 0  # Basic block index for BPU correction
    dec_bpu_next_pc: int = 0  # Corrected target PC for BAC redirect
    # Decode->BAC correction metadata (BPredUnit §3.6): branch PC, branch
    # type, call/uncond flags, inst size.  Drives the type=0/1 squash paths;
    # the former `type=2` placeholder squash is DELETED.
    dec_bpu_pc: int = 0  # Branch PC (pc= for the decode correction)
    dec_bpu_branch_type: int = 0  # BranchType enum (3 bits)
    dec_bpu_is_call: bool = False  # Is call instruction
    dec_bpu_is_uncond: bool = False  # Is unconditional branch
    dec_bpu_inst_size: int = 1  # 1=32-bit, 0=16-bit RVC


@dataclass
class DecodeRenamePopReq:
    """Rename -> Decode pop request for DR buffer."""

    tid: int = 0
    count: int = 0


@dataclass
class DecodeRenamePopResp:
    """Decode -> Rename pop response from DR buffer."""

    insts: list = field(default_factory=list)
    count: int = 0


# ---------------------------------------------------------------------------
# RISC-V immediate extraction helpers (Spec Section 3.3 branch target adder)
# ---------------------------------------------------------------------------


def _sign_extend(val, width):
    """Sign-extend val from width bits to Python int."""
    if val & (1 << (width - 1)):
        val -= 1 << width
    return val


def _extract_mem_size(machInst):
    """Extract memory access size (bytes) from RISC-V instruction encoding.

    For integer load/store ops (opcode 0x03/0x23), funct3 determines size:
      0/4=byte(1), 1/5=halfword(2), 2/6=word(4), 3=doubleword(8).
    Bit 2 of funct3 distinguishes signed/unsigned, not size.
    For compressed (RVC) load/store ops (bits[1:0] != 0b11), the size comes
    from the quadrant + COPCODE field (bits[15:13]):
      Q0/Q2 COPCODE 1 (C.FLD / C.FLDSP) -> 8,
      2 (C.LW / C.LWSP) -> 4, 3 (C.LD / C.LDSP) -> 8,
      4 (C.FLW / C.FLWSP) -> 4, 5 (C.FSD / C.FSDSP) -> 8,
      6 (C.SW / C.SWSP) -> 4, 7 (C.SD / C.SDSP) -> 8.
    Quadrant 0 with COPCODE 4 is the Zcb load/store space instead:
    bits[12:10] select C.LBU (0) -> 1, C.LHU/C.LH (1) -> 2,
    C.SB (2) -> 1, C.SH (3) -> 2 (pyisa decoder.isa: c_lbu carries
    mem_flags Byte, c_lhu/c_lh carry mem_flags HalfWord, and
    c_sb/c_sh write Mem_ub/Mem_uh respectively).
    cop=1 is C.FLD/C.FLDSP (float load, 8B, quadrants 0/2); cop=5 is
    C.FSD/C.FSDSP (float store, 8B) — NOT C.FLD/C.FLDSP.  This matches
    standard RVC and the generated pyisa mem_size semantics
    (pyisa/out/riscv/isa_header.py: C_fld/C_fldsp mem_size=8,
    C_fsd/C_fsdsp mem_size=8).
    For non-memory instructions, returns 0.
    """
    if (machInst & 0x3) != 0x3:
        # 16-bit compressed (RVC) instruction.
        quad = machInst & 0x3
        if quad in (0, 2):  # loads/stores only exist in quadrants 0 and 2
            cop = (machInst >> 13) & 0x7
            if cop == 4 and quad == 0:
                # Zcb (quadrant 0, funct3=100): the sub-opcode in
                # bits[12:10] (CFUNCT6LOW3 in pyisa decoder.isa)
                # selects the access size -- this encoding space is
                # NOT C.FLW (that is quadrant 2, cop=4):
                #   0 -> C.LBU (mem_flags Byte)      -> 1
                #   1 -> C.LHU / C.LH (HalfWord; bit 6 selects
                #        unsigned/signed)           -> 2
                #   2 -> C.SB (Mem_ub)               -> 1
                #   3 -> C.SH (Mem_uh)               -> 2
                #   4-7 -> not load/store ops        -> 0
                sub = (machInst >> 10) & 0x7
                if sub == 0:
                    return 1
                if sub == 1:
                    return 2
                if sub == 2:
                    return 1
                if sub == 3:
                    return 2
                return 0
            if cop in (2, 4, 6):  # C.LW/C.FLW/C.SW (+SP forms) -> word
                return 4
            if cop in (1, 3, 5, 7):  # C.FLD/C.LD/C.FSD/C.SD (+SP) -> dword
                return 8
        return 0
    opcode = machInst & 0x7F
    if opcode in (0x03, 0x23):  # LOAD, STORE
        funct3 = (machInst >> 12) & 0x7
        return 1 << (funct3 & 0x3)
    if opcode in (0x07, 0x27):  # FP LOAD, FP STORE
        funct3 = (machInst >> 12) & 0x7
        return 1 << (funct3 & 0x3)
    if opcode == 0x2F:  # AMO / LR / SC
        funct3 = (machInst >> 12) & 0x7
        return 1 << (funct3 & 0x3)
    if opcode == 0x0F and ((machInst >> 12) & 0x7) == 0x2:
        # CBO (cache maintenance) — MISC-MEM opcode 0x0F, funct3=2.
        # CBOs operate on a full 64-byte cache block (plan-set DECISION 2,
        # 2026-08-13).  Without this, _extract_mem_size returns 0 and the LSQ
        # §3.5 zero-size shortcut retires cbo.zero as a no-op.
        return 64
    # Hypervisor load/store (hlv/hsv): SYSTEM opcode 0x73, funct3=4
    # (plan-set 2026-08-13 Problem HYPERVISOR).  Without this the LSQ §3.5
    # zero-size shortcut completes the access as a no-op (hlv.w reads 0).
    # funct7 selects the element width: 0x30/0x31=byte, 0x32/0x33=half,
    # 0x34/0x35=word, 0x36/0x37=dword.
    if opcode == 0x73 and ((machInst >> 12) & 0x7) == 0x4:
        funct7 = (machInst >> 25) & 0x7F
        if funct7 in (0x30, 0x31):
            return 1
        if funct7 in (0x32, 0x33):
            return 2
        if funct7 in (0x34, 0x35):
            return 4
        if funct7 in (0x36, 0x37):
            return 8
    return 0


def _extract_cbo_type(machInst):
    """Extract the CBO operation type from a RISC-V instruction encoding.

    CBO (cache maintenance) ops share opcode 0x0F (MISC-MEM) with funct3=2;
    funct12 (bits [31:20]) selects the operation:
      funct12 0x0 = cbo.inval -> INVAL(1)
      funct12 0x1 = cbo.clean -> CLEAN(2)
      funct12 0x2 = cbo.flush -> FLUSH(3)
      funct12 0x4 = cbo.zero  -> ZERO(4)
    Returns 0 (NONE) for non-CBO instructions.  cbo_type numbering matches
    the CboType enum in o3/interfaces/lsq_dcache_ifc.py (plan-set DECISION 2,
    2026-08-13, renumbered from ADR 0018).
    """
    if (machInst & 0x3) != 0x3:
        return 0  # compressed (RVC) — no CBO encoding
    if (machInst & 0x7F) == 0x0F and ((machInst >> 12) & 0x7) == 0x2:
        funct12 = (machInst >> 20) & 0xFFF
        _cbo_map = {0: 1, 1: 2, 2: 3, 4: 4}  # INVAL/CLEAN/FLUSH/ZERO
        return _cbo_map.get(funct12, 0)
    return 0


def _extract_is_signed(machInst):
    """Determine if an integer load is sign-extended (lb/lh/lw/ld).

    For loads (opcode 0x03), funct3 bit 2 distinguishes signed vs unsigned:
      funct3 0,1,2,3 = signed (lb, lh, lw, ld)
      funct3 4,5,6   = unsigned (lbu, lhu, lwu)
    Compressed (RVC) integer loads (C.LW/C.LD/C.LWSP/C.LDSP) are all
    sign-extending; there are no unsigned compressed loads in the C
    extension.  Zcb adds the byte/halfword loads in quadrant 0,
    COPCODE 4: C.LBU and C.LHU are unsigned, C.LH is sign-extending.
    Returns False for non-load instructions.
    """
    if (machInst & 0x3) != 0x3:
        # 16-bit compressed (RVC) instruction.
        quad = machInst & 0x3
        if quad in (0, 2):
            cop = (machInst >> 13) & 0x7
            if cop == 4 and quad == 0:
                # Zcb loads: C.LBU (sub=0) and C.LHU (sub=1, bit 6 = 0)
                # are unsigned; C.LH (sub=1, bit 6 = 1, CFUNCT1BIT6 in
                # pyisa decoder.isa) is the sign-extending halfword load.
                sub = (machInst >> 10) & 0x7
                return sub == 1 and ((machInst >> 6) & 0x1) == 1
            return cop in (2, 3)  # C.LW / C.LD (+ SP forms), sign-extending
        return False
    opcode = machInst & 0x7F
    if opcode in (
        0x03,
        0x2F,
    ):  # LOAD, AMO/LR (W forms sign-extend; funct3 bit 2 = 0)
        funct3 = (machInst >> 12) & 0x7
        return (funct3 & 0x4) == 0
    # Hypervisor loads (hlv): SYSTEM opcode 0x73, funct3=4.  rs2 bit 0
    # distinguishes signed (hlv.b/hlv.h/hlv.w/hlv.d, rs2=0) from unsigned
    # (hlv.bu/hlv.hu/hlv.wu, rs2=1; hlvx.hu/hlvx.wu, rs2=3).
    if opcode == 0x73 and ((machInst >> 12) & 0x7) == 0x4:
        funct7 = (machInst >> 25) & 0x7F
        if funct7 in (0x30, 0x32, 0x34, 0x36):
            return ((machInst >> 20) & 0x1) == 0
    return False


def _extract_mem_flags(machInst):
    """Derive (is_load, is_store, is_atomic, is_store_conditional) from machInst.

    rv64ua: ALL AMO/LR/SC instructions share opcode 0x2f, distinguished by funct5:
      funct5=0x2 -> LR  (load with reservation)
      funct5=0x3 -> SC  (store conditional)
      else       -> AMO (atomic RMW: both load and store)
    """
    if (machInst & 0x3) != 0x3:
        return (False, False, False, False)  # compressed
    opcode = machInst & 0x7F
    if opcode != 0x2F:
        return (False, False, False, False)
    funct5 = (machInst >> 27) & 0x1F
    if funct5 == 0x2:  # LR
        return (True, False, False, False)
    if funct5 == 0x3:  # SC
        return (False, True, False, True)
    return (True, True, True, False)  # AMO


def _extract_force_virt(machInst):
    """Derive the FORCE_VIRT flag from a RISC-V instruction encoding.

    Hypervisor loads/stores (hlv/hsv, plan-set 2026-08-13 Problem
    HYPERVISOR): SYSTEM opcode 0x73, funct3=4, funct7 0x30-0x37 (decoder.isa
    `HyperLoad/HyperStore ... mem_flags=[ARCH_BITS & XlateFlags::FORCE_VIRT]`).
    The flag forces the access through the two-stage (GVA→GPA→SPA) walker in
    the TB regardless of hstatus.V.  hlvx (funct7 0x32/0x34, rs2=3) shares the
    flag (its extra HLVX X-requirement is untested by the suite).
    """
    if (machInst & 0x3) != 0x3:
        return False  # compressed
    opcode = machInst & 0x7F
    if opcode != 0x73:
        return False
    funct3 = (machInst >> 12) & 0x7
    if funct3 != 0x4:
        return False
    funct7 = (machInst >> 25) & 0x7F
    return 0x30 <= funct7 <= 0x37


def mnemonic_to_amo_op(mnemonic):
    """Derive the AMO operation from the mnemonic string.

    Substring-conflict safe: swap/add/xor checked before or (amoxor contains
    'or'), minu/maxu checked before min/max.

    TODO(RTL): for RTL conversion, derive amo_op from funct5 bits [31:27]
    instead of mnemonic strings (which are not synthesizable). The funct5
    mapping is: 0x0=amoadd, 0x1=amoswap, 0x4=amoxor, 0x8=amoor, 0xC=amoand,
    0x10=amomin, 0x14=amomax, 0x18=amominu, 0x1C=amomaxu.
    """
    if "swap" in mnemonic:
        return "swap"
    if "add" in mnemonic:
        return "add"
    if "xor" in mnemonic:
        return "xor"
    if "or" in mnemonic:
        return "or"
    if "and" in mnemonic:
        return "and"
    if "minu" in mnemonic:
        return "minu"
    if "min" in mnemonic and "minu" not in mnemonic:
        return "min"
    if "maxu" in mnemonic:
        return "maxu"
    if "max" in mnemonic and "maxu" not in mnemonic:
        return "max"
    return "add"


def _extract_jal_imm(machInst):
    """Extract JAL immediate from RISC-V 32-bit instruction encoding.

    imm[20|10:1|11|19:12] = inst[31|30:21|20|19:12]
    """
    imm20 = (machInst >> 31) & 1
    imm10_1 = (machInst >> 21) & 0x3FF
    imm11 = (machInst >> 20) & 1
    imm19_12 = (machInst >> 12) & 0xFF
    imm = (imm20 << 20) | (imm19_12 << 12) | (imm11 << 11) | (imm10_1 << 1)
    return _sign_extend(imm, 21)


def _extract_branch_imm(machInst):
    """Extract conditional branch immediate from RISC-V 32-bit encoding.

    imm[12|10:5|4:1|11] = inst[31|30:25|11:8|7]
    """
    imm12 = (machInst >> 31) & 1
    imm10_5 = (machInst >> 25) & 0x3F
    imm4_1 = (machInst >> 8) & 0xF
    imm11 = (machInst >> 7) & 1
    imm = (imm12 << 12) | (imm11 << 11) | (imm10_5 << 5) | (imm4_1 << 1)
    return _sign_extend(imm, 13)


def _extract_c_j_imm(machInst):
    """Extract C.J immediate from RISC-V compressed instruction encoding."""
    imm11 = (machInst >> 12) & 1
    imm4 = (machInst >> 11) & 1
    imm9_8 = (machInst >> 9) & 0x3
    imm10 = (machInst >> 8) & 1
    imm6 = (machInst >> 7) & 1
    imm7 = (machInst >> 6) & 1
    imm3_1 = (machInst >> 3) & 0x7
    imm5 = (machInst >> 2) & 1
    imm = (
        (imm11 << 11)
        | (imm4 << 4)
        | (imm9_8 << 8)
        | (imm10 << 10)
        | (imm6 << 6)
        | (imm7 << 7)
        | (imm3_1 << 1)
        | (imm5 << 5)
    )
    return _sign_extend(imm, 12)


def _extract_c_bnez_imm(machInst):
    """Extract C.BEQZ/C.BNEZ immediate from compressed encoding."""
    imm8 = (machInst >> 12) & 1
    imm4_3 = (machInst >> 10) & 0x3
    imm7_6 = (machInst >> 5) & 0x3
    imm2_1 = (machInst >> 3) & 0x3
    imm5 = (machInst >> 2) & 1
    imm = (
        (imm8 << 8)
        | (imm7_6 << 6)
        | (imm5 << 5)
        | (imm4_3 << 3)
        | (imm2_1 << 1)
    )
    return _sign_extend(imm, 9)


# ---------------------------------------------------------------------------
# DecodeCL
# ---------------------------------------------------------------------------


class DecodeCL(Component):
    """Decode stage — decodes fetched instructions for rename.

    Spec reference: Decode Block Spec Sections 1-7.

    State invariants:
      - _reg_* is only written by @update_ff (registered state)
      - _next_* is written by methods (next-state wires)
      - Squashing is a one-cycle transient: set in cycle N, cleared in N+1
      - Preload buffer and decode-to-rename buffer use inline StorageManager
        linked-list pattern (same as FetchCL fetchQueue)

    Interface contract:
      - CalleeIfcCL: fetch_from (receives FetchToDecodeReq),
                     backward_ctrl (receives BackwardCtrlBus)
      - CallerIfcCL: decode_to_rename (sends DecodeToRenameReq),
                     decode_squash_to_fetch (internal Frontend squash),
                     decode_bpu_correction (internal Frontend BPU correction)
    """

    def construct(
        s,
        cfg_decode_width=P.MaxWidth,
        cfg_max_threads=P.MaxThreads,
        cfg_preload_buf_size=16,
        cfg_decode_rename_buf_size=16,
        cfg_rename_width=P.MaxWidth,  # Spec Section 7: rename pipeline width
        cfg_total_preload_slots=None,
        cfg_total_dr_slots=None,
        # RV64E WS-1 (ruling (a)): integer architectural register count,
        # derived by O3CoreCL from the single top-level source
        # (params.NumArchIntRegs).  32 = RV64I/G (check inert: no 5-bit
        # field can name a register >= 32); 16 = RV64E legality.
        cfg_num_arch_int_regs=P.NumArchIntRegs,
    ):
        s._cfg_num_arch_int_regs = cfg_num_arch_int_regs
        s._cfg_decode_width = cfg_decode_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_preload_buf_size = cfg_preload_buf_size
        s._cfg_decode_rename_buf_size = cfg_decode_rename_buf_size
        s._cfg_rename_width = cfg_rename_width
        # R_FV02: range bounds must be cfg_ variables, not P.* class constants.
        s._cfg_max_src_regs = P.MaxSrcRegs
        s._cfg_max_dest_regs = P.MaxDestRegs

        # Compute total slot counts (dedicated cfg_ params for checker compliance)
        if cfg_total_preload_slots is None:
            cfg_total_preload_slots = (
                cfg_preload_buf_size * cfg_max_threads + 1
            )
        if cfg_total_dr_slots is None:
            cfg_total_dr_slots = (
                cfg_decode_rename_buf_size * cfg_max_threads + 1
            )
        s._cfg_total_preload_slots = cfg_total_preload_slots
        s._cfg_total_dr_slots = cfg_total_dr_slots

        # cl_check: const_func
        def _make_pb_free_next_list():
            """Create free list for preload buffer: [0, 2, 3, ..., n-2, 0] of length n."""
            n = s._cfg_total_preload_slots
            result = [0] * n
            for i in range(1, s._cfg_total_preload_slots - 1):
                result[i] = i + 1
            return result

        # cl_check: const_func
        def _make_dr_free_next_list():
            """Create free list for DR buffer: [0, 2, 3, ..., n-2, 0] of length n."""
            n = s._cfg_total_dr_slots
            result = [0] * n
            for i in range(1, s._cfg_total_dr_slots - 1):
                result[i] = i + 1
            return result

        s._make_pb_free_next_list = _make_pb_free_next_list
        s._make_dr_free_next_list = _make_dr_free_next_list

        # pyisa decoder instance (Spec Section 6)
        _decoder = RiscvDecoder()

        # ===================================================================
        # Per-thread registered state (Spec Section 2.3, 2.4)
        # _reg_* is only written by @update_ff
        # ===================================================================

        s._state_reg_decode_status = [1] * s._cfg_max_threads
        s._state_reg_stalls_rename = [False] * s._cfg_max_threads
        s._state_reg_rr_ptr = 0
        s._state_reg_wrote_to_time_buffer = False
        s._state_reg_tid_sel = 0
        s._state_reg_tid_sel_valid = False

        # -----------------------------------------------------------------
        # ADR-0052 D16 step 2 (#101): per-thread fetch-target stream-
        # continuity record. `a` = the last instruction Decode actually
        # sent on; the next instruction `b` must sit at
        # expected_next(a) = a.pred_pc if a.pred_taken else a.pc + a.size.
        # up_dispatch Phase 1 seeds _next_cont_* from _state_reg_cont_*,
        # the batch walk mutates them, @update_ff commits them. Any
        # squash/redirect this cycle invalidates the record so a stale `a`
        # can never fire a second correction.
        # -----------------------------------------------------------------
        s._state_reg_cont_pc = [0] * s._cfg_max_threads
        s._state_reg_cont_size = [0] * s._cfg_max_threads
        s._state_reg_cont_pred_taken = [False] * s._cfg_max_threads
        s._state_reg_cont_pred_pc = [0] * s._cfg_max_threads
        s._state_reg_cont_valid = [False] * s._cfg_max_threads

        # Per-thread next-state wires (written by methods, committed by @update_ff)
        s._next_decode_status = [1] * s._cfg_max_threads
        s._next_stalls_rename = [False] * s._cfg_max_threads
        s._next_rr_ptr = 0
        s._next_wrote_to_time_buffer = False
        s._next_tid_sel = 0
        s._cfg_trace_enabled = False
        s._next_tid_sel_valid = False
        s._next_cont_pc = [0] * s._cfg_max_threads
        s._next_cont_size = [0] * s._cfg_max_threads
        s._next_cont_pred_taken = [False] * s._cfg_max_threads
        s._next_cont_pred_pc = [0] * s._cfg_max_threads
        s._next_cont_valid = [False] * s._cfg_max_threads

        # ADR-0052 D16 step 2: want-0 counter for stream-discontinuity
        # squashes (owner: decode_cl). @update_once increments
        # _pending_perf_continuity_squashes; @update_ff commits it with
        # `state += pending; pending = 0` — the same shape fetch's
        # `_pending_perf_resteer_to_bac` uses.
        s._state_perf_continuity_squashes = 0
        s._pending_perf_continuity_squashes = 0

        # Status name lookup — avoids PyMTL3 AST analysis error on .name
        # when status values are plain ints (IntEnum values).
        _status_name = {0: "Running", 1: "Idle", 2: "Squashing"}

        # ===================================================================
        # Preload Buffer — inline StorageManager (Spec Section 2.1)
        # Shared pool with per-thread linked lists (FetchCL fetchQueue pattern)
        # ===================================================================

        total_preload = s._cfg_total_preload_slots - 1
        s._state_pb_data = [
            None
        ] * s._cfg_total_preload_slots  # Index 0 = INVALID
        s._state_pb_next = [0] * s._cfg_total_preload_slots
        s._state_pb_valid = [False] * s._cfg_total_preload_slots
        s._state_pb_head = [0] * s._cfg_max_threads
        s._state_pb_tail = [0] * s._cfg_max_threads
        s._state_pb_count = [0] * s._cfg_max_threads
        s._state_pb_free_head = 1
        s._state_pb_free_next = _make_pb_free_next_list()
        s._state_pb_free_tail = s._cfg_total_preload_slots - 1

        # ===================================================================
        # Decode-to-Rename Buffer — inline StorageManager (Spec Section 2.2)
        # ===================================================================

        total_dr = s._cfg_total_dr_slots - 1
        s._state_dr_data = [None] * s._cfg_total_dr_slots
        s._state_dr_next = [0] * s._cfg_total_dr_slots
        s._state_dr_valid = [False] * s._cfg_total_dr_slots
        s._state_dr_head = [0] * s._cfg_max_threads
        s._state_dr_tail = [0] * s._cfg_max_threads
        s._state_dr_count = [0] * s._cfg_max_threads
        s._state_dr_free_head = 1
        s._state_dr_free_next = _make_dr_free_next_list()
        s._state_dr_free_tail = s._cfg_total_dr_slots - 1

        # ===================================================================
        # Pending buffer wires — written by CalleeIfcCL methods,
        # consumed by @update_once
        # ===================================================================

        s._pending_fetch_req = None
        s._pending_fetch_req_valid = False
        s._pending_bc = None
        s._pending_bc_valid = False
        s._pending_reset_stage = False

        # ===================================================================
        # Pending Preload Buffer (PB) operation buffers
        # Written by @update_once, consumed by @update_ff
        # ===================================================================

        # Pending PB push operations (flat buffer, max decode_width pushes per cycle)
        s._pending_pb_push_buf_tid = [0] * s._cfg_decode_width
        s._pending_pb_push_buf_inst = [None] * s._cfg_decode_width
        s._pending_pb_push_buf_valid = [False] * s._cfg_decode_width
        # Pending PB pop operations (multiple pops per cycle tracked by count)
        s._pending_pb_pop_count = [0] * s._cfg_max_threads
        s._pending_pb_pop_valid = [False] * s._cfg_max_threads
        # Pending PB flush operations
        s._pending_pb_flush_tid = [0] * s._cfg_max_threads
        s._pending_pb_flush_valid = [False] * s._cfg_max_threads

        # ===================================================================
        # Pending Decode-to-Rename (DR) buffer operation buffers
        # Written by @update_once or CalleeIfcCL, consumed by @update_ff
        # ===================================================================

        # Pending DR push operations (flat buffer, max decode_width pushes per cycle)
        s._pending_dr_push_buf_tid = [0] * s._cfg_decode_width
        s._pending_dr_push_buf_inst = [None] * s._cfg_decode_width
        s._pending_dr_push_buf_valid = [False] * s._cfg_decode_width
        # Pending DR pop operations (from _dr_pop_method CalleeIfcCL)
        s._pending_dr_pop_tid = [0] * s._cfg_max_threads
        s._pending_dr_pop_count = [0] * s._cfg_max_threads
        s._pending_dr_pop_valid = [False] * s._cfg_max_threads
        # Pending DR drain count (written by up_decode @update_once to drain
        # entries already sent to Rename; consumed/cleared by @update_ff
        # alongside _pending_dr_pop_count). Kept separate so
        # _pending_dr_pop_* are only written by the CalleeIfcCL
        # _dr_pop_method (R_VAR). Uses pending_ prefix so clear writes in
        # @update_ff are recognized as buffer consumption, not state mutation.
        s._pending_dr_drain_count = [0] * s._cfg_max_threads
        # Pending DR flush operations
        s._pending_dr_flush_tid = [0] * s._cfg_max_threads
        s._pending_dr_flush_valid = [False] * s._cfg_max_threads

        # ===================================================================
        # CallerIfcCL request buffers — written by @update_once,
        # dispatched with rdy() checks
        # ===================================================================

        s._next_caller_decode_to_rename_req = None
        s._next_caller_decode_to_rename_valid = False
        s._next_caller_decode_squash_to_fetch_req = None
        s._next_caller_decode_squash_to_fetch_valid = False
        s._next_caller_decode_bpu_correction_req = None
        s._next_caller_decode_bpu_correction_valid = False

        # Decode → Fetch drain selection buffer (Spec Change 7: pull model)
        s._next_caller_decode_drain_sel_req = None
        s._next_caller_decode_drain_sel_valid = False
        # Fetch's get_fd_tid_not_empty CalleeIfcCL (wired by frontend_cl.py).
        # None in standalone tests; set to a CalleeIfcCL in the integrated frontend.
        s._cfg_fetch_tid_not_empty = None

        # BAC's get_last_valid_bb_idx CalleeIfcCL (wired by frontend_cl.py).
        # None in standalone tests; set to a CalleeIfcCL in the integrated
        # frontend.  UNREAD on v2: it fed only the decode-time BTB-miss
        # placeholder's dr-entry bb_idx patch, which is DELETED (Case-3 is
        # deferred to resolve; `bac_v2_cl.py` "P3b placeholder deleted").
        # FrontendV2 leaves the hook unwired (`frontend_cl.py:218`).
        s._cfg_bac_get_last_valid_bb_idx = None

        # Pre-allocated request objects (avoid R32 violations)
        # Note: _pre_dr_pop_resp is a local (not s.) to avoid R19 in CalleeIfcCL methods
        s._pre_squash_req = DecodeSquashToFetchReq()
        s._pre_bpu_req = DecodeBPUCorrectionReq()
        s._pre_decode_to_rename_req = DecodeToRenameReq(
            dr_valid=[False] * cfg_decode_rename_buf_size,
            dr_insts=[None] * cfg_decode_rename_buf_size,
            dr_size=0,
        )
        s._pre_fetch_to_decode_req = FetchToDecodeReq(
            fd_tid_sel=0,
            fd_tid_sel_valid=False,
        )
        _pre_dr_pop_resp = DecodeRenamePopResp(insts=[], count=0)

        # ===================================================================
        # Decoder wrapper interface (for R26 compliance)
        # ===================================================================
        _decode_inst_fn = _decoder.decode_inst
        s._decode_inst = CalleeIfcCL(method=_decode_inst_fn, rdy=lambda: True)

        # ===================================================================
        # Helper functions for dataclass construction (R32 compliance)
        # ===================================================================

        def _make_squash_req():
            return DecodeSquashToFetchReq()

        def _make_bpu_req():
            return DecodeBPUCorrectionReq()

        def _make_decode_to_rename_req(dr_valid, dr_insts, dr_size):
            return DecodeToRenameReq(
                dr_valid=dr_valid, dr_insts=dr_insts, dr_size=dr_size
            )

        def _make_fetch_to_decode_req(fd_tid_sel, fd_tid_sel_valid):
            return FetchToDecodeReq(
                fd_tid_sel=fd_tid_sel, fd_tid_sel_valid=fd_tid_sel_valid
            )

        def _make_dr_pop_resp(insts, count):
            return DecodeRenamePopResp(insts=insts, count=count)

        # ===================================================================
        # CalleeIfcCL — incoming interfaces
        # ===================================================================

        # Fetch -> Decode (Spec Section 1.1)
        def _fetch_from_method(req):
            """Receive FetchToDecodeReq from Fetch. Buffer into pending wire.

            Spec reference: Decode Block Spec Section 1.1.
            """
            if req is None:
                return
            s._pending_fetch_req = req
            s._pending_fetch_req_valid = True

        s.fetch_from = CalleeIfcCL(
            method=_fetch_from_method,
            rdy=lambda: s._pending_fetch_req is None
            and not s._pending_fetch_req_valid,
        )

        # Backward control bus (Spec Section 1.6)
        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus from backward bus. Buffer into pending wire.

            Spec reference: Decode Block Spec Section 1.6.
            """
            if req is None:
                return
            s._pending_bc = req
            s._pending_bc_valid = True

        s.backward_ctrl = CalleeIfcCL(
            method=_backward_ctrl_method,
            rdy=lambda: s._pending_bc is None and not s._pending_bc_valid,
        )

        # ===================================================================
        # CallerIfcCL — outgoing interfaces
        # ===================================================================

        # Decode -> Rename (Spec Section 1.2)
        s.decode_to_rename = CallerIfcCL(Type=DecodeToRenameReq)

        # Decode -> Fetch: internal Frontend squash (Spec Section 1.4)
        s.decode_squash_to_fetch = CallerIfcCL(Type=DecodeSquashToFetchReq)

        # Decode -> BAC: internal Frontend BPU correction (Spec Section 1.5)
        s.decode_bpu_correction = CallerIfcCL(Type=DecodeBPUCorrectionReq)

        # Decode -> Fetch: drain thread selection (Spec Change 7: pull model)
        s.decode_drain_sel = CallerIfcCL(Type=FetchToDecodeReq)

        # ===================================================================
        # CalleeIfcCL — DR buffer pop interface for Rename
        # ===================================================================

        def _dr_pop_method(req):
            """Rename pops instructions from the DR buffer for a specific thread."""
            tid = req.tid
            count = min(req.count, s._cfg_rename_width, s._state_dr_count[tid])
            max_pop = min(count, s._cfg_rename_width, s._state_dr_count[tid])
            insts = [None] * max_pop
            idx = 0
            for _ in range(s._cfg_rename_width):
                if idx >= max_pop:
                    break
                inst = _dr_pop_head(tid)
                if inst is not None:
                    insts[idx] = inst
                    idx += 1
            # Trim to actual number of insts popped
            actual_insts = insts[:idx] if idx < len(insts) else insts
            _pre_dr_pop_resp.insts = actual_insts
            _pre_dr_pop_resp.count = idx
            return _pre_dr_pop_resp

        s.dr_pop = CalleeIfcCL(
            method=_dr_pop_method,
            rdy=lambda s=s: not any(
                s._pending_dr_pop_valid[tid]
                or s._pending_dr_pop_count[tid] > 0
                for tid in range(s._cfg_max_threads)
            ),
            Type=DecodeRenamePopResp,
        )

        # ===================================================================
        # Preload Buffer StorageManager methods (Spec Section 2.1)
        # Same inline linked-list pattern as FetchCL._fq_*
        # ===================================================================

        def _pb_alloc_index():
            """Allocate a free index from the free list. Returns 0 if full."""
            if s._state_pb_free_head == 0:
                return 0
            idx = s._state_pb_free_head
            s._state_pb_free_head = s._state_pb_free_next[idx]
            s._state_pb_free_next[idx] = 0
            if s._state_pb_free_head == 0:
                s._state_pb_free_tail = 0
            return idx

        def _pb_free_index(idx):
            """Return an index to the free list."""
            if s._state_pb_free_tail == 0:
                s._state_pb_free_head = idx
            else:
                s._state_pb_free_next[s._state_pb_free_tail] = idx
            s._state_pb_free_tail = idx
            s._state_pb_free_next[idx] = 0

        def _pb_push_tail(tid, inst):
            """Push an instruction to the preload buffer (buffered via pending_*).

            Buffers push operation to _pending_pb_push_buf_*.
            State mutation deferred to @update_ff (up_decode).
            Multiple calls within one @update_once cycle all take effect.
            Returns True if capacity available.
            """
            # Effective capacity = committed + pending pushes for this thread
            pending_pushes_for_tid = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                ):
                    pending_pushes_for_tid += 1
            if (
                s._state_pb_count[tid] + pending_pushes_for_tid
                >= s._cfg_preload_buf_size
            ):
                return False
            # Find free slot in pending push buffer
            for i in range(cfg_decode_width):
                if not s._pending_pb_push_buf_valid[i]:
                    s._pending_pb_push_buf_tid[i] = tid
                    s._pending_pb_push_buf_inst[i] = inst
                    s._pending_pb_push_buf_valid[i] = True
                    return True
            return False

        def _pb_pop_head(tid):
            """Buffer a pop operation and return the Nth item (Layer 4).

            Uses pending pop count to track position. Checks both committed
            state AND pending pushes (same-cycle push-then-pop visibility).
            State mutation deferred to @update_ff (up_decode).
            """
            pending_pops = s._pending_pb_pop_count[tid]
            committed_count = s._state_pb_count[tid]
            # Count pending pushes for this thread
            pending_pushes = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                ):
                    pending_pushes += 1
            effective_count = committed_count + pending_pushes

            import os as _os_pop

            if _os_pop.environ.get("BGE_DEBUG") and pending_pops == 0:
                _head_pc = 0
                if committed_count > 0 and s._state_pb_head[tid] != 0:
                    _h = s._state_pb_data[s._state_pb_head[tid]]
                    if _h is not None:
                        _head_pc = getattr(_h, "fd_inst_pc", 0)
                print(
                    f"[PB_POP_HEAD] tid={tid} committed={committed_count} "
                    f"pending_pushes={pending_pushes} "
                    f"head_pc=0x{_head_pc:x}",
                    flush=True,
                )

            if effective_count <= pending_pops:
                return None

            if pending_pops < committed_count:
                # Item is in committed linked list
                idx = s._state_pb_head[tid]
                for _ in range(s._cfg_preload_buf_size):
                    if _ >= pending_pops:
                        break
                    idx = s._state_pb_next[idx]
                s._pending_pb_pop_count[tid] = pending_pops + 1
                s._pending_pb_pop_valid[tid] = True
                return s._state_pb_data[idx]
            else:
                # Item is from pending pushes this cycle
                pending_idx = pending_pops - committed_count
                idx = 0
                for i in range(cfg_decode_width):
                    if (
                        s._pending_pb_push_buf_valid[i]
                        and s._pending_pb_push_buf_tid[i] == tid
                    ):
                        if idx == pending_idx:
                            s._pending_pb_pop_count[tid] = pending_pops + 1
                            s._pending_pb_pop_valid[tid] = True
                            return s._pending_pb_push_buf_inst[i]
                        idx += 1

        def _pb_flush_all(tid):
            """Buffer a PB flush operation (Layer 4 — writes to pending_*).

            State mutation deferred to @update_ff (up_decode).
            """
            import os as _os_flush

            if _os_flush.environ.get("BGE_DEBUG"):
                _committed = s._state_pb_count[tid]
                _pending_p = sum(
                    1
                    for i in range(cfg_decode_width)
                    if s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                )
                print(
                    f"[PB_FLUSH] tid={tid} committed={_committed} "
                    f"pending_pushes={_pending_p}",
                    flush=True,
                )
            s._pending_pb_flush_tid[tid] = tid
            s._pending_pb_flush_valid[tid] = True

        def _pb_not_empty(tid):
            # Include pending pushes
            for i in range(cfg_decode_width):
                if (
                    s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                ):
                    return True
            return s._state_pb_count[tid] > 0

        def _pb_not_full(tid):
            # Include pending pushes
            pending_pushes_for_tid = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                ):
                    pending_pushes_for_tid += 1
            return (
                s._state_pb_count[tid] + pending_pushes_for_tid
                < s._cfg_preload_buf_size
            )

        def _pb_size(tid):
            pending_pushes_for_tid = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_pb_push_buf_valid[i]
                    and s._pending_pb_push_buf_tid[i] == tid
                ):
                    pending_pushes_for_tid += 1
            return s._state_pb_count[tid] + pending_pushes_for_tid

        # ===================================================================
        # Decode-to-Rename Buffer StorageManager methods (Spec Section 2.2)
        # ===================================================================

        def _dr_alloc_index():
            """Allocate a free index from the free list. Returns 0 if full."""
            if s._state_dr_free_head == 0:
                return 0
            idx = s._state_dr_free_head
            s._state_dr_free_head = s._state_dr_free_next[idx]
            s._state_dr_free_next[idx] = 0
            if s._state_dr_free_head == 0:
                s._state_dr_free_tail = 0
            return idx

        def _dr_free_index(idx):
            """Return an index to the free list."""
            if s._state_dr_free_tail == 0:
                s._state_dr_free_head = idx
            else:
                s._state_dr_free_next[s._state_dr_free_tail] = idx
            s._state_dr_free_tail = idx
            s._state_dr_free_next[idx] = 0

        def _dr_push_tail(tid, inst):
            """Push a decoded instruction to DR buffer (buffered via pending_*).

            Buffers push operation to _pending_dr_push_buf_*.
            State mutation deferred to @update_ff (up_decode).
            Multiple calls within one @update_once cycle all take effect.
            Returns True if capacity available.
            """
            pending_pushes_for_tid = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_dr_push_buf_valid[i]
                    and s._pending_dr_push_buf_tid[i] == tid
                ):
                    pending_pushes_for_tid += 1
            if (
                s._state_dr_count[tid] + pending_pushes_for_tid
                >= s._cfg_decode_rename_buf_size
            ):
                return False
            for i in range(cfg_decode_width):
                if not s._pending_dr_push_buf_valid[i]:
                    s._pending_dr_push_buf_tid[i] = tid
                    s._pending_dr_push_buf_inst[i] = inst
                    s._pending_dr_push_buf_valid[i] = True
                    return True
            return False

        def _dr_pop_head(tid):
            """Buffer a DR pop operation and return the Nth item (Layer 1/4).

            Uses pending pop count for same-cycle multi-pop visibility.
            Checks both committed state and pending pushes.
            State mutation deferred to @update_ff (up_decode).
            """
            pending_pops = s._pending_dr_pop_count[tid]
            committed_count = s._state_dr_count[tid]
            pending_pushes = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_dr_push_buf_valid[i]
                    and s._pending_dr_push_buf_tid[i] == tid
                ):
                    pending_pushes += 1
            effective_count = committed_count + pending_pushes

            if effective_count <= pending_pops:
                return None

            if pending_pops < committed_count:
                idx = s._state_dr_head[tid]
                for _ in range(s._cfg_decode_rename_buf_size):
                    if _ >= pending_pops:
                        break
                    idx = s._state_dr_next[idx]
                s._pending_dr_pop_count[tid] = pending_pops + 1
                s._pending_dr_pop_valid[tid] = True
                return s._state_dr_data[idx]
            else:
                pending_idx = pending_pops - committed_count
                idx = 0
                for i in range(cfg_decode_width):
                    if (
                        s._pending_dr_push_buf_valid[i]
                        and s._pending_dr_push_buf_tid[i] == tid
                    ):
                        if idx == pending_idx:
                            s._pending_dr_pop_count[tid] = pending_pops + 1
                            s._pending_dr_pop_valid[tid] = True
                            return s._pending_dr_push_buf_inst[i]
                        idx += 1

        def _dr_flush_all(tid):
            """Buffer a DR flush operation (Layer 4 — writes to pending_*).

            State mutation deferred to @update_ff (up_decode).
            """
            s._pending_dr_flush_tid[tid] = tid
            s._pending_dr_flush_valid[tid] = True

        def _dr_not_empty(tid):
            for i in range(cfg_decode_width):
                if (
                    s._pending_dr_push_buf_valid[i]
                    and s._pending_dr_push_buf_tid[i] == tid
                ):
                    return True
            return s._state_dr_count[tid] > 0

        def _dr_not_full(tid):
            pending_pushes_for_tid = 0
            for i in range(cfg_decode_width):
                if (
                    s._pending_dr_push_buf_valid[i]
                    and s._pending_dr_push_buf_tid[i] == tid
                ):
                    pending_pushes_for_tid += 1
            return (
                s._state_dr_count[tid] + pending_pushes_for_tid
                < s._cfg_decode_rename_buf_size
            )

        def _dr_get_count(tid):
            return s._state_dr_count[tid]

        # ===================================================================
        # Helper: convert DynInstFetchDecode → DynInstDecodeRename
        # (Spec Section 1.3: forward (F) fields, populate (D) fields)
        # ===================================================================

        def _convert_to_decode_rename(inst):
            """Convert DynInstFetchDecode to DynInstDecodeRename.

            Spec reference: Decode Block Spec Section 1.3.
            Copies all fields, changing prefix fd_inst_* → dr_inst_*.
            """
            return DynInstDecodeRename(
                dr_inst_seqnum=inst.fd_inst_seqnum,
                dr_inst_tid=inst.fd_inst_tid,
                dr_inst_pc=inst.fd_inst_pc,
                # I6 (plan-set 2026-09-22, Fix 3): `None`-preserving.  An
                # absent index must not become a legal `0` row.
                dr_inst_bb_idx=getattr(inst, "fd_inst_bb_idx", None),
                dr_inst_pred_pc=inst.fd_inst_pred_pc,
                dr_inst_is_macroop=inst.fd_inst_is_macroop,
                dr_inst_static_opcode=inst.fd_inst_static_opcode,
                dr_inst_op_class=inst.fd_inst_op_class,
                dr_inst_num_srcs=inst.fd_inst_num_srcs,
                dr_inst_num_dests=inst.fd_inst_num_dests,
                dr_inst_flat_dest_reg=list(inst.fd_inst_flat_dest_reg),
                dr_inst_flat_src_reg=list(inst.fd_inst_flat_src_reg),
                dr_inst_is_nop=inst.fd_inst_is_nop,
                dr_inst_serialize_after=inst.fd_inst_serialize_after,
                dr_inst_can_issue=inst.fd_inst_can_issue,
                dr_inst_pred_taken=inst.fd_inst_pred_taken,
                dr_inst_is_branch=inst.fd_inst_is_branch,
                dr_inst_is_call=inst.fd_inst_is_call,
                dr_inst_is_return=inst.fd_inst_is_return,
                dr_inst_is_uncond=inst.fd_inst_is_uncond,
                dr_inst_branch_type=inst.fd_inst_branch_type,
                dr_inst_fault=inst.fd_inst_fault,
                dr_inst_fault_addr=inst.fd_inst_fault_addr,
                dr_inst_fault_addr2=inst.fd_inst_fault_addr2,
                dr_inst_fault_inst=inst.fd_inst_fault_inst,
                dr_inst_fetch_tick=inst.fd_inst_fetch_tick,
                dr_inst_size=inst.fd_inst_size,
                # rv64ua: memory classification (F)-fields carried from Decode.
                dr_inst_is_load=inst.fd_inst_is_load,
                dr_inst_is_store=inst.fd_inst_is_store,
                dr_inst_is_atomic=inst.fd_inst_is_atomic,
                dr_inst_is_store_conditional=(
                    inst.fd_inst_is_store_conditional
                ),
                # Hypervisor (plan-set 2026-08-13): FORCE_VIRT for hlv/hsv.
                dr_inst_force_virt=inst.fd_inst_force_virt,
            )

        # ===================================================================
        # Helper: populate (D) fields using pyisa decoder
        # (Spec Section 3.2, Section 6)
        # ===================================================================

        def _populate_d_fields(inst, machInst):
            """Populate (D) fields of DynInstFetchDecode from machInst.

            Spec reference: Decode Block Spec Section 3.2, Section 6.
            Uses pyisa per-field decode functions for opClass, register counts,
            destination register indices, and branch flags. The full decoder is
            eliminated; branch flags use decode_branch_flag() which returns all
            7 booleans in one decode-tree traversal without creating an instruction
            object. The full decoder is only needed lazily in _compute_branch_target
            for the branch_target(pc) method.

            In hardware, each per-field decoder shares the decode tree and
            extracts only the specific bits needed, reducing area vs. a full
            instruction object instantiation.
            fd_inst_static_opcode carries the raw machine instruction
            encoding from Fetch; Decode preserves it and stores the
            opClass separately in fd_inst_op_class.

            Returns:
                BranchFlags namedtuple with all 7 branch flags, or None if machInst is 0.
            """
            if machInst == 0:
                # No valid encoding — leave (D) fields at defaults
                return None

            # Per-field: opClass (Spec Section 1.3 dr_inst_op_class)
            op_class_str = decode_opClass(machInst)
            op_class_int = _OPCLASS_MAP.get(op_class_str, 0)

            # --- static_opcode: store decoded opcode integer ---
            inst.fd_inst_static_opcode = machInst
            inst.fd_inst_op_class = op_class_int

            # rv64ua: derive memory classification flags (F)-fields from the
            # machInst (opcode 0x2f AMO/LR/SC region).
            (
                inst.fd_inst_is_load,
                inst.fd_inst_is_store,
                inst.fd_inst_is_atomic,
                inst.fd_inst_is_store_conditional,
            ) = _extract_mem_flags(machInst)

            # Hypervisor (plan-set 2026-08-13 Problem HYPERVISOR): FORCE_VIRT
            # attr for hlv/hsv (SYSTEM opcode 0x73, funct3=4, funct7 0x30-0x37).
            # Carried per-instruction through Rename/Dispatch to the LQ/SQ
            # entry and into the DTLB request so the TB two-stage walker knows
            # to translate this access with vsatp+hgatp.
            inst.fd_inst_force_virt = _extract_force_virt(machInst)

            # Per-field: register counts (Spec Section 1.3)
            inst.fd_inst_num_srcs = decode_numSrcRegs(machInst)
            inst.fd_inst_num_dests = decode_numDestRegs(machInst)

            # Per-field: destination register indices (Spec Section 1.3).
            # D1 (plan-set 2026-08-10, fp-ldst + fp-fcmp shared): each
            # element is (index, reg_class) derived by the pyisa parser from
            # the per-operand destRegSpecs — NOT from the opClass prefix.
            # This restores the architectural register namespace per operand
            # (O3_Execution_Spec §4.1): FloatMemReadOp dest is FLOAT but its
            # base src is INT; FloatCmpOp/FloatCvtOp(F→I) dests are INT even
            # though the opClass string starts with "Float".
            dest_idx_list = decode_destRegIdx(machInst)
            # Pre-allocate to MaxDestRegs with sentinel (R24 compliance)
            dest_regs = [RegId()] * P.MaxDestRegs
            for i in range(2):  # MaxDestRegs
                if i >= len(dest_idx_list):
                    break
                reg_idx, reg_class = dest_idx_list[i]
                dest_regs[i] = RegId(reg_class=reg_class, index=reg_idx)
            inst.fd_inst_flat_dest_reg = dest_regs[: P.MaxDestRegs]

            # RISC-V: x0 is hardwired to zero. Writes to x0 are discarded.
            # Do not rename x0 — keep it pointing to its initial phys reg
            # (always ready), so x0-reading instructions never stall.
            if (
                inst.fd_inst_num_dests > 0
                and dest_regs[0].reg_class == 0
                and dest_regs[0].index == 0
            ):
                inst.fd_inst_num_dests = 0

            # Per-field: source register indices (Spec Section 1.3).  D1: each
            # element is (index, reg_class) from the per-operand srcRegSpecs
            # (see dest comment above) — FloatMemReadOp/WriteOp base src[0] is
            # INT, FloatCvtOp(I→F) src is INT, FloatMemWriteOp data src FLOAT.
            src_idx_list = decode_srcRegIdx(machInst)
            src_regs = [RegId()] * P.MaxSrcRegs
            # R_FV02: range bound must be a cfg_ variable, not P.* constant.
            for i in range(s._cfg_max_src_regs):
                if i >= len(src_idx_list):
                    break
                reg_idx, reg_class = src_idx_list[i]
                src_regs[i] = RegId(reg_class=reg_class, index=reg_idx)
            inst.fd_inst_flat_src_reg = src_regs[: P.MaxSrcRegs]

            # =================================================================
            # D9 (2026-08-10): implicit fflags source + dest injection.
            # Flag-raising FPU opClasses (FloatAdd/Cmp/Cvt/Div/Mult/MultAcc/Sqrt
            # — NOT FloatMisc=fsgnj/fmv/fclass) and fcsr-family CSR ops
            # (csr_num ∈ {0x001, 0x002, 0x003}) get:
            #   - implicit source (FFLAGS,0) appended AFTER the ISA sources
            #   - implicit dest (FFLAGS,0) as dest[1]
            # No decoder.isa regen is needed for the injection (the mechanism
            # rides the decode-side operand lists). Rename/free-list/ROB/
            # checkpoint handle the new class via their per-class config lists.
            # =================================================================
            _fflags_reg = RegId(reg_class=REG_CLASS_FFLAGS, index=0)
            _fflags_needed = False
            if op_class_str in P.FFlagsRaisingOpClasses:
                _fflags_needed = True
            else:
                _opcode_csr = machInst & 0x7F
                _funct3_csr = (machInst >> 12) & 0x7
                # RISC-V SYSTEM opcode 0x73, funct3 = CSRRW/CSRRS/CSRRC/
                # CSRRWI/CSRRSI/CSRRCI (1,2,3,5,6,7) → CSR-category op.
                if _opcode_csr == 0x73 and _funct3_csr in (1, 2, 3, 5, 6, 7):
                    _csr_num = (machInst >> 20) & 0xFFF
                    if _csr_num in (0x001, 0x002, 0x003):
                        _fflags_needed = True

            if _fflags_needed:
                # Implicit source appended after the ISA sources.
                if inst.fd_inst_num_srcs < s._cfg_max_src_regs:
                    src_regs[inst.fd_inst_num_srcs] = _fflags_reg
                    inst.fd_inst_num_srcs += 1
                # Implicit dest. When the x0-discard above zeroed num_dests
                # (rd == x0 — e.g. `csrwi fcsr, 0`, `fsflags` with rd=x0),
                # the fflags dest must still survive: compact it into dest[0].
                if inst.fd_inst_num_dests == 0:
                    dest_regs[0] = _fflags_reg
                    dest_regs[1] = RegId()
                    inst.fd_inst_num_dests = 1
                elif inst.fd_inst_num_dests < s._cfg_max_dest_regs:
                    dest_regs[inst.fd_inst_num_dests] = _fflags_reg
                    inst.fd_inst_num_dests += 1
                # CRITICAL: fd_inst_flat_src_reg/dest_reg were assigned as
                # SLICE COPIES before this injection. Re-assign them so the
                # appended fflags source/dest (REG_CLASS_FFLAGS) actually
                # reaches rename. Without this, the instruction's flat reg
                # lists still hold the pre-injection entries and the rename
                # treats the fflags source/dest as default (INT,x0) regs.
                inst.fd_inst_flat_src_reg = src_regs[: P.MaxSrcRegs]
                inst.fd_inst_flat_dest_reg = dest_regs[: P.MaxDestRegs]
                import os as _os_dff

                if _os_dff.environ.get("BGE_DEBUG"):
                    print(
                        f"[DEC_FFLAGS] seq={inst.fd_inst_seqnum} "
                        f"pc=0x{inst.fd_inst_pc:x} nsrc={inst.fd_inst_num_srcs} "
                        f"ndst={inst.fd_inst_num_dests} "
                        f"src1_rc={src_regs[1].reg_class if inst.fd_inst_num_srcs>1 else -1} "
                        f"dst1_rc={dest_regs[1].reg_class if inst.fd_inst_num_dests>1 else -1}",
                        flush=True,
                    )

            # Per-field: isNop (Spec Section 1.3)
            # RISC-V: opClass "No_OpClass" is used by fence/sync instructions
            # (FENCE, FENCE.I, SFENCE.VMA, etc.), NOT by actual NOPs.
            # A real RISC-V NOP (addi x0,x0,0) has opClass=IntAluOp.
            # Marking fence instructions as NOP causes set_executed=True in
            # the ROB (rename_cl.py:1907), bypassing the serialize-after
            # squash mechanism. Therefore is_nop must be False for them.
            inst.fd_inst_is_nop = False

            # Per-field: serialize_after (Mechanism A)
            # Fence_i has IsSerializeAfter=True (pyisa class attribute).
            # Detect fence.i by RISC-V encoding: opcode=0x0F (MISC-MEM),
            # funct3=1. This avoids full instruction decode while correctly
            # identifying the instruction that needs serialize-after behavior.
            # Fence (funct3=0) does NOT have IsSerializeAfter.
            #
            # EXTENSION 2 (grill-approved): also mark the six CSR-variant
            # instructions (csrrw/csrrs/csrrc/csrrwi/csrrsi/csrrci — SYSTEM
            # opcode 0x73, funct3 ∈ {1,2,3,5,6,7}) as commit-time
            # serialization points. Same encoding idiom as the D9 fflags
            # check (lines 1226-1236). Their CSRFile write (wb_csr_write,
            # fired at writeback) must be visible to younger instructions
            # that read the archival CSR path (csr_read(0x300) =
            # mstatus/mepc/mtvec); the squash-after chain refetches from
            # pc+4 so younger insts re-execute after the CSR retires.
            # funct3=0 (mret/ecall/sret/wfi/sfence.vma) is EXCLUDED from the
            # CSR-write family below — mret/ecall/sret/wfi have separate trap/
            # syscall paths and double-marking would conflict. sfence.vma
            # (funct7==0x09) is NOT a trap: it is a TLB/PTE-ordering fence and
            # is explicitly marked SerializeAfter (plan-set 2026-08-23, dirty
            # fix) so Commit §3.8 squashAfter re-runs all younger instructions
            # after the store drain, making the new PTE visible to the walker.
            _opcode = machInst & 0x7F
            _funct3 = (machInst >> 12) & 0x7
            _serialize_after_csr = _opcode == 0x73 and _funct3 in (
                1,
                2,
                3,
                5,
                6,
                7,
            )
            _is_sfence_vma = (
                _opcode == 0x73
                and _funct3 == 0
                and ((machInst >> 25) & 0x7F) == 0x09
            )
            inst.fd_inst_serialize_after = (
                _serialize_after_csr
                or (_opcode == 0x0F and _funct3 == 0x1)
                or _is_sfence_vma
            )

            # Per-field: canIssue (Spec Section 1.3)
            inst.fd_inst_can_issue = inst.fd_inst_num_srcs == 0

            # Per-field: branch flags via decode_branch_flag (Phase 2b)
            # Returns all 7 booleans in one decode-tree traversal,
            # avoiding full instruction object construction.
            flags = decode_branch_flag(machInst)
            inst.fd_inst_is_branch = (
                flags.isBranch or flags.isCondControl or flags.isUncondControl
            )
            inst.fd_inst_is_call = flags.isCall
            inst.fd_inst_is_return = flags.isReturn
            inst.fd_inst_is_uncond = flags.isUncondControl

            # Branch type from per-field flags (Spec Section 1.3, matches BACCL BranchType)
            if flags.isReturn:
                inst.fd_inst_branch_type = BranchType.Return
            elif flags.isCall and flags.isDirectControl:
                inst.fd_inst_branch_type = BranchType.CallDirect
            elif flags.isCall and flags.isIndirectControl:
                inst.fd_inst_branch_type = BranchType.CallIndirect
            elif flags.isCondControl and flags.isDirectControl:
                inst.fd_inst_branch_type = BranchType.DirectCond
            elif flags.isUncondControl and flags.isDirectControl:
                inst.fd_inst_branch_type = BranchType.DirectUncond
            elif flags.isCondControl and flags.isIndirectControl:
                inst.fd_inst_branch_type = BranchType.IndirectCond
            elif flags.isUncondControl and flags.isIndirectControl:
                inst.fd_inst_branch_type = BranchType.IndirectUncond
            else:
                inst.fd_inst_branch_type = BranchType.NoBranch

            # -------------------------------------------------------------
            # RV64E WS-1 (ruling (a), 2026-11-27): E legality at decode.
            # AFTER pyisa per-field decode, any decoded INT-class source
            # or destination arch index >= the configured count makes
            # this record an illegal instruction.  pyisa itself stays
            # base-agnostic; the check is on the decoded numbers on the
            # record (fd_inst_flat_src_reg / fd_inst_flat_dest_reg, which
            # already carry compressed instructions' expanded register
            # numbers), so R/I/S/B/U/J and compressed forms are all
            # covered by the same test.  No live-misa read is involved:
            # the count is static construction config.
            #
            # Fault marking mirrors the model's illegal-instruction
            # semantics exactly: fd_inst_fault is the mcause code
            # (2 = illegal instruction, RiscvISA.FAULT_TYPE_ILLEGAL_
            # INSTRUCTION -- the code FUPool stamps when compute()
            # raises IllegalInstFault for an unknown/reserved encoding),
            # and fd_inst_fault_addr carries the F1 illegal-class tval,
            # the zero-extended instruction encoding (16-bit pattern
            # for RVC).  ROB insert turns this pair into
            # FaultInfo(valid, code=2, addr=encoding) and Commit traps
            # precisely at this instruction's head slot.
            #
            # The operand counts are zeroed and the memory-class flags
            # cleared so the faulting record has the same shape as a
            # fetch-fault record (which carries no operands): rename
            # must never see an arch index >= its per-class count -- its
            # invalid-lookup guard would stall the batch in Rename
            # (all_valid=False -> Blocked, retried forever) and the
            # record would never reach the ROB/commit trap.  The flat
            # reg lists themselves are left intact for observability.
            # At the default count of 32 this can never fire (indices
            # are 5-bit, max 31), so default behaviour is unchanged.
            # -------------------------------------------------------------
            _e_illegal = False
            for _i in range(inst.fd_inst_num_srcs):
                _r = inst.fd_inst_flat_src_reg[_i]
                if (
                    _r.reg_class == REG_CLASS_INT
                    and _r.index >= s._cfg_num_arch_int_regs
                ):
                    _e_illegal = True
                    break
            if not _e_illegal:
                for _i in range(inst.fd_inst_num_dests):
                    _r = inst.fd_inst_flat_dest_reg[_i]
                    if (
                        _r.reg_class == REG_CLASS_INT
                        and _r.index >= s._cfg_num_arch_int_regs
                    ):
                        _e_illegal = True
                        break
            if _e_illegal:
                inst.fd_inst_fault = 2  # mcause: illegal instruction
                inst.fd_inst_fault_addr = (
                    machInst & 0xFFFF
                    if inst.fd_inst_size == 2
                    else machInst
                )
                inst.fd_inst_num_srcs = 0
                inst.fd_inst_num_dests = 0
                inst.fd_inst_is_load = False
                inst.fd_inst_is_store = False
                inst.fd_inst_is_atomic = False
                inst.fd_inst_is_store_conditional = False
                inst.fd_inst_force_virt = False

            return flags

        # ===================================================================
        # Helper: compute branch target for early mispredict
        # (Spec Section 3.3 branch target adder)
        # ===================================================================

        def _compute_branch_target(inst, branch_flags, machInst):
            """Compute actual branch target for direct PC-relative branches.

            Spec reference: Decode Block Spec Section 3.3.
            Uses BranchFlags for branch classification (avoids full decoder
            object). Calls full decoder lazily only for branch_target(pc)
            method when pyisa provides it.
            Returns None for indirect branches (cannot resolve at decode).
            """
            if branch_flags.isIndirectControl:
                # JALR / indirect — cannot resolve without reading register file
                return None

            pc = inst.fd_inst_pc

            # Try pyisa branch_target method — need full decoder for this
            # Only decode when actually needed for mispredict target computation.
            try:
                decoded = _decode_inst_fn(machInst)
                if decoded is not None and hasattr(decoded, "branch_target"):
                    target = decoded.branch_target(pc)
                    if target is not None:
                        return target & ((1 << 64) - 1)
            except (KeyError, ValueError, AttributeError):
                # DECODE-2: catch only expected decode-failure exceptions
                # (unknown opcode, invalid encoding, missing attribute).
                # TypeError is deliberately NOT caught — it indicates a
                # decoder bug (wrong argument types) and must propagate
                # per project hard constraint.
                pass

            # Fallback: manual RISC-V immediate extraction
            # Uses branch_flags instead of decoded, avoiding full decoder in
            # the common case (e.g., pyisa already handled direct branches).
            is_compressed = (machInst & 0x3) != 0x3
            if is_compressed:
                # 16-bit compressed instruction
                if branch_flags.isUncondControl:
                    # C.J
                    imm = _extract_c_j_imm(machInst)
                elif branch_flags.isCondControl:
                    # C.BEQZ / C.BNEZ
                    imm = _extract_c_bnez_imm(machInst)
                else:
                    return None
            else:
                # 32-bit instruction
                if branch_flags.isUncondControl:
                    # JAL
                    imm = _extract_jal_imm(machInst)
                elif branch_flags.isCondControl:
                    # Conditional branch (BEQ, BNE, etc.)
                    imm = _extract_branch_imm(machInst)
                else:
                    return None

            return (pc + imm) & ((1 << 64) - 1)

        # ===================================================================
        # Helper: check early mispredict (Spec Section 3.3)
        # ===================================================================

        def _check_early_mispredict(
            inst,
            branch_flags,
            machInst,
            tid,
            squash_req,
            bpu_req,
            ftq_is_branch,
        ):
            """Check for early mispredict detection.

            Spec reference: Decode Block Spec Section 3.3.
            Uses BranchFlags (per-field decode) instead of full decoder object.
            Returns True if mispredict detected (breaks decode loop).

            Case 1: Control miss — predicted taken but not a control inst.
                    Sets dec_bpu_squash but NOT dec_bpu_branch_mispredict.
            Case 2: Direct branch mispredict — actual_target != pred_pc.
                    Sets both dec_bpu_squash AND dec_bpu_branch_mispredict.
            Case 3 (BTB miss) is DEFERRED TO RESOLVE and has no block here:
                    a BTB-missed conditional flows through decode as a
                    normal instruction (see the Case-3 note below).
            """
            is_control = (
                branch_flags.isCondControl
                or branch_flags.isUncondControl
                or branch_flags.isBranch
            )

            # Case 1: Control miss (Spec Section 3.3 Case 1)
            # NOT a branch mispredict — only set dec_bpu_squash
            if inst.fd_inst_pred_taken and not is_control:
                corrected_pc = (inst.fd_inst_pc + inst.fd_inst_size) & (
                    (1 << 64) - 1
                )
                _initiate_decode_squash(
                    inst,
                    tid,
                    corrected_pc,
                    squash_req,
                    bpu_req,
                    is_branch_mispredict=False,
                )
                return True

            # Case 2: Direct branch mispredict (Spec Section 3.3 Case 2)
            # IS a branch mispredict — set both dec_bpu_squash and dec_bpu_branch_mispredict.
            # An uncond branch in a non-branch FT (the BAC missed it) is
            # ALWAYS taken; its target differs from the fallthrough pred_pc →
            # a REAL mispredict that must REDIRECT fetch to the target.
            #
            # PREDICTION-RECORD LAW (plan-set 2026-09-24 §"RESOLVED (2026-09-25
            # grill) — P4 v-mode ghost record", ruling 3) is enforced on the
            # PRODUCER side, and that is what makes a Case-2 resteer legitimate:
            # `{fd_inst_pred_taken, fd_inst_pred_pc}` is ONE pair written
            # together by `per_thread_fetch_cl.build_inst` from the FTQ entry
            # that actually steered fetch (a taken FTQ entry with no target is
            # demoted there, and `predict_ft` step 4 no longer emits one), so
            # the `fd_inst_pred_pc` compared below is exactly the value the
            # resolver compares — it propagates through `dr_inst_pred_pc` →
            # rename → dispatch into the DynInst's `pred_target`
            # (`fu_pool_cl.py` §3.4 resolve compare).  Decode therefore cannot
            # issue a resteer against a prediction the resolver will not see.
            #
            # A local Case-2 guard that suppressed the resteer whenever
            # `pred_taken ∧ pred_pc == pc+size` was implemented and REJECTED:
            # it also suppresses the legitimate prediction of a taken branch
            # whose target IS the next instruction, and regresses
            # `o3-block-tests/FrontEnd/test_frontend_v2_compose.py`.
            if branch_flags.isDirectControl and (
                branch_flags.isUncondControl or inst.fd_inst_pred_taken
            ):
                actual_target = _compute_branch_target(
                    inst, branch_flags, machInst
                )
                uncond_flush_ft = (
                    branch_flags.isUncondControl
                    and not inst.fd_inst_pred_taken
                )
                if actual_target is not None and (
                    actual_target != (inst.fd_inst_pred_pc & ((1 << 64) - 1))
                    or uncond_flush_ft
                ):
                    _initiate_decode_squash(
                        inst,
                        tid,
                        actual_target,
                        squash_req,
                        bpu_req,
                        is_branch_mispredict=True,
                    )
                    return True

            # Case 3 (BTB miss) is DEFERRED TO RESOLVE — there is no Case-3
            # block here.  Per ADR-0015 Decision §1 the conditional BTB-miss
            # placeholder is deferred from decode to resolve-time, and per
            # ADR-0023 a BTB-missed conditional shares the lead row (the
            # current BB's hist row, inherited through the FTQ bb_idx) and
            # allocates NO decode-time row.  Such an instruction flows
            # through decode as a normal instruction — no pipeline redirect,
            # no placeholder-only squash, and no decode-time `dr_inst`
            # bb_idx patch.  Its ROB entry keeps the FTQ-inherited shared
            # bb_idx; the resolve-time type=1 corrective (fired when the
            # branch resolves TAKEN at IEW) owns the lifecycle promotion
            # (new self-row + BTB alloc + train at the lead GHR+pred).
            #
            # Unconditional branches are excluded by construction — they are
            # handled by Case 2 above (the always-taken resteer), which is
            # still required.

            return False

        # ===================================================================
        # Helper: initiate decode squash (Spec Section 3.3)
        # ===================================================================

        def _initiate_decode_squash(
            inst,
            tid,
            corrected_pc,
            squash_req,
            bpu_req,
            is_branch_mispredict=False,
        ):
            """Initiate decode squash on early mispredict.

            Spec reference: Decode Block Spec Section 3.3
            initiateDecodeSquash().
            Drives internal Frontend squash + BPU correction signals,
            flushes buffers, sets Squashing state.

            is_branch_mispredict: True for branch mispredict (Case 2),
                False for control miss (Case 1).
            dec_bpu_squash is set for any decode-initiated squash;
            dec_bpu_branch_mispredict is set only for actual branch
            mispredicts.  (The Case-3 BTB-miss placeholder path is deferred
            to resolve and no longer reaches this helper.)
            """
            # Signal Fetch — internal Frontend (Spec Section 1.4)
            squash_req.dec_squash_valid = True
            squash_req.dec_squash_next_pc = corrected_pc
            squash_req.dec_squash_seqnum = inst.fd_inst_seqnum
            squash_req.dec_squash_tid = tid

            # Signal BAC for BPU correction — internal Frontend (Spec Section 1.5)
            # dec_bpu_squash: any decode-initiated squash (including control miss)
            bpu_req.dec_bpu_squash = True
            # dec_bpu_inst_size: BTB size encoding 1=32-bit, 0=16-bit (RVC) —
            # the actual instruction size known by decode (fd_inst_size).
            bpu_req.dec_bpu_inst_size = 0 if inst.fd_inst_size == 2 else 1
            # dec_bpu_branch_mispredict: only for actual branch mispredicts
            if is_branch_mispredict:
                bpu_req.dec_bpu_branch_mispredict = True
            # ADR-0015 addendum (2026-08-26, Change 1): `bpu_squash_taken`
            # is the branch's ACTUAL direction. An unconditional branch is ALWAYS
            # taken — even when fd_inst_pred_taken is False (the Case-2 uncond
            # resteer whose pred_taken=False was poisoning the shared bb=0 row).
            # Forcing taken on the uncond makes the type-1 corrective squash
            # carry bpu_squash_taken=True so the promote-in-place BTB update
            # fires and the j trains as taken.  This applies on the Case-2
            # (uncond resteer) path.  (Case-1 control miss cannot reach here
            # with is_uncond=True — it is gated on `not is_control`.)
            #
            # PREDICTION-RECORD LAW note (plan-set 2026-09-24 §"RESOLVED
            # (2026-09-25 grill)" ruling 3): this `branch_taken=1` is also the
            # training that made the `-v-` BTB ghost SELF-PERPETUATE — the
            # phantom predicted taken with no target, Decode resteered on it,
            # and this line retrained the phantom as taken, reinstalling it.
            # The fix is the producer-side demote (`predict_ft` step 4) plus the
            # pair law in `build_inst`, which remove the `pred_taken=True` this
            # line reads; taking `dec_bpu_branch_taken` down here instead would
            # only hide the phantom while leaving it installed in the BTB.
            bpu_req.dec_bpu_branch_taken = inst.fd_inst_pred_taken or bool(
                getattr(inst, "fd_inst_is_uncond", False)
            )
            bpu_req.dec_bpu_tid = tid
            bpu_req.dec_bpu_bb_idx = getattr(inst, "fd_inst_bb_idx", 0)
            bpu_req.dec_bpu_next_pc = corrected_pc
            # BTB-miss branch metadata (BPredUnit §3.6 type=2 squash):
            # pc = branch PC, target = dec_bpu_next_pc, plus type/call/uncond.
            bpu_req.dec_bpu_pc = inst.fd_inst_pc
            bpu_req.dec_bpu_branch_type = getattr(
                inst, "fd_inst_branch_type", 0
            )
            bpu_req.dec_bpu_is_call = inst.fd_inst_is_call
            bpu_req.dec_bpu_is_uncond = inst.fd_inst_is_uncond

            # Thread state (Spec Section 6.3)
            s._next_decode_status[tid] = DecodeStatus.Squashing

            # Flush preload buffer for this thread (Spec Section 3.3)
            _pb_flush_all(tid)

            # NOTE: _dr_flush_all is intentionally NOT called here.
            # The decode-to-rename buffer only contains OLDER instructions
            # (decoded before the branch in this cycle or previous cycles).
            # Flushing dr would lose valid instructions that must reach
            # Rename and eventually Commit.  The branch instruction itself
            # is pushed to dr by the caller (decode loop) after this
            # function returns True.

            # Activity
            s._next_wrote_to_time_buffer = True

        # ===================================================================
        # _select_drain_thread() — Spec Change 7: pull model
        # Select which thread to drain from Fetch based on per-thread status.
        # Uses _cfg_fetch_tid_not_empty (wired from Fetch's get_fd_tid_not_empty
        # in frontend_cl.py) to query Fetch's per-thread fetch queue directly.
        # This breaks the chicken-and-egg problem: Decode can decide which
        # thread to drain without waiting for a FetchToDecodeReq.
        # ===================================================================

        def _select_drain_thread():
            """Select which thread to drain next (Spec Change 7: pull model).

            Uses _cfg_fetch_tid_not_empty CalleeIfcCL (wired from Fetch) to query
            per-thread fetch queue status directly. Round-robin among threads
            with data, preload buffer capacity, DR buffer capacity, rename
            not stalled, and not squashing.
            Returns (tid, valid) tuple.
            """
            for i in range(s._cfg_max_threads):
                tid = (s._next_rr_ptr + i) % s._cfg_max_threads
                if (
                    s._cfg_fetch_tid_not_empty is not None
                    and s._cfg_fetch_tid_not_empty(tid)
                    and _pb_not_full(tid)
                    and _dr_not_full(tid)
                    and not s._next_stalls_rename[tid]
                    and s._next_decode_status[tid] != DecodeStatus.Squashing
                ):
                    return tid, True
            return 0, False

        s._select_drain_thread = _select_drain_thread

        # ===================================================================
        # @update_once — per-cycle dispatch logic (Spec Section 4.1)
        # ===================================================================

        @update_once
        def up_dispatch():
            """Per-cycle Decode dispatch.

            Spec reference: Decode Block Spec Section 4.1 Per-Cycle Phase
            Ordering.

            Phase 1: Reset activity flag
            Phase 2: Fetch pull — buffer incoming instructions into preload
            Phase 3: Thread selection + decode (selectThread + decodeInsts)
            Phase 4: Status update
            Phase 5: Activity check + CallerIfcCL dispatch
            """
            # -----------------------------------------------------------------
            # Phase 1: Reset activity flag (Spec Section 4.1 Phase 1)
            # -----------------------------------------------------------------
            s._next_wrote_to_time_buffer = False
            s._next_rr_ptr = s._state_reg_rr_ptr
            for tid in range(s._cfg_max_threads):
                s._next_decode_status[tid] = s._state_reg_decode_status[tid]
                s._next_stalls_rename[tid] = s._state_reg_stalls_rename[tid]
                # D16 step 2: seed the continuity record's next-state view.
                # The batch walk mutates these same _next_cont_* wires, so
                # within-cycle pairs and the cross-cycle pair are one chain.
                s._next_cont_pc[tid] = s._state_reg_cont_pc[tid]
                s._next_cont_size[tid] = s._state_reg_cont_size[tid]
                s._next_cont_pred_taken[tid] = (
                    s._state_reg_cont_pred_taken[tid]
                )
                s._next_cont_pred_pc[tid] = s._state_reg_cont_pred_pc[tid]
                s._next_cont_valid[tid] = s._state_reg_cont_valid[tid]

            # Reset CallerIfcCL buffers for this cycle
            s._next_caller_decode_to_rename_valid = False
            s._next_caller_decode_to_rename_req = None
            s._next_caller_decode_squash_to_fetch_valid = False
            s._next_caller_decode_squash_to_fetch_req = None
            s._next_caller_decode_bpu_correction_valid = False
            s._next_caller_decode_bpu_correction_req = None
            s._next_caller_decode_drain_sel_valid = False
            s._next_caller_decode_drain_sel_req = None

            # Per-thread internal Frontend squash signals (Spec Sections 1.4, 1.5)
            # Only one thread can squash per cycle — scalar fields
            _squash_req = s._pre_squash_req
            _squash_req.dec_squash_valid = False
            _squash_req.dec_squash_next_pc = 0
            _squash_req.dec_squash_seqnum = 0
            _squash_req.dec_squash_tid = 0
            _bpu_req = s._pre_bpu_req
            _bpu_req.dec_bpu_squash = False
            _bpu_req.dec_bpu_branch_mispredict = False
            _bpu_req.dec_bpu_branch_taken = False
            _bpu_req.dec_bpu_tid = 0
            _bpu_req.dec_bpu_bb_idx = 0
            _bpu_req.dec_bpu_next_pc = 0
            _bpu_req.dec_bpu_pc = 0
            _bpu_req.dec_bpu_branch_type = 0
            _bpu_req.dec_bpu_is_call = False
            _bpu_req.dec_bpu_is_uncond = False
            _bpu_req.dec_bpu_inst_size = 1

            # Track which threads have a commit squash this cycle
            # (used to suppress BPU correction when commit squash takes priority)
            _commit_squash_tid = [False] * s._cfg_max_threads

            # -----------------------------------------------------------------
            # Process backward ctrl (Spec Section 1.6, 3.4)
            # Must be processed before thread selection so that stall state
            # and commit squash are visible in the same cycle.
            # -----------------------------------------------------------------
            bc = s._pending_bc if s._pending_bc_valid else None
            # Clear pending wires after consumption (BACCL pattern)
            s._pending_bc = None
            s._pending_bc_valid = False
            if bc is not None:
                for tid in range(s._cfg_max_threads):
                    # Update stall state from backward bus (Spec Section 3.1)
                    if bc.bc_rename_block[tid]:
                        s._next_stalls_rename[tid] = True
                    if bc.bc_rename_unblock[tid]:
                        s._next_stalls_rename[tid] = False

                    # Squash-from-Commit (Spec Section 3.4)
                    # commit_info[tid].squash is the commit squash signal
                    # (Spec Change 6: bc_fetch_squash replaced by commit_info)
                    if bc.commit_info[tid].squash:
                        s._next_decode_status[tid] = DecodeStatus.Squashing
                        _pb_flush_all(tid)
                        _dr_flush_all(tid)
                        s._next_wrote_to_time_buffer = True
                        _commit_squash_tid[tid] = True

            # -----------------------------------------------------------------
            # Phase 2: Fetch pull — buffer incoming instructions into preload
            # (Spec Section 4.1 Phase 2)
            # Instructions from Fetch are pushed into the preload buffer.
            # The preload buffer decouples Fetch's drain order from Decode's
            # thread selection.
            # -----------------------------------------------------------------
            fetch_req = (
                s._pending_fetch_req if s._pending_fetch_req_valid else None
            )
            # Clear pending wires after consumption (BACCL pattern:
            # @update_once consumes and clears; @update_ff does not clear)
            s._pending_fetch_req = None
            s._pending_fetch_req_valid = False
            if fetch_req is not None:
                for i in range(s._cfg_decode_width):
                    if i >= fetch_req.fd_size:
                        break
                    if fetch_req.fd_valid[i]:
                        inst = fetch_req.fd_insts[i]
                        tid = inst.fd_inst_tid
                        if tid < s._cfg_max_threads:
                            _pb_push_tail(tid, inst)
                            # BGE_DEBUG: trace every push to pb
                            import os as _os_pb

                            if _os_pb.environ.get("BGE_DEBUG"):
                                _seq_p = getattr(inst, "fd_inst_seqnum", -1)
                                _pc_p = getattr(inst, "fd_inst_pc", 0)
                                print(
                                    f"[DEC_PB_PUSH] tid={tid} seq={_seq_p} "
                                    f"pc=0x{_pc_p:x}",
                                    flush=True,
                                )

            # -----------------------------------------------------------------
            # Transition Squashing → Running (Spec Section 6.3)
            # Squashing is a one-cycle transient.  Must gate on _reg_*
            # (committed state) to guarantee the Squashing transient persists
            # through at least one @update_ff commit before transitioning.
            # -----------------------------------------------------------------
            for tid in range(s._cfg_max_threads):
                if s._state_reg_decode_status[tid] == DecodeStatus.Squashing:
                    s._next_decode_status[tid] = DecodeStatus.Running

            # -----------------------------------------------------------------
            # Phase 3: Thread selection + decode (Spec Section 3.1, 3.2)
            # -----------------------------------------------------------------

            # Build per-thread "has data from Fetch" flag from the
            # FetchToDecodeReq.  fd_has_data[tid] indicates Fetch has
            # instructions for this thread that will arrive in a future
            # cycle (or are arriving this cycle via the preload buffer).
            fd_has_data = [False] * s._cfg_max_threads
            if fetch_req is not None:
                for i in range(s._cfg_max_threads):
                    if i >= len(fetch_req.fd_tid_not_empty):
                        break
                    fd_has_data[i] = fetch_req.fd_tid_not_empty[i]

            # --- selectThread (Spec Section 3.1) ---
            # Round-robin with decode-to-rename buffer balance check.
            # Decode processes exactly one thread per cycle.
            # Thread is eligible if:
            #   - fd_has_data[tid] OR _pb_not_empty(tid) (has data)
            #   - NOT _next_stalls_rename[tid] (rename not stalled)
            #   - _dr_not_full(tid) (DR buffer has room)
            #   - _next_decode_status[tid] != DecodeStatus.Squashing
            selected_tid = -1
            start = s._next_rr_ptr

            # Reset pull model signals (will be set if a thread is selected)
            s._next_tid_sel = 0
            s._next_tid_sel_valid = False

            for i in range(s._cfg_max_threads):
                tid = (start + i) % s._cfg_max_threads
                # Thread eligible: has data (from Fetch or preload buffer),
                # rename not stalled, decode-to-rename not full, not Squashing
                _has_data = fd_has_data[tid] or _pb_not_empty(tid)
                _stall = s._next_stalls_rename[tid]
                _dr_full = not _dr_not_full(tid)
                _squash = s._next_decode_status[tid] == DecodeStatus.Squashing
                if _has_data and not _stall and not _dr_full and not _squash:
                    selected_tid = tid
                    s._next_rr_ptr = (tid + 1) % s._cfg_max_threads
                    s._next_tid_sel = tid
                    s._next_tid_sel_valid = True
                    break

            # --- decodeInsts (Spec Section 3.2) ---
            if selected_tid >= 0:
                count = 0
                decoded_insts = [None] * s._cfg_decode_width
                decoded_valid = [False] * s._cfg_decode_width

                for _ in range(s._cfg_decode_width):
                    if count >= s._cfg_decode_width or not _pb_not_empty(
                        selected_tid
                    ):
                        break
                    inst = _pb_pop_head(selected_tid)
                    if inst is None:
                        break

                    # BGE_DEBUG: trace every instruction popped from pb
                    import os as _os_dec

                    if _os_dec.environ.get("BGE_DEBUG"):
                        _seq_d = getattr(inst, "fd_inst_seqnum", -1)
                        _pc_d = getattr(inst, "fd_inst_pc", 0)
                        _sq_d = getattr(inst, "fd_inst_squashed", False)
                        _ftq_br = getattr(inst, "fd_inst_ftq_is_branch", False)
                        _pred_t = getattr(inst, "fd_inst_pred_taken", False)
                        print(
                            f"[DEC_POP] tid={selected_tid} seq={_seq_d} "
                            f"pc=0x{_pc_d:x} squash={_sq_d} "
                            f"ftq_is_br={_ftq_br} pred_taken={_pred_t}",
                            flush=True,
                        )

                    # Skip squashed instructions (Spec Section 3.2)
                    if inst.fd_inst_squashed:
                        continue

                    # Save raw machInst for branch target computation.
                    # fd_inst_static_opcode carries the raw machine instruction
                    # encoding from Fetch; _populate_d_fields preserves it
                    # and stores the opClass separately in fd_inst_op_class.
                    machInst = inst.fd_inst_static_opcode

                    # Save FTQ's is_branch from fd_inst_ftq_is_branch.
                    # fd_inst_is_branch is set by pyisa pre-decode (in Fetch);
                    # _populate_d_fields overwrites it with decode_branch_flag result.
                    # The original FTQ flag (from FTQ head) is carried in
                    # fd_inst_ftq_is_branch and is needed for BTB miss detection
                    # (Case 3 in _check_early_mispredict).
                    ftq_is_branch = inst.fd_inst_ftq_is_branch

                    # Populate (D) fields using per-field pyisa decoders (Spec Section 3.2)
                    # Returns BranchFlags namedtuple with all 7 branch flags.
                    branch_flags = _populate_d_fields(inst, machInst)

                    # Early mispredict check (Spec Section 3.3)
                    if branch_flags is not None:
                        mispredict = _check_early_mispredict(
                            inst,
                            branch_flags,
                            machInst,
                            selected_tid,
                            _squash_req,
                            _bpu_req,
                            ftq_is_branch=ftq_is_branch,
                        )
                        if mispredict:
                            # On mispredict, still send the branch instruction
                            # to Rename so it can flow through the pipeline and
                            # retire at Commit.  Without this, the branch would
                            # be popped from pb but never forwarded, leaving a
                            # "hole" in the seqnum stream and preventing Commit
                            # from making progress.
                            if _os_dec.environ.get("BGE_DEBUG"):
                                _br_m = bool(
                                    _bpu_req.dec_bpu_branch_mispredict
                                )
                                _npc = _bpu_req.dec_bpu_next_pc
                                print(
                                    f"[DEC_MISPRED] tid={selected_tid} "
                                    f"seq={inst.fd_inst_seqnum} "
                                    f"pc=0x{inst.fd_inst_pc:x} "
                                    f"br_mispred={_br_m} "
                                    f"next_pc=0x{_npc:x}",
                                    flush=True,
                                )
                            dr_inst = _convert_to_decode_rename(inst)
                            _dr_push_tail(selected_tid, dr_inst)
                            decoded_insts[count] = dr_inst
                            decoded_valid[count] = True
                            count += 1
                            s._next_wrote_to_time_buffer = True
                            # Break out of instruction loop (Spec Section 3.3:
                            # single mispredict per cycle per thread — only
                            # the first is detected)
                            break

                    # ------------------------------------------------─────
                    # ADR-0052 D16 step 2 (#101): fetch-target stream-
                    # continuity check.  With assembly no longer computing
                    # or judging program counters, Decode is the only place
                    # a discontinuity in the fetch-target stream can be
                    # seen: for consecutive instructions (a, b), b MUST sit
                    # at expected_next(a) = a.pred_pc if a.pred_taken else
                    # a.pc + a.size.  A violation is not a branch mispredict
                    # — the event says "these bytes do not follow", so it is
                    # the SAME pair of acts as Case 1: squash b and every-
                    # thing younger, resteer the front to expected_next(a),
                    # set dec_bpu_squash WITHOUT dec_bpu_branch_mispredict
                    # (the BPU is not trained).  a commits normally: the
                    # break is at b, so b is the first discarded instruction
                    # and it is NOT pushed to dr (unlike the Case-1/2 break
                    # above, where the offending branch itself still flows).
                    # Skipped when the record is invalid (first instruction
                    # of the run, or anything after a squash — rule 3) and
                    # when a fault rides either side (rule 4: a faulting
                    # instruction ends the stream; its successor is the trap
                    # vector, not pc+size; a faulting instruction never
                    # anchors the record below).  Reaching this point at all
                    # means no Case-1/2 fired this cycle (those `break`), so
                    # the one-correction-per-cycle law (rule 6) holds.
                    # ------------------------------------------------─────
                    if (
                        s._next_cont_valid[selected_tid]
                        and inst.fd_inst_fault == 0
                    ):
                        if s._next_cont_pred_taken[selected_tid]:
                            _expected_next_pc = (
                                s._next_cont_pred_pc[selected_tid]
                                & ((1 << 64) - 1)
                            )
                        else:
                            _expected_next_pc = (
                                s._next_cont_pc[selected_tid]
                                + s._next_cont_size[selected_tid]
                            ) & ((1 << 64) - 1)
                        if inst.fd_inst_pc != _expected_next_pc:
                            _initiate_decode_squash(
                                inst,
                                selected_tid,
                                _expected_next_pc,
                                _squash_req,
                                _bpu_req,
                                is_branch_mispredict=False,
                            )
                            s._pending_perf_continuity_squashes += 1
                            break

                    # True-NOP elimination (plan-set Part C, Option B — no
                    # ROB slot): an instruction that writes no arch reg (x0
                    # dest already dropped above), cannot fault, has no
                    # serialize-after, and is not a branch is architecturally
                    # invisible. Drop the record (dr_valid=False) so Rename
                    # skips the slot — never renamed / ROB-inserted /
                    # dispatched. Predicate is sound: illegal encodings are
                    # No_OpClass (outside the whitelist); jal x0 / csrrw x0 /
                    # beq x0,x0 / loads-into-x0 are excluded (DirectBranch /
                    # IprAccess / CondBranch / MemRead opClasses); D9
                    # fflags-dest FP ops keep num_dests >= 1. The seqnum gap
                    # is safe: ROB lookups are linear seqnum scans, commit PC
                    # advances from the next head entry's own pc+inst_size,
                    # bc_done_seqnum uses "≤ N" semantics, and the squash
                    # walk is gap-tolerant. (fd_inst_fault is int-typed: 0 =
                    # no fault.) MRET/SRET (fd_inst_is_return) are excluded:
                    # they are control-flow (redirect PC to mepc/sepc) —
                    # dropping them means a trap handler can never return.
                    _nop_opc = P.get_opclass_str_for_int(inst.fd_inst_op_class)
                    is_true_nop = (
                        _nop_opc
                        in (
                            P.OpClass_IntAlu,
                            P.OpClass_IntMult,
                            P.OpClass_IntDiv,
                        )
                        and inst.fd_inst_num_dests == 0
                        and inst.fd_inst_fault == 0
                        and not inst.fd_inst_serialize_after
                        and not inst.fd_inst_is_branch
                        and not inst.fd_inst_is_return
                    )
                    # Convert to DynInstDecodeRename and push to
                    # decode-to-rename buffer (Spec Section 3.2)
                    dr_inst = _convert_to_decode_rename(inst)
                    if _dr_push_tail(selected_tid, dr_inst):
                        decoded_insts[count] = dr_inst
                        decoded_valid[count] = not is_true_nop
                        count += 1
                        s._next_wrote_to_time_buffer = True
                        # D16 step 2 rule 5: the continuity chain anchors on
                        # the last instruction Decode actually SENT ON. A
                        # true-NOP drop (dr_valid=False — never renamed,
                        # never ROB-inserted) and a faulting instruction
                        # (expected successor is the trap vector, not
                        # pc+size) do not anchor it: the next instruction is
                        # then an unchecked "first after", exactly like the
                        # first instruction after a squash.
                        if is_true_nop or inst.fd_inst_fault != 0:
                            s._next_cont_valid[selected_tid] = False
                        else:
                            s._next_cont_pc[selected_tid] = inst.fd_inst_pc
                            s._next_cont_size[selected_tid] = (
                                inst.fd_inst_size
                            )
                            s._next_cont_pred_taken[selected_tid] = (
                                inst.fd_inst_pred_taken
                            )
                            s._next_cont_pred_pc[selected_tid] = (
                                inst.fd_inst_pred_pc
                            )
                            s._next_cont_valid[selected_tid] = True
                    else:
                        # decode-to-rename buffer full — stop decoding
                        # Push inst back to preload buffer head
                        _pb_push_tail(selected_tid, inst)
                        break

                # Buffer decode_to_rename request (Spec Section 1.2)
                if count > 0:
                    # Pad valid flags to decode_width
                    padded_valid = decoded_valid[: s._cfg_decode_width]
                    s._pre_decode_to_rename_req.dr_valid = padded_valid
                    s._pre_decode_to_rename_req.dr_insts = decoded_insts
                    s._pre_decode_to_rename_req.dr_size = count
                    s._next_caller_decode_to_rename_req = (
                        s._pre_decode_to_rename_req
                    )
                    s._next_caller_decode_to_rename_valid = True

            # -----------------------------------------------------------------
            # Decode -> Fetch: drain thread selection (Spec Change 7: pull model)
            # Every cycle, Decode checks if Fetch has instructions and Decode
            # has capacity. If so, it selects a thread to drain via the
            # decode_drain_sel CallerIfcCL. This triggers Fetch's
            # _drain_fetch_queues, which sends a FetchToDecodeReq back.
            # -----------------------------------------------------------------
            if s._cfg_fetch_tid_not_empty is not None:
                drain_tid, drain_valid = _select_drain_thread()
                if drain_valid:
                    s._pre_fetch_to_decode_req.fd_tid_sel = drain_tid
                    s._pre_fetch_to_decode_req.fd_tid_sel_valid = True
                    s._next_caller_decode_drain_sel_req = (
                        s._pre_fetch_to_decode_req
                    )
                    s._next_caller_decode_drain_sel_valid = True

            # -----------------------------------------------------------------
            # Drive internal Frontend squash signals (Spec Sections 1.4, 1.5)
            # Buffer for CallerIfcCL dispatch below.
            #
            # Commit squash priority: when commit squash and decode mispredict
            # coincide in the same cycle, suppress the BPU correction signals
            # since the commit squash takes priority and BPU correction from
            # a wrong-path mispredict is invalid.
            # -----------------------------------------------------------------
            if _bpu_req.dec_bpu_squash and any(_commit_squash_tid):
                if _commit_squash_tid[_bpu_req.dec_bpu_tid]:
                    _bpu_req.dec_bpu_squash = False
                    _bpu_req.dec_bpu_branch_mispredict = False
                    _bpu_req.dec_bpu_branch_taken = False
                    _bpu_req.dec_bpu_bb_idx = 0
                    _bpu_req.dec_bpu_next_pc = 0

            # D16 step 2 rule 2: any squash/redirect this cycle — a Case-1/2
            # mispredict, the continuity raise, or a commit squash — marks
            # the per-thread continuity record invalid, so a stale `a` can
            # never fire a second correction on the re-steered stream.
            if _squash_req.dec_squash_valid:
                _cont_squash_tid = _squash_req.dec_squash_tid
                if _cont_squash_tid < s._cfg_max_threads:
                    s._next_cont_valid[_cont_squash_tid] = False
            for tid in range(s._cfg_max_threads):
                if _commit_squash_tid[tid]:
                    s._next_cont_valid[tid] = False

            if _squash_req.dec_squash_valid:
                s._next_caller_decode_squash_to_fetch_req = _squash_req
                s._next_caller_decode_squash_to_fetch_valid = True

            if _bpu_req.dec_bpu_squash:
                s._next_caller_decode_bpu_correction_req = _bpu_req
                s._next_caller_decode_bpu_correction_valid = True

            # -----------------------------------------------------------------
            # Phase 4: Status update (Spec Section 4.1 Phase 4)
            # Update per-thread status based on activity.
            # Running/Idle distinction is for statistics only (Spec Section 6.2).
            # -----------------------------------------------------------------
            for tid in range(s._cfg_max_threads):
                if s._next_decode_status[tid] == DecodeStatus.Running:
                    if not _pb_not_empty(tid):
                        s._next_decode_status[tid] = DecodeStatus.Idle

            # -----------------------------------------------------------------
            # Phase 5: Activity check + CallerIfcCL dispatch
            # (Spec Section 4.1 Phase 5)
            # Dispatch buffered CallerIfcCL requests with rdy() checks.
            # When interface is not connected (standalone testing),
            # rdy() defaults to True so requests are consumed.
            # -----------------------------------------------------------------

            # Decode -> Rename (Spec Section 1.2)
            if s._next_caller_decode_to_rename_valid:
                _is_connected = s.decode_to_rename.rdy.method is not None
                _rdy = _is_connected and s.decode_to_rename.rdy()
                if not _is_connected or _rdy:
                    if _is_connected:
                        s.decode_to_rename(s._next_caller_decode_to_rename_req)
                        # Drain DR buffer entries that were sent to Rename.
                        # Rename receives instruction data via the DecodeToRenameReq
                        # message; the DR buffer copies are no longer needed.
                        # Only drain when the interface is connected (standalone
                        # tests rely on DR buffer retaining entries for dr_pop).
                        _drain_tid = (
                            s._next_caller_decode_to_rename_req.dr_insts[
                                0
                            ].dr_inst_tid
                            if (
                                s._next_caller_decode_to_rename_req.dr_size > 0
                                and s._next_caller_decode_to_rename_req.dr_insts[
                                    0
                                ]
                                is not None
                            )
                            else 0
                        )
                        _drain_count = (
                            s._next_caller_decode_to_rename_req.dr_size
                        )
                        # R_VAR: drain via _pending_dr_drain_count (written by
                        # @update_once) instead of calling _dr_pop_head
                        # (which writes _pending_dr_pop_* — CalleeIfcCL-only).
                        # _drain_count is validated against dr_size which was
                        # built from actual DR entries, so no bounds check needed.
                        s._pending_dr_drain_count[_drain_tid] += _drain_count
                    s._next_caller_decode_to_rename_valid = False
                    # NOTE: This fix unblocks the Decode→Rename pipeline but
                    # exposes pre-existing bugs in the execution backend
                    # (missing pyisa symbols like CSRIMMrvSext, FUPool rdy
                    # failures).  Those need separate fixes before the full
                    # pipeline can run end-to-end.

            # Decode -> Fetch: internal Frontend squash (Spec Section 1.4)
            if s._next_caller_decode_squash_to_fetch_valid:
                _rdy = (
                    s.decode_squash_to_fetch.rdy.method is not None
                    and s.decode_squash_to_fetch.rdy()
                )
                if s.decode_squash_to_fetch.rdy.method is None or _rdy:
                    if s.decode_squash_to_fetch.rdy.method is not None:
                        s.decode_squash_to_fetch(
                            s._next_caller_decode_squash_to_fetch_req
                        )
                    s._next_caller_decode_squash_to_fetch_valid = False

            # Decode -> BAC: internal Frontend BPU correction (Spec Section 1.5)
            if s._next_caller_decode_bpu_correction_valid:
                _rdy = (
                    s.decode_bpu_correction.rdy.method is not None
                    and s.decode_bpu_correction.rdy()
                )
                if s.decode_bpu_correction.rdy.method is None or _rdy:
                    if s.decode_bpu_correction.rdy.method is not None:
                        s.decode_bpu_correction(
                            s._next_caller_decode_bpu_correction_req
                        )
                    s._next_caller_decode_bpu_correction_valid = False

            # Decode -> Fetch: drain thread selection (Spec Change 7: pull model)
            if s._next_caller_decode_drain_sel_valid:
                _rdy = (
                    s.decode_drain_sel.rdy.method is not None
                    and s.decode_drain_sel.rdy()
                )
                if s.decode_drain_sel.rdy.method is None or _rdy:
                    if s.decode_drain_sel.rdy.method is not None:
                        s.decode_drain_sel(s._next_caller_decode_drain_sel_req)
                    s._next_caller_decode_drain_sel_valid = False

            # Trace: log status transitions
            if s._cfg_trace_enabled:
                for tid in range(s._cfg_max_threads):
                    if (
                        s._next_decode_status[tid]
                        != s._state_reg_decode_status[tid]
                    ):
                        print(
                            f"  [Decode] T{tid}: {_status_name[s._state_reg_decode_status[tid]]} -> {_status_name[s._next_decode_status[tid]]}"
                        )

        # ===================================================================
        # @update_ff — sequential state updates (Spec Section 4.1)
        # ===================================================================

        @update_ff
        def up_decode():
            if s.reset:
                # Reset all per-thread state (Spec Section 6)
                s._state_reg_decode_status = [1] * s._cfg_max_threads
                s._state_reg_stalls_rename = [False] * s._cfg_max_threads
                s._state_reg_rr_ptr = 0
                s._state_reg_wrote_to_time_buffer = False
                s._state_reg_tid_sel = 0
                s._state_reg_tid_sel_valid = False
                # D16 step 2. R17: must exactly match the construct initial.
                s._state_reg_cont_pc = [0] * s._cfg_max_threads
                s._state_reg_cont_size = [0] * s._cfg_max_threads
                s._state_reg_cont_pred_taken = [False] * s._cfg_max_threads
                s._state_reg_cont_pred_pc = [0] * s._cfg_max_threads
                s._state_reg_cont_valid = [False] * s._cfg_max_threads

                # Reset next-state wires
                s._next_decode_status = [1] * s._cfg_max_threads
                s._next_stalls_rename = [False] * s._cfg_max_threads
                s._next_rr_ptr = 0
                s._next_wrote_to_time_buffer = False
                s._next_tid_sel = 0
                s._next_tid_sel_valid = False
                s._next_cont_pc = [0] * s._cfg_max_threads
                s._next_cont_size = [0] * s._cfg_max_threads
                s._next_cont_pred_taken = [False] * s._cfg_max_threads
                s._next_cont_pred_pc = [0] * s._cfg_max_threads
                s._next_cont_valid = [False] * s._cfg_max_threads

                # D16 step 2 want-0 counter (R17: matches construct init).
                s._state_perf_continuity_squashes = 0
                s._pending_perf_continuity_squashes = 0

                # Reset preload buffer (Spec Section 2.1)
                s._state_pb_data = [None] * s._cfg_total_preload_slots
                s._state_pb_next = [0] * s._cfg_total_preload_slots
                s._state_pb_valid = [False] * s._cfg_total_preload_slots
                s._state_pb_head = [0] * s._cfg_max_threads
                s._state_pb_tail = [0] * s._cfg_max_threads
                s._state_pb_count = [0] * s._cfg_max_threads
                s._state_pb_free_head = 1
                s._state_pb_free_next = _make_pb_free_next_list()
                s._state_pb_free_tail = s._cfg_total_preload_slots - 1

                # Reset decode-to-rename buffer (Spec Section 2.2)
                s._state_dr_data = [None] * s._cfg_total_dr_slots
                s._state_dr_next = [0] * s._cfg_total_dr_slots
                s._state_dr_valid = [False] * s._cfg_total_dr_slots
                s._state_dr_head = [0] * s._cfg_max_threads
                s._state_dr_tail = [0] * s._cfg_max_threads
                s._state_dr_count = [0] * s._cfg_max_threads
                s._state_dr_free_head = 1
                s._state_dr_free_next = _make_dr_free_next_list()
                s._state_dr_free_tail = s._cfg_total_dr_slots - 1

                # Reset pending wires
                s._pending_fetch_req_valid = False
                s._pending_fetch_req = None
                s._pending_bc_valid = False
                s._pending_bc = None

                # Reset CallerIfcCL buffers
                s._next_caller_decode_to_rename_valid = False
                s._next_caller_decode_to_rename_req = None
                s._next_caller_decode_squash_to_fetch_valid = False
                s._next_caller_decode_squash_to_fetch_req = None
                s._next_caller_decode_bpu_correction_valid = False
                s._next_caller_decode_bpu_correction_req = None
                s._next_caller_decode_drain_sel_valid = False
                s._next_caller_decode_drain_sel_req = None
                s._pending_reset_stage = False

                # Reset pending PB/DR operation buffers
                s._pending_pb_push_buf_valid = [False] * s._cfg_decode_width
                s._pending_pb_push_buf_tid = [0] * s._cfg_decode_width
                s._pending_pb_push_buf_inst = [None] * s._cfg_decode_width
                s._pending_dr_push_buf_valid = [False] * s._cfg_decode_width
                s._pending_dr_push_buf_tid = [0] * s._cfg_decode_width
                s._pending_dr_push_buf_inst = [None] * s._cfg_decode_width
                s._pending_pb_pop_valid = [False] * s._cfg_max_threads
                s._pending_pb_pop_count = [0] * s._cfg_max_threads
                s._pending_pb_flush_tid = [0] * s._cfg_max_threads
                s._pending_pb_flush_valid = [False] * s._cfg_max_threads
                s._pending_dr_pop_tid = [0] * s._cfg_max_threads
                s._pending_dr_pop_valid = [False] * s._cfg_max_threads
                s._pending_dr_pop_count = [0] * s._cfg_max_threads
                s._pending_dr_drain_count = [0] * s._cfg_max_threads
                s._pending_dr_flush_tid = [0] * s._cfg_max_threads
                s._pending_dr_flush_valid = [False] * s._cfg_max_threads
            else:
                # Process pending reset_stage
                if s._pending_reset_stage:
                    s._pending_reset_stage = False
                    s._state_reg_decode_status = [1] * s._cfg_max_threads
                    s._state_reg_stalls_rename = [False] * s._cfg_max_threads
                    s._state_reg_rr_ptr = 0
                    s._state_reg_wrote_to_time_buffer = False
                    s._state_reg_tid_sel = 0
                    s._state_reg_tid_sel_valid = False
                    # D16 step 2: a stage-wide reset ends the stream; the
                    # continuity record restarts invalid (R17: matches
                    # construct init).
                    s._state_reg_cont_pc = [0] * s._cfg_max_threads
                    s._state_reg_cont_size = [0] * s._cfg_max_threads
                    s._state_reg_cont_pred_taken = [False] * s._cfg_max_threads
                    s._state_reg_cont_pred_pc = [0] * s._cfg_max_threads
                    s._state_reg_cont_valid = [False] * s._cfg_max_threads

                    # Reset preload buffer
                    s._state_pb_data = [None] * s._cfg_total_preload_slots
                    s._state_pb_next = [0] * s._cfg_total_preload_slots
                    s._state_pb_valid = [False] * s._cfg_total_preload_slots
                    s._state_pb_head = [0] * s._cfg_max_threads
                    s._state_pb_tail = [0] * s._cfg_max_threads
                    s._state_pb_count = [0] * s._cfg_max_threads
                    s._state_pb_free_head = 1
                    s._state_pb_free_next = _make_pb_free_next_list()
                    s._state_pb_free_tail = s._cfg_total_preload_slots - 1

                    # Reset decode-to-rename buffer
                    s._state_dr_data = [None] * s._cfg_total_dr_slots
                    s._state_dr_next = [0] * s._cfg_total_dr_slots
                    s._state_dr_valid = [False] * s._cfg_total_dr_slots
                    s._state_dr_head = [0] * s._cfg_max_threads
                    s._state_dr_tail = [0] * s._cfg_max_threads
                    s._state_dr_count = [0] * s._cfg_max_threads
                    s._state_dr_free_head = 1
                    s._state_dr_free_next = _make_dr_free_next_list()
                    s._state_dr_free_tail = s._cfg_total_dr_slots - 1

                    # Reset pending wires
                    s._pending_fetch_req_valid = False
                    s._pending_fetch_req = None
                    s._pending_bc_valid = False
                    s._pending_bc = None

                    # Reset pending PB/DR operation buffers
                    s._pending_pb_push_buf_valid = [
                        False
                    ] * s._cfg_decode_width
                    s._pending_pb_push_buf_tid = [0] * s._cfg_decode_width
                    s._pending_pb_push_buf_inst = [None] * s._cfg_decode_width
                    s._pending_dr_push_buf_valid = [
                        False
                    ] * s._cfg_decode_width
                    s._pending_dr_push_buf_tid = [0] * s._cfg_decode_width
                    s._pending_dr_push_buf_inst = [None] * s._cfg_decode_width
                    s._pending_pb_pop_valid = [False] * s._cfg_max_threads
                    s._pending_pb_pop_count = [0] * s._cfg_max_threads
                    s._pending_pb_flush_tid = [0] * s._cfg_max_threads
                    s._pending_pb_flush_valid = [False] * s._cfg_max_threads
                    s._pending_dr_pop_tid = [0] * s._cfg_max_threads
                    s._pending_dr_pop_valid = [False] * s._cfg_max_threads
                    s._pending_dr_pop_count = [0] * s._cfg_max_threads
                    s._pending_dr_drain_count = [0] * s._cfg_max_threads
                    s._pending_dr_flush_tid = [0] * s._cfg_max_threads
                    s._pending_dr_flush_valid = [False] * s._cfg_max_threads

                else:
                    # Commit: copy _next_* to _reg_*
                    for tid in range(s._cfg_max_threads):
                        s._state_reg_decode_status[tid] = (
                            s._next_decode_status[tid]
                        )
                        s._state_reg_stalls_rename[tid] = (
                            s._next_stalls_rename[tid]
                        )
                    s._state_reg_rr_ptr = s._next_rr_ptr
                    s._state_reg_wrote_to_time_buffer = (
                        s._next_wrote_to_time_buffer
                    )
                    s._state_reg_tid_sel = s._next_tid_sel
                    s._state_reg_tid_sel_valid = s._next_tid_sel_valid
                    # D16 step 2: commit the continuity record chain.
                    for tid in range(s._cfg_max_threads):
                        s._state_reg_cont_pc[tid] = s._next_cont_pc[tid]
                        s._state_reg_cont_size[tid] = s._next_cont_size[tid]
                        s._state_reg_cont_pred_taken[tid] = (
                            s._next_cont_pred_taken[tid]
                        )
                        s._state_reg_cont_pred_pc[tid] = s._next_cont_pred_pc[
                            tid
                        ]
                        s._state_reg_cont_valid[tid] = s._next_cont_valid[tid]

                # --- Apply pending PB pushes ---
                # R_FV08: removed BGE_DEBUG print() calls + the
                # _dbg_push_count / _dbg_had_pop / _dbg_had_flush tracking
                # and the `import os as _os_ff(_pre)` statements (print is
                # forbidden in @update_ff).
                for i in range(s._cfg_decode_width):
                    if s._pending_pb_push_buf_valid[i]:
                        tid = s._pending_pb_push_buf_tid[i]
                        inst = s._pending_pb_push_buf_inst[i]
                        if s._state_pb_count[tid] < s._cfg_preload_buf_size:
                            idx = s._state_pb_free_head
                            if idx != 0:
                                s._state_pb_free_head = s._state_pb_free_next[
                                    idx
                                ]
                                s._state_pb_free_next[idx] = 0
                                # Reset free_tail when free list becomes empty
                                # to prevent stale tail pointer from corrupting
                                # subsequent frees (free_head=0, free_tail=stale
                                # makes freed slots unreachable).
                                if s._state_pb_free_head == 0:
                                    s._state_pb_free_tail = 0
                                s._state_pb_data[idx] = inst
                                s._state_pb_valid[idx] = True
                                s._state_pb_next[idx] = 0
                                if s._state_pb_count[tid] > 0:
                                    s._state_pb_next[s._state_pb_tail[tid]] = (
                                        idx
                                    )
                                else:
                                    s._state_pb_head[tid] = idx
                                s._state_pb_tail[tid] = idx
                                s._state_pb_count[tid] += 1
                        s._pending_pb_push_buf_valid[i] = False
                        s._pending_pb_push_buf_tid[i] = 0
                        s._pending_pb_push_buf_inst[i] = None

                # --- Process pending PB operations ---
                for tid in range(s._cfg_max_threads):
                    # Flush has highest priority
                    if s._pending_pb_flush_valid[tid]:
                        idx = s._state_pb_head[tid]
                        for _ in range(s._cfg_preload_buf_size):
                            if idx == 0:
                                break
                            next_idx = s._state_pb_next[idx]
                            s._state_pb_data[idx] = None
                            s._state_pb_valid[idx] = False
                            s._state_pb_next[idx] = 0
                            if s._state_pb_free_tail == 0:
                                s._state_pb_free_head = idx
                            else:
                                s._state_pb_free_next[
                                    s._state_pb_free_tail
                                ] = idx
                            s._state_pb_free_tail = idx
                            s._state_pb_free_next[idx] = 0
                            idx = next_idx
                        s._state_pb_head[tid] = 0
                        s._state_pb_tail[tid] = 0
                        s._state_pb_count[tid] = 0
                        s._pending_pb_flush_valid[tid] = False
                        for i in range(s._cfg_decode_width):
                            if (
                                s._pending_pb_push_buf_valid[i]
                                and s._pending_pb_push_buf_tid[i] == tid
                            ):
                                s._pending_pb_push_buf_valid[i] = False
                                s._pending_pb_push_buf_tid[i] = 0
                                s._pending_pb_push_buf_inst[i] = None
                        s._pending_pb_pop_valid[tid] = False
                        s._pending_pb_pop_count[tid] = 0

                    # Pop
                    if s._pending_pb_pop_valid[tid]:
                        pb_pop_cnt = s._pending_pb_pop_count[tid]
                        for _pi in range(s._cfg_preload_buf_size):
                            if _pi >= pb_pop_cnt:
                                break
                            idx = s._state_pb_head[tid]
                            if idx == 0:
                                break
                            s._state_pb_data[idx] = None
                            s._state_pb_valid[idx] = False
                            s._state_pb_head[tid] = s._state_pb_next[idx]
                            s._state_pb_next[idx] = 0
                            if s._state_pb_free_tail == 0:
                                s._state_pb_free_head = idx
                            else:
                                s._state_pb_free_next[
                                    s._state_pb_free_tail
                                ] = idx
                            s._state_pb_free_tail = idx
                            s._state_pb_free_next[idx] = 0
                            s._state_pb_count[tid] -= 1
                            if s._state_pb_count[tid] == 0:
                                s._state_pb_tail[tid] = 0
                        s._pending_pb_pop_valid[tid] = False
                        s._pending_pb_pop_count[tid] = 0

                # R_FV08: removed BGE_DEBUG after_pop + POST print() blocks
                # (print is forbidden in @update_ff). The _os_ff / _os_ff_pre
                # imports and _dbg_* trackers were also removed (only used by
                # these prints).

                # --- Apply pending DR pushes ---
                for i in range(s._cfg_decode_width):
                    if s._pending_dr_push_buf_valid[i]:
                        tid = s._pending_dr_push_buf_tid[i]
                        inst = s._pending_dr_push_buf_inst[i]
                        if (
                            s._state_dr_count[tid]
                            < s._cfg_decode_rename_buf_size
                        ):
                            idx = s._state_dr_free_head
                            if idx != 0:
                                s._state_dr_free_head = s._state_dr_free_next[
                                    idx
                                ]
                                s._state_dr_free_next[idx] = 0
                                if s._state_dr_free_head == 0:
                                    s._state_dr_free_tail = 0
                                s._state_dr_data[idx] = inst
                                s._state_dr_valid[idx] = True
                                s._state_dr_next[idx] = 0
                                if s._state_dr_count[tid] > 0:
                                    s._state_dr_next[s._state_dr_tail[tid]] = (
                                        idx
                                    )
                                else:
                                    s._state_dr_head[tid] = idx
                                s._state_dr_tail[tid] = idx
                                s._state_dr_count[tid] += 1
                        s._pending_dr_push_buf_valid[i] = False
                        s._pending_dr_push_buf_tid[i] = 0
                        s._pending_dr_push_buf_inst[i] = None

                # --- Process pending DR operations ---
                for tid in range(s._cfg_max_threads):
                    # Flush has highest priority
                    if s._pending_dr_flush_valid[tid]:
                        idx = s._state_dr_head[tid]
                        for _ in range(s._cfg_decode_rename_buf_size):
                            if idx == 0:
                                break
                            next_idx = s._state_dr_next[idx]
                            s._state_dr_data[idx] = None
                            s._state_dr_valid[idx] = False
                            s._state_dr_next[idx] = 0
                            if s._state_dr_free_tail == 0:
                                s._state_dr_free_head = idx
                            else:
                                s._state_dr_free_next[
                                    s._state_dr_free_tail
                                ] = idx
                            s._state_dr_free_tail = idx
                            s._state_dr_free_next[idx] = 0
                            idx = next_idx
                        s._state_dr_head[tid] = 0
                        s._state_dr_tail[tid] = 0
                        s._state_dr_count[tid] = 0
                        s._pending_dr_flush_valid[tid] = False
                        for i in range(s._cfg_decode_width):
                            if (
                                s._pending_dr_push_buf_valid[i]
                                and s._pending_dr_push_buf_tid[i] == tid
                            ):
                                s._pending_dr_push_buf_valid[i] = False
                                s._pending_dr_push_buf_tid[i] = 0
                                s._pending_dr_push_buf_inst[i] = None
                        s._pending_dr_pop_valid[tid] = False
                        s._pending_dr_pop_count[tid] = 0

                    # Pop — process both CalleeIfcCL pops (_pending_dr_pop_*)
                    # and @update_once drains (_pending_dr_drain_count) in one
                    # pass so both advance the head together.
                    total_pop = 0
                    if s._pending_dr_pop_valid[tid]:
                        total_pop += s._pending_dr_pop_count[tid]
                        s._pending_dr_pop_valid[tid] = False
                        s._pending_dr_pop_count[tid] = 0
                    total_pop += s._pending_dr_drain_count[tid]
                    s._pending_dr_drain_count[tid] = 0
                    if total_pop > 0:
                        for _di in range(s._cfg_decode_rename_buf_size):
                            if _di >= total_pop:
                                break
                            idx = s._state_dr_head[tid]
                            if idx == 0:
                                break
                            s._state_dr_data[idx] = None
                            s._state_dr_valid[idx] = False
                            s._state_dr_head[tid] = s._state_dr_next[idx]
                            s._state_dr_next[idx] = 0
                            if s._state_dr_free_tail == 0:
                                s._state_dr_free_head = idx
                            else:
                                s._state_dr_free_next[
                                    s._state_dr_free_tail
                                ] = idx
                            s._state_dr_free_tail = idx
                            s._state_dr_free_next[idx] = 0
                            s._state_dr_count[tid] -= 1
                            if s._state_dr_count[tid] == 0:
                                s._state_dr_tail[tid] = 0

                # D16 step 2: commit the want-0 continuity counter. Outside
                # the reset-stage arm so an increment raised in the same
                # window as a stage reset is never lost.
                # `_pending_perf_*` is written by up_dispatch; this is the
                # only place `_state_perf_*` moves besides the reset arm.
                s._state_perf_continuity_squashes += (
                    s._pending_perf_continuity_squashes
                )
                s._pending_perf_continuity_squashes = 0

        # Expose update blocks
        s.up_dispatch = up_dispatch
        s.up_decode = up_decode

        # ===================================================================
        # Public accessors (for external wiring / testing)
        # ===================================================================

        def get_perf():
            """Decode perf counters as a name->value dict (same accessor
            shape the BPU, Fetch and FTQ export; the TB reads it as
            `get_perf[<key>]`).

            `decode_continuity_squashes` (want 0): the number of times the
            ADR-0052 D16 step-2 stream-continuity check resteered the front
            at a pair (a, b) with b.pc != expected_next(a) — a class Fetch's
            assembly used to catch only at its single control-miss site, and
            is supposed to emit none of.
            """
            return {
                "decode_continuity_squashes": (
                    s._state_perf_continuity_squashes
                ),
            }

        s.get_perf = get_perf

        def get_status(tid):
            """Get per-thread decode status (reads next-state for same-cycle
            visibility)."""
            return s._next_decode_status[tid]

        s.get_status = get_status

        def get_preload_count(tid):
            """Get preload buffer occupancy for thread (committed state only)."""
            return s._state_pb_count[tid]

        s.get_preload_count = get_preload_count

        def get_dr_count(tid):
            """Get decode-to-rename buffer occupancy for thread (committed state only)."""
            return s._state_dr_count[tid]

        s.get_dr_count = get_dr_count

        # --- DR buffer status accessors ---

        def get_dr_tid_count(tid):
            """Per-thread count in DR buffer (committed state only)."""
            return s._state_dr_count[tid]

        s.get_dr_tid_count = get_dr_tid_count

        def get_dr_tid_not_empty(tid):
            """Per-thread has entries in DR buffer."""
            return s._state_dr_count[tid] > 0

        s.get_dr_tid_not_empty = get_dr_tid_not_empty

        def get_dr_tid_not_full(tid):
            """Per-thread has room in DR buffer."""
            return s._state_dr_count[tid] < s._cfg_decode_rename_buf_size

        s.get_dr_tid_not_full = get_dr_tid_not_full

        # --- Preload buffer status accessors ---

        def get_preload_not_full(tid):
            """Preload buffer has room for thread."""
            return s._state_pb_count[tid] < s._cfg_preload_buf_size

        s.get_preload_not_full = get_preload_not_full

        def get_preload_not_empty(tid):
            """Preload buffer has entries for thread."""
            return s._state_pb_count[tid] > 0

        s.get_preload_not_empty = get_preload_not_empty

        # Expose _pb_push_tail for testing (direct preload buffer push)
        s._pb_push_tail = _pb_push_tail

        # Expose the (D)-population and early-mispredict decision helpers for
        # testing.  Both are self-contained (no state mutation, no interface
        # calls): _populate_d_fields fills the (D) fields of a
        # DynInstFetchDecode and returns its BranchFlags; _check_early_mispredict
        # evaluates the §3.3 Case-1/Case-2 predicates against the caller's
        # squash/BPU-correction accumulators.  Exposing them lets a test assert
        # the DECISION directly, without round-tripping through the
        # preload-buffer / pull-model plumbing that the decision does not
        # depend on.
        s._populate_d_fields = _populate_d_fields
        s._check_early_mispredict = _check_early_mispredict

        # --- Pull model accessors ---

        def get_tid_sel():
            """Get the selected thread ID for this cycle (same-cycle visibility)."""
            return s._next_tid_sel

        s.get_tid_sel = get_tid_sel

        def get_tid_sel_valid():
            """Whether Decode is pulling this cycle (same-cycle visibility)."""
            return s._next_tid_sel_valid

        s.get_tid_sel_valid = get_tid_sel_valid

        def is_active():
            """Check if Decode stage is active (any thread Running/Squashing)."""
            for tid in range(s._cfg_max_threads):
                if s._next_decode_status[tid] in (
                    DecodeStatus.Running,
                    DecodeStatus.Squashing,
                ):
                    return True
            return False

        s.is_active = is_active

        def wrote_to_time_buffer():
            """Check activity flag (Spec Section 2.4)."""
            return s._next_wrote_to_time_buffer

        s.wrote_to_time_buffer = wrote_to_time_buffer

        def reset_stage():
            """Buffer a reset request for @update_ff processing."""
            s._pending_reset_stage = True

        s.reset_stage = reset_stage

        # ------------------------------------------------------------------
        # Constraints: order CalleeIfcCL methods before @update_once consumer
        # M(callee) < U(up_dispatch) ensures pending data is stored before
        # up_dispatch reads it.  No constraint needed for outgoing
        # CallerIfcCL calls — those happen inline within up_dispatch.
        # ------------------------------------------------------------------

        s.add_constraints(
            M(s.fetch_from) < U(up_dispatch),
            M(s.backward_ctrl) < U(up_dispatch),
            # NOTE: decode_squash_to_fetch and decode_drain_sel are
            # CallerIfcCL outputs (FetchCL owns the matching CalleeIfcCL).
            # Their M<U constraints belong in fetch_cl.py, not here.
            # Adding them here creates a cross-component U<U cycle:
            #   FetchCL.up_dispatch < DecodeCL.up_dispatch (via the
            #   CallerIfcCL constraint) AND DecodeCL.up_dispatch calls
            #   fetch_from which triggers FetchCL.up_dispatch.
            # NOTE: .rdy variants for fetch_from and backward_ctrl are
            # omitted because GenDAGPass propagates M(fetch_from.rdy) < U
            # through the CallerIfcCL wiring, creating U(FetchCL.up_dispatch)
            # < U(DecodeCL.up_dispatch) which cycles with the reverse
            # direction from FetchCL's decode_squash_to_fetch constraint.
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def line_trace(s):
        """Return a formatted string showing Decode per-thread status.

        Format: Decode:[T0:Running pb=3 dr=2] [T1:Idle pb=0 dr=0]
        """
        parts = []
        for tid in range(s._cfg_max_threads):
            status = s._next_decode_status[tid]
            pb_count = s._state_pb_count[tid]
            dr_count = s._state_dr_count[tid]
            parts.append(
                f"T{tid}:{_status_name[status]}:pb={pb_count}:dr={dr_count}"
            )
        return "Decode:[" + " ".join(parts) + "]"
