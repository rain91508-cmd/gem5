# Python ISA Parser Implementation Plan

## Overview
This document outlines the step-by-step implementation of a Python-based ISA parser that generates Python code from the same .isa files used by the existing C++ parser. The goal is to create a functionally identical implementation that parses the RISCV ISA files and produces Python code.

## Directory Structure
```
/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/
├── isa_parser_python/
│   ├── __init__.py
│   ├── isa_parser.py
│   ├── operand_types.py
│   ├── operand_list.py
│   └── util.py
└── generated/
    └── (generated Python files will go here)
```

## Step-by-Step Implementation

### Step 1: Set up the project structure
1.1 Create the directory structure as outlined above
1.2 Copy the existing C++ parser files as a reference:
    - Copy `/home/cp/gem5/src/arch/isa_parser/util.py` → `isa_parser_python/util.py`
    - Copy `/home/cp/gem5/src/arch/isa_parser/operand_types.py` → `isa_parser_python/operand_types.py`
    - Copy `/home/cp/gem5/src/arch/isa_parser/operand_list.py` → `isa_parser_python/operand_list.py`
    - Copy `/home/cp/gem5/src/arch/isa_parser/isa_parser.py` → `isa_parser_python/isa_parser.py`
1.3 These copies will serve as our base to modify

### Step 2: Analyze and modify `util.py`
2.1 Review the utility functions:
    - `indent()` - should be fine as-is, just need to indent Python code
    - `error()` - no changes needed
    - `Stack()` - no changes needed
    - `LineTracker()` - no changes needed
2.2 Update `protectNonSubstPercents()` if needed
2.3 No major changes expected here - this is a utility module

### Step 3: Modify `operand_types.py` to generate Python code instead of C++
3.1 Replace all C++ code generation with Python equivalents:
    - `src_reg_constructor` and `dst_reg_constructor` - change from C++ to Python
    - `RegOperand.makeConstructor()` - generate Python code
    - `RegValOperand.makeRead()` and `makeWrite()` - change from xc->... to Python API
    - `VecRegOperand`, `VecPredRegOperand`, `MatRegOperand` - all their make* methods
    - `ControlRegOperand` - update to Python
    - `MemOperand`, `PCStateOperand` - update to Python
3.2 Key changes:
    - Replace `xc->getRegOperand()` → `xc.get_reg_operand()`
    - Replace `xc->setRegOperand()` → `xc.set_reg_operand()`
    - Replace `xc->readMiscRegOperand()` → `xc.read_misc_reg_operand()`
    - Replace `xc->setMiscRegOperand()` → `xc.set_misc_reg_operand()`
    - Replace `traceData->setData()` → `trace_data.set_data()`
    - Change all C++ variable declarations to Python
    - Remove semicolons and curly braces
    - Use Python indentation instead of braces

### Step 4: Modify `operand_list.py`
4.1 Review how operands are processed
4.2 Update any C++-specific code that might be referenced
4.3 OperandList mostly just processes operands; shouldn't need major changes
4.4 Verify operand enumeration works for Python code generation

### Step 5: Modify `isa_parser.py` - Part 1 (Basic infrastructure)
5.1 Update imports to use local modules instead of arch/isa_parser
5.2 Update the `__init__` method to use output directory `/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated`
5.3 Modify `get_file()` method to use Python extensions (.py instead of .h/.cc)
5.4 Update file suffix mapping:
    - Decode method: `decode_method.py`
    - Header files: change from .h to .py
    - Source files: change from .cc to .py
5.5 Update file naming conventions

### Step 6: Modify `isa_parser.py` - Part 2 (Code generation)
6.1 Modify `GenCode.emit()` to handle Python code
6.2 Update all C++-specific code to Python in:
    - `def_bitfield` - generate Python constants instead of C #defines
    - `Template` class - adjust substitution logic
    - `Format` class - update code generation
6.3 Modify decode block generation to produce Python `if-elif` or `match-case` instead of C switch
6.4 Important: `decode QUADRANT` will become Python conditional logic

### Step 7: Modify `isa_parser.py` - Part 3 (Top-level file assembly)
7.1 Rewrite `write_top_level_files()` completely:
    - Instead of C++ `#include` and namespaces, generate Python modules
    - Generate proper Python class structures
    - Use Python imports instead of C includes
    - Create module initialization
