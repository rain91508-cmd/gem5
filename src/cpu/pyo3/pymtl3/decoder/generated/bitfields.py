# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa


def bits(val, high, low):
    # If val has a 'value' attribute (like our DummyMachInst), use that
    if hasattr(val, "value"):
        val = val.value
    mask = (1 << (high - low + 1)) - 1
    return (val >> low) & mask


def sext(val, n):
    if val & (1 << (n - 1)):
        return val - (1 << n)
    return val


def zext(val, n):
    mask = (1 << n) - 1
    return val & mask


# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa
