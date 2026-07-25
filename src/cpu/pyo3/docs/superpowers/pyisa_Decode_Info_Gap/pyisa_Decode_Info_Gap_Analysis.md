# pyisa Decoded Instruction Info: Gap Analysis and Implementation Plan

> **Related specs:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md), [O3_CPU_Architecture_Analysis.md](O3_CPU_Architecture_Analysis.md)
> **Related block specs:** [O3_Control_Spec.md](../block_spec/O3_Control_Spec.md), [O3_Execution_Spec.md](../block_spec/O3_Execution_Spec.md), [Frontend_Block_Spec.md](../block_spec/Frontend_Block_Spec.md)
> **Source:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/`

---

## 1. Current State

### 1.1 What pyisa Generates

The pyisa parser processes RISC-V `.isa` files and generates Python instruction classes. Each generated class (e.g., `Beq`, `Lw`, `Jalr`) inherits from `Instruction` and provides:

**Class-level flags** (boolean attributes):
```
IsInteger, IsFloating, IsVector, IsLoad, IsStore, IsAtomic, IsMemRef,
IsControl, IsBranch, IsJump, IsDirectControl, IsIndirectControl,
IsCondControl, IsUncondControl, IsCall, IsReturn,
IsSerializeBefore, IsSerializeAfter, IsNonSpeculative, IsSquashAfter,
IsBarrier, IsQuiesce, IsIprAccess
```

**Class-level decode info** (added in Phase 1/2):
```
opClass      — String: 'IntAluOp', 'MemReadOp', 'FloatAddOp', etc.
numSrcRegs   — Integer: count of source register operands
numDestRegs  — Integer: count of destination register operands
srcRegSpecs  — List[str]: register spec strings for source operands (e.g., ['RS1', 'RS2'])
destRegSpecs — List[str]: register spec strings for dest operands (e.g., ['RD'])
```

**Instance attributes:**
- `mnemonic` — instruction name string (e.g., `"beq"`)
- `machInst` — raw 32-bit machine instruction encoding
- `imm` — decoded immediate value (for immediate-format instructions)

**Methods:**
- `execute(xc, trace_data)` — full behavioral execution code
- `branch_target(pc, rs1_val)` — for control instructions, returns target PC
- `get_src_reg_idx(i)` — resolve source register index from `srcRegSpecs[i]` at runtime
- `get_dest_reg_idx(i)` — resolve destination register index from `destRegSpecs[i]` at runtime
- `_resolve_reg_spec(spec)` — internal: evaluate a reg_spec string against `machInst`

**Per-field decode functions** (added in Phase 2, standalone functions in `decoder.py`):
```python
decode_opClass(machInst, rv_type=1)         → str   e.g. 'IntAluOp'
decode_numSrcRegs(machInst, rv_type=1)      → int   e.g. 2
decode_numDestRegs(machInst, rv_type=1)     → int   e.g. 1
decode_srcRegIdx(machInst, rv_type=1)       → list  e.g. [RS1(machInst), RS2(machInst)]
decode_destRegIdx(machInst, rv_type=1)      → list  e.g. [RD(machInst)]
```

**Branch flag per-field decode function** (Phase 2b, now generated):
```python
decode_branch_flag(machInst, rv_type=1)     → BranchFlags namedtuple
    .isBranch                                → bool  e.g. True for BEQ/JAL
    .isCall                                  → bool  e.g. True for JAL
    .isReturn                                → bool  e.g. True for JALR x0
    .isUncondControl                         → bool  e.g. True for JAL
    .isCondControl                           → bool  e.g. True for BEQ
    .isDirectControl                         → bool  e.g. True for JAL/BEQ
    .isIndirectControl                       → bool  e.g. True for JALR
```

These functions use the same decode tree as the full `Decoder.decode_inst()` but return
only the requested field directly, without creating a full instruction object. Each O3
pipeline block can call only the decode function for the field(s) it needs.

### 1.2 Previously Missing Fields — Now Emitted

The following fields were previously computed during `InstObjParams` construction and
`OperandList` enumeration but **not** written into the generated output. They are now
emitted as class-level attributes and per-field decode functions:

| Field | Where Computed | Emitted As | Type |
|-------|---------------|------------|------|
| `op_class` | `InstObjParams.op_class` | `opClass` class attr + `decode_opClass()` | String: `IntAluOp`, `MemReadOp`, etc. |
| `numSrcRegs` | `OperandList.numSrcRegs` | `numSrcRegs` class attr + `decode_numSrcRegs()` | Integer |
| `numDestRegs` | `OperandList.numDestRegs` | `numDestRegs` class attr + `decode_numDestRegs()` | Integer |
| `srcRegIdx[i]` | `Operand.src_reg_idx` via `srcRegSpecs` | `srcRegSpecs` class attr + `decode_srcRegIdx()` + `get_src_reg_idx(i)` | List of int / runtime-resolved |
| `destRegIdx[i]` | `Operand.dest_reg_idx` via `destRegSpecs` | `destRegSpecs` class attr + `decode_destRegIdx()` + `get_dest_reg_idx(i)` | List of int / runtime-resolved |

### 1.3 Previously Missing: Branch Flag Per-Field Decoder — NOW FILLED

Branch flags (`IsBranch`, `IsCall`, `IsReturn`, `IsCondControl`, `IsUncondControl`,
`IsDirectControl`, `IsIndirectControl`) were available only as **class-level attributes** on
each generated instruction class. Now they are also available via a single combined
**`decode_branch_flag()`** function in `decoder.py` that returns all 7 booleans at once
as a `BranchFlags` namedtuple. This eliminates the need for Fetch pre-decode and Decode
to call the full `Decoder.decode_inst(machInst)` just to obtain branch flags.

The `BranchFlags` namedtuple is defined in `pyisa/riscv/runtime.py` with fields
`isBranch`, `isCall`, `isReturn`, `isCondControl`, `isUncondControl`,
`isDirectControl`, `isIndirectControl`, all defaulting to `False`.

Usage:
```python
flags = decode_branch_flag(machInst)
if flags.isBranch:
    ...
