"""
Floating-point support for RISC-V ISA.

Contains IEEE 754 softfloat implementation, FP operations, conversions,
classification, rounding modes, and FPU status management.
"""

import math
import struct
from fractions import Fraction

# FP exception flags (fflags CSR bits)
FFLAG_NV = 0x10  # Invalid operation
FFLAG_DZ = 0x08  # Divide by zero
FFLAG_OF = 0x04  # Overflow
FFLAG_UF = 0x02  # Underflow
FFLAG_NX = 0x01  # Inexact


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


def _f32_bits_to_float(bits):
    """Convert 32-bit IEEE 754 to Python float."""
    return struct.unpack(">f", struct.pack(">I", bits & 0xFFFFFFFF))[0]


def _f32_float_to_bits(f):
    """Convert Python float to 32-bit IEEE 754."""
    return struct.unpack(">I", struct.pack(">f", f))[0]


def _f64_bits_to_float(bits):
    """Convert 64-bit IEEE 754 to Python float."""
    return struct.unpack(">d", struct.pack(">Q", bits & 0xFFFFFFFFFFFFFFFF))[0]


def _f64_float_to_bits(f):
    """Convert Python float to 64-bit IEEE 754."""
    return struct.unpack(">Q", struct.pack(">d", f))[0]


# FP exception detection helpers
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


def _detect_fp_exceptions(
    result, original_a=None, original_b=None, op=None, is_f32=True
):
    """Detect FP exceptions from operation result.

    Args:
        result: The FP result value (Python float)
        original_a, original_b: Original input values (for detecting invalid ops)
        op: Operation type ('add', 'sub', 'mul', 'div', 'sqrt')
        is_f32: True for f32, False for f64

    Returns:
        Bitmask of exception flags
    """
    flags = 0

    # Check for invalid operation (NaN result from non-NaN inputs)
    if math.isnan(result):
        # NaN from operation (not from NaN input)
        if original_a is not None and original_b is not None:
            a_nan = (
                isNaNF32UI(original_a) if is_f32 else isNaNF64UI(original_a)
            )
            b_nan = (
                isNaNF32UI(original_b) if is_f32 else isNaNF64UI(original_b)
            )
            if not a_nan and not b_nan:
                flags |= FFLAG_NV

    # Check for infinity results that indicate overflow
    if math.isinf(result):
        if op in ("add", "sub", "mul"):
            # Could be legitimate infinity or overflow
            a_inf = False
            b_inf = False
            if original_a is not None:
                a_inf = (
                    _is_inf_f32(original_a)
                    if is_f32
                    else _is_inf_f64(original_a)
                )
            if original_b is not None:
                b_inf = (
                    _is_inf_f32(original_b)
                    if is_f32
                    else _is_inf_f64(original_b)
                )
            # Inf result without inf inputs = overflow
            if not a_inf and not b_inf:
                flags |= FFLAG_OF

    # Check for divide by zero
    if op == "div" and math.isinf(result):
        a_zero = (original_a == 0) if original_a is not None else False
        b_zero = (original_b == 0) if original_b is not None else False
        if not a_zero and b_zero:
            flags |= FFLAG_DZ

    # Check for underflow (result too small to represent as normal)
    if result != 0 and abs(result) < (
        1.17549435e-38 if is_f32 else 2.2250738585072014e-308
    ):
        flags |= FFLAG_UF

    # Check for inexact (almost all operations are inexact)
    # We check if result is a "nice" number that would be exact
    if not math.isnan(result) and not math.isinf(result) and result != 0:
        # Simple heuristic: if result is not integer and not simple fraction
        # This is a simplification - full IEEE 754 would check rounding
        if op in ("add", "sub", "mul", "div", "sqrt"):
            flags |= FFLAG_NX

    return flags


class _FpResult(int):
    """IEEE-754 operation result: int-compatible bits value + exception flags.

    The int subclass keeps ``Fd_bits = f32_div(...)`` call sites working
    unchanged (the value IS the result bits), while ``.flags`` carries the 5
    IEEE-754 exception-flag bits (NV/DZ/OF/UF/NX, see FFLAG_*) for the D3
    fflags-accumulation consumer.
    """

    def __new__(cls, bits, flags=0):
        obj = int.__new__(cls, int(bits))
        obj.flags = int(flags)
        return obj


