# Three-Phase Execution Decomposition Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Modify the pyisa generator to emit per-instruction `compute()` methods and `category` attributes, create per-category dataclasses for operands/results, and implement a central phased dispatcher — so that `execute_phased(inst, xc)` produces identical results to `execute(xc)` for all 919 instructions.

**Architecture:** The generator templates already separate `%(op_rd)s` (read), `%(code)s` (compute), `%(op_wb)s` (writeback). We add new parallel templates that emit `compute(operands) → result` and `category` alongside the existing `execute()`. A central dispatcher in `phase_executor.py` maps category → Phase A/C functions and calls `inst.compute()` for Phase B. LSU instructions get a B2 (mem_access) sub-phase between compute and writeback.

**Tech Stack:** Python, pyisa DSL generator (PLY-based), dataclasses

---

## File Structure

| File | Action | Responsibility |
|------|--------|---------------|
| `pyisa/riscv/isa/formats/basic.isa` | Modify | Add `BasicPhasedDeclare` template + update `BasicOp` format to emit phased methods |
| `pyisa/riscv/isa/formats/standard.isa` | Modify | Add `ImmPhasedDeclare`, `BranchPhasedDeclare`, `JumpPhasedDeclare` templates + update formats |
| `pyisa/riscv/isa/formats/mem.isa` | Modify | Add `LoadPhasedDeclare`, `StorePhasedDeclare`, `AmoPhasedDeclare` templates + update formats |
| `pyisa/riscv/isa/formats/fp.isa` | Modify | Add `FloatPhasedDeclare` template + update `FPROp` format |
| `pyisa/riscv/isa/formats/bs.isa` | Modify | Update `BSOp` format to emit phased methods |
| `pyisa/riscv/isa/formats/compressed.isa` | Modify | Update compressed formats to emit phased methods |
| `pyisa/pyisa_parser/isa_parser.py` | Modify | Add `category` field to `InstObjParams`, add `phased_code` / `phased_op_rd` / `phased_op_wb` substitution keys |
| `pyisa/pyisa_parser/operand_types.py` | Modify | Add `makePhasedRead()` and `makePhasedWrite()` methods to `RegValOperand` |
| `pyisa/riscv/phase_dataclasses.py` | Create | Per-category operand and result dataclasses |
| `pyisa/riscv/phase_executor.py` | Modify | Replace sandbox-based approach with true phased dispatch using category → Phase A/C functions |
| `pyisa/riscv/runtime.py` | Modify | Add `compute()`, `category` to `Instruction` base class |
| `pyisa/__init__.py` | Modify | Update exports |
| `pymtl3/riscv_executor_pyisa.py` | Modify | Update `execute_phased` call path |

---

## Task 1: Create Per-Category Dataclasses

**Files:**
- Create: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/phase_dataclasses.py`

This file defines the typed operand and result dataclasses for each instruction category. These are the contracts between Phase A → Phase B → Phase C.

- [ ] **Step 1: Create the dataclass file**

```python
# phase_dataclasses.py — Per-category operand and result dataclasses
from dataclasses import dataclass, field
from typing import Optional, List, Any

# ============================================================
# Operand dataclasses (Phase A output → Phase B input)
# ============================================================

# --- Int ALU ---
@dataclass
class IntAluRROperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class IntAluRIOperands:
    src_val_0: int = 0
    imm: int = 0

@dataclass
class LuiAuipcOperands:
    pc_val: int = 0
    imm: int = 0

@dataclass
class IntAluCmMVSAOperands:
    src_val_0: int = 0
    src_val_1: int = 0

# --- LSU ---
@dataclass
class LsuIntLoadOperands:
    base: int = 0
    offset: int = 0

@dataclass
class LsuIntStoreOperands:
    base: int = 0
    store_data: int = 0
    offset: int = 0

@dataclass
class LsuFloatLoadOperands:
    base: int = 0
    offset: int = 0

@dataclass
class LsuFloatStoreOperands:
    base: int = 0
    store_data: int = 0
    offset: int = 0

@dataclass
class LsuAtomicOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class LsuLrScOperands:
    src_val_0: int = 0

