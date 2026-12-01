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

# Rounding modes (rm field / frm encodings)
RM_RNE = 0  # Round to Nearest, ties to Even
RM_RTZ = 1  # Round towards Zero
RM_RDN = 2  # Round Down (towards -Infinity)
RM_RUP = 3  # Round Up (towards +Infinity)
RM_RMM = 4  # Round to Nearest, ties to Max Magnitude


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
    try:
        return struct.unpack(">I", struct.pack(">f", f))[0]
    except OverflowError:
        # Finite value beyond the f32 range: struct refuses to pack it,
        # but IEEE RNE conversion yields +-Inf (or the max finite value
        # just below the overflow threshold) -- round exactly.
        return _ieee_round(Fraction(f), _F32_FMT)[0]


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


def _is_snan_fmt(bits, fmt):
    """True iff the raw bits are a signaling NaN in format ``fmt``."""
    frac_bits = fmt["frac_bits"]
    exp = (bits >> frac_bits) & fmt["exp_mask"]
    frac = bits & fmt["frac_mask"]
    return (
        exp == fmt["inf_exp"]
        and frac != 0
        and ((frac >> (frac_bits - 1)) & 1) == 0
    )


def _div_bits(a_bits, b_bits, fmt, rm=RM_RNE):
    """IEEE-754 division over raw bit patterns (mode-parameterized).

    Generic core for f16/f32/f64 (SIG-B SS4.3): the special-case preamble
    (NaN / 0/0 / x/0 / Inf) is mode-independent; the finite path rounds
    the exact Fraction quotient through ``_ieee_round(..., rm)``.
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    sign = ((a_bits >> sign_shift) & 1) ^ ((b_bits >> sign_shift) & 1)
    a_exp = (a_bits >> frac_bits) & exp_mask
    b_exp = (b_bits >> frac_bits) & exp_mask
    a_frac = a_bits & frac_mask
    b_frac = b_bits & frac_mask
    a_zero = a_exp == 0 and a_frac == 0
    b_zero = b_exp == 0 and b_frac == 0
    a_inf = a_exp == inf_exp and a_frac == 0
    b_inf = b_exp == inf_exp and b_frac == 0
    a_nan = a_exp == inf_exp and a_frac != 0
    b_nan = b_exp == inf_exp and b_frac != 0
    nan_bits = fmt["default_nan"]
    if a_nan or b_nan:
        # NV only for a signaling-NaN input; a quiet NaN propagates
        # quietly (IEEE 754 / RISC-V: NV is sNaN-only for propagation).
        nv = (
            FFLAG_NV
            if (_is_snan_fmt(a_bits, fmt) or _is_snan_fmt(b_bits, fmt))
            else 0
        )
        _fdiv_diag("div", a_bits, b_bits, nan_bits, nv)
        return _FpResult(nan_bits, nv)
    if a_zero and b_zero:
        _fdiv_diag("div", a_bits, b_bits, nan_bits, FFLAG_NV)
        return _FpResult(nan_bits, FFLAG_NV)  # 0/0 -> canonical NaN
    if b_zero:
        # Finite nonzero x/0 -> +-Inf + DZ; Inf/0 -> +-Inf with NO
        # flags (DZ is defined for finite dividends only). The
        # pre-SIG-B code returned NaN+NV for Inf/0; ACT4 fdiv.d-03
        # test 3253 pins the IEEE result +-Inf, flags 0.
        _dz = 0 if a_inf else FFLAG_DZ
        _fdiv_diag(
            "div",
            a_bits,
            b_bits,
            (sign << sign_shift) | (inf_exp << frac_bits),
            _dz,
        )
        return _FpResult((sign << sign_shift) | (inf_exp << frac_bits), _dz)
    if a_inf and b_inf:
        return _FpResult(nan_bits, FFLAG_NV)  # Inf/Inf -> NaN
    if a_inf:
        return _FpResult((sign << sign_shift) | (inf_exp << frac_bits), 0)
    if b_inf:
        return _FpResult(sign << sign_shift, 0)  # +-0
    if a_zero:
        return _FpResult(sign << sign_shift, 0)  # +-0
    # Finite / finite: exact quotient, single rounding under rm (WS-C:
    # integer ratio rounding, no Fraction quotient is ever formed).
    _dsa, _ma, _ea = _decode_finite(a_bits, fmt)
    _dsb, _mb, _eb = _decode_finite(b_bits, fmt)
    result_bits, flags = _round_ratio(sign, _ma, _mb, _ea - _eb, fmt, rm)
    _fdiv_diag("div", a_bits, b_bits, result_bits, flags)
    return _FpResult(result_bits, flags)


def _f32_div_bits(a_bits, b_bits, rm=RM_RNE):
    """IEEE-754 f32 division over raw bit patterns (see ``_div_bits``)."""
    return _div_bits(a_bits, b_bits, _F32_FMT, rm)


def _f64_div_bits(a_bits, b_bits, rm=RM_RNE):
    """IEEE-754 f64 division over raw bit patterns (see ``_div_bits``)."""
    return _div_bits(a_bits, b_bits, _F64_FMT, rm)


def _f16_div_bits(a_bits, b_bits, rm=RM_RNE):
    """IEEE-754 f16 division over raw bit patterns (see ``_div_bits``)."""
    return _div_bits(a_bits, b_bits, _F16_FMT, rm)


# Floating-point operations with IEEE 754 compliance.
# R2-A (2026-08-10): every arith/sqrt/FMA helper returns ``_FpResult(bits,
# flags)`` — the int subclass keeps ``int(helper(...))`` call sites working
# while ``.flags`` carries the 5 IEEE exception bits for the fflags chain.


def f32_add(a, b, rm=RM_RNE):
    """IEEE-754 f32 addition (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "add", rm
    )


