# DO NOT EDIT
# This file was automatically generated from an ISA description:
#   riscv/isa/main.isa


from .decode_method import decode
from .instructions import *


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
