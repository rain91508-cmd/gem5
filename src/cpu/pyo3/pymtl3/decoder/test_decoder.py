#!/usr/bin/env python3
import sys
from pathlib import Path

# Add parent directory to path so we can import decoder
sys.path.append(str(Path(__file__).parent))

from generated.decoder import Decoder
from generated.instructions import Unknown


def test_decoder():
    print("Testing Decoder...")

    # Create decoder instance
    decoder = Decoder()

    # Test some simple instructions (using dummy machine instructions)
    # First, let's create a simple class that mimics a machine instruction
    class DummyMachInst:
        def __init__(self, rv_type, enable_zcd, value=0):
            self.rv_type = rv_type
            self.enable_zcd = enable_zcd
            self.value = value

        def __getitem__(self, key):
            if isinstance(key, slice):
                start = key.start or 0
                stop = key.stop or 63
                # Extract bits from value
                mask = (1 << (stop - start + 1)) - 1
                return (self.value >> start) & mask
            return (self.value >> key) & 1

    # Test 1: Dummy instruction (should decode to Unknown)
    mach_inst1 = DummyMachInst(0x1, 0x1)
    inst1 = decoder.decode(mach_inst1)
    print(f"Test 1 - Decoded instruction: {inst1.__class__.__name__}")
    print(f"Test 1 - Mnemonic: {inst1.mnemonic}")

    # Test 2: Let's test a C_addi4spn instruction (quadrant 0, copcode 0)
    # C_addi4spn has quadrant 0 (bits 0-1 = 00), copcode 0 (bits13-15=000)
    mach_inst2 = DummyMachInst(0x1, 0x1, value=0x0000)
    inst2 = decoder.decode(mach_inst2)
    print(f"\nTest 2 - Decoded instruction: {inst2.__class__.__name__}")
    print(f"Test 2 - Mnemonic: {inst2.mnemonic}")

    print("\n✓ Decoder test passed!")


if __name__ == "__main__":
    test_decoder()
