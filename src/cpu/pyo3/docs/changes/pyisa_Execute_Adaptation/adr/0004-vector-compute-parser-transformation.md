# ADR 0004: Vector compute() Parser-Level Mechanical Transformation

> **Status:** Accepted
> **Date:** 2026-06-29
> **Relationship:** Extends `isa_parser.py`'s `phased_code` generation to handle vector instructions
> **Related:** [ADR 0001 — Per-category dataclass extension](0001-per-category-dataclass-extension.md), [ADR 0003 — pyisa-FU Integration Mechanism](0003-pyisa-fu-integration-mechanism.md)

## Context

Vector instructions (~481 instruction classes, ~513 `xc.*` calls) are the largest remaining category that falls back to monolithic `execute()` during phased execution. Each vector instruction's `compute()` method is a verbatim copy of its `execute()` method — all `xc.*` calls remain untouched because the ISA parser's `phased_code` generation only replaces `xc.isa.rv_type` with `self.machInst.rv_type`.

The vector code blocks in [decoder.isa](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/decoder.isa) follow 21 distinct patterns (VV, VX, VI, VF, mask, reduction, widening, narrowing, gather, compress, slide, load, store, etc.), but they all share a common structure:

```python
vd = VD(self.machInst)
vs1 = VS1(self.machInst)
vs2 = VS2(self.machInst)
vl = xc.get_vl()
vtype = xc.get_vtype()
sew = get_sew_from_vtype(vtype)
for i in range(vl):
    vs1_val = xc.read_vec_element(vs1, i, sew)
    vs2_val = xc.read_vec_element(vs2, i, sew)
    result = (vs2_val + vs1_val) & ((1 << sew) - 1)
    xc.write_vec_element(vd, i, sew, result)
```

The `xc.*` calls fall into a small number of categories:
- **CSR reads**: `xc.get_vl()`, `xc.get_vtype()` — map to `operands.vl`, `operands.vtype`
- **Vector element reads**: `xc.read_vec_element(vs1, i, sew)` — map to `operands.vec_src_0.get_element(i, sew)`
- **Vector element writes**: `xc.write_vec_element(vd, i, sew, val)` — map to `result_vec.set_element(i, sew, val)`
- **Scalar reads**: `xc.get_int_reg(rs1)` — map to `operands.scalar_val`
- **Scalar writes**: `xc.set_int_reg(vd, val)` — map to `result_0 = val`
- **Memory access**: `xc.read_memory(addr, size)`, `xc.write_memory(addr, size, val)` — side effects, stay in Phase C

## Decision

### Parser-Level Mechanical String Transformation

The [isa_parser.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/isa_parser.py) `phased_code` generation is extended with a `_transform_vector_code()` function that applies regex-based replacements to the code snippet before it is embedded in the `compute()` method template.

The transformation is applied ONLY when `self.category.startswith('VEC_')`. It performs these replacements in order:

1. **CSR reads**: `xc.get_vl()` → `operands.vl`, `xc.get_vtype()` → `operands.vtype`
2. **Scalar reads**: `xc.get_int_reg(rs1)` → `operands.scalar_val`
3. **Vector element reads** (by register variable name):
   - `xc.read_vec_element(vs1, i, sew)` → `operands.vec_src_0.get_element(i, sew)`
   - `xc.read_vec_element(vs2, i, sew)` → `operands.vec_src_1.get_element(i, sew)`
   - `xc.read_vec_element(vs3, i, sew)` → `operands.vec_src_2.get_element(i, sew)`
   - `xc.read_vec_element(vd, i, sew)` (read-modify-write) → `operands.vec_src_0.get_element(i, sew)`
   - `xc.read_vec_element(0, i, 1)` (v0 mask) → `operands.v0.get_element(i, 1)`
4. **Vector element writes**: `xc.write_vec_element(vd, i, sew, val)` → `result_vec.set_element(i, sew, val)`
5. **Scalar writes**: `xc.set_int_reg(vd, val)` → `result_0 = val`
6. **Full register access**: `xc.get_vreg(0)` → `operands.v0.value`
7. **Memory ops** (for VEC_LSU_UNIT_STRIDE_LOAD/STORE):
   - `xc.read_memory(addr, size)` → `eff_addrs.append(addr); elem_sizes.append(size)`
   - `xc.write_memory(addr, size, val)` → `eff_addrs.append(addr); elem_sizes.append(size); store_data.append(val)`
8. **Result construction**: Injects `result_vec = VecBits(0, 128, sew)` before the first loop, and appends `_result = VecAluVVResult(vec_result=result_vec)` (or category-appropriate result class) after the loop body.

### Why Parser-Level, Not Manual decoder.isa Rewrite

**Rejected alternative: Manual rewrite of all ~481 vector code blocks in decoder.isa.**

| Factor | Parser transformation | Manual rewrite |
|--------|---------------------|----------------|
| Lines changed | ~100 lines in one file | ~5000 lines across decoder.isa |
| Error risk | Low (mechanical, tested by regeneration) | High (manual editing of 481 blocks) |
| Maintenance | Auto-applies to new instructions | Must remember to dual-path |
| Debugging | Single transformation to debug | 481 individual blocks to verify |
| Edge cases | Regex may miss unusual patterns | Can handle each case precisely |

The parser-level approach was chosen because the vector code blocks are remarkably consistent in their use of `xc.*` calls. The 21 distinct patterns all use the same `xc.*` method signatures — only the computation logic between read and write differs. A mechanical transformation is sufficient and far less error-prone than manual rewriting.

### Memory Ops: EA-in-compute, Access-in-Phase-C

For vector memory operations (VleOp/VseOp), the compute() phase generates the list of effective addresses for each element. The Phase C writer iterates these lists to perform the actual memory access. This mirrors the scalar LSU pattern (Phase B computes EA, Phase B2 accesses memory).

The result dataclasses for vector loads/stores carry:
- `eff_addrs: list` — per-element effective addresses
- `elem_sizes: list` — per-element access sizes (in bytes)
- `store_data: list` — per-element data values (stores only)

### v0 Mask Register

The `v0` vector register (used for mask-based predication) is added as a `v0: VecBits` field to all vector operand dataclasses. Phase A reads v0 alongside the other source vector registers. The transformed compute() reads mask bits via `operands.v0.get_element(i, 1)`.

### Template Changes

All 7 vector instruction templates in [vector_stub.isa](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/formats/vector_stub.isa) are updated to use the `_result` + `phased_post_code` pattern:

```python
def compute(self, operands):
%(phased_op_rd)s
%(phased_code)s
%(phased_post_code)s
    try:
        return _result
    except NameError:
        return %(result_class)s(%(phased_op_wb)s)
```

This allows the transformed code to set `__result` directly, while falling back to the original result construction for non-vector instructions.

## Consequences

- All ~481 vector instructions now have `compute()` methods that can execute without `xc` — they use VecBits get/set on pre-read operand data.
- The `_PHASED_COMPATIBLE_CATEGORIES` whitelist already includes all VEC_* categories, so they will route through phased dispatch automatically after regeneration.
- ~30 vector memory ops may have edge cases in the transformation (segmented loads/stores, fault-only-first). These fall back to monolithic `execute()` via the existing exception handler.
- ~10 scalar-result ops (vmv.x.s, vcpop.m, vfirst.m) are handled by the `xc.set_int_reg()` → `result_0 = val` replacement.
- The transformation is regex-based and may miss unusual patterns. Any missed patterns cause a `NameError` at compute() time, which is caught and triggers monolithic fallback — no silent correctness issues.
- New vector instructions added to decoder.isa in the future automatically get the transformation applied, with no additional work.
