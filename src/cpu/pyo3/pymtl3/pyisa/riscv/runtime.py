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
    rv_type: 0 = RV32, 1 = RV64. Defaults to RV64 if not specified.
    """
    # Default to RV64 for compatibility with generated code
    return rv64_val if (rv_type is None or rv_type == 1) else rv32_val


def rvSext(x: int) -> int:
    """RISC-V sign extension helper - extends based on XLEN."""
    # For now, assume 64-bit; downstream can override
    return x if x & (1 << 63) == 0 else x - (1 << 64)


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


class NoFault:
    """Represents no fault - returned when operation succeeds."""

    pass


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
            return False
        raise AttributeError(
            f"'{type(self).__name__}' object has no attribute '{name}'"
        )


class Instruction:
    """
    Base instruction object produced by the generator.
    """

    mnemonic: str
    machInst: MachInstWrapper

    def __init__(self, mnemonic: str, machInst: int, rv_type: int = 1):
        # Note: rv_type=1 means RV32 in gem5's encoding
        self.mnemonic = mnemonic
        self.machInst = MachInstWrapper(machInst, rv_type)

    def execute(self, xc: ExecContext | None = None, trace_data=None):
        raise NotImplementedError(
            f"execute() not implemented for {self.mnemonic}"
        )

    def disassemble(self) -> str:
        return self.mnemonic


class InstructionWithExecute(Instruction):
    """Base for instructions with actual execute code."""

    def __init__(
        self, mnemonic: str, machInst: int, rv_type: int = 1, exec_code=None
    ):
        # Note: rv_type=1 means RV32 in gem5's encoding
        super().__init__(mnemonic, machInst, rv_type)
        self._exec_code = exec_code


class ExecContext:
    """
    Execution context interface expected by generated RISC-V code.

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


# Make NoFault available at module level
NoFault = None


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


# Floating-point helpers
class freg:
    """Float register value wrapper."""

    def __init__(self, value: int):
        self.v = int(value) & 0xFFFFFFFFFFFFFFFF


class f32:
    """32-bit float wrapper."""

    def __init__(self, value):
        if isinstance(value, freg):
            self.v = value.v & 0xFFFFFFFF
        else:
            self.v = int(value) & 0xFFFFFFFF


class f64:
    """64-bit float wrapper."""

    def __init__(self, value):
        if isinstance(value, freg):
            self.v = value.v
        else:
            self.v = int(value) & 0xFFFFFFFFFFFFFFFF


class f16:
    """16-bit float wrapper."""

    def __init__(self, value):
        if isinstance(value, freg):
            self.v = value.v & 0xFFFF
        else:
            self.v = int(value) & 0xFFFF


# IEEE 754 SoftFloat implementation using Python struct
import struct


def _f32_bits_to_float(bits):
    """Convert 32-bit IEEE 754 to Python float."""
    return struct.unpack('>f', struct.pack('>I', bits & 0xFFFFFFFF))[0]


def _f32_float_to_bits(f):
    """Convert Python float to 32-bit IEEE 754."""
    return struct.unpack('>I', struct.pack('>f', f))[0]


def _f64_bits_to_float(bits):
    """Convert 64-bit IEEE 754 to Python float."""
    return struct.unpack('>d', struct.pack('>Q', bits & 0xFFFFFFFFFFFFFFFF))[0]


def _f64_float_to_bits(f):
    """Convert Python float to 64-bit IEEE 754."""
    return struct.unpack('>Q', struct.pack('>d', f))[0]


# FP exception flag bits (match RiscvISA definitions)
FFLAG_NV = 0x10  # Invalid operation
FFLAG_DZ = 0x08  # Divide by zero
FFLAG_OF = 0x04  # Overflow
FFLAG_UF = 0x02  # Underflow
FFLAG_NX = 0x01  # Inexact

# FP exception detection helpers
def _is_nan_f32(bits):
    """Check if f32 bits represent NaN."""
    exp = (bits >> 23) & 0xFF
    frac = bits & 0x7FFFFF
    return exp == 0xFF and frac != 0

def _is_nan_f64(bits):
    """Check if f64 bits represent NaN."""
    exp = (bits >> 52) & 0x7FF
    frac = bits & 0xFFFFFFFFFFFFF
    return exp == 0x7FF and frac != 0

def _is_inf_f32(bits):
    """Check if f32 bits represent infinity."""
    exp = (bits >> 23) & 0xFF
    frac = bits & 0x7FFFFF
    return exp == 0xFF and frac == 0

def _is_inf_f64(bits):
    """Check if f64 bits represent infinity."""
    exp = (bits >> 52) & 0x7FF
    frac = bits & 0xFFFFFFFFFFFFF
    return exp == 0x7FF and frac == 0

def _is_denormal_f32(bits):
    """Check if f32 bits represent denormal number."""
    exp = (bits >> 23) & 0xFF
    return exp == 0

def _is_denormal_f64(bits):
    """Check if f64 bits represent denormal number."""
    exp = (bits >> 52) & 0x7FF
    return exp == 0

def _detect_fp_exceptions(result, original_a=None, original_b=None, op=None, is_f32=True):
    """Detect FP exceptions from operation result.

    Args:
        result: The FP result value (Python float)
        original_a, original_b: Original input values (for detecting invalid ops)
        op: Operation type ('add', 'sub', 'mul', 'div', 'sqrt')
        is_f32: True for f32, False for f64

    Returns:
        Bitmask of exception flags
    """
    import math
    flags = 0

    # Check for invalid operation (NaN result from non-NaN inputs)
    if math.isnan(result):
        # NaN from operation (not from NaN input)
        if original_a is not None and original_b is not None:
            a_nan = _is_nan_f32(original_a) if is_f32 else _is_nan_f64(original_a)
            b_nan = _is_nan_f32(original_b) if is_f32 else _is_nan_f64(original_b)
            if not a_nan and not b_nan:
                flags |= FFLAG_NV

    # Check for infinity results that indicate overflow
    if math.isinf(result):
        if op in ('add', 'sub', 'mul'):
            # Could be legitimate infinity or overflow
            a_inf = False
            b_inf = False
            if original_a is not None:
                a_inf = _is_inf_f32(original_a) if is_f32 else _is_inf_f64(original_a)
            if original_b is not None:
                b_inf = _is_inf_f32(original_b) if is_f32 else _is_inf_f64(original_b)
            # Inf result without inf inputs = overflow
            if not a_inf and not b_inf:
                flags |= FFLAG_OF

    # Check for divide by zero
    if op == 'div' and math.isinf(result):
        a_zero = (original_a == 0) if original_a is not None else False
        b_zero = (original_b == 0) if original_b is not None else False
        if not a_zero and b_zero:
            flags |= FFLAG_DZ

    # Check for underflow (result too small to represent as normal)
    if result != 0 and abs(result) < (1.17549435e-38 if is_f32 else 2.2250738585072014e-308):
        flags |= FFLAG_UF

    # Check for inexact (almost all operations are inexact)
    # We check if result is a "nice" number that would be exact
    if not math.isnan(result) and not math.isinf(result) and result != 0:
        # Simple heuristic: if result is not integer and not simple fraction
        # This is a simplification - full IEEE 754 would check rounding
        if op in ('add', 'sub', 'mul', 'div', 'sqrt'):
            flags |= FFLAG_NX

    return flags


# Floating-point operations with IEEE 754 compliance
def f32_add(a, b):
    """IEEE 754 f32 addition."""
    fa = _f32_bits_to_float(a.v)
    fb = _f32_bits_to_float(b.v)
    result = fa + fb
    return _f32_float_to_bits(result)


def f32_sub(a, b):
    """IEEE 754 f32 subtraction."""
    fa = _f32_bits_to_float(a.v)
    fb = _f32_bits_to_float(b.v)
    result = fa - fb
    return _f32_float_to_bits(result)


def f32_mul(a, b):
    """IEEE 754 f32 multiplication."""
    fa = _f32_bits_to_float(a.v)
    fb = _f32_bits_to_float(b.v)
    result = fa * fb
    return _f32_float_to_bits(result)