7.2 Key files to generate:
    - `decoder.py` - Main decoder class
    - `instructions.py` - All instruction classes
    - `decode_method.py` - The decode logic
7.3 Structure for generated files:
```python
# decoder.py
from .instructions import *
from .decode_method import decode

class Decoder:
    def __init__(self):
        self.cache = {}

    def decode(self, mach_inst):
        key = mach_inst
        if key in self.cache:
            return self.cache[key]
        inst = decode(mach_inst)
        self.cache[key] = inst
        return inst
```

### Step 8: Modify `isa_parser.py` - Part 4 (Grammar rules)
8.1 Review all PLY grammar rules (p_* methods)
8.2 Update code generation within the rules:
    - `p_name_decl` - still need namespace, but for Python module naming
    - `p_def_bitfield` - generate Python class constants or module-level variables
    - `p_def_template` - same concept, templates are format strings
    - `p_def_format` - same, but generate Python
    - `p_decode_block`, `p_decode_stmt` - generate Python conditionals
    - All instruction definition rules - generate Python classes
8.3 Test parsing basic grammar elements without full generation

### Step 9: Test with a simple subset of RISCV ISA
9.1 Create a simple test .isa file
9.2 Run the parser on it
9.3 Verify generated Python code makes sense
9.4 Debug issues as they arise
9.5 Start with basic decode blocks and simple instructions

### Step 10: Test with RISCV bitfield definitions
10.1 Copy `src/arch/riscv/isa/bitfields.isa` to a test location
10.2 Test parsing bitfield definitions
10.3 Verify Python constants are generated correctly:
```python
# Generated bitfields
QUADRANT = lambda inst: (inst >> 0) & 0x3
COPCODE = lambda inst: (inst >> 13) & 0x7
OPCODE5 = lambda inst: (inst >> 2) & 0x1f
FUNCT3 = lambda inst: (inst >> 12) & 0x7
FUNCT7 = lambda inst: (inst >> 25) & 0x7f
```
Or better, as helper functions/classes.

### Step 11: Test with RISCV operand definitions
11.1 Test parsing `operands.isa`
11.2 Verify operand types are recognized
11.3 Make sure operand list processing works
11.4 Test operand code generation

### Step 12: Test with RISCV templates and formats
12.1 Test parsing templates from `templates.isa`
12.2 Test parsing formats from `formats/` directory
12.3 Verify format functions work and can call templates correctly
12.4 Make sure substitutions produce valid Python

### Step 13: Test with RISCV decoder.isa
13.1 Now test with the full `decoder.isa`
13.2 This will be the biggest test - decode block structure
13.3 Verify the generated decode method is correct
13.4 Should produce something like:
```python
def decode(mach_inst):
    quadrant = (mach_inst >> 0) & 0x3
    if quadrant == 0x0:
        copcode = (mach_inst >> 13) & 0x7
        if copcode == 0x0:
            return C_addi4spn(mach_inst)
        # ...
    elif quadrant == 0x3:
        opcode5 = (mach_inst >> 2) & 0x1f
        # ...
```

### Step 14: Test full RISCV ISA parsing
14.1 Run parser on `src/arch/riscv/isa/main.isa`
14.2 This will process all includes recursively
14.3 Verify all files are flattened correctly
14.4 Check for any parsing errors

### Step 15: Verify instruction classes
15.1 Each instruction should become a Python class:
```python
class Addi:
    def __init__(self, mach_inst):
        self.mach_inst = mach_inst
        self.name = "addi"
        # Extract operands from mach_inst
        self.rd = (mach_inst >> 7) & 0x1f
        self.rs1 = (mach_inst >> 15) & 0x1f
        self.imm = sext((mach_inst >> 20) & 0xfff, 12)

    def execute(self, xc, trace_data=None):
        rs1_val = xc.get_reg_operand(self, 0)
        rd_val = rs1_val + self.imm
        xc.set_reg_operand(self, 0, rd_val)
        return None  # No fault
```

### Step 16: Create a test script
16.1 Write a Python test script that:
    - Imports the generated decoder
    - Creates a decoder instance
    - Tests decoding a few known instructions
    - Tests executing a simple instruction with a mock context
16.2 Verify basic functionality

### Step 17: Compare with C++ version for equivalence
17.1 For a set of test instructions, verify:
    - Same decoding logic
    - Same operand extraction
    - Same execution semantics