def f32_sub(a, b, rm=RM_RNE):
    """IEEE-754 f32 subtraction (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "sub", rm
    )


def f32_mul(a, b, rm=RM_RNE):
    """IEEE-754 f32 multiplication (RNE) with exception flags."""
    return _arith2_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, "mul", rm
    )


def f32_div(a, b, rm=RM_RNE):
    """IEEE-754 f32 division (RNE).

    Accepts f32/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f32_div_bits(_f32_operand_bits(a), _f32_operand_bits(b), rm)


def f32_mulAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f32 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        +1,
        +1,
        rm,
    )


def f32_mulSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f32 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        +1,
        -1,
        rm,
    )


def f32_nmAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f32 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        -1,
        -1,
        rm,
    )


def f32_nmSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f32 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f32_operand_bits(a),
        _f32_operand_bits(b),
        _f32_operand_bits(c),
        _F32_FMT,
        -1,
        +1,
        rm,
    )


def f32_sqrt(a, rm=RM_RNE):
    """IEEE-754 f32 square root (RNE) with exception flags."""
    return _sqrt_bits(_f32_operand_bits(a), _F32_FMT, rm)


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


def f64_add(a, b, rm=RM_RNE):
    """IEEE-754 f64 addition (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "add", rm
    )


def f64_sub(a, b, rm=RM_RNE):
    """IEEE-754 f64 subtraction (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "sub", rm
    )


def f64_mul(a, b, rm=RM_RNE):
    """IEEE-754 f64 multiplication (RNE) with exception flags."""
    return _arith2_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, "mul", rm
    )


def f64_div(a, b, rm=RM_RNE):
    """IEEE-754 f64 division (RNE).

    Accepts f64/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f64_div_bits(_f64_operand_bits(a), _f64_operand_bits(b), rm)


def f64_mulAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f64 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        +1,
        +1,
        rm,
    )


def f64_mulSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f64 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        +1,
        -1,
        rm,
    )


def f64_nmAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f64 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        -1,
        -1,
        rm,
    )


def f64_nmSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f64 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f64_operand_bits(a),
        _f64_operand_bits(b),
        _f64_operand_bits(c),
        _F64_FMT,
        -1,
        +1,
        rm,
    )


def f64_sqrt(a, rm=RM_RNE):
    """IEEE-754 f64 square root (RNE) with exception flags."""
    return _sqrt_bits(_f64_operand_bits(a), _F64_FMT, rm)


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


def f16_add(a, b, rm=RM_RNE):
    """IEEE-754 f16 addition (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "add", rm
    )


def f16_sub(a, b, rm=RM_RNE):
    """IEEE-754 f16 subtraction (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "sub", rm
    )


def f16_mul(a, b, rm=RM_RNE):
    """IEEE-754 f16 multiplication (via f32) with exception flags."""
    return _arith2_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, "mul", rm
    )


def f16_div(a, b, rm=RM_RNE):
    """IEEE-754 f16 division (RNE, via f32).

    Accepts f16/freg wrappers, raw int bits, or Python floats. Never raises:
    div-by-zero -> +-Inf (sign = XOR of raw sign bits), 0/0 -> canonical NaN.
    Returns an int-compatible result carrying ``.flags`` (the 5 IEEE exception
    bits) for the D3 fflags consumer.
    """
    return _f16_div_bits(_f16_operand_bits(a), _f16_operand_bits(b), rm)


def f16_mulAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f16 fused multiply-add (single fused rounding) with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        +1,
        +1,
        rm,
    )


def f16_mulSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f16 fused multiply-subtract (a*b - c) with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        +1,
        -1,
        rm,
    )


def f16_nmAdd(a, b, c, rm=RM_RNE):
    """IEEE-754 f16 fused negative-multiply-add: -(a*b) - c (FNMADD) w/ flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        -1,
        -1,
        rm,
    )


def f16_nmSub(a, b, c, rm=RM_RNE):
    """IEEE-754 f16 fused negative-multiply-subtract: -(a*b) + c (FNMSUB)
    with flags."""
    return _fma_bits(
        _f16_operand_bits(a),
        _f16_operand_bits(b),
        _f16_operand_bits(c),
        _F16_FMT,
        -1,
        +1,
        rm,
    )


def f16_sqrt(a, rm=RM_RNE):
    """IEEE-754 f16 square root (RNE, via f32) with exception flags."""
    return _sqrt_bits(_f16_operand_bits(a), _F16_FMT, rm)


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


# Rounding modes are defined at the top of this module
# (the SIG-B helper signatures use them as default arguments).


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


def _round_inc(rm, rem, ki, sign):
    """Increment decision for magnitude rounding.

    ``rem`` is the discarded fraction in [0, 1) of the truncated magnitude
    integer ``ki``; ``sign`` is the result sign bit. Returns True when the
    magnitude must be incremented by one LSB under mode ``rm``.
    """
    if rem == 0:
        return False
    if rm == RM_RNE:
        return rem > Fraction(1, 2) or (rem == Fraction(1, 2) and (ki & 1))
    if rm == RM_RMM:
        return rem >= Fraction(1, 2)
    if rm == RM_RTZ:
        return False
    if rm == RM_RDN:
        return sign == 1
    if rm == RM_RUP:
        return sign == 0
    return False


def _overflow_bits(rm, sign, fmt):
    """(bits, flags) for a result whose magnitude overflowed the format.

    IEEE 754 SS7.4 disposition by mode x sign: RNE/RMM -> +-Inf; RTZ ->
    +-max-finite; RDN -> +max-finite / -Inf; RUP -> +Inf / -max-finite.
    OF|NX in every overflow case.
    """
    sign_shift = fmt["nbits"] - 1
    frac_bits = fmt["frac_bits"]
    inf_bits = (sign << sign_shift) | (fmt["inf_exp"] << frac_bits)
    maxfin_bits = (sign << sign_shift) | fmt["max_finite_bits"]
    if rm in (RM_RNE, RM_RMM):
        bits = inf_bits
    elif rm == RM_RTZ:
        bits = maxfin_bits
    elif rm == RM_RDN:
        bits = inf_bits if sign else maxfin_bits
    elif rm == RM_RUP:
        bits = maxfin_bits if sign else inf_bits
    else:
        bits = inf_bits
    return (bits, FFLAG_OF | FFLAG_NX)