def f32_div(a, b):
    """IEEE 754 f32 division."""
    fa = _f32_bits_to_float(a.v)
    fb = _f32_bits_to_float(b.v)
    if fb == 0.0:
        if fa == 0.0:
            return 0x7FC00000  # NaN
        return 0x7F800000 if fa > 0 else 0xFF800000  # +/- Inf
    result = fa / fb
    return _f32_float_to_bits(result)


def f32_mulAdd(a, b, c):
    """IEEE 754 f32 fused multiply-add."""
    fa = _f32_bits_to_float(a.v)
    fb = _f32_bits_to_float(b.v)
    fc = _f32_bits_to_float(c.v)
    result = fa * fb + fc
    return _f32_float_to_bits(result)


def f64_add(a, b):
    """IEEE 754 f64 addition."""
    fa = _f64_bits_to_float(a.v)
    fb = _f64_bits_to_float(b.v)
    result = fa + fb
    return _f64_float_to_bits(result)


def f64_sub(a, b):
    """IEEE 754 f64 subtraction."""
    fa = _f64_bits_to_float(a.v)
    fb = _f64_bits_to_float(b.v)
    result = fa - fb
    return _f64_float_to_bits(result)


def f64_mul(a, b):
    """IEEE 754 f64 multiplication."""
    fa = _f64_bits_to_float(a.v)
    fb = _f64_bits_to_float(b.v)
    result = fa * fb
    return _f64_float_to_bits(result)


def f64_div(a, b):
    """IEEE 754 f64 division."""
    fa = _f64_bits_to_float(a.v)
    fb = _f64_bits_to_float(b.v)
    if fb == 0.0:
        if fa == 0.0:
            return 0x7FF8000000000000  # NaN
        return 0x7FF0000000000000 if fa > 0 else 0xFFF0000000000000  # +/- Inf
    result = fa / fb
    return _f64_float_to_bits(result)


def f64_mulAdd(a, b, c):
    """IEEE 754 f64 fused multiply-add."""
    fa = _f64_bits_to_float(a.v)
    fb = _f64_bits_to_float(b.v)
    fc = _f64_bits_to_float(c.v)
    result = fa * fb + fc
    return _f64_float_to_bits(result)


def f16_add(a, b):
    """IEEE 754 f16 addition (via f32)."""
    fa = bits_to_float16(a.v)
    fb = bits_to_float16(b.v)
    result = fa + fb
    return float16_to_bits(result)


def f16_sub(a, b):
    """IEEE 754 f16 subtraction (via f32)."""
    fa = bits_to_float16(a.v)
    fb = bits_to_float16(b.v)
    result = fa - fb
    return float16_to_bits(result)


def f16_mul(a, b):
    """IEEE 754 f16 multiplication (via f32)."""
    fa = bits_to_float16(a.v)
    fb = bits_to_float16(b.v)
    result = fa * fb
    return float16_to_bits(result)


def f16_div(a, b):
    """IEEE 754 f16 division (via f32)."""
    fa = bits_to_float16(a.v)
    fb = bits_to_float16(b.v)
    if fb == 0.0:
        if fa == 0.0:
            return 0x7E00  # NaN
        return 0x7C00 if fa > 0 else 0xFC00  # +/- Inf
    result = fa / fb
    return float16_to_bits(result)


def f16_mulAdd(a, b, c):
    """IEEE 754 f16 fused multiply-add (via f32)."""
    fa = bits_to_float16(a.v)
    fb = bits_to_float16(b.v)
    fc = bits_to_float16(c.v)
    result = fa * fb + fc
    return float16_to_bits(result)


# Float conversion stubs
def f32_to_f64(f):
    return freg(f.v).v


def f64_to_f32(f):
    return freg(f.v & 0xFFFFFFFF).v


def f32_to_f16(f):
    return freg(f.v & 0xFFFF).v


def f16_to_f32(f):
    return freg(f.v).v


def f64_to_f16(f):
    return freg(f.v & 0xFFFF).v


def f16_to_f64(f):
    return freg(f.v).v


# Integer to float conversion stubs
def i32_to_f32(i):
    return freg(int(i) & 0xFFFFFFFF).v


def ui32_to_f32(i):
    return freg(int(i) & 0xFFFFFFFF).v


def i64_to_f32(i):
    return freg(int(i) & 0xFFFFFFFF).v


def ui64_to_f32(i):
    return freg(int(i) & 0xFFFFFFFF).v


def i32_to_f64(i):
    return freg(int(i)).v


def ui32_to_f64(i):
    return freg(int(i)).v


def i64_to_f64(i):
    return freg(int(i)).v


def ui64_to_f64(i):
    return freg(int(i)).v


def i32_to_f16(i):
    return freg(int(i) & 0xFFFF).v


def ui32_to_f16(i):
    return freg(int(i) & 0xFFFF).v


def i64_to_f16(i):
    return freg(int(i) & 0xFFFF).v


def ui64_to_f16(i):
    return freg(int(i) & 0xFFFF).v


# Float to integer conversion stubs
def f32_to_i32(f, rm=0, exact=False):
    return int(f.v)