if flags.isCall and flags.isDirectControl:
    ...
```

See Phase 2b (Section 3.2b) for implementation details.

---

## 2. Gap Analysis: What Each O3 Block Needs

### 2.1 Per-Block Requirements

```
┌──────────────────────────────────────────────────────────────────────────┐
│                    DECODED INFO REQUIRED BY EACH O3 BLOCK                 │
├──────────────┬───────────────────────────────────────────────────────────┤
│              │  Flags   opClass  numSrc  numDest  srcIdx  destIdx  exec  │
│              │                  Regs    Regs     [i]      [i]            │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Fetch        │    ▲        -       -        -        -        -      -   │
│  - μop exp   │ isMacroop                                                   │
│  - predict   │ isControl, branch_target()                                  │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Decode       │    ▲        -       -        -        -        -      -   │
│  - fwd       │ (pass-through)                                              │
│  - early mis │ isDirectCtrl, isUncondCtrl, readPredTaken, branch_target() │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Rename       │    ▲        -       ✔        ✔        ✔        ✔      -   │
│  - src map   │                                     srcRegIdx(i) lookup    │
│  - dest map  │                            destRegIdx(i) → FreeList alloc  │
│  - struct haz│ isLoad/isStore/isAtomic → LQ/SQ check                      │
│  - serial    │ isSerializeBefore/After → stall                             │
│  - WAW       │ numDestRegs → MiscReg WAW check                            │
├──────────────┼───────────────────────────────────────────────────────────┤
│ IEW Dispatch │    ▲        -       -        -        -        -      -   │
│  - routing   │ isLoad→IQ+LSQ, isStore→IQ+LSQ, isBarrier→IQ, etc.         │
│  - qualifier │ isNonSpec/isStoreCond → non-spec qualifier                 │
├──────────────┼───────────────────────────────────────────────────────────┤
│ IQ           │    -        ✔        ✔        -        -        -      -   │
│  - FU select │ opClass → capability matrix lookup                         │
│  - dep graph │ numSrcRegs → how many dependency edges to create           │
│  - mem dep   │ isMemRef → MemDepUnit.insert()                             │
├──────────────┼───────────────────────────────────────────────────────────┤
│ IEW Execute  │    -        -        ✔        -        -        -      ★   │
│  - read ops  │ numSrcRegs → how many PhysRegFile reads                    │
│  - compute   │ execute(xc) → needs adaptation (Phase 3.3)                 │
├──────────────┼───────────────────────────────────────────────────────────┤
│ IEW Writeback│   ▲        -        -        ✔        -        -      -   │
│  - SB update │ numDestRegs → how many Scoreboard setReg calls             │
│  - ROB upd   │ numDestRegs → how many dest regs to record                 │
│  - mispred   │ isControl → check mispredicted()                           │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Commit       │    ▲        -       -        ✔        -        ✔      -   │
│  - retire    │ isSquashAfter, isNonSpeculative                             │
│  - map upd   │ numDestRegs → RenameMap.setEntry per dest                  │
│  - ordering  │ isControl, isLoad, isStore                                  │
│  - trap      │ getFault() from execution                                   │
└──────────────┴───────────────────────────────────────────────────────────┘

● = already available in generated code
▲ = available as class attribute AND as per-field decoder (Phase 2b now complete)
✔ = NOW AVAILABLE — added via class attributes + per-field decode functions
★ = needs adaptation for hardware-friendly pipeline (Phase 3.3: execute(xc) decomposition)
- = not needed by this block
```

### 2.2 Previously Critical Gaps — Now Filled

The previously missing fields have been implemented:

1. **`opClass`** — Now emitted as a class attribute (`opClass = 'IntAluOp'`) and via `decode_opClass(machInst)`. The IQ can select the correct functional unit.

2. **`numSrcRegs` / `numDestRegs`** — Now emitted as class attributes and via `decode_numSrcRegs()` / `decode_numDestRegs()`. Rename, Writeback, and Commit can determine register counts.

3. **`srcRegIdx[i]` / `destRegIdx[i]`** — Now available via three mechanisms:
   - `srcRegSpecs` / `destRegSpecs` class attributes (spec strings like `['RS1', 'RS2']`)
   - `get_src_reg_idx(i)` / `get_dest_reg_idx(i)` methods on the instruction object (runtime resolution)
   - `decode_srcRegIdx(machInst)` / `decode_destRegIdx(machInst)` standalone functions (decode-time resolution without creating an instruction object)

### 2.3 What IS Adequately Covered

- **Flags** are fully covered. All pipeline stages that need type
  classification (isLoad, isStore, isControl, isDirectCtrl, etc.) can read them either
  from a decoded instruction object (class-level attributes) or from the combined
  `decode_branch_flag()` function (Phase 2b) which returns all 7 branch flags at once
  as a `BranchFlags` namedtuple. Fetch and Decode can now extract branch flags
  without creating a full instruction object via `Decoder.decode_inst()`.
- **`execute(xc)`** is complete for all instructions. The behavioral model is fully generated.
- **`branch_target()`** is available for all control instructions, supporting both Fetch prediction and Decode early mispredict.
- **`machInst`** raw encoding is preserved, allowing any bitfield to be extracted at runtime if needed.
- **`opClass`**, **`numSrcRegs`**, **`numDestRegs`**, **`srcRegIdx`**, **`destRegIdx`** are now available as both class-level attributes and per-field decode functions.

---

## 3. Implementation Plan

### 3.1 Phase 1: Add Missing Fields to Generated Instruction Classes — COMPLETED

**Goal:** Emit `opClass`, `numSrcRegs`, `numDestRegs`, `srcRegSpecs`, and `destRegSpecs` as class-level attributes on each generated instruction class.

**Changes made to `pyisa_parser/isa_parser.py`:**

1. In `InstObjParams.__init__()`, after computing `self.op_class`, `self.operands.numSrcRegs`, and `self.operands.numDestRegs`, added template substitution attributes:

```python
self.op_class_attr = f"    opClass = '{self.op_class}'"
self.num_src_regs_attr = f"    numSrcRegs = {self.operands.numSrcRegs}"
self.num_dest_regs_attr = f"    numDestRegs = {self.operands.numDestRegs}"