17.2 Make sure Python version behaves identically

### Step 18: Integrate with SCons build system (optional)
18.1 If needed, create SCons rules to call the Python parser
18.2 But for now, manual invocation is fine

### Step 19: Clean up and refactor
19.1 Remove unnecessary C++-specific code
19.2 Refactor for clarity
19.3 Add comments
19.4 Make sure error reporting works correctly in Python

### Step 20: Final comprehensive test
20.1 Full RISCV ISA parse test
20.2 All instructions decode correctly
20.3 Execution tests pass
20.4 Final documentation

## Key Design Decisions

### Code Generation Strategy
- **Decode method**: Python `if-elif` chains instead of `switch` (or use `match-case` if targeting Python 3.10+)
- **Instruction classes**: Pure Python classes with `__init__` and `execute()` methods
- **Bitfields**: Use Python functions or lambdas to extract bits
- **Cache**: Python dictionary for instruction decode cache

### Mapping C++ Concepts to Python
| C++ | Python |
|-----|--------|
| `#define NAME val` | `NAME = val` (module or class constant) |
| `class X: public Y { ... };` | `class X(Y): ...` |
| `{ ... }` | Indentation |
| `;` at line end | Nothing |
| `->` (member access) | `.` |
| `namespace` | Python module/package |
| `xc->getRegOperand()` | `xc.get_reg_operand()` |
| `Fault` | Simple object or `None` |

## Potential Challenges and Solutions

### Challenge 1: C++ code literals in .isa files
- **Problem**: Many templates and formats have raw C++ code
- **Solution**: Map C++ API calls to equivalent Python; need to handle C++ → Python syntax conversion (like semicolons, braces, etc.) - or modify templates? Wait, no - requirement is to parse same .isa files, so we have to convert the C++ code snippets to Python equivalents!

### Challenge 2: Bit extraction and manipulation
- **Problem**: Need same bitfield functions as C++
- **Solution**: Implement Python versions of `bits()`, `sext()`, `zext()`
```python
def bits(val, high, low):
    mask = (1 << (high - low + 1)) - 1
    return (val >> low) & mask

def sext(val, n):
    if val & (1 << (n-1)):
        return val - (1 << n)
    return val
```

### Challenge 3: Complex operand types
- **Problem**: Vector, predicate, matrix registers need special handling
- **Solution**: Create Python equivalents for all operand types, follow same logic as C++ but use Python syntax

### Challenge 4: Decode block structure
- **Problem**: Nested decode blocks can get complex
- **Solution**: Generate nested `if-elif` correctly, maintain indentation

## Critical Requirements to Meet
1. ✅ Must parse the EXACT same .isa files as C++ parser
2. ✅ Generated code must be FUNCTIONALLY identical
3. ✅ Must work with RISCV ISA specifically
4. ✅ Output must be in `/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated`
5. ✅ Must use the grammar/parser structure, no shortcut hacks

## Testing Strategy
1. **Unit tests**: Test individual parser components
2. **Incremental tests**: Test bitfields → operands → templates → decode blocks → full ISA
3. **Equivalence tests**: Compare Python decode/execute with C++ version
4. **End-to-end test**: Decode and execute simple RISC-V program

## Files to Generate

### Core Generated Files
1. `generated/bitfields.py` - All bitfield extractors
2. `generated/instructions.py` - All instruction class definitions
3. `generated/decode_method.py` - The decode function
4. `generated/decoder.py` - Top-level decoder class with cache
5. `generated/__init__.py` - Package init

## Implementation Order Summary
1. Setup project structure
2. Modify util.py (minimal changes)
3. Modify operand_types.py (lots of C++ → Python code changes)
4. Modify operand_list.py
5. Modify isa_parser.py step by step:
   - Basic infrastructure
   - Code generation framework
   - Top-level file writing
   - Grammar/parse rules
6. Test incrementally with simple → complex .isa files
7. Full RISCV ISA test
8. Finalize and verify

## Expected Timeline
- Steps 1-4: 1-2 days
- Steps 5-8: 3-5 days (isa_parser.py is the largest)
- Steps 9-15: 2-3 days (incremental testing)
- Steps 16-20: 2-3 days (final test, equivalence, cleanup)
- **Total: ~8-13 days**