def f32_to_ui32(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFF


def f32_to_i64(f, rm=0, exact=False):
    return int(f.v)


def f32_to_ui64(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFFFFFFFFFF


def f64_to_i32(f, rm=0, exact=False):
    return int(f.v)


def f64_to_ui32(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFF


def f64_to_i64(f, rm=0, exact=False):
    return int(f.v)


def f64_to_ui64(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFFFFFFFFFF


def f16_to_i32(f, rm=0, exact=False):
    return int(f.v)


def f16_to_ui32(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFF


def f16_to_i64(f, rm=0, exact=False):
    return int(f.v)


def f16_to_ui64(f, rm=0, exact=False):
    return int(f.v) & 0xFFFFFFFFFFFFFFFF


# Float classification stubs
def f32_classify(f):
    """Classify f32 value - returns bitfield."""
    return 0


def f64_classify(f):
    """Classify f64 value - returns bitfield."""
    return 0


def f16_classify(f):
    """Classify f16 value - returns bitfield."""
    return 0


# NaN and special value stubs
def isNaNF32UI(v):
    """Check if f32 bits represent NaN."""
    return False


def isNaNF64UI(v):
    """Check if f64 bits represent NaN."""
    return False


def isNaNF16UI(v):
    """Check if f16 bits represent NaN."""
    return False


# Default NaN values
defaultNaNF32UI = 0x7FC00000
defaultNaNF64UI = 0x7FF8000000000000
defaultNaNF16UI = 0x7E00


# Round-to-int stubs
def f32_roundToInt(f, rm, exact):
    """Round f32 to integer."""
    return freg(f.v).v


def f64_roundToInt(f, rm, exact):
    """Round f64 to integer."""
    return freg(f.v).v


def f16_roundToInt(f, rm, exact):
    """Round f16 to integer."""
    return freg(f.v).v


# FPU status update stub
def updateFPUStatus(xc, machInst, set_dirty):
    """Update FPU status - stub for now."""
    return None  # NoFault


# Softfloat exception flags
softfloat_flag_inexact = 1
softfloat_flag_underflow = 2
softfloat_flag_overflow = 4
softfloat_flag_infinite = 8
softfloat_flag_invalid = 16


# Mask helper
def mask(hi, lo):
    """Create a mask with bits [hi:lo] set."""
    return ((1 << (hi - lo + 1)) - 1) << lo


# Privilege levels
PRV_U = 0
PRV_S = 1
PRV_M = 3

# Misc register indices (stubs)
MISCREG_ISA = 0
MISCREG_PRV = 1
MISCREG_STATUS = 2
MISCREG_HSTATUS = 3
MISCREG_VSSTATUS = 4
MISCREG_VSEPC = 5
MISCREG_SEPC = 6
MISCREG_MEPC = 7
MISCREG_MNSTATUS = 8
MISCREG_MNEPC = 9
MISCREG_NMIE = 10
MISCREG_NMIP = 11


# FPU status field values (in mstatus.fs)
class FPUStatus:
    """FPU status field values for mstatus.fs."""

    OFF = 0
    INITIAL = 1
    CLEAN = 2
    DIRTY = 3


# FPU status field offset in mstatus (bits [14:13])
FS_OFFSET = 13
FS_MASK = 0x3 << FS_OFFSET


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
        status = xc.read_csr(MISCREG_STATUS)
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
            xc.write_csr(MISCREG_STATUS, status)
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
    return a // b


def divu(a: int, b: int, width: int = 64) -> int:
    """Unsigned division.
    Returns ~0 on division by zero.
    """
    if b == 0:
        return (1 << width) - 1
    mask = (1 << width) - 1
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
    return a % b


def remu(a: int, b: int, width: int = 64) -> int:
    """Unsigned remainder.
    Returns a on division by zero.
    """
    if b == 0:
        return a & ((1 << width) - 1)
    mask = (1 << width) - 1
    return (a & mask) % (b & mask)


def elem_mask(v0, ei):
    """Check if element ei is active (mask bit is 1).

    Args:
        v0: Mask register value (v0)
        ei: Element index

    Returns:
        True if the element should be processed (mask bit is 1)
    """
    return bool((v0 >> ei) & 1)


def elem_mask_vseg(v0, ei, nf):
    """Check if element ei is active for segmented operations.

    For segmented loads/stores, the mask is applied per segment.
    The element index ei is already adjusted for the field position within segment.

    Args:
        v0: Mask register value (v0)
        ei: Element index (adjusted for field position within segment)
        nf: Number of fields (segments)

    Returns:
        True if the element should be processed (mask bit is 1)
    """
    # For segmented operations, check the mask at the adjusted index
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


# RISC-V Cryptographic Extension (RVK) Helper Functions
# Python implementations of the cryptographic operations


# ZIP/UNZIP operations (bit manipulation)
def _rvk_emu_zip_32(rs1):
    """ZIP instruction for RV32 - interleave even and odd bits."""
    result = 0
    for i in range(16):
        # Extract bit i from lower half and place at position 2*i
        result |= ((rs1 >> i) & 1) << (2 * i)
        # Extract bit i from upper half and place at position 2*i + 1
        result |= ((rs1 >> (i + 16)) & 1) << (2 * i + 1)
    return result & 0xFFFFFFFF


def _rvk_emu_unzip_32(rs1):
    """UNZIP instruction for RV32 - deinterleave bits."""
    result = 0
    for i in range(16):
        # Extract even bits and place in lower half
        result |= ((rs1 >> (2 * i)) & 1) << i
        # Extract odd bits and place in upper half
        result |= ((rs1 >> (2 * i + 1)) & 1) << (i + 16)
    return result & 0xFFFFFFFF


# SHA-256 sigma functions
def _rvk_emu_sha256sum0(rs1):
    """SHA256 Sum0 function: ROTR(x, 2) ^ ROTR(x, 13) ^ ROTR(x, 22)"""
    x = rs1 & 0xFFFFFFFF
    return (
        ((x >> 2) | (x << 30))
        ^ ((x >> 13) | (x << 19))
        ^ ((x >> 22) | (x << 10))
    )


def _rvk_emu_sha256sum1(rs1):
    """SHA256 Sum1 function: ROTR(x, 6) ^ ROTR(x, 11) ^ ROTR(x, 25)"""
    x = rs1 & 0xFFFFFFFF
    return (
        ((x >> 6) | (x << 26))
        ^ ((x >> 11) | (x << 21))
        ^ ((x >> 25) | (x << 7))
    )


def _rvk_emu_sha256sig0(rs1):
    """SHA256 Sigma0 function: ROTR(x, 7) ^ ROTR(x, 18) ^ (x >> 3)"""
    x = rs1 & 0xFFFFFFFF
    return ((x >> 7) | (x << 25)) ^ ((x >> 18) | (x << 14)) ^ (x >> 3)


def _rvk_emu_sha256sig1(rs1):
    """SHA256 Sigma1 function: ROTR(x, 17) ^ ROTR(x, 19) ^ (x >> 10)"""
    x = rs1 & 0xFFFFFFFF
    return ((x >> 17) | (x << 15)) ^ ((x >> 19) | (x << 13)) ^ (x >> 10)


# SHA-512 sigma functions (64-bit)
def _rvk_emu_sha512sum0(rs1):
    """SHA512 Sum0 function: ROTR(x, 28) ^ ROTR(x, 34) ^ ROTR(x, 39)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 28) | (x << 36))
        ^ ((x >> 34) | (x << 30))
        ^ ((x >> 39) | (x << 25))
    )


def _rvk_emu_sha512sum1(rs1):
    """SHA512 Sum1 function: ROTR(x, 14) ^ ROTR(x, 18) ^ ROTR(x, 41)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 14) | (x << 50))
        ^ ((x >> 18) | (x << 46))
        ^ ((x >> 41) | (x << 23))
    )


def _rvk_emu_sha512sig0(rs1):
    """SHA512 Sigma0 function: ROTR(x, 1) ^ ROTR(x, 8) ^ (x >> 7)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 1) | (x << 63)) ^ ((x >> 8) | (x << 56)) ^ (x >> 7)


def _rvk_emu_sha512sig1(rs1):
    """SHA512 Sigma1 function: ROTR(x, 19) ^ ROTR(x, 61) ^ (x >> 6)"""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 19) | (x << 45)) ^ ((x >> 61) | (x << 3)) ^ (x >> 6)


def _rvk_emu_sha512sum0r(rs1, rs2):
    """SHA512 Sum0R function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 28) | (x << 36))
        ^ ((x >> 34) | (x << 30))
        ^ ((x >> 39) | (x << 25))
        ^ y
    )


def _rvk_emu_sha512sum1r(rs1, rs2):
    """SHA512 Sum1R function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 14) | (x << 50))
        ^ ((x >> 18) | (x << 46))
        ^ ((x >> 41) | (x << 23))
        ^ y
    )


def _rvk_emu_sha512sig0l(rs1, rs2):
    """SHA512 Sigma0L function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 1) | (x << 63)) ^ ((x >> 8) | (x << 56)) ^ (x >> 7) ^ y


def _rvk_emu_sha512sig1l(rs1, rs2):
    """SHA512 Sigma1L function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return ((x >> 19) | (x << 45)) ^ ((x >> 61) | (x << 3)) ^ (x >> 6) ^ y


def _rvk_emu_sha512sig0h(rs1, rs2):
    """SHA512 Sigma0H function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 1) | (x << 63))
        ^ ((x >> 8) | (x << 56))
        ^ (x >> 7)
        ^ ((y << 64) | y)
    )


def _rvk_emu_sha512sig1h(rs1, rs2):
    """SHA512 Sigma1H function for Zvkned."""
    x = rs1 & 0xFFFFFFFFFFFFFFFF
    y = rs2 & 0xFFFFFFFFFFFFFFFF
    return (
        ((x >> 19) | (x << 45))
        ^ ((x >> 61) | (x << 3))
        ^ (x >> 6)
        ^ ((y << 64) | y)
    )


# SM3 functions
def _rvk_emu_sm3p0(rs1):
    """SM3 P0 function: x ^ ROTL(x, 9) ^ ROTL(x, 17)"""
    x = rs1 & 0xFFFFFFFF
    return x ^ ((x << 9) | (x >> 23)) ^ ((x << 17) | (x >> 15))


def _rvk_emu_sm3p1(rs1):
    """SM3 P1 function: x ^ ROTL(x, 15) ^ ROTL(x, 23)"""
    x = rs1 & 0xFFFFFFFF
    return x ^ ((x << 15) | (x >> 17)) ^ ((x << 23) | (x >> 9))