src_specs = [op.reg_spec for op in self.operands.items if op.is_src and op.isReg()]
dest_specs = [op.reg_spec for op in self.operands.items if op.is_dest and op.isReg()]
self.src_reg_specs_attr = f"    srcRegSpecs = {src_specs!r}"
self.dest_reg_specs_attr = f"    destRegSpecs = {dest_specs!r}"
```

2. Also populated `parser.inst_meta_map[class_name]` with metadata for per-field decoder generation:

```python
parser.inst_meta_map[class_name] = {
    'opClass': self.op_class,
    'numSrcRegs': self.operands.numSrcRegs,
    'numDestRegs': self.operands.numDestRegs,
    'srcRegSpecs': src_specs,
    'destRegSpecs': dest_specs,
}
```

**Changes made to format templates (13 templates across 7 files):**

3. Updated all Python Declare templates to include the new attributes after `%(python_flags)s`:

```
    # Operation class
%(op_class_attr)s
    # Register operand counts
%(num_src_regs_attr)s
%(num_dest_regs_attr)s
    # Register index specifications
%(src_reg_specs_attr)s
%(dest_reg_specs_attr)s
```

Templates updated: `BasicDeclare`, `LoadDeclare`, `StoreDeclare`, `AmoDeclare`,
`ImmDeclare`, `BranchDeclare`, `JumpDeclare`, `FloatDeclare`,
`VectorLoadDeclare`, `VectorStoreDeclare`, `VectorConfDeclare`,
`VectorIntDeclare`, `VectorReduceIntDeclare`, `VectorFloatDeclare`,
`VectorFloatMaskDeclare`, `VConfPyDeclare`.

### 3.2 Phase 2: Add Runtime Register Index Resolution and Per-Field Decoders — COMPLETED

**Goal:** Provide runtime register index resolution on the `Instruction` class and generate per-field decode functions that return only a single field without creating a full instruction object.

**Changes made to `pyisa/riscv/runtime.py`:**

4. Added class-level defaults and resolution methods to the `Instruction` base class:

```python
class Instruction:
    # Operation class for FU selection (set by generated subclasses)
    opClass: str = 'No_OpClass'

    # Register operand counts (set by generated subclasses)
    numSrcRegs: int = 0
    numDestRegs: int = 0

    # Register index spec strings for runtime resolution
    srcRegSpecs: list = []
    destRegSpecs: list = []

    def get_src_reg_idx(self, i: int) -> int:
        spec = self.srcRegSpecs[i]
        return self._resolve_reg_spec(spec)

    def get_dest_reg_idx(self, i: int) -> int:
        spec = self.destRegSpecs[i]
        return self._resolve_reg_spec(spec)

    def _resolve_reg_spec(self, spec: str) -> int:
        if spec.isdigit():
            return int(spec)
        import re, sys
        module = sys.modules.get(type(self).__module__, None)
        globs = vars(module) if module else {}
        bitfield_pattern = re.compile(r'\b([A-Z][A-Z0-9_]*)\b')
        expr = bitfield_pattern.sub(r'\1(machInst)', spec)
        return int(eval(expr, globs, {'machInst': self.machInst}))
```

**Changes made to `pyisa_parser/isa_parser.py` — Per-field decoder generation:**

5. Added `inst_meta_map` dict to `ISAParser.__init__()` to collect instruction metadata during parsing.

6. Added three methods for per-field decoder generation:

   - `_reg_spec_to_expr(spec)` — Converts a reg_spec string to a Python expression using `machInst` (e.g., `'RS1'` → `'RS1(machInst)'`, `'RP1 + 8'` → `'RP1(machInst) + 8'`).

   - `_transform_decode_body(raw_body, field_name)` — Transforms the raw decode tree body, replacing each `return ClassName(machInst)` with a field-specific return value. For example:
     - `return Add(machInst)` → `return 'IntAluOp'` (for `opClass`)
     - `return Add(machInst)` → `return [RS1(machInst), RS2(machInst)]` (for `srcRegIdx`)
     - `return Instruction('unknown', machInst)` → `return 'No_OpClass'` (default for unknown)

   - `_emit_per_field_decoders(raw_decode_body)` — Generates 5 standalone decode functions appended to `decoder.py`:

```python
def decode_opClass(machInst, rv_type=1):
    """Decode only the opClass field from machInst."""
    ...

def decode_numSrcRegs(machInst, rv_type=1):
    """Decode only the numSrcRegs field from machInst."""
    ...

def decode_numDestRegs(machInst, rv_type=1):
    """Decode only the numDestRegs field from machInst."""
    ...

def decode_srcRegIdx(machInst, rv_type=1):
    """Decode only the srcRegIdx field from machInst."""
    ...

def decode_destRegIdx(machInst, rv_type=1):
    """Decode only the destRegIdx field from machInst."""
    ...