# ---------------------------------------------------------------------------
# WS-C (2026-11-27): exact integer core. A finite FP value is a dyadic
# rational (-1)**sign * M * 2**E with M a non-negative int; the triple
# (sign, M, E) is EXACT (no Fraction, no host float). Every rounding
# decision compares an exact integer remainder against the exact half-LSB,
# so results are bit-identical to the Fraction core for every input
# (equivalence argument: /Local/chenpeng/ws52-c/EQUIVALENCE.md).
# ---------------------------------------------------------------------------


def _decode_finite(bits, fmt):
    """(sign, M, E) with value = (-1)**sign * M * 2**E, M >= 0 int.

    Finite inputs only (zero, subnormal, normal)."""
    frac_bits = fmt["frac_bits"]
    sign = (bits >> (fmt["nbits"] - 1)) & 1
    exp = (bits >> frac_bits) & fmt["exp_mask"]
    frac = bits & fmt["frac_mask"]
    if exp == 0:
        return (sign, frac, fmt["emin"] - frac_bits)
    return (sign, (1 << frac_bits) | frac, exp - fmt["bias"] - frac_bits)


def _inc_decision(rm, cmp_half, inexact, kept_odd, sign):
    """Magnitude increment decision; cmp_half compares the discarded
    remainder against exactly one half of the kept LSB (-1/0/+1)."""
    if not inexact:
        return False
    if rm == RM_RNE:
        return cmp_half > 0 or (cmp_half == 0 and bool(kept_odd))
    if rm == RM_RMM:
        return cmp_half >= 0
    if rm == RM_RTZ:
        return False
    if rm == RM_RDN:
        return sign == 1
    if rm == RM_RUP:
        return sign == 0
    return False


def _round_finish_normal(sign, kept, inexact, e_val, fmt, rm):
    """Assemble a normal result from the rounded (frac_bits+1)-bit mantissa."""
    frac_bits = fmt["frac_bits"]
    if kept == (1 << (frac_bits + 1)):
        kept = 1 << frac_bits
        e_val += 1
    if e_val > fmt["emax"]:
        return _overflow_bits(rm, sign, fmt)
    bits = (
        (sign << (fmt["nbits"] - 1))
        | ((e_val + fmt["bias"]) << frac_bits)
        | (kept - (1 << frac_bits))
    )
    return (bits, FFLAG_NX if inexact else 0)


def _round_finish_subnormal(sign, k, inexact, fmt):
    """Assemble a subnormal-grid result from rounded LSB count k."""
    frac_bits = fmt["frac_bits"]
    if k == 0:
        return (
            sign << (fmt["nbits"] - 1),
            (FFLAG_UF | FFLAG_NX) if inexact else 0,
        )
    if k >= (1 << frac_bits):
        # Rounded up to the minimum normal: tininess AFTER rounding, no UF.
        return (
            (sign << (fmt["nbits"] - 1)) | (1 << frac_bits),
            FFLAG_NX if inexact else 0,
        )
    return (
        (sign << (fmt["nbits"] - 1)) | k,
        (FFLAG_UF | FFLAG_NX) if inexact else 0,
    )


def _round_int(sign, M, E, fmt, rm):
    """Round (-1)**sign * M * 2**E (M >= 0 int) to ``fmt`` under ``rm``.

    Returns (bits, flags) exactly as ``_ieee_round`` does for the same
    mathematical value."""
    if M == 0:
        return (sign << (fmt["nbits"] - 1), 0)
    frac_bits = fmt["frac_bits"]
    emin = fmt["emin"]
    bl = M.bit_length()
    e_val = E + bl - 1
    if e_val >= emin:
        shift = bl - (frac_bits + 1)
        if shift > 0:
            kept = M >> shift
            rem = M & ((1 << shift) - 1)
            half = 1 << (shift - 1)
            cmp_half = (rem > half) - (rem < half)
            inexact = rem != 0
        else:
            kept = M << (-shift)
            cmp_half = -1
            inexact = False
        if _inc_decision(rm, cmp_half, inexact, kept & 1, sign):
            kept += 1
        return _round_finish_normal(sign, kept, inexact, e_val, fmt, rm)
    # Subnormal grid: LSB = 2**(emin - frac_bits).
    shift = (emin - frac_bits) - E
    if shift > 0:
        k = M >> shift
        rem = M & ((1 << shift) - 1)
        half = 1 << (shift - 1)
        cmp_half = (rem > half) - (rem < half)
        inexact = rem != 0
    else:
        k = M << (-shift)
        cmp_half = -1
        inexact = False
    if _inc_decision(rm, cmp_half, inexact, k & 1, sign):
        k += 1
    return _round_finish_subnormal(sign, k, inexact, fmt)


def _round_ratio(sign, N, D, E, fmt, rm):
    """Round (-1)**sign * (N / D) * 2**E (N, D > 0 ints) to ``fmt``.

    Returns (bits, flags) exactly as ``_ieee_round`` does for the same
    mathematical value; the half comparison is 2*rem vs D, exact."""
    frac_bits = fmt["frac_bits"]
    emin = fmt["emin"]
    t = N.bit_length() - D.bit_length()
    if t >= 0:
        ge = N >= (D << t)
    else:
        ge = (N << (-t)) >= D
    e_val = E + t if ge else E + t - 1
    if e_val >= emin:
        se = E - e_val + frac_bits
        if se >= 0:
            num, den = N << se, D
        else:
            num, den = N, D << (-se)
        kept = num // den
        rem = num - kept * den
        cmp_half = (2 * rem > den) - (2 * rem < den)
        inexact = rem != 0
        if _inc_decision(rm, cmp_half, inexact, kept & 1, sign):
            kept += 1
        return _round_finish_normal(sign, kept, inexact, e_val, fmt, rm)
    se = E - (emin - frac_bits)
    if se >= 0:
        num, den = N << se, D
    else:
        num, den = N, D << (-se)
    k = num // den
    rem = num - k * den
    cmp_half = (2 * rem > den) - (2 * rem < den)
    inexact = rem != 0
    if _inc_decision(rm, cmp_half, inexact, k & 1, sign):
        k += 1
    return _round_finish_subnormal(sign, k, inexact, fmt)


