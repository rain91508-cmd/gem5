# Review: Duplicated Definitions in runtime.py

File: `src/cpu/pyo3/pymtl3/pyisa/riscv/runtime.py` (4433 lines)

---

## 1. `updateFPUStatus` defined twice (line 1375 and line 1410)

**Severity: High — first definition is silently dead code**

The function `updateFPUStatus` is defined at line 1375 as a stub (`return None`), then redefined at line 1410 with a full implementation that reads `mstatus` and checks FPU status. The second definition completely shadows the first. The stub at line 1375 is dead code.

```python
# Line 1375 (dead stub)
def updateFPUStatus(xc, machInst, set_dirty):
    """Update FPU status - stub for now."""
    return None  # NoFault

# Line 1410 (real implementation, shadows the above)
def updateFPUStatus(xc, machInst, set_dirty):
    """Check and update FPU status in mstatus register."""
    ...
```

**Fix:** Remove the stub at line 1375.

---

## 2. `_is_nan_f32` == `isNaNF32UI` and `_is_nan_f64` == `isNaNF64UI`

**Severity: Medium — identical logic, different names**

| Private (line 602) | Public (line 1214) |
|---|---|
| `_is_nan_f32(bits)` | `isNaNF32UI(v)` |

Both do: `exp = (bits >> 23) & 0xFF; frac = bits & 0x7FFFFF; return exp == 0xFF and frac != 0`

| Private (line 609) | Public (line 1221) |
|---|---|
| `_is_nan_f64(bits)` | `isNaNF64UI(v)` |

Both do: `exp = (bits >> 52) & 0x7FF; frac = bits & 0xFFFFFFFFFFFFF; return exp == 0x7FF and frac != 0`

The `_is_nan_*` variants are used by `_detect_fp_exceptions` (line 642). The `isNaNF*UI` variants appear unused or used elsewhere. **One pair should delegate to the other.**

Similarly, `_is_inf_f32`/`_is_inf_f64` (lines 616/623) and `_is_denormal_f32`/`_is_denormal_f64` (lines 630/636) could be consolidated with the classify functions, but are less clearly duplicated.

---

## 3. Duplicated rounding-mode switch in `_apply_rounding`, `f32_roundToInt`, `f64_roundToInt`, `f16_roundToInt`

**Severity: Medium — 4 copies of the same branching logic**

The 5-way `if rm == RM_RNE / RM_RTZ / RM_RDN / RM_RUP / RM_RMM` switch is copy-pasted in:

- `_apply_rounding` (line 970)
- `f32_roundToInt` (line 1252)
- `f64_roundToInt` (line 1284)
- `f16_roundToInt` (line 1316)

All four have identical rounding logic. The `roundToInt` functions could extract a shared `_round_float(val, rm)` helper.

---

## 4. `_sm4_ldiff` and `_sm4_L` implement the same SM4 linear function L

**Severity: Medium — near-duplicate, subtle difference**

```python
# Line 2028
def _sm4_ldiff(input_bytes):
    x = input_bytes
    return x ^ ((x << 2) | (x >> 30)) ^ ((x << 10) | (x >> 22)) ^ \
           ((x << 18) | (x >> 14)) ^ ((x << 24) | (x >> 8))

# Line 2040
def _sm4_L(b):
    b = b & 0xFFFFFFFF
    return (b ^ ((b << 2) | (b >> 30)) ^ ((b << 10) | (b >> 22)) ^ \
            ((b << 18) | (b >> 14)) ^ ((b << 24) | (b >> 8))) & 0xFFFFFFFF
```

Same operations. `_sm4_L` adds `& 0xFFFFFFFF` masking; `_sm4_ldiff` does not. `_sm4_ldiff` appears unused (only `_sm4_L` is called by `_sm4_F`, `_rvk_emu_sm4ed`, `_rvk_emu_sm4ks`).

**Fix:** Remove `_sm4_ldiff` or make it a thin wrapper around `_sm4_L`.

---

## 5. `_aes_shiftrows_64` and `_aes_invshiftrows_64` are identical functions

**Severity: Low — redundant duplication (correct but needs a comment)**

Lines 2775 and 2828 define `_aes_shiftrows_64` and `_aes_invshiftrows_64`. Both perform the **same** byte permutation:

```python
new_s0 = s0; new_s1 = s5; new_s2 = s6; new_s3 = s7
new_s4 = s4; new_s5 = s1; new_s6 = s2; new_s7 = s3
```

This is actually **correct**: with only 2 columns, shifting left by 1 is the same as shifting right by 1 (swap), so ShiftRows is self-inverse for 64-bit AES. However, the two functions are byte-for-byte duplicates. Either:
- Merge into one function (e.g., `_aes_shiftrows_64`), or
- Add a comment to `_aes_invshiftrows_64` explaining it intentionally delegates to `_aes_shiftrows_64` because the 2-column variant is self-inverse.