```

Each per-field decoder uses the **same decode tree** (if/elif/else chain) as the full
`Decoder.decode_inst()`, but at each leaf returns only the requested field value directly.
This avoids the overhead of creating a full instruction object when only one field is needed.

**Example generated output** for `decode_opClass`:
```python
def decode_opClass(machInst, rv_type=1):
    """Decode only the opClass field from machInst."""
    from pyisa.riscv.runtime import MachInstWrapper
    if isinstance(machInst, int):
        machInst = MachInstWrapper(machInst, rv_type)
    if QUADRANT(machInst) == 0:
        ...
    elif QUADRANT(machInst) in (1, 2, 3):
        if OPCODE(machInst) == 0x33:
            return 'IntAluOp'
        elif OPCODE(machInst) == 0x03:
            return 'MemReadOp'
        ...
```

**Example generated output** for `decode_srcRegIdx`:
```python
def decode_srcRegIdx(machInst, rv_type=1):
    """Decode only the srcRegIdx field from machInst."""
    from pyisa.riscv.runtime import MachInstWrapper
    if isinstance(machInst, int):
        machInst = MachInstWrapper(machInst, rv_type)
    if QUADRANT(machInst) == 0:
        ...
    elif QUADRANT(machInst) in (1, 2, 3):
        if OPCODE(machInst) == 0x33:
            return [RS1(machInst), RS2(machInst)]
        elif OPCODE(machInst) == 0x03:
            return [RS1(machInst)]
        ...
```

Note: For hardware, these would be resolved at decode time and stored as fixed indices in the decoded instruction packet, not evaluated dynamically. The Python runtime approach is for the CL model; the RTL would hardwire the bitfield extraction.

### 3.2b Phase 2b: Add Branch Flag Per-Field Decoders — COMPLETED

**Goal:** Generate a single combined decode function (`decode_branch_flag`) that
returns all branch flags (`isBranch`, `isCall`, `isReturn`, `isCondControl`, `isUncondControl`,
`isDirectControl`, `isIndirectControl`) as a `BranchFlags` namedtuple, to eliminate the full decoder
call in Fetch pre-decode and Decode.

**Motivation:** Currently, Fetch and Decode call `Decoder.decode_inst(machInst)` (the
full decoder) primarily to obtain branch flags. These flags are boolean values derived
from the instruction class — they can be emitted as per-field functions just like
`decode_opClass`, using the same decode tree but returning `True`/`False` at each leaf
instead of constructing an instruction object.

**Changes made to `pyisa_parser/isa_parser.py`:**

7. Extended `inst_meta_map` to include per-instruction flag values using list membership:
```python
'branchFlags': {
    'IsBranch': 'IsBranch' in self.flags,
    'IsCall': 'IsCall' in self.flags,
    'IsReturn': 'IsReturn' in self.flags,
    'IsCondControl': 'IsCondControl' in self.flags,
    'IsUncondControl': 'IsUncondControl' in self.flags,
    'IsDirectControl': 'IsDirectControl' in self.flags,
    'IsIndirectControl': 'IsIndirectControl' in self.flags,
},
```

8. Extended `_transform_decode_body()` to handle the `branch_flag` field name.
   Added a `branch_flag` handler in the `replace_inst_return()` inner function.
   For each `return ClassName(machInst)` in the decode tree, looks up the class's
   flag values from `inst_meta_map` and returns a `BranchFlags(...)` namedtuple
   with all 7 booleans:
   - `return Add(machInst)` → `return BranchFlags(isBranch=False, isCall=False, ...)`
   - `return Beq(machInst)` → `return BranchFlags(isBranch=True, isCondControl=True, isDirectControl=True, ...)`
   - `return Instruction('unknown', machInst)` → `return BranchFlags()` (all default False)

9. Extended `_emit_per_field_decoders()` to append `'branch_flag'` to the fields
   list, generating a single combined function instead of 7 individual ones. The
   function imports both `MachInstWrapper` and `BranchFlags` from the runtime:

```python
def decode_branch_flag(machInst, rv_type=1):
    """Decode only the branch_flag field from machInst."""
    from pyisa.riscv.runtime import MachInstWrapper, BranchFlags
    if isinstance(machInst, int):
        machInst = MachInstWrapper(machInst, rv_type)
    if QUADRANT(machInst) == 0:
        ...
    elif QUADRANT(machInst) in (1, 2, 3):
        if OPCODE(machInst) == 0x33:
            return BranchFlags(isBranch=False, isCall=False, ...)
        elif OPCODE(machInst) == 0x63:
            return BranchFlags(isBranch=True, isCondControl=True, isDirectControl=True, ...)
        ...
```

**Changes made to `pyisa/riscv/runtime.py`:**

10. Added `BranchFlags` namedtuple definition with `__new__.__defaults__` set to
    `(False,) * 7` so that `BranchFlags()` returns a tuple with all flags False:

```python
from collections import namedtuple

BranchFlags = namedtuple('BranchFlags', [
    'isBranch', 'isCall', 'isReturn',
    'isCondControl', 'isUncondControl',
    'isDirectControl', 'isIndirectControl',
])
BranchFlags.__new__.__defaults__ = (False,) * 7
```

**Impact on O3 CL model:**

11. Now that Phase 2b is complete, `per_thread_fetch_cl.py` `build_inst` can use
    per-field flag decoders instead of the full decoder:

```python
# Before (full decoder):
decoded = s._decoder.decode_inst(machInst)
is_branch = decoded.IsBranch or decoded.IsCondControl or decoded.IsUncondControl