def _sqrt_round_int(M, E, fmt, rm):
    """Round sqrt(M * 2**E) (M > 0 int) into ``fmt``; result positive.

    Integer form of ``_sqrt_round``: the candidate mantissa is ``isqrt``
    of the scaled exact value; the midpoint comparison 4T vs (2*m0+1)**2
    is exact integer arithmetic. Returns (bits, flags)."""
    frac_bits = fmt["frac_bits"]
    bias = fmt["bias"]
    emin = fmt["emin"]
    bl = M.bit_length()
    e_val = E + bl - 1
    adj = e_val % 2
    es = (e_val - adj) // 2
    if es >= emin:
        T = M << (adj + 2 * frac_bits - (bl - 1))
        m0 = math.isqrt(T)
        inexact = m0 * m0 != T
        above = 4 * T > (2 * m0 + 1) * (2 * m0 + 1)
        tie = 4 * T == (2 * m0 + 1) * (2 * m0 + 1)
        m = m0 + (1 if _sqrt_inc(rm, inexact, above, tie, m0) else 0)
        if m == (1 << (frac_bits + 1)):
            m = 1 << frac_bits
            es += 1
        bits = ((es + bias) << frac_bits) | (m - (1 << frac_bits))
        return (bits, FFLAG_NX if inexact else 0)
    T = M << (E + 2 * (frac_bits - emin))
    m0 = math.isqrt(T)
    inexact = m0 * m0 != T
    above = 4 * T > (2 * m0 + 1) * (2 * m0 + 1)
    tie = 4 * T == (2 * m0 + 1) * (2 * m0 + 1)
    k = m0 + (1 if _sqrt_inc(rm, inexact, above, tie, m0) else 0)
    flags = (FFLAG_UF | FFLAG_NX) if inexact else 0
    if k == 0:
        return (0, flags)
    if k >= (1 << frac_bits):
        return (1 << frac_bits, FFLAG_NX if inexact else 0)
    return (k, flags)


def _ieee_round(q, fmt, rm=RM_RNE):
    """Round an exact signed Fraction q to the IEEE format in ``fmt``.

    Mode-parameterized (SIG-B): ``rm`` is one of RM_RNE/RM_RTZ/RM_RDN/
    RM_RUP/RM_RMM (default RNE, preserving every pre-SIG-B caller).
    Returns (bits, flags) with flags subset of {OF, UF, NX}. Assumes q is
    finite (no NaN/Inf). A zero q returns +0 bits; callers own the sign of
    exact-zero results (RDN cancellation rule, SS4.1 of the SIG-B design).

    WS-C: implemented on the exact integer core (``_round_ratio`` on
    q.numerator / q.denominator) -- bit-identical to the former Fraction
    walk for every q, with no Fraction arithmetic performed.
    """
    if q == 0:
        return (0, 0)
    sign = 1 if q < 0 else 0
    return _round_ratio(sign, abs(q.numerator), q.denominator, 0, fmt, rm)