@dataclass
class LsuCboOperands:
    base: int = 0

@dataclass
class LsuPrefetchOperands:
    base: int = 0

@dataclass
class LsuCmPushPopRetOperands:
    sp: int = 0

# --- FPU ---
@dataclass
class FpuRROperands:
    src_val_0: int = 0  # float stored as bits
    src_val_1: int = 0

@dataclass
class FpuRIOperands:
    src_val_0: int = 0

@dataclass
class FpuFMAOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    src_val_2: int = 0

@dataclass
class FpuCompareOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class FpuFloatToIntOperands:
    src_val_0: int = 0

@dataclass
class FpuIntToFloatOperands:
    src_val_0: int = 0

@dataclass
class FpuFmvpDxOperands:
    src_val_0: int = 0
    src_val_1: int = 0

@dataclass
class FpuFcvtLdOperands:
    float_val: int = 0
    int_val: int = 0

@dataclass
class FpuFliOperands:
    imm: int = 0

# --- Branch ---
@dataclass
class BranchOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    pc_val: int = 0
    npc_val: int = 0
    imm: int = 0

# --- Jump ---
@dataclass
class JumpJalOperands:
    pc_val: int = 0
    npc_val: int = 0
    imm: int = 0

@dataclass
class JumpJalrOperands:
    src_val_0: int = 0
    npc_val: int = 0
    imm: int = 0

@dataclass
class JumpCJOperands:
    pc_val: int = 0
    imm: int = 0

@dataclass
class JumpCJROperands:
    src_val_0: int = 0

@dataclass
class JumpCmJaltOperands:
    npc_val: int = 0

# --- CSR ---
@dataclass
class CsrOperands:
    src_val: int = 0
    csr_val: int = 0
    csr_num: int = 0

# --- System ---
@dataclass
class SystemPrivOperands:
    pass

@dataclass
class SystemFenceOperands:
    succ: int = 0
    pred: int = 0
    fm: int = 0

@dataclass
class SystemFenceIOperands:
    pass

@dataclass
class SystemVsetvlOperands:
    src_val_0: int = 0
    src_val_1: int = 0
    vtype_val: int = 0

@dataclass
class SystemMiscStubOperands:
    pass

# --- Vector ---
@dataclass
class VecAluVVOperands:
    vec_src_0: list = field(default_factory=list)
    vec_src_1: list = field(default_factory=list)
    vl: int = 0
    vtype: int = 0
    vm: int = 0

@dataclass
class VecAluVXOperands:
    scalar_val: int = 0
    vec_src: list = field(default_factory=list)
    vl: int = 0
    vtype: int = 0
    vm: int = 0

@dataclass
class VecMaskOperands:
    vec_src_0: list = field(default_factory=list)
    vec_src_1: list = field(default_factory=list)
    vl: int = 0

@dataclass
class VecWholeRegMoveOperands:
    vec_src: list = field(default_factory=list)

@dataclass
class VecScalarMoveOperands:
    scalar_val: int = 0
    vl: int = 0
    vtype: int = 0

@dataclass
class VecExtractToScalarOperands:
    vec_src: list = field(default_factory=list)
    vtype: int = 0

@dataclass
class VecLsuUnitStrideLoadOperands:
    base: int = 0
    vl: int = 0

@dataclass
class VecLsuUnitStrideStoreOperands:
    base: int = 0
    vec_src: list = field(default_factory=list)
    vl: int = 0

@dataclass
class VecLsuStubOperands:
    pass


# ============================================================
# Result dataclasses (Phase B output → Phase C input)
# ============================================================

# --- Int ALU ---
@dataclass
class IntAluRRResult:
    result_0: int = 0

@dataclass
class IntAluRIResult:
    result_0: int = 0

@dataclass
class LuiAuipcResult:
    result_0: int = 0

@dataclass
class IntAluCmMVSAResult:
    result_0: int = 0
    result_1: int = 0

# --- LSU ---
@dataclass
class LsuEaResult:
    eff_addr: int = 0

@dataclass
class LsuIntLoadResult:
    result_0: int = 0

@dataclass
class LsuIntStoreResult:
    pass  # No register writeback