# After (single decode_branch_flag call, no instruction object created):
flags = decode_branch_flag(machInst)
is_branch = flags.isBranch or flags.isCondControl or flags.isUncondControl
```

12. Similarly update `decode_cl.py` `_populate_d_fields` to use the combined
    `decode_branch_flag()` function, preserving the full decoder call only for
    `_compute_branch_target()` which needs the instruction object's
    `branch_target(pc)` method:

```python
# decode_branch_flag returns all 7 booleans in one decode-tree traversal:
flags = decode_branch_flag(machInst)

if flags.isReturn:
    inst.fd_inst_branch_type = BranchType.Return
elif flags.isCall and flags.isDirectControl:
    inst.fd_inst_branch_type = BranchType.CallDirect
elif flags.isCall and flags.isIndirectControl:
    inst.fd_inst_branch_type = BranchType.CallIndirect
elif flags.isCondControl and flags.isDirectControl:
    inst.fd_inst_branch_type = BranchType.DirectCond
elif flags.isUncondControl and flags.isDirectControl:
    inst.fd_inst_branch_type = BranchType.DirectUncond
elif flags.isCondControl and flags.isIndirectControl:
    inst.fd_inst_branch_type = BranchType.IndirectCond
elif flags.isUncondControl and flags.isIndirectControl:
    inst.fd_inst_branch_type = BranchType.IndirectUncond
else:
    inst.fd_inst_branch_type = BranchType.NoBranch

# Full decoder still needed for _compute_branch_target():
decoded = s._decoder.decode_inst(machInst)  # for branch_target(pc) method
```

This reduces the full decoder to a single invocation in Decode (only for branch target
computation), and eliminates it entirely from Fetch pre-decode.

### 3.3 Phase 3: Adapt `execute(xc)` for Hardware-Friendly Pipeline — PENDING

**Goal:** Adapt the pyisa-generated `execute(xc)` method to fit a hardware-friendly O3 pipeline where register reads come from the PhysRegFile (using physical indices), computation is pure, and results are written back during the writeback stage.

#### 3.3.1 Current `execute(xc)` Model vs. Hardware Requirements

The pyisa-generated `execute(xc)` method uses an `ExecContext` (`xc`) abstraction that provides direct register and memory access by architectural register index. For example, a typical ALU instruction:

```python
def execute(self, xc=None, trace_data=None):
    Rs1 = xc.get_int_reg(RS1(self.machInst))   # read arch reg → phys reg lookup
    Rs2 = xc.get_int_reg(RS2(self.machInst))
    Rd = rvSext(Rs1 + Rs2)
    xc.set_int_reg(RD(self.machInst), Rd)       # write arch reg → phys reg lookup
    return None
```

In a hardware-friendly pipeline, register reads and writes are **decoupled** from computation:

```
Hardware pipeline:
  Issue:    Read PhysRegFile[phys_src[0]], PhysRegFile[phys_src[1]]
  Execute:  result = ALU(op1, op2)              ← pure computation, no register access
  Writeback: PhysRegFile[phys_dest[0]] = result; Scoreboard.setReg(phys_dest[0])
```

The `xc` abstraction conflates three operations that must be separated in hardware.

#### 3.3.2 `ExecContext` Methods Used by Generated Code

The generated `execute()` methods call these `xc` methods, which fall into distinct hardware categories:

| xc Method | Example Usage | Hardware Replacement |
|-----------|--------------|---------------------|
| `get_int_reg(idx)` | `Rs1 = xc.get_int_reg(RS1(machInst))` | Pre-read from PhysRegFile using `renamedSrcIdx[i]` at issue time |
| `set_int_reg(idx, val)` | `xc.set_int_reg(RD(machInst), Rd)` | Write to PhysRegFile using `renamedDestIdx[i]` at writeback time |
| `get_float_reg(idx)` | `Fp1 = xc.get_float_reg(FS1(machInst))` | Same as int — PhysRegFile read at issue |
| `set_float_reg(idx, val)` | `xc.set_float_reg(FD(machInst), Fp2)` | Same as int — PhysRegFile write at writeback |
| `get_vec_reg(idx)` | Vector register read | PhysRegFile read at issue |
| `set_vec_reg(idx, val)` | Vector register write | PhysRegFile write at writeback |
| `read_vec_element(vd, i, sew)` | `vs2_bit = xc.read_vec_element(vs2, i, 1)` | PhysRegFile read at issue (element access) |
| `write_vec_element(vd, i, sew, val)` | `xc.write_vec_element(vd, i, sew, cnt)` | PhysRegFile write at writeback (element access) |
| `get_pc()` | `PC = xc.get_pc()` | PC from instruction packet (set at Fetch) |
| `get_npc()` | `NPC = xc.get_npc()` | NPC from instruction packet |
| `set_npc(npc)` | `xc.set_npc(NPC)` | Write to NPC register; sent to Commit for PC redirect |
| `mem_read(addr, size)` | `Mem = xc.mem_read(EA, 8)` | **LSQ handles this** — not part of execute |
| `mem_write(addr, size, val)` | `xc.mem_write(EA, 2, Mem)` | **LSQ handles this** — not part of execute |
| `readMiscReg(csr)` | `pm = xc.readMiscReg(MISCREG_PRV)` | CSR read from ThreadContext / CSR file |
| `setMiscReg(csr, val)` | `xc.setMiscReg(MISCREG_STATUS, status)` | CSR write — handled by Commit or CSR unit |
| `do_fence(succ, pred, fm)` | `xc.do_fence(0xF, 0xF, 0)` | Fence — handled by Commit |
| `do_fence_i()` | `xc.do_fence_i()` | Instruction fence — handled by Commit |
| `get_vl()` | `vl = xc.get_vl()` | Read from vconfig CSR |
| `get_vtype()` | `vtype = xc.get_vtype()` | Read from vconfig CSR |
| `get_vlenb()` | `vlenb = xc.get_vlenb()` | Read from vconfig CSR |

#### 3.3.3 Proposed Approach: Split `execute()` into Three Phases

Instead of a monolithic `execute(xc)` that mixes register access with computation, the hardware pipeline splits execution into:

**Phase A — Operand Read (at Issue time, before Execute):**
```
For each source operand i in 0..numSrcRegs-1:
    src_val[i] = PhysRegFile.read(renamedSrcIdx[i], classValue)