def _f32_operand_bits(v):
    """Normalize an f32 op operand to raw 32-bit IEEE-754 bits.

    Accepts f32/freg wrappers (raw bits in ``.v``), plain ints (raw bits), or
    floats (value, converted via the struct round-trip).
    """
    if isinstance(v, (f32, freg)):
        return v.v & 0xFFFFFFFF
    if isinstance(v, int) and not isinstance(v, bool):
        return v & 0xFFFFFFFF
    return _f32_float_to_bits(float(v))


def _f64_operand_bits(v):
    """Normalize an f64 op operand to raw 64-bit IEEE-754 bits."""
    if isinstance(v, (f64, freg)):
        return v.v & 0xFFFFFFFFFFFFFFFF
    if isinstance(v, int) and not isinstance(v, bool):
        return v & 0xFFFFFFFFFFFFFFFF
    return _f64_float_to_bits(float(v))


def _f16_operand_bits(v):
    """Normalize an f16 op operand to raw 16-bit IEEE-754 bits."""
    if isinstance(v, (f16, freg)):
        return v.v & 0xFFFF
    if isinstance(v, int) and not isinstance(v, bool):
        return v & 0xFFFF
    return float16_to_bits(float(v))


def _f32_bits_to_fraction(bits):
    """Exact rational value of an f32 bit pattern (finite inputs only)."""
    sign = (bits >> 31) & 1
    exp = (bits >> 23) & 0xFF
    frac = bits & 0x7FFFFF
    if exp == 0:
        val = Fraction(frac, 1 << 149)  # zero or subnormal
    else:
        val = Fraction((1 << 23) | frac, 1 << 23) * (
            Fraction(2) ** (exp - 127)
        )
    return -val if sign else val


def _f64_bits_to_fraction(bits):
    """Exact rational value of an f64 bit pattern (finite inputs only)."""
    sign = (bits >> 63) & 1
    exp = (bits >> 52) & 0x7FF
    frac = bits & 0xFFFFFFFFFFFFF
    if exp == 0:
        val = Fraction(frac, 1 << 1074)  # zero or subnormal
    else:
        val = Fraction((1 << 52) | frac, 1 << 52) * (
            Fraction(2) ** (exp - 1023)
        )
    return -val if sign else val


def _f16_bits_to_fraction(bits):
    """Exact rational value of an f16 bit pattern (finite inputs only)."""
    sign = (bits >> 15) & 1
    exp = (bits >> 10) & 0x1F
    frac = bits & 0x3FF
    if exp == 0:
        val = Fraction(frac, 1 << 24)  # zero or subnormal
    else:
        val = Fraction((1 << 10) | frac, 1 << 10) * (Fraction(2) ** (exp - 15))
    return -val if sign else val


def _fdiv_diag(op, a_bits, b_bits, result, flags):
    """Env-gated (BGE_DEBUG) diagnostic for IEEE-division special cases."""
    import os

    if os.environ.get("BGE_DEBUG") and flags:
        print(
            f"[fp-div] {op}(0x{a_bits:x}, 0x{b_bits:x}) -> "
            f"0x{int(result):x} fflags=0x{flags:x}",
            flush=True,
        )


