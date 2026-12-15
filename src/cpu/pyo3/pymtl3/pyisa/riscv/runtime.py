"""
Minimal runtime support for generated Python ISA code.

This is intentionally small and pure-Python so the generated code can be
py_compile'd without pulling in gem5's C++ runtime.
"""

from __future__ import annotations

from typing import (
    Optional,
    Tuple,
)

from .fp import (
    FFLAG_DZ,
    FFLAG_NV,
    FFLAG_NX,
    FFLAG_OF,
    FFLAG_UF,
    FS_MASK,
    FS_OFFSET,
    RM_RDN,
    RM_RMM,
    RM_RNE,
    RM_RTZ,
    RM_RUP,
    FPUStatus,
    _apply_rounding,
    _apply_rounding_mode,
    _detect_fp_exceptions,
    _f16_to_float,
    _f32_to_float,
    _f64_to_float,
    _float_to_f16,
    bits_to_float,
    bits_to_float16,
    bits_to_float32,
    bits_to_float64,
    defaultNaNF16UI,
    defaultNaNF32UI,
    defaultNaNF64UI,
    f16,
    f16_add,
    f16_classify,
    f16_div,
    f16_max,
    f16_min,
    f16_minm,
    f16_maxm,
    f16_mul,
    f16_mulAdd,
    f16_mulSub,
    f16_nmAdd,
    f16_nmSub,
    f16_roundToInt,
    f16_sqrt,
    f16_sub,
    f16_to_f32,
    f16_to_f64,
    f16_to_i32,
    f16_to_i64,
    f16_to_ui32,
    f16_to_ui64,
    f32,
    f32_add,
    f32_classify,
    f32_div,
    f32_max,
    f32_min,
    f32_minm,
    f32_maxm,
    f32_mul,
    f32_mulAdd,
    f32_mulSub,
    f32_nmAdd,
    f32_nmSub,
    f32_roundToInt,
    f32_sqrt,
    f32_sub,
    f32_to_f16,
    f32_to_f64,
    f32_to_i32,
    f32_to_i64,
    f32_to_ui32,
    f32_to_ui64,
    f64,
    f64_add,
    f64_classify,
    f64_div,
    f64_max,
    f64_min,
    f64_minm,
    f64_maxm,
    f64_mul,
    f64_mulAdd,
    f64_mulSub,
    f64_nmAdd,
    f64_nmSub,
    f64_roundToInt,
    f64_sqrt,
    f64_sub,
    f64_to_f16,
    f64_to_f32,
    f64_to_i32,
    f64_to_i64,
    f64_to_ui32,
    f64_to_ui64,
    effective_rm,
    f_to_int_rm,
    f_to_int_rtz,
    float16_to_bits,
    float32_to_bits,
    float64_to_bits,
    float_to_bits,
    float_to_bits_cvt,
    freg,
    i32_to_f16,
    i32_to_f32,
    i32_to_f64,
    i64_to_f16,
    i64_to_f32,
    i64_to_f64,
    int_to_float_cvt,
    isNaNF16UI,
    isNaNF32UI,
    isNaNF64UI,
    mask,
    softfloat_flag_inexact,
    softfloat_flag_infinite,
    softfloat_flag_invalid,
    softfloat_flag_overflow,
    softfloat_flag_underflow,
    ui32_to_f16,
    ui32_to_f32,
    ui32_to_f64,
    ui64_to_f16,
    ui64_to_f32,
    ui64_to_f64,
)

# Import from extracted modules
from .isa_config import VLEN
from .riscv_isa import RiscvISA
from .rvk import (
    _AES_INV_SBOX,
    _AES_RCON,
    _AES_SBOX,
    _SM4_SBOX,
    _aes_inv_rotword,
    _aes_inv_subbytes,
    _aes_inv_subbytes_64,
    _aes_invmixcolumn,
    _aes_invshiftrows_64,
    _aes_mixcolumn,
    _aes_mul2,
    _aes_mul3,
    _aes_mul9,
    _aes_mul11,
    _aes_mul13,
    _aes_mul14,
    _aes_rotword,
    _aes_shiftrows_64,
    _aes_subbytes,
    _aes_subbytes_64,
    _rvk_emu_aes32dsi,
    _rvk_emu_aes32dsmi,
    _rvk_emu_aes32esi,
    _rvk_emu_aes32esmi,
    _rvk_emu_aes64ds,
    _rvk_emu_aes64dsm,
    _rvk_emu_aes64es,
    _rvk_emu_aes64esm,
    _rvk_emu_aes64im,
    _rvk_emu_aes64ks1i,
    _rvk_emu_aes64ks2,
    _rvk_emu_brev8_32,
    _rvk_emu_brev8_64,
    _rvk_emu_grev_32,
    _rvk_emu_grev_64,
    _rvk_emu_sha256sig0,
    _rvk_emu_sha256sig1,
    _rvk_emu_sha256sum0,
    _rvk_emu_sha256sum1,
    _rvk_emu_sha512sig0,
    _rvk_emu_sha512sig0h,
    _rvk_emu_sha512sig0l,
    _rvk_emu_sha512sig1,
    _rvk_emu_sha512sig1h,
    _rvk_emu_sha512sig1l,
    _rvk_emu_sha512sum0,
    _rvk_emu_sha512sum0r,
    _rvk_emu_sha512sum1,
    _rvk_emu_sha512sum1r,
    _rvk_emu_sm3p0,
    _rvk_emu_sm3p1,
    _rvk_emu_sm4ed,
    _rvk_emu_sm4ks,
    _rvk_emu_unzip_32,
    _rvk_emu_xperm4_32,
    _rvk_emu_xperm4_64,
    _rvk_emu_xperm8_32,
    _rvk_emu_xperm8_64,
    _rvk_emu_zip_32,
    _sm4_F,
    _sm4_L,
    _sm4_L_prime,
    _sm4_tau,
)


def bits(x: int, hi: int, lo: int) -> int:
    """Extract bits from x, from hi down to lo (inclusive)."""
    if hi < lo:
        raise ValueError(f"hi({hi}) < lo({lo})")
    mask = (1 << (hi - lo + 1)) - 1
    return (int(x) >> lo) & mask


def sext(x: int, width: int) -> int:
    """Sign extend x from width bits to full integer."""
    x = int(x)
    if width <= 0:
        raise ValueError("width must be positive")
    sign_bit = 1 << (width - 1)
    return (x & (sign_bit - 1)) - (x & sign_bit)


def rvSelect(rv32_val, rv64_val, rv_type=None):
    """Select value based on RV32 or RV64 architecture.
    rv_type: 0/32 = RV32, 1/64 = RV64. Defaults to RV64 if not specified.
    MachInstWrapper stores rv_type as 64 (not 1), so both must be accepted.
    """
    # Default to RV64 for compatibility with generated code
    return rv64_val if (rv_type is None or rv_type in (1, 64)) else rv32_val


def rvSext(x: int, xlen: int = 64) -> int:
    """RISC-V sign extension helper - extends based on XLEN.

    Matches C++ implementation where rvSext returns int64_t:
    - For RV64: masks to 64 bits and returns as signed Python integer
    - For RV32: sign-extends from 32 bits to 64 bits

    Always returns a signed Python integer so that comparisons like
    `rvSext(Rs1_sd) < rvSext(Rs2_sd)` work correctly (matching C++
    int64_t comparison semantics).
    """
    if xlen == 32:
        x = int(x) & 0xFFFFFFFF
        if x & (1 << 31):
            return x - 0x100000000
        return x
    # For RV64: mask to 64 bits and interpret as signed
    return signed_dword(x)


def signed_byte(x: int) -> int:
    """Convert unsigned 8-bit value to Python signed integer (int8_t)."""
    x = int(x) & 0xFF
    if x & 0x80:
        return x - 0x100
    return x


