# Plan F5.3 — sNaN→NV for float→float fcvt

> **Status:** GRILL APPROVED (2026-08-14) — Phase 2 implementer authorized.
> **Date:** 2026-08-14
> **Problem:** `float_to_bits_cvt(fs, dest_sew)` (`pyisa/riscv/fp.py:1872-1891`) returns the
> destination default NaN for ANY NaN input (`math.isnan(fs)`), never distinguishing sNaN
> from qNaN. RISC-V §8.4 mandates NV when an sNaN is an fcvt operand. The signaling bit is
> destroyed by f32/f16→f64 host widening (verified: `0x7F800001` → `0x7FC00001` quieted), so
> detection MUST use the source bits, not the host float.
> **Analyzer:** `sa-snan-nv-pymtl3` — mechanism validated 15/15 in the copy.

---

## 1. Root cause

`fp.py:1881` `if math.isnan(fs):` keys NaN off the host float only. The 6 float→float fcvt
bodies (`decoder.isa:2636-2703`) set `flags = 0` unconditionally, so NV never reaches fflags.
The fflags path is already wired and just never fed: fcvt body returns `FpuRIResult(flags=flags)`
→ `_extract_fpu_ri` (`phase_executor.py:1187-1193`) → FUPool OR-accrual `od[fflags_src] | (extracted.flags & 0x1F)` (`fu_pool_cl.py:1054-1060`, ADR 0007 D9-3).

## 2. Mechanism (grill-approved)

### 2.1 Detection — from source bits (D1: change the converter signature)

- `float_to_bits_cvt(fs, dest_sew)` becomes `float_to_bits_cvt(Fs1_bits, src_sew, dest_sew)`
  (no other callers exist — the analyzer verified the signature change is safe). It decodes the
  source bits itself (per `src_sew`: bit width + the NaN/sNaN predicate), so the 6 bodies just
  pass `(Fs1_bits, SRC_SEW, DST_SEW)`.
- **sNaN predicate** (D2: shared helper) — the existing `isNaNFxxUI` idiom plus mantissa-MSB
  clear (matches softfloat `specialize.h:201/236/140`):
  - f16: `isNaNF16UI(b) and not (b & 0x0200)`  (bit 9)
  - f32: `isNaNF32UI(b) and not (b & 0x00400000)`  (bit 22)
  - f64: `isNaNF64UI(b) and not (b & 0x0008000000000000)`  (bit 51)

### 2.2 NV flow

On an sNaN source, set `FFLAG_NV` (0x10) on the returned flags; the result bits stay the
destination canonical qNaN (IEEE default-NaN propagation). qNaN/finite → flags 0 (unchanged).
The flags flow through the existing `FpuRIResult.flags → extractor → FUPool OR-accrual` path.
`f_to_int_rtz` (`fp.py:1851-1852`) already sets NV for any NaN — float→int fcvt is correct and
untouched.

## 3. Scope boundaries (grill decision — F5.3 is strictly sNaN-NV)

- **NOT in scope:** NX-on-inexact-narrowing (`fcvt.s.d` of a non-representable double emits no
  NX) — track separately.
- **NOT in scope:** Zfa `fround`/`froundnx` (`decoder.isa:2644-2723`) pass NaN with no NV —
  separate follow-up.

## 4. Repro + validation test set

- **Repro (bug):** feed `0x7FF0000000000001` (f64 sNaN) to `fcvt.s.d` or `0x7F800001` (f32
  sNaN) to `fcvt.d.s` → canonical qNaN result but fflags=0 (should be NV=0x10).
- **Primary gate:** new pyisa unit test (modeled on `test_generated.py:3742`) — all 6
  float→float fcvt ops × {sNaN, qNaN, finite} asserting result bits AND flags (sNaN→0x10,
  qNaN/finite→0).
- **Regression (must stay PASS):** the 6 existing fcvt ELFs `rv64uf/ud/uzfh-p-fcvt(_w)` via
  `pyo3_run_one.py`.

## 5. Refs + flags

- RISC-V §8.4 (fcvt sNaN→NV, canonical-qNaN result); §11.6 float→int fcvt (already correct).
- ADR 0007 D9-3 (fflags OR-accrual — no change); ADR 0037 lines 47-50 (documented this gap;
  the fix closes it).