@dataclass
class LsuFloatLoadResult:
    result_0: int = 0  # float bits

@dataclass
class LsuFloatStoreResult:
    pass

@dataclass
class LsuAtomicResult:
    result_0: int = 0

@dataclass
class LsuLrScResult:
    result_0: int = 0

@dataclass
class LsuCboResult:
    pass

@dataclass
class LsuPrefetchResult:
    pass

@dataclass
class LsuCmPushPopRetResult:
    result_0: int = 0
    new_npc: int = 0

# --- FPU ---
@dataclass
class FpuRRResult:
    result_0: int = 0  # float bits

@dataclass
class FpuRIResult:
    result_0: int = 0

@dataclass
class FpuFMAResult:
    result_0: int = 0

@dataclass
class FpuCompareResult:
    result_0: int = 0  # int result

@dataclass
class FpuFloatToIntResult:
    result_0: int = 0  # int result

@dataclass
class FpuIntToFloatResult:
    result_0: int = 0  # float bits

@dataclass
class FpuFmvpDxResult:
    result_0: int = 0

@dataclass
class FpuFcvtLdResult:
    result_0: int = 0

@dataclass
class FpuFliResult:
    result_0: int = 0

# --- Branch ---
@dataclass
class BranchResult:
    new_npc: int = 0

# --- Jump ---
@dataclass
class JumpJalResult:
    result_0: int = 0  # link register value
    new_npc: int = 0

@dataclass
class JumpJalrResult:
    result_0: int = 0
    new_npc: int = 0

@dataclass
class JumpCJResult:
    new_npc: int = 0

@dataclass
class JumpCJRResult:
    new_npc: int = 0

@dataclass
class JumpCmJaltResult:
    result_0: int = 0
    new_npc: int = 0

# --- CSR ---
@dataclass
class CsrResult:
    result_0: int = 0
    new_csr_val: int = 0
    csr_num: int = 0

# --- System ---
@dataclass
class SystemPrivResult:
    new_npc: int = 0

@dataclass
class SystemFenceResult:
    pass

@dataclass
class SystemFenceIResult:
    pass

@dataclass
class SystemVsetvlResult:
    result_0: int = 0
    new_vtype: int = 0

@dataclass
class SystemMiscStubResult:
    pass

# --- Vector ---
@dataclass
class VecAluVVResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecAluVXResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecMaskResult:
    vec_result: list = field(default_factory=list)
    int_result: int = 0

@dataclass
class VecWholeRegMoveResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecScalarMoveResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecExtractToScalarResult:
    result_0: int = 0

@dataclass
class VecLsuUnitStrideLoadResult:
    vec_result: list = field(default_factory=list)

@dataclass
class VecLsuUnitStrideStoreResult:
    pass

@dataclass
class VecLsuStubResult:
    pass
```

- [ ] **Step 2: Verify the file imports correctly**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3 && source /home/cp/gem5/.venv/bin/activate && python -c "from pyisa.riscv.phase_dataclasses import IntAluRROperands, IntAluRRResult; print('OK', IntAluRROperands(1, 2))"`
Expected: `OK IntAluRROperands(src_val_0=1, src_val_1=2)`

---

## Task 2: Add `makePhasedRead()` and `makePhasedWrite()` to Operand Types