def _f32_div_bits(a_bits, b_bits):
    """IEEE-754 f32 division over raw bit patterns (RNE).

    Returns ``_FpResult(result_bits, flags)``. The sign of a zero/inf result
    is the XOR of the RAW input sign bits (bit-level, not float equality);
    0/0 and inf/0 produce the canonical NaN (0x7FC00000). Flags carry the 5
    IEEE exception bits for D3.
    """
    sign_a = (a_bits >> 31) & 1
    sign_b = (b_bits >> 31) & 1
    sign = sign_a ^ sign_b
    exp_a = (a_bits >> 23) & 0xFF
    exp_b = (b_bits >> 23) & 0xFF
    frac_a = a_bits & 0x7FFFFF
    frac_b = b_bits & 0x7FFFFF
    INF_EXP = 0xFF
    a_zero = (exp_a == 0) and (frac_a == 0)
    b_zero = (exp_b == 0) and (frac_b == 0)
    a_inf = (exp_a == INF_EXP) and (frac_a == 0)
    b_inf = (exp_b == INF_EXP) and (frac_b == 0)
    a_nan = (exp_a == INF_EXP) and (frac_a != 0)
    b_nan = (exp_b == INF_EXP) and (frac_b != 0)

    if a_nan or b_nan:
        _fdiv_diag("f32_div", a_bits, b_bits, defaultNaNF32UI, FFLAG_NV)
        return _FpResult(defaultNaNF32UI, FFLAG_NV)
    if a_zero and b_zero:
        _fdiv_diag("f32_div", a_bits, b_bits, defaultNaNF32UI, FFLAG_NV)
        return _FpResult(defaultNaNF32UI, FFLAG_NV)  # 0/0 -> canonical NaN
    if b_zero:
        if a_inf:
            _fdiv_diag("f32_div", a_bits, b_bits, defaultNaNF32UI, FFLAG_NV)
            return _FpResult(defaultNaNF32UI, FFLAG_NV)  # inf/0 -> NaN
        _fdiv_diag(
            "f32_div",
            a_bits,
            b_bits,
            (sign << 31) | (INF_EXP << 23),
            FFLAG_DZ,
        )
        return _FpResult((sign << 31) | (INF_EXP << 23), FFLAG_DZ)  # +-Inf
    if a_inf:
        return _FpResult((sign << 31) | (INF_EXP << 23), 0)  # +-Inf
    if b_inf:
        return _FpResult(sign << 31, 0)  # +-0
    if a_zero:
        return _FpResult(sign << 31, 0)  # +-0

    # Finite / finite: RNE division via the struct round-trip.
    fa = _f32_bits_to_float(a_bits)
    fb = _f32_bits_to_float(b_bits)
    result_bits = _f32_float_to_bits(fa / fb)

    flags = 0
    exp_r = (result_bits >> 23) & 0xFF
    frac_r = result_bits & 0x7FFFFF
    if exp_r == INF_EXP and frac_r == 0:
        flags |= FFLAG_OF | FFLAG_NX  # overflow to +-Inf
    else:
        q_exact = _f32_bits_to_fraction(a_bits) / _f32_bits_to_fraction(b_bits)
        q_round = _f32_bits_to_fraction(result_bits)
        if q_exact != q_round:
            flags |= FFLAG_NX
            if abs(q_exact) < Fraction(1, 1 << 126):
                flags |= FFLAG_UF  # tiny + inexact = underflow
    _fdiv_diag("f32_div", a_bits, b_bits, result_bits, flags)
    return _FpResult(result_bits, flags)