def _arith2_bits(a_bits, b_bits, fmt, op, rm=RM_RNE):
    """IEEE-754 add/sub/mul over raw bit patterns (mode-parameterized).

    Returns ``_FpResult(bits, flags)``. op in {'add','sub','mul'}. Any NaN
    input → canonical NaN + NV; overflow disposition per mode (SS4.1);
    inexact tiny result → UF|NX. Inf-from-Inf-input is legit (no flags).

    SIG-B: the finite path rounds the exact Fraction through
    ``_ieee_round(..., rm)`` — the pre-SIG-B host-double result-bits path
    (the old F4.2 invariant) was RNE-only and is retired. The sign of an
    exact-zero result is decided here (cancellation / +0 + -0 -> -0 only
    under RDN; like-sign zeros keep their sign; mul zero = XOR of signs).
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
        # NV only for a signaling-NaN input; qNaN propagates quietly.
        nv = (
            FFLAG_NV
            if (_is_snan_fmt(a_bits, fmt) or _is_snan_fmt(b_bits, fmt))
            else 0
        )
        return _FpResult(fmt["default_nan"], nv)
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
    # Both finite (incl. zeros and subnormals): exact integer path (WS-C).
    sa, ma, ea = _decode_finite(a_bits, fmt)
    sb, mb, eb = _decode_finite(b_bits, fmt)
    if op == "mul":
        exact_zero = ma == 0 or mb == 0
        sign = sa ^ sb
        M = ma * mb
        E = ea + eb
    else:
        sb_eff = sb if op == "add" else (sb ^ 1)
        E = ea if ea < eb else eb
        va = -ma if sa else ma
        vb = -mb if sb_eff else mb
        S = (va << (ea - E)) + (vb << (eb - E))
        exact_zero = S == 0
        sign = 1 if S < 0 else 0
        M = -S if S < 0 else S
    if exact_zero:
        # Exact-zero sign (SIG-B SS4.2): mul -> XOR of operand signs;
        # add/sub -> like-sign zeros keep their sign, mixed-sign zeros
        # and nonzero cancellation give -0 only under RDN.
        a_sign = (a_bits >> sign_shift) & 1
        b_sign = (b_bits >> sign_shift) & 1
        if op == "mul":
            zsign = a_sign ^ b_sign
        else:
            b_eff = b_sign if op == "add" else (b_sign ^ 1)
            if a_sign == b_eff:
                zsign = a_sign
            else:
                zsign = 1 if rm == RM_RDN else 0
        return _FpResult(zsign << sign_shift, 0)
    result_bits, flags = _round_int(sign, M, E, fmt, rm)
    return _FpResult(result_bits, flags)


def _sqrt_cand(T):
    """Candidate analysis for sqrt rounding.

    ``T`` is the exact Fraction whose square root is the scaled result
    mantissa (a positive Fraction). Returns (m0, inexact, above, tie):
    m0 = floor(sqrt(T)); inexact iff sqrt(T) is not an integer; above iff
    sqrt(T) is strictly above the midpoint m0 + 1/2; tie iff exactly on
    it. All comparisons are exact (4T vs (2*m0+1)^2).
    """
    m0 = math.isqrt(T.numerator // T.denominator)
    inexact = Fraction(m0 * m0) != T
    four_t = 4 * T
    mid_sq = Fraction((2 * m0 + 1) * (2 * m0 + 1))
    above = four_t > mid_sq
    tie = four_t == mid_sq
    return (m0, inexact, above, tie)


def _sqrt_inc(rm, inexact, above, tie, m0):
    """Increment decision for a positive sqrt result under mode ``rm``."""
    if not inexact:
        return False
    if rm == RM_RNE:
        return above or (tie and (m0 & 1))
    if rm == RM_RMM:
        return above or tie
    if rm in (RM_RTZ, RM_RDN):
        return False  # positive result: down == towards zero
    if rm == RM_RUP:
        return True
    return above or (tie and (m0 & 1))


def _sqrt_round(q, fmt, rm):
    """Round sqrt(q) (q an exact positive Fraction) into ``fmt``.

    Exact integer arithmetic (SIG-B SS4.4): the candidate mantissa is
    ``isqrt`` of the scaled exact value; the increment decision compares
    q against the squared midpoint. Returns (bits, flags); the result is
    always positive (sign 0) and can never overflow.
    """
    frac_bits = fmt["frac_bits"]
    bias = fmt["bias"]
    emin = fmt["emin"]
    # Normalize: q = qn * 2^e with qn in [1, 2); make e even so that
    # sqrt(q) = sqrt(qn') * 2^(e/2) with qn' in [1, 4) and root in [1, 2).
    qn, e = _frac_norm(q)
    if e % 2 != 0:
        qn = qn * 2
        e -= 1
    es = e // 2
    if es >= emin:
        # Normal result: T = qn' * 2^(2*frac_bits); root in
        # [2^frac_bits, 2^(frac_bits+1)).
        T = qn * (Fraction(2) ** (2 * frac_bits))
        m0, inexact, above, tie = _sqrt_cand(T)
        m = m0 + (1 if _sqrt_inc(rm, inexact, above, tie, m0) else 0)
        if m == (1 << (frac_bits + 1)):
            m = 1 << frac_bits
            es += 1
        bits = ((es + bias) << frac_bits) | (m - (1 << frac_bits))
        return (bits, FFLAG_NX if inexact else 0)
    # Subnormal result: scale by the subnormal LSB 2^(emin-frac_bits):
    # k_real^2 = q * 2^(2*(frac_bits-emin)).
    T = q * (Fraction(2) ** (2 * (frac_bits - emin)))
    m0, inexact, above, tie = _sqrt_cand(T)
    k = m0 + (1 if _sqrt_inc(rm, inexact, above, tie, m0) else 0)
    flags = (FFLAG_UF | FFLAG_NX) if inexact else 0
    if k == 0:
        return (0, flags)
    if k >= (1 << frac_bits):
        # Rounded up to the minimum normal: tininess after rounding,
        # so no UF (same rule as _ieee_round).
        return (1 << frac_bits, FFLAG_NX if inexact else 0)
    return (k, flags)


def _sqrt_bits(a_bits, fmt, rm=RM_RNE):
    """IEEE-754 square root over raw bits (mode-parameterized).

    NaN/±Inf/±0 propagate; a signaling NaN input → NV; negative input →
    canonical NaN + NV (no math.sqrt crash); NX iff the result is
    inexact. SIG-B: the finite positive path is exact integer arithmetic
    (``_sqrt_round``), replacing the RNE-only host-double ``math.sqrt``.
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
    _ss, _M, _E = _decode_finite(a_bits, fmt)
    result_bits, flags = _sqrt_round_int(_M, _E, fmt, rm)
    return _FpResult(result_bits, flags)