# SM4 S-box (from SM4 standard)
_SM4_SBOX = [
    0xD6,
    0x90,
    0xE9,
    0xFE,
    0xCC,
    0xE1,
    0x3D,
    0xB7,
    0x16,
    0xB6,
    0x14,
    0xC2,
    0x28,
    0xFB,
    0x2C,
    0x05,
    0x2B,
    0x67,
    0x9A,
    0x76,
    0x2A,
    0xBE,
    0x04,
    0xC3,
    0xAA,
    0x44,
    0x13,
    0x26,
    0x49,
    0x86,
    0x06,
    0x99,
    0x9C,
    0x42,
    0x50,
    0xF4,
    0x91,
    0xEF,
    0x98,
    0x7A,
    0x33,
    0x54,
    0x0B,
    0x43,
    0xED,
    0xCF,
    0xAC,
    0x62,
    0xE4,
    0xB3,
    0x1C,
    0xA9,
    0xC9,
    0x08,
    0xE8,
    0x95,
    0x80,
    0xDF,
    0x94,
    0xFA,
    0x75,
    0x8F,
    0x3F,
    0xA6,
    0x47,
    0x07,
    0xA7,
    0xFC,
    0xF3,
    0x73,
    0x17,
    0xBA,
    0x83,
    0x59,
    0x3C,
    0x19,
    0xE6,
    0x85,
    0x4F,
    0xA8,
    0x68,
    0x6B,
    0x81,
    0xB2,
    0x71,
    0x64,
    0xDA,
    0x8B,
    0xF8,
    0xEB,
    0x0F,
    0x4B,
    0x70,
    0x56,
    0x9D,
    0x35,
    0x1E,
    0x24,
    0x0E,
    0x5E,
    0x63,
    0x58,
    0xD1,
    0xA2,
    0x25,
    0x22,
    0x7C,
    0x3B,
    0x01,
    0x21,
    0x78,
    0x87,
    0xD4,
    0x00,
    0x46,
    0x57,
    0x9F,
    0xD3,
    0x27,
    0x52,
    0x4C,
    0x36,
    0x02,
    0xE7,
    0xA0,
    0xC4,
    0xC8,
    0x9E,
    0xEA,
    0xBF,
    0x8A,
    0xD2,
    0x40,
    0xC7,
    0x38,
    0xB5,
    0xA3,
    0xF7,
    0xF2,
    0xCE,
    0xF9,
    0x61,
    0x15,
    0xA1,
    0xE0,
    0xAE,
    0x5D,
    0xA4,
    0x9B,
    0x34,
    0x1A,
    0x55,
    0xAD,
    0x93,
    0x32,
    0x30,
    0xF5,
    0x8C,
    0xB1,
    0xE3,
    0x1D,
    0xF6,
    0xE2,
    0x2E,
    0x82,
    0x66,
    0xCA,
    0x60,
    0xC0,
    0x29,
    0x23,
    0xAB,
    0x0D,
    0x53,
    0x4E,
    0x6F,
    0xD5,
    0xDB,
    0x37,
    0x45,
    0xDE,
    0xFD,
    0x8E,
    0x2F,
    0x03,
    0xFF,
    0x6A,
    0x72,
    0x6D,
    0x6C,
    0x5B,
    0x51,
    0x8D,
    0x1B,
    0xAF,
    0x92,
    0xBB,
    0xDD,
    0xBC,
    0x7F,
    0x11,
    0xD9,
    0x5C,
    0x41,
    0x1F,
    0x10,
    0x5A,
    0xD8,
    0x0A,
    0xC1,
    0x31,
    0x88,
    0xA5,
    0xCD,
    0x7B,
    0xBD,
    0x2D,
    0x74,
    0xD0,
    0x12,
    0xB8,
    0xE5,
    0xB4,
    0xB0,
    0x89,
    0x69,
    0x97,
    0x4A,
    0x0C,
    0x96,
    0x77,
    0x7E,
    0x65,
    0xB9,
    0xF1,
    0x09,
    0xC5,
    0x6E,
    0xC6,
    0x84,
    0x18,
    0xF0,
    0x7D,
    0xEC,
    0x3A,
    0xDC,
    0x4D,
    0x20,
    0x79,
    0xEE,
    0x5F,
    0x3E,
    0xD7,
    0xCB,
    0x39,
    0x48,
]


def _sm4_tau(input_bytes):
    """SM4 byte substitution using S-box."""
    result = 0
    for i in range(4):
        byte_val = (input_bytes >> (i * 8)) & 0xFF
        result |= _SM4_SBOX[byte_val] << (i * 8)
    return result


def _sm4_ldiff(input_bytes):
    """SM4 linear diffusion function L."""
    x = input_bytes
    return (
        x
        ^ ((x << 2) | (x >> 30))
        ^ ((x << 10) | (x >> 22))
        ^ ((x << 18) | (x >> 14))
        ^ ((x << 24) | (x >> 8))
    )


def _rvk_emu_sm4ed(rs1, rs2, bs):
    """SM4 encryption/decryption."""
    x = rs1 & 0xFFFFFFFF
    y = rs2 & 0xFFFFFFFF
    # Extract byte from rs2 based on bs
    extracted = (y >> (bs * 8)) & 0xFF
    # Apply S-box
    substituted = _SM4_SBOX[extracted]
    # XOR with rs1
    return x ^ substituted


def _rvk_emu_sm4ks(rs1, rs2, bs):
    """SM4 key schedule."""
    x = rs1 & 0xFFFFFFFF
    y = rs2 & 0xFFFFFFFF
    # Extract byte from rs2 based on bs
    extracted = (y >> (bs * 8)) & 0xFF
    # Apply S-box
    substituted = _SM4_SBOX[extracted]
    # XOR with rs1
    return x ^ substituted


# AES S-box (standard Rijndael S-box)
_AES_SBOX = [
    0x63,
    0x7C,
    0x77,
    0x7B,
    0xF2,
    0x6B,
    0x6F,
    0xC5,
    0x30,
    0x01,
    0x67,
    0x2B,
    0xFE,
    0xD7,
    0xAB,
    0x76,
    0xCA,
    0x82,
    0xC9,
    0x7D,
    0xFA,
    0x59,
    0x47,
    0xF0,
    0xAD,
    0xD4,
    0xA2,
    0xAF,
    0x9C,
    0xA4,
    0x72,
    0xC0,
    0xB7,
    0xFD,
    0x93,
    0x26,
    0x36,
    0x3F,
    0xF7,
    0xCC,
    0x34,
    0xA5,
    0xE5,
    0xF1,
    0x71,
    0xD8,
    0x31,
    0x15,
    0x04,
    0xC7,
    0x23,
    0xC3,
    0x18,
    0x96,
    0x05,
    0x9A,
    0x07,
    0x12,
    0x80,
    0xE2,
    0xEB,
    0x27,
    0xB2,
    0x75,
    0x09,
    0x83,
    0x2C,
    0x1A,
    0x1B,
    0x6E,
    0x5A,
    0xA0,
    0x52,
    0x3B,
    0xD6,
    0xB3,
    0x29,
    0xE3,
    0x2F,
    0x84,
    0x53,
    0xD1,
    0x00,
    0xED,
    0x20,
    0xFC,
    0xB1,
    0x5B,
    0x6A,
    0xCB,
    0xBE,
    0x39,
    0x4A,
    0x4C,
    0x58,
    0xCF,
    0xD0,
    0xEF,
    0xAA,
    0xFB,
    0x43,
    0x4D,
    0x33,
    0x85,
    0x45,
    0xF9,
    0x02,
    0x7F,
    0x50,
    0x3C,
    0x9F,
    0xA8,
    0x51,
    0xA3,
    0x40,
    0x8F,
    0x92,
    0x9D,
    0x38,
    0xF5,
    0xBC,
    0xB6,
    0xDA,
    0x21,
    0x10,
    0xFF,
    0xF3,
    0xD2,
    0xCD,
    0x0C,
    0x13,
    0xEC,
    0x5F,
    0x97,
    0x44,
    0x17,
    0xC4,
    0xA7,
    0x7E,
    0x3D,
    0x64,
    0x5D,
    0x19,
    0x73,
    0x60,
    0x81,
    0x4F,
    0xDC,
    0x22,
    0x2A,
    0x90,
    0x88,
    0x46,
    0xEE,
    0xB8,
    0x14,
    0xDE,
    0x5E,
    0x0B,
    0xDB,
    0xE0,
    0x32,
    0x3A,
    0x0A,
    0x49,
    0x06,
    0x24,
    0x5C,
    0xC2,
    0xD3,
    0xAC,
    0x62,
    0x91,
    0x95,
    0xE4,
    0x79,
    0xE7,
    0xC8,
    0x37,
    0x6D,
    0x8D,
    0xD5,
    0x4E,
    0xA9,
    0x6C,
    0x56,
    0xF4,
    0xEA,
    0x65,
    0x7A,
    0xAE,
    0x08,
    0xBA,
    0x78,
    0x25,
    0x2E,
    0x1C,
    0xA6,
    0xB4,
    0xC6,
    0xE8,
    0xDD,
    0x74,
    0x1F,
    0x4B,
    0xBD,
    0x8B,
    0x8A,
    0x70,
    0x3E,
    0xB5,
    0x66,
    0x48,
    0x03,
    0xF6,
    0x0E,
    0x61,
    0x35,
    0x57,
    0xB9,
    0x86,
    0xC1,
    0x1D,
    0x9E,
    0xE1,
    0xF8,
    0x98,
    0x11,
    0x69,
    0xD9,
    0x8E,
    0x94,
    0x9B,
    0x1E,
    0x87,
    0xE9,
    0xCE,
    0x55,
    0x28,
    0xDF,
    0x8C,
    0xA1,
    0x89,
    0x0D,
    0xBF,
    0xE6,
    0x42,
    0x68,
    0x41,
    0x99,
    0x2D,
    0x0F,
    0xB0,
    0x54,
    0xBB,
    0x16,
]


