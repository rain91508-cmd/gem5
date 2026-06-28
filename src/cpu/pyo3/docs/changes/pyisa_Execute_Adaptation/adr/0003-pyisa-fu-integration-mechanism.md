# ADR 0003: pyisa-FU Integration Mechanism — extract_results + Decode Metadata

> **Status:** Accepted (partially superseded by ADR 0002 on trap_detect — see §5)
> **Date:** 2026-06-28
> **Relationship:** Integration layer between pyisa `compute()` and the O3 FUPool/WriteBack/CL blocks
> **Related:** [ADR 0012 — Pure compute, trap at Commit](../o3_execute/adr/0012-pure-compute-trap-at-commit.md), [ADR 0001 — Per-category dataclass extension](0001-per-category-dataclass-extension.md), [ADR 0002 — pyisa Scope Boundary](0002-pyisa-scope-boundary.md)

## Context

pyisa generates per-category operand and result dataclasses (e.g., `IntAluRROperands` → `IntAluRRResult`). The O3 pipeline's FUPool needs to:

1. Call `inst.compute(operands)` — already works (method on the Instruction object).
2. Extract the result into an arrayed format (`fu_complete_result_data[MaxDestRegs]`) plus side-effect signal bits (`fu_complete_eff_addr`, `fu_complete_branch_taken`, `fu_complete_fault_detect`, `fu_complete_fault_type`).
3. Read decode-scope metadata from the instruction (e.g., `amo_op`, `csr_num`, `fence_pred/succ`, `csr_write_valid`) for blocks that need it (LSQ for AMO, WriteBack for CSR, MemDepUnit for fences).

These are two separate integration concerns:

- **Result extraction**: Converting a category-typed result dataclass (whose fields are typed as `int`, `bool`, `list`, `VecBits`) into the flat, arrayed `fu_complete` Bits bundle that the CL blocks consume. Each category has a different mapping — no single generic converter works.
- **Decode metadata**: Instruction-encoding-derived fields that are needed by CL blocks but are not produced by `compute()`. Currently, these are either parsed from `machInst` bits in the code block (e.g., `csr_num = bits(...)`) or inferred from mnemonic strings in B2 handlers (e.g., `amo_op` from `inst.mnemonic`).

## Decision

### 1. `extract_results` Dispatch Table in `phase_executor.py`

A new `_RESULT_EXTRACTOR_DISPATCH` dictionary maps category strings to extractor functions:

```python
from dataclasses import dataclass
from typing import List, Optional

@dataclass
class ExtractedResult:
    """Flat, arrayed format consumed by FUPool/fu_complete."""
    dest_vals: List[int] = field(default_factory=lambda: [0] * 4)  # MaxDestRegs
    eff_addr: int = 0
    branch_taken: bool = False
    actual_target: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    # NOTE: trap_detect/trap_type/trap_cause REMOVED per ADR 0002.
    # Unconditional traps (ECALL/MRET/SRET/WFI) use inst.opClass at Commit.
    # Operand-dependent illegal SRET is a fault (fault_detect + fault_type).

_RESULT_EXTRACTOR_DISPATCH = {
    'INT_ALU_RR': _extract_int_alu_rr,
    'INT_ALU_RI': _extract_int_alu_ri,
    'BRANCH': _extract_branch,
    'LSU_INT_LOAD': _extract_lsu_load,
    'LSU_ATOMIC': _extract_lsu_atomic,
    'CSR': _extract_csr,
    'SYSTEM_PRIV': _extract_system_priv,
    # ... per-category extractors
}
```

**Rationale:** Co-located with the existing dispatch tables (`_PHASE_A_DISPATCH`, `_PHASE_B2_DISPATCH`, `_PHASE_C_DISPATCH`). FUPool imports a single module and calls `extractor(result)`.

### 2. Decode Metadata as Generated Attributes

Decode-scope fields are set as attributes on the Instruction object during code generation. Each format function that needs them sets the attribute in the class template:

- **`csr_num`**: Added to the `CSROp` format — extracted from `bits(machInst, 31, 20)` in `__init__`.
- **`amo_op`**: Added to the `AtomicMemOp` format — extracted from `funct5` field of the instruction encoding in `__init__`.
- **`fence_pred`/`fence_succ`/`fm`**: Added to the `FenceOp` format — extracted from immediate fields in `__init__`.
- **`csr_write_valid`**: Added to the `CSROp` format — computed from opcode and rs1 field check in `__init__`.

Template example for CSROp:
```python
def template CSROpDeclare {{
class %(class_name)s(Instruction):
    ...
    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)
        self.csr_num = bits(machInst, 31, 20)
        self.csr_write_valid = %(csr_write_valid_expr)s
}};
```

**Rationale:** Puts metadata where it's naturally consumed — the CL blocks already hold a reference to the Instruction object. Avoids the fragile pattern of re-parsing from `machInst` bits in B2 handlers or Phase C writers. The code generator already has access to the instruction encoding; extracting decode fields at generation time is simpler and more maintainable.