def signed_half(x: int) -> int:
    """Convert unsigned 16-bit value to Python signed integer (int16_t)."""
    x = int(x) & 0xFFFF
    if x & 0x8000:
        return x - 0x10000
    return x


def signed_word(x: int) -> int:
    """Convert unsigned 32-bit value to Python signed integer (int32_t)."""
    x = int(x) & 0xFFFFFFFF
    if x & 0x80000000:
        return x - 0x100000000
    return x


def signed_dword(x: int) -> int:
    """Convert unsigned 64-bit value to Python signed integer (int64_t)."""
    x = int(x) & 0xFFFFFFFFFFFFFFFF
    if x & 0x8000000000000000:
        return x - 0x10000000000000000
    return x


def unsigned_byte(x: int) -> int:
    """Convert to unsigned 8-bit value (uint8_t).

    Masks the low 8 bits; also normalizes a negative two's-complement
    Python int to its unsigned bit pattern.
    """
    return int(x) & 0xFF


def unsigned_half(x: int) -> int:
    """Convert to unsigned 16-bit value (uint16_t)."""
    return int(x) & 0xFFFF


def unsigned_word(x: int) -> int:
    """Convert to unsigned 32-bit value (uint32_t)."""
    return int(x) & 0xFFFFFFFF


def unsigned_dword(x: int) -> int:
    """Convert to unsigned 64-bit value (uint64_t).

    Also normalizes a negative two's-complement Python int to its unsigned
    64-bit bit pattern (e.g. -0x8000 -> 0xffffffffffff8000), preserving the
    register-file unsigned-64 contract across the FL/CL boundary.
    """
    return int(x) & 0xFFFFFFFFFFFFFFFF


def zext(x: int, width: int) -> int:
    """Zero extend x to width bits."""
    mask = (1 << width) - 1
    return int(x) & mask


# Register accessor functions for operands
# These match the C++ macros/functions used in the original ISA


def StackPointerReg(machInst) -> int:
    """Return the stack pointer register index (x2)."""
    return 2


def ReturnAddrReg(machInst) -> int:
    """Return the return address register index (x1)."""
    return 1


def A0Reg(machInst) -> int:
    """Return the a0 register index (x10). V-5d: the
    fixed-register operand of the Cm_mv pair, in the
    StackPointerReg constant-field form."""
    return 10


def A1Reg(machInst) -> int:
    """Return the a1 register index (x11). V-5d: see
    A0Reg."""
    return 11


def insertBits(dest: int, hi: int, lo: int, value: int) -> int:
    """Insert value into dest at bits [hi:lo]."""
    width = hi - lo + 1
    mask = (1 << width) - 1
    value = value & mask
    dest = dest & ~(mask << lo)
    return dest | (value << lo)


def replaceBits(dest: int, hi: int, lo: int, value: int) -> int:
    """Alias for insertBits."""
    return insertBits(dest, hi, lo, value)


class Fault(Exception):
    """Base class for ISA faults."""

    pass


class NoFaultClass:
    """Represents no fault - returned when operation succeeds."""

    pass


# Singleton instance used for fault checks
NoFault = NoFaultClass()


class IllegalInstFault(Fault):
    def __init__(self, reason: str = "illegal instruction", machInst=None):
        super().__init__(reason)
        self.reason = reason
        self.machInst = machInst


class BreakpointFault(Fault):
    pass


class SyscallFault(Fault):
    def __init__(self, priv_mode=0, virtualized=False):
        super().__init__("syscall")
        self.priv_mode = priv_mode
        self.virtualized = virtualized


class VirtualInstFault(Fault):
    def __init__(self, reason="virtual instruction", machInst=None):
        super().__init__(reason)
        self.reason = reason
        self.machInst = machInst


class Panic(Exception):
    """Panic exception for unrecoverable errors."""

    pass


def panic_if(condition, message):
    """Raise Panic if condition is true."""
    if condition:
        raise Panic(message)


def warn(message):
    """Warning function - just print for now."""
    print(f"WARNING: {message}")


class MachInstWrapper:
    """Wrapper for machine instruction that provides additional attributes."""

    def __init__(self, value: int, rv_type: int = 64):
        self._value = int(value)
        self.rv_type = rv_type  # 32 for RV32, 64 for RV64
        # Runtime extension overrides - allows per-instance extension control
        self._extension_overrides = {}

    def enable_extension(self, name: str):
        """Enable an extension at runtime for this instruction instance.

        Args:
            name: Extension name (e.g., 'zcd', 'zcmp', 'v')
        """
        ext_name = name.lower()
        if not ext_name.startswith("enable_"):
            ext_name = f"enable_{ext_name}"
        self._extension_overrides[ext_name] = True

    def disable_extension(self, name: str):
        """Disable an extension at runtime for this instruction instance.

        Args:
            name: Extension name (e.g., 'zcd', 'zcmp', 'v')
        """
        ext_name = name.lower()
        if not ext_name.startswith("enable_"):
            ext_name = f"enable_{ext_name}"
        self._extension_overrides[ext_name] = False

    def reset_extensions(self):
        """Reset all runtime extension overrides to default."""
        self._extension_overrides.clear()

    def __int__(self):
        return self._value

    def __index__(self):
        return self._value

    def __and__(self, other):
        return self._value & other

    def __or__(self, other):
        return self._value | other

    def __xor__(self, other):
        return self._value ^ other

    def __lshift__(self, other):
        return self._value << other

    def __rshift__(self, other):
        return self._value >> other

    def __add__(self, other):
        return self._value + other

    def __sub__(self, other):
        return self._value - other

    def __mul__(self, other):
        return self._value * other

    def __eq__(self, other):
        return self._value == other

    def __ne__(self, other):
        return self._value != other

    def __lt__(self, other):
        return self._value < other

    def __le__(self, other):
        return self._value <= other

    def __gt__(self, other):
        return self._value > other

    def __ge__(self, other):
        return self._value >= other

    def __hash__(self):
        return hash(self._value)

    def __getattr__(self, name: str):
        # Return default values for extension enable flags
        # This allows the decoder to check for extensions without
        # requiring them to be explicitly set
        if name.startswith("enable_"):
            # Check runtime overrides first
            if name in self._extension_overrides:
                return self._extension_overrides[name]

            # Return True for standard extensions that are commonly supported
            # This ensures compressed FP double instructions and other common
            # extensions decode correctly by default
            enabled_extensions = {
                # Note: enable_zcd and enable_zcmp are mutually exclusive
                # as they share the same encoding space. We enable zcd by
                # default for standard RISC-V tests.
                "enable_zcd",  # Compressed FP double (Zcd)
                "enable_f",  # Single-precision FP
                "enable_d",  # Double-precision FP
                "enable_zfh",  # Half-precision FP
                "enable_m",  # Integer multiplication/division
                "enable_a",  # Atomic instructions
                "enable_c",  # Compressed instructions
                "enable_zcb",  # Compressed bit manipulation
                "enable_zba",  # Bit manipulation (address generation)
                "enable_zbb",  # Bit manipulation (basic)
                "enable_zbc",  # Bit manipulation (carry-less multiply)
                "enable_zbs",  # Bit manipulation (single bit)
                "enable_zicbom",  # Cache management (block operations)
                "enable_zicboz",  # Cache management (zero)
                "enable_zicntr",  # Counters
                "enable_zicsr",  # CSR instructions
                "enable_zifencei",  # Fence instructions
                "enable_zihintpause",  # Pause hint
                "enable_zihpm",  # Hardware performance monitors
                "enable_v",  # Vector extension
                "enable_zve32x",  # Vector embedded 32-bit
                "enable_zve64x",  # Vector embedded 64-bit
                "enable_zvfh",  # Vector FP16
                "enable_zvfhmin",  # Vector FP16 minimal
                "enable_zvkned",  # Vector AES
                "enable_zvknhb",  # Vector SHA-256/SHA-512
                "enable_zvkg",  # Vector GHASH
                "enable_zvksh",  # Vector SM3
                "enable_zvksed",  # Vector SM4
                "enable_zbk",  # Bit manipulation for crypto
                "enable_zbkb",  # Bit manipulation for crypto (basic)
                "enable_zbkc",  # Bit manipulation for crypto (carry-less)
                "enable_zbkx",  # Bit manipulation for crypto (crossbar)
                "enable_zkn",  # NIST crypto suite
                "enable_zknd",  # NIST AES decryption
                "enable_zkne",  # NIST AES encryption
                "enable_zknh",  # NIST SHA-2
                "enable_zks",  # ShangMi crypto suite
                "enable_zksed",  # SM4 encryption/decryption
                "enable_zksh",  # SM3 hash
                "enable_zkr",  # Entropy source
                "enable_zkt",  # Crypto constant-time hints
                "enable_sstc",  # Supervisor-mode timer/counter
                "enable_svadu",  # Address translation dirty/update
                "enable_svnapot",  # NAPOT translation contiguous
                "enable_svpbmt",  # Page-based memory types
                "enable_h",  # Hypervisor extension
            }
            return name.lower() in enabled_extensions
        raise AttributeError(
            f"'{type(self).__name__}' object has no attribute '{name}'"
        )