def _fma_bits(a_bits, b_bits, c_bits, fmt, sp, sc, rm=RM_RNE):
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
    a_inf = a_exp == inf_exp and a_frac == 0
    b_inf = b_exp == inf_exp and b_frac == 0
    c_inf = c_exp == inf_exp and c_frac == 0
    a_zero = a_exp == 0 and a_frac == 0
    b_zero = b_exp == 0 and b_frac == 0
    c_zero = c_exp == 0 and c_frac == 0
    a_sign = (a_bits >> sign_shift) & 1
    b_sign = (b_bits >> sign_shift) & 1
    c_sign = (c_bits >> sign_shift) & 1
    prod_sign = a_sign ^ b_sign ^ (1 if sp == -1 else 0)
    if a_nan or b_nan or c_nan:
        # NV iff any input is sNaN, or the product is 0*Inf (invalid
        # regardless of the addend being a quiet NaN).
        nv = (
            FFLAG_NV
            if (
                _is_snan_fmt(a_bits, fmt)
                or _is_snan_fmt(b_bits, fmt)
                or _is_snan_fmt(c_bits, fmt)
                or (a_inf and b_zero)
                or (b_inf and a_zero)
            )
            else 0
        )
        return _FpResult(fmt["default_nan"], nv)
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
    # Finite path: exact integer fused value, single rounding (WS-C).
    _fsa, ma, ea = _decode_finite(a_bits, fmt)
    _fsb, mb, eb = _decode_finite(b_bits, fmt)
    _fsc, mc, ec = _decode_finite(c_bits, fmt)
    Mp = ma * mb
    Ep = ea + eb
    addend_neg = (c_sign == 1) ^ (sc == -1)
    E = Ep if Ep < ec else ec
    vp = -Mp if prod_sign else Mp
    vc = -mc if addend_neg else mc
    S = (vp << (Ep - E)) + (vc << (ec - E))
    if S == 0:
        # Exact zero (SIG-B SS4.5): both-zero case keeps its sign when
        # product and addend zeros share it; mixed-sign zeros and
        # nonzero cancellation give -0 only under RDN.
        if (a_zero or b_zero) and c_zero:
            if prod_sign == 1 and addend_neg:
                return _FpResult(1 << sign_shift, 0)
            if prod_sign == 0 and not addend_neg:
                return _FpResult(0, 0)
            return _FpResult(
                (1 if rm == RM_RDN else 0) << sign_shift, 0
            )
        return _FpResult((1 if rm == RM_RDN else 0) << sign_shift, 0)
    sign = 1 if S < 0 else 0
    M = -S if S < 0 else S
    bits, flags = _round_int(sign, M, E, fmt, rm)
    if flags & FFLAG_NX:
        # R7 fix (corrected rule): underflow tininess is judged by
        # rounding the EXACT fused value (M * 2**E) to the subnormal
        # grid with ONE extra bit (half-LSB steps) under the
        # operation's own rounding mode -- UF iff that half-grid value
        # is still below min-normal in magnitude. Discriminated
        # empirically against the .sig expectations of all 44
        # Zfh/ZfhD FMA test files (928 tiny inexact cases, 0
        # mismatches): the exact-value rule over-raises UF
        # (fnmadd.h-06 cases 427/587: exact = 1023.56/1023.96
        # subnormal units, but the half-grid rounding reaches
        # min-normal and the reference raises NX only); the WS-B
        # full-grid RNE rule under-raises (case 425: exact = 1023.72
        # units, the RNE half-grid value 1023.5 stays tiny and the
        # reference raises UF|NX); the after-rounding rule misses
        # min-normal-result cases like 425. The run-#52 vector
        # (F-fnmadd.s-07 case 114) is tiny under this rule as well
        # and still raises UF.
        _hs = fmt["emin"] - fmt["frac_bits"] - 1  # half-step exponent
        if E >= _hs:
            _hq = M << (E - _hs)
        else:
            _sh = _hs - E
            _hq = M >> _sh
            _rem = M & ((1 << _sh) - 1)
            if _rem:
                _half = 1 << (_sh - 1)
                _cmp = (_rem > _half) - (_rem < _half)
                if _inc_decision(rm, _cmp, True, _hq & 1, sign):
                    _hq += 1
        _tiny = _hq < (1 << (fmt["frac_bits"] + 1))
        if _tiny:
            flags |= FFLAG_UF
        else:
            flags &= ~FFLAG_UF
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
    zeros → the sign follows the operands (fmin: -0 unless both are +0;
    fmax: +0 unless both are -0); else sign-magnitude total order.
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
        # Both zeros: the result sign is derived from the operand signs
        # (IEEE 754-2019 min/max): min keeps the sign if EITHER operand
        # is -0 (a|b), max keeps it only if BOTH are -0 (a&b). Hence
        # fmin(+0,+0) = +0 and fmax(-0,-0) = -0, while the mixed pair
        # gives fmin -0 / fmax +0.
        if is_min:
            return _FpResult(a_bits | b_bits, 0)
        return _FpResult(a_bits & b_bits, 0)
    if _sm_less(a_bits, b_bits, sign_shift):
        return _FpResult(a_bits, 0) if is_min else _FpResult(b_bits, 0)
    return _FpResult(b_bits, 0) if is_min else _FpResult(a_bits, 0)


