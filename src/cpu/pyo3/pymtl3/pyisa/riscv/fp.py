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


# Floating-point operations with IEEE 754 compliance.
# R2-A (2026-08-10): every arith/sqrt/FMA helper returns ``_FpResult(bits,
# flags)`` — the int subclass keeps ``int(helper(...))`` call sites working
# while ``.flags`` carries the 5 IEEE exception bits for the fflags chain.


def f32_add(a, b):
    """IEEE-754 f32 addition (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "add"
    )


def f32_sub(a, b):
    """IEEE-754 f32 subtraction (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "sub"
    )


def f32_mul(a, b):
    """IEEE-754 f32 multiplication (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "mul"
    )


def f32_div(a, b):
    """IEEE-754 f32 division (RNE).

    Accepts f32/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f32_div_bits(_f32_operand_bits(a), _f32_operand_bits(b))


def f32_mulAdd(a, b, c):
    """IEEE-754 f32 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        +1,
        +1,
    )


def f32_mulSub(a, b, c):
    """IEEE-754 f32 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        +1,
        -1,
    )


def f32_nmAdd(a, b, c):
    """IEEE-754 f32 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        -1,
        -1,
    )


def f32_nmSub(a, b, c):
    """IEEE-754 f32 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        -1,
        +1,
    )


def f32_sqrt(a):
    """IEEE-754 f32 square root (RNE) with exception flags."""
    return _sqrt_bits(_f32_operand_bits(a), _F32_FMT)


def f32_min(a, b):
    """IEEE-754 f32 minimum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, True
    )


def f32_max(a, b):
    """IEEE-754 f32 maximum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, False
    )


def f64_add(a, b):
    """IEEE-754 f64 addition (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "add"
    )


def f64_sub(a, b):
    """IEEE-754 f64 subtraction (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "sub"
    )


def f64_mul(a, b):
    """IEEE-754 f64 multiplication (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "mul"
    )


def f64_div(a, b):
    """IEEE-754 f64 division (RNE).

    Accepts f64/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f64_div_bits(_f64_operand_bits(a), _f64_operand_bits(b))


def f64_mulAdd(a, b, c):
    """IEEE-754 f64 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        +1,
        +1,
    )


def f64_mulSub(a, b, c):
    """IEEE-754 f64 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        +1,
        -1,
    )


def f64_nmAdd(a, b, c):
    """IEEE-754 f64 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        -1,
        -1,
    )


def f64_nmSub(a, b, c):
    """IEEE-754 f64 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        -1,
        +1,
    )


def f64_sqrt(a):
    """IEEE-754 f64 square root (RNE) with exception flags."""
    return _sqrt_bits(_f64_operand_bits(a), _F64_FMT)


def f64_min(a, b):
    """IEEE-754 f64 minimum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, True
    )


def f64_max(a, b):
    """IEEE-754 f64 maximum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, False
    )


def f16_add(a, b):
    """IEEE-754 f16 addition (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "add"
    )


def f16_sub(a, b):
    """IEEE-754 f16 subtraction (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "sub"
    )


def f16_mul(a, b):
    """IEEE-754 f16 multiplication (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "mul"
    )


def f16_div(a, b):
    """IEEE-754 f16 division (RNE, via f32).

    Accepts f16/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f16_div_bits(_f16_operand_bits(a), _f16_operand_bits(b))


def f16_mulAdd(a, b, c):
    """IEEE-754 f16 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        +1,
        +1,
    )


def f16_mulSub(a, b, c):
    """IEEE-754 f16 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        +1,
        -1,
    )


def f16_nmAdd(a, b, c):
    """IEEE-754 f16 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        -1,
        -1,
    )


def f16_nmSub(a, b, c):
    """IEEE-754 f16 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        -1,
        +1,
    )


def f16_sqrt(a):
    """IEEE-754 f16 square root (RNE, via f32) with exception flags."""
    return _sqrt_bits(_f16_operand_bits(a), _F16_FMT)