from collections import namedtuple

BranchFlags = namedtuple(
    "BranchFlags",
    [
        "isBranch",
        "isCall",
        "isReturn",
        "isCondControl",
        "isUncondControl",
        "isDirectControl",
        "isIndirectControl",
    ],
)
BranchFlags.__new__.__defaults__ = (False,) * 7


class Instruction:
    """
    Base instruction object produced by the generator.
    """

    mnemonic: str
    machInst: MachInstWrapper

    # Instruction flags (matching gem5's StaticInst::Flags)
    # These are class-level defaults; instances can override
    IsCall: bool = False
    IsReturn: bool = False
    IsBranch: bool = False
    IsJump: bool = False
    IsLoad: bool = False
    IsStore: bool = False
    IsFloating: bool = False
    IsVector: bool = False
    IsInteger: bool = False
    IsDirectControl: bool = False
    IsIndirectControl: bool = False
    IsCondControl: bool = False
    IsUncondControl: bool = False
    IsSerializeBefore: bool = False
    IsSerializeAfter: bool = False
    IsNonSpeculative: bool = False
    IsSquashAfter: bool = False
    IsBarrier: bool = False
    IsQuiesce: bool = False
    IsIprAccess: bool = False
    IsMemRef: bool = False
    IsAtomic: bool = False

    # Operation class for FU selection (set by generated subclasses)
    opClass: str = "No_OpClass"

    # R6: raw FP-register read marker. When True, the instruction's FP
    # source is a raw bit transfer (FMV.X family) and FUPool operand
    # preparation must NOT apply D8 NaN-box unboxing to it. Defaults OFF
    # for every instruction; ReadOperand stamps it True at execute time
    # for the FMV.X classes (class identity, not mnemonic matching).
    fp_raw_read: bool = False

    # Register operand counts (set by generated subclasses)
    numSrcRegs: int = 0
    numDestRegs: int = 0

    # Register index spec strings for runtime resolution
    # These are lists of strings like 'RS1', 'RD', 'RP1 + 8', etc.
    # that can be evaluated to get the architectural register index.
    srcRegSpecs: list = []
    destRegSpecs: list = []

    # Per-class constants and execution-populated fields, declared here
    # so every instruction instance carries them. The generated
    # subclasses assign the per-class values (category, and the
    # opClass/numSrcRegs/Is* overrides above) in their __init__ rather
    # than redeclaring class attributes; the phased bodies populate
    # the execution fields (imm, csr_num, ...) during compute().
    category: str = ''
    imm: int = 0
    csr_num: int = 0
    csr_write_valid: bool = False
    fence_pred: int = 0
    fence_succ: int = 0
    amo_op: str = ''
    fm: int = 0
    old_vl: int = 0
    old_vtype: int = 0
    mem_size: int = 0

    def __init__(self, mnemonic: str, machInst: int, rv_type: int = 1):
        # Note: rv_type=1 means RV32 in gem5's encoding
        self.mnemonic = mnemonic
        self.machInst = MachInstWrapper(machInst, rv_type)

    def execute(self, xc: ExecContext | None = None, trace_data=None):
        raise NotImplementedError(
            f"execute() not implemented for {self.mnemonic}"
        )

    def execute_phased(self, xc: ExecContext | None = None, trace_data=None):
        """Execute using three-phase decomposition.

        Delegates to the module-level execute_phased() function in
        phase_executor.py, which dispatches based on the instruction's
        category attribute.
        """
        from .phase_executor import execute_phased as _execute_phased

        return _execute_phased(self, xc, trace_data)

    def disassemble(self) -> str:
        return self.mnemonic

    def is_call(self) -> bool:
        """Check if this instruction is a function call."""
        return self.IsCall

    def is_return(self) -> bool:
        """Check if this instruction is a function return."""
        return self.IsReturn

    def is_branch(self) -> bool:
        """Check if this instruction is a branch."""
        return self.IsBranch

    def is_jump(self) -> bool:
        """Check if this instruction is a jump."""
        return self.IsJump

    def is_load(self) -> bool:
        """Check if this instruction is a load."""
        return self.IsLoad

    def is_store(self) -> bool:
        """Check if this instruction is a store."""
        return self.IsStore

    def get_src_reg_idx(self, i: int) -> int:
        """Return the architectural register index for source operand i.

        Resolves the srcRegSpecs string at runtime using the machInst
        bitfield functions.
        """
        spec = self.srcRegSpecs[i]
        return self._resolve_reg_spec(spec)

    def get_dest_reg_idx(self, i: int) -> int:
        """Return the architectural register index for destination operand i.

        Resolves the destRegSpecs string at runtime using the machInst
        bitfield functions.
        """
        spec = self.destRegSpecs[i]
        return self._resolve_reg_spec(spec)

    def _resolve_reg_spec(self, spec: str) -> int:
        """Resolve a register spec string to an architectural register index.

        The spec can be:
        - A simple bitfield name like 'RS1', 'RD'
        - A numeric string like '2' (for fixed register indices)
        - An expression like 'RP1 + 8'
        - Special register names like 'StackPointerReg', 'ReturnAddrReg'

        Bitfield names are resolved by calling them as functions with
        self.machInst as the argument (e.g., RS1(self.machInst)).
        Special register names are resolved to their constant values.
        """
        if spec.isdigit():
            return int(spec)
        # Hardcode special register names that resolve to constants
        _SPECIAL_REGS = {
            "StackPointerReg": 2,
            "ReturnAddrReg": 1,
            "A0Reg": 10,
            "A1Reg": 11,
        }
        if spec in _SPECIAL_REGS:
            return _SPECIAL_REGS[spec]
        # Get the globals from the module where the generated class lives
        # (isa_header.py), which has all bitfield functions imported.
        import re
        import sys

        module = sys.modules.get(type(self).__module__, None)
        globs = vars(module) if module else {}
        # Replace identifier names (including mixed-case like StackPointerReg)
        # with function calls: RS1 -> RS1(machInst), StackPointerReg -> StackPointerReg(machInst)
        # But skip identifiers that are in _SPECIAL_REGS (already handled above)
        ident_pattern = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\b")

        def _replace_ident(m):
            name = m.group(1)
            if name in _SPECIAL_REGS:
                return str(_SPECIAL_REGS[name])
            return f"{name}(machInst)"

        expr = ident_pattern.sub(_replace_ident, spec)
        return int(eval(expr, globs, {"machInst": self.machInst}))