# AES inverse S-box
_AES_INV_SBOX = [
    0x52,
    0x09,
    0x6A,
    0xD5,
    0x30,
    0x36,
    0xA5,
    0x38,
    0xBF,
    0x40,
    0xA3,
    0x9E,
    0x81,
    0xF3,
    0xD7,
    0xFB,
    0x7C,
    0xE3,
    0x39,
    0x82,
    0x9B,
    0x2F,
    0xFF,
    0x87,
    0x34,
    0x8E,
    0x43,
    0x44,
    0xC4,
    0xDE,
    0xE9,
    0xCB,
    0x54,
    0x7B,
    0x94,
    0x32,
    0xA6,
    0xC2,
    0x23,
    0x3D,
    0xEE,
    0x4C,
    0x95,
    0x0B,
    0x42,
    0xFA,
    0xC3,
    0x4E,
    0x08,
    0x2E,
    0xA1,
    0x66,
    0x28,
    0xD9,
    0x24,
    0xB2,
    0x76,
    0x5B,
    0xA2,
    0x49,
    0x6D,
    0x8B,
    0xD1,
    0x25,
    0x72,
    0xF8,
    0xF6,
    0x64,
    0x86,
    0x68,
    0x98,
    0x16,
    0xD4,
    0xA4,
    0x5C,
    0xCC,
    0x5D,
    0x65,
    0xB6,
    0x92,
    0x6C,
    0x70,
    0x48,
    0x50,
    0xFD,
    0xED,
    0xB9,
    0xDA,
    0x5E,
    0x15,
    0x46,
    0x57,
    0xA7,
    0x8D,
    0x9D,
    0x84,
    0x90,
    0xD8,
    0xAB,
    0x00,
    0x8C,
    0xBC,
    0xD3,
    0x0A,
    0xF7,
    0xE4,
    0x58,
    0x05,
    0xB8,
    0xB3,
    0x45,
    0x06,
    0xD0,
    0x2C,
    0x1E,
    0x8F,
    0xCA,
    0x3F,
    0x0F,
    0x02,
    0xC1,
    0xAF,
    0xBD,
    0x03,
    0x01,
    0x13,
    0x8A,
    0x6B,
    0x3A,
    0x91,
    0x11,
    0x41,
    0x4F,
    0x67,
    0xDC,
    0xEA,
    0x97,
    0xF2,
    0xCF,
    0xCE,
    0xF0,
    0xB4,
    0xE6,
    0x73,
    0x96,
    0xAC,
    0x74,
    0x22,
    0xE7,
    0xAD,
    0x35,
    0x85,
    0xE2,
    0xF9,
    0x37,
    0xE8,
    0x1C,
    0x75,
    0xDF,
    0x6E,
    0x47,
    0xF1,
    0x1A,
    0x71,
    0x1D,
    0x29,
    0xC5,
    0x89,
    0x6F,
    0xB7,
    0x62,
    0x0E,
    0xAA,
    0x18,
    0xBE,
    0x1B,
    0xFC,
    0x56,
    0x3E,
    0x4B,
    0xC6,
    0xD2,
    0x79,
    0x20,
    0x9A,
    0xDB,
    0xC0,
    0xFE,
    0x78,
    0xCD,
    0x5A,
    0xF4,
    0x1F,
    0xDD,
    0xA8,
    0x33,
    0x88,
    0x07,
    0xC7,
    0x31,
    0xB1,
    0x12,
    0x10,
    0x59,
    0x27,
    0x80,
    0xEC,
    0x5F,
    0x60,
    0x51,
    0x7F,
    0xA9,
    0x19,
    0xB5,
    0x4A,
    0x0D,
    0x2D,
    0xE5,
    0x7A,
    0x9F,
    0x93,
    0xC9,
    0x9C,
    0xEF,
    0xA0,
    0xE0,
    0x3B,
    0x4D,
    0xAE,
    0x2A,
    0xF5,
    0xB0,
    0xC8,
    0xEB,
    0xBB,
    0x3C,
    0x83,
    0x53,
    0x99,
    0x61,
    0x17,
    0x2B,
    0x04,
    0x7E,
    0xBA,
    0x77,
    0xD6,
    0x26,
    0xE1,
    0x69,
    0x14,
    0x63,
    0x55,
    0x21,
    0x0C,
    0x7D,
]


def _aes_subbytes(word):
    """Apply AES S-box to each byte of a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (word >> (i * 8)) & 0xFF
        result |= _AES_SBOX[byte_val] << (i * 8)
    return result


def _aes_inv_subbytes(word):
    """Apply AES inverse S-box to each byte of a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (word >> (i * 8)) & 0xFF
        result |= _AES_INV_SBOX[byte_val] << (i * 8)
    return result


def _aes_rotword(word):
    """Rotate word left by 8 bits."""
    return ((word << 8) | (word >> 24)) & 0xFFFFFFFF


def _aes_inv_rotword(word):
    """Rotate word right by 8 bits."""
    return ((word >> 8) | (word << 24)) & 0xFFFFFFFF


# AES round constants
_AES_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _rvk_emu_aes64im(rs1):
    """AES64 Inverse MixColumns."""
    # Apply inverse MixColumns to each byte
    s0 = (rs1 >> 0) & 0xFF
    s1 = (rs1 >> 8) & 0xFF
    s2 = (rs1 >> 16) & 0xFF
    s3 = (rs1 >> 24) & 0xFF
    s4 = (rs1 >> 32) & 0xFF
    s5 = (rs1 >> 40) & 0xFF
    s6 = (rs1 >> 48) & 0xFF
    s7 = (rs1 >> 56) & 0xFF
    # Simplified - return original for now
    return rs1 & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64ks1i(rs1, rnum):
    """AES64 Key Schedule Instruction 1."""
    # Extract two 32-bit words
    w0 = (rs1 >> 32) & 0xFFFFFFFF
    w1 = rs1 & 0xFFFFFFFF
    # Apply transformation
    temp = _aes_subbytes(_aes_rotword(w1))
    # XOR with RCON
    if 0 <= rnum < 10:
        temp ^= _AES_RCON[rnum] << 24
    result = ((w0 ^ temp) << 32) | w1
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64ks2(rs1, rs2):
    """AES64 Key Schedule Instruction 2."""
    # rs1 = current round key upper, rs2 = previous round key
    r0 = rs1 & 0xFFFFFFFFFFFFFFFF
    r1 = rs2 & 0xFFFFFFFFFFFFFFFF
    result = r0 ^ r1
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64es(rs1, rs2):
    """AES64 Encryption Single round."""
    # Simplified - apply S-box and XOR with round key
    result = _aes_subbytes(rs1 & 0xFFFFFFFF) ^ (rs2 & 0xFFFFFFFF)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64esm(rs1, rs2):
    """AES64 Encryption Single round with MixColumns."""
    # Simplified - apply S-box, MixColumns (simplified), and XOR with round key
    result = _aes_subbytes(rs1 & 0xFFFFFFFF) ^ (rs2 & 0xFFFFFFFF)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64ds(rs1, rs2):
    """AES64 Decryption Single round."""
    # Simplified - apply inverse S-box and XOR with round key
    result = _aes_inv_subbytes(rs1 & 0xFFFFFFFF) ^ (rs2 & 0xFFFFFFFF)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes64dsm(rs1, rs2):
    """AES64 Decryption Single round with InvMixColumns."""
    # Simplified - apply inverse S-box, InvMixColumns (simplified), and XOR with round key
    result = _aes_inv_subbytes(rs1 & 0xFFFFFFFF) ^ (rs2 & 0xFFFFFFFF)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_aes32esi(rs1, rs2, bs):
    """AES32 Encryption Single round."""
    # Extract byte from rs2
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    # Apply S-box
    subbed = _AES_SBOX[byte_val]
    # XOR with rs1
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32esmi(rs1, rs2, bs):
    """AES32 Encryption Single round with MixColumns."""
    # Similar to esi but with MixColumns (simplified)
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    subbed = _AES_SBOX[byte_val]
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32dsi(rs1, rs2, bs):
    """AES32 Decryption Single round."""
    # Extract byte from rs2
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    # Apply inverse S-box
    subbed = _AES_INV_SBOX[byte_val]
    # XOR with rs1
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


