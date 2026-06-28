# ADR 0001: Per-Category Dataclass Extension for Phased Execution

> **Status:** Accepted
> **Date:** 2026-06-28
> **Relationship:** Implements ADR 0012 (Pure compute, trap at Commit) within the pyisa code generator layer
> **Related:** [pure_compute_monolithic_fallback_requirements.md](../pure_compute_monolithic_fallback_requirements.md)

## Context

ADR 0012 mandates that **all FU operations use pure `compute(operands)`** — no `ExecContext`, no `DynInst` on the `fu_operand` interface. The pyisa layer must extend its existing three-phase execution framework (Phase A → Phase B → Phase B2 → Phase C) to cover the 10 instruction categories currently excluded from `_PHASED_COMPATIBLE_CATEGORIES`.

The existing pyisa architecture uses:
1. **Per-category operand dataclasses** — one per category (e.g., `CsrOperands`, `IntAluRROperands`), produced by Phase A.
2. **Per-category result dataclasses** — one per category (e.g., `CsrResult`, `BranchResult`), consumed by Phase C.
3. **Code generation templates** — format-specific templates (e.g., `BasicPhasedDeclare`, `AmoPhasedDeclare`, `VConfPyDeclare`) that generate instruction classes with both `execute(xc)` and `compute(operands)` methods.
4. **A whitelist-based dispatcher** — `_PHASED_COMPATIBLE_CATEGORIES` gates which instructions go through phased dispatch vs. monolithic fallback.

The 10 excluded categories require pure `compute()` implementations. This ADR records the approach for extending the existing architecture, which has implications for template design, dataclass evolution, and scope boundaries between pyisa and the O3 pipeline.

## Decision

### 1. Extend per-category dataclasses individually (Option A)

Each category's operand and result dataclasses are extended with the specific fields needed for pure computation. No unified `Result` base class is introduced.

- **`CsrOperands`** already has `csr_val`, `csr_num`, `src_val` — no change needed.
- **`SystemPrivOperands`** extended with `priv_mode`, `mepc`, `sepc`, `mstatus` for trap detection.
- **`SystemPrivResult`** extended with `trap_detect: bool`, `trap_type: TrapType`, `trap_cause: int`.
- **`SystemVsetvlOperands`** extended with CSR read fields for `vl`, `vtype`.
- **`SystemVsetvlResult`** extended with CSR write fields for `vl` (currently only has `new_vtype`).
- **`LsuCmPushPopRetOperands`** extended with register list fields.
- **`LsuCmPushPopRetResult`** extended with multi-register writeback fields.
- **Vector operand/result dataclasses** extended with necessary fields for vector length, mask info.
- A new **`TrapType` enum** added to `phase_dataclasses.py` for CSR/system/vector categories that need trap or branch status signals.

**Rationale:** Per-category dataclasses are already the architecture of the codebase. Collapsing to a single `Result` would require changing the template system, the result class mapping in `isa_parser.py`, and all Phase C writer functions — a refactor with no functional benefit.

### 2. Add `compute()` to each template individually

Each template that lacks a `compute()` method gets one added. Templates are modified in place rather than redesigned:

| Template | Current | Change |
|----------|---------|--------|
| `BasicPhasedDeclare` | Has `compute()` | No changes needed |
| `AmoPhasedDeclare` | Has `compute()` (returns LsuEaResult) | No changes needed |
| `VConfPyDeclare` | No `compute()` | Add `compute()` with category, reg specs, result return |
| `VectorIntDeclare` | No `compute()` | Add `compute()` + `category_attr` |
| `VectorFloatDeclare` | No `compute()` | Add `compute()` + `category_attr` |
| `VectorLoadDeclare` | No `compute()` | Add `compute()` + `category_attr` |
| `VectorStoreDeclare` | No `compute()` | Add `compute()` + `category_attr` |
| `VectorReduceIntDeclare` | No `compute()` | Add `compute()` + `category_attr` |
| `VectorFloatMaskDeclare` | No `compute()` | Add `compute()` + `category_attr` |