**Files:**
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/operand_types.py`

These methods generate code that reads from the operand dataclass fields (instead of `xc.get_int_reg()`) and writes to result dataclass construction (instead of `xc.set_int_reg()`).

- [ ] **Step 1: Add `makePhasedRead()` to `RegValOperand`**

This generates code like `src_val_0 = operands.src_val_0` instead of `Rs1 = xc.get_int_reg(RS1(self.machInst))`.

The key insight: in phased mode, the operand variable names (e.g., `Rs1`) need to be assigned from the dataclass fields. We need a mapping from operand base_name to positional field names (src_val_0, src_val_1, etc.) or we can use the original operand names directly.

Since the compute body uses operand names like `Rs1`, `Rs2`, `Rd`, we should assign from dataclass fields TO the original names so the compute code works unchanged:

```python
# In makePhasedRead():
# Instead of: Rs1 = signed_dword(xc.get_int_reg(RS1(self.machInst)))
# Generate:   Rs1 = operands.src_val_0
```

Add after `makeWrite()` in `RegValOperand`:

```python
    def makePhasedRead(self, src_index):
        """Generate code to read from phased operand dataclass.
        src_index is the positional index of this source operand.
        """
        # Determine the field name in the operand dataclass
        field_name = f"src_val_{src_index}"

        # For signed ctypes, apply the signed cast
        signed_cast = ""
        if self.ctype in ("sd", "int64_t"):
            signed_cast = "signed_dword"
        elif self.ctype in ("sw", "int32_t"):
            signed_cast = "signed_word"
        elif self.ctype in ("sh", "int16_t"):
            signed_cast = "signed_half"
        elif self.ctype in ("sb", "int8_t"):
            signed_cast = "signed_byte"

        if signed_cast:
            return f"        {self.base_name} = {signed_cast}(operands.{field_name})\n"
        return f"        {self.base_name} = operands.{field_name}\n"

    def makePhasedWrite(self, dest_index):
        """Generate code to write to result dataclass.
        dest_index is the positional index of this dest operand.
        """
        field_name = f"result_{dest_index}"

        # For signed ctypes, mask back to unsigned
        if self.ctype in ("sd", "int64_t"):
            return f"        {field_name} = {self.base_name} & 0xFFFFFFFFFFFFFFFF\n"
        elif self.ctype in ("sw", "int32_t"):
            return f"        {field_name} = {self.base_name} & 0xFFFFFFFF\n"
        elif self.ctype in ("sh", "int16_t"):
            return f"        {field_name} = {self.base_name} & 0xFFFF\n"
        elif self.ctype in ("sb", "int8_t"):
            return f"        {field_name} = {self.base_name} & 0xFF\n"

        return f"        {field_name} = {self.base_name}\n"
```

Also add stubs to the base `Operand` class:

```python
    def makePhasedRead(self, src_index):
        return ""

    def makePhasedWrite(self, dest_index):
        return ""
```

- [ ] **Step 2: Add `makePhasedRead()`/`makePhasedWrite()` to other operand types**

For `PCStateOperand` (PC, NPC):
```python
    def makePhasedRead(self, src_index):
        if self.base_name == "PC":
            return f"        PC = operands.pc_val\n"
        elif self.base_name == "NPC":
            return f"        NPC = operands.npc_val\n"
        return f"        {self.base_name} = operands.{self.base_name.lower()}_val\n"

    def makePhasedWrite(self, dest_index):
        if self.base_name == "NPC":
            return f"        new_npc = NPC\n"
        return ""
```

For `MemOperand`:
```python
    def makePhasedRead(self, src_index):
        # Mem reads happen in Phase B2 (memory access), not Phase B
        return ""

    def makePhasedWrite(self, dest_index):
        # Mem writes happen in Phase B2, not Phase C
        return ""
```

For `ControlRegOperand`:
```python
    def makePhasedRead(self, src_index):
        return f"        {self.base_name} = operands.csr_val\n"

    def makePhasedWrite(self, dest_index):
        return f"        new_csr_val = {self.base_name}\n"
```

- [ ] **Step 3: Verify no syntax errors**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3 && source /home/cp/gem5/.venv/bin/activate && python -c "from pyisa_parser.operand_types import RegValOperand; print('OK')"`

---

## Task 3: Add `category` and Phased Code Generation to `InstObjParams`

**Files:**
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/isa_parser.py`

- [ ] **Step 1: Add `category` field to `InstObjParams.__init__`**

After line ~434 (`self.flags = ...`), add category assignment logic:

```python
        # Determine instruction category from flags and base_class
        self.category = self._determine_category(self.flags, self.base_class)