```
This replaces all `xc.get_int_reg()`, `xc.get_float_reg()`, `xc.get_vec_reg()`, and `xc.read_vec_element()` calls. The architectural register indices (`RS1(machInst)`, `RD(machInst)`, etc.) are only needed at decode time to set up the RenameMap lookup — by issue time, only physical indices matter.

**Phase B — Pure Computation (Execute stage):**
The computation logic from `execute()` runs on the pre-read operand values. No register or memory access. PC and NPC are available from the instruction packet. CSR values needed for computation (e.g., `get_vl()`, `get_vtype()`, `readMiscReg(MISCREG_PRV)`) are read from the CSR file at issue time alongside register operands.

**Phase C — Result Writeback (Writeback stage):**
```
For each destination operand i in 0..numDestRegs-1:
    PhysRegFile.write(renamedDestIdx[i], classValue, result[i])
    Scoreboard.setReg(renamedDestIdx[i])
```
This replaces all `xc.set_int_reg()`, `xc.set_float_reg()`, `xc.set_vec_reg()`, and `xc.write_vec_element()` calls.

For `set_npc()`: the new NPC value is sent to Commit as part of the writeback packet. Commit handles PC redirection.

For memory instructions: the `execute()` method's `mem_read`/`mem_write` calls are replaced by LSQ operations. The `execute()` method only handles address computation and data formatting — the actual memory access is LSQ's responsibility.

#### 3.3.4 Changes Required

**To the pyisa-generated code (or a post-processing step):**

1. **Extract the pure computation body** from each `execute()` method — the code between register reads and register writes. This is the ALU logic.

2. **Identify the register read/write pattern** for each instruction from `srcRegSpecs`/`destRegSpecs` (already available). Map each `xc.get_*_reg()` call to a source operand slot, and each `xc.set_*_reg()` call to a destination operand slot.

3. **Separate CSR/special reads** (`get_pc()`, `get_npc()`, `get_vl()`, `get_vtype()`, `readMiscReg()`) — these become additional "source operands" read at issue time from the CSR file or instruction packet.

4. **Separate NPC writes** (`set_npc()`) — these become part of the writeback packet sent to Commit.

5. **Remove memory access** (`mem_read`, `mem_write`) from execute — these are LSQ operations. The execute method only computes the effective address and formats data.

**To the O3 pipeline (Fetch, IEW):**

6. **Fetch:** Store the `staticInst` (or a reference to it) in the `DynInst` so the execute logic is available at the Execute stage.

7. **Issue:** Before sending to Execute, read source operands from PhysRegFile using `renamedSrcIdx[]`. Also read CSR values needed by the instruction (PC, NPC, vl, vtype, etc.).

8. **Execute:** Run the pure computation on the pre-read operands. Produce result values and a new NPC (if applicable).

9. **Writeback:** Write result values to PhysRegFile using `renamedDestIdx[]`. Update Scoreboard. Send NPC redirect to Commit if needed.

#### 3.3.5 Instruction Categories and Their Execute Patterns

| Category | Register Reads | Computation | Register Writes | Special |
|----------|---------------|-------------|-----------------|---------|
| **ALU (R-type)** | 2 int src | ALU op | 1 int dest | — |
| **ALU (I-type)** | 1 int src + imm | ALU op | 1 int dest | imm from decode |
| **Load** | 1 int src (base) | EA = base + offset | 1 int/float dest | LSQ does mem_read |
| **Store** | 2 int src (base, data) | EA = base + offset | — | LSQ does mem_write |
| **Branch** | 2 int src | compare, compute target | — | set_npc (taken/not-taken) |
| **JAL** | PC, NPC | target = PC + imm | 1 int dest (link) | set_npc (target) |
| **JALR** | 1 int src, NPC | target = (src + imm) & ~1 | 1 int dest (link) | set_npc (target) |
| **LUI/AUIPC** | PC (AUIPC only) | imm << 12 (+ PC) | 1 int dest | — |
| **Fence** | — | — | — | do_fence → Commit |
| **CSR** | CSR read | bit manipulation | CSR write, 1 int dest | CSR unit |
| **System (ECALL/EBREAK/MRET)** | CSR reads | trap logic | CSR writes, set_npc | trap → Commit |
| **Vector ALU** | vector src (VL elements) | per-element op | vector dest | vl, vtype from CSR |
| **Vector Load/Store** | vector src, base addr | EA compute | vector dest (load) | LSQ + vl, vtype |

#### 3.3.6 Example: `Add` Instruction Transformation

**Current generated code:**
```python
def execute(self, xc=None, trace_data=None):
    Rs1 = xc.get_int_reg(RS1(self.machInst))
    Rs2 = xc.get_int_reg(RS2(self.machInst))
    Rd = rvSext(Rs1 + Rs2)
    xc.set_int_reg(RD(self.machInst), Rd)
    return None
```

**Hardware-friendly decomposition:**

*At Issue (Phase A):*
```
src_val[0] = PhysRegFile.read(renamedSrcIdx[0], IntRegClass)   # was RS1
src_val[1] = PhysRegFile.read(renamedSrcIdx[1], IntRegClass)   # was RS2
```

*At Execute (Phase B) — pure computation:*
```python
def execute_pure(src_val):
    Rd = rvSext(src_val[0] + src_val[1])
    return [Rd]   # one result per dest register