def _f64_div_bits(a_bits, b_bits):
    """IEEE-754 f64 division over raw bit patterns (RNE)."""
    sign_a = (a_bits >> 63) & 1
    sign_b = (b_bits >> 63) & 1
    sign = sign_a ^ sign_b
    exp_a = (a_bits >> 52) & 0x7FF
    exp_b = (b_bits >> 52) & 0x7FF
    frac_a = a_bits & 0xFFFFFFFFFFFFF
    frac_b = b_bits & 0xFFFFFFFFFFFFF
    INF_EXP = 0x7FF
    a_zero = (exp_a == 0) and (frac_a == 0)
    b_zero = (exp_b == 0) and (frac_b == 0)
    a_inf = (exp_a == INF_EXP) and (frac_a == 0)
    b_inf = (exp_b == INF_EXP) and (frac_b == 0)
    a_nan = (exp_a == INF_EXP) and (frac_a != 0)
    b_nan = (exp_b == INF_EXP) and (frac_b != 0)

    if a_nan or b_nan:
        _fdiv_diag("f64_div", a_bits, b_bits, defaultNaNF64UI, FFLAG_NV)
        return _FpResult(defaultNaNF64UI, FFLAG_NV)
    if a_zero and b_zero:
        _fdiv_diag("f64_div", a_bits, b_bits, defaultNaNF64UI, FFLAG_NV)
        return _FpResult(defaultNaNF64UI, FFLAG_NV)  # 0/0 -> canonical NaN
    if b_zero:
        if a_inf:
            _fdiv_diag("f64_div", a_bits, b_bits, defaultNaNF64UI, FFLAG_NV)
            return _FpResult(defaultNaNF64UI, FFLAG_NV)  # inf/0 -> NaN
        _fdiv_diag(
            "f64_div",
            a_bits,
            b_bits,
            (sign << 63) | (INF_EXP << 52),
            FFLAG_DZ,
        )
        return _FpResult((sign << 63) | (INF_EXP << 52), FFLAG_DZ)  # +-Inf
    if a_inf:
        return _FpResult((sign << 63) | (INF_EXP << 52), 0)  # +-Inf
    if b_inf:
        return _FpResult(sign << 63, 0)  # +-0
    if a_zero:
        return _FpResult(sign << 63, 0)  # +-0

    # Finite / finite: RNE division via the struct round-trip.
    fa = _f64_bits_to_float(a_bits)
    fb = _f64_bits_to_float(b_bits)
    result_bits = _f64_float_to_bits(fa / fb)

    flags = 0
    exp_r = (result_bits >> 52) & 0x7FF
    frac_r = result_bits & 0xFFFFFFFFFFFFF
    if exp_r == INF_EXP and frac_r == 0:
        flags |= FFLAG_OF | FFLAG_NX  # overflow to +-Inf
    else:
        q_exact = _f64_bits_to_fraction(a_bits) / _f64_bits_to_fraction(b_bits)
        q_round = _f64_bits_to_fraction(result_bits)
        if q_exact != q_round:
            flags |= FFLAG_NX
            if abs(q_exact) < Fraction(1, 1 << 1022):
                flags |= FFLAG_UF  # tiny + inexact = underflow
    _fdiv_diag("f64_div", a_bits, b_bits, result_bits, flags)
    return _FpResult(result_bits, flags)