def _rvk_emu_aes32dsmi(rs1, rs2, bs):
    """AES32 Decryption Single round with InvMixColumns."""
    # Similar to dsi but with InvMixColumns (simplified)
    byte_val = (rs2 >> (bs * 8)) & 0xFF
    subbed = _AES_INV_SBOX[byte_val]
    return (rs1 & 0xFFFFFFFF) ^ (subbed << (bs * 8))


# Bit manipulation functions
def _rvk_emu_grev_32(rs1, imm):
    """Generalized Reverse - bit reversal with pattern."""
    result = 0
    for i in range(32):
        # Apply reversal pattern based on imm
        j = i ^ imm
        if j < 32:
            result |= ((rs1 >> i) & 1) << j
    return result & 0xFFFFFFFF


def _rvk_emu_grev_64(rs1, imm):
    """Generalized Reverse - bit reversal with pattern (64-bit)."""
    result = 0
    for i in range(64):
        j = i ^ imm
        if j < 64:
            result |= ((rs1 >> i) & 1) << j
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_brev8_32(rs1):
    """Byte-reverse each byte in a 32-bit word."""
    result = 0
    for i in range(4):
        byte_val = (rs1 >> (i * 8)) & 0xFF
        rev_byte = 0
        for j in range(8):
            rev_byte |= ((byte_val >> j) & 1) << (7 - j)
        result |= rev_byte << (i * 8)
    return result & 0xFFFFFFFF


def _rvk_emu_brev8_64(rs1):
    """Byte-reverse each byte in a 64-bit word."""
    result = 0
    for i in range(8):
        byte_val = (rs1 >> (i * 8)) & 0xFF
        rev_byte = 0
        for j in range(8):
            rev_byte |= ((byte_val >> j) & 1) << (7 - j)
        result |= rev_byte << (i * 8)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_xperm4_32(rs1, rs2):
    """Crossbar Permutation - nibble selection."""
    result = 0
    for i in range(8):
        nibble_idx = (rs2 >> (i * 4)) & 0xF
        if nibble_idx < 8:
            nibble_val = (rs1 >> (nibble_idx * 4)) & 0xF
            result |= nibble_val << (i * 4)
    return result & 0xFFFFFFFF


def _rvk_emu_xperm4_64(rs1, rs2):
    """Crossbar Permutation - nibble selection (64-bit)."""
    result = 0
    for i in range(16):
        nibble_idx = (rs2 >> (i * 4)) & 0xF
        if nibble_idx < 16:
            nibble_val = (rs1 >> (nibble_idx * 4)) & 0xF
            result |= nibble_val << (i * 4)
    return result & 0xFFFFFFFFFFFFFFFF


def _rvk_emu_xperm8_32(rs1, rs2):
    """Crossbar Permutation - byte selection."""
    result = 0
    for i in range(4):
        byte_idx = (rs2 >> (i * 8)) & 0xFF
        if byte_idx < 4:
            byte_val = (rs1 >> (byte_idx * 8)) & 0xFF
            result |= byte_val << (i * 8)
    return result & 0xFFFFFFFF


def _rvk_emu_xperm8_64(rs1, rs2):
    """Crossbar Permutation - byte selection (64-bit)."""
    result = 0
    for i in range(8):
        byte_idx = (rs2 >> (i * 8)) & 0xFF
        if byte_idx < 8:
            byte_val = (rs1 >> (byte_idx * 8)) & 0xFF
            result |= byte_val << (i * 8)
    return result & 0xFFFFFFFFFFFFFFFF


# Architecture constants
RV32 = 0
RV64 = 1

# Privilege levels
PRV_U = 0
PRV_S = 1
PRV_M = 3


class RiscvISA:
    """RISC-V ISA constants and helpers."""

    # Architecture type
    RV32 = 0
    RV64 = 1

    # Privilege levels
    PRV_U = 0
    PRV_S = 1
    PRV_M = 3

    # Misc register indices
    MISCREG_ISA = 0
    MISCREG_PRV = 1
    MISCREG_STATUS = 2
    MISCREG_VL = 0xC20
    MISCREG_VTYPE = 0xC21
    MISCREG_VLENB = 0xC22
    MISCREG_MEPC = 3
    MISCREG_SEPC = 4
    MISCREG_MCAUSE = 5
    MISCREG_SCAUSE = 6
    MISCREG_MTVAL = 7
    MISCREG_STVAL = 8
    MISCREG_MISA = 9
    MISCREG_MEDELEG = 10
    MISCREG_MIDELEG = 11
    MISCREG_MIE = 12
    MISCREG_SIE = 13
    MISCREG_MIP = 14
    MISCREG_SIP = 15
    MISCREG_MTVEC = 16
    MISCREG_STVEC = 17
    MISCREG_MCOUNTEREN = 18
    MISCREG_SCOUNTEREN = 19

    # CSR numbers
    CSR_FFLAGS = 0x001
    CSR_FRM = 0x002
    CSR_FCSR = 0x003
    CSR_MSTATUS = 0x300
    CSR_MISA = 0x301
    CSR_MEDELEG = 0x302
    CSR_MIDELEG = 0x303
    CSR_MIE = 0x304
    CSR_MTVEC = 0x305
    CSR_MCOUNTEREN = 0x306
    CSR_MSTATUSH = 0x310
    CSR_MSCRATCH = 0x340
    CSR_MEPC = 0x341
    CSR_MCAUSE = 0x342
    CSR_MTVAL = 0x343
    CSR_MIP = 0x344
    CSR_SSTATUS = 0x100
    CSR_SIE = 0x104
    CSR_STVEC = 0x105
    CSR_SCOUNTEREN = 0x106
    CSR_SSCRATCH = 0x140
    CSR_SEPC = 0x141
    CSR_SCAUSE = 0x142
    CSR_STVAL = 0x143
    CSR_SIP = 0x144
    CSR_SATP = 0x180

    # FP exception flags (fflags CSR bits)
    FFLAG_NV = 0x10  # Invalid operation
    FFLAG_DZ = 0x08  # Divide by zero
    FFLAG_OF = 0x04  # Overflow
    FFLAG_UF = 0x02  # Underflow
    FFLAG_NX = 0x01  # Inexact

    def __init__(self, rv_type=RV64):
        self.rv_type = rv_type
        self.int_regs = [0] * 32
        self.float_regs = [0.0] * 32
        self.vec_regs = [bytes(16) for _ in range(32)]
        self.pc = 0
        self._csrs = {}
        # Initialize privilege mode (start in Machine mode)
        self._csrs[self.MISCREG_PRV] = self.PRV_M
        # Initialize vector CSRs
        self._csrs[self.MISCREG_VL] = 0
        self._csrs[self.MISCREG_VTYPE] = 0
        self._csrs[self.MISCREG_VLENB] = 16
        # Initialize FP CSR
        self._csrs[self.CSR_FFLAGS] = 0
        self._csrs[self.CSR_FRM] = 0  # Round to nearest, ties to even
        # Initialize MISA (Machine ISA register)
        # RV64I + M + A + F + D + C + V (if supported)
        misa_val = (2 << 62)  # MXL=2 (RV64)
        misa_val |= (1 << 0)   # A extension
        misa_val |= (1 << 2)   # C extension
        misa_val |= (1 << 3)   # D extension
        misa_val |= (1 << 5)   # F extension
        misa_val |= (1 << 8)   # I extension
        misa_val |= (1 << 12)  # M extension
        misa_val |= (1 << 21)  # V extension
        self._csrs[self.MISCREG_MISA] = misa_val
        # Initialize trap CSRs
        self._csrs[self.MISCREG_MEPC] = 0
        self._csrs[self.MISCREG_SEPC] = 0
        self._csrs[self.MISCREG_MCAUSE] = 0
        self._csrs[self.MISCREG_SCAUSE] = 0
        self._csrs[self.MISCREG_MTVAL] = 0
        self._csrs[self.MISCREG_STVAL] = 0
        self._csrs[self.MISCREG_MTVEC] = 0
        self._csrs[self.MISCREG_STVEC] = 0
        # Initialize MSTATUS (Machine Status)
        mstatus = 0
        mstatus |= (1 << 3)   # MIE (Machine Interrupt Enable)
        mstatus |= (self.PRV_M << 11)  # MPP (Machine Previous Privilege)
        self._csrs[self.MISCREG_STATUS] = mstatus

    def read_misc_reg(self, idx):
        """Read misc register."""
        if idx in self._csrs:
            return self._csrs[idx]
        return 0

    def write_misc_reg(self, idx, value):
        """Write misc register."""
        self._csrs[idx] = value

    def get_vl(self):
        """Get vector length."""
        return self._csrs.get(self.MISCREG_VL, 0)

    def set_vl(self, value):
        """Set vector length."""
        self._csrs[self.MISCREG_VL] = value

    def get_vtype(self):
        """Get vector type."""
        return self._csrs.get(self.MISCREG_VTYPE, 0)

    def set_vtype(self, value):
        """Set vector type."""
        self._csrs[self.MISCREG_VTYPE] = value

    def get_fflags(self):
        """Get floating-point exception flags (fflags CSR)."""
        return self._csrs.get(self.CSR_FFLAGS, 0)

    def set_fflags(self, flags):
        """Set floating-point exception flags (fflags CSR).

        Args:
            flags: Bitmask of flags to set (NV, DZ, OF, UF, NX)
        """
        self._csrs[self.CSR_FFLAGS] = self.get_fflags() | flags

    def clear_fflags(self):
        """Clear all floating-point exception flags."""
        self._csrs[self.CSR_FFLAGS] = 0

    def get_frm(self):
        """Get floating-point rounding mode (frm CSR)."""
        return self._csrs.get(self.CSR_FRM, 0)

    def set_frm(self, mode):
        """Set floating-point rounding mode (frm CSR)."""
        self._csrs[self.CSR_FRM] = mode & 0x7