def _minmaxm_bits(a_bits, b_bits, fmt, is_min):
    """IEEE 754-2019 minimum/maximum (RISC-V Zfa fminm/fmaxm).

    ANY NaN operand -> canonical NaN; NV iff any input is sNaN. Both
    zeros: minimum(-0,+0) = -0 and maximum(-0,+0) = +0 regardless of
    operand order. Otherwise sign-magnitude total order (as _minmax_bits).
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
    if a_nan or b_nan:
        nv = (
            FFLAG_NV
            if (_is_snan_fmt(a_bits, fmt) or _is_snan_fmt(b_bits, fmt))
            else 0
        )
        return _FpResult(fmt["default_nan"], nv)
    a_zero = a_exp == 0 and a_frac == 0
    b_zero = b_exp == 0 and b_frac == 0
    if a_zero and b_zero:
        a_sign = (a_bits >> sign_shift) & 1
        b_sign = (b_bits >> sign_shift) & 1
        sign = (a_sign | b_sign) if is_min else (a_sign & b_sign)
        return _FpResult(sign << sign_shift, 0)
    if _sm_less(a_bits, b_bits, sign_shift):
        return _FpResult(a_bits, 0) if is_min else _FpResult(b_bits, 0)
    return _FpResult(b_bits, 0) if is_min else _FpResult(a_bits, 0)


def f32_minm(a, b):
    """IEEE 754-2019 f32 minimum (Zfa fminm.s) with exception flags."""
    return _minmaxm_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, True
    )


def f32_maxm(a, b):
    """IEEE 754-2019 f32 maximum (Zfa fmaxm.s) with exception flags."""
    return _minmaxm_bits(
        _f32_operand_bits(a), _f32_operand_bits(b), _F32_FMT, False
    )


def f64_minm(a, b):
    """IEEE 754-2019 f64 minimum (Zfa fminm.d) with exception flags."""
    return _minmaxm_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, True
    )


def f64_maxm(a, b):
    """IEEE 754-2019 f64 maximum (Zfa fmaxm.d) with exception flags."""
    return _minmaxm_bits(
        _f64_operand_bits(a), _f64_operand_bits(b), _F64_FMT, False
    )


def f16_minm(a, b):
    """IEEE 754-2019 f16 minimum (Zfa fminm.h) with exception flags."""
    return _minmaxm_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, True
    )


def f16_maxm(a, b):
    """IEEE 754-2019 f16 maximum (Zfa fmaxm.h) with exception flags."""
    return _minmaxm_bits(
        _f16_operand_bits(a), _f16_operand_bits(b), _F16_FMT, False
    )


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
def _round_to_int_bits(bits, fmt, rm, exact):
    """Exact roundToInt over raw bits -> _FpResult(bits, flags).

    R4 fix: the previous float-path helpers returned the operand
    unchanged for NaN/Inf (no canonicalization, no NV on sNaN), lost
    precision through host doubles, and mangled f16 results through
    _float_to_f16. Semantics (IEEE 754 roundToInt / RISC-V fround):
    NaN -> canonical NaN with NV iff sNaN; +-Inf -> +-Inf, no flags, no
    exception; a zero result takes the operand's sign; the integer
    rounding is exact (integer core on _decode_finite); NX is raised
    iff the result differs from the operand AND ``exact`` is true
    (froundnx); overflow of the rounded integer follows _round_int's
    disposition for ``rm`` (OF|NX).
    """
    nbits = fmt["nbits"]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    sign_shift = nbits - 1
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    exp = (bits >> frac_bits) & exp_mask
    frac = bits & frac_mask
    sign = (bits >> sign_shift) & 1
    if exp == inf_exp and frac != 0:
        return _FpResult(
            fmt["default_nan"], FFLAG_NV if _is_snan_fmt(bits, fmt) else 0
        )
    if exp == inf_exp:
        return _FpResult(bits, 0)  # +-Inf -> +-Inf, no flags
    _sign, M, E = _decode_finite(bits, fmt)
    if M == 0:
        return _FpResult(sign << sign_shift, 0)  # +-0 -> +-0
    if E >= 0:
        n_mag = M << E
        inexact = False
    else:
        shift = -E
        n_mag = M >> shift
        rem = M & ((1 << shift) - 1)
        inexact = rem != 0
        if inexact:
            half = 1 << (shift - 1)
            cmp_half = (rem > half) - (rem < half)
            if _inc_decision(rm, cmp_half, True, n_mag & 1, sign):
                n_mag += 1
    if n_mag == 0:
        rbits, rflags = sign << sign_shift, 0
    else:
        rbits, rflags = _round_int(sign, n_mag, 0, fmt, rm)
    if rflags & FFLAG_OF:
        flags = rflags  # overflow disposition already carries OF|NX
    else:
        flags = FFLAG_NX if (inexact and exact) else 0
    return _FpResult(rbits, flags)


def f32_roundToInt(f, rm, exact):
    """Round f32 to integer value (still as float), exact semantics."""
    return _round_to_int_bits(_f32_operand_bits(f), _F32_FMT, rm, exact)


def f64_roundToInt(f, rm, exact):
    """Round f64 to integer value (still as float), exact semantics."""
    return _round_to_int_bits(_f64_operand_bits(f), _F64_FMT, rm, exact)


def f16_roundToInt(f, rm, exact):
    """Round f16 to integer value (still as float), exact semantics."""
    return _round_to_int_bits(_f16_operand_bits(f), _F16_FMT, rm, exact)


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
    try:
        return struct.unpack("<I", struct.pack("<f", f))[0]
    except OverflowError:
        # Finite value beyond the f32 range (e.g. fcvt.s.d narrowing):
        # IEEE RNE conversion yields +-Inf (or the max finite value just
        # below the overflow threshold) -- round exactly instead of
        # raising.
        return _ieee_round(Fraction(f), _F32_FMT)[0]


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
        # Denormal (R2 fix): the old f32-bit splice used exp-1 with the
        # UNNORMALIZED frac, corrupting every half subnormal. The exact
        # value is frac * 2**-24 (see _f16_bits_to_fraction); every half
        # subnormal is exactly representable in binary64, so the float()
        # conversion is exact.
        return float(_f16_bits_to_fraction(b & 0xFFFF))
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


def effective_rm(rm_field, frm):
    """Resolve the effective rounding mode for an FP instruction.

    ``rm_field`` is the instruction rm field (bits [14:12]), or None for
    rm-less ops (FP->FP conversions), which are dynamic-only. ``frm`` is
    the dynamic mode from fcsr bits [7:5]. Returns a concrete mode
    RM_RNE..RM_RMM (0..4). Raises IllegalInstFault on a reserved rm
    encoding (101/110) or a reserved dynamic frm (101/110/111) — the
    raise happens in compute() before any helper call, per the FUPool
    SS3.5 precedent (SIG-B SS3).
    """
    if rm_field is None or rm_field == 7:  # DYN (or no field)
        if frm > 4:
            from .runtime import IllegalInstFault

            raise IllegalInstFault(
                f"reserved dynamic rounding mode frm={frm}"
            )
        return frm
    if rm_field > 4:  # 101 / 110 reserved
        from .runtime import IllegalInstFault

        raise IllegalInstFault(f"reserved rounding mode rm={rm_field}")
    return rm_field


def f_to_int_rm(fs_bits, src_sew, rm, is_signed, nbits, sext_result):
    """RISC-V fcvt float->int under an explicit rounding mode -> (int, flags).

    Exact-Fraction version of ``f_to_int_rtz`` (SIG-B SS4.6a): the source
    is given as raw bits in the ``src_sew`` format; the exact value is
    rounded to an integer per ``rm`` (RNE ties-to-even, RMM ties-away,
    RTZ trunc, RDN floor, RUP ceil). NaN/+-Inf -> NV + saturation (the
    RTZ helper's table, preserved). For finite values NV is judged on
    the ROUNDED result; NX iff the rounded result is in range and
    inexact. ``sext_result`` sign-extends the nbits pattern to XLEN as
    in ``f_to_int_rtz``.
    """
    fmt = {16: _F16_FMT, 32: _F32_FMT, 64: _F64_FMT}[src_sew]
    frac_bits = fmt["frac_bits"]
    inf_exp = fmt["inf_exp"]
    exp_mask = fmt["exp_mask"]
    frac_mask = fmt["frac_mask"]
    sign = (fs_bits >> (fmt["nbits"] - 1)) & 1
    exp = (fs_bits >> frac_bits) & exp_mask
    frac = fs_bits & frac_mask
    if is_signed:
        pos_max = (1 << (nbits - 1)) - 1
        neg_min = -(1 << (nbits - 1))
    else:
        pos_max = (1 << nbits) - 1
        neg_min = 0
    if exp == inf_exp:
        # NaN or +-Inf: NV + saturation (NaN -> pos_max, as f_to_int_rtz).
        flags = FFLAG_NV
        if frac != 0:
            result = pos_max
        elif sign:
            result = neg_min if is_signed else 0
        else:
            result = pos_max
    else:
        _sgn, _M, _E = _decode_finite(fs_bits, fmt)
        _S = -_M if _sgn else _M
        if _E >= 0:
            fl = _S << _E
            rem_n = 0
            _sh = 0
        else:
            _sh = -_E
            fl = _S >> _sh  # floor division, also for negative _S
            rem_n = _S - (fl << _sh)  # in [0, 2**_sh)
        inexact = rem_n != 0
        if _sh:
            _cmp = (2 * rem_n > (1 << _sh)) - (2 * rem_n < (1 << _sh))
        else:
            _cmp = -1
        if rm == RM_RTZ:
            r = fl if (_S >= 0 or not inexact) else fl + 1
        elif rm == RM_RDN:
            r = fl
        elif rm == RM_RUP:
            r = fl + (1 if inexact else 0)
        elif rm == RM_RMM:
            if _cmp > 0:
                r = fl + 1
            elif _cmp == 0:
                r = fl + 1 if _S >= 0 else fl
            else:
                r = fl
        else:  # RM_RNE
            if _cmp > 0 or (_cmp == 0 and (fl & 1)):
                r = fl + 1
            else:
                r = fl
        if r < neg_min or r > pos_max:
            flags = FFLAG_NV
            result = pos_max if r > pos_max else neg_min
        else:
            flags = FFLAG_NX if inexact else 0
            result = r
    if sext_result:
        mask = (1 << nbits) - 1
        result &= mask
        if result & (1 << (nbits - 1)):
            result |= ~mask
    return (result, flags)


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


def float_to_bits_cvt(Fs1_bits, src_sew, dest_sew, rm=RM_RNE):
    """RISC-V fcvt float->float: convert source-format bits to dest bits.

    Returns (bits, flags). A qNaN/finite source converts normally, with
    a NaN source yielding the IEEE DEFAULT NaN of the destination format
    (0x7FC00000 / 0x7FF8000000000000 / 0x7E00 for s/d/h — Spike gold:
    fcvt.s.d of a non-canonical NaN -> 0x7fc00000, fcvt.d.s -> 0x7ff8...
    canonical). An sNaN source (detected from the SOURCE bits, since the
    host widening in bits_to_float16/32/64 quiets the signaling bit) also
    yields the destination default NaN but sets FFLAG_NV (RISC-V SS8.4).

    SIG-B (SS4.6c, coordinator decision): FP->FP conversions are
    dynamic-only (no rm field; the caller resolves ``frm``), and
    narrowing conversions go through the exact core
    ``_ieee_round(..., rm)`` — correct bits under every mode AND correct
    OF/UF/NX flags (closing the FUPool SS3.5 recorded OPEN gap for
    FP->FP narrowing flags). Widening is exact under every mode and
    keeps the struct round-trip. This preserves the SIG-A1 behavior:
    a finite source beyond the destination range yields +-Inf (or the
    mode-directed max-finite) with OF|NX, never an exception.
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
    if dest_sew < src_sew:
        # Narrowing: exact Fraction of the source through the core.
        src_fmt = {16: _F16_FMT, 32: _F32_FMT, 64: _F64_FMT}[src_sew]
        dest_fmt = {16: _F16_FMT, 32: _F32_FMT, 64: _F64_FMT}[dest_sew]
        if math.isinf(fs):
            sign = (Fs1_bits >> (src_sew - 1)) & 1
            return ((sign << (dest_sew - 1)) | dest_fmt["inf_exp"] << dest_fmt["frac_bits"], flags)
        if fs == 0.0:
            sign = (Fs1_bits >> (src_sew - 1)) & 1
            return (sign << (dest_sew - 1), flags)
        _csgn, _cM, _cE = _decode_finite(Fs1_bits, src_fmt)
        bits, cvt_flags = _round_int(_csgn, _cM, _cE, dest_fmt, rm)
        return (bits, flags | cvt_flags)
    if dest_sew == 16:
        bits = float16_to_bits(fs)
        inf_bits = 0x7C00
    elif dest_sew == 32:
        bits = float32_to_bits(fs)
        inf_bits = 0x7F800000
    else:
        bits = float64_to_bits(fs)
        inf_bits = 0x7FF0000000000000
    if not math.isinf(fs) and (bits & ~(1 << (dest_sew - 1))) == inf_bits:
        # Finite source beyond the destination range converted to +-Inf:
        # overflow + inexact (a +-Inf result from an infinite source is
        # exact and raises nothing).
        flags |= FFLAG_OF | FFLAG_NX
    return (bits, flags)


def int_to_float_cvt(i, dest_sew, rm=RM_RNE):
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
    _iv = int(i)
    return _round_int(1 if _iv < 0 else 0, abs(_iv), 0, fmt, rm)