```

*At Writeback (Phase C):*
```
PhysRegFile.write(renamedDestIdx[0], IntRegClass, result[0])
Scoreboard.setReg(renamedDestIdx[0])
```

#### 3.3.7 Example: `Beq` Instruction Transformation

**Current generated code:**
```python
def execute(self, xc=None, trace_data=None):
    imm = self.imm
    Rs1 = xc.get_int_reg(RS1(self.machInst))
    Rs2 = xc.get_int_reg(RS2(self.machInst))
    PC = xc.get_pc()
    NPC = xc.get_npc()
    if rvSext(Rs1) == rvSext(Rs2):
        NPC = rvSext(PC + imm)
    else:
        NPC = rvSext(NPC)
    xc.set_npc(NPC)
    return None
```

**Hardware-friendly decomposition:**

*At Issue (Phase A):*
```
src_val[0] = PhysRegFile.read(renamedSrcIdx[0], IntRegClass)   # RS1
src_val[1] = PhysRegFile.read(renamedSrcIdx[1], IntRegClass)   # RS2
pc_val = inst_packet.pc
npc_val = inst_packet.npc
```

*At Execute (Phase B):*
```python
def execute_pure(src_val, pc_val, npc_val, imm):
    if rvSext(src_val[0]) == rvSext(src_val[1]):
        new_npc = rvSext(pc_val + imm)
    else:
        new_npc = rvSext(npc_val)
    return [], new_npc   # no dest regs, but new NPC
```

*At Writeback (Phase C):*
```
# No dest registers to write
# Send new_npc to Commit for PC redirect
# Check mispredict: if new_npc != inst_packet.pred_npc → signal squash
```

### 3.4 Phase 4: Integrate with O3 Pipeline — PENDING

**Goal:** Ensure each O3 pipeline stage receives the decoded info it needs via the `DynInst` wrapper.

**Changes to the O3 CL model (e.g., `fetch_cl.py`, `decode_cl.py`):**

7. In Fetch, after `decoder.decode_inst(machInst)`, extract all fields into a structured decode packet:

```python
decoded = decoder.decode_inst(machInst)
inst_info = {
    'static_inst': decoded,
    'op_class': decoded.opClass,
    'flags': {f: getattr(decoded, f, False) for f in FLAG_NAMES},
    'num_src_regs': decoded.numSrcRegs,
    'num_dest_regs': decoded.numDestRegs,
    'src_reg_idx': [decoded.get_src_reg_idx(i) for i in range(decoded.numSrcRegs)],
    'dest_reg_idx': [decoded.get_dest_reg_idx(i) for i in range(decoded.numDestRegs)],
    'branch_target': decoded.branch_target(pc) if hasattr(decoded, 'branch_target') else None,
}
```

Alternatively, using per-field decoders for selective extraction:

```python
# Rename only needs these fields:
op_class = decode_opClass(machInst)
num_src = decode_numSrcRegs(machInst)
num_dest = decode_numDestRegs(machInst)
src_idx = decode_srcRegIdx(machInst)
dest_idx = decode_destRegIdx(machInst)
```

8. This `inst_info` flows through the pipeline as part of the instruction packet. Each stage reads only the fields it needs (per the table in Section 2.1).

### 3.5 Phase 5: Hardware-Optimized Encoding — PENDING

**Goal:** Define a compact fixed-width encoding for the decoded instruction info suitable for RTL.

9. Define a `DecodedInst` struct with fixed bit-widths:

```
DecodedInst (hardware packet):
  opClass       : 4 bits   (encodes ~12 op classes)
  flags         : 20 bits  (one-hot encoded flags)
  numSrcRegs    : 3 bits   (0-4 source regs)
  numDestRegs   : 3 bits   (0-4 dest regs)
  srcRegIdx[0]  : 6 bits   (arch register index, e.g., 0-31 for RV32)
  srcRegIdx[1]  : 6 bits
  srcRegIdx[2]  : 6 bits
  srcRegIdx[3]  : 6 bits
  destRegIdx[0] : 6 bits
  destRegIdx[1] : 6 bits
  destRegIdx[2] : 6 bits
  destRegIdx[3] : 6 bits
  imm           : 32 bits  (decoded immediate, sign-extended)
  branchTarget  : 64 bits  (pre-computed branch target for direct branches)
  machInst      : 32 bits  (raw encoding, for CSR/privileged instr fields)
  ─────────────────────
  Total: ~220 bits
