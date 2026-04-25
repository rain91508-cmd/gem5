# RISC-V Python Decoder Generator

This directory contains a Python-based RISC-V ISA parser and decoder generator, designed to work with gem5's ISA description files.

## Directory Structure
```
decoder/
├── isa_parser_python/       # Python ISA parser implementation
│   ├── __init__.py
│   ├── grammar.py           # PLY grammar for parsing .isa files
│   ├── isa_parser.py        # Main parser class
│   ├── operand_list.py
│   ├── operand_types.py
│   ├── util.py
│   ├── python_templates/    # Templates for Python code generation
│   │   └── templates.isa
│   └── generate_empty_templates.py
├── generated/               # Generated Python decoder files
│   ├── __init__.py
│   ├── bitfields.py         # Bit extraction functions
│   ├── instructions.py      # Instruction classes
│   ├── decode_method.py     # Decode function
│   └── decoder.py           # Decoder class with caching
├── test_compile.py          # Test if generated files compile correctly
├── test_decoder.py          # Test the decoder with dummy instructions
├── fix_decode.py            # Helper to manually create decode_method.py
└── run_parser.py            # Script to run the parser
```

## How to Run the Parser

### Step 1: Set Up Environment
Make sure you're in the correct directory:
```bash
cd /home/cp/gem5/src/cpu/pyo3/pymtl3/decoder
```

### Step 2: Run the Parser
Use `run_parser.py` to generate Python decoder files from the RISC-V ISA description in `/home/cp/gem5/src/arch/riscv/isa/main.isa`:
```bash
python3 run_parser.py
```

This will:
1. Parse the RISC-V ISA description file
2. Generate the following files in `generated/`:
   - `bitfields.py`: Bit extraction and sign/zero extension functions
   - `instructions.py`: Instruction classes and bit field lambdas
   - `decode-method.py.inc`: Intermediate decode logic
   - `decoder-g.py.inc`, `decoder-ns.py.inc`: Intermediate decoder definitions
   - `exec-g.py.inc`, `exec-ns.py.inc`: Intermediate execute definitions
   - `decoder.py`: Decoder class with caching
   - `__init__.py`: Package initializer

## Notes About Generated Files
- **`decode_method.py` is currently manually maintained** (since the parser generates an intermediate `.inc` file). Use `fix_decode.py` to regenerate a valid `decode_method.py`.
- **Vector instructions are currently excluded** from the valid `decode_method.py`.

## How to Run Tests
### 1. Compile Test
Verify that all generated Python files compile correctly:
```bash
python3 test_compile.py
```

### 2. Decoder Test
Test the decoder with dummy machine instructions:
```bash
python3 test_decoder.py
```
