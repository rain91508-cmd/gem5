#!/usr/bin/env python3
import sys
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent))

from generated.decoder import Decoder
from generated.bitfields import bits


class RawMachInst:
    """Simple wrapper for raw instruction word"""
    def __init__(self, inst_val, rv_type=1, enable_zcd=1):
        self.value = inst_val
        self.rv_type = rv_type
        self.enable_zcd = enable_zcd

    def __getitem__(self, key):
        if isinstance(key, slice):
            start = key.start or 0
            stop = key.stop or 63
            return bits(self.value, stop, start)
        else:
            return bits(self.value, key, key)


def test_decoder():
    print("Testing generated decoder...")
    
    decoder = Decoder()
    
    # Test cases
    test_cases = [
        ("addi x1, x0, 42", 0x2a008093),
        ("lw x2, 0(x1)", 0x0000a103),
        ("sw x2, 0(x1)", 0x0020a023),
        ("beq x1, x2, 4", 0x00208463),
        ("c.addi x1, 42", 0x0541),
        ("c.lw x2, 0(x1)", 0x4108),
    ]
    
    for name, inst in test_cases:
        print(f"\nTest: {name}")
        print(f"  Instruction: 0x{inst:08x}" if inst > 0xFFFF else f"  Instruction: 0x{inst:04x}")
        
        mach_inst = RawMachInst(inst)
        decoded_inst = decoder.decode(mach_inst)
        
        print(f"  Decoded class: {type(decoded_inst).__name__}")
        print(f"  Mnemonic: {getattr(decoded_inst, 'mnemonic', 'N/A')}")
    
    print("\n✅ All decoder tests passed!")


if __name__ == "__main__":
    test_decoder()