**Rationale:** Each template has a distinct code structure (loads return EA, stores return EA+store_data, ALU returns result values, vectors return vector results). A single template cannot capture all patterns without excessive parameterization.

### 3. Scope boundaries: pyisa vs. O3 pipeline

The pyisa layer is responsible for:
- Code generation (templates, format functions, decoder.isa code blocks)
- Runtime (operand/result dataclasses, Phase A/B2/C dispatch, phase_executor.py)
- The `compute()` method contract (pure, no xc, returns typed Result)

The O3 pipeline is responsible for:
- The trap-at-Commit signal path (WriteBack → IEWControl → Commit)
- LSQ-native AMO/LR/SC handling (Phase B2 at pipeline level)
- The `fu_operand` / `fu_complete` interface extensions (trap_detect, branch fields)

Within the **pyisa scope**, AMO/LR/SC Phase B2 handlers may continue to call `inst.execute(xc)` for memory access — the B2 handler is a bridge that the pipeline LSQ will eventually replace. SYSTEM_PRIV Phase C handlers may call trap execution functions in the functional model (since there's no Commit stage in the functional `execute_phased()` path).

**Rationale:** The O3 pipeline integration is a separate concern. pyisa's responsibility ends at providing pure compute() and correctly structured result dataclasses. The signal path between WriteBack and Commit is a pipeline-level wiring concern.

### 4. Fix existing category determination bugs

The `_determine_category()` function in `isa_parser.py` has a bug: `fence_i` is assigned `SYSTEM_PRIV` instead of `SYSTEM_FENCE_I`. Fixed by adding a `SYSTEM_FENCE_I` check before the generic `IsNonSpeculative + IsSerializeAfter` → `SYSTEM_PRIV` rule.

## Alternatives Considered

### Unified Result dataclass with optional fields

As proposed in the requirements document (Section 3.1), a single `Result` dataclass with optional fields (`csr_write_valid`, `trap_detect`, `branch_taken`, etc.) for all categories.

**Rejected because:** Would require changing the template variable `%(result_class)s` and `%(phased_op_wb)s` resolution logic in `isa_parser.py` (`_get_result_class`), all Phase C writer function signatures, and the existing per-category result classes already work correctly for 20+ categories. The unified type would carry many unused default fields for every instruction.

### Redesign template architecture

Create a single unified template that handles all categories with parameterized compute() generation.

**Rejected because:** The pattern differences between categories (loads compute EA, ALU computes result, vectors compute element-by-element) are fundamentally different. Parameterizing a single template would require conditionals and code generation logic that would be harder to maintain than category-specific templates.

### Eliminate `_PHASED_COMPATIBLE_CATEGORIES` entirely

Remove the whitelist and route all instructions through phased dispatch by default, relying on try/except fallback.

**Rejected because:** Compute() for vector categories and VSETVL do not yet exist. The whitelist provides a gradual migration path — each category is enabled only when its compute() is verified pure. The try/except on line 560-566 already handles transient errors; removing the whitelist would break vector tests until all template work is complete.

## Consequences

- All 10 excluded categories eventually get pure `compute()` methods.
- `_PHASED_COMPATIBLE_CATEGORIES` grows from 19 to 29+ categories.
- The `fence_i` category bug is fixed as a side effect of the SYSTEM_FENCE_I work.
- Phase A readers for CSR values must be added for SYSTEM_PRIV, VSETVL, and VEC_* categories (those that detect traps or use vector configuration state).
- Phase C writers for SYSTEM_PRIV must handle `trap_detect` in the functional model (calling the appropriate runtime.py function).
- The vector templates become the largest change — 6+ templates, ~481 instructions.
- ZCMP_STACK requires new Phase A reader and Phase B2 handler functions.