def f16_min(a, b):
    """IEEE-754 f16 minimum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, True
    )


def f16_max(a, b):
    """IEEE-754 f16 maximum (RISC-V §8.4) with exception flags."""
    return _minmax_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, False
    )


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


def is_signaling_nan_bits(bits, sew):
    """True if `bits` (sew = 16/32/64 float width) encode a signaling NaN.

    Matches softfloat specialize.h (f16 bit 9, f32 bit 22, f64 bit 51
    mantissa-MSB clear: an all-ones exponent, nonzero mantissa, and the quiet
    bit clear). Must read the SOURCE bits, because the host widening in
    bits_to_float16/32/64 quiets sNaNs (verified: 0x7F800001 -> 0x7FC00001).
    """
    if sew == 16:
        return isNaNF16UI(bits) and not (bits & 0x0200)
    if sew == 32:
        return isNaNF32UI(bits) and not (bits & 0x00400000)
    return isNaNF64UI(bits) and not (bits & 0x0008000000000000)


# Default NaN values
defaultNaNF32UI = 0x7FC00000
defaultNaNF64UI = 0x7FF8000000000000
defaultNaNF16UI = 0x7E00


# ---------------------------------------------------------------------------
# R2-A/R2-B (2026-08-10): IEEE-754 flag-complete arithmetic + bit-level
# fmin/fmax. Generic exact-Fraction helpers shared by the f32/f64/f16
# wrappers. Per-format descriptor dicts feed the generic cores.
# ---------------------------------------------------------------------------

_F32_FMT = {
    "nbits": 32,
    "frac_bits": 23,
    "exp_bits": 8,
    "bias": 127,
    "emin": -126,
    "emax": 127,
    "inf_exp": 0xFF,
    "frac_mask": 0x7FFFFF,
    "exp_mask": 0xFF,
    "default_nan": defaultNaNF32UI,
    "min_normal": Fraction(1, 1 << 126),
    "bits_to_float": _f32_bits_to_float,
    "float_to_bits": _f32_float_to_bits,
    "bits_to_fraction": _f32_bits_to_fraction,
    "max_finite_bits": 0x7F7FFFFF,
}

_F64_FMT = {
    "nbits": 64,
    "frac_bits": 52,
    "exp_bits": 11,
    "bias": 1023,
    "emin": -1022,
    "emax": 1023,
    "inf_exp": 0x7FF,
    "frac_mask": 0xFFFFFFFFFFFFF,
    "exp_mask": 0x7FF,
    "default_nan": defaultNaNF64UI,
    "min_normal": Fraction(1, 1 << 1022),
    "bits_to_float": _f64_bits_to_float,
    "float_to_bits": _f64_float_to_bits,
    "bits_to_fraction": _f64_bits_to_fraction,
    "max_finite_bits": 0x7FEFFFFFFFFFFFFF,
}

# _F16_FMT is defined at the end of this module (after float16_to_bits /
# bits_to_float16, which it references at module-load time).


def _frac_norm(q):
    """Normalize a positive Fraction q into [1, 2): returns (q_norm, e) with
    q = q_norm * 2^e. The bit_length seed already IS the exponent; divide q by
    2^e once, then adjust by at most one step for the approximation error."""
    e = q.numerator.bit_length() - q.denominator.bit_length()
    if e > 0:
        q = q * Fraction(1, 1 << e)
    elif e < 0:
        q = q * Fraction(1 << (-e), 1)
    # q is now in (1/2, 2): fix up at most one step.
    while q >= 2:
        q = q / 2
        e += 1
    while q < 1:
        q = q * 2
        e -= 1
    return q, e


def _ieee_round(q, fmt):
    """Round an exact signed Fraction q to the IEEE format in ``fmt``.

    RNE ties-to-even, full normal + subnormal + overflow. Returns
    (bits, flags) with flags ⊆ {OF, UF, NX}. Assumes q is finite (no NaN/Inf).
    The overflow check fires when e > emax BEFORE mantissa rounding — this is
    what prevents garbage exponents for large exact products (R2-A).
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    bias = fmt["bias"]
    emin = fmt["emin"]
    emax = fmt["emax"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    if q == 0:
        return (0, 0)
    sign = 1 if q < 0 else 0
    q = abs(q)
    q, e = _frac_norm(q)
    # Overflow check BEFORE rounding (e > emax → rounds to +-Inf).
    if e > emax:
        return (
            (sign << sign_shift) | (inf_exp << frac_bits),
            FFLAG_OF | FFLAG_NX,
        )
    if e < emin:
        # Subnormal path: round q to the nearest multiple of the subnormal
        # LSB 2^(emin-frac_bits). k = value / LSB is a Fraction.
        k = q * (Fraction(2) ** (e - emin + frac_bits))
        ki = k.numerator // k.denominator
        rem = k - ki
        if rem > Fraction(1, 2) or (rem == Fraction(1, 2) and (ki & 1)):
            ki += 1
        inexact = rem != 0
        if ki == 0:
            return (
                sign << sign_shift,
                (FFLAG_UF | FFLAG_NX) if inexact else 0,
            )
        if ki >= (1 << frac_bits):
            # Rounded up to the minimum normal.
            return (
                (sign << sign_shift) | (1 << frac_bits),
                (FFLAG_UF | FFLAG_NX) if inexact else 0,
            )
        return (
            (sign << sign_shift) | ki,
            (FFLAG_UF | FFLAG_NX) if inexact else 0,
        )
    # Normal path: M = q * 2^frac_bits in [2^frac_bits, 2^(frac_bits+1)).
    M = q * (1 << frac_bits)
    mi = M.numerator // M.denominator
    rem = M - mi
    if rem > Fraction(1, 2) or (rem == Fraction(1, 2) and (mi & 1)):
        mi += 1
    inexact = rem != 0
    if mi == (1 << (frac_bits + 1)):
        # Mantissa carry into the exponent.
        mi = 1 << frac_bits
        e += 1
        if e > emax:
            return (
                (sign << sign_shift) | (inf_exp << frac_bits),
                FFLAG_OF | FFLAG_NX,
            )
    mant = mi - (1 << frac_bits)
    exp = e + bias
    bits = (sign << sign_shift) | (exp << frac_bits) | mant
    return (bits, FFLAG_NX if inexact else 0)


def _arith2_bits(a_bits, b_bits, fmt, op):
    """IEEE-754 add/sub/mul over raw bit patterns (RNE).

    Returns ``_FpResult(bits, flags)``. op in {'add','sub','mul'}. Any NaN
    input → canonical NaN + NV; real overflow → +-Inf with OF|NX; inexact
    tiny result → UF|NX. Inf-from-Inf-input is legit (no flags).

    LOAD-BEARING INVARIANT (F4.2): this is a two-path design — the result
    bits come from a host-double round-trip (``struct`` pack/unpack), the
    flags from an exact ``Fraction`` comparison. Correctness relies on the
    host double being exact for f32/f16 and a no-op repack for f64. Do not
    change the format widths without re-examining this assumption.
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    a_exp = (a_bits >> frac_bits) & exp_mask
    a_frac = a_bits & frac_mask
    b_exp = (b_bits >> frac_bits) & exp_mask
    b_frac = b_bits & frac_mask
    a_nan = a_exp == inf_exp and a_frac != 0
    b_nan = b_exp == inf_exp and b_frac != 0
    a_inf = a_exp == inf_exp and a_frac == 0
    b_inf = b_exp == inf_exp and b_frac == 0
    if a_nan or b_nan:
        return _FpResult(fmt["default_nan"], FFLAG_NV)
    if op == "mul":
        a_zero = a_exp == 0 and a_frac == 0
        b_zero = b_exp == 0 and b_frac == 0
        if (a_zero and b_inf) or (b_zero and a_inf):
            return _FpResult(fmt["default_nan"], FFLAG_NV)  # 0 * Inf
    if a_inf or b_inf:
        # Legit infinite result (no overflow flag).
        fa = fmt["bits_to_float"](a_bits)
        fb = fmt["bits_to_float"](b_bits)
        if op == "add":
            r = fa + fb
        elif op == "sub":
            r = fa - fb
        else:
            r = fa * fb
        if math.isnan(r):
            # e.g. Inf + -Inf.
            return _FpResult(fmt["default_nan"], FFLAG_NV)
        return _FpResult(fmt["float_to_bits"](r), 0)
    # Both finite (incl. zeros and subnormals).
    fa = fmt["bits_to_float"](a_bits)
    fb = fmt["bits_to_float"](b_bits)
    if op == "add":
        r = fa + fb
    elif op == "sub":
        r = fa - fb
    else:
        r = fa * fb
    af = fmt["bits_to_fraction"](a_bits)
    bf = fmt["bits_to_fraction"](b_bits)
    if op == "add":
        exact = af + bf
    elif op == "sub":
        exact = af - bf
    else:
        exact = af * bf
    flags = 0
    try:
        result_bits = fmt["float_to_bits"](r)
    except OverflowError:
        # The double result is beyond the format's finite range (only f32/f16
        # packs raise). Round to +-Inf (>= boundary) or +-max_finite per RNE.
        boundary = (Fraction(2) ** (fmt["emax"] + 1)) - (
            Fraction(2) ** (fmt["emax"] - frac_bits - 1)
        )
        sgn = 1 if exact < 0 else 0
        if abs(exact) >= boundary:
            result_bits = (sgn << sign_shift) | (inf_exp << frac_bits)
            flags |= FFLAG_OF | FFLAG_NX
        else:
            result_bits = (sgn << sign_shift) | fmt["max_finite_bits"]
            flags |= FFLAG_NX
    else:
        exp_r = (result_bits >> frac_bits) & exp_mask
        frac_r = result_bits & frac_mask
        if exp_r == inf_exp and frac_r == 0:
            # Finite inputs but the result overflows to +-Inf (f64 double
            # overflow) → OF|NX.
            flags |= FFLAG_OF | FFLAG_NX
        else:
            rounded = fmt["bits_to_fraction"](result_bits)
            if exact != rounded:
                flags |= FFLAG_NX
                if abs(exact) < fmt["min_normal"]:
                    flags |= FFLAG_UF
    return _FpResult(result_bits, flags)


def _sqrt_bits(a_bits, fmt):
    """IEEE-754 square root over raw bits (RNE).

    NaN/±Inf/±0 propagate; a signaling NaN input → NV; negative input →
    canonical NaN + NV (no math.sqrt crash); NX iff rval² != exact.

    NOTE (F4.1): the result bits go through host-double ``math.sqrt`` (a
    correctly-rounded reference for f64, exact for f32/f16), NOT a bit-level
    algorithm. This is a host-float golden reference, not an RTL spec — a
    hardware sqrt needs digit-recurrence / Newton-Raphson (ADR 0037).
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    sign = (a_bits >> sign_shift) & 1
    exp = (a_bits >> frac_bits) & exp_mask
    frac = a_bits & frac_mask
    a_nan = exp == inf_exp and frac != 0
    a_inf = exp == inf_exp and frac == 0
    a_zero = exp == 0 and frac == 0
    if a_nan:
        quiet = (frac >> (frac_bits - 1)) & 1
        return _FpResult(fmt["default_nan"], FFLAG_NV if not quiet else 0)
    if a_inf:
        if sign:
            return _FpResult(fmt["default_nan"], FFLAG_NV)  # sqrt(-Inf)
        return _FpResult(inf_exp << frac_bits, 0)  # sqrt(+Inf) = +Inf
    if a_zero:
        return _FpResult(sign << sign_shift, 0)  # sqrt(±0) = ±0
    if sign:
        return _FpResult(fmt["default_nan"], FFLAG_NV)  # negative → NaN + NV
    fa = fmt["bits_to_float"](a_bits)
    result_bits = fmt["float_to_bits"](math.sqrt(fa))
    flags = 0
    rval = fmt["bits_to_fraction"](result_bits)
    exact = fmt["bits_to_fraction"](a_bits)
    if rval * rval != exact:
        flags |= FFLAG_NX
        # sqrt(|exact|) < min_normal == 2^emin  ⟺  |exact| < 2^(2*emin).
        if abs(exact) < Fraction(1, 1 << (2 * (-fmt["emin"]))):
            flags |= FFLAG_UF
    return _FpResult(result_bits, flags)


def _fma_bits(a_bits, b_bits, c_bits, fmt, sp, sc):
    """IEEE-754 fused multiply-add over raw bit patterns: sp*(a*b) + sc*c.

    sp/sc ∈ {+1,-1}. Single fused rounding via ``_ieee_round`` on the exact
    Fraction fused value. Any NaN input → canonical NaN + NV; 0*Inf and
    Inf + -Inf → NV; overflow → +-Inf with OF|NX.
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    a_exp = (a_bits >> frac_bits) & exp_mask
    a_frac = a_bits & frac_mask
    b_exp = (b_bits >> frac_bits) & exp_mask
    b_frac = b_bits & frac_mask
    c_exp = (c_bits >> frac_bits) & exp_mask
    c_frac = c_bits & frac_mask
    a_nan = a_exp == inf_exp and a_frac != 0
    b_nan = b_exp == inf_exp and b_frac != 0
    c_nan = c_exp == inf_exp and c_frac != 0
    if a_nan or b_nan or c_nan:
        return _FpResult(fmt["default_nan"], FFLAG_NV)
    a_inf = a_exp == inf_exp and a_frac == 0
    b_inf = b_exp == inf_exp and b_frac == 0
    c_inf = c_exp == inf_exp and c_frac == 0
    a_zero = a_exp == 0 and a_frac == 0
    b_zero = b_exp == 0 and b_frac == 0
    c_zero = c_exp == 0 and c_frac == 0
    a_sign = (a_bits >> sign_shift) & 1
    b_sign = (b_bits >> sign_shift) & 1
    c_sign = (c_bits >> sign_shift) & 1
    prod_sign = a_sign ^ b_sign
    if a_inf or b_inf:
        if (a_inf and b_zero) or (b_inf and a_zero):
            return _FpResult(fmt["default_nan"], FFLAG_NV)  # 0 * Inf
        if c_inf:
            c_eff_sign = c_sign ^ (1 if sc == -1 else 0)
            if prod_sign != c_eff_sign:
                return _FpResult(fmt["default_nan"], FFLAG_NV)  # Inf + -Inf
            return _FpResult(
                (c_eff_sign << sign_shift) | (inf_exp << frac_bits), 0
            )
        return _FpResult((prod_sign << sign_shift) | (inf_exp << frac_bits), 0)
    if c_inf:
        c_eff_sign = c_sign ^ (1 if sc == -1 else 0)
        return _FpResult(
            (c_eff_sign << sign_shift) | (inf_exp << frac_bits), 0
        )
    # Finite path: exact Fraction fused value, single rounding.
    af = fmt["bits_to_fraction"](a_bits)
    bf = fmt["bits_to_fraction"](b_bits)
    cf = fmt["bits_to_fraction"](c_bits)
    prod = af * bf
    if sp == -1:
        prod = -prod
    addend = cf
    if sc == -1:
        addend = -addend
    fused = prod + addend
    if fused == 0:
        # Exact zero: -0 only when both product and addend are -0.
        if (a_zero or b_zero) and c_zero:
            addend_neg = (c_sign == 1) ^ (sc == -1)
            zsign = 1 if (prod_sign == 1 and addend_neg) else 0
            return _FpResult(zsign << sign_shift, 0)
        return _FpResult(0, 0)
    bits, flags = _ieee_round(fused, fmt)
    return _FpResult(bits, flags)


def _sm_less(a_bits, b_bits, sign_shift):
    """True iff a < b in IEEE sign-magnitude total order (finite, non-NaN)."""
    sa = (a_bits >> sign_shift) & 1
    sb = (b_bits >> sign_shift) & 1
    ma = a_bits & ((1 << sign_shift) - 1)
    mb = b_bits & ((1 << sign_shift) - 1)
    if sa != sb:
        return sa == 1  # negative < positive
    if sa == 0:
        return ma < mb
    return ma > mb  # more magnitude = more negative


def _minmax_bits(a_bits, b_bits, fmt, is_min):
    """IEEE-754 fmin/fmax over raw bit patterns (RISC-V unpriv §8.4).

    One NaN → return the OTHER operand's raw bits; both NaN → canonical NaN;
    flags = NV iff either NaN is signaling (quiet bit = MSB of frac); both
    zeros → fmin -0 / fmax +0; else sign-magnitude total order.
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    quiet_bit = 1 << (frac_bits - 1)
    a_exp = (a_bits >> frac_bits) & exp_mask
    a_frac = a_bits & frac_mask
    b_exp = (b_bits >> frac_bits) & exp_mask
    b_frac = b_bits & frac_mask
    a_nan = a_exp == inf_exp and a_frac != 0
    b_nan = b_exp == inf_exp and b_frac != 0
    a_sig = a_nan and (a_frac & quiet_bit) == 0
    b_sig = b_nan and (b_frac & quiet_bit) == 0
    if a_nan and b_nan:
        return _FpResult(
            fmt["default_nan"], FFLAG_NV if (a_sig or b_sig) else 0
        )
    if a_nan:
        return _FpResult(b_bits, FFLAG_NV if a_sig else 0)
    if b_nan:
        return _FpResult(a_bits, FFLAG_NV if b_sig else 0)
    a_zero = a_exp == 0 and a_frac == 0
    b_zero = b_exp == 0 and b_frac == 0
    if a_zero and b_zero:
        if is_min:
            return _FpResult(1 << sign_shift, 0)  # fmin(-0,+0) = -0
        return _FpResult(0, 0)  # fmax(-0,+0) = +0
    if _sm_less(a_bits, b_bits, sign_shift):
        return _FpResult(a_bits, 0) if is_min else _FpResult(b_bits, 0)
    return _FpResult(b_bits, 0) if is_min else _FpResult(a_bits, 0)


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
    """Convert float to IEEE 754 half-precision bits (RNE ties-to-even).

    The f32→f16 step is correctly rounded: round-to-nearest-even on the low
    13 mantissa bits (guard + round + sticky) instead of truncation, with
    mantissa carry into the exponent and round-to-±inf when the exponent
    exceeds f16 emax. Normal→subnormal rounds with sticky, allowing
    round-up-to-min-normal. NaN/±Inf/±0 (sign-of-zero) handling is unchanged.
    """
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
    if exp == -127:  # f32 subnormal (< 2^-126, far below the f16 subnormal
        return sign << 15  # LSB 2^-24) → rounds to ±0 (RNE).
    # Normal number - convert exponent
    new_exp = exp + 15
    if (
        new_exp <= 0
    ):  # Normal → subnormal: value = (0x800000|frac) * 2^(exp-23)
        mant = frac | 0x800000
        shift = 13 - new_exp + 1  # drop bits below the f16 subnormal LSB 2^-24
        k = mant >> shift
        rem = mant & ((1 << shift) - 1)
        guard = (mant >> (shift - 1)) & 1
        sticky = rem & ~(1 << (shift - 1))
        if guard and (sticky or (k & 1)):
            k += 1
        if k >= 1024:
            # Rounded up to the minimum normal.
            return (sign << 15) | (1 << 10)
        return (sign << 15) | (k & 0x3FF)
    if new_exp >= 31:  # Overflow to infinity
        return (sign << 15) | (0x1F << 10)
    # Normal → normal: RNE on the low 13 mantissa bits (guard + round + sticky).
    mant = frac >> 13
    dropped = frac & 0x1FFF
    guard = (dropped >> 12) & 1
    sticky = dropped & 0xFFF
    if guard and (sticky or (mant & 1)):
        mant += 1
    if mant >= 0x400:
        # Mantissa carry into the exponent.
        mant = 0
        new_exp += 1
        if new_exp >= 31:
            return (sign << 15) | (0x1F << 10)
    return (sign << 15) | (new_exp << 10) | mant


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


# R2-A: f16 format descriptor — must live after float16_to_bits/bits_to_float16
# (this dict is evaluated at module load time).
_F16_FMT = {
    "nbits": 16,
    "frac_bits": 10,
    "exp_bits": 5,
    "bias": 15,
    "emin": -14,
    "emax": 15,
    "inf_exp": 0x1F,
    "frac_mask": 0x3FF,
    "exp_mask": 0x1F,
    "default_nan": defaultNaNF16UI,
    "min_normal": Fraction(1, 1 << 14),
    "bits_to_float": bits_to_float16,
    "float_to_bits": float16_to_bits,
    "bits_to_fraction": _f16_bits_to_fraction,
    "max_finite_bits": 0x7BFF,
}


# ---------------------------------------------------------------------------
# R2-C (2026-08-10): fcvt float<->int and float<->float conversion helpers.
# Authorized mechanism — plan-set R2-C; validated against Spike gold.
# ---------------------------------------------------------------------------


def f_to_int_rtz(fs, is_signed, nbits, sext_result):
    """RISC-V fcvt float->int, round-towards-zero (§11.6) -> (int, flags).

    RTZ rounding via ``math.trunc``. NaN/+-Inf -> NV + saturation
    (+->pos_max, -->neg_min for signed, 0 for unsigned-negative). NV is judged
    on the ROUNDED integer (the truncated value out of the destination range).
    NX is raised ONLY when the truncated value is in range AND inexact. For
    RV64 ``.w/.wu`` (sext_result=True), the nbits-bit two's-complement pattern
    is sign-extended to XLEN (BOTH signed and unsigned — Spike gold, e.g.
    fcvt.wu.s 3e9 -> 0xffffffffb2d05e00).

    Args:
        fs: Python float value to convert.
        is_signed: True for signed (w/l), False for unsigned (wu/lu).
        nbits: destination integer width (32 for .w/.wu, 64 for .l/.lu).
        sext_result: True to sign-extend the nbits pattern to XLEN.

    Returns:
        (int, flags) — the converted integer (bits) and the IEEE-754
        exception-flag bits for the fflags chain.
    """
    if is_signed:
        pos_max = (1 << (nbits - 1)) - 1
        neg_min = -(1 << (nbits - 1))
    else:
        pos_max = (1 << nbits) - 1
        neg_min = 0
    if math.isnan(fs) or math.isinf(fs):
        flags = FFLAG_NV
        if fs < 0:
            result = neg_min if is_signed else 0
        else:
            result = pos_max
    else:
        result = math.trunc(fs)  # RTZ
        if result < neg_min or result > pos_max:
            flags = FFLAG_NV
            result = pos_max if result > pos_max else neg_min
        else:
            flags = FFLAG_NX if float(result) != fs else 0
    if sext_result:
        mask = (1 << nbits) - 1
        result &= mask
        if result & (1 << (nbits - 1)):
            result |= ~mask
    return (result, flags)


def float_to_bits_cvt(Fs1_bits, src_sew, dest_sew):
    """RISC-V fcvt float->float: convert source-format bits to dest bits.

    Returns (bits, flags). A qNaN/finite source converts normally (RNE via
    the struct round-trip, matching the reference ``float32_to_bits`` etc.),
    with a NaN source yielding the IEEE DEFAULT NaN of the destination format
    (0x7FC00000 / 0x7FF8000000000000 / 0x7E00 for s/d/h — Spike gold:
    fcvt.s.d of a non-canonical NaN -> 0x7fc00000, fcvt.d.s -> 0x7ff8...
    canonical). An sNaN source (detected from the SOURCE bits, since the
    host widening in bits_to_float16/32/64 quiets the signaling bit) also
    yields the destination default NaN but sets FFLAG_NV (RISC-V §8.4).
    """
    flags = 0
    if is_signaling_nan_bits(Fs1_bits, src_sew):
        flags = FFLAG_NV
    if src_sew == 16:
        fs = bits_to_float16(Fs1_bits)
    elif src_sew == 32:
        fs = bits_to_float32(Fs1_bits)
    else:
        fs = bits_to_float64(Fs1_bits)
    if math.isnan(fs):
        if dest_sew == 16:
            return (defaultNaNF16UI, flags)
        if dest_sew == 32:
            return (defaultNaNF32UI, flags)
        return (defaultNaNF64UI, flags)
    if dest_sew == 16:
        return (float16_to_bits(fs), flags)
    if dest_sew == 32:
        return (float32_to_bits(fs), flags)
    return (float64_to_bits(fs), flags)


def int_to_float_cvt(i, dest_sew):
    """RISC-V fcvt int->float (RNE) -> (bits, flags).

    Converts the exact mathematical integer ``i`` to the destination
    format (16/32/64) with a single RNE rounding over the exact Fraction
    value (ADR 0037 policy — no host-double intermediate). Op->flags matrix
    (softfloat ``i*_to_f*`` gold): NX iff the rounded result != i; f16
    overflow (|i| >= 65520, judged on the ROUNDED result; |i| in
    [65505, 65519] rounds to +-65504 -> NX only) -> OF|NX + +-Inf; f32/f64
    never overflow on int inputs; never NV/UF/DZ (|i| >= 1 is normal in
    every format, so no UF path; i == 0 -> +0 exact).

    Args:
        i: Python int value to convert (signed or unsigned magnitude as
           decoded from the source operand).
        dest_sew: destination format width in bits (16, 32, or 64).

    Returns:
        (bits, flags) — the destination-format bits and the IEEE-754
        exception-flag bits for the fflags chain.
    """
    fmt = {16: _F16_FMT, 32: _F32_FMT, 64: _F64_FMT}[dest_sew]
    return _ieee_round(Fraction(int(i)), fmt)