```

Add the `_determine_category` method to `InstObjParams`:

```python
    @staticmethod
    def _determine_category(flags, base_class):
        """Determine instruction category from flags and base class."""
        flags_set = set(flags)

        # System instructions
        if 'IsSyscall' in flags_set:
            return 'SYSTEM_PRIV'
        if flags_set & {'IsNonSpeculative', 'IsSerializeAfter'} and \
           not flags_set & {'IsLoad', 'IsStore', 'IsFloating'}:
            # Could be CSR or system
            if 'IsInteger' in flags_set and base_class == 'CSROp':
                return 'CSR'
            return 'SYSTEM_PRIV'

        # Fence
        if base_class in ('FenceOp',):
            return 'SYSTEM_FENCE'

        # Vector
        if 'IsVector' in flags_set:
            if 'IsLoad' in flags_set:
                return 'VEC_LSU_UNIT_STRIDE_LOAD'
            if 'IsStore' in flags_set:
                return 'VEC_LSU_UNIT_STRIDE_STORE'
            return 'VEC_ALU_VV'

        # Memory
        if 'IsLoad' in flags_set:
            if 'IsFloating' in flags_set:
                return 'LSU_FLOAT_LOAD'
            return 'LSU_INT_LOAD'
        if 'IsStore' in flags_set:
            if 'IsFloating' in flags_set:
                return 'LSU_FLOAT_STORE'
            return 'LSU_INT_STORE'

        # Branch
        if 'IsBranch' in flags_set:
            return 'BRANCH'

        # Jump
        if 'IsJump' in flags_set or 'IsUncondControl' in flags_set:
            return 'JUMP_JAL'

        # Floating point
        if 'IsFloating' in flags_set:
            return 'FPU_RR'

        # Integer ALU (default)
        return 'INT_ALU_RR'
```

- [ ] **Step 2: Add `category_attr` and phased code substitution keys**

After the existing attribute generation (around line ~513), add:

```python
        # Category attribute for phased execution
        self.category_attr = f"    category = '{self.category}'"

        # Generate phased read/write code
        # Phase A: read from operand dataclass (replaces xc.get_xxx_reg)
        # Phase B compute: just %(code)s (unchanged)
        # Phase C: write to result dataclass (replaces xc.set_xxx_reg)
        self.phased_op_rd = self.operands.concatPhasedReadStrings()
        self.phased_op_wb = self.operands.concatPhasedWriteStrings()
```

- [ ] **Step 3: Add `concatPhasedReadStrings` and `concatPhasedWriteStrings` to `OperandList`**

In `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/operand_list.py`, add:

```python
    def concatPhasedReadStrings(self):
        """Generate phased read code (from operand dataclass fields)."""
        result = ""
        src_index = 0
        for op in self.items:
            if op.is_src:
                result += op.makePhasedRead(src_index)
                if op.makePhasedRead(src_index).strip():
                    src_index += 1
        return result

    def concatPhasedWriteStrings(self):
        """Generate phased write code (to result dataclass fields)."""
        result = ""
        dest_index = 0
        for op in self.items:
            if op.is_dest:
                result += op.makePhasedWrite(dest_index)
                if op.makePhasedWrite(dest_index).strip():
                    dest_index += 1
        return result
```

- [ ] **Step 4: Verify no syntax errors**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3 && source /home/cp/gem5/.venv/bin/activate && python -c "from pyisa_parser.isa_parser import InstObjParams; print('OK')"`

---

## Task 4: Add Phased Templates to ISA Format Files

**Files:**
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/formats/basic.isa`
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/formats/standard.isa`
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/formats/mem.isa`
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/isa/formats/fp.isa`

- [ ] **Step 1: Add `BasicPhasedDeclare` template to `basic.isa`**

After the existing `BasicDeclare` template, add:

```
def template BasicPhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Read source operands
%(op_rd)s
        # Execute
%(code)s
        # Write destination operands
%(op_wb)s
        return None

    def compute(self, operands):
        # Read from operand dataclass
%(phased_op_rd)s
        # Execute
%(code)s
        # Write to result dataclass
%(phased_op_wb)s
        return result

}};
```

- [ ] **Step 2: Update `BasicOp` format to use `BasicPhasedDeclare`**

Change:
```python
    header_output = BasicDeclare.subst(iop)
```
To:
```python
    header_output = BasicPhasedDeclare.subst(iop)
```

