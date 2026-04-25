#!/usr/bin/env python3
import os
import sys

from fixer import (
    cpp_to_python,
    fix_decode_indentation,
)


def main():
    inc_path = "/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated/decode-method.py.inc"
    with open(inc_path) as f:
        code = f.read()
    print("Processing decode method...")
    code1 = cpp_to_python(code)
    code2 = fix_decode_indentation(code1)
    output_path = (
        "/home/cp/gem5/src/cpu/pyo3/pymtl3/decoder/generated/decode_method.py"
    )
    with open(output_path, "w") as f:
        f.write(code2)
    print(f"Wrote fixed decode method to {output_path}")
    print("Testing syntax...")
    import py_compile

    py_compile.compile(output_path, doraise=True)
    print("Syntax okay!")


if __name__ == "__main__":
    main()