def _f16_div_bits(a_bits, b_bits):
    """IEEE-754 f16 division over raw bit patterns (RNE, via f32)."""
    sign_a = (a_bits >> 15) & 1
    sign_b = (b_bits >> 15) & 1
    sign = sign_a ^ sign_b
    exp_a = (a_bits >> 10) & 0x1F
    exp_b = (b_bits >> 10) & 0x1F
    frac_a = a_bits & 0x3FF
    frac_b = b_bits & 0x3FF
    INF_EXP = 0x1F
    a_zero = (exp_a == 0) and (frac_a == 0)
    b_zero = (exp_b == 0) and (frac_b == 0)
    a_inf = (exp_a == INF_EXP) and (frac_a == 0)
    b_inf = (exp_b == INF_EXP) and (frac_b == 0)
    a_nan = (exp_a == INF_EXP) and (frac_a != 0)
    b_nan = (exp_b == INF_EXP) and (frac_b != 0)

    if a_nan or b_nan:
        return _FpResult(defaultNaNF16UI, FFLAG_NV)
    if a_zero and b_zero:
        return _FpResult(defaultNaNF16UI, FFLAG_NV)  # 0/0 -> canonical NaN
    if b_zero:
        if a_inf:
            return _FpResult(defaultNaNF16UI, FFLAG_NV)  # inf/0 -> NaN
        return _FpResult((sign << 15) | (INF_EXP << 10), FFLAG_DZ)  # +-Inf
    if a_inf:
        return _FpResult((sign << 15) | (INF_EXP << 10), 0)  # +-Inf
    if b_inf:
        return _FpResult(sign << 15, 0)  # +-0
    if a_zero:
        return _FpResult(sign << 15, 0)  # +-0

    # Finite / finite: RNE division via the f16 round-trip.
    fa = bits_to_float16(a_bits)
    fb = bits_to_float16(b_bits)
    result_bits = float16_to_bits(fa / fb)

    flags = 0
    exp_r = (result_bits >> 10) & 0x1F
    frac_r = result_bits & 0x3FF
    if exp_r == INF_EXP and frac_r == 0:
        flags |= FFLAG_OF | FFLAG_NX  # overflow to +-Inf
    else:
        q_exact = _f16_bits_to_fraction(a_bits) / _f16_bits_to_fraction(b_bits)
        q_round = _f16_bits_to_fraction(result_bits)
        if q_exact != q_round:
            flags |= FFLAG_NX
            if abs(q_exact) < Fraction(1, 1 << 14):
                flags |= FFLAG_UF  # tiny + inexact = underflow
    return _FpResult(result_bits, flags)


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
    """IEEE-754 f32 division (RNE).

    Accepts f32/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f32_div_bits(_f32_operand_bits(a), _f32_operand_bits(b))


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
    """IEEE-754 f64 division (RNE).

    Accepts f64/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f64_div_bits(_f64_operand_bits(a), _f64_operand_bits(b))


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
    """IEEE-754 f16 division (RNE, via f32).

    Accepts f16/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f16_div_bits(_f16_operand_bits(a), _f16_operand_bits(b))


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
# Note: These are simplified stubs that don't perform proper signed/unsigned conversion.
# All variants for each float width have identical implementations.


def _int_to_f32(i):
    """Convert integer to f32 - simplified stub."""
    return freg(int(i) & 0xFFFFFFFF).v


def _int_to_f64(i):
    """Convert integer to f64 - simplified stub."""
    return freg(int(i)).v


def _int_to_f16(i):
    """Convert integer to f16 - simplified stub."""
    return freg(int(i) & 0xFFFF).v


# Aliases for API compatibility
i32_to_f32 = _int_to_f32
ui32_to_f32 = _int_to_f32
i64_to_f32 = _int_to_f32
ui64_to_f32 = _int_to_f32

i32_to_f64 = _int_to_f64
ui32_to_f64 = _int_to_f64
i64_to_f64 = _int_to_f64
ui64_to_f64 = _int_to_f64

i32_to_f16 = _int_to_f16
ui32_to_f16 = _int_to_f16
i64_to_f16 = _int_to_f16
ui64_to_f16 = _int_to_f16


# Rounding modes
RM_RNE = 0  # Round to Nearest, ties to Even
RM_RTZ = 1  # Round towards Zero
RM_RDN = 2  # Round Down (towards -Infinity)
RM_RUP = 3  # Round Up (towards +Infinity)
RM_RMM = 4  # Round to Nearest, ties to Max Magnitude


def _apply_rounding(val, rm, exact, is_signed=True, bits=32):
    """Apply rounding mode to float value for integer conversion.

    Args:
        val: Float value to convert
        rm: Rounding mode (0-4)
        exact: Whether to raise exception if inexact
        is_signed: Whether target integer is signed
        bits: Bit width of target integer

    Returns:
        Rounded integer value
    """
    # Determine min/max values
    if is_signed:
        max_val = (1 << (bits - 1)) - 1
        min_val = -(1 << (bits - 1))
    else:
        max_val = (1 << bits) - 1
        min_val = 0

    # Handle special cases
    if math.isnan(val):
        return 0  # NaN returns 0 for integer conversion
    if math.isinf(val):
        if val > 0:
            return max_val
        else:
            return min_val

    # Apply rounding mode
    if rm == RM_RNE:  # Round to nearest, ties to even
        # Use round() which rounds to nearest even in Python 3
        result = round(val)
    elif rm == RM_RTZ:  # Round towards zero
        result = int(val)
    elif rm == RM_RDN:  # Round down
        result = math.floor(val)
    elif rm == RM_RUP:  # Round up
        result = math.ceil(val)
    elif rm == RM_RMM:  # Round to nearest, ties away from zero
        if val >= 0:
            result = math.floor(val + 0.5)
        else:
            result = math.ceil(val - 0.5)
    else:
        result = int(val)  # Default to truncate

    # Clamp to valid range
    if result > max_val:
        return max_val
    if result < min_val:
        return min_val

    return result


def _f32_to_float(f):
    """Convert f32 freg to Python float."""
    return struct.unpack(">f", struct.pack(">I", f.v & 0xFFFFFFFF))[0]


def _f64_to_float(f):
    """Convert f64 freg to Python float."""
    return struct.unpack(">d", struct.pack(">Q", f.v & 0xFFFFFFFFFFFFFFFF))[0]


def _f16_to_float(f):
    """Convert f16 bits to Python float."""
    # f16: 1 sign bit, 5 exponent bits, 10 mantissa bits
    bits = f.v & 0xFFFF
    sign = (bits >> 15) & 1
    exp = (bits >> 10) & 0x1F
    mant = bits & 0x3FF

    if exp == 0:
        if mant == 0:
            # Zero
            return -0.0 if sign else 0.0
        # Subnormal
        val = mant * (2**-24)
        return -val if sign else val
    elif exp == 31:
        if mant == 0:
            return float("-inf") if sign else float("inf")
        else:
            return float("nan")
    else:
        # Normal
        val = (1 + mant / 1024.0) * (2 ** (exp - 15))
        return -val if sign else val


# Float to integer conversion functions
def f32_to_i32(f, rm=0, exact=False):
    """Convert f32 to signed 32-bit integer with rounding."""
    val = _f32_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=32)


def f32_to_ui32(f, rm=0, exact=False):
    """Convert f32 to unsigned 32-bit integer with rounding."""
    val = _f32_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=32) & 0xFFFFFFFF
    )


def f32_to_i64(f, rm=0, exact=False):
    """Convert f32 to signed 64-bit integer with rounding."""
    val = _f32_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=64)


def f32_to_ui64(f, rm=0, exact=False):
    """Convert f32 to unsigned 64-bit integer with rounding."""
    val = _f32_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=64)
        & 0xFFFFFFFFFFFFFFFF
    )


def f64_to_i32(f, rm=0, exact=False):
    """Convert f64 to signed 32-bit integer with rounding."""
    val = _f64_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=32)


def f64_to_ui32(f, rm=0, exact=False):
    """Convert f64 to unsigned 32-bit integer with rounding."""
    val = _f64_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=32) & 0xFFFFFFFF
    )


def f64_to_i64(f, rm=0, exact=False):
    """Convert f64 to signed 64-bit integer with rounding."""
    val = _f64_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=64)


def f64_to_ui64(f, rm=0, exact=False):
    """Convert f64 to unsigned 64-bit integer with rounding."""
    val = _f64_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=64)
        & 0xFFFFFFFFFFFFFFFF
    )


def f16_to_i32(f, rm=0, exact=False):
    """Convert f16 to signed 32-bit integer with rounding."""
    val = _f16_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=32)


def f16_to_ui32(f, rm=0, exact=False):
    """Convert f16 to unsigned 32-bit integer with rounding."""
    val = _f16_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=32) & 0xFFFFFFFF
    )


def f16_to_i64(f, rm=0, exact=False):
    """Convert f16 to signed 64-bit integer with rounding."""
    val = _f16_to_float(f)
    return _apply_rounding(val, rm, exact, is_signed=True, bits=64)


def f16_to_ui64(f, rm=0, exact=False):
    """Convert f16 to unsigned 64-bit integer with rounding."""
    val = _f16_to_float(f)
    return (
        _apply_rounding(val, rm, exact, is_signed=False, bits=64)
        & 0xFFFFFFFFFFFFFFFF
    )


# Float classification
def f32_classify(f):
    """Classify f32 value - returns bitfield per IEEE 754.

    Returns:
        Bit 0: -Infinity
        Bit 1: Negative normal
        Bit 2: Negative subnormal
        Bit 3: -0
        Bit 4: +0
        Bit 5: Positive subnormal
        Bit 6: Positive normal
        Bit 7: +Infinity
        Bit 8: Signaling NaN
        Bit 9: Quiet NaN
    """
    val = _f32_to_float(f)

    if math.isnan(val):
        # Check if signaling NaN (MSB of mantissa is 0 for signaling)
        mant_msb = (f.v >> 22) & 1
        return 0x200 if mant_msb else 0x100  # Quiet NaN : Signaling NaN
    if math.isinf(val):
        return 0x80 if val > 0 else 0x01  # +Inf : -Inf
    if val == 0.0:
        return 0x10 if math.copysign(1, val) > 0 else 0x08  # +0 : -0

    if math.isfinite(val):
        # Check if subnormal (exponent is 0)
        exp = (f.v >> 23) & 0xFF
        if exp == 0:
            return 0x20 if val > 0 else 0x04  # +subnormal : -subnormal
        else:
            return 0x40 if val > 0 else 0x02  # +normal : -normal

    return 0


def f64_classify(f):
    """Classify f64 value - returns bitfield per IEEE 754."""
    val = _f64_to_float(f)

    if math.isnan(val):
        mant_msb = (f.v >> 51) & 1
        return 0x200 if mant_msb else 0x100
    if math.isinf(val):
        return 0x80 if val > 0 else 0x01
    if val == 0.0:
        return 0x10 if math.copysign(1, val) > 0 else 0x08

    if math.isfinite(val):
        exp = (f.v >> 52) & 0x7FF
        if exp == 0:
            return 0x20 if val > 0 else 0x04
        else:
            return 0x40 if val > 0 else 0x02

    return 0


def f16_classify(f):
    """Classify f16 value - returns bitfield per IEEE 754."""
    val = _f16_to_float(f)

    bits = f.v & 0xFFFF
    exp = (bits >> 10) & 0x1F
    mant = bits & 0x3FF

    if exp == 31:  # NaN or Inf
        if mant == 0:
            return 0x80 if (bits >> 15) == 0 else 0x01
        else:
            mant_msb = (mant >> 9) & 1
            return 0x200 if mant_msb else 0x100
    if exp == 0:
        if mant == 0:
            return 0x10 if (bits >> 15) == 0 else 0x08
        else:
            return 0x20 if (bits >> 15) == 0 else 0x04
    else:
        return 0x40 if (bits >> 15) == 0 else 0x02


# NaN and special value detection
def isNaNF32UI(v):
    """Check if f32 bits represent NaN."""
    exp = (v >> 23) & 0xFF
    mant = v & 0x7FFFFF
    return exp == 0xFF and mant != 0


def isNaNF64UI(v):
    """Check if f64 bits represent NaN."""
    exp = (v >> 52) & 0x7FF
    mant = v & 0xFFFFFFFFFFFFF
    return exp == 0x7FF and mant != 0


def isNaNF16UI(v):
    """Check if f16 bits represent NaN."""
    exp = (v >> 10) & 0x1F
    mant = v & 0x3FF
    return exp == 31 and mant != 0


# Default NaN values
defaultNaNF32UI = 0x7FC00000
defaultNaNF64UI = 0x7FF8000000000000
defaultNaNF16UI = 0x7E00


def _apply_rounding_mode(val, rm):
    """Apply rounding mode to float value and return rounded integer result.

    Args:
        val: Float value to round
        rm: Rounding mode (RM_RNE, RM_RTZ, RM_RDN, RM_RUP, RM_RMM)

    Returns:
        Rounded integer value
    """
    if rm == RM_RNE:
        return round(val)
    elif rm == RM_RTZ:
        return int(val)
    elif rm == RM_RDN:
        return math.floor(val)
    elif rm == RM_RUP:
        return math.ceil(val)
    elif rm == RM_RMM:
        if val >= 0:
            return math.floor(val + 0.5)
        else:
            return math.ceil(val - 0.5)
    else:
        return int(val)


# Round-to-int functions
def f32_roundToInt(f, rm, exact):
    """Round f32 to integer value (still as float)."""
    val = _f32_to_float(f)

    if math.isnan(val) or math.isinf(val):
        return f

    result = _apply_rounding_mode(val, rm)

    bits = struct.unpack(">I", struct.pack(">f", float(result)))[0]
    return freg(bits)


def f64_roundToInt(f, rm, exact):
    """Round f64 to integer value (still as float)."""
    val = _f64_to_float(f)

    if math.isnan(val) or math.isinf(val):
        return f

    result = _apply_rounding_mode(val, rm)

    bits = struct.unpack(">Q", struct.pack(">d", float(result)))[0]
    return freg(bits)


def f16_roundToInt(f, rm, exact):
    """Round f16 to integer value (still as float)."""
    val = _f16_to_float(f)

    if math.isnan(val) or math.isinf(val):
        return f

    result = _apply_rounding_mode(val, rm)

    # Convert result back to f16
    return _float_to_f16(result)


def _float_to_f16(val):
    """Convert Python float to f16 freg."""
    if math.isnan(val):
        return freg(0x7E00)
    if math.isinf(val):
        return freg(0xFC00 if val < 0 else 0x7C00)
    if val == 0.0:
        return freg(0x8000 if math.copysign(1, val) < 0 else 0x0000)

    # Use double precision and convert
    # f16 has 5 exponent bits (bias 15) and 10 mantissa bits
    sign = 0 if val >= 0 else 1
    val = abs(val)

    if val < 6.1035e-5:  # 2^-14 (smallest subnormal)
        return freg(0x8000 if sign else 0x0000)  # Underflow to zero

    # Extract exponent and mantissa
    exp = int(math.floor(math.log2(val)))
    mant = val / (2**exp) - 1.0

    # Apply f16 bias (15)
    exp_biased = exp + 15

    if exp_biased <= 0:  # Subnormal
        mant_val = int(val * (2**24))  # 2^(23 + 1) for subnormal
        return freg((sign << 15) | mant_val)
    elif exp_biased >= 31:  # Overflow to infinity
        return freg(0xFC00 if sign else 0x7C00)
    else:  # Normal
        mant_val = int(mant * 1024)  # 10 bits
        return freg((sign << 15) | (exp_biased << 10) | mant_val)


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


# Float conversion helpers
def float_to_bits(f, sew=64):
    """Convert Python float to IEEE 754 bits based on element width.

    Args:
        f: Python float
        sew: Selected element width in bits (16, 32, or 64)
    """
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
    if sew == 16:
        return bits_to_float16(b)
    elif sew == 32:
        return bits_to_float32(b)
    else:  # sew == 64 or default
        return struct.unpack("<d", struct.pack("<Q", b))[0]


def float32_to_bits(f):
    """Convert Python float to 32-bit IEEE 754 bits."""
    return struct.unpack("<I", struct.pack("<f", f))[0]


def bits_to_float32(b):
    """Convert 32-bit IEEE 754 bits to Python float."""
    return struct.unpack("<f", struct.pack("<I", b))[0]


def float64_to_bits(f):
    """Convert Python float to 64-bit IEEE 754 bits (same as float_to_bits)."""
    return struct.unpack("<Q", struct.pack("<d", f))[0]


def bits_to_float64(b):
    """Convert 64-bit IEEE 754 bits to Python float (same as bits_to_float)."""
    return struct.unpack("<d", struct.pack("<Q", b))[0]


def float16_to_bits(f):
    """Convert float to IEEE 754 half-precision bits."""
    if math.isnan(f):
        return 0x7E00
    if math.isinf(f):
        return 0xFC00 if f < 0 else 0x7C00
    if f == 0.0:
        return 0x8000 if math.copysign(1.0, f) < 0 else 0x0000
    # Convert through float32 as intermediate
    f32_bits = struct.unpack("<I", struct.pack("<f", f))[0]
    sign = (f32_bits >> 31) & 1
    exp = ((f32_bits >> 23) & 0xFF) - 127
    frac = f32_bits & 0x7FFFFF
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
        f32_bits = (sign << 31) | ((exp + 127 - 1) << 23) | (frac << 13)
    else:
        f32_bits = (sign << 31) | ((exp + 127 - 15) << 23) | (frac << 13)
    return struct.unpack("<f", struct.pack("<I", f32_bits))[0]