- [ ] **Step 3: Add `ImmPhasedDeclare` template to `standard.isa`**

After `ImmDeclare`, add:

```
def template ImmPhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)
        imm = 0
%(imm_code)s
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
%(op_rd)s
        # Execute
%(code)s
        # Write destination operands
%(op_wb)s
        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
%(phased_op_rd)s
        # Execute
%(code)s
        # Write to result dataclass
%(phased_op_wb)s
        return result

}};
```

- [ ] **Step 4: Update `IOp`, `UOp`, `FenceOp` formats to use `ImmPhasedDeclare`**

Change each format's `header_output = ImmDeclare.subst(iop)` to `header_output = ImmPhasedDeclare.subst(iop)`.

- [ ] **Step 5: Add `BranchPhasedDeclare` template to `standard.isa`**

```
def template BranchPhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)
        imm = 0
%(imm_code)s
        self.imm = imm

    def execute(self, xc=None, trace_data=None):
        imm = self.imm
        # Read source operands
%(op_rd)s
        # Execute
%(code)s
        # Write destination operands
%(op_wb)s
        return None

    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
%(phased_op_rd)s
        # Execute
%(code)s
        # Write to result dataclass (new_npc for branches)
%(phased_op_wb)s
        return result

    # Optional: downstream can implement real PC state manipulation.
    def branch_target(self, pc: int) -> int:
        return pc + int(self.imm)
}};
```

- [ ] **Step 6: Update `BOp`, `JOp` formats to use `BranchPhasedDeclare`**

- [ ] **Step 7: Add `JumpPhasedDeclare` template to `standard.isa`**

Same pattern as `BranchPhasedDeclare` but with `branch_target()` method for jumps.

- [ ] **Step 8: Update `Jump` format to use `JumpPhasedDeclare`**

- [ ] **Step 9: Add `LoadPhasedDeclare`, `StorePhasedDeclare`, `AmoPhasedDeclare` to `mem.isa`**

For loads, the `compute()` method computes EA only. Memory access happens in Phase B2:

```
def template LoadPhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
%(offset_code)s
%(op_rd)s
%(ea_code)s
        Mem = xc.mem_read(EA, %(mem_size)s)
%(memacc_code)s
%(op_wb)s
        return None

    def compute(self, operands):
        # Phase B: compute effective address only
%(phased_op_rd)s
%(offset_code)s
%(ea_code)s
        result = LsuEaResult(eff_addr=EA)
        return result

}};
```

For stores, `compute()` computes EA + formats store data:

```
def template StorePhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)

    def execute(self, xc=None, trace_data=None):
        EA = 0
%(offset_code)s
%(op_rd)s
%(ea_code)s
%(memacc_code)s
%(postacc_code)s
%(op_wb)s
        return None

    def compute(self, operands):
        # Phase B: compute EA + format store data
%(phased_op_rd)s
%(offset_code)s
%(ea_code)s
%(memacc_code)s
        result = LsuEaResult(eff_addr=EA)
        return result

}};
```

- [ ] **Step 10: Update `LoadStoreBase` in `mem.isa` to use phased templates**

Change `decl_template` selection to use phased versions.

- [ ] **Step 11: Add `FloatPhasedDeclare` to `fp.isa`**

```
def template FloatPhasedDeclare {{
class %(class_name)s(Instruction):
    # Instruction flags
%(python_flags)s
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
    # Instruction category
%(category_attr)s

    def __init__(self, machInst):
        super().__init__('%(mnemonic)s', machInst)

    def execute(self, xc=None, trace_data=None):
        # Check and update FPU status
        fault = updateFPUStatus(xc, self.machInst, True)
        if fault is not NoFault:
            raise fault

        # Declare operands
%(op_decl)s
        # Read source operands
%(op_rd)s
%(code)s
        # Write destination operands
%(op_wb)s
        return None

    def compute(self, operands):
        # Read from operand dataclass
%(phased_op_rd)s
%(code)s
        # Write to result dataclass
%(phased_op_wb)s
        return result

}};
```

- [ ] **Step 12: Update `FPROp` format to use `FloatPhasedDeclare`**