class ExecContext:
    """Full execution context implementation for generated RISC-V code."""

    def __init__(self, isa=None):
        if isa is None:
            isa = RiscvISA(RV64)
        self.isa = isa
        self.int_regs = [0] * 32
        self.float_regs = [0.0] * 32
        # Initialize vector registers with size from VLENB CSR
        vlenb = isa.read_misc_reg(MISCREG_VLENB)
        self.vec_regs = [bytes(vlenb) for _ in range(32)]
        self.pc = 0
        self.memory = {}
        # LR/SC reservation tracking
        self.lr_reservation = None

    def get_int_reg(self, idx: int) -> int:
        """Read integer register."""
        if idx == 0:
            return 0
        return self.int_regs[idx] & 0xFFFFFFFFFFFFFFFF

    def set_int_reg(self, idx: int, value: int) -> None:
        """Write integer register."""
        if idx != 0:
            self.int_regs[idx] = value & 0xFFFFFFFFFFFFFFFF

    def get_float_reg(self, idx: int) -> float:
        """Read float register."""
        return self.float_regs[idx]

    def set_float_reg(self, idx: int, value: float) -> None:
        """Write float register."""
        self.float_regs[idx] = value

    def get_vec_reg(self, idx: int) -> bytes:
        """Read vector register."""
        return self.vec_regs[idx]

    def set_vec_reg(self, idx: int, value: bytes) -> None:
        """Write vector register."""
        self.vec_regs[idx] = value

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

    def mem_read(self, addr: int, size: int) -> int:
        """Read memory."""
        value = 0
        for i in range(size):
            value |= self.memory.get(addr + i, 0) << (8 * i)
        return value

    def mem_write(self, addr: int, size: int, value: int) -> None:
        """Write memory.

        Also clears any LR reservation on the same cache line (64-byte aligned).
        """
        for i in range(size):
            self.memory[addr + i] = (value >> (8 * i)) & 0xFF
        # Clear LR reservation if writing to the same cache line
        if self.lr_reservation is not None:
            cache_line = addr & ~0x3F
            if cache_line == self.lr_reservation:
                self.lr_reservation = None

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
        self.lr_reservation = cache_line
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
        if self.lr_reservation == cache_line:
            # Reservation valid, perform the store
            self.mem_write(addr, size, value)
            # Clear the reservation
            self.lr_reservation = None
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
            old_val_signed = (old_val & 0xFFFFFFFF)
            if old_val_signed & 0x80000000:
                old_val_signed |= ~0xFFFFFFFF
            value_signed = (value & 0xFFFFFFFF)
            if value_signed & 0x80000000:
                value_signed |= ~0xFFFFFFFF
        else:
            old_val_signed = old_val
            value_signed = value

        # Compute new value based on operation
        if op == 'add':
            new_val = old_val_signed + value_signed
        elif op == 'swap':
            new_val = value
        elif op == 'xor':
            new_val = old_val ^ value
        elif op == 'or':
            new_val = old_val | value
        elif op == 'and':
            new_val = old_val & value
        elif op == 'min':
            new_val = old_val_signed if old_val_signed < value_signed else value_signed
        elif op == 'max':
            new_val = old_val_signed if old_val_signed > value_signed else value_signed
        elif op == 'minu':
            new_val = old_val if old_val < value else value
        elif op == 'maxu':
            new_val = old_val if old_val > value else value
        else:
            raise ValueError(f"Unknown AMO operation: {op}")

        # Write new value (also clears any LR reservation on this cache line)
        self.mem_write(addr, size, new_val)
        cache_line = addr & ~0x3F
        if self.lr_reservation == cache_line:
            self.lr_reservation = None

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
        return PCState(self.pc, self.get_npc())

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
        return self.isa.read_misc_reg(MISCREG_VLENB)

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
        self.isa.write_misc_reg(MISCREG_VLENB, value)
        # Resize existing vector registers
        new_regs = []
        for reg in self.vec_regs:
            if len(reg) < value:
                # Extend with zeros
                new_regs.append(reg + bytes(value - len(reg)))
            else:
                # Truncate
                new_regs.append(reg[:value])
        self.vec_regs = new_regs

    def get_pc(self):
        """Get program counter."""
        return self.pc

    def set_pc(self, value):
        """Set program counter."""
        self.pc = value & 0xFFFFFFFFFFFFFFFF

    def get_npc(self):
        """Get next program counter."""
        return self.pc + 4

    def set_npc(self, value):
        """Set next program counter."""
        self.pc = value & 0xFFFFFFFFFFFFFFFF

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
            a_nan = _is_nan_f32(a_bits)
            b_nan = _is_nan_f32(b_bits) if b_bits is not None else False
            c_nan = _is_nan_f32(c_bits) if c_bits is not None else False
        else:
            a_nan = _is_nan_f64(a_bits)
            b_nan = _is_nan_f64(b_bits) if b_bits is not None else False
            c_nan = _is_nan_f64(c_bits) if c_bits is not None else False

        if a_nan or b_nan or c_nan:
            # Propagate NaN
            if a_nan:
                result = fa
            elif b_nan:
                result = fb
            else:
                result = fc
        elif op == 'add':
            result = fa + fb
            flags = _detect_fp_exceptions(result, a_bits, b_bits, 'add', is_f32)
        elif op == 'sub':
            result = fa - fb
            flags = _detect_fp_exceptions(result, a_bits, b_bits, 'sub', is_f32)
        elif op == 'mul':
            result = fa * fb
            flags = _detect_fp_exceptions(result, a_bits, b_bits, 'mul', is_f32)
        elif op == 'div':
            if fb == 0.0:
                flags |= FFLAG_DZ
                if fa == 0.0:
                    result = float('nan')  # 0/0 = NaN
                    flags |= FFLAG_NV
                elif fa > 0:
                    result = float('inf')
                else:
                    result = float('-inf')
            else:
                result = fa / fb
                flags = _detect_fp_exceptions(result, a_bits, b_bits, 'div', is_f32)
        elif op == 'sqrt':
            if fa < 0.0:
                result = float('nan')
                flags |= FFLAG_NV
            else:
                result = math.sqrt(fa)
                flags = _detect_fp_exceptions(result, a_bits, None, 'sqrt', is_f32)
        elif op == 'fma':
            result = fa * fb + fc
            flags = _detect_fp_exceptions(result, a_bits, b_bits, 'mul', is_f32)
            # FMA also has inexact flag
            flags |= FFLAG_NX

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
            cause = 9   # Environment call from S-mode
        else:  # PRV_U
            cause = 8   # Environment call from U-mode
        # Set MEPC to current PC
        self.isa.write_misc_reg(self.isa.MISCREG_MEPC, self.pc)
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
        self.isa.write_misc_reg(self.isa.MISCREG_MEPC, self.pc)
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
        status &= ~(1 << 3)   # Clear MIE
        status |= (mpie << 3) # Set MIE = MPIE
        status |= (1 << 7)    # Set MPIE = 1
        status &= ~(0x3 << 11)  # Clear MPP
        status |= (self.isa.PRV_U << 11)  # Set MPP = U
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
        status &= ~(1 << 1)   # Clear SIE
        status |= (spie << 1) # Set SIE = SPIE
        status |= (1 << 5)    # Set SPIE = 1
        status &= ~(1 << 8)   # Clear SPP (set to U)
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
    def get_vlmax(vtype, vlen=128):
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