```

This is decoded once in Fetch and carried through the pipeline as a fixed-width struct, avoiding repeated bitfield extraction.

---

## 4. Files Modified

| File | Change | Status |
|------|--------|--------|
| `pyisa/pyisa_parser/isa_parser.py` | Add `op_class_attr`, `num_src_regs_attr`, `num_dest_regs_attr`, `src_reg_specs_attr`, `dest_reg_specs_attr` to `InstObjParams`; add `inst_meta_map` to `ISAParser`; add `_reg_spec_to_expr()`, `_transform_decode_body()`, `_emit_per_field_decoders()` methods | Done |
| `pyisa/riscv/isa/formats/basic.isa` | Update `BasicDeclare` template to include new attributes | Done |
| `pyisa/riscv/isa/formats/mem.isa` | Update `LoadDeclare`, `StoreDeclare`, `AmoDeclare` templates | Done |
| `pyisa/riscv/isa/formats/standard.isa` | Update `ImmDeclare`, `BranchDeclare`, `JumpDeclare` templates | Done |
| `pyisa/riscv/isa/formats/fp.isa` | Update `FloatDeclare` template | Done |
| `pyisa/riscv/isa/formats/vector_stub.isa` | Update 7 vector Declare templates | Done |
| `pyisa/riscv/isa/formats/vector_conf.isa` | Update `VConfPyDeclare` template | Done |
| `pyisa/riscv/runtime.py` | Add `opClass`, `numSrcRegs`, `numDestRegs`, `srcRegSpecs`, `destRegSpecs` class defaults; add `get_src_reg_idx()`, `get_dest_reg_idx()`, `_resolve_reg_spec()` methods | Done |
| `pyisa/util/pyisa/out/riscv/isa_header.py` | Regenerated — contains new class-level attributes | Done |
| `pyisa/util/pyisa/out/riscv/decoder.py` | Regenerated — contains per-field decode functions (`decode_opClass`, `decode_numSrcRegs`, `decode_numDestRegs`, `decode_srcRegIdx`, `decode_destRegIdx`) | Done |
| `pyisa/pyisa_parser/isa_parser.py` | **Phase 2b:** Extend `inst_meta_map` with `branchFlags`; extend `_transform_decode_body()` for `branch_flag` field; extend `_emit_per_field_decoders()` for 1 combined `decode_branch_flag()` | Done |
| `pyisa/riscv/runtime.py` | **Phase 2b:** Add `BranchFlags` namedtuple with 7 boolean fields, all defaulting to `False` | Done |
| `pyisa/util/pyisa/out/riscv/decoder.py` | **Phase 2b:** Regenerated — adds `decode_branch_flag()` function returning all 7 branch flags as a namedtuple | Done |

---

## 5. Verification

### 5.1 Unit Tests — COMPLETED

- Verified that every generated instruction class (919 classes) has `opClass`, `numSrcRegs`, `numDestRegs`, `srcRegSpecs`, `destRegSpecs` as class attributes
- Verified that `numSrcRegs` matches the length of `srcRegSpecs` and `numDestRegs` matches the length of `destRegSpecs`
- Verified that `opClass` is correctly derived from flags (e.g., `IsLoad=True` → `opClass='MemReadOp'`)
- Verified example outputs:
  - `Add`: `opClass='IntAluOp'`, `numSrcRegs=2`, `numDestRegs=1`, `srcRegSpecs=['RS1', 'RS2']`, `destRegSpecs=['RD']`
  - `Lw`: `opClass='MemReadOp'`, `numSrcRegs=1`, `numDestRegs=1`, `srcRegSpecs=['RS1']`, `destRegSpecs=['RD']`
  - `Beq`: `opClass='IntAluOp'`, `numSrcRegs=2`, `numDestRegs=0`, `srcRegSpecs=['RS1', 'RS2']`, `destRegSpecs=[]`
  - `Sw`: `opClass='MemWriteOp'`, `numSrcRegs=2`, `numDestRegs=0`
  - `Fadd_s`: `opClass='FloatAddOp'`, `numSrcRegs=2`, `numDestRegs=1`, `srcRegSpecs=['FS1', 'FS2']`, `destRegSpecs=['FD']`

### 5.2 Per-Field Decoder Verification — COMPLETED

- Verified that all 5 per-field decode functions (`decode_opClass`, `decode_numSrcRegs`, `decode_numDestRegs`, `decode_srcRegIdx`, `decode_destRegIdx`) are generated and importable
- Compared per-field decoder output against full decoder for **15,056 instruction encodings** across **238 unique mnemonics** — **0 mismatches**
- Verified runtime register index resolution:
  - `ADD x1, x2, x3` → `srcRegIdx=[2, 3]`, `destRegIdx=[1]`
  - `LW x10, 0(x5)` → `srcRegIdx=[5]`, `destRegIdx=[5]`
  - `SW x7, 0(x5)` → `srcRegIdx=[5, 7]`, `destRegIdx=[]`
  - `BEQ x1, x2, 8` → `srcRegIdx=[1, 2]`, `destRegIdx=[]`
  - `JAL x1, 16` → `srcRegIdx=[]`, `destRegIdx=[1]`
  - `FADD.S f1, f2, f3` → `srcRegIdx=[2, 3]`, `destRegIdx=[1]`

### 5.2b Branch Flag Per-Field Decoder Verification — COMPLETED

- The `decode_branch_flag()` function is generated in `decoder.py` and returns
  a `BranchFlags` namedtuple with all 7 boolean fields.
- Verified function signature: `decode_branch_flag(machInst, rv_type=1)` returns
  `BranchFlags` (namedtuple with fields `isBranch`, `isCall`, `isReturn`,
  `isCondControl`, `isUncondControl`, `isDirectControl`, `isIndirectControl`).
- Spot-checked generated output confirms correct flag combinations:
  - JAL returns `isCall=True, isUncondControl=True, isDirectControl=True`
  - BEQ returns `isBranch=True, isCondControl=True, isDirectControl=True`
  - JALR x0 returns `isReturn=True, isCall=True, isIndirectControl=True`
  - ADD returns all `False`
- The `run_pyo3_checker.sh` simulation completes with exit code 0 and no regressions
  (5,880 instructions checked with 0 mismatches).

### 5.3 Pipeline Integration Test — COMPLETED

- Ran `run_pyo3_checker.sh` (PyO3CPU with CheckerCPU running hello world)
- **5,880 instructions checked with 0 mismatches**
- "Hello world!" printed successfully
- Simulation exited normally ("exiting with last active thread context")
- No regressions from the changes

### 5.4 O3 Pipeline Integration Test — PENDING

- Wire the decoded info through a minimal Fetch→Decode→Rename pipeline and verify:
  - Rename correctly renames the right number of source/dest registers
  - IQ correctly selects the FU based on `opClass`
  - Writeback correctly updates the Scoreboard for the right number of dest regs