### 3. `fault_detect`/`fault_type` Added to Applicable Result Dataclasses

All Result dataclasses that can fault get:
```python
fault_detect: bool = False
fault_type: int = 0
```

Affected: `IntAluRRResult`, `IntAluRIResult`, `LuiAuipcResult`, `LsuEaResult`, `LsuStoreComputeResult`, `CsrResult`, `SystemPrivResult`, `BranchResult`, `JumpJalResult`, `JumpJalrResult`, `JumpCJResult`, `JumpCJRResult`, `JumpCmJaltResult`.

**Rationale:** Faults are operand-dependent (misaligned EA, divide-by-zero, illegal SRET). `compute()` detects them alongside the main computation. Adding the fields to all applicable result types means the extractor can forward them uniformly through `ExtractedResult`.

### 4. `branch_taken` Added to `BranchResult`

```python
@dataclass
class BranchResult:
    new_npc: int = 0
    branch_taken: bool = False
```

**Rationale:** The FUPool needs the actual branch direction (from `compute()`) to compare against the branch predictor's prediction. This is an operand-dependent value (compares rs1 vs rs2), so it belongs in the result dataclass alongside `new_npc`.

### 5. Trap Detection — Superseded by ADR 0002 (fault vs trap distinction)

**Original decision (superseded):** `SystemPrivResult` retained `trap_detect`/`trap_type`/`trap_cause` for operand-dependent trap checks (illegal SRET from U-mode).

**Superseded by ADR 0002:** ADR 0002 (pyisa Scope Boundary) reclassifies illegal SRET as a **FAULT** (operand-dependent — depends on `priv_mode` CSR value), NOT a trap. Traps (ECALL/MRET/SRET/WFI) are unconditional, from decode (`op_class`).

**New model (per ADR 0002):**
- `SystemPrivResult` does NOT have `trap_detect`/`trap_type`/`trap_cause`.
- Illegal SRET is detected by `compute()` and returned as `fault_detect=True` + `fault_type=IllegalInstruction` (a fault, not a trap).
- Unconditional traps (ECALL/MRET/SRET/WFI) are identified by `inst.opClass` at Commit — `compute()` does NOT detect them.
- The extractor maps `fault_detect`/`fault_type` to `fu_complete_fault_detect`/`fu_complete_fault_type`. Commit reads `op_class` for unconditional trap type.

**Why the reclassification:** "Trap" implies unconditional control flow change from decode. Illegal SRET is conditional on a CSR value (operand-dependent), so it's a fault — same category as misaligned EA or divide by zero. Keeping it as `fault_detect` unifies the handling path (FUPool → WriteBack → IEWControl → Commit) and removes the redundant `trap_detect` bit.

## Alternatives Considered

### CL adapter pattern-matches on category (for result extraction)

The CL adapter directly inspects the `Result` dataclass fields using `isinstance()` checks or a visitor pattern.

**Rejected because:** Creates a coupling between pyisa dataclass definitions and CL adapter code. Adding a field to a dataclass requires updating the CL adapter, even if the field is unused. The extractor dispatch table provides a stable interface between the two layers.

### Decode metadata parsed in CL blocks (not on Instruction object)

Each CL block reads `inst.machInst` bits directly to extract decode fields.

**Rejected because:** Each block would duplicate the bit extraction logic, creating maintenance risk when encodings change. Putting decode fields on the Instruction object during generation ensures a single source of truth.

### Remove trap_detect entirely (fault-only model) — ADOPTED (supersedes original §5 decision)

Rely on `op_class` for all unconditional trap detection; treat SYSTEM_PRIV instructions as unconditional traps. Illegal SRET (operand-dependent) is reclassified as a `fault_detect`.

**Originally rejected because:** Illegal SRET from U-mode depends on a CSR value (`priv_mode`), which is an operand-dependent check. The `op_class` alone cannot distinguish legal from illegal SRET.

**Now adopted (per ADR 0002):** The operand-dependent check (illegal SRET) is a FAULT, handled by `fault_detect` in `compute()` — not a trap. Unconditional traps (ECALL/MRET/SRET/WFI) use `op_class` at Commit. This unifies the fault handling path and removes the redundant `trap_detect` bit. See §5 above.

## Consequences

- `phase_executor.py` gains a `_RESULT_EXTRACTOR_DISPATCH` dict and a set of per-category `extract_*` functions.
- `ExtractedResult` dataclass is added to `phase_dataclasses.py`.
- Decode field extraction logic moves from decoder.isa code blocks to format function templates / `__init__` methods.
- `fault_detect`/`fault_type` added to ~12 Result dataclasses (pure additive — no behavior change to functional model).
- `branch_taken` added to `BranchResult`.
- Phase C writers unchanged — they remain functional-model bridges.
- The CL adapter uses `extract_results(result)` to populate the `fu_complete` bundle, reading other metadata (`amo_op`, `csr_num`, etc.) from the Instruction object.