class InstructionWithExecute(Instruction):
    """Base for instructions with actual execute code."""

    def __init__(
        self, mnemonic: str, machInst: int, rv_type: int = 1, exec_code=None
    ):
        # Note: rv_type=1 means RV32 in gem5's encoding
        super().__init__(mnemonic, machInst, rv_type)
        self._exec_code = exec_code


class AbstractExecContext:
    """
    Abstract execution context interface expected by generated RISC-V code.

    Downstream can provide a real implementation; this exists so the generated
    code can run/compile without gem5's C++ runtime.
    """

    # Register access
    def get_int_reg(self, idx: int) -> int:
        raise NotImplementedError

    def set_int_reg(self, idx: int, value: int) -> None:
        raise NotImplementedError

    def get_float_reg(self, idx: int) -> int:
        raise NotImplementedError

    def set_float_reg(self, idx: int, value: int) -> None:
        raise NotImplementedError

    def get_vec_reg(self, idx: int) -> bytes:
        raise NotImplementedError

    def set_vec_reg(self, idx: int, value: bytes) -> None:
        raise NotImplementedError

    # Memory access
    def mem_read(self, addr: int, size: int) -> int:
        """Read size bytes from addr, return as integer."""
        raise NotImplementedError

    def mem_write(self, addr: int, size: int, value: int) -> None:
        """Write size bytes of value to addr."""
        raise NotImplementedError

    def mem_read_int(self, addr: int, size: int, signed: bool = False) -> int:
        """Read integer from memory with proper sign extension."""
        data = self.mem_read(addr, size)
        if signed:
            return sext(data, size * 8)
        return data

    # PC access
    def get_pc(self) -> int:
        raise NotImplementedError

    def set_pc(self, pc: int) -> None:
        raise NotImplementedError

    def get_npc(self) -> int:
        raise NotImplementedError

    def set_npc(self, npc: int) -> None:
        raise NotImplementedError

    # CSR access
    def read_csr(self, csr: int) -> int:
        raise NotImplementedError

    def write_csr(self, csr: int, value: int) -> None:
        raise NotImplementedError

    # Misc state
    def get_vl(self) -> int:
        raise NotImplementedError

    def get_vtype(self) -> int:
        raise NotImplementedError

    def get_vlenb(self) -> int:
        raise NotImplementedError

    def tcBase(self):
        """Return thread context base - for compatibility."""
        return self

    def pcState(self, new_state=None):
        """Get or set PC state."""
        if new_state is None:
            return self.get_pc()
        self.set_pc(new_state)


def make_shared_fault(fault_class, *args, **kwargs):
    """Create a fault instance (replacing C++ std::make_shared)."""
    return fault_class(*args, **kwargs)


class Addr:
    """Address type for memory operations."""

    def __init__(self, value: int):
        self.value = int(value) & ((1 << 64) - 1)

    def __int__(self):
        return self.value

    def __add__(self, other):
        return Addr(self.value + int(other))

    def __sub__(self, other):
        return Addr(self.value - int(other))


# Convenience type aliases matching C++ types
int8_t = int
int16_t = int
int32_t = int
int64_t = int
uint8_t = int
uint16_t = int
uint32_t = int
uint64_t = int


# FPU status update function
def updateFPUStatus(xc, machInst, set_dirty):
    """
    Check and update FPU status in mstatus register.

    Args:
        xc: Execution context
        machInst: Machine instruction
        set_dirty: If True, set FPU state to DIRTY

    Returns:
        NoFault or IllegalInstFault if FPU is disabled
    """
    # Read mstatus register
    try:
        status = xc.read_csr(RiscvISA.MISCREG_STATUS)
    except (NotImplementedError, AttributeError):
        # If CSR not implemented, assume FPU is enabled
        return NoFault

    # Extract FS field (bits [14:13])
    fs = (status >> FS_OFFSET) & 0x3

    # Check if FPU is off
    if fs == FPUStatus.OFF:
        return IllegalInstFault("FPU is off", machInst)

    # Set dirty flag if requested
    if set_dirty:
        # Set FS to DIRTY (3)
        status = (status & ~FS_MASK) | (FPUStatus.DIRTY << FS_OFFSET)
        try:
            xc.write_csr(RiscvISA.MISCREG_STATUS, status)
        except (NotImplementedError, AttributeError):
            pass  # Ignore if CSR write not implemented

    return NoFault


# Virtualization helper stub
def virtualizationEnabled(xc):
    """Check if virtualization is enabled."""
    return False


# Set V (virtualization) mode stub
def setV(xc):
    """Set virtualization mode."""
    pass


# Division and remainder helper functions
def div(a: int, b: int) -> int:
    """Signed division with overflow handling.
    Returns -1 on division by zero.
    Returns a on overflow (INT_MIN / -1).
    """
    if b == 0:
        return -1
    # Check for overflow: INT64_MIN / -1
    if a == -(1 << 63) and b == -1:
        return a
    # RISC-V signed division truncates toward zero (q = trunc(a/b))
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return q


def divu(a: int, b: int, width: int = 64) -> int:
    """Unsigned division.
    Returns ~0 on division by zero.
    """
    mask = (1 << width) - 1
    if (b & mask) == 0:
        return mask
    return (a & mask) // (b & mask)


def rem(a: int, b: int) -> int:
    """Signed remainder.
    Returns a on division by zero.
    Returns 0 on overflow (INT_MIN % -1).
    """
    if b == 0:
        return a
    # Check for overflow: INT64_MIN % -1
    if a == -(1 << 63) and b == -1:
        return 0
    # RISC-V remainder: truncating quotient q, then r = a - q*b
    # (r carries the sign of the dividend)
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return a - q * b


def remu(a: int, b: int, width: int = 64) -> int:
    """Unsigned remainder.
    Returns a on division by zero.
    """
    mask = (1 << width) - 1
    if (b & mask) == 0:
        return a & mask
    return (a & mask) % (b & mask)


def mulh(a: int, b: int) -> int:
    """Signed high-half multiply (MULH).
    Returns bits [127:64] of the 128-bit signed product.
    """
    return (signed_dword(a) * signed_dword(b)) >> 64 & 0xFFFFFFFFFFFFFFFF


def mulhu(a: int, b: int) -> int:
    """Unsigned high-half multiply (MULHU).
    Returns bits [127:64] of the 128-bit unsigned product.
    """
    mask = 0xFFFFFFFFFFFFFFFF
    return ((a & mask) * (b & mask)) >> 64 & mask


def mulhsu(a: int, b: int) -> int:
    """Signed-unsigned high-half multiply (MULHSU).
    Returns bits [127:64] of the 128-bit signed x unsigned product.
    """
    mask = 0xFFFFFFFFFFFFFFFF
    return (signed_dword(a) * (b & mask)) >> 64 & mask


def elem_mask(v0, ei):
    """Check if element ei is active (mask bit is 1).

    Args:
        v0: Mask register value (v0)
        ei: Element index

    Returns:
        True if the element should be processed (mask bit is 1)
    """
    return bool((v0 >> ei) & 1)