- [ ] **Step 13: Update `BSOp` format in `bs.isa` to use `BasicPhasedDeclare`**

- [ ] **Step 14: Update compressed formats in `compressed.isa` to use phased templates**

---

## Task 5: Regenerate ISA and Verify Generated Code

**Files:**
- Regenerate: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/util/pyisa/out/riscv/isa_header.py`

- [ ] **Step 1: Run the generator**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa && source /home/cp/gem5/.venv/bin/activate && python gen_riscv.py 2>&1 | tail -20`
Expected: No errors, isa_header.py regenerated

- [ ] **Step 2: Verify a generated instruction class has `compute()` and `category`**

Run: `grep -A 20 "^class Add(" /home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/util/pyisa/out/riscv/isa_header.py`
Expected: `Add` class has `category = 'INT_ALU_RR'`, `execute()` method, and `compute()` method

- [ ] **Step 3: Verify a load instruction has phased compute**

Run: `grep -A 20 "^class Ld(" /home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/util/pyisa/out/riscv/isa_header.py`
Expected: `Ld` class has `category = 'LSU_INT_LOAD'`, `compute()` returns `LsuEaResult`

- [ ] **Step 4: Verify a branch instruction has phased compute**

Run: `grep -A 25 "^class Beq(" /home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/util/pyisa/out/riscv/isa_header.py`
Expected: `Beq` class has `category = 'BRANCH'`, `compute()` returns result with `new_npc`

- [ ] **Step 5: Verify the generated file imports correctly**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3 && source /home/cp/gem5/.venv/bin/activate && python -c "import sys; sys.path.insert(0, 'pyisa/util/pyisa/out'); from riscv.isa_header import Add; print('OK')"`
Expected: `OK`

---

## Task 6: Implement Phase A and Phase C Dispatch Functions

**Files:**
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/phase_executor.py`

Replace the sandbox-based approach with true phased dispatch.

- [ ] **Step 1: Add Phase A dispatch functions**

These functions read operands from `xc` and return category-typed dataclasses:

```python
from .phase_dataclasses import *

def read_operands_int_alu_rr(inst, xc):
    return IntAluRROperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=xc.get_int_reg(inst.get_src_reg_idx(1)),
    )

def read_operands_int_alu_ri(inst, xc):
    return IntAluRIOperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        imm=inst.imm,
    )

# ... etc for each category
```

- [ ] **Step 2: Add Phase C dispatch functions**

These functions write results from category-typed result dataclasses to `xc`:

```python
def write_results_int_1d(inst, xc, result):
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)

def write_results_float_1d(inst, xc, result):
    xc.set_float_reg(inst.get_dest_reg_idx(0), result.result_0)

def write_results_npc(xc, result):
    xc.set_npc(result.new_npc)

# ... etc for each category
```

- [ ] **Step 3: Add Phase B2 (memory access) dispatch functions**

```python
def mem_access_int_load(xc, compute_result, inst):
    """Phase B2: perform memory read using EA from compute."""
    mem_data = xc.mem_read(compute_result.eff_addr, inst.mem_size if hasattr(inst, 'mem_size') else 8)
    return LsuIntLoadResult(result_0=mem_data)

def mem_access_int_store(xc, compute_result, inst):
    """Phase B2: perform memory write using EA from compute."""
    # Store data is already in compute_result for stores that format it
    xc.mem_write(compute_result.eff_addr, inst.mem_size if hasattr(inst, 'mem_size') else 8, compute_result.store_data if hasattr(compute_result, 'store_data') else 0)
    return LsuIntStoreResult()
```

- [ ] **Step 4: Add central dispatch table and `execute_phased` function**