---

## 6. Module-level vector helpers duplicate `VTYPE` class methods

**Severity: Low — thin wrappers for backwards compatibility**

These module-level functions (lines 4256-4283) are pure delegation to `VTYPE` static methods (lines 4152-4252):

| Module function | Delegates to |
|---|---|
| `get_vflmul(vtype)` (line 4256) | `VTYPE.get_vflmul(vtype)` |
| `get_sew(vtype)` (line 4261) | `VTYPE.get_sew(vtype)` |
| `get_sew_from_vtype(vtype)` (line 4266) | `VTYPE.get_sew(vtype)` |
| `get_vlmax(vtype, vlen)` (line 4271) | `VTYPE.get_vlmax(vtype, vlen)` |
| `get_new_vtype(...)` (line 4276) | `VTYPE.get_new_vtype(...)` |
| `get_new_vl(...)` (line 4281) | `VTYPE.get_new_vl(...)` |

If no external callers use the module-level functions, these can be removed in favor of `VTYPE.*`.

---

## 7. `read_vec_element` / `write_vec_element` duplicated: module-level vs `ExecContext` methods

**Severity: Low — overlapping with slightly different logic**

- Module-level `read_vec_element` (line 1538) and `ExecContext.read_vec_element` (line 3479) both read from a vector register by element index and SEW. The `ExecContext` version adds mask-bit (sew=1) handling.
- Module-level `write_vec_element` (line 1565) and `ExecContext.write_vec_element` (line 3513) similarly overlap.

Consider whether the module-level versions are still needed.

---

## 8. `elem_mask` and `elem_mask_vseg` are identical

**Severity: Low — dead parameter**

```python
def elem_mask(v0, ei):           # line 1507
    return bool((v0 >> ei) & 1)

def elem_mask_vseg(v0, ei, nf):  # line 1520
    return bool((v0 >> ei) & 1)  # nf is accepted but unused
```

`elem_mask_vseg` accepts `nf` but ignores it entirely. Either the `nf` logic is missing, or these can be merged.

---

## 9. `i32_to_f32` == `ui32_to_f32` == `i64_to_f32` == `ui64_to_f32`

**Severity: Low — identical implementations across signed/unsigned pairs**

| Function | Line | Implementation |
|---|---|---|
| `i32_to_f32` | 881 | `freg(int(i) & 0xFFFFFFFF).v` |
| `ui32_to_f32` | 885 | `freg(int(i) & 0xFFFFFFFF).v` |
| `i64_to_f32` | 889 | `freg(int(i) & 0xFFFFFFFF).v` |
| `ui64_to_f32` | 893 | `freg(int(i) & 0xFFFFFFFF).v` |

All four are byte-for-byte identical. Similarly for `i32_to_f64`/`ui32_to_f64`/`i64_to_f64`/`ui64_to_f64` (lines 897-910, all `freg(int(i)).v`) and the `_to_f16` group (lines 913-926, all `freg(int(i) & 0xFFFF).v`).

These are stubs that don't actually do signed/unsigned-aware conversion. If they're meant to remain stubs, a single function per target width suffices. If they're meant to be correct, they need different masking for signed vs unsigned.

---

## 10. `ExecContext` (line 423) vs `ExecContext` (line 3402) — two classes with the same name

**Severity: Medium — first class is shadowed**

The `ExecContext` class is defined twice:
- Line 423: Abstract interface with `raise NotImplementedError` stubs
- Line 3402: Full implementation class (also named `ExecContext`)

The second definition shadows the first. The abstract interface at line 423 is dead code. Note the type annotation `ExecContext | None` at line 379 resolves to the second (concrete) class.

**Fix:** Rename the first one to `ExecContextBase` or `AbstractExecContext`, or remove it.

---

## Summary

| # | Issue | Severity | Lines |
|---|---|---|---|
| 1 | `updateFPUStatus` defined twice | High | 1375, 1410 |
| 2 | `_is_nan_*` == `isNaNF*UI` | Medium | 602/1214, 609/1221 |
| 3 | Rounding mode switch x4 | Medium | 970, 1252, 1284, 1316 |
| 4 | `_sm4_ldiff` == `_sm4_L` (minus mask) | Medium | 2028, 2040 |
| 5 | `_aes_shiftrows_64` == `_aes_invshiftrows_64` | Low | 2775, 2828 |
| 6 | Module-level vector helpers duplicate `VTYPE` | Low | 4256-4283 |
| 7 | `read_vec_element`/`write_vec_element` x2 | Low | 1538/3479, 1565/3513 |
| 8 | `elem_mask` == `elem_mask_vseg` (unused `nf`) | Low | 1507, 1520 |
| 9 | Integer-to-float stubs identical across sign variants | Low | 881-926 |
| 10 | `ExecContext` class defined twice (abstract shadowed) | Medium | 423, 3402 |