def read_vec_element(vec_reg, ei, sew):
    """Read an element from a vector register.

    Args:
        vec_reg: Vector register value (bytes or int)
        ei: Element index
        sew: Selected element width in bits

    Returns:
        Element value as integer
    """
    if isinstance(vec_reg, bytes):
        # Extract from bytes
        byte_offset = ei * (sew // 8)
        value = 0
        for i in range(sew // 8):
            if byte_offset + i < len(vec_reg):
                value |= vec_reg[byte_offset + i] << (8 * i)
        return value
    elif isinstance(vec_reg, int):
        # Extract from integer
        shift = ei * sew
        mask = (1 << sew) - 1
        return (vec_reg >> shift) & mask
    return 0


def write_vec_element(vec_reg, ei, sew, value):
    """Write an element to a vector register.

    Args:
        vec_reg: Vector register value (list or bytearray for mutability)
        ei: Element index
        sew: Selected element width in bits
        value: Value to write

    Returns:
        Modified vector register value
    """
    if isinstance(vec_reg, (list, bytearray)):
        byte_offset = ei * (sew // 8)
        for i in range(sew // 8):
            if byte_offset + i < len(vec_reg):
                vec_reg[byte_offset + i] = (value >> (8 * i)) & 0xFF
        return vec_reg
    elif isinstance(vec_reg, int):
        shift = ei * sew
        mask = (1 << sew) - 1
        return (vec_reg & ~(mask << shift)) | ((value & mask) << shift)
    return vec_reg


class ExecContext:
    """Full execution context implementation for generated RISC-V code."""

    def __init__(self, isa=None):
        if isa is None:
            isa = RiscvISA(RV64)
        self.isa = isa
        # Initialize vector registers with size from VLENB CSR if needed
        vlenb = isa.read_misc_reg(RiscvISA.MISCREG_VLENB)
        if len(isa.vec_regs[0]) != vlenb:
            isa.vec_regs = [bytes(vlenb) for _ in range(32)]

    def get_int_reg(self, idx: int) -> int:
        """Read integer register."""
        if idx == 0:
            return 0
        return self.isa.int_regs[idx] & 0xFFFFFFFFFFFFFFFF

    def set_int_reg(self, idx: int, value: int) -> None:
        """Write integer register."""
        if idx != 0:
            self.isa.int_regs[idx] = value & 0xFFFFFFFFFFFFFFFF

    def get_float_reg(self, idx: int) -> int:
        """Read float register as raw bit pattern (integer).

        This matches the RiscvISA interface which stores float registers
        as integer bit patterns.
        """
        import struct

        val = self.isa.float_regs[idx]
        return struct.unpack(">Q", struct.pack(">d", val))[0]

    def set_float_reg(self, idx: int, value) -> None:
        """Write float register.

        Accepts either a float value or an integer bit pattern.
        """
        import struct

        if isinstance(value, int):
            # Convert bit pattern to float
            self.isa.float_regs[idx] = struct.unpack(
                ">d", struct.pack(">Q", value)
            )[0]
        else:
            self.isa.float_regs[idx] = float(value)

    def get_float_reg_bits(self, idx: int) -> int:
        """Read float register as raw bit pattern (integer)."""
        import struct

        val = self.isa.float_regs[idx]
        return struct.unpack(">Q", struct.pack(">d", val))[0]

    def set_float_reg_bits(self, idx: int, bits: int) -> None:
        """Write float register from raw bit pattern (integer)."""
        import struct

        self.isa.float_regs[idx] = struct.unpack(
            ">d", struct.pack(">Q", bits)
        )[0]

    def get_vec_reg(self, idx: int) -> bytes:
        """Read vector register."""
        return self.isa.vec_regs[idx]

    def get_vreg(self, idx: int) -> bytes:
        """Read vector register (alias for get_vec_reg).

        Used by vector mask operations to access the mask register v0.
        """
        return self.get_vec_reg(idx)

    def set_vec_reg(self, idx: int, value: bytes) -> None:
        """Write vector register."""
        self.isa.vec_regs[idx] = value

    def read_vec_element(self, idx: int, ei: int, sew: int):
        """Read element ei from vector register idx.

        Args:
            idx: Vector register index
            ei: Element index within the register
            sew: Selected element width in bits

        Returns:
            Element value as integer
        """
        vec_reg = self.get_vec_reg(idx)
        if isinstance(vec_reg, bytes):
            if sew == 1:
                # Mask bit - stored as single bits in bytes
                bit_offset = ei
                byte_idx = bit_offset // 8
                bit_idx = bit_offset % 8
                if byte_idx < len(vec_reg):
                    return (vec_reg[byte_idx] >> bit_idx) & 1
                return 0
            else:
                byte_offset = ei * (sew // 8)
                value = 0
                for i in range(sew // 8):
                    if byte_offset + i < len(vec_reg):
                        value |= vec_reg[byte_offset + i] << (8 * i)
                return value
        elif isinstance(vec_reg, int):
            shift = ei * sew
            mask = (1 << sew) - 1
            return (vec_reg >> shift) & mask
        return 0

    def write_vec_element(self, idx: int, ei: int, sew: int, value: int):
        """Write element to vector register.

        Args:
            idx: Vector register index
            ei: Element index within the register
            sew: Selected element width in bits
            value: Value to write
        """
        vec_reg = self.get_vec_reg(idx)
        if isinstance(vec_reg, bytes):
            # Convert to bytearray for mutability
            vec_reg = bytearray(vec_reg)
            if sew == 1:
                # Mask bit - stored as single bits in bytes
                bit_offset = ei
                byte_idx = bit_offset // 8
                bit_idx = bit_offset % 8
                if byte_idx < len(vec_reg):
                    if value & 1:
                        vec_reg[byte_idx] |= 1 << bit_idx
                    else:
                        vec_reg[byte_idx] &= ~(1 << bit_idx)
            else:
                byte_offset = ei * (sew // 8)
                for i in range(sew // 8):
                    if byte_offset + i < len(vec_reg):
                        vec_reg[byte_offset + i] = (value >> (8 * i)) & 0xFF
            self.set_vec_reg(idx, bytes(vec_reg))
        elif isinstance(vec_reg, int):
            shift = ei * sew
            mask = (1 << sew) - 1
            new_val = (vec_reg & ~(mask << shift)) | ((value & mask) << shift)
            # Convert back to bytes for storage
            byte_len = (new_val.bit_length() + 7) // 8
            byte_len = max(
                byte_len, 16
            )  # Minimum 16 bytes for vector register
            self.set_vec_reg(idx, new_val.to_bytes(byte_len, "little"))

    def vec_elem_active(
        self, ei: int, vm: int, v0_mask_reg: bytes = None
    ) -> bool:
        """Check if a vector element is active based on mask settings.

        Args:
            ei: Element index
            vm: Vector mask bit from vtype (0=masked, 1=unmasked)
            v0_mask_reg: v0 register bytes for mask vector (required when vm=0)

        Returns:
            True if element is active (should be processed)
        """
        # If vm=1, all elements are active (unmasked)
        if vm == 1:
            return True

        # If vm=0, check the mask vector (v0)
        if v0_mask_reg is None:
            # No mask register provided - default to active
            return True

        # Check bit ei in v0 mask register
        byte_idx = ei // 8
        bit_idx = ei % 8
        if byte_idx < len(v0_mask_reg):
            return ((v0_mask_reg[byte_idx] >> bit_idx) & 1) != 0
        return False

    def mem_read(self, addr: int, size: int) -> int:
        """Read memory."""
        value = 0
        for i in range(size):
            value |= self.isa.memory.get(addr + i, 0) << (8 * i)
        return value

    def mem_write(self, addr: int, size: int, value: int) -> None:
        """Write memory.

        Also clears any LR reservation on the same cache line (64-byte aligned).
        """
        for i in range(size):
            self.isa.memory[addr + i] = (value >> (8 * i)) & 0xFF
        # Clear LR reservation if writing to the same cache line
        if self.isa.lr_reservation is not None:
            cache_line = addr & ~0x3F
            if cache_line == self.isa.lr_reservation:
                self.isa.lr_reservation = None

    def read_memory(self, addr: int, size: int) -> int:
        """Read memory (alias for mem_read)."""
        return self.mem_read(addr, size)

    def write_memory(self, addr: int, size: int, value: int) -> None:
        """Write memory (alias for mem_write)."""
        self.mem_write(addr, size, value)

    def load_reserved(self, addr: int, size: int) -> int:
        """Load with reservation (LR instruction).

        Reads memory and sets a reservation on the address.
        Any store to the same cache line (typically 64 bytes) will clear the reservation.

        Args:
            addr: Memory address
            size: Size in bytes (4 for lr.w, 8 for lr.d)

        Returns:
            Value read from memory
        """
        # Read the value
        value = self.mem_read(addr, size)
        # Set reservation on the cache line (aligned to 64 bytes)
        cache_line = addr & ~0x3F
        self.isa.lr_reservation = cache_line
        return value

    def store_conditional(self, addr: int, size: int, value: int) -> bool:
        """Store conditional (SC instruction).

        Stores only if the reservation is still valid.
        RISC-V convention: returns 0 on success, 1 on failure (handled by caller).

        Args:
            addr: Memory address
            size: Size in bytes (4 for sc.w, 8 for sc.d)
            value: Value to store

        Returns:
            True if store succeeded, False otherwise
        """
        # Check if reservation is valid for this cache line
        cache_line = addr & ~0x3F
        if self.isa.lr_reservation == cache_line:
            # Reservation valid, perform the store
            self.mem_write(addr, size, value)
            # Clear the reservation
            self.isa.lr_reservation = None
            return True
        # Reservation lost, store fails
        return False

    def atomic_rmw(self, addr: int, size: int, value: int, op: str) -> int:
        """Atomic read-modify-write operation.

        Performs atomic RMW operation. In Python (single-threaded with GIL),
        this is naturally atomic at the bytecode level.

        Args:
            addr: Memory address
            size: Size in bytes (4 or 8)
            value: New value for the operation
            op: Operation name ('add', 'swap', 'xor', 'or', 'and', 'min', 'max', 'minu', 'maxu')

        Returns:
            Original value before modification
        """
        # Read original value
        old_val = self.mem_read(addr, size)

        # Sign-extend for signed operations
        if size == 4:
            old_val_signed = old_val & 0xFFFFFFFF
            if old_val_signed & 0x80000000:
                old_val_signed |= ~0xFFFFFFFF
            value_signed = value & 0xFFFFFFFF
            if value_signed & 0x80000000:
                value_signed |= ~0xFFFFFFFF
        else:
            # Sign-extend 64-bit operands so Python's arbitrary-precision
            # comparison treats bit-63-set values as negative (two's complement).
            old_val_signed = old_val & 0xFFFFFFFFFFFFFFFF
            if old_val_signed & 0x8000000000000000:
                old_val_signed |= ~0xFFFFFFFFFFFFFFFF
            value_signed = value & 0xFFFFFFFFFFFFFFFF
            if value_signed & 0x8000000000000000:
                value_signed |= ~0xFFFFFFFFFFFFFFFF

        # Compute new value based on operation
        if op == "add":
            new_val = old_val_signed + value_signed
        elif op == "swap":
            new_val = value
        elif op == "xor":
            new_val = old_val ^ value
        elif op == "or":
            new_val = old_val | value
        elif op == "and":
            new_val = old_val & value
        elif op == "min":
            new_val = (
                old_val_signed
                if old_val_signed < value_signed
                else value_signed
            )
        elif op == "max":
            new_val = (
                old_val_signed
                if old_val_signed > value_signed
                else value_signed
            )
        elif op == "minu":
            new_val = old_val if old_val < value else value
        elif op == "maxu":
            new_val = old_val if old_val > value else value
        else:
            raise ValueError(f"Unknown AMO operation: {op}")

        # Write new value (also clears any LR reservation on this cache line)
        self.mem_write(addr, size, new_val)
        cache_line = addr & ~0x3F
        if self.isa.lr_reservation == cache_line:
            self.isa.lr_reservation = None

        return old_val

    def read_misc_reg(self, idx):
        """Read misc register."""
        return self.isa.read_misc_reg(idx)

    def write_misc_reg(self, idx, value):
        """Write misc register."""
        self.isa.write_misc_reg(idx, value)

    # Aliases for C++ API compatibility
    readMiscReg = read_misc_reg
    writeMiscReg = write_misc_reg
    setMiscReg = write_misc_reg

    def read_csr(self, csr: int) -> int:
        """Read CSR with validation."""
        return self.isa.read_csr_validated(csr)

    def write_csr(self, csr: int, value: int) -> None:
        """Write CSR with validation."""
        self.isa.write_csr_validated(csr, value)

    def tcBase(self):
        """Return thread context base (for C++ API compatibility)."""
        return self

    def getIsaPtr(self):
        """Return ISA pointer (for C++ API compatibility)."""
        return self.isa

    def getCpuPtr(self):
        """Return CPU pointer (for C++ API compatibility)."""
        return self

    def threadId(self):
        """Return thread ID (for C++ API compatibility)."""
        return 0

    def getMMUPtr(self):
        """Return MMU pointer (for C++ API compatibility)."""
        return None

    def quiesce(self):
        """Quiesce the CPU (for WFI instruction compatibility)."""
        pass

    def pcState(self):
        """Return PC state object with .pc and .npc attributes."""

        class PCState:
            def __init__(self, pc, npc):
                self.pc = pc
                self.npc = npc

        return PCState(self.isa.pc, self.get_npc())

    def enableSmrnmi(self):
        """Check if Smrnmi extension is enabled (for C++ API compatibility)."""
        return False

    def resumeOnPending(self):
        """Check if CPU resumes on pending interrupts (for C++ API compatibility)."""
        return False

    def demapPage(self, addr, asid):
        """Demap a page from the TLB (for C++ API compatibility)."""
        pass

    def get_vl(self):
        """Get vector length."""
        return self.isa.get_vl()

    def set_vl(self, value):
        """Set vector length."""
        self.isa.set_vl(value)

    def get_vtype(self):
        """Get vector type."""
        return self.isa.get_vtype()

    def set_vtype(self, value):
        """Set vector type."""
        self.isa.set_vtype(value)

    def get_vlenb(self):
        """Get vector register length in bytes (VLENB)."""
        return self.isa.read_misc_reg(RiscvISA.MISCREG_VLENB)

    def set_vlenb(self, value):
        """Set vector register length in bytes (VLENB) and resize registers.

        Args:
            value: New VLENB value (must be power of 2, >= 16)
        """
        # Ensure minimum 16 bytes and power of 2
        value = max(value, 16)
        # Round up to next power of 2 if not already
        if value & (value - 1):
            value = 1 << (value - 1).bit_length()
        self.isa.write_misc_reg(RiscvISA.MISCREG_VLENB, value)
        # Resize existing vector registers
        new_regs = []
        for reg in self.isa.vec_regs:
            if len(reg) < value:
                # Extend with zeros
                new_regs.append(reg + bytes(value - len(reg)))
            else:
                # Truncate
                new_regs.append(reg[:value])
        self.isa.vec_regs = new_regs

    def get_pc(self):
        """Get program counter."""
        return self.isa.pc

    def set_pc(self, value):
        """Set program counter."""
        self.isa.pc = value & 0xFFFFFFFFFFFFFFFF

    def get_npc(self):
        """Get next program counter."""
        return self.isa.pc + 4

    def set_npc(self, value):
        """Set next program counter."""
        self.isa.pc = value & 0xFFFFFFFFFFFFFFFF

    def get_fcsr(self):
        """Get floating-point control and status register (fcsr)."""
        frm = self.isa.get_frm()
        fflags = self.isa.get_fflags()
        return (frm << 5) | fflags

    def set_fcsr(self, value):
        """Set floating-point control and status register (fcsr)."""
        self.isa.set_frm((value >> 5) & 0x7)
        self.isa._csrs[self.isa.CSR_FFLAGS] = value & 0x1F

    def fp_operation(self, op, a_bits, b_bits=None, c_bits=None, is_f32=True):
        """Perform floating-point operation and update fflags CSR.

        Args:
            op: Operation type ('add', 'sub', 'mul', 'div', 'sqrt', 'fma')
            a_bits, b_bits, c_bits: Input values as raw bits
            is_f32: True for f32, False for f64

        Returns:
            Result as raw bits
        """
        import math

        # Convert bits to float
        if is_f32:
            fa = _f32_bits_to_float(a_bits)
            fb = _f32_bits_to_float(b_bits) if b_bits is not None else None
            fc = _f32_bits_to_float(c_bits) if c_bits is not None else None
        else:
            fa = _f64_bits_to_float(a_bits)
            fb = _f64_bits_to_float(b_bits) if b_bits is not None else None
            fc = _f64_bits_to_float(c_bits) if c_bits is not None else None

        flags = 0
        result = 0.0

        # Check for NaN inputs (always produces NaN)
        if is_f32:
            a_nan = isNaNF32UI(a_bits)
            b_nan = isNaNF32UI(b_bits) if b_bits is not None else False
            c_nan = isNaNF32UI(c_bits) if c_bits is not None else False
        else:
            a_nan = isNaNF64UI(a_bits)
            b_nan = isNaNF64UI(b_bits) if b_bits is not None else False
            c_nan = isNaNF64UI(c_bits) if c_bits is not None else False

        if a_nan or b_nan or c_nan:
            # Propagate NaN
            if a_nan:
                result = fa
            elif b_nan:
                result = fb
            else:
                result = fc
        elif op == "add":
            result = fa + fb
            flags = _detect_fp_exceptions(
                result, a_bits, b_bits, "add", is_f32
            )
        elif op == "sub":
            result = fa - fb
            flags = _detect_fp_exceptions(
                result, a_bits, b_bits, "sub", is_f32
            )
        elif op == "mul":
            result = fa * fb
            flags = _detect_fp_exceptions(
                result, a_bits, b_bits, "mul", is_f32
            )
        elif op == "div":
            if fb == 0.0:
                flags |= RiscvISA.FFLAG_DZ
                if fa == 0.0:
                    result = float("nan")  # 0/0 = NaN
                    flags |= RiscvISA.FFLAG_NV
                elif fa > 0:
                    result = float("inf")
                else:
                    result = float("-inf")
            else:
                result = fa / fb
                flags = _detect_fp_exceptions(
                    result, a_bits, b_bits, "div", is_f32
                )
        elif op == "sqrt":
            if fa < 0.0:
                result = float("nan")
                flags |= RiscvISA.FFLAG_NV
            else:
                result = math.sqrt(fa)
                flags = _detect_fp_exceptions(
                    result, a_bits, None, "sqrt", is_f32
                )
        elif op == "fma":
            result = fa * fb + fc
            flags = _detect_fp_exceptions(
                result, a_bits, b_bits, "mul", is_f32
            )
            # FMA also has inexact flag
            flags |= RiscvISA.FFLAG_NX

        # Update fflags CSR
        if flags:
            self.isa.set_fflags(flags)

        # Convert result back to bits
        if is_f32:
            return _f32_float_to_bits(result)
        else:
            return _f64_float_to_bits(result)

    def clear_fp_flags(self):
        """Clear floating-point exception flags."""
        self.isa.clear_fflags()

    def do_ecall(self):
        """Execute ECALL (environment call) instruction.

        Performs an environment call to the execution environment.
        In a full implementation, this would raise an exception and transfer
        control to the trap handler.

        Returns:
            tuple: (new_pc, cause) where cause indicates if trap occurred
        """
        # Get current privilege mode
        prv = self.isa.read_misc_reg(self.isa.MISCREG_PRV)
        # Set exception cause based on privilege level
        if prv == self.isa.PRV_M:
            cause = 11  # Environment call from M-mode
        elif prv == self.isa.PRV_S:
            cause = 9  # Environment call from S-mode
        else:  # PRV_U
            cause = 8  # Environment call from U-mode
        # Set MEPC to current PC
        self.isa.write_misc_reg(self.isa.MISCREG_MEPC, self.isa.pc)
        # Set MCAUSE
        self.isa.write_misc_reg(self.isa.MISCREG_MCAUSE, cause)
        # Get trap vector base
        mtvec = self.isa.read_misc_reg(self.isa.MISCREG_MTVEC)
        # Calculate new PC (simple direct mode)
        new_pc = mtvec & ~0x3  # Clear mode bits
        return new_pc, cause

    def do_ebreak(self):
        """Execute EBREAK (breakpoint) instruction.

        Performs a breakpoint, transferring control to the debug handler
        or raising a breakpoint exception.

        Returns:
            tuple: (new_pc, cause) where cause indicates if trap occurred
        """
        cause = 3  # Breakpoint
        # Set MEPC to current PC
        self.isa.write_misc_reg(self.isa.MISCREG_MEPC, self.isa.pc)
        # Set MCAUSE
        self.isa.write_misc_reg(self.isa.MISCREG_MCAUSE, cause)
        # Get trap vector base
        mtvec = self.isa.read_misc_reg(self.isa.MISCREG_MTVEC)
        new_pc = mtvec & ~0x3
        return new_pc, cause

    def do_mret(self):
        """Execute MRET (return from machine-mode trap) instruction.

        Returns from a machine-mode trap handler, restoring PC and privilege.

        Returns:
            int: New PC value
        """
        # Check privilege level
        prv = self.isa.read_misc_reg(self.isa.MISCREG_PRV)
        if prv != self.isa.PRV_M:
            raise Exception(f"IllegalInstruction: mret at privilege {prv}")
        # Read mstatus
        status = self.isa.read_misc_reg(self.isa.MISCREG_STATUS)
        # Extract MPP (Machine Previous Privilege)
        mpp = (status >> 11) & 0x3
        # Extract MPIE (Machine Previous Interrupt Enable)
        mpie = (status >> 7) & 0x1
        # Restore privilege level
        self.isa.write_misc_reg(self.isa.MISCREG_PRV, mpp)
        # Update mstatus: mie = mpie, mpie = 1, mpp = U (or M if no U-mode)
        status &= ~(1 << 3)  # Clear MIE
        status |= mpie << 3  # Set MIE = MPIE
        status |= 1 << 7  # Set MPIE = 1
        status &= ~(0x3 << 11)  # Clear MPP
        status |= self.isa.PRV_U << 11  # Set MPP = U
        # Clear MPRV if returning to less privileged mode
        if mpp != self.isa.PRV_M:
            status &= ~(1 << 17)  # Clear MPRV
        self.isa.write_misc_reg(self.isa.MISCREG_STATUS, status)
        # Return to MEPC
        mepc = self.isa.read_misc_reg(self.isa.MISCREG_MEPC)
        return mepc

    def do_sret(self):
        """Execute SRET (return from supervisor-mode trap) instruction.

        Returns from a supervisor-mode trap handler, restoring PC and privilege.

        Returns:
            int: New PC value
        """
        # Check privilege level
        prv = self.isa.read_misc_reg(self.isa.MISCREG_PRV)
        if prv == self.isa.PRV_U:
            raise Exception("IllegalInstruction: sret in user mode")
        # Read sstatus
        status = self.isa.read_misc_reg(self.isa.MISCREG_STATUS)
        # Check TSR (Trap SRET) bit
        tsr = (status >> 22) & 0x1
        if prv == self.isa.PRV_S and tsr:
            raise Exception("IllegalInstruction: sret with TSR=1")
        # Extract SPP (Supervisor Previous Privilege)
        spp = (status >> 8) & 0x1
        # Extract SPIE (Supervisor Previous Interrupt Enable)
        spie = (status >> 5) & 0x1
        # Restore privilege level
        new_prv = self.isa.PRV_S if spp else self.isa.PRV_U
        self.isa.write_misc_reg(self.isa.MISCREG_PRV, new_prv)
        # Update sstatus: sie = spie, spie = 1, spp = 0
        status &= ~(1 << 1)  # Clear SIE
        status |= spie << 1  # Set SIE = SPIE
        status |= 1 << 5  # Set SPIE = 1
        status &= ~(1 << 8)  # Clear SPP (set to U)
        # Clear MPRV if returning to less privileged mode
        if new_prv != self.isa.PRV_M:
            status &= ~(1 << 17)  # Clear MPRV
        self.isa.write_misc_reg(self.isa.MISCREG_STATUS, status)
        # Return to SEPC
        sepc = self.isa.read_misc_reg(self.isa.MISCREG_SEPC)
        return sepc

    def do_wfi(self):
        """Execute WFI (wait for interrupt) instruction.

        Waits for an interrupt in a low-power state.
        In this simplified implementation, it's a no-op.

        Returns:
            bool: True if should continue execution
        """
        # Check privilege level
        prv = self.isa.read_misc_reg(self.isa.MISCREG_PRV)
        status = self.isa.read_misc_reg(self.isa.MISCREG_STATUS)
        # Check TW (Timeout Wait) bit
        tw = (status >> 21) & 0x1
        if prv != self.isa.PRV_M and tw:
            raise Exception("IllegalInstruction: wfi not in M-mode with TW=1")
        # In a real implementation, this would halt until interrupt
        # For simulation, we just continue
        return True

    def do_fence(self, succ, pred, fm):
        """Execute FENCE (memory fence) instruction.

        Ensures memory access ordering.
        In this simplified implementation, it's a no-op.

        Args:
            succ: Successor device/w bits
            pred: Predecessor device/w bits
            fm: Fence mode

        Returns:
            None
        """
        # Memory fence - no operation needed for functional simulation
        # but marks a point where memory ordering is guaranteed
        pass

    def do_fence_i(self):
        """Execute FENCE.I (instruction fence) instruction.

        Synchronizes instruction and data streams.
        In this simplified implementation, it's a no-op.

        Returns:
            None
        """
        # Instruction fence - no operation needed for functional simulation
        # but marks a point where instruction cache is synchronized
        pass


# ============================================================================

# VECTOR INSTRUCTION RUNTIME SUPPORT
# ============================================================================
# These functions are called by generated vector instruction execute() methods.
# The execute() code is in decoder.isa (inside {{ }} blocks), NOT in this file.
#
# Architecture:
#   1. decoder.isa - Defines execute() code for each vector instruction
#   2. vector_stub.isa - Provides templates for code generation
#   3. runtime.py - Provides helper functions (this file)
#   4. out/riscv/isa_header.py - Generated output with full implementations
# ============================================================================


# Vector type helper class
class VTYPE:
    """Vector type register helper."""

    @staticmethod
    def get_vflmul(vtype):
        """Get vector fractional LMUL from vtype."""
        vlmul = vtype & 0x7
        if vlmul == 0:
            return 1
        elif vlmul == 1:
            return 2
        elif vlmul == 2:
            return 4
        elif vlmul == 3:
            return 8
        elif vlmul == 5:
            return 1 / 8
        elif vlmul == 6:
            return 1 / 4
        elif vlmul == 7:
            return 1 / 2
        return 1

    @staticmethod
    def get_sew(vtype):
        """Get selected element width from vtype."""
        vsew = (vtype >> 3) & 0x7
        if vsew == 0:
            return 8
        elif vsew == 1:
            return 16
        elif vsew == 2:
            return 32
        elif vsew == 3:
            return 64
        return 8

    @staticmethod
    def get_sew_from_vtype(vtype):
        """Get SEW from vtype (alias for get_sew)."""
        return VTYPE.get_sew(vtype)

    @staticmethod
    def get_vm(vtype):
        """Get vector mask bit from vtype (0=masked, 1=unmasked).

        When vm=1, all elements are active (mask-undisturbed policy).
        When vm=0, elements are controlled by v0 mask register.
        """
        return (vtype >> 6) & 0x1

    @staticmethod
    def get_vlmax(vtype, vlen=VLEN):
        """Get maximum vector length."""
        sew = VTYPE.get_sew(vtype)
        lmul = VTYPE.get_vflmul(vtype)
        return int((vlen * lmul) / sew)

    @staticmethod
    def get_new_vtype(old_vtype, new_vtype, elen=None):
        """Get new vtype value."""
        return new_vtype

    @staticmethod
    def get_new_vl(
        current_vl,
        requested_vl,
        vlmax,
        rd_bits=None,
        rs1_bits=None,
        vtype=None,
    ):
        """Get new vector length.

        Args:
            current_vl: Current vector length
            requested_vl: Requested vector length (AVL from Rs1)
            vlmax: Maximum vector length based on vtype
            rd_bits: Destination register index
            rs1_bits: Source register 1 index
            vtype: Vector type register value (unused, for compatibility)

        Returns:
            New vector length based on RISC-V vsetvl rules:
            - If vlmax == 0: return 0
            - If rd == 0 and rs1 == 0: keep current vl (bounded by vlmax)
            - If rd != 0 and rs1 == 0: return vlmax (set to max)
            - If rs1 != 0: return min(requested_vl, vlmax)
        """
        if vlmax == 0:
            return 0
        if rd_bits == 0 and rs1_bits == 0:
            # Keep current VL (bounded by vlmax)
            return min(current_vl, vlmax)
        if rd_bits != 0 and rs1_bits == 0:
            # Set to VLMAX
            return vlmax
        if rs1_bits != 0:
            # AVL from register
            return min(requested_vl, vlmax)
        return 0


# Helper functions for vector operations
def get_vflmul(vtype):
    """Get vector fractional LMUL from vtype."""
    return VTYPE.get_vflmul(vtype)


def get_sew(vtype):
    """Get selected element width from vtype."""
    return VTYPE.get_sew(vtype)


def get_sew_from_vtype(vtype):
    """Get SEW from vtype."""
    return VTYPE.get_sew(vtype)


def get_vlmax(vtype, vlen=VLEN):
    """Get maximum vector length."""
    return VTYPE.get_vlmax(vtype, vlen)


def get_new_vtype(old_vtype, new_vtype, elen=None):
    """Get new vtype value."""
    return VTYPE.get_new_vtype(old_vtype, new_vtype, elen)


def get_new_vl(avl, vlmax, vtype, rd_bits=None, rs1_bits=None):
    """Get new vector length."""
    return VTYPE.get_new_vl(avl, vlmax, vtype, rd_bits, rs1_bits)


# Bit manipulation helper functions for Zbb extension
def clz32(x):
    """Count leading zeros in 32-bit integer."""
    x &= 0xFFFFFFFF
    if x == 0:
        return 32
    return 32 - x.bit_length()


def clz64(x):
    """Count leading zeros in 64-bit integer."""
    if x == 0:
        return 64
    return 64 - x.bit_length()


def ctz32(x):
    """Count trailing zeros in 32-bit integer."""
    x &= 0xFFFFFFFF
    if x == 0:
        return 32
    return (x & -x).bit_length() - 1


def ctz64(x):
    """Count trailing zeros in 64-bit integer."""
    if x == 0:
        return 64
    return (x & -x).bit_length() - 1


def popCount(x):
    """Count number of set bits (population count).

    Width-safe: the count is taken over the low 64 bits with an
    explicit shift loop.  The previous bin(x).count("1") form is
    not width-safe in the Codon static backend -- bin() on a
    value >= 2**63 counts the bits of the signed-i64
    reinterpretation (popCount(0xffffffffffff8000) returned 1
    instead of 49; rv64uzbb cpop test 5).  Every caller passes at
    most 64 significant bits (cpop masks Rs1 to 64 bits, cpopw
    extracts 32), so the mask below changes no legitimate input;
    it only makes the helper correct for bit-63-set operands in
    both the Python and Codon backends.
    """
    x &= 0xFFFFFFFFFFFFFFFF
    count = 0
    while x != 0:
        count += x & 1
        x >>= 1
    return count