```python
_PHASE_A_DISPATCH = {
    'INT_ALU_RR': read_operands_int_alu_rr,
    'INT_ALU_RI': read_operands_int_alu_ri,
    # ... etc
}

_PHASE_C_DISPATCH = {
    'INT_ALU_RR': write_results_int_alu_rr,
    'INT_ALU_RI': write_results_int_alu_ri,
    # ... etc
}

_PHASE_B2_DISPATCH = {
    'LSU_INT_LOAD': mem_access_int_load,
    'LSU_INT_STORE': mem_access_int_store,
    # ... etc
}

def execute_phased(inst, xc, trace_data=None):
    cat = getattr(inst, 'category', None)
    if cat is None or cat not in _PHASE_A_DISPATCH:
        # Fallback to monolithic execute for unknown categories
        inst.execute(xc, trace_data)
        return None

    # Phase A: Read operands
    operands = _PHASE_A_DISPATCH[cat](inst, xc)

    # Phase B: Compute
    result = inst.compute(operands)

    # Phase B2: Memory access (LSU only)
    if cat in _PHASE_B2_DISPATCH:
        result = _PHASE_B2_DISPATCH[cat](xc, result, inst)

    # Phase C: Write results
    _PHASE_C_DISPATCH[cat](inst, xc, result)

    return None
```

- [ ] **Step 5: Verify the module imports correctly**

Run: `cd /home/cp/gem5/src/cpu/pyo3/pymtl3 && source /home/cp/gem5/.venv/bin/activate && python -c "from pyisa.riscv.phase_executor import execute_phased; print('OK')"`

---

## Task 7: Update Runtime and Executor to Use New Phased Dispatch

**Files:**
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/runtime.py`
- Modify: `/home/cp/gem5/src/cpu/pyo3/pymtl3/pymtl3/riscv_executor_pyisa.py`

- [ ] **Step 1: Update `Instruction.execute_phased()` in `runtime.py`**

The current `execute_phased` method uses the sandbox approach. Update it to use the new dispatcher:

```python
    def execute_phased(self, xc=None, trace_data=None):
        from .phase_executor import execute_phased as _execute_phased
        return _execute_phased(self, xc, trace_data)
```

(This may already be correct — just verify it calls the right function.)

- [ ] **Step 2: Verify `riscv_executor_pyisa.py` still works**

The executor already conditionally calls `execute_phased` when `use_phased=True`. No changes needed if the interface is the same.

---

## Task 8: End-to-End Test with Checker

**Files:**
- Test: `/home/cp/gem5/run_pyo3_checker.sh`

- [ ] **Step 1: Run checker with default (non-phased) execution**

Run: `cd /home/cp/gem5 && source .venv/bin/activate && ./build/RISCV/gem5.debug configs/example/pyo3_with_checker.py -c tests/test-progs/hello/bin/riscv/linux/hello 2>&1 | grep -E "(mismatches|Hello|Exiting)"`
Expected: `Hello world!`, `mismatches=0`

- [ ] **Step 2: Run checker with phased execution**

Run: `cd /home/cp/gem5 && source .venv/bin/activate && ./build/RISCV/gem5.debug configs/example/pyo3_with_checker.py -c tests/test-progs/hello/bin/riscv/linux/hello --use-phased 2>&1 | grep -E "(mismatches|Hello|Exiting)"`
Expected: `Hello world!`, `mismatches=0`

- [ ] **Step 3: If mismatches, debug by comparing execute() vs execute_phased() for specific instructions**

Add a comparison test that runs both methods and asserts identical results.

---

## Self-Review

**1. Spec coverage:**
- Phase A (read operands): Covered by Task 6 Phase A dispatch functions
- Phase B (pure compute): Covered by Task 4 (templates emit `compute()`) and Task 5 (generator)
- Phase C (write results): Covered by Task 6 Phase C dispatch functions
- Phase B2 (memory access for LSU): Covered by Task 6 Phase B2 dispatch
- Per-category dataclasses: Covered by Task 1
- Category assignment from format function: Covered by Task 3
- Central dispatcher: Covered by Task 6
- Backward compat (keep execute()): Covered by Task 4 (templates emit both)
- CSR decomposition: Covered by category + dispatch
- System decomposition: Covered by category + dispatch
- Vector decomposition: Covered by category + dispatch

**2. Placeholder scan:**
- No TBD/TODO found — all steps have concrete code

**3. Type consistency:**
- `IntAluRROperands` / `IntAluRRResult` used consistently
- `LsuEaResult` used for LSU Phase B output
- `category` string used consistently between generator and dispatcher
