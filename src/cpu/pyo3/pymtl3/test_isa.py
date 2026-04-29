#!/usr/bin/env python3
# Test script to verify execute_Addi and related functions work with RiscvISA

import sys
import os

# Add the generated ISA directory and our own directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
isa_dir = os.path.join(current_dir, "isa/riscv/generated_python")
sys.path.append(isa_dir)
sys.path.append(current_dir)

from riscv_isa import RiscvISA

# Import execute_Addi, execute_Add from exec.py
import exec

def test_addi():
    print("Testing addi...")
    
    # Create RiscvISA instance
    ctx = RiscvISA()
    # x1 = 10
    ctx.write_int_reg(1, 10)
    # x2 = 0
    ctx.write_int_reg(2, 0)
    
    # Let's simulate addi x2, x1, 5 → 0b 000000000101 00001 000 00010 0010011
    # mach_inst for addi x2, x1, 5 is 0x00508113
    exec.execute_Addi(ctx, 0x00508113)
    
    x2 = ctx.read_int_reg(2)
    print(f"x2 should be 15, actual x2: {x2}")
    
    assert x2 == 15, "test_addi failed"
    print("✓ addi test passed!")


if __name__ == "__main__":
    test_addi()