def get_vlmax(vtype, vlen=128):
    """Get maximum vector length."""
    return VTYPE.get_vlmax(vtype, vlen)


def get_new_vtype(old_vtype, new_vtype, elen=None):
    """Get new vtype value."""
    return VTYPE.get_new_vtype(old_vtype, new_vtype, elen)


def get_new_vl(avl, vlmax, vtype, rd_bits=None, rs1_bits=None):
    """Get new vector length."""
    return VTYPE.get_new_vl(avl, vlmax, vtype, rd_bits, rs1_bits)


# Additional MISCREG constants for generated code
MISCREG_SENVCFG = 0x10A
MISCREG_HSTATUS = 0x600
MISCREG_VSEPC = 0x245
MISCREG_JVT = 0x17
MISCREG_FFLAGS_EXE = 0x001

# Module-level aliases for vector CSRs (for imports)
MISCREG_VL = 0xC20
MISCREG_VTYPE = 0xC21
MISCREG_VLENB = 0xC22
MISCREG_PRV = 1
MISCREG_ISA = 0
MISCREG_STATUS = 2

# Additional CSR constants for backward compatibility
CSR_SSTATUS = 0x100
CSR_SIE = 0x104
CSR_STVEC = 0x105
CSR_SSCRATCH = 0x140
CSR_SEPC = 0x141
CSR_SCAUSE = 0x142
CSR_STVAL = 0x143
CSR_SIP = 0x144
CSR_SATP = 0x180
CSR_MVENDORID = 0xF11
CSR_MARCHID = 0xF12
CSR_MIMPID = 0xF13
CSR_MHARTID = 0xF14
CSR_MSTATUS = 0x300
CSR_MISA = 0x301
CSR_MEDELEG = 0x302
CSR_MIDELEG = 0x303
CSR_MIE = 0x304
CSR_MTVEC = 0x305
CSR_MSCRATCH = 0x340
CSR_MEPC = 0x341
CSR_MCAUSE = 0x342
CSR_MTVAL = 0x343
CSR_MIP = 0x344
CSR_MCOUNTEREN = 0x306
CSR_PMPCFG0 = 0x3A0
CSR_PMPADDR00 = 0x3B0
CSR_MCYCLE = 0xB00
CSR_MINSTRET = 0xB02
CSR_VSTART = 0x008
CSR_JVT = 0x017


# Float conversion helpers
def float_to_bits(f, sew=64):
    """Convert Python float to IEEE 754 bits based on element width.

    Args:
        f: Python float
        sew: Selected element width in bits (16, 32, or 64)
    """
    import struct

    if sew == 16:
        return float16_to_bits(f)
    elif sew == 32:
        return float32_to_bits(f)
    else:  # sew == 64 or default
        return struct.unpack("<Q", struct.pack("<d", f))[0]


def bits_to_float(b, sew=64):
    """Convert IEEE 754 bits to Python float based on element width.

    Args:
        b: Raw bits
        sew: Selected element width in bits (16, 32, or 64)
    """
    import struct

    if sew == 16:
        return bits_to_float16(b)
    elif sew == 32:
        return bits_to_float32(b)
    else:  # sew == 64 or default
        return struct.unpack("<d", struct.pack("<Q", b))[0]


def float32_to_bits(f):
    """Convert Python float to 32-bit IEEE 754 bits."""
    import struct

    return struct.unpack("<I", struct.pack("<f", f))[0]


def bits_to_float32(b):
    """Convert 32-bit IEEE 754 bits to Python float."""
    import struct

    return struct.unpack("<f", struct.pack("<I", b))[0]


def float64_to_bits(f):
    """Convert Python float to 64-bit IEEE 754 bits (same as float_to_bits)."""
    import struct

    return struct.unpack("<Q", struct.pack("<d", f))[0]


def bits_to_float64(b):
    """Convert 64-bit IEEE 754 bits to Python float (same as bits_to_float)."""
    import struct

    return struct.unpack("<d", struct.pack("<Q", b))[0]


def float16_to_bits(f):
    """Convert float to IEEE 754 half-precision bits."""
    import math
    import struct

    if math.isnan(f):
        return 0x7E00
    if math.isinf(f):
        return 0xFC00 if f < 0 else 0x7C00
    if f == 0.0:
        return 0x8000 if math.copysign(1.0, f) < 0 else 0x0000
    # Convert through float32 as intermediate
    f32 = struct.unpack("<I", struct.pack("<f", f))[0]
    sign = (f32 >> 31) & 1
    exp = ((f32 >> 23) & 0xFF) - 127
    frac = f32 & 0x7FFFFF
    if exp == -127:  # Denormal
        return (sign << 15) | (0 << 10) | (frac >> 13)
    # Normal number - convert exponent
    new_exp = exp + 15
    if new_exp <= 0:  # Underflow to denormal
        return (
            (sign << 15)
            | (0 << 10)
            | ((frac | 0x800000) >> (13 - new_exp + 1))
        )
    if new_exp >= 31:  # Overflow to infinity
        return (sign << 15) | (0x1F << 10) | 0
    return (sign << 15) | (new_exp << 10) | (frac >> 13)


def bits_to_float16(b):
    """Convert IEEE 754 half-precision bits to float."""
    import math
    import struct

    sign = (b >> 15) & 1
    exp = (b >> 10) & 0x1F
    frac = b & 0x3FF
    if exp == 0x1F:
        if frac == 0:
            return float("-inf") if sign else float("inf")
        return float("nan")
    if exp == 0:
        if frac == 0:
            return -0.0 if sign else 0.0
        # Denormal
        f32 = (sign << 31) | ((exp + 127 - 1) << 23) | (frac << 13)
    else:
        f32 = (sign << 31) | ((exp + 127 - 15) << 23) | (frac << 13)
    return struct.unpack("<f", struct.pack("<I", f32))[0]
