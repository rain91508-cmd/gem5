# ADR 0037 (o3_execute): FP IEEE-754 Compute Helpers — Exact-Fraction Golden Model

## Status: Implemented (2026-08-10, extended 2026-08-10 R2-A/B/C)

## Motivation

`rv64uf/ud-p-*` FP tests require IEEE-754-correct arithmetic (division,
add/sub/mul, sqrt, FMA, min/max, fcvt, fclass) with correct exception flags
(NV/DZ/OF/UF/NX). No IEEE soft-float library is usable in this environment
(softfloat/numpy/mpmath absent; PyPI softfloat is a heavy C dependency — wrong
fit). The plan-set R2 grill consensus (2026-08-10) directed extending the
in-repo `fp.py` exact-Fraction pattern already used by `f32_div` — no new
dependency.

## Decision

The FPU compute helpers in `pyisa/riscv/fp.py` (`f16_div`/`f32_div`/`f64_div`,
`_arith2_bits`, `_sqrt_bits`, `_fma_bits`, `_minmax_bits`, `_ieee_round`,
`f_to_int_rtz`, `float_to_bits_cvt`) implement IEEE-754 semantics as a
**golden reference model** using Python `Fraction` (arbitrary-precision
rational) for exact intermediate values, a single RNE rounding step, and
`struct` round-trips to/from host doubles for the result bits. They return an
`_FpResult` (immutable `int` subclass) carrying `(bits, flags)`; `compute()`
bodies read them via `int(_r)` / `_r.flags`.

**These helpers are a SPEC, not RTL.** They are CL/FL-simulation layer only.
An RTL FPU would use bit-level integer shift/add/mul algorithms (digit
recurrence or Newton-Raphson for sqrt, integer mantissa multipliers, etc.).
The helpers serve as the golden reference for RTL verification.

## Why

- IEEE-754 conformance requires correctly-rounded results and exact exception
  flags. Host-double arithmetic alone cannot produce correct f32/f16 rounding
  or flags; `Fraction` gives the exact rational value for a single rounding.
- No external dependency (grill consensus). The exact-Fraction pattern was
  already in-repo in `f32_div`.
- The fflags OR-accrual consumes the flags via the D9 physical-fflags dest
  (ADR 0007 D9-3): `result_data[fflags_dest] = od[fflags_src] | (flags & 0x1F)`.

## Known limitations (documented, accepted)

- `_sqrt_bits` uses host-double `math.sqrt` for the result bits (correctly
  rounded for f64; exact for f32/f16), NOT a bit-level algorithm — see F4.1.
- `_arith2_bits` relies on "double is exact for f32/f16" for the result-bits
  path; flags are exact via Fraction.
- `float_to_bits_cvt` returns the canonical qNaN for any NaN input (IEEE
  754-2008 default NaN propagation) and does NOT set NV for sNaN input —
  RISC-V §8.4 requires NV on sNaN. Tracked under D3/R2-A sNaN-NV completeness
  (follow-up, out of scope for the R2-C commit).

## Alternatives considered

- **A C softfloat binding** — rejected: heavy C dependency, wrong fit for the
  CL/FL golden model.
- **Host-double-only arithmetic** — rejected: cannot produce correct rounding
  or flags for f32/f16.
- **Bit-level algorithms now** — deferred to the RTL phase; the exact-Fraction
  golden model is the correct spec-first artifact.

## Spec impact

O3_Execution_Spec §4.1 records the implicit-fflags-dest contract (ADR 0007);
this ADR records the compute-layer policy. Related: ADR 0036 (flw NaN-box),
ADR 0038 (FP-CSR aliasing).

## Amendment (2026-11-27) — SIG-B rounding-mode landing

Two landings extend this decision (commits 8189409876 and 71c3e25da2); the decision text above is unchanged.

- The single RNE rounding step is now mode-parameterized. The helpers round under the effective rounding mode: the instruction's own static rounding-mode field when it encodes a mode, otherwise the value of the frm CSR, supplied to the compute bodies as a field of the FPU dataclasses. `_ieee_round` takes the mode as a parameter, as do the helpers built on it.
- The exact-arithmetic policy is unchanged, but the core is now exact-integer arithmetic: each finite operand is carried as an exact integer mantissa with its exponent, and the integer core's results are bit-identical to the `Fraction` implementation it replaced (established by differential comparison before landing). Exact intermediate values and a single rounding remain the policy; no external dependency was added.
- The host-double result paths are retired for the scalar ops: result bits no longer come from `struct` round-trips through host doubles. The exact core produces the bits and the flags under every mode.
